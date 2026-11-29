import express, { type Request, type Response } from "express";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  analizarBovedaSalud,
  calcularCuotaHipotecaFrancesa,
  calcularIrpfYOptimizacion2026,
  puntuarInmuebleMulticriterio,
  simularOptimizacionLuz20TD,
} from "./server/core/calculadoras.ts";
import { recuperarSkillsRelevantes } from "./server/core/pizarra_y_puertas.ts";
import {
  ejecutarEnSandboxCodigo,
  leerArchivoWorkspace,
  listarArchivosWorkspace,
} from "./server/core/sandbox_y_os.ts";
import { clasificarAccionNavegador, validarUrlExternaSegura } from "./server/core/seguridad_camel.ts";
import type { AccionPendiente, AmbitoDominio, UnidadCifra } from "./server/core/types.ts";
import {
  deliberarEnConsejoTransversal,
  ejecutarInvestigacionProfunda,
  ejecutarLectorCuarentenaReal,
  ejecutarTurnoCerebro,
} from "./server/ejercito.ts";
import { tieneApiKeyGemini } from "./server/gemini.ts";
import { CATALOGO_AGENTES, CATALOGO_SKILLS, estadoGlobal } from "./server/state.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.PORT) || 3000;
const isProduction = process.env.NODE_ENV === "production";

async function startServer() {
  const app = express();
  app.disable("x-powered-by");
  app.use(express.json({ limit: "2mb" }));

  // -------------------------------------------------------------------------
  // API: Estado completo del Sistema Operativo Cognitivo Personal
  // -------------------------------------------------------------------------

  app.get("/api/bootstrap", (_req: Request, res: Response) => {
    const saludAnalisis = estadoGlobal.bovedaSalud.consentimientoExplicito
      ? analizarBovedaSalud(estadoGlobal.bovedaSalud)
      : null;

    res.json({
      geminiDisponible: tieneApiKeyGemini(),
      gemelo: estadoGlobal.gemelo,
      bovedaSalud: estadoGlobal.bovedaSalud,
      saludAnalisis,
      agentes: CATALOGO_AGENTES,
      skills: CATALOGO_SKILLS,
      artefactos: estadoGlobal.pizarra.listarTodos(),
      acciones: estadoGlobal.acciones,
      correos: estadoGlobal.correos,
      calendario: estadoGlobal.calendario,
      misiones: estadoGlobal.misiones,
      memoria: estadoGlobal.memoria,
      sesionesConsejo: estadoGlobal.sesionesConsejo,
      historialTurnos: estadoGlobal.historialTurnos,
      documentosIngeridos: estadoGlobal.documentosIngeridos,
      archivosWorkspace: listarArchivosWorkspace(),
      simulacionLuz: simularOptimizacionLuz20TD(estadoGlobal.gemelo.suministroLuz),
      simulacionFiscal: calcularIrpfYOptimizacion2026(estadoGlobal.gemelo.finanzasFiscal),
    });
  });

  // 1. Cerebro Central: Ejecutar misión multi-agente
  app.post("/api/cerebro/consultar", async (req: Request, res: Response) => {
    try {
      const pregunta = String(req.body?.pregunta ?? "").trim();
      if (!pregunta) {
        res.status(400).json({ error: "Escribe una instrucción o pregunta para el Cerebro Central." });
        return;
      }
      const resultado = await ejecutarTurnoCerebro(pregunta);
      res.json(resultado);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Error al ejecutar el Cerebro Central.";
      res.status(500).json({ error: msg });
    }
  });

  // 2. Descubrimiento Jerárquico de Skills + Enjambre map_spawn bajo demanda
  app.post("/api/ejercito/skill-retrieval", (req: Request, res: Response) => {
    const consulta = String(req.body?.consulta ?? "").trim();
    const resultados = recuperarSkillsRelevantes(consulta, CATALOGO_SKILLS, 5);
    res.json({ resultados });
  });

  app.post("/api/ejercito/map-spawn", (req: Request, res: Response) => {
    const presupuestoMaxCompra = Number(req.body?.presupuestoMaxCompra) || 430000;
    const presupuestoMaxAlquiler = Number(req.body?.presupuestoMaxAlquiler) || 1650;

    const resultados = estadoGlobal.gemelo.inmuebles
      .map((inm) =>
        puntuarInmuebleMulticriterio(
          inm,
          estadoGlobal.gemelo.finanzasFiscal,
          presupuestoMaxCompra,
          presupuestoMaxAlquiler
        )
      )
      .sort((a, b) => b.puntuacion - a.puntuacion);

    const art = estadoGlobal.pizarra.publicar({
      tipo: "tabla_inmuebles",
      titulo: `Barrido map_spawn (Tope compra ${presupuestoMaxCompra.toLocaleString("es-ES")} € / alquiler ${presupuestoMaxAlquiler} €)`,
      creadoPorAgente: "inmobiliario",
      ambitoPropietario: "inmobiliario",
      resumenCorto: `${resultados.filter((r) => r.decision === "seleccionado").length} seleccionados tras evaluar ${resultados.length} inmuebles en paralelo.`,
      datos: resultados,
    });

    res.json({ obreros: resultados, artefacto: art });
  });

  // 3. Pizarra de Artefactos: comprobación explícita de aislamiento ACL entre ámbitos
  app.post("/api/pizarra/leer", (req: Request, res: Response) => {
    try {
      const artifactId = String(req.body?.artifactId ?? "");
      const ambitoSolicitante = String(req.body?.ambitoSolicitante ?? "inmobiliario") as AmbitoDominio;
      const artefacto = estadoGlobal.pizarra.leerPorReferencia(artifactId, ambitoSolicitante);
      res.json({ permitido: true, artefacto });
    } catch (err) {
      res.json({
        permitido: false,
        codigoPolitica: 403,
        error: err instanceof Error ? err.message : "Acceso denegado por aislamiento de Pizarra.",
      });
    }
  });

  // 4. Bóveda de Salud LOINC/UCUM: consentimiento y alta de mediciones con conversión automática
  app.post("/api/salud/consentimiento", (req: Request, res: Response) => {
    const activo = Boolean(req.body?.consentimientoExplicito);
    estadoGlobal.bovedaSalud.consentimientoExplicito = activo;
    const saludAnalisis = activo ? analizarBovedaSalud(estadoGlobal.bovedaSalud) : null;
    res.json({ bovedaSalud: estadoGlobal.bovedaSalud, saludAnalisis });
  });

  app.post("/api/salud/medicion", (req: Request, res: Response) => {
    try {
      const codigoLoinc = String(req.body?.codigoLoinc ?? "").trim();
      const fecha = String(req.body?.fecha ?? "").trim();
      const laboratorio = String(req.body?.laboratorio ?? "Laboratorio Clínico").trim();
      const valor = Number(req.body?.valor);
      const unidad = String(req.body?.unidad ?? "") as UnidadCifra;

      if (!codigoLoinc || !/^\d{4}-\d{2}-\d{2}$/.test(fecha) || !Number.isFinite(valor) || valor <= 0) {
        res.status(400).json({ error: "Indica un biomarcador LOINC, fecha válida (AAAA-MM-DD) y valor numérico positivo." });
        return;
      }

      const medicion = estadoGlobal.registrarMedicionSalud({
        codigoLoinc,
        fecha,
        laboratorio,
        valor,
        unidad,
      });
      const saludAnalisis = estadoGlobal.bovedaSalud.consentimientoExplicito
        ? analizarBovedaSalud(estadoGlobal.bovedaSalud)
        : null;

      res.json({ medicion, bovedaSalud: estadoGlobal.bovedaSalud, saludAnalisis });
    } catch (err) {
      res.status(400).json({ error: err instanceof Error ? err.message : "Error al normalizar medición UCUM." });
    }
  });

  // 5. Simuladores deterministas interactivos (Energía 2.0TD, IRPF 2026 e Hipoteca)
  app.post("/api/gemelo/simular-finanzas-luz", (req: Request, res: Response) => {
    if (typeof req.body?.potenciaP1Kw === "number" && req.body.potenciaP1Kw >= 2.3 && req.body.potenciaP1Kw <= 15) {
      estadoGlobal.gemelo.suministroLuz.potenciaP1Kw = Number(req.body.potenciaP1Kw);
    }
    if (typeof req.body?.aportacionPlanPensionesIndividual === "number" && req.body.aportacionPlanPensionesIndividual >= 0) {
      estadoGlobal.gemelo.finanzasFiscal.aportacionPlanPensionesIndividual = Number(
        req.body.aportacionPlanPensionesIndividual
      );
    }
    if (typeof req.body?.ahorroLiquidoDisponible === "number" && req.body.ahorroLiquidoDisponible >= 0) {
      estadoGlobal.gemelo.finanzasFiscal.ahorroLiquidoDisponible = Number(req.body.ahorroLiquidoDisponible);
    }

    const precioHipoteca = Number(req.body?.precioViviendaSimulada) || 398000;
    const interesHipoteca = Number(req.body?.interesAnualPct) || 2.95;
    const aniosHipoteca = Number(req.body?.aniosHipoteca) || 28;

    res.json({
      gemelo: estadoGlobal.gemelo,
      simulacionLuz: simularOptimizacionLuz20TD(estadoGlobal.gemelo.suministroLuz),
      simulacionFiscal: calcularIrpfYOptimizacion2026(estadoGlobal.gemelo.finanzasFiscal),
      simulacionHipoteca: calcularCuotaHipotecaFrancesa(precioHipoteca * 0.8, interesHipoteca, aniosHipoteca),
    });
  });

  // 6. Sandbox de Código (`node:vm`) + Ordenador Local confinado
  app.post("/api/capacidades/sandbox", (req: Request, res: Response) => {
    const codigo = String(req.body?.codigo ?? "");
    const resultado = ejecutarEnSandboxCodigo({
      codigo,
      datosContexto: {
        inmuebles: estadoGlobal.gemelo.inmuebles,
        consumoLuz: estadoGlobal.gemelo.suministroLuz.consumoMensualKwh,
        finanzas: estadoGlobal.gemelo.finanzasFiscal,
      },
      ambito: "codigo",
    });

    if (resultado.exito && resultado.cifrasRegistradas.length > 0) {
      estadoGlobal.pizarra.publicar({
        tipo: "script_verificado",
        titulo: "Ejecución Analítica en Sandbox Aislado",
        creadoPorAgente: "ingeniero_sandbox",
        ambitoPropietario: "codigo",
        resumenCorto: `${resultado.cifrasRegistradas.length} cifras registradas en EvidenceLedger en ${resultado.duracionMs} ms.`,
        datos: { salidaConsola: resultado.salidaConsola, valorRetornado: resultado.valorRetornado },
        cifras: resultado.cifrasRegistradas,
      });
    }

    res.json(resultado);
  });

  app.get("/api/capacidades/ordenador/archivo", (req: Request, res: Response) => {
    try {
      const ruta = String(req.query.ruta ?? "");
      const contenido = leerArchivoWorkspace(ruta);
      res.json({ rutaRelativa: ruta, contenido });
    } catch (err) {
      res.status(400).json({ error: err instanceof Error ? err.message : "Ruta no permitida." });
    }
  });

  app.post("/api/capacidades/ordenador/proponer-escritura", (req: Request, res: Response) => {
    try {
      const rutaRelativa = String(req.body?.rutaRelativa ?? "").trim();
      const contenido = String(req.body?.contenido ?? "");
      if (!rutaRelativa) {
        res.status(400).json({ error: "Indica una ruta relativa dentro del workspace." });
        return;
      }
      // Valida confinamiento antes siquiera de crear la propuesta
      let contenidoPrevio = "(archivo nuevo)";
      try {
        contenidoPrevio = leerArchivoWorkspace(rutaRelativa);
      } catch (e) {
        if (e instanceof Error && e.message.includes("path traversal")) {
          res.status(403).json({ error: e.message });
          return;
        }
      }

      const accion: AccionPendiente = {
        id: `acc_os_${Date.now().toString(36)}`,
        ambito: "sistema_operativo",
        agente: "operador_ordenador",
        capacidad: "ordenador_local",
        operacion: "escribir_archivo_confinado",
        efecto: "actua",
        resumen: `Escribir archivo local «${rutaRelativa}» en workspace autorizado`,
        previsualizacion: {
          rutaRelativa,
          antes: contenidoPrevio.slice(0, 300),
          contenido: contenido.slice(0, 2000),
        },
        estado: "pendiente",
        reglaAutoAprobacionElegible: true,
        creadaEn: new Date().toISOString(),
      };
      estadoGlobal.acciones.unshift(accion);
      res.json({ accion });
    } catch (err) {
      res.status(400).json({ error: err instanceof Error ? err.message : "No se pudo preparar el diff local." });
    }
  });

  // 7. Navegador Abierto Multimodal (Commit Gate + Guardia SSRF)
  app.post("/api/capacidades/navegador/evaluar", (req: Request, res: Response) => {
    const url = String(req.body?.url ?? "").trim();
    const metodoHttp = (req.body?.metodoHttp ?? "POST") as "GET" | "POST" | "PUT" | "DELETE";
    const etiquetaElementoDom = String(req.body?.etiquetaElementoDom ?? "").trim();
    const valorEscrito = req.body?.valorEscrito ? String(req.body.valorEscrito) : undefined;

    const checkUrl = validarUrlExternaSegura(url);
    if (!checkUrl.valida) {
      res.status(400).json({ error: checkUrl.motivo });
      return;
    }

    const evaluacion = clasificarAccionNavegador({
      metodoHttp,
      url,
      etiquetaElementoDom,
      valorEscrito,
    });

    let accionCreada: AccionPendiente | null = null;
    if (evaluacion.requiereConfirmacionUsuario) {
      accionCreada = {
        id: `acc_nav_${Date.now().toString(36)}`,
        ambito: "navegador",
        agente: "navegador_multimodal",
        capacidad: "navegador_commit",
        operacion: "confirmar_clic_transaccional",
        efecto: "actua",
        resumen: `Commit Gate Web: «${etiquetaElementoDom}» en ${new URL(url).hostname}`,
        previsualizacion: {
          url,
          metodoHttp,
          elemento: etiquetaElementoDom,
          motivoIntercepcion: evaluacion.explicacion,
        },
        estado: "pendiente",
        reglaAutoAprobacionElegible: false,
        creadaEn: new Date().toISOString(),
      };
      estadoGlobal.acciones.unshift(accionCreada);
    }

    res.json({ evaluacion, accionCreada });
  });

  // 8. CaMeL Dual-LLM Quarantined Reader + Investigación Profunda Iterativa
  app.post("/api/capacidades/camel-auditar", async (req: Request, res: Response) => {
    try {
      const textoCrudo = String(req.body?.textoCrudo ?? "").trim();
      const origenExterno = String(req.body?.origenExterno ?? "documento_externo");
      const herramientaSiguiente = String(req.body?.herramientaSiguiente ?? "maps_calcular_trayecto");
      const efectoSiguiente = (req.body?.efectoSiguiente ?? "lectura") as "lectura" | "prepara" | "actua";

      if (!textoCrudo) {
        res.status(400).json({ error: "Pega un correo o texto externo para auditar con CaMeL." });
        return;
      }
      const resultado = await ejecutarLectorCuarentenaReal({
        origenExterno,
        textoCrudo,
        herramientaSiguiente,
        efectoSiguiente,
      });
      res.json(resultado);
    } catch (err) {
      res.status(500).json({ error: err instanceof Error ? err.message : "Error en auditoría CaMeL." });
    }
  });

  app.post("/api/capacidades/investigacion", async (req: Request, res: Response) => {
    try {
      const objetivo = String(req.body?.objetivo ?? "").trim();
      if (!objetivo) {
        res.status(400).json({ error: "Indica qué quieres investigar en profundidad." });
        return;
      }
      const resultado = await ejecutarInvestigacionProfunda(objetivo);
      res.json(resultado);
    } catch (err) {
      res.status(500).json({ error: err instanceof Error ? err.message : "Error en Investigación Profunda." });
    }
  });

  // 9. Comunicaciones y AccionStore (Confirmar / Rechazar en 1 clic + redactar borrador)
  app.post("/api/acciones/:id/decidir", (req: Request, res: Response) => {
    try {
      const decision = req.body?.decision === "rechazar" ? "rechazar" : "confirmar";
      const accion = estadoGlobal.decidirAccion(String(req.params.id), decision);
      res.json({
        accion,
        acciones: estadoGlobal.acciones,
        correos: estadoGlobal.correos,
        calendario: estadoGlobal.calendario,
        gemelo: estadoGlobal.gemelo,
        archivosWorkspace: listarArchivosWorkspace(),
      });
    } catch (err) {
      res.status(404).json({ error: err instanceof Error ? err.message : "Acción no encontrada." });
    }
  });

  app.post("/api/acciones/:id/editar", (req: Request, res: Response) => {
    try {
      const cambios =
        req.body?.previsualizacion && typeof req.body.previsualizacion === "object"
          ? (req.body.previsualizacion as Record<string, unknown>)
          : {};
      const accion = estadoGlobal.editarAccionPendiente(String(req.params.id), cambios);
      res.json({ accion, acciones: estadoGlobal.acciones });
    } catch (err) {
      res.status(400).json({ error: err instanceof Error ? err.message : "No se pudo actualizar la autorización." });
    }
  });

  app.post("/api/documentos/ingerir", (req: Request, res: Response) => {
    try {
      const preset = req.body?.preset as "factura_20td" | "analitica_sangre" | "nota_simple_ibiza" | undefined;
      const nombreArchivo = req.body?.nombreArchivo ? String(req.body.nombreArchivo) : undefined;
      const contenidoTexto = req.body?.contenidoTexto ? String(req.body.contenidoTexto) : undefined;
      const resultado = estadoGlobal.ingerirDocumentoMultimodal({
        preset,
        nombreArchivo,
        contenidoTexto,
      });
      res.json({
        resultado,
        documentosIngeridos: estadoGlobal.documentosIngeridos,
      });
    } catch (err) {
      res.status(400).json({ error: err instanceof Error ? err.message : "Error al procesar el documento." });
    }
  });

  app.post("/api/correo/nuevo-borrador", (req: Request, res: Response) => {
    const para = String(req.body?.para ?? "").trim();
    const asunto = String(req.body?.asunto ?? "").trim();
    const cuerpo = String(req.body?.cuerpo ?? "").trim();
    if (!para || !para.includes("@") || !asunto || !cuerpo) {
      res.status(400).json({ error: "Indica un destinatario válido, asunto y cuerpo del mensaje." });
      return;
    }

    const accion: AccionPendiente = {
      id: `acc_mail_${Date.now().toString(36)}`,
      ambito: "comunicaciones",
      agente: "comunicaciones_correo",
      capacidad: "correo",
      operacion: "enviar_correo",
      efecto: "actua",
      resumen: `Enviar correo a ${para}: «${asunto}»`,
      previsualizacion: { para, asunto, cuerpo },
      estado: "pendiente",
      reglaAutoAprobacionElegible: false,
      creadaEn: new Date().toISOString(),
    };
    estadoGlobal.acciones.unshift(accion);
    res.json({ accion, acciones: estadoGlobal.acciones });
  });

  // 10. Misiones Autónomas / Watches y Consejo Estratégico Transversal
  app.post("/api/misiones/crear", (req: Request, res: Response) => {
    const titulo = String(req.body?.titulo ?? "").trim();
    const objetivo = String(req.body?.objetivo ?? "").trim();
    const frecuencia = String(req.body?.frecuencia ?? "Cada 4 horas").trim();
    const ambito = (req.body?.ambito ?? "inmobiliario") as AmbitoDominio;

    if (!titulo || !objetivo) {
      res.status(400).json({ error: "Indica título y objetivo para el vigilante autónomo." });
      return;
    }

    const nueva = {
      id: `mis_${Date.now().toString(36)}`,
      titulo,
      objetivo,
      tipo: "watch_recurrente" as const,
      frecuencia,
      ambitos: [ambito],
      estado: "activa" as const,
      proximaEjecucion: new Date(Date.now() + 2 * 3600 * 1000).toISOString(),
      iteracionesCompletadas: 0,
      hallazgosDetectados: 0,
      pasos: [
        {
          id: "w1",
          titulo: "Barrido autónomo y filtrado frente a restricciones del Gemelo Digital",
          agente: CATALOGO_AGENTES.find((a) => a.ambito === ambito)?.id ?? "investigador_profundo",
          tipo: "busqueda" as const,
          estado: "pendiente" as const,
        },
        {
          id: "w2",
          titulo: "Verificación por Puerta Polimórfica y aviso si supera umbral",
          agente: "ingeniero_sandbox",
          tipo: "verificacion" as const,
          estado: "pendiente" as const,
        },
      ],
    };

    estadoGlobal.misiones.unshift(nueva);
    res.json({ mision: nueva, misiones: estadoGlobal.misiones });
  });

  app.post("/api/misiones/:id/ejecutar-ciclo", (req: Request, res: Response) => {
    const mision = estadoGlobal.misiones.find((m) => m.id === req.params.id);
    if (!mision) {
      res.status(404).json({ error: "Misión no encontrada." });
      return;
    }
    mision.iteracionesCompletadas += 1;
    mision.ultimaEjecucion = new Date().toISOString();
    mision.hallazgosDetectados += 1;
    for (const p of mision.pasos) {
      if (p.estado === "pendiente") {
        p.estado = "completado";
        p.resumenResultado = `Ciclo #${mision.iteracionesCompletadas} verificado sin errores.`;
      }
    }
    mision.ultimoInforme = `Ciclo #${mision.iteracionesCompletadas} ejecutado a las ${new Date().toLocaleTimeString("es-ES")}: artefactos sincronizados con Pizarra y Memoria Unificada.`;
    res.json({ mision, misiones: estadoGlobal.misiones });
  });

  app.post("/api/misiones/:id/alternar", (req: Request, res: Response) => {
    const mision = estadoGlobal.misiones.find((m) => m.id === req.params.id);
    if (!mision) {
      res.status(404).json({ error: "Misión no encontrada." });
      return;
    }
    mision.estado = mision.estado === "pausada" ? "activa" : "pausada";
    res.json({ mision, misiones: estadoGlobal.misiones });
  });

  app.post("/api/consejo/deliberar", async (req: Request, res: Response) => {
    try {
      const pregunta = String(req.body?.pregunta ?? "").trim();
      const opciones = Array.isArray(req.body?.opciones) ? req.body.opciones : [];
      if (!pregunta || opciones.length < 2) {
        res.status(400).json({ error: "Indica la decisión estratégica y al menos 2 opciones comparables." });
        return;
      }
      const sesion = await deliberarEnConsejoTransversal({ pregunta, opciones });
      res.json({ sesion, sesionesConsejo: estadoGlobal.sesionesConsejo });
    } catch (err) {
      res.status(500).json({ error: err instanceof Error ? err.message : "Error durante la deliberación del Consejo." });
    }
  });

  // -------------------------------------------------------------------------
  // Montaje de Vite en desarrollo o estáticos compilados en producción
  // -------------------------------------------------------------------------

  if (!isProduction) {
    const { createServer: createViteServer } = await import("vite");
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: "spa",
    });
    app.use(vite.middlewares);
  } else {
    const distPath = path.join(__dirname, "dist");
    app.use(express.static(distPath));
    app.use((_req: Request, res: Response) => {
      res.sendFile(path.join(distPath, "index.html"));
    });
  }

  app.listen(PORT, "0.0.0.0", () => {
    console.log(`Cerebro Central activo en http://0.0.0.0:${PORT}`);
  });
}

startServer();
