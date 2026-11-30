"""El grafo de la norma en el índice: referencias en la ingesta, aristas resueltas, vigencia por fecha, desarrollo
reglamentario, doctrina, búsqueda literal, migración del esquema 2 y lectura en solo lectura.

Sobre la LIRPF y el RIRPF reales del BOE (``tests/fixtures/boe_grafo``) y doctrina inventada.
"""

from __future__ import annotations

from pathlib import Path
import sqlite3

import pytest

pytest.importorskip("sqlite_vec")
pytest.importorskip("lxml")

from asistente.conocimiento.indice.almacen import ESQUEMA_VERSION, IndiceLance  # noqa: E402
from asistente.conocimiento.indice.grafo import NavegadorNorma, construir_grafo  # noqa: E402
from asistente.conocimiento.indice.ingesta import EscritorSqlite  # noqa: E402
from tests.conocimiento.corpus_grafo import DOCTRINA, LIRPF, RIRPF, corpus_completo  # noqa: E402


@pytest.fixture
def escritor(tmp_path: Path) -> EscritorSqlite:
    return corpus_completo(tmp_path)


@pytest.fixture
def nav(escritor: EscritorSqlite) -> NavegadorNorma:
    return NavegadorNorma(escritor.indice)


def _precepto(nav: NavegadorNorma, norma: str, articulo: str, fecha: str | None = None):
    precepto = nav.precepto(norma, articulo=articulo, fecha=fecha)
    assert precepto is not None
    return precepto


def test_la_ingesta_deja_el_grafo_pendiente_y_la_primera_consulta_lo_construye(escritor: EscritorSqlite) -> None:
    assert escritor.indice.grafo_pendiente
    informe = construir_grafo(escritor.indice)
    assert not escritor.indice.grafo_pendiente
    assert informe.desarrollos == [(RIRPF, LIRPF)]
    assert informe.por_tipo["remite"] > 0 and informe.por_tipo["desarrolla"] > 0 and informe.por_tipo["interpreta"] > 0
    # Adding anything leaves it pending again.
    escritor.add_documents(DOCTRINA[:1], ids=[DOCTRINA[0].metadatos["chunk_id"]])
    assert escritor.indice.grafo_pendiente


def test_remisiones_salientes_de_la_redaccion_vigente(nav: NavegadorNorma) -> None:
    a38 = _precepto(nav, LIRPF, "38")
    salientes = {
        (a.destino, a.destino_articulo, a.destino_apartado, a.origen_apartado, a.metodo)
        for a in nav.salientes(LIRPF, "a38")
    }
    assert (LIRPF, "68", "1", "2", "texto") in salientes
    # The page's link names the Commercial Code exactly; the unresolved sentence around it is the same edge.
    assert ("BOE-A-1885-6627", "42", "", "2", "enlace") in salientes
    assert not any(a.destino is None and a.destino_articulo == "42" for a in nav.salientes(LIRPF, "a38"))
    destino = nav.destino(next(a for a in nav.salientes(LIRPF, "a38") if a.destino_articulo == "68"), None)
    assert destino.rotulo == "Artículo 68. Deducciones." and destino.sigla == "LIRPF"
    assert a38.vigente_desde == "2015-01-01"


def test_remisiones_entrantes_y_desarrollo_reglamentario(nav: NavegadorNorma) -> None:
    a38 = _precepto(nav, LIRPF, "38")
    entrantes = {(a.tipo, a.origen, a.origen_bloque) for a in nav.entrantes(a38)}
    assert ("desarrolla", RIRPF, "a41bis") in entrantes  # «artículos 7.t), 33.4.b), y 38 de la Ley del Impuesto»
    assert ("remite", LIRPF, "davigesimatercera") in entrantes
    assert ("remite", LIRPF, "a68") in entrantes  # «apartado 2 del artículo 38 de esta ley»
    assert nav.desarrolla(RIRPF) == LIRPF and nav.reglamentos(LIRPF) == [RIRPF]
    a41bis = _precepto(nav, RIRPF, "41 bis")
    desarrolla = {
        (a.destino, a.destino_articulo, a.destino_apartado)
        for a in nav.salientes(RIRPF, a41bis.bloque_id, tipos=("desarrolla",))
    }
    assert desarrolla == {(LIRPF, "7", "t)"), (LIRPF, "33", "4.b)"), (LIRPF, "38", "")}
    # Only to the apartado asked for: 33.4 receives 41 bis, 33.3 does not.
    a33 = _precepto(nav, LIRPF, "33")
    assert ("a41bis", "4.b)") in {(a.origen_bloque, a.destino_apartado) for a in nav.entrantes(a33, apartado="4")}
    assert "a41bis" not in {a.origen_bloque for a in nav.entrantes(a33, apartado="3")}


def test_las_remisiones_siguen_la_version_vigente_en_cada_fecha(nav: NavegadorNorma) -> None:
    # RIRPF 41 bis did not exist in 2010: no edge from it into LIRPF 38 that year.
    a38_2010 = _precepto(nav, LIRPF, "38", "2010-12-31")
    assert a38_2010.vigente_hasta is not None
    assert "a41bis" not in {a.origen_bloque for a in nav.entrantes(a38_2010, fecha="2010-12-31")}
    assert "a41bis" in {a.origen_bloque for a in nav.entrantes(_precepto(nav, LIRPF, "38"))}
    # Each edge carries the validity interval of the wording it comes from.
    for arista in nav.salientes(LIRPF, "a38", fecha="2010-12-31"):
        assert arista.vigente_desde <= "2010-12-31" and (arista.vigente_hasta or "9999") > "2010-12-31"


def test_un_articulo_caducado_sale_del_grafo_de_hoy_y_sigue_en_el_de_su_epoca(nav: NavegadorNorma) -> None:
    # RIRPF 54 lapsed on 2013-12-06; its transitional provision nine still refers to it.
    assert nav.precepto(RIRPF, articulo="54", fecha="2014-06-30") is None
    a54 = _precepto(nav, RIRPF, "54", "2012-12-31")
    assert "dtnovena" in {a.origen_bloque for a in nav.entrantes(a54, fecha="2012-12-31")}
    destino = nav.destino(next(a for a in nav.salientes(RIRPF, "dtnovena") if a.destino_articulo == "54"), "2014-06-30")
    assert not destino.existe


def test_doctrina_que_cita_un_articulo(nav: NavegadorNorma) -> None:
    a38 = _precepto(nav, LIRPF, "38")
    doctrina = nav.doctrina(a38)
    assert [a.origen for a in doctrina] == ["DGT:V9901-26", "DGT:V9902-12"]  # newest first
    reciente, antigua = doctrina
    # The body says what the consultation holds about the article: it wins over the header listing it.
    assert reciente.metodo == "texto" and "Ley del Impuesto" in reciente.cita
    assert reciente.chunk_id == "V9901-26:1"
    assert antigua.metodo == "encabezado"
    assert nav.redaccion_interpretada(reciente, a38) == "sobre esta redacción"
    assert nav.redaccion_interpretada(antigua, a38).startswith("anterior a esta redacción")
    # «el artículo 41 del Reglamento del Impuesto» in a DGT body is the RIRPF; «41 bis del RIRPF» too.
    assert [a.origen for a in nav.doctrina(_precepto(nav, RIRPF, "41"))] == ["DGT:V9901-26"]
    assert [a.origen for a in nav.doctrina(_precepto(nav, RIRPF, "41 bis"))] == ["DGT:V9901-26"]
    # TEAC, by apartado.
    a33 = _precepto(nav, LIRPF, "33")
    assert [a.origen for a in nav.doctrina(a33, apartado="4")] == ["TEAC:00/09901/2024"]
    assert nav.doctrina(a33, apartado="2") == []
    fragmento = nav.fragmento("V9901-26:1")
    assert fragmento is not None and "plazo de dos años" in fragmento.texto


def test_buscar_texto_literal_en_una_norma(nav: NavegadorNorma) -> None:
    coincidencias = nav.buscar_texto(RIRPF, "NO SUPERIOR A DOS ANOS")
    assert [c.precepto.bloque_id for c in coincidencias] == ["a41"]
    assert all("no superior a dos años" in p for c in coincidencias for p in c.parrafos)
    assert nav.buscar_texto(RIRPF, "NO SUPERIOR A DOS ANOS", exacto=True) == []
    assert [c.precepto.bloque_id for c in nav.buscar_texto(RIRPF, "plazo de dos años")] == ["dtnovena"]
    # On a past date, the wording of that date: RIRPF 54 is searchable in 2012 and gone today.
    assert "a54" in {c.precepto.bloque_id for c in nav.buscar_texto(RIRPF, "vivienda habitual", fecha="2012-12-31")}
    assert "a54" not in {c.precepto.bloque_id for c in nav.buscar_texto(RIRPF, "vivienda habitual")}


def test_borrar_fragmentos_borra_sus_referencias(escritor: EscritorSqlite, nav: NavegadorNorma) -> None:
    a38 = _precepto(nav, LIRPF, "38")
    assert len(nav.doctrina(a38)) == 2
    escritor.delete(["V9902-12:0"])
    assert [a.origen for a in nav.doctrina(a38)] == ["DGT:V9901-26"]


def test_la_pagina_no_pisa_los_articulos_del_xml(escritor: EscritorSqlite) -> None:
    # Both shapes of the LIRPF were indexed: the blocks keep every version, the page only adds its links.
    fuentes = escritor.indice.fuentes_de_norma(LIRPF)
    assert len(fuentes) == 1 and fuentes[0].endswith(".boe.xml")
    assert len(escritor.indice.versiones(LIRPF, numero="38")) == 3
    metodos = {f.metodo for f in escritor.indice.referencias() if f.fuente.endswith(f"{LIRPF}.html")}
    assert metodos == {"enlace"}


def test_un_indice_del_esquema_2_se_migra_extrayendo_las_referencias_del_texto_guardado(
    escritor: EscritorSqlite, tmp_path: Path
) -> None:
    ruta = escritor.indice.ruta
    escritor.indice.cerrar()
    # Back to schema 2: no graph tables.
    conn = sqlite3.connect(ruta)
    conn.executescript(
        "DROP TABLE referencias; DROP TABLE aristas; DROP TABLE desarrollos; "
        "UPDATE indice_meta SET valor = '2' WHERE clave = 'esquema'; DELETE FROM indice_meta WHERE clave = 'grafo';"
    )
    conn.commit()
    conn.close()

    # Read-only: the graph is computed in temporary tables, from the stored text.
    with IndiceLance(ruta, solo_lectura=True) as viejo:
        nav = NavegadorNorma(viejo)
        a38 = nav.precepto(LIRPF, articulo="38")
        assert a38 is not None
        assert ("desarrolla", RIRPF, "a41bis") in {(a.tipo, a.origen, a.origen_bloque) for a in nav.entrantes(a38)}
        assert [a.origen for a in nav.doctrina(a38)] == ["DGT:V9901-26", "DGT:V9902-12"]

    # Writable: migrated in place.
    with IndiceLance(ruta) as nuevo:
        assert nuevo._meta("esquema") == ESQUEMA_VERSION and nuevo.grafo_pendiente
        nav = NavegadorNorma(nuevo)
        a38 = nav.precepto(LIRPF, articulo="38")
        assert a38 is not None
        assert "a41bis" in {a.origen_bloque for a in nav.entrantes(a38)}
        assert not nuevo.grafo_pendiente
