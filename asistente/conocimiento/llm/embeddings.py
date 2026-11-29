"""Lock-free, cross-platform multi-backend Embedder (`conocimiento/llm/embeddings.py`).

Provides a concurrent, lock-free `Embedder` supporting Linux (x86_64 / aarch64) and macOS:

1. **TEI HTTP (`TEIEmbeddings`)**: HuggingFace Text Embeddings Inference endpoint
   (`EMBEDDING_TEI_URL`), stateless and massively concurrent over HTTP.
2. **FastEmbed / ONNX Runtime (`FastEmbedEmbeddings`)**: Multi-threaded C++ ONNX Runtime
   execution (`fastembed.TextEmbedding`) releasing the GIL with zero Python lock contention.
3. **Gemini Embeddings (`GeminiEmbeddings`)**: Server-side `google-genai` client using
   `gemini-embedding-2` with `User-Agent: aistudio-build`.
4. **Deterministic Multi-Scale Projection (`SimHashProjectionEmbeddings`)**: Zero-weight,
   lock-free, L2-normalized stem + word + character 3/4-gram signed feature hashing
   embedder (`dimension=256` default) so local unit/integration tests, offline CI, and
   `CatalogoSkills` / `GrafoMemoriaBitemporal` share a single coherent vector space
   even when external GB-scale model weights are not downloaded.
"""

from __future__ import annotations

from collections.abc import Sequence
import hashlib
import json
import logging
import math
import os
import re
import threading
import unicodedata
import urllib.request
from typing import Any, Protocol, runtime_checkable

from asistente.conocimiento.indice.lexico import lematizar
from asistente.plataforma import settings

logger = logging.getLogger(__name__)

_WORD_RE = re.compile(r"[a-z0-9ñ]{2,}")


@runtime_checkable
class Embedder(Protocol):
    """Thread-safe, lock-free contract shared by corpus indexing, Tool-RAG, and memory."""

    dimension: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


def _normalizar_l2(vec: Sequence[float]) -> list[float]:
    norma = math.sqrt(sum(v * v for v in vec))
    if norma <= 1e-12:
        return [0.0 for _ in vec]
    inv = 1.0 / norma
    return [v * inv for v in vec]


def _texto_limpio(texto: str) -> str:
    decomposed = unicodedata.normalize("NFKD", texto or "")
    sin_tildes = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(sin_tildes.lower().split())


class SimHashProjectionEmbeddings:
    """Lock-free, L2-normalized multi-scale signed feature projection embedder.

    Combines Spanish morphological roots (`lematizar`), normalized word unigrams/bigrams,
    and character 4-grams with 2-universal Blake2b signed projections. Completely stateless:
    100+ subagent threads call `embed_query` / `embed_documents` in parallel with zero locks.
    """

    def __init__(self, *, dimension: int = 256) -> None:
        self.dimension = max(32, int(dimension))

    def _vectorizar_uno(self, texto: str, *, es_consulta: bool = False) -> list[float]:
        acum = [0.0] * self.dimension
        limpio = _texto_limpio(texto)
        if not limpio:
            acum[0] = 1.0
            return acum

        palabras = _WORD_RE.findall(limpio)
        raices = _WORD_RE.findall(lematizar(texto))

        rasgos: list[tuple[str, float]] = []
        for r in raices:
            rasgos.append((f"r:{r}", 2.2))
        for p in palabras:
            rasgos.append((f"w:{p}", 1.5))
        for i in range(len(raices) - 1):
            rasgos.append((f"bg:{raices[i]}_{raices[i + 1]}", 1.8))
        compacto = "".join(palabras)[:600]
        for i in range(0, max(0, len(compacto) - 3)):
            rasgos.append((f"c4:{compacto[i : i + 4]}", 0.35))

        for clave, peso in rasgos:
            digest = hashlib.blake2b(clave.encode("utf-8"), digest_size=8).digest()
            h = int.from_bytes(digest, "little")
            idx1 = h % self.dimension
            signo1 = 1.0 if ((h >> 32) & 1) == 0 else -1.0
            idx2 = ((h >> 16) ^ (h >> 40)) % self.dimension
            signo2 = 1.0 if ((h >> 48) & 1) == 0 else -1.0
            acum[idx1] += signo1 * peso
            acum[idx2] += signo2 * (peso * 0.5)

        return _normalizar_l2(acum)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vectorizar_uno(t, es_consulta=False) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vectorizar_uno(text, es_consulta=True)


class FastEmbedEmbeddings:
    """Lock-free ONNX Runtime / FastEmbed backend running natively on Linux & macOS."""

    def __init__(self, *, model_name: str, batch_size: int = 32, max_seq_length: int = 512) -> None:
        from fastembed import TextEmbedding  # type: ignore[import-not-found]

        self._model = TextEmbedding(model_name=model_name, max_length=max_seq_length)
        self._batch_size = max(1, int(batch_size))
        probe = list(self._model.query_embed("prueba"))[0]
        self.dimension = len(probe)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectores = self._model.passage_embed(texts, batch_size=self._batch_size)
        return [_normalizar_l2([float(x) for x in v]) for v in vectores]

    def embed_query(self, text: str) -> list[float]:
        vec = next(iter(self._model.query_embed(text or " ")))
        return _normalizar_l2([float(x) for x in vec])


class TEIEmbeddings:
    """Stateless, lock-free client for HuggingFace Text Embeddings Inference (`/embed`)."""

    def __init__(self, *, base_url: str, batch_size: int = 32, timeout_s: float = 15.0) -> None:
        self._endpoint = f"{base_url.rstrip('/')}/embed"
        self._batch_size = max(1, int(batch_size))
        self._timeout_s = timeout_s
        self.dimension = 0

    def _post_batch(self, batch: list[str]) -> list[list[float]]:
        cuerpo = json.dumps({"inputs": batch, "truncate": True, "normalize": True}).encode("utf-8")
        req = urllib.request.Request(
            self._endpoint,
            data=cuerpo,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self._timeout_s) as resp:
            datos = json.loads(resp.read().decode("utf-8"))
        vectores = [_normalizar_l2([float(x) for x in fila]) for fila in datos]
        if vectores and not self.dimension:
            self.dimension = len(vectores[0])
        return vectores

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        salida: list[list[float]] = []
        for i in range(0, len(texts), self._batch_size):
            salida.extend(self._post_batch(texts[i : i + self._batch_size]))
        return salida

    def embed_query(self, text: str) -> list[float]:
        return self._post_batch([text or " "])[0]


class GeminiEmbeddings:
    """Lock-free server-side Gemini embedder (`gemini-embedding-2`) via `google-genai`."""

    def __init__(self, *, model_name: str = "gemini-embedding-2", api_key: str | None = None) -> None:
        from google import genai  # type: ignore[import-not-found]
        from google.genai import types  # type: ignore[import-not-found]

        clave = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not clave:
            raise ValueError("GEMINI_API_KEY es obligatoria para EMBEDDING_BACKEND=gemini.")
        modelo_limpio = model_name if "gemini-embedding" in model_name else "gemini-embedding-2"
        self._model = modelo_limpio
        self._types = types
        self._client = genai.Client(
            api_key=clave,
            http_options=types.HttpOptions(headers={"User-Agent": "aistudio-build"}),
        )
        self.dimension = 768

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        res = self._client.models.embed_content(
            model=self._model,
            contents=texts,
            config=self._types.EmbedContentConfig(output_dimensionality=self.dimension),
        )
        salida = [_normalizar_l2([float(x) for x in emb.values]) for emb in (res.embeddings or ())]
        if salida:
            self.dimension = len(salida[0])
        return salida

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text or " "])[0]


_CACHE: dict[tuple[str, str, int, int], Embedder] = {}
_CACHE_INIT_LOCK = threading.Lock()


def _construir_embedder(backend: str, model: str, batch_size: int, max_seq_length: int) -> Embedder:
    tei_url = str(getattr(settings, "EMBEDDING_TEI_URL", "") or "").strip()
    dim_cfg = int(getattr(settings, "EMBEDDING_DIMENSION", 256) or 256)

    if backend == "tei" or (backend == "auto" and tei_url):
        if not tei_url:
            raise ValueError("EMBEDDING_BACKEND=tei requiere EMBEDDING_TEI_URL.")
        return TEIEmbeddings(base_url=tei_url, batch_size=batch_size)

    if backend == "gemini":
        return GeminiEmbeddings(model_name=model)

    if backend in ("fastembed", "onnx"):
        return FastEmbedEmbeddings(model_name=model, batch_size=batch_size, max_seq_length=max_seq_length)

    if backend in ("projection", "simhash"):
        return SimHashProjectionEmbeddings(dimension=dim_cfg)

    # backend == "auto": prefer FastEmbed/ONNX when installed, else deterministic lock-free projection
    try:
        return FastEmbedEmbeddings(model_name=model, batch_size=batch_size, max_seq_length=max_seq_length)
    except Exception as exc:
        logger.info(
            "FastEmbed/ONNX no disponible (%s); usando SimHashProjectionEmbeddings lock-free (%dd).",
            type(exc).__name__,
            dim_cfg,
        )
        return SimHashProjectionEmbeddings(dimension=dim_cfg)


def create_embeddings(model: str | None = None, *, backend: str | None = None) -> Embedder:
    """Return the process-wide shared lock-free `Embedder` (one vector space across corpus, skills, and memory)."""
    modo = (backend or str(getattr(settings, "EMBEDDING_BACKEND", "auto") or "auto")).strip().lower()
    modelo = str(model or getattr(settings, "EMBEDDING_MODEL", "BAAI/bge-m3"))
    lote = int(getattr(settings, "EMBEDDING_BATCH_SIZE", 32))
    largo = int(getattr(settings, "EMBEDDING_MAX_SEQ_LENGTH", 512))
    clave = (modo, modelo, lote, largo)

    existente = _CACHE.get(clave)
    if existente is not None:
        return existente
    with _CACHE_INIT_LOCK:
        existente = _CACHE.get(clave)
        if existente is None:
            existente = _construir_embedder(modo, modelo, lote, largo)
            _CACHE[clave] = existente
        return existente


__all__ = [
    "Embedder",
    "FastEmbedEmbeddings",
    "GeminiEmbeddings",
    "SimHashProjectionEmbeddings",
    "TEIEmbeddings",
    "create_embeddings",
]
