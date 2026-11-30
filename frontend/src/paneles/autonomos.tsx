// «Autónomos»: models 130/303 and the activity's figures, shown as a page. An answer can open it with the figures
// of its calculation («Abrir en Autónomos con estas cifras»), which remounts it.

import { AutonomosPanel } from "../components/AutonomosPanel";
import type { PropsPanel } from "./tipos";

export default function PanelAutonomos({ ctx, open }: PropsPanel) {
  const semilla = ctx.semillaCalculo?.calculadora === "autonomos" ? ctx.semillaCalculo : null;
  return (
    <AutonomosPanel
      key={`autonomos-${ctx.conversacionId}${semilla ? `-cifras-${semilla.id}` : ""}`}
      open={open}
      taxPeriod={ctx.caso.taxPeriod}
      caseId={ctx.caso.id}
      facts={ctx.caso.facts}
      onSaveFact={ctx.cambiarDato}
      busy={ctx.ocupado}
      semilla={semilla?.cifras ?? null}
      // The panel has saved the income and expenses as facts of the case; the simulator works the
      // activity's net income out of them together with the rest of the case.
      onUse={() => ctx.abrir("simulador")}
    />
  );
}
