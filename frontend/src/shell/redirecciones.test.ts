import { describe, expect, it } from "vitest";

import { destinoDeEnlaceAntiguo } from "./redirecciones";

// The table «Pasa a» of the proposal (docs/ui/arbol-navegacion.md, «Enlaces antiguos»).
const TABLA: Record<string, string> = {
  avisos: "/hoy",
  modulos: "/areas",
  expediente: "/tu/lo-que-se/datos",
  preferencias: "/tu/lo-que-se/preferencias",
  recuerdos: "/tu/lo-que-se/recuerdos",
  simulador: "/areas/impuestos/calcular/simulador",
  autonomos: "/areas/impuestos/calcular/autonomos",
  optimizador: "/areas/impuestos/calcular/optimizador",
  planificar: "/areas/dinero/calcular/planificar",
  investigar: "/encargos/investigar",
  tareas: "/encargos/tareas",
  consejo: "/encargos/consejo",
  navegador: "/encargos/navegador",
  movil: "/tu/avisos",
  revision: "/tu/calidad",
  privacidad: "/tu/privacidad",
};

describe("enlaces antiguos /?panel=", () => {
  it.each(Object.entries(TABLA))("?panel=%s lleva a %s", (panel, destino) => {
    expect(destinoDeEnlaceAntiguo("/", `?panel=${panel}`)).toBe(destino);
  });

  it("el enlace de las notificaciones push ya enviadas lleva a Hoy", () => {
    expect(destinoDeEnlaceAntiguo("/", "?panel=avisos")).toBe("/hoy");
  });

  it("un panel desconocido y la raíz sin panel llevan a Hoy", () => {
    expect(destinoDeEnlaceAntiguo("/", "?panel=inventado")).toBe("/hoy");
    expect(destinoDeEnlaceAntiguo("/", "")).toBe("/hoy");
    expect(destinoDeEnlaceAntiguo("/index.html", "")).toBe("/hoy");
  });

  it("la vuelta de Google con ?correo= va a Conexiones y conserva el parámetro", () => {
    expect(destinoDeEnlaceAntiguo("/", "?correo=conectado")).toBe("/tu/conexiones?correo=conectado");
    expect(destinoDeEnlaceAntiguo("/", "?panel=modulos&correo=error")).toBe("/tu/conexiones?correo=error");
  });

  it("deja en paz las direcciones nuevas", () => {
    expect(destinoDeEnlaceAntiguo("/hoy", "")).toBeNull();
    expect(destinoDeEnlaceAntiguo("/tu/conexiones", "?correo=conectado")).toBeNull();
  });
});
