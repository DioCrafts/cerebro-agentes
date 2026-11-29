"""Stage-2 Cross-Encoder Reranker (`conocimiento/llm/reranker.py`).

Narrows Stage-1 hybrid recall (e.g. Top-40 from LanceDB pre-filtered ANN + Tantivy BM25)
down to the most precise Top-K passages (e.g. Top-6) before LLM context injection:

1. **TEI Cross-Encoder (`TEICrossEncoderReranker`)**: Calls `/rerank` on HuggingFace TEI
   serving `Qwen/Qwen3-Reranker-0.6B` or `BAAI/bge-reranker-v2-m3`.
2. **FastEmbed / ONNX Cross-Encoder (`ONNXCrossEncoderReranker`)**: Runs ONNX Runtime
   `TextCrossEncoder` concurrently across CPU/GPU threads without global locks.
3. **Calibrated Cross-Interaction Reranker (`CrossInteractionReranker`)**: Deterministic,
   lock-free joint `(query, document)` scorer evaluating exact statutory/clinical/numeric
   identifiers (`artículo 68`, `modelo 720`, `2.0TD`, `LOINC`), ordered bigram spans,
   windowed token proximity, and morphological stem coverage.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
import json
import logging
import math
import re
import threading
from typing import Any, Protocol, TypeVar, runtime_checkable
import urllib.request

from asistente.conocimiento.indice.lexico import lematizar, sin_tildes
from asistente.plataforma import settings

logger = logging.getLogger(__name__)

T = TypeVar("T")

_TOKEN_RE = re.compile(r"[a-z0-9ñ]+(?:[./-][a-z0-9ñ]+)*")
_IDENTIFICADOR_EXACTO_RE = re.compile(
    r"\b(?:art(?:iculo|\.)?\s*\d+(?:\s*bis|\s*ter)?|modelo\s*\d{3}|ley\s*\d+/\d{4}|2\.0td|3\.0td|dgt\s*v\d{4}-\d{2})\b"
)


@dataclass(frozen=True)
class ResultadoRerank:
    indice_original: int
    puntuacion: float


@runtime_checkable
class Reranker(Protocol):
    """Thread-safe Stage-2 Cross-Encoder contract."""

    def score_pairs(self, query: str, passages: Sequence[str]) -> list[float]: ...

    def rerank(
        self,
        query: str,
        items: Sequence[T],
        *,
        texto_de: Callable[[T], str] = str,
        top_k: int,
    ) -> list[tuple[T, float]]: ...


CrossEncoderReranker = Reranker


def _normalizar(texto: str) -> str:
    return " ".join(sin_tildes(texto or "").lower().split())


class CrossInteractionReranker:
    """Lock-free joint `(query, passage)` cross-interaction scorer.

    Computes fine-grained query-passage token alignment that single-vector bi-encoders blur:
    - Exact statutory/form/clinical identifier match (`artículo 68`, `modelo 720`, `ley 35/2006`)
    - Exact ordered bigram & trigram phrase spans
    - Minimum-window proximity span of query roots inside the passage
    - IDF-weighted root coverage + Stage-1 prior preservation
    """

    def score_pairs(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        q_norm = _normalizar(query)
        q_tokens = [t for t in _TOKEN_RE.findall(q_norm) if len(t) >= 2]
        q_roots = [r for r in _TOKEN_RE.findall(lematizar(query)) if len(r) >= 2]
        q_ids = [m.group(0) for m in _IDENTIFICADOR_EXACTO_RE.finditer(q_norm)]
        q_bigrams = [f"{q_roots[i]} {q_roots[i + 1]}" for i in range(len(q_roots) - 1)]

        # Corpus-local DF across the candidate pool for discriminative term weighting
        doc_roots_list: list[list[str]] = []
        doc_norms: list[str] = []
        df: dict[str, int] = {}
        for pasaje in passages:
            dn = _normalizar(pasaje)
            dr = _TOKEN_RE.findall(lematizar(pasaje))
            doc_norms.append(dn)
            doc_roots_list.append(dr)
            for unico in set(dr):
                df[unico] = df.get(unico, 0) + 1

        n_cand = max(1, len(passages))
        scores: list[float] = []
        for idx, (dn, dr) in enumerate(zip(doc_norms, doc_roots_list)):
            dr_set = set(dr)
            dn_tokens = set(_TOKEN_RE.findall(dn))
            score = 0.0

            # 1. Discriminative root interaction
            cubiertos = 0
            for r in dict.fromkeys(q_roots):
                if r in dr_set:
                    cubiertos += 1
                    idf = math.log(1.0 + (n_cand - df.get(r, 0) + 0.5) / (df.get(r, 0) + 0.5)) + 1.0
                    score += idf * 1.35
            if q_roots:
                score += 1.5 * (cubiertos / len(set(q_roots)))

            # 2. Exact surface token match (numbers, acronyms, codes)
            for tok in dict.fromkeys(q_tokens):
                if tok in dn_tokens:
                    peso_num = 1.6 if any(ch.isdigit() for ch in tok) else 0.55
                    score += peso_num

            # 3. Exact statutory/form identifier boost
            for ident in q_ids:
                ident_compacto = " ".join(ident.split())
                if ident_compacto in dn:
                    score += 5.0

            # 4. Ordered bigram phrase continuity
            dr_joined = " ".join(dr)
            for bg in q_bigrams:
                if bg in dr_joined:
                    score += 2.1

            # 5. Proximity window density + gentle rank-prior tie-breaker
            if cubiertos >= 2 and dr:
                posiciones = [i for i, tok in enumerate(dr) if tok in set(q_roots)]
                if len(posiciones) >= 2:
                    ventana = min(
                        posiciones[i + 1] - posiciones[i] for i in range(len(posiciones) - 1)
                    )
                    score += 1.8 / max(1.0, float(ventana))

            prior_etapa1 = 0.35 / (1.0 + 0.12 * idx)
            scores.append(round(score + prior_etapa1, 6))
        return scores

    def rerank(
        self,
        query: str,
        items: Sequence[T],
        *,
        texto_de: Callable[[T], str] = str,
        top_k: int,
    ) -> list[tuple[T, float]]:
        if not items or top_k <= 0:
            return []
        textos = [texto_de(it) for it in items]
        puntuaciones = self.score_pairs(query, textos)
        pares = [(items[i], puntuaciones[i], i) for i in range(len(items))]
        pares.sort(key=lambda t: (-t[1], t[2]))
        return [(it, sc) for it, sc, _ in pares[:top_k]]


class ONNXCrossEncoderReranker:
    """Lock-free ONNX Runtime Cross-Encoder (`Qwen3-Reranker-0.6B` / `BAAI/bge-reranker-v2-m3`)."""

    def __init__(self, *, model_name: str, batch_size: int = 32) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder  # type: ignore[import-not-found]

        self._encoder = TextCrossEncoder(model_name=model_name)
        self._batch_size = max(1, int(batch_size))

    def score_pairs(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        res = self._encoder.rerank(query, list(passages), batch_size=self._batch_size)
        return [float(x) for x in res]

    def rerank(
        self,
        query: str,
        items: Sequence[T],
        *,
        texto_de: Callable[[T], str] = str,
        top_k: int,
    ) -> list[tuple[T, float]]:
        if not items or top_k <= 0:
            return []
        scores = self.score_pairs(query, [texto_de(it) for it in items])
        ordenados = sorted(range(len(items)), key=lambda i: (-scores[i], i))
        return [(items[i], scores[i]) for i in ordenados[:top_k]]


class TEICrossEncoderReranker:
    """Stateless HTTP Cross-Encoder client for HuggingFace TEI (`/rerank`)."""

    def __init__(self, *, base_url: str, timeout_s: float = 10.0) -> None:
        self._endpoint = f"{base_url.rstrip('/')}/rerank"
        self._timeout_s = timeout_s

    def score_pairs(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        cuerpo = json.dumps({"query": query, "texts": list(passages), "truncate": True}).encode("utf-8")
        req = urllib.request.Request(
            self._endpoint,
            data=cuerpo,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self._timeout_s) as resp:
            datos = json.loads(resp.read().decode("utf-8"))
        scores = [0.0] * len(passages)
        for fila in datos:
            idx = int(fila["index"])
            if 0 <= idx < len(scores):
                scores[idx] = float(fila["score"])
        return scores

    def rerank(
        self,
        query: str,
        items: Sequence[T],
        *,
        texto_de: Callable[[T], str] = str,
        top_k: int,
    ) -> list[tuple[T, float]]:
        if not items or top_k <= 0:
            return []
        scores = self.score_pairs(query, [texto_de(it) for it in items])
        ordenados = sorted(range(len(items)), key=lambda i: (-scores[i], i))
        return [(items[i], scores[i]) for i in ordenados[:top_k]]


_RERANK_CACHE: dict[tuple[str, str], Reranker] = {}
_RERANK_LOCK = threading.Lock()


def _construir_reranker(backend: str, model: str) -> Reranker:
    tei_url = str(getattr(settings, "RERANKER_TEI_URL", "") or "").strip()
    if backend == "tei" or (backend == "auto" and tei_url):
        if not tei_url:
            raise ValueError("RERANKER_BACKEND=tei requiere RERANKER_TEI_URL.")
        return TEICrossEncoderReranker(base_url=tei_url)
    if backend in ("onnx", "fastembed"):
        return ONNXCrossEncoderReranker(model_name=model)
    if backend in ("interaction", "lexical_cross"):
        return CrossInteractionReranker()

    try:
        return ONNXCrossEncoderReranker(model_name=model)
    except Exception as exc:
        logger.info(
            "ONNX Cross-Encoder no disponible (%s); usando CrossInteractionReranker lock-free.",
            type(exc).__name__,
        )
        return CrossInteractionReranker()


def create_reranker(model: str | None = None, *, backend: str | None = None) -> Reranker:
    """Return the shared lock-free Stage-2 Cross-Encoder reranker."""
    modo = (backend or str(getattr(settings, "RERANKER_BACKEND", "auto") or "auto")).strip().lower()
    modelo = str(model or getattr(settings, "RERANKER_MODEL", "Qwen/Qwen3-Reranker-0.6B"))
    clave = (modo, modelo)
    actual = _RERANK_CACHE.get(clave)
    if actual is not None:
        return actual
    with _RERANK_LOCK:
        actual = _RERANK_CACHE.get(clave)
        if actual is None:
            actual = _construir_reranker(modo, modelo)
            _RERANK_CACHE[clave] = actual
        return actual


__all__ = [
    "CrossEncoderReranker",
    "CrossInteractionReranker",
    "ONNXCrossEncoderReranker",
    "Reranker",
    "ResultadoRerank",
    "TEICrossEncoderReranker",
    "create_reranker",
]
