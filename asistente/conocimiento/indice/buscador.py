"""2-Stage Corpus Searcher over `IndiceLance` (`conocimiento/indice/buscador.py`).

Implements `LanceCorpusSearcher`:

1. **Zero Global Search Lock**: Concurrent subagents, researchers, and council members
   embed, pre-filter, retrieve, and rerank in parallel without blocking each other.
2. **Native Pre-Filtering (Arrow / Columnar)**: Metadata predicates (`norma`, `authority`,
   temporal validity) are pushed down into `IndiceLance.buscar_hibrido` / `buscar_denso`
   BEFORE vector distance scoring — eliminating the old `PROFUNDIDAD_CON_FILTRO = 500`
   post-filter bottleneck.
3. **Stage-2 Cross-Encoder Reranking (`CrossEncoderReranker`)**: Retrieves up to
   `reranker_top_n` (default 40) Stage-1 hybrid RRF candidates, resolves temporal
   `vigente_en` article versions, deduplicates per article, and reranks jointly with
   `(query, passage)` Cross-Encoder scoring down to the final `k` passages (default 6).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from asistente.conocimiento.fragmento import FragmentoRecuperado
from asistente.conocimiento.indice.almacen import Acierto, IndiceLance, NormaIndexada, Precepto, PredicadoMetadatos
from asistente.conocimiento.indice.grafo import NavegadorNorma

logger = logging.getLogger(__name__)

MAX_CARACTERES_HISTORICO = 2400
MAX_FRAGMENTOS_POR_ARTICULO = 1
PROFUNDIDAD_FUSION = 60
RERANKER_TOP_N_DEFECTO = 40


def _construir_where_arrow(filters: Any) -> str | None:
    """Translate `SearchFilters` equality constraints into a LanceDB/Arrow SQL predicate when applicable."""
    clausulas: list[str] = []
    norma = getattr(filters, "norma", None)
    if isinstance(norma, str) and norma.strip():
        esc = norma.strip().replace("'", "''")
        clausulas.append(f"norma = '{esc}'")
    authority = getattr(filters, "source_authority", None)
    if isinstance(authority, str) and authority.strip():
        esc = authority.strip().replace("'", "''")
        clausulas.append(f"source_authority = '{esc}'")
    return " AND ".join(clausulas) if clausulas else None


class LanceCorpusSearcher:
    """Lock-free 2-stage corpus searcher (Pre-Filtered LanceDB + BM25 -> Cross-Encoder Reranker)."""

    def __init__(
        self,
        indice: IndiceLance,
        embeddings: Any,
        *,
        hibrido: bool = True,
        peso_denso: float = 0.85,
        peso_lexico: float = 0.15,
        reranker: Any | None = None,
        usar_reranker: bool = True,
        reranker_top_n: int = RERANKER_TOP_N_DEFECTO,
        max_por_articulo: int = MAX_FRAGMENTOS_POR_ARTICULO,
    ) -> None:
        self._indice = indice
        self._embeddings = embeddings
        self._hibrido = hibrido
        self._peso_denso = peso_denso
        self._peso_lexico = peso_lexico
        self._usar_reranker = usar_reranker
        self._reranker_top_n = max(8, int(reranker_top_n))
        self._max_por_articulo = max_por_articulo
        self._reranker = reranker
        self._navegador: NavegadorNorma | None = None

    @property
    def hibrido(self) -> bool:
        return self._hibrido

    def _obtener_reranker(self) -> Any:
        if self._reranker is None:
            from asistente.conocimiento.llm.reranker import create_reranker

            self._reranker = create_reranker()
        return self._reranker

    @classmethod
    def from_settings(cls) -> Any:
        """Build the configured `LanceCorpusSearcher`, or `SinCorpus` when no index exists yet."""
        from asistente.conocimiento.llm.embeddings import create_embeddings
        from asistente.conocimiento.llm.reranker import create_reranker
        from asistente.nucleo.agent.search import SinCorpus
        from asistente.plataforma import settings

        ruta = Path(settings.INDICE_SQLITE_PATH)
        ruta_lance = Path(getattr(settings, "INDICE_LANCE_PATH", ruta.parent / "lancedb"))
        if not ruta.exists() and not ruta_lance.exists():
            logger.warning("No hay índice del corpus en %s: se busca sin corpus.", ruta)
            return SinCorpus()
        reranker_activo = bool(getattr(settings, "RERANKER_ENABLED", True))
        return cls(
            IndiceLance(ruta, ruta_lance=ruta_lance),
            create_embeddings(),
            hibrido=settings.BM25_ENABLED,
            peso_denso=settings.BM25_DENSE_WEIGHT,
            peso_lexico=settings.BM25_BM25_WEIGHT,
            reranker=create_reranker() if reranker_activo else None,
            usar_reranker=reranker_activo,
            reranker_top_n=int(getattr(settings, "RERANKER_TOP_N", RERANKER_TOP_N_DEFECTO)),
        )

    def _recuperar_etapa_1(
        self,
        query: str,
        profundidad: int,
        *,
        predicado: PredicadoMetadatos | None = None,
        where_sql: str | None = None,
    ) -> list[Acierto]:
        vector = self._embeddings.embed_query(query)
        if self._hibrido:
            return self._indice.buscar_hibrido(
                query,
                vector,
                k=profundidad,
                profundidad=max(profundidad, PROFUNDIDAD_FUSION),
                peso_denso=self._peso_denso,
                peso_lexico=self._peso_lexico,
                predicado=predicado,
                where_sql=where_sql,
            )
        return self._indice.buscar_denso(vector, k=profundidad, predicado=predicado, where_sql=where_sql)

    def _candidatos_etapa_1(
        self,
        query: str,
        cupo: int,
        fecha: str | None,
        predicado: PredicadoMetadatos | None,
        where_sql: str | None,
    ) -> list[FragmentoRecuperado]:
        for hondura in (cupo, cupo * 3):
            aciertos = self._recuperar_etapa_1(query, hondura, predicado=predicado, where_sql=where_sql)
            crudos = [_fragmento(a) for a in aciertos]
            docs = self._sin_repetir_articulo(self._en_vigor(crudos, fecha))
            if len(docs) >= cupo or len(docs) == len(crudos) or len(crudos) < hondura:
                break
        return docs[:cupo]

    def primera_etapa(self, query: str, profundidad: int) -> list[FragmentoRecuperado]:
        """Diagnostic Stage-1 candidates without filters."""
        return self._candidatos_etapa_1(query, profundidad, None, None, None)

    def search(self, query: str, *, k: int, filters: Any) -> list[FragmentoRecuperado]:
        """Execute lock-free Stage-1 pre-filtered retrieval + Stage-2 Cross-Encoder reranking."""
        from asistente.conocimiento.llm.security import sanitize_context_documents
        from asistente.nucleo.agent.search import build_filter_predicate

        if k <= 0:
            return []

        predicado: PredicadoMetadatos | None = None
        where_sql: str | None = None
        fecha = getattr(filters, "vigente_en", None)
        if filters is not None and not filters.is_empty():
            predicado = build_filter_predicate(filters)
            where_sql = _construir_where_arrow(filters)

        cupo_etapa_1 = max(k, self._reranker_top_n) if self._usar_reranker else k
        candidatos = self._candidatos_etapa_1(query, cupo_etapa_1, fecha, predicado, where_sql)

        if self._usar_reranker and candidatos:
            reranker = self._obtener_reranker()
            reordenados = reranker.rerank(
                query,
                candidatos,
                texto_de=lambda doc: doc.texto,
                top_k=k,
            )
            seleccionados = [
                doc.con(metadatos={**(doc.metadatos or {}), "rerank_score": round(score, 6)})
                for doc, score in reordenados
            ]
        else:
            seleccionados = candidatos[:k]

        return list(sanitize_context_documents(seleccionados))

    def _sin_repetir_articulo(self, docs: list[FragmentoRecuperado]) -> list[FragmentoRecuperado]:
        if not self._max_por_articulo:
            return docs
        cuenta: dict[tuple[str, str], int] = {}
        resultado: list[FragmentoRecuperado] = []
        for doc in docs:
            meta = doc.metadatos or {}
            norma_id, bloque_id = meta.get("norma_id"), meta.get("bloque_id")
            if norma_id and bloque_id:
                clave = (str(norma_id), str(bloque_id))
                cuenta[clave] = cuenta.get(clave, 0) + 1
                if cuenta[clave] > self._max_por_articulo:
                    continue
            resultado.append(doc)
        return resultado

    # ------------------------------------------------------------------ vigencia

    def _en_vigor(self, docs: list[FragmentoRecuperado], fecha: str | None) -> list[FragmentoRecuperado]:
        resultado: list[FragmentoRecuperado] = []
        vistos: set[str] = set()
        for doc in docs:
            meta = doc.metadatos or {}
            desde = meta.get("vigente_desde")
            if not desde:
                resultado.append(doc)
                continue
            hasta = meta.get("vigente_hasta")
            if fecha is None:
                if not hasta:
                    resultado.append(doc)
                continue
            if desde <= fecha and (not hasta or fecha < hasta):
                resultado.append(doc)
                continue
            historico = self._version_en(meta, fecha)
            if historico is not None and historico.id not in vistos:
                vistos.add(str(historico.id))
                resultado.append(historico)
        return resultado

    def _version_en(self, meta: dict[str, Any], fecha: str) -> FragmentoRecuperado | None:
        norma_id, bloque_id = meta.get("norma_id"), meta.get("bloque_id")
        if not norma_id or not bloque_id:
            return None
        precepto = self._indice.precepto(str(norma_id), bloque_id=str(bloque_id), fecha=fecha)
        if precepto is None or precepto.sin_contenido:
            return None
        return fragmento_de_precepto(precepto, base=meta, maximo=MAX_CARACTERES_HISTORICO)

    # ---------------------------------------------------- lectura por identificador

    def normas(self) -> list[NormaIndexada]:
        return self._indice.normas()

    def resolver_norma(self, referencia: str) -> str | None:
        return self._indice.resolver_norma(referencia)

    def leer_precepto(
        self,
        norma: str,
        *,
        articulo: str | None = None,
        disposicion: str | None = None,
        fecha: str | None = None,
    ) -> Precepto | None:
        norma_id = self._indice.resolver_norma(norma)
        if norma_id is None:
            return None
        if articulo is not None:
            return self._indice.precepto(norma_id, numero=articulo, fecha=fecha)
        if disposicion is not None:
            return self._indice.precepto(norma_id, titulo=disposicion, fecha=fecha)
        return None

    def versiones_de(
        self, norma: str, *, articulo: str | None = None, disposicion: str | None = None
    ) -> list[Precepto]:
        norma_id = self._indice.resolver_norma(norma)
        if norma_id is None:
            return []
        if articulo is not None:
            return self._indice.versiones(norma_id, numero=articulo)
        return self._indice.versiones(norma_id, titulo=disposicion) if disposicion is not None else []

    def navegador(self) -> NavegadorNorma:
        if self._navegador is None:
            self._navegador = NavegadorNorma(self._indice)
        return self._navegador

    def indice_de_norma(self, norma: str) -> list[Precepto]:
        norma_id = self._indice.resolver_norma(norma)
        return [] if norma_id is None else self._indice.indice_norma(norma_id)


def fragmento_de_precepto(
    precepto: Precepto, *, base: dict[str, Any] | None = None, maximo: int | None = None
) -> FragmentoRecuperado:
    nombre = precepto.sigla or precepto.norma_titulo.split(",")[0].strip() or precepto.norma_id
    cabecera = " · ".join([nombre, *precepto.jerarquia, precepto.rotulo.rstrip(".")])
    texto = precepto.texto
    recortado = maximo is not None and len(texto) > maximo
    if recortado:
        texto = texto[:maximo].rsplit(" ", 1)[0] + " […]"
    metadatos = {
        **{k: v for k, v in (base or {}).items() if k in ("source_file", "source_authority", "title", "norma")},
        "chunk_id": f"{precepto.norma_id}:{precepto.bloque_id}:{precepto.vigente_desde}:entero",
        "source_url": f"https://www.boe.es/buscar/act.php?id={precepto.norma_id}#{precepto.bloque_id}",
        "source_authority": "BOE",
        "section": precepto.rotulo,
        "dl_meta": {"headings": [*precepto.jerarquia, precepto.rotulo]},
        "norma_id": precepto.norma_id,
        "bloque_id": precepto.bloque_id,
        "vigente_desde": precepto.vigente_desde,
    }
    metadatos.setdefault("title", precepto.norma_titulo or nombre)
    if precepto.sigla:
        metadatos.setdefault("norma", precepto.sigla)
    if precepto.fuente:
        metadatos.setdefault("source_file", precepto.fuente)
    if precepto.numero:
        metadatos["articulo"] = precepto.numero
    if precepto.vigente_hasta:
        metadatos["vigente_hasta"] = precepto.vigente_hasta
    if recortado:
        metadatos["recortado"] = True
    return FragmentoRecuperado(texto=f"{cabecera}\n{texto}", metadatos=metadatos, id=metadatos["chunk_id"])


def _fragmento(acierto: Acierto) -> FragmentoRecuperado:
    f = acierto.fragmento
    return FragmentoRecuperado(texto=f.texto, metadatos=f.metadatos, id=f.chunk_id)


__all__ = [
    "MAX_CARACTERES_HISTORICO",
    "MAX_FRAGMENTOS_POR_ARTICULO",
    "PROFUNDIDAD_FUSION",
    "RERANKER_TOP_N_DEFECTO",
    "LanceCorpusSearcher",
    "fragmento_de_precepto",
]
