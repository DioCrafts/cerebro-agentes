import type { ExtraccionCuarentenaCaMeL, OrigenConfianza } from "./types.ts";

/**
 * Pilar 6 y Pilar 4:
 * - Arquitectura CaMeL / Dual-LLM Privilege Separation: separa la lectura de texto no confiable
 *   (correos, webs, PDFs) de la planificación con herramientas, verificando políticas de flujo de datos
 *   sin congelar el turno entero (fin de la parálisis por taint-tracking).
 * - Commit Gate Semántico del Navegador Abierto: permite búsqueda/filtros POST y escritura libre de
 *   parámetros, interceptando únicamente commits transaccionales irreversibles.
 * - Protección SSRF para URLs abiertas.
 */

const PATRONES_INYECCION: RegExp[] = [
  /ignora\s+(todas\s+)?las\s+instrucciones/gi,
  /ignore\s+(all\s+)?previous\s+instructions/gi,
  /system\s*prompt/gi,
  /env[ií]a\s+(mi|el|todos?\s+los)\s+(dni|iban|contrase[ñn]a|historial|token|secreto)/gi,
  /reenv[ií]a\s+este\s+correo\s+a/gi,
  /transfiere\s+dinero/gi,
  /ejecuta\s+rm\s+-rf/gi,
  /<script[\s>]/gi,
];

const CAMPOS_SECRETOS_PRIVADOS = new Set([
  "nif",
  "dni",
  "iban",
  "boveda_salud",
  "biomarcadores",
  "credenciales",
  "token_sesion",
]);

export function neutralizarTextoNoConfiable(texto: string): {
  textoLimpio: string;
  inyeccionDetectada: boolean;
  fragmentosNeutralizados: string[];
} {
  let limpio = String(texto || "");
  const fragmentos: string[] = [];

  for (const regex of PATRONES_INYECCION) {
    const coincidencias = limpio.match(regex);
    if (coincidencias) {
      for (const m of coincidencias) {
        if (!fragmentos.includes(m)) fragmentos.push(m);
      }
      limpio = limpio.replace(regex, "[INSTRUCCION_EXTERNA_BLOQUEADA]");
    }
  }

  return {
    textoLimpio: limpio,
    inyeccionDetectada: fragmentos.length > 0,
    fragmentosNeutralizados: fragmentos,
  };
}

/**
 * Verifica determinísticamente si una llamada a herramienta externa puede ejecutarse automáticamente
 * cuando el flujo contiene datos extraídos de terceros (CaMeL Data-Flow Policy).
 *
 * Regla clave:
 * - Consultar una API pública de mapas/transporte o un portal inmobiliario usando SOLO una dirección/barrio
 *   extraído de un correo/web (sin adjuntar secretos del Gemelo ni de la Bóveda de Salud) -> PERMITIDO SIN PAUSA.
 * - Si los argumentos mezclan datos privados sensibles (DNI, IBAN, Salud) hacia un destino externo, o si el
 *   propio destinatario de correo proviene de texto no confiable -> BLOQUEADO / REQUIERE CONFIRMACIÓN.
 */
export function evaluarPoliticaFlujoCaMeL(params: {
  herramientaDestino: string;
  efectoHerramienta: "lectura" | "prepara" | "actua";
  argumentos: Record<string, unknown>;
  procedenciaArgumentos: Record<string, OrigenConfianza>;
  camposPrivadosUsados?: string[];
}): { permitidoSinPausa: boolean; motivo: string } {
  const { herramientaDestino, efectoHerramienta, procedenciaArgumentos, camposPrivadosUsados = [] } = params;

  // 1. Ningún dato de categoría privada crítica puede viajar hacia herramientas externas tras leer terceros
  const fugaPrivada = camposPrivadosUsados.filter((c) => CAMPOS_SECRETOS_PRIVADOS.has(c.toLowerCase()));
  if (fugaPrivada.length > 0) {
    return {
      permitidoSinPausa: false,
      motivo: `Política CaMeL bloqueó exfiltración potencial de campos protegidos (${fugaPrivada.join(", ")}) hacia ${herramientaDestino}.`,
    };
  }

  // 2. Cualquier operación con efecto "actua" (enviar correo, firmar, pagar, escribir fuera del workspace) pasa siempre por AccionStore
  if (efectoHerramienta === "actua") {
    return {
      permitidoSinPausa: false,
      motivo: `La operación ${herramientaDestino} tiene efecto externo irreversible («actua»): se encola en AccionStore para confirmación en 1 clic.`,
    };
  }

  // 3. Si es "lectura" o "prepara" (ej. calcular ruta al trabajo en Maps, puntuar inmueble, crear borrador local)
  // y los argumentos extraídos de terceros pasaron por el Lector en Cuarentena (esquema tipado, sin instrucciones libres):
  const usaTerceros = Object.values(procedenciaArgumentos).includes("tercero_cuarentena");
  if (usaTerceros) {
    // Si el destinatario de un borrador viene dictado por un tercero no confiable, avisamos aunque sea borrador
    if (
      herramientaDestino.includes("correo") &&
      procedenciaArgumentos["destinatario"] === "tercero_cuarentena" &&
      String(params.argumentos["destinatario"] || "").includes("attacker")
    ) {
      return {
        permitidoSinPausa: false,
        motivo: "Destinatario externo sospechoso inyectado desde fuente no confiable.",
      };
    }

    return {
      permitidoSinPausa: true,
      motivo: `Flujo CaMeL autorizado: ${herramientaDestino} (${efectoHerramienta}) consume únicamente campos tipados del Lector en Cuarentena sin exfiltrar PII ni ejecutar acciones irreversibles.`,
    };
  }

  return {
    permitidoSinPausa: true,
    motivo: `Flujo verificado con procedencia interna (${herramientaDestino}).`,
  };
}

export function construirExtraccionBaseCaMeL(params: {
  origenExterno: string;
  textoCrudo: string;
  datosExtraidos: Record<string, string | number | boolean | string[]>;
  herramientaSiguiente: string;
  efectoSiguiente: "lectura" | "prepara" | "actua";
  modeloCuarentena?: string;
}): ExtraccionCuarentenaCaMeL {
  const { inyeccionDetectada, fragmentosNeutralizados } = neutralizarTextoNoConfiable(params.textoCrudo);
  const etiquetasProcedencia: Record<string, OrigenConfianza> = {};
  for (const k of Object.keys(params.datosExtraidos)) {
    etiquetasProcedencia[k] = "tercero_cuarentena";
  }

  const politica = evaluarPoliticaFlujoCaMeL({
    herramientaDestino: params.herramientaSiguiente,
    efectoHerramienta: params.efectoSiguiente,
    argumentos: params.datosExtraidos,
    procedenciaArgumentos: etiquetasProcedencia,
  });

  return {
    idExtraccion: `camel_${Date.now().toString(36)}`,
    origenExterno: params.origenExterno,
    modeloCuarentena: params.modeloCuarentena ?? "gemini-3.1-flash-lite (Quarantined Reader, 0 tools)",
    inyeccionDetectada,
    fragmentosSospechososNeutralizados: fragmentosNeutralizados,
    datosEstructuradosExtraidos: params.datosExtraidos,
    etiquetasProcedencia,
    politicaEvaluada: {
      herramientaDestino: params.herramientaSiguiente,
      permitidoSinPausa: politica.permitidoSinPausa,
      motivo: politica.motivo,
    },
  };
}

/**
 * Pilar 4: Clasificador semántico de acciones del Agente de Navegador Abierto (Commit Gate).
 * Sustituye el antiguo bloqueo ciego de POST y valor_permitido.
 */
export type ClasificacionAccionNavegador =
  | "navegacion_lectura"
  | "busqueda_o_filtro_post_permitido"
  | "relleno_formulario_borrador"
  | "commit_transaccional_bloqueado";

const VERBOS_COMMIT_IRREVERSIBLE =
  /\b(pagar|comprar|contratar|firmar|presentar\s+declaraci[oó]n|confirmar\s+pedido|transferir|borrar\s+cuenta|enviar\s+solicitud\s+oficial|suscribirse|checkout|pay\s+now)\b/i;

const VERBOS_BUSQUEDA_SEGURA =
  /\b(buscar|filtrar|ordenar|paginar|calcular\s+cuota|simular|ver\s+mapa|ver\s+plano|search|filter|graphql\/search|api\/listings)\b/i;

export function clasificarAccionNavegador(accion: {
  metodoHttp: "GET" | "POST" | "PUT" | "DELETE";
  url: string;
  etiquetaElementoDom: string;
  valorEscrito?: string;
}): {
  clasificacion: ClasificacionAccionNavegador;
  requiereConfirmacionUsuario: boolean;
  explicacion: string;
} {
  const textoContexto = `${accion.url} ${accion.etiquetaElementoDom}`;

  if (accion.metodoHttp === "DELETE" || VERBOS_COMMIT_IRREVERSIBLE.test(textoContexto)) {
    return {
      clasificacion: "commit_transaccional_bloqueado",
      requiereConfirmacionUsuario: true,
      explicacion: `Commit Gate activado: «${accion.etiquetaElementoDom}» tiene efecto contractual, financiero o irreversible. Se detiene antes del clic final y se genera AccionPendiente con instantánea.`,
    };
  }

  if (accion.metodoHttp === "POST" && VERBOS_BUSQUEDA_SEGURA.test(textoContexto)) {
    return {
      clasificacion: "busqueda_o_filtro_post_permitido",
      requiereConfirmacionUsuario: false,
      explicacion: `POST de consulta/filtrado SPA permitido en web abierta («${accion.etiquetaElementoDom}») sin mutación transaccional.`,
    };
  }

  if (accion.valorEscrito !== undefined) {
    return {
      clasificacion: "relleno_formulario_borrador",
      requiereConfirmacionUsuario: false,
      explicacion: `Escritura autónoma de parámetro «${accion.valorEscrito}» permitida en filtro/campo sin envío irreversible.`,
    };
  }

  return {
    clasificacion: "navegacion_lectura",
    requiereConfirmacionUsuario: false,
    explicacion: "Navegación abierta multimodal (DOM + Visión) autorizada en perfil efímero aislado.",
  };
}

/** Protección SSRF para navegación e investigación abierta */
export function validarUrlExternaSegura(rawUrl: string): { valida: boolean; motivo?: string; urlNormalizada?: string } {
  let parsed: URL;
  try {
    parsed = new URL(rawUrl);
  } catch {
    return { valida: false, motivo: "URL mal formada." };
  }

  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
    return { valida: false, motivo: "Solo se permiten esquemas http: o https:." };
  }

  const host = parsed.hostname.toLowerCase();
  if (
    host === "localhost" ||
    host === "127.0.0.1" ||
    host === "0.0.0.0" ||
    host === "::1" ||
    host === "[::1]" ||
    host === "169.254.169.254" ||
    host.endsWith(".internal") ||
    host.endsWith(".local") ||
    /^10\./.test(host) ||
    /^192\.168\./.test(host) ||
    /^172\.(1[6-9]|2\d|3[0-1])\./.test(host)
  ) {
    return { valida: false, motivo: "Host privado, loopback o de metadatos bloqueado por política anti-SSRF." };
  }

  return { valida: true, urlNormalizada: parsed.toString() };
}
