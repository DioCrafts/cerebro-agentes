"""«Encargos»: the research runs as a stored job that outlives its client and keeps its report; every job of every
source maps onto one normalised state."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
import threading
import time
from typing import Any, get_args

from fastapi.testclient import TestClient
import pytest

from asistente.plataforma.api.api import app
from asistente.plataforma.api.routers import encargos as encargos_router
from asistente.plataforma.api.routers import investigacion as investigacion_router
from asistente.plataforma.ops.consumo import TurnoCanceladoError
from asistente.plataforma.turnos import _almacenes, encargos
from asistente.plataforma.turnos.modelo import EstadoInvestigacion

client = TestClient(app)


def _informe(pregunta: str) -> dict[str, Any]:
    return {
        "pregunta": pregunta,
        "profundidad": "normal",
        "fuentes_pedidas": ["corpus"],
        "respuesta": "La deducción existe [S1].",
        "afirmaciones": [],
        "fuentes": [],
        "confianza": "media",
        "web": {"pedida": False, "usada": False},
        "coste": {"llamadas_modelo": 1, "usd": "0.01"},
        "generado_el": datetime.now(UTC).isoformat(),
    }


class _Investigador:
    def __init__(self) -> None:
        self.seguir = threading.Event()
        self.fin = threading.Event()
        self.contexto: Any = None

    def __call__(self, peticion: dict[str, Any], consumo: Any, *, proveedor: Any = None) -> dict[str, Any]:
        self.contexto = consumo
        try:
            while not self.seguir.wait(0.02):
                consumo.comprobar_cancelacion()  # what every metered model call does first
            return _informe(peticion["pregunta"])
        finally:
            self.fin.set()


@pytest.fixture
def investigador(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Investigador]:
    falso = _Investigador()
    avisos: list[dict[str, Any]] = []
    monkeypatch.setattr(encargos.investigaciones(), "avisador", lambda **kw: avisos.append(kw))
    falso.avisos = avisos  # type: ignore[attr-defined]
    app.dependency_overrides[encargos_router.ejecutor_investigacion] = lambda: falso
    app.dependency_overrides[investigacion_router.get_proveedor] = lambda: None
    yield falso
    falso.seguir.set()
    app.dependency_overrides.pop(encargos_router.ejecutor_investigacion, None)
    app.dependency_overrides.pop(investigacion_router.get_proveedor, None)
    for almacen in _almacenes.values():
        almacen.close()
    _almacenes.clear()


def _esperar(encargo_id: str, estado: str) -> dict[str, Any]:
    limite = time.monotonic() + 5
    while True:
        vista = client.get(f"/encargos/investigacion/{encargo_id}").json()
        if vista["encargo"]["estado_detalle"] == estado:
            return vista
        assert time.monotonic() < limite, vista
        time.sleep(0.02)


def test_the_research_goes_on_after_the_client_leaves_and_its_report_is_kept(investigador: _Investigador) -> None:
    respuesta = client.post("/encargos/investigacion", json={"pregunta": "¿Se deduce la guardería?"})
    # The request answered at once: the client can close the tab now.
    assert respuesta.status_code == 202
    encargo_id = respuesta.json()["encargo"]["id"]
    assert respuesta.json()["encargo"]["estado"] == "en_marcha"
    assert not investigador.fin.is_set()

    investigador.seguir.set()
    vista = _esperar(encargo_id, "terminado")
    assert vista["encargo"]["estado"] == "terminado" and vista["encargo"]["desenlace"] == "completado"
    assert vista["informe"]["respuesta"] == "La deducción existe [S1]."
    assert vista["peticion"]["pregunta"] == "¿Se deduce la guardería?"
    assert investigador.contexto.turno_id == encargo_id  # its model calls are tagged with the job in llm_usage

    # Still there on a later visit, in the common list, with links to its detail.
    fila = next(e for e in client.get("/encargos").json()["encargos"] if e["id"] == encargo_id)
    assert fila["tipo"] == "investigacion" and fila["enlace"] == f"/encargos/investigacion/{encargo_id}"
    assert fila["api"] == f"/encargos/investigacion/{encargo_id}"
    # Nobody was looking when it ended: one push notice, linking to it.
    assert investigador.avisos == [  # type: ignore[attr-defined]
        {"propietario": "operador", "enlace": f"/encargos/investigacion/{encargo_id}", "db_path": _db()}
    ]


def _db() -> str:
    from asistente.plataforma import settings

    return str(settings.DECISION_STATE_DB_PATH)


def test_detener_cancels_the_research_at_its_next_model_call(investigador: _Investigador) -> None:
    encargo_id = client.post("/encargos/investigacion", json={"pregunta": "¿Qué es el IBI?"}).json()["encargo"]["id"]
    _esperar(encargo_id, "en_curso")
    vista = client.post(f"/encargos/investigacion/{encargo_id}/detener", json={}).json()
    assert vista["encargo"]["id"] == encargo_id
    vista = _esperar(encargo_id, "cancelado")
    assert vista["encargo"]["estado"] == "terminado" and vista["encargo"]["desenlace"] == "cancelado"
    assert vista["informe"] is None
    assert investigador.avisos == []  # type: ignore[attr-defined]  # a stop is not news


def test_the_detail_stream_ends_with_the_report_and_counts_as_looking(investigador: _Investigador) -> None:
    from asistente.plataforma.api import sse

    encargo_id = client.post("/encargos/investigacion", json={"pregunta": "¿Qué es el IBI?"}).json()["encargo"]["id"]
    threading.Timer(0.3, investigador.seguir.set).start()
    eventos = sse.leer_eventos(client.get(f"/encargos/investigacion/{encargo_id}/eventos").text)
    assert eventos[-1] == {"event": "fin", "id": eventos[-2]["id"], "data": {"motivo": "terminada"}}
    assert eventos[-2]["data"]["informe"]["respuesta"].startswith("La deducción")
    time.sleep(0.1)
    assert investigador.avisos == []  # type: ignore[attr-defined]


def test_a_refused_research_is_a_failed_job_with_the_reason(monkeypatch: pytest.MonkeyPatch, investigador) -> None:
    from asistente.capacidades.contrato import PeticionDenegadaError

    def rechaza(peticion: dict[str, Any], consumo: Any, *, proveedor: Any = None) -> dict[str, Any]:
        raise PeticionDenegadaError("Activa la búsqueda web en Ajustes.", motivo="consentimiento")

    app.dependency_overrides[encargos_router.ejecutor_investigacion] = lambda: rechaza
    encargo_id = client.post("/encargos/investigacion", json={"pregunta": "¿Qué dice la web?"}).json()["encargo"]["id"]
    vista = _esperar(encargo_id, "fallido")
    assert vista["encargo"]["estado"] == "fallido" and vista["error"] == "Activa la búsqueda web en Ajustes."
    assert vista["encargo"]["progreso"]["texto"] == "Activa la búsqueda web en Ajustes."


def test_a_research_left_by_a_dead_process_reads_as_interrupted_and_can_be_deleted(investigador) -> None:
    from asistente.plataforma import settings
    from asistente.plataforma.turnos import almacen_para

    almacen = almacen_para(settings.DECISION_STATE_DB_PATH)
    almacen.crear_encargo(
        "enc_huerfano",
        propietario="operador",
        tipo="investigacion",
        case_id=None,
        titulo="x",
        peticion={"pregunta": "x"},
        proceso="otra:1:abc",
    )
    vista = client.get("/encargos/investigacion/enc_huerfano").json()
    assert vista["encargo"]["estado_detalle"] == "interrumpido" and vista["encargo"]["estado"] == "fallido"
    assert client.delete("/encargos/investigacion/enc_huerfano").status_code == 204
    assert client.get("/encargos/investigacion/enc_huerfano").status_code == 404


def test_somebody_elses_research_is_a_404(investigador) -> None:
    from asistente.plataforma import settings
    from asistente.plataforma.turnos import almacen_para

    almacen_para(settings.DECISION_STATE_DB_PATH).crear_encargo(
        "enc_ajeno", propietario="otra", tipo="investigacion", case_id=None, titulo="x", peticion={}, proceso="p"
    )
    assert client.get("/encargos/investigacion/enc_ajeno").status_code == 404
    assert client.post("/encargos/investigacion/enc_ajeno/detener", json={}).status_code == 404
    assert client.delete("/encargos/investigacion/enc_ajeno").status_code == 404
    assert all(e["id"] != "enc_ajeno" for e in client.get("/encargos").json()["encargos"])


def test_every_state_of_every_source_has_a_normalised_state() -> None:
    from asistente.capacidades.navegador.tareas import EstadoTarea as EstadoNavegador
    from asistente.nucleo.consejo.contrato import EstadoSesion
    from asistente.nucleo.tareas.modelo import EstadoTarea

    for tabla, estados in (
        (encargos._INVESTIGACION, get_args(EstadoInvestigacion)),
        (encargos._CONSEJO, get_args(EstadoSesion)),
        (encargos._TAREA, get_args(EstadoTarea)),
        (encargos._NAVEGADOR, get_args(EstadoNavegador)),
    ):
        assert set(tabla) == set(estados)
        assert {estado for estado, _ in tabla.values()} <= {"en_marcha", "espera_visto_bueno", "terminado", "fallido"}


def test_a_failing_source_does_not_empty_the_list(monkeypatch: pytest.MonkeyPatch, investigador) -> None:
    from asistente.nucleo.tareas import almacen as tareas_almacen

    def roto(self: Any, case_id: str) -> Any:
        raise RuntimeError("disco lleno")

    monkeypatch.setattr(tareas_almacen.TareaStore, "list", roto)
    from asistente.nucleo.gemelo.almacen import AlmacenGemelo
    from asistente.nucleo.gemelo.modelo import GemeloDigital
    from asistente.plataforma import settings

    AlmacenGemelo(str(settings.DECISION_STATE_DB_PATH)).guardar(GemeloDigital(gemelo_id="caso-1", user_id="u"))
    investigador.seguir.set()
    client.post("/encargos/investigacion", json={"pregunta": "¿Qué es el IBI?"})
    lista = client.get("/encargos").json()
    assert lista["no_disponibles"] == ["tarea"] and [e["tipo"] for e in lista["encargos"]] == ["investigacion"]


def test_the_cancellation_error_is_not_swallowed() -> None:
    assert not issubclass(TurnoCanceladoError, Exception)
