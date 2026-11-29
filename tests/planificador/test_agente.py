"""The brain's ``planificar_hogar`` tool: the model states the problem, the planner computes, and the plan is one
citable fragment. The tax loop never offers it (the brain does, in ``cerebro/herramientas.py``)."""

from __future__ import annotations

from datetime import date
import json

import pytest

from asistente.nucleo.agent.evidence import EvidenceLedger
from asistente.nucleo.agent.tools import Toolbox, ToolOutcome
from asistente.nucleo.decision.schemas import Fact, FactValueType
from asistente.nucleo.gemelo import GemeloDigital
from asistente.nucleo.planificador import agente
from asistente.nucleo.planificador.agente import PLANIFICAR_TOOL
from tests.gemelos import TIPOS_DE_HECHO, gemelo
from .test_planificador import FAMILIA, HIPOTECA_FIJA

HOY = date(2026, 11, 16)


class _NoSearch:
    def search(self, *args, **kwargs):  # pragma: no cover - never called
        return []


def _case() -> GemeloDigital:
    facts = []
    for nombre, valor in FAMILIA.items():
        if nombre == "hipoteca_prestamo":
            facts.append(
                Fact(
                    fact_id="fact_hipoteca_prestamo",
                    name=nombre,
                    value=json.dumps(HIPOTECA_FIJA, sort_keys=True),
                    value_type=FactValueType.STRING,
                    source="t",
                    confidence=1.0,
                )
            )
        else:
            facts.append(
                Fact(
                    fact_id=f"fact_{nombre}",
                    name=nombre,
                    value=valor,
                    value_type=TIPOS_DE_HECHO[nombre],
                    source="t",
                    confidence=1.0,
                )
            )
    return gemelo("c-plan", "u", ejercicio="2026", ambito_territorial="ES", facts=facts)


def planificar(
    arguments: dict, ledger: EvidenceLedger | None = None, *, case: GemeloDigital | None = None
) -> ToolOutcome:
    """One ``planificar_hogar`` call as the brain's tool box runs it (on :func:`_case` unless another is given)."""
    return ToolOutcome(
        *agente.planificar_para_agente(
            arguments,
            gemelo=case if case is not None else _case(),
            ledger=ledger if ledger is not None else EvidenceLedger(),
        )
    )


@pytest.fixture(autouse=True)
def hoy_fijo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agente, "hoy_en_espana", lambda: HOY)


def test_the_tool_is_offered_and_registers_the_plan_as_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agente, "_modulos_activos", lambda case: {"fiscal", "hipoteca"})
    ledger = EvidenceLedger()
    # The tax loop's tool box never offers the planner, with or without a case.
    assert PLANIFICAR_TOOL.name not in {
        spec.name for spec in Toolbox(searcher=_NoSearch(), ledger=ledger, gemelo=_case()).specs()
    }
    resultado = planificar(
        {
            "importe_disponible": 20000,
            "horizonte_anos": 5,
            "rentabilidad_alternativa_pct": 2,
            "gastos_mensuales": 2000,
            "liquidez_actual": 6000,
        },
        ledger,
    )
    assert not resultado.is_error, resultado.content
    assert resultado.content.startswith("[F1] Plan del hogar 2026")
    assert "Amortizar hipoteca" in resultado.content and "Tu plan de pensiones" in resultado.content
    assert "vista diferimiento" in resultado.content and "No modelado:" in resultado.content
    assert len(ledger) == 1
    assert resultado.summary.startswith("posición neta")


def test_without_the_mortgage_module_the_loan_is_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agente, "_modulos_activos", lambda case: {"fiscal"})
    resultado = planificar({"importe_disponible": 5000})
    assert not resultado.is_error
    assert "Módulo no activado" not in resultado.content  # the text says the cause by its id
    assert "modulo_inactivo" in resultado.content


def test_rejected_levers_and_bad_input(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agente, "_modulos_activos", lambda case: {"fiscal", "hipoteca"})
    resultado = planificar({"importe_disponible": 5000, "excluidas": ["amortizar_hipoteca"]})
    assert not resultado.is_error
    assert "Amortizar hipoteca (restricciones): La has descartado (usuario)." in resultado.content
    malo = planificar({"horizonte_anos": 0})
    assert malo.is_error and "Datos del plan no válidos" in malo.content
