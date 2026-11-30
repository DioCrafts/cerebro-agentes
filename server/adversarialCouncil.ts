// Pillar 5: Proof-Carrying Adversarial Deliberation (Consejo Deliberativo Verificado)
// Replaces free-form LLM opinion voting with a formal 3-role adversarial protocol:
//   1. Vocal Proponente (Estratega Patrimonial): proposes optimal strategy anchored in {{cifra:...}} & [F#]
//   2. Vocal Inspector de Hacienda (Red-Team Fiscal): hunts sanction risks (art. 191 LGT), exclusive affectation (art. 29 LIRPF),
//      2-year reinvestment traps (art. 38 LIRPF), 2-month wash sales (art. 33.5.f LIRPF), and liquidity stress
//   3. Juez Simbólico Determinista: mechanically verifies every {{cifra:...}} token against ProvenanceGraph and every [F#]
//      against the Bitemporal Legal Graph, PRUNING any ungrounded claim before signing a Proof-Carrying Ruling.

import { signSovereignPayload } from "./cryptoSeal.ts";
import type { CryptographicSeal } from "./cryptoSeal.ts";
import type { BitemporalLegalNode } from "./bitemporalGraph.ts";
import { ProvenanceGraph, TOKEN_CIFRA_REGEX, verifyNeuroSymbolicAnswer } from "./provenance.ts";
import type { ProvenanceNode } from "./provenance.ts";

export type RolAdversarial = "proponente" | "inspector_hacienda" | "liquidez_prudencia";

export interface AlegacionAdversarialInput {
  id: string;
  rol: RolAdversarial;
  titulo_postura: string;
  argumento: string; // Should carry {{cifra:...}} and [F#]
  riesgo_fiscal_o_sancion: string;
}

export interface AlegacionAuditadaJuez {
  id: string;
  rol: RolAdversarial;
  titulo_postura: string;
  argumento_original: string;
  argumento_resuelto: string;
  riesgo_fiscal_o_sancion: string;
  estado_juez: "aceptada_con_prueba" | "podada_sin_soporte";
  motivo_juez: string;
  tokens_cifra_verificados: string[];
  citas_bitemporales_verificadas: string[];
}

export interface DictamenAdversarialPortadorDePrueba {
  dilema: string;
  consenso_verificado: "unanime_verificado" | "mayoria_con_salvedad_inspector" | "rechazado_por_juez";
  recomendacion_ejecutiva: string;
  condicion_invalidez: string;
  alegaciones_auditadas: AlegacionAuditadaJuez[];
  total_aceptadas: number;
  total_podadas: number;
  nodos_normativos: BitemporalLegalNode[];
  provenance: Record<string, ProvenanceNode>;
  sello_juez_simbolico: CryptographicSeal;
}

export function ejecutarJuezSimbolicoAdversarial(params: {
  dilema: string;
  alegaciones: AlegacionAdversarialInput[];
  recomendacionCandidata: string;
  condicionInvalidez: string;
  provenanceGraph: ProvenanceGraph;
  nodosBitemporales: BitemporalLegalNode[];
  allowedStatutoryLiterals?: number[];
}): DictamenAdversarialPortadorDePrueba {
  const validFragmentIds = new Set(params.nodosBitemporales.map((n) => n.fragment_id));
  const allowedLiterals = params.allowedStatutoryLiterals || [
    1500, 8500, 9040, 15, 25, 30, 50, 150, 250, 80, 40, 2, 4, 22000, 15876, 6500, 3400, 2000, 5550, 191, 29, 38, 33, 49,
  ];

  const auditadas: AlegacionAuditadaJuez[] = [];

  for (const aleg of params.alegaciones) {
    const citedIds = Array.from(new Set((aleg.argumento.match(/\[(F\d+[A-Z]?)\]/g) || []).map((m) => m.slice(1, -1))));
    const validCited = citedIds.filter((fid) => validFragmentIds.has(fid));
    const invalidCited = citedIds.filter((fid) => !validFragmentIds.has(fid));

    const check = verifyNeuroSymbolicAnswer(aleg.argumento, params.provenanceGraph, allowedLiterals);
    const hasTokens = Array.from(aleg.argumento.matchAll(TOKEN_CIFRA_REGEX)).map((m) => m[1]);

    if (invalidCited.length > 0) {
      auditadas.push({
        id: aleg.id,
        rol: aleg.rol,
        titulo_postura: aleg.titulo_postura,
        argumento_original: aleg.argumento,
        argumento_resuelto: aleg.argumento,
        riesgo_fiscal_o_sancion: aleg.riesgo_fiscal_o_sancion,
        estado_juez: "podada_sin_soporte",
        motivo_juez: `Podada por el Juez Simbólico: cita inexistente o fuera de vigencia bitemporal (${invalidCited.join(", ")}).`,
        tokens_cifra_verificados: [],
        citas_bitemporales_verificadas: validCited,
      });
      continue;
    }

    if (validCited.length === 0) {
      auditadas.push({
        id: aleg.id,
        rol: aleg.rol,
        titulo_postura: aleg.titulo_postura,
        argumento_original: aleg.argumento,
        argumento_resuelto: check.resolvedText,
        riesgo_fiscal_o_sancion: aleg.riesgo_fiscal_o_sancion,
        estado_juez: "podada_sin_soporte",
        motivo_juez: "Podada por el Juez Simbólico: carece de cita normativa bitemporal verificada [F#].",
        tokens_cifra_verificados: check.resolvedTokens,
        citas_bitemporales_verificadas: [],
      });
      continue;
    }

    if (!check.ok) {
      const detalleError =
        check.unknownTokens.length > 0
          ? `tokens de cifra inexistentes (${check.unknownTokens.join(", ")})`
          : `cifras en texto libre no respaldadas por calculadora (${check.untokenizedFigures.join(", ")})`;
      auditadas.push({
        id: aleg.id,
        rol: aleg.rol,
        titulo_postura: aleg.titulo_postura,
        argumento_original: aleg.argumento,
        argumento_resuelto: check.resolvedText,
        riesgo_fiscal_o_sancion: aleg.riesgo_fiscal_o_sancion,
        estado_juez: "podada_sin_soporte",
        motivo_juez: `Podada por el Juez Simbólico: ${detalleError}.`,
        tokens_cifra_verificados: [],
        citas_bitemporales_verificadas: validCited,
      });
      continue;
    }

    auditadas.push({
      id: aleg.id,
      rol: aleg.rol,
      titulo_postura: aleg.titulo_postura,
      argumento_original: aleg.argumento,
      argumento_resuelto: check.resolvedText,
      riesgo_fiscal_o_sancion: aleg.riesgo_fiscal_o_sancion,
      estado_juez: "aceptada_con_prueba",
      motivo_juez:
        hasTokens.length > 0
          ? `Verificada algebraica y normativamente (${hasTokens.length} nodos DAG + ${validCited.join(", ")}).`
          : `Verificada normativamente contra el grafo bitemporal (${validCited.join(", ")}).`,
      tokens_cifra_verificados: check.resolvedTokens,
      citas_bitemporales_verificadas: validCited,
    });
  }

  const aceptadas = auditadas.filter((a) => a.estado_juez === "aceptada_con_prueba");
  const podadas = auditadas.filter((a) => a.estado_juez === "podada_sin_soporte");
  const tieneObjecionInspector = aceptadas.some((a) => a.rol === "inspector_hacienda");

  const consenso: DictamenAdversarialPortadorDePrueba["consenso_verificado"] =
    aceptadas.length === 0
      ? "rechazado_por_juez"
      : tieneObjecionInspector
        ? "mayoria_con_salvedad_inspector"
        : "unanime_verificado";

  const recCheck = verifyNeuroSymbolicAnswer(params.recomendacionCandidata, params.provenanceGraph, allowedLiterals);
  const recomendacionFinal =
    aceptadas.length === 0
      ? "Dictamen bloqueado por el Juez Simbólico: ninguna alegación superó simultáneamente la verificación aritmética DAG y la vigencia bitemporal."
      : recCheck.resolvedText;

  const sello = signSovereignPayload({
    dilema: params.dilema,
    consenso,
    aceptadas: aceptadas.map((a) => ({
      id: a.id,
      rol: a.rol,
      tokens: a.tokens_cifra_verificados,
      citas: a.citas_bitemporales_verificadas,
    })),
    podadas: podadas.map((p) => p.id),
  });

  return {
    dilema: params.dilema,
    consenso_verificado: consenso,
    recomendacion_ejecutiva: recomendacionFinal,
    condicion_invalidez: params.condicionInvalidez,
    alegaciones_auditadas: auditadas,
    total_aceptadas: aceptadas.length,
    total_podadas: podadas.length,
    nodos_normativos: params.nodosBitemporales,
    provenance: params.provenanceGraph.toRecord(),
    sello_juez_simbolico: sello,
  };
}
