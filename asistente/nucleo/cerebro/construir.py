"""Wiring the household brain from settings: the agent behind ``/agent``, the only one the user talks to.

* the tax specialist's loop (:func:`construir_asesor_fiscal`): the metered provider of the active variant, the corpus
  searcher, the verifier (its own model when ``VERIFIER_PROVIDER``/``VERIFIER_MODEL`` say so) and the doctrine graph;
* the brain's providers are that same metered provider re-purposed per call (``cerebro``, ``cerebro:intencion``,
  ``especialista:<clave>``, ``verificador``…), so routing by tier and the question budget apply to every call;
* the household specialists are built per turn from the user's active modules (:func:`especialistas_del_hogar`,
  the collaboration runtime's ``EspecialistaDeModulo``);
* the conversation memory is the memory package's service (:func:`servicio_de_memoria`), or no memory at all.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import inspect
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from asistente.nucleo.cerebro.contrato import CLAVE_FISCAL, Especialista, MemoriaNula, ProveedorMemoria

if TYPE_CHECKING:  # pragma: no cover
    from asistente.nucleo.agent.agent import TeamAgent
    from asistente.nucleo.agent.search import CorpusSearcher
    from asistente.nucleo.cerebro.cerebro import Cerebro
    from asistente.nucleo.modulos.contrato import Modulo

logger = logging.getLogger(__name__)

# Where the conversation memory's factory lives (agent C's package).
SERVICIO_MEMORIA = "asistente.nucleo.recuerdos.servicio:servicio_memoria"


def servicio_de_memoria() -> ProveedorMemoria:
    """The conversation memory service (``asistente.nucleo.recuerdos.servicio.servicio_memoria()``), or
    :class:`MemoriaNula` when the package is not there or fails to start: the brain works without memory."""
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
    """One specialist per household module (the collaboration runtime's ``EspecialistaDeModulo``).

    A module whose specialist cannot be built is left out (logged): the others keep working.
    """
    from asistente.nucleo.cerebro.cerebro import de_la_colaboracion

    clase = de_la_colaboracion("EspecialistaDeModulo")
    if clase is None:
        logger.warning("no EspecialistaDeModulo in the collaboration runtime: household specialists unavailable")
        return {}
    especialistas: dict[str, Especialista] = {}
    for modulo in modulos:
        if modulo.clave == CLAVE_FISCAL:
            continue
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


def construir_asesor_fiscal(*, buscador: CorpusSearcher | None = None) -> TeamAgent:
    """The tax specialist's base loop from settings: every model call metered and checked against the budgets.

    ``buscador``: another corpus searcher (the evaluation hides a case's own source); by default the production one.
    """
    from asistente.conocimiento.doctrine.grafo import DoctrineGraph
    from asistente.nucleo.agent.agent import TeamAgent
    from asistente.nucleo.agent.providers import create_provider
    from asistente.nucleo.agent.search import buscador_del_corpus
    from asistente.nucleo.agent.verifier import Verifier
    from asistente.nucleo.evaluacion.variantes import argumentos_proveedor
    from asistente.plataforma import settings
    from asistente.plataforma.ops.consumo import medir

    # The active variant may name another provider/model ({} by default: settings decide).
    provider = medir(create_provider(**argumentos_proveedor()), "agente")
    verifier_provider = provider.con_proposito("verificador")
    if settings.VERIFIER_PROVIDER or settings.VERIFIER_MODEL:
        verifier_provider = medir(
            create_provider(settings.VERIFIER_PROVIDER or settings.LLM_PROVIDER, model=settings.VERIFIER_MODEL or None),
            "verificador",
        )
    graph = None
    if Path(settings.DOCTRINE_GRAPH_PATH).exists():
        graph = DoctrineGraph(settings.DOCTRINE_GRAPH_PATH)
    else:
        logger.info("No doctrine graph at %s: validity alerts are disabled.", settings.DOCTRINE_GRAPH_PATH)
    return TeamAgent(
        provider=provider,
        searcher=buscador if buscador is not None else buscador_del_corpus(),
        verifier=Verifier(verifier_provider),
        graph=graph,
    )


def construir_cerebro(*, buscador: CorpusSearcher | None = None, memoria: ProveedorMemoria | None = None) -> Cerebro:
    """The production brain: the tax specialist's loop, the shared metered provider and the conversation memory.

    ``buscador`` and ``memoria`` replace the production corpus searcher and memory service (the evaluation CLI).
    """
    from asistente.nucleo.cerebro.cerebro import Cerebro

    asesor = construir_asesor_fiscal(buscador=buscador)
    return Cerebro(
        asesor=asesor,
        proveedor=asesor._provider,
        verificador=asesor._verifier,
        memoria=memoria if memoria is not None else servicio_de_memoria(),
        fabrica=especialistas_del_hogar,
    )


__all__ = [
    "SERVICIO_MEMORIA",
    "construir_asesor_fiscal",
    "construir_cerebro",
    "especialistas_del_hogar",
    "servicio_de_memoria",
]
