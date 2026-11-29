"""The merge of the old per-conversation cases into one account expediente (asistente/plataforma/cuenta/fusion.py)."""

from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3

import pytest

from asistente.nucleo.decision.schemas import FactValueType
from asistente.nucleo.gemelo.almacen import AlmacenGemelo
from asistente.nucleo.modulos.acciones import AccionPendiente, AccionStore
from asistente.nucleo.proactive.store import Notification, NotificationStore
from asistente.plataforma.cuenta import fusion
from asistente.plataforma.cuenta.expediente import caso_de_cuenta, resolver
from asistente.plataforma.operaciones import CopiaError
from tests.cuenta.conftest import caso_antiguo, hecho

VIEJO = datetime(2025, 3, 1, tzinfo=UTC)
NUEVO = datetime(2026, 5, 1, tzinfo=UTC)


def _aviso(case_id: str, key: str, title: str) -> Notification:
    return Notification(case_id=case_id, kind="plazo", key=key, title=title, body="", severity="info")


def _accion(case_id: str) -> AccionPendiente:
    return AccionPendiente(case_id=case_id, modulo="agenda", herramienta="agenda_crear_recordatorio", resumen="r")


@pytest.fixture
def dos_casos(db: str, casos: AlmacenGemelo) -> tuple[str, str]:
    """Two conversations of the same person: an older one (2025) and the newest (2026)."""
    caso_antiguo(
        casos,
        "case_viejo",
        "u1",
        ejercicio="2025",
        hechos=[
            hecho("tipo_renta", "trabajo", cuando=NUEVO),  # the most recent value lives in the OLD case
            hecho("residencia_fiscal", "Madrid", cuando=VIEJO),
            hecho("comunidad_autonoma", "Madrid", cuando=VIEJO),
        ],
    )
    caso_antiguo(
        casos,
        "case_nuevo",
        "u1",
        ejercicio="2026",
        hechos=[
            hecho("tipo_renta", "actividad", cuando=VIEJO),
            hecho("importe_renta_aproximado", 30000.0, cuando=NUEVO, tipo=FactValueType.NUMBER),
        ],
    )
    avisos = NotificationStore(db)
    avisos.add(_aviso("case_viejo", "plazo:renta", "Renta (caso viejo)"))
    avisos.add(_aviso("case_viejo", "plazo:ibi", "IBI"))
    avisos.add(_aviso("case_nuevo", "plazo:renta", "Renta (caso nuevo)"))
    avisos.close()
    acciones = AccionStore(db)
    acciones.add(_accion("case_viejo"))
    acciones.close()
    conn = sqlite3.connect(db)
    with conn:
        conn.execute(
            "INSERT INTO correo_conexiones (case_id, user_id, cuenta, alcance, token_cifrado, conectada_el, estado) "
            "VALUES ('case_viejo', 'u1', 'yo@example.com', '[]', 'gAAAA-secreto', '2025-01-01', 'conectada')"
        )
    conn.close()
    return "case_viejo", "case_nuevo"


def _hechos(casos: AlmacenGemelo, case_id: str) -> dict[str, tuple[object, str | None]]:
    caso = casos.obtener(case_id)
    assert caso is not None
    return {f.name: (f.value, f.ejercicio) for f in caso.facts}


def test_fusiona_los_casos_de_una_persona_con_la_regla_del_mas_reciente(
    db: str, casos: AlmacenGemelo, dos_casos: tuple[str, str], tmp_path: Path
) -> None:
    informe = fusion.fusionar(db, directorio_copia=str(tmp_path / "copias"))

    assert informe.copia is not None and Path(informe.copia).exists()
    [cuenta] = informe.cuentas
    # The survivor is the case updated most recently: the newest conversation keeps its id.
    assert cuenta.case_id_cuenta == "case_nuevo"
    assert cuenta.fusionados == ["case_viejo"]
    assert caso_de_cuenta(db, "u1") == "case_nuevo"
    assert resolver(db, "case_viejo") == "case_nuevo"
    assert casos.obtener("case_viejo") is None

    hechos = _hechos(casos, "case_nuevo")
    # Same fact: the one with the latest updated_at wins, wherever it came from, with the year of its case.
    assert hechos["tipo_renta"] == ("trabajo", "2025")
    assert hechos["residencia_fiscal"] == ("Madrid", "2025")
    assert hechos["importe_renta_aproximado"][0] == 30000.0
    # Household facts carry no year.
    assert hechos["comunidad_autonoma"] == ("Madrid", None)
    # The newest case's year stays the working year.
    assert hechos["periodo_fiscal"][0] == "2026"

    # The loser is in the history and in the audit trail, not lost.
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    historial = conn.execute("SELECT * FROM cuenta_fusion_historial ORDER BY seq").fetchall()
    perdidos = {(f["tabla"], f["clave"]): json.loads(f["fila_json"]) for f in historial}
    assert perdidos[("hechos", "tipo_renta")]["value"] == "actividad"
    eventos = [e["event_type"] for e in casos.listar_auditoria("case_nuevo")]
    assert "hecho_sustituido_en_fusion" in eventos and "casos_fusionados_en_cuenta" in eventos

    # Notices: the same key keeps the more recent case's; the other notice moved over.
    avisos = NotificationStore(db)
    titulos = sorted(n.title for n in avisos.list("case_nuevo"))
    avisos.close()
    assert titulos == ["IBI", "Renta (caso nuevo)"]
    conflicto = [f for f in historial if f["tabla"] == "notifications"]
    assert len(conflicto) == 1 and "Renta (caso viejo)" in conflicto[0]["fila_json"]

    # Pending actions follow, and the case id inside their payload too.
    acciones = AccionStore(db)
    [accion] = acciones.list("case_nuevo")
    acciones.close()
    assert accion.case_id == "case_nuevo"

    # The Gmail connection the old conversation had is now the account's.
    fila = conn.execute("SELECT case_id, token_cifrado FROM correo_conexiones").fetchone()
    assert tuple(fila) == ("case_nuevo", "gAAAA-secreto")
    # A secret never reaches the history.
    assert all("gAAAA-secreto" not in f["fila_json"] for f in historial)
    conn.close()


def test_la_copia_previa_guarda_los_casos_tal_como_estaban(
    db: str, dos_casos: tuple[str, str], tmp_path: Path
) -> None:
    informe = fusion.fusionar(db, directorio_copia=str(tmp_path / "copias"))
    assert informe.copia is not None
    copia = sqlite3.connect(informe.copia)
    ids = sorted(f[0] for f in copia.execute("SELECT gemelo_id FROM gemelo_digital"))
    copia.close()
    assert ids == ["case_nuevo", "case_viejo"]


def test_es_idempotente(db: str, dos_casos: tuple[str, str], tmp_path: Path) -> None:
    fusion.fusionar(db, directorio_copia=str(tmp_path / "copias"))
    assert fusion.pendientes(db) == 0
    segunda = fusion.fusionar(db, directorio_copia=str(tmp_path / "copias2"))
    assert segunda.cuentas == [] and segunda.copia is None
    assert not (tmp_path / "copias2").exists()


def test_dry_run_no_cambia_nada(db: str, casos: AlmacenGemelo, dos_casos: tuple[str, str], tmp_path: Path) -> None:
    informe = fusion.fusionar(db, directorio_copia=str(tmp_path / "copias"), dry_run=True)
    assert informe.cuentas[0].fusionados == ["case_viejo"]
    assert casos.obtener("case_viejo") is not None
    assert resolver(db, "case_viejo") == "case_viejo"
    assert not (tmp_path / "copias").exists()


def test_no_mezcla_personas_distintas(db: str, casos: AlmacenGemelo, tmp_path: Path) -> None:
    caso_antiguo(casos, "case_a", "ana", ejercicio="2025", hechos=[])
    caso_antiguo(casos, "case_b", "bea", ejercicio="2025", hechos=[])
    informe = fusion.fusionar(db, directorio_copia=str(tmp_path / "copias"))
    assert {c.owner_id: c.fusionados for c in informe.cuentas} == {"ana": [], "bea": []}
    assert caso_de_cuenta(db, "ana") == "case_a" and caso_de_cuenta(db, "bea") == "case_b"


def test_sin_copia_no_se_toca_nada(
    db: str, casos: AlmacenGemelo, dos_casos: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import asistente.plataforma.operaciones as operaciones

    def falla(*_a: object, **_k: object) -> Path:
        raise CopiaError("disco lleno")

    monkeypatch.setattr(operaciones, "copiar", falla)
    with pytest.raises(CopiaError):
        fusion.fusionar(db)
    assert casos.obtener("case_viejo") is not None
    assert resolver(db, "case_viejo") == "case_viejo"


def test_los_ids_antiguos_siguen_funcionando_en_la_api(
    db: str, dos_casos: tuple[str, str], tmp_path: Path, cliente
) -> None:
    fusion.fusionar(db, directorio_copia=str(tmp_path / "copias"))
    # The path, the query and a JSON body with the old id all reach the account's expediente.
    assert cliente.get("/cases/case_viejo").json()["gemelo_id"] == "case_nuevo"
    acciones = cliente.get("/acciones", params={"case_id": "case_viejo"}).json()
    assert acciones["case_id"] == "case_nuevo" and len(acciones["acciones"]) == 1
    avisos = cliente.get("/cases/case_viejo/notifications").json()
    assert {n["title"] for n in avisos["notifications"]} == {"IBI", "Renta (caso nuevo)"}
    # A new conversation of the same person gets the account's expediente, not a new case.
    assert cliente.post("/cases", json={"user_id": "u1"}).json()["gemelo_id"] == "case_nuevo"
    info = cliente.get("/cuenta", params={"user_id": "u1"}).json()
    assert info["case_id"] == "case_nuevo" and info["casos_fusionados"] == 1
    historial = cliente.get("/cuenta/historial", params={"user_id": "u1"}).json()["entradas"]
    assert any(e["tabla"] == "hechos" and e["clave"] == "tipo_renta" for e in historial)


def test_borrar_un_dato_borra_tambien_su_historial(db: str, dos_casos: tuple[str, str], tmp_path: Path, cliente) -> None:
    fusion.fusionar(db, directorio_copia=str(tmp_path / "copias"))
    assert cliente.delete("/cases/case_nuevo/facts/tipo_renta").status_code == 200
    historial = cliente.get("/cuenta/historial", params={"user_id": "u1"}).json()["entradas"]
    assert not any(e["clave"] == "tipo_renta" for e in historial)


def test_el_arranque_de_la_api_migra_con_copia(db: str, dos_casos: tuple[str, str]) -> None:
    from fastapi.testclient import TestClient

    from asistente.plataforma.api.api import app

    with TestClient(app):  # the lifespan runs the merge
        pass
    assert resolver(db, "case_viejo") == "case_nuevo"
    copias = list((Path(db).parent / "copias-cuentas").glob("*.sqlite3"))
    assert len(copias) == 1


def test_la_cli_muestra_y_aplica_la_fusion(db: str, dos_casos: tuple[str, str], tmp_path: Path) -> None:
    from click.testing import CliRunner

    from asistente.plataforma.cli.plataforma import cli

    runner = CliRunner()
    previo = runner.invoke(cli, ["cuentas", "--db-path", db, "--dry-run"])
    assert previo.exit_code == 0, previo.output
    assert "Se fusionarían 1 caso(s)" in previo.output and resolver(db, "case_viejo") == "case_viejo"
    hecho = runner.invoke(cli, ["cuentas", "--db-path", db, "--destino", str(tmp_path / "copias")])
    assert hecho.exit_code == 0, hecho.output
    assert "Copia previa:" in hecho.output and resolver(db, "case_viejo") == "case_nuevo"
