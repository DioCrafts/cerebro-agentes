// The state of «Optimizar mis impuestos» in one reducer: what is typed over the account, the step of the assistant
// (Tus cifras → Qué estás dispuesto a hacer → Tu plan), the plan last computed and the save. The request and the
// save themselves are pure (lib/optimizador).
//
// A figure changed on «Tus cifras» is written to the account at once: the simulator, Autónomos and the chat read the
// same value. What is typed in the boxes that were missing is written on «Siguiente»; what is chosen on step 2, on
// «Calcular mi plan». «Guardar y seguir luego» writes everything and leaves the calculation in Hoy › En marcha.

import { type FormEvent, type RefObject, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { flushSync } from "react-dom";

import type { Fact } from "../../api";
import { ApiError } from "../../api";
import type { PlanOptimo } from "../../apiOptimizador";
import { optimizar } from "../../apiOptimizador";
import { type CalculoEnMarcha, guardarCalculo, quitarCalculo } from "../../lib/enMarcha";
import { newId } from "../../lib/id";
import {
  type BaseExpediente,
  EXTRA_NAMES,
  FIELD_BY_NAME,
  LIMIT_NAMES,
  type LimitName,
  type Position,
  SPOUSE,
  baseDeExpediente,
  nuevaPosicion,
} from "../../lib/optimizador/campos";
import { type ValorHecho, cambiosPendientes, trasGuardar } from "../../lib/optimizador/guardado";
import { DATOS_CONYUGE, PREFERENCIAS_OPTIMIZACION } from "../../lib/expediente";
import { type FormularioOptimizador, FORMULARIO_VACIO, construirPeticion, ejercicioEnCurso, resolver } from "../../lib/optimizador/peticion";
import { amountText, humanizeOptimizeError, parseAmount, planEnSimulador, resultadoTexto, todayInSpain } from "../../lib/optimizador/textos";
import type { SimulatorSeed } from "../SimulatorPanel";

/** The three steps of the assistant. */
export type Paso = "cifras" | "dispuesto" | "plan";
/** @deprecated the steps used to be two tabs; kept for the pieces that still say «tab». */
export type Tab = Paso;

export const PASOS: Array<{ id: Paso; titulo: string }> = [
  { id: "cifras", titulo: "Tus cifras" },
  { id: "dispuesto", titulo: "Qué estás dispuesto a hacer" },
  { id: "plan", titulo: "Tu plan" },
];

/** Where the person was, kept by «Guardar y seguir luego» (lib/enMarcha.ts). */
export interface BorradorOptimizador {
  paso: Paso;
  form: FormularioOptimizador;
}

export const RUTA_OPTIMIZADOR = "/areas/impuestos/calcular/optimizador";

/** A draft read back from storage, if it has the shape this version writes. */
export function borradorValido(calculo: CalculoEnMarcha | null): BorradorOptimizador | null {
  const b = calculo?.borrador as Partial<BorradorOptimizador> | undefined;
  if (!b || typeof b !== "object" || !b.form || typeof b.form !== "object") return null;
  const paso = b.paso === "dispuesto" || b.paso === "cifras" ? b.paso : "cifras";
  return { paso, form: { ...FORMULARIO_VACIO, ...b.form } };
}

export interface Computed {
  plan: PlanOptimo;
  key: string;
  /** The figures the plan was computed from (to carry it over to the simulator). */
  datos: Record<string, unknown>;
  comunidad: string | null;
}

interface Estado {
  form: FormularioOptimizador;
  tab: Tab;
  cifrasOpen: boolean | null;
  sections: Record<string, boolean>;
  computed: Computed | null;
  loading: boolean;
  error: string | null;
  saving: boolean;
  saveError: string | null;
  /** «Guardar y seguir luego» just worked (a status line says so). */
  paraLuego: boolean;
  /** The figure of «Tus cifras» being changed in place (its name). */
  cambiando: string | null;
}

type Accion =
  | { type: "form"; update: (form: FormularioOptimizador) => FormularioOptimizador }
  | { type: "tab"; tab: Tab }
  | { type: "cifras"; open: boolean }
  | { type: "section"; name: string; open: boolean }
  | { type: "calculando" }
  | { type: "calculado"; computed: Computed }
  | { type: "fallo"; error: string }
  | { type: "fin-calculo" }
  | { type: "guardando" }
  | { type: "guardado"; fact: string }
  | { type: "fallo-guardado"; error: string }
  | { type: "fin-guardado" }
  | { type: "para-luego"; hecho: boolean }
  | { type: "cambiando"; name: string | null };

const INICIAL: Estado = {
  form: FORMULARIO_VACIO,
  tab: "cifras",
  cifrasOpen: null,
  sections: {},
  computed: null,
  loading: false,
  error: null,
  saving: false,
  saveError: null,
  paraLuego: false,
  cambiando: null,
};

function reducer(state: Estado, action: Accion): Estado {
  switch (action.type) {
    case "form":
      return { ...state, form: action.update(state.form), paraLuego: false };
    case "tab":
      return { ...state, tab: action.tab, cambiando: null };
    case "cifras":
      return { ...state, cifrasOpen: action.open };
    case "section":
      return { ...state, sections: { ...state.sections, [action.name]: action.open } };
    case "calculando":
      return { ...state, loading: true, error: null };
    case "calculado":
      return { ...state, computed: action.computed, tab: "plan" };
    case "fallo":
      return { ...state, error: action.error };
    case "fin-calculo":
      return { ...state, loading: false };
    case "guardando":
      return { ...state, saving: true, saveError: null };
    case "guardado":
      return { ...state, form: trasGuardar(state.form, action.fact) };
    case "fallo-guardado":
      return { ...state, saveError: action.error };
    case "fin-guardado":
      return { ...state, saving: false };
    case "para-luego":
      return { ...state, paraLuego: action.hecho };
    case "cambiando":
      return { ...state, cambiando: action.name, saveError: null };
  }
}

export interface OpcionesOptimizador {
  caseId: string | null;
  facts: Fact[];
  onSaveFact?: (factName: string, value: ValorHecho) => Promise<boolean>;
  onOpenSimulator: () => void;
  onUseInSimulator?: (seed: SimulatorSeed) => void;
  /** Where the person left it last time («Guardar y seguir luego»), read once on mount. */
  borrador?: BorradorOptimizador | null;
  /** Figures to start from (an answer's «Abrir en el optimizador con estas cifras»), typed over the account. */
  semilla?: Record<string, string> | null;
  /** The scrolling area both tabs share, and the plan's headline (focused once a plan arrives). */
  scrollRef: RefObject<HTMLDivElement | null>;
  headlineRef: RefObject<HTMLElement | null>;
}

/** A problem of a box on «Tus cifras» (the user's own figures, the region, the marital status). */
function esDeCifras(id: string): boolean {
  const name = id.slice(4);
  return id.startsWith("opt-") && (FIELD_BY_NAME.has(name) || name === "comunidad_autonoma" || name === "estado_civil");
}

function enfocar(id: string | undefined) {
  if (!id) return;
  const el = document.getElementById(id);
  el?.scrollIntoView({ block: "center" });
  el?.focus();
}

export function useOptimizador({ caseId, facts, onSaveFact, onOpenSimulator, onUseInSimulator, borrador = null, semilla = null, scrollRef, headlineRef }: OpcionesOptimizador) {
  const [state, dispatch] = useReducer(reducer, null, (): Estado => {
    if (borrador) return { ...INICIAL, tab: borrador.paso, form: borrador.form };
    if (semilla) {
      // An answer's figures: the constraints (what can still be contributed, the donation…) to step 2, the rest
      // over the account's figures on step 1.
      const limites = new Set<string>(LIMIT_NAMES);
      const edits: Record<string, string> = {};
      const limitEdits: Partial<Record<LimitName, string>> = {};
      for (const [k, v] of Object.entries(semilla)) {
        if (limites.has(k)) limitEdits[k as LimitName] = v;
        else if (FIELD_BY_NAME.has(k)) edits[k] = v;
      }
      if (semilla.acepta_iliquidez === "true" || semilla.acepta_iliquidez === "false")
        return { ...INICIAL, form: { ...FORMULARIO_VACIO, edits, limitEdits, iliquidezEdit: semilla.acepta_iliquidez === "true" ? "si" : "no" } };
      return { ...INICIAL, form: { ...FORMULARIO_VACIO, edits, limitEdits } };
    }
    return INICIAL;
  });
  const [today] = useState(todayInSpain);
  const abortRef = useRef<AbortController | null>(null);

  // A request still running when the panel goes away is cancelled.
  useEffect(() => () => abortRef.current?.abort(), []);

  const base: BaseExpediente = useMemo(() => baseDeExpediente(facts), [facts]);
  const { form, computed } = state;
  const vista = resolver(form, base);
  const peticion = construirPeticion(form, base, vista, { facts, caseId, today });
  const guardado = cambiosPendientes(form, base, vista, peticion);
  const problemIds = Object.keys(peticion.problems);
  const stale = computed !== null && computed.key !== peticion.key;
  // The year still running (until 31 December), not the case's: see ejercicioEnCurso.
  const year = peticion.body.ejercicio ?? ejercicioEnCurso(today);
  const conExpediente = Boolean(caseId);
  const caseHasIncome = ["rendimiento_trabajo_bruto", "rendimiento_actividad_neto"].some((name) => name in base.baseline);

  const setForm = (update: (f: FormularioOptimizador) => FormularioOptimizador) => dispatch({ type: "form", update });
  /** Edit the rows (the first edit starts from the stored ones). */
  const setPositions = (update: (prev: Position[]) => Position[]) =>
    setForm((f) => ({ ...f, positionsEdit: update(f.positionsEdit ?? base.positionsBaseline) }));

  async function calcular(event?: FormEvent) {
    event?.preventDefault();
    if (problemIds.length > 0) {
      const enCifras = problemIds.find((id) => esDeCifras(id));
      flushSync(() => {
        dispatch({ type: "tab", tab: enCifras ? "cifras" : "dispuesto" });
        if (enCifras) dispatch({ type: "cifras", open: true });
      });
      enfocar(enCifras ?? problemIds[0]);
      return;
    }
    // What was chosen goes to the account first: the next time nothing is asked again.
    if (onSaveFact && guardado.pendientes.length > 0) await saveToCase();
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const snapshot = { key: peticion.key, datos: { ...peticion.datos }, comunidad: form.comunidadEdit };
    dispatch({ type: "calculando" });
    try {
      const plan = await optimizar(peticion.body, controller.signal);
      flushSync(() => dispatch({ type: "calculado", computed: { plan, ...snapshot } }));
      quitarCalculo("optimizador");
      headlineRef.current?.focus();
      headlineRef.current?.scrollIntoView({ block: "start" });
    } catch (err) {
      if (controller.signal.aborted) return;
      dispatch({
        type: "fallo",
        error: err instanceof ApiError ? humanizeOptimizeError(err.message, err.status) : "No se pudo calcular el plan: comprueba tu conexión e inténtalo de nuevo.",
      });
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        dispatch({ type: "fin-calculo" });
      }
    }
  }

  /** Take the user to the place where a missing figure is typed (or add it inline). */
  function completar(name: string) {
    let target: string | null = null;
    if (name === "conyuge") target = `opt-conyuge-${SPOUSE[0]?.name ?? ""}`;
    else if (name === "estado_civil" || name === "comunidad_autonoma") target = `opt-${name}`;
    else if (name === "perdidas_latentes") {
      const existing = vista.positions.find((p) => p.clase === "perdida");
      const row = existing ?? nuevaPosicion("perdida", newId());
      target = `opt-pos-${row.id}-importe`;
      if (!existing) flushSync(() => setPositions((prev) => [...prev, row]));
    } else if (FIELD_BY_NAME.has(name)) target = `opt-${name}`;
    if (target === null) {
      onOpenSimulator();
      return;
    }
    const enCifras = name === "estado_civil" || name === "comunidad_autonoma" || FIELD_BY_NAME.has(name);
    flushSync(() => {
      dispatch({ type: "tab", tab: enCifras ? "cifras" : "dispuesto" });
      if (name === "conyuge" && !vista.married) setForm((f) => ({ ...f, estadoEdit: "casado" }));
      if (FIELD_BY_NAME.has(name) || name === "estado_civil" || name === "comunidad_autonoma") dispatch({ type: "cifras", open: true });
      if (EXTRA_NAMES.has(name)) setForm((f) => (f.extraFields.includes(name) ? f : { ...f, extraFields: [...f.extraFields, name] }));
    });
    enfocar(target);
  }

  /** Switch tab and start it from the top (the two tabs share one scrolling area). */
  function showTab(next: Tab) {
    flushSync(() => dispatch({ type: "tab", tab: next }));
    if (scrollRef.current) scrollRef.current.scrollTop = 0;
  }

  function goToData() {
    showTab("cifras");
    document.getElementById("opt-paso-titulo")?.focus();
  }

  /** A figure of «Tus cifras» changed in place: written to the account at once. */
  async function guardarCifra(name: string, value: ValorHecho): Promise<boolean> {
    if (!onSaveFact) return false;
    dispatch({ type: "guardando" });
    try {
      const ok = await onSaveFact(name, value);
      if (!ok) {
        dispatch({ type: "fallo-guardado", error: "No se pudo guardar el cambio en tu cuenta. Inténtalo de nuevo." });
        return false;
      }
      dispatch({ type: "guardado", fact: name });
      dispatch({ type: "cambiando", name: null });
      return true;
    } catch {
      dispatch({ type: "fallo-guardado", error: "No se pudo guardar en tu cuenta: comprueba tu conexión e inténtalo de nuevo." });
      return false;
    } finally {
      dispatch({ type: "fin-guardado" });
    }
  }

  /** From «Tus cifras» to step 2: the boxes that were missing go to the account (an empty one is «no lo sé»). */
  async function siguiente() {
    const problema = problemIds.find((id) => esDeCifras(id));
    if (problema) {
      flushSync(() => dispatch({ type: "cifras", open: true }));
      enfocar(problema);
      return;
    }
    if (onSaveFact) {
      // The person's own figures, and the filing plan if it was answered here («¿Declaráis juntos…?»): it is not
      // asked again. The spouse's figures and the other constraints are step 2's.
      const propias = guardado.pendientes.filter(
        ([name]) => name !== DATOS_CONYUGE && (name !== PREFERENCIAS_OPTIMIZACION || state.form.tributacionEdit !== null),
      );
      if (propias.length > 0 && !(await guardarPendientes(propias))) return;
    }
    showTab("dispuesto");
    document.getElementById("opt-paso-titulo")?.focus();
  }

  /** «Guardar y seguir luego»: everything typed goes to the account, and the calculation waits in Hoy › En marcha. */
  async function seguirLuego() {
    if (onSaveFact && guardado.pendientes.length > 0 && problemIds.length === 0 && !(await guardarPendientes(guardado.pendientes))) return;
    const paso: Paso = state.tab === "plan" ? "dispuesto" : state.tab;
    const numero = PASOS.findIndex((p) => p.id === paso) + 1;
    guardarCalculo({
      calculadora: "optimizador",
      titulo: `Optimizar tu IRPF de ${year} antes del 31 de diciembre`,
      detalle: `Paso ${numero} de 3: ${PASOS[numero - 1]?.titulo.toLowerCase() ?? ""}`,
      ruta: RUTA_OPTIMIZADOR,
      // What could not be saved (a box with a problem) is kept so it is not lost.
      borrador: { paso, form: state.form } satisfies BorradorOptimizador,
    });
    dispatch({ type: "para-luego", hecho: true });
  }

  async function saveToCase() {
    await guardarPendientes(guardado.pendientes);
  }

  async function guardarPendientes(pendientes: Array<[string, ValorHecho]>): Promise<boolean> {
    if (!onSaveFact) return false;
    dispatch({ type: "guardando" });
    try {
      for (const [name, value] of pendientes) {
        if (!(await onSaveFact(name, value))) {
          dispatch({ type: "fallo-guardado", error: "No se pudo guardar todo en tu cuenta. Lo que no se guardó sigue en el formulario." });
          return false;
        }
        dispatch({ type: "guardado", fact: name });
      }
      return true;
    } catch {
      dispatch({ type: "fallo-guardado", error: "No se pudo guardar en tu cuenta: comprueba tu conexión e inténtalo de nuevo." });
      return false;
    } finally {
      dispatch({ type: "fin-guardado" });
    }
  }

  /** Back to what the case says, everywhere on «Tus datos» (the date of the plan is not in the case). */
  function undoChanges() {
    setForm((f) => ({ ...FORMULARIO_VACIO, extraFields: f.extraFields, fechaEdit: f.fechaEdit }));
  }

  function sendToSimulator() {
    if (!computed || !onUseInSimulator) return;
    const { plan } = computed;
    const figure = (name: string) => {
      const typed = computed.datos[name];
      if (typeof typed === "number") return typed;
      return parseAmount(base.baseline[name]) ?? 0;
    };
    const mapped = planEnSimulador(plan, figure);
    if (!mapped.ok) return;
    const seedEdits: Record<string, string> = {};
    for (const [name, v] of Object.entries(computed.datos)) {
      if (typeof v === "number") seedEdits[name] = amountText(v);
      else if (typeof v === "boolean") seedEdits[name] = String(v);
    }
    for (const [name, v] of Object.entries(mapped.cambios)) seedEdits[name] = amountText(v);
    onUseInSimulator({
      edits: seedEdits,
      tributacion: mapped.tributacion,
      comunidad: computed.comunidad,
      note: `Cifras del plan óptimo cargadas: con ellas el plan da ${resultadoTexto(plan.optimo.resultado_total)}. Si cambias algo aquí, el plan deja de ser el óptimo calculado.`,
    });
  }

  function addPosition(clase: Position["clase"]) {
    const row = nuevaPosicion(clase, newId());
    flushSync(() => setPositions((prev) => [...prev, row]));
    document.getElementById(`opt-pos-${row.id}-importe`)?.focus();
  }

  function addExtra(name: string) {
    flushSync(() => setForm((f) => ({ ...f, extraFields: [...f.extraFields, name] })));
    document.getElementById(`opt-${name}`)?.focus();
  }

  const section = (name: string, fallback = false) => state.sections[name] ?? fallback;

  return {
    state,
    base,
    vista,
    peticion,
    guardado,
    problemIds,
    stale,
    today,
    year,
    conExpediente,
    showCifras: state.cifrasOpen ?? !(conExpediente && caseHasIncome),
    acciones: {
      calcular,
      completar,
      showTab,
      goToData,
      guardarCifra,
      siguiente,
      seguirLuego,
      cambiar: (name: string | null) => dispatch({ type: "cambiando", name }),
      saveToCase,
      undoChanges,
      sendToSimulator,
      addPosition,
      addExtra,
      setPositions,
      setPosition: (id: string, patch: Partial<Position>) => setPositions((prev) => prev.map((p) => (p.id === id ? { ...p, ...patch } : p))),
      setEdit: (name: string, raw: string) => setForm((f) => ({ ...f, edits: { ...f.edits, [name]: raw } })),
      setSpouseEdit: (name: string, raw: string) => setForm((f) => ({ ...f, spouseEdits: { ...f.spouseEdits, [name]: raw } })),
      setLimit: (name: LimitName, raw: string) => setForm((f) => ({ ...f, limitEdits: { ...f.limitEdits, [name]: raw } })),
      setForm,
      setCifrasOpen: (open: boolean) => dispatch({ type: "cifras", open }),
      section,
      toggleSection: (name: string, fallback = false) => dispatch({ type: "section", name, open: !section(name, fallback) }),
    },
  };
}

export type Optimizador = ReturnType<typeof useOptimizador>;
export type { ValorHecho };
