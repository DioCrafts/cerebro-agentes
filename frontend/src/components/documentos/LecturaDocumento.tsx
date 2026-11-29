// Reading a tax document (a certificate, the tax data, a payslip; PDF, text or a photo) and putting what it says in
// the account. POST /cases/{id}/documents only proposes facts; the person ticks the ones to keep and each is saved
// with the document as its origin («certificado de retenciones, 3 nov 2026»). The document itself is not stored.
//
// Used from «Lo que sé de ti › Datos» (CaseExtras.tsx) and from the composer's paperclip (Composer.tsx).

import { useRef, useState } from "react";

import type { DocumentAnalysis } from "../../api";
import { ApiError, analyzeDocument } from "../../api";
import { factLabel, factValue, fileToBase64 } from "../../lib/presentation";
import { Button, Caja, Checkbox, Flash, FormControl, Label } from "../../ui";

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
  const inputRef = useRef<HTMLInputElement | null>(null);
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
      if (inputRef.current) inputRef.current.value = "";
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
    inputRef,
    elegir: () => inputRef.current?.click(),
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

/** The hidden file box the buttons open. */
export function EntradaDocumento({ lectura, etiqueta = "Documento a leer" }: { lectura: LecturaDocumento; etiqueta?: string }) {
  return (
    <input
      ref={lectura.inputRef}
      type="file"
      accept={TIPOS_ACEPTADOS}
      className="sr-only"
      tabIndex={-1}
      aria-label={etiqueta}
      onChange={(e) => {
        const file = e.target.files?.[0];
        if (file) lectura.leer(file);
      }}
    />
  );
}

/** What the document says, to tick and save; then how many figures went to the account. */
export function RevisionDocumento({ lectura, className }: { lectura: LecturaDocumento; className?: string }) {
  const { analisis, aceptados, estado, error, guardados } = lectura;
  if (!analisis && !error && !guardados) return null;
  return (
    <div className={className}>
      {error && (
        <Flash variant="danger" role="alert">
          {error}
        </Flash>
      )}
      {guardados && (
        <Flash variant="success" role="status" className="flex flex-wrap items-center gap-2">
          <span className="flex-1">
            {guardados.cuantos === 1 ? "1 dato guardado en tu cuenta" : `${guardados.cuantos} datos guardados en tu cuenta`}, con «{guardados.documento}» como origen.
          </span>
          <Button size="small" variant="invisible" onClick={lectura.cerrarAviso}>
            Cerrar
          </Button>
        </Flash>
      )}
      {analisis && (
        <Caja as="section" aria-label={`Lo que he leído en «${analisis.filename}»`}>
          <Caja.Cuerpo className="flex flex-wrap items-center gap-2 bg-canvas-muted">
            <strong>{analisis.tipo_documento}</strong>
            <span className="text-fg-muted">· {analisis.filename}</span>
            {analisis.lectura === "imagen" && <Label variant="attention">Leído de la imagen: revisa las cifras</Label>}
          </Caja.Cuerpo>
          {analisis.hechos_propuestos.length > 0 ? (
            <Caja.Lista aria-label="Datos encontrados en el documento">
              {analisis.hechos_propuestos.map((fact) => (
                <Caja.Fila key={fact.name}>
                  <FormControl>
                    <Checkbox checked={aceptados.has(fact.name)} onChange={(e) => lectura.alternar(fact.name, e.target.checked)} />
                    <FormControl.Label>
                      {factLabel(fact.name)}: {factValue(fact)}
                    </FormControl.Label>
                    <FormControl.Caption>«{fact.evidencia}»</FormControl.Caption>
                  </FormControl>
                </Caja.Fila>
              ))}
            </Caja.Lista>
          ) : (
            <Caja.Cuerpo className="border-t border-border-default text-sm text-fg-muted">No he encontrado en él ninguna cifra que guardar.</Caja.Cuerpo>
          )}
          {analisis.avisos.map((aviso, i) => (
            <Caja.Cuerpo key={i} className="border-t border-border-muted text-xs">
              {aviso}
            </Caja.Cuerpo>
          ))}
          <Caja.Pie className="flex flex-wrap gap-2">
            {analisis.hechos_propuestos.length > 0 && (
              <Button variant="primary" onClick={lectura.guardar} disabled={aceptados.size === 0 || estado !== "idle"} loading={estado === "guardando"}>
                {`Guardar ${aceptados.size} ${aceptados.size === 1 ? "dato" : "datos"} en tu cuenta`}
              </Button>
            )}
            <Button onClick={lectura.descartar}>Descartar</Button>
          </Caja.Pie>
        </Caja>
      )}
    </div>
  );
}
