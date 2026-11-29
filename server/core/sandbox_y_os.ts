import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import type { AmbitoDominio, CifraVerificada, UnidadCifra } from "./types.ts";

/**
 * Pilar 5:
 * 1. `sandbox_codigo`: Ejecutor analítico aislado (node:vm con contexto sellado sin red, sin FS,
 *    sin process/require, timeout estricto de 450 ms) que expone el dataset autorizado y `registrarCifra`
 *    para escribir resultados verificados directamente en el EvidenceLedger.
 * 2. `ordenador_local`: Agente de sistema local confinado criptográficamente/por ruta a un directorio
 *    de trabajo seguro (`/tmp/cerebro-workspace`), con `lectura` directa, `prepara` (diff) y `actua` (bajo confirmación).
 */

export interface ResultadoSandbox {
  exito: boolean;
  salidaConsola: string[];
  valorRetornado: unknown;
  cifrasRegistradas: CifraVerificada[];
  duracionMs: number;
  error?: string;
}

const PATRONES_PROHIBIDOS_SANDBOX =
  /\b(process|require|import\s*\(|globalThis|Function\s*\(|constructor\s*\[|__proto__|prototype|child_process|fs\.)\b/;

export function ejecutarEnSandboxCodigo(params: {
  codigo: string;
  datosContexto: Record<string, unknown>;
  ambito: AmbitoDominio;
}): ResultadoSandbox {
  const inicio = performance.now();
  const { codigo, datosContexto, ambito } = params;

  if (!codigo || codigo.trim().length === 0) {
    return {
      exito: false,
      salidaConsola: [],
      valorRetornado: null,
      cifrasRegistradas: [],
      duracionMs: 0,
      error: "El código del sandbox está vacío.",
    };
  }

  if (codigo.length > 12_000) {
    return {
      exito: false,
      salidaConsola: [],
      valorRetornado: null,
      cifrasRegistradas: [],
      duracionMs: 0,
      error: "El script supera el tamaño máximo permitido (12 KB).",
    };
  }

  if (PATRONES_PROHIBIDOS_SANDBOX.test(codigo)) {
    return {
      exito: false,
      salidaConsola: [],
      valorRetornado: null,
      cifrasRegistradas: [],
      duracionMs: Math.round(performance.now() - inicio),
      error: "Bloqueado por política del Sandbox: intento de acceder a primitiva global restringida.",
    };
  }

  const salidaConsola: string[] = [];
  const cifrasRegistradas: CifraVerificada[] = [];
  let contadorCifras = 1;

  // Utilidades estadísticas puras inyectadas al sandbox analítico
  const estadistica = Object.freeze({
    media: (arr: number[]) => (arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : 0),
    suma: (arr: number[]) => arr.reduce((a, b) => a + b, 0),
    min: (arr: number[]) => (arr.length ? Math.min(...arr) : 0),
    max: (arr: number[]) => (arr.length ? Math.max(...arr) : 0),
    pendienteLineal: (ys: number[]) => {
      const n = ys.length;
      if (n < 2) return 0;
      const xs = ys.map((_, i) => i);
      const mx = (n - 1) / 2;
      const my = ys.reduce((a, b) => a + b, 0) / n;
      let num = 0;
      let den = 0;
      for (let i = 0; i < n; i++) {
        num += (xs[i] - mx) * (ys[i] - my);
        den += (xs[i] - mx) ** 2;
      }
      return den === 0 ? 0 : Number((num / den).toFixed(4));
    },
  });

  const registrarCifra = (concepto: string, valor: number, unidad: UnidadCifra = "unidades") => {
    if (typeof valor !== "number" || !Number.isFinite(valor)) return;
    const redondeado = Number(valor.toFixed(2));
    cifrasRegistradas.push({
      id: `SBX${contadorCifras++}`,
      concepto: String(concepto).slice(0, 140),
      valor: redondeado,
      unidad,
      ambito,
      fuenteId: "SANDBOX:node-vm-verificado",
      literal: `${redondeado} ${unidad}`,
    });
  };

  const consolaSegura = Object.freeze({
    log: (...args: unknown[]) => {
      if (salidaConsola.length < 30) {
        salidaConsola.push(
          args.map((a) => (typeof a === "string" ? a : JSON.stringify(a))).join(" ")
        );
      }
    },
  });

  // Copia profunda inmutable de los datos para evitar mutaciones cruzadas
  const datosClonados = JSON.parse(JSON.stringify(datosContexto));

  const sandboxEnv = Object.create(null);
  Object.assign(sandboxEnv, {
    datos: Object.freeze(datosClonados),
    estadistica,
    registrarCifra,
    console: consolaSegura,
    Math,
    Number,
    String,
    Boolean,
    Array,
    Object,
    JSON,
    Date,
  });

  try {
    const contextoVm = vm.createContext(sandboxEnv, {
      codeGeneration: { strings: false, wasm: false },
    });
    const envuelto = `(function() {\n"use strict";\n${codigo}\n})()`;
    const script = new vm.Script(envuelto, { filename: "sandbox_analitico.js" });
    const valorRetornado = script.runInContext(contextoVm, { timeout: 450 });

    return {
      exito: true,
      salidaConsola,
      valorRetornado: valorRetornado !== undefined ? JSON.parse(JSON.stringify(valorRetornado)) : null,
      cifrasRegistradas,
      duracionMs: Math.max(1, Math.round(performance.now() - inicio)),
    };
  } catch (err) {
    const mensaje = err instanceof Error ? err.message : String(err);
    return {
      exito: false,
      salidaConsola,
      valorRetornado: null,
      cifrasRegistradas,
      duracionMs: Math.max(1, Math.round(performance.now() - inicio)),
      error: `Error en Sandbox aislado: ${mensaje}`,
    };
  }
}

// ---------------------------------------------------------------------------
// 2. `ordenador_local`: Confinamiento estricto de rutas en /tmp/cerebro-workspace
// ---------------------------------------------------------------------------

export const WORKSPACE_ORDENADOR_ROOT = path.resolve("/tmp/cerebro-workspace");

export function inicializarWorkspaceLocal(): void {
  fs.mkdirSync(path.join(WORKSPACE_ORDENADOR_ROOT, "facturas_luz"), { recursive: true });
  fs.mkdirSync(path.join(WORKSPACE_ORDENADOR_ROOT, "inmobiliario"), { recursive: true });
  fs.mkdirSync(path.join(WORKSPACE_ORDENADOR_ROOT, "salud_informes"), { recursive: true });
  fs.mkdirSync(path.join(WORKSPACE_ORDENADOR_ROOT, "automatizaciones"), { recursive: true });

  const seedFiles: Array<{ rel: string; content: string }> = [
    {
      rel: "facturas_luz/consumo_datadis_2026.csv",
      content:
        "mes,p1_kwh,p2_kwh,p3_kwh,potencia_max_demandada_kw\n2026-07,62,74,168,3.92\n2026-08,58,69,175,3.85\n2026-09,54,71,152,4.10\n2026-10,61,78,164,4.05\n",
    },
    {
      rel: "inmobiliario/notas_visitas_madrid.md",
      content:
        "# Visitas pisos Madrid 2026\n- Chamberí (C/ Trafalgar, 4º ext): mucha luz sur, reforma cocina pendiente.\n- Retiro (Ibiza, 3º ext): listo para entrar, 19 min al trabajo.\n- Arganzuela (Bajo interior): descartar por falta de luz natural.\n",
    },
    {
      rel: "salud_informes/resumen_endocrino_2026.txt",
      content:
        "Revisión Endocrinología Oct 2026: TSH 4.65 mUI/L, T4L 1.12 ng/dL, Ferritina 18 ng/mL, 25-OH Vitamina D 19.4 ng/mL. Valorar repleción férrica y control en 10 semanas.\n",
    },
    {
      rel: "automatizaciones/regla_organizacion_descargas.json",
      content: JSON.stringify(
        {
          regla: "Clasificar PDFs bancarios, facturas eléctricas y analíticas automáticamente",
          estado: "activa",
          carpetasDestino: ["facturas_luz", "inmobiliario", "salud_informes"],
        },
        null,
        2
      ),
    },
  ];

  for (const item of seedFiles) {
    const destino = resolverRutaConfinada(item.rel);
    if (!fs.existsSync(destino)) {
      fs.writeFileSync(destino, item.content, "utf-8");
    }
  }
}

export function resolverRutaConfinada(rutaRelativa: string): string {
  const limpia = String(rutaRelativa || "").replace(/^\/+/, "");
  const resuelta = path.resolve(WORKSPACE_ORDENADOR_ROOT, limpia);
  if (resuelta !== WORKSPACE_ORDENADOR_ROOT && !resuelta.startsWith(WORKSPACE_ORDENADOR_ROOT + path.sep)) {
    throw new Error("Confinamiento OS: intento de path traversal fuera del directorio autorizado bloqueado.");
  }
  return resuelta;
}

export interface ArchivoWorkspaceInfo {
  rutaRelativa: string;
  tamanoBytes: number;
  modificadoEn: string;
  preview: string;
}

export function listarArchivosWorkspace(): ArchivoWorkspaceInfo[] {
  inicializarWorkspaceLocal();
  const salida: ArchivoWorkspaceInfo[] = [];

  const recorrer = (dirActual: string) => {
    for (const entrada of fs.readdirSync(dirActual, { withFileTypes: true })) {
      const abs = path.join(dirActual, entrada.name);
      if (entrada.isDirectory()) {
        recorrer(abs);
      } else if (entrada.isFile()) {
        const stat = fs.statSync(abs);
        const contenido = fs.readFileSync(abs, "utf-8");
        salida.push({
          rutaRelativa: path.relative(WORKSPACE_ORDENADOR_ROOT, abs),
          tamanoBytes: stat.size,
          modificadoEn: stat.mtime.toISOString(),
          preview: contenido.slice(0, 280),
        });
      }
    }
  };

  recorrer(WORKSPACE_ORDENADOR_ROOT);
  return salida.sort((a, b) => a.rutaRelativa.localeCompare(b.rutaRelativa));
}

export function leerArchivoWorkspace(rutaRelativa: string): string {
  inicializarWorkspaceLocal();
  const abs = resolverRutaConfinada(rutaRelativa);
  if (!fs.existsSync(abs)) {
    throw new Error(`El archivo «${rutaRelativa}» no existe en el workspace autorizado.`);
  }
  return fs.readFileSync(abs, "utf-8");
}

export function escribirArchivoWorkspaceConfirmado(rutaRelativa: string, nuevoContenido: string): ArchivoWorkspaceInfo {
  inicializarWorkspaceLocal();
  const abs = resolverRutaConfinada(rutaRelativa);
  fs.mkdirSync(path.dirname(abs), { recursive: true });
  fs.writeFileSync(abs, String(nuevoContenido).slice(0, 50_000), "utf-8");
  const stat = fs.statSync(abs);
  return {
    rutaRelativa: path.relative(WORKSPACE_ORDENADOR_ROOT, abs),
    tamanoBytes: stat.size,
    modificadoEn: stat.mtime.toISOString(),
    preview: nuevoContenido.slice(0, 280),
  };
}
