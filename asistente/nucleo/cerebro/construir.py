"""Wiring the multi-agent central brain from settings (`construir_cerebro`).

* The brain's metered `LLMProvider` is re-purposed per call (`cerebro`, `cerebro:intencion`,
  `especialista:<clave>`, `verificador`…), so routing by tier and budgets apply uniformly;
* Every domain (`salud`, `inmobiliario`, `fiscal`, `luz`, `hipoteca`, `ayudas`, `suscripciones`, `caducidades`…)
  is built polymorphically per turn via `especialistas_del_hogar` (`EspecialistaDeModulo`);
* Conversation and epistemic memory come from `servicio_de_memoria()`, degrading to `MemoriaNula` if absent.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import inspect
import logging
from typing import TYPE_CHECKING, Any

from asistente.nucleo.cerebro.contrato import Especialista, MemoriaNula, ProveedorMemoria

if TYPE_CHECKING:  # pragma: no cover
    from asistente.nucleo.cerebro.cerebro import Cerebro
    from asistente.nucleo.modulos.contrato import Modulo

logger = logging.getLogger(__name__)

SERVICIO_MEMORIA = "asistente.nucleo.recuerdos.servicio:servicio_memoria"


def servicio_de_memoria() -> ProveedorMemoria:
    """Return the conversation memory service, or `MemoriaNula` when unavailable."""
    modulo, _, funcion = SERVICIO_MEMORIA.partition(":")
    try:
        import importlib

        fabrica = getattr(importlib.import_module(modulo), funcion)
        servicio = fabrica()
    except Exception:
        logger.warning("conversation memory unavailable: the brain runs without it", exc_info=True)
        return MemoriaNula()
    if not isinstance(servicio, ProveedorMemoria):
        logger.warning("the conversation memory service does not implement ProveedorMemoria: ignored")
        return MemoriaNula()
    return servicio


def especialistas_del_hogar(modulos: Sequence[Modulo]) -> Mapping[str, Especialista]:
    """Build one `EspecialistaDeModulo` per active domain module."""
    from asistente.nucleo.cerebro.cerebro import de_la_colaboracion

    clase = de_la_colaboracion("EspecialistaDeModulo")
    if clase is None:
        logger.warning("no EspecialistaDeModulo in the collaboration runtime: specialists unavailable")
        return {}
    especialistas: dict[str, Especialista] = {}
    for modulo in modulos:
        try:
            especialistas[modulo.clave] = _construir(clase, modulo)
        except Exception:
            logger.exception("specialist of module %s unavailable", modulo.clave)
    return especialistas


def _construir(clase: Any, modulo: Modulo) -> Especialista:
    parametros = inspect.signature(clase).parameters
    if "modulo" in parametros:
        return clase(modulo=modulo)
    return clase(modulo)


def construir_cerebro(*, memoria: ProveedorMemoria | None = None) -> Cerebro:
    """Build the domain-agnostic central brain with metered provider, verifier, and peer domain specialists."""
    from asistente.nucleo.agent.providers import create_provider
    from asistente.nucleo.agent.verifier import Verifier
    from asistente.nucleo.cerebro.cerebro import Cerebro
    from asistente.nucleo.evaluacion.variantes import argumentos_proveedor
    from asistente.plataforma import settings
    from asistente.plataforma.ops.consumo import medir

    proveedor = medir(create_provider(**argumentos_proveedor()), "cerebro")
    verifier_provider = proveedor.con_proposito("verificador")
    if settings.VERIFIER_PROVIDER or settings.VERIFIER_MODEL:
        verifier_provider = medir(
            create_provider(settings.VERIFIER_PROVIDER or settings.LLM_PROVIDER, model=settings.VERIFIER_MODEL or None),
            "verificador",
        )
    return Cerebro(
        proveedor=proveedor,
        verificador=Verifier(verifier_provider),
        memoria=memoria if memoria is not None else servicio_de_memoria(),
        fabrica=especialistas_del_hogar,
    )


__all__ = [
    "SERVICIO_MEMORIA",
    "construir_cerebro",
    "especialistas_del_hogar",
    "servicio_de_memoria",
]
