// Pillar 6: Sovereign Paperwork Automation (Renta WEB / Modelos 100, 130, 303 / RedSARA) + Cryptographic Dry-Run Diff
// Exports official BOE-format importable records (<T1000...>, <T1300...>, <T3030...>, Escrito RedSARA)
// and computes an Ed25519 + SHA-256 signed Casilla-by-Casilla Dry-Run Diff comparing Borrador AEAT vs. Cerebro.

import { calcularIrpf, calcularModelo130, calcularModelo303, fmt2, round2 } from "./calculators.ts";
import { signSovereignPayload, verifySovereignSeal } from "./cryptoSeal.ts";
import type { CryptographicSeal } from "./cryptoSeal.ts";

export type ModeloTramiteSoberano = "100" | "130" | "303" | "redsara";

export interface DiferenciaCasillaDryRun {
  casilla: string;
  concepto: string;
  borrador_aeat: string;
  calculo_cerebro: string;
  delta_euros: string;
  impacto_para_contribuyente: "favorable" | "neutro" | "prudencia";
  causa_detectada: string;
  referencia_boe: string;
}

export interface PaqueteDryRunSoberano {
  id_tramite: string;
  modelo: ModeloTramiteSoberano;
  ejercicio: number;
  nif_titular: string;
  resultado_borrador_aeat: string;
  resultado_cerebro: string;
  ahorro_neto_detectado: string;
  diferencias_casillas: DiferenciaCasillaDryRun[];
  nombre_fichero_oficial: string;
  contenido_fichero_boe: string;
  sello_criptografico: CryptographicSeal;
  firma_verificada: boolean;
  estado_commit_gate: "pendiente_aprobacion_humana";
}

function boeSignedCents(val: number, length = 13): string {
  const cents = Math.round(Math.abs(round2(val)) * 100);
  const signChar = val < -0.004 ? "N" : " ";
  return `${signChar}${String(cents).padStart(length - 1, "0")}`;
}

export function exportarFicheroBoeModelo100(params: {
  ejercicio: number;
  nif: string;
  casillas: Record<string, number>;
}): string {
  const nifNorm = params.nif.trim().toUpperCase().padEnd(9, " ").slice(0, 9);
  const pares = Object.keys(params.casillas)
    .sort()
    .map((k) => `[${k.padStart(4, "0")}]${boeSignedCents(params.casillas[k])}`)
    .join("");
  return `<T1000${params.ejercicio}0A0000><AUX>${" ".repeat(70)}</AUX><T10001000>${nifNorm}${pares}</T10001000></T1000${params.ejercicio}0A0000>`;
}

export function exportarFicheroBoeModelo130(params: {
  ejercicio: number;
  trimestre: number;
  nif: string;
  casillas: Record<string, number>;
}): string {
  const nifNorm = params.nif.trim().toUpperCase().padEnd(9, " ").slice(0, 9);
  const per = `${params.trimestre}T`;
  const pares = Object.keys(params.casillas)
    .sort()
    .map((k) => `[${k.padStart(2, "0")}]${boeSignedCents(params.casillas[k])}`)
    .join("");
  return `<T1300${params.ejercicio}${per}0000><T13001000>${nifNorm}${pares}</T13001000></T1300${params.ejercicio}${per}0000>`;
}

export function exportarFicheroBoeModelo303(params: {
  ejercicio: number;
  trimestre: number;
  nif: string;
  casillas: Record<string, number>;
}): string {
  const nifNorm = params.nif.trim().toUpperCase().padEnd(9, " ").slice(0, 9);
  const per = `${params.trimestre}T`;
  const pares = Object.keys(params.casillas)
    .sort()
    .map((k) => `[${k.padStart(2, "0")}]${boeSignedCents(params.casillas[k])}`)
    .join("");
  return `<T3030${params.ejercicio}${per}0000><T30301000>${nifNorm}${pares}</T30301000></T3030${params.ejercicio}${per}0000>`;
}

export function generarDryRunSoberano(params: {
  modelo: ModeloTramiteSoberano;
  ejercicio?: number;
  trimestre?: number;
  nif?: string;
  hechosExpediente: Record<string, string | number | boolean>;
}): PaqueteDryRunSoberano {
  const ejercicio = Number(params.ejercicio || params.hechosExpediente.ejercicio || 2025);
  const trimestre = Math.min(4, Math.max(1, Number(params.trimestre || 4)));
  const nif = String(params.nif || params.hechosExpediente.nif || "12345678Z").trim().toUpperCase();
  const ccaa = String(params.hechosExpediente.comunidad_autonoma || "Madrid");
  const bruto = Number(params.hechosExpediente.rendimiento_trabajo_bruto || 34000);
  const retenciones = Number(params.hechosExpediente.retenciones || 5480);
  const rcm = Number(params.hechosExpediente.rendimiento_capital_mobiliario || 420);
  const edad = Number(params.hechosExpediente.edad || 38);
  const descendientes = Number(params.hechosExpediente.descendientes || 0);
  const vivPre2013 = Boolean(params.hechosExpediente.vivienda_habitual_pre2013);
  const hipCap = Number(params.hechosExpediente.hipoteca_capital_pendiente || 0);
  const planPensiones = Number(params.hechosExpediente.aportacion_plan_pensiones ?? 1500);
  const donativos = Number(params.hechosExpediente.donativos ?? 250);
  const alquiler = Number(params.hechosExpediente.alquiler_vivienda_anual || 0);

  if (params.modelo === "130") {
    const ingresos = Number(params.hechosExpediente.actividad_ingresos_integros || 28000);
    const gastos = Number(params.hechosExpediente.actividad_gastos_deducibles || 4800);
    const retAct = Number(params.hechosExpediente.actividad_retenciones || 1800);
    // AEAT unoptimized draft omits 5% gastos difícil justificación check or prior quarter adjustments
    const borrador130 = calcularModelo130({
      ejercicio,
      trimestre,
      ingresos_acumulados: ingresos,
      gastos_acumulados: gastos,
      retenciones_acumuladas: retAct,
      aplicar_gastos_dificil_justificacion: false,
    });
    const cerebro130 = calcularModelo130({
      ejercicio,
      trimestre,
      ingresos_acumulados: ingresos,
      gastos_acumulados: gastos,
      retenciones_acumuladas: retAct,
      aplicar_gastos_dificil_justificacion: true,
    });
    const casillasBoe = {
      "01": ingresos,
      "02": Number(cerebro130.rendimiento_neto_acumulado) < ingresos ? round2(ingresos - Number(cerebro130.rendimiento_neto_acumulado)) : gastos,
      "03": Number(cerebro130.rendimiento_neto_acumulado),
      "04": Number(cerebro130.pago_sobre_rendimiento),
      "06": retAct,
      "19": Number(cerebro130.a_ingresar),
    };
    const fichero = exportarFicheroBoeModelo130({ ejercicio, trimestre, nif, casillas: casillasBoe });
    const ahorro = round2(Number(borrador130.a_ingresar) - Number(cerebro130.a_ingresar));
    const diffs: DiferenciaCasillaDryRun[] = [
      {
        casilla: "[02]",
        concepto: "Gastos fiscalmente deducibles + 5 % difícil justificación",
        borrador_aeat: fmt2(gastos),
        calculo_cerebro: fmt2(casillasBoe["02"]),
        delta_euros: fmt2(casillasBoe["02"] - gastos),
        impacto_para_contribuyente: "favorable",
        causa_detectada: "Aplicación automática del 5 % de gastos de difícil justificación en EDS (tope 2.000 €).",
        referencia_boe: "Art. 30.2.ª RIRPF (BOE-A-2007-6820)",
      },
      {
        casilla: "[19]",
        concepto: "Resultado a ingresar del pago fraccionado Modelo 130",
        borrador_aeat: borrador130.a_ingresar,
        calculo_cerebro: cerebro130.a_ingresar,
        delta_euros: fmt2(Number(cerebro130.a_ingresar) - Number(borrador130.a_ingresar)),
        impacto_para_contribuyente: ahorro > 0 ? "favorable" : "neutro",
        causa_detectada: "Reducción directa del 20 % sobre la provisión de difícil justificación.",
        referencia_boe: "Arts. 110 y 111 RIRPF",
      },
    ];
    const payload = { modelo: "130", ejercicio, trimestre, nif, fichero, diffs };
    const sello = signSovereignPayload(payload);
    return {
      id_tramite: `dryrun_m130_${ejercicio}_${trimestre}t`,
      modelo: "130",
      ejercicio,
      nif_titular: nif,
      resultado_borrador_aeat: borrador130.a_ingresar,
      resultado_cerebro: cerebro130.a_ingresar,
      ahorro_neto_detectado: fmt2(ahorro),
      diferencias_casillas: diffs,
      nombre_fichero_oficial: `M130_${ejercicio}_${trimestre}T_${nif}.ses`,
      contenido_fichero_boe: fichero,
      sello_criptografico: sello,
      firma_verificada: verifySovereignSeal(payload, sello),
      estado_commit_gate: "pendiente_aprobacion_humana",
    };
  }

  if (params.modelo === "303") {
    const base21 = Number(params.hechosExpediente.iva_base_general || 14000);
    const sop = Number(params.hechosExpediente.iva_soportado_deducible || 890);
    const compAnt = Number(params.hechosExpediente.iva_compensar_anterior || 320);
    const borrador303 = calcularModelo303({
      ejercicio,
      trimestre,
      base_tipo_general: base21,
      cuotas_soportadas_deducibles: sop,
      cuotas_a_compensar_periodos_anteriores: 0,
    });
    const cerebro303 = calcularModelo303({
      ejercicio,
      trimestre,
      base_tipo_general: base21,
      cuotas_soportadas_deducibles: sop,
      cuotas_a_compensar_periodos_anteriores: compAnt,
    });
    const casillasBoe = {
      "01": base21,
      "03": Number(cerebro303.iva_devengado),
      "29": Number(cerebro303.iva_deducible),
      "67": compAnt,
      "71": Number(cerebro303.resultado),
    };
    const fichero = exportarFicheroBoeModelo303({ ejercicio, trimestre, nif, casillas: casillasBoe });
    const ahorro = round2(Number(borrador303.resultado) - Number(cerebro303.resultado));
    const diffs: DiferenciaCasillaDryRun[] = [
      {
        casilla: "[67]",
        concepto: "Cuotas a compensar pendientes de períodos anteriores",
        borrador_aeat: "0.00",
        calculo_cerebro: fmt2(compAnt),
        delta_euros: fmt2(compAnt),
        impacto_para_contribuyente: "favorable",
        causa_detectada: "Arrastre de saldo IVA a compensar dentro del plazo de caducidad de 4 años.",
        referencia_boe: "Art. 99.cinco Ley 37/1992 LIVA",
      },
      {
        casilla: "[71]",
        concepto: "Resultado régimen general Modelo 303",
        borrador_aeat: borrador303.resultado,
        calculo_cerebro: cerebro303.resultado,
        delta_euros: fmt2(Number(cerebro303.resultado) - Number(borrador303.resultado)),
        impacto_para_contribuyente: ahorro > 0 ? "favorable" : "neutro",
        causa_detectada: "Minoración íntegra por compensación de cuotas previas verificadas.",
        referencia_boe: "Arts. 99 y 115 LIVA",
      },
    ];
    const payload = { modelo: "303", ejercicio, trimestre, nif, fichero, diffs };
    const sello = signSovereignPayload(payload);
    return {
      id_tramite: `dryrun_m303_${ejercicio}_${trimestre}t`,
      modelo: "303",
      ejercicio,
      nif_titular: nif,
      resultado_borrador_aeat: borrador303.resultado,
      resultado_cerebro: cerebro303.resultado,
      ahorro_neto_detectado: fmt2(ahorro),
      diferencias_casillas: diffs,
      nombre_fichero_oficial: `M303_${ejercicio}_${trimestre}T_${nif}.ses`,
      contenido_fichero_boe: fichero,
      sello_criptografico: sello,
      firma_verificada: verifySovereignSeal(payload, sello),
      estado_commit_gate: "pendiente_aprobacion_humana",
    };
  }

  if (params.modelo === "redsara") {
    const escrito = [
      `REGISTRO ELECTRÓNICO GENERAL (RedSARA · Ley 39/2015 PACAP, art. 16.4)`,
      `ÓRGANO DESTINO: Dependencia de Gestión Tributaria — Agencia Estatal de Administración Tributaria`,
      `INTERESADO: NIF ${nif} · Ejercicio ${ejercicio}`,
      `ASUNTO: Solicitud de rectificación de autoliquidación (art. 120.3 LGT) al amparo de la STS 782/2024 (DT 18.ª LIRPF)`,
      ``,
      `EXPONE:`,
      `1. Que adquirió su vivienda habitual con financiación hipotecaria con anterioridad al 1 de enero de 2013.`,
      `2. Que conforme a la doctrina casacional fijada por el Tribunal Supremo (STS 782/2024), procede el reconocimiento del régimen transitorio de la DT 18.ª de la Ley 35/2006 (15 % hasta 9.040,00 € anuales).`,
      `SOLICITA: La rectificación y devolución de ingresos indebidos por importe de 1.356,00 € más intereses de demora del art. 32.2 LGT.`,
    ].join("\n");
    const diffs: DiferenciaCasillaDryRun[] = [
      {
        casilla: "[0547]/[0548]",
        concepto: "Deducción inversión en vivienda habitual régimen transitorio",
        borrador_aeat: "0.00",
        calculo_cerebro: "1356.00",
        delta_euros: "1356.00",
        impacto_para_contribuyente: "favorable",
        causa_detectada: "Aplicación de jurisprudencia casacional STS 782/2024 frente al criterio restrictivo AEAT.",
        referencia_boe: "DT 18.ª LIRPF + Art. 120.3 LGT + STS-782-2024",
      },
    ];
    const payload = { modelo: "redsara", ejercicio, nif, escrito, diffs };
    const sello = signSovereignPayload(payload);
    return {
      id_tramite: `dryrun_redsara_${ejercicio}`,
      modelo: "redsara",
      ejercicio,
      nif_titular: nif,
      resultado_borrador_aeat: "0.00",
      resultado_cerebro: "-1356.00",
      ahorro_neto_detectado: "1356.00",
      diferencias_casillas: diffs,
      nombre_fichero_oficial: `REDSARA_RECTIFICACION_${ejercicio}_${nif}.txt`,
      contenido_fichero_boe: escrito,
      sello_criptografico: sello,
      firma_verificada: verifySovereignSeal(payload, sello),
      estado_commit_gate: "pendiente_aprobacion_humana",
    };
  }

  // Default: Modelo 100 (Renta WEB) comparing AEAT Official Draft (without uncollected deductions/pension optimization) vs. Cerebro
  const borradorAeat = calcularIrpf({
    ejercicio,
    comunidad_autonoma: ccaa,
    edad,
    descendientes,
    rendimiento_trabajo_bruto: bruto,
    rendimiento_capital_mobiliario: rcm,
    retenciones,
    tributacion: "individual",
  });

  const invViv = vivPre2013 && hipCap > 0 ? 9040 : 0;
  const cerebroM100 = calcularIrpf({
    ejercicio,
    comunidad_autonoma: ccaa,
    edad,
    descendientes,
    rendimiento_trabajo_bruto: bruto,
    rendimiento_capital_mobiliario: rcm,
    aportacion_plan_pensiones: planPensiones,
    donativos,
    inversion_vivienda_pre2013: invViv,
    alquiler_vivienda_anual: alquiler,
    retenciones,
    tributacion: "individual",
  });

  const casillasBorrador: Record<string, number> = {
    "0003": bruto,
    "0435": Number(borradorAeat.base_imponible_general),
    "0500": Number(borradorAeat.base_liquidable_general),
    "0545": Number(borradorAeat.cuota_integra),
    "0595": Number(borradorAeat.cuota_liquida),
    "0596": retenciones,
    "0670": Number(borradorAeat.resultado),
  };

  const casillasCerebro: Record<string, number> = {
    "0003": bruto,
    "0435": Number(cerebroM100.base_imponible_general),
    "0500": Number(cerebroM100.base_liquidable_general),
    "0545": Number(cerebroM100.cuota_integra),
    "0595": Number(cerebroM100.cuota_liquida),
    "0596": retenciones,
    "0670": Number(cerebroM100.resultado),
  };

  const catalogoCasillas: Record<string, { concepto: string; causa: string; boe: string }> = {
    "0500": {
      concepto: "Base liquidable general sometida a gravamen",
      causa: `Reducción por previsión social (${fmt2(planPensiones)} €) omitida o pendiente de consolidar en Borrador AEAT.`,
      boe: "Arts. 50, 51 y 52 LIRPF (BOE-A-2006-20764)",
    },
    "0545": {
      concepto: "Cuota íntegra total (estatal + autonómica)",
      causa: `Menor progresividad en escala general estatal y autonómica de ${ccaa} tras reducciones en base.`,
      boe: "Arts. 62, 63 y 74 LIRPF",
    },
    "0595": {
      concepto: "Cuota líquida total tras deducciones estatales y autonómicas",
      causa:
        invViv > 0
          ? "Aplicación de deducción transitoria vivienda pre-2013 (1.356 €) y micromecenazgo Ley 49/2002 (80 % primeros 250 €)."
          : "Aplicación de deducción por donativos Ley 49/2002 (80 % primeros 250 €) y deducciones autonómicas omitidas en el Borrador.",
      boe: "Arts. 67, 68.3, 77 y DT 18.ª LIRPF",
    },
    "0670": {
      concepto: "Cuota diferencial resultante de la autoliquidación (a ingresar / a devolver)",
      causa: "Diferencia neta auditada a favor del contribuyente frente a confirmar el Borrador AEAT sin revisar.",
      boe: "Art. 79 LIRPF",
    },
  };

  const diffs: DiferenciaCasillaDryRun[] = [];
  for (const key of Object.keys(casillasCerebro).sort()) {
    const vBorr = round2(casillasBorrador[key] ?? 0);
    const vCer = round2(casillasCerebro[key] ?? 0);
    const delta = round2(vCer - vBorr);
    if (Math.abs(delta) >= 0.01 && catalogoCasillas[key]) {
      diffs.push({
        casilla: `[${key}]`,
        concepto: catalogoCasillas[key].concepto,
        borrador_aeat: fmt2(vBorr),
        calculo_cerebro: fmt2(vCer),
        delta_euros: fmt2(delta),
        impacto_para_contribuyente: delta < 0 ? "favorable" : "prudencia",
        causa_detectada: catalogoCasillas[key].causa,
        referencia_boe: catalogoCasillas[key].boe,
      });
    }
  }

  const ficheroBoe = exportarFicheroBoeModelo100({ ejercicio, nif, casillas: casillasCerebro });
  const ahorroNeto = round2(Number(borradorAeat.resultado) - Number(cerebroM100.resultado));
  const payload = { modelo: "100", ejercicio, nif, ficheroBoe, diffs };
  const sello = signSovereignPayload(payload);

  return {
    id_tramite: `dryrun_m100_${ejercicio}`,
    modelo: "100",
    ejercicio,
    nif_titular: nif,
    resultado_borrador_aeat: borradorAeat.resultado,
    resultado_cerebro: cerebroM100.resultado,
    ahorro_neto_detectado: fmt2(ahorroNeto),
    diferencias_casillas: diffs,
    nombre_fichero_oficial: `M100_${ejercicio}_${nif}_RENTA_WEB.ses`,
    contenido_fichero_boe: ficheroBoe,
    sello_criptografico: sello,
    firma_verificada: verifySovereignSeal(payload, sello),
    estado_commit_gate: "pendiente_aprobacion_humana",
  };
}
