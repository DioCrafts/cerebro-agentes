"""Unit tests for the source-aware preprocessor registry: registration ordering, first-match-wins probe,
duplicate-id rejection, ``reset_registry`` for test isolation. They need no real files.

La estrategia de la página consolidada del BOE se prueba en ``tests/conocimiento/test_boe_consolidado.py``.
"""

from __future__ import annotations

import pytest

from asistente.conocimiento.fragmento import FragmentoRecuperado
from asistente.conocimiento.processor.strategies import (
    install_default_strategies,
    register,
    registered_strategies,
    reset_registry,
    select_strategy,
)
from asistente.conocimiento.processor.strategies.base import IngestStrategy

# --------------------------------------------------------------------------- #
# Test doubles
# --------------------------------------------------------------------------- #


class _ClaimByExtensionStrategy(IngestStrategy):
    """Test-only strategy: claims files matching a given extension."""

    def __init__(self, strategy_id: str, extension: str) -> None:
        self.strategy_id = strategy_id
        self._extension = extension

    def probe(self, file_path: str) -> bool:
        return file_path.endswith(self._extension)

    def parse(self, file_path: str):
        return [
            FragmentoRecuperado(
                texto=f"parsed by {self.strategy_id}",
                metadatos={
                    "source_file": file_path,
                    "chunk_id": f"{self.strategy_id}-0",
                    "_strategy_id": self.strategy_id,
                },
            )
        ]


@pytest.fixture(autouse=True)
def _isolate_registry():
    """Every test starts with a clean registry — strategies registered in
    one test never leak into another."""
    reset_registry()
    yield
    reset_registry()


# --------------------------------------------------------------------------- #
# Registry mechanics
# --------------------------------------------------------------------------- #


def test_register_then_select_returns_registered_strategy() -> None:
    s = _ClaimByExtensionStrategy("test-html-v1", ".html")
    register(s)

    selected = select_strategy("/some/file.html")

    assert selected is s


def test_select_strategy_raises_when_no_strategy_claims_file() -> None:
    # Empty registry: nothing claims anything.
    with pytest.raises(RuntimeError, match="No ingest strategy claimed"):
        select_strategy("/x.txt")


def test_probe_first_match_wins_in_registration_order() -> None:
    first = _ClaimByExtensionStrategy("specialised", ".html")
    second = _ClaimByExtensionStrategy("fallback", ".html")
    register(first)
    register(second)

    # Both claim the file; first registered wins.
    assert select_strategy("/x.html") is first


def test_duplicate_strategy_id_is_rejected_loudly() -> None:
    register(_ClaimByExtensionStrategy("dup-id", ".a"))

    with pytest.raises(ValueError, match="already registered"):
        register(_ClaimByExtensionStrategy("dup-id", ".b"))


def test_reset_registry_clears_all_strategies() -> None:
    register(_ClaimByExtensionStrategy("x", ".x"))
    register(_ClaimByExtensionStrategy("y", ".y"))
    assert len(registered_strategies()) == 2

    reset_registry()

    assert registered_strategies() == []


def test_install_default_strategies_is_idempotent() -> None:
    install_default_strategies()
    first = [s.strategy_id for s in registered_strategies()]
    install_default_strategies()
    second = [s.strategy_id for s in registered_strategies()]

    assert first == second
    # Default fallback must be registered last so it doesn't shadow
    # specialised strategies.
    assert second[-1] == "default-docling-v1"
