import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "../test/primerEnJsdom";

import type { EstadoCorreo, PropuestaCorreo } from "../apiCorreo";

vi.mock("../apiCorreo", () => ({
  getEstadoCorreo: vi.fn(),
  getResumenCorreo: vi.fn(),
  getPropuestasCorreo: vi.fn(),
  iniciarConexion: vi.fn(),
  desconectarCorreo: vi.fn(),
  decidirPropuesta: vi.fn(),
  silenciar: vi.fn(),
  sincronizarCorreo: vi.fn(),
}));
vi.mock("../lib/correo", () => ({ recordarCasoConectando: vi.fn() }));

import * as api from "../apiCorreo";
import { recordarCasoConectando } from "../lib/correo";
import { RegionDeshacer, vaciarDeshacer } from "../ui";
import { CorreoSeccion } from "./CorreoSeccion";

const estado = (extra: Partial<EstadoCorreo>): EstadoCorreo => ({
  case_id: "c1",
  configurado: true,
  activo: true,
  conectado: false,
  alcance: [],
  elementos: 0,
  propuestas_pendientes: 0,
  ventana_dias: 30,
  solo_lectura: true,
  conectada_el: null,
  cuenta: null,
  estado: null,
  ultima_sincronizacion: null,
  ultimo_error: null,
  ...extra,
});

describe("CorreoSeccion", () => {
  const assign = vi.fn();

  beforeEach(() => {
    vi.mocked(api.getResumenCorreo).mockResolvedValue({ periodo: "semana", secciones: [], otros: {}, silenciados: 0 } as never);
    vi.mocked(api.getPropuestasCorreo).mockResolvedValue([]);
    vi.spyOn(window, "location", "get").mockReturnValue({ ...window.location, assign });
  });
  afterEach(() => {
    assign.mockReset();
  });

  it("goes to Google's consent screen when the server returns it", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getEstadoCorreo).mockResolvedValue(estado({}));
    vi.mocked(api.iniciarConexion).mockResolvedValue("https://accounts.google.com/o/oauth2/v2/auth?client_id=x");
    render(<CorreoSeccion caseId="c1" disabled={false} />);
    await user.click(await screen.findByRole("button", { name: "Conectar Gmail" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://accounts.google.com/o/oauth2/v2/auth?client_id=x"));
    expect(recordarCasoConectando).toHaveBeenCalledWith("c1");
  });

  it("refuses any other address the server returns", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getEstadoCorreo).mockResolvedValue(estado({}));
    vi.mocked(api.iniciarConexion).mockResolvedValue("https://accounts.google.com.evil.example/auth");
    render(<CorreoSeccion caseId="c1" disabled={false} />);
    await user.click(await screen.findByRole("button", { name: "Conectar Gmail" }));
    expect(await screen.findByText(/dirección de conexión inesperada/)).toBeInTheDocument();
    expect(assign).not.toHaveBeenCalled();
    expect(recordarCasoConectando).not.toHaveBeenCalled();
  });

  it("disconnects from the danger zone, erasing the data only when asked", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getEstadoCorreo).mockResolvedValue(estado({ conectado: true, estado: "conectada", cuenta: "ana@example.com", elementos: 3 }));
    vi.mocked(api.desconectarCorreo).mockResolvedValue(undefined as never);
    render(<CorreoSeccion caseId="c1" disabled={false} />);
    const zona = await screen.findByRole("region", { name: "Zona de peligro" });
    expect(zona).toHaveTextContent("Desconectar Gmail");
    await user.click(screen.getByRole("button", { name: "Desconectar" }));
    const dialogo = await screen.findByRole("dialog", { name: "Desconectar Gmail" });
    expect(dialogo).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Desconectar y borrar" }));
    await waitFor(() => expect(api.desconectarCorreo).toHaveBeenCalledWith("c1", true));
    expect(await screen.findByText("Gmail desconectado y datos del correo borrados.")).toBeInTheDocument();
  });

  it("cancelling the disconnection does nothing", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getEstadoCorreo).mockResolvedValue(estado({ conectado: true, estado: "conectada" }));
    render(<CorreoSeccion caseId="c1" disabled={false} />);
    await user.click(await screen.findByRole("button", { name: "Desconectar" }));
    await user.click(await screen.findByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(api.desconectarCorreo).not.toHaveBeenCalled();
  });

  describe("a proposal from the mail", () => {
    const propuesta = {
      id: "p1",
      estado: "pendiente",
      destino: "luz",
      titulo: "Factura de noviembre",
      explicacion: "Importe y periodo de la factura.",
      origen: { dominio: "iberdrola.es", fecha: "2026-11-20", asunto: "Tu factura" },
      evidencias: [{ campo: "importe", valor: "1500", fragmento: "Total: 1.500,00 €" }],
      resultado: null,
    } as unknown as PropuestaCorreo;

    beforeEach(() => {
      vi.mocked(api.getEstadoCorreo).mockResolvedValue(estado({ conectado: true, elementos: 3 }));
      vi.mocked(api.getPropuestasCorreo).mockResolvedValue([propuesta]);
      vi.mocked(api.decidirPropuesta).mockResolvedValue({ ...propuesta, estado: "rechazada" } as PropuestaCorreo);
    });

    it("shows the amount with the thousands point and the date as «20 nov 2026»", async () => {
      render(<CorreoSeccion caseId="c1" disabled={false} />);
      expect(await screen.findByText(/importe: 1\.500,00\s€/)).toBeInTheDocument();
      expect(screen.getByText(/Correo de iberdrola\.es del 20 nov 2026/)).toBeInTheDocument();
    });

    it("«Rechazar» is done at once with «Deshacer»; the server hears of it after the 10 s", async () => {
      const user = userEvent.setup();
      render(
        <>
          <CorreoSeccion caseId="c1" disabled={false} />
          <RegionDeshacer />
        </>,
      );
      await user.click(await screen.findByRole("button", { name: "Rechazar: Factura de noviembre" }));
      expect(screen.queryByRole("button", { name: "Rechazar: Factura de noviembre" })).not.toBeInTheDocument();
      expect(screen.getByRole("status")).toHaveTextContent("Descartado: Factura de noviembre");
      expect(api.decidirPropuesta).not.toHaveBeenCalled();
      act(() => vaciarDeshacer());
      await waitFor(() => expect(api.decidirPropuesta).toHaveBeenCalledWith("p1", false));
    });

    it("«Deshacer» after «Confirmar» puts the proposal back and saves nothing", async () => {
      const user = userEvent.setup();
      render(
        <>
          <CorreoSeccion caseId="c1" disabled={false} />
          <RegionDeshacer />
        </>,
      );
      await user.click(await screen.findByRole("button", { name: "Confirmar: Factura de noviembre" }));
      await user.click(screen.getByRole("button", { name: /^Deshacer: Guardado en Luz/ }));
      expect(screen.getByRole("button", { name: "Confirmar: Factura de noviembre" })).toBeInTheDocument();
      act(() => vaciarDeshacer());
      expect(api.decidirPropuesta).not.toHaveBeenCalled();
    });
  });
});
