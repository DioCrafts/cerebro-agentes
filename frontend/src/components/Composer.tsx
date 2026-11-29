// Composer: GitHub's new-comment form. A text box that grows and a footer with the hint and the primary
// button; while a turn is running the button stops it. On a computer Enter sends and Shift+Enter adds a
// line; on a touch screen or a narrow window Enter adds a line and the message goes with the button
// (lib/pantalla.ts). There the buttons are 44 px high, the size of a fingertip.

import { useEffect, useRef, useState } from "react";

import { usePantallaTactilOEstrecha } from "../lib/pantalla";
import { Button, Textarea } from "../ui";
import { PaperAirplaneIcon, SquareFillIcon } from "../ui/iconos";

interface ComposerProps {
  onSubmit: (text: string) => void;
  onStop: () => void;
  busy: boolean;
  // Text to start with (e.g. the question restored after the user pressed stop).
  // The parent remounts the composer (via `key`) to apply a new one.
  initialValue?: string;
  /** Called on every keystroke: the shell starts downloading the conversation's turns (Hilo) then. */
  alEscribir?: () => void;
}

const MAX_HEIGHT_PX = 220;

export function Composer({ onSubmit, onStop, busy, initialValue = "", alEscribir }: ComposerProps) {
  const [value, setValue] = useState(initialValue);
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
  );
}
