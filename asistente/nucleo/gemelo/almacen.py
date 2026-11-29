"""SQLite persistence for ``GemeloDigital`` with optimistic concurrency control."""

from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3
import threading

from asistente.nucleo.gemelo.modelo import GemeloDigital


class ConflictoVersionGemeloError(RuntimeError):
    """Raised when saving a ``GemeloDigital`` over a newer stored version."""


ESQUEMA_SQL = """
CREATE TABLE IF NOT EXISTS gemelo_digital (
    gemelo_id TEXT PRIMARY KEY,
    user_id TEXT,
    version INTEGER NOT NULL DEFAULT 1,
    actualizado_el TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gemelo_user ON gemelo_digital(user_id);
"""


class AlmacenGemelo:
    """Thread-safe SQLite store for Personal Digital Twin instances."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        self._lock = threading.Lock()
        self._inicializar()

    def _conectar(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _inicializar(self) -> None:
        with self._lock, self._conectar() as conn:
            conn.executescript(ESQUEMA_SQL)

    def obtener(self, gemelo_id: str) -> GemeloDigital | None:
        with self._lock, self._conectar() as conn:
            fila = conn.execute(
                "SELECT payload_json, version FROM gemelo_digital WHERE gemelo_id = ?",
                (gemelo_id,),
            ).fetchone()
        if fila is None:
            return None
        datos = json.loads(str(fila["payload_json"]))
        datos["version"] = int(fila["version"])
        return GemeloDigital.desde_dict(datos)

    def guardar(self, gemelo: GemeloDigital) -> GemeloDigital:
        ahora = datetime.now(UTC)
        with self._lock, self._conectar() as conn:
            existente = conn.execute(
                "SELECT version FROM gemelo_digital WHERE gemelo_id = ?",
                (gemelo.gemelo_id,),
            ).fetchone()
            if existente is None:
                nueva_version = 1
                gemelo.version = nueva_version
                gemelo.actualizado_el = ahora
                payload = json.dumps(gemelo.a_dict(), ensure_ascii=False, sort_keys=True)
                conn.execute(
                    "INSERT INTO gemelo_digital (gemelo_id, user_id, version, actualizado_el, payload_json) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (gemelo.gemelo_id, gemelo.user_id, nueva_version, ahora.isoformat(), payload),
                )
            else:
                version_actual = int(existente["version"])
                if gemelo.version != version_actual:
                    raise ConflictoVersionGemeloError(
                        f"Conflicto de versión en gemelo {gemelo.gemelo_id}: esperada {gemelo.version}, "
                        f"actual {version_actual}"
                    )
                nueva_version = version_actual + 1
                gemelo.version = nueva_version
                gemelo.actualizado_el = ahora
                payload = json.dumps(gemelo.a_dict(), ensure_ascii=False, sort_keys=True)
                conn.execute(
                    "UPDATE gemelo_digital SET user_id = ?, version = ?, actualizado_el = ?, payload_json = ? "
                    "WHERE gemelo_id = ? AND version = ?",
                    (gemelo.user_id, nueva_version, ahora.isoformat(), payload, gemelo.gemelo_id, version_actual),
                )
        return gemelo

    def sincronizar(self, gemelo: GemeloDigital) -> GemeloDigital:
        """Upsert ``gemelo`` aligning with current stored version when syncing turn updates."""
        existente = self.obtener(gemelo.gemelo_id)
        if existente is not None:
            gemelo.version = existente.version
        return self.guardar(gemelo)

    def borrar(self, gemelo_id: str) -> bool:
        with self._lock, self._conectar() as conn:
            cur = conn.execute("DELETE FROM gemelo_digital WHERE gemelo_id = ?", (gemelo_id,))
            return cur.rowcount > 0


AlmacenGemeloSQLite = AlmacenGemelo

__all__ = ["AlmacenGemelo", "AlmacenGemeloSQLite", "ConflictoVersionGemeloError"]
