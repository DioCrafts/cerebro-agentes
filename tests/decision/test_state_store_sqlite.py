"""The twin store (``AlmacenGemelo``): what ``SQLiteCaseStateStore`` covered before the case -> twin refactor."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from asistente.nucleo.decision.schemas import Fact, FactValueType
from asistente.nucleo.gemelo import AlmacenGemelo, ConflictoVersionGemeloError, GemeloDigital
from tests.gemelos import gemelo


def _build_case(case_id: str, user_id: str, updated_at: datetime, residencia: str = "ES") -> GemeloDigital:
    return gemelo(
        case_id,
        user_id,
        ejercicio="2025",
        ambito_territorial="ES",
        facts=[
            Fact(
                fact_id=f"fact_{case_id}",
                name="residencia_fiscal",
                value=residencia,
                value_type=FactValueType.STRING,
                source="user_input",
                confidence=0.9,
                updated_at=updated_at,
            )
        ],
        creado_el=updated_at,
        actualizado_el=updated_at,
    )


def test_save_and_get_case_roundtrip(tmp_path: pytest.TempPathFactory) -> None:
    db = tmp_path / "state.db"
    store = AlmacenGemelo(str(db))
    now = datetime.now(UTC)
    case = _build_case("case_1", "user_1", now)

    store.guardar(case)
    fetched = store.obtener("case_1")

    assert fetched is not None
    assert fetched.gemelo_id == case.gemelo_id
    assert fetched.user_id == case.user_id
    assert fetched.facts[0].name == "residencia_fiscal"
    assert fetched.obtener_metadato_dominio("fiscal", "ejercicio") == "2025"
    assert fetched.obtener_metadato_dominio("fiscal", "ambito_territorial") == "ES"


def test_save_case_upsert_updates_existing_record(tmp_path: pytest.TempPathFactory) -> None:
    db = tmp_path / "state.db"
    store = AlmacenGemelo(str(db))
    t1 = datetime.now(UTC) - timedelta(minutes=2)

    store.guardar(_build_case("case_1", "user_1", t1))
    stored = store.obtener("case_1")
    assert stored is not None
    updated_case = _build_case("case_1", "user_1", t1, residencia="PT").model_copy(update={"version": stored.version})
    store.guardar(updated_case)

    fetched = store.obtener("case_1")
    assert fetched is not None
    assert fetched.facts[0].value == "PT"
    # The store stamps the write time itself.
    assert fetched.updated_at > t1


def test_save_case_bumps_version_on_update(tmp_path: pytest.TempPathFactory) -> None:
    store = AlmacenGemelo(str(tmp_path / "state.db"))
    now = datetime.now(UTC)

    created = store.guardar(_build_case("case_1", "user_1", now))
    assert created.version == 1  # a new twin is stored as version 1

    reloaded = store.obtener("case_1")
    assert reloaded is not None and reloaded.version == 1
    bumped = store.guardar(reloaded)
    assert bumped.version == 2
    assert store.obtener("case_1").version == 2  # type: ignore[union-attr]


def test_save_case_raises_on_stale_version(tmp_path: pytest.TempPathFactory) -> None:
    store = AlmacenGemelo(str(tmp_path / "state.db"))
    now = datetime.now(UTC)
    store.guardar(_build_case("case_1", "user_1", now))

    # Two readers both observe the same version (concurrent turns on the same case).
    reader_a = store.obtener("case_1")
    reader_b = store.obtener("case_1")
    assert reader_a is not None and reader_b is not None

    # First write wins and advances the row.
    store.guardar(reader_a)

    # Second write still expects the old version → optimistic-concurrency conflict
    # instead of silently clobbering reader_a's update (lost update).
    with pytest.raises(ConflictoVersionGemeloError):
        store.guardar(reader_b)


def test_list_cases_by_user_sorted_desc(tmp_path: pytest.TempPathFactory) -> None:
    db = tmp_path / "state.db"
    store = AlmacenGemelo(str(db))
    base = datetime.now(UTC)

    store.guardar(_build_case("case_old", "user_1", base))
    store.guardar(_build_case("case_new", "user_1", base + timedelta(minutes=1)))
    store.guardar(_build_case("case_other_user", "user_2", base + timedelta(minutes=3)))

    cases = store.listar_por_usuario("user_1")

    assert [case.gemelo_id for case in cases] == ["case_new", "case_old"]


def test_append_audit_event_and_retrieve_sequence(tmp_path: pytest.TempPathFactory) -> None:
    db = tmp_path / "state.db"
    store = AlmacenGemelo(str(db))
    now = datetime.now(UTC)
    store.guardar(_build_case("case_1", "user_1", now))

    store.registrar_auditoria("case_1", {"event_type": "case_created", "actor": "system"})
    store.registrar_auditoria("case_1", {"event_type": "question_asked", "actor": "assistant"})

    events = store.listar_auditoria("case_1")
    assert len(events) == 2
    assert events[0]["event_type"] == "case_created"
    assert events[1]["event_type"] == "question_asked"
    assert "event_time" in events[0]


def test_append_audit_event_unknown_case_raises(tmp_path: pytest.TempPathFactory) -> None:
    db = tmp_path / "state.db"
    store = AlmacenGemelo(str(db))

    with pytest.raises(KeyError):
        store.registrar_auditoria("unknown_case", {"event_type": "x"})


def test_connection_is_reused_across_operations(tmp_path: pytest.TempPathFactory) -> None:
    store = AlmacenGemelo(str(tmp_path / "state.db"))
    with store._lock:
        first = store._get_conn()
        second = store._get_conn()
    assert first is second


def test_close_is_idempotent_and_reopens_lazily(tmp_path: pytest.TempPathFactory) -> None:
    store = AlmacenGemelo(str(tmp_path / "state.db"))
    store.close()
    store.close()  # second close must not raise

    now = datetime.now(UTC)
    store.guardar(_build_case("case_1", "user_1", now))  # reopens the connection
    assert store.obtener("case_1") is not None


def test_failed_operation_leaves_reused_connection_usable(tmp_path: pytest.TempPathFactory) -> None:
    # A failed statement must roll back without poisoning the shared connection
    # for the next caller (the connection is not recreated per call).
    store = AlmacenGemelo(str(tmp_path / "state.db"))
    with pytest.raises(KeyError):
        store.registrar_auditoria("unknown_case", {"event_type": "x"})

    now = datetime.now(UTC)
    store.guardar(_build_case("case_1", "user_1", now))
    assert store.obtener("case_1") is not None


def test_basic_concurrency_with_parallel_upserts(tmp_path: pytest.TempPathFactory) -> None:
    db = tmp_path / "state.db"
    store = AlmacenGemelo(str(db))
    base = datetime.now(UTC)

    def worker(index: int) -> None:
        case = _build_case(f"case_{index}", "user_concurrent", base + timedelta(seconds=index))
        store.guardar(case)
        store.registrar_auditoria(case.gemelo_id, {"event_type": "saved", "worker": index})

    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = [executor.submit(worker, idx) for idx in range(20)]
    for future in futures:
        future.result()

    cases = store.listar_por_usuario("user_concurrent")
    assert len(cases) == 20
    events = store.listar_auditoria("case_0")
    assert len(events) == 1
    assert events[0]["event_type"] == "saved"
