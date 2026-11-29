"""The account: what is personal (data, notices, actions, tasks, decisions, mail) belongs to it, not to a chat.

* ``GET /cuenta`` — the account's expediente (``case_id``: the id every per-case endpoint takes), created the
  first time it is asked for. With accounts the session says whose it is; without them ``?user_id=`` does.
* ``GET /cuenta/bandeja`` — the inbox for «Hoy» (``plataforma/cuenta/bandeja.py``): what waits for the owner's OK
  from every source, the deadlines with their countdown computed now, the work in progress and the news.
* ``GET /cuenta/reglas`` / ``POST /cuenta/reglas`` / ``DELETE /cuenta/reglas/{id}`` — «no volver a preguntar» by
  kind of action and recipient, only for actions that can be undone (``plataforma/cuenta/reglas.py``).
* ``GET /cuenta/historial`` — what lost a conflict when the old per-conversation cases were merged.

Built by :func:`build_router` with the stores passed in (see ``api.py``). No ``from __future__ import annotations``
(FastAPI resolves the local aliases).
"""

from collections.abc import Callable
from datetime import datetime
import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict

from asistente.nucleo.gemelo.almacen import AlmacenGemelo
from asistente.nucleo.gemelo.modelo import GemeloDigital
from asistente.nucleo.modulos.acciones import AccionStore
from asistente.nucleo.proactive.jobs import hoy_en_espana
from asistente.nucleo.proactive.store import NotificationStore
from asistente.plataforma.api.security import require_api_key
from asistente.plataforma.auth.deps import CaseAccess, get_case_access
from asistente.plataforma.cuenta import bandeja as bandeja_mod
from asistente.plataforma.cuenta import reglas as reglas_mod
from asistente.plataforma.cuenta.expediente import CONEXIONES, ejercicio_de, expediente_de_cuenta


class CuentaInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The account's expediente: send it as ``case_id`` to every per-case endpoint, from any conversation.
    case_id: str
    owner_id: str
    # The tax year the expediente is working on (each fiscal fact also carries its own ``ejercicio``).
    ejercicio: str | None = None
    # Old per-conversation cases merged into this one (their ids still work: they are rewritten to ``case_id``).
    casos_fusionados: int = 0
    creada_el: datetime


class ReglasResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    reglas: list[reglas_mod.ReglaNoPreguntar]


class EntradaFusion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    caso_origen: str
    # "hechos" for a fact, else the table the row came from.
    tabla: str
    motivo: str
    # The fact's name (for "hechos").
    clave: str = ""
    datos: dict[str, Any]
    momento: datetime


class HistorialResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    entradas: list[EntradaFusion]


def build_router(
    *,
    get_case_store: Callable[[], AlmacenGemelo],
    get_notification_store: Callable[[], NotificationStore],
    get_accion_store: Callable[..., AccionStore],
) -> APIRouter:
    router = APIRouter(tags=["cuenta"])
    case_store_dep = Annotated[AlmacenGemelo, Depends(get_case_store)]
    notification_store_dep = Annotated[NotificationStore, Depends(get_notification_store)]
    accion_store_dep = Annotated[AccionStore, Depends(get_accion_store)]
    access_dep = Annotated[CaseAccess, Depends(get_case_access)]
    user_id_q = Annotated[
        str | None,
        Query(
            min_length=1, max_length=200, description="Sin cuentas de usuario: quién es (el user_id de POST /cases)."
        ),
    ]

    def _cuenta(cases: AlmacenGemelo, access: CaseAccess, user_id: str | None) -> GemeloDigital:
        if access.user is None and not user_id:
            raise HTTPException(status_code=422, detail="Falta user_id: sin cuentas, indica de quién es la cuenta.")
        owner = access.owner_id(user_id or "")

        def al_crear(caso: GemeloDigital) -> None:
            access.claim(caso.gemelo_id)
            cases.registrar_auditoria(caso.gemelo_id, {"event_type": "case_created", "cuenta": True})

        caso, _ = expediente_de_cuenta(cases, owner, al_crear=al_crear)
        access.check(caso.gemelo_id)
        return caso

    @router.get("/cuenta", response_model=CuentaInfo, dependencies=[Depends(require_api_key)])
    def get_cuenta(cases: case_store_dep, access: access_dep, user_id: user_id_q = None) -> CuentaInfo:
        """The account's expediente (created the first time)."""
        caso = _cuenta(cases, access, user_id)
        with CONEXIONES.lock:
            fila = (
                CONEXIONES.con(cases.db_path)
                .execute("SELECT COUNT(*) FROM cuenta_alias WHERE case_id_cuenta = ?", (caso.gemelo_id,))
                .fetchone()
            )
        return CuentaInfo(
            case_id=caso.gemelo_id,
            owner_id=caso.user_id or "",
            ejercicio=ejercicio_de(caso),
            casos_fusionados=int(fila[0]),
            creada_el=caso.created_at,
        )

    @router.get("/cuenta/bandeja", response_model=bandeja_mod.Bandeja, dependencies=[Depends(require_api_key)])
    def get_bandeja(
        cases: case_store_dep,
        notifications: notification_store_dep,
        acciones: accion_store_dep,
        access: access_dep,
        user_id: user_id_q = None,
    ) -> bandeja_mod.Bandeja:
        """Everything that waits for the owner, for «Hoy». Read-only; the countdowns are computed now."""
        caso = _cuenta(cases, access, user_id)
        return bandeja_mod.construir(
            cases.db_path, caso.gemelo_id, acciones=acciones, avisos=notifications, hoy=hoy_en_espana()
        )

    @router.get("/cuenta/reglas", response_model=ReglasResponse, dependencies=[Depends(require_api_key)])
    def get_reglas(cases: case_store_dep, access: access_dep, user_id: user_id_q = None) -> ReglasResponse:
        caso = _cuenta(cases, access, user_id)
        return ReglasResponse(case_id=caso.gemelo_id, reglas=reglas_mod.listar(cases.db_path, caso.gemelo_id))

    @router.post("/cuenta/reglas", response_model=reglas_mod.ReglaNoPreguntar, dependencies=[Depends(require_api_key)])
    def post_regla(
        payload: reglas_mod.NuevaRegla, cases: case_store_dep, access: access_dep, user_id: user_id_q = None
    ) -> reglas_mod.ReglaNoPreguntar:
        """«No volver a preguntar» for this kind of action and recipient. 409 for an action that cannot be undone."""
        caso = _cuenta(cases, access, user_id)
        try:
            regla = reglas_mod.crear(cases.db_path, caso.gemelo_id, payload)
        except reglas_mod.ReglaNoAdmitidaError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        cases.registrar_auditoria(
            caso.gemelo_id,
            {
                "event_type": "regla_no_preguntar_creada",
                "regla_id": regla.id,
                "modulo": regla.modulo,
                "herramienta": regla.herramienta,
                "con_destinatario": regla.destinatario is not None,
            },
        )
        return regla

    @router.delete("/cuenta/reglas/{regla_id}", status_code=204, dependencies=[Depends(require_api_key)])
    def delete_regla(regla_id: str, cases: case_store_dep, access: access_dep, user_id: user_id_q = None) -> Response:
        caso = _cuenta(cases, access, user_id)
        if not reglas_mod.borrar(cases.db_path, caso.gemelo_id, regla_id):
            raise HTTPException(status_code=404, detail="Esa regla no existe.")
        cases.registrar_auditoria(caso.gemelo_id, {"event_type": "regla_no_preguntar_borrada", "regla_id": regla_id})
        return Response(status_code=204)

    @router.get("/cuenta/historial", response_model=HistorialResponse, dependencies=[Depends(require_api_key)])
    def get_historial(cases: case_store_dep, access: access_dep, user_id: user_id_q = None) -> HistorialResponse:
        """What the merge of the old cases replaced or set aside (the most recent value won)."""
        caso = _cuenta(cases, access, user_id)
        with CONEXIONES.lock:
            filas = (
                CONEXIONES.con(cases.db_path)
                .execute(
                    "SELECT case_id_origen, tabla, motivo, clave, fila_json, momento FROM cuenta_fusion_historial "
                    "WHERE case_id_cuenta = ? ORDER BY seq",
                    (caso.gemelo_id,),
                )
                .fetchall()
            )
        return HistorialResponse(
            case_id=caso.gemelo_id,
            entradas=[
                EntradaFusion(
                    caso_origen=f["case_id_origen"],
                    tabla=f["tabla"],
                    motivo=f["motivo"],
                    clave=f["clave"],
                    datos=json.loads(f["fila_json"]),
                    momento=datetime.fromisoformat(f["momento"]),
                )
                for f in filas
            ],
        )

    return router
