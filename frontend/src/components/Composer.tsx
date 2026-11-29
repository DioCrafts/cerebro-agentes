// Composer: GitHub's new-comment form. A text box that grows and a footer with the hint and the primary
// button; while a turn is running the button stops it. On a computer Enter sends and Shift+Enter adds a
// line; on a touch screen or a narrow window Enter adds a line and the message goes with the button
// (lib/pantalla.ts). There the buttons are 44 px high, the size of a fingertip.
//
// The paperclip attaches a PDF or a photo (a certificate, the tax data, a payslip): it is read by the document
// reader (components/documentos/LecturaDocumento.tsx) and what it says goes to the account, with the document as its
// origin, once the person ticks what to keep. It is not sent to the conversation.

import { Suspense, lazy, useEffect, useRef, useState } from "react";

import { usePantallaTactilOEstrecha } from "../lib/pantalla";
import { Button, IconButton, Textarea } from "../ui";
import { PaperAirplaneIcon, PaperclipIcon, SquareFillIcon } from "../ui/iconos";
import { EntradaDocumento } from "./documentos/EntradaDocumento";
import { type AplicarDato, type CasoDocumento, useLecturaDocumento } from "./documentos/useLecturaDocumento";

interface ComposerProps {
  onSubmit: (text: string) => void;
  onStop: () => void;
  busy: boolean;
  // Text to start with (e.g. the question restored after the user pressed stop).
  // The parent remounts the composer (via `key`) to apply a new one.
  initialValue?: string;
  /** Called on every keystroke: the shell starts downloading the conversation's turns (Hilo) then. */
  alEscribir?: () => void;
  /** Attach a document: read it and save what it says to the account (absent: no paperclip). */
  adjuntar?: { caso: CasoDocumento; onApply: AplicarDato };
}

const MAX_HEIGHT_PX = 220;
// The review of a document (Primer's checkboxes and form controls): downloaded once a document has been read.
const RevisionDocumento = lazy(() => import("./documentos/LecturaDocumento").then((m) => ({ default: m.RevisionDocumento })));

export function Composer({ onSubmit, onStop, busy, initialValue = "", alEscribir, adjuntar }: ComposerProps) {
  const [value, setValue] = useState(initialValue);
  const lectura = useLecturaDocumento({ caso: adjuntar?.caso ?? null, onApply: adjuntar?.onApply ?? (() => Promise.resolve(false)) });
  const ref = useRef<HTMLTextAreaElement | null>(null);
  const tactil = usePantallaTactilOEstrecha();

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, MAX_HEIGHT_PX)}px`;
  }, [value]);

  useEffect(() => {
    if (!busy) ref.current?.focus();
  }, [busy]);

  function submit() {
    const trimmed = value.trim();
    if (!trimmed || busy) return;
    onSubmit(trimmed);
    setValue("");
  }

  return (
    <div className="flex flex-col gap-2">
      {adjuntar && (lectura.analisis || lectura.error || lectura.guardados) && (
        <Suspense fallback={null}>
          <RevisionDocumento lectura={lectura} className="flex max-h-[50vh] flex-col gap-2 overflow-y-auto" />
        </Suspense>
      )}
    <form
      aria-label="Nuevo mensaje"
      className="rounded-medium border border-border-default bg-canvas-default"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <div className="p-2">
        <Textarea
          ref={ref}
          id="consulta"
          block
          rows={2}
          resize="none"
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            alEscribir?.();
          }}
          onKeyDown={(e) => {
            // Ctrl/⌘+Intro always sends (a hardware keyboard on a tablet); plain Intro only on a computer.
            const atajo = e.ctrlKey || e.metaKey;
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && (!tactil || atajo)) {
              e.preventDefault();
              submit();
            }
          }}
          placeholder="Pídeme lo que necesites…"
          enterKeyHint={tactil ? "enter" : "send"}
          aria-label="Escribe tu mensaje"
          aria-describedby="composer-ayuda"
          style={{ maxHeight: MAX_HEIGHT_PX }}
        />
      </div>
      <div className="flex items-center gap-2 px-2 pb-2">
        {adjuntar && (
          <>
            <EntradaDocumento lectura={lectura} etiqueta="Documento que adjuntar" />
            <IconButton
              type="button"
              icon={PaperclipIcon}
              variant="invisible"
              aria-label={lectura.estado === "leyendo" ? "Leyendo el documento…" : "Adjuntar un PDF o una foto"}
              description="Leo tu certificado, tus datos fiscales o una nómina y guardo las cifras en tu cuenta cuando las confirmes."
              onClick={lectura.elegir}
              disabled={lectura.estado !== "idle"}
              loading={lectura.estado === "leyendo"}
              className="pointer-coarse:min-h-11 pointer-coarse:min-w-11"
            />
          </>
        )}
        <p id="composer-ayuda" className="m-0 min-w-0 flex-1 text-xs text-fg-muted">
          <span>{tactil ? "Intro añade una línea; envía con «Preguntar» o Ctrl + Intro. " : "Intro para enviar · Mayús + Intro para salto de línea · "}</span>
          Puede equivocarse: contrasta lo importante con un profesional.
        </p>
        {busy ? (
          <Button type="button" onClick={onStop} leadingVisual={SquareFillIcon} className="pointer-coarse:min-h-11">
            Detener
          </Button>
        ) : (
          <Button type="submit" variant="primary" disabled={!value.trim()} leadingVisual={PaperAirplaneIcon} className="pointer-coarse:min-h-11">
            Preguntar
          </Button>
        )}
      </div>
    </form>
    </div>
  );
}
