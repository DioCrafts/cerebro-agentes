"""Autonomous Proactive Watches (`Vigias`) & Dynamic Task Replanning (`nucleo.tareas.vigias`).

Extends the long-running task engine (`Tarea`) with:
1. **Standing Autonomous Watches (`Vigia`, `AlmacenVigias`, `evaluar_vigias`)**: Persistent
   monitors for conditions across domains («avísame si sale un ático en Chamberí < 1.800 EUR/mes»,
   «vigila si una tarifa PVPC/fija baja de 0,11 EUR/kWh», «vigila si el BOE publica ayudas de
   rehabilitación energética»), with anti-spam cooldown (`enfriamiento_horas`) and structured
   alert generation.
2. **Dynamic Pending-DAG Replanning (`replanificar_pasos_pendientes`)**: Allows a running
   `Tarea` to replace or expand its *pending* steps when an external condition changes (e.g.,
   a candidate flat is rented out or an extra document is requested) while keeping completed
   (`hecho` / `omitido`) steps immutable and validating the resulting DAG via `problemas_del_grafo`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Literal
from uuid import uuid4

from asistente.nucleo.tareas.modelo import PASO_CERRADO, Paso, PasoSpec, Tarea, problemas_del_grafo

OperadorUmbral = Literal["menor_que", "menor_o_igual", "mayor_que", "mayor_o_igual", "igual", "contiene"]


@dataclass(frozen=True)
class Vigia:
    id: str
    case_id: str
    ambito: str
    titulo: str
    metrica: str
    operador: OperadorUmbral
    objetivo: str
    enfriamiento_horas: int = 24
    activa: bool = True
    ultimo_disparo: datetime | None = None


@dataclass(frozen=True)
class DisparoVigia:
    vigia_id: str
    case_id: str
    ambito: str
    titulo: str
    valor_observado: str
    momento: datetime


def cumple_condicion_vigia(operador: OperadorUmbral, valor_actual: Any, objetivo: str) -> bool:
    """Deterministic threshold/predicate evaluation for a `Vigia`."""
    if valor_actual is None:
        return False
    if operador == "contiene":
        return objetivo.strip().lower() in str(valor_actual).lower()
    if operador == "igual":
        return str(valor_actual).strip().lower() == objetivo.strip().lower()
    try:
        actual_dec = Decimal(str(valor_actual))
        obj_dec = Decimal(str(objetivo))
    except Exception:
        return False
    if operador == "menor_que":
        return actual_dec < obj_dec
    if operador == "menor_o_igual":
        return actual_dec <= obj_dec
    if operador == "mayor_que":
        return actual_dec > obj_dec
    if operador == "mayor_o_igual":
        return actual_dec >= obj_dec
    return False


class AlmacenVigias:
    """Persistent SQLite registry of standing watches (`Vigias`) with anti-spam cooldowns."""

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
                CREATE TABLE IF NOT EXISTS tareas_vigias (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    ambito TEXT NOT NULL,
                    titulo TEXT NOT NULL,
                    metrica TEXT NOT NULL,
                    operador TEXT NOT NULL,
                    objetivo TEXT NOT NULL,
                    enfriamiento_horas INTEGER NOT NULL,
                    activa INTEGER NOT NULL DEFAULT 1,
                    ultimo_disparo_iso TEXT
                )
                """
            )
            conn.commit()

    def crear(
        self,
        case_id: str,
        *,
        ambito: str,
        titulo: str,
        metrica: str,
        operador: OperadorUmbral,
        objetivo: str | float | int | Decimal,
        enfriamiento_horas: int = 24,
    ) -> Vigia:
        vigia = Vigia(
            id=f"vig_{uuid4().hex[:16]}",
            case_id=case_id,
            ambito=ambito,
            titulo=" ".join(titulo.split())[:140],
            metrica=metrica.strip(),
            operador=operador,
            objetivo=str(objetivo),
            enfriamiento_horas=max(1, int(enfriamiento_horas)),
        )
        with self._lock, self._conectar() as conn:
            conn.execute(
                """
                INSERT INTO tareas_vigias
                (id, case_id, ambito, titulo, metrica, operador, objetivo, enfriamiento_horas, activa, ultimo_disparo_iso)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, NULL)
                """,
                (
                    vigia.id,
                    vigia.case_id,
                    vigia.ambito,
                    vigia.titulo,
                    vigia.metrica,
                    vigia.operador,
                    vigia.objetivo,
                    vigia.enfriamiento_horas,
                ),
            )
            conn.commit()
        return vigia

    def activas(self, case_id: str | None = None) -> list[Vigia]:
        sql = "SELECT * FROM tareas_vigias WHERE activa = 1"
        params: list[Any] = []
        if case_id is not None:
            sql += " AND case_id = ?"
            params.append(case_id)
        with self._lock, self._conectar() as conn:
            filas = conn.execute(sql, params).fetchall()
        return [
            Vigia(
                id=str(f["id"]),
                case_id=str(f["case_id"]),
                ambito=str(f["ambito"]),
                titulo=str(f["titulo"]),
                metrica=str(f["metrica"]),
                operador=f["operador"],
                objetivo=str(f["objetivo"]),
                enfriamiento_horas=int(f["enfriamiento_horas"]),
                activa=bool(f["activa"]),
                ultimo_disparo=datetime.fromisoformat(str(f["ultimo_disparo_iso"]))
                if f["ultimo_disparo_iso"]
                else None,
            )
            for f in filas
        ]

    def evaluar(
        self,
        observaciones: Mapping[str, Any] | Callable[[Vigia], Any],
        *,
        case_id: str | None = None,
        ahora_dt: datetime | None = None,
    ) -> list[DisparoVigia]:
        """Evaluate active watches against latest domain metrics while respecting cooldown windows."""
        momento = ahora_dt or datetime.now(UTC)
        disparos: list[DisparoVigia] = []
        for v in self.activas(case_id=case_id):
            if v.ultimo_disparo is not None:
                if momento - v.ultimo_disparo < timedelta(hours=v.enfriamiento_horas):
                    continue
            valor = observaciones(v) if callable(observaciones) else observaciones.get(v.metrica)
            if not cumple_condicion_vigia(v.operador, valor, v.objetivo):
                continue
            with self._lock, self._conectar() as conn:
                conn.execute(
                    "UPDATE tareas_vigias SET ultimo_disparo_iso = ? WHERE id = ?",
                    (momento.isoformat(), v.id),
                )
                conn.commit()
            disparos.append(
                DisparoVigia(
                    vigia_id=v.id,
                    case_id=v.case_id,
                    ambito=v.ambito,
                    titulo=v.titulo,
                    valor_observado=json.dumps(valor, ensure_ascii=False, default=str)
                    if isinstance(valor, Mapping)
                    else str(valor),
                    momento=momento,
                )
            )
        return disparos


def replanificar_pasos_pendientes(
    tarea: Tarea,
    nuevos_pendientes: Sequence[PasoSpec],
    *,
    ahora_dt: datetime | None = None,
) -> Tarea:
    """Replace unfinished steps of `tarea` with `nuevos_pendientes`, preserving closed history."""
    inmutables = [p for p in tarea.pasos if p.estado in PASO_CERRADO]
    ids_inmutables = {p.id for p in inmutables}

    reemplazos: list[Paso] = []
    for spec in nuevos_pendientes:
        if spec.id in ids_inmutables:
            raise ValueError(f"No se puede sobrescribir el paso ya cerrado {spec.id!r} al replanificar.")
        reemplazos.append(Paso(**spec.model_dump()))

    combinados = [*inmutables, *reemplazos]
    if not combinados:
        raise ValueError("La tarea replanificada debe conservar al menos un paso.")
    problemas = problemas_del_grafo(combinados)
    if problemas:
        raise ValueError("Grafo replanificado inválido: " + "; ".join(problemas))

    return tarea.model_copy(
        update={
            "pasos": combinados,
            "actualizada": ahora_dt or datetime.now(UTC),
        }
    )


GestorVigias = AlmacenVigias

__all__ = [
    "AlmacenVigias",
    "DisparoVigia",
    "GestorVigias",
    "OperadorUmbral",
    "Vigia",
    "cumple_condicion_vigia",
    "replanificar_pasos_pendientes",
]
