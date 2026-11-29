"""«Encargos»: one list of the long jobs, and the research as a stored job (``asistente/plataforma/turnos/encargos``).

* ``GET  /encargos?case_id=&tipo=&estado=&limite=`` — research jobs, multi-step tasks, council sessions and browser
  missions of the user's cases, newest first, each with a normalised ``estado`` (``en_marcha``,
  ``espera_visto_bueno``, ``terminado`` with its ``desenlace``, ``fallido``), progress, running cost, the app link
  (``enlace``) and the API detail (``api``, ``eventos``). The council, the tasks and the browser keep their own
  endpoints for acting on a job; this is the view across them.
* ``GET  /encargos/eventos`` — the same list as Server-Sent Events (``encargos`` each time it changes; the stream
  ends after a while and the client reconnects with ``Last-Event-ID``). While it is open, jobs that end send no push.
* ``POST /encargos/investigacion`` — start a research (same body as ``POST /investigacion``): answers at once (202)
  with the stored job; it runs on the server whether or not the client stays.
* ``GET  /encargos/investigacion/{id}`` (with the report once ``terminado``), ``…/eventos`` (SSE, ``investigacion``
  then ``fin``), ``POST …/detener``, ``DELETE …``.

Access: API key and, with accounts on, a session; ``case_id`` must be the user's; somebody else's job is a 404.
No ``from __future__ import annotations``: FastAPI resolves the local aliases.
"""

from collections.abc import AsyncIterator, Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from asistente.capacidades.investigacion.modelo import Informe
from asistente.nucleo.gemelo.almacen import AlmacenGemelo
from asistente.nucleo.proactive.jobs import hoy_en_espana
from asistente.plataforma.api import sse
from asistente.plataforma.api.routers.investigacion import InvestigarRequest, get_proveedor
from asistente.plataforma.api.security import require_api_key
from asistente.plataforma.auth.deps import CaseAccess, get_case_access
from asistente.plataforma.turnos import AlmacenTurnos, almacen_para, propietario_de
from asistente.plataforma.turnos.encargos import de_investigacion, investigaciones, listar
from asistente.plataforma.turnos.modelo import (
    FINALES_INVESTIGACION,
    EstadoEncargo,
    FilaEncargo,
    ListaEncargos,
    TipoEncargo,
)

INTERVALO_LISTA_SEGUNDOS = 2.0
INTERVALO_INVESTIGACION_SEGUNDOS = 1.0


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EncargoInvestigacion(_M):
    encargo: FilaEncargo
    # What was asked (the body of ``POST /encargos/investigacion``, without ``case_id``).
    peticion: dict[str, Any]
    # The report, once ``terminado``; kept until the job is deleted.
    informe: Informe | None = None
    error: str | None = None


def build_router(
    *,
    get_case_store: Callable[[], AlmacenGemelo],
    get_ejecutor: Callable[[], Callable[..., dict[str, Any]]] | None = None,
) -> APIRouter:
    router = APIRouter(tags=["encargos"], dependencies=[Depends(require_api_key)])
    access_dep = Annotated[CaseAccess, Depends(get_case_access)]
    cases_dep = Annotated[AlmacenGemelo, Depends(get_case_store)]

    def get_almacen(cases: cases_dep) -> AlmacenTurnos:
        return almacen_para(cases.db_path)

    almacen_dep = Annotated[AlmacenTurnos, Depends(get_almacen)]

    def _user_id(access: CaseAccess) -> str | None:
        return access.user.id if access.user is not None else None

    def _case_ids(case_id: str | None, access: CaseAccess, cases: AlmacenGemelo) -> list[str]:
        if case_id is not None:
            access.check(case_id)
            if cases.obtener(case_id) is None:
                raise HTTPException(status_code=404, detail="case not found")
            return [case_id]
        if access.user is not None and access.store is not None:
            return list(access.store.case_ids_of(access.user.id))
        return [c.gemelo_id for c in cases.listar_todos()]

    def _lista(
        access: CaseAccess,
        cases: AlmacenGemelo,
        almacen: AlmacenTurnos,
        case_id: str | None,
        tipo: list[TipoEncargo] | None,
        estado: list[EstadoEncargo] | None,
        limite: int,
    ) -> ListaEncargos:
        lista = listar(
            almacen,
            propietario=propietario_de(_user_id(access)),
            user_id=_user_id(access),
            case_ids=_case_ids(case_id, access, cases),
            tipos=frozenset(tipo) if tipo else None,
            estados=frozenset(estado) if estado else None,
            limite=limite,
        )
        if case_id is not None:
            lista.encargos = [e for e in lista.encargos if e.case_id == case_id]
        return lista

    @router.get("/encargos", response_model=ListaEncargos)
    def get_encargos(
        access: access_dep,
        cases: cases_dep,
        almacen: almacen_dep,
        case_id: Annotated[str | None, Query(max_length=200)] = None,
        tipo: Annotated[list[TipoEncargo] | None, Query()] = None,
        estado: Annotated[list[EstadoEncargo] | None, Query()] = None,
        limite: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> ListaEncargos:
        return _lista(access, cases, almacen, case_id, tipo, estado, limite)

    @router.get("/encargos/eventos")
    async def get_eventos_encargos(
        request: Request,
        access: access_dep,
        cases: cases_dep,
        almacen: almacen_dep,
        case_id: Annotated[str | None, Query(max_length=200)] = None,
    ) -> StreamingResponse:
        await run_in_threadpool(_case_ids, case_id, access, cases)  # a 404 before any streaming starts

        def leer() -> sse.Instantanea:
            lista = _lista(access, cases, almacen, case_id, None, None, 100)
            return sse.Instantanea(datos=lista.model_dump(mode="json"), final=False)

        flujo = sse.flujo_de_instantaneas(request, leer, nombre="encargos", intervalo=INTERVALO_LISTA_SEGUNDOS)
        return sse.respuesta_sse(_mirando(flujo, f"lista:{propietario_de(_user_id(access))}"))

    # --- research -------------------------------------------------------------------------------------------

    ejecutor_dep = Annotated[Callable[..., dict[str, Any]], Depends(get_ejecutor or ejecutor_investigacion)]

    def _investigacion(almacen: AlmacenTurnos, encargo_id: str, access: CaseAccess) -> EncargoInvestigacion:
        investigaciones().cerrar_huerfanos(almacen)
        encargo = almacen.encargo(encargo_id, propietario=propietario_de(_user_id(access)))
        if encargo is None:
            raise HTTPException(status_code=404, detail="No existe ese encargo.")
        informe = None
        if encargo.resultado is not None:
            informe = Informe.model_validate(encargo.resultado)
        return EncargoInvestigacion(
            encargo=de_investigacion(encargo, almacen.db_path),
            peticion=encargo.peticion,
            informe=informe,
            error=encargo.error,
        )

    @router.post("/encargos/investigacion", response_model=EncargoInvestigacion, status_code=202)
    def post_investigacion(
        body: InvestigarRequest,
        access: access_dep,
        cases: cases_dep,
        almacen: almacen_dep,
        ejecutar: ejecutor_dep,
        proveedor: Annotated[Any, Depends(get_proveedor)],
    ) -> EncargoInvestigacion:
        access.check(body.case_id)
        peticion = body.model_dump(mode="json", exclude={"case_id"}, exclude_none=True)
        encargo = investigaciones().lanzar(
            almacen,
            propietario=propietario_de(_user_id(access)),
            user_id=_user_id(access),
            case_id=body.case_id,
            peticion=peticion,
            ejecutar=lambda p, consumo: ejecutar(p, consumo, proveedor=proveedor),
        )
        return _investigacion(almacen, encargo.id, access)

    @router.get("/encargos/investigacion/{encargo_id}", response_model=EncargoInvestigacion)
    def get_investigacion(encargo_id: str, access: access_dep, almacen: almacen_dep) -> EncargoInvestigacion:
        return _investigacion(almacen, encargo_id, access)

    @router.get("/encargos/investigacion/{encargo_id}/eventos")
    async def get_eventos_investigacion(
        encargo_id: str, request: Request, access: access_dep, almacen: almacen_dep
    ) -> StreamingResponse:
        await run_in_threadpool(_investigacion, almacen, encargo_id, access)

        def leer() -> sse.Instantanea | None:
            try:
                vista = _investigacion(almacen, encargo_id, access)
            except HTTPException:
                return None
            final = vista.encargo.estado_detalle in FINALES_INVESTIGACION
            return sse.Instantanea(datos=vista.model_dump(mode="json"), final=final)

        flujo = sse.flujo_de_instantaneas(
            request, leer, nombre="investigacion", intervalo=INTERVALO_INVESTIGACION_SEGUNDOS
        )
        return sse.respuesta_sse(_mirando(flujo, f"encargo:{encargo_id}"))

    @router.post("/encargos/investigacion/{encargo_id}/detener", response_model=EncargoInvestigacion)
    def post_detener(encargo_id: str, access: access_dep, almacen: almacen_dep) -> EncargoInvestigacion:
        encargo = almacen.encargo(encargo_id, propietario=propietario_de(_user_id(access)))
        if encargo is None:
            raise HTTPException(status_code=404, detail="No existe ese encargo.")
        investigaciones().detener(almacen, encargo)
        return _investigacion(almacen, encargo_id, access)

    @router.delete("/encargos/investigacion/{encargo_id}", status_code=204)
    def delete_investigacion(encargo_id: str, access: access_dep, almacen: almacen_dep) -> Response:
        propietario = propietario_de(_user_id(access))
        encargo = almacen.encargo(encargo_id, propietario=propietario)
        if encargo is None:
            raise HTTPException(status_code=404, detail="No existe ese encargo.")
        investigaciones().detener(almacen, encargo)
        almacen.borrar_encargo(propietario, encargo_id)
        return Response(status_code=204)

    return router


def _investigar(peticion: dict[str, Any], consumo: Any, *, proveedor: Any = None) -> dict[str, Any]:
    """Run one research through the capability contract (``pedir``), as ``POST /investigacion`` does."""
    from asistente.capacidades.contrato import ContextoPeticion, pedir
    from asistente.capacidades.investigacion import capacidad

    contexto = ContextoPeticion(
        ambito="nucleo",
        hoy=hoy_en_espana(),
        case_id=consumo.case_id,
        user_id=consumo.user_id,
        proveedor=proveedor,
        origen="usuario",
    )
    resultado = pedir(capacidad.CLAVE, "investigar", peticion, contexto)
    return Informe.model_validate(dict(resultado.datos)).model_dump(mode="json")


def ejecutor_investigacion() -> Callable[..., dict[str, Any]]:
    """The research runner (a dependency: the tests replace it through ``app.dependency_overrides``)."""
    return _investigar


async def _mirando(flujo: AsyncIterator[str], clave: str) -> AsyncIterator[str]:
    """The stream, counted as somebody looking (no push for what ends while it is open)."""
    with investigaciones().miradas.mirando(clave):
        async for frame in flujo:
            yield frame


__all__ = ["EncargoInvestigacion", "build_router", "ejecutor_investigacion"]
