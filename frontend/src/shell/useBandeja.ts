// What «Hoy» shows: what waits for the user's visto bueno, what falls due (by date), what is running and what is
// new. For now it is worked out from what the shell already has for the conversation on screen (its notices and
// pending actions, see ContextoPanel). When the backend has a per-account inbox (GET /bandeja), only this hook
// changes: Hoy reads the same `Bandeja`.

import { useMemo } from "react";

import type { AdvisorNotification } from "../api";
import type { AccionPendiente } from "../apiModulos";

export interface EnMarcha {
  id: string;
  titulo: string;
  detalle: string;
  /** A conversation to open, when it is a running answer. */
  conversacion?: string;
}

export interface Bandeja {
  /** Actions a specialist prepared that wait for the user (oldest first). */
  vistoBueno: AccionPendiente[];
  /** Notices with a deadline, the soonest first. */
  vencePronto: AdvisorNotification[];
  enMarcha: EnMarcha[];
  /** Notices without a deadline, the newest first. */
  novedades: AdvisorNotification[];
  cargando: boolean;
  error: string | null;
}

export interface FuenteBandeja {
  avisos: { items: AdvisorNotification[]; cargando: boolean; error: string | null };
  acciones: { items: AccionPendiente[] };
  /** The conversation whose answer is being written, if any. */
  respondiendo: { id: string; titulo: string } | null;
}

/** Days from `hoy` to an ISO date (`2026-12-14` or a full timestamp), by calendar day in local time. */
export function diasHasta(fecha: string, hoy: Date): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(fecha);
  if (!m) return null;
  const objetivo = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  const base = new Date(hoy.getFullYear(), hoy.getMonth(), hoy.getDate());
  return Math.round((objetivo.getTime() - base.getTime()) / 86_400_000);
}

export function bandejaDesde(fuente: FuenteBandeja): Bandeja {
  const avisos = fuente.avisos.items;
  const vistoBueno = fuente.acciones.items
    .filter((a) => a.estado === "pendiente")
    .sort((a, b) => a.created_at.localeCompare(b.created_at));
  const vencePronto = avisos.filter((n) => n.due_date).sort((a, b) => (a.due_date ?? "").localeCompare(b.due_date ?? ""));
  const novedades = avisos.filter((n) => !n.due_date).sort((a, b) => b.created_at.localeCompare(a.created_at));
  const enMarcha: EnMarcha[] = fuente.acciones.items
    .filter((a) => a.estado === "ejecutando")
    .map((a) => ({ id: a.id, titulo: a.resumen, detalle: "Haciéndose ahora, con tu visto bueno" }));
  if (fuente.respondiendo)
    enMarcha.unshift({
      id: `respuesta-${fuente.respondiendo.id}`,
      titulo: fuente.respondiendo.titulo,
      detalle: "Escribiendo la respuesta",
      conversacion: fuente.respondiendo.id,
    });
  return { vistoBueno, vencePronto, enMarcha, novedades, cargando: fuente.avisos.cargando, error: fuente.avisos.error };
}

export function useBandeja(fuente: FuenteBandeja): Bandeja {
  const { items: avisos, cargando, error } = fuente.avisos;
  const acciones = fuente.acciones.items;
  const id = fuente.respondiendo?.id;
  const titulo = fuente.respondiendo?.titulo;
  return useMemo(
    () =>
      bandejaDesde({
        avisos: { items: avisos, cargando, error },
        acciones: { items: acciones },
        respondiendo: id !== undefined && titulo !== undefined ? { id, titulo } : null,
      }),
    [avisos, cargando, error, acciones, id, titulo],
  );
}
