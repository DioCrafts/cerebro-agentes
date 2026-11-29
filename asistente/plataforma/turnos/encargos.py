"""«Encargos»: one view over the long jobs, and the research as a stored job that outlives its client.

* :class:`GestorInvestigaciones` runs a research (``capacidades/investigacion`` through the capability contract,
  ``pedir``) in a thread of its own, queued behind ``ENCARGOS_MAX_INVESTIGACIONES_SIMULTANEAS``. The request, the
  state and the final report live in the ``encargos`` table, so closing the tab, changing conversation or losing
  coverage loses nothing; «Detener» cancels it at its next model call. Its model calls are tagged with the job's
  id in ``llm_usage`` (the running cost).
* :func:`listar` reads the research jobs, the multi-step tasks (``nucleo/tareas``), the council sessions
  (``nucleo/consejo``) and the browser missions (``capacidades/navegador``) of the owner's cases and maps each
  one onto the same row (:class:`~asistente.plataforma.turnos.modelo.FilaEncargo`) with a normalised state:
  ``en_marcha``, ``espera_visto_bueno``, ``terminado`` (with its ``desenlace``) or ``fallido``.
"""

from __future__ import annotations

from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from decimal import Decimal
import logging
import threading
from typing import Any
from uuid import uuid4

from asistente.plataforma import settings
from asistente.plataforma.turnos.almacen import AlmacenTurnos
from asistente.plataforma.turnos.modelo import (
    FINALES_INVESTIGACION,
    Desenlace,
    EncargoGuardado,
    EstadoEncargo,
    FilaEncargo,
    ListaEncargos,
    Progreso,
    TipoEncargo,
)
from asistente.plataforma.turnos.vivos import PROCESO

logger = logging.getLogger(__name__)

FASE_EN_COLA = "En cola"
FASE_INVESTIGANDO = "Buscando y contrastando fuentes"
FASE_TERMINADO = "Informe listo"
ERROR_INTERNO = "No se pudo completar la investigación. Inténtalo de nuevo."
ERROR_INTERRUMPIDO = "La investigación se interrumpió porque el servicio se reinició. Vuelve a lanzarla."
DETENIDO = "Has detenido la investigación."


def enlace_investigacion(encargo_id: str) -> str:
    return f"/encargos/investigacion/{encargo_id}"


# --- who is looking ---------------------------------------------------------------------------------------------


class Miradas:
    """Open streams per owner and per job in this process: a job that ends while one is open sends no push."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cuenta: dict[str, int] = {}

    @contextmanager
    def mirando(self, *claves: str) -> Generator[None]:
        with self._lock:
            for clave in claves:
                self._cuenta[clave] = self._cuenta.get(clave, 0) + 1
        try:
            yield
        finally:
            with self._lock:
                for clave in claves:
                    restante = self._cuenta.get(clave, 0) - 1
                    if restante > 0:
                        self._cuenta[clave] = restante
                    else:
                        self._cuenta.pop(clave, None)

    def alguien(self, *claves: str) -> bool:
        with self._lock:
            return any(self._cuenta.get(clave) for clave in claves)


# --- the research job -------------------------------------------------------------------------------------------


Ejecutor = Callable[[dict[str, Any], Any], dict[str, Any]]


class GestorInvestigaciones:
    """The research jobs of this process."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancelaciones: dict[str, threading.Event] = {}
        self._plazas = threading.BoundedSemaphore(settings.ENCARGOS_MAX_INVESTIGACIONES_SIMULTANEAS)
        self.miradas = Miradas()
        from asistente.plataforma.turnos.aviso import avisar_por_push

        self.avisador: Callable[..., None] | None = avisar_por_push

    def en_marcha(self, encargo_id: str) -> bool:
        with self._lock:
            return encargo_id in self._cancelaciones

    def lanzar(
        self,
        almacen: AlmacenTurnos,
        *,
        propietario: str,
        user_id: str | None,
        case_id: str | None,
        peticion: dict[str, Any],
        ejecutar: Ejecutor,
        al_terminar: Callable[[EncargoGuardado], None] | None = None,
    ) -> EncargoGuardado:
        """Store the job and start it. ``ejecutar(peticion, contexto_consumo)`` runs the research and returns the
        report; it raises a ``PeticionDenegadaError`` (refused: the message is for the user) or anything else."""
        encargo_id = f"enc_{uuid4().hex}"
        pregunta = str(peticion.get("pregunta", "")).strip()
        titulo = " ".join(pregunta.split())[:120] or "Investigación"
        encargo = almacen.crear_encargo(
            encargo_id,
            propietario=propietario,
            tipo="investigacion",
            case_id=case_id,
            titulo=titulo,
            peticion=peticion,
            proceso=PROCESO,
        )
        cancelacion = threading.Event()
        with self._lock:
            self._cancelaciones[encargo_id] = cancelacion

        def hilo() -> None:
            try:
                self._correr(almacen, encargo_id, propietario, user_id, case_id, peticion, ejecutar, cancelacion)
            finally:
                with self._lock:
                    self._cancelaciones.pop(encargo_id, None)
                final = almacen.encargo(encargo_id)
                if final is not None:
                    self._quizas_avisar(almacen, final, propietario)
                    if al_terminar is not None:
                        al_terminar(final)

        threading.Thread(target=hilo, name=f"investigacion-{encargo_id[4:12]}", daemon=True).start()
        return encargo

    def _correr(
        self,
        almacen: AlmacenTurnos,
        encargo_id: str,
        propietario: str,
        user_id: str | None,
        case_id: str | None,
        peticion: dict[str, Any],
        ejecutar: Ejecutor,
        cancelacion: threading.Event,
    ) -> None:
        from asistente.capacidades.contrato import PeticionDenegadaError
        from asistente.plataforma.ops.consumo import PresupuestoAgotadoError, TurnoCanceladoError, contexto_consumo

        while not self._plazas.acquire(timeout=0.5):
            if cancelacion.is_set():
                almacen.actualizar_encargo(encargo_id, estado="cancelado", fase=DETENIDO)
                return
        try:
            if cancelacion.is_set():
                almacen.actualizar_encargo(encargo_id, estado="cancelado", fase=DETENIDO)
                return
            almacen.actualizar_encargo(encargo_id, estado="en_curso", fase=FASE_INVESTIGANDO)
            try:
                with contexto_consumo(
                    user_id=user_id, case_id=case_id, cancelacion=cancelacion, turno_id=encargo_id
                ) as consumo:
                    informe = ejecutar(peticion, consumo)
            except TurnoCanceladoError:
                almacen.actualizar_encargo(encargo_id, estado="cancelado", fase=DETENIDO)
                return
            except (PeticionDenegadaError, PresupuestoAgotadoError) as exc:
                almacen.actualizar_encargo(encargo_id, estado="fallido", fase=None, error=str(exc)[:500])
                return
            except Exception:
                logger.exception("a research job failed")
                almacen.actualizar_encargo(encargo_id, estado="fallido", error=ERROR_INTERNO)
                return
            if cancelacion.is_set():
                almacen.actualizar_encargo(encargo_id, estado="cancelado", fase=DETENIDO)
                return
            almacen.actualizar_encargo(encargo_id, estado="terminado", fase=FASE_TERMINADO, resultado=informe)
        finally:
            self._plazas.release()

    def detener(self, almacen: AlmacenTurnos, encargo: EncargoGuardado) -> bool:
        """Cancel a job of this process now (at its next model call). One left by a dead process is closed."""
        with self._lock:
            cancelacion = self._cancelaciones.get(encargo.id)
        if cancelacion is not None:
            cancelacion.set()
            return True
        if encargo.estado in FINALES_INVESTIGACION:
            return False
        return almacen.actualizar_encargo(encargo.id, estado="cancelado", fase=DETENIDO)

    def cerrar_huerfanos(self, almacen: AlmacenTurnos) -> int:
        """Jobs another process left running when it stopped: nothing will finish them."""
        cerrados = 0
        for encargo_id in almacen.encargos_huerfanos(proceso=PROCESO):
            cerrados += int(almacen.actualizar_encargo(encargo_id, estado="interrumpido", error=ERROR_INTERRUMPIDO))
        return cerrados

    def _quizas_avisar(self, almacen: AlmacenTurnos, encargo: EncargoGuardado, propietario: str) -> None:
        if encargo.estado not in ("terminado", "fallido") or self.avisador is None:
            return
        if self.miradas.alguien(f"encargo:{encargo.id}", f"lista:{propietario}"):
            return
        try:
            self.avisador(propietario=propietario, enlace=enlace_investigacion(encargo.id), db_path=almacen.db_path)
        except Exception:
            logger.warning("the push notice of a finished research job failed", exc_info=True)


_investigaciones = GestorInvestigaciones()


def investigaciones() -> GestorInvestigaciones:
    return _investigaciones


# --- the common view --------------------------------------------------------------------------------------------


def _coste(db_path: str, encargo_id: str) -> Decimal | None:
    try:
        from asistente.plataforma.ops.consumo import ConsumoStore

        store = ConsumoStore(db_path)
        try:
            return store.coste_de_turno(encargo_id)
        finally:
            store.close()
    except Exception:
        logger.warning("could not read the cost of a job", exc_info=True)
        return None


_INVESTIGACION: dict[str, tuple[EstadoEncargo, Desenlace | None]] = {
    "en_cola": ("en_marcha", None),
    "en_curso": ("en_marcha", None),
    "terminado": ("terminado", "completado"),
    "cancelado": ("terminado", "cancelado"),
    "fallido": ("fallido", None),
    "interrumpido": ("fallido", None),
}
_CONSEJO: dict[str, tuple[EstadoEncargo, Desenlace | None]] = {
    "pendiente_confirmacion": ("espera_visto_bueno", None),
    "en_cola": ("en_marcha", None),
    "instruyendo": ("en_marcha", None),
    "deliberando": ("en_marcha", None),
    "sintetizando": ("en_marcha", None),
    "terminada": ("terminado", "completado"),
    "cancelada": ("terminado", "cancelado"),
    "rechazada": ("terminado", "descartado"),
    "fallida": ("fallido", None),
}
_TAREA: dict[str, tuple[EstadoEncargo, Desenlace | None]] = {
    "propuesta": ("espera_visto_bueno", None),
    "activa": ("en_marcha", None),
    "esperando_evento": ("en_marcha", None),
    "esperando_usuario": ("espera_visto_bueno", None),
    "pausada": ("espera_visto_bueno", None),
    "completada": ("terminado", "completado"),
    "cancelada": ("terminado", "cancelado"),
    "fallida": ("fallido", None),
}
_NAVEGADOR: dict[str, tuple[EstadoEncargo, Desenlace | None]] = {
    "preparada": ("espera_visto_bueno", None),
    "en_curso": ("en_marcha", None),
    "trabajando": ("en_marcha", None),
    "esperando_login": ("espera_visto_bueno", None),
    # Filled in and stopped before the irreversible click: the user confirms the send.
    "detenido_antes_de_enviar": ("espera_visto_bueno", None),
    "descargado": ("terminado", "completado"),
    "importado": ("terminado", "completado"),
    "respondido": ("terminado", "completado"),
    "cerrada": ("terminado", "completado"),
    "cancelada": ("terminado", "cancelado"),
    "fallida": ("fallido", None),
    "login_no_completado": ("fallido", None),
}


def _normalizado(tabla: dict[str, tuple[EstadoEncargo, Desenlace | None]], estado: str) -> tuple[EstadoEncargo, Any]:
    # A state added later reads as running until it is mapped (never as finished: nothing gets lost from view).
    return tabla.get(estado, ("en_marcha", None))


def de_investigacion(encargo: EncargoGuardado, db_path: str) -> FilaEncargo:
    estado, desenlace = _normalizado(_INVESTIGACION, encargo.estado)
    return FilaEncargo(
        id=encargo.id,
        tipo="investigacion",
        titulo=encargo.titulo,
        estado=estado,
        estado_detalle=encargo.estado,
        desenlace=desenlace,
        case_id=encargo.case_id,
        creado=encargo.creado,
        actualizado=encargo.actualizado,
        terminado=encargo.terminado,
        progreso=Progreso(texto=encargo.error if encargo.estado in ("fallido", "interrumpido") else encargo.fase),
        coste_usd=_coste(db_path, encargo.id),
        enlace=enlace_investigacion(encargo.id),
        api=f"/encargos/investigacion/{encargo.id}",
        eventos=f"/encargos/investigacion/{encargo.id}/eventos",
    )


def de_consejo(registro: Any) -> FilaEncargo:
    sesion = registro.sesion
    estado, desenlace = _normalizado(_CONSEJO, sesion.estado)
    fases = [p for p in registro.extra.progreso if p.tipo == "fase"]
    return FilaEncargo(
        id=sesion.id,
        tipo="consejo",
        titulo=" ".join(sesion.pregunta_usuario.split())[:120] or "Consejo",
        estado=estado,
        estado_detalle=sesion.estado,
        desenlace=desenlace,
        case_id=sesion.case_id,
        creado=sesion.creada,
        actualizado=sesion.actualizada,
        terminado=sesion.actualizada if estado in ("terminado", "fallido") else None,
        progreso=Progreso(texto=sesion.fase or (fases[-1].fase if fases else None)),
        coste_usd=sesion.coste.usd.quantize(Decimal("0.0001")),
        enlace=f"/encargos/consejo/{sesion.id}",
        api=f"/cases/{sesion.case_id}/consejo/{sesion.id}",
        eventos=f"/cases/{sesion.case_id}/consejo/{sesion.id}/eventos",
    )


def de_tarea(tarea: Any) -> FilaEncargo:
    from asistente.nucleo.tareas.servicio import ETIQUETAS_ESTADO

    estado, desenlace = _normalizado(_TAREA, tarea.estado)
    return FilaEncargo(
        id=tarea.id,
        tipo="tarea",
        titulo=tarea.titulo,
        estado=estado,
        estado_detalle=tarea.estado,
        desenlace=desenlace,
        case_id=tarea.case_id,
        creado=tarea.creada,
        actualizado=tarea.actualizada,
        terminado=tarea.terminada,
        progreso=Progreso(
            hechos=sum(1 for p in tarea.pasos if p.estado in ("hecho", "omitido")),
            total=len(tarea.pasos),
            texto=ETIQUETAS_ESTADO.get(tarea.estado),
        ),
        coste_usd=None,
        enlace=f"/encargos/tarea/{tarea.id}",
        api=f"/tareas/{tarea.id}",
    )


def de_navegador(tarea: Any) -> FilaEncargo:
    estado, desenlace = _normalizado(_NAVEGADOR, tarea.estado)
    with tarea.lock:
        pasos = list(tarea.pasos)
        ultimo = tarea.eventos[-1].texto if tarea.eventos else None
    terminados = sum(1 for p in pasos if p.get("estado") not in ("en_curso", "pendiente"))
    return FilaEncargo(
        id=tarea.id,
        tipo="navegador",
        titulo=tarea.titulo,
        estado=estado,
        estado_detalle=tarea.estado,
        desenlace=desenlace,
        case_id=tarea.case_id,
        creado=tarea.creada,
        actualizado=tarea.actualizada,
        terminado=tarea.terminada,
        progreso=Progreso(hechos=terminados if pasos else None, total=len(pasos) or None, texto=ultimo),
        coste_usd=None,
        enlace=f"/encargos/navegador/{tarea.id}",
        api=f"/navegador/tareas/{tarea.id}",
        eventos=f"/navegador/tareas/{tarea.id}/eventos",
    )


def _de_casos(
    tipo: TipoEncargo,
    case_ids: Iterable[str],
    leer: Callable[[str], list[FilaEncargo]],
    encargos: list[FilaEncargo],
    no_disponibles: list[TipoEncargo],
) -> None:
    try:
        for case_id in case_ids:
            encargos.extend(leer(case_id))
    except Exception:  # one source down must not empty the whole view
        logger.warning("jobs of type %s could not be read", tipo, exc_info=True)
        no_disponibles.append(tipo)


def listar(
    almacen: AlmacenTurnos,
    *,
    propietario: str,
    user_id: str | None,
    case_ids: list[str],
    tipos: frozenset[str] | None = None,
    estados: frozenset[str] | None = None,
    limite: int = 100,
) -> ListaEncargos:
    """Every job of the owner (their cases' and their research), most recently updated first."""
    encargos: list[FilaEncargo] = []
    no_disponibles: list[TipoEncargo] = []

    def quiere(tipo: TipoEncargo) -> bool:
        return tipos is None or tipo in tipos

    if quiere("investigacion"):
        try:
            investigaciones().cerrar_huerfanos(almacen)
            encargos.extend(de_investigacion(e, almacen.db_path) for e in almacen.encargos_de(propietario))
        except Exception:
            logger.warning("research jobs could not be read", exc_info=True)
            no_disponibles.append("investigacion")
    if quiere("consejo"):
        from asistente.nucleo.consejo.servicio import servicio_para

        consejo = servicio_para(almacen.db_path)
        _de_casos(
            "consejo",
            case_ids,
            lambda cid: [
                de_consejo(r)
                for r in consejo.listar(cid)
                if user_id is None or getattr(r.sesion, "user_id", None) in (None, user_id)
            ],
            encargos,
            no_disponibles,
        )
    if quiere("tarea"):
        from asistente.nucleo.tareas.almacen import TareaStore

        store = TareaStore(almacen.db_path)
        try:
            _de_casos("tarea", case_ids, lambda cid: [de_tarea(t) for t in store.list(cid)], encargos, no_disponibles)
        finally:
            store.close()
    if quiere("navegador") and settings.NAVEGADOR_ACTIVO:
        from asistente.capacidades.navegador.tareas import gestor

        navegador = gestor()
        _de_casos(
            "navegador",
            case_ids,
            lambda cid: [
                de_navegador(t) for t in navegador.de_caso(cid) if user_id is None or t.user_id in (None, user_id)
            ],
            encargos,
            no_disponibles,
        )
    if estados is not None:
        encargos = [e for e in encargos if e.estado in estados]
    encargos.sort(key=lambda e: e.actualizado, reverse=True)
    return ListaEncargos(encargos=encargos[:limite], no_disponibles=no_disponibles)


__all__ = [
    "GestorInvestigaciones",
    "Miradas",
    "de_consejo",
    "de_investigacion",
    "de_navegador",
    "de_tarea",
    "enlace_investigacion",
    "investigaciones",
    "listar",
]
