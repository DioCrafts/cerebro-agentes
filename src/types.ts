export type AmbitoDominio =
  | "salud"
  | "inmobiliario"
  | "energia"
  | "fiscal"
  | "finanzas"
  | "investigacion"
  | "comunicaciones"
  | "sistema_operativo"
  | "codigo"
  | "ayudas"
  | "suscripciones"
  | "caducidades"
  | "documentos"
  | "navegador";

export type UnidadCifra =
  | "EUR"
  | "EUR/mes"
  | "EUR/año"
  | "EUR/m2"
  | "EUR/kWh"
  | "EUR/kW·año"
  | "%"
  | "kWh"
  | "kW"
  | "m2"
  | "min"
  | "km"
  | "dias"
  | "meses"
  | "años"
  | "unidades"
  | "ng/mL"
  | "nmol/L"
  | "mg/dL"
  | "mmol/L"
  | "mUI/L"
  | "pg/mL"
  | "g/dL"
  | "UI/L"
  | "umol/L";

export interface CifraVerificada {
  id: string;
  concepto: string;
  valor: number;
  unidad: UnidadCifra;
  ambito: AmbitoDominio;
  fuenteId: string;
  literal: string;
  timestamp?: string;
}

export interface MedicionBiomarcador {
  fecha: string;
  laboratorio: string;
  valorOriginal: number;
  unidadOriginal: UnidadCifra;
  valorCanonico: number;
  unidadCanonica: UnidadCifra;
  rangoMin: number;
  rangoMax: number;
  estado: "bajo" | "normal" | "alto" | "critico";
  documentoFuente: string;
}

export interface SerieBiomarcador {
  codigoLoinc: string;
  nombre: string;
  categoria: "hematologia" | "tiroides" | "metabolismo" | "lipidos" | "vitaminas" | "hepatico_renal";
  unidadCanonica: UnidadCifra;
  rangoReferencia: { min: number; max: number; notaSexoEdad: string };
  mediciones: MedicionBiomarcador[];
}

export interface BovedaSalud {
  consentimientoExplicito: boolean;
  cifradoAtRestSimulado: string;
  ambitosAutorizados: AmbitoDominio[];
  alergias: string[];
  antecedentesClinicos: Array<{
    id: string;
    condicion: string;
    desde: string;
    estado: "activo" | "seguimiento" | "resuelto";
    notas: string;
  }>;
  medicacionActual: Array<{
    nombre: string;
    dosis: string;
    frecuencia: string;
  }>;
  seriesBiomarcadores: SerieBiomarcador[];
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

export interface InmuebleCandidato {
  id: string;
  titulo: string;
  operacion: "compra" | "alquiler";
  barrio: string;
  ciudad: string;
  precioEur: number;
  superficieM2: number;
  habitaciones: number;
  planta: string;
  exterior: boolean;
  orientacion: "Sur" | "Sureste" | "Este" | "Oeste" | "Norte" | "Interior";
  certificadoEnergetico: "A" | "B" | "C" | "D" | "E" | "F";
  minutosTrabajoTransporte: number;
  colegioPublicoCerca: boolean;
  gastosComunidadMes: number;
  ibiAnual: number;
  portalOrigen: string;
  urlReferencia: string;
  estado: "activo" | "visitado" | "finalista" | "descartado";
  notasAgente?: string;
}

export interface SuministroEnergia {
  cups: string;
  titular: string;
  tarifaAcceso: "2.0TD";
  potenciaP1Kw: number;
  potenciaP2Kw: number;
  comercializadoraActual: string;
  modalidadActual: "libre_fija" | "pvpc" | "indexada";
  preciosActualesEurKwh: { p1: number; p2: number; p3: number };
  potenciaActualEurKwAnio: { p1: number; p2: number };
  consumoMensualKwh: Array<{
    mes: string;
    p1Kwh: number;
    p2Kwh: number;
    p3Kwh: number;
  }>;
}

export interface PerfilFinancieroFiscal {
  comunidadAutonoma: "Madrid" | "Cataluña" | "Andalucía" | "Comunidad Valenciana" | "País Vasco";
  edadTitular: number;
  estadoCivil: "soltero" | "casado" | "pareja_hecho";
  descendientes: number;
  ingresosBrutosTrabajoAnual: number;
  ingresosActividadAutonomoNeto: number;
  aportacionPlanPensionesIndividual: number;
  aportacionPlanEmpleo: number;
  ahorroLiquidoDisponible: number;
  alquilerActualMes: number;
  hipotecaActual?: {
    capitalPendiente: number;
    euriborActualPct: number;
    diferencialPct: number;
    aniosRestantes: number;
  };
}

export interface EntidadGrafo {
  id: string;
  tipo: "persona" | "suministro" | "inmueble" | "biomarcador" | "cuenta" | "documento" | "objetivo";
  etiqueta: string;
  ambito: AmbitoDominio;
  atributos: Record<string, string | number | boolean>;
  relaciones: Array<{ destinoId: string; relacion: string }>;
  actualizadoEn: string;
}

export interface GemeloDigital {
  titular: {
    id: string;
    nombre: string;
    ciudad: string;
    direccionTrabajo: string;
    preferencias: string[];
  };
  suministroLuz: SuministroEnergia;
  inmuebles: InmuebleCandidato[];
  finanzasFiscal: PerfilFinancieroFiscal;
  entidadesGrafo: EntidadGrafo[];
  objetivosActivos: Array<{
    id: string;
    titulo: string;
    ambitos: AmbitoDominio[];
    prioridad: "alta" | "media" | "baja";
    progresoPct: number;
  }>;
}

export type TipoPuertaVerificacion =
  | "normativa_boe"
  | "clinica_loinc"
  | "restricciones_busqueda"
  | "ejecucion_sandbox"
  | "sintesis_documental";

export interface FichaAgente {
  id: string;
  nombre: string;
  ambito: AmbitoDominio;
  rol: string;
  descripcion: string;
  skills: string[];
  herramientas: string[];
  modeloPreferido: "gemini-4-hydrogen" | "gemini-3.1-flash-lite";
  nivelAccesoDatos: "publico" | "gemelo_estandar" | "boveda_salud" | "sistema_local";
  tipoContratoVerificacion: TipoPuertaVerificacion;
}

export interface SkillDeclarativa {
  id: string;
  nombre: string;
  ambito: AmbitoDominio;
  descripcion: string;
  palabrasClave: string[];
  herramientasRequeridas: string[];
  plantillaInstrucciones: string;
}

export interface ResultadoObreroEfimero {
  workerId: string;
  etiquetaItem: string;
  puntuacion: number;
  decision: "seleccionado" | "revisar" | "descartado";
  resumen: string;
  metricas: Record<string, number | string>;
  duracionMs: number;
}

export type TipoArtefacto =
  | "tabla_inmuebles"
  | "simulacion_energia"
  | "panel_biomarcadores"
  | "optimizacion_fiscal_hipoteca"
  | "informe_investigacion"
  | "borrador_correo"
  | "script_verificado"
  | "diff_archivo_local"
  | "expediente_consejo";

export interface ArtefactoPizarra {
  artifactId: string;
  version: number;
  tipo: TipoArtefacto;
  titulo: string;
  creadoPorAgente: string;
  ambitoPropietario: AmbitoDominio;
  ambitosLecturaPermitidos: AmbitoDominio[];
  publicoEntreAgentes: boolean;
  resumenCorto: string;
  datos: unknown;
  cifras: CifraVerificada[];
  creadoEn: string;
}

export type OrigenConfianza = "usuario_directo" | "gemelo_verificado" | "tercero_cuarentena" | "calculo_sandbox";

export interface ExtraccionCuarentenaCaMeL {
  idExtraccion: string;
  origenExterno: string;
  modeloCuarentena: string;
  inyeccionDetectada: boolean;
  fragmentosSospechososNeutralizados: string[];
  datosEstructuradosExtraidos: Record<string, string | number | boolean | string[]>;
  etiquetasProcedencia: Record<string, OrigenConfianza>;
  politicaEvaluada: {
    herramientaDestino: string;
    permitidoSinPausa: boolean;
    motivo: string;
  };
}

export type EfectoOperacion = "lectura" | "prepara" | "actua";

export interface AccionPendiente {
  id: string;
  ambito: AmbitoDominio;
  agente: string;
  capacidad: "correo" | "calendario" | "navegador_commit" | "ordenador_local" | "conectores_mcp";
  operacion: string;
  efecto: EfectoOperacion;
  resumen: string;
  previsualizacion: Record<string, unknown>;
  estado: "pendiente" | "ejecutada" | "rechazada";
  reglaAutoAprobacionElegible: boolean;
  creadaEn: string;
  decididaEn?: string;
  resultadoEjecucion?: string;
}

export interface MensajeCorreo {
  id: string;
  hiloId: string;
  de: string;
  para: string;
  asunto: string;
  fecha: string;
  etiquetas: string[];
  cuerpo: string;
  contieneInyeccionPrueba?: boolean;
  estado: "recibido" | "borrador" | "enviado";
}

export interface EventoCalendario {
  id: string;
  titulo: string;
  inicio: string;
  fin: string;
  ubicacion: string;
  ambito: AmbitoDominio;
  confirmado: boolean;
}

export interface ResultadoPuertaPolimorfica {
  tipoPuerta: TipoPuertaVerificacion;
  aprobada: boolean;
  puntuacionRigor: number;
  comprobaciones: Array<{
    regla: string;
    estado: "ok" | "aviso" | "bloqueo";
    detalle: string;
  }>;
  cifrasAuditadas: number;
}

export type OrigenMemoria = "dicho_por_usuario" | "hecho_documento" | "conclusion_agente";

export interface EntradaMemoriaUnificada {
  id: string;
  origen: OrigenMemoria;
  ambito: AmbitoDominio;
  texto: string;
  citaFuente: string;
  artefactoVinculadoId?: string;
  fecha: string;
  vigente: boolean;
}

export interface PasoMision {
  id: string;
  titulo: string;
  agente: string;
  tipo: "busqueda" | "sandbox" | "verificacion" | "notificacion" | "accion_gate";
  estado: "pendiente" | "completado" | "esperando_confirmacion";
  resumenResultado?: string;
}

export interface MisionAutonoma {
  id: string;
  titulo: string;
  objetivo: string;
  tipo: "watch_recurrente" | "saga_multidia";
  frecuencia: string;
  ambitos: AmbitoDominio[];
  estado: "activa" | "pausada" | "esperando_usuario" | "completada";
  ultimaEjecucion?: string;
  proximaEjecucion: string;
  iteracionesCompletadas: number;
  hallazgosDetectados: number;
  pasos: PasoMision[];
  ultimoInforme?: string;
}

export interface OpcionConsejo {
  id: string;
  titulo: string;
  resumenCuantitativo: string;
}

export interface PropuestaConsejo {
  asientoId: string;
  nombreAsiento: string;
  enfoque: string;
  recomendacionId: string;
  confianza: number;
  razonamiento: string;
  riesgosClave: string[];
  cifrasCitadas: string[];
}

export interface CriticaCruzada {
  evaluadorId: string;
  rankingEtiquetasAnonimas: string[];
  rankingAsientosReal: string[];
  errorDetectadoPrincipal: string;
}

export interface SesionConsejo {
  id: string;
  pregunta: string;
  ambitosCruzados: AmbitoDominio[];
  artefactosEntradaIds: string[];
  opciones: OpcionConsejo[];
  cifrasExpediente: CifraVerificada[];
  propuestas: PropuestaConsejo[];
  criticas: CriticaCruzada[];
  ordenKemenyYoung: string[];
  rankingOpcionesKemeny: string[];
  kendallW: number;
  etiquetaConsenso: "unanime" | "mayoria_solida" | "dividido";
  sintesisPresidente: string;
  recomendacionFinalId: string;
  creadaEn: string;
}

export interface EventoTrazaTurno {
  paso: number;
  fase:
    | "skill_retrieval"
    | "camel_cuarentena"
    | "despacho_onda"
    | "map_spawn"
    | "sandbox_codigo"
    | "pizarra_artefacto"
    | "puerta_polimorfica"
    | "sintesis_cerebro";
  titulo: string;
  detalle: string;
  duracionMs: number;
  estado: "ok" | "aviso";
}

export interface RespuestaTurnoCerebro {
  id: string;
  pregunta: string;
  respuestaMarkdown: string;
  skillsActivadas: SkillDeclarativa[];
  agentesEjecutados: string[];
  obrerosEfimeros: ResultadoObreroEfimero[];
  artefactosGenerados: ArtefactoPizarra[];
  accionesCreadas: AccionPendiente[];
  puertaVerificacion: ResultadoPuertaPolimorfica;
  extraccionCaMeL?: ExtraccionCuarentenaCaMeL;
  fuentesWeb?: Array<{ titulo: string; url: string }>;
  traza: EventoTrazaTurno[];
  usandoModeloReal: boolean;
  creadaEn: string;
}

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

export interface SimulacionLuzEstado {
  consumoAnualTotalKwh: number;
  porcentajeValleP3: number;
  ofertas: OfertaElectricaComparada[];
  mejorOferta: OfertaElectricaComparada;
  cifras: CifraVerificada[];
}

export interface SimulacionFiscalEstado {
  rendimientoNetoTotal: number;
  baseLiquidableGeneral: number;
  cuotaIntegraEstimada: number;
  tipoMarginalPct: number;
  tipoMedioEfectivoPct: number;
  ahorroPotencialPlanPensionesEur: number;
  margenAdicionalPrevisionEur: number;
  cifras: CifraVerificada[];
}

export interface ArchivoWorkspaceInfo {
  rutaRelativa: string;
  tamanoBytes: number;
  modificadoEn: string;
  preview: string;
}

export interface ResultadoSandbox {
  exito: boolean;
  salidaConsola: string[];
  valorRetornado: unknown;
  cifrasRegistradas: CifraVerificada[];
  duracionMs: number;
  error?: string;
}

export interface BloqueBboxDocumento {
  id: string;
  etiqueta: string;
  pagina: number;
  bboxPct: [number, number, number, number];
  confianza: number;
  valorExtraido: string;
}

export interface ResultadoIngestaDocumento {
  documentoId: string;
  titulo: string;
  nombreArchivo: string;
  ambito: AmbitoDominio;
  motorLayout: string;
  resumenImpacto: string;
  markdownTabular: string;
  bloquesBbox: BloqueBboxDocumento[];
  cifrasExtraidas: CifraVerificada[];
  artefactoId: string;
  procesadoEn: string;
}

export interface BootstrapResponse {
  geminiDisponible: boolean;
  gemelo: GemeloDigital;
  bovedaSalud: BovedaSalud;
  saludAnalisis: ResumenAnaliticaSalud | null;
  agentes: FichaAgente[];
  skills: SkillDeclarativa[];
  artefactos: ArtefactoPizarra[];
  acciones: AccionPendiente[];
  correos: MensajeCorreo[];
  calendario: EventoCalendario[];
  misiones: MisionAutonoma[];
  memoria: EntradaMemoriaUnificada[];
  sesionesConsejo: SesionConsejo[];
  historialTurnos: RespuestaTurnoCerebro[];
  documentosIngeridos: ResultadoIngestaDocumento[];
  archivosWorkspace: ArchivoWorkspaceInfo[];
  simulacionLuz: SimulacionLuzEstado;
  simulacionFiscal: SimulacionFiscalEstado;
}

