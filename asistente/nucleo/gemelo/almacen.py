"""SQLite persistence & audit trail for ``GemeloDigital`` with optimistic concurrency and outbox hooks."""

from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import contextmanager
from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3
from threading import RLock
from typing import Any

from asistente.nucleo.gemelo.modelo import GemeloDigital
from asistente.plataforma.migraciones import asegurar_esquema
from asistente.plataforma.sqlite import abrir_sqlite

# Transactional hooks run inside the same SQLite save / delete transaction (used by nucleo.eventos outbox).
AL_GUARDAR: list[Callable[[sqlite3.Connection, GemeloDigital], None]] = []
AL_BORRAR: list[Callable[[sqlite3.Connection, str], None]] = []


class ConflictoVersionGemeloError(RuntimeError):
    """Raised when saving a ``GemeloDigital`` over a newer stored version."""

    def __init__(self, gemelo_id: str, *, expected: int, found: int) -> None:
        self.gemelo_id = gemelo_id
        self.expected = expected
        self.found = found
        super().__init__(
            f"Conflicto de versión en gemelo {gemelo_id}: esperada {expected}, actual {found}"
        )


ESQUEMA_SQL = """
CREATE TABLE IF NOT EXISTS gemelo_digital (
    gemelo_id TEXT PRIMARY KEY,
    user_id TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    version INTEGER NOT NULL DEFAULT 0,
    actualizado_el TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gemelo_user ON gemelo_digital(user_id);
CREATE INDEX IF NOT EXISTS idx_gemelo_actualizado ON gemelo_digital(actualizado_el);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gemelo_id TEXT NOT NULL,
    event_time TEXT NOT NULL,
    event_json TEXT NOT NULL,
    FOREIGN KEY (gemelo_id) REFERENCES gemelo_digital(gemelo_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_audit_gemelo_time ON audit_events(gemelo_id, event_time);
"""


class AlmacenGemelo:
    """Thread-safe SQLite store for Personal Digital Twin instances and their audit trails."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        self._lock = RLock()
        self._conn: sqlite3.Connection | None = None
        self._inicializar()

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            if self.db_path != ":memory:":
                Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
            conn = abrir_sqlite(self.db_path, timeout=30.0, check_same_thread=False, filas=True)
            conn.execute("PRAGMA foreign_keys=ON;")
            conn.execute("PRAGMA secure_delete=ON;")
            self._conn = conn
        return self._conn

    @contextmanager
    def _conectar(self) -> Generator[sqlite3.Connection, None, None]:
        conn = self._get_conn()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    cerrar = close

    def _inicializar(self) -> None:
        with self._lock, self._conectar() as conn:
            asegurar_esquema(conn, "decision")
            conn.executescript(ESQUEMA_SQL)
            cols = {fila["name"] for fila in conn.execute("PRAGMA table_info(gemelo_digital)")}
            if "status" not in cols:
                conn.execute("ALTER TABLE gemelo_digital ADD COLUMN status TEXT NOT NULL DEFAULT 'open'")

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

            estado_str = gemelo.status.value if hasattr(gemelo.status, "value") else str(gemelo.status)

            if existente is None:
                nueva_version = gemelo.version if gemelo.version > 0 else 1
                almacenado = gemelo.model_copy(update={"version": nueva_version, "updated_at": ahora})
                gemelo.version = nueva_version
                gemelo.actualizado_el = ahora
                for hook in AL_GUARDAR:
                    hook(conn, almacenado)
                payload = almacenado.model_dump_json()
                conn.execute(
                    "INSERT INTO gemelo_digital (gemelo_id, user_id, status, version, actualizado_el, payload_json) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (almacenado.gemelo_id, almacenado.user_id or "", estado_str, nueva_version, ahora.isoformat(), payload),
                )
                return almacenado

            version_actual = int(existente["version"])
            if gemelo.version != version_actual:
                raise ConflictoVersionGemeloError(
                    gemelo.gemelo_id,
                    expected=gemelo.version,
                    found=version_actual,
                )

            nueva_version = version_actual + 1
            almacenado = gemelo.model_copy(update={"version": nueva_version, "updated_at": ahora})
            gemelo.version = nueva_version
            gemelo.actualizado_el = ahora
            for hook in AL_GUARDAR:
                hook(conn, almacenado)
            payload = almacenado.model_dump_json()
            cur = conn.execute(
                "UPDATE gemelo_digital SET user_id = ?, status = ?, version = ?, actualizado_el = ?, payload_json = ? "
                "WHERE gemelo_id = ? AND version = ?",
                (
                    almacenado.user_id or "",
                    estado_str,
                    nueva_version,
                    ahora.isoformat(),
                    payload,
                    almacenado.gemelo_id,
                    version_actual,
                ),
            )
            if cur.rowcount == 0:
                raise ConflictoVersionGemeloError(
                    gemelo.gemelo_id,
                    expected=gemelo.version,
                    found=version_actual,
                )
            return almacenado

    def sincronizar(self, gemelo: GemeloDigital) -> GemeloDigital:
        """Upsert ``gemelo`` aligning with current stored version when syncing turn updates."""
        existente = self.obtener(gemelo.gemelo_id)
        if existente is not None:
            gemelo.version = existente.version
        return self.guardar(gemelo)

    def listar_por_usuario(self, user_id: str) -> list[GemeloDigital]:
        with self._lock, self._conectar() as conn:
            filas = conn.execute(
                "SELECT payload_json, version FROM gemelo_digital WHERE user_id = ? ORDER BY actualizado_el DESC",
                (user_id,),
            ).fetchall()
        salida: list[GemeloDigital] = []
        for f in filas:
            datos = json.loads(str(f["payload_json"]))
            datos["version"] = int(f["version"])
            salida.append(GemeloDigital.desde_dict(datos))
        return salida

    def listar_todos(self) -> list[GemeloDigital]:
        with self._lock, self._conectar() as conn:
            filas = conn.execute(
                "SELECT payload_json, version FROM gemelo_digital ORDER BY actualizado_el DESC"
            ).fetchall()
        salida: list[GemeloDigital] = []
        for f in filas:
            datos = json.loads(str(f["payload_json"]))
            datos["version"] = int(f["version"])
            salida.append(GemeloDigital.desde_dict(datos))
        return salida

    def registrar_auditoria(self, gemelo_id: str, event: dict[str, Any]) -> None:
        ahora = datetime.now(UTC).isoformat()
        payload = {"event_time": ahora, **event}
        with self._lock, self._conectar() as conn:
            existe = conn.execute(
                "SELECT 1 FROM gemelo_digital WHERE gemelo_id = ?",
                (gemelo_id,),
            ).fetchone()
            if existe is None:
                raise KeyError(f"Gemelo desconocido: {gemelo_id}")
            conn.execute(
                "INSERT INTO audit_events (gemelo_id, event_time, event_json) VALUES (?, ?, ?)",
                (gemelo_id, ahora, json.dumps(payload, ensure_ascii=False)),
            )

    def listar_auditoria(self, gemelo_id: str) -> list[dict[str, Any]]:
        with self._lock, self._conectar() as conn:
            filas = conn.execute(
                "SELECT event_json FROM audit_events WHERE gemelo_id = ? ORDER BY id ASC",
                (gemelo_id,),
            ).fetchall()
        return [json.loads(str(f["event_json"])) for f in filas]

    def redactar_hecho_auditoria(self, gemelo_id: str, fact_name: str) -> int:
        from asistente.nucleo.decision.audit import redactar_hecho

        cambiados = 0
        with self._lock, self._conectar() as conn:
            filas = conn.execute(
                "SELECT id, event_json FROM audit_events WHERE gemelo_id = ?",
                (gemelo_id,),
            ).fetchall()
            for fila in filas:
                evento, cambiado = redactar_hecho(json.loads(str(fila["event_json"])), fact_name)
                if cambiado:
                    conn.execute(
                        "UPDATE audit_events SET event_json = ? WHERE id = ?",
                        (json.dumps(evento, ensure_ascii=False), fila["id"]),
                    )
                    cambiados += 1
        if cambiados:
            with self._lock:
                self._get_conn().execute("PRAGMA wal_checkpoint(TRUNCATE);")
        return cambiados

    def borrar(self, gemelo_id: str) -> bool:
        with self._lock, self._conectar() as conn:
            conn.execute("DELETE FROM audit_events WHERE gemelo_id = ?", (gemelo_id,))
            for hook in AL_BORRAR:
                hook(conn, gemelo_id)
            cur = conn.execute("DELETE FROM gemelo_digital WHERE gemelo_id = ?", (gemelo_id,))
            return cur.rowcount > 0


AlmacenGemeloSQLite = AlmacenGemelo

__all__ = [
    "AL_BORRAR",
    "AL_GUARDAR",
    "AlmacenGemelo",
    "AlmacenGemeloSQLite",
    "ConflictoVersionGemeloError",
]
