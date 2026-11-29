// Renders an answer: a small, dependency-free Markdown subset (headings, lists, quotes, tables, fenced code
// blocks, bold, italic, inline code and links) plus the part that matters here — every `[F2]` the advisor
// cites becomes a chip that jumps to that source card. Styled as a GitHub comment body: `.markdown-body`
// (src/ui/markdown.css).
//
// Links: only http(s) addresses (lib/urls.ts), opened in a new tab; anything else stays as text. In a draft
// (aria-hidden while it streams) links are plain text, so nothing focusable hides from a screen reader.

import type { ReactNode } from "react";

import type { Citation } from "../api";
import { enlaceWeb } from "../lib/urls";

interface RichTextProps {
  text: string;
  citations?: Citation[];
  onCite?: (fragmentId: string) => void;
  // A draft still being written/verified: its sources are not known yet, so
  // citations render as neutral, non-interactive markers.
  draft?: boolean;
}

type Alineacion = "left" | "center" | "right" | undefined;

type Block =
  | { kind: "heading"; level: number; text: string }
  | { kind: "paragraph"; text: string }
  | { kind: "list"; ordered: boolean; items: string[] }
  | { kind: "quote"; text: string }
  | { kind: "code"; lang: string; text: string }
  | { kind: "table"; head: string[]; align: Alineacion[]; rows: string[][] };

const HEADING_RE = /^(#{1,4})\s+(.*)$/;
const BULLET_RE = /^\s*[-*•]\s+(.*)$/;
const ORDERED_RE = /^\s*\d+[.)]\s+(.*)$/;
const QUOTE_RE = /^\s*>\s?(.*)$/;
const FENCE_RE = /^\s*(```|~~~)\s*([\w+-]*)\s*$/;
// | :--- | ---: | :---: |
const TABLE_SEPARATOR_RE = /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$/;

/** "| a | b |" → ["a", "b"] (a `\|` inside a cell is a literal bar). */
function celdas(line: string): string[] {
  const sinBordes = line
    .trim()
    .replace(/^\|/, "")
    .replace(/(?<!\\)\|$/, "");
  return sinBordes.split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
}

function alineacion(separador: string): Alineacion {
  const s = separador.trim();
  if (s.startsWith(":") && s.endsWith(":")) return "center";
  if (s.endsWith(":")) return "right";
  if (s.startsWith(":")) return "left";
  return undefined;
}

function parseBlocks(text: string): Block[] {
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  const flush = () => {
    if (paragraph.length) blocks.push({ kind: "paragraph", text: paragraph.join(" ") });
    paragraph = [];
  };

  const lines = text.split("\n");
  for (let i = 0; i < lines.length; i++) {
    const rawLine = lines[i] ?? "";
    const line = rawLine.trimEnd();
    if (!line.trim()) {
      flush();
      continue;
    }
    // A fenced code block runs to its closing fence (or to the end of a draft still being written).
    const fence = FENCE_RE.exec(line);
    if (fence) {
      flush();
      const codigo: string[] = [];
      let j = i + 1;
      while (j < lines.length && !(lines[j] ?? "").trim().startsWith(fence[1] ?? "```")) codigo.push(lines[j++] ?? "");
      blocks.push({
        kind: "code",
        lang: fence[2] ?? "",
        text: codigo.join("\n"),
      });
      i = j;
      continue;
    }
    // A table: a row of cells followed by the separator row.
    const siguiente = lines[i + 1] ?? "";
    if (line.includes("|") && TABLE_SEPARATOR_RE.test(siguiente)) {
      flush();
      const head = celdas(line);
      const align = celdas(siguiente).map(alineacion);
      const rows: string[][] = [];
      let j = i + 2;
      while (j < lines.length && (lines[j] ?? "").includes("|") && (lines[j] ?? "").trim()) rows.push(celdas(lines[j++] ?? ""));
      blocks.push({ kind: "table", head, align, rows });
      i = j - 1;
      continue;
    }
    const quote = QUOTE_RE.exec(line);
    if (quote) {
      flush();
      const last = blocks[blocks.length - 1];
      if (last?.kind === "quote") last.text += ` ${quote[1] ?? ""}`;
      else blocks.push({ kind: "quote", text: quote[1] ?? "" });
      continue;
    }
    const heading = HEADING_RE.exec(line);
    if (heading) {
      flush();
      blocks.push({
        kind: "heading",
        level: heading[1]?.length ?? 1,
        text: heading[2] ?? "",
      });
      continue;
    }
    const bullet = BULLET_RE.exec(line);
    const ordered = bullet ? null : ORDERED_RE.exec(line);
    if (bullet || ordered) {
      flush();
      const isOrdered = !bullet;
      const item = (bullet ?? ordered)?.[1] ?? "";
      const last = blocks[blocks.length - 1];
      if (last?.kind === "list" && last.ordered === isOrdered) last.items.push(item);
      else blocks.push({ kind: "list", ordered: isOrdered, items: [item] });
      continue;
    }
    // An indented continuation line belongs to the previous list item.
    const last = blocks[blocks.length - 1];
    if (/^\s{2,}/.test(rawLine) && last?.kind === "list" && paragraph.length === 0) {
      last.items[last.items.length - 1] += ` ${line.trim()}`;
      continue;
    }
    paragraph.push(line.trim());
  }
  flush();
  return blocks;
}

// One pass over the inline syntax we support. Citations first so `[F1]` inside bold text still becomes a
// chip; then [text](url), bold, italic, inline code and a bare address.
const INLINE_RE =
  /\[\s*(F\d+(?:\s*[,;y]\s*F\d+)*)\s*\]|\[([^\]]+)\]\((\S+?)\)|\*\*([^*]+)\*\*|\*([^*\s][^*]*)\*|`([^`]+)`|(https?:\/\/[^\s<>()]*[^\s<>().,;:!?»"')])/gi;

export function RichText({ text, citations = [], onCite, draft = false }: RichTextProps) {
  const byId = new Map(citations.filter((c) => c.fragment_id).map((c) => [c.fragment_id, c]));

  function citeChip(rawId: string, key: string): ReactNode {
    const id = rawId.toUpperCase();
    const citation = byId.get(id);
    if (draft) {
      return (
        <span key={key} className="cita cita-borrador">
          {id}
        </span>
      );
    }
    if (!citation) {
      // Cited but never retrieved: never render it as if it were a source.
      return (
        <span key={key} title="Esta referencia no corresponde a ninguna fuente recuperada" className="cita cita-rota">
          {id}
        </span>
      );
    }
    return (
      <button
        key={key}
        type="button"
        onClick={() => onCite?.(id)}
        title={`${citation.title}${citation.section && citation.section !== "general" ? ` · ${citation.section}` : ""}`}
        aria-label={`Ver la fuente ${id}: ${citation.title}`}
        className="cita"
      >
        {id}
      </button>
    );
  }

  /** A link to an http(s) address; anything else (or a draft) keeps only its text. */
  function enlace(url: string, contenido: ReactNode, key: string): ReactNode {
    const href = enlaceWeb(url);
    if (!href || draft) return <span key={key}>{contenido}</span>;
    return (
      <a key={key} href={href} target="_blank" rel="noopener noreferrer">
        {contenido}
      </a>
    );
  }

  function inline(source: string, keyPrefix: string): ReactNode[] {
    const nodes: ReactNode[] = [];
    let cursor = 0;
    let n = 0;
    for (const match of source.matchAll(INLINE_RE)) {
      const index = match.index ?? 0;
      if (index > cursor) nodes.push(source.slice(cursor, index));
      const key = `${keyPrefix}-${n++}`;
      if (match[1]) {
        for (const id of match[1].match(/F\d+/gi) ?? []) nodes.push(citeChip(id, `${key}-${id}`));
      } else if (match[2] !== undefined && match[3] !== undefined) {
        nodes.push(enlace(match[3], inline(match[2], key), key));
      } else if (match[4]) {
        nodes.push(<strong key={key}>{inline(match[4], key)}</strong>);
      } else if (match[5]) {
        nodes.push(<em key={key}>{match[5]}</em>);
      } else if (match[6]) {
        nodes.push(<code key={key}>{match[6]}</code>);
      } else if (match[7]) {
        nodes.push(enlace(match[7], match[7], key));
      }
      cursor = index + match[0].length;
    }
    if (cursor < source.length) nodes.push(source.slice(cursor));
    return nodes;
  }

  return (
    <div className="markdown-body">
      {parseBlocks(text).map((block, i) => {
        const key = `b${i}`;
        if (block.kind === "heading") {
          return <h3 key={key}>{inline(block.text, key)}</h3>;
        }
        if (block.kind === "code") {
          return (
            <pre key={key} data-lenguaje={block.lang || undefined}>
              <code>{block.text}</code>
            </pre>
          );
        }
        if (block.kind === "quote") {
          return (
            <blockquote key={key}>
              <p>{inline(block.text, key)}</p>
            </blockquote>
          );
        }
        if (block.kind === "table") {
          return (
            <div key={key} className="markdown-tabla">
              <table>
                <thead>
                  <tr>
                    {block.head.map((celda, j) => (
                      <th key={j} scope="col" style={{ textAlign: block.align[j] }}>
                        {inline(celda, `${key}-h${j}`)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {block.rows.map((fila, f) => (
                    <tr key={f}>
                      {block.head.map((_, j) => (
                        <td key={j} style={{ textAlign: block.align[j] }}>
                          {inline(fila[j] ?? "", `${key}-${f}-${j}`)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }
        if (block.kind === "list") {
          const List = block.ordered ? "ol" : "ul";
          return (
            <List key={key}>
              {block.items.map((item, j) => (
                <li key={`${key}-${j}`}>{inline(item, `${key}-${j}`)}</li>
              ))}
            </List>
          );
        }
        return <p key={key}>{inline(block.text, key)}</p>;
      })}
    </div>
  );
}
