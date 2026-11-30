"""BOE consolidated law by blocks: one fragment group per article, cut where the law cuts.

The corpus keeps, for each consolidated norm, the text the BOE's open-data API serves
(``<ID>.boe.xml``, written by ``boe_seed`` / ``boe_watch``) and a small sidecar with its title and sigla
(``<ID>.boe.json``). That XML already is the structure of the law: one block per article or provision, the
headings above it, and every version with the date it came into force (:mod:`asistente.conocimiento.boe.bloques`).
:func:`fragmentos_de` also cuts the consolidated page (``act.php``) when that is the copy the corpus has
(:mod:`.boe`).

What this strategy indexes:

* the version in force of every article and provision, cut at paragraph boundaries into fragments that fit the
  embedder (800 characters of body), each starting with its norm and article («LIRPF · Artículo 68. Deducciones»);
* for an article that is repealed today, its last version with text, marked with the date it stopped applying, so a
  question about an earlier tax year still finds it (the searcher leaves it out unless a date is given).

Earlier versions are not embedded: the index stores them whole in its ``preceptos`` table (written by the ingest
writer from this same file), and the text applicable on a date is read from there.

Fragment ids are ``<BOE id>:<block>:<in force since>:<n>``: they depend on the norm, not on the folder the file
sits in, so the same law under two snapshot folders is one set of fragments, not two.
"""

from __future__ import annotations

from collections.abc import Sequence
import logging
from pathlib import Path

from asistente.conocimiento.boe.bloques import Bloque, Norma, Version, es_xml_de_bloques, trocear
from asistente.conocimiento.boe.cargar import SUFIJO_BLOQUES, cargar_norma
from asistente.conocimiento.fragmento import FragmentoRecuperado
from asistente.conocimiento.processor.strategies.base import IngestStrategy

logger = logging.getLogger(__name__)

_ESTRATEGIA = "boe-bloques-v1"
_PROBE_BYTES = 4096


def es_fichero_de_bloques(ruta: str | Path) -> bool:
    return str(ruta).lower().endswith(SUFIJO_BLOQUES)


def version_indexable(bloque: Bloque) -> Version | None:
    """The version of ``bloque`` that gets embedded: the one in force or, when that one only says the article was
    repealed, the last one with text. None for a block that never had any."""
    return next((v for v in reversed(bloque.versiones) if not v.sin_contenido), None)


def fragmentos_de(norma: Norma, ruta: str, *, estrategia: str = _ESTRATEGIA) -> list[FragmentoRecuperado]:
    """Los fragmentos de ``norma`` leída de ``ruta``. ``estrategia`` es el ``_strategy_id`` que llevan: el
    manifiesto lo guarda por fichero, y la página (``act.php``) y el texto por bloques tienen cada uno el suyo."""
    fragmentos: list[FragmentoRecuperado] = []
    titulo = norma.titulo or norma.nombre_corto
    for bloque in norma.preceptos:
        version = version_indexable(bloque)
        if version is None:
            continue
        for i, trozo in enumerate(trocear(norma, bloque, version)):
            metadatos = {
                "chunk_id": f"{norma.boe_id}:{bloque.bloque_id}:{version.vigente_desde}:{i}",
                "source_file": ruta,
                "source_url": f"https://www.boe.es/buscar/act.php?id={norma.boe_id}#{bloque.bloque_id}",
                "source_authority": "BOE",
                "title": titulo,
                "section": version.rotulo,
                # The heading path, in the shape the rest of the code reads it from Docling's chunks.
                "dl_meta": {"headings": [*bloque.jerarquia, version.rotulo]},
                "norma_id": norma.boe_id,
                "bloque_id": bloque.bloque_id,
                "vigente_desde": version.vigente_desde,
                "cabecera_contextual": trozo.cabecera_contextual,
                "_strategy_id": estrategia,
            }
            if norma.sigla:
                metadatos["norma"] = norma.sigla
            if bloque.numero:
                metadatos["articulo"] = bloque.numero
            if trozo.apartados:
                metadatos["apartados"] = list(trozo.apartados)
            if version.vigente_hasta:
                metadatos["vigente_hasta"] = version.vigente_hasta
            if norma.actualizada:
                # Not ``fecha_actualizacion``: the search's ``desde_fecha`` drops DATED documents older than the
                # cut-off, and consolidated law must never be dropped by it.
                metadatos["actualizada"] = norma.actualizada
            fragmentos.append(FragmentoRecuperado(texto=trozo.texto, metadatos=metadatos))
    return fragmentos


class BoeBloquesStrategy(IngestStrategy):
    """Claims ``<ID>.boe.xml`` files: the BOE API's consolidated text by blocks."""

    strategy_id = _ESTRATEGIA

    def probe(self, file_path: str) -> bool:
        if not es_fichero_de_bloques(file_path):
            return False
        try:
            with open(file_path, "rb") as fh:
                return es_xml_de_bloques(fh.read(_PROBE_BYTES))
        except OSError:
            return False

    def parse(self, file_path: str) -> Sequence[FragmentoRecuperado]:
        try:
            norma = cargar_norma(file_path)
        except (OSError, ValueError) as exc:
            logger.warning("No se pudo leer %s por bloques: %s", file_path, exc)
            return []
        fragmentos = fragmentos_de(norma, file_path)
        logger.info(
            "%s: %d preceptos, %d fragmentos (por artículo)", norma.boe_id, len(norma.preceptos), len(fragmentos)
        )
        return fragmentos


__all__ = [
    "BoeBloquesStrategy",
    "es_fichero_de_bloques",
    "fragmentos_de",
    "version_indexable",
]
