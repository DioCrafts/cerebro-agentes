"""Unified 3-Origin Memory (`nucleo.memoria.unificada`).

Unifies personal facts, document extractions, and agent decisions/conclusions into a
single queryable timeline and conflict-aware store while preserving strict epistemic
provenance (`OrigenEpistemico`):
1. `dicho_por_usuario` — explicit statements or preferences told by the user;
2. `hecho_documento` — verified facts extracted from an uploaded official document/bill/lab PDF;
3. `conclusion_agente` — derived recommendations or rejected options produced by a specialist.

Invariant: an agent conclusion (`conclusion_agente`) NEVER overwrites a verified document
fact (`hecho_documento`) or a direct user correction (`dicho_por_usuario`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
import sqlite3
import threading
from typing import Any, Literal
from uuid import uuid4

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


class MemoriaUnificada:
    """Thread-safe 3-origin epistemic memory store."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        self._inicializar()

    def _conectar(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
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
                    creado_en TEXT NOT NULL
                )
                """
            )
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
    ) -> EntradaMemoriaUnificada:
        """Record an entry while enforcing epistemic precedence over existing active entries."""
        if origen not in PESO_AUTORIDAD:
            raise ValueError(f"Origen epistémico no válido: {origen!r}")
        if ambito == "salud":
            raise PermissionError(
                "Los datos clínicos pertenecen exclusivamente a BovedaSalud, no a MemoriaUnificada general."
            )

        ahora = datetime.now(UTC)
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

            # An agent conclusion cannot supersede an active user statement or verified document fact
            if actual_max := max((PESO_AUTORIDAD.get(str(r["origen"]), 0) for r in actuales), default=0):
                if origen == "conclusion_agente" and actual_max > peso_nuevo:
                    vigente_nueva = 0
                else:
                    vigente_nueva = 1
                    if peso_nuevo >= actual_max:
                        conn.execute(
                            """
                            UPDATE memoria_unificada SET vigente = 0
                            WHERE case_id = ? AND ambito = ? AND clave = ? AND vigente = 1
                            """,
                            (case_id, ambito, clave),
                        )
            else:
                vigente_nueva = 1

            conn.execute(
                """
                INSERT INTO memoria_unificada (id, case_id, ambito, clave, valor, origen, fuente_ref, vigente, creado_en)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                ),
            )
            conn.commit()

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
        return [
            EntradaMemoriaUnificada(
                id=str(f["id"]),
                case_id=str(f["case_id"]),
                ambito=str(f["ambito"]),
                clave=str(f["clave"]),
                valor=str(f["valor"]),
                origen=f["origen"],
                fuente_ref=str(f["fuente_ref"]),
                vigente=bool(f["vigente"]),
                creado_en=datetime.fromisoformat(str(f["creado_en"])),
            )
            for f in filas
        ]

    def olvidar(self, case_id: str, entrada_id: str) -> bool:
        with self._lock, self._conectar() as conn:
            cur = conn.execute(
                "DELETE FROM memoria_unificada WHERE case_id = ? AND id = ?",
                (case_id, entrada_id),
            )
            conn.commit()
            return bool(cur.rowcount)


__all__ = [
    "EntradaMemoriaUnificada",
    "MemoriaUnificada",
    "OrigenEpistemico",
    "PESO_AUTORIDAD",
]
