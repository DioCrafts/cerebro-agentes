from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class SupportedIntent(str, Enum):
    CONSULTA_GENERAL = "consulta_general"
    PLANIFICACION = "planificacion"
    INVESTIGACION = "investigacion"
    ACCION = "accion"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class IntentFactRequirements:
    required_facts: tuple[str, ...]
    blocking_critical_facts: tuple[str, ...]


INTENT_TAXONOMY: dict[SupportedIntent, IntentFactRequirements] = {
    SupportedIntent.CONSULTA_GENERAL: IntentFactRequirements(
        required_facts=(),
        blocking_critical_facts=(),
    ),
    SupportedIntent.PLANIFICACION: IntentFactRequirements(
        required_facts=("comunidad_autonoma",),
        blocking_critical_facts=(),
    ),
    SupportedIntent.INVESTIGACION: IntentFactRequirements(
        required_facts=(),
        blocking_critical_facts=(),
    ),
    SupportedIntent.ACCION: IntentFactRequirements(
        required_facts=(),
        blocking_critical_facts=(),
    ),
    SupportedIntent.UNKNOWN: IntentFactRequirements(
        required_facts=(),
        blocking_critical_facts=(),
    ),
}


def required_facts_for_intent(intent: SupportedIntent) -> tuple[str, ...]:
    return INTENT_TAXONOMY[intent].required_facts


def blocking_facts_for_intent(intent: SupportedIntent) -> tuple[str, ...]:
    return INTENT_TAXONOMY[intent].blocking_critical_facts
