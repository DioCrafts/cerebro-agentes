import "../test/jsdom";

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CONSULTA_TACTIL_O_ESTRECHA } from "../lib/pantalla";
import { Composer } from "./Composer";

function pantalla(tactil: boolean) {
  vi.spyOn(window, "matchMedia").mockImplementation(
    (query: string) =>
      ({
      matches: tactil && query === CONSULTA_TACTIL_O_ESTRECHA,
      media: query,
      onchange: null,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => false,
    }) as MediaQueryList,
  );
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Composer", () => {
  it("on a computer, Enter sends and Shift+Enter adds a line", async () => {
    pantalla(false);
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<Composer onSubmit={onSubmit} onStop={vi.fn()} busy={false} />);
    const caja = screen.getByRole("textbox", { name: "Escribe tu mensaje" });
    expect(caja).toHaveAccessibleDescription(/Intro para enviar · Mayús \+ Intro para salto de línea/);
    await user.type(caja, "¿Cuánto pago{Shift>}{Enter}{/Shift}este año?");
    expect(onSubmit).not.toHaveBeenCalled();
    await user.keyboard("{Enter}");
    expect(onSubmit).toHaveBeenCalledWith("¿Cuánto pago\neste año?");
  });

  it("on a touch or narrow screen, Enter adds a line and the message goes with the button", async () => {
    pantalla(true);
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<Composer onSubmit={onSubmit} onStop={vi.fn()} busy={false} />);
    const caja = screen.getByRole("textbox", { name: "Escribe tu mensaje" });
    expect(caja).toHaveAccessibleDescription(/Intro añade una línea; envía con «Preguntar» o Ctrl \+ Intro/);
    expect(caja).toHaveAttribute("enterkeyhint", "enter");
    await user.type(caja, "Primera línea{Enter}segunda");
    expect(onSubmit).not.toHaveBeenCalled();
    expect(caja).toHaveValue("Primera línea\nsegunda");
    await user.click(screen.getByRole("button", { name: "Preguntar" }));
    expect(onSubmit).toHaveBeenCalledWith("Primera línea\nsegunda");
  });

  it("the send and stop buttons are 44 px high on a touch screen", () => {
    pantalla(true);
    const { rerender } = render(<Composer onSubmit={vi.fn()} onStop={vi.fn()} busy={false} />);
    expect(screen.getByRole("button", { name: "Preguntar" })).toHaveClass("pointer-coarse:min-h-11");
    rerender(<Composer onSubmit={vi.fn()} onStop={vi.fn()} busy />);
    expect(screen.getByRole("button", { name: "Detener" })).toHaveClass("pointer-coarse:min-h-11");
  });

  it("on a touch screen Ctrl+Enter still sends (a hardware keyboard)", async () => {
    pantalla(true);
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<Composer onSubmit={onSubmit} onStop={vi.fn()} busy={false} />);
    await user.type(screen.getByRole("textbox", { name: "Escribe tu mensaje" }), "¿Y el IVA?");
    await user.keyboard("{Control>}{Enter}{/Control}");
    expect(onSubmit).toHaveBeenCalledWith("¿Y el IVA?");
  });
});
