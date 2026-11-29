import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { AdvisorNotification } from "../api";
import { NotificationsPanel } from "./NotificationsPanel";

const aviso = (extra: Partial<AdvisorNotification>): AdvisorNotification =>
  ({
    id: "n1",
    kind: "plazo",
    severity: "normal",
    title: "Presenta el modelo 130",
    body: "Vence el **20 de enero**.",
    amount: null,
    due_date: "2027-01-20",
    actions: [],
    sources: [],
    created_at: new Date().toISOString(),
    read_at: null,
    ...extra,
  }) as AdvisorNotification;

const base = {
  hasCase: true,
  loading: false,
  error: null,
  onMarkRead: () => undefined,
  onRefresh: () => undefined,
  onAsk: () => undefined,
  onOpenPreferences: () => undefined,
};

describe("NotificationsPanel", () => {
  it("explains what will appear before there is a case", () => {
    render(<NotificationsPanel {...base} hasCase={false} notifications={[]} />);
    expect(screen.getByRole("heading", { name: "Aún no hay avisos" })).toBeInTheDocument();
  });

  it("shows an error as an alert that can be retried", async () => {
    const user = userEvent.setup();
    const onRefresh = vi.fn();
    render(<NotificationsPanel {...base} error="No se pudieron cargar" notifications={[]} onRefresh={onRefresh} />);
    expect(screen.getByRole("alert")).toHaveTextContent("No se pudieron cargar");
    await user.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(onRefresh).toHaveBeenCalled();
  });

  it("keeps the focus on the notice once it is marked as read", async () => {
    const user = userEvent.setup();
    const onMarkRead = vi.fn();
    const { rerender } = render(<NotificationsPanel {...base} notifications={[aviso({})]} onMarkRead={onMarkRead} />);
    await user.click(screen.getByRole("button", { name: "Marcar como leído" }));
    expect(onMarkRead).toHaveBeenCalledWith("n1");
    // The shell marks it read at once (useAvisos): the button goes, and the focus is not lost with it.
    rerender(<NotificationsPanel {...base} notifications={[aviso({ read_at: new Date().toISOString() })]} onMarkRead={onMarkRead} />);
    const articulo = screen.getByRole("article", { name: "Presenta el modelo 130" });
    expect(screen.queryByRole("button", { name: "Marcar como leído" })).not.toBeInTheDocument();
    expect(articulo).not.toHaveTextContent("Nuevo");
    expect(articulo).toHaveFocus();
  });

  it("groups the notices, marks the unread one and lets the user act on it", async () => {
    const user = userEvent.setup();
    const onMarkRead = vi.fn();
    const onAsk = vi.fn();
    render(<NotificationsPanel {...base} notifications={[aviso({})]} onMarkRead={onMarkRead} onAsk={onAsk} />);
    expect(screen.getByRole("region", { name: "Avisos: Impuestos" })).toBeInTheDocument();
    const articulo = screen.getByRole("article", { name: "Presenta el modelo 130" });
    expect(articulo).toHaveTextContent("Nuevo");
    expect(articulo).toHaveTextContent("hasta el");
    await user.click(screen.getByRole("button", { name: "Marcar como leído" }));
    expect(onMarkRead).toHaveBeenCalledWith("n1");
    await user.click(screen.getByRole("button", { name: "Preguntar a Cerebro" }));
    expect(onAsk).toHaveBeenCalledWith(expect.stringContaining("Presenta el modelo 130"));
  });

  describe("a notice's actions are buttons", () => {
    const conAcciones = aviso({
      kind: "cambio_normativo",
      title: "Cambio normativo: Ley del IRPF",
      actions: [
        "Ábrela en «Tareas».",
        "Pregunta al asesor cómo cambia tu situación con esta modificación.",
        "Consulta el texto consolidado en el BOE: https://www.boe.es/buscar/act.php?id=BOE-A-2006-20764",
        "Indica al asesor tu comunidad autónoma.",
      ],
    });

    it("an action a panel does opens that panel", async () => {
      const user = userEvent.setup();
      const onOpenPanel = vi.fn();
      render(<NotificationsPanel {...base} notifications={[conAcciones]} onOpenPanel={onOpenPanel} />);
      const lista = screen.getByRole("list", { name: "Qué puedes hacer" });
      await user.click(within(lista).getByRole("button", { name: /Ábrela en «Tareas»\. · Abre Tareas/ }));
      expect(onOpenPanel).toHaveBeenCalledWith("tareas");
      await user.click(within(lista).getByRole("button", { name: /Indica al asesor tu comunidad autónoma\. · Abre Tus datos/ }));
      expect(onOpenPanel).toHaveBeenLastCalledWith("expediente");
    });

    it("any other action asks Cerebro about it", async () => {
      const user = userEvent.setup();
      const onAsk = vi.fn();
      render(<NotificationsPanel {...base} notifications={[conAcciones]} onAsk={onAsk} onOpenPanel={vi.fn()} />);
      await user.click(screen.getByRole("button", { name: /Pregunta al asesor cómo cambia tu situación.* · Pregúntalo a Cerebro/ }));
      expect(onAsk).toHaveBeenCalledWith(
        "Sobre el aviso «Cambio normativo: Ley del IRPF»: Pregunta al asesor cómo cambia tu situación con esta modificación. ¿Cómo lo hago?",
      );
    });

    it("an action that names a page is a link to it, without the address in the text", () => {
      render(<NotificationsPanel {...base} notifications={[conAcciones]} onOpenPanel={vi.fn()} />);
      const enlace = screen.getByRole("link", { name: "Consulta el texto consolidado en el BOE" });
      expect(enlace).toHaveAttribute("href", "https://www.boe.es/buscar/act.php?id=BOE-A-2006-20764");
      expect(enlace).toHaveAttribute("target", "_blank");
    });
  });
});
