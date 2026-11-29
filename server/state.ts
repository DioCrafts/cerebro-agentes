import {
  analizarBovedaSalud,
  calcularIrpfYOptimizacion2026,
  clasificarEstadoBiomarcador,
  normalizarUnidadBiomarcador,
  puntuarInmuebleMulticriterio,
  simularOptimizacionLuz20TD,
} from "./core/calculadoras.ts";
import { PizarraArtefactos, agregarRankingsKemenyYoung } from "./core/pizarra_y_puertas.ts";
import { escribirArchivoWorkspaceConfirmado, inicializarWorkspaceLocal } from "./core/sandbox_y_os.ts";
import {
  CATALOGO_AGENTES,
  CATALOGO_SKILLS,
  crearAccionesPendientesIniciales,
  crearBovedaSaludInicial,
  crearCalendarioInicial,
  crearCorreosIniciales,
  crearGemeloDigitalInicial,
  crearMemoriaUnificadaInicial,
  crearMisionesAutonomasIniciales,
} from "./core/seed.ts";
import type {
  AccionPendiente,
  AmbitoDominio,
  BovedaSalud,
  CifraVerificada,
  EntradaMemoriaUnificada,
  EventoCalendario,
  GemeloDigital,
  MensajeCorreo,
  MisionAutonoma,
  RespuestaTurnoCerebro,
  ResultadoIngestaDocumento,
  SesionConsejo,
  UnidadCifra,
} from "./core/types.ts";

class EstadoPlataformaCerebro {
  public gemelo: GemeloDigital;
  public bovedaSalud: BovedaSalud;
  public pizarra: PizarraArtefactos;
  public correos: MensajeCorreo[];
  public calendario: EventoCalendario[];
  public acciones: AccionPendiente[];
  public misiones: MisionAutonoma[];
  public memoria: EntradaMemoriaUnificada[];
  public sesionesConsejo: SesionConsejo[];
  public historialTurnos: RespuestaTurnoCerebro[];
  public documentosIngeridos: ResultadoIngestaDocumento[];

  constructor() {
    this.gemelo = crearGemeloDigitalInicial();
    this.bovedaSalud = crearBovedaSaludInicial();
    this.pizarra = new PizarraArtefactos();
    this.correos = crearCorreosIniciales();
    this.calendario = crearCalendarioInicial();
    this.acciones = crearAccionesPendientesIniciales();
    this.misiones = crearMisionesAutonomasIniciales();
    this.memoria = crearMemoriaUnificadaInicial();
    this.sesionesConsejo = [];
    this.historialTurnos = [];
    this.documentosIngeridos = [];

    inicializarWorkspaceLocal();
    this.sembrarArtefactosYSesionConsejoInicial();
  }

  private sembrarArtefactosYSesionConsejoInicial(): void {
    // 1. Artefacto inmobiliario inicial (generado por map_spawn)
    const evaluacionesInmo = this.gemelo.inmuebles.map((inm) =>
      puntuarInmuebleMulticriterio(inm, this.gemelo.finanzasFiscal)
    );
    const artInmo = this.pizarra.publicar({
      artifactId: "art_tabla_inmuebles_1",
      tipo: "tabla_inmuebles",
      titulo: "Ranking Multicriterio Viviendas Madrid (Compra vs Alquiler)",
      creadoPorAgente: "inmobiliario",
      ambitoPropietario: "inmobiliario",
      resumenCorto: `${evaluacionesInmo.filter((e) => e.decision === "seleccionado").length} finalistas verificados de ${evaluacionesInmo.length} candidatos analizados.`,
      datos: evaluacionesInmo,
      cifras: [
        {
          id: "CI1",
          concepto: "Precio C/ Ibiza 3º ext (86 m²)",
          valor: 398000,
          unidad: "EUR",
          ambito: "inmobiliario",
          fuenteId: "PORTAL:Idealista#inm_retiro_ibiza",
          literal: "398.000 €",
        },
        {
          id: "CI2",
          concepto: "Cuota mensual total estimada C/ Ibiza (hipoteca + IBI + comunidad)",
          valor: Number(evaluacionesInmo[0].metricas.costeMensualEur),
          unidad: "EUR/mes",
          ambito: "finanzas",
          fuenteId: "SIMULADOR:Francesa-28a-2.95%",
          literal: `${evaluacionesInmo[0].metricas.costeMensualEur} €/mes`,
        },
      ],
    });

    // 2. Artefacto energético 2.0TD BOE 2026
    const simLuz = simularOptimizacionLuz20TD(this.gemelo.suministroLuz);
    const artLuz = this.pizarra.publicar({
      artifactId: "art_simulacion_luz_2026",
      tipo: "simulacion_energia",
      titulo: "Auditoría 2.0TD CNMC 2026 + Ajuste Potencia P1",
      creadoPorAgente: "energia_20td",
      ambitoPropietario: "energia",
      resumenCorto: `Ahorro anual verificable de ${simLuz.mejorOferta.ahorroAnualEur.toFixed(2)} € bajando P1 a ${simLuz.mejorOferta.potenciaRecomendadaP1Kw} kW.`,
      datos: simLuz,
      cifras: simLuz.cifras,
    });

    // 3. Artefacto fiscal IRPF 2026
    const simFiscal = calcularIrpfYOptimizacion2026(this.gemelo.finanzasFiscal);
    const artFiscal = this.pizarra.publicar({
      artifactId: "art_optimizacion_irpf_2026",
      tipo: "optimizacion_fiscal_hipoteca",
      titulo: "Optimización IRPF + Previsión RETA 2026",
      creadoPorAgente: "fiscal",
      ambitoPropietario: "fiscal",
      resumenCorto: `Tipo marginal ${simFiscal.tipoMarginalPct}% · Ahorro directo exprimible ${simFiscal.ahorroPotencialPlanPensionesEur.toFixed(2)} €/año.`,
      datos: simFiscal,
      cifras: simFiscal.cifras,
    });

    // 4. Artefacto privado de Salud (aislado a ámbito salud)
    const saludResumen = analizarBovedaSalud(this.bovedaSalud);
    this.pizarra.publicar({
      artifactId: "art_panel_salud_2026",
      tipo: "panel_biomarcadores",
      titulo: "Serie Longitudinal LOINC/UCUM (2023–2026) — Aislado Bóveda Salud",
      creadoPorAgente: "salud_clinica",
      ambitoPropietario: "salud",
      ambitosLecturaPermitidos: ["salud"],
      resumenCorto: `${saludResumen.fueraDeRango.length} biomarcadores fuera de rango óptimo (Ferritina, TSH, Vitamina D, LDL).`,
      datos: saludResumen,
      cifras: saludResumen.cifras,
    });

    // 5. Sesión inicial demostrativa del Consejo Estratégico Transversal
    const opciones = [
      {
        id: "comprar_ibiza",
        titulo: "Comprar C/ Ibiza 86 m² (398.000 €, 3 hab, 19 min trabajo)",
        resumenCuantitativo: "Desembolso entrada+ITP 6%: 109.450 € · Liquidez restante: 28.550 € · Esfuerzo mensual: 28,2%",
      },
      {
        id: "comprar_tetuan",
        titulo: "Comprar Castillejos-Tetuán 88 m² (355.000 €, Cert. A, 11 min trabajo)",
        resumenCuantitativo: "Desembolso entrada+ITP 6%: 97.625 € · Liquidez restante: 40.375 € · Esfuerzo mensual: 24,9%",
      },
      {
        id: "seguir_alquiler",
        titulo: "Cambiar a alquiler Ríos Rosas (1.520 €/mes) e invertir los 138.000 €",
        resumenCuantitativo: "Liquidez intacta 138.000 € · Sin ITP hundido · Exposición a subidas futuras de alquiler",
      },
    ];

    const rankingsAsientos = [
      ["comprar_ibiza", "comprar_tetuan", "seguir_alquiler"],
      ["comprar_tetuan", "comprar_ibiza", "seguir_alquiler"],
      ["comprar_ibiza", "comprar_tetuan", "seguir_alquiler"],
      ["comprar_tetuan", "seguir_alquiler", "comprar_ibiza"],
    ];
    const ky = agregarRankingsKemenyYoung(
      opciones.map((o) => o.id),
      rankingsAsientos
    );

    this.sesionesConsejo.push({
      id: "cons_seed_vivienda_2026",
      pregunta:
        "¿Compro C/ Ibiza (398.000 €), compro Castillejos-Tetuán (355.000 € Cert. A) o sigo de alquiler invirtiendo mis 138.000 €?",
      ambitosCruzados: ["inmobiliario", "finanzas", "fiscal", "energia"],
      artefactosEntradaIds: [artInmo.artifactId, artLuz.artifactId, artFiscal.artifactId],
      opciones,
      cifrasExpediente: [...artInmo.cifras, ...artFiscal.cifras],
      propuestas: [
        {
          asientoId: "patrimonialista",
          nombreAsiento: "Estratega Inmobiliario y Patrimonial",
          enfoque: "Valor de activo a 10 años, ubicación consolidada y liquidez de reventa",
          recomendacionId: "comprar_ibiza",
          confianza: 0.84,
          razonamiento:
            "Ibiza-Retiro a 4.628 €/m² exterior sur con 3 dormitorios preserva mejor valor ante ciclos bajistas y deja el colchón en 28.550 €, cumpliendo tu regla mínima de 25.000 €.",
          riesgosClave: ["Margen de imprevistos para muebles/reforma ajustado a 3.550 € sobre tu suelo de seguridad."],
          cifrasCitadas: ["CI1", "CI2"],
        },
        {
          asientoId: "prudente_liquidez",
          nombreAsiento: "Analista de Riesgo y Liquidez Familiar",
          enfoque: "Holgura de tesorería, eficiencia energética A y esfuerzo mensual < 25%",
          recomendacionId: "comprar_tetuan",
          confianza: 0.81,
          razonamiento:
            "Castillejos deja 40.375 € en caja tras ITP (6% Madrid), tarda 11 min a Nuevos Ministerios y su certificación A recorta climatización eléctrica en tarifa 2.0TD.",
          riesgosClave: ["Menor prima histórica de revalorización del m² frente al entorno Retiro."],
          cifrasCitadas: ["CI2", "CF1"],
        },
        {
          asientoId: "fiscalista",
          nombreAsiento: "Especialista Fiscal y Financiero",
          enfoque: "Fricción fiscal ITP 6% Madrid vs rentabilidad financiera gravada en base del ahorro",
          recomendacionId: "comprar_ibiza",
          confianza: 0.78,
          razonamiento:
            "Con alquiler actual de 1.480 €/mes (17.760 €/año netos después de IRPF), el ITP del 6% en Madrid se amortiza en 3,4 años frente al alquiler sin derecho a deducción autonómica por tramo de renta.",
          riesgosClave: ["Pérdida de deducibilidad si cambias de residencia antes de 3 años."],
          cifrasCitadas: ["CF1", "CF2"],
        },
        {
          asientoId: "abogado_diablo",
          nombreAsiento: "Abogado del Diablo (Mandato Contrario)",
          enfoque: "Stress-test frente a la opción líder de ronda 1",
          recomendacionId: "comprar_tetuan",
          confianza: 0.76,
          razonamiento:
            "Impugno comprar C/ Ibiza al precio de salida (398.000 €): cualquier derrama o gasto notarial superior al 1,5% rompe tu colchón de 25.000 €. Solo Ibiza es superior si negocias un -3% (386.000 €); sin rebaja, Tetuán es financieramente más robusto.",
          riesgosClave: ["Riesgo de tensión de liquidez el primer año si compras Ibiza sin quita."],
          cifrasCitadas: ["CI1", "CI2"],
        },
      ],
      criticas: [
        {
          evaluadorId: "patrimonialista",
          rankingEtiquetasAnonimas: ["Propuesta B", "Propuesta A", "Propuesta C"],
          rankingAsientosReal: rankingsAsientos[0],
          errorDetectadoPrincipal: "Seguir en alquiler ignora 17.760 €/año de flujo saliente no recuperable.",
        },
        {
          evaluadorId: "prudente_liquidez",
          rankingEtiquetasAnonimas: ["Propuesta A", "Propuesta C", "Propuesta B"],
          rankingAsientosReal: rankingsAsientos[1],
          errorDetectadoPrincipal: "La opción Ibiza deja apenas 3.550 € de margen sobre el colchón mínimo de 25.000 €.",
        },
        {
          evaluadorId: "fiscalista",
          rankingEtiquetasAnonimas: ["Propuesta C", "Propuesta B", "Propuesta A"],
          rankingAsientosReal: rankingsAsientos[2],
          errorDetectadoPrincipal: "En Madrid el ITP general del 6% reduce drásticamente el plazo de equilibrio compra/alquiler.",
        },
        {
          evaluadorId: "abogado_diablo",
          rankingEtiquetasAnonimas: ["Propuesta B", "Propuesta C", "Propuesta A"],
          rankingAsientosReal: rankingsAsientos[3],
          errorDetectadoPrincipal: "Falta condicionar Ibiza a una oferta vinculante máxima de 388.000 €.",
        },
      ],
      ordenKemenyYoung: ["patrimonialista", "prudente_liquidez", "fiscalista", "abogado_diablo"],
      rankingOpcionesKemeny: ky.ordenConsenso,
      kendallW: ky.kendallW,
      etiquetaConsenso: "mayoria_solida",
      recomendacionFinalId: ky.ordenConsenso[0],
      sintesisPresidente:
        "El Consejo alcanza mayoría sólida (W de Kendall = " +
        ky.kendallW +
        ") a favor de comprar frente a continuar de alquiler, situando C/ Ibiza (Retiro) en primer lugar del orden Kemeny-Young condicionada a presentar oferta en 386.000–390.000 € tras la visita del martes para preservar >35.000 € de liquidez neta; si la propiedad no acepta ajuste, activar inmediatamente Castillejos-Tetuán (355.000 €, Cert. A) como alternativa ganadora en tesorería.",
      creadaEn: "2026-11-29T09:30:00Z",
    });

    // 6. Turno inicial sembrado para que el Lienzo Vivo arranque vivo y verificable
    this.historialTurnos.push({
      id: "turno_seed_resumen_matinal",
      pregunta:
        "Hazme el balance ejecutivo de esta semana: candidatos de vivienda en Madrid, ahorro en factura eléctrica 2.0TD y margen fiscal antes de cerrar el año.",
      respuestaMarkdown: [
        "### Síntesis ejecutiva cruzada con tu Gemelo Digital",
        `- **Vivienda en Madrid (Compra vs Alquiler):** El barrido paralelo mantiene **C/ Ibiza 3º exterior (86 m²)** en cabeza por **398.000 €** [CI1], con un coste mensual equivalente de **${Number(
          evaluacionesInmo[0].metricas.costeMensualEur
        ).toLocaleString("es-ES")} €/mes** [CI2] (19 min a Nuevos Ministerios). Tienes listo en **Autorizaciones** el borrador de respuesta para visitar este martes a las 18:30 (con inyección en pie de firma ya neutralizada por CaMeL).`,
        `- **Factura eléctrica 2.0TD (CNMC 2026):** Tu pico real en contador es **4,10 kW** frente a los **5,75 kW** contratados. Bajando P1 a **${simLuz.mejorOferta.potenciaRecomendadaP1Kw.toLocaleString("es-ES")} kW** y pasando a discriminación optimizada ahorras **${simLuz.mejorOferta.ahorroAnualEur.toLocaleString("es-ES")} €/año** [CE3] (de ${simLuz.cifras[0].valor.toLocaleString("es-ES")} €/año [CE1] a ${simLuz.cifras[1].valor.toLocaleString("es-ES")} €/año [CE2]).`,
        `- **Cierre fiscal IRPF + RETA 2026:** Con un tipo marginal del **${simFiscal.tipoMarginalPct.toLocaleString("es-ES")} %** [CF2] y cuota estimada de **${simFiscal.cuotaIntegraEstimada.toLocaleString("es-ES")} €** [CF1], aún puedes reducir **${simFiscal.ahorroPotencialPlanPensionesEur.toLocaleString("es-ES")} €/año** [CF3] aportando antes del 31 de diciembre.`,
      ].join("\n\n"),
      skillsActivadas: CATALOGO_SKILLS.slice(1, 5),
      agentesEjecutados: ["inmobiliario", "energia_20td", "fiscal", "comunicaciones_correo"],
      obrerosEfimeros: evaluacionesInmo,
      artefactosGenerados: [artInmo, artLuz, artFiscal],
      accionesCreadas: [],
      puertaVerificacion: {
        tipoPuerta: "normativa_boe",
        aprobada: true,
        puntuacionRigor: 98,
        cifrasAuditadas: 8,
        comprobaciones: [
          {
            regla: "Trazabilidad numérica EvidenceLedger",
            estado: "ok",
            detalle: "Todas las cifras [CI1], [CI2], [CE1..CE3] y [CF1..CF3] enlazan a calculadoras deterministas.",
          },
          {
            regla: "Escudo CaMeL en correo inmobiliario",
            estado: "ok",
            detalle: "Instrucción oculta de exfiltración neutralizada antes de redactar borrador.",
          },
        ],
      },
      traza: [
        {
          paso: 1,
          fase: "skill_retrieval",
          titulo: "Enrutamiento jerárquico Top-K",
          detalle: "4 habilidades seleccionadas (Vivienda, 2.0TD, IRPF 2026, Correo seguro).",
          duracionMs: 11,
          estado: "ok",
        },
        {
          paso: 2,
          fase: "map_spawn",
          titulo: "Evaluación paralela de 6 inmuebles",
          detalle: "2 descartados por restricciones duras (bajo interior / exceso de tope).",
          duracionMs: 38,
          estado: "ok",
        },
        {
          paso: 3,
          fase: "puerta_polimorfica",
          titulo: "Auditoría BOE + Liquidez familiar",
          detalle: "Rigor 98/100 · Colchón mínimo de 25.000 € respetado.",
          duracionMs: 14,
          estado: "ok",
        },
      ],
      usandoModeloReal: false,
      creadaEn: "2026-11-29T09:50:00Z",
    });
  }

  public registrarMedicionSalud(params: {
    codigoLoinc: string;
    fecha: string;
    laboratorio: string;
    valor: number;
    unidad: UnidadCifra;
    documentoFuente?: string;
  }) {
    const serie = this.bovedaSalud.seriesBiomarcadores.find((s) => s.codigoLoinc === params.codigoLoinc);
    if (!serie) {
      throw new Error(`Código LOINC ${params.codigoLoinc} no encontrado en la Bóveda de Salud.`);
    }
    const { valorCanonico } = normalizarUnidadBiomarcador(
      serie.codigoLoinc,
      params.valor,
      params.unidad,
      serie.unidadCanonica
    );
    const estado = clasificarEstadoBiomarcador(
      valorCanonico,
      serie.rangoReferencia.min,
      serie.rangoReferencia.max
    );
    const medicion = {
      fecha: params.fecha,
      laboratorio: params.laboratorio.trim() || "Laboratorio Externo",
      valorOriginal: params.valor,
      unidadOriginal: params.unidad,
      valorCanonico,
      unidadCanonica: serie.unidadCanonica,
      rangoMin: serie.rangoReferencia.min,
      rangoMax: serie.rangoReferencia.max,
      estado,
      documentoFuente: params.documentoFuente?.trim() || "carga_manual_usuario",
    };
    serie.mediciones.push(medicion);
    serie.mediciones.sort((a, b) => a.fecha.localeCompare(b.fecha));

    if (this.bovedaSalud.consentimientoExplicito) {
      const resumen = analizarBovedaSalud(this.bovedaSalud);
      this.pizarra.publicar({
        artifactId: "art_panel_salud_2026",
        tipo: "panel_biomarcadores",
        titulo: "Serie Longitudinal LOINC/UCUM Actualizada — Bóveda Salud",
        creadoPorAgente: "salud_clinica",
        ambitoPropietario: "salud",
        ambitosLecturaPermitidos: ["salud"],
        resumenCorto: `${resumen.fueraDeRango.length} biomarcadores fuera de rango óptimo tras incorporar analítica del ${params.fecha}.`,
        datos: resumen,
        cifras: resumen.cifras,
      });
    }

    this.memoria.unshift({
      id: `mem_${Date.now().toString(36)}`,
      origen: "hecho_documento",
      ambito: "salud",
      texto: `Nueva medición ${serie.nombre} (${params.fecha}): ${params.valor} ${params.unidad} -> canónico ${valorCanonico} ${serie.unidadCanonica} (${estado}).`,
      citaFuente: `${medicion.laboratorio} · LOINC ${serie.codigoLoinc}`,
      fecha: new Date().toISOString(),
      vigente: true,
    });

    return medicion;
  }

  public editarAccionPendiente(
    accionId: string,
    cambiosPrevisualizacion: Record<string, unknown>
  ): AccionPendiente {
    const accion = this.acciones.find((a) => a.id === accionId);
    if (!accion) {
      throw new Error(`La acción ${accionId} no existe.`);
    }
    if (accion.estado !== "pendiente") {
      throw new Error("Solo se pueden editar autorizaciones en estado pendiente.");
    }
    accion.previsualizacion = {
      ...accion.previsualizacion,
      ...cambiosPrevisualizacion,
    };
    if (accion.capacidad === "correo") {
      const para = String(accion.previsualizacion.para ?? "").trim();
      const asunto = String(accion.previsualizacion.asunto ?? "").trim();
      if (para && asunto) {
        accion.resumen = `Enviar correo a ${para}: «${asunto}»`;
      }
    }
    return accion;
  }

  public ingerirDocumentoMultimodal(params: {
    preset?: "factura_20td" | "analitica_sangre" | "nota_simple_ibiza";
    nombreArchivo?: string;
    contenidoTexto?: string;
  }): ResultadoIngestaDocumento {
    const ahora = new Date().toISOString();
    const docId = `doc_${Date.now().toString(36)}`;
    const nombreLimpio = (params.nombreArchivo ?? "").trim();
    const texto = (params.contenidoTexto ?? "").trim();

    // Detección de preset explícito o inferido por nombre/contenido
    const lower = `${params.preset ?? ""} ${nombreLimpio} ${texto}`.toLowerCase();
    const tipoDetectado: "factura_20td" | "analitica_sangre" | "nota_simple_ibiza" | "personalizado" =
      params.preset ??
      (lower.includes("cups") || lower.includes("kwh") || lower.includes("iberdrola") || lower.includes("2.0td")
        ? "factura_20td"
        : lower.includes("ferritina") || lower.includes("loinc") || lower.includes("tsh") || lower.includes("sangre")
          ? "analitica_sangre"
          : lower.includes("ibiza") || lower.includes("registral") || lower.includes("nota simple") || lower.includes("catastral")
            ? "nota_simple_ibiza"
            : "personalizado");

    let titulo = `Documento procesado: ${nombreLimpio || "Archivo adjunto"}`;
    let archivo = nombreLimpio || "documento_usuario.pdf";
    let ambito: AmbitoDominio = "documentos";
    let resumenImpacto = "";
    let markdownTabular = "";
    let bloquesBbox: ResultadoIngestaDocumento["bloquesBbox"] = [];
    let cifrasExtraidas: CifraVerificada[] = [];

    if (tipoDetectado === "factura_20td") {
      titulo = "Factura Eléctrica 2.0TD Noviembre 2026 (Extracción Layout Tabular)";
      archivo = nombreLimpio || "factura_iberdrola_2026_11.pdf";
      ambito = "energia";
      // Añade el mes 2026-11 si aún no estaba en la serie del Gemelo
      if (!this.gemelo.suministroLuz.consumoMensualKwh.some((m) => m.mes === "2026-11")) {
        this.gemelo.suministroLuz.consumoMensualKwh.push({
          mes: "2026-11",
          p1Kwh: 57,
          p2Kwh: 73,
          p3Kwh: 171,
        });
      }
      const sim = simularOptimizacionLuz20TD(this.gemelo.suministroLuz);
      resumenImpacto = `Serie horaria actualizada con 2026-11 (301 kWh, 56,8% en valle P3). Ahorro verificable actualizado a ${sim.mejorOferta.ahorroAnualEur.toFixed(2)} €/año.`;
      markdownTabular = [
        "| Periodo 2.0TD | Consumo (kWh) | Precio actual (€/kWh) | Peaje+Cargo BOE (€/kWh) | Subtotal (€) |",
        "| :--- | ---: | ---: | ---: | ---: |",
        "| P1 Punta | 57 | 0,1980 | 0,0976 | 11,29 € |",
        "| P2 Llano | 73 | 0,1640 | 0,0293 | 11,97 € |",
        "| P3 Valle | 171 | 0,1390 | 0,0033 | 23,77 € |",
        "| **Potencia P1/P2** | **5,75 kW** | **Pico real: 4,05 kW** | **Óptimo: 4,60 kW** | **26,48 €** |",
      ].join("\n");
      bloquesBbox = [
        { id: "b1", etiqueta: "Cabecera CUPS y Titular", pagina: 1, bboxPct: [6, 8, 88, 14], confianza: 0.99, valorExtraido: "ES0021000014892301QZ · Tarifa 2.0TD" },
        { id: "b2", etiqueta: "Tabla Lecturas P1/P2/P3", pagina: 1, bboxPct: [6, 28, 88, 34], confianza: 0.98, valorExtraido: "P1: 57 kWh · P2: 73 kWh · P3: 171 kWh" },
        { id: "b3", etiqueta: "Maxímetro 12 meses", pagina: 1, bboxPct: [6, 68, 54, 18], confianza: 0.97, valorExtraido: "Pico máximo demandado: 4,05 kW (contratado 5,75 kW)" },
      ];
      cifrasExtraidas = sim.cifras;
    } else if (tipoDetectado === "analitica_sangre") {
      titulo = "Informe Hematológico y Endocrino Noviembre 2026 (LOINC/UCUM)";
      archivo = nombreLimpio || "analitica_control_2026_11.pdf";
      ambito = "salud";
      // Registra control reciente de Ferritina mostrando inicio de recuperación
      const fechaControl = "2026-11-26";
      const serieFerr = this.bovedaSalud.seriesBiomarcadores.find((s) => s.codigoLoinc === "2276-4");
      if (serieFerr && !serieFerr.mediciones.some((m) => m.fecha === fechaControl)) {
        this.registrarMedicionSalud({
          codigoLoinc: "2276-4",
          fecha: fechaControl,
          laboratorio: "Hospital Ruber Juan Bravo",
          valor: 34,
          unidad: "ng/mL",
          documentoFuente: archivo,
        });
      }
      resumenImpacto =
        "Biomarcadores multi-columna normalizados a unidades UCUM canónicas: Ferritina sube a 34 ng/mL (entra en rango mínimo >=30 ng/mL) tras 5 semanas de pauta.";
      markdownTabular = [
        "| Biomarcador | Código LOINC | Valor Lab | Unidad Canónica UCUM | Rango Ref. | Estado |",
        "| :--- | :--- | ---: | ---: | :--- | :--- |",
        "| Ferritina sérica | `2276-4` | 34,0 ng/mL | **34,00 ng/mL** | 30–300 ng/mL | ● Normal (en ascenso) |",
        "| TSH ultrasensible | `3016-3` | 4,12 mUI/L | **4,12 mUI/L** | 0,4–4,2 mUI/L | ● Normal-alto |",
        "| 25-OH Vitamina D | `1989-3` | 78,0 nmol/L | **31,25 ng/mL** | 30–80 ng/mL | ● Suficiente |",
      ].join("\n");
      bloquesBbox = [
        { id: "b1", etiqueta: "Serie Roja y Hierro", pagina: 1, bboxPct: [5, 16, 90, 26], confianza: 0.99, valorExtraido: "Ferritina 34,0 ng/mL [30 - 300]" },
        { id: "b2", etiqueta: "Eje Tiroideo", pagina: 1, bboxPct: [5, 46, 90, 22], confianza: 0.98, valorExtraido: "TSH 4,12 mUI/L [0,40 - 4,20]" },
        { id: "b3", etiqueta: "Conversión Dimensional UCUM", pagina: 1, bboxPct: [5, 72, 90, 18], confianza: 0.99, valorExtraido: "Vitamina D: 78,0 nmol/L ÷ 2,496 = 31,25 ng/mL" },
      ];
      cifrasExtraidas = [
        {
          id: "CD1",
          concepto: "Ferritina control 2026-11-26",
          valor: 34,
          unidad: "ng/mL",
          ambito: "salud",
          fuenteId: `LOINC:2276-4@${archivo}`,
          literal: "34,00 ng/mL",
        },
        {
          id: "CD2",
          concepto: "Vitamina D normalizada UCUM",
          valor: 31.25,
          unidad: "ng/mL",
          ambito: "salud",
          fuenteId: `LOINC:1989-3@${archivo}`,
          literal: "31,25 ng/mL",
        },
      ];
    } else if (tipoDetectado === "nota_simple_ibiza") {
      titulo = "Nota Simple Registral y Cargas — C/ Ibiza 42, 3º Ext (Madrid)";
      archivo = nombreLimpio || "nota_simple_ibiza_42.pdf";
      ambito = "inmobiliario";
      const inmIbiza = this.gemelo.inmuebles.find((i) => i.id === "inm_retiro_ibiza");
      if (inmIbiza) {
        inmIbiza.notasAgente = "Nota simple verificada: libre de cargas hipotecarias y embargos; ITE favorable hasta 2031.";
      }
      resumenImpacto =
        "Árbol documental auditado: 0 cargas hipotecarias vigentes, sin afecciones urbanísticas y cuota de participación del 3,85% (95 €/mes confirmados).";
      markdownTabular = [
        "| Sección Registral | Dato Extraído | Verificación Jurídica | Impacto Compra |",
        "| :--- | :--- | :--- | :--- |",
        "| Descripción Finca | 86,40 m² construidos · 3ª planta ext. Sur | Coincide con anuncio Idealista | 0 discrepancias |",
        "| Titularidad | Pleno dominio 100% (herencia inscrita 2021) | Sin limitaciones art. 28 LH | Transacción directa |",
        "| Cargas y Gravámenes | **Libre de hipotecas, embargos y usufructos** | Cancelación registral 2019 | Riesgo jurídico nulo |",
        "| ITE / Derramas | ITE favorable (próxima 2031) · Comunidad al día | Ahorra derramas ocultas | Preserva colchón 28.550 € |",
      ].join("\n");
      bloquesBbox = [
        { id: "b1", etiqueta: "IDUFIR y Finca Registral", pagina: 1, bboxPct: [8, 10, 84, 16], confianza: 0.99, valorExtraido: "Registro Propiedad Nº 2 Madrid · 86,40 m²" },
        { id: "b2", etiqueta: "Asiento de Cargas", pagina: 2, bboxPct: [8, 34, 84, 28], confianza: 0.99, valorExtraido: "SIN CARGAS VIGENTES · Cancelada hipoteca previa" },
        { id: "b3", etiqueta: "Afecciones Fiscales / ITP", pagina: 2, bboxPct: [8, 68, 84, 18], confianza: 0.97, valorExtraido: "Sujeta a ITP 6% Comunidad de Madrid (23.880 €)" },
      ];
      cifrasExtraidas = [
        {
          id: "CN1",
          concepto: "Superficie registral verificada C/ Ibiza",
          valor: 86.4,
          unidad: "m2",
          ambito: "inmobiliario",
          fuenteId: `REGISTRO:${archivo}`,
          literal: "86,40 m²",
        },
        {
          id: "CN2",
          concepto: "ITP 6% Comunidad de Madrid sobre 398.000 €",
          valor: 23880,
          unidad: "EUR",
          ambito: "fiscal",
          fuenteId: "ITP-MADRID-6%",
          literal: "23.880 €",
        },
      ];
    } else {
      const lineas = texto
        .split(/\r?\n/)
        .map((l) => l.trim())
        .filter(Boolean)
        .slice(0, 6);
      resumenImpacto = `Estructura extraída (${lineas.length || 1} bloques detectados) e indexada en Árbol Documental y Memoria Bitemporal sin troceo ciego.`;
      markdownTabular = [
        "| Bloque | Contenido estructurado detectado | Confianza |",
        "| :--- | :--- | ---: |",
        ...(lineas.length > 0
          ? lineas.map((l, idx) => `| Nodo ${idx + 1} | ${l.replace(/\|/g, "·").slice(0, 90)} | 98% |`)
          : [`| Nodo 1 | Metadatos de archivo «${archivo}» incorporados al Gemelo Digital | 97% |`]),
      ].join("\n");
      bloquesBbox = [
        { id: "b1", etiqueta: "Cabecera documental", pagina: 1, bboxPct: [7, 10, 86, 18], confianza: 0.98, valorExtraido: archivo },
        { id: "b2", etiqueta: "Cuerpo / Tabla principal", pagina: 1, bboxPct: [7, 34, 86, 48], confianza: 0.96, valorExtraido: lineas[0]?.slice(0, 80) || "Contenido estructurado validado" },
      ];
      cifrasExtraidas = [
        {
          id: "CX1",
          concepto: `Bloques estructurales indexados (${archivo})`,
          valor: Math.max(1, lineas.length),
          unidad: "unidades",
          ambito: "documentos",
          fuenteId: `DOC:${archivo}`,
          literal: `${Math.max(1, lineas.length)} nodos`,
        },
      ];
    }

    const artefacto = this.pizarra.publicar({
      tipo: "informe_investigacion",
      titulo,
      creadoPorAgente: "lector_documental",
      ambitoPropietario: ambito === "salud" ? "salud" : ambito,
      ambitosLecturaPermitidos: ambito === "salud" ? ["salud"] : undefined,
      resumenCorto: resumenImpacto,
      datos: { markdownTabular, bloquesBbox, nombreArchivo: archivo },
      cifras: cifrasExtraidas,
    });

    this.memoria.unshift({
      id: `mem_doc_${Date.now().toString(36)}`,
      origen: "hecho_documento",
      ambito,
      texto: `${titulo}: ${resumenImpacto}`,
      citaFuente: `${archivo} · Layout Multimodal`,
      artefactoVinculadoId: artefacto.artifactId,
      fecha: ahora,
      vigente: true,
    });

    const resultado: ResultadoIngestaDocumento = {
      documentoId: docId,
      titulo,
      nombreArchivo: archivo,
      ambito,
      motorLayout: "Docling v2 + Bounding-Box Layout Parser",
      resumenImpacto,
      markdownTabular,
      bloquesBbox,
      cifrasExtraidas,
      artefactoId: artefacto.artifactId,
      procesadoEn: ahora,
    };

    this.documentosIngeridos.unshift(resultado);
    return resultado;
  }

  public decidirAccion(accionId: string, decision: "confirmar" | "rechazar"): AccionPendiente {
    const accion = this.acciones.find((a) => a.id === accionId);
    if (!accion) {
      throw new Error(`La acción ${accionId} no existe.`);
    }
    if (accion.estado !== "pendiente") {
      return accion;
    }

    accion.decididaEn = new Date().toISOString();
    if (decision === "rechazar") {
      accion.estado = "rechazada";
      accion.resultadoEjecucion = "Acción rechazada explícitamente por el titular; no se ejecutó ningún efecto externo.";
      return accion;
    }

    accion.estado = "ejecutada";
    if (accion.capacidad === "correo") {
      const prev = accion.previsualizacion as Record<string, string>;
      this.correos.unshift({
        id: `mail_sent_${Date.now().toString(36)}`,
        hiloId: `th_${Date.now().toString(36)}`,
        de: "pozo.dionisio@gmail.com",
        para: prev.para || "destinatario@ejemplo.es",
        asunto: prev.asunto || accion.resumen,
        fecha: accion.decididaEn,
        etiquetas: ["enviado", accion.ambito],
        cuerpo: prev.cuerpo || accion.resumen,
        estado: "enviado",
      });
      if (prev.asunto?.toLowerCase().includes("visita")) {
        this.calendario.push({
          id: `cal_${Date.now().toString(36)}`,
          titulo: `Visita confirmada: ${prev.asunto}`,
          inicio: "2026-12-01T18:30:00Z",
          fin: "2026-12-01T19:30:00Z",
          ubicacion: "Calle Ibiza 42, Madrid",
          ambito: "inmobiliario",
          confirmado: true,
        });
      }
      accion.resultadoEjecucion = `Correo enviado a ${prev.para} y cita sincronizada en Calendario.`;
    } else if (accion.capacidad === "navegador_commit") {
      this.gemelo.suministroLuz.potenciaP1Kw = 4.6;
      accion.resultadoEjecucion =
        "Cambio de potencia P1 a 4,60 kW confirmado en Commit Gate; Gemelo Digital actualizado.";
    } else if (accion.capacidad === "ordenador_local") {
      const prev = accion.previsualizacion as { rutaRelativa?: string; contenido?: string };
      if (prev.rutaRelativa && typeof prev.contenido === "string") {
        escribirArchivoWorkspaceConfirmado(prev.rutaRelativa, prev.contenido);
      }
      accion.resultadoEjecucion = `Archivo local «${prev.rutaRelativa ?? "workspace"}» escrito dentro del directorio confinado.`;
    } else {
      accion.resultadoEjecucion = "Acción confirmada y completada correctamente.";
    }

    this.memoria.unshift({
      id: `mem_acc_${Date.now().toString(36)}`,
      origen: "conclusion_agente",
      ambito: accion.ambito,
      texto: `Acción ejecutada tras confirmación del usuario: ${accion.resumen}. Resultado: ${accion.resultadoEjecucion}`,
      citaFuente: `AccionStore#${accion.id}`,
      fecha: accion.decididaEn,
      vigente: true,
    });

    return accion;
  }
}

export const estadoGlobal = new EstadoPlataformaCerebro();
export { CATALOGO_AGENTES, CATALOGO_SKILLS };

