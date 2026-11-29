// The account client (apiCuenta.ts): guards on the inbox and the narrowing of sources and urgencies.

import { afterEach, describe, expect, it, vi } from "vitest";

import { getBandeja, getCuenta } from "../apiCuenta";

function responde(cuerpo: unknown) {
  const fetch = vi.fn<(url: string) => Promise<Response>>(() => Promise.resolve(Response.json(cuerpo)));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

afterEach(() => vi.unstubAllGlobals());

const bandejaVacia = {
  case_id: "case_1",
  hoy: "2026-11-29",
  generada_el: "2026-11-29T09:00:00Z",
  visto_bueno: [],
  plazos: [],
  en_marcha: [],
  novedades: [],
  contadores: { visto_bueno: 0, plazos_vencidos: 0, plazos_esta_semana: 0, en_marcha: 0, novedades_sin_leer: 0 },
  fuentes_con_error: [],
};

describe("apiCuenta", () => {
  it("sends the user_id only when there is one", async () => {
    const fetch = responde({ case_id: "case_1", owner_id: "u1", ejercicio: "2026", casos_fusionados: 2, creada_el: "" });
    const cuenta = await getCuenta("web-1");
    expect(cuenta.case_id).toBe("case_1");
    expect(String(fetch.mock.calls[0]?.[0])).toContain("/cuenta?user_id=web-1");
  });

  it("drops inbox items of a source or urgency it does not know", async () => {
    responde({
      ...bandejaVacia,
      visto_bueno: [
        { id: "accion:a", fuente: "accion", titulo: "t", creada_el: "", confirmar: { ruta: "/acciones/a/confirmar" } },
        { id: "x:b", fuente: "algo_nuevo", titulo: "t", creada_el: "", confirmar: { ruta: "/x" } },
      ],
      plazos: [
        { id: "aviso:1", fuente: "aviso", titulo: "IBI", fecha: "2026-12-01", dias_restantes: 2, urgencia: "pronto", referencia: "1" },
        { id: "aviso:2", fuente: "aviso", titulo: "?", fecha: "2026-12-01", dias_restantes: 2, urgencia: "rarisimo", referencia: "2" },
      ],
    });
    const bandeja = await getBandeja("web-1");
    expect(bandeja.visto_bueno.map((v) => v.id)).toEqual(["accion:a"]);
    expect(bandeja.plazos.map((p) => p.id)).toEqual(["aviso:1"]);
  });

  it("rejects a body that is not an inbox", async () => {
    responde({ case_id: "case_1" });
    await expect(getBandeja("web-1")).rejects.toThrow();
  });
});
