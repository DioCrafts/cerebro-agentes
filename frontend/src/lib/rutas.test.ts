import { describe, expect, it } from "vitest";

import { leerRuta, rutaAHref } from "./rutas";

describe("rutas", () => {
  it("lee cada dirección del árbol y la vuelve a escribir igual", () => {
    for (const href of [
      "/hoy",
      "/hoy/avisos",
      "/c/abc-123",
      "/encargos",
      "/encargos/consejo",
      "/areas",
      "/areas/dinero/resumen",
      "/areas/impuestos/calcular",
      "/areas/impuestos/calcular/simulador",
      "/areas/casa/ajustes",
      "/tu/lo-que-se/recuerdos",
      "/tu/conexiones",
      "/tu/calidad",
    ]) {
      const ruta = leerRuta(href);
      expect(ruta, href).not.toBeNull();
      expect(rutaAHref(ruta!)).toBe(href);
    }
  });

  it("no reconoce lo que no está en el árbol", () => {
    for (const href of ["/", "/panel", "/areas/salud", "/areas/dinero/otra", "/areas/dinero/datos/x", "/tu/lo-que-se/otro", "/hoy/x", "/c/a/b"])
      expect(leerRuta(href), href).toBeNull();
  });

  it("un área sin pestaña abre su resumen", () => {
    expect(leerRuta("/areas/casa")).toEqual({ destino: "areas", area: "casa", pestana: "resumen", calculadora: null });
  });
});
