import { ExternalLink, GitBranch, Landmark, ShieldCheck, X } from "lucide-react";
import type { ProvenanceNode } from "../types.ts";

interface Props {
  selectedId: string | null;
  graph: Record<string, ProvenanceNode> | null;
  onSelectId: (id: string) => void;
  onClose: () => void;
}

function collectLineage(targetId: string, graph: Record<string, ProvenanceNode>): ProvenanceNode[] {
  const result: ProvenanceNode[] = [];
  const visited = new Set<string>();
  const visit = (id: string) => {
    if (visited.has(id)) return;
    visited.add(id);
    const node = graph[id];
    if (!node) return;
    for (const parent of node.depende_de) {
      visit(parent);
    }
    result.push(node);
  };
  visit(targetId);
  return result;
}

export function ProvenanceModal({ selectedId, graph, onSelectId, onClose }: Props) {
  if (!selectedId || !graph || !graph[selectedId]) return null;
  const node = graph[selectedId];
  const lineage = collectLineage(selectedId, graph);
  const boeUrl = node.boe_id ? `https://www.boe.es/buscar/act.php?id=${encodeURIComponent(node.boe_id)}` : null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-[1px]"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`Traza neuro-simbólica de ${node.concepto}`}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-xl overflow-hidden rounded-2xl border border-[#D8D4C7] bg-[#F7F5EF] text-[#1A2024] shadow-2xl dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100"
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-[#E5E1D6] bg-[#EFECE4] px-5 py-4 dark:border-zinc-800 dark:bg-zinc-950/70">
          <div className="space-y-1">
            <div className="inline-flex items-center gap-1.5 rounded-full bg-[#DCECE4] px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-[#134E48] dark:bg-emerald-950 dark:text-emerald-300">
              <ShieldCheck className="h-3.5 w-3.5" />
              Traza Neuro-Simbólica · 0 % Alucinación Aritmética
            </div>
            <h3 className="font-serif text-lg font-bold leading-snug">{node.concepto}</h3>
            <p className="font-mono text-[11px] text-[#526066] dark:text-zinc-400">{node.token}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Cerrar traza de procedencia"
            className="rounded-lg p-1.5 text-[#646E73] hover:bg-black/5 dark:text-zinc-400 dark:hover:bg-white/10"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Body */}
        <div className="max-h-[75vh] space-y-4 overflow-y-auto px-5 py-4">
          {/* Primary Value + Casilla AEAT */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#B8D9C8] bg-[#E6F2EC] px-4 py-3 dark:border-emerald-900 dark:bg-emerald-950/40">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[#135D3A] dark:text-emerald-300">
                Importe determinista verificado
              </div>
              <div className="font-mono text-2xl font-bold text-[#134E48] dark:text-emerald-200">{node.literal}</div>
            </div>
            {node.casilla_aeat && (
              <div className="rounded-xl border border-[#134E48]/20 bg-white px-3 py-1.5 text-right dark:border-emerald-700/40 dark:bg-zinc-900">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-[#646E73] dark:text-zinc-400">
                  Casilla AEAT
                </div>
                <div className="font-mono text-xs font-bold text-[#134E48] dark:text-emerald-300">
                  {node.casilla_aeat}
                </div>
              </div>
            )}
          </div>

          {/* Algebraic Formula */}
          <div className="space-y-1.5">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[#646E73] dark:text-zinc-400">
              Fórmula exacta ejecutada ({node.herramienta})
            </div>
            <pre className="overflow-x-auto whitespace-pre-wrap rounded-xl border border-[#DFDCD2] bg-white p-3 font-mono text-xs text-[#1A2024] dark:border-zinc-800 dark:bg-zinc-950 dark:text-emerald-200">
              {node.formula}
            </pre>
          </div>

          {/* Normative Precept (BOE) */}
          <div className="flex items-center justify-between gap-3 rounded-xl border border-[#DFDCD2] bg-white px-4 py-3 dark:border-zinc-800 dark:bg-zinc-950/60">
            <div className="flex items-center gap-2.5">
              <Landmark className="h-4 w-4 shrink-0 text-[#134E48] dark:text-emerald-400" />
              <div>
                <div className="text-[10px] font-semibold uppercase tracking-wider text-[#646E73] dark:text-zinc-400">
                  Precepto del BOE aplicable
                </div>
                <div className="text-xs font-semibold">{node.articulo_boe}</div>
              </div>
            </div>
            {boeUrl && (
              <a
                href={boeUrl}
                target="_blank"
                rel="noreferrer"
                className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-[#D8D4C7] px-2.5 py-1 text-xs font-semibold text-[#134E48] hover:bg-[#EFECE4] dark:border-zinc-700 dark:text-emerald-300 dark:hover:bg-zinc-800"
              >
                {node.boe_id}
                <ExternalLink className="h-3 w-3" />
              </a>
            )}
          </div>

          {/* Inputs */}
          {Object.keys(node.entradas).length > 0 && (
            <div className="space-y-1.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[#646E73] dark:text-zinc-400">
                Parámetros de entrada auditados
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {Object.entries(node.entradas).map(([k, v]) => (
                  <div
                    key={k}
                    className="flex items-center justify-between rounded-lg border border-[#E5E1D6] bg-white px-3 py-1.5 text-xs dark:border-zinc-800 dark:bg-zinc-950/50"
                  >
                    <span className="text-[#526066] dark:text-zinc-400">{k.replace(/_/g, " ")}</span>
                    <span className="font-mono font-semibold">{v}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* DAG Lineage */}
          {lineage.length > 1 && (
            <div className="space-y-2">
              <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#646E73] dark:text-zinc-400">
                <GitBranch className="h-3.5 w-3.5 text-[#134E48] dark:text-emerald-400" />
                Grafo acíclico de procedencia (haz clic en cualquier nodo antecedente)
              </div>
              <div className="flex flex-wrap gap-1.5">
                {lineage.map((anc) => {
                  const isCurrent = anc.id_cifra === node.id_cifra;
                  return (
                    <button
                      key={anc.id_cifra}
                      type="button"
                      onClick={() => onSelectId(anc.id_cifra)}
                      className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-left text-xs transition ${
                        isCurrent
                          ? "border-[#134E48] bg-[#134E48] font-semibold text-white dark:border-emerald-500 dark:bg-emerald-700"
                          : "border-[#D8D4C7] bg-white text-[#1A2024] hover:border-[#134E48] dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-200"
                      }`}
                    >
                      <span className="font-mono text-[11px]">{anc.literal}</span>
                      <span className="opacity-80">· {anc.concepto}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
