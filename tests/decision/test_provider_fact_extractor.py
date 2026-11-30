import json

import pytest

from asistente.nucleo.agent.providers.base import ProviderError
from asistente.nucleo.decision import fact_extractor as fx
from asistente.nucleo.decision.fact_extractor import (
    FactExtractionError,
    OpenAIFactExtractor,
    ProviderFactExtractor,
    RegexFactExtractor,
    default_fact_extractor,
)
from asistente.plataforma.ops.consumo import MeteredProvider
from tests.gemelos import gemelo


class _JsonProvider:
    name = "fake"
    model = "fake-1"

    def __init__(self, response) -> None:
        self.response = response
        self.requests: list[dict] = []

    def complete_json(self, **kwargs):
        self.requests.append(kwargs)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def test_provider_extractor_coerces_string_values_and_drops_bad_ones() -> None:
    provider = _JsonProvider(
        {
            "intent": "planificacion",
            "intent_confidence": 1.7,
            "facts": [
                {"name": "edad", "value": "45", "confidence": 0.9},
                {"name": "necesita_asistencia", "value": "true", "confidence": 0.8},
                {"name": "comunidad_autonoma", "value": "Madrid", "confidence": 0.95},
                {"name": "num_descendientes", "value": 0, "confidence": 0.7},  # model ignored "always text"
                {"name": "grado_discapacidad", "value": "bastante", "confidence": 0.9},
                {"name": "hecho_inventado", "value": "x", "confidence": 0.9},
                "basura",
            ],
        }
    )
    case = gemelo("c1", "u", ejercicio="2025", ambito_territorial="ES")

    payload = ProviderFactExtractor(provider).extract(
        "tengo 45 años, vivo en Madrid y quiero planificar", [{"role": "user", "content": "hola"}], case
    )

    assert payload.intent == "planificacion" and payload.intent_confidence == 1.0
    assert {fact.name: fact.value for fact in payload.extracted_facts} == {
        "edad": 45.0,
        "necesita_asistencia": True,
        "comunidad_autonoma": "Madrid",
        "num_descendientes": 0.0,
    }

    request = provider.requests[0]
    assert request["schema_name"] == "ExtractedFacts"
    assert "siempre como" in request["system"]
    user_payload = json.loads(request["user"])
    assert user_payload["user_input"] == "tengo 45 años, vivo en Madrid y quiero planificar"
    assert user_payload["current_gemelo"]["gemelo_id"] == "c1"
    # No constructs that provider-side structured output commonly rejects.
    schema_text = json.dumps(request["schema"])
    assert "minimum" not in schema_text and '"null"' not in schema_text


def test_provider_extractor_wraps_provider_failures() -> None:
    extractor = ProviderFactExtractor(_JsonProvider(ProviderError("sin red")))
    with pytest.raises(FactExtractionError, match="sin red"):
        extractor.extract("hola", [], None)


def test_default_extractor_follows_llm_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("DECISION_EXTRACTOR", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    from asistente.plataforma import settings

    monkeypatch.setattr(settings, "LLM_PROVIDER", "anthropic")
    monkeypatch.setattr(settings, "LOCAL_LLM_MODEL", "")
    assert isinstance(default_fact_extractor(), RegexFactExtractor)

    # Only an OpenAI key: OpenAI through the metered provider layer, never the unmetered SDK extractor (S-14).
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    solo_openai = default_fact_extractor()
    assert isinstance(solo_openai, ProviderFactExtractor) and not isinstance(solo_openai, OpenAIFactExtractor)
    assert solo_openai._provider.name == "openai" and isinstance(solo_openai._provider, MeteredProvider)
    assert solo_openai._provider.model == settings.OPENAI_AGENT_MODEL
    monkeypatch.setenv("DECISION_EXTRACTOR", "openai")
    forzado = default_fact_extractor()
    assert isinstance(forzado, ProviderFactExtractor) and isinstance(forzado._provider, MeteredProvider)
    monkeypatch.delenv("DECISION_EXTRACTOR")

    # A configured Claude wins over a stray OpenAI key: LLM_PROVIDER decides.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    extractor = default_fact_extractor()
    assert isinstance(extractor, ProviderFactExtractor)
    assert (extractor._provider.name, extractor._provider.effort) == ("anthropic", "low")

    monkeypatch.setenv("DECISION_EXTRACTOR", "regex")
    assert isinstance(default_fact_extractor(), RegexFactExtractor)

    monkeypatch.setenv("DECISION_EXTRACTOR", "provider")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "local")
    monkeypatch.setattr(settings, "LOCAL_LLM_MODEL", "qwen3:14b")
    assert default_fact_extractor()._provider.name == "local"
    assert fx.FactExtractionError is fx.OpenAIExtractionError


def test_the_provider_extractor_is_metered_as_hechos_and_keeps_its_model(monkeypatch, tmp_path) -> None:
    """Metering adds the purpose «hechos» (routing table: small tier); without routing settings the model,
    the effort and the requests are the provider's own, as before."""
    from asistente.nucleo.agent import enrutado
    from asistente.plataforma import settings
    from asistente.plataforma.ops.consumo import MeteredProvider

    for nombre in (
        "LLM_ROUTING_PROFILE",
        "LLM_ROUTES",
        "LLM_MODEL_SMALL",
        "LLM_EFFORT_SMALL",
        "DECISION_EXTRACTOR_MODEL",
    ):
        monkeypatch.setattr(settings, nombre, "")
    monkeypatch.delenv("LLM_ROUTE_HECHOS", raising=False)
    monkeypatch.delenv("DECISION_EXTRACTOR_MODEL", raising=False)
    monkeypatch.setattr(settings, "DECISION_STATE_DB_PATH", str(tmp_path / "estado.sqlite3"))
    monkeypatch.setattr(settings, "LLM_PROVIDER", "anthropic")
    monkeypatch.setattr(settings, "ANTHROPIC_MODEL", "claude-opus-5-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setenv("DECISION_EXTRACTOR", "provider")

    extractor = default_fact_extractor()
    assert isinstance(extractor, ProviderFactExtractor)
    medido = extractor._provider
    assert isinstance(medido, MeteredProvider) and medido.purpose == "hechos"
    assert enrutado.nivel_de_tabla("hechos") == "pequeno"
    assert (medido.model, medido.effort, medido.ruta.origen) == ("claude-opus-5-5", "low", "por_defecto")
    assert medido.wrapped.model == "claude-opus-5-5"

    # A model chosen for the extractor is kept even with a routing profile.
    monkeypatch.setenv("DECISION_EXTRACTOR_MODEL", "claude-sonnet-5-5")
    monkeypatch.setattr(settings, "LLM_ROUTING_PROFILE", "recomendado")
    elegido = default_fact_extractor()._provider
    assert (elegido.model, elegido.ruta.origen) == ("claude-sonnet-5-5", "DECISION_EXTRACTOR_MODEL")
    # Without it, the profile routes extraction to the small tier.
    monkeypatch.delenv("DECISION_EXTRACTOR_MODEL")
    assert default_fact_extractor()._provider.model == "claude-haiku-5-5"
