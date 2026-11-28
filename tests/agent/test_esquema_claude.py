"""The schema Claude receives for a structured output (``output_config.format``).

The API rejects with a 400 the constraints its grammar does not enforce (``maxItems``, ``maxLength``…) and wants
every object closed. The provider sends a copy without them; the full schema keeps doing its work afterwards, in
``enrutado.fallo_de_esquema`` and in each caller's gate. No test here calls a model: the requests go to a fake
client."""

from __future__ import annotations

import copy
from types import SimpleNamespace
from typing import Any

from asistente.capacidades.correo import clasificador_llm
from asistente.nucleo.agent.enrutado import fallo_de_esquema
from asistente.nucleo.agent.providers.anthropic_provider import AnthropicProvider, esquema_para_claude
from asistente.nucleo.tareas.planificacion import ESQUEMA_PLAN
from tests.agent.fakes_http import FakeAnthropicAPI

NO_ADMITIDAS = {"maxItems", "maxLength", "minLength", "minimum", "maximum", "multipleOf", "uniqueItems"}


def _palabras_clave(esquema: Any) -> set[str]:
    """Every keyword of a schema, without the names of the properties it declares."""
    if not isinstance(esquema, dict):
        return set()
    claves = set(esquema)
    for sub in (esquema.get("properties") or {}).values():
        claves |= _palabras_clave(sub)
    for clave in ("items", "anyOf", "allOf"):
        hijos = esquema.get(clave)
        for sub in hijos if isinstance(hijos, list) else [hijos]:
            claves |= _palabras_clave(sub)
    return claves


def _objetos(esquema: Any) -> list[dict[str, Any]]:
    if isinstance(esquema, list):
        return [objeto for sub in esquema for objeto in _objetos(sub)]
    if not isinstance(esquema, dict):
        return []
    propios = [esquema] if esquema.get("type") == "object" else []
    return propios + [objeto for sub in esquema.values() for objeto in _objetos(sub)]


def test_el_esquema_del_clasificador_de_correo_sale_sin_las_restricciones_que_la_api_rechaza() -> None:
    original = copy.deepcopy(clasificador_llm.ESQUEMA)
    assert _palabras_clave(original) & NO_ADMITIDAS == {"maxItems", "maxLength"}

    enviado = esquema_para_claude(clasificador_llm.ESQUEMA)

    assert enviado is not None and _palabras_clave(enviado) & NO_ADMITIDAS == set()
    assert all(objeto["additionalProperties"] is False for objeto in _objetos(enviado))
    # Nothing else changes: the categories, the fields and what is required are the ones the caller wrote.
    assert enviado["required"] == ["categoria", "campos"]
    assert enviado["properties"]["categoria"] == original["properties"]["categoria"]
    campo = enviado["properties"]["campos"]["items"]
    assert campo["required"] == ["campo", "literal", "fragmento"]
    assert campo["properties"]["literal"] == {"type": "string"}
    assert clasificador_llm.ESQUEMA == original  # a copy: the caller's schema is not touched

    # The request carries the copy, and the limit that left it is still enforced on the answer afterwards.
    respuesta = '{"categoria": "compra", "campos": [{"campo": "importe", "literal": "%s", "fragmento": "f"}]}'
    api = FakeAnthropicAPI(lambda params: respuesta % ("9" * 61))
    datos = AnthropicProvider(model="claude-haiku-5-5", client=api.client()).complete_json(
        system="S", user="U", schema=clasificador_llm.ESQUEMA, schema_name="clasificacion_correo"
    )
    (cuerpo,) = api.cuerpos()
    assert cuerpo["output_config"]["format"] == {"type": "json_schema", "schema": enviado}
    assert "is too long" in (fallo_de_esquema(datos, clasificador_llm.ESQUEMA) or "")


def test_el_plan_de_tareas_tiene_pasos_de_forma_libre_y_su_esquema_viaja_en_el_prompt() -> None:
    # ``pasos`` is a list of objects with no declared keys. Closed, the API would accept the schema and the model
    # could only answer ``{}`` for each step, so this schema is not sent as a structured output at all.
    assert ESQUEMA_PLAN["properties"]["pasos"]["items"] == {"type": "object"}
    assert esquema_para_claude(ESQUEMA_PLAN) is None

    plan = {"titulo": "Cambiar de tarifa", "pasos": [{"id": "comparar", "tipo": "nota", "titulo": "Comparar"}]}
    api = FakeAnthropicAPI(
        lambda params: (
            'Aquí va el plan:\n```json\n{"titulo": "Cambiar de tarifa", "pasos": '
            '[{"id": "comparar", "tipo": "nota", "titulo": "Comparar"}]}\n```'
        )
    )
    datos = AnthropicProvider(model="claude-sonnet-5-5", client=api.client()).complete_json(
        system="Eres el planificador.", user="U", schema=ESQUEMA_PLAN, schema_name="plan_tarea"
    )

    (cuerpo,) = api.cuerpos()
    assert "format" not in cuerpo["output_config"]
    assert cuerpo["system"].startswith("Eres el planificador.") and '"maxItems"' in cuerpo["system"]
    assert datos == plan and fallo_de_esquema(datos, ESQUEMA_PLAN) is None


def test_lo_que_se_quita_lo_que_se_conserva_y_lo_que_no_se_puede_expresar() -> None:
    esquema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "required": ["importe"],
        "properties": {
            "importe": {"type": "number", "minimum": 0, "exclusiveMaximum": 1e9, "multipleOf": 0.01},
            # A property may be called like a keyword: it is a name, not a constraint.
            "maximum": {"type": "integer", "default": 3, "description": "tope"},
            "format": {"type": "string", "enum": ["pdf", "maxLength"]},
            "dia": {"type": "string", "format": "date"},
            "ruta": {"type": "string", "format": "uri-reference", "pattern": "^/"},
            "uno_o_mas": {"type": "array", "minItems": 1, "uniqueItems": True, "items": {"type": "string"}},
            "dos_o_mas": {"type": "array", "minItems": 2, "items": {"type": "string"}},
            "origen": {
                "oneOf": [
                    {"type": "null"},
                    {"type": "object", "properties": {"pagina": {"type": "integer", "minimum": 1}}},
                    {"$ref": "#/$defs/cita"},
                ]
            },
        },
        "$defs": {"cita": {"type": "object", "properties": {"texto": {"type": "string", "maxLength": 300}}}},
    }

    assert esquema_para_claude(esquema) == {
        "type": "object",
        "required": ["importe"],
        "additionalProperties": False,
        "properties": {
            "importe": {"type": "number"},
            "maximum": {"type": "integer", "default": 3, "description": "tope"},
            "format": {"type": "string", "enum": ["pdf", "maxLength"]},
            "dia": {"type": "string", "format": "date"},
            "ruta": {"type": "string", "pattern": "^/"},
            "uno_o_mas": {"type": "array", "minItems": 1, "items": {"type": "string"}},
            "dos_o_mas": {"type": "array", "items": {"type": "string"}},
            "origen": {
                "anyOf": [
                    {"type": "null"},
                    {"type": "object", "properties": {"pagina": {"type": "integer"}}, "additionalProperties": False},
                    {"$ref": "#/$defs/cita"},
                ]
            },
        },
        "$defs": {
            "cita": {"type": "object", "properties": {"texto": {"type": "string"}}, "additionalProperties": False}
        },
    }

    def con(propiedad: dict[str, Any]) -> dict[str, Any]:
        return {"type": "object", "properties": {"a": {"type": "string"}, "b": propiedad}}

    assert esquema_para_claude(con({"type": "integer"})) is not None
    for libre in (
        {"type": "object"},  # any keys
        {"type": "object", "additionalProperties": {"type": "string"}},  # a map
        {"type": "object", "properties": {"x": {"type": "string"}}, "additionalProperties": True},
        {"description": "lo que sea"},  # any type
        {"not": {"type": "null"}},
        {"type": "array", "prefixItems": [{"type": "string"}]},
    ):
        assert esquema_para_claude(con(libre)) is None, libre
    # An object the caller closed with no properties is its own business: it stays as written.
    vacio = {"type": "object", "properties": {}, "additionalProperties": False}
    assert esquema_para_claude(vacio) == vacio


def test_un_objeto_json_entre_texto_se_lee_y_lo_que_no_es_json_sigue_siendo_un_error() -> None:
    import pytest

    from asistente.nucleo.agent.providers.anthropic_provider import _leer_json
    from asistente.nucleo.agent.providers.base import ProviderError

    def respuesta(texto: str) -> SimpleNamespace:
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=texto)])

    assert _leer_json(respuesta('{"a": 1}')) == {"a": 1}
    assert _leer_json(respuesta('```json\n{"a": {"b": [1, 2]}}\n```')) == {"a": {"b": [1, 2]}}
    for malo in ("no es json", "{medio objeto", "[1, 2]", ""):
        with pytest.raises(ProviderError) as error:
            _leer_json(respuesta(malo))
        assert error.value.salida_invalida
