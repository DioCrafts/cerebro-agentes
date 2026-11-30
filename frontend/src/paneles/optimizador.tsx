// «Optimizar mis impuestos»: the year-end plan, shown as a page. It can hand its figures to the simulator.
// It plans the year still running, not the case's tax period (lib/optimizador/peticion.ts: ejercicioEnCurso).
//
// It reopens where the person left it («Guardar y seguir luego», lib/enMarcha.ts), or with the figures an answer
// handed over («Abrir en el optimizador con estas cifras»); each of those remounts it.

import { useState } from "react";

import { OptimizerPanel } from "../components/OptimizerPanel";
import { borradorValido } from "../components/optimizador/useOptimizador";
import { calculoEnMarcha } from "../lib/enMarcha";
import type { PropsPanel } from "./tipos";

export default function PanelOptimizador({ ctx }: PropsPanel) {
  // Read once per mount: what the person left for later.
  const [borrador] = useState(() => borradorValido(calculoEnMarcha("optimizador")));
  const semilla = ctx.semillaCalculo?.calculadora === "optimizador" ? ctx.semillaCalculo : null;
  return (
    <OptimizerPanel
      key={`optimizador-${ctx.conversacionId}${semilla ? `-cifras-${semilla.id}` : ""}`}
      caseId={ctx.caso.id}
      facts={ctx.caso.facts}
      onSaveFact={ctx.cambiarDato}
      busy={ctx.ocupado}
      onOpenSimulator={() => ctx.abrir("simulador")}
      onUseInSimulator={ctx.usarEnSimulador}
      onAbrirLoQueSe={() => ctx.abrir("expediente")}
      borrador={semilla ? null : borrador}
      semilla={semilla?.cifras ?? null}
    />
  );
}
