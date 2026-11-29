import test from "node:test";
import assert from "node:assert/strict";
import {
  calcularCurvaPatrimonio15Anios,
  calcularDiffUnificado,
  calcularEscalaGraficaClinica,
  construirHitosBitemporales,
  simularIrpfReactivo,
  simularLuzReactiva,
} from "./analytics";
import type { BovedaSalud, GemeloDigital, SerieBiomarcador, SuministroEnergia } from "../types";

const suministroFixture: SuministroEnergia = {
  cups: "ES0021000014892301QZ",
  titular: "Dionisio Pozo",
  tarifaAcceso: "2.0TD",
  potenciaP1Kw: 5.75,
  potenciaP2Kw: 5.75,
  comercializadoraActual: "Iberdrola Plan Estable Libre",
  modalidadActual: "libre_fija",
  preciosActualesEurKwh: { p1: 0.198, p2: 0.164, p3: 0.139 },
  potenciaActualEurKwAnio: { p1: 39.8, p2: 14.2 },
  consumoMensualKwh: [
    { mes: "2026-09", p1Kwh: 55, p2Kwh: 70, p3Kwh: 160 },
    { mes: "2026-10", p1Kwh: 60, p2Kwh: 75, p3Kwh: 165 },
  ],
};

test("calcularCurvaPatrimonio15Anios calcula cuota, liquidez tras ITP y 16 puntos (0..15)", () => {
  const res = calcularCurvaPatrimonio15Anios({
    precioViviendaEur: 398000,
    ahorroInicialEur: 138000,
    alquilerMensualInicialEur: 1520,
    interesHipotecaPct: 2.95,
    aniosHipoteca: 28,
  });

  assert.equal(res.puntos.length, 16);
  assert.equal(res.desembolsoInicialEur, 109450);
  assert.equal(res.liquidezTrasCompraEur, 28550);
  assert.equal(res.colchonRespetado, true);
  assert.ok(res.cuotaMensualHipotecaEur > 1300 && res.cuotaMensualHipotecaEur < 1450);
  assert.ok(res.anioEquilibrio !== null && res.anioEquilibrio >= 2 && res.anioEquilibrio <= 10);
});

test("simularLuzReactiva reduce coste anual al bajar potencia contratada P1", () => {
  const alta = simularLuzReactiva(suministroFixture, 5.75);
  const baja = simularLuzReactiva(suministroFixture, 4.1);

  assert.ok(baja.ofertas[0].costeAnualConImpuestosEur < alta.ofertas[0].costeAnualConImpuestosEur);
  assert.ok(alta.mejorOferta.ahorroAnualEur > 150);
  assert.ok(alta.porcentajeValleP3 > 50);
});

test("simularIrpfReactivo aplica tramo marginal Madrid y reduce cuota al aportar a plan", () => {
  const perfil: GemeloDigital["finanzasFiscal"] = {
    comunidadAutonoma: "Madrid",
    edadTitular: 36,
    estadoCivil: "soltero",
    descendientes: 1,
    ingresosBrutosTrabajoAnual: 68500,
    ingresosActividadAutonomoNeto: 18400,
    aportacionPlanPensionesIndividual: 600,
    aportacionPlanEmpleo: 1200,
    ahorroLiquidoDisponible: 138000,
    alquilerActualMes: 1480,
  };

  const base = simularIrpfReactivo(perfil, 0);
  const conTope = simularIrpfReactivo(perfil, 1500);

  assert.equal(base.tipoMarginalPct, 43);
  assert.ok(conTope.cuotaIntegraEstimada < base.cuotaIntegraEstimada);
  assert.equal(Number((base.cuotaIntegraEstimada - conTope.cuotaIntegraEstimada).toFixed(2)), 645);
});

test("calcularEscalaGraficaClinica normaliza coordenadas SVG y etiqueta conversiones UCUM", () => {
  const serie: SerieBiomarcador = {
    codigoLoinc: "1989-3",
    nombre: "25-Hidroxivitamina D",
    categoria: "vitaminas",
    unidadCanonica: "ng/mL",
    rangoReferencia: { min: 30, max: 80, notaSexoEdad: "Suficiencia >= 30 ng/mL" },
    mediciones: [
      {
        fecha: "2025-11-05",
        laboratorio: "Synlab",
        valorOriginal: 22.5,
        unidadOriginal: "ng/mL",
        valorCanonico: 22.5,
        unidadCanonica: "ng/mL",
        rangoMin: 30,
        rangoMax: 80,
        estado: "bajo",
        documentoFuente: "a.pdf",
      },
      {
        fecha: "2026-10-19",
        laboratorio: "Quirón",
        valorOriginal: 48.4,
        unidadOriginal: "nmol/L",
        valorCanonico: 19.39,
        unidadCanonica: "ng/mL",
        rangoMin: 30,
        rangoMax: 80,
        estado: "bajo",
        documentoFuente: "b.pdf",
      },
    ],
  };

  const escala = calcularEscalaGraficaClinica(serie);
  assert.equal(escala.puntos.length, 2);
  assert.equal(escala.puntos[0].xPct, 0);
  assert.equal(escala.puntos[1].xPct, 100);
  assert.equal(escala.puntos[0].etiquetaConversionUcum, null);
  assert.ok(escala.puntos[1].etiquetaConversionUcum?.includes("nmol/L"));
  assert.ok(escala.bandaAlturaPct > 5);
});

test("calcularDiffUnificado e hitos bitemporales producen salidas coherentes", () => {
  const diff = calcularDiffUnificado("potencia=5.75\ntarifa=fija", "potencia=4.60\ntarifa=fija\nmodo=3p");
  assert.ok(diff.some((l) => l.tipo === "eliminada" && l.texto.includes("5.75")));
  assert.ok(diff.some((l) => l.tipo === "anadida" && l.texto.includes("4.60")));
  assert.ok(diff.some((l) => l.tipo === "igual" && l.texto.includes("tarifa=fija")));

  const gemeloMin: GemeloDigital = {
    titular: { id: "u1", nombre: "Dionisio", ciudad: "Madrid", direccionTrabajo: "Castellana", preferencias: [] },
    suministroLuz: suministroFixture,
    inmuebles: [],
    finanzasFiscal: {
      comunidadAutonoma: "Madrid",
      edadTitular: 36,
      estadoCivil: "soltero",
      descendientes: 1,
      ingresosBrutosTrabajoAnual: 68500,
      ingresosActividadAutonomoNeto: 18400,
      aportacionPlanPensionesIndividual: 600,
      aportacionPlanEmpleo: 1200,
      ahorroLiquidoDisponible: 138000,
      alquilerActualMes: 1480,
    },
    entidadesGrafo: [],
    objetivosActivos: [],
  };
  const bovedaCerrada: BovedaSalud = {
    consentimientoExplicito: false,
    cifradoAtRestSimulado: "AES-256-GCM",
    ambitosAutorizados: ["salud"],
    alergias: [],
    antecedentesClinicos: [],
    medicacionActual: [],
    seriesBiomarcadores: [],
  };
  const hitos = construirHitosBitemporales(gemeloMin, bovedaCerrada);
  assert.equal(hitos.length, 3);
  assert.equal(hitos[1].ferritinaNgMl, null);
});
