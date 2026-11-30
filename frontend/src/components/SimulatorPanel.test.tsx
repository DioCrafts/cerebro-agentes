import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "../api";
import { simularMatchMedia } from "./calculos/entornoPruebas";
import { SimulatorPanel } from "./SimulatorPanel";

simularMatchMedia();

const fact = (name: string, value: api.Fact["value"], source = "user_edit"): api.Fact => ({
  fact_id: name,
  name,
  value,
  value_type: typeof value === "number" ? "number" : "string",
  source,
  confidence: 1,
  updated_at: "2026-11-12T09:00:00Z",
});

describe("SimulatorPanel", () => {
  beforeEach(() => {
    vi.spyOn(api, "simulate").mockReturnValue(new Promise(() => undefined));
  });

  it("says so when a figure could not be saved, and keeps it on screen", async () => {
    const onSaveFact = vi.fn().mockResolvedValue(false);
    const user = userEvent.setup();
    render(<SimulatorPanel open caseId="c1" facts={[fact("rendimiento_trabajo_bruto", 30000)]} taxPeriod="2026" onSaveFact={onSaveFact} busy={false} />);
    await user.click(screen.getByText("Ingresos del año"));
    const salario = screen.getByRole("textbox", { name: /^Salario bruto/ });
    await user.clear(salario);
    await user.type(salario, "32000");
    await user.click(screen.getByRole("button", { name: "Guardar en mi cuenta" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("No se pudo guardar"));
    expect(onSaveFact).toHaveBeenCalledWith("rendimiento_trabajo_bruto", 32000);
    expect(screen.getByRole("textbox", { name: /^Salario bruto/ })).toHaveValue("32000");
  });

  it("asks first only for what a result needs and folds the rest", () => {
    render(<SimulatorPanel open caseId="c1" facts={[]} taxPeriod="2026" onSaveFact={vi.fn()} busy={false} />);
    const faltan = screen.getByRole("region", { name: "Para darte un resultado me falta" });
    expect(within(faltan).getByRole("textbox", { name: /^Salario bruto/ })).toBeInTheDocument();
    expect(within(faltan).getByRole("combobox", { name: "Comunidad autónoma" })).toBeInTheDocument();
    // Every other box is folded away.
    expect(screen.queryByRole("textbox", { name: "Hijos a cargo" })).not.toBeVisible();
  });

  it("starts from the account and says where each figure came from", () => {
    render(
      <SimulatorPanel
        open
        caseId="c1"
        facts={[fact("rendimiento_trabajo_bruto", 34000, "documento:Certificado de retenciones"), fact("comunidad_autonoma", "Madrid")]}
        taxPeriod="2026"
        onSaveFact={vi.fn()}
        busy={false}
      />,
    );
    expect(screen.queryByRole("region", { name: "Para darte un resultado me falta" })).not.toBeInTheDocument();
    const cuenta = screen.getByRole("region", { name: "De tu cuenta" });
    expect(within(cuenta).getByText("34.000,00 €")).toBeInTheDocument();
    expect(within(cuenta).getByText("certificado de retenciones, 12 nov 2026")).toBeInTheDocument();
  });
});
