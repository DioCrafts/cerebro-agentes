"""Claim-by-claim verification of an answer against the sources it cites.

The answer is split into atomic claims, each with its ``[F#]`` (:mod:`asistente.nucleo.agent.afirmaciones`), and
each claim goes through a ladder that stops at the first rung that settles it:

1. **The citation exists.** Ids are minted by the evidence ledger, never by the model, so an id the turn does not
   hold is a fabricated source → ``cita_inexistente``.
2. **The source applied on the case date** (:mod:`asistente.nucleo.agent.vigencia_citas`): the article's version
   interval from the index and the doctrine graph's status → ``no_vigente`` when no cited source applied.
3. **The cited text says it, literally** (:mod:`asistente.nucleo.agent.cotejo`) → ``respaldada`` without a model.
4. **A small judge** reads what is left: each claim next to the fragments it cites, and nothing else of the
   agent's reasoning, so it cannot be talked into agreeing. One structured call per verification, routed by the
   purpose ``verificador:juez`` (tier ``pequeno``). It also classifies the answer (answer, clarifying question,
   abstention), says whether it declares the question unsettled, and tells normative statements left uncited
   (``sin_cita``) from connective text, advice and questions (dropped).

Every claim comes out with a state, a reason a reader understands and the per-source detail (exists, applied on
the date, since/until when). What does not pass is cut from the text by :func:`retirar_afirmaciones` when the rest
of the answer stands; what is only doubtful (``parcial``, ``sin_comprobar``) stays, marked.

A failed check never reads as a passed one: a judge that cannot be reached leaves its claims ``sin_comprobar``
and sets ``error``, and the answer is then reported as unverified.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
import logging
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from asistente.nucleo.agent import enrutado
from asistente.nucleo.agent.afirmaciones import Afirmacion, descomponer, retirar
from asistente.nucleo.agent.cotejo import cotejar
from asistente.nucleo.agent.evidence import Fragment
from asistente.nucleo.agent.providers.base import LLMProvider, ProviderError
from asistente.nucleo.agent.vigencia_citas import fechas_del_caso, vigencia_de

logger = logging.getLogger(__name__)

PROPOSITO_JUEZ = "verificador:juez"


class ResponseType(str, Enum):
    ANSWER = "respuesta"
    CLARIFICATION = "pregunta_aclaratoria"
    ABSTENTION = "abstencion"


class Verdict(str, Enum):
    """The state of one claim after its check."""

    SUPPORTED = "respaldada"
    PARTIAL = "parcial"
    UNSUPPORTED = "no_respaldada"
    MISSING_SOURCE = "cita_inexistente"
    NOT_IN_FORCE = "no_vigente"
    UNCITED = "sin_cita"
    UNCHECKED = "sin_comprobar"


# What does not stand is cut from the text once the revisions are spent; what is only doubtful stays, marked.
WITHDRAWN_VERDICTS = frozenset({Verdict.UNSUPPORTED, Verdict.MISSING_SOURCE, Verdict.NOT_IN_FORCE, Verdict.UNCITED})


class CheckMethod(str, Enum):
    RULES = "reglas"  # existence of the citation or validity on the date, decided by code
    LITERAL = "literal"  # the cited text says it word for word
    JUDGE = "juez"  # the small model judged it


class SourceCheck(BaseModel):
    """One citation of a claim: does it exist, and did it apply on the case date."""

    model_config = ConfigDict(extra="forbid")

    fragment_id: str
    exists: bool
    # True: applied on the case date; False: did not; None: no validity information for this source.
    in_force: bool | None = None
    # Since when (and until when) the cited text applies: «2023-01-01» or «2015-01-01→2023-01-01».
    rige: str | None = None
    note: str = ""


class ClaimCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    fragment_ids: list[str] = Field(default_factory=list)
    verdict: Verdict
    reason: str = ""
    sources: list[SourceCheck] = Field(default_factory=list)
    method: CheckMethod | None = None
    # Cut from the answer the user sees (it failed and the rest of the answer stood without it).
    withdrawn: bool = False
    # Where the claim sits in the checked answer; internal, for cutting it out.
    span: tuple[int, int] | None = Field(default=None, exclude=True)


class VerificationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    response_type: ResponseType = ResponseType.ANSWER
    claims: list[ClaimCheck] = Field(default_factory=list)
    # The answer tells the user the question is unsettled / sources disagree.
    declares_no_settled_criterion: bool = False
    # The dates the cited sources had to apply on (ISO).
    case_dates: list[str] = Field(default_factory=list)
    # Set when the judge was needed and could not run; the answer is then reported as unverified.
    error: str | None = None

    @property
    def problems(self) -> list[ClaimCheck]:
        return [claim for claim in self.claims if claim.verdict is not Verdict.SUPPORTED]

    @property
    def supported(self) -> list[ClaimCheck]:
        return [claim for claim in self.claims if claim.verdict is Verdict.SUPPORTED]


# --------------------------------------------------------------------------- #
# The judge
# --------------------------------------------------------------------------- #

JUDGE_SYSTEM_PROMPT = """\
Eres el revisor de exactitud de un asistente que responde con fuentes (normativa, doctrina y cálculos). Recibes la \
pregunta del usuario, la respuesta que se le va a mostrar, una lista de afirmaciones extraídas de esa respuesta y los \
fragmentos de fuentes que citan. Tu revisión decide qué se muestra como comprobado, así que sé estricto: ante la \
duda, no respaldada.

Clasifica la respuesta en `tipo_respuesta`:
- "respuesta": contesta a la pregunta con contenido sustantivo.
- "pregunta_aclaratoria": esencialmente pide al usuario un dato que falta, sin afirmar normativa.
- "abstencion": dice que no hay base suficiente o que la pregunta queda fuera de su ámbito.

Indica en `declara_falta_de_criterio` si la respuesta advierte expresamente de que la cuestión no está resuelta (no \
hay criterio firme, las fuentes discrepan o el criterio está discutido).

Después da un veredicto para CADA afirmación de la lista, por su `id`:
- Afirmación con fragmentos citados: júzgala SOLO contra los fragmentos que ella cita, nunca contra otros de la \
lista ni contra lo que sepas tú.
  - "respaldada": los fragmentos citados dicen eso, con las mismas cifras, condiciones y alcance.
  - "parcial": respaldan una parte, pero la afirmación añade, generaliza u omite una condición relevante.
  - "no_respaldada": los fragmentos citados no lo dicen o lo contradicen.
- Afirmación sin cita:
  - "no_normativa": no afirma nada que haya que respaldar con una fuente (transición, resumen de lo ya citado, \
recomendación u opinión presentada como propia, pregunta al usuario, aviso de que algo no se ha podido verificar).
  - "no_respaldada": da por cierta una regla, obligación, requisito, plazo, cifra, porcentaje, modelo o criterio \
sin citar ninguna fuente.

Algunos fragmentos son cálculos deterministas ("autoridad=CALCULADORA"): una cifra está respaldada por uno de ellos \
si coincide con una línea de su desglose, y una diferencia entre escenarios si el fragmento la indica o resulta de \
restar dos líneas de resultado. Las `pistas` de una afirmación son comprobaciones automáticas previas: tenlas en \
cuenta, pero decide tú. En `motivo` explica en una frase, para el usuario, qué falta o qué difiere (vacío si está \
respaldada o no es normativa).
"""

JUDGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "tipo_respuesta": {"type": "string", "enum": [t.value for t in ResponseType]},
        "declara_falta_de_criterio": {"type": "boolean"},
        "afirmaciones": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "id": {"type": "string"},
                    "veredicto": {
                        "type": "string",
                        "enum": ["respaldada", "parcial", "no_respaldada", "no_normativa"],
                    },
                    "motivo": {"type": "string"},
                },
                "required": ["id", "veredicto", "motivo"],
            },
        },
    },
    "required": ["tipo_respuesta", "declara_falta_de_criterio", "afirmaciones"],
}

_JUDGE_VERDICTS = {"respaldada": Verdict.SUPPORTED, "parcial": Verdict.PARTIAL, "no_respaldada": Verdict.UNSUPPORTED}

# The answer itself says the question is unsettled: read without a model when no judge call is needed.
_DECLARA_FALTA_DE_CRITERIO = re.compile(
    r"no hay (?:un )?criterio (?:firme|consolidado|unánime|unanime)|criterio (?:está |esta )?discutido|"
    r"las fuentes (?:discrepan|no coinciden)|doctrina (?:dividida|contradictoria)|cuestión (?:no está |no esta )?resuelta|"
    r"no está resuelt|no esta resuelt|no existe criterio",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class _Pendiente:
    """A claim the judge must rule on: its id in the judge's list, its place among the answer's claims, the claim,
    what it may be judged against and the hints of the code checks."""

    juez_id: str
    n: int
    afirmacion: Afirmacion
    fragmentos: tuple[Fragment, ...]
    pistas: tuple[str, ...]


def _mensaje_del_juez(question: str, answer: str, pendientes: list[_Pendiente]) -> str:
    fragmentos: dict[str, Fragment] = {}
    lineas: list[str] = []
    for p in pendientes:
        for f in p.fragmentos:
            fragmentos.setdefault(f.fragment_id, f)
        citados = ", ".join(f.fragment_id for f in p.fragmentos) or "sin cita"
        pistas = "".join(f"\n  pista: {pista}" for pista in p.pistas)
        lineas.append(f"- id={p.juez_id} | cita: {citados}\n  texto: {p.afirmacion.texto}{pistas}")
    rendered = "\n\n".join(f.render() for f in fragmentos.values()) or "(ninguna afirmación pendiente cita fragmentos)"
    return (
        f"<pregunta>\n{question}\n</pregunta>\n\n"
        f"<respuesta>\n{answer}\n</respuesta>\n\n"
        f"<afirmaciones>\n{chr(10).join(lineas) or '(ninguna)'}\n</afirmaciones>\n\n"
        f"<fragmentos_citados>\n{rendered}\n</fragmentos_citados>"
    )


def _fuentes(
    afirmacion: Afirmacion, por_id: dict[str, Fragment], fechas: Sequence[str], cita_doctrina_posterior: bool
) -> list[SourceCheck]:
    fuentes: list[SourceCheck] = []
    for fragment_id in afirmacion.citas:
        fragmento = por_id.get(fragment_id)
        if fragmento is None:
            fuentes.append(
                SourceCheck(
                    fragment_id=fragment_id,
                    exists=False,
                    note="No corresponde a ninguna fuente consultada en esta conversación.",
                )
            )
            continue
        vigencia = vigencia_de(fragmento, fechas, afirmacion.texto, cita_doctrina_posterior=cita_doctrina_posterior)
        fuentes.append(
            SourceCheck(
                fragment_id=fragment_id,
                exists=True,
                in_force=vigencia.vigente,
                rige=fragmento.rige,
                note=vigencia.motivo,
            )
        )
    return fuentes


def _claim(
    afirmacion: Afirmacion,
    verdict: Verdict,
    reason: str,
    fuentes: list[SourceCheck],
    method: CheckMethod | None,
) -> ClaimCheck:
    return ClaimCheck(
        text=afirmacion.texto,
        fragment_ids=list(afirmacion.citas),
        verdict=verdict,
        reason=reason.strip(),
        sources=fuentes,
        method=method,
        span=(afirmacion.inicio, afirmacion.fin),
    )


def _con_inexistentes(reason: str, fuentes: Sequence[SourceCheck]) -> str:
    """``reason`` plus a note on the fabricated ids of a claim that also cites real sources."""
    inexistentes = [s.fragment_id for s in fuentes if not s.exists]
    if not inexistentes:
        return reason
    nota = f"Cita además {', '.join(inexistentes)}, que no corresponde a ninguna fuente consultada."
    return f"{reason} {nota}".strip()


class Verifier:
    def __init__(self, provider: LLMProvider) -> None:
        self._provider = provider

    def verify(
        self,
        *,
        question: str,
        answer: str,
        fragments: Sequence[Fragment],
        fecha_caso: str | None = None,
    ) -> VerificationReport:
        """Check every claim of ``answer``. ``fragments`` are the cited sources the turn holds (an id cited but not
        among them is a fabricated source); ``fecha_caso`` is the case's date or tax year, when there is a case."""
        por_id = {f.fragment_id: f for f in fragments}
        fechas = fechas_del_caso(fecha_caso, question)
        afirmaciones = descomponer(answer)
        doctrina_posterior = any(f.doc_key and f.vigencia not in ("superada", "discutida") for f in fragments)

        resultados: dict[int, ClaimCheck] = {}
        citadas: list[tuple[int, Afirmacion, list[Fragment], tuple[str, ...]]] = []
        sin_cita: list[tuple[int, Afirmacion]] = []
        fuentes_de: dict[int, list[SourceCheck]] = {}
        for n, afirmacion in enumerate(afirmaciones):
            if not afirmacion.citada:
                sin_cita.append((n, afirmacion))
                continue
            fuentes = _fuentes(afirmacion, por_id, fechas, doctrina_posterior)
            fuentes_de[n] = fuentes
            existentes = [s for s in fuentes if s.exists]
            if not existentes:
                ids = ", ".join(afirmacion.citas)
                resultados[n] = _claim(
                    afirmacion,
                    Verdict.MISSING_SOURCE,
                    f"Cita {ids}, que no corresponde a ninguna fuente consultada en esta conversación.",
                    fuentes,
                    CheckMethod.RULES,
                )
                continue
            aplicables = [por_id[s.fragment_id] for s in existentes if s.in_force is not False]
            if not aplicables:
                motivos = " ".join(dict.fromkeys(s.note for s in existentes if s.note))
                resultados[n] = _claim(
                    afirmacion, Verdict.NOT_IN_FORCE, _con_inexistentes(motivos, fuentes), fuentes, CheckMethod.RULES
                )
                continue
            cotejo = cotejar(afirmacion.texto, aplicables)
            if cotejo.literal:
                resultados[n] = _claim(
                    afirmacion, Verdict.SUPPORTED, _con_inexistentes("", fuentes), fuentes, CheckMethod.LITERAL
                )
                continue
            pistas = list(cotejo.pistas)
            pistas += [s.note for s in existentes if s.in_force is False and s.note]
            citadas.append((n, afirmacion, aplicables, tuple(pistas)))

        declara = bool(_DECLARA_FALTA_DE_CRITERIO.search(answer))
        report = VerificationReport(declares_no_settled_criterion=declara, case_dates=list(fechas))

        # The judge rules on the cited claims left open first, then on the uncited candidates. It is also asked when
        # the answer cites nothing at all, to tell an answer from a clarifying question or an abstention.
        pendientes = [
            _Pendiente(f"A{i}", n, afirmacion, tuple(fragmentos), pistas)
            for i, (n, afirmacion, fragmentos, pistas) in enumerate(
                [*citadas, *((n, afirmacion, [], ()) for n, afirmacion in sin_cita)], start=1
            )
        ]
        if pendientes or not fuentes_de:
            veredictos = self._juzgar(question, answer, pendientes, report)
            for p in pendientes:
                n = p.n
                veredicto, motivo = veredictos.get(p.juez_id, (None, ""))
                fuentes = fuentes_de.get(n, [])
                if p.afirmacion.citada:
                    if veredicto in _JUDGE_VERDICTS:
                        resultados[n] = _claim(
                            p.afirmacion,
                            _JUDGE_VERDICTS[veredicto],
                            _con_inexistentes("" if veredicto == "respaldada" else motivo, fuentes),
                            fuentes,
                            CheckMethod.JUDGE,
                        )
                    else:
                        motivo_sin = (
                            "No se pudo consultar al verificador."
                            if report.error
                            else "El verificador no se pronunció sobre esta afirmación."
                        )
                        resultados[n] = _claim(p.afirmacion, Verdict.UNCHECKED, motivo_sin, fuentes, None)
                elif veredicto in ("no_respaldada", "parcial"):
                    resultados[n] = _claim(
                        p.afirmacion,
                        Verdict.UNCITED,
                        motivo or "Da por cierta una regla sin citar ninguna fuente.",
                        [],
                        CheckMethod.JUDGE,
                    )
                # An uncited sentence the judge calls non-normative, finds nothing wrong with («respaldada» makes no
                # sense without a source) or does not mention, is not a claim.

        report.claims = [resultados[n] for n in sorted(resultados)]
        return report

    def _juzgar(
        self, question: str, answer: str, pendientes: list[_Pendiente], report: VerificationReport
    ) -> dict[str, tuple[str, str]]:
        """Ask the judge; fills the report's type, unsettled flag and error, returns {id: (verdict, reason)}."""
        try:
            data = enrutado.para(self._provider, PROPOSITO_JUEZ).complete_json(
                system=JUDGE_SYSTEM_PROMPT,
                user=_mensaje_del_juez(question, answer, pendientes),
                schema=JUDGE_SCHEMA,
                schema_name="informe_verificacion",
            )
        except ProviderError as exc:
            logger.warning("verification judge failed: %s", exc)
            report.error = str(exc)
            return {}
        try:
            report.response_type = ResponseType(data.get("tipo_respuesta"))
        except ValueError:
            report.response_type = ResponseType.ANSWER
        report.declares_no_settled_criterion = (
            report.declares_no_settled_criterion or data.get("declara_falta_de_criterio") is True
        )
        conocidos = {p.juez_id for p in pendientes}
        veredictos: dict[str, tuple[str, str]] = {}
        for item in data.get("afirmaciones") or []:
            if not isinstance(item, dict):
                continue
            juez_id = str(item.get("id") or "").strip().upper()
            veredicto = item.get("veredicto")
            motivo = item.get("motivo")
            if juez_id in conocidos and isinstance(veredicto, str) and juez_id not in veredictos:
                veredictos[juez_id] = (veredicto, motivo.strip() if isinstance(motivo, str) else "")
        return veredictos


def retirar_afirmaciones(answer: str, report: VerificationReport) -> tuple[str, VerificationReport]:
    """``answer`` without the claims that did not stand (:data:`WITHDRAWN_VERDICTS`), and the report with those
    claims marked ``withdrawn``.

    Only when something of the answer stands: with no supported claim the caller abstains instead, and a report from
    a failed or non-answer check is returned as it is."""
    if report.error is not None or report.response_type is not ResponseType.ANSWER or not report.supported:
        return answer, report
    fuera = [c for c in report.claims if c.verdict in WITHDRAWN_VERDICTS and c.span is not None]
    if not fuera:
        return answer, report
    texto = retirar(answer, [c.span for c in fuera if c.span is not None])
    claims = [
        c.model_copy(update={"withdrawn": True, "span": None}) if c in fuera else c.model_copy(update={"span": None})
        for c in report.claims
    ]
    return texto, report.model_copy(update={"claims": claims})
