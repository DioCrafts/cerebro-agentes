// Two blocks of «Tu expediente» that talk to the server on their own:
// upcoming deadlines, and "read my document" with confirm-before-save.

import { useEffect, useState } from "react";

import type { Deadline } from "../api";
import { ApiError, getCalendar } from "../api";
import { formatDate } from "../lib/presentation";
import { AvisoError, Button, Caja, CargandoLista, CounterLabel, Details, Label } from "../ui";
import { EntradaDocumento } from "./documentos/EntradaDocumento";
import { RevisionDocumento } from "./documentos/LecturaDocumento";
import { type AplicarDato, useLecturaDocumento } from "./documentos/useLecturaDocumento";
import { CalendarIcon, UploadIcon } from "../ui/iconos";

function message(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message : fallback;
}

function cuando(dias: number): string {
  return dias === 0 ? "hoy" : dias === 1 ? "mañana" : `en ${dias} días`;
}

export function DeadlinesSection({ caseId, refreshKey }: { caseId: string | null; refreshKey: string }) {
  const [state, setState] = useState<{ key: string; items: Deadline[]; aviso: string; error: string | null } | null>(null);
  // Bumped by «Reintentar».
  const [intento, setIntento] = useState(0);

  useEffect(() => {
    if (!caseId) return;
    const controller = new AbortController();
    const key = `${caseId}|${refreshKey}`;
    getCalendar({ caseId, dias: 270, signal: controller.signal }).then(
      (calendar) => setState({ key, items: calendar.vencimientos, aviso: calendar.aviso, error: null }),
      (err: unknown) => {
        if (!controller.signal.aborted) setState({ key, items: [], aviso: "", error: message(err, "") });
      },
    );
    return () => controller.abort();
  }, [caseId, refreshKey, intento]);

  if (!caseId) return null;
  return (
    <Caja as="section" aria-label="Próximos plazos">
      <Caja.Cabecera
        titulo={
          <span className="inline-flex items-center gap-2">
            <CalendarIcon />
            Próximos plazos
          </span>
        }
        acciones={state && state.error === null ? <CounterLabel>{state.items.length}</CounterLabel> : undefined}
      />
      {!state && (
        <Caja.Cuerpo>
          <CargandoLista filas={2} etiqueta="Cargando los plazos" />
        </Caja.Cuerpo>
      )}
      {state?.error != null && (
        <Caja.Cuerpo>
          <AvisoError
            frase="No he podido cargar tus próximos plazos."
            detalle={state.error}
            onReintentar={() => {
              setState(null);
              setIntento((n) => n + 1);
            }}
          />
        </Caja.Cuerpo>
      )}
      {state && state.error === null && state.items.length === 0 && <Caja.Cuerpo className="text-fg-muted">No hay plazos en los próximos nueve meses.</Caja.Cuerpo>}
      {state && state.error === null && state.items.length > 0 && (
        <Caja.Lista>
          {state.items.map((d) => {
            const urgent = d.dias_restantes <= 30;
            return (
              <Caja.Fila key={d.id} className="flex flex-col gap-1">
                <p className="m-0 flex flex-wrap items-center gap-2">
                  <span className="font-semibold">{formatDate(d.fecha)}</span>
                  <Label variant={urgent ? "danger" : "secondary"}>{cuando(d.dias_restantes)}</Label>
                </p>
                <p className="m-0">
                  {d.titulo} · {d.periodo}
                  {d.modelo ? ` · modelo ${d.modelo}` : ""}
                </p>
                <Details>
                  <summary className="cursor-pointer text-xs text-fg-muted">Detalle</summary>
                  <p className="m-0 mt-1 text-xs">{d.detalle}</p>
                  <p className="m-0 mt-1 text-xs text-fg-muted">
                    {d.referencia}
                    {!d.verificado && " · fecha habitual, pendiente de confirmar con la orden del año"}
                  </p>
                  {d.nota && <p className="m-0 mt-1 text-xs text-fg-muted">{d.nota}</p>}
                </Details>
              </Caja.Fila>
            );
          })}
        </Caja.Lista>
      )}
      {state && state.error === null && (
        <Caja.Pie className="text-xs text-fg-muted">Solo aparecen las obligaciones que constan en tus datos. No se tienen en cuenta los festivos.</Caja.Pie>
      )}
    </Caja>
  );
}

interface DocumentSectionProps {
  caseId: string | null;
  disabled: boolean;
  // Persist one accepted fact, with the document's type as its origin. Resolves true when saved.
  onApply: (factName: string, value: string | number | boolean, origen: string) => Promise<boolean>;
}

export function DocumentSection({ caseId, disabled, onApply }: DocumentSectionProps) {
  const aplicar: AplicarDato = (nombre, valor, origen) => onApply(nombre, valor, origen);
  const lectura = useLecturaDocumento({ caso: caseId, onApply: aplicar });
  return (
    <Caja as="section" aria-label="Tus documentos">
      <Caja.Cabecera titulo="Tus documentos" />
      <Caja.Cuerpo className="flex flex-col gap-3">
        <p className="m-0 text-fg-muted">
          {caseId
            ? "Extraigo las cifras y te las enseño para que las confirmes antes de guardarlas. El documento no se almacena; su contenido se envía al modelo de lenguaje para leerlo. También leo escaneados y fotos. Puedes adjuntarlo también desde la caja de texto."
            : "Haz primero una consulta para abrir tu cuenta."}
        </p>
        <EntradaDocumento lectura={lectura} />
        <div>
          <Button leadingVisual={UploadIcon} onClick={lectura.elegir} disabled={!caseId || disabled || lectura.estado !== "idle"} loading={lectura.estado === "leyendo"}>
            {lectura.estado === "leyendo" ? "Leyendo el documento…" : "Leer un documento (PDF o foto)"}
          </Button>
        </div>
      </Caja.Cuerpo>
      <RevisionDocumento lectura={lectura} className="flex flex-col gap-3 border-t border-border-default p-3" />
    </Caja>
  );
}
