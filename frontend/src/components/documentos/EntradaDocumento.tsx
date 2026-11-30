// The hidden file box the paperclip and «Leer un documento» open. Light on purpose: the composer draws it with the
// first screen.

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
