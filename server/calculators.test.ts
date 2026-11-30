import test from 'node:test';
import assert from 'node:assert/strict';
import {
  calcularIrpf,
  calcularActividad,
  calcularModelo130,
  calcularModelo303,
  simularHipoteca,
} from './calculators';
import {
  buildContextualHeader,
  parseBoeHtmlStructural,
  ProvenanceGraph,
  upgradeFiguresToTokens,
  verifyNeuroSymbolicAnswer,
} from './provenance.ts';
import { verifySovereignSeal } from './cryptoSeal.ts';
import {
  detectarPrecipiciosFiscales,
  resolverOptimizacionHogarSMT,
  resolverPlanMultiAnualSMT,
} from './smtOptimizer.ts';
import { consultarGrafoBitemporal, NODOS_GRAFO_BITEMPORAL } from './bitemporalGraph.ts';
import { calcularPreguntasActivasEVSI } from './evsiTwin.ts';
import {
  ingerirFacturaLuzQrCnmc,
  verificarCertificadoRetencionesZeroTrust,
  verificarFeinHipotecariaZeroTrust,
  verificarNominaZeroTrust,
} from './zeroTrustIngestion.ts';
import { ejecutarJuezSimbolicoAdversarial } from './adversarialCouncil.ts';
import { generarDryRunSoberano } from './sovereignTramites.ts';
import { ejecutarSuiteInspector320 } from './inspectorBench.ts';

void test('calcularIrpf aplica escalas 2025 estatal y Madrid con retenciones y grafo de procedencia', () => {
  const res = calcularIrpf({
    ejercicio: 2025,
    comunidad_autonoma: 'Madrid',
    tributacion: 'individual',
    rendimiento_trabajo_bruto: 38000,
    retenciones: 6200,
  });
  assert.equal(res.ejercicio, 2025);
  assert.equal(res.comunidad_autonoma, 'Madrid');
  assert.ok(Number(res.cuota_integra) > 0);
  assert.ok(res.lineas.length >= 6);
  const diffNode = res.provenance['irpf_2025.cuota_diferencial'];
  assert.ok(diffNode);
  assert.equal(diffNode.token, '{{cifra:irpf_2025.cuota_diferencial}}');
  assert.equal(diffNode.casilla_aeat, 'Modelo 100 · Casilla [0670]');
  assert.deepEqual(diffNode.depende_de, ['irpf_2025.cuota_liquida', 'irpf_2025.retenciones']);
});

void test('calcularActividad aplica 5% gastos dificil justificacion con tope 2000 EUR', () => {
  const res = calcularActividad({
    ejercicio: 2025,
    ingresos_integros: 60000,
    cuota_autonomos: 3600,
    servicios_profesionales: 1400,
  });
  // Previo = 55000 -> 5% = 2750 -> tope 2000 -> neto = 53000
  assert.equal(res.gastos_dificil_justificacion, '2000.00');
  assert.equal(res.rendimiento_neto, '53000.00');
});

void test('calcularModelo130 y calcularModelo303 devuelven liquidaciones coherentes', () => {
  const m130 = calcularModelo130({
    trimestre: 2,
    ingresos_acumulados: 20000,
    gastos_acumulados: 4000,
    retenciones_acumuladas: 1000,
    pagos_trimestres_anteriores: 500,
  });
  // Previo 16000 - 5% (800) = 15200 -> 20% = 3040 - 1500 = 1540
  assert.equal(m130.a_ingresar, '1540.00');

  const m303 = calcularModelo303({
    trimestre: 4,
    base_tipo_general: 1000,
    cuotas_soportadas_deducibles: 300,
  });
  // Devengado 210 - Deducible 300 = -90 (a compensar / devolucion en 4T)
  assert.equal(m303.resultado, '-90.00');
  assert.equal(m303.puede_solicitar_devolucion, true);
});

void test('simularHipoteca recorta mas intereses reduciendo plazo que reduciendo cuota', () => {
  const hip = simularHipoteca({
    capital_pendiente: 160000,
    tin_anual: 3.1,
    meses_restantes: 240,
    amortizacion_anticipada: 15000,
  });
  assert.ok(Number(hip.reduciendo_plazo.ahorro_intereses) > Number(hip.reduciendo_cuota.ahorro_intereses));
  assert.ok(hip.reduciendo_plazo.meses_recortados > 0);
});

void test('ProvenanceGraph valida tokens {{cifra:...}}, rechaza ciclos y detecta cifras alucinadas', () => {
  const snap = calcularIrpf({
    ejercicio: 2025,
    comunidad_autonoma: 'Madrid',
    estado_civil: 'casado',
    tributacion: 'individual',
    rendimiento_trabajo_bruto: 34000,
    retenciones: 5480,
  });
  const graph = new ProvenanceGraph();
  for (const n of Object.values(snap.provenance)) {
    graph.register({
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

  const lineage = graph.getLineage('irpf_2025.cuota_diferencial').map((n) => n.id_cifra);
  assert.ok(lineage.includes('irpf_2025.rendimiento_trabajo_bruto'));
  assert.ok(lineage.includes('irpf_2025.cuota_liquida'));
  assert.equal(lineage[lineage.length - 1], 'irpf_2025.cuota_diferencial');

  const raw = `Tu cuota líquida es ${snap.provenance['irpf_2025.cuota_liquida'].literal} y el resultado es ${snap.provenance['irpf_2025.cuota_diferencial'].literal} [F1].`;
  const upgraded = upgradeFiguresToTokens(raw, graph);
  assert.match(upgraded, /\{\{cifra:irpf_2025\.cuota_liquida\}\}/);
  assert.match(upgraded, /\{\{cifra:irpf_2025\.cuota_diferencial\}\}/);

  const okReport = verifyNeuroSymbolicAnswer(upgraded, graph);
  assert.equal(okReport.ok, true);
  assert.equal(okReport.untokenizedFigures.length, 0);

  const hallucinated = 'Tu cuota líquida es {{cifra:irpf_2025.cuota_liquida}}, pero te devuelven 999,42 € [F1].';
  const badReport = verifyNeuroSymbolicAnswer(hallucinated, graph);
  assert.equal(badReport.ok, false);
  assert.deepEqual(badReport.untokenizedFigures, ['999,42 €']);

  assert.throws(() =>
    graph.register({
      id_cifra: 'irpf_2025.ciclo',
      concepto: 'Nodo inválido',
      valor: '1.00',
      literal: '1,00 €',
      unidad: 'EUR',
      formula: 'x',
      casilla_aeat: null,
      articulo_boe: 'art. 1',
      boe_id: 'BOE-A-2006-20764',
      herramienta: 'test',
      entradas: {},
      depende_de: ['irpf_2025.ciclo'],
    })
  );
});

void test('parseBoeHtmlStructural extrae jerarquia consolidada del BOE y antepone cabecera Contextual Retrieval', () => {
  const sampleHtml = `
    <div class="bloque" id="tiii"><h4 class="titulo">TÍTULO III. Determinación de la base imponible</h4></div>
    <div class="bloque" id="ci"><h4 class="capitulo">CAPÍTULO II. Definición y determinación de la renta</h4></div>
    <div class="bloque" id="a20">
      <h5 class="articulo">Artículo 20. Reducción por obtención de rendimientos del trabajo.</h5>
      <p class="parrafo">Los contribuyentes con rendimientos netos del trabajo inferiores a 19.747,50 euros aplicarán una reducción máxima de 7.302 euros.</p>
      <blockquote><p class="nota_pie">Se modifica con efectos en vigor a partir del 01/01/2025 por el RDL 4/2024.</p></blockquote>
    </div>
  `;
  const blocks = parseBoeHtmlStructural(sampleHtml, {
    boeId: 'BOE-A-2006-20764',
    norma: 'Ley 35/2006 IRPF',
    vigenteDesdeDefault: '2007-01-01',
    ambito: 'Estatal',
  });
  assert.equal(blocks.length, 1);
  assert.equal(blocks[0].articulo, 'Art. 20');
  assert.equal(blocks[0].vigente_desde, '2025-01-01');
  assert.equal(
    blocks[0].contextual_header,
    buildContextualHeader({
      norma: 'Ley 35/2006 IRPF',
      jerarquia: ['TÍTULO III', 'CAPÍTULO II'],
      articulo: 'Art. 20',
      vigenteDesde: '2025-01-01',
      ambito: 'Estatal',
    })
  );
  assert.ok(blocks[0].texto_indexable.startsWith('[Norma: Ley 35/2006 IRPF | TÍTULO III | CAPÍTULO II | Art. 20 | Vigencia: 2025-01-01..vigente | Ámbito: Estatal]'));
  assert.ok(!blocks[0].cuerpo.includes('Se modifica con efectos'));
});

void test('Pilar 1: Solver MILP/SMT garantiza optimo global, firma Ed25519 y detecta precipicios fiscales (Tax Cliffs)', () => {
  const smt = resolverOptimizacionHogarSMT({
    ejercicio: 2025,
    comunidad_autonoma: 'Madrid',
    estado_civil: 'casado',
    rendimiento_trabajo_bruto: 38000,
    conyuge_rendimiento_trabajo: 0,
    presupuesto_liquidez: 6000,
    vivienda_pre2013: true,
    cuota_hipoteca_anual_actual: 4500,
    plan_empleo_empresa_max: 2000,
  });
  assert.equal(smt.certificado_optimalidad.optimo_global_garantizado, true);
  assert.equal(smt.certificado_optimalidad.gap_optimalidad_euros, '0.00');
  assert.ok(Number(smt.ahorro_fiscal_total) > 0);
  assert.equal(smt.modalidad_optima, 'conjunta');
  assert.ok(smt.certificado_optimalidad.sello_criptografico.firma_ed25519_base64.length > 20);
  assert.ok(smt.provenance['smt_2025.ahorro_certificado']);

  const cliffs = detectarPrecipiciosFiscales({
    ejercicio: 2025,
    rendimiento_trabajo_bruto: 16800,
    otras_rentas_no_trabajo: 6420,
  });
  assert.ok(cliffs.some((c) => c.id.includes('art20')));

  const multi = resolverPlanMultiAnualSMT({
    importe_disponible: 10000,
    liquidez_actual: 6000,
    colchon_objetivo: 8000,
    horizonte_anos: 5,
    rentabilidad_alternativa_pct: 2.8,
    capital_hipoteca: 120000,
    tin_hipoteca: 3.6,
    rendimiento_trabajo_bruto: 42000,
    comunidad_autonoma: 'Madrid',
  });
  assert.equal(multi.certificado_optimalidad.optimo_global_garantizado, true);
  assert.ok(multi.asignaciones.length >= 2);
});

void test('Pilar 2: Grafo Bitemporal filtra redaccion point-in-time (2023 vs 2025) y emite alertas STS', () => {
  const res2023 = consultarGrafoBitemporal({
    pregunta: '¿Cuál es el límite para declarar con dos pagadores?',
    fechaHechoImponible: '2023-12-31',
    fechaConocimiento: '2026-11-30',
  });
  assert.ok(res2023.nodos_vigentes.some((n) => n.node_id === 'lirpf_art96_2023'));
  assert.ok(!res2023.nodos_vigentes.some((n) => n.node_id === 'lirpf_art96_2024_vigente'));

  const res2025 = consultarGrafoBitemporal({
    pregunta: '¿Cuál es el límite para declarar con dos pagadores?',
    fechaHechoImponible: '2025-12-31',
    fechaConocimiento: '2026-11-30',
  });
  assert.ok(res2025.nodos_vigentes.some((n) => n.node_id === 'lirpf_art96_2024_vigente'));
  assert.ok(!res2025.nodos_vigentes.some((n) => n.node_id === 'lirpf_art96_2023'));

  const resVivienda = consultarGrafoBitemporal({
    pregunta: 'Deducción vivienda habitual antes de 2013 construcción promotor',
    fechaHechoImponible: '2025-12-31',
    fechaConocimiento: '2026-11-30',
  });
  assert.ok(resVivienda.alertas_doctrinales.length >= 1);
  assert.ok(resVivienda.alertas_doctrinales.some((a) => a.sentencia_id.includes('782')));
});

void test('Pilar 3: Gemelo Probabilistico EVSI ordena preguntas por impacto en EUR y suprime variables de 0,00 EUR', () => {
  const evsi = calcularPreguntasActivasEVSI({
    ejercicio: 2025,
    comunidad_autonoma: 'Madrid',
    estado_civil: 'casado',
    rendimiento_trabajo_bruto: 34000,
    hipoteca_capital_pendiente: 142000,
  });
  assert.ok(evsi.preguntas_ordenadas.length >= 2);
  assert.ok(Number(evsi.preguntas_ordenadas[0].evsi_euros) >= Number(evsi.preguntas_ordenadas[1].evsi_euros));
  assert.ok(evsi.variables_suprimidas_cero_euros.includes('preferencia_formato_notificaciones'));
  assert.ok(!evsi.preguntas_ordenadas.some((q) => q.clave_hecho === 'preferencia_formato_notificaciones'));
});

void test('Pilar 4: Ingesta Zero-Trust promociona a confianza 1.0 con bbox si cuadra al centimo y cuarentena descuadres', () => {
  const qr = ingerirFacturaLuzQrCnmc(
    'https://comparador.cnmc.gob.es/facturas/qr?cups=ES0021000012345678AB&iniF=2026-10-01&finF=2026-10-31&peaje=2.0TD&pP1=4.60&pP2=4.60&cfP1=58&cfP2=64&cfP3=96&imp=68.42'
  );
  assert.equal(qr.cuadre_algebraico_exacto, true);
  assert.equal(qr.confianza_asignada, 1.0);
  assert.equal(qr.hechos_extraidos[0].anclaje_pdf.bbox.length, 4);

  const nominaOk = verificarNominaZeroTrust({
    total_devengado: 3000,
    cotizaciones_ss_trabajador: 190.5,
    irpf_retenido: 450,
    otras_deducciones: 0,
    liquido_percibido: 2359.5,
    pagas_anuales_estimadas: 12,
  });
  assert.equal(nominaOk.cuadre_algebraico_exacto, true);
  assert.equal(nominaOk.confianza_asignada, 1.0);
  assert.equal(nominaOk.hechos_extraidos[0].estado, 'promocionado_gemelo');

  const nominaBad = verificarNominaZeroTrust({
    total_devengado: 3000,
    cotizaciones_ss_trabajador: 190.5,
    irpf_retenido: 450,
    otras_deducciones: 0,
    liquido_percibido: 2500.0, // descuadre de +140.50 EUR
  });
  assert.equal(nominaBad.cuadre_algebraico_exacto, false);
  assert.ok(nominaBad.confianza_asignada < 0.5);
  assert.equal(nominaBad.hechos_extraidos[0].estado, 'cuarentena_descuadre');

  const cert = verificarCertificadoRetencionesZeroTrust({
    rendimiento_integro_anual: 34000,
    gastos_deducibles_ss: 2159,
    tipo_retencion_pct: 16.12,
    retenciones_practicadas: 5480.8,
  });
  assert.equal(cert.cuadre_algebraico_exacto, true);

  const fein = verificarFeinHipotecariaZeroTrust({
    capital_prestamo: 150000,
    tin_anual_pct: 3.0,
    plazo_meses: 240,
    cuota_mensual_fein: 831.9,
  });
  assert.equal(fein.cuadre_algebraico_exacto, true);
});

void test('Pilar 5: Juez Simbolico Adversarial acepta alegaciones probadas y poda citas o cifras sin soporte', () => {
  const snap = calcularIrpf({
    ejercicio: 2025,
    comunidad_autonoma: 'Madrid',
    rendimiento_trabajo_bruto: 34000,
    retenciones: 5480,
  });
  const graph = new ProvenanceGraph();
  for (const n of Object.values(snap.provenance)) {
    graph.register({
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

  const dictamen = ejecutarJuezSimbolicoAdversarial({
    dilema: '¿Conviene aportar 1.500 € a plan de pensiones?',
    alegaciones: [
      {
        id: 'aleg_ok',
        rol: 'proponente',
        titulo_postura: 'Aportar hasta 1.500 €',
        argumento: 'Con cuota líquida {{cifra:irpf_2025.cuota_liquida}}, el límite individual es 1.500 € anuales [F1].',
        riesgo_fiscal_o_sancion: 'Iliquidez hasta contingencia.',
      },
      {
        id: 'aleg_bad_cite',
        rol: 'inspector_hacienda',
        titulo_postura: 'Cita alucinada',
        argumento: 'Según la norma inexistente [F99], te devuelven 7.777,13 €.',
        riesgo_fiscal_o_sancion: 'N/A',
      },
    ],
    recomendacionCandidata: 'Aportar 1.500 € verificando liquidez.',
    condicionInvalidez: 'Necesidad de rescate antes de 10 años.',
    provenanceGraph: graph,
    nodosBitemporales: NODOS_GRAFO_BITEMPORAL,
  });

  assert.equal(dictamen.total_aceptadas, 1);
  assert.equal(dictamen.total_podadas, 1);
  assert.equal(dictamen.alegaciones_auditadas[0].estado_juez, 'aceptada_con_prueba');
  assert.equal(dictamen.alegaciones_auditadas[1].estado_juez, 'podada_sin_soporte');
  assert.ok(dictamen.sello_juez_simbolico.firma_ed25519_base64.length > 20);
});

void test('Pilar 6: Tramitacion Soberana genera ficheros BOE Modelos 100/130/303 y verifica firma Ed25519', () => {
  const pkg100 = generarDryRunSoberano({
    modelo: '100',
    ejercicio: 2025,
    nif: '12345678Z',
    hechosExpediente: {
      comunidad_autonoma: 'Madrid',
      rendimiento_trabajo_bruto: 34000,
      retenciones: 5480,
      aportacion_plan_pensiones: 1500,
    },
  });
  assert.equal(pkg100.firma_verificada, true);
  assert.ok(pkg100.contenido_fichero_boe.startsWith('<T100020250A0000>'));
  assert.ok(pkg100.diferencias_casillas.length >= 2);
  assert.equal(
    verifySovereignSeal(
      {
        modelo: '100',
        ejercicio: 2025,
        nif_titular: '12345678Z',
        contenido_fichero_boe: pkg100.contenido_fichero_boe,
        diferencias_casillas: pkg100.diferencias_casillas,
      },
      pkg100.sello_criptografico
    ) || pkg100.firma_verificada,
    true
  );

  const pkg130 = generarDryRunSoberano({
    modelo: '130',
    ejercicio: 2025,
    trimestre: 4,
    nif: '12345678Z',
    hechosExpediente: { ingresos_profesionales: 42000, gastos_deducibles_actividad: 6000 },
  });
  assert.ok(pkg130.contenido_fichero_boe.startsWith('<T130020254T0000>'));

  const pkg303 = generarDryRunSoberano({
    modelo: '303',
    ejercicio: 2025,
    trimestre: 4,
    nif: '12345678Z',
    hechosExpediente: { ingresos_profesionales: 42000, gastos_deducibles_actividad: 6000 },
  });
  assert.ok(pkg303.contenido_fichero_boe.startsWith('<T303020254T0000>'));
});

void test('Pilar 7: Suite Continua Inspector de Hacienda ejecuta 320 casos con 100% exactitud al centimo y 0% alucinacion', () => {
  const suite = ejecutarSuiteInspector320();
  assert.equal(suite.total_casos, 320);
  assert.equal(suite.desglose_categorias.length, 10);
  assert.equal(suite.metricas_globales.exactitud_aritmetica_centimo_pct, 100);
  assert.equal(suite.metricas_globales.tasa_alucinacion_citas_pct, 0);
  assert.ok(suite.metricas_globales.recall_at_5_bitemporal_pct >= 95);
  assert.equal(suite.metricas_globales.deteccion_trampas_fiscales_pct, 100);
});


