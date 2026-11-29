import { describe, expect, it, vi } from "vitest";

import { leerRuta } from "../lib/rutas";
import { panelDeRuta } from "../shell/destinos";
import { REGISTRO, precargarPanel, rutaDePanel } from "./registro";
import type { DefinicionPanel } from "./tipos";

describe("registro de paneles", () => {
  it("cada panel tiene una etiqueta y una dirección únicas", () => {
    expect(new Set(REGISTRO.map((p) => p.etiqueta)).size).toBe(REGISTRO.length);
    expect(new Set(REGISTRO.map((p) => p.ruta)).size).toBe(REGISTRO.length);
  });

  it("la dirección de cada panel es un sitio del árbol que muestra justo ese panel", () => {
    for (const p of REGISTRO) {
      const ruta = leerRuta(p.ruta);
      expect(ruta, p.ruta).not.toBeNull();
      expect(panelDeRuta(ruta!)).toBe(p.id);
      expect(rutaDePanel(p.id)).toBe(p.ruta);
    }
  });

  it("el título empieza por la etiqueta visible y es corto (WCAG 2.5.3)", () => {
    for (const p of REGISTRO) {
      expect(p.titulo.startsWith(p.etiqueta.split(" ")[0] ?? "")).toBe(true);
      expect(p.titulo.length).toBeLessThanOrEqual(50);
    }
  });

  it("las insignias dicen qué cuentan sin repetir la etiqueta", () => {
    const insignias = { avisosSinLeer: 3, accionesPendientes: 1, datosEnExpediente: 4 };
    for (const p of REGISTRO) {
      const insignia = p.insignia?.(insignias);
      if (insignia) expect(insignia.etiqueta.startsWith(p.etiqueta)).toBe(false);
    }
  });

  it("precarga el chunk de un panel una vez, y lo reintenta si la descarga falla", async () => {
    const base = REGISTRO[0] as DefinicionPanel;
    const cargar = vi.fn<DefinicionPanel["cargar"]>().mockRejectedValueOnce(new Error("sin red"));
    const panel: DefinicionPanel = { ...base, id: "prueba-precarga", cargar };
    precargarPanel(panel);
    precargarPanel(panel);
    expect(cargar).toHaveBeenCalledTimes(1);
    await vi.waitFor(() => {
      precargarPanel(panel);
      expect(cargar).toHaveBeenCalledTimes(2);
    });
    precargarPanel(panel);
    expect(cargar).toHaveBeenCalledTimes(2);
  });
});
