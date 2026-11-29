"""«No volver a preguntar»: a kind of action the owner allowed to run without their visto bueno each time.

A rule is (module, tool, recipient) on the account's expediente. It is only accepted for a tool declared
``reversible`` (``HerramientaModulo.reversible``): what can be undone may skip the question, what cannot (send, pay,
sign, file) is always asked. The recipient is part of the rule: allowing reminders to the family calendar does not
allow them to anybody else. A rule with no recipient covers only the actions that have none.

When a pending action is stored (``AccionStore.add``, from any source: a specialist, a task, an MCP client…) the hook
installed by :func:`instalar` looks for a matching rule. If there is one, the action is marked with it
(``regla_id``) and run through the same path as a manual confirmation (``routers/modulos.ejecutar_accion``): the
module must still be on and offer the tool, it runs at most once, it is audited (``accion_confirmada_por_regla``)
and the inbox shows it among the news. By default it runs in a background thread, so the conversation that proposed
it is not held up; ``REGLAS_EN_SEGUNDO_PLANO=false`` runs it inline (tests).
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
import logging
import os
import sqlite3
import threading
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from asistente.nucleo.modulos.acciones import AL_ANADIR, AccionPendiente, AccionStore
from asistente.plataforma.cuenta.expediente import CONEXIONES

logger = logging.getLogger(__name__)


class ReglaNoAdmitidaError(ValueError):
    """The rule cannot be created (unknown tool, or one whose effect cannot be undone). Spanish message."""


class ReglaNoPreguntar(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    case_id: str
    modulo: str
    herramienta: str
    # None: the actions of that kind that name nobody.
    destinatario: str | None = None
    creada_el: datetime
    # What the rule covers, for a person («Calendario — Crea un recordatorio»).
    descripcion: str = ""


class NuevaRegla(BaseModel):
    model_config = ConfigDict(extra="forbid")

    modulo: str = Field(min_length=1, max_length=100)
    herramienta: str = Field(min_length=1, max_length=200)
    destinatario: str | None = Field(default=None, max_length=320)


def _descripcion(modulo: str, herramienta: str) -> tuple[str, bool]:
    """(«Module — what the tool does», whether it can be undone); raises when the tool does not exist there."""
    from asistente.nucleo.modulos.registro import registro

    encontrada = registro().herramienta(herramienta)
    if encontrada is None or encontrada[0].clave != modulo:
        raise ReglaNoAdmitidaError("Ese módulo no tiene esa acción.")
    mod, h = encontrada
    if h.efecto not in ("actua", "prepara"):
        raise ReglaNoAdmitidaError("Esa herramienta no es una acción: no pide visto bueno.")
    que = h.spec.description.strip().split(". ")[0].rstrip(".")
    return f"{mod.nombre} — {que}", bool(h.reversible)


def _regla(fila: sqlite3.Row) -> ReglaNoPreguntar:
    modulo, herramienta = fila["modulo"], fila["herramienta"]
    try:
        descripcion, _ = _descripcion(modulo, herramienta)
    except ReglaNoAdmitidaError:
        descripcion = f"{modulo} — {herramienta} (ya no disponible)"
    return ReglaNoPreguntar(
        id=fila["id"],
        case_id=fila["case_id"],
        modulo=modulo,
        herramienta=herramienta,
        destinatario=fila["destinatario"] or None,
        creada_el=datetime.fromisoformat(fila["creada_el"]),
        descripcion=descripcion,
    )


def crear(db_path: str, case_id: str, nueva: NuevaRegla) -> ReglaNoPreguntar:
    """Store a rule (the same one twice is the same rule). Only for actions that can be undone."""
    _, reversible = _descripcion(nueva.modulo, nueva.herramienta)
    if not reversible:
        raise ReglaNoAdmitidaError(
            "Esta acción no se puede deshacer, así que siempre se pedirá tu visto bueno antes de hacerla."
        )
    destinatario = (nueva.destinatario or "").strip()
    with CONEXIONES.lock:
        conn = CONEXIONES.con(db_path)
        with conn:
            conn.execute(
                "INSERT OR IGNORE INTO cuenta_reglas (id, case_id, modulo, herramienta, destinatario, creada_el) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (f"regla_{uuid4().hex}", case_id, nueva.modulo, nueva.herramienta, destinatario, _ahora()),
            )
            fila = conn.execute(
                "SELECT * FROM cuenta_reglas WHERE case_id = ? AND modulo = ? AND herramienta = ? AND destinatario = ?",
                (case_id, nueva.modulo, nueva.herramienta, destinatario),
            ).fetchone()
    return _regla(fila)


def listar(db_path: str, case_id: str) -> list[ReglaNoPreguntar]:
    with CONEXIONES.lock:
        filas = (
            CONEXIONES.con(db_path)
            .execute("SELECT * FROM cuenta_reglas WHERE case_id = ? ORDER BY creada_el", (case_id,))
            .fetchall()
        )
    return [_regla(f) for f in filas]


def borrar(db_path: str, case_id: str, regla_id: str) -> bool:
    with CONEXIONES.lock:
        conn = CONEXIONES.con(db_path)
        with conn:
            return (
                conn.execute("DELETE FROM cuenta_reglas WHERE id = ? AND case_id = ?", (regla_id, case_id)).rowcount > 0
            )


def coincide(db_path: str, accion: AccionPendiente) -> ReglaNoPreguntar | None:
    """The rule that covers ``accion``, if any. Never one for an action that cannot be undone."""
    if not accion.reversible or accion.estado != "pendiente":
        return None
    with CONEXIONES.lock:
        fila = (
            CONEXIONES.con(db_path)
            .execute(
                "SELECT * FROM cuenta_reglas WHERE case_id = ? AND modulo = ? AND herramienta = ? AND destinatario = ?",
                (accion.case_id, accion.modulo, accion.herramienta, (accion.destinatario or "").strip()),
            )
            .fetchone()
        )
    if fila is None:
        return None
    regla = _regla(fila)
    try:  # the tool may have changed since the rule was made: what is no longer reversible is asked again
        _, reversible = _descripcion(regla.modulo, regla.herramienta)
    except ReglaNoAdmitidaError:
        return None
    return regla if reversible else None


def _ahora() -> str:
    return datetime.now(UTC).isoformat()


# --------------------------------------------------------------------------- #
# The hook on new actions
# --------------------------------------------------------------------------- #

# (store, action) -> runs the action as confirmed; installed by the API (routers/modulos.py knows how).
Ejecutor = Callable[[AccionStore, AccionPendiente], None]

_ejecutor: list[Ejecutor] = []
_hilos = ThreadPoolExecutor(max_workers=2, thread_name_prefix="reglas")
_lock = threading.Lock()


def en_segundo_plano() -> bool:
    return os.environ.get("REGLAS_EN_SEGUNDO_PLANO", "true").strip().lower() not in ("0", "false", "no")


def _al_anadir(acciones: AccionStore, accion: AccionPendiente) -> None:
    if not _ejecutor:
        return
    regla = coincide(acciones.db_path, accion)
    if regla is None:
        return
    marcada = acciones.anotar_regla(accion.id, regla.id) or accion
    ejecutor = _ejecutor[0]

    def correr() -> None:
        try:
            ejecutor(acciones, marcada)
        except Exception:
            logger.exception("the rule %s could not run the action %s", regla.id, accion.id)

    if en_segundo_plano():
        _hilos.submit(correr)
    else:
        correr()


def instalar(ejecutor: Ejecutor) -> None:
    """Run the actions a rule covers with ``ejecutor`` (idempotent: the last one installed wins)."""
    with _lock:
        _ejecutor[:] = [ejecutor]
        if _al_anadir not in AL_ANADIR:
            AL_ANADIR.append(_al_anadir)


__all__ = [
    "NuevaRegla",
    "ReglaNoPreguntar",
    "ReglaNoAdmitidaError",
    "borrar",
    "coincide",
    "crear",
    "en_segundo_plano",
    "instalar",
    "listar",
]
