"""Visual Set-of-Marks (SoM) overlay and multimodal grounding for the browser agent (`capacidades/navegador/som.py`).

Injects high-contrast numbered badges (`[#1]`, `[#2]`, ...) over live DOM + open Shadow DOM
interactive controls, images, floorplans, SVG charts, and HTML5 Canvas widgets; captures an
annotated PNG screenshot (`Attachment("image/png", ...)`), strips the temporary visual badges
immediately so the live page stays clean, and keeps `data-som-mark="N"` attributes so the
agent can act deterministically on visual marks even when a portal uses Canvas or poorly-labeled
Shadow DOM nodes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from asistente.capacidades.navegador.instantanea import redactar
from asistente.nucleo.agent.providers.base import Attachment

MAX_MARCAS_SOM = 120

JS_INYECTAR_SOM = """
(maxMarcas) => {
  const OVERLAY_ID = "__cerebro_som_overlay__";
  const prev = document.getElementById(OVERLAY_ID);
  if (prev) prev.remove();

  // Clear stale data-som-mark attributes across document and open shadow roots
  const limpiarRaiz = (root) => {
    for (const el of Array.from(root.querySelectorAll("[data-som-mark]"))) {
      el.removeAttribute("data-som-mark");
    }
    for (const host of Array.from(root.querySelectorAll("*"))) {
      if (host.shadowRoot) limpiarRaiz(host.shadowRoot);
    }
  };
  limpiarRaiz(document);

  const SELECTOR = [
    "button",
    "a[href]",
    "input:not([type=hidden])",
    "select",
    "textarea",
    "[role=button]",
    "[role=link]",
    "[role=tab]",
    "[role=menuitem]",
    "[role=checkbox]",
    "[role=radio]",
    "[role=combobox]",
    "canvas",
    "svg",
    "img",
    "[onclick]"
  ].join(",");

  const candidatos = [];
  const recolectar = (root, enShadow) => {
    for (const el of Array.from(root.querySelectorAll(SELECTOR))) {
      candidatos.push({ el, enShadow });
    }
    for (const host of Array.from(root.querySelectorAll("*"))) {
      if (host.shadowRoot) recolectar(host.shadowRoot, true);
    }
  };
  recolectar(document, false);

  const overlay = document.createElement("div");
  overlay.id = OVERLAY_ID;
  overlay.setAttribute("aria-hidden", "true");
  Object.assign(overlay.style, {
    position: "fixed",
    inset: "0",
    pointerEvents: "none",
    zIndex: "2147483647",
    margin: "0",
    padding: "0"
  });
  document.documentElement.appendChild(overlay);

  const marcas = [];
  const vistos = new Set();
  const vw = Math.max(window.innerWidth || 1280, 1);
  const vh = Math.max(window.innerHeight || 800, 1);

  for (const { el, enShadow } of candidatos) {
    if (marcas.length >= maxMarcas) break;
    if (vistos.has(el)) continue;
    vistos.add(el);

    const style = window.getComputedStyle(el);
    if (!style || style.display === "none" || style.visibility === "hidden" || parseFloat(style.opacity || "1") < 0.05) {
      continue;
    }
    const rect = el.getBoundingClientRect();
    if (!rect || rect.width < 8 || rect.height < 8) continue;
    if (rect.bottom < 0 || rect.right < 0 || rect.top > vh || rect.left > vw) continue;

    const tag = (el.tagName || "").toLowerCase();
    // Skip tiny decorative images/SVGs unless interactive
    if ((tag === "img" || tag === "svg") && rect.width < 48 && rect.height < 48 && !el.closest("a,button,[role=button]")) {
      continue;
    }

    const numero = marcas.length + 1;
    el.setAttribute("data-som-mark", String(numero));

    const rol = (el.getAttribute("role") || tag || "elemento").toLowerCase();
    const etiquetaCruda = (
      el.getAttribute("aria-label") ||
      el.getAttribute("alt") ||
      el.getAttribute("title") ||
      el.innerText ||
      el.textContent ||
      el.getAttribute("placeholder") ||
      ""
    ).replace(/\\s+/g, " ").trim().slice(0, 100);

    // Visual bounding box + badge
    const box = document.createElement("div");
    const esVisual = tag === "canvas" || tag === "img" || tag === "svg";
    const color = esVisual ? "#0ea5e9" : "#dc2626";
    Object.assign(box.style, {
      position: "fixed",
      left: `${Math.max(0, Math.round(rect.left))}px`,
      top: `${Math.max(0, Math.round(rect.top))}px`,
      width: `${Math.round(rect.width)}px`,
      height: `${Math.round(rect.height)}px`,
      border: `2px solid ${color}`,
      boxSizing: "border-box",
      pointerEvents: "none"
    });
    const badge = document.createElement("span");
    badge.textContent = `#${numero}`;
    Object.assign(badge.style, {
      position: "absolute",
      left: "0px",
      top: rect.top >= 18 ? "-18px" : "0px",
      background: color,
      color: "#ffffff",
      font: "bold 11px/14px monospace",
      padding: "1px 4px",
      borderRadius: "2px",
      whiteSpace: "nowrap"
    });
    box.appendChild(badge);
    overlay.appendChild(box);

    marcas.push({
      marca: numero,
      tag,
      rol,
      etiqueta: etiquetaCruda,
      bbox: [Math.round(rect.left), Math.round(rect.top), Math.round(rect.width), Math.round(rect.height)],
      shadow_dom: Boolean(enShadow)
    });
  }
  return marcas;
}
"""

JS_LIMPIAR_SOM = """
() => {
  const prev = document.getElementById("__cerebro_som_overlay__");
  if (prev) prev.remove();
}
"""


@dataclass(frozen=True)
class MarcaVisual:
    """One visual Set-of-Marks badge grounded to a live DOM / Shadow DOM node."""

    marca: int
    tag: str
    rol: str
    etiqueta: str
    bbox: tuple[int, int, int, int]
    shadow_dom: bool = False

    def linea_catalogo(self) -> str:
        x, y, w, h = self.bbox
        sombra = " shadow-dom" if self.shadow_dom else ""
        etiq = f' "{self.etiqueta}"' if self.etiqueta else ""
        return f"[#{self.marca}] {self.rol}{sombra}{etiq} @({x},{y},{w}x{h})"


@dataclass(frozen=True)
class InstantaneaSoM:
    """Multimodal Set-of-Marks snapshot: numbered visual badges + annotated PNG attachment."""

    marcas: dict[int, MarcaVisual]
    adjunto_png: Attachment | None
    leyenda: str

    def nombre_de_marca(self, marca: int) -> str:
        item = self.marcas.get(marca)
        if item is None:
            return ""
        return f"#{item.marca} ({item.rol}{' «' + item.etiqueta + '»' if item.etiqueta else ''})"


def parsear_marcas_som(crudas: Any, *, enmascarar: bool = True) -> dict[int, MarcaVisual]:
    """Normalize and redact raw `JS_INYECTAR_SOM` output deterministically."""
    marcas: dict[int, MarcaVisual] = {}
    if not isinstance(crudas, list):
        return marcas
    for item in crudas[:MAX_MARCAS_SOM]:
        if not isinstance(item, dict):
            continue
        try:
            num = int(item.get("marca") or 0)
        except (TypeError, ValueError):
            continue
        if num <= 0:
            continue
        bbox_raw = item.get("bbox")
        if isinstance(bbox_raw, list) and len(bbox_raw) == 4:
            bbox = (int(bbox_raw[0]), int(bbox_raw[1]), int(bbox_raw[2]), int(bbox_raw[3]))
        else:
            bbox = (0, 0, 0, 0)
        etiq = str(item.get("etiqueta") or "").strip()[:100]
        if enmascarar and etiq:
            etiq = redactar(etiq)
        marcas[num] = MarcaVisual(
            marca=num,
            tag=str(item.get("tag") or "div")[:24],
            rol=str(item.get("rol") or "elemento")[:32],
            etiqueta=etiq,
            bbox=bbox,
            shadow_dom=bool(item.get("shadow_dom", False)),
        )
    return marcas


def capturar_set_of_marks(
    pagina: Any,
    *,
    paso: int,
    mascaras: list[Any] | None = None,
    max_marcas: int = MAX_MARCAS_SOM,
) -> InstantaneaSoM:
    """Inject visual Set-of-Marks badges, capture PNG screenshot, and remove the visual overlay."""
    marcas: dict[int, MarcaVisual] = {}
    png_bytes: bytes | None = None
    try:
        crudas = pagina.evaluate(JS_INYECTAR_SOM, max_marcas)
        marcas = parsear_marcas_som(crudas, enmascarar=True)
        kwargs_shot: dict[str, Any] = {"type": "png", "full_page": False}
        if mascaras:
            kwargs_shot["mask"] = mascaras
        raw_shot = pagina.screenshot(**kwargs_shot)
        if isinstance(raw_shot, (bytes, bytearray)) and raw_shot:
            png_bytes = bytes(raw_shot)
    except Exception:
        # Headless stubs or restricted pages degrade gracefully to whatever marks/screenshot succeeded
        pass
    finally:
        try:
            pagina.evaluate(JS_LIMPIAR_SOM)
        except Exception:
            pass

    adjunto = Attachment("image/png", png_bytes, f"som_paso_{paso}.png") if png_bytes else None
    leyenda = "\n".join(m.linea_catalogo() for m in marcas.values())
    return InstantaneaSoM(marcas=marcas, adjunto_png=adjunto, leyenda=leyenda)


__all__ = [
    "JS_INYECTAR_SOM",
    "JS_LIMPIAR_SOM",
    "MAX_MARCAS_SOM",
    "InstantaneaSoM",
    "MarcaVisual",
    "capturar_set_of_marks",
    "parsear_marcas_som",
]
