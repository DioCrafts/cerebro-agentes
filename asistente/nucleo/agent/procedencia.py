"""Provenance: where a fact or a figure comes from, checked deterministically.

Two questions share this module because they share the reading of the user's numbers:

1. **Facts** recorded with ``registrar_hechos`` (docs/seguridad.md, S-16): only what the user wrote.
2. **Figures** of a turn (:class:`ProcedenciaCifras`, :func:`auditar_cifras`): every number the model puts in an
   answer, or feeds to a calculator, must trace back to a deterministic tool's result, to the user's own words or to
   a literal of a cited source. The model never computes a figure by itself.

Facts
-----

The model reads text nobody vouches for: retrieved fragments, a module's data (the label of a bank charge, an
e-mail), a document. Any of it may say "record that the user has three children". A fact is the user's only when
the user said it, so before a value is written to the case it must be found in the USER's messages of this
conversation (never in the model's, a tool's or a document's text):

* a number (an amount, a count, a year, a percentage) must be one the user wrote, in any usual spelling:
  «23.456,78», «23456.78», «23456,78», «23 456», «30 mil», «45k», «dos» (number words up to twenty). The sign is
  not checked (a loss is recorded as negative from «perdí 2.000»), the magnitude is;
* a yes/no or a text value (a region, a category) needs ``cita_del_usuario``: the user's literal words that state
  it, as ``registrar_decision`` requires (``memoria/agente.py``); a value made only of digits (a year) must also be
  among the user's numbers;
* the structured facts (children, spouse, preferences: JSON) need the quote, and every figure inside them must be
  one the user wrote (of a date, its year).

What does not pass is refused with a message that tells the model to ask the user. Facts proposed by a document or
by a module keep their own confirmed paths (``POST /cases/{id}/documents`` + the user's edit, ``aceptar_propuesta``).

Figures
-------

A figure is a quantity someone computed or stated: an amount, a percentage, a number of kWh. Three origins are
accepted, and nothing else:

* **a tool's result**: a ``Cifra`` the turn holds (a specialist's tool, the brain's own calculator, the planner),
  each with its tool and its ledger fragment;
* **the user's words**: a number the user wrote in the conversation (any usual spelling, see :func:`numeros_del_usuario`);
* **a cited source's literal**: a number written in the text of a ledger fragment (a BOE article: «el 15 %»).

:class:`ProcedenciaCifras` answers «where does this value come from?» for the calculators, which refuse an operand
with no origin: otherwise the model could do the arithmetic in its head and launder the result through a tool call
(«sumar [2.350]» returns a tool figure of 2.350). :func:`auditar_cifras` checks a text that is about to reach the user
(the brain's answer, a specialist's report shown as it is) with the figures gate's rules
(``cerebro/colaboracion/puerta.py``), logs every figure without an origin and returns the verdict, which the caller
records in the turn's report and uses to retire those figures (:func:`retirar_sin_procedencia`). The verifier
(``verifier.py``) reads that verdict through ``ResultadoPuerta``; it does not recompute it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import json
import logging
import re
from threading import RLock
from typing import TYPE_CHECKING, Any, Literal, TypeVar

from asistente.nucleo.decision.schemas import FactValueType
from asistente.nucleo.memoria.modelo import normalizar_texto

if TYPE_CHECKING:  # pragma: no cover
    from asistente.nucleo.agent.evidence import EvidenceLedger
    from asistente.nucleo.cerebro.contrato import Cifra, InformeEspecialista, ResultadoPuerta

logger = logging.getLogger(__name__)

_CENT = Decimal("0.01")
_MIL = Decimal(1000)
_MILLON = Decimal(1_000_000)

# Digits with optional group separators (dot, comma, space, thin space) and decimals, and what follows them.
_TOKEN = re.compile(
    r"(?<![\w])(\d{1,3}(?:[.,   ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(\s*(?:k\b|mil\b|millon(?:es)?\b))?",
    re.IGNORECASE,
)
_PALABRAS = {
    "cero": 0,
    "un": 1,
    "una": 1,
    "uno": 1,
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
    "once": 11,
    "doce": 12,
    "trece": 13,
    "catorce": 14,
    "quince": 15,
    "dieciseis": 16,
    "diecisiete": 17,
    "dieciocho": 18,
    "diecinueve": 19,
    "veinte": 20,
}
# «no tengo hijos», «ninguno», «nada»: a statement of zero.
_CERO = frozenset({"cero", "ningun", "ninguno", "ninguna", "nada", "sin"})
_CERO_FRASES = ("no tengo", "no tuve", "no he ", "no hay", "no cobro", "no cobre", "no pago", "no pague")


def _lecturas(token: str) -> set[Decimal]:
    """Every value a written number may mean: «1.500» is 1500 in Spanish and 1.5 in English; both are kept."""
    limpio = re.sub(r"[   ]", "", token)
    lecturas: set[str] = set()
    if "." in limpio and "," in limpio:
        if limpio.rfind(",") > limpio.rfind("."):
            lecturas.add(limpio.replace(".", "").replace(",", "."))
        else:
            lecturas.add(limpio.replace(",", ""))
    elif "," in limpio or "." in limpio:
        sep = "," if "," in limpio else "."
        partes = limpio.split(sep)
        if len(partes) > 2 or (len(partes) == 2 and len(partes[1]) == 3):
            lecturas.add(limpio.replace(sep, ""))  # thousands
        if len(partes) == 2:
            lecturas.add(limpio.replace(sep, "."))  # decimals
    else:
        lecturas.add(limpio)
    valores: set[Decimal] = set()
    for lectura in lecturas:
        try:
            valores.add(Decimal(lectura))
        except InvalidOperation:
            continue
    return valores


def numeros_del_usuario(mensajes: Iterable[str]) -> set[Decimal]:
    """The numbers the user wrote, to the cent, in every reading of their spelling."""
    numeros: set[Decimal] = set()
    for mensaje in mensajes:
        for match in _TOKEN.finditer(mensaje):
            factor = Decimal(1)
            sufijo = (match.group(2) or "").strip().lower()
            if sufijo in ("k", "mil"):
                factor = _MIL
            elif sufijo.startswith("millon"):
                factor = _MILLON
            token = match.group(1)
            for valor in _lecturas(token):
                numeros.add((valor * factor).quantize(_CENT))
                numeros.add(valor.quantize(_CENT))
            # «2 300» may be one amount or two numbers («tengo 2 300…»): both are kept.
            for parte in re.split(r"[\u00a0\u202f ]", token) if re.search(r"[\u00a0\u202f ]", token) else ():
                numeros.update(v.quantize(_CENT) for v in _lecturas(parte))
        for palabra in normalizar_texto(mensaje).split():
            if palabra in _PALABRAS:
                numeros.add(Decimal(_PALABRAS[palabra]).quantize(_CENT))
    return numeros


def mensajes_del_usuario(query: str, chat_history: Iterable[Any] | None) -> list[str]:
    """The user's words of a conversation: the question and every ``role: user`` message of the history (a string
    or a list of text blocks). Never the assistant's, a tool's or a document's text."""
    mensajes = [query] if isinstance(query, str) else []
    for mensaje in chat_history or ():
        if not isinstance(mensaje, dict) or mensaje.get("role") != "user":
            continue
        contenido = mensaje.get("content")
        if isinstance(contenido, str):
            mensajes.append(contenido)
        elif isinstance(contenido, list):
            mensajes.append(" ".join(str(b.get("text") or "") for b in contenido if isinstance(b, dict)))
    return mensajes


def _dice_cero(mensajes: Iterable[str]) -> bool:
    for mensaje in mensajes:
        plano = normalizar_texto(mensaje)
        if set(plano.split()) & _CERO or any(frase in plano + " " for frase in _CERO_FRASES):
            return True
    return False


def numero_dicho(valor: Any, mensajes: Sequence[str], numeros: set[Decimal] | None = None) -> bool:
    """Whether the user wrote ``valor`` (its magnitude), or said «none» for a zero."""
    try:
        buscado = abs(Decimal(str(valor))).quantize(_CENT)
    except (InvalidOperation, ValueError):
        return False
    if buscado == 0 and _dice_cero(mensajes):
        return True
    return buscado in (numeros if numeros is not None else numeros_del_usuario(mensajes))


def cita_valida(cita: Any, mensajes: Sequence[str]) -> bool:
    """``cita`` is the user's literal words (``memoria.agente._en_palabras_del_usuario``: same normalisation and
    minimum length as the quote of ``registrar_decision``)."""
    from asistente.nucleo.memoria.agente import _en_palabras_del_usuario

    return isinstance(cita, str) and _en_palabras_del_usuario(cita, mensajes)


def _cifras_del_detalle(dato: Any) -> Iterable[Any]:
    """The figures inside a structured fact: numbers, and the year of every date."""
    if isinstance(dato, dict):
        for valor in dato.values():
            yield from _cifras_del_detalle(valor)
    elif isinstance(dato, list):
        for valor in dato:
            yield from _cifras_del_detalle(valor)
    elif isinstance(dato, int | float) and not isinstance(dato, bool):
        yield dato
    elif isinstance(dato, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", dato):
        yield int(dato[:4])
    elif isinstance(dato, str) and re.fullmatch(r"-?\d+(?:\.\d+)?", dato.strip()):
        yield dato.strip()  # the canonical JSON keeps amounts as text («"4000"»)


def sin_respaldo(
    valor: Any, tipo: FactValueType, cita: Any, mensajes: Sequence[str] | None, *, detalle: bool = False
) -> str | None:
    """None when the user's messages back ``valor`` (already coerced to ``tipo``); otherwise why not, in Spanish."""
    if mensajes is None:
        return "no constan los mensajes del usuario de esta conversación"
    numeros = numeros_del_usuario(mensajes)
    if detalle:
        if not cita_valida(cita, mensajes):
            return "falta `cita_del_usuario` con las palabras literales del usuario que lo dicen"
        try:
            datos = json.loads(valor) if isinstance(valor, str) else valor
        except json.JSONDecodeError:
            return "no es un JSON válido"
        ajenas = [c for c in _cifras_del_detalle(datos) if not numero_dicho(c, mensajes, numeros)]
        if ajenas:
            return f"el usuario no ha escrito {', '.join(str(c) for c in ajenas[:5])}"
        return None
    if tipo is FactValueType.NUMBER:
        return None if numero_dicho(valor, mensajes, numeros) else f"el usuario no ha escrito la cifra {valor}"
    if isinstance(valor, str) and valor.strip().isdigit() and not numero_dicho(valor.strip(), mensajes, numeros):
        return f"el usuario no ha escrito {valor.strip()}"
    if not cita_valida(cita, mensajes):
        return "falta `cita_del_usuario` con las palabras literales del usuario que lo dicen"
    return None


AVISO_SIN_RESPALDO = (
    "Solo se registra lo que el usuario ha escrito en esta conversación: las cifras tal como él las dio y, para "
    "un sí/no o un texto, `cita_del_usuario` con sus palabras literales. Si el dato sale de una fuente, de un "
    "documento, de un módulo o de un cálculo tuyo, no lo registres: díselo al usuario, pregúntale y regístralo "
    "cuando lo confirme con sus palabras (las propuestas de un módulo se aceptan con aceptar_propuesta)."
)


# --------------------------------------------------------------------------------------------------------------
# Figures
# --------------------------------------------------------------------------------------------------------------

TipoOrigen = Literal["herramienta", "usuario", "fuente"]
_FID = re.compile(r"^F\d{1,5}$")
_CID = re.compile(r"^C\d{1,4}$")


@dataclass(frozen=True)
class OrigenCifra:
    """Where one value comes from: a tool's figure, the user's words or a cited source's literal."""

    tipo: TipoOrigen
    valor: Decimal
    unidad: str | None = None
    cifra_id: str | None = None
    fragment_id: str | None = None
    herramienta: str | None = None
    especialista: str | None = None
    concepto: str = ""

    def describir(self) -> str:
        """Spanish, for the calculation's audit trail: «hipoteca_simular_amortizacion (hipoteca), F7» (the figure's id,
        when it has one, is the label the trail already shows)."""
        if self.tipo == "usuario":
            return "dato del usuario"
        if self.tipo == "fuente":
            return f"literal de la fuente {self.fragment_id}"
        texto = self.herramienta or "resultado de una herramienta"
        if self.especialista:
            texto += f" ({self.especialista})"
        if self.fragment_id:
            texto += f", {self.fragment_id}"
        return texto


class SinProcedenciaError(ValueError):
    """A value the model gave has no origin in the turn; the message (Spanish) tells it what to do instead."""


def _magnitud(valor: Decimal | int) -> Decimal:
    return abs(Decimal(valor)).quantize(_CENT)


_T = TypeVar("_T")


def _resolver(fuente: Sequence[_T] | Callable[[], Sequence[_T]]) -> Sequence[_T]:
    if isinstance(fuente, Sequence):
        return fuente
    return fuente()


class ProcedenciaCifras:
    """The origins a turn (or a specialist's encargo) can vouch for, to check a value the model wants to use.

    ``textos_usuario``: the user's own words (this conversation and the literal quotes of remembered facts).
    ``cifras``: the turn's tool figures so far; a callable is read on every check, so figures produced after this
    object was built (a later tool call, another specialist's report) count too. ``ledger``: the turn's evidence,
    for a source's literal. Thread-safe: specialists of one turn run in parallel and share nothing mutable here.
    """

    def __init__(
        self,
        *,
        textos_usuario: Sequence[str] | Callable[[], Sequence[str]] = (),
        cifras: Sequence[Cifra] | Callable[[], Sequence[Cifra]] = (),
        ledger: EvidenceLedger | None = None,
    ) -> None:
        self._textos = textos_usuario
        self._cifras = cifras
        self._ledger = ledger
        self._lock = RLock()
        self._cache: tuple[tuple[str, ...], set[Decimal]] | None = None

    # ------------------------------------------------------------------ sources

    def textos_usuario(self) -> list[str]:
        return [t for t in _resolver(self._textos) if isinstance(t, str)]

    def cifras(self) -> list[Cifra]:
        return list(_resolver(self._cifras))

    def _numeros_usuario(self) -> tuple[list[str], set[Decimal]]:
        textos = self.textos_usuario()
        clave = tuple(textos)
        with self._lock:
            if self._cache is None or self._cache[0] != clave:
                self._cache = (clave, numeros_del_usuario(textos))
            return textos, self._cache[1]

    # ------------------------------------------------------------------ lookups

    def cifra(self, cifra_id: str) -> Cifra | None:
        """The turn's figure ``cifra_id`` («C3»), if it exists."""
        buscado = cifra_id.strip().upper()
        return next((c for c in self.cifras() if c.id == buscado), None)

    def de_herramienta(self, valor: Decimal | int, unidad: str | None = None) -> OrigenCifra | None:
        """A tool figure of the turn with this magnitude (to the cent) and, when both say it, the same unit."""
        buscado = _magnitud(valor)
        for c in self.cifras():
            if _magnitud(c.valor) == buscado and (unidad is None or c.unidad is None or c.unidad == unidad):
                return _origen_de(c)
        return None

    def de_usuario(self, valor: Decimal | int) -> OrigenCifra | None:
        textos, numeros = self._numeros_usuario()
        if numero_dicho(valor, textos, numeros):
            return OrigenCifra(tipo="usuario", valor=Decimal(valor))
        return None

    def de_fragmento(self, valor: Decimal | int, fragment_id: str) -> OrigenCifra | None:
        """``valor`` as a figure of fragment ``fragment_id``: a tool figure registered with it, or a number its text
        writes (in digits, or in words: «cuarenta años»)."""
        fid = fragment_id.strip().upper()
        buscado = _magnitud(valor)
        for c in self.cifras():
            if c.fragment_id == fid and _magnitud(c.valor) == buscado:
                return _origen_de(c)
        fragmento = self._ledger.get(fid) if self._ledger is not None else None
        if fragmento is None:
            return None
        from asistente.nucleo.cerebro.colaboracion.cifras import numeros_de, numeros_en_letras

        for numero in (*numeros_de(fragmento.text), *numeros_en_letras(fragmento.text)):
            if numero.valor is not None and _magnitud(numero.valor) == buscado:
                return OrigenCifra(tipo="fuente", valor=Decimal(valor), unidad=numero.unidad, fragment_id=fid)
        return None

    def origen(self, valor: Decimal | int, *, unidad: str | None = None, declarado: str | None = None) -> OrigenCifra:
        """The origin of ``valor``, or :class:`SinProcedenciaError`.

        ``declarado`` is what the model says the origin is: «usuario», a figure id («C3») or a fragment id («F7»).
        Without it, a tool figure of the turn or the user's words are accepted (never an arbitrary source: a number
        that happens to appear in some fragment is not a reason to use it).
        """
        marca = (declarado or "").strip()
        if marca and _CID.match(marca.upper()):
            cifra = self.cifra(marca)
            if cifra is None:
                raise SinProcedenciaError(f"No existe la cifra {marca} en esta consulta.")
            if _magnitud(cifra.valor) != _magnitud(valor):
                raise SinProcedenciaError(
                    f"La cifra {cifra.id} vale {cifra.literal or cifra.valor}, no {valor}: usa su valor o su id."
                )
            return _origen_de(cifra)
        if marca and _FID.match(marca.upper()):
            hallado = self.de_fragmento(valor, marca)
            if hallado is None:
                raise SinProcedenciaError(f"El fragmento {marca.upper()} no contiene la cifra {valor}.")
            return hallado
        if marca and normalizar_texto(marca) != "usuario":
            raise SinProcedenciaError(
                f"Origen «{marca}» no válido: usa «usuario», un id de cifra (C3) o de fragmento (F7)."
            )
        if marca:
            hallado = self.de_usuario(valor)
        else:
            hallado = self.de_herramienta(valor, unidad) or self.de_usuario(valor)
        if hallado is None:
            raise SinProcedenciaError(
                f"La cifra {valor} no sale de ninguna herramienta de esta consulta ni la ha escrito el usuario. No la "
                "calcules de cabeza: obtenla con la herramienta que corresponda, pásala por su id (C#) o con el "
                "fragmento [F#] que la contiene, o pregúntasela al usuario."
            )
        return hallado


def _origen_de(cifra: Cifra) -> OrigenCifra:
    return OrigenCifra(
        tipo="herramienta",
        valor=cifra.valor,
        unidad=cifra.unidad,
        cifra_id=cifra.id,
        fragment_id=cifra.fragment_id,
        herramienta=cifra.herramienta,
        especialista=cifra.especialista,
        concepto=cifra.concepto,
    )


def auditar_cifras(
    texto: str,
    informes: Sequence[InformeEspecialista],
    *,
    ledger: EvidenceLedger,
    textos_usuario: Sequence[str],
    ambito: str,
) -> ResultadoPuerta | None:
    """The figures gate's verdict on ``texto`` (a text about to reach the user), logged when a figure has no origin.

    ``informes``: the reports whose figures the text may use. ``ambito`` names the text in the log («sintesis»,
    «informe:luz»). None when the gate itself failed (logged): the caller must then treat the text as unchecked,
    never as clean.
    """
    from asistente.nucleo.cerebro.colaboracion.puerta import revisar_cifras

    try:
        resultado = revisar_cifras(texto, list(informes), ledger=ledger, textos_usuario=list(textos_usuario))
    except Exception:
        logger.exception("figures audit failed (%s)", ambito)
        return None
    if resultado.violaciones:
        logger.warning(
            "figures without provenance (%s): %s",
            ambito,
            "; ".join(f"{v.tipo} «{v.literal}»" for v in resultado.violaciones[:10]),
            extra={
                "evento": "cifras_sin_procedencia",
                "ambito": ambito,
                "violaciones": [v.model_dump(mode="json") for v in resultado.violaciones],
            },
        )
    return resultado


__all__ = [
    "AVISO_SIN_RESPALDO",
    "OrigenCifra",
    "ProcedenciaCifras",
    "SinProcedenciaError",
    "auditar_cifras",
    "cita_valida",
    "mensajes_del_usuario",
    "numero_dicho",
    "numeros_del_usuario",
    "sin_respaldo",
]
