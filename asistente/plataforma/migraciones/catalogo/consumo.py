"""``asistente.plataforma.ops.consumo`` (``ConsumoStore``): the log of LLM calls (tokens, estimated cost).

Baseline copied byte for byte from ``ops/consumo.py``, including its «ALTER if missing» of the four columns
added after the first release, in the same order (SQLite appends each to the stored ``CREATE`` text).

Version 2 adds what a slow or expensive turn needs to be explained: the requested effort and the duration of each
call, and the turn it belongs to (``turn_id``, indexed). Also «ALTER if missing», so a database whose store added
them with the migrations off is adopted as it is.
"""

from __future__ import annotations

import sqlite3

from asistente.plataforma.migraciones.motor import Migracion, Propietario

LLM_USAGE = """
                CREATE TABLE IF NOT EXISTS llm_usage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    user_id TEXT,
                    case_id TEXT,
                    purpose TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    input_tokens INTEGER,
                    output_tokens INTEGER,
                    cache_read_tokens INTEGER,
                    cache_write_tokens INTEGER,
                    cost_usd REAL
                )
                """
COLUMNAS_NUEVAS: tuple[tuple[str, str], ...] = (
    ("cache_write_1h_tokens", "INTEGER"),
    ("tier", "TEXT"),
    ("escalated", "INTEGER NOT NULL DEFAULT 0"),
    ("batch", "INTEGER NOT NULL DEFAULT 0"),
)


COLUMNAS_DEL_TURNO: tuple[tuple[str, str], ...] = (
    ("effort", "TEXT"),
    ("duration_s", "REAL"),
    ("turn_id", "TEXT"),
)
INDICE_TURNO = "CREATE INDEX IF NOT EXISTS idx_llm_usage_turn ON llm_usage(turn_id)"


def _anadir_si_faltan(conn: sqlite3.Connection, columnas: tuple[tuple[str, str], ...]) -> None:
    existentes = {fila[1] for fila in conn.execute("PRAGMA table_info(llm_usage)")}
    for columna, tipo in columnas:
        if columna not in existentes:
            conn.execute(f"ALTER TABLE llm_usage ADD COLUMN {columna} {tipo}")


def _columnas_si_faltan(conn: sqlite3.Connection) -> None:
    _anadir_si_faltan(conn, COLUMNAS_NUEVAS)


def _columnas_del_turno_si_faltan(conn: sqlite3.Connection) -> None:
    _anadir_si_faltan(conn, COLUMNAS_DEL_TURNO)
    conn.execute(INDICE_TURNO)


PROPIETARIO = Propietario(
    nombre="consumo",
    paquete="asistente.plataforma.ops",
    descripcion="Registro de llamadas al LLM: tokens y coste estimado (anonimizado al borrar la cuenta).",
    tablas=("llm_usage",),
    otros_objetos=("idx_llm_usage_ts", "idx_llm_usage_turn"),
    migraciones=(
        Migracion(
            1,
            "esquema_inicial",
            (LLM_USAGE, "CREATE INDEX IF NOT EXISTS idx_llm_usage_ts ON llm_usage(ts)"),
            funcion=_columnas_si_faltan,
        ),
        Migracion(2, "duracion_esfuerzo_y_turno", funcion=_columnas_del_turno_si_faltan),
    ),
)
