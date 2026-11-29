"""A module specialist consulted outside a chat turn (``Coordinador.consultar``, what a task step uses) and the tax
loop, which never offers household tools (scripted provider, no network)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import json

import pytest

from asistente.ambitos.fiscal import MODULO as FISCAL
from asistente.nucleo.agent.agent import TaxAgent
from asistente.nucleo.agent.especialistas import Coordinador
from asistente.nucleo.agent.evidence import EvidenceLedger
from asistente.nucleo.agent.prompts import AGENT_SYSTEM_PROMPT, CASE_TOOLS_ADDENDUM
from asistente.nucleo.decision.schemas import CaseState, Fact, FactValueType
from tests.agent.fakes import FakeSearcher, ScriptedProvider, corpus, text_turn, tool_turn, verdict
from .fakes import Llamadas, ModuloFalso, agua, instalar, seguros


class RecordingProvider(ScriptedProvider):
    """Keeps every conversation start."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.starts: list[dict] = []

    def start(self, **kwargs):
        self.starts.append(kwargs)
        return super().start(**kwargs)


def _case(**facts) -> CaseState:
    now = datetime.now(UTC)
    return CaseState(
        case_id="case-hogar",
        user_id="u",
        jurisdiction="ES",
        tax_period="2026",
        created_at=now,
        updated_at=now,
        facts=[
            Fact(
                fact_id=f"fact_{k}",
                name=k,
                value=v,
                value_type=FactValueType.NUMBER if isinstance(v, float) else FactValueType.STRING,
                source="t",
                confidence=1.0,
            )
            for k, v in facts.items()
        ],
    )


@pytest.fixture
def hogar():
    llamadas = Llamadas()
    modulos = (agua(llamadas), seguros(llamadas))
    instalar(*modulos)
    return llamadas, [FISCAL, *modulos]


@dataclass
class Caja:
    """The box whose case the specialists read and write (a task's own box duck-types it the same way)."""

    case: CaseState | None
    case_changed: bool = False


def _coordinador(provider: ScriptedProvider, modulos, case: CaseState | None) -> tuple[Coordinador, Caja]:
    coordinador = Coordinador.para(provider, EvidenceLedger(), modulos, lambda *_a, **_k: None)
    assert coordinador is not None
    caja = Caja(case)
    coordinador.vincular(caja)
    return coordinador, caja


def _names(tools) -> set[str]:
    return {tool.name for tool in tools}


def test_the_specialist_answers_with_its_tools_and_cited_fragments(hogar) -> None:
    llamadas, modulos = hogar
    provider = RecordingProvider(
        [tool_turn(("leer_expediente", {}), ("agua_consumo", {"x": 1})), text_turn("Consumo de 9,5 m3 y 31,20 € [F1].")]
    )
    case = _case(comunidad_autonoma="Madrid", seguros_poliza="P-9", agua_personas=3.0)
    coordinador, caja = _coordinador(provider, modulos, case)

    salida = coordinador.consultar(modulos[1], "¿Cuánto gasto de agua al mes?", "Somos tres en casa.")

    assert not salida.is_error
    assert "Informe del especialista en «Agua»" in salida.content and "[F1]" in salida.content
    (inicio,) = provider.starts
    # The specialist has ONLY its module's tools plus leer_expediente, and the module's instructions.
    assert _names(inicio["tools"]) == {
        "agua_consumo",
        "agua_reclamacion",
        "agua_cambiar_tarifa",
        "agua_roto",
        "leer_expediente",
    }
    assert "Explica la factura del agua" in inicio["system"]
    assert "¿Cuánto gasto de agua al mes?" in inicio["user_message"] and "Somos tres" in inicio["user_message"]
    # leer_expediente shows shared facts and its own, never another module's.
    perfil = json.loads(provider.tool_results[0].content)["hechos"]
    assert perfil == {"comunidad_autonoma": "Madrid", "agua_personas": 3.0}
    assert llamadas.nombres() == ["agua_consumo"]
    contexto = llamadas.registro[0][2]
    assert contexto.case_id == "case-hogar" and contexto.perfil["seguros_poliza"] == "P-9"
    # Every result is a citable calculation, and the run's calls are kept for the audit trail.
    (fragmento,) = coordinador.ledger.all()
    assert fragmento.authority == "CALCULADORA" and fragmento.locator.startswith("modulo://agua/")
    assert [entrada["tool"] for run in coordinador.runs for entrada in run.trace] == ["leer_expediente", "agua_consumo"]
    assert caja.case_changed is False


def test_acting_tools_become_pending_actions_and_drafts_are_labelled(hogar) -> None:
    llamadas, modulos = hogar
    provider = RecordingProvider(
        [
            tool_turn(("agua_cambiar_tarifa", {"x": 2}), ("agua_reclamacion", {"x": 1}), ("agua_roto", {})),
            text_turn("El cambio de tarifa queda pendiente y te dejo un borrador [F1]."),
        ]
    )
    coordinador, _caja = _coordinador(provider, modulos, _case())
    coordinador.consultar(modulos[1], "Cambia mi tarifa y prepara una reclamación")
    # The acting tool never ran; the failing one did not crash the run.
    assert llamadas.nombres() == ["agua_reclamacion", "agua_roto"]
    (accion,) = coordinador.acciones
    assert (accion.case_id, accion.modulo, accion.herramienta, accion.argumentos) == (
        "case-hogar",
        "agua",
        "agua_cambiar_tarifa",
        {"x": 2},
    )
    assert accion.estado == "pendiente" and accion.resumen.startswith("Agua — Calcula algo del hogar")
    pendiente, borrador, roto = provider.tool_results[:3]
    assert "NO se ha ejecutado" in pendiente.content and not pendiente.is_error
    assert borrador.content.startswith("[F1] BORRADOR")
    assert roto.is_error and "fallo interno" in roto.content


def test_without_a_case_an_action_is_refused(hogar) -> None:
    llamadas, modulos = hogar
    provider = RecordingProvider([tool_turn(("agua_cambiar_tarifa", {})), text_turn("Necesito un expediente.")])
    coordinador, _caja = _coordinador(provider, modulos, None)
    coordinador.consultar(modulos[1], "Cambia mi tarifa")
    assert coordinador.acciones == [] and provider.tool_results[0].is_error
    assert llamadas.nombres() == []


def test_a_module_can_record_its_own_facts_in_the_case() -> None:
    llamadas = Llamadas()

    def anota(argumentos, contexto) -> str:
        contexto.registrar({"agua_personas": 4})
        return "Anotado: 4 personas."

    modulo = agua(llamadas)
    modulo.herramientas = (llamadas.herramienta("agua_consumo", contenido=anota),)
    instalar(modulo)
    provider = RecordingProvider([tool_turn(("agua_consumo", {})), text_turn("Anotado [F1].")])
    coordinador, caja = _coordinador(provider, [FISCAL, modulo], _case())
    coordinador.consultar(modulo, "Somos 4 en casa")
    assert caja.case_changed and caja.case is not None
    assert [(f.name, f.value, f.source) for f in caja.case.facts] == [("agua_personas", 4.0, "modulo:agua")]


def test_a_specialist_that_produces_nothing_is_an_error() -> None:
    llamadas = Llamadas()
    modulo = ModuloFalso(clave="agua", nombre="Agua", descripcion="Agua.", instrucciones="Agua.")
    instalar(modulo)
    coordinador, _caja = _coordinador(RecordingProvider([text_turn("")]), [FISCAL, modulo], _case())
    salida = coordinador.consultar(modulo, "x")
    assert salida.is_error and "no ha podido responder" in salida.content
    assert coordinador.consultar(modulo, "   ").is_error
    assert llamadas.nombres() == []


@pytest.mark.parametrize("con_hogar", [False, True])
def test_the_tax_loop_never_offers_household_tools(hogar, con_hogar: bool) -> None:
    _llamadas, modulos = hogar
    provider = RecordingProvider([text_turn("¿De qué comunidad eres?")], [verdict("pregunta_aclaratoria")])
    TaxAgent(provider=provider, searcher=FakeSearcher(corpus())).run(
        "Hola", case=_case(), modulos=modulos if con_hogar else [FISCAL]
    )
    (start,) = provider.starts
    assert start["system"] == AGENT_SYSTEM_PROMPT + CASE_TOOLS_ADDENDUM
    nombres = _names(start["tools"])
    assert "planificar_hogar" not in nombres and not nombres & {"agua_consumo", "leer_expediente"}
    assert not any(
        n.startswith("consultar_") and n not in ("consultar_expediente", "consultar_vigencia") for n in nombres
    )
