// Modelo 130 from one quarter to the next, and an answer's figures for the Autónomos screen. Pure: the screen
// (components/AutonomosPanel.tsx) and the tests read it.
//
// `trimestres_130` (a fact of the account, validated by the server: asistente/ambitos/fiscal/profile.py) keeps what
// each saved quarter carries forward: the payment before the reduction for low income and the reduction still
// pending. The next quarter adds the first up and takes the second from the quarter before.

import type { Fact } from "../../api";
import type { Trimestre } from "../../apiAutonomos";
import { parseStoredObject, storedNumber } from "../expediente";

export const TRIMESTRES_130 = "trimestres_130";

/** { año: { trimestre: cifras } }, as numbers. */
export type Guardados130 = Record<string, Record<string, { pago_previo: number; minoracion_pendiente: number }>>;

export type PestanaAutonomos = "actividad" | "m130" | "m303";

export function leerTrimestres130(facts: Fact[]): Guardados130 {
  const objeto = parseStoredObject(facts.find((f) => f.name === TRIMESTRES_130)?.value);
  const out: Guardados130 = {};
  for (const [ano, trimestres] of Object.entries(objeto ?? {})) {
    if (typeof trimestres !== "object" || trimestres === null) continue;
    for (const [t, cifras] of Object.entries(trimestres as Record<string, unknown>)) {
      const c = (cifras ?? {}) as Record<string, unknown>;
      const pago = storedNumber(c.pago_previo);
      if (pago === null) continue;
      out[ano] = { ...(out[ano] ?? {}), [t]: { pago_previo: pago, minoracion_pendiente: storedNumber(c.minoracion_pendiente) ?? 0 } };
    }
  }
  return out;
}

/** The boxes «pagos de los trimestres anteriores» and «minoración pendiente» from the saved quarters, if any. */
export function arrastre130(guardados: Guardados130, ejercicio: number | null, trimestre: Trimestre): { pagos: number; minoracion: number; trimestres: number[] } | null {
  if (ejercicio === null || trimestre === 1) return null;
  const delAno = guardados[String(ejercicio)] ?? {};
  const anteriores = [1, 2, 3].filter((t) => t < trimestre && delAno[String(t)]);
  if (anteriores.length === 0) return null;
  const pagos = anteriores.reduce((suma, t) => suma + (delAno[String(t)]?.pago_previo ?? 0), 0);
  return { pagos, minoracion: delAno[String(trimestre - 1)]?.minoracion_pendiente ?? 0, trimestres: anteriores };
}

/** The boxes of each tab, by name (an answer's figures outside them are left out). */
export interface CajasAutonomos {
  actividad: ReadonlySet<string>;
  m130: ReadonlySet<string>;
  m303: ReadonlySet<string>;
}

function trimestreDe(raw: string | undefined): Trimestre {
  const n = Number(raw);
  return n === 2 || n === 3 || n === 4 ? n : 1;
}

/**
 * An answer's figures as the panel's state: `calculo` says which calculation it was («m130», «m303», «actividad»)
 * and `trimestre` its quarter; every other key is a box of that tab.
 */
export function semillaAutonomos(semilla: Record<string, string> | null | undefined, cajas: CajasAutonomos) {
  const s = semilla ?? {};
  const tab: PestanaAutonomos = s.calculo === "m130" || s.calculo === "m303" ? s.calculo : "actividad";
  const de = (nombres: ReadonlySet<string>) => Object.fromEntries(Object.entries(s).filter(([k]) => nombres.has(k)));
  return {
    tab,
    actividad: tab === "actividad" ? de(cajas.actividad) : {},
    m130: tab === "m130" ? de(cajas.m130) : {},
    m303: tab === "m303" ? de(cajas.m303) : {},
    trimestre130: tab === "m130" ? trimestreDe(s.trimestre) : (1 as Trimestre),
    trimestre303: tab === "m303" ? trimestreDe(s.trimestre) : (1 as Trimestre),
  };
}
