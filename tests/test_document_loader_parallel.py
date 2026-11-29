"""Parallelism contract for the Docling-backed `DocumentProcessor`.

The single-core CPU bottleneck we measured on a 10-core M-series box (Python
holding the GIL through Docling's HTML pipeline) only goes away when each
worker runs in its own interpreter. These tests pin the seams:

- `num_workers=1` (or a single file) runs in-process, file by file, through
  the same strategy seam as the pool.
- The CLI surfaces `--num-workers` and threads it down into the processor.

We don't actually spawn worker processes here: that would need a real Docling
runtime. The worker entry point is exercised by calling `_process_one_file`
directly with a stubbed chunker.
"""

from __future__ import annotations

from click.testing import CliRunner
import pytest

from asistente.conocimiento.fragmento import FragmentoRecuperado
from asistente.conocimiento.processor.document_loader import DocumentProcessor
from asistente.plataforma.cli import processor as cli_module


class _NoOpEmbeddings:
    def embed_documents(self, texts):
        return [[0.0] for _ in texts]

    def embed_query(self, text):
        return [0.0]


def _processor(num_workers: int = 1, max_tokens: int | None = 512) -> DocumentProcessor:
    return DocumentProcessor(
        embeddings=_NoOpEmbeddings(),
        content_dir=".",
        output_dir=".",
        max_tokens=max_tokens,
        num_workers=num_workers,
    )


# --------------------------------------------------------------------------- #
# Worker entry point (no actual multiprocessing — call directly)
# --------------------------------------------------------------------------- #


def test_process_one_file_uses_per_worker_chunker(monkeypatch: pytest.MonkeyPatch) -> None:
    """`_process_one_file` must reuse the pre-built `_WORKER_CHUNKER` (set by
    `_init_worker`) instead of building one per call. Otherwise the tokenizer
    is loaded on every file — that's the original sequential bottleneck
    reappearing inside each pool task.
    """
    from asistente.conocimiento.processor import document_loader as dl

    captured: dict = {"chunked": []}

    class _Chunker:
        def chunk(self, dl_doc):
            captured["chunked"].append(dl_doc)
            return []

    class _Converter:
        def convert(self, *, source):
            captured["file_path"] = source
            return type("R", (), {"document": f"doc:{source}"})()

    sentinel_chunker = _Chunker()
    monkeypatch.setattr(dl, "_WORKER_CHUNKER", sentinel_chunker)
    monkeypatch.setattr(dl, "_docling_converter", _Converter)
    fp, chunks = dl._process_one_file("/tmp/some.html")
    assert fp == "/tmp/some.html"
    assert chunks == []
    assert captured["chunked"] == ["doc:/tmp/some.html"], "must reuse the per-process chunker"
    assert captured["file_path"] == "/tmp/some.html"


def test_iter_docling_chunks_keeps_the_indexed_shape() -> None:
    """Text = ``contextualize(chunk)``; metadata = ``source`` + ``dl_meta``: the shape the chunk ids and the
    metadata of an existing index depend on."""
    from asistente.conocimiento.processor import document_loader as dl

    class _Meta:
        def __init__(self, n):
            self.n = n

        def export_json_dict(self):
            return {"headings": [f"Artículo {self.n}"], "origin": {"filename": "ley.html"}}

    class _Chunk:
        def __init__(self, n):
            self.meta = _Meta(n)
            self.text = f"texto {n}"

    class _Chunker:
        def chunk(self, dl_doc):
            return [_Chunk(1), _Chunk(2)]

        def contextualize(self, *, chunk):
            return f"Artículo {chunk.meta.n}\n{chunk.text}"

    class _Converter:
        def convert(self, *, source):
            return type("R", (), {"document": source})()

    docs = list(dl.iter_docling_chunks(["/c/ley.html"], _Chunker(), _Converter()))
    assert [d.texto for d in docs] == ["Artículo 1\ntexto 1", "Artículo 2\ntexto 2"]
    assert docs[0].metadatos == {
        "source": "/c/ley.html",
        "dl_meta": {"headings": ["Artículo 1"], "origin": {"filename": "ley.html"}},
    }


def test_init_worker_configures_logging(monkeypatch: pytest.MonkeyPatch) -> None:
    """`configure_logging` MUST run inside the worker; otherwise the
    `Finished converting document X` lines stay invisible — that's exactly
    the visibility regression we just fixed.

    `_init_worker` builds the chunker from an explicit `HuggingFaceTokenizer`
    (Docling >= 2.50 cannot auto-detect `max_tokens` for the local MLX model),
    so both Docling seams are stubbed: the real tokenizer would try to load the
    embedder from disk or from the HuggingFace Hub.
    """
    from asistente.conocimiento.processor import document_loader as dl

    calls: dict = {"configure_logging": 0, "chunker_built": 0, "tokenizer_built": 0}

    class _FakeTokenizer:
        @classmethod
        def from_pretrained(cls, **kw):
            calls["tokenizer_built"] += 1
            calls["tokenizer_kwargs"] = kw
            return cls()

    class _FakeChunker:
        def __init__(self, **kw):
            calls["chunker_built"] += 1
            calls["chunker_kwargs"] = kw

    def fake_configure_logging() -> None:
        calls["configure_logging"] += 1

    modules = __import__("sys").modules
    monkeypatch.setitem(modules, "docling.chunking", type("M", (), {"HybridChunker": _FakeChunker}))
    monkeypatch.setitem(
        modules,
        "docling_core.transforms.chunker.tokenizer.huggingface",
        type("M", (), {"HuggingFaceTokenizer": _FakeTokenizer}),
    )
    monkeypatch.setattr(
        __import__("asistente.plataforma.utils", fromlist=["configure_logging"]),
        "configure_logging",
        fake_configure_logging,
    )
    monkeypatch.setattr(dl, "_WORKER_CHUNKER", None)
    # The function imports `from asistente import settings`; replace at the
    # package level so the worker picks our stub.
    monkeypatch.setattr("asistente.plataforma.settings.EMBEDDING_MODEL", "stub/embedder", raising=False)

    dl._init_worker(512)
    assert calls["configure_logging"] == 1
    assert calls["tokenizer_built"] == 1
    assert calls["tokenizer_kwargs"] == {"model_name": "stub/embedder", "max_tokens": 512}
    assert calls["chunker_built"] == 1
    assert isinstance(calls["chunker_kwargs"]["tokenizer"], _FakeTokenizer)
    assert dl._WORKER_CHUNKER is not None

    # An unset --max-tokens falls back to the budget the index fingerprint assumes.
    dl._init_worker(None)
    assert calls["tokenizer_kwargs"]["max_tokens"] == 512


# --------------------------------------------------------------------------- #
# Streaming routing
# --------------------------------------------------------------------------- #


def _drain(proc: DocumentProcessor) -> None:
    for _ in proc._iter_chunks_streaming(proc.discover_files()):
        pass


def test_num_workers_1_runs_in_process(monkeypatch: pytest.MonkeyPatch) -> None:
    """With ``num_workers=1`` no multiprocessing pool is spawned: ``_process_one_file`` is called per file
    directly, so the strategy registry dispatches the same way it does in the pool."""
    proc = _processor(num_workers=1)
    monkeypatch.setattr(proc, "discover_files", lambda: ["/tmp/a.html", "/tmp/b.html"])

    from asistente.conocimiento.processor import document_loader as dl

    process_calls: list[str] = []

    def fake_process(file_path):
        process_calls.append(file_path)
        return (file_path, [FragmentoRecuperado(texto="x", metadatos={})])

    monkeypatch.setattr(dl, "_process_one_file", fake_process)
    # Make _init_worker a no-op so the test doesn't try to load Docling.
    monkeypatch.setattr(dl, "_init_worker", lambda max_tokens: None)

    _drain(proc)

    assert process_calls == ["/tmp/a.html", "/tmp/b.html"]


def test_num_workers_gt1_spawns_the_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    """With several workers and several files the loader opens one spawn pool over the whole list."""
    proc = _processor(num_workers=4)
    monkeypatch.setattr(proc, "discover_files", lambda: [f"/tmp/{i}.html" for i in range(8)])

    from asistente.conocimiento.processor import document_loader as dl

    pools: list[dict] = []

    class _Pool:
        def __init__(self, processes, initializer, initargs):
            pools.append({"processes": processes, "initargs": initargs})

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def imap_unordered(self, func, files, chunksize):
            return ((f, []) for f in files)

    class _Ctx:
        Pool = _Pool

    monkeypatch.setattr(dl.mp, "get_context", lambda method: _Ctx())
    monkeypatch.setattr(dl, "_process_one_file", lambda f: pytest.fail("the pool path must not run in-process"))

    _drain(proc)

    assert pools == [{"processes": 4, "initargs": (512,)}]


def test_single_file_skips_pool_even_with_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pool overhead isn't worth it for a single file: it runs in-process regardless of ``num_workers``, still
    through the strategy registry via ``_process_one_file``."""
    proc = _processor(num_workers=8)
    monkeypatch.setattr(proc, "discover_files", lambda: ["/tmp/only.html"])

    from asistente.conocimiento.processor import document_loader as dl

    process_calls: list[str] = []

    def fake_process(file_path):
        process_calls.append(file_path)
        return (file_path, [FragmentoRecuperado(texto="x", metadatos={})])

    monkeypatch.setattr(dl, "_process_one_file", fake_process)
    monkeypatch.setattr(dl, "_init_worker", lambda max_tokens: None)

    _drain(proc)

    assert process_calls == ["/tmp/only.html"]


def test_num_workers_floor_is_one() -> None:
    proc = _processor(num_workers=0)
    assert proc.num_workers == 1


# --------------------------------------------------------------------------- #
# CLI option
# --------------------------------------------------------------------------- #


def test_cli_threads_num_workers_into_build_index(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    captured: dict = {}

    def fake_build_index(args):
        captured.update(args)

    monkeypatch.setattr(cli_module, "build_index", fake_build_index)
    content_dir = tmp_path / "html"
    content_dir.mkdir()
    output_dir = tmp_path / "indice"

    runner = CliRunner()
    result = runner.invoke(
        cli_module.cli,
        [
            "--content-dir",
            str(content_dir),
            "--output-dir",
            str(output_dir),
            "--max-tokens",
            "512",
            "--num-workers",
            "8",
            "--overwrite-output",
        ],
    )
    assert result.exit_code == 0, result.output
    assert captured.get("num_workers") == 8
    assert captured.get("max_tokens") == 512


def test_cli_num_workers_default_targets_mac_perf_cores(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """Default `--num-workers` is 11 — tuned for Mac M-series (10 perf cores +
    1 extra to absorb stalls on giant BOE consolidados). Bumping the default
    matters because every CLI invocation that omits the flag was running
    single-process before; now it runs on the whole performance core pool
    automatically. If this default ever drops, ingest wall time grows ~10x."""
    captured: dict = {}
    monkeypatch.setattr(cli_module, "build_index", lambda args: captured.update(args))
    content_dir = tmp_path / "html"
    content_dir.mkdir()
    output_dir = tmp_path / "indice"
    runner = CliRunner()
    result = runner.invoke(
        cli_module.cli,
        [
            "--content-dir",
            str(content_dir),
            "--output-dir",
            str(output_dir),
            "--overwrite-output",
        ],
    )
    assert result.exit_code == 0, result.output
    assert captured.get("num_workers") == 11
