"""Durable chat turns and the conversations kept on the server (``asistente/plataforma/turnos``).

Turns (started by ``POST /agent/stream``, whose first event ``turno`` carries ``{turno_id, conversacion_id}``):

* ``GET  /turnos/{turno_id}`` — the turn as stored: state, question, answer or error, duration, cost, how many events
  it emitted.
* ``GET  /turnos/{turno_id}/eventos`` — its Server-Sent Events from ``Last-Event-ID`` (or ``?desde=``) on: what it
  already emitted, then live until its terminal ``result`` or ``error``. Same events, ids and terminal rules as the
  ``POST`` stream, so a client that lost the connection (a reload, no coverage) picks up where it was.
* ``POST /turnos/{turno_id}/detener`` — «Detener»: the only way to stop a turn before its disconnection margin runs
  out. The stream then ends with ``error`` ``{status: 499, motivo: "detenido"}``.

Conversations (one per chat, the id is the client's: stable for ``/c/<id>``):

* ``GET    /chats?q=&limite=&antes=`` — newest first; ``q`` searches titles, questions and answers (accents
  and case ignored, every word must appear); ``antes`` is the previous page's ``siguiente``.
* ``GET    /chats/{id}`` — the conversation with its turns.
* ``DELETE /chats/{id}`` — erase it (a turn of it still running is stopped first).
* ``GET    /chats/importacion`` and ``POST /chats/importar`` — the one-time import of the
  browser's history (``frontend/src/lib/storage.ts``): idempotent, a second import duplicates nothing.

Access: API key, and a session with accounts on; somebody else's turn or conversation is a 404. No ``from __future__
import annotations``: FastAPI resolves the local aliases.
"""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from asistente.nucleo.gemelo.almacen import AlmacenGemelo
from asistente.plataforma.api import sse
from asistente.plataforma.api.security import require_api_key
from asistente.plataforma.auth.deps import CaseAccess, get_case_access
from asistente.plataforma.turnos import AlmacenTurnos, almacen_para, propietario_de
from asistente.plataforma.turnos.modelo import (
    Conversacion,
    ConversacionCliente,
    Importacion,
    ListaConversaciones,
    TurnoGuardado,
)
from asistente.plataforma.turnos.vivos import gestor

# How many conversations one import accepts (the browser keeps 40).
MAX_IMPORTADAS = 200


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ImportarRequest(_M):
    conversaciones: list[ConversacionCliente] = Field(max_length=MAX_IMPORTADAS)


class EstadoImportacion(_M):
    hecha: bool
    importacion: Importacion | None = None


class DetencionTurno(_M):
    turno: TurnoGuardado
    # True when this request stopped it (False: it had already ended, or was already stopping).
    detenido: bool


def ultimo_id(request: Request, desde: int | None) -> int:
    """Where a reconnection resumes: ``Last-Event-ID`` (the browser's EventSource sends it), else ``?desde=``."""
    cabecera = request.headers.get("last-event-id")
    if cabecera:
        try:
            return max(0, int(cabecera.strip()))
        except ValueError:
            return 0
    return max(0, desde or 0)


def build_router(*, get_case_store: Callable[[], AlmacenGemelo]) -> APIRouter:
    router = APIRouter(tags=["turnos"], dependencies=[Depends(require_api_key)])
    access_dep = Annotated[CaseAccess, Depends(get_case_access)]

    def get_almacen(cases: Annotated[AlmacenGemelo, Depends(get_case_store)]) -> AlmacenTurnos:
        return almacen_para(cases.db_path)

    almacen_dep = Annotated[AlmacenTurnos, Depends(get_almacen)]

    def _propietario(access: CaseAccess) -> str:
        return propietario_de(access.user.id if access.user is not None else None)

    def _turno(almacen: AlmacenTurnos, turno_id: str, access: CaseAccess) -> TurnoGuardado:
        turno = almacen.turno(turno_id, propietario=_propietario(access))
        if turno is None:
            raise HTTPException(status_code=404, detail="No existe esa consulta.")
        if turno.estado == "en_curso" and gestor().vivo(turno_id) is None:
            gestor().cerrar_huerfanos(almacen)
            turno = almacen.turno(turno_id) or turno
        return turno

    @router.get("/turnos/{turno_id}", response_model=TurnoGuardado)
    def get_turno(turno_id: str, access: access_dep, almacen: almacen_dep) -> TurnoGuardado:
        return _turno(almacen, turno_id, access)

    @router.get("/turnos/{turno_id}/eventos")
    async def get_eventos_turno(
        turno_id: str,
        request: Request,
        access: access_dep,
        almacen: almacen_dep,
        desde: Annotated[int | None, Query(ge=0)] = None,
    ) -> StreamingResponse:
        await run_in_threadpool(_turno, almacen, turno_id, access)  # a 404 before any streaming starts
        return sse.respuesta_sse(gestor().flujo(request, almacen, turno_id, ultimo_id(request, desde)))

    @router.post("/turnos/{turno_id}/detener", response_model=DetencionTurno)
    def post_detener(turno_id: str, access: access_dep, almacen: almacen_dep) -> DetencionTurno:
        turno = _turno(almacen, turno_id, access)
        detenido = turno.estado == "en_curso" and gestor().detener(almacen, turno_id)
        return DetencionTurno(turno=almacen.turno(turno_id) or turno, detenido=detenido)

    @router.get("/chats", response_model=ListaConversaciones)
    def get_conversaciones(
        access: access_dep,
        almacen: almacen_dep,
        q: Annotated[str | None, Query(max_length=200)] = None,
        limite: Annotated[int, Query(ge=1, le=200)] = 50,
        antes: Annotated[str | None, Query(max_length=40)] = None,
    ) -> ListaConversaciones:
        gestor().cerrar_huerfanos(almacen)
        conversaciones, siguiente = almacen.listar_conversaciones(_propietario(access), q=q, limite=limite, antes=antes)
        return ListaConversaciones(conversaciones=conversaciones, siguiente=siguiente)

    @router.get("/chats/importacion", response_model=EstadoImportacion)
    def get_importacion(access: access_dep, almacen: almacen_dep) -> EstadoImportacion:
        hecha = almacen.importacion(_propietario(access))
        return EstadoImportacion(hecha=hecha is not None, importacion=hecha)

    @router.post("/chats/importar", response_model=Importacion)
    def post_importar(payload: ImportarRequest, access: access_dep, almacen: almacen_dep) -> Importacion:
        def caso_permitido(case_id: str) -> bool:
            try:
                access.check(case_id)
            except HTTPException:
                return False
            return True

        return almacen.importar(_propietario(access), payload.conversaciones, caso_permitido=caso_permitido)

    @router.get("/chats/{conversacion_id}", response_model=Conversacion)
    def get_conversacion(conversacion_id: str, access: access_dep, almacen: almacen_dep) -> Conversacion:
        conversacion = almacen.conversacion(_propietario(access), conversacion_id)
        if conversacion is None:
            raise HTTPException(status_code=404, detail="No existe esa conversación.")
        return conversacion

    @router.delete("/chats/{conversacion_id}", status_code=204)
    def delete_conversacion(conversacion_id: str, access: access_dep, almacen: almacen_dep) -> Response:
        propietario = _propietario(access)
        for turno_id in almacen.turnos_en_curso_de(propietario, conversacion_id):
            gestor().detener(almacen, turno_id, "conversacion_borrada")
        if not almacen.borrar_conversacion(propietario, conversacion_id):
            raise HTTPException(status_code=404, detail="No existe esa conversación.")
        return Response(status_code=204)

    return router


__all__ = ["DetencionTurno", "EstadoImportacion", "ImportarRequest", "build_router", "ultimo_id"]
