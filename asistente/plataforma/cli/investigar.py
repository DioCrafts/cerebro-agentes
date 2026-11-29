"""Research with sources from the command line: the same researcher as the chat's ``investigar`` tool.

    python -m asistente.plataforma.cli.investigar "¿Qué documentos hacen falta para renovar el pasaporte?" \
        [--fuente corpus --fuente boe --fuente web] [--profundidad rapida|normal|a_fondo] [--abierta] \
        [--ambito fiscal] [--max-usd 0.50] [--json]

It runs ``asistente.capacidades.investigacion`` (docs/capacidades/investigacion.md) with the operator's settings:
the configured provider behind the metering wrapper (so routing applies: ``LLM_ROUTE_INVESTIGACION_WEB=pequeno``
puts the web searcher on a small model), the corpus index, the BOE and the per-research caps. The web is used only
when asked for with ``--fuente web`` and switched on (``INVESTIGACION_WEB``); running the command is the operator's
own consent, so no user consent is looked up. The report goes to stdout (text, or JSON with ``--json``).
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import click

from asistente.capacidades.investigacion.modelo import PROFUNDIDADES, TIPOS_FUENTE


@click.command()
@click.argument("pregunta")
@click.option(
    "--fuente",
    "fuentes",
    multiple=True,
    type=click.Choice(TIPOS_FUENTE),
    help="Fuente en orden de prioridad (repetible). Por defecto, corpus y boe.",
)
@click.option("--profundidad", default="normal", show_default=True, type=click.Choice(PROFUNDIDADES))
@click.option("--abierta", is_flag=True, help="Web: buscar en toda la web salvo la lista de bloqueados.")
@click.option("--ambito", default=None, help="Pista para el plan («fiscal», «seguros»…).")
@click.option(
    "--max-usd", type=float, default=None, help="Tope de esta investigación (por defecto, INVESTIGACION_MAX_USD)."
)
@click.option("--json", "como_json", is_flag=True, help="Informe en JSON.")
def main(
    pregunta: str,
    fuentes: tuple[str, ...],
    profundidad: str,
    abierta: bool,
    ambito: str | None,
    max_usd: float | None,
    como_json: bool,
) -> None:
    from asistente.capacidades.investigacion.ajustes import Ajustes, ajustes
    from asistente.capacidades.investigacion.capacidad import construir_investigador
    from asistente.capacidades.investigacion.modelo import PeticionInvestigacion
    from asistente.capacidades.investigacion.servicio import texto_informe
    from asistente.capacidades.investigacion.sintesis import PROPOSITO
    from asistente.nucleo.agent.providers import create_provider
    from asistente.plataforma.ops.consumo import medir

    peticion = PeticionInvestigacion.model_validate(
        {
            "pregunta": pregunta,
            "ambito": ambito,
            "profundidad": profundidad,
            "solo_oficiales": not abierta,
            **({"fuentes": list(fuentes)} if fuentes else {}),
        }
    )

    def ajustes_de() -> Ajustes:
        aj = ajustes()
        return aj if max_usd is None else replace(aj, max_usd=Decimal(str(max_usd)))

    investigador = construir_investigador(consentimiento_operador=True, ajustes_de=ajustes_de)
    informe = investigador.investigar(peticion, proveedor=medir(create_provider(), PROPOSITO))
    click.echo(informe.model_dump_json(indent=2) if como_json else texto_informe(informe))


if __name__ == "__main__":
    main()
