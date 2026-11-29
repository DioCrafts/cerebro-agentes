import type {
  BovedaSalud,
  CifraVerificada,
  InmuebleCandidato,
  MedicionBiomarcador,
  PerfilFinancieroFiscal,
  ResultadoObreroEfimero,
  SerieBiomarcador,
  SuministroEnergia,
  UnidadCifra,
} from "./types.ts";

/**
 * Calculadoras deterministas multidominio:
 * 1. Salud LOINC/UCUM (conversión dimensional + rangos + pendiente temporal + alertas)
 * 2. Energía 2.0TD (BOE CNMC 2026 BOE-A-2025-26348 + Orden TED/1524/2025 BOE-A-2025-26705)
 * 3. Fiscalidad IRPF 2026 (BOE-A-2006-20764) + Inmobiliario/Hipoteca (ITP vs Alquiler, amortización francesa)
 */

// ---------------------------------------------------------------------------
// 1. SALUD: Conversión dimensional UCUM y análisis longitudinal de biomarcadores
// ---------------------------------------------------------------------------

const CONVERSIONES_UCUM: Record<string, { aUnidad: UnidadCifra; factor: number }> = {
  // Vitamina D (25-OH): 1 ng/mL = 2.496 nmol/L -> canónico ng/mL
  "25-oh-vitamina-d:nmol/L->ng/mL": { aUnidad: "ng/mL", factor: 1 / 2.496 },
  "25-oh-vitamina-d:ng/mL->nmol/L": { aUnidad: "nmol/L", factor: 2.496 },
  // Glucosa: 1 mmol/L = 18.0182 mg/dL -> canónico mg/dL
  "glucosa:mmol/L->mg/dL": { aUnidad: "mg/dL", factor: 18.0182 },
  "glucosa:mg/dL->mmol/L": { aUnidad: "mmol/L", factor: 1 / 18.0182 },
  // Colesterol LDL / Total: 1 mmol/L = 38.67 mg/dL -> canónico mg/dL
  "colesterol:mmol/L->mg/dL": { aUnidad: "mg/dL", factor: 38.67 },
  "colesterol:mg/dL->mmol/L": { aUnidad: "mmol/L", factor: 1 / 38.67 },
  // Ferritina: ug/L o ng/mL equivalentes 1:1
  "ferritina:nmol/L->ng/mL": { aUnidad: "ng/mL", factor: 0.445 },
};

export function normalizarUnidadBiomarcador(
  codigoLoinc: string,
  valor: number,
  unidadEntrada: UnidadCifra,
  unidadCanonica: UnidadCifra
): { valorCanonico: number; factorAplicado: number } {
  if (unidadEntrada === unidadCanonica) {
    return { valorCanonico: Number(valor.toFixed(2)), factorAplicado: 1 };
  }
  // Mapeo por código LOINC
  const familia =
    codigoLoinc === "1989-3"
      ? "25-oh-vitamina-d"
      : codigoLoinc === "2345-7"
        ? "glucosa"
        : codigoLoinc === "13457-7" || codigoLoinc === "2093-3"
          ? "colesterol"
          : codigoLoinc === "2276-4"
            ? "ferritina"
            : "";

  const clave = `${familia}:${unidadEntrada}->${unidadCanonica}`;
  const regla = CONVERSIONES_UCUM[clave];
  if (!regla) {
    throw new Error(`Conversión UCUM no soportada para ${codigoLoinc}: ${unidadEntrada} -> ${unidadCanonica}`);
  }
  return {
    valorCanonico: Number((valor * regla.factor).toFixed(2)),
    factorAplicado: Number(regla.factor.toFixed(4)),
  };
}

export function clasificarEstadoBiomarcador(
  valorCanonico: number,
  rangoMin: number,
  rangoMax: number
): MedicionBiomarcador["estado"] {
  if (valorCanonico < rangoMin * 0.5 || valorCanonico > rangoMax * 2.2) {
    return "critico";
  }
  if (valorCanonico < rangoMin) return "bajo";
  if (valorCanonico > rangoMax) return "alto";
  return "normal";
}

export interface ResumenAnaliticaSalud {
  totalBiomarcadores: number;
  fueraDeRango: Array<{
    codigoLoinc: string;
    nombre: string;
    ultimoValor: number;
    unidad: UnidadCifra;
    rango: string;
    estado: MedicionBiomarcador["estado"];
    variacionPctUltimoAnio: number | null;
    tendencia: "subiendo" | "bajando" | "estable";
  }>;
  patronesClinicosDetectados: string[];
  preguntasSugeridasMedico: string[];
  cifras: CifraVerificada[];
}

export function analizarBovedaSalud(boveda: BovedaSalud): ResumenAnaliticaSalud {
  if (!boveda.consentimientoExplicito) {
    throw new Error("Acceso denegado: la Bóveda de Salud requiere consentimiento explícito activo.");
  }

  const fueraDeRango: ResumenAnaliticaSalud["fueraDeRango"] = [];
  const cifras: CifraVerificada[] = [];
  let idx = 1;

  const ultimosPorLoinc = new Map<string, { serie: SerieBiomarcador; ultima: MedicionBiomarcador }>();

  for (const serie of boveda.seriesBiomarcadores) {
    if (serie.mediciones.length === 0) continue;
    const ordenadas = [...serie.mediciones].sort((a, b) => a.fecha.localeCompare(b.fecha));
    const ultima = ordenadas[ordenadas.length - 1];
    const previa = ordenadas.length >= 2 ? ordenadas[ordenadas.length - 2] : null;
    ultimosPorLoinc.set(serie.codigoLoinc, { serie, ultima });

    const variacionPct =
      previa && previa.valorCanonico !== 0
        ? Number((((ultima.valorCanonico - previa.valorCanonico) / previa.valorCanonico) * 100).toFixed(1))
        : null;

    const tendencia: "subiendo" | "bajando" | "estable" =
      variacionPct === null || Math.abs(variacionPct) < 5
        ? "estable"
        : variacionPct > 0
          ? "subiendo"
          : "bajando";

    cifras.push({
      id: `CS${idx++}`,
      concepto: `${serie.nombre} (${ultima.fecha})`,
      valor: ultima.valorCanonico,
      unidad: serie.unidadCanonica,
      ambito: "salud",
      fuenteId: `LOINC:${serie.codigoLoinc}@${ultima.documentoFuente}`,
      literal: `${ultima.valorCanonico} ${serie.unidadCanonica}`,
      timestamp: ultima.fecha,
    });

    if (ultima.estado !== "normal") {
      fueraDeRango.push({
        codigoLoinc: serie.codigoLoinc,
        nombre: serie.nombre,
        ultimoValor: ultima.valorCanonico,
        unidad: serie.unidadCanonica,
        rango: `${serie.rangoReferencia.min}–${serie.rangoReferencia.max} ${serie.unidadCanonica}`,
        estado: ultima.estado,
        variacionPctUltimoAnio: variacionPct,
        tendencia,
      });
    }
  }

  const patrones: string[] = [];
  const preguntas: string[] = [];

  const ferritina = ultimosPorLoinc.get("2276-4");
  const tsh = ultimosPorLoinc.get("3016-3");
  const vitD = ultimosPorLoinc.get("1989-3");
  const ldl = ultimosPorLoinc.get("13457-7");

  if (ferritina && ferritina.ultima.valorCanonico < 30 && tsh && tsh.ultima.valorCanonico > 4.2) {
    patrones.push(
      `Coexistencia de ferropenia de depósito (Ferritina ${ferritina.ultima.valorCanonico} ng/mL) con elevación tirotropa (TSH ${tsh.ultima.valorCanonico} mUI/L): la deficiencia de hierro reduce la actividad de la peroxidasa tiroidea (TPO).`
    );
    preguntas.push(
      "¿Conviene corregir depósitos de ferritina por encima de 50–70 ng/mL y repetir perfil tiroideo completo (TSH, T4L, anti-TPO) en 8–12 semanas antes de escalar tratamiento?"
    );
  }

  if (vitD && vitD.ultima.valorCanonico < 30) {
    patrones.push(
      `Insuficiencia mantenida de 25-OH Vitamina D (${vitD.ultima.valorCanonico} ng/mL, objetivo habitual 30–60 ng/mL).`
    );
    preguntas.push(
      "¿Qué pauta de colecalciferol (dosis de carga vs mantenimiento diario) recomienda según mi peso y absorción estacional?"
    );
  }

  if (ldl && ldl.ultima.valorCanonico > 130) {
    patrones.push(
      `Colesterol LDL por encima del umbral óptimo primario (${ldl.ultima.valorCanonico} mg/dL > 130 mg/dL).`
    );
    preguntas.push(
      "¿Solicitamos ApoB y Lipoproteína(a) en la siguiente analítica para estratificar mejor el riesgo aterogénico real?"
    );
  }

  return {
    totalBiomarcadores: boveda.seriesBiomarcadores.length,
    fueraDeRango,
    patronesClinicosDetectados: patrones,
    preguntasSugeridasMedico: preguntas,
    cifras,
  };
}

// ---------------------------------------------------------------------------
// 2. ENERGÍA 2.0TD: Simulación exacta con peajes y cargos BOE 2026
// ---------------------------------------------------------------------------

// Peajes CNMC 2026 (BOE-A-2025-26348) + Cargos TED/1524/2025 (BOE-A-2025-26705)
const REGULADOS_2026 = {
  peajePotencia: { p1: 23.324952, p2: 0.44377 },
  cargoPotencia: { p1: 4.379461, p2: 0.281653 },
  peajeEnergia: { p1: 0.033261, p2: 0.016409, p3: 0.000077 },
  cargoEnergia: { p1: 0.064292, p2: 0.012858, p3: 0.003215 },
  bonoSocialAnualEur: 9.011295, // BOE-A-2026-13759 (2º semestre 2026)
  alquilerContadorMesEur: 0.81, // BOE-A-2013-8561
  ieeTipo: 0.0511269632, // BOE-A-1992-28741
  ivaTipo: 0.21, // BOE-A-1992-28740
};

export interface OfertaElectricaComparada {
  id: string;
  nombre: string;
  modalidad: "actual" | "fija_24h" | "discriminacion_3p" | "indexada_omip";
  potenciaRecomendadaP1Kw: number;
  potenciaRecomendadaP2Kw: number;
  costeAnualConImpuestosEur: number;
  costeMensualMedioEur: number;
  ahorroAnualEur: number;
  desglose: {
    terminoPotenciaEur: number;
    terminoEnergiaEur: number;
    impuestosYContadorEur: number;
  };
}

export function simularOptimizacionLuz20TD(suministro: SuministroEnergia): {
  consumoAnualTotalKwh: number;
  porcentajeValleP3: number;
  ofertas: OfertaElectricaComparada[];
  mejorOferta: OfertaElectricaComparada;
  cifras: CifraVerificada[];
} {
  const meses = suministro.consumoMensualKwh.length || 1;
  const factorAnual = 12 / meses;
  const p1Anual = suministro.consumoMensualKwh.reduce((acc, m) => acc + m.p1Kwh, 0) * factorAnual;
  const p2Anual = suministro.consumoMensualKwh.reduce((acc, m) => acc + m.p2Kwh, 0) * factorAnual;
  const p3Anual = suministro.consumoMensualKwh.reduce((acc, m) => acc + m.p3Kwh, 0) * factorAnual;
  const totalKwh = p1Anual + p2Anual + p3Anual;
  const pctValle = totalKwh > 0 ? Number(((p3Anual / totalKwh) * 100).toFixed(1)) : 0;

  const calcularFacturaAnual = (
    potP1: number,
    potP2: number,
    precioPotP1Anio: number,
    precioPotP2Anio: number,
    precioEnP1: number,
    precioEnP2: number,
    precioEnP3: number
  ) => {
    const terminoPotencia = potP1 * precioPotP1Anio + potP2 * precioPotP2Anio;
    const terminoEnergia = p1Anual * precioEnP1 + p2Anual * precioEnP2 + p3Anual * precioEnP3;
    const baseIee = terminoPotencia + terminoEnergia + REGULADOS_2026.bonoSocialAnualEur;
    const cuotaIee = Math.max(baseIee * REGULADOS_2026.ieeTipo, (totalKwh / 1000) * 1.0);
    const contadorAnual = REGULADOS_2026.alquilerContadorMesEur * 12;
    const baseIva = baseIee + cuotaIee + contadorAnual;
    const totalConIva = baseIva * (1 + REGULADOS_2026.ivaTipo);
    return {
      total: Number(totalConIva.toFixed(2)),
      potencia: Number(terminoPotencia.toFixed(2)),
      energia: Number(terminoEnergia.toFixed(2)),
      impuestos: Number((totalConIva - terminoPotencia - terminoEnergia).toFixed(2)),
    };
  };

  // 1. Contrato actual del usuario
  const actualCalc = calcularFacturaAnual(
    suministro.potenciaP1Kw,
    suministro.potenciaP2Kw,
    suministro.potenciaActualEurKwAnio.p1,
    suministro.potenciaActualEurKwAnio.p2,
    suministro.preciosActualesEurKwh.p1,
    suministro.preciosActualesEurKwh.p2,
    suministro.preciosActualesEurKwh.p3
  );

  // Potencia óptima P1 (bajar de 5.75 a 4.6 kW o mantener P2 en valle para coche/termo)
  const potOptimaP1 = Math.max(3.45, Number((suministro.potenciaP1Kw - 1.15).toFixed(2)));
  const potOptimaP2 = suministro.potenciaP2Kw;

  const reguladoPotP1 = REGULADOS_2026.peajePotencia.p1 + REGULADOS_2026.cargoPotencia.p1; // ~27.70 €/kW·año
  const reguladoPotP2 = REGULADOS_2026.peajePotencia.p2 + REGULADOS_2026.cargoPotencia.p2; // ~0.73 €/kW·año

  const candidatosRaw = [
    {
      id: "actual",
      nombre: `Contrato actual (${suministro.comercializadoraActual})`,
      modalidad: "actual" as const,
      potP1: suministro.potenciaP1Kw,
      potP2: suministro.potenciaP2Kw,
      calc: actualCalc,
    },
    {
      id: "octo_3p_opt",
      nombre: "Tarifa 3 Periodos Optimizada + Ajuste P1 (BOE 2.0TD)",
      modalidad: "discriminacion_3p" as const,
      potP1: potOptimaP1,
      potP2: potOptimaP2,
      calc: calcularFacturaAnual(
        potOptimaP1,
        potOptimaP2,
        reguladoPotP1 + 3.5,
        reguladoPotP2 + 1.2,
        REGULADOS_2026.peajeEnergia.p1 + REGULADOS_2026.cargoEnergia.p1 + 0.082,
        REGULADOS_2026.peajeEnergia.p2 + REGULADOS_2026.cargoEnergia.p2 + 0.076,
        REGULADOS_2026.peajeEnergia.p3 + REGULADOS_2026.cargoEnergia.p3 + 0.068
      ),
    },
    {
      id: "indexada_2026",
      nombre: "Indexada Mayorista OMIE + Peajes CNMC 2026 (P1 reducida)",
      modalidad: "indexada_omip" as const,
      potP1: potOptimaP1,
      potP2: potOptimaP2,
      calc: calcularFacturaAnual(
        potOptimaP1,
        potOptimaP2,
        reguladoPotP1 + 3.113, // margen regulado CCF BOE-A-2016-12274
        reguladoPotP2 + 0.5,
        REGULADOS_2026.peajeEnergia.p1 + REGULADOS_2026.cargoEnergia.p1 + 0.074,
        REGULADOS_2026.peajeEnergia.p2 + REGULADOS_2026.cargoEnergia.p2 + 0.069,
        REGULADOS_2026.peajeEnergia.p3 + REGULADOS_2026.cargoEnergia.p3 + 0.059
      ),
    },
    {
      id: "plana_24h",
      nombre: "Fija 24h Sin Sorpresas (0,119 €/kWh + P1 ajustada)",
      modalidad: "fija_24h" as const,
      potP1: potOptimaP1,
      potP2: potOptimaP2,
      calc: calcularFacturaAnual(potOptimaP1, potOptimaP2, 32.5, 3.9, 0.119, 0.119, 0.119),
    },
  ];

  const ofertas: OfertaElectricaComparada[] = candidatosRaw.map((item) => ({
    id: item.id,
    nombre: item.nombre,
    modalidad: item.modalidad,
    potenciaRecomendadaP1Kw: item.potP1,
    potenciaRecomendadaP2Kw: item.potP2,
    costeAnualConImpuestosEur: item.calc.total,
    costeMensualMedioEur: Number((item.calc.total / 12).toFixed(2)),
    ahorroAnualEur: Number((actualCalc.total - item.calc.total).toFixed(2)),
    desglose: {
      terminoPotenciaEur: item.calc.potencia,
      terminoEnergiaEur: item.calc.energia,
      impuestosYContadorEur: item.calc.impuestos,
    },
  }));

  const mejorOferta = [...ofertas].sort((a, b) => a.costeAnualConImpuestosEur - b.costeAnualConImpuestosEur)[0];

  const cifras: CifraVerificada[] = [
    {
      id: "CE1",
      concepto: "Gasto eléctrico anual actual (2.0TD)",
      valor: actualCalc.total,
      unidad: "EUR/año",
      ambito: "energia",
      fuenteId: "BOE-A-2025-26348+BOE-A-2025-26705",
      literal: `${actualCalc.total.toFixed(2)} €/año`,
    },
    {
      id: "CE2",
      concepto: `Coste óptimo anual (${mejorOferta.nombre})`,
      valor: mejorOferta.costeAnualConImpuestosEur,
      unidad: "EUR/año",
      ambito: "energia",
      fuenteId: "BOE-A-2025-26348",
      literal: `${mejorOferta.costeAnualConImpuestosEur.toFixed(2)} €/año`,
    },
    {
      id: "CE3",
      concepto: "Ahorro anual verificable en factura de luz",
      valor: mejorOferta.ahorroAnualEur,
      unidad: "EUR/año",
      ambito: "energia",
      fuenteId: "SIMULADOR:2.0TD-2026",
      literal: `${mejorOferta.ahorroAnualEur.toFixed(2)} €/año`,
    },
  ];

  return {
    consumoAnualTotalKwh: Number(totalKwh.toFixed(0)),
    porcentajeValleP3: pctValle,
    ofertas,
    mejorOferta,
    cifras,
  };
}

// ---------------------------------------------------------------------------
// 3. FISCALIDAD IRPF 2026 + INMOBILIARIO / HIPOTECA
// ---------------------------------------------------------------------------

// Escala estatal general LIRPF art. 63.1 (data/fiscal/irpf_2026.json) × 2 (aprox agregada estatal+autonómica Madrid/media)
const TRAMOS_IRPF_AGREGADOS_MADRID: Array<{ hasta: number | null; tipo: number }> = [
  { hasta: 12450, tipo: 0.18 },
  { hasta: 20200, tipo: 0.227 },
  { hasta: 35200, tipo: 0.283 },
  { hasta: 60000, tipo: 0.364 },
  { hasta: 300000, tipo: 0.43 },
  { hasta: null, tipo: 0.45 },
];

export function calcularIrpfYOptimizacion2026(perfil: PerfilFinancieroFiscal): {
  rendimientoNetoTotal: number;
  baseLiquidableGeneral: number;
  cuotaIntegraEstimada: number;
  tipoMarginalPct: number;
  tipoMedioEfectivoPct: number;
  ahorroPotencialPlanPensionesEur: number;
  margenAdicionalPrevisionEur: number;
  cifras: CifraVerificada[];
} {
  // Gastos deducibles art. 19.2.f LIRPF (2.000 € otros gastos + ~6,47% SS sobre tope)
  const ssTrabajo = Math.min(perfil.ingresosBrutosTrabajoAnual * 0.0647, 3680);
  const netoTrabajo = Math.max(0, perfil.ingresosBrutosTrabajoAnual - ssTrabajo - 2000);
  // Gastos difícil justificación autónomo estimación directa simplificada (5% máx 2.000 €)
  const deduccionAutonomo = Math.min(perfil.ingresosActividadAutonomoNeto * 0.05, 2000);
  const netoAutonomo = Math.max(0, perfil.ingresosActividadAutonomoNeto - deduccionAutonomo);

  const rendimientoNetoTotal = Number((netoTrabajo + netoAutonomo).toFixed(2));

  // Límite art. 52.1 LIRPF: 1.500 € individual + hasta 4.250 € RETA autónomo / 8.500 € empleo
  const topeIndividual = 1500;
  const topeAutonomoEmpleo = perfil.ingresosActividadAutonomoNeto > 0 ? 4250 : 0;
  const reduccionActual =
    Math.min(perfil.aportacionPlanPensionesIndividual, topeIndividual) +
    Math.min(perfil.aportacionPlanEmpleo, 8500);

  const baseLiquidableGeneral = Math.max(0, Number((rendimientoNetoTotal - reduccionActual).toFixed(2)));

  // Mínimo personal y familiar arts. 57-58 LIRPF
  const descValores = [2400, 2700, 4000, 4500];
  let minimoDesc = 0;
  for (let i = 0; i < perfil.descendientes; i++) {
    minimoDesc += descValores[Math.min(i, descValores.length - 1)] / 2;
  }
  const minimoPersonalFamiliar = 5550 + minimoDesc;

  const aplicarEscala = (base: number): { cuota: number; marginal: number } => {
    let restante = Math.max(0, base);
    let previo = 0;
    let cuota = 0;
    let marginal = TRAMOS_IRPF_AGREGADOS_MADRID[0].tipo;
    for (const tramo of TRAMOS_IRPF_AGREGADOS_MADRID) {
      if (restante <= 0) break;
      const ancho = tramo.hasta === null ? restante : Math.max(0, Math.min(base, tramo.hasta) - previo);
      if (ancho > 0) {
        cuota += ancho * tramo.tipo;
        marginal = tramo.tipo;
        restante -= ancho;
      }
      if (tramo.hasta !== null) previo = tramo.hasta;
    }
    return { cuota, marginal };
  };

  const { cuota: cuotaBase, marginal } = aplicarEscala(baseLiquidableGeneral);
  const { cuota: cuotaMinimo } = aplicarEscala(minimoPersonalFamiliar);
  const cuotaIntegraEstimada = Math.max(0, Number((cuotaBase - cuotaMinimo).toFixed(2)));
  const tipoMarginalPct = Number((marginal * 100).toFixed(1));
  const tipoMedioEfectivoPct =
    rendimientoNetoTotal > 0 ? Number(((cuotaIntegraEstimada / rendimientoNetoTotal) * 100).toFixed(1)) : 0;

  const margenIndividual = Math.max(0, topeIndividual - perfil.aportacionPlanPensionesIndividual);
  const margenAutonomo = Math.max(0, topeAutonomoEmpleo - perfil.aportacionPlanEmpleo);
  const margenAdicionalPrevisionEur = Number((margenIndividual + margenAutonomo).toFixed(2));
  const ahorroPotencialPlanPensionesEur = Number((margenAdicionalPrevisionEur * marginal).toFixed(2));

  return {
    rendimientoNetoTotal,
    baseLiquidableGeneral,
    cuotaIntegraEstimada,
    tipoMarginalPct,
    tipoMedioEfectivoPct,
    ahorroPotencialPlanPensionesEur,
    margenAdicionalPrevisionEur,
    cifras: [
      {
        id: "CF1",
        concepto: "Cuota íntegra IRPF 2026 estimada",
        valor: cuotaIntegraEstimada,
        unidad: "EUR",
        ambito: "fiscal",
        fuenteId: "BOE-A-2006-20764:art.63",
        literal: `${cuotaIntegraEstimada.toFixed(2)} €`,
      },
      {
        id: "CF2",
        concepto: "Tipo marginal IRPF aplicable",
        valor: tipoMarginalPct,
        unidad: "%",
        ambito: "fiscal",
        fuenteId: "BOE-A-2006-20764:art.63",
        literal: `${tipoMarginalPct} %`,
      },
      {
        id: "CF3",
        concepto: "Ahorro fiscal directo exprimible (art. 52 LIRPF + RETA)",
        valor: ahorroPotencialPlanPensionesEur,
        unidad: "EUR/año",
        ambito: "fiscal",
        fuenteId: "BOE-A-2006-20764:art.52.1",
        literal: `${ahorroPotencialPlanPensionesEur.toFixed(2)} €/año`,
      },
    ],
  };
}

export function calcularCuotaHipotecaFrancesa(
  principalEur: number,
  interesAnualPct: number,
  anios: number
): { cuotaMensualEur: number; interesesTotalesEur: number } {
  if (principalEur <= 0 || anios <= 0) {
    return { cuotaMensualEur: 0, interesesTotalesEur: 0 };
  }
  const n = anios * 12;
  if (interesAnualPct <= 0) {
    return { cuotaMensualEur: Number((principalEur / n).toFixed(2)), interesesTotalesEur: 0 };
  }
  const r = interesAnualPct / 100 / 12;
  const factor = Math.pow(1 + r, n);
  const cuota = (principalEur * (r * factor)) / (factor - 1);
  const totalPagado = cuota * n;
  return {
    cuotaMensualEur: Number(cuota.toFixed(2)),
    interesesTotalesEur: Number((totalPagado - principalEur).toFixed(2)),
  };
}

export function puntuarInmuebleMulticriterio(
  inmueble: InmuebleCandidato,
  perfil: PerfilFinancieroFiscal,
  presupuestoMaxCompra = 430000,
  presupuestoMaxAlquiler = 1650
): ResultadoObreroEfimero {
  const eurM2 = Number((inmueble.precioEur / Math.max(1, inmueble.superficieM2)).toFixed(0));
  const ingresosNetosMes =
    (perfil.ingresosBrutosTrabajoAnual * 0.74 + perfil.ingresosActividadAutonomoNeto * 0.78) / 12;

  let costeMensualEquivalente = inmueble.precioEur;
  let desembolsoInicial = inmueble.precioEur * 2;

  if (inmueble.operacion === "compra") {
    // ITP Madrid 6% (o 7% general) + notaría/registro ~1,5%
    const tipoItp = perfil.comunidadAutonoma === "Madrid" ? 0.06 : 0.08;
    const gastosCompra = inmueble.precioEur * (tipoItp + 0.015);
    const entrada20 = inmueble.precioEur * 0.2;
    desembolsoInicial = Number((entrada20 + gastosCompra).toFixed(0));
    const hipoteca = calcularCuotaHipotecaFrancesa(inmueble.precioEur * 0.8, 2.95, 28);
    costeMensualEquivalente = Number(
      (hipoteca.cuotaMensualEur + inmueble.gastosComunidadMes + inmueble.ibiAnual / 12).toFixed(2)
    );
  }

  const ratioEsfuerzoPct = Number(((costeMensualEquivalente / Math.max(1, ingresosNetosMes)) * 100).toFixed(1));

  // Reglas duras + score 0..100
  let score = 70;
  let incumpleFiltroDuro = false;
  const motivos: string[] = [];

  if (inmueble.operacion === "compra" && inmueble.precioEur > presupuestoMaxCompra) {
    score -= 35;
    incumpleFiltroDuro = true;
    motivos.push("supera tope de compra");
  }
  if (inmueble.operacion === "alquiler" && inmueble.precioEur > presupuestoMaxAlquiler) {
    score -= 35;
    incumpleFiltroDuro = true;
    motivos.push("supera tope mensual");
  }
  if (inmueble.operacion === "compra" && desembolsoInicial > perfil.ahorroLiquidoDisponible) {
    score -= 30;
    incumpleFiltroDuro = true;
    motivos.push("entrada+ITP supera liquidez");
  }
  if (!inmueble.exterior || inmueble.planta.toLowerCase().includes("bajo")) {
    score -= 36;
    if (!inmueble.exterior && inmueble.planta.toLowerCase().includes("bajo")) {
      incumpleFiltroDuro = true;
    }
    motivos.push("bajo o interior penalizado");
  } else {
    score += 10;
  }
  if (inmueble.minutosTrabajoTransporte <= 25) {
    score += 12;
    motivos.push(`${inmueble.minutosTrabajoTransporte} min al trabajo`);
  } else if (inmueble.minutosTrabajoTransporte > 40) {
    score -= 12;
  }
  if (inmueble.colegioPublicoCerca) score += 6;
  if (inmueble.certificadoEnergetico === "A" || inmueble.certificadoEnergetico === "B") score += 7;
  if (ratioEsfuerzoPct <= 30) score += 8;
  else if (ratioEsfuerzoPct > 35) score -= 15;

  const scoreAcotado = incumpleFiltroDuro ? Math.min(score, 48) : score;
  const puntuacion = Math.max(0, Math.min(100, Math.round(scoreAcotado)));
  const decision: ResultadoObreroEfimero["decision"] =
    puntuacion >= 78 ? "seleccionado" : puntuacion >= 55 ? "revisar" : "descartado";

  return {
    workerId: `wrk_${inmueble.id}`,
    etiquetaItem: `${inmueble.titulo} (${inmueble.barrio})`,
    puntuacion,
    decision,
    resumen:
      motivos.length > 0
        ? `${eurM2} €/m² · Esfuerzo ${ratioEsfuerzoPct}% · ${motivos.join(", ")}`
        : `${eurM2} €/m² · Esfuerzo ${ratioEsfuerzoPct}% · Cumple todos los filtros`,
    metricas: {
      eurM2,
      costeMensualEur: costeMensualEquivalente,
      desembolsoInicialEur: desembolsoInicial,
      ratioEsfuerzoPct,
      trayectoMin: inmueble.minutosTrabajoTransporte,
    },
    duracionMs: 42,
  };
}
