// «Optimizar mis impuestos»: the best COMBINATION of the choices the law leaves to a household
// (filing jointly or not, pension contributions, the donation and the latent losses), from the
// deterministic optimiser behind POST /optimize — no model call. Every figure on this screen is
// the plan's; the screen never adds standalone savings up, and says which savings are deferrals.
//
// An assistant in three steps (docs/ui, «Un área por dentro»): «Tus cifras» (what the account says, each figure with
// its origin, and only what is missing), «Qué estás dispuesto a hacer» (the spouse's figures and the constraints) and
// «Tu plan». A plan computed from other inputs than the ones on screen is marked as outdated until it is recalculated.
//
// Everything starts from the account: the user's own facts, the spouse's figures (fact `datos_conyuge`) and the
// constraints (fact `preferencias_optimizacion`). The request always carries the screen's spouse figures and
// constraints in full, so the server's stored defaults never add something the screen does not show.
//
// Shown as a page (registro.ts: presentacion "pagina"): the shell puts the title and the frame.

import { clsx } from "clsx";
import { useRef } from "react";

import type { Fact } from "../api";
import { AvisoError, Label, Link, VisuallyHidden } from "../ui";
import { CheckIcon } from "../ui/iconos";
import { OptimizadorPlan } from "./optimizador/OptimizadorPlan";
import { PasoCifras } from "./optimizador/PasoCifras";
import { PasoDispuesto } from "./optimizador/PasoDispuesto";
import { type BorradorOptimizador, PASOS, type Paso, useOptimizador } from "./optimizador/useOptimizador";
import type { SimulatorSeed } from "./SimulatorPanel";

interface OptimizerPanelProps {
  caseId: string | null;
  facts: Fact[];
  /** Persist one fact to the case (null deletes it). Resolves true when saved. */
  onSaveFact?: (factName: string, value: string | number | boolean | null) => Promise<boolean>;
  busy?: boolean;
  /** Open the simulator (for data this screen does not ask, such as the detail of each child). */
  onOpenSimulator: () => void;
  /** Open the simulator with the plan's figures. */
  onUseInSimulator?: (seed: SimulatorSeed) => void;
  /** «Lo que sé de ti», where the children's detail and the spouse's figures are edited. */
  onAbrirLoQueSe?: () => void;
  /** Where the person left it («Guardar y seguir luego»). */
  borrador?: BorradorOptimizador | null;
  /** Figures an answer handed over («Abrir en el optimizador con estas cifras»), typed over the account. */
  semilla?: Record<string, string> | null;
}

/** The three steps as GitHub's progress list: done steps can be gone back to, the current one is marked. */
function Pasos({ actual, calculado, stale, onIr }: { actual: Paso; calculado: boolean; stale: boolean; onIr: (p: Paso) => void }) {
  const indice = PASOS.findIndex((p) => p.id === actual);
  return (
    <nav aria-label="Pasos del optimizador">
      <ol className="m-0 flex list-none flex-wrap items-center gap-x-2 gap-y-1 p-0 text-sm">
        {PASOS.map((p, i) => {
          const hecho = i < indice || (p.id === "plan" && calculado && actual !== "plan");
          const enCurso = i === indice;
          return (
            <li key={p.id} className="flex items-center gap-2">
              {i > 0 && <span aria-hidden className="hidden h-px w-6 bg-border-default sm:block" />}
              <span
                aria-hidden
                className={clsx("grid size-5 place-items-center rounded-full border text-xs", enCurso ? "border-transparent" : "border-border-default text-fg-muted")}
                // The current step filled with the accent, as Primer's progress steps (tokens of ui/tema.css).
                style={enCurso ? { background: "var(--bgColor-accent-emphasis)", color: "var(--fgColor-onEmphasis)" } : undefined}
              >
                {i < indice ? <CheckIcon size={12} /> : i + 1}
              </span>
              {hecho ? (
                <Link as="button" type="button" inline onClick={() => onIr(p.id)}>
                  {p.titulo}
                </Link>
              ) : (
                <span aria-current={enCurso ? "step" : undefined} className={enCurso ? "font-semibold" : "text-fg-muted"}>
                  {p.titulo}
                </span>
              )}
              {p.id === "plan" && stale && (
                <Label variant="attention" size="small">
                  desactualizado
                </Label>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

export function OptimizerPanel({ caseId, facts, onSaveFact, busy = false, onOpenSimulator, onUseInSimulator, onAbrirLoQueSe, borrador = null, semilla = null }: OptimizerPanelProps) {
  // Always mounted while the panel host keeps it: what was typed survives closing and reopening.
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const headlineRef = useRef<HTMLElement | null>(null);
  const o = useOptimizador({ caseId, facts, onSaveFact, onOpenSimulator, onUseInSimulator, borrador, semilla, scrollRef, headlineRef });
  const { state, stale, year, acciones } = o;
  const { tab, computed, loading, error } = state;

  const puedeGuardar = Boolean(caseId && onSaveFact);
  const titulo = PASOS.find((p) => p.id === tab)?.titulo ?? "";

  return (
    <div className="flex flex-col gap-4" data-calculadora="optimizador">
      <Pasos actual={tab} calculado={computed !== null} stale={stale} onIr={acciones.showTab} />

      <div ref={scrollRef} className="flex flex-col gap-4">
        <h2 id="opt-paso-titulo" tabIndex={-1} className="sr-only">
          {`Paso ${PASOS.findIndex((p) => p.id === tab) + 1} de 3: ${titulo}. Tu IRPF de ${computed?.plan.ejercicio ?? year}`}
        </h2>
        {error && tab === "plan" && (
          <div id="opt-error">
            <AvisoError frase="No he podido calcular tu plan." detalle={error} onReintentar={() => void o.acciones.calcular()}>
              {computed && <p className="m-0 text-xs">El plan de «Tu plan» es el del último cálculo que salió bien.</p>}
            </AvisoError>
          </div>
        )}
        {loading && <VisuallyHidden role="status">Calculando la mejor combinación…</VisuallyHidden>}
        <div key={tab}>
          {tab === "cifras" ? (
            <PasoCifras o={o} facts={facts} puedeGuardar={puedeGuardar} busy={busy} onAbrirLoQueSe={onAbrirLoQueSe ?? onOpenSimulator} />
          ) : tab === "dispuesto" ? (
            <PasoDispuesto o={o} puedeGuardar={puedeGuardar} busy={busy} />
          ) : (
            <OptimizadorPlan o={o} caseId={caseId} puedeUsarEnSimulador={Boolean(onUseInSimulator)} headlineRef={headlineRef} />
          )}
        </div>
      </div>

      <p className="m-0 text-xs text-fg-muted">Calculado con fórmulas fijas, sin inteligencia artificial. No sustituye al borrador de la Agencia Tributaria.</p>
    </div>
  );
}
