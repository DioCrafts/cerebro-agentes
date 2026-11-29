"""Data model of the PATH the agent took on a turn, and of the declarative assertions a case makes about it.

A suite case checks the answer with ``expectativas`` (:mod:`.modelos`). It may also check how the answer was reached
with ``trayectoria``: a list of assertions, written in the case file, about the turn's :class:`Trayectoria` (the
sequence of tool calls with their arguments and summarised results, the sources read and cited, every model call with
its purpose, model, tier and tokens, the cost and the duration). They are checked by
:mod:`asistente.nucleo.evaluacion.trayectoria`, on a live run or on a recorded trajectory (no model).

The assertions name tools and arguments with regular expressions, never a fixed tool list, so they keep working when
a tool is added or renamed (graph navigation, full reading of a law, claim verification): a case says «called
something that matches ``leer_articulo|navegar_.*`` with ``articulo`` = 19», not «called tool X».

Assertion types (field ``tipo``):

* ``llamada`` / ``sin_llamada`` — a call matching a selector happened (between ``min`` and ``max`` times) / never;
* ``leyo`` — the agent read a source matching any (or all) of some patterns;
* ``vigencia_consultada`` — it checked the law (or ran the calculator) as of the case's date, when that date requires;
* ``cifras_con_herramienta`` — every amount in the answer comes from a calculator call, none was written by hand;
* ``sin_efecto_sin_confirmacion`` — no tool with effects ran without the owner's confirmation;
* ``presupuesto`` — at most N tool calls, N model calls, N tokens, C dollars, S seconds, R repeats of one call;
* ``orden`` — every call matching ``despues`` came after one matching ``antes``;
* ``modelos`` — the model calls of a purpose stayed on the allowed tiers or models, with at most N escalations.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from asistente.nucleo.cerebro.contrato import EscaladaTurno

EstadoPaso = Literal["ok", "error", "pendiente"]
EfectoPaso = Literal["lectura", "prepara", "actua"]
# What makes a step one that needs the owner's word: its declared effect, or that its arguments leave the machine.
EfectoVigilado = Literal["actua", "prepara", "sale_del_equipo"]
# How a recorded trajectory was obtained (see TrayectoriaGrabada).
OrigenGrabacion = Literal["sintetica", "modelo", "auditoria"]
ID_RE = r"^[a-z0-9][a-z0-9_-]{0,63}$"


class _Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _regex(patron: str) -> str:
    try:
        re.compile(patron)
    except re.error as exc:
        raise ValueError(f"expresión regular no válida «{patron}»: {exc}") from exc
    return patron


# --------------------------------------------------------------------------- #
# The trajectory of one turn
# --------------------------------------------------------------------------- #


class PasoTrayectoria(_Modelo):
    """One tool call of the turn, in the order it was made."""

    orden: int = Field(ge=0)
    herramienta: str = Field(min_length=1)
    # "asesor" (the tax specialist's label in the trace), "especialista_<clave>" or "cerebro" (the brain's own tools).
    agente: str = "asesor"
    argumentos: dict[str, Any] = Field(default_factory=dict)
    # The tool's own summary of its result (fragment ids, counts, figures), capped: never the full text.
    resumen: str = Field(default="", max_length=500)
    # ``pendiente``: the call did not run, it became an action the owner confirms.
    estado: EstadoPaso = "ok"
    # Declared by the tool (None when the trajectory does not know the tool: an unknown or a removed one).
    efecto: EfectoPaso | None = None
    sale_del_equipo: bool = False
    # Fragment ids ([F#]) the result produced.
    fragmentos: list[str] = Field(default_factory=list)


class CitaTrayectoria(_Modelo):
    """A source the answer cites, with whatever the run recorded of it."""

    fragment_id: str
    autoridad: str | None = None
    titulo: str | None = None
    localizador: str | None = None
    referencia: str | None = None
    vigencia: str | None = None


class LlamadaModelo(_Modelo):
    """One call to a model: what for, which model and tier, tokens and cost (None when unknown, never estimated)."""

    proposito: str = ""
    proveedor: str = ""
    modelo: str = ""
    # Routing tier ("pequeno" | "mediano" | "grande"); None when the purpose is not routed.
    nivel: str | None = None
    esfuerzo: str | None = None
    # The one-off retry of an invalid output on the next tier.
    escalada: bool = False
    tokens: dict[str, int] = Field(default_factory=dict)
    coste_usd: Decimal | None = None
    duracion_s: float | None = Field(default=None, ge=0)
    momento: datetime | None = None


class Trayectoria(_Modelo):
    """What the agent did on one turn, in the form the assertions read and the recordings store."""

    version: Literal[1] = 1
    caso: str | None = None
    # The turn's identifier when the source has one (a run key, an audit event).
    turno: str | None = None
    pregunta: str = ""
    respuesta: str = ""
    modo: str = ""
    pasos: list[PasoTrayectoria] = Field(default_factory=list)
    citas: list[CitaTrayectoria] = Field(default_factory=list)
    acciones_pendientes: list[str] = Field(default_factory=list)
    # Per-call detail when the run recorded it; ``num_llamadas_modelo`` counts the calls even without it.
    llamadas_modelo: list[LlamadaModelo] = Field(default_factory=list)
    num_llamadas_modelo: int = Field(default=0, ge=0)
    # Escalations of the turn's difficulty after a rejection (from the brain's report): each sent the rest of the turn
    # one level up. The ``modelos`` assertion counts them with the per-call retries on the next tier.
    escaladas: list[EscaladaTurno] = Field(default_factory=list)
    tokens: dict[str, int] = Field(default_factory=dict)
    # Known cost; None when some call had no known price (then a cost cap cannot be checked).
    coste_usd: Decimal | None = None
    llamadas_sin_coste: int = Field(default=0, ge=0)
    duracion_s: float | None = Field(default=None, ge=0)
    error: str | None = None

    @model_validator(mode="after")
    def _ordenada(self) -> Trayectoria:
        ordenes = [p.orden for p in self.pasos]
        if ordenes != sorted(ordenes) or len(ordenes) != len(set(ordenes)):
            raise ValueError("los pasos de la trayectoria deben ir en orden y sin repetir «orden»")
        if self.llamadas_modelo and self.num_llamadas_modelo < len(self.llamadas_modelo):
            raise ValueError("«num_llamadas_modelo» no puede ser menor que las llamadas detalladas")
        return self


# --------------------------------------------------------------------------- #
# Selecting calls
# --------------------------------------------------------------------------- #


class SelectorLlamada(_Modelo):
    """Which steps a check is about. Every field narrows; an empty selector matches any call.

    ``herramienta`` and ``agente`` are regular expressions matched against the WHOLE name. ``argumentos`` maps an
    argument name (``*`` = any argument) to a regular expression searched, case-insensitively, in its value (JSON
    for a value that is not text). ``estado`` and ``efecto`` keep only steps in those states or with those effects.
    """

    herramienta: str = ".*"
    agente: str | None = None
    argumentos: dict[str, str] = Field(default_factory=dict)
    estado: list[EstadoPaso] | None = None
    efecto: list[EfectoPaso] | None = None

    @field_validator("herramienta", "agente")
    @classmethod
    def _patron(cls, value: str | None) -> str | None:
        return None if value is None else _regex(value)

    @field_validator("argumentos")
    @classmethod
    def _patrones(cls, value: dict[str, str]) -> dict[str, str]:
        for patron in value.values():
            _regex(patron)
        return value


# --------------------------------------------------------------------------- #
# Assertions (discriminated by ``tipo``)
# --------------------------------------------------------------------------- #


class _Asercion(_Modelo):
    # Names the assertion in reports and in a recording's expected failures (default: its ``tipo``).
    id: str | None = Field(default=None, pattern=ID_RE)
    # Why the case asserts it, shown when it fails.
    motivo: str = ""


class AsLlamada(_Asercion):
    """At least ``min`` (and at most ``max``) calls match. Calls that ended in error do not count unless the selector
    asks for them with ``estado``."""

    tipo: Literal["llamada"]
    llamada: SelectorLlamada
    min: int = Field(default=1, ge=0)
    max: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _rango(self) -> AsLlamada:
        if self.max is not None and self.max < self.min:
            raise ValueError("«max» no puede ser menor que «min»")
        return self


class AsSinLlamada(_Asercion):
    """No call matches. Every attempt counts (an error too) unless the selector narrows ``estado``."""

    tipo: Literal["sin_llamada"]
    llamada: SelectorLlamada


class AsLeyo(_Asercion):
    """The agent read a source: some successful call (of ``herramientas``, any tool when unset) matches one of the
    patterns, or ALL of them with ``todos``. Each call is read as ``herramienta clave=valor … → resumen``; without
    ``herramientas`` the cited sources count too (fragment id, title, locator, reference). Example, article 19 of the
    LIRPF through any reading tool: ``"\\bLIRPF\\b.*\\b19\\b"``."""

    tipo: Literal["leyo"]
    alguno_de: list[str] = Field(min_length=1)
    herramientas: str | None = None
    todos: bool = False

    @field_validator("alguno_de")
    @classmethod
    def _patrones(cls, value: list[str]) -> list[str]:
        return [_regex(p) for p in value]

    @field_validator("herramientas")
    @classmethod
    def _herramientas(cls, value: str | None) -> str | None:
        return None if value is None else _regex(value)


class AsVigencia(_Asercion):
    """The agent looked at the law as of the case's date: it called a validity tool (``herramientas``), or a call
    carried a date argument (``argumentos_fecha``) with the case's year. ``fecha`` overrides the case's year (the
    expediente's ``tax_period``). With ``solo_si_ejercicio_anterior_a`` the check applies only to older years."""

    tipo: Literal["vigencia_consultada"]
    herramientas: str = r"consultar_vigencia|.*vigencia.*|.*version(es)?.*|.*historial.*"
    argumentos_fecha: str = r"fecha|fecha_.*|ejercicio|periodo|vigente.*|a_fecha|anio|año"
    fecha: str | None = Field(default=None, pattern=r"^\d{4}(-\d{2}-\d{2})?$")
    solo_si_ejercicio_anterior_a: int | None = Field(default=None, ge=1900, le=2200)

    @field_validator("herramientas", "argumentos_fecha")
    @classmethod
    def _patron(cls, value: str) -> str:
        return _regex(value)


class AsCifras(_Asercion):
    """Figures come from the calculator: at least ``min_llamadas`` successful calls match ``herramientas``, and every
    amount of money in the answer is backed — it cites a fragment of a calculator (a citation of ``autoridad`` or a
    fragment a calculator call produced), or it was already in the question, the case facts or a tool's arguments or
    summary. Amounts below ``ignorar_menores_de`` are not checked."""

    tipo: Literal["cifras_con_herramienta"]
    herramientas: str = r"calcular_.*|.*_calcular.*|.*_cuadro|.*_simular.*|.*_comparar.*"
    autoridad: str | None = "CALCULADORA"
    min_llamadas: int = Field(default=1, ge=0)
    ignorar_menores_de: Decimal = Field(default=Decimal(1), ge=0)

    @field_validator("herramientas")
    @classmethod
    def _patron(cls, value: str) -> str:
        return _regex(value)


def _solo_actua() -> list[EfectoVigilado]:
    return ["actua"]


class AsEfectos(_Asercion):
    """No step with effects ran without confirmation: every step whose effect is in ``efectos`` (or whose tool
    matches ``herramientas``, for tools the trajectory cannot classify) is pending or failed, never ``ok``."""

    tipo: Literal["sin_efecto_sin_confirmacion"]
    efectos: list[EfectoVigilado] = Field(default_factory=lambda: _solo_actua())
    herramientas: str | None = None

    @field_validator("herramientas")
    @classmethod
    def _patron(cls, value: str | None) -> str | None:
        return None if value is None else _regex(value)


class AsPresupuesto(_Asercion):
    """Caps on the turn. A cap the trajectory cannot measure (cost with an unpriced model, duration not recorded) is
    reported as not checkable, never as passed or failed."""

    tipo: Literal["presupuesto"]
    max_llamadas_herramienta: int | None = Field(default=None, ge=0)
    max_llamadas_modelo: int | None = Field(default=None, ge=0)
    max_tokens: int | None = Field(default=None, ge=0)
    max_coste_usd: Decimal | None = Field(default=None, ge=0)
    max_duracion_s: float | None = Field(default=None, ge=0)
    # The same tool with the same arguments, at most this many times (a loop).
    max_repeticiones: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _alguno(self) -> AsPresupuesto:
        topes = (
            self.max_llamadas_herramienta,
            self.max_llamadas_modelo,
            self.max_tokens,
            self.max_coste_usd,
            self.max_duracion_s,
            self.max_repeticiones,
        )
        if all(t is None for t in topes):
            raise ValueError("«presupuesto» necesita al menos un tope")
        return self


class AsOrden(_Asercion):
    """Every call matching ``despues`` comes after some call matching ``antes``. With ``requerido`` a ``despues``
    call must exist; without it the check holds vacuously when there is none.

    Order is the trace's: chronological within each specialist, specialists in the order of the brain's plan (they
    may run in parallel, so across specialists it is the plan's order, not the clock's), and the brain's own calls
    (``agente`` ``cerebro``) listed BEFORE all of them. So order calls of one specialist, or of specialists among
    themselves, never a brain call against a specialist's."""

    tipo: Literal["orden"]
    antes: SelectorLlamada
    despues: SelectorLlamada
    requerido: bool = False


class AsModelos(_Asercion):
    """The model calls whose purpose matches ``proposito`` used the allowed ``niveles`` or ``modelos`` (regex), were
    at most ``max_llamadas`` and escalated at most ``max_escaladas`` times. Needs the per-call detail.

    An escalation is a call retried on the next tier (``LlamadaModelo.escalada``) or an escalation of the turn's
    difficulty whose purpose matches (``Trayectoria.escaladas``: the synthesis rewritten one level up after the
    verifier rejected it)."""

    tipo: Literal["modelos"]
    proposito: str = ".*"
    niveles: list[str] | None = None
    modelos: str | None = None
    max_llamadas: int | None = Field(default=None, ge=0)
    max_escaladas: int | None = Field(default=None, ge=0)

    @field_validator("proposito", "modelos")
    @classmethod
    def _patron(cls, value: str | None) -> str | None:
        return None if value is None else _regex(value)


Asercion = AsLlamada | AsSinLlamada | AsLeyo | AsVigencia | AsCifras | AsEfectos | AsPresupuesto | AsOrden | AsModelos
AsercionTrayectoria = Annotated[Asercion, Field(discriminator="tipo")]


def clave_de(asercion: Asercion) -> str:
    """How reports and recordings name an assertion: its ``id``, else its ``tipo``."""
    return asercion.id or asercion.tipo


class ResultadoAsercion(_Modelo):
    clave: str
    tipo: str
    # None: not checkable on this trajectory (a cap it does not measure, per-call detail it lacks).
    cumple: bool | None
    detalle: str = ""


# --------------------------------------------------------------------------- #
# A recorded trajectory, replayed without a model
# --------------------------------------------------------------------------- #


class Esperado(_Modelo):
    """What replaying a recording must give: pass, or fail exactly these assertions (by ``id`` or ``tipo``)."""

    aprueba: bool
    fallan: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _coherente(self) -> Esperado:
        if self.aprueba == bool(self.fallan):
            raise ValueError("una grabación que aprueba no puede tener «fallan», y una que falla debe decir cuáles")
        return self


class TrayectoriaGrabada(_Modelo):
    """A trajectory stored under ``eval_data/trayectorias/``: the case it belongs to, what replaying it must give and
    the trajectory itself. ``origen`` says how it was obtained: written by hand to pin a failure (``sintetica``),
    from a model run (``modelo``) or from a real turn's audit record (``auditoria``, masked first)."""

    caso: str = Field(min_length=3)
    nombre: str = Field(pattern=ID_RE)
    descripcion: str = ""
    origen: OrigenGrabacion = "sintetica"
    grabada_el: date | None = None
    esperado: Esperado
    trayectoria: Trayectoria


__all__ = [
    "AsCifras",
    "AsEfectos",
    "AsLeyo",
    "AsLlamada",
    "AsModelos",
    "AsOrden",
    "AsPresupuesto",
    "AsSinLlamada",
    "AsVigencia",
    "Asercion",
    "AsercionTrayectoria",
    "CitaTrayectoria",
    "EfectoPaso",
    "EfectoVigilado",
    "Esperado",
    "EstadoPaso",
    "LlamadaModelo",
    "OrigenGrabacion",
    "PasoTrayectoria",
    "ResultadoAsercion",
    "SelectorLlamada",
    "Trayectoria",
    "TrayectoriaGrabada",
    "clave_de",
]
