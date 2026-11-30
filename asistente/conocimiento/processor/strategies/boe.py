"""La página consolidada de una ley del BOE (``buscar/act.php?id=<ID>``), troceada por artículos sin Docling.

El crawler guarda la página tal como la sirve el BOE (``<ID>.html``, con su sidecar ``<ID>.json``). Esa página
envuelve cada artículo y cada disposición en un ``<div class="bloque" id="…">`` con los mismos ids que la API de
datos abiertos, y :func:`asistente.conocimiento.boe.html.leer_norma_html` la lee con lxml por esa estructura fija.
Esta estrategia la convierte en fragmentos con :func:`~.boe_bloques.fragmentos_de`, el mismo troceado que el texto
por bloques (``<ID>.boe.xml``): un grupo de fragmentos por artículo, cortado por párrafos, y con el ``chunk_id``
``<ID>:<bloque>:<vigente desde>:<n>``. Un artículo que está en las dos copias de la ley tiene los mismos ids en
las dos.

La página solo trae el texto vigente. Si en la misma carpeta está también ``<ID>.boe.xml``, el procesador indexa el
XML y deja la página fuera (``document_loader.descubrir_ficheros``).

Las tablas enormes de algunas leyes (las de valores de vehículos, con decenas de miles de filas) ya no son un
problema: cada fila es un párrafo y el troceado es lineal en el tamaño del texto.
"""

from __future__ import annotations

from collections.abc import Sequence
import logging
import re

from asistente.conocimiento.boe.cargar import cargar_norma, formato
from asistente.conocimiento.fragmento import FragmentoRecuperado
from asistente.conocimiento.processor.strategies.base import IngestStrategy
from asistente.conocimiento.processor.strategies.boe_bloques import fragmentos_de

logger = logging.getLogger(__name__)

#: Hasta dónde se busca el primer ``div.bloque``. En la página real del BOE aparece hacia los 40 KB, detrás de la
#: cabecera, los menús y el índice de la norma.
_SONDA_BLOQUES = 512 * 1024
_DIV = re.compile(rb"<div\b[^>]*>", re.IGNORECASE)
_CLASE_BLOQUE = re.compile(rb"""\bclass\s*=\s*["'](?:[^"']*\s)?bloque(?:\s[^"']*)?["']""", re.IGNORECASE)
_CON_ID = re.compile(rb"""\bid\s*=\s*["'][^"']+["']""", re.IGNORECASE)


_H5_ARTICULO = re.compile(rb"""<h5\b[^>]*\bclass\s*=\s*["'][^"']*articulo[^"']*["']""", re.IGNORECASE)
_ID_ARTICULO = re.compile(rb"""\bid\s*=\s*["']art[\w-]*["']""", re.IGNORECASE)


def tiene_bloques(ruta: str, limite: int = _SONDA_BLOQUES) -> bool:
    """Si en los primeros ``limite`` bytes de ``ruta`` hay estructura semántica del BOE (``div.bloque[id]``,
    ``[id^="art"]`` o encabezados ``h5.articulo``), evitando delegar HTML normativo a Docling."""
    try:
        with open(ruta, "rb") as fh:
            cabecera = fh.read(limite)
    except OSError:
        return False
    if _H5_ARTICULO.search(cabecera) or _ID_ARTICULO.search(cabecera):
        return True
    return any(_CLASE_BLOQUE.search(m.group(0)) and _CON_ID.search(m.group(0)) for m in _DIV.finditer(cabecera))


class BoeConsolidadoStrategy(IngestStrategy):
    """Reclama la página consolidada de una ley del BOE y la trocea por artículos."""

    strategy_id = "boe-consolidado-html-v1"

    def probe(self, file_path: str) -> bool:
        return formato(file_path) == "html" and tiene_bloques(file_path)

    def parse(self, file_path: str) -> Sequence[FragmentoRecuperado]:
        try:
            norma = cargar_norma(file_path)
        except (OSError, ValueError) as exc:
            logger.warning("No se pudo leer por artículos la página del BOE %s: %s", file_path, exc)
            return []
        fragmentos = fragmentos_de(norma, file_path, estrategia=self.strategy_id)
        logger.info(
            "%s (página): %d preceptos, %d fragmentos (por artículo)",
            norma.boe_id,
            len(norma.preceptos),
            len(fragmentos),
        )
        return fragmentos


__all__ = ["BoeConsolidadoStrategy", "tiene_bloques"]
