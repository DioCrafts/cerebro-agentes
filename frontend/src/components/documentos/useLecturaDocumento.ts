// Reading a tax document (a certificate, the tax data, a payslip; PDF, text or a photo) and putting what it says in
// the account. POST /cases/{id}/documents only proposes facts; the person ticks the ones to keep and each is saved
// with the document as its origin («certificado de retenciones, 3 nov 2026»). The document itself is not stored.
//
// Used from «Lo que sé de ti › Datos» (CaseExtras.tsx) and from the composer's paperclip (Composer.tsx); the
// pieces on screen are in LecturaDocumento.tsx.

import { useRef, useState } from "react";

import type { DocumentAnalysis } from "../../api";
import { ApiError, analyzeDocument } from "../../api";
import { fileToBase64 } from "../../lib/presentation";

/** Persist one accepted fact in `caseId`; `origen` is the document's type. Resolves true when saved. */
export type AplicarDato = (factName: string, value: string | number | boolean, origen: string, caseId: string) => Promise<boolean>;

/** The case to read into: a fixed one, or a function that opens it when there is none yet. */
export type CasoDocumento = string | null | (() => Promise<string | null>);

export const TIPOS_ACEPTADOS = ".pdf,.txt,.csv,.png,.jpg,.jpeg,.webp,.heic,application/pdf,text/plain,image/png,image/jpeg,image/webp,image/heic";
const MAXIMO_BYTES = 10 * 1024 * 1024;

function mensaje(err: unknown, fallback: string): string {
  return err instanceof ApiError && err.message ? err.message : fallback;
}

export function useLecturaDocumento({ caso, onApply }: { caso: CasoDocumento; onApply: AplicarDato }) {
  const [estado, setEstado] = useState<"idle" | "leyendo" | "guardando">("idle");
  const [error, setError] = useState<string | null>(null);
  const [analisis, setAnalisis] = useState<DocumentAnalysis | null>(null);
  const [aceptados, setAceptados] = useState<Set<string>>(new Set());
  const [guardados, setGuardados] = useState<{ cuantos: number; documento: string } | null>(null);
  // A callback ref (state, not a ref object): the file box is read in event handlers only.
  const [entrada, setEntrada] = useState<HTMLInputElement | null>(null);
  const casoLeido = useRef<string | null>(null);

  async function leer(file: File) {
    setEstado("leyendo");
    setError(null);
    setAnalisis(null);
    setGuardados(null);
    try {
      if (file.size > MAXIMO_BYTES) throw new ApiError("El documento supera el tamaño máximo de 10 MB.");
      const caseId = typeof caso === "function" ? await caso() : caso;
      if (!caseId) throw new ApiError("No he podido abrir tu cuenta para guardar lo que diga el documento.");
      casoLeido.current = caseId;
      const contentBase64 = await fileToBase64(file);
      const result = await analyzeDocument({ caseId, filename: file.name, contentBase64 });
      setAnalisis(result);
      setAceptados(new Set(result.hechos_propuestos.map((f) => f.name)));
    } catch (err) {
      setError(mensaje(err, "No se pudo leer el documento."));
    } finally {
      setEstado("idle");
      if (entrada) entrada.value = "";
    }
  }

  async function guardar() {
    const caseId = casoLeido.current;
    if (!analisis || !caseId) return;
    setEstado("guardando");
    let cuantos = 0;
    try {
      for (const fact of analisis.hechos_propuestos) {
        if (!aceptados.has(fact.name)) continue;
        if (!(await onApply(fact.name, fact.value, analisis.tipo_documento, caseId))) {
          setError("No se pudo guardar todo en tu cuenta. Lo que falta sigue marcado: vuelve a intentarlo.");
          return;
        }
        cuantos += 1;
        setAceptados((prev) => {
          const next = new Set(prev);
          next.delete(fact.name);
          return next;
        });
      }
      setGuardados({ cuantos, documento: analisis.tipo_documento });
      setAnalisis(null);
    } finally {
      setEstado("idle");
    }
  }

  return {
    estado,
    error,
    analisis,
    aceptados,
    guardados,
    refEntrada: setEntrada,
    elegir: () => entrada?.click(),
    leer: (file: File) => void leer(file),
    guardar: () => void guardar(),
    descartar: () => {
      setAnalisis(null);
      setError(null);
    },
    alternar: (name: string, si: boolean) =>
      setAceptados((prev) => {
        const next = new Set(prev);
        if (si) next.add(name);
        else next.delete(name);
        return next;
      }),
    cerrarAviso: () => setGuardados(null),
  };
}

export type LecturaDocumento = ReturnType<typeof useLecturaDocumento>;
