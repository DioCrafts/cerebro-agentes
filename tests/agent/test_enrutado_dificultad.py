"""Routing by turn difficulty: the criterion, the classification battery, the routes per level and escalation.

The battery is the contract of the criterion: each question of the household, read by the REAL rules of the
understanding step (no model), lands on a level for the listed reasons. Escalation runs against test doubles: the
real Anthropic provider over a fake HTTP transport, so the model and effort each attempt sent are visible in the
request bodies. No network, no key, nothing billed.
"""

from __future__ import annotations

from datetime import date
import logging
import os
from pathlib import Path
from typing import Any

import pytest

from asistente.nucleo.agent import enrutado
from asistente.nucleo.agent.enrutado import Dificultad, SenalesDificultad, evaluar_dificultad
from asistente.nucleo.agent.providers.anthropic_provider import AnthropicProvider
from asistente.nucleo.cerebro.intencion import Entendimiento, FichaEspecialista
from asistente.nucleo.modulos.registro import registro
from asistente.plataforma import settings
from asistente.plataforma.ops import consumo
from asistente.plataforma.ops.consumo import ConsumoStore, MeteredProvider, cargar_precios
from tests.agent.fakes_http import FakeAnthropicAPI
from tests.cerebro.fakes import caso

HOY = date(2026, 11, 29)  # the 2025 campaign is the current one: 2024 and before are older norms
SCHEMA = {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"], "additionalProperties": False}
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


class _E:
    def __init__(self, modulo: Any) -> None:
        self.clave, self.nombre, self.descripcion = modulo.clave, modulo.nombre, modulo.descripcion


FICHAS = [FichaEspecialista.de(_E(m), m) for m in registro()]


def _entender(pregunta: str, **kwargs: Any) -> Dificultad:
    comprension = Entendimiento(FICHAS, usar_modelo=False, hoy=lambda: HOY).entender(pregunta, **kwargs)
    assert comprension.dificultad is not None
    return comprension.dificultad


# --------------------------------------------------------------------------- #
# The classification battery: question -> level, with the signals behind it
# --------------------------------------------------------------------------- #

# (question, expected level, keys of the signals that must explain it — exactly these)
BATERIA: list[tuple[str, str, set[str]]] = [
    # --- baja: one domain, one tax, nothing unusual ------------------------------------------------------
    ("Hola", "baja", set()),
    ("Recuérdame pagar el seguro del coche", "baja", set()),
    ("¿Cuánto pagaré de IRPF este año?", "baja", set()),
    ("¿Puedo deducirme el gimnasio?", "baja", set()),
    ("¿Cuándo se presenta el modelo 303?", "baja", set()),
    ("¿Qué impuestos pago por heredar un piso de mi madre?", "baja", set()),
    ("¿Qué potencia de luz tengo contratada?", "baja", set()),
    ("¿Cuál es la cuota de mi hipoteca este mes?", "baja", set()),
    ("¿Tengo que hacer la declaración de la renta si gano 14.000 €?", "baja", set()),
    ("¿Qué me deduzco en la renta de 2025 por alquiler?", "baja", set()),  # the current campaign
    # --- media: one signal that asks for more care ------------------------------------------------------
    ("¿Me conviene la declaración conjunta o individual?", "media", {"escenarios"}),
    ("Me mudo de Madrid a Cataluña, ¿qué cambia en el tramo autonómico del IRPF?", "media", {"comunidades"}),
    ("¿Cuánto pago de IBI y de plusvalía municipal si vendo el piso?", "media", {"tributos"}),
    ("¿Qué me deduzco por una ONG en la renta de 2023?", "media", {"norma_anterior"}),
    ("Vivo en Bizkaia y trabajo en Madrid, ¿dónde tributo el IRPF?", "media", {"comunidades", "foral"}),
    (
        "Una consulta vinculante de la DGT y una sentencia del Supremo dicen cosas distintas sobre la deducción por "
        "alquiler, ¿cuál prevalece?",
        "media",
        {"conflicto"},
    ),
    ("¿Cuánto gano si cambio de tarifa de luz a precio fijo en lugar de PVPC?", "media", {"escenarios"}),
    # --- alta: several signals at once -------------------------------------------------------------------
    (
        "Vendí en 2018 un piso que heredé en 2010; ¿qué régimen transitorio aplica a la ganancia en el IRPF?",
        "alta",
        {"tributos", "norma_anterior"},
    ),
    (
        "Compara amortizar hipoteca o invertir en un plan de pensiones, cuánto me ahorro en la renta",
        "alta",
        {"dominios", "escenarios", "confianza"},
    ),
    (
        "Mi padre vivía en Andalucía y yo en Valencia; heredo y además vendo; ¿sucesiones, plusvalía municipal e "
        "IRPF? ¿y si hubiera muerto en 2020?",
        "alta",
        {"tributos", "comunidades", "norma_anterior"},
    ),
    (
        "Heredé en 2019 un piso en Navarra; el TEAC y Hacienda discrepan sobre si tributo allí sucesiones o en Madrid",
        "alta",
        {"comunidades", "foral", "norma_anterior", "conflicto"},
    ),
]


@pytest.mark.parametrize(("pregunta", "nivel", "claves"), BATERIA, ids=[p[:40] for p, _, _ in BATERIA])
def test_each_question_of_the_battery_lands_on_its_level_with_its_reason(
    pregunta: str, nivel: str, claves: set[str]
) -> None:
    dificultad = _entender(pregunta)
    assert (dificultad.nivel, {s.clave for s in dificultad.senales}) == (nivel, claves), dificultad.motivo
    assert dificultad.puntos == sum(s.puntos for s in dificultad.senales)
    assert dificultad.motivo.startswith(f"{nivel} ({dificultad.puntos} puntos)")
    # Every signal is in the reason, with its points.
    for senal in dificultad.senales:
        assert f"{senal.detalle} +{senal.puntos}" in dificultad.motivo


def test_the_battery_covers_every_level_and_every_signal() -> None:
    assert {nivel for _, nivel, _ in BATERIA} == {"baja", "media", "alta"}
    vistas = set().union(*(claves for _, _, claves in BATERIA))
    assert vistas == {
        "dominios",
        "tributos",
        "comunidades",
        "foral",
        "norma_anterior",
        "conflicto",
        "escenarios",
        "confianza",
    }


def test_the_reason_names_what_was_seen_in_the_question() -> None:
    dificultad = _entender(
        "Mi padre vivía en Andalucía y yo en Valencia; heredo y además vendo; ¿sucesiones, plusvalía municipal e "
        "IRPF? ¿y si hubiera muerto en 2020?"
    )
    assert dificultad.motivo == (
        "alta (8 puntos): 3 tributos (IRPF, ISD, Plusvalía municipal) +4; "
        "2 comunidades autónomas (Andalucía, Comunitat Valenciana) +2; caso anterior a la norma vigente (2020) +2"
    )
    assert dificultad.como_dict()["senales"][0] == {
        "clave": "tributos",
        "puntos": 4,
        "detalle": "3 tributos (IRPF, ISD, Plusvalía municipal)",
    }


def test_the_case_adds_its_community_and_tax_year() -> None:
    expediente = caso(comunidad_autonoma="Galicia")
    dificultad = _entender("Me mudo a Madrid, ¿cómo cambia mi IRPF?", gemelo=expediente)
    assert {s.clave for s in dificultad.senales} == {"comunidades"}
    assert "Galicia" in dificultad.motivo and "Madrid" in dificultad.motivo

    antiguo = caso().model_copy(update={"metadatos_dominio": {"fiscal": {"ejercicio": "2021"}}})
    assert _entender("¿Me puedo deducir el alquiler?", gemelo=antiguo).senales[0].detalle == (
        "caso anterior a la norma vigente (2021)"
    )


def test_amounts_are_not_mistaken_for_years() -> None:
    for pregunta in (
        "¿Tributo en el IRPF si gané 2000 euros en un premio?",
        "Pagué de alquiler 2015 €, ¿me lo deduzco?",
    ):
        assert "norma_anterior" not in {s.clave for s in _entender(pregunta).senales}


def test_the_difficulty_is_logged_with_the_turn(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="asistente.nucleo.cerebro.intencion"):
        _entender("¿Me conviene la declaración conjunta o individual?")
    assert "turn difficulty: media (2 puntos): cálculo con varios escenarios (conjunta o individual) +2" in caplog.text


# --------------------------------------------------------------------------- #
# The criterion itself
# --------------------------------------------------------------------------- #


def test_the_thresholds_split_the_points_into_three_levels() -> None:
    assert evaluar_dificultad(SenalesDificultad(anio_actual=2026)).nivel == "baja"
    assert evaluar_dificultad(SenalesDificultad(confianza=0.6, anio_actual=2026)).puntos == 1  # still baja
    assert evaluar_dificultad(SenalesDificultad(tributos=("IRPF", "IVA"), anio_actual=2026)).nivel == "media"
    assert evaluar_dificultad(SenalesDificultad(conflicto=("sentencia",), anio_actual=2026)).nivel == "media"
    alta = evaluar_dificultad(SenalesDificultad(conflicto=("sentencia",), confianza=0.4, anio_actual=2026))
    assert (alta.nivel, alta.puntos) == ("alta", 5)


def test_repeated_names_count_once_and_a_single_one_counts_nothing() -> None:
    senales = SenalesDificultad(
        dominios=("fiscal", "fiscal"), tributos=("IRPF",), comunidades=("Madrid",), anio_actual=2026
    )
    assert evaluar_dificultad(senales) == Dificultad("baja")


def test_the_last_closed_year_is_the_current_norm() -> None:
    assert evaluar_dificultad(SenalesDificultad(anios=(2025, 2026), anio_actual=2026)).nivel == "baja"
    assert (
        evaluar_dificultad(SenalesDificultad(anios=(2024,), anio_actual=2026)).puntos == enrutado.PUNTOS_NORMA_ANTERIOR
    )


def test_a_pinned_level_wins_and_keeps_the_signals(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "LLM_DIFICULTAD_FIJA", "alta")
    fijada = evaluar_dificultad(SenalesDificultad(anio_actual=2026))
    assert (fijada.nivel, fijada.origen, fijada.motivo) == (
        "alta",
        "LLM_DIFICULTAD_FIJA",
        "alta (fijada por LLM_DIFICULTAD_FIJA)",
    )
    monkeypatch.setattr(settings, "LLM_DIFICULTAD_FIJA", "auto")
    assert evaluar_dificultad(SenalesDificultad(anio_actual=2026)).origen == "criterio"


def test_an_invalid_pinned_level_is_refused_but_never_breaks_the_turn(monkeypatch, caplog) -> None:
    monkeypatch.setattr(settings, "LLM_DIFICULTAD_FIJA", "facil")
    with pytest.raises(ValueError, match="LLM_DIFICULTAD_FIJA"):
        evaluar_dificultad(SenalesDificultad())
    comprension = Entendimiento(FICHAS, usar_modelo=False).entender("¿Cuánto pagaré de IRPF?")
    assert comprension.dificultad is None and comprension.intencion.encargos
    assert "turn difficulty not computed" in caplog.text


# --------------------------------------------------------------------------- #
# What the difficulty changes in the routing
# --------------------------------------------------------------------------- #

# (purpose, level) -> (model, effort) under the recommended profile.
MAPA: dict[tuple[str, str], tuple[str, str]] = {
    ("cerebro:intencion", "baja"): ("claude-haiku-5-5", "low"),
    ("hechos", "alta"): ("claude-haiku-5-5", "low"),
    ("navegacion:seleccion", "media"): ("claude-haiku-5-5", "low"),
    ("lectura:norma", "alta"): ("claude-haiku-5-5", "low"),
    ("verificador:juez", "alta"): ("claude-haiku-5-5", "low"),
    ("equipo:planificador", "maxima"): ("claude-haiku-5-5", "medium"),
    ("especialista:luz", "baja"): ("claude-sonnet-5-5", "medium"),
    ("especialista:luz", "media"): ("claude-sonnet-5-5", "high"),
    ("especialista:luz", "alta"): ("claude-opus-5-5", "high"),
    ("cerebro", "baja"): ("claude-opus-5-5", "medium"),
    ("cerebro", "media"): ("claude-opus-5-5", "medium"),
    ("agente", "alta"): ("claude-opus-5-5", "high"),
    ("verificador", "baja"): ("claude-opus-5-5", "medium"),
    ("verificador", "alta"): ("claude-opus-5-5", "high"),
    ("equipo:critico", "alta"): ("claude-opus-5-5", "high"),
    ("equipo:critico", "maxima"): ("claude-opus-5-5", "xhigh"),
}


@pytest.mark.parametrize(("proposito", "nivel"), list(MAPA), ids=[f"{p}@{n}" for p, n in MAPA])
def test_the_recommended_profile_routes_each_purpose_for_the_turns_level(recomendado, proposito, nivel) -> None:
    with enrutado.en_turno(Dificultad(nivel)):  # type: ignore[arg-type]
        ruta = enrutado.resolver(proposito, proveedor="anthropic")
    assert (ruta.modelo, ruta.effort) == MAPA[(proposito, nivel)]
    assert ruta.dificultad == nivel and ruta.origen.endswith(f"+dificultad:{nivel}")


def test_without_a_profile_the_difficulty_changes_nothing(store) -> None:
    directo, medido = FakeAnthropicAPI(lambda p: '{"a": 1}'), FakeAnthropicAPI(lambda p: '{"a": 1}')
    AnthropicProvider(model="claude-opus-5-5", client=directo.client()).complete_json(
        system="S", user="u", schema=SCHEMA, schema_name="x"
    )
    with enrutado.en_turno(Dificultad("alta")):
        ruta = enrutado.resolver("verificador", proveedor="anthropic")
        MeteredProvider(
            AnthropicProvider(model="claude-opus-5-5", client=medido.client()), store, purpose="agente"
        ).con_proposito("verificador").complete_json(system="S", user="u", schema=SCHEMA, schema_name="x")
    assert (ruta.modelo, ruta.effort, ruta.origen, ruta.dificultad) == (None, None, "por_defecto", None)
    assert directo.peticiones == medido.peticiones


def test_outside_a_turn_the_profile_routes_as_before(recomendado) -> None:
    assert enrutado.dificultad_activa() is None
    especialista = enrutado.resolver("especialista:luz", proveedor="anthropic")
    assert (especialista.modelo, especialista.effort, especialista.dificultad) == ("claude-sonnet-5-5", None, None)


def test_turns_nest_and_restore_the_outer_level(recomendado) -> None:
    with enrutado.en_turno(Dificultad("baja")):
        with enrutado.en_turno(Dificultad("alta")):
            assert enrutado.resolver("agente", proveedor="anthropic").effort == "high"
        assert enrutado.resolver("agente", proveedor="anthropic").effort == "medium"
    assert enrutado.dificultad_activa() is None


def test_explicit_settings_win_over_the_turns_difficulty(recomendado, monkeypatch) -> None:
    monkeypatch.setattr(settings, "LLM_EFFORT_LARGE", "max")
    monkeypatch.setenv("LLM_ROUTE_ESPECIALISTA_LUZ", "claude-haiku-5-5")
    with enrutado.en_turno(Dificultad("baja")):
        assert enrutado.resolver("agente", proveedor="anthropic").effort == "max"
        luz = enrutado.resolver("especialista:luz", proveedor="anthropic")
    assert (luz.modelo, luz.origen, luz.dificultad) == ("claude-haiku-5-5", "LLM_ROUTE_ESPECIALISTA_LUZ", None)


def test_other_providers_are_not_touched_by_the_claude_profile(recomendado) -> None:
    with enrutado.en_turno(Dificultad("alta")):
        ruta = enrutado.resolver("agente", proveedor="openai")
    assert (ruta.modelo, ruta.effort, ruta.dificultad) == (None, None, None)


def test_the_effective_table_can_be_shown_for_a_level(recomendado) -> None:
    filas = {f["proposito"]: f for f in enrutado.describir("anthropic", "claude-opus-5-5", dificultad="alta")}
    assert (filas["especialista:*"]["modelo"], filas["especialista:*"]["nivel"]) == ("claude-opus-5-5", "grande")
    assert filas["verificador"]["effort"] == "high" and filas["verificador"]["dificultad"] == "alta"


def test_a_routed_turn_sends_each_model_and_effort_and_meters_the_tier(recomendado, store) -> None:
    api = FakeAnthropicAPI(lambda p: '{"a": 1}')
    base = MeteredProvider(AnthropicProvider(model="claude-opus-5-5", client=api.client()), store, purpose="agente")
    with enrutado.en_turno(Dificultad("alta")):
        for proposito in ("cerebro:intencion", "especialista:luz", "cerebro", "verificador"):
            enrutado.para(base, proposito).complete_json(system="S", user="u", schema=SCHEMA, schema_name="x")
    assert [(c["model"], c["output_config"]["effort"]) for c in api.cuerpos()] == [
        ("claude-haiku-5-5", "low"),
        ("claude-opus-5-5", "high"),
        ("claude-opus-5-5", "high"),
        ("claude-opus-5-5", "high"),
    ]
    tiers = [row["tier"] for row in store._conn.execute("SELECT tier FROM llm_usage ORDER BY id")]
    assert tiers == ["pequeno", "grande", "grande", "grande"]  # the specialist was promoted on a hard turn


# --------------------------------------------------------------------------- #
# Escalation after a rejection of the verifier or the critic
# --------------------------------------------------------------------------- #


def test_escalation_skips_levels_that_would_repeat_the_same_call(recomendado) -> None:
    baja = Dificultad("baja", senales=(), escalados=())
    # Synthesis runs on Opus 5.5 at "medium" on both baja and media: the retry goes straight to alta.
    alta = enrutado.escalar(baja, proposito="cerebro", proveedor="anthropic", quien="verificador", motivo="2 sin apoyo")
    assert alta is not None and alta.nivel == "alta"
    assert alta.escalados == ("verificador: 2 sin apoyo → alta",)
    # The specialists do change on media, so for them the next level is media.
    media = enrutado.escalar(baja, proposito="especialista:luz", proveedor="anthropic", quien="crítico", motivo="x")
    assert media is not None and media.nivel == "media"


def test_escalation_stops_at_the_ceiling(recomendado, monkeypatch) -> None:
    maxima = enrutado.escalar(
        Dificultad("alta"), proposito="agente", proveedor="anthropic", quien="crítico", motivo="m"
    )
    assert maxima is not None and maxima.nivel == "maxima"
    assert enrutado.escalar(maxima, proposito="agente", proveedor="anthropic", quien="crítico", motivo="m") is None
    monkeypatch.setattr(settings, "LLM_DIFICULTAD_TOPE", "alta")
    assert (
        enrutado.escalar(Dificultad("alta"), proposito="agente", proveedor="anthropic", quien="c", motivo="m") is None
    )
    monkeypatch.setattr(settings, "LLM_DIFICULTAD_TOPE", "altisima")
    with pytest.raises(ValueError, match="LLM_DIFICULTAD_TOPE"):
        enrutado.escalar(Dificultad("alta"), proposito="agente", proveedor="anthropic", quien="c", motivo="m")


def test_no_escalation_without_a_profile_or_when_switched_off(monkeypatch) -> None:
    assert (
        enrutado.escalar(Dificultad("baja"), proposito="cerebro", proveedor="anthropic", quien="v", motivo="m") is None
    )
    monkeypatch.setattr(settings, "LLM_ROUTING_PROFILE", "recomendado")
    monkeypatch.setattr(settings, "LLM_ESCALATION", False)
    assert (
        enrutado.escalar(Dificultad("baja"), proposito="cerebro", proveedor="anthropic", quien="v", motivo="m") is None
    )


class _Verificador:
    """A verifier double: rejects the answer while it was written below ``exige`` effort."""

    ORDEN = ("low", "medium", "high", "xhigh", "max")

    def __init__(self, api: FakeAnthropicAPI, exige: str) -> None:
        self._api, self._exige = api, exige

    def __call__(self, respuesta: dict[str, Any]) -> str | None:
        effort = self._api.cuerpos()[-1]["output_config"]["effort"]
        if self.ORDEN.index(effort) >= self.ORDEN.index(self._exige):
            return None
        return f"2 afirmaciones sin apoyo (escrita con esfuerzo {effort})"


def _sintesis(api: FakeAnthropicAPI, store: ConsumoStore):
    base = MeteredProvider(AnthropicProvider(model="claude-opus-5-5", client=api.client()), store, purpose="agente")

    def producir(dificultad: Dificultad) -> dict[str, Any]:
        # Re-purposed INSIDE the turn, as the brain builds its synthesis provider: routed for the current level.
        return enrutado.para(base, "cerebro").complete_json(system="S", user="u", schema=SCHEMA, schema_name="x")

    return producir


def test_a_rejected_synthesis_is_retried_one_level_up_until_the_verifier_accepts(recomendado, store) -> None:
    api = FakeAnthropicAPI(lambda p: '{"a": 1}')
    escalado = enrutado.con_escalado(
        _sintesis(api, store),
        _Verificador(api, exige="high"),
        dificultad=_entender("¿Puedo deducirme el gimnasio?"),
        proposito="cerebro",
        proveedor="anthropic",
        quien="verificador",
        modelo_base="claude-opus-5-5",
    )
    assert escalado.aceptado and escalado.intentos == 2 and escalado.dificultad.nivel == "alta"
    assert [(c["model"], c["output_config"]["effort"]) for c in api.cuerpos()] == [
        ("claude-opus-5-5", "medium"),
        ("claude-opus-5-5", "high"),
    ]
    assert escalado.rechazos == ("2 afirmaciones sin apoyo (escrita con esfuerzo medium)",)
    assert escalado.dificultad.motivo == (
        "alta (0 puntos): sin señales de dificultad | escalado: verificador: 2 afirmaciones sin apoyo "
        "(escrita con esfuerzo medium) → alta"
    )


def test_a_critic_that_never_accepts_stops_at_the_ceiling_with_the_last_answer(recomendado, store) -> None:
    api = FakeAnthropicAPI(lambda p: '{"a": 1}')
    escalado = enrutado.con_escalado(
        _sintesis(api, store),
        lambda respuesta: "el borrador ignora la norma foral",
        dificultad=Dificultad("baja"),
        proposito="cerebro",
        proveedor="anthropic",
        quien="crítico",
        modelo_base="claude-opus-5-5",
    )
    assert not escalado.aceptado and escalado.resultado == {"a": 1}
    assert [c["output_config"]["effort"] for c in api.cuerpos()] == ["medium", "high", "xhigh"]
    assert escalado.intentos == 3 and escalado.dificultad.nivel == "maxima"
    assert [linea.rsplit("→ ", 1)[1] for linea in escalado.dificultad.escalados] == ["alta", "maxima"]


def test_without_a_profile_a_rejection_is_not_retried(store) -> None:
    api = FakeAnthropicAPI(lambda p: '{"a": 1}')
    escalado = enrutado.con_escalado(
        _sintesis(api, store),
        lambda respuesta: "rechazada",
        dificultad=Dificultad("baja"),
        proposito="cerebro",
        proveedor="anthropic",
        quien="verificador",
        modelo_base="claude-opus-5-5",
    )
    assert (escalado.aceptado, escalado.intentos, len(api.cuerpos())) == (False, 1, 1)
