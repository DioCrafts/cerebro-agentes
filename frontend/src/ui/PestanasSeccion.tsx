// PestanasSeccion: the tabs inside a destination (an area's Resumen · Calcular · Datos · Ajustes, the kinds of
// encargo, the sections of «Tú»). Real links with aria-current="page" on the current one; they wrap onto a new line
// when they do not fit, so none hides off screen.
//
//   <PestanasSeccion aria-label="Secciones del área" pestanas={[{ id: "resumen", etiqueta: "Resumen", href: "/areas/dinero/resumen", actual: true, alElegir }]} />

import type { Icon } from "@primer/octicons-react";
import { CounterLabel, VisuallyHidden } from "@primer/react";

import { clicNormal } from "../lib/rutas";
import estilos from "./PestanasSeccion.module.css";

export interface PestanaSeccion {
  id: string;
  etiqueta: string;
  href: string;
  icono?: Icon;
  actual: boolean;
  contador?: number;
  contadorEtiqueta?: string;
  /** The registry panel it opens (data-panel, read by the measurement harness). */
  panel?: string;
  alElegir: () => void;
  alPrecargar?: () => void;
}

export function PestanasSeccion({ pestanas, "aria-label": etiqueta }: { pestanas: PestanaSeccion[]; "aria-label": string }) {
  return (
    <nav aria-label={etiqueta} className={estilos.envoltura}>
      <ul className={estilos.lista}>
        {pestanas.map((p) => {
          const Icono = p.icono;
          return (
            <li key={p.id}>
              <a
                href={p.href}
                className={estilos.item}
                aria-current={p.actual ? "page" : undefined}
                data-panel={p.panel}
                onPointerEnter={p.alPrecargar}
                onFocus={p.alPrecargar}
                onClick={(e) => {
                  if (!clicNormal(e)) return;
                  e.preventDefault();
                  p.alElegir();
                }}
              >
                {Icono && (
                  <span className={estilos.icono}>
                    <Icono size={16} />
                  </span>
                )}
                {p.etiqueta}
                {p.contador !== undefined && p.contador > 0 && (
                  <>
                    <span aria-hidden>
                      <CounterLabel>{p.contador}</CounterLabel>
                    </span>
                    <VisuallyHidden>{`, ${p.contadorEtiqueta ?? p.contador}`}</VisuallyHidden>
                  </>
                )}
              </a>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
