"""The brain's turn routed by its difficulty, and the escalation after the verifier rejects the synthesis.

Everything runs on the real Anthropic provider over a fake HTTP transport, metered as in production, so each request
body shows the model and the effort it was sent with, and the usage log shows its purpose and tier. The synthesis
writes a «thinking» block before each draft: a revision in the same conversation replays it, a new conversation
does not, which is how the tests tell one from the other. No network, no key, nothing billed.
"""

from __future__ import annotations

from contextlib import nullcontext
from datetime import date
import json
import os
from pathlib import Path
from typing import Any

import pytest

from asistente.nucleo.agent import enrutado
from asistente.nucleo.agent.agent import AgentMode, AgentResult, TaxAgent
from asistente.nucleo.agent.providers.anthropic_provider import AnthropicProvider
from asistente.nucleo.agent.verifier import JUDGE_SYSTEM_PROMPT
from asistente.nucleo.cerebro.cerebro import Cerebro
from asistente.nucleo.cerebro.contrato import EVENTO_PLAN, ContextoEncargo, EscaladaTurno, InformeEspecialista
from asistente.nucleo.evaluacion.modelos import Ejecucion
from asistente.nucleo.evaluacion.modelos_trayectoria import AsModelos
from asistente.nucleo.evaluacion.trayectoria import capturar, evaluar_asercion, llamadas_de_consumo
from asistente.plataforma import settings
from asistente.plataforma.ops import consumo
from asistente.plataforma.ops.consumo import ConsumoStore, MeteredProvider, cargar_precios, contexto_consumo
from tests.agent.fakes import FakeSearcher, corpus, verdict
from tests.agent.fakes_http import FakeAnthropicAPI, mensaje
from tests.cerebro.fakes import LUZ, EspecialistaFalso, eventos, modulos

PREGUNTA = "¿Qué tarifa de luz me conviene?"
SCHEMA = {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"], "additionalProperties": False}
# The judge cannot match this claim literally against the specialist's calculation, and is scripted to reject it.
SIN_APOYO = "Te conviene la tarifa con discriminación horaria [F1]."
# Literally in the specialist's calculation: the verifier accepts it.
CON_APOYO = "Según Luz, con el PVPC pagarías 41,20 € al mes [F1]."
CLAVE = "turno-enrutado"
AJUSTES = (
    "LLM_ROUTING_PROFILE",
    "LLM_MODEL_SMALL",
    "LLM_MODEL_MEDIUM",
    "LLM_MODEL_LARGE",
    "LLM_EFFORT_SMALL",
    "LLM_EFFORT_MEDIUM",
    "LLM_EFFORT_LARGE",
    "LLM_ROUTES",
    "LLM_DIFICULTAD_FIJA",
    *enrutado.AJUSTES_PREVIOS.values(),
)


@pytest.fixture(autouse=True)
def sin_enrutado(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every routing setting at its default, whatever the environment of the test run says."""
    for nombre in AJUSTES:
        monkeypatch.setattr(settings, nombre, "")
    monkeypatch.setattr(settings, "LLM_ESCALATION", True)
    monkeypatch.setattr(settings, "LLM_DIFICULTAD_TOPE", "maxima")
    monkeypatch.setattr(settings, "ANTHROPIC_MODEL", "claude-opus-5-5")
    for variable in list(os.environ):
        if variable.startswith("LLM_ROUTE_"):
            monkeypatch.delenv(variable)


@pytest.fixture
def recomendado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "LLM_ROUTING_PROFILE", "recomendado")


@pytest.fixture
def store(tmp_path: Path) -> ConsumoStore:
    return ConsumoStore(str(tmp_path / "state.sqlite3"), precios=cargar_precios(consumo.PRECIOS_PATH))


def _sistema(params: dict[str, Any]) -> str:
    sistema = params.get("system") or ""
    return sistema if isinstance(sistema, str) else "".join(b.get("text", "") for b in sistema)


def _texto_de(params: dict[str, Any]) -> str:
    """Every text the request carries (to read the claims the judge is asked about)."""
    return json.dumps(params.get("messages"), ensure_ascii=False)


class Servidor:
    """The fake Messages API: the specialist's call, the verifier's judge and the synthesis drafts, in order."""

    def __init__(self, borradores: list[str]) -> None:
        self.borradores = list(borradores)
        self.api = FakeAnthropicAPI(self._responder)

    def _responder(self, params: dict[str, Any]) -> str | dict[str, Any]:
        sistema = _sistema(params)
        if sistema == "ESPECIALISTA":
            return '{"a": 1}'
        if JUDGE_SYSTEM_PROMPT[:60] in sistema:
            veredicto = "no_respaldada" if "discriminación horaria" in _texto_de(params) else "respaldada"
            return json.dumps(verdict("respuesta", ("afirmación", ["F1"], veredicto)))
        respuesta = mensaje(self.borradores.pop(0), model=params["model"])
        # Each draft comes after a signed thinking block, as Claude writes it: only its own conversation replays it.
        firma = f"firma-{params['model']}-{params['output_config']['effort']}"
        respuesta["content"].insert(0, {"type": "thinking", "thinking": "Repaso el informe.", "signature": firma})
        return respuesta

    def de(self, tipo: str) -> list[dict[str, Any]]:
        """The request bodies of one kind: «especialista», «juez» or «sintesis»."""

        def tipo_de(cuerpo: dict[str, Any]) -> str:
            sistema = _sistema(cuerpo)
            return (
                "especialista"
                if sistema == "ESPECIALISTA"
                else "juez"
                if JUDGE_SYSTEM_PROMPT[:60] in sistema
                else "sintesis"
            )

        return [c for c in self.api.cuerpos() if tipo_de(c) == tipo]


class LuzQueConsulta(EspecialistaFalso):
    """The light specialist: one model call through the turn's provider for its purpose, then its calculation."""

    def atender(self, contexto: ContextoEncargo) -> InformeEspecialista:
        proveedor = contexto.turno.proveedor_para("especialista:luz")
        proveedor.complete_json(system="ESPECIALISTA", user="u", schema=SCHEMA, schema_name="x")
        return super().atender(contexto)


def _cerebro(servidor: Servidor, store: ConsumoStore) -> Cerebro:
    base = MeteredProvider(
        AnthropicProvider(model="claude-opus-5-5", client=servidor.api.client()), store, purpose="agente"
    )
    luz = LuzQueConsulta(
        "luz",
        "Luz",
        calculo="Con el PVPC pagarías 41,20 € al mes.",
        cifras=[("pago mensual con el PVPC", "41.20", "EUR/mes")],
    )
    return Cerebro(
        asesor=TaxAgent(provider=base, searcher=FakeSearcher(corpus())),
        proveedor=base,
        fabrica=lambda modulos: {"luz": luz},
        modelo_intencion=False,
        hoy=lambda: date(2026, 11, 18),
    )


def _turno(servidor: Servidor, store: ConsumoStore, **kwargs: Any) -> tuple[AgentResult, list[dict[str, Any]]]:
    recibidos, on_event = eventos()
    with contexto_consumo(case_id=CLAVE):
        resultado = _cerebro(servidor, store).run(PREGUNTA, modulos=modulos(LUZ), on_event=on_event, **kwargs)
    return resultado, recibidos


def _modelo_y_esfuerzo(cuerpos: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(c["model"], c["output_config"]["effort"]) for c in cuerpos]


def _replay(cuerpo: dict[str, Any]) -> list[str]:
    """The block types of every assistant turn the request replays (a history turn travels as plain text)."""
    tipos: list[str] = []
    for m in cuerpo["messages"]:
        if m["role"] == "assistant":
            tipos += ["text"] if isinstance(m["content"], str) else [bloque["type"] for bloque in m["content"]]
    return tipos


# --------------------------------------------------------------------------------------------------------------
# Without a routing profile nothing changes
# --------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("nivel", ["baja", "alta", "maxima"])
def test_without_a_profile_the_turns_level_changes_no_request(
    store: ConsumoStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, nivel: str
) -> None:
    monkeypatch.setattr(settings, "LLM_DIFICULTAD_FIJA", nivel)
    con_nivel = Servidor([SIN_APOYO, CON_APOYO])
    resultado, recibidos = _turno(con_nivel, store)
    # The same turn as it ran before the brain entered its level: en_turno does nothing.
    antes = Servidor([SIN_APOYO, CON_APOYO])
    with monkeypatch.context() as m:
        m.setattr(enrutado, "en_turno", lambda dificultad: nullcontext(dificultad))
        _turno(antes, ConsumoStore(str(tmp_path / "antes.sqlite3"), precios=store.precios))
    assert con_nivel.api.peticiones == antes.api.peticiones
    # The rejection was revised in the same conversation, on the provider's own model and effort.
    sintesis = con_nivel.de("sintesis")
    assert _modelo_y_esfuerzo(sintesis) == [("claude-opus-5-5", "high")] * 2
    assert _replay(sintesis[1]) == ["thinking", "text"]
    informe = resultado.cerebro
    assert informe is not None and informe.escaladas == [] and informe.revisiones_sintesis == 1
    # The difficulty is still computed and kept in the turn's trace.
    assert informe.dificultad is not None and informe.dificultad["nivel"] == nivel
    plan = next(e for e in recibidos if e["type"] == EVENTO_PLAN)
    assert plan["dificultad"] == informe.dificultad


# --------------------------------------------------------------------------------------------------------------
# With the recommended profile
# --------------------------------------------------------------------------------------------------------------


def test_an_easy_question_runs_every_purpose_at_the_lowest_level(recomendado, store: ConsumoStore) -> None:
    servidor = Servidor([CON_APOYO, CON_APOYO])
    resultado, _ = _turno(servidor, store)
    informe = resultado.cerebro
    assert informe is not None and informe.nivel_inicial() == "baja" and informe.dificultad is not None
    assert informe.dificultad["motivo"].startswith("baja")
    # The specialist on the medium model at «medium», the synthesis on the large one at «medium» (below the
    # provider's own «high»): neither would get that effort outside the turn.
    assert _modelo_y_esfuerzo(servidor.de("especialista")) == [("claude-sonnet-5-5", "medium")]
    assert _modelo_y_esfuerzo(servidor.de("sintesis")) == [("claude-opus-5-5", "medium")]
    assert resultado.mode is AgentMode.VERIFIED and informe.escaladas == []
    assert resultado.model == "claude-opus-5-5"


def test_a_rejected_synthesis_escalates_once_in_a_new_conversation(recomendado, store: ConsumoStore) -> None:
    servidor = Servidor([SIN_APOYO, CON_APOYO])
    resultado, _ = _turno(servidor, store)
    sintesis = servidor.de("sintesis")
    # «baja» and «media» run the synthesis on the same model and effort: the retry goes straight to «alta».
    assert _modelo_y_esfuerzo(sintesis) == [("claude-opus-5-5", "medium"), ("claude-opus-5-5", "high")]
    # A new conversation: the rejected draft travels as plain text, without the other effort's signed thinking,
    # followed by the same precise revision.
    nueva = sintesis[1]["messages"]
    assert [m["role"] for m in nueva] == ["user", "assistant", "user"]
    assert nueva[0] == sintesis[0]["messages"][0]
    assert nueva[1]["content"] == SIN_APOYO
    assert "discriminación horaria" in json.dumps(nueva[2], ensure_ascii=False)
    assert "Un verificador independiente" in json.dumps(nueva[2], ensure_ascii=False)
    informe = resultado.cerebro
    assert informe is not None and informe.revisiones_sintesis == 1
    assert informe.escaladas == [
        EscaladaTurno(
            proposito="cerebro",
            quien="verificador",
            desde="baja",
            hasta="alta",
            motivo="1 afirmación no pasa la verificación",
        )
    ]
    assert resultado.mode is AgentMode.VERIFIED and resultado.answer.startswith("Según Luz")
    # The trace of the turn lets the evaluation bound the escalations of the synthesis.
    trayectoria = capturar(
        None, Ejecucion(cerebro=informe, respuesta=resultado.answer), llamadas=llamadas_de_consumo(store, CLAVE)
    )
    cerebro_llamadas = [ll for ll in trayectoria.llamadas_modelo if ll.proposito == "cerebro"]
    assert [ll.nivel for ll in cerebro_llamadas] == ["grande", "grande"]
    assert evaluar_asercion(AsModelos(tipo="modelos", proposito="cerebro", max_escaladas=1), trayectoria).cumple
    assert (
        evaluar_asercion(AsModelos(tipo="modelos", proposito="cerebro", max_escaladas=0), trayectoria).cumple is False
    )
    assert evaluar_asercion(AsModelos(tipo="modelos", proposito="especialista:.*", max_escaladas=0), trayectoria).cumple


def test_at_the_top_level_a_rejection_is_revised_in_the_same_conversation(
    recomendado, store: ConsumoStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "LLM_DIFICULTAD_FIJA", "alta")
    servidor = Servidor([SIN_APOYO, SIN_APOYO, CON_APOYO])
    resultado, _ = _turno(servidor, store)
    sintesis = servidor.de("sintesis")
    # First rejection: «alta» → «maxima», new conversation. Second: nothing above «maxima», same conversation.
    assert _modelo_y_esfuerzo(sintesis) == [
        ("claude-opus-5-5", "high"),
        ("claude-opus-5-5", "xhigh"),
        ("claude-opus-5-5", "xhigh"),
    ]
    assert _replay(sintesis[1]) == ["text"]
    assert _replay(sintesis[2]) == ["text", "thinking", "text"]
    informe = resultado.cerebro
    assert informe is not None and [(e.desde, e.hasta) for e in informe.escaladas] == [("alta", "maxima")]
    assert informe.revisiones_sintesis == 2 and informe.nivel_final() == "maxima"
    # The verifier's judge is requested inside the turn: it follows the escalation too (the small tier moves from
    # «low» to «medium» on «maxima»).
    assert _modelo_y_esfuerzo(servidor.de("juez")) == [("claude-haiku-5-5", "low"), ("claude-haiku-5-5", "medium")]
    # The specialist ran before the escalation, at «alta» (promoted to the large model).
    assert _modelo_y_esfuerzo(servidor.de("especialista")) == [("claude-opus-5-5", "high")]


def test_the_audit_reports_the_models_the_turns_level_used(
    recomendado, store: ConsumoStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "LLM_DIFICULTAD_FIJA", "alta")
    servidor = Servidor([CON_APOYO])
    cerebro = _cerebro(servidor, store)
    with contexto_consumo(case_id=CLAVE):
        resultado = cerebro.run(PREGUNTA, modulos=modulos(LUZ))
    # Read after the turn, outside it: still the models of the turn's level (on «alta» the specialist is promoted
    # to the large model; outside a turn the profile would say the medium one).
    assert cerebro.modelos_del_turno(resultado)["especialista:luz"] == "claude-opus-5-5"
    assert enrutado.resolver("especialista:luz", proveedor="anthropic").modelo == "claude-sonnet-5-5"
