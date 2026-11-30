import "../test/jsdom";

import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createRef } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Citation } from "../api";
import type { ChatTurn, Conversation } from "../lib/storage";
import { crearAlmacenTurno } from "../shell/turnoEnCurso";
import { anuncioRespuesta } from "./conversacion/anuncio";
import { Hilo } from "./Hilo";

function cita(n: number): Citation {
  return { fragment_id: `F${n}`, title: `Ley ${n}`, section: "general", url: null, text: "…" } as unknown as Citation;
}

function turno(id: string, citas: number, extra: Partial<ChatTurn> = {}): ChatTurn {
  return {
    id,
    userText: `Pregunta ${id}`,
    envelope: { answer: `Respuesta ${id}`, mode: "verified", citations: Array.from({ length: citas }, (_, i) => cita(i + 1)), warnings: [] },
    claims: [],
    obligations: [],
    activity: [],
    elapsedMs: 0,
    ...extra,
  } as unknown as ChatTurn;
}

function conversacion(turns: ChatTurn[], id = "c1"): Conversation {
  return { id, title: "Conversación", caseId: null, turns, facts: [], obligations: [], taxPeriod: null, updatedAt: 0 };
}

const scrollIntoView = vi.fn();

function desplazarA(y: number) {
  Object.defineProperty(window, "scrollY", { value: y, configurable: true });
  window.dispatchEvent(new Event("scroll"));
}

beforeEach(() => {
  Element.prototype.scrollIntoView = scrollIntoView;
  Object.defineProperty(window, "innerHeight", { value: 800, configurable: true });
  Object.defineProperty(document.documentElement, "scrollHeight", { value: 5000, configurable: true });
  desplazarA(4200);
});
afterEach(() => scrollIntoView.mockReset());

function montar(turns: ChatTurn[], busy: boolean) {
  const almacen = crearAlmacenTurno();
  const lastTurnRef = createRef<HTMLElement | null>();
  const bottomRef = createRef<HTMLDivElement | null>();
  const props = { turno: almacen, highlightedId: null, onSubmit: vi.fn(), onCite: vi.fn(), lastTurnRef, bottomRef };
  const vista = render(<Hilo active={conversacion(turns)} busy={busy} {...props} />);
  return {
    almacen,
    lastTurnRef,
    cambiar: (nuevos: ChatTurn[], ocupado: boolean, id = "c1") => vista.rerender(<Hilo active={conversacion(nuevos, id)} busy={ocupado} {...props} />),
  };
}

describe("Hilo", () => {
  it("says «Respuesta lista» with the number of sources when an answer lands, and nothing for a conversation that opens", () => {
    const { cambiar } = montar([turno("t1", 1)], false);
    const region = screen.getAllByRole("status").find((r) => r.classList.contains("sr-only"));
    expect(region).toBeEmptyDOMElement();

    cambiar([turno("t1", 1)], true);
    cambiar([turno("t1", 1), turno("t2", 2)], false);
    expect(region).toHaveTextContent("Respuesta lista, 2 fuentes.");

    cambiar([turno("x1", 3)], false, "c2");
    expect(region).toBeEmptyDOMElement();
  });

  it("words the announcement for one source, none, and a failed answer", () => {
    expect(anuncioRespuesta(turno("a", 1))).toBe("Respuesta lista, 1 fuente.");
    expect(anuncioRespuesta(turno("a", 0))).toBe("Respuesta lista, sin fuentes citadas.");
    expect(anuncioRespuesta(turno("a", 0, { errored: true }))).toBe("No se ha podido responder.");
  });

  it("while the answer streams, scrolling up stops the view from following it and offers «Hay texto nuevo abajo»", async () => {
    const user = userEvent.setup();
    const { almacen } = montar([turno("t1", 1)], true);
    act(() => almacen.set({ text: "¿Y el IVA?", events: [], startedAt: Date.now(), draft: "" }));
    expect(scrollIntoView).toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: "Hay texto nuevo abajo" })).not.toBeInTheDocument();

    act(() => desplazarA(3000));
    scrollIntoView.mockClear();
    act(() => almacen.set((p) => (p ? { ...p, draft: "x".repeat(400) } : p)));
    expect(scrollIntoView).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Hay texto nuevo abajo" }));
    expect(scrollIntoView).toHaveBeenCalledWith({ behavior: "smooth", block: "end" });
    expect(screen.queryByRole("button", { name: "Hay texto nuevo abajo" })).not.toBeInTheDocument();
  });

  it("the finished answer does not pull the page up if the person had scrolled away", () => {
    const { almacen, lastTurnRef, cambiar } = montar([turno("t1", 1)], true);
    act(() => almacen.set({ text: "¿Y el IVA?", events: [], startedAt: Date.now(), draft: "" }));
    act(() => desplazarA(3000));
    act(() => almacen.set(null));
    cambiar([turno("t1", 1), turno("t2", 1)], false);
    // The shell scrolls to lastTurnRef when the answer lands: it is left empty.
    expect(lastTurnRef.current).toBeNull();
    expect(screen.getByRole("button", { name: "La respuesta está abajo" })).toBeInTheDocument();
  });

  it("back at the end of the page, it follows again", () => {
    const { almacen } = montar([turno("t1", 1)], true);
    act(() => almacen.set({ text: "¿Y el IVA?", events: [], startedAt: Date.now(), draft: "" }));
    act(() => desplazarA(3000));
    expect(screen.getByRole("button", { name: "Hay texto nuevo abajo" })).toBeInTheDocument();
    act(() => desplazarA(4300));
    expect(screen.queryByRole("button", { name: "Hay texto nuevo abajo" })).not.toBeInTheDocument();
  });
});

describe("Hilo, the foot of an answer", () => {
  it("opens the calculator with the answer's figures, and offers «Recalcular» after a correction", async () => {
    const user = userEvent.setup();
    const onAbrirCalculadora = vi.fn();
    const onSubmit = vi.fn();
    const t = turno("t1", 0, {
      calculos: [{ tool: "calcular_irpf", arguments: { datos: { rendimiento_trabajo_bruto: 34000 } } }],
      datosUsados: ["rendimiento_trabajo_bruto"],
      respondidaEn: "2026-11-20T10:00:00Z",
    });
    const facts = [{ fact_id: "f", name: "rendimiento_trabajo_bruto", value: 36000, value_type: "number", source: "user_edit", confidence: 1, updated_at: "2026-11-21T09:00:00Z" }] as never;
    render(
      <Hilo
        active={conversacion([t])}
        busy={false}
        turno={crearAlmacenTurno()}
        highlightedId={null}
        onSubmit={onSubmit}
        onCite={vi.fn()}
        lastTurnRef={createRef()}
        bottomRef={createRef()}
        facts={facts}
        onAbrirCalculadora={onAbrirCalculadora}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Abrir en el simulador con estas cifras" }));
    expect(onAbrirCalculadora).toHaveBeenCalledWith(expect.objectContaining({ destino: "simulador", cifras: { rendimiento_trabajo_bruto: "34000" } }));
    expect(screen.getByText("Has corregido «salario bruto anual» después de esta respuesta.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Recalcular" }));
    expect(onSubmit).toHaveBeenCalledWith("Pregunta t1");
  });
});
