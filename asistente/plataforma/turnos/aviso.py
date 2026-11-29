"""The push notice of a turn or a job that finished while nobody was looking (``push/envio.avisar_terminado``)."""

from __future__ import annotations


def avisar_por_push(*, propietario: str, enlace: str, db_path: str) -> None:
    from asistente.plataforma.push.envio import avisar_terminado

    avisar_terminado(db_path, propietario, enlace)


__all__ = ["avisar_por_push"]
