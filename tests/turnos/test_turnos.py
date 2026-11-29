"""Durable turns (asistente/plataforma/turnos): a turn outlives its client and resumes from ``Last-Event-ID``; only
«Detener» or the end of the disconnection margin stop it; cost, duration and turn id land in ``llm_usage``; the
conversations live on the server; the browser's history is imported once; the push notice goes only when nobody
watches."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import timedelta
import json
from pathlib import Path
import threading
import time
from typing import Any

from fastapi.testclient import TestClient
import pytest

from asistente.nucleo.agent.agent import AgentMode, AgentResult
from asistente.plataforma import settings
from asistente.plataforma.api import sse
from asistente.plataforma.api.api import app, get_agent
from asistente.plataforma.ops import consumo
from asistente.plataforma.ops.consumo import ConsumoStore, MeteredProvider, TurnoCanceladoError, contexto_consumo
from asistente.plataforma.push import envio
from asistente.plataforma.turnos import _almacenes, almacen_para
from asistente.plataforma.turnos.almacen import AlmacenTurnos, ahora, normalizar
from asistente.plataforma.turnos.vivos import PROCESO, GestorTurnos, gestor
from tests.agent.fakes import ScriptedProvider

client = TestClient(app)


@pytest.fixture(autouse=True)
def _limpio(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, Any]]]:
    avisos: list[dict[str, Any]] = []
    monkeypatch.setattr(gestor(), "avisador", lambda **kw: avisos.append(kw))
    monkeypatch.setattr(settings, "TURNO_MARGEN_DESCONEXION_SEGUNDOS", 300.0)
    yield avisos
    app.dependency_overrides.pop(get_agent, None)
    for almacen in _almacenes.values():
        almacen.close()
    _almacenes.clear()


@pytest.fixture
def avisos(_limpio: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return _limpio


class _Agente:
    """Emits ``antes`` progress events, waits until ``seguir`` is set, emits one more and answers."""

    def __init__(self, antes: int = 2) -> None:
        self.antes = antes
        self.seguir = threading.Event()
        self.fin = threading.Event()
        self.cancelado = False

    def run(self, query: str, *, on_event: Any = None, **_: Any) -> AgentResult:
        try:
            for i in range(self.antes):
                on_event({"type": "thinking", "step": i})
            self.seguir.wait(10)
            on_event({"type": "text_delta", "text": "La respuesta"})
            return AgentResult(answer=f"Respuesta a: {query}", mode=AgentMode.UNVERIFIED, provider="p", model="m")
        except TurnoCanceladoError:
            self.cancelado = True
            raise
        finally:
            self.fin.set()


class _AgenteQueEspera(_Agente):
    """Like :class:`_Agente`, but checks for cancellation while it waits (as a model call would)."""

    def run(self, query: str, *, on_event: Any = None, **_: Any) -> AgentResult:
        try:
            on_event({"type": "thinking", "step": 0})
            while not self.seguir.wait(0.02):
                on_event({"type": "thinking", "step": 1})
            return AgentResult(answer="fin", mode=AgentMode.UNVERIFIED, provider="p", model="m")
        except TurnoCanceladoError:
            self.cancelado = True
            raise
        finally:
            self.fin.set()


def _scope(cuerpo: bytes) -> dict[str, Any]:
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/agent/stream",
        "raw_path": b"/agent/stream",
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"testserver"),
            (b"content-type", b"application/json"),
            (b"content-length", str(len(cuerpo)).encode()),
        ],
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }


def _empezar_y_cortar(cuerpo: dict[str, Any], *, tras: int) -> list[dict[str, Any]]:
    """POST /agent/stream and drop the connection after ``tras`` events (a reload, a lost signal)."""
    datos = json.dumps(cuerpo).encode()
    recibido: list[bytes] = []

    async def conversar() -> None:
        pendientes = [{"type": "http.request", "body": datos, "more_body": False}]
        cortar = asyncio.Event()

        async def receive() -> dict[str, Any]:
            if pendientes:
                return pendientes.pop(0)
            await cortar.wait()
            return {"type": "http.disconnect"}

        async def send(mensaje: dict[str, Any]) -> None:
            recibido.append(mensaje.get("body", b""))
            if len(sse.leer_eventos(b"".join(recibido).decode())) >= tras:
                cortar.set()

        await asyncio.wait_for(app(_scope(datos), receive, send), timeout=10)

    asyncio.run(conversar())
    return sse.leer_eventos(b"".join(recibido).decode())


def _esperar(condicion: Any, segundos: float = 5.0) -> None:
    limite = time.monotonic() + segundos
    while not condicion():
        assert time.monotonic() < limite, "timed out"
        time.sleep(0.02)


# --- a turn survives its client ---------------------------------------------------------------------------------


def test_a_turn_survives_a_disconnection_and_resumes_from_the_last_event_id() -> None:
    agente = _Agente(antes=2)
    app.dependency_overrides[get_agent] = lambda: agente
    vistos = _empezar_y_cortar({"query": "¿Cuánto pago de IRPF?", "conversacion_id": "conv_prueba_1"}, tras=2)

    assert vistos[0]["event"] == "turno" and vistos[0]["id"] == "1"
    turno_id = vistos[0]["data"]["turno_id"]
    assert vistos[0]["data"]["conversacion_id"] == "conv_prueba_1"
    ultimo = vistos[-1]["id"]

    # The client is gone and the turn is still running: nothing cancelled it.
    time.sleep(0.3)
    assert not agente.fin.is_set() and not agente.cancelado
    assert client.get(f"/turnos/{turno_id}").json()["estado"] == "en_curso"

    agente.seguir.set()
    respuesta = client.get(f"/turnos/{turno_id}/eventos", headers={"Last-Event-ID": ultimo})
    eventos = sse.leer_eventos(respuesta.text)
    # Exactly what was missed, numbered on from there, ending with the answer.
    assert [int(e["id"]) for e in eventos] == list(range(int(ultimo) + 1, int(ultimo) + 1 + len(eventos)))
    assert eventos[-1]["event"] == "result"
    assert eventos[-1]["data"]["answer"] == "Respuesta a: ¿Cuánto pago de IRPF?"
    assert {e["id"] for e in eventos}.isdisjoint({e["id"] for e in vistos})

    _esperar(lambda: client.get(f"/turnos/{turno_id}").json()["estado"] == "terminado")
    turno = client.get(f"/turnos/{turno_id}").json()
    assert turno["duracion_ms"] >= 300 and turno["resultado"]["answer"].startswith("Respuesta a:")

    # A finished turn replays in full from the store (another tab, another process).
    todo = sse.leer_eventos(client.get(f"/turnos/{turno_id}/eventos").text)
    assert todo[0]["event"] == "turno" and todo[-1]["event"] == "result"
    assert [e["id"] for e in todo] == [str(i) for i in range(1, len(todo) + 1)]

    conversacion = client.get("/chats/conv_prueba_1").json()
    assert [t["id"] for t in conversacion["lista_turnos"]] == [turno_id]
    assert conversacion["titulo"] == "¿Cuánto pago de IRPF?"


def test_a_turn_nobody_comes_back_to_is_cancelled_when_the_margin_runs_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "TURNO_MARGEN_DESCONEXION_SEGUNDOS", 0.3)
    agente = _AgenteQueEspera()
    app.dependency_overrides[get_agent] = lambda: agente
    vistos = _empezar_y_cortar({"query": "hola"}, tras=2)
    turno_id = vistos[0]["data"]["turno_id"]
    assert vistos[0]["data"]["conversacion_id"].startswith("c_")  # the server opened a conversation

    assert agente.fin.wait(5) and agente.cancelado
    _esperar(lambda: client.get(f"/turnos/{turno_id}").json()["estado"] == "cancelado")
    turno = client.get(f"/turnos/{turno_id}").json()
    assert turno["motivo"] == "abandonado" and turno["error"]["status"] == 499
    final = sse.leer_eventos(client.get(f"/turnos/{turno_id}/eventos").text)[-1]
    assert final["event"] == "error" and final["data"]["motivo"] == "abandonado"


def test_coming_back_within_the_margin_keeps_the_turn_alive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "TURNO_MARGEN_DESCONEXION_SEGUNDOS", 0.5)
    agente = _AgenteQueEspera()
    app.dependency_overrides[get_agent] = lambda: agente
    turno_id = _empezar_y_cortar({"query": "hola"}, tras=2)[0]["data"]["turno_id"]
    resultado: dict[str, Any] = {}

    def volver() -> None:  # a new listener before the margin ends, then the answer arrives
        resultado["texto"] = client.get(f"/turnos/{turno_id}/eventos", headers={"Last-Event-ID": "2"}).text

    hilo = threading.Thread(target=volver)
    hilo.start()
    time.sleep(0.9)  # longer than the margin: the open stream holds the turn
    agente.seguir.set()
    hilo.join(5)
    assert not agente.cancelado
    assert sse.leer_eventos(resultado["texto"])[-1]["event"] == "result"


def test_detener_is_the_only_way_to_stop_it_and_the_stream_says_so() -> None:
    agente = _AgenteQueEspera()
    app.dependency_overrides[get_agent] = lambda: agente
    turno_id = _empezar_y_cortar({"query": "hola"}, tras=2)[0]["data"]["turno_id"]

    respuesta = client.post(f"/turnos/{turno_id}/detener", json={})
    assert respuesta.status_code == 200 and respuesta.json()["detenido"] is True
    assert agente.fin.wait(5) and agente.cancelado
    final = sse.leer_eventos(client.get(f"/turnos/{turno_id}/eventos").text)[-1]
    assert final["event"] == "error" and final["data"] == {
        "status": 499,
        "detail": "Has detenido la consulta.",
        "motivo": "detenido",
    }
    _esperar(lambda: client.get(f"/turnos/{turno_id}").json()["estado"] == "cancelado")
    assert client.post(f"/turnos/{turno_id}/detener", json={}).json()["detenido"] is False


def test_a_turn_left_running_by_a_dead_process_reads_as_interrupted() -> None:
    almacen = almacen_para(settings.DECISION_STATE_DB_PATH)
    almacen.crear_turno(
        "tur_huerfano",
        propietario="operador",
        conversacion_id="conv_huerfana",
        case_id=None,
        pregunta="hola",
        proceso="otra-maquina:1:abc",
    )
    with almacen._transaccion() as conn:
        conn.execute(
            "UPDATE turnos SET actualizado = ? WHERE id = 'tur_huerfano'",
            ((ahora() - timedelta(minutes=5)).isoformat(),),
        )
    assert client.get("/turnos/tur_huerfano").json()["estado"] == "interrumpido"
    final = sse.leer_eventos(client.get("/turnos/tur_huerfano/eventos").text)[-1]
    assert final["event"] == "error" and final["data"]["motivo"] == "interrumpido"


def test_somebody_elses_turn_or_conversation_is_a_404() -> None:
    almacen = almacen_para(settings.DECISION_STATE_DB_PATH)
    almacen.crear_turno(
        "tur_ajeno",
        propietario="otra-cuenta",
        conversacion_id="conv_ajena",
        case_id=None,
        pregunta="x",
        proceso=PROCESO,
    )
    assert client.get("/turnos/tur_ajeno").status_code == 404
    assert client.get("/turnos/tur_ajeno/eventos").status_code == 404
    assert client.post("/turnos/tur_ajeno/detener", json={}).status_code == 404
    assert client.get("/chats/conv_ajena").status_code == 404
    assert client.delete("/chats/conv_ajena").status_code == 404


# --- cost, duration and the turn's id in llm_usage --------------------------------------------------------------


def test_the_durable_turn_id_is_the_turn_id_of_its_model_calls(tmp_path: Path) -> None:
    store = ConsumoStore(str(tmp_path / "s.sqlite3"), precios=consumo.cargar_precios(consumo.PRECIOS_PATH))
    medido = MeteredProvider(ScriptedProvider([], [{"a": 1}]), store, purpose="hechos")
    with contexto_consumo(user_id="u1", turno_id="tur_1"):
        medido.complete_json(system="S", user="u", schema={}, schema_name="x")
    fila = store._conn.execute("SELECT turn_id, duration_s FROM llm_usage").fetchone()
    assert fila["turn_id"] == "tur_1" and fila["duration_s"] >= 0
    assert store.coste_de_turno("nadie") is None


def test_the_turn_row_keeps_its_cost_from_llm_usage(tmp_path: Path) -> None:
    almacen = AlmacenTurnos(str(tmp_path / "t.sqlite3"))
    gestor_ = GestorTurnos(coste_de=lambda _db, _id: consumo.Decimal("0.0123"))
    gestor_.avisador = None
    turno = gestor_.iniciar(
        almacen,
        propietario="operador",
        conversacion_id="conv_coste",
        case_id=None,
        pregunta="p",
        ejecutar=lambda t: t.publicar("result", {"answer": "ok"}),
    )
    _esperar(lambda: almacen.turno(turno.id).estado == "terminado")  # type: ignore[union-attr]
    guardado = almacen.turno(turno.id)
    assert guardado is not None and str(guardado.coste_usd) == "0.012300"
    almacen.close()


# --- the push notice --------------------------------------------------------------------------------------------


def test_a_long_turn_that_ends_with_nobody_watching_sends_a_push(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setattr(settings, "TURNO_AVISO_LARGO_SEGUNDOS", 0.0)
    almacen = AlmacenTurnos(str(tmp_path / "t.sqlite3"))
    gestor_ = GestorTurnos(coste_de=lambda _db, _id: None)
    avisos: list[dict[str, Any]] = []
    gestor_.avisador = lambda **kw: avisos.append(kw)

    sin_nadie = gestor_.iniciar(
        almacen,
        propietario="u1",
        conversacion_id="conv_push",
        case_id=None,
        pregunta="p",
        ejecutar=lambda t: t.publicar("result", {"answer": "ok"}),
    )
    _esperar(lambda: almacen.turno(sin_nadie.id).estado == "terminado")  # type: ignore[union-attr]
    assert avisos == [{"propietario": "u1", "enlace": "/c/conv_push", "db_path": almacen.db_path}]

    # Somebody is reading it: no notice.
    seguir = threading.Event()

    def ejecutar(turno: Any) -> None:
        seguir.wait(5)
        turno.publicar("result", {"answer": "ok"})

    mirado = gestor_.iniciar(
        almacen, propietario="u1", conversacion_id="conv_push", case_id=None, pregunta="p2", ejecutar=ejecutar
    )
    mirado.entra_oyente(lambda: None)
    seguir.set()
    _esperar(lambda: almacen.turno(mirado.id).estado == "terminado")  # type: ignore[union-attr]
    assert len(avisos) == 1
    almacen.close()


def test_the_finished_push_says_nothing_of_the_turn_and_only_links_inside_the_app() -> None:
    carga = envio.carga_para(None, tipo="terminado", enlace="/c/conv_1")
    assert carga == {
        "titulo": "Asistente",
        "cuerpo": envio.TEXTO_TERMINADO,
        "url": "/c/conv_1",
        "etiqueta": envio.ETIQUETA,
    }
    for fuera in ("https://malo.example/x", "//malo.example/x", ""):
        assert envio.carga_para(None, tipo="terminado", enlace=fuera)["url"] == envio.ENLACE_AVISOS
    assert envio.avisar_terminado("x.sqlite3", "u1", "/c/1") is False  # Web Push not configured: nothing to do


# --- conversations on the server ------------------------------------------------------------------------------


def _conversacion_del_navegador(conv_id: str, preguntas: list[str], **extra: Any) -> dict[str, Any]:
    return {
        "id": conv_id,
        "title": extra.pop("title", ""),
        "caseId": extra.pop("caseId", None),
        "turns": [
            {
                "id": f"t{i}",
                "userText": p,
                "envelope": {"answer": f"Sobre la deducción por educación {i}", "mode": "cited", "citations": []},
                "claims": [],
                "obligations": [],
                "activity": [{"label": "Busqué", "detail": "BOE"}],
                "elapsedMs": 1200,
            }
            for i, p in enumerate(preguntas)
        ],
        "facts": [{"name": "edad", "value": 40}],
        "obligations": [],
        "taxPeriod": "2025",
        "updatedAt": 1_764_000_000_000,
        **extra,
    }


def test_the_browser_history_is_imported_once_and_never_duplicated() -> None:
    cuerpo = {
        "conversaciones": [
            _conversacion_del_navegador("conv_navegador_1", ["¿Puedo deducir el gimnasio?", "¿Y la academia?"]),
            _conversacion_del_navegador("conv_navegador_2", ["Mi hipoteca"], title="Hipoteca"),
            _conversacion_del_navegador("conv_vacia_000", []),
        ]
    }
    assert client.get("/chats/importacion").json() == {"hecha": False, "importacion": None}
    primera = client.post("/chats/importar", json=cuerpo).json()
    assert (primera["importadas"], primera["ya_estaban"], primera["descartadas"]) == (2, 0, 1)
    segunda = client.post("/chats/importar", json=cuerpo).json()
    assert (segunda["importadas"], segunda["ya_estaban"]) == (0, 2)
    assert client.get("/chats/importacion").json()["hecha"] is True

    lista = client.get("/chats").json()["conversaciones"]
    assert sorted(c["id"] for c in lista) == ["conv_navegador_1", "conv_navegador_2"]
    conv = client.get("/chats/conv_navegador_1").json()
    assert conv["importada"] is True and conv["titulo"] == "¿Puedo deducir el gimnasio?"
    assert [t["pregunta"] for t in conv["lista_turnos"]] == ["¿Puedo deducir el gimnasio?", "¿Y la academia?"]
    # The client's own record comes back as it was sent, extra fields included.
    assert conv["lista_turnos"][0]["importado"]["activity"] == [{"label": "Busqué", "detail": "BOE"}]
    assert conv["lista_turnos"][0]["duracion_ms"] == 1200
    assert conv["extra"]["facts"] == [{"name": "edad", "value": 40}]


def test_an_imported_case_that_is_not_the_users_is_dropped_but_the_conversation_stays() -> None:
    cuerpo = {"conversaciones": [_conversacion_del_navegador("conv_con_caso", ["hola"], caseId="caso-que-no-existe")]}
    assert client.post("/chats/importar", json=cuerpo).json()["importadas"] == 1
    # Without accounts every case is "the user's": the id is kept as sent.
    assert client.get("/chats/conv_con_caso").json()["case_id"] == "caso-que-no-existe"


def test_search_finds_titles_questions_and_answers_ignoring_accents_and_case() -> None:
    client.post(
        "/chats/importar",
        json={
            "conversaciones": [
                _conversacion_del_navegador("conv_busqueda_1", ["¿Cuánto me devuelve Hacienda?"]),
                _conversacion_del_navegador("conv_busqueda_2", ["La luz de casa"], title="Factura de la LUZ"),
            ]
        },
    )

    def ids(q: str) -> list[str]:
        return [c["id"] for c in client.get("/chats", params={"q": q}).json()["conversaciones"]]

    assert ids("cuanto hacienda") == ["conv_busqueda_1"]
    assert ids("luz") == ["conv_busqueda_2"]
    assert sorted(ids("EDUCACIÓN")) == ["conv_busqueda_1", "conv_busqueda_2"]  # in the answers
    assert ids("100%") == []  # LIKE wildcards are literal
    hit = client.get("/chats", params={"q": "devuelve"}).json()["conversaciones"][0]
    assert "devuelve" in hit["extracto"]
    assert normalizar("  Educación  FÍSICA ") == "educacion fisica"


def test_conversations_page_newest_first_and_can_be_deleted() -> None:
    client.post(
        "/chats/importar",
        json={
            "conversaciones": [
                _conversacion_del_navegador(f"conv_pagina_{i}", [f"pregunta {i}"], updatedAt=1_764_000_000_000 + i)
                for i in range(3)
            ]
        },
    )
    pagina = client.get("/chats", params={"limite": 2}).json()
    assert [c["id"] for c in pagina["conversaciones"]] == ["conv_pagina_2", "conv_pagina_1"]
    resto = client.get("/chats", params={"limite": 2, "antes": pagina["siguiente"]}).json()
    assert [c["id"] for c in resto["conversaciones"]] == ["conv_pagina_0"] and resto["siguiente"] is None

    assert client.delete("/chats/conv_pagina_1").status_code == 204
    assert client.get("/chats/conv_pagina_1").status_code == 404
    assert len(client.get("/chats").json()["conversaciones"]) == 2


def test_the_account_erasure_trigger_takes_everything_with_it(tmp_path: Path) -> None:
    from asistente.plataforma.auth.store import AuthStore

    ruta = str(tmp_path / "t.sqlite3")
    cuentas = AuthStore(ruta)
    usuario = cuentas.create_user("ana@example.com", "una contraseña larga 123")
    almacen = AlmacenTurnos(ruta)
    almacen.crear_turno(
        "tur_de_ana", propietario=usuario.id, conversacion_id="conv_ana", case_id=None, pregunta="x", proceso=PROCESO
    )
    cuentas.delete_user(usuario.id)
    assert almacen.turno("tur_de_ana") is None and almacen.conversacion(usuario.id, "conv_ana") is None
    almacen.close()
