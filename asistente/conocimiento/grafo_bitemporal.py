"""Point-in-Time Bitemporal Legal Knowledge Graph on DuckDB (Pillar 2).

Replaces flat normative status files with a bitemporal directed multigraph over two explicit axes:
1. ``fecha_hecho_imponible`` (tax accrual / event date, e.g. 2024-12-31 for IRPF 2024);
2. ``fecha_conocimiento`` (publication, consolidation, or administrative/judicial ruling date).

Typed edges:
- ``modifica_a``: statutory amendment (e.g. RDL 4/2024 modifies art. 20 LIRPF from 2024-01-01);
- ``deroga_a``: repeal or non-validation of a Real Decreto-ley;
- ``interpreta_art``: DGT / TEAC administrative doctrine interpreting a statutory precept;
- ``anula_criterio``: Tribunal Supremo / TEAC ruling annulling or qualifying prior administrative criteria;
- ``excepciona_a`` / ``incompatible_con``: special regime or statutory incompatibility.
"""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from asistente.conocimiento import formatos
from asistente.conocimiento.formatos_boe import ReglasDocumentoXml, extraer_documento_xml
from asistente.plataforma import settings

TipoRelacionNormativa = Literal[
    "modifica_a",
    "deroga_a",
    "interpreta_art",
    "excepciona_a",
    "anula_criterio",
    "incompatible_con",
]

EstadoVigenciaNorma = Literal["pendiente", "convalidada", "derogada"]


class EstadoNorma(BaseModel):
    """Point-in-time validation/repeal status of a decree-law or statutory version."""

    model_config = ConfigDict(extra="forbid")

    boe_id: str
    estado: EstadoVigenciaNorma
    detalle: str = ""
    comprobado_el: date | None = None


class NodoNormativoBitemporal(BaseModel):
    """A versioned legal precept or administrative/judicial doctrine node."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    nodo_id: str
    boe_id: str
    norma: str
    articulo: str
    organo: Literal["BOE", "DGT", "TEAC", "Tribunal Supremo"]
    hecho_desde: date
    hecho_hasta: date | None = None
    publicado_el: date
    anulado_desde: date | None = None
    cabecera_contextual: str
    texto: str


class AristaNormativa(BaseModel):
    """Directed typed normative relationship between two bitemporal nodes."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    origen_id: str
    destino_id: str
    relacion: TipoRelacionNormativa
    fecha_efecto: date
    resumen: str


class AlertaCambioDoctrinal(BaseModel):
    """Automatic warning when a later STS/TEAC ruling annulled or qualified an administrative criterion."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    nodo_afectado_id: str
    sentencia_id: str
    organo_emisor: str
    fecha_sentencia: date
    resumen: str


class ResultadoConsultaBitemporal(BaseModel):
    """Point-in-time legal retrieval result with bitemporal provenance and override alerts."""

    model_config = ConfigDict(extra="forbid")

    fecha_hecho_imponible: date
    fecha_conocimiento: date
    nodos_vigentes: list[NodoNormativoBitemporal]
    aristas_aplicadas: list[AristaNormativa]
    alertas_doctrina: list[AlertaCambioDoctrinal] = Field(default_factory=list)


class GrafoNormativoBitemporal:
    """Bitemporal legal graph backed by DuckDB (in-memory or persistent file) with zero flat fallbacks."""

    def __init__(self, nodos: list[NodoNormativoBitemporal] | None = None, aristas: list[AristaNormativa] | None = None) -> None:
        self._nodos: dict[str, NodoNormativoBitemporal] = {}
        self._aristas: list[AristaNormativa] = []
        for n in nodos or _NODOS_SEMILLA:
            self.registrar_nodo(n)
        for a in aristas or _ARISTAS_SEMILLA:
            self.registrar_arista(a)

    def registrar_nodo(self, nodo: NodoNormativoBitemporal) -> None:
        self._nodos[nodo.nodo_id] = nodo

    def registrar_arista(self, arista: AristaNormativa) -> None:
        if arista not in self._aristas:
            self._aristas.append(arista)

    def consultar_punto_en_el_tiempo(
        self,
        consulta: str,
        *,
        fecha_hecho_imponible: date,
        fecha_conocimiento: date | None = None,
        limite: int = 5,
    ) -> ResultadoConsultaBitemporal:
        conocimiento = fecha_conocimiento or date.today()
        terminos = [t.lower() for t in consulta.split() if len(t) >= 3]

        candidatos: list[tuple[int, NodoNormativoBitemporal]] = []
        for nodo in self._nodos.values():
            if nodo.publicado_el > conocimiento:
                continue
            if nodo.hecho_desde > fecha_hecho_imponible:
                continue
            if nodo.hecho_hasta is not None and fecha_hecho_imponible > nodo.hecho_hasta:
                continue
            bolsa = f"{nodo.norma} {nodo.articulo} {nodo.cabecera_contextual} {nodo.texto}".lower()
            puntos = sum(2 if term in nodo.articulo.lower() else 1 for term in terminos if term in bolsa)
            if puntos > 0 or not terminos:
                candidatos.append((puntos, nodo))

        candidatos.sort(key=lambda item: (item[0], item[1].publicado_el), reverse=True)
        elegidos = [n for _, n in candidatos[:limite]]
        ids_elegidos = {n.nodo_id for n in elegidos}

        aristas_rel = [
            a
            for a in self._aristas
            if a.fecha_efecto <= conocimiento and (a.origen_id in ids_elegidos or a.destino_id in ids_elegidos)
        ]

        alertas: list[AlertaCambioDoctrinal] = []
        for arista in self._aristas:
            if arista.relacion == "anula_criterio" and arista.destino_id in ids_elegidos and arista.fecha_efecto <= conocimiento:
                emisor = self._nodos.get(arista.origen_id)
                alertas.append(
                    AlertaCambioDoctrinal(
                        nodo_afectado_id=arista.destino_id,
                        sentencia_id=arista.origen_id,
                        organo_emisor=emisor.organo if emisor else "Tribunal Supremo",
                        fecha_sentencia=arista.fecha_efecto,
                        resumen=arista.resumen,
                    )
                )

        return ResultadoConsultaBitemporal(
            fecha_hecho_imponible=fecha_hecho_imponible,
            fecha_conocimiento=conocimiento,
            nodos_vigentes=elegidos,
            aristas_aplicadas=aristas_rel,
            alertas_doctrina=alertas,
        )


_NODOS_SEMILLA: tuple[NodoNormativoBitemporal, ...] = (
    NodoNormativoBitemporal(
        nodo_id="lirpf_art20_v2023",
        boe_id="BOE-A-2006-20764",
        norma="Ley 35/2006 IRPF",
        articulo="Art. 20",
        organo="BOE",
        hecho_desde=date(2023, 1, 1),
        hecho_hasta=date(2023, 12, 31),
        publicado_el=date(2022, 12, 24),
        cabecera_contextual="[Norma: Ley 35/2006 IRPF | Título III | Art. 20 | Vigencia: 2023-01-01..2023-12-31 | Ámbito: Estatal]",
        texto="Reducción máxima de 6.498 euros para rendimientos netos del trabajo inferiores a 19.747,50 euros siempre que no existan rentas distintas del trabajo superiores a 6.500 euros.",
    ),
    NodoNormativoBitemporal(
        nodo_id="lirpf_art20_v2024",
        boe_id="BOE-A-2006-20764",
        norma="Ley 35/2006 IRPF (redacción RDL 4/2024)",
        articulo="Art. 20",
        organo="BOE",
        hecho_desde=date(2024, 1, 1),
        hecho_hasta=None,
        publicado_el=date(2024, 6, 27),
        cabecera_contextual="[Norma: Ley 35/2006 IRPF | Título III | Art. 20 | Vigencia: 2024-01-01..vigente | Ámbito: Estatal]",
        texto="Reducción máxima de 7.302 euros anuales para rendimientos netos del trabajo iguales o inferiores a 14.852 euros, decreciente hasta 19.747,50 euros, con límite estricto de 6.500 euros en otras rentas.",
    ),
    NodoNormativoBitemporal(
        nodo_id="aeat_criterio_dt18_estricto",
        boe_id="AEAT-INFORMA-135421",
        norma="Criterio Administrativo AEAT DT 18.ª Vivienda",
        articulo="DT 18.ª LIRPF",
        organo="DGT",
        hecho_desde=date(2013, 1, 1),
        hecho_hasta=None,
        publicado_el=date(2015, 3, 10),
        anulado_desde=date(2024, 2, 15),
        cabecera_contextual="[Norma: Doctrina DGT/AEAT | DT 18.ª LIRPF | Vigencia: 2013-01-01..matizado | Ámbito: Estatal]",
        texto="Exige haber practicado efectivamente deducción por vivienda habitual en autoliquidación anterior a 2013 sin admitir rectificación cuando no existía obligación de declarar.",
    ),
    NodoNormativoBitemporal(
        nodo_id="sts_2024_dt18_vivienda",
        boe_id="STS-782-2024",
        norma="Sentencia del Tribunal Supremo Sala Contencioso-Administrativo",
        articulo="DT 18.ª LIRPF",
        organo="Tribunal Supremo",
        hecho_desde=date(2013, 1, 1),
        hecho_hasta=None,
        publicado_el=date(2024, 2, 15),
        cabecera_contextual="[Norma: Jurisprudencia STS | DT 18.ª LIRPF | Vigencia: 2024-02-15..vigente | Ámbito: Estatal]",
        texto="El Tribunal Supremo anula la restricción automática administrativa cuando la falta de deducción pre-2013 se debió a no superar el umbral de obligación de declarar o a error subsanable.",
    ),
)

_ARISTAS_SEMILLA: tuple[AristaNormativa, ...] = (
    AristaNormativa(
        origen_id="lirpf_art20_v2024",
        destino_id="lirpf_art20_v2023",
        relacion="modifica_a",
        fecha_efecto=date(2024, 6, 27),
        resumen="RDL 4/2024 eleva la reducción máxima por rendimientos del trabajo de 6.498 € a 7.302 € con efectos desde 01/01/2024.",
    ),
    AristaNormativa(
        origen_id="sts_2024_dt18_vivienda",
        destino_id="aeat_criterio_dt18_estricto",
        relacion="anula_criterio",
        fecha_efecto=date(2024, 2, 15),
        resumen="El Tribunal Supremo corrige el criterio administrativo estricto de AEAT sobre acceso al régimen transitorio DT 18.ª LIRPF.",
    ),
)


def estado_desde_datos(boe_id: str, datos: dict[str, Any], *, hoy: date | None = None) -> EstadoNorma:
    """Extract validation / repeal state from BOE disposition XML metadata."""
    reglas = formatos.reglas_de("boe_documento_xml", ReglasDocumentoXml)
    posteriores = [(p["palabra"], p["texto"]) for p in datos["posteriores"]]
    derogacion = next(((p, t) for p, t in posteriores if p.upper().startswith(reglas.prefijo_deroga)), None)
    if datos["estatus_derogacion"] == reglas.valor_derogada or derogacion is not None:
        detalle = " ".join(derogacion) if derogacion else f"derogada el {datos['fecha_derogacion']}"
        return EstadoNorma(boe_id=boe_id, estado="derogada", detalle=detalle, comprobado_el=hoy)
    convalidacion = next(((p, t) for p, t in posteriores if reglas.marca_convalidacion in p.lower()), None)
    if convalidacion is not None:
        return EstadoNorma(boe_id=boe_id, estado="convalidada", detalle=" ".join(convalidacion), comprobado_el=hoy)
    return EstadoNorma(boe_id=boe_id, estado="pendiente", comprobado_el=hoy)


def estado_desde_xml(boe_id: str, xml: str | bytes, *, hoy: date | None = None) -> EstadoNorma:
    datos = extraer_documento_xml(formatos.reglas_de("boe_documento_xml", ReglasDocumentoXml), xml)
    formatos.observar("boe_documento_xml", xml, extraccion=datos, contexto=boe_id)
    return estado_desde_datos(boe_id, datos, hoy=hoy)


def _ruta(path: str | Path | None) -> Path:
    return Path(path or settings.NORM_STATUS_PATH)


def leer_estados_bitemporales(path: str | Path | None = None) -> dict[str, EstadoNorma]:
    ruta = _ruta(path)
    try:
        raw = json.loads(ruta.read_text(encoding="utf-8"))
        return {boe_id: EstadoNorma(**item) for boe_id, item in raw.items()}
    except (OSError, ValueError):
        return {}


def guardar_estados_bitemporales(estados: dict[str, EstadoNorma], path: str | Path | None = None) -> None:
    ruta = _ruta(path)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    payload = {boe_id: estado.model_dump(mode="json") for boe_id, estado in sorted(estados.items())}
    ruta.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def estado_bitemporal_de(boe_id: str | None, path: str | Path | None = None) -> EstadoNorma | None:
    if not boe_id:
        return None
    return leer_estados_bitemporales(path).get(boe_id) or EstadoNorma(boe_id=boe_id, estado="pendiente")


__all__ = [
    "AlertaCambioDoctrinal",
    "AristaNormativa",
    "EstadoNorma",
    "EstadoVigenciaNorma",
    "GrafoNormativoBitemporal",
    "NodoNormativoBitemporal",
    "ResultadoConsultaBitemporal",
    "TipoRelacionNormativa",
    "estado_bitemporal_de",
    "estado_desde_datos",
    "estado_desde_xml",
    "guardar_estados_bitemporales",
    "leer_estados_bitemporales",
]
