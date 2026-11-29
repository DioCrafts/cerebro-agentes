import "../test/primerEnJsdom";

import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { leerRuta } from "../lib/rutas";
import { REGISTRO } from "../paneles/registro";
import type { Insignias } from "../paneles/tipos";
import { ProveedorUI } from "../ui";
import { Areas } from "./Areas";
import { panelDeRuta, rutaCanonica } from "./destinos";
import { Encargos } from "./Encargos";
import { Tu } from "./Tu";

const insignias: Insignias = { avisosSinLeer: 0, accionesPendientes: 0, datosEnExpediente: 4 };

function ruta<D extends string>(href: string, destino: D) {
  const r = leerRuta(href);
  if (!r || r.destino !== destino) throw new Error(href);
  return r as Extract<NonNullable<ReturnType<typeof leerRuta>>, { destino: D }>;
}

describe("qué enseña cada sitio", () => {
  it("cada pestaña de un área monta su panel: Datos de Impuestos son los datos fiscales de Lo que sé de ti", () => {
    expect(panelDeRuta(leerRuta("/areas/impuestos/datos")!)).toBe("expediente");
    expect(panelDeRuta(leerRuta("/areas/casa/datos")!)).toBe("datos-casa");
    expect(panelDeRuta(leerRuta("/areas/dinero/ajustes")!)).toBe("ajustes-dinero");
    expect(panelDeRuta(leerRuta("/areas/dinero/resumen")!)).toBeNull();
  });

  it("/tu y /c llevan a su forma completa", () => {
    expect(rutaCanonica(leerRuta("/tu")!, "c1")).toEqual({ destino: "tu", seccion: "lo-que-se", sub: "datos" });
    expect(rutaCanonica(leerRuta("/c")!, "c1")).toEqual({ destino: "preguntar", conversacion: "c1" });
  });
});

describe("Áreas", () => {
  it("tiene las pestañas Resumen, Calcular, Datos y Ajustes, y Calcular lista las calculadoras del área", () => {
    render(
      <ProveedorUI>
        <Areas ruta={ruta("/areas/impuestos/calcular/simulador", "areas")} paneles={REGISTRO} modulos={null} avisos={[]} acciones={[]} onPreguntar={vi.fn()} onIr={vi.fn()} />
      </ProveedorUI>,
    );
    const pestanas = screen.getByRole("navigation", { name: "Secciones de Impuestos y trámites" });
    expect(within(pestanas).getAllByRole("link").map((a) => a.textContent)).toEqual(["Resumen", "Calcular", "Datos", "Ajustes"]);
    expect(within(pestanas).getByRole("link", { name: "Calcular" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: /Simulador de IRPF/ })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: /Autónomos/ })).toHaveAttribute("href", "/areas/impuestos/calcular/autonomos");
    expect(screen.getByRole("link", { name: /Optimizar tus impuestos/ })).toBeInTheDocument();
  });

  it("sin área, lista las tres", () => {
    render(
      <ProveedorUI>
        <Areas ruta={ruta("/areas", "areas")} paneles={REGISTRO} modulos={null} avisos={[]} acciones={[]} onPreguntar={vi.fn()} onIr={vi.fn()} />
      </ProveedorUI>,
    );
    for (const nombre of ["Dinero y gastos", "Casa y suministros", "Impuestos y trámites"]) expect(screen.getByRole("article", { name: nombre })).toBeInTheDocument();
  });
});

describe("Encargos", () => {
  it("es una sola lista con los cuatro tipos que se ofrecen", () => {
    render(<Encargos ruta={ruta("/encargos", "encargos")} paneles={REGISTRO.filter((p) => p.id !== "navegador")} onIr={vi.fn()} />);
    const lista = screen.getByRole("region", { name: "Qué puedes encargarme" });
    expect(within(lista).getByRole("link", { name: /Investigación con fuentes/ })).toHaveAttribute("href", "/encargos/investigar");
    expect(within(lista).getByRole("link", { name: /Consejo para decisiones difíciles/ })).toBeInTheDocument();
    expect(within(lista).queryByRole("link", { name: /Misión en una web/ })).not.toBeInTheDocument();
  });
});

describe("Tú", () => {
  const props = { paneles: REGISTRO, insignias, calidadVisible: false, onMostrarCalidad: vi.fn(), onAbrirPrivacidad: vi.fn(), onIr: vi.fn() };

  it("junta datos, preferencias y recuerdos en «Lo que sé de ti»", () => {
    render(<Tu {...props} ruta={ruta("/tu/lo-que-se/datos", "tu")} conCuenta />);
    const sub = screen.getByRole("navigation", { name: "Lo que sé de ti" });
    expect(within(sub).getByRole("link", { name: "Datos, 4 guardados" })).toHaveAttribute("aria-current", "page");
    expect(within(sub).getByRole("link", { name: "Preferencias" })).toHaveAttribute("href", "/tu/lo-que-se/preferencias");
    expect(within(sub).getByRole("link", { name: "Recuerdos" })).toBeInTheDocument();
    const secciones = screen.getByRole("navigation", { name: "Secciones de Tú" });
    expect(within(secciones).getByRole("link", { name: "Privacidad y cuenta" })).toBeInTheDocument();
    expect(within(secciones).queryByRole("link", { name: /Calidad/ })).not.toBeInTheDocument();
  });

  it("la revisión de errores queda plegada tras «Calidad del asistente»", () => {
    render(<Tu {...props} ruta={ruta("/tu/calidad", "tu")} conCuenta={false} />);
    expect(screen.getByRole("heading", { name: "Calidad del asistente" })).toBeInTheDocument();
    screen.getByRole("button", { name: "Mostrar la revisión de errores" }).click();
    expect(props.onMostrarCalidad).toHaveBeenCalled();
  });
});
