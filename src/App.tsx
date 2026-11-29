import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  CheckSquare,
  Compass,
  HeartPulse,
  Home,
  Menu,
  MessageSquare,
  Moon,
  SlidersHorizontal,
  Sun,
  X,
} from "lucide-react";
import { api } from "./api";
import { AutorizacionesInboxView } from "./components/AutorizacionesInboxView";
import { BovedaSaludPrivadaView } from "./components/BovedaSaludPrivadaView";
import { InicioLienzoView } from "./components/InicioLienzoView";
import { InspectorRigorDrawer } from "./components/InspectorRigorDrawer";
import { PatrimonioHogarView } from "./components/PatrimonioHogarView";
import { RadaresConsejoView } from "./components/RadaresConsejoView";
import type { BootstrapResponse } from "./types";

export type VistaHumanaId =
  | "inicio"
  | "autorizaciones"
  | "patrimonio"
  | "salud"
  | "consejo";

function leerVistaInicial(): VistaHumanaId {
  if (typeof window === "undefined") return "inicio";
  const params = new URLSearchParams(window.location.search);
  const v = params.get("vista");
  if (
    v === "inicio" ||
    v === "autorizaciones" ||
    v === "patrimonio" ||
    v === "salud" ||
    v === "consejo"
  ) {
    return v;
  }
  return "inicio";
}

export function App() {
  const [vista, setVista] = useState<VistaHumanaId>(leerVistaInicial);
  const [datos, setDatos] = useState<BootstrapResponse | null>(null);
  const [errorCarga, setErrorCarga] = useState<string | null>(null);
  const [cargandoTurno, setCargandoTurno] = useState(false);
  const [errorTurno, setErrorTurno] = useState<string | null>(null);
  const [menuMovilAbierto, setMenuMovilAbierto] = useState(false);
  const [inspectorAbierto, setInspectorAbierto] = useState(false);
  const [modoOscuro, setModoOscuro] = useState<boolean>(() =>
    typeof document !== "undefined"
      ? document.documentElement.classList.contains("dark")
      : false
  );

  const preguntaInputRef = useRef<HTMLTextAreaElement | null>(null);

  const cargarDatos = useCallback(async () => {
    try {
      const res = await api.cargarBootstrap();
      setDatos(res);
      setErrorCarga(null);
    } catch (err) {
      setErrorCarga(
        err instanceof Error ? err.message : "No se pudo conectar con el servidor."
      );
    }
  }, []);

  useEffect(() => {
    void cargarDatos();
  }, [cargarDatos]);

  // Atajo global Cmd/Ctrl + K para enfocar directamente el compositor conversacional
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setVista("inicio");
        setTimeout(() => preguntaInputRef.current?.focus(), 40);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const cambiarVista = (nueva: VistaHumanaId) => {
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
      setErrorTurno(
        err instanceof Error ? err.message : "Error al procesar tu consulta."
      );
    } finally {
      setCargandoTurno(false);
    }
  };

  const handleDecidirAccion = async (
    id: string,
    decision: "confirmar" | "rechazar"
  ) => {
    await api.decidirAccion(id, decision);
    await cargarDatos();
  };

  const enfocarNuevaConsulta = () => {
    cambiarVista("inicio");
    setTimeout(() => {
      preguntaInputRef.current?.focus();
    }, 40);
  };

  const pendientesCount = datos
    ? datos.acciones.filter((a) => a.estado === "pendiente").length
    : 0;

  const espaciosNav: Array<{
    id: VistaHumanaId;
    etiqueta: string;
    icono: React.ComponentType<{ className?: string }>;
    contador?: string;
  }> = [
    {
      id: "inicio",
      etiqueta: "Inicio y Lienzo",
      icono: MessageSquare,
    },
    {
      id: "autorizaciones",
      etiqueta: "Autorizaciones",
      icono: CheckSquare,
      contador: pendientesCount > 0 ? `${pendientesCount}` : undefined,
    },
    {
      id: "patrimonio",
      etiqueta: "Patrimonio y Hogar",
      icono: Home,
    },
    {
      id: "salud",
      etiqueta: "Bóveda de Salud",
      icono: HeartPulse,
    },
    {
      id: "consejo",
      etiqueta: "Radares y Consejo",
      icono: Compass,
      contador: datos ? `${datos.misiones.length}` : undefined,
    },
  ];

  const tituloSeccionActual =
    espaciosNav.find((i) => i.id === vista)?.etiqueta ?? "Inicio y Lienzo";

  return (
    <div className="min-h-screen flex bg-[#FAFAFC] text-slate-900 dark:bg-[#090D16] dark:text-slate-100">
      {/* Navegación Lateral Humana (256px en escritorio) */}
      <aside className="hidden lg:flex lg:w-64 lg:shrink-0 lg:flex-col lg:sticky lg:top-0 lg:h-screen border-r border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0F1523]">
        <div className="h-14 px-5 flex items-center border-b border-slate-200/80 dark:border-slate-800">
          <span className="text-sm font-semibold tracking-tight text-slate-900 dark:text-slate-100 whitespace-nowrap">
            Cerebro Central
          </span>
        </div>

        <nav
          aria-label="Espacios principales"
          className="flex-1 p-3 space-y-1"
        >
          {espaciosNav.map((item) => {
            const Icono = item.icono;
            const activo = vista === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => cambiarVista(item.id)}
                aria-current={activo ? "page" : undefined}
                className={`w-full flex items-center justify-between gap-2 rounded-lg px-3 py-2 text-xs font-medium transition-colors whitespace-nowrap ${
                  activo
                    ? "bg-blue-50/90 dark:bg-blue-950/50 text-blue-700 dark:text-blue-300"
                    : "text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800/70 hover:text-slate-900 dark:hover:text-slate-100"
                }`}
              >
                <span className="flex items-center gap-2.5 truncate">
                  <Icono className="w-4 h-4 shrink-0" />
                  <span className="truncate">{item.etiqueta}</span>
                </span>
                {item.contador && (
                  <span className="font-mono text-[11px] text-slate-500 dark:text-slate-400 tabular-nums">
                    {item.contador}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        {/* Acceso limpio al Inspector de Rigor para auditoría avanzada */}
        <div className="p-3 border-t border-slate-200/80 dark:border-slate-800 space-y-3">
          <button
            type="button"
            onClick={() => setInspectorAbierto(true)}
            className="w-full flex items-center justify-between rounded-lg px-3 py-2 text-xs font-medium text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800/70 hover:text-slate-900 dark:hover:text-slate-100 transition-colors whitespace-nowrap"
          >
            <span className="flex items-center gap-2">
              <SlidersHorizontal className="w-4 h-4 shrink-0" />
              <span>Inspector de rigor</span>
            </span>
            <span className="font-mono text-[11px] text-slate-400 tabular-nums">
              {datos ? datos.agentes.length : 14}
            </span>
          </button>

          {datos && (
            <div className="px-3 pb-1 text-xs space-y-0.5">
              <p className="font-medium text-slate-900 dark:text-slate-100 truncate">
                {datos.gemelo.titular.nombre}
              </p>
              <p className="text-slate-500 dark:text-slate-400 truncate">
                {datos.gemelo.titular.ciudad} · Gemelo sincronizado
              </p>
            </div>
          )}
        </div>
      </aside>

      {/* Menú móvil accesible */}
      {menuMovilAbierto && (
        <div className="fixed inset-0 z-40 lg:hidden flex">
          <div
            className="fixed inset-0 bg-slate-950/50"
            onClick={() => setMenuMovilAbierto(false)}
            aria-hidden="true"
          />
          <aside className="relative z-50 w-64 max-w-[82vw] bg-white dark:bg-[#0F1523] border-r border-slate-200 dark:border-slate-800 flex flex-col justify-between">
            <div>
              <div className="h-14 px-4 flex items-center justify-between border-b border-slate-200 dark:border-slate-800">
                <span className="text-sm font-semibold">Cerebro Central</span>
                <button
                  type="button"
                  onClick={() => setMenuMovilAbierto(false)}
                  aria-label="Cerrar menú móvil"
                  className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
              <nav aria-label="Espacios móviles" className="p-3 space-y-1">
                {espaciosNav.map((item) => {
                  const Icono = item.icono;
                  const activo = vista === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => cambiarVista(item.id)}
                      className={`w-full flex items-center justify-between rounded-lg px-3 py-2.5 text-xs font-medium whitespace-nowrap ${
                        activo
                          ? "bg-blue-50 dark:bg-blue-950/50 text-blue-700 dark:text-blue-300"
                          : "text-slate-700 dark:text-slate-300"
                      }`}
                    >
                      <span className="flex items-center gap-2.5">
                        <Icono className="w-4 h-4" />
                        <span>{item.etiqueta}</span>
                      </span>
                      {item.contador && (
                        <span className="font-mono tabular-nums">{item.contador}</span>
                      )}
                    </button>
                  );
                })}
              </nav>
            </div>

            <div className="p-3 border-t border-slate-200 dark:border-slate-800">
              <button
                type="button"
                onClick={() => {
                  setMenuMovilAbierto(false);
                  setInspectorAbierto(true);
                }}
                className="w-full flex items-center gap-2 rounded-lg px-3 py-2.5 text-xs font-medium text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                <SlidersHorizontal className="w-4 h-4" />
                <span>Inspector de rigor</span>
              </button>
            </div>
          </aside>
        </div>
      )}

      {/* Columna Principal: Top Bar de 3 zonas + Lienzo de trabajo */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-20 h-14 px-4 sm:px-6 border-b border-slate-200/90 dark:border-slate-800 bg-white/95 dark:bg-[#0F1523]/95 backdrop-blur flex items-center justify-between gap-8 shrink-0">
          {/* Zona 1: Contexto / Breadcrumb limpio de una línea */}
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMenuMovilAbierto(true)}
              aria-label="Abrir navegación"
              className="lg:hidden p-1.5 rounded-lg text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 shrink-0"
            >
              <Menu className="w-5 h-5" />
            </button>
            <h1 className="text-sm sm:text-base font-semibold text-slate-900 dark:text-slate-100 whitespace-nowrap truncate">
              {tituloSeccionActual}
            </h1>
          </div>

          {/* Zona 2: Enlaces rápidos de texto de una sola línea en tablet/escritorio */}
          <nav
            aria-label="Acceso rápido superior"
            className="hidden md:flex lg:hidden items-center gap-5 text-xs font-medium text-slate-600 dark:text-slate-400"
          >
            {espaciosNav.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => cambiarVista(item.id)}
                className={`hover:text-slate-900 dark:hover:text-slate-100 transition-colors whitespace-nowrap shrink-0 ${
                  vista === item.id ? "text-blue-600 dark:text-blue-400 font-semibold" : ""
                }`}
              >
                {item.etiqueta}
              </button>
            ))}
          </nav>

          {/* Zona 3: Tema + 1 Acción Primaria */}
          <div className="flex items-center gap-2.5 shrink-0">
            <button
              type="button"
              onClick={alternarTema}
              aria-label={modoOscuro ? "Activar modo claro" : "Activar modo oscuro"}
              className="p-2 rounded-lg border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors shrink-0"
            >
              {modoOscuro ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>

            <button
              type="button"
              onClick={enfocarNuevaConsulta}
              className="rounded-lg bg-blue-600 hover:bg-blue-700 px-3.5 py-2 text-xs font-medium text-white transition-colors whitespace-nowrap shrink-0"
            >
              Nueva consulta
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
            <div className="py-16 space-y-3 max-w-md mx-auto text-center">
              <div className="h-4 w-48 mx-auto rounded bg-slate-200 dark:bg-slate-800" />
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Sincronizando tu Gemelo Digital y gráficas verificadas...
              </p>
            </div>
          ) : datos ? (
            <>
              {vista === "inicio" && (
                <InicioLienzoView
                  datos={datos}
                  preguntaInputRef={preguntaInputRef}
                  onConsultarCerebro={handleConsultarCerebro}
                  cargandoTurno={cargandoTurno}
                  errorTurno={errorTurno}
                  onRefrescar={cargarDatos}
                  onIrAVista={(v) => cambiarVista(v)}
                />
              )}
              {vista === "autorizaciones" && (
                <AutorizacionesInboxView
                  datos={datos}
                  onDecidirAccion={handleDecidirAccion}
                  onRefrescar={cargarDatos}
                />
              )}
              {vista === "patrimonio" && (
                <PatrimonioHogarView datos={datos} onRefrescar={cargarDatos} />
              )}
              {vista === "salud" && (
                <BovedaSaludPrivadaView datos={datos} onRefrescar={cargarDatos} />
              )}
              {vista === "consejo" && (
                <RadaresConsejoView datos={datos} onRefrescar={cargarDatos} />
              )}
            </>
          ) : null}
        </main>
      </div>

      {datos && (
        <InspectorRigorDrawer
          abierto={inspectorAbierto}
          onCerrar={() => setInspectorAbierto(false)}
          datos={datos}
          onRefrescar={cargarDatos}
        />
      )}
    </div>
  );
}

export default App;
