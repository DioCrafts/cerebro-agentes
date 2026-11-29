"""Domain-agnostic decision, fact, obligation, and action schemas (`nucleo.decision.schemas`).

Note: Global household/personal state lives exclusively in :class:`~asistente.nucleo.gemelo.GemeloDigital`
(with zero hardcoded `tax_period` or `jurisdiction` fields).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import Enum
import re

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "2.0.0"

_FOUR_DIGIT_YEAR_RE = re.compile(r"\s*(\d{4})(?!\d)")


def parse_fiscal_year(periodo: str | int | None) -> int | None:
    """Extract a 4-digit year from a period string or int (e.g. '2025', '2025-Q1')."""
    if periodo is None:
        return None
    match = _FOUR_DIGIT_YEAR_RE.match(str(periodo))
    if not match:
        return None
    year = int(match.group(1))
    return year if 1 <= year <= 9999 else None


class EstadoExpediente(str, Enum):
    OPEN = "open"
    IN_REVIEW = "in_review"
    CLOSED = "closed"


# The name the case model had before the case -> twin refactor (``GemeloDigital.status``).
CaseStatus = EstadoExpediente


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ObligationStatus(str, Enum):
    CANDIDATE = "candidate"
    LIKELY = "likely"
    CONFIRMED = "confirmed"
    DISMISSED = "dismissed"


class FactValueType(str, Enum):
    STRING = "string"
    NUMBER = "number"
    BOOLEAN = "boolean"
    DATE = "date"
    OBJECT = "object"
    ARRAY = "array"


class EvidenceSourceType(str, Enum):
    RETRIEVED_DOCUMENT = "retrieved_document"
    USER_PROVIDED_DOCUMENT = "user_provided_document"
    USER_STATEMENT = "user_statement"
    RULE_CATALOG = "rule_catalog"


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    value: str | float | bool | date | dict | list
    value_type: FactValueType
    source: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    # The tax year a fiscal fact was given for (``"2025"``). The account keeps one expediente for every year
    # (docs/adr/0010-lo-personal-es-de-la-cuenta.md), so the year belongs to the fact, not to the case. None for
    # facts that do not depend on the year (the household's, a module's) and for facts stored before it existed.
    ejercicio: str | None = Field(default=None, pattern=r"^\d{4}$")


class MissingFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact_name: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    priority: RiskLevel


class EvidenceRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default=SCHEMA_VERSION)
    evidence_id: str = Field(min_length=1)
    source_type: EvidenceSourceType
    title: str = Field(min_length=1)
    locator: str = Field(min_length=1)
    document_type: str | None = None
    section: str | None = None
    snippet: str | None = None
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    confidence: float = Field(ge=0.0, le=1.0)
    hash: str | None = None


class ObligationCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default=SCHEMA_VERSION)
    obligation_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    ambito_territorial: str = Field(default="ES", min_length=2)
    periodo_referencia: str = Field(default_factory=lambda: str(datetime.now(UTC).year), min_length=1)
    status: ObligationStatus = ObligationStatus.CANDIDATE
    risk_level: RiskLevel
    confidence: float = Field(ge=0.0, le=1.0)
    trigger_facts: list[str] = Field(default_factory=list)
    blocking_missing_facts: list[str] = Field(default_factory=list)
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    due_date: date | None = None
    due_date_note: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def validate_fact_lists(self) -> ObligationCandidate:
        if any(not item for item in self.trigger_facts):
            raise ValueError("trigger_facts cannot contain empty values")
        if any(not item for item in self.blocking_missing_facts):
            raise ValueError("blocking_missing_facts cannot contain empty values")
        return self


class ActionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    priority: int = Field(ge=1)
    risk_level: RiskLevel
    due_date: date | None = None
    depends_on: list[str] = Field(default_factory=list)
    expected_outcome: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_depends_on(self) -> ActionItem:
        if self.action_id in self.depends_on:
            raise ValueError("depends_on cannot include itself")
        if any(not dep for dep in self.depends_on):
            raise ValueError("depends_on cannot contain empty values")
        return self


class DecisionOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default=SCHEMA_VERSION)
    gemelo_id: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    obligations: list[ObligationCandidate] = Field(default_factory=list)
    action_plan: list[ActionItem] = Field(default_factory=list)
    missing_facts: list[MissingFact] = Field(default_factory=list)
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def validate_action_plan_integrity(self) -> DecisionOutput:
        action_ids = [action.action_id for action in self.action_plan]
        if len(action_ids) != len(set(action_ids)):
            raise ValueError("action_plan must have unique action_id")
        valid_ids = set(action_ids)
        for action in self.action_plan:
            unknown = [dep for dep in action.depends_on if dep not in valid_ids]
            if unknown:
                raise ValueError(f"action {action.action_id} depends on unknown actions: {unknown}")
        return self


class CaseState(BaseModel):
    """The tax case as it was before the case -> twin refactor: kept as a VIEW of ``GemeloDigital``.

    The expediente lives in ``gemelo_digital`` (asistente/nucleo/gemelo). This model is what the legacy store
    (``asistente/nucleo/decision/state_store_sqlite.py``) reads and writes on top of it: ``case_id`` is the twin's
    ``gemelo_id``, and ``tax_period`` / ``jurisdiction`` live in the twin's ``metadatos_dominio["fiscal"]``
    (``ejercicio`` / ``jurisdiccion``). New code reads ``GemeloDigital`` directly.
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default=SCHEMA_VERSION)
    case_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    status: CaseStatus = CaseStatus.OPEN
    # Optimistic-concurrency token: the store refuses a write whose version no longer matches the stored one.
    version: int = Field(default=0, ge=0)
    jurisdiction: str = Field(min_length=2)
    tax_period: str = Field(min_length=1)
    facts: list[Fact] = Field(default_factory=list)
    missing_facts: list[MissingFact] = Field(default_factory=list)
    asked_facts: list[str] = Field(default_factory=list)
    ask_counts: dict[str, int] = Field(default_factory=dict)
    gave_up_facts: list[str] = Field(default_factory=list)
    obligation_candidates: list[ObligationCandidate] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
