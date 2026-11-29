from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from asistente.nucleo.decision.fact_extractor import (
    FactExtractor,
    RegexFactExtractor,
)
from asistente.nucleo.decision.schemas import Fact, MissingFact, RiskLevel
from asistente.nucleo.decision.taxonomy import SupportedIntent, blocking_facts_for_intent, required_facts_for_intent
from asistente.nucleo.gemelo.modelo import GemeloDigital


class Intent(str, Enum):
    CONSULTA_GENERAL = "consulta_general"
    PLANIFICACION = "planificacion"
    INVESTIGACION = "investigacion"
    ACCION = "accion"
    UNKNOWN = "unknown"


class Uncertainty(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    severity: RiskLevel


class QuestionPrompt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str = Field(min_length=1)
    question_text: str = Field(min_length=1)
    target_fact: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    priority: RiskLevel


class InterpretationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: Intent
    confidence: float = Field(ge=0.0, le=1.0)
    extracted_facts: list[Fact] = Field(default_factory=list)
    all_facts: list[Fact] = Field(default_factory=list)
    uncertainties: list[Uncertainty] = Field(default_factory=list)
    missing_facts: list[MissingFact] = Field(default_factory=list)
    next_questions: list[QuestionPrompt] = Field(default_factory=list)
    interpreted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def validate_questions_for_missing(self) -> InterpretationResult:
        missing_names = {item.fact_name for item in self.missing_facts}
        for question in self.next_questions:
            if question.target_fact not in missing_names:
                raise ValueError(f"question target_fact '{question.target_fact}' must exist in missing_facts")
        return self


_QUESTION_TEMPLATES: dict[str, tuple[str, str]] = {
    "comunidad_autonoma": (
        "q_comunidad_autonoma",
        "¿En qué comunidad autónoma resides habitualmente?",
    ),
    "estado_civil": (
        "q_estado_civil",
        "¿Cuál es tu situación familiar o estado civil actual?",
    ),
    "edad": (
        "q_edad",
        "¿Qué edad tienes?",
    ),
    "num_descendientes": (
        "q_num_descendientes",
        "¿Tienes personas o hijos a cargo en tu unidad familiar?",
    ),
}


def _merge_facts(new_facts: list[Fact], current: GemeloDigital | None) -> list[Fact]:
    """Merge facts coming from this turn with those already on the digital twin."""
    merged: dict[str, Fact] = {}
    if current is not None:
        for fact in current.facts:
            merged[fact.fact_id] = fact

    by_name = {fact.name: fact for fact in merged.values()}

    for fact in new_facts:
        prior = by_name.get(fact.name)
        if prior is not None and prior.fact_id != fact.fact_id:
            merged.pop(prior.fact_id, None)
        merged[fact.fact_id] = fact
        by_name[fact.name] = fact

    return list(merged.values())


def _build_missing_and_questions(
    intent: Intent,
    fact_names: set[str],
) -> tuple[list[MissingFact], list[QuestionPrompt]]:
    missing_facts: list[MissingFact] = []
    next_questions: list[QuestionPrompt] = []

    try:
        blocking = set(blocking_facts_for_intent(SupportedIntent(intent.value)))
        ordered_required = required_facts_for_intent(SupportedIntent(intent.value))
    except ValueError:
        blocking, ordered_required = set(), ()

    for fact_name in ordered_required:
        if fact_name in fact_names or fact_name not in _QUESTION_TEMPLATES:
            continue
        priority = RiskLevel.HIGH if fact_name in blocking else RiskLevel.MEDIUM
        missing_facts.append(
            MissingFact(fact_name=fact_name, reason="requerido_por_la_intencion_detectada", priority=priority)
        )
        qid, text = _QUESTION_TEMPLATES[fact_name]
        next_questions.append(
            QuestionPrompt(
                question_id=qid,
                question_text=text,
                target_fact=fact_name,
                reason="necesario_para_personalizar_planificacion",
                priority=priority,
            )
        )

    return missing_facts, next_questions


def interpret_turn(
    user_input: str,
    chat_history: list[dict[str, str]] | list[str],
    current_gemelo: GemeloDigital | None,
    extractor: FactExtractor | None = None,
) -> InterpretationResult:
    """Interpret user turn into domain-agnostic structured intent, shared facts, and questions."""
    active_extractor = extractor or RegexFactExtractor()
    payload = active_extractor.extract(user_input, chat_history, current_gemelo)

    try:
        intent = Intent(payload.intent)
    except ValueError:
        intent = Intent.UNKNOWN

    turn_facts = payload.extracted_facts
    all_facts = _merge_facts(turn_facts, current_gemelo)
    fact_names = {fact.name for fact in all_facts}

    missing_facts, next_questions = _build_missing_and_questions(intent, fact_names)
    gave_up = set(getattr(current_gemelo, "gave_up_facts", []) or [])
    if gave_up:
        missing_facts = [m for m in missing_facts if m.fact_name not in gave_up]
        next_questions = [q for q in next_questions if q.target_fact not in gave_up]

    uncertainties: list[Uncertainty] = []
    if intent is Intent.UNKNOWN:
        uncertainties.append(
            Uncertainty(
                code="intent_ambiguous",
                message="No se pudo identificar con suficiente claridad la intención principal del turno.",
                severity=RiskLevel.MEDIUM,
            )
        )

    return InterpretationResult(
        intent=intent,
        confidence=payload.intent_confidence,
        extracted_facts=turn_facts,
        all_facts=all_facts,
        uncertainties=uncertainties,
        missing_facts=missing_facts,
        next_questions=next_questions,
    )
