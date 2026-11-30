import { useState } from "react";
import {
  Calculator,
  Briefcase,
  PiggyBank,
  Home,
  Scale,
  Sparkles,
  X,
  CheckCircle2,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import type {
  ActiveDrawer,
  CertificadoOptimalidadGlobal,
  DictamenAdversarialPortadorDePrueba,
  Fact,
  ProvenanceNode,
  ResultadoSolverHogarSMT,
} from "../types.ts";

interface Props {
  drawer: ActiveDrawer;
  onClose: () => void;
  facts: Fact[];
  comunidades: string[];
  onAskAdvisor: (prompt: string) => void;
  onInspectProvenance?: (id: string, graph: Record<string, ProvenanceNode>) => void;
}

interface Linea {
  concepto: string;
  importe: string;
  referencia: string;
  id_cifra?: string;
  casilla_aeat?: string;
}

function formatEur(val: string | number): string {
  const n = Number(val);
  if (!Number.isFinite(n)) return String(val);
  return n.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €";
}

export function CalculatorsDrawer({
  drawer,
  onClose,
  facts,
  comunidades,
  onAskAdvisor,
  onInspectProvenance,
}: Props) {
  const factMap = Object.fromEntries(facts.map((f) => [f.name, f.value]));

  // --- Simulador IRPF state ---
  const [irpfCcaa, setIrpfCcaa] = useState(String(factMap.comunidad_autonoma || "Madrid"));
  const [irpfEstado, setIrpfEstado] = useState(String(factMap.estado_civil || "casado"));
  const [irpfTributacion, setIrpfTributacion] = useState<"individual" | "conjunta">("individual");
  const [irpfBruto, setIrpfBruto] = useState(String(factMap.rendimiento_trabajo_bruto || "34000"));
  const [irpfRetenciones, setIrpfRetenciones] = useState(String(factMap.retenciones || "5480"));
  const [irpfAhorro, setIrpfAhorro] = useState(String(factMap.rendimiento_capital_mobiliario || "420"));
  const [irpfHijos, setIrpfHijos] = useState("0");
  const [irpfPlan, setIrpfPlan] = useState("0");
  const [irpfDonativos, setIrpfDonativos] = useState("0");
  const [irpfLoading, setIrpfLoading] = useState(false);
  const [irpfRes, setIrpfRes] = useState<null | {
    escenarios: Array<{
      nombre: string;
      ahorro_frente_a_base: string;
      resultado: {
        cuota_liquida: string;
        retenciones: string;
        resultado: string;
        tipo_medio_efectivo: string;
        tipo_marginal_general: string;
        lineas: Linea[];
        fuente: string;
        provenance?: Record<string, ProvenanceNode>;
      };
    }>;
  }>(null);

  // --- Autónomos state (3 tabs matching screenshot) ---
  const [autoTab, setAutoTab] = useState<"actividad" | "m130" | "m303">("actividad");
  const [actIngresos, setActIngresos] = useState("42000");
  const [actReta, setActReta] = useState("3600");
  const [actSuministros, setActSuministros] = useState("960");
  const [actAlquiler, setActAlquiler] = useState("0");
  const [actGestoria, setActGestoria] = useState("840");
  const [actAmort, setActAmort] = useState("600");
  const [actOtros, setActOtros] = useState("1200");
  const [actRes, setActRes] = useState<null | { rendimiento_neto: string; lineas: Linea[]; avisos: string[]; fuente: string }>(null);

  const [m130Trim, setM130Trim] = useState(4);
  const [m130Ing, setM130Ing] = useState("42000");
  const [m130Gas, setM130Gas] = useState("7200");
  const [m130Ret, setM130Ret] = useState("4500");
  const [m130Prev, setM130Prev] = useState("1200");
  const [m130Res, setM130Res] = useState<null | { a_ingresar: string; lineas: Linea[]; avisos: string[]; fuente: string }>(null);

  const [m303Trim, setM303Trim] = useState(4);
  const [m303B21, setM303B21] = useState("12500");
  const [m303B10, setM303B10] = useState("0");
  const [m303Sop, setM303Sop] = useState("680");
  const [m303Comp, setM303Comp] = useState("0");
  const [m303Res, setM303Res] = useState<null | {
    resultado: string;
    tipo_resultado: string;
    lineas: Linea[];
    avisos: string[];
    fuente: string;
  }>(null);

  // --- Optimizador SMT / MILP state ---
  const [optTab, setOptTab] = useState<"datos" | "plan">("datos");
  const [optPresupuesto, setOptPresupuesto] = useState("4500");
  const [optSalarioConyuge, setOptSalarioConyuge] = useState(
    String(factMap.conyuge_rendimiento_trabajo ?? "0")
  );
  const [optVivPre2013, setOptVivPre2013] = useState(Boolean(factMap.vivienda_habitual_pre2013));
  const [optPlanEmpleo, setOptPlanEmpleo] = useState(String(factMap.plan_empleo_empresa_max ?? "0"));
  const [optPerdidas49, setOptPerdidas49] = useState("0");
  const [optOtrasRentas, setOptOtrasRentas] = useState(
    String(factMap.rendimiento_capital_mobiliario ?? "420")
  );
  const [optSueldoOverride, setOptSueldoOverride] = useState("");
  const [optRes, setOptRes] = useState<ResultadoSolverHogarSMT | null>(null);

  // --- Planificar & Hipoteca state ---
  const [planImporte, setPlanImporte] = useState("12000");
  const [planLiquidez, setPlanLiquidez] = useState("8000");
  const [planColchon, setPlanColchon] = useState("9000");
  const [planRentAlt, setPlanRentAlt] = useState("2.5");
  const [planHorizonte, setPlanHorizonte] = useState("5");
  const [planRes, setPlanRes] = useState<null | {
    ganancia_neta_estimada: string;
    asignaciones: Array<{ palanca: string; importe: string; efecto: string }>;
    certificado_optimalidad?: CertificadoOptimalidadGlobal;
    supuestos: string[];
  }>(null);

  const [hipCap, setHipCap] = useState(String(factMap.hipoteca_capital_pendiente || "142000"));
  const [hipTin, setHipTin] = useState(String(factMap.hipoteca_tin || "3.35"));
  const [hipMeses, setHipMeses] = useState("240");
  const [hipExtra, setHipExtra] = useState("10000");
  const [hipRes, setHipRes] = useState<null | {
    cuota_mensual_actual: string;
    intereses_totales_actuales: string;
    reduciendo_cuota: { nueva_cuota_mensual: string; rebaja_mensual: string; ahorro_intereses: string };
    reduciendo_plazo: { cuota_mensual: string; nuevos_meses: number; meses_recortados: number; ahorro_intereses: string };
    fuente: string;
  }>(null);

  // --- Consejo Deliberativo Adversarial Portador de Prueba state ---
  const [consejoDilema, setConsejoDilema] = useState(
    "Tengo 15.000 € ahorrados: ¿me compensa amortizar mi hipoteca al 3,35 % TIN reduciendo plazo, aportar 1.500 € a un plan de pensiones en Madrid o mantener liquidez en un fondo monetario al 2,8 %?"
  );
  const [consejoModo, setConsejoModo] = useState<"simbolico" | "gemini">("simbolico");
  const [consejoInyectarFalsa, setConsejoInyectarFalsa] = useState(true);
  const [consejoLoading, setConsejoLoading] = useState(false);
  const [consejoError, setConsejoError] = useState<string | null>(null);
  const [consejoRes, setConsejoRes] = useState<DictamenAdversarialPortadorDePrueba | null>(null);

  if (
    drawer !== "simulador" &&
    drawer !== "autonomos" &&
    drawer !== "optimizador" &&
    drawer !== "planificar" &&
    drawer !== "hipoteca" &&
    drawer !== "consejo"
  ) {
    return null;
  }

  async function runIrpf() {
    setIrpfLoading(true);
    try {
      const r = await fetch("/api/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ejercicio: 2025,
          comunidad_autonoma: irpfCcaa,
          estado_civil: irpfEstado,
          tributacion: irpfTributacion,
          rendimiento_trabajo_bruto: Number(irpfBruto || 0),
          retenciones: Number(irpfRetenciones || 0),
          rendimiento_capital_mobiliario: Number(irpfAhorro || 0),
          descendientes: Number(irpfHijos || 0),
          aportacion_plan_pensiones: Number(irpfPlan || 0),
          donativos: Number(irpfDonativos || 0),
        }),
      });
      setIrpfRes(await r.json());
    } finally {
      setIrpfLoading(false);
    }
  }

  async function runActividad() {
    const r = await fetch("/api/autonomos/actividad", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ejercicio: 2025,
        ingresos_integros: Number(actIngresos || 0),
        cuota_autonomos: Number(actReta || 0),
        suministros: Number(actSuministros || 0),
        alquiler_local: Number(actAlquiler || 0),
        servicios_profesionales: Number(actGestoria || 0),
        amortizaciones: Number(actAmort || 0),
        otros_gastos: Number(actOtros || 0),
      }),
    });
    setActRes(await r.json());
  }

  async function runM130() {
    const r = await fetch("/api/autonomos/modelo-130", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ejercicio: 2025,
        trimestre: m130Trim,
        ingresos_acumulados: Number(m130Ing || 0),
        gastos_acumulados: Number(m130Gas || 0),
        retenciones_acumuladas: Number(m130Ret || 0),
        pagos_trimestres_anteriores: Number(m130Prev || 0),
      }),
    });
    setM130Res(await r.json());
  }

  async function runM303() {
    const r = await fetch("/api/autonomos/modelo-303", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ejercicio: 2025,
        trimestre: m303Trim,
        base_tipo_general: Number(m303B21 || 0),
        base_tipo_reducido: Number(m303B10 || 0),
        cuotas_soportadas_deducibles: Number(m303Sop || 0),
        cuotas_a_compensar_periodos_anteriores: Number(m303Comp || 0),
      }),
    });
    setM303Res(await r.json());
  }

  async function runOptimizador(overrides?: {
    sueldoOverride?: string;
    otrasRentas?: string;
    vivPre2013?: boolean;
  }) {
    const sueldoRaw = overrides?.sueldoOverride ?? optSueldoOverride;
    const otrasRaw = overrides?.otrasRentas ?? optOtrasRentas;
    const vivFlag = overrides?.vivPre2013 ?? optVivPre2013;
    const r = await fetch("/api/optimize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        presupuesto_maximo: Number(optPresupuesto || 0),
        conyuge_salario_bruto: Number(optSalarioConyuge || 0),
        vivienda_pre2013: vivFlag,
        plan_empleo_empresa_max: Number(optPlanEmpleo || 0),
        perdidas_pendientes_art49: Number(optPerdidas49 || 0),
        otras_rentas_no_trabajo: Number(otrasRaw || 0),
        ...(sueldoRaw.trim()
          ? { rendimiento_trabajo_bruto: Number(sueldoRaw) }
          : {}),
      }),
    });
    setOptRes(await r.json());
    setOptTab("plan");
  }

  async function runPlanificar() {
    const r = await fetch("/api/planificar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        importe_disponible: Number(planImporte || 0),
        liquidez_actual: Number(planLiquidez || 0),
        colchon_objetivo: Number(planColchon || 0),
        rentabilidad_alternativa_pct: Number(planRentAlt || 0),
        horizonte_anos: Number(planHorizonte || 5),
        capital_hipoteca: Number(hipCap || 142000),
        tin_hipoteca: Number(hipTin || 3.35),
        vivienda_pre2013: optVivPre2013,
      }),
    });
    setPlanRes(await r.json());
  }

  async function runHipoteca() {
    const r = await fetch("/api/hipoteca/simular", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        capital_pendiente: Number(hipCap || 0),
        tin_anual: Number(hipTin || 0),
        meses_restantes: Number(hipMeses || 240),
        amortizacion_anticipada: Number(hipExtra || 0),
      }),
    });
    setHipRes(await r.json());
  }

  async function runConsejo() {
    setConsejoLoading(true);
    setConsejoError(null);
    try {
      const r = await fetch("/api/consejo/deliberar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          dilema: consejoDilema,
          modo: consejoModo,
          inyectar_alegacion_sin_soporte: consejoModo === "simbolico" && consejoInyectarFalsa,
        }),
      });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail || "No se pudo completar la deliberación.");
      setConsejoRes(j);
    } catch (e: unknown) {
      setConsejoError(e instanceof Error ? e.message : "Error al deliberar.");
    } finally {
      setConsejoLoading(false);
    }
  }

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/35 backdrop-blur-[1px]">
      <aside
        role="dialog"
        aria-modal="true"
        className="flex h-full w-full max-w-xl flex-col border-l border-[#DFDCD2] bg-[#F7F5EF] text-[#1A2024] shadow-2xl dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
      >
        {/* Header */}
        <div className="flex items-start justify-between border-b border-[#E5E1D6] px-6 py-4 dark:border-zinc-800">
          <div>
            <div className="flex items-center gap-2">
              {drawer === "simulador" && <Calculator className="h-5 w-5 text-[#134E48] dark:text-emerald-400" />}
              {drawer === "autonomos" && <Briefcase className="h-5 w-5 text-[#134E48] dark:text-emerald-400" />}
              {drawer === "optimizador" && <PiggyBank className="h-5 w-5 text-[#134E48] dark:text-emerald-400" />}
              {drawer === "planificar" && <Sparkles className="h-5 w-5 text-[#134E48] dark:text-emerald-400" />}
              {drawer === "hipoteca" && <Home className="h-5 w-5 text-[#134E48] dark:text-emerald-400" />}
              {drawer === "consejo" && <Scale className="h-5 w-5 text-[#134E48] dark:text-emerald-400" />}
              <h2 className="font-serif text-lg font-bold tracking-tight">
                {drawer === "simulador" && "Simulador de IRPF 2025"}
                {drawer === "autonomos" && "Autónomos"}
                {drawer === "optimizador" && "Optimizar mis impuestos"}
                {drawer === "planificar" && "Planificar tu dinero"}
                {drawer === "hipoteca" && "Hipoteca (Sistema francés)"}
                {drawer === "consejo" && "Consejo deliberativo"}
              </h2>
            </div>
            <p className="mt-0.5 text-xs text-[#646E73] dark:text-zinc-400">
              {drawer === "simulador" && "Cálculo exacto con escala estatal y autonómica del BOE"}
              {drawer === "autonomos" && "Tu beneficio del año y lo que toca pagar cada trimestre"}
              {drawer === "optimizador" && "La mejor combinación de lo que la ley te deja elegir, para tu IRPF de 2025"}
              {drawer === "planificar" && "Reparto óptimo entre colchón, plan de pensiones y amortización hipotecaria"}
              {drawer === "hipoteca" && "Cuota mensual exacta y comparativa amortizando cuota frente a plazo"}
              {drawer === "consejo" && "Deliberación multi-perspectiva con Abogado del Diablo para decisiones difíciles"}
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

        {/* Content */}
        <div className="flex-1 overflow-y-auto px-6 py-5 space-y-5">
          {/* SIMULADOR IRPF */}
          {drawer === "simulador" && (
            <>
              <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
                <label className="block text-xs font-medium">
                  Comunidad autónoma
                  <select
                    value={irpfCcaa}
                    onChange={(e) => setIrpfCcaa(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                  >
                    {comunidades.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block text-xs font-medium">
                  Modalidad
                  <select
                    value={irpfTributacion}
                    onChange={(e) => setIrpfTributacion(e.target.value as "individual" | "conjunta")}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                  >
                    <option value="individual">Individual</option>
                    <option value="conjunta">Conjunta familiar</option>
                  </select>
                </label>
                <label className="block text-xs font-medium">
                  Salario bruto anual (€)
                  <input
                    type="number"
                    value={irpfBruto}
                    onChange={(e) => setIrpfBruto(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
                <label className="block text-xs font-medium">
                  IRPF ya retenido (€)
                  <input
                    type="number"
                    value={irpfRetenciones}
                    onChange={(e) => setIrpfRetenciones(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
                <label className="block text-xs font-medium">
                  Intereses y dividendos (€)
                  <input
                    type="number"
                    value={irpfAhorro}
                    onChange={(e) => setIrpfAhorro(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
                <label className="block text-xs font-medium">
                  Descendientes a cargo
                  <input
                    type="number"
                    min={0}
                    max={8}
                    value={irpfHijos}
                    onChange={(e) => setIrpfHijos(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
                <label className="block text-xs font-medium">
                  Plan de pensiones (€)
                  <input
                    type="number"
                    value={irpfPlan}
                    onChange={(e) => setIrpfPlan(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
                <label className="block text-xs font-medium">
                  Donativos ONG Ley 49/2002 (€)
                  <input
                    type="number"
                    value={irpfDonativos}
                    onChange={(e) => setIrpfDonativos(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
              </div>
              <button
                onClick={() => void runIrpf()}
                disabled={irpfLoading}
                className="w-full rounded-xl bg-[#134E48] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#0F3F3A] disabled:opacity-60"
              >
                {irpfLoading ? "Calculando…" : "Simular declaración IRPF"}
              </button>

              {irpfRes && irpfRes.escenarios[0] && (
                <div className="space-y-4">
                  <div className="rounded-xl border border-[#D6E6DD] bg-[#E8F3ED] p-4 dark:border-emerald-900 dark:bg-emerald-950/40">
                    <div className="flex items-baseline justify-between">
                      <span className="text-xs font-semibold uppercase tracking-wider text-[#135D3A] dark:text-emerald-300">
                        {Number(irpfRes.escenarios[0].resultado.resultado) >= 0 ? "A ingresar" : "A devolver por Hacienda"}
                      </span>
                      <span className="text-xl font-bold text-[#134E48] dark:text-emerald-200">
                        {formatEur(irpfRes.escenarios[0].resultado.resultado)}
                      </span>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-4 text-xs text-[#374843] dark:text-zinc-300">
                      <span>Cuota líquida: {formatEur(irpfRes.escenarios[0].resultado.cuota_liquida)}</span>
                      <span>Tipo efectivo: {irpfRes.escenarios[0].resultado.tipo_medio_efectivo} %</span>
                      <span>Marginal general: {irpfRes.escenarios[0].resultado.tipo_marginal_general} %</span>
                    </div>
                  </div>

                  {irpfRes.escenarios.length > 1 && (
                    <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 dark:border-zinc-800 dark:bg-zinc-800/70">
                      <p className="text-xs font-semibold uppercase tracking-wider text-[#646E73] dark:text-zinc-400">
                        Comparativa de escenarios
                      </p>
                      <div className="mt-2 space-y-2">
                        {irpfRes.escenarios.slice(1).map((esc) => (
                          <div key={esc.nombre} className="flex items-center justify-between text-xs">
                            <span>{esc.nombre}</span>
                            <span className="rounded-full bg-[#E8F3ED] px-2.5 py-0.5 font-semibold text-[#135D3A] dark:bg-emerald-900/50 dark:text-emerald-300">
                              Ahorro: {formatEur(esc.ahorro_frente_a_base)}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 dark:border-zinc-800 dark:bg-zinc-800/70">
                    <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-[#646E73] dark:text-zinc-400">
                      Desglose paso a paso con casilla AEAT y precepto legal (clic para ver fórmula DAG)
                    </p>
                    <div className="divide-y divide-[#EFECE4] dark:divide-zinc-700/60">
                      {irpfRes.escenarios[0].resultado.lineas.map((l, idx) => {
                        const provMap = irpfRes.escenarios[0].resultado.provenance;
                        const canInspect = Boolean(l.id_cifra && provMap && provMap[l.id_cifra] && onInspectProvenance);
                        return (
                          <div key={idx} className="flex items-baseline justify-between gap-2 py-1.5 text-xs">
                            <div>
                              <span className="font-medium">{l.concepto}</span>
                              {l.casilla_aeat && (
                                <span className="ml-1.5 rounded bg-[#E6F2EC] px-1.5 py-0.2 font-mono text-[10px] font-bold text-[#134E48] dark:bg-emerald-950 dark:text-emerald-300">
                                  {l.casilla_aeat}
                                </span>
                              )}
                              <span className="ml-1.5 text-[11px] text-[#646E73] dark:text-zinc-400">
                                ({l.referencia})
                              </span>
                            </div>
                            {canInspect && l.id_cifra && provMap ? (
                              <button
                                type="button"
                                onClick={() => onInspectProvenance?.(l.id_cifra!, provMap)}
                                aria-label={`Ver fórmula de ${l.concepto} (${formatEur(l.importe)})`}
                                className="shrink-0 rounded border border-[#9DC8B5] bg-[#E6F2EC] px-1.5 py-0.5 font-mono font-bold text-[#134E48] underline decoration-dotted hover:border-[#134E48] dark:border-emerald-700 dark:bg-emerald-950/70 dark:text-emerald-200"
                              >
                                {formatEur(l.importe)}
                              </button>
                            ) : (
                              <span className="shrink-0 font-mono font-medium">{formatEur(l.importe)}</span>
                            )}
                          </div>
                        );
                      })}
                    </div>
                    <p className="mt-3 text-[11px] text-[#646E73] dark:text-zinc-400">
                      {irpfRes.escenarios[0].resultado.fuente}
                    </p>
                  </div>
                </div>
              )}
            </>
          )}

          {/* AUTÓNOMOS (3 tabs matching screenshot) */}
          {drawer === "autonomos" && (
            <>
              <div className="flex gap-4 border-b border-[#E5E1D6] text-xs font-semibold dark:border-zinc-800">
                <button
                  onClick={() => setAutoTab("actividad")}
                  className={`border-b-2 pb-2.5 ${
                    autoTab === "actividad"
                      ? "border-[#134E48] text-[#134E48] dark:border-emerald-400 dark:text-emerald-300"
                      : "border-transparent text-[#646E73]"
                  }`}
                >
                  Mi actividad
                </button>
                <button
                  onClick={() => setAutoTab("m130")}
                  className={`border-b-2 pb-2.5 ${
                    autoTab === "m130"
                      ? "border-[#134E48] text-[#134E48] dark:border-emerald-400 dark:text-emerald-300"
                      : "border-transparent text-[#646E73]"
                  }`}
                >
                  Pago trimestral (130)
                </button>
                <button
                  onClick={() => setAutoTab("m303")}
                  className={`border-b-2 pb-2.5 ${
                    autoTab === "m303"
                      ? "border-[#134E48] text-[#134E48] dark:border-emerald-400 dark:text-emerald-300"
                      : "border-transparent text-[#646E73]"
                  }`}
                >
                  IVA trimestral (303)
                </button>
              </div>

              {autoTab === "actividad" && (
                <div className="space-y-4">
                  <p className="text-xs text-[#646E73] dark:text-zinc-400">
                    Introduce tus ingresos del año (sin IVA) para calcular el rendimiento neto en estimación directa simplificada.
                  </p>
                  <label className="block text-xs font-medium">
                    Ingresos del año (€ sin IVA)
                    <input
                      type="number"
                      value={actIngresos}
                      onChange={(e) => setActIngresos(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                    />
                  </label>
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-[#646E73]">
                    Gastos del año (sin IVA)
                  </p>
                  <div className="grid grid-cols-2 gap-3">
                    <label className="block text-xs font-medium">
                      Cuota de autónomos (RETA)
                      <input
                        type="number"
                        value={actReta}
                        onChange={(e) => setActReta(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Suministros afectos
                      <input
                        type="number"
                        value={actSuministros}
                        onChange={(e) => setActSuministros(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Alquiler de local u oficina
                      <input
                        type="number"
                        value={actAlquiler}
                        onChange={(e) => setActAlquiler(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Gestoría y profesionales
                      <input
                        type="number"
                        value={actGestoria}
                        onChange={(e) => setActGestoria(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Amortizaciones
                      <input
                        type="number"
                        value={actAmort}
                        onChange={(e) => setActAmort(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Otros gastos deducibles
                      <input
                        type="number"
                        value={actOtros}
                        onChange={(e) => setActOtros(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                  </div>
                  <button
                    onClick={() => void runActividad()}
                    className="w-full rounded-xl bg-[#134E48] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#0F3F3A]"
                  >
                    Calcular beneficio neto
                  </button>
                  {actRes && (
                    <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-2 dark:border-zinc-800 dark:bg-zinc-800/70">
                      <div className="flex items-baseline justify-between">
                        <span className="text-xs font-semibold text-[#135D3A] dark:text-emerald-300">
                          Rendimiento neto reducido (IRPF)
                        </span>
                        <span className="text-lg font-bold">{formatEur(actRes.rendimiento_neto)}</span>
                      </div>
                      <div className="divide-y divide-[#EFECE4] pt-2 dark:divide-zinc-700/60">
                        {actRes.lineas.map((l, i) => (
                          <div key={i} className="flex justify-between py-1 text-xs">
                            <span>
                              {l.concepto} <span className="text-[#646E73]">({l.referencia})</span>
                            </span>
                            <span className="font-mono">{formatEur(l.importe)}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {autoTab === "m130" && (
                <div className="space-y-4">
                  <div className="grid grid-cols-2 gap-3">
                    <label className="block text-xs font-medium">
                      Trimestre
                      <select
                        value={m130Trim}
                        onChange={(e) => setM130Trim(Number(e.target.value))}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                      >
                        <option value={1}>1T (enero – marzo)</option>
                        <option value={2}>2T (enero – junio)</option>
                        <option value={3}>3T (enero – septiembre)</option>
                        <option value={4}>4T (enero – diciembre)</option>
                      </select>
                    </label>
                    <label className="block text-xs font-medium">
                      Ingresos acumulados desde 1 ene (€)
                      <input
                        type="number"
                        value={m130Ing}
                        onChange={(e) => setM130Ing(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Gastos acumulados desde 1 ene (€)
                      <input
                        type="number"
                        value={m130Gas}
                        onChange={(e) => setM130Gas(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Retenciones soportadas acumuladas (€)
                      <input
                        type="number"
                        value={m130Ret}
                        onChange={(e) => setM130Ret(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    {m130Trim > 1 && (
                      <label className="col-span-2 block text-xs font-medium">
                        Pagos Modelo 130 de trimestres previos del año (€)
                        <input
                          type="number"
                          value={m130Prev}
                          onChange={(e) => setM130Prev(e.target.value)}
                          className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                        />
                      </label>
                    )}
                  </div>
                  <button
                    onClick={() => void runM130()}
                    className="w-full rounded-xl bg-[#134E48] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#0F3F3A]"
                  >
                    Calcular Modelo 130
                  </button>
                  {m130Res && (
                    <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-2 dark:border-zinc-800 dark:bg-zinc-800/70">
                      <div className="flex items-baseline justify-between">
                        <span className="text-xs font-semibold text-[#135D3A] dark:text-emerald-300">
                          Cuota Modelo 130 a ingresar
                        </span>
                        <span className="text-lg font-bold">{formatEur(m130Res.a_ingresar)}</span>
                      </div>
                      <div className="divide-y divide-[#EFECE4] pt-2 dark:divide-zinc-700/60">
                        {m130Res.lineas.map((l, i) => (
                          <div key={i} className="flex justify-between py-1 text-xs">
                            <span>
                              {l.concepto} <span className="text-[#646E73]">({l.referencia})</span>
                            </span>
                            <span className="font-mono">{formatEur(l.importe)}</span>
                          </div>
                        ))}
                      </div>
                      {m130Res.avisos.map((a, i) => (
                        <p key={i} className="text-[11px] text-[#646E73] dark:text-zinc-400">
                          • {a}
                        </p>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {autoTab === "m303" && (
                <div className="space-y-4">
                  <div className="grid grid-cols-2 gap-3">
                    <label className="block text-xs font-medium">
                      Trimestre
                      <select
                        value={m303Trim}
                        onChange={(e) => setM303Trim(Number(e.target.value))}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                      >
                        <option value={1}>1T</option>
                        <option value={2}>2T</option>
                        <option value={3}>3T</option>
                        <option value={4}>4T</option>
                      </select>
                    </label>
                    <label className="block text-xs font-medium">
                      Base ventas al 21 % (€)
                      <input
                        type="number"
                        value={m303B21}
                        onChange={(e) => setM303B21(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Base ventas al 10 % (€)
                      <input
                        type="number"
                        value={m303B10}
                        onChange={(e) => setM303B10(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Cuotas IVA soportado deducible (€)
                      <input
                        type="number"
                        value={m303Sop}
                        onChange={(e) => setM303Sop(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="col-span-2 block text-xs font-medium">
                      IVA a compensar de trimestres anteriores (€)
                      <input
                        type="number"
                        value={m303Comp}
                        onChange={(e) => setM303Comp(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                  </div>
                  <button
                    onClick={() => void runM303()}
                    className="w-full rounded-xl bg-[#134E48] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#0F3F3A]"
                  >
                    Calcular Modelo 303
                  </button>
                  {m303Res && (
                    <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-2 dark:border-zinc-800 dark:bg-zinc-800/70">
                      <div className="flex items-baseline justify-between">
                        <span className="text-xs font-semibold text-[#135D3A] dark:text-emerald-300">
                          {m303Res.tipo_resultado === "a_ingresar" ? "IVA a ingresar" : "Saldo a compensar / devolver"}
                        </span>
                        <span className="text-lg font-bold">{formatEur(m303Res.resultado)}</span>
                      </div>
                      <div className="divide-y divide-[#EFECE4] pt-2 dark:divide-zinc-700/60">
                        {m303Res.lineas.map((l, i) => (
                          <div key={i} className="flex justify-between py-1 text-xs">
                            <span>
                              {l.concepto} <span className="text-[#646E73]">({l.referencia})</span>
                            </span>
                            <span className="font-mono">{formatEur(l.importe)}</span>
                          </div>
                        ))}
                      </div>
                      {m303Res.avisos.map((a, i) => (
                        <p key={i} className="text-[11px] text-[#646E73] dark:text-zinc-400">
                          • {a}
                        </p>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </>
          )}

          {/* OPTIMIZADOR SMT / MILP */}
          {drawer === "optimizador" && (
            <>
              <div className="flex gap-5 border-b border-[#E5E1D6] text-xs font-semibold dark:border-zinc-800">
                <button
                  onClick={() => setOptTab("datos")}
                  className={`border-b-2 pb-2.5 whitespace-nowrap shrink-0 ${
                    optTab === "datos"
                      ? "border-[#134E48] text-[#134E48] dark:border-emerald-400 dark:text-emerald-300"
                      : "border-transparent text-[#646E73]"
                  }`}
                >
                  1. Restricciones del hogar
                </button>
                <button
                  onClick={() => setOptTab("plan")}
                  className={`border-b-2 pb-2.5 whitespace-nowrap shrink-0 ${
                    optTab === "plan"
                      ? "border-[#134E48] text-[#134E48] dark:border-emerald-400 dark:text-emerald-300"
                      : "border-transparent text-[#646E73]"
                  }`}
                >
                  2. Óptimo certificado y precipicios
                </button>
              </div>

              {optTab === "datos" && (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs text-[#646E73] dark:text-zinc-400">
                      Expediente base: {String(factMap.comunidad_autonoma || "Madrid")},{" "}
                      {formatEur(Number(factMap.rendimiento_trabajo_bruto || 34000))} brutos.
                    </p>
                    <button
                      type="button"
                      onClick={() => {
                        setOptSueldoOverride("16800");
                        setOptOtrasRentas("6420");
                        setOptVivPre2013(true);
                        void runOptimizador({
                          sueldoOverride: "16800",
                          otrasRentas: "6420",
                          vivPre2013: true,
                        });
                      }}
                      className="rounded-lg border border-[#D8D4C7] bg-white px-2.5 py-1 text-xs font-medium whitespace-nowrap shrink-0 hover:bg-[#EFECE4] dark:border-zinc-700 dark:bg-zinc-800"
                    >
                      Probar radar precipicio art. 20
                    </button>
                  </div>

                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <label className="block text-xs font-medium">
                      Liquidez máxima a comprometer (€)
                      <input
                        type="number"
                        value={optPresupuesto}
                        onChange={(e) => setOptPresupuesto(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Salario bruto anual cónyuge (€)
                      <input
                        type="number"
                        value={optSalarioConyuge}
                        onChange={(e) => setOptSalarioConyuge(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Tope plan de empleo empresa (€)
                      <input
                        type="number"
                        value={optPlanEmpleo}
                        onChange={(e) => setOptPlanEmpleo(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Pérdidas pendientes art. 49 LIRPF (€)
                      <input
                        type="number"
                        value={optPerdidas49}
                        onChange={(e) => setOptPerdidas49(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Rentas del ahorro / dividendos (€)
                      <input
                        type="number"
                        value={optOtrasRentas}
                        onChange={(e) => setOptOtrasRentas(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                    <label className="block text-xs font-medium">
                      Salario titular simulado (opcional, €)
                      <input
                        type="number"
                        placeholder={String(factMap.rendimiento_trabajo_bruto || 34000)}
                        value={optSueldoOverride}
                        onChange={(e) => setOptSueldoOverride(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                      />
                    </label>
                  </div>

                  <label className="flex items-center gap-2.5 rounded-xl border border-[#DFDCD2] bg-white px-3.5 py-2.5 text-xs font-medium dark:border-zinc-800 dark:bg-zinc-800/70">
                    <input
                      type="checkbox"
                      checked={optVivPre2013}
                      onChange={(e) => setOptVivPre2013(e.target.checked)}
                      className="h-4 w-4 accent-[#134E48]"
                    />
                    <span>Vivienda habitual adquirida antes del 01/01/2013 (régimen transitorio DT 18.ª + STS 782/2024)</span>
                  </label>

                  <button
                    onClick={() => void runOptimizador()}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-[#134E48] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#0F3F3A] whitespace-nowrap"
                  >
                    <PiggyBank className="h-4 w-4" />
                    Resolver óptimo global MILP / SMT
                  </button>
                </div>
              )}

              {optTab === "plan" && (
                <div className="space-y-4">
                  {!optRes ? (
                    <p className="text-xs text-[#646E73]">
                      Pulsa «Resolver óptimo global MILP / SMT» en la pestaña «1. Restricciones del hogar».
                    </p>
                  ) : (
                    <>
                      <div className="rounded-xl border border-[#D6E6DD] bg-[#E8F3ED] p-4 space-y-2 tabular-nums dark:border-emerald-900 dark:bg-emerald-950/40">
                        <div className="flex items-baseline justify-between gap-2">
                          <span className="text-xs font-semibold text-[#135D3A] dark:text-emerald-300">
                            Ahorro global certificado · Modalidad {optRes.modalidad_optima}
                          </span>
                          <button
                            type="button"
                            onClick={() =>
                              onInspectProvenance?.(
                                `smt_${optRes.ejercicio}.ahorro_certificado`,
                                optRes.provenance
                              )
                            }
                            className="font-mono text-2xl font-bold text-[#134E48] underline decoration-dotted dark:text-emerald-200"
                          >
                            {formatEur(optRes.ahorro_fiscal_total)}
                          </button>
                        </div>
                        <div className="flex flex-wrap gap-3 text-xs text-[#374843] dark:text-zinc-300">
                          <span>
                            Cuota base:{" "}
                            <button
                              type="button"
                              onClick={() =>
                                onInspectProvenance?.(`smt_${optRes.ejercicio}.cuota_base`, optRes.provenance)
                              }
                              className="font-mono font-semibold underline decoration-dotted"
                            >
                              {formatEur(optRes.cuota_liquida_base)}
                            </button>
                          </span>
                          <span>·</span>
                          <span>
                            Cuota mínima:{" "}
                            <button
                              type="button"
                              onClick={() =>
                                onInspectProvenance?.(`smt_${optRes.ejercicio}.cuota_optima`, optRes.provenance)
                              }
                              className="font-mono font-semibold underline decoration-dotted"
                            >
                              {formatEur(optRes.cuota_liquida_optima)}
                            </button>
                          </span>
                          <span>·</span>
                          <span>Marginal: {optRes.tipo_marginal_combinado} %</span>
                        </div>
                      </div>

                      <div className="space-y-2.5">
                        <p className="text-xs font-semibold text-[#475256] dark:text-zinc-300">
                          01. Vector de decisión óptimo
                        </p>
                        {optRes.palancas.length === 0 ? (
                          <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 text-xs text-[#646E73] dark:border-zinc-800 dark:bg-zinc-800/70">
                            Tu cuota líquida ya se encuentra en el mínimo legal alcanzable con estas restricciones.
                          </div>
                        ) : (
                          optRes.palancas.map((p) => (
                            <div
                              key={p.id}
                              className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-1 tabular-nums dark:border-zinc-800 dark:bg-zinc-800/70"
                            >
                              <div className="flex items-start justify-between gap-2">
                                <span className="text-sm font-semibold">{p.titulo}</span>
                                <span className="shrink-0 font-mono text-xs font-bold text-[#135D3A] dark:text-emerald-300">
                                  −{formatEur(p.ahorro_fiscal_marginal)}
                                </span>
                              </div>
                              <p className="text-xs text-[#646E73] dark:text-zinc-400">{p.explicacion}</p>
                              <p className="text-[11px] text-[#134E48] dark:text-emerald-400">
                                {p.referencia} · {p.naturaleza.replace(/_/g, " ")}
                              </p>
                            </div>
                          ))
                        )}
                      </div>

                      {optRes.precipicios_fiscales.length > 0 && (
                        <div className="space-y-2.5">
                          <p className="text-xs font-semibold text-[#475256] dark:text-zinc-300">
                            02. Radar de precipicios fiscales (discontinuidades normativas)
                          </p>
                          {optRes.precipicios_fiscales.map((cl) => (
                            <div
                              key={cl.id}
                              className="rounded-xl border border-amber-300 bg-amber-50/85 p-4 space-y-1.5 tabular-nums dark:border-amber-800 dark:bg-amber-950/35"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-bold text-amber-950 dark:text-amber-200">
                                <span className="inline-flex items-center gap-1.5">
                                  <ShieldAlert className="h-4 w-4 shrink-0" />
                                  {cl.norma}
                                </span>
                                <span className="font-mono">
                                  Salto: −{formatEur(cl.perdida_instantanea_euros)}
                                </span>
                              </div>
                              <p className="text-xs text-amber-950/90 dark:text-amber-100/90">
                                {cl.magnitud_vigilada}: actual <strong>{formatEur(cl.valor_actual)}</strong> frente a corte exacto{" "}
                                <strong>{formatEur(cl.umbral_exacto)}</strong> (margen {formatEur(cl.distancia_euros)}).
                              </p>
                              <p className="text-xs font-medium text-[#1A2024] dark:text-zinc-200">
                                {cl.accion_correctora}
                              </p>
                            </div>
                          ))}
                        </div>
                      )}

                      <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 space-y-1.5 tabular-nums dark:border-zinc-800 dark:bg-zinc-800/70">
                        <div className="flex items-center justify-between gap-2 text-xs font-semibold text-[#134E48] dark:text-emerald-300">
                          <span className="inline-flex items-center gap-1.5">
                            <ShieldCheck className="h-4 w-4 shrink-0" />
                            Certificado de Optimalidad Global ({optRes.certificado_optimalidad.motor_formal})
                          </span>
                          <span className="font-mono">
                            Gap: {formatEur(optRes.certificado_optimalidad.gap_optimalidad_euros)}
                          </span>
                        </div>
                        <p className="text-xs leading-relaxed text-[#475256] dark:text-zinc-300">
                          {optRes.certificado_optimalidad.enunciado_formal}
                        </p>
                        <p className="font-mono text-[10.5px] text-[#646E73] dark:text-zinc-400">
                          Sello {optRes.certificado_optimalidad.sello_criptografico.algoritmo} · SHA-256:{" "}
                          {optRes.certificado_optimalidad.sello_criptografico.payload_sha256.slice(0, 24)}…
                        </p>
                      </div>
                    </>
                  )}
                </div>
              )}
            </>
          )}

          {/* PLANIFICADOR MULTI-AÑO MILP */}
          {drawer === "planificar" && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3">
                <label className="block text-xs font-medium">
                  Dinero extra a repartir (€)
                  <input
                    type="number"
                    value={planImporte}
                    onChange={(e) => setPlanImporte(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
                <label className="block text-xs font-medium">
                  Liquidez actual aparte (€)
                  <input
                    type="number"
                    value={planLiquidez}
                    onChange={(e) => setPlanLiquidez(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
                <label className="block text-xs font-medium">
                  Colchón de emergencia deseado (€)
                  <input
                    type="number"
                    value={planColchon}
                    onChange={(e) => setPlanColchon(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
                <label className="block text-xs font-medium">
                  Rentabilidad neta alternativa (%)
                  <input
                    type="number"
                    step="0.1"
                    value={planRentAlt}
                    onChange={(e) => setPlanRentAlt(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
                <label className="col-span-2 block text-xs font-medium">
                  Horizonte de comparación (años)
                  <input
                    type="number"
                    min={1}
                    max={25}
                    value={planHorizonte}
                    onChange={(e) => setPlanHorizonte(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm tabular-nums dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
              </div>
              <button
                onClick={() => void runPlanificar()}
                className="w-full rounded-xl bg-[#134E48] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#0F3F3A] whitespace-nowrap"
              >
                Calcular asignación óptima multi-año (MILP)
              </button>
              {planRes && (
                <div className="space-y-3 tabular-nums">
                  <div className="rounded-xl border border-[#D6E6DD] bg-[#E8F3ED] p-4 dark:border-emerald-900 dark:bg-emerald-950/40">
                    <span className="text-xs font-semibold text-[#135D3A] dark:text-emerald-300">
                      Mejora neta global certificada en el horizonte
                    </span>
                    <p className="mt-1 font-mono text-xl font-bold text-[#134E48] dark:text-emerald-200">
                      +{formatEur(planRes.ganancia_neta_estimada)}
                    </p>
                  </div>
                  {planRes.asignaciones.map((a, idx) => (
                    <div
                      key={idx}
                      className="rounded-xl border border-[#DFDCD2] bg-white p-4 dark:border-zinc-800 dark:bg-zinc-800/70"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold">{a.palanca}</span>
                        <span className="font-mono text-sm font-bold text-[#134E48] dark:text-emerald-300">
                          {formatEur(a.importe)}
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-[#646E73] dark:text-zinc-400">{a.efecto}</p>
                    </div>
                  ))}
                  {planRes.certificado_optimalidad && (
                    <div className="rounded-xl border border-[#DFDCD2] bg-white p-3.5 text-[11px] text-[#646E73] dark:border-zinc-800 dark:bg-zinc-800/70 dark:text-zinc-400">
                      Certificado {planRes.certificado_optimalidad.motor_formal} ({planRes.certificado_optimalidad.nodos_explorados} vértices evaluados · gap 0,00 € · SHA-256{" "}
                      <code>{planRes.certificado_optimalidad.sello_criptografico.payload_sha256.slice(0, 16)}…</code>)
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* HIPOTECA */}
          {drawer === "hipoteca" && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3">
                <label className="block text-xs font-medium">
                  Capital pendiente (€)
                  <input
                    type="number"
                    value={hipCap}
                    onChange={(e) => setHipCap(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
                <label className="block text-xs font-medium">
                  TIN anual vigente (%)
                  <input
                    type="number"
                    step="0.05"
                    value={hipTin}
                    onChange={(e) => setHipTin(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
                <label className="block text-xs font-medium">
                  Cuotas restantes (meses)
                  <input
                    type="number"
                    value={hipMeses}
                    onChange={(e) => setHipMeses(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
                <label className="block text-xs font-medium">
                  Amortización anticipada (€)
                  <input
                    type="number"
                    value={hipExtra}
                    onChange={(e) => setHipExtra(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8D4C7] bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-800"
                  />
                </label>
              </div>
              <button
                onClick={() => void runHipoteca()}
                className="w-full rounded-xl bg-[#134E48] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#0F3F3A]"
              >
                Comparar reducir cuota vs reducir plazo
              </button>
              {hipRes && (
                <div className="space-y-3">
                  <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 dark:border-zinc-800 dark:bg-zinc-800/70">
                    <div className="flex justify-between text-xs">
                      <span className="text-[#646E73]">Cuota mensual actual</span>
                      <span className="font-mono font-bold">{formatEur(hipRes.cuota_mensual_actual)}</span>
                    </div>
                    <div className="mt-1 flex justify-between text-xs">
                      <span className="text-[#646E73]">Intereses pendientes sin amortizar</span>
                      <span className="font-mono">{formatEur(hipRes.intereses_totales_actuales)}</span>
                    </div>
                  </div>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div className="rounded-xl border border-[#DFDCD2] bg-white p-4 dark:border-zinc-800 dark:bg-zinc-800/70">
                      <p className="text-xs font-semibold uppercase text-[#646E73]">Opción A · Reducir cuota</p>
                      <p className="mt-1 text-lg font-bold">{formatEur(hipRes.reduciendo_cuota.nueva_cuota_mensual)}/mes</p>
                      <p className="text-xs text-[#135D3A] dark:text-emerald-300">
                        Baja {formatEur(hipRes.reduciendo_cuota.rebaja_mensual)} al mes
                      </p>
                      <p className="mt-2 text-xs text-[#646E73]">
                        Intereses ahorrados: <strong>{formatEur(hipRes.reduciendo_cuota.ahorro_intereses)}</strong>
                      </p>
                    </div>
                    <div className="rounded-xl border border-[#B8D9C8] bg-[#E8F3ED] p-4 dark:border-emerald-800 dark:bg-emerald-950/40">
                      <p className="text-xs font-semibold uppercase text-[#135D3A] dark:text-emerald-300">
                        Opción B · Reducir plazo
                      </p>
                      <p className="mt-1 text-lg font-bold text-[#134E48] dark:text-emerald-200">
                        −{hipRes.reduciendo_plazo.meses_recortados} meses
                      </p>
                      <p className="text-xs text-[#374843] dark:text-zinc-300">
                        Quedan {hipRes.reduciendo_plazo.nuevos_meses} cuotas
                      </p>
                      <p className="mt-2 text-xs text-[#135D3A] dark:text-emerald-300">
                        Intereses ahorrados: <strong>{formatEur(hipRes.reduciendo_plazo.ahorro_intereses)}</strong>
                      </p>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* CONSEJO DELIBERATIVO ADVERSARIAL PORTADOR DE PRUEBA */}
          {drawer === "consejo" && (
            <div className="space-y-4">
              <p className="text-xs text-[#646E73] dark:text-zinc-400">
                Debate adversarial entre <strong>Vocal Proponente</strong>, <strong>Inspector de Hacienda (Red-Team)</strong> y <strong>Vocal de Liquidez</strong>, auditado por el <strong>Juez Simbólico Determinista</strong> (poda automática de cifras o citas sin respaldo).
              </p>

              <div className="flex flex-wrap gap-1.5">
                <button
                  type="button"
                  onClick={() => setConsejoModo("simbolico")}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold whitespace-nowrap shrink-0 ${
                    consejoModo === "simbolico"
                      ? "bg-[#134E48] text-white"
                      : "border border-[#D8D4C7] bg-white text-[#475256] dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300"
                  }`}
                >
                  Auditoría Simbólica Determinista
                </button>
                <button
                  type="button"
                  onClick={() => setConsejoModo("gemini")}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold whitespace-nowrap shrink-0 ${
                    consejoModo === "gemini"
                      ? "bg-[#134E48] text-white"
                      : "border border-[#D8D4C7] bg-white text-[#475256] dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300"
                  }`}
                >
                  Debate Gemini + Juez Simbólico
                </button>
              </div>

              <textarea
                rows={3}
                value={consejoDilema}
                onChange={(e) => setConsejoDilema(e.target.value)}
                className="w-full rounded-xl border border-[#D8D4C7] bg-white p-3 text-sm dark:border-zinc-700 dark:bg-zinc-800"
              />

              {consejoModo === "simbolico" && (
                <label className="flex items-center gap-2 rounded-xl border border-[#DFDCD2] bg-white px-3.5 py-2 text-xs dark:border-zinc-800 dark:bg-zinc-800/70">
                  <input
                    type="checkbox"
                    checked={consejoInyectarFalsa}
                    onChange={(e) => setConsejoInyectarFalsa(e.target.checked)}
                    className="h-4 w-4 accent-[#134E48]"
                  />
                  <span>Inyectar alegación con cifra/cita sin soporte para verificar poda del Juez Simbólico</span>
                </label>
              )}

              <button
                onClick={() => void runConsejo()}
                disabled={consejoLoading}
                className="w-full rounded-xl bg-[#134E48] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#0F3F3A] disabled:opacity-60 whitespace-nowrap"
              >
                {consejoLoading ? "Auditando alegaciones en el Juez Simbólico…" : "Convocar debate adversarial"}
              </button>

              {consejoError && (
                <div className="rounded-xl border border-red-300 bg-red-50 p-3 text-xs text-red-800 dark:border-red-900 dark:bg-red-950/50 dark:text-red-200">
                  {consejoError}
                </div>
              )}

              {consejoRes && (
                <div className="space-y-3">
                  <div className="rounded-xl border border-[#D6E6DD] bg-[#E8F3ED] p-4 space-y-2 dark:border-emerald-900 dark:bg-emerald-950/40">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-bold text-[#135D3A] dark:text-emerald-300">
                      <span className="inline-flex items-center gap-1.5">
                        <CheckCircle2 className="h-4 w-4 shrink-0" />
                        Dictamen Portador de Prueba · {consejoRes.consenso_verificado.replace(/_/g, " ")}
                      </span>
                      <span className="font-mono tabular-nums">
                        {consejoRes.total_aceptadas} aceptadas · {consejoRes.total_podadas} podadas
                      </span>
                    </div>
                    <p className="text-sm font-medium leading-relaxed">{consejoRes.recomendacion_ejecutiva}</p>
                    <p className="text-xs text-[#374843] dark:text-zinc-300">
                      <strong>Condición de inversión:</strong> {consejoRes.condicion_invalidez}
                    </p>
                    <p className="font-mono text-[10.5px] text-[#374843] dark:text-zinc-400">
                      Sello Juez {consejoRes.sello_juez_simbolico.algoritmo} · SHA-256:{" "}
                      {consejoRes.sello_juez_simbolico.payload_sha256.slice(0, 22)}…
                    </p>
                  </div>

                  {consejoRes.alegaciones_auditadas.map((al) => {
                    const podada = al.estado_juez === "podada_sin_soporte";
                    return (
                      <div
                        key={al.id}
                        className={`rounded-xl border p-4 space-y-1.5 ${
                          podada
                            ? "border-red-300 bg-red-50/75 dark:border-red-900 dark:bg-red-950/35"
                            : "border-[#DFDCD2] bg-white dark:border-zinc-800 dark:bg-zinc-800/70"
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                          <span className="font-bold text-[#134E48] dark:text-emerald-300">
                            {al.rol === "proponente"
                              ? "Vocal Proponente"
                              : al.rol === "inspector_hacienda"
                                ? "Inspector de Hacienda (Red-Team)"
                                : "Vocal Liquidez y Prudencia"}{" "}
                            · {al.titulo_postura}
                          </span>
                          <span
                            className={`font-mono text-[11px] font-bold ${
                              podada ? "text-red-700 dark:text-red-300" : "text-[#135D3A] dark:text-emerald-300"
                            }`}
                          >
                            {podada ? "PODADA" : "VERIFICADA"}
                          </span>
                        </div>
                        <p className={`text-xs leading-relaxed ${podada ? "line-through opacity-75" : ""}`}>
                          {al.argumento_resuelto}
                        </p>
                        <p className="text-[11px] font-medium text-[#475256] dark:text-zinc-300">
                          Juez Simbólico: {al.motivo_juez}
                        </p>
                        {!podada && (
                          <p className="text-[11px] text-amber-800 dark:text-amber-300">
                            Riesgo fiscal/liquidez: {al.riesgo_fiscal_o_sancion}
                          </p>
                        )}
                      </div>
                    );
                  })}

                  <button
                    onClick={() => {
                      onClose();
                      onAskAdvisor(`Profundiza en el dictamen verificado del Consejo sobre: ${consejoDilema}`);
                    }}
                    className="w-full rounded-lg border border-[#D8D4C7] bg-white py-2 text-xs font-semibold hover:bg-black/5 dark:border-zinc-700 dark:bg-zinc-800"
                  >
                    Continuar esta consulta en la conversación
                  </button>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer disclaimer matching screenshot */}
        <div className="border-t border-[#E5E1D6] px-6 py-3 text-[11px] text-[#646E73] dark:border-zinc-800 dark:text-zinc-400">
          Cálculo determinista sobre parámetros normativos verificados del BOE. No sustituye al borrador oficial de la Agencia Tributaria.
        </div>
      </aside>
    </div>
  );
}
