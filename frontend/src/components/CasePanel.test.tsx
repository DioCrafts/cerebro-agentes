import "../test/primerEnJsdom";

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Fact } from "../api";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getCalendar: vi.fn(),
  analyzeDocument: vi.fn(),
}));

import * as api from "../api";
import { CasePanel } from "./CasePanel";

function tipoDe(value: Fact["value"]): Fact["value_type"] {
  if (Array.isArray(value)) return "array";
  if (typeof value === "string") return "string";
  if (typeof value === "number") return "number";
  if (typeof value === "boolean") return "boolean";
  return "object";
}

const hecho = (name: string, value: Fact["value"]): Fact => ({
  fact_id: name,
  name,
  value,
  value_type: tipoDe(value),
  source: "user",
  confidence: 1,
  updated_at: "2026-11-01",
});

function montar(extra: Partial<Parameters<typeof CasePanel>[0]> = {}) {
  const props = {
    facts: [hecho("ciudad", "Valencia")],
    taxPeriod: "2025",
    obligations: [],
    caseId: "c1",
    onChangeFact: vi.fn().mockResolvedValue(true),
    saving: null,
    error: null,
    disabled: false,
    ...extra,
  };
  render(<CasePanel {...props} />);
  return props;
}

describe("CasePanel", () => {
  beforeEach(() => {
    vi.mocked(api.getCalendar).mockResolvedValue({ vencimientos: [], aviso: "" } as never);
  });

  it("explains what will appear while there are no facts", () => {
    montar({ facts: [], taxPeriod: null });
    expect(screen.getByRole("heading", { name: "Todavía no he anotado nada" })).toBeInTheDocument();
  });

  it("shows the facts as rows; the fiscal year cannot be deleted", () => {
    montar();
    const datos = screen.getByRole("region", { name: "Tus datos" });
    expect(within(datos).getAllByRole("listitem")).toHaveLength(2);
    expect(within(datos).getByText("Valencia")).toBeInTheDocument();
    expect(within(datos).queryByRole("button", { name: /Eliminar «Periodo fiscal»|Eliminar «Ejercicio/ })).not.toBeInTheDocument();
  });

  it("edits a fact in place", async () => {
    const user = userEvent.setup();
    const props = montar();
    const editar = screen.getAllByRole("button", { name: /^Editar «/ }).at(-1);
    if (!editar) throw new Error("no edit button");
    await user.click(editar);
    const campo = screen.getByRole("textbox");
    await user.clear(campo);
    await user.type(campo, "Alicante");
    await user.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(props.onChangeFact).toHaveBeenCalledWith("ciudad", "Alicante"));
  });

  it("Escape cancels the edit without saving", async () => {
    const user = userEvent.setup();
    const props = montar();
    const editar = screen.getAllByRole("button", { name: /^Editar «/ }).at(-1);
    if (!editar) throw new Error("no edit button");
    await user.click(editar);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(props.onChangeFact).not.toHaveBeenCalled();
  });

  it("deletes a fact only after confirming", async () => {
    const user = userEvent.setup();
    const props = montar();
    const borrar = screen.getAllByRole("button", { name: /^Eliminar «/ })[0];
    if (!borrar) throw new Error("no delete button");

    await user.click(borrar);
    await user.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Cancelar" }));
    expect(props.onChangeFact).not.toHaveBeenCalled();

    await user.click(borrar);
    await user.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Eliminar" }));
    await waitFor(() => expect(props.onChangeFact).toHaveBeenCalledWith("ciudad", null));
  });

  it("says where each fact came from", () => {
    montar({ facts: [{ ...hecho("retenciones", 5780), source: "documento:Certificado de retenciones", updated_at: "2026-11-03T10:00:00Z" }] });
    expect(screen.getByText("certificado de retenciones, 3 nov 2026")).toBeInTheDocument();
  });

  it("adds the spouse's figures from here, as one fact", async () => {
    const user = userEvent.setup();
    const props = montar();
    await user.click(screen.getByRole("button", { name: "Añadir las cifras de tu cónyuge" }));
    const form = screen.getByRole("form", { name: "Editar las cifras de tu cónyuge" });
    await user.type(within(form).getByRole("textbox", { name: "Su salario bruto anual" }), "21.000");
    await user.type(within(form).getByRole("textbox", { name: "Su edad" }), "39");
    await user.click(within(form).getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(props.onChangeFact).toHaveBeenCalledWith("datos_conyuge", JSON.stringify({ rendimiento_trabajo_bruto: 21000, edad: 39 })));
  });

  it("edits the children's detail from here", async () => {
    const user = userEvent.setup();
    const props = montar({ facts: [hecho("descendientes", JSON.stringify([{ edad: 4 }]))] });
    await user.click(screen.getByRole("button", { name: "Editar «Detalle de cada hijo»" }));
    const form = screen.getByRole("form", { name: "Editar el detalle de tus hijos" });
    // A new child without a date or an age cannot be saved yet.
    await user.click(within(form).getByRole("button", { name: "Añadir otro hijo" }));
    expect(within(form).getByRole("button", { name: "Guardar" })).toBeDisabled();
    await user.click(within(form).getAllByRole("button", { name: /^Quitar/ }).at(-1) as HTMLElement);
    await user.click(within(form).getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(props.onChangeFact).toHaveBeenCalledWith("descendientes", expect.stringMatching(/^\[\{.*"edad":4.*\}\]$/)));
  });
});
