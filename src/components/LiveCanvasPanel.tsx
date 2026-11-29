import { ArrowUpRight, FileSpreadsheet, Lock } from "lucide-react";
import {
  ClinicalRangeBandChart,
  CouncilConsensusRing,
  Energy20TDChart,
  HousingScatterChart,
  WealthProjectionChart,
} from "./charts/InteractiveCharts";
import { calcularCurvaPatrimonio15Anios } from "../utils/analytics";
import type {
  BootstrapResponse,
  CifraVerificada,
  ResultadoIngestaDocumento,
} from "../types";

export type ModoLienzo =
  | "patrimonio"
  | "vivienda"
  | "energia"
  | "salud"
  | "consejo"
  | "documento";

function parseTablaMarkdownSimple(md: string): { cabeceras: string[]; filas: string[][] } | null {
  const lineas = md
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l.startsWith("|") && l.endsWith("|"));
  if (lineas.length < 2) return null;
  const partir = (linea: string) =>
    linea
      .slice(1, -1)
      .split("|")
      .map((c) => c.trim().replace(/\*\*/g, "").replace(/`/g, ""));
  const cabeceras = partir(lineas[0]);
  const filas = lineas.slice(2).map(partir);
  return { cabeceras, filas };
}

export function LiveCanvasPanel({
  datos,
  modo,
  onCambiarModo,
  cifraResaltadaId,
  documentoReciente,
  onIrAVistaCompleta,
}: {
  datos: BootstrapResponse;
  modo: ModoLienzo;
  onCambiarModo: (nuevo: ModoLienzo) => void;
  cifraResaltadaId: string | null;
  documentoReciente: ResultadoIngestaDocumento | null;
  onIrAVistaCompleta: (vista: "patrimonio" | "salud" | "consejo" | "autorizaciones") => void;
}) {
  // Reúne todas las cifras verificadas para resolver el clic sobre [CI1], [CE3], [CF3], etc.
  const mapaCifras = new Map<string, CifraVerificada>();
  for (const art of datos.artefactos) {
    for (const c of art.cifras) {
      mapaCifras.set(c.id, c);
    }
  }
  for (const c of datos.simulacionLuz.cifras) mapaCifras.set(c.id, c);
  for (const c of datos.simulacionFiscal.cifras) mapaCifras.set(c.id, c);
  if (datos.saludAnalisis) {
    for (const c of datos.saludAnalisis.cifras) mapaCifras.set(c.id, c);
  }
  if (documentoReciente) {
    for (const c of documentoReciente.cifrasExtraidas) mapaCifras.set(c.id, c);
  }

  const cifraActiva = cifraResaltadaId ? mapaCifras.get(cifraResaltadaId) ?? null : null;

  const proyeccionBase = calcularCurvaPatrimonio15Anios({
    precioViviendaEur: datos.gemelo.inmuebles[0]?.precioEur ?? 398000,
    ahorroInicialEur: datos.gemelo.finanzasFiscal.ahorroLiquidoDisponible,
    alquilerMensualInicialEur: datos.gemelo.finanzasFiscal.alquilerActualMes,
    interesHipotecaPct: 2.95,
    aniosHipoteca: 28,
  });

  const sesionConsejo = datos.sesionesConsejo[0];
  const docMostrar = documentoReciente ?? datos.documentosIngeridos[0] ?? null;
  const tablaDoc = docMostrar ? parseTablaMarkdownSimple(docMostrar.markdownTabular) : null;

  const pestanas: Array<{ id: ModoLienzo; etiqueta: string }> = [
    { id: "patrimonio", etiqueta: "Patrimonio" },
    { id: "vivienda", etiqueta: "Vivienda" },
    { id: "energia", etiqueta: "Energía" },
    { id: "salud", etiqueta: "Salud" },
    { id: "consejo", etiqueta: "Consejo" },
    ...(docMostrar ? [{ id: "documento" as const, etiqueta: "Documento" }] : []),
  ];

  return (
    <section
      aria-label="Lienzo vivo de evidencia y gráficas"
      className="rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-5"
    >
      {/* Cabecera del Lienzo con selector segmentado interactivo */}
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-slate-200/80 dark:border-slate-800">
        <div>
          <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            Lienzo vivo sincronizado
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            {datos.artefactos.length} artefactos verificados · Haz clic en cualquier cifra [C#] para auditar su origen
          </p>
        </div>

        <div
          role="tablist"
          aria-label="Vistas del lienzo"
          className="flex items-center gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-900 overflow-x-auto max-w-full"
        >
          {pestanas.map((p) => {
            const activa = modo === p.id;
            return (
              <button
                key={p.id}
                type="button"
                role="tab"
                aria-selected={activa}
                onClick={() => onCambiarModo(p.id)}
                className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                  activa
                    ? "bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-xs"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200"
                }`}
              >
                {p.etiqueta}
              </button>
            );
          })}
        </div>
      </div>

      {/* Inspector instantáneo si el usuario pulsó un chip [C#] en la conversación */}
      {cifraActiva && (
        <div className="py-3 px-4 rounded-lg bg-blue-50/70 dark:bg-blue-950/30 flex flex-wrap items-baseline justify-between gap-3 text-xs">
          <div>
            <span className="font-mono font-semibold text-blue-700 dark:text-blue-300 mr-2">
              [{cifraActiva.id}]
            </span>
            <span className="font-medium text-slate-900 dark:text-slate-100">
              {cifraActiva.concepto}
            </span>
            <span className="text-slate-500 dark:text-slate-400 ml-2">
              · Fuente: {cifraActiva.fuenteId}
            </span>
          </div>
          <span className="font-mono font-semibold tabular-nums text-sm text-blue-700 dark:text-blue-300">
            {cifraActiva.literal}
          </span>
        </div>
      )}

      {/* Contenido dinámico según modo activo */}
      {modo === "patrimonio" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Curva patrimonial a 15 años: Comprar C/ Ibiza vs Alquilar e invertir
            </h3>
            <button
              type="button"
              onClick={() => onIrAVistaCompleta("patrimonio")}
              className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline whitespace-nowrap shrink-0"
            >
              Simulador completo
              <ArrowUpRight className="w-3.5 h-3.5" />
            </button>
          </div>
          <WealthProjectionChart
            proyeccion={proyeccionBase}
            precioViviendaEur={datos.gemelo.inmuebles[0]?.precioEur ?? 398000}
          />
        </div>
      )}

      {modo === "vivienda" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Candidatos en Madrid: tiempo al trabajo vs esfuerzo mensual
            </h3>
            <button
              type="button"
              onClick={() => onIrAVistaCompleta("patrimonio")}
              className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline whitespace-nowrap shrink-0"
            >
              Ajustar topes
              <ArrowUpRight className="w-3.5 h-3.5" />
            </button>
          </div>
          <HousingScatterChart
            inmuebles={datos.gemelo.inmuebles}
            perfil={datos.gemelo.finanzasFiscal}
          />
        </div>
      )}

      {modo === "energia" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Auditoría horaria 2.0TD y potencial de ahorro CNMC 2026
            </h3>
            <button
              type="button"
              onClick={() => onIrAVistaCompleta("patrimonio")}
              className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline whitespace-nowrap shrink-0"
            >
              Ajustar potencia P1
              <ArrowUpRight className="w-3.5 h-3.5" />
            </button>
          </div>
          <Energy20TDChart
            suministro={datos.gemelo.suministroLuz}
            simulacion={datos.simulacionLuz}
          />
        </div>
      )}

      {modo === "salud" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Bóveda Clínica LOINC/UCUM · Serie longitudinal
            </h3>
            <button
              type="button"
              onClick={() => onIrAVistaCompleta("salud")}
              className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline whitespace-nowrap shrink-0"
            >
              Abrir bóveda clínica
              <ArrowUpRight className="w-3.5 h-3.5" />
            </button>
          </div>

          {!datos.bovedaSalud.consentimientoExplicito ? (
            <div className="py-10 text-center space-y-2">
              <Lock className="w-5 h-5 mx-auto text-slate-400" />
              <p className="text-sm font-medium text-slate-800 dark:text-slate-200">
                Bóveda de Salud sellada por privacidad
              </p>
              <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto">
                Tus series hematológicas y endocrinas permanecen aisladas del resto de dominios hasta que actives el consentimiento.
              </p>
            </div>
          ) : datos.bovedaSalud.seriesBiomarcadores[0] ? (
            <ClinicalRangeBandChart serie={datos.bovedaSalud.seriesBiomarcadores[0]} />
          ) : null}
        </div>
      )}

      {modo === "consejo" && sesionConsejo && (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Consenso del Consejo Trimodal (Kemeny-Young)
            </h3>
            <button
              type="button"
              onClick={() => onIrAVistaCompleta("consejo")}
              className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline whitespace-nowrap shrink-0"
            >
              Mesa de deliberación
              <ArrowUpRight className="w-3.5 h-3.5" />
            </button>
          </div>
          <CouncilConsensusRing
            kendallW={sesionConsejo.kendallW}
            opciones={sesionConsejo.opciones}
            rankingKemeny={sesionConsejo.rankingOpcionesKemeny}
            propuestas={sesionConsejo.propuestas}
          />
          <p className="pt-3 border-t border-slate-200/80 dark:border-slate-800 text-xs leading-relaxed text-slate-600 dark:text-slate-300">
            {sesionConsejo.sintesisPresidente}
          </p>
        </div>
      )}

      {modo === "documento" && docMostrar && (
        <div className="space-y-4" data-testid="canvas-ingested-document">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <div className="flex items-center gap-2">
              <FileSpreadsheet className="w-4 h-4 text-blue-600 dark:text-blue-400 shrink-0" />
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                {docMostrar.titulo}
              </h3>
            </div>
            <span className="text-xs font-mono text-slate-500 dark:text-slate-400">
              {docMostrar.motorLayout}
            </span>
          </div>

          <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
            {docMostrar.resumenImpacto}
          </p>

          {/* Esquema visual de Bounding Boxes detectadas sobre página */}
          <div className="grid grid-cols-1 sm:grid-cols-[150px_1fr] gap-4 pt-2 border-t border-slate-200/80 dark:border-slate-800 items-start">
            <div className="space-y-1.5">
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Regiones layout detectadas
              </p>
              <svg
                viewBox="0 0 100 132"
                role="img"
                aria-label="Mapa de bounding boxes detectadas en el documento"
                className="w-full max-w-[140px] rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
              >
                {docMostrar.bloquesBbox.map((b, i) => {
                  const [x, y, w, h] = b.bboxPct;
                  const yEsc = (y / 100) * 124 + 4;
                  const hEsc = (h / 100) * 124;
                  return (
                    <g key={b.id}>
                      <rect
                        x={x}
                        y={yEsc}
                        width={w}
                        height={hEsc}
                        rx={2}
                        className="fill-blue-500/12 stroke-blue-600 dark:stroke-blue-400"
                        strokeWidth={1}
                      />
                      <text
                        x={x + 3}
                        y={yEsc + 9}
                        className="fill-blue-700 dark:fill-blue-300 text-[7px] font-mono font-semibold"
                      >
                        #{i + 1} {(b.confianza * 100).toFixed(0)}%
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>

            {tablaDoc ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse tabular-nums">
                  <thead>
                    <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
                      {tablaDoc.cabeceras.map((c) => (
                        <th key={c} className="py-2 pr-3 font-medium">
                          {c}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                    {tablaDoc.filas.map((fila, idx) => (
                      <tr key={idx}>
                        {fila.map((celda, cIdx) => (
                          <td
                            key={cIdx}
                            className="py-2 pr-3 text-slate-700 dark:text-slate-300"
                          >
                            {celda}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <pre className="text-xs font-mono whitespace-pre-wrap text-slate-700 dark:text-slate-300">
                {docMostrar.markdownTabular}
              </pre>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
