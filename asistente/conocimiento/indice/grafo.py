"""El grafo de la norma: qué artículo remite a cuál, qué reglamento desarrolla qué ley y qué doctrina cita qué
artículo, con la vigencia de cada versión. Todo sale del texto, sin modelo.

Tres piezas:

* **Extracción** (en la ingesta): :func:`referencias_de_norma` lee cada versión de cada artículo de una norma y
  sus enlaces explícitos; :func:`referencias_de_doctrina` lee los fragmentos de una consulta de la DGT, una
  resolución del TEAC o una sentencia. Ambas devuelven ``FilaReferencia`` sin resolver la norma de destino.
* **Construcción** (:func:`construir_grafo`): con los títulos de las normas del índice (``boe.normas.Catalogo``)
  resuelve cada referencia a un id del BOE, decide el tipo de arista (``remite``, ``desarrolla``, ``interpreta``)
  y guarda el grafo entero. Es barata (no hay regex: las referencias ya están extraídas) y se lanza sola cuando
  la ingesta dejó el grafo pendiente.
* **Consulta** (:class:`NavegadorNorma`): las remisiones salientes y entrantes de un artículo, la doctrina que lo
  cita, lo que lo desarrolla y la búsqueda literal dentro de una norma, todo en una fecha.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
import json
import logging
import re
import threading
from typing import Any

from asistente.conocimiento.boe.bloques import Norma, numero_de_articulo
from asistente.conocimiento.boe.normas import Catalogo, FichaNorma
from asistente.conocimiento.boe.referencias import (
    NormaRef,
    Referencia,
    disposicion_de,
    norma_principal,
    plano,
    referencias,
    referencias_doctrina,
    titulo_canonico,
)
from asistente.conocimiento.indice.almacen import AristaNorma, FilaReferencia, IndiceHibrido, Precepto

logger = logging.getLogger(__name__)

TIPOS_DE_ARISTA = ("remite", "desarrolla", "interpreta")


# ------------------------------------------------------------------------------------------------- extracción


def _fila_de_referencia(
    r: Referencia, *, fuente: str, origen_tipo: str, origen: str, metodo: str = "texto", **extra: Any
) -> FilaReferencia:
    return FilaReferencia(
        fuente=fuente,
        origen_tipo=origen_tipo,
        origen=origen,
        metodo=metodo,
        norma_clave=r.norma.clave,
        norma_texto=r.norma.texto,
        articulo=r.articulo,
        disposicion=r.disposicion,
        apartado=r.apartado,
        bloque=r.bloque,
        cita=r.cita,
        origen_apartado=r.origen_apartado,
        **extra,
    )


def referencias_de_texto(texto: str, *, articulo_propio: str | None) -> list[Referencia]:
    """Las referencias de una versión de un artículo (las sin norma son a la propia norma)."""
    return referencias(texto, articulo_propio=articulo_propio, propia=True)


def referencias_de_norma(norma: Norma, fuente: str) -> list[FilaReferencia]:
    """Las referencias de todas las versiones de todos los preceptos de ``norma``, y sus enlaces explícitos."""
    filas: list[FilaReferencia] = []
    for bloque in norma.preceptos:
        for version in bloque.versiones:
            comun: dict[str, Any] = {
                "fuente": fuente,
                "origen_tipo": "precepto",
                "origen": norma.boe_id,
                "origen_bloque": bloque.bloque_id,
                "vigente_desde": version.vigente_desde,
                "vigente_hasta": version.vigente_hasta,
            }
            for r in referencias_de_texto(version.texto, articulo_propio=bloque.numero):
                filas.append(_fila_de_referencia(r, **comun))
            for enlace in version.enlaces:
                if enlace.norma_id == norma.boe_id and enlace.bloque_id == bloque.bloque_id:
                    continue
                numero = numero_de_articulo(enlace.texto.strip()) if enlace.texto else None
                disposicion = disposicion_de(enlace.texto) if numero is None else None
                filas.append(
                    FilaReferencia(
                        metodo="enlace",
                        norma_clave=f"boe:{enlace.norma_id}",
                        norma_texto=_norma_del_enlace(enlace.texto),
                        origen_apartado=enlace.apartado,
                        articulo=numero,
                        disposicion=disposicion,
                        bloque=enlace.bloque_id,
                        cita=enlace.texto[:240],
                        **comun,
                    )
                )
    return filas


_ARTICULO_DEL_ENLACE = re.compile(
    r"^(?:los\s+|el\s+|la\s+)?(?:art[íi]culos?|disposici[óo]n)\b.*?\s(?:del|de\s+la|de)\s+(?=[A-ZÁÉÍÓÚ])", re.IGNORECASE
)


def _norma_del_enlace(texto: str) -> str:
    """«artículo 42 del Código de Comercio» → «Código de Comercio»: the norm a link's words name."""
    return _ARTICULO_DEL_ENLACE.sub("", texto.strip(), count=1).strip() or texto.strip()


def resumen_remisiones(filas: Iterable[FilaReferencia]) -> tuple[tuple[str, str | None], ...]:
    """(destino, otra norma o None) de una versión, para el pie de ``leer_articulo``: «68.1», «art. 20 de …»."""
    vistas: dict[tuple[str, str | None], None] = {}
    for f in filas:
        if f.articulo:
            destino = f.articulo + (f".{f.apartado}" if f.apartado else "")
        elif f.disposicion:
            destino = f.disposicion.lower()
        else:
            continue
        otra = None if f.norma_clave == "propia" else (f.norma_texto or f.norma_clave)
        vistas.setdefault((destino, otra), None)
    return tuple(vistas)


@dataclass(frozen=True)
class DocumentoDoctrina:
    """Lo que la ingesta sabe de un documento de doctrina para hacerlo origen de aristas."""

    clave: str  # «DGT:V0058-25»
    titulo: str
    fecha: str  # ISO o ''


def documento_de(metadatos: dict[str, Any], texto: str = "") -> DocumentoDoctrina | None:
    from asistente.conocimiento.doctrine.citas import identify_document

    doc = identify_document(metadatos, texto)
    if doc is None:
        return None
    return DocumentoDoctrina(clave=doc.clave, titulo=doc.titulo, fecha=doc.fecha.isoformat() if doc.fecha else "")


def referencias_de_doctrina(fragmentos: Iterable[Any]) -> tuple[list[FilaReferencia], list[str]]:
    """Las referencias a artículos de los fragmentos de doctrina de un lote, y los ids de esos fragmentos.

    Cada fragmento es un ``FragmentoRecuperado`` o un ``almacen.Fragmento`` (``texto``, ``metadatos`` y su id). Lo
    que no es doctrina (leyes, páginas de la AEAT) se ignora. «La Ley del Impuesto» se lee como la primera ley que
    nombra el documento, en cualquiera de sus fragmentos.
    """
    por_documento: dict[str, list[tuple[str, str, dict[str, Any]]]] = {}
    for f in fragmentos:
        metadatos = dict(getattr(f, "metadatos", None) or {})
        chunk_id = str(getattr(f, "chunk_id", None) or getattr(f, "id", None) or metadatos.get("chunk_id") or "")
        if not chunk_id:
            continue
        clave = str(metadatos.get("source_file") or metadatos.get("source_url") or metadatos.get("source") or chunk_id)
        por_documento.setdefault(clave, []).append((chunk_id, str(getattr(f, "texto", "") or ""), metadatos))
    filas: list[FilaReferencia] = []
    ids: list[str] = []
    for fuente, trozos in por_documento.items():
        doc = documento_de(trozos[0][2], " ".join(t for _c, t, _m in trozos[:2]))
        if doc is None:
            continue
        # The first chunk carries the header (the DGT's «Normativa» field): «la Ley del Impuesto» in every chunk.
        principal = norma_principal(trozos[0][1])
        for chunk_id, texto, _metadatos in trozos:
            ids.append(chunk_id)
            for r in referencias_doctrina(texto, principal=principal):
                filas.append(
                    _fila_de_referencia(
                        r,
                        fuente=fuente,
                        origen_tipo="doctrina",
                        origen=doc.clave,
                        metodo=r.forma,
                        origen_titulo=doc.titulo,
                        vigente_desde=doc.fecha,
                        chunk_id=chunk_id,
                    )
                )
    return filas, ids


def referencias_guardadas(indice: IndiceHibrido) -> list[FilaReferencia]:
    """Las referencias de todo lo que el índice ya guarda: las versiones de los artículos y los fragmentos de
    doctrina. Para migrar un índice del esquema 2 sin releer el corpus."""
    filas: list[FilaReferencia] = []
    for p in indice.consultar(
        "SELECT fuente, norma_id, bloque_id, numero, vigente_desde, vigente_hasta, texto FROM preceptos "
        "ORDER BY norma_id, orden, vigente_desde"
    ):
        for r in referencias_de_texto(p["texto"], articulo_propio=p["numero"]):
            filas.append(
                _fila_de_referencia(
                    r,
                    fuente=p["fuente"],
                    origen_tipo="precepto",
                    origen=p["norma_id"],
                    origen_bloque=p["bloque_id"],
                    vigente_desde=p["vigente_desde"],
                    vigente_hasta=p["vigente_hasta"],
                )
            )
    doctrina, _ids = referencias_de_doctrina(fragmento for fragmento, _v in indice.recorrer())
    return filas + doctrina


# ----------------------------------------------------------------------------------------------- construcción


@dataclass
class InformeGrafo:
    referencias: int = 0
    aristas: int = 0
    sin_resolver: int = 0
    por_tipo: dict[str, int] = field(default_factory=dict)
    desarrollos: list[tuple[str, str]] = field(default_factory=list)


def catalogo_de(indice: IndiceHibrido) -> Catalogo:
    return Catalogo.de(FichaNorma.desde_titulo(boe, titulo, sigla) for boe, sigla, titulo in indice.fichas_de_normas())


def resolver_aristas(catalogo: Catalogo, filas: Iterable[FilaReferencia]) -> list[AristaNorma]:
    """Cada referencia como arista: su norma de destino resuelta y su tipo. Sin repetir la misma arista de la misma
    versión (un enlace del BOE y la frase que lo contiene son una sola, y el enlace da el bloque exacto)."""
    aristas: dict[tuple[Any, ...], AristaNorma] = {}
    for f in filas:
        if f.origen_tipo == "doctrina":
            destino = catalogo.resolver(NormaRef(f.norma_clave, f.norma_texto), origen="")
            tipo = "interpreta"
        else:
            destino = catalogo.resolver(NormaRef(f.norma_clave, f.norma_texto), origen=f.origen)
            tipo = (
                "desarrolla"
                if destino and destino != f.origen and catalogo.desarrolla(f.origen) == destino
                else "remite"
            )
        arista = AristaNorma(
            tipo=tipo,
            origen_tipo=f.origen_tipo,
            origen=f.origen,
            metodo=f.metodo,
            origen_bloque=f.origen_bloque,
            origen_apartado=f.origen_apartado,
            origen_titulo=f.origen_titulo,
            vigente_desde=f.vigente_desde,
            vigente_hasta=f.vigente_hasta,
            destino=destino,
            destino_texto="" if f.norma_clave == "propia" else f.norma_texto,
            destino_articulo=f.articulo,
            destino_disposicion=titulo_canonico(f.disposicion) if f.disposicion else None,
            destino_apartado=f.apartado,
            destino_bloque=f.bloque,
            cita=f.cita,
            chunk_id=f.chunk_id,
        )
        clave = (
            arista.origen,
            arista.origen_bloque,
            arista.chunk_id,
            arista.vigente_desde,
            arista.destino or plano(arista.destino_texto),
            arista.destino_articulo,
            arista.destino_disposicion,
            arista.destino_apartado,
        )
        previa = aristas.get(clave)
        if previa is None:
            aristas[clave] = arista
        elif arista.destino_bloque and not previa.destino_bloque:
            aristas[clave] = replace(previa, destino_bloque=arista.destino_bloque, metodo="enlace")
        elif previa.metodo == "encabezado" and arista.metodo == "texto":
            # A consultation's header lists the article; its body says what it holds about it.
            aristas[clave] = arista
    # A link of the BOE names the norm exactly; the sentence around it may name it in words the catalog cannot
    # resolve («artículo 42 del Código de Comercio»): that unresolved twin of a link is the same edge.
    enlazados = {
        (a.origen, a.origen_bloque, a.vigente_desde, a.destino_articulo, a.destino_disposicion)
        for a in aristas.values()
        if a.metodo == "enlace" and a.destino
    }
    return [
        a
        for a in aristas.values()
        if a.destino is not None
        or a.metodo == "enlace"
        or (a.origen, a.origen_bloque, a.vigente_desde, a.destino_articulo, a.destino_disposicion) not in enlazados
    ]


def construir_grafo(indice: IndiceHibrido) -> InformeGrafo:
    """Rehace el grafo entero a partir de las referencias guardadas y los títulos de las normas del índice."""
    catalogo = catalogo_de(indice)
    filas = indice.referencias()
    if not filas and indice.solo_lectura:
        # A read-only index of schema 2: the references are extracted from the stored text, in memory.
        filas = referencias_guardadas(indice)
    aristas = resolver_aristas(catalogo, filas)
    desarrollos = sorted({(r, ley) for r in catalogo.fichas if (ley := catalogo.desarrolla(r)) is not None})
    indice.guardar_grafo(aristas, desarrollos)
    informe = InformeGrafo(referencias=len(filas), aristas=len(aristas), desarrollos=desarrollos)
    for a in aristas:
        informe.por_tipo[a.tipo] = informe.por_tipo.get(a.tipo, 0) + 1
        informe.sin_resolver += a.destino is None
    logger.info(
        "Grafo de la norma: %d referencias, %d aristas (%s), %d sin norma identificada.",
        informe.referencias,
        informe.aristas,
        ", ".join(f"{n} {t}" for t, n in sorted(informe.por_tipo.items())),
        informe.sin_resolver,
    )
    return informe


# --------------------------------------------------------------------------------------------------- consulta


def _en_fecha(fecha: str | None, alias: str = "") -> tuple[str, list[str]]:
    """La condición SQL «la versión del origen regía en ``fecha``» (sin fecha: la vigente hoy)."""
    p = f"{alias}." if alias else ""
    if fecha is None:
        return f"{p}vigente_hasta IS NULL", []
    return f"{p}vigente_desde <= ? AND ({p}vigente_hasta IS NULL OR ? < {p}vigente_hasta)", [fecha, fecha]


@dataclass(frozen=True)
class Destino:
    """Un artículo (o una disposición) de destino, con su rótulo cuando el índice tiene la norma."""

    arista: AristaNorma
    rotulo: str = ""  # «Artículo 68. Deducciones.»; '' si la norma no está en el índice
    sigla: str = ""
    existe: bool = True  # False: la norma está en el índice pero no tiene ese precepto en la fecha pedida


@dataclass(frozen=True)
class Coincidencia:
    precepto: Precepto
    parrafos: tuple[str, ...]


class NavegadorNorma:
    """Las consultas del grafo de la norma sobre un índice. Rehace el grafo si la ingesta lo dejó pendiente."""

    def __init__(self, indice: IndiceHibrido) -> None:
        self._indice = indice
        self._catalogo: Catalogo | None = None
        # The agent, the researcher's threads and the council share one searcher: one rebuild at a time.
        self._cerrojo = threading.Lock()

    def _asegurar(self) -> None:
        if not self._indice.grafo_pendiente:
            return
        with self._cerrojo:
            if self._indice.grafo_pendiente:
                construir_grafo(self._indice)
                self._catalogo = None

    @property
    def catalogo(self) -> Catalogo:
        self._asegurar()
        if self._catalogo is None:
            self._catalogo = catalogo_de(self._indice)
        return self._catalogo

    def resolver_norma(self, referencia: str) -> str | None:
        return self._indice.resolver_norma(referencia)

    def nombre(self, norma_id: str | None, texto: str = "") -> str:
        ficha = self.catalogo.ficha(norma_id) if norma_id else None
        if ficha is not None:
            return ficha.nombre_corto
        return texto or norma_id or "otra norma"

    def precepto(
        self, norma_id: str, *, articulo: str | None = None, disposicion: str | None = None, fecha: str | None = None
    ) -> Precepto | None:
        if articulo is not None:
            return self._indice.precepto(norma_id, numero=articulo, fecha=fecha)
        if disposicion is not None:
            return self._indice.precepto(norma_id, titulo=disposicion, fecha=fecha)
        return None

    def versiones(
        self, norma_id: str, *, articulo: str | None = None, disposicion: str | None = None
    ) -> list[Precepto]:
        if articulo is not None:
            return self._indice.versiones(norma_id, numero=articulo)
        return self._indice.versiones(norma_id, titulo=disposicion) if disposicion is not None else []

    @staticmethod
    def _arista(fila: Any) -> AristaNorma:
        return AristaNorma(**{k: fila[k] for k in AristaNorma.__dataclass_fields__})

    def destino(self, arista: AristaNorma, fecha: str | None) -> Destino:
        """El rótulo del artículo al que va ``arista`` en ``fecha``, si su norma está en el índice."""
        if arista.destino is None or self.catalogo.ficha(arista.destino) is None:
            return Destino(arista)
        sigla = self.nombre(arista.destino)
        precepto: Precepto | None = None
        if arista.destino_bloque:
            precepto = self._indice.precepto(arista.destino, bloque_id=arista.destino_bloque, fecha=fecha)
        if precepto is None and arista.destino_articulo:
            precepto = self._indice.precepto(arista.destino, numero=arista.destino_articulo, fecha=fecha)
        if precepto is None and arista.destino_disposicion:
            precepto = self._indice.precepto(arista.destino, titulo=arista.destino_disposicion, fecha=fecha)
        if precepto is None or precepto.sin_contenido:
            return Destino(arista, sigla=sigla, existe=False)
        return Destino(arista, rotulo=precepto.rotulo, sigla=sigla)

    def salientes(
        self, norma_id: str, bloque_id: str, *, fecha: str | None = None, tipos: Sequence[str] = TIPOS_DE_ARISTA
    ) -> list[AristaNorma]:
        """Las aristas que salen de la versión de un precepto vigente en ``fecha`` (hoy, sin ella)."""
        self._asegurar()
        condicion, parametros = _en_fecha(fecha)
        filas = self._indice.consultar(
            f"SELECT * FROM aristas WHERE origen = ? AND origen_bloque = ? AND {condicion} "
            f"AND tipo IN ({','.join('?' * len(tipos))}) ORDER BY id",
            [norma_id, bloque_id, *parametros, *tipos],
        )
        return [self._arista(f) for f in filas]

    def entrantes(
        self,
        precepto: Precepto,
        *,
        fecha: str | None = None,
        tipos: Sequence[str] = ("remite", "desarrolla"),
        apartado: str | None = None,
    ) -> list[AristaNorma]:
        """Las aristas que llegan a ``precepto`` desde las versiones de otros textos vigentes en ``fecha``.

        La doctrina (``interpreta``) no se filtra por fecha: una consulta posterior que interpreta la misma redacción
        sigue sirviendo. :meth:`redaccion_interpretada` dice a qué redacción se refiere cada una.
        """
        self._asegurar()
        destino = ["destino_bloque = ?"]
        valores: list[Any] = [precepto.bloque_id]
        if precepto.numero:
            destino.append("destino_articulo = ?")
            valores.append(precepto.numero)
        else:
            destino.append("destino_disposicion = ?")
            valores.append(titulo_canonico(precepto.titulo))
        condicion, parametros = _en_fecha(fecha)
        sql = (
            f"SELECT * FROM aristas WHERE destino = ? AND ({' OR '.join(destino)}) "
            f"AND tipo IN ({','.join('?' * len(tipos))}) "
            f"AND (origen_tipo = 'doctrina' OR ({condicion})) "
            "AND NOT (origen = ? AND origen_bloque = ?) ORDER BY origen_tipo DESC, origen, origen_bloque, id"
        )
        filas = self._indice.consultar(
            sql, [precepto.norma_id, *valores, *tipos, *parametros, precepto.norma_id, precepto.bloque_id]
        )
        aristas = [self._arista(f) for f in filas]
        if apartado:
            prefijo = apartado.strip().rstrip(".")
            aristas = [
                a
                for a in aristas
                if not a.destino_apartado or a.destino_apartado.split(".")[0] == prefijo.split(".")[0]
            ]
        return aristas

    def doctrina(self, precepto: Precepto, *, apartado: str | None = None) -> list[AristaNorma]:
        """La doctrina que cita ``precepto``, de la más reciente a la más antigua, un documento una vez."""
        aristas = self.entrantes(precepto, tipos=("interpreta",), apartado=apartado)
        por_documento: dict[str, AristaNorma] = {}
        for a in aristas:
            previa = por_documento.get(a.origen)
            # The header of a consultation lists the articles; the body says what it holds about them: prefer it.
            if previa is None or (previa.metodo == "encabezado" and a.metodo != "encabezado"):
                por_documento[a.origen] = a
        return sorted(por_documento.values(), key=lambda a: (a.vigente_desde or "", a.origen), reverse=True)

    def redaccion_interpretada(self, arista: AristaNorma, precepto: Precepto) -> str:
        """Cómo se sitúa la fecha de un documento de doctrina frente a la versión ``precepto`` del artículo."""
        fecha = arista.vigente_desde
        if not fecha:
            return "sin fecha"
        if fecha < precepto.vigente_desde:
            return f"anterior a esta redacción (en vigor desde el {precepto.vigente_desde})"
        if precepto.vigente_hasta and fecha >= precepto.vigente_hasta:
            return f"posterior a esta redacción (que rigió hasta el {precepto.vigente_hasta})"
        return "sobre esta redacción"

    def desarrolla(self, norma_id: str) -> str | None:
        """La ley que desarrolla el reglamento ``norma_id``."""
        self._asegurar()
        filas = self._indice.consultar("SELECT ley FROM desarrollos WHERE reglamento = ?", [norma_id])
        return str(filas[0][0]) if filas else None

    def reglamentos(self, norma_id: str) -> list[str]:
        """Los reglamentos del índice que desarrollan la ley ``norma_id``."""
        self._asegurar()
        return [
            str(f[0]) for f in self._indice.consultar("SELECT reglamento FROM desarrollos WHERE ley = ?", [norma_id])
        ]

    def rotulo_de(self, norma_id: str, bloque_id: str, fecha: str | None) -> str:
        precepto = self._indice.precepto(norma_id, bloque_id=bloque_id, fecha=fecha)
        if precepto is None:
            versiones = self._indice.versiones(norma_id, bloque_id=bloque_id)
            precepto = versiones[-1] if versiones else None
        return precepto.rotulo if precepto is not None else bloque_id

    def fragmento(self, chunk_id: str) -> Any | None:
        """El fragmento de doctrina ``chunk_id`` del índice, como ``FragmentoRecuperado``."""
        from asistente.conocimiento.fragmento import FragmentoRecuperado

        filas = self._indice.consultar(
            "SELECT chunk_id, texto, metadatos FROM fragmentos WHERE chunk_id = ?", [chunk_id]
        )
        if not filas:
            return None
        return FragmentoRecuperado(texto=filas[0]["texto"], metadatos=json.loads(filas[0]["metadatos"]), id=chunk_id)

    def buscar_texto(
        self, norma_id: str, texto: str, *, fecha: str | None = None, exacto: bool = False, limite: int = 20
    ) -> list[Coincidencia]:
        """Los preceptos de ``norma_id`` vigentes en ``fecha`` cuyo texto contiene ``texto``, con los párrafos que lo
        contienen. Sin ``exacto`` la comparación ignora tildes, mayúsculas y espacios repetidos."""
        condicion, parametros = _en_fecha(fecha)
        filas = self._indice.consultar(
            f"SELECT * FROM preceptos WHERE norma_id = ? AND sin_contenido = 0 AND {condicion} ORDER BY orden",
            [norma_id, *parametros],
        )
        aguja = " ".join(texto.split()) if exacto else plano(texto)
        coincidencias: list[Coincidencia] = []
        for fila in filas:
            precepto = IndiceHibrido.precepto_de_fila(fila)
            parrafos = tuple(
                p for p in precepto.texto.split("\n") if aguja in (" ".join(p.split()) if exacto else plano(p))
            )
            rotulo = precepto.rotulo if exacto else plano(precepto.rotulo)
            if parrafos or aguja in rotulo:
                coincidencias.append(Coincidencia(precepto, parrafos))
                if len(coincidencias) >= limite:
                    break
        return coincidencias


__all__ = [
    "TIPOS_DE_ARISTA",
    "Coincidencia",
    "Destino",
    "DocumentoDoctrina",
    "InformeGrafo",
    "NavegadorNorma",
    "catalogo_de",
    "construir_grafo",
    "documento_de",
    "referencias_de_doctrina",
    "referencias_de_norma",
    "referencias_guardadas",
    "resolver_aristas",
    "resumen_remisiones",
]
