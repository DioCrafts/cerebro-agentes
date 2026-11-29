"""A consolidated law of the corpus, read from disk in whichever format it was saved.

The corpus keeps a BOE law in one of two shapes, each with an optional JSON sidecar of the same name (title,
sigla, date of the last consolidated amendment):

* ``<ID>.boe.xml``: the open-data API's text by blocks, with every version (``boe_seed``, ``boe_watch``);
* ``<ID>….html``: the consolidated page (``act.php``) as the crawler saved it, with the text in force and the links
  of the text to other norms.

:func:`cargar_norma` reads either into a :class:`~.bloques.Norma`. It is the one reader the index uses to store
the articles of a law and the references between them.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
import re
from typing import Any

from asistente.conocimiento.boe.bloques import Norma, es_xml_de_bloques, leer_norma
from asistente.conocimiento.boe.html import es_html_consolidado, leer_norma_html
from asistente.conocimiento.boe.siglas import sigla_de

logger = logging.getLogger(__name__)

SUFIJO_BLOQUES = ".boe.xml"
_BOE_ID = re.compile(r"BOE-[A-Z]-\d{4}-\d+")
_SONDA = 8192


def formato(ruta: str | Path) -> str | None:
    """«bloques», «html» or None: which of the two shapes the file is (a cheap look at its first bytes)."""
    ruta = Path(ruta)
    nombre = ruta.name.lower()
    if not nombre.endswith((SUFIJO_BLOQUES, ".html", ".htm")):
        return None
    try:
        with ruta.open("rb") as fh:
            cabecera = fh.read(_SONDA)
    except OSError:
        return None
    if nombre.endswith(SUFIJO_BLOQUES):
        return "bloques" if es_xml_de_bloques(cabecera) else None
    return "html" if es_html_consolidado(cabecera) else None


def _sidecar(ruta: Path) -> dict[str, Any]:
    sidecar = ruta.with_suffix(".json")  # «X.boe.xml» → «X.boe.json», «X.html» → «X.json»
    if not sidecar.is_file():
        return {}
    try:
        leido = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("Sidecar %s ilegible (%s); se sigue sin él.", sidecar, exc)
        return {}
    return leido if isinstance(leido, dict) else {}


def boe_id_de(ruta: str | Path, cabecera: bytes = b"") -> str | None:
    """The BOE id in the file name or, failing that, in the page's ``<title>``."""
    m = _BOE_ID.search(Path(ruta).name) or _BOE_ID.search(cabecera.decode("utf-8", errors="ignore"))
    return m.group(0) if m else None


def cargar_norma(ruta: str | Path) -> Norma:
    """The law in ``ruta`` with its sidecar's title and sigla. Raises ``ValueError`` when it is neither shape."""
    ruta = Path(ruta)
    tipo = formato(ruta)
    if tipo is None:
        raise ValueError(f"{ruta.name}: no es un texto consolidado del BOE (ni por bloques ni la página act.php).")
    contenido = ruta.read_bytes()
    boe_id = boe_id_de(ruta, contenido[:_SONDA])
    if boe_id is None:
        raise ValueError(f"{ruta.name}: no lleva el identificador del BOE.")
    datos = _sidecar(ruta)
    titulo = str(datos.get("titulo") or datos.get("title") or "").strip().rstrip(".")
    sigla = str(datos.get("sigla") or sigla_de(boe_id))
    actualizada = str(datos["actualizada"]) if datos.get("actualizada") else None
    if tipo == "bloques":
        return leer_norma(contenido, boe_id=boe_id, titulo=titulo, sigla=sigla, actualizada=actualizada)
    return leer_norma_html(contenido, boe_id=boe_id, titulo=titulo, sigla=sigla, actualizada=actualizada)


__all__ = ["SUFIJO_BLOQUES", "boe_id_de", "cargar_norma", "formato"]
