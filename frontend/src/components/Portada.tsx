// The areas of life Cerebro looks after (src/lib/areas.ts) as cards with example requests and links to their tools,
// and how it earns trust. Shown in an empty conversation (with a greeting) and in «Hoy» when nothing is pending
// (without it: Hoy has its own header). What waits for the user is in Hoy, not here. The question box is the single
// way in: the brain picks the specialist, so the user never has to choose an area before asking.

import type { ModuloInfo } from "../apiModulos";
import type { Area } from "../lib/areas";
import { AREAS, estadoArea } from "../lib/areas";
import type { DefinicionPanel } from "../paneles/tipos";
import { Button, Caja, Label } from "../ui";
import { AppsIcon, ArrowRightIcon, ShieldCheckIcon, PersonIcon, QuoteIcon } from "../ui/iconos";
import { Monogram } from "./Brand";

const CONFIANZA = [
  {
    icono: QuoteIcon,
    titulo: "Cita sus fuentes",
    texto: "Cada afirmación lleva su fuente comprobada y cada cifra sale de un cálculo que se puede repetir.",
  },
  {
    icono: ShieldCheckIcon,
    titulo: "No actúa sin ti",
    texto: "Si hay que enviar un correo o dar de baja algo, lo dejo preparado y espera tu visto bueno.",
  },
  {
    icono: PersonIcon,
    titulo: "Recuerda lo que le cuentas",
    texto: "Lo que sabe de ti lo puedes corregir o borrar en «Lo que sé de ti».",
  },
] as const;

export interface PortadaProps {
  /** Send a request to the conversation. */
  onPick: (pregunta: string) => void;
  /** Open a panel of the registry (an area's calculator, its Ajustes: `ajustes-<área>`). */
  onAbrir: (id: string) => void;
  /** Go to «Áreas». */
  onIrAAreas: () => void;
  /** The panels offered now (a tool link shows only when its panel is offered). */
  paneles: DefinicionPanel[];
  /** GET /modulos, or null while unknown. */
  modulos: ModuloInfo[] | null;
  /** With the greeting on top (an empty conversation); Hoy has its own header. */
  saludo?: boolean;
}

export function Portada({ onPick, onAbrir, onIrAAreas, paneles, modulos, saludo = true }: PortadaProps) {
  return (
    <div className="flex flex-col gap-6">
      {saludo && (
        <header className="flex items-start gap-4 pt-2">
          <Monogram size={48} className="shrink-0" />
          <div className="min-w-0">
            <h2 className="m-0 text-xl font-semibold">¿En qué te ayudo hoy?</h2>
            <p className="m-0 mt-1 text-fg-muted">
              Llevo tus papeles, tus gastos y tu casa, investigo lo que necesites con fuentes y te aviso antes de que algo venza.
              Escríbemelo abajo con tus palabras.
            </p>
          </div>
        </header>
      )}

      <section aria-labelledby="titulo-areas" className="flex flex-col gap-3">
        <div className="flex items-center justify-between gap-2">
          {/* Under the greeting's h2 in a conversation; straight under the page's h1 in Hoy. */}
          <TituloAreas nivel={saludo ? 3 : 2} />
          <Button size="small" variant="invisible" leadingVisual={AppsIcon} onClick={onIrAAreas}>
            Ir a Áreas
          </Button>
        </div>
        <ul className="m-0 grid list-none gap-4 p-0 sm:grid-cols-2">
          {AREAS.map((area) => (
            <li key={area.id} className="flex">
              <TarjetaArea
                area={area}
                estado={estadoArea(area, modulos)}
                paneles={paneles}
                nivel={saludo ? 4 : 3}
                onPick={onPick}
                onAbrir={onAbrir}
              />
            </li>
          ))}
        </ul>
      </section>

      <ul className="m-0 grid list-none gap-4 p-0 sm:grid-cols-3">
        {CONFIANZA.map(({ icono: Icono, titulo, texto }) => (
          <li key={titulo} className="flex gap-3">
            <Icono className="mt-0.5 shrink-0 text-fg-muted" />
            <div>
              <p className="m-0 font-semibold">{titulo}</p>
              <p className="m-0 text-xs text-fg-muted">{texto}</p>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

function TituloAreas({ nivel }: { nivel: 2 | 3 }) {
  const Titulo = nivel === 2 ? "h2" : "h3";
  return (
    <Titulo id="titulo-areas" className="m-0 text-base font-semibold">
      Tus áreas
    </Titulo>
  );
}

interface TarjetaAreaProps {
  area: Area;
  estado: ReturnType<typeof estadoArea>;
  paneles: DefinicionPanel[];
  /** Level of the card's heading. */
  nivel: 3 | 4;
  onPick: (pregunta: string) => void;
  onAbrir: (id: string) => void;
}

function TarjetaArea({ area, estado, paneles, nivel, onPick, onAbrir }: TarjetaAreaProps) {
  const { icono: Icono } = area;
  const herramientas = (area.paneles ?? [])
    .map((id) => paneles.find((p) => p.id === id))
    .filter((p): p is DefinicionPanel => p !== undefined);
  const idTitulo = `area-${area.id}`;
  const lista = estado === "lista";

  return (
    <Caja as="article" aria-labelledby={idTitulo} className="flex w-full flex-col">
      <Caja.Cabecera
        nivel={nivel}
        titulo={
          <span id={idTitulo} className="flex items-center gap-2">
            <Icono className="shrink-0 text-fg-muted" />
            {area.nombre}
          </span>
        }
        acciones={
          estado === "proximamente" ? (
            <Label variant="secondary">Próximamente</Label>
          ) : estado === "apagada" ? (
            <Label variant="attention">Apagada</Label>
          ) : undefined
        }
      />
      <Caja.Cuerpo className={estado === "proximamente" ? "text-fg-muted" : undefined}>{area.descripcion}</Caja.Cuerpo>
      {lista && area.ejemplos && area.ejemplos.length > 0 && (
        <Caja.Lista aria-label={`Ejemplos de ${area.nombre}`}>
          {area.ejemplos.map((e) => (
            <Caja.Fila key={e.titulo} className="p-0!">
              <button
                type="button"
                onClick={() => onPick(e.pregunta)}
                className="flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-canvas-muted"
              >
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold text-fg-accent">{e.titulo}</span>
                  <span className="block text-xs text-fg-muted">{e.pregunta}</span>
                </span>
                <ArrowRightIcon className="mt-1 shrink-0 text-fg-muted" />
              </button>
            </Caja.Fila>
          ))}
        </Caja.Lista>
      )}
      {lista && herramientas.length > 0 && (
        <Caja.Pie className="mt-auto flex flex-wrap gap-2">
          {herramientas.map((p) => (
            <Button key={p.id} size="small" leadingVisual={p.icono} onClick={() => onAbrir(p.id)}>
              {p.etiqueta}
            </Button>
          ))}
        </Caja.Pie>
      )}
      {estado === "apagada" && (
        <Caja.Pie className="mt-auto">
          <Button size="small" leadingVisual={AppsIcon} onClick={() => onAbrir(`ajustes-${area.id}`)}>
            Encender en Ajustes
          </Button>
        </Caja.Pie>
      )}
    </Caja>
  );
}
