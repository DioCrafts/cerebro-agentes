// Client for the account (asistente/plataforma/api/routers/cuenta.py): what is personal belongs to the account, not
// to a conversation. «Nueva» opens a new chat over the same expediente, so data, notices, pending actions, tasks and
// the Gmail connection are all still there.
//
// * getCuenta: the account's expediente. Its `case_id` is the id every per-case client (apiCorreo, apiMemoria,
//   apiModulos…) takes, from any conversation. Old per-conversation ids keep working: the API rewrites them.
// * getBandeja: the inbox for «Hoy» (what waits for the user's OK from every source, the deadlines with the
//   countdown computed when asked, the work in progress and the news).
// * getReglas / crearRegla / borrarRegla: «no volver a preguntar» by kind of action and recipient, only for actions
//   that can be undone (an item with `admite_regla`).
//
// Without accounts (AUTH_MODE=off) the API needs the same `user_id` the client sends to POST /cases; with accounts
// the session decides and `userId` is ignored.

import { request } from "./api";
import { isRecord } from "./lib/guards";
import type { Esquemas, Peticion, Respuesta } from "./api/tipos";

export type Cuenta = Respuesta<"/cuenta", "get">;
export type Bandeja = Respuesta<"/cuenta/bandeja", "get">;
export type PendienteVistoBueno = Esquemas["PendienteVistoBueno"];
export type FuenteVistoBueno = PendienteVistoBueno["fuente"];
export type Plazo = Esquemas["Plazo"];
export type Urgencia = Plazo["urgencia"];
export type EnMarcha = Esquemas["EnMarcha"];
export type Novedad = Esquemas["Novedad"];
export type RespuestaBandeja = Esquemas["Respuesta"];
export type ReglaNoPreguntar = Esquemas["ReglaNoPreguntar"];
export type NuevaRegla = Peticion<"/cuenta/reglas", "post">;
export type EntradaFusion = Esquemas["EntradaFusion"];

export const URGENCIA_LABEL: Record<Urgencia, string> = {
  vencido: "Vencido",
  hoy: "Hoy",
  pronto: "Esta semana",
  mas_adelante: "Más adelante",
};

export const FUENTE_LABEL: Record<FuenteVistoBueno, string> = {
  accion: "Acción preparada",
  paso_tarea: "Paso de una tarea",
  tarea_propuesta: "Tarea propuesta",
  correo: "Del correo",
  consejo: "Consejo",
};

const URGENCIAS: ReadonlySet<string> = new Set(Object.keys(URGENCIA_LABEL));
const FUENTES: ReadonlySet<string> = new Set(Object.keys(FUENTE_LABEL));

const isCuenta = (v: unknown): v is Cuenta => isRecord(v) && typeof v.case_id === "string" && typeof v.owner_id === "string";
const isBandeja = (v: unknown): v is Bandeja =>
  isRecord(v) &&
  typeof v.case_id === "string" &&
  Array.isArray(v.visto_bueno) &&
  Array.isArray(v.plazos) &&
  Array.isArray(v.en_marcha) &&
  Array.isArray(v.novedades) &&
  isRecord(v.contadores);
const isRegla = (v: unknown): v is ReglaNoPreguntar => isRecord(v) && typeof v.id === "string" && typeof v.herramienta === "string";
const isReglas = (v: unknown): v is Respuesta<"/cuenta/reglas", "get"> => isRecord(v) && Array.isArray(v.reglas);
const isHistorial = (v: unknown): v is Respuesta<"/cuenta/historial", "get"> => isRecord(v) && Array.isArray(v.entradas);
const isNull = (v: unknown): v is null => v === null;

function q(userId?: string): string {
  return userId ? `?user_id=${encodeURIComponent(userId)}` : "";
}

/** The account's expediente (created the first time it is asked for). */
export function getCuenta(userId?: string, signal?: AbortSignal): Promise<Cuenta> {
  return request(`/cuenta${q(userId)}`, undefined, isCuenta, { signal, method: "GET" });
}

/**
 * The inbox for «Hoy». Items of a source or urgency this client does not know yet are dropped (a newer backend
 * must not break a lookup in `FUENTE_LABEL` / `URGENCIA_LABEL`).
 */
export function getBandeja(userId?: string, signal?: AbortSignal): Promise<Bandeja> {
  return request(`/cuenta/bandeja${q(userId)}`, undefined, isBandeja, { signal, method: "GET" }).then((b) => ({
    ...b,
    visto_bueno: b.visto_bueno.filter((v) => isRecord(v) && FUENTES.has(v.fuente) && isRecord(v.confirmar)),
    plazos: b.plazos.filter((p) => isRecord(p) && URGENCIAS.has(p.urgencia) && typeof p.dias_restantes === "number"),
  }));
}

/** Answer an inbox item: POST to the route the item names (`confirmar` or `rechazar`). */
export function responder(respuesta: RespuestaBandeja): Promise<unknown> {
  if (!respuesta.ruta.startsWith("/")) return Promise.reject(new Error("Ruta de respuesta no válida."));
  return request(respuesta.ruta, respuesta.cuerpo ?? {}, (v: unknown): v is unknown => v !== undefined);
}

export function getReglas(userId?: string, signal?: AbortSignal): Promise<ReglaNoPreguntar[]> {
  return request(`/cuenta/reglas${q(userId)}`, undefined, isReglas, { signal, method: "GET" }).then((r) => r.reglas);
}

/** «No volver a preguntar» for this kind of action and recipient. Fails (409) for an action that cannot be undone. */
export function crearRegla(regla: NuevaRegla, userId?: string): Promise<ReglaNoPreguntar> {
  return request(`/cuenta/reglas${q(userId)}`, regla, isRegla);
}

export function borrarRegla(id: string, userId?: string): Promise<null> {
  return request(`/cuenta/reglas/${encodeURIComponent(id)}${q(userId)}`, undefined, isNull, { method: "DELETE" });
}

/** What the merge of the old per-conversation cases replaced or set aside (the most recent value won). */
export function getHistorialFusion(userId?: string, signal?: AbortSignal): Promise<EntradaFusion[]> {
  return request(`/cuenta/historial${q(userId)}`, undefined, isHistorial, { signal, method: "GET" }).then((r) => r.entradas);
}
