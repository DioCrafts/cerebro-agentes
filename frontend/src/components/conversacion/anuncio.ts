// What the conversation's live region says when an answer lands (Hilo.tsx), instead of a stopwatch.

import type { ChatTurn } from "../../lib/storage";

export function anuncioRespuesta(turno: ChatTurn): string {
  if (turno.errored) return "No se ha podido responder.";
  const n = turno.envelope.citations.length;
  return n === 0 ? "Respuesta lista, sin fuentes citadas." : `Respuesta lista, ${n} ${n === 1 ? "fuente" : "fuentes"}.`;
}
