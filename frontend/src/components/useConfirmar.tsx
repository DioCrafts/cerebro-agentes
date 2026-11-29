// The app's confirmation dialog, on Primer's useConfirm: buttons in Spanish and the keyboard focus on «Cancelar».
//
// Primer focuses the confirm button unless the dialog is of type "danger", so with a "primary" dialog two presses
// of Enter (one on the button that opens it, one on the dialog) ran the action. Here the focus always starts on
// cancel: Enter closes the dialog and nothing happens.
//
//   useConfirmar()       — any question with a consequence: delete, sign out, switch off (see ZonaPeligro.tsx).
//   useConfirmarAccion() — a pending ACTION (an effect outside the app) in «Áreas», «Tareas» and the review card:
//                          one title, one button and the summary of what will be done.

import type { ReactNode } from "react";
import { useCallback } from "react";

import { useConfirm } from "../ui";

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
