import { describe, expect, it } from "vitest";

import { accionesDeRespuesta, corregidosDespues, leeLaCuenta } from "./accionesRespuesta";

describe("accionesDeRespuesta", () => {
  it("opens the simulator with the figures of the last scenario over the base ones", () => {
    const [accion] = accionesDeRespuesta([
      {
        tool: "calcular_irpf",
        arguments: { datos: { rendimiento_trabajo_bruto: 34000, comunidad_autonoma: "Madrid" }, escenarios: [{ nombre: "Con plan", cambios: { aportacion_plan_pensiones: 1500.5 } }] },
      },
    ]);
    expect(accion).toEqual({
      destino: "simulador",
      etiqueta: "Abrir en el simulador con estas cifras",
      cifras: { rendimiento_trabajo_bruto: "34000", aportacion_plan_pensiones: "1500,5" },
      comunidad: "Madrid",
      tributacion: null,
    });
  });

  it("gives one action per calculator, the last one of each kind", () => {
    const acciones = accionesDeRespuesta([
      { tool: "buscar_fuentes", arguments: { consulta: "x" } },
      { tool: "calcular_modelo_130", arguments: { trimestre: 1, ingresos_acumulados: 1000 } },
      { tool: "calcular_modelo_130", arguments: { trimestre: 2, ingresos_acumulados: 5000, ejercicio: 2026 } },
      { tool: "optimizar_impuestos", arguments: { aportacion_maxima_pensiones: 1500, acepta_iliquidez: true } },
      { tool: "planificar_hogar", arguments: {} },
    ]);
    expect(acciones.map((a) => a.etiqueta)).toEqual(["Abrir en Autónomos con estas cifras", "Abrir en el optimizador con estas cifras", "Abrir en Planificar"]);
    expect(acciones[0]?.cifras).toEqual({ calculo: "m130", trimestre: "2", ingresos_acumulados: "5000" });
    expect(acciones[1]?.cifras).toEqual({ aportacion_maxima_pensiones: "1500", acepta_iliquidez: "true" });
  });

  it("offers nothing for an answer without calculations", () => {
    expect(accionesDeRespuesta([{ tool: "buscar_fuentes", arguments: {} }])).toEqual([]);
    expect(accionesDeRespuesta(undefined)).toEqual([]);
  });
});

describe("corregidosDespues", () => {
  const turno = { calculos: [{ tool: "calcular_irpf", arguments: {} }], datosUsados: ["rendimiento_trabajo_bruto", "edad"], respondidaEn: "2026-11-20T10:00:00Z" };

  it("names the figures the person corrected after an answer that read the account", () => {
    const facts = [
      { name: "rendimiento_trabajo_bruto", source: "user_edit", updated_at: "2026-11-21T09:00:00Z" },
      { name: "edad", source: "user_edit", updated_at: "2026-11-19T09:00:00Z" },
      { name: "retenciones", source: "user_edit", updated_at: "2026-11-21T09:00:00Z" },
    ];
    expect(corregidosDespues(turno, facts)).toEqual(["Salario bruto anual"]);
  });

  it("ignores what the advisor itself noted in a later conversation, and answers that did not read the account", () => {
    expect(corregidosDespues(turno, [{ name: "edad", source: "llm_extractor", updated_at: "2026-11-21T09:00:00Z" }])).toEqual([]);
    expect(leeLaCuenta([{ tool: "buscar_fuentes", arguments: {} }])).toBe(false);
    expect(corregidosDespues({ ...turno, calculos: [] }, [{ name: "edad", source: "user_edit", updated_at: "2026-11-21T09:00:00Z" }])).toEqual([]);
  });
});
