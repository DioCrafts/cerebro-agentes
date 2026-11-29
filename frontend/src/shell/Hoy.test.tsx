import "../test/primerEnJsdom";

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ProveedorUI } from "../ui";
import { accion, aviso } from "../test/bandeja";
import { Hoy, type HoyProps } from "./Hoy";
import { bandejaDesde } from "./useBandeja";
import { calculoEnMarcha, guardarCalculo } from "../lib/enMarcha";

function pintar(bandeja: HoyProps["bandeja"], extra: Partial<HoyProps> = {}) {
  const props: HoyProps = {
    bandeja,
    nombresModulos: { luz: "Luz y gas" },
    caja: <textarea aria-label="Escribe tu mensaje" />,
    vacio: <p>Tus áreas</p>,
    ocupado: false,
    onDecidir: vi.fn(() => Promise.resolve()),
    onMarcarLeido: vi.fn(),
    onPreguntar: vi.fn(),
    onAbrirConversacion: vi.fn(),
    hrefAvisos: "/hoy/avisos",
    hoy: new Date(2026, 10, 29),
    ...extra,
  };
  render(
    <ProveedorUI>
      <Hoy {...props} />
    </ProveedorUI>,
  );
  return props;
}

const llena = bandejaDesde({
  avisos: {
    cargando: false,
    error: null,
    items: [aviso("itv", { title: "ITV del coche", due_date: "2026-12-14" }), aviso("ley", { title: "Cambia la deducción por alquiler" })],
  },
  acciones: { items: [accion("pvpc", { resumen: "Cambiar a la tarifa PVPC" })] },
  respondiendo: null,
});

describe("Hoy", () => {
  it("pone la caja de preguntar arriba y las cuatro bandejas como regiones con nombre", () => {
    pintar({ ...llena, enMarcha: [{ id: "r", titulo: "Renta 2025", detalle: "Escribiendo la respuesta", conversacion: "c1" }] });
    const caja = screen.getByRole("textbox", { name: "Escribe tu mensaje" });
    const visto = screen.getByRole("region", { name: /Necesita tu visto bueno/ });
    expect(caja.compareDocumentPosition(visto) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByRole("region", { name: /Vence pronto/ })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: /En marcha/ })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: /Novedades/ })).toBeInTheDocument();
    expect(screen.queryByText("Tus áreas")).not.toBeInTheDocument();
  });

  it("dice quién propuso cada cosa y no la aprueba sin confirmar", async () => {
    const user = userEvent.setup();
    const { onDecidir } = pintar(llena);
    const visto = screen.getByRole("region", { name: /Necesita tu visto bueno/ });
    expect(within(visto).getByText("Lo propuso: Luz y gas")).toBeInTheDocument();
    await user.click(within(visto).getByRole("button", { name: "Dar el visto bueno" }));
    const dialogo = await screen.findByRole("alertdialog");
    await user.click(within(dialogo).getByRole("button", { name: "Cancelar" }));
    expect(onDecidir).not.toHaveBeenCalled();
    await user.click(within(visto).getByRole("button", { name: "Dar el visto bueno" }));
    await user.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Sí, ejecutarla ahora" }));
    expect(onDecidir).toHaveBeenCalledWith("pvpc", true);
  });

  it("enseña la fecha del plazo y los días que quedan", () => {
    pintar(llena);
    const vence = screen.getByRole("region", { name: /Vence pronto/ });
    expect(within(vence).getByText("Vence el 14 dic 2026")).toBeInTheDocument();
    expect(within(vence).getByText("15 días")).toBeInTheDocument();
  });

  it("marca una novedad como leída y lleva a todos los avisos", async () => {
    const { onMarcarLeido } = pintar(llena);
    const novedades = screen.getByRole("region", { name: /Novedades/ });
    await userEvent.click(within(novedades).getByRole("button", { name: "Marcar como leído" }));
    expect(onMarcarLeido).toHaveBeenCalledWith("ley");
    expect(screen.getByRole("link", { name: /Ver todos los avisos/ })).toHaveAttribute("href", "/hoy/avisos");
  });

  it("sin nada pendiente lo dice y enseña las áreas", () => {
    pintar(bandejaDesde({ avisos: { cargando: false, error: null, items: [] }, acciones: { items: [] }, respondiendo: null }));
    expect(screen.getByText(/No tienes nada pendiente/)).toBeInTheDocument();
    expect(screen.getByText("Tus áreas")).toBeInTheDocument();
    expect(screen.queryByRole("region")).not.toBeInTheDocument();
  });

  it("lists a calculation left for later in «En marcha», to go back to it or set it aside", async () => {
    const user = userEvent.setup();
    const calculo = { calculadora: "optimizador" as const, titulo: "Optimizar tu IRPF de 2026 antes del 31 de diciembre", detalle: "Paso 2 de 3: qué estás dispuesto a hacer", ruta: "/areas/impuestos/calcular/optimizador", actualizado: 1 };
    guardarCalculo(calculo);
    pintar(bandejaDesde({ avisos: { cargando: false, error: null, items: [] }, acciones: { items: [] }, respondiendo: null, calculos: [calculo] }));
    const enMarcha = screen.getByRole("region", { name: /En marcha/ });
    expect(within(enMarcha).getByText("Paso 2 de 3: qué estás dispuesto a hacer")).toBeInTheDocument();
    expect(within(enMarcha).getByRole("button", { name: "Seguir: Optimizar tu IRPF de 2026 antes del 31 de diciembre" })).toBeInTheDocument();
    await user.click(within(enMarcha).getByRole("button", { name: "Descartar" }));
    expect(calculoEnMarcha("optimizador")).toBeNull();
  });
});
