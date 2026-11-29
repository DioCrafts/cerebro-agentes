"""Native Google Gemini provider (`google-genai` SDK) with Explicit Context Caching.

Implements :class:`~asistente.nucleo.agent.providers.base.LLMProvider` and
:class:`~asistente.nucleo.agent.providers.base.Conversation` directly over the modern
``google.genai`` SDK (never ``google.generativeai`` or OpenAI compatibility shims):

* **Models**: defaults to ``gemini-4-neon`` (complex reasoning) and ``gemini-4-hydrogen`` (fast/small tier);
  strictly rejects deprecated ``gemini-1.5-*``, ``gemini-2.0-*``, and ``gemini-pro`` models.
* **Gemini 4 Thinking Config**: maps ``effort`` to uppercase ``ThinkingLevel`` (``LOW``, ``MEDIUM``, ``HIGH``,
  ``XHIGH`` — clamping ``XHIGH`` to ``HIGH`` on ``gemini-4-argon`` and ``gemini-4-carbon``) and never sends
  ``thinking_budget``, ``MINIMAL``, ``temperature``, ``top_p``, or ``top_k`` to Gemini 4 models.
* **Explicit Context Caching (:class:`GestorCacheContextoGemini`)**: hashes ``(model, system, tools, prefix)``
  with SHA-256 and creates/reuses ``client.caches.create(...)`` handles with configurable TTL when a prompt
  prefix (such as long legal titles or ``ArbolDocumental`` sections) reaches ``min_cache_tokens``.
"""

from __future__ import annotations

import base64
from collections.abc import Callable, Sequence
from dataclasses import dataclass
import hashlib
import json
import logging
import os
import threading
import time
from typing import Any
from uuid import uuid4

from asistente.nucleo.agent.providers.base import (
    Attachment,
    Conversation,
    ModelTurn,
    ProviderError,
    StopReason,
    TextCallback,
    ToolCall,
    ToolResult,
    ToolSpec,
    Usage,
    UsageCallback,
    estimar_tokens,
    normalize_history,
    report_usage,
    schema_in_prompt,
    token_count,
)
from asistente.plataforma import settings

logger = logging.getLogger(__name__)

MODELOS_PROHIBIDOS_PREFIJOS = (
    "gemini-1.5-",
    "gemini-2.0-",
)
MODELOS_PROHIBIDOS_EXACTOS = frozenset(
    {
        "gemini-pro",
        "gemini-1.5-flash",
        "gemini-1.5-pro",
        "gemini-2.0-flash",
        "gemini-2.0-pro",
        "gemini-2.0-flash-thinking",
    }
)

MODELOS_GEMINI_4 = (
    "gemini-4-neon",
    "gemini-4-hydrogen",
    "gemini-4-carbon",
    "gemini-4-argon",
)
MODELOS_SOPORTAN_XHIGH = frozenset({"gemini-4-neon", "gemini-4-hydrogen"})

CACHE_MIN_TOKENS_GEMINI = 4096

_RESTRICCIONES_ESQUEMA_IGNORADAS = frozenset(
    {
        "$schema",
        "$id",
        "$comment",
        "examples",
        "deprecated",
        "readOnly",
        "writeOnly",
        "additionalProperties",
        "default",
    }
)


def validar_modelo_gemini(model: str) -> str:
    """Validate ``model`` against active Gemini model policy, rejecting deprecated 1.5/2.0 models."""
    limpio = (model or "").strip()
    if not limpio:
        return "gemini-4-neon"
    bajo = limpio.lower()
    if bajo in MODELOS_PROHIBIDOS_EXACTOS or bajo.startswith(MODELOS_PROHIBIDOS_PREFIJOS):
        raise ValueError(
            f"Modelo Gemini obsoleto y prohibido: {limpio!r}. "
            "Usa 'gemini-4-neon', 'gemini-4-hydrogen', 'gemini-4-carbon' o 'gemini-4-argon'."
        )
    return limpio


def resolver_thinking_level(model: str, effort: str | None) -> str | None:
    """Resolve uppercase ``ThinkingLevel`` for Gemini 3/4 models while respecting model constraints."""
    modelo_bajo = model.lower()
    es_gemini_4 = modelo_bajo.startswith(MODELOS_GEMINI_4)
    es_gemini_3 = modelo_bajo.startswith("gemini-3")
    if not (es_gemini_4 or es_gemini_3):
        return None
    if not effort:
        return None
    nivel = effort.strip().upper()
    if nivel in ("MAX", "XHIGH"):
        return "XHIGH" if modelo_bajo in MODELOS_SOPORTAN_XHIGH else "HIGH"
    if nivel in ("HIGH", "MEDIUM", "LOW"):
        return nivel
    if nivel == "MINIMAL":
        return "LOW" if es_gemini_4 else "MINIMAL"
    return "HIGH"


def limpiar_esquema_gemini(nodo: Any) -> Any:
    """Sanitize JSON Schema for Gemini ``response_schema`` / ``FunctionDeclaration.parameters``."""
    if isinstance(nodo, list):
        return [limpiar_esquema_gemini(x) for x in nodo]
    if not isinstance(nodo, dict):
        return nodo
    salida: dict[str, Any] = {}
    for clave, valor in nodo.items():
        if clave in _RESTRICCIONES_ESQUEMA_IGNORADAS:
            continue
        if clave == "properties" and isinstance(valor, dict):
            props = {k: limpiar_esquema_gemini(v) for k, v in valor.items()}
            if props:
                salida["properties"] = props
        elif clave in ("$defs", "definitions") and isinstance(valor, dict):
            continue
        elif clave == "items":
            salida["items"] = limpiar_esquema_gemini(valor)
        elif clave in ("anyOf", "oneOf") and isinstance(valor, list):
            ramas = [r for r in valor if isinstance(r, dict) and r.get("type") != "null"]
            if ramas:
                salida.update(limpiar_esquema_gemini(ramas[0]))
                salida["nullable"] = any(isinstance(r, dict) and r.get("type") == "null" for r in valor)
        elif clave == "type" and isinstance(valor, list):
            no_nulos = [t for t in valor if t != "null"]
            salida["type"] = (no_nulos[0] if no_nulos else "string").upper()
            if "null" in valor:
                salida["nullable"] = True
        elif clave == "type" and isinstance(valor, str):
            salida["type"] = valor.upper()
        else:
            salida[clave] = limpiar_esquema_gemini(valor)
    if salida.get("type") == "OBJECT" and not salida.get("properties"):
        salida["properties"] = {"resultado": {"type": "STRING"}}
    return salida


@dataclass(frozen=True)
class EntradaCacheGemini:
    clave_sha256: str
    nombre_remoto: str
    modelo: str
    tokens_estimados: int
    expira_epoch: float


class GestorCacheContextoGemini:
    """Explicit Context Cache manager (`client.caches.create`) keyed by SHA-256 prefix fingerprint."""

    def __init__(
        self,
        *,
        ttl_s: int = 3600,
        min_tokens: int = CACHE_MIN_TOKENS_GEMINI,
        reloj: Callable[[], float] = time.time,
    ) -> None:
        self.ttl_s = max(60, int(ttl_s))
        self.min_tokens = max(512, int(min_tokens))
        self._reloj = reloj
        self._entradas: dict[str, EntradaCacheGemini] = {}
        self._lock = threading.Lock()

    @staticmethod
    def huella_prefijo(
        *,
        model: str,
        system: str,
        tools: Sequence[ToolSpec],
        prefijo_contenido: Sequence[dict[str, Any]],
    ) -> str:
        payload = json.dumps(
            {
                "model": model,
                "system": system,
                "tools": [
                    {"name": t.name, "description": t.description, "schema": t.input_schema}
                    for t in tools
                ],
                "prefix": list(prefijo_contenido),
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def obtener_o_crear(
        self,
        *,
        client: Any,
        model: str,
        system: str,
        tools_wire: list[dict[str, Any]],
        tools_spec: Sequence[ToolSpec],
        prefijo_contenido: Sequence[dict[str, Any]],
    ) -> EntradaCacheGemini | None:
        """Return an active ``cached_content`` handle if the prefix reaches ``min_tokens``, else None."""
        texto_total = system + "\n" + json.dumps(list(prefijo_contenido), ensure_ascii=False)
        tokens_est = estimar_tokens(texto_total)
        if tokens_est < self.min_tokens or not prefijo_contenido:
            return None

        clave = self.huella_prefijo(
            model=model,
            system=system,
            tools=tools_spec,
            prefijo_contenido=prefijo_contenido,
        )
        ahora = self._reloj()
        with self._lock:
            actual = self._entradas.get(clave)
            if actual is not None and actual.expira_epoch > ahora + 15.0:
                return actual

        caches_api = getattr(client, "caches", None)
        if caches_api is None or not hasattr(caches_api, "create"):
            return None

        config_cache: dict[str, Any] = {
            "contents": list(prefijo_contenido),
            "ttl": f"{self.ttl_s}s",
        }
        if system:
            config_cache["system_instruction"] = system
        if tools_wire:
            config_cache["tools"] = tools_wire

        try:
            creado = caches_api.create(model=model, config=config_cache)
            nombre = str(getattr(creado, "name", "") or "")
            if not nombre:
                return None
            entrada = EntradaCacheGemini(
                clave_sha256=clave,
                nombre_remoto=nombre,
                modelo=model,
                tokens_estimados=tokens_est,
                expira_epoch=ahora + self.ttl_s,
            )
            with self._lock:
                self._entradas[clave] = entrada
            return entrada
        except Exception:
            logger.debug("Gemini explicit context cache unavailable for this call; continuing uncached", exc_info=True)
            return None


def construir_config_gemini(
    *,
    model: str,
    effort: str | None,
    system: str,
    tools_wire: list[dict[str, Any]] | None = None,
    response_schema: dict[str, Any] | None = None,
    cached_content_name: str | None = None,
) -> dict[str, Any]:
    """Build a Gemini 4-compliant ``GenerateContentConfig`` dictionary.

    Never sets ``temperature``, ``top_p``, ``top_k``, ``candidate_count`` or ``thinking_budget``
    on Gemini 4 models. When ``cached_content_name`` is active, ``system_instruction`` and ``tools``
    are already part of the cached resource and omitted from per-step config.
    """
    config: dict[str, Any] = {}
    if cached_content_name:
        config["cached_content"] = cached_content_name
    else:
        if system:
            config["system_instruction"] = system
        if tools_wire:
            config["tools"] = tools_wire

    nivel = resolver_thinking_level(model, effort)
    if nivel is not None:
        config["thinking_config"] = {"thinking_level": nivel}

    if response_schema is not None:
        config["response_mime_type"] = "application/json"
        config["response_schema"] = limpiar_esquema_gemini(response_schema)

    return config


def _partes_adjuntos(attachments: Sequence[Attachment] | None) -> list[dict[str, Any]]:
    partes: list[dict[str, Any]] = []
    for adj in attachments or ():
        partes.append(
            {
                "inline_data": {
                    "mime_type": adj.media_type,
                    "data": base64.b64encode(adj.data).decode("ascii"),
                }
            }
        )
    return partes


def _herramientas_wire(tools: Sequence[ToolSpec]) -> list[dict[str, Any]]:
    if not tools:
        return []
    declaraciones: list[dict[str, Any]] = []
    for spec in tools:
        declaraciones.append(
            {
                "name": spec.name,
                "description": spec.description,
                "parameters": limpiar_esquema_gemini(spec.input_schema),
            }
        )
    return [{"function_declarations": declaraciones}]


def _extraer_uso_gemini(
    provider_name: str,
    model: str,
    respuesta: Any,
    *,
    escribio_cache: int = 0,
) -> tuple[Usage | None, dict[str, int]]:
    meta = getattr(respuesta, "usage_metadata", None)
    if meta is None:
        return None, {}
    prompt_total = token_count(meta, "prompt_token_count")
    cacheados = token_count(meta, "cached_content_token_count")
    candidatos = token_count(meta, "candidates_token_count")
    pensamiento = token_count(meta, "thoughts_token_count")
    entrada_no_cacheada = max(0, prompt_total - cacheados)
    salida_total = candidatos + pensamiento
    usage = Usage(
        provider=provider_name,
        model=model,
        input_tokens=entrada_no_cacheada,
        output_tokens=salida_total,
        cache_read_tokens=cacheados,
        cache_write_tokens=escribio_cache,
    )
    resumen = {
        "input_tokens": entrada_no_cacheada,
        "output_tokens": salida_total,
        "cache_read_tokens": cacheados,
        "cache_write_tokens": escribio_cache,
    }
    return usage, resumen


def _traducir_error_gemini(exc: Exception) -> ProviderError:
    mensaje = f"{type(exc).__name__}: {exc}"
    codigo = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    bajo = mensaje.lower()
    retryable = codigo in (408, 429, 500, 502, 503, 504) or any(
        s in bajo for s in ("resource_exhausted", "429", "503", "unavailable", "deadline", "timeout")
    )
    return ProviderError(f"Error en proveedor Gemini ({mensaje})", retryable=retryable)


class GeminiConversation(Conversation):
    """Stateful native multi-turn conversation preserving Gemini ``Content`` and ``function_call`` parts."""

    def __init__(
        self,
        *,
        provider: GeminiProvider,
        system: str,
        tools: list[ToolSpec],
        history: list[dict[str, str]],
        user_message: str,
    ) -> None:
        self._provider = provider
        self._system = system
        self._tools = list(tools)
        self._tools_wire = _herramientas_wire(self._tools)
        self._contents: list[dict[str, Any]] = []
        self._call_names_by_id: dict[str, str] = {}

        for item in normalize_history(history):
            rol = "user" if item["role"] == "user" else "model"
            self._contents.append({"role": rol, "parts": [{"text": item["content"]}]})
        self._contents.append({"role": "user", "parts": [{"text": user_message}]})

    def add_user_message(self, text: str) -> None:
        self._contents.append({"role": "user", "parts": [{"text": text}]})

    def add_tool_results(self, results: list[ToolResult]) -> None:
        partes: list[dict[str, Any]] = []
        for res in results:
            nombre = self._call_names_by_id.get(res.call_id, res.call_id)
            payload: dict[str, Any]
            if res.is_error:
                payload = {"error": res.content}
            else:
                try:
                    parsed = json.loads(res.content)
                    payload = parsed if isinstance(parsed, dict) else {"result": parsed}
                except (ValueError, TypeError):
                    payload = {"result": res.content}
            partes.append(
                {
                    "function_response": {
                        "id": res.call_id,
                        "name": nombre,
                        "response": payload,
                    }
                }
            )
        self._contents.append({"role": "user", "parts": partes})

    def step(self, *, allow_tools: bool = True, on_text: TextCallback | None = None) -> ModelTurn:
        client = self._provider._asegurar_cliente()
        tools_activas = self._tools_wire if (allow_tools and self._tools_wire) else []

        entrada_cache: EntradaCacheGemini | None = None
        contents_envio = self._contents
        if len(self._contents) >= 2 and allow_tools:
            prefijo = self._contents[:-1]
            entrada_cache = self._provider.gestor_cache.obtener_o_crear(
                client=client,
                model=self._provider.model,
                system=self._system,
                tools_wire=tools_activas,
                tools_spec=self._tools if allow_tools else (),
                prefijo_contenido=prefijo,
            )
            if entrada_cache is not None:
                contents_envio = [self._contents[-1]]

        config = construir_config_gemini(
            model=self._provider.model,
            effort=self._provider.effort,
            system=self._system,
            tools_wire=tools_activas or None,
            cached_content_name=entrada_cache.nombre_remoto if entrada_cache else None,
        )

        try:
            if on_text is not None and hasattr(client.models, "generate_content_stream"):
                stream = client.models.generate_content_stream(
                    model=self._provider.model,
                    contents=contents_envio,
                    config=config,
                )
                fragmentos_texto: list[str] = []
                ultimo_chunk: Any = None
                partes_modelo: list[dict[str, Any]] = []
                llamadas: list[ToolCall] = []
                for chunk in stream:
                    ultimo_chunk = chunk
                    partes_chunk, texto_chunk, llamadas_chunk = _extraer_partes_turno(chunk)
                    if texto_chunk:
                        fragmentos_texto.append(texto_chunk)
                        on_text(texto_chunk)
                    partes_modelo.extend(partes_chunk)
                    llamadas.extend(llamadas_chunk)
                texto_final = "".join(fragmentos_texto)
                respuesta_final = ultimo_chunk
            else:
                respuesta_final = client.models.generate_content(
                    model=self._provider.model,
                    contents=contents_envio,
                    config=config,
                )
                partes_modelo, texto_final, llamadas = _extraer_partes_turno(respuesta_final)
                if on_text is not None and texto_final:
                    on_text(texto_final)
        except ProviderError:
            raise
        except Exception as exc:
            raise _traducir_error_gemini(exc) from exc

        for llamada in llamadas:
            self._call_names_by_id[llamada.id] = llamada.name

        if partes_modelo:
            self._contents.append({"role": "model", "parts": partes_modelo})
        elif texto_final:
            self._contents.append({"role": "model", "parts": [{"text": texto_final}]})

        stop_reason = _razon_parada(respuesta_final, tiene_herramientas=bool(llamadas))
        usage_obj, resumen_uso = _extraer_uso_gemini(
            self._provider.name,
            self._provider.model,
            respuesta_final,
        )
        report_usage(self._provider, lambda: usage_obj)

        return ModelTurn(
            text=texto_final,
            tool_calls=llamadas,
            stop_reason=stop_reason,
            usage=resumen_uso,
        )


def _extraer_partes_turno(respuesta: Any) -> tuple[list[dict[str, Any]], str, list[ToolCall]]:
    """Extract replayable wire parts, visible text, and ``ToolCall`` items from a ``GenerateContentResponse``."""
    partes_wire: list[dict[str, Any]] = []
    textos: list[str] = []
    llamadas: list[ToolCall] = []

    candidatos = getattr(respuesta, "candidates", None) or ()
    if candidatos:
        contenido = getattr(candidatos[0], "content", None)
        partes = getattr(contenido, "parts", None) or ()
        for parte in partes:
            es_pensamiento = bool(getattr(parte, "thought", False))
            firma = getattr(parte, "thought_signature", None)
            texto_parte = getattr(parte, "text", None)
            fc = getattr(parte, "function_call", None)

            if es_pensamiento:
                wire_thought: dict[str, Any] = {"thought": True}
                if isinstance(texto_parte, str):
                    wire_thought["text"] = texto_parte
                if firma is not None:
                    wire_thought["thought_signature"] = firma
                partes_wire.append(wire_thought)
                continue

            if fc is not None:
                call_id = str(getattr(fc, "id", "") or f"gcall_{uuid4().hex[:12]}")
                nombre = str(getattr(fc, "name", "") or "")
                raw_args = getattr(fc, "args", None)
                err: str | None = None
                if raw_args is None:
                    args_dict: dict[str, Any] = {}
                elif isinstance(raw_args, dict):
                    args_dict = dict(raw_args)
                elif hasattr(raw_args, "items"):
                    args_dict = dict(raw_args.items())
                else:
                    err = f"Argumentos de función no son un objeto: {raw_args!r}"
                    args_dict = {}
                wire_fc: dict[str, Any] = {
                    "function_call": {
                        "id": call_id,
                        "name": nombre,
                        "args": args_dict,
                    }
                }
                if firma is not None:
                    wire_fc["thought_signature"] = firma
                partes_wire.append(wire_fc)
                llamadas.append(ToolCall(id=call_id, name=nombre, arguments=args_dict, arguments_error=err))
                continue

            if isinstance(texto_parte, str) and texto_parte:
                textos.append(texto_parte)
                wire_txt: dict[str, Any] = {"text": texto_parte}
                if firma is not None:
                    wire_txt["thought_signature"] = firma
                partes_wire.append(wire_txt)

    if not textos and not llamadas:
        texto_directo = getattr(respuesta, "text", None)
        if isinstance(texto_directo, str) and texto_directo:
            textos.append(texto_directo)
            partes_wire.append({"text": texto_directo})

    return partes_wire, "".join(textos), llamadas


def _razon_parada(respuesta: Any, *, tiene_herramientas: bool) -> StopReason:
    if tiene_herramientas:
        return "tool_use"
    candidatos = getattr(respuesta, "candidates", None) or ()
    if candidatos:
        finish = str(getattr(candidatos[0], "finish_reason", "") or "").upper()
        if "MAX_TOKENS" in finish:
            return "max_tokens"
        if any(tag in finish for tag in ("SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED")):
            return "refusal"
    return "end"


class GeminiProvider:
    """Native Google Gemini provider implementing :class:`LLMProvider`."""

    name: str = "gemini"

    def __init__(
        self,
        *,
        model: str | None = None,
        effort: str | None = None,
        api_key: str | None = None,
        cache_ttl_s: int | None = None,
        min_cache_tokens: int = CACHE_MIN_TOKENS_GEMINI,
        client: Any | None = None,
        gestor_cache: GestorCacheContextoGemini | None = None,
        on_usage: UsageCallback | None = None,
    ) -> None:
        self.model = validar_modelo_gemini(model or getattr(settings, "GEMINI_MODEL", "gemini-4-neon"))
        self.effort = (effort or getattr(settings, "GEMINI_THINKING_LEVEL", "HIGH") or "HIGH").strip().lower()
        self._api_key = api_key
        self._client = client
        self._client_lock = threading.Lock()
        ttl = cache_ttl_s if cache_ttl_s is not None else int(getattr(settings, "GEMINI_CACHE_TTL_S", 3600) or 3600)
        self.gestor_cache = gestor_cache or GestorCacheContextoGemini(ttl_s=ttl, min_tokens=min_cache_tokens)
        self.on_usage = on_usage

    def _asegurar_cliente(self) -> Any:
        if self._client is not None:
            return self._client
        with self._client_lock:
            if self._client is not None:
                return self._client
            clave = (
                self._api_key
                or os.environ.get("GEMINI_API_KEY", "").strip()
                or os.environ.get("GOOGLE_API_KEY", "").strip()
            )
            if not clave:
                raise ProviderError(
                    "Falta GEMINI_API_KEY en el entorno del servidor para usar el proveedor nativo Gemini.",
                    retryable=False,
                )
            try:
                from google import genai
                from google.genai import types
            except ImportError as exc:
                raise ProviderError(
                    "El paquete oficial 'google-genai' no está instalado en este entorno Python.",
                    retryable=False,
                ) from exc

            self._client = genai.Client(
                api_key=clave,
                http_options=types.HttpOptions(headers={"User-Agent": "aistudio-build"}),
            )
            return self._client

    def con_modelo(self, model: str, *, effort: str | None = None) -> GeminiProvider:
        """Return a sibling ``GeminiProvider`` sharing the underlying SDK client and context cache."""
        return GeminiProvider(
            model=model,
            effort=effort if effort is not None else self.effort,
            api_key=self._api_key,
            client=self._client,
            gestor_cache=self.gestor_cache,
            on_usage=self.on_usage,
        )

    def start(
        self,
        *,
        system: str,
        tools: list[ToolSpec],
        history: list[dict[str, str]],
        user_message: str,
    ) -> Conversation:
        return GeminiConversation(
            provider=self,
            system=system,
            tools=tools,
            history=history,
            user_message=user_message,
        )

    def complete_json(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any],
        schema_name: str,
        attachments: Sequence[Attachment] | None = None,
    ) -> dict[str, Any]:
        client = self._asegurar_cliente()
        partes = [*_partes_adjuntos(attachments), {"text": user}]
        contents = [{"role": "user", "parts": partes}]

        entrada_cache: EntradaCacheGemini | None = None
        if estimar_tokens(system) >= self.gestor_cache.min_tokens and not attachments:
            entrada_cache = self.gestor_cache.obtener_o_crear(
                client=client,
                model=self.model,
                system=system,
                tools_wire=[],
                tools_spec=(),
                prefijo_contenido=[{"role": "user", "parts": [{"text": "Contexto base cacheado."}]}],
            )

        sistema_efectivo = system if schema else schema_in_prompt(system, schema)
        config = construir_config_gemini(
            model=self.model,
            effort=self.effort,
            system=sistema_efectivo,
            response_schema=schema if schema else None,
            cached_content_name=entrada_cache.nombre_remoto if entrada_cache else None,
        )

        try:
            respuesta = client.models.generate_content(
                model=self.model,
                contents=contents,
                config=config,
            )
        except ProviderError:
            raise
        except Exception as exc:
            raise _traducir_error_gemini(exc) from exc

        usage_obj, _ = _extraer_uso_gemini(self.name, self.model, respuesta)
        report_usage(self, lambda: usage_obj)

        _, texto, _ = _extraer_partes_turno(respuesta)
        limpio = (texto or "").strip()
        if limpio.startswith("```"):
            lineas = limpio.splitlines()
            if lineas and lineas[0].startswith("```"):
                lineas = lineas[1:]
            if lineas and lineas[-1].strip() == "```":
                lineas = lineas[:-1]
            limpio = "\n".join(lineas).strip()
        if not limpio:
            raise ProviderError(
                f"Gemini devolvió una respuesta vacía para el esquema {schema_name!r}.",
                salida_invalida=True,
            )
        try:
            datos = json.loads(limpio)
        except json.JSONDecodeError as exc:
            raise ProviderError(
                f"Gemini no devolvió JSON válido para {schema_name!r}: {exc}",
                salida_invalida=True,
            ) from exc
        if not isinstance(datos, dict):
            raise ProviderError(
                f"Gemini devolvió {type(datos).__name__} en lugar de un objeto JSON para {schema_name!r}.",
                salida_invalida=True,
            )
        return datos


__all__ = [
    "CACHE_MIN_TOKENS_GEMINI",
    "EntradaCacheGemini",
    "GeminiConversation",
    "GeminiProvider",
    "GestorCacheContextoGemini",
    "MODELOS_GEMINI_4",
    "MODELOS_SOPORTAN_XHIGH",
    "construir_config_gemini",
    "limpiar_esquema_gemini",
    "resolver_thinking_level",
    "validar_modelo_gemini",
]
