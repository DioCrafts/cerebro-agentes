// «Tus cifras», the first step of the optimiser: what the account already says about the year (each figure with its
// origin and date) and the few figures it still needs. Pure: the screen (components/optimizador/PasoCifras.tsx) and
// the tests read it.
//
// An empty box is «no lo sé», never zero: the plan supposes 0 € for it and says so. A stated 0 is a figure.

import type { Fact } from "../../api";
import { importe } from "../formato";
import { amountText, parseAmount } from "../formulario";
import { origenDeDato } from "../origen";
import { COMUNIDADES } from "../presentation";
import { type BaseExpediente, ESTADOS, EXTRA, FAMILIA, type FieldDef, HECHO, INGRESOS, MONOPARENTAL } from "./campos";

/** The figures the plan needs for a first result; the rest refine it. */
export const ESENCIALES = [
  "rendimiento_trabajo_bruto",
  "cotizaciones_seguridad_social",
  "retenciones",
  "aportacion_plan_pensiones",
  "comunidad_autonoma",
  "estado_civil",
  "edad",
] as const;

/** Figures of a salaried person: not needed from someone who only has an activity. */
const DEL_SALARIO = new Set(["rendimiento_trabajo_bruto", "cotizaciones_seguridad_social", "retenciones"]);

/** Step 1 shows this many figures; «Ver todas» opens the rest. */
export const CIFRAS_A_LA_VISTA = 3;

export type ClaseCifra = FieldDef["kind"] | "comunidad" | "estado" | "hijos";

export interface Cifra {
  name: string;
  etiqueta: string;
  clase: ClaseCifra;
  /** The definition of its box (absent for the region, the marital status and the children's detail). */
  def?: FieldDef;
  /** What the account says, written for people («34.000,00 €», «Madrid», «41 años»). */
  valor: string;
  /** The box's text when it is changed («34000»). */
  crudo: string;
  /** «lo dijiste el 12 nov 2026». */
  origen: string;
}

const ORDEN: FieldDef[] = [...INGRESOS, ...HECHO, ...FAMILIA, MONOPARENTAL, ...EXTRA];
const DEF = new Map(ORDEN.map((d) => [d.name, d]));

export function etiquetaDe(name: string): string {
  if (name === "comunidad_autonoma") return "Comunidad autónoma";
  if (name === "estado_civil") return "Estado civil";
  if (name === "descendientes") return "Hijos a cargo";
  return DEF.get(name)?.label ?? name;
}

/** A figure as people read it. */
export function valorLegible(def: FieldDef, crudo: string): string {
  if (def.kind === "flag") return crudo === "true" ? "Sí" : "No";
  const n = parseAmount(crudo);
  if (n === null) return crudo;
  if (def.kind === "money" || def.kind === "signed") return importe(n);
  if (def.kind === "age") return `${n} años`;
  if (def.kind === "percent") return `${n} %`;
  return String(n);
}

/** Everything the account says that the plan reads, in the order of the form, with its origin. */
export function cifrasConocidas(facts: Fact[], base: BaseExpediente): Cifra[] {
  const porNombre = new Map(facts.map((f) => [f.name, f]));
  const cifras: Cifra[] = [];
  const conHijos = base.caseChildren !== null;
  for (const def of ORDEN) {
    const fact = porNombre.get(def.name);
    const crudo = base.baseline[def.name];
    if (!fact || crudo === undefined) continue;
    // With the per-child detail, the children are one row (edited in «Lo que sé de ti»), not their counts.
    if (conHijos && def.name.startsWith("num_descendientes")) continue;
    cifras.push({ name: def.name, etiqueta: def.label, clase: def.kind, def, valor: valorLegible(def, crudo), crudo, origen: origenDeDato(fact) });
  }
  const comunidad = porNombre.get("comunidad_autonoma");
  if (comunidad && base.savedComunidad) {
    const label = COMUNIDADES.find((c) => c.value === base.savedComunidad)?.label ?? base.savedComunidad;
    cifras.push({ name: "comunidad_autonoma", etiqueta: "Comunidad autónoma", clase: "comunidad", valor: label, crudo: base.savedComunidad, origen: origenDeDato(comunidad) });
  }
  const estado = porNombre.get("estado_civil");
  if (estado && base.savedEstado) {
    const label = ESTADOS.find((e) => e.value === base.savedEstado)?.label ?? base.savedEstado;
    cifras.push({ name: "estado_civil", etiqueta: "Estado civil", clase: "estado", valor: label, crudo: base.savedEstado, origen: origenDeDato(estado) });
  }
  const hijos = porNombre.get("descendientes");
  if (hijos && base.caseChildren !== null) {
    cifras.push({
      name: "descendientes",
      etiqueta: "Hijos a cargo",
      clase: "hijos",
      valor: String(base.caseChildren),
      crudo: String(base.caseChildren),
      origen: origenDeDato(hijos),
    });
  }
  // The essentials first (what decides the plan), then the rest in the order of the form.
  const peso = (c: Cifra) => {
    const i = (ESENCIALES as readonly string[]).indexOf(c.name);
    return i === -1 ? ESENCIALES.length : i;
  };
  return cifras.sort((a, b) => peso(a) - peso(b));
}

/** The essentials the account does not have yet (someone with only an activity is not asked for a salary). */
export function cifrasQueFaltan(base: BaseExpediente): string[] {
  const conActividad = "rendimiento_actividad_neto" in base.baseline;
  const conSalario = "rendimiento_trabajo_bruto" in base.baseline;
  return ESENCIALES.filter((name) => {
    if (DEL_SALARIO.has(name) && conActividad && !conSalario) return false;
    if (name === "comunidad_autonoma") return !base.savedComunidad;
    if (name === "estado_civil") return !base.savedEstado;
    return !(name in base.baseline);
  });
}

/** «12 de 14»: how many of the essentials the account has, out of those that apply. */
export function completas(base: BaseExpediente): { tiene: number; de: number } {
  const conActividad = "rendimiento_actividad_neto" in base.baseline;
  const conSalario = "rendimiento_trabajo_bruto" in base.baseline;
  const aplican = ESENCIALES.filter((n) => !(DEL_SALARIO.has(n) && conActividad && !conSalario));
  return { tiene: aplican.length - cifrasQueFaltan(base).length, de: aplican.length };
}

/** The value to store for a box of step 1 (null: nothing typed, which is «no lo sé»). */
export function valorAGuardar(def: FieldDef, crudo: string): number | boolean | null {
  if (def.kind === "flag") return crudo === "true";
  const n = parseAmount(crudo);
  return n === null ? null : n;
}

/** A stored figure as the text of its box. */
export function textoDeCaja(def: FieldDef, valor: number | boolean): string {
  if (typeof valor === "boolean") return String(valor);
  return def.kind === "money" || def.kind === "signed" ? amountText(valor) : String(valor);
}

export function definicion(name: string): FieldDef | undefined {
  return DEF.get(name);
}
