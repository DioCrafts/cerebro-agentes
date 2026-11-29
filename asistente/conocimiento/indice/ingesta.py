"""El índice del corpus en disco: ``<directorio>/indice.sqlite``, escrito por la ingesta y leído entero por quien
necesita todos los fragmentos.

``EscritorSqlite`` da a la ingesta (``DocumentProcessor``) sus dos operaciones, ``delete`` y ``add_documents``.
Cada llamada es una transacción SQLite, así que el orden «índice primero, manifiesto después» se conserva: el
manifiesto se escribe tras el ``commit``. Con los fragmentos se guardan los artículos de cada ley consolidada (por
bloques o la página del BOE), con todas sus versiones, y las referencias de leyes y doctrina que alimentan el
grafo de la norma (``indice.grafo``), que queda pendiente de reconstruir. ``leer_fragmentos`` devuelve todos los fragmentos sin cargar el
embedder (el grafo de doctrina necesita el texto, no los vectores).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING

from asistente.conocimiento.boe.bloques import Norma
from asistente.conocimiento.boe.cargar import SUFIJO_BLOQUES, cargar_norma, formato
from asistente.conocimiento.fragmento import FragmentoRecuperado
from asistente.conocimiento.indice.almacen import FilaReferencia, Fragmento, IndiceHibrido, Precepto
from asistente.conocimiento.indice.grafo import referencias_de_doctrina, referencias_de_norma, resumen_remisiones

if TYPE_CHECKING:
    from asistente.conocimiento.llm.embeddings import Embedder

logger = logging.getLogger(__name__)

NOMBRE_FICHERO = "indice.sqlite"


def ruta_indice(output_dir: str | Path) -> Path:
    return Path(output_dir) / NOMBRE_FICHERO


def borrar_indice(output_dir: str | Path) -> None:
    """Reconstrucción completa: se empieza de un fichero vacío (también sin restos de WAL)."""
    ruta = ruta_indice(output_dir)
    for sufijo in ("", "-wal", "-shm"):
        candidato = Path(f"{ruta}{sufijo}")
        if candidato.exists():
            os.remove(candidato)


class EscritorSqlite:
    def __init__(self, output_dir: str | Path, embeddings: Embedder) -> None:
        self.indice = IndiceHibrido(ruta_indice(output_dir))
        self._embeddings = embeddings

    def delete(self, ids: Iterable[str]) -> int:
        ids = list(ids)
        fuentes = self.indice.fuentes_de(ids)
        borrados = self.indice.borrar(ids)
        self.indice.borrar_referencias(chunk_ids=ids)
        # A law whose fragments are all gone (the file left the corpus) takes its articles and references with it.
        for fuente in fuentes:
            if self.indice.fragmentos_de_fuente(fuente) == 0:
                self.indice.borrar_preceptos(fuente)
                self.indice.borrar_referencias(fuente=fuente)
        return borrados

    def add_documents(self, documents: Sequence[FragmentoRecuperado], ids: Sequence[str]) -> None:
        vectores = self._embeddings.embed_documents([d.texto for d in documents])
        fragmentos = [
            Fragmento(chunk_id=i, texto=d.texto, metadatos=dict(d.metadatos))
            for d, i in zip(documents, ids, strict=True)
        ]
        self.indice.anadir(fragmentos, vectores)
        # A consolidated law (by blocks or as the BOE's page) also stores every version of its articles, to be read
        # by identifier and date, and the references between them.
        for fuente in dict.fromkeys(str(d.metadatos.get("source_file") or "") for d in documents):
            if fuente and formato(fuente) is not None:
                guardar_norma_de(self.indice, fuente)
        # Doctrine: which articles each fragment cites.
        filas, doctrina = referencias_de_doctrina(fragmentos)
        if doctrina:
            self.indice.guardar_referencias(filas, chunk_ids=doctrina)


def preceptos_de(norma: Norma, fuente: str | Path) -> tuple[list[Precepto], list[FilaReferencia]]:
    """Every version of every article and provision of ``norma`` and the references each one makes."""
    referencias = referencias_de_norma(norma, str(fuente))
    por_version: dict[tuple[str, str], list[FilaReferencia]] = {}
    for fila in referencias:
        por_version.setdefault((fila.origen_bloque, fila.vigente_desde), []).append(fila)
    preceptos = [
        Precepto(
            norma_id=norma.boe_id,
            bloque_id=bloque.bloque_id,
            titulo=bloque.titulo,
            rotulo=version.rotulo,
            texto=version.texto,
            vigente_desde=version.vigente_desde,
            vigente_hasta=version.vigente_hasta,
            numero=bloque.numero,
            sigla=norma.sigla,
            norma_titulo=norma.titulo,
            jerarquia=bloque.jerarquia,
            orden=bloque.orden,
            id_norma=version.id_norma,
            notas=version.notas,
            remisiones=resumen_remisiones(por_version.get((bloque.bloque_id, version.vigente_desde), ())),
            sin_contenido=version.sin_contenido,
        )
        for bloque in norma.preceptos
        for version in bloque.versiones
    ]
    return preceptos, referencias


def guardar_norma_de(indice: IndiceHibrido, fuente: str | Path) -> int:
    """(Re)write the articles of the law in ``fuente`` and their references. Returns how many versions it stored;
    0 when the file cannot be read (the fragments are indexed all the same: reading by identifier is what is lost).

    A law can reach the corpus twice, by blocks (every version) and as the BOE's page (the text in force and its
    links). The blocks win for the articles; the page still adds its explicit links.
    """
    fuente = str(fuente)
    try:
        norma = cargar_norma(fuente)
    except (OSError, ValueError) as exc:
        logger.warning("No se pudieron leer los artículos de %s: %s", fuente, exc)
        return 0
    preceptos, referencias = preceptos_de(norma, fuente)
    es_html = formato(fuente) == "html"
    otras = [f for f in indice.fuentes_de_norma(norma.boe_id) if f != fuente]
    if es_html and any(formato(f) == "bloques" or f.endswith(SUFIJO_BLOQUES) for f in otras):
        indice.guardar_referencias([r for r in referencias if r.metodo == "enlace"], fuente=fuente)
        return 0
    if not es_html:
        # The blocks replace the page's articles and what its text says; its explicit links stay.
        for otra in otras:
            indice.borrar_preceptos(otra)
            indice.borrar_referencias(fuente=otra, conservar_enlaces=True)
    indice.guardar_preceptos(fuente, preceptos)
    indice.guardar_referencias(referencias, fuente=fuente)
    return len(preceptos)


def leer_fragmentos(directorio: str | Path) -> list[FragmentoRecuperado]:
    """Todos los fragmentos de ``<directorio>/indice.sqlite``, en orden de alta, sin vectores.

    ``FileNotFoundError`` si no hay índice: abrirlo en solo lectura no crea un fichero vacío.
    """
    ruta = ruta_indice(directorio)
    if not ruta.exists():
        raise FileNotFoundError(ruta)
    with IndiceHibrido(ruta, solo_lectura=True) as indice:
        return [FragmentoRecuperado(texto=f.texto, metadatos=f.metadatos, id=f.chunk_id) for f, _ in indice.recorrer()]
