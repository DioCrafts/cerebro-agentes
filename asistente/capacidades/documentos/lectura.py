"""Multimodal layout-aware document parsing (`capacidades/documentos/lectura.py`).

Replaces flat `pypdfium2` `get_text_range()` concatenation and blind 2x full-PDF LLM
transcription with a 3-tier layout-preserving pipeline that feeds directly into
`ArbolDocumental` without breaking multi-column tables, clinical reference ranges,
mortgage amortization schedules, or 2.0TD electricity tariff matrices:

1. **Docling v2 (`DocumentConverter`)**: When installed, converts PDFs/images into
   layout-preserving Markdown tables + normalized bounding boxes (`[x0, y0, x1, y1]`).
2. **Geometric Bounding-Box Table Reconstructor (`reconstruir_layout_geometrico`)**:
   Extracts positioned text boxes (`CeldaLayout`) from `pypdfium2` bounded rectangles
   (or aligned multi-column text blocks), clusters Y-rows and X-columns, and emits
   canonical GitHub-Flavored Markdown tables (`| Col 1 | Col 2 | ... |`) preserving
   exact row/column alignment and UCUM/ISO units.
3. **Single-Pass VLM Layout + Bounding-Box Extraction**: For scanned PDFs or photos
   without a selectable text layer, runs ONE multimodal VLM pass that returns structured
   Markdown tables + `[ymin, xmin, ymax, xmax]` (0..1000) bounding boxes alongside the
   domain's requested fields, verifying every extracted value against its grounded
   layout cell.
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Sequence
from dataclasses import dataclass, field
import io
import logging
import re
import tempfile
from pathlib import Path
from typing import Any, Literal
import unicodedata

from asistente.nucleo.agent.providers.base import Attachment

logger = logging.getLogger(__name__)

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
MAX_PAGES = 60
MAX_SCAN_PAGES = 20

_IMAGE_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)

_MULTI_SPACE_COL = re.compile(r"\t+|\s{2,}")


class DocumentoNoLegibleError(ValueError):
    """The upload cannot be read (bad encoding, unsupported format, too large)."""


class DocumentoEscaneadoError(DocumentoNoLegibleError):
    """A PDF with no selectable text layer: routed to single-pass VLM layout + bbox extraction."""

    def __init__(self, message: str, *, paginas: int) -> None:
        super().__init__(message)
        self.paginas = paginas


@dataclass(frozen=True)
class CeldaLayout:
    """Positioned text box on a document page (`bbox` in points or normalized 0..1000)."""

    pagina: int
    x0: float
    y0: float
    x1: float
    y1: float
    texto: str

    def a_dict(self) -> dict[str, Any]:
        return {
            "pagina": self.pagina,
            "bbox": [round(self.x0, 2), round(self.y0, 2), round(self.x1, 2), round(self.y1, 2)],
            "texto": self.texto,
        }


@dataclass(frozen=True)
class TablaReconstruida:
    """Reconstructed table with preserved headers, rows, units, and page bounding box."""

    pagina: int
    cabeceras: tuple[str, ...]
    filas: tuple[tuple[str, ...], ...]
    bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)

    def a_markdown(self) -> str:
        if not self.cabeceras and not self.filas:
            return ""
        ancho = max(
            len(self.cabeceras),
            max((len(f) for f in self.filas), default=0),
        )
        if ancho == 0:
            return ""
        cols = list(self.cabeceras) + [""] * (ancho - len(self.cabeceras))
        cab = [c.replace("|", "\\|").strip() or f"Col_{i + 1}" for i, c in enumerate(cols)]
        sep = ["---"] * ancho
        lineas = [
            "| " + " | ".join(cab) + " |",
            "| " + " | ".join(sep) + " |",
        ]
        for fila in self.filas:
            celdas = list(fila) + [""] * (ancho - len(fila))
            esc = [c.replace("|", "\\|").strip() for c in celdas[:ancho]]
            lineas.append("| " + " | ".join(esc) + " |")
        return "\n".join(lineas)

    def a_dict(self) -> dict[str, Any]:
        return {
            "pagina": self.pagina,
            "cabeceras": list(self.cabeceras),
            "filas": [list(f) for f in self.filas],
            "bbox": [round(v, 2) for v in self.bbox],
            "markdown": self.a_markdown(),
        }


@dataclass(frozen=True)
class DocumentoEstructurado:
    """Layout-preserving representation ready for `ArbolDocumental` and domain verification."""

    markdown: str
    paginas: int
    motor: Literal["docling_v2", "geometrico_bbox", "texto_tabular", "vlm_bbox"]
    tablas: tuple[TablaReconstruida, ...] = ()
    celdas: tuple[CeldaLayout, ...] = field(default_factory=tuple)

    def a_dict(self) -> dict[str, Any]:
        return {
            "markdown": self.markdown,
            "paginas": self.paginas,
            "motor": self.motor,
            "tablas": [t.a_dict() for t in self.tablas],
            "celdas": [c.a_dict() for c in self.celdas[:500]],
        }


def decode_upload(content_base64: str) -> bytes:
    try:
        data = base64.b64decode(content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise DocumentoNoLegibleError("El contenido del documento no es base64 válido.") from exc
    if not data:
        raise DocumentoNoLegibleError("El documento está vacío.")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise DocumentoNoLegibleError("El documento supera el tamaño máximo de 10 MB.")
    return data


def tipo_de_imagen(data: bytes) -> str | None:
    """Media type of an image upload, by its magic bytes signature."""
    for signature, media_type in _IMAGE_SIGNATURES:
        if data.startswith(signature):
            return media_type
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def normalizar_pasaje(text: str) -> str:
    """Case-, accent-, pipe- and whitespace-insensitive form for grounded passage matching.

    Strips Markdown table delimiters (`|`, `---`) so literal passages extracted from either
    plain prose or reconstructed Markdown tables match seamlessly.
    """
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[|`]+", " ", stripped)
    cleaned = re.sub(r"-{3,}", " ", cleaned)
    return re.sub(r"\s+", "", cleaned).lower()


def _agrupar_filas_y(celdas: Sequence[CeldaLayout], tolerancia_y: float = 4.5) -> list[list[CeldaLayout]]:
    """Cluster positioned cells into reading-order horizontal rows (top-to-bottom, left-to-right)."""
    if not celdas:
        return []
    ordenadas = sorted(celdas, key=lambda c: (c.pagina, c.y0, c.x0))
    filas: list[list[CeldaLayout]] = []
    for celda in ordenadas:
        texto = " ".join(celda.texto.split())
        if not texto:
            continue
        limpia = CeldaLayout(celda.pagina, celda.x0, celda.y0, celda.x1, celda.y1, texto)
        if not filas:
            filas.append([limpia])
            continue
        ultima = filas[-1]
        y_media = sum(c.y0 for c in ultima) / len(ultima)
        if ultima[0].pagina == limpia.pagina and abs(limpia.y0 - y_media) <= tolerancia_y:
            ultima.append(limpia)
        else:
            filas.append([limpia])
    for fila in filas:
        fila.sort(key=lambda c: c.x0)
    return filas


def _anclas_columnas(filas_tabla: Sequence[Sequence[CeldaLayout]], tolerancia_x: float = 22.0) -> list[float]:
    """Infer canonical X-axis column anchors across multi-column rows."""
    xs = sorted(c.x0 for fila in filas_tabla for c in fila)
    anclas: list[float] = []
    for x in xs:
        if not anclas or abs(x - anclas[-1]) > tolerancia_x:
            anclas.append(x)
        else:
            anclas[-1] = (anclas[-1] + x) / 2.0
    return anclas


def reconstruir_layout_geometrico(
    celdas: Sequence[CeldaLayout],
    *,
    paginas: int = 1,
    tolerancia_y: float = 4.5,
    tolerancia_x: float = 22.0,
) -> DocumentoEstructurado:
    """Reconstruct reading-order prose + Markdown tables from positioned `CeldaLayout` boxes."""
    filas = _agrupar_filas_y(celdas, tolerancia_y=tolerancia_y)
    bloques_md: list[str] = []
    tablas: list[TablaReconstruida] = []

    buffer_tabla: list[list[CeldaLayout]] = []
    pagina_actual = 1

    def _vaciar_tabla() -> None:
        nonlocal buffer_tabla
        if len(buffer_tabla) >= 2:
            anclas = _anclas_columnas(buffer_tabla, tolerancia_x=tolerancia_x)
            if len(anclas) >= 2:
                filas_alineadas: list[tuple[str, ...]] = []
                for fila in buffer_tabla:
                    slots = [""] * len(anclas)
                    for celda in fila:
                        idx = min(range(len(anclas)), key=lambda i: abs(celda.x0 - anclas[i]))
                        slots[idx] = (slots[idx] + " " + celda.texto).strip() if slots[idx] else celda.texto
                    filas_alineadas.append(tuple(slots))
                x0 = min(c.x0 for f in buffer_tabla for c in f)
                y0 = min(c.y0 for f in buffer_tabla for c in f)
                x1 = max(c.x1 for f in buffer_tabla for c in f)
                y1 = max(c.y1 for f in buffer_tabla for c in f)
                tabla = TablaReconstruida(
                    pagina=buffer_tabla[0][0].pagina,
                    cabeceras=filas_alineadas[0],
                    filas=tuple(filas_alineadas[1:]),
                    bbox=(x0, y0, x1, y1),
                )
                tablas.append(tabla)
                bloques_md.append(tabla.a_markdown())
                buffer_tabla = []
                return
        for fila in buffer_tabla:
            bloques_md.append(" ".join(c.texto for c in fila))
        buffer_tabla = []

    for fila in filas:
        if fila[0].pagina != pagina_actual:
            _vaciar_tabla()
            pagina_actual = fila[0].pagina
            bloques_md.append(f"## Página {pagina_actual}")
        if len(fila) >= 2:
            buffer_tabla.append(fila)
        else:
            _vaciar_tabla()
            texto_linea = fila[0].texto
            bloques_md.append(texto_linea)

    _vaciar_tabla()
    markdown = "\n\n".join(b for b in bloques_md if b.strip()).strip()
    return DocumentoEstructurado(
        markdown=markdown,
        paginas=max(1, paginas),
        motor="geometrico_bbox",
        tablas=tuple(tablas),
        celdas=tuple(celdas),
    )


def reconstruir_tablas_texto_alineado(texto: str) -> DocumentoEstructurado:
    """Convert TSV or multi-space aligned tabular blocks in plain text into Markdown tables."""
    lineas = (texto or "").splitlines()
    salida: list[str] = []
    tablas: list[TablaReconstruida] = []
    bloque_cols: list[list[str]] = []

    def _emitir_bloque() -> None:
        nonlocal bloque_cols
        if len(bloque_cols) >= 2:
            ancho = max(len(f) for f in bloque_cols)
            if ancho >= 2:
                norm = [tuple(f + [""] * (ancho - len(f))) for f in bloque_cols]
                tabla = TablaReconstruida(pagina=1, cabeceras=norm[0], filas=tuple(norm[1:]))
                tablas.append(tabla)
                salida.append(tabla.a_markdown())
                bloque_cols = []
                return
        for fila in bloque_cols:
            salida.append("  ".join(fila))
        bloque_cols = []

    for linea in lineas:
        limpia = linea.rstrip()
        if not limpia.strip():
            _emitir_bloque()
            salida.append("")
            continue
        if limpia.lstrip().startswith("|") and limpia.rstrip().endswith("|"):
            _emitir_bloque()
            salida.append(limpia)
            continue
        partes = [p.strip() for p in _MULTI_SPACE_COL.split(limpia.strip()) if p.strip()]
        if len(partes) >= 2:
            bloque_cols.append(partes)
        else:
            _emitir_bloque()
            salida.append(limpia)

    _emitir_bloque()
    md = "\n".join(salida).strip()
    return DocumentoEstructurado(
        markdown=md,
        paginas=1,
        motor="texto_tabular",
        tablas=tuple(tablas),
    )


def _extraer_con_docling(data: bytes, filename: str) -> DocumentoEstructurado | None:
    """Use Docling v2 (`DocumentConverter`) when available in the runtime environment."""
    try:
        from docling.document_converter import DocumentConverter  # type: ignore[import-not-found]
    except ImportError:
        return None

    sufijo = Path(filename).suffix or ".pdf"
    with tempfile.NamedTemporaryFile(prefix="cerebro_docling_", suffix=sufijo, delete=True) as tmp:
        tmp.write(data)
        tmp.flush()
        converter = DocumentConverter()
        conv = converter.convert(tmp.name)
        doc = conv.document
        md = doc.export_to_markdown().strip()
        paginas = max(1, len(getattr(doc, "pages", {}) or {1: True}))
        if len(md) < 40 and sufijo.lower() == ".pdf":
            raise DocumentoEscaneadoError("El PDF no contiene capa de texto estructurable.", paginas=paginas)
        tablas_rec: list[TablaReconstruida] = []
        for idx_t, t in enumerate(getattr(doc, "tables", ()) or (), start=1):
            try:
                t_md = t.export_to_markdown(doc=doc) if hasattr(t, "export_to_markdown") else ""
                lineas_t = [ln.strip("| ").split("|") for ln in t_md.splitlines() if ln.strip() and "---" not in ln]
                if lineas_t:
                    cabs = tuple(c.strip() for c in lineas_t[0])
                    filas = tuple(tuple(c.strip() for c in f) for f in lineas_t[1:])
                    tablas_rec.append(TablaReconstruida(pagina=idx_t, cabeceras=cabs, filas=filas))
            except Exception:
                continue
        return DocumentoEstructurado(
            markdown=md,
            paginas=paginas,
            motor="docling_v2",
            tablas=tuple(tablas_rec),
        )


def _extraer_pdf_geometrico(data: bytes) -> DocumentoEstructurado:
    """Extract positioned bounding boxes from `pypdfium2` and reconstruct Markdown tables."""
    try:
        import pypdfium2
    except ImportError as exc:
        raise DocumentoNoLegibleError("No está disponible el motor PDF en este servidor.") from exc

    try:
        pdf = pypdfium2.PdfDocument(data)
    except Exception as exc:
        raise DocumentoNoLegibleError("No se pudo abrir el PDF (¿está dañado o protegido con contraseña?).") from exc

    try:
        pages = len(pdf)
        if pages > MAX_PAGES:
            raise DocumentoNoLegibleError(f"El PDF tiene {pages} páginas; el máximo es {MAX_PAGES}.")
        celdas: list[CeldaLayout] = []
        for idx in range(pages):
            page = pdf[idx]
            alto = float(page.get_height() or 842.0)
            textpage = page.get_textpage()
            n_rects = int(textpage.count_rects())
            for r_idx in range(n_rects):
                left, bottom, right, top = textpage.get_rect(r_idx)
                fragmento = textpage.get_text_bounded(left=left, bottom=bottom, right=right, top=top)
                limpio = " ".join((fragmento or "").split())
                if not limpio:
                    continue
                # Convert PDF bottom-up Y into top-down reading Y
                y_top = max(0.0, alto - float(top))
                y_bot = max(y_top, alto - float(bottom))
                celdas.append(
                    CeldaLayout(
                        pagina=idx + 1,
                        x0=float(left),
                        y0=y_top,
                        x1=float(right),
                        y1=y_bot,
                        texto=limpio,
                    )
                )
    finally:
        pdf.close()

    doc = reconstruir_layout_geometrico(celdas, paginas=pages)
    if len(doc.markdown) < 40:
        raise DocumentoEscaneadoError(
            "El PDF no contiene capa vectorial de texto (parece escaneado).",
            paginas=pages,
        )
    return doc


def extraer_documento_estructurado(data: bytes, filename: str) -> DocumentoEstructurado:
    """Parse `data` into a layout-aware `DocumentoEstructurado` (Markdown tables + bboxes)."""
    if data[:5] == b"%PDF-":
        try:
            docling_doc = _extraer_con_docling(data, filename)
        except DocumentoEscaneadoError:
            raise
        except Exception as exc:  # a PDF Docling cannot convert, or its models cannot be fetched (offline)
            logger.warning("Docling could not read %s (%s): falling back to the geometric extractor", filename, exc)
            docling_doc = None
        if docling_doc is not None:
            return docling_doc
        return _extraer_pdf_geometrico(data)

    if b"\x00" in data[:2000]:
        raise DocumentoNoLegibleError(
            f"Formato no admitido ({filename}). Sube un PDF, una imagen (PNG, JPEG, WebP) o un archivo de texto."
        )
    for encoding in ("utf-8", "latin-1"):
        try:
            bruto = data.decode(encoding).strip()
            return reconstruir_tablas_texto_alineado(bruto)
        except UnicodeDecodeError:
            continue
    raise DocumentoNoLegibleError("No se pudo leer el archivo como texto.")


def extract_text(data: bytes, filename: str) -> tuple[str, int]:
    """Return `(layout_markdown, pages)`. Preserves tables as Markdown instead of flat `get_text_range()`."""
    estructurado = extraer_documento_estructurado(data, filename)
    return estructurado.markdown, estructurado.paginas


def _envolver_esquema_vlm_bbox(esquema_dominio: dict[str, Any]) -> dict[str, Any]:
    """Augment a domain's image schema with `markdown_tabular` and `bloques_bbox` for single-pass VLM layout."""
    props_base = dict(esquema_dominio.get("properties") or {})
    req_base = list(esquema_dominio.get("required") or [])
    props_nuevas: dict[str, Any] = {
        **props_base,
        "markdown_tabular": {
            "type": "string",
            "description": (
                "Transcripción íntegra conservando tablas multicolumna en formato Markdown (`| Col | Val | Unidad |`)."
            ),
        },
        "bloques_bbox": {
            "type": "array",
            "description": "Celdas o bloques relevantes con sus coordenadas normalizadas [ymin, xmin, ymax, xmax] (0..1000).",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "pagina": {"type": "integer", "minimum": 1},
                    "bbox": {
                        "type": "array",
                        "items": {"type": "number"},
                        "minItems": 4,
                        "maxItems": 4,
                    },
                    "texto": {"type": "string"},
                },
                "required": ["pagina", "bbox", "texto"],
            },
        },
    }
    requeridos = list(dict.fromkeys([*req_base, "markdown_tabular", "bloques_bbox"]))
    return {
        "type": "object",
        "additionalProperties": bool(esquema_dominio.get("additionalProperties", False)),
        "properties": props_nuevas,
        "required": requeridos,
    }


def leer(
    provider: Any,
    *,
    filename: str,
    data: bytes,
    instrucciones: str,
    esquema: dict[str, Any],
    nombre_esquema: str,
    instrucciones_imagen: str,
    esquema_imagen: dict[str, Any],
    nombre_esquema_imagen: str,
    que_localizar: str,
    max_caracteres: int | None = None,
    max_paginas_escaneo: int = MAX_SCAN_PAGES,
    aviso_escaneo_largo: str | None = None,
) -> dict[str, Any]:
    """Read `data` preserving layout tables and bounding-box evidence in a SINGLE model call.

    * Digital PDFs / text files: parsed into layout-preserving Markdown (`DocumentoEstructurado`)
      and analyzed in 1 structured JSON model call.
    * Scans / images: analyzed in 1 multimodal VLM layout+bbox call (`markdown_tabular` +
      `bloques_bbox` + domain fields), eliminating the obsolete 2x full-PDF blind loop while
      providing grounded Markdown text (`texto`) and `bloques_bbox` for literal cell verification.
    """
    lectura_tipo: Literal["texto", "imagen"]
    imagen = tipo_de_imagen(data)
    adjunto: Attachment | None = None
    paginas = 1
    estructurado: DocumentoEstructurado | None = None

    if imagen is not None:
        adjunto = Attachment(imagen, data, filename)
    else:
        try:
            estructurado = extraer_documento_estructurado(data, filename)
            paginas = estructurado.paginas
        except DocumentoEscaneadoError as exc:
            if exc.paginas > max_paginas_escaneo:
                raise DocumentoNoLegibleError(
                    aviso_escaneo_largo
                    or (
                        f"El PDF está escaneado y tiene {exc.paginas} páginas; el máximo para documentos escaneados "
                        f"es {max_paginas_escaneo}."
                    )
                ) from exc
            adjunto = Attachment("application/pdf", data, filename)
            paginas = exc.paginas

    if adjunto is not None:
        lectura_tipo = "imagen"
        esquema_vlm = _envolver_esquema_vlm_bbox(esquema_imagen)
        sistema_vlm = (
            f"{instrucciones_imagen}\n\n"
            "Además de los campos solicitados, reconstruye todas las tablas multicolumna en formato Markdown "
            "(`markdown_tabular`) respetando filas, columnas y unidades exactas, y devuelve en `bloques_bbox` "
            "las coordenadas normalizadas `[ymin, xmin, ymax, xmax]` (escala 0..1000) de cada fila/celda clave."
        )
        raw_vlm = provider.complete_json(
            system=sistema_vlm,
            user=(
                f'El documento adjunto se llama "{filename}". Extrae su layout tabular con bounding boxes '
                f"y localiza {que_localizar}."
            ),
            schema=esquema_vlm,
            schema_name=nombre_esquema_imagen,
            attachments=[adjunto],
        )
        lectura_dict = dict(raw_vlm) if isinstance(raw_vlm, dict) else {}
        md_vlm = str(lectura_dict.get("markdown_tabular") or lectura_dict.get("transcripcion") or "").strip()
        if md_vlm and "transcripcion" not in lectura_dict:
            lectura_dict["transcripcion"] = md_vlm
        bloques = lectura_dict.get("bloques_bbox") if isinstance(lectura_dict.get("bloques_bbox"), list) else []
        return {
            "lectura": lectura_tipo,
            "paginas": paginas,
            "texto": md_vlm,
            "motor_layout": "vlm_bbox",
            "bloques_bbox": bloques,
            "lecturas": [lectura_dict],
        }

    assert estructurado is not None
    lectura_tipo = "texto"
    texto_md = estructurado.markdown
    cuerpo = texto_md[:max_caracteres] if max_caracteres is not None else texto_md
    raw = provider.complete_json(
        system=instrucciones,
        user=f'<documento nombre="{filename}" formato="markdown_layout">\n{cuerpo}\n</documento>',
        schema=esquema,
        schema_name=nombre_esquema,
    )
    return {
        "lectura": lectura_tipo,
        "paginas": paginas,
        "texto": texto_md,
        "motor_layout": estructurado.motor,
        "tablas": [t.a_dict() for t in estructurado.tablas],
        "lecturas": [raw if isinstance(raw, dict) else {}],
    }


__all__ = [
    "MAX_DOCUMENT_BYTES",
    "MAX_PAGES",
    "MAX_SCAN_PAGES",
    "CeldaLayout",
    "DocumentoEscaneadoError",
    "DocumentoEstructurado",
    "DocumentoNoLegibleError",
    "TablaReconstruida",
    "decode_upload",
    "extract_text",
    "extraer_documento_estructurado",
    "leer",
    "normalizar_pasaje",
    "reconstruir_layout_geometrico",
    "reconstruir_tablas_texto_alineado",
    "tipo_de_imagen",
]
