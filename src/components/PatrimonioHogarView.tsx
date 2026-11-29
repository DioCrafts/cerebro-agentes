import { useState } from "react";
import { Check, RotateCcw, Save } from "lucide-react";
import { api } from "../api";
import {
  Energy20TDChart,
  HousingScatterChart,
  WealthProjectionChart,
} from "./charts/InteractiveCharts";
import {
  calcularCurvaPatrimonio15Anios,
  construirHitosBitemporales,
  simularIrpfReactivo,
  simularLuzReactiva,
  type IdHitoBitemporal,
} from "../utils/analytics";
import type { BootstrapResponse, InmuebleCandidato } from "../types";

export function PatrimonioHogarView({
  datos,
  onRefrescar,
}: {
  datos: BootstrapResponse;
  onRefrescar: () => Promise<void>;
}) {
  const hitos = construirHitosBitemporales(datos.gemelo, datos.bovedaSalud);
  const [hitoId, setHitoId] = useState<IdHitoBitemporal>("hoy_vigente");

  // Parámetros reactivos en vivo (0 ms de latencia al mover sliders)
  const [precioVivienda, setPrecioVivienda] = useState<number>(
    datos.gemelo.inmuebles[0]?.precioEur ?? 398000
  );
  const [interesHipoteca, setInteresHipoteca] = useState<number>(2.95);
  const [aniosHipoteca, setAniosHipoteca] = useState<number>(28);
  const [liquidezDisponible, setLiquidezDisponible] = useState<number>(
    datos.gemelo.finanzasFiscal.ahorroLiquidoDisponible
  );
  const [potenciaP1Kw, setPotenciaP1Kw] = useState<number>(
    datos.gemelo.suministroLuz.potenciaP1Kw
  );
  const [aportacionPlanEur, setAportacionPlanEur] = useState<number>(
    datos.gemelo.finanzasFiscal.aportacionPlanPensionesIndividual
  );
  const [inmuebleSelId, setInmuebleSelId] = useState<string>(
    datos.gemelo.inmuebles[0]?.id ?? ""
  );
  const [guardando, setGuardando] = useState(false);
  const [guardadoOk, setGuardadoOk] = useState(false);

  const aplicarHitoTemporal = (id: IdHitoBitemporal) => {
    setHitoId(id);
    const encontrado = hitos.find((h) => h.id === id);
    if (encontrado) {
      setLiquidezDisponible(encontrado.liquidezDisponibleEur);
      setPotenciaP1Kw(encontrado.potenciaP1Kw);
      setAportacionPlanEur(encontrado.aportacionPrevisionEur);
    }
  };

  const restaurarActual = () => {
    setHitoId("hoy_vigente");
    setPrecioVivienda(datos.gemelo.inmuebles[0]?.precioEur ?? 398000);
    setInteresHipoteca(2.95);
    setAniosHipoteca(28);
    setLiquidezDisponible(datos.gemelo.finanzasFiscal.ahorroLiquidoDisponible);
    setPotenciaP1Kw(datos.gemelo.suministroLuz.potenciaP1Kw);
    setAportacionPlanEur(datos.gemelo.finanzasFiscal.aportacionPlanPensionesIndividual);
    setGuardadoOk(false);
  };

  const guardarEnGemelo = async () => {
    setGuardando(true);
    setGuardadoOk(false);
    try {
      await api.simularFinanzasYLuz({
        potenciaP1Kw,
        aportacionPlanPensionesIndividual: aportacionPlanEur,
        ahorroLiquidoDisponible: liquidezDisponible,
        precioViviendaSimulada: precioVivienda,
        interesAnualPct: interesHipoteca,
        aniosHipoteca,
      });
      await onRefrescar();
      setGuardadoOk(true);
    } finally {
      setGuardando(false);
    }
  };

  const handleSeleccionarInmueble = (inm: InmuebleCandidato) => {
    setInmuebleSelId(inm.id);
    if (inm.operacion === "compra") {
      setPrecioVivienda(inm.precioEur);
    }
  };

  const curvaPatrimonio = calcularCurvaPatrimonio15Anios({
    precioViviendaEur: precioVivienda,
    ahorroInicialEur: liquidezDisponible,
    alquilerMensualInicialEur: datos.gemelo.finanzasFiscal.alquilerActualMes,
    interesHipotecaPct: interesHipoteca,
    aniosHipoteca,
  });

  const simLuzViva = simularLuzReactiva(datos.gemelo.suministroLuz, potenciaP1Kw);
  const simIrpfVivo = simularIrpfReactivo(datos.gemelo.finanzasFiscal, aportacionPlanEur);
  const hitoActivo = hitos.find((h) => h.id === hitoId) ?? hitos[1];

  return (
    <div className="space-y-6">
      {/* Barra de Viaje en el Tiempo (Grafo Bitemporal) */}
      <section className="rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              Línea temporal de tu Gemelo Digital
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 font-mono">
              {hitoActivo.ventanaValidez}
            </p>
          </div>

          <div
            role="tablist"
            aria-label="Hitos temporales del Gemelo Digital"
            className="flex items-center gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-900 overflow-x-auto"
          >
            {hitos.map((h) => {
              const activo = h.id === hitoId;
              return (
                <button
                  key={h.id}
                  type="button"
                  role="tab"
                  aria-selected={activo}
                  onClick={() => aplicarHitoTemporal(h.id)}
                  className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                    activo
                      ? "bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-xs"
                      : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200"
                  }`}
                >
                  {h.etiqueta}
                </button>
              );
            })}
          </div>
        </div>

        <p className="text-xs text-slate-600 dark:text-slate-300">{hitoActivo.resumenEstado}</p>
      </section>

      {/* Consola de Simulación en Tiempo Real (Izquierda) + Proyección Patrimonial 15 años (Derecha) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        <section
          aria-label="Controles de simulación patrimonial, energética y fiscal"
          className="xl:col-span-4 rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-5"
        >
          <div className="flex items-center justify-between gap-2 pb-3 border-b border-slate-200/80 dark:border-slate-800">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Parámetros interactivos
            </h3>
            <button
              type="button"
              onClick={restaurarActual}
              className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-900 dark:hover:text-slate-200 whitespace-nowrap shrink-0"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Restaurar</span>
            </button>
          </div>

          <div className="space-y-4 text-xs">
            {/* Slider 1: Precio de vivienda */}
            <div className="space-y-1">
              <div className="flex items-baseline justify-between gap-3">
                <label htmlFor="slider-precio-vivienda" className="text-slate-600 dark:text-slate-300 font-medium">
                  Precio compra vivienda
                </label>
                <span className="font-mono font-semibold tabular-nums text-slate-900 dark:text-slate-100 whitespace-nowrap shrink-0">
                  {precioVivienda.toLocaleString("es-ES")} €
                </span>
              </div>
              <input
                id="slider-precio-vivienda"
                type="range"
                min={260000}
                max={540000}
                step={2000}
                value={precioVivienda}
                onChange={(e) => setPrecioVivienda(Number(e.target.value))}
                className="w-full accent-blue-600"
              />
              <p className="text-[11px] font-mono tabular-nums text-slate-500 dark:text-slate-400">
                Entrada 20% + ITP 6% Madrid: {curvaPatrimonio.desembolsoInicialEur.toLocaleString("es-ES")} € ·
                Caja restante:{" "}
                <span
                  className={
                    curvaPatrimonio.colchonRespetado
                      ? "text-emerald-700 dark:text-emerald-400 font-semibold"
                      : "text-rose-600 dark:text-rose-400 font-semibold"
                  }
                >
                  {curvaPatrimonio.liquidezTrasCompraEur.toLocaleString("es-ES")} €
                </span>
              </p>
            </div>

            {/* Slider 2: Tipo de interés hipoteca */}
            <div className="space-y-1">
              <div className="flex items-baseline justify-between gap-3">
                <label htmlFor="slider-tin-hipoteca" className="text-slate-600 dark:text-slate-300 font-medium">
                  Interés hipotecario fijo (TIN)
                </label>
                <span className="font-mono font-semibold tabular-nums text-slate-900 dark:text-slate-100 whitespace-nowrap shrink-0">
                  {interesHipoteca.toFixed(2)} % · {aniosHipoteca} años
                </span>
              </div>
              <input
                id="slider-tin-hipoteca"
                type="range"
                min={1.8}
                max={4.8}
                step={0.05}
                value={interesHipoteca}
                onChange={(e) => setInteresHipoteca(Number(e.target.value))}
                className="w-full accent-blue-600"
              />
              <p className="text-[11px] font-mono tabular-nums text-slate-500 dark:text-slate-400">
                Cuota francesa: {curvaPatrimonio.cuotaMensualHipotecaEur.toFixed(2)} €/mes
              </p>
            </div>

            {/* Slider 3: Liquidez disponible */}
            <div className="space-y-1">
              <div className="flex items-baseline justify-between gap-3">
                <label htmlFor="slider-liquidez" className="text-slate-600 dark:text-slate-300 font-medium">
                  Ahorro líquido disponible
                </label>
                <span className="font-mono font-semibold tabular-nums text-slate-900 dark:text-slate-100 whitespace-nowrap shrink-0">
                  {liquidezDisponible.toLocaleString("es-ES")} €
                </span>
              </div>
              <input
                id="slider-liquidez"
                type="range"
                min={80000}
                max={220000}
                step={1000}
                value={liquidezDisponible}
                onChange={(e) => setLiquidezDisponible(Number(e.target.value))}
                className="w-full accent-blue-600"
              />
            </div>

            {/* Slider 4: Potencia eléctrica P1 */}
            <div className="space-y-1 pt-2 border-t border-slate-200/70 dark:border-slate-800">
              <div className="flex items-baseline justify-between gap-3">
                <label htmlFor="slider-potencia-p1" className="text-slate-600 dark:text-slate-300 font-medium">
                  Potencia contratada P1 (2.0TD)
                </label>
                <span className="font-mono font-semibold tabular-nums text-slate-900 dark:text-slate-100 whitespace-nowrap shrink-0">
                  {potenciaP1Kw.toFixed(2)} kW
                </span>
              </div>
              <input
                id="slider-potencia-p1"
                type="range"
                min={3.45}
                max={6.9}
                step={0.15}
                value={potenciaP1Kw}
                onChange={(e) => setPotenciaP1Kw(Number(e.target.value))}
                className="w-full accent-blue-600"
              />
              <p className="text-[11px] font-mono tabular-nums text-slate-500 dark:text-slate-400">
                Pico real maxímetro: 4,10 kW · Factura óptima:{" "}
                {simLuzViva.mejorOferta.costeAnualConImpuestosEur.toFixed(0)} €/año
              </p>
            </div>

            {/* Slider 5: Aportación Plan Pensiones individual */}
            <div className="space-y-1 pt-2 border-t border-slate-200/70 dark:border-slate-800">
              <div className="flex items-baseline justify-between gap-3">
                <label htmlFor="slider-plan-irpf" className="text-slate-600 dark:text-slate-300 font-medium">
                  Plan individual (art. 52 LIRPF)
                </label>
                <span className="font-mono font-semibold tabular-nums text-slate-900 dark:text-slate-100 whitespace-nowrap shrink-0">
                  {aportacionPlanEur.toLocaleString("es-ES")} € / 1.500 €
                </span>
              </div>
              <input
                id="slider-plan-irpf"
                type="range"
                min={0}
                max={1500}
                step={50}
                value={aportacionPlanEur}
                onChange={(e) => setAportacionPlanEur(Number(e.target.value))}
                className="w-full accent-blue-600"
              />
              <p className="text-[11px] font-mono tabular-nums text-slate-500 dark:text-slate-400">
                Cuota IRPF: {simIrpfVivo.cuotaIntegraEstimada.toLocaleString("es-ES")} € (marginal{" "}
                {simIrpfVivo.tipoMarginalPct}%)
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={guardando}
            onClick={() => void guardarEnGemelo()}
            className="w-full inline-flex items-center justify-center gap-2 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 px-4 py-2 text-xs font-medium text-white transition-colors whitespace-nowrap"
          >
            {guardadoOk ? <Check className="w-3.5 h-3.5" /> : <Save className="w-3.5 h-3.5" />}
            <span>
              {guardando
                ? "Sincronizando Gemelo..."
                : guardadoOk
                  ? "Parámetros sincronizados en el Gemelo"
                  : "Guardar simulación en mi Gemelo Digital"}
            </span>
          </button>
        </section>

        {/* Gráfica Principal: Patrimonio Neto a 15 Años */}
        <section className="xl:col-span-8 rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-4">
          <div>
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Proyección patrimonial neta a 15 años (Compra vs Alquiler + Cartera indexada)
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Modeliza amortización francesa mes a mes, ITP 6% Madrid, revalorización del inmueble (3,1%/año) y coste de oportunidad del capital líquido (5,2%/año).
            </p>
          </div>

          <WealthProjectionChart
            proyeccion={curvaPatrimonio}
            precioViviendaEur={precioVivienda}
          />
        </section>
      </div>

      {/* Segunda Fila: Mapa de Viviendas + Auditoría Eléctrica 2.0TD e IRPF */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
        <section className="rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-4">
          <div>
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Explorador multicriterio de vivienda en Madrid
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Haz clic en cualquier burbuja para cargar su precio de compra en el simulador patrimonial.
            </p>
          </div>

          <HousingScatterChart
            inmuebles={datos.gemelo.inmuebles}
            perfil={{
              ...datos.gemelo.finanzasFiscal,
              ahorroLiquidoDisponible: liquidezDisponible,
            }}
            seleccionadoId={inmuebleSelId}
            onSeleccionar={handleSeleccionarInmueble}
          />

          <div className="overflow-x-auto pt-2 border-t border-slate-200/80 dark:border-slate-800">
            <table className="w-full text-left text-xs tabular-nums">
              <thead>
                <tr className="text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
                  <th className="py-2 pr-2 font-medium">Inmueble</th>
                  <th className="py-2 px-2 font-medium text-right">Precio</th>
                  <th className="py-2 px-2 font-medium text-right">Trayecto</th>
                  <th className="py-2 pl-2 font-medium text-right">Estado</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                {datos.gemelo.inmuebles.map((inm) => (
                  <tr
                    key={inm.id}
                    onClick={() => handleSeleccionarInmueble(inm)}
                    className={`cursor-pointer transition-colors ${
                      inm.id === inmuebleSelId
                        ? "bg-blue-50/60 dark:bg-blue-950/30"
                        : "hover:bg-slate-50 dark:hover:bg-slate-800/40"
                    }`}
                  >
                    <td className="py-2 pr-2 font-medium text-slate-900 dark:text-slate-100">
                      {inm.barrio.split(" - ")[0]} · {inm.superficieM2} m²
                    </td>
                    <td className="py-2 px-2 text-right font-mono text-slate-700 dark:text-slate-300">
                      {inm.precioEur.toLocaleString("es-ES")}{" "}
                      {inm.operacion === "alquiler" ? "€/mes" : "€"}
                    </td>
                    <td className="py-2 px-2 text-right font-mono text-slate-600 dark:text-slate-400">
                      {inm.minutosTrabajoTransporte} min
                    </td>
                    <td className="py-2 pl-2 text-right">
                      <span
                        className={
                          inm.estado === "finalista"
                            ? "text-emerald-700 dark:text-emerald-400 font-medium"
                            : inm.estado === "descartado"
                              ? "text-slate-400 dark:text-slate-500"
                              : "text-blue-600 dark:text-blue-400"
                        }
                      >
                        {inm.estado === "finalista"
                          ? "✓ Finalista"
                          : inm.estado === "descartado"
                            ? "✕ Descartado"
                            : "● Activo"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-5">
          <div>
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Suministro eléctrico 2.0TD y cierre fiscal IRPF 2026
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              CUPS {datos.gemelo.suministroLuz.cups} · Escala agregada Madrid LIRPF art. 63
            </p>
          </div>

          <Energy20TDChart
            suministro={{
              ...datos.gemelo.suministroLuz,
              potenciaP1Kw,
            }}
            simulacion={simLuzViva}
          />

          {/* Resumen Fiscal Compacto */}
          <div className="pt-4 border-t border-slate-200/80 dark:border-slate-800 grid grid-cols-3 gap-4 text-xs tabular-nums">
            <div>
              <p className="text-slate-500 dark:text-slate-400">Cuota íntegra IRPF</p>
              <p className="mt-0.5 text-base font-semibold font-mono text-slate-900 dark:text-slate-100">
                {simIrpfVivo.cuotaIntegraEstimada.toLocaleString("es-ES")} €
              </p>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Tipo efectivo {simIrpfVivo.tipoMedioEfectivoPct}%
              </p>
            </div>
            <div>
              <p className="text-slate-500 dark:text-slate-400">Ahorro ya capturado</p>
              <p className="mt-0.5 text-base font-semibold font-mono text-emerald-700 dark:text-emerald-400">
                +{simIrpfVivo.ahorroYaCapturadoPlanEur.toFixed(0)} €
              </p>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Marginal {simIrpfVivo.tipoMarginalPct}%
              </p>
            </div>
            <div>
              <p className="text-slate-500 dark:text-slate-400">Margen exprimible RETA</p>
              <p className="mt-0.5 text-base font-semibold font-mono text-blue-600 dark:text-blue-400">
                +{simIrpfVivo.ahorroPotencialPlanPensionesEur.toFixed(0)} €
              </p>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Hasta {simIrpfVivo.margenAdicionalPrevisionEur.toLocaleString("es-ES")} € extra
              </p>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
