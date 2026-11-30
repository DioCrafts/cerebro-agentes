"""Unit tests for the multi-backend embedder factory (``asistente.conocimiento.llm.embeddings``).

The MLX embedder (Apple Silicon only) was replaced in 9ad53ba by a cross-platform factory: FastEmbed/ONNX, a TEI
HTTP endpoint, Gemini and a deterministic SimHash projection. The heavy backends are stubbed (a fake
``fastembed`` module in ``sys.modules``, a fake ``urlopen`` for TEI) so the factory's wiring is testable on any
machine without model weights or network.
"""

from __future__ import annotations

import io
import json
import math
import sys
import types
from typing import Any

import pytest

from asistente.conocimiento.llm import embeddings as factory


@pytest.fixture(autouse=True)
def cache_vacia(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test builds its own embedders (the factory keeps one per process and configuration)."""
    monkeypatch.setattr(factory, "_CACHE", {})
    monkeypatch.setattr(factory.settings, "EMBEDDING_TEI_URL", "")


class _FakeTextEmbedding:
    """Stand-in for ``fastembed.TextEmbedding``: records what the factory passed and what it embedded."""

    instancias: list[_FakeTextEmbedding] = []

    def __init__(self, *, model_name: str, max_length: int) -> None:
        self.model_name = model_name
        self.max_length = max_length
        self.passages: list[dict[str, Any]] = []
        self.queries: list[str] = []
        _FakeTextEmbedding.instancias.append(self)

    def query_embed(self, text: str):
        self.queries.append(text)
        yield [3.0, 4.0, 0.0, 0.0]

    def passage_embed(self, texts: list[str], *, batch_size: int):
        self.passages.append({"texts": list(texts), "batch_size": batch_size})
        for _ in texts:
            yield [1.0, 1.0, 1.0, 1.0]


def _instalar_fastembed(monkeypatch: pytest.MonkeyPatch) -> type[_FakeTextEmbedding]:
    _FakeTextEmbedding.instancias = []
    mod = types.ModuleType("fastembed")
    mod.TextEmbedding = _FakeTextEmbedding  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "fastembed", mod)
    return _FakeTextEmbedding


def _sin_fastembed(monkeypatch: pytest.MonkeyPatch) -> None:
    # ``None`` in sys.modules makes ``from fastembed import …`` raise ImportError.
    monkeypatch.setitem(sys.modules, "fastembed", None)


def _norma(vec: list[float]) -> float:
    return math.sqrt(sum(v * v for v in vec))


def test_factory_returns_the_fastembed_embedder(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _instalar_fastembed(monkeypatch)
    monkeypatch.setattr(factory.settings, "EMBEDDING_MODEL", "BAAI/bge-m3")
    monkeypatch.setattr(factory.settings, "EMBEDDING_MAX_SEQ_LENGTH", 256)

    emb = factory.create_embeddings(backend="fastembed")

    assert isinstance(emb, factory.FastEmbedEmbeddings)
    assert isinstance(emb, factory.Embedder)
    (modelo,) = fake.instancias
    assert (modelo.model_name, modelo.max_length) == ("BAAI/bge-m3", 256)
    assert emb.dimension == 4  # probed from the model


def test_embed_documents_passes_through_the_batch_size_and_normalizes(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _instalar_fastembed(monkeypatch)
    monkeypatch.setattr(factory.settings, "EMBEDDING_BATCH_SIZE", 8)

    emb = factory.create_embeddings(backend="fastembed")
    vecs = emb.embed_documents(["foo", "bar"])

    assert len(vecs) == 2 and len(vecs[0]) == 4
    assert all(math.isclose(_norma(v), 1.0) for v in vecs)
    # Documents go through ``passage_embed`` (no query instruction) with the configured batch size.
    assert fake.instancias[0].passages == [{"texts": ["foo", "bar"], "batch_size": 8}]


def test_embed_query_uses_the_query_path(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _instalar_fastembed(monkeypatch)

    vec = factory.create_embeddings(backend="fastembed").embed_query("¿es deducible el coche?")

    assert vec == pytest.approx([0.6, 0.8, 0.0, 0.0])
    assert fake.instancias[0].queries[-1] == "¿es deducible el coche?"


def test_embed_documents_empty_list_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """No texts → no work, no model call."""
    fake = _instalar_fastembed(monkeypatch)
    emb = factory.create_embeddings(backend="fastembed")
    assert emb.embed_documents([]) == []
    assert fake.instancias[0].passages == []


def test_auto_falls_back_to_the_projection_without_fastembed(monkeypatch: pytest.MonkeyPatch) -> None:
    _sin_fastembed(monkeypatch)
    monkeypatch.setattr(factory.settings, "EMBEDDING_DIMENSION", 64)

    emb = factory.create_embeddings(backend="auto")

    assert isinstance(emb, factory.SimHashProjectionEmbeddings) and emb.dimension == 64
    assert len(emb.embed_query("¿deducción?")) == 64


def test_the_projection_is_deterministic_normalized_and_close_for_related_texts() -> None:
    emb = factory.create_embeddings(backend="simhash")
    assert isinstance(emb, factory.SimHashProjectionEmbeddings)
    a, b = emb.embed_documents(["deducción por vivienda habitual", "deducción por vivienda habitual"])
    assert a == b and math.isclose(_norma(a), 1.0)
    cerca = emb.embed_query("deducciones de la vivienda habitual")
    lejos = emb.embed_query("tarifa de la luz con discriminación horaria")
    coseno = lambda x, y: sum(p * q for p, q in zip(x, y, strict=True))  # noqa: E731
    assert coseno(a, cerca) > coseno(a, lejos)


def test_tei_needs_its_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """Loud failure when the TEI backend is chosen without an endpoint."""
    with pytest.raises(ValueError, match="EMBEDDING_TEI_URL"):
        factory.create_embeddings(backend="tei")


class _FakeUrlopen:
    """Records the TEI requests and answers one 2-dim vector per input."""

    def __init__(self) -> None:
        self.cuerpos: list[dict[str, Any]] = []
        self.urls: list[str] = []

    def __call__(self, req, timeout):
        cuerpo = json.loads(req.data.decode("utf-8"))
        self.cuerpos.append(cuerpo)
        self.urls.append(req.full_url)
        return io.BytesIO(json.dumps([[3.0, 4.0]] * len(cuerpo["inputs"])).encode("utf-8"))


def test_tei_batches_respect_the_batch_size(monkeypatch: pytest.MonkeyPatch) -> None:
    """5 inputs / batch_size=2 → 3 requests of sizes [2, 2, 1]; ``auto`` picks TEI when its URL is set."""
    fake = _FakeUrlopen()
    monkeypatch.setattr(factory.urllib.request, "urlopen", fake)
    monkeypatch.setattr(factory.settings, "EMBEDDING_TEI_URL", "http://tei.test:8080/")
    monkeypatch.setattr(factory.settings, "EMBEDDING_BATCH_SIZE", 2)

    emb = factory.create_embeddings(backend="auto")
    vecs = emb.embed_documents(["a", "b", "c", "d", "e"])

    assert isinstance(emb, factory.TEIEmbeddings)
    assert len(vecs) == 5 and vecs[0] == pytest.approx([0.6, 0.8]) and emb.dimension == 2
    assert [len(c["inputs"]) for c in fake.cuerpos] == [2, 2, 1]
    assert set(fake.urls) == {"http://tei.test:8080/embed"}


def test_model_override_argument(monkeypatch: pytest.MonkeyPatch) -> None:
    """The factory's ``model=`` arg overrides settings.EMBEDDING_MODEL."""
    fake = _instalar_fastembed(monkeypatch)
    monkeypatch.setattr(factory.settings, "EMBEDDING_MODEL", "otro/modelo")

    factory.create_embeddings(model="BAAI/bge-small", backend="fastembed")

    assert fake.instancias[0].model_name == "BAAI/bge-small"


def test_one_embedder_per_process_and_model(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _instalar_fastembed(monkeypatch)
    assert factory.create_embeddings(backend="fastembed") is factory.create_embeddings(backend="fastembed")
    assert len(fake.instancias) == 1
    otro = factory.create_embeddings(model="otro/modelo", backend="fastembed")
    assert otro is not factory.create_embeddings(backend="fastembed") and len(fake.instancias) == 2
