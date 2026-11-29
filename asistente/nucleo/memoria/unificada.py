"""Unified 3-Origin Epistemic + Bitemporal Memory (`nucleo.memoria.unificada`).

Unifies personal facts, document extractions, and agent conclusions into a single
queryable store backed by :class:`~asistente.nucleo.memoria.grafo_bitemporal.GrafoMemoriaBitemporal`
while enforcing strict epistemic precedence (`OrigenEpistemico`):
1. `hecho_documento` — verified facts extracted from an uploaded official document/bill;
2. `dicho_por_usuario` — explicit statements or corrections told by the user;
3. `conclusion_agente` — derived recommendations produced by a specialist.

Invariants:
- An agent conclusion (`conclusion_agente`) NEVER overwrites a verified document fact
  (`hecho_documento`) or a direct user statement (`dicho_por_usuario`).
- Every superseded entry records bitemporal `valid_from`, `valid_to`, and `superseded_at`
  timestamps in SQLite WAL + `GrafoMemoriaBitemporal` so historical point-in-time queries work.
- Clinical data (`ambito == "salud"`) is strictly rejected and confined to `BovedaSalud`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
import sqlite3
import threading
from typing import Any, Literal
from uuid import uuid4

from asistente.nucleo.memoria.grafo_bitemporal import GrafoMemoriaBitemporal

OrigenEpistemico = Literal["dicho_por_usuario", "hecho_documento", "conclusion_agente"]

PESO_AUTORIDAD: dict[OrigenEpistemico, int] = {
    "hecho_documento": 30,
    "dicho_por_usuario": 25,
    "conclusion_agente": 10,
}


@dataclass(frozen=True)
class EntradaMemoriaUnificada:
    id: str
    case_id: str
    ambito: str
    clave: str
    valor: str
    origen: OrigenEpistemico
    fuente_ref: str
    vigente: bool
    creado_en: datetime
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    superseded_at: datetime | None = None


class MemoriaUnificada:
    """Thread-safe 3-origin epistemic + bitemporal memory store."""

    def __init__(self, db_path: str | Path, *, grafo: GrafoMemoriaBitemporal | None = None) -> None:
        self.db_path = Path(db_path)
        self.grafo = grafo or GrafoMemoriaBitemporal(self.db_path)
        self._lock = threading.Lock()
        self._inicializar()

    def _conectar(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _inicializar(self) -> None:
        with self._lock, self._conectar() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memoria_unificada (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    ambito TEXT NOT NULL,
                    clave TEXT NOT NULL,
                    valor TEXT NOT NULL,
                    origen TEXT NOT NULL,
                    fuente_ref TEXT NOT NULL,
                    vigente INTEGER NOT NULL DEFAULT 1,
                    creado_en TEXT NOT NULL,
                    valid_from TEXT,
                    valid_to TEXT,
                    superseded_at TEXT
                )
                """
            )
            columnas = {r[1] for r in conn.execute("PRAGMA table_info(memoria_unificada)")}
            for col in ("valid_from", "valid_to", "superseded_at"):
                if col not in columnas:
                    conn.execute(f"ALTER TABLE memoria_unificada ADD COLUMN {col} TEXT")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_mem_unif_case_clave ON memoria_unificada (case_id, ambito, clave, vigente)"
            )
            conn.commit()

    def registrar(
        self,
        case_id: str,
        *,
        ambito: str,
        clave: str,
        valor: str,
        origen: OrigenEpistemico,
        fuente_ref: str = "",
        forzar_correccion_usuario: bool = False,
        valid_from: datetime | None = None,
    ) -> EntradaMemoriaUnificada:
        """Record an entry enforcing epistemic precedence and bitemporal superseding."""
        if origen not in PESO_AUTORIDAD:
            raise ValueError(f"Origen epistémico no válido: {origen!r}")
        if ambito == "salud":
            raise PermissionError(
                "Los datos clínicos pertenecen exclusivamente a BovedaSalud, no a MemoriaUnificada general."
            )

        ahora = datetime.now(UTC)
        inicio_validez = valid_from or ahora
        if inicio_validez.tzinfo is None:
            inicio_validez = inicio_validez.replace(tzinfo=UTC)

        nueva_id = f"mu_{uuid4().hex[:16]}"
        peso_nuevo = 40 if (origen == "dicho_por_usuario" and forzar_correccion_usuario) else PESO_AUTORIDAD[origen]

        with self._lock, self._conectar() as conn:
            actuales = conn.execute(
                """
                SELECT id, origen FROM memoria_unificada
                WHERE case_id = ? AND ambito = ? AND clave = ? AND vigente = 1
                """,
                (case_id, ambito, clave),
            ).fetchall()

            if actual_max := max((PESO_AUTORIDAD.get(str(r["origen"]), 0) for r in actuales), default=0):
                if origen == "conclusion_agente" and actual_max > peso_nuevo:
                    vigente_nueva = 0
                else:
                    vigente_nueva = 1
                    if peso_nuevo >= actual_max:
                        conn.execute(
                            """
                            UPDATE memoria_unificada
                            SET vigente = 0, valid_to = ?, superseded_at = ?
                            WHERE case_id = ? AND ambito = ? AND clave = ? AND vigente = 1
                            """,
                            (inicio_validez.isoformat(), ahora.isoformat(), case_id, ambito, clave),
                        )
            else:
                vigente_nueva = 1

            conn.execute(
                """
                INSERT INTO memoria_unificada (
                    id, case_id, ambito, clave, valor, origen, fuente_ref,
                    vigente, creado_en, valid_from, valid_to, superseded_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    nueva_id,
                    case_id,
                    ambito,
                    clave,
                    str(valor),
                    origen,
                    fuente_ref,
                    vigente_nueva,
                    ahora.isoformat(),
                    inicio_validez.isoformat(),
                    None if vigente_nueva else ahora.isoformat(),
                    None if vigente_nueva else ahora.isoformat(),
                ),
            )
            conn.commit()

        if vigente_nueva:
            self.grafo.retener_episodio(
                f"unificada-{case_id}",
                documento_id=nueva_id,
                contenido=f"{clave}: {valor}",
                fecha_evento=inicio_validez,
                metadatos={"origen": origen, "fuente_ref": fuente_ref},
                hechos_explicitos=[("hecho", "hogar", f"{ambito}.{clave}", str(valor), ambito)],
            )

        return EntradaMemoriaUnificada(
            id=nueva_id,
            case_id=case_id,
            ambito=ambito,
            clave=clave,
            valor=str(valor),
            origen=origen,
            fuente_ref=fuente_ref,
            vigente=bool(vigente_nueva),
            creado_en=ahora,
            valid_from=inicio_validez,
            valid_to=None if vigente_nueva else ahora,
            superseded_at=None if vigente_nueva else ahora,
        )

    def consultar_vigentes(
        self,
        case_id: str,
        *,
        ambito: str | None = None,
    ) -> list[EntradaMemoriaUnificada]:
        sql = "SELECT * FROM memoria_unificada WHERE case_id = ? AND vigente = 1"
        params: list[Any] = [case_id]
        if ambito is not None:
            sql += " AND ambito = ?"
            params.append(ambito)
        sql += " ORDER BY creado_en DESC"
        with self._lock, self._conectar() as conn:
            filas = conn.execute(sql, params).fetchall()
        return [self._fila_a_entrada(f) for f in filas]

    def consultar_historial_bitemporal(
        self,
        case_id: str,
        *,
        clave: str | None = None,
    ) -> list[EntradaMemoriaUnificada]:
        sql = "SELECT * FROM memoria_unificada WHERE case_id = ?"
        params: list[Any] = [case_id]
        if clave is not None:
            sql += " AND clave = ?"
            params.append(clave)
        sql += " ORDER BY creado_en ASC"
        with self._lock, self._conectar() as conn:
            filas = conn.execute(sql, params).fetchall()
        return [self._fila_a_entrada(f) for f in filas]

    def olvidar(self, case_id: str, entrada_id: str) -> bool:
        self.grafo.borrar_documento(f"unificada-{case_id}", entrada_id)
        with self._lock, self._conectar() as conn:
            cur = conn.execute(
                "DELETE FROM memoria_unificada WHERE case_id = ? AND id = ?",
                (case_id, entrada_id),
            )
            conn.commit()
            return bool(cur.rowcount)

    @staticmethod
    def _fila_a_entrada(f: sqlite3.Row) -> EntradaMemoriaUnificada:
        vf = datetime.fromisoformat(str(f["valid_from"])) if f["valid_from"] else None
        vt = datetime.fromisoformat(str(f["valid_to"])) if f["valid_to"] else None
        sa = datetime.fromisoformat(str(f["superseded_at"])) if f["superseded_at"] else None
        return EntradaMemoriaUnificada(
            id=str(f["id"]),
            case_id=str(f["case_id"]),
            ambito=str(f["ambito"]),
            clave=str(f["clave"]),
            valor=str(f["valor"]),
            origen=f["origen"],
            fuente_ref=str(f["fuente_ref"]),
            vigente=bool(f["vigente"]),
            creado_en=datetime.fromisoformat(str(f["creado_en"])),
            valid_from=vf,
            valid_to=vt,
            superseded_at=sa,
        )


__all__ = [
    "EntradaMemoriaUnificada",
    "MemoriaUnificada",
    "OrigenEpistemico",
    "PESO_AUTORIDAD",
]
