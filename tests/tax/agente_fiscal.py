"""The tax module's tools, run as the agent's tools were before the tax module became a peer specialist.

Until 0a6d6de the central ``Toolbox`` offered the tax calculators as direct tools. Now the tax module is a
peer domain (``asistente/ambitos/fiscal/modulo.py``: ``agente.directas = ()``, ``especialista = True``): its
specialist offers every tool of ``MODULO.herramientas``. :func:`toolbox_fiscal` builds the core ``Toolbox``
(``leer_expediente``, ``registrar_hechos``…) with the tax module's tools added through its contract, each run
with the run's evidence ledger and the current twin (``ContextoModulo.evidencia`` / ``gemelo``), so a tool
registers its own citable fragments as it did on the direct path.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from asistente.ambitos.fiscal import MODULO
from asistente.nucleo.agent.evidence import EvidenceLedger
from asistente.nucleo.agent.tools import Toolbox, ToolOutcome
from asistente.nucleo.gemelo import GemeloDigital
from asistente.nucleo.modulos.contrato import ContextoModulo, HerramientaModulo
from asistente.nucleo.modulos.perfil import perfil_de
from asistente.nucleo.proactive.jobs import hoy_en_espana


class _SinBusqueda:
    def search(self, query: str, k: int = 6, filters: Any = None) -> list:
        return []


def toolbox_fiscal(
    *,
    ledger: EvidenceLedger,
    gemelo: GemeloDigital | None = None,
    searcher: Any = None,
    mensajes_usuario: Sequence[str] | None = None,
) -> Toolbox:
    """The core toolbox plus the tax module's tools (what the tax specialist is offered)."""
    caja: dict[str, Toolbox] = {}

    def manejador(herramienta: HerramientaModulo) -> Callable[[dict[str, Any]], ToolOutcome]:
        def ejecutar(argumentos: dict[str, Any]) -> ToolOutcome:
            actual = caja["toolbox"].gemelo
            contexto = ContextoModulo(
                perfil=perfil_de(actual),
                hoy=hoy_en_espana(),
                case_id=actual.gemelo_id if actual is not None else None,
                evidencia=ledger,
                gemelo=actual,
            )
            resultado = herramienta.ejecutar(argumentos, contexto)
            contenido = resultado.contenido
            if resultado.citas:
                contenido += "\nFuentes: " + "; ".join(resultado.citas)
            return ToolOutcome(content=contenido, summary=resultado.resumen, is_error=resultado.es_error)

        return ejecutar

    toolbox = Toolbox(
        searcher=searcher if searcher is not None else _SinBusqueda(),
        ledger=ledger,
        gemelo=gemelo,
        extra=[(herramienta.spec, manejador(herramienta)) for herramienta in MODULO.herramientas],
        mensajes_usuario=mensajes_usuario,
    )
    caja["toolbox"] = toolbox
    return toolbox


__all__ = ["toolbox_fiscal"]
