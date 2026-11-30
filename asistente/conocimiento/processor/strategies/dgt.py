"""Ingesta estructural directa con lxml para Consultas Vinculantes de la DGT (``Vxxxx-xx``), sin Docling.

Extrae número de consulta, órgano, fecha de salida, normativa comentada y cuerpo (descripción de hechos, cuestión
planteada y contestación) directamente del HTML/JSON de PETETE, anteponiendo una cabecera sintética determinista antes
de generar el embedding:

``[Norma: Consulta Vinculante DGT V0058-25 | Preceptos: Art. 20 LIRPF | Vigencia: 2025-01-24..vigente | Ámbito: Estatal]``
"""

from __future__ import annotations

from collections.abc import Sequence
import json
import logging
from pathlib import Path
import re

from asistente.conocimiento.boe.bloques import MAX_CARACTERES, _limpio, _partir_parrafo, _texto_de
from asistente.conocimiento.fragmento import FragmentoRecuperado
from asistente.conocimiento.processor.strategies.base import IngestStrategy

logger = logging.getLogger(__name__)

_SONDA_BYTES = 64 * 1024
_NUM_CONSULTA_RE = re.compile(r"\b([VN]\d{4}-\d{2})\b", re.IGNORECASE)
_FECHA_ES_RE = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})\b")
_FECHA_ISO_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_PRECEPTO_CORTO_RE = re.compile(
    r"\b(?:art(?:[íi]culo)?s?\.?\s*\d+(?:\.\d+)?(?:\s*(?:bis|ter))?(?:\s+[A-Z]{3,8})?|(?:LIRPF|LIVA|LIS|LGT|RIRPF)\s+art\.?\s*\d+)",
    re.IGNORECASE,
)


def cabecera_contextual_dgt(
    numero: str,
    *,
    normativa: str = "",
    fecha: str = "",
    organo: str = "DGT",
) -> str:
    """Construye la cabecera sintética determinista para una consulta de la Dirección General de Tributos."""
    tipo = "Consulta Vinculante" if numero.upper().startswith("V") else "Consulta DGT"
    partes = [f"Norma: {tipo} {organo} {numero.upper()}"]
    if normativa:
        m = _PRECEPTO_CORTO_RE.findall(normativa)
        resumen_norma = ", ".join(dict.fromkeys(p.strip() for p in m[:3])) if m else _limpio(normativa)[:70]
        if resumen_norma:
            partes.append(f"Preceptos: {resumen_norma}")
    vigencia = f"{fecha}..vigente" if fecha else "vigente"
    partes.append(f"Vigencia: {vigencia}")
    partes.append("Ámbito: Estatal")
    return f"[{' | '.join(partes)}]"


def _extraer_fecha_iso(texto: str) -> str:
    m_iso = _FECHA_ISO_RE.search(texto)
    if m_iso:
        return m_iso.group(1)
    m_es = _FECHA_ES_RE.search(texto)
    if m_es:
        return f"{m_es.group(3)}-{m_es.group(2)}-{m_es.group(1)}"
    return ""


class DgtConsultaStrategy(IngestStrategy):
    """Parsea consultas vinculantes de la DGT con lxml sin pasar por Docling."""

    strategy_id = "dgt-lxml-contextual-v1"

    def probe(self, file_path: str) -> bool:
        ruta = Path(file_path)
        if ruta.suffix.lower() not in (".html", ".htm"):
            return False
        if _NUM_CONSULTA_RE.search(ruta.stem):
            return True
        try:
            with open(file_path, "rb") as fh:
                muestra = fh.read(_SONDA_BYTES).decode("utf-8", errors="ignore")
        except OSError:
            return False
        return ("petete.tributos.hacienda.gob.es" in muestra or "NUM-CONSULTA" in muestra) and bool(
            _NUM_CONSULTA_RE.search(muestra)
        )

    def parse(self, file_path: str) -> Sequence[FragmentoRecuperado]:
        from lxml import html as lhtml

        ruta = Path(file_path)
        sidecar = ruta.with_suffix(".json")
        meta_sidecar: dict[str, str] = {}
        if sidecar.exists():
            try:
                raw_json = json.loads(sidecar.read_text(encoding="utf-8"))
                if isinstance(raw_json, dict):
                    meta_sidecar = {k: str(v) for k, v in raw_json.items() if v is not None}
            except (OSError, ValueError):
                pass

        try:
            raiz = lhtml.fromstring(ruta.read_bytes())
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("No se pudo parsear consulta DGT %s con lxml: %s", file_path, exc)
            return []

        texto_completo = _texto_de(raiz)
        m_num = _NUM_CONSULTA_RE.search(meta_sidecar.get("numero", "") or ruta.stem or texto_completo)
        if m_num is None:
            return []
        numero = m_num.group(1).upper()
        fecha = _extraer_fecha_iso(meta_sidecar.get("fecha", "") or texto_completo[:2500])
        normativa = meta_sidecar.get("normativa", "")
        if not normativa:
            nodos_norma = raiz.xpath('//*[contains(translate(text(), "normativa", "NORMATIVA"), "NORMATIVA")]/following::*[1]')
            if nodos_norma:
                normativa = _texto_de(nodos_norma[0])[:240]

        prefijo = cabecera_contextual_dgt(numero, normativa=normativa, fecha=fecha)
        parrafos = [_texto_de(p) for p in raiz.xpath("//p | //div[contains(@class, 'campo')] | //dd")]
        parrafos = [p for p in parrafos if len(p) >= 20]
        if not parrafos and texto_completo:
            parrafos = [texto_completo]

        bloques_texto: list[str] = []
        actual = ""
        for p in parrafos:
            for pieza in [p] if len(p) <= MAX_CARACTERES else _partir_parrafo(p, MAX_CARACTERES):
                if actual and len(actual) + 1 + len(pieza) > MAX_CARACTERES:
                    bloques_texto.append(actual)
                    actual = pieza
                else:
                    actual = f"{actual}\n{pieza}".strip() if actual else pieza
        if actual:
            bloques_texto.append(actual)

        url = meta_sidecar.get("url") or f"https://petete.tributos.hacienda.gob.es/consultas?num={numero}"
        fragmentos: list[FragmentoRecuperado] = []
        for idx, cuerpo in enumerate(bloques_texto):
            metadatos = {
                "chunk_id": f"DGT:{numero}:{fecha or 'vigente'}:{idx}",
                "source_file": file_path,
                "source_url": url,
                "source_authority": "Dirección General de Tributos (DGT)",
                "source_type": "consulta_vinculante" if numero.startswith("V") else "consulta_dgt",
                "title": f"Consulta Vinculante {numero}",
                "section": normativa[:120] if normativa else "Contestación vinculante",
                "numero_consulta": numero,
                "vigente_desde": fecha,
                "cabecera_contextual": prefijo,
                "_strategy_id": self.strategy_id,
            }
            fragmentos.append(
                FragmentoRecuperado(
                    texto=f"{prefijo}\nDGT · {numero}\n{cuerpo}",
                    metadatos=metadatos,
                )
            )
        return fragmentos


__all__ = ["DgtConsultaStrategy", "cabecera_contextual_dgt"]
