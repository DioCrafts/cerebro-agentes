import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { Citation } from "../api";
import { RichText } from "./RichText";

const cita = { fragment_id: "F1", title: "Ley 35/2006 del IRPF", section: "art. 19" } as unknown as Citation;

describe("RichText", () => {
  it("draws a Markdown table with its header, alignment and citations in the cells", async () => {
    const user = userEvent.setup();
    const onCite = vi.fn();
    const texto = ["Así queda:", "", "| Concepto | Importe |", "| :--- | ---: |", "| Cuota íntegra | 1.500,00 € [F1] |", "| A devolver | 320,00 € |"].join("\n");
    render(<RichText text={texto} citations={[cita]} onCite={onCite} />);
    const tabla = screen.getByRole("table");
    expect(within(tabla).getAllByRole("columnheader").map((c) => c.textContent)).toEqual(["Concepto", "Importe"]);
    const filas = within(tabla).getAllByRole("row");
    expect(filas).toHaveLength(3);
    expect(within(filas[2] as HTMLElement).getAllByRole("cell")[1]).toHaveStyle({ textAlign: "right" });
    await user.click(within(tabla).getByRole("button", { name: "Ver la fuente F1: Ley 35/2006 del IRPF" }));
    expect(onCite).toHaveBeenCalledWith("F1");
  });

  it("turns [texto](https://…) and bare addresses into links that open in a new tab", () => {
    render(<RichText text="Mira [la sede de la AEAT](https://sede.agenciatributaria.gob.es) o https://www.boe.es/diario_boe." />);
    const sede = screen.getByRole("link", { name: "la sede de la AEAT" });
    expect(sede).toHaveAttribute("href", "https://sede.agenciatributaria.gob.es/");
    expect(sede).toHaveAttribute("target", "_blank");
    expect(sede).toHaveAttribute("rel", "noopener noreferrer");
    // The full stop after the address is not part of it.
    expect(screen.getByRole("link", { name: "https://www.boe.es/diario_boe" })).toHaveAttribute("href", "https://www.boe.es/diario_boe");
  });

  it("never links an address that is not http(s)", () => {
    render(<RichText text="[pulsa aquí](javascript:alert(1))" />);
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(screen.getByText(/pulsa aquí/)).toBeInTheDocument();
  });

  it("a draft shows link text without anything focusable (it is aria-hidden while it streams)", () => {
    render(<RichText text="Ver [el BOE](https://www.boe.es)" draft />);
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(screen.getByText("el BOE")).toBeInTheDocument();
  });

  it("keeps a fenced code block as it was written, without reading Markdown inside it", () => {
    const { container } = render(<RichText text={["```json", '{ "importe": 1500, "**no**": true }', "```", "Después."].join("\n")} />);
    const bloque = container.querySelector("pre code");
    expect(bloque).toHaveTextContent('{ "importe": 1500, "**no**": true }');
    expect(container.querySelector("pre strong")).toBeNull();
    expect(screen.getByText("Después.")).toBeInTheDocument();
  });

  it("still reads headings, lists, quotes and inline code", () => {
    render(<RichText text={["### Plazos", "- Modelo `130`", "- Modelo 303", "> Aviso: puede cambiar."].join("\n")} />);
    expect(screen.getByRole("heading", { level: 3, name: "Plazos" })).toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByRole("blockquote")).toHaveTextContent("Aviso: puede cambiar.");
  });
});
