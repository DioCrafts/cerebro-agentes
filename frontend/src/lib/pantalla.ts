// What kind of screen the app is on, for what changes with it: on a touch screen or a narrow one, Enter in
// the text box adds a line and the message goes with the button (the on-screen keyboard has no Shift+Enter
// worth the name, and a stray Enter must not send half a question).

import { useSyncExternalStore } from "react";

/** A finger as the main pointer, or a window narrower than a tablet. */
export const CONSULTA_TACTIL_O_ESTRECHA = "(pointer: coarse), (max-width: 767px)";

function consulta(): MediaQueryList | null {
  return typeof window !== "undefined" && typeof window.matchMedia === "function" ? window.matchMedia(CONSULTA_TACTIL_O_ESTRECHA) : null;
}

function suscribir(avisar: () => void): () => void {
  const mq = consulta();
  mq?.addEventListener?.("change", avisar);
  return () => mq?.removeEventListener?.("change", avisar);
}

/** True on a touch screen or a narrow window (re-renders when that changes). */
export function usePantallaTactilOEstrecha(): boolean {
  return useSyncExternalStore(
    suscribir,
    () => consulta()?.matches ?? false,
    () => false,
  );
}
