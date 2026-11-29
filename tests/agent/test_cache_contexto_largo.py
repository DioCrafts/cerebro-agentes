"""Contexto largo con caché: dónde pone el proveedor los puntos de corte, qué aciertos produce eso en una caché
simulada con las reglas de la API, y los arreglos de la auditoría del 28 de noviembre en los proveedores.

SDK reales sobre transportes HTTP falsos: lo que se comprueba es el cuerpo JSON que recibiría la API.
"""

from __future__ import annotations

from typing import Any

from openai.types import CompletionUsage
from openai.types.responses import ResponseUsage
import pytest

from asistente.nucleo.agent.providers import anthropic_provider
from asistente.nucleo.agent.providers.anthropic_provider import AnthropicProvider, max_tokens_de
from asistente.nucleo.agent.providers.base import (
    CARACTERES_POR_TOKEN,
    Attachment,
    ToolResult,
    ToolSpec,
    Usage,
    estimar_tokens,
)
from asistente.nucleo.agent.providers.openai_provider import OpenAIProvider, usage_from_response
from tests.agent.cache_simulada import CacheSimulada
from tests.agent.fakes_http import FakeAnthropicAPI, FakeOpenAIAPI, mensaje, mensaje_openai, respuesta_openai

MODELO = "claude-haiku-5-5"  # sin fallback del servidor: la ruta estable de messages.stream
SISTEMA = "Eres el asesor fiscal. " + "Instrucción estable del sistema. " * 120
TOOLS = [
    ToolSpec(name="leer_norma", description="lee una norma", input_schema={"type": "object", "properties": {}}),
    ToolSpec(name="leer_articulo", description="lee un artículo", input_schema={"type": "object", "properties": {}}),
]
# Un título de ley leído entero: unos 30.000 tokens estimados.
TITULO_DE_LEY = "Artículo 63. Escala general. La parte de la base liquidable general que exceda… " * 1100
FUENTES = "[F7] Fragmento de una consulta vinculante de la DGT sobre el mismo punto. " * 120  # ~2.700 tokens


def _uso_de(bloque: dict[str, Any]) -> dict[str, Any]:
    return {"type": "tool_use", "id": bloque["id"], "name": bloque["name"], "input": {}}


def _llamada(id_: str, nombre: str = "leer_articulo") -> dict[str, Any]:
    return {"type": "tool_use", "id": id_, "name": nombre, "input": {}}


class _Guion:
    """Respuestas en orden; con una caché simulada, el ``usage`` es el que facturaría la API."""

    def __init__(self, turnos: list[list[dict[str, Any]]], cache: CacheSimulada | None = None) -> None:
        self.turnos = list(turnos)
        self.cache = cache

    def __call__(self, params: dict[str, Any]) -> dict[str, Any]:
        contenido = self.turnos.pop(0)
        uso = self.cache.uso(params) if self.cache is not None else {"input_tokens": 10, "output_tokens": 5}
        respuesta = mensaje("", model=params["model"], usage=uso)
        respuesta["content"] = contenido
        respuesta["stop_reason"] = "tool_use" if any(b["type"] == "tool_use" for b in contenido) else "end_turn"
        return respuesta


def _marcas(cuerpo: dict[str, Any]) -> list[tuple[int, int]]:
    """(mensaje, bloque) de cada ``cache_control`` explícito dentro de ``messages``."""
    return [
        (i, j)
        for i, m in enumerate(cuerpo["messages"])
        if isinstance(m["content"], list)
        for j, b in enumerate(m["content"])
        if isinstance(b, dict) and "cache_control" in b
    ]


def _total_puntos(cuerpo: dict[str, Any]) -> int:
    sistema = cuerpo["system"]
    en_sistema = sum("cache_control" in b for b in sistema) if isinstance(sistema, list) else 0
    return en_sistema + len(_marcas(cuerpo)) + (1 if "cache_control" in cuerpo else 0)


# --------------------------------------------------------------------------- #
# Dónde caen los puntos de corte
# --------------------------------------------------------------------------- #


def test_los_bloques_largos_mas_recientes_llevan_marca_sin_pasar_de_cuatro_ni_tocar_el_ultimo() -> None:
    turnos = [[_llamada(f"t{i}")] for i in range(5)] + [[{"type": "text", "text": "Fin."}]]
    api = FakeAnthropicAPI(_Guion(turnos))
    conversacion = AnthropicProvider(model=MODELO, client=api.client()).start(
        system=SISTEMA, tools=TOOLS, history=[], user_message="¿Cómo tributa…?"
    )
    for i in range(5):
        conversacion.step()
        conversacion.add_tool_results([ToolResult(call_id=f"t{i}", content=FUENTES)])
    conversacion.step()

    cuerpos = api.cuerpos()
    for cuerpo in cuerpos:
        assert _total_puntos(cuerpo) <= 4
        ultimo = len(cuerpo["messages"]) - 1
        assert all(i != ultimo for i, _j in _marcas(cuerpo)), "el automático ya cubre el último bloque"
    final = cuerpos[-1]
    # Sistema + automático + los dos resultados largos más recientes antes del último.
    assert _total_puntos(final) == 4
    assert _marcas(final) == [(6, 0), (8, 0)]
    assert final["messages"][8]["content"][0]["cache_control"] == {"type": "ephemeral"}
    # El historial no se toca: las marcas se ponen en una copia de cada petición.
    assert not any("cache_control" in str(m["content"]) for m in conversacion._messages if m["role"] == "user")


def test_un_sistema_corto_tras_muchas_herramientas_tambien_se_cachea() -> None:
    muchas = [
        ToolSpec(
            name=f"h{i}", description="Herramienta con una descripción larga. " * 20, input_schema={"type": "object"}
        )
        for i in range(6)
    ]
    api = FakeAnthropicAPI(_Guion([[{"type": "text", "text": "ok"}]]))
    AnthropicProvider(model=MODELO, client=api.client()).start(
        system="Breve.", tools=muchas, history=[], user_message="x"
    ).step()
    (cuerpo,) = api.cuerpos()
    assert cuerpo["system"] == [{"type": "text", "text": "Breve.", "cache_control": {"type": "ephemeral"}}]


def test_con_ttl_de_una_hora_todas_las_marcas_llevan_la_misma() -> None:
    api = FakeAnthropicAPI(_Guion([[_llamada("t1")], [{"type": "text", "text": "ok"}]]))
    conversacion = AnthropicProvider(model=MODELO, client=api.client(), cache_ttl="1h").start(
        system=SISTEMA, tools=TOOLS, history=[], user_message="x"
    )
    conversacion.step()
    conversacion.add_tool_results([ToolResult(call_id="t1", content=TITULO_DE_LEY)])
    conversacion.add_user_message("¿Y en 2022?")
    conversacion.step()
    segundo = api.cuerpos()[-1]
    hora = {"type": "ephemeral", "ttl": "1h"}
    # La API exige que una entrada de una hora no vaya detrás de una de cinco minutos: aquí todas son iguales.
    assert segundo["cache_control"] == hora and segundo["system"][0]["cache_control"] == hora
    assert [segundo["messages"][i]["content"][j]["cache_control"] for i, j in _marcas(segundo)] == [hora]


def test_una_peticion_suelta_con_adjuntos_cachea_sistema_y_ficheros_y_no_la_pregunta() -> None:
    cache = CacheSimulada()
    api = FakeAnthropicAPI(lambda params: mensaje('{"a": 1}', model=params["model"], usage=cache.uso(params)))
    proveedor = AnthropicProvider(model=MODELO, client=api.client())
    pdf = Attachment(media_type="application/pdf", data=b"%PDF-1.7 " + b"contenido del escaneo " * 3000)
    esquema = {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"]}
    for pregunta in ("¿Qué tipo de documento es?", "Extrae el NIF del emisor."):
        proveedor.complete_json(system=SISTEMA, user=pregunta, schema=esquema, schema_name="x", attachments=[pdf])

    primero, segundo = api.cuerpos()
    documento = primero["messages"][0]["content"][0]
    assert documento["type"] == "document" and documento["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in primero["messages"][0]["content"][-1] and "cache_control" not in primero
    # La segunda lectura del mismo escaneo solo paga la pregunta nueva.
    assert cache.peticiones[1]["cache_read_input_tokens"] == cache.peticiones[0]["cache_creation_input_tokens"]
    assert cache.peticiones[1]["input_tokens"] < 50


# --------------------------------------------------------------------------- #
# Aciertos esperados, en la caché simulada
# --------------------------------------------------------------------------- #


def _bucle_con_lectura(cache: CacheSimulada, *, turno_largo: bool) -> list[dict[str, int]]:
    """Pregunta → leer_norma (un título entero) → [un turno de 12 llamadas] → 3 pasos más → respuesta."""
    turnos: list[list[dict[str, Any]]] = [[_llamada("lectura", "leer_norma")]]
    if turno_largo:
        # Texto y llamada alternados: 24 posiciones nuevas, más de las 20 que mira atrás la API.
        largo: list[dict[str, Any]] = []
        for i in range(12):
            largo += [{"type": "text", "text": f"Compruebo el artículo {60 + i}."}, _llamada(f"a{i}")]
        turnos.append(largo)
    turnos += [[_llamada(f"b{i}")] for i in range(3)] + [[{"type": "text", "text": "Respuesta con [F1]."}]]
    api = FakeAnthropicAPI(_Guion(turnos, cache))
    conversacion = AnthropicProvider(model=MODELO, client=api.client()).start(
        system=SISTEMA, tools=TOOLS, history=[], user_message="¿Qué tipo se aplica a 70.000 € de base general?"
    )
    turno = conversacion.step()
    while turno.tool_calls:
        conversacion.add_tool_results(
            [
                ToolResult(call_id=c.id, content=TITULO_DE_LEY if c.name == "leer_norma" else "Artículo breve.")
                for c in turno.tool_calls
            ]
        )
        turno = conversacion.step()
    return cache.peticiones


def test_tras_leer_un_titulo_entero_cada_paso_lo_relee_de_la_cache() -> None:
    usos = _bucle_con_lectura(CacheSimulada(), turno_largo=False)
    titulo = estimar_tokens(TITULO_DE_LEY)
    assert len(usos) == 5
    # Paso 1: escribe herramientas + sistema. Paso 2: lee eso y escribe el título recién llegado.
    assert usos[0]["cache_read_input_tokens"] == 0 and usos[0]["cache_creation_input_tokens"] > 0
    assert usos[1]["cache_read_input_tokens"] >= usos[0]["cache_creation_input_tokens"]
    assert usos[1]["cache_creation_input_tokens"] >= titulo
    # Del paso 3 en adelante el título sale de la caché: lo nuevo de cada paso es una fracción mínima.
    for uso in usos[2:]:
        assert uso["cache_read_input_tokens"] >= titulo
        assert uso["cache_creation_input_tokens"] + uso["input_tokens"] < 0.01 * uso["cache_read_input_tokens"]
    # Coste de entrada relativo, con los factores de Claude Opus 5.5 (escritura 1,25; lectura 0,05).
    con_cache = sum(
        u["input_tokens"] + 1.25 * u["cache_creation_input_tokens"] + 0.05 * u["cache_read_input_tokens"] for u in usos
    )
    sin_cache = sum(u["input_tokens"] + u["cache_creation_input_tokens"] + u["cache_read_input_tokens"] for u in usos)
    assert con_cache < 0.45 * sin_cache


def test_un_turno_mas_largo_que_la_ventana_no_pierde_la_ley_gracias_a_su_marca(monkeypatch) -> None:
    con_marcas = _bucle_con_lectura(CacheSimulada(), turno_largo=True)
    monkeypatch.setattr(anthropic_provider, "marcar_bloques_estables", lambda messages, **_kw: messages)
    sin_marcas = _bucle_con_lectura(CacheSimulada(), turno_largo=True)

    titulo = estimar_tokens(TITULO_DE_LEY)
    # El paso que sigue al turno de 24 posiciones: sin marca propia, el automático no encuentra la entrada anterior y
    # solo se lee el prefijo del sistema; con ella, la ley se lee entera y no se reescribe.
    despues = 2
    assert con_marcas[despues]["cache_read_input_tokens"] >= titulo
    assert sin_marcas[despues]["cache_read_input_tokens"] < titulo
    assert sin_marcas[despues]["cache_creation_input_tokens"] >= titulo


# --------------------------------------------------------------------------- #
# Auditoría: fallback a mitad de respuesta
# --------------------------------------------------------------------------- #


def test_tras_un_fallback_no_se_ejecutan_ni_reenvian_las_llamadas_del_modelo_que_declino() -> None:
    declinado = [
        {"type": "thinking", "thinking": "", "signature": "firma-del-primero"},
        {"type": "text", "text": "Empiezo a mirar "},
        _llamada("del_primero"),
        {
            "type": "fallback",
            "from": {"model": "claude-opus-5-5"},
            "to": {"model": "claude-opus-5"},
            "trigger": {"type": "refusal", "category": None},
        },
        {"type": "text", "text": "el artículo 63."},
        _llamada("del_segundo"),
    ]
    api = FakeAnthropicAPI(_Guion([declinado, [{"type": "text", "text": "Hecho."}]]))
    conversacion = AnthropicProvider(model="claude-opus-5-5", client=api.client()).start(
        system=SISTEMA, tools=TOOLS, history=[], user_message="x"
    )
    turno = conversacion.step()
    assert [c.id for c in turno.tool_calls] == ["del_segundo"]
    assert turno.text == "Empiezo a mirar el artículo 63."
    conversacion.add_tool_results([ToolResult(call_id="del_segundo", content="Artículo 63…")])
    conversacion.step()

    reenviado = api.cuerpos()[-1]["messages"][1]
    assert reenviado["role"] == "assistant"
    assert [b["type"] for b in reenviado["content"]] == ["text", "fallback", "text", "tool_use"]
    assert reenviado["content"][-1]["id"] == "del_segundo"


def test_sin_fallback_el_turno_se_reenvia_entero() -> None:
    contenido = [{"type": "thinking", "thinking": "", "signature": "s"}, _llamada("t1")]
    api = FakeAnthropicAPI(_Guion([contenido, [{"type": "text", "text": "ok"}]]))
    conversacion = AnthropicProvider(model="claude-opus-5-5", client=api.client()).start(
        system=SISTEMA, tools=TOOLS, history=[], user_message="x"
    )
    assert [c.id for c in conversacion.step().tool_calls] == ["t1"]
    conversacion.add_tool_results([ToolResult(call_id="t1", content="r")])
    conversacion.step()
    assert [b["type"] for b in api.cuerpos()[-1]["messages"][1]["content"]] == ["thinking", "tool_use"]


# --------------------------------------------------------------------------- #
# Auditoría: techo de salida y estimación de tokens
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("modelo", "techo"),
    [
        ("claude-opus-5-5", 128_000),
        ("claude-sonnet-5-5", 128_000),
        ("claude-haiku-5-5", 128_000),
        ("claude-fable-5-2", 128_000),
        ("claude-opus-4-8", 128_000),
        ("claude-haiku-4-5", 64_000),
    ],
)
def test_el_techo_de_salida_es_el_del_modelo(modelo: str, techo: int) -> None:
    assert max_tokens_de(modelo) == techo


def test_la_estimacion_de_tokens_ya_no_es_de_cuatro_caracteres() -> None:
    assert CARACTERES_POR_TOKEN == 3.0
    assert estimar_tokens("") == 0 and estimar_tokens("ab") == 1
    texto = "La base liquidable general se gravará a los tipos de la escala. " * 100
    # Un 33 % más que la regla de cuatro caracteres: lo que se quedaba corto con los tokenizadores actuales.
    assert estimar_tokens(texto) == pytest.approx(len(texto) / 4 * 4 / 3, rel=0.01)


# --------------------------------------------------------------------------- #
# Auditoría: escrituras de caché en OpenAI
# --------------------------------------------------------------------------- #


def test_openai_cuenta_las_escrituras_de_cache_de_la_api_responses() -> None:
    uso = {
        "input_tokens": 10_000,
        "input_tokens_details": {"cached_tokens": 6_000, "cache_write_tokens": 3_000},
        "output_tokens": 200,
        "output_tokens_details": {"reasoning_tokens": 50},
        "total_tokens": 10_200,
    }
    api = FakeOpenAIAPI(respuestas=[respuesta_openai([mensaje_openai("hola")], usage=uso)])
    proveedor = OpenAIProvider(model="gpt-6.2-sol", client=api.client())
    vistos: list[Usage] = []
    proveedor.on_usage = vistos.append
    turno = proveedor.start(system=SISTEMA, tools=[], history=[], user_message="x").step()

    assert vistos == [
        Usage(
            "openai",
            "gpt-6.2-sol",
            input_tokens=1_000,
            output_tokens=200,
            cache_read_tokens=6_000,
            cache_write_tokens=3_000,
        )
    ]
    assert turno.usage == {
        "input_tokens": 1_000,
        "output_tokens": 200,
        "cache_read_input_tokens": 6_000,
        "cache_creation_input_tokens": 3_000,
        "reasoning_tokens": 50,
    }


def test_openai_cuenta_las_escrituras_de_cache_de_chat_completions_sin_pasar_del_total() -> None:
    respuesta = type("R", (), {})()
    respuesta.usage = CompletionUsage(
        prompt_tokens=5_000,
        completion_tokens=100,
        total_tokens=5_100,
        prompt_tokens_details={"cached_tokens": 4_000, "cache_write_tokens": 800},
    )
    uso = usage_from_response(respuesta, provider="openai", model="m")
    assert (uso.input_tokens, uso.cache_read_tokens, uso.cache_write_tokens) == (200, 4_000, 800)
    # Un desglose incoherente (más escrito que lo que queda) nunca deja la entrada en negativo.
    respuesta.usage = ResponseUsage(
        input_tokens=100,
        input_tokens_details={"cached_tokens": 90, "cache_write_tokens": 50},
        output_tokens=1,
        output_tokens_details={"reasoning_tokens": 0},
        total_tokens=101,
    )
    uso = usage_from_response(respuesta, provider="openai", model="m")
    assert (uso.input_tokens, uso.cache_read_tokens, uso.cache_write_tokens) == (0, 90, 10)
