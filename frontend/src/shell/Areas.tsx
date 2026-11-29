// «Áreas»: Dinero y gastos, Casa y suministros, Impuestos y trámites. Without an area, a list of the three; inside
// one, its sentence and four tabs: Resumen (what is going on there and example requests), Calcular (its
// calculators), Datos and Ajustes. The calculators, Datos and Ajustes are panels of the registry, mounted under
// these tabs by the shell's PanelHost (src/shell/destinos.ts, panelDeRuta).

import type { AdvisorNotification } from "../api";
import type { AccionPendiente, ModuloInfo } from "../apiModulos";
import { AREAS, estadoArea } from "../lib/areas";
import type { AreaRuta, PestanaArea, Ruta } from "../lib/rutas";
import { AREAS_RUTA, PESTANAS_AREA, alPulsarEnlace, rutaAHref } from "../lib/rutas";
import { areaDeAviso, modulosDeArea } from "../paneles/modulosDeArea";
import { precargarPanel } from "../paneles/registro";
import type { DefinicionPanel } from "../paneles/tipos";
import { Blankslate, Caja, Flash, Label, Link, PestanasSeccion } from "../ui";
import { ArrowRightIcon, CalendarIcon, CheckCircleIcon, NumberIcon } from "../ui/iconos";
import { AREAS_NAV, NOMBRE_PESTANA, areaNav } from "./destinos";

type RutaAreas = Extract<Ruta, { destino: "areas" }>;

export interface AreasProps {
  ruta: RutaAreas;
  paneles: DefinicionPanel[];
  modulos: ModuloInfo[] | null;
  avisos: AdvisorNotification[];
  acciones: AccionPendiente[];
  onPreguntar: (texto: string) => void;
  /** Go to a path of the app. */
  onIr: (href: string) => void;
}

function calculadorasDe(area: AreaRuta, paneles: DefinicionPanel[]): DefinicionPanel[] {
  return areaNav(area)
    .calculadoras.map((id) => paneles.find((p) => p.id === id && p.ruta.startsWith(`/areas/${area}/calcular/`)))
    .filter((p): p is DefinicionPanel => p !== undefined);
}

function Indice({ modulos }: Pick<AreasProps, "modulos">) {
  return (
    <ul className="m-0 grid list-none gap-4 p-0 sm:grid-cols-3">
      {AREAS_NAV.map((a) => {
        const datos = AREAS.find((x) => x.id === a.id);
        const estado = datos ? estadoArea(datos, modulos) : "lista";
        const Icono = a.icono;
        const href = rutaAHref({ destino: "areas", area: a.id, pestana: "resumen", calculadora: null });
        const hrefAjustes = rutaAHref({ destino: "areas", area: a.id, pestana: "ajustes", calculadora: null });
        return (
          <li key={a.id} className="flex">
            <Caja as="article" aria-labelledby={`indice-${a.id}`} className="flex w-full flex-col">
              <Caja.Cabecera
                nivel={2}
                titulo={
                  <span id={`indice-${a.id}`} className="flex items-center gap-2">
                    <Icono className="shrink-0 text-fg-muted" />
                    <Link href={href} onClick={alPulsarEnlace(href)} data-area={a.id}>
                      {a.nombre}
                    </Link>
                  </span>
                }
                acciones={estado === "apagada" ? <Label variant="attention">Apagada</Label> : undefined}
              />
              <Caja.Cuerpo className="text-fg-muted">{a.descripcion}</Caja.Cuerpo>
              <Caja.Pie className="mt-auto">
                <Link href={hrefAjustes} onClick={alPulsarEnlace(hrefAjustes)} data-panel={`ajustes-${a.id}`}>
                  Ajustes
                </Link>
              </Caja.Pie>
            </Caja>
          </li>
        );
      })}
    </ul>
  );
}

function Resumen({ area, paneles, modulos, avisos, acciones, onPreguntar }: AreasProps & { area: AreaRuta }) {
  const def = areaNav(area);
  const datos = AREAS.find((a) => a.id === area);
  const estado = datos ? estadoArea(datos, modulos) : "lista";
  const claves = modulosDeArea(area);
  const pendientes = acciones.filter((a) => a.estado === "pendiente" && claves.has(a.modulo));
  const plazos = avisos
    .filter((n) => n.due_date && areaDeAviso(n, AREAS_RUTA) === area)
    .sort((a, b) => (a.due_date ?? "").localeCompare(b.due_date ?? ""));
  const calculadoras = calculadorasDe(area, paneles);
  const hrefAjustes = rutaAHref({ destino: "areas", area, pestana: "ajustes", calculadora: null });

  return (
    <div className="flex flex-col gap-4">
      {estado === "apagada" && (
        <Flash variant="warning">
          Esta área está apagada: no la llevo ni te aviso de nada.{" "}
          <Link href={hrefAjustes} onClick={alPulsarEnlace(hrefAjustes)}>
            Enciéndela en Ajustes
          </Link>
          .
        </Flash>
      )}
      {(pendientes.length > 0 || plazos.length > 0) && (
        <Caja as="section" aria-labelledby={`resumen-${area}-pendiente`}>
          <Caja.Cabecera nivel={2} titulo={<span id={`resumen-${area}-pendiente`}>Lo pendiente en esta área</span>} />
          <Caja.Lista>
            {pendientes.length > 0 && (
              <Caja.Fila className="flex items-center gap-3">
                <CheckCircleIcon className="shrink-0 text-fg-attention" />
                <span className="min-w-0 flex-1">
                  {pendientes.length === 1 ? "Una cosa espera tu visto bueno" : `${pendientes.length} cosas esperan tu visto bueno`}
                </span>
                <Link href="/hoy" onClick={alPulsarEnlace("/hoy")}>
                  Ver en Hoy
                </Link>
              </Caja.Fila>
            )}
            {plazos.map((n) => (
              <Caja.Fila key={n.id} className="flex items-center gap-3">
                <CalendarIcon className="shrink-0 text-fg-muted" />
                <span className="min-w-0 flex-1 break-words">{n.title}</span>
              </Caja.Fila>
            ))}
          </Caja.Lista>
        </Caja>
      )}
      {calculadoras.length > 0 && (
        <section aria-labelledby={`resumen-${area}-calcular`} className="flex flex-col gap-2">
          <h2 id={`resumen-${area}-calcular`} className="m-0 text-base font-semibold">
            Calcular
          </h2>
          <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
            {calculadoras.map((p) => (
              <li key={p.id}>
                <Link href={p.ruta} onClick={alPulsarEnlace(p.ruta)} data-panel={p.id} onPointerEnter={() => precargarPanel(p)}>
                  {p.titulo}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
      {datos?.ejemplos && datos.ejemplos.length > 0 && estado === "lista" && (
        <Caja as="section" aria-labelledby={`resumen-${area}-ejemplos`}>
          <Caja.Cabecera nivel={2} titulo={<span id={`resumen-${area}-ejemplos`}>Pídeme, por ejemplo</span>} />
          <Caja.Lista>
            {datos.ejemplos.map((e) => (
              <Caja.Fila key={e.titulo} className="p-0!">
                <button
                  type="button"
                  onClick={() => onPreguntar(e.pregunta)}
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
        </Caja>
      )}
      <p className="m-0 text-xs text-fg-muted">
        {def.nombre}: lo que sé de ti para esta área está en Datos; lo que llevo y lo que no, en{" "}
        <Link href={hrefAjustes} onClick={alPulsarEnlace(hrefAjustes)}>
          Ajustes
        </Link>
        .
      </p>
    </div>
  );
}

function Calcular({ area, paneles, calculadora, modulos }: AreasProps & { area: AreaRuta; calculadora: string | null }) {
  const calculadoras = calculadorasDe(area, paneles);
  const esperadas = areaNav(area).calculadoras.filter((id) => !["investigar", "consejo", "tareas", "navegador"].includes(id));
  const noOfrecida = calculadora !== null && !calculadoras.some((p) => p.id === calculadora);
  const hrefAjustes = rutaAHref({ destino: "areas", area, pestana: "ajustes", calculadora: null });
  if (esperadas.length === 0)
    return (
      <Blankslate narrow>
        <Blankslate.Visual>
          <NumberIcon size={24} />
        </Blankslate.Visual>
        <Blankslate.Heading as="h2">Esta área todavía no tiene calculadoras</Blankslate.Heading>
        <Blankslate.Description>Pregúntame en una conversación: hago la cuenta con tus datos y te digo de dónde sale cada cifra.</Blankslate.Description>
      </Blankslate>
    );
  return (
    <div className="flex flex-col gap-3">
      <h2 className="sr-only">Calculadoras</h2>
      <ul className="m-0 grid list-none gap-3 p-0 sm:grid-cols-3">
        {calculadoras.map((p) => {
          const Icono = p.icono;
          const actual = p.id === calculadora;
          return (
            <li key={p.id} className="flex">
              <a
                href={p.ruta}
                aria-current={actual ? "page" : undefined}
                data-panel={p.id}
                onClick={alPulsarEnlace(p.ruta)}
                onPointerEnter={() => precargarPanel(p)}
                onFocus={() => precargarPanel(p)}
                className={`flex w-full flex-col gap-1 rounded-medium border p-3 text-fg-default no-underline hover:bg-canvas-muted hover:no-underline ${actual ? "border-border-accent-emphasis bg-canvas-muted" : "border-border-default"}`}
              >
                <span className="flex items-center gap-2 font-semibold">
                  <Icono className="shrink-0 text-fg-muted" />
                  {p.titulo}
                </span>
                {p.descripcion && <span className="text-xs text-fg-muted">{p.descripcion}</span>}
              </a>
            </li>
          );
        })}
      </ul>
      {calculadoras.length === 0 && modulos !== null && (
        <Flash variant="warning">
          Las calculadoras de esta área se encienden con el área.{" "}
          <Link href={hrefAjustes} onClick={alPulsarEnlace(hrefAjustes)}>
            Ir a Ajustes
          </Link>
        </Flash>
      )}
      {noOfrecida && calculadoras.length > 0 && <Flash variant="warning">Esa calculadora no está disponible ahora. Elige otra.</Flash>}
      {calculadora === null && calculadoras.length > 0 && <p className="m-0 text-fg-muted">Elige una calculadora.</p>}
    </div>
  );
}

export function Areas(props: AreasProps) {
  const { ruta, paneles } = props;
  if (ruta.area === null)
    return (
      <div className="flex flex-col gap-4">
        <p className="m-0 text-fg-muted">Las partes de tu vida que llevo. Cada una tiene su resumen, sus cálculos, sus datos y sus ajustes.</p>
        <Indice modulos={props.modulos} />
      </div>
    );
  const area = ruta.area;
  const def = areaNav(area);
  const panelDe = (p: PestanaArea) => (p === "datos" ? (area === "impuestos" ? "expediente" : `datos-${area}`) : p === "ajustes" ? `ajustes-${area}` : undefined);
  return (
    <div className="flex flex-col gap-4">
      <p className="m-0 text-fg-muted">{def.descripcion}</p>
      <PestanasSeccion
        aria-label={`Secciones de ${def.nombre}`}
        pestanas={PESTANAS_AREA.map((p) => {
          const href = rutaAHref({ destino: "areas", area, pestana: p, calculadora: null });
          const panel = panelDe(p);
          const def = panel ? paneles.find((x) => x.id === panel) : undefined;
          return {
            id: p,
            etiqueta: NOMBRE_PESTANA[p],
            href,
            panel,
            actual: ruta.pestana === p,
            alElegir: () => props.onIr(href),
            alPrecargar: def ? () => precargarPanel(def) : undefined,
          };
        })}
      />
      {ruta.pestana === "resumen" && <Resumen {...props} area={area} />}
      {ruta.pestana === "calcular" && <Calcular {...props} area={area} calculadora={ruta.calculadora} />}
    </div>
  );
}
