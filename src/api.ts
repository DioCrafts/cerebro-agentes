import type {
  AccionPendiente,
  AmbitoDominio,
  ArchivoWorkspaceInfo,
  ArtefactoPizarra,
  BootstrapResponse,
  BovedaSalud,
  EventoCalendario,
  ExtraccionCuarentenaCaMeL,
  GemeloDigital,
  MedicionBiomarcador,
  MensajeCorreo,
  MisionAutonoma,
  OpcionConsejo,
  RespuestaTurnoCerebro,
  ResultadoIngestaDocumento,
  ResultadoObreroEfimero,
  ResultadoSandbox,
  ResumenAnaliticaSalud,
  SesionConsejo,
  SimulacionFiscalEstado,
  SimulacionLuzEstado,
  SkillDeclarativa,
  UnidadCifra,
} from "./types";

async function peticionJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const mensaje =
      typeof data?.error === "string" && data.error.trim().length > 0
        ? data.error
        : `Error HTTP ${res.status}`;
    throw new Error(mensaje);
  }
  return data as T;
}

export const api = {
  cargarBootstrap: () => peticionJson<BootstrapResponse>("/api/bootstrap"),

  consultarCerebro: (pregunta: string) =>
    peticionJson<RespuestaTurnoCerebro>("/api/cerebro/consultar", {
      method: "POST",
      body: JSON.stringify({ pregunta }),
    }),

  buscarSkills: (consulta: string) =>
    peticionJson<{ resultados: Array<{ skill: SkillDeclarativa; score: number }> }>(
      "/api/ejercito/skill-retrieval",
      {
        method: "POST",
        body: JSON.stringify({ consulta }),
      }
    ),

  ejecutarMapSpawn: (presupuestoMaxCompra: number, presupuestoMaxAlquiler: number) =>
    peticionJson<{ obreros: ResultadoObreroEfimero[]; artefacto: ArtefactoPizarra }>(
      "/api/ejercito/map-spawn",
      {
        method: "POST",
        body: JSON.stringify({ presupuestoMaxCompra, presupuestoMaxAlquiler }),
      }
    ),

  leerArtefactoPizarra: async (
    artifactId: string,
    ambitoSolicitante: AmbitoDominio
  ): Promise<{ permitido: boolean; artefacto?: ArtefactoPizarra; error?: string }> => {
    const res = await fetch("/api/pizarra/leer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ artifactId, ambitoSolicitante }),
    });
    return res.json();
  },

  cambiarConsentimientoSalud: (consentimientoExplicito: boolean) =>
    peticionJson<{ bovedaSalud: BovedaSalud; saludAnalisis: ResumenAnaliticaSalud | null }>(
      "/api/salud/consentimiento",
      {
        method: "POST",
        body: JSON.stringify({ consentimientoExplicito }),
      }
    ),

  registrarMedicionSalud: (payload: {
    codigoLoinc: string;
    fecha: string;
    laboratorio: string;
    valor: number;
    unidad: UnidadCifra;
  }) =>
    peticionJson<{
      medicion: MedicionBiomarcador;
      bovedaSalud: BovedaSalud;
      saludAnalisis: ResumenAnaliticaSalud | null;
    }>("/api/salud/medicion", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  simularFinanzasYLuz: (payload: {
    potenciaP1Kw: number;
    aportacionPlanPensionesIndividual: number;
    ahorroLiquidoDisponible: number;
    precioViviendaSimulada: number;
    interesAnualPct: number;
    aniosHipoteca: number;
  }) =>
    peticionJson<{
      gemelo: GemeloDigital;
      simulacionLuz: SimulacionLuzEstado;
      simulacionFiscal: SimulacionFiscalEstado;
      simulacionHipoteca: { cuotaMensualEur: number; interesesTotalesEur: number };
    }>("/api/gemelo/simular-finanzas-luz", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  ejecutarSandbox: (codigo: string) =>
    peticionJson<ResultadoSandbox>("/api/capacidades/sandbox", {
      method: "POST",
      body: JSON.stringify({ codigo }),
    }),

  leerArchivoLocal: (ruta: string) =>
    peticionJson<{ rutaRelativa: string; contenido: string }>(
      `/api/capacidades/ordenador/archivo?ruta=${encodeURIComponent(ruta)}`
    ),

  proponerEscrituraLocal: (rutaRelativa: string, contenido: string) =>
    peticionJson<{ accion: AccionPendiente }>("/api/capacidades/ordenador/proponer-escritura", {
      method: "POST",
      body: JSON.stringify({ rutaRelativa, contenido }),
    }),

  evaluarAccionNavegador: (payload: {
    url: string;
    metodoHttp: "GET" | "POST" | "PUT" | "DELETE";
    etiquetaElementoDom: string;
    valorEscrito?: string;
  }) =>
    peticionJson<{
      evaluacion: {
        permitidaSinConfirmacion: boolean;
        requiereConfirmacionUsuario: boolean;
        categoria: string;
        explicacion: string;
      };
      accionCreada: AccionPendiente | null;
    }>("/api/capacidades/navegador/evaluar", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  auditarCaMeL: (payload: {
    textoCrudo: string;
    origenExterno: string;
    herramientaSiguiente: string;
    efectoSiguiente: "lectura" | "prepara" | "actua";
  }) =>
    peticionJson<ExtraccionCuarentenaCaMeL>("/api/capacidades/camel-auditar", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  ejecutarInvestigacionProfunda: (objetivo: string) =>
    peticionJson<{
      objetivo: string;
      contextoPrivadoAplicado: string[];
      consultasPublicasAnonimizadas: string[];
      lagunasDetectadasRonda1: string;
      informeFinalMarkdown: string;
      fuentesWeb: Array<{ titulo: string; url: string }>;
      artefactoId: string;
    }>("/api/capacidades/investigacion", {
      method: "POST",
      body: JSON.stringify({ objetivo }),
    }),

  decidirAccion: (id: string, decision: "confirmar" | "rechazar") =>
    peticionJson<{
      accion: AccionPendiente;
      acciones: AccionPendiente[];
      correos: MensajeCorreo[];
      calendario: EventoCalendario[];
      gemelo: GemeloDigital;
      archivosWorkspace: ArchivoWorkspaceInfo[];
    }>(`/api/acciones/${encodeURIComponent(id)}/decidir`, {
      method: "POST",
      body: JSON.stringify({ decision }),
    }),

  editarAccion: (id: string, previsualizacion: Record<string, unknown>) =>
    peticionJson<{ accion: AccionPendiente; acciones: AccionPendiente[] }>(
      `/api/acciones/${encodeURIComponent(id)}/editar`,
      {
        method: "POST",
        body: JSON.stringify({ previsualizacion }),
      }
    ),

  ingerirDocumento: (payload: {
    preset?: "factura_20td" | "analitica_sangre" | "nota_simple_ibiza";
    nombreArchivo?: string;
    contenidoTexto?: string;
  }) =>
    peticionJson<{
      resultado: ResultadoIngestaDocumento;
      documentosIngeridos: ResultadoIngestaDocumento[];
    }>("/api/documentos/ingerir", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  crearBorradorCorreo: (para: string, asunto: string, cuerpo: string) =>
    peticionJson<{ accion: AccionPendiente; acciones: AccionPendiente[] }>(
      "/api/correo/nuevo-borrador",
      {
        method: "POST",
        body: JSON.stringify({ para, asunto, cuerpo }),
      }
    ),

  crearMision: (payload: {
    titulo: string;
    objetivo: string;
    frecuencia: string;
    ambito: AmbitoDominio;
  }) =>
    peticionJson<{ mision: MisionAutonoma; misiones: MisionAutonoma[] }>("/api/misiones/crear", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  ejecutarCicloMision: (id: string) =>
    peticionJson<{ mision: MisionAutonoma; misiones: MisionAutonoma[] }>(
      `/api/misiones/${encodeURIComponent(id)}/ejecutar-ciclo`,
      { method: "POST" }
    ),

  alternarEstadoMision: (id: string) =>
    peticionJson<{ mision: MisionAutonoma; misiones: MisionAutonoma[] }>(
      `/api/misiones/${encodeURIComponent(id)}/alternar`,
      { method: "POST" }
    ),

  deliberarConsejo: (pregunta: string, opciones: OpcionConsejo[]) =>
    peticionJson<{ sesion: SesionConsejo; sesionesConsejo: SesionConsejo[] }>(
      "/api/consejo/deliberar",
      {
        method: "POST",
        body: JSON.stringify({ pregunta, opciones }),
      }
    ),
};
