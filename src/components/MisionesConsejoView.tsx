import React, { useState } from "react";
import { BookOpen, Clock, Pause, Play, Plus, Scale, Sparkles } from "lucide-react";
import { api } from "../api";
import type { AmbitoDominio, BootstrapResponse, OpcionConsejo } from "../types";

interface Props {
  datos: BootstrapResponse;
  onRefrescar: () => Promise<void>;
}

export function MisionesConsejoView({ datos, onRefrescar }: Props) {
  // Estado nuevo vigilante recurrente
  const [tituloWatch, setTituloWatch] = useState("");
  const [objetivoWatch, setObjetivoWatch] = useState("");
  const [frecuenciaWatch, setFrecuenciaWatch] = useState("Cada 4 horas");
  const [ambitoWatch, setAmbitoWatch] = useState<AmbitoDominio>("inmobiliario");
  const [errorWatch, setErrorWatch] = useState<string | null>(null);

  // Estado deliberación en vivo del Consejo Estratégico
  const [preguntaConsejo, setPreguntaConsejo] = useState(
    "¿Debemos amortizar deuda, maximizar previsión social IRPF 2026 o reservar toda la liquidez para la entrada de vivienda?"
  );
  const [op1Titulo, setOp1Titulo] = useState("Reservar 90.570 € para compra en Retiro + aportar 5.050 € RETA/IRPF");
  const [op2Titulo, setOp2Titulo] = useState("Mantener 100% en liquidez remunerada y seguir de alquiler 18 meses");
  const [op3Titulo, setOp3Titulo] = useState("Comprar vivienda más barata en Arganzuela sin tocar colchón");
  const [deliberando, setDeliberando] = useState(false);
  const [errorConsejo, setErrorConsejo] = useState<string | null>(null);

  const sesionActiva = datos.sesionesConsejo[0];

  const crearVigilante = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorWatch(null);
    if (!tituloWatch.trim() || !objetivoWatch.trim()) {
      setErrorWatch("Indica un título y el criterio cuantitativo que debe vigilar la misión.");
      return;
    }
    await api.crearMision({
      titulo: tituloWatch.trim(),
      objetivo: objetivoWatch.trim(),
      frecuencia: frecuenciaWatch,
      ambito: ambitoWatch,
    });
    setTituloWatch("");
    setObjetivoWatch("");
    await onRefrescar();
  };

  const ejecutarCiclo = async (id: string) => {
    await api.ejecutarCicloMision(id);
    await onRefrescar();
  };

  const alternarMision = async (id: string) => {
    await api.alternarEstadoMision(id);
    await onRefrescar();
  };

  const lanzarDeliberacion = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorConsejo(null);
    const opciones: OpcionConsejo[] = [
      { id: "opt_1", titulo: op1Titulo.trim(), resumenCuantitativo: "Equilibrio compra + ahorro fiscal 43%" },
      { id: "opt_2", titulo: op2Titulo.trim(), resumenCuantitativo: "Máxima liquidez inmediata" },
      { id: "opt_3", titulo: op3Titulo.trim(), resumenCuantitativo: "Menor desembolso inicial" },
    ].filter((o) => o.titulo.length > 0);

    if (!preguntaConsejo.trim() || opciones.length < 2) {
      setErrorConsejo("Escribe una pregunta estratégica y al menos dos opciones.");
      return;
    }

    setDeliberando(true);
    try {
      await api.deliberarConsejo(preguntaConsejo.trim(), opciones);
      await onRefrescar();
    } catch (err) {
      setErrorConsejo(err instanceof Error ? err.message : "Error al deliberar en el Consejo.");
    } finally {
      setDeliberando(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* 1. Consejo Estratégico Transversal Multi-Asiento (Kemeny-Young + W de Kendall) */}
      <section className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-baseline justify-between gap-2 pb-4 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-2">
            <Scale className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Consejo Estratégico Transversal (Consenso Exacto Kemeny-Young)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                4 asientos especializados deliberan en paralelo, se auditan a ciegas en cuadrado latino y agregan rankings minimizando distancia de Kendall
              </p>
            </div>
          </div>
          {sesionActiva && (
            <span className="text-xs font-mono tabular-nums text-emerald-700 dark:text-emerald-400 shrink-0">
              W de Kendall: {sesionActiva.kendallW.toFixed(2)} · {sesionActiva.etiquetaConsenso}
            </span>
          )}
        </div>

        {sesionActiva && (
          <div className="space-y-5">
            <div className="space-y-2">
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Expediente cruzado ({sesionActiva.ambitosCruzados.join(" · ")}) · Artefactos:{" "}
                <span className="font-mono">{sesionActiva.artefactosEntradaIds.join(", ")}</span>
              </p>
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                {sesionActiva.pregunta}
              </h3>
              <p className="text-sm leading-relaxed text-slate-700 dark:text-slate-300 bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-lg p-3.5">
                <strong className="font-semibold text-slate-900 dark:text-slate-100">
                  Dictamen del Presidente ({sesionActiva.recomendacionFinalId}):{" "}
                </strong>
                {sesionActiva.sintesisPresidente}
              </p>
            </div>

            {/* Ranking de opciones por consenso Kemeny-Young */}
            <div className="space-y-2">
              <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                Orden de consenso exacto Kemeny-Young
              </p>
              <ol className="divide-y divide-slate-200 dark:divide-slate-800 border border-slate-200 dark:border-slate-800 rounded-lg">
                {sesionActiva.rankingOpcionesKemeny.map((optId, idx) => {
                  const op = sesionActiva.opciones.find((o) => o.id === optId);
                  return (
                    <li key={optId} className="px-3.5 py-2.5 flex items-baseline justify-between gap-3 text-xs">
                      <div>
                        <span className="font-mono font-semibold text-blue-700 dark:text-blue-400 mr-2">
                          #{idx + 1} [{optId}]
                        </span>
                        <span className="font-medium text-slate-900 dark:text-slate-100">
                          {op?.titulo ?? optId}
                        </span>
                        {op?.resumenCuantitativo && (
                          <span className="text-slate-500 dark:text-slate-400">
                            {" "}
                            — {op.resumenCuantitativo}
                          </span>
                        )}
                      </div>
                      <span className="font-mono text-slate-500 dark:text-slate-400 shrink-0 tabular-nums">
                        {
                          sesionActiva.propuestas.filter((p) => p.recomendacionId === optId)
                            .length
                        }
                        /{sesionActiva.propuestas.length} votos 1ª opción
                      </span>
                    </li>
                  );
                })}
              </ol>
            </div>

            {/* Tabla de los 4 asientos y sus críticas cruzadas anónimas */}
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs tabular-nums">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
                    <th className="py-2 pr-3 font-medium">Asiento del Consejo</th>
                    <th className="py-2 px-3 font-medium">Voto y Confianza</th>
                    <th className="py-2 px-3 font-medium">Argumento cuantitativo</th>
                    <th className="py-2 pl-3 font-medium">Auditoría ciega (Cuadrado Latino)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {sesionActiva.propuestas.map((prop) => {
                    const crit = sesionActiva.criticas.find((c) => c.evaluadorId === prop.asientoId);
                    return (
                      <tr key={prop.asientoId}>
                        <td className="py-3 pr-3 align-top">
                          <p className="font-semibold text-slate-900 dark:text-slate-100">
                            {prop.nombreAsiento}
                          </p>
                          <p className="text-slate-500 dark:text-slate-400">{prop.enfoque}</p>
                        </td>
                        <td className="py-3 px-3 align-top font-mono">
                          <p className="font-semibold text-blue-700 dark:text-blue-400">
                            {prop.recomendacionId}
                          </p>
                          <p className="text-slate-500 dark:text-slate-400">
                            {(prop.confianza * 100).toFixed(0)}% conf.
                          </p>
                        </td>
                        <td className="py-3 px-3 align-top text-slate-700 dark:text-slate-300">
                          {prop.razonamiento}
                        </td>
                        <td className="py-3 pl-3 align-top text-slate-600 dark:text-slate-400">
                          {crit ? (
                            <>
                              <p className="font-mono text-[11px] text-slate-500">
                                {crit.rankingEtiquetasAnonimas.join(" > ")}
                              </p>
                              <p className="mt-0.5">{crit.errorDetectadoPrincipal}</p>
                            </>
                          ) : (
                            "—"
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* Convocar nueva sesión en vivo del Consejo con Gemini */}
        <form
          onSubmit={lanzarDeliberacion}
          className="pt-4 border-t border-slate-200 dark:border-slate-800 space-y-3"
        >
          <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">
            Convocar nueva deliberación en vivo de los 4 asientos
          </p>
          <div>
            <label htmlFor="consejo-pregunta" className="sr-only">
              Pregunta estratégica para el Consejo
            </label>
            <input
              id="consejo-pregunta"
              type="text"
              value={preguntaConsejo}
              onChange={(e) => setPreguntaConsejo(e.target.value)}
              className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-2 text-xs text-slate-900 dark:text-slate-100"
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <div>
              <label htmlFor="consejo-op1" className="sr-only">
                Opción 1
              </label>
              <input
                id="consejo-op1"
                type="text"
                value={op1Titulo}
                onChange={(e) => setOp1Titulo(e.target.value)}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-1.5 text-xs text-slate-900 dark:text-slate-100"
              />
            </div>
            <div>
              <label htmlFor="consejo-op2" className="sr-only">
                Opción 2
              </label>
              <input
                id="consejo-op2"
                type="text"
                value={op2Titulo}
                onChange={(e) => setOp2Titulo(e.target.value)}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-1.5 text-xs text-slate-900 dark:text-slate-100"
              />
            </div>
            <div>
              <label htmlFor="consejo-op3" className="sr-only">
                Opción 3
              </label>
              <input
                id="consejo-op3"
                type="text"
                value={op3Titulo}
                onChange={(e) => setOp3Titulo(e.target.value)}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-1.5 text-xs text-slate-900 dark:text-slate-100"
              />
            </div>
          </div>
          <button
            type="submit"
            disabled={deliberando}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 px-3.5 py-2 text-xs font-medium text-white transition-colors"
          >
            <Sparkles className="w-3.5 h-3.5" />
            {deliberando ? "Deliberando en paralelo..." : "Deliberar nueva sesión con Gemini"}
          </button>
          {errorConsejo && (
            <p role="alert" className="text-xs text-rose-700 dark:text-rose-400">
              {errorConsejo}
            </p>
          )}
        </form>
      </section>

      {/* 2. Misiones Autónomas Recurrentes (Watches) + Memoria Unificada de 3 Orígenes */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <section className="lg:col-span-7 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Clock className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Vigilantes Autónomos y Sagas Multi-Día (Watches)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Ejecución periódica desatendida con control de presupuesto y pausa automática ante acciones externas
              </p>
            </div>
          </div>

          <div className="divide-y divide-slate-200 dark:divide-slate-800">
            {datos.misiones.map((m) => (
              <div key={m.id} className="py-3.5 first:pt-0 last:pb-0 space-y-2">
                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                  <div className="space-y-0.5">
                    <p className="text-xs font-mono text-slate-500 dark:text-slate-400 tabular-nums">
                      {m.estado.toUpperCase()} · {m.frecuencia} · {m.iteracionesCompletadas} ciclos ·{" "}
                      {m.hallazgosDetectados} hallazgos
                    </p>
                    <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                      {m.titulo}
                    </h3>
                    <p className="text-xs text-slate-600 dark:text-slate-400">{m.objetivo}</p>
                    {m.ultimoInforme && (
                      <p className="text-xs font-medium text-emerald-700 dark:text-emerald-400 pt-1">
                        {m.ultimoInforme}
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      type="button"
                      onClick={() => ejecutarCiclo(m.id)}
                      aria-label={`Ejecutar ciclo de ${m.titulo}`}
                      className="inline-flex items-center gap-1 rounded-md bg-slate-900 dark:bg-slate-100 hover:bg-slate-800 dark:hover:bg-slate-200 px-2.5 py-1.5 text-xs font-medium text-white dark:text-slate-900 transition-colors"
                    >
                      <Play className="w-3.5 h-3.5" />
                      Ejecutar ciclo
                    </button>
                    <button
                      type="button"
                      onClick={() => alternarMision(m.id)}
                      aria-label={`${m.estado === "pausada" ? "Reanudar" : "Pausar"} ${m.titulo}`}
                      className="inline-flex items-center gap-1 rounded-md border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 px-2.5 py-1.5 text-xs font-medium text-slate-700 dark:text-slate-300 transition-colors"
                    >
                      <Pause className="w-3.5 h-3.5" />
                      {m.estado === "pausada" ? "Reanudar" : "Pausar"}
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>

          <form
            onSubmit={crearVigilante}
            className="pt-4 border-t border-slate-200 dark:border-slate-800 space-y-2.5"
          >
            <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">
              Crear nuevo vigilante recurrente
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <div>
                <label htmlFor="watch-titulo" className="sr-only">
                  Título del vigilante
                </label>
                <input
                  id="watch-titulo"
                  type="text"
                  placeholder="Ej.: Alerta bajada Euríbor < 2,15%"
                  value={tituloWatch}
                  onChange={(e) => setTituloWatch(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-1.5 text-xs text-slate-900 dark:text-slate-100"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label htmlFor="watch-ambito" className="sr-only">
                    Ámbito del vigilante
                  </label>
                  <select
                    id="watch-ambito"
                    value={ambitoWatch}
                    onChange={(e) => setAmbitoWatch(e.target.value as AmbitoDominio)}
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-1.5 text-xs text-slate-900 dark:text-slate-100"
                  >
                    <option value="inmobiliario">inmobiliario</option>
                    <option value="energia">energia</option>
                    <option value="salud">salud</option>
                    <option value="finanzas">finanzas</option>
                    <option value="fiscal">fiscal</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="watch-frecuencia" className="sr-only">
                    Frecuencia
                  </label>
                  <select
                    id="watch-frecuencia"
                    value={frecuenciaWatch}
                    onChange={(e) => setFrecuenciaWatch(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-1.5 text-xs text-slate-900 dark:text-slate-100"
                  >
                    <option value="Cada 2 horas">Cada 2 horas</option>
                    <option value="Cada 4 horas">Cada 4 horas</option>
                    <option value="Diaria 08:00">Diaria 08:00</option>
                  </select>
                </div>
              </div>
            </div>
            <div className="flex gap-2">
              <label htmlFor="watch-objetivo" className="sr-only">
                Regla u objetivo cuantitativo
              </label>
              <input
                id="watch-objetivo"
                type="text"
                placeholder="Condición cuantitativa de disparo y acción a proponer..."
                value={objetivoWatch}
                onChange={(e) => setObjetivoWatch(e.target.value)}
                className="flex-1 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-1.5 text-xs text-slate-900 dark:text-slate-100"
              />
              <button
                type="submit"
                className="inline-flex items-center gap-1 rounded-lg bg-blue-600 hover:bg-blue-700 px-3.5 py-1.5 text-xs font-medium text-white shrink-0"
              >
                <Plus className="w-3.5 h-3.5" />
                Activar watch
              </button>
            </div>
            {errorWatch && (
              <p role="alert" className="text-xs text-rose-700 dark:text-rose-400">
                {errorWatch}
              </p>
            )}
          </form>
        </section>

        {/* Memoria Unificada de 3 Orígenes */}
        <section className="lg:col-span-5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <BookOpen className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Memoria Unificada (3 Orígenes Explícitos)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Distingue lo dicho por ti, lo extraído de documentos y las conclusiones de agentes
              </p>
            </div>
          </div>

          <div className="divide-y divide-slate-200 dark:divide-slate-800">
            {datos.memoria.map((mem) => (
              <div key={mem.id} className="py-3 first:pt-0 last:pb-0 space-y-1 text-xs">
                <div className="flex items-baseline justify-between gap-2 font-mono">
                  <span
                    className={
                      mem.origen === "dicho_por_usuario"
                        ? "font-semibold text-blue-700 dark:text-blue-400"
                        : mem.origen === "hecho_documento"
                          ? "font-semibold text-emerald-700 dark:text-emerald-400"
                          : "font-semibold text-amber-700 dark:text-amber-400"
                    }
                  >
                    {mem.origen}
                  </span>
                  <span className="text-slate-500 dark:text-slate-400">{mem.ambito}</span>
                </div>
                <p className="text-slate-800 dark:text-slate-200 leading-relaxed">{mem.texto}</p>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  Fuente: {mem.citaFuente}
                  {mem.artefactoVinculadoId ? ` · ${mem.artefactoVinculadoId}` : ""}
                </p>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
