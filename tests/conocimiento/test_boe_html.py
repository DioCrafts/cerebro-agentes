"""La página consolidada del BOE (``act.php``) leída con lxml por su estructura fija, frente al XML por bloques.

Con HTML y XML reales de la LIRPF y del RIRPF descargados del BOE el 29 de noviembre de 2026 y recortados a unos
bloques (``tests/fixtures/boe_grafo/README.md``).
"""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

pytest.importorskip("lxml")

from asistente.conocimiento.boe.bloques import Norma  # noqa: E402
from asistente.conocimiento.boe.cargar import cargar_norma, formato  # noqa: E402
from asistente.conocimiento.boe.html import leer_norma_html  # noqa: E402

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "boe_grafo"
LIRPF = "BOE-A-2006-20764"
RIRPF = "BOE-A-2007-6820"


@pytest.fixture(scope="module")
def lirpf_html() -> Norma:
    return cargar_norma(FIXTURES / f"{LIRPF}.html")


@pytest.fixture(scope="module")
def lirpf_xml() -> Norma:
    return cargar_norma(FIXTURES / f"{LIRPF}.boe.xml")


def _bloque(norma: Norma, bloque_id: str):
    return next(b for b in norma.bloques if b.bloque_id == bloque_id)


def test_la_pagina_da_la_jerarquia_y_los_identificadores_exactos(lirpf_html: Norma) -> None:
    assert lirpf_html.titulo.startswith("Ley 35/2006, de 28 de noviembre, del Impuesto sobre la Renta")
    assert lirpf_html.sigla == "LIRPF" and lirpf_html.actualizada == "2026-11-25"
    a38 = _bloque(lirpf_html, "a38")
    assert (a38.tipo, a38.titulo, a38.numero) == ("precepto", "Artículo 38", "38")
    assert a38.jerarquia == (
        "TÍTULO III. Determinación de la base imponible",
        "CAPÍTULO II. Definición y determinación de la renta gravable",
        "Sección 4.ª Ganancias y pérdidas patrimoniales",
    )
    assert a38.vigente is not None
    assert a38.vigente.rotulo == "Artículo 38. Ganancias excluidas de gravamen en supuestos de reinversión."
    assert a38.vigente.parrafos[0].startswith("1. Podrán excluirse de gravamen las ganancias patrimoniales")
    assert a38.vigente.notas and "Ley 26/2014" in a38.vigente.notas[0]
    disposicion = _bloque(lirpf_html, "davigesimatercera")
    assert disposicion.titulo == "Disposición adicional vigésima tercera" and disposicion.jerarquia == ()


def test_la_pagina_y_el_xml_coinciden_en_el_texto_vigente(lirpf_html: Norma, lirpf_xml: Norma) -> None:
    por_id = {b.bloque_id: b for b in lirpf_xml.preceptos}
    comunes = [b for b in lirpf_html.preceptos if b.bloque_id in por_id]
    assert {b.bloque_id for b in comunes} == {"a33", "a38", "a68", "davigesimatercera"}
    for bloque in comunes:
        xml = por_id[bloque.bloque_id]
        assert (bloque.titulo, bloque.numero, bloque.jerarquia) == (xml.titulo, xml.numero, xml.jerarquia)
        assert bloque.vigente is not None and xml.vigente is not None
        assert bloque.vigente.parrafos == xml.vigente.parrafos
        assert bloque.vigente.vigente_desde == xml.vigente.vigente_desde


def test_la_pagina_trae_una_version_y_sus_enlaces_explicitos(lirpf_html: Norma, lirpf_xml: Norma) -> None:
    a38 = _bloque(lirpf_html, "a38")
    assert len(a38.versiones) == 1 and a38.vigente is not None
    assert (a38.vigente.vigente_desde, a38.vigente.vigente_hasta) == ("2015-01-01", None)
    enlaces = {(e.norma_id, e.bloque_id) for e in a38.vigente.enlaces}
    # «artículo 42 del Código de Comercio»: the anchor is the target page's own («art42»), kept as the BOE wrote it.
    assert ("BOE-A-1885-6627", "art42") in enlaces
    a33 = _bloque(lirpf_html, "a33")
    assert a33.vigente is not None
    assert ("BOE-A-1987-28141", "a20") in {(e.norma_id, e.bloque_id) for e in a33.vigente.enlaces}
    # The XML has every version but no links.
    assert len(_bloque(lirpf_xml, "a38").versiones) == 3
    assert all(not v.enlaces for v in _bloque(lirpf_xml, "a38").versiones)


def test_un_bloque_nunca_modificado_rige_desde_el_texto_original() -> None:
    rirpf = cargar_norma(FIXTURES / f"{RIRPF}.html")
    nuevo = _bloque(rirpf, "dtnovena")
    assert nuevo.vigente is not None and nuevo.vigente.vigente_desde == "2008-12-03"  # «Texto añadido … en vigor»
    assert rirpf.titulo.startswith("Real Decreto 439/2007")


def test_el_xml_respeta_la_caducidad_de_un_articulo() -> None:
    # RIRPF, artículo 54: the old deduction for buying a home, lapsed on 2013-12-06 without a new version.
    a54 = _bloque(cargar_norma(FIXTURES / f"{RIRPF}.boe.xml"), "a54")
    assert len(a54.versiones) == 1
    assert (a54.versiones[0].vigente_desde, a54.versiones[0].vigente_hasta) == ("2007-04-01", "2013-12-06")
    assert a54.version_en("2012-12-31") is not None and a54.version_en("2014-01-01") is None


def test_cargar_reconoce_los_dos_formatos_y_rechaza_lo_demas(tmp_path: Path) -> None:
    assert formato(FIXTURES / f"{LIRPF}.boe.xml") == "bloques"
    assert formato(FIXTURES / f"{LIRPF}.html") == "html"
    otro = tmp_path / "pagina.html"
    otro.write_text("<html><head><title>Otra cosa</title></head><body></body></html>", encoding="utf-8")
    assert formato(otro) is None
    with pytest.raises(ValueError):
        cargar_norma(otro)
    # A page saved under another name still says which law it is in its <title>.
    copia = tmp_path / "consolidada.html"
    shutil.copy(FIXTURES / f"{RIRPF}.html", copia)
    assert cargar_norma(copia).boe_id == RIRPF
    with pytest.raises(ValueError):
        leer_norma_html(b"<html><body><p>nada</p></body></html>", boe_id="BOE-A-2000-1")
