// The pieces of components/useConfirmar.tsx that are drawn: the level-2 sheet («lo que sale de la app») and
// the «Deshacer» region of level 1. Mounted once, at the root (main.tsx).

import { Button, HojaLateral, RegionDeshacer } from "../ui";
import { cerrarSalida, useSalidaAbierta } from "./useConfirmar";

function HojaSalida() {
  const s = useSalidaAbierta();
  return (
    <HojaLateral
      open={Boolean(s)}
      onClose={() => cerrarSalida(false)}
      titulo={s?.titulo ?? ""}
      pie={
        <div className="flex flex-wrap justify-end gap-2">
          <Button onClick={() => cerrarSalida(false)}>Ahora no</Button>
          <Button variant="primary" onClick={() => cerrarSalida(true)}>
            {s?.boton ?? ""}
          </Button>
        </div>
      }
    >
      {s && (
        <div className="flex flex-col gap-4">
          <section aria-label="Lo que sale de la app" className="flex flex-col gap-1">
            <h3 className="m-0 text-sm font-semibold">Lo que sale de la app</h3>
            <div className="whitespace-pre-wrap break-words rounded-medium border border-border-default bg-canvas-muted p-3">{s.sale}</div>
          </section>
          <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
            <dt className="text-fg-muted">Adónde va</dt>
            <dd className="m-0">{s.destino}</dd>
            {s.propuesto && (
              <>
                <dt className="text-fg-muted">Lo propuso</dt>
                <dd className="m-0">{s.propuesto}</dd>
              </>
            )}
            <dt className="text-fg-muted">Cómo se deshace</dt>
            <dd className="m-0">{s.comoSeDeshace}</dd>
          </dl>
        </div>
      )}
    </HojaLateral>
  );
}

/** The level-2 sheet and the «Deshacer» region, once at the root of the app. */
export function Confirmaciones() {
  return (
    <>
      <HojaSalida />
      <RegionDeshacer />
    </>
  );
}
