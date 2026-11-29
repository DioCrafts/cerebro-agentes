import "../test/jsdom";

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as api from "../api";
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

  it("attaches a document and saves what it says to the account, with the document as its origin", async () => {
    pantalla(false);
    const user = userEvent.setup();
    vi.spyOn(api, "analyzeDocument").mockResolvedValue({
      filename: "certificado.pdf",
      tipo_documento: "Certificado de retenciones",
      lectura: "texto",
      hechos_propuestos: [
        { name: "rendimiento_trabajo_bruto", value: 34000, evidencia: "Retribuciones dinerarias 34.000,00", origen: "texto" },
        { name: "retenciones", value: 5780, evidencia: "Retenciones 5.780,00", origen: "texto" },
      ],
      avisos: [],
    } as never);
    const caso = vi.fn().mockResolvedValue("c1");
    const onApply = vi.fn().mockResolvedValue(true);
    render(<Composer onSubmit={vi.fn()} onStop={vi.fn()} busy={false} adjuntar={{ caso, onApply }} />);
    await user.upload(screen.getByLabelText("Documento que adjuntar"), new File(["%PDF"], "certificado.pdf", { type: "application/pdf" }));
    const leido = await screen.findByRole("region", { name: "Lo que he leído en «certificado.pdf»" });
    await user.click(within(leido).getByRole("checkbox", { name: /^IRPF retenido en el año/ }));
    await user.click(within(leido).getByRole("button", { name: "Guardar 1 dato en tu cuenta" }));
    await waitFor(() => expect(onApply).toHaveBeenCalledWith("rendimiento_trabajo_bruto", 34000, "Certificado de retenciones", "c1"));
    expect(onApply).toHaveBeenCalledTimes(1);
    expect(await screen.findByRole("status")).toHaveTextContent("1 dato guardado en tu cuenta, con «Certificado de retenciones» como origen.");
    expect(screen.getByRole("button", { name: "Adjuntar un PDF o una foto" })).toBeInTheDocument();
  });
});
