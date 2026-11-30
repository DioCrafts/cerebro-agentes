"""/agent and /agent/stream with the household brain behind them (and the legacy advisor still served)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from asistente.plataforma.api.api import app, get_agent
from asistente.plataforma.api.sse import leer_eventos
from tests.agent.fakes import text_turn, tool_turn, verdict
from tests.cerebro.fakes import Grabador, MemoriaFalsa, cerebro

client = TestClient(app)
CONVERSACION = "conv-0a1b2c3d4e5f"


def teardown_function() -> None:
    app.dependency_overrides.pop(get_agent, None)


def _caso() -> str:
    return client.post("/cases", json={"user_id": "u-cerebro-api", "periodo_fiscal": "2025"}).json()["gemelo_id"]


PREGUNTA = "Gano 30.000 € al año, ¿cuánto pago de IRPF?"
# The model of each purpose the turn used: the synthesis, the tax specialist and the verifier.
MODELOS = {"cerebro": "scripted-1", "especialista:fiscal": "scripted-1", "verificador": "scripted-1"}
RESPUESTA = "Según el cálculo del especialista en impuestos [F1], esa es tu cuota."


def _fiscal_y_sintesis(**kw: object) -> object:
    """The brain with the tax module's specialist scripted (one calculation, its report) and the synthesis on it.

    Since 0a6d6de a tax question no longer goes to the advisor's loop (paso directo): the tax module is a peer
    domain whose report the brain writes up and verifies."""
    fiscal = Grabador(
        [
            tool_turn(("calcular_irpf", {"datos": {"rendimiento_trabajo_bruto": 30000}})),
            text_turn("La cuota sale del cálculo [F1]."),
        ]
    )
    sintesis = Grabador([text_turn(RESPUESTA)])
    verificador = Grabador([], [verdict("respuesta", ("La cuota sale del cálculo", ["F1"], "respaldada"))])
    return cerebro(fiscal=fiscal, sintesis=sintesis, verificador=verificador, **kw)


def _stream(payload: dict) -> list[dict]:
    respuesta = client.post("/agent/stream", json=payload)
    assert respuesta.status_code == 200
    return leer_eventos(respuesta.text)


def test_the_stream_carries_the_plan_the_answer_and_the_brains_report() -> None:
    memoria = MemoriaFalsa(["Vive en Madrid"])
    brain = _fiscal_y_sintesis(memoria=memoria)
    app.dependency_overrides[get_agent] = lambda: brain
    case_id = _caso()

    eventos = _stream({"query": PREGUNTA, "case_id": case_id, "conversacion_id": CONVERSACION})

    progreso = [e["data"] for e in eventos if e["event"] == "progress"]
    assert progreso[0]["type"] == "plan" and progreso[0]["intencion"]["encargos"][0]["especialista"] == "fiscal"
    assert {"especialista", "tool_call", "text_delta", "verifying"} <= {p["type"] for p in progreso}
    # First the durable turn's id (fase 3: «turno», to resume the stream), then the answer.
    assert [e["event"] for e in eventos if e["event"] != "progress"] == ["turno", "result"]
    resultado = eventos[-1]["data"]
    assert resultado["mode"] == "verified" and resultado["answer"] == RESPUESTA
    assert resultado["cerebro"]["ruta"] == "sintesis" and resultado["cerebro"]["conversacion_id"] == CONVERSACION
    assert resultado["cerebro"]["informes"][0]["especialista"] == "fiscal"
    # The memory was asked with the conversation and handed the finished turn.
    assert memoria.consultas[0]["conversacion_id"] == CONVERSACION and memoria.consultas[0]["case_id"] == case_id
    # Read for the same owner the turn is stored under.
    assert memoria.consultas[0]["user_id"] == "u-cerebro-api"
    (turno,) = memoria.turnos
    assert turno.conversacion_id == CONVERSACION and turno.case_id == case_id and turno.user_id == "u-cerebro-api"
    assert turno.especialistas == ["fiscal"] and turno.modo == "verified"
    assert turno.respuesta == RESPUESTA
    # The audit trail says what the brain did.
    auditoria = client.get(f"/cases/{case_id}/audit").json()["events"]
    (respuesta,) = [e for e in auditoria if e.get("event_type") == "agent_answer"]
    assert respuesta["cerebro"]["ruta"] == "sintesis" and respuesta["cerebro"]["especialistas"] == ["fiscal"]


def test_the_plain_endpoint_hands_the_turn_to_the_memory_after_answering() -> None:
    memoria = MemoriaFalsa()
    sintesis = Grabador([text_turn("¡Hola! ¿En qué te ayudo?")])
    brain = cerebro(sintesis=sintesis, memoria=memoria)
    app.dependency_overrides[get_agent] = lambda: brain

    respuesta = client.post("/agent", json={"query": "Hola", "conversacion_id": CONVERSACION})

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["cerebro"]["ruta"] == "directa" and cuerpo["cerebro"]["intencion"]["tipo"] == "charla"
    assert [t.pregunta for t in memoria.turnos] == ["Hola"] and memoria.turnos[0].especialistas == []


def test_without_a_conversation_id_nothing_is_remembered() -> None:
    memoria = MemoriaFalsa()
    brain = cerebro(sintesis=Grabador([text_turn("¡Hola!")]), memoria=memoria)
    app.dependency_overrides[get_agent] = lambda: brain
    assert client.post("/agent", json={"query": "Hola"}).status_code == 200
    assert memoria.turnos == [] and memoria.consultas[0]["conversacion_id"] is None


def test_a_malformed_conversation_id_is_refused() -> None:
    app.dependency_overrides[get_agent] = lambda: cerebro()
    assert client.post("/agent", json={"query": "Hola", "conversacion_id": "x"}).status_code == 422
    assert client.post("/agent", json={"query": "Hola", "conversacion_id": "con espacios 123"}).status_code == 422


def test_a_thumbs_down_after_a_brain_turn_carries_its_plan() -> None:
    from asistente.nucleo.evaluacion.captura import CONSENTIMIENTO_VERSION

    app.dependency_overrides[get_agent] = lambda: _fiscal_y_sintesis()
    case_id = _caso()
    pregunta = PREGUNTA
    assert client.post("/agent", json={"query": pregunta, "case_id": case_id}).status_code == 200

    # The turn's audit event: the answer, the variant, the models of each purpose and the full report.
    (turno,) = [e for e in client.get(f"/cases/{case_id}/audit").json()["events"] if e["event_type"] == "agent_answer"]
    assert turno["input"] == pregunta and turno["answer"] == RESPUESTA
    assert turno["variante"] == "base" and turno["modelos"] == MODELOS
    assert turno["informe_cerebro"]["ruta"] == "sintesis"
    assert turno["informe_cerebro"]["intencion"]["encargos"][0]["especialista"] == "fiscal"

    voto = {
        "case_id": case_id,
        "pregunta": pregunta,
        "respuesta": RESPUESTA,
        "valoracion": "negativa",
        "tipo": "afirmacion_inventada",
        "guardar_para_evaluacion": True,
        "version_consentimiento": CONSENTIMIENTO_VERSION,
    }
    respuesta = client.post("/evaluacion/feedback", json=voto)
    assert respuesta.status_code == 201, respuesta.text
    (detalle,) = client.get(f"/evaluacion/feedback?case_id={case_id}").json()["feedback"]
    contenido = detalle["contenido"]
    assert contenido["cerebro"]["intencion"]["tipo"] == "ambito" and contenido["cerebro"]["ruta"] == "sintesis"
    assert contenido["modos_especialistas"] == {"fiscal": None}  # a module specialist runs no verifier of its own
    assert contenido["modelos"] == MODELOS


def test_the_audit_event_keeps_the_brains_report_bounded() -> None:
    from asistente.nucleo.agent.agent import AgentMode, AgentResult
    from asistente.nucleo.cerebro.contrato import Cifra, InformeCerebro, Intencion, ResumenInforme
    from asistente.plataforma.api.api import _informe_cerebro_acotado

    cifras = [Cifra(id=f"C{i}", especialista="luz", concepto="x", valor=i) for i in range(1, 61)]
    informe = InformeCerebro(
        intencion=Intencion(tipo="charla", confianza=1.0, origen="reglas"),
        ruta="sintesis",
        informes=[
            ResumenInforme(encargo_id=f"e{i}", especialista="luz", nombre="Luz", estado="ok", cifras=cifras)
            for i in range(1, 21)
        ],
    )
    resultado = AgentResult(answer="x", mode=AgentMode.UNVERIFIED, provider="p", model="m", cerebro=informe)
    acotado = _informe_cerebro_acotado(resultado)
    assert acotado is not None and len(acotado["informes"]) == 12 and len(acotado["informes"][0]["cifras"]) == 30
    InformeCerebro.model_validate(acotado)  # still a valid report for the evaluation
