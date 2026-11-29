import React, { useState } from "react";
import { Activity, Calculator, HeartPulse, Lock, Plus, ShieldCheck } from "lucide-react";
import { api } from "../api";
import type { BootstrapResponse, SerieBiomarcador, UnidadCifra } from "../types";

interface Props {
  datos: BootstrapResponse;
  onRefrescar: () => Promise<void>;
}

const UNIDADES_ENTRADA_POR_LOINC: Record<string, UnidadCifra[]> = {
  "1989-3": ["nmol/L", "ng/mL"],
  "2276-4": ["ng/mL", "nmol/L"],
  "3016-3": ["mUI/L"],
  "13457-7": ["mmol/L", "mg/dL"],
  "4548-4": ["%"],
};

function Sparkline({ serie }: { serie: SerieBiomarcador }) {
  const ordenadas = [...serie.mediciones].sort((a, b) => a.fecha.localeCompare(b.fecha));
  if (ordenadas.length < 2) return null;
  const vals = ordenadas.map((m) => m.valorCanonico);
  const min = Math.min(...vals, serie.rangoReferencia.min) * 0.85;
  const max = Math.max(...vals, serie.rangoReferencia.max) * 1.15;
  const span = Math.max(0.1, max - min);
  const w = 108;
  const h = 28;
  const pts = ordenadas
    .map((m, idx) => {
      const x = (idx / (ordenadas.length - 1)) * (w - 8) + 4;
      const y = h - 4 - ((m.valorCanonico - min) / span) * (h - 8);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <svg width={w} height={h} aria-hidden="true" className="inline-block align-middle">
      <polyline
        fill="none"
        stroke="currentColor"
        strokeWidth="1.75"
        points={pts}
        className="text-blue-600 dark:text-blue-400"
      />
    </svg>
  );
}

export function GemeloSaludView({ datos, onRefrescar }: Props) {
  // Estado formulario analítica clínica LOINC/UCUM
  const [codigoLoinc, setCodigoLoinc] = useState("1989-3");
  const [fechaMedicion, setFechaMedicion] = useState("2026-11-20");
  const laboratorio = "Hospital Universitario La Paz";
  const [valorMedicion, setValorMedicion] = useState("85");
  const [unidadMedicion, setUnidadMedicion] = useState<UnidadCifra>("nmol/L");
  const [mensajeSalud, setMensajeSalud] = useState<string | null>(null);
  const [errorSalud, setErrorSalud] = useState<string | null>(null);
  const [guardandoSalud, setGuardandoSalud] = useState(false);

  // Estado simulador determinista Luz 2.0TD + IRPF 2026 + Hipoteca
  const [potenciaP1, setPotenciaP1] = useState(datos.gemelo.suministroLuz.potenciaP1Kw);
  const [planPensiones, setPlanPensiones] = useState(
    datos.gemelo.finanzasFiscal.aportacionPlanPensionesIndividual
  );
  const [liquidez, setLiquidez] = useState(datos.gemelo.finanzasFiscal.ahorroLiquidoDisponible);
  const [precioVivienda, setPrecioVivienda] = useState(398000);
  const [interesHipoteca, setInteresHipoteca] = useState(2.95);
  const [cuotaHipoteca, setCuotaHipoteca] = useState<{
    cuotaMensualEur: number;
    interesesTotalesEur: number;
  } | null>(null);
  const [simulando, setSimulando] = useState(false);

  const handleLoincChange = (nuevoLoinc: string) => {
    setCodigoLoinc(nuevoLoinc);
    const unidades = UNIDADES_ENTRADA_POR_LOINC[nuevoLoinc] ?? ["ng/mL"];
    setUnidadMedicion(unidades[0]);
  };

  const alternarConsentimiento = async () => {
    setErrorSalud(null);
    await api.cambiarConsentimientoSalud(!datos.bovedaSalud.consentimientoExplicito);
    await onRefrescar();
  };

  const registrarAnalitica = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorSalud(null);
    setMensajeSalud(null);
    const num = Number(valorMedicion);
    if (!Number.isFinite(num) || num <= 0 || !/^\d{4}-\d{2}-\d{2}$/.test(fechaMedicion)) {
      setErrorSalud("Introduce una fecha válida (AAAA-MM-DD) y un valor numérico mayor que cero.");
      return;
    }
    setGuardandoSalud(true);
    try {
      const res = await api.registrarMedicionSalud({
        codigoLoinc,
        fecha: fechaMedicion,
        laboratorio,
        valor: num,
        unidad: unidadMedicion,
      });
      setMensajeSalud(
        `Registrado: ${res.medicion.valorOriginal} ${res.medicion.unidadOriginal} → normalizado UCUM a ${res.medicion.valorCanonico} ${res.medicion.unidadCanonica} (${res.medicion.estado.toUpperCase()}).`
      );
      await onRefrescar();
    } catch (err) {
      setErrorSalud(err instanceof Error ? err.message : "Error al guardar medición clínica.");
    } finally {
      setGuardandoSalud(false);
    }
  };

  const ejecutarSimulacion = async (e: React.FormEvent) => {
    e.preventDefault();
    setSimulando(true);
    try {
      const res = await api.simularFinanzasYLuz({
        potenciaP1Kw: potenciaP1,
        aportacionPlanPensionesIndividual: planPensiones,
        ahorroLiquidoDisponible: liquidez,
        precioViviendaSimulada: precioVivienda,
        interesAnualPct: interesHipoteca,
        aniosHipoteca: 28,
      });
      setCuotaHipoteca(res.simulacionHipoteca);
      await onRefrescar();
    } finally {
      setSimulando(false);
    }
  };

  const boveda = datos.bovedaSalud;
  const analisis = datos.saludAnalisis;

  return (
    <div className="space-y-6">
      {/* 1. Bóveda de Salud Segregada LOINC / UCUM */}
      <section className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-slate-200 dark:border-slate-800">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2">
              <HeartPulse className="w-4 h-4 text-rose-600 dark:text-rose-400" />
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Bóveda Clínica Longitudinal (LOINC + Conversión Dimensional UCUM)
              </h2>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Segregada criptográficamente del resto de ámbitos ({boveda.cifradoAtRestSimulado}) · Sin prescripción autónoma
            </p>
          </div>

          <button
            type="button"
            onClick={alternarConsentimiento}
            className={`inline-flex items-center gap-2 rounded-lg border px-3.5 py-2 text-xs font-medium transition-colors shrink-0 ${
              boveda.consentimientoExplicito
                ? "border-emerald-300 dark:border-emerald-800 bg-emerald-50/70 dark:bg-emerald-950/30 text-emerald-800 dark:text-emerald-300"
                : "border-slate-300 dark:border-slate-700 bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200"
            }`}
          >
            {boveda.consentimientoExplicito ? (
              <>
                <ShieldCheck className="w-4 h-4" />
                Consentimiento activo (Cerrar bóveda)
              </>
            ) : (
              <>
                <Lock className="w-4 h-4" />
                Bóveda bloqueada (Activar consentimiento)
              </>
            )}
          </button>
        </div>

        {!boveda.consentimientoExplicito ? (
          <div className="py-6 text-sm text-slate-600 dark:text-slate-400">
            La Bóveda de Salud está cerrada por revocación de consentimiento. Ningún agente ni simulador puede leer tus biomarcadores hasta que vuelvas a autorizarlo.
          </div>
        ) : (
          <>
            {/* Tabla longitudinal de biomarcadores */}
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs tabular-nums">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
                    <th className="py-2 pr-3 font-medium">Biomarcador y LOINC</th>
                    <th className="py-2 px-3 font-medium">Rango ref.</th>
                    <th className="py-2 px-3 font-medium">Serie histórica (UCUM canónico)</th>
                    <th className="py-2 px-3 font-medium">Tendencia</th>
                    <th className="py-2 pl-3 font-medium text-right">Último valor</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {boveda.seriesBiomarcadores.map((serie) => {
                    const ordenadas = [...serie.mediciones].sort((a, b) => a.fecha.localeCompare(b.fecha));
                    const ultima = ordenadas[ordenadas.length - 1];
                    return (
                      <tr key={serie.codigoLoinc}>
                        <td className="py-3 pr-3 align-middle">
                          <p className="font-semibold text-slate-900 dark:text-slate-100">{serie.nombre}</p>
                          <p className="font-mono text-slate-500 dark:text-slate-400">
                            LOINC {serie.codigoLoinc} · {serie.categoria}
                          </p>
                        </td>
                        <td className="py-3 px-3 align-middle font-mono text-slate-600 dark:text-slate-400">
                          {serie.rangoReferencia.min}–{serie.rangoReferencia.max} {serie.unidadCanonica}
                        </td>
                        <td className="py-3 px-3 align-middle font-mono text-slate-700 dark:text-slate-300">
                          {ordenadas
                            .map((m) =>
                              m.unidadOriginal !== m.unidadCanonica
                                ? `${m.fecha.slice(0, 7)}: ${m.valorCanonico} (${m.valorOriginal} ${m.unidadOriginal})`
                                : `${m.fecha.slice(0, 7)}: ${m.valorCanonico}`
                            )
                            .join(" → ")}
                        </td>
                        <td className="py-3 px-3 align-middle">
                          <Sparkline serie={serie} />
                        </td>
                        <td className="py-3 pl-3 align-middle text-right font-mono">
                          {ultima && (
                            <div>
                              <span
                                className={
                                  ultima.estado === "normal"
                                    ? "font-semibold text-emerald-700 dark:text-emerald-400"
                                    : ultima.estado === "critico"
                                      ? "font-semibold text-rose-700 dark:text-rose-400"
                                      : "font-semibold text-amber-700 dark:text-amber-400"
                                }
                              >
                                {ultima.valorCanonico} {serie.unidadCanonica}
                              </span>
                              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                                {ultima.estado.toUpperCase()}
                              </p>
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Patrones fisiológicos + Preguntas sugeridas para el médico */}
            {analisis && (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 pt-4 border-t border-slate-200 dark:border-slate-800">
                <div className="space-y-2">
                  <h3 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                    Correlaciones fisiológicas detectadas ({analisis.fueraDeRango.length} marcadores fuera de rango)
                  </h3>
                  <ul className="list-disc pl-4 space-y-1.5 text-xs text-slate-700 dark:text-slate-300">
                    {analisis.patronesClinicosDetectados.map((p, idx) => (
                      <li key={idx}>{p}</li>
                    ))}
                  </ul>
                </div>

                <div className="space-y-2">
                  <h3 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                    Preguntas estructuradas para consulta médica
                  </h3>
                  <ul className="list-disc pl-4 space-y-1.5 text-xs text-slate-700 dark:text-slate-300">
                    {analisis.preguntasSugeridasMedico.map((q, idx) => (
                      <li key={idx}>{q}</li>
                    ))}
                  </ul>
                </div>
              </div>
            )}

            {/* Formulario para añadir nueva analítica con conversión UCUM en tiempo real */}
            <form
              onSubmit={registrarAnalitica}
              className="pt-4 border-t border-slate-200 dark:border-slate-800 space-y-3"
            >
              <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                Añadir resultado de laboratorio (soporta conversión automática nmol/L ↔ ng/mL y mmol/L ↔ mg/dL)
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-12 gap-3 items-end">
                <div className="sm:col-span-3">
                  <label
                    htmlFor="salud-loinc"
                    className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
                  >
                    Biomarcador (LOINC)
                  </label>
                  <select
                    id="salud-loinc"
                    value={codigoLoinc}
                    onChange={(e) => handleLoincChange(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-2 text-xs text-slate-900 dark:text-slate-100"
                  >
                    {boveda.seriesBiomarcadores.map((s) => (
                      <option key={s.codigoLoinc} value={s.codigoLoinc}>
                        {s.nombre} ({s.codigoLoinc})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="sm:col-span-2">
                  <label
                    htmlFor="salud-valor"
                    className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
                  >
                    Valor medido
                  </label>
                  <input
                    id="salud-valor"
                    type="number"
                    step="0.01"
                    value={valorMedicion}
                    onChange={(e) => setValorMedicion(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-2 text-xs font-mono tabular-nums text-slate-900 dark:text-slate-100"
                  />
                </div>

                <div className="sm:col-span-2">
                  <label
                    htmlFor="salud-unidad"
                    className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
                  >
                    Unidad informe
                  </label>
                  <select
                    id="salud-unidad"
                    value={unidadMedicion}
                    onChange={(e) => setUnidadMedicion(e.target.value as UnidadCifra)}
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-2 text-xs font-mono text-slate-900 dark:text-slate-100"
                  >
                    {(UNIDADES_ENTRADA_POR_LOINC[codigoLoinc] ?? ["ng/mL"]).map((u) => (
                      <option key={u} value={u}>
                        {u}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="sm:col-span-2">
                  <label
                    htmlFor="salud-fecha"
                    className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
                  >
                    Fecha extracción
                  </label>
                  <input
                    id="salud-fecha"
                    type="date"
                    value={fechaMedicion}
                    onChange={(e) => setFechaMedicion(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-2 text-xs font-mono text-slate-900 dark:text-slate-100"
                  />
                </div>

                <div className="sm:col-span-3">
                  <button
                    type="submit"
                    disabled={guardandoSalud}
                    className="w-full inline-flex items-center justify-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 px-3.5 py-2 text-xs font-medium text-white transition-colors"
                  >
                    <Plus className="w-4 h-4" />
                    Normalizar y guardar
                  </button>
                </div>
              </div>

              {mensajeSalud && (
                <p role="status" className="text-xs font-medium text-emerald-700 dark:text-emerald-400">
                  {mensajeSalud}
                </p>
              )}
              {errorSalud && (
                <p role="alert" className="text-xs font-medium text-rose-700 dark:text-rose-400">
                  {errorSalud}
                </p>
              )}
            </form>
          </>
        )}
      </section>

      {/* 2. Gemelo Digital Personal + Simuladores Deterministas (2.0TD BOE + IRPF 2026 + Hipoteca) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <section className="lg:col-span-7 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Calculator className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Simulador Multidominio BOE 2026 (Factura 2.0TD + IRPF + Hipoteca)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Ajusta potencia P1, previsión social o precio de vivienda y recalcula con normativa exacta
              </p>
            </div>
          </div>

          <form onSubmit={ejecutarSimulacion} className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
            <div>
              <label
                htmlFor="sim-potencia-p1"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
              >
                Potencia punta P1 (kW)
              </label>
              <input
                id="sim-potencia-p1"
                type="number"
                step="0.05"
                min="2.3"
                max="15"
                value={potenciaP1}
                onChange={(e) => setPotenciaP1(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-2 text-xs font-mono tabular-nums text-slate-900 dark:text-slate-100"
              />
            </div>

            <div>
              <label
                htmlFor="sim-pension-ind"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
              >
                Plan pensiones ind. (€)
              </label>
              <input
                id="sim-pension-ind"
                type="number"
                step="100"
                min="0"
                max="1500"
                value={planPensiones}
                onChange={(e) => setPlanPensiones(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-2 text-xs font-mono tabular-nums text-slate-900 dark:text-slate-100"
              />
            </div>

            <div>
              <label
                htmlFor="sim-vivienda-eur"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
              >
                Precio vivienda compra (€)
              </label>
              <input
                id="sim-vivienda-eur"
                type="number"
                step="2000"
                min="100000"
                max="1500000"
                value={precioVivienda}
                onChange={(e) => setPrecioVivienda(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-2 text-xs font-mono tabular-nums text-slate-900 dark:text-slate-100"
              />
            </div>

            <div>
              <label
                htmlFor="sim-liquidez"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
              >
                Liquidez disponible (€)
              </label>
              <input
                id="sim-liquidez"
                type="number"
                step="1000"
                min="0"
                value={liquidez}
                onChange={(e) => setLiquidez(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-2 text-xs font-mono tabular-nums text-slate-900 dark:text-slate-100"
              />
            </div>

            <div>
              <label
                htmlFor="sim-interes"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
              >
                TIN hipoteca fija (%)
              </label>
              <input
                id="sim-interes"
                type="number"
                step="0.05"
                min="0.5"
                max="8"
                value={interesHipoteca}
                onChange={(e) => setInteresHipoteca(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-2 text-xs font-mono tabular-nums text-slate-900 dark:text-slate-100"
              />
            </div>

            <button
              type="submit"
              disabled={simulando}
              className="rounded-lg bg-slate-900 dark:bg-slate-100 hover:bg-slate-800 dark:hover:bg-slate-200 px-4 py-2 text-xs font-medium text-white dark:text-slate-900 transition-colors"
            >
              {simulando ? "Calculando..." : "Recalcular Gemelo"}
            </button>
          </form>

          {/* Tabla comparativa 2.0TD */}
          <div className="pt-3 border-t border-slate-200 dark:border-slate-800 space-y-2">
            <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">
              Comparativa 2.0TD ({datos.simulacionLuz.consumoAnualTotalKwh} kWh/año ·{" "}
              {datos.simulacionLuz.porcentajeValleP3}% en valle P3)
            </p>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs tabular-nums">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
                    <th className="py-1.5 pr-3 font-medium">Oferta eléctrica</th>
                    <th className="py-1.5 px-2 font-medium text-right">P1 rec.</th>
                    <th className="py-1.5 px-2 font-medium text-right">Coste/año</th>
                    <th className="py-1.5 pl-2 font-medium text-right">Ahorro</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {datos.simulacionLuz.ofertas.map((of) => (
                    <tr key={of.id}>
                      <td className="py-2 pr-3 text-slate-800 dark:text-slate-200">{of.nombre}</td>
                      <td className="py-2 px-2 text-right font-mono text-slate-600 dark:text-slate-400">
                        {of.potenciaRecomendadaP1Kw} kW
                      </td>
                      <td className="py-2 px-2 text-right font-mono font-medium text-slate-900 dark:text-slate-100">
                        {of.costeAnualConImpuestosEur.toFixed(2)} €
                      </td>
                      <td className="py-2 pl-2 text-right font-mono font-semibold text-emerald-700 dark:text-emerald-400">
                        {of.ahorroAnualEur > 0 ? `-${of.ahorroAnualEur.toFixed(2)} €` : "Base"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Resumen Fiscal + Hipoteca */}
          <div className="pt-3 border-t border-slate-200 dark:border-slate-800 grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs tabular-nums">
            <div>
              <p className="text-slate-500 dark:text-slate-400">Cuota íntegra IRPF 2026</p>
              <p className="font-mono text-sm font-semibold text-slate-900 dark:text-slate-100 mt-0.5">
                {datos.simulacionFiscal.cuotaIntegraEstimada.toLocaleString("es-ES")} € (
                {datos.simulacionFiscal.tipoMarginalPct}% marg.)
              </p>
            </div>
            <div>
              <p className="text-slate-500 dark:text-slate-400">Ahorro IRPF aún exprimible</p>
              <p className="font-mono text-sm font-semibold text-emerald-700 dark:text-emerald-400 mt-0.5">
                {datos.simulacionFiscal.ahorroPotencialPlanPensionesEur.toLocaleString("es-ES")} €/año
              </p>
            </div>
            <div>
              <p className="text-slate-500 dark:text-slate-400">Cuota hipoteca 80% LTV (28a)</p>
              <p className="font-mono text-sm font-semibold text-slate-900 dark:text-slate-100 mt-0.5">
                {cuotaHipoteca
                  ? `${cuotaHipoteca.cuotaMensualEur.toLocaleString("es-ES")} €/mes`
                  : "Pulsa Recalcular"}
              </p>
            </div>
          </div>
        </section>

        {/* Grafo de Entidades del Gemelo Digital */}
        <section className="lg:col-span-5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Activity className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Grafo del Gemelo Digital Personal
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Sustituye el antiguo CaseState fiscal por entidades agnósticas conectadas
              </p>
            </div>
          </div>

          <div className="divide-y divide-slate-200 dark:divide-slate-800 text-xs">
            {datos.gemelo.entidadesGrafo.map((ent) => (
              <div key={ent.id} className="py-2.5 first:pt-0 last:pb-0 space-y-1">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="font-semibold text-slate-900 dark:text-slate-100">{ent.etiqueta}</span>
                  <span className="font-mono text-slate-500 dark:text-slate-400">
                    {ent.tipo} · {ent.ambito}
                  </span>
                </div>
                <p className="font-mono text-[11px] text-slate-600 dark:text-slate-400">
                  {Object.entries(ent.atributos)
                    .map(([k, v]) => `${k}: ${String(v)}`)
                    .join(" · ")}
                </p>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
