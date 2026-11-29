"""Shared turn-processing pipeline for the decision engine on ``GemeloDigital``."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from asistente.nucleo.decision.fact_extractor import FactExtractor
from asistente.nucleo.decision.interpreter import InterpretationResult, QuestionPrompt, interpret_turn
from asistente.nucleo.decision.question_policy import QuestionPolicy
from asistente.nucleo.decision.rules_engine import RulesEngineResult, evaluate_rules
from asistente.nucleo.decision.schemas import Fact
from asistente.nucleo.decision.taxonomy import SupportedIntent
from asistente.nucleo.gemelo.modelo import GemeloDigital


@dataclass(frozen=True)
class TurnOutcome:
    """Everything a caller needs to persist, audit and render a turn."""

    gemelo: GemeloDigital
    interpretation: InterpretationResult
    rules_result: RulesEngineResult
    selected_questions: list[QuestionPrompt]


def resolve_periodo_fiscal(gemelo: GemeloDigital, facts: list[Fact]) -> str:
    """Return the fiscal period the user mentioned this turn, else the digital twin's fiscal metadata."""
    period_fact = next((fact for fact in facts if fact.name == "periodo_fiscal"), None)
    if period_fact is not None and period_fact.value is not None:
        return str(period_fact.value)
    existente = gemelo.obtener_metadato_dominio("fiscal", "ejercicio")
    if existente is not None:
        return str(existente)
    return str(datetime.now(UTC).year)


def _to_supported_intent(intent_value: str) -> SupportedIntent:
    try:
        return SupportedIntent(intent_value)
    except ValueError:
        return SupportedIntent.UNKNOWN


def process_turn(
    *,
    gemelo: GemeloDigital,
    user_input: str,
    extractor: FactExtractor,
    chat_history: list[dict[str, str]] | list[str] | None = None,
    max_questions: int = 1,
) -> TurnOutcome:
    """Run the full interpret -> rules -> question-policy pipeline for one turn."""
    interpretation = interpret_turn(
        user_input,
        chat_history=chat_history or [],
        current_gemelo=gemelo,
        extractor=extractor,
    )

    effective_period = resolve_periodo_fiscal(gemelo, interpretation.extracted_facts)
    meta_fiscal = {**(gemelo.metadatos_dominio.get("fiscal") or {}), "ejercicio": effective_period}
    meta_actualizado = {**gemelo.metadatos_dominio, "fiscal": meta_fiscal}

    gemelo_for_rules = gemelo.model_copy(update={"metadatos_dominio": meta_actualizado})
    rules_result = evaluate_rules(gemelo=gemelo_for_rules, recent_facts=interpretation.extracted_facts)

    updated = gemelo.model_copy(
        update={
            "facts": interpretation.all_facts,
            "metadatos_dominio": meta_actualizado,
            "missing_facts": interpretation.missing_facts,
            "obligation_candidates": rules_result.candidate_obligations,
            "updated_at": datetime.now(UTC),
        }
    )

    intent = _to_supported_intent(interpretation.intent.value)
    policy_result = QuestionPolicy().select_next_questions(
        gemelo=updated,
        intent=intent,
        candidate_questions=interpretation.next_questions,
        max_questions=max_questions,
    )
    selected_questions = policy_result.selected_questions

    new_ask_counts = dict(updated.ask_counts)
    for question in selected_questions:
        new_ask_counts[question.target_fact] = new_ask_counts.get(question.target_fact, 0) + 1

    merged_gave_up = list(dict.fromkeys([*updated.gave_up_facts, *policy_result.newly_gave_up]))
    merged_asked = list(dict.fromkeys([*updated.asked_facts, *(q.target_fact for q in selected_questions)]))
    missing_after = [m for m in updated.missing_facts if m.fact_name not in merged_gave_up]

    updated = updated.model_copy(
        update={
            "asked_facts": merged_asked,
            "ask_counts": new_ask_counts,
            "gave_up_facts": merged_gave_up,
            "missing_facts": missing_after,
        }
    )

    return TurnOutcome(
        gemelo=updated,
        interpretation=interpretation,
        rules_result=rules_result,
        selected_questions=selected_questions,
    )
