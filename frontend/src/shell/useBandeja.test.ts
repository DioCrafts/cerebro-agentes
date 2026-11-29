import { describe, expect, it } from "vitest";

import { accion, aviso } from "../test/bandeja";
import { etiquetaDias, fechaCorta, importe } from "./fechas";
import { bandejaDesde, diasHasta } from "./useBandeja";

const vacia = { cargando: false, error: null };

describe("bandeja de Hoy", () => {
  it("ordena lo que vence por fecha y deja lo demás en Novedades, de lo más nuevo a lo más viejo", () => {
    const b = bandejaDesde({
      avisos: {
        ...vacia,
        items: [
          aviso("tarde", { due_date: "2027-01-30" }),
          aviso("vieja", { created_at: "2026-11-01T00:00:00Z" }),
          aviso("pronto", { due_date: "2026-12-14" }),
          aviso("nueva", { created_at: "2026-11-28T00:00:00Z" }),
        ],
      },
      acciones: { items: [] },
      respondiendo: null,
    });
    expect(b.vencePronto.map((n) => n.id)).toEqual(["pronto", "tarde"]);
    expect(b.novedades.map((n) => n.id)).toEqual(["nueva", "vieja"]);
  });

  it("solo pide el visto bueno de lo pendiente; lo que se está haciendo va a En marcha", () => {
    const b = bandejaDesde({
      avisos: { ...vacia, items: [] },
      acciones: { items: [accion("a"), accion("b", { estado: "ejecutando" }), accion("c", { estado: "ejecutada" })] },
      respondiendo: { id: "conv", titulo: "Renta 2025" },
    });
    expect(b.vistoBueno.map((a) => a.id)).toEqual(["a"]);
    expect(b.enMarcha.map((e) => e.titulo)).toEqual(["Renta 2025", "Acción b"]);
    expect(b.enMarcha[0]?.conversacion).toBe("conv");
  });

  it("cuenta los días por fecha de calendario", () => {
    const hoy = new Date(2026, 10, 29, 23, 30);
    expect(diasHasta("2026-11-29", hoy)).toBe(0);
    expect(diasHasta("2026-12-14", hoy)).toBe(15);
    expect(diasHasta("2026-11-26T08:00:00Z", hoy)).toBe(-3);
    expect(diasHasta("sin fecha", hoy)).toBeNull();
  });

  it("escribe fechas, plazos e importes como los lee una persona", () => {
    expect(fechaCorta("2026-12-14")).toBe("14 dic 2026");
    expect(etiquetaDias(15).texto).toBe("15 días");
    expect(etiquetaDias(0).texto).toBe("Vence hoy");
    expect(etiquetaDias(-3)).toEqual({ texto: "Venció hace 3 días", variante: "danger" });
    expect(importe("1500")).toBe("1.500,00\u00a0€");
    expect(importe("a consultar")).toBe("a consultar");
  });
});
