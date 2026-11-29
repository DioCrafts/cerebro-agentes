"""An answer split into atomic claims, each with the ``[F#]`` it cites and its place in the text.

The split is deterministic, so the same answer always yields the same claims and the verifier never pays a model
call to find them. The unit is the sentence: a sentence with one citation group is one claim; a sentence with
several groups («el plazo es de dos años [F2] y la reinversión debe ser total [F1]») is split at each group, and
any words after the last group join the last claim. A citation group right after the full stop («… dos años.
[F2]») belongs to the sentence before it.

Sentences without a citation are kept as *candidates*: whether they assert something normative (an uncited rule)
or are only connective text, advice or a question is for the judge to say. Questions, headings, the sources list
at the end and fragments of fewer than :data:`MIN_PALABRAS` words are not candidates.

Each claim keeps its span in the original answer (citations included), so a claim that fails its check can be
cut out of the text (:func:`retirar`).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import re

from asistente.nucleo.agent.evidence import CITATION_GROUP_RE, extract_cited_ids

# Fewer words than this is a title, a label or a stray fragment, not a claim.
MIN_PALABRAS = 3

# Abbreviations that end in a full stop without ending the sentence (lower case, no accent stripping).
_ABREVIATURAS = frozenset(
    {
        "art",
        "arts",
        "núm",
        "núms",
        "nº",
        "n",
        "apdo",
        "apdos",
        "ap",
        "párr",
        "pág",
        "págs",
        "p",
        "pp",
        "ej",
        "sr",
        "sra",
        "d",
        "dña",
        "ss",
        "cfr",
        "vid",
        "aprox",
        "máx",
        "mín",
        "disp",
        "adic",
        "transit",
        "trans",
        "rd",
        "rdl",
        "dl",
        "cap",
        "tít",
        "vol",
        "ed",
        "ref",
        "rec",
        "sec",
    }
)
_FIN_DE_FRASE = re.compile(r"[.!?…]+[»\"”')\]]*(?=\s+)")
_INICIO_DE_FRASE = re.compile(r"\s+(?=[A-ZÁÉÍÓÚÑÜ¿¡«\"“(\[0-9])")
_MARCA_DE_LISTA = re.compile(r"^(\s*)(?:[-*+•]|\d{1,2}[.)])\s+")
_TITULO = re.compile(r"^\s*(?:#{1,6}\s|\|?\s*:?-{3,}|>\s*$|-{3,}\s*$)")
_CABECERA_FUENTES = re.compile(r"^\W*(?:fuentes|referencias|bibliograf[ií]a|fuentes citadas)\W*:?\W*$", re.IGNORECASE)
_GRUPOS_AL_INICIO = re.compile(r"\s*(?:\[\s*F\d+(?:\s*[,;y]\s*F\d+)*\s*\]\s*)+", re.IGNORECASE)
_MARKDOWN = re.compile(r"\*\*|__|(?<!\w)[*_](?!\s)|(?<!\s)[*_](?!\w)|`")
_CONECTOR_INICIAL = re.compile(r"^(?:[,;:—–-]\s*)*(?:(?:y|e|o|u|pero|aunque|además|mientras que)\s+)?", re.IGNORECASE)
_PALABRA = re.compile(r"\w+")


@dataclass(frozen=True)
class Afirmacion:
    """One atomic claim of the answer."""

    texto: str  # the claim as the reader sees it, without citation markers or markdown
    citas: tuple[str, ...]  # fragment ids it cites, in order, upper case; () for an uncited candidate
    inicio: int  # span in the original answer, its citation markers included
    fin: int

    @property
    def citada(self) -> bool:
        return bool(self.citas)


def _limpiar(texto: str) -> str:
    sin_citas = CITATION_GROUP_RE.sub("", texto)
    plano = _MARKDOWN.sub("", sin_citas)
    plano = " ".join(plano.split())
    plano = re.sub(r"\s+([.,;:!?)»])", r"\1", plano)
    plano = _CONECTOR_INICIAL.sub("", plano, count=1).strip()
    return plano[:1].upper() + plano[1:] if plano else plano


def _es_abreviatura(linea: str, fin_puntuacion: int) -> bool:
    """Whether the full stop ending at ``fin_puntuacion`` closes an abbreviation («art.», «D.») and not a sentence."""
    if linea[fin_puntuacion - 1] != ".":
        return False
    previa = re.search(r"(\w+)\.$", linea[:fin_puntuacion])
    if previa is None:
        return False
    palabra = previa.group(1)
    return palabra.lower() in _ABREVIATURAS or (len(palabra) == 1 and palabra.isupper())


def _frases(linea: str) -> list[tuple[int, int]]:
    """Sentence spans of one line (offsets within the line)."""
    cortes: list[int] = []
    for fin in _FIN_DE_FRASE.finditer(linea):
        if _es_abreviatura(linea, fin.start() + len(fin.group(0).rstrip("»\"”')]"))):
            continue
        siguiente = _INICIO_DE_FRASE.match(linea, fin.end())
        if siguiente is not None:
            cortes.append(fin.end())
    tramos: list[tuple[int, int]] = []
    inicio = 0
    for corte in [*cortes, len(linea)]:
        tramos.append((inicio, corte))
        inicio = corte
    # A citation group opening a sentence («… dos años. [F2] La reinversión…») closes the sentence before it.
    for i in range(1, len(tramos)):
        grupo = _GRUPOS_AL_INICIO.match(linea, tramos[i][0], tramos[i][1])
        if grupo is not None and grupo.end() > tramos[i][0]:
            tramos[i - 1] = (tramos[i - 1][0], grupo.end())
            tramos[i] = (grupo.end(), tramos[i][1])
    salida = []
    for inicio, fin in tramos:
        while inicio < fin and linea[inicio].isspace():
            inicio += 1
        while fin > inicio and linea[fin - 1].isspace():
            fin -= 1
        if fin > inicio:
            salida.append((inicio, fin))
    return salida


def _tramos_de_frase(frase: str) -> list[tuple[int, int]]:
    """A sentence split at its citation groups: each piece ends with (and owns) one group; trailing words after the
    last group join the last piece, and a piece with no words of its own merges into the one before."""
    grupos = list(CITATION_GROUP_RE.finditer(frase))
    if len(grupos) <= 1:
        return [(0, len(frase))]
    tramos: list[tuple[int, int]] = []
    inicio = 0
    for grupo in grupos:
        propio = CITATION_GROUP_RE.sub("", frase[inicio : grupo.start()])
        if tramos and not _PALABRA.search(propio):
            tramos[-1] = (tramos[-1][0], grupo.end())
        else:
            tramos.append((inicio, grupo.end()))
        inicio = grupo.end()
    if _PALABRA.search(frase[inicio:]):
        tramos[-1] = (tramos[-1][0], len(frase))
    return tramos


def _es_candidata(texto: str) -> bool:
    if len(_PALABRA.findall(texto)) < MIN_PALABRAS:
        return False
    final = texto.rstrip(" »\"”')")
    return not final.endswith("?") and not final.endswith(":")


def descomponer(respuesta: str) -> list[Afirmacion]:
    """The claims of ``respuesta`` in reading order: every cited piece, and every uncited sentence that might be one."""
    afirmaciones: list[Afirmacion] = []
    en_fuentes = False
    desplazamiento = 0
    for linea_cruda in respuesta.splitlines(keepends=True):
        base = desplazamiento
        desplazamiento += len(linea_cruda)
        linea = linea_cruda.rstrip("\r\n")
        if not linea.strip():
            en_fuentes = False
            continue
        if _CABECERA_FUENTES.match(_MARKDOWN.sub("", linea)):
            en_fuentes = True
            continue
        if en_fuentes or _TITULO.match(linea):
            continue
        marca = _MARCA_DE_LISTA.match(linea)
        cuerpo_inicio = marca.end() if marca else 0
        cuerpo = linea[cuerpo_inicio:]
        for f_inicio, f_fin in _frases(cuerpo):
            frase = cuerpo[f_inicio:f_fin]
            for t_inicio, t_fin in _tramos_de_frase(frase):
                tramo = frase[t_inicio:t_fin]
                texto = _limpiar(tramo)
                citas = tuple(extract_cited_ids(tramo))
                if len(_PALABRA.findall(texto)) < MIN_PALABRAS or (not citas and not _es_candidata(texto)):
                    continue
                inicio = base + cuerpo_inicio + f_inicio + t_inicio
                afirmaciones.append(Afirmacion(texto=texto, citas=citas, inicio=inicio, fin=inicio + len(tramo)))
    return afirmaciones


def retirar(respuesta: str, tramos: Sequence[tuple[int, int]]) -> str:
    """``respuesta`` without the given spans, tidied so the cut does not show: no orphan connector or comma opening a
    sentence, no doubled spaces or punctuation, no empty list item, no run of blank lines."""
    texto = respuesta
    for inicio, fin in sorted(set(tramos), reverse=True):
        texto = texto[:inicio] + texto[fin:]
    lineas: list[str] = []
    for linea in texto.splitlines():
        marca = _MARCA_DE_LISTA.match(linea)
        prefijo = linea[: marca.end()] if marca else ""
        cuerpo = linea[len(prefijo) :]
        cuerpo = re.sub(r"[ \t]{2,}", " ", cuerpo).strip()
        cuerpo = re.sub(r"\s+([.,;:!?])", r"\1", cuerpo)
        cuerpo = re.sub(r"([.;:])\s*[.,;]+", r"\1", cuerpo)
        cuerpo = re.sub(r"(^|[.!?]\s+)[,;]\s*", r"\1", cuerpo)
        cuerpo = re.sub(
            r"(^|[.!?]\s+)(?:y|e|o|u|pero|además)\s+(\w)",
            lambda m: m.group(1) + m.group(2).upper(),
            cuerpo,
            flags=re.IGNORECASE,
        )
        cuerpo = cuerpo.strip()
        if cuerpo and cuerpo[0].islower() and not prefijo.strip():
            cuerpo = cuerpo[0].upper() + cuerpo[1:]
        if not _PALABRA.search(cuerpo):
            if prefijo.strip():
                continue  # a list item left empty
            cuerpo = ""
        lineas.append(prefijo + cuerpo if cuerpo else "")
    limpio = "\n".join(lineas)
    return re.sub(r"\n{3,}", "\n\n", limpio).strip()
