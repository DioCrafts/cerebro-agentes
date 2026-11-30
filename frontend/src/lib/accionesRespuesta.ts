// What an answer offers at its foot: open the calculator it used with the figures it used («Abrir en el simulador
// con estas cifras»), and «Recalcular» when a figure it read was corrected afterwards in «Lo que sé de ti». Worked
// out from the calculations of the turn (the `tool_trace` of POST /agent/stream). Pure: Hilo.tsx draws it.

import type { Fact } from "../api";
import { amountText } from "./formulario";
import { tipoDeOrigen } from "./origen";
import { factLabel } from "./presentation";

/** One calculation the advisor ran for the answer: the tool and the figures it was given. */
export interface CalculoDeRespuesta {
  tool: string;
  arguments: Record<string, unknown>;
}

export type DestinoAccion = "simulador" | "optimizador" | "autonomos" | "planificar";

export interface AccionRespuesta {
  destino: DestinoAccion;
  /** «Abrir en el simulador con estas cifras». */
  etiqueta: string;
  /** The boxes' text («1500,5», «true»), by field. Empty: the calculator opens from the account. */
  cifras: Record<string, string>;
  /** For the simulator: the region and the filing mode, which are not boxes. */
  comunidad?: string | null;
  tributacion?: string | null;
}

/** Calculations that read the account: a correction afterwards can change their answer. */
const LEEN_LA_CUENTA = new Set([
  "calcular_irpf",
  "comparar_declaracion_conjunta",
  "optimizar_impuestos",
  "calcular_rendimiento_actividad",
  "calcular_modelo_130",
  "calcular_modelo_303",
  "obligacion_declarar",
  "listar_beneficios_fiscales",
  "consultar_expediente",
  "leer_expediente",
  "evaluar_obligaciones",
  "planificar_hogar",
]);

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** A figure as the text of a box: numbers as «1500,5», yes/no as «true»/«false»; anything else is left out. */
function cajas(objeto: unknown, excepto: ReadonlySet<string> = new Set()): Record<string, string> {
  const out: Record<string, string> = {};
  if (!isRecord(objeto)) return out;
  for (const [k, v] of Object.entries(objeto)) {
    if (excepto.has(k)) continue;
    if (typeof v === "number" && Number.isFinite(v)) out[k] = amountText(v);
    else if (typeof v === "boolean") out[k] = String(v);
  }
  return out;
}

const NO_CAJAS = new Set(["ejercicio", "trimestre"]);

function desdeCalculo(c: CalculoDeRespuesta): AccionRespuesta | null {
  const a = c.arguments;
  switch (c.tool) {
    case "calcular_irpf": {
      // The base figures and, with scenarios, those of the last one (the alternative the answer is about).
      const escenarios = Array.isArray(a.escenarios) ? a.escenarios.filter(isRecord) : [];
      const ultimo = escenarios.at(-1);
      const datos = isRecord(a.datos) ? a.datos : {};
      const cambios = ultimo && isRecord(ultimo.cambios) ? ultimo.cambios : {};
      const todo = { ...datos, ...cambios };
      return {
        destino: "simulador",
        etiqueta: "Abrir en el simulador con estas cifras",
        cifras: cajas(todo),
        comunidad: typeof todo.comunidad_autonoma === "string" ? todo.comunidad_autonoma : null,
        tributacion: typeof todo.tributacion === "string" ? todo.tributacion : null,
      };
    }
    case "optimizar_impuestos":
      return { destino: "optimizador", etiqueta: "Abrir en el optimizador con estas cifras", cifras: cajas(a, NO_CAJAS) };
    case "calcular_rendimiento_actividad":
      return { destino: "autonomos", etiqueta: "Abrir en Autónomos con estas cifras", cifras: { calculo: "actividad", ...cajas(a, NO_CAJAS) } };
    case "calcular_modelo_130":
    case "calcular_modelo_303":
      return {
        destino: "autonomos",
        etiqueta: "Abrir en Autónomos con estas cifras",
        cifras: { calculo: c.tool === "calcular_modelo_130" ? "m130" : "m303", ...(typeof a.trimestre === "number" ? { trimestre: String(a.trimestre) } : {}), ...cajas(a, NO_CAJAS) },
      };
    case "planificar_hogar":
      return { destino: "planificar", etiqueta: "Abrir en Planificar", cifras: {} };
    default:
      return null;
  }
}

/** One action per calculator (the last calculation of each kind is the one the answer ended with). */
export function accionesDeRespuesta(calculos: CalculoDeRespuesta[] | undefined): AccionRespuesta[] {
  const porDestino = new Map<DestinoAccion, AccionRespuesta>();
  for (const c of calculos ?? []) {
    const accion = desdeCalculo(c);
    if (accion) {
      porDestino.delete(accion.destino);
      porDestino.set(accion.destino, accion);
    }
  }
  return [...porDestino.values()];
}

/** Whether the answer read the account (and so a later correction may change it). */
export function leeLaCuenta(calculos: CalculoDeRespuesta[] | undefined): boolean {
  return (calculos ?? []).some((c) => LEEN_LA_CUENTA.has(c.tool));
}

/**
 * The facts the person corrected after the answer (typed or confirmed from a document in «Lo que sé de ti»), among
 * those the answer had: their labels, for «Has corregido … después de esta respuesta».
 */
export function corregidosDespues(
  turno: { calculos?: CalculoDeRespuesta[]; datosUsados?: string[]; respondidaEn?: string },
  facts: Pick<Fact, "name" | "source" | "updated_at">[],
): string[] {
  if (!turno.respondidaEn || !leeLaCuenta(turno.calculos)) return [];
  const usados = new Set(turno.datosUsados ?? []);
  const desde = Date.parse(turno.respondidaEn);
  if (!Number.isFinite(desde)) return [];
  return facts
    .filter((f) => usados.has(f.name) && tipoDeOrigen(f.source) !== "conversacion" && tipoDeOrigen(f.source) !== "cuenta" && Date.parse(f.updated_at) > desde)
    .map((f) => factLabel(f.name));
}
