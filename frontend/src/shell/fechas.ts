// Dates and amounts as Hoy shows them: «14 dic 2026», the days left in a label and «1.500,00 €».

const FECHA = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short", year: "numeric" });

/** «14 dic 2026» from an ISO date, or the text as it came. */
export function fechaCorta(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return iso;
  return FECHA.format(new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]))).replace(".", "");
}

/** The days left, as a label: «Vence hoy», «Mañana», «15 días», «Venció hace 3 días». */
export function etiquetaDias(dias: number): { texto: string; variante: "danger" | "attention" | "secondary" } {
  if (dias < 0) return { texto: dias === -1 ? "Venció ayer" : `Venció hace ${-dias} días`, variante: "danger" };
  if (dias === 0) return { texto: "Vence hoy", variante: "danger" };
  if (dias === 1) return { texto: "Mañana", variante: "attention" };
  return { texto: `${dias} días`, variante: dias <= 7 ? "attention" : "secondary" };
}


const EUROS = new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR", useGrouping: "always" });

/** «1.500,00 €» from an amount the API sends as text («1500.00»); anything else as it came. */
export function importe(texto: string): string {
  const n = Number(texto);
  return texto.trim() !== "" && Number.isFinite(n) ? EUROS.format(n) : texto;
}
