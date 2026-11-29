"""Deterministic check of a claim against the text it cites, before any model is asked.

The check only ever says «yes, literally» or «cannot tell»; it never rejects a claim on its own. A claim passes
when it is, in substance, a restatement of the cited text:

* it has at least :data:`MIN_TERMINOS` content words (short claims such as «dos años» carry their meaning in what
  they leave out, so they go to the judge);
* :data:`COBERTURA_MINIMA` of its content words appear in the cited text (compared by a crude stem, so «exenta» and
  «exento» match) and :data:`ORDEN_MINIMO` of them appear in the same order;
* every figure it gives (digits in any usual spelling, or number words) is in the cited text;
* the stretch of cited text it matches carries exactly as many negations as the claim («no», «nunca», «salvo»…),
  so «estará exenta» never passes against «no estará exenta», nor the reverse;
* any literal quotation in it («…» or "…") appears in the cited text word for word.

What fails becomes a *hint* for the judge («la cifra 21 % no aparece en el texto citado»), not a verdict.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
import difflib
import re

from asistente.nucleo.agent.evidence import Fragment
from asistente.nucleo.agent.procedencia import numeros_del_usuario
from asistente.nucleo.memoria.modelo import normalizar_texto

MIN_TERMINOS = 5
COBERTURA_MINIMA = 0.9
ORDEN_MINIMO = 0.8
_RAIZ = 5  # characters of a word kept as its stem

_VACIAS = frozenset(
    "el la los las lo un unos unas de del al a ante en entre y e o u que se su sus le les por para con como es son "
    "ser sera seran esta estan este esto estos estas ese esa eso esos esas aquel cual cuales cuando donde quien "
    "quienes ya muy mas tambien sobre hasta desde hay ha han he haber sido siendo puede pueden debe deben segun "
    "dicho dicha dichos dichas mismo misma mismos mismas otro otra otros otras cada todo toda todos todas tanto "
    "tanta pues asi caso usted tu te ti nos me mi".split()
)
# Words that turn a statement around. «un/una/uno» are articles far more often than numbers, so they are not
# read as figures.
_NEGACIONES = frozenset("no nunca jamas ningun ninguna ninguno tampoco ni sin salvo excepto".split())
_ARTICULOS = frozenset({"un", "una", "uno"})
_CIFRA = re.compile(r"(?<![\w])\d{1,3}(?:[.,   ]\d{3})+(?:[.,]\d+)?|(?<![\w])\d+(?:[.,]\d+)?")
_CITA_TEXTUAL = re.compile(r"[«“\"]([^«»“”\"]{8,})[»”\"]")


@dataclass(frozen=True)
class Cotejo:
    literal: bool
    pistas: tuple[str, ...] = field(default_factory=tuple)


def _raiz(palabra: str) -> str:
    return palabra if palabra.isdigit() else palabra[:_RAIZ]


_RAICES_NEGACION = frozenset(_raiz(n) for n in _NEGACIONES)


def _terminos(texto: str) -> list[str]:
    """Content words of ``texto`` as stems, negations included, in order."""
    return [_raiz(p) for p in normalizar_texto(texto).split() if p not in _VACIAS]


def _cifras(texto: str) -> list[tuple[str, set[Decimal]]]:
    """Each figure written in ``texto`` with every value its spelling may mean."""
    cifras = [(m.group(0), numeros_del_usuario([m.group(0)])) for m in _CIFRA.finditer(texto)]
    for palabra in normalizar_texto(texto).split():
        if palabra in _ARTICULOS:
            continue
        valores = numeros_del_usuario([palabra]) if palabra.isalpha() else set()
        if valores:
            cifras.append((palabra, valores))
    return [(literal, valores) for literal, valores in cifras if valores]


def texto_cotejable(fragmento: Fragment) -> str:
    """What a claim may be checked against: the fragment's text with its title and section (where an article's
    number usually lives)."""
    return " ".join(p for p in (fragmento.title, fragmento.section or "", fragmento.text) if p)


def cotejar(afirmacion: str, fragmentos: Sequence[Fragment]) -> Cotejo:
    """Whether ``afirmacion`` is a literal restatement of the cited ``fragmentos`` (taken together)."""
    pajar = " \n ".join(texto_cotejable(f) for f in fragmentos)
    pistas: list[str] = []

    numeros_pajar = numeros_del_usuario([pajar])
    for literal, valores in _cifras(afirmacion):
        if not valores & numeros_pajar:
            pistas.append(f"La cifra «{literal}» no aparece en el texto citado.")

    pajar_plano = normalizar_texto(pajar)
    for cita in _CITA_TEXTUAL.findall(afirmacion):
        if normalizar_texto(cita) not in pajar_plano:
            pistas.append(f"La cita textual «{cita.strip()}» no aparece tal cual en el texto citado.")

    terminos = _terminos(afirmacion)
    if pistas or len(terminos) < MIN_TERMINOS:
        return Cotejo(literal=False, pistas=tuple(pistas))

    terminos_pajar = _terminos(pajar)
    conjunto = set(terminos_pajar)
    cobertura = sum(1 for t in terminos if t in conjunto) / len(terminos)
    bloques = [
        b
        for b in difflib.SequenceMatcher(None, terminos, terminos_pajar, autojunk=False).get_matching_blocks()
        if b.size
    ]
    orden = sum(b.size for b in bloques) / len(terminos)
    if cobertura < COBERTURA_MINIMA or orden < ORDEN_MINIMO:
        return Cotejo(literal=False)

    # The negations of the claim against those of the stretch of text it lines up with.
    tramo = terminos_pajar[bloques[0].b : bloques[-1].b + bloques[-1].size]
    negaciones = sum(1 for t in terminos if t in _RAICES_NEGACION)
    negaciones_tramo = sum(1 for t in tramo if t in _RAICES_NEGACION)
    if negaciones != negaciones_tramo:
        return Cotejo(
            literal=False,
            pistas=("La afirmación y el texto citado no coinciden en una negación o excepción.",),
        )
    return Cotejo(literal=True)
