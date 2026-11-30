"""Decision domain models and orchestration primitives (backed by ``GemeloDigital``).

The names below are loaded on first access (PEP 562), not at import time: ``gemelo.modelo`` imports
``decision.schemas``, which runs this ``__init__`` first; importing the explainer or the gemelo package eagerly
here closed a cycle (gemelo.modelo -> decision -> explainer -> interpreter -> fact_extractor -> gemelo.modelo)
that broke whoever imported ``asistente.nucleo.gemelo`` before ``asistente.nucleo.decision``.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

_ORIGEN: dict[str, str] = {
    "ExplanationComposer": "asistente.nucleo.decision.explainer",
    "Planner": "asistente.nucleo.decision.planner",
    "PlannerResult": "asistente.nucleo.decision.planner",
    "PlannerWeights": "asistente.nucleo.decision.planner",
    "QuestionPolicy": "asistente.nucleo.decision.question_policy",
    "QuestionPolicyResult": "asistente.nucleo.decision.question_policy",
    "DecisionRule": "asistente.nucleo.decision.rules",
    "RuleSet": "asistente.nucleo.decision.rules",
    "RulesEngine": "asistente.nucleo.decision.rules_engine",
    "RulesEngineResult": "asistente.nucleo.decision.rules_engine",
    "evaluate_rules": "asistente.nucleo.decision.rules_engine",
    "ActionItem": "asistente.nucleo.decision.schemas",
    "DecisionOutput": "asistente.nucleo.decision.schemas",
    "EstadoExpediente": "asistente.nucleo.decision.schemas",
    "EvidenceRef": "asistente.nucleo.decision.schemas",
    "Fact": "asistente.nucleo.decision.schemas",
    "MissingFact": "asistente.nucleo.decision.schemas",
    "ObligationCandidate": "asistente.nucleo.decision.schemas",
    "AlmacenGemelo": "asistente.nucleo.gemelo",
    "GemeloDigital": "asistente.nucleo.gemelo",
}


def __getattr__(nombre: str) -> Any:
    origen = _ORIGEN.get(nombre)
    if origen is None:
        raise AttributeError(f"module {__name__!r} has no attribute {nombre!r}")
    valor = getattr(importlib.import_module(origen), nombre)
    globals()[nombre] = valor
    return valor


if TYPE_CHECKING:
    from asistente.nucleo.decision.explainer import ExplanationComposer
    from asistente.nucleo.decision.planner import Planner, PlannerResult, PlannerWeights
    from asistente.nucleo.decision.question_policy import QuestionPolicy, QuestionPolicyResult
    from asistente.nucleo.decision.rules import DecisionRule, RuleSet
    from asistente.nucleo.decision.rules_engine import RulesEngine, RulesEngineResult, evaluate_rules
    from asistente.nucleo.decision.schemas import (
        ActionItem,
        DecisionOutput,
        EstadoExpediente,
        EvidenceRef,
        Fact,
        MissingFact,
        ObligationCandidate,
    )
    from asistente.nucleo.gemelo import AlmacenGemelo, GemeloDigital

__all__ = [
    "ActionItem",
    "AlmacenGemelo",
    "DecisionOutput",
    "DecisionRule",
    "EstadoExpediente",
    "EvidenceRef",
    "ExplanationComposer",
    "Fact",
    "GemeloDigital",
    "MissingFact",
    "ObligationCandidate",
    "Planner",
    "PlannerResult",
    "PlannerWeights",
    "QuestionPolicy",
    "QuestionPolicyResult",
    "RuleSet",
    "RulesEngine",
    "RulesEngineResult",
    "evaluate_rules",
]
