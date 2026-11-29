// The five destinations of the navigation and what each one holds (docs/ui/arbol-navegacion.md): their names,
// icons and `g` shortcuts, the areas with their tabs, the kinds of encargo and the sections of «Tú». Also which
// panel of the registry each place shows, and the canonical path of a place (`/tu` is `/tu/lo-que-se/datos`).

import type { Icon } from "../ui/iconos";
import {
  AppsIcon,
  CommentDiscussionIcon,
  InboxIcon,
  ListUnorderedIcon,
  PersonIcon,
} from "../ui/iconos";
import { AREAS } from "../lib/areas";
import type { AreaRuta, Destino, PestanaArea, Ruta, SeccionTu, SubLoQueSe } from "../lib/rutas";
import { AREAS_RUTA, rutaAHref } from "../lib/rutas";

export interface DefDestino {
  id: Destino;
  etiqueta: string;
  icono: Icon;
  /** The letter after `g` that goes there. */
  atajo: string;
  /** Words that find it in the palette. */
  palabras: string;
}

export const DESTINOS: DefDestino[] = [
  { id: "hoy", etiqueta: "Hoy", icono: InboxIcon, atajo: "h", palabras: "inicio portada pendiente visto bueno avisos plazos" },
  { id: "preguntar", etiqueta: "Preguntar", icono: CommentDiscussionIcon, atajo: "p", palabras: "conversación chat pregunta" },
  { id: "encargos", etiqueta: "Encargos", icono: ListUnorderedIcon, atajo: "e", palabras: "investigar tareas consejo navegador en marcha" },
  { id: "areas", etiqueta: "Áreas", icono: AppsIcon, atajo: "a", palabras: "dinero casa impuestos calcular módulos" },
  { id: "tu", etiqueta: "Tú", icono: PersonIcon, atajo: "t", palabras: "lo que sé de ti datos preferencias recuerdos cuenta" },
];

export interface DefArea {
  id: AreaRuta;
  nombre: string;
  icono: Icon;
  descripcion: string;
  /** Panels of «Calcular», in order. */
  calculadoras: string[];
}

/** The three areas of the navigation, with the name, icon and sentence of src/lib/areas.ts. */
export const AREAS_NAV: DefArea[] = AREAS_RUTA.map((id) => {
  const area = AREAS.find((a) => a.id === id);
  if (!area) throw new Error(`Área sin definir en lib/areas.ts: ${id}`);
  return { id, nombre: area.nombre, icono: area.icono, descripcion: area.descripcion, calculadoras: area.paneles ?? [] };
});

export function areaNav(id: AreaRuta): DefArea {
  return AREAS_NAV.find((a) => a.id === id) ?? (AREAS_NAV[0] as DefArea);
}

export const NOMBRE_PESTANA: Record<PestanaArea, string> = {
  resumen: "Resumen",
  calcular: "Calcular",
  datos: "Datos",
  ajustes: "Ajustes",
};

/** The kinds of encargo: things that work on their own and take a while. Each is a panel of the registry. */
export const TIPOS_ENCARGO: { id: string; nombre: string; detalle: string }[] = [
  { id: "investigar", nombre: "Investigación con fuentes", detalle: "Leo fuentes oficiales y la web y cito cada afirmación." },
  { id: "tareas", nombre: "Tarea de varios pasos", detalle: "Un objetivo que dura días; te pido el visto bueno antes de cada paso que sale de la app." },
  { id: "consejo", nombre: "Consejo para decisiones difíciles", detalle: "Varias IA estudian la decisión por separado y te doy su dictamen." },
  { id: "navegador", nombre: "Misión en una web", detalle: "Hago un trámite en una web oficial con tu sesión, paso a paso." },
];

export const NOMBRE_SECCION_TU: Record<SeccionTu, string> = {
  "lo-que-se": "Lo que sé de ti",
  conexiones: "Conexiones",
  avisos: "Avisos y dispositivos",
  privacidad: "Privacidad y cuenta",
  calidad: "Calidad del asistente",
};

export const NOMBRE_LO_QUE_SE: Record<SubLoQueSe, string> = {
  datos: "Datos",
  preferencias: "Preferencias",
  recuerdos: "Recuerdos",
};

const PANEL_LO_QUE_SE: Record<SubLoQueSe, string> = { datos: "expediente", preferencias: "preferencias", recuerdos: "recuerdos" };

/**
 * The canonical form of a place: `/tu` and `/tu/lo-que-se` open «Datos», `/areas/<área>` opens «Resumen» and `/c`
 * opens the conversation on screen.
 */
export function rutaCanonica(ruta: Ruta, conversacionActiva: string): Ruta {
  if (ruta.destino === "preguntar" && ruta.conversacion === null) return { destino: "preguntar", conversacion: conversacionActiva };
  if (ruta.destino === "tu" && (ruta.seccion === null || (ruta.seccion === "lo-que-se" && ruta.sub === null)))
    return { destino: "tu", seccion: "lo-que-se", sub: "datos" };
  if (ruta.destino === "areas" && ruta.pestana !== "calcular" && ruta.calculadora !== null) return { ...ruta, calculadora: null };
  return ruta;
}

/** The registry panel a place shows (null: the destination's own content only). */
export function panelDeRuta(ruta: Ruta): string | null {
  switch (ruta.destino) {
    case "hoy":
      return ruta.hoja;
    case "preguntar":
      return null;
    case "encargos":
      return ruta.tipo;
    case "areas":
      if (!ruta.area) return null;
      if (ruta.pestana === "calcular") return ruta.calculadora;
      // Impuestos has a data panel of its own: the fiscal facts of «Lo que sé de ti › Datos».
      if (ruta.pestana === "datos") return ruta.area === "impuestos" ? "expediente" : `datos-${ruta.area}`;
      if (ruta.pestana === "ajustes") return `ajustes-${ruta.area}`;
      return null;
    case "tu":
      switch (ruta.seccion) {
        case "lo-que-se":
          return PANEL_LO_QUE_SE[ruta.sub ?? "datos"];
        case "conexiones":
          return "conexiones";
        case "avisos":
          return "movil";
        case "calidad":
          return "revision";
        default:
          return null;
      }
  }
}

/** The name of a place, for the header (the page's h1) and the window title. */
export function tituloDeRuta(ruta: Ruta, tituloConversacion: string): string {
  switch (ruta.destino) {
    case "hoy":
      return "Hoy";
    case "preguntar":
      return tituloConversacion;
    case "encargos":
      return "Encargos";
    case "areas":
      return ruta.area ? areaNav(ruta.area).nombre : "Áreas";
    case "tu":
      return ruta.seccion ? NOMBRE_SECCION_TU[ruta.seccion] : "Tú";
  }
}

/** Where each destination's link goes. */
export function hrefDestino(id: Destino, conversacionActiva: string): string {
  switch (id) {
    case "hoy":
      return "/hoy";
    case "preguntar":
      return rutaAHref({ destino: "preguntar", conversacion: conversacionActiva });
    case "encargos":
      return "/encargos";
    case "areas":
      return "/areas";
    case "tu":
      return "/tu/lo-que-se/datos";
  }
}
