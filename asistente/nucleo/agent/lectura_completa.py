"""Lectura completa de una norma: la ley entera, un título, un capítulo o sus disposiciones, de una vez.

Para una pregunta que vive dentro de una sola ley, veinte fragmentos de búsqueda son peor material que el título
entero: faltan las remisiones entre artículos vecinos, las excepciones del apartado siguiente y el orden en que la
ley lo cuenta. Con el contexto largo de los modelos actuales cabe un título de la LIRPF (el mayor, el III, ronda
los 37.000 tokens), y la caché de prompts lo abarata: el texto leído entra una vez en la conversación, el
proveedor le pone un punto de corte propio (``providers/anthropic_provider.marcar_bloques_estables``) y cada paso
siguiente lo relee a precio de caché, la vigésima parte del de entrada en Claude Opus 5.5.

La herramienta ``leer_norma`` lee del índice del corpus, por la misma interfaz del buscador que usa
``leer_articulo`` (``resolver_norma``, ``indice_de_norma``, ``versiones_de``), y no toca ese índice. Devuelve:

* la redacción de cada precepto vigente en la fecha pedida (hoy, si no se pide otra);
* la estructura de la ley (títulos, capítulos, bloques de disposiciones) como encabezados, en su orden;
* cada precepto registrado en el libro de evidencias con el mismo identificador citable [F#] que le daría
  ``leer_articulo``, de modo que la respuesta cita artículos y no «la lectura»;
* un tope de tokens (``LECTURA_COMPLETA_MAX_TOKENS``, que el modelo puede bajar pero no subir). Si el ámbito no
  cabe, la lectura se corta entre preceptos, nunca dentro de uno, y lo dice al principio y al final, con lo que
  falta y cómo pedirlo.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
import re
from typing import Any, NamedTuple

from asistente.conocimiento.indice.lexico import sin_tildes
from asistente.nucleo.agent.evidence import EvidenceLedger
from asistente.nucleo.agent.providers.base import ToolSpec, estimar_tokens

#: Tope de una lectura cuando ``LECTURA_COMPLETA_MAX_TOKENS`` no dice otro. Cabe cualquier título de la LIRPF
#: (medido sobre el texto consolidado del BOE en noviembre de 2026: el III ronda los 37.000 tokens) y no cabe la
#: ley entera (unos 233.000, la mitad en disposiciones), que se pide por partes.
TOPE_POR_DEFECTO = 100_000
#: Por debajo de esto una lectura completa no tiene sentido: es un artículo, y para eso está ``leer_articulo``.
TOPE_MINIMO = 2_000

#: Tokens que se guardan del tope para la cabecera y los avisos, que se escriben al final con las cifras sabidas.
_RESERVA_CABECERA = 400

# Cada clase de disposición (el plural con que se pide) y la palabra que la nombra en el rótulo de cada una.
_SINGULAR = {
    "adicionales": "adicional",
    "transitorias": "transitoria",
    "derogatorias": "derogatoria",
    "finales": "final",
}
_CLASES_DE_DISPOSICION = tuple(_SINGULAR)

LEER_NORMA_TOOL = ToolSpec(
    name="leer_norma",
    description=(
        "Lee de una vez una norma del corpus entera, uno de sus títulos o capítulos, o un bloque de sus "
        "disposiciones, en la redacción vigente en una fecha, con su estructura y cada precepto con su propio "
        "identificador citable [F#]. Úsala cuando la pregunta vive dentro de una sola ley y necesita varios "
        "artículos de la misma parte: un régimen completo (rendimientos del trabajo, reducciones, deducciones), "
        "artículos que remiten unos a otros, o excepciones repartidas por un capítulo. Una lectura así sustituye a "
        "muchas búsquedas y lecturas sueltas, y después sale barata: el texto queda en caché durante la conversación, "
        "así que no vuelvas a leer el mismo ámbito; consúltalo en lo ya leído. Antes, mira con indice_norma qué "
        "título o capítulo toca y pide el más estrecho que cubra la pregunta. No la uses para un solo artículo "
        "(leer_articulo) ni para preguntas que cruzan varias normas o necesitan doctrina y jurisprudencia "
        "(buscar_fuentes). Con `fecha` lee la ley como estaba ese día: para un ejercicio pasado, el 31 de diciembre "
        "de ese año. Si el ámbito no cabe en el tope, la lectura se corta entre preceptos y lo avisa: pide entonces "
        "la parte que falte. Cita siempre el [F#] de cada precepto, no la lectura."
    ),
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "norma": {
                "type": "string",
                "description": "La sigla (LIRPF, LIVA, LGT…), el identificador del BOE o «Ley 35/2006».",
            },
            "titulo": {
                "type": "string",
                "description": "Solo ese título: «VI», «6», «Título VI» o «preliminar». Sin él, toda la norma.",
            },
            "capitulo": {
                "type": "string",
                "description": "Solo ese capítulo («II», «2»). Si el número se repite en varios títulos, indica también `titulo`.",
            },
            "disposiciones": {
                "type": "string",
                "enum": [*_CLASES_DE_DISPOSICION, "todas"],
                "description": "En vez de título o capítulo: las disposiciones de esa clase, o todas.",
            },
            "fecha": {
                "type": "string",
                "description": "AAAA-MM-DD o AAAA (31 de diciembre de ese año). Sin ella, la redacción vigente hoy.",
            },
            "max_tokens": {
                "type": "integer",
                "description": "Tope más bajo que el configurado, si basta con menos. No puede superarlo.",
            },
        },
        "required": ["norma"],
    },
)


class Lectura(NamedTuple):
    """Lo que devuelve la herramienta, en el orden de los campos de ``tools.ToolOutcome``."""

    contenido: str
    resumen: str
    es_error: bool = False


def tope_configurado() -> int:
    """``LECTURA_COMPLETA_MAX_TOKENS``, nunca por debajo de ``TOPE_MINIMO``."""
    from asistente.plataforma import settings

    valor = getattr(settings, "LECTURA_COMPLETA_MAX_TOKENS", TOPE_POR_DEFECTO)
    try:
        return max(TOPE_MINIMO, int(valor))
    except (TypeError, ValueError):
        return TOPE_POR_DEFECTO


# --------------------------------------------------------------------------------------------------------------
# Ámbito: qué parte de la norma
# --------------------------------------------------------------------------------------------------------------

_ROMANOS = ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"))
_ROMANOS += ((10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"))
_ENCABEZADO = re.compile(r"^(libro|titulo|capitulo|seccion|subseccion)\s+([^\s.,:;]+)")


def _miles(numero: int) -> str:
    """96165 → «96.165», como se escriben las cifras en español."""
    return f"{numero:,}".replace(",", ".")


def _plano(texto: str) -> str:
    """Minúsculas, sin tildes y con los espacios colapsados: para comparar rótulos."""
    return " ".join(sin_tildes(str(texto or "")).lower().split())


def _romano(numero: int) -> str:
    salida = ""
    for valor, letras in _ROMANOS:
        while numero >= valor:
            salida += letras
            numero -= valor
    return salida


def _numeral(valor: str) -> str:
    """«Título VI», «VI», «6» → «vi»; «preliminar» → «preliminar»; «Único» → «unico»."""
    texto = _plano(valor)
    texto = re.sub(r"^(titulo|capitulo)\s+", "", texto).strip().rstrip(".")
    return _romano(int(texto)) if texto.isdigit() and 0 < int(texto) < 4000 else texto


def _niveles(jerarquia: Sequence[str]) -> list[tuple[str, str]]:
    """(«titulo», «vi»), («capitulo», «ii»)… de la ruta de encabezados de un precepto."""
    niveles = []
    for encabezado in jerarquia:
        m = _ENCABEZADO.match(_plano(encabezado))
        if m is not None:
            niveles.append((m.group(1), m.group(2)))
    return niveles


def _clase_de_disposicion(titulo: str) -> str | None:
    """«Disposición transitoria decimoctava» → «transitorias»; None si no es una disposición."""
    texto = _plano(titulo)
    if not texto.startswith("disposicion"):
        return None
    for clase, singular in _SINGULAR.items():
        if re.search(rf"\b{singular}\b", texto):
            return clase
    return "otras"


@dataclass(frozen=True)
class _Ambito:
    titulo: str | None = None  # numeral normalizado: «vi», «preliminar»
    capitulo: str | None = None
    disposiciones: str | None = None  # una de _CLASES_DE_DISPOSICION o «todas»

    def describir(self) -> str:
        if self.disposiciones is not None:
            return "todas las disposiciones" if self.disposiciones == "todas" else f"disposiciones {self.disposiciones}"
        partes = []
        if self.titulo is not None:
            partes.append(f"título {self.titulo.upper() if self.titulo != 'preliminar' else 'preliminar'}")
        if self.capitulo is not None:
            partes.append(f"capítulo {self.capitulo.upper()}")
        return ", ".join(partes) or "la norma entera"

    def incluye(self, precepto: Any) -> bool:
        if self.disposiciones is not None:
            clase = _clase_de_disposicion(precepto.titulo)
            return clase is not None and (self.disposiciones == "todas" or clase == self.disposiciones)
        niveles = _niveles(precepto.jerarquia)
        if self.titulo is not None and ("titulo", self.titulo) not in niveles:
            return False
        return self.capitulo is None or ("capitulo", self.capitulo) in niveles


# --------------------------------------------------------------------------------------------------------------
# La herramienta
# --------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Entrada:
    """Un precepto del ámbito, ya en la redacción de la fecha, listo para medir y, si cabe, registrar."""

    precepto: Any  # almacen.Precepto en la versión elegida
    encabezados: tuple[str, ...]  # los que hay que imprimir antes de él (cambios de ruta)
    cuerpo: str  # el texto saneado, con sus párrafos
    tokens: int


def _texto(arguments: dict[str, Any], clave: str) -> str | None:
    valor = arguments.get(clave)
    if isinstance(valor, int) and not isinstance(valor, bool):
        valor = str(valor)
    return valor.strip() if isinstance(valor, str) and valor.strip() else None


def _version_en(versiones: Sequence[Any], fecha: str) -> Any | None:
    return next(
        (
            v
            for v in reversed(versiones)
            if v.vigente_desde <= fecha and (v.vigente_hasta is None or fecha < v.vigente_hasta)
        ),
        None,
    )


def leer_norma(
    arguments: dict[str, Any],
    *,
    buscador: Any,
    ledger: EvidenceLedger,
    hoy: date | None = None,
    tope: int | None = None,
) -> Lectura:
    """Ejecuta ``leer_norma`` contra un buscador que lee por artículos (``LanceCorpusSearcher``)."""
    from asistente.nucleo.agent.tools import fecha_de_vigencia

    norma = _texto(arguments, "norma")
    if norma is None:
        return Lectura("Falta 'norma' (la sigla, el identificador del BOE o «Ley 35/2006»).", "falta norma", True)
    titulo, capitulo = _texto(arguments, "titulo"), _texto(arguments, "capitulo")
    disposiciones = _texto(arguments, "disposiciones")
    if disposiciones is not None and disposiciones not in (*_CLASES_DE_DISPOSICION, "todas"):
        return Lectura(
            f"'disposiciones' debe ser una de: {', '.join((*_CLASES_DE_DISPOSICION, 'todas'))}.",
            "ámbito no válido",
            True,
        )
    if disposiciones is not None and (titulo is not None or capitulo is not None):
        return Lectura(
            "Pide o un título o capítulo, o un bloque de disposiciones: las disposiciones no están dentro de ningún "
            "título.",
            "ámbito no válido",
            True,
        )
    ambito = _Ambito(
        titulo=_numeral(titulo) if titulo is not None else None,
        capitulo=_numeral(capitulo) if capitulo is not None else None,
        disposiciones=disposiciones,
    )

    hoy_iso = (hoy or _hoy()).isoformat()
    fecha_pedida = _texto(arguments, "fecha")
    fecha = fecha_de_vigencia(fecha_pedida) if fecha_pedida is not None else hoy_iso
    if fecha is None:
        return Lectura("'fecha' debe tener formato AAAA o AAAA-MM-DD.", "fecha no válida", True)

    limite = tope if tope is not None else tope_configurado()
    pedido = arguments.get("max_tokens")
    if isinstance(pedido, int) and not isinstance(pedido, bool):
        limite = max(TOPE_MINIMO, min(limite, pedido))

    if buscador.resolver_norma(norma) is None:
        return Lectura(f"No encuentro la norma «{norma}» entre las indexadas por artículos.", "norma desconocida", True)
    indice = buscador.indice_de_norma(norma)
    if not indice:
        return Lectura(f"La norma «{norma}» no tiene preceptos en el índice.", "norma vacía", True)
    elegidos = [p for p in indice if ambito.incluye(p)]
    if not elegidos:
        return Lectura(_sin_ambito(indice, ambito), "ámbito vacío", True)
    if ambito.titulo is None and ambito.capitulo is not None:
        titulos = {n for p in elegidos for n in _niveles(p.jerarquia) if n[0] == "titulo"}
        if len(titulos) > 1:
            lista = ", ".join(sorted(t.upper() for _nivel, t in titulos))
            return Lectura(
                f"Hay un capítulo {ambito.capitulo.upper()} en varios títulos ({lista}): indica también `titulo`.",
                "capítulo ambiguo",
                True,
            )

    entradas, no_existian, futuras = _entradas(elegidos, buscador=buscador, norma=norma, fecha=fecha)
    if not entradas:
        return Lectura(
            f"Ningún precepto de {ambito.describir()} existía el {fecha}.", f"{norma}: nada vigente el {fecha}"
        )
    return _componer(
        entradas,
        cabeza=indice[0],
        ambito=ambito,
        fecha=fecha,
        es_hoy=fecha == hoy_iso,
        limite=limite,
        ledger=ledger,
        no_existian=no_existian,
        futuras=futuras,
    )


def _hoy() -> date:
    from asistente.nucleo.proactive.jobs import hoy_en_espana

    return hoy_en_espana()


def _entradas(elegidos: Sequence[Any], *, buscador: Any, norma: str, fecha: str) -> tuple[list[_Entrada], int, int]:
    """(los preceptos en la redacción de ``fecha``, cuántos aún no existían, cuántos cambian después de ``fecha``)."""
    from asistente.conocimiento.indice.buscador import fragmento_de_precepto
    from asistente.conocimiento.llm.security import sanitize_context_documents

    entradas: list[_Entrada] = []
    no_existian = futuras = 0
    ruta: tuple[str, ...] = ()
    clase_anterior: str | None = None
    for p in elegidos:
        if p.numero:
            versiones = buscador.versiones_de(norma, articulo=p.numero)
        else:
            versiones = buscador.versiones_de(norma, disposicion=p.titulo)
        version = _version_en(versiones, fecha)
        if any(v.vigente_desde > fecha for v in versiones):
            futuras += 1
        if version is None:
            no_existian += 1
            continue
        # Encabezados que cambian respecto al precepto anterior: la ruta de títulos y capítulos o, al pasar a las
        # disposiciones (que no tienen ruta), la clase de disposición.
        encabezados: list[str] = []
        jerarquia = tuple(version.jerarquia)
        for nivel, encabezado in enumerate(jerarquia):
            if nivel >= len(ruta) or ruta[nivel] != encabezado:
                encabezados.append(f"{'#' * (nivel + 1)} {encabezado}")
        clase = _clase_de_disposicion(version.titulo) if not jerarquia else None
        if clase is not None and clase != clase_anterior:
            encabezados.append(f"# DISPOSICIONES {clase.upper()}")
        clase_anterior = clase
        ruta = jerarquia
        if version.sin_contenido:
            cuerpo = f"(sin contenido desde el {version.vigente_desde})"
        else:
            doc = next(iter(sanitize_context_documents([fragmento_de_precepto(version)])))
            # Fuera la línea de cabecera del fragmento: la ruta ya va en los encabezados y el rótulo en la línea del [F#].
            cuerpo = doc.texto.split("\n", 1)[1] if "\n" in doc.texto else doc.texto
        bloque = "\n".join(encabezados) + f"\n[F000] {version.rotulo}\n{cuerpo}"
        entradas.append(
            _Entrada(precepto=version, encabezados=tuple(encabezados), cuerpo=cuerpo, tokens=estimar_tokens(bloque))
        )
    return entradas, no_existian, futuras


def _componer(
    entradas: Sequence[_Entrada],
    *,
    cabeza: Any,
    ambito: _Ambito,
    fecha: str,
    es_hoy: bool,
    limite: int,
    ledger: EvidenceLedger,
    no_existian: int,
    futuras: int,
) -> Lectura:
    from asistente.conocimiento.indice.buscador import fragmento_de_precepto

    nombre = cabeza.sigla or cabeza.norma_titulo.split(",")[0].strip() or cabeza.norma_id
    titulo = cabeza.norma_titulo or nombre
    disponibles = limite - _RESERVA_CABECERA
    caben: list[_Entrada] = []
    usados = 0
    for entrada in entradas:
        if usados + entrada.tokens > disponibles:
            break
        caben.append(entrada)
        usados += entrada.tokens

    if not caben:
        primero = entradas[0].precepto
        return Lectura(
            f"El primer precepto de {ambito.describir()} ({primero.rotulo}) ya pasa del tope de {_miles(limite)} tokens. Léelo "
            "con leer_articulo (por apartados si es largo) o pide un tope mayor con `max_tokens`.",
            f"{nombre}: no cabe ni un precepto",
        )

    cuerpo: list[str] = []
    citas: list[str] = []
    for entrada in caben:
        p = entrada.precepto
        cuerpo.extend(entrada.encabezados)
        if p.sin_contenido:
            cuerpo.append(f"{p.rotulo} {entrada.cuerpo}")
            continue
        # El mismo fragmento que registraría leer_articulo: el mismo [F#] si ya se leyó suelto.
        doc = fragmento_de_precepto(p)
        fragmento = ledger.register(text=doc.texto or "", metadata=dict(doc.metadatos))
        citas.append(fragmento.fragment_id)
        rige = f"rigió {p.vigente_desde}→{p.vigente_hasta}" if p.vigente_hasta else f"rige desde {p.vigente_desde}"
        cuerpo.append(f"[{fragmento.fragment_id}] {p.rotulo} ({rige})")
        cuerpo.append(entrada.cuerpo)
        cuerpo.append("")

    recortada = len(caben) < len(entradas)
    redaccion = f"Redacción vigente el {fecha}" + (" (hoy)" if es_hoy else "; NO es necesariamente la de hoy")
    cabecera = [
        f"{nombre} — {titulo} ({cabeza.norma_id})",
        f"Ámbito: {ambito.describir()}. {redaccion}.",
        f"Fuente: https://www.boe.es/buscar/act.php?id={cabeza.norma_id}",
        f"{len(caben)} preceptos, unos {_miles(usados)} tokens. Cada precepto lleva su identificador citable [F#]: "
        "cita ese, no esta lectura.",
    ]
    avisos: list[str] = []
    if recortada:
        faltan = entradas[len(caben) :]
        aviso = (
            f"LECTURA RECORTADA por el tope de {_miles(limite)} tokens: se muestran {len(caben)} de {len(entradas)} "
            f"preceptos. Falta desde «{faltan[0].precepto.rotulo}» hasta «{faltan[-1].precepto.rotulo}»."
        )
        cabecera.insert(0, aviso)
        partes = _partes_que_faltan(faltan)
        avisos.append(
            aviso
            + (f" Partes sin leer: {'; '.join(partes)}." if partes else "")
            + " Pídelas con un ámbito más estrecho (`titulo`, `capitulo` o `disposiciones`) o lee artículos sueltos "
            "con leer_articulo."
        )
    if no_existian:
        avisos.append(f"{no_existian} preceptos del ámbito aún no existían el {fecha} y no aparecen.")
    if futuras:
        avisos.append(
            f"{futuras} preceptos del ámbito tienen una redacción posterior al {fecha}"
            + (" que aún no está en vigor" if es_hoy else "")
            + ": pídela con `fecha` si la pregunta es sobre ese periodo."
        )

    contenido = "\n".join(cabecera) + "\n\n" + "\n".join(cuerpo).rstrip()
    if avisos:
        contenido += "\n\n" + "\n".join(avisos)
    resumen = f"{nombre}, {ambito.describir()}: {len(caben)} preceptos, ~{usados} tokens"
    if recortada:
        resumen += f" (recortada, faltan {len(entradas) - len(caben)})"
    if citas:
        resumen += f"; {citas[0]}–{citas[-1]}" if len(citas) > 1 else f"; {citas[0]}"
    return Lectura(contenido, resumen)


def _partes_que_faltan(faltan: Sequence[_Entrada]) -> list[str]:
    """Los títulos (o bloques de disposiciones) que la lectura no llegó a mostrar, en orden y sin repetir."""
    partes: list[str] = []
    for entrada in faltan:
        p = entrada.precepto
        clase = _clase_de_disposicion(p.titulo) if not p.jerarquia else None
        parte = p.jerarquia[0] if p.jerarquia else f"DISPOSICIONES {clase.upper()}" if clase else ""
        if parte and parte not in partes:
            partes.append(parte)
    return partes[:30]


def _sin_ambito(indice: Sequence[Any], ambito: _Ambito) -> str:
    """El error de un ámbito que no casa con nada, con los títulos (o las clases de disposición) que sí hay."""
    if ambito.disposiciones is not None:
        clases = sorted({c for p in indice if (c := _clase_de_disposicion(p.titulo)) and c != "otras"})
        disponibles = ", ".join(clases) or "ninguna"
        return f"La norma no tiene {ambito.describir()}. Clases de disposición que tiene: {disponibles}."
    titulos: list[str] = []
    for p in indice:
        if p.jerarquia and p.jerarquia[0] not in titulos:
            titulos.append(p.jerarquia[0])
    lista = "\n".join(f"- {t}" for t in titulos[:40]) or "(la norma no tiene títulos)"
    return f"La norma no tiene {ambito.describir()}. Sus títulos:\n{lista}\nMira los capítulos con indice_norma."
