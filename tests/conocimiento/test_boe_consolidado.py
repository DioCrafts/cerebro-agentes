"""La página consolidada del BOE (``act.php``) en el procesador: se trocea por artículos con lxml, sin Docling, y
da los mismos fragmentos que el XML por bloques de la misma ley.

Con la LIRPF y el RIRPF reales de ``tests/fixtures/boe_grafo`` (recortados: el artículo 7 de la LIRPF solo está
en la página y el 54 del RIRPF, derogado, solo en el XML).
"""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys

import pytest

pytest.importorskip("lxml")

from asistente.conocimiento.fragmento import FragmentoRecuperado  # noqa: E402
from asistente.conocimiento.processor import manifest as mf  # noqa: E402
from asistente.conocimiento.processor.document_loader import DocumentProcessor, descubrir_ficheros  # noqa: E402
from asistente.conocimiento.processor.strategies import (  # noqa: E402
    install_default_strategies,
    reset_registry,
    select_strategy,
)
from asistente.conocimiento.processor.strategies.boe import BoeConsolidadoStrategy, tiene_bloques  # noqa: E402
from asistente.conocimiento.processor.strategies.boe_bloques import BoeBloquesStrategy  # noqa: E402

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "boe_grafo"
LIRPF = "BOE-A-2006-20764"
RIRPF = "BOE-A-2007-6820"
#: Bloques que el recorte de las fixtures dejó en una sola de las dos copias.
SOLO_EN_LA_PAGINA = {LIRPF: {"a7"}, RIRPF: set()}
SOLO_EN_EL_XML = {LIRPF: set(), RIRPF: {"a54"}}


@pytest.fixture
def registro():
    reset_registry()
    install_default_strategies()
    yield
    reset_registry()


def _por_bloque(fragmentos: list[FragmentoRecuperado]) -> dict[str, list[FragmentoRecuperado]]:
    grupos: dict[str, list[FragmentoRecuperado]] = {}
    for f in fragmentos:
        grupos.setdefault(f.metadatos["bloque_id"], []).append(f)
    return grupos


@pytest.mark.parametrize("boe_id", [LIRPF, RIRPF])
def test_la_pagina_da_los_mismos_fragmentos_que_su_xml(boe_id: str) -> None:
    pagina = str(FIXTURES / f"{boe_id}.html")
    xml = str(FIXTURES / f"{boe_id}.boe.xml")
    de_la_pagina = _por_bloque(list(BoeConsolidadoStrategy().parse(pagina)))
    del_xml = _por_bloque(list(BoeBloquesStrategy().parse(xml)))

    assert set(de_la_pagina) - set(del_xml) == SOLO_EN_LA_PAGINA[boe_id]
    assert set(del_xml) - set(de_la_pagina) == SOLO_EN_EL_XML[boe_id]
    comunes = sorted(set(de_la_pagina) & set(del_xml))
    assert len(comunes) >= 3
    for bloque in comunes:
        h, x = de_la_pagina[bloque], del_xml[bloque]
        assert [f.metadatos["chunk_id"] for f in h] == [f.metadatos["chunk_id"] for f in x]
        assert [f.texto for f in h] == [f.texto for f in x]
        for fh, fx in zip(h, x, strict=True):
            assert fh.metadatos["source_file"] == pagina and fx.metadatos["source_file"] == xml
            assert fh.metadatos["_strategy_id"] == "boe-consolidado-html-v1"
            assert fx.metadatos["_strategy_id"] == "boe-bloques-v1"
            propios = {"source_file", "_strategy_id"}
            assert {k: v for k, v in fh.metadatos.items() if k not in propios} == {
                k: v for k, v in fx.metadatos.items() if k not in propios
            }


def test_los_ids_de_la_pagina_son_los_de_la_norma() -> None:
    fragmentos = list(BoeConsolidadoStrategy().parse(str(FIXTURES / f"{LIRPF}.html")))
    ids = [f.metadatos["chunk_id"] for f in fragmentos]
    assert len(set(ids)) == len(ids)
    assert all(i.startswith(f"{LIRPF}:") and i.count(":") == 3 for i in ids)
    a33 = next(f for f in fragmentos if f.metadatos["bloque_id"] == "a33")
    assert a33.texto.startswith("LIRPF · Artículo 33")
    assert a33.metadatos["source_url"] == f"https://www.boe.es/buscar/act.php?id={LIRPF}#a33"


def test_la_estrategia_no_importa_docling() -> None:
    """En un proceso limpio: importar la estrategia y trocear una página no carga ningún módulo de Docling."""
    codigo = (
        "import sys\n"
        "from asistente.conocimiento.processor.strategies.boe import BoeConsolidadoStrategy\n"
        f"assert BoeConsolidadoStrategy().parse({str(FIXTURES / f'{LIRPF}.html')!r})\n"
        "cargados = sorted(m for m in sys.modules if m == 'docling' or m.startswith(('docling.', 'docling_')))\n"
        "assert not cargados, cargados\n"
    )
    resultado = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, check=False)
    assert resultado.returncode == 0, resultado.stderr


def test_reclama_la_pagina_consolidada_y_nada_mas(tmp_path: Path, registro: None) -> None:
    estrategia = BoeConsolidadoStrategy()
    pagina = str(FIXTURES / f"{LIRPF}.html")
    assert estrategia.probe(pagina) and tiene_bloques(pagina)
    assert select_strategy(pagina).strategy_id == "boe-consolidado-html-v1"
    assert select_strategy(str(FIXTURES / f"{LIRPF}.boe.xml")).strategy_id == "boe-bloques-v1"

    # La disposición tal como salió en el diario (doc.php) lleva el mismo <title> pero no tiene bloques: Docling.
    diario = tmp_path / "BOE-A-2026-1234.html"
    diario.write_text(
        '<html><head><title>BOE-A-2026-1234 Real Decreto 1/2026</title></head><body><div id="textoxslt">'
        '<p class="parrafo">Artículo único.</p></div></body></html>',
        encoding="utf-8",
    )
    assert not estrategia.probe(str(diario))
    assert select_strategy(str(diario)).strategy_id == "default-docling-v1"

    otra = tmp_path / "otra.html"
    otra.write_text('<html><head><title>Otra</title></head><body><div class="bloque" id="a1"/></body></html>')
    assert not estrategia.probe(str(otra))
    assert not estrategia.probe(str(tmp_path / "no-existe.html"))


def test_una_tabla_enorme_se_trocea_por_filas(tmp_path: Path) -> None:
    """Las tablas de decenas de miles de filas (precios de vehículos) que atascaban a Docling: cada fila es un
    párrafo, ninguna se parte y ningún fragmento pasa de 800 caracteres de cuerpo."""
    filas = "".join(f"<tr><td>Marca {i}</td><td>Modelo {i}</td><td>{i * 7} euros</td></tr>" for i in range(20_000))
    pagina = tmp_path / "BOE-A-2099-7.html"
    pagina.write_text(
        '<html><head><title>BOE-A-2099-7 Orden de precios medios</title></head><body><div id="textoxslt">'
        '<div class="bloque" id="a1"><h5 class="articulo">Artículo 1. Objeto.</h5>'
        '<p class="parrafo">Se aprueban los precios del anexo.</p></div>'
        '<div class="bloque" id="an"><h5 class="articulo">Anexo. Precios medios.</h5>'
        f"<table><thead><tr><th>Marca</th><th>Modelo</th><th>Precio</th></tr></thead><tbody>{filas}</tbody></table>"
        "</div></div></body></html>",
        encoding="utf-8",
    )
    fragmentos = list(BoeConsolidadoStrategy().parse(str(pagina)))
    anexo = [f for f in fragmentos if f.metadatos["bloque_id"] == "an"]
    assert len(anexo) > 100
    assert len({f.metadatos["chunk_id"] for f in fragmentos}) == len(fragmentos)
    cuerpos = [f.texto.split("\n", 1)[1] for f in anexo]
    assert all(len(c) <= 800 for c in cuerpos)
    lineas = [linea for c in cuerpos for linea in c.split("\n")]
    assert lineas[0] == "Marca | Modelo | Precio" and lineas[-1] == "Marca 19999 | Modelo 19999 | 139993 euros"
    assert len(lineas) == 20_001


def test_si_estan_las_dos_copias_en_la_carpeta_solo_entra_el_xml(tmp_path: Path) -> None:
    for nombre in (f"{LIRPF}.html", f"{LIRPF}.json", f"{LIRPF}.boe.xml", f"{LIRPF}.boe.json", f"{RIRPF}.html"):
        if (FIXTURES / nombre).exists():
            shutil.copy(FIXTURES / nombre, tmp_path / nombre)
    assert [Path(f).name for f in descubrir_ficheros(tmp_path)] == [f"{LIRPF}.boe.xml", f"{RIRPF}.html"]


class _SinEmbeddings:
    def embed_documents(self, textos: list[str]) -> list[list[float]]:
        raise AssertionError("plan() no vectoriza")


@pytest.mark.parametrize("estrategia_anterior", ["default-docling-v1", "boe-consolidado-table-v1"])
def test_una_pagina_indexada_con_docling_se_reindexa(tmp_path: Path, registro: None, estrategia_anterior: str) -> None:
    """Migración: el manifiesto guarda qué estrategia indexó cada fichero. Una página que indexó Docling (o el
    troceador de tablas que había antes) cambia de dueña, así que el plan la vuelve a procesar y borra antes sus
    ids viejos, los de Docling."""
    corpus, salida = tmp_path / "corpus", tmp_path / "indice"
    corpus.mkdir()
    pagina = corpus / f"{LIRPF}.html"
    shutil.copy(FIXTURES / pagina.name, pagina)
    procesador = DocumentProcessor(
        embeddings=_SinEmbeddings(),  # ty: ignore[invalid-argument-type]
        content_dir=str(corpus),
        output_dir=str(salida),
        max_tokens=512,
        num_workers=1,
        incremental=True,
        embedder_model="test/embedder",
        embedder_dim=8,
    )
    sha, tamano = mf.compute_file_hash(pagina)
    ids_viejos = ["3f9a1c2b7d4e-0", "3f9a1c2b7d4e-1"]  # <sha256 de la ruta>[:12]-<n>
    mf.save_manifest(
        salida,
        mf.Manifest(
            pipeline_fingerprint=procesador.pipeline_fingerprint(),
            created_at="2026-11-01T00:00:00+00:00",
            updated_at="2026-11-01T00:00:00+00:00",
            files={
                pagina.name: mf.FileEntry(
                    sha256=sha,
                    size_bytes=tamano,
                    n_chunks=len(ids_viejos),
                    chunk_ids=ids_viejos,
                    ingested_at="2026-11-01T00:00:00+00:00",
                    strategy_id=estrategia_anterior,
                )
            },
        ),
    )
    a_procesar, a_borrar, diff, _huella = procesador.plan()
    assert diff is not None and diff.modified == [str(pagina)]
    assert a_procesar == [str(pagina)] and a_borrar == ids_viejos
