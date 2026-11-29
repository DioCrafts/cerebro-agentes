// The navigation between destinations (docs/ui/arbol-navegacion.md), in two shapes:
//
//   NavegacionLateral — the sidebar on a computer, like GitHub's NavList: one link per destination, with
//                       children indented under it (the three areas under «Áreas»).
//   BarraInferior     — the bar at the bottom of a phone: the five destinations in five equal columns, so none is
//                       ever off screen, each at least 44 px tall (WCAG 2.5.5).
//
// Every item is a real link (Ctrl/⌘-click opens a new tab); a plain click runs `alElegir`. The current place has
// aria-current="page". A counter adds what it counts for screen readers only («Hoy, 3 esperan tu visto bueno»).
//
//   <NavegacionLateral aria-label="Destinos" items={[{ id: "hoy", etiqueta: "Hoy", href: "/hoy", icono: InboxIcon, actual: true, alElegir }]} />

import type { Icon } from "@primer/octicons-react";
import { CounterLabel, VisuallyHidden } from "@primer/react";
import type { MouseEvent } from "react";

import { clicNormal } from "../lib/rutas";
import estilos from "./NavegacionDestinos.module.css";

export interface ItemNavegacion {
  id: string;
  etiqueta: string;
  href: string;
  icono?: Icon;
  /** This item is the place on screen. */
  actual: boolean;
  /** The place on screen is one of its children. */
  contiene?: boolean;
  contador?: number;
  /** What the counter means, read after the label («3 esperan tu visto bueno»). */
  contadorEtiqueta?: string;
  /** Keyboard shortcut, as aria-keyshortcuts says it («g h»). */
  atajo?: string;
  hijos?: ItemNavegacion[];
  alElegir: () => void;
}

function alPulsar(item: ItemNavegacion) {
  return (e: MouseEvent) => {
    if (!clicNormal(e)) return;
    e.preventDefault();
    item.alElegir();
  };
}

function TextoContador({ item }: { item: ItemNavegacion }) {
  if (!item.contador) return null;
  return <VisuallyHidden>{`, ${item.contadorEtiqueta ?? item.contador}`}</VisuallyHidden>;
}

function Enlace({ item }: { item: ItemNavegacion }) {
  const Icono = item.icono;
  return (
    <a
      href={item.href}
      className={`${estilos.item} ${item.contiene ? estilos.contiene : ""}`}
      aria-current={item.actual ? "page" : undefined}
      aria-keyshortcuts={item.atajo}
      data-destino={item.id}
      onClick={alPulsar(item)}
    >
      {Icono && (
        <span className={estilos.icono}>
          <Icono size={16} />
        </span>
      )}
      <span className={estilos.etiqueta}>{item.etiqueta}</span>
      {item.contador !== undefined && item.contador > 0 && (
        <span className={estilos.contador} aria-hidden>
          <CounterLabel>{item.contador}</CounterLabel>
        </span>
      )}
      <TextoContador item={item} />
    </a>
  );
}

export function NavegacionLateral({ items, "aria-label": etiqueta }: { items: ItemNavegacion[]; "aria-label": string }) {
  return (
    <nav aria-label={etiqueta}>
      <ul className={estilos.lateral}>
        {items.map((item) => (
          <li key={item.id}>
            <Enlace item={item} />
            {item.hijos && item.hijos.length > 0 && (
              <ul className={estilos.hijos}>
                {item.hijos.map((h) => (
                  <li key={h.id}>
                    <Enlace item={h} />
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    </nav>
  );
}

export function BarraInferior({ items, "aria-label": etiqueta }: { items: ItemNavegacion[]; "aria-label": string }) {
  return (
    <nav aria-label={etiqueta} className={estilos.inferior}>
      <ul className={estilos.inferiorLista}>
        {items.map((item) => {
          const Icono = item.icono;
          return (
            <li key={item.id}>
              <a
                href={item.href}
                className={estilos.inferiorItem}
                aria-current={item.actual || item.contiene ? "page" : undefined}
                data-destino={item.id}
                onClick={alPulsar(item)}
              >
                {Icono && <Icono size={24} />}
                <span className={estilos.inferiorEtiqueta}>{item.etiqueta}</span>
                {item.contador !== undefined && item.contador > 0 && (
                  <span className={estilos.punto} aria-hidden>
                    {item.contador > 99 ? "99+" : item.contador}
                  </span>
                )}
                <TextoContador item={item} />
              </a>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/** Room under the page for the bottom bar (a phone only). */
export function HuecoBarraInferior() {
  return <div className={estilos.hueco} aria-hidden />;
}
