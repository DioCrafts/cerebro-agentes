// The live region with the «Deshacer» buttons of ui/deshacer.ts.

import { Button } from "@primer/react";
import { clsx } from "clsx";
import { useEffect, useId, useSyncExternalStore } from "react";

import { deshacer, estadoDeshacer, registrarRegion, suscribirDeshacer } from "./deshacer";
import estilos from "./Deshacer.module.css";

/** The live region with the «Deshacer» buttons. `activa`: on screen (a closed sheet passes false). */
export function RegionDeshacer({ activa = true, className }: { activa?: boolean; className?: string }) {
  const id = useId();
  const actual = useSyncExternalStore(suscribirDeshacer, estadoDeshacer, estadoDeshacer);
  useEffect(() => (activa ? registrarRegion(id) : undefined), [activa, id]);
  const mia = activa && actual.regiones.at(-1) === id;
  // The region is always in the DOM (a live region added together with its text is often not read).
  return (
    <div role="status" aria-live="polite" className={clsx(estilos.region, className)} data-vacia={!mia || (actual.entradas.length === 0 && !actual.anuncio) || undefined}>
      {mia &&
        actual.entradas.map((e) => (
          <div key={e.id} className={estilos.aviso}>
            <span className={estilos.mensaje}>{e.mensaje}</span>
            <Button size="small" variant="invisible" className={estilos.boton} aria-label={`Deshacer: ${e.mensaje}`} onClick={() => deshacer(e.id)}>
              Deshacer
            </Button>
          </div>
        ))}
      {mia && actual.anuncio && <div className={estilos.aviso}>{actual.anuncio}</div>}
    </div>
  );
}

