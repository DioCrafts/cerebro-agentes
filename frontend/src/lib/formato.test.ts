import { describe, expect, it } from "vitest";

import { fecha, fechaHora, importe, importeUsd } from "./formato";
import { formatDate, formatMoney } from "./presentation";
import { euroPorEuro, resultadoTexto } from "./optimizador/textos";

// Intl writes a non-breaking space before the currency sign.
const nb = (s: string) => s.replace(/ /g, " ");

describe("importe", () => {
  it("always groups thousands, also with four digits (es-ES does not by default)", () => {
    expect(importe(1500)).toBe(nb("1.500,00 €"));
    expect(importe("1082.46")).toBe(nb("1.082,46 €"));
    expect(importe(1234567.891)).toBe(nb("1.234.567,89 €"));
  });

  it("never writes «-0,00 €»", () => {
    expect(importe(-0.001)).toBe(nb("0,00 €"));
    expect(importe("-1500")).toBe(nb("-1.500,00 €"));
  });

  it("keeps whole euros whole when asked, without losing the cents of a figure that has them", () => {
    expect(importe(6503, { centimos: "si-hay" })).toBe(nb("6.503 €"));
    expect(importe(6502.5, { centimos: "si-hay" })).toBe(nb("6.502,50 €"));
  });

  it("returns what it cannot read as it came", () => {
    expect(importe("n/d")).toBe("n/d");
    expect(importe("")).toBe("");
  });

  it("is what the rest of the app uses", () => {
    expect(formatMoney(1500)).toBe(importe(1500));
    expect(euroPorEuro("1500")).toBe(importe(1500));
    expect(resultadoTexto("-2500")).toBe(`${importe(2500)} a devolver`);
  });
});

describe("importeUsd", () => {
  it("keeps the council's and the research's costs in dollars: the server gives no exchange rate", () => {
    expect(importeUsd("0.40")).toBe(nb("0,40 USD"));
    expect(importeUsd(1250)).toBe(nb("1.250,00 USD"));
  });
});

describe("fecha", () => {
  it("writes «30 jun 2026», from a date or a date-time, without shifting the day", () => {
    expect(fecha("2026-06-30")).toBe("30 jun 2026");
    expect(fecha("2026-06-30T23:59:00Z")).toBe("30 jun 2026");
    expect(formatDate("2026-06-30")).toBe("30 jun 2026");
  });

  it("returns what is not a date as it came", () => {
    expect(fecha("mañana")).toBe("mañana");
    expect(fecha(null)).toBe("");
  });

  it("an instant with its time", () => {
    expect(fechaHora("2026-06-30T09:05:00")).toMatch(/^30 jun 2026,? 9:05$/);
  });
});
