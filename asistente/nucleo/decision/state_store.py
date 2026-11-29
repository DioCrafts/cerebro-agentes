"""The legacy case-store contract (``CaseState``), kept on top of the twin (``asistente/nucleo/gemelo``).

Before the case -> twin refactor the expediente was a ``CaseState`` in ``case_states``. It is now a
``GemeloDigital`` in ``gemelo_digital``; :class:`CaseStateStore` and its SQLite implementation
(``state_store_sqlite.py``) translate between the two, so callers written against the old contract keep working.
New code uses ``AlmacenGemelo``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from asistente.nucleo.decision.schemas import CaseState
from asistente.nucleo.gemelo.almacen import ConflictoVersionGemeloError


class CaseVersionConflictError(ConflictoVersionGemeloError):
    """A case update lost an optimistic-concurrency race: reload the case and retry (HTTP 409)."""

    def __init__(self, case_id: str, expected: int, found: int) -> None:
        super().__init__(case_id, expected=expected, found=found)

    @property
    def case_id(self) -> str:
        return self.gemelo_id


class CaseStateStore(ABC):
    """Abstract persistence contract for case state and audit trail."""

    @abstractmethod
    def get_case(self, case_id: str) -> CaseState | None:
        """Return the case for ``case_id`` or None when it does not exist."""

    @abstractmethod
    def save_case(self, case_state: CaseState) -> CaseState:
        """Persist a case (create or update) with optimistic concurrency; return the stored state."""

    @abstractmethod
    def list_cases(self, user_id: str) -> list[CaseState]:
        """All the cases of a user, newest first."""

    @abstractmethod
    def append_audit_event(self, case_id: str, event: dict[str, Any]) -> None:
        """Append an audit event to a case."""


__all__ = ["CaseStateStore", "CaseVersionConflictError"]
