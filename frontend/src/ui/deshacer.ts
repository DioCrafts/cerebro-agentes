// «Deshacer»: the first of the three confirmation levels (components/useConfirmar.tsx). What can be undone
// inside the app happens at once, with no question, and a «Deshacer» button stays for 10 seconds.
//
// Two kinds of operation:
//   { mensaje, aplicar, alDeshacer? } — deferred: `aplicar` runs when the 10 s are up, unless the person
//                                       pressed «Deshacer» (then `alDeshacer` puts the screen back). For
//                                       what the server cannot take back (rejecting a proposal, a step
//                                       marked done).
//   { mensaje, deshacer }             — already done: «Deshacer» runs `deshacer` (restore a deleted figure).
//
// The store is a module, not a context, so an operation survives its panel closing. Leaving the page
// (pagehide) runs every deferred operation at once. <RegionDeshacer> (RegionDeshacer.tsx) shows the buttons inside a live region
// (role="status"): a screen reader hears «Rechazada. Deshacer» and then «Deshecho». The app mounts one at
// the root and HojaLateral one inside each open sheet; only the newest region on screen shows the buttons,
// so they stay inside a sheet's focus trap.


export const DURACION_DESHACER_MS = 10_000;
const DURACION_ANUNCIO_MS = 4_000;

export type OperacionDeshacer =
  | { mensaje: string; aplicar: () => unknown; alDeshacer?: () => void }
  | { mensaje: string; deshacer: () => unknown };

interface Entrada {
  id: number;
  mensaje: string;
  op: OperacionDeshacer;
  temporizador: ReturnType<typeof setTimeout>;
}

export interface EstadoDeshacer {
  entradas: readonly Pick<Entrada, "id" | "mensaje">[];
  anuncio: string;
  regiones: readonly string[];
}

let entradas: Entrada[] = [];
let estado: EstadoDeshacer = { entradas: [], anuncio: "", regiones: [] };
let temporizadorAnuncio: ReturnType<typeof setTimeout> | null = null;
let siguienteId = 1;
const oyentes = new Set<() => void>();

function publicar(cambios: Partial<EstadoDeshacer>) {
  estado = { ...estado, ...cambios };
  for (const oyente of oyentes) oyente();
}

function publicarEntradas() {
  publicar({ entradas: entradas.map(({ id, mensaje }) => ({ id, mensaje })) });
}

function anunciar(texto: string) {
  if (temporizadorAnuncio) clearTimeout(temporizadorAnuncio);
  publicar({ anuncio: texto });
  temporizadorAnuncio = setTimeout(() => publicar({ anuncio: "" }), DURACION_ANUNCIO_MS);
}

function quitar(id: number): Entrada | undefined {
  const entrada = entradas.find((e) => e.id === id);
  if (!entrada) return undefined;
  clearTimeout(entrada.temporizador);
  entradas = entradas.filter((e) => e.id !== id);
  publicarEntradas();
  return entrada;
}

/** Errors are the caller's to show (each panel has its own); here they must not go unhandled. */
function ejecutar(funcion: () => unknown): Promise<void> {
  return Promise.resolve()
    .then(funcion)
    .then(
      () => undefined,
      () => undefined,
    );
}

function aplicar(entrada: Entrada) {
  if ("aplicar" in entrada.op) void ejecutar(entrada.op.aplicar);
}

/** Do `op` (or schedule it) and offer «Deshacer» for 10 seconds. */
export function hacerConDeshacer(op: OperacionDeshacer): void {
  const id = siguienteId++;
  const temporizador = setTimeout(() => {
    const entrada = quitar(id);
    if (entrada) aplicar(entrada);
  }, DURACION_DESHACER_MS);
  entradas = [...entradas, { id, mensaje: op.mensaje, op, temporizador }];
  publicarEntradas();
}

/** «Deshacer» on one operation. */
export function deshacer(id: number): void {
  const entrada = quitar(id);
  if (!entrada) return;
  const { op } = entrada;
  if ("aplicar" in op) {
    op.alDeshacer?.();
    anunciar(`Deshecho: ${op.mensaje}`);
    return;
  }
  Promise.resolve()
    .then(op.deshacer)
    .then(
      () => anunciar(`Deshecho: ${op.mensaje}`),
      () => anunciar("No se ha podido deshacer. Revisa el dato a mano."),
    );
}

/** Run every deferred operation now (leaving the page; tests). */
export function vaciarDeshacer(): void {
  const todas = entradas;
  entradas = [];
  for (const e of todas) clearTimeout(e.temporizador);
  publicarEntradas();
  for (const e of todas) aplicar(e);
}

/** Forget everything without running it (tests). */
export function olvidarDeshacer(): void {
  for (const e of entradas) clearTimeout(e.temporizador);
  entradas = [];
  if (temporizadorAnuncio) clearTimeout(temporizadorAnuncio);
  estado = { entradas: [], anuncio: "", regiones: estado.regiones };
  for (const oyente of oyentes) oyente();
}

if (typeof window !== "undefined") window.addEventListener("pagehide", vaciarDeshacer);

/** The state the regions draw (ui/RegionDeshacer.tsx). */
export function estadoDeshacer(): EstadoDeshacer {
  return estado;
}

/** A region on screen says it is there; the newest one shows the buttons. Returns how to leave. */
export function registrarRegion(id: string): () => void {
  publicar({ regiones: [...estado.regiones, id] });
  return () => publicar({ regiones: estado.regiones.filter((r) => r !== id) });
}

export function suscribirDeshacer(oyente: () => void) {
  oyentes.add(oyente);
  return () => {
    oyentes.delete(oyente);
  };
}

/** The function that does an operation with «Deshacer». A hook so components read like the other levels. */
export function useDeshacer(): (op: OperacionDeshacer) => void {
  return hacerConDeshacer;
}

