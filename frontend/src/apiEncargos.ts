// Client for «Encargos» (asistente/plataforma/api/routers/encargos.py): one list of the long jobs (research,
// multi-step tasks, the council, browser missions) with a normalised state, and the research as a stored job that
// runs on the server whether or not the client stays.
//
// Acting on a council session, a task or a browser mission stays with their own clients (apiConsejo.ts,
// apiTareas.ts, apiNavegador.ts): each row's `api` and `eventos` point at them. Everything goes through api.ts's
// `request`: same session, timeout and error messages.

import { request } from "./api";
import type { Esquemas, Peticion, Respuesta } from "./api/tipos";
import { isRecord } from "./lib/guards";

export type ListaEncargos = Respuesta<"/encargos", "get">;
export type FilaEncargo = Esquemas["FilaEncargo"];
export type TipoEncargo = FilaEncargo["tipo"];
export type EstadoEncargo = FilaEncargo["estado"];
export type Desenlace = NonNullable<FilaEncargo["desenlace"]>;
export type ProgresoEncargo = Esquemas["Progreso"];
export type EncargoInvestigacion = Respuesta<"/encargos/investigacion/{encargo_id}", "get">;
export type PeticionInvestigacionEncargo = Peticion<"/encargos/investigacion", "post">;

const TIPOS: ReadonlySet<string> = new Set(["investigacion", "tarea", "consejo", "navegador"]);
const ESTADOS: ReadonlySet<string> = new Set(["en_marcha", "espera_visto_bueno", "terminado", "fallido"]);

export const ESTADO_ENCARGO_LABEL: Record<EstadoEncargo, string> = {
  en_marcha: "En marcha",
  espera_visto_bueno: "Espera tu visto bueno",
  terminado: "Terminado",
  fallido: "Fallido",
};

export const TIPO_ENCARGO_LABEL: Record<TipoEncargo, string> = {
  investigacion: "Investigación",
  tarea: "Tarea",
  consejo: "Consejo",
  navegador: "Navegador",
};

export const DESENLACE_LABEL: Record<Desenlace, string> = {
  completado: "Completado",
  cancelado: "Detenido",
  descartado: "Descartado",
};

export function isFilaEncargo(value: unknown): value is FilaEncargo {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.tipo === "string" &&
    TIPOS.has(value.tipo) &&
    typeof value.estado === "string" &&
    ESTADOS.has(value.estado) &&
    typeof value.titulo === "string" &&
    typeof value.enlace === "string" &&
    typeof value.api === "string" &&
    isRecord(value.progreso)
  );
}

export function isListaEncargos(value: unknown): value is ListaEncargos {
  return (
    isRecord(value) &&
    Array.isArray(value.encargos) &&
    value.encargos.every(isFilaEncargo) &&
    Array.isArray(value.no_disponibles)
  );
}

export function isEncargoInvestigacion(value: unknown): value is EncargoInvestigacion {
  return (
    isRecord(value) &&
    isFilaEncargo(value.encargo) &&
    isRecord(value.peticion) &&
    (value.informe === null || value.informe === undefined || isRecord(value.informe))
  );
}

const isNull = (v: unknown): v is null => v === null;

function filtros(opts: { caseId?: string | null; tipos?: TipoEncargo[]; estados?: EstadoEncargo[]; limite?: number }): string {
  const params = new URLSearchParams();
  if (opts.caseId) params.set("case_id", opts.caseId);
  for (const t of opts.tipos ?? []) params.append("tipo", t);
  for (const e of opts.estados ?? []) params.append("estado", e);
  if (opts.limite) params.set("limite", String(opts.limite));
  const query = params.toString();
  return query ? `?${query}` : "";
}

/** Every job of the user's cases, newest first. `no_disponibles` lists sources that could not be read now. */
export function listarEncargos(
  opts: { caseId?: string | null; tipos?: TipoEncargo[]; estados?: EstadoEncargo[]; limite?: number; signal?: AbortSignal } = {},
): Promise<ListaEncargos> {
  return request(`/encargos${filtros(opts)}`, undefined, isListaEncargos, { signal: opts.signal, method: "GET" });
}

/** The list as Server-Sent Events (`encargos`), for `abrirFlujo` (api.ts). While open, finished jobs send no push. */
export function rutaEventosEncargos(caseId?: string | null): string {
  return `/encargos/eventos${filtros({ caseId })}`;
}

function investigacion(id: string): string {
  return `/encargos/investigacion/${encodeURIComponent(id)}`;
}

/** Start a research as a stored job (202 at once): its report waits on the server. */
export function lanzarInvestigacion(peticion: PeticionInvestigacionEncargo): Promise<EncargoInvestigacion> {
  return request("/encargos/investigacion", peticion, isEncargoInvestigacion);
}

/** The research job, with its report once `terminado`. */
export function obtenerInvestigacion(encargoId: string, signal?: AbortSignal): Promise<EncargoInvestigacion> {
  return request(investigacion(encargoId), undefined, isEncargoInvestigacion, { signal, method: "GET" });
}

/** Its Server-Sent Events (`investigacion` each time it changes, then `fin`), for `abrirFlujo`. */
export function rutaEventosInvestigacion(encargoId: string): string {
  return `${investigacion(encargoId)}/eventos`;
}

/** «Detener»: it stops at its next model call. */
export function detenerInvestigacion(encargoId: string): Promise<EncargoInvestigacion> {
  return request(`${investigacion(encargoId)}/detener`, {}, isEncargoInvestigacion);
}

/** Erase the job and its report (stopping it first if it runs). */
export function borrarInvestigacion(encargoId: string): Promise<null> {
  return request(investigacion(encargoId), undefined, isNull, { method: "DELETE" });
}
