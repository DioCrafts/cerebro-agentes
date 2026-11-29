"""Calendar & scheduling helper for the communications capability (`correo`).

Supports free-slot computation (`buscar_huecos_agenda`), draft event preparation
(`preparar_evento`), and `Confirmacion`-gated event creation (`confirmar_evento`)
persisted in SQLite per `case_id`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
from typing import Any
from uuid import uuid4


@dataclass(frozen=True)
class EventoAgenda:
    evento_id: str
    case_id: str
    titulo: str
    inicio_iso: str
    fin_iso: str
    participantes: tuple[str, ...] = ()
    ubicacion: str = ""


def _asegurar_tabla(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS agenda_eventos (
            evento_id TEXT PRIMARY KEY,
            case_id TEXT NOT NULL,
            titulo TEXT NOT NULL,
            inicio_iso TEXT NOT NULL,
            fin_iso TEXT NOT NULL,
            participantes_json TEXT NOT NULL,
            ubicacion TEXT NOT NULL
        )
        """
    )


def buscar_huecos_agenda(
    eventos_ocupados: Sequence[tuple[datetime, datetime]],
    *,
    ventana_inicio: datetime,
    ventana_fin: datetime,
    duracion_minutos: int = 30,
) -> list[dict[str, str]]:
    """Compute non-overlapping free intervals of at least `duracion_minutos`."""
    if ventana_fin <= ventana_inicio or duracion_minutos <= 0:
        return []
    duracion = timedelta(minutes=duracion_minutos)
    intervalos = sorted(
        [(max(ini, ventana_inicio), min(fin, ventana_fin)) for ini, fin in eventos_ocupados if fin > ventana_inicio and ini < ventana_fin],
        key=lambda par: par[0],
    )
    fusionados: list[tuple[datetime, datetime]] = []
    for ini, fin in intervalos:
        if not fusionados or ini > fusionados[-1][1]:
            fusionados.append((ini, fin))
        else:
            fusionados[-1] = (fusionados[-1][0], max(fusionados[-1][1], fin))

    huecos: list[dict[str, str]] = []
    cursor = ventana_inicio
    for ini, fin in fusionados:
        if ini - cursor >= duracion:
            huecos.append({"inicio": cursor.isoformat(), "fin": ini.isoformat()})
        cursor = max(cursor, fin)
    if ventana_fin - cursor >= duracion:
        huecos.append({"inicio": cursor.isoformat(), "fin": ventana_fin.isoformat()})
    return huecos


def preparar_evento_agenda(args: Mapping[str, Any]) -> dict[str, Any]:
    """Build a verifiable calendar draft without sending invites."""
    titulo = " ".join(str(args.get("titulo") or "").split())[:160]
    inicio = str(args.get("inicio") or "").strip()
    fin = str(args.get("fin") or "").strip()
    participantes = [str(p).strip() for p in (args.get("participantes") or ()) if str(p).strip()]
    ubicacion = " ".join(str(args.get("ubicacion") or "").split())[:200]
    resumen = (
        f"BORRADOR DE CITA: «{titulo}» ({inicio} → {fin})"
        + (f" con {', '.join(participantes)}" if participantes else "")
        + (f" en {ubicacion}" if ubicacion else "")
    )
    return {
        "titulo": titulo,
        "inicio": inicio,
        "fin": fin,
        "participantes": participantes,
        "ubicacion": ubicacion,
        "resumen": resumen,
    }


def guardar_evento_confirmado(db_path: str | Path, case_id: str, args: Mapping[str, Any]) -> EventoAgenda:
    """Persist a confirmed appointment in the case's agenda store."""
    import json

    borrador = preparar_evento_agenda(args)
    evento = EventoAgenda(
        evento_id=f"evt_{uuid4().hex[:16]}",
        case_id=case_id,
        titulo=borrador["titulo"],
        inicio_iso=borrador["inicio"],
        fin_iso=borrador["fin"],
        participantes=tuple(borrador["participantes"]),
        ubicacion=borrador["ubicacion"],
    )
    ruta = Path(db_path)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(ruta)) as conn:
        _asegurar_tabla(conn)
        conn.execute(
            """
            INSERT INTO agenda_eventos (evento_id, case_id, titulo, inicio_iso, fin_iso, participantes_json, ubicacion)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                evento.evento_id,
                evento.case_id,
                evento.titulo,
                evento.inicio_iso,
                evento.fin_iso,
                json.dumps(list(evento.participantes), ensure_ascii=False),
                evento.ubicacion,
            ),
        )
        conn.commit()
    return evento


__all__ = [
    "EventoAgenda",
    "buscar_huecos_agenda",
    "guardar_evento_confirmado",
    "preparar_evento_agenda",
]
