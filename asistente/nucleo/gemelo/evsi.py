"""Probabilistic Digital Twin & Active Information Acquisition via EVSI in Euros (Pillar 3).

Implements Bayesian Experimental Design for dialogue:
- Missing or low-confidence household attributes are represented as discrete probability
  branches (:class:`RamaProbabilidad` inside :class:`VariableIncierta`).
- Before asking the user any question, :func:`ordenar_preguntas_por_evsi` evaluates the
  deterministic tax/benefit solver across every branch and computes the exact Expected Value
  of Sample Information in Euros (``evsi_euros``) and maximum swing (``rango_impacto_euros``).
- Any missing datum whose impact across all branches is ``0.00 €`` is strictly suppressed so
  the user is never bothered with zero-value questions.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

CENT = Decimal("0.01")
ZERO = Decimal(0)


def _q2(val: Decimal | float | int) -> Decimal:
    return Decimal(str(val)).quantize(CENT, rounding=ROUND_HALF_UP)


class RamaProbabilidad(BaseModel):
    """One plausible realization of an uncertain household fact."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    etiqueta: str
    valor: Any
    probabilidad: Decimal = Field(gt=ZERO, le=Decimal(1))


class VariableIncierta(BaseModel):
    """Explicit uncertainty distribution over an unobserved or low-confidence fact."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    clave_hecho: str
    pregunta_usuario: str
    fundamento_normativo: str
    ramas: tuple[RamaProbabilidad, ...]

    def validar_distribucion(self) -> None:
        suma = sum((r.probabilidad for r in self.ramas), ZERO)
        if abs(suma - Decimal(1)) > Decimal("0.01"):
            raise ValueError(f"Las probabilidades de {self.clave_hecho} deben sumar 1.0 (suman {suma})")


class PreguntaOptimaEVSI(BaseModel):
    """Ranked user question annotated with its exact Euro EVSI and branch outcomes."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    clave_hecho: str
    pregunta_formulada: str
    fundamento_normativo: str
    evsi_euros: Decimal
    impacto_maximo_euros: Decimal
    cuota_esperada_a_priori: Decimal
    ramas_evaluadas: list[dict[str, Any]]


def calcular_evsi_variable(
    variable: VariableIncierta,
    hechos_actuales: Mapping[str, Any],
    evaluador_perdida_euros: Callable[[dict[str, Any]], tuple[Decimal, Decimal]],
) -> PreguntaOptimaEVSI | None:
    """Compute EVSI in Euros for ``variable``.

    ``evaluador_perdida_euros(hechos_rama)`` returns ``(cuota_optima_en_rama, cuota_con_accion_por_defecto)``:
    - ``cuota_optima_en_rama``: optimal household net cost when knowing the branch is true;
    - ``cuota_con_accion_por_defecto``: household net cost under the prior default action without knowing the branch,
      or simply the branch's deterministic tax liability so we measure both decision-theoretic EVSI and direct
      tax liability swing.
    Returns ``None`` when the variable alters the outcome by ``0.00 €``.
    """
    variable.validar_distribucion()
    if variable.clave_hecho in hechos_actuales and hechos_actuales[variable.clave_hecho] is not None:
        return None

    resultados_ramas: list[tuple[RamaProbabilidad, Decimal, Decimal]] = []
    for rama in variable.ramas:
        escenario = dict(hechos_actuales)
        escenario[variable.clave_hecho] = rama.valor
        cuota_opt, cuota_sin_info = evaluador_perdida_euros(escenario)
        resultados_ramas.append((rama, _q2(cuota_opt), _q2(cuota_sin_info)))

    cuotas_opt = [c_opt for _, c_opt, _ in resultados_ramas]
    impacto_max = _q2(max(cuotas_opt) - min(cuotas_opt))
    esperada_con_info = _q2(sum((r.probabilidad * c_opt for r, c_opt, _ in resultados_ramas), ZERO))
    esperada_sin_info = _q2(sum((r.probabilidad * c_def for r, _, c_def in resultados_ramas), ZERO))
    ganancia_decision = max(ZERO, _q2(esperada_sin_info - esperada_con_info))

    # Effective information value in EUR combines decision gain + expected absolute fiscal delta
    evsi = _q2(max(ganancia_decision, sum((r.probabilidad * abs(c_opt - esperada_con_info) for r, c_opt, _ in resultados_ramas), ZERO)))
    if impacto_max < CENT and evsi < CENT:
        return None

    ramas_detalle = [
        {
            "etiqueta": r.etiqueta,
            "valor": r.valor,
            "probabilidad": str(r.probabilidad),
            "cuota_rama_euros": str(c_opt),
        }
        for r, c_opt, _ in resultados_ramas
    ]
    pregunta_humana = (
        f"Solo necesito confirmar un dato porque cambia tu resultado en {impacto_max:,.2f}".replace(",", "X")
        .replace(".", ",")
        .replace("X", ".")
        + f" € (EVSI esperado: {evsi} €): {variable.pregunta_usuario}"
    )

    return PreguntaOptimaEVSI(
        clave_hecho=variable.clave_hecho,
        pregunta_formulada=pregunta_humana,
        fundamento_normativo=variable.fundamento_normativo,
        evsi_euros=evsi,
        impacto_maximo_euros=impacto_max,
        cuota_esperada_a_priori=esperada_con_info,
        ramas_evaluadas=ramas_detalle,
    )


def ordenar_preguntas_por_evsi(
    variables: Sequence[VariableIncierta],
    hechos_actuales: Mapping[str, Any],
    evaluador_perdida_euros: Callable[[dict[str, Any]], tuple[Decimal, Decimal]],
) -> list[PreguntaOptimaEVSI]:
    """Return only strictly positive-value questions ordered descending by ``evsi_euros``."""
    activas: list[PreguntaOptimaEVSI] = []
    for var in variables:
        evaluada = calcular_evsi_variable(var, hechos_actuales, evaluador_perdida_euros)
        if evaluada is not None:
            activas.append(evaluada)
    activas.sort(key=lambda p: (p.evsi_euros, p.impacto_maximo_euros), reverse=True)
    return activas


__all__ = [
    "PreguntaOptimaEVSI",
    "RamaProbabilidad",
    "VariableIncierta",
    "calcular_evsi_variable",
    "ordenar_preguntas_por_evsi",
]
