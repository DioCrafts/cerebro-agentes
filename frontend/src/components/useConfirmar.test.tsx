import "../test/jsdom";

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { useConfirmar, useConfirmarAccion } from "./useConfirmar";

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
