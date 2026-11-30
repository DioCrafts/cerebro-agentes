// «Hoy»: the first screen answers «what do I have to do?». The question box on top, then four trays: what waits for
// the user's visto bueno (attention colour), what falls due (sorted by date, with the days left in a label), what is
// running and what is new. With nothing in them, the areas with their example requests (Portada). The trays come
// from useBandeja.

import type { ReactNode } from "react";

import type { AdvisorNotification } from "../api";
import type { AccionPendiente } from "../apiModulos";
import { useConfirmar, useConfirmarAccion } from "../components/useConfirmar";
import {
  type Calculadora,
  calculoEnMarcha,
  guardarCalculo,
  quitarCalculo,
} from "../lib/enMarcha";
import { relativeTime } from "../lib/presentation";
import { Button, Caja, CounterLabel, Label, Link, useDeshacer } from "../ui";
import {
  AlertIcon,
  BellIcon,
  CalendarIcon,
  CheckCircleIcon,
  SyncIcon,
} from "../ui/iconos";
import { alPulsarEnlace, navegar } from "../lib/rutas";
import { etiquetaDias, fechaCorta, importe } from "./fechas";
import type { Bandeja } from "./useBandeja";
import { diasHasta } from "./useBandeja";

const HOY_LARGO = new Intl.DateTimeFormat("es-ES", {
  weekday: "long",
  day: "numeric",
  month: "long",
});

export interface HoyProps {
  bandeja: Bandeja;
  /** Module names by key (who proposed an action). */
  nombresModulos: Record<string, string>;
  /** The question box. */
  caja: ReactNode;
  /** What to show when every tray is empty (the areas and their examples). */
  vacio: ReactNode;
  ocupado: boolean;
  onDecidir: (id: string, confirmar: boolean) => Promise<void>;
  onMarcarLeido: (id: string) => void;
  onPreguntar: (texto: string) => void;
  onAbrirConversacion: (id: string) => void;
  /** Where «Todos los avisos» goes, or null when that sheet is not offered. */
  hrefAvisos: string | null;
  hoy?: Date;
}

function quienPropuso(
  accion: AccionPendiente,
  nombres: Record<string, string>,
): string {
  return nombres[accion.modulo] ?? accion.modulo;
}

function Cabecera({
  id,
  titulo,
  cuenta,
  detalle,
}: {
  id: string;
  titulo: string;
  cuenta: number;
  detalle?: string;
}) {
  return (
    <Caja.Cabecera
      nivel={2}
      titulo={
        <span id={id} className="flex items-center gap-2">
          {titulo}
          <CounterLabel>{cuenta}</CounterLabel>
        </span>
      }
      acciones={
        detalle ? (
          <span className="hidden text-xs text-fg-muted sm:inline">
            {detalle}
          </span>
        ) : undefined
      }
    />
  );
}

function FilaVistoBueno({
  accion,
  nombres,
  ocupado,
  onDecidir,
}: {
  accion: AccionPendiente;
  nombres: Record<string, string>;
  ocupado: boolean;
  onDecidir: HoyProps["onDecidir"];
}) {
  const confirmarAccion = useConfirmarAccion();
  const confirmar = useConfirmar();
  return (
    <Caja.Fila className="flex flex-col gap-2 sm:flex-row sm:items-start">
      <CheckCircleIcon className="mt-1 hidden shrink-0 text-fg-attention sm:block" />
      <div className="min-w-0 flex-1">
        <p className="m-0 font-semibold break-words">{accion.resumen}</p>
        <p className="m-0 mt-1 flex flex-wrap gap-x-3 text-xs text-fg-muted">
          <span>Lo propuso: {quienPropuso(accion, nombres)}</span>
          <span>{relativeTime(Date.parse(accion.created_at))}</span>
          <span>Tiene efectos fuera de la app</span>
        </p>
      </div>
      <div className="flex shrink-0 gap-2">
        <Button
          disabled={ocupado}
          onClick={() =>
            void confirmar(
              "¿Rechazar esta propuesta?",
              "No se hará. Si la quieres más adelante, pídemela en una conversación.",
              "Rechazar",
            ).then((si) => {
              if (si) return onDecidir(accion.id, false);
            })
          }
        >
          Rechazar
        </Button>
        <Button
          variant="primary"
          disabled={ocupado}
          onClick={() =>
            void confirmarAccion(accion.resumen).then((si) => {
              if (si) return onDecidir(accion.id, true);
            })
          }
        >
          Dar el visto bueno
        </Button>
      </div>
    </Caja.Fila>
  );
}

function FilaVence({
  aviso,
  hoy,
  onPreguntar,
  onMarcarLeido,
}: {
  aviso: AdvisorNotification;
  hoy: Date;
  onPreguntar: (t: string) => void;
  onMarcarLeido: (id: string) => void;
}) {
  const dias = aviso.due_date ? diasHasta(aviso.due_date, hoy) : null;
  const etiqueta = dias === null ? null : etiquetaDias(dias);
  return (
    <Caja.Fila className="flex flex-col gap-2 sm:flex-row sm:items-start">
      <CalendarIcon className="mt-1 hidden shrink-0 text-fg-muted sm:block" />
      <div className="min-w-0 flex-1">
        <p className="m-0 font-semibold break-words">{aviso.title}</p>
        <p className="m-0 mt-1 text-xs text-fg-muted">
          {aviso.due_date && <>Vence el {fechaCorta(aviso.due_date)}</>}
          {aviso.amount && <> · {importe(aviso.amount)}</>}
        </p>
      </div>
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        {etiqueta && (
          <Label variant={etiqueta.variante}>{etiqueta.texto}</Label>
        )}
        {!aviso.read_at && (
          <Button
            size="small"
            variant="invisible"
            onClick={() => onMarcarLeido(aviso.id)}
          >
            Marcar como leído
          </Button>
        )}
        <Button
          size="small"
          onClick={() =>
            onPreguntar(`¿Qué tengo que hacer con «${aviso.title}»?`)
          }
        >
          Preguntar
        </Button>
      </div>
    </Caja.Fila>
  );
}

function FilaNovedad({
  aviso,
  onMarcarLeido,
}: {
  aviso: AdvisorNotification;
  onMarcarLeido: (id: string) => void;
}) {
  const nueva = !aviso.read_at;
  return (
    <Caja.Fila className="flex flex-col gap-2 sm:flex-row sm:items-start">
      <BellIcon className="mt-1 hidden shrink-0 text-fg-muted sm:block" />
      <div className="min-w-0 flex-1">
        <p className="m-0 flex flex-wrap items-center gap-2 break-words">
          <span className={nueva ? "font-semibold" : undefined}>
            {aviso.title}
          </span>
          {nueva && <Label variant="accent">Nuevo</Label>}
        </p>
        <p className="m-0 mt-1 text-xs text-fg-muted">{aviso.body}</p>
      </div>
      {nueva && (
        <Button
          size="small"
          variant="invisible"
          className="shrink-0"
          onClick={() => onMarcarLeido(aviso.id)}
        >
          Marcar como leído
        </Button>
      )}
    </Caja.Fila>
  );
}

/** A calculation left for later: back to it, or set it aside (with «Deshacer»). */
function AccionesCalculo({
  ruta,
  calculadora,
  titulo,
}: {
  ruta: string;
  calculadora: Calculadora;
  titulo: string;
}) {
  const deshacer = useDeshacer();
  return (
    <div className="flex shrink-0 gap-2">
      <Button
        size="small"
        variant="invisible"
        onClick={() => {
          const antes = calculoEnMarcha(calculadora);
          quitarCalculo(calculadora);
          if (antes)
            deshacer({
              mensaje: `Descartado: ${titulo}`,
              deshacer: () => guardarCalculo(antes),
            });
        }}
      >
        Descartar
      </Button>
      <Button
        size="small"
        onClick={() => navegar(ruta)}
        aria-label={`Seguir: ${titulo}`}
      >
        Seguir
      </Button>
    </div>
  );
}

export function Hoy(props: HoyProps) {
  const {
    bandeja,
    nombresModulos,
    caja,
    vacio,
    ocupado,
    onDecidir,
    onMarcarLeido,
    onPreguntar,
    onAbrirConversacion,
    hrefAvisos,
  } = props;
  const hoy = props.hoy ?? new Date();
  const { vistoBueno, vencePronto, enMarcha, novedades } = bandeja;
  const nada =
    vistoBueno.length +
      vencePronto.length +
      enMarcha.length +
      novedades.length ===
    0;
  const urgentes = vencePronto.filter(
    (n) => (diasHasta(n.due_date ?? "", hoy) ?? 99) <= 7,
  ).length;

  return (
    <div className="flex flex-col gap-6">
      <header className="pt-2">
        <p className="m-0 text-fg-muted first-letter:uppercase">
          {HOY_LARGO.format(hoy)}
        </p>
        <p className="m-0 mt-1 text-fg-muted">
          {nada
            ? "No tienes nada pendiente. Pregúntame o encárgame algo."
            : vistoBueno.length > 0
              ? vistoBueno.length === 1
                ? "Una cosa espera tu visto bueno."
                : `${vistoBueno.length} cosas esperan tu visto bueno.`
              : urgentes > 0
                ? urgentes === 1
                  ? "Un plazo vence esta semana."
                  : `${urgentes} plazos vencen esta semana.`
                : "Nada espera tu visto bueno."}
        </p>
      </header>

      {caja}

      {bandeja.error && (
        <p className="m-0 flex items-center gap-2 text-fg-danger" role="alert">
          <AlertIcon />
          {bandeja.error}
        </p>
      )}

      {vistoBueno.length > 0 && (
        <Caja
          as="section"
          variante="atencion"
          aria-labelledby="hoy-visto-bueno"
        >
          <Cabecera
            id="hoy-visto-bueno"
            titulo="Necesita tu visto bueno"
            cuenta={vistoBueno.length}
            detalle="No hago nada hasta que lo apruebes"
          />
          <Caja.Lista>
            {vistoBueno.map((a) => (
              <FilaVistoBueno
                key={a.id}
                accion={a}
                nombres={nombresModulos}
                ocupado={ocupado}
                onDecidir={onDecidir}
              />
            ))}
          </Caja.Lista>
        </Caja>
      )}

      {vencePronto.length > 0 && (
        <Caja as="section" aria-labelledby="hoy-vence">
          <Cabecera
            id="hoy-vence"
            titulo="Vence pronto"
            cuenta={vencePronto.length}
            detalle="Por fecha"
          />
          <Caja.Lista>
            {vencePronto.map((n) => (
              <FilaVence
                key={n.id}
                aviso={n}
                hoy={hoy}
                onPreguntar={onPreguntar}
                onMarcarLeido={onMarcarLeido}
              />
            ))}
          </Caja.Lista>
        </Caja>
      )}

      {enMarcha.length > 0 && (
        <Caja as="section" aria-labelledby="hoy-en-marcha">
          <Cabecera
            id="hoy-en-marcha"
            titulo="En marcha"
            cuenta={enMarcha.length}
          />
          <Caja.Lista>
            {enMarcha.map((e) => (
              <Caja.Fila key={e.id} className="flex items-start gap-3">
                <SyncIcon className="mt-1 shrink-0 text-fg-muted" />
                <div className="min-w-0 flex-1">
                  <p className="m-0 font-semibold break-words">{e.titulo}</p>
                  <p className="m-0 mt-1 text-xs text-fg-muted">{e.detalle}</p>
                </div>
                {e.conversacion && (
                  <Button
                    size="small"
                    onClick={() => onAbrirConversacion(e.conversacion ?? "")}
                  >
                    Ver
                  </Button>
                )}
                {e.ruta && e.calculadora && (
                  <AccionesCalculo
                    ruta={e.ruta}
                    calculadora={e.calculadora}
                    titulo={e.titulo}
                  />
                )}
              </Caja.Fila>
            ))}
          </Caja.Lista>
        </Caja>
      )}

      {novedades.length > 0 && (
        <Caja as="section" aria-labelledby="hoy-novedades">
          <Cabecera
            id="hoy-novedades"
            titulo="Novedades"
            cuenta={novedades.length}
          />
          <Caja.Lista>
            {novedades.map((n) => (
              <FilaNovedad key={n.id} aviso={n} onMarcarLeido={onMarcarLeido} />
            ))}
          </Caja.Lista>
        </Caja>
      )}

      {hrefAvisos && !nada && (
        <p className="m-0">
          <Link
            href={hrefAvisos}
            data-panel="avisos"
            onClick={alPulsarEnlace(hrefAvisos)}
          >
            Ver todos los avisos, agrupados por área
          </Link>
        </p>
      )}

      {nada && vacio}
    </div>
  );
}
