"""Native Personal Digital Twin (``GemeloDigital``) HTTP API router.

Exposes domain-agnostic endpoints directly over :class:`asistente.nucleo.gemelo.modelo.GemeloDigital` and
:class:`asistente.nucleo.gemelo.almacen.AlmacenGemelo`:

* ``GET /gemelo/{gemelo_id}`` — retrieve the Personal Digital Twin (entities, edges, time series);
* ``PUT /gemelo/{gemelo_id}/entidades`` — upsert a typed entity node (person, supply, candidate property, goal…);
* ``POST /gemelo/{gemelo_id}/series`` — append a timestamped point (UCUM/SI/EUR) to a personal time series;
* ``POST /gemelo/{gemelo_id}/turno`` — run a full ``Cerebro`` conversation turn natively against ``GemeloDigital``.

The module deliberately omits ``from __future__ import annotations`` so FastAPI resolves endpoint annotations.
"""

from collections.abc import Callable, Sequence
from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from asistente.nucleo.cerebro.cerebro import Cerebro
from asistente.nucleo.gemelo.almacen import AlmacenGemelo
from asistente.nucleo.gemelo.modelo import (
    ConfidencialidadDato,
    DominioGemelo,
    EntidadGemelo,
    GemeloDigital,
    PuntoSerieTemporal,
    TipoEntidadGemelo,
)
from asistente.nucleo.modulos.contrato import Modulo


class EntidadGemeloPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=120)
    tipo: TipoEntidadGemelo
    etiqueta: str = Field(min_length=1, max_length=200)
    dominio: DominioGemelo = "general"
    atributos: dict[str, Any] = Field(default_factory=dict)
    confidencialidad: ConfidencialidadDato = "privado_hogar"
    fuente: str = Field(default="usuario", max_length=80)


class PuntoSerieGemeloPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clave: str = Field(min_length=1, max_length=120)
    nombre: str = Field(min_length=1, max_length=200)
    dominio: DominioGemelo = "general"
    fecha: date
    valor: str | float | int | Decimal
    unidad: str = Field(min_length=1, max_length=32)
    rango_min: str | float | int | Decimal | None = None
    rango_max: str | float | int | Decimal | None = None
    codigo_estandar: str | None = Field(default=None, max_length=64)
    laboratorio_o_origen: str | None = Field(default=None, max_length=160)
    confidencialidad: ConfidencialidadDato | None = None


class TurnoGemeloRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consulta: str = Field(min_length=1, max_length=16_000)
    historial: list[dict[str, Any]] = Field(default_factory=list)
    conversacion_id: str | None = Field(default=None, max_length=64)


class GemeloResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gemelo_id: str
    user_id: str | None = None
    version: int
    entidades: dict[str, dict[str, Any]]
    relaciones: list[dict[str, Any]]
    series: dict[str, dict[str, Any]]
    metadatos_dominio: dict[str, dict[str, Any]]
    actualizado_el: str


class TurnoGemeloResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gemelo_id: str
    respuesta: str
    modo: str
    avisos: list[str] = Field(default_factory=list)
    version_gemelo: int
    acciones_propuestas: int = 0


# ---------------------------------------------------------------------------
# Pure transport-free domain handlers (callable directly in unit tests & FastAPI)
# ---------------------------------------------------------------------------


def serializar_gemelo(gemelo: GemeloDigital) -> GemeloResponse:
    datos = gemelo.a_dict()
    return GemeloResponse(
        gemelo_id=datos["gemelo_id"],
        user_id=datos.get("user_id"),
        version=datos["version"],
        entidades=datos["entidades"],
        relaciones=datos["relaciones"],
        series=datos["series"],
        metadatos_dominio=datos["metadatos_dominio"],
        actualizado_el=datos["actualizado_el"],
    )


def obtener_o_crear_gemelo(
    almacen: AlmacenGemelo,
    gemelo_id: str,
    *,
    user_id: str | None = None,
) -> GemeloDigital:
    existente = almacen.obtener(gemelo_id)
    if existente is not None:
        return existente
    nuevo = GemeloDigital(gemelo_id=gemelo_id, user_id=user_id)
    return almacen.guardar(nuevo)


def guardar_entidad_en_gemelo(
    almacen: AlmacenGemelo,
    gemelo_id: str,
    payload: EntidadGemeloPayload,
    *,
    user_id: str | None = None,
) -> GemeloResponse:
    gemelo = obtener_o_crear_gemelo(almacen, gemelo_id, user_id=user_id)
    gemelo.registrar_entidad(
        EntidadGemelo(
            id=payload.id,
            tipo=payload.tipo,
            etiqueta=payload.etiqueta,
            dominio=payload.dominio,
            atributos=dict(payload.atributos),
            confidencialidad=payload.confidencialidad,
            fuente=payload.fuente,
            actualizado_el=date.today(),
        )
    )
    guardado = almacen.sincronizar(gemelo)
    return serializar_gemelo(guardado)


def registrar_punto_en_gemelo(
    almacen: AlmacenGemelo,
    gemelo_id: str,
    payload: PuntoSerieGemeloPayload,
    *,
    user_id: str | None = None,
) -> GemeloResponse:
    gemelo = obtener_o_crear_gemelo(almacen, gemelo_id, user_id=user_id)
    punto = PuntoSerieTemporal(
        fecha=payload.fecha,
        valor=Decimal(str(payload.valor)),
        unidad=payload.unidad,
        rango_min=Decimal(str(payload.rango_min)) if payload.rango_min is not None else None,
        rango_max=Decimal(str(payload.rango_max)) if payload.rango_max is not None else None,
        laboratorio_o_origen=payload.laboratorio_o_origen,
    )
    gemelo.registrar_punto_serie(
        clave=payload.clave,
        nombre=payload.nombre,
        dominio=payload.dominio,
        punto=punto,
        codigo_estandar=payload.codigo_estandar,
        confidencialidad=payload.confidencialidad,
    )
    guardado = almacen.sincronizar(gemelo)
    return serializar_gemelo(guardado)


def ejecutar_turno_gemelo(
    *,
    almacen: AlmacenGemelo,
    cerebro: Cerebro,
    gemelo_id: str,
    payload: TurnoGemeloRequest,
    modulos: Sequence[Modulo] | None = None,
    user_id: str | None = None,
) -> TurnoGemeloResponse:
    gemelo = obtener_o_crear_gemelo(almacen, gemelo_id, user_id=user_id)
    resultado = cerebro.run(
        payload.consulta,
        chat_history=payload.historial,
        gemelo=gemelo,
        modulos=modulos,
        conversacion_id=payload.conversacion_id,
        user_id=user_id or gemelo.user_id,
    )
    actual = resultado.updated_gemelo
    if isinstance(actual, GemeloDigital):
        guardado = almacen.sincronizar(actual)
    else:
        guardado = almacen.obtener(gemelo_id) or gemelo
    return TurnoGemeloResponse(
        gemelo_id=guardado.gemelo_id,
        respuesta=resultado.answer,
        modo=resultado.mode.value if hasattr(resultado.mode, "value") else str(resultado.mode),
        avisos=list(resultado.warnings),
        version_gemelo=guardado.version,
        acciones_propuestas=len(resultado.acciones_propuestas),
    )


# ---------------------------------------------------------------------------
# FastAPI router factory
# ---------------------------------------------------------------------------


def build_router(
    *,
    get_gemelo_store: Callable[[], AlmacenGemelo],
    get_agent: Callable[[], Cerebro],
) -> Any:
    from fastapi import APIRouter, Depends, HTTPException

    from asistente.nucleo.modulos.preferencias import modulos_activos_para_caso
    from asistente.plataforma.api.security import require_api_key
    from asistente.plataforma.auth.deps import CaseAccess, get_case_access

    router = APIRouter(prefix="/gemelo", tags=["gemelo"], dependencies=[Depends(require_api_key)])
    store_dep = Annotated[AlmacenGemelo, Depends(get_gemelo_store)]
    agent_dep = Annotated[Cerebro, Depends(get_agent)]
    access_dep = Annotated[CaseAccess, Depends(get_case_access)]

    def _verificar_titular(gemelo: GemeloDigital | None, access: CaseAccess) -> None:
        if gemelo is not None and access.user is not None and gemelo.user_id and gemelo.user_id != access.user.id:
            raise HTTPException(status_code=403, detail="No tienes acceso a este Gemelo Digital.")

    @router.get("/{gemelo_id}", response_model=GemeloResponse)
    def get_gemelo(gemelo_id: str, almacen: store_dep, access: access_dep) -> GemeloResponse:
        gemelo = almacen.obtener(gemelo_id)
        if gemelo is None:
            raise HTTPException(status_code=404, detail="Gemelo Digital no encontrado.")
        _verificar_titular(gemelo, access)
        return serializar_gemelo(gemelo)

    @router.put("/{gemelo_id}/entidades", response_model=GemeloResponse)
    def put_entidad(
        gemelo_id: str,
        payload: EntidadGemeloPayload,
        almacen: store_dep,
        access: access_dep,
    ) -> GemeloResponse:
        _verificar_titular(almacen.obtener(gemelo_id), access)
        uid = access.user.id if access.user is not None else None
        return guardar_entidad_en_gemelo(almacen, gemelo_id, payload, user_id=uid)

    @router.post("/{gemelo_id}/series", response_model=GemeloResponse)
    def post_serie(
        gemelo_id: str,
        payload: PuntoSerieGemeloPayload,
        almacen: store_dep,
        access: access_dep,
    ) -> GemeloResponse:
        _verificar_titular(almacen.obtener(gemelo_id), access)
        uid = access.user.id if access.user is not None else None
        return registrar_punto_en_gemelo(almacen, gemelo_id, payload, user_id=uid)

    @router.post("/{gemelo_id}/turno", response_model=TurnoGemeloResponse)
    def post_turno(
        gemelo_id: str,
        payload: TurnoGemeloRequest,
        almacen: store_dep,
        cerebro: agent_dep,
        access: access_dep,
    ) -> TurnoGemeloResponse:
        _verificar_titular(almacen.obtener(gemelo_id), access)
        uid = access.user.id if access.user is not None else None
        modulos = modulos_activos_para_caso(gemelo_id, access.store)
        return ejecutar_turno_gemelo(
            almacen=almacen,
            cerebro=cerebro,
            gemelo_id=gemelo_id,
            payload=payload,
            modulos=modulos,
            user_id=uid,
        )

    return router


__all__ = [
    "EntidadGemeloPayload",
    "GemeloResponse",
    "PuntoSerieGemeloPayload",
    "TurnoGemeloRequest",
    "TurnoGemeloResponse",
    "build_router",
    "ejecutar_turno_gemelo",
    "guardar_entidad_en_gemelo",
    "obtener_o_crear_gemelo",
    "registrar_punto_en_gemelo",
    "serializar_gemelo",
]
