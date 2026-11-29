import { describe, expect, it } from "vitest";

import { documentoDeOrigen, origenDeDato, tipoDeOrigen } from "./origen";

describe("origenDeDato", () => {
  it("says which document a figure was read from, with its date", () => {
    expect(origenDeDato({ source: "documento:Certificado de retenciones", updated_at: "2026-11-03T10:00:00Z" })).toBe(
      "certificado de retenciones, 3 nov 2026",
    );
    expect(documentoDeOrigen("documento:IRPF 2025")).toBe("IRPF 2025");
    expect(origenDeDato({ source: "documento:IRPF 2025", updated_at: "" })).toBe("IRPF 2025");
  });

  it("tells a figure typed by the person from one said in a conversation", () => {
    expect(origenDeDato({ source: "user_edit", updated_at: "2026-11-12T08:00:00Z" })).toBe("lo escribiste el 12 nov 2026");
    expect(origenDeDato({ source: "llm_extractor", updated_at: "2026-11-12T08:00:00Z" })).toBe("lo dijiste el 12 nov 2026");
    expect(tipoDeOrigen("user_input")).toBe("conversacion");
  });

  it("falls back to the account for any other source", () => {
    expect(origenDeDato({ source: "perfil", updated_at: "2026-01-02" })).toBe("de tu cuenta, 2 ene 2026");
    expect(tipoDeOrigen(undefined)).toBe("cuenta");
  });
});
