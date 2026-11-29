"""Deterministic Real Estate Valuation & Multi-Criteria Listing Evaluator (`inmobiliario.evaluador`).

Handles both rental (`alquiler`) and purchase (`compra`) candidate evaluation:
* Exact `Decimal` `EUR/m2` calculation, purchase closing costs by autonomous community
  (ITP for resale vs 10 % IVA + AJD for new build + notary/registry/appraisal), French
  mortgage payment calculation, and net household effort ratio (`%`).
* Hard structural constraints: automatically discards `bajos interiores`, basement/semibasement
  units (`sótano`/`semisótano`) when `descartar_bajos_interiores=True`, listings exceeding
  `precio_max_eur`, or listings exceeding `tiempo_max_trabajo_min`.
* Multi-criteria 0–100 scoring across unit price vs zone benchmark, commute minutes,
  exterior daylight/floor height, and energy efficiency certificate (`A`..`G`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

TIPOS_ITP_CCAA: dict[str, Decimal] = {
    "madrid": Decimal("0.06"),
    "andalucia": Decimal("0.07"),
    "canarias": Decimal("0.065"),
    "pais_vasco": Decimal("0.04"),
    "navarra": Decimal("0.06"),
    "cataluna": Decimal("0.10"),
    "valencia": Decimal("0.10"),
    "galicia": Decimal("0.08"),
    "aragon": Decimal("0.08"),
    "asturias": Decimal("0.08"),
    "baleares": Decimal("0.08"),
    "cantabria": Decimal("0.09"),
    "castilla_la_mancha": Decimal("0.09"),
    "castilla_y_leon": Decimal("0.08"),
    "extremadura": Decimal("0.08"),
    "murcia": Decimal("0.08"),
    "rioja": Decimal("0.07"),
}

PUNTOS_CERTIFICADO_ENERGETICO: dict[str, Decimal] = {
    "A": Decimal("15"),
    "B": Decimal("12"),
    "C": Decimal("9"),
    "D": Decimal("6"),
    "E": Decimal("3"),
    "F": Decimal("1"),
    "G": Decimal("0"),
}


@dataclass(frozen=True)
class EvaluacionInmueble:
    anuncio_id: str
    titulo: str
    operacion: str  # "alquiler" | "compra"
    descartado: bool
    motivos_descarte: tuple[str, ...]
    precio_eur: Decimal
    superficie_m2: Decimal
    eur_m2: Decimal
    coste_total_compra_eur: Decimal | None
    cuota_mensual_eur: Decimal
    ratio_esfuerzo_pct: Decimal | None
    minutos_trabajo: Decimal
    puntuacion: Decimal


def _dec(valor: Any, defecto: str = "0") -> Decimal:
    if valor is None or valor == "":
        return Decimal(defecto)
    return valor if isinstance(valor, Decimal) else Decimal(str(valor))


def calcular_cuota_francesa(principal: Decimal, tin_anual_pct: Decimal, anios: int) -> Decimal:
    if principal <= 0 or anios <= 0:
        return Decimal("0.00")
    meses = anios * 12
    if tin_anual_pct <= 0:
        return (principal / Decimal(meses)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    r = (tin_anual_pct / Decimal("100")) / Decimal("12")
    factor = (Decimal("1") + r) ** meses
    cuota = principal * (r * factor) / (factor - Decimal("1"))
    return cuota.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def calcular_coste_compra(
    precio_eur: Decimal,
    *,
    comunidad_autonoma: str = "madrid",
    obra_nueva: bool = False,
    gastos_notaria_registro_tasacion_eur: Decimal = Decimal("2200"),
) -> dict[str, Decimal]:
    ccaa = comunidad_autonoma.strip().lower().replace("ñ", "n")
    if obra_nueva:
        impuesto = (precio_eur * Decimal("0.10")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        ajd = (precio_eur * Decimal("0.012")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        impuestos = impuesto + ajd
    else:
        tipo_itp = TIPOS_ITP_CCAA.get(ccaa, Decimal("0.08"))
        impuestos = (precio_eur * tipo_itp).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total = (precio_eur + impuestos + gastos_notaria_registro_tasacion_eur).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return {
        "precio_eur": precio_eur.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        "impuestos_eur": impuestos,
        "gastos_formalizacion_eur": gastos_notaria_registro_tasacion_eur,
        "coste_total_eur": total,
    }


def evaluar_anuncio(
    anuncio: Mapping[str, Any],
    *,
    operacion: str = "alquiler",
    descartar_bajos_interiores: bool = True,
    precio_max_eur: Decimal | None = None,
    superficie_min_m2: Decimal | None = None,
    tiempo_max_trabajo_min: Decimal | None = None,
    ingresos_netos_mes_eur: Decimal | None = None,
    eur_m2_referencia_zona: Decimal | None = None,
    comunidad_autonoma: str = "madrid",
    ahorro_aportado_eur: Decimal = Decimal("0"),
    tin_hipoteca_pct: Decimal = Decimal("2.95"),
    plazo_hipoteca_anios: int = 30,
) -> EvaluacionInmueble:
    anuncio_id = str(anuncio.get("id") or anuncio.get("anuncio_id") or "inmueble")
    titulo = " ".join(str(anuncio.get("titulo") or anuncio.get("direccion") or anuncio_id).split())[:140]
    precio = _dec(anuncio.get("precio_eur") or anuncio.get("precio"))
    m2 = max(Decimal("1"), _dec(anuncio.get("superficie_m2") or anuncio.get("m2"), "1"))
    eur_m2 = (precio / m2).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    minutos = _dec(anuncio.get("minutos_trabajo") or anuncio.get("distancia_trabajo_min"), "0")

    planta = str(anuncio.get("planta") or "").strip().lower()
    exterior = anuncio.get("exterior")
    es_interior = (exterior is False) or ("interior" in str(anuncio.get("orientacion") or "").lower()) or ("interior" in titulo.lower())
    es_bajo = planta in {"bajo", "0", "entresuelo", "sotano", "sótano", "semisotano", "semisótano"} or "bajo" in titulo.lower()

    motivos: list[str] = []
    if descartar_bajos_interiores and es_bajo and es_interior:
        motivos.append("bajo interior descartado por criterio estricto")
    if descartar_bajos_interiores and planta in {"sotano", "sótano", "semisotano", "semisótano"}:
        motivos.append("sótano o semisótano descartado")
    if precio_max_eur is not None and precio > precio_max_eur:
        motivos.append(f"supera presupuesto máximo ({precio} > {precio_max_eur} EUR)")
    if superficie_min_m2 is not None and m2 < superficie_min_m2:
        motivos.append(f"superficie insuficiente ({m2} < {superficie_min_m2} m2)")
    if tiempo_max_trabajo_min is not None and minutos > tiempo_max_trabajo_min:
        motivos.append(f"trayecto al trabajo excesivo ({minutos} > {tiempo_max_trabajo_min} min)")

    coste_total_compra: Decimal | None = None
    if operacion == "compra":
        desglose = calcular_coste_compra(
            precio,
            comunidad_autonoma=comunidad_autonoma,
            obra_nueva=bool(anuncio.get("obra_nueva", False)),
        )
        coste_total_compra = desglose["coste_total_eur"]
        principal = max(Decimal("0"), coste_total_compra - ahorro_aportado_eur)
        cuota = calcular_cuota_francesa(principal, tin_hipoteca_pct, plazo_hipoteca_anios)
        gastos_comunidad = _dec(anuncio.get("comunidad_mes_eur"), "0")
        cuota_mensual = (cuota + gastos_comunidad).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    else:
        cuota_mensual = precio.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    esfuerzo_pct: Decimal | None = None
    if ingresos_netos_mes_eur is not None and ingresos_netos_mes_eur > 0:
        esfuerzo_pct = ((cuota_mensual / ingresos_netos_mes_eur) * Decimal("100")).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )
        if esfuerzo_pct > Decimal("40.0"):
            motivos.append(f"ratio de esfuerzo financiero excesivo ({esfuerzo_pct} % > 40 %)")

    # 0-100 multi-criteria score
    if motivos:
        puntuacion = Decimal("0.0")
    else:
        puntos_precio = Decimal("35")
        if eur_m2_referencia_zona and eur_m2_referencia_zona > 0:
            desv = (eur_m2_referencia_zona - eur_m2) / eur_m2_referencia_zona
            puntos_precio = max(Decimal("5"), min(Decimal("45"), Decimal("30") + desv * Decimal("50")))
        puntos_trayecto = max(Decimal("0"), Decimal("30") - minutos * Decimal("0.6"))
        puntos_luz = Decimal("15") if not es_interior else Decimal("5")
        if not es_bajo and bool(anuncio.get("ascensor", True)):
            puntos_luz += Decimal("5")
        cert = str(anuncio.get("certificado_energetico") or "D").strip().upper()[:1]
        puntos_energia = PUNTOS_CERTIFICADO_ENERGETICO.get(cert, Decimal("5"))
        puntuacion = min(
            Decimal("100.0"),
            (puntos_precio + puntos_trayecto + puntos_luz + puntos_energia).quantize(
                Decimal("0.1"), rounding=ROUND_HALF_UP
            ),
        )

    return EvaluacionInmueble(
        anuncio_id=anuncio_id,
        titulo=titulo,
        operacion=operacion,
        descartado=bool(motivos),
        motivos_descarte=tuple(motivos),
        precio_eur=precio.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        superficie_m2=m2.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        eur_m2=eur_m2,
        coste_total_compra_eur=coste_total_compra,
        cuota_mensual_eur=cuota_mensual,
        ratio_esfuerzo_pct=esfuerzo_pct,
        minutos_trabajo=minutos.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP),
        puntuacion=puntuacion,
    )


def ranking_anuncios(
    anuncios: Sequence[Mapping[str, Any]],
    **criterios: Any,
) -> tuple[list[EvaluacionInmueble], list[EvaluacionInmueble]]:
    """Evaluate and sort candidate properties into `(seleccionados_ordenados, descartados)`."""
    evaluados = [evaluar_anuncio(a, **criterios) for a in anuncios]
    validos = sorted(
        [e for e in evaluados if not e.descartado],
        key=lambda e: (-e.puntuacion, e.eur_m2, e.minutos_trabajo),
    )
    descartados = [e for e in evaluados if e.descartado]
    return validos, descartados


__all__ = [
    "EvaluacionInmueble",
    "TIPOS_ITP_CCAA",
    "calcular_coste_compra",
    "calcular_cuota_francesa",
    "evaluar_anuncio",
    "ranking_anuncios",
]
