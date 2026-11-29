"""Durable chat turns, server-side conversations and «Encargos» (docs/adr/0010-turnos-duraderos.md).

* :mod:`.almacen` — the SQLite tables (owner ``turnos`` of the migrations catalogue).
* :mod:`.vivos` — the turns running in this process: events, listeners, disconnection margin, «Detener».
* :mod:`.encargos` — the research as a stored job, and one view over every kind of long job.
* :mod:`.modelo` — the shapes, which are also the API's.
"""

from __future__ import annotations

import threading

from asistente.plataforma.push.almacen import OPERADOR
from asistente.plataforma.turnos.almacen import AlmacenTurnos

_almacenes: dict[str, AlmacenTurnos] = {}
_lock = threading.Lock()


def almacen_para(db_path: str) -> AlmacenTurnos:
    """One store per database file for the whole process (the turns' threads outlive the requests)."""
    with _lock:
        almacen = _almacenes.get(str(db_path))
        if almacen is None:
            almacen = _almacenes[str(db_path)] = AlmacenTurnos(str(db_path))
        return almacen


def propietario_de(user_id: str | None) -> str:
    """The owner of conversations, turns and jobs: the account, or ``operador`` without accounts (as push does)."""
    return user_id if user_id is not None else OPERADOR


__all__ = ["OPERADOR", "AlmacenTurnos", "almacen_para", "propietario_de"]
