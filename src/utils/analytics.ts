import type {
  BovedaSalud,
  GemeloDigital,
  MedicionBiomarcador,
  OfertaElectricaComparada,
  PerfilFinancieroFiscal,
  SerieBiomarcador,
  SimulacionFiscalEstado,
  SimulacionLuzEstado,
  SuministroEnergia,
} from "../types";

/**
 * Motor analítico puro y determinista de cliente (0 dependencias del DOM).
 * Alimenta las visualizaciones SVG interactivas a 60fps, los diffs humanos y la línea bitemporal.
 */

export interface ParametrosPatrimonio15Anios {
  precioViviendaEur: number;
  ahorroInicialEur: number;
  alquilerMensualInicialEur: number;
  interesHipotecaPct: number;
  aniosHipoteca: number;
  itpMasGastosPct?: number;
  revalorizacionInmuebleAnualPct?: number;
  rentabilidadCarteraNetaPct?: number;
  inflacionAlquilerAnualPct?: number;
  gastosComunidadEibiAnualEur?: number;
}

export interface PuntoPatrimonioAnual {
  anio: number;
  patrimonioCompraEur: number;
  patrimonioAlquilerEur: number;
  deudaPendienteEur: number;
  valorInmuebleEur: number;
}

export interface ResultadoCurvaPatrimonio {
  cuotaMensualHipotecaEur: number;
  desembolsoInicialEur: number;
  liquidezTrasCompraEur: number;
  colchonRespetado: boolean;
  anioEquilibrio: number | null;
  diferenciaAnio15Eur: number;
  puntos: PuntoPatrimonioAnual[];
}

export function calcularCuotaFrancesaCliente(
  principalEur: number,
  interesAnualPct: number,
  anios: number
): number {
  if (principalEur <= 0 || anios <= 0) return 0;
  const n = Math.round(anios * 12);
  if (interesAnualPct <= 0) return Number((principalEur / n).toFixed(2));
  const r = interesAnualPct / 100 / 12;
  const factor = Math.pow(1 + r, n);
  return Number(((principalEur * (r * factor)) / (factor - 1)).toFixed(2));
}

export function calcularCurvaPatrimonio15Anios(
  params: ParametrosPatrimonio15Anios
): ResultadoCurvaPatrimonio {
  const itpPct = params.itpMasGastosPct ?? 0.075; // 6% ITP Madrid + 1,5% notaría/registro/tasación
  const reval = (params.revalorizacionInmuebleAnualPct ?? 3.1) / 100;
  const rentab = (params.rentabilidadCarteraNetaPct ?? 5.2) / 100;
  const inflAlq = (params.inflacionAlquilerAnualPct ?? 2.8) / 100;
  const gastosFijosAnual = params.gastosComunidadEibiAnualEur ?? 1780;

  const entrada20 = params.precioViviendaEur * 0.2;
  const impuestosYGastos = params.precioViviendaEur * itpPct;
  const desembolsoInicialEur = Math.round(entrada20 + impuestosYGastos);
  const liquidezTrasCompraEur = Math.round(params.ahorroInicialEur - desembolsoInicialEur);
  const principalInicial = params.precioViviendaEur * 0.8;
  const cuotaMensualHipotecaEur = calcularCuotaFrancesaCliente(
    principalInicial,
    params.interesHipotecaPct,
    params.aniosHipoteca
  );

  const rMes = params.interesHipotecaPct / 100 / 12;
  let deuda = principalInicial;
  let carteraComprador = Math.max(0, liquidezTrasCompraEur);
  let carteraInquilino = Math.max(0, params.ahorroInicialEur);
  let valorCasa = params.precioViviendaEur;
  let alquilerMes = params.alquilerMensualInicialEur;
  let gastosCasaAnual = gastosFijosAnual;

  const puntos: PuntoPatrimonioAnual[] = [
    {
      anio: 0,
      patrimonioCompraEur: Math.round(valorCasa - deuda + liquidezTrasCompraEur),
      patrimonioAlquilerEur: Math.round(carteraInquilino),
      deudaPendienteEur: Math.round(deuda),
      valorInmuebleEur: Math.round(valorCasa),
    },
  ];

  let anioEquilibrio: number | null = null;

  for (let anio = 1; anio <= 15; anio++) {
    // Amortización mes a mes del año
    for (let m = 0; m < 12; m++) {
      if (deuda > 0) {
        const interesMes = deuda * rMes;
        const amortizacion = Math.min(deuda, Math.max(0, cuotaMensualHipotecaEur - interesMes));
        deuda = Math.max(0, deuda - amortizacion);
      }
    }

    const salidaAnualCompra = (deuda > 0 ? cuotaMensualHipotecaEur * 12 : 0) + gastosCasaAnual;
    const salidaAnualAlquiler = alquilerMes * 12;
    const diferencialAnual = salidaAnualAlquiler - salidaAnualCompra;

    // Capitalización de carteras líquidas + diferencial de flujo de caja
    carteraComprador = carteraComprador * (1 + rentab) + (diferencialAnual > 0 ? diferencialAnual : 0);
    carteraInquilino = carteraInquilino * (1 + rentab) + (diferencialAnual < 0 ? -diferencialAnual : 0);

    valorCasa = valorCasa * (1 + reval);
    alquilerMes = alquilerMes * (1 + inflAlq);
    gastosCasaAnual = gastosCasaAnual * 1.02;

    const deficitInicialAjustado = liquidezTrasCompraEur < 0 ? liquidezTrasCompraEur : 0;
    const patCompra = Math.round(valorCasa - deuda + carteraComprador + deficitInicialAjustado);
    const patAlquiler = Math.round(carteraInquilino);

    if (anioEquilibrio === null && patCompra >= patAlquiler) {
      anioEquilibrio = anio;
    }

    puntos.push({
      anio,
      patrimonioCompraEur: patCompra,
      patrimonioAlquilerEur: patAlquiler,
      deudaPendienteEur: Math.round(deuda),
      valorInmuebleEur: Math.round(valorCasa),
    });
  }

  const ultimo = puntos[puntos.length - 1];
  return {
    cuotaMensualHipotecaEur,
    desembolsoInicialEur,
    liquidezTrasCompraEur,
    colchonRespetado: liquidezTrasCompraEur >= 25000,
    anioEquilibrio,
    diferenciaAnio15Eur: ultimo.patrimonioCompraEur - ultimo.patrimonioAlquilerEur,
    puntos,
  };
}

// ---------------------------------------------------------------------------
// 2. Simulación Reactiva 2.0TD CNMC 2026 (0 ms en cliente al arrastrar sliders)
// ---------------------------------------------------------------------------

const REGULADOS_2026_CLIENTE = {
  peajePotencia: { p1: 23.324952, p2: 0.44377 },
  cargoPotencia: { p1: 4.379461, p2: 0.281653 },
  peajeEnergia: { p1: 0.033261, p2: 0.016409, p3: 0.000077 },
  cargoEnergia: { p1: 0.064292, p2: 0.012858, p3: 0.003215 },
  bonoSocialAnualEur: 9.011295,
  alquilerContadorMesEur: 0.81,
  ieeTipo: 0.0511269632,
  ivaTipo: 0.21,
};

export function simularLuzReactiva(
  suministroBase: SuministroEnergia,
  potenciaP1SimuladaKw: number
): SimulacionLuzEstado {
  const suministro: SuministroEnergia = {
    ...suministroBase,
    potenciaP1Kw: potenciaP1SimuladaKw,
  };
  const meses = suministro.consumoMensualKwh.length || 1;
  const factorAnual = 12 / meses;
  const p1Anual = suministro.consumoMensualKwh.reduce((acc, m) => acc + m.p1Kwh, 0) * factorAnual;
  const p2Anual = suministro.consumoMensualKwh.reduce((acc, m) => acc + m.p2Kwh, 0) * factorAnual;
  const p3Anual = suministro.consumoMensualKwh.reduce((acc, m) => acc + m.p3Kwh, 0) * factorAnual;
  const totalKwh = p1Anual + p2Anual + p3Anual;
  const pctValle = totalKwh > 0 ? Number(((p3Anual / totalKwh) * 100).toFixed(1)) : 0;

  const calcularFactura = (
    potP1: number,
    potP2: number,
    precioPotP1: number,
    precioPotP2: number,
    eP1: number,
    eP2: number,
    eP3: number
  ) => {
    const terminoPotencia = potP1 * precioPotP1 + potP2 * precioPotP2;
    const terminoEnergia = p1Anual * eP1 + p2Anual * eP2 + p3Anual * eP3;
    const baseIee = terminoPotencia + terminoEnergia + REGULADOS_2026_CLIENTE.bonoSocialAnualEur;
    const cuotaIee = Math.max(baseIee * REGULADOS_2026_CLIENTE.ieeTipo, (totalKwh / 1000) * 1.0);
    const contadorAnual = REGULADOS_2026_CLIENTE.alquilerContadorMesEur * 12;
    const baseIva = baseIee + cuotaIee + contadorAnual;
    const total = baseIva * (1 + REGULADOS_2026_CLIENTE.ivaTipo);
    return {
      total: Number(total.toFixed(2)),
      potencia: Number(terminoPotencia.toFixed(2)),
      energia: Number(terminoEnergia.toFixed(2)),
      impuestos: Number((total - terminoPotencia - terminoEnergia).toFixed(2)),
    };
  };

  const actualCalc = calcularFactura(
    suministro.potenciaP1Kw,
    suministro.potenciaP2Kw,
    suministro.potenciaActualEurKwAnio.p1,
    suministro.potenciaActualEurKwAnio.p2,
    suministro.preciosActualesEurKwh.p1,
    suministro.preciosActualesEurKwh.p2,
    suministro.preciosActualesEurKwh.p3
  );

  const potOptimaP1 = Math.max(3.45, Number((suministro.potenciaP1Kw - 1.15).toFixed(2)));
  const potOptimaP2 = suministro.potenciaP2Kw;
  const regP1 = REGULADOS_2026_CLIENTE.peajePotencia.p1 + REGULADOS_2026_CLIENTE.cargoPotencia.p1;
  const regP2 = REGULADOS_2026_CLIENTE.peajePotencia.p2 + REGULADOS_2026_CLIENTE.cargoPotencia.p2;

  const candidatos = [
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
      calc: calcularFactura(
        potOptimaP1,
        potOptimaP2,
        regP1 + 3.5,
        regP2 + 1.2,
        REGULADOS_2026_CLIENTE.peajeEnergia.p1 + REGULADOS_2026_CLIENTE.cargoEnergia.p1 + 0.082,
        REGULADOS_2026_CLIENTE.peajeEnergia.p2 + REGULADOS_2026_CLIENTE.cargoEnergia.p2 + 0.076,
        REGULADOS_2026_CLIENTE.peajeEnergia.p3 + REGULADOS_2026_CLIENTE.cargoEnergia.p3 + 0.068
      ),
    },
    {
      id: "indexada_2026",
      nombre: "Indexada Mayorista OMIE + Peajes CNMC 2026 (P1 reducida)",
      modalidad: "indexada_omip" as const,
      potP1: potOptimaP1,
      potP2: potOptimaP2,
      calc: calcularFactura(
        potOptimaP1,
        potOptimaP2,
        regP1 + 3.113,
        regP2 + 0.5,
        REGULADOS_2026_CLIENTE.peajeEnergia.p1 + REGULADOS_2026_CLIENTE.cargoEnergia.p1 + 0.074,
        REGULADOS_2026_CLIENTE.peajeEnergia.p2 + REGULADOS_2026_CLIENTE.cargoEnergia.p2 + 0.069,
        REGULADOS_2026_CLIENTE.peajeEnergia.p3 + REGULADOS_2026_CLIENTE.cargoEnergia.p3 + 0.059
      ),
    },
    {
      id: "plana_24h",
      nombre: "Fija 24h Sin Sorpresas (0,119 €/kWh + P1 ajustada)",
      modalidad: "fija_24h" as const,
      potP1: potOptimaP1,
      potP2: potOptimaP2,
      calc: calcularFactura(potOptimaP1, potOptimaP2, 32.5, 3.9, 0.119, 0.119, 0.119),
    },
  ];

  const ofertas: OfertaElectricaComparada[] = candidatos.map((c) => ({
    id: c.id,
    nombre: c.nombre,
    modalidad: c.modalidad,
    potenciaRecomendadaP1Kw: c.potP1,
    potenciaRecomendadaP2Kw: c.potP2,
    costeAnualConImpuestosEur: c.calc.total,
    costeMensualMedioEur: Number((c.calc.total / 12).toFixed(2)),
    ahorroAnualEur: Number((actualCalc.total - c.calc.total).toFixed(2)),
    desglose: {
      terminoPotenciaEur: c.calc.potencia,
      terminoEnergiaEur: c.calc.energia,
      impuestosYContadorEur: c.calc.impuestos,
    },
  }));

  const mejorOferta = [...ofertas].sort(
    (a, b) => a.costeAnualConImpuestosEur - b.costeAnualConImpuestosEur
  )[0];

  return {
    consumoAnualTotalKwh: Math.round(totalKwh),
    porcentajeValleP3: pctValle,
    ofertas,
    mejorOferta,
    cifras: [],
  };
}

// ---------------------------------------------------------------------------
// 3. Simulación Reactiva IRPF 2026 (0 ms en cliente)
// ---------------------------------------------------------------------------

const TRAMOS_IRPF_MADRID: Array<{ hasta: number | null; tipo: number }> = [
  { hasta: 12450, tipo: 0.18 },
  { hasta: 20200, tipo: 0.227 },
  { hasta: 35200, tipo: 0.283 },
  { hasta: 60000, tipo: 0.364 },
  { hasta: 300000, tipo: 0.43 },
  { hasta: null, tipo: 0.45 },
];

export function simularIrpfReactivo(
  perfilBase: PerfilFinancieroFiscal,
  aportacionIndividualSimuladaEur: number
): SimulacionFiscalEstado & { ahorroYaCapturadoPlanEur: number } {
  const ssTrabajo = Math.min(perfilBase.ingresosBrutosTrabajoAnual * 0.0647, 3680);
  const netoTrabajo = Math.max(0, perfilBase.ingresosBrutosTrabajoAnual - ssTrabajo - 2000);
  const deduccionAutonomo = Math.min(perfilBase.ingresosActividadAutonomoNeto * 0.05, 2000);
  const netoAutonomo = Math.max(0, perfilBase.ingresosActividadAutonomoNeto - deduccionAutonomo);
  const rendimientoNetoTotal = Number((netoTrabajo + netoAutonomo).toFixed(2));

  const topeIndividual = 1500;
  const topeAutonomoEmpleo = perfilBase.ingresosActividadAutonomoNeto > 0 ? 4250 : 0;
  const aportacionEfectivaInd = Math.min(Math.max(0, aportacionIndividualSimuladaEur), topeIndividual);
  const reduccionActual = aportacionEfectivaInd + Math.min(perfilBase.aportacionPlanEmpleo, 8500);
  const baseLiquidableGeneral = Math.max(0, Number((rendimientoNetoTotal - reduccionActual).toFixed(2)));

  const descValores = [2400, 2700, 4000, 4500];
  let minimoDesc = 0;
  for (let i = 0; i < perfilBase.descendientes; i++) {
    minimoDesc += descValores[Math.min(i, descValores.length - 1)] / 2;
  }
  const minimoPersonalFamiliar = 5550 + minimoDesc;

  const aplicarEscala = (base: number) => {
    let restante = Math.max(0, base);
    let previo = 0;
    let cuota = 0;
    let marginal = TRAMOS_IRPF_MADRID[0].tipo;
    for (const tramo of TRAMOS_IRPF_MADRID) {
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
    rendimientoNetoTotal > 0
      ? Number(((cuotaIntegraEstimada / rendimientoNetoTotal) * 100).toFixed(1))
      : 0;

  const margenIndividual = Math.max(0, topeIndividual - aportacionEfectivaInd);
  const margenAutonomo = Math.max(0, topeAutonomoEmpleo - perfilBase.aportacionPlanEmpleo);
  const margenAdicionalPrevisionEur = Number((margenIndividual + margenAutonomo).toFixed(2));
  const ahorroPotencialPlanPensionesEur = Number((margenAdicionalPrevisionEur * marginal).toFixed(2));
  const ahorroYaCapturadoPlanEur = Number((reduccionActual * marginal).toFixed(2));

  return {
    rendimientoNetoTotal,
    baseLiquidableGeneral,
    cuotaIntegraEstimada,
    tipoMarginalPct,
    tipoMedioEfectivoPct,
    ahorroPotencialPlanPensionesEur,
    margenAdicionalPrevisionEur,
    ahorroYaCapturadoPlanEur,
    cifras: [],
  };
}

// ---------------------------------------------------------------------------
// 4. Geometría de Serie Clínica Longitudinal con Banda Fisiológica LOINC/UCUM
// ---------------------------------------------------------------------------

export interface PuntoGraficaClinica {
  medicion: MedicionBiomarcador;
  xPct: number;
  yPct: number;
  etiquetaConversionUcum: string | null;
}

export interface EscalaGraficaClinica {
  yMinDominio: number;
  yMaxDominio: number;
  bandaTopPct: number;
  bandaAlturaPct: number;
  variacionRecientePct: number | null;
  puntos: PuntoGraficaClinica[];
}

export function calcularEscalaGraficaClinica(serie: SerieBiomarcador): EscalaGraficaClinica {
  const ordenadas = [...serie.mediciones].sort((a, b) => a.fecha.localeCompare(b.fecha));
  const valores = ordenadas.map((m) => m.valorCanonico);
  const minRef = serie.rangoReferencia.min;
  const maxRef = serie.rangoReferencia.max;

  const rawMin = Math.min(minRef, ...(valores.length > 0 ? valores : [minRef]));
  const rawMax = Math.max(maxRef, ...(valores.length > 0 ? valores : [maxRef]));
  // Si el rango máximo es muy amplio (ej. Ferritina 30..300 con lecturas 18..44), ajustamos techo visual sin ocultar minRef
  const maxLectura = valores.length > 0 ? Math.max(...valores) : maxRef;
  const techoEfectivo = Math.min(rawMax, Math.max(maxLectura * 1.35, minRef * 2.4));
  const amplitud = Math.max(0.5, techoEfectivo - rawMin);
  const yMinDominio = Number(Math.max(0, rawMin - amplitud * 0.18).toFixed(2));
  const yMaxDominio = Number((techoEfectivo + amplitud * 0.15).toFixed(2));
  const span = Math.max(0.1, yMaxDominio - yMinDominio);

  const valorAYPct = (v: number) => {
    const clamped = Math.max(yMinDominio, Math.min(yMaxDominio, v));
    return Number((100 - ((clamped - yMinDominio) / span) * 100).toFixed(2));
  };

  const yMaxRefPct = valorAYPct(Math.min(maxRef, yMaxDominio));
  const yMinRefPct = valorAYPct(minRef);
  const bandaTopPct = Math.min(yMaxRefPct, yMinRefPct);
  const bandaAlturaPct = Number(Math.max(2, Math.abs(yMinRefPct - yMaxRefPct)).toFixed(2));

  const puntos: PuntoGraficaClinica[] = ordenadas.map((m, idx) => {
    const xPct =
      ordenadas.length === 1 ? 50 : Number(((idx / (ordenadas.length - 1)) * 100).toFixed(2));
    const etiquetaConversionUcum =
      m.unidadOriginal !== m.unidadCanonica
        ? `${m.valorOriginal} ${m.unidadOriginal} → ${m.valorCanonico} ${m.unidadCanonica}`
        : null;
    return {
      medicion: m,
      xPct,
      yPct: valorAYPct(m.valorCanonico),
      etiquetaConversionUcum,
    };
  });

  let variacionRecientePct: number | null = null;
  if (ordenadas.length >= 2) {
    const ult = ordenadas[ordenadas.length - 1].valorCanonico;
    const prev = ordenadas[ordenadas.length - 2].valorCanonico;
    if (prev !== 0) {
      variacionRecientePct = Number((((ult - prev) / prev) * 100).toFixed(1));
    }
  }

  return {
    yMinDominio,
    yMaxDominio,
    bandaTopPct,
    bandaAlturaPct,
    variacionRecientePct,
    puntos,
  };
}

// ---------------------------------------------------------------------------
// 5. Diff Unificado Línea a Línea para Bandeja de Autorizaciones
// ---------------------------------------------------------------------------

export interface LineaDiff {
  tipo: "igual" | "eliminada" | "anadida";
  texto: string;
  lineaAntes?: number;
  lineaDespues?: number;
}

export function calcularDiffUnificado(antesRaw: string, despuesRaw: string): LineaDiff[] {
  const antes = antesRaw === "(archivo nuevo)" || !antesRaw.trim() ? [] : antesRaw.split(/\r?\n/);
  const despues = !despuesRaw.trim() ? [] : despuesRaw.split(/\r?\n/);

  // Matriz LCS compacta (archivos de previsualización <= 120 líneas)
  const aLim = antes.slice(0, 80);
  const dLim = despues.slice(0, 80);
  const m = aLim.length;
  const n = dLim.length;
  const dp: number[][] = Array.from({ length: m + 1 }, () => Array(n + 1).fill(0));

  for (let i = m - 1; i >= 0; i--) {
    for (let j = n - 1; j >= 0; j--) {
      if (aLim[i] === dLim[j]) {
        dp[i][j] = 1 + dp[i + 1][j + 1];
      } else {
        dp[i][j] = Math.max(dp[i + 1][j], dp[i][j + 1]);
      }
    }
  }

  const resultado: LineaDiff[] = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (aLim[i] === dLim[j]) {
      resultado.push({ tipo: "igual", texto: aLim[i], lineaAntes: i + 1, lineaDespues: j + 1 });
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      resultado.push({ tipo: "eliminada", texto: aLim[i], lineaAntes: i + 1 });
      i++;
    } else {
      resultado.push({ tipo: "anadida", texto: dLim[j], lineaDespues: j + 1 });
      j++;
    }
  }
  while (i < m) {
    resultado.push({ tipo: "eliminada", texto: aLim[i], lineaAntes: i + 1 });
    i++;
  }
  while (j < n) {
    resultado.push({ tipo: "anadida", texto: dLim[j], lineaDespues: j + 1 });
    j++;
  }
  return resultado;
}

// ---------------------------------------------------------------------------
// 6. Hitos Bitemporales (Viaje en el Tiempo sobre el Gemelo Digital)
// ---------------------------------------------------------------------------

export type IdHitoBitemporal = "historico_2026_01" | "hoy_vigente" | "proyeccion_2027_12";

export interface HitoBitemporal {
  id: IdHitoBitemporal;
  etiqueta: string;
  ventanaValidez: string;
  liquidezDisponibleEur: number;
  potenciaP1Kw: number;
  gastoLuzAnualEur: number;
  aportacionPrevisionEur: number;
  ferritinaNgMl: number | null;
  resumenEstado: string;
}

export function construirHitosBitemporales(
  gemelo: GemeloDigital,
  bovedaSalud: BovedaSalud
): HitoBitemporal[] {
  const simHoy = simularLuzReactiva(gemelo.suministroLuz, gemelo.suministroLuz.potenciaP1Kw);
  const simOpt = simularLuzReactiva(gemelo.suministroLuz, 4.6);

  const ferrSerie = bovedaSalud.consentimientoExplicito
    ? bovedaSalud.seriesBiomarcadores.find((s) => s.codigoLoinc === "2276-4")
    : undefined;
  const ferrUltima =
    ferrSerie && ferrSerie.mediciones.length > 0
      ? ferrSerie.mediciones[ferrSerie.mediciones.length - 1].valorCanonico
      : null;

  return [
    {
      id: "historico_2026_01",
      etiqueta: "Enero 2026 · Histórico",
      ventanaValidez: "valid_from: 2026-01-01 · valid_to: 2026-10-31",
      liquidezDisponibleEur: 124500,
      potenciaP1Kw: 5.75,
      gastoLuzAnualEur: Number((simHoy.ofertas[0].costeAnualConImpuestosEur * 1.06).toFixed(2)),
      aportacionPrevisionEur: 0,
      ferritinaNgMl: bovedaSalud.consentimientoExplicito ? 23 : null,
      resumenEstado:
        "Inicio de ejercicio: sin aportaciones a previsión individual, potencia 5,75 kW sin auditar y alquiler en 1.480 €/mes.",
    },
    {
      id: "hoy_vigente",
      etiqueta: "Hoy · Estado vigente",
      ventanaValidez: "valid_from: 2026-11-01 · valid_to: ∞ (activo)",
      liquidezDisponibleEur: gemelo.finanzasFiscal.ahorroLiquidoDisponible,
      potenciaP1Kw: gemelo.suministroLuz.potenciaP1Kw,
      gastoLuzAnualEur: simHoy.ofertas[0].costeAnualConImpuestosEur,
      aportacionPrevisionEur: gemelo.finanzasFiscal.aportacionPlanPensionesIndividual,
      ferritinaNgMl: ferrUltima,
      resumenEstado:
        "Estado auditado actual: 2 pisos finalistas en Madrid, margen de ahorro detectado en 2.0TD e IRPF antes del 31/12.",
    },
    {
      id: "proyeccion_2027_12",
      etiqueta: "Diciembre 2027 · Proyección",
      ventanaValidez: "escenario_optimizado: P1 4,60 kW + Tope art. 52 LIRPF + Compra vivienda",
      liquidezDisponibleEur: Math.max(
        28550,
        Math.round(gemelo.finanzasFiscal.ahorroLiquidoDisponible - 398000 * 0.275 + 14200)
      ),
      potenciaP1Kw: 4.6,
      gastoLuzAnualEur: simOpt.mejorOferta.costeAnualConImpuestosEur,
      aportacionPrevisionEur: 1500,
      ferritinaNgMl: bovedaSalud.consentimientoExplicito ? 62 : null,
      resumenEstado:
        "Escenario tras ejecutar recomendaciones: vivienda adquirida manteniendo colchón >28.500 €, P1 optimizada y tope fiscal cubierto.",
    },
  ];
}
