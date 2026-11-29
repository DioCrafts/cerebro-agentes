"""«No volver a preguntar» by kind of action and recipient, only for actions that can be undone."""

from __future__ import annotations

from datetime import date

import pytest

from asistente.nucleo.modulos.acciones import AccionStore, preparar
from asistente.nucleo.proactive.store import NotificationStore
from asistente.plataforma.cuenta import bandeja, reglas
from tests.cuenta.conftest import Agenda


@pytest.fixture
def cuenta(cliente, agenda: Agenda) -> str:
    return cliente.post("/cases", json={"user_id": "u1"}).json()["gemelo_id"]


def _proponer(agenda: Agenda, case_id: str, nombre: str, destinatario: str, db: str):
    assert agenda.modulo is not None
    herramienta = next(h for h in agenda.modulo.herramientas if h.spec.name == nombre)
    accion = preparar(
        case_id=case_id,
        modulo=agenda.modulo,
        herramienta=herramienta,
        argumentos={"calendario": destinatario, "texto": "Pagar el IBI"},
        origen="especialista",
    )
    acciones = AccionStore(db)
    acciones.add(accion)
    return acciones.get(accion.id)


def test_solo_se_admite_para_acciones_que_se_deshacen(cliente, cuenta: str) -> None:
    base = {"modulo": "agenda", "destinatario": "familia@example.com"}
    no = cliente.post("/cuenta/reglas", params={"user_id": "u1"}, json={**base, "herramienta": "agenda_enviar_carta"})
    assert no.status_code == 409 and "no se puede deshacer" in no.json()["detail"]
    si = cliente.post(
        "/cuenta/reglas", params={"user_id": "u1"}, json={**base, "herramienta": "agenda_crear_recordatorio"}
    )
    assert si.status_code == 200, si.text
    regla = si.json()
    assert regla["descripcion"] == "Agenda — Crea un recordatorio" and regla["case_id"] == cuenta
    # The same rule twice is one rule.
    otra = cliente.post(
        "/cuenta/reglas", params={"user_id": "u1"}, json={**base, "herramienta": "agenda_crear_recordatorio"}
    )
    assert otra.json()["id"] == regla["id"]
    assert [r["id"] for r in cliente.get("/cuenta/reglas", params={"user_id": "u1"}).json()["reglas"]] == [regla["id"]]
    assert (
        cliente.post(
            "/cuenta/reglas", params={"user_id": "u1"}, json={"modulo": "agenda", "herramienta": "no_existe"}
        ).status_code
        == 409
    )
    assert cliente.delete(f"/cuenta/reglas/{regla['id']}", params={"user_id": "u1"}).status_code == 204
    assert cliente.delete(f"/cuenta/reglas/{regla['id']}", params={"user_id": "u1"}).status_code == 404


def test_una_regla_ejecuta_sin_preguntar_y_lo_cuenta_en_novedades(
    cliente, cuenta: str, agenda: Agenda, db: str, casos
) -> None:
    cliente.post(
        "/cuenta/reglas",
        params={"user_id": "u1"},
        json={"modulo": "agenda", "herramienta": "agenda_crear_recordatorio", "destinatario": "familia@example.com"},
    )
    hecha = _proponer(agenda, cuenta, "agenda_crear_recordatorio", "familia@example.com", db)
    assert hecha.estado == "ejecutada" and hecha.regla_id is not None
    assert agenda.llamadas == [{"calendario": "familia@example.com", "texto": "Pagar el IBI"}]
    eventos = [e for e in casos.listar_auditoria(cuenta) if e["event_type"] == "accion_confirmada_por_regla"]
    assert eventos and eventos[0]["regla_id"] == hecha.regla_id
    vista = bandeja.construir(db, cuenta, acciones=AccionStore(db), avisos=NotificationStore(db), hoy=date.today())
    assert vista.visto_bueno == []
    assert [(n.fuente, n.por_regla) for n in vista.novedades] == [("accion", True)]


def test_otro_destinatario_u_otra_accion_siguen_pidiendo_visto_bueno(
    cliente, cuenta: str, agenda: Agenda, db: str
) -> None:
    cliente.post(
        "/cuenta/reglas",
        params={"user_id": "u1"},
        json={"modulo": "agenda", "herramienta": "agenda_crear_recordatorio", "destinatario": "familia@example.com"},
    )
    otro = _proponer(agenda, cuenta, "agenda_crear_recordatorio", "jefe@example.com", db)
    carta = _proponer(agenda, cuenta, "agenda_enviar_carta", "familia@example.com", db)
    assert otro.estado == "pendiente" and carta.estado == "pendiente"
    assert agenda.llamadas == []
    vista = bandeja.construir(db, cuenta, acciones=AccionStore(db), avisos=NotificationStore(db), hoy=date.today())
    admite = {v.destinatario: v.admite_regla for v in vista.visto_bueno if v.herramienta == "agenda_crear_recordatorio"}
    assert admite == {"jefe@example.com": True}
    assert [v.admite_regla for v in vista.visto_bueno if v.herramienta == "agenda_enviar_carta"] == [False]


def test_si_la_herramienta_deja_de_deshacerse_se_vuelve_a_preguntar(
    cliente, cuenta: str, agenda: Agenda, db: str, monkeypatch
) -> None:
    cliente.post(
        "/cuenta/reglas",
        params={"user_id": "u1"},
        json={"modulo": "agenda", "herramienta": "agenda_crear_recordatorio", "destinatario": "familia@example.com"},
    )
    # The module changes: the tool is no longer reversible, though old pending actions still say it was.
    monkeypatch.setattr(reglas, "_descripcion", lambda modulo, herramienta: ("Agenda — Crea", False))
    accion = _proponer(agenda, cuenta, "agenda_crear_recordatorio", "familia@example.com", db)
    assert accion.estado == "pendiente" and agenda.llamadas == []
