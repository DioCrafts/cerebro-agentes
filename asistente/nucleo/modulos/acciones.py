"""Actions that reach outside the app wait here for the user's explicit confirmation.

A module tool with ``efecto="actua"`` (send, contract, cancel…) is offered to the model like any other, but
calling it never runs it: the core stores the call as a pending action, tells the model (and the user) that
it is waiting, and runs it only after the owner of the case confirms it (``POST /acciones/{id}/confirmar``).
A rejected or already-decided action can never run. Same SQLite file as the cases, so one backup and one
erasure cover it.
"""

from __future__ import annotations

import builtins
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
import json
import logging
from pathlib import Path
import sqlite3
from threading import RLock
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from asistente.plataforma.migraciones import asegurar_esquema
from asistente.plataforma.sqlite import abrir_sqlite

logger = logging.getLogger(__name__)

EstadoAccion = Literal["pendiente", "ejecutando", "ejecutada", "fallida", "rechazada"]
# Who prepared the action: a specialist during a conversation, a task's step, an outside MCP client, the browser
# agent, something read in the mail, or the user from the UI (a module tool run by hand).
OrigenAccion = Literal["especialista", "tarea", "cliente_mcp", "navegador", "correo", "usuario"]


class DatoQueSale(BaseModel):
    """One piece of data the action would send out, with a label a person reads (never an argument's name)."""

    model_config = ConfigDict(extra="forbid")

    etiqueta: str = Field(min_length=1, max_length=120)
    valor: str = Field(max_length=400)


class AccionPendiente(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: f"acc_{uuid4().hex}")
    case_id: str = Field(min_length=1)
    modulo: str = Field(min_length=1)
    herramienta: str = Field(min_length=1)
    argumentos: dict[str, Any] = Field(default_factory=dict)
    # What will happen if the user confirms, in Spanish, with no argument names (those are in ``datos_que_salen``).
    resumen: str = Field(min_length=1)
    origen: OrigenAccion = "especialista"
    # What leaves the app if it runs, labelled for a person.
    datos_que_salen: list[DatoQueSale] = Field(default_factory=list)
    # The user can undo it afterwards (``HerramientaModulo.reversible``): only these admit «no volver a preguntar».
    reversible: bool = False
    # Who receives it (an address, a counterpart), when the tool names one.
    destinatario: str | None = Field(default=None, max_length=320)
    # The conversation it came from (the chat's id), when it came from one.
    conversacion_id: str | None = Field(default=None, max_length=64)
    # The «no volver a preguntar» rule that ran it without asking (asistente/plataforma/cuenta/reglas.py).
    regla_id: str | None = None
    estado: EstadoAccion = "pendiente"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    decided_at: datetime | None = None
    # When the confirmed action started running (``ejecutando``): an old one is a run that died half-way.
    iniciada_at: datetime | None = None
    # The tool's answer once it ran (or why it failed).
    resultado: str | None = None
    es_error: bool = False


MENSAJE_INTERRUMPIDA = (
    "La ejecución se interrumpió y no se pudo confirmar si terminó. Revisa el resultado antes de repetirla."
)
MENSAJE_ERROR_INTERNO = "La acción falló por un error interno. No se ha cambiado nada; inténtalo más tarde."
MENSAJE_SIN_GUARDAR = "La acción se hizo, pero no se pudo guardar su resultado en el expediente; inténtalo de nuevo."


def completar_accion(
    acciones: AccionStore,
    accion_id: str,
    *,
    ejecutar: Callable[[], tuple[str, bool]],
    guardar: Callable[[], None] | None = None,
    intentos: int = 3,
) -> AccionPendiente:
    """Run an action already moved to ``ejecutando`` and ALWAYS leave it decided (``ejecutada`` or ``fallida``).

    ``ejecutar`` returns ``(texto, es_error)``; an exception becomes a generic failure (its text goes to the log
    only). ``guardar`` writes what the action changed; it is retried on a version conflict (it must re-read the
    case itself), and when it still fails the action ends ``fallida``. Whatever happens, the row never stays in
    ``ejecutando``.
    """
    from asistente.nucleo.gemelo.almacen import ConflictoVersionGemeloError

    texto, es_error = MENSAJE_ERROR_INTERNO, True
    try:
        try:
            texto, es_error = ejecutar()
        except Exception:
            logger.exception("action %s failed", accion_id)
            texto, es_error = MENSAJE_ERROR_INTERNO, True
        if not es_error and guardar is not None:
            for intento in range(max(1, intentos)):
                try:
                    guardar()
                    break
                except ConflictoVersionGemeloError:
                    if intento + 1 >= max(1, intentos):
                        logger.warning("action %s: the gemelo kept changing; result not saved", accion_id)
                        texto, es_error = MENSAJE_SIN_GUARDAR, True
                except Exception:
                    logger.exception("action %s: saving its result failed", accion_id)
                    texto, es_error = MENSAJE_SIN_GUARDAR, True
                    break
    finally:
        final = acciones.transicion(
            accion_id,
            desde="ejecutando",
            hacia="fallida" if es_error else "ejecutada",
            resultado=texto,
            es_error=es_error,
        )
    if final is None:  # someone else decided it meanwhile (the stuck-actions sweep): report what is stored
        actual = acciones.get(accion_id)
        if actual is None:
            raise LookupError(accion_id)
        return actual
    return final


def describir(modulo_nombre: str, descripcion_herramienta: str, argumentos: Mapping[str, Any]) -> str:
    """One readable line: which module and what the tool does. The data travel apart, labelled
    (:func:`datos_que_salen`): an argument's internal name never reaches the user."""
    que = descripcion_herramienta.strip().split(". ")[0].rstrip(".") or "Acción"
    n = sum(1 for v in argumentos.values() if v not in (None, "", [], {}))
    datos = "sin datos adicionales" if n == 0 else ("1 dato" if n == 1 else f"{n} datos")
    return f"{modulo_nombre} — {que} ({datos})."


_DESTINATARIOS = ("destinatario", "destinatarios", "para", "to", "email_destino", "iban_destino", "receptor")
_FICHEROS = ("contenido_base64", "contenido", "fichero", "archivo", "content_base64")


def _etiqueta(clave: str, esquema: Mapping[str, Any]) -> str:
    """The label of an argument: its schema's ``title``, else the first clause of its description, else its name
    written as words (``cuenta_destino`` -> «Cuenta destino»)."""
    propiedad = (esquema.get("properties") or {}).get(clave) or {}
    titulo = str(propiedad.get("title") or "").strip()
    if titulo:
        return titulo[:120]
    descripcion = str(propiedad.get("description") or "").strip()
    if descripcion:
        corta = descripcion.split(". ")[0].split(" (")[0].split(", ")[0].rstrip(".")
        if 0 < len(corta) <= 60:
            return corta[0].upper() + corta[1:]
    palabras = clave.replace("-", "_").split("_")
    texto = " ".join(p for p in palabras if p)
    return (texto[:1].upper() + texto[1:])[:120] or "Dato"


def _valor(valor: Any) -> str:
    if isinstance(valor, bool):
        return "sí" if valor else "no"
    if isinstance(valor, list):
        return ", ".join(_valor(v) for v in valor)[:400]
    if isinstance(valor, dict):
        return "; ".join(f"{k}: {_valor(v)}" for k, v in valor.items())[:400]
    return str(valor)[:400]


def datos_que_salen(argumentos: Mapping[str, Any], esquema: Mapping[str, Any] | None = None) -> list[DatoQueSale]:
    """The arguments as labelled data for a person (a file is shown as «fichero adjunto», never its bytes)."""
    salida = []
    for clave, valor in argumentos.items():
        if valor in (None, "", [], {}):
            continue
        texto = "(fichero adjunto)" if clave in _FICHEROS else _valor(valor)
        salida.append(DatoQueSale(etiqueta=_etiqueta(clave, esquema or {}), valor=texto))
    return salida


def destinatario_de(argumentos: Mapping[str, Any], argumento: str | None = None) -> str | None:
    """Who the action is for: the tool's declared argument, else the first of the usual names that is set."""
    for clave in (argumento,) if argumento else _DESTINATARIOS:
        valor = argumentos.get(clave) if clave else None
        if isinstance(valor, list):
            valor = ", ".join(str(v) for v in valor)
        if valor not in (None, ""):
            return str(valor).strip()[:320]
    return None


def preparar(
    *,
    case_id: str,
    modulo: Any,
    herramienta: Any,
    argumentos: Mapping[str, Any],
    origen: OrigenAccion,
    conversacion_id: str | None = None,
    accion_id: str | None = None,
    resumen: str | None = None,
) -> AccionPendiente:
    """The pending action for a call of ``herramienta`` (a ``HerramientaModulo``) of ``modulo`` (a ``Modulo``): the
    readable summary, the labelled data, whether it can be undone and who receives it."""
    spec = herramienta.spec
    args = dict(argumentos)
    extra: dict[str, Any] = {} if accion_id is None else {"id": accion_id}
    return AccionPendiente(
        case_id=case_id,
        modulo=modulo.clave,
        herramienta=spec.name,
        argumentos=args,
        resumen=resumen or describir(modulo.nombre, spec.description, args),
        origen=origen,
        datos_que_salen=datos_que_salen(args, getattr(spec, "input_schema", None)),
        reversible=bool(getattr(herramienta, "reversible", False)),
        destinatario=destinatario_de(args, getattr(herramienta, "argumento_destinatario", None)),
        conversacion_id=conversacion_id,
        **extra,
    )


# Called after an action is stored (outside the store's lock), with the store and the action. The account's
# «no volver a preguntar» rules hook in here (asistente/plataforma/cuenta/reglas.py); a hook never fails ``add``.
AL_ANADIR: list[Callable[[AccionStore, AccionPendiente], None]] = []


# ``list`` is also a method of the store below, so the builtin needs another name inside the class.
_Filas = list[dict[str, Any]]


class AccionStore:
    """SQLite store of pending actions. The table is created on first use."""

    def __init__(self, db_path: str) -> None:
        self.db_path = str(Path(db_path))
        self._lock = RLock()
        self._conn: sqlite3.Connection | None = None

    def _get(self) -> sqlite3.Connection:
        if self._conn is None:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
            conn = abrir_sqlite(self.db_path, timeout=30.0, check_same_thread=False, filas=True)
            with conn:
                asegurar_esquema(conn, "acciones")  # migrations (asistente/plataforma)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS acciones_pendientes (
                        seq INTEGER PRIMARY KEY AUTOINCREMENT,
                        id TEXT NOT NULL UNIQUE,
                        case_id TEXT NOT NULL,
                        estado TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    )
                    """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_acciones_case ON acciones_pendientes(case_id, seq)")
            self._conn = conn
        return self._conn

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def add(self, accion: AccionPendiente) -> AccionPendiente:
        with self._lock:
            conn = self._get()
            with conn:
                conn.execute(
                    "INSERT INTO acciones_pendientes (id, case_id, estado, payload_json) VALUES (?, ?, ?, ?)",
                    (accion.id, accion.case_id, accion.estado, accion.model_dump_json()),
                )
        for gancho in list(AL_ANADIR):
            try:
                gancho(self, accion)
            except Exception:
                logger.exception("a hook on the new action %s failed", accion.id)
        return accion

    def anotar_regla(self, accion_id: str, regla_id: str) -> AccionPendiente | None:
        """Record which rule ran an action without asking (the action keeps its state)."""
        with self._lock:
            conn = self._get()
            with conn:
                row = conn.execute("SELECT payload_json FROM acciones_pendientes WHERE id = ?", (accion_id,)).fetchone()
                if row is None:
                    return None
                accion = AccionPendiente.model_validate_json(row["payload_json"]).model_copy(
                    update={"regla_id": regla_id}
                )
                conn.execute(
                    "UPDATE acciones_pendientes SET payload_json = ? WHERE id = ?",
                    (accion.model_dump_json(), accion_id),
                )
        return accion

    def get(self, accion_id: str) -> AccionPendiente | None:
        with self._lock:
            row = (
                self._get()
                .execute("SELECT payload_json FROM acciones_pendientes WHERE id = ?", (accion_id,))
                .fetchone()
            )
        return AccionPendiente.model_validate_json(row["payload_json"]) if row else None

    def list(self, case_id: str, *, estado: EstadoAccion | None = None) -> builtins.list[AccionPendiente]:
        """Actions of a case, newest first."""
        query = "SELECT payload_json FROM acciones_pendientes WHERE case_id = ?"
        params: tuple[Any, ...] = (case_id,)
        if estado is not None:
            query += " AND estado = ?"
            params += (estado,)
        with self._lock:
            rows = self._get().execute(query + " ORDER BY seq DESC", params).fetchall()
        return [AccionPendiente.model_validate_json(row["payload_json"]) for row in rows]

    def transicion(
        self,
        accion_id: str,
        *,
        desde: EstadoAccion,
        hacia: EstadoAccion,
        resultado: str | None = None,
        es_error: bool = False,
    ) -> AccionPendiente | None:
        """Move an action from ``desde`` to ``hacia`` atomically; None when it was not in ``desde``.

        This is what makes a confirmation run at most once: two concurrent confirmations race on the same
        UPDATE and only one of them sees the action still ``pendiente``.
        """
        with self._lock:
            conn = self._get()
            with conn:
                row = conn.execute(
                    "SELECT payload_json FROM acciones_pendientes WHERE id = ? AND estado = ?", (accion_id, desde)
                ).fetchone()
                if row is None:
                    return None
                accion = AccionPendiente.model_validate_json(row["payload_json"])
                cambios: dict[str, Any] = {"estado": hacia}
                if hacia != "ejecutando":
                    cambios["decided_at"] = accion.decided_at or datetime.now(UTC)
                else:
                    cambios["iniciada_at"] = datetime.now(UTC)
                if resultado is not None:
                    cambios.update(resultado=resultado, es_error=es_error)
                actualizada = accion.model_copy(update=cambios)
                cursor = conn.execute(
                    "UPDATE acciones_pendientes SET estado = ?, payload_json = ? WHERE id = ? AND estado = ?",
                    (hacia, actualizada.model_dump_json(), accion_id, desde),
                )
                return actualizada if cursor.rowcount == 1 else None

    def recuperar_atascadas(self, *, mas_de: timedelta = timedelta(minutes=15)) -> int:
        """Actions left in ``ejecutando`` longer than ``mas_de`` (the process died mid-run) end ``fallida``, with a
        message for the user: never stuck forever, never silently re-run (the tool may have half-acted)."""
        limite = datetime.now(UTC) - mas_de
        with self._lock:
            filas = (
                self._get()
                .execute("SELECT id, payload_json FROM acciones_pendientes WHERE estado = 'ejecutando'")
                .fetchall()
            )
        recuperadas = 0
        for fila in filas:
            accion = AccionPendiente.model_validate_json(fila["payload_json"])
            inicio = accion.iniciada_at or accion.created_at
            if inicio > limite:
                continue
            if self.transicion(
                accion.id, desde="ejecutando", hacia="fallida", resultado=MENSAJE_INTERRUMPIDA, es_error=True
            ):
                recuperadas += 1
        return recuperadas

    def delete_for_case(self, case_id: str) -> int:
        with self._lock:
            conn = self._get()
            with conn:
                return conn.execute("DELETE FROM acciones_pendientes WHERE case_id = ?", (case_id,)).rowcount

    def rechazar_pendientes_de(self, case_id: str, modulo: str) -> int:
        """Reject a module's pending actions of a case (the user switched the module off): they can never run."""
        borradas = 0
        for accion in self.list(case_id, estado="pendiente"):
            if accion.modulo == modulo and self.transicion(accion.id, desde="pendiente", hacia="rechazada"):
                borradas += 1
        return borradas

    def exportar(self, case_id: str) -> _Filas:
        return [json.loads(a.model_dump_json()) for a in self.list(case_id)]


__all__ = [
    "AL_ANADIR",
    "AccionPendiente",
    "AccionStore",
    "DatoQueSale",
    "EstadoAccion",
    "OrigenAccion",
    "datos_que_salen",
    "describir",
    "destinatario_de",
    "preparar",
]
