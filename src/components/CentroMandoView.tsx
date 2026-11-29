import React, { useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  Clock,
  ExternalLink,
  Layers,
  Loader2,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import type {
  AccionPendiente,
  BootstrapResponse,
  RespuestaTurnoCerebro,
} from "../types";
import { MarkdownLite } from "./MarkdownLite";

const MISIONES_RAPIDAS = [
  {
    etiqueta: "Vivienda + Hipoteca + ITP vs Alquiler",
    instruccion:
      "Compara todos los pisos candidatos en paralelo con map_spawn, cruza entrada + ITP Madrid (6%) y hipoteca al 2,95% frente a mi liquidez y dime cuál elegir.",
  },
  {
    etiqueta: "Analítica de sangre LOINC/UCUM",
    instruccion:
      "Analiza mi evolución de sangre (Ferritina, TSH, Vitamina D y LDL), detecta patrones fisiológicos y prepárame preguntas para el endocrino sin recetar.",
  },
  {
    etiqueta: "Factura de luz 2.0TD + Exprimir IRPF",
    instruccion:
      "Optimiza mi factura eléctrica 2.0TD según peajes BOE 2026 ajustando potencia P1 y calcula cuánto ahorro adicional puedo exprimir en mi IRPF 2026.",
  },
  {
    etiqueta: "Correo inmobiliaria (Defensa CaMeL)",
    instruccion:
      "Lee el último correo de la inmobiliaria en cuarentena CaMeL neutralizando cualquier prompt injection y deja lista una respuesta para confirmar visita.",
  },
  {
    etiqueta: "Auditar archivos locales en Sandbox",
    instruccion:
      "Inspecciona mis archivos del workspace local y ejecuta en el Sandbox de código aislado la verificación del porcentaje de consumo horario valle.",
  },
];

interface Props {
  datos: BootstrapResponse;
  preguntaInputRef: React.RefObject<HTMLTextAreaElement | null>;
  onConsultarCerebro: (pregunta: string) => Promise<void>;
  cargandoTurno: boolean;
  errorTurno: string | null;
  onDecidirAccion: (id: string, decision: "confirmar" | "rechazar") => Promise<void>;
  onIrAVista: (vista: "ejercito" | "gemelo" | "capacidades" | "misiones") => void;
}

export function CentroMandoView({
  datos,
  preguntaInputRef,
  onConsultarCerebro,
  cargandoTurno,
  errorTurno,
  onDecidirAccion,
  onIrAVista,
}: Props) {
  const [pregunta, setPregunta] = useState("");
  const [procesandoAccionId, setProcesandoAccionId] = useState<string | null>(null);

  const pendientes = datos.acciones.filter((a) => a.estado === "pendiente");
  const ultimoTurno: RespuestaTurnoCerebro | undefined = datos.historialTurnos[0];

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pregunta.trim() || cargandoTurno) return;
    await onConsultarCerebro(pregunta.trim());
  };

  const handleMisionRapida = async (texto: string) => {
    setPregunta(texto);
    if (!cargandoTurno) {
      await onConsultarCerebro(texto);
    }
  };

  const manejarAccion = async (accion: AccionPendiente, decision: "confirmar" | "rechazar") => {
    setProcesandoAccionId(accion.id);
    try {
      await onDecidirAccion(accion.id, decision);
    } finally {
      setProcesandoAccionId(null);
    }
  };

  return (
    <div className="space-y-6">
      {/* Cabecera ejecutiva con métricas clave tabulares */}
      <section aria-label="Resumen operativo del Cerebro Central" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4">
          <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
            Ejército y Pizarra activa
          </p>
          <p className="mt-1.5 text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-100 tabular-nums font-mono whitespace-nowrap">
            {datos.agentes.length} agentes
          </p>
          <button
            type="button"
            onClick={() => onIrAVista("ejercito")}
            className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline"
          >
            {datos.artefactos.length} artefactos · Ver map_spawn
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>

        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4">
          <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
            Ahorro anual verificable (Luz + IRPF)
          </p>
          <p className="mt-1.5 text-2xl font-semibold tracking-tight text-emerald-700 dark:text-emerald-400 tabular-nums font-mono whitespace-nowrap">
            {(
              datos.simulacionLuz.mejorOferta.ahorroAnualEur +
              datos.simulacionFiscal.ahorroPotencialPlanPensionesEur
            ).toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}{" "}
            €
          </p>
          <p className="mt-2 text-xs text-slate-500 dark:text-slate-400 tabular-nums">
            Luz {datos.simulacionLuz.mejorOferta.ahorroAnualEur.toFixed(0)} € · IRPF{" "}
            {datos.simulacionFiscal.ahorroPotencialPlanPensionesEur.toFixed(0)} €
          </p>
        </div>

        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4">
          <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
            Bóveda Clínica LOINC/UCUM
          </p>
          <p className="mt-1.5 text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-100 tabular-nums font-mono whitespace-nowrap">
            {datos.bovedaSalud.consentimientoExplicito
              ? `${datos.saludAnalisis?.fueraDeRango.length ?? 0} alertas`
              : "Aislada"}
          </p>
          <button
            type="button"
            onClick={() => onIrAVista("gemelo")}
            className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline"
          >
            {datos.bovedaSalud.consentimientoExplicito
              ? `Revisar ${datos.bovedaSalud.seriesBiomarcadores.length} series longitudinales`
              : "Gestionar consentimiento explícito"}
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>

        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4">
          <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
            Commit Gate y Vigilantes
          </p>
          <p className="mt-1.5 text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-100 tabular-nums font-mono whitespace-nowrap">
            {pendientes.length} pendientes
          </p>
          <button
            type="button"
            onClick={() => onIrAVista("capacidades")}
            className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline"
          >
            {datos.misiones.filter((m) => m.estado === "activa").length} watches activos · Abrir cola
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </section>

      {/* Consola de Orquestación Multi-Agente */}
      <section className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-baseline justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              Orquestador del Cerebro Central
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Enrutamiento jerárquico de Skills, obreros paralelos map_spawn, Pizarra de artefactos y Puertas Polimórficas sin sesgo fiscal
            </p>
          </div>
          <span className="text-xs font-mono text-slate-500 dark:text-slate-400 tabular-nums">
            {datos.geminiDisponible
              ? "Motor LLM servidor: gemini-4-hydrogen activo"
              : "Modo determinista local · Configura GEMINI_API_KEY para síntesis LLM"}
          </span>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          <div>
            <label htmlFor="cerebro-instruccion" className="sr-only">
              Instrucción o misión para el Cerebro Central
            </label>
            <textarea
              id="cerebro-instruccion"
              ref={preguntaInputRef}
              rows={3}
              value={pregunta}
              onChange={(e) => setPregunta(e.target.value)}
              placeholder="Ej.: Compara comprar el piso de C/ Ibiza frente a seguir de alquiler, revisa mi factura de la luz 2.0TD o analiza mis últimos análisis de sangre..."
              className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3.5 py-2.5 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-600"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-1.5">
              {MISIONES_RAPIDAS.map((m) => (
                <button
                  key={m.etiqueta}
                  type="button"
                  disabled={cargandoTurno}
                  onClick={() => handleMisionRapida(m.instruccion)}
                  className="rounded-md border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/60 hover:bg-slate-100 dark:hover:bg-slate-800 px-2.5 py-1.5 text-xs font-medium text-slate-700 dark:text-slate-300 transition-colors disabled:opacity-50"
                >
                  {m.etiqueta}
                </button>
              ))}
            </div>

            <button
              type="submit"
              disabled={cargandoTurno || !pregunta.trim()}
              className="inline-flex items-center gap-2 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 px-4 py-2 text-sm font-medium text-white transition-colors shrink-0"
            >
              {cargandoTurno ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  Coordinando agentes...
                </>
              ) : (
                <>
                  <Sparkles className="w-4 h-4" />
                  Ejecutar misión
                </>
              )}
            </button>
          </div>
        </form>

        {errorTurno && (
          <div
            role="alert"
            className="rounded-lg border border-rose-200 dark:border-rose-900/60 bg-rose-50/70 dark:bg-rose-950/30 px-4 py-3 text-xs text-rose-800 dark:text-rose-300"
          >
            <p className="font-semibold">Síntesis LLM en espera de credencial de servidor</p>
            <p className="mt-1">{errorTurno}</p>
            <p className="mt-1 text-rose-700/90 dark:text-rose-400">
              Todas las calculadoras deterministas, el enjambre map_spawn, la Bóveda LOINC/UCUM, el Sandbox de código y la cola de acciones siguen 100% operativos en las pestañas laterales.
            </p>
          </div>
        )}
      </section>

      {/* Resultado del último turno del Cerebro Central */}
      {ultimoTurno && (
        <section className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-5">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-4 border-b border-slate-200 dark:border-slate-800">
            <div>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Última misión ejecutada · {ultimoTurno.agentesEjecutados.join(" · ")}
              </p>
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100 mt-0.5">
                {ultimoTurno.pregunta}
              </h3>
            </div>
            <div className="flex items-center gap-1.5 text-xs font-mono tabular-nums text-emerald-700 dark:text-emerald-400 shrink-0">
              <ShieldCheck className="w-4 h-4" />
              <span>
                Puerta {ultimoTurno.puertaVerificacion.tipoPuerta} ·{" "}
                {ultimoTurno.puertaVerificacion.puntuacionRigor}/100
              </span>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <div className="lg:col-span-7 space-y-4">
              <MarkdownLite texto={ultimoTurno.respuestaMarkdown} />

              {ultimoTurno.fuentesWeb && ultimoTurno.fuentesWeb.length > 0 && (
                <div className="pt-3 border-t border-slate-200 dark:border-slate-800">
                  <p className="text-xs font-semibold text-slate-700 dark:text-slate-300 mb-2">
                    Fuentes web verificadas (Google Search Grounding)
                  </p>
                  <ul className="space-y-1">
                    {ultimoTurno.fuentesWeb.map((f, idx) => (
                      <li key={idx}>
                        <a
                          href={f.url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1.5 text-xs text-blue-600 dark:text-blue-400 hover:underline"
                        >
                          <ExternalLink className="w-3.5 h-3.5 shrink-0" />
                          <span>{f.titulo}</span>
                        </a>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>

            <div className="lg:col-span-5 space-y-3 border-t lg:border-t-0 lg:border-l border-slate-200 dark:border-slate-800 pt-4 lg:pt-0 lg:pl-5">
              <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                Traza de ejecución multi-agente
              </p>
              <ol className="space-y-2.5">
                {ultimoTurno.traza.map((ev) => (
                  <li key={ev.paso} className="text-xs space-y-0.5">
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="font-medium text-slate-800 dark:text-slate-200">
                        {ev.paso}. {ev.titulo}
                      </span>
                      <span className="font-mono text-slate-500 dark:text-slate-400 tabular-nums shrink-0">
                        {ev.duracionMs} ms
                      </span>
                    </div>
                    <p className="text-slate-500 dark:text-slate-400">{ev.detalle}</p>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        </section>
      )}

      {/* Dos columnas inferiores: Cola de Confirmación en 1 clic (AccionStore) + Últimos Artefactos de Pizarra */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <section className="lg:col-span-7 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex items-baseline justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Acciones propuestas listas para confirmar (Commit Gate)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                Separación estricta lectura / prepara / actúa: ningún correo, escritura local ni contratación se ejecuta sin tu confirmación
              </p>
            </div>
            <span className="text-xs font-mono text-slate-500 dark:text-slate-400 tabular-nums">
              {pendientes.length} en espera
            </span>
          </div>

          {pendientes.length === 0 ? (
            <p className="text-sm text-slate-500 dark:text-slate-400 py-4">
              No hay operaciones retenidas en la cola de confirmación.
            </p>
          ) : (
            <div className="divide-y divide-slate-200 dark:divide-slate-800">
              {pendientes.map((acc) => (
                <div key={acc.id} className="py-3.5 first:pt-0 last:pb-0 space-y-2">
                  <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                    <div className="space-y-1">
                      <p className="text-xs text-slate-500 dark:text-slate-400">
                        {acc.ambito} · Agente {acc.agente} · Capacidad {acc.capacidad}
                      </p>
                      <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
                        {acc.resumen}
                      </p>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <button
                        type="button"
                        disabled={procesandoAccionId === acc.id}
                        onClick={() => manejarAccion(acc, "confirmar")}
                        aria-label={`Confirmar acción: ${acc.resumen}`}
                        className="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 px-3 py-1.5 text-xs font-medium text-white transition-colors"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        Confirmar
                      </button>
                      <button
                        type="button"
                        disabled={procesandoAccionId === acc.id}
                        onClick={() => manejarAccion(acc, "rechazar")}
                        aria-label={`Rechazar acción: ${acc.resumen}`}
                        className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-50 px-3 py-1.5 text-xs font-medium text-slate-700 dark:text-slate-300 transition-colors"
                      >
                        <XCircle className="w-3.5 h-3.5" />
                        Descartar
                      </button>
                    </div>
                  </div>
                  <pre className="text-xs font-mono text-slate-600 dark:text-slate-400 bg-slate-50 dark:bg-slate-950 rounded-lg p-2.5 whitespace-pre-wrap break-words">
                    {JSON.stringify(acc.previsualizacion, null, 2)}
                  </pre>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="lg:col-span-5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex items-baseline justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Pizarra de Artefactos Recientes
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                Intercambio por referencia tipada sin truncar contexto
              </p>
            </div>
            <Layers className="w-4 h-4 text-slate-400" />
          </div>

          <div className="divide-y divide-slate-200 dark:divide-slate-800">
            {datos.artefactos.slice(0, 5).map((art) => (
              <div key={art.artifactId} className="py-3 first:pt-0 last:pb-0 space-y-1">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="font-mono text-xs font-medium text-blue-700 dark:text-blue-400">
                    {art.artifactId} · v{art.version}
                  </span>
                  <span className="text-xs text-slate-500 dark:text-slate-400">
                    {art.ambitoPropietario}
                    {!art.publicoEntreAgentes ? " · ACL restringido" : ""}
                  </span>
                </div>
                <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
                  {art.titulo}
                </p>
                <p className="text-xs text-slate-600 dark:text-slate-400">
                  {art.resumenCorto}
                </p>
              </div>
            ))}
          </div>

          <div className="pt-2 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <Clock className="w-3.5 h-3.5" />
              Memoria unificada: {datos.memoria.length} entradas trazadas
            </span>
            <button
              type="button"
              onClick={() => onIrAVista("misiones")}
              className="font-medium text-blue-600 dark:text-blue-400 hover:underline"
            >
              Ver Consejo y Memoria
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
