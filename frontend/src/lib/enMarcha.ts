// «Guardar y seguir luego»: a calculation left half done, listed in Hoy › En marcha until it is finished or set aside.
//
// The figures themselves go to the account (each calculator writes them as facts when it saves). What is kept here
// is only where the person was: the calculator, the step, and the boxes they had typed but not saved yet. It lives
// in this browser and goes with the session, like the conversation history (lib/storage.ts, borrarConversaciones).

import { useSyncExternalStore } from "react";

export type Calculadora = "optimizador" | "simulador" | "autonomos";

export interface CalculoEnMarcha {
  calculadora: Calculadora;
  /** «Optimizar antes del 31 de diciembre». */
  titulo: string;
  /** «Paso 2 de 3: qué estás dispuesto a hacer». */
  detalle: string;
  /** Where to go back to (a route of the app, `/areas/impuestos/calcular/optimizador`). */
  ruta: string;
  /** Epoch ms of the last save. */
  actualizado: number;
  /** What the calculator needs to reopen where it was (its own shape; read back with care). */
  borrador?: unknown;
}

const KEY = "cerebro_calculos_en_marcha_v1";
const EVENTO = "cerebro:calculos-en-marcha";

function esCalculo(v: unknown): v is CalculoEnMarcha {
  if (typeof v !== "object" || v === null) return false;
  const c = v as Record<string, unknown>;
  return (
    (c.calculadora === "optimizador" || c.calculadora === "simulador" || c.calculadora === "autonomos") &&
    typeof c.titulo === "string" &&
    typeof c.detalle === "string" &&
    typeof c.ruta === "string" &&
    c.ruta.startsWith("/") &&
    typeof c.actualizado === "number"
  );
}

/** The calculations left for later, the most recent first. */
export function calculosEnMarcha(): CalculoEnMarcha[] {
  try {
    const raw = localStorage.getItem(KEY);
    const lista: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(lista) ? lista.filter(esCalculo).sort((a, b) => b.actualizado - a.actualizado) : [];
  } catch {
    return [];
  }
}

export function calculoEnMarcha(calculadora: Calculadora): CalculoEnMarcha | null {
  return calculosEnMarcha().find((c) => c.calculadora === calculadora) ?? null;
}

function escribir(lista: CalculoEnMarcha[]): void {
  try {
    if (lista.length) localStorage.setItem(KEY, JSON.stringify(lista));
    else localStorage.removeItem(KEY);
  } catch {
    // Storage full or disabled: the figures saved to the account are still there.
  }
  window.dispatchEvent(new Event(EVENTO));
}

/** Leave a calculation for later (one per calculator: a new save replaces the old one). */
export function guardarCalculo(calculo: Omit<CalculoEnMarcha, "actualizado">): void {
  escribir([{ ...calculo, actualizado: Date.now() }, ...calculosEnMarcha().filter((c) => c.calculadora !== calculo.calculadora)]);
}

/** The calculation is finished, or the person set it aside. */
export function quitarCalculo(calculadora: Calculadora): void {
  const lista = calculosEnMarcha();
  if (lista.some((c) => c.calculadora === calculadora)) escribir(lista.filter((c) => c.calculadora !== calculadora));
}

/** Erase them all (signing out, see App.tsx). */
export function borrarCalculos(): void {
  try {
    localStorage.removeItem(KEY);
  } catch {
    // Nothing persisted.
  }
  window.dispatchEvent(new Event(EVENTO));
}

/** Call `alCambiar` whenever the list changes, in this tab or another one. Returns the unsubscribe. */
export function suscribirCalculos(alCambiar: () => void): () => void {
  const enOtraPestana = (e: StorageEvent) => {
    if (e.key === KEY || e.key === null) alCambiar();
  };
  window.addEventListener(EVENTO, alCambiar);
  window.addEventListener("storage", enOtraPestana);
  return () => {
    window.removeEventListener(EVENTO, alCambiar);
    window.removeEventListener("storage", enOtraPestana);
  };
}

// One snapshot per stored text, so React sees the same array until the list really changes.
let ultimo: { raw: string | null; lista: CalculoEnMarcha[] } = { raw: null, lista: [] };
function instantanea(): CalculoEnMarcha[] {
  let raw: string | null;
  try {
    raw = localStorage.getItem(KEY);
  } catch {
    raw = null;
  }
  if (raw !== ultimo.raw) ultimo = { raw, lista: calculosEnMarcha() };
  return ultimo.lista;
}
const SIN_CALCULOS: CalculoEnMarcha[] = [];

/** The calculations left for later, kept up to date (Hoy › En marcha). */
export function useCalculosEnMarcha(): CalculoEnMarcha[] {
  return useSyncExternalStore(suscribirCalculos, instantanea, () => SIN_CALCULOS);
}
