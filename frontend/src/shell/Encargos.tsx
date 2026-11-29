// «Encargos»: what works on its own and takes a while (a research, a task of several steps, the council, a mission
// on a website). They share one life cycle: you ask for them, they move on their own, sometimes ask for your visto
// bueno and finish. The list names the four kinds; each opens its existing panel under the tabs (PanelHost).
// A common list of every encargo with its state needs the backend's encargos endpoint: until then, what is running
// shows in Hoy › En marcha.

import type { Ruta } from "../lib/rutas";
import { alPulsarEnlace } from "../lib/rutas";
import { precargarPanel } from "../paneles/registro";
import type { DefinicionPanel } from "../paneles/tipos";
import { Caja, Flash, PestanasSeccion } from "../ui";
import { ArrowRightIcon } from "../ui/iconos";
import { TIPOS_ENCARGO } from "./destinos";

type RutaEncargos = Extract<Ruta, { destino: "encargos" }>;

export function Encargos({ ruta, paneles, onIr }: { ruta: RutaEncargos; paneles: DefinicionPanel[]; onIr: (href: string) => void }) {
  const tipos = TIPOS_ENCARGO.map((t) => ({ ...t, panel: paneles.find((p) => p.id === t.id) })).filter(
    (t): t is (typeof t & { panel: DefinicionPanel }) => t.panel !== undefined,
  );
  if (ruta.tipo === null)
    return (
      <Caja as="section" aria-labelledby="encargos-tipos">
        <Caja.Cabecera nivel={2} titulo={<span id="encargos-tipos">Qué puedes encargarme</span>} />
        <Caja.Lista>
          {tipos.map((t) => {
            const Icono = t.panel.icono;
            return (
              <Caja.Fila key={t.id} className="p-0!">
                <a
                  href={t.panel.ruta}
                  data-panel={t.id}
                  onClick={alPulsarEnlace(t.panel.ruta)}
                  onPointerEnter={() => precargarPanel(t.panel)}
                  onFocus={() => precargarPanel(t.panel)}
                  className="flex min-h-11 w-full items-start gap-3 px-4 py-3 text-fg-default no-underline hover:bg-canvas-muted hover:no-underline"
                >
                  <Icono className="mt-1 shrink-0 text-fg-muted" />
                  <span className="min-w-0 flex-1">
                    <span className="block font-semibold text-fg-accent">{t.nombre}</span>
                    <span className="block text-xs text-fg-muted">{t.detalle}</span>
                  </span>
                  <ArrowRightIcon className="mt-1 shrink-0 text-fg-muted" />
                </a>
              </Caja.Fila>
            );
          })}
        </Caja.Lista>
        <Caja.Pie className="text-xs text-fg-muted">Lo que está en marcha sale también en Hoy, y lo que necesita tu visto bueno te espera allí.</Caja.Pie>
      </Caja>
    );
  const conocido = tipos.some((t) => t.id === ruta.tipo);
  return (
    <div className="flex flex-col gap-4">
      <PestanasSeccion
        aria-label="Tipos de encargo"
        pestanas={tipos.map((t) => ({
          id: t.id,
          etiqueta: t.panel.etiqueta,
          href: t.panel.ruta,
          icono: t.panel.icono,
          panel: t.id,
          actual: t.id === ruta.tipo,
          alElegir: () => onIr(t.panel.ruta),
          alPrecargar: () => precargarPanel(t.panel),
        }))}
      />
      {!conocido && <Flash variant="warning">Ese tipo de encargo no está disponible en este servidor.</Flash>}
    </div>
  );
}
