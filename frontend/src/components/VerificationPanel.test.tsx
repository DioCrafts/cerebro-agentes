import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { describe, expect, it, vi } from "vitest";

import type { ClaimCheck } from "../api";
import { verificationSummary } from "../lib/presentation";
import { VerificationPanel } from "./VerificationPanel";

const fuente = (fragment_id: string, extra: Partial<ClaimCheck["sources"][number]> = {}) => ({
  fragment_id,
  exists: true,
  in_force: true,
  rige: null,
  note: "",
  ...extra,
});

// One answer with every outcome of the check.
const claims: ClaimCheck[] = [
  {
    text: "La ganancia por vender la vivienda habitual queda exenta si se reinvierte el importe total.",
    fragment_ids: ["F1"],
    verdict: "respaldada",
    reason: "",
    sources: [fuente("F1", { rige: "2015-01-01" })],
    method: "literal",
    withdrawn: false,
  },
  {
    text: "El plazo para reinvertir es de cuatro años.",
    fragment_ids: ["F2"],
    verdict: "no_respaldada",
    reason: "El texto citado dice dos años.",
    sources: [fuente("F2", { in_force: null })],
    method: "juez",
    withdrawn: true,
  },
  {
    text: "La reinversión parcial da una exención proporcional.",
    fragment_ids: ["F9"],
    verdict: "cita_inexistente",
    reason: "Cita F9, que no corresponde a ninguna fuente consultada en esta conversación.",
    sources: [{ fragment_id: "F9", exists: false, in_force: null, rige: null, note: "No corresponde a ninguna fuente consultada." }],
    method: "reglas",
    withdrawn: true,
  },
  {
    text: "Puedes deducir el 15 % del alquiler.",
    fragment_ids: ["F3"],
    verdict: "no_vigente",
    reason: "El texto citado rigió del 01/01/2015 al 01/01/2023; en la fecha del caso (31/12/2024) ya no estaba en vigor.",
    sources: [fuente("F3", { in_force: false, rige: "2015-01-01→2023-01-01", note: "El texto citado rigió del 01/01/2015 al 01/01/2023; en la fecha del caso (31/12/2024) ya no estaba en vigor." })],
    method: "reglas",
    withdrawn: true,
  },
  {
    text: "La vivienda debe haberse ocupado tres años.",
    fragment_ids: [],
    verdict: "sin_cita",
    reason: "Da por cierta una regla sin citar ninguna fuente.",
    sources: [],
    method: "juez",
    withdrawn: true,
  },
  {
    text: "El criterio de la DGT se mantiene.",
    fragment_ids: ["F4"],
    verdict: "sin_comprobar",
    reason: "No se pudo consultar al verificador.",
    sources: [fuente("F4", { in_force: null, note: "El criterio de la resolución citada consta como matizada." })],
    method: null,
    withdrawn: false,
  },
];

describe("VerificationPanel", () => {
  it("shows the state, sources, method and reason of every claim, problems first", async () => {
    const user = userEvent.setup();
    const onCite = vi.fn();
    render(<VerificationPanel claims={claims} otherWarnings={["El verificador no respondió a tiempo."]} onCite={onCite} />);

    expect(screen.getByText("El verificador no respondió a tiempo.")).toBeInTheDocument();
    expect(screen.getByText("5 a revisar")).toBeInTheDocument();
    expect(screen.getByText("4 retiradas")).toBeInTheDocument();
    const filas = within(screen.getByRole("list", { name: "Afirmaciones comprobadas" })).getAllByRole("listitem");
    expect(filas).toHaveLength(6);
    const [cuatro, inexistente, derogada, sinCita, sinComprobar, respaldada] = filas as [HTMLElement, HTMLElement, HTMLElement, HTMLElement, HTMLElement, HTMLElement];

    expect(cuatro).toHaveTextContent("Sin respaldo en la fuente");
    expect(cuatro).toHaveTextContent("Retirada de la respuesta");
    expect(cuatro).toHaveTextContent("El texto citado dice dos años.");
    expect(cuatro).toHaveTextContent("revisada por el verificador");

    // A fabricated id is never a link to a source.
    expect(inexistente).toHaveTextContent("Cita una fuente inexistente");
    expect(within(inexistente).queryByRole("button")).toBeNull();
    expect(inexistente).toHaveTextContent("F9 (cita inexistente)");

    expect(derogada).toHaveTextContent("Norma no vigente en la fecha");
    expect(within(derogada).getByRole("button", { name: "Ver la fuente F3 (no vigente en la fecha del caso)" })).toBeInTheDocument();
    // The note is the reason: said once.
    expect(derogada.textContent?.match(/rigió del 01\/01\/2015/g)).toHaveLength(1);

    expect(sinCita).toHaveTextContent("Sin fuente citada");
    expect(sinComprobar).toHaveTextContent("Sin comprobar");
    expect(sinComprobar).toHaveTextContent("F4: El criterio de la resolución citada consta como matizada.");
    expect(sinComprobar).not.toHaveTextContent("Retirada");

    expect(respaldada).toHaveTextContent("Respaldada por la fuente");
    expect(respaldada).toHaveTextContent("el texto citado lo dice literalmente");

    await user.click(screen.getByRole("button", { name: "Ver la fuente F2" }));
    expect(onCite).toHaveBeenCalledWith("F2");
  });

  it("has no accessibility violations", async () => {
    const { container } = render(<VerificationPanel claims={claims} otherWarnings={["Aviso general."]} onCite={() => undefined} />);
    const resultado = await axe.run(container, { rules: { region: { enabled: false } } });
    expect(resultado.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
  });

  it("reads turns stored before the claim-by-claim check", () => {
    const antigua = { text: "El mínimo personal es 5.550 €.", fragment_ids: ["F1"], verdict: "respaldada" as const, reason: "" };
    render(<VerificationPanel claims={[antigua]} otherWarnings={[]} onCite={() => undefined} />);
    expect(screen.getByRole("button", { name: "Ver la fuente F1" })).toBeInTheDocument();
    expect(verificationSummary([antigua])).toBe("1 afirmación comprobada");
  });

  it("renders nothing when there is nothing to report", () => {
    const { container } = render(<VerificationPanel claims={[]} otherWarnings={[]} onCite={() => undefined} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("verificationSummary", () => {
  it("counts what passed and what was withdrawn", () => {
    expect(verificationSummary(claims)).toBe("1 de 6 afirmaciones comprobadas · 4 retiradas");
    expect(verificationSummary(claims.slice(0, 1))).toBe("1 afirmación comprobada");
    expect(verificationSummary([])).toBeNull();
  });
});
