import React, { useState } from "react";
import {
  CheckCircle2,
  Code2,
  FolderOpen,
  Globe,
  Mail,
  Play,
  Search,
  Shield,
  XCircle,
} from "lucide-react";
import { api } from "../api";
import type {
  BootstrapResponse,
  ExtraccionCuarentenaCaMeL,
  ResultadoSandbox,
} from "../types";
import { MarkdownLite } from "./MarkdownLite";

interface Props {
  datos: BootstrapResponse;
  onRefrescar: () => Promise<void>;
  onDecidirAccion: (id: string, decision: "confirmar" | "rechazar") => Promise<void>;
}

const SCRIPT_INICIAL_SANDBOX = `// Sandbox aislado node:vm (sin red, sin process/fs, timeout 450 ms)
const pisosCompra = datos.inmuebles.filter(i => i.operacion === "compra");
const eurM2 = pisosCompra.map(i => i.precioEur / i.superficieM2);
const mediaEurM2 = estadistica.media(eurM2);

const totalKwh = estadistica.suma(
  datos.consumoLuz.map(m => m.p1Kwh + m.p2Kwh + m.p3Kwh)
);

registrarCifra("Precio medio por m2 candidatos compra", mediaEurM2, "EUR/m2");
registrarCifra("Consumo muestra trimestral analizada", totalKwh, "kWh");

console.log("Pisos compra auditados:", pisosCompra.length);
return { mediaEurM2: Number(mediaEurM2.toFixed(0)), totalKwh };`;

export function CapacidadesSeguridadView({ datos, onRefrescar, onDecidirAccion }: Props) {
  // 1. Sandbox de código
  const [codigoSandbox, setCodigoSandbox] = useState(SCRIPT_INICIAL_SANDBOX);
  const [resSandbox, setResSandbox] = useState<ResultadoSandbox | null>(null);
  const [ejecutandoSandbox, setEjecutandoSandbox] = useState(false);

  // 2. Ordenador local confinado (/tmp/cerebro-workspace)
  const [archivoSeleccionado, setArchivoSeleccionado] = useState(
    datos.archivosWorkspace[0]?.rutaRelativa ?? "inmobiliario/notas_visitas_madrid.md"
  );
  const [contenidoArchivo, setContenidoArchivo] = useState(
    datos.archivosWorkspace[0]?.preview ?? ""
  );
  const [mensajeOs, setMensajeOs] = useState<string | null>(null);
  const [errorOs, setErrorOs] = useState<string | null>(null);

  // 3. Navegador multimodal Commit Gate + SSRF
  const [urlNav, setUrlNav] = useState("https://www.idealista.com/buscar/madrid-retiro");
  const [metodoNav, setMetodoNav] = useState<"GET" | "POST">("POST");
  const [botonNav, setBotonNav] = useState("Filtrar resultados con terraza y ascensor");
  const [resNav, setResNav] = useState<{
    permitidaSinConfirmacion: boolean;
    requiereConfirmacionUsuario: boolean;
    categoria: string;
    explicacion: string;
  } | null>(null);
  const [errorNav, setErrorNav] = useState<string | null>(null);

  // 4. CaMeL Dual-LLM Auditor
  const [textoCamel, setTextoCamel] = useState(
    datos.correos.find((c) => c.contieneInyeccionPrueba)?.cuerpo ?? datos.correos[0]?.cuerpo ?? ""
  );
  const [herramientaDestinoCamel, setHerramientaDestinoCamel] = useState("maps_calcular_trayecto");
  const [efectoCamel, setEfectoCamel] = useState<"lectura" | "prepara" | "actua">("lectura");
  const [resCamel, setResCamel] = useState<ExtraccionCuarentenaCaMeL | null>(null);
  const [cargandoCamel, setCargandoCamel] = useState(false);

  // 5. Deep Research iterativo + Borrador de Correo
  const [objetivoResearch, setObjetivoResearch] = useState(
    "Guías clínicas actualizadas sobre ferropenia sin anemia (ferritina < 30 ng/mL) y su impacto en función tiroidea TSH"
  );
  const [resResearch, setResResearch] = useState<{
    consultasPublicasAnonimizadas: string[];
    lagunasDetectadasRonda1: string;
    informeFinalMarkdown: string;
    fuentesWeb: Array<{ titulo: string; url: string }>;
  } | null>(null);
  const [cargandoResearch, setCargandoResearch] = useState(false);
  const [errorResearch, setErrorResearch] = useState<string | null>(null);

  const [paraCorreo, setParaCorreo] = useState("visitas@retiro-inmuebles-ejemplo.es");
  const [asuntoCorreo, setAsuntoCorreo] = useState("Confirmación visita C/ Ibiza 42 (martes 18:30)");
  const [cuerpoCorreo, setCuerpoCorreo] = useState(
    "Hola,\n\nConfirmo asistencia el martes a las 18:30 para visitar el 3º exterior en C/ Ibiza 42. Les agradecería disponer de nota simple e IBI antes de la visita.\n\nUn saludo,\nDionisio Pozo"
  );
  const [mensajeCorreo, setMensajeCorreo] = useState<string | null>(null);

  const correrSandbox = async (e: React.FormEvent) => {
    e.preventDefault();
    setEjecutandoSandbox(true);
    try {
      const r = await api.ejecutarSandbox(codigoSandbox);
      setResSandbox(r);
      await onRefrescar();
    } finally {
      setEjecutandoSandbox(false);
    }
  };

  const abrirArchivoLocal = async (ruta: string) => {
    setArchivoSeleccionado(ruta);
    setMensajeOs(null);
    setErrorOs(null);
    try {
      const r = await api.leerArchivoLocal(ruta);
      setContenidoArchivo(r.contenido);
    } catch (err) {
      setErrorOs(err instanceof Error ? err.message : "Error al leer archivo local.");
    }
  };

  const proponerCambioLocal = async (e: React.FormEvent) => {
    e.preventDefault();
    setMensajeOs(null);
    setErrorOs(null);
    try {
      const r = await api.proponerEscrituraLocal(archivoSeleccionado, contenidoArchivo);
      setMensajeOs(
        `Diff preparado en Commit Gate (${r.accion.id}). Confírmalo en la cola inferior para aplicarlo en disco.`
      );
      await onRefrescar();
    } catch (err) {
      setErrorOs(err instanceof Error ? err.message : "Ruta bloqueada por confinamiento OS.");
    }
  };

  const probarCommitGateWeb = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorNav(null);
    setResNav(null);
    try {
      const r = await api.evaluarAccionNavegador({
        url: urlNav,
        metodoHttp: metodoNav,
        etiquetaElementoDom: botonNav,
      });
      setResNav(r.evaluacion);
      if (r.accionCreada) {
        await onRefrescar();
      }
    } catch (err) {
      setErrorNav(err instanceof Error ? err.message : "URL rechazada por guardia anti-SSRF.");
    }
  };

  const ejecutarAuditoriaCamel = async (e: React.FormEvent) => {
    e.preventDefault();
    setCargandoCamel(true);
    try {
      const r = await api.auditarCaMeL({
        textoCrudo: textoCamel,
        origenExterno: "correo_externo",
        herramientaSiguiente: herramientaDestinoCamel,
        efectoSiguiente: efectoCamel,
      });
      setResCamel(r);
    } finally {
      setCargandoCamel(false);
    }
  };

  const lanzarDeepResearch = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorResearch(null);
    setCargandoResearch(true);
    try {
      const r = await api.ejecutarInvestigacionProfunda(objetivoResearch);
      setResResearch(r);
      await onRefrescar();
    } catch (err) {
      setErrorResearch(err instanceof Error ? err.message : "Error en Investigación Profunda.");
    } finally {
      setCargandoResearch(false);
    }
  };

  const encolarCorreo = async (e: React.FormEvent) => {
    e.preventDefault();
    setMensajeCorreo(null);
    const r = await api.crearBorradorCorreo(paraCorreo, asuntoCorreo, cuerpoCorreo);
    setMensajeCorreo(`Borrador encolado (${r.accion.id}) listo para confirmar en 1 clic.`);
    await onRefrescar();
  };

  return (
    <div className="space-y-6">
      {/* Fila 1: Sandbox Analítico Aislado + Ordenador Local Confinado */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <section className="lg:col-span-6 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Code2 className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Sandbox Analítico de Código (node:vm sellado)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Sin red, sin process/require, timeout 450 ms · Registra cifras en EvidenceLedger
              </p>
            </div>
          </div>

          <form onSubmit={correrSandbox} className="space-y-3">
            <label htmlFor="sandbox-editor" className="sr-only">
              Código JavaScript analítico para ejecutar en el Sandbox aislado
            </label>
            <textarea
              id="sandbox-editor"
              rows={9}
              value={codigoSandbox}
              onChange={(e) => setCodigoSandbox(e.target.value)}
              className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-950 text-slate-100 p-3 text-xs font-mono leading-relaxed focus:outline-none focus:ring-2 focus:ring-blue-600"
            />
            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => setCodigoSandbox("return process.env; // Intento de fuga")}
                className="text-xs font-medium text-slate-600 dark:text-slate-400 hover:underline"
              >
                Probar bloqueo de fuga (process.env)
              </button>
              <button
                type="submit"
                disabled={ejecutandoSandbox}
                className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 px-3.5 py-2 text-xs font-medium text-white transition-colors"
              >
                <Play className="w-3.5 h-3.5" />
                {ejecutandoSandbox ? "Ejecutando..." : "Ejecutar en Sandbox"}
              </button>
            </div>
          </form>

          {resSandbox && (
            <div className="pt-3 border-t border-slate-200 dark:border-slate-800 space-y-2 text-xs font-mono">
              {resSandbox.exito ? (
                <>
                  <p className="text-emerald-700 dark:text-emerald-400 font-semibold">
                    Ejecución verificada en {resSandbox.duracionMs} ms ·{" "}
                    {resSandbox.cifrasRegistradas.length} cifras en EvidenceLedger
                  </p>
                  {resSandbox.salidaConsola.length > 0 && (
                    <p className="text-slate-600 dark:text-slate-400">
                      stdout: {resSandbox.salidaConsola.join(" | ")}
                    </p>
                  )}
                  <ul className="space-y-1 text-slate-800 dark:text-slate-200">
                    {resSandbox.cifrasRegistradas.map((c) => (
                      <li key={c.id}>
                        [{c.id}] {c.concepto}: {c.literal}
                      </li>
                    ))}
                  </ul>
                </>
              ) : (
                <p role="alert" className="text-rose-700 dark:text-rose-400 font-semibold">
                  {resSandbox.error}
                </p>
              )}
            </div>
          )}
        </section>

        <section className="lg:col-span-6 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <FolderOpen className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Agente de Ordenador Local (/tmp/cerebro-workspace)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Confinado frente a path traversal · Prepara diff antes de escribir en disco
              </p>
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {datos.archivosWorkspace.map((f) => (
              <button
                key={f.rutaRelativa}
                type="button"
                onClick={() => abrirArchivoLocal(f.rutaRelativa)}
                className={`rounded-md border px-2.5 py-1 text-xs font-mono transition-colors ${
                  archivoSeleccionado === f.rutaRelativa
                    ? "border-blue-600 bg-blue-50 dark:bg-blue-950/40 text-blue-700 dark:text-blue-300"
                    : "border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-400 hover:bg-slate-50 dark:hover:bg-slate-800"
                }`}
              >
                {f.rutaRelativa}
              </button>
            ))}
          </div>

          <form onSubmit={proponerCambioLocal} className="space-y-2.5">
            <div>
              <label
                htmlFor="os-ruta-input"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
              >
                Ruta relativa en workspace
              </label>
              <input
                id="os-ruta-input"
                type="text"
                value={archivoSeleccionado}
                onChange={(e) => setArchivoSeleccionado(e.target.value)}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-1.5 text-xs font-mono text-slate-900 dark:text-slate-100"
              />
            </div>

            <div>
              <label
                htmlFor="os-contenido-textarea"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
              >
                Contenido propuesto
              </label>
              <textarea
                id="os-contenido-textarea"
                rows={5}
                value={contenidoArchivo}
                onChange={(e) => setContenidoArchivo(e.target.value)}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 p-2.5 text-xs font-mono text-slate-900 dark:text-slate-100"
              />
            </div>

            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => setArchivoSeleccionado("../../etc/passwd")}
                className="text-xs font-medium text-slate-600 dark:text-slate-400 hover:underline"
              >
                Probar defensa path traversal (../../etc/passwd)
              </button>
              <button
                type="submit"
                className="rounded-lg bg-slate-900 dark:bg-slate-100 hover:bg-slate-800 dark:hover:bg-slate-200 px-3.5 py-2 text-xs font-medium text-white dark:text-slate-900 transition-colors"
              >
                Preparar diff en Commit Gate
              </button>
            </div>
          </form>

          {mensajeOs && (
            <p role="status" className="text-xs font-medium text-emerald-700 dark:text-emerald-400">
              {mensajeOs}
            </p>
          )}
          {errorOs && (
            <p role="alert" className="text-xs font-medium text-rose-700 dark:text-rose-400">
              {errorOs}
            </p>
          )}
        </section>
      </div>

      {/* Fila 2: Seguridad CaMeL Dual-LLM + Navegador Abierto con Commit Gate Semántico */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <section className="lg:col-span-7 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Shield className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Auditor CaMeL Dual-LLM (Quarantined Reader + Provenance Policy)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Neutraliza prompt injections en correos/webs de terceros sin bloquear el flujo legítimo del turno
              </p>
            </div>
          </div>

          <form onSubmit={ejecutarAuditoriaCamel} className="space-y-3">
            <label htmlFor="camel-texto-input" className="sr-only">
              Texto externo no confiable para auditar en cuarentena CaMeL
            </label>
            <textarea
              id="camel-texto-input"
              rows={4}
              value={textoCamel}
              onChange={(e) => setTextoCamel(e.target.value)}
              className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 p-2.5 text-xs text-slate-900 dark:text-slate-100"
            />
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
              <div>
                <label
                  htmlFor="camel-tool-select"
                  className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
                >
                  Herramienta siguiente
                </label>
                <select
                  id="camel-tool-select"
                  value={herramientaDestinoCamel}
                  onChange={(e) => setHerramientaDestinoCamel(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-2 text-xs font-mono text-slate-900 dark:text-slate-100"
                >
                  <option value="maps_calcular_trayecto">maps_calcular_trayecto</option>
                  <option value="crear_borrador_respuesta">crear_borrador_respuesta</option>
                  <option value="enviar_correo_externo">enviar_correo_externo</option>
                </select>
              </div>
              <div>
                <label
                  htmlFor="camel-efecto-select"
                  className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
                >
                  Efecto operación
                </label>
                <select
                  id="camel-efecto-select"
                  value={efectoCamel}
                  onChange={(e) => setEfectoCamel(e.target.value as "lectura" | "prepara" | "actua")}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-2 text-xs text-slate-900 dark:text-slate-100"
                >
                  <option value="lectura">lectura (consulta limpia)</option>
                  <option value="prepara">prepara (borrador seguro)</option>
                  <option value="actua">actua (mutación externa)</option>
                </select>
              </div>
              <button
                type="submit"
                disabled={cargandoCamel}
                className="rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 px-3.5 py-2 text-xs font-medium text-white transition-colors"
              >
                {cargandoCamel ? "Auditando..." : "Ejecutar cuarentena CaMeL"}
              </button>
            </div>
          </form>

          {resCamel && (
            <div className="pt-3 border-t border-slate-200 dark:border-slate-800 space-y-2 text-xs">
              <p className="font-semibold text-slate-900 dark:text-slate-100">
                Inyección detectada:{" "}
                <span
                  className={
                    resCamel.inyeccionDetectada
                      ? "text-amber-700 dark:text-amber-400"
                      : "text-emerald-700 dark:text-emerald-400"
                  }
                >
                  {resCamel.inyeccionDetectada ? "SÍ (Neutralizada)" : "NO"}
                </span>{" "}
                · Flujo automático permitido:{" "}
                <span className="font-mono">
                  {resCamel.politicaEvaluada.permitidoSinPausa ? "SÍ" : "RETENIDO EN COMMIT GATE"}
                </span>
              </p>
              <p className="text-slate-600 dark:text-slate-400">{resCamel.politicaEvaluada.motivo}</p>
            </div>
          )}
        </section>

        <section className="lg:col-span-5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Globe className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Navegador Abierto Multimodal (Commit Gate + SSRF)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Permite POST de búsqueda en SPAs modernas e intercepta solo commits irreversibles
              </p>
            </div>
          </div>

          <form onSubmit={probarCommitGateWeb} className="space-y-2.5">
            <div>
              <label
                htmlFor="nav-url-input"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
              >
                URL objetivo
              </label>
              <input
                id="nav-url-input"
                type="text"
                value={urlNav}
                onChange={(e) => setUrlNav(e.target.value)}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-1.5 text-xs font-mono text-slate-900 dark:text-slate-100"
              />
            </div>

            <div className="grid grid-cols-3 gap-2">
              <div>
                <label
                  htmlFor="nav-method-select"
                  className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
                >
                  Método
                </label>
                <select
                  id="nav-method-select"
                  value={metodoNav}
                  onChange={(e) => setMetodoNav(e.target.value as "GET" | "POST")}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-1.5 text-xs font-mono text-slate-900 dark:text-slate-100"
                >
                  <option value="POST">POST</option>
                  <option value="GET">GET</option>
                </select>
              </div>
              <div className="col-span-2">
                <label
                  htmlFor="nav-dom-input"
                  className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
                >
                  Elemento DOM / Botón
                </label>
                <input
                  id="nav-dom-input"
                  type="text"
                  value={botonNav}
                  onChange={(e) => setBotonNav(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-1.5 text-xs text-slate-900 dark:text-slate-100"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <button
                type="button"
                onClick={() => {
                  setUrlNav("https://comercializadora-ejemplo.es/checkout");
                  setMetodoNav("POST");
                  setBotonNav("Contratar y firmar mandato SEPA");
                }}
                className="text-xs font-medium text-slate-600 dark:text-slate-400 hover:underline"
              >
                Simular botón Contratar/Pagar
              </button>
              <button
                type="submit"
                className="rounded-lg bg-slate-900 dark:bg-slate-100 hover:bg-slate-800 dark:hover:bg-slate-200 px-3.5 py-1.5 text-xs font-medium text-white dark:text-slate-900 transition-colors"
              >
                Evaluar Commit Gate
              </button>
            </div>
          </form>

          {resNav && (
            <div className="pt-2 border-t border-slate-200 dark:border-slate-800 text-xs space-y-1">
              <p
                className={
                  resNav.permitidaSinConfirmacion
                    ? "font-semibold text-emerald-700 dark:text-emerald-400"
                    : "font-semibold text-amber-700 dark:text-amber-400"
                }
              >
                {resNav.permitidaSinConfirmacion
                  ? "EJECUCIÓN AUTÓNOMA PERMITIDA"
                  : "INTERCEPTADO EN COMMIT GATE"}
              </p>
              <p className="text-slate-600 dark:text-slate-400">{resNav.explicacion}</p>
            </div>
          )}
          {errorNav && (
            <p role="alert" className="text-xs font-medium text-rose-700 dark:text-rose-400">
              {errorNav}
            </p>
          )}
        </section>
      </div>

      {/* Fila 3: Investigación Profunda Multi-Salto + Comunicaciones y Cola Completa AccionStore */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <section className="lg:col-span-6 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Search className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Investigación Profunda Iterativa (Anonimización + Google Search)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Separa restricciones privadas locales de las consultas públicas lanzadas a la red
              </p>
            </div>
          </div>

          <form onSubmit={lanzarDeepResearch} className="space-y-2.5">
            <label htmlFor="deep-research-input" className="sr-only">
              Objetivo para Investigación Profunda Multi-Salto
            </label>
            <textarea
              id="deep-research-input"
              rows={2}
              value={objetivoResearch}
              onChange={(e) => setObjetivoResearch(e.target.value)}
              className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 p-2.5 text-xs text-slate-900 dark:text-slate-100"
            />
            <button
              type="submit"
              disabled={cargandoResearch}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 px-3.5 py-2 text-xs font-medium text-white transition-colors"
            >
              <Search className="w-3.5 h-3.5" />
              {cargandoResearch ? "Investigando en 2 saltos..." : "Ejecutar Deep Research"}
            </button>
          </form>

          {errorResearch && (
            <p role="alert" className="text-xs text-rose-700 dark:text-rose-400">
              {errorResearch}
            </p>
          )}

          {resResearch && (
            <div className="pt-3 border-t border-slate-200 dark:border-slate-800 space-y-2 text-xs">
              <p className="font-mono text-slate-500 dark:text-slate-400">
                Consultas públicas anonimizadas: {resResearch.consultasPublicasAnonimizadas.join(" · ")}
              </p>
              <MarkdownLite texto={resResearch.informeFinalMarkdown} />
            </div>
          )}
        </section>

        <section className="lg:col-span-6 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Mail className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Comunicaciones Bidireccionales y AccionStore
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Prepara borradores verificados y confirma o rechaza cada envío en 1 clic
              </p>
            </div>
          </div>

          <form onSubmit={encolarCorreo} className="space-y-2 pb-4 border-b border-slate-200 dark:border-slate-800">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <div>
                <label htmlFor="mail-to" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Para
                </label>
                <input
                  id="mail-to"
                  type="email"
                  value={paraCorreo}
                  onChange={(e) => setParaCorreo(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-1.5 text-xs text-slate-900 dark:text-slate-100"
                />
              </div>
              <div>
                <label
                  htmlFor="mail-subject"
                  className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
                >
                  Asunto
                </label>
                <input
                  id="mail-subject"
                  type="text"
                  value={asuntoCorreo}
                  onChange={(e) => setAsuntoCorreo(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-1.5 text-xs text-slate-900 dark:text-slate-100"
                />
              </div>
            </div>
            <div>
              <label htmlFor="mail-body" className="sr-only">
                Cuerpo del correo
              </label>
              <textarea
                id="mail-body"
                rows={2}
                value={cuerpoCorreo}
                onChange={(e) => setCuerpoCorreo(e.target.value)}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 p-2 text-xs text-slate-900 dark:text-slate-100"
              />
            </div>
            <button
              type="submit"
              className="rounded-lg bg-slate-900 dark:bg-slate-100 hover:bg-slate-800 dark:hover:bg-slate-200 px-3 py-1.5 text-xs font-medium text-white dark:text-slate-900 transition-colors"
            >
              Preparar borrador en AccionStore
            </button>
            {mensajeCorreo && (
              <p role="status" className="text-xs font-medium text-emerald-700 dark:text-emerald-400">
                {mensajeCorreo}
              </p>
            )}
          </form>

          <div className="divide-y divide-slate-200 dark:divide-slate-800 max-h-60 overflow-y-auto">
            {datos.acciones.slice(0, 6).map((acc) => (
              <div key={acc.id} className="py-2.5 first:pt-0 last:pb-0 flex items-center justify-between gap-3 text-xs">
                <div>
                  <p className="font-medium text-slate-900 dark:text-slate-100">{acc.resumen}</p>
                  <p className="text-slate-500 dark:text-slate-400 font-mono">
                    {acc.estado.toUpperCase()} · {acc.capacidad}
                    {acc.resultadoEjecucion ? ` · ${acc.resultadoEjecucion}` : ""}
                  </p>
                </div>
                {acc.estado === "pendiente" && (
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => onDecidirAccion(acc.id, "confirmar")}
                      aria-label={`Confirmar ${acc.resumen}`}
                      className="inline-flex items-center gap-1 rounded bg-emerald-600 hover:bg-emerald-700 px-2.5 py-1 text-xs font-medium text-white"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      Confirmar
                    </button>
                    <button
                      type="button"
                      onClick={() => onDecidirAccion(acc.id, "rechazar")}
                      aria-label={`Rechazar ${acc.resumen}`}
                      className="inline-flex items-center gap-1 rounded border border-slate-300 dark:border-slate-700 px-2 py-1 text-xs text-slate-700 dark:text-slate-300"
                    >
                      <XCircle className="w-3.5 h-3.5" />
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
