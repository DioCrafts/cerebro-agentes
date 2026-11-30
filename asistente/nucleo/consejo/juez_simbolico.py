"""Proof-Carrying Adversarial Deliberation & Deterministic Symbolic Judge (Pillar 5).

Upgrades the Council from free-form voting to a 3-role adversarial protocol:
1. ``VocalProponente``: formulates the optimal household strategy anchored strictly to
   ``{{cifra:<id_cifra>}}`` provenance nodes and ``[F#]`` bitemporal citations.
2. ``VocalInspectorHacienda`` (Red-Team): adversarial Spanish Tax Inspector searching exclusively
   for sanctionable contingencies (art. 191 LGT), unfulfilled formal requirements (art. 29 LIRPF
   exclusive asset affectation, art. 38 LIRPF 2-year reinvestment window, art. 33.5.f 2-month
   anti-application wash-sale rule), or contrary DGT/TEAC doctrine.
3. ``JuezSimbolicoDeterminista``: deterministically validates every argument's ``{{cifra:...}}``
   tokens against the Provenance Graph and ``[F#]`` citations against the Bitemporal Graph,
   pruning/invalidating any unsupported claim before issuing ``DictamenPortadorDePrueba``.
"""

from __future__ import annotations

from collections.abc import Mapping, Set
import hashlib
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

_RE_TOKEN_CIFRA = re.compile(r"\{\{\s*cifra\s*:\s*([a-zA-Z0-9_.-]+)\s*\}\}")
_RE_CITA = re.compile(r"\[(F\d+)\]")
_RE_IMPORTE_SUELTO = re.compile(r"(?<!\[)\b(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?\s*(?:€|euros?)\b", re.IGNORECASE)


class AlegacionVocal(BaseModel):
    """Single structured argument submitted by a Council vocal."""

    model_config = ConfigDict(extra="forbid")

    rol: Literal["vocal_proponente", "inspector_hacienda_red_team"]
    titulo: str
    tesis: str
    riesgo_sancion_art191_lgt: Literal["nulo", "leve_50pct", "grave_50_100pct", "muy_grave"] = "nulo"
    requisitos_formales_exigidos: list[str] = Field(default_factory=list)


class AlegacionAuditada(BaseModel):
    """Vocal argument after deterministic verification by the Symbolic Judge."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rol: Literal["vocal_proponente", "inspector_hacienda_red_team"]
    titulo: str
    tesis: str
    admitida_por_juez: bool
    tokens_cifra_verificados: list[str]
    citas_bitemporales_verificadas: list[str]
    motivo_inadmision: str | None = None
    riesgo_sancion_art191_lgt: str


class DictamenPortadorDePrueba(BaseModel):
    """Proof-Carrying Ruling emitted by the Deterministic Symbolic Judge."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    veredicto: Literal["estrategia_aprobada", "aprobada_con_salvaguardas_formales", "rechazada_por_riesgo_inspector"]
    sintesis_resolutiva: str
    alegaciones_auditadas: list[AlegacionAuditada]
    alegaciones_anuladas_por_alucinacion: int
    salvaguardas_obligatorias: list[str]
    condicion_cambio: str
    hash_prueba_simbolica_sha256: str


class JuezSimbolicoDeterminista:
    """Prunes any vocal argument whose figures or citations lack formal provenance."""

    def __init__(
        self,
        nodos_procedencia_validos: Mapping[str, str],
        citas_bitemporales_validas: Set[str],
        literales_legales_exentos: Set[str] | None = None,
    ) -> None:
        self._nodos = dict(nodos_procedencia_validos)
        self._citas = set(citas_bitemporales_validas)
        self._exentos = set(literales_legales_exentos or {"1.500 €", "250 €", "9.040 €", "22.000 €", "6.500 €", "3.400 €", "2.000 €"})

    def auditar_alegacion(self, alegacion: AlegacionVocal) -> AlegacionAuditada:
        tokens = _RE_TOKEN_CIFRA.findall(alegacion.tesis)
        citas = _RE_CITA.findall(alegacion.tesis)

        tokens_desconocidos = [t for t in tokens if t not in self._nodos]
        citas_desconocidas = [c for c in citas if c not in self._citas]

        enmascarado = _RE_TOKEN_CIFRA.sub("[CIFRA_OK]", alegacion.tesis)
        sueltos = [
            m.group(0).strip()
            for m in _RE_IMPORTE_SUELTO.finditer(enmascarado)
            if m.group(0).strip() not in self._exentos
        ]

        motivo: str | None = None
        if tokens_desconocidos:
            motivo = f"Inadmitida: referencia a nodo de cifra inexistente ({', '.join(tokens_desconocidos)})."
        elif citas_desconocidas:
            motivo = f"Inadmitida: cita normativa fuera del grafo bitemporal ({', '.join(citas_desconocidas)})."
        elif not citas:
            motivo = "Inadmitida: carece de anclaje normativo explícito [F#] vigente."
        elif sueltos:
            motivo = f"Inadmitida: contiene importes calculados sin token de procedencia ({', '.join(sueltos)})."

        return AlegacionAuditada(
            rol=alegacion.rol,
            titulo=alegacion.titulo,
            tesis=alegacion.tesis,
            admitida_por_juez=motivo is None,
            tokens_cifra_verificados=[t for t in tokens if t in self._nodos],
            citas_bitemporales_verificadas=[c for c in citas if c in self._citas],
            motivo_inadmision=motivo,
            riesgo_sancion_art191_lgt=alegacion.riesgo_sancion_art191_lgt,
        )

    def dictar_resolucion(
        self,
        alegaciones: list[AlegacionVocal],
        *,
        condicion_cambio: str,
    ) -> DictamenPortadorDePrueba:
        auditadas = [self.auditar_alegacion(a) for a in alegaciones]
        admitidas = [a for a in auditadas if a.admitida_por_juez]
        anuladas = len(auditadas) - len(admitidas)

        riesgos_graves = [
            a for a in admitidas if a.rol == "inspector_hacienda_red_team" and a.riesgo_sancion_art191_lgt in ("grave_50_100pct", "muy_grave")
        ]
        salvaguardas: list[str] = []
        for orig, aud in zip(alegaciones, auditadas, strict=True):
            if aud.admitida_por_juez:
                for req in orig.requisitos_formales_exigidos:
                    if req not in salvaguardas:
                        salvaguardas.append(req)

        if riesgos_graves:
            veredicto: Literal["estrategia_aprobada", "aprobada_con_salvaguardas_formales", "rechazada_por_riesgo_inspector"] = (
                "rechazada_por_riesgo_inspector"
            )
            sintesis = (
                "El Juez Simbólico estima la objeción del Inspector de Hacienda (Red-Team): existe contingencia "
                "sancionable conforme al art. 191 LGT. Se bloquea la estrategia hasta acreditar los requisitos formales."
            )
        elif salvaguardas:
            veredicto = "aprobada_con_salvaguardas_formales"
            sintesis = (
                "Estrategia fiscalmente óptima y aritméticamente verificada, sujeta al cumplimiento documental estricto "
                "de las salvaguardas señaladas por la Inspección."
            )
        else:
            veredicto = "estrategia_aprobada"
            sintesis = "Estrategia aprobada sin objeciones formales admisibles y con 100 % de procedencia verificada."

        canon = json.dumps(
            {
                "veredicto": veredicto,
                "admitidas": [a.model_dump(mode="json") for a in admitidas],
                "anuladas": anuladas,
                "salvaguardas": salvaguardas,
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        digest = hashlib.sha256(canon.encode("utf-8")).hexdigest()

        return DictamenPortadorDePrueba(
            veredicto=veredicto,
            sintesis_resolutiva=sintesis,
            alegaciones_auditadas=auditadas,
            alegaciones_anuladas_por_alucinacion=anuladas,
            salvaguardas_obligatorias=salvaguardas,
            condicion_cambio=condicion_cambio,
            hash_prueba_simbolica_sha256=digest,
        )


__all__ = [
    "AlegacionAuditada",
    "AlegacionVocal",
    "DictamenPortadorDePrueba",
    "JuezSimbolicoDeterminista",
]
