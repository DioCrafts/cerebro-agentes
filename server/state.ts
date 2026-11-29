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
  BovedaSalud,
  EntradaMemoriaUnificada,
  EventoCalendario,
  GemeloDigital,
  MensajeCorreo,
  MisionAutonoma,
  RespuestaTurnoCerebro,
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
      ["comprar_tetuan", "seguir_alquiler", "comprar_ibiza"], // Abogado del diablo alerta sobre colchón ajustado en Ibiza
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

    // Actualiza artefacto en Pizarra si hay consentimiento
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

    // Ejecución real del efecto confirmado según la capacidad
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
