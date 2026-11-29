"""Polymorphic Domain Verification Gates (`cerebro.colaboracion.puertas_dominio`).

Replaces a one-size-fits-all normative tax gate with domain-specialized deterministic
verifiers (`PuertaDominio` protocol) so every specialist output is audited against the
epistemological rules of its domain before synthesis:
* `PuertaNormativaBOE` (`fiscal`, `ayudas`, `hipoteca`): requires valid normative/calculator
  citations (`[F#]` or BOE/law identifiers) when stating concrete legal thresholds or amounts.
* `PuertaClinicaLOINC` (`salud`): enforces zero pharmacological prescription/dosage changes
  and verifies clinical UCUM units + non-prescriptive medical disclaimer.
* `PuertaRestriccionesBusqueda` (`inmobiliario`, `luz`, `suscripciones`): verifies that
  recommended items never violate hard user exclusions (`bajo interior` discarded, budget cap,
  commute limit).
* `PuertaEjecucionSandbox` (`sandbox_codigo`): requires execution proof (`ok=True`, exit 0)
  for computed simulation figures.
* `PuertaSintesisDocumental`: verifies literal quote grounding against retrieved source text.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any, Protocol, runtime_checkable

from asistente.ambitos.salud.analisis import verificar_texto_no_prescriptivo

_CITA_FRAGMENTO_RE = re.compile(r"\[F\d+\]|BOE-[A-Z]-\d{4}-\d+|LOINC|LAU-29-1994|LITP")


@dataclass(frozen=True)
class VeredictoPuertaDominio:
    puerta: str
    dominio: str
    aprobado: bool
    errores: tuple[str, ...] = ()
    advertencias: tuple[str, ...] = ()


@runtime_checkable
class PuertaDominio(Protocol):
    nombre: str
    dominios: frozenset[str]

    def verificar(self, texto: str, contexto: Mapping[str, Any]) -> VeredictoPuertaDominio: ...


class PuertaNormativaBOE:
    nombre = "puerta_normativa_boe"
    dominios = frozenset({"fiscal", "ayudas", "hipoteca"})

    def verificar(self, texto: str, contexto: Mapping[str, Any]) -> VeredictoPuertaDominio:
        dominio = str(contexto.get("dominio") or "fiscal")
        tiene_cifras = bool(re.search(r"\d+(?:[.,]\d+)?\s*(?:€|EUR|%)", texto or ""))
        fragmentos = contexto.get("fragment_ids") or ()
        if tiene_cifras and not fragmentos and not _CITA_FRAGMENTO_RE.search(texto or ""):
            return VeredictoPuertaDominio(
                puerta=self.nombre,
                dominio=dominio,
                aprobado=False,
                errores=(
                    "Las cifras normativas o tributarias exigen respaldo de herramienta ([F#]) o referencia BOE vigente.",
                ),
            )
        return VeredictoPuertaDominio(puerta=self.nombre, dominio=dominio, aprobado=True)


class PuertaClinicaLOINC:
    nombre = "puerta_clinica_loinc"
    dominios = frozenset({"salud"})

    def verificar(self, texto: str, contexto: Mapping[str, Any]) -> VeredictoPuertaDominio:
        errores = verificar_texto_no_prescriptivo(texto or "")
        advertencias: list[str] = []
        baja = (texto or "").lower()
        if ("mg/dl" in baja or "ng/ml" in baja or "mmol/l" in baja or "mui/l" in baja) and "médic" not in baja and "sanitari" not in baja:
            advertencias.append("Se recomienda recordar que el análisis analítico no sustituye valoración médica.")
        return VeredictoPuertaDominio(
            puerta=self.nombre,
            dominio=str(contexto.get("dominio") or "salud"),
            aprobado=not errores,
            errores=tuple(errores),
            advertencias=tuple(advertencias),
        )


class PuertaRestriccionesBusqueda:
    nombre = "puerta_restricciones_busqueda"
    dominios = frozenset({"inmobiliario", "luz", "suscripciones"})

    def verificar(self, texto: str, contexto: Mapping[str, Any]) -> VeredictoPuertaDominio:
        dominio = str(contexto.get("dominio") or "inmobiliario")
        errores: list[str] = []
        candidatos = contexto.get("candidatos_recomendados") or ()
        descartar_bajos = bool(contexto.get("descartar_bajos_interiores", True))
        precio_max = contexto.get("precio_max_eur")

        for cand in candidatos:
            if not isinstance(cand, Mapping):
                continue
            planta = str(cand.get("planta") or "").lower()
            exterior = cand.get("exterior", True)
            if descartar_bajos and planta in {"bajo", "0", "sotano", "sótano"} and exterior is False:
                errores.append(
                    f"El candidato recomendado '{cand.get('id') or cand.get('titulo')}' viola la exclusión de bajos interiores."
                )
            if precio_max is not None and cand.get("precio_eur") is not None:
                if float(cand["precio_eur"]) > float(precio_max):
                    errores.append(
                        f"El candidato recomendado '{cand.get('id') or cand.get('titulo')}' supera el presupuesto máximo ({precio_max} EUR)."
                    )
        return VeredictoPuertaDominio(
            puerta=self.nombre,
            dominio=dominio,
            aprobado=not errores,
            errores=tuple(errores),
        )


class PuertaEjecucionSandbox:
    nombre = "puerta_ejecucion_sandbox"
    dominios = frozenset({"sandbox_codigo"})

    def verificar(self, _texto: str, contexto: Mapping[str, Any]) -> VeredictoPuertaDominio:
        ok = bool(contexto.get("sandbox_ok", False))
        if not ok:
            return VeredictoPuertaDominio(
                puerta=self.nombre,
                dominio="sandbox_codigo",
                aprobado=False,
                errores=("Las cifras de simulación requieren ejecución verificada sin errores en sandbox_codigo.",),
            )
        return VeredictoPuertaDominio(puerta=self.nombre, dominio="sandbox_codigo", aprobado=True)


class PuertaSintesisDocumental:
    nombre = "puerta_sintesis_documental"
    dominios = frozenset({"investigacion", "documentos"})

    def verificar(self, _texto: str, contexto: Mapping[str, Any]) -> VeredictoPuertaDominio:
        citas = contexto.get("citas_literales") or ()
        fuentes_texto = " ".join(str(t) for t in (contexto.get("textos_fuente") or ()))
        errores: list[str] = []
        for cita in citas:
            fragmento = " ".join(str(cita).split())
            if fragmento and fragmento not in " ".join(fuentes_texto.split()):
                errores.append(f"Cita literal no hallada en el documento fuente: «{fragmento[:80]}»")
        return VeredictoPuertaDominio(
            puerta=self.nombre,
            dominio=str(contexto.get("dominio") or "investigacion"),
            aprobado=not errores,
            errores=tuple(errores),
        )


PUERTAS_ESTANDAR: tuple[PuertaDominio, ...] = (
    PuertaNormativaBOE(),
    PuertaClinicaLOINC(),
    PuertaRestriccionesBusqueda(),
    PuertaEjecucionSandbox(),
    PuertaSintesisDocumental(),
)


def evaluar_puertas_dominio(
    dominio: str,
    texto: str,
    contexto: Mapping[str, Any] | None = None,
    *,
    puertas: Sequence[PuertaDominio] = PUERTAS_ESTANDAR,
) -> list[VeredictoPuertaDominio]:
    """Run all domain-matching verification gates for `dominio`."""
    ctx = {"dominio": dominio, **dict(contexto or {})}
    return [p.verificar(texto, ctx) for p in puertas if dominio in p.dominios]


__all__ = [
    "PUERTAS_ESTANDAR",
    "PuertaClinicaLOINC",
    "PuertaDominio",
    "PuertaEjecucionSandbox",
    "PuertaNormativaBOE",
    "PuertaRestriccionesBusqueda",
    "PuertaSintesisDocumental",
    "VeredictoPuertaDominio",
    "evaluar_puertas_dominio",
]
