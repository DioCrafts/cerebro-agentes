"""Longitudinal biomarker analysis & deterministic non-prescriptive safety guard (`salud.analisis`).

Computes exact trends, reference-range deviations, and physiological system correlations
(e.g., concurrent drop in ferritin + hemoglobin, rising fasting glucose + HbA1c, atherogenic
lipid triad) and enforces a strict non-prescriptive medical guard:
* NEVER diagnoses diseases or prescribes/modifies pharmacological dosages.
* Generates evidence-grounded questions for the user's physician.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import re

from asistente.ambitos.salud.boveda import MedicionClinica
from asistente.ambitos.salud.ucum import CATALOGO_LOINC

_PRESCRIPCION_PROHIBIDA_RE = re.compile(
    r"\b(?:toma\s+\d+\s*mg|aumenta\s+la\s+dosis|reduce\s+la\s+dosis|suspende\s+el\s+tratamiento|"
    r"deja\s+de\s+tomar|te\s+receto|inicia\s+tratamiento\s+con\s+[a-záéíóú]+ina)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class EvolucionBiomarcador:
    biomarcador: str
    codigo_loinc: str
    nombre: str
    unidad: str
    ultimo_valor: Decimal
    ultima_fecha: str
    rango_min: Decimal
    rango_max: Decimal
    estado_rango: str  # "en_rango" | "bajo" | "alto"
    variacion_pct: Decimal | None
    tendencia: str  # "estable" | "ascendente" | "descendente" | "unico_punto"
    num_puntos: int


@dataclass(frozen=True)
class InformeClinicoLongitudinal:
    evoluciones: tuple[EvolucionBiomarcador, ...]
    patrones_fisiologicos: tuple[str, ...]
    preguntas_para_medico: tuple[str, ...]
    aviso_no_prescriptivo: str


AVISO_CLINICO_OBLIGATORIO = (
    "Análisis informativo de series analíticas (no constituye diagnóstico médico ni prescripción farmacológica; "
    "contrasta cualquier cambio terapéutico con tu profesional sanitario)."
)


def verificar_texto_no_prescriptivo(texto: str) -> list[str]:
    """Return safety violations if `texto` attempts pharmacological dosage prescription."""
    if _PRESCRIPCION_PROHIBIDA_RE.search(texto or ""):
        return ["El informe contiene indicaciones prescriptivas o de ajuste de dosis farmacológica prohibidas."]
    return []


def analizar_series_clinicas(mediciones: Sequence[MedicionClinica]) -> InformeClinicoLongitudinal:
    """Compute longitudinal trends, out-of-range flags, physiological correlations, and doctor questions."""
    por_bio: dict[str, list[MedicionClinica]] = defaultdict(list)
    for m in mediciones:
        por_bio[m.biomarcador].append(m)

    evoluciones: list[EvolucionBiomarcador] = []
    mapa_ultimos: dict[str, EvolucionBiomarcador] = {}

    for clave in sorted(por_bio):
        serie = sorted(por_bio[clave], key=lambda x: x.fecha)
        ultima = serie[-1]
        meta = CATALOGO_LOINC.get(clave)
        nombre = meta.nombre if meta else clave

        if ultima.valor_canonico < ultima.rango_min:
            estado = "bajo"
        elif ultima.valor_canonico > ultima.rango_max:
            estado = "alto"
        else:
            estado = "en_rango"

        variacion_pct: Decimal | None = None
        tendencia = "unico_punto"
        if len(serie) >= 2:
            primera = serie[0]
            if primera.valor_canonico != 0:
                variacion_pct = (
                    ((ultima.valor_canonico - primera.valor_canonico) / primera.valor_canonico) * Decimal("100")
                ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
                if variacion_pct >= Decimal("5.0"):
                    tendencia = "ascendente"
                elif variacion_pct <= Decimal("-5.0"):
                    tendencia = "descendente"
                else:
                    tendencia = "estable"
            else:
                tendencia = "estable"

        ev = EvolucionBiomarcador(
            biomarcador=clave,
            codigo_loinc=ultima.codigo_loinc,
            nombre=nombre,
            unidad=ultima.unidad_canonica,
            ultimo_valor=ultima.valor_canonico,
            ultima_fecha=ultima.fecha.isoformat(),
            rango_min=ultima.rango_min,
            rango_max=ultima.rango_max,
            estado_rango=estado,
            variacion_pct=variacion_pct,
            tendencia=tendencia,
            num_puntos=len(serie),
        )
        evoluciones.append(ev)
        mapa_ultimos[clave] = ev

    patrones: list[str] = []
    preguntas: list[str] = []

    ferr = mapa_ultimos.get("ferritina")
    hb = mapa_ultimos.get("hemoglobina")
    if ferr and (ferr.estado_rango == "bajo" or ferr.tendencia == "descendente"):
        if hb and (hb.estado_rango == "bajo" or hb.tendencia == "descendente"):
            patrones.append(
                f"Descenso conjunto de depósitos de hierro (ferritina {ferr.ultimo_valor} {ferr.unidad}) "
                f"y hemoglobina ({hb.ultimo_valor} {hb.unidad})."
            )
        else:
            patrones.append(
                f"Reservas de hierro bajas o en descenso (ferritina {ferr.ultimo_valor} {ferr.unidad}) "
                "aún sin caída marcada de hemoglobina."
            )
        preguntas.append(
            "¿Conviene ampliar el estudio del metabolismo férrico (saturación de transferrina) y revisar pauta nutricional?"
        )

    glu = mapa_ultimos.get("glucosa_ayunas")
    a1c = mapa_ultimos.get("hba1c")
    if (glu and glu.estado_rango == "alto") or (a1c and a1c.estado_rango == "alto"):
        patrones.append("Marcadores glucémicos por encima del rango basal de referencia.")
        preguntas.append(
            "¿Qué objetivo de HbA1c y frecuencia de seguimiento analítico recomienda según mi perfil metabólico?"
        )

    ldl = mapa_ultimos.get("colesterol_ldl")
    trig = mapa_ultimos.get("trigliceridos")
    if ldl and ldl.estado_rango == "alto":
        detalle_lip = f"Colesterol LDL elevado ({ldl.ultimo_valor} {ldl.unidad})"
        if trig and trig.estado_rango == "alto":
            detalle_lip += f" junto con triglicéridos elevados ({trig.ultimo_valor} {trig.unidad})"
        patrones.append(detalle_lip + ".")
        preguntas.append(
            "¿Sería útil valorar ApoB o lipoproteína(a) para afinar la estimación de riesgo cardiovascular?"
        )

    vitd = mapa_ultimos.get("vitamina_d")
    if vitd and vitd.estado_rango == "bajo":
        patrones.append(f"Insuficiencia de 25-OH Vitamina D ({vitd.ultimo_valor} {vitd.unidad}).")
        preguntas.append("¿Está indicada suplementación de vitamina D y en qué plazo conviene repetir el control?")

    if not preguntas and evoluciones:
        preguntas.append("¿Con qué periodicidad recomienda repetir esta analítica preventiva según mi historial?")

    return InformeClinicoLongitudinal(
        evoluciones=tuple(evoluciones),
        patrones_fisiologicos=tuple(patrones),
        preguntas_para_medico=tuple(preguntas),
        aviso_no_prescriptivo=AVISO_CLINICO_OBLIGATORIO,
    )


__all__ = [
    "AVISO_CLINICO_OBLIGATORIO",
    "EvolucionBiomarcador",
    "InformeClinicoLongitudinal",
    "analizar_series_clinicas",
    "verificar_texto_no_prescriptivo",
]
