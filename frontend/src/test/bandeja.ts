// Notices and pending actions for the tests of Hoy.

import type { AdvisorNotification } from "../api";
import type { AccionPendiente } from "../apiModulos";

export const aviso = (id: string, extra: Partial<AdvisorNotification> = {}): AdvisorNotification => ({
  id,
  key: id,
  case_id: "caso",
  kind: "plazo",
  severity: "aviso",
  title: `Aviso ${id}`,
  body: "",
  actions: [],
  sources: [],
  amount: null,
  due_date: null,
  read_at: null,
  created_at: "2026-11-20T10:00:00Z",
  ...extra,
});

export const accion = (id: string, extra: Partial<AccionPendiente> = {}): AccionPendiente => ({
  id,
  case_id: "caso",
  modulo: "luz",
  herramienta: "cambiar_tarifa",
  argumentos: {},
  resumen: `Acción ${id}`,
  estado: "pendiente",
  es_error: false,
  resultado: null,
  created_at: "2026-11-20T10:00:00Z",
  decided_at: null,
  iniciada_at: null,
  ...extra,
});

