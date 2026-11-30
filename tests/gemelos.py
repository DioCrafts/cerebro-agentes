"""Builders of ``GemeloDigital`` for the tests (what ``CaseState(...)`` was before the case -> twin refactor).

The tax data a case kept in its own fields now lives in the twin's ``metadatos_dominio["fiscal"]``: ``tax_period``
is ``ejercicio`` and ``jurisdiction`` is ``ambito_territorial`` (``asistente/ambitos/fiscal``).
"""

from __future__ import annotations

from typing import Any

from asistente.ambitos.fiscal.vocabulario import FISCAL_FACT_TYPES
from asistente.nucleo.decision.fact_extractor import SHARED_HOUSEHOLD_FACTS
from asistente.nucleo.decision.schemas import Fact, FactValueType
from asistente.nucleo.gemelo import GemeloDigital

# Every fact a tax twin may hold and its type: the household's plus the tax vocabulary.
TIPOS_DE_HECHO: dict[str, FactValueType] = {**SHARED_HOUSEHOLD_FACTS, **FISCAL_FACT_TYPES}


def gemelo(
    gemelo_id: str = "c1",
    user_id: str | None = "u1",
    *,
    ejercicio: str | int | None = None,
    ambito_territorial: str | None = None,
    facts: list[Fact] | None = None,
    **campos: Any,
) -> GemeloDigital:
    """A twin with its tax metadata (only what is given) and ``facts``; ``campos`` go to ``GemeloDigital``."""
    fiscal: dict[str, Any] = {}
    if ejercicio is not None:
        fiscal["ejercicio"] = str(ejercicio)
    if ambito_territorial is not None:
        fiscal["ambito_territorial"] = ambito_territorial
    metadatos = dict(campos.pop("metadatos_dominio", {}) or {})
    if fiscal:
        metadatos["fiscal"] = {**metadatos.get("fiscal", {}), **fiscal}
    return GemeloDigital(
        gemelo_id=gemelo_id, user_id=user_id, facts=list(facts or []), metadatos_dominio=metadatos, **campos
    )


def hecho(name: str, value: Any, *, source: str = "t", confidence: float = 1.0, **campos: Any) -> Fact:
    """A fact of the known vocabulary, typed as the extractor would type it."""
    return Fact(
        fact_id=campos.pop("fact_id", f"fact_{name}"),
        name=name,
        value=value,
        value_type=campos.pop("value_type", TIPOS_DE_HECHO[name]),
        source=source,
        confidence=confidence,
        **campos,
    )


__all__ = ["TIPOS_DE_HECHO", "gemelo", "hecho"]
