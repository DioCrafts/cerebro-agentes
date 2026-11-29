"""What the suite needs to notice a test writing into ``./data``, the directory ``make dev`` works on.

``huella`` photographs a directory (size and modification time of every file) and ``diferencias`` names what
changed between two photographs. ``tests/conftest.py`` compares one photograph per test."""

from __future__ import annotations

import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DATA = RAIZ / "data"

Huella = dict[str, tuple[int, int]]


def huella(directorio: Path) -> Huella:
    """``{relative path: (size, mtime in ns)}`` of every file under ``directorio``; empty when it does not exist."""
    salida: Huella = {}
    pendientes = [str(directorio)]
    while pendientes:
        actual = pendientes.pop()
        try:
            entradas = list(os.scandir(actual))
        except FileNotFoundError:
            continue
        for entrada in entradas:
            if entrada.is_dir(follow_symlinks=False):
                pendientes.append(entrada.path)
                continue
            try:
                estado = entrada.stat(follow_symlinks=False)
            except FileNotFoundError:  # deleted between the listing and the stat
                continue
            salida[os.path.relpath(entrada.path, directorio)] = (estado.st_size, estado.st_mtime_ns)
    return salida


def diferencias(antes: Huella, despues: Huella) -> list[str]:
    """One line per file created, modified or deleted between the two photographs, sorted by path."""
    lineas = []
    for ruta in sorted(antes.keys() | despues.keys()):
        if ruta not in antes:
            lineas.append(f"creado: {ruta}")
        elif ruta not in despues:
            lineas.append(f"borrado: {ruta}")
        elif antes[ruta] != despues[ruta]:
            lineas.append(f"modificado: {ruta}")
    return lineas
