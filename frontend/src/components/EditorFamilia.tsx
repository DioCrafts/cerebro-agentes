// The children's detail and the spouse's figures, edited from «Lo que sé de ti» (not only from the simulator and the
// optimiser). Both are one structured fact of the account (`descendientes`, `datos_conyuge`): the server validates
// and canonicalises them, and every calculator reads the same value.

import { useState } from "react";

import type { Fact } from "../api";
import { DATOS_CONYUGE, parseStoredObject, storedNumber } from "../lib/expediente";
import { amountText, fieldProblem, parseAmount } from "../lib/formulario";
import { newId } from "../lib/id";
import { SPOUSE } from "../lib/optimizador/campos";
import { type ChildRow, childProblem, childToApi, parseChildrenFact } from "../lib/simulador/descendientes";
import { Button } from "../ui";
import { CheckIcon } from "../ui/iconos";
import { Field } from "./optimizador/piezas";
import { EditorDescendientes } from "./simulador/EditorDescendientes";

type Valor = string | null;

interface PropsEditor {
  facts: Fact[];
  guardando: boolean;
  /** The JSON text to store, or null to remove the fact. */
  onGuardar: (valor: Valor) => void;
  onCancelar: () => void;
}

function Botones({ guardando, desactivado, onCancelar }: { guardando: boolean; desactivado: boolean; onCancelar: () => void }) {
  return (
    <div className="flex gap-2">
      <Button type="submit" size="small" variant="primary" leadingVisual={CheckIcon} loading={guardando} disabled={desactivado}>
        Guardar
      </Button>
      <Button type="button" size="small" onClick={onCancelar} disabled={guardando}>
        Cancelar
      </Button>
    </div>
  );
}

/** The detail of each child: the simulator's editor, saved as the `descendientes` fact. */
export function EditorHijos({ facts, guardando, onGuardar, onCancelar, year }: PropsEditor & { year: number }) {
  const [guardado] = useState(() => parseChildrenFact(facts, newId));
  const [filas, setFilas] = useState<ChildRow[]>(guardado.rows);
  const problemas = filas.map((f) => childProblem(f, year));
  const conProblema = problemas.some((p) => p !== null);
  return (
    <form
      aria-label="Editar el detalle de tus hijos"
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (conProblema) return;
        onGuardar(filas.length > 0 ? JSON.stringify(filas.map(childToApi)) : null);
      }}
    >
      <EditorDescendientes rows={filas} problems={problemas} year={year} brokenSaved={guardado.broken} onChange={setFilas} />
      <Botones guardando={guardando} desactivado={conProblema} onCancelar={onCancelar} />
    </form>
  );
}

/** The spouse's own figures, saved whole as the `datos_conyuge` fact (figures this form does not show are kept). */
export function EditorConyuge({ facts, guardando, onGuardar, onCancelar }: PropsEditor) {
  const guardado = parseStoredObject(facts.find((f) => f.name === DATOS_CONYUGE)?.value);
  const [cajas, setCajas] = useState<Record<string, string>>(() => {
    const out: Record<string, string> = {};
    for (const def of SPOUSE) {
      const v = guardado?.[def.name];
      if (typeof v === "boolean") out[def.name] = String(v);
      else {
        const n = storedNumber(v);
        if (n !== null) out[def.name] = amountText(n);
      }
    }
    return out;
  });
  const problemas = Object.fromEntries(SPOUSE.map((d) => [d.name, fieldProblem(d.kind, cajas[d.name])]));
  const conProblema = Object.values(problemas).some(Boolean);

  function guardar() {
    const siguiente: Record<string, unknown> = { ...(guardado ?? {}) };
    for (const def of SPOUSE) {
      const raw = cajas[def.name] ?? "";
      if (def.kind === "flag") {
        if (raw === "true") siguiente[def.name] = true;
        else delete siguiente[def.name];
        continue;
      }
      const n = parseAmount(raw);
      if (n === null) delete siguiente[def.name];
      else siguiente[def.name] = n;
    }
    onGuardar(Object.keys(siguiente).length > 0 ? JSON.stringify(siguiente) : null);
  }

  return (
    <form
      aria-label="Editar las cifras de tu cónyuge"
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (!conProblema) guardar();
      }}
    >
      <p className="m-0 text-sm text-fg-muted">
        Sus cifras por separado, para comparar la declaración conjunta con las individuales. Deja vacía la que no sepas: no cuenta como cero.
      </p>
      <div className="grid gap-4 sm:grid-cols-2">
        {SPOUSE.map((def) => (
          <Field
            key={def.name}
            id={`tu-conyuge-${def.name}`}
            def={def}
            value={cajas[def.name] ?? ""}
            onChange={(raw) => setCajas((c) => ({ ...c, [def.name]: raw }))}
            problem={problemas[def.name]}
          />
        ))}
      </div>
      <Botones guardando={guardando} desactivado={conProblema} onCancelar={onCancelar} />
    </form>
  );
}
