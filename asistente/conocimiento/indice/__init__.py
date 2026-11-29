"""Índice embebido del corpus (`IndiceLance` + `LanceCorpusSearcher`): LanceDB con pre-filtrado Arrow, BM25 y Reranker."""

from asistente.conocimiento.indice.almacen import (
    Acierto,
    Fragmento,
    IndiceLance,
    NormaIndexada,
    Precepto,
    consulta_fts,
    fusion_rrf,
)
from asistente.conocimiento.indice.buscador import LanceCorpusSearcher

__all__ = [
    "Acierto",
    "Fragmento",
    "IndiceLance",
    "LanceCorpusSearcher",
    "NormaIndexada",
    "Precepto",
    "consulta_fts",
    "fusion_rrf",
]
