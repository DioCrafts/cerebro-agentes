// Which backend modules (GET /modulos `clave`) belong to which area of the navigation (src/lib/areas.ts), and the
// area of a notice. Plain functions, so the shell can use them without loading ModulosPanel.

import type { AdvisorNotification } from "../api";
import { moduloDeKind } from "../apiModulos";
import { AREAS } from "../lib/areas";

/** The module keys of an area. */
export function modulosDeArea(areaId: string): Set<string> {
  return new Set(AREAS.find((a) => a.id === areaId)?.modulos ?? []);
}

/** Every module key some area claims (the rest belong to «Tú › Conexiones»). */
export function modulosConArea(): Set<string> {
  return new Set(AREAS.flatMap((a) => a.modulos ?? []));
}

/** The area a notice belongs to (its module's; the advisor's own notices are fiscal), or null. */
export function areaDeAviso(aviso: Pick<AdvisorNotification, "kind">, areas: readonly string[]): string | null {
  const modulo = moduloDeKind(aviso.kind);
  if (modulo === null) return null;
  return areas.find((a) => modulosDeArea(a).has(modulo)) ?? null;
}
