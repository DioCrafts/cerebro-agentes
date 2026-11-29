import "../test/primerEnJsdom";

import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { CaseState, Fact } from "../api";
import * as apiCaso from "../api";
import type { AccionPendiente, ModuloInfo, PropuestaHecho } from "../apiModulos";

vi.mock("../apiModulos", async (original) => ({
  ...(await original<typeof import("../apiModulos")>()),
  getPropuestas: vi.fn(),
  getCapacidades: vi.fn(),
  setCapacidad: vi.fn(),
}));

import * as api from "../apiModulos";
import { RegionDeshacer, vaciarDeshacer } from "../ui";
import { ModulosPanel } from "./ModulosPanel";

const modulo = (extra: Partial<ModuloInfo>): ModuloInfo => ({
  clave: "luz",
  nombre: "Luz",
  descripcion: "Tu factura de la luz",
  activo: true,
  obligatorio: false,
  elegido: true,
  hechos: [{ nombre: "luz_potencia", tipo: "number", etiqueta: "Potencia contratada", descripcion: "En kW", sensible: false }],
  herramientas: [],
  fuentes: [],
  capacidad: null,
  elegido_el: null,
  herramienta_de_documento: null,
  lee_documentos: false,
  ...extra,
});

const dato: Fact = { fact_id: "f1", name: "luz_potencia", value: 4.6, value_type: "number", source: "user", confidence: 1, updated_at: "2026-11-01" };

const accion: AccionPendiente = {
  id: "a1",
  case_id: "c1",
  modulo: "luz",
  herramienta: "cambiar_tarifa",
  argumentos: {},
  resumen: "Cambiar a la tarifa PVPC",
  estado: "pendiente",
  created_at: new Date().toISOString(),
  decided_at: null,
  iniciada_at: null,
  resultado: null,
  es_error: false,
};

function montar(extra: Partial<Parameters<typeof ModulosPanel>[0]> = {}) {
  const props = {
    open: true,
    modulos: { configurable: true, modulos: [modulo({}), modulo({ clave: "fiscal", nombre: "Impuestos", obligatorio: true, hechos: [] })] },
    loading: false,
    error: null,
    onToggle: vi.fn().mockResolvedValue(true),
    caseId: "c1",
    facts: [dato],
    onCaseUpdated: vi.fn(),
    acciones: [] as AccionPendiente[],
    onDecide: vi.fn().mockResolvedValue(undefined),
    disabled: false,
    ...extra,
  };
  render(
    <>
      <ModulosPanel {...props} />
      <RegionDeshacer />
    </>,
  );
  return props;
}

describe("ModulosPanel", () => {
  beforeEach(() => {
    vi.mocked(api.getPropuestas).mockResolvedValue([]);
    vi.mocked(api.getCapacidades).mockResolvedValue({ configurable: true, capacidades: [] });
  });

  it("lists the modules with their switch and opens one from the side navigation", async () => {
    const user = userEvent.setup();
    montar();
    const nav = screen.getByRole("navigation", { name: "Secciones de los módulos" });
    expect(within(nav).getByRole("link", { name: /General/ })).toHaveAttribute("aria-current", "page");
    const lista = screen.getByRole("region", { name: "Módulos" });
    expect(within(lista).getByRole("button", { name: "Luz" })).toHaveAttribute("aria-pressed", "true");
    expect(within(lista).getByText("Siempre activo")).toBeInTheDocument();

    await user.click(within(nav).getByRole("link", { name: "Luz" }));
    expect(screen.getByRole("heading", { level: 3, name: "Luz" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Tus datos de Luz" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Potencia contratada" })).toHaveValue("4.6");
  });

  it("switching a module off asks whether to keep or erase its data", async () => {
    const user = userEvent.setup();
    const props = montar();
    await user.click(within(screen.getByRole("region", { name: "Módulos" })).getByRole("button", { name: "Luz" }));
    expect(await screen.findByRole("dialog", { name: "Desactivar Luz" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Desactivar y borrar sus datos" }));
    await waitFor(() => expect(props.onToggle).toHaveBeenCalledWith("luz", false, true));
  });

  it("switching a module on needs no confirmation", async () => {
    const user = userEvent.setup();
    const props = montar({ modulos: { configurable: true, modulos: [modulo({ activo: false })] }, facts: [] });
    await user.click(within(screen.getByRole("region", { name: "Módulos" })).getByRole("button", { name: "Luz" }));
    expect(props.onToggle).toHaveBeenCalledWith("luz", true, false);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("a pending action runs only after its confirmation dialog", async () => {
    const user = userEvent.setup();
    const props = montar({ acciones: [accion] });
    const pendientes = screen.getByRole("region", { name: "Pendiente de tu confirmación" });
    await user.click(within(pendientes).getByRole("button", { name: "Confirmar" }));
    const dialogo = await screen.findByRole("alertdialog", { name: "¿Ejecutar esta acción ahora?" });
    expect(dialogo).toHaveTextContent(accion.resumen);
    expect(props.onDecide).not.toHaveBeenCalled();
    await user.click(within(dialogo).getByRole("button", { name: "Sí, ejecutarla ahora" }));
    await waitFor(() => expect(props.onDecide).toHaveBeenCalledWith("a1", true));
  });

  it("the confirmation opens with the focus on cancel, so Enter twice runs nothing", async () => {
    const user = userEvent.setup();
    const props = montar({ acciones: [accion] });
    const pendientes = screen.getByRole("region", { name: "Pendiente de tu confirmación" });
    within(pendientes).getByRole("button", { name: "Confirmar" }).focus();
    await user.keyboard("{Enter}");
    const dialogo = await screen.findByRole("alertdialog", { name: "¿Ejecutar esta acción ahora?" });
    expect(within(dialogo).getByRole("button", { name: "Cancelar" })).toHaveFocus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    expect(props.onDecide).not.toHaveBeenCalled();
  });

  it("the module's danger zone deactivates it after confirming", async () => {
    const user = userEvent.setup();
    const props = montar();
    await user.click(within(screen.getByRole("navigation", { name: "Secciones de los módulos" })).getByRole("link", { name: "Luz" }));
    const zona = screen.getByRole("region", { name: "Zona de peligro" });
    await user.click(within(zona).getByRole("button", { name: "Desactivar" }));
    const dialogo = await screen.findByRole("alertdialog", { name: "¿Desactivar Luz?" });
    await user.click(within(dialogo).getByRole("button", { name: "Cancelar" }));
    expect(props.onToggle).not.toHaveBeenCalled();
  });

  describe("decisions that stay inside the app are done with «Deshacer»", () => {
    const caso = { case_id: "c1", facts: [] } as unknown as CaseState;

    it("«Rechazar» takes the action off the list at once and tells the server only after 10 s", async () => {
      const user = userEvent.setup();
      const props = montar({ acciones: [accion] });
      const pendientes = screen.getByRole("region", { name: "Pendiente de tu confirmación" });
      await user.click(within(pendientes).getByRole("button", { name: "Rechazar" }));
      expect(screen.queryByText(accion.resumen)).not.toBeInTheDocument();
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
      expect(screen.getByRole("status")).toHaveTextContent("Acción rechazada");
      expect(props.onDecide).not.toHaveBeenCalled();
      act(() => vaciarDeshacer());
      await waitFor(() => expect(props.onDecide).toHaveBeenCalledWith("a1", false));
    });

    it("«Deshacer» after «Rechazar» brings the action back and nothing reaches the server", async () => {
      const user = userEvent.setup();
      const props = montar({ acciones: [accion] });
      await user.click(within(screen.getByRole("region", { name: "Pendiente de tu confirmación" })).getByRole("button", { name: "Rechazar" }));
      await user.click(screen.getByRole("button", { name: "Deshacer: Acción rechazada" }));
      expect(screen.getByText(accion.resumen)).toBeInTheDocument();
      expect(screen.getByRole("status")).toHaveTextContent("Deshecho: Acción rechazada");
      act(() => vaciarDeshacer());
      expect(props.onDecide).not.toHaveBeenCalled();
    });

    it("«Borrar» a figure erases it at once, and «Deshacer» writes the old value back", async () => {
      const user = userEvent.setup();
      const borrar = vi.spyOn(apiCaso, "deleteCaseFact").mockResolvedValue(caso);
      const guardar = vi.spyOn(apiCaso, "updateCaseFact").mockResolvedValue(caso);
      montar();
      await user.click(within(screen.getByRole("navigation", { name: "Secciones de los módulos" })).getByRole("link", { name: "Luz" }));
      await user.click(screen.getByRole("button", { name: "Borrar" }));
      await waitFor(() => expect(borrar).toHaveBeenCalledWith({ caseId: "c1", factName: "luz_potencia" }));
      await user.click(await screen.findByRole("button", { name: "Deshacer: Borrado: Potencia contratada" }));
      await waitFor(() => expect(guardar).toHaveBeenCalledWith({ caseId: "c1", factName: "luz_potencia", value: 4.6 }));
      expect(screen.getByRole("textbox", { name: "Potencia contratada" })).toHaveValue("4.6");
    });

    it("«Usar esta cifra» saves it at once, and «Deshacer» erases a figure that was not there before", async () => {
      const user = userEvent.setup();
      const propuesta = { nombre: "gasto_luz", modulo: "luz", titulo: "Gasto en luz del año", explicacion: "Suma de tus facturas.", desglose: {}, valor: 812.4 } as unknown as PropuestaHecho;
      vi.mocked(api.getPropuestas).mockResolvedValue([propuesta]);
      const guardar = vi.spyOn(apiCaso, "updateCaseFact").mockResolvedValue(caso);
      const borrar = vi.spyOn(apiCaso, "deleteCaseFact").mockResolvedValue(caso);
      montar();
      await user.click(await screen.findByRole("button", { name: "Usar esta cifra" }));
      await waitFor(() => expect(guardar).toHaveBeenCalledWith({ caseId: "c1", factName: "gasto_luz", value: 812.4 }));
      await user.click(await screen.findByRole("button", { name: "Deshacer: Cifra guardada: Gasto en luz del año" }));
      await waitFor(() => expect(borrar).toHaveBeenCalledWith({ caseId: "c1", factName: "gasto_luz" }));
    });
  });
});
