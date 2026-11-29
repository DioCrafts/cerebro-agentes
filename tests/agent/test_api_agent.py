import re

from fastapi.testclient import TestClient

from asistente.nucleo.agent.providers.base import ProviderError
from asistente.plataforma.api.api import app, get_agent
from asistente.plataforma.api.sse import leer_eventos
from tests.cerebro.fakes import cerebro
from .fakes import ScriptedProvider, text_turn, tool_turn, verdict

client = TestClient(app)


def _override(provider: ScriptedProvider) -> None:
    """The brain, its tax specialist scripted (a tax question goes straight to it: paso directo)."""
    app.dependency_overrides[get_agent] = lambda: cerebro(fiscal=provider, modelo_intencion=False)


def _override_cerebro(sintesis: ScriptedProvider) -> None:
    """The brain alone: a question of no domain is answered by its own (scripted) model."""
    app.dependency_overrides[get_agent] = lambda: cerebro(sintesis=sintesis, modelo_intencion=False)


def _override_caido(provider: ScriptedProvider) -> None:
    """Every purpose on the same failing provider, as in production (one provider re-purposed per call)."""
    app.dependency_overrides[get_agent] = lambda: cerebro(
        fiscal=provider, sintesis=provider, intencion=provider, verificador=provider, modelo_intencion=False
    )


def teardown_function() -> None:
    app.dependency_overrides.pop(get_agent, None)


def test_agent_endpoint_returns_verified_answer_with_citations_and_trace() -> None:
    _override(
        ScriptedProvider(
            [
                tool_turn(("buscar_fuentes", {"consulta": "plazo reinversión"})),
                text_turn("El plazo es de dos años [F2]."),
            ],
            [verdict("respuesta", ("Plazo dos años", ["F2"], "respaldada"))],
        )
    )

    response = client.post(
        "/agent", json={"query": "¿Qué plazo tengo para reinvertir en vivienda habitual a efectos del IRPF?"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "verified"
    assert body["answer"] == "El plazo es de dos años [F2]."
    assert body["citations"][0]["fragment_id"] == "F2" and body["citations"][0]["authority"] == "DGT"
    assert body["tool_trace"][0]["tool"] == "buscar_fuentes"
    assert body["claims"][0]["verdict"] == "respaldada"
    assert body["case_id"] is None and body["case_updated"] is False
    assert body["obligations"] == []
    assert "updated_case" not in body


def test_agent_endpoint_persists_case_changes_and_audits() -> None:
    case_id = client.post("/cases", json={"user_id": "u-agent", "periodo_fiscal": "2025"}).json()["gemelo_id"]
    _override(
        ScriptedProvider(
            [
                tool_turn(
                    (
                        "registrar_hechos",
                        {
                            "hechos": [
                                {"nombre": "residencia_fiscal", "valor": "ES", "cita_del_usuario": "Vivo en Madrid"}
                            ]
                        },
                    )
                ),
                text_turn("¿Qué tipo de ingresos has tenido?"),
            ],
            [verdict("pregunta_aclaratoria")],
        )
    )

    response = client.post("/agent", json={"query": "Vivo en Madrid, ¿dónde presento el IRPF?", "case_id": case_id})

    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "clarification" and body["case_updated"] is True and body["case_id"] == case_id

    stored = client.get(f"/cases/{case_id}").json()
    assert [(f["name"], f["value"]) for f in stored["facts"]] == [("residencia_fiscal", "ES")]
    events = client.get(f"/cases/{case_id}/audit").json()["events"]
    agent_events = [e for e in events if e.get("event_type") == "agent_answer"]
    assert len(agent_events) == 1
    assert agent_events[0]["tool_trace"][0]["tool"] == "registrar_hechos"
    assert agent_events[0]["mode"] == "clarification"
    # The turn's id in the usage log, so its model calls can be read back (``consumo turno``).
    assert re.fullmatch(r"[0-9a-f]{32}", agent_events[0]["turn_id"])


def test_agent_endpoint_errors() -> None:
    _override(ScriptedProvider([]))
    assert client.post("/agent", json={"query": "x", "case_id": "case_nope"}).status_code == 404
    assert client.post("/agent", json={"query": ""}).status_code == 422

    class Failing(ScriptedProvider):
        def start(self, **kwargs):
            raise ProviderError("Claude: credenciales no válidas")

    _override_caido(Failing([]))
    failed = client.post("/agent", json={"query": "¿Qué tipo de IVA lleva el pan?"})
    # The provider's own text goes to the log, the user reads a fixed message (docs/seguridad.md, S-11).
    assert failed.status_code == 503 and "credenciales" not in failed.json()["detail"]
    assert "el modelo no ha respondido" in failed.json()["detail"]


def test_agent_endpoint_returns_case_obligations_after_rules_run() -> None:
    case_id = client.post("/cases", json={"user_id": "u-obl", "periodo_fiscal": "2025"}).json()["gemelo_id"]
    facts = [
        {"nombre": "residencia_fiscal", "valor": "ES", "cita_del_usuario": "Trabajo en España"},
        {"nombre": "periodo_fiscal", "valor": "2025", "cita_del_usuario": "Trabajo en España en 2025"},
        {"nombre": "tipo_renta", "valor": "trabajo", "cita_del_usuario": "Trabajo en España"},
        {"nombre": "menciona_ingresos", "valor": True, "cita_del_usuario": "Trabajo en España"},
    ]
    _override(
        ScriptedProvider(
            [
                tool_turn(("registrar_hechos", {"hechos": facts})),
                tool_turn(("evaluar_obligaciones", {})),
                text_turn("¿Cuánto ingresaste aproximadamente?"),
            ],
            [verdict("pregunta_aclaratoria")],
        )
    )

    body = client.post(
        "/agent",
        json={"query": "Trabajo en España en 2025, ¿tengo que hacer la declaración del IRPF?", "case_id": case_id},
    ).json()

    assert [o["obligation_id"] for o in body["obligations"]] == ["obl_irpf_candidate"]
    assert body["obligations"][0]["due_date"] == "2026-06-30"
    stored = client.get(f"/cases/{case_id}").json()
    assert [o["obligation_id"] for o in stored["obligation_candidates"]] == ["obl_irpf_candidate"]


def _stream(payload: dict) -> list[dict]:
    response = client.post("/agent/stream", json=payload)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    return leer_eventos(response.text)


def test_agent_stream_emits_progress_then_one_result() -> None:
    _override(
        ScriptedProvider(
            [
                tool_turn(("buscar_fuentes", {"consulta": "plazo reinversión"})),
                text_turn("El plazo es de dos años [F2]."),
            ],
            [verdict("respuesta", ("Plazo dos años", ["F2"], "respaldada"))],
        )
    )

    events = _stream({"query": "¿Qué plazo tengo para reinvertir en vivienda habitual a efectos del IRPF?"})

    progress = [e["data"] for e in events if e["event"] == "progress"]
    # The brain's plan, then the tax specialist's run (paso directo) between its start and its end.
    assert [p["type"] for p in progress] == [
        "plan",
        "especialista",
        "thinking",
        "tool_call",
        "tool_result",
        "thinking",
        "text_delta",
        "text_delta",
        "verifying",
        "especialista",
    ]
    assert progress[0]["intencion"]["encargos"][0]["especialista"] == "fiscal"
    assert (progress[1]["estado"], progress[-1]["estado"]) == ("start", "done")
    # The draft answer is streamed chunk by chunk before it is verified.
    assert progress[6]["text"] + progress[7]["text"] == "El plazo es de dos años [F2]."
    assert progress[3] == {
        "type": "tool_call",
        "tool": "buscar_fuentes",
        "arguments": {"consulta": "plazo reinversión"},
    }
    assert progress[4]["summary"].startswith("3 fragmentos")
    assert progress[8] == {"type": "verifying", "citations": 1}

    assert [e["event"] for e in events if e["event"] != "progress"] == ["result"]
    result = events[-1]["data"]
    assert result["mode"] == "verified" and result["citations"][0]["fragment_id"] == "F2"
    assert result["facts"] == [] and "tax_period" not in result


def test_agent_stream_audits_the_turn_with_its_usage_turn_id() -> None:
    case_id = client.post("/cases", json={"user_id": "u-stream", "periodo_fiscal": "2025"}).json()["gemelo_id"]
    # Two turns, each the tax specialist's report, the brain's answer and the verifier's verdict.
    pregunta = text_turn("¿En qué comunidad vives?")
    app.dependency_overrides[get_agent] = lambda: cerebro(
        fiscal=ScriptedProvider([pregunta, pregunta]),
        sintesis=ScriptedProvider([pregunta, pregunta]),
        verificador=ScriptedProvider([], [verdict("pregunta_aclaratoria"), verdict("pregunta_aclaratoria")]),
        modelo_intencion=False,
    )
    for _ in range(2):
        events = _stream({"query": "¿Dónde presento el IRPF?", "case_id": case_id})
        assert events[-1]["event"] == "result"
    auditados = [e for e in client.get(f"/cases/{case_id}/audit").json()["events"] if e["event_type"] == "agent_answer"]
    turnos = [e["turn_id"] for e in auditados]
    assert len(turnos) == 2 and turnos[0] != turnos[1]
    # A streamed turn is a durable turn (fase 3): its usage-log id is the turn's own id.
    assert all(re.fullmatch(r"tur_[0-9a-f]{32}", t) for t in turnos)


def test_agent_stream_reports_provider_failure_as_terminal_error_line() -> None:
    class Failing(ScriptedProvider):
        def start(self, **kwargs):
            raise ProviderError("Claude: límite de peticiones alcanzado")

    _override_caido(Failing([]))
    events = _stream({"query": "¿Qué tipo de IVA lleva el pan?"})
    assert events[-1]["event"] == "error"
    assert events[-1]["data"]["status"] == 503 and "límite" not in events[-1]["data"]["detail"]
    assert "el modelo no ha respondido" in events[-1]["data"]["detail"]
    # A missing case is still a plain HTTP error, before any streaming starts.
    assert client.post("/agent/stream", json={"query": "x", "case_id": "case_nope"}).status_code == 404


def test_agent_response_exposes_case_facts_and_user_can_delete_one() -> None:
    case_id = client.post("/cases", json={"user_id": "u-facts", "periodo_fiscal": "2025"}).json()["gemelo_id"]
    # The facts the IRPF rule needs, as the user typed them (since 0a6d6de no tool of the brain records the tax
    # facts said in the chat).
    for nombre, valor in (("residencia_fiscal", "ES"), ("tipo_renta", "trabajo"), ("menciona_ingresos", True)):
        assert client.put(f"/cases/{case_id}/facts/{nombre}", json={"value": valor}).status_code == 200
    _override_cerebro(ScriptedProvider([text_turn("¡Hola! ¿En qué te ayudo?")]))
    body = client.post("/agent", json={"query": "hola", "case_id": case_id}).json()
    assert {f["name"] for f in body["facts"]} == {
        "residencia_fiscal",
        "periodo_fiscal",
        "tipo_renta",
        "menciona_ingresos",
    }
    assert len(body["obligations"]) == 1

    removed = client.delete(f"/cases/{case_id}/facts/tipo_renta")
    assert removed.status_code == 200
    assert "tipo_renta" not in {f["name"] for f in removed.json()["facts"]}
    # The IRPF rule needs tipo_renta: without it the obligation no longer stands.
    assert removed.json()["obligation_candidates"] == []
    events = client.get(f"/cases/{case_id}/audit").json()["events"]
    assert any(e.get("event_type") == "fact_removed_by_user" and e["fact_name"] == "tipo_renta" for e in events)

    assert client.delete(f"/cases/{case_id}/facts/tipo_renta").status_code == 404
    assert client.delete("/cases/case_nope/facts/tipo_renta").status_code == 404


def test_user_can_edit_and_add_case_facts() -> None:
    case_id = client.post("/cases", json={"user_id": "u-edit", "periodo_fiscal": "2025"}).json()["gemelo_id"]

    def put(name: str, value):
        return client.put(f"/cases/{case_id}/facts/{name}", json={"value": value})

    assert put("residencia_fiscal", "ES").status_code == 200
    assert put("tipo_renta", "trabajo").status_code == 200
    assert put("menciona_ingresos", True).status_code == 200
    # Typed as the user would: Spanish thousands separator and currency sign.
    amount = put("importe_renta_aproximado", "45.000 €").json()
    assert {f["name"]: f["value"] for f in amount["facts"]}["importe_renta_aproximado"] == 45000.0

    # Setting the fiscal year moves the case's period and makes the IRPF rule fire.
    edited = put("periodo_fiscal", "2024").json()
    assert edited["metadatos_dominio"]["fiscal"]["ejercicio"] == "2024"
    assert [o["obligation_id"] for o in edited["obligation_candidates"]] == ["obl_irpf_candidate"]
    assert edited["obligation_candidates"][0]["due_date"] == "2025-06-30"

    # Editing replaces, never duplicates.
    replaced = put("tipo_renta", "capital_mobiliario").json()
    assert [f["value"] for f in replaced["facts"] if f["name"] == "tipo_renta"] == ["capital_mobiliario"]
    assert next(f for f in replaced["facts"] if f["name"] == "tipo_renta")["source"] == "user_edit"

    assert put("importe_renta_aproximado", "mucho").status_code == 422
    assert put("periodo_fiscal", "el año pasado").status_code == 422
    assert put("periodo_fiscal", "1800").status_code == 422
    assert put("color_favorito", "azul").status_code == 404
    assert client.put("/cases/case_nope/facts/tipo_renta", json={"value": "trabajo"}).status_code == 404

    events = client.get(f"/cases/{case_id}/audit").json()["events"]
    assert sum(1 for e in events if e.get("event_type") == "fact_edited_by_user") == 6
