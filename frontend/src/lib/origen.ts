// Where a fact of the account came from, in a few words: «lo dijiste el 12 nov 2026», «certificado de retenciones,
// 3 nov 2026». The calculators show it next to each figure they start from, so the person can tell a figure they
// typed from one Cerebro read in a document or inferred from the chat. No React here.

import type { Fact } from "../api";
import { fecha } from "./formato";

/** Prefix of `source` for a figure confirmed from a document (PUT /cases/{id}/facts/{name} with `origen`). */
export const PREFIJO_DOCUMENTO = "documento:";

export type TipoOrigen = "documento" | "escrito" | "conversacion" | "cuenta";

/** What kind of source a fact has: a document, typed by the person, said in a conversation, or anything else. */
export function tipoDeOrigen(source: string | null | undefined): TipoOrigen {
  const s = source ?? "";
  if (s.startsWith(PREFIJO_DOCUMENTO)) return "documento";
  if (s === "user_edit") return "escrito";
  if (s === "user_input" || s === "llm_extractor" || s === "user_statement_via_agent" || s.startsWith("agente")) return "conversacion";
  return "cuenta";
}

/** The document a figure was read from («Certificado de retenciones»), or null. */
export function documentoDeOrigen(source: string | null | undefined): string | null {
  const s = source ?? "";
  if (!s.startsWith(PREFIJO_DOCUMENTO)) return null;
  const tipo = s.slice(PREFIJO_DOCUMENTO.length).trim();
  return tipo || null;
}

function enMinuscula(texto: string): string {
  // «Certificado de retenciones» → «certificado de retenciones», but «IRPF» or «AEAT» stay as they are.
  return /^[A-ZÁÉÍÓÚÑ][a-záéíóúñü]/.test(texto) ? texto.charAt(0).toLowerCase() + texto.slice(1) : texto;
}

/** The origin of a fact as a short phrase, with its date when it has one. */
export function origenDeDato(fact: Pick<Fact, "source" | "updated_at">): string {
  const cuando = fecha(fact.updated_at);
  const documento = documentoDeOrigen(fact.source);
  switch (tipoDeOrigen(fact.source)) {
    case "documento":
      return cuando ? `${enMinuscula(documento ?? "un documento")}, ${cuando}` : enMinuscula(documento ?? "un documento");
    case "escrito":
      return cuando ? `lo escribiste el ${cuando}` : "lo escribiste tú";
    case "conversacion":
      return cuando ? `lo dijiste el ${cuando}` : "lo dijiste en una conversación";
    case "cuenta":
      return cuando ? `de tu cuenta, ${cuando}` : "de tu cuenta";
  }
}
