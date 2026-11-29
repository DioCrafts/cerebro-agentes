"""Claude provider (default) — official ``anthropic`` SDK, Messages API."""

from __future__ import annotations

import base64
from collections.abc import Sequence
import json
import re
from typing import Any

from asistente.nucleo.agent.providers.base import (
    Attachment,
    EstadoLote,
    ModelTurn,
    ProviderError,
    ResultadoLote,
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

# Output ceiling: the model's own maximum. Every call is streamed (``_create`` and ``_stream``), so the HTTP timeout
# does not bound the length of an answer, and batch requests (``peticion_json``) have no client waiting on them.
# Adaptive thinking counts against ``max_tokens``, and it grows with what the model has to read: with a whole law
# title in context (``agent/lectura_completa.py``) a careful step can think for tens of thousands of tokens. A
# ceiling below that cuts the step before its answer and the retry pays for the same thinking again; a ceiling is
# not billed, only what the model writes. The current family (Claude 5, Opus 4.6 and later, Sonnet 4.6) writes up
# to 128K tokens; older models, 64K.
_SALIDA_128K = (
    "claude-opus-5",
    "claude-sonnet-5",
    "claude-haiku-5",
    "claude-fable-5",
    "claude-mythos-5",
    "claude-opus-4-6",
    "claude-opus-4-7",
    "claude-opus-4-8",
    "claude-sonnet-4-6",
)


def max_tokens_de(model: str) -> int:
    """The ``max_tokens`` every request to ``model`` carries: the most that model can write in one answer."""
    return 128_000 if model.startswith(_SALIDA_128K) else 64_000


# HTTP retries of the SDK on a failed call: each one may wait up to the timeout again.
_REINTENTOS = 1


def limites_cliente() -> tuple[float, int]:
    """(timeout per attempt in seconds, retries) of the HTTP client: every attempt together stays under the brain's
    per-encargo deadline (``CEREBRO_TIMEOUT_ENCARGO_S``), so a hung call is cut before its encargo is abandoned
    (and keeps spending in the background). ``ANTHROPIC_TIMEOUT_S`` overrides the per-attempt timeout."""
    from asistente.plataforma import settings

    explicito = str(getattr(settings, "ANTHROPIC_TIMEOUT_S", "") or "").strip()
    if explicito:
        return float(explicito), _REINTENTOS
    encargo = float(getattr(settings, "CEREBRO_TIMEOUT_ENCARGO_S", 180) or 180)
    return max(10.0, encargo / (_REINTENTOS + 1) - 5.0), _REINTENTOS


# Models whose safety classifiers can decline a request with
# ``stop_reason="refusal"``; for these we opt into the server-side fallback so a
# false positive on a tax question is re-run on another model inside the same
# call instead of surfacing as a dead end.
_FALLBACK_MODEL_PREFIXES = ("claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-fable-5-2")
_FALLBACK_BETA = "server-side-fallback-2026-07-01"

# Prompt caching, as Anthropic documents it (prompt caching reference, read on 2026-11-29):
#
# * at most four ``cache_control`` breakpoints per request, and top-level automatic caching takes one of them;
# * a breakpoint on a prefix shorter than the model's minimum (512 tokens on the current family; up to 4096 on Opus
#   4.6 and Haiku 4.5) is silently ignored: no error, no entry;
# * each breakpoint looks back at most 20 positions for an earlier entry, so a turn that appends more than that
#   misses the previous one unless a breakpoint lands closer;
# * an entry with the 1-hour TTL must come before any 5-minute one (every marker here uses the same TTL).
#
# Below this many tokens a prefix is not worth a breakpoint (the minimum of the current models).
_CACHE_MIN_TOKENS = 512
# A block of the conversation this long (a law title read whole, a page of search results, a specialist's report)
# gets an explicit breakpoint of its own, not only the automatic one at the end of the request.
_BLOQUE_ESTABLE_TOKENS = 2048
_MAX_PUNTOS_DE_CORTE = 4
CACHE_TTLS = ("5m", "1h")

# What ``output_config.format`` takes of JSON Schema, from Anthropic's documentation of structured outputs
# ("JSON Schema limitations", read on 2026-11-28). A schema with anything else gets a 400.
#
# Constraints the grammar does not enforce: numerical, on the length of a string, and on an array beyond
# ``minItems`` 0 or 1 (handled apart). They can go, because the caller checks the answer against its full schema.
_RESTRICCIONES_NO_ADMITIDAS = frozenset(
    {
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "multipleOf",
        "minLength",
        "maxLength",
        "maxItems",
        "uniqueItems",
    }
)
# Keywords that say nothing about the shape of the answer.
_ANOTACIONES = frozenset({"$schema", "$id", "$comment", "examples", "deprecated", "readOnly", "writeOnly"})
# Keywords sent as they are (``default``, ``enum`` and ``const`` hold data, not schemas: nothing inside is touched).
_TAL_CUAL = frozenset({"type", "required", "enum", "const", "default", "description", "title", "pattern", "$ref"})
_FORMATOS_ADMITIDOS = frozenset(
    {"date-time", "time", "date", "duration", "email", "hostname", "uri", "ipv4", "ipv6", "uuid"}
)


class _NoExpresableError(ValueError):
    """The schema asks for something the structured-output grammar cannot produce."""


def _es_objeto(nodo: dict[str, Any]) -> bool:
    tipo = nodo.get("type")
    return tipo == "object" or (isinstance(tipo, list) and "object" in tipo) or "properties" in nodo


def _adaptar(nodo: Any) -> dict[str, Any]:
    if not isinstance(nodo, dict):
        raise _NoExpresableError("esquema booleano")
    if "oneOf" in nodo and "anyOf" in nodo:
        raise _NoExpresableError("oneOf junto a anyOf")
    salida: dict[str, Any] = {}
    for clave, valor in nodo.items():
        if clave in _RESTRICCIONES_NO_ADMITIDAS or clave in _ANOTACIONES:
            continue
        if clave in _TAL_CUAL:
            salida[clave] = valor
        elif clave == "minItems":
            if valor in (0, 1):
                salida[clave] = valor
        elif clave == "format":
            if valor in _FORMATOS_ADMITIDOS:
                salida[clave] = valor
        elif clave in ("properties", "$defs", "definitions"):
            salida[clave] = {nombre: _adaptar(sub) for nombre, sub in valor.items()}
        elif clave == "items":
            salida[clave] = _adaptar(valor)
        elif clave in ("anyOf", "allOf", "oneOf"):
            # ``oneOf`` is not accepted and the documentation says to send ``anyOf`` in its place.
            salida["anyOf" if clave == "oneOf" else clave] = [_adaptar(sub) for sub in valor]
        elif clave == "additionalProperties":
            if valor is not False:
                raise _NoExpresableError("objeto con claves libres")
        else:
            # ``not``, ``if``/``then``, ``patternProperties``, ``prefixItems``…: they change which answers are valid
            # and the grammar has no equivalent.
            raise _NoExpresableError(clave)
    if _es_objeto(nodo):
        if not nodo.get("properties") and nodo.get("additionalProperties") is not False:
            raise _NoExpresableError("objeto sin propiedades declaradas")
        salida["additionalProperties"] = False
    elif not salida.keys() & {"type", "enum", "const", "anyOf", "allOf", "$ref"}:
        raise _NoExpresableError("esquema sin tipo")
    return salida


def esquema_para_claude(schema: dict[str, Any]) -> dict[str, Any] | None:
    """``schema`` as ``output_config.format`` accepts it, or None when structured output cannot express it.

    A copy without the constraints the API rejects (``maxItems``, ``maxLength``, ``minimum``…, an unsupported
    ``format``, ``minItems`` above 1) and with every object closed (``additionalProperties: false``), which the API
    demands. The answer loses nothing by it: ``enrutado.fallo_de_esquema`` and each caller's own gate still check
    it against the full schema.

    None for a schema with an object whose keys are not declared (``{"type": "object"}``, or one that allows
    additional properties), with a value of any type, or with a keyword the grammar has no equivalent for. Closing
    such an object would be accepted, and then the model could only answer ``{}`` for it; the caller sends those
    schemas in the prompt instead (``_json_kwargs``).
    """
    try:
        return _adaptar(schema)
    except _NoExpresableError:
        return None


_STOP_REASONS: dict[str, StopReason] = {
    "end_turn": "end",
    "stop_sequence": "end",
    "pause_turn": "end",
    "tool_use": "tool_use",
    "max_tokens": "max_tokens",
    "refusal": "refusal",
}


def _usage_dict(usage: Any) -> dict[str, int]:
    out: dict[str, int] = {}
    for key in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
        value = getattr(usage, key, None)
        if isinstance(value, int):
            out[key] = value
    return out


def usage_from_response(response: Any, *, provider: str, model: str, batch: bool = False) -> Usage | None:
    """Billed tokens of a Messages response; None when it carries no usage.

    The model is the one that served the request (``response.model``), which
    differs from the configured one after a refusal fallback.
    """
    usage = getattr(response, "usage", None)
    if usage is None:
        return None
    served = getattr(response, "model", None)
    escritos = token_count(usage, "cache_creation_input_tokens")
    return Usage(
        provider=provider,
        model=served if isinstance(served, str) and served else model,
        input_tokens=token_count(usage, "input_tokens"),
        output_tokens=token_count(usage, "output_tokens"),
        cache_read_tokens=token_count(usage, "cache_read_input_tokens"),
        cache_write_tokens=escritos,
        # The breakdown by TTL; never more than the total it breaks down.
        cache_write_1h_tokens=min(
            token_count(getattr(usage, "cache_creation", None), "ephemeral_1h_input_tokens"), escritos
        ),
        batch=batch,
    )


def _wrap_errors(exc: Exception) -> ProviderError:
    import anthropic

    if isinstance(exc, anthropic.RateLimitError):
        return ProviderError(f"Claude: límite de peticiones alcanzado ({exc})", retryable=True)
    if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return ProviderError(f"Claude: credenciales no válidas o sin permiso ({exc})")
    if isinstance(exc, anthropic.NotFoundError):
        return ProviderError(f"Claude: modelo o endpoint no encontrado ({exc})")
    if isinstance(exc, anthropic.APIStatusError):
        return ProviderError(f"Claude: error {exc.status_code} ({exc})", retryable=exc.status_code >= 500)
    if isinstance(exc, anthropic.APIConnectionError):
        return ProviderError(f"Claude: error de red ({exc})", retryable=True)
    return ProviderError(f"Claude: {exc}")


# --------------------------------------------------------------------------------------------------------------
# Cache breakpoints
# --------------------------------------------------------------------------------------------------------------


def _tokens_de_bloque(bloque: Any) -> int:
    """Estimated size of a user-side content block (a string, or a block as a dict)."""
    if isinstance(bloque, str):
        return estimar_tokens(bloque)
    if not isinstance(bloque, dict):
        return 0
    tipo = bloque.get("type")
    if tipo == "text":
        return estimar_tokens(str(bloque.get("text") or ""))
    if tipo == "tool_result":
        contenido = bloque.get("content")
        if isinstance(contenido, list):
            return sum(_tokens_de_bloque(parte) for parte in contenido)
        return estimar_tokens(contenido) if isinstance(contenido, str) else 0
    if tipo == "document":
        # A PDF page runs from 1,500 to 3,000 tokens (its text plus its image): any document is a stable block.
        return _BLOQUE_ESTABLE_TOKENS
    return 0


def marcar_bloques_estables(
    messages: list[dict[str, Any]], *, libres: int, marca: dict[str, str]
) -> list[dict[str, Any]]:
    """``messages`` with an explicit breakpoint on each of the last ``libres`` long user-side blocks.

    A long block (a law title read whole, a page of search results, the specialists' reports handed to the
    synthesis) is what the rest of the conversation keeps re-sending. The automatic breakpoint at the end of the
    request already caches it, but only while every later request finds the previous entry within its 20-position
    lookback; a breakpoint on the block itself is an exact read point that survives whatever comes after it. The
    most recent ones are marked because each entry covers everything before it as well.

    The last block of the request is never marked: the automatic breakpoint sits there already. A copy is returned
    and the history is not touched, so the markers move with each request and never pile up past the API's limit
    (where a marker sits is not part of the cached prefix: moving one invalidates nothing).
    """
    if libres <= 0 or not messages:
        return messages
    candidatos: list[tuple[int, int]] = []
    ultimo = len(messages) - 1
    for i, mensaje in enumerate(messages):
        if mensaje.get("role") != "user":
            continue
        contenido = mensaje.get("content")
        bloques = [contenido] if isinstance(contenido, str) else list(contenido or [])
        for j, bloque in enumerate(bloques):
            if i == ultimo and j == len(bloques) - 1:
                continue
            if _tokens_de_bloque(bloque) >= _BLOQUE_ESTABLE_TOKENS:
                candidatos.append((i, j))
    elegidos = candidatos[-libres:]
    if not elegidos:
        return messages
    salida = list(messages)
    for i, j in elegidos:
        contenido = salida[i]["content"]
        bloques: list[Any] = [{"type": "text", "text": contenido}] if isinstance(contenido, str) else list(contenido)
        bloques[j] = {**bloques[j], "cache_control": marca}
        salida[i] = {**salida[i], "content": bloques}
    return salida


# --------------------------------------------------------------------------------------------------------------
# Replaying a turn after a refusal fallback
# --------------------------------------------------------------------------------------------------------------

# Server-side tool calls: replayed from before a fallback boundary only together with their result.
_USOS_DE_SERVIDOR = frozenset({"server_tool_use", "mcp_tool_use"})


def _tipo(bloque: Any) -> str:
    return str(getattr(bloque, "type", None) or (bloque.get("type") if isinstance(bloque, dict) else "") or "")


def _campo(bloque: Any, nombre: str) -> Any:
    return getattr(bloque, nombre, None) if not isinstance(bloque, dict) else bloque.get(nombre)


def tras_el_fallback(content: Sequence[Any]) -> tuple[list[Any], int]:
    """(the blocks to replay in the history, where the serving model's own output starts).

    When a model declines halfway and the server-side fallback hands the turn to another one, ``content`` holds
    the declined partial, a ``fallback`` block, and what the next model wrote. Anthropic's reference says how to
    echo that turn back: before the last ``fallback`` block, drop ``thinking``, ``redacted_thinking`` and
    ``tool_use`` blocks, any server tool call without its result, and any other model-internal block; keep text,
    the paired server tool blocks and the ``fallback`` block itself, exactly where it was. The dropped ``tool_use``
    blocks are calls of a model that stopped answering: they are never run and never answered.

    Without a ``fallback`` block, the content as it came and 0.
    """
    corte = max((i for i, bloque in enumerate(content) if _tipo(bloque) == "fallback"), default=-1)
    if corte < 0:
        return list(content), 0
    antes = content[:corte]
    respondidos = {_campo(b, "tool_use_id") for b in antes if _tipo(b).endswith("_tool_result")}
    pares = {_campo(b, "id") for b in antes if _tipo(b) in _USOS_DE_SERVIDOR and _campo(b, "id") in respondidos}
    conservados = [
        bloque
        for bloque in antes
        if _tipo(bloque) == "text"
        or (_tipo(bloque) in _USOS_DE_SERVIDOR and _campo(bloque, "id") in pares)
        or (_tipo(bloque).endswith("_tool_result") and _campo(bloque, "tool_use_id") in pares)
    ]
    return [*conservados, *content[corte:]], len(conservados) + 1


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        *,
        model: str,
        effort: str = "high",
        client: Any | None = None,
        refusal_fallback: bool = True,
        cache_ttl: str = "5m",
    ) -> None:
        if cache_ttl not in CACHE_TTLS:
            raise ValueError(f"LLM_CACHE_TTL debe ser uno de {', '.join(CACHE_TTLS)}, no {cache_ttl!r}.")
        self.model = model
        self.effort = effort
        self.cache_ttl = cache_ttl
        self._client = client
        self._fallback_pedido = refusal_fallback
        self._refusal_fallback = refusal_fallback and model.startswith(_FALLBACK_MODEL_PREFIXES)
        # Sibling providers on other models (routing by purpose) share this one's client.
        self._padre: AnthropicProvider | None = None
        self._variantes: dict[tuple[str, str], AnthropicProvider] = {}
        # Called with the token usage of every API call (see ops/consumo.py).
        self.on_usage: UsageCallback | None = None

    def con_modelo(self, model: str, *, effort: str | None = None) -> AnthropicProvider:
        """The same provider on another model (and effort), sharing the HTTP client.

        Used by the routing table (``agent/enrutado.py``). Returns ``self`` when nothing
        changes; the variants are cached, so a purpose always gets the same object.
        """
        effort = effort or self.effort
        if model == self.model and effort == self.effort:
            return self
        raiz = self._padre or self
        if model == raiz.model and effort == raiz.effort:
            return raiz
        clave = (model, effort)
        variante = raiz._variantes.get(clave)
        if variante is None:
            variante = AnthropicProvider(
                model=model,
                effort=effort,
                client=raiz._client,
                refusal_fallback=raiz._fallback_pedido,
                cache_ttl=raiz.cache_ttl,
            )
            variante._padre = raiz
            raiz._variantes[clave] = variante
        return variante

    def _report(self, response: Any) -> Any:
        report_usage(self, lambda: usage_from_response(response, provider=self.name, model=self.model))
        return response

    def _ensure_client(self) -> Any:
        if self._client is None:
            if self._padre is not None:
                self._client = self._padre._ensure_client()
            else:
                import anthropic

                # Zero-arg: resolves ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN / an
                # `ant auth login` profile, in that order.
                timeout_s, reintentos = limites_cliente()
                self._client = anthropic.Anthropic(timeout=timeout_s, max_retries=reintentos)
        return self._client

    def _cache_control(self) -> dict[str, str]:
        # The 5-minute TTL is the API's default: sent without ``ttl``.
        return {"type": "ephemeral", "ttl": "1h"} if self.cache_ttl == "1h" else {"type": "ephemeral"}

    def _system(self, system: str, tools: Sequence[dict[str, Any]] = ()) -> str | list[dict[str, Any]]:
        """The system prompt, with an explicit cache breakpoint when tools + system are long enough to cache.

        The breakpoint on the (last) system block caches tools + system together, which
        is the long stable prefix of every request: the agent's and the specialists'
        instructions with the tool schemas, the recodificación rules and schema, the
        verifier's and the formats' instructions. It holds whatever happens later in
        ``messages``, and it is shared by independent requests with the same prefix.
        The tool schemas count: a short system prompt after a long list of tools is a long prefix.
        """
        prefijo = estimar_tokens(system) + estimar_tokens(json.dumps(list(tools), ensure_ascii=False) if tools else "")
        if prefijo < _CACHE_MIN_TOKENS:
            return system
        return [{"type": "text", "text": system, "cache_control": self._cache_control()}]

    def _params(self, kwargs: dict[str, Any], *, cache_automatica: bool = True) -> dict[str, Any]:
        """Request parameters with the output ceiling, adaptive thinking, effort and caching set."""
        output_config = {"effort": self.effort, **kwargs.pop("output_config", {})}
        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens_de(self.model),
            "thinking": {"type": "adaptive"},
            "output_config": output_config,
        }
        if cache_automatica:
            # Caches the growing prefix (tools → system → messages) so each
            # iteration of the tool loop re-reads the previous ones at the
            # cache-read price. Not for one-shot requests: there the automatic
            # breakpoint lands after the unique tail and only adds write cost.
            params["cache_control"] = self._cache_control()
        return {**params, **kwargs}

    def _create(self, *, cache_automatica: bool = True, **kwargs: Any) -> Any:
        """One Messages call whose text nobody watches, returning the final message.

        It is streamed anyway. A non-streamed answer sends no byte until the model has finished, and the HTTP
        client's read timeout (``limites_cliente``, 85 s per attempt by default) counts the whole silence: a long
        reasoning step on a large JSON was cut twice and its encargo died with no answer. Streamed, the events and
        the API's pings keep arriving while the model works, so the timeout only cuts a connection that really
        hangs. ``get_final_message`` gives the same message ``create`` would.
        """
        import anthropic

        client = self._ensure_client()
        params = self._params(kwargs, cache_automatica=cache_automatica)
        try:
            if self._refusal_fallback:
                manager = client.beta.messages.stream(betas=[_FALLBACK_BETA], fallbacks="default", **params)
            else:
                manager = client.messages.stream(**params)
            with manager as stream:
                return self._report(stream.get_final_message())
        except anthropic.APIError as exc:
            raise _wrap_errors(exc) from exc

    def _stream(self, on_text: TextCallback, **kwargs: Any) -> Any:
        """One streamed Messages call: forwards text chunks, returns the final message."""
        import anthropic

        client = self._ensure_client()
        params = self._params(kwargs)
        try:
            if self._refusal_fallback:
                manager = client.beta.messages.stream(betas=[_FALLBACK_BETA], fallbacks="default", **params)
            else:
                manager = client.messages.stream(**params)
            with manager as stream:
                for text in stream.text_stream:
                    on_text(text)
                # The final message accumulates the usage of the whole stream.
                return self._report(stream.get_final_message())
        except anthropic.APIError as exc:
            raise _wrap_errors(exc) from exc
        except ValueError as exc:
            # With eager input streaming the API no longer validates tool input;
            # the SDK raises ValueError from the iterator for JSON it cannot
            # parse at all. Nothing was appended to the history, so the caller
            # may simply retry the step.
            raise ProviderError(f"Claude emitió una llamada a herramienta ilegible ({exc})", retryable=True) from exc

    def start(
        self,
        *,
        system: str,
        tools: list[ToolSpec],
        history: list[dict[str, str]],
        user_message: str,
    ) -> AnthropicConversation:
        messages: list[dict[str, Any]] = [*normalize_history(history), {"role": "user", "content": user_message}]
        return AnthropicConversation(self, system=system, tools=tools, messages=messages)

    def _json_kwargs(
        self, *, system: str, user: str, schema: dict[str, Any], attachments: Sequence[Attachment] | None = None
    ) -> dict[str, Any]:
        content: str | list[dict[str, Any]] = user
        if attachments:
            # Claude reads PDFs (text and page images) and images natively; files go before the text.
            content = [
                {
                    "type": "document" if item.media_type == "application/pdf" else "image",
                    "source": {
                        "type": "base64",
                        "media_type": item.media_type,
                        "data": base64.standard_b64encode(item.data).decode("ascii"),
                    },
                }
                for item in attachments
            ]
            # The same scan is often read more than once (classified, then extracted, then asked again): a
            # breakpoint after the last file caches system + files, and only the question that follows changes.
            # A short image below the cacheable minimum just leaves the marker unused (the API ignores it).
            content[-1]["cache_control"] = self._cache_control()
            content.append({"type": "text", "text": user})
        messages = [{"role": "user", "content": content}]
        adaptado = esquema_para_claude(schema)
        if adaptado is None:
            # Nothing structured output could enforce (see ``esquema_para_claude``): the schema travels in the
            # prompt and the answer is plain text holding the JSON, which the caller validates as always.
            return {"system": self._system(schema_in_prompt(system, schema)), "messages": messages}
        return {
            "system": self._system(system),
            "messages": messages,
            "output_config": {"format": {"type": "json_schema", "schema": adaptado}},
        }

    def complete_json(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any],
        schema_name: str,
        attachments: Sequence[Attachment] | None = None,
    ) -> dict[str, Any]:
        del schema_name  # Claude's json_schema format carries no name
        response = self._create(
            cache_automatica=False,
            **self._json_kwargs(system=system, user=user, schema=schema, attachments=attachments),
        )
        return _leer_json(response)

    # --- Message Batches API (asynchronous, discounted; see agent/providers/lotes.py) ---

    def peticion_json(self, *, system: str, user: str, schema: dict[str, Any], schema_name: str) -> dict[str, Any]:
        """The Messages request of one ``complete_json`` call, for a batch.

        Same model, thinking, effort, structured output and system cache breakpoint as the
        synchronous call; without the refusal fallback, which batches reject.
        """
        del schema_name
        kwargs = self._json_kwargs(system=system, user=user, schema=schema)
        return self._params(kwargs, cache_automatica=False)

    def crear_lote(self, peticiones: Sequence[tuple[str, dict[str, Any]]]) -> str:
        """Submit ``(custom_id, params)`` requests as one Message Batch; returns its id."""
        import anthropic

        try:
            lote = self._ensure_client().messages.batches.create(
                requests=[{"custom_id": custom_id, "params": params} for custom_id, params in peticiones]
            )
        except anthropic.APIError as exc:
            raise _wrap_errors(exc) from exc
        return str(lote.id)

    def estado_lote(self, lote_id: str) -> EstadoLote:
        import anthropic

        try:
            lote = self._ensure_client().messages.batches.retrieve(lote_id)
        except anthropic.APIError as exc:
            raise _wrap_errors(exc) from exc
        cuentas = getattr(lote, "request_counts", None)
        return EstadoLote(
            id=lote_id,
            terminado=getattr(lote, "processing_status", None) == "ended",
            en_proceso=token_count(cuentas, "processing"),
            correctas=token_count(cuentas, "succeeded"),
            con_error=token_count(cuentas, "errored"),
            canceladas=token_count(cuentas, "canceled"),
            caducadas=token_count(cuentas, "expired"),
        )

    def resultados_lote(self, lote_id: str) -> list[ResultadoLote]:
        """Every result of an ended batch (in any order: key them by ``custom_id``)."""
        import anthropic

        resultados: list[ResultadoLote] = []
        try:
            for entrada in self._ensure_client().messages.batches.results(lote_id):
                resultados.append(self._resultado(entrada))
        except anthropic.APIError as exc:
            raise _wrap_errors(exc) from exc
        return resultados

    def _resultado(self, entrada: Any) -> ResultadoLote:
        custom_id = str(entrada.custom_id)
        resultado = entrada.result
        tipo = getattr(resultado, "type", None)
        if tipo == "succeeded":
            mensaje = resultado.message
            usage = usage_from_response(mensaje, provider=self.name, model=self.model, batch=True)
            try:
                return ResultadoLote(custom_id=custom_id, datos=_leer_json(mensaje), usage=usage)
            except ProviderError as exc:
                return ResultadoLote(
                    custom_id=custom_id, error=str(exc), salida_invalida=exc.salida_invalida, usage=usage
                )
        if tipo == "errored":
            detalle = getattr(getattr(resultado, "error", None), "error", None)
            clase = getattr(detalle, "type", None) or "error"
            mensaje_error = getattr(detalle, "message", None) or ""
            return ResultadoLote(
                custom_id=custom_id,
                error=f"Claude (lote): {clase} {mensaje_error}".strip(),
                # A request the API rejected fails again; anything else may not.
                reintentable=clase != "invalid_request_error",
            )
        return ResultadoLote(custom_id=custom_id, error=f"Claude (lote): petición {tipo}", reintentable=True)


_OBJETO_JSON = re.compile(r"\{.*\}", re.DOTALL)


def _leer_json(response: Any) -> dict[str, Any]:
    """The JSON object of a structured-output response; ProviderError when there is none."""
    if response.stop_reason == "refusal":
        raise ProviderError("Claude declinó la petición de verificación.")
    if response.stop_reason == "max_tokens":
        raise ProviderError("Claude: la salida estructurada se truncó por max_tokens.", salida_invalida=True)
    text = next((block.text for block in response.content if block.type == "text"), "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        # Without structured output (a schema sent in the prompt) the object may come inside a code fence or
        # after a sentence: take what lies between the first and the last brace.
        objeto = _OBJETO_JSON.search(text)
        try:
            data = json.loads(objeto.group(0)) if objeto else None
        except json.JSONDecodeError:
            data = None
        if data is None:
            raise ProviderError(f"Claude devolvió JSON no válido: {text[:200]}", salida_invalida=True) from exc
    if not isinstance(data, dict):
        raise ProviderError("Claude devolvió JSON que no es un objeto.", salida_invalida=True)
    return data


class AnthropicConversation:
    def __init__(
        self,
        provider: AnthropicProvider,
        *,
        system: str,
        tools: list[ToolSpec],
        messages: list[dict[str, Any]],
    ) -> None:
        self._provider = provider
        self._system = system
        self._tools = [
            {"name": tool.name, "description": tool.description, "input_schema": tool.input_schema} for tool in tools
        ]
        self._messages = messages

    def _peticion(self) -> dict[str, Any]:
        """System and messages of the next request, with every cache breakpoint it carries.

        Up to four, the API's limit: the automatic one at the end of the request (``_params``), one on the system
        prompt when tools + system are long enough, and the rest on the most recent long blocks of the
        conversation (``marcar_bloques_estables``).
        """
        system = self._provider._system(self._system, self._tools)
        usados = 1 + (0 if isinstance(system, str) else 1)
        messages = marcar_bloques_estables(
            self._messages, libres=_MAX_PUNTOS_DE_CORTE - usados, marca=self._provider._cache_control()
        )
        return {"system": system, "messages": messages}

    def step(self, *, allow_tools: bool = True, on_text: TextCallback | None = None) -> ModelTurn:
        kwargs = self._peticion()
        if self._tools:
            # The tool list never changes between steps (that would invalidate
            # the prompt cache); "none" is how the loop asks for a final answer.
            kwargs["tools"] = self._tools
            kwargs["tool_choice"] = {"type": "auto" if allow_tools else "none"}
        if on_text is None:
            response = self._provider._create(**kwargs)
        else:
            if self._tools:
                # Streamed requests let tool inputs stream as generated. The API
                # then stops validating them, so the Toolbox type-checks every
                # argument and the agent never runs tools from a turn truncated
                # by max_tokens. (A run is streamed or not for its whole length,
                # so the tool list — and the prompt cache — stays stable.)
                kwargs["tools"] = [{**tool, "eager_input_streaming": True} for tool in self._tools]
            response = self._provider._stream(on_text, **kwargs)

        # Replay the full content (thinking blocks included) on the next call, minus what a model that declined
        # halfway left before the fallback boundary (``tras_el_fallback``).
        contenido, inicio = tras_el_fallback(response.content)
        self._messages.append({"role": "assistant", "content": contenido})

        # The text is the whole answer (the fallback model continues the declined partial, which the user has
        # already seen streamed); the tool calls are only those of the model that served the turn.
        text_parts = [block.text for block in contenido if block.type == "text"]
        tool_calls = [
            ToolCall(id=block.id, name=block.name, arguments=block.input if isinstance(block.input, dict) else {})
            for block in contenido[inicio:]
            if block.type == "tool_use"
        ]

        return ModelTurn(
            text="".join(text_parts).strip(),
            tool_calls=tool_calls,
            stop_reason=_STOP_REASONS.get(response.stop_reason or "end_turn", "end"),
            usage=_usage_dict(response.usage),
        )

    def add_tool_results(self, results: list[ToolResult]) -> None:
        # All results of a turn go back in ONE user message; splitting them
        # teaches the model to stop issuing parallel tool calls.
        self._messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": result.call_id,
                        "content": result.content,
                        **({"is_error": True} if result.is_error else {}),
                    }
                    for result in results
                ],
            }
        )

    def add_user_message(self, text: str) -> None:
        self._messages.append({"role": "user", "content": text})
