// The contract between the shell and its panels (see registro.ts).
//
// The shell owns the conversation, the case and the data several panels share (notices, modules, pending
// actions); a panel module receives all of it as `ctx` and maps it onto its component's props. A new panel
// therefore needs no change in the shell: one component file plus one entry in registro.ts.

import type { Icon } from "@primer/octicons-react";
import type { ComponentType } from "react";

import type { AdvisorNotification, CaseState, Fact, ObligationCandidate } from "../api";
import type { AccionPendiente, ModulosResponse } from "../apiModulos";
import type { SimulatorSeed } from "../components/SimulatorPanel";

export type ValorDato = string | number | boolean | null;

export interface ContextoPanel {
  /** The conversation on screen: panels keyed by it never leak figures into another one. */
  conversacionId: string;
  caso: {
    id: string | null;
    facts: Fact[];
    taxPeriod: string | null;
    obligations: ObligationCandidate[];
  };
  /** The advisor is answering: panels that write to the case wait. */
  ocupado: boolean;
  /**
   * Change a fact of the account (null deletes it); resolves to whether it was saved. `origen`: the document the
   * value was read from (the fact keeps it as its source); without it, the user typed it.
   */
  cambiarDato: (nombre: string, valor: ValorDato, origen?: string) => Promise<boolean>;
  guardandoDato: string | null;
  errorCaso: string | null;
  /** The facts that belong to the areas' modules (shown in each area's Datos and Ajustes, not in «Lo que sé de ti › Datos»). */
  datosDeModulos: Set<string>;
  /** Put a case the server returned on screen. */
  aplicarCaso: (caso: CaseState) => void;
  /** Re-read the case from the server (after a panel changed it there). */
  recargarCaso: () => void;
  modulos: {
    datos: ModulosResponse | null;
    error: string | null;
    cambiar: (clave: string, activo: boolean, borrar: boolean) => Promise<boolean>;
    nombres: Record<string, string>;
    /** Read the modules and the actions again (after an error). */
    recargar: () => void;
  };
  acciones: {
    items: AccionPendiente[];
    decidir: (id: string, confirmar: boolean) => Promise<void>;
    recargar: () => void;
  };
  avisos: {
    items: AdvisorNotification[];
    cargando: boolean;
    error: string | null;
    marcarLeido: (id: string) => void;
    recargar: () => void;
  };
  /** Send a question to the advisor (goes to the conversation first). */
  preguntar: (texto: string) => void;
  /** Go to another panel's place (its `ruta`). */
  abrir: (id: string) => void;
  /** Figures the optimiser handed to the simulator for this conversation (null: none). */
  semillaSimulador: { id: number; seed: SimulatorSeed } | null;
  usarEnSimulador: (seed: SimulatorSeed) => void;
  /** Figures an answer handed to the optimiser or to Autónomos for this conversation (null: none). */
  semillaCalculo: { id: number; calculadora: CalculadoraConSemilla; cifras: Record<string, string> } | null;
  /** Open the optimiser or Autónomos with these figures typed over the account (the boxes' text, «1500,5»). */
  abrirConCifras: (calculadora: CalculadoraConSemilla, cifras: Record<string, string>) => void;
}

/** The calculators an answer can open with its figures, besides the simulator (which has its own seed). */
export type CalculadoraConSemilla = "optimizador" | "autonomos";

export interface PropsPanel {
  ctx: ContextoPanel;
  open: boolean;
  onClose: () => void;
}

/** Counters shown on the navigation (a badge). */
export interface Insignias {
  avisosSinLeer: number;
  accionesPendientes: number;
  datosEnExpediente: number;
}

/** What decides whether a panel is offered. */
export interface Visibilidad {
  /** Keys of the modules switched on, or null while unknown (an older backend, or still loading). */
  modulosActivos: Set<string> | null;
  /** Feature flags: what the server offers (`navegador`, `push`) and what the build hides. */
  flags: Record<string, boolean>;
  /** The backend has user accounts and somebody is signed in. */
  conCuenta: boolean;
}

export interface DefinicionPanel {
  /** Stable id (lowercase, digits and hyphens). Old links `/?panel=<id>` still use it and are sent to `ruta`. */
  id: string;
  /** Where it lives in the navigation (docs/ui/arbol-navegacion.md): the path that shows it, e.g. `/encargos/consejo`. */
  ruta: string;
  /** Short label for the sub-tabs and the command palette. */
  etiqueta: string;
  /**
   * The title of its page or sheet and the tab's tooltip: short (≤ 50 characters) and starting with the
   * label, so what a voice-control user says («Simulador») is the start of what they see (WCAG 2.5.3).
   */
  titulo: string;
  /** Extra words that find it in the command palette («simular la renta» finds the simulator). */
  palabras?: string;
  /** An Octicon (src/ui/iconos.ts). */
  icono: Icon;
  /**
   * How the shell shows it (docs/ui/sistema-de-diseno.md, «Página o diálogo»):
   *   "pagina"  — in the main column, under the destination that holds it (an area, Encargos, Tú).
   *   "dialogo" — a side sheet over the page (HojaLateral); for a quick look («Todos los avisos» over Hoy).
   * The panel's component renders only its content: the shell puts the title, icon and frame.
   */
  presentacion: "pagina" | "dialogo";
  /** Subtitle of the sheet or description of the page. */
  descripcion?: string;
  /** Width of the side sheet ("dialogo"): 480px by default. */
  ancho?: "medium" | "large" | "xlarge";
  /** Order among the panels of the same destination (lower first). */
  orden: number;
  /** Offered only while this module is switched on (offered while that is unknown). */
  modulo?: string;
  /** Offered only while this feature flag is on. */
  flag?: string;
  /** Offered only with accounts. */
  requiereCuenta?: boolean;
  /** A counter on its sub-tab; `etiqueta` is what a screen reader hears after the label («3 sin leer»). */
  insignia?: (insignias: Insignias) => { valor: number; etiqueta: string } | null;
  /** The panel module (lazy: its code is downloaded the first time it opens). */
  cargar: () => Promise<{ default: ComponentType<PropsPanel> }>;
}
