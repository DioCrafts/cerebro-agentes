// Client for the durable turns and the chats kept on the server (asistente/plataforma/api/routers/turnos.py).
//
// A turn starts with `streamAgent` (api.ts, POST /agent/stream): its first event, `turno`, carries
// `{turno_id, conversacion_id}`. If the connection drops (a reload, no coverage), the turn keeps running on the
// server; `abrirFlujo(rutaEventosTurno(id), ultimoId, signal)` resumes it from the last event id seen, with the
// same events and ids. Only `detenerTurno` stops it early.
//
// `/chats` is this module's; `/conversaciones` belongs to the conversation memory (apiRecuerdos.ts).
// Everything goes through api.ts's `request`: same session, timeout and error messages.

import { request } from "./api";
import type { Peticion, Respuesta } from "./api/tipos";
import { isRecord } from "./lib/guards";
import type { Conversation } from "./lib/storage";

export type TurnoGuardado = Respuesta<"/turnos/{turno_id}", "get">;
export type EstadoTurno = TurnoGuardado["estado"];
export type DetencionTurno = Respuesta<"/turnos/{turno_id}/detener", "post">;
export type ListaChats = Respuesta<"/chats", "get">;
export type ResumenChat = ListaChats["conversaciones"][number];
export type Chat = Respuesta<"/chats/{conversacion_id}", "get">;
export type Importacion = Respuesta<"/chats/importar", "post">;
export type EstadoImportacion = Respuesta<"/chats/importacion", "get">;
export type PeticionImportar = Peticion<"/chats/importar", "post">;

/** The data of a turn's first event (`event: turno`, id 1). */
export interface TurnoIniciado {
  turno_id: string;
  conversacion_id: string;
}

/** Why a turn ended without its answer: the terminal `error` event's `motivo` (status 499 or 503). */
export type MotivoFinTurno = "detenido" | "abandonado" | "conversacion_borrada" | "interrumpido";

const ESTADOS_TURNO: ReadonlySet<string> = new Set(["en_curso", "terminado", "fallido", "cancelado", "interrumpido"]);

export const ESTADO_TURNO_LABEL: Record<EstadoTurno, string> = {
  en_curso: "Respondiendo",
  terminado: "Respondida",
  fallido: "No se pudo responder",
  cancelado: "Detenida",
  interrumpido: "Interrumpida",
};

export function isTurnoIniciado(value: unknown): value is TurnoIniciado {
  return isRecord(value) && typeof value.turno_id === "string" && typeof value.conversacion_id === "string";
}

export function isTurnoGuardado(value: unknown): value is TurnoGuardado {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.conversacion_id === "string" &&
    typeof value.pregunta === "string" &&
    typeof value.estado === "string" &&
    ESTADOS_TURNO.has(value.estado) &&
    typeof value.eventos === "number"
  );
}

function isDetencion(value: unknown): value is DetencionTurno {
  return isRecord(value) && typeof value.detenido === "boolean" && isTurnoGuardado(value.turno);
}

function isResumenChat(value: unknown): value is ResumenChat {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.titulo === "string" &&
    typeof value.actualizada === "string" &&
    typeof value.turnos === "number"
  );
}

export function isListaChats(value: unknown): value is ListaChats {
  return isRecord(value) && Array.isArray(value.conversaciones) && value.conversaciones.every(isResumenChat);
}

export function isChat(value: unknown): value is Chat {
  if (!isResumenChat(value)) return false;
  const turnos = (value as Record<string, unknown>).lista_turnos;
  return Array.isArray(turnos) && turnos.every(isTurnoGuardado);
}

function isImportacion(value: unknown): value is Importacion {
  return (
    isRecord(value) &&
    typeof value.importadas === "number" &&
    typeof value.ya_estaban === "number" &&
    typeof value.descartadas === "number"
  );
}

function isEstadoImportacion(value: unknown): value is EstadoImportacion {
  return isRecord(value) && typeof value.hecha === "boolean" && (value.importacion === null || isImportacion(value.importacion));
}

const isNull = (v: unknown): v is null => v === null;

function turno(id: string): string {
  return `/turnos/${encodeURIComponent(id)}`;
}

function chat(id: string): string {
  return `/chats/${encodeURIComponent(id)}`;
}

/** The turn as stored now (state, answer or error, duration, cost, how many events it emitted). */
export function obtenerTurno(turnoId: string, signal?: AbortSignal): Promise<TurnoGuardado> {
  return request(turno(turnoId), undefined, isTurnoGuardado, { signal, method: "GET" });
}

/** The turn's Server-Sent Events stream, for `abrirFlujo(ruta, ultimoId, signal)` (api.ts). */
export function rutaEventosTurno(turnoId: string): string {
  return `${turno(turnoId)}/eventos`;
}

/** «Detener». The stream then ends with `error` `{status: 499, motivo: "detenido"}`. */
export function detenerTurno(turnoId: string): Promise<DetencionTurno> {
  return request(`${turno(turnoId)}/detener`, {}, isDetencion);
}

/** The chats, newest first. `q` searches titles, questions and answers; `antes` is the previous page's `siguiente`. */
export function listarChats(
  opts: { q?: string; limite?: number; antes?: string | null; signal?: AbortSignal } = {},
): Promise<ListaChats> {
  const params = new URLSearchParams();
  if (opts.q?.trim()) params.set("q", opts.q.trim());
  if (opts.limite) params.set("limite", String(opts.limite));
  if (opts.antes) params.set("antes", opts.antes);
  const query = params.toString();
  return request(query ? `/chats?${query}` : "/chats", undefined, isListaChats, { signal: opts.signal, method: "GET" });
}

/** One chat with its turns (for `/c/<id>`). */
export function obtenerChat(conversacionId: string, signal?: AbortSignal): Promise<Chat> {
  return request(chat(conversacionId), undefined, isChat, { signal, method: "GET" });
}

/** Erase a chat (a turn of it still running is stopped first). The conversation memory is erased apart. */
export function borrarChat(conversacionId: string): Promise<null> {
  return request(chat(conversacionId), undefined, isNull, { method: "DELETE" });
}

/** Whether this account's browser history was already imported. */
export function estadoImportacion(signal?: AbortSignal): Promise<EstadoImportacion> {
  return request("/chats/importacion", undefined, isEstadoImportacion, { signal, method: "GET" });
}

/**
 * Bring the conversations kept in localStorage (lib/storage.ts) to the server, once. Idempotent: a chat
 * already there is skipped, so a retry or a second tab duplicates nothing.
 */
export function importarChats(conversaciones: readonly Conversation[]): Promise<Importacion> {
  const cuerpo = { conversaciones: conversaciones.filter((c) => c.turns.length > 0) } as unknown as PeticionImportar;
  return request("/chats/importar", cuerpo, isImportacion, { timeoutMs: 60_000 });
}
