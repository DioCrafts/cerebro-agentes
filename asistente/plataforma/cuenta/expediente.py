"""The account's expediente: ONE ``gemelo_digital`` per person, whatever conversation is open.

Data, notices, pending actions, tasks, decisions and the Gmail connection are keyed by ``case_id`` in every store.
Giving each account a single case (instead of one per conversation) makes all of them the account's at once,
without touching the stores or the turn: «Nueva» opens a new conversation over the same expediente.

* :func:`expediente_de_cuenta` returns that case, creating it the first time (``POST /cases`` calls it, so the
  endpoint is idempotent per owner). Two concurrent first calls race on ``INSERT OR IGNORE`` and agree.
* :func:`resolver` maps a case merged by the migration (``fusion.py``) to its account's id; the API applies it
  to every request (``alias.py``) so old links and old conversations keep working.

The owner is the account's user id with ``AUTH_MODE=required``; without accounts it is the ``user_id`` the client
sends (one per browser today: the single user of a personal deployment).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
import sqlite3
import threading
from typing import Any
from uuid import uuid4

from asistente.nucleo.decision.schemas import Fact, FactValueType
from asistente.nucleo.gemelo.almacen import AL_GUARDAR, AlmacenGemelo
from asistente.nucleo.gemelo.modelo import GemeloDigital
from asistente.plataforma.migraciones import asegurar_esquema
from asistente.plataforma.sqlite import abrir_sqlite


def _ahora() -> str:
    return datetime.now(UTC).isoformat()


class _Conexiones:
    """One connection per database file, shared by the helpers of this package (thread-safe with the lock)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._conns: dict[str, sqlite3.Connection] = {}

    def con(self, db_path: str) -> sqlite3.Connection:
        with self._lock:
            conn = self._conns.get(db_path)
            if conn is None:
                conn = abrir_sqlite(db_path, timeout=30.0, check_same_thread=False, filas=True)
                with conn:
                    asegurar_esquema(conn, "cuenta")
                self._conns[db_path] = conn
            return conn

    @property
    def lock(self) -> threading.RLock:
        return self._lock

    def cerrar(self) -> None:
        with self._lock:
            for conn in self._conns.values():
                conn.close()
            self._conns.clear()

    # The test suite forgets the per-path caches after every test (tests/conftest.py, ``_ALMACENES_POR_RUTA``).
    clear = cerrar


CONEXIONES = _Conexiones()


def caso_de_cuenta(db_path: str, owner_id: str) -> str | None:
    """The id of the owner's expediente, or None when the owner has none yet."""
    with CONEXIONES.lock:
        fila = (
            CONEXIONES.con(db_path)
            .execute("SELECT case_id FROM cuenta_expedientes WHERE owner_id = ?", (owner_id,))
            .fetchone()
        )
    return str(fila["case_id"]) if fila else None


def owner_de_caso(db_path: str, case_id: str) -> str | None:
    """Whose expediente ``case_id`` (or a case merged into one) is; None for a case that is no account's."""
    case_id = resolver(db_path, case_id)
    with CONEXIONES.lock:
        fila = (
            CONEXIONES.con(db_path)
            .execute("SELECT owner_id FROM cuenta_expedientes WHERE case_id = ?", (case_id,))
            .fetchone()
        )
    return str(fila["owner_id"]) if fila else None


def resolver(db_path: str, case_id: str) -> str:
    """The account's id for a merged case; any other id unchanged."""
    with CONEXIONES.lock:
        fila = (
            CONEXIONES.con(db_path)
            .execute("SELECT case_id_cuenta FROM cuenta_alias WHERE case_id = ?", (case_id,))
            .fetchone()
        )
    return str(fila["case_id_cuenta"]) if fila else case_id


def hay_alias(db_path: str) -> bool:
    with CONEXIONES.lock:
        return CONEXIONES.con(db_path).execute("SELECT 1 FROM cuenta_alias LIMIT 1").fetchone() is not None


def olvidar_hecho_del_historial(db_path: str, case_id: str, nombre: str) -> int:
    """Erase the merge history of a fact the user deleted (its old values must not outlive it)."""
    with CONEXIONES.lock:
        conn = CONEXIONES.con(db_path)
        with conn:
            return conn.execute(
                "DELETE FROM cuenta_fusion_historial WHERE case_id_cuenta = ? AND tabla = 'hechos' AND clave = ?",
                (case_id, nombre),
            ).rowcount


def registrar_expediente(conn: sqlite3.Connection, owner_id: str, case_id: str) -> str:
    """Make ``case_id`` the owner's expediente unless it already has one; returns the one that holds."""
    conn.execute(
        "INSERT OR IGNORE INTO cuenta_expedientes (owner_id, case_id, creada_el) VALUES (?, ?, ?)",
        (owner_id, case_id, _ahora()),
    )
    fila = conn.execute("SELECT case_id FROM cuenta_expedientes WHERE owner_id = ?", (owner_id,)).fetchone()
    return str(fila[0])


def expediente_de_cuenta(
    store: AlmacenGemelo,
    owner_id: str,
    *,
    periodo_fiscal: str | None = None,
    al_crear: Callable[[GemeloDigital], None] | None = None,
) -> tuple[GemeloDigital, bool]:
    """The owner's expediente and whether it was created now.

    A case the owner already had from before the accounts (one per conversation) becomes the expediente when
    there is exactly one of them: nothing to merge. With several, the migration merges them (``fusion.py``);
    until it runs, the most recently updated one is used so no data is ever split further.
    ``periodo_fiscal`` is only the provisional year of a NEW expediente: an existing one keeps its own.
    """
    db_path = store.db_path
    existente = caso_de_cuenta(db_path, owner_id)
    if existente is None:
        previos = [c for c in store.listar_por_usuario(owner_id) if resolver(db_path, c.gemelo_id) == c.gemelo_id]
        candidato = previos[0].gemelo_id if previos else f"case_{uuid4().hex}"
        with CONEXIONES.lock:
            conn = CONEXIONES.con(db_path)
            with conn:
                existente = registrar_expediente(conn, owner_id, candidato)
    caso = store.obtener(existente)
    if caso is not None:
        return caso, False
    now = datetime.now(UTC)
    facts: list[Fact] = []
    meta: dict[str, dict[str, Any]] = {}
    if periodo_fiscal:
        facts.append(
            Fact(
                fact_id="fact_periodo_fiscal",
                name="periodo_fiscal",
                value=periodo_fiscal,
                value_type=FactValueType.STRING,
                source="case_created",
                confidence=1.0,
            )
        )
        meta["fiscal"] = {"ejercicio": periodo_fiscal}
    caso = GemeloDigital(
        gemelo_id=existente, user_id=owner_id, facts=facts, metadatos_dominio=meta, creado_el=now, actualizado_el=now
    )
    store.guardar(caso)
    if al_crear is not None:
        al_crear(caso)
    return caso, True


# --------------------------------------------------------------------------- #
# The tax year as an attribute of each fiscal fact
# --------------------------------------------------------------------------- #


def ejercicio_de(gemelo: GemeloDigital) -> str | None:
    """The tax year the expediente is working on now (the ``periodo_fiscal`` fact, else the fiscal metadata)."""
    for fact in gemelo.facts:
        if fact.name == "periodo_fiscal" and isinstance(fact.value, str | int) and str(fact.value).isdigit():
            return str(fact.value)
    valor = gemelo.obtener_metadato_dominio("fiscal", "ejercicio")
    return str(valor) if valor is not None and str(valor).isdigit() else None


def es_hecho_fiscal(nombre: str) -> bool:
    """A fact of the tax vocabulary, whose value depends on the year (not the household's, not a module's)."""
    from asistente.ambitos.fiscal.vocabulario import FISCAL_FACT_TYPES
    from asistente.nucleo.decision.fact_extractor import SHARED_HOUSEHOLD_FACTS

    return nombre != "periodo_fiscal" and nombre in FISCAL_FACT_TYPES and nombre not in SHARED_HOUSEHOLD_FACTS


def sellar_ejercicio(gemelo: GemeloDigital) -> int:
    """Stamp the current year on the fiscal facts that have none yet. Returns how many it stamped."""
    ejercicio = ejercicio_de(gemelo)
    if ejercicio is None or len(ejercicio) != 4:
        return 0
    sellados = 0
    for fact in gemelo.facts:
        if fact.ejercicio is None and es_hecho_fiscal(fact.name):
            fact.ejercicio = ejercicio
            sellados += 1
    return sellados


def _sellar_al_guardar(_conn: sqlite3.Connection, gemelo: GemeloDigital) -> None:
    sellar_ejercicio(gemelo)


def instalar() -> None:
    """Every save stamps the year on new fiscal facts (whatever wrote them: the turn, an edit, a module)."""
    if _sellar_al_guardar not in AL_GUARDAR:
        AL_GUARDAR.insert(0, _sellar_al_guardar)


__all__ = [
    "CONEXIONES",
    "caso_de_cuenta",
    "ejercicio_de",
    "es_hecho_fiscal",
    "expediente_de_cuenta",
    "hay_alias",
    "instalar",
    "olvidar_hecho_del_historial",
    "owner_de_caso",
    "registrar_expediente",
    "resolver",
    "sellar_ejercicio",
]
