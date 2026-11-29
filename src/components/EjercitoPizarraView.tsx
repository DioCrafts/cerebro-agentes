import React, { useState } from "react";
import { Cpu, Lock, Play, Search, ShieldAlert, Unlock } from "lucide-react";
import { api } from "../api";
import type {
  AmbitoDominio,
  ArtefactoPizarra,
  BootstrapResponse,
  ResultadoObreroEfimero,
  SkillDeclarativa,
} from "../types";

interface Props {
  datos: BootstrapResponse;
  onRefrescar: () => Promise<void>;
}

const AMBITOS_PRUEBA_ACL: AmbitoDominio[] = [
  "salud",
  "inmobiliario",
  "energia",
  "fiscal",
  "finanzas",
  "comunicaciones",
];

export function EjercitoPizarraView({ datos, onRefrescar }: Props) {
  const [filtroTexto, setFiltroTexto] = useState("");
  const [consultaSkill, setConsultaSkill] = useState(
    "Analizar ferritina baja con TSH alta y comparar 6 pisos descartando bajos interiores"
  );
  const [skillsRecuperadas, setSkillsRecuperadas] = useState<
    Array<{ skill: SkillDeclarativa; score: number }>
  >([]);

  const [maxCompra, setMaxCompra] = useState(430000);
  const [maxAlquiler, setMaxAlquiler] = useState(1650);
  const [obreros, setObreros] = useState<ResultadoObreroEfimero[]>([]);
  const [ejecutandoSpawn, setEjecutandoSpawn] = useState(false);

  const [artefactoAclId, setArtefactoAclId] = useState(
    datos.artefactos.find((a) => a.ambitoPropietario === "salud")?.artifactId ??
      datos.artefactos[0]?.artifactId ??
      ""
  );
  const [ambitoLector, setAmbitoLector] = useState<AmbitoDominio>("inmobiliario");
  const [resultadoAcl, setResultadoAcl] = useState<{
    permitido: boolean;
    artefacto?: ArtefactoPizarra;
    error?: string;
  } | null>(null);

  const agentesFiltrados = datos.agentes.filter((ag) => {
    const q = filtroTexto.trim().toLowerCase();
    if (!q) return true;
    return (
      ag.nombre.toLowerCase().includes(q) ||
      ag.ambito.toLowerCase().includes(q) ||
      ag.descripcion.toLowerCase().includes(q) ||
      ag.herramientas.some((h) => h.toLowerCase().includes(q))
    );
  });

  const probarRetrieval = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!consultaSkill.trim()) return;
    const res = await api.buscarSkills(consultaSkill.trim());
    setSkillsRecuperadas(res.resultados);
  };

  const lanzarEnjambre = async (e: React.FormEvent) => {
    e.preventDefault();
    setEjecutandoSpawn(true);
    try {
      const res = await api.ejecutarMapSpawn(maxCompra, maxAlquiler);
      setObreros(res.obreros);
      await onRefrescar();
    } finally {
      setEjecutandoSpawn(false);
    }
  };

  const verificarLecturaPizarra = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!artefactoAclId) return;
    const res = await api.leerArtefactoPizarra(artefactoAclId, ambitoLector);
    setResultadoAcl(res);
  };

  return (
    <div className="space-y-6">
      {/* 1. Fábrica Dinámica de Subagentes (`map_spawn`) y Skill Retrieval */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <section className="lg:col-span-7 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              Enjambre Paralelo de Obreros Efímeros (map_spawn)
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Instancia un obrero ligero por cada inmueble candidato, calcula ITP/hipoteca/esfuerzo/trayecto en paralelo y publica la tabla versionada en Pizarra
            </p>
          </div>

          <form onSubmit={lanzarEnjambre} className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
            <div>
              <label
                htmlFor="spawn-max-compra"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
              >
                Tope compra (€)
              </label>
              <input
                id="spawn-max-compra"
                type="number"
                min={150000}
                max={1200000}
                step={5000}
                value={maxCompra}
                onChange={(e) => setMaxCompra(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-2 text-sm font-mono tabular-nums text-slate-900 dark:text-slate-100"
              />
            </div>

            <div>
              <label
                htmlFor="spawn-max-alquiler"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
              >
                Tope alquiler (€/mes)
              </label>
              <input
                id="spawn-max-alquiler"
                type="number"
                min={600}
                max={5000}
                step={50}
                value={maxAlquiler}
                onChange={(e) => setMaxAlquiler(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-2 text-sm font-mono tabular-nums text-slate-900 dark:text-slate-100"
              />
            </div>

            <button
              type="submit"
              disabled={ejecutandoSpawn}
              className="inline-flex items-center justify-center gap-2 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 px-4 py-2 text-sm font-medium text-white transition-colors"
            >
              <Play className="w-4 h-4" />
              {ejecutandoSpawn ? "Ejecutando..." : `Lanzar ${datos.gemelo.inmuebles.length} obreros`}
            </button>
          </form>

          {obreros.length > 0 && (
            <div className="overflow-x-auto pt-2 border-t border-slate-200 dark:border-slate-800">
              <table className="w-full text-left border-collapse text-xs tabular-nums">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
                    <th className="py-2 pr-3 font-medium">Obrero / Candidato</th>
                    <th className="py-2 px-3 font-medium text-right">Score</th>
                    <th className="py-2 px-3 font-medium text-right">Coste eq./mes</th>
                    <th className="py-2 pl-3 font-medium">Decisión y motivos</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {obreros.map((w) => (
                    <tr key={w.workerId}>
                      <td className="py-2.5 pr-3 font-medium text-slate-900 dark:text-slate-100">
                        {w.etiquetaItem}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono font-semibold text-slate-900 dark:text-slate-100">
                        {w.puntuacion}/100
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono text-slate-700 dark:text-slate-300">
                        {Number(w.metricas.costeMensualEur).toLocaleString("es-ES")} €
                      </td>
                      <td className="py-2.5 pl-3">
                        <span
                          className={
                            w.decision === "seleccionado"
                              ? "font-semibold text-emerald-700 dark:text-emerald-400"
                              : w.decision === "revisar"
                                ? "font-semibold text-amber-700 dark:text-amber-400"
                                : "font-semibold text-rose-700 dark:text-rose-400"
                          }
                        >
                          {w.decision.toUpperCase()}
                        </span>
                        <span className="text-slate-500 dark:text-slate-400"> · {w.resumen}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Descubrimiento jerárquico de Skills */}
        <section className="lg:col-span-5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              Descubrimiento Jerárquico de Skills (Top-K)
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Carga solo las 3–5 habilidades relevantes por misión para escalar a cientos de tareas sin degradar la ventana de contexto
            </p>
          </div>

          <form onSubmit={probarRetrieval} className="space-y-2.5">
            <label htmlFor="skill-query-input" className="sr-only">
              Consulta para probar recuperación de skills
            </label>
            <input
              id="skill-query-input"
              type="text"
              value={consultaSkill}
              onChange={(e) => setConsultaSkill(e.target.value)}
              className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-2 text-xs text-slate-900 dark:text-slate-100"
            />
            <button
              type="submit"
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-800 dark:text-slate-200 transition-colors"
            >
              <Search className="w-3.5 h-3.5" />
              Probar enrutador semántico de Skills
            </button>
          </form>

          <div className="divide-y divide-slate-200 dark:divide-slate-800 pt-1">
            {(skillsRecuperadas.length > 0
              ? skillsRecuperadas
              : datos.skills.slice(0, 4).map((s) => ({ skill: s, score: 10 }))
            ).map(({ skill, score }) => (
              <div key={skill.id} className="py-2.5 first:pt-0 last:pb-0 space-y-0.5">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                    {skill.nombre}
                  </span>
                  <span className="font-mono text-xs text-blue-700 dark:text-blue-400 tabular-nums">
                    {skill.ambito} · peso {score}
                  </span>
                </div>
                <p className="text-xs text-slate-500 dark:text-slate-400">{skill.descripcion}</p>
              </div>
            ))}
          </div>
        </section>
      </div>

      {/* 2. Pizarra de Artefactos Tipados + Auditor de Aislamiento ACL entre dominios */}
      <section className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-baseline justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              Pizarra de Artefactos Tipados y Verificador de Aislamiento ACL
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Comprueba en tiempo real que ningún agente de vivienda, luz o fiscalidad puede leer artefactos clínicos de la Bóveda de Salud
            </p>
          </div>
          <span className="text-xs font-mono text-slate-500 dark:text-slate-400 tabular-nums">
            {datos.artefactos.length} artefactos activos
          </span>
        </div>

        <form
          onSubmit={verificarLecturaPizarra}
          className="grid grid-cols-1 sm:grid-cols-12 gap-3 items-end pb-4 border-b border-slate-200 dark:border-slate-800"
        >
          <div className="sm:col-span-5">
            <label
              htmlFor="acl-artefacto-select"
              className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
            >
              Artefacto por referencia (artifactId)
            </label>
            <select
              id="acl-artefacto-select"
              value={artefactoAclId}
              onChange={(e) => setArtefactoAclId(e.target.value)}
              className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-2 text-xs font-mono text-slate-900 dark:text-slate-100"
            >
              {datos.artefactos.map((a) => (
                <option key={a.artifactId} value={a.artifactId}>
                  {a.artifactId} — {a.titulo} ({a.ambitoPropietario})
                </option>
              ))}
            </select>
          </div>

          <div className="sm:col-span-4">
            <label
              htmlFor="acl-ambito-select"
              className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
            >
              Ámbito del agente lector
            </label>
            <select
              id="acl-ambito-select"
              value={ambitoLector}
              onChange={(e) => setAmbitoLector(e.target.value as AmbitoDominio)}
              className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-2 text-xs text-slate-900 dark:text-slate-100"
            >
              {AMBITOS_PRUEBA_ACL.map((amb) => (
                <option key={amb} value={amb}>
                  Agente del ámbito: {amb}
                </option>
              ))}
            </select>
          </div>

          <div className="sm:col-span-3">
            <button
              type="submit"
              className="w-full inline-flex items-center justify-center gap-1.5 rounded-lg bg-slate-900 dark:bg-slate-100 hover:bg-slate-800 dark:hover:bg-slate-200 px-3.5 py-2 text-xs font-medium text-white dark:text-slate-900 transition-colors"
            >
              Probar lectura ACL
            </button>
          </div>
        </form>

        {resultadoAcl && (
          <div
            role="status"
            className={`rounded-lg border px-4 py-3 text-xs ${
              resultadoAcl.permitido
                ? "border-emerald-200 dark:border-emerald-900/60 bg-emerald-50/60 dark:bg-emerald-950/30 text-emerald-900 dark:text-emerald-300"
                : "border-rose-200 dark:border-rose-900/60 bg-rose-50/70 dark:bg-rose-950/30 text-rose-900 dark:text-rose-300"
            }`}
          >
            {resultadoAcl.permitido && resultadoAcl.artefacto ? (
              <div className="flex items-start gap-2">
                <Unlock className="w-4 h-4 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold">
                    Lectura autorizada para ámbito «{ambitoLector}» sobre {resultadoAcl.artefacto.artifactId} (v
                    {resultadoAcl.artefacto.version})
                  </p>
                  <p className="mt-0.5">{resultadoAcl.artefacto.resumenCorto}</p>
                </div>
              </div>
            ) : (
              <div className="flex items-start gap-2">
                <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold">Bloqueo de aislamiento en Pizarra (HTTP 403)</p>
                  <p className="mt-0.5">{resultadoAcl.error}</p>
                </div>
              </div>
            )}
          </div>
        )}

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs tabular-nums">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
                <th className="py-2 pr-3 font-medium">Referencia</th>
                <th className="py-2 px-3 font-medium">Tipo</th>
                <th className="py-2 px-3 font-medium">Propietario y ACL</th>
                <th className="py-2 px-3 font-medium">Resumen estructurado</th>
                <th className="py-2 pl-3 font-medium text-right">Cifras</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {datos.artefactos.map((art) => (
                <tr key={art.artifactId}>
                  <td className="py-2.5 pr-3 font-mono font-medium text-blue-700 dark:text-blue-400">
                    {art.artifactId} · v{art.version}
                  </td>
                  <td className="py-2.5 px-3 font-mono text-slate-600 dark:text-slate-400">
                    {art.tipo}
                  </td>
                  <td className="py-2.5 px-3 text-slate-700 dark:text-slate-300">
                    <span className="inline-flex items-center gap-1">
                      {!art.publicoEntreAgentes && <Lock className="w-3 h-3 text-amber-600" />}
                      {art.ambitoPropietario}
                    </span>
                  </td>
                  <td className="py-2.5 px-3 text-slate-700 dark:text-slate-300">
                    {art.titulo} — <span className="text-slate-500">{art.resumenCorto}</span>
                  </td>
                  <td className="py-2.5 pl-3 text-right font-mono text-slate-700 dark:text-slate-300">
                    {art.cifras.length}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* 3. Catálogo completo de los 14 Agentes Especializados de Primera Clase */}
      <section className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              Catálogo de {datos.agentes.length} Agentes Especialistas de Primera Clase
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Fiscalidad es un ámbito par más junto a Salud, Vivienda, Energía, Sistema Operativo, Sandbox, Navegador y Comunicaciones
            </p>
          </div>
          <div className="w-full sm:w-72">
            <label htmlFor="buscar-agente-input" className="sr-only">
              Filtrar agentes por nombre, ámbito o herramienta
            </label>
            <input
              id="buscar-agente-input"
              type="search"
              value={filtroTexto}
              onChange={(e) => setFiltroTexto(e.target.value)}
              placeholder="Filtrar agente, ámbito o herramienta..."
              className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3 py-1.5 text-xs text-slate-900 dark:text-slate-100"
            />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
                <th className="py-2 pr-3 font-medium">Agente</th>
                <th className="py-2 px-3 font-medium">Ámbito y Acceso</th>
                <th className="py-2 px-3 font-medium">Puerta Polimórfica</th>
                <th className="py-2 pl-3 font-medium">Herramientas y Misión</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {agentesFiltrados.map((ag) => (
                <tr key={ag.id}>
                  <td className="py-3 pr-3 align-top">
                    <div className="flex items-center gap-1.5 font-semibold text-slate-900 dark:text-slate-100">
                      <Cpu className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 shrink-0" />
                      <span>{ag.nombre}</span>
                    </div>
                    <p className="text-slate-500 dark:text-slate-400 mt-0.5 font-mono">{ag.modeloPreferido}</p>
                  </td>
                  <td className="py-3 px-3 align-top text-slate-700 dark:text-slate-300">
                    <p className="font-medium">{ag.ambito}</p>
                    <p className="text-slate-500 dark:text-slate-400 font-mono">{ag.nivelAccesoDatos}</p>
                  </td>
                  <td className="py-3 px-3 align-top font-mono text-slate-700 dark:text-slate-300">
                    {ag.tipoContratoVerificacion}
                  </td>
                  <td className="py-3 pl-3 align-top space-y-1">
                    <p className="text-slate-700 dark:text-slate-300">{ag.descripcion}</p>
                    <p className="font-mono text-[11px] text-slate-500 dark:text-slate-400">
                      {ag.herramientas.join(" · ")}
                    </p>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
