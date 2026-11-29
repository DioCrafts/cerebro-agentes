"""Docling ingestion: metadata mapping, file discovery and chunk loading.

The loader carries no fiscal-domain inference anymore; these tests pin the
mapping from Docling's native chunk metadata (heading hierarchy, source,
page number) onto the citation-facing keys the grounding gate reads.
"""

from __future__ import annotations

from pathlib import Path

from asistente.conocimiento.fragmento import FragmentoRecuperado
from asistente.conocimiento.processor.document_loader import (
    SUPPORTED_SUFFIXES,
    DocumentProcessor,
    docling_chunk_metadata,
)


class _DummyEmbeddings:
    def embed_documents(self, texts):
        return [[0.0] * 3 for _ in texts]

    def embed_query(self, text):
        return [0.0] * 3


def _processor(content_dir: str = ".") -> DocumentProcessor:
    return DocumentProcessor(embeddings=_DummyEmbeddings(), content_dir=content_dir, output_dir=".")


def test_docling_metadata_maps_headings_source_and_page() -> None:
    chunk = FragmentoRecuperado(
        texto="Artículo 96. Obligación de declarar...",
        metadatos={
            "source": "/data/boe/BOE-A-2006-20764.pdf",
            "dl_meta": {
                "headings": ["Título III", "Artículo 96"],
                "origin": {"filename": "BOE-A-2006-20764.pdf"},
                "doc_items": [{"prov": [{"page_no": 12}]}],
            },
        },
    )
    meta = docling_chunk_metadata(chunk)
    assert meta["title"] == "Título III — Artículo 96"
    assert meta["section"] == "Título III — Artículo 96"
    assert meta["source_url"] == "/data/boe/BOE-A-2006-20764.pdf"
    assert meta["page_no"] == 12


def test_docling_metadata_falls_back_to_filename_without_headings() -> None:
    chunk = FragmentoRecuperado(
        texto="texto",
        metadatos={"source": "", "dl_meta": {"origin": {"filename": "manual-renta.pdf"}}},
    )
    meta = docling_chunk_metadata(chunk)
    assert meta["title"] == "manual-renta.pdf"
    assert meta["source_url"] == "manual-renta.pdf"
    assert meta["section"] == "general"
    assert "page_no" not in meta


def test_docling_metadata_always_has_title_and_locator_keys() -> None:
    # title + locator must always be present so the grounding gate can decide
    # citability deterministically, even on a degenerate empty chunk.
    meta = docling_chunk_metadata(FragmentoRecuperado(texto="x", metadatos={}))
    assert meta["title"] == "sin_titulo"
    assert meta["source_url"] == ""
    assert meta["section"] == "general"


def test_discover_files_selects_supported_types(tmp_path: Path) -> None:
    (tmp_path / "a.html").write_text("<html></html>", encoding="utf-8")
    (tmp_path / "b.pdf").write_bytes(b"%PDF-1.7")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "c.htm").write_text("x", encoding="utf-8")
    (tmp_path / "ignore.txt").write_text("x", encoding="utf-8")
    (tmp_path / "ignore.png").write_bytes(b"\x89PNG")

    names = sorted(Path(f).name for f in _processor(str(tmp_path)).discover_files())
    assert names == ["a.html", "b.pdf", "c.htm"]
    assert {Path(n).suffix for n in names} <= set(SUPPORTED_SUFFIXES)


def _chunks(processor: DocumentProcessor) -> list[FragmentoRecuperado]:
    """Every chunk the streaming loader yields for the files the processor discovers."""
    return [c for _, chunks in processor._iter_chunks_streaming(processor.discover_files()) for c in chunks]


def test_streaming_maps_loader_output(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / "doc.pdf").write_bytes(b"%PDF-1.7 fake")

    class _FakeLoader:
        def load(self):
            return [
                FragmentoRecuperado(
                    texto="Tipo de IVA general 21%.",
                    # The real Docling output always carries ``origin.filename``.
                    metadatos={
                        "source": str(tmp_path / "doc.pdf"),
                        "dl_meta": {
                            "headings": ["IVA"],
                            "origin": {"filename": "doc.pdf"},
                        },
                    },
                )
            ]

    processor = _processor(str(tmp_path))
    # The sequential path dispatches through the strategy registry +
    # ``_docling_parse_paths``. We stub the inner Docling call but keep
    # the surrounding ``docling_chunk_metadata`` flattening logic — that
    # is the contract this test pins (raw ``dl_meta`` → flat ``title`` /
    # ``source_url`` / ``section`` fields).
    from asistente.conocimiento.processor import document_loader as dl

    def fake_parse_paths(paths):
        raw = _FakeLoader().load()
        return [FragmentoRecuperado(texto=c.texto, metadatos=dl.docling_chunk_metadata(c)) for c in raw]

    monkeypatch.setattr(dl, "_docling_parse_paths", fake_parse_paths)
    monkeypatch.setattr(dl, "_init_worker", lambda max_tokens: None)

    chunks = _chunks(processor)
    assert len(chunks) == 1
    assert chunks[0].metadatos["title"] == "IVA"
    assert chunks[0].metadatos["source_url"].endswith("doc.pdf")
    assert chunks[0].texto.startswith("Tipo de IVA")


def test_streaming_is_empty_when_no_files(tmp_path: Path) -> None:
    assert _chunks(_processor(str(tmp_path))) == []


def test_sin_banner_boe_quita_la_cabecera_del_boe_de_titulos_y_texto():
    from asistente.conocimiento.fragmento import FragmentoRecuperado
    from asistente.conocimiento.processor.document_loader import docling_chunk_metadata, sin_banner_boe

    banner = [
        "Agencia Estatal Boletín Oficial del Estado",
        "Legislación consolidada Este texto consolidado es de carácter informativo y no tiene valor jurídico.",
        "Texto consolidado : «Última actualización, publicada el 18/11/2026»",
    ]
    titulos = banner + ["Pagos a cuenta", "Artículo 101. Importe de los pagos a cuenta."]
    texto = "\n".join(titulos) + "\nNo obstante, en los términos que reglamentariamente se establezcan..."
    limpio = sin_banner_boe(FragmentoRecuperado(texto=texto, metadatos={"dl_meta": {"headings": titulos}}))
    assert limpio.texto.startswith("Pagos a cuenta\nArtículo 101.")
    assert docling_chunk_metadata(limpio)["section"] == "Pagos a cuenta — Artículo 101. Importe de los pagos a cuenta."
    otro = FragmentoRecuperado(texto="Renta 2025\nTexto", metadatos={"dl_meta": {"headings": ["Renta 2025"]}})
    assert sin_banner_boe(otro) is otro
