"""The account's inbox for «Hoy»: everything that waits for the owner, from every source, in one answer.

Four lists, each newest-relevant first:

* ``visto_bueno`` — what waits for the owner's OK: the modules' pending actions (whatever prepared them: a
  specialist, a task, an MCP client, the browser agent, the UI), the task steps that ask the user, the tasks
  proposed and not accepted yet, the mail proposals and the council sessions waiting for their estimated cost to be
  accepted. Each item says how to answer it (``confirmar`` / ``rechazar``: the existing endpoints) and whether a
  «no volver a preguntar» rule could cover it (``admite_regla``: only actions that can be undone).
* ``plazos`` — dated things, soonest first: notices with a due date, tasks with ``vence``, mail items that need an
  action by a date. ``dias_restantes`` is computed when the inbox is asked for (Spain's calendar day), never stored.
* ``en_marcha`` — work in progress: tasks running or waiting for an event, council sessions deliberating, browser
  tasks.
* ``novedades`` — what happened lately (``DIAS_NOVEDADES``): unread notices with no date, actions that ran or failed
  (including those a rule ran without asking), tasks and council sessions that finished.

Read-only: building it changes nothing. Every source is optional (a table that does not exist yet is an empty list)
and a failing source is logged and left out, so one broken part never blanks the whole screen.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import json
import logging
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from asistente.nucleo.modulos.acciones import AccionStore, DatoQueSale, OrigenAccion, datos_que_salen
from asistente.nucleo.proactive.store import NotificationStore
from asistente.plataforma.sqlite import abrir_sqlite

logger = logging.getLogger(__name__)

DIAS_NOVEDADES = 7
DIAS_PRONTO = 7
# Mail items older than this are not offered as deadlines any more (the digest keeps them).
DIAS_CORREO = 60

FuenteVistoBueno = Literal["accion", "paso_tarea", "tarea_propuesta", "correo", "consejo"]
FuentePlazo = Literal["aviso", "tarea", "correo"]
FuenteEnMarcha = Literal["tarea", "consejo", "navegador"]
FuenteNovedad = Literal["aviso", "accion", "tarea", "consejo"]
Urgencia = Literal["vencido", "hoy", "pronto", "mas_adelante"]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Respuesta(_M):
    """How the UI answers an item: ``POST`` to ``ruta`` with ``cuerpo`` (``{}`` when None)."""

    ruta: str
    cuerpo: dict[str, Any] | None = None


class PendienteVistoBueno(_M):
    id: str  # unique in the inbox: "<fuente>:<id of the source>"
    fuente: FuenteVistoBueno
    titulo: str
    detalle: str = ""
    creada_el: datetime
    # A module action only: who prepared it, what leaves the app, whether it can be undone, for whom.
    origen: OrigenAccion | None = None
    modulo: str | None = None
    herramienta: str | None = None
    datos_que_salen: list[DatoQueSale] = Field(default_factory=list)
    reversible: bool = False
    destinatario: str | None = None
    conversacion_id: str | None = None
    # A council session: what it would cost (USD), shown before the owner accepts.
    coste_estimado_usd: Decimal | None = None
    tope_usd: Decimal | None = None
    vence: date | None = None
    confirmar: Respuesta
    rechazar: Respuesta | None = None
    # A «no volver a preguntar» rule could cover this kind of item (``POST /cuenta/reglas``).
    admite_regla: bool = False


class Plazo(_M):
    id: str
    fuente: FuentePlazo
    titulo: str
    detalle: str = ""
    fecha: date
    # Days from today (Spain) to ``fecha``: negative when it has passed. Computed on every request.
    dias_restantes: int
    urgencia: Urgencia
    importe: Decimal | None = None
    referencia: str


class EnMarcha(_M):
    id: str
    fuente: FuenteEnMarcha
    titulo: str
    estado: str
    detalle: str = ""
    actualizada_el: datetime | None = None
    referencia: str


class Novedad(_M):
    id: str
    fuente: FuenteNovedad
    titulo: str
    detalle: str = ""
    momento: datetime
    leida: bool = False
    # An action a «no volver a preguntar» rule ran without asking.
    por_regla: bool = False
    es_error: bool = False
    referencia: str


class Contadores(_M):
    visto_bueno: int
    plazos_vencidos: int
    plazos_esta_semana: int
    en_marcha: int
    novedades_sin_leer: int


class Bandeja(_M):
    case_id: str
    hoy: date
    generada_el: datetime
    visto_bueno: list[PendienteVistoBueno]
    plazos: list[Plazo]
    en_marcha: list[EnMarcha]
    novedades: list[Novedad]
    contadores: Contadores
    # Sources that could not be read this time (logged); the rest of the inbox is still right.
    fuentes_con_error: list[str] = Field(default_factory=list)


def urgencia(dias: int) -> Urgencia:
    if dias < 0:
        return "vencido"
    if dias == 0:
        return "hoy"
    return "pronto" if dias <= DIAS_PRONTO else "mas_adelante"


def _tablas(db_path: str) -> set[str]:
    conn = abrir_sqlite(db_path, timeout=30.0)
    try:
        return {str(f[0]) for f in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        conn.close()


def _utc(momento: datetime) -> datetime:
    return momento if momento.tzinfo is not None else momento.replace(tzinfo=UTC)


class _Recolector:
    def __init__(self, db_path: str, case_id: str, hoy: date, ahora: datetime) -> None:
        self.db_path = db_path
        self.case_id = case_id
        self.hoy = hoy
        self.ahora = ahora
        self.desde = ahora - timedelta(days=DIAS_NOVEDADES)
        self.tablas = _tablas(db_path)
        self.visto_bueno: list[PendienteVistoBueno] = []
        self.plazos: list[Plazo] = []
        self.en_marcha: list[EnMarcha] = []
        self.novedades: list[Novedad] = []
        self.errores: list[str] = []

    def plazo(self, **campos: Any) -> None:
        dias = (campos["fecha"] - self.hoy).days
        self.plazos.append(Plazo(dias_restantes=dias, urgencia=urgencia(dias), **campos))

    def reciente(self, momento: datetime | None) -> bool:
        return momento is not None and _utc(momento) >= self.desde

    def fuente(self, nombre: str, leer: Callable[[], None]) -> None:
        try:
            leer()
        except Exception:
            logger.exception("inbox source %s failed for %s", nombre, self.case_id)
            self.errores.append(nombre)

    # ------------------------------------------------------------------ sources

    def acciones(self, store: AccionStore) -> None:
        if "acciones_pendientes" not in self.tablas:
            return
        for accion in store.list(self.case_id):
            if accion.estado == "pendiente":
                self.visto_bueno.append(
                    PendienteVistoBueno(
                        id=f"accion:{accion.id}",
                        fuente="accion",
                        titulo=accion.resumen,
                        creada_el=accion.created_at,
                        origen=accion.origen,
                        modulo=accion.modulo,
                        herramienta=accion.herramienta,
                        datos_que_salen=accion.datos_que_salen,
                        reversible=accion.reversible,
                        destinatario=accion.destinatario,
                        conversacion_id=accion.conversacion_id,
                        confirmar=Respuesta(ruta=f"/acciones/{accion.id}/confirmar"),
                        rechazar=Respuesta(ruta=f"/acciones/{accion.id}/rechazar"),
                        admite_regla=accion.reversible,
                    )
                )
            elif accion.estado in ("ejecutada", "fallida") and self.reciente(accion.decided_at):
                assert accion.decided_at is not None
                self.novedades.append(
                    Novedad(
                        id=f"accion:{accion.id}",
                        fuente="accion",
                        titulo=("Hecho: " if accion.estado == "ejecutada" else "No se pudo hacer: ") + accion.resumen,
                        detalle=(accion.resultado or "")[:600],
                        momento=accion.decided_at,
                        leida=False,
                        por_regla=accion.regla_id is not None,
                        es_error=accion.es_error,
                        referencia=accion.id,
                    )
                )

    def avisos(self, store: NotificationStore) -> None:
        if "notifications" not in self.tablas:
            return
        for aviso in store.list(self.case_id):
            if aviso.due_date is not None and aviso.read_at is None:
                self.plazo(
                    id=f"aviso:{aviso.id}",
                    fuente="aviso",
                    titulo=aviso.title,
                    detalle=aviso.body[:600],
                    fecha=aviso.due_date,
                    importe=aviso.amount,
                    referencia=aviso.id,
                )
            elif aviso.due_date is None and (aviso.read_at is None or self.reciente(aviso.created_at)):
                self.novedades.append(
                    Novedad(
                        id=f"aviso:{aviso.id}",
                        fuente="aviso",
                        titulo=aviso.title,
                        detalle=aviso.body[:600],
                        momento=aviso.created_at,
                        leida=aviso.read_at is not None,
                        es_error=False,
                        referencia=aviso.id,
                    )
                )

    def tareas(self) -> None:
        if "tareas" not in self.tablas:
            return
        from asistente.nucleo.tareas.almacen import TareaStore

        store = TareaStore(self.db_path)
        try:
            tareas = store.list(self.case_id)
        finally:
            store.close()
        for tarea in tareas:
            ref = tarea.id
            if tarea.estado == "propuesta":
                self.visto_bueno.append(
                    PendienteVistoBueno(
                        id=f"tarea_propuesta:{tarea.id}",
                        fuente="tarea_propuesta",
                        titulo=f"Empezar la tarea «{tarea.titulo}»",
                        detalle=tarea.objetivo[:600],
                        creada_el=tarea.creada,
                        vence=tarea.vence,
                        confirmar=Respuesta(ruta=f"/tareas/{tarea.id}/aceptar"),
                        rechazar=Respuesta(ruta=f"/tareas/{tarea.id}/cancelar"),
                    )
                )
            for paso in tarea.pasos:
                espera = paso.espera_actual
                # A step waiting on an action is already in the list as that action.
                if paso.estado == "esperando" and espera is not None and espera.motivo == "usuario":
                    self.visto_bueno.append(
                        PendienteVistoBueno(
                            id=f"paso_tarea:{tarea.id}:{paso.id}",
                            fuente="paso_tarea",
                            titulo=f"{tarea.titulo}: {paso.titulo}",
                            detalle=espera.detalle,
                            creada_el=espera.desde,
                            vence=tarea.vence,
                            confirmar=Respuesta(ruta=f"/tareas/{tarea.id}/pasos/{paso.id}/confirmar"),
                            rechazar=Respuesta(ruta=f"/tareas/{tarea.id}/pasos/{paso.id}/omitir"),
                        )
                    )
            if tarea.vence is not None and tarea.estado not in ("completada", "cancelada", "fallida"):
                self.plazo(
                    id=f"tarea:{tarea.id}",
                    fuente="tarea",
                    titulo=tarea.titulo,
                    detalle=tarea.objetivo[:600],
                    fecha=tarea.vence,
                    referencia=ref,
                )
            if tarea.estado in ("activa", "esperando_evento", "esperando_usuario", "pausada"):
                hechos = sum(1 for p in tarea.pasos if p.estado in ("hecho", "omitido"))
                self.en_marcha.append(
                    EnMarcha(
                        id=f"tarea:{tarea.id}",
                        fuente="tarea",
                        titulo=tarea.titulo,
                        estado=tarea.estado,
                        detalle=f"{hechos} de {len(tarea.pasos)} pasos",
                        actualizada_el=tarea.actualizada,
                        referencia=ref,
                    )
                )
            elif tarea.estado in ("completada", "fallida") and self.reciente(tarea.terminada or tarea.actualizada):
                self.novedades.append(
                    Novedad(
                        id=f"tarea:{tarea.id}",
                        fuente="tarea",
                        titulo=("Terminada: " if tarea.estado == "completada" else "No se pudo terminar: ")
                        + tarea.titulo,
                        momento=tarea.terminada or tarea.actualizada,
                        es_error=tarea.estado == "fallida",
                        referencia=ref,
                    )
                )

    def correo(self) -> None:
        if "correo_propuestas" not in self.tablas:
            return
        from asistente.capacidades.correo import almacen as correo

        for propuesta in correo.propuestas(self.case_id, estado="pendiente", db_path=self.db_path):
            self.visto_bueno.append(
                PendienteVistoBueno(
                    id=f"correo:{propuesta.id}",
                    fuente="correo",
                    titulo=propuesta.titulo,
                    detalle=propuesta.explicacion,
                    creada_el=propuesta.creada,
                    modulo=propuesta.destino,
                    herramienta=propuesta.herramienta,
                    datos_que_salen=datos_que_salen({c.campo: c.valor for c in propuesta.evidencias}),
                    confirmar=Respuesta(ruta=f"/correo/propuestas/{propuesta.id}/confirmar"),
                    rechazar=Respuesta(ruta=f"/correo/propuestas/{propuesta.id}/rechazar"),
                )
            )
        desde = self.hoy - timedelta(days=DIAS_CORREO)
        for elemento in correo.elementos(self.case_id, desde=desde, db_path=self.db_path):
            if elemento.plazo is None or not elemento.requiere_accion:
                continue
            self.plazo(
                id=f"correo:{elemento.id}",
                fuente="correo",
                titulo=elemento.asunto or f"Correo de {elemento.organismo or elemento.comercio or elemento.dominio}",
                detalle=elemento.organismo or elemento.comercio or elemento.dominio,
                fecha=elemento.plazo,
                referencia=elemento.id,
            )

    def consejo(self) -> None:
        if "consejo_sesiones" not in self.tablas:
            return
        from asistente.nucleo.consejo.almacen import AlmacenConsejo

        for registro in AlmacenConsejo(self.db_path).listar(self.case_id):
            sesion = registro.sesion
            ruta = f"/cases/{self.case_id}/consejo/{sesion.id}"
            pregunta = sesion.pregunta_usuario[:300]
            if sesion.estado == "pendiente_confirmacion":
                self.visto_bueno.append(
                    PendienteVistoBueno(
                        id=f"consejo:{sesion.id}",
                        fuente="consejo",
                        titulo="Reunir al consejo para estudiar tu pregunta",
                        detalle=pregunta,
                        creada_el=sesion.creada,
                        coste_estimado_usd=sesion.estimacion_usd,
                        tope_usd=sesion.tope_usd,
                        confirmar=Respuesta(ruta=f"{ruta}/confirmar"),
                        rechazar=Respuesta(ruta=f"{ruta}/rechazar"),
                    )
                )
            elif sesion.estado in ("en_cola", "instruyendo", "deliberando", "sintetizando"):
                self.en_marcha.append(
                    EnMarcha(
                        id=f"consejo:{sesion.id}",
                        fuente="consejo",
                        titulo="El consejo estudia tu pregunta",
                        estado=sesion.estado,
                        detalle=pregunta,
                        actualizada_el=sesion.actualizada,
                        referencia=sesion.id,
                    )
                )
            elif sesion.estado in ("terminada", "fallida") and self.reciente(sesion.actualizada):
                self.novedades.append(
                    Novedad(
                        id=f"consejo:{sesion.id}",
                        fuente="consejo",
                        titulo="El consejo ha terminado" if sesion.estado == "terminada" else "El consejo no terminó",
                        detalle=pregunta,
                        momento=sesion.actualizada,
                        es_error=sesion.estado == "fallida",
                        referencia=sesion.id,
                    )
                )

    def navegador(self) -> None:
        if "navegador_tareas" not in self.tablas:
            return
        conn = abrir_sqlite(self.db_path, timeout=30.0, filas=True)
        try:
            filas = conn.execute(
                "SELECT id, clave, estado, actualizada, payload_json FROM navegador_tareas "
                "WHERE case_id = ? AND estado IN ('preparada', 'en_curso', 'esperando_login', 'trabajando') "
                "ORDER BY creada DESC",
                (self.case_id,),
            ).fetchall()
        finally:
            conn.close()
        for fila in filas:
            try:
                titulo = str(json.loads(fila["payload_json"] or "{}").get("titulo") or fila["clave"])
            except ValueError:
                titulo = str(fila["clave"])
            self.en_marcha.append(
                EnMarcha(
                    id=f"navegador:{fila['id']}",
                    fuente="navegador",
                    titulo=titulo,
                    estado=str(fila["estado"]),
                    actualizada_el=_momento(fila["actualizada"]),
                    referencia=str(fila["id"]),
                )
            )


def _momento(valor: Any) -> datetime | None:
    if isinstance(valor, datetime):
        return valor
    if isinstance(valor, str) and valor:
        try:
            return _utc(datetime.fromisoformat(valor))
        except ValueError:
            return None
    return None


def construir(
    db_path: str,
    case_id: str,
    *,
    acciones: AccionStore,
    avisos: NotificationStore,
    hoy: date,
    ahora: datetime | None = None,
) -> Bandeja:
    """The inbox of the account whose expediente is ``case_id`` (already resolved and checked by the caller)."""
    momento = ahora or datetime.now(UTC)
    r = _Recolector(db_path, case_id, hoy, momento)
    r.fuente("acciones", lambda: r.acciones(acciones))
    r.fuente("avisos", lambda: r.avisos(avisos))
    r.fuente("tareas", r.tareas)
    r.fuente("correo", r.correo)
    r.fuente("consejo", r.consejo)
    r.fuente("navegador", r.navegador)
    r.visto_bueno.sort(key=lambda v: _utc(v.creada_el), reverse=True)
    r.plazos.sort(key=lambda p: (p.fecha, p.titulo))
    r.en_marcha.sort(key=lambda e: _utc(e.actualizada_el or momento), reverse=True)
    r.novedades.sort(key=lambda n: _utc(n.momento), reverse=True)
    return Bandeja(
        case_id=case_id,
        hoy=hoy,
        generada_el=momento,
        visto_bueno=r.visto_bueno,
        plazos=r.plazos,
        en_marcha=r.en_marcha,
        novedades=r.novedades,
        contadores=Contadores(
            visto_bueno=len(r.visto_bueno),
            plazos_vencidos=sum(1 for p in r.plazos if p.dias_restantes < 0),
            plazos_esta_semana=sum(1 for p in r.plazos if 0 <= p.dias_restantes <= DIAS_PRONTO),
            en_marcha=len(r.en_marcha),
            novedades_sin_leer=sum(1 for n in r.novedades if not n.leida),
        ),
        fuentes_con_error=r.errores,
    )


__all__ = [
    "DIAS_NOVEDADES",
    "Bandeja",
    "Contadores",
    "EnMarcha",
    "Novedad",
    "PendienteVistoBueno",
    "Plazo",
    "Respuesta",
    "construir",
    "urgencia",
]
