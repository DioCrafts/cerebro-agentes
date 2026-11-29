// Claim-by-claim verification: what the checker concluded about each statement of the answer, in plain language.
// Problems are open by default; a fully verified answer keeps the detail one click away.
//
// A folding Box (like a check run's details); each claim is a row with its state as a StateLabel, the sources it was
// checked against (a button that jumps to the source card, or a struck-through id when the source does not exist),
// how it was checked, and the reason when it did not pass. A claim cut from the answer keeps its row, struck
// through and labelled, so the reader sees what was removed and why.

import { clsx } from "clsx";

import type { ClaimCheck, ClaimVerdict, SourceCheck } from "../api";
import { METHOD_LABEL, VERDICT_LABEL } from "../lib/presentation";
import { Button, Flash, Label, VisuallyHidden } from "../ui";
import type { Icon } from "../ui/iconos";
import { AlertIcon, CheckCircleIcon, HistoryIcon, LinkIcon, QuestionIcon, XCircleIcon } from "../ui/iconos";
import { DetallesCaja } from "./conversacion/DetallesCaja";
import { EtiquetaEstado, type TonoEstado } from "./conversacion/EtiquetaEstado";

const VERDICT_STYLE: Record<ClaimVerdict, { icon: Icon; tono: TonoEstado }> = {
  respaldada: { icon: CheckCircleIcon, tono: "exito" },
  parcial: { icon: AlertIcon, tono: "atencion" },
  no_respaldada: { icon: XCircleIcon, tono: "peligro" },
  cita_inexistente: { icon: LinkIcon, tono: "peligro" },
  no_vigente: { icon: HistoryIcon, tono: "peligro" },
  sin_cita: { icon: AlertIcon, tono: "peligro" },
  sin_comprobar: { icon: QuestionIcon, tono: "neutro" },
};

// Turns stored before the check went claim by claim carry only text, ids, verdict and reason.
type ClaimGuardada = Omit<ClaimCheck, "sources" | "method" | "withdrawn"> &
  Partial<Pick<ClaimCheck, "sources" | "method" | "withdrawn">>;

function fuentesDe(claim: ClaimGuardada): SourceCheck[] {
  return claim.sources ?? claim.fragment_ids.map((fragment_id) => ({ fragment_id, exists: true, in_force: null, rige: null, note: "" }));
}

function FuenteComprobada({ fuente, onCite }: { fuente: SourceCheck; onCite: (fragmentId: string) => void }) {
  if (!fuente.exists) {
    // Cited but never retrieved: never offered as a link to a source.
    return (
      <span className="font-mono text-xs text-fg-danger line-through" title={fuente.note || undefined}>
        {fuente.fragment_id}
        <VisuallyHidden> (cita inexistente)</VisuallyHidden>
      </span>
    );
  }
  const noVigente = fuente.in_force === false;
  return (
    <Button
      size="small"
      variant="invisible"
      onClick={() => onCite(fuente.fragment_id)}
      aria-label={`Ver la fuente ${fuente.fragment_id}${noVigente ? " (no vigente en la fecha del caso)" : ""}`}
      className={clsx("font-mono", noVigente && "text-fg-danger")}
      leadingVisual={noVigente ? HistoryIcon : undefined}
    >
      {fuente.fragment_id}
    </Button>
  );
}

interface VerificationPanelProps {
  claims: ClaimGuardada[];
  // Warnings that are not about a specific claim (e.g. verifier unavailable).
  otherWarnings: string[];
  onCite: (fragmentId: string) => void;
}

export function VerificationPanel({ claims, otherWarnings, onCite }: VerificationPanelProps) {
  if (claims.length === 0 && otherWarnings.length === 0) return null;
  const problems = claims.filter((c) => c.verdict !== "respaldada");
  const retiradas = claims.filter((c) => c.withdrawn === true).length;
  // Problems first: that is what the reader must act on.
  const ordered = [...problems, ...claims.filter((c) => c.verdict === "respaldada")];

  return (
    <div className="mt-3 flex flex-col gap-2">
      {otherWarnings.map((warning, i) => (
        <Flash key={`w-${i}`} variant="warning">
          <span className="flex gap-2">
            <AlertIcon className="mt-0.5 shrink-0" />
            {warning}
          </span>
        </Flash>
      ))}
      {claims.length > 0 && (
        <DetallesCaja
          abierto={problems.length > 0}
          resumen="Comprobación afirmación por afirmación"
          extra={
            problems.length > 0 ? (
              <span className="flex gap-1">
                <Label variant="danger">{problems.length === 1 ? "1 a revisar" : `${problems.length} a revisar`}</Label>
                {retiradas > 0 && <Label variant="secondary">{retiradas === 1 ? "1 retirada" : `${retiradas} retiradas`}</Label>}
              </span>
            ) : undefined
          }
        >
          <ul className="m-0 list-none divide-y divide-border-muted p-0" aria-label="Afirmaciones comprobadas">
            {ordered.map((claim, i) => {
              const style = VERDICT_STYLE[claim.verdict];
              const Icono = style.icon;
              const fuentes = fuentesDe(claim);
              // Per-source notes (validity, a fabricated id next to a real one) not already said by the reason.
              const notas = fuentes.filter((f) => f.exists && f.note && !claim.reason.includes(f.note));
              return (
                <li key={i} className="flex flex-col gap-1 px-4 py-3">
                  <p className={clsx("m-0", claim.withdrawn ? "text-fg-muted line-through" : "text-fg-default")}>{claim.text}</p>
                  <p className="m-0 flex flex-wrap items-center gap-2">
                    <EtiquetaEstado tono={style.tono} visual={<Icono size={12} />}>
                      {VERDICT_LABEL[claim.verdict]}
                    </EtiquetaEstado>
                    {claim.withdrawn && <Label variant="secondary">Retirada de la respuesta</Label>}
                    {fuentes.map((fuente) => (
                      <FuenteComprobada key={fuente.fragment_id} fuente={fuente} onCite={onCite} />
                    ))}
                    {claim.method && <span className="text-xs text-fg-muted">{METHOD_LABEL[claim.method]}</span>}
                  </p>
                  {claim.reason && <p className="m-0 text-xs text-fg-muted">{claim.reason}</p>}
                  {notas.map((f) => (
                    <p key={f.fragment_id} className="m-0 text-xs text-fg-muted">
                      <span className="font-mono">{f.fragment_id}</span>: {f.note}
                    </p>
                  ))}
                </li>
              );
            })}
          </ul>
        </DetallesCaja>
      )}
    </div>
  );
}
