"""Pluggable fact extractors for the decision engine.

The interpreter delegates intent + fact extraction to a `FactExtractor`. The
production default is `ProviderFactExtractor` on the provider layer (Claude,
OpenAI or a local model), metered like every other model call
(:func:`default_fact_extractor`). `OpenAIFactExtractor` (OpenAI structured
output, unmetered) is kept for direct use and holds the shared prompt helpers.
`RegexFactExtractor` keeps the legacy heuristic behaviour for tests, offline
development, and fallback when the LLM is unavailable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
import os
import re
from typing import Any, Protocol

from asistente.nucleo.decision.schemas import Fact, FactValueType
from asistente.nucleo.gemelo.modelo import GemeloDigital

logger = logging.getLogger(__name__)


# Domain-agnostic shared household/personal facts. Domain-specific facts (taxes, health,
# real estate, energy, mortgage, benefits…) live in each `Modulo.hechos` declaration.
SHARED_HOUSEHOLD_FACTS: dict[str, FactValueType] = {
    "comunidad_autonoma": FactValueType.STRING,
    "estado_civil": FactValueType.STRING,
    "edad": FactValueType.NUMBER,
    "grado_discapacidad": FactValueType.NUMBER,
    "necesita_asistencia": FactValueType.BOOLEAN,
    "num_descendientes": FactValueType.NUMBER,
    "num_descendientes_menores_3": FactValueType.NUMBER,
    "miembros_unidad_familiar": FactValueType.NUMBER,
}

KNOWN_FACT_NAMES: tuple[str, ...] = tuple(SHARED_HOUSEHOLD_FACTS.keys())
EXTRACTOR_FACT_NAMES: tuple[str, ...] = KNOWN_FACT_NAMES


def __getattr__(nombre: str) -> Any:
    """``EXPECTED_FACT_TYPE``: every fact a tax case may hold and its type, as before the case -> twin refactor
    (the household's plus the tax vocabulary, ``asistente/ambitos/fiscal/vocabulario.py``). Read lazily: the
    vocabulary imports the tax engine, which imports this module."""
    if nombre == "EXPECTED_FACT_TYPE":
        from asistente.ambitos.fiscal.vocabulario import FISCAL_FACT_TYPES

        return {**SHARED_HOUSEHOLD_FACTS, **FISCAL_FACT_TYPES}
    raise AttributeError(f"module {__name__!r} has no attribute {nombre!r}")


KNOWN_INTENTS = (
    "consulta_general",
    "planificacion",
    "investigacion",
    "accion",
    "unknown",
)


@dataclass(frozen=True)
class ExtractionPayload:
    """What an extractor returns for a single user turn."""

    intent: str
    intent_confidence: float
    extracted_facts: list[Fact] = field(default_factory=list)


class FactExtractor(Protocol):
    def extract(
        self,
        user_input: str,
        chat_history: list[dict[str, str]] | list[str],
        current_gemelo: GemeloDigital | None,
    ) -> ExtractionPayload: ...


# --------------------------------------------------------------------------- #
# Regex fallback (legacy behaviour preserved for tests and offline dev)
# --------------------------------------------------------------------------- #


class RegexFactExtractor:
    """Deterministic domain-agnostic regex extractor; kept as an offline fallback."""

    def extract(
        self,
        user_input: str,
        chat_history: list[dict[str, str]] | list[str],
        current_gemelo: GemeloDigital | None,
    ) -> ExtractionPayload:
        del chat_history, current_gemelo
        text = user_input.lower().strip()
        intent, confidence = self._detect_intent(text)
        facts = self._extract_facts(text)
        return ExtractionPayload(intent=intent, intent_confidence=confidence, extracted_facts=facts)

    @staticmethod
    def _detect_intent(text: str) -> tuple[str, float]:
        if re.search(r"\bplanific|\bsimul|\boptimiz|\bcompar", text):
            return "planificacion", 0.82
        if re.search(r"\binvestig|\bbusca\b|\banaliza\b|\bestudia\b", text):
            return "investigacion", 0.80
        if re.search(r"\benv[ií]a|\bejecuta|\bredacta|\bprograma\b|\bagenda\b", text):
            return "accion", 0.80
        if len(text) >= 4:
            return "consulta_general", 0.65
        return "unknown", 0.3

    @staticmethod
    def _extract_facts(text: str) -> list[Fact]:
        facts: list[Fact] = []
        ccaa_map = {
            "madrid": "Madrid",
            "cataluña": "Cataluña",
            "catalunya": "Cataluña",
            "andalucía": "Andalucía",
            "andalucia": "Andalucía",
            "valencia": "Comunidad Valenciana",
            "galicia": "Galicia",
            "país vasco": "País Vasco",
            "euskadi": "País Vasco",
        }
        for token, canonical in ccaa_map.items():
            if token in text:
                facts.append(
                    Fact(
                        fact_id="fact_comunidad_autonoma",
                        name="comunidad_autonoma",
                        value=canonical,
                        value_type=FactValueType.STRING,
                        source="user_input",
                        confidence=0.85,
                    )
                )
                break

        age_match = re.search(r"\btengo\s+(\d{2})\s+a[ñn]os\b", text)
        if age_match:
            facts.append(
                Fact(
                    fact_id="fact_edad",
                    name="edad",
                    value=float(age_match.group(1)),
                    value_type=FactValueType.NUMBER,
                    source="user_input",
                    confidence=0.85,
                )
            )
        return facts


# --------------------------------------------------------------------------- #
# Structured-output extractor prompt (domain-agnostic shared household profile)
# --------------------------------------------------------------------------- #


_SYSTEM_PROMPT = """Eres el extractor de contexto personal y familiar compartido del Cerebro Central multi-agente.

A partir del turno del usuario y del estado actual, devuelves SIEMPRE un objeto JSON con dos partes:

1. `intent`: la intención operativa principal del turno
   (`consulta_general` | `planificacion` | `investigacion` | `accion` | `unknown`) y `intent_confidence` en [0, 1].
2. `facts`: lista de hechos transversales del perfil personal/familiar que el usuario menciona explícitamente.
   Los hechos específicos de cada dominio (salud, inmobiliario, energía, fiscalidad, sistema operativo, comunicaciones)
   los gestionan sus propios especialistas y el Gemelo Digital Personal; aquí SOLO extraes el perfil transversal.
   NUNCA inventes valores. Si dudas, NO incluyas el hecho.

REGLA DE SLOT: cada hecho usa únicamente el slot de su tipo (`value_string`, `value_number` o `value_boolean`) y deja
el resto en `null`:

  value_string:
    comunidad_autonoma          → comunidad o región de residencia habitual ("Madrid", "Cataluña", "Andalucía"…)
    estado_civil                → "soltero" | "casado" | "pareja_de_hecho" | "separado" | "divorciado" | "viudo"

  value_number:
    edad                        → años cumplidos
    grado_discapacidad          → porcentaje reconocido (0, 33, 65…)
    num_descendientes           → personas/hijos dependientes a cargo
    num_descendientes_menores_3 → de ellos, menores de 3 años
    miembros_unidad_familiar    → número total de miembros del hogar

  value_boolean:
    necesita_asistencia         → true si requiere ayuda de terceras personas o movilidad reducida

Si el turno no aporta hechos nuevos de esta lista transversal, devuelve `facts: []`."""


_RESPONSE_SCHEMA: dict[str, Any] = {
    "name": "ExtractedFacts",
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "intent": {"type": "string", "enum": list(KNOWN_INTENTS)},
            "intent_confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "facts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "name": {"type": "string", "enum": list(EXTRACTOR_FACT_NAMES)},
                        "value_string": {"type": ["string", "null"]},
                        "value_number": {"type": ["number", "null"]},
                        "value_boolean": {"type": ["boolean", "null"]},
                        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                    },
                    "required": [
                        "name",
                        "value_string",
                        "value_number",
                        "value_boolean",
                        "confidence",
                    ],
                },
            },
        },
        "required": ["intent", "intent_confidence", "facts"],
    },
    "strict": True,
}


class OpenAIExtractionError(RuntimeError):
    pass


class OpenAIFactExtractor:
    """Extractor backed by OpenAI structured output. It calls the SDK directly, outside the metered provider
    layer, so :func:`default_fact_extractor` never returns it (docs/seguridad.md, S-14)."""

    def __init__(self, client: Any | None = None, model: str | None = None) -> None:
        from asistente.plataforma import settings

        self._client = client
        self._model = model or os.environ.get("DECISION_EXTRACTOR_MODEL") or settings.OPENAI_AGENT_MODEL
        self._api_style = settings.OPENAI_API_STYLE or None
        # A single hung request used to stall a whole turn indefinitely (no
        # timeout) and a transient 5xx/rate-limit tumbled it straight to a 500.
        # Bound both: the OpenAI SDK applies exponential backoff that honours
        # Retry-After headers, so we lean on it rather than a naive loop.
        self._timeout = float(os.environ.get("DECISION_EXTRACTOR_TIMEOUT", "30"))
        self._max_retries = int(os.environ.get("DECISION_EXTRACTOR_MAX_RETRIES", "2"))

    def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        from openai import OpenAI

        self._client = OpenAI(timeout=self._timeout, max_retries=self._max_retries)
        return self._client

    def extract(
        self,
        user_input: str,
        chat_history: list[dict[str, str]] | list[str],
        current_gemelo: GemeloDigital | None,
    ) -> ExtractionPayload:
        from asistente.nucleo.agent.providers.openai_provider import (
            is_reasoning_model,
            output_text,
            resolve_api_style,
        )

        client = self._ensure_client()
        messages = self._build_messages(user_input, chat_history, current_gemelo)
        # Reasoning models reject a sampling temperature.
        sampling: dict[str, Any] = {} if is_reasoning_model(self._model) else {"temperature": 0}
        try:
            if resolve_api_style(name="openai", api_style=self._api_style) == "responses":
                response = client.responses.create(
                    model=self._model,
                    instructions=messages[0]["content"],
                    input=[messages[1]],
                    text={"format": {"type": "json_schema", **_RESPONSE_SCHEMA}},
                    store=False,
                    **sampling,
                )
                content = output_text(response) or "{}"
            else:
                response = client.chat.completions.create(
                    model=self._model,
                    messages=messages,
                    response_format={"type": "json_schema", "json_schema": _RESPONSE_SCHEMA},
                    **sampling,
                )
                content = response.choices[0].message.content or "{}"
        except Exception as exc:  # network, auth, quota, etc.
            raise OpenAIExtractionError(f"OpenAI extraction failed: {exc}") from exc

        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise OpenAIExtractionError(f"Invalid JSON from extractor: {content[:200]}") from exc

        intent = data.get("intent", "unknown")
        if intent not in KNOWN_INTENTS:
            intent = "unknown"
        # Defend against a malformed `intent_confidence` (null / non-numeric /
        # out of range) even though the JSON schema asks for [0,1]: a bad value
        # used to raise straight out of the extractor (unhandled `float(None)`)
        # or push InterpretationResult.confidence past its `le=1.0` validator,
        # aborting the whole turn instead of degrading. Mirror the per-fact
        # clamp in `_materialize_facts`.
        try:
            confidence = float(data.get("intent_confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0
        confidence = max(0.0, min(1.0, confidence))

        facts = self._materialize_facts(data.get("facts", []))
        return ExtractionPayload(intent=intent, intent_confidence=confidence, extracted_facts=facts)

    @staticmethod
    def _build_messages(
        user_input: str,
        chat_history: list[dict[str, str]] | list[str],
        current_gemelo: GemeloDigital | None,
    ) -> list[dict[str, str]]:
        gemelo_summary: dict[str, Any] = {"facts": []}
        if current_gemelo is not None:
            gemelo_summary = {
                "gemelo_id": current_gemelo.gemelo_id,
                "metadatos_dominio": current_gemelo.metadatos_dominio,
                "facts": [
                    {"name": f.name, "value": f.value, "confidence": f.confidence} for f in current_gemelo.facts
                ],
                "missing_facts": [m.fact_name for m in current_gemelo.missing_facts],
                "gave_up_facts": list(getattr(current_gemelo, "gave_up_facts", []) or []),
            }

        normalized_history: list[dict[str, str]] = []
        for entry in chat_history or []:
            if isinstance(entry, dict):
                role = entry.get("role")
                content = entry.get("content")
                if role and content:
                    normalized_history.append({"role": role, "content": content})

        user_payload = {
            "current_gemelo": gemelo_summary,
            "chat_history": normalized_history,
            "user_input": user_input,
        }

        return [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ]

    @staticmethod
    def _materialize_facts(raw_facts: list[dict[str, Any]]) -> list[Fact]:
        facts: list[Fact] = []
        for raw in raw_facts:
            name = raw.get("name")
            if not isinstance(name, str) or name not in SHARED_HOUSEHOLD_FACTS:
                continue

            expected = SHARED_HOUSEHOLD_FACTS[name]
            value = _coerce_value(
                expected=expected,
                value_string=raw.get("value_string"),
                value_number=raw.get("value_number"),
                value_boolean=raw.get("value_boolean"),
            )
            if value is None:
                logger.debug(
                    "Dropping fact %s: extractor did not emit a value matching %s",
                    name,
                    expected.value,
                )
                continue

            try:
                confidence = float(raw.get("confidence", 0.5))
            except (TypeError, ValueError):
                confidence = 0.5
            confidence = max(0.0, min(1.0, confidence))

            facts.append(
                Fact(
                    fact_id=f"fact_{name}",
                    name=name,
                    value=value,
                    value_type=expected,
                    source="llm_extractor",
                    confidence=confidence,
                )
            )

        # Deduplicate by name keeping the highest-confidence entry.
        by_name: dict[str, Fact] = {}
        for fact in facts:
            existing = by_name.get(fact.name)
            if existing is None or fact.confidence > existing.confidence:
                by_name[fact.name] = fact
        return list(by_name.values())


# --------------------------------------------------------------------------- #
# Provider-neutral extractor (Claude by default; OpenAI / local via LLM_PROVIDER)
# --------------------------------------------------------------------------- #

# Kept as an alias so callers can catch one error type regardless of backend.
FactExtractionError = OpenAIExtractionError

_PROVIDER_PROMPT_SUFFIX = """

FORMATO DE SALIDA (sustituye a la regla de slots anterior): cada hecho lleva un único campo `value`, siempre como
TEXTO: los importes en euros solo con dígitos ("45000"), los booleanos como "true" o "false", y el resto tal como se
describe arriba para `value_string`."""

# One string-typed `value` per fact, coerced client-side. This avoids nullable
# unions and numeric bounds, which not every provider's structured-output
# implementation (nor most local servers) accepts.
_PROVIDER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "intent": {"type": "string", "enum": list(KNOWN_INTENTS)},
        "intent_confidence": {"type": "number"},
        "facts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "name": {"type": "string", "enum": list(EXTRACTOR_FACT_NAMES)},
                    "value": {"type": "string"},
                    "confidence": {"type": "number"},
                },
                "required": ["name", "value", "confidence"],
            },
        },
    },
    "required": ["intent", "intent_confidence", "facts"],
}


class ProviderFactExtractor:
    """Fact extractor on top of the agent's provider layer.

    Runs on whatever ``LLM_PROVIDER`` selects (Claude, OpenAI or a local
    OpenAI-compatible server) through ``LLMProvider.complete_json``, reusing the
    same prompt vocabulary and the same client-side coercion/validation as
    :class:`OpenAIFactExtractor`.
    """

    def __init__(self, provider: Any) -> None:
        self._provider = provider

    def extract(
        self,
        user_input: str,
        chat_history: list[dict[str, str]] | list[str],
        current_gemelo: GemeloDigital | None,
    ) -> ExtractionPayload:
        from asistente.nucleo.agent.providers.base import ProviderError

        messages = OpenAIFactExtractor._build_messages(user_input, chat_history, current_gemelo)
        try:
            data = self._provider.complete_json(
                system=_SYSTEM_PROMPT + _PROVIDER_PROMPT_SUFFIX,
                user=messages[1]["content"],
                schema=_PROVIDER_SCHEMA,
                schema_name="ExtractedFacts",
            )
        except ProviderError as exc:
            raise FactExtractionError(f"Fact extraction failed: {exc}") from exc

        intent = data.get("intent", "unknown")
        if intent not in KNOWN_INTENTS:
            intent = "unknown"
        try:
            confidence = float(data.get("intent_confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0
        confidence = max(0.0, min(1.0, confidence))

        raw_facts = [
            {
                "name": item.get("name"),
                # A model that ignores "always text" and emits 45000 / true is
                # still usable: route the value to the slot of its real type.
                "value_string": item.get("value") if isinstance(item.get("value"), str) else None,
                "value_number": (
                    item.get("value")
                    if isinstance(item.get("value"), int | float) and not isinstance(item.get("value"), bool)
                    else None
                ),
                "value_boolean": item.get("value") if isinstance(item.get("value"), bool) else None,
                "confidence": item.get("confidence", 0.5),
            }
            for item in data.get("facts") or []
            if isinstance(item, dict)
        ]
        facts = OpenAIFactExtractor._materialize_facts(raw_facts)
        return ExtractionPayload(intent=intent, intent_confidence=confidence, extracted_facts=facts)


# --------------------------------------------------------------------------- #
# Value coercion helpers (module-level for unit-testability)
# --------------------------------------------------------------------------- #


# Grabs number-like tokens, separators included ("45.000,50", "12.5").
_NUMERIC_TOKEN_RE = re.compile(r"-?\d[\d.,]*\d|-?\d")
# Strict thousands-grouping shapes: "45.000", "1.234.567" / "45,000", "1,234,567".
_THOUSANDS_DOT_RE = re.compile(r"^-?\d{1,3}(?:\.\d{3})+$")
_THOUSANDS_COMMA_RE = re.compile(r"^-?\d{1,3}(?:,\d{3})+$")


def _select_amount_token(tokens: list[str]) -> str | None:
    """Pick the token most likely to be the monetary amount.

    The previous code took the *first* numeric token, which silently mis-parsed
    "año 2024 facturé 45.000€" as 2024 — a wrong fiscal figure feeding the
    rules engine. Heuristic instead, two stages:

    1. Prefer tokens that carry a thousands/decimal separator ("45.000,00",
       "45.000", "12,5") over bare digit runs like a year ("2024"); a euro
       amount is far more likely to be written with one.
    2. Among the remaining candidates, take the one with the most digits
       (largest written magnitude), so "facturé 45000 en 2024" still resolves
       to 45000 rather than the year.

    The LLM extractor's ``value_number`` remains authoritative; this string
    fallback only runs for the regex extractor or when the model puts the
    amount in ``value_string``.
    """
    if not tokens:
        return None
    separated = [t for t in tokens if "." in t or "," in t]
    pool = separated or tokens
    return max(pool, key=lambda t: len(re.sub(r"\D", "", t)))


def _parse_number_from_string(value: str) -> float | None:
    """Parse a euro-style amount, disambiguating ``.`` / ``,`` separators.

    The previous implementation stripped every ``.`` and turned every ``,`` into
    a ``.``, which corrupted English-style decimals ("12.5" → 125). Here we pick
    the decimal separator deliberately:

    * both present  → the *last* one is the decimal mark, the other groups thousands
      ("45.000,50" → 45000.50, "1,234.50" → 1234.50);
    * only ``,``    → Spanish decimal comma ("12,5" → 12.5) unless it is a strict
      3-digit grouping ("45,000" → 45000);
    * only ``.``    → thousands grouping ("45.000" → 45000) unless it is a decimal
      point ("12.5" → 12.5).

    Worded negatives ("menos 3.000") are NOT inferred — only an explicit leading
    ``-`` sign yields a negative; rely on the LLM's signed ``value_number`` for
    losses described in prose.
    """
    token = _select_amount_token(_NUMERIC_TOKEN_RE.findall(value))
    if token is None:
        return None
    has_dot = "." in token
    has_comma = "," in token

    if has_dot and has_comma:
        if token.rfind(",") > token.rfind("."):
            normalized = token.replace(".", "").replace(",", ".")
        else:
            normalized = token.replace(",", "")
    elif has_comma:
        normalized = token.replace(",", "") if _THOUSANDS_COMMA_RE.match(token) else token.replace(",", ".")
    elif has_dot:
        normalized = token.replace(".", "") if _THOUSANDS_DOT_RE.match(token) else token
    else:
        normalized = token

    try:
        return float(normalized)
    except ValueError:
        return None


def _coerce_value(
    *,
    expected: FactValueType,
    value_string: Any,
    value_number: Any,
    value_boolean: Any,
) -> Any:
    """Return a value matching `expected`, or None if no safe coercion exists.

    This is the line of defense against the LLM emitting `value_boolean=true`
    for a fact that semantically requires a string (e.g. ``categoria_contribuyente``).
    We accept the slot that matches `expected`; if it is empty we attempt a
    narrow, *safe* coercion from a sibling slot. Anything ambiguous returns
    None so the caller drops the fact.
    """

    if expected is FactValueType.STRING:
        if isinstance(value_string, str) and value_string.strip():
            return value_string.strip()
        # Numbers can be rendered as strings safely (e.g. "2024" for periodo_fiscal).
        if isinstance(value_number, (int, float)) and not isinstance(value_number, bool):
            if float(value_number).is_integer():
                return str(int(value_number))
            return str(value_number)
        return None

    if expected is FactValueType.NUMBER:
        if isinstance(value_number, (int, float)) and not isinstance(value_number, bool):
            return float(value_number)
        if isinstance(value_string, str):
            return _parse_number_from_string(value_string)
        return None

    if expected is FactValueType.BOOLEAN:
        if isinstance(value_boolean, bool):
            return value_boolean
        if isinstance(value_string, str):
            lowered = value_string.strip().lower()
            if lowered in {"true", "si", "sí", "yes", "1"}:
                return True
            if lowered in {"false", "no", "0"}:
                return False
        if isinstance(value_number, (int, float)) and not isinstance(value_number, bool):
            return bool(value_number)
        return None

    # Other FactValueType members are not surfaced by the schema yet.
    return None


# --------------------------------------------------------------------------- #
# Default selection
# --------------------------------------------------------------------------- #


def _provider_extractor(name: str | None = None) -> FactExtractor:
    """The extractor on the provider layer, metered (usage log and daily budgets) as purpose «hechos».

    ``name`` "openai" builds it on OpenAI whatever ``LLM_PROVIDER`` says (``DECISION_EXTRACTOR=openai``, or only
    an OpenAI key), with the extractor's own model (``DECISION_EXTRACTOR_MODEL``, else ``OPENAI_AGENT_MODEL``).
    """
    from asistente.nucleo.agent.providers import create_provider
    from asistente.plataforma import settings
    from asistente.plataforma.ops.consumo import medir

    model = os.environ.get("DECISION_EXTRACTOR_MODEL") or None
    if name == "openai":
        model = model or settings.OPENAI_AGENT_MODEL
    # Metered (and routed) as purpose "hechos"; DECISION_EXTRACTOR_MODEL, when set, is kept by the routing.
    return ProviderFactExtractor(
        medir(
            create_provider(
                name,
                model=model,
                # Extraction is a constrained, low-ambiguity task: it does not need
                # the reasoning depth the advisor runs at.
                effort=settings.DECISION_EXTRACTOR_EFFORT,
            ),
            "hechos",
        )
    )


def _provider_credentials_available() -> bool:
    from asistente.plataforma import settings

    provider = settings.LLM_PROVIDER.strip().lower()
    if provider in ("anthropic", "claude"):
        return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
    if provider in ("gemini", "google"):
        return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    if provider == "local":
        return bool(settings.LOCAL_LLM_MODEL)
    return False  # "openai" is chosen below by its key, with the extractor's own OpenAI model


def default_fact_extractor() -> FactExtractor:
    """Pick the production default extractor based on environment.

    ``DECISION_EXTRACTOR`` forces a backend: ``regex`` (offline heuristic),
    ``openai`` (OpenAI structured output) or ``provider`` (whatever
    ``LLM_PROVIDER`` selects: Claude, OpenAI or a local model).

    Unset, the extractor follows ``LLM_PROVIDER`` when that provider is
    configured (Claude key present, or a local model named), else uses OpenAI
    if ``OPENAI_API_KEY`` is set, else falls back to regex with a log line.
    """

    choice = os.environ.get("DECISION_EXTRACTOR", "").strip().lower()
    if choice == "regex":
        return RegexFactExtractor()
    # Every model-backed choice goes through the metered provider layer: no extractor call escapes the usage log
    # and the daily budgets (docs/seguridad.md, S-14). OpenAIFactExtractor is kept for direct use only.
    if choice in ("openai", "llm"):
        return _provider_extractor("openai")
    if choice == "provider":
        return _provider_extractor()

    if _provider_credentials_available():
        return _provider_extractor()
    if os.environ.get("OPENAI_API_KEY"):
        return _provider_extractor("openai")

    logger.warning(
        "No LLM credentials found (ANTHROPIC_API_KEY / OPENAI_API_KEY / LOCAL_LLM_MODEL) — falling back to "
        "RegexFactExtractor, which only detects a handful of facts."
    )
    return RegexFactExtractor()
