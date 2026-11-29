"""The suite never touches ``./data``. The API used to read ``DECISION_STATE_DB_PATH`` once, at import, and keep
its store for the whole process, so every test that created a case through the API wrote it into the database of
``make dev``. These tests pin the three pieces that stop it: the API reads the path when it uses it, each test
starts without the stores of the previous one, and the watch of ``tests/conftest.py`` sees a change in a
directory."""

from __future__ import annotations

import os
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient

from asistente.plataforma import settings
from asistente.plataforma.api import api
from tests.aislamiento import DATA, diferencias, huella


def _expedientes(ruta: str | Path) -> int:
    with sqlite3.connect(ruta) as conn:
        return conn.execute("SELECT COUNT(*) FROM case_states").fetchone()[0]


def test_la_api_guarda_el_expediente_en_la_base_del_test_y_no_en_data(tmp_path) -> None:
    antes = huella(DATA)
    ruta = Path(settings.DECISION_STATE_DB_PATH)
    assert ruta.parent == tmp_path and not ruta.exists()

    creado = TestClient(api.app).post("/cases", json={"user_id": "u1", "jurisdiction": "ES", "tax_period": "2025"})

    assert creado.status_code == 200, creado.text
    assert api.get_case_store().db_path == str(ruta) and api.get_notification_store().db_path == str(ruta)
    assert _expedientes(ruta) == 1
    assert diferencias(antes, huella(DATA)) == []


def test_la_api_lee_la_ruta_al_usarla_y_guarda_un_almacen_por_fichero(tmp_path, monkeypatch) -> None:
    primero = api.get_case_store()
    assert api.get_case_store() is primero  # still one store per file: the schema is not rebuilt on every request

    otra = str(tmp_path / "otra" / "decision_state.sqlite3")
    monkeypatch.setattr(settings, "DECISION_STATE_DB_PATH", otra)

    assert api.get_case_store().db_path == otra and api.get_case_store() is not primero
    assert api.get_notification_store().db_path == otra


def test_cada_test_empieza_sin_los_almacenes_del_anterior() -> None:
    # The stores another test built (there are API tests before this one in any run of the whole suite) point at
    # that test's tmp_path, which pytest deletes: none of them may be handed to this test.
    assert api.get_case_store().db_path == str(Path(settings.DECISION_STATE_DB_PATH))
    assert list(api._accion_stores) == []


def test_fuera_de_un_test_la_ruta_por_defecto_tampoco_es_data() -> None:
    # What tests/conftest.py leaves in the environment for imports and for module- or session-scoped fixtures.
    assert DATA not in Path(os.environ["DECISION_STATE_DB_PATH"]).resolve().parents


def test_la_vigilancia_ve_lo_creado_lo_modificado_y_lo_borrado(tmp_path) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "queda.txt").write_text("igual")
    (tmp_path / "sub" / "cambia.sqlite3").write_text("a")
    (tmp_path / "se_va.json").write_text("{}")
    antes = huella(tmp_path)
    assert diferencias(antes, huella(tmp_path)) == []

    (tmp_path / "sub" / "cambia.sqlite3").write_text("otra cosa")
    (tmp_path / "se_va.json").unlink()
    (tmp_path / "sub" / "nuevo.sqlite3-wal").write_text("")

    assert diferencias(antes, huella(tmp_path)) == [
        "borrado: se_va.json",
        "modificado: sub/cambia.sqlite3",
        "creado: sub/nuevo.sqlite3-wal",
    ]
    assert huella(tmp_path / "no-existe") == {}
