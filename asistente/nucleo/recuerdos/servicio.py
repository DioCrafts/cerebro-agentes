"""Conversational memory service backed by `GrafoMemoriaBitemporal` (zero external daemon).

Provides in-process SQLite WAL bitemporal edges (`valid_from`, `valid_to`, `recorded_at`,
`superseded_at`), automatic contradiction superseding, deterministic privacy gates
(`asistente.nucleo.privacidad`), and strict segregation of clinical biomarkers into `BovedaSalud`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
import hashlib
import logging
from pathlib import Path
import threading
from typing import Any
from uuid import uuid4

from asistente.nucleo import privacidad
from asistente.nucleo.cerebro.contrato import (
    BloqueMemoria,
    MemoriaNula,
    OrigenRecuerdo,
    ProveedorMemoria,
    RecuerdoMemoria,
    TipoRecuerdo,
    TurnoConversacion,
)
from asistente.nucleo.memoria.grafo_bitemporal import AristaBitemporal, GrafoMemoriaBitemporal
from asistente.nucleo.recuerdos.pausa import AlmacenPausa
from asistente.plataforma import settings

logger = logging.getLogger(__name__)

MIN_MENSAJE = 12
MAX_CITA = 400
MAX_TEXTO = 600
ETIQUETA_CONVERSACION = "conversacion:"


class MemoriaNoDisponibleError(RuntimeError):
    """Raised when the bitemporal memory store cannot complete an operation."""


class CorreccionInvalidaError(ValueError):
    """The correction cannot be stored (empty after privacy gates, or trying to edit a derived observation)."""


@dataclass(frozen=True)
class Titular:
    """Whose memory: (gemelo_id/case_id, user_id); ``''`` for an absent part."""

    case_id: str
    user_id: str

    @classmethod
    def de(cls, case_id: str | None, user_id: str | None) -> Titular:
        return cls(case_id or "", user_id or "")

    @property
    def vacio(self) -> bool:
        return not self.case_id and not self.user_id

    @property
    def banco(self) -> str:
        return banco_de(self.case_id, self.user_id)


def banco_de(case_id: str | None, user_id: str | None) -> str:
    """Hashed partition id for an owner so bank identifiers reveal neither gemelo_id nor user_id."""
    huella = hashlib.sha256(f"{case_id or ''}\x1f{user_id or ''}".encode()).hexdigest()[:40]
    return f"cerebro-{huella}"


@dataclass
class Recuerdo:
    id: str
    tipo: TipoRecuerdo
    texto: str
    conversacion_id: str | None
    fecha: datetime | None
    documento_id: str | None
    corregido: bool = False
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    superseded_at: datetime | None = None


@dataclass
class Mensaje:
    documento_id: str
    texto: str
    fecha: datetime | None


@dataclass
class Conversacion:
    id: str
    titulo: str
    creada: datetime | None
    actualizada: datetime | None
    mensajes: list[Mensaje] = field(default_factory=list)


def _recortar(texto: str, maximo: int) -> str:
    texto = " ".join(str(texto).split())
    return texto if len(texto) <= maximo else texto[: maximo - 1].rstrip() + "…"


def preparar(texto: str) -> str | None:
    """Apply deterministic privacy & prompt-injection gates to user text before retention."""
    propias = " ".join(privacidad.quitar_pegado(texto).split())
    if privacidad.tiene_credencial(propias):
        return None
    if privacidad.es_inyeccion(propias):
        propias = privacidad.neutralizar(propias)
    limpio = privacidad.limpiar(propias)
    if len(limpio) < MIN_MENSAJE or not limpio.replace(privacidad.SECRETO, "").strip(" .,;:"):
        return None
    if privacidad.categoria_especial(limpio) is not None and not privacidad.pidio_recordar(limpio, [limpio]):
        return None
    return limpio


def enrutar_recuerdo_salud(
    *,
    case_id: str | None,
    texto: str,
    hoy: date,
    boveda: Any | None = None,
    biomarcador: str | None = None,
    valor: float | str | None = None,
    unidad: str | None = None,
) -> dict[str, Any]:
    """Route consented clinical biomarkers exclusively to segregated `BovedaSalud`."""
    if not case_id:
        return {"guardado_en_boveda": False, "motivo": "sin_expediente"}
    propias = " ".join(privacidad.quitar_pegado(texto).split())
    consintio = privacidad.pidio_recordar(propias, [propias])
    from asistente.ambitos.salud.modulo import boveda_por_defecto

    almacen_salud = boveda or boveda_por_defecto()
    if consintio:
        almacen_salud.fijar_consentimiento(case_id, consentido=True, hoy=hoy)
    if not almacen_salud.tiene_consentimiento(case_id):
        return {"guardado_en_boveda": False, "motivo": "sin_consentimiento_salud"}
    if biomarcador is not None and valor is not None and unidad is not None:
        med = almacen_salud.registrar_medicion(
            case_id,
            biomarcador=biomarcador,
            valor=valor,
            unidad=unidad,
            fecha=hoy,
            notas=propias[:240],
        )
        return {"guardado_en_boveda": True, "medicion_id": med.id, "codigo_loinc": med.codigo_loinc}
    return {"guardado_en_boveda": True, "consentimiento_activo": True}


def _arista_a_recuerdo(a: AristaBitemporal) -> Recuerdo:
    return Recuerdo(
        id=a.id,
        tipo=a.tipo,
        texto=_recortar(a.texto, MAX_TEXTO),
        conversacion_id=a.conversacion_id,
        fecha=a.valid_from,
        documento_id=a.documento_id,
        corregido=a.corregido,
        valid_from=a.valid_from,
        valid_to=a.valid_to,
        superseded_at=a.superseded_at,
    )


class ServicioMemoria:
    """In-process bitemporal conversation memory service implementing `ProveedorMemoria`."""

    def __init__(self, db_path: str, *, grafo: GrafoMemoriaBitemporal | None = None) -> None:
        self.db_path = str(Path(db_path))
        self.pausa = AlmacenPausa(self.db_path)
        ruta_grafo = str(Path(self.db_path).with_suffix(".grafo.sqlite3"))
        self.grafo = grafo or GrafoMemoriaBitemporal(ruta_grafo)

    # -- ProveedorMemoria --------------------------------------------------------------------------------------

    def recuperar(
        self,
        *,
        case_id: str | None,
        user_id: str | None,
        consulta: str,
        conversacion_id: str | None = None,
        limite: int = 8,
    ) -> BloqueMemoria:
        if not settings.MEMORIA_CONVERSACIONES:
            return BloqueMemoria(vacio_por="desactivada")
        titular = Titular.de(case_id, user_id)
        if titular.vacio:
            return BloqueMemoria(vacio_por="sin_cuenta")
        try:
            if self.pausa.pausada(case_id, user_id):
                return BloqueMemoria(vacio_por="desactivada")
            aristas = self.grafo.recordar(
                titular.banco,
                consulta[:4000],
                limite=max(1, min(limite, 30)),
                excluir_conversacion_id=conversacion_id,
            )
        except Exception:
            logger.exception("conversation memory: bitemporal recall failed")
            return BloqueMemoria(vacio_por="no_disponible")

        recuerdos = [
            RecuerdoMemoria(
                id=a.id,
                tipo=a.tipo,
                texto=_recortar(a.texto, MAX_TEXTO),
                origen=OrigenRecuerdo(
                    conversacion_id=a.conversacion_id,
                    fecha=a.valid_from.date() if a.valid_from else None,
                    cita=_recortar(a.cita_fuente, MAX_CITA) if (a.cita_fuente and a.tipo != "observacion") else None,
                ),
                relevancia=max(0.0, min(1.0, a.puntuacion)),
            )
            for a in aristas
        ]
        return BloqueMemoria(recuerdos=recuerdos, vacio_por=None if recuerdos else "sin_resultados")

    def registrar_turno(self, turno: TurnoConversacion) -> None:
        if not settings.MEMORIA_CONVERSACIONES:
            return
        titular = Titular.de(turno.case_id, turno.user_id)
        if titular.vacio:
            return
        try:
            if self.pausa.pausada(turno.case_id, turno.user_id):
                return
            self.sembrar(
                titular,
                texto=turno.pregunta,
                conversacion_id=turno.conversacion_id,
                fecha=turno.fecha,
                documento_id=f"msg-{turno.conversacion_id}-{turno.fecha.strftime('%Y%m%dT%H%M%S%f')}",
            )
        except Exception:
            logger.exception("conversation memory: turn could not be retained")

    def sembrar(
        self,
        titular: Titular,
        *,
        texto: str,
        conversacion_id: str,
        fecha: datetime,
        documento_id: str,
        asincrono: bool = False,
    ) -> bool:
        limpio = preparar(texto)
        if limpio is None:
            return False
        # Clinical biomarkers never enter general conversation memory
        if privacidad.categoria_especial(limpio) == "salud":
            return False
        self.grafo.retener_episodio(
            titular.banco,
            documento_id=documento_id,
            contenido=limpio,
            fecha_evento=fecha,
            conversacion_id=conversacion_id,
            etiquetas=[ETIQUETA_CONVERSACION + conversacion_id],
            metadatos={"conversacion_id": conversacion_id},
        )
        return True

    def olvidar_banco(self, banco: str) -> None:
        self.grafo.borrar_banco(banco)

    # -- User-facing CRUD --------------------------------------------------------------------------------------

    def activa(self, titular: Titular) -> bool:
        return not self.pausa.pausada(titular.case_id, titular.user_id)

    def fijar_activa(self, titular: Titular, activa: bool) -> None:
        self.pausa.fijar(titular.case_id, titular.user_id, pausada=not activa)

    def listar(self, titular: Titular) -> list[Recuerdo]:
        aristas = self.grafo.listar_aristas(titular.banco, tipos=("hecho", "vivencia"), solo_vigentes=True)
        return [_arista_a_recuerdo(a) for a in aristas]

    def corregir(self, titular: Titular, recuerdo_id: str, *, texto: str) -> list[Recuerdo] | None:
        existente = self.grafo.obtener_arista(titular.banco, recuerdo_id)
        if existente is None:
            return None
        if existente.tipo == "observacion":
            raise CorreccionInvalidaError("Eso es una conclusión consolidada: corrige el hecho original.")
        limpio = preparar(texto)
        if limpio is None:
            raise CorreccionInvalidaError("La corrección está vacía o solo contenía datos que no se guardan.")

        self.grafo.invalidar_arista(titular.banco, recuerdo_id, motivo="corregido por la persona usuaria")
        documento = f"corr-{uuid4().hex[:16]}"
        creadas = self.grafo.retener_episodio(
            titular.banco,
            documento_id=documento,
            contenido=limpio,
            fecha_evento=datetime.now(UTC),
            conversacion_id=existente.conversacion_id,
            etiquetas=[ETIQUETA_CONVERSACION + existente.conversacion_id] if existente.conversacion_id else [],
            metadatos={"corrige": recuerdo_id},
            corregido=True,
        )
        return [_arista_a_recuerdo(a) for a in creadas]

    def olvidar(self, titular: Titular, recuerdo_id: str) -> bool:
        existente = self.grafo.obtener_arista(titular.banco, recuerdo_id)
        if existente is None or existente.tipo == "observacion":
            return False
        if existente.documento_id:
            return self.grafo.borrar_documento(titular.banco, existente.documento_id)
        return self.grafo.invalidar_arista(titular.banco, recuerdo_id, motivo="olvidado por la persona usuaria")

    def olvidar_todo(self, titular: Titular) -> dict[str, int]:
        recuerdos = len(self.listar(titular))
        conversaciones = len(self.conversaciones(titular))
        self.grafo.borrar_banco(titular.banco)
        return {"recuerdos": recuerdos, "conversaciones": conversaciones}

    def conversaciones(self, titular: Titular) -> list[Conversacion]:
        por_id: dict[str, Conversacion] = {}
        for ep in self.grafo.listar_episodios(titular.banco):
            if not ep.conversacion_id:
                continue
            conv = por_id.setdefault(
                ep.conversacion_id,
                Conversacion(ep.conversacion_id, "", ep.recorded_at, ep.recorded_at),
            )
            conv.mensajes.append(Mensaje(ep.documento_id, ep.texto_original, ep.recorded_at))
            if conv.creada is None or ep.recorded_at < conv.creada:
                conv.creada = ep.recorded_at
            if conv.actualizada is None or ep.recorded_at > conv.actualizada:
                conv.actualizada = ep.recorded_at
        return sorted(por_id.values(), key=lambda c: c.actualizada or datetime.min.replace(tzinfo=UTC), reverse=True)

    def conversacion(self, titular: Titular, conversacion_id: str) -> tuple[Conversacion, list[Recuerdo]] | None:
        episodios = self.grafo.listar_episodios(titular.banco, conversacion_id=conversacion_id)
        if not episodios:
            return None
        mensajes = [Mensaje(ep.documento_id, ep.texto_original, ep.recorded_at) for ep in episodios]
        recuerdos: list[Recuerdo] = []
        for ep in episodios:
            for arista in self.grafo.listar_aristas(titular.banco, documento_id=ep.documento_id, solo_vigentes=True):
                recuerdos.append(_arista_a_recuerdo(arista))
        primera = next((m.texto for m in mensajes if m.texto), "")
        conv = Conversacion(
            id=conversacion_id,
            titulo=_recortar(primera, 80) or "Conversación",
            creada=mensajes[0].fecha if mensajes else None,
            actualizada=mensajes[-1].fecha if mensajes else None,
            mensajes=mensajes,
        )
        return conv, recuerdos

    def borrar_conversacion(self, titular: Titular, conversacion_id: str) -> bool:
        episodios = self.grafo.listar_episodios(titular.banco, conversacion_id=conversacion_id)
        for ep in episodios:
            self.grafo.borrar_documento(titular.banco, ep.documento_id)
        return bool(episodios)

    def titulos(self, titular: Titular, conversaciones: Sequence[Conversacion]) -> dict[str, str]:
        salida: dict[str, str] = {}
        for c in conversaciones:
            primero = min(c.mensajes, key=lambda m: m.fecha or datetime.min.replace(tzinfo=UTC), default=None)
            texto = primero.texto if primero else ""
            if not texto and primero:
                ep = self.grafo.obtener_episodio(titular.banco, primero.documento_id)
                texto = ep.texto_original if ep else ""
            salida[c.id] = _recortar(texto, 80) or "Conversación"
        return salida


_servicios: dict[str, ServicioMemoria] = {}
_servicios_lock = threading.Lock()


def servicio(db_path: str | None = None) -> ServicioMemoria:
    ruta = str(Path(db_path or getattr(settings, "MEMORIA_GRAFO_DB_PATH", settings.DECISION_STATE_DB_PATH)))
    with _servicios_lock:
        if ruta not in _servicios:
            _servicios[ruta] = ServicioMemoria(ruta)
        return _servicios[ruta]


def servicio_memoria(db_path: str | None = None) -> ProveedorMemoria:
    if not settings.MEMORIA_CONVERSACIONES:
        return MemoriaNula()
    return servicio(db_path)


def calentar_memoria() -> None:
    """No-op warm-up: `GrafoMemoriaBitemporal` is embedded in-process with zero external daemon."""
    return None


def olvidar_servicios() -> None:
    with _servicios_lock:
        _servicios.clear()


def exportar_recuerdos(db_path: str, *, case_id: str | None, user_id: str | None) -> dict[str, Any]:
    titular = Titular.de(case_id, user_id)
    s = servicio(db_path)
    conversaciones = []
    for c in s.conversaciones(titular):
        detalle = s.conversacion(titular, c.id)
        if detalle is not None:
            conv, _ = detalle
            conversaciones.append(
                {
                    "id": conv.id,
                    "mensajes": [
                        {"texto": m.texto, "fecha": m.fecha.isoformat() if m.fecha else None}
                        for m in conv.mensajes
                    ],
                }
            )
    observaciones = [
        _arista_a_recuerdo(a)
        for a in s.grafo.listar_aristas(titular.banco, tipos=("observacion",), solo_vigentes=True)
    ]
    return {
        "motor": "grafo_bitemporal",
        "pausada": not s.activa(titular),
        "recuerdos": [
            {
                "id": r.id,
                "tipo": r.tipo,
                "texto": r.texto,
                "conversacion_id": r.conversacion_id,
                "fecha": r.fecha.isoformat() if r.fecha else None,
                "valid_from": r.valid_from.isoformat() if r.valid_from else None,
                "valid_to": r.valid_to.isoformat() if r.valid_to else None,
            }
            for r in [*s.listar(titular), *observaciones]
        ],
        "conversaciones": conversaciones,
    }


def borrar_de_usuario(db_path: str, *, user_id: str, case_ids: Sequence[str]) -> int:
    s = servicio(db_path)
    bancos = [banco_de(cid, user_id) for cid in [None, *case_ids]]
    for banco in bancos:
        s.olvidar_banco(banco)
    s.pausa.borrar_de_usuario(user_id)
    return len(bancos)


__all__ = [
    "Conversacion",
    "CorreccionInvalidaError",
    "MemoriaNoDisponibleError",
    "Mensaje",
    "Recuerdo",
    "ServicioMemoria",
    "Titular",
    "banco_de",
    "borrar_de_usuario",
    "calentar_memoria",
    "enrutar_recuerdo_salud",
    "exportar_recuerdos",
    "olvidar_servicios",
    "preparar",
    "servicio",
    "servicio_memoria",
]
