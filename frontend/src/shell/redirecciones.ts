// Links from before the five destinations: `/?panel=<id>` (push notices already sent, the installed app's old
// shortcuts, bookmarks). On load the URL is replaced by the panel's new place (its `ruta` in the registry), without a
// history entry, so Back still leaves the app. Table: docs/ui/arbol-navegacion.md, «Enlaces antiguos».

import { rutaDePanel } from "../paneles/registro";

/** Ids that are not panels of the registry any more, or never were (privacidad belongs to the account gate). */
const OTRAS: Record<string, string> = {
  // Notices with a deadline are things to do: Hoy shows them in «Vence pronto» and «Novedades».
  avisos: "/hoy",
  modulos: "/areas",
  privacidad: "/tu/privacidad",
};

/**
 * The path an old link goes to now, keeping its other query parameters (`?correo=` back from Google), or null when
 * the URL is not an old link. `search` is `window.location.search`.
 */
export function destinoDeEnlaceAntiguo(pathname: string, search: string): string | null {
  const parametros = new URLSearchParams(search);
  const panel = parametros.get("panel");
  const raiz = pathname === "/" || pathname === "/index.html";
  if (panel === null && !raiz) return null;
  parametros.delete("panel");
  let destino = "/hoy";
  if (panel !== null) destino = OTRAS[panel] ?? rutaDePanel(panel) ?? "/hoy";
  // Back from Google's consent screen (the mail module): Gmail is a connection of the account.
  if (parametros.has("correo") && (panel === null || panel === "modulos")) destino = "/tu/conexiones";
  const resto = parametros.toString();
  return resto ? `${destino}?${resto}` : destino;
}

/** Replace an old link in the address bar by its new place (main.tsx, before the first render). */
export function redirigirEnlaceAntiguo(): void {
  try {
    const destino = destinoDeEnlaceAntiguo(window.location.pathname, window.location.search);
    if (destino !== null) window.history.replaceState(window.history.state, "", `${destino}${window.location.hash}`);
  } catch {
    // The shell falls back to Hoy on an unknown path.
  }
}
