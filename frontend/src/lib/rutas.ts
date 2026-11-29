// Where the user is lives in the URL's path (docs/ui/arbol-navegacion.md): `/hoy`, `/c/<id>`, `/encargos/<tipo>`,
// `/areas/<area>/<pestaña>[/<calculadora>]` and `/tu/<sección>[/<sub>]`. Every place can be linked to, opened in a
// new tab and reached with Back and Forward.
//
// There is no router library: the path is read with useSyncExternalStore and changed with the History API. A link
// from the app pushes an entry marked as ours, so «volver» can go back instead of stacking entries; one that came
// from outside (a push notice, a bookmark) is replaced.

import { useMemo, useSyncExternalStore } from "react";

export type PestanaArea = "resumen" | "calcular" | "datos" | "ajustes";
export type SeccionTu = "lo-que-se" | "conexiones" | "avisos" | "privacidad" | "calidad";

export const AREAS_RUTA = ["dinero", "casa", "impuestos"] as const;
export type AreaRuta = (typeof AREAS_RUTA)[number];
export const PESTANAS_AREA: PestanaArea[] = ["resumen", "calcular", "datos", "ajustes"];
export const SECCIONES_TU: SeccionTu[] = ["lo-que-se", "conexiones", "avisos", "privacidad", "calidad"];
export const SUB_LO_QUE_SE = ["datos", "preferencias", "recuerdos"] as const;
export type SubLoQueSe = (typeof SUB_LO_QUE_SE)[number];

export type Ruta =
  | { destino: "hoy"; hoja: "avisos" | null }
  | { destino: "preguntar"; conversacion: string | null }
  | { destino: "encargos"; tipo: string | null }
  | { destino: "areas"; area: AreaRuta | null; pestana: PestanaArea; calculadora: string | null }
  | { destino: "tu"; seccion: SeccionTu | null; sub: SubLoQueSe | null };

export type Destino = Ruta["destino"];

const SEGMENTO = /^[a-z][a-z0-9-]{0,40}$/;
const ID_CONVERSACION = /^[A-Za-z0-9_-]{1,80}$/;

function incluye<T extends string>(lista: readonly T[], valor: string | undefined): valor is T {
  return valor !== undefined && (lista as readonly string[]).includes(valor);
}

/** The place a path names, or null when it names none (the app then goes to Hoy). */
export function leerRuta(pathname: string): Ruta | null {
  const partes = pathname.split("/").filter(Boolean).map((p) => {
    try {
      return decodeURIComponent(p);
    } catch {
      return "";
    }
  });
  const [raiz, a, b, c, ...resto] = partes;
  if (resto.length > 0) return null;
  switch (raiz) {
    case "hoy":
      if (a === undefined) return { destino: "hoy", hoja: null };
      return a === "avisos" && b === undefined ? { destino: "hoy", hoja: "avisos" } : null;
    case "c":
      if (a === undefined) return { destino: "preguntar", conversacion: null };
      return ID_CONVERSACION.test(a) && b === undefined ? { destino: "preguntar", conversacion: a } : null;
    case "encargos":
      if (a === undefined) return { destino: "encargos", tipo: null };
      return SEGMENTO.test(a) && b === undefined ? { destino: "encargos", tipo: a } : null;
    case "areas": {
      if (a === undefined) return { destino: "areas", area: null, pestana: "resumen", calculadora: null };
      if (!incluye(AREAS_RUTA, a)) return null;
      if (b === undefined) return { destino: "areas", area: a, pestana: "resumen", calculadora: null };
      if (!incluye(PESTANAS_AREA, b)) return null;
      if (c === undefined) return { destino: "areas", area: a, pestana: b, calculadora: null };
      return b === "calcular" && SEGMENTO.test(c) ? { destino: "areas", area: a, pestana: b, calculadora: c } : null;
    }
    case "tu": {
      if (a === undefined) return { destino: "tu", seccion: null, sub: null };
      if (!incluye(SECCIONES_TU, a)) return null;
      if (b === undefined) return { destino: "tu", seccion: a, sub: null };
      return a === "lo-que-se" && incluye(SUB_LO_QUE_SE, b) && c === undefined ? { destino: "tu", seccion: a, sub: b } : null;
    }
    default:
      return null;
  }
}

/** The path of a place (the inverse of leerRuta). */
export function rutaAHref(ruta: Ruta): string {
  switch (ruta.destino) {
    case "hoy":
      return ruta.hoja ? `/hoy/${ruta.hoja}` : "/hoy";
    case "preguntar":
      return ruta.conversacion ? `/c/${encodeURIComponent(ruta.conversacion)}` : "/c";
    case "encargos":
      return ruta.tipo ? `/encargos/${ruta.tipo}` : "/encargos";
    case "areas":
      if (!ruta.area) return "/areas";
      return `/areas/${ruta.area}/${ruta.pestana}${ruta.calculadora ? `/${ruta.calculadora}` : ""}`;
    case "tu":
      if (!ruta.seccion) return "/tu";
      return `/tu/${ruta.seccion}${ruta.sub ? `/${ruta.sub}` : ""}`;
  }
}

export const RUTA_INICIO: Ruta = { destino: "hoy", hoja: null };

// Marks the history entries this module pushed.
const MARCA = "cerebroRuta";
const oyentes = new Set<() => void>();

function avisar() {
  for (const oyente of oyentes) oyente();
}

function suscribir(oyente: () => void): () => void {
  oyentes.add(oyente);
  window.addEventListener("popstate", oyente);
  return () => {
    oyentes.delete(oyente);
    window.removeEventListener("popstate", oyente);
  };
}

function rutaActual(): string {
  return window.location.pathname;
}

/** The place on screen (an unknown path reads as Hoy; the shell then replaces the URL). */
export function useRuta(): { ruta: Ruta; conocida: boolean } {
  const pathname = useSyncExternalStore(suscribir, rutaActual, () => "/hoy");
  return useMemo(() => {
    const ruta = leerRuta(pathname);
    return { ruta: ruta ?? RUTA_INICIO, conocida: ruta !== null };
  }, [pathname]);
}

function nuestra(): boolean {
  const estado = window.history.state as Record<string, unknown> | null;
  return Boolean(estado && estado[MARCA]);
}

/**
 * Go to `destino` (a path, optionally with a query). The query of the current URL is dropped: parameters like
 * `?correo=` are read once, on the page they were meant for. `reemplazar`: change the URL without a new entry.
 */
export function navegar(destino: string | Ruta, { reemplazar = false }: { reemplazar?: boolean } = {}): void {
  const href = typeof destino === "string" ? destino : rutaAHref(destino);
  const actual = `${window.location.pathname}${window.location.search}`;
  if (href === actual) return;
  if (reemplazar) window.history.replaceState(window.history.state, "", href);
  else window.history.pushState({ [MARCA]: true }, "", href);
  window.scrollTo?.(0, 0);
  avisar();
}

/** Back to where the user came from if the app brought them here, or to `porDefecto` (a sheet reached by a link). */
export function volver(porDefecto: string | Ruta): void {
  if (nuestra()) {
    window.history.back();
    return;
  }
  navegar(porDefecto, { reemplazar: true });
}

/** A plain left click without modifiers: the app handles it; anything else is left to the browser (new tab…). */
export function clicNormal(e: { button: number; metaKey: boolean; ctrlKey: boolean; shiftKey: boolean; altKey: boolean }): boolean {
  return e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey;
}

/** onClick for an <a href> of the app: navigates without reloading on a plain click. */
export function alPulsarEnlace(href: string, antes?: () => void) {
  return (e: { button: number; metaKey: boolean; ctrlKey: boolean; shiftKey: boolean; altKey: boolean; preventDefault: () => void }) => {
    if (!clicNormal(e)) return;
    e.preventDefault();
    antes?.();
    navegar(href);
  };
}
