import React, { useState } from "react";
import { Pause, Play, Plus, RefreshCw, Scale, Search } from "lucide-react";
import { api } from "../api";
import { CouncilConsensusRing } from "./charts/InteractiveCharts";
import type { AmbitoDominio, BootstrapResponse, OrigenMemoria } from "../types";

export function RadaresConsejoView({
  datos,
  onRefrescar,
}: {
  datos: BootstrapResponse;
  onRefrescar: () => Promise<void>;
}) {
  const sesiones = datos.sesionesConsejo;
  const [sesionActivaId, setSesionActivaId] = useState<string>(sesiones[0]?.id ?? "");

  // Deliberación nueva en el Consejo Trimodal
  const [mostrarFormConsejo, setMostrarFormConsejo] = useState(false);
  const [preguntaConsejo, setPreguntaConsejo] = useState(
    "¿Amortizo anticipadamente 25.000 € de hipoteca o los invierto maximizando antes mi tope de plan de previsión IRPF/RETA?"
  );
  const [opcionA, setOpcionA] = useState("Cubrir tope plan previsión (5.750 €) + cartera indexada (19.250 €)");
  const [opcionB, setOpcionB] = useState("Amortizar 25.000 € reduciendo plazo hipotecario");
  const [opcionC, setOpcionC] = useState("Mantener los 25.000 € en liquidez remunerada 3,1% TAE");
  const [deliberando, setDeliberando] = useState(false);
  const [errorConsejo, setErrorConsejo] = useState<string | null>(null);

  // Radares autónomos (Watches)
  const [mostrarFormRadar, setMostrarFormRadar] = useState(false);
  const [tituloRadar, setTituloRadar] = useState("Centinela de bajada Euríbor y subrogación sin comisión");
  const [objetivoRadar, setObjetivoRadar] = useState(
    "Vigilar diariamente ofertas hipotecarias fijas < 2,45% TIN y avisar cuando el ahorro neto supere 90 €/mes."
  );
  const [frecuenciaRadar, setFrecuenciaRadar] = useState("Diaria 08:30");
  const [ambitoRadar, setAmbitoRadar] = useState<AmbitoDominio>("finanzas");
  const [ejecutandoRadarId, setEjecutandoRadarId] = useState<string | null>(null);

  // Filtro de Memoria Bitemporal (3 orígenes explícitos)
  const [filtroOrigen, setFiltroOrigen] = useState<"todos" | OrigenMemoria>("todos");
  const [busquedaMemoria, setBusquedaMemoria] = useState("");

  const sesionActiva =
    sesiones.find((s) => s.id === sesionActivaId) ?? sesiones[0];

  const handleConvocarConsejo = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorConsejo(null);
    const opcionesLimpias = [opcionA, opcionB, opcionC]
      .map((t, idx) => ({
        id: `op_${idx + 1}`,
        titulo: t.trim(),
        resumenCuantitativo: `Alternativa ${idx + 1} evaluada frente a liquidez e impuestos del Gemelo Digital`,
      }))
      .filter((o) => o.titulo.length > 0);

    if (!preguntaConsejo.trim() || opcionesLimpias.length < 2) {
      setErrorConsejo("Escribe la cuestión estratégica y al menos dos alternativas.");
      return;
    }

    setDeliberando(true);
    try {
      const res = await api.deliberarConsejo(preguntaConsejo, opcionesLimpias);
      setSesionActivaId(res.sesion.id);
      setMostrarFormConsejo(false);
      await onRefrescar();
    } catch (err) {
      setErrorConsejo(err instanceof Error ? err.message : "Error al deliberar en el Consejo.");
    } finally {
      setDeliberando(false);
    }
  };

  const handleCrearRadar = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tituloRadar.trim() || !objetivoRadar.trim()) return;
    await api.crearMision({
      titulo: tituloRadar.trim(),
      objetivo: objetivoRadar.trim(),
      frecuencia: frecuenciaRadar,
      ambito: ambitoRadar,
    });
    setMostrarFormRadar(false);
    await onRefrescar();
  };

  const handleEjecutarCiclo = async (id: string) => {
    setEjecutandoRadarId(id);
    try {
      await api.ejecutarCicloMision(id);
      await onRefrescar();
    } finally {
      setEjecutandoRadarId(null);
    }
  };

  const handleAlternarRadar = async (id: string) => {
    await api.alternarEstadoMision(id);
    await onRefrescar();
  };

  const memoriaFiltrada = datos.memoria.filter((m) => {
    if (filtroOrigen !== "todos" && m.origen !== filtroOrigen) return false;
    if (
      busquedaMemoria.trim() &&
      !`${m.texto} ${m.citaFuente} ${m.ambito}`
        .toLowerCase()
        .includes(busquedaMemoria.trim().toLowerCase())
    ) {
      return false;
    }
    return true;
  });

  return (
    <div className="space-y-6">
      {/* 1. Mesa del Consejo Estratégico Trimodal (Kendall W + Kemeny-Young + 4 Asientos) */}
      <section className="rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-slate-200/80 dark:border-slate-800">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2">
              <Scale className="w-4 h-4 text-blue-600 dark:text-blue-400 shrink-0" />
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Consejo Estratégico Transversal
              </h2>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Cuatro perspectivas enfrentadas (con crítica anónima y Abogado del Diablo) agregadas por consenso Kemeny-Young.
            </p>
          </div>

          <div className="flex items-center gap-2">
            {sesiones.length > 1 && (
              <select
                aria-label="Seleccionar sesión del consejo"
                value={sesionActiva?.id ?? ""}
                onChange={(e) => setSesionActivaId(e.target.value)}
                className="rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-1.5 text-xs text-slate-800 dark:text-slate-200 max-w-[240px]"
              >
                {sesiones.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.pregunta.slice(0, 52)}...
                  </option>
                ))}
              </select>
            )}

            <button
              type="button"
              onClick={() => setMostrarFormConsejo((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 px-3.5 py-1.5 text-xs font-medium text-white transition-colors whitespace-nowrap shrink-0"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Convocar deliberación</span>
            </button>
          </div>
        </div>

        {mostrarFormConsejo && (
          <form
            onSubmit={handleConvocarConsejo}
            className="pb-5 border-b border-slate-200/80 dark:border-slate-800 space-y-3 text-xs"
          >
            <div>
              <label htmlFor="consejo-pregunta" className="block mb-1 font-medium text-slate-700 dark:text-slate-300">
                Decisión cruzada a deliberar
              </label>
              <input
                id="consejo-pregunta"
                type="text"
                value={preguntaConsejo}
                onChange={(e) => setPreguntaConsejo(e.target.value)}
                className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-2 text-slate-900 dark:text-slate-100"
              />
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <label htmlFor="consejo-op-a" className="block mb-1 text-slate-600 dark:text-slate-400">
                  Opción 1
                </label>
                <input
                  id="consejo-op-a"
                  type="text"
                  value={opcionA}
                  onChange={(e) => setOpcionA(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-1.5 text-slate-900 dark:text-slate-100"
                />
              </div>
              <div>
                <label htmlFor="consejo-op-b" className="block mb-1 text-slate-600 dark:text-slate-400">
                  Opción 2
                </label>
                <input
                  id="consejo-op-b"
                  type="text"
                  value={opcionB}
                  onChange={(e) => setOpcionB(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-1.5 text-slate-900 dark:text-slate-100"
                />
              </div>
              <div>
                <label htmlFor="consejo-op-c" className="block mb-1 text-slate-600 dark:text-slate-400">
                  Opción 3
                </label>
                <input
                  id="consejo-op-c"
                  type="text"
                  value={opcionC}
                  onChange={(e) => setOpcionC(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-1.5 text-slate-900 dark:text-slate-100"
                />
              </div>
            </div>

            {errorConsejo && (
              <p role="alert" className="text-rose-600 dark:text-rose-400">
                {errorConsejo}
              </p>
            )}

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setMostrarFormConsejo(false)}
                className="px-3 py-1.5 rounded-md text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={deliberando}
                className="px-4 py-1.5 rounded-md bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white font-medium"
              >
                {deliberando ? "Deliberando en 3 rondas..." : "Iniciar deliberación"}
              </button>
            </div>
          </form>
        )}

        {sesionActiva && (
          <div className="space-y-5">
            <div className="space-y-2">
              <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                {sesionActiva.pregunta}
              </p>
              <p className="text-xs leading-relaxed text-slate-600 dark:text-slate-300">
                {sesionActiva.sintesisPresidente}
              </p>
            </div>

            <CouncilConsensusRing
              kendallW={sesionActiva.kendallW}
              opciones={sesionActiva.opciones}
              rankingKemeny={sesionActiva.rankingOpcionesKemeny}
              propuestas={sesionActiva.propuestas}
            />

            {/* Los 4 asientos separados por líneas limpias en cuadrícula */}
            <div className="pt-4 border-t border-slate-200/80 dark:border-slate-800 grid grid-cols-1 md:grid-cols-2 gap-6">
              {sesionActiva.propuestas.map((prop) => {
                const opVotada = sesionActiva.opciones.find((o) => o.id === prop.recomendacionId);
                const esAbogadoDiablo = prop.asientoId === "abogado_diablo";
                return (
                  <div key={prop.asientoId} className="space-y-1.5 text-xs">
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="font-semibold text-slate-900 dark:text-slate-100">
                        {prop.nombreAsiento}
                      </span>
                      <span className="font-mono tabular-nums text-slate-500 dark:text-slate-400">
                        Confianza {(prop.confianza * 100).toFixed(0)}%
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      {esAbogadoDiablo ? "▲ Stress-test obligatorio · " : "● Voto: "}
                      <span className="font-medium text-slate-700 dark:text-slate-300">
                        {opVotada?.titulo ?? prop.recomendacionId}
                      </span>
                    </p>
                    <p className="leading-relaxed text-slate-700 dark:text-slate-300">
                      {prop.razonamiento}
                    </p>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </section>

      {/* 2. Radares Autónomos (Watches) + 3. Memoria Bitemporal de 3 Orígenes */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        {/* Radares Autónomos */}
        <section className="xl:col-span-6 rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-4">
          <div className="flex items-center justify-between gap-2 pb-3 border-b border-slate-200/80 dark:border-slate-800">
            <div>
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                Radares autónomos en segundo plano
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Vigilan portales, plazos y tarifas por ti sin saturarte de avisos irrelevantes
              </p>
            </div>
            <button
              type="button"
              onClick={() => setMostrarFormRadar((v) => !v)}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 dark:border-slate-700 px-2.5 py-1.5 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 whitespace-nowrap shrink-0"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Nuevo radar</span>
            </button>
          </div>

          {mostrarFormRadar && (
            <form
              onSubmit={handleCrearRadar}
              className="pb-4 border-b border-slate-200/80 dark:border-slate-800 space-y-3 text-xs"
            >
              <div>
                <label htmlFor="radar-titulo" className="block mb-1 font-medium text-slate-700 dark:text-slate-300">
                  Nombre del radar
                </label>
                <input
                  id="radar-titulo"
                  type="text"
                  value={tituloRadar}
                  onChange={(e) => setTituloRadar(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-1.5 text-slate-900 dark:text-slate-100"
                />
              </div>
              <div>
                <label htmlFor="radar-objetivo" className="block mb-1 font-medium text-slate-700 dark:text-slate-300">
                  Condición de disparo
                </label>
                <textarea
                  id="radar-objetivo"
                  rows={2}
                  value={objetivoRadar}
                  onChange={(e) => setObjetivoRadar(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-1.5 text-slate-900 dark:text-slate-100"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="radar-frecuencia" className="block mb-1 text-slate-600 dark:text-slate-400">
                    Frecuencia
                  </label>
                  <input
                    id="radar-frecuencia"
                    type="text"
                    value={frecuenciaRadar}
                    onChange={(e) => setFrecuenciaRadar(e.target.value)}
                    className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-1.5 text-slate-900 dark:text-slate-100"
                  />
                </div>
                <div>
                  <label htmlFor="radar-ambito" className="block mb-1 text-slate-600 dark:text-slate-400">
                    Ámbito
                  </label>
                  <select
                    id="radar-ambito"
                    value={ambitoRadar}
                    onChange={(e) => setAmbitoRadar(e.target.value as AmbitoDominio)}
                    className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-1.5 text-slate-900 dark:text-slate-100"
                  >
                    <option value="inmobiliario">Inmobiliario</option>
                    <option value="finanzas">Hipoteca y Finanzas</option>
                    <option value="energia">Energía 2.0TD</option>
                    <option value="fiscal">Fiscalidad</option>
                    <option value="salud">Salud</option>
                  </select>
                </div>
              </div>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setMostrarFormRadar(false)}
                  className="px-3 py-1.5 rounded-md text-slate-600 dark:text-slate-400"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  className="px-3.5 py-1.5 rounded-md bg-blue-600 text-white font-medium"
                >
                  Activar radar
                </button>
              </div>
            </form>
          )}

          <div className="divide-y divide-slate-200/70 dark:divide-slate-800">
            {datos.misiones.map((mis) => {
              const pausada = mis.estado === "pausada";
              return (
                <div key={mis.id} className="py-3.5 first:pt-0 last:pb-0 space-y-2 text-xs">
                  <div className="flex items-start justify-between gap-3">
                    <div className="space-y-0.5">
                      <p className="font-semibold text-slate-900 dark:text-slate-100">
                        {mis.titulo}
                      </p>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400 tabular-nums">
                        {pausada ? "⏸ Pausado" : "● Activo"} · {mis.frecuencia} ·{" "}
                        {mis.iteracionesCompletadas} ciclos · {mis.hallazgosDetectados} hallazgos
                      </p>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        aria-label={`Ejecutar ciclo ahora en ${mis.titulo}`}
                        disabled={ejecutandoRadarId === mis.id}
                        onClick={() => void handleEjecutarCiclo(mis.id)}
                        className="inline-flex items-center gap-1 rounded-md border border-slate-200 dark:border-slate-700 px-2.5 py-1 text-[11px] font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 whitespace-nowrap"
                      >
                        <RefreshCw
                          className={`w-3 h-3 ${ejecutandoRadarId === mis.id ? "animate-spin" : ""}`}
                        />
                        <span>Ejecutar</span>
                      </button>
                      <button
                        type="button"
                        aria-label={`${pausada ? "Reanudar" : "Pausar"} ${mis.titulo}`}
                        onClick={() => void handleAlternarRadar(mis.id)}
                        className="p-1.5 rounded-md border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800"
                      >
                        {pausada ? <Play className="w-3 h-3" /> : <Pause className="w-3 h-3" />}
                      </button>
                    </div>
                  </div>

                  {mis.ultimoInforme && (
                    <p className="text-slate-600 dark:text-slate-300 leading-relaxed">
                      {mis.ultimoInforme}
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        </section>

        {/* Memoria Unificada Bitemporal con 3 Orígenes Explícitos */}
        <section className="xl:col-span-6 rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-4">
          <div className="space-y-3 pb-3 border-b border-slate-200/80 dark:border-slate-800">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                Memoria verificada con trazabilidad de origen
              </h3>
              <span className="text-xs font-mono tabular-nums text-slate-500 dark:text-slate-400">
                {memoriaFiltrada.length} recuerdos vigentes
              </span>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-900 overflow-x-auto">
                {(
                  [
                    { id: "todos", label: "Todos" },
                    { id: "dicho_por_usuario", label: "Dicho por ti" },
                    { id: "hecho_documento", label: "Documentos" },
                    { id: "conclusion_agente", label: "Conclusiones" },
                  ] as const
                ).map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setFiltroOrigen(tab.id)}
                    className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                      filtroOrigen === tab.id
                        ? "bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-xs"
                        : "text-slate-600 dark:text-slate-400"
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>

              <div className="relative flex-1 min-w-[160px]">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input
                  type="search"
                  aria-label="Buscar en memoria"
                  value={busquedaMemoria}
                  onChange={(e) => setBusquedaMemoria(e.target.value)}
                  placeholder="Filtrar recuerdos..."
                  className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 pl-8 pr-3 py-1.5 text-xs text-slate-900 dark:text-slate-100"
                />
              </div>
            </div>
          </div>

          <div className="divide-y divide-slate-200/70 dark:divide-slate-800 max-h-[460px] overflow-y-auto">
            {memoriaFiltrada.map((mem) => {
              const etiquetaOrigen =
                mem.origen === "dicho_por_usuario"
                  ? "Preferencia tuya"
                  : mem.origen === "hecho_documento"
                    ? "Hecho documental"
                    : "Conclusión verificada";
              return (
                <div key={mem.id} className="py-3 first:pt-0 last:pb-0 space-y-1 text-xs">
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    {etiquetaOrigen} · Ámbito {mem.ambito} · Fuente: {mem.citaFuente}
                  </p>
                  <p className="text-slate-800 dark:text-slate-200 leading-relaxed">
                    {mem.texto}
                  </p>
                </div>
              );
            })}
          </div>
        </section>
      </div>
    </div>
  );
}
