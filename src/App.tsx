import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Brain,
  HeartPulse,
  Layers,
  Menu,
  Moon,
  Scale,
  Shield,
  Sparkles,
  Sun,
  X,
} from "lucide-react";
import { api } from "./api";
import { CapacidadesSeguridadView } from "./components/CapacidadesSeguridadView";
import { CentroMandoView } from "./components/CentroMandoView";
import { EjercitoPizarraView } from "./components/EjercitoPizarraView";
import { GemeloSaludView } from "./components/GemeloSaludView";
import { MisionesConsejoView } from "./components/MisionesConsejoView";
import type { BootstrapResponse } from "./types";

type VistaId = "mando" | "ejercito" | "gemelo" | "capacidades" | "misiones";

function leerVistaInicial(): VistaId {
  if (typeof window === "undefined") return "mando";
  const params = new URLSearchParams(window.location.search);
  const v = params.get("vista");
  if (v === "ejercito" || v === "gemelo" || v === "capacidades" || v === "misiones") {
    return v;
  }
  return "mando";
}

export function App() {
  const [vista, setVista] = useState<VistaId>(leerVistaInicial);
  const [datos, setDatos] = useState<BootstrapResponse | null>(null);
  const [errorCarga, setErrorCarga] = useState<string | null>(null);
  const [cargandoTurno, setCargandoTurno] = useState(false);
  const [errorTurno, setErrorTurno] = useState<string | null>(null);
  const [menuMovilAbierto, setMenuMovilAbierto] = useState(false);
  const [modoOscuro, setModoOscuro] = useState<boolean>(() =>
    typeof document !== "undefined" ? document.documentElement.classList.contains("dark") : false
  );

  const preguntaInputRef = useRef<HTMLTextAreaElement | null>(null);

  const cargarDatos = useCallback(async () => {
    try {
      const res = await api.cargarBootstrap();
      setDatos(res);
      setErrorCarga(null);
    } catch (err) {
      setErrorCarga(err instanceof Error ? err.message : "No se pudo conectar con el servidor.");
    }
  }, []);

  useEffect(() => {
    void cargarDatos();
  }, [cargarDatos]);

  const cambiarVista = (nueva: VistaId) => {
    setVista(nueva);
    setMenuMovilAbierto(false);
    if (typeof window !== "undefined") {
      const url = new URL(window.location.href);
      url.searchParams.set("vista", nueva);
      window.history.replaceState({}, "", url.toString());
    }
  };

  const alternarTema = () => {
    const siguiente = !modoOscuro;
    setModoOscuro(siguiente);
    const etiqueta = siguiente ? "dark" : "light";
    document.documentElement.classList.toggle("dark", siguiente);
    document.documentElement.setAttribute("data-color-mode", etiqueta);
    try {
      localStorage.setItem("haciendagpt_tema", etiqueta);
    } catch {
      // Ignorar si almacenamiento restringido
    }
  };

  const handleConsultarCerebro = async (pregunta: string) => {
    setCargandoTurno(true);
    setErrorTurno(null);
    try {
      await api.consultarCerebro(pregunta);
      await cargarDatos();
    } catch (err) {
      setErrorTurno(err instanceof Error ? err.message : "Error al consultar el Cerebro Central.");
    } finally {
      setCargandoTurno(false);
    }
  };

  const handleDecidirAccion = async (id: string, decision: "confirmar" | "rechazar") => {
    await api.decidirAccion(id, decision);
    await cargarDatos();
  };

  const irANuevaMision = () => {
    cambiarVista("mando");
    setTimeout(() => {
      preguntaInputRef.current?.focus();
    }, 40);
  };

  const pendientesCount = datos ? datos.acciones.filter((a) => a.estado === "pendiente").length : 0;

  const itemsNav: Array<{
    id: VistaId;
    etiqueta: string;
    icono: React.ComponentType<{ className?: string }>;
    contador?: string;
  }> = [
    {
      id: "mando",
      etiqueta: "Centro de Mando",
      icono: Brain,
      contador: pendientesCount > 0 ? `${pendientesCount}` : undefined,
    },
    {
      id: "ejercito",
      etiqueta: "Ejército y Pizarra",
      icono: Layers,
      contador: datos ? `${datos.agentes.length}` : undefined,
    },
    {
      id: "gemelo",
      etiqueta: "Gemelo y Salud",
      icono: HeartPulse,
      contador: datos?.saludAnalisis ? `${datos.saludAnalisis.totalBiomarcadores}` : undefined,
    },
    {
      id: "capacidades",
      etiqueta: "Capacidades y CaMeL",
      icono: Shield,
      contador: datos ? `${datos.archivosWorkspace.length}` : undefined,
    },
    {
      id: "misiones",
      etiqueta: "Misiones y Consejo",
      icono: Scale,
      contador: datos ? `${datos.misiones.length}` : undefined,
    },
  ];

  const tituloVistaActual = itemsNav.find((i) => i.id === vista)?.etiqueta ?? "Centro de Mando";

  return (
    <div className="min-h-screen flex bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      {/* Sidebar fijo en escritorio (256px) */}
      <aside className="hidden lg:flex lg:w-64 lg:shrink-0 lg:flex-col lg:sticky lg:top-0 lg:h-screen border-r border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
        <div className="h-14 px-5 flex items-center justify-between border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-2.5">
            <Brain className="w-5 h-5 text-blue-600 dark:text-blue-400 shrink-0" />
            <span className="text-sm font-semibold tracking-tight whitespace-nowrap">
              Cerebro Central
            </span>
          </div>
          <span className="text-[11px] font-mono text-slate-400">OS v2</span>
        </div>

        <nav aria-label="Navegación principal" className="flex-1 p-3 space-y-1">
          {itemsNav.map((item) => {
            const Icono = item.icono;
            const activo = vista === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => cambiarVista(item.id)}
                aria-current={activo ? "page" : undefined}
                className={`w-full flex items-center justify-between gap-2 rounded-lg px-3 py-2 text-xs font-medium transition-colors ${
                  activo
                    ? "bg-blue-50 dark:bg-blue-950/50 text-blue-700 dark:text-blue-300"
                    : "text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800/70 hover:text-slate-900 dark:hover:text-slate-100"
                }`}
              >
                <span className="flex items-center gap-2.5 truncate">
                  <Icono className="w-4 h-4 shrink-0" />
                  <span className="truncate">{item.etiqueta}</span>
                </span>
                {item.contador && (
                  <span className="font-mono text-[11px] text-slate-400 dark:text-slate-500 tabular-nums">
                    {item.contador}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        {datos && (
          <div className="p-4 border-t border-slate-200 dark:border-slate-800 space-y-1 text-xs">
            <p className="font-medium text-slate-900 dark:text-slate-100 truncate">
              {datos.gemelo.titular.nombre}
            </p>
            <p className="text-slate-500 dark:text-slate-400 truncate">
              {datos.gemelo.titular.ciudad} · Gemelo Digital activo
            </p>
          </div>
        )}
      </aside>

      {/* Cajón de navegación móvil */}
      {menuMovilAbierto && (
        <div className="fixed inset-0 z-40 lg:hidden flex">
          <div
            className="fixed inset-0 bg-slate-950/50"
            onClick={() => setMenuMovilAbierto(false)}
            aria-hidden="true"
          />
          <aside className="relative z-50 w-64 max-w-[80vw] bg-white dark:bg-slate-900 border-r border-slate-200 dark:border-slate-800 flex flex-col">
            <div className="h-14 px-4 flex items-center justify-between border-b border-slate-200 dark:border-slate-800">
              <span className="text-sm font-semibold">Cerebro Central</span>
              <button
                type="button"
                onClick={() => setMenuMovilAbierto(false)}
                aria-label="Cerrar menú de navegación"
                className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <nav aria-label="Navegación móvil" className="p-3 space-y-1">
              {itemsNav.map((item) => {
                const Icono = item.icono;
                const activo = vista === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => cambiarVista(item.id)}
                    className={`w-full flex items-center justify-between rounded-lg px-3 py-2.5 text-xs font-medium ${
                      activo
                        ? "bg-blue-50 dark:bg-blue-950/50 text-blue-700 dark:text-blue-300"
                        : "text-slate-700 dark:text-slate-300"
                    }`}
                  >
                    <span className="flex items-center gap-2.5">
                      <Icono className="w-4 h-4" />
                      <span>{item.etiqueta}</span>
                    </span>
                    {item.contador && <span className="font-mono">{item.contador}</span>}
                  </button>
                );
              })}
            </nav>
          </aside>
        </div>
      )}

      {/* Columna principal: Top bar de 3 zonas + Contenido */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-20 h-14 px-4 sm:px-6 border-b border-slate-200 dark:border-slate-800 bg-white/95 dark:bg-slate-900/95 backdrop-blur flex items-center justify-between gap-4 shrink-0">
          {/* Zona 1: Menú móvil + Título de sección */}
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMenuMovilAbierto(true)}
              aria-label="Abrir menú de navegación"
              className="lg:hidden p-1.5 rounded-lg text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <Menu className="w-5 h-5" />
            </button>
            <h1 className="text-sm sm:text-base font-semibold text-slate-900 dark:text-slate-100 truncate">
              {tituloVistaActual}
            </h1>
            {datos && (
              <span className="hidden md:inline text-xs text-slate-500 dark:text-slate-400 whitespace-nowrap shrink-0 tabular-nums">
                · {datos.agentes.length} agentes · {pendientesCount} confirmaciones pendientes
              </span>
            )}
          </div>

          {/* Zona 2 y 3: Selector de tema + CTA primario único */}
          <div className="flex items-center gap-2.5 shrink-0">
            <button
              type="button"
              onClick={alternarTema}
              aria-label={modoOscuro ? "Cambiar a modo claro" : "Cambiar a modo oscuro"}
              className="p-2 rounded-lg border border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
            >
              {modoOscuro ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>

            <button
              type="button"
              onClick={irANuevaMision}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 px-3.5 py-1.5 text-xs font-medium text-white whitespace-nowrap shrink-0 transition-colors"
            >
              <Sparkles className="w-3.5 h-3.5" />
              Nueva misión
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 max-w-7xl w-full mx-auto">
          {errorCarga && (
            <div
              role="alert"
              className="mb-6 rounded-xl border border-rose-200 dark:border-rose-900/60 bg-rose-50 dark:bg-rose-950/30 p-4 text-sm text-rose-800 dark:text-rose-300"
            >
              {errorCarga}
            </div>
          )}

          {!datos && !errorCarga ? (
            <div className="py-16 text-center text-sm text-slate-500 dark:text-slate-400">
              Cargando Gemelo Digital, Pizarra de Artefactos y Ejército de Agentes...
            </div>
          ) : datos ? (
            <>
              {vista === "mando" && (
                <CentroMandoView
                  datos={datos}
                  preguntaInputRef={preguntaInputRef}
                  onConsultarCerebro={handleConsultarCerebro}
                  cargandoTurno={cargandoTurno}
                  errorTurno={errorTurno}
                  onDecidirAccion={handleDecidirAccion}
                  onIrAVista={(v) => cambiarVista(v)}
                />
              )}
              {vista === "ejercito" && (
                <EjercitoPizarraView datos={datos} onRefrescar={cargarDatos} />
              )}
              {vista === "gemelo" && (
                <GemeloSaludView datos={datos} onRefrescar={cargarDatos} />
              )}
              {vista === "capacidades" && (
                <CapacidadesSeguridadView
                  datos={datos}
                  onRefrescar={cargarDatos}
                  onDecidirAccion={handleDecidirAccion}
                />
              )}
              {vista === "misiones" && (
                <MisionesConsejoView datos={datos} onRefrescar={cargarDatos} />
              )}
            </>
          ) : null}
        </main>
      </div>
    </div>
  );
}
export default App;
