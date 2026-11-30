export interface Citation {
  fragment_id: string;
  title: string;
  locator: string;
  authority: string;
  source_type: string;
  binding: boolean;
  snippet: string;
  vigencia: string;
  contextual_header?: string;
  url?: string;
}

export interface ProvenanceNode {
  id_cifra: string;
  token: string;
  concepto: string;
  valor: string;
  literal: string;
  unidad: "EUR" | "%" | "EUR/mes" | "meses";
  formula: string;
  casilla_aeat: string | null;
  articulo_boe: string;
  boe_id: string;
  herramienta: string;
  entradas: Record<string, string>;
  depende_de: string[];
}

export interface CryptographicSeal {
  algoritmo: "Ed25519+SHA-256";
  payload_sha256: string;
  firma_ed25519_base64: string;
  clave_publica_spki_pem: string;
  sellado_utc: string;
}

export interface AnclajeVisualPDF {
  pagina: number;
  bbox: [number, number, number, number];
  texto_anclado: string;
}

export interface ClaimCheck {
  text: string;
  fragment_ids: string[];
  verdict: string;
  reason: string;
}

export interface Fact {
  fact_id: string;
  name: string;
  value: string | number | boolean;
  value_type: "string" | "number" | "boolean";
  source: string;
  confidence: number;
  updated_at: string;
  ejercicio?: string | null;
  anclaje_pdf?: AnclajeVisualPDF;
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

export interface PrecipicioFiscal {
  id: string;
  norma: string;
  boe_id: string;
  magnitud_vigilada: string;
  valor_actual: string;
  umbral_exacto: string;
  distancia_euros: string;
  perdida_instantanea_euros: string;
  tipo_marginal_efectivo_pct: string;
  estado: "a_salvo_cerca" | "en_zona_peligro" | "cruzado_recuperable";
  accion_correctora: string;
}

export interface CertificadoOptimalidadGlobal {
  motor_formal: "MILP_PWL_BranchAndBound";
  optimo_global_garantizado: boolean;
  gap_optimalidad_euros: string;
  nodos_explorados: number;
  puntos_ruptura_evaluados?: number;
  restricciones_activas?: string[];
  enunciado_formal?: string;
  sello_criptografico: CryptographicSeal;
}

export interface PalancaOptimaSMT {
  id: string;
  titulo: string;
  importe_comprometido: string;
  ahorro_fiscal_marginal: string;
  ahorro_aislado: string;
  naturaleza: "ahorro_definitivo" | "diferimiento" | "deduccion_cuota";
  referencia: string;
  boe_id: string;
  explicacion: string;
}

export interface ResultadoSolverHogarSMT {
  ejercicio: number;
  comunidad_autonoma: string;
  modalidad_optima: "individual" | "conjunta";
  cuota_liquida_base: string;
  cuota_liquida_optima: string;
  ahorro_fiscal_total: string;
  interaccion_no_lineal_palancas: string;
  tipo_marginal_combinado: string;
  asignacion_optima: {
    plan_pensiones_individual: string;
    plan_pensiones_empleo: string;
    amortizacion_hipoteca_pre2013: string;
    donativo_ley49: string;
    compensacion_perdidas_art49: string;
  };
  palancas: PalancaOptimaSMT[];
  precipicios_fiscales: PrecipicioFiscal[];
  certificado_optimalidad: CertificadoOptimalidadGlobal;
  provenance: Record<string, ProvenanceNode>;
}

export interface BitemporalLegalNode {
  node_id: string;
  fragment_id: string;
  boe_id: string;
  title: string;
  locator: string;
  authority: string;
  organo: string;
  source_type: string;
  binding: boolean;
  hecho_desde: string;
  hecho_hasta: string | null;
  publicado_el: string;
  anulado_desde: string | null;
  ambito: string;
  contextual_header: string;
  snippet: string;
  url?: string;
}

export interface ResultadoGrafoBitemporal {
  fecha_hecho_imponible: string;
  fecha_conocimiento: string;
  nodos_vigentes: BitemporalLegalNode[];
  nodos_historicos_descartados: Array<{
    node_id: string;
    title: string;
    locator: string;
    motivo_exclusion: string;
  }>;
  aristas_aplicadas: Array<{
    edge_id: string;
    origen_id: string;
    destino_id: string;
    relacion: string;
    fecha_efecto: string;
    resumen: string;
  }>;
  alertas_doctrinales: Array<{
    nodo_criterio_id: string;
    sentencia_id: string;
    organo_emisor: string;
    fecha_sentencia: string;
    resumen: string;
  }>;
}

export interface ResultadoIngestaZeroTrust {
  tipo_documento: "factura_luz_cnmc_qr" | "nomina" | "certificado_retenciones_aeat" | "fein_hipotecaria";
  cuadre_algebraico_exacto: boolean;
  confianza_asignada: number;
  invariantes: Array<{
    id: string;
    formula: string;
    esperado: string;
    observado: string;
    descuadre_euros: string;
    superado: boolean;
  }>;
  hechos_extraidos: Array<{
    clave_hecho: string;
    etiqueta: string;
    valor: string | number | boolean;
    confianza: number;
    estado: "promocionado_gemelo" | "cuarentena_descuadre";
    anclaje_pdf: AnclajeVisualPDF;
  }>;
  diagnostico_tarifario_o_contable: string[];
}

export interface DictamenAdversarialPortadorDePrueba {
  dilema: string;
  consenso_verificado: "unanime_verificado" | "mayoria_con_salvedad_inspector" | "rechazado_por_juez";
  recomendacion_ejecutiva: string;
  condicion_invalidez: string;
  alegaciones_auditadas: Array<{
    id: string;
    rol: "proponente" | "inspector_hacienda" | "liquidez_prudencia";
    titulo_postura: string;
    argumento_original: string;
    argumento_resuelto: string;
    riesgo_fiscal_o_sancion: string;
    estado_juez: "aceptada_con_prueba" | "podada_sin_soporte";
    motivo_juez: string;
    tokens_cifra_verificados: string[];
    citas_bitemporales_verificadas: string[];
  }>;
  total_aceptadas: number;
  total_podadas: number;
  nodos_normativos: BitemporalLegalNode[];
  provenance: Record<string, ProvenanceNode>;
  sello_juez_simbolico: CryptographicSeal;
}

export interface PaqueteDryRunSoberano {
  id_tramite: string;
  modelo: "100" | "130" | "303" | "redsara";
  ejercicio: number;
  nif_titular: string;
  resultado_borrador_aeat: string;
  resultado_cerebro: string;
  ahorro_neto_detectado: string;
  diferencias_casillas: Array<{
    casilla: string;
    concepto: string;
    borrador_aeat: string;
    calculo_cerebro: string;
    delta_euros: string;
    impacto_para_contribuyente: "favorable" | "neutro" | "prudencia";
    causa_detectada: string;
    referencia_boe: string;
  }>;
  nombre_fichero_oficial: string;
  contenido_fichero_boe: string;
  sello_criptografico: CryptographicSeal;
  firma_verificada: boolean;
  estado_commit_gate: "pendiente_aprobacion_humana";
}

export interface InformeSuiteInspector320 {
  ejecutado_utc: string;
  duracion_ms: number;
  total_casos: number;
  casos_superados: number;
  metricas_globales: {
    exactitud_aritmetica_centimo_pct: number;
    recall_at_5_bitemporal_pct: number;
    tasa_alucinacion_citas_pct: number;
    deteccion_trampas_fiscales_pct: number;
  };
  desglose_categorias: Array<{
    categoria: string;
    etiqueta: string;
    casos: number;
    exactos_centimo: number;
    exactitud_pct: number;
    recall_bitemporal_pct: number;
    trampas_detectadas_pct: number;
  }>;
  muestra_casos_auditados: Array<{
    id: string;
    categoria: string;
    etiqueta_categoria: string;
    enunciado: string;
    fecha_hecho_imponible: string;
    cifra_esperada_eur: string;
    cifra_calculada_motor_eur: string;
    exacto_al_centimo: boolean;
    precepto_clave: string;
    boe_id_esperado: string;
    recall_bitemporal_ok: boolean;
    alucinacion_cita: boolean;
    contiene_trampa_fiscal: boolean;
    trampa_detectada: boolean;
  }>;
}

export interface Obligation {
  obligation_id: string;
  title: string;
  description: string;
  risk_level: "low" | "medium" | "high";
  confidence: number;
  evidence_refs: Array<{ title: string; locator: string }>;
  due_date: string | null;
  due_date_note: string | null;
}

export interface PendingAction {
  id: string;
  case_id: string;
  modulo: string;
  herramienta: string;
  argumentos: Record<string, unknown>;
  resumen: string;
  estado: "pendiente" | "confirmada" | "rechazada";
  created_at: string;
  dry_run_id?: string;
  sello_criptografico?: CryptographicSeal;
}

export interface NotificationItem {
  id: string;
  case_id: string;
  kind: string;
  modulo: string;
  title: string;
  body: string;
  severity: "urgente" | "aviso" | "info";
  actions: string[];
  sources: string[];
  amount: string | null;
  due_date: string | null;
  created_at: string;
  read_at: string | null;
}

export interface ModuloInfo {
  clave: string;
  nombre: string;
  descripcion: string;
  activo: boolean;
  obligatorio: boolean;
  elegido: boolean;
  herramientas: Array<{ nombre: string; efecto: string; descripcion: string }>;
  fuentes: Array<{ identificador: string; descripcion: string; url: string }>;
}

export interface ChatTurn {
  id: string;
  question: string;
  answer: string;
  streaming?: boolean;
  statusText?: string;
  error?: string;
  mode?: string;
  citations: Citation[];
  claims: ClaimCheck[];
  obligations: Obligation[];
  provenance?: Record<string, ProvenanceNode>;
  toolTrace?: Array<{ step: number; tool: string; summary: string }>;
}

export interface ConversationThread {
  id: string;
  title: string;
  updatedAt: string;
  turns: ChatTurn[];
}

export type ActiveDrawer =
  | null
  | "avisos"
  | "modulos"
  | "simulador"
  | "autonomos"
  | "optimizador"
  | "planificar"
  | "hipoteca"
  | "consejo"
  | "expediente"
  | "privacidad"
  | "auditoria_sota";
