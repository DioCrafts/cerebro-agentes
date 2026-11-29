"""Which module an event wakes: declared v2 subscriptions and profile fact reads.

Every module declares the event types it subscribes to and the shared facts it reads in
``Modulo.ganchos.eventos`` (:class:`~asistente.nucleo.modulos.ganchos.GanchosEventos`). When ``tipos`` is
empty, :data:`SUSCRIPCION_MINIMA` applies. An event wakes a module only when:

1. the module is subscribed to the event type,
2. the event concerns it: a directed event names it; a profile event touches a fact it reads (its own
   declared ``hechos`` or ``ganchos.eventos.hechos_leidos``), and
3. the module is active for the owner of the case.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Final

from asistente.nucleo.eventos.tipos import (
    CARGOS_IMPORTADOS,
    DIRIGIDOS,
    FECHA_UMBRAL,
    MODULO_ACTIVADO,
    PERFIL_CAMBIADO,
    Evento,
)

# Default subscription when a module leaves `ganchos.eventos.tipos` empty.
SUSCRIPCION_MINIMA: Final = frozenset({PERFIL_CAMBIADO, MODULO_ACTIVADO, FECHA_UMBRAL})

# Facts whose change means "new charges were imported" rather than a plain profile edit.
HECHOS_DE_CARGOS: Final = frozenset({"suscripciones_servicios"})


def suscripciones_de(modulo: Any) -> frozenset[str]:
    """Event types the module is subscribed to (its v2 declaration, else ``SUSCRIPCION_MINIMA``)."""
    from asistente.nucleo.modulos.ganchos import ganchos_de

    declaradas = ganchos_de(modulo).eventos.tipos
    if declaradas:
        return frozenset(str(tipo) for tipo in declaradas)
    return SUSCRIPCION_MINIMA


def hechos_que_lee(modulo: Any, compartidos: Iterable[str]) -> frozenset[str]:
    """Fact names whose change concerns the module."""
    compartidos = frozenset(compartidos)
    from asistente.nucleo.modulos.ganchos import TODOS, ganchos_de

    propios = {h.nombre for h in getattr(modulo, "hechos", ()) or ()}
    declarados = {str(n) for n in ganchos_de(modulo).eventos.hechos_leidos}
    if TODOS in declarados:
        return frozenset(propios | compartidos)
    return frozenset(propios | declarados)


def le_afecta(modulo: Any, evento: Evento, compartidos: Iterable[str]) -> bool:
    """Whether ``evento`` should wake ``modulo`` (on/off is checked by the bus, not here)."""
    if evento.tipo not in suscripciones_de(modulo):
        return False
    if evento.tipo in DIRIGIDOS:
        return evento.modulo == str(modulo.clave)
    if evento.tipo in (PERFIL_CAMBIADO, CARGOS_IMPORTADOS):
        return bool(set(evento.hechos) & hechos_que_lee(modulo, compartidos))
    return True


__all__ = [
    "HECHOS_DE_CARGOS",
    "SUSCRIPCION_MINIMA",
    "hechos_que_lee",
    "le_afecta",
    "suscripciones_de",
]
