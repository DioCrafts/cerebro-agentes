import "../test/jsdom";

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { HojaLateral, RegionDeshacer } from "../ui";
import { Confirmaciones } from "./Confirmaciones";
import { useConfirmar, useConfirmarAccion, useConfirmarSalida, useDeshacer } from "./useConfirmar";

function Accion({ alDecidir }: { alDecidir: (si: boolean) => void }) {
  const confirmarAccion = useConfirmarAccion();
  return (
    <button type="button" onClick={() => void confirmarAccion("Enviar 120,00 € a Aguas del Sur").then(alDecidir)}>
      Confirmar
    </button>
  );
}

function Borrar({ alDecidir, tipo }: { alDecidir: (si: boolean) => void; tipo?: "danger" | "primary" }) {
  const confirmar = useConfirmar();
  return (
    <button type="button" onClick={() => void confirmar("¿Eliminar la conversación?", "No se puede deshacer.", "Eliminar", tipo).then(alDecidir)}>
      Eliminar
    </button>
  );
}

describe("useConfirmarAccion", () => {
  it("shows the summary of the action and runs it only from its own button", async () => {
    const user = userEvent.setup();
    const alDecidir = vi.fn();
    render(<Accion alDecidir={alDecidir} />);
    await user.click(screen.getByRole("button", { name: "Confirmar" }));

    const dialogo = await screen.findByRole("alertdialog", { name: "¿Ejecutar esta acción ahora?" });
    expect(dialogo).toHaveTextContent("Enviar 120,00 € a Aguas del Sur");
    expect(dialogo).toHaveTextContent("Tiene efectos fuera de la app");
    expect(alDecidir).not.toHaveBeenCalled();

    await user.click(within(dialogo).getByRole("button", { name: "Sí, ejecutarla ahora" }));
    await waitFor(() => expect(alDecidir).toHaveBeenCalledWith(true));
  });

  it("opens with the focus on cancel: Enter on the opener and again on the dialog confirms nothing", async () => {
    const user = userEvent.setup();
    const alDecidir = vi.fn();
    render(<Accion alDecidir={alDecidir} />);
    screen.getByRole("button", { name: "Confirmar" }).focus();
    await user.keyboard("{Enter}");

    const dialogo = await screen.findByRole("alertdialog", { name: "¿Ejecutar esta acción ahora?" });
    expect(within(dialogo).getByRole("button", { name: "Cancelar" })).toHaveFocus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(alDecidir).toHaveBeenCalledWith(false));
    expect(alDecidir).toHaveBeenCalledTimes(1);
  });

  it("Escape cancels too", async () => {
    const user = userEvent.setup();
    const alDecidir = vi.fn();
    render(<Accion alDecidir={alDecidir} />);
    await user.click(screen.getByRole("button", { name: "Confirmar" }));
    await screen.findByRole("alertdialog");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(alDecidir).toHaveBeenCalledWith(false));
  });
});

describe("useConfirmar", () => {
  it.each(["danger", "primary"] as const)("a %s dialog starts on cancel as well", async (tipo) => {
    const user = userEvent.setup();
    const alDecidir = vi.fn();
    render(<Borrar alDecidir={alDecidir} tipo={tipo} />);
    await user.click(screen.getByRole("button", { name: "Eliminar" }));

    const dialogo = await screen.findByRole("alertdialog", { name: "¿Eliminar la conversación?" });
    expect(dialogo).toHaveTextContent("No se puede deshacer.");
    expect(within(dialogo).getByRole("button", { name: "Cancelar" })).toHaveFocus();
    await user.click(within(dialogo).getByRole("button", { name: "Eliminar" }));
    await waitFor(() => expect(alDecidir).toHaveBeenCalledWith(true));
  });
});

describe("useConfirmarSalida (level 2: it leaves the app but can be undone)", () => {
  function Borrador({ alDecidir }: { alDecidir: (si: boolean) => void }) {
    const confirmarSalida = useConfirmarSalida();
    return (
      <button
        type="button"
        onClick={() =>
          void confirmarSalida({
            titulo: "¿Guardar este borrador en Gmail?",
            sale: "Hola, adjunto la factura de noviembre.",
            destino: "Tu Gmail, carpeta Borradores",
            propuesto: "El área Correo",
            comoSeDeshace: "Bórralo en Gmail. No se envía nada.",
            boton: "Guardar el borrador",
          }).then(alDecidir)
        }
      >
        Preparar
      </button>
    );
  }

  it("shows what leaves, where to, who proposed it and how to undo it; the main button acts", async () => {
    const user = userEvent.setup();
    const alDecidir = vi.fn();
    render(
      <>
        <Borrador alDecidir={alDecidir} />
        <Confirmaciones />
      </>,
    );
    await user.click(screen.getByRole("button", { name: "Preparar" }));
    const hoja = await screen.findByRole("dialog", { name: "¿Guardar este borrador en Gmail?" });
    expect(within(hoja).getByRole("region", { name: "Lo que sale de la app" })).toHaveTextContent("adjunto la factura de noviembre");
    expect(hoja).toHaveTextContent("Tu Gmail, carpeta Borradores");
    expect(hoja).toHaveTextContent("El área Correo");
    expect(hoja).toHaveTextContent("Bórralo en Gmail. No se envía nada.");
    await user.click(within(hoja).getByRole("button", { name: "Guardar el borrador" }));
    await waitFor(() => expect(alDecidir).toHaveBeenCalledWith(true));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("«Ahora no» and Escape answer no", async () => {
    const user = userEvent.setup();
    const alDecidir = vi.fn();
    render(
      <>
        <Borrador alDecidir={alDecidir} />
        <Confirmaciones />
      </>,
    );
    await user.click(screen.getByRole("button", { name: "Preparar" }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Ahora no" }));
    await waitFor(() => expect(alDecidir).toHaveBeenCalledWith(false));
    await user.click(screen.getByRole("button", { name: "Preparar" }));
    await screen.findByRole("dialog");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(alDecidir).toHaveBeenCalledTimes(2));
    expect(alDecidir).toHaveBeenLastCalledWith(false);
  });
});

describe("useDeshacer (level 1: it can be undone inside the app)", () => {
  function Saltar({ aplicar, deshacer }: { aplicar?: () => void; deshacer?: () => void }) {
    const hacer = useDeshacer();
    return (
      <button type="button" onClick={() => hacer(deshacer ? { mensaje: "Dato borrado", deshacer } : { mensaje: "Paso saltado", aplicar: aplicar ?? (() => undefined) })}>
        Hacerlo
      </button>
    );
  }

  it("asks nothing and reads the message out in a live region", async () => {
    const user = userEvent.setup();
    render(
      <>
        <Saltar />
        <RegionDeshacer />
      </>,
    );
    const region = screen.getByRole("status");
    expect(region).toHaveAttribute("aria-live", "polite");
    expect(region).toBeEmptyDOMElement();
    await user.click(screen.getByRole("button", { name: "Hacerlo" }));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(region).toHaveTextContent("Paso saltado");
    expect(within(region).getByRole("button", { name: "Deshacer: Paso saltado" })).toBeInTheDocument();
  });

  it("an operation already done is reverted by «Deshacer»", async () => {
    const user = userEvent.setup();
    const deshacer = vi.fn();
    render(
      <>
        <Saltar deshacer={deshacer} />
        <RegionDeshacer />
      </>,
    );
    await user.click(screen.getByRole("button", { name: "Hacerlo" }));
    await user.click(screen.getByRole("button", { name: "Deshacer: Dato borrado" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Deshecho: Dato borrado"));
    expect(deshacer).toHaveBeenCalledTimes(1);
  });

  it("the buttons go to the newest region on screen (inside an open sheet, so the focus trap reaches them)", async () => {
    const user = userEvent.setup();
    render(
      <>
        <Saltar />
        <RegionDeshacer />
        <HojaLateral open onClose={() => undefined} titulo="Tareas">
          <p>Contenido</p>
        </HojaLateral>
      </>,
    );
    await user.click(screen.getByRole("button", { name: "Hacerlo" }));
    const hoja = screen.getByRole("dialog", { name: "Tareas" });
    expect(within(hoja).getByRole("button", { name: "Deshacer: Paso saltado" })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^Deshacer/ })).toHaveLength(1);
  });

  it("leaving the page runs what was waiting", async () => {
    const aplicar = vi.fn();
    const user = userEvent.setup();
    render(<Saltar aplicar={aplicar} />);
    await user.click(screen.getByRole("button", { name: "Hacerlo" }));
    window.dispatchEvent(new Event("pagehide"));
    await waitFor(() => expect(aplicar).toHaveBeenCalledTimes(1));
  });
});
