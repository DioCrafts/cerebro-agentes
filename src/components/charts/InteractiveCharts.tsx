import { useState } from "react";
import {
  calcularCurvaPatrimonio15Anios,
  calcularEscalaGraficaClinica,
  type ResultadoCurvaPatrimonio,
} from "../../utils/analytics";
import type {
  InmuebleCandidato,
  OpcionConsejo,
  PerfilFinancieroFiscal,
  PropuestaConsejo,
  SerieBiomarcador,
  SimulacionLuzEstado,
  SuministroEnergia,
} from "../../types";

function estadoClinicoEtiqueta(estado: "bajo" | "normal" | "alto" | "critico"): {
  texto: string;
  claseTexto: string;
  colorPunto: string;
} {
  switch (estado) {
    case "normal":
      return {
        texto: "● Normal",
        claseTexto: "text-emerald-700 dark:text-emerald-400",
        colorPunto: "#10b981",
      };
    case "bajo":
      return {
        texto: "▼ Bajo",
        claseTexto: "text-amber-700 dark:text-amber-400",
        colorPunto: "#f59e0b",
      };
    case "alto":
      return {
        texto: "▲ Alto",
        claseTexto: "text-amber-700 dark:text-amber-400",
        colorPunto: "#f59e0b",
      };
    case "critico":
      return {
        texto: "✖ Crítico",
        claseTexto: "text-rose-700 dark:text-rose-400",
        colorPunto: "#ef4444",
      };
  }
}

// ============================================================================
// 1. Gráfica Clínica Longitudinal con Banda Fisiológica LOINC / UCUM
// ============================================================================

export function ClinicalRangeBandChart({ serie }: { serie: SerieBiomarcador }) {
  const escala = calcularEscalaGraficaClinica(serie);
  const [indiceActivo, setIndiceActivo] = useState<number>(
    Math.max(0, escala.puntos.length - 1)
  );

  const idxSeguro = Math.min(indiceActivo, Math.max(0, escala.puntos.length - 1));
  const puntoSeleccionado = escala.puntos[idxSeguro];

  if (!puntoSeleccionado) {
    return (
      <p className="text-sm text-slate-500 dark:text-slate-400 py-8 text-center">
        Sin mediciones registradas para este biomarcador.
      </p>
    );
  }

  // Coordenadas en SVG viewBox 560 x 210
  const padX = 44;
  const padY = 20;
  const anchoUtil = 560 - padX * 2;
  const altoUtil = 210 - padY * 2;

  const coords = escala.puntos.map((p) => ({
    ...p,
    cx: Number((padX + (p.xPct / 100) * anchoUtil).toFixed(1)),
    cy: Number((padY + (p.yPct / 100) * altoUtil).toFixed(1)),
  }));

  const pathLinea = coords
    .map((c, i) => `${i === 0 ? "M" : "L"} ${c.cx} ${c.cy}`)
    .join(" ");

  const bandaY = Number((padY + (escala.bandaTopPct / 100) * altoUtil).toFixed(1));
  const bandaH = Number(((escala.bandaAlturaPct / 100) * altoUtil).toFixed(1));
  const metaSel = estadoClinicoEtiqueta(puntoSeleccionado.medicion.estado);

  return (
    <div className="space-y-4" data-testid="chart-clinical-range">
      {/* HUD de lectura puntual seleccionada */}
      <div className="flex flex-wrap items-baseline justify-between gap-4 pb-3 border-b border-slate-200/80 dark:border-slate-800">
        <div>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            LOINC {serie.codigoLoinc} · Rango fisiológico {serie.rangoReferencia.min}–{serie.rangoReferencia.max}{" "}
            {serie.unidadCanonica}
          </p>
          <div className="mt-1 flex items-baseline gap-2.5">
            <span className="text-2xl font-semibold font-mono tabular-nums text-slate-900 dark:text-slate-100">
              {puntoSeleccionado.medicion.valorCanonico}
            </span>
            <span className="text-xs font-mono text-slate-500 dark:text-slate-400">
              {serie.unidadCanonica}
            </span>
            <span className={`text-xs font-medium ${metaSel.claseTexto}`}>{metaSel.texto}</span>
            {escala.variacionRecientePct !== null && idxSeguro === escala.puntos.length - 1 && (
              <span className="text-xs font-mono tabular-nums text-slate-500 dark:text-slate-400">
                · {escala.variacionRecientePct > 0 ? "+" : ""}
                {escala.variacionRecientePct}% vs control previo
              </span>
            )}
          </div>
        </div>

        <div className="text-right text-xs text-slate-500 dark:text-slate-400">
          <p className="font-medium text-slate-700 dark:text-slate-300">
            {puntoSeleccionado.medicion.fecha} · {puntoSeleccionado.medicion.laboratorio}
          </p>
          <p className="font-mono tabular-nums">
            {puntoSeleccionado.etiquetaConversionUcum
              ? `Conversión UCUM: ${puntoSeleccionado.etiquetaConversionUcum}`
              : `Unidad nativa canónica (${serie.unidadCanonica})`}
          </p>
        </div>
      </div>

      {/* Lienzo SVG con banda fisiológica óptima */}
      <div className="w-full overflow-x-auto">
        <svg
          viewBox="0 0 560 210"
          role="img"
          aria-label={`Evolución longitudinal de ${serie.nombre} con banda de referencia`}
          className="w-full h-auto min-w-[320px] select-none"
        >
          {/* Rejilla horizontal sutil */}
          {[0, 0.5, 1].map((t) => {
            const y = padY + t * altoUtil;
            const val = Number((escala.yMaxDominio - t * (escala.yMaxDominio - escala.yMinDominio)).toFixed(1));
            return (
              <g key={t}>
                <line
                  x1={padX}
                  y1={y}
                  x2={560 - padX}
                  y2={y}
                  className="stroke-slate-200/80 dark:stroke-slate-800"
                  strokeWidth={1}
                />
                <text
                  x={padX - 8}
                  y={y + 4}
                  textAnchor="end"
                  className="fill-slate-400 dark:fill-slate-500 text-[10px] font-mono"
                >
                  {val}
                </text>
              </g>
            );
          })}

          {/* Banda sombreada de rango fisiológico óptimo */}
          <rect
            x={padX}
            y={bandaY}
            width={anchoUtil}
            height={bandaH}
            rx={4}
            className="fill-emerald-500/10 dark:fill-emerald-400/10"
          />
          <line
            x1={padX}
            y1={bandaY}
            x2={560 - padX}
            y2={bandaY}
            className="stroke-emerald-500/45"
            strokeDasharray="4 4"
            strokeWidth={1}
          />
          <line
            x1={padX}
            y1={bandaY + bandaH}
            x2={560 - padX}
            y2={bandaY + bandaH}
            className="stroke-emerald-500/45"
            strokeDasharray="4 4"
            strokeWidth={1}
          />
          <text
            x={560 - padX - 6}
            y={Math.max(padY + 11, bandaY + 13)}
            textAnchor="end"
            className="fill-emerald-700 dark:fill-emerald-400 text-[10px] font-mono"
          >
            Zona óptima ({serie.rangoReferencia.min}–{serie.rangoReferencia.max})
          </text>

          {/* Guía vertical de punto activo */}
          {coords[idxSeguro] && (
            <line
              x1={coords[idxSeguro].cx}
              y1={padY}
              x2={coords[idxSeguro].cx}
              y2={padY + altoUtil}
              className="stroke-blue-500/35"
              strokeDasharray="3 3"
              strokeWidth={1}
            />
          )}

          {/* Curva longitudinal */}
          <path
            d={pathLinea}
            fill="none"
            className="stroke-blue-600 dark:stroke-blue-400"
            strokeWidth={2.25}
            strokeLinecap="round"
            strokeLinejoin="round"
          />

          {/* Nodos de medición interactivos */}
          {coords.map((c, idx) => {
            const meta = estadoClinicoEtiqueta(c.medicion.estado);
            const esActivo = idx === idxSeguro;
            return (
              <g
                key={`${c.medicion.fecha}-${idx}`}
                onClick={() => setIndiceActivo(idx)}
                onMouseEnter={() => setIndiceActivo(idx)}
                className="cursor-pointer"
              >
                <circle cx={c.cx} cy={c.cy} r={14} fill="transparent" />
                {esActivo && (
                  <circle
                    cx={c.cx}
                    cy={c.cy}
                    r={9}
                    fill="none"
                    stroke={meta.colorPunto}
                    strokeOpacity={0.35}
                    strokeWidth={2}
                  />
                )}
                <circle
                  cx={c.cx}
                  cy={c.cy}
                  r={esActivo ? 5.5 : 4.2}
                  fill={meta.colorPunto}
                  className="stroke-white dark:stroke-slate-900"
                  strokeWidth={1.75}
                />
                <text
                  x={c.cx}
                  y={202}
                  textAnchor="middle"
                  className={`text-[10px] font-mono ${
                    esActivo
                      ? "fill-slate-900 dark:fill-slate-100 font-semibold"
                      : "fill-slate-400 dark:fill-slate-500"
                  }`}
                >
                  {c.medicion.fecha.slice(0, 7)}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      {/* Selector accesible por teclado de fechas de analítica */}
      <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Fechas de medición">
        {escala.puntos.map((p, idx) => {
          const activo = idx === idxSeguro;
          return (
            <button
              key={`${p.medicion.fecha}-${idx}`}
              type="button"
              onClick={() => setIndiceActivo(idx)}
              className={`px-2.5 py-1 rounded-md text-xs font-mono tabular-nums transition-colors whitespace-nowrap shrink-0 ${
                activo
                  ? "bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900"
                  : "text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
              }`}
            >
              {p.medicion.fecha} ({p.medicion.valorCanonico} {serie.unidadCanonica})
            </button>
          );
        })}
      </div>
    </div>
  );
}

// ============================================================================
// 2. Proyección Patrimonial a 15 Años: Comprar vs Alquilar e Invertir
// ============================================================================

export function WealthProjectionChart({
  proyeccion,
  precioViviendaEur,
}: {
  proyeccion: ResultadoCurvaPatrimonio;
  precioViviendaEur: number;
}) {
  const [anioInspeccion, setAnioInspeccion] = useState<number>(10);
  const puntoSel = proyeccion.puntos[anioInspeccion] ?? proyeccion.puntos[proyeccion.puntos.length - 1];

  const todosValores = proyeccion.puntos.flatMap((p) => [
    p.patrimonioCompraEur,
    p.patrimonioAlquilerEur,
  ]);
  const minVal = Math.min(0, ...todosValores);
  const maxVal = Math.max(200000, ...todosValores) * 1.08;
  const span = Math.max(1, maxVal - minVal);

  const padX = 54;
  const padY = 20;
  const ancho = 580 - padX - 24;
  const alto = 215 - padY - 30;

  const aCoord = (anio: number, valor: number) => ({
    x: Number((padX + (anio / 15) * ancho).toFixed(1)),
    y: Number((padY + alto - ((valor - minVal) / span) * alto).toFixed(1)),
  });

  const pathCompra = proyeccion.puntos
    .map((p, i) => {
      const c = aCoord(p.anio, p.patrimonioCompraEur);
      return `${i === 0 ? "M" : "L"} ${c.x} ${c.y}`;
    })
    .join(" ");

  const pathAlquiler = proyeccion.puntos
    .map((p, i) => {
      const c = aCoord(p.anio, p.patrimonioAlquilerEur);
      return `${i === 0 ? "M" : "L"} ${c.x} ${c.y}`;
    })
    .join(" ");

  const xSel = aCoord(puntoSel.anio, puntoSel.patrimonioCompraEur).x;
  const ventajaAnioSel = puntoSel.patrimonioCompraEur - puntoSel.patrimonioAlquilerEur;

  return (
    <div className="space-y-4" data-testid="chart-wealth-projection">
      <div className="flex flex-wrap items-baseline justify-between gap-4 pb-3 border-b border-slate-200/80 dark:border-slate-800">
        <div>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Año {puntoSel.anio} · Vivienda {precioViviendaEur.toLocaleString("es-ES")} € (ITP 6% Madrid incluido)
          </p>
          <div className="mt-1 flex flex-wrap items-baseline gap-4">
            <div>
              <span className="text-xs text-slate-500 dark:text-slate-400 mr-1.5">Comprar:</span>
              <span className="text-lg font-semibold font-mono tabular-nums text-blue-600 dark:text-blue-400">
                {puntoSel.patrimonioCompraEur.toLocaleString("es-ES")} €
              </span>
            </div>
            <div>
              <span className="text-xs text-slate-500 dark:text-slate-400 mr-1.5">Alquilar + invertir:</span>
              <span className="text-lg font-semibold font-mono tabular-nums text-slate-700 dark:text-slate-300">
                {puntoSel.patrimonioAlquilerEur.toLocaleString("es-ES")} €
              </span>
            </div>
          </div>
        </div>

        <div className="text-right text-xs">
          <p
            className={`font-mono font-semibold tabular-nums ${
              ventajaAnioSel >= 0
                ? "text-emerald-700 dark:text-emerald-400"
                : "text-amber-700 dark:text-amber-400"
            }`}
          >
            {ventajaAnioSel >= 0 ? "▲ +" : "▼ "}
            {ventajaAnioSel.toLocaleString("es-ES")} € neto en año {puntoSel.anio}
          </p>
          <p className="text-slate-500 dark:text-slate-400 font-mono tabular-nums">
            {proyeccion.anioEquilibrio !== null
              ? `Punto de equilibrio (break-even): Año ${proyeccion.anioEquilibrio}`
              : "Alquiler supera a compra en horizonte 15 años"}
          </p>
        </div>
      </div>

      <div className="w-full overflow-x-auto">
        <svg
          viewBox="0 0 580 215"
          role="img"
          aria-label="Curva comparativa de patrimonio neto a 15 años entre comprar y alquilar"
          className="w-full h-auto min-w-[320px] select-none"
        >
          {[0, 0.5, 1].map((t) => {
            const y = padY + t * alto;
            const valK = Math.round((maxVal - t * span) / 1000);
            return (
              <g key={t}>
                <line
                  x1={padX}
                  y1={y}
                  x2={padX + ancho}
                  y2={y}
                  className="stroke-slate-200/80 dark:stroke-slate-800"
                  strokeWidth={1}
                />
                <text
                  x={padX - 8}
                  y={y + 4}
                  textAnchor="end"
                  className="fill-slate-400 dark:fill-slate-500 text-[10px] font-mono"
                >
                  {valK}k €
                </text>
              </g>
            );
          })}

          {/* Línea vertical de equilibrio */}
          {proyeccion.anioEquilibrio !== null && (
            <g>
              <line
                x1={aCoord(proyeccion.anioEquilibrio, minVal).x}
                y1={padY}
                x2={aCoord(proyeccion.anioEquilibrio, minVal).x}
                y2={padY + alto}
                className="stroke-emerald-500/50"
                strokeDasharray="4 3"
                strokeWidth={1.2}
              />
              <text
                x={aCoord(proyeccion.anioEquilibrio, minVal).x + 5}
                y={padY + 11}
                className="fill-emerald-700 dark:fill-emerald-400 text-[10px] font-mono"
              >
                Equilibrio: año {proyeccion.anioEquilibrio}
              </text>
            </g>
          )}

          {/* Crosshair año seleccionado */}
          <line
            x1={xSel}
            y1={padY}
            x2={xSel}
            y2={padY + alto}
            className="stroke-blue-500/35"
            strokeWidth={1}
          />

          {/* Curva Alquilar + Invertir (discontinua) */}
          <path
            d={pathAlquiler}
            fill="none"
            className="stroke-slate-400 dark:stroke-slate-500"
            strokeDasharray="5 4"
            strokeWidth={2}
          />

          {/* Curva Comprar (sólida principal) */}
          <path
            d={pathCompra}
            fill="none"
            className="stroke-blue-600 dark:stroke-blue-400"
            strokeWidth={2.5}
            strokeLinecap="round"
          />

          {/* Puntos interactivos cada año */}
          {proyeccion.puntos.map((p) => {
            const cCompra = aCoord(p.anio, p.patrimonioCompraEur);
            const activo = p.anio === puntoSel.anio;
            return (
              <g
                key={p.anio}
                onMouseEnter={() => setAnioInspeccion(p.anio)}
                onClick={() => setAnioInspeccion(p.anio)}
                className="cursor-pointer"
              >
                <rect x={cCompra.x - 12} y={padY} width={24} height={alto} fill="transparent" />
                {(activo || p.anio % 5 === 0) && (
                  <>
                    <circle
                      cx={cCompra.x}
                      cy={cCompra.y}
                      r={activo ? 5 : 3}
                      className="fill-blue-600 dark:fill-blue-400 stroke-white dark:stroke-slate-900"
                      strokeWidth={1.5}
                    />
                    <text
                      x={cCompra.x}
                      y={205}
                      textAnchor="middle"
                      className={`text-[10px] font-mono ${
                        activo
                          ? "fill-slate-900 dark:fill-slate-100 font-semibold"
                          : "fill-slate-400 dark:fill-slate-500"
                      }`}
                    >
                      Año {p.anio}
                    </text>
                  </>
                )}
              </g>
            );
          })}
        </svg>
      </div>

      <div className="flex items-center gap-3">
        <label
          htmlFor="scrubber-anio-patrimonio"
          className="text-xs text-slate-600 dark:text-slate-400 whitespace-nowrap shrink-0"
        >
          Inspeccionar horizonte:
        </label>
        <input
          id="scrubber-anio-patrimonio"
          type="range"
          min={0}
          max={15}
          step={1}
          value={anioInspeccion}
          onChange={(e) => setAnioInspeccion(Number(e.target.value))}
          className="flex-1 accent-blue-600"
        />
        <span className="text-xs font-mono tabular-nums text-slate-700 dark:text-slate-300 w-14 text-right">
          Año {anioInspeccion}
        </span>
      </div>
    </div>
  );
}

// ============================================================================
// 3. Mapa Multicriterio de Viviendas (Trayecto min vs Coste mensual eq.)
// ============================================================================

export function HousingScatterChart({
  inmuebles,
  perfil,
  seleccionadoId,
  onSeleccionar,
}: {
  inmuebles: InmuebleCandidato[];
  perfil: PerfilFinancieroFiscal;
  seleccionadoId?: string;
  onSeleccionar?: (inm: InmuebleCandidato) => void;
}) {
  const [internoId, setInternoId] = useState<string>(inmuebles[0]?.id ?? "");
  const activoId = seleccionadoId ?? internoId;

  const ingresosNetosMes =
    (perfil.ingresosBrutosTrabajoAnual * 0.74 + perfil.ingresosActividadAutonomoNeto * 0.78) / 12;
  const techoEsfuerzo30Eur = Math.round(ingresosNetosMes * 0.3);

  const enriquecidos = inmuebles.map((inm) => {
    const proy =
      inm.operacion === "compra"
        ? calcularCurvaPatrimonio15Anios({
            precioViviendaEur: inm.precioEur,
            ahorroInicialEur: perfil.ahorroLiquidoDisponible,
            alquilerMensualInicialEur: perfil.alquilerActualMes,
            interesHipotecaPct: 2.95,
            aniosHipoteca: 28,
          })
        : null;
    const costeMes =
      inm.operacion === "compra" && proy
        ? Math.round(proy.cuotaMensualHipotecaEur + inm.gastosComunidadMes + inm.ibiAnual / 12)
        : inm.precioEur;
    return { inm, costeMes };
  });

  const maxMin = Math.max(30, ...enriquecidos.map((e) => e.inm.minutosTrabajoTransporte + 4));
  const maxCoste = Math.max(techoEsfuerzo30Eur + 300, ...enriquecidos.map((e) => e.costeMes + 200));
  const minCoste = 900;

  const padX = 52;
  const padY = 20;
  const ancho = 560 - padX - 24;
  const alto = 205 - padY - 30;

  const xDeMin = (m: number) => Number((padX + (m / maxMin) * ancho).toFixed(1));
  const yDeCoste = (c: number) =>
    Number((padY + alto - ((c - minCoste) / Math.max(1, maxCoste - minCoste)) * alto).toFixed(1));

  const seleccionado = enriquecidos.find((e) => e.inm.id === activoId) ?? enriquecidos[0];
  const yTecho30 = yDeCoste(techoEsfuerzo30Eur);

  return (
    <div className="space-y-4" data-testid="chart-housing-scatter">
      {seleccionado && (
        <div className="flex flex-wrap items-baseline justify-between gap-3 pb-3 border-b border-slate-200/80 dark:border-slate-800">
          <div>
            <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              {seleccionado.inm.titulo}
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {seleccionado.inm.barrio} · {seleccionado.inm.superficieM2} m² · Cert.{" "}
              {seleccionado.inm.certificadoEnergetico} ·{" "}
              {seleccionado.inm.exterior ? `Exterior (${seleccionado.inm.orientacion})` : "Bajo interior"}
            </p>
          </div>
          <div className="text-right font-mono tabular-nums">
            <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              {seleccionado.costeMes.toLocaleString("es-ES")} €/mes eq. ·{" "}
              {seleccionado.inm.minutosTrabajoTransporte} min
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {seleccionado.inm.operacion === "compra"
                ? `Salida ${seleccionado.inm.precioEur.toLocaleString("es-ES")} € (${Math.round(
                    seleccionado.inm.precioEur / seleccionado.inm.superficieM2
                  ).toLocaleString("es-ES")} €/m²)`
                : "Alquiler directo"}
            </p>
          </div>
        </div>
      )}

      <div className="w-full overflow-x-auto">
        <svg
          viewBox="0 0 560 205"
          role="img"
          aria-label="Mapa de dispersión de viviendas según minutos al trabajo y coste mensual equivalente"
          className="w-full h-auto min-w-[320px] select-none"
        >
          {/* Zona ideal <= 25 min y <= 30% esfuerzo */}
          <rect
            x={padX}
            y={Math.max(padY, yTecho30)}
            width={xDeMin(25) - padX}
            height={Math.max(0, padY + alto - Math.max(padY, yTecho30))}
            className="fill-emerald-500/8 dark:fill-emerald-400/8"
          />

          {/* Techo recomendado del 30% de esfuerzo */}
          <line
            x1={padX}
            y1={yTecho30}
            x2={padX + ancho}
            y2={yTecho30}
            className="stroke-amber-500/60"
            strokeDasharray="4 4"
            strokeWidth={1}
          />
          <text
            x={padX + ancho - 4}
            y={yTecho30 - 5}
            textAnchor="end"
            className="fill-amber-700 dark:fill-amber-400 text-[10px] font-mono"
          >
            Tope 30% esfuerzo ({techoEsfuerzo30Eur} €/mes)
          </text>

          {/* Límite 25 min transporte */}
          <line
            x1={xDeMin(25)}
            y1={padY}
            x2={xDeMin(25)}
            y2={padY + alto}
            className="stroke-slate-300 dark:stroke-slate-700"
            strokeDasharray="3 3"
            strokeWidth={1}
          />
          <text
            x={xDeMin(25) + 5}
            y={padY + 11}
            textAnchor="start"
            className="fill-slate-500 dark:fill-slate-400 text-[10px] font-mono"
          >
            Meta ≤25 min
          </text>

          {/* Ejes base */}
          <line
            x1={padX}
            y1={padY + alto}
            x2={padX + ancho}
            y2={padY + alto}
            className="stroke-slate-300 dark:stroke-slate-700"
            strokeWidth={1}
          />
          <text
            x={padX + ancho / 2}
            y={200}
            textAnchor="middle"
            className="fill-slate-400 dark:fill-slate-500 text-[10px] font-mono"
          >
            Minutos en transporte público a Nuevos Ministerios →
          </text>

          {/* Burbujas por inmueble */}
          {enriquecidos.map(({ inm, costeMes }) => {
            const cx = xDeMin(inm.minutosTrabajoTransporte);
            const cy = yDeCoste(costeMes);
            const r = Math.max(6, Math.min(13, (inm.superficieM2 - 60) / 3.5 + 6));
            const activo = inm.id === activoId;
            const descartado = inm.estado === "descartado";
            const fill = descartado
              ? "#94a3b8"
              : inm.operacion === "alquiler"
                ? "#0ea5e9"
                : "#2563eb";

            return (
              <g
                key={inm.id}
                onClick={() => {
                  setInternoId(inm.id);
                  onSeleccionar?.(inm);
                }}
                onMouseEnter={() => setInternoId(inm.id)}
                className="cursor-pointer"
              >
                {activo && (
                  <circle
                    cx={cx}
                    cy={cy}
                    r={r + 4}
                    fill="none"
                    stroke={fill}
                    strokeOpacity={0.45}
                    strokeWidth={2}
                  />
                )}
                <circle
                  cx={cx}
                  cy={cy}
                  r={r}
                  fill={fill}
                  fillOpacity={descartado ? 0.45 : 0.85}
                  className="stroke-white dark:stroke-slate-900"
                  strokeWidth={1.5}
                />
                <text
                  x={cx}
                  y={cy - r - 4}
                  textAnchor="middle"
                  className={`text-[10px] font-mono ${
                    activo
                      ? "fill-slate-900 dark:fill-slate-100 font-semibold"
                      : "fill-slate-500 dark:fill-slate-400"
                  }`}
                >
                  {inm.barrio.split(" - ")[0]}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
    </div>
  );
}

// ============================================================================
// 4. Consumo Eléctrico Apilado 2.0TD (P1/P2/P3) + Desglose de Factura
// ============================================================================

export function Energy20TDChart({
  suministro,
  simulacion,
}: {
  suministro: SuministroEnergia;
  simulacion: SimulacionLuzEstado;
}) {
  const meses = suministro.consumoMensualKwh;
  const maxMesKwh = Math.max(250, ...meses.map((m) => m.p1Kwh + m.p2Kwh + m.p3Kwh));

  const actual = simulacion.ofertas[0];
  const optima = simulacion.mejorOferta;
  const maxAnualEur = Math.max(1, actual?.costeAnualConImpuestosEur ?? 1000);

  return (
    <div className="space-y-5" data-testid="chart-energy-20td">
      {/* Barras apiladas mensuales P1 / P2 / P3 */}
      <div>
        <div className="flex flex-wrap items-center justify-between gap-2 mb-2 text-xs text-slate-500 dark:text-slate-400">
          <span>
            Curva mensual ({simulacion.consumoAnualTotalKwh.toLocaleString("es-ES")} kWh/año ·{" "}
            {simulacion.porcentajeValleP3}% en valle P3)
          </span>
          <span className="font-mono">
            ■ P1 Punta · ■ P2 Llano · ■ P3 Valle
          </span>
        </div>

        <svg
          viewBox="0 0 540 150"
          role="img"
          aria-label="Consumo eléctrico mensual apilado por tramos horarios P1, P2 y P3"
          className="w-full h-auto select-none"
        >
          {meses.map((m, idx) => {
            const total = m.p1Kwh + m.p2Kwh + m.p3Kwh;
            const anchoCol = Math.min(48, Math.floor(440 / Math.max(1, meses.length)));
            const gap = Math.floor((500 - anchoCol * meses.length) / Math.max(1, meses.length));
            const x = 24 + idx * (anchoCol + gap);
            const hTotal = (total / maxMesKwh) * 104;
            const hP3 = (m.p3Kwh / total) * hTotal;
            const hP2 = (m.p2Kwh / total) * hTotal;
            const hP1 = (m.p1Kwh / total) * hTotal;
            const base = 124;

            return (
              <g key={m.mes}>
                {/* Valle P3 (abajo) */}
                <rect
                  x={x}
                  y={base - hP3}
                  width={anchoCol}
                  height={hP3}
                  rx={2}
                  className="fill-emerald-500/85"
                />
                {/* Llano P2 (medio) */}
                <rect
                  x={x}
                  y={base - hP3 - hP2}
                  width={anchoCol}
                  height={hP2}
                  className="fill-blue-500/85"
                />
                {/* Punta P1 (arriba) */}
                <rect
                  x={x}
                  y={base - hP3 - hP2 - hP1}
                  width={anchoCol}
                  height={hP1}
                  rx={2}
                  className="fill-amber-500/90"
                />
                <text
                  x={x + anchoCol / 2}
                  y={base - hTotal - 5}
                  textAnchor="middle"
                  className="fill-slate-600 dark:fill-slate-300 text-[10px] font-mono"
                >
                  {total}
                </text>
                <text
                  x={x + anchoCol / 2}
                  y={140}
                  textAnchor="middle"
                  className="fill-slate-400 dark:fill-slate-500 text-[10px] font-mono"
                >
                  {m.mes.slice(2)}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      {/* Comparativa horizontal de desglose anual (Potencia · Energía · Impuestos) */}
      {actual && optima && (
        <div className="space-y-3 pt-3 border-t border-slate-200/80 dark:border-slate-800">
          {[
            { etiqueta: "Contrato actual", item: actual },
            { etiqueta: "Óptimo CNMC 2026", item: optima },
          ].map(({ etiqueta, item }) => {
            const wPot = (item.desglose.terminoPotenciaEur / maxAnualEur) * 100;
            const wEn = (item.desglose.terminoEnergiaEur / maxAnualEur) * 100;
            const wImp = (item.desglose.impuestosYContadorEur / maxAnualEur) * 100;
            return (
              <div key={item.id} className="space-y-1">
                <div className="flex items-baseline justify-between text-xs">
                  <span className="font-medium text-slate-700 dark:text-slate-300">
                    {etiqueta} (P1 {item.potenciaRecomendadaP1Kw} kW)
                  </span>
                  <span className="font-mono font-semibold tabular-nums text-slate-900 dark:text-slate-100">
                    {item.costeAnualConImpuestosEur.toFixed(2)} €/año ({item.costeMensualMedioEur.toFixed(2)} €/mes)
                  </span>
                </div>
                <svg
                  viewBox="0 0 100 6"
                  preserveAspectRatio="none"
                  className="h-2.5 w-full rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden block"
                  aria-hidden="true"
                >
                  <rect x={0} y={0} width={wPot} height={6} className="fill-amber-500" />
                  <rect x={wPot} y={0} width={wEn} height={6} className="fill-blue-600" />
                  <rect x={wPot + wEn} y={0} width={wImp} height={6} className="fill-slate-400 dark:fill-slate-500" />
                </svg>
                <p className="text-[11px] font-mono tabular-nums text-slate-500 dark:text-slate-400">
                  Potencia {item.desglose.terminoPotenciaEur.toFixed(0)} € · Energía{" "}
                  {item.desglose.terminoEnergiaEur.toFixed(0)} € · IEE+IVA{" "}
                  {item.desglose.impuestosYContadorEur.toFixed(0)} €
                </p>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

// ============================================================================
// 5. Anillo de Concordancia W de Kendall + Podio Kemeny-Young del Consejo
// ============================================================================

export function CouncilConsensusRing({
  kendallW,
  opciones,
  rankingKemeny,
  propuestas,
}: {
  kendallW: number;
  opciones: OpcionConsejo[];
  rankingKemeny: string[];
  propuestas: PropuestaConsejo[];
}) {
  const radio = 42;
  const circunferencia = 2 * Math.PI * radio;
  const wClamped = Math.max(0, Math.min(1, kendallW));
  const dashOffset = Number((circunferencia * (1 - wClamped)).toFixed(2));

  const textoNivel =
    wClamped >= 0.75
      ? "Consenso unánime"
      : wClamped >= 0.5
        ? "Mayoría sólida"
        : "Debate dividido";

  return (
    <div
      className="grid grid-cols-1 sm:grid-cols-[148px_1fr] items-center gap-6"
      data-testid="chart-council-consensus"
    >
      <div className="flex flex-col items-center">
        <svg
          viewBox="0 0 110 110"
          role="img"
          aria-label={`Concordancia W de Kendall de ${wClamped.toFixed(2)}`}
          className="w-28 h-28"
        >
          <circle
            cx={55}
            cy={55}
            r={radio}
            fill="none"
            className="stroke-slate-200 dark:stroke-slate-800"
            strokeWidth={8}
          />
          <circle
            cx={55}
            cy={55}
            r={radio}
            fill="none"
            transform="rotate(-90 55 55)"
            strokeDasharray={circunferencia}
            strokeDashoffset={dashOffset}
            strokeLinecap="round"
            className="stroke-blue-600 dark:stroke-blue-400"
            strokeWidth={8}
          />
          <text
            x={55}
            y={53}
            textAnchor="middle"
            className="fill-slate-900 dark:fill-slate-100 text-lg font-semibold font-mono"
          >
            {wClamped.toFixed(2)}
          </text>
          <text
            x={55}
            y={68}
            textAnchor="middle"
            className="fill-slate-500 dark:fill-slate-400 text-[9px] font-mono"
          >
            Kendall W
          </text>
        </svg>
        <span className="mt-1 text-xs font-medium text-slate-700 dark:text-slate-300">
          {textoNivel}
        </span>
      </div>

      <div className="space-y-3">
        {rankingKemeny.map((opId, posicion) => {
          const op = opciones.find((o) => o.id === opId);
          const votosDirectos = propuestas.filter((p) => p.recomendacionId === opId).length;
          const totalAsientos = Math.max(1, propuestas.length);
          const pesoVisual = Math.max(
            18,
            Math.round(((rankingKemeny.length - posicion) / rankingKemeny.length) * 100)
          );
          return (
            <div key={opId} className="space-y-1">
              <div className="flex items-baseline justify-between gap-2 text-xs">
                <span className="font-medium text-slate-900 dark:text-slate-100 truncate">
                  {posicion + 1}. {op?.titulo ?? opId}
                </span>
                <span className="font-mono tabular-nums text-slate-500 dark:text-slate-400 shrink-0">
                  {votosDirectos}/{totalAsientos} asientos
                </span>
              </div>
              <svg
                viewBox="0 0 100 6"
                preserveAspectRatio="none"
                className="h-2 w-full rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden block"
                aria-hidden="true"
              >
                <rect
                  x={0}
                  y={0}
                  width={pesoVisual}
                  height={6}
                  className={
                    posicion === 0
                      ? "fill-blue-600 dark:fill-blue-500"
                      : "fill-slate-400 dark:fill-slate-600"
                  }
                />
              </svg>
            </div>
          );
        })}
      </div>
    </div>
  );
}
