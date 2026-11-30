import { useEffect, useState } from "react";
import {
  CheckCircle2,
  Download,
  FileCheck2,
  FileSpreadsheet,
  GitBranch,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";
import type {
  ActiveDrawer,
  Fact,
  InformeSuiteInspector320,
  Obligation,
  PaqueteDryRunSoberano,
  PendingAction,
  PreguntaActivaEVSI,
  ResultadoGrafoBitemporal,
  ResultadoIngestaZeroTrust,
} from "../types.ts";

interface Props {
  drawer: ActiveDrawer;
  onClose: () => void;
  caseId: string;
  ejercicioFiscal: string;
  onExpedienteSync: (payload: {
    facts: Fact[];
    obligations: Obligation[];
    preguntasEvsi: PreguntaActivaEVSI[];
    pendingActions?: PendingAction[];
  }) => void;
  onOpenCommitGate: () => void;
}

type SotaTab = "bitemporal" | "zerotrust" | "dryrun" | "inspector";

function formatEur(val: string | number): string {
  const n = Number(val);
  if (!Number.isFinite(n)) return String(val);
  return n.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €";
}

const DEFAULT_CNMC_QR =
  "https://comparador.cnmc.gob.es/facturas/qr?cups=ES0021000012345678AB&iniF=2026-10-01&finF=2026-10-31&peaje=2.0TD&pP1=4.60&pP2=4.60&cfP1=58&cfP2=64&cfP3=96&imp=68.42";

export function SotaWorkspaceDrawer({
  drawer,
  onClose,
  caseId,
  ejercicioFiscal,
  onExpedienteSync,
  onOpenCommitGate,
}: Props) {
  const [tab, setTab] = useState<SotaTab>("bitemporal");

  // --- Tab 1: Point-in-Time Bitemporal Graph state ---
  const [biQuery, setBiQuery] = useState("vivienda habitual pre 2013 hipoteca criterio");
  const [biFechaHecho, setBiFechaHecho] = useState("2025-12-31");
  const [biFechaConoc, setBiFechaConoc] = useState("2026-11-30");
  const [biLoading, setBiLoading] = useState(false);
  const [biRes, setBiRes] = useState<ResultadoGrafoBitemporal | null>(null);

  // --- Tab 2: Zero-Trust Document Ingestion state ---
  const [docTipo, setDocTipo] = useState<
    "factura_luz_cnmc_qr" | "nomina" | "certificado_retenciones_aeat" | "fein_hipotecaria"
  >("factura_luz_cnmc_qr");
  const [qrUrl, setQrUrl] = useState(DEFAULT_CNMC_QR);
  const [nomDevengado, setNomDevengado] = useState("3150.00");
  const [nomSs, setNomSs] = useState("203.81");
  const [nomIrpf, setNomIrpf] = useState("535.50");
  const [nomLiquido, setNomLiquido] = useState("2410.69");
  const [certIntegro, setCertIntegro] = useState("38400.00");
  const [certSs, setCertSs] = useState("2484.48");
  const [certTipo, setCertTipo] = useState("16.50");
  const [certRetenido, setCertRetenido] = useState("6336.00");
  const [feinCap, setFeinCap] = useState("150000");
  const [feinTin, setFeinTin] = useState("3.20");
  const [feinMeses, setFeinMeses] = useState("240");
  const [feinCuota, setFeinCuota] = useState("846.99");
  const [feinFecha, setFeinFecha] = useState("2011-09-14");
  const [ztLoading, setZtLoading] = useState(false);
  const [ztError, setZtError] = useState<string | null>(null);
  const [ztRes, setZtRes] = useState<ResultadoIngestaZeroTrust | null>(null);

  // --- Tab 3: Sovereign AEAT Dry-Run & BOE Export state ---
  const [dryModelo, setDryModelo] = useState<"100" | "130" | "303" | "redsara">("100");
  const [dryNif, setDryNif] = useState("12345678Z");
  const [dryTrimestre, setDryTrimestre] = useState(4);
  const [dryLoading, setDryLoading] = useState(false);
  const [dryRes, setDryRes] = useState<PaqueteDryRunSoberano | null>(null);

  // --- Tab 4: Continuous Inspector Suite (320 Cases) state ---
  const [inspLoading, setInspLoading] = useState(false);
  const [inspRes, setInspRes] = useState<InformeSuiteInspector320 | null>(null);

  useEffect(() => {
    if (drawer === "auditoria_sota" && !biRes) {
      void runBitemporalQuery("vivienda habitual pre 2013 hipoteca criterio", "2025-12-31", "2026-11-30");
    }
  }, [drawer, biRes]);

  if (drawer !== "auditoria_sota") return null;

  async function runBitemporalQuery(qOverride?: string, hechoOverride?: string, conocOverride?: string) {
    setBiLoading(true);
    try {
      const r = await fetch("/api/grafo/consultar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          pregunta: qOverride ?? biQuery,
          fecha_hecho_imponible: hechoOverride ?? biFechaHecho,
          fecha_conocimiento: conocOverride ?? biFechaConoc,
          max_nodos: 5,
        }),
      });
      setBiRes(await r.json());
    } finally {
      setBiLoading(false);
    }
  }

  async function runZeroTrustIngestion() {
    setZtLoading(true);
    setZtError(null);
    try {
      const payload: Record<string, unknown> = {
        case_id: caseId,
        tipo_documento: docTipo,
      };
      if (docTipo === "factura_luz_cnmc_qr") {
        payload.qr_url = qrUrl;
      } else if (docTipo === "nomina") {
        payload.total_devengado = Number(nomDevengado);
        payload.cotizaciones_ss_trabajador = Number(nomSs);
        payload.irpf_retenido = Number(nomIrpf);
        payload.liquido_percibido = Number(nomLiquido);
        payload.pagas_anuales_estimadas = 12;
      } else if (docTipo === "certificado_retenciones_aeat") {
        payload.rendimiento_integro_anual = Number(certIntegro);
        payload.gastos_deducibles_ss = Number(certSs);
        payload.tipo_retencion_pct = Number(certTipo);
        payload.retenciones_practicadas = Number(certRetenido);
      } else if (docTipo === "fein_hipotecaria") {
        payload.capital_prestamo = Number(feinCap);
        payload.tin_anual_pct = Number(feinTin);
        payload.plazo_meses = Number(feinMeses);
        payload.cuota_mensual_fein = Number(feinCuota);
        payload.fecha_firma = feinFecha;
      }

      const r = await fetch("/api/documentos/ingerir", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await r.json();
      if (!r.ok) throw new Error(data.detail || "No se pudo verificar el documento.");
      setZtRes(data.resultado);
      if (data.expediente) {
        onExpedienteSync({
          facts: data.expediente.facts || [],
          obligations: data.expediente.obligation_candidates || [],
          preguntasEvsi: data.expediente.preguntas_evsi || [],
        });
      }
    } catch (e: unknown) {
      setZtError(e instanceof Error ? e.message : "Error de verificación documental.");
    } finally {
      setZtLoading(false);
    }
  }

  async function runDryRun(modeloOverride?: "100" | "130" | "303" | "redsara") {
    const mod = modeloOverride ?? dryModelo;
    setDryLoading(true);
    try {
      const r = await fetch("/api/tramites/dry-run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          case_id: caseId,
          modelo: mod,
          ejercicio: Number(ejercicioFiscal || 2025),
          trimestre: dryTrimestre,
          nif: dryNif,
        }),
      });
      const data = await r.json();
      setDryRes(data.paquete);
      if (Array.isArray(data.pending_actions)) {
        const caseRes = await fetch(`/api/cases/${encodeURIComponent(caseId)}`);
        const cData = await caseRes.json();
        onExpedienteSync({
          facts: cData.facts || [],
          obligations: cData.obligation_candidates || [],
          preguntasEvsi: cData.preguntas_evsi || [],
          pendingActions: data.pending_actions,
        });
      }
    } finally {
      setDryLoading(false);
    }
  }

  async function runInspectorSuite() {
    setInspLoading(true);
    try {
      const r = await fetch("/api/evals/inspector-320", { method: "POST" });
      setInspRes(await r.json());
    } finally {
      setInspLoading(false);
    }
  }

  function downloadBoeFile(pkg: PaqueteDryRunSoberano) {
    const blob = new Blob([pkg.contenido_fichero_boe], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = pkg.nombre_fichero_oficial;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/35 backdrop-blur-[1px]">
      <aside
        role="dialog"
        aria-modal="true"
        aria-label="Auditar y Trámites"
        className="flex h-full w-full max-w-2xl flex-col border-l border-[#DFDCD2] bg-[#F7F5EF] text-[#1A2024] shadow-2xl dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
      >
        {/* Header */}
        <div className="flex items-start justify-between border-b border-[#E5E1D6] px-6 py-4 dark:border-zinc-800">
          <div>
            <h2 className="font-serif text-lg font-bold tracking-tight">
              Auditoría Normativa, Documentos y Trámites AEAT
            </h2>
            <p className="mt-0.5 text-xs text-[#646E73] dark:text-zinc-400">
              Vigencia bitemporal BOE/STS, conciliación algebraica Zero-Trust, Dry-Run firmado y Suite Inspector
            </p>
          </div>
          <button
            onClick={onClose}
            aria-label="Cerrar panel de auditoría"
            className="rounded-lg p-1.5 text-[#646E73] hover:bg-black/5 dark:text-zinc-400 dark:hover:bg-white/10"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Single-line functional tabs */}
        <div className="flex items-center gap-1 overflow-x-auto border-b border-[#E5E1D6] bg-[#EFECE4]/70 px-6 py-2 dark:border-zinc-800 dark:bg-zinc-950/60">
          <button
            type="button"
            onClick={() => setTab("bitemporal")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold whitespace-nowrap shrink-0 transition-colors ${
              tab === "bitemporal"
                ? "bg-white text-[#134E48] shadow-2xs dark:bg-zinc-800 dark:text-emerald-300"
                : "text-[#475256] hover:text-[#1A2024] dark:text-zinc-400 dark:hover:text-zinc-100"
            }`}
          >
            <GitBranch className="h-3.5 w-3.5" />
            Grafo Bitemporal
          </button>
          <button
            type="button"
            onClick={() => setTab("zerotrust")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold whitespace-nowrap shrink-0 transition-colors ${
              tab === "zerotrust"
                ? "bg-white text-[#134E48] shadow-2xs dark:bg-zinc-800 dark:text-emerald-300"
                : "text-[#475256] hover:text-[#1A2024] dark:text-zinc-400 dark:hover:text-zinc-100"
            }`}
          >
            <FileCheck2 className="h-3.5 w-3.5" />
            Ingesta Zero-Trust
          </button>
          <button
            type="button"
            onClick={() => setTab("dryrun")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold whitespace-nowrap shrink-0 transition-colors ${
              tab === "dryrun"
                ? "bg-white text-[#134E48] shadow-2xs dark:bg-zinc-800 dark:text-emerald-300"
                : "text-[#475256] hover:text-[#1A2024] dark:text-zinc-400 dark:hover:text-zinc-100"
            }`}
          >
            <FileSpreadsheet className="h-3.5 w-3.5" />
            Dry-Run AEAT
          </button>
          <button
            type="button"
            onClick={() => {
              setTab("inspector");
              if (!inspRes) void runInspectorSuite();
            }}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold whitespace-nowrap shrink-0 transition-colors ${
              tab === "inspector"
                ? "bg-white text-[#134E48] shadow-2xs dark:bg-zinc-800 dark:text-emerald-300"
                : "text-[#475256] hover:text-[#1A2024] dark:text-zinc-400 dark:hover:text-zinc-100"
            }`}
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            Suite Inspector (320)
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-6 py-5 space-y-5">
          {/* TAB 1: GRAFO BITEMPORAL */}
          {tab === "bitemporal" && (
            <div className="space-y-4">
              <p className="text-xs leading-relaxed text-[#475256] dark:text-zinc-300">
                Filtra la redacción exacta vigente en la <strong>fecha del hecho imponible</strong> y contrasta si el Tribunal Supremo o el TEAC anularon criterios administrativos en la <strong>fecha de conocimiento</strong>.
              </p>

              <div className="flex flex-wrap gap-1.5">
                <button
                  type="button"
                  onClick={() => {
                    setBiQuery("vivienda habitual pre 2013 hipoteca criterio");
                    setBiFechaHecho("2025-12-31");
                    setBiFechaConoc("2026-11-30");
                    void runBitemporalQuery("vivienda habitual pre 2013 hipoteca criterio", "2025-12-31", "2026-11-30");
                  }}
                  className="rounded-lg border border-[#D8D4C7] bg-white px-2.5 py-1 text-xs font-medium whitespace-nowrap shrink-0 hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-800"
                >
                  DT 18.ª + Doctrina STS 2024
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setBiQuery("obligacion declarar dos pagadores 96");
                    setBiFechaHecho("2023-12-31");
                    setBiFechaConoc("2026-11-30");
                    void runBitemporalQuery("obligacion declarar dos pagadores 96", "2023-12-31", "2026-11-30");
                  }}
                  className="rounded-lg border border-[#D8D4C7] bg-white px-2.5 py-1 text-xs font-medium whitespace-nowrap shrink-0 hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-800"
                >
                  Renta 2023 (límite 15.000 €)
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setBiQuery("reduccion trabajo articulo 20 7302");
                    setBiFechaHecho("2025-12-31");
                    setBiFechaConoc("2026-11-30");
                    void runBitemporalQuery("reduccion trabajo articulo 20 7302", "2025-12-31", "2026-11-30");
                  }}
                  className="rounded-lg border border-[#D8D4C7] bg-white px-2.5 py-1 text-xs font-medium whitespace-nowrap shrink-0 hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-800"
                >
                  Art. 20 LIRPF vigente (7.302 €)
                </button>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="sm:col-span-2 block text-xs font-medium">
                  Materia o precepto consultado
                  <input
                    type="text"
                    value={biQuery}
                    onChange={(e) => setBiQuery(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
                <label className="block text-xs font-medium">
                  Fecha del hecho imponible (devengo)
                  <input
                    type="date"
                    value={biFechaHecho}
                    onChange={(e) => setBiFechaHecho(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
                <label className="block text-xs font-medium">
                  Fecha de conocimiento / doctrina
                  <input
                    type="date"
                    value={biFechaConoc}
                    onChange={(e) => setBiFechaConoc(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
              </div>

              <button
                type="button"
                onClick={() => void runBitemporalQuery()}
                disabled={biLoading}
                className="w-full rounded-xl bg-[#134E48] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#0F3F3A] disabled:opacity-60 whitespace-nowrap"
              >
                {biLoading ? "Consultando ejes bitemporales…" : "Consultar grafo bitemporal"}
              </button>

              {biRes && (
                <div className="space-y-4">
                  {biRes.alertas_doctrinales.map((al, i) => (
                    <div
                      key={i}
                      className="rounded-xl border border-amber-300 bg-amber-50/90 p-4 space-y-1.5 dark:border-amber-800 dark:bg-amber-950/40"
                    >
                      <div className="flex items-center gap-2 text-xs font-bold text-amber-900 dark:text-amber-300">
                        <ShieldAlert className="h-4 w-4 shrink-0" />
                        <span>
                          Rectificación doctrinal detectada · {al.organo_emisor} ({al.sentencia_id} · {al.fecha_sentencia})
                        </span>
                      </div>
                      <p className="text-xs leading-relaxed text-amber-950 dark:text-amber-100">{al.resumen}</p>
                    </div>
                  ))}

                  <div className="space-y-2.5">
                    <p className="text-xs font-semibold text-[#475256] dark:text-zinc-300">
                      01. Nodos vigentes en ({biRes.fecha_hecho_imponible} × {biRes.fecha_conocimiento}) · {biRes.nodos_vigentes.length}
                    </p>
                    {biRes.nodos_vigentes.map((n) => (
                      <div
                        key={n.node_id}
                        className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-1.5 dark:border-zinc-800 dark:bg-zinc-800/70"
                      >
                        <div className="flex flex-wrap items-baseline justify-between gap-2">
                          <span className="text-sm font-bold">
                            <span className="font-mono text-xs text-[#134E48] dark:text-emerald-300">[{n.fragment_id}]</span>{" "}
                            {n.title}
                          </span>
                          <span className="text-xs text-[#646E73] tabular-nums dark:text-zinc-400">
                            {n.organo} · {n.hecho_desde}..{n.hecho_hasta || "vigente"}
                          </span>
                        </div>
                        <p className="text-xs text-[#475256] dark:text-zinc-300">{n.locator}</p>
                        <p className="rounded bg-[#F6F4EE] px-2.5 py-1 font-mono text-[10.5px] text-[#475256] dark:bg-zinc-950 dark:text-zinc-400">
                          {n.contextual_header}
                        </p>
                        <p className="text-xs leading-relaxed text-[#374246] dark:text-zinc-300">{n.snippet}</p>
                      </div>
                    ))}
                  </div>

                  {biRes.aristas_aplicadas.length > 0 && (
                    <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-2 dark:border-zinc-800 dark:bg-zinc-800/70">
                      <p className="text-xs font-semibold text-[#475256] dark:text-zinc-300">
                        02. Relaciones normativas verificadas ({biRes.aristas_aplicadas.length})
                      </p>
                      <div className="divide-y divide-[#EFECE4] dark:divide-zinc-700/60">
                        {biRes.aristas_aplicadas.map((e) => (
                          <div key={e.edge_id} className="py-2 text-xs space-y-0.5">
                            <div className="flex items-center justify-between text-[11px] text-[#646E73] dark:text-zinc-400 tabular-nums">
                              <span className="font-mono font-semibold text-[#134E48] dark:text-emerald-300">
                                {e.origen_id} —[{e.relacion}]→ {e.destino_id}
                              </span>
                              <span>Efecto: {e.fecha_efecto}</span>
                            </div>
                            <p className="text-[#374246] dark:text-zinc-300">{e.resumen}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {biRes.nodos_historicos_descartados.length > 0 && (
                    <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-2 dark:border-zinc-800 dark:bg-zinc-800/70">
                      <p className="text-xs font-semibold text-[#646E73] dark:text-zinc-400">
                        03. Redacciones y criterios excluidos por filtro bitemporal ({biRes.nodos_historicos_descartados.length})
                      </p>
                      <div className="divide-y divide-[#EFECE4] dark:divide-zinc-700/60">
                        {biRes.nodos_historicos_descartados.map((d) => (
                          <div key={d.node_id} className="py-1.5 text-xs">
                            <span className="font-medium">{d.title}</span>{" "}
                            <span className="text-[#646E73] dark:text-zinc-400">· {d.motivo_exclusion}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* TAB 2: INGESTA ZERO-TRUST */}
          {tab === "zerotrust" && (
            <div className="space-y-4">
              <p className="text-xs leading-relaxed text-[#475256] dark:text-zinc-300">
                Cada documento oficial atraviesa invariantes contables algebraicos antes de tocar tu expediente. Si cuadra al céntimo, sube a <strong>confianza 1,00</strong> con coordenadas exactas de la página PDF; si hay descuadre, queda aislado en cuarentena.
              </p>

              <div className="flex flex-wrap gap-1.5">
                {(
                  [
                    ["factura_luz_cnmc_qr", "QR CNMC Luz"],
                    ["nomina", "Nómina"],
                    ["certificado_retenciones_aeat", "Certificado AEAT"],
                    ["fein_hipotecaria", "FEIN Hipoteca"],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => {
                      setDocTipo(key);
                      setZtRes(null);
                      setZtError(null);
                    }}
                    className={`rounded-lg px-3 py-1.5 text-xs font-semibold whitespace-nowrap shrink-0 transition-colors ${
                      docTipo === key
                        ? "bg-[#134E48] text-white"
                        : "border border-[#D8D4C7] bg-white text-[#475256] hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>

              {docTipo === "factura_luz_cnmc_qr" && (
                <label className="block text-xs font-medium">
                  URL del código QR regulado de la factura eléctrica (Resolución CNMC 28/04/2021)
                  <textarea
                    rows={3}
                    value={qrUrl}
                    onChange={(e) => setQrUrl(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white p-2.5 font-mono text-xs dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
              )}

              {docTipo === "nomina" && (
                <div className="space-y-3">
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        setNomDevengado("3150.00");
                        setNomSs("203.81");
                        setNomIrpf("535.50");
                        setNomLiquido("2410.69");
                      }}
                      className="rounded-lg border border-[#D8D4C7] bg-white px-2.5 py-1 text-xs font-medium whitespace-nowrap shrink-0 hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-800"
                    >
                      Cargar nómina cuadrada (±0,00 €)
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setNomDevengado("3150.00");
                        setNomSs("203.81");
                        setNomIrpf("535.50");
                        setNomLiquido("2425.00");
                      }}
                      className="rounded-lg border border-[#D8D4C7] bg-white px-2.5 py-1 text-xs font-medium whitespace-nowrap shrink-0 hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-800"
                    >
                      Simular OCR corrupto (+14,31 € descuadre)
                    </button>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <label className="block text-xs font-medium">
                      Total devengado mensual (€)
                      <input
                        type="number"
                        step="0.01"
                        value={nomDevengado}
                        onChange={(e) => setNomDevengado(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Cotización SS trabajador (€)
                      <input
                        type="number"
                        step="0.01"
                        value={nomSs}
                        onChange={(e) => setNomSs(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Retención IRPF nómina (€)
                      <input
                        type="number"
                        step="0.01"
                        value={nomIrpf}
                        onChange={(e) => setNomIrpf(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Líquido total a percibir (€)
                      <input
                        type="number"
                        step="0.01"
                        value={nomLiquido}
                        onChange={(e) => setNomLiquido(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                  </div>
                </div>
              )}

              {docTipo === "certificado_retenciones_aeat" && (
                <div className="grid grid-cols-2 gap-3">
                  <label className="block text-xs font-medium">
                    Íntegro anual satisfecho (€)
                    <input
                      type="number"
                      step="0.01"
                      value={certIntegro}
                      onChange={(e) => setCertIntegro(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                    />
                  </label>
                  <label className="block text-xs font-medium">
                    Gastos Seguridad Social (€)
                    <input
                      type="number"
                      step="0.01"
                      value={certSs}
                      onChange={(e) => setCertSs(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                    />
                  </label>
                  <label className="block text-xs font-medium">
                    Tipo retención aplicado (%)
                    <input
                      type="number"
                      step="0.01"
                      value={certTipo}
                      onChange={(e) => setCertTipo(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                    />
                  </label>
                  <label className="block text-xs font-medium">
                    Retenciones practicadas (€)
                    <input
                      type="number"
                      step="0.01"
                      value={certRetenido}
                      onChange={(e) => setCertRetenido(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                    />
                  </label>
                </div>
              )}

              {docTipo === "fein_hipotecaria" && (
                <div className="grid grid-cols-2 gap-3">
                  <label className="block text-xs font-medium">
                    Capital préstamo (€)
                    <input
                      type="number"
                      value={feinCap}
                      onChange={(e) => setFeinCap(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                    />
                  </label>
                  <label className="block text-xs font-medium">
                    TIN nominal anual (%)
                    <input
                      type="number"
                      step="0.01"
                      value={feinTin}
                      onChange={(e) => setFeinTin(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                    />
                  </label>
                  <label className="block text-xs font-medium">
                    Plazo total (meses)
                    <input
                      type="number"
                      value={feinMeses}
                      onChange={(e) => setFeinMeses(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                    />
                  </label>
                  <label className="block text-xs font-medium">
                    Cuota mensual en FEIN (€)
                    <input
                      type="number"
                      step="0.01"
                      value={feinCuota}
                      onChange={(e) => setFeinCuota(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                    />
                  </label>
                  <label className="col-span-2 block text-xs font-medium">
                    Fecha de escritura / compra vivienda
                    <input
                      type="date"
                      value={feinFecha}
                      onChange={(e) => setFeinFecha(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                    />
                  </label>
                </div>
              )}

              <button
                type="button"
                onClick={() => void runZeroTrustIngestion()}
                disabled={ztLoading}
                className="w-full rounded-xl bg-[#134E48] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#0F3F3A] disabled:opacity-60 whitespace-nowrap"
              >
                {ztLoading ? "Verificando invariantes algebraicos…" : "Verificar e ingerir en expediente"}
              </button>

              {ztError && (
                <div className="rounded-xl border border-red-300 bg-red-50 p-3 text-xs text-red-800 dark:border-red-900 dark:bg-red-950/50 dark:text-red-200">
                  {ztError}
                </div>
              )}

              {ztRes && (
                <div className="space-y-4">
                  <div
                    className={`rounded-xl border p-4 space-y-1.5 ${
                      ztRes.cuadre_algebraico_exacto
                        ? "border-[#B8D9C8] bg-[#E8F3ED] dark:border-emerald-900 dark:bg-emerald-950/40"
                        : "border-red-300 bg-red-50 dark:border-red-900 dark:bg-red-950/40"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 text-xs font-bold">
                        {ztRes.cuadre_algebraico_exacto ? (
                          <CheckCircle2 className="h-4 w-4 text-[#135D3A] dark:text-emerald-300" />
                        ) : (
                          <ShieldAlert className="h-4 w-4 text-red-700 dark:text-red-300" />
                        )}
                        {ztRes.cuadre_algebraico_exacto
                          ? "Cuadre contable exacto · Promocionado al Gemelo Digital"
                          : "Descuadre detectado · Retenido en cuarentena"}
                      </span>
                      <span className="font-mono text-xs font-bold tabular-nums">
                        Confianza: {ztRes.confianza_asignada.toFixed(2)}
                      </span>
                    </div>
                    {ztRes.diagnostico_tarifario_o_contable.map((d, idx) => (
                      <p key={idx} className="text-xs leading-relaxed">
                        {d}
                      </p>
                    ))}
                  </div>

                  <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-2 dark:border-zinc-800 dark:bg-zinc-800/70">
                    <p className="text-xs font-semibold text-[#475256] dark:text-zinc-300">
                      Invariantes algebraicos comprobados
                    </p>
                    {ztRes.invariantes.map((inv) => (
                      <div key={inv.id} className="border-t border-[#EFECE4] pt-2 text-xs space-y-1 dark:border-zinc-700/60">
                        <p className="font-mono text-[11px]">{inv.formula}</p>
                        <div className="flex flex-wrap gap-4 text-[11px] text-[#646E73] tabular-nums dark:text-zinc-400">
                          <span>Esperado: {inv.esperado}</span>
                          <span>Observado: {inv.observado}</span>
                          <span>Descuadre: {inv.descuadre_euros} €</span>
                        </div>
                      </div>
                    ))}
                  </div>

                  <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-2.5 dark:border-zinc-800 dark:bg-zinc-800/70">
                    <p className="text-xs font-semibold text-[#475256] dark:text-zinc-300">
                      Hechos extraídos y coordenadas de anclaje visual PDF (0..1000)
                    </p>
                    <div className="divide-y divide-[#EFECE4] dark:divide-zinc-700/60">
                      {ztRes.hechos_extraidos.map((h) => (
                        <div key={h.clave_hecho} className="flex items-center justify-between gap-3 py-2 text-xs">
                          <div className="space-y-0.5">
                            <p className="font-semibold">{h.etiqueta}</p>
                            <p className="font-mono text-[11px] text-[#646E73] tabular-nums dark:text-zinc-400">
                              Pág. {h.anclaje_pdf.pagina} · BBox [{h.anclaje_pdf.bbox.join(", ")}] · "{h.anclaje_pdf.texto_anclado}"
                            </p>
                          </div>
                          <div className="text-right shrink-0 tabular-nums">
                            <p className="font-mono font-bold text-[#134E48] dark:text-emerald-300">
                              {String(h.valor)}
                            </p>
                            <p className="text-[11px] text-[#646E73] dark:text-zinc-400">
                              {h.estado === "promocionado_gemelo" ? "En expediente" : "Cuarentena"}
                            </p>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 3: DRY-RUN AEAT & RENTA WEB */}
          {tab === "dryrun" && (
            <div className="space-y-4">
              <p className="text-xs leading-relaxed text-[#475256] dark:text-zinc-300">
                Compara casilla a casilla el Borrador de la AEAT frente al cálculo verificado de Cerebro, exporta el registro oficial BOE importable en Renta WEB / Sede AEAT y sella la acción con firma <strong>Ed25519 + SHA-256</strong> antes de pasar a tu visto bueno.
              </p>

              <div className="flex flex-wrap gap-1.5">
                {(
                  [
                    ["100", "Modelo 100 (Renta WEB)"],
                    ["130", "Modelo 130 (IRPF Autónomo)"],
                    ["303", "Modelo 303 (IVA)"],
                    ["redsara", "Rectificación RedSARA (STS)"],
                  ] as const
                ).map(([mod, label]) => (
                  <button
                    key={mod}
                    type="button"
                    onClick={() => {
                      setDryModelo(mod);
                      void runDryRun(mod);
                    }}
                    className={`rounded-lg px-3 py-1.5 text-xs font-semibold whitespace-nowrap shrink-0 transition-colors ${
                      dryModelo === mod
                        ? "bg-[#134E48] text-white"
                        : "border border-[#D8D4C7] bg-white text-[#475256] hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>

              <div className="grid grid-cols-2 gap-3">
                <label className="block text-xs font-medium">
                  NIF del declarante
                  <input
                    type="text"
                    value={dryNif}
                    onChange={(e) => setDryNif(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 font-mono text-sm uppercase dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
                <label className="block text-xs font-medium">
                  Trimestre (Modelos 130 / 303)
                  <select
                    value={dryTrimestre}
                    onChange={(e) => setDryTrimestre(Number(e.target.value))}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                  >
                    <option value={1}>1T</option>
                    <option value={2}>2T</option>
                    <option value={3}>3T</option>
                    <option value={4}>4T</option>
                  </select>
                </label>
              </div>

              <button
                type="button"
                onClick={() => void runDryRun()}
                disabled={dryLoading}
                className="w-full rounded-xl bg-[#134E48] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#0F3F3A] disabled:opacity-60 whitespace-nowrap"
              >
                {dryLoading ? "Generando fichero BOE y sellando Ed25519…" : "Generar Dry-Run y enviar a visto bueno"}
              </button>

              {dryRes && (
                <div className="space-y-4">
                  <div className="grid grid-cols-3 gap-3 rounded-xl border border-[#B8D9C8] bg-[#E8F3ED] p-4 tabular-nums dark:border-emerald-900 dark:bg-emerald-950/40">
                    <div>
                      <p className="text-[11px] text-[#374843] dark:text-zinc-400">Borrador AEAT</p>
                      <p className="mt-0.5 font-mono text-sm font-bold">{formatEur(dryRes.resultado_borrador_aeat)}</p>
                    </div>
                    <div>
                      <p className="text-[11px] text-[#374843] dark:text-zinc-400">Cálculo Cerebro</p>
                      <p className="mt-0.5 font-mono text-sm font-bold text-[#134E48] dark:text-emerald-300">
                        {formatEur(dryRes.resultado_cerebro)}
                      </p>
                    </div>
                    <div>
                      <p className="text-[11px] text-[#374843] dark:text-zinc-400">Mejora detectada</p>
                      <p className="mt-0.5 font-mono text-sm font-bold text-[#135D3A] dark:text-emerald-300">
                        +{formatEur(dryRes.ahorro_neto_detectado)}
                      </p>
                    </div>
                  </div>

                  <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-2.5 dark:border-zinc-800 dark:bg-zinc-800/70">
                    <p className="text-xs font-semibold text-[#475256] dark:text-zinc-300">
                       Auditoría casilla a casilla (Borrador AEAT frente a Cerebro)
                    </p>
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs tabular-nums">
                        <thead>
                          <tr className="border-b border-[#EFECE4] text-[11px] text-[#646E73] dark:border-zinc-700 dark:text-zinc-400">
                            <th className="py-1.5 pr-2">Casilla</th>
                            <th className="py-1.5 pr-2">Concepto</th>
                            <th className="py-1.5 pr-2 text-right">AEAT</th>
                            <th className="py-1.5 pr-2 text-right">Cerebro</th>
                            <th className="py-1.5 text-right">Diferencia</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#EFECE4] dark:divide-zinc-700/60">
                          {dryRes.diferencias_casillas.map((d) => (
                            <tr key={d.casilla}>
                              <td className="py-2 pr-2 font-mono font-bold text-[#134E48] dark:text-emerald-300">
                                {d.casilla}
                              </td>
                              <td className="py-2 pr-2">
                                <div className="font-medium">{d.concepto}</div>
                                <div className="text-[11px] text-[#646E73] dark:text-zinc-400">
                                  {d.causa_detectada} · {d.referencia_boe}
                                </div>
                              </td>
                              <td className="py-2 pr-2 text-right font-mono">{formatEur(d.borrador_aeat)}</td>
                              <td className="py-2 pr-2 text-right font-mono font-semibold">{formatEur(d.calculo_cerebro)}</td>
                              <td className="py-2 text-right font-mono font-bold text-[#135D3A] dark:text-emerald-300">
                                {formatEur(d.delta_euros)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>

                  <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-2 dark:border-zinc-800 dark:bg-zinc-800/70">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="font-semibold">
                        Sello Criptográfico {dryRes.sello_criptografico.algoritmo} ·{" "}
                        {dryRes.firma_verificada ? "Firma verificada" : "Firma inválida"}
                      </span>
                      <span className="font-mono text-[11px] text-[#646E73] dark:text-zinc-400">
                        SHA-256: {dryRes.sello_criptografico.payload_sha256.slice(0, 20)}…
                      </span>
                    </div>
                    <pre className="max-h-28 overflow-x-auto rounded-lg bg-[#F6F4EE] p-2.5 font-mono text-[11px] text-[#374246] dark:bg-zinc-950 dark:text-zinc-300">
                      {dryRes.contenido_fichero_boe}
                    </pre>
                    <div className="flex flex-wrap gap-2 pt-1">
                      <button
                        type="button"
                        onClick={() => downloadBoeFile(dryRes)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-[#D8D4C7] bg-white px-3 py-1.5 text-xs font-semibold whitespace-nowrap shrink-0 hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-800"
                      >
                        <Download className="h-3.5 w-3.5" />
                        Descargar {dryRes.nombre_fichero_oficial}
                      </button>
                      <button
                        type="button"
                        onClick={onOpenCommitGate}
                        className="rounded-lg bg-[#134E48] px-3 py-1.5 text-xs font-semibold text-white whitespace-nowrap shrink-0 hover:bg-[#0F3F3A]"
                      >
                        Revisar acción en CommitGate
                      </button>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 4: SUITE INSPECTOR DE HACIENDA (320 CASOS) */}
          {tab === "inspector" && (
            <div className="space-y-4">
              <div className="flex items-center justify-between gap-3">
                <p className="text-xs leading-relaxed text-[#475256] dark:text-zinc-300">
                  Banco continuo de 320 supuestos reales de inspección tributaria y seguridad social evaluados contra las calculadoras deterministas, el grafo bitemporal y el verificador neuro-simbólico.
                </p>
                <button
                  type="button"
                  onClick={() => void runInspectorSuite()}
                  disabled={inspLoading}
                  className="rounded-xl bg-[#134E48] px-3.5 py-2 text-xs font-semibold text-white whitespace-nowrap shrink-0 hover:bg-[#0F3F3A] disabled:opacity-60"
                >
                  {inspLoading ? "Ejecutando…" : "Reejecutar 320 casos"}
                </button>
              </div>

              {inspRes && (
                <>
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 tabular-nums">
                    <div className="rounded-xl border border-[#DFDCD2] bg-white p-3.5 dark:border-zinc-800 dark:bg-zinc-800/70">
                      <p className="text-[11px] text-[#646E73] dark:text-zinc-400">Exactitud al céntimo</p>
                      <p className="mt-1 font-mono text-lg font-bold text-[#135D3A] dark:text-emerald-300">
                        {inspRes.metricas_globales.exactitud_aritmetica_centimo_pct.toFixed(2)} %
                      </p>
                      <p className="text-[11px] text-[#646E73] dark:text-zinc-400">
                        {inspRes.casos_superados}/{inspRes.total_casos} casos
                      </p>
                    </div>
                    <div className="rounded-xl border border-[#DFDCD2] bg-white p-3.5 dark:border-zinc-800 dark:bg-zinc-800/70">
                      <p className="text-[11px] text-[#646E73] dark:text-zinc-400">Recall@5 bitemporal</p>
                      <p className="mt-1 font-mono text-lg font-bold text-[#134E48] dark:text-emerald-300">
                        {inspRes.metricas_globales.recall_at_5_bitemporal_pct.toFixed(2)} %
                      </p>
                      <p className="text-[11px] text-[#646E73] dark:text-zinc-400">BOE + STS</p>
                    </div>
                    <div className="rounded-xl border border-[#DFDCD2] bg-white p-3.5 dark:border-zinc-800 dark:bg-zinc-800/70">
                      <p className="text-[11px] text-[#646E73] dark:text-zinc-400">Alucinación de citas</p>
                      <p className="mt-1 font-mono text-lg font-bold text-[#135D3A] dark:text-emerald-300">
                        {inspRes.metricas_globales.tasa_alucinacion_citas_pct.toFixed(2)} %
                      </p>
                      <p className="text-[11px] text-[#646E73] dark:text-zinc-400">0 toleradas</p>
                    </div>
                    <div className="rounded-xl border border-[#DFDCD2] bg-white p-3.5 dark:border-zinc-800 dark:bg-zinc-800/70">
                      <p className="text-[11px] text-[#646E73] dark:text-zinc-400">Trampas fiscales</p>
                      <p className="mt-1 font-mono text-lg font-bold text-[#134E48] dark:text-emerald-300">
                        {inspRes.metricas_globales.deteccion_trampas_fiscales_pct.toFixed(2)} %
                      </p>
                      <p className="text-[11px] text-[#646E73] dark:text-zinc-400">{inspRes.duracion_ms} ms</p>
                    </div>
                  </div>

                  <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-2 dark:border-zinc-800 dark:bg-zinc-800/70">
                    <p className="text-xs font-semibold text-[#475256] dark:text-zinc-300">
                      Desglose por área de inspección tributaria (10 categorías × 32 supuestos)
                    </p>
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs tabular-nums">
                        <thead>
                          <tr className="border-b border-[#EFECE4] text-[11px] text-[#646E73] dark:border-zinc-700 dark:text-zinc-400">
                            <th className="py-1.5 pr-2">Categoría normativa</th>
                            <th className="py-1.5 pr-2 text-right whitespace-nowrap">Casos</th>
                            <th className="py-1.5 pr-2 text-right whitespace-nowrap">Exactitud</th>
                            <th className="py-1.5 pr-2 text-right whitespace-nowrap">Recall@5</th>
                            <th className="py-1.5 text-right whitespace-nowrap">Trampas</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#EFECE4] dark:divide-zinc-700/60">
                          {inspRes.desglose_categorias.map((cat) => (
                            <tr key={cat.categoria}>
                              <td className="py-2 pr-2 font-medium">{cat.etiqueta}</td>
                              <td className="py-2 pr-2 text-right font-mono whitespace-nowrap">{cat.casos}</td>
                              <td className="py-2 pr-2 text-right font-mono font-semibold whitespace-nowrap text-[#135D3A] dark:text-emerald-300">
                                {cat.exactitud_pct.toFixed(1)} %
                              </td>
                              <td className="py-2 pr-2 text-right font-mono whitespace-nowrap">{cat.recall_bitemporal_pct.toFixed(1)} %</td>
                              <td className="py-2 text-right font-mono whitespace-nowrap">{cat.trampas_detectadas_pct.toFixed(1)} %</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="border-t border-[#E5E1D6] px-6 py-3 text-[11px] text-[#646E73] dark:border-zinc-800 dark:text-zinc-400">
          Verificación simbólica determinista · Ningún documento con descuadre contable ni acción sin firma Ed25519 entra sin control explícito.
        </div>
      </aside>
    </div>
  );
}
