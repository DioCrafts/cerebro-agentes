"""Un corpus diminuto para el grafo de la norma: la LIRPF y el RIRPF reales del BOE (por bloques y como página
consolidada, recortados) y doctrina inventada con números que no existen (V99xx), en la forma en que la DGT y el
TEAC escriben.
"""

from __future__ import annotations

from pathlib import Path
import shutil

from asistente.conocimiento.boe.cargar import cargar_norma
from asistente.conocimiento.fragmento import FragmentoRecuperado
from asistente.conocimiento.indice.ingesta import EscritorSqlite
from asistente.conocimiento.processor.strategies.boe_bloques import fragmentos_de
from tests.conocimiento.test_indice_articulos import EmbeddingsDePrueba

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "boe_grafo"
LIRPF = "BOE-A-2006-20764"
RIRPF = "BOE-A-2007-6820"


def _consulta(numero: str, fecha: str, trozos: list[str]) -> list[FragmentoRecuperado]:
    fuente = f"dgt-vinculantes/{fecha[:4]}/{numero}.html"
    return [
        FragmentoRecuperado(
            texto=texto,
            metadatos={
                "chunk_id": f"{numero}:{i}",
                "source_file": fuente,
                "source_url": f"https://petete.tributos.hacienda.gob.es/consultas/?num_consulta={numero}",
                "source_authority": "DGT",
                "num_consulta": numero,
                "fecha": fecha,
                "title": f"Consulta vinculante {numero}",
            },
        )
        for i, texto in enumerate(trozos)
    ]


DOCTRINA: list[FragmentoRecuperado] = [
    *_consulta(
        "V9901-26",
        "2026-03-10",
        [
            "V9901-26\nSG de Impuestos sobre las Personas Físicas\n10/03/2026\n"
            "LIRPF, Ley 35/2006 arts. 38-1. RIRPF, RD 439/2007 arts. 41, 41 bis.\n"
            "Exención por reinversión en vivienda habitual cuando la nueva vivienda se adquiere antes de vender.",
            "La exención del artículo 38.1 de la Ley del Impuesto exige reinvertir el importe obtenido en el plazo "
            "de dos años que fija el artículo 41 del Reglamento del Impuesto, y la vivienda debe ser habitual en el "
            "sentido del artículo 41 bis del RIRPF.",
        ],
    ),
    *_consulta(
        "V9902-12",
        "2012-05-02",
        [
            "V9902-12\nSG de Impuestos sobre las Personas Físicas\n02/05/2012\n"
            "Ley 35/2006, de 28 de noviembre, del Impuesto sobre la Renta de las Personas Físicas, artículo 38.\n"
            "Reinversión parcial del importe obtenido en la venta de la vivienda habitual.",
        ],
    ),
    FragmentoRecuperado(
        texto=(
            "Resolución del TEAC 00/09901/2024. Criterio: la ganancia de la transmisión de la vivienda habitual "
            "por mayores de 65 años está exenta conforme al artículo 33.4.b) de la LIRPF."
        ),
        metadatos={
            "chunk_id": "teac-09901-2024:0",
            "source_file": "teac/00_09901_2024.html",
            "source_authority": "TEAC",
            "numero_resolucion": "00/09901/2024",
            "fecha": "2024-09-20",
            "title": "Resolución TEAC 00/09901/2024",
        },
    ),
]


def copiar_fixtures(destino: Path) -> Path:
    shutil.copytree(FIXTURES, destino, ignore=shutil.ignore_patterns("README.md"))
    return destino


def indexar(escritor: EscritorSqlite, fuente: Path) -> None:
    docs = fragmentos_de(cargar_norma(fuente), str(fuente))
    # The page and the blocks of one law yield the same fragment ids: a corpus keeps one of them per folder.
    sufijo = ":html" if fuente.suffix == ".html" else ""
    escritor.add_documents(docs, ids=[d.metadatos["chunk_id"] + sufijo for d in docs])


def corpus_completo(tmp_path: Path, *, con_html: bool = True, con_doctrina: bool = True) -> EscritorSqlite:
    """El índice de la LIRPF y el RIRPF (XML y, si se pide, también sus páginas) y de la doctrina de prueba."""
    carpeta = copiar_fixtures(tmp_path / "corpus")
    escritor = EscritorSqlite(tmp_path / "indice", EmbeddingsDePrueba())
    for boe in (LIRPF, RIRPF):
        indexar(escritor, carpeta / f"{boe}.boe.xml")
    if con_html:
        for boe in (LIRPF, RIRPF):
            indexar(escritor, carpeta / f"{boe}.html")
    if con_doctrina:
        escritor.add_documents(DOCTRINA, ids=[d.metadatos["chunk_id"] for d in DOCTRINA])
    return escritor
