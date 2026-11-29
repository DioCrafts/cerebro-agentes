"""The shapes of the durable turns, the server-side conversations and the jobs (``encargos``).

These are also the API's response models (``asistente/plataforma/api/routers/turnos.py`` and ``encargos.py``),
so the frontend's types come from here through the OpenAPI schema (``make tipos``).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# en_curso: running (in this process or another one). terminado: it has its answer. fallido: it ended with an
# error event. cancelado: «Detener», or nobody came back within the disconnection margin. interrumpido: the
# process that ran it stopped (a restart, a crash) before it ended.
EstadoTurno = Literal["en_curso", "terminado", "fallido", "cancelado", "interrumpido"]
FINALES_TURNO: frozenset[str] = frozenset({"terminado", "fallido", "cancelado", "interrumpido"})

# Why a turn was cancelled: the user pressed «Detener», or its clients left and none came back in time.
MotivoCancelacion = Literal["detenido", "abandonado", "conversacion_borrada"]

# The common view of a job, whatever runs it (research, a multi-step task, the council, a browser mission).
TipoEncargo = Literal["investigacion", "tarea", "consejo", "navegador"]
EstadoEncargo = Literal["en_marcha", "espera_visto_bueno", "terminado", "fallido"]
# How a «terminado» job ended: done, or stopped / turned down by the user before its end.
Desenlace = Literal["completado", "cancelado", "descartado"]

# The research job's own states (the ``encargos`` table).
EstadoInvestigacion = Literal["en_cola", "en_curso", "terminado", "fallido", "cancelado", "interrumpido"]
FINALES_INVESTIGACION: frozenset[str] = frozenset({"terminado", "fallido", "cancelado", "interrumpido"})


class _Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EventoTurno(_Modelo):
    """One event a turn emitted, as it went out on the stream (``id: seq``, ``event: nombre``, ``data: datos``)."""

    seq: int
    nombre: str
    datos: Any


class TurnoGuardado(_Modelo):
    id: str
    conversacion_id: str
    case_id: str | None = None
    orden: int
    pregunta: str
    estado: EstadoTurno
    motivo: str | None = None
    creado: datetime
    actualizado: datetime
    terminado: datetime | None = None
    duracion_ms: int | None = None
    coste_usd: Decimal | None = None
    # How many events it emitted (the last ``seq``): a client with ``Last-Event-ID`` lower than this has missed some.
    eventos: int = 0
    # The ``AgentResponse`` of a finished turn, as the ``result`` event sent it.
    resultado: dict[str, Any] | None = None
    # The ``error`` event's data (``{status, detail}``) of a failed, cancelled or interrupted turn.
    error: dict[str, Any] | None = None
    # A turn imported from the browser: the client's own record (``ChatTurn`` of frontend/src/lib/storage.ts).
    importado: dict[str, Any] | None = None


class ResumenConversacion(_Modelo):
    id: str
    titulo: str
    case_id: str | None = None
    periodo_fiscal: str | None = None
    creada: datetime
    actualizada: datetime
    turnos: int
    # A turn of this conversation is still running (the UI can offer to reattach to it).
    en_curso: str | None = None
    importada: bool = False
    # With a search: a short piece of the text that matched.
    extracto: str | None = None


class Conversacion(ResumenConversacion):
    lista_turnos: list[TurnoGuardado] = Field(default_factory=list)
    # What the browser kept besides the turns when it was imported (facts and obligations of the case then).
    extra: dict[str, Any] = Field(default_factory=dict)


class ListaConversaciones(_Modelo):
    conversaciones: list[ResumenConversacion]
    # Pass it back as ``antes`` for the next page; None when there is no more.
    siguiente: str | None = None


class Importacion(_Modelo):
    momento: datetime
    importadas: int
    ya_estaban: int
    descartadas: int


# --- the browser's history (frontend/src/lib/storage.ts), for the one-time import --------------------------------


class _DelCliente(BaseModel):
    # The client's records carry more than the server reads (activity rows, claims…): kept as they came.
    model_config = ConfigDict(extra="allow")


class SobreCliente(_DelCliente):
    """``AnswerEnvelope``: only the answer's text is read (for the search); the rest is kept."""

    answer: str = Field(default="", max_length=200_000)


class TurnoCliente(_DelCliente):
    """``ChatTurn`` of the browser."""

    id: str = Field(min_length=1, max_length=100)
    userText: str = Field(max_length=40_000)  # noqa: N815 - the client's field name
    envelope: SobreCliente = Field(default_factory=SobreCliente)
    elapsedMs: float | None = None  # noqa: N815
    errored: bool | None = None


class ConversacionCliente(_DelCliente):
    """``Conversation`` of the browser (``updatedAt`` in milliseconds since the epoch)."""

    id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    title: str = Field(default="", max_length=500)
    caseId: str | None = Field(default=None, max_length=200)  # noqa: N815
    turns: list[TurnoCliente] = Field(default_factory=list, max_length=1000)
    facts: list[Any] = Field(default_factory=list)
    obligations: list[Any] = Field(default_factory=list)
    taxPeriod: str | None = Field(default=None, max_length=20)  # noqa: N815
    updatedAt: float | None = None  # noqa: N815


class EncargoGuardado(_Modelo):
    """A job kept by this package (today, the research)."""

    id: str
    tipo: Literal["investigacion"] = "investigacion"
    case_id: str | None = None
    titulo: str
    estado: EstadoInvestigacion
    fase: str | None = None
    creado: datetime
    actualizado: datetime
    terminado: datetime | None = None
    peticion: dict[str, Any]
    resultado: dict[str, Any] | None = None
    error: str | None = None


class Progreso(_Modelo):
    # Steps done out of the total, when the job has steps; a sentence on what it is doing now.
    hechos: int | None = None
    total: int | None = None
    texto: str | None = None


class FilaEncargo(_Modelo):
    """One row of «Encargos»: the same shape for every kind of job."""

    id: str
    tipo: TipoEncargo
    titulo: str
    estado: EstadoEncargo
    # The job's own state (``deliberando``, ``esperando_login``…), for the detail.
    estado_detalle: str
    desenlace: Desenlace | None = None
    case_id: str | None = None
    creado: datetime
    actualizado: datetime
    terminado: datetime | None = None
    progreso: Progreso = Field(default_factory=Progreso)
    # What it has cost so far (USD, known prices only); None when the job does not track it.
    coste_usd: Decimal | None = None
    # Where the app shows it, and the API endpoint with its full detail.
    enlace: str
    api: str
    # The live stream of its detail (SSE), when it has one.
    eventos: str | None = None


class ListaEncargos(_Modelo):
    encargos: list[FilaEncargo]
    # Sources that could not be read now (e.g. the browser agent switched off): the list is complete without them.
    no_disponibles: list[TipoEncargo] = Field(default_factory=list)


__all__ = [
    "FINALES_INVESTIGACION",
    "FINALES_TURNO",
    "Conversacion",
    "ConversacionCliente",
    "Desenlace",
    "FilaEncargo",
    "EncargoGuardado",
    "EstadoEncargo",
    "EstadoInvestigacion",
    "EstadoTurno",
    "EventoTurno",
    "Importacion",
    "ListaConversaciones",
    "ListaEncargos",
    "MotivoCancelacion",
    "Progreso",
    "ResumenConversacion",
    "SobreCliente",
    "TipoEncargo",
    "TurnoCliente",
    "TurnoGuardado",
]
