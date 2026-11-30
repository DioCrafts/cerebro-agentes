// Pillar 3: Probabilistic Digital Twin with Explicit Uncertainty & Active Information Acquisition (EVSI in €)
// Evaluates the deterministic tax & benefit solver across discrete probability branches BEFORE asking the user.
// Strictly suppresses any missing datum whose Expected Value of Sample Information (EVSI) is 0,00 €.

import { fmt2, round2 } from "./calculators.ts";
import { resolverOptimizacionHogarSMT } from "./smtOptimizer.ts";

export interface RamaIncertidumbre {
  etiqueta: string;
  valor: string | number | boolean;
  probabilidad: number;
  cuota_optima_euros?: string;
}

export interface VariableInciertaGemelo {
  clave_hecho: string;
  pregunta_usuario: string;
  fundamento_normativo: string;
  ramas: RamaIncertidumbre[];
}

export interface PreguntaActivaEVSI {
  clave_hecho: string;
  pregunta_formulada: string;
  fundamento_normativo: string;
  evsi_euros: string;
  impacto_maximo_euros: string;
  cuota_esperada_a_priori: string;
  ramas_evaluadas: Array<{
    etiqueta: string;
    valor: string | number | boolean;
    probabilidad: number;
    cuota_optima_euros: string;
    ahorro_optimo_euros: string;
  }>;
}

export const CATALOGO_INCERTIDUMBRES_HOGAR: VariableInciertaGemelo[] = [
  {
    clave_hecho: "vivienda_habitual_pre2013",
    pregunta_usuario: "¿Compraste tu vivienda habitual antes del 1 de enero de 2013?",
    fundamento_normativo: "DT 18.ª LIRPF + Jurisprudencia STS 782/2024 (deducción del 15 % hasta 9.040 €/año)",
    ramas: [
      { etiqueta: "Sí, antes del 01/01/2013", valor: true, probabilidad: 0.35 },
      { etiqueta: "No, compra posterior o sin derecho", valor: false, probabilidad: 0.65 },
    ],
  },
  {
    clave_hecho: "conyuge_rendimiento_trabajo",
    pregunta_usuario: "¿Cuál fue el salario bruto anual de tu cónyuge en el ejercicio?",
    fundamento_normativo: "Arts. 82 a 84 LIRPF (elección declaración conjunta con reducción de 3.400 € vs. individuales)",
    ramas: [
      { etiqueta: "Sin rentas (0 €)", valor: 0, probabilidad: 0.25 },
      { etiqueta: "Jornada parcial / SMI (14.000 €)", valor: 14000, probabilidad: 0.25 },
      { etiqueta: "Sueldo medio (32.000 €)", valor: 32000, probabilidad: 0.50 },
    ],
  },
  {
    clave_hecho: "descendientes",
    pregunta_usuario: "¿Cuántos descendientes menores de 25 años conviven contigo sin rentas > 8.000 €?",
    fundamento_normativo: "Art. 58 LIRPF (mínimo familiar por descendientes: 2.400 € el 1.º, 2.700 € el 2.º)",
    ramas: [
      { etiqueta: "Ninguno (0)", valor: 0, probabilidad: 0.45 },
      { etiqueta: "1 descendiente", valor: 1, probabilidad: 0.35 },
      { etiqueta: "2 descendientes", valor: 2, probabilidad: 0.20 },
    ],
  },
  {
    clave_hecho: "plan_empleo_empresa_max",
    pregunta_usuario: "¿Tu empresa ofrece plan de pensiones de empleo al que puedas co-aportar?",
    fundamento_normativo: "Art. 52.1.b) LIRPF (ampliación de previsión social más allá de 1.500 € hasta 8.500 €)",
    ramas: [
      { etiqueta: "Sí, hasta 2.500 €", valor: 2500, probabilidad: 0.30 },
      { etiqueta: "No disponible (0 €)", valor: 0, probabilidad: 0.70 },
    ],
  },
  {
    clave_hecho: "preferencia_formato_notificaciones",
    pregunta_usuario: "¿Prefieres recibir resúmenes semanales o quincenales?",
    fundamento_normativo: "Preferencia cosmética sin efecto tributario ni tarifario (control de supresión 0,00 €)",
    ramas: [
      { etiqueta: "Semanal", valor: "semanal", probabilidad: 0.50 },
      { etiqueta: "Quincenal", valor: "quincenal", probabilidad: 0.50 },
    ],
  },
];

function evaluarEscenarioHogar(hechos: Record<string, string | number | boolean>): {
  cuotaOptima: number;
  ahorroOptimo: number;
} {
  const hipCapital = Number(hechos.hipoteca_capital_pendiente || 0);
  const vivPre2013 = Boolean(hechos.vivienda_habitual_pre2013);
  const cuotaHipEstimada = vivPre2013 && hipCapital > 0 ? 9040 : 0;

  const sol = resolverOptimizacionHogarSMT({
    ejercicio: Number(hechos.ejercicio || 2025),
    comunidad_autonoma: String(hechos.comunidad_autonoma || "Madrid"),
    estado_civil: String(hechos.estado_civil || "casado") === "casado" ? "casado" : "soltero",
    edad: Number(hechos.edad || 38),
    descendientes: Number(hechos.descendientes || 0),
    rendimiento_trabajo_bruto: Number(hechos.rendimiento_trabajo_bruto || 34000),
    conyuge_rendimiento_trabajo: Number(hechos.conyuge_rendimiento_trabajo ?? 32000),
    otras_rentas_no_trabajo: Number(hechos.rendimiento_capital_mobiliario || 0),
    ganancias_patrimoniales_ahorro: Number(hechos.ganancias_patrimoniales_ahorro || 0),
    perdidas_pendientes_art49: Number(hechos.perdidas_pendientes_art49 || 0),
    retenciones: Number(hechos.retenciones || 5480),
    presupuesto_liquidez: Number(hechos.presupuesto_liquidez ?? 4500),
    vivienda_pre2013: vivPre2013,
    cuota_hipoteca_anual_actual: cuotaHipEstimada,
    plan_empleo_empresa_max: Number(hechos.plan_empleo_empresa_max || 0),
    alquiler_vivienda_anual: Number(hechos.alquiler_vivienda_anual || 0),
  });

  return {
    cuotaOptima: Number(sol.cuota_liquida_optima),
    ahorroOptimo: Number(sol.ahorro_fiscal_total),
  };
}

export interface ResultadoDiagnosticoEVSI {
  preguntas_ordenadas: PreguntaActivaEVSI[];
  variables_suprimidas_cero_euros: string[];
}

export function calcularPreguntasActivasEVSI(
  hechosConocidos: Record<string, string | number | boolean>,
  descartadas: string[] = []
): ResultadoDiagnosticoEVSI {
  const preguntas: PreguntaActivaEVSI[] = [];
  const suprimidas: string[] = [];

  for (const variable of CATALOGO_INCERTIDUMBRES_HOGAR) {
    if (descartadas.includes(variable.clave_hecho)) continue;
    if (
      Object.prototype.hasOwnProperty.call(hechosConocidos, variable.clave_hecho) &&
      hechosConocidos[variable.clave_hecho] !== undefined &&
      hechosConocidos[variable.clave_hecho] !== ""
    ) {
      continue;
    }

    // If single taxpayer, spouse income does not change joint filing
    if (variable.clave_hecho === "conyuge_rendimiento_trabajo" && hechosConocidos.estado_civil === "soltero") {
      suprimidas.push(variable.clave_hecho);
      continue;
    }
    // If no mortgage debt and no home purchase context, check if pre-2013 still applies only when mortgage exists
    if (variable.clave_hecho === "vivienda_habitual_pre2013" && Number(hechosConocidos.hipoteca_capital_pendiente || 0) <= 0) {
      suprimidas.push(variable.clave_hecho);
      continue;
    }

    const evaluadas = variable.ramas.map((rama) => {
      const escenario = { ...hechosConocidos, [variable.clave_hecho]: rama.valor };
      const { cuotaOptima, ahorroOptimo } = evaluarEscenarioHogar(escenario);
      return {
        etiqueta: rama.etiqueta,
        valor: rama.valor,
        probabilidad: rama.probabilidad,
        cuota: cuotaOptima,
        ahorro: ahorroOptimo,
      };
    });

    const cuotas = evaluadas.map((e) => e.cuota);
    const maxCuota = Math.max(...cuotas);
    const minCuota = Math.min(...cuotas);
    const impactoMax = round2(maxCuota - minCuota);

    const cuotaEsperada = round2(evaluadas.reduce((acc, e) => acc + e.probabilidad * e.cuota, 0));
    const desviacionEsperadaEuros = round2(
      evaluadas.reduce((acc, e) => acc + e.probabilidad * Math.abs(e.cuota - cuotaEsperada), 0)
    );
    // Decision-theoretic EVSI: expected value of tailoring the optimal strategy vs conservative prior branch
    const ramaConservadora = Math.max(...cuotas);
    const gananciaDecision = round2(Math.max(0, ramaConservadora - cuotaEsperada) * 0.5);
    const evsiEuros = round2(Math.max(desviacionEsperadaEuros, gananciaDecision));

    if (impactoMax < 0.01 || evsiEuros < 0.01) {
      suprimidas.push(variable.clave_hecho);
      continue;
    }

    preguntas.push({
      clave_hecho: variable.clave_hecho,
      pregunta_formulada: `Solo necesito confirmar un dato porque cambia tu cuota hasta en ${impactoMax.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €: ${variable.pregunta_usuario}`,
      fundamento_normativo: variable.fundamento_normativo,
      evsi_euros: fmt2(evsiEuros),
      impacto_maximo_euros: fmt2(impactoMax),
      cuota_esperada_a_priori: fmt2(cuotaEsperada),
      ramas_evaluadas: evaluadas.map((e) => ({
        etiqueta: e.etiqueta,
        valor: e.valor,
        probabilidad: e.probabilidad,
        cuota_optima_euros: fmt2(e.cuota),
        ahorro_optimo_euros: fmt2(e.ahorro),
      })),
    });
  }

  preguntas.sort((a, b) => {
    const diffEvsi = Number(b.evsi_euros) - Number(a.evsi_euros);
    if (Math.abs(diffEvsi) > 0.005) return diffEvsi;
    return Number(b.impacto_maximo_euros) - Number(a.impacto_maximo_euros);
  });

  return {
    preguntas_ordenadas: preguntas,
    variables_suprimidas_cero_euros: suprimidas,
  };
}
