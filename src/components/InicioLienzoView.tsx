import React, { useRef, useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FileUp,
  Loader2,
  Send,
} from "lucide-react";
import { api } from "../api";
import { LiveCanvasPanel, type ModoLienzo } from "./LiveCanvasPanel";
import type {
  BootstrapResponse,
  RespuestaTurnoCerebro,
  ResultadoIngestaDocumento,
} from "../types";

const CONSULTAS_SUGERIDAS: Array<{ etiqueta: string; prompt: string; modo: ModoLienzo }> = [
  {
    etiqueta: "Comparar pisos en Madrid vs seguir de alquiler",
    prompt:
      "Compara mis pisos finalistas en Madrid (C/ Ibiza y C/ Trafalgar) frente a seguir de alquiler con mis 138.000 € de liquidez e ITP del 6%.",
    modo: "patrimonio",
  },
  {
    etiqueta: "Auditar factura de luz 2.0TD y bajar potencia",
    prompt:
      "Audita mi curva eléctrica 2.0TD (CUPS ES0021000014892301QZ), dime cuánto ahorro bajando potencia P1 y qué tarifa CNMC 2026 me conviene.",
    modo: "energia",
  },
  {
    etiqueta: "Cruzar analíticas de Ferritina, TSH y Vitamina D",
    prompt:
      "Analiza la evolución 2023-2026 de mi Ferritina, TSH y Vitamina D en la Bóveda de Salud y prepara preguntas concretas para el endocrino.",
    modo: "salud",
  },
  {
    etiqueta: "Exprimir deducciones IRPF y RETA antes del 31/12",
    prompt:
      "Calcula mi cuota IRPF 2026 en Madrid y cuánto ahorro fiscal directo consigo aportando al plan de previsión individual y RETA antes de fin de año.",
    modo: "patrimonio",
  },
];

function inferirModoPorCita(citaId: string): ModoLienzo {
  if (citaId.startsWith("CE")) return "energia";
  if (citaId.startsWith("CS") || citaId.startsWith("CD")) return "salud";
  if (citaId.startsWith("CI") || citaId.startsWith("CN")) return "vivienda";
  return "patrimonio";
}

function TextoConCitasInteractivas({
  markdown,
  onSeleccionarCita,
}: {
  markdown: string;
  onSeleccionarCita: (citaId: string) => void;
}) {
  const bloques = markdown.split(/\n{2,}/).filter(Boolean);

  const renderFragmentos = (linea: string) => {
    // Divide conservando patrones [CI1], `[CE3]`, **negrita**
    const limpio = linea.replace(/`(\[[A-Z]{1,3}\d+\])`/g, "$1");
    const tokens = limpio.split(/(\[[A-Z]{1,3}\d+\]|\*\*[^*]+\*\*)/g);
    return tokens.map((tok, i) => {
      const matchCita = tok.match(/^\[([A-Z]{1,3}\d+)\]$/);
      if (matchCita) {
        const id = matchCita[1];
        return (
          <button
            key={`${id}-${i}`}
            type="button"
            onClick={() => onSeleccionarCita(id)}
            title={`Inspeccionar cifra verificada ${id} en el Lienzo`}
            className="mx-0.5 inline-flex items-center px-1.5 py-0.5 rounded text-[11px] font-mono font-semibold text-blue-700 dark:text-blue-300 bg-blue-50 hover:bg-blue-100 dark:bg-blue-950/60 dark:hover:bg-blue-900/60 transition-colors cursor-pointer"
          >
            [{id}]
          </button>
        );
      }
      if (tok.startsWith("**") && tok.endsWith("**")) {
        return (
          <strong key={i} className="font-semibold text-slate-900 dark:text-slate-100">
            {tok.slice(2, -2).replace(/`/g, "")}
          </strong>
        );
      }
      return <React.Fragment key={i}>{tok.replace(/`/g, "")}</React.Fragment>;
    });
  };

  return (
    <div className="space-y-2.5 text-sm leading-relaxed text-slate-700 dark:text-slate-300">
      {bloques.map((b, idx) => {
        const t = b.trim();
        if (t.startsWith("### ") || t.startsWith("## ")) {
          return (
            <h4
              key={idx}
              className="text-sm font-semibold text-slate-900 dark:text-slate-100 pt-1"
            >
              {t.replace(/^#{2,3}\s+/, "")}
            </h4>
          );
        }
        if (t.startsWith("- ")) {
          const items = t.split(/\n-\s+/).map((it) => it.replace(/^-\s+/, ""));
          return (
            <ul key={idx} className="space-y-2 list-disc pl-4">
              {items.map((it, k) => (
                <li key={k}>{renderFragmentos(it)}</li>
              ))}
            </ul>
          );
        }
        return <p key={idx}>{renderFragmentos(t)}</p>;
      })}
    </div>
  );
}

export function InicioLienzoView({
  datos,
  preguntaInputRef,
  onConsultarCerebro,
  cargandoTurno,
  errorTurno,
  onRefrescar,
  onIrAVista,
}: {
  datos: BootstrapResponse;
  preguntaInputRef: React.RefObject<HTMLTextAreaElement | null>;
  onConsultarCerebro: (pregunta: string) => Promise<void>;
  cargandoTurno: boolean;
  errorTurno: string | null;
  onRefrescar: () => Promise<void>;
  onIrAVista: (vista: "autorizaciones" | "patrimonio" | "salud" | "consejo") => void;
}) {
  const [borradorPregunta, setBorradorPregunta] = useState("");
  const [modoLienzo, setModoLienzo] = useState<ModoLienzo>("patrimonio");
  const [cifraResaltadaId, setCifraResaltadaId] = useState<string | null>(null);
  const [trazaAbiertaId, setTrazaAbiertaId] = useState<string | null>(null);
  const [arrastrandoArchivo, setArrastrandoArchivo] = useState(false);
  const [ingiriendoDoc, setIngiriendoDoc] = useState(false);
  const [errorDoc, setErrorDoc] = useState<string | null>(null);
  const [docReciente, setDocReciente] = useState<ResultadoIngestaDocumento | null>(
    datos.documentosIngeridos[0] ?? null
  );

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const pendientes = datos.acciones.filter((a) => a.estado === "pendiente");
  const turnosCronologicos: RespuestaTurnoCerebro[] = [...datos.historialTurnos].reverse();

  const enviarConsulta = async (texto?: string, modoSugerido?: ModoLienzo) => {
    const limpio = (texto ?? borradorPregunta).trim();
    if (!limpio || cargandoTurno) return;
    if (modoSugerido) setModoLienzo(modoSugerido);
    if (!texto) setBorradorPregunta("");
    await onConsultarCerebro(limpio);
  };

  const ingerirPreset = async (preset: "factura_20td" | "analitica_sangre" | "nota_simple_ibiza") => {
    setIngiriendoDoc(true);
    setErrorDoc(null);
    try {
      const res = await api.ingerirDocumento({ preset });
      setDocReciente(res.resultado);
      setModoLienzo("documento");
      await onRefrescar();
    } catch (err) {
      setErrorDoc(err instanceof Error ? err.message : "Error al analizar documento.");
    } finally {
      setIngiriendoDoc(false);
    }
  };

  const procesarArchivoSubido = async (file: File) => {
    setIngiriendoDoc(true);
    setErrorDoc(null);
    try {
      let contenidoTexto = "";
      if (
        file.type.startsWith("text/") ||
        /\.(csv|txt|md|json)$/i.test(file.name)
      ) {
        contenidoTexto = (await file.text()).slice(0, 6000);
      }
      const res = await api.ingerirDocumento({
        nombreArchivo: file.name,
        contenidoTexto,
      });
      setDocReciente(res.resultado);
      setModoLienzo("documento");
      await onRefrescar();
    } catch (err) {
      setErrorDoc(err instanceof Error ? err.message : "No se pudo procesar el archivo.");
    } finally {
      setIngiriendoDoc(false);
    }
  };

  const handleSeleccionarCita = (id: string) => {
    setCifraResaltadaId(id);
    setModoLienzo(inferirModoPorCita(id));
  };

  return (
    <div className="space-y-6">
      {/* Franja ejecutiva de pulso matinal (sin tarjetas anidadas ni píldoras estáticas) */}
      <section className="rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] px-5 py-4 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-0.5">
          <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100 text-balance">
            Buenos días, {datos.gemelo.titular.nombre.split(" ")[0]}
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400 tabular-nums">
            Liquidez disponible {datos.gemelo.finanzasFiscal.ahorroLiquidoDisponible.toLocaleString("es-ES")} € ·
            Ahorro eléctrico detectado +{datos.simulacionLuz.mejorOferta.ahorroAnualEur.toFixed(0)} €/año ·
            Margen fiscal +{datos.simulacionFiscal.ahorroPotencialPlanPensionesEur.toFixed(0)} €/año
          </p>
        </div>

        {pendientes.length > 0 && (
          <button
            type="button"
            onClick={() => onIrAVista("autorizaciones")}
            className="inline-flex items-center gap-2 rounded-lg border border-amber-300/80 dark:border-amber-800 bg-amber-50/80 dark:bg-amber-950/30 px-3.5 py-2 text-xs font-medium text-amber-900 dark:text-amber-200 hover:bg-amber-100/80 dark:hover:bg-amber-950/50 transition-colors whitespace-nowrap shrink-0"
          >
            <span>▲ {pendientes.length} autorizaciones esperando tu visto bueno</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        )}
      </section>

      {/* Split-Screen Principal: Hilo Conversacional (Izquierda) + Lienzo Vivo (Derecha) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        {/* Columna Izquierda (5 cols): Conversación multi-turno + Ingesta Multimodal */}
        <section
          aria-label="Conversación con tu asistente cognitivo"
          className="xl:col-span-5 rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] flex flex-col divide-y divide-slate-200/80 dark:divide-slate-800"
        >
          {/* Hilo de mensajes */}
          <div className="p-5 space-y-6 max-h-[620px] overflow-y-auto">
            {turnosCronologicos.map((turno) => {
              const trazaAbierta = trazaAbiertaId === turno.id;
              return (
                <article key={turno.id} className="space-y-3">
                  {/* Pregunta del usuario */}
                  <div className="flex justify-end">
                    <div className="max-w-[90%] rounded-xl bg-slate-100 dark:bg-slate-800/90 px-4 py-2.5 text-sm text-slate-900 dark:text-slate-100">
                      {turno.pregunta}
                    </div>
                  </div>

                  {/* Respuesta sintetizada y verificada */}
                  <div className="space-y-2.5">
                    <TextoConCitasInteractivas
                      markdown={turno.respuestaMarkdown}
                      onSeleccionarCita={handleSeleccionarCita}
                    />

                    {/* Metadatos limpios sin píldoras estáticas + botón desplegable de pasos */}
                    <div className="pt-1 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500 dark:text-slate-400">
                      <span className="tabular-nums">
                        ✓ Verificación {turno.puertaVerificacion.puntuacionRigor}/100 ·{" "}
                        {turno.agentesEjecutados.length} especialistas ·{" "}
                        {turno.puertaVerificacion.cifrasAuditadas} cifras auditadas
                      </span>
                      <button
                        type="button"
                        aria-expanded={trazaAbierta}
                        onClick={() => setTrazaAbiertaId(trazaAbierta ? null : turno.id)}
                        className="inline-flex items-center gap-1 text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200 font-medium whitespace-nowrap shrink-0"
                      >
                        <span>Cómo se calculó</span>
                        {trazaAbierta ? (
                          <ChevronUp className="w-3.5 h-3.5" />
                        ) : (
                          <ChevronDown className="w-3.5 h-3.5" />
                        )}
                      </button>
                    </div>

                    {trazaAbierta && (
                      <ol className="pt-2 pl-4 border-t border-slate-100 dark:border-slate-800/80 space-y-1.5 text-xs text-slate-600 dark:text-slate-400 list-decimal">
                        {turno.traza.map((paso) => (
                          <li key={paso.paso} className="tabular-nums">
                            <span className="font-medium text-slate-800 dark:text-slate-200">
                              {paso.titulo}:
                            </span>{" "}
                            {paso.detalle} ({paso.duracionMs} ms)
                          </li>
                        ))}
                      </ol>
                    )}
                  </div>
                </article>
              );
            })}

            {/* Stepper en vivo mientras se ejecuta un nuevo turno */}
            {cargandoTurno && (
              <div
                role="status"
                aria-live="polite"
                className="py-3 px-4 rounded-lg bg-slate-50 dark:bg-slate-900 space-y-2 text-xs text-slate-600 dark:text-slate-300"
              >
                <div className="flex items-center gap-2 font-medium text-slate-900 dark:text-slate-100">
                  <Loader2 className="w-4 h-4 animate-spin text-blue-600" />
                  <span>Coordinando especialistas y auditando cifras en tiempo real...</span>
                </div>
                <p className="text-slate-500 dark:text-slate-400">
                  1. Selección de habilidades → 2. Cálculo paralelo → 3. Puerta de rigor normativo/clínico
                </p>
              </div>
            )}

            {errorTurno && (
              <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">
                ✖ {errorTurno}
              </p>
            )}
          </div>

          {/* Zona Multimodal Drag & Drop + Ejemplos en 1 clic */}
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setArrastrandoArchivo(true);
            }}
            onDragLeave={() => setArrastrandoArchivo(false)}
            onDrop={(e) => {
              e.preventDefault();
              setArrastrandoArchivo(false);
              const f = e.dataTransfer.files?.[0];
              if (f) void procesarArchivoSubido(f);
            }}
            className={`px-5 py-3.5 transition-colors ${
              arrastrandoArchivo
                ? "bg-blue-50/70 dark:bg-blue-950/30"
                : "bg-slate-50/60 dark:bg-slate-900/40"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
                <FileUp className="w-4 h-4 text-slate-400 shrink-0" />
                <span>Ingesta tabular (PDF, factura, analítica, CSV):</span>
              </div>
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,.png,.jpg,.jpeg,.csv,.txt,.md"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void procesarArchivoSubido(f);
                  e.target.value = "";
                }}
                className="hidden"
                id="input-ingesta-multimodal"
              />
              <label
                htmlFor="input-ingesta-multimodal"
                className="text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline cursor-pointer whitespace-nowrap shrink-0"
              >
                {ingiriendoDoc ? "Procesando layout..." : "Subir archivo"}
              </label>
            </div>

            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                disabled={ingiriendoDoc}
                onClick={() => void ingerirPreset("factura_20td")}
                className="px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-xs text-slate-700 dark:text-slate-200 hover:border-blue-500 transition-colors whitespace-nowrap shrink-0"
              >
                Probar Factura 2.0TD
              </button>
              <button
                type="button"
                disabled={ingiriendoDoc}
                onClick={() => void ingerirPreset("analitica_sangre")}
                className="px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-xs text-slate-700 dark:text-slate-200 hover:border-blue-500 transition-colors whitespace-nowrap shrink-0"
              >
                Probar Analítica Sangre
              </button>
              <button
                type="button"
                disabled={ingiriendoDoc}
                onClick={() => void ingerirPreset("nota_simple_ibiza")}
                className="px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-xs text-slate-700 dark:text-slate-200 hover:border-blue-500 transition-colors whitespace-nowrap shrink-0"
              >
                Probar Nota Simple C/ Ibiza
              </button>
            </div>

            {errorDoc && (
              <p role="alert" className="mt-1.5 text-xs text-rose-600 dark:text-rose-400">
                {errorDoc}
              </p>
            )}
          </div>

          {/* Compositor de consulta + sugerencias en lenguaje cotidiano */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void enviarConsulta();
            }}
            className="p-4 space-y-3"
          >
            <label htmlFor="compositor-cerebro" className="sr-only">
              Escribe tu consulta o tarea
            </label>
            <textarea
              id="compositor-cerebro"
              ref={preguntaInputRef}
              rows={2}
              value={borradorPregunta}
              onChange={(e) => setBorradorPregunta(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void enviarConsulta();
                }
              }}
              placeholder="Pregunta sobre tus pisos, hipoteca, factura 2.0TD, impuestos o analíticas..."
              className="w-full resize-none rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/70 dark:bg-slate-900 px-3.5 py-2.5 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-600"
            />

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap gap-1.5">
                {CONSULTAS_SUGERIDAS.slice(0, 2).map((sug) => (
                  <button
                    key={sug.etiqueta}
                    type="button"
                    onClick={() => void enviarConsulta(sug.prompt, sug.modo)}
                    className="px-2.5 py-1 rounded-md bg-slate-100 dark:bg-slate-800 hover:bg-slate-200/70 dark:hover:bg-slate-700 text-xs text-slate-700 dark:text-slate-300 transition-colors truncate max-w-[230px]"
                  >
                    {sug.etiqueta}
                  </button>
                ))}
              </div>

              <button
                type="submit"
                disabled={cargandoTurno || !borradorPregunta.trim()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 px-4 py-2 text-xs font-medium text-white transition-colors whitespace-nowrap shrink-0"
              >
                <Send className="w-3.5 h-3.5" />
                <span>Consultar</span>
              </button>
            </div>
          </form>
        </section>

        {/* Columna Derecha (7 cols): Lienzo Vivo Sincronizado */}
        <div className="xl:col-span-7 space-y-4">
          <LiveCanvasPanel
            datos={datos}
            modo={modoLienzo}
            onCambiarModo={setModoLienzo}
            cifraResaltadaId={cifraResaltadaId}
            documentoReciente={docReciente}
            onIrAVistaCompleta={onIrAVista}
          />

          {/* Objetivos activos del Gemelo Digital en una tabla limpia de única elevación */}
          <section className="rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-3">
            <div className="flex items-baseline justify-between gap-2">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                Objetivos vitales en seguimiento
              </h3>
              <span className="text-xs text-slate-500 dark:text-slate-400">
                Sincronizados con tus radares autónomos
              </span>
            </div>

            <div className="divide-y divide-slate-200/70 dark:divide-slate-800">
              {datos.gemelo.objetivosActivos.map((obj) => (
                <div
                  key={obj.id}
                  className="py-3 first:pt-1 last:pb-0 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                >
                  <div className="space-y-0.5 min-w-0">
                    <p className="text-xs font-medium text-slate-900 dark:text-slate-100 flex items-center gap-1.5">
                      <CheckCircle2 className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 shrink-0" />
                      <span className="truncate">{obj.titulo}</span>
                    </p>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400 pl-5">
                      Ámbitos: {obj.ambitos.join(" · ")} · Prioridad {obj.prioridad}
                    </p>
                  </div>

                  <div className="flex items-center gap-2.5 shrink-0 pl-5 sm:pl-0">
                    <div className="w-24 h-1.5 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
                      <div
                        style={{ width: `${obj.progresoPct}%` }}
                        className="h-full bg-blue-600 dark:bg-blue-400"
                      />
                    </div>
                    <span className="text-xs font-mono tabular-nums text-slate-600 dark:text-slate-300 w-9 text-right">
                      {obj.progresoPct}%
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
