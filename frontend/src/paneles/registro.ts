// The registry of the shell's panels: what each one is, where it lives in the navigation, when it is offered and
// where its code is.
//
// Adding a panel (any agent or contributor):
//   1. Write `src/paneles/<id>.tsx` with a default export `(props: PropsPanel) => JSX` that maps `ctx`
//      (see tipos.ts) onto your component.
//   2. Add ONE entry below with its `ruta` (the path that shows it: docs/ui/arbol-navegacion.md), `presentacion`
//      ("pagina" or "dialogo": see tipos.ts and docs/ui/sistema-de-diseno.md) and an Octicon from src/ui/iconos.ts.
//      The destination that owns the path (an area's «Calcular», Encargos, Tú) lists it; the old link
//      `/?panel=<id>`, the lazy loading and the focus handling come from the shell.
//
// Visibility: `modulo` (the module must be on in GET /modulos — while that is unknown the panel is offered,
// as before the modules existed), `flag` (a feature flag: what the server offers, or a build-time switch),
// `requiereCuenta` (accounts on and signed in). `VITE_PANELES_OCULTOS=id1,id2` hides panels in a build.

import {
  BellIcon,
  BookmarkIcon,
  BriefcaseIcon,
  ChecklistIcon,
  DatabaseIcon,
  DeviceMobileIcon,
  FileDirectoryIcon,
  GearIcon,
  GlobeIcon,
  GraphIcon,
  NumberIcon,
  PeopleIcon,
  PlugIcon,
  ProjectRoadmapIcon,
  SlidersIcon,
  TasklistIcon,
  TelescopeIcon,
} from "../ui/iconos";

import type { DefinicionPanel, Visibilidad } from "./tipos";

export const REGISTRO: DefinicionPanel[] = [
  // --- Hoy ---
  {
    id: "avisos",
    ruta: "/hoy/avisos",
    etiqueta: "Avisos",
    titulo: "Avisos",
    icono: BellIcon,
    presentacion: "dialogo",
    descripcion: "Plazos, vencimientos, cambios que te afectan y avisos de tus áreas",
    orden: 10,
    insignia: (i) =>
      i.avisosSinLeer > 0 ? { valor: i.avisosSinLeer, etiqueta: `${i.avisosSinLeer} sin leer` } : null,
    cargar: () => import("./avisos"),
  },
  // --- Áreas › Calcular ---
  {
    id: "planificar",
    palabras: "amortizar hipoteca plan de pensiones ahorro donar reparto",
    ruta: "/areas/dinero/calcular/planificar",
    etiqueta: "Planificar",
    titulo: "Planificar tu dinero",
    icono: ProjectRoadmapIcon,
    presentacion: "pagina",
    descripcion: "¿Amortizar, aportar al plan, donar o guardar? El mejor reparto de tu dinero",
    orden: 30,
    cargar: () => import("./planificar"),
  },
  {
    id: "simulador",
    palabras: "simular la renta irpf declaración",
    ruta: "/areas/impuestos/calcular/simulador",
    etiqueta: "Simulador",
    titulo: "Simulador de IRPF",
    icono: NumberIcon,
    presentacion: "pagina",
    descripcion: "Cambia una cifra y mira cómo cambia tu declaración",
    orden: 40,
    modulo: "fiscal",
    cargar: () => import("./simulador"),
  },
  {
    id: "autonomos",
    palabras: "trimestre modelo 130 303 iva autónomo",
    ruta: "/areas/impuestos/calcular/autonomos",
    etiqueta: "Autónomos",
    titulo: "Autónomos: tu beneficio y tus pagos",
    icono: BriefcaseIcon,
    presentacion: "pagina",
    descripcion: "Tu beneficio del año y lo que toca pagar cada trimestre (modelos 130 y 303)",
    orden: 45,
    modulo: "fiscal",
    cargar: () => import("./autonomos"),
  },
  {
    id: "optimizador",
    palabras: "fin de año ahorrar impuestos plan de pensiones",
    ruta: "/areas/impuestos/calcular/optimizador",
    etiqueta: "Optimizar",
    titulo: "Optimizar tus impuestos",
    icono: GraphIcon,
    presentacion: "pagina",
    descripcion: "La mejor combinación de lo que la ley te deja elegir antes de fin de año",
    orden: 50,
    modulo: "fiscal",
    cargar: () => import("./optimizador"),
  },
  // --- Áreas › Datos y Ajustes (the part of «Módulos» that belongs to each area) ---
  {
    id: "datos-dinero",
    ruta: "/areas/dinero/datos",
    etiqueta: "Datos de Dinero y gastos",
    titulo: "Datos de Dinero y gastos",
    icono: DatabaseIcon,
    presentacion: "pagina",
    descripcion: "Lo que sé de ti para esta área. Se cambia en Ajustes, en cada módulo",
    orden: 31,
    cargar: () => import("./datosArea").then((m) => ({ default: m.DatosDinero })),
  },
  {
    id: "ajustes-dinero",
    ruta: "/areas/dinero/ajustes",
    etiqueta: "Ajustes de Dinero y gastos",
    titulo: "Ajustes de Dinero y gastos",
    icono: GearIcon,
    presentacion: "pagina",
    descripcion: "Enciende o apaga lo que llevo en esta área y rellena sus datos",
    orden: 32,
    cargar: () => import("./ajustesArea").then((m) => ({ default: m.AjustesDinero })),
  },
  {
    id: "datos-casa",
    ruta: "/areas/casa/datos",
    etiqueta: "Datos de Casa y suministros",
    titulo: "Datos de Casa y suministros",
    icono: DatabaseIcon,
    presentacion: "pagina",
    descripcion: "Lo que sé de ti para esta área. Se cambia en Ajustes, en cada módulo",
    orden: 35,
    cargar: () => import("./datosArea").then((m) => ({ default: m.DatosCasa })),
  },
  {
    id: "ajustes-casa",
    ruta: "/areas/casa/ajustes",
    etiqueta: "Ajustes de Casa y suministros",
    titulo: "Ajustes de Casa y suministros",
    icono: GearIcon,
    presentacion: "pagina",
    descripcion: "Enciende o apaga lo que llevo en esta área y rellena sus datos",
    orden: 36,
    cargar: () => import("./ajustesArea").then((m) => ({ default: m.AjustesCasa })),
  },
  {
    id: "ajustes-impuestos",
    ruta: "/areas/impuestos/ajustes",
    etiqueta: "Ajustes de Impuestos y trámites",
    titulo: "Ajustes de Impuestos y trámites",
    icono: GearIcon,
    presentacion: "pagina",
    descripcion: "Enciende o apaga lo que llevo en esta área y rellena sus datos",
    orden: 55,
    cargar: () => import("./ajustesArea").then((m) => ({ default: m.AjustesImpuestos })),
  },
  // --- Encargos ---
  {
    id: "investigar",
    palabras: "investigación fuentes buscar estudio",
    ruta: "/encargos/investigar",
    etiqueta: "Investigar",
    titulo: "Investigar con fuentes",
    icono: TelescopeIcon,
    presentacion: "pagina",
    descripcion: "Respuestas con fuentes: cada afirmación lleva su cita literal comprobada.",
    orden: 60,
    cargar: () => import("./investigar"),
  },
  {
    id: "tareas",
    palabras: "tarea varios pasos objetivo",
    ruta: "/encargos/tareas",
    etiqueta: "Tareas",
    titulo: "Tareas de varios pasos",
    icono: TasklistIcon,
    presentacion: "pagina",
    descripcion: "Objetivos de varios pasos y días; nada se hace fuera de la app sin tu visto bueno.",
    orden: 61,
    cargar: () => import("./tareas"),
  },
  {
    id: "consejo",
    palabras: "decisión difícil opinión varias ia",
    ruta: "/encargos/consejo",
    etiqueta: "Consejo",
    titulo: "Consejo para decisiones difíciles",
    icono: PeopleIcon,
    presentacion: "pagina",
    descripcion: "Decisiones difíciles estudiadas por varias IA, por separado y de forma anónima",
    orden: 62,
    cargar: () => import("./consejo"),
  },
  {
    id: "navegador",
    palabras: "misión web sede electrónica",
    ruta: "/encargos/navegador",
    etiqueta: "Navegador",
    titulo: "Navegador: actúa por ti en webs oficiales",
    icono: GlobeIcon,
    presentacion: "pagina",
    descripcion: "Actúa por ti en webs oficiales, con tu sesión y bajo tu control.",
    orden: 63,
    flag: "navegador",
    cargar: () => import("./navegador"),
  },
  // --- Tú ---
  {
    id: "expediente",
    palabras: "tus datos expediente corregir",
    ruta: "/tu/lo-que-se/datos",
    etiqueta: "Datos",
    titulo: "Datos que sé de ti",
    icono: FileDirectoryIcon,
    presentacion: "pagina",
    descripcion: "Lo que sé de ti en esta conversación. Corrige o borra cualquier dato: las respuestas dependen de ellos",
    orden: 80,
    insignia: (i) =>
      i.datosEnExpediente > 0 ? { valor: i.datosEnExpediente, etiqueta: `${i.datosEnExpediente} guardados` } : null,
    cargar: () => import("./expediente"),
  },
  {
    id: "preferencias",
    ruta: "/tu/lo-que-se/preferencias",
    etiqueta: "Preferencias",
    titulo: "Preferencias que me has dicho",
    icono: SlidersIcon,
    presentacion: "pagina",
    descripcion: "Lo que me has dicho que no quieres, no puedes, prefieres o ya hiciste",
    orden: 81,
    cargar: () => import("./preferencias"),
  },
  {
    id: "recuerdos",
    palabras: "memoria olvidar",
    ruta: "/tu/lo-que-se/recuerdos",
    etiqueta: "Recuerdos",
    titulo: "Recuerdos de nuestras conversaciones",
    icono: BookmarkIcon,
    presentacion: "pagina",
    descripcion: "Lo que recuerdo de nuestras conversaciones, con la fecha en que me lo dijiste: puedes verlo, corregirlo o borrarlo",
    orden: 82,
    cargar: () => import("./recuerdos"),
  },
  {
    id: "conexiones",
    palabras: "gmail correo google",
    ruta: "/tu/conexiones",
    etiqueta: "Conexiones",
    titulo: "Conexiones con otros servicios",
    icono: PlugIcon,
    presentacion: "pagina",
    descripcion: "Gmail y lo que llevo para ti fuera de las áreas",
    orden: 84,
    cargar: () => import("./ajustesArea").then((m) => ({ default: m.Conexiones })),
  },
  {
    id: "movil",
    palabras: "notificaciones push dispositivo",
    ruta: "/tu/avisos",
    etiqueta: "Avisos en el móvil",
    titulo: "Avisos en el móvil",
    icono: DeviceMobileIcon,
    presentacion: "pagina",
    descripcion: "Te avisamos en este dispositivo cuando haya algo urgente",
    orden: 86,
    flag: "pwa",
    cargar: () => import("./movil"),
  },
  {
    id: "revision",
    palabras: "calidad errores evaluación",
    ruta: "/tu/calidad",
    etiqueta: "Revisión",
    titulo: "Revisión de errores",
    icono: ChecklistIcon,
    presentacion: "pagina",
    descripcion: "Lo que el asistente hizo mal, para que no vuelva a pasar.",
    orden: 90,
    cargar: () => import("./revision"),
  },
];

/** The panel shown at `ruta` among `paneles` (the offered ones), or undefined. */
export function panelEnRuta(paneles: DefinicionPanel[], ruta: string): DefinicionPanel | undefined {
  return paneles.find((p) => p.ruta === ruta);
}

/** Where the registry puts the panel `id` (also for one not offered now), or null for an unknown id. */
export function rutaDePanel(id: string): string | null {
  return REGISTRO.find((p) => p.id === id)?.ruta ?? null;
}

const precargados = new Set<string>();

/**
 * Downloads a panel's chunk before it opens (pointer over or focus on its link), so the click finds it ready.
 * The module system keeps the promise: PanelHost's React.lazy then resolves at once. A failed download is
 * forgotten, so the next hover or the opening itself tries again.
 */
export function precargarPanel(panel: DefinicionPanel): void {
  if (precargados.has(panel.id)) return;
  precargados.add(panel.id);
  panel.cargar().catch(() => precargados.delete(panel.id));
}

function ocultosEnLaBuild(): Set<string> {
  const texto = (import.meta.env.VITE_PANELES_OCULTOS as string | undefined) ?? "";
  return new Set(
    texto
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean),
  );
}

const OCULTOS = ocultosEnLaBuild();

export function esVisible(panel: DefinicionPanel, v: Visibilidad): boolean {
  if (OCULTOS.has(panel.id)) return false;
  if (panel.requiereCuenta && !v.conCuenta) return false;
  if (panel.flag && !v.flags[panel.flag]) return false;
  if (panel.modulo && v.modulosActivos !== null && !v.modulosActivos.has(panel.modulo)) return false;
  return true;
}

/** The panels offered right now, in navigation order. */
export function panelesVisibles(v: Visibilidad, registro: DefinicionPanel[] = REGISTRO): DefinicionPanel[] {
  return registro.filter((p) => esVisible(p, v)).sort((a, b) => a.orden - b.orden);
}

/**
 * The modules switched on according to GET /modulos, or null when unknown. A module the backend does not list
 * is not "off": an older backend without it keeps every panel as before.
 */
export function modulosActivos(datos: { modulos: { clave: string; activo: boolean }[] } | null): Set<string> | null {
  if (datos === null) return null;
  const listados = new Set(datos.modulos.map((m) => m.clave));
  const activos = new Set(datos.modulos.filter((m) => m.activo).map((m) => m.clave));
  // Modules the registry needs but the backend does not know are treated as on.
  for (const panel of REGISTRO) if (panel.modulo && !listados.has(panel.modulo)) activos.add(panel.modulo);
  return activos;
}
