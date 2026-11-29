import React, { useState } from "react";
import { Lock, Plus, ShieldCheck, Unlock } from "lucide-react";
import { api } from "../api";
import { ClinicalRangeBandChart } from "./charts/InteractiveCharts";
import type { BootstrapResponse, UnidadCifra } from "../types";

const UNIDADES_CLINICAS_PERMITIDAS: Record<string, UnidadCifra[]> = {
  "2276-4": ["ng/mL", "nmol/L"],
  "3016-3": ["mUI/L"],
  "1989-3": ["ng/mL", "nmol/L"],
  "13457-7": ["mg/dL", "mmol/L"],
  "4548-4": ["%"],
};

export function BovedaSaludPrivadaView({
  datos,
  onRefrescar,
}: {
  datos: BootstrapResponse;
  onRefrescar: () => Promise<void>;
}) {
  const bovedaAbierta = datos.bovedaSalud.consentimientoExplicito;
  const series = datos.bovedaSalud.seriesBiomarcadores;

  const [loincSeleccionado, setLoincSeleccionado] = useState<string>(
    series[0]?.codigoLoinc ?? "2276-4"
  );
  const [cambiandoCandado, setCambiandoCandado] = useState(false);
  const [preguntasMarcadas, setPreguntasMarcadas] = useState<Record<number, boolean>>({});

  // Formulario alta rápida de analítica con conversión UCUM
  const [fechaNueva, setFechaNueva] = useState("2026-11-28");
  const [labNuevo, setLabNuevo] = useState("Synlab Madrid");
  const [valorNuevo, setValorNuevo] = useState("64.8");
  const [unidadNueva, setUnidadNueva] = useState<UnidadCifra>("nmol/L");
  const [loincForm, setLoincForm] = useState("1989-3");
  const [guardandoMedicion, setGuardandoMedicion] = useState(false);
  const [mensajeMedicion, setMensajeMedicion] = useState<string | null>(null);
  const [errorMedicion, setErrorMedicion] = useState<string | null>(null);

  const alternarBoveda = async () => {
    setCambiandoCandado(true);
    try {
      await api.cambiarConsentimientoSalud(!bovedaAbierta);
      await onRefrescar();
    } finally {
      setCambiandoCandado(false);
    }
  };

  const handleCambiarLoincForm = (nuevoLoinc: string) => {
    setLoincForm(nuevoLoinc);
    const opciones = UNIDADES_CLINICAS_PERMITIDAS[nuevoLoinc] ?? ["ng/mL"];
    setUnidadNueva(opciones[0]);
  };

  const handleRegistrarMedicion = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMedicion(null);
    setMensajeMedicion(null);
    const num = Number(valorNuevo.replace(",", "."));
    if (!Number.isFinite(num) || num <= 0) {
      setErrorMedicion("Introduce un valor numérico positivo.");
      return;
    }
    setGuardandoMedicion(true);
    try {
      const res = await api.registrarMedicionSalud({
        codigoLoinc: loincForm,
        fecha: fechaNueva,
        laboratorio: labNuevo,
        valor: num,
        unidad: unidadNueva,
      });
      setLoincSeleccionado(loincForm);
      setMensajeMedicion(
        `Registrado: ${res.medicion.valorOriginal} ${res.medicion.unidadOriginal} → ${res.medicion.valorCanonico} ${res.medicion.unidadCanonica} (${res.medicion.estado}).`
      );
      await onRefrescar();
    } catch (err) {
      setErrorMedicion(err instanceof Error ? err.message : "Error al normalizar la medición.");
    } finally {
      setGuardandoMedicion(false);
    }
  };

  const serieActiva =
    series.find((s) => s.codigoLoinc === loincSeleccionado) ?? series[0];

  return (
    <div className="space-y-6">
      {/* Cabecera de Privacidad Segregada con interruptor en 1 clic */}
      <section className="rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              Bóveda Clínica Personal (LOINC / UCUM)
            </h2>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Aislamiento criptográfico por dominio · Ningún agente de luz, vivienda o correo tiene permiso de lectura sobre esta bóveda.
          </p>
        </div>

        <button
          type="button"
          disabled={cambiandoCandado}
          onClick={() => void alternarBoveda()}
          className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
            bovedaAbierta
              ? "border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800"
              : "bg-blue-600 hover:bg-blue-700 text-white"
          }`}
        >
          {bovedaAbierta ? (
            <>
              <Lock className="w-3.5 h-3.5" />
              <span>Sellar bóveda ahora</span>
            </>
          ) : (
            <>
              <Unlock className="w-3.5 h-3.5" />
              <span>Abrir bóveda con mi consentimiento</span>
            </>
          )}
        </button>
      </section>

      {!bovedaAbierta ? (
        <section
          data-testid="vault-sealed-curtain"
          className="rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] py-16 px-6 text-center space-y-3"
        >
          <Lock className="w-7 h-7 mx-auto text-slate-400" />
          <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
            Bóveda clínica sellada
          </h3>
          <p className="text-sm text-slate-500 dark:text-slate-400 max-w-md mx-auto">
            Tus analíticas longitudinales (2023–2026), medicación y correlaciones endocrinas están ocultas y revocadas para todos los subagentes.
          </p>
          <div className="pt-2">
            <button
              type="button"
              onClick={() => void alternarBoveda()}
              className="inline-flex items-center gap-2 rounded-lg bg-blue-600 hover:bg-blue-700 px-4 py-2 text-xs font-medium text-white"
            >
              <Unlock className="w-3.5 h-3.5" />
              <span>Reactivar acceso clínico</span>
            </button>
          </div>
        </section>
      ) : (
        <>
          {/* Selector de Biomarcadores + Gráfica con Banda Fisiológica */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
            <section
              aria-label="Lista de biomarcadores monitorizados"
              className="xl:col-span-4 rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] divide-y divide-slate-200/80 dark:divide-slate-800"
            >
              <div className="p-4">
                <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  Biomarcadores ({series.length})
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Unidades homogenizadas automáticamente entre hospitales
                </p>
              </div>

              <div className="divide-y divide-slate-100 dark:divide-slate-800/70">
                {series.map((s) => {
                  const ult = s.mediciones[s.mediciones.length - 1];
                  const activo = s.codigoLoinc === serieActiva?.codigoLoinc;
                  const estadoTxt =
                    ult?.estado === "normal"
                      ? "● Normal"
                      : ult?.estado === "bajo"
                        ? "▼ Bajo"
                        : "▲ Alto";
                  const claseEstado =
                    ult?.estado === "normal"
                      ? "text-emerald-700 dark:text-emerald-400"
                      : "text-amber-700 dark:text-amber-400";

                  return (
                    <button
                      key={s.codigoLoinc}
                      type="button"
                      onClick={() => setLoincSeleccionado(s.codigoLoinc)}
                      className={`w-full text-left px-4 py-3.5 flex items-baseline justify-between gap-3 transition-colors ${
                        activo
                          ? "bg-blue-50/70 dark:bg-blue-950/35"
                          : "hover:bg-slate-50 dark:hover:bg-slate-800/40"
                      }`}
                    >
                      <div className="min-w-0">
                        <p className="text-xs font-semibold text-slate-900 dark:text-slate-100 truncate">
                          {s.nombre}
                        </p>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400 font-mono">
                          LOINC {s.codigoLoinc} · Ref {s.rangoReferencia.min}–{s.rangoReferencia.max}
                        </p>
                      </div>
                      {ult && (
                        <div className="text-right shrink-0 font-mono tabular-nums">
                          <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                            {ult.valorCanonico} <span className="text-[11px] font-normal text-slate-500">{s.unidadCanonica}</span>
                          </p>
                          <p className={`text-[11px] font-sans font-medium ${claseEstado}`}>
                            {estadoTxt}
                          </p>
                        </div>
                      )}
                    </button>
                  );
                })}
              </div>
            </section>

            {/* Panel derecho: Curva Longitudinal con Banda Óptima + Nota Clínica */}
            {serieActiva && (
              <section className="xl:col-span-8 rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-4">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <div>
                    <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                      {serieActiva.nombre}
                    </h3>
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      {serieActiva.rangoReferencia.notaSexoEdad}
                    </p>
                  </div>
                  <span className="text-xs font-mono text-slate-500 dark:text-slate-400">
                    {serieActiva.mediciones.length} controles registrados
                  </span>
                </div>

                <ClinicalRangeBandChart serie={serieActiva} />
              </section>
            )}
          </div>

          {/* Correlaciones Fisiológicas + Checklist para Consulta Médica + Alta UCUM */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
            <section className="lg:col-span-7 rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-5">
              <div className="space-y-2">
                <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  Correlaciones fisiológicas detectadas en tu serie
                </h3>
                <ul className="space-y-2 text-xs leading-relaxed text-slate-700 dark:text-slate-300 list-disc pl-4">
                  {(datos.saludAnalisis?.patronesClinicosDetectados ?? []).map((p, idx) => (
                    <li key={idx}>{p}</li>
                  ))}
                </ul>
              </div>

              <div className="pt-4 border-t border-slate-200/80 dark:border-slate-800 space-y-3">
                <div className="flex items-baseline justify-between gap-2">
                  <h4 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                    Guion de preguntas para tu médico (sin prescripción automática)
                  </h4>
                  <span className="text-xs text-slate-500 dark:text-slate-400">
                    Cita Endocrinología · 12 dic
                  </span>
                </div>

                <div className="space-y-2">
                  {(datos.saludAnalisis?.preguntasSugeridasMedico ?? []).map((preg, idx) => {
                    const marcada = Boolean(preguntasMarcadas[idx]);
                    return (
                      <label
                        key={idx}
                        className="flex items-start gap-2.5 text-xs text-slate-700 dark:text-slate-300 cursor-pointer"
                      >
                        <input
                          type="checkbox"
                          checked={marcada}
                          onChange={(e) =>
                            setPreguntasMarcadas((prev) => ({ ...prev, [idx]: e.target.checked }))
                          }
                          className="mt-0.5 rounded border-slate-300 accent-blue-600"
                        />
                        <span className={marcada ? "line-through text-slate-400" : ""}>{preg}</span>
                      </label>
                    );
                  })}
                </div>
              </div>
            </section>

            {/* Formulario de incorporación de analítica con conversión dimensional UCUM */}
            <section className="lg:col-span-5 rounded-xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523] p-5 space-y-4">
              <div>
                <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  Añadir resultado de analítica (conversión UCUM)
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Puedes introducir nmol/L o mmol/L tal como aparece en el PDF; se convierte automáticamente a la unidad canónica.
                </p>
              </div>

              <form onSubmit={handleRegistrarMedicion} className="space-y-3 text-xs">
                <div>
                  <label htmlFor="salud-loinc-select" className="block mb-1 font-medium text-slate-700 dark:text-slate-300">
                    Biomarcador
                  </label>
                  <select
                    id="salud-loinc-select"
                    value={loincForm}
                    onChange={(e) => handleCambiarLoincForm(e.target.value)}
                    className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-2 text-slate-900 dark:text-slate-100"
                  >
                    {series.map((s) => (
                      <option key={s.codigoLoinc} value={s.codigoLoinc}>
                        {s.nombre} (LOINC {s.codigoLoinc})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="salud-valor-input" className="block mb-1 font-medium text-slate-700 dark:text-slate-300">
                      Valor medido
                    </label>
                    <input
                      id="salud-valor-input"
                      type="text"
                      inputMode="decimal"
                      value={valorNuevo}
                      onChange={(e) => setValorNuevo(e.target.value)}
                      className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-2 font-mono text-slate-900 dark:text-slate-100"
                    />
                  </div>
                  <div>
                    <label htmlFor="salud-unidad-select" className="block mb-1 font-medium text-slate-700 dark:text-slate-300">
                      Unidad del informe
                    </label>
                    <select
                      id="salud-unidad-select"
                      value={unidadNueva}
                      onChange={(e) => setUnidadNueva(e.target.value as UnidadCifra)}
                      className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-2 font-mono text-slate-900 dark:text-slate-100"
                    >
                      {(UNIDADES_CLINICAS_PERMITIDAS[loincForm] ?? ["ng/mL"]).map((u) => (
                        <option key={u} value={u}>
                          {u}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="salud-fecha-input" className="block mb-1 font-medium text-slate-700 dark:text-slate-300">
                      Fecha extracción
                    </label>
                    <input
                      id="salud-fecha-input"
                      type="date"
                      value={fechaNueva}
                      onChange={(e) => setFechaNueva(e.target.value)}
                      className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-2 font-mono text-slate-900 dark:text-slate-100"
                    />
                  </div>
                  <div>
                    <label htmlFor="salud-lab-input" className="block mb-1 font-medium text-slate-700 dark:text-slate-300">
                      Centro / Laboratorio
                    </label>
                    <input
                      id="salud-lab-input"
                      type="text"
                      value={labNuevo}
                      onChange={(e) => setLabNuevo(e.target.value)}
                      className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 px-3 py-2 text-slate-900 dark:text-slate-100"
                    />
                  </div>
                </div>

                {mensajeMedicion && (
                  <p className="text-emerald-700 dark:text-emerald-400 font-mono text-[11px]">
                    ✓ {mensajeMedicion}
                  </p>
                )}
                {errorMedicion && (
                  <p role="alert" className="text-rose-600 dark:text-rose-400">
                    {errorMedicion}
                  </p>
                )}

                <button
                  type="submit"
                  disabled={guardandoMedicion}
                  className="w-full inline-flex items-center justify-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 px-4 py-2 text-xs font-medium text-white transition-colors"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>{guardandoMedicion ? "Normalizando..." : "Incorporar a serie longitudinal"}</span>
                </button>
              </form>
            </section>
          </div>
        </>
      )}
    </div>
  );
}
