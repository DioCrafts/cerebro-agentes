"""The consolidated HTML page of a BOE law (``buscar/act.php?id=<ID>``), read with lxml by its fixed structure.

The page wraps every structural unit of the law in ``<div class="bloque" id="…">`` (the same ids the open-data
API uses: «a33», «dacuarta», «ti»). Inside, the BOE writes:

* headings as ``h4.titulo_num`` / ``h4.titulo_tit``, ``h4.capitulo_num`` / ``h4.capitulo_tit``, ``h4.seccion``,
  ``h4.subseccion`` (and ``h4.libro_*``);
* the title of an article or a provision as ``h5.articulo`` («Artículo 33. Concepto.»);
* the body as ``p.parrafo``, ``p.parrafo_2``, ``p.sangrado*`` and ``table`` elements;
* the amendment notes in a ``blockquote`` (``p.nota_pie``);
* the versions of the block in a form whose checked label says since when the text shown applies («Última
  actualización, publicada el 28/11/2014, en vigor a partir del 01/01/2015.»), or a ``p.pie_unico`` for a block
  added later with a single version; a block with neither is the original text;
* explicit links to other norms («<a href="…act.php?id=BOE-A-1987-28141#a20">artículo 20 de la Ley 29/1987</a>»).

:func:`leer_norma_html` returns the same :class:`~.bloques.Norma` as the XML reader, so the article hierarchy and
identifiers are exact without any layout guessing. The page holds only the text in force: each block has one
version, open-ended, with the links of its text. The earlier versions come from the XML (``<ID>.boe.xml``).
"""

from __future__ import annotations

import re
from typing import Any

from asistente.conocimiento.boe.bloques import (
    Bloque,
    Enlace,
    Norma,
    Version,
    _filas_de_tabla,
    _limpio,
    _nivel,
    _texto_de,
    numero_de_articulo,
)

_FECHA_VIGOR = re.compile(r"en\s+vigor\s+a\s+partir\s+del?\s+(\d{2})/(\d{2})/(\d{4})", re.IGNORECASE)
_ORIGINAL = re.compile(r"Texto\s+original", re.IGNORECASE)
_ACTUALIZADA = re.compile(r"[ÚU]ltima\s+actualizaci[óo]n,?\s+publicada\s+el\s+(\d{2})/(\d{2})/(\d{4})", re.IGNORECASE)
_ENLACE_CONSOLIDADA = re.compile(r"act\.php\?(?:[^#]*&)?id=(BOE-[A-Z]-\d{4}-\d+)[^#]*(?:#([\w-]+))?", re.IGNORECASE)
_ENLACE_DISPOSICION = re.compile(r"doc\.php\?(?:[^#]*&)?id=(BOE-[A-Z]-\d{4}-\d+)", re.IGNORECASE)
_APARTADO = re.compile(r"^(\d{1,3})\.\s")
_TITULO_PRECEPTO = re.compile(r"^(.+?)\.(?:\s|$)")
_TIPOS_POR_ID = {"no": "nota_inicial", "preambulo": "preambulo", "firma": "firma", "fi": "firma"}


def es_html_consolidado(cabecera: bytes) -> bool:
    """Whether the first bytes look like a structural BOE HTML page (consolidated ``act.php`` or ``doc.php``)."""
    tiene_boe = b"<title>BOE-" in cabecera or b"boe.es" in cabecera
    tiene_estructura = (
        b"act.php" in cabecera
        or b"Legislaci" in cabecera
        or b'class="articulo"' in cabecera
        or b'class="bloque"' in cabecera
        or b"<html" in cabecera
    )
    return tiene_boe and tiene_estructura


def _iso(m: re.Match[str] | None) -> str | None:
    return None if m is None else f"{m.group(3)}-{m.group(2)}-{m.group(1)}"


def _clases(elemento: Any) -> str:
    return str(elemento.get("class") or "")


def _enlaces(elemento: Any, propia: str, apartado: str = "") -> list[Enlace]:
    enlaces: list[Enlace] = []
    for a in elemento.iter("a"):
        href = str(a.get("href") or "")
        texto = _texto_de(a)
        m = _ENLACE_CONSOLIDADA.search(href)
        if m is not None:
            enlaces.append(Enlace(norma_id=m.group(1), bloque_id=m.group(2) or "", texto=texto, apartado=apartado))
            continue
        m = _ENLACE_DISPOSICION.search(href)
        if m is not None and m.group(1) != propia:
            enlaces.append(Enlace(norma_id=m.group(1), bloque_id="", texto=texto, apartado=apartado))
    return enlaces


def _contenido(div: Any, propia: str) -> tuple[str, list[str], list[str], list[str], list[Enlace], str | None]:
    """(rótulo, párrafos, notas, clases de los encabezados, enlaces, vigente desde) de un ``div.bloque``."""
    rotulo = ""
    parrafos: list[str] = []
    notas: list[str] = []
    clases: list[str] = []
    enlaces: list[Enlace] = []
    desde: str | None = None
    apartado = ""
    for hijo in div:
        if not isinstance(hijo.tag, str):
            continue
        clase = _clases(hijo)
        if hijo.tag == "form":
            marcada = hijo.xpath(".//input[@checked]/following-sibling::label[1]")
            if marcada:
                desde = _iso(_FECHA_VIGOR.search(_texto_de(marcada[0])))
            continue
        if hijo.tag == "blockquote":
            notas.extend(t for t in (_texto_de(p) for p in hijo.iter("p")) if t)
            continue
        if hijo.tag == "table":
            parrafos.extend(_filas_de_tabla(hijo))
            enlaces.extend(_enlaces(hijo, propia, apartado))
            continue
        if clase in ("bloque", "linkSubir"):
            continue
        if clase == "pie_unico":
            desde = desde or _iso(_FECHA_VIGOR.search(_texto_de(hijo)))
            continue
        texto = _texto_de(hijo)
        if not texto:
            continue
        if hijo.tag == "h5" and clase == "articulo" and not rotulo:
            rotulo = texto
        elif hijo.tag == "h4":
            clases.append(clase)
            parrafos.append(texto)
        else:
            numerado = _APARTADO.match(texto)
            if numerado is not None:
                apartado = numerado.group(1)
            parrafos.append(texto)
            enlaces.extend(_enlaces(hijo, propia, apartado))
    return rotulo, parrafos, notas, clases, enlaces, desde


def _titulo_precepto(rotulo: str) -> str:
    """«Artículo 33. Concepto.» → «Artículo 33»; «Disposición derogatoria única.» → «Disposición derogatoria única»."""
    m = _TITULO_PRECEPTO.match(rotulo)
    return _limpio(m.group(1) if m else rotulo.rstrip("."))


def leer_norma_html(
    html: bytes,
    *,
    boe_id: str,
    titulo: str = "",
    sigla: str = "",
    actualizada: str | None = None,
    vigente_desde: str | None = None,
) -> Norma:
    """Parse the consolidated page of ``boe_id``. Raises ``ValueError`` when it is not that page.

    ``vigente_desde`` is the date the original text came into force, for the blocks never amended; when not given
    it is read from any block's «Texto original … en vigor a partir del …» label.
    """
    from lxml import html as lhtml

    try:
        raiz = lhtml.fromstring(html)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{boe_id}: HTML ilegible ({exc}).") from exc
    divs = raiz.xpath('//div[@id="textoxslt"]//div[contains(concat(" ", @class, " "), " bloque ")][@id]')
    if not divs:
        divs = raiz.xpath('//div[contains(concat(" ", @class, " "), " bloque ")][@id]')
    if not divs:
        # Support BOE HTML documents structured with [id^="art"] containers or flat h4.titulo/h4.capitulo/h5.articulo tags
        divs = raiz.xpath('//*[@id and (starts-with(@id, "art") or starts-with(@id, "a"))][.//h5 or self::div or self::section]')
    if not divs:
        divs = _sintetizar_bloques_desde_encabezados(raiz)
    if not divs:
        raise ValueError(f"{boe_id}: no contiene estructura semántica reconocible del BOE.")

    if not titulo:
        cabecera = raiz.xpath('//h3[contains(@class, "documento-tit")]')
        titulo = _texto_de(cabecera[0]).rstrip(".") if cabecera else ""
    texto_pagina = _texto_de(raiz.xpath('//div[@id="textoxslt"]')[0]) if raiz.xpath('//div[@id="textoxslt"]') else ""
    if actualizada is None:
        actualizada = _iso(_ACTUALIZADA.search(texto_pagina))
    if vigente_desde is None:
        for etiqueta in raiz.xpath("//form//label"):
            texto = _texto_de(etiqueta)
            if _ORIGINAL.search(texto):
                vigente_desde = _iso(_FECHA_VIGOR.search(texto))
                break
    vigente_desde = vigente_desde or actualizada or ""

    bloques: list[Bloque] = []
    pila: list[tuple[int, str]] = []
    for orden, div in enumerate(divs):
        bloque_id = str(div.get("id"))
        rotulo, parrafos, notas, clases, enlaces, desde = _contenido(div, boe_id)
        if bloque_id in _TIPOS_POR_ID:
            tipo, titulo_bloque = _TIPOS_POR_ID[bloque_id], ""
        elif rotulo:
            tipo, titulo_bloque = "precepto", _titulo_precepto(rotulo)
        elif clases:
            tipo = "encabezado"
            titulo_bloque = parrafos[0] if parrafos else ""
        else:
            tipo, titulo_bloque = "otro", ""
        if tipo == "encabezado":
            nivel = _nivel(clases)
            encabezado = ". ".join(p.rstrip(".") for p in parrafos) or titulo_bloque
            pila = [(n, t) for n, t in pila if n < nivel]
            pila.append((nivel, encabezado))
        elif tipo == "precepto" and titulo_bloque.lower().startswith("disposici"):
            pila = []
        version = Version(
            id_norma=boe_id if desde is None else "",
            publicada=desde or vigente_desde,
            vigente_desde=desde or vigente_desde,
            vigente_hasta=None,
            rotulo=rotulo or titulo_bloque,
            parrafos=tuple(parrafos),
            notas=tuple(notas),
            enlaces=tuple(enlaces),
        )
        bloques.append(
            Bloque(
                bloque_id=bloque_id,
                tipo=tipo,
                titulo=titulo_bloque,
                orden=orden,
                jerarquia=tuple(t for _n, t in pila) if tipo == "precepto" else (),
                versiones=(version,) if (parrafos or rotulo) else (),
                numero=numero_de_articulo(titulo_bloque) if tipo == "precepto" else None,
            )
        )
    return Norma(boe_id=boe_id, bloques=tuple(bloques), titulo=titulo, sigla=sigla, actualizada=actualizada)


def _sintetizar_bloques_desde_encabezados(raiz: Any) -> list[Any]:
    """Group flat ``doc.php`` BOE HTML streams (``h4.titulo*``, ``h4.capitulo*``, ``h5.articulo``, ``p``) into
    synthetic ``<div class="bloque" id="…">`` nodes in memory so ``leer_norma_html`` handles them without Docling."""
    from lxml import etree

    contenedor = raiz.xpath('//div[@id="textoxslt"]')
    cuerpo = contenedor[0] if contenedor else raiz.find(".//body")
    if cuerpo is None:
        return []
    nodos_articulo = cuerpo.xpath('.//h5[contains(@class, "articulo")]')
    if not nodos_articulo:
        return []

    bloques_sinteticos: list[Any] = []
    actual: Any | None = None
    contador = 0
    for elem in cuerpo:
        if not isinstance(elem.tag, str):
            continue
        clase = _clases(elem)
        if elem.tag == "h4" and any(clase.startswith(p) for p in ("libro", "titulo", "capitulo", "seccion", "subseccion")):
            contador += 1
            actual = etree.Element("div", attrib={"class": "bloque", "id": elem.get("id") or f"enc_{contador}"})
            actual.append(elem)
            bloques_sinteticos.append(actual)
            actual = None
        elif elem.tag == "h5" and "articulo" in clase:
            contador += 1
            num = numero_de_articulo(_texto_de(elem))
            bid = elem.get("id") or (f"a{num.replace(' ', '')}" if num else f"precepto_{contador}")
            actual = etree.Element("div", attrib={"class": "bloque", "id": bid})
            actual.append(elem)
            bloques_sinteticos.append(actual)
        elif actual is not None and elem.tag in ("p", "table", "blockquote", "form"):
            actual.append(elem)
    return bloques_sinteticos


__all__ = ["es_html_consolidado", "leer_norma_html"]
