// The app's one way of confirming, in three levels by what is at stake (rediseño, «Patrones comunes»):
//
//   1. It can be undone inside the app (reject a proposal, mark a step done, skip it, delete a figure):
//      no question. It is done at once and «Deshacer» stays 10 s, read out by a live region.
//        const hacer = useDeshacer();  hacer({ mensaje: "Propuesta rechazada", aplicar: () => rechazar(id) })
//   2. Something leaves the app but can be undone (a Gmail draft, an appointment that can be cancelled):
//      a side sheet with what leaves, where to, who proposed it and how to undo it; the main button acts.
//        const confirmarSalida = useConfirmarSalida();  await confirmarSalida({ titulo, sale, … })
//   3. It cannot be undone, or it costs money (send, pay, cancel a service, stop a browser task): a
//      dialog with the consequences and the focus on «Cancelar».
//        const confirmar = useConfirmar();  await confirmar(título, explicación, botón)
//        useConfirmarAccion() — a pending ACTION (an effect outside the app) whose reversibility the
//        server does not tell yet: treated as level 3.
//
// Primer focuses the confirm button unless the dialog is of type "danger", so with a "primary" dialog two
// presses of Enter (one on the button that opens it, one on the dialog) ran the action. Level 3 always
// starts on «Cancelar»: Enter closes the dialog and nothing happens.
//
// <Confirmaciones /> (Confirmaciones.tsx, mounted once at the root in main.tsx) draws the level-2 sheet and the «Deshacer» region.

import type { ReactNode } from "react";
import { useCallback, useSyncExternalStore } from "react";

import { useConfirm } from "../ui";

export { useDeshacer } from "../ui";

// ---- Level 3 ---------------------------------------------------------------------------------------------

/** `confirmar(título, explicación, botón)` → true if the user pressed the button. */
export function useConfirmar() {
  const confirm = useConfirm();
  return useCallback(
    (titulo: string, contenido: ReactNode, boton: string, tipo: "danger" | "primary" = "danger") =>
      confirm({
        title: titulo,
        content: contenido,
        confirmButtonContent: boton,
        cancelButtonContent: "Cancelar",
        confirmButtonType: tipo,
        overrideButtonFocus: "cancel",
      }),
    [confirm],
  );
}

export const TITULO_CONFIRMAR_ACCION = "¿Ejecutar esta acción ahora?";
export const BOTON_CONFIRMAR_ACCION = "Sí, ejecutarla ahora";

/** `confirmarAccion(resumen)` → true if the user asked to run the pending action the summary describes. */
export function useConfirmarAccion() {
  const confirmar = useConfirmar();
  return useCallback(
    (resumen: string) =>
      confirmar(
        TITULO_CONFIRMAR_ACCION,
        <div className="flex flex-col gap-2">
          <p className="m-0 whitespace-pre-wrap break-words rounded-medium border border-border-default bg-canvas-muted p-2">{resumen}</p>
          <p className="m-0 text-fg-muted">Tiene efectos fuera de la app. Si cancelas, la acción sigue pendiente.</p>
        </div>,
        BOTON_CONFIRMAR_ACCION,
        "primary",
      ),
    [confirmar],
  );
}

// ---- Level 2 ---------------------------------------------------------------------------------------------

export interface Salida {
  /** The question, e.g. «¿Guardar este borrador en Gmail?». */
  titulo: string;
  /** What leaves the app, as the person will see it out there (the draft, the appointment…). */
  sale: ReactNode;
  /** Where it goes: «Tu Gmail, carpeta Borradores». */
  destino: string;
  /** Who proposed it: «El área Correo, al leer el aviso de Iberdrola». */
  propuesto?: string;
  /** How it is undone out there: «Bórralo en Gmail; no se envía nada». */
  comoSeDeshace: string;
  /** The main button: «Guardar el borrador». */
  boton: string;
}

interface SalidaAbierta {
  salida: Salida;
  resolver: (si: boolean) => void;
}

let abierta: SalidaAbierta | null = null;
const oyentesSalida = new Set<() => void>();

function avisarSalida(nueva: SalidaAbierta | null) {
  abierta = nueva;
  for (const oyente of oyentesSalida) oyente();
}

function suscribirSalida(oyente: () => void) {
  oyentesSalida.add(oyente);
  return () => {
    oyentesSalida.delete(oyente);
  };
}

/** `confirmarSalida(salida)` → true if the person pressed the main button. Needs <Confirmaciones /> mounted. */
export function useConfirmarSalida() {
  return useCallback(
    (salida: Salida) =>
      new Promise<boolean>((resolve) => {
        abierta?.resolver(false);
        avisarSalida({ salida, resolver: resolve });
      }),
    [],
  );
}

/** The sheet open now, if any (Confirmaciones.tsx draws it). */
export function useSalidaAbierta(): Salida | null {
  return useSyncExternalStore(suscribirSalida, () => abierta?.salida ?? null, () => abierta?.salida ?? null);
}

/** Close the sheet: `si` = the person pressed the main button. */
export function cerrarSalida(si: boolean) {
  const actual = abierta;
  avisarSalida(null);
  actual?.resolver(si);
}
