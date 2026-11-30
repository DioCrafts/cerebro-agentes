"""Las herramientas de navegación de la norma (``seguir_remisiones``, ``ver_desarrollo``, ``doctrina_de_articulo``,
``buscar_en_norma``) a través del ``Toolbox``, sobre la LIRPF y el RIRPF reales del BOE y doctrina inventada.

El recorrido que tiene que poder hacer el agente: de un artículo de la LIRPF a sus remisiones, al artículo del
reglamento que lo desarrolla y a la doctrina que lo cita.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("sqlite_vec")
pytest.importorskip("lxml")

from asistente.conocimiento.indice.buscador import LanceCorpusSearcher  # noqa: E402
from asistente.nucleo.agent.evidence import EvidenceLedger  # noqa: E402
from asistente.nucleo.agent.navegacion import ESPECIFICACIONES  # noqa: E402
from asistente.nucleo.agent.providers.base import ToolCall  # noqa: E402
from asistente.nucleo.agent.team import RESEARCH_TOOLS, new_toolbox_factory  # noqa: E402
from asistente.nucleo.agent.tools import Toolbox  # noqa: E402
from tests.cerebro.fakes import caso  # noqa: E402
from tests.conocimiento.corpus_grafo import corpus_completo  # noqa: E402
from tests.conocimiento.test_indice_articulos import EmbeddingsDePrueba  # noqa: E402
from .fakes import FakeSearcher  # noqa: E402

NAVEGACION = [spec.name for spec in ESPECIFICACIONES]


@pytest.fixture
def toolbox(tmp_path: Path) -> Toolbox:
    escritor = corpus_completo(tmp_path)
    buscador = LanceCorpusSearcher(
        escritor.indice, EmbeddingsDePrueba(), hibrido=True, peso_denso=1.0, peso_lexico=1.0, usar_reranker=False
    )
    return Toolbox(searcher=buscador, ledger=EvidenceLedger(), modulos=())


def _call(name: str, **arguments):
    return ToolCall(id="c1", name=name, arguments=arguments)


def test_se_ofrecen_tras_la_lectura_por_articulos_y_solo_si_hay_grafo(toolbox: Toolbox) -> None:
    nombres = [spec.name for spec in toolbox.specs()]
    assert nombres[:7] == ["buscar_fuentes", "leer_articulo", "indice_norma", *NAVEGACION]
    sin_grafo = Toolbox(searcher=FakeSearcher([]), ledger=EvidenceLedger(), modulos=())
    assert not set(NAVEGACION) & {spec.name for spec in sin_grafo.specs()}
    assert sin_grafo.execute(_call("seguir_remisiones", norma="LIRPF", articulo="38")).is_error
    # Subagents with a restricted set do not get them unless allowed.
    acotado = Toolbox(
        searcher=toolbox._searcher, ledger=EvidenceLedger(), modulos=(), allowed=frozenset({"buscar_fuentes"})
    )
    assert acotado.execute(_call("ver_desarrollo", norma="LIRPF", articulo="38")).is_error


def test_los_investigadores_del_equipo_leen_la_norma_entera_y_la_navegan(toolbox: Toolbox) -> None:
    # The team's researchers and its critic get their tools from make_toolbox(RESEARCH_TOOLS), with the turn's case.
    hacer = new_toolbox_factory(
        searcher=toolbox._searcher, ledger=EvidenceLedger(), gemelo=caso(), default_k=6, graph=None
    )
    investigador = hacer(RESEARCH_TOOLS)
    nombres = [spec.name for spec in investigador.specs()]
    assert nombres == ["buscar_fuentes", "leer_articulo", "indice_norma", *NAVEGACION, "leer_norma"]
    # The case is there, but a researcher never edits it (nor reads it: the brief carries what it needs).
    assert not {"consultar_expediente", "registrar_hechos", "evaluar_obligaciones"} & set(nombres)
    remisiones = investigador.execute(_call("seguir_remisiones", norma="LIRPF", articulo="38"))
    desarrollo = investigador.execute(_call("ver_desarrollo", norma="LIRPF", articulo="38"))
    assert not remisiones.is_error and not desarrollo.is_error
    assert "41 bis" in desarrollo.content
    lectura = investigador.execute(_call("leer_norma", norma="LIRPF", capitulo="II", titulo="III"))
    assert not lectura.is_error and "[F" in lectura.content


def test_la_guia_de_uso_va_en_la_descripcion_de_cada_herramienta() -> None:
    for spec in ESPECIFICACIONES:
        assert "Úsala" in spec.description and "vigente_en" in spec.input_schema["properties"]
        assert spec.input_schema["required"][0] == "norma"


def test_del_articulo_a_sus_remisiones_a_su_desarrollo_y_a_su_doctrina(toolbox: Toolbox) -> None:
    remisiones = toolbox.execute(_call("seguir_remisiones", norma="LIRPF", articulo="38"))
    assert not remisiones.is_error
    texto = remisiones.content
    assert "Artículo 38. Ganancias excluidas de gravamen en supuestos de reinversión (LIRPF;" in texto
    assert "ap. 2 → LIRPF art. 68.1: Artículo 68. Deducciones — «artículo 68.1 de esta Ley»" in texto
    assert "Código de Comercio art. 42 (BOE-A-1885-6627; no está en el corpus)" in texto
    assert "RIRPF art. 41 bis: Artículo 41 bis. Concepto de vivienda habitual" in texto and "lo desarrolla" in texto
    assert "no una fuente citable" in texto and toolbox.ledger.get("F1") is None  # a map registers nothing

    desarrollo = toolbox.execute(_call("ver_desarrollo", norma="LIRPF", articulo="38"))
    assert "LIRPF se desarrolla en RIRPF" in desarrollo.content
    assert "RIRPF art. 41 bis" in desarrollo.content
    inverso = toolbox.execute(_call("ver_desarrollo", norma="RIRPF", articulo="41 bis"))
    assert "RIRPF es el reglamento de LIRPF" in inverso.content
    assert "LIRPF art. 33.4.b): Artículo 33. Concepto (lo desarrolla)" in inverso.content

    doctrina = toolbox.execute(_call("doctrina_de_articulo", norma="LIRPF", articulo="38"))
    assert not doctrina.is_error
    assert doctrina.content.index("V9901-26") < doctrina.content.index("V9902-12")  # newest first
    assert "[F1]" in doctrina.content and "[F2]" in doctrina.content
    assert "Cita «artículo 38.1 de la Ley del Impuesto» — sobre esta redacción." in doctrina.content
    assert "anterior a esta redacción (en vigor desde el 2015-01-01)" in doctrina.content
    citable = toolbox.ledger.get("F1")
    assert (
        citable is not None and "plazo de dos años" in citable.text and citable.source_type == "doctrina_administrativa"
    )


def test_vigente_en_sigue_la_redaccion_de_esa_fecha(toolbox: Toolbox) -> None:
    hoy = toolbox.execute(_call("seguir_remisiones", norma="LIRPF", articulo="38", sentido="entrantes"))
    en_2010 = toolbox.execute(
        _call("seguir_remisiones", norma="LIRPF", articulo="38", sentido="entrantes", vigente_en="2010")
    )
    assert "41 bis" in hoy.content and "41 bis" not in en_2010.content
    assert "tal como estaba el 2010-12-31; redacción que rigió del" in en_2010.content
    caducado = toolbox.execute(_call("seguir_remisiones", norma="RIRPF", articulo="54", vigente_en="2014-06-30"))
    assert caducado.is_error and "dejó de regir el 2013-12-06" in caducado.content
    assert (
        toolbox.execute(_call("seguir_remisiones", norma="RIRPF", articulo="54", vigente_en="2012")).is_error is False
    )


def test_buscar_en_norma_devuelve_parrafos_citables(toolbox: Toolbox) -> None:
    outcome = toolbox.execute(_call("buscar_en_norma", norma="RIRPF", texto="no superior a dos años"))
    assert not outcome.is_error and outcome.content.count("[F") == 1
    fragmento = toolbox.ledger.get("F1")
    assert fragmento is not None and "no superior a dos años" in fragmento.text
    assert fragmento.locator.endswith("id=BOE-A-2007-6820#a41") and fragmento.rige
    # Searching again gives the same citable id.
    again = toolbox.execute(_call("buscar_en_norma", norma="RIRPF", texto="no superior a dos años"))
    assert "[F1]" in again.content and toolbox.ledger.get("F2") is None
    nada = toolbox.execute(_call("buscar_en_norma", norma="RIRPF", texto="criptomonedas"))
    assert not nada.is_error and "no aparece" in nada.content


@pytest.mark.parametrize(
    ("nombre", "argumentos", "mensaje"),
    [
        ("seguir_remisiones", {"articulo": "38"}, "Falta 'norma'"),
        ("seguir_remisiones", {"norma": "LIRPF"}, "Indica 'articulo'"),
        (
            "seguir_remisiones",
            {"norma": "LIRPF", "articulo": "38", "disposicion": "Disposición final primera"},
            "Indica 'articulo'",
        ),
        ("seguir_remisiones", {"norma": "LIRPF", "articulo": "38", "sentido": "todas"}, "'sentido'"),
        ("ver_desarrollo", {"norma": "LXYZ", "articulo": "1"}, "No encuentro la norma «LXYZ»"),
        ("ver_desarrollo", {"norma": "LIRPF", "articulo": "999"}, "La norma no tiene artículo 999"),
        ("doctrina_de_articulo", {"norma": "LIRPF", "articulo": "38", "vigente_en": "ayer"}, "'vigente_en'"),
        ("buscar_en_norma", {"norma": "LIRPF", "texto": "ab"}, "al menos 3 caracteres"),
    ],
)
def test_errores_que_explican_que_hacer(toolbox: Toolbox, nombre: str, argumentos: dict, mensaje: str) -> None:
    outcome = toolbox.execute(_call(nombre, **argumentos))
    assert outcome.is_error and mensaje in outcome.content
