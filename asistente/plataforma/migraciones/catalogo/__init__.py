"""The product's owners and their migrations, in the order a new database is built.

One module per owner package; each exports ``PROPIETARIO`` (and ``proactive`` also
``PROPIETARIO_ENTREGAS``). Importing this package imports none of the owners' packages: the migrations are
data, so the stores can call the engine without import cycles.
"""

from __future__ import annotations

from asistente.plataforma.migraciones.catalogo import (
    acciones,
    auth,
    consejo,
    consumo,
    correo,
    cuenta,
    decision,
    doctrina,
    evaluacion,
    eventos,
    memoria,
    navegador,
    plataforma,
    proactive,
    push,
    recuerdos,
    repaso,
    tareas,
    turnos,
)
from asistente.plataforma.migraciones.motor import Propietario

PROPIETARIOS: tuple[Propietario, ...] = (
    decision.PROPIETARIO,
    auth.PROPIETARIO,
    proactive.PROPIETARIO,
    proactive.PROPIETARIO_ENTREGAS,
    acciones.PROPIETARIO,
    memoria.PROPIETARIO,
    evaluacion.PROPIETARIO,
    eventos.PROPIETARIO,
    correo.PROPIETARIO,
    consumo.PROPIETARIO,
    navegador.PROPIETARIO,
    plataforma.PROPIETARIO,
    doctrina.PROPIETARIO,
    tareas.PROPIETARIO,
    push.PROPIETARIO,
    recuerdos.PROPIETARIO,
    repaso.PROPIETARIO,
    consejo.PROPIETARIO,
    cuenta.PROPIETARIO,
    turnos.PROPIETARIO,
)

__all__ = ["PROPIETARIOS"]
