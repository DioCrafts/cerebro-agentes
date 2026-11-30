// In-memory store for GemeloDigitalProbabilistico (cases), facts with Zero-Trust PDF bounding boxes,
// EVSI Active Information Acquisition, notifications, modules, and cryptographically sealed CommitGate actions.

import type { CryptographicSeal } from "./cryptoSeal.ts";
import { calcularPreguntasActivasEVSI } from "./evsiTwin.ts";
import type { PreguntaActivaEVSI } from "./evsiTwin.ts";
import type { AnclajeVisualPDF, ResultadoIngestaZeroTrust } from "./zeroTrustIngestion.ts";
import type { PaqueteDryRunSoberano } from "./sovereignTramites.ts";

export interface Fact {
  fact_id: string;
  name: string;
  value: string | number | boolean;
  value_type: "string" | "number" | "boolean";
  source: string;
  confidence: number;
  updated_at: string;
  ejercicio?: string | null;
  anclaje_pdf?: AnclajeVisualPDF;
}

export interface ObligationCandidate {
  obligation_id: string;
  title: string;
  description: string;
  risk_level: "low" | "medium" | "high";
  confidence: number;
  blocking_missing_facts: string[];
  trigger_facts: string[];
  evidence_refs: Array<{ title: string; locator: string }>;
  due_date: string | null;
  due_date_note: string | null;
}

export interface CaseState {
  gemelo_id: string;
  case_id: string;
  user_id: string;
  status: "open";
  ejercicio_fiscal: string;
  facts: Fact[];
  preguntas_evsi: PreguntaActivaEVSI[];
  variables_suprimidas_evsi: string[];
  descartadas_evsi: string[];
  obligation_candidates: ObligationCandidate[];
}

export interface NotificationItem {
  id: string;
  case_id: string;
  kind: string;
  modulo: string;
  title: string;
  body: string;
  severity: "urgente" | "aviso" | "info";
  actions: string[];
  sources: string[];
  amount: string | null;
  due_date: string | null;
  created_at: string;
  read_at: string | null;
  dismissed?: boolean;
}

export interface PendingAction {
  id: string;
  case_id: string;
  modulo: string;
  herramienta: string;
  argumentos: Record<string, unknown>;
  resumen: string;
  estado: "pendiente" | "confirmada" | "rechazada";
  created_at: string;
  es_error: boolean;
  dry_run_id?: string;
  sello_criptografico?: CryptographicSeal;
}

export interface ModuloInfo {
  clave: string;
  nombre: string;
  descripcion: string;
  activo: boolean;
  obligatorio: boolean;
  elegido: boolean;
  hechos: Array<{ nombre: string; tipo: string; etiqueta: string; descripcion: string; sensible: boolean }>;
  herramientas: Array<{ nombre: string; efecto: string; descripcion: string }>;
  fuentes: Array<{ identificador: string; descripcion: string; url: string }>;
}

const DEFAULT_USER = {
  id: "usr_demo",
  email: "ana.lopez@example.com",
  created_at: "2025-02-01T10:00:00Z",
};

function makeFact(
  name: string,
  value: string | number | boolean,
  source = "expediente",
  confidence = 0.95,
  anclaje_pdf?: AnclajeVisualPDF
): Fact {
  const value_type = typeof value === "number" ? "number" : typeof value === "boolean" ? "boolean" : "string";
  return {
    fact_id: `f_${name}`,
    name,
    value,
    value_type,
    source,
    confidence,
    updated_at: new Date().toISOString(),
    ejercicio: "2025",
    ...(anclaje_pdf ? { anclaje_pdf } : {}),
  };
}

export function evaluateObligations(facts: Fact[], ejercicioFiscal = "2025"): ObligationCandidate[] {
  const byName = new Map(facts.map((f) => [f.name, f.value]));
  const obligations: ObligationCandidate[] = [];
  const bruto = Number(byName.get("rendimiento_trabajo_bruto") || 0);
  const act = Number(byName.get("rendimiento_actividad_neto") || 0);
  const pagadores = Number(byName.get("numero_pagadores") || 1);

  if (bruto > 22000 || (pagadores > 1 && bruto > 15876)) {
    obligations.push({
      obligation_id: "irpf_declaracion",
      title: `Presentar la declaración de la renta ${ejercicioFiscal} (Modelo 100)`,
      description:
        pagadores > 1 && bruto <= 22000
          ? `Tus rendimientos del trabajo (${bruto.toLocaleString("es-ES")} €) con más de un pagador superan el límite de 15.876 €.`
          : `Tus rendimientos del trabajo (${bruto.toLocaleString("es-ES")} €) superan el límite de 22.000 € anuales de un solo pagador.`,
      risk_level: "medium",
      confidence: 0.94,
      blocking_missing_facts: [],
      trigger_facts: ["rendimiento_trabajo_bruto"],
      evidence_refs: [{ title: "Ley 35/2006 del IRPF", locator: "Artículo 96" }],
      due_date: `${Number(ejercicioFiscal) + 1}-06-30`,
      due_date_note: "Hasta el 25 de junio si domicilias el ingreso.",
    });
  }

  if (act > 0) {
    obligations.push({
      obligation_id: "autonomos_irpf_303",
      title: "Declaración anual de IRPF y cierres trimestrales (Modelos 130 / 303)",
      description: `Al obtener rendimientos de actividades económicas (${act.toLocaleString("es-ES")} €), existe obligación de declarar en IRPF (art. 96.2 LIRPF) y autoliquidaciones periódicas.`,
      risk_level: "high",
      confidence: 0.92,
      blocking_missing_facts: [],
      trigger_facts: ["rendimiento_actividad_neto"],
      evidence_refs: [
        { title: "Ley 35/2006 del IRPF", locator: "Artículo 96.2" },
        { title: "RIRPF", locator: "Artículo 109" },
      ],
      due_date: `${Number(ejercicioFiscal) + 1}-01-30`,
      due_date_note: "4T hasta el 30 de enero.",
    });
  }

  return obligations;
}

function recomputeCaseDerivedState(c: CaseState): CaseState {
  const hechosMap: Record<string, string | number | boolean> = {
    ejercicio: Number(c.ejercicio_fiscal || 2025),
  };
  for (const f of c.facts) {
    hechosMap[f.name] = f.value;
  }
  const evsiDiag = calcularPreguntasActivasEVSI(hechosMap, c.descartadas_evsi);
  c.preguntas_evsi = evsiDiag.preguntas_ordenadas;
  c.variables_suprimidas_evsi = evsiDiag.variables_suprimidas_cero_euros;
  c.obligation_candidates = evaluateObligations(c.facts, c.ejercicio_fiscal);
  return c;
}

class AppMemoryStore {
  users = new Map<string, { id: string; email: string; passwordHash: string; created_at: string }>();
  sessions = new Map<string, string>();
  cases = new Map<string, CaseState>();
  notifications = new Map<string, NotificationItem[]>();
  actions = new Map<string, PendingAction[]>();
  modulos: ModuloInfo[] = [
    {
      clave: "fiscal",
      nombre: "Impuestos (IRPF, IVA, Solver SMT y Renta WEB)",
      descripcion: "Renta 2025/2026, solver MILP con certificado global, precipicios fiscales y exportación BOE Modelos 100/130/303.",
      activo: true,
      obligatorio: true,
      elegido: true,
      hechos: [
        { nombre: "comunidad_autonoma", tipo: "string", etiqueta: "Comunidad autónoma", descripcion: "Residencia fiscal habitual", sensible: false },
        { nombre: "rendimiento_trabajo_bruto", tipo: "number", etiqueta: "Salario bruto anual", descripcion: "En euros anuales", sensible: false },
      ],
      herramientas: [
        { nombre: "resolver_optimizacion_hogar_smt", efecto: "lectura", descripcion: "Resuelve el óptimo global MILP/PWL y detecta precipicios fiscales." },
        { nombre: "generar_dry_run_soberano", efecto: "prepara", descripcion: "Genera fichero BOE oficial y diff casilla a casilla firmado Ed25519." },
      ],
      fuentes: [{ identificador: "BOE-A-2006-20764", descripcion: "Ley 35/2006 del IRPF y Ley 37/1992 del IVA", url: "https://www.boe.es" }],
    },
    {
      clave: "hipoteca",
      nombre: "Hipoteca, FEIN y vivienda pre-2013 (STS 782/2024)",
      descripcion: "Cuadro francés exacto, ingesta Zero-Trust de FEIN y régimen transitorio DT 18.ª con doctrina casacional STS.",
      activo: true,
      obligatorio: false,
      elegido: true,
      hechos: [
        { nombre: "hipoteca_capital_pendiente", tipo: "number", etiqueta: "Capital pendiente (€)", descripcion: "Saldo vivo del préstamo", sensible: false },
        { nombre: "hipoteca_tin", tipo: "number", etiqueta: "Tipo de interés TIN (%)", descripcion: "Interés nominal anual vigente", sensible: false },
      ],
      herramientas: [{ nombre: "simular_hipoteca", efecto: "lectura", descripcion: "Compara amortizar reduciendo cuota o reduciendo plazo." }],
      fuentes: [{ identificador: "BOE-A-2019-3814", descripcion: "Ley 5/2019 de contratos de crédito inmobiliario", url: "https://www.boe.es/buscar/act.php?id=BOE-A-2019-3814" }],
    },
    {
      clave: "luz",
      nombre: "Luz, QR CNMC 2.0TD y Bono Social",
      descripcion: "Lectura determinista del QR regulado CNMC, ajuste de potencia P1/P2 y umbral IPREM del Bono Social.",
      activo: true,
      obligatorio: false,
      elegido: true,
      hechos: [
        { nombre: "potencia_contratada_kw", tipo: "number", etiqueta: "Potencia contratada (kW)", descripcion: "Potencia punta en factura", sensible: false },
      ],
      herramientas: [{ nombre: "comparar_tarifa", efecto: "prepara", descripcion: "Prepara solicitud de cambio a tarifa regulada PVPC." }],
      fuentes: [{ identificador: "BOE-A-2017-11505", descripcion: "RD 897/2017 Bono Social y PVPC", url: "https://www.boe.es/buscar/act.php?id=BOE-A-2017-11505" }],
    },
    {
      clave: "caducidades",
      nombre: "Caducidades (DNI, Pasaporte, ITV y garantías)",
      descripcion: "Vigila renovaciones de documentos oficiales, ITV del vehículo y garantías legales de 3 años.",
      activo: true,
      obligatorio: false,
      elegido: true,
      hechos: [
        { nombre: "fecha_caducidad_dni", tipo: "string", etiqueta: "Caducidad del DNI", descripcion: "AAAA-MM-DD", sensible: false },
      ],
      herramientas: [{ nombre: "agendar_renovacion", efecto: "prepara", descripcion: "Prepara recordatorio en tu agenda antes del vencimiento." }],
      fuentes: [{ identificador: "BOE-A-2005-21163", descripcion: "RD 1553/2005 sobre expedición del DNI", url: "https://www.boe.es/buscar/act.php?id=BOE-A-2005-21163" }],
    },
    {
      clave: "ayudas",
      nombre: "Ayudas públicas y convocatorias BDNS",
      descripcion: "Cruza los datos de tu unidad familiar con prestaciones estatales, autonómicas y bono térmico.",
      activo: true,
      obligatorio: false,
      elegido: true,
      hechos: [],
      herramientas: [{ nombre: "revisar_prestaciones", efecto: "lectura", descripcion: "Comprueba umbrales IPREM y requisitos." }],
      fuentes: [{ identificador: "BDNS", descripcion: "Sistema Nacional de Publicidad de Subvenciones", url: "https://www.pap.hacienda.gob.es/bdnstrans" }],
    },
    {
      clave: "suscripciones",
      nombre: "Suscripciones y cargos recurrentes",
      descripcion: "Detecta recibos periódicos, subidas de cuota y prepara borradores de baja con derecho de desistimiento.",
      activo: false,
      obligatorio: false,
      elegido: false,
      hechos: [],
      herramientas: [{ nombre: "preparar_baja", efecto: "prepara", descripcion: "Genera escrito de baja fehaciente." }],
      fuentes: [{ identificador: "TRLGDCU", descripcion: "RD Legislativo 1/2007 Defensa de Consumidores y Usuarios", url: "https://www.boe.es" }],
    },
  ];

  constructor() {
    this.users.set(DEFAULT_USER.email, {
      ...DEFAULT_USER,
      passwordHash: "demo12345678",
    });
    this.ensureCase("case_principal", DEFAULT_USER.id);
  }

  ensureCase(caseId: string, userId = DEFAULT_USER.id): CaseState {
    if (!this.cases.has(caseId)) {
      const initialFacts: Fact[] = [
        makeFact("comunidad_autonoma", "Madrid"),
        makeFact("estado_civil", "casado"),
        makeFact("rendimiento_trabajo_bruto", 34000),
        makeFact("retenciones", 5480),
        makeFact("rendimiento_capital_mobiliario", 420),
        makeFact("hipoteca_capital_pendiente", 142000),
        makeFact("hipoteca_tin", 3.35),
        makeFact("potencia_contratada_kw", 4.6),
      ];
      const created: CaseState = {
        gemelo_id: caseId,
        case_id: caseId,
        user_id: userId,
        status: "open",
        ejercicio_fiscal: "2025",
        facts: initialFacts,
        preguntas_evsi: [],
        variables_suprimidas_evsi: [],
        descartadas_evsi: [],
        obligation_candidates: [],
      };
      recomputeCaseDerivedState(created);
      this.cases.set(caseId, created);

      this.notifications.set(caseId, [
        {
          id: "avi_1",
          case_id: caseId,
          kind: "plazo",
          modulo: "IMPUESTOS",
          title: "Quedan 12 días para el pago fraccionado del 4T",
          body: "El modelo 130 del cuarto trimestre se presenta hasta el 30 de enero. Con tus ingresos estimados, puedes comprobar tu cuota exacta en Autónomos.",
          severity: "urgente",
          actions: ["Revisar el cálculo del modelo 130"],
          sources: ["Orden HAC/1398/2003 · art. 110 RIRPF"],
          amount: null,
          due_date: "2027-01-30",
          created_at: "2026-11-27T08:00:00Z",
          read_at: null,
        },
        {
          id: "avi_2",
          case_id: caseId,
          kind: "fin_de_ejercicio",
          modulo: "IMPUESTOS",
          title: "Puedes ahorrar hasta 450 € si aportas a tu plan de pensiones antes del 31 de diciembre",
          body: "Una aportación de hasta 1.500 € reduce directamente tu base imponible general. El solver MILP certifica tu óptimo global exacto en Madrid.",
          severity: "aviso",
          actions: ["Abrir el optimizador"],
          sources: ["Ley 35/2006 LIRPF, arts. 51 y 52"],
          amount: "454.50",
          due_date: "2026-12-31",
          created_at: "2026-11-26T08:00:00Z",
          read_at: null,
        },
        {
          id: "avi_3",
          case_id: caseId,
          kind: "cambio_normativo",
          modulo: "LUZ Y HOGAR",
          title: "Tu potencia contratada (4,6 kW) supera tus picos registrados: posible ahorro en tarifa 2.0TD",
          body: "Ajustar la potencia punta a 3,45 kW o pasar a PVPC reduce el término fijo unos 14 €/mes sin cortar suministro.",
          severity: "info",
          actions: ["Revisar acción preparada en Módulos"],
          sources: ["RD 897/2017 · Circular CNMC 3/2020"],
          amount: "168.00",
          due_date: null,
          created_at: "2026-11-25T08:00:00Z",
          read_at: null,
        },
      ]);

      this.actions.set(caseId, [
        {
          id: "acc_1",
          case_id: caseId,
          modulo: "luz",
          herramienta: "comparar_tarifa",
          argumentos: { tarifa_destino: "PVPC 2.0TD", potencia_propuesta_kw: 3.45 },
          resumen: "Preparar solicitud de cambio a tarifa regulada PVPC con ajuste a 3,45 kW (ahorro estimado: 14 €/mes)",
          estado: "pendiente",
          created_at: "2026-11-29T10:15:00Z",
          es_error: false,
        },
      ]);
    }
    return this.cases.get(caseId)!;
  }

  upsertFact(
    caseId: string,
    name: string,
    rawValue: unknown,
    source = "user_edit",
    confidence = 0.95,
    anclaje_pdf?: AnclajeVisualPDF
  ): CaseState {
    const c = this.ensureCase(caseId);
    let parsedValue: string | number | boolean = String(rawValue ?? "");
    if (typeof rawValue === "number" || typeof rawValue === "boolean") {
      parsedValue = rawValue;
    } else if (typeof rawValue === "string") {
      const trimmed = rawValue.trim();
      if (trimmed === "true" || trimmed === "false") {
        parsedValue = trimmed === "true";
      } else if (/^-?[\d.\s]+(,\d+)?\s*€?$/.test(trimmed)) {
        const num = Number(trimmed.replace(/[€\s.]/g, "").replace(",", "."));
        if (Number.isFinite(num)) parsedValue = num;
      }
    }

    if (name === "ejercicio_fiscal" || name === "ejercicio") {
      c.ejercicio_fiscal = String(parsedValue);
    } else {
      const nextFact = makeFact(name, parsedValue, source, confidence, anclaje_pdf);
      c.facts = [...c.facts.filter((f) => f.name !== name), nextFact];
    }
    return recomputeCaseDerivedState(c);
  }

  deleteFact(caseId: string, name: string): CaseState {
    const c = this.ensureCase(caseId);
    c.facts = c.facts.filter((f) => f.name !== name);
    return recomputeCaseDerivedState(c);
  }

  dismissEvsiQuestion(caseId: string, claveHecho: string): CaseState {
    const c = this.ensureCase(caseId);
    if (!c.descartadas_evsi.includes(claveHecho)) {
      c.descartadas_evsi = [...c.descartadas_evsi, claveHecho];
    }
    return recomputeCaseDerivedState(c);
  }

  ingestZeroTrustResult(caseId: string, resultado: ResultadoIngestaZeroTrust): CaseState {
    const c = this.ensureCase(caseId);
    for (const h of resultado.hechos_extraidos) {
      if (h.estado === "promocionado_gemelo" && h.confianza === 1.0) {
        const nextFact = makeFact(
          h.clave_hecho,
          h.valor,
          `zerotrust:${resultado.tipo_documento}`,
          1.0,
          h.anclaje_pdf
        );
        c.facts = [...c.facts.filter((f) => f.name !== h.clave_hecho), nextFact];
      }
    }
    return recomputeCaseDerivedState(c);
  }

  registerDryRunAction(caseId: string, paquete: PaqueteDryRunSoberano): PendingAction {
    this.ensureCase(caseId);
    const list = this.actions.get(caseId) || [];
    const actionId = `acc_${paquete.id_tramite}`;
    const action: PendingAction = {
      id: actionId,
      case_id: caseId,
      modulo: "fiscal",
      herramienta: `presentar_modelo_${paquete.modelo}_dry_run`,
      argumentos: {
        modelo: paquete.modelo,
        ejercicio: paquete.ejercicio,
        fichero: paquete.nombre_fichero_oficial,
        ahorro_neto_detectado: paquete.ahorro_neto_detectado,
        sha256: paquete.sello_criptografico.payload_sha256,
      },
      resumen: `Presentación asistida Modelo ${paquete.modelo.toUpperCase()} (${paquete.nombre_fichero_oficial}) · Ahorro detectado: ${Number(paquete.ahorro_neto_detectado).toLocaleString("es-ES", { minimumFractionDigits: 2 })} €`,
      estado: "pendiente",
      created_at: new Date().toISOString(),
      es_error: false,
      dry_run_id: paquete.id_tramite,
      sello_criptografico: paquete.sello_criptografico,
    };
    const filtered = list.filter((a) => a.id !== actionId);
    this.actions.set(caseId, [action, ...filtered]);
    return action;
  }
}

export const store = new AppMemoryStore();
export { DEFAULT_USER };
