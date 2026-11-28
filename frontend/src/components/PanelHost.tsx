// Mounts the registry's panels (src/paneles/registro.ts) on demand, each in the frame its definition asks for:
//
//   presentacion "pagina"  → in the main column under its tab (PaginaPanel), instead of the conversation;
//   presentacion "dialogo" → a side sheet over the conversation (Dialogo).
//
// The shell renders two hosts: `zona="pagina"` inside the main column and `zona="superpuesto"` at the root.
//
// A panel's code is downloaded the first time it opens (React.lazy: one chunk per panel). Once opened it
// stays mounted while closed, so what the user typed in it survives closing and reopening. Focus: sheets
// trap it themselves (Dialogo); pages take it when they open (PaginaPanel).

import type {
  ComponentType,
  ErrorInfo,
  LazyExoticComponent,
  ReactNode,
} from "react";
import {
  Component,
  Suspense,
  createElement,
  lazy,
  useEffect,
  useState,
} from "react";

import type {
  ContextoPanel,
  DefinicionPanel,
  PropsPanel,
} from "../paneles/tipos";
import {
  Button,
  CargandoTexto,
  Dialogo,
  Flash,
  NivelTitulo,
  PaginaPanel,
} from "../ui";

const perezosos = new Map<
  string,
  LazyExoticComponent<ComponentType<PropsPanel>>
>();

function componenteDe(
  panel: DefinicionPanel,
): LazyExoticComponent<ComponentType<PropsPanel>> {
  let componente = perezosos.get(panel.id);
  if (!componente) {
    componente = lazy(panel.cargar);
    perezosos.set(panel.id, componente);
  }
  return componente;
}

const MENSAJE_FALLO =
  "No se ha podido cargar esta parte de la aplicación. Comprueba tu conexión y vuelve a intentarlo; si acabas de recibir una versión nueva, recarga la página.";

function AvisoFallo() {
  return (
    <Flash variant="danger">
      <p className="mb-3">{MENSAJE_FALLO}</p>
      <Button onClick={() => window.location.reload()}>Recargar</Button>
    </Flash>
  );
}

/** A panel whose code cannot be downloaded (offline before it was ever opened, or a new deploy). */
class FalloDeCarga extends Component<{ children: ReactNode }, { fallo: boolean }> {
  state = { fallo: false };

  static getDerivedStateFromError() {
    return { fallo: true };
  }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    console.error("panel failed to load", error, info.componentStack);
  }

  render() {
    return this.state.fallo ? <AvisoFallo /> : this.props.children;
  }
}

interface RanuraProps {
  panel: DefinicionPanel;
  open: boolean;
  ctx: ContextoPanel;
  onClose: () => void;
}

// Set once the shell has painted for the first time (see useTrasElPrimerPintado).
let shellPintado = false;

/**
 * False until the frame after the first paint of the shell. A panel open on load (`/?panel=<id>`) only asks
 * for its chunk then: the header, the tabs and the conversation (or the panel's own header) paint first,
 * without waiting for the panel's code and what it imports (about 100 KiB with gzip for most panels). On a
 * phone, Lighthouse counted those downloads before the first content and put the LCP at about 4 s.
 */
function useTrasElPrimerPintado(): boolean {
  const [listo, setListo] = useState(shellPintado);
  useEffect(() => {
    if (listo) return;
    let espera: ReturnType<typeof setTimeout> | undefined;
    const fotograma = requestAnimationFrame(() => {
      espera = setTimeout(() => {
        shellPintado = true;
        setListo(true);
      });
    });
    return () => {
      cancelAnimationFrame(fotograma);
      clearTimeout(espera);
    };
  }, [listo]);
  return listo;
}

function Contenido({ panel, open, ctx, onClose }: RanuraProps) {
  const listo = useTrasElPrimerPintado();
  if (!listo) return cargando(panel);
  // The lazy component is cached per panel id (componenteDe), so it is the same on every render.
  const props: PropsPanel = { ctx, open, onClose };
  return createElement(componenteDe(panel), props);
}

// `data-cargando-codigo`: the panel's code is still downloading (the measurement harness waits for it).
const cargando = (panel: DefinicionPanel) => (
  <div data-cargando-codigo>
    <CargandoTexto lineas={4} etiqueta={`Cargando ${panel.etiqueta}…`} />
  </div>
);

function RanuraPagina(props: RanuraProps) {
  const { panel, open } = props;
  return (
    <div hidden={!open} data-ranura={panel.id}>
      <PaginaPanel
        titulo={panel.titulo}
        descripcion={panel.descripcion}
        icono={panel.icono}
        activa={open}
      >
        <NivelTitulo nivel={2}>
          <FalloDeCarga>
            <Suspense fallback={cargando(panel)}>
              <Contenido {...props} />
            </Suspense>
          </FalloDeCarga>
        </NivelTitulo>
      </PaginaPanel>
    </div>
  );
}

function RanuraDialogo(props: RanuraProps) {
  const { panel, open, onClose } = props;
  return (
    <Dialogo
      open={open}
      onClose={onClose}
      titulo={panel.titulo}
      subtitulo={panel.descripcion}
      icono={panel.icono}
      ancho={panel.ancho}
    >
      <div data-ranura={panel.id}>
        <FalloDeCarga>
          <Suspense fallback={cargando(panel)}>
            <Contenido {...props} />
          </Suspense>
        </FalloDeCarga>
      </div>
    </Dialogo>
  );
}

interface PanelHostProps {
  /** The panels offered right now (one that stops being offered is unmounted). */
  paneles: DefinicionPanel[];
  abierto: string | null;
  ctx: ContextoPanel;
  onClose: () => void;
  /** "pagina": the page panels, in the main column; "superpuesto": the side sheets, at the root. */
  zona: "pagina" | "superpuesto";
}

function enZona(panel: DefinicionPanel, zona: PanelHostProps["zona"]): boolean {
  return zona === "pagina"
    ? panel.presentacion === "pagina"
    : panel.presentacion !== "pagina";
}

export function PanelHost({
  paneles,
  abierto,
  ctx,
  onClose,
  zona,
}: PanelHostProps) {
  // The panels of this zone opened at least once (in order of first opening).
  const [montados, setMontados] = useState<string[]>([]);
  const deLaZona = paneles.filter((p) => enZona(p, zona));
  if (
    abierto !== null &&
    !montados.includes(abierto) &&
    deLaZona.some((p) => p.id === abierto)
  ) {
    setMontados([...montados, abierto]);
  }
  return (
    <>
      {montados.map((id) => {
        const panel = deLaZona.find((p) => p.id === id);
        if (!panel) return null;
        const props = { panel, open: abierto === id, ctx, onClose };
        if (panel.presentacion === "pagina")
          return <RanuraPagina key={id} {...props} />;
        return <RanuraDialogo key={id} {...props} />;
      })}
    </>
  );
}
