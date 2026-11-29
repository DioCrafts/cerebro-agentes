import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { Fact } from "../api";
import * as apiOptimizador from "../apiOptimizador";
import { simularMatchMedia } from "./calculos/entornoPruebas";
import { OptimizerPanel } from "./OptimizerPanel";

simularMatchMedia();

const fact = (name: string, value: Fact["value"]): Fact => ({ fact_id: name, name, value, value_type: "number", source: "user", confidence: 1, updated_at: "" });

function renderPanel(onSaveFact = vi.fn().mockResolvedValue(true)) {
  render(
    <OptimizerPanel
      caseId="c1"
      facts={[fact("rendimiento_trabajo_bruto", 30000)]}
      onSaveFact={onSaveFact}
      onOpenSimulator={() => undefined}
    />,
  );
  return onSaveFact;
}

describe("OptimizerPanel", () => {
  it("counts the changes and saves the constraints as one fact", async () => {
    const user = userEvent.setup();
    const onSaveFact = renderPanel();
    await user.type(screen.getByLabelText("Lo que aún puedes aportar a tu plan"), "1500");
    const guardar = screen.getByRole("button", { name: "Guardar este cambio en mi expediente" });
    await user.click(guardar);
    await waitFor(() => expect(onSaveFact).toHaveBeenCalledWith("preferencias_optimizacion", JSON.stringify({ aportacion_maxima_pensiones: 1500 })));
  });

  it("marks a wrong figure and does not offer to save it", async () => {
    const user = userEvent.setup();
    renderPanel();
    await user.type(screen.getByLabelText("Lo que aún puedes aportar a tu plan"), "-5");
    expect(screen.getByText("No puede ser negativo.")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Hay un dato que revisar");
    expect(screen.queryByRole("button", { name: /Guardar/ })).not.toBeInTheDocument();
  });

  it("plans the year still running, not the case's: in November 2026 it asks for 2026", async () => {
    vi.useFakeTimers({ now: new Date("2026-11-29T10:00:00+01:00"), shouldAdvanceTime: true });
    try {
      const user = userEvent.setup({ advanceTimers: (ms) => vi.advanceTimersByTime(ms) });
      const optimizar = vi.spyOn(apiOptimizador, "optimizar").mockReturnValue(new Promise(() => undefined));
      renderPanel();
      await user.click(screen.getByRole("button", { name: "Calcular mi plan" }));
      await waitFor(() => expect(optimizar).toHaveBeenCalled());
      expect(optimizar.mock.calls[0]?.[0]).toMatchObject({ case_id: "c1", ejercicio: 2026 });
    } finally {
      vi.useRealTimers();
      vi.restoreAllMocks();
    }
  });
});
