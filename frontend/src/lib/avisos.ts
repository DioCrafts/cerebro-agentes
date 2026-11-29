// What a notice's suggested action does when pressed (NotificationsPanel). The server sends each action as
// a sentence («Ábrela en «Tareas».», «Consulta el texto consolidado en el BOE: https://…», «Indica al asesor
// tu comunidad autónoma.»); here it becomes a button that opens the panel that does it, a link to the page
// it names, or a question to Cerebro about it. No React here.

import { enlaceWeb } from "./urls";

export type AccionAviso =
  | { tipo: "panel"; texto: string; panel: string; destino: string }
  | { tipo: "enlace"; texto: string; url: string }
  | { tipo: "preguntar"; texto: string; pregunta: string };

// Panel ids of paneles/registro.ts, with the name the button says it opens.
const PANELES: Array<{ patron: RegExp; panel: string; destino: string }> = [
  { patron: /^Indica al asesor\b/i, panel: "expediente", destino: "Tus datos" },
  { patron: /«Tareas»|\btareas?\b/i, panel: "tareas", destino: "Tareas" },
  { patron: /\bsimul/i, panel: "simulador", destino: "el simulador de la renta" },
  { patron: /optimiz|fin de año/i, panel: "optimizador", destino: "Optimizar mis impuestos" },
  { patron: /(^|\s)autónomos?\b|modelo 130|modelo 303/i, panel: "autonomos", destino: "Autónomos" },
  { patron: /preferencias/i, panel: "preferencias", destino: "Tus preferencias" },
];

const URL_EN_TEXTO = /https?:\/\/\S+/;

/** The sentence the server sent, read as something to do. `titulo`: the notice's, for the question. */
export function accionDeAviso(texto: string, titulo: string): AccionAviso {
  const encontrada = URL_EN_TEXTO.exec(texto);
  const url = encontrada ? enlaceWeb(encontrada[0].replace(/[.,;)]+$/, "")) : null;
  if (url) {
    const resto = texto.replace(URL_EN_TEXTO, "").replace(/[\s:]+$/, "").trim();
    return { tipo: "enlace", texto: resto || "Abrir la página", url };
  }
  const panel = PANELES.find((p) => p.patron.test(texto));
  if (panel) return { tipo: "panel", texto, panel: panel.panel, destino: panel.destino };
  return { tipo: "preguntar", texto, pregunta: `Sobre el aviso «${titulo}»: ${texto.replace(/\.$/, "")}. ¿Cómo lo hago?` };
}
