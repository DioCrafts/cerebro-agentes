import { useState } from "react";
import {
  Bell,
  Boxes,
  ClipboardList,
  ShieldCheck,
  X,
  Check,
  Trash2,
  Pencil,
  Plus,
  Calendar,
  AlertTriangle,
} from "lucide-react";
import type {
  ActiveDrawer,
  Fact,
  ModuloInfo,
  NotificationItem,
  Obligation,
  PendingAction,
  PreguntaActivaEVSI,
} from "../types.ts";

interface Props {
  drawer: ActiveDrawer;
  onClose: () => void;
  notifications: NotificationItem[];
  onMarkRead: (id: string) => void;
  onDismissNotification: (id: string) => void;
  onAskAdvisor: (q: string) => void;
  onSwitchDrawer: (d: ActiveDrawer) => void;
  modulos: ModuloInfo[];
  onToggleModulo: (clave: string) => void;
  pendingActions: PendingAction[];
  onResolveAction: (id: string, decision: "confirmar" | "rechazar") => void;
  facts: Fact[];
  ejercicioFiscal: string;
  preguntasEvsi: PreguntaActivaEVSI[];
  variablesSuprimidasEvsi: string[];
  onDismissEvsi: (clave: string) => void;
  obligations: Obligation[];
  vencimientos: Array<{ id: string; modelo: string; titulo: string; fecha: string; dias_restantes: number; referencia: string }>;
  onSaveFact: (name: string, value: string) => void;
  onDeleteFact: (name: string) => void;
}

const FACT_LABELS: Record<string, string> = {
  comunidad_autonoma: "Comunidad autónoma",
  estado_civil: "Estado civil",
  rendimiento_trabajo_bruto: "Salario bruto anual",
  retenciones: "IRPF retenido anual",
  cotizaciones_ss: "Cotizaciones Seguridad Social",
  rendimiento_capital_mobiliario: "Intereses y dividendos",
  hipoteca_capital_pendiente: "Capital pendiente hipoteca",
  hipoteca_tin: "Tipo de interés hipoteca (TIN %)",
  vivienda_habitual_pre2013: "Vivienda habitual pre-2013 (DT 18.ª)",
  conyuge_rendimiento_trabajo: "Salario bruto anual cónyuge",
  plan_empleo_empresa_max: "Tope plan de empleo empresa",
  potencia_contratada_kw: "Potencia eléctrica contratada (kW)",
  luz_cups: "CUPS suministro eléctrico",
  luz_consumo_mensual_kwh: "Consumo eléctrico mensual (kWh)",
  luz_importe_ultima_factura: "Importe última factura luz",
  descendientes: "Descendientes a cargo",
};

function formatFactValue(name: string, value: string | number | boolean): string {
  if (typeof value === "boolean") {
    return value ? "Sí" : "No";
  }
  if (typeof value === "number") {
    if (name.includes("tin")) return `${value.toLocaleString("es-ES")} %`;
    if (name.includes("kw") && !name.includes("kwh")) return `${value.toLocaleString("es-ES")} kW`;
    if (name.includes("kwh")) return `${value.toLocaleString("es-ES")} kWh`;
    if (name === "descendientes") return String(value);
    return `${value.toLocaleString("es-ES")} €`;
  }
  if (typeof value === "string" && value.length > 0 && !name.includes("cups")) {
    return value.charAt(0).toUpperCase() + value.slice(1);
  }
  return String(value);
}

export function ManagementDrawers({
  drawer,
  onClose,
  notifications,
  onMarkRead,
  onDismissNotification,
  onAskAdvisor,
  onSwitchDrawer,
  modulos,
  onToggleModulo,
  pendingActions,
  onResolveAction,
  facts,
  ejercicioFiscal,
  preguntasEvsi,
  variablesSuprimidasEvsi,
  onDismissEvsi,
  obligations,
  vencimientos,
  onSaveFact,
  onDeleteFact,
}: Props) {
  const [editingFact, setEditingFact] = useState<string | null>(null);
  const [editValue, setEditValue] = useState("");
  const [newFactKey, setNewFactKey] = useState("descendientes");
  const [newFactVal, setNewFactVal] = useState("");

  if (drawer !== "avisos" && drawer !== "modulos" && drawer !== "expediente" && drawer !== "privacidad") {
    return null;
  }

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/35 backdrop-blur-[1px]">
      <aside
        role="dialog"
        aria-modal="true"
        className="flex h-full w-full max-w-lg flex-col border-l border-[#DFDCD2] bg-[#F7F5EF] text-[#1A2024] shadow-2xl dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
      >
        {/* Header */}
        <div className="flex items-start justify-between border-b border-[#E5E1D6] px-6 py-4 dark:border-zinc-800">
          <div>
            <div className="flex items-center gap-2">
              {drawer === "avisos" && <Bell className="h-5 w-5 text-[#134E48] dark:text-emerald-400" />}
              {drawer === "modulos" && <Boxes className="h-5 w-5 text-[#134E48] dark:text-emerald-400" />}
              {drawer === "expediente" && <ClipboardList className="h-5 w-5 text-[#134E48] dark:text-emerald-400" />}
              {drawer === "privacidad" && <ShieldCheck className="h-5 w-5 text-[#134E48] dark:text-emerald-400" />}
              <h2 className="font-serif text-lg font-bold tracking-tight">
                {drawer === "avisos" && "Avisos de tu asesor"}
                {drawer === "modulos" && "Módulos"}
                {drawer === "expediente" && "Tu expediente"}
                {drawer === "privacidad" && "Privacidad y arquitectura"}
              </h2>
            </div>
            <p className="mt-0.5 text-xs text-[#646E73] dark:text-zinc-400">
              {drawer === "avisos" && "Plazos, plan de fin de año, cambios que te afectan y avisos de tus módulos"}
              {drawer === "modulos" && "Lo que tu asistente puede llevarte además de los impuestos"}
              {drawer === "expediente" && "Lo que sé de ti en tu cuenta para no volver a preguntártelo"}
              {drawer === "privacidad" && "Control de procedencia, aislamiento CaMeL y verificación por afirmación"}
            </p>
          </div>
          <button
            onClick={onClose}
            aria-label="Cerrar panel"
            className="rounded-lg p-1.5 text-[#646E73] hover:bg-black/5 dark:text-zinc-400 dark:hover:bg-white/10"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-6 py-5 space-y-5">
          {/* AVISOS DE TU ASESOR */}
          {drawer === "avisos" && (
            <>
              {notifications.length === 0 ? (
                <div className="rounded-xl border border-[#DFDCD2] bg-white p-6 text-center text-xs text-[#646E73] dark:border-zinc-800 dark:bg-zinc-800/60">
                  No tienes avisos pendientes en este momento.
                </div>
              ) : (
                <div className="space-y-3.5">
                  {notifications.map((n) => (
                    <div
                      key={n.id}
                      className={`rounded-xl border bg-white p-4 space-y-2.5 dark:bg-zinc-800/80 ${
                        n.severity === "urgente"
                          ? "border-red-300 dark:border-red-900/70"
                          : !n.read_at
                          ? "border-[#9BC5B4] dark:border-emerald-800"
                          : "border-[#DFDCD2] dark:border-zinc-800"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2 text-[11px]">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold uppercase tracking-wider text-[#646E73] dark:text-zinc-400">
                            {n.modulo}
                          </span>
                          {n.severity === "urgente" && (
                            <span className="rounded-full bg-red-100 px-2 py-0.5 font-semibold text-red-800 dark:bg-red-950 dark:text-red-300">
                              Urgente
                            </span>
                          )}
                          {!n.read_at && (
                            <span className="rounded-full bg-[#134E48] px-2 py-0.5 font-semibold text-white">
                              Nuevo
                            </span>
                          )}
                        </div>
                      </div>
                      <h3 className="text-sm font-bold leading-snug">{n.title}</h3>
                      <div className="flex flex-wrap gap-1.5">
                        {n.amount && (
                          <span className="rounded-md bg-[#E8F3ED] px-2 py-0.5 text-[11px] font-semibold text-[#135D3A] dark:bg-emerald-950 dark:text-emerald-300">
                            hasta −{Number(n.amount).toLocaleString("es-ES")} € (estimado)
                          </span>
                        )}
                        {n.due_date && (
                          <span className="rounded-md bg-[#EFECE4] px-2 py-0.5 text-[11px] font-medium text-[#475256] dark:bg-zinc-700 dark:text-zinc-200">
                            vence {n.due_date}
                          </span>
                        )}
                      </div>
                      <p className="text-xs leading-relaxed text-[#374246] dark:text-zinc-300">{n.body}</p>
                      <p className="text-[11px] text-[#646E73] dark:text-zinc-400">{n.sources.join(" · ")}</p>
                      <div className="flex flex-wrap gap-2 pt-1">
                        <button
                          onClick={() => {
                            if (n.id === "avi_2") {
                              onSwitchDrawer("optimizador");
                            } else if (n.id === "avi_1") {
                              onSwitchDrawer("autonomos");
                            } else {
                              onClose();
                              onAskAdvisor(`Explícame en detalle este aviso y qué debo hacer: "${n.title}"`);
                            }
                          }}
                          className="rounded-lg border border-[#D8D4C7] bg-[#F7F5EF] px-2.5 py-1 text-xs font-semibold hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-700"
                        >
                          {n.id === "avi_2" ? "Abrir optimizador" : n.id === "avi_1" ? "Revisar Modelo 130" : "Preguntar al asesor"}
                        </button>
                        {!n.read_at && (
                          <button
                            onClick={() => onMarkRead(n.id)}
                            className="inline-flex items-center gap-1 rounded-lg border border-[#D8D4C7] px-2.5 py-1 text-xs hover:bg-black/5 dark:border-zinc-700"
                          >
                            <Check className="h-3.5 w-3.5" />
                            Marcar como leído
                          </button>
                        )}
                        <button
                          onClick={() => onDismissNotification(n.id)}
                          className="rounded-lg border border-[#D8D4C7] px-2.5 py-1 text-xs text-[#646E73] hover:bg-black/5 dark:border-zinc-700 dark:text-zinc-400"
                        >
                          Ya lo hice
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}

          {/* MÓDULOS Y ACCIONES PENDIENTES */}
          {drawer === "modulos" && (
            <>
              {pendingActions.length > 0 && (
                <div className="rounded-xl border border-amber-300 bg-amber-50/90 p-4 space-y-2.5 dark:border-amber-800 dark:bg-amber-950/40">
                  <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-amber-900 dark:text-amber-300">
                    <AlertTriangle className="h-4 w-4" />
                    Esperan tu visto bueno ({pendingActions.length})
                  </div>
                  {pendingActions.map((acc) => (
                    <div
                      key={acc.id}
                      className="rounded-lg border border-amber-200 bg-white p-3 space-y-2 dark:border-amber-900/60 dark:bg-zinc-900"
                    >
                      <p className="text-xs font-semibold">{acc.resumen}</p>
                      <p className="text-[11px] text-[#646E73] dark:text-zinc-400">
                        Módulo: <strong>{acc.modulo}</strong> · Herramienta: <code>{acc.herramienta}</code>
                      </p>
                      {acc.sello_criptografico && (
                        <p className="font-mono text-[10.5px] text-[#134E48] dark:text-emerald-300">
                          CommitGate {acc.sello_criptografico.algoritmo} · SHA-256:{" "}
                          {acc.sello_criptografico.payload_sha256.slice(0, 20)}…
                        </p>
                      )}
                      <div className="flex gap-2">
                        <button
                          onClick={() => onResolveAction(acc.id, "confirmar")}
                          className="rounded-lg bg-[#134E48] px-3 py-1 text-xs font-semibold text-white hover:bg-[#0F3F3A] whitespace-nowrap shrink-0"
                        >
                          Confirmar acción
                        </button>
                        <button
                          onClick={() => onResolveAction(acc.id, "rechazar")}
                          className="rounded-lg border border-[#D8D4C7] px-3 py-1 text-xs font-medium hover:bg-black/5 dark:border-zinc-700 whitespace-nowrap shrink-0"
                        >
                          Descartar
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              <div className="space-y-3">
                {modulos.map((m) => (
                  <div
                    key={m.clave}
                    className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-2 dark:border-zinc-800 dark:bg-zinc-800/70"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <h3 className="text-sm font-bold">{m.nombre}</h3>
                        <p className="mt-0.5 text-xs text-[#646E73] dark:text-zinc-400">{m.descripcion}</p>
                      </div>
                      <button
                        disabled={m.obligatorio}
                        onClick={() => onToggleModulo(m.clave)}
                        className={`shrink-0 rounded-full px-3 py-1 text-xs font-semibold transition ${
                          m.activo
                            ? "bg-[#E8F3ED] text-[#135D3A] dark:bg-emerald-950 dark:text-emerald-300"
                            : "bg-[#EFECE4] text-[#646E73] dark:bg-zinc-700 dark:text-zinc-300"
                        } ${m.obligatorio ? "cursor-default opacity-80" : "hover:opacity-90"}`}
                      >
                        {m.obligatorio ? "Fijo" : m.activo ? "Activo" : "Apagado"}
                      </button>
                    </div>
                    {m.fuentes.length > 0 && (
                      <p className="text-[11px] text-[#646E73] dark:text-zinc-400">
                        Fuente oficial: {m.fuentes.map((f) => f.descripcion).join(", ")}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </>
          )}

          {/* TU EXPEDIENTE (GemeloDigital Probabilístico + EVSI) */}
          {drawer === "expediente" && (
            <>
              {/* Active EVSI Questions */}
              {preguntasEvsi.length > 0 && (
                <div className="space-y-2.5">
                  <div className="flex items-baseline justify-between gap-2">
                    <p className="text-xs font-semibold text-[#134E48] dark:text-emerald-300">
                      Adquisición Activa de Información (ordenadas por valor en €)
                    </p>
                  </div>
                  {preguntasEvsi.map((q) => (
                    <div
                      key={q.clave_hecho}
                      className="rounded-xl border border-[#B8D9C8] bg-[#E8F3ED]/80 p-3.5 space-y-2 tabular-nums dark:border-emerald-900 dark:bg-emerald-950/35"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <p className="text-xs font-semibold leading-snug">{q.pregunta_formulada}</p>
                        <button
                          type="button"
                          onClick={() => onDismissEvsi(q.clave_hecho)}
                          className="text-[11px] text-[#646E73] hover:underline whitespace-nowrap shrink-0 dark:text-zinc-400"
                        >
                          Omitir
                        </button>
                      </div>
                      <p className="text-[11px] text-[#374843] dark:text-zinc-300">
                        EVSI: <strong className="font-mono">{Number(q.evsi_euros).toLocaleString("es-ES", { minimumFractionDigits: 2 })} €</strong> · Impacto máx.:{" "}
                        <strong className="font-mono">{Number(q.impacto_maximo_euros).toLocaleString("es-ES", { minimumFractionDigits: 2 })} €</strong> · {q.fundamento_normativo}
                      </p>
                      <div className="flex flex-wrap gap-1.5 pt-0.5">
                        {q.ramas_evaluadas.map((r) => (
                          <button
                            key={String(r.valor)}
                            type="button"
                            onClick={() => onSaveFact(q.clave_hecho, String(r.valor))}
                            className="rounded-lg border border-[#9DC8B5] bg-white px-2.5 py-1 text-xs font-medium whitespace-nowrap shrink-0 hover:bg-[#EFECE4] dark:border-emerald-800 dark:bg-zinc-900"
                          >
                            {r.etiqueta}
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                  {variablesSuprimidasEvsi.length > 0 && (
                    <p className="text-[11px] text-[#646E73] dark:text-zinc-400">
                      Preguntas silenciadas automáticamente por impacto 0,00 €: {variablesSuprimidasEvsi.join(", ")}.
                    </p>
                  )}
                </div>
              )}

              <div>
                <p className="mb-2 text-xs font-semibold text-[#646E73] dark:text-zinc-400">Tus datos verificados</p>
                <div className="divide-y divide-[#EFECE4] rounded-xl border border-[#DFDCD2] bg-white tabular-nums dark:divide-zinc-700/60 dark:border-zinc-800 dark:bg-zinc-800/70">
                  <div className="flex items-center justify-between px-4 py-3">
                    <div>
                      <p className="text-[11px] text-[#646E73] dark:text-zinc-400">Ejercicio fiscal</p>
                      <p className="text-sm font-semibold">{ejercicioFiscal}</p>
                    </div>
                  </div>
                  {facts.map((f) => (
                    <div key={f.name} className="flex items-center justify-between gap-2 px-4 py-3">
                      {editingFact === f.name ? (
                        <div className="flex w-full items-center gap-2">
                          <input
                            type="text"
                            value={editValue}
                            onChange={(e) => setEditValue(e.target.value)}
                            className="flex-1 rounded-lg border border-[#134E48] bg-[#F7F5EF] px-2.5 py-1 text-sm dark:bg-zinc-900"
                          />
                          <button
                            onClick={() => {
                              onSaveFact(f.name, editValue);
                              setEditingFact(null);
                            }}
                            className="rounded-lg bg-[#134E48] px-2.5 py-1 text-xs font-semibold text-white whitespace-nowrap shrink-0"
                          >
                            Guardar
                          </button>
                        </div>
                      ) : (
                        <>
                          <div className="min-w-0">
                            <p className="text-[11px] text-[#646E73] dark:text-zinc-400">
                              {FACT_LABELS[f.name] || f.name} · Confianza {f.confidence.toFixed(2)}
                            </p>
                            <p className="text-sm font-semibold">{formatFactValue(f.name, f.value)}</p>
                            {f.anclaje_pdf && (
                              <p className="font-mono text-[10.5px] text-[#134E48] dark:text-emerald-300">
                                Zero-Trust PDF Pág. {f.anclaje_pdf.pagina} · BBox [{f.anclaje_pdf.bbox.join(", ")}]
                              </p>
                            )}
                          </div>
                          <div className="flex items-center gap-1 shrink-0">
                            <button
                              onClick={() => {
                                setEditingFact(f.name);
                                setEditValue(String(f.value));
                              }}
                              aria-label={`Editar ${f.name}`}
                              className="rounded-md p-1.5 text-[#646E73] hover:bg-black/5 dark:text-zinc-400"
                            >
                              <Pencil className="h-3.5 w-3.5" />
                            </button>
                            <button
                              onClick={() => onDeleteFact(f.name)}
                              aria-label={`Borrar ${f.name}`}
                              className="rounded-md p-1.5 text-[#646E73] hover:bg-red-50 hover:text-red-700 dark:text-zinc-400"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </>
                      )}
                    </div>
                  ))}
                </div>

                {/* Add fact */}
                <div className="mt-3 flex gap-2">
                  <select
                    value={newFactKey}
                    onChange={(e) => setNewFactKey(e.target.value)}
                    className="rounded-lg border border-[#D8D4C7] bg-white px-2.5 py-1.5 text-xs dark:border-zinc-700 dark:bg-zinc-800"
                  >
                    <option value="descendientes">Descendientes</option>
                    <option value="alquiler_vivienda_anual">Alquiler anual (€)</option>
                    <option value="rendimiento_actividad_neto">Beneficio autónomo (€)</option>
                    <option value="fecha_caducidad_dni">Caducidad DNI</option>
                  </select>
                  <input
                    type="text"
                    placeholder="Valor…"
                    value={newFactVal}
                    onChange={(e) => setNewFactVal(e.target.value)}
                    className="flex-1 rounded-lg border border-[#D8D4C7] bg-white px-2.5 py-1.5 text-xs dark:border-zinc-700 dark:bg-zinc-800"
                  />
                  <button
                    onClick={() => {
                      if (newFactVal.trim()) {
                        onSaveFact(newFactKey, newFactVal.trim());
                        setNewFactVal("");
                      }
                    }}
                    className="inline-flex items-center gap-1 rounded-lg bg-[#134E48] px-3 py-1.5 text-xs font-semibold text-white whitespace-nowrap shrink-0"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Añadir
                  </button>
                </div>
              </div>

              {/* Próximos plazos */}
              <div>
                <p className="mb-2 text-xs font-semibold text-[#646E73] dark:text-zinc-400">
                  Próximos plazos AEAT
                </p>
                <div className="space-y-2 tabular-nums">
                  {vencimientos.map((v) => (
                    <div
                      key={v.id}
                      className="flex items-start justify-between gap-3 rounded-xl border border-[#DFDCD2] bg-white p-3.5 dark:border-zinc-800 dark:bg-zinc-800/70"
                    >
                      <div className="flex items-start gap-2.5">
                        <Calendar className="mt-0.5 h-4 w-4 shrink-0 text-[#134E48] dark:text-emerald-400" />
                        <div>
                          <p className="text-xs font-semibold">{v.titulo}</p>
                          <p className="text-[11px] text-[#646E73] dark:text-zinc-400">
                            {v.fecha} · {v.referencia}
                          </p>
                        </div>
                      </div>
                      <span className="shrink-0 font-mono text-[11px] font-semibold text-[#475256] dark:text-zinc-300">
                        {v.dias_restantes} d
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Posibles obligaciones */}
              {obligations.length > 0 && (
                <div>
                  <p className="mb-2 text-xs font-semibold text-[#646E73] dark:text-zinc-400">
                    Posibles obligaciones detectadas
                  </p>
                  <div className="space-y-2">
                    {obligations.map((ob) => (
                      <div
                        key={ob.obligation_id}
                        className="rounded-xl border border-amber-300 bg-white p-4 dark:border-amber-800 dark:bg-zinc-800/80"
                      >
                        <p className="text-xs font-bold">{ob.title}</p>
                        <p className="mt-1 text-xs text-[#475256] dark:text-zinc-300">{ob.description}</p>
                        <p className="mt-1.5 text-[11px] text-[#646E73] dark:text-zinc-400">
                          {ob.evidence_refs.map((r) => `${r.title} (${r.locator})`).join(" · ")}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}

          {/* PRIVACIDAD Y DATOS */}
          {drawer === "privacidad" && (
            <div className="space-y-4 text-xs leading-relaxed text-[#374246] dark:text-zinc-300">
              <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-2 dark:border-zinc-800 dark:bg-zinc-800/70">
                <h3 className="text-sm font-bold text-[#1A2024] dark:text-white">
                  1. Puerta de cifras determinista
                </h3>
                <p>
                  Ningún modelo de lenguaje suma por su cuenta resultados de módulos distintos ni inventa importes. Las cuotas de IRPF, Modelos 130/303 y cuadros hipotecarios provienen de calculadoras deterministas reproducibles al céntimo.
                </p>
              </div>
              <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-2 dark:border-zinc-800 dark:bg-zinc-800/70">
                <h3 className="text-sm font-bold text-[#1A2024] dark:text-white">
                  2. Verificación afirmación por afirmación
                </h3>
                <p>
                  Cada regla normativa lleva su cita explícita (<code>[F1]</code>, <code>[F2]</code>…) cotejada frente a textos consolidados del Boletín Oficial del Estado y su vigencia temporal.
                </p>
              </div>
              <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-2 dark:border-zinc-800 dark:bg-zinc-800/70">
                <h3 className="text-sm font-bold text-[#1A2024] dark:text-white">
                  3. Aislamiento CaMeL y confirmación humana
                </h3>
                <p>
                  El contenido de terceros se procesa en cuarentena sin herramientas. Ninguna acción con efectos externos se ejecuta sin tu confirmación expresa en «Módulos».
                </p>
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="border-t border-[#E5E1D6] px-6 py-3 text-[11px] text-[#646E73] dark:border-zinc-800 dark:text-zinc-400">
          {drawer === "modulos"
            ? "Cada módulo calcula con datos oficiales y sus propias fuentes. El asistente nunca suma cifras de módulos distintos sin una herramienta que modele su interacción."
            : "Los importes son estimaciones calculadas con los datos de tu expediente; contrasta decisiones relevantes con la sede oficial."}
        </div>
      </aside>
    </div>
  );
}
