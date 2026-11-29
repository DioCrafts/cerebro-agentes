import React, { useState } from "react";
import {
  Check,
  Edit3,
  FileCode2,
  Globe,
  Mail,
  Plus,
  ShieldCheck,
  X,
} from "lucide-react";
import { api } from "../api";
import { calcularDiffUnificado } from "../utils/analytics";
import type { AccionPendiente, BootstrapResponse } from "../types";

function TarjetaAutorizacion({
  accion,
  onDecidir,
  onRefrescar,
}: {
  accion: AccionPendiente;
  onDecidir: (id: string, decision: "confirmar" | "rechazar") => Promise<void>;
  onRefrescar: () => Promise<void>;
}) {
  const prev = accion.previsualizacion as Record<string, unknown>;
  const esPendiente = accion.estado === "pendiente";

  const [editandoCorreo, setEditandoCorreo] = useState(false);
  const [paraEdit, setParaEdit] = useState(String(prev.para ?? ""));
  const [asuntoEdit, setAsuntoEdit] = useState(String(prev.asunto ?? ""));
  const [cuerpoEdit, setCuerpoEdit] = useState(String(prev.cuerpo ?? ""));
  const [procesando, setProcesando] = useState(false);
  const [errorLocal, setErrorLocal] = useState<string | null>(null);

  const guardarEdicionCorreo = async () => {
    if (!paraEdit.includes("@") || !asuntoEdit.trim() || !cuerpoEdit.trim()) {
      setErrorLocal("Completa destinatario válido, asunto y mensaje antes de guardar.");
      return;
    }
    setProcesando(true);
    setErrorLocal(null);
    try {
      await api.editarAccion(accion.id, {
        para: paraEdit.trim(),
        asunto: asuntoEdit.trim(),
        cuerpo: cuerpoEdit.trim(),
      });
      setEditandoCorreo(false);
      await onRefrescar();
    } catch (err) {
      setErrorLocal(err instanceof Error ? err.message : "No se pudo guardar el borrador.");
    } finally {
      setProcesando(false);
    }
  };

  const ejecutarDecision = async (decision: "confirmar" | "rechazar") => {
    setProcesando(true);
    setErrorLocal(null);
    try {
      await onDecidir(accion.id, decision);
    } catch (err) {
      setErrorLocal(err instanceof Error ? err.message : "Error al aplicar la decisión.");
    } finally {
      setProcesando(false);
    }
  };

  return (
    <article className="py-5 first:pt-1 last:pb-1 space-y-4">
      {/* Encabezado limpio con metadatos sin píldoras estáticas */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
            {accion.capacidad === "correo" ? (
              <Mail className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 shrink-0" />
            ) : accion.capacidad === "navegador_commit" ? (
              <Globe className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400 shrink-0" />
            ) : (
              <FileCode2 className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
            )}
            <span>
              Ámbito {accion.ambito} · Agente {accion.agente} ·{" "}
              {esPendiente
                ? "▲ Esperando tu autorización"
                : accion.estado === "ejecutada"
                  ? "✓ Confirmada y ejecutada"
                  : "✕ Descartada"}
            </span>
          </div>
          <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            {accion.resumen}
          </h3>
        </div>

        {esPendiente && (
          <div className="flex flex-wrap items-center gap-2">
            {accion.capacidad === "correo" && !editandoCorreo && (
              <button
                type="button"
                onClick={() => setEditandoCorreo(true)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 dark:border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors whitespace-nowrap shrink-0"
              >
                <Edit3 className="w-3.5 h-3.5" />
                <span>Editar mensaje</span>
              </button>
            )}
            <button
              type="button"
              disabled={procesando}
              onClick={() => void ejecutarDecision("rechazar")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 dark:border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-700 dark:text-slate-300 hover:bg-rose-50 hover:text-rose-700 dark:hover:bg-rose-950/30 dark:hover:text-rose-300 transition-colors whitespace-nowrap shrink-0"
            >
              <X className="w-3.5 h-3.5" />
              <span>Rechazar</span>
            </button>
            <button
              type="button"
              disabled={procesando}
              onClick={() => void ejecutarDecision("confirmar")}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 px-3.5 py-1.5 text-xs font-medium text-white transition-colors whitespace-nowrap shrink-0"
            >
              <Check className="w-3.5 h-3.5" />
              <span>
                {accion.capacidad === "correo"
                  ? "Confirmar y enviar"
                  : accion.capacidad === "navegador_commit"
                    ? "Autorizar cambio web"
                    : "Aplicar cambio"}
              </span>
            </button>
          </div>
        )}
      </div>

      {/* 1. Previsualización Humana de Correo Electrónico */}
      {accion.capacidad === "correo" && (
        <div className="rounded-lg bg-slate-50/90 dark:bg-slate-900/70 p-4 space-y-3 text-xs">
          {editandoCorreo ? (
            <div className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label
                    htmlFor={`para-${accion.id}`}
                    className="block text-[11px] font-medium text-slate-600 dark:text-slate-400 mb-1"
                  >
                    Para
                  </label>
                  <input
                    id={`para-${accion.id}`}
                    type="email"
                    value={paraEdit}
                    onChange={(e) => setParaEdit(e.target.value)}
                    className="w-full rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-1.5 text-xs text-slate-900 dark:text-slate-100"
                  />
                </div>
                <div>
                  <label
                    htmlFor={`asunto-${accion.id}`}
                    className="block text-[11px] font-medium text-slate-600 dark:text-slate-400 mb-1"
                  >
                    Asunto
                  </label>
                  <input
                    id={`asunto-${accion.id}`}
                    type="text"
                    value={asuntoEdit}
                    onChange={(e) => setAsuntoEdit(e.target.value)}
                    className="w-full rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-1.5 text-xs text-slate-900 dark:text-slate-100"
                  />
                </div>
              </div>
              <div>
                <label
                  htmlFor={`cuerpo-${accion.id}`}
                  className="block text-[11px] font-medium text-slate-600 dark:text-slate-400 mb-1"
                >
                  Mensaje
                </label>
                <textarea
                  id={`cuerpo-${accion.id}`}
                  rows={4}
                  value={cuerpoEdit}
                  onChange={(e) => setCuerpoEdit(e.target.value)}
                  className="w-full rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-xs text-slate-900 dark:text-slate-100"
                />
              </div>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setEditandoCorreo(false)}
                  className="px-3 py-1.5 rounded-md text-xs text-slate-600 dark:text-slate-400 hover:bg-slate-200/60 dark:hover:bg-slate-800"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  disabled={procesando}
                  onClick={() => void guardarEdicionCorreo()}
                  className="px-3 py-1.5 rounded-md bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 text-xs font-medium"
                >
                  Guardar borrador
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pb-2.5 border-b border-slate-200/70 dark:border-slate-800">
                <p className="text-slate-600 dark:text-slate-400">
                  <span className="font-medium text-slate-900 dark:text-slate-200">Destinatario:</span>{" "}
                  <span className="font-mono">{String(prev.para ?? "")}</span>
                </p>
                <p className="text-slate-600 dark:text-slate-400 truncate">
                  <span className="font-medium text-slate-900 dark:text-slate-200">Asunto:</span>{" "}
                  {String(prev.asunto ?? "")}
                </p>
              </div>
              <p className="whitespace-pre-line leading-relaxed text-slate-700 dark:text-slate-300">
                {String(prev.cuerpo ?? "")}
              </p>
              {typeof prev.auditoriaCaMeL === "string" && (
                <p className="pt-2 border-t border-slate-200/70 dark:border-slate-800 flex items-center gap-1.5 text-[11px] text-emerald-700 dark:text-emerald-400">
                  <ShieldCheck className="w-3.5 h-3.5 shrink-0" />
                  <span>Escudo anti-inyección CaMeL: {prev.auditoriaCaMeL}</span>
                </p>
              )}
            </>
          )}
        </div>
      )}

      {/* 2. Previsualización Visual Set-of-Marks para Commit Gate de Navegador */}
      {accion.capacidad === "navegador_commit" && (
        <div className="rounded-lg bg-slate-50/90 dark:bg-slate-900/70 p-4 grid grid-cols-1 md:grid-cols-[220px_1fr] gap-4 items-center text-xs">
          {/* Miniatura Set-of-Marks (#1, #2) del elemento DOM interceptado */}
          <div className="rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 p-2.5 space-y-2">
            <div className="flex items-center justify-between text-[10px] font-mono text-slate-400 border-b border-slate-100 dark:border-slate-800 pb-1">
              <span className="truncate">
                {String(prev.portal ?? prev.url ?? "Portal Distribuidora 2.0TD")}
              </span>
              <span>SoM</span>
            </div>
            <div className="p-2 rounded bg-slate-50 dark:bg-slate-900 text-[11px] font-mono text-slate-700 dark:text-slate-300 flex items-center justify-between">
              <span>{String(prev.cambio ?? "P1: 5,75 → 4,60 kW")}</span>
              <span className="px-1 rounded bg-blue-600 text-white text-[10px]">#1</span>
            </div>
            <div className="p-1.5 rounded border border-dashed border-amber-500 bg-amber-50/70 dark:bg-amber-950/30 text-[11px] font-medium text-amber-900 dark:text-amber-200 flex items-center justify-between">
              <span className="truncate">
                {String(prev.elemento ?? "Confirmar modificación contractual")}
              </span>
              <span className="px-1 rounded bg-amber-600 text-white font-mono text-[10px]">
                #2
              </span>
            </div>
          </div>

          <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-2.5 tabular-nums">
            {prev.cups ? (
              <div>
                <dt className="text-slate-500 dark:text-slate-400">Punto de suministro (CUPS)</dt>
                <dd className="font-mono font-medium text-slate-900 dark:text-slate-100">
                  {String(prev.cups)}
                </dd>
              </div>
            ) : null}
            {prev.cambio ? (
              <div>
                <dt className="text-slate-500 dark:text-slate-400">Ajuste solicitado</dt>
                <dd className="font-mono font-medium text-slate-900 dark:text-slate-100">
                  {String(prev.cambio)}
                </dd>
              </div>
            ) : null}
            {prev.costeDerechosEngancheEur ? (
              <div>
                <dt className="text-slate-500 dark:text-slate-400">Coste regulado distribuidora</dt>
                <dd className="font-mono text-slate-800 dark:text-slate-200">
                  {String(prev.costeDerechosEngancheEur)}
                </dd>
              </div>
            ) : null}
            {prev.ahorroAnualEstimadoEur ? (
              <div>
                <dt className="text-slate-500 dark:text-slate-400">Impacto económico anual</dt>
                <dd className="font-mono font-semibold text-emerald-700 dark:text-emerald-400">
                  ▲ +{String(prev.ahorroAnualEstimadoEur)}
                </dd>
              </div>
            ) : null}
            {prev.motivoIntercepcion ? (
              <div className="sm:col-span-2">
                <dt className="text-slate-500 dark:text-slate-400">Motivo de pausa preventiva</dt>
                <dd className="text-slate-700 dark:text-slate-300">
                  {String(prev.motivoIntercepcion)}
                </dd>
              </div>
            ) : null}
          </dl>
        </div>
      )}

      {/* 3. Previsualización Diff Coloreado Línea a Línea para Ordenador Local */}
      {accion.capacidad === "ordenador_local" && (
        <div className="rounded-lg bg-slate-50/90 dark:bg-slate-900/70 p-4 space-y-2 text-xs">
          <div className="flex items-center justify-between font-mono text-[11px] text-slate-500 dark:text-slate-400 pb-1.5 border-b border-slate-200/70 dark:border-slate-800">
            <span>Archivo confinado: {String(prev.rutaRelativa ?? "workspace/nota.md")}</span>
            <span>Diff verificado</span>
          </div>
          <div className="font-mono text-[11px] space-y-0.5 max-h-48 overflow-y-auto">
            {calcularDiffUnificado(
              String(prev.antes ?? ""),
              String(prev.contenido ?? "")
            ).map((linea, idx) => (
              <div
                key={idx}
                className={`px-2 py-0.5 rounded-xs whitespace-pre-wrap ${
                  linea.tipo === "eliminada"
                    ? "bg-rose-500/10 text-rose-700 dark:text-rose-300"
                    : linea.tipo === "anadida"
                      ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                      : "text-slate-600 dark:text-slate-400"
                }`}
              >
                {linea.tipo === "eliminada" ? "- " : linea.tipo === "anadida" ? "+ " : "  "}
                {linea.texto}
              </div>
            ))}
          </div>
        </div>
      )}

      {accion.resultadoEjecucion && (
        <p className="text-xs text-slate-600 dark:text-slate-400">
          Resultado: <span className="font-medium text-slate-800 dark:text-slate-200">{accion.resultadoEjecucion}</span>
        </p>
      )}

      {errorLocal && (
        <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">
          {errorLocal}
        </p>
      )}
    </article>
  );
}

export function AutorizacionesInboxView({
  datos,
  onDecidirAccion,
  onRefrescar,
}: {
  datos: BootstrapResponse;
  onDecidirAccion: (id: string, decision: "confirmar" | "rechazar") => Promise<void>;
  onRefrescar: () => Promise<void>;
}) {
  const [filtro, setFiltro] = useState<"pendientes" | "historial">("pendientes");
  const [mostrarCompositor, setMostrarCompositor] = useState(false);
  const [tipoNueva, setTipoNueva] = useState<"correo" | "archivo">("correo");

  // Campos nuevo correo
  const [nuevoPara, setNuevoPara] = useState("visitas@chamberi-inmo.es");
  const [nuevoAsunto, setNuevoAsunto] = useState("Solicitud de visita Ático C/ Trafalgar");
  const [nuevoCuerpo, setNuevoCuerpo] = useState(
    "Hola,\n\nMe gustaría concertar visita esta semana para el ático de C/ Trafalgar (82 m²) y confirmar importe exacto de comunidad e IBI.\n\nGracias,\nDionisio Pozo"
  );

  // Campos nuevo diff archivo local
  const [rutaArchivo, setRutaArchivo] = useState("notas_decision_vivienda_2026.md");
  const [contenidoArchivo, setContenidoArchivo] = useState(
    "# Plan de oferta C/ Ibiza\n- Oferta objetivo: 388.000 EUR\n- Colchón preservado: > 35.000 EUR\n- Visita martes 18:30 confirmada"
  );
  const [errorForm, setErrorForm] = useState<string | null>(null);
  const [creando, setCreando] = useState(false);

  const pendientes = datos.acciones.filter((a) => a.estado === "pendiente");
  const resueltas = datos.acciones.filter((a) => a.estado !== "pendiente");
  const listaActiva = filtro === "pendientes" ? pendientes : resueltas;

  const handleCrearPropuesta = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorForm(null);
    setCreando(true);
    try {
      if (tipoNueva === "correo") {
        await api.crearBorradorCorreo(nuevoPara, nuevoAsunto, nuevoCuerpo);
      } else {
        await api.proponerEscrituraLocal(rutaArchivo, contenidoArchivo);
      }
      setMostrarCompositor(false);
      setFiltro("pendientes");
      await onRefrescar();
    } catch (err) {
      setErrorForm(err instanceof Error ? err.message : "No se pudo preparar la autorización.");
    } finally {
      setCreando(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Cabecera de la bandeja con selector segmentado */}
      <section className="rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-slate-200/80 dark:border-slate-800">
          <div>
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              Bandeja de autorizaciones en 1 clic
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Ningún agente envía correos, modifica suministros ni escribe en tu equipo sin tu visto bueno explícito.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex items-center gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-900">
              <button
                type="button"
                onClick={() => setFiltro("pendientes")}
                className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap shrink-0 tabular-nums ${
                  filtro === "pendientes"
                    ? "bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-xs"
                    : "text-slate-600 dark:text-slate-400"
                }`}
              >
                Pendientes ({pendientes.length})
              </button>
              <button
                type="button"
                onClick={() => setFiltro("historial")}
                className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap shrink-0 tabular-nums ${
                  filtro === "historial"
                    ? "bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-xs"
                    : "text-slate-600 dark:text-slate-400"
                }`}
              >
                Historial ({resueltas.length})
              </button>
            </div>

            <button
              type="button"
              onClick={() => setMostrarCompositor((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 dark:border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors whitespace-nowrap shrink-0"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Preparar acción</span>
            </button>
          </div>
        </div>

        {/* Compositor opcional para encolar borrador de correo o diff de archivo local */}
        {mostrarCompositor && (
          <form
            onSubmit={handleCrearPropuesta}
            className="pb-5 border-b border-slate-200/80 dark:border-slate-800 space-y-4 text-xs"
          >
            <div className="flex items-center gap-2">
              <span className="font-medium text-slate-700 dark:text-slate-300">Tipo de propuesta:</span>
              <button
                type="button"
                onClick={() => setTipoNueva("correo")}
                className={`px-2.5 py-1 rounded-md font-medium ${
                  tipoNueva === "correo"
                    ? "bg-blue-600 text-white"
                    : "bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300"
                }`}
              >
                Borrador de correo
              </button>
              <button
                type="button"
                onClick={() => setTipoNueva("archivo")}
                className={`px-2.5 py-1 rounded-md font-medium ${
                  tipoNueva === "archivo"
                    ? "bg-blue-600 text-white"
                    : "bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300"
                }`}
              >
                Escritura de archivo local (diff)
              </button>
            </div>

            {tipoNueva === "correo" ? (
              <div className="space-y-3">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="nuevo-correo-para" className="block mb-1 text-slate-600 dark:text-slate-400">
                      Destinatario
                    </label>
                    <input
                      id="nuevo-correo-para"
                      type="email"
                      value={nuevoPara}
                      onChange={(e) => setNuevoPara(e.target.value)}
                      className="w-full rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-1.5 text-slate-900 dark:text-slate-100"
                    />
                  </div>
                  <div>
                    <label htmlFor="nuevo-correo-asunto" className="block mb-1 text-slate-600 dark:text-slate-400">
                      Asunto
                    </label>
                    <input
                      id="nuevo-correo-asunto"
                      type="text"
                      value={nuevoAsunto}
                      onChange={(e) => setNuevoAsunto(e.target.value)}
                      className="w-full rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-1.5 text-slate-900 dark:text-slate-100"
                    />
                  </div>
                </div>
                <div>
                  <label htmlFor="nuevo-correo-cuerpo" className="block mb-1 text-slate-600 dark:text-slate-400">
                    Cuerpo del correo
                  </label>
                  <textarea
                    id="nuevo-correo-cuerpo"
                    rows={3}
                    value={nuevoCuerpo}
                    onChange={(e) => setNuevoCuerpo(e.target.value)}
                    className="w-full rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-2 text-slate-900 dark:text-slate-100"
                  />
                </div>
              </div>
            ) : (
              <div className="space-y-3">
                <div>
                  <label htmlFor="nueva-ruta-local" className="block mb-1 text-slate-600 dark:text-slate-400">
                    Ruta relativa dentro del workspace autorizado
                  </label>
                  <input
                    id="nueva-ruta-local"
                    type="text"
                    value={rutaArchivo}
                    onChange={(e) => setRutaArchivo(e.target.value)}
                    className="w-full rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-1.5 font-mono text-slate-900 dark:text-slate-100"
                  />
                </div>
                <div>
                  <label htmlFor="nuevo-contenido-local" className="block mb-1 text-slate-600 dark:text-slate-400">
                    Contenido propuesto para previsualización diff
                  </label>
                  <textarea
                    id="nuevo-contenido-local"
                    rows={3}
                    value={contenidoArchivo}
                    onChange={(e) => setContenidoArchivo(e.target.value)}
                    className="w-full rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-2 font-mono text-slate-900 dark:text-slate-100"
                  />
                </div>
              </div>
            )}

            {errorForm && (
              <p role="alert" className="text-rose-600 dark:text-rose-400">
                {errorForm}
              </p>
            )}

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setMostrarCompositor(false)}
                className="px-3 py-1.5 rounded-md text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={creando}
                className="px-3.5 py-1.5 rounded-md bg-blue-600 hover:bg-blue-700 text-white font-medium"
              >
                Encolar para revisión
              </button>
            </div>
          </form>
        )}

        {/* Lista de tarjetas de decisión o estado vacío limpio */}
        {listaActiva.length === 0 ? (
          <div className="py-12 text-center space-y-2">
            <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
              {filtro === "pendientes"
                ? "Todo al día: no tienes autorizaciones pendientes"
                : "Aún no hay acciones resueltas en este historial"}
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Cuando un especialista prepare un correo, un ajuste eléctrico o un archivo local aparecerá aquí listo para revisar.
            </p>
          </div>
        ) : (
          <div className="divide-y divide-slate-200/80 dark:divide-slate-800">
            {listaActiva.map((acc) => (
              <TarjetaAutorizacion
                key={acc.id}
                accion={acc}
                onDecidir={onDecidirAccion}
                onRefrescar={onRefrescar}
              />
            ))}
          </div>
        )}
      </section>

      {/* Resumen de Agenda y Últimos Correos Auditados */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-3">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            Próximas citas en tu agenda
          </h3>
          <div className="divide-y divide-slate-200/70 dark:divide-slate-800 text-xs">
            {datos.calendario.map((ev) => (
              <div key={ev.id} className="py-2.5 first:pt-0 last:pb-0 flex items-baseline justify-between gap-3">
                <div>
                  <p className="font-medium text-slate-900 dark:text-slate-100">{ev.titulo}</p>
                  <p className="text-slate-500 dark:text-slate-400">
                    {ev.ubicacion} · Ámbito {ev.ambito}
                  </p>
                </div>
                <span className="font-mono tabular-nums text-slate-600 dark:text-slate-300 shrink-0">
                  {ev.inicio.slice(0, 10)} {ev.inicio.slice(11, 16)}
                </span>
              </div>
            ))}
          </div>
        </section>

        <section className="rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-3">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            Hilos de correo recientes (filtrados por CaMeL)
          </h3>
          <div className="divide-y divide-slate-200/70 dark:divide-slate-800 text-xs">
            {datos.correos.slice(0, 4).map((m) => (
              <div key={m.id} className="py-2.5 first:pt-0 last:pb-0 space-y-0.5">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="font-medium text-slate-900 dark:text-slate-100 truncate">
                    {m.asunto}
                  </span>
                  <span className="font-mono text-[11px] text-slate-500 dark:text-slate-400 shrink-0">
                    {m.estado === "enviado" ? "✓ Enviado" : "Recibido"}
                  </span>
                </div>
                <p className="text-slate-500 dark:text-slate-400 truncate">
                  {m.de} → {m.para}
                  {m.contieneInyeccionPrueba ? " · Inyección oculta neutralizada" : ""}
                </p>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
