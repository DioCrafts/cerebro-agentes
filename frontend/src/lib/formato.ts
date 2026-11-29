// The one place where the app writes money and dates for people. No React here.
//
//   importe(1500)            → "1.500,00 €"  (always with the thousands point: es-ES leaves 4-digit
//                                              figures ungrouped unless told otherwise)
//   importe(6503, { centimos: "si-hay" })   → "6.503 €"; 6502.5 → "6.502,50 €"
//   importeUsd("0.40")       → "0,40 USD"     (council and research costs: the server only gives dollars)
//   fecha("2026-06-30")      → "30 jun 2026"
//   fechaHora(iso)           → "30 jun 2026, 9:05"
//
// Anything unreadable comes back as it came, so a bad value from the server is still visible.

const EUR = new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR", useGrouping: "always" });
// Whole euros stay whole («6.503 €»); a figure with cents keeps both decimals («6.502,57 €»).
const EUR_SIN_CEROS = new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR", useGrouping: "always", minimumFractionDigits: 0, maximumFractionDigits: 2 });
const NUMERO_2 = new Intl.NumberFormat("es-ES", { useGrouping: "always", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const FECHA = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short", year: "numeric" });
const FECHA_HORA = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });

function aNumero(valor: string | number): number | null {
  const n = typeof valor === "number" ? valor : Number(String(valor).trim());
  return Number.isFinite(n) && String(valor).trim() !== "" ? n : null;
}

/** Rounded to cents, so -0,001 is «0,00 €» and not «-0,00 €». */
function centimos(n: number): number {
  const r = Math.round(n * 100) / 100;
  return Object.is(r, -0) ? 0 : r;
}

/** An amount in euros, from a number or the decimal strings the API returns ("1082.46"). */
export function importe(valor: string | number, { centimos: modo = "siempre" }: { centimos?: "siempre" | "si-hay" } = {}): string {
  const n = aNumero(valor);
  if (n === null) return String(valor);
  const r = centimos(n);
  if (modo === "si-hay") return Number.isInteger(r) ? EUR_SIN_CEROS.format(r) : EUR.format(r);
  return EUR.format(r);
}

/**
 * A cost in US dollars, as the council and the research report it. The server gives no exchange rate,
 * so the figure stays in dollars instead of being converted with a rate made up here.
 */
export function importeUsd(valor: string | number): string {
  const n = aNumero(valor);
  return n === null ? String(valor) : `${NUMERO_2.format(centimos(n))}\u00a0USD`;
}

/** "2026-06-30" (or an ISO date-time) → "30 jun 2026". Built from the parts, so the day never shifts with the time zone. */
export function fecha(iso: string | null | undefined): string {
  if (!iso) return "";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return iso;
  return FECHA.format(new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
}

/** An instant (ISO with time) in the reader's time zone → "30 jun 2026, 9:05". */
export function fechaHora(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : FECHA_HORA.format(d);
}
