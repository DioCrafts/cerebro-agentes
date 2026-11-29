import { afterEach, describe, expect, it, vi } from "vitest";

import { streamAgent } from "./api";
import { isListaEncargos, listarEncargos, rutaEventosEncargos } from "./apiEncargos";
import { detenerTurno, importarChats, isChat, isTurnoIniciado, listarChats, rutaEventosTurno } from "./apiTurnos";
import { emptyConversation } from "./lib/storage";
import { cuerpoSse } from "./test/sse";

afterEach(() => vi.unstubAllGlobals());

function fetchFalso(respuesta: () => Response) {
  const fetch = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(() => Promise.resolve(respuesta()));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const turno = {
  id: "tur_1",
  conversacion_id: "conv_12345678",
  orden: 1,
  pregunta: "¿Cuánto pago?",
  estado: "en_curso",
  creado: "2026-11-29T10:00:00Z",
  actualizado: "2026-11-29T10:00:01Z",
  eventos: 3,
};

describe("durable turns", () => {
  it("streamAgent hands over the turn's ids from its first event", async () => {
    const trozos = [
      'id: 1\nevent: turno\ndata: {"turno_id": "tur_1", "conversacion_id": "conv_12345678"}\n\n',
      'id: 2\nevent: result\ndata: {"answer": "Nada", "mode": "verified", "citations": [], "claims": [], "warnings": [], "tool_trace": [], "obligations": [], "facts": [], "provider": "p", "model": "m"}\n\n',
    ];
    fetchFalso(() => new Response(cuerpoSse(trozos), { headers: { "Content-Type": "text/event-stream" } }));
    const onTurno = vi.fn();
    const respuesta = await streamAgent({ query: "¿Cuánto pago?", onTurno }, () => undefined);
    expect(onTurno).toHaveBeenCalledWith({ turno_id: "tur_1", conversacion_id: "conv_12345678" });
    expect(respuesta.answer).toBe("Nada");
  });

  it("builds the resume path and stops a turn", async () => {
    expect(rutaEventosTurno("tur/1")).toBe("/turnos/tur%2F1/eventos");
    const fetch = fetchFalso(() => Response.json({ turno: { ...turno, estado: "cancelado" }, detenido: true }));
    const detencion = await detenerTurno("tur_1");
    expect(detencion.detenido).toBe(true);
    expect(fetch.mock.calls[0]![0]).toMatch(/\/turnos\/tur_1\/detener$/);
    expect(fetch.mock.calls[0]![1]!.method).toBe("POST");
    expect(isTurnoIniciado({ turno_id: "a", conversacion_id: "b" })).toBe(true);
    expect(isTurnoIniciado({ turno_id: 1 })).toBe(false);
  });
});

describe("chats", () => {
  it("searches with the query string and validates the page", async () => {
    const fetch = fetchFalso(() =>
      Response.json({
        conversaciones: [{ id: "conv_12345678", titulo: "IRPF", creada: "x", actualizada: "x", turnos: 1, importada: false }],
        siguiente: null,
      }),
    );
    const lista = await listarChats({ q: "  educación ", limite: 20 });
    expect(lista.conversaciones[0]!.titulo).toBe("IRPF");
    expect(fetch.mock.calls[0]![0]).toMatch(/\/chats\?q=educaci%C3%B3n&limite=20$/);
  });

  it("imports only the conversations that have turns", async () => {
    const fetch = fetchFalso(() => Response.json({ momento: "x", importadas: 1, ya_estaban: 0, descartadas: 0 }));
    const llena = { ...emptyConversation("conv_lleno_1"), turns: [{ id: "t1", userText: "hola" } as never] };
    await importarChats([llena, emptyConversation("conv_vacio_1")]);
    const cuerpo = JSON.parse(fetch.mock.calls[0]![1]!.body as string) as { conversaciones: Array<{ id: string }> };
    expect(cuerpo.conversaciones.map((c) => c.id)).toEqual(["conv_lleno_1"]);
  });

  it("rejects a chat whose turns do not have the stored shape", () => {
    const base = { id: "c", titulo: "t", creada: "x", actualizada: "x", turnos: 1 };
    expect(isChat({ ...base, lista_turnos: [turno] })).toBe(true);
    expect(isChat({ ...base, lista_turnos: [{ ...turno, estado: "raro" }] })).toBe(false);
  });
});

describe("encargos", () => {
  it("sends repeated filters and validates every row", async () => {
    const fila = {
      id: "enc_1",
      tipo: "investigacion",
      titulo: "Guardería",
      estado: "en_marcha",
      estado_detalle: "en_curso",
      creado: "x",
      actualizado: "x",
      progreso: { texto: "Buscando" },
      enlace: "/encargos/investigacion/enc_1",
      api: "/encargos/investigacion/enc_1",
    };
    const fetch = fetchFalso(() => Response.json({ encargos: [fila], no_disponibles: [] }));
    await listarEncargos({ tipos: ["investigacion", "consejo"], estados: ["en_marcha"] });
    expect(fetch.mock.calls[0]![0]).toMatch(/\/encargos\?tipo=investigacion&tipo=consejo&estado=en_marcha$/);
    expect(isListaEncargos({ encargos: [{ ...fila, estado: "pendiente" }], no_disponibles: [] })).toBe(false);
    expect(rutaEventosEncargos("caso 1")).toBe("/encargos/eventos?case_id=caso+1");
  });
});
