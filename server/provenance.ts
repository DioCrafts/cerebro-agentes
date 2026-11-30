// Neuro-Symbolic Provenance Graph ({{cifra:<id_cifra>}}) & Structural BOE Contextual Retrieval

export interface ProvenanceNode {
  id_cifra: string;
  token: string;
  concepto: string;
  valor: string;
  literal: string;
  unidad: "EUR" | "%" | "EUR/mes" | "meses";
  formula: string;
  casilla_aeat: string | null;
  articulo_boe: string;
  boe_id: string;
  herramienta: string;
  entradas: Record<string, string>;
  depende_de: string[];
}

export const TOKEN_CIFRA_REGEX = /\{\{\s*cifra\s*:\s*([a-zA-Z0-9_.-]+)\s*\}\}/g;

export function formatSpanishAmount(value: number, unidad: ProvenanceNode["unidad"] = "EUR"): string {
  const formatted = value.toLocaleString("es-ES", {
    minimumFractionDigits: unidad === "meses" ? 0 : 2,
    maximumFractionDigits: unidad === "meses" ? 0 : 2,
  });
  if (unidad === "EUR") return `${formatted} €`;
  if (unidad === "EUR/mes") return `${formatted} €/mes`;
  if (unidad === "%") return `${formatted} %`;
  return `${formatted} meses`;
}

export class ProvenanceGraph {
  private readonly nodes = new Map<string, ProvenanceNode>();

  register(input: Omit<ProvenanceNode, "token">): ProvenanceNode {
    for (const parentId of input.depende_de) {
      if (parentId === input.id_cifra) {
        throw new Error(`El nodo ${input.id_cifra} no puede depender de sí mismo.`);
      }
      if (this.nodes.has(parentId) && this.reaches(parentId, input.id_cifra)) {
        throw new Error(`Ciclo detectado en grafo de procedencia: ${input.id_cifra} <-> ${parentId}`);
      }
    }
    const node: ProvenanceNode = {
      ...input,
      token: `{{cifra:${input.id_cifra}}}`,
    };
    this.nodes.set(node.id_cifra, node);
    return node;
  }

  private reaches(from: string, target: string): boolean {
    const visited = new Set<string>();
    const stack = [from];
    while (stack.length > 0) {
      const curr = stack.pop()!;
      if (curr === target) return true;
      if (visited.has(curr)) continue;
      visited.add(curr);
      const n = this.nodes.get(curr);
      if (n) stack.push(...n.depende_de);
    }
    return false;
  }

  get(id: string): ProvenanceNode | undefined {
    return this.nodes.get(id);
  }

  all(): ProvenanceNode[] {
    return Array.from(this.nodes.values());
  }

  toRecord(): Record<string, ProvenanceNode> {
    return Object.fromEntries(this.nodes.entries());
  }

  getLineage(id: string): ProvenanceNode[] {
    const order: ProvenanceNode[] = [];
    const visited = new Set<string>();
    const visit = (cid: string) => {
      if (visited.has(cid)) return;
      visited.add(cid);
      const node = this.nodes.get(cid);
      if (!node) return;
      for (const p of node.depende_de) visit(p);
      order.push(node);
    };
    visit(id);
    return order;
  }

  toPromptBlock(): string {
    if (this.nodes.size === 0) return "";
    const lines = [
      "<grafo_procedencia_cifras>",
      "REGLA NEURO-SIMBÓLICA ESTRICTA (0 % alucinación aritmética):",
      "Prohibido escribir importes calculados en texto libre o hacer sumas/restas mentales.",
      "Cuando menciones una cifra calculada del expediente, inserta SIEMPRE su token exacto {{cifra:<id_cifra>}}:",
    ];
    for (const n of this.nodes.values()) {
      const casilla = n.casilla_aeat ? ` | ${n.casilla_aeat}` : "";
      lines.push(`- ${n.token} → ${n.concepto}: ${n.literal}${casilla} (${n.articulo_boe})`);
    }
    lines.push("</grafo_procedencia_cifras>");
    return lines.join("\n");
  }
}

function parseSpanishOrIsoNumber(raw: string): number | null {
  const cleaned = raw.trim();
  if (/^\d{1,3}(?:\.\d{3})+(?:,\d+)?$/.test(cleaned)) {
    return Number(cleaned.replace(/\./g, "").replace(",", "."));
  }
  if (/^\d+(?:,\d+)$/.test(cleaned)) {
    return Number(cleaned.replace(",", "."));
  }
  if (/^\d+(?:\.\d+)?$/.test(cleaned)) {
    return Number(cleaned);
  }
  return null;
}

export function upgradeFiguresToTokens(text: string, graph: ProvenanceGraph): string {
  const nodes = graph.all();
  if (nodes.length === 0) return text;

  // Replace plain written figures (e.g. "5.654,18 €") with their deterministic {{cifra:...}} token
  const parts = text.split(/(\{\{\s*cifra\s*:\s*[a-zA-Z0-9_.-]+\s*\}\})/g);
  return parts
    .map((segment) => {
      if (/^\{\{\s*cifra\s*:/.test(segment)) return segment;
      return segment.replace(
        /([+-]?(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)))\s*(€\/mes|€|%|meses\b)/g,
        (fullMatch, numStr: string, unitStr: string) => {
          const parsed = parseSpanishOrIsoNumber(numStr);
          if (parsed === null) return fullMatch;
          const normUnit: ProvenanceNode["unidad"] =
            unitStr === "€/mes" ? "EUR/mes" : unitStr === "%" ? "%" : unitStr === "meses" ? "meses" : "EUR";
          const matches = nodes.filter(
            (n) => n.unidad === normUnit && Math.abs(Math.abs(Number(n.valor)) - Math.abs(parsed)) < 0.005
          );
          if (matches.length === 1) {
            return matches[0].token;
          }
          if (matches.length > 1) {
            // Prefer the most downstream derived node in the DAG (e.g. cuota_liquida over cuota_integra when deductions=0)
            const leaves = matches.filter(
              (cand) => !matches.some((other) => other.id_cifra !== cand.id_cifra && other.depende_de.includes(cand.id_cifra))
            );
            if (leaves.length === 1) {
              return leaves[0].token;
            }
          }
          return fullMatch;
        }
      );
    })
    .join("");
}

export interface VerificationReport {
  ok: boolean;
  resolvedText: string;
  resolvedTokens: string[];
  unknownTokens: string[];
  untokenizedFigures: string[];
}

export function verifyNeuroSymbolicAnswer(
  answer: string,
  graph: ProvenanceGraph,
  allowedLiterals: number[] = []
): VerificationReport {
  const resolvedTokens: string[] = [];
  const unknownTokens: string[] = [];

  const resolvedText = answer.replace(TOKEN_CIFRA_REGEX, (full, id: string) => {
    const node = graph.get(id);
    if (!node) {
      if (!unknownTokens.includes(id)) unknownTokens.push(id);
      return full;
    }
    if (!resolvedTokens.includes(id)) resolvedTokens.push(id);
    return node.literal;
  });

  const masked = answer.replace(TOKEN_CIFRA_REGEX, " [TOKEN_CIFRA] ");
  const untokenizedFigures: string[] = [];
  const figRegex = /([+-]?(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)))\s*(?:€\/mes|€|%|euros?\b)/gi;
  let m: RegExpExecArray | null;
  while ((m = figRegex.exec(masked)) !== null) {
    const val = parseSpanishOrIsoNumber(m[1]);
    if (val === null) continue;
    const isAllowed = allowedLiterals.some((allowed) => Math.abs(Math.abs(allowed) - Math.abs(val)) < 0.01);
    const isKnownNode = graph.all().some((n) => Math.abs(Math.abs(Number(n.valor)) - Math.abs(val)) < 0.01);
    if (!isAllowed && !isKnownNode && !untokenizedFigures.includes(m[0].trim())) {
      untokenizedFigures.push(m[0].trim());
    }
  }

  return {
    ok: unknownTokens.length === 0 && untokenizedFigures.length === 0,
    resolvedText,
    resolvedTokens,
    unknownTokens,
    untokenizedFigures,
  };
}

// --- Structural BOE HTML Parser + Deterministic Legal Contextual Retrieval Header ---

export interface ContextualHeaderInput {
  norma: string;
  jerarquia?: string[];
  articulo: string;
  vigenteDesde: string;
  vigenteHasta?: string | null;
  ambito?: "Estatal" | "Autonómico";
}

export function buildContextualHeader(inp: ContextualHeaderInput): string {
  const parts: string[] = [`Norma: ${inp.norma.trim()}`];
  if (inp.jerarquia && inp.jerarquia.length > 0) {
    for (const h of inp.jerarquia.slice(0, 2)) {
      const clean = h.split(".")[0].trim();
      if (clean) parts.push(clean);
    }
  }
  parts.push(inp.articulo.trim());
  parts.push(`Vigencia: ${inp.vigenteDesde}..${inp.vigenteHasta || "vigente"}`);
  parts.push(`Ámbito: ${inp.ambito || "Estatal"}`);
  return `[${parts.join(" | ")}]`;
}

export interface ParsedBoeBlock {
  bloque_id: string;
  articulo: string;
  jerarquia: string[];
  vigente_desde: string;
  notas_vigencia: string[];
  contextual_header: string;
  cuerpo: string;
  texto_indexable: string;
}

export function parseBoeHtmlStructural(
  html: string,
  meta: { boeId: string; norma: string; vigenteDesdeDefault?: string; ambito?: "Estatal" | "Autonómico" }
): ParsedBoeBlock[] {
  const blocks: ParsedBoeBlock[] = [];
  let currentTitulo = "";
  let currentCapitulo = "";
  const defaultVigor = meta.vigenteDesdeDefault || "origen";

  // Match semantic consolidated BOE blocks (<div class="bloque" id="..."> or <div id="art...">)
  const blockRegex = /<div\b[^>]*\bid=["']([^"']+)["'][^>]*>([\s\S]*?)<\/div>/gi;
  const stripTags = (s: string) =>
    s
      .replace(/<[^>]+>/g, " ")
      .replace(/\s+/g, " ")
      .trim();

  let match: RegExpExecArray | null;
  while ((match = blockRegex.exec(html)) !== null) {
    const bid = match[1];
    const inner = match[2];

    const h4Titulo = inner.match(/<h4\b[^>]*class=["'][^"']*titulo[^"']*["'][^>]*>([\s\S]*?)<\/h4>/i);
    if (h4Titulo) {
      currentTitulo = stripTags(h4Titulo[1]);
      currentCapitulo = "";
      continue;
    }
    const h4Cap = inner.match(/<h4\b[^>]*class=["'][^"']*capitulo[^"']*["'][^>]*>([\s\S]*?)<\/h4>/i);
    if (h4Cap) {
      currentCapitulo = stripTags(h4Cap[1]);
      continue;
    }

    const h5Art = inner.match(/<h5\b[^>]*class=["'][^"']*articulo[^"']*["'][^>]*>([\s\S]*?)<\/h5>/i);
    if (!h5Art && !bid.startsWith("a") && !bid.startsWith("art")) continue;

    const rotulo = h5Art ? stripTags(h5Art[1]) : bid;
    const artNumMatch = rotulo.match(/Art[íi]culo\s+(\d+(?:\s*(?:bis|ter|quater))?)/i);
    const artShort = artNumMatch ? `Art. ${artNumMatch[1]}` : rotulo.split(".")[0].trim();

    const vigorMatch = inner.match(/en\s+vigor\s+a\s+partir\s+del?\s+(\d{2})\/(\d{2})\/(\d{4})/i);
    const vigenteDesde = vigorMatch ? `${vigorMatch[3]}-${vigorMatch[2]}-${vigorMatch[1]}` : defaultVigor;

    const notas: string[] = [];
    const bqRegex = /<p\b[^>]*class=["'][^"']*nota_pie[^"']*["'][^>]*>([\s\S]*?)<\/p>/gi;
    let nm: RegExpExecArray | null;
    while ((nm = bqRegex.exec(inner)) !== null) {
      const cleanNota = stripTags(nm[1]);
      if (cleanNota) notas.push(cleanNota);
    }

    const bodyWithoutNotes = inner
      .replace(/<blockquote[\s\S]*?<\/blockquote>/gi, "")
      .replace(/<form[\s\S]*?<\/form>/gi, "")
      .replace(/<h5[\s\S]*?<\/h5>/gi, "");

    const paragraphs: string[] = [];
    const pRegex = /<p\b[^>]*>([\s\S]*?)<\/p>/gi;
    let pm: RegExpExecArray | null;
    while ((pm = pRegex.exec(bodyWithoutNotes)) !== null) {
      const txt = stripTags(pm[1]);
      if (txt) paragraphs.push(txt);
    }
    const cuerpo = paragraphs.join("\n");
    if (!cuerpo) continue;

    const jerarquia = [currentTitulo, currentCapitulo].filter(Boolean);
    const header = buildContextualHeader({
      norma: meta.norma,
      jerarquia,
      articulo: artShort,
      vigenteDesde,
      ambito: meta.ambito || "Estatal",
    });

    blocks.push({
      bloque_id: bid,
      articulo: artShort,
      jerarquia,
      vigente_desde: vigenteDesde,
      notas_vigencia: notas,
      contextual_header: header,
      cuerpo,
      texto_indexable: `${header}\n${rotulo}\n${cuerpo}`,
    });
  }

  return blocks;
}
