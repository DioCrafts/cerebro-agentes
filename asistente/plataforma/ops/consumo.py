"""Measure and limit what the app spends on LLM calls.

One user question can cost many model calls (the agent loop, the planner, two
researchers and a critic in team mode, the verifier; a scanned document is read
twice). This module:

* records every call in ``llm_usage`` (same SQLite file as the cases) with the
  tokens the API reported and their cost according to a price table kept as
  DATA (``data/precios_llm.json``) — an unknown model or price gives a NULL
  cost, never an estimate — plus the effort requested, how long the call took
  and the turn it belongs to;
* aggregates by day (Europe/Madrid), user, case and purpose, and lays out one
  whole turn (:meth:`ConsumoStore.resumen_turno`);
* enforces optional limits (:class:`Presupuesto`) BEFORE each call;
* provides :class:`MeteredProvider`, a wrapper with the ``LLMProvider``
  protocol that does the checking and the recording around any provider, and
  that picks the model of each purpose (routing table, ``agent/enrutado.py``)
  and retries an invalid output once on the next tier (escalation).

Prompt-cache reads and writes (5-minute and 1-hour), long-context rates and the
batch discount are priced separately, each from the table.

The limits are soft by one call: they are checked before a call starts, so a
call in flight (or several concurrent ones) can take the day slightly over.
"""

from __future__ import annotations

from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import json
import logging
from pathlib import Path
import re
import sqlite3
from threading import Event, Lock, RLock
import time as reloj
from typing import Any, Literal
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field

from asistente.nucleo.agent import enrutado
from asistente.nucleo.agent.providers.base import (
    Attachment,
    Conversation,
    LLMProvider,
    ModelTurn,
    ProviderError,
    TextCallback,
    ToolResult,
    ToolSpec,
    Usage,
)
from asistente.plataforma import settings
from asistente.plataforma.migraciones import asegurar_esquema
from asistente.plataforma.sqlite import abrir_sqlite

logger = logging.getLogger(__name__)

__all__ = [
    "Agregado",
    "anonimizar_consumo",
    "ConsumoStore",
    "ContextoConsumo",
    "LlamadaRegistrada",
    "MeteredConversation",
    "MeteredProvider",
    "Precio",
    "Presupuesto",
    "PresupuestoAgotadoError",
    "ResumenConsumo",
    "ResumenTurno",
    "TablaPrecios",
    "Tarifa",
    "TramoLargo",
    "TurnoCanceladoError",
    "Usage",
    "almacen_por_defecto",
    "calcular_coste",
    "cargar_precios",
    "contexto_consumo",
    "hoy_madrid",
    "medir",
    "nuevo_turno_id",
]

PRECIOS_PATH = Path(__file__).resolve().parent / "data" / "precios_llm.json"
_MILLON = Decimal(1_000_000)
_COSTE_DECIMALES = Decimal("0.00000001")
_TOTAL_DECIMALES = Decimal("0.000001")
# Dated snapshot ids ("<model>-20260401") are priced like the model they pin.
_SUFIJO_FECHA_RE = re.compile(r"-\d{8}$")

Dimension = Literal["dia", "usuario", "caso", "proposito", "modelo"]
Limite = Literal["diario", "diario_por_usuario", "llamadas_por_pregunta"]


# --- Time: budgets and daily totals follow the Spanish calendar day -----------


def _zona() -> Any:
    try:
        return ZoneInfo("Europe/Madrid")
    except ZoneInfoNotFoundError:  # pragma: no cover - only without a tz database
        return UTC


def hoy_madrid(ahora: datetime | None = None) -> date:
    """The calendar day in mainland Spain at ``ahora`` (default: now)."""
    return (ahora or datetime.now(UTC)).astimezone(_zona()).date()


def _inicio_del_dia(dia: date) -> datetime:
    """Midnight (Europe/Madrid) at the start of ``dia``, as an aware UTC datetime."""
    return datetime.combine(dia, time(0), tzinfo=_zona()).astimezone(UTC)


def _ts(momento: datetime) -> str:
    # Fixed-width UTC text, so comparing strings compares instants.
    return momento.astimezone(UTC).isoformat(timespec="microseconds")


# --- Prices (data, not code) --------------------------------------------------


class Tarifa(BaseModel):
    """Prices of one kind of token, USD per million. None = not looked up."""

    model_config = ConfigDict(extra="forbid")

    input: Decimal | None = Field(default=None, ge=0)
    output: Decimal | None = Field(default=None, ge=0)
    cache_read: Decimal | None = Field(default=None, ge=0)
    # Cache writes with the default 5-minute TTL, and with the 1-hour TTL.
    cache_write: Decimal | None = Field(default=None, ge=0)
    cache_write_1h: Decimal | None = Field(default=None, ge=0)


class TramoLargo(Tarifa):
    """Prices that apply to a whole request whose prompt is longer than ``desde_tokens``."""

    desde_tokens: int = Field(gt=0)


class Precio(Tarifa):
    """USD per million tokens for one model. None = not looked up."""

    # Multiplier of every token price for requests served by the batch API (e.g. 0.5).
    factor_lote: Decimal | None = Field(default=None, gt=0, le=1)
    contexto_largo: TramoLargo | None = None
    nota: str = ""


class TablaPrecios(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consultado_el: date
    moneda: Literal["USD"]
    unidad: str
    nota: str = Field(min_length=1)
    fuente: str = Field(min_length=1)
    modelos: dict[str, Precio]

    def precio_de(self, model: str) -> Precio | None:
        """The price of ``model``; a dated snapshot id uses its base model's."""
        precio = self.modelos.get(model)
        if precio is None:
            precio = self.modelos.get(_SUFIJO_FECHA_RE.sub("", model))
        return precio


@lru_cache(maxsize=8)
def _leer_precios(path: str) -> TablaPrecios:
    return TablaPrecios.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))


def cargar_precios(path: str | Path | None = None) -> TablaPrecios:
    """Load the price table: ``path``, else ``LLM_PRICES_PATH``, else the bundled one."""
    return _leer_precios(str(path or settings.LLM_PRICES_PATH or PRECIOS_PATH))


def coste_prudente(usage: Usage, precios: TablaPrecios | None = None) -> Decimal | None:
    """Cost of one call for a HARD cap: the exact cost when it is known, else the call priced at the most expensive
    model in the table (an unknown price never lets a capped session spend for free). None only when the API
    reported no usage at all."""
    if not usage.reported:
        return None
    tabla = precios or cargar_precios()
    exacto = calcular_coste(usage, tabla)
    if exacto is not None:
        return exacto
    tarifas = list(tabla.modelos.values())
    maximo_in = max((t.input for t in tarifas if t.input is not None), default=Decimal(0))
    maximo_out = max((t.output for t in tarifas if t.output is not None), default=Decimal(0))
    entrada = usage.input_tokens + usage.cache_read_tokens + usage.cache_write_tokens
    return (Decimal(entrada) * maximo_in + Decimal(usage.output_tokens) * maximo_out) / _MILLON


def calcular_coste(usage: Usage, precios: TablaPrecios | None = None) -> Decimal | None:
    """Cost in USD of one call, or None when it cannot be known.

    None when the API reported no usage, the model is not in the table, or a
    token type that was actually used has no price (a batch call needs the
    model's ``factor_lote`` too). Never a guess.
    """
    if not usage.reported:
        return None
    precio = (precios or cargar_precios()).precio_de(usage.model)
    if precio is None:
        return None
    tarifa: Tarifa = precio
    prompt = usage.input_tokens + usage.cache_read_tokens + usage.cache_write_tokens
    if precio.contexto_largo is not None and prompt > precio.contexto_largo.desde_tokens:
        tarifa = precio.contexto_largo
    escritos_1h = min(usage.cache_write_1h_tokens, usage.cache_write_tokens)
    total = Decimal(0)
    for tokens, por_millon in (
        (usage.input_tokens, tarifa.input),
        (usage.output_tokens, tarifa.output),
        (usage.cache_read_tokens, tarifa.cache_read),
        (usage.cache_write_tokens - escritos_1h, tarifa.cache_write),
        (escritos_1h, tarifa.cache_write_1h),
    ):
        if tokens <= 0:
            continue
        if por_millon is None:
            return None
        total += Decimal(tokens) * por_millon / _MILLON
    if usage.batch:
        if precio.factor_lote is None:
            return None
        # The batch discount applies to every token, cache reads and writes included.
        total *= precio.factor_lote
    return total.quantize(_COSTE_DECIMALES)


# --- Store --------------------------------------------------------------------


class Agregado(BaseModel):
    """Totals of a group of calls. ``coste_usd`` only adds the calls whose cost
    is known: with ``llamadas_sin_coste`` > 0 it is a lower bound."""

    model_config = ConfigDict(extra="forbid")

    # Day (YYYY-MM-DD), user id, case id or purpose; None for the overall total
    # and for calls not attributed to any user / case.
    clave: str | None = None
    llamadas: int = 0
    llamadas_sin_coste: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    coste_usd: Decimal = Decimal(0)
    # Share of the prompt tokens served from the prompt cache (None: no prompt tokens).
    proporcion_cache: Decimal | None = None
    # Calls served by a batch API, and one-off retries of an invalid output on the next tier.
    llamadas_lote: int = 0
    llamadas_escaladas: int = 0
    # Seconds spent in the calls whose duration was recorded (rows from before ``duration_s`` add nothing). Calls
    # that ran in parallel add up, so for one turn this can exceed its wall-clock time (``ResumenTurno.transcurrido_s``).
    duracion_s: float = 0.0


class ResumenConsumo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Both inclusive, calendar days in Europe/Madrid.
    desde: date
    hasta: date
    total: Agregado
    por_proposito: list[Agregado] = Field(default_factory=list)
    por_dia: list[Agregado] = Field(default_factory=list)
    por_usuario: list[Agregado] = Field(default_factory=list)
    por_caso: list[Agregado] = Field(default_factory=list)
    por_modelo: list[Agregado] = Field(default_factory=list)


class LlamadaRegistrada(BaseModel):
    """One row of the usage log, as :meth:`ConsumoStore.resumen_turno` lists it."""

    model_config = ConfigDict(extra="forbid")

    # When the call ended (UTC); it started ``duracion_s`` earlier.
    momento: datetime
    proposito: str
    proveedor: str
    modelo: str
    nivel: str | None = None
    esfuerzo: str | None = None
    escalada: bool = False
    lote: bool = False
    # None when the API reported no usage.
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None
    coste_usd: Decimal | None = None
    duracion_s: float | None = None


class ResumenTurno(BaseModel):
    """Every model call of one turn: totals, breakdowns and the calls themselves, oldest first.

    ``transcurrido_s`` runs from the start of the first call to the end of the last one (None when no call has a
    duration); ``total.duracion_s`` adds the calls' own durations, so the two differ when calls overlapped (a team
    of researchers) or when the turn spent time outside the model (tools, the corpus).
    """

    model_config = ConfigDict(extra="forbid")

    turno_id: str
    user_id: str | None = None
    case_id: str | None = None
    inicio: datetime | None = None
    fin: datetime | None = None
    transcurrido_s: float | None = None
    total: Agregado
    por_proposito: list[Agregado] = Field(default_factory=list)
    por_modelo: list[Agregado] = Field(default_factory=list)
    llamadas: list[LlamadaRegistrada] = Field(default_factory=list)


class _Acumulador:
    def __init__(self, clave: str | None) -> None:
        self.clave = clave
        self.llamadas = 0
        self.sin_coste = 0
        self.lote = 0
        self.escaladas = 0
        self.tokens = [0, 0, 0, 0]
        self.coste = Decimal(0)
        self.duracion = 0.0

    def sumar(self, row: sqlite3.Row) -> None:
        self.llamadas += 1
        self.lote += 1 if row["batch"] else 0
        self.escaladas += 1 if row["escalated"] else 0
        for index, column in enumerate(("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")):
            self.tokens[index] += row[column] or 0
        if row["cost_usd"] is None:
            self.sin_coste += 1
        else:
            self.coste += Decimal(str(row["cost_usd"]))
        self.duracion += row["duration_s"] or 0.0

    def agregado(self) -> Agregado:
        prompt = self.tokens[0] + self.tokens[2] + self.tokens[3]
        return Agregado(
            clave=self.clave,
            llamadas=self.llamadas,
            llamadas_sin_coste=self.sin_coste,
            input_tokens=self.tokens[0],
            output_tokens=self.tokens[1],
            cache_read_tokens=self.tokens[2],
            cache_write_tokens=self.tokens[3],
            coste_usd=self.coste.quantize(_TOTAL_DECIMALES),
            proporcion_cache=(Decimal(self.tokens[2]) / prompt).quantize(Decimal("0.0001")) if prompt else None,
            llamadas_lote=self.lote,
            llamadas_escaladas=self.escaladas,
            duracion_s=round(self.duracion, 3),
        )


def _ordenados(grupo: dict[str | None, _Acumulador]) -> list[Agregado]:
    """The groups by cost (then calls), biggest first."""
    agregados = [acumulador.agregado() for acumulador in grupo.values()]
    agregados.sort(key=lambda item: (-item.coste_usd, -item.llamadas, item.clave or ""))
    return agregados


def _llamada_de(row: sqlite3.Row) -> LlamadaRegistrada:
    coste = row["cost_usd"]
    return LlamadaRegistrada(
        momento=datetime.fromisoformat(row["ts"]),
        proposito=row["purpose"],
        proveedor=row["provider"],
        modelo=row["model"],
        nivel=row["tier"],
        esfuerzo=row["effort"],
        escalada=bool(row["escalated"]),
        lote=bool(row["batch"]),
        input_tokens=row["input_tokens"],
        output_tokens=row["output_tokens"],
        cache_read_tokens=row["cache_read_tokens"],
        cache_write_tokens=row["cache_write_tokens"],
        coste_usd=None if coste is None else Decimal(str(coste)),
        duracion_s=row["duration_s"],
    )


_COLUMNAS_NUEVAS: tuple[tuple[str, str], ...] = (
    ("cache_write_1h_tokens", "INTEGER"),
    ("tier", "TEXT"),
    ("escalated", "INTEGER NOT NULL DEFAULT 0"),
    ("batch", "INTEGER NOT NULL DEFAULT 0"),
    ("effort", "TEXT"),
    ("duration_s", "REAL"),
    ("turn_id", "TEXT"),
)


class ConsumoStore:
    """SQLite log of LLM calls (same database file as the cases)."""

    def __init__(self, db_path: str, *, precios: TablaPrecios | None = None) -> None:
        self.db_path = str(Path(db_path))
        self._precios = precios
        self._lock = RLock()
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = abrir_sqlite(self.db_path, timeout=30.0, check_same_thread=False, filas=True)
        with self._lock, self._conn:
            asegurar_esquema(self._conn, "consumo")  # migrations (asistente/plataforma)
            # Token columns are NULL when the API reported no usage; cost_usd is
            # NULL whenever the cost is unknown. cost_usd is an operational
            # estimate (REAL so SQLite can add it up), not an accounting figure.
            self._conn.execute("""
                CREATE TABLE IF NOT EXISTS llm_usage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    user_id TEXT,
                    case_id TEXT,
                    purpose TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    input_tokens INTEGER,
                    output_tokens INTEGER,
                    cache_read_tokens INTEGER,
                    cache_write_tokens INTEGER,
                    cost_usd REAL
                )
                """)
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_llm_usage_ts ON llm_usage(ts)")
            # Columns added after the first release: routing tier, escalation, batch, 1-hour cache writes; then the
            # requested effort, the call's duration and its turn (migration 2 of ``consumo``).
            existentes = {row[1] for row in self._conn.execute("PRAGMA table_info(llm_usage)")}
            for columna, tipo in _COLUMNAS_NUEVAS:
                if columna not in existentes:
                    self._conn.execute(f"ALTER TABLE llm_usage ADD COLUMN {columna} {tipo}")
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_llm_usage_turn ON llm_usage(turn_id)")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def precios(self) -> TablaPrecios:
        return self._precios or cargar_precios()

    def registrar(
        self,
        usage: Usage,
        *,
        user_id: str | None = None,
        case_id: str | None = None,
        ts: datetime | None = None,
        turn_id: str | None = None,
        effort: str | None = None,
        duration_s: float | None = None,
    ) -> Decimal | None:
        """Record one call and return its cost (None when unknown).

        ``effort`` is the reasoning effort the call asked for (None: the provider's default or no such setting);
        ``duration_s`` its wall-clock time; ``turn_id`` the turn it was made for (see :func:`contexto_consumo`).
        """
        coste = calcular_coste(usage, self.precios())
        tokens: tuple[int | None, ...] = (
            (
                usage.input_tokens,
                usage.output_tokens,
                usage.cache_read_tokens,
                usage.cache_write_tokens,
                usage.cache_write_1h_tokens,
            )
            if usage.reported
            else (None, None, None, None, None)
        )
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO llm_usage (ts, user_id, case_id, purpose, provider, model, input_tokens, output_tokens,"
                " cache_read_tokens, cache_write_tokens, cache_write_1h_tokens, cost_usd, tier, escalated, batch,"
                " effort, duration_s, turn_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    _ts(ts or datetime.now(UTC)),
                    user_id,
                    case_id,
                    usage.purpose,
                    usage.provider,
                    usage.model,
                    *tokens,
                    None if coste is None else float(coste),
                    usage.tier or None,
                    int(usage.escalated),
                    int(usage.batch),
                    effort or None,
                    None if duration_s is None else round(duration_s, 3),
                    turn_id,
                ),
            )
        return coste

    def coste_del_dia(self, dia: date, *, user_id: str | None = None) -> Decimal:
        """Known cost of the calls made on ``dia`` (Europe/Madrid), optionally of one user."""
        sql = "SELECT COALESCE(SUM(cost_usd), 0) FROM llm_usage WHERE ts >= ? AND ts < ?"
        params: list[Any] = [_ts(_inicio_del_dia(dia)), _ts(_inicio_del_dia(dia + timedelta(days=1)))]
        if user_id is not None:
            sql += " AND user_id = ?"
            params.append(user_id)
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
        return Decimal(str(row[0])).quantize(_TOTAL_DECIMALES)

    def _filas(self, desde: date, hasta: date) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(
                "SELECT * FROM llm_usage WHERE ts >= ? AND ts < ? ORDER BY ts, id",
                (_ts(_inicio_del_dia(desde)), _ts(_inicio_del_dia(hasta + timedelta(days=1)))),
            ).fetchall()

    @staticmethod
    def _clave(row: sqlite3.Row, por: Dimension) -> str | None:
        if por == "dia":
            return hoy_madrid(datetime.fromisoformat(row["ts"])).isoformat()
        column = {"usuario": "user_id", "caso": "case_id", "proposito": "purpose", "modelo": "model"}[por]
        value = row[column]
        return None if value is None else str(value)

    def agregar(self, por: Dimension, *, desde: date, hasta: date) -> list[Agregado]:
        """Totals grouped by day / user / case / purpose, for days ``desde``..``hasta`` inclusive."""
        agregados: list[Agregado] = getattr(self.resumen(desde=desde, hasta=hasta, por=(por,)), _CAMPO[por])
        return agregados

    def resumen(
        self,
        *,
        desde: date,
        hasta: date,
        por: Sequence[Dimension] = ("proposito", "dia", "usuario", "caso", "modelo"),
    ) -> ResumenConsumo:
        """Overall total plus the requested breakdowns, for ``desde``..``hasta`` inclusive."""
        total = _Acumulador(None)
        grupos: dict[Dimension, dict[str | None, _Acumulador]] = {dimension: {} for dimension in por}
        for row in self._filas(desde, hasta):
            total.sumar(row)
            for dimension, grupo in grupos.items():
                clave = self._clave(row, dimension)
                grupo.setdefault(clave, _Acumulador(clave)).sumar(row)
        resumen = ResumenConsumo(desde=desde, hasta=hasta, total=total.agregado())
        for dimension, grupo in grupos.items():
            # Days in order; everything else by cost (then calls), biggest first.
            if dimension == "dia":
                agregados = sorted((a.agregado() for a in grupo.values()), key=lambda item: item.clave or "")
            else:
                agregados = _ordenados(grupo)
            setattr(resumen, _CAMPO[dimension], agregados)
        return resumen

    def coste_de_turno(self, turno_id: str) -> Decimal | None:
        """Known cost of one turn's (or job's) calls so far; None when none of them has a known cost. Cheaper than
        :meth:`resumen_turno` for a running total (the durable turns and «Encargos» read it while they run)."""
        with self._lock:
            row = self._conn.execute(
                "SELECT SUM(cost_usd) FROM llm_usage WHERE turn_id = ? AND cost_usd IS NOT NULL", (turno_id,)
            ).fetchone()
        return None if row is None or row[0] is None else Decimal(str(row[0])).quantize(_TOTAL_DECIMALES)

    def resumen_turno(self, turno_id: str) -> ResumenTurno | None:
        """Every call recorded for one turn (``turn_id``), with its totals; None when the log has none."""
        with self._lock:
            filas = self._conn.execute(
                "SELECT * FROM llm_usage WHERE turn_id = ? ORDER BY ts, id", (turno_id,)
            ).fetchall()
        if not filas:
            return None
        total = _Acumulador(None)
        por_proposito: dict[str | None, _Acumulador] = {}
        por_modelo: dict[str | None, _Acumulador] = {}
        for row in filas:
            total.sumar(row)
            por_proposito.setdefault(row["purpose"], _Acumulador(row["purpose"])).sumar(row)
            por_modelo.setdefault(row["model"], _Acumulador(row["model"])).sumar(row)
        llamadas = [_llamada_de(row) for row in filas]
        medidas = [llamada for llamada in llamadas if llamada.duracion_s is not None]
        inicio = min((ll.momento - timedelta(seconds=ll.duracion_s or 0.0) for ll in medidas), default=None)
        fin = max((ll.momento for ll in medidas), default=None)
        return ResumenTurno(
            turno_id=turno_id,
            user_id=next((row["user_id"] for row in filas if row["user_id"] is not None), None),
            case_id=next((row["case_id"] for row in filas if row["case_id"] is not None), None),
            inicio=inicio,
            fin=fin,
            transcurrido_s=None if inicio is None or fin is None else round((fin - inicio).total_seconds(), 3),
            total=total.agregado(),
            por_proposito=_ordenados(por_proposito),
            por_modelo=_ordenados(por_modelo),
            llamadas=llamadas,
        )


_CAMPO: dict[Dimension, str] = {
    "dia": "por_dia",
    "usuario": "por_usuario",
    "caso": "por_caso",
    "proposito": "por_proposito",
    "modelo": "por_modelo",
}


@lru_cache(maxsize=4)
def _almacen(db_path: str) -> ConsumoStore:
    return ConsumoStore(db_path)


def almacen_por_defecto() -> ConsumoStore:
    """The process-wide store on the cases database (``DECISION_STATE_DB_PATH``)."""
    return _almacen(settings.DECISION_STATE_DB_PATH)


def anonimizar_consumo(db_path: str, *, user_id: str, case_ids: Sequence[str] = ()) -> int:
    """Detach the usage log from an erased account: its rows keep tokens and cost (the operator's totals)
    but lose the user and case identifiers. Returns the rows changed; 0 when there is no log yet."""
    if not Path(db_path).exists():
        return 0
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        existe = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'llm_usage'").fetchone()
        if existe is None:
            return 0
        ids = list(case_ids)
        marcas = ", ".join("?" for _ in ids)
        condicion = "user_id = ?" + (f" OR case_id IN ({marcas})" if ids else "")
        with conn:
            cursor = conn.execute(
                f"UPDATE llm_usage SET user_id = NULL, case_id = NULL WHERE {condicion}", (user_id, *ids)
            )
        return cursor.rowcount
    finally:
        conn.close()


# --- Budget -------------------------------------------------------------------


class PresupuestoAgotadoError(ProviderError):
    """A spend limit was reached; the message (Spanish) is meant for the user.

    A :class:`ProviderError` so that code which already degrades when the model
    is unavailable (verifier, planner, researchers) keeps doing so; it is not
    retryable. ``se_restablece`` is None for the per-question cap, which simply
    starts again with the next question.
    """

    def __init__(self, message: str, *, limite: Limite, se_restablece: datetime | None = None) -> None:
        super().__init__(message, retryable=False)
        self.limite: Limite = limite
        self.se_restablece = se_restablece


def _decimal_opcional(nombre: str, valor: str) -> Decimal | None:
    texto = valor.strip()
    if not texto:
        return None
    try:
        numero = Decimal(texto)
    except InvalidOperation:
        numero = Decimal("NaN")
    if not numero.is_finite() or numero <= 0:
        raise ValueError(f"{nombre} debe ser un importe en USD mayor que cero (o vacío para no limitar), no {valor!r}.")
    return numero


def _entero_opcional(nombre: str, valor: str) -> int | None:
    texto = valor.strip()
    if not texto:
        return None
    try:
        numero = int(texto)
    except ValueError:
        numero = 0
    if numero < 1:
        raise ValueError(f"{nombre} debe ser un entero mayor que cero (o vacío para no limitar), no {valor!r}.")
    return numero


def _formato_reinicio(momento: datetime) -> str:
    local = momento.astimezone(_zona())
    return f"el {local:%d/%m/%Y} a las {local:%H:%M} (hora peninsular española)"


@dataclass(frozen=True)
class Presupuesto:
    """Optional spend limits; None = no limit.

    The USD limits add up the KNOWN cost of the day's calls (Europe/Madrid day):
    calls to a model without a price do not count towards them.
    """

    store: ConsumoStore
    diario_usd: Decimal | None = None
    diario_por_usuario_usd: Decimal | None = None
    max_llamadas_por_pregunta: int | None = None

    @classmethod
    def desde_settings(cls, store: ConsumoStore) -> Presupuesto:
        """Limits from ``LLM_DAILY_BUDGET_USD``, ``LLM_DAILY_BUDGET_USD_PER_USER`` and
        ``LLM_MAX_CALLS_PER_QUESTION``. Raises ValueError on a value that is not a positive number."""
        return cls(
            store=store,
            diario_usd=_decimal_opcional("LLM_DAILY_BUDGET_USD", settings.LLM_DAILY_BUDGET_USD),
            diario_por_usuario_usd=_decimal_opcional(
                "LLM_DAILY_BUDGET_USD_PER_USER", settings.LLM_DAILY_BUDGET_USD_PER_USER
            ),
            max_llamadas_por_pregunta=_entero_opcional(
                "LLM_MAX_CALLS_PER_QUESTION", settings.LLM_MAX_CALLS_PER_QUESTION
            ),
        )

    @property
    def limita_en_usd(self) -> bool:
        return self.diario_usd is not None or self.diario_por_usuario_usd is not None

    def comprobar(
        self,
        user_id: str | None,
        case_id: str | None,
        *,
        llamadas_en_pregunta: int = 0,
        ahora: datetime | None = None,
    ) -> None:
        """Raise :class:`PresupuestoAgotadoError` if one more call is not allowed.

        ``llamadas_en_pregunta`` is how many calls the current question has
        already made. ``case_id`` is accepted for symmetry with the usage log;
        there is no per-case limit.
        """
        del case_id
        if self.max_llamadas_por_pregunta is not None and llamadas_en_pregunta >= self.max_llamadas_por_pregunta:
            raise PresupuestoAgotadoError(
                f"Esta consulta ha alcanzado el máximo de {self.max_llamadas_por_pregunta} llamadas al modelo de IA "
                "por pregunta. El límite se aplica a cada pregunta por separado: puedes volver a preguntar ahora "
                "mismo, mejor con una consulta más concreta.",
                limite="llamadas_por_pregunta",
            )
        if not self.limita_en_usd:
            return
        dia = hoy_madrid(ahora)
        reinicio = _inicio_del_dia(dia + timedelta(days=1))
        if self.diario_usd is not None and self.store.coste_del_dia(dia) >= self.diario_usd:
            raise PresupuestoAgotadoError(
                "El servicio ha alcanzado su límite diario de gasto en modelos de IA. "
                f"Se restablece {_formato_reinicio(reinicio)}.",
                limite="diario",
                se_restablece=reinicio,
            )
        if (
            self.diario_por_usuario_usd is not None
            and user_id is not None
            and self.store.coste_del_dia(dia, user_id=user_id) >= self.diario_por_usuario_usd
        ):
            raise PresupuestoAgotadoError(
                f"Has alcanzado tu límite diario de uso de modelos de IA. Se restablece {_formato_reinicio(reinicio)}.",
                limite="diario_por_usuario",
                se_restablece=reinicio,
            )


# --- Per-question context -----------------------------------------------------


class TurnoCanceladoError(BaseException):
    """The question was cancelled (its client went away): no further model call is made for it.

    A ``BaseException``, like ``asyncio.CancelledError``: the agent and the brain swallow ``Exception`` in many
    places so that one failing piece never breaks the answer, and a cancellation must not be swallowed there.
    """


def nuevo_turno_id() -> str:
    """A fresh turn id: random, so it says nothing about the user or the question."""
    return uuid.uuid4().hex


@dataclass
class ContextoConsumo:
    """Who a question is for, which turn it is, how many model calls it has made so far and whether it was cancelled.

    ``turno_id`` goes into every row of ``llm_usage`` the question writes, so one turn's calls can be read back
    together (:meth:`ConsumoStore.resumen_turno`). ``cancelacion`` is the question's cancellation token: once set,
    every metered call made for the question raises :class:`TurnoCanceladoError` before it starts (the threads it
    fans out to share the same context object, so they stop too).
    """

    user_id: str | None = None
    case_id: str | None = None
    turno_id: str | None = None
    llamadas: int = 0
    cancelacion: Event | None = field(default=None, repr=False, compare=False)
    _lock: Lock = field(default_factory=Lock, repr=False, compare=False)

    def comprobar_cancelacion(self) -> None:
        """Raise :class:`TurnoCanceladoError` if the question was cancelled."""
        if self.cancelacion is not None and self.cancelacion.is_set():
            raise TurnoCanceladoError("la pregunta se ha cancelado")


_CONTEXTO: ContextVar[ContextoConsumo | None] = ContextVar("consumo_contexto", default=None)
# Where the usage reported by the provider during the current metered call lands.
_CAPTURA: ContextVar[list[Usage] | None] = ContextVar("consumo_captura", default=None)


@contextmanager
def contexto_consumo(
    *,
    user_id: str | None = None,
    case_id: str | None = None,
    cancelacion: Event | None = None,
    turno_id: str | None = None,
) -> Generator[ContextoConsumo]:
    """Attribute the model calls made inside the block to one user question.

    For providers that live longer than a question (the API builds its agent
    once): every :class:`MeteredProvider` call made inside the block is recorded
    with this user / case / turn and counted against the per-question cap. It is
    a context variable: code that fans out to threads must run them inside a copy
    of the context (``contextvars.copy_context()``) or their calls are recorded
    without user / case / turn and outside the cap.

    The block is one turn: its id is ``turno_id``, else the enclosing block's (a
    capability that opens its own block inside a chat turn stays in that turn),
    else a new one (:func:`nuevo_turno_id`). The entry points open the block
    (the chat API, the evaluation runner), so the agent loops and the brain never
    carry the id. ``cancelacion`` is the question's cancellation token (see
    :class:`ContextoConsumo`).
    """
    exterior = _CONTEXTO.get()
    turno = turno_id or (exterior.turno_id if exterior is not None else None) or nuevo_turno_id()
    contexto = ContextoConsumo(user_id=user_id, case_id=case_id, turno_id=turno, cancelacion=cancelacion)
    token = _CONTEXTO.set(contexto)
    try:
        yield contexto
    finally:
        _CONTEXTO.reset(token)


def _capturar(usage: Usage) -> None:
    captura = _CAPTURA.get()
    if captura is not None:
        captura.append(usage)


def _usage_de_turno(turn: Any, provider: LLMProvider) -> Usage | None:
    """Usage from ``ModelTurn.usage``, for providers without an ``on_usage`` hook."""
    datos = getattr(turn, "usage", None)
    if not isinstance(datos, dict) or not datos:
        return None

    def numero(clave: str) -> int:
        valor = datos.get(clave)
        return valor if isinstance(valor, int) and not isinstance(valor, bool) and valor > 0 else 0

    return Usage(
        provider=provider.name,
        model=provider.model,
        input_tokens=numero("input_tokens"),
        output_tokens=numero("output_tokens"),
        cache_read_tokens=numero("cache_read_input_tokens"),
        cache_write_tokens=numero("cache_creation_input_tokens"),
    )


def _instalar_captura(provider: Any) -> None:
    """Point ``provider.on_usage`` at :func:`_capturar`, once, keeping a hook someone else set."""
    if not hasattr(provider, "on_usage"):
        return
    previo = provider.on_usage
    if previo is None:
        provider.on_usage = _capturar
    elif previo is not _capturar and not getattr(previo, "captura_consumo", False):

        def ambos(usage: Usage) -> None:
            previo(usage)
            _capturar(usage)

        ambos.captura_consumo = True  # ty: ignore[missing-attribute]  # flag stored on the function object, which type checkers do not model
        provider.on_usage = ambos


# --- Metering wrapper ---------------------------------------------------------


@dataclass(frozen=True)
class _Destino:
    """Who and which turn one metered call is recorded for, read once when the call starts."""

    user_id: str | None
    case_id: str | None
    turno_id: str | None


class MeteredProvider:
    """An ``LLMProvider`` that checks the budget before each call and records it after.

    Results (and exceptions) are exactly those of the wrapped provider; the only
    added behaviour is :class:`PresupuestoAgotadoError` when a limit is reached.

    ``user_id`` / ``case_id`` / the turn and the per-question call count come
    from the active :func:`contexto_consumo` when there is one. Without it they
    come from this wrapper: build one wrapper per question (it is one turn), or
    pass ``compartido=True`` for a long-lived wrapper, in which case calls made
    outside a context are recorded without user / case / turn and are not subject
    to the per-question cap (a counter that never resets would end up blocking
    every call).

    Each row also gets the effort the served provider was asked for and the
    call's wall-clock time.

    Routing: the purpose picks the model through the routing table
    (:mod:`asistente.nucleo.agent.enrutado`); with no routing setting it is the
    wrapped provider's own model, as before. ``complete_json`` retries an output
    that fails its validation once on the next tier, when that tier is another model.
    """

    def __init__(
        self,
        provider: LLMProvider,
        store: ConsumoStore,
        *,
        user_id: str | None = None,
        case_id: str | None = None,
        purpose: str,
        presupuesto: Presupuesto | None = None,
        compartido: bool = False,
        _contexto: ContextoConsumo | None = None,
        _ruta: enrutado.Ruta | None = None,
        _escalado: bool = False,
    ) -> None:
        self._base = provider
        self._store = store
        self._presupuesto = presupuesto
        self._compartido = compartido
        self._propio = _contexto or ContextoConsumo(
            user_id=user_id, case_id=case_id, turno_id=None if compartido else nuevo_turno_id()
        )
        self._avisados: set[str] = set()
        self._escalado = _escalado
        self.purpose = purpose
        self.ruta = _ruta or enrutado.resolver(purpose, proveedor=provider.name)
        # The provider that serves this purpose: the wrapped one, or a sibling on another model.
        self._provider: LLMProvider = enrutado.aplicar(provider, self.ruta)
        self.name = self._provider.name
        self.model = self._provider.model
        # Providers with an ``on_usage`` hook report every API call they make
        # (a call may be more than one request); the others are measured from
        # ``ModelTurn.usage``. The hook is the same function for every wrapper,
        # so two wrappers can share one provider.
        _instalar_captura(self._provider)

    def __getattr__(self, name: str) -> Any:
        # Anything else (e.g. ``effort``) is the wrapped provider's.
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._provider, name)

    @property
    def wrapped(self) -> LLMProvider:
        """The provider that actually serves this purpose (after routing)."""
        return self._provider

    def _hermano(self, purpose: str, *, ruta: enrutado.Ruta | None = None, escalado: bool = False) -> MeteredProvider:
        return MeteredProvider(
            self._base,
            self._store,
            purpose=purpose,
            presupuesto=self._presupuesto,
            compartido=self._compartido,
            _contexto=self._propio,
            _ruta=ruta,
            _escalado=escalado,
        )

    def con_proposito(self, purpose: str) -> MeteredProvider:
        """A sibling wrapper recording under another purpose (same budget and question counter).

        It is routed for its own purpose, from the same base provider.
        """
        return self._hermano(purpose)

    @property
    def es_escalado(self) -> bool:
        """Whether this wrapper is the one-off retry of another tier's invalid output."""
        return self._escalado

    def escalado(self) -> MeteredProvider | None:
        """A sibling on the next tier up that runs another model, or None.

        None when escalation is off, when this wrapper already is the escalation (it
        happens once) or when no tier above resolves to a different model.
        """
        if self._escalado:
            return None
        ruta = enrutado.siguiente(
            self.ruta,
            proveedor=self._base.name,
            modelo_base=self._base.model,
            effort_base=getattr(self._provider, "effort", None),
        )
        return None if ruta is None else self._hermano(self.purpose, ruta=ruta, escalado=True)

    def nueva_pregunta(self, *, user_id: str | None = None, case_id: str | None = None) -> None:
        """Start counting a new question (a new turn) on this wrapper (when no :func:`contexto_consumo` is used)."""
        with self._propio._lock:
            self._propio.user_id = user_id
            self._propio.case_id = case_id
            self._propio.turno_id = nuevo_turno_id()
            self._propio.llamadas = 0

    @property
    def effort(self) -> str | None:
        """The reasoning effort the served provider asks for; None when it has no such setting."""
        effort = getattr(self._provider, "effort", None)
        return effort if isinstance(effort, str) and effort else None

    def _contexto_activo(self) -> tuple[ContextoConsumo, bool]:
        """The context to charge and whether its call count is per question."""
        ambiente = _CONTEXTO.get()
        if ambiente is not None:
            return ambiente, True
        return self._propio, not self._compartido

    def comprobar_presupuesto(self) -> None:
        """Raise :class:`PresupuestoAgotadoError` if the daily limits leave no room (no call is counted).

        For work that is paid for outside a call, like a batch about to be submitted.
        """
        if self._presupuesto is None:
            return
        contexto, _ = self._contexto_activo()
        self._presupuesto.comprobar(contexto.user_id, contexto.case_id, llamadas_en_pregunta=0)

    def registrar_externo(self, usage: Usage) -> Decimal | None:
        """Record usage billed outside :meth:`_medir` (e.g. one result of a batch); returns its cost.

        Keeps ``usage.purpose`` / ``usage.tier`` when set, else this wrapper's.
        """
        contexto, _ = self._contexto_activo()
        etiquetada = replace(
            usage,
            purpose=usage.purpose or self.purpose,
            tier=usage.tier or self.ruta.nivel,
        )
        try:
            return self._store.registrar(
                etiquetada,
                user_id=contexto.user_id,
                case_id=contexto.case_id,
                turn_id=contexto.turno_id,
                effort=self.effort,
            )
        except Exception:  # bookkeeping never breaks the work it measures
            logger.warning("could not record LLM usage", exc_info=True)
            return None

    def _medir[T](self, llamada: Callable[[], T], usage_de: Callable[[T], Usage | None] | None = None) -> T:
        contexto, cuenta = self._contexto_activo()
        # A cancelled question makes no further call (nothing is spent on an answer nobody will read).
        contexto.comprobar_cancelacion()
        with contexto._lock:
            user_id, case_id, turno_id = contexto.user_id, contexto.case_id, contexto.turno_id
            if self._presupuesto is not None:
                self._presupuesto.comprobar(user_id, case_id, llamadas_en_pregunta=contexto.llamadas if cuenta else 0)
            contexto.llamadas += 1
        destino = _Destino(user_id=user_id, case_id=case_id, turno_id=turno_id)
        captura: list[Usage] = []
        token = _CAPTURA.set(captura)
        inicio = reloj.perf_counter()
        try:
            resultado = llamada()
        except BaseException:
            _CAPTURA.reset(token)
            # A failed call may still have billed requests (e.g. the first of two).
            self._registrar(captura, destino, reloj.perf_counter() - inicio)
            raise
        duracion = reloj.perf_counter() - inicio
        _CAPTURA.reset(token)
        if not captura:
            usage = usage_de(resultado) if usage_de is not None else None
            # The call happened even if nobody said how big it was.
            captura.append(usage or Usage(provider=self.name, model=self.model, reported=False))
        self._registrar(captura, destino, duracion)
        return resultado

    def _registrar(self, usages: list[Usage], destino: _Destino, duracion: float) -> None:
        """Record the requests one call billed. The call's duration goes on its LAST row only (the others get
        None), so adding up the durations of a turn never counts a call twice."""
        effort = self.effort
        for indice, usage in enumerate(usages):
            etiquetada = replace(
                usage,
                purpose=self.purpose,
                tier=self.ruta.nivel,
                escalated=usage.escalated or self._escalado,
            )
            try:
                coste = self._store.registrar(
                    etiquetada,
                    user_id=destino.user_id,
                    case_id=destino.case_id,
                    turn_id=destino.turno_id,
                    effort=effort,
                    duration_s=duracion if indice == len(usages) - 1 else None,
                )
            except Exception:  # the answer is already paid for: never lose it over bookkeeping
                logger.warning("could not record LLM usage", exc_info=True)
                continue
            if (
                coste is None
                and self._presupuesto is not None
                and self._presupuesto.limita_en_usd
                and usage.model not in self._avisados
            ):
                self._avisados.add(usage.model)
                logger.warning(
                    "LLM call to %s/%s recorded without cost (no usage data or no price in the table): "
                    "it does not count towards the daily USD limits.",
                    usage.provider,
                    usage.model,
                )

    def start(
        self,
        *,
        system: str,
        tools: list[ToolSpec],
        history: list[dict[str, str]],
        user_message: str,
    ) -> MeteredConversation:
        conversation = self._provider.start(system=system, tools=tools, history=history, user_message=user_message)
        return MeteredConversation(self, conversation)

    def complete_json(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any],
        schema_name: str,
        attachments: Sequence[Attachment] | None = None,
        validar: enrutado.Validador | None = None,
    ) -> dict[str, Any]:
        """The wrapped provider's ``complete_json``, metered, with one escalation.

        When escalation is possible (another model on the next tier), an output that
        is unusable (``ProviderError`` with ``salida_invalida``), that does not match
        ``schema``, or that ``validar`` (the caller's deterministic check: a reason, or
        None when it passes) rejects is asked again ONCE on that tier. Otherwise the
        first answer is returned (or the error raised) exactly as before.
        """
        # ``attachments`` is only forwarded when given, so providers written
        # before it existed keep working.
        extra: dict[str, Any] = {} if attachments is None else {"attachments": attachments}

        def llamar() -> dict[str, Any]:
            return self._medir(
                lambda: self._provider.complete_json(
                    system=system, user=user, schema=schema, schema_name=schema_name, **extra
                )
            )

        try:
            datos = llamar()
        except ProviderError as exc:
            superior = self.escalado() if exc.salida_invalida else None
            if superior is None:
                raise
            logger.info("Escalating %s from %s to %s: %s", self.purpose, self.model, superior.model, exc)
            return superior.complete_json(
                system=system, user=user, schema=schema, schema_name=schema_name, attachments=attachments
            )
        superior = self.escalado()
        if superior is None:
            return datos
        fallo = enrutado.fallo_de_salida(datos, schema, [validar] if validar is not None else [])
        if fallo is None:
            return datos
        logger.info("Escalating %s from %s to %s: %s", self.purpose, self.model, superior.model, fallo)
        return superior.complete_json(
            system=system, user=user, schema=schema, schema_name=schema_name, attachments=attachments
        )


class MeteredConversation:
    """A conversation whose every ``step`` is budget-checked and recorded."""

    def __init__(self, metered: MeteredProvider, conversation: Conversation) -> None:
        self._metered = metered
        self._conversation = conversation

    def step(self, *, allow_tools: bool = True, on_text: TextCallback | None = None) -> ModelTurn:
        return self._metered._medir(
            lambda: self._conversation.step(allow_tools=allow_tools, on_text=on_text),
            lambda turn: _usage_de_turno(turn, self._metered.wrapped),
        )

    def add_tool_results(self, results: list[ToolResult]) -> None:
        self._conversation.add_tool_results(results)

    def add_user_message(self, text: str) -> None:
        self._conversation.add_user_message(text)


def medir(provider: LLMProvider, purpose: str, *, ruta: enrutado.Ruta | None = None) -> MeteredProvider:
    """Wrap a long-lived provider with the default store and the limits from settings.

    For the places that build a provider once per process. Attribute each
    question with :func:`contexto_consumo` around the code that answers it.
    ``ruta`` pins the route instead of resolving it from the purpose (e.g. a model
    chosen explicitly for one run, which routing must not replace).
    """
    store = almacen_por_defecto()
    return MeteredProvider(
        provider,
        store,
        purpose=purpose,
        presupuesto=Presupuesto.desde_settings(store),
        compartido=True,
        _ruta=ruta,
    )
