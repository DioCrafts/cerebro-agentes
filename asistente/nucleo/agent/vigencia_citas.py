"""Whether a cited source applied on the date of the case.

Two sources of truth, both already stamped on each :class:`~asistente.nucleo.agent.evidence.Fragment` when it was
registered, so the check costs nothing:

* **the law's versions** (``Fragment.rige``): an article indexed by BOE blocks carries since when its text applies
  and, if it no longer does, until when. The rule is the index's own (``Version.vigente_en``, the searcher's
  ``filters.vigente_en``): a text applies on ``fecha`` when ``vigente_desde <= fecha < vigente_hasta``;
* **the doctrine graph** (``Fragment.vigencia``, the same status ``consultar_vigencia`` reports): a ruling or a DGT
  answer marked *superada* is no longer good law. Citing it is still right when the claim is precisely that it was
  superseded, or history next to the ruling that replaced it, so a claim that talks about a change of criterion,
  or one in an answer that also cites current doctrine, is left to the judge.

The date of the case is the case's tax year (judged on its last day, the accrual date of the annual taxes) when
there is a case. Without one, every year the question names and today are all plausible: a text passes if it
applied on any of them, so the check never rejects a claim about «lo que pagué en 2019» for citing the 2019 text.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
import re

from asistente.nucleo.agent.evidence import Fragment

_ANIO = re.compile(r"(?<!\d)(19[89]\d|20\d\d)(?!\d)")
# A claim that is about a change of criterion may cite the superseded ruling on purpose.
_HABLA_DE_CAMBIO = re.compile(
    r"superad|dej[oó] de|cambi[oó] de criterio|criterio anterior|antiguo criterio|rectific|ya no|abandon|revoc|anul",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Vigencia:
    """``vigente``: True (applied on the case date), False (did not) or None (no information); ``motivo`` says why
    in words a reader understands."""

    vigente: bool | None
    motivo: str = ""


def fecha_iso(valor: str) -> str | None:
    """«2022» → «2022-12-31» (a tax year is judged on its last day); «2022-06-30» as it is; None if malformed."""
    valor = valor.strip()
    if len(valor) == 4 and valor.isdigit():
        return f"{valor}-12-31"
    try:
        return datetime.strptime(valor[:10], "%Y-%m-%d").date().isoformat()
    except ValueError:
        return None


def fechas_del_caso(fecha_caso: str | None, pregunta: str, *, hoy: date | None = None) -> tuple[str, ...]:
    """The dates a cited text must have applied on (ISO, ascending; at least one)."""
    if fecha_caso:
        fecha = fecha_iso(fecha_caso)
        if fecha is not None:
            return (fecha,)
    hoy_iso = (hoy or date.today()).isoformat()
    fechas = {f"{anio}-12-31" for anio in _ANIO.findall(pregunta)}
    fechas.add(hoy_iso)
    return tuple(sorted(f if f <= hoy_iso else hoy_iso for f in fechas))


def _humana(fecha: str) -> str:
    try:
        return datetime.strptime(fecha, "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return fecha


def _lista(fechas: Sequence[str]) -> str:
    return ", ".join(_humana(f) for f in fechas)


def vigencia_de(
    fragmento: Fragment, fechas: Sequence[str], afirmacion: str = "", *, cita_doctrina_posterior: bool = False
) -> Vigencia:
    """Whether ``fragmento`` applied on any of ``fechas``, from what its registration stamped on it.

    ``cita_doctrina_posterior``: the answer also cites doctrine that is still good law, so a superseded ruling may be
    there as history next to the one that replaced it (the same rule the answer-level doctrine check applies)."""
    if fragmento.rige:
        desde, _, hasta = fragmento.rige.partition("→")
        hasta = hasta or None
        if any(desde <= f and (hasta is None or f < hasta) for f in fechas):
            return Vigencia(True)
        if hasta is not None and all(f >= hasta for f in fechas):
            return Vigencia(
                False,
                f"El texto citado ({fragmento.section or fragmento.title}) rigió del {_humana(desde)} al "
                f"{_humana(hasta)}; en la fecha del caso ({_lista(fechas)}) ya no estaba en vigor.",
            )
        if all(f < desde for f in fechas):
            return Vigencia(
                False,
                f"El texto citado ({fragmento.section or fragmento.title}) rige desde el {_humana(desde)}; en la "
                f"fecha del caso ({_lista(fechas)}) todavía no estaba en vigor.",
            )
        return Vigencia(
            False,
            f"El texto citado ({fragmento.section or fragmento.title}) rigió del {_humana(desde)} al "
            f"{_humana(hasta or desde)} y no se aplicaba en la fecha del caso ({_lista(fechas)}).",
        )
    if fragmento.vigencia == "superada":
        if _HABLA_DE_CAMBIO.search(afirmacion):
            return Vigencia(None, "La resolución citada consta como superada; la afirmación habla de ese cambio.")
        if cita_doctrina_posterior:
            return Vigencia(
                None, "La resolución citada consta como superada; la respuesta cita también doctrina posterior."
            )
        resumen = f" {fragmento.vigencia_resumen}" if fragmento.vigencia_resumen else ""
        return Vigencia(False, f"La resolución citada consta como superada por doctrina posterior.{resumen}")
    if fragmento.vigencia in ("discutida", "matizada"):
        resumen = f" {fragmento.vigencia_resumen}" if fragmento.vigencia_resumen else ""
        return Vigencia(None, f"El criterio de la resolución citada consta como {fragmento.vigencia}.{resumen}")
    if fragmento.vigencia == "vigente":
        return Vigencia(True)
    return Vigencia(None)
