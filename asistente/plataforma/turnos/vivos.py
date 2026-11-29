"""The turns running in this process: their events, who is listening, the disconnection margin and «Detener».

A turn runs in its own thread, decoupled from the HTTP request that started it:

* Every event it emits gets the next ``seq`` and goes to memory at once (live listeners are woken) and to the
  store within half a second (:class:`Volcador`), so a client that comes back — in this process or, with several
  workers, in another one — replays what it missed from its ``Last-Event-ID``.
* Listeners are counted. When the last one leaves, the turn keeps running for
  ``TURNO_MARGEN_DESCONEXION_SEGUNDOS``; if nobody came back by then it is cancelled (``abandonado``). With a
  margin of 0 it stops at once, as before the durable turns.
* «Detener» (``POST /turnos/{id}/detener``) cancels it now. A stop asked through another process is written to
  the store and picked up by the owning process within half a second.
* The owning process beats (``turnos.actualizado``) while the turn runs; a turn whose process stopped beating is
  closed as ``interrumpido`` by whoever reads it next.

When a turn ends it is closed in the store with its state, answer or error, duration and cost (the sum of its
model calls in ``llm_usage``), and the push notice goes out when it took long and nobody was watching.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
import logging
import os
import socket
import threading
import time
from typing import Any, Protocol
from uuid import uuid4

from asistente.plataforma import settings
from asistente.plataforma.api import sse
from asistente.plataforma.turnos.almacen import AlmacenTurnos, ahora
from asistente.plataforma.turnos.modelo import EventoTurno

logger = logging.getLogger(__name__)

# This process, as written on the turns it runs (several API workers can share the database).
PROCESO = f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex[:8]}"

# Events that close a turn's stream.
TERMINALES = frozenset({"result", "error"})
# Fragments of the answer as it is written: many, and the final answer carries the whole text, so past the cap they
# still go live but are not kept for the replay.
FRAGMENTOS = frozenset({"progress:text_delta"})

INTERVALO_VOLCADO_SEGUNDOS = 0.5
INTERVALO_LATIDO_SEGUNDOS = 10.0
# A running turn whose process has not beaten for this long is taken as interrupted.
LATIDO_CADUCADO_SEGUNDOS = 60.0
LATIDO_FLUJO_SEGUNDOS = 10.0
COMPROBAR_DESCONEXION_SEGUNDOS = 1.0
# Following a turn run by another process: how often its new events are read from the store.
INTERVALO_SONDEO_SEGUNDOS = 0.5
# The stop asked through another process: written in ``turnos.motivo`` while the turn runs.
DETENCION_PEDIDA = "detencion_pedida"

DETALLE_CANCELADO = {
    "detenido": "Has detenido la consulta.",
    "abandonado": "La consulta se detuvo porque nadie volvió a abrirla a tiempo.",
    "conversacion_borrada": "La conversación se borró mientras se respondía.",
}
DETALLE_INTERRUMPIDO = "La consulta se interrumpió porque el servicio se reinició. Vuelve a preguntar."
# Status of the terminal ``error`` event of a turn that did not end on its own (nginx's «client closed request»).
ESTADO_CANCELADO = 499


class Avisador(Protocol):
    def __call__(self, *, propietario: str, enlace: str, db_path: str) -> None: ...


@dataclass
class TurnoVivo:
    id: str
    propietario: str
    conversacion_id: str
    case_id: str | None
    almacen: AlmacenTurnos
    cancelacion: threading.Event = field(default_factory=threading.Event)
    motivo_cancelacion: str | None = None
    eventos: list[EventoTurno] = field(default_factory=list)
    oyentes: int = 0
    # A terminal event went out: the client has its answer (or its error), nothing can cancel it any more.
    respondido: bool = False
    # The thread ended and the turn is closed in the store.
    terminado: bool = False
    inicio: float = field(default_factory=time.monotonic)
    _seq: int = 0
    _guardados: int = 0
    _sin_guardar: list[EventoTurno] = field(default_factory=list)
    _despertadores: list[Callable[[], None]] = field(default_factory=list)
    _temporizador: threading.Timer | None = None
    _ultimo_latido: float = field(default_factory=time.monotonic)
    _lock: threading.RLock = field(default_factory=threading.RLock)

    @property
    def ultimo_seq(self) -> int:
        with self._lock:
            return self._seq

    def publicar(self, nombre: str, datos: Any) -> int:
        """Number the event, keep it and wake the listeners. Called from the turn's thread."""
        with self._lock:
            self._seq += 1
            evento = EventoTurno(seq=self._seq, nombre=nombre, datos=datos)
            self.eventos.append(evento)
            if nombre in TERMINALES:
                self.respondido = True
            clave = f"{nombre}:{datos.get('type')}" if isinstance(datos, dict) else nombre
            if clave not in FRAGMENTOS or self._guardados < settings.TURNO_MAX_EVENTOS:
                self._sin_guardar.append(evento)
                self._guardados += 1
            despertadores = list(self._despertadores)
        for despertar in despertadores:
            despertar()
        return evento.seq

    def desde(self, seq: int) -> list[EventoTurno]:
        with self._lock:
            return [e for e in self.eventos if e.seq > seq]

    def volcar(self) -> None:
        """Write what is not in the store yet (and beat if it is time)."""
        with self._lock:
            pendientes, self._sin_guardar = self._sin_guardar, []
        if pendientes:
            try:
                self.almacen.anadir_eventos(self.id, pendientes)
                self._ultimo_latido = time.monotonic()
            except Exception:
                logger.exception("could not store the events of a turn")
                with self._lock:  # tried again on the next pass
                    self._sin_guardar[:0] = pendientes
            return
        if time.monotonic() - self._ultimo_latido >= INTERVALO_LATIDO_SEGUNDOS:
            self._ultimo_latido = time.monotonic()
            try:
                self.almacen.latido(self.id)
            except Exception:
                logger.warning("could not beat a running turn", exc_info=True)

    def cancelar(self, motivo: str) -> bool:
        with self._lock:
            if self.terminado or self.respondido or self.cancelacion.is_set():
                return False
            self.motivo_cancelacion = motivo
            self.cancelacion.set()
            self._parar_temporizador()
            despertadores = list(self._despertadores)
        for despertar in despertadores:
            despertar()
        return True

    def _parar_temporizador(self) -> None:
        if self._temporizador is not None:
            self._temporizador.cancel()
            self._temporizador = None

    def entra_oyente(self, despertar: Callable[[], None]) -> None:
        with self._lock:
            self.oyentes += 1
            self._despertadores.append(despertar)
            self._parar_temporizador()

    def sale_oyente(self, despertar: Callable[[], None]) -> None:
        """The last listener leaving starts the margin (or cancels at once with a margin of 0)."""
        with self._lock:
            self.oyentes = max(0, self.oyentes - 1)
            if despertar in self._despertadores:
                self._despertadores.remove(despertar)
            if self.oyentes or self.terminado or self.respondido:
                return
            margen = settings.TURNO_MARGEN_DESCONEXION_SEGUNDOS
            if margen <= 0:
                inmediato = True
            else:
                inmediato = False
                self._parar_temporizador()
                self._temporizador = threading.Timer(margen, self._margen_agotado)
                self._temporizador.daemon = True
                self._temporizador.start()
        if inmediato:
            self.cancelar("abandonado")

    def _margen_agotado(self) -> None:
        with self._lock:
            if self.oyentes or self.terminado:
                return
        logger.info("turn %s cancelled: nobody came back within the disconnection margin", self.id)
        self.cancelar("abandonado")


@dataclass
class _Cierre:
    estado: str
    motivo: str | None = None
    resultado: dict[str, Any] | None = None
    error: dict[str, Any] | None = None


class GestorTurnos:
    """The process-wide registry of running turns (one per process: :func:`gestor`)."""

    def __init__(self, *, coste_de: Callable[[str, str], Decimal | None] | None = None) -> None:
        self._vivos: dict[str, TurnoVivo] = {}
        self._lock = threading.Lock()
        self._volcador: threading.Thread | None = None
        self._coste_de = coste_de or _coste_en_consumo
        from asistente.plataforma.turnos.aviso import avisar_por_push

        self.avisador: Avisador | None = avisar_por_push

    # --- running ------------------------------------------------------------------------------------------------

    def iniciar(
        self,
        almacen: AlmacenTurnos,
        *,
        propietario: str,
        conversacion_id: str,
        case_id: str | None,
        pregunta: str,
        ejecutar: Callable[[TurnoVivo], None],
        al_terminar: Callable[[], None] | None = None,
    ) -> TurnoVivo:
        """Store a new turn and run ``ejecutar(turno)`` in its own thread. ``ejecutar`` publishes the events and
        must end with a terminal one (``result`` or ``error``) unless it was cancelled; ``al_terminar`` runs last,
        whatever happened (the API frees its slot there)."""
        turno_id = f"tur_{uuid4().hex}"
        almacen.crear_turno(
            turno_id,
            propietario=propietario,
            conversacion_id=conversacion_id,
            case_id=case_id,
            pregunta=pregunta,
            proceso=PROCESO,
        )
        turno = TurnoVivo(
            id=turno_id, propietario=propietario, conversacion_id=conversacion_id, case_id=case_id, almacen=almacen
        )
        turno.publicar("turno", {"turno_id": turno_id, "conversacion_id": conversacion_id})
        with self._lock:
            self._vivos[turno_id] = turno
        self._arrancar_volcador()

        def hilo() -> None:
            try:
                try:
                    ejecutar(turno)
                except BaseException:  # the turn's own handlers already published what the client should read
                    if not turno.cancelacion.is_set():
                        logger.exception("a durable turn ended with an unexpected exception")
                self._cerrar(turno)
            finally:
                if al_terminar is not None:
                    al_terminar()

        threading.Thread(target=hilo, name=f"turno-{turno_id[4:12]}", daemon=True).start()
        return turno

    def _cierre(self, turno: TurnoVivo) -> _Cierre:
        terminal = next((e for e in reversed(turno.eventos) if e.nombre in TERMINALES), None)
        if terminal is not None and terminal.nombre == "result":
            return _Cierre("terminado", resultado=terminal.datos)
        if turno.cancelacion.is_set():
            motivo = turno.motivo_cancelacion or "detenido"
            return _Cierre(
                "cancelado",
                motivo=motivo,
                error={"status": ESTADO_CANCELADO, "detail": DETALLE_CANCELADO.get(motivo, ""), "motivo": motivo},
            )
        if terminal is not None:
            return _Cierre("fallido", error=terminal.datos)
        return _Cierre("fallido", error={"status": 500, "detail": "Error interno."})

    def _cerrar(self, turno: TurnoVivo) -> None:
        cierre = self._cierre(turno)
        if not turno.respondido:  # cancelled, or it ended without saying how: the stream still gets its end
            turno.publicar("error", cierre.error)
        duracion_ms = round((time.monotonic() - turno.inicio) * 1000)
        with turno._lock:
            turno.terminado = True
            turno._parar_temporizador()
            nadie_mira = turno.oyentes == 0
        turno.volcar()  # every event is in the store before the turn reads as closed
        try:
            turno.almacen.terminar_turno(
                turno.id,
                cierre.estado,
                motivo=cierre.motivo,
                resultado=cierre.resultado,
                error=cierre.error,
                duracion_ms=duracion_ms,
                coste_usd=self._coste_de(turno.almacen.db_path, turno.id),
            )
        except Exception:
            logger.exception("could not close a durable turn in the store")
        with self._lock:
            self._vivos.pop(turno.id, None)
        largo = duracion_ms >= settings.TURNO_AVISO_LARGO_SEGUNDOS * 1000
        if nadie_mira and largo and cierre.estado in ("terminado", "fallido") and self.avisador is not None:
            try:
                self.avisador(
                    propietario=turno.propietario,
                    enlace=f"/c/{turno.conversacion_id}",
                    db_path=turno.almacen.db_path,
                )
            except Exception:
                logger.warning("the push notice of a finished turn failed", exc_info=True)

    def vivo(self, turno_id: str) -> TurnoVivo | None:
        with self._lock:
            return self._vivos.get(turno_id)

    def detener(self, almacen: AlmacenTurnos, turno_id: str, motivo: str = "detenido") -> bool:
        """Cancel a running turn: here if it runs in this process, through the store if in another one."""
        turno = self.vivo(turno_id)
        if turno is not None:
            return turno.cancelar(motivo)
        with almacen._transaccion() as conn:
            filas = conn.execute(
                "UPDATE turnos SET motivo = ? WHERE id = ? AND estado = 'en_curso'", (DETENCION_PEDIDA, turno_id)
            ).rowcount
        return filas > 0

    # --- the writer thread --------------------------------------------------------------------------------------

    def _arrancar_volcador(self) -> None:
        with self._lock:
            if self._volcador is not None and self._volcador.is_alive():
                return
            self._volcador = threading.Thread(target=self._volcar_siempre, name="turnos-volcador", daemon=True)
            self._volcador.start()

    def _volcar_siempre(self) -> None:
        while True:
            time.sleep(INTERVALO_VOLCADO_SEGUNDOS)
            with self._lock:
                vivos = list(self._vivos.values())
            for turno in vivos:
                turno.volcar()
            self._detenciones_pedidas(vivos)

    @staticmethod
    def _detenciones_pedidas(vivos: list[TurnoVivo]) -> None:
        por_almacen: dict[int, tuple[AlmacenTurnos, list[TurnoVivo]]] = {}
        for turno in vivos:
            por_almacen.setdefault(id(turno.almacen), (turno.almacen, []))[1].append(turno)
        for almacen, turnos in por_almacen.values():
            marcas = ",".join("?" * len(turnos))
            try:
                filas = almacen._leer(
                    f"SELECT id FROM turnos WHERE motivo = ? AND id IN ({marcas})",
                    [DETENCION_PEDIDA, *(t.id for t in turnos)],
                )
            except Exception:
                logger.warning("could not read the stops asked through other processes", exc_info=True)
                continue
            pedidas = {f["id"] for f in filas}
            for turno in turnos:
                if turno.id in pedidas:
                    turno.cancelar("detenido")

    # --- orphans ------------------------------------------------------------------------------------------------

    def cerrar_huerfanos(self, almacen: AlmacenTurnos) -> int:
        """Close as ``interrumpido`` the running turns whose process stopped beating (a restart, a crash)."""
        limite = ahora() - timedelta(seconds=LATIDO_CADUCADO_SEGUNDOS)
        cerrados = 0
        for turno_id in almacen.huerfanos(proceso=PROCESO, latido_antes_de=limite):
            cerrados += int(_cerrar_interrumpido(almacen, turno_id))
        return cerrados

    # --- following a turn ---------------------------------------------------------------------------------------

    async def flujo(self, request: Any, almacen: AlmacenTurnos, turno_id: str, desde: int) -> AsyncIterator[str]:
        """The SSE frames of a turn after ``desde``: what it already emitted, then live until it ends.

        A turn of this process is followed from memory (and counts this stream as a listener); one of another
        process, from the store; a finished one is replayed and the stream ends."""
        turno = self.vivo(turno_id)
        if turno is not None:
            async for frame in self._flujo_vivo(request, turno, desde):
                yield frame
            return
        async for frame in self._flujo_guardado(request, almacen, turno_id, desde):
            yield frame

    async def _flujo_vivo(self, request: Any, turno: TurnoVivo, desde: int) -> AsyncIterator[str]:
        loop = asyncio.get_running_loop()
        aviso = asyncio.Event()

        def despertar() -> None:
            try:
                loop.call_soon_threadsafe(aviso.set)
            except RuntimeError:  # the loop is gone: this listener will leave on its own
                pass

        turno.entra_oyente(despertar)
        ultimo = desde
        try:
            ultimo_envio = ultima_comprobacion = loop.time()
            while True:
                aviso.clear()
                for evento in turno.desde(ultimo):
                    ultimo = evento.seq
                    ultimo_envio = loop.time()
                    yield sse.evento(evento.nombre, evento.datos, id=str(evento.seq))
                    if evento.nombre in TERMINALES:
                        return
                if turno.terminado and not turno.desde(ultimo):
                    return
                try:
                    await asyncio.wait_for(aviso.wait(), timeout=COMPROBAR_DESCONEXION_SEGUNDOS)
                except TimeoutError:
                    pass
                # On a clock, not only when the turn is quiet: a turn streaming text never goes quiet, and a server on
                # ASGI spec 2.4 does not cancel the response when the client leaves.
                if loop.time() - ultima_comprobacion >= COMPROBAR_DESCONEXION_SEGUNDOS:
                    ultima_comprobacion = loop.time()
                    if await request.is_disconnected():
                        return
                if loop.time() - ultimo_envio >= LATIDO_FLUJO_SEGUNDOS:
                    ultimo_envio = loop.time()
                    yield sse.comentario()
        finally:
            turno.sale_oyente(despertar)

    async def _flujo_guardado(
        self, request: Any, almacen: AlmacenTurnos, turno_id: str, desde: int
    ) -> AsyncIterator[str]:
        from starlette.concurrency import run_in_threadpool

        ultimo = desde
        ultimo_envio = time.monotonic()
        while True:
            eventos = await run_in_threadpool(almacen.eventos, turno_id, desde=ultimo)
            for evento in eventos:
                ultimo = evento.seq
                ultimo_envio = time.monotonic()
                yield sse.evento(evento.nombre, evento.datos, id=str(evento.seq))
                if evento.nombre in TERMINALES:
                    return
            guardado = await run_in_threadpool(almacen.turno, turno_id)
            if guardado is None:
                return
            if guardado.estado != "en_curso":
                # Closed with no terminal event in the store (an old row, a crash between writes): say how it ended.
                if not eventos:
                    yield sse.evento("error", guardado.error or {"status": 500, "detail": "Error interno."})
                    return
                continue
            caducado = (ahora() - guardado.actualizado).total_seconds() >= LATIDO_CADUCADO_SEGUNDOS
            if caducado and self.vivo(turno_id) is None:
                await run_in_threadpool(_cerrar_interrumpido, almacen, turno_id)
                continue
            if await request.is_disconnected():
                return
            if time.monotonic() - ultimo_envio >= LATIDO_FLUJO_SEGUNDOS:
                ultimo_envio = time.monotonic()
                yield sse.comentario()
            await asyncio.sleep(INTERVALO_SONDEO_SEGUNDOS)


def _cerrar_interrumpido(almacen: AlmacenTurnos, turno_id: str) -> bool:
    error = {"status": 503, "detail": DETALLE_INTERRUMPIDO, "motivo": "interrumpido"}
    guardado = almacen.turno(turno_id)
    if guardado is None or guardado.estado != "en_curso":
        return False
    almacen.anadir_eventos(turno_id, [EventoTurno(seq=guardado.eventos + 1, nombre="error", datos=error)])
    return almacen.terminar_turno(turno_id, "interrumpido", motivo="interrumpido", error=error)


def _coste_en_consumo(db_path: str, turno_id: str) -> Decimal | None:
    try:
        from asistente.plataforma.ops.consumo import ConsumoStore

        store = ConsumoStore(db_path)
        try:
            return store.coste_de_turno(turno_id)
        finally:
            store.close()
    except Exception:
        logger.warning("could not read the cost of a turn", exc_info=True)
        return None


_gestor = GestorTurnos()


def gestor() -> GestorTurnos:
    return _gestor


__all__ = [
    "DETALLE_CANCELADO",
    "ESTADO_CANCELADO",
    "PROCESO",
    "GestorTurnos",
    "TurnoVivo",
    "gestor",
]
