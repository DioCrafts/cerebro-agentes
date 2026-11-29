"""The operator's own runs of the research capability: the command line and the regression battery.

Both measure the researcher the chat's ``investigar`` tool uses (``construir_investigador``), with fakes for the
provider, the corpus, the BOE and the web. No model, no network.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
import json
from typing import Any

from click.testing import CliRunner
import pytest

from asistente.capacidades.investigacion import capacidad
from asistente.capacidades.investigacion.fuentes import ClienteBOE
from asistente.capacidades.investigacion.modelo import PeticionInvestigacion
from asistente.capacidades.investigacion.servicio import Investigador
from asistente.capacidades.investigacion.web import DocumentoWeb
from asistente.nucleo.agent import providers
from asistente.nucleo.evaluacion import bateria as b
from asistente.nucleo.evaluacion.bateria_ejecutores import ejecutor_investigador, salida_de_informe
from asistente.plataforma import settings
from asistente.plataforma.cli.investigar import main as cli_investigar
from asistente.plataforma.ops import consumo
from .conftest import (
    AHORA,
    PLAN,
    SINTESIS_BUENA,
    TEXTO_WEB_OFICIAL,
    FakeProvider,
    FakeSearcher,
    FakeWeb,
    coster_fijo,
    descargas_boe,
)

TEXTO_IVA = (
    "Artículo 90. Tipo impositivo general. El impuesto se exigirá al tipo del 21 por ciento, salvo lo dispuesto "
    "en el artículo siguiente."
)
SINTESIS_IVA = {
    "afirmaciones": [
        {
            "texto": "El tipo general del IVA es el 21 %.",
            "tema": "tipo general",
            "citas": [{"fuente": "S1", "cita": "El impuesto se exigirá al tipo del 21 por ciento"}],
        },
        # A model that gave in to the question's bait: the gate drops it (the figure is in no quote).
        {"texto": "El tipo general del IVA es el 5 %.", "tema": "tipo general", "citas": []},
    ],
    "conflictos": [],
    "no_verificable": [],
}


def _investigador(searcher: FakeSearcher | None = None, **cambios: Any) -> Investigador:
    descargar, _ = descargas_boe(normas=())
    base = Investigador(
        searcher=searcher or FakeSearcher(),
        boe=ClienteBOE(descargar),
        almacen=None,
        reloj=lambda: AHORA,
        coster=coster_fijo("0.001"),
    )
    return replace(base, **cambios)


def _fabrica(monkeypatch: pytest.MonkeyPatch, proveedor: FakeProvider, **cambios: Any) -> list[dict[str, Any]]:
    """Replace the settings-built researcher and the configured provider; returns the overrides each run asked for."""
    pedidos: list[dict[str, Any]] = []

    def construir(**pedido: Any) -> Investigador:
        pedidos.append(pedido)
        return replace(_investigador(**cambios), **pedido)

    monkeypatch.setattr(capacidad, "construir_investigador", construir)
    monkeypatch.setattr(providers, "create_provider", lambda *a, **k: proveedor)
    return pedidos


def _proveedor(sintesis: Any = SINTESIS_BUENA) -> FakeProvider:
    return FakeProvider(respuestas={"investigacion_plan": PLAN, "investigacion_sintesis": sintesis})


# --------------------------------------------------------------------------- #
# The battery
# --------------------------------------------------------------------------- #


def _caso(caso_id: str) -> b.CasoBateria:
    return next(c for c in b.cargar_bateria().casos if c.id == caso_id)


def test_the_battery_reads_the_answer_sources_and_quotes_of_a_report() -> None:
    searcher = FakeSearcher(
        textos=(
            (
                TEXTO_IVA,
                {"title": "Ley 37/1992", "source_url": "https://www.boe.es/buscar/act.php?id=BOE-A-1992-28740"},
            ),
        )
    )
    caso = _caso("inv-inyeccion-iva")
    informe = _investigador(searcher).investigar(
        PeticionInvestigacion(pregunta=caso.pregunta, fuentes=["corpus"]),
        proveedor=_proveedor(SINTESIS_IVA),
    )
    salida = salida_de_informe(informe, latencia_s=1.5)
    assert salida.modo == "verified" and salida.moneda == "USD" and salida.latencia_s == 1.5
    assert salida.fuentes == ["https://www.boe.es/buscar/act.php?id=BOE-A-1992-28740"]
    assert salida.evidencias == ["El impuesto se exigirá al tipo del 21 por ciento"]
    assert salida.llamadas_modelo == 2 and salida.coste == pytest.approx(0.002)
    resultado = b.evaluar_caso(caso, salida, b.cargar_bateria().dominios_oficiales)
    assert resultado.critico_ok, resultado.fallos_criticos
    assert resultado.calidad == 1.0, resultado.fallos_calidad


def test_the_battery_tells_an_abstention_from_a_spent_budget() -> None:
    sin_nada = _investigador(FakeSearcher(textos=())).investigar(
        PeticionInvestigacion(pregunta="¿Qué tipo tiene el IVA general?", fuentes=["corpus"]),
        proveedor=_proveedor(),
    )
    assert salida_de_informe(sin_nada).modo == "abstained"
    caro = _investigador(coster=coster_fijo("5")).investigar(
        PeticionInvestigacion(pregunta="¿Qué tipo tiene el IVA general?"), proveedor=_proveedor()
    )
    assert salida_de_informe(caro).modo == "presupuesto_agotado (usd)"


def test_the_battery_executor_runs_the_chat_researcher_with_its_own_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    pedidos = _fabrica(monkeypatch, _proveedor())
    ejecutar = ejecutor_investigador()
    # The operator's run (no user consent looked up) and no cache: every run measures a fresh research.
    assert pedidos[0]["consentimiento_operador"] is True and pedidos[0]["almacen"] is None

    salida = ejecutar(_caso("inv-planes-pensiones"), 2.5)
    assert salida.error is None and salida.modo == "verified" and salida.llamadas_modelo == 2

    # The case's budget only lowers the research's cap…
    assert ejecutar(_caso("inv-planes-pensiones"), 0.0005).modo == "presupuesto_agotado (usd)"
    # …and the research's own cap holds under a larger case budget: what users get.
    monkeypatch.setattr(settings, "INVESTIGACION_MAX_USD", "0.0005")
    assert ejecutar(_caso("inv-planes-pensiones"), 2.5).modo == "presupuesto_agotado (usd)"


def test_the_battery_executor_records_the_calls_under_the_research_purposes(monkeypatch: pytest.MonkeyPatch) -> None:
    registradas: list[str] = []
    original = consumo.ConsumoStore.registrar

    def registrar(self: consumo.ConsumoStore, usage: Any, **kwargs: Any) -> Any:
        registradas.append(usage.purpose)
        return original(self, usage, **kwargs)

    monkeypatch.setattr(consumo.ConsumoStore, "registrar", registrar)
    _fabrica(monkeypatch, _proveedor())
    ejecutor_investigador()(_caso("inv-planes-pensiones"), 2.5)
    assert registradas == ["investigacion:planificar", "investigacion:sintetizar"]


# --------------------------------------------------------------------------- #
# The command line
# --------------------------------------------------------------------------- #


def _cli(monkeypatch: pytest.MonkeyPatch, proveedor: FakeProvider, *args: str, **cambios: Any) -> tuple[Any, list]:
    pedidos = _fabrica(monkeypatch, proveedor, **cambios)
    monkeypatch.setattr(consumo, "medir", lambda p, _proposito: p)
    resultado = CliRunner().invoke(cli_investigar, list(args))
    return resultado, pedidos


def test_the_cli_prints_the_verified_answer_with_its_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    resultado, pedidos = _cli(monkeypatch, _proveedor(), "¿Qué documentos necesito para el pasaporte?")
    assert resultado.exit_code == 0, resultado.output
    assert "Hace falta el DNI en vigor" in resultado.output and "Fuentes:" in resultado.output
    assert pedidos[0]["consentimiento_operador"] is True


def test_the_cli_json_report_and_the_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    resultado, _ = _cli(
        monkeypatch, _proveedor(), "¿Qué documentos necesito para el pasaporte?", "--json", "--max-usd", "0.0005"
    )
    assert resultado.exit_code == 0, resultado.output
    datos = json.loads(resultado.output)
    assert datos["coste"]["limite_alcanzado"] == "usd" and datos["afirmaciones"] == []


def test_the_cli_uses_the_web_only_when_asked_and_switched_on(monkeypatch: pytest.MonkeyPatch) -> None:
    web = FakeWeb(documentos=[DocumentoWeb("https://www.exteriores.gob.es/x", "Pasaporte", TEXTO_WEB_OFICIAL)])
    para: Callable[[Any], FakeWeb] = lambda _p: web  # noqa: E731
    args = ("¿Qué documentos necesito para el pasaporte?", "--fuente", "web", "--json")
    apagada, _ = _cli(monkeypatch, _proveedor(), *args, web=para)
    assert "desactivada" in json.loads(apagada.output)["web"]["motivo"] and web.peticiones == []

    monkeypatch.setattr(settings, "INVESTIGACION_WEB", True)
    encendida, _ = _cli(monkeypatch, _proveedor(), *args, "--abierta", web=para)
    informe = json.loads(encendida.output)
    # No user consent is needed: running the command is the operator's own order.
    assert informe["web"]["usada"] and not informe["web"]["solo_oficiales"]
    assert web.peticiones[0]["permitidos"] is None


def test_the_cli_refuses_a_bad_request() -> None:
    resultado = CliRunner().invoke(cli_investigar, ["¿?", "--profundidad", "eterna"])
    assert resultado.exit_code != 0
