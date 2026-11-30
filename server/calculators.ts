import { formatSpanishAmount, ProvenanceGraph } from "./provenance.ts";
import type { ProvenanceNode } from "./provenance.ts";

export interface LineaCalculo {
  concepto: string;
  importe: string;
  referencia: string;
  id_cifra?: string;
  casilla_aeat?: string;
}

export interface TramoEscala {
  hasta: number | null;
  tipo: number;
}

// Official estatal + autonómica scales from asistente/ambitos/fiscal/data/irpf_2025.json
const ESCALA_GENERAL_ESTATAL: TramoEscala[] = [
  { hasta: 12450, tipo: 0.095 },
  { hasta: 20200, tipo: 0.12 },
  { hasta: 35200, tipo: 0.15 },
  { hasta: 60000, tipo: 0.185 },
  { hasta: 300000, tipo: 0.225 },
  { hasta: null, tipo: 0.245 },
];

const ESCALA_AHORRO_TOTAL_2025: TramoEscala[] = [
  { hasta: 6000, tipo: 0.19 },
  { hasta: 50000, tipo: 0.21 },
  { hasta: 200000, tipo: 0.23 },
  { hasta: 300000, tipo: 0.27 },
  { hasta: null, tipo: 0.30 },
];

export const ESCALAS_AUTONOMICAS: Record<string, { tramos: TramoEscala[]; referencia: string }> = {
  Madrid: {
    referencia: "DL 1/2010 CAM, art. 1 (deflactada)",
    tramos: [
      { hasta: 13362.22, tipo: 0.085 },
      { hasta: 19004.63, tipo: 0.107 },
      { hasta: 35425.68, tipo: 0.128 },
      { hasta: 57320.40, tipo: 0.174 },
      { hasta: null, tipo: 0.205 },
    ],
  },
  Cataluña: {
    referencia: "Ley 24/2010 Cataluña / DL 5/2025",
    tramos: [
      { hasta: 12500, tipo: 0.095 },
      { hasta: 22000, tipo: 0.125 },
      { hasta: 33000, tipo: 0.16 },
      { hasta: 53407.2, tipo: 0.19 },
      { hasta: 90000, tipo: 0.215 },
      { hasta: 120000, tipo: 0.235 },
      { hasta: 175000, tipo: 0.245 },
      { hasta: null, tipo: 0.255 },
    ],
  },
  Andalucía: {
    referencia: "Ley 5/2021 Andalucía, art. 23",
    tramos: [
      { hasta: 13000, tipo: 0.095 },
      { hasta: 21100, tipo: 0.12 },
      { hasta: 35200, tipo: 0.15 },
      { hasta: 60000, tipo: 0.185 },
      { hasta: null, tipo: 0.225 },
    ],
  },
  "Comunidad Valenciana": {
    referencia: "Ley 13/1997 C. Valenciana, art. 2",
    tramos: [
      { hasta: 12000, tipo: 0.09 },
      { hasta: 22000, tipo: 0.12 },
      { hasta: 32000, tipo: 0.15 },
      { hasta: 42000, tipo: 0.175 },
      { hasta: 52000, tipo: 0.20 },
      { hasta: 65000, tipo: 0.225 },
      { hasta: 80000, tipo: 0.25 },
      { hasta: null, tipo: 0.295 },
    ],
  },
  Galicia: {
    referencia: "DL 1/2011 Galicia, art. 5",
    tramos: [
      { hasta: 12985.35, tipo: 0.09 },
      { hasta: 21068.25, tipo: 0.1165 },
      { hasta: 35200, tipo: 0.149 },
      { hasta: 60000, tipo: 0.184 },
      { hasta: null, tipo: 0.225 },
    ],
  },
  Aragón: {
    referencia: "DL 1/2005 Aragón, art. 110-1",
    tramos: [
      { hasta: 13072.5, tipo: 0.095 },
      { hasta: 21210, tipo: 0.125 },
      { hasta: 35200, tipo: 0.155 },
      { hasta: 50000, tipo: 0.19 },
      { hasta: 70000, tipo: 0.21 },
      { hasta: null, tipo: 0.25 },
    ],
  },
  "Castilla y León": {
    referencia: "DL 1/2013 Castilla y León, art. 2",
    tramos: [
      { hasta: 12450, tipo: 0.09 },
      { hasta: 20200, tipo: 0.12 },
      { hasta: 35200, tipo: 0.14 },
      { hasta: 53407.2, tipo: 0.185 },
      { hasta: null, tipo: 0.215 },
    ],
  },
  Canarias: {
    referencia: "DL 1/2009 Canarias",
    tramos: [
      { hasta: 12999, tipo: 0.09 },
      { hasta: 18507, tipo: 0.115 },
      { hasta: 34666, tipo: 0.14 },
      { hasta: 56507, tipo: 0.185 },
      { hasta: 93907, tipo: 0.235 },
      { hasta: null, tipo: 0.26 },
    ],
  },
  Murcia: {
    referencia: "DL 1/2010 Región de Murcia",
    tramos: [
      { hasta: 13008, tipo: 0.095 },
      { hasta: 21107, tipo: 0.112 },
      { hasta: 35425, tipo: 0.133 },
      { hasta: 60000, tipo: 0.179 },
      { hasta: null, tipo: 0.225 },
    ],
  },
  Cantabria: {
    referencia: "DL 62/2008 Cantabria",
    tramos: [
      { hasta: 13000, tipo: 0.085 },
      { hasta: 21000, tipo: 0.11 },
      { hasta: 35200, tipo: 0.145 },
      { hasta: 60000, tipo: 0.18 },
      { hasta: null, tipo: 0.245 },
    ],
  },
  Extremadura: {
    referencia: "DL 1/2018 Extremadura",
    tramos: [
      { hasta: 12450, tipo: 0.08 },
      { hasta: 20200, tipo: 0.10 },
      { hasta: 24200, tipo: 0.16 },
      { hasta: 35200, tipo: 0.175 },
      { hasta: 60000, tipo: 0.21 },
      { hasta: null, tipo: 0.25 },
    ],
  },
};

export function round2(n: number): number {
  return Math.round((n + Number.EPSILON) * 100) / 100;
}

export function fmt2(n: number): string {
  return round2(n).toFixed(2);
}

function aplicarEscala(base: number, tramos: TramoEscala[]): number {
  if (base <= 0) return 0;
  let cuota = 0;
  let anterior = 0;
  for (const t of tramos) {
    const tope = t.hasta ?? Infinity;
    if (base <= anterior) break;
    const tramoBase = Math.min(base, tope) - anterior;
    cuota += tramoBase * t.tipo;
    anterior = tope;
  }
  return round2(cuota);
}

function reduccionRendimientosTrabajo(rendimientoNetoPrevio: number, otrasRentas: number): number {
  // LIRPF art. 20 (vigente desde RDL 4/2024: máx 7.302 €, umbral superior 19.747,50 €)
  if (rendimientoNetoPrevio <= 0 || otrasRentas > 6500) return 0;
  if (rendimientoNetoPrevio <= 14852) return 7302;
  if (rendimientoNetoPrevio <= 17673.52) {
    return round2(Math.max(0, 7302 - 1.75 * (rendimientoNetoPrevio - 14852)));
  }
  if (rendimientoNetoPrevio < 19747.5) {
    return round2(Math.max(0, 2364.34 - 1.14 * (rendimientoNetoPrevio - 17673.52)));
  }
  return 0;
}

export interface IrpfInput {
  ejercicio?: number;
  comunidad_autonoma?: string;
  tributacion?: "individual" | "conjunta";
  estado_civil?: string;
  edad?: number;
  descendientes?: number;
  descendientes_menores_3?: number;
  rendimiento_trabajo_bruto?: number;
  cotizaciones_ss?: number;
  rendimiento_actividad_neto?: number;
  rendimiento_capital_inmobiliario_neto?: number;
  rendimiento_capital_mobiliario?: number;
  ganancias_patrimoniales_ahorro?: number;
  aportacion_plan_pensiones?: number;
  retenciones?: number;
  alquiler_vivienda_anual?: number;
  donativos?: number;
  inversion_vivienda_pre2013?: number;
}

export interface ResultadoIrpf {
  ejercicio: number;
  comunidad_autonoma: string;
  tributacion: "individual" | "conjunta";
  base_imponible_general: string;
  base_imponible_ahorro: string;
  base_liquidable_general: string;
  cuota_integra: string;
  deducciones_totales: string;
  cuota_liquida: string;
  retenciones: string;
  resultado: string;
  tipo_medio_efectivo: string;
  tipo_marginal_general: string;
  lineas: LineaCalculo[];
  avisos: string[];
  fuente: string;
  provenance: Record<string, ProvenanceNode>;
}

export function calcularIrpf(input: IrpfInput): ResultadoIrpf {
  const ejercicio = input.ejercicio || 2025;
  const ccaa = input.comunidad_autonoma && ESCALAS_AUTONOMICAS[input.comunidad_autonoma] ? input.comunidad_autonoma : "Madrid";
  const tributacion = input.tributacion || "individual";
  const brutoTrabajo = Math.max(0, Number(input.rendimiento_trabajo_bruto || 0));
  const ss = input.cotizaciones_ss !== undefined ? Math.max(0, Number(input.cotizaciones_ss)) : round2(Math.min(brutoTrabajo * 0.0647, 3860));
  const actNeto = Number(input.rendimiento_actividad_neto || 0);
  const inmobNeto = Number(input.rendimiento_capital_inmobiliario_neto || 0);
  const mobAhorro = Number(input.rendimiento_capital_mobiliario || 0);
  const ganAhorro = Number(input.ganancias_patrimoniales_ahorro || 0);
  const retenciones = Math.max(0, Number(input.retenciones || 0));

  const lineas: LineaCalculo[] = [];
  const avisos: string[] = [];

  const graph = new ProvenanceGraph();
  const prefix = `irpf_${ejercicio}`;

  // 1. Rendimientos del trabajo (arts. 17-20 LIRPF)
  let rdtoTrabajoNeto = 0;
  if (brutoTrabajo > 0) {
    graph.register({
      id_cifra: `${prefix}.rendimiento_trabajo_bruto`,
      concepto: "Rendimientos íntegros del trabajo",
      valor: fmt2(brutoTrabajo),
      literal: formatSpanishAmount(brutoTrabajo, "EUR"),
      unidad: "EUR",
      formula: "rendimiento_trabajo_bruto (dato declarado en expediente)",
      casilla_aeat: "Modelo 100 · Casilla [0003]",
      articulo_boe: "art. 17 Ley 35/2006 (LIRPF)",
      boe_id: "BOE-A-2006-20764",
      herramienta: "calcular_irpf",
      entradas: { salario_bruto: formatSpanishAmount(brutoTrabajo, "EUR") },
      depende_de: [],
    });
    lineas.push({
      concepto: "Rendimientos íntegros del trabajo",
      importe: fmt2(brutoTrabajo),
      referencia: "art. 17 LIRPF",
      id_cifra: `${prefix}.rendimiento_trabajo_bruto`,
      casilla_aeat: "[0003]",
    });
    if (ss > 0) {
      lineas.push({ concepto: "Cotizaciones a la Seguridad Social", importe: fmt2(-ss), referencia: "art. 19.2.a) LIRPF", casilla_aeat: "[0013]" });
    }
    const previo = Math.max(0, brutoTrabajo - ss);
    const otrosGastos = Math.min(2000, previo);
    lineas.push({ concepto: "Otros gastos deducibles del trabajo", importe: fmt2(-otrosGastos), referencia: "art. 19.2.f) LIRPF", casilla_aeat: "[0019]" });
    const netoPrevioReduccion = Math.max(0, previo - otrosGastos);
    const otrasRentas = Math.max(0, actNeto) + Math.max(0, inmobNeto) + Math.max(0, mobAhorro) + Math.max(0, ganAhorro);
    const redArt20 = reduccionRendimientosTrabajo(netoPrevioReduccion, otrasRentas);
    if (redArt20 > 0) {
      lineas.push({ concepto: "Reducción por obtención de rendimientos del trabajo", importe: fmt2(-redArt20), referencia: "art. 20 LIRPF", casilla_aeat: "[0023]" });
    }
    rdtoTrabajoNeto = round2(Math.max(0, netoPrevioReduccion - redArt20));
    graph.register({
      id_cifra: `${prefix}.rendimiento_trabajo_neto`,
      concepto: "Rendimiento neto reducido del trabajo",
      valor: fmt2(rdtoTrabajoNeto),
      literal: formatSpanishAmount(rdtoTrabajoNeto, "EUR"),
      unidad: "EUR",
      formula: `max(0, [0003] (${formatSpanishAmount(brutoTrabajo)}) − SS (${formatSpanishAmount(ss)}) − gastos_art19 (${formatSpanishAmount(otrosGastos)}) − reduccion_art20 (${formatSpanishAmount(redArt20)}))`,
      casilla_aeat: "Modelo 100 · Casilla [0025]",
      articulo_boe: "arts. 19 y 20 Ley 35/2006 (LIRPF)",
      boe_id: "BOE-A-2006-20764",
      herramienta: "calcular_irpf",
      entradas: {
        bruto: formatSpanishAmount(brutoTrabajo),
        seguridad_social: formatSpanishAmount(ss),
        gastos_deducibles: formatSpanishAmount(otrosGastos),
        reduccion_art20: formatSpanishAmount(redArt20),
      },
      depende_de: [`${prefix}.rendimiento_trabajo_bruto`],
    });
    lineas.push({
      concepto: "Rendimiento neto reducido del trabajo",
      importe: fmt2(rdtoTrabajoNeto),
      referencia: "arts. 19 y 20 LIRPF",
      id_cifra: `${prefix}.rendimiento_trabajo_neto`,
      casilla_aeat: "[0025]",
    });
  }

  if (actNeto !== 0) {
    lineas.push({ concepto: "Rendimiento neto de actividades económicas", importe: fmt2(actNeto), referencia: "art. 28 LIRPF" });
  }
  if (inmobNeto !== 0) {
    lineas.push({ concepto: "Rendimiento neto del capital inmobiliario", importe: fmt2(inmobNeto), referencia: "arts. 22 y 23 LIRPF" });
  }

  const biGeneral = round2(Math.max(0, rdtoTrabajoNeto + actNeto + inmobNeto));
  const biAhorro = round2(Math.max(0, mobAhorro + ganAhorro));

  graph.register({
    id_cifra: `${prefix}.base_imponible_general`,
    concepto: "Base imponible general",
    valor: fmt2(biGeneral),
    literal: formatSpanishAmount(biGeneral, "EUR"),
    unidad: "EUR",
    formula: `max(0, rdto_trabajo_neto (${formatSpanishAmount(rdtoTrabajoNeto)}) + actividad_neto (${formatSpanishAmount(actNeto)}) + inmobiliario_neto (${formatSpanishAmount(inmobNeto)}))`,
    casilla_aeat: "Modelo 100 · Casilla [0435]",
    articulo_boe: "art. 48 Ley 35/2006 (LIRPF)",
    boe_id: "BOE-A-2006-20764",
    herramienta: "calcular_irpf",
    entradas: {
      trabajo_neto: formatSpanishAmount(rdtoTrabajoNeto),
      actividad_neto: formatSpanishAmount(actNeto),
      inmobiliario_neto: formatSpanishAmount(inmobNeto),
    },
    depende_de: brutoTrabajo > 0 ? [`${prefix}.rendimiento_trabajo_neto`] : [],
  });
  lineas.push({
    concepto: "Base imponible general",
    importe: fmt2(biGeneral),
    referencia: "art. 48 LIRPF",
    id_cifra: `${prefix}.base_imponible_general`,
    casilla_aeat: "[0435]",
  });
  if (biAhorro > 0) {
    lineas.push({ concepto: "Base imponible del ahorro", importe: fmt2(biAhorro), referencia: "art. 49 LIRPF", casilla_aeat: "[0460]" });
  }

  // Reducciones base imponible: conjunta + plan de pensiones
  let reduccionesBi = 0;
  if (tributacion === "conjunta") {
    const redConjunta = input.estado_civil === "casado" ? 3400 : (Number(input.descendientes || 0) > 0 ? 2150 : 0);
    if (redConjunta > 0) {
      reduccionesBi += redConjunta;
      lineas.push({ concepto: "Reducción por tributación conjunta", importe: fmt2(-redConjunta), referencia: "art. 84.2 LIRPF" });
    }
  }

  const aportacionPlanSolicitada = Math.max(0, Number(input.aportacion_plan_pensiones || 0));
  if (aportacionPlanSolicitada > 0) {
    const limiteRdto = round2(0.30 * Math.max(0, rdtoTrabajoNeto + Math.max(0, actNeto)));
    const maxPlan = Math.min(1500, limiteRdto > 0 ? limiteRdto : 1500);
    const aplicadaPlan = Math.min(aportacionPlanSolicitada, maxPlan, Math.max(0, biGeneral - reduccionesBi));
    if (aportacionPlanSolicitada > 1500) {
      avisos.push("El límite general de aportación individual a planes de pensiones es de 1.500 € anuales (art. 52.1 LIRPF).");
    }
    if (aplicadaPlan > 0) {
      reduccionesBi += aplicadaPlan;
      lineas.push({ concepto: "Reducción por aportaciones a sistemas de previsión social", importe: fmt2(-aplicadaPlan), referencia: "arts. 51 y 52 LIRPF" });
    }
  }

  const blGeneral = round2(Math.max(0, biGeneral - reduccionesBi));
  graph.register({
    id_cifra: `${prefix}.base_liquidable_general`,
    concepto: "Base liquidable general",
    valor: fmt2(blGeneral),
    literal: formatSpanishAmount(blGeneral, "EUR"),
    unidad: "EUR",
    formula: `max(0, [0435] (${formatSpanishAmount(biGeneral)}) − reducciones_base (${formatSpanishAmount(reduccionesBi)}))`,
    casilla_aeat: "Modelo 100 · Casilla [0500]",
    articulo_boe: "art. 50 Ley 35/2006 (LIRPF)",
    boe_id: "BOE-A-2006-20764",
    herramienta: "calcular_irpf",
    entradas: {
      base_imponible_general: formatSpanishAmount(biGeneral),
      reducciones_totales: formatSpanishAmount(reduccionesBi),
    },
    depende_de: [`${prefix}.base_imponible_general`],
  });
  lineas.push({
    concepto: "Base liquidable general",
    importe: fmt2(blGeneral),
    referencia: "art. 50 LIRPF",
    id_cifra: `${prefix}.base_liquidable_general`,
    casilla_aeat: "[0500]",
  });

  // Mínimo personal y familiar (arts. 57-60 LIRPF)
  let minimoPersonal = 5550;
  const edad = Number(input.edad || 38);
  if (edad >= 65) minimoPersonal += 1150;
  if (edad >= 75) minimoPersonal += 1400;

  const numHijos = Math.max(0, Math.min(10, Math.floor(Number(input.descendientes || 0))));
  const cuantiasHijos = [2400, 2700, 4000, 4500];
  let minimoDescendientes = 0;
  for (let i = 0; i < numHijos; i++) {
    const cuantia = cuantiasHijos[Math.min(i, 3)];
    // En declaración individual con cónyuge se prorratea al 50% por defecto salvo monoparental
    const factor = tributacion === "individual" && input.estado_civil === "casado" ? 0.5 : 1;
    minimoDescendientes += cuantia * factor;
  }
  const menores3 = Math.min(numHijos, Math.max(0, Math.floor(Number(input.descendientes_menores_3 || 0))));
  if (menores3 > 0) {
    const factor = tributacion === "individual" && input.estado_civil === "casado" ? 0.5 : 1;
    minimoDescendientes += menores3 * 2800 * factor;
  }
  const minimoTotal = round2(minimoPersonal + minimoDescendientes);
  graph.register({
    id_cifra: `${prefix}.minimo_personal_familiar`,
    concepto: "Mínimo personal y familiar",
    valor: fmt2(minimoTotal),
    literal: formatSpanishAmount(minimoTotal, "EUR"),
    unidad: "EUR",
    formula: `minimo_personal (${formatSpanishAmount(minimoPersonal)}) + minimo_descendientes (${formatSpanishAmount(minimoDescendientes)})`,
    casilla_aeat: "Modelo 100 · Casilla [0519]",
    articulo_boe: "arts. 57 y 58 Ley 35/2006 (LIRPF)",
    boe_id: "BOE-A-2006-20764",
    herramienta: "calcular_irpf",
    entradas: {
      minimo_contribuyente: formatSpanishAmount(minimoPersonal),
      minimo_descendientes: formatSpanishAmount(minimoDescendientes),
    },
    depende_de: [],
  });
  lineas.push({
    concepto: "Mínimo personal y familiar",
    importe: fmt2(minimoTotal),
    referencia: "arts. 57 y 58 LIRPF",
    id_cifra: `${prefix}.minimo_personal_familiar`,
    casilla_aeat: "[0519]",
  });

  // Escalas general estatal y autonómica
  const escalaAuto = ESCALAS_AUTONOMICAS[ccaa].tramos;
  const cuotaEstatalGeneral = Math.max(0, aplicarEscala(blGeneral, ESCALA_GENERAL_ESTATAL) - aplicarEscala(minimoTotal, ESCALA_GENERAL_ESTATAL));
  const cuotaAutoGeneral = Math.max(0, aplicarEscala(blGeneral, escalaAuto) - aplicarEscala(minimoTotal, escalaAuto));

  const cuotaAhorro = aplicarEscala(biAhorro, ESCALA_AHORRO_TOTAL_2025);
  const cuotaIntegra = round2(cuotaEstatalGeneral + cuotaAutoGeneral + cuotaAhorro);

  graph.register({
    id_cifra: `${prefix}.cuota_integra`,
    concepto: "Cuota íntegra total (estatal + autonómica)",
    valor: fmt2(cuotaIntegra),
    literal: formatSpanishAmount(cuotaIntegra, "EUR"),
    unidad: "EUR",
    formula: `cuota_estatal (${formatSpanishAmount(cuotaEstatalGeneral)}) + cuota_autonomica_${ccaa} (${formatSpanishAmount(cuotaAutoGeneral)}) + cuota_ahorro (${formatSpanishAmount(cuotaAhorro)})`,
    casilla_aeat: "Modelo 100 · Casillas [0545] + [0546]",
    articulo_boe: `arts. 62, 63 y 73 LIRPF y ${ESCALAS_AUTONOMICAS[ccaa].referencia}`,
    boe_id: "BOE-A-2006-20764",
    herramienta: "calcular_irpf",
    entradas: {
      cuota_estatal_general: formatSpanishAmount(cuotaEstatalGeneral),
      cuota_autonomica_general: formatSpanishAmount(cuotaAutoGeneral),
      cuota_ahorro: formatSpanishAmount(cuotaAhorro),
    },
    depende_de: [`${prefix}.base_liquidable_general`, `${prefix}.minimo_personal_familiar`],
  });

  lineas.push({ concepto: "Cuota íntegra estatal general", importe: fmt2(cuotaEstatalGeneral), referencia: "art. 63.1 LIRPF", casilla_aeat: "[0545]" });
  lineas.push({ concepto: `Cuota íntegra autonómica (${ccaa})`, importe: fmt2(cuotaAutoGeneral), referencia: ESCALAS_AUTONOMICAS[ccaa].referencia, casilla_aeat: "[0546]" });
  if (cuotaAhorro > 0) {
    lineas.push({ concepto: "Cuota íntegra del ahorro", importe: fmt2(cuotaAhorro), referencia: "arts. 66 y 76 LIRPF" });
  }
  lineas.push({
    concepto: "Cuota íntegra total",
    importe: fmt2(cuotaIntegra),
    referencia: "arts. 62 y 73 LIRPF",
    id_cifra: `${prefix}.cuota_integra`,
    casilla_aeat: "[0545]+[0546]",
  });

  // Deducciones: donativos (Ley 49/2002: 80% primeros 250 €, 40% resto), alquiler autonómico orientativo, vivienda pre-2013 (15% s/ máx 9.040 €)
  let deducciones = 0;
  const donativos = Math.max(0, Number(input.donativos || 0));
  if (donativos > 0) {
    const dedDon = round2(Math.min(donativos, 250) * 0.80 + Math.max(0, donativos - 250) * 0.40);
    deducciones += dedDon;
    lineas.push({ concepto: "Deducción por donativos (Ley 49/2002)", importe: fmt2(-dedDon), referencia: "art. 68.3 LIRPF y art. 19 Ley 49/2002" });
  }
  const vivPre2013 = Math.max(0, Number(input.inversion_vivienda_pre2013 || 0));
  if (vivPre2013 > 0) {
    const dedViv = round2(Math.min(vivPre2013, 9040) * 0.15);
    deducciones += dedViv;
    lineas.push({ concepto: "Deducción por inversión en vivienda habitual (régimen transitorio pre-2013)", importe: fmt2(-dedViv), referencia: "DT 18.ª LIRPF" });
  }
  const alquiler = Math.max(0, Number(input.alquiler_vivienda_anual || 0));
  if (alquiler > 0 && edad < 40 && biGeneral + biAhorro <= 26414.22) {
    const topeAlq = ccaa === "Madrid" ? 1237.2 : 600;
    const pctAlq = ccaa === "Madrid" ? 0.30 : 0.10;
    const dedAlq = round2(Math.min(alquiler * pctAlq, topeAlq));
    deducciones += dedAlq;
    lineas.push({ concepto: `Deducción autonómica por arrendamiento (${ccaa})`, importe: fmt2(-dedAlq), referencia: ESCALAS_AUTONOMICAS[ccaa].referencia });
  }

  const cuotaLiquida = round2(Math.max(0, cuotaIntegra - deducciones));
  graph.register({
    id_cifra: `${prefix}.cuota_liquida`,
    concepto: "Cuota líquida total IRPF",
    valor: fmt2(cuotaLiquida),
    literal: formatSpanishAmount(cuotaLiquida, "EUR"),
    unidad: "EUR",
    formula: `max(0, cuota_integra (${formatSpanishAmount(cuotaIntegra)}) − deducciones (${formatSpanishAmount(deducciones)}))`,
    casilla_aeat: "Modelo 100 · Casilla [0595]",
    articulo_boe: "arts. 67 y 77 Ley 35/2006 (LIRPF)",
    boe_id: "BOE-A-2006-20764",
    herramienta: "calcular_irpf",
    entradas: {
      cuota_integra: formatSpanishAmount(cuotaIntegra),
      deducciones_aplicadas: formatSpanishAmount(deducciones),
    },
    depende_de: [`${prefix}.cuota_integra`],
  });
  lineas.push({
    concepto: "Cuota líquida total",
    importe: fmt2(cuotaLiquida),
    referencia: "arts. 67 y 77 LIRPF",
    id_cifra: `${prefix}.cuota_liquida`,
    casilla_aeat: "[0595]",
  });

  if (retenciones > 0) {
    graph.register({
      id_cifra: `${prefix}.retenciones`,
      concepto: "Retenciones y pagos a cuenta soportados",
      valor: fmt2(retenciones),
      literal: formatSpanishAmount(retenciones, "EUR"),
      unidad: "EUR",
      formula: "retenciones_trabajo + pagos_a_cuenta (dato certificado)",
      casilla_aeat: "Modelo 100 · Casilla [0596]",
      articulo_boe: "art. 79 Ley 35/2006 (LIRPF)",
      boe_id: "BOE-A-2006-20764",
      herramienta: "calcular_irpf",
      entradas: { retenciones_declaradas: formatSpanishAmount(retenciones) },
      depende_de: [],
    });
    lineas.push({
      concepto: "Retenciones y pagos a cuenta soportados",
      importe: fmt2(-retenciones),
      referencia: "art. 79 LIRPF",
      id_cifra: `${prefix}.retenciones`,
      casilla_aeat: "[0596]",
    });
  }

  const resultado = round2(cuotaLiquida - retenciones);
  graph.register({
    id_cifra: `${prefix}.cuota_diferencial`,
    concepto: resultado >= 0 ? "Cuota diferencial (a ingresar)" : "Cuota diferencial (a devolver)",
    valor: fmt2(resultado),
    literal: formatSpanishAmount(resultado, "EUR"),
    unidad: "EUR",
    formula: `[0595] cuota_liquida (${formatSpanishAmount(cuotaLiquida)}) − [0596] retenciones (${formatSpanishAmount(retenciones)})`,
    casilla_aeat: "Modelo 100 · Casilla [0670]",
    articulo_boe: "art. 79 Ley 35/2006 (LIRPF)",
    boe_id: "BOE-A-2006-20764",
    herramienta: "calcular_irpf",
    entradas: {
      cuota_liquida_0595: formatSpanishAmount(cuotaLiquida),
      retenciones_0596: formatSpanishAmount(retenciones),
    },
    depende_de: retenciones > 0 ? [`${prefix}.cuota_liquida`, `${prefix}.retenciones`] : [`${prefix}.cuota_liquida`],
  });
  lineas.push({
    concepto: resultado >= 0 ? "Resultado de la declaración (a ingresar)" : "Resultado de la declaración (a devolver)",
    importe: fmt2(resultado),
    referencia: "art. 79 LIRPF",
    id_cifra: `${prefix}.cuota_diferencial`,
    casilla_aeat: "[0670]",
  });

  // Tipo marginal general
  const tramoEst = ESCALA_GENERAL_ESTATAL.find((t) => t.hasta === null || blGeneral <= t.hasta) || ESCALA_GENERAL_ESTATAL[ESCALA_GENERAL_ESTATAL.length - 1];
  const tramoAut = escalaAuto.find((t) => t.hasta === null || blGeneral <= t.hasta) || escalaAuto[escalaAuto.length - 1];
  const marginal = round2((tramoEst.tipo + tramoAut.tipo) * 100);
  const rentaTotal = biGeneral + biAhorro;
  const tipoMedio = rentaTotal > 0 ? round2((cuotaLiquida / rentaTotal) * 100) : 0;

  graph.register({
    id_cifra: `${prefix}.tipo_marginal_general`,
    concepto: `Tipo marginal general combinado (Estatal + ${ccaa})`,
    valor: fmt2(marginal),
    literal: formatSpanishAmount(marginal, "%"),
    unidad: "%",
    formula: `(marginal_estatal (${round2(tramoEst.tipo * 100)} %) + marginal_${ccaa} (${round2(tramoAut.tipo * 100)} %))`,
    casilla_aeat: "Escalas arts. 63 y 74 LIRPF",
    articulo_boe: `art. 63 LIRPF y ${ESCALAS_AUTONOMICAS[ccaa].referencia}`,
    boe_id: "BOE-A-2006-20764",
    herramienta: "calcular_irpf",
    entradas: {
      base_liquidable_general: formatSpanishAmount(blGeneral),
      tramo_estatal: `${round2(tramoEst.tipo * 100)} %`,
      tramo_autonomico: `${round2(tramoAut.tipo * 100)} %`,
    },
    depende_de: [`${prefix}.base_liquidable_general`],
  });

  return {
    ejercicio,
    comunidad_autonoma: ccaa,
    tributacion,
    base_imponible_general: fmt2(biGeneral),
    base_imponible_ahorro: fmt2(biAhorro),
    base_liquidable_general: fmt2(blGeneral),
    cuota_integra: fmt2(cuotaIntegra),
    deducciones_totales: fmt2(deducciones),
    cuota_liquida: fmt2(cuotaLiquida),
    retenciones: fmt2(retenciones),
    resultado: fmt2(resultado),
    tipo_medio_efectivo: fmt2(tipoMedio),
    tipo_marginal_general: fmt2(marginal),
    lineas,
    avisos,
    fuente: `Ley 35/2006 del IRPF (BOE-A-2006-20764) y escala autonómica de ${ccaa} · ejercicio ${ejercicio}`,
    provenance: graph.toRecord(),
  };
}

// --- Autónomos: Rendimiento Actividad (art. 28 LIRPF y art. 30 RIRPF) ---
export interface ActividadInput {
  ejercicio?: number;
  ingresos_integros: number;
  cuota_autonomos?: number;
  suministros?: number;
  alquiler_local?: number;
  servicios_profesionales?: number;
  amortizaciones?: number;
  otros_gastos?: number;
  aplicar_dificil_justificacion?: boolean;
}

export function calcularActividad(inp: ActividadInput) {
  const ejercicio = inp.ejercicio || 2025;
  const ingresos = Math.max(0, Number(inp.ingresos_integros || 0));
  const reta = Math.max(0, Number(inp.cuota_autonomos || 0));
  const suministros = Math.max(0, Number(inp.suministros || 0));
  const alquiler = Math.max(0, Number(inp.alquiler_local || 0));
  const gestoria = Math.max(0, Number(inp.servicios_profesionales || 0));
  const amort = Math.max(0, Number(inp.amortizaciones || 0));
  const otros = Math.max(0, Number(inp.otros_gastos || 0));
  const gastosTotales = round2(reta + suministros + alquiler + gestoria + amort + otros);
  const previo = round2(ingresos - gastosTotales);
  const aplicarGDJ = inp.aplicar_dificil_justificacion !== false;
  const dificil = aplicarGDJ && previo > 0 ? round2(Math.min(2000, previo * 0.05)) : 0;
  const neto = round2(previo - dificil);

  const lineas: LineaCalculo[] = [
    { concepto: "Ingresos íntegros de la actividad", importe: fmt2(ingresos), referencia: "art. 28 LIRPF" },
  ];
  if (reta > 0) lineas.push({ concepto: "Cuotas Seguridad Social (RETA)", importe: fmt2(-reta), referencia: "art. 30.2.1.ª RIRPF" });
  if (suministros > 0) lineas.push({ concepto: "Suministros afectos", importe: fmt2(-suministros), referencia: "art. 30.2.5.ª.b) RIRPF" });
  if (alquiler > 0) lineas.push({ concepto: "Arrendamiento de local u oficina", importe: fmt2(-alquiler), referencia: "art. 28 LIRPF" });
  if (gestoria > 0) lineas.push({ concepto: "Servicios de profesionales independientes", importe: fmt2(-gestoria), referencia: "art. 28 LIRPF" });
  if (amort > 0) lineas.push({ concepto: "Amortizaciones fiscalmente deducibles", importe: fmt2(-amort), referencia: "art. 30.1.ª RIRPF" });
  if (otros > 0) lineas.push({ concepto: "Otros gastos fiscalmente deducibles", importe: fmt2(-otros), referencia: "art. 28 LIRPF" });
  lineas.push({ concepto: "Rendimiento neto previo", importe: fmt2(previo), referencia: "art. 30 RIRPF" });
  if (dificil > 0) {
    lineas.push({
      concepto: "Provisiones deducibles y gastos de difícil justificación (5 %, máx. 2.000 €)",
      importe: fmt2(-dificil),
      referencia: "art. 30.2.ª RIRPF",
    });
  }
  lineas.push({ concepto: "Rendimiento neto de la actividad", importe: fmt2(neto), referencia: "art. 30 RIRPF" });

  return {
    ejercicio,
    ingresos_integros: fmt2(ingresos),
    gastos_deducibles: fmt2(gastosTotales),
    gastos_dificil_justificacion: fmt2(dificil),
    rendimiento_actividad_neto: fmt2(neto),
    rendimiento_neto: fmt2(neto),
    lineas,
    avisos: [
      "Estimación directa simplificada (art. 30 RIRPF). El cálculo no valora la afectación exclusiva o parcial de cada factura.",
    ],
    fuente: "Real Decreto 439/2007 (RIRPF, BOE-A-2007-6820), art. 30",
  };
}

// --- Autónomos: Modelo 130 (arts. 109-111 RIRPF) ---
export interface Modelo130Req {
  ejercicio?: number;
  trimestre: number;
  ingresos_acumulados: number;
  gastos_acumulados: number;
  retenciones_acumuladas?: number;
  pagos_trimestres_anteriores?: number;
  aplicar_gastos_dificil_justificacion?: boolean;
  actividad_profesional?: boolean;
}

export function calcularModelo130(inp: Modelo130Req) {
  const ejercicio = inp.ejercicio || 2025;
  const trimestre = Math.min(4, Math.max(1, Number(inp.trimestre || 1)));
  const ingresos = Math.max(0, Number(inp.ingresos_acumulados || 0));
  const gastos = Math.max(0, Number(inp.gastos_acumulados || 0));
  const retenciones = Math.max(0, Number(inp.retenciones_acumuladas || 0));
  const pagosPrevios = trimestre === 1 ? 0 : Math.max(0, Number(inp.pagos_trimestres_anteriores || 0));
  const previo = round2(ingresos - gastos);
  const dificil = inp.aplicar_gastos_dificil_justificacion !== false && previo > 0 ? round2(Math.min(2000, previo * 0.05)) : 0;
  const netoAcumulado = round2(previo - dificil);
  const pagoSobreRdto = round2(Math.max(0, netoAcumulado) * 0.20);
  const esProf = inp.actividad_profesional !== false;
  const restante = pagoSobreRdto - pagosPrevios - (esProf ? retenciones : 0);
  const resultado = round2(Math.max(0, restante));

  const lineas: LineaCalculo[] = [
    { concepto: "Ingresos íntegros acumulados desde el 1 de enero", importe: fmt2(ingresos), referencia: "art. 110.1.a) RIRPF" },
    { concepto: "Gastos deducibles acumulados desde el 1 de enero", importe: fmt2(-gastos), referencia: "art. 110.1.a) RIRPF" },
  ];
  if (dificil > 0) {
    lineas.push({ concepto: "Gastos de difícil justificación (5 %, máx. 2.000 €)", importe: fmt2(-dificil), referencia: "art. 30.2.ª RIRPF" });
  }
  lineas.push({ concepto: "Rendimiento neto acumulado", importe: fmt2(netoAcumulado), referencia: "art. 110.1.a) RIRPF" });
  lineas.push({ concepto: "20 % del rendimiento neto acumulado", importe: fmt2(pagoSobreRdto), referencia: "art. 110.1.a) RIRPF" });
  if (pagosPrevios > 0) {
    lineas.push({ concepto: "Pagos fraccionados de trimestres anteriores", importe: fmt2(-pagosPrevios), referencia: "art. 110.1.a) RIRPF" });
  }
  if (esProf && retenciones > 0) {
    lineas.push({ concepto: "Retenciones e ingresos a cuenta soportados desde el 1 de enero", importe: fmt2(-retenciones), referencia: "art. 110.3.a) RIRPF" });
  }
  lineas.push({ concepto: "Resultado del pago fraccionado (Modelo 130)", importe: fmt2(resultado), referencia: "arts. 110 y 111 RIRPF" });

  const avisos: string[] = [];
  if (restante < 0) {
    avisos.push("Las retenciones y pagos previos superan el 20 % del rendimiento: se presenta declaración negativa (0,00 €) y el exceso se regulariza en el IRPF anual (art. 111.1 RIRPF).");
  }
  if (esProf) {
    avisos.push("Recuerda: si al menos el 70 % de los ingresos de la actividad profesional del año anterior llevó retención, no existe obligación de presentar el modelo 130 (art. 109.2 RIRPF).");
  }

  return {
    ejercicio,
    trimestre,
    rendimiento_neto_acumulado: fmt2(netoAcumulado),
    pago_sobre_rendimiento: fmt2(pagoSobreRdto),
    resultado: fmt2(resultado),
    a_ingresar: fmt2(resultado),
    lineas,
    avisos,
    fuente: "Real Decreto 439/2007 (RIRPF, BOE-A-2007-6820), arts. 109 a 111",
  };
}

// --- Autónomos: Modelo 303 (arts. 90, 91 y 99 LIVA) ---
export interface Modelo303Req {
  ejercicio?: number;
  trimestre: number;
  base_tipo_general?: number;
  base_tipo_reducido?: number;
  base_tipo_superreducido?: number;
  cuotas_soportadas_deducibles?: number;
  cuotas_soportadas_bienes_inversion?: number;
  cuotas_a_compensar_periodos_anteriores?: number;
}

export function calcularModelo303(inp: Modelo303Req) {
  const ejercicio = inp.ejercicio || 2025;
  const trimestre = Math.min(4, Math.max(1, Number(inp.trimestre || 1)));
  const b21 = Math.max(0, Number(inp.base_tipo_general || 0));
  const b10 = Math.max(0, Number(inp.base_tipo_reducido || 0));
  const b4 = Math.max(0, Number(inp.base_tipo_superreducido || 0));
  const sopCorr = Math.max(0, Number(inp.cuotas_soportadas_deducibles || 0));
  const sopInv = Math.max(0, Number(inp.cuotas_soportadas_bienes_inversion || 0));
  const compensarAnt = Math.max(0, Number(inp.cuotas_a_compensar_periodos_anteriores || 0));

  const lineas: LineaCalculo[] = [];
  let devengado = 0;
  if (b21 > 0) {
    const c = round2(b21 * 0.21);
    devengado += c;
    lineas.push({ concepto: `IVA devengado al tipo general (21 % de ${fmt2(b21)} €)`, importe: fmt2(c), referencia: "art. 90.uno LIVA" });
  }
  if (b10 > 0) {
    const c = round2(b10 * 0.10);
    devengado += c;
    lineas.push({ concepto: `IVA devengado al tipo reducido (10 % de ${fmt2(b10)} €)`, importe: fmt2(c), referencia: "art. 91.uno LIVA" });
  }
  if (b4 > 0) {
    const c = round2(b4 * 0.04);
    devengado += c;
    lineas.push({ concepto: `IVA devengado al tipo superreducido (4 % de ${fmt2(b4)} €)`, importe: fmt2(c), referencia: "art. 91.dos LIVA" });
  }
  devengado = round2(devengado);
  lineas.push({ concepto: "Total IVA devengado", importe: fmt2(devengado), referencia: "arts. 90 y 91 LIVA" });

  const deducible = round2(sopCorr + sopInv);
  if (sopCorr > 0) {
    lineas.push({ concepto: "IVA soportado deducible en operaciones corrientes", importe: fmt2(-sopCorr), referencia: "art. 99.uno LIVA" });
  }
  if (sopInv > 0) {
    lineas.push({ concepto: "IVA soportado deducible en bienes de inversión", importe: fmt2(-sopInv), referencia: "art. 99.uno LIVA" });
  }
  const diferencia = round2(devengado - deducible);
  lineas.push({ concepto: "Diferencia del trimestre", importe: fmt2(diferencia), referencia: "art. 99.uno LIVA" });

  if (compensarAnt > 0) {
    lineas.push({ concepto: "Cuotas a compensar de períodos anteriores", importe: fmt2(-compensarAnt), referencia: "art. 99.cinco LIVA" });
  }
  const resultado = round2(diferencia - compensarAnt);
  const saldoCompensar = round2(Math.max(0, -resultado));
  const tipoResultado = resultado > 0 ? "a_ingresar" : resultado < 0 ? "a_compensar" : "cero";
  const puedeSolicitarDevolucion = trimestre === 4 && saldoCompensar > 0;

  lineas.push({ concepto: "Resultado de la autoliquidación (Modelo 303)", importe: fmt2(resultado), referencia: "art. 99 LIVA" });

  const avisos: string[] = [];
  if (saldoCompensar > 0) {
    avisos.push(
      puedeSolicitarDevolucion
        ? `Quedan ${fmt2(saldoCompensar)} € a tu favor: al ser el 4T puedes solicitar la devolución (art. 115.uno LIVA) o dejarlos a compensar.`
        : `Quedan ${fmt2(saldoCompensar)} € a compensar para los trimestres siguientes; la devolución general se solicita en el 4T (art. 115.uno LIVA).`
    );
  }
  avisos.push("Régimen general, operaciones interiores (arts. 90, 91 y 99 Ley 37/1992 del IVA).");

  return {
    ejercicio,
    trimestre,
    iva_devengado: fmt2(devengado),
    iva_deducible: fmt2(deducible),
    diferencia: fmt2(diferencia),
    resultado: fmt2(resultado),
    tipo_resultado: tipoResultado,
    saldo_a_compensar: fmt2(saldoCompensar),
    puede_solicitar_devolucion: puedeSolicitarDevolucion,
    lineas,
    avisos,
    fuente: "Ley 37/1992 del Impuesto sobre el Valor Añadido (BOE-A-1992-28740)",
  };
}

// --- Hipoteca: Sistema Francés y Amortización Anticipada (ported from hipoteca/calculo.py) ---
export function cuotaFrancesa(capital: number, tinAnualPct: number, meses: number): number {
  if (meses <= 0 || capital <= 0) return round2(Math.max(0, capital));
  const i = (tinAnualPct / 100) / 12;
  if (i === 0) return round2(capital / meses);
  return round2((capital * i) / (1 - Math.pow(1 + i, -meses)));
}

export function simularHipoteca(params: {
  capital_pendiente: number;
  tin_anual: number;
  meses_restantes: number;
  amortizacion_anticipada?: number;
}) {
  const cap = Math.max(0, Number(params.capital_pendiente || 0));
  const tin = Math.max(0, Number(params.tin_anual || 0));
  const n = Math.max(1, Math.round(Number(params.meses_restantes || 240)));
  const extra = Math.max(0, Math.min(cap, Number(params.amortizacion_anticipada || 0)));

  const cuotaActual = cuotaFrancesa(cap, tin, n);
  const interesesSinAmortizar = round2(Math.max(0, cuotaActual * n - cap));

  const nuevoCapital = round2(Math.max(0, cap - extra));
  // Modo 1: Reducir cuota (mismo plazo)
  const nuevaCuota = cuotaFrancesa(nuevoCapital, tin, n);
  const interesesReduciendoCuota = round2(Math.max(0, nuevaCuota * n - nuevoCapital));
  const ahorroInteresesCuota = round2(Math.max(0, interesesSinAmortizar - interesesReduciendoCuota));

  // Modo 2: Reducir plazo (misma cuota)
  const i = (tin / 100) / 12;
  let nuevosMeses = 0;
  if (nuevoCapital > 0) {
    if (i === 0) {
      nuevosMeses = Math.ceil(nuevoCapital / cuotaActual);
    } else if (cuotaActual > nuevoCapital * i) {
      nuevosMeses = Math.ceil(Math.log(cuotaActual / (cuotaActual - nuevoCapital * i)) / Math.log(1 + i));
    } else {
      nuevosMeses = n;
    }
  }
  const cuotaPlazo = nuevosMeses > 0 ? cuotaFrancesa(nuevoCapital, tin, nuevosMeses) : 0;
  const interesesReduciendoPlazo = round2(Math.max(0, cuotaPlazo * nuevosMeses - nuevoCapital));
  const ahorroInteresesPlazo = round2(Math.max(0, interesesSinAmortizar - interesesReduciendoPlazo));

  return {
    capital_pendiente: fmt2(cap),
    tin_anual: fmt2(tin),
    meses_restantes: n,
    cuota_mensual_actual: fmt2(cuotaActual),
    intereses_totales_actuales: fmt2(interesesSinAmortizar),
    amortizacion_anticipada: fmt2(extra),
    reduciendo_cuota: {
      nueva_cuota_mensual: fmt2(nuevaCuota),
      rebaja_mensual: fmt2(Math.max(0, cuotaActual - nuevaCuota)),
      meses_restantes: n,
      ahorro_intereses: fmt2(ahorroInteresesCuota),
    },
    reduciendo_plazo: {
      cuota_mensual: fmt2(cuotaPlazo),
      nuevos_meses: nuevosMeses,
      meses_recortados: Math.max(0, n - nuevosMeses),
      ahorro_intereses: fmt2(ahorroInteresesPlazo),
    },
    fuente: "Sistema de amortización francés (TIN/12) y art. 23 Ley 5/2019 reguladora de los contratos de crédito inmobiliario (BOE-A-2019-3814)",
  };
}
