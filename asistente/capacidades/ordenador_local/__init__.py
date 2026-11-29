"""Path-confined Local Computer capability and chat specialist module."""

from asistente.capacidades.ordenador_local.capacidad import (
    AMBITOS_ACTUA,
    CAPACIDAD,
    CLAVE,
    RutaNoAutorizadaError,
    resolver_ruta_confinada,
)
from asistente.capacidades.ordenador_local.modulo import MODULO

__all__ = [
    "AMBITOS_ACTUA",
    "CAPACIDAD",
    "CLAVE",
    "MODULO",
    "RutaNoAutorizadaError",
    "resolver_ruta_confinada",
]
