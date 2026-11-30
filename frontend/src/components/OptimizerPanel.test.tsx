import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Fact } from "../api";
import * as apiOptimizador from "../apiOptimizador";
import { calculoEnMarcha, quitarCalculo } from "../lib/enMarcha";
import { simularMatchMedia } from "./calculos/entornoPruebas";
import { OptimizerPanel } from "./OptimizerPanel";

simularMatchMedia();

const fact = (name: string, value: Fact["value"], source = "user_edit"): Fact => ({
  fact_id: name,
  name,
  value,
  value_type: typeof value === "number" ? "number" : "string",
  source,
  confidence: 1,
  updated_at: "2026-11-12T09:00:00Z",
});

// Everything the first step asks for, as an account that already has it.
const COMPLETOS: Fact[] = [
  fact("rendimiento_trabajo_bruto", 34000, "documento:Nómina de octubre"),
  fact("cotizaciones_seguridad_social", 2160),
  fact("retenciones", 5780, "documento:Certificado de retenciones"),
  fact("aportacion_plan_pensiones", 0),
  fact("comunidad_autonoma", "Madrid", "llm_extractor"),
  fact("estado_civil", "soltero", "llm_extractor"),
  fact("edad", 41),
  fact("rendimiento_capital_mobiliario", 420, "llm_extractor"),
];

function renderPanel({ facts = [fact("rendimiento_trabajo_bruto", 30000)], onSaveFact = vi.fn().mockResolvedValue(true) } = {}) {
  const view = render(<OptimizerPanel caseId="c1" facts={facts} onSaveFact={onSaveFact} onOpenSimulator={() => undefined} onAbrirLoQueSe={() => undefined} />);
  return { onSaveFact, ...view };
}

afterEach(() => {
  quitarCalculo("optimizador");
  vi.restoreAllMocks();
});

describe("OptimizerPanel, step 1: Tus cifras", () => {
  it("lists what the account knows with its origin and asks only for what is missing", () => {
    renderPanel({ facts: COMPLETOS.filter((f) => f.name !== "aportacion_plan_pensiones" && f.name !== "edad") });
    const sabe = screen.getByRole("region", { name: "Esto es lo que sé de tu 2026" });
    expect(within(sabe).getByText("Salario bruto anual")).toBeInTheDocument();
    expect(within(sabe).getByText("34.000,00 €")).toBeInTheDocument();
    expect(within(sabe).getByText("nómina de octubre, 12 nov 2026")).toBeInTheDocument();
    expect(within(sabe).getByText("5 de 7 completas")).toBeInTheDocument();
    const faltan = screen.getByRole("region", { name: "Me faltan 2 cosas" });
    expect(within(faltan).getByRole("textbox", { name: "Ya aportado a tu plan este año" })).toHaveValue("");
    expect(within(faltan).getByRole("textbox", { name: "Tu edad" })).toBeInTheDocument();
    // What the account has is not asked again.
    expect(screen.queryByRole("textbox", { name: "Salario bruto anual" })).not.toBeInTheDocument();
  });

  it("with the account complete shows six controls at most", () => {
    const { container } = renderPanel({ facts: COMPLETOS });
    expect(screen.queryByRole("region", { name: /Me falta/ })).not.toBeInTheDocument();
    const paso = container.querySelector("[data-calculadora=optimizador]");
    const controles = paso?.querySelectorAll("button, input, select, textarea, a[href]") ?? [];
    expect(controles.length).toBeLessThanOrEqual(6);
    expect(screen.getByRole("button", { name: "Ver las 8 cifras" })).toBeInTheDocument();
  });

  it("tells a stated 0 from «no lo sé»", () => {
    renderPanel({ facts: COMPLETOS });
    screen.getByRole("button", { name: "Ver las 8 cifras" }).click();
    // The stored zero is a figure of the account, shown as such.
    return waitFor(() => expect(screen.getByText("Ya aportado a tu plan este año").closest("li")).toHaveTextContent("0,00 €"));
  });

  it("changing a figure in place writes it to the account at once", async () => {
    const user = userEvent.setup();
    const { onSaveFact } = renderPanel({ facts: COMPLETOS });
    await user.click(screen.getByRole("button", { name: "Cambiar salario bruto anual" }));
    const form = screen.getByRole("form", { name: "Cambiar «Salario bruto anual»" });
    const caja = within(form).getByRole("textbox", { name: "Salario bruto anual" });
    await user.clear(caja);
    await user.type(caja, "36.000");
    await user.click(within(form).getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(onSaveFact).toHaveBeenCalledWith("rendimiento_trabajo_bruto", 36000));
  });

  it("«Siguiente» saves the boxes that were missing and leaves an empty one out", async () => {
    const user = userEvent.setup();
    const { onSaveFact } = renderPanel({ facts: COMPLETOS.filter((f) => f.name !== "aportacion_plan_pensiones" && f.name !== "edad") });
    await user.type(screen.getByRole("textbox", { name: "Ya aportado a tu plan este año" }), "0");
    await user.click(screen.getByRole("button", { name: "Siguiente: qué estás dispuesto a hacer" }));
    await waitFor(() => expect(onSaveFact).toHaveBeenCalledWith("aportacion_plan_pensiones", 0));
    expect(onSaveFact).not.toHaveBeenCalledWith("edad", expect.anything());
    expect(await screen.findByRole("textbox", { name: "Lo que aún puedes aportar a tu plan" })).toBeInTheDocument();
    expect(screen.getByText("Qué estás dispuesto a hacer")).toHaveAttribute("aria-current", "step");
  });

  it("«Guardar y seguir luego» leaves the calculation in Hoy › En marcha", async () => {
    const user = userEvent.setup();
    renderPanel({ facts: COMPLETOS });
    await user.click(screen.getByRole("button", { name: "Guardar y seguir luego" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Lo tienes en Hoy › En marcha");
    expect(calculoEnMarcha("optimizador")).toMatchObject({ ruta: "/areas/impuestos/calcular/optimizador", detalle: "Paso 1 de 3: tus cifras" });
  });
});

describe("OptimizerPanel, step 2 and the plan", () => {
  async function aPaso2(user: ReturnType<typeof userEvent.setup>) {
    await user.click(screen.getByRole("button", { name: "Siguiente: qué estás dispuesto a hacer" }));
    await screen.findByRole("textbox", { name: "Lo que aún puedes aportar a tu plan" });
  }

  it("saves the constraints as one fact when the plan is calculated", async () => {
    const user = userEvent.setup();
    vi.spyOn(apiOptimizador, "optimizar").mockReturnValue(new Promise(() => undefined));
    const { onSaveFact } = renderPanel();
    await aPaso2(user);
    await user.type(screen.getByRole("textbox", { name: "Lo que aún puedes aportar a tu plan" }), "1500");
    await user.click(screen.getByRole("button", { name: "Calcular mi plan" }));
    await waitFor(() => expect(onSaveFact).toHaveBeenCalledWith("preferencias_optimizacion", JSON.stringify({ aportacion_maxima_pensiones: 1500 })));
  });

  it("marks a wrong figure", async () => {
    const user = userEvent.setup();
    renderPanel();
    await aPaso2(user);
    await user.type(screen.getByRole("textbox", { name: "Lo que aún puedes aportar a tu plan" }), "-5");
    expect(screen.getByText("No puede ser negativo.")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Hay un dato que revisar");
  });

  it("plans the year still running, not the case's: in November 2026 it asks for 2026", async () => {
    vi.useFakeTimers({ now: new Date("2026-11-29T10:00:00+01:00"), shouldAdvanceTime: true });
    try {
      const user = userEvent.setup({ advanceTimers: (ms) => vi.advanceTimersByTime(ms) });
      const optimizar = vi.spyOn(apiOptimizador, "optimizar").mockReturnValue(new Promise(() => undefined));
      renderPanel();
      await aPaso2(user);
      await user.click(screen.getByRole("button", { name: "Calcular mi plan" }));
      await waitFor(() => expect(optimizar).toHaveBeenCalled());
      expect(optimizar.mock.calls[0]?.[0]).toMatchObject({ case_id: "c1", ejercicio: 2026 });
    } finally {
      vi.useRealTimers();
    }
  });

  it("asks a married person for the spouse's figures in step 2", async () => {
    const user = userEvent.setup();
    renderPanel({ facts: [...COMPLETOS.filter((f) => f.name !== "estado_civil"), fact("estado_civil", "casado")] });
    expect(screen.getByRole("combobox", { name: "¿Declaráis juntos tu cónyuge y tú?" })).toHaveValue("");
    await aPaso2(user);
    expect(screen.getByRole("group", { name: "Las cifras de tu cónyuge" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Su salario bruto anual" })).toBeInTheDocument();
  });
});
