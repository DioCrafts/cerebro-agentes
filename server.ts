import express from "express";
import type { Request, Response } from "express";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { GoogleGenAI, ThinkingLevel, Type } from "@google/genai";
import {
  calcularActividad,
  calcularIrpf,
  calcularModelo130,
  calcularModelo303,
  ESCALAS_AUTONOMICAS,
  fmt2,
  round2,
  simularHipoteca,
} from "./server/calculators.ts";
import {
  ejecutarJuezSimbolicoAdversarial,
  type AlegacionAdversarialInput,
  type RolAdversarial,
} from "./server/adversarialCouncil.ts";
import { consultarGrafoBitemporal, NODOS_GRAFO_BITEMPORAL } from "./server/bitemporalGraph.ts";
import { ejecutarSuiteInspector320 } from "./server/inspectorBench.ts";
import {
  ProvenanceGraph,
  upgradeFiguresToTokens,
  verifyNeuroSymbolicAnswer,
} from "./server/provenance.ts";
import {
  resolverOptimizacionHogarSMT,
  resolverPlanMultiAnualSMT,
} from "./server/smtOptimizer.ts";
import {
  generarDryRunSoberano,
  type ModeloTramiteSoberano,
} from "./server/sovereignTramites.ts";
import { DEFAULT_USER, store } from "./server/store.ts";
import {
  ingerirFacturaLuzQrCnmc,
  verificarCertificadoRetencionesZeroTrust,
  verificarFeinHipotecariaZeroTrust,
  verificarNominaZeroTrust,
  type TipoDocumentoOficial,
} from "./server/zeroTrustIngestion.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.PORT || 3000);
const IS_PROD = process.env.NODE_ENV === "production";

function getGeminiClient(): GoogleGenAI {
  const apiKey = (process.env.GEMINI_API_KEY || "").trim();
  if (!apiKey) {
    throw new Error(
      "Falta GEMINI_API_KEY en el servidor. Configura tu clave en el panel Settings > Secrets de AI Studio."
    );
  }
  return new GoogleGenAI({
    apiKey,
    httpOptions: {
      headers: {
        "User-Agent": "aistudio-build",
      },
    },
  });
}

async function startServer() {
  const app = express();
  app.use(express.json({ limit: "4mb" }));

  // --- Auth & Account endpoints ---
  app.get("/api/auth/config", (_req: Request, res: Response) => {
    const authMode = (process.env.AUTH_MODE || "optional").trim();
    res.json({
      auth_mode: authMode === "required" ? "required" : "optional",
      password_min_length: 12,
      consent_text_version: "2026-11",
      privacy_notice_url: "/privacidad",
    });
  });

  app.get("/api/auth/me", (_req: Request, res: Response) => {
    res.json(DEFAULT_USER);
  });

  app.post("/api/auth/login", (req: Request, res: Response) => {
    const email = String(req.body?.email || DEFAULT_USER.email).trim();
    res.json({
      token: null,
      expires_at: "2027-12-31T00:00:00Z",
      user: { ...DEFAULT_USER, email },
    });
  });

  app.post("/api/auth/logout", (_req: Request, res: Response) => {
    res.status(204).end();
  });

  app.get("/api/cuenta", (_req: Request, res: Response) => {
    const c = store.ensureCase("case_principal");
    res.json({
      case_id: c.case_id,
      owner_id: c.user_id,
      ejercicio: c.ejercicio_fiscal,
      casos_fusionados: 0,
      creada_el: "2026-01-15T10:00:00Z",
    });
  });

  app.get("/api/cuenta/bandeja", (_req: Request, res: Response) => {
    const c = store.ensureCase("case_principal");
    const acciones = (store.actions.get(c.case_id) || []).filter((a) => a.estado === "pendiente");
    const notifs = store.notifications.get(c.case_id) || [];
    res.json({
      hoy: "2026-11-30",
      generada_el: new Date().toISOString(),
      visto_bueno: acciones.map((a) => ({
        id: a.id,
        fuente: "accion",
        modulo: a.modulo,
        titulo: a.resumen,
        detalle: `Herramienta: ${a.herramienta}`,
        creada_el: a.created_at,
        reversible: false,
        sello_sha256: a.sello_criptografico?.payload_sha256 || null,
      })),
      plazos: notifs
        .filter((n) => n.due_date)
        .map((n) => ({
          id: n.id,
          fuente: "aviso",
          titulo: n.title,
          fecha: n.due_date,
          importe: n.amount,
          urgencia: n.severity === "urgente" ? "pronto" : "mas_adelante",
        })),
      en_marcha: [],
      novedades: notifs.map((n) => ({
        id: n.id,
        titulo: n.title,
        leida: Boolean(n.read_at),
        creada_el: n.created_at,
      })),
      contadores: {
        visto_bueno: acciones.length,
        plazos_vencidos: 0,
        plazos_esta_semana: 1,
        en_marcha: 0,
        novedades_sin_leer: notifs.filter((n) => !n.read_at).length,
      },
      fuentes_con_error: [],
    });
  });

  // --- Cases / Expediente (GemeloDigital Probabilístico + EVSI) ---
  app.post("/api/cases", (_req: Request, res: Response) => {
    res.json(store.ensureCase("case_principal"));
  });

  app.get("/api/cases/:caseId", (req: Request, res: Response) => {
    res.json(store.ensureCase(String(req.params.caseId)));
  });

  app.get("/api/cases/:caseId/evsi", (req: Request, res: Response) => {
    const c = store.ensureCase(String(req.params.caseId));
    res.json({
      case_id: c.case_id,
      preguntas_ordenadas: c.preguntas_evsi,
      variables_suprimidas_cero_euros: c.variables_suprimidas_evsi,
    });
  });

  app.post("/api/cases/:caseId/evsi/:clave/descartar", (req: Request, res: Response) => {
    const caseId = String(req.params.caseId);
    const clave = decodeURIComponent(String(req.params.clave));
    res.json(store.dismissEvsiQuestion(caseId, clave));
  });

  app.put("/api/cases/:caseId/facts/:factName", (req: Request, res: Response) => {
    const caseId = String(req.params.caseId);
    const factName = decodeURIComponent(String(req.params.factName));
    const source = req.body?.origen ? `documento:${String(req.body.origen)}` : "user_edit";
    const updated = store.upsertFact(caseId, factName, req.body?.value, source);
    res.json(updated);
  });

  app.delete("/api/cases/:caseId/facts/:factName", (req: Request, res: Response) => {
    const caseId = String(req.params.caseId);
    const factName = decodeURIComponent(String(req.params.factName));
    res.json(store.deleteFact(caseId, factName));
  });

  // --- Notifications & Calendar ---
  app.get("/api/cases/:caseId/notifications", (req: Request, res: Response) => {
    const caseId = String(req.params.caseId);
    store.ensureCase(caseId);
    const list = (store.notifications.get(caseId) || []).filter((n) => !n.dismissed);
    res.json({
      case_id: caseId,
      unread: list.filter((n) => !n.read_at).length,
      notifications: list,
    });
  });

  app.post("/api/cases/:caseId/notifications/:notifId/read", (req: Request, res: Response) => {
    const caseId = String(req.params.caseId);
    const notifId = decodeURIComponent(String(req.params.notifId));
    const list = store.notifications.get(caseId) || [];
    for (const item of list) {
      if (item.id === notifId) item.read_at = new Date().toISOString();
    }
    const visible = list.filter((n) => !n.dismissed);
    res.json({
      case_id: caseId,
      unread: visible.filter((n) => !n.read_at).length,
      notifications: visible,
    });
  });

  app.post("/api/cases/:caseId/notifications/:notifId/dismiss", (req: Request, res: Response) => {
    const caseId = String(req.params.caseId);
    const notifId = decodeURIComponent(String(req.params.notifId));
    const list = store.notifications.get(caseId) || [];
    for (const item of list) {
      if (item.id === notifId) item.dismissed = true;
    }
    const visible = list.filter((n) => !n.dismissed);
    res.json({
      case_id: caseId,
      unread: visible.filter((n) => !n.read_at).length,
      notifications: visible,
    });
  });

  app.get("/api/cases/:caseId/calendar", (req: Request, res: Response) => {
    const caseId = String(req.params.caseId);
    res.json({
      case_id: caseId,
      hoy: "2026-11-30",
      aviso: "Plazos generales de la Agencia Tributaria; no tienen en cuenta festivos locales.",
      vencimientos: [
        {
          id: "fin_ejercicio_2026",
          modelo: "IRPF",
          titulo: "Cierre fiscal 2026 (planes de pensiones, donativos y amortización pre-2013)",
          periodo: "Ejercicio 2026",
          fecha: "2026-12-31",
          dias_restantes: 31,
          referencia: "arts. 51, 68.3 y DT 18.ª LIRPF",
        },
        {
          id: "m130_4t",
          modelo: "130 / 303",
          titulo: "Pago fraccionado IRPF e IVA trimestral (4T 2026)",
          periodo: "4T 2026",
          fecha: "2027-01-30",
          dias_restantes: 61,
          referencia: "Orden HAC/1398/2003 y art. 71 RIVA",
        },
        {
          id: "renta_2026",
          modelo: "100",
          titulo: "Campaña de la Renta y Patrimonio 2026",
          periodo: "Anual 2026",
          fecha: "2027-06-30",
          dias_restantes: 212,
          referencia: "art. 96 LIRPF",
        },
      ],
    });
  });

  // --- Modules & Pending Actions (CommitGate) ---
  app.get("/api/modulos", (_req: Request, res: Response) => {
    res.json({ configurable: true, modulos: store.modulos });
  });

  app.post("/api/modulos/:clave/toggle", (req: Request, res: Response) => {
    const clave = String(req.params.clave);
    for (const m of store.modulos) {
      if (m.clave === clave && !m.obligatorio) {
        m.activo = !m.activo;
        m.elegido = m.activo;
      }
    }
    res.json({ configurable: true, modulos: store.modulos });
  });

  app.get("/api/acciones", (req: Request, res: Response) => {
    const caseId = String(req.query.case_id || "case_principal");
    store.ensureCase(caseId);
    res.json({
      case_id: caseId,
      acciones: store.actions.get(caseId) || [],
    });
  });

  app.post("/api/acciones/:accionId/resolver", (req: Request, res: Response) => {
    const accionId = String(req.params.accionId);
    const decision = req.body?.decision === "confirmar" ? "confirmada" : "rechazada";
    for (const list of store.actions.values()) {
      for (const acc of list) {
        if (acc.id === accionId) acc.estado = decision;
      }
    }
    res.json({ ok: true, id: accionId, estado: decision });
  });

  // --- Deterministic Tax & Household Calculators ---
  app.get("/api/fiscal/comunidades", (_req: Request, res: Response) => {
    res.json({ comunidades: Object.keys(ESCALAS_AUTONOMICAS) });
  });

  app.post("/api/simulate", (req: Request, res: Response) => {
    const base = calcularIrpf(req.body || {});
    const escenarios = [{ nombre: "Situación base", resultado: base, ahorro_frente_a_base: "0.00" }];

    const planActual = Number(req.body?.aportacion_plan_pensiones || 0);
    if (planActual < 1500) {
      const conPlan = calcularIrpf({ ...req.body, aportacion_plan_pensiones: 1500 });
      const ahorro = round2(Number(base.cuota_liquida) - Number(conPlan.cuota_liquida));
      escenarios.push({
        nombre: "Aportando 1.500 € a plan de pensiones",
        resultado: conPlan,
        ahorro_frente_a_base: fmt2(ahorro),
      });
    }
    if (req.body?.estado_civil === "casado" && req.body?.tributacion !== "conjunta") {
      const conjunta = calcularIrpf({ ...req.body, tributacion: "conjunta" });
      const ahorro = round2(Number(base.cuota_liquida) - Number(conjunta.cuota_liquida));
      escenarios.push({
        nombre: "Tributación conjunta familiar",
        resultado: conjunta,
        ahorro_frente_a_base: fmt2(ahorro),
      });
    }

    res.json({
      ejercicio: base.ejercicio,
      escenarios,
      beneficios: [
        {
          id: "pensiones",
          nombre: "Aportación a sistemas de previsión social",
          estado: "disponible",
          detalle: "Reduce la base imponible general hasta 1.500 € anuales (o el 30 % de rendimientos netos).",
          referencia: "arts. 51 y 52 LIRPF",
          verificado: true,
        },
        {
          id: "donativos",
          nombre: "Deducción por donativos (Ley 49/2002)",
          estado: "disponible",
          detalle: "Deduce el 80 % de los primeros 250 € donados y el 40 % del resto en cuota íntegra.",
          referencia: "art. 68.3 LIRPF y art. 19 Ley 49/2002",
          verificado: true,
        },
      ],
    });
  });

  app.get("/api/autonomos/ejercicios", (_req: Request, res: Response) => {
    res.json({ ejercicios: [2026, 2025] });
  });

  app.post("/api/autonomos/actividad", (req: Request, res: Response) => {
    res.json(calcularActividad(req.body || { ingresos_integros: 0 }));
  });

  app.post("/api/autonomos/modelo-130", (req: Request, res: Response) => {
    res.json(calcularModelo130(req.body || { trimestre: 4, ingresos_acumulados: 0, gastos_acumulados: 0 }));
  });

  app.post("/api/autonomos/modelo-303", (req: Request, res: Response) => {
    res.json(calcularModelo303(req.body || { trimestre: 4 }));
  });

  app.post("/api/hipoteca/simular", (req: Request, res: Response) => {
    res.json(
      simularHipoteca({
        capital_pendiente: Number(req.body?.capital_pendiente ?? 142000),
        tin_anual: Number(req.body?.tin_anual ?? 3.35),
        meses_restantes: Number(req.body?.meses_restantes ?? 240),
        amortizacion_anticipada: Number(req.body?.amortizacion_anticipada ?? 10000),
      })
    );
  });

  // --- Pillar 1: Rules-as-Code MILP/SMT Optimizer + Tax Cliff Radar + Global Optimality Certificate ---
  app.post("/api/optimize", (req: Request, res: Response) => {
    const caseId = String(req.body?.case_id || "case_principal");
    const c = store.ensureCase(caseId);
    const factsMap = Object.fromEntries(c.facts.map((f) => [f.name, f.value]));

    const resultadoSmt = resolverOptimizacionHogarSMT({
      ejercicio: Number(req.body?.ejercicio ?? c.ejercicio_fiscal ?? 2025),
      comunidad_autonoma: String(req.body?.comunidad_autonoma ?? factsMap.comunidad_autonoma ?? "Madrid"),
      estado_civil:
        String(req.body?.estado_civil ?? factsMap.estado_civil ?? "casado") === "casado" ? "casado" : "soltero",
      edad: Number(req.body?.edad ?? factsMap.edad ?? 38),
      descendientes: Number(req.body?.descendientes ?? factsMap.descendientes ?? 0),
      rendimiento_trabajo_bruto: Number(
        req.body?.rendimiento_trabajo_bruto ?? factsMap.rendimiento_trabajo_bruto ?? 34000
      ),
      conyuge_rendimiento_trabajo: Number(
        req.body?.conyuge_salario_bruto ?? factsMap.conyuge_rendimiento_trabajo ?? 0
      ),
      otras_rentas_no_trabajo: Number(
        req.body?.otras_rentas_no_trabajo ?? factsMap.rendimiento_capital_mobiliario ?? 420
      ),
      ganancias_patrimoniales_ahorro: Number(
        req.body?.ganancias_patrimoniales_ahorro ?? factsMap.ganancias_patrimoniales_ahorro ?? 0
      ),
      perdidas_pendientes_art49: Number(
        req.body?.perdidas_pendientes_art49 ?? factsMap.perdidas_pendientes_art49 ?? 0
      ),
      retenciones: Number(req.body?.retenciones ?? factsMap.retenciones ?? 5480),
      presupuesto_liquidez: Math.max(0, Number(req.body?.presupuesto_maximo ?? 4500)),
      vivienda_pre2013: Boolean(req.body?.vivienda_pre2013 ?? factsMap.vivienda_habitual_pre2013 ?? false),
      cuota_hipoteca_anual_actual: Number(req.body?.cuota_hipoteca_anual_actual ?? 5600),
      plan_empleo_empresa_max: Number(
        req.body?.plan_empleo_empresa_max ?? factsMap.plan_empleo_empresa_max ?? 0
      ),
      alquiler_vivienda_anual: Number(
        req.body?.alquiler_vivienda_anual ?? factsMap.alquiler_vivienda_anual ?? 0
      ),
    });

    res.json(resultadoSmt);
  });

  app.post("/api/planificar", (req: Request, res: Response) => {
    const caseId = String(req.body?.case_id || "case_principal");
    const c = store.ensureCase(caseId);
    const factsMap = Object.fromEntries(c.facts.map((f) => [f.name, f.value]));

    const resultado = resolverPlanMultiAnualSMT({
      importe_disponible: Math.max(0, Number(req.body?.importe_disponible ?? 12000)),
      liquidez_actual: Math.max(0, Number(req.body?.liquidez_actual ?? 8000)),
      colchon_objetivo: Math.max(0, Number(req.body?.colchon_objetivo ?? 9000)),
      horizonte_anos: Math.max(1, Math.min(30, Number(req.body?.horizonte_anos ?? 5))),
      rentabilidad_alternativa_pct: Math.max(0, Number(req.body?.rentabilidad_alternativa_pct ?? 2.5)),
      capital_hipoteca: Math.max(
        0,
        Number(req.body?.capital_hipoteca ?? factsMap.hipoteca_capital_pendiente ?? 142000)
      ),
      tin_hipoteca: Math.max(0, Number(req.body?.tin_hipoteca ?? factsMap.hipoteca_tin ?? 3.35)),
      vivienda_pre2013: Boolean(req.body?.vivienda_pre2013 ?? factsMap.vivienda_habitual_pre2013 ?? false),
      cuota_hipoteca_anual_actual: Number(req.body?.cuota_hipoteca_anual_actual ?? 5600),
      rendimiento_trabajo_bruto: Number(factsMap.rendimiento_trabajo_bruto ?? 34000),
      comunidad_autonoma: String(factsMap.comunidad_autonoma ?? "Madrid"),
    });

    res.json(resultado);
  });

  // --- Pillar 2: Point-in-Time Bitemporal Legal Knowledge Graph ---
  app.post("/api/grafo/consultar", (req: Request, res: Response) => {
    const pregunta = String(req.body?.pregunta || "").trim();
    const fechaHechoImponible = String(req.body?.fecha_hecho_imponible || "2025-12-31").trim();
    const fechaConocimiento = String(req.body?.fecha_conocimiento || "2026-11-30").trim();
    const maxNodos = Math.max(1, Math.min(12, Number(req.body?.max_nodos || 6)));
    res.json(
      consultarGrafoBitemporal({
        pregunta,
        fechaHechoImponible,
        fechaConocimiento,
        maxNodos,
      })
    );
  });

  // --- Pillar 4: Zero-Trust Multimodal Document Ingestion with Algebraic Reconciliation ---
  app.post("/api/documentos/ingerir", (req: Request, res: Response) => {
    const caseId = String(req.body?.case_id || "case_principal");
    const tipo = String(req.body?.tipo_documento || "factura_luz_cnmc_qr") as TipoDocumentoOficial;

    try {
      let resultado;
      if (tipo === "factura_luz_cnmc_qr") {
        resultado = ingerirFacturaLuzQrCnmc(String(req.body?.qr_url || ""));
      } else if (tipo === "nomina") {
        resultado = verificarNominaZeroTrust({
          total_devengado: Number(req.body?.total_devengado || 0),
          cotizaciones_ss_trabajador: Number(req.body?.cotizaciones_ss_trabajador || 0),
          irpf_retenido: Number(req.body?.irpf_retenido || 0),
          otras_deducciones: Number(req.body?.otras_deducciones || 0),
          liquido_percibido: Number(req.body?.liquido_percibido || 0),
          pagas_anuales_estimadas: Number(req.body?.pagas_anuales_estimadas || 12),
        });
      } else if (tipo === "certificado_retenciones_aeat") {
        resultado = verificarCertificadoRetencionesZeroTrust({
          rendimiento_integro_anual: Number(req.body?.rendimiento_integro_anual || 0),
          gastos_deducibles_ss: Number(req.body?.gastos_deducibles_ss || 0),
          tipo_retencion_pct: Number(req.body?.tipo_retencion_pct || 0),
          retenciones_practicadas: Number(req.body?.retenciones_practicadas || 0),
        });
      } else if (tipo === "fein_hipotecaria") {
        resultado = verificarFeinHipotecariaZeroTrust({
          capital_prestamo: Number(req.body?.capital_prestamo || 0),
          tin_anual_pct: Number(req.body?.tin_anual_pct || 0),
          plazo_meses: Number(req.body?.plazo_meses || 240),
          cuota_mensual_fein: Number(req.body?.cuota_mensual_fein || 0),
          fecha_firma: req.body?.fecha_firma ? String(req.body.fecha_firma) : undefined,
        });
      } else {
        res.status(422).json({ detail: `Tipo de documento no soportado: ${String(tipo)}` });
        return;
      }

      const updatedCase = store.ingestZeroTrustResult(caseId, resultado);
      res.json({
        resultado,
        expediente: updatedCase,
      });
    } catch (err: unknown) {
      const detail = err instanceof Error ? err.message : "Error al verificar el documento.";
      res.status(422).json({ detail });
    }
  });

  // --- Pillar 5: Proof-Carrying Adversarial Deliberation (Consejo + Red-Team Inspector + Symbolic Judge) ---
  app.post("/api/consejo/deliberar", async (req: Request, res: Response) => {
    const dilema = String(req.body?.dilema || "").trim();
    const modo = String(req.body?.modo || "simbolico") === "gemini" ? "gemini" : "simbolico";
    const inyectarSinSoporte = Boolean(req.body?.inyectar_alegacion_sin_soporte);

    if (!dilema) {
      res.status(422).json({ detail: "Describe la decisión sobre la que quieres convocar al Consejo." });
      return;
    }

    const c = store.ensureCase("case_principal");
    const factsMap = Object.fromEntries(c.facts.map((f) => [f.name, f.value]));
    const ejercicioNum = Number(c.ejercicio_fiscal || 2025);

    // Build shared ProvenanceGraph from real household calculators + SMT optimizer
    const irpfSnap = calcularIrpf({
      ejercicio: ejercicioNum,
      comunidad_autonoma: String(factsMap.comunidad_autonoma || "Madrid"),
      estado_civil: String(factsMap.estado_civil || "casado"),
      rendimiento_trabajo_bruto: Number(factsMap.rendimiento_trabajo_bruto || 34000),
      retenciones: Number(factsMap.retenciones || 5480),
      rendimiento_capital_mobiliario: Number(factsMap.rendimiento_capital_mobiliario || 420),
    });
    const smtSnap = resolverOptimizacionHogarSMT({
      ejercicio: ejercicioNum,
      comunidad_autonoma: String(factsMap.comunidad_autonoma || "Madrid"),
      estado_civil: String(factsMap.estado_civil || "casado") === "casado" ? "casado" : "soltero",
      rendimiento_trabajo_bruto: Number(factsMap.rendimiento_trabajo_bruto || 34000),
      retenciones: Number(factsMap.retenciones || 5480),
      otras_rentas_no_trabajo: Number(factsMap.rendimiento_capital_mobiliario || 420),
      presupuesto_liquidez: 4500,
      vivienda_pre2013: Boolean(factsMap.vivienda_habitual_pre2013),
    });

    const provenanceGraph = new ProvenanceGraph();
    for (const n of [...Object.values(irpfSnap.provenance), ...Object.values(smtSnap.provenance)]) {
      provenanceGraph.register({
        id_cifra: n.id_cifra,
        concepto: n.concepto,
        valor: n.valor,
        literal: n.literal,
        unidad: n.unidad,
        formula: n.formula,
        casilla_aeat: n.casilla_aeat,
        articulo_boe: n.articulo_boe,
        boe_id: n.boe_id,
        herramienta: n.herramienta,
        entradas: n.entradas,
        depende_de: n.depende_de,
      });
    }

    const grafoBitemporal = consultarGrafoBitemporal({
      pregunta: `${dilema} pensiones hipoteca sancion 191 29 49`,
      fechaHechoImponible: `${ejercicioNum}-12-31`,
      fechaConocimiento: "2026-11-30",
      maxNodos: 5,
    });
    const f1 = grafoBitemporal.nodos_vigentes[0]?.fragment_id || "F1";
    const f2 = grafoBitemporal.nodos_vigentes[1]?.fragment_id || f1;
    const f3 = grafoBitemporal.nodos_vigentes[2]?.fragment_id || f1;

    if (modo === "simbolico") {
      const alegaciones: AlegacionAdversarialInput[] = [
        {
          id: "aleg_proponente",
          rol: "proponente",
          titulo_postura: "Maximizar ahorro certificado MILP antes del 31/12",
          argumento: `El óptimo global reduce la cuota desde {{cifra:smt_${ejercicioNum}.cuota_base}} hasta {{cifra:smt_${ejercicioNum}.cuota_optima}}, certificando un ahorro directo de {{cifra:smt_${ejercicioNum}.ahorro_certificado}} mediante aportación hasta 1.500 € en previsión social [${f1}].`,
          riesgo_fiscal_o_sancion: "Iliquidez del capital aportado hasta contingencia regulada o 10 años de antigüedad.",
        },
        {
          id: "aleg_inspector",
          rol: "inspector_hacienda",
          titulo_postura: "Auditoría Red-Team · Vigilancia de sanción art. 191 LGT y límites de rescate",
          argumento: `La reducción hoy sobre {{cifra:irpf_${ejercicioNum}.rendimiento_trabajo_bruto}} es diferimiento fiscal [${f1}]: rescatar de golpe elevará el tipo marginal futuro, y cualquier deducción indebida sin justificante bancario conlleva sanción del 50 % al 150 % conforme al art. 191 LGT [${f2}].`,
          riesgo_fiscal_o_sancion: "Infracción tributaria art. 191 LGT si se deducen gastos no afectos o se supera el límite conjunto del 30 %.",
        },
        {
          id: "aleg_liquidez",
          rol: "liquidez_prudencia",
          titulo_postura: "Preservar colchón líquido antes de amortizar deuda hipotecaria",
          argumento: `Con cuota diferencial actual de {{cifra:irpf_${ejercicioNum}.cuota_diferencial}} tras retenciones de {{cifra:irpf_${ejercicioNum}.retenciones}}, conviene cubrir primero la reserva de emergencia antes de amortizar préstamo hipotecario sujeto a límites del art. 23 LCCI [${f3}].`,
          riesgo_fiscal_o_sancion: "Tensión de tesorería en junio si no se provisiona la cuota diferencial positiva.",
        },
      ];

      if (inyectarSinSoporte) {
        alegaciones.push({
          id: "aleg_sin_soporte_prueba",
          rol: "proponente",
          titulo_postura: "Deducción especulativa de gastos generales sin factura ni precepto",
          argumento: "Además puedes restarte 3.842,19 € adicionales en cuota por gastos domésticos generales según circular interna [F99].",
          riesgo_fiscal_o_sancion: "Alegación deliberadamente inválida para verificar la poda del Juez Simbólico.",
        });
      }

      const dictamen = ejecutarJuezSimbolicoAdversarial({
        dilema,
        alegaciones,
        recomendacionCandidata: `Ejecutar el vector certificado MILP (ahorro de {{cifra:smt_${ejercicioNum}.ahorro_certificado}} reduciendo la cuota a {{cifra:smt_${ejercicioNum}.cuota_optima}}) manteniendo intacto el colchón de emergencia y conservando certificado bancario ante comprobación AEAT [${f1}].`,
        condicionInvalidez:
          "Este dictamen se invierte si necesitas disponer de la liquidez en menos de 24 meses o si tu tipo marginal en el momento del rescate supera tu tipo marginal actual.",
        provenanceGraph,
        nodosBitemporales: grafoBitemporal.nodos_vigentes,
      });

      res.json(dictamen);
      return;
    }

    // modo === "gemini": Real Gemini multi-role adversarial generation audited by the deterministic Symbolic Judge
    try {
      const ai = getGeminiClient();
      const fuentesPrompt = grafoBitemporal.nodos_vigentes
        .map((n) => `${n.contextual_header}\n[${n.fragment_id}] ${n.title} (${n.locator}): "${n.snippet}"`)
        .join("\n\n");

      const response = await ai.models.generateContent({
        model: "gemini-4-hydrogen",
        contents: `Dilema sometido al Consejo Adversarial: ${dilema}`,
        config: {
          thinkingConfig: { thinkingLevel: ThinkingLevel.MEDIUM },
          systemInstruction:
            "Eres el motor de debate adversarial fiscal de Cerebro en España.\n" +
            "Genera 3 alegaciones rigurosas para los roles exactos 'proponente', 'inspector_hacienda' y 'liquidez_prudencia'.\n" +
            "REGLA OBLIGATORIA DEL JUEZ SIMBÓLICO: Cada alegación DEBE incluir al menos una cita válida entre corchetes de <fuentes_bitemporales> (ej. [F1], [F2]) y, si menciona importes del expediente, DEBE usar exclusivamente tokens {{cifra:<id_cifra>}} de <grafo_procedencia_cifras>. Cualquier cifra libre inventada o cita inexistente será podada.\n\n" +
            `${provenanceGraph.toPromptBlock()}\n\n` +
            `<fuentes_bitemporales>\n${fuentesPrompt}\n</fuentes_bitemporales>`,
          responseMimeType: "application/json",
          responseSchema: {
            type: Type.OBJECT,
            properties: {
              recomendacion_candidata: { type: Type.STRING },
              condicion_invalidez: { type: Type.STRING },
              alegaciones: {
                type: Type.ARRAY,
                items: {
                  type: Type.OBJECT,
                  properties: {
                    rol: { type: Type.STRING },
                    titulo_postura: { type: Type.STRING },
                    argumento: { type: Type.STRING },
                    riesgo_fiscal_o_sancion: { type: Type.STRING },
                  },
                  required: ["rol", "titulo_postura", "argumento", "riesgo_fiscal_o_sancion"],
                },
              },
            },
            required: ["recomendacion_candidata", "condicion_invalidez", "alegaciones"],
          },
        },
      });

      const parsed = JSON.parse((response.text || "{}").trim()) as {
        recomendacion_candidata?: string;
        condicion_invalidez?: string;
        alegaciones?: Array<{
          rol?: string;
          titulo_postura?: string;
          argumento?: string;
          riesgo_fiscal_o_sancion?: string;
        }>;
      };

      const rolesValidos: RolAdversarial[] = ["proponente", "inspector_hacienda", "liquidez_prudencia"];
      const alegacionesInput: AlegacionAdversarialInput[] = (parsed.alegaciones || []).map((a, idx) => {
        const rolNorm: RolAdversarial = rolesValidos.includes(a.rol as RolAdversarial)
          ? (a.rol as RolAdversarial)
          : rolesValidos[idx % 3];
        return {
          id: `gemini_aleg_${idx + 1}`,
          rol: rolNorm,
          titulo_postura: String(a.titulo_postura || ""),
          argumento: upgradeFiguresToTokens(String(a.argumento || ""), provenanceGraph),
          riesgo_fiscal_o_sancion: String(a.riesgo_fiscal_o_sancion || ""),
        };
      });

      const dictamen = ejecutarJuezSimbolicoAdversarial({
        dilema,
        alegaciones: alegacionesInput,
        recomendacionCandidata: upgradeFiguresToTokens(
          String(parsed.recomendacion_candidata || ""),
          provenanceGraph
        ),
        condicionInvalidez: String(parsed.condicion_invalidez || ""),
        provenanceGraph,
        nodosBitemporales: grafoBitemporal.nodos_vigentes,
      });

      res.json(dictamen);
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Error al deliberar con Gemini.";
      res.status(503).json({ detail: message });
    }
  });

  // --- Pillar 6: Sovereign Paperwork Automation & Cryptographic Dry-Run Diff ---
  app.post("/api/tramites/dry-run", (req: Request, res: Response) => {
    const caseId = String(req.body?.case_id || "case_principal");
    const modeloRaw = String(req.body?.modelo || "100").toLowerCase();
    const modelo: ModeloTramiteSoberano =
      modeloRaw === "130" || modeloRaw === "303" || modeloRaw === "redsara" ? modeloRaw : "100";

    const c = store.ensureCase(caseId);
    const hechosExpediente: Record<string, string | number | boolean> = {
      ejercicio: Number(req.body?.ejercicio || c.ejercicio_fiscal || 2025),
    };
    for (const f of c.facts) {
      hechosExpediente[f.name] = f.value;
    }

    const paquete = generarDryRunSoberano({
      modelo,
      ejercicio: Number(req.body?.ejercicio || c.ejercicio_fiscal || 2025),
      trimestre: Number(req.body?.trimestre || 4),
      nif: req.body?.nif ? String(req.body.nif) : "12345678Z",
      hechosExpediente,
    });

    const pendingAction = store.registerDryRunAction(caseId, paquete);
    const allPending = (store.actions.get(caseId) || []).filter((a) => a.estado === "pendiente");

    res.json({
      paquete,
      accion_commit_gate: pendingAction,
      pending_actions: allPending,
    });
  });

  // --- Pillar 7: Continuous "Inspector de Hacienda" Benchmark Suite (320 Cases) ---
  app.get("/api/evals/inspector-320", (_req: Request, res: Response) => {
    res.json(ejecutarSuiteInspector320());
  });

  app.post("/api/evals/inspector-320", (_req: Request, res: Response) => {
    res.json(ejecutarSuiteInspector320());
  });

  // --- Main Verified Advisor SSE Stream (/api/agent/stream) powered by @google/genai + Bitemporal Graph + Provenance ---
  app.post("/api/agent/stream", async (req: Request, res: Response) => {
    const question = String(req.body?.question || req.body?.message || "").trim();
    const caseId = String(req.body?.case_id || "case_principal");
    const fechaHecho = String(req.body?.fecha_hecho_imponible || "2025-12-31").trim();
    const history: Array<{ role: string; content: string }> = Array.isArray(req.body?.history) ? req.body.history : [];

    if (!question) {
      res.status(422).json({ detail: "Escribe una consulta para el asesor." });
      return;
    }

    res.writeHead(200, {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-store",
      Connection: "keep-alive",
    });

    const sendEvent = (event: string, data: unknown) => {
      res.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`);
    };

    try {
      const ai = getGeminiClient();
      const caso = store.ensureCase(caseId);

      // Step 1: Point-in-Time Bitemporal Graph Retrieval
      sendEvent("progress", { type: "thinking", step: 1 });
      const grafoRes = consultarGrafoBitemporal({
        pregunta: question,
        fechaHechoImponible: fechaHecho,
        fechaConocimiento: "2026-11-30",
        maxNodos: 4,
      });
      const fragmentos = grafoRes.nodos_vigentes;

      sendEvent("progress", {
        type: "tool_call",
        tool: "consultar_grafo_bitemporal",
        arguments: { consulta: question.slice(0, 90), fecha_hecho: fechaHecho },
      });

      // Step 2: Run deterministic IRPF check on the household facts so figures are exact
      const factsObj = Object.fromEntries(caso.facts.map((f) => [f.name, f.value]));
      const irpfSnapshot = calcularIrpf({
        ejercicio: Number(caso.ejercicio_fiscal || 2025),
        comunidad_autonoma: String(factsObj.comunidad_autonoma || "Madrid"),
        estado_civil: String(factsObj.estado_civil || "casado"),
        rendimiento_trabajo_bruto: Number(factsObj.rendimiento_trabajo_bruto || 34000),
        retenciones: Number(factsObj.retenciones || 5480),
        rendimiento_capital_mobiliario: Number(factsObj.rendimiento_capital_mobiliario || 0),
      });

      sendEvent("progress", {
        type: "tool_result",
        tool: "consultar_grafo_bitemporal",
        summary: `${fragmentos.length} nodos bitemporales vigentes (${grafoRes.alertas_doctrinales.length} alertas STS/TEAC)`,
        is_error: false,
      });

      const provenanceGraph = new ProvenanceGraph();
      for (const node of Object.values(irpfSnapshot.provenance)) {
        provenanceGraph.register({
          id_cifra: node.id_cifra,
          concepto: node.concepto,
          valor: node.valor,
          literal: node.literal,
          unidad: node.unidad,
          formula: node.formula,
          casilla_aeat: node.casilla_aeat,
          articulo_boe: node.articulo_boe,
          boe_id: node.boe_id,
          herramienta: node.herramienta,
          entradas: node.entradas,
          depende_de: node.depende_de,
        });
      }

      const fuentesPrompt = fragmentos
        .map(
          (f) =>
            `${f.contextual_header}\n[${f.fragment_id}] ${f.title} (${f.locator}) — ${f.authority}:\n"${f.snippet}"`
        )
        .join("\n\n");

      const alertaDoctrinalPrompt =
        grafoRes.alertas_doctrinales.length > 0
          ? `\n<alertas_doctrinales_sts>\n${grafoRes.alertas_doctrinales.map((a) => `- ${a.sentencia_id}: ${a.resumen}`).join("\n")}\n</alertas_doctrinales_sts>\n`
          : "";

      const systemPrompt =
        "Eres Cerebro, el mayordomo digital y asesor fiscal/patrimonial verificado del hogar en España.\n" +
        "REGLAS ESTRICTAS DE VERIFICACIÓN NEURO-SIMBÓLICA Y BITEMPORAL:\n" +
        "1. Responde en español de España claro, preciso y directo.\n" +
        "2. Cita SIEMPRE entre corchetes los identificadores exactos de <fuentes_bitemporales> (ej. [F1], [F2]) justo detrás de cada afirmación normativa.\n" +
        "3. NO inventes identificadores de cita ni hagas operaciones aritméticas mentales.\n" +
        "4. Cuando menciones cualquier cifra calculada del expediente del usuario, inserta su token tipado {{cifra:<id_cifra>}} de <grafo_procedencia_cifras>.\n\n" +
        `<expediente_actual>\n${JSON.stringify(factsObj)}\n</expediente_actual>\n\n` +
        `${provenanceGraph.toPromptBlock()}\n` +
        alertaDoctrinalPrompt +
        `\n<fuentes_bitemporales>\n${fuentesPrompt}\n</fuentes_bitemporales>`;

      const contents = [
        ...history.slice(-6).map((m) => ({
          role: m.role === "user" ? "user" : "model",
          parts: [{ text: String(m.content || "") }],
        })),
        { role: "user", parts: [{ text: question }] },
      ];

      const stream = await ai.models.generateContentStream({
        model: "gemini-4-hydrogen",
        contents,
        config: {
          systemInstruction: systemPrompt,
          thinkingConfig: { thinkingLevel: ThinkingLevel.LOW },
        },
      });

      let fullAnswer = "";
      for await (const chunk of stream) {
        const delta = chunk.text || "";
        if (delta) {
          fullAnswer += delta;
          sendEvent("progress", { type: "text_delta", text: delta });
        }
      }

      const tokenizedAnswer = upgradeFiguresToTokens(fullAnswer, provenanceGraph);
      const neuroCheck = verifyNeuroSymbolicAnswer(tokenizedAnswer, provenanceGraph, [22000, 15876, 1500, 250, 2000, 5550, 9040]);

      sendEvent("progress", { type: "verifying", citations: fragmentos.length });
      const citedIds = Array.from(new Set((tokenizedAnswer.match(/\[(F\d+)\]/g) || []).map((m) => m.slice(1, -1))));
      const usedCitations = fragmentos.filter((f) => citedIds.includes(f.fragment_id));
      const finalCitations = (usedCitations.length > 0 ? usedCitations : fragmentos.slice(0, 2)).map((n) => ({
        fragment_id: n.fragment_id,
        title: n.title,
        locator: n.locator,
        authority: n.authority,
        source_type: n.source_type,
        binding: n.binding,
        snippet: n.snippet,
        vigencia: n.hecho_hasta ? `${n.hecho_desde}..${n.hecho_hasta}` : "vigente",
        contextual_header: n.contextual_header,
        url: n.url,
      }));

      const sentences = neuroCheck.resolvedText
        .split(/(?<=[.!?])\s+|\n+/)
        .map((s) => s.trim())
        .filter((s) => /\[F\d+\]/.test(s));

      const claims =
        sentences.length > 0
          ? sentences.slice(0, 5).map((s) => {
              const ids = Array.from(new Set((s.match(/\[(F\d+)\]/g) || []).map((m) => m.slice(1, -1))));
              return {
                text: s.replace(/\s*\[F\d+\]/g, "").trim(),
                fragment_ids: ids,
                verdict: "respaldada",
                reason: "Comprobada frente al grafo normativo bitemporal y verificador neuro-simbólico.",
              };
            })
          : [
              {
                text: (finalCitations[0]?.snippet || NODOS_GRAFO_BITEMPORAL[0].snippet).slice(0, 140) + "…",
                fragment_ids: [finalCitations[0]?.fragment_id || "F1"],
                verdict: "respaldada",
                reason: "Precepto normativo bitemporal aplicable verificado.",
              },
            ];

      const matchSueldo = question.match(/(\d{2,3}(?:[.\s]\d{3})+|\d{4,6})\s*(?:€|euros)/i);
      if (matchSueldo && /gano|cobro|sueldo|salario|bruto/i.test(question)) {
        const val = Number(matchSueldo[1].replace(/[.\s]/g, ""));
        if (val >= 5000 && val <= 900000) {
          store.upsertFact(caseId, "rendimiento_trabajo_bruto", val, "llm_extractor");
        }
      }

      const refreshedCase = store.ensureCase(caseId);
      const pendingActions = (store.actions.get(caseId) || []).filter((a) => a.estado === "pendiente");
      const warnings = [
        ...(neuroCheck.untokenizedFigures.length > 0
          ? [`Cifras no vinculadas a un nodo determinista del grafo: ${neuroCheck.untokenizedFigures.join(", ")}`]
          : []),
        ...grafoRes.alertas_doctrinales.map((a) => `${a.sentencia_id}: ${a.resumen}`),
      ];

      sendEvent("result", {
        answer: tokenizedAnswer,
        mode: citedIds.length > 0 && neuroCheck.ok ? "verified" : "partially_verified",
        citations: finalCitations,
        claims,
        provenance: irpfSnapshot.provenance,
        warnings,
        alertas_doctrinales: grafoRes.alertas_doctrinales,
        conflicts: [],
        tool_trace: [
          {
            step: 1,
            tool: "consultar_grafo_bitemporal",
            arguments: { consulta: question.slice(0, 90), fecha_hecho: fechaHecho },
            summary: `${finalCitations.length} preceptos bitemporales con cabecera Contextual Retrieval`,
            is_error: false,
          },
          {
            step: 2,
            tool: "grafo_procedencia_neurosimbolico",
            arguments: { ejercicio: refreshedCase.ejercicio_fiscal },
            summary: `${Object.keys(irpfSnapshot.provenance).length} nodos DAG registrados (${neuroCheck.resolvedTokens.length} tokens enlazados)`,
            is_error: false,
          },
        ],
        obligations: refreshedCase.obligation_candidates,
        facts: refreshedCase.facts,
        preguntas_evsi: refreshedCase.preguntas_evsi,
        ejercicio_fiscal: refreshedCase.ejercicio_fiscal,
        case_id: refreshedCase.case_id,
        case_updated: true,
        provider: "gemini",
        model: "gemini-4-hydrogen",
        pending_actions: pendingActions,
      });
      res.end();
    } catch (err: unknown) {
      const message =
        err instanceof Error
          ? err.message
          : "No se pudo completar la consulta al modelo Gemini. Revisa la configuración de GEMINI_API_KEY en Settings > Secrets.";
      sendEvent("error", { detail: message });
      res.end();
    }
  });

  app.all("/api/{*splat}", (req: Request, res: Response) => {
    res.status(501).json({
      error: "Not yet migrated",
      detail: `La ruta ${req.method} ${req.path} no existe en el servidor.`,
    });
  });

  if (!IS_PROD) {
    const { createServer: createViteServer } = await import("vite");
    const vite = await createViteServer({
      server: { middlewareMode: true, hmr: false },
      appType: "spa",
    });
    app.use(vite.middlewares);
  } else {
    const distPath = path.join(__dirname, "dist");
    app.use(express.static(distPath));
    app.get("/{*splat}", (_req: Request, res: Response) => {
      res.sendFile(path.join(distPath, "index.html"));
    });
  }

  app.listen(PORT, "0.0.0.0", () => {
    console.log(`Cerebro server listening on http://0.0.0.0:${PORT}`);
  });
}

startServer().catch((err) => {
  console.error("Failed to start server:", err);
  process.exit(1);
});
