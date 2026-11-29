// «Tú»: what belongs to the person and not to a conversation. «Lo que sé de ti» puts together the data, the
// preferences and the memories (three panels, one tab each); then the connections (Gmail), the notices on this
// device, privacy and the account. «Calidad del asistente» (the review of the assistant's mistakes, a tool with
// internal names) stays folded until asked for.

import type { Ruta, SeccionTu, SubLoQueSe } from "../lib/rutas";
import { SUB_LO_QUE_SE, alPulsarEnlace, rutaAHref } from "../lib/rutas";
import { precargarPanel } from "../paneles/registro";
import type { DefinicionPanel, Insignias } from "../paneles/tipos";
import { Button, Link, PestanasSeccion } from "../ui";
import { ShieldLockIcon } from "../ui/iconos";
import { NOMBRE_LO_QUE_SE, NOMBRE_SECCION_TU, panelDeRuta } from "./destinos";

type RutaTu = Extract<Ruta, { destino: "tu" }>;

export interface TuProps {
  ruta: RutaTu;
  paneles: DefinicionPanel[];
  insignias: Insignias;
  conCuenta: boolean;
  /** «Calidad del asistente» has been unfolded. */
  calidadVisible: boolean;
  onMostrarCalidad: () => void;
  onAbrirPrivacidad: () => void;
  onIr: (href: string) => void;
}

const SECCIONES_VISIBLES: SeccionTu[] = ["lo-que-se", "conexiones", "avisos", "privacidad"];

export function Tu({ ruta, paneles, insignias, conCuenta, calidadVisible, onMostrarCalidad, onAbrirPrivacidad, onIr }: TuProps) {
  const ofrecido = (id: string | null) => id !== null && paneles.some((p) => p.id === id);
  const secciones = SECCIONES_VISIBLES.filter((s) => {
    if (s === "privacidad") return conCuenta;
    return ofrecido(panelDeRuta({ destino: "tu", seccion: s, sub: s === "lo-que-se" ? "datos" : null }));
  });
  return (
    <div className="flex flex-col gap-4">
      <PestanasSeccion
        aria-label="Secciones de Tú"
        pestanas={secciones.map((s) => {
          const href = rutaAHref({ destino: "tu", seccion: s, sub: s === "lo-que-se" ? "datos" : null });
          const panel = s === "lo-que-se" ? undefined : (panelDeRuta({ destino: "tu", seccion: s, sub: null }) ?? undefined);
          return { id: s, etiqueta: NOMBRE_SECCION_TU[s], href, panel, actual: ruta.seccion === s, alElegir: () => onIr(href) };
        })}
      />
      {ruta.seccion === "lo-que-se" && (
        <>
          <p className="m-0 text-fg-muted">Lo usan todas tus conversaciones y tus cálculos. Corrige o borra lo que no esté bien.</p>
          <PestanasSeccion
            aria-label="Lo que sé de ti"
            pestanas={SUB_LO_QUE_SE.filter((sub) => ofrecido(panelDeRuta({ destino: "tu", seccion: "lo-que-se", sub }))).map((sub: SubLoQueSe) => {
              const href = rutaAHref({ destino: "tu", seccion: "lo-que-se", sub });
              const id = panelDeRuta({ destino: "tu", seccion: "lo-que-se", sub }) ?? sub;
              const panel = paneles.find((p) => p.id === id);
              const insignia = panel?.insignia?.(insignias) ?? null;
              return {
                id: sub,
                etiqueta: NOMBRE_LO_QUE_SE[sub],
                href,
                panel: id,
                actual: ruta.sub === sub,
                contador: insignia?.valor,
                contadorEtiqueta: insignia?.etiqueta,
                alElegir: () => onIr(href),
                alPrecargar: panel ? () => precargarPanel(panel) : undefined,
              };
            })}
          />
        </>
      )}
      {ruta.seccion === "privacidad" && (
        <section aria-labelledby="tu-privacidad" className="flex flex-col items-start gap-2">
          <h2 id="tu-privacidad" className="m-0 text-base font-semibold">
            Privacidad y cuenta
          </h2>
          {conCuenta ? (
            <>
              <p className="m-0 text-fg-muted">Descarga todo lo que guardo de ti o borra tu cuenta con sus datos.</p>
              <Button leadingVisual={ShieldLockIcon} onClick={onAbrirPrivacidad}>
                Abrir privacidad y datos
              </Button>
            </>
          ) : (
            <p className="m-0 text-fg-muted">Este servidor funciona sin cuentas: lo que guardo está asociado a este navegador.</p>
          )}
        </section>
      )}
      {ruta.seccion === "calidad" && !calidadVisible && (
        <section aria-labelledby="tu-calidad" className="flex flex-col items-start gap-2">
          <h2 id="tu-calidad" className="m-0 text-base font-semibold">
            Calidad del asistente
          </h2>
          <p className="m-0 text-fg-muted">
            Una herramienta de evaluación: los errores que cometí, convertidos en casos de prueba. Usa nombres internos y datos en JSON.
          </p>
          <Button onClick={onMostrarCalidad}>Mostrar la revisión de errores</Button>
        </section>
      )}
    </div>
  );
}

/** At the foot of «Tú»: the way to the folded «Calidad del asistente». */
export function EnlaceCalidad() {
  const href = rutaAHref({ destino: "tu", seccion: "calidad", sub: null });
  return (
    <p className="m-0 mt-6 border-t border-border-muted pt-3 text-xs text-fg-muted">
      <Link href={href} onClick={alPulsarEnlace(href)} data-panel="revision">
        Calidad del asistente
      </Link>
    </p>
  );
}
