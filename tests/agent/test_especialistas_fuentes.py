"""A tool's sources line is written once, whether the tool wrote it itself or the core adds it."""

from __future__ import annotations

from asistente.nucleo.agent.providers.base import ToolSpec
from asistente.nucleo.modulos.contrato import HerramientaModulo, ResultadoHerramienta
from asistente.nucleo.modulos.puertas import BORRADOR, renderizar


def _herramienta(efecto: str = "lectura") -> HerramientaModulo:
    spec = ToolSpec(name="luz_x", description="x", input_schema={"type": "object"})
    return HerramientaModulo(spec=spec, ejecutar=lambda a, c: ResultadoHerramienta("", ""), efecto=efecto)  # type: ignore[arg-type]


def test_la_linea_de_fuentes_no_se_repite() -> None:
    propia = ResultadoHerramienta(
        contenido="Ahorro: 41,58 €/año.\nFuentes: BOE; CNMC", resumen="r", citas=("BOE", "CNMC")
    )
    assert renderizar(propia, _herramienta()).count("Fuentes: ") == 1
    sin_linea = ResultadoHerramienta(contenido="Ahorro: 41,58 €/año.", resumen="r", citas=("BOE",))
    assert renderizar(sin_linea, _herramienta()) == "Ahorro: 41,58 €/año.\nFuentes: BOE"
    assert renderizar(sin_linea, _herramienta("prepara")) == BORRADOR + "Ahorro: 41,58 €/año.\nFuentes: BOE"
