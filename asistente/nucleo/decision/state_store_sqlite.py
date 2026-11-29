"""``SQLiteCaseStateStore``: the legacy ``CaseState`` store, as a view over the twin's store (``AlmacenGemelo``).

The rows are ``gemelo_digital`` rows (and ``audit_events`` keyed by ``gemelo_id``): a case saved here is the same
twin the API and the modules read, and a twin they write reads back here as a ``CaseState``. The translation:

* ``case_id`` <-> ``gemelo_id``; ``status``, ``user_id``, ``version``, the facts and the bookkeeping lists as they are.
* ``tax_period`` <-> ``metadatos_dominio["fiscal"]["ejercicio"]`` (else the ``periodo_fiscal`` fact);
  ``jurisdiction`` <-> ``metadatos_dominio["fiscal"]["jurisdiccion"]`` (``"ES"`` when absent).
* Saving keeps what only the twin has (entities, relations, series, other domains' metadata).

Concurrency is the twin store's (optimistic, by ``version``); a lost race raises :class:`CaseVersionConflictError`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from asistente.nucleo.decision.schemas import CaseState, CaseStatus
from asistente.nucleo.decision.state_store import CaseStateStore, CaseVersionConflictError
from asistente.nucleo.gemelo.almacen import AL_BORRAR, AL_GUARDAR, AlmacenGemelo, ConflictoVersionGemeloError
from asistente.nucleo.gemelo.modelo import GemeloDigital

_SIN_USUARIO = "desconocido"


def _ejercicio(gemelo: GemeloDigital) -> str:
    valor = gemelo.obtener_metadato_dominio("fiscal", "ejercicio")
    if valor not in (None, ""):
        return str(valor)
    for fact in gemelo.facts:
        if fact.name == "periodo_fiscal" and str(fact.value).strip():
            return str(fact.value)
    return str(gemelo.creado_el.year)


def desde_gemelo(gemelo: GemeloDigital) -> CaseState:
    """The ``CaseState`` view of a twin."""
    return CaseState(
        case_id=gemelo.gemelo_id,
        user_id=gemelo.user_id or _SIN_USUARIO,
        status=CaseStatus(gemelo.status.value if hasattr(gemelo.status, "value") else str(gemelo.status)),
        version=gemelo.version,
        jurisdiction=str(gemelo.obtener_metadato_dominio("fiscal", "jurisdiccion") or "ES"),
        tax_period=_ejercicio(gemelo),
        facts=list(gemelo.facts),
        missing_facts=list(gemelo.missing_facts),
        asked_facts=list(gemelo.asked_facts),
        ask_counts=dict(gemelo.ask_counts),
        gave_up_facts=list(gemelo.gave_up_facts),
        obligation_candidates=list(gemelo.obligation_candidates),
        created_at=gemelo.creado_el,
        updated_at=gemelo.actualizado_el,
    )


def a_gemelo(case: CaseState, base: GemeloDigital | None = None) -> GemeloDigital:
    """The twin a ``CaseState`` describes, keeping what only ``base`` (the stored twin) has."""
    meta: dict[str, dict[str, Any]] = {k: dict(v) for k, v in (base.metadatos_dominio if base else {}).items()}
    fiscal = meta.setdefault("fiscal", {})
    fiscal["ejercicio"] = case.tax_period
    fiscal["jurisdiccion"] = case.jurisdiction
    return GemeloDigital(
        gemelo_id=case.case_id,
        user_id=None if case.user_id == _SIN_USUARIO else case.user_id,
        status=case.status,
        entidades=dict(base.entidades) if base else {},
        relaciones=list(base.relaciones) if base else [],
        series=dict(base.series) if base else {},
        metadatos_dominio=meta,
        facts=list(case.facts),
        missing_facts=list(case.missing_facts),
        asked_facts=list(case.asked_facts),
        ask_counts=dict(case.ask_counts),
        gave_up_facts=list(case.gave_up_facts),
        obligation_candidates=list(case.obligation_candidates),
        version=case.version,
        creado_el=case.created_at,
        actualizado_el=case.updated_at,
    )


class SQLiteCaseStateStore(CaseStateStore):
    """The ``CaseState`` contract over ``AlmacenGemelo`` (same database file, same rows)."""

    def __init__(self, db_path: str) -> None:
        self.db_path = str(Path(db_path)) if db_path != ":memory:" else db_path
        self.gemelos = AlmacenGemelo(self.db_path)

    def close(self) -> None:
        self.gemelos.close()

    def get_case(self, case_id: str) -> CaseState | None:
        gemelo = self.gemelos.obtener(case_id)
        return desde_gemelo(gemelo) if gemelo is not None else None

    def save_case(self, case_state: CaseState) -> CaseState:
        base = self.gemelos.obtener(case_state.case_id)
        if base is not None and base.version != case_state.version:
            raise CaseVersionConflictError(case_state.case_id, expected=case_state.version, found=base.version)
        try:
            guardado = self.gemelos.guardar(a_gemelo(case_state, base))
        except ConflictoVersionGemeloError as exc:
            raise CaseVersionConflictError(case_state.case_id, expected=exc.expected, found=exc.found) from exc
        return desde_gemelo(guardado)

    def list_cases(self, user_id: str) -> list[CaseState]:
        return [desde_gemelo(g) for g in self.gemelos.listar_por_usuario(user_id)]

    def list_all_cases(self) -> list[CaseState]:
        """Every stored case, newest first (batch jobs)."""
        return [desde_gemelo(g) for g in self.gemelos.listar_todos()]

    def append_audit_event(self, case_id: str, event: dict[str, Any]) -> None:
        self.gemelos.registrar_auditoria(case_id, event)

    def list_audit_events(self, case_id: str) -> list[dict[str, Any]]:
        return self.gemelos.listar_auditoria(case_id)

    def redact_fact_in_audit(self, case_id: str, fact_name: str) -> int:
        return self.gemelos.redactar_hecho_auditoria(case_id, fact_name)

    def delete_case(self, case_id: str) -> bool:
        return self.gemelos.borrar(case_id)


__all__ = ["AL_BORRAR", "AL_GUARDAR", "SQLiteCaseStateStore", "a_gemelo", "desde_gemelo"]
