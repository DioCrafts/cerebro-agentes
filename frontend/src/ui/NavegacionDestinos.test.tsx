import "../test/primerEnJsdom";

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { AppsIcon, InboxIcon } from "./iconos";
import { BarraInferior, NavegacionLateral, type ItemNavegacion } from "./NavegacionDestinos";

const items = (alElegir = vi.fn()): ItemNavegacion[] => [
  { id: "hoy", etiqueta: "Hoy", href: "/hoy", icono: InboxIcon, actual: false, contador: 3, contadorEtiqueta: "3 esperan tu visto bueno", atajo: "g h", alElegir },
  {
    id: "areas",
    etiqueta: "Áreas",
    href: "/areas",
    icono: AppsIcon,
    actual: false,
    contiene: true,
    alElegir,
    hijos: [{ id: "area-casa", etiqueta: "Casa y suministros", href: "/areas/casa/resumen", actual: true, alElegir }],
  },
];

describe("navegación entre destinos", () => {
  it("la barra lateral son enlaces reales; el actual lleva aria-current y el contador se oye con su significado", () => {
    render(<NavegacionLateral aria-label="Destinos" items={items()} />);
    const nav = screen.getByRole("navigation", { name: "Destinos" });
    const hoy = within(nav).getByRole("link", { name: "Hoy, 3 esperan tu visto bueno" });
    expect(hoy).toHaveAttribute("href", "/hoy");
    expect(hoy).toHaveAttribute("aria-keyshortcuts", "g h");
    expect(within(nav).getByRole("link", { name: "Casa y suministros" })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("link", { name: "Áreas" })).not.toHaveAttribute("aria-current");
  });

  it("un clic normal navega dentro de la app; con ⌘ o Ctrl se deja al navegador", async () => {
    const alElegir = vi.fn();
    render(<NavegacionLateral aria-label="Destinos" items={items(alElegir)} />);
    await userEvent.click(screen.getByRole("link", { name: /^Hoy/ }));
    expect(alElegir).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByRole("link", { name: /^Hoy/ }), { skipHover: true });
    const enlace = screen.getByRole("link", { name: /^Hoy/ });
    enlace.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, ctrlKey: true }));
    expect(alElegir).toHaveBeenCalledTimes(2);
  });

  it("la barra inferior marca el destino que contiene la página actual", () => {
    render(<BarraInferior aria-label="Destinos" items={items()} />);
    const nav = screen.getByRole("navigation", { name: "Destinos" });
    expect(within(nav).getAllByRole("link")).toHaveLength(2);
    expect(within(nav).getByRole("link", { name: "Áreas" })).toHaveAttribute("aria-current", "page");
  });
});
