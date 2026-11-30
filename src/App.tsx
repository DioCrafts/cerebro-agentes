import { useEffect, useRef, useState } from "react";
import {
  Bell,
  Boxes,
  Calculator,
  Briefcase,
  ClipboardList,
  Plus,
  MessageSquare,
  Moon,
  Sun,
  ShieldCheck,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Landmark,
  ArrowUp,
  MoreHorizontal,
  PiggyBank,
  Sparkles,
  Home,
  Scale,
  Info,
  Menu,
  FileCheck2,
} from "lucide-react";
import type {
  ActiveDrawer,
  ChatTurn,
  ConversationThread,
  Fact,
  ModuloInfo,
  NotificationItem,
  Obligation,
  PendingAction,
  PreguntaActivaEVSI,
  ProvenanceNode,
} from "./types.ts";
import { CalculatorsDrawer } from "./components/CalculatorsDrawer.tsx";
import { ManagementDrawers } from "./components/ManagementDrawers.tsx";
import { ProvenanceModal } from "./components/ProvenanceModal.tsx";
import { SotaWorkspaceDrawer } from "./components/SotaWorkspaceDrawer.tsx";
import { SEED_PROVENANCE } from "./seedProvenance.ts";

const INITIAL_THREAD: ConversationThread = {
  id: "conv_inicial",
  title: "¿Tengo que hacer la declaración de la renta?",
  updatedAt: "ahora",
  turns: [
    {
      id: "turn_seed_1",
      question: "¿Tengo que hacer la declaración de la renta si gano 34.000 € con un solo pagador?",
      answer:
        "Sí, tienes que presentar la declaración de la renta de 2025. Tus rendimientos íntegros del trabajo ({{cifra:irpf_2025.rendimiento_trabajo_bruto}}) superan el límite exento de 22.000 € anuales establecido para un solo pagador [F1]. El plazo de presentación electrónica comprende desde abril hasta el 30 de junio de 2026 [F2].\n\nCon los datos actuales de tu expediente en la Comunidad de Madrid ({{cifra:irpf_2025.rendimiento_trabajo_bruto}} brutos y {{cifra:irpf_2025.retenciones}} retenidos), tu cuota líquida estimada es de {{cifra:irpf_2025.cuota_liquida}} (resultado orientativo de +{{cifra:irpf_2025.cuota_diferencial}} a ingresar). Aportar hasta 1.500 € a un plan de pensiones antes del 31 de diciembre reduciría tu factura fiscal en {{cifra:irpf_2025.ahorro_plan_1500}} [F3].",
      mode: "verified",
      provenance: SEED_PROVENANCE,
      citations: [
        {
          fragment_id: "F1",
          title: "Ley 35/2006 del IRPF",
          locator: "Artículo 96",
          authority: "Boletín Oficial del Estado",
          source_type: "ley",
          binding: true,
          contextual_header:
            "[Norma: Ley 35/2006 IRPF | Título XI · Gestión del impuesto | Art. 96 | Vigencia: 2024-01-01..vigente | Ámbito: Estatal]",
          snippet:
            "Estarán obligados a declarar los contribuyentes que obtengan rendimientos íntegros del trabajo superiores a 22.000 euros anuales cuando procedan de un solo pagador…",
          vigencia: "vigente",
        },
        {
          fragment_id: "F2",
          title: "Orden HAC/277/2025",
          locator: "Artículo 8",
          authority: "Boletín Oficial del Estado",
          source_type: "orden",
          binding: true,
          contextual_header:
            "[Norma: Orden HAC/277/2025 Campaña Renta | Capítulo II · Plazos | Art. 8 | Vigencia: 2025-03-21..vigente | Ámbito: Estatal]",
          snippet:
            "El plazo de presentación por medios electrónicos del borrador y de las declaraciones del IRPF comprende hasta el día 30 de junio…",
          vigencia: "vigente",
        },
        {
          fragment_id: "F3",
          title: "Ley 35/2006 del IRPF",
          locator: "Artículos 51 y 52",
          authority: "Boletín Oficial del Estado",
          source_type: "ley",
          binding: true,
          contextual_header:
            "[Norma: Ley 35/2006 IRPF | Título IV · Base liquidable | Arts. 51 y 52 | Vigencia: 2023-01-01..vigente | Ámbito: Estatal]",
          snippet:
            "El límite máximo conjunto de reducción por aportaciones individuales a sistemas de previsión social es el 30 % de rendimientos netos o 1.500 euros anuales.",
          vigencia: "vigente",
        },
      ],
      claims: [
        {
          text: "Tus rendimientos íntegros del trabajo (34.000,00 €) superan el límite exento de 22.000 € anuales para un solo pagador.",
          fragment_ids: ["F1"],
          verdict: "respaldada",
          reason: "El artículo 96.2.a) LIRPF fija literalmente el umbral en 22.000 € anuales.",
        },
        {
          text: "El plazo de presentación de la campaña termina el 30 de junio.",
          fragment_ids: ["F2"],
          verdict: "respaldada",
          reason: "Coincide con el calendario oficial de campaña de Renta.",
        },
      ],
      obligations: [
        {
          obligation_id: "irpf_declaracion",
          title: "Presentar la declaración de la renta 2025",
          description: "Tus rendimientos del trabajo superan el límite de 22.000 € de un solo pagador.",
          risk_level: "medium",
          confidence: 0.94,
          evidence_refs: [{ title: "Ley 35/2006, art. 96", locator: "LIRPF art. 96" }],
          due_date: "2026-06-30",
          due_date_note: null,
        },
      ],
    },
  ],
};

function renderAnswerWithBadges(
  text: string,
  provenance: Record<string, ProvenanceNode> | undefined,
  onSelectProvenance: (id: string, graph: Record<string, ProvenanceNode>) => void
) {
  const parts = text.split(/(\{\{\s*cifra\s*:\s*[a-zA-Z0-9_.-]+\s*\}\}|\[F\d+\])/g);
  return parts.map((part, idx) => {
    const cifraMatch = part.match(/^\{\{\s*cifra\s*:\s*([a-zA-Z0-9_.-]+)\s*\}\}$/);
    if (cifraMatch) {
      const idCifra = cifraMatch[1];
      const node = provenance?.[idCifra];
      if (!node || !provenance) {
        return (
          <span key={idx} className="font-mono text-xs font-semibold">
            {idCifra}
          </span>
        );
      }
      const shortBox = node.casilla_aeat?.match(/\[\d+\]/)?.[0] || null;
      return (
        <button
          key={idx}
          type="button"
          onClick={() => onSelectProvenance(idCifra, provenance)}
          aria-label={`Ver fórmula y casilla AEAT de ${node.literal} (${node.concepto})`}
          title={`${node.concepto} · Haz clic para inspeccionar fórmula, casilla AEAT y precepto BOE`}
          className="mx-0.5 inline-flex items-baseline gap-1 rounded-md border border-[#9DC8B5] bg-[#E6F2EC] px-1.5 py-0.5 font-mono text-[12.5px] font-bold text-[#134E48] underline decoration-dotted underline-offset-2 transition hover:border-[#134E48] hover:bg-[#D4EAE0] dark:border-emerald-700/70 dark:bg-emerald-950/70 dark:text-emerald-200 dark:hover:border-emerald-400"
        >
          <span>{node.literal}</span>
          {shortBox && (
            <span className="text-[10px] font-semibold opacity-80">{shortBox}</span>
          )}
        </button>
      );
    }

    const m = part.match(/^\[(F\d+)\]$/);
    if (m) {
      return (
        <span
          key={idx}
          className="mx-0.5 inline-flex items-center rounded bg-[#DCECE4] px-1.5 py-0.2 font-mono text-[11px] font-bold text-[#134E48] dark:bg-emerald-900/70 dark:text-emerald-200"
        >
          {m[1]}
        </span>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

export default function App() {
  const [dark, setDark] = useState(false);
  const [threads, setThreads] = useState<ConversationThread[]>([INITIAL_THREAD]);
  const [activeThreadId, setActiveThreadId] = useState<string>(INITIAL_THREAD.id);
  const [input, setInput] = useState("");
  const [drawer, setDrawer] = useState<ActiveDrawer>(null);
  const [moreMenuOpen, setMoreMenuOpen] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [openClaimsByTurn, setOpenClaimsByTurn] = useState<Record<string, boolean>>({});
  const [activeProvenance, setActiveProvenance] = useState<{
    id: string;
    graph: Record<string, ProvenanceNode>;
  } | null>(null);

  // Server state
  const [caseId, setCaseId] = useState("case_principal");
  const [ejercicioFiscal, setEjercicioFiscal] = useState("2025");
  const [facts, setFacts] = useState<Fact[]>([]);
  const [obligations, setObligations] = useState<Obligation[]>([]);
  const [preguntasEvsi, setPreguntasEvsi] = useState<PreguntaActivaEVSI[]>([]);
  const [variablesSuprimidasEvsi, setVariablesSuprimidasEvsi] = useState<string[]>([]);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [modulos, setModulos] = useState<ModuloInfo[]>([]);
  const [pendingActions, setPendingActions] = useState<PendingAction[]>([]);
  const [comunidades, setComunidades] = useState<string[]>(["Madrid", "Cataluña", "Andalucía", "Comunidad Valenciana", "Galicia"]);
  const [vencimientos, setVencimientos] = useState<
    Array<{ id: string; modelo: string; titulo: string; fecha: string; dias_restantes: number; referencia: string }>
  >([]);

  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);

  useEffect(() => {
    void bootstrapState();
  }, []);

  async function bootstrapState() {
    try {
      const [caseRes, modRes, comRes] = await Promise.all([
        fetch("/api/cases", { method: "POST" }),
        fetch("/api/modulos"),
        fetch("/api/fiscal/comunidades"),
      ]);
      const caseData = await caseRes.json();
      const cid = caseData.case_id || "case_principal";
      setCaseId(cid);
      setEjercicioFiscal(caseData.ejercicio_fiscal || "2025");
      setFacts(caseData.facts || []);
      setObligations(caseData.obligation_candidates || []);
      setPreguntasEvsi(caseData.preguntas_evsi || []);
      setVariablesSuprimidasEvsi(caseData.variables_suprimidas_evsi || []);

      const modData = await modRes.json();
      setModulos(modData.modulos || []);

      const comData = await comRes.json();
      if (Array.isArray(comData.comunidades)) setComunidades(comData.comunidades);

      const [notifRes, accRes, calRes] = await Promise.all([
        fetch(`/api/cases/${cid}/notifications`),
        fetch(`/api/acciones?case_id=${cid}`),
        fetch(`/api/cases/${cid}/calendar`),
      ]);
      const notifData = await notifRes.json();
      setNotifications(notifData.notifications || []);

      const accData = await accRes.json();
      setPendingActions((accData.acciones || []).filter((a: PendingAction) => a.estado === "pendiente"));

      const calData = await calRes.json();
      setVencimientos(calData.vencimientos || []);
    } catch (e) {
      console.error("Bootstrap error:", e);
    }
  }

  const activeThread = threads.find((t) => t.id === activeThreadId) || threads[0];
  const unreadCount = notifications.filter((n) => !n.read_at).length;

  function startNewThread() {
    const id = `conv_${Date.now()}`;
    const created: ConversationThread = {
      id,
      title: "Nueva consulta",
      updatedAt: "ahora",
      turns: [],
    };
    setThreads((prev) => [created, ...prev]);
    setActiveThreadId(id);
    setMobileSidebarOpen(false);
  }

  async function submitQuestion(rawQuestion?: string) {
    const q = (rawQuestion ?? input).trim();
    if (!q) return;
    if (!rawQuestion) setInput("");

    const turnId = `turn_${Date.now()}`;
    const newTurn: ChatTurn = {
      id: turnId,
      question: q,
      answer: "",
      streaming: true,
      statusText: "Consultando normativa vigente y auditando cifras de tu expediente…",
      citations: [],
      claims: [],
      obligations: [],
    };

    const historyForApi = activeThread.turns.flatMap((t) => [
      { role: "user", content: t.question },
      { role: "assistant", content: t.answer },
    ]);

    setThreads((prev) =>
      prev.map((th) =>
        th.id === activeThread.id
          ? {
              ...th,
              title: th.turns.length === 0 ? q.slice(0, 44) : th.title,
              updatedAt: "ahora",
              turns: [...th.turns, newTurn],
            }
          : th
      )
    );

    setTimeout(() => endRef.current?.scrollIntoView({ behavior: "smooth" }), 50);

    try {
      const res = await fetch("/api/agent/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: q,
          case_id: caseId,
          history: historyForApi,
        }),
      });

      if (!res.ok || !res.body) {
        const errJson = await res.json().catch(() => ({ detail: "Error de conexión con el servidor." }));
        throw new Error(errJson.detail || "No se pudo conectar con el asesor.");
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        let boundary = buffer.indexOf("\n\n");
        while (boundary !== -1) {
          const rawBlock = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          boundary = buffer.indexOf("\n\n");

          let eventName = "message";
          let dataLine = "";
          for (const line of rawBlock.split("\n")) {
            if (line.startsWith("event:")) eventName = line.slice(6).trim();
            else if (line.startsWith("data:")) dataLine += line.slice(5).trim();
          }
          if (!dataLine) continue;

          const payload = JSON.parse(dataLine);
          if (eventName === "progress") {
            setThreads((prev) =>
              prev.map((th) =>
                th.id === activeThread.id
                  ? {
                      ...th,
                      turns: th.turns.map((t) => {
                        if (t.id !== turnId) return t;
                        if (payload.type === "text_delta") {
                          return { ...t, answer: t.answer + String(payload.text || "") };
                        }
                        if (payload.type === "tool_call") {
                          return { ...t, statusText: `Ejecutando ${payload.tool}…` };
                        }
                        if (payload.type === "verifying") {
                          return { ...t, statusText: "Verificando cada afirmación contra el BOE…" };
                        }
                        return t;
                      }),
                    }
                  : th
              )
            );
          } else if (eventName === "result") {
            if (Array.isArray(payload.facts)) setFacts(payload.facts);
            if (Array.isArray(payload.obligations)) setObligations(payload.obligations);
            if (Array.isArray(payload.pending_actions)) setPendingActions(payload.pending_actions);
            if (Array.isArray(payload.preguntas_evsi)) setPreguntasEvsi(payload.preguntas_evsi);
            if (Array.isArray(payload.variables_suprimidas_evsi)) {
              setVariablesSuprimidasEvsi(payload.variables_suprimidas_evsi);
            }

            setThreads((prev) =>
              prev.map((th) =>
                th.id === activeThread.id
                  ? {
                      ...th,
                      turns: th.turns.map((t) =>
                        t.id === turnId
                          ? {
                              ...t,
                              answer: payload.answer || t.answer,
                              streaming: false,
                              statusText: undefined,
                              mode: payload.mode,
                              citations: payload.citations || [],
                              claims: payload.claims || [],
                              obligations: payload.obligations || [],
                              provenance: payload.provenance || undefined,
                              toolTrace: payload.tool_trace || [],
                            }
                          : t
                      ),
                    }
                  : th
              )
            );
          } else if (eventName === "error") {
            setThreads((prev) =>
              prev.map((th) =>
                th.id === activeThread.id
                  ? {
                      ...th,
                      turns: th.turns.map((t) =>
                        t.id === turnId
                          ? { ...t, streaming: false, statusText: undefined, error: payload.detail || "Error en la consulta." }
                          : t
                      ),
                    }
                  : th
              )
            );
          }
        }
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Error inesperado en la consulta.";
      setThreads((prev) =>
        prev.map((th) =>
          th.id === activeThread.id
            ? {
                ...th,
                turns: th.turns.map((t) =>
                  t.id === turnId ? { ...t, streaming: false, statusText: undefined, error: msg } : t
                ),
              }
            : th
        )
      );
    }
  }

  async function handleMarkRead(id: string) {
    const r = await fetch(`/api/cases/${caseId}/notifications/${encodeURIComponent(id)}/read`, { method: "POST" });
    const data = await r.json();
    setNotifications(data.notifications || []);
  }

  async function handleDismissNotification(id: string) {
    const r = await fetch(`/api/cases/${caseId}/notifications/${encodeURIComponent(id)}/dismiss`, { method: "POST" });
    const data = await r.json();
    setNotifications(data.notifications || []);
  }

  async function handleToggleModulo(clave: string) {
    const r = await fetch(`/api/modulos/${encodeURIComponent(clave)}/toggle`, { method: "POST" });
    const data = await r.json();
    setModulos(data.modulos || []);
  }

  async function handleResolveAction(id: string, decision: "confirmar" | "rechazar") {
    await fetch(`/api/acciones/${encodeURIComponent(id)}/resolver`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision }),
    });
    setPendingActions((prev) => prev.filter((a) => a.id !== id));
  }

  async function handleSaveFact(name: string, value: string) {
    const r = await fetch(`/api/cases/${caseId}/facts/${encodeURIComponent(name)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ value }),
    });
    const data = await r.json();
    setFacts(data.facts || []);
    setObligations(data.obligation_candidates || []);
    if (Array.isArray(data.preguntas_evsi)) setPreguntasEvsi(data.preguntas_evsi);
    if (Array.isArray(data.variables_suprimidas_evsi)) {
      setVariablesSuprimidasEvsi(data.variables_suprimidas_evsi);
    }
  }

  async function handleDeleteFact(name: string) {
    const r = await fetch(`/api/cases/${caseId}/facts/${encodeURIComponent(name)}`, { method: "DELETE" });
    const data = await r.json();
    setFacts(data.facts || []);
    setObligations(data.obligation_candidates || []);
    if (Array.isArray(data.preguntas_evsi)) setPreguntasEvsi(data.preguntas_evsi);
    if (Array.isArray(data.variables_suprimidas_evsi)) {
      setVariablesSuprimidasEvsi(data.variables_suprimidas_evsi);
    }
  }

  async function handleDismissEvsi(clave: string) {
    const r = await fetch(`/api/cases/${caseId}/evsi/${encodeURIComponent(clave)}/descartar`, {
      method: "POST",
    });
    const data = await r.json();
    if (Array.isArray(data.preguntas_evsi)) setPreguntasEvsi(data.preguntas_evsi);
    if (Array.isArray(data.variables_suprimidas_evsi)) {
      setVariablesSuprimidasEvsi(data.variables_suprimidas_evsi);
    }
  }

  return (
    <div className="flex h-screen w-full overflow-hidden bg-[#F6F4EE] text-[#1A2024] dark:bg-zinc-950 dark:text-zinc-100">
      {/* Left Sidebar (matching HaciendaGPT / Cerebro original screenshot) */}
      <aside
        className={`${
          mobileSidebarOpen ? "fixed inset-y-0 left-0 z-30 flex" : "hidden lg:flex"
        } w-64 shrink-0 flex-col justify-between border-r border-[#E2DEC9] bg-[#EFECE4] p-4 dark:border-zinc-800 dark:bg-zinc-900`}
      >
        <div className="space-y-4">
          <div className="flex items-center justify-between px-1">
            <div className="flex items-center gap-3">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#134E48] font-serif text-lg font-bold text-[#F6F4EE]">
                H
              </div>
              <div>
                <div className="font-serif text-base font-bold leading-tight">Cerebro</div>
                <div className="text-[10px] font-semibold uppercase tracking-widest text-[#646E73] dark:text-zinc-400">
                  Mayordomo Digital · Fiscal
                </div>
              </div>
            </div>
            {mobileSidebarOpen && (
              <button onClick={() => setMobileSidebarOpen(false)} className="text-xs text-[#646E73] lg:hidden">
                Cerrar
              </button>
            )}
          </div>

          <button
            onClick={startNewThread}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#134E48] px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-[#0F3F3A]"
          >
            <Plus className="h-4 w-4" />
            Nueva consulta
          </button>

          <div className="pt-1">
            <p className="px-2 text-[10px] font-semibold uppercase tracking-widest text-[#646E73] dark:text-zinc-400">
              Recientes
            </p>
            <div className="mt-1.5 space-y-1">
              {threads.map((th) => {
                const active = th.id === activeThread.id;
                return (
                  <button
                    key={th.id}
                    onClick={() => {
                      setActiveThreadId(th.id);
                      setMobileSidebarOpen(false);
                    }}
                    className={`flex w-full items-start gap-2.5 rounded-xl px-3 py-2.5 text-left text-xs transition ${
                      active
                        ? "border border-[#9DC8B5] bg-[#DCE7E3] font-semibold text-[#134E48] dark:border-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-200"
                        : "text-[#374246] hover:bg-black/5 dark:text-zinc-300 dark:hover:bg-white/5"
                    }`}
                  >
                    <MessageSquare className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <div className="min-w-0 flex-1">
                      <div className="truncate">{th.title}</div>
                      <div className="mt-0.5 text-[10px] opacity-75">{th.updatedAt}</div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        <div className="space-y-3">
          <div className="rounded-xl border border-[#DFDCD2] bg-[#F6F4EE] p-3 dark:border-zinc-800 dark:bg-zinc-950/60">
            <p className="text-[10px] font-semibold uppercase tracking-widest text-[#646E73] dark:text-zinc-400">
              Qué cubre
            </p>
            <p className="mt-1.5 text-[11px] leading-relaxed text-[#134E48] dark:text-emerald-300">
              IRPF · IVA · Autónomos · Hipoteca · Luz y PVPC · Ayudas · Caducidades
            </p>
          </div>
          <p className="flex items-start gap-1.5 px-1 text-[11px] leading-snug text-[#646E73] dark:text-zinc-400">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700 dark:text-amber-400" />
            <span>
              <strong>Herramienta de apoyo.</strong> Cada afirmación se verifica con su fuente oficial; no sustituye asesoramiento colegiado.
            </span>
          </p>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top utility bar */}
        <div className="flex items-center justify-end gap-4 border-b border-[#EAE6DA] bg-[#F6F4EE] px-6 py-1.5 text-xs text-[#646E73] dark:border-zinc-800/80 dark:bg-zinc-950 dark:text-zinc-400">
          <span>ana.lopez@example.com</span>
          <button
            onClick={() => setDrawer("privacidad")}
            className="inline-flex items-center gap-1 font-medium text-[#1A2024] hover:underline dark:text-zinc-200"
          >
            <ShieldCheck className="h-3.5 w-3.5 text-[#134E48] dark:text-emerald-400" />
            Privacidad y datos
          </button>
        </div>

        {/* Main Header with Navigation Pills */}
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E2DEC9] bg-[#F6F4EE] px-4 py-3 sm:px-6 dark:border-zinc-800 dark:bg-zinc-950">
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              onClick={() => setMobileSidebarOpen(true)}
              aria-label="Abrir menú"
              className="rounded-lg border border-[#DFDCD2] bg-white p-1.5 lg:hidden dark:border-zinc-700 dark:bg-zinc-800"
            >
              <Menu className="h-4 w-4" />
            </button>
            <h1 className="truncate font-serif text-lg font-bold tracking-tight sm:text-xl">
              {activeThread.title}
            </h1>
          </div>

          <nav aria-label="Secciones" className="flex flex-wrap items-center gap-2">
            {/* Avisos Bell */}
            <button
              onClick={() => setDrawer("avisos")}
              aria-label="Avisos de tu asesor"
              className="relative inline-flex shrink-0 items-center justify-center whitespace-nowrap rounded-xl border border-[#DFDCD2] bg-white px-2.5 py-1.5 text-xs font-medium shadow-2xs hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-800"
            >
              <Bell className="h-4 w-4" />
              {unreadCount > 0 && (
                <span className="-top-1.5 -right-1.5 absolute flex h-4 min-w-4 items-center justify-center rounded-full bg-[#B93829] px-1 font-mono text-[10px] font-bold tabular-nums text-white">
                  {unreadCount}
                </span>
              )}
            </button>

            {/* Módulos */}
            <button
              onClick={() => setDrawer("modulos")}
              className="relative inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl border border-[#DFDCD2] bg-white px-3 py-1.5 text-xs font-semibold shadow-2xs hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-800"
            >
              <Boxes className="h-3.5 w-3.5 text-[#134E48] dark:text-emerald-400" />
              Módulos
              {pendingActions.length > 0 && (
                <span className="-top-1.5 -right-1.5 absolute flex h-4 min-w-4 items-center justify-center rounded-full bg-[#B93829] px-1 font-mono text-[10px] font-bold tabular-nums text-white">
                  {pendingActions.length}
                </span>
              )}
            </button>

            {/* Simulador */}
            <button
              onClick={() => setDrawer("simulador")}
              className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl border border-[#DFDCD2] bg-white px-3 py-1.5 text-xs font-semibold shadow-2xs hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-800"
            >
              <Calculator className="h-3.5 w-3.5 text-[#134E48] dark:text-emerald-400" />
              Simulador
            </button>

            {/* Auditar y Trámites SOTA */}
            <button
              onClick={() => setDrawer("auditoria_sota")}
              className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl border border-[#9DC8B5] bg-[#E6F2EC] px-3 py-1.5 text-xs font-semibold text-[#134E48] shadow-2xs hover:bg-[#D4EAE0] dark:border-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-200"
            >
              <FileCheck2 className="h-3.5 w-3.5" />
              Auditar y Trámites
            </button>

            {/* Más dropdown */}
            <div className="relative">
              <button
                onClick={() => setMoreMenuOpen((v) => !v)}
                className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl border border-[#DFDCD2] bg-white px-3 py-1.5 text-xs font-semibold shadow-2xs hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-800"
              >
                <MoreHorizontal className="h-3.5 w-3.5" />
                Más
              </button>
              {moreMenuOpen && (
                <div
                  onMouseLeave={() => setMoreMenuOpen(false)}
                  className="absolute right-0 z-30 mt-1.5 w-64 rounded-xl border border-[#DFDCD2] bg-white p-1.5 shadow-xl dark:border-zinc-700 dark:bg-zinc-800"
                >
                  <button
                    onClick={() => {
                      setMoreMenuOpen(false);
                      setDrawer("optimizador");
                    }}
                    className="flex w-full items-center gap-2.5 whitespace-nowrap rounded-lg px-3 py-2 text-left text-xs font-medium hover:bg-[#F6F4EE] dark:hover:bg-zinc-700"
                  >
                    <PiggyBank className="h-4 w-4 shrink-0 text-[#134E48] dark:text-emerald-400" />
                    Optimizar mis impuestos
                  </button>
                  <button
                    onClick={() => {
                      setMoreMenuOpen(false);
                      setDrawer("planificar");
                    }}
                    className="flex w-full items-center gap-2.5 whitespace-nowrap rounded-lg px-3 py-2 text-left text-xs font-medium hover:bg-[#F6F4EE] dark:hover:bg-zinc-700"
                  >
                    <Sparkles className="h-4 w-4 shrink-0 text-[#134E48] dark:text-emerald-400" />
                    Planificar tu dinero
                  </button>
                  <button
                    onClick={() => {
                      setMoreMenuOpen(false);
                      setDrawer("hipoteca");
                    }}
                    className="flex w-full items-center gap-2.5 whitespace-nowrap rounded-lg px-3 py-2 text-left text-xs font-medium hover:bg-[#F6F4EE] dark:hover:bg-zinc-700"
                  >
                    <Home className="h-4 w-4 shrink-0 text-[#134E48] dark:text-emerald-400" />
                    Hipoteca (Cuadro francés)
                  </button>
                  <button
                    onClick={() => {
                      setMoreMenuOpen(false);
                      setDrawer("consejo");
                    }}
                    className="flex w-full items-center gap-2.5 whitespace-nowrap rounded-lg px-3 py-2 text-left text-xs font-medium hover:bg-[#F6F4EE] dark:hover:bg-zinc-700"
                  >
                    <Scale className="h-4 w-4 shrink-0 text-[#134E48] dark:text-emerald-400" />
                    Consejo deliberativo
                  </button>
                  <button
                    onClick={() => {
                      setMoreMenuOpen(false);
                      setDrawer("autonomos");
                    }}
                    className="flex w-full items-center gap-2.5 whitespace-nowrap rounded-lg px-3 py-2 text-left text-xs font-medium hover:bg-[#F6F4EE] dark:hover:bg-zinc-700"
                  >
                    <Briefcase className="h-4 w-4 shrink-0 text-[#134E48] dark:text-emerald-400" />
                    Autónomos (130 / 303)
                  </button>
                </div>
              )}
            </div>

            {/* Tu expediente */}
            <button
              onClick={() => setDrawer("expediente")}
              className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl border border-[#DFDCD2] bg-white px-3 py-1.5 text-xs font-semibold shadow-2xs hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-800"
            >
              <ClipboardList className="h-3.5 w-3.5 text-[#134E48] dark:text-emerald-400" />
              Tu expediente
              <span className="font-mono text-[11px] font-bold tabular-nums text-[#16794F] dark:text-emerald-400">
                · {facts.length}
              </span>
            </button>

            {/* Theme toggle */}
            <button
              onClick={() => setDark((d) => !d)}
              aria-label="Cambiar tema claro u oscuro"
              className="shrink-0 rounded-xl border border-[#DFDCD2] bg-white p-1.5 text-[#475256] hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300"
            >
              {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </nav>
        </header>

        {/* Conversation Stream */}
        <main className="flex-1 overflow-y-auto px-4 py-6 sm:px-8">
          <div className="mx-auto max-w-3xl space-y-8">
            {activeThread.turns.length === 0 ? (
              <div className="space-y-6 py-8">
                <div className="text-center space-y-2">
                  <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[#134E48] font-serif text-xl font-bold text-[#F6F4EE]">
                    H
                  </div>
                  <h2 className="font-serif text-2xl font-bold">¿En qué te ayudo hoy con tus cuentas o papeles?</h2>
                  <p className="mx-auto max-w-lg text-sm text-[#646E73] dark:text-zinc-400">
                    Cada respuesta verifica sus citas contra el BOE y calcula tus importes con herramientas deterministas usando tu expediente.
                  </p>
                </div>

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  {[
                    "¿Cuánto me ahorro en Madrid si aporto 1.500 € a un plan de pensiones antes de fin de año?",
                    "Soy autónomo profesional: ¿estoy obligado a presentar el Modelo 130 si el 80 % de mis facturas lleva retención?",
                    "¿Qué comisión máxima puede cobrarme el banco por amortizar anticipadamente una hipoteca fija?",
                    "¿Cada cuántos años se renueva el DNI según la edad y desde cuándo puedo pedir cita?",
                  ].map((ejemplo) => (
                    <button
                      key={ejemplo}
                      onClick={() => void submitQuestion(ejemplo)}
                      className="rounded-2xl border border-[#DFDCD2] bg-white p-4 text-left text-xs font-medium leading-relaxed shadow-2xs transition hover:border-[#134E48] dark:border-zinc-800 dark:bg-zinc-900 dark:hover:border-emerald-500"
                    >
                      {ejemplo}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              activeThread.turns.map((turn) => {
                const claimsExpanded = Boolean(openClaimsByTurn[turn.id]);
                return (
                  <div key={turn.id} className="space-y-5">
                    {/* User bubble */}
                    <div className="flex justify-end">
                      <div className="max-w-xl rounded-2xl bg-[#1D3557] px-5 py-3 text-sm font-medium text-white shadow-xs">
                        {turn.question}
                      </div>
                    </div>

                    {/* Assistant verified response */}
                    <div className="flex items-start gap-3.5">
                      <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#134E48] font-serif text-sm font-bold text-[#F6F4EE]">
                        H
                      </div>
                      <div className="min-w-0 flex-1 space-y-4">
                        {turn.statusText && (
                          <div className="inline-flex items-center gap-2 rounded-lg bg-[#EFECE4] px-3 py-1.5 text-xs text-[#475256] dark:bg-zinc-800 dark:text-zinc-300">
                            {turn.statusText}
                          </div>
                        )}

                        {turn.error && (
                          <div className="rounded-xl border border-red-300 bg-red-50 p-4 text-xs text-red-800 dark:border-red-900 dark:bg-red-950/50 dark:text-red-200">
                            {turn.error}
                          </div>
                        )}

                        {turn.answer && (
                          <div className="space-y-3 text-[14.5px] leading-relaxed whitespace-pre-line">
                            {renderAnswerWithBadges(turn.answer, turn.provenance, (id, graph) =>
                              setActiveProvenance({ id, graph })
                            )}
                          </div>
                        )}

                        {!turn.streaming && !turn.error && turn.citations.length > 0 && (
                          <>
                            {/* Trust strip matching screenshot + Neuro-Symbolic badge */}
                            <div className="rounded-xl border border-[#B8D9C8] bg-[#E6F2EC] px-4 py-3 dark:border-emerald-900 dark:bg-emerald-950/40">
                              <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-bold text-[#135D3A] dark:text-emerald-300">
                                <span className="inline-flex items-center gap-2">
                                  <CheckCircle2 className="h-4 w-4 shrink-0" />
                                  <span>
                                    Verificada contra sus fuentes · {turn.claims.length}{" "}
                                    {turn.claims.length === 1 ? "afirmación comprobada" : "afirmaciones comprobadas"}
                                  </span>
                                </span>
                                {turn.provenance && Object.keys(turn.provenance).length > 0 && (
                                  <span className="font-mono text-[10.5px] font-semibold text-[#134E48] dark:text-emerald-300">
                                    Grafo Neuro-Simbólico · Haz clic en cualquier cifra
                                  </span>
                                )}
                              </div>
                              <p className="mt-0.5 pl-6 text-xs text-[#2E5A44] dark:text-emerald-200/80">
                                Cada afirmación se comprueba con el BOE consolidado y cada cifra calculada despliega al clic su fórmula exacta y casilla AEAT.
                              </p>
                            </div>

                            {/* Expandable claim-by-claim accordion */}
                            {turn.claims.length > 0 && (
                              <div className="rounded-xl border border-[#DFDCD2] bg-white dark:border-zinc-800 dark:bg-zinc-900">
                                <button
                                  onClick={() =>
                                    setOpenClaimsByTurn((prev) => ({ ...prev, [turn.id]: !prev[turn.id] }))
                                  }
                                  className="flex w-full items-center justify-between px-4 py-2.5 text-left text-xs font-semibold"
                                >
                                  <span>Comprobación afirmación por afirmación</span>
                                  {claimsExpanded ? (
                                    <ChevronUp className="h-4 w-4 text-[#646E73]" />
                                  ) : (
                                    <ChevronDown className="h-4 w-4 text-[#646E73]" />
                                  )}
                                </button>
                                {claimsExpanded && (
                                  <div className="divide-y divide-[#EFECE4] border-t border-[#EFECE4] px-4 py-2 dark:divide-zinc-800 dark:border-zinc-800">
                                    {turn.claims.map((cl, idx) => (
                                      <div key={idx} className="py-2.5 space-y-1 text-xs">
                                        <div className="flex items-center gap-2">
                                          <span className="rounded bg-[#E6F2EC] px-2 py-0.5 text-[10px] font-bold uppercase text-[#135D3A] dark:bg-emerald-950 dark:text-emerald-300">
                                            {cl.verdict}
                                          </span>
                                          {cl.fragment_ids.map((fid) => (
                                            <span
                                              key={fid}
                                              className="rounded bg-[#DCECE4] px-1.5 py-0.2 font-mono text-[10px] font-bold text-[#134E48]"
                                            >
                                              {fid}
                                            </span>
                                          ))}
                                        </div>
                                        <p className="font-medium">{cl.text}</p>
                                        <p className="text-[11px] text-[#646E73] dark:text-zinc-400">{cl.reason}</p>
                                      </div>
                                    ))}
                                  </div>
                                )}
                              </div>
                            )}

                            {/* Cited Sources cards matching screenshot */}
                            <div className="space-y-2.5">
                              <p className="text-[11px] font-semibold uppercase tracking-wider text-[#646E73] dark:text-zinc-400">
                                Fuentes citadas · {turn.citations.length}
                              </p>
                              {turn.citations.map((cit) => (
                                <div
                                  key={cit.fragment_id}
                                  className="flex items-start gap-3.5 rounded-2xl border border-[#DFDCD2] bg-white p-4 shadow-2xs dark:border-zinc-800 dark:bg-zinc-900"
                                >
                                  <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#E6F2EC] text-[#134E48] dark:bg-emerald-950 dark:text-emerald-300">
                                    <Landmark className="h-4 w-4" />
                                  </div>
                                  <div className="min-w-0 flex-1 space-y-1.5">
                                    <div className="flex flex-wrap items-center gap-2">
                                      <span className="rounded bg-[#DCECE4] px-1.5 py-0.5 font-mono text-[11px] font-bold text-[#134E48] dark:bg-emerald-900 dark:text-emerald-200">
                                        {cit.fragment_id}
                                      </span>
                                      <span className="text-sm font-bold">{cit.title}</span>
                                      <span className="text-xs text-[#646E73] dark:text-zinc-400">· {cit.locator}</span>
                                    </div>
                                    <div className="flex items-center gap-2 text-xs text-[#646E73] dark:text-zinc-400">
                                      <span>{cit.authority}</span>
                                      {cit.binding && (
                                        <span className="font-semibold text-[#135D3A] dark:text-emerald-300">
                                          · Vinculante
                                        </span>
                                      )}
                                    </div>
                                    {cit.contextual_header && (
                                      <p className="rounded-md bg-[#F6F4EE] px-2.5 py-1 font-mono text-[10.5px] text-[#475256] dark:bg-zinc-950 dark:text-zinc-400">
                                        {cit.contextual_header}
                                      </p>
                                    )}
                                    <blockquote className="rounded-lg bg-[#F6F4EE]/80 p-3 text-xs italic text-[#475256] dark:bg-zinc-950/60 dark:text-zinc-300">
                                      {cit.snippet}
                                    </blockquote>
                                  </div>
                                </div>
                              ))}
                            </div>

                            {/* Obligation card */}
                            {turn.obligations.length > 0 && (
                              <div className="space-y-2">
                                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#646E73] dark:text-zinc-400">
                                  Posible obligación
                                </p>
                                {turn.obligations.map((ob) => (
                                  <div
                                    key={ob.obligation_id}
                                    className="rounded-2xl border border-[#E5DEC9] bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900"
                                  >
                                    <div className="flex items-center justify-between gap-2">
                                      <span className="text-sm font-bold">{ob.title}</span>
                                      {ob.due_date && (
                                        <span className="font-mono text-[11px] font-semibold tabular-nums text-amber-800 dark:text-amber-300">
                                          Hasta {ob.due_date}
                                        </span>
                                      )}
                                    </div>
                                    <p className="mt-1 text-xs text-[#475256] dark:text-zinc-300">{ob.description}</p>
                                  </div>
                                ))}
                              </div>
                            )}
                          </>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })
            )}
            <div ref={endRef} />
          </div>
        </main>

        {/* Bottom Composer + Pending Action Banner matching screenshot */}
        <footer className="border-t border-[#E2DEC9] bg-[#F6F4EE] px-4 py-3 sm:px-8 dark:border-zinc-800 dark:bg-zinc-950">
          <div className="mx-auto max-w-3xl space-y-2.5">
            {pendingActions.length > 0 && (
              <div className="flex items-center justify-between gap-3 rounded-xl border border-[#E8C5B8] bg-[#F9EAE4] px-4 py-2 text-xs text-[#5C2B1E] dark:border-amber-900/70 dark:bg-amber-950/40 dark:text-amber-200">
                <span>
                  Tienes {pendingActions.length}{" "}
                  {pendingActions.length === 1
                    ? "acción pendiente de tu confirmación. No se hará nada hasta que la confirmes."
                    : "acciones pendientes de tu confirmación."}
                </span>
                <button
                  onClick={() => setDrawer("modulos")}
                  className="shrink-0 rounded-lg border border-[#D8B4A6] bg-white px-3 py-1 font-semibold text-[#1A2024] hover:bg-[#F6F4EE] dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-100"
                >
                  Revisar
                </button>
              </div>
            )}

            {preguntasEvsi.length > 0 && (
              <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-[#B8D9C8] bg-[#E6F2EC]/85 px-4 py-2.5 text-xs text-[#134E48] dark:border-emerald-900/70 dark:bg-emerald-950/40 dark:text-emerald-200">
                <div className="min-w-0 flex-1">
                  <span className="font-mono text-[11px] font-bold tabular-nums">
                    ΔEVSI +{Number(preguntasEvsi[0].evsi_euros).toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} € ·{" "}
                  </span>
                  <span className="font-medium">{preguntasEvsi[0].pregunta_formulada}</span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {preguntasEvsi[0].ramas_evaluadas.map((rama) => (
                    <button
                      key={String(rama.valor)}
                      type="button"
                      onClick={() => void handleSaveFact(preguntasEvsi[0].clave_hecho, String(rama.valor))}
                      className="shrink-0 whitespace-nowrap rounded-lg border border-[#9DC8B5] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#134E48] transition hover:bg-[#D4EAE0] dark:border-emerald-700 dark:bg-zinc-900 dark:text-emerald-200 dark:hover:bg-emerald-900/50"
                    >
                      {rama.etiqueta}
                    </button>
                  ))}
                  <button
                    type="button"
                    onClick={() => void handleDismissEvsi(preguntasEvsi[0].clave_hecho)}
                    className="shrink-0 whitespace-nowrap px-2 py-1 text-[11px] text-[#475256] hover:underline dark:text-zinc-400"
                  >
                    Omitir
                  </button>
                </div>
              </div>
            )}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                void submitQuestion();
              }}
              className="flex items-center gap-2 rounded-2xl border-2 border-[#134E48] bg-white px-4 py-2 shadow-xs dark:border-emerald-600 dark:bg-zinc-900"
            >
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Escribe tu consulta fiscal o del hogar…"
                className="flex-1 bg-transparent py-1.5 text-sm outline-none placeholder:text-[#7A8489]"
              />
              <button
                type="submit"
                disabled={!input.trim()}
                aria-label="Preguntar"
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#134E48] text-white transition hover:bg-[#0F3F3A] disabled:opacity-40"
              >
                <ArrowUp className="h-4 w-4" />
              </button>
            </form>

            <p className="text-center text-[11px] text-[#646E73] dark:text-zinc-400">
              Intro para enviar · Cálculos deterministas reproducibles · Puede equivocarse: contrasta lo importante con un profesional.
            </p>
          </div>
        </footer>
      </div>

      {/* Drawers & Neuro-Symbolic Provenance Modal */}
      <CalculatorsDrawer
        drawer={drawer}
        onClose={() => setDrawer(null)}
        facts={facts}
        comunidades={comunidades}
        onAskAdvisor={(q) => void submitQuestion(q)}
        onInspectProvenance={(id, graph) => setActiveProvenance({ id, graph })}
      />
      <ManagementDrawers
        drawer={drawer}
        onClose={() => setDrawer(null)}
        notifications={notifications}
        onMarkRead={(id) => void handleMarkRead(id)}
        onDismissNotification={(id) => void handleDismissNotification(id)}
        onAskAdvisor={(q) => void submitQuestion(q)}
        onSwitchDrawer={(d) => setDrawer(d)}
        modulos={modulos}
        onToggleModulo={(c) => void handleToggleModulo(c)}
        pendingActions={pendingActions}
        onResolveAction={(id, dec) => void handleResolveAction(id, dec)}
        facts={facts}
        ejercicioFiscal={ejercicioFiscal}
        preguntasEvsi={preguntasEvsi}
        variablesSuprimidasEvsi={variablesSuprimidasEvsi}
        onDismissEvsi={(clave) => void handleDismissEvsi(clave)}
        obligations={obligations}
        vencimientos={vencimientos}
        onSaveFact={(n, v) => void handleSaveFact(n, v)}
        onDeleteFact={(n) => void handleDeleteFact(n)}
      />
      <SotaWorkspaceDrawer
        drawer={drawer}
        onClose={() => setDrawer(null)}
        caseId={caseId}
        ejercicioFiscal={ejercicioFiscal}
        onExpedienteSync={({ facts: nextFacts, obligations: nextObs, preguntasEvsi: nextEvsi, pendingActions: nextPending }) => {
          setFacts(nextFacts);
          setObligations(nextObs);
          setPreguntasEvsi(nextEvsi);
          if (Array.isArray(nextPending)) setPendingActions(nextPending);
        }}
        onOpenCommitGate={() => setDrawer("modulos")}
      />
      <ProvenanceModal
        selectedId={activeProvenance?.id || null}
        graph={activeProvenance?.graph || null}
        onSelectId={(id) =>
          setActiveProvenance((prev) => (prev ? { ...prev, id } : null))
        }
        onClose={() => setActiveProvenance(null)}
      />
    </div>
  );
}
