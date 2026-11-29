// The pieces of reading a document on screen: the hidden file box and the review of what it says, to tick and
// save to the account (the state is in useLecturaDocumento.ts).

import { factLabel, factValue } from "../../lib/presentation";
import { Button, Caja, Checkbox, Flash, FormControl, Label } from "../../ui";
import { type LecturaDocumento, TIPOS_ACEPTADOS } from "./useLecturaDocumento";

/** The hidden file box the buttons open. */
export function EntradaDocumento({ lectura, etiqueta = "Documento a leer" }: { lectura: LecturaDocumento; etiqueta?: string }) {
  const { refEntrada, leer } = lectura;
  return (
    <input
      ref={refEntrada}
      type="file"
      accept={TIPOS_ACEPTADOS}
      className="sr-only"
      tabIndex={-1}
      aria-label={etiqueta}
      onChange={(e) => {
        const file = e.target.files?.[0];
        if (file) leer(file);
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
