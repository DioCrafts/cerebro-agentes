from dataclasses import dataclass, field

import pytest

from asistente.ambitos.fiscal.herramientas import HERRAMIENTAS
from asistente.nucleo.agent import tools
from asistente.nucleo.agent.agent import ABSTAIN_MESSAGE, AgentMode, TaxAgent
from asistente.nucleo.agent.providers.base import ModelTurn, ProviderError
from asistente.nucleo.modulos.contrato import ModuloBase
from asistente.nucleo.modulos.ganchos import Ganchos, GanchosAgente, ganchos_de
from asistente.nucleo.modulos.registro import modulos_activos
from tests.gemelos import gemelo
from .fakes import FakeSearcher, ScriptedProvider, corpus, text_turn, tool_turn, verdict

QUESTION = "¿Qué plazo tengo para reinvertir tras vender mi vivienda habitual?"
SEARCH = ("buscar_fuentes", {"consulta": "exención reinversión vivienda habitual plazo"})
GOOD_ANSWER = "La ganancia puede quedar exenta si reinviertes [F1]. El plazo es de dos años [F2]."


def _directas_activas() -> set[str]:
    """The read-only tools the operator's active modules offer directly to the loop."""
    return {
        h.spec.name
        for m in modulos_activos()
        for h in m.herramientas
        if h.spec.name in ganchos_de(m).agente.directas and h.efecto == "lectura"
    }


@dataclass
class _CalculadoraDirecta(ModuloBase):
    """A module that offers the tax calculators directly to the loop (the fiscal module no longer does: since
    0a6d6de it is consulted as a specialist, ``directas=()``)."""

    ganchos: Ganchos = field(
        default_factory=lambda: Ganchos(agente=GanchosAgente(directas=tuple(h.spec.name for h in HERRAMIENTAS)))
    )


def _agent(provider: ScriptedProvider, **kwargs) -> TaxAgent:
    return TaxAgent(provider=provider, searcher=FakeSearcher(corpus()), **kwargs)


def test_search_then_answer_verified() -> None:
    provider = ScriptedProvider(
        [tool_turn(SEARCH), text_turn(GOOD_ANSWER)],
        [
            verdict(
                "respuesta",
                ("Exención por reinversión", ["F1"], "respaldada"),
                ("Plazo dos años", ["F2"], "respaldada"),
            )
        ],
    )

    result = _agent(provider).run(QUESTION, chat_history=[{"role": "user", "content": "hola"}])

    assert result.mode is AgentMode.VERIFIED
    assert result.answer == GOOD_ANSWER
    assert [c.fragment_id for c in result.citations] == ["F1", "F2"]
    assert result.citations[1].authority == "DGT" and result.citations[1].binding is True
    assert result.warnings == []
    assert (result.steps, result.revisions) == (2, 0)
    assert [(t.tool, t.is_error) for t in result.tool_trace] == [("buscar_fuentes", False)]
    assert result.usage == {"input_tokens": 20, "output_tokens": 10}
    assert (result.provider, result.model) == ("scripted", "scripted-1")

    # The model saw the fragments with ids; the user message carries the date context.
    assert "[F1]" in provider.tool_results[0].content and "[F3]" in provider.tool_results[0].content
    assert provider.started["user_message"].endswith(QUESTION)
    assert "Fecha de hoy" in provider.started["user_message"]
    # Without a case only the stateless tools are offered: the search and the read-only tools the active modules
    # declare direct (since 0a6d6de the tax calculators are the fiscal specialist's, not this loop's).
    assert {tool.name for tool in provider.started["tools"]} == {"buscar_fuentes", *_directas_activas()}
    assert not {"consultar_expediente", "registrar_hechos", "evaluar_obligaciones"} & {
        tool.name for tool in provider.started["tools"]
    }

    # The verifier got only the CITED fragments, not everything retrieved.
    verifier_input = provider.json_requests[0]["user"]
    assert "[F1]" in verifier_input and "[F2]" in verifier_input and "[F3]" not in verifier_input


def test_unsupported_claim_triggers_one_revision_then_verifies() -> None:
    bad = "El plazo es de cinco años [F2]. Exención por reinversión [F1]."
    provider = ScriptedProvider(
        [tool_turn(SEARCH), text_turn(bad), text_turn(GOOD_ANSWER)],
        [
            verdict("respuesta", ("Plazo cinco años", ["F2"], "no_respaldada"), ("Exención", ["F1"], "respaldada")),
            verdict("respuesta", ("Exención", ["F1"], "respaldada"), ("Plazo dos años", ["F2"], "respaldada")),
        ],
    )

    result = _agent(provider).run(QUESTION)

    assert result.mode is AgentMode.VERIFIED
    assert result.answer == GOOD_ANSWER
    assert result.revisions == 1
    # The rejection was fed back with the offending claim and the verifier's reason.
    assert "El plazo es de cinco años" in provider.user_messages[0] and "no lo dice" in provider.user_messages[0]


def test_still_unsupported_after_revision_is_partially_verified_with_warnings() -> None:
    bad = "El plazo es de cinco años [F2]. Exención por reinversión [F1]."
    report = verdict("respuesta", ("Plazo cinco años", ["F2"], "parcial"), ("Exención", ["F1"], "respaldada"))
    provider = ScriptedProvider([tool_turn(SEARCH), text_turn(bad), text_turn(bad)], [report, report])

    result = _agent(provider).run(QUESTION)

    assert result.mode is AgentMode.PARTIALLY_VERIFIED
    assert result.answer == bad
    assert any("El plazo es de cinco años" in warning for warning in result.warnings)
    assert [claim.verdict.value for claim in result.claims] == ["parcial", "respaldada"]


def test_answer_with_no_supported_claim_is_replaced_by_abstention() -> None:
    invented = "El tipo aplicable es del 19 % [F1]."
    report = verdict("respuesta", ("Tipo del 19 %", ["F1"], "no_respaldada"))
    provider = ScriptedProvider([tool_turn(SEARCH), text_turn(invented)], [report])

    result = _agent(provider, max_revisions=0).run(QUESTION)

    assert result.mode is AgentMode.ABSTAINED
    assert result.answer == ABSTAIN_MESSAGE
    assert result.raw_answer == invented


def test_fabricated_fragment_id_is_flagged_and_never_counts_as_support() -> None:
    answer = "El plazo es de dos años [F2]. Hay una deducción del 15 % [F9]."
    # F9 was never retrieved: code rules on it before any judge could call it supported.
    report = verdict("respuesta", ("Plazo dos años", ["F2"], "respaldada"))
    provider = ScriptedProvider([tool_turn(SEARCH), text_turn(answer)], [report])

    result = _agent(provider, max_revisions=0).run(QUESTION)

    assert result.mode is AgentMode.PARTIALLY_VERIFIED
    assert [c.fragment_id for c in result.citations] == ["F2"]
    assert any("F9" in warning for warning in result.warnings)
    assert result.claims[1].verdict.value == "cita_inexistente"


def test_clarifying_question_and_abstention_pass_through() -> None:
    ask = ScriptedProvider([text_turn("¿En qué comunidad autónoma resides?")], [verdict("pregunta_aclaratoria")])
    assert _agent(ask).run("¿Qué deducciones tengo?").mode is AgentMode.CLARIFICATION

    abstain = ScriptedProvider(
        [tool_turn(SEARCH), text_turn("No encuentro base suficiente en mis fuentes.")], [verdict("abstencion")]
    )
    result = _agent(abstain).run(QUESTION)
    assert result.mode is AgentMode.ABSTAINED
    assert result.answer == "No encuentro base suficiente en mis fuentes."


def test_verifier_failure_marks_answer_unverified_never_verified() -> None:
    provider = ScriptedProvider([tool_turn(SEARCH), text_turn(GOOD_ANSWER)], [ProviderError("verificador caído")])

    result = _agent(provider).run(QUESTION)

    assert result.mode is AgentMode.UNVERIFIED
    assert any("verificador caído" in warning for warning in result.warnings)
    assert result.revisions == 0


def test_answer_without_normative_claims_is_unverified() -> None:
    provider = ScriptedProvider([text_turn("Depende de muchos factores.")], [verdict("respuesta")])
    assert _agent(provider).run(QUESTION).mode is AgentMode.UNVERIFIED


def test_step_budget_forces_a_final_answer_without_tools() -> None:
    provider = ScriptedProvider(
        [tool_turn(SEARCH), tool_turn(SEARCH), text_turn(GOOD_ANSWER)],
        [verdict("respuesta", ("Exención", ["F1"], "respaldada"), ("Plazo", ["F2"], "respaldada"))],
    )

    result = _agent(provider, max_steps=3).run(QUESTION)

    assert result.mode is AgentMode.VERIFIED
    assert provider.allow_tools_log == [True, True, False]
    assert "agotado" in provider.user_messages[0]


def test_model_that_keeps_calling_tools_past_the_budget_abstains() -> None:
    provider = ScriptedProvider([tool_turn(SEARCH), tool_turn(SEARCH)])

    result = _agent(provider, max_steps=2).run(QUESTION)

    assert result.mode is AgentMode.ABSTAINED
    assert result.tool_trace[-1].is_error  # the out-of-budget call was not executed
    assert provider.json_requests == []


def test_refusal_and_empty_output_abstain() -> None:
    refused = ScriptedProvider([ModelTurn(text="", tool_calls=[], stop_reason="refusal")])
    assert _agent(refused).run(QUESTION).mode is AgentMode.ABSTAINED

    truncated = ScriptedProvider([ModelTurn(text="", tool_calls=[], stop_reason="max_tokens")])
    result = _agent(truncated).run(QUESTION)
    assert result.mode is AgentMode.ABSTAINED and "truncó" in result.warnings[0]


def test_case_tools_update_the_case_and_surface_it_to_the_caller() -> None:
    expediente = gemelo("case_1", "u1", ejercicio="2025", ambito_territorial="ES")
    provider = ScriptedProvider(
        [
            tool_turn(
                (
                    "registrar_hechos",
                    {"hechos": [{"nombre": "residencia_fiscal", "valor": "ES", "cita_del_usuario": "Vivo en Madrid"}]},
                )
            ),
            text_turn("¿Qué tipo de ingresos has tenido?"),
        ],
        [verdict("pregunta_aclaratoria")],
    )

    result = _agent(provider).run("Vivo en Madrid", gemelo=expediente)

    assert result.updated_gemelo is not None
    assert [(f.name, f.value) for f in result.updated_gemelo.facts] == [("residencia_fiscal", "ES")]
    assert "updated_gemelo" not in result.model_dump()
    assert "Ejercicio del expediente: 2025" in provider.started["user_message"]
    assert "consultar_expediente" in provider.started["system"]
    assert {"consultar_expediente", "registrar_hechos", "evaluar_obligaciones"} <= {
        tool.name for tool in provider.started["tools"]
    }


def test_untouched_case_is_not_returned_for_persistence() -> None:
    expediente = gemelo("case_1", "u1", ejercicio="2025", ambito_territorial="ES")
    provider = ScriptedProvider([text_turn("¿En qué comunidad resides?")], [verdict("pregunta_aclaratoria")])
    assert _agent(provider).run("hola", gemelo=expediente).updated_gemelo is None


def _two_step_script() -> ScriptedProvider:
    return ScriptedProvider(
        [tool_turn(SEARCH), text_turn(GOOD_ANSWER)],
        [verdict("respuesta", ("Exención", ["F1"], "respaldada"), ("Plazo", ["F2"], "respaldada"))],
    )


def test_text_is_streamed_only_when_someone_listens() -> None:
    silent = _two_step_script()
    _agent(silent).run(QUESTION)
    assert silent.streamed_log == [False, False]

    listening = _two_step_script()
    events: list[dict] = []
    _agent(listening).run(QUESTION, on_event=events.append)
    assert listening.streamed_log == [True, True]
    assert "".join(e["text"] for e in events if e["type"] == "text_delta") == GOOD_ANSWER


def test_broken_progress_callback_does_not_break_the_run() -> None:
    provider = ScriptedProvider([text_turn("¿En qué comunidad resides?")], [verdict("pregunta_aclaratoria")])

    def boom(event: dict) -> None:
        raise RuntimeError("cliente desconectado")

    assert _agent(provider).run("hola", on_event=boom).mode is AgentMode.CLARIFICATION


def test_tool_call_truncated_by_max_tokens_is_never_executed() -> None:
    truncated = ModelTurn(text="", tool_calls=tool_turn(SEARCH).tool_calls, stop_reason="max_tokens")
    searcher = FakeSearcher(corpus())
    result = TaxAgent(provider=ScriptedProvider([truncated]), searcher=searcher).run(QUESTION)

    assert result.mode is AgentMode.ABSTAINED and "truncó" in result.warnings[0]
    assert searcher.calls == [] and result.tool_trace == []


def test_calculated_figures_are_cited_and_verified_like_any_other_source(monkeypatch: pytest.MonkeyPatch) -> None:
    calculadora = _CalculadoraDirecta(
        clave="calculo",
        nombre="Cálculo",
        descripcion="Calculadoras fiscales.",
        instrucciones=".",
        herramientas=HERRAMIENTAS,
    )
    monkeypatch.setattr(tools, "modulos_del_nucleo", lambda: [calculadora])
    compare = (
        "calcular_irpf",
        {
            "ejercicio": 2026,
            "datos": {"rendimiento_trabajo_bruto": 50000, "cotizaciones_seguridad_social": 3175},
            "escenarios": [
                {"nombre": "Actual", "cambios": {}},
                {"nombre": "Con plan", "cambios": {"aportacion_plan_pensiones": 1500}},
            ],
        },
    )
    answer = "Aportar 1.500 € a un plan de pensiones te ahorra 555,00 € [F2]."
    provider = ScriptedProvider(
        [tool_turn(compare), text_turn(answer)],
        [verdict("respuesta", ("Aportar 1.500 € ahorra 555,00 €", ["F2"], "respaldada"))],
    )

    result = _agent(provider).run("¿Me compensa un plan de pensiones?")

    assert result.mode is AgentMode.VERIFIED
    (citation,) = result.citations
    assert (citation.fragment_id, citation.authority, citation.source_type) == ("F2", "CALCULADORA", "calculo")
    assert citation.title == "Cálculo IRPF 2026 — Con plan"
    # The verifier receives the full breakdown, including the comparison base figures.
    assert "Reducción por aportaciones a sistemas de previsión social: -1.500,00 €" in provider.json_requests[0]["user"]
    assert "ahorra 555,00 €" in provider.tool_results[0].content


def test_an_answer_cut_by_max_tokens_is_never_fully_verified() -> None:
    cortada = ModelTurn(text=GOOD_ANSWER, tool_calls=[], stop_reason="max_tokens", usage={"input_tokens": 10})
    provider = ScriptedProvider(
        [tool_turn(SEARCH), cortada],
        [verdict("respuesta", ("Exención", ["F1"], "respaldada"), ("Plazo", ["F2"], "respaldada"))],
    )
    result = _agent(provider).run(QUESTION)
    assert result.mode is AgentMode.PARTIALLY_VERIFIED
    assert any("límite de longitud" in w for w in result.warnings)
