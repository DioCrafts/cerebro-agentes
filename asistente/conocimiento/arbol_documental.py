"""Hierarchical Document Tree Navigation (`conocimiento.arbol_documental`).

Replaces flat blind-chunk RAG for long structured documents (rental contracts, mortgage
deeds, electricity bills/contracts, clinical discharge summaries, municipal ordinances,
consolidated statutes) with a deterministic structural tree:
* Parses Markdown headings (`#`, `##`), legal articles/clauses (`Artículo 14`, `CLÁUSULA TERCERA`,
  `Disposición adicional`), and numbered sections (`1.`, `2.1.`) into `NodoSeccionDocumental`.
* Offers `tabla_contenidos()` (compact index of titles + character counts) and
  `leer_seccion(seccion_id)` (full intact clause/article without mid-sentence chunk truncation),
  plus structural keyword navigation `localizar_secciones(consulta)`.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

_CABECERA_RE = re.compile(
    r"^(?:"
    r"(?P<md>#{1,4})\s+(?P<md_tit>.+)|"
    r"(?P<art>(?:ART[ÍI]CULO|Art[íi]culo|CL[ÁA]USULA|Cl[áa]usula|ESTIPULACI[ÓO]N|ANEXO|DISPOSICI[ÓO]N)\s+[^\n:.-]{1,50})[:.-]?\s*(?P<art_tit>.*)|"
    r"(?P<num>\d+(?:\.\d+){0,2})[.)]\s+(?P<num_tit>[A-ZÁÉÍÓÚÑ][^\n]{2,120})"
    r")$"
)


@dataclass(frozen=True)
class NodoSeccionDocumental:
    seccion_id: str
    nivel: int
    titulo: str
    contenido: str
    linea_inicio: int
    linea_fin: int


class ArbolDocumental:
    """Navigable hierarchical tree over any structured contract, report, or regulation."""

    def __init__(self, documento_id: str, titulo: str, secciones: tuple[NodoSeccionDocumental, ...]) -> None:
        self.documento_id = documento_id
        self.titulo = titulo
        self.secciones = secciones
        self._por_id = {s.seccion_id: s for s in secciones}

    @classmethod
    def desde_texto(cls, texto: str, *, documento_id: str = "doc", titulo: str = "Documento") -> ArbolDocumental:
        lineas = (texto or "").splitlines()
        bloques: list[tuple[int, str, int, list[str]]] = []
        actual_nivel = 1
        actual_titulo = "Preámbulo / Encabezado"
        actual_inicio = 1
        actual_lineas: list[str] = []

        for idx, linea in enumerate(lineas, start=1):
            limpia = linea.strip()
            m = _CABECERA_RE.match(limpia) if limpia else None
            if m:
                if actual_lineas or bloques:
                    bloques.append((actual_nivel, actual_titulo, actual_inicio, actual_lineas))
                if m.group("md"):
                    actual_nivel = len(m.group("md"))
                    actual_titulo = m.group("md_tit").strip()
                elif m.group("art"):
                    actual_nivel = 2
                    extra = m.group("art_tit").strip()
                    actual_titulo = f"{m.group('art').strip()}: {extra}" if extra else m.group("art").strip()
                else:
                    puntos = m.group("num").count(".")
                    actual_nivel = 1 + puntos
                    actual_titulo = f"{m.group('num')} {m.group('num_tit').strip()}"
                actual_inicio = idx
                actual_lineas = [linea]
            else:
                actual_lineas.append(linea)

        if actual_lineas:
            bloques.append((actual_nivel, actual_titulo, actual_inicio, actual_lineas))

        nodos: list[NodoSeccionDocumental] = []
        for i, (nivel, tit, ini, contenido_lineas) in enumerate(bloques, start=1):
            cuerpo = "\n".join(contenido_lineas).strip()
            if not cuerpo:
                continue
            nodos.append(
                NodoSeccionDocumental(
                    seccion_id=f"S{i}",
                    nivel=nivel,
                    titulo=tit[:160],
                    contenido=cuerpo,
                    linea_inicio=ini,
                    linea_fin=ini + len(contenido_lineas) - 1,
                )
            )
        return cls(documento_id=documento_id, titulo=titulo, secciones=tuple(nodos))

    def tabla_contenidos(self) -> list[dict[str, object]]:
        """Compact TOC so an agent inspects structure first before reading full clauses."""
        return [
            {
                "seccion_id": s.seccion_id,
                "nivel": s.nivel,
                "titulo": s.titulo,
                "caracteres": len(s.contenido),
                "lineas": f"{s.linea_inicio}-{s.linea_fin}",
            }
            for s in self.secciones
        ]

    def leer_seccion(self, seccion_id: str) -> NodoSeccionDocumental | None:
        return self._por_id.get(seccion_id.strip().upper())

    def localizar_secciones(self, consulta: str, *, limite: int = 5) -> list[NodoSeccionDocumental]:
        terminos = [t for t in re.findall(r"[a-záéíóúüñ0-9]{3,}", (consulta or "").lower())]
        if not terminos:
            return list(self.secciones[:limite])
        puntuadas: list[tuple[int, int, NodoSeccionDocumental]] = []
        for idx, s in enumerate(self.secciones):
            tit_low = s.titulo.lower()
            cuerpo_low = s.contenido.lower()
            score = sum(3 if t in tit_low else (1 if t in cuerpo_low else 0) for t in terminos)
            if score > 0:
                puntuadas.append((score, -idx, s))
        puntuadas.sort(reverse=True)
        return [s for _sc, _i, s in puntuadas[: max(1, limite)]]


__all__ = ["ArbolDocumental", "NodoSeccionDocumental"]
