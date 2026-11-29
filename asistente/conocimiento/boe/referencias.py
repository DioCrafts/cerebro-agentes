"""The references a legal text makes to articles, apartados and provisions, read from its wording without a model.

Spanish legislation refers to itself in a small set of fixed shapes, and so does the doctrine that interprets it:

* «el artículo 33.4 de esta Ley», «los artículos 7.t), 33.4.b) y 38 de la Ley del Impuesto», «artículos 33 a 37»;
* «lo dispuesto en el apartado 2», «el apartado 3 del artículo 41», «el apartado anterior», «la letra b) del
  apartado 1»;
* «la disposición adicional cuarta de esta Ley», «la disposición transitoria 18.ª de la LIRPF»;
* and, after any of them, the norm: «de esta Ley» (the norm itself), «de la Ley 37/1992», «del Real Decreto
  439/2007», «del texto refundido …, aprobado por el Real Decreto Legislativo 5/2004», «de la Ley General
  Tributaria», «de la LIRPF», «de la citada Ley», «de la Ley del Impuesto».

:func:`referencias` turns a text into :class:`Referencia` objects. The norm is not resolved here: a reference
carries a :class:`NormaRef`, a key that says how the text named it («ley:35/2006», «sigla:LIRPF»,
«materia-ley:impuesto sobre el valor anadido», «desarrollada»…). The index resolves those keys against the norms
it holds (:mod:`.normas`), because whether «la Ley del Impuesto» is the IRPF or the VAT law depends on which
regulation is speaking.

The heuristics prefer precision: a reference whose norm cannot be told is dropped in doctrine (``propia=False``)
and taken as the norm itself only inside a law, where that is how the drafting works.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
import re
import unicodedata

from asistente.conocimiento.boe.bloques import ORDINALES_LATINOS, numero_canonico

# ---------------------------------------------------------------------------------------------------- vocabulary

_UNIDADES = (
    "primera",
    "segunda",
    "tercera",
    "cuarta",
    "quinta",
    "sexta",
    "séptima",
    "octava",
    "novena",
)
_DIECES = (
    "décima",
    "undécima",
    "duodécima",
    "decimotercera",
    "decimocuarta",
    "decimoquinta",
    "decimosexta",
    "decimoséptima",
    "decimoctava",
    "decimonovena",
)
_DECENAS = ("vigésima", "trigésima", "cuadragésima", "quincuagésima", "sexagésima", "septuagésima", "octogésima")


def ordinal_femenino(numero: int) -> str:
    """1 → «primera», 18 → «decimoctava», 33 → «trigésima tercera»: how the BOE names a provision."""
    if numero < 1 or numero > 89:
        raise ValueError(f"Ordinal fuera de rango: {numero}")
    if numero < 10:
        return _UNIDADES[numero - 1]
    if numero < 20:
        return _DIECES[numero - 10]
    decena, unidad = divmod(numero, 10)
    base = _DECENAS[decena - 2]
    return base if unidad == 0 else f"{base} {_UNIDADES[unidad - 1]}"


_ORDINAL_PALABRA = (
    rf"(?:(?:{'|'.join(_DECENAS)})(?:\s+(?:{'|'.join(_UNIDADES)}))?|{'|'.join(_DIECES)}|{'|'.join(_UNIDADES)}|única)"
)
_CLASES_DISPOSICION = "adicional|transitoria|final|derogatoria"

#: The siglas tax practice uses for norms, as they appear in doctrine («artículo 38 de la LIRPF»).
SIGLAS_CONOCIDAS = (
    "LIRPF",
    "RIRPF",
    "LIVA",
    "RIVA",
    "LGT",
    "RGAT",
    "LIS",
    "RIS",
    "LISD",
    "RISD",
    "LIP",
    "TRLIRNR",
    "LIRNR",
    "TRLITPAJD",
    "LITPAJD",
    "RITPAJD",
    "TRLRHL",
    "LRHL",
    "LIIEE",
)

# ----------------------------------------------------------------------------------------------------- the grammar

_NUM = rf"\d{{1,3}}(?:\s*(?:{ORDINALES_LATINOS})\b)?"
# What can follow the number to point inside the article: «.4», «.4.b)», «.4. b)», «.t)», «.Uno» (the VAT law) and
# the DGT's hyphens («33-4-b)», «7-p)»). A hyphen is never a range: «artículos 33 a 37» is.
_SUFIJO = (
    r"(?:[.-](?:\d{1,3}(?!\d)|(?:Uno|Dos|Tres|Cuatro|Cinco|Seis|Siete|Ocho|Nueve|Diez)\b))*"
    r"(?:(?:\.\s?|-|\s)[a-zñ](?:\s?bis)?\))?"
)
_ITEM = re.compile(rf"(?P<num>{_NUM})(?P<suf>{_SUFIJO})", re.IGNORECASE)
_SEP = re.compile(r"\s*,\s*(?:y\s+|e\s+)?|\s+(?:y|e|o)\s+|\s+a\s+", re.IGNORECASE)
_RANGO = re.compile(r"^\s+a\s+$", re.IGNORECASE)

_CABEZA = re.compile(
    rf"(?P<art>\b(?:art[íi]culos?|arts?\.)\s*(?=\d))"
    rf"|(?P<ap>\bapartados?\s+(?=\d))"
    rf"|(?P<apr>\bapartado\s+(?P<rel>anterior|precedente|siguiente)\b)"
    rf"|(?P<letra>\bletras?\s+(?=[a-zñ]\)))"
    rf"|(?P<disp>\bdisposici[óo]n(?:es)?\s+(?P<clase>{_CLASES_DISPOSICION})\s+"
    rf"(?P<ord>{_ORDINAL_PALABRA}|\d{{1,2}}(?:\.?\s?[ªa]\b)?))",
    re.IGNORECASE,
)
_APARTADOS_LISTA = re.compile(r"(\d{1,3})(?:\s*\.\s*([a-zñ])\))?((?:(?:\s*,\s*|\s+y\s+|\s+e\s+)\d{1,3})*)")
_LETRAS_LISTA = re.compile(r"([a-zñ])\)((?:(?:\s*,\s*|\s+y\s+|\s+e\s+)[a-zñ]\))*)", re.IGNORECASE)
_DEL_ARTICULO = re.compile(
    r"\s*,?\s*(?:del|de\s+este|de\s+dicho|del\s+citado|del\s+mismo)\s+art[íi]culo\b", re.IGNORECASE
)
_DEL_ARTICULO_N = re.compile(rf"\s*,?\s*del\s+art[íi]culo\s+(?={_NUM})", re.IGNORECASE)
_DEL_APARTADO_N = re.compile(r"\s*,?\s*del\s+(?:mismo\s+)?apartado\s+(\d{1,3})", re.IGNORECASE)
_ANTERIOR = re.compile(r"\s*(?:anterior(?:es)?|precedentes?)\b", re.IGNORECASE)
# «, apartado 2,» or «, letra b),» between an article and its norm: «artículo 20, apartado 6, de la Ley 29/1987».
_INCISO = re.compile(r"\s*,?\s*(?:apartado|n[úu]mero)\s+(\d{1,3})(?:\s*,?\s*letra\s+([a-zñ])\))?\s*,?", re.IGNORECASE)

# Everything a reference may be followed by before its norm: a short connector without another reference.
_CONECTOR = r"(?:(?!art[íi]culo|apartado|disposici[óo]n|\best[ae]\b|\bpresente\b)[^.;:()]){0,60}?"
_DE = r"\b(?:de\s+la|del|de\s+el|de)\s+"
_RANGO_NORMA = (
    r"(?P<rango>Ley\s+Org[áa]nica|Ley|Real\s+Decreto[\s-]+[Ll]ey|Real\s+Decreto\s+Legislativo|Real\s+Decreto|R\.?\s?D\.?"
    r"(?:\s?Leg(?:islativo)?\.?|-?\s?[Ll]ey)?|Decreto\s+Legislativo|Decreto|Orden(?:\s+Ministerial)?\s+[A-Z]{2,4}|Orden)"
)
_NORMA_TRAS = re.compile(
    rf"^{_CONECTOR}(?P<cuerpo>"
    rf"(?P<propia>\b(?:de\s+(?:esta|la\s+presente)\s+(?:Ley|norma|Ley\s+Org[áa]nica)|"
    rf"de\s+este\s+(?:Reglamento|Real\s+Decreto|texto\s+refundido)|del\s+presente\s+(?:Reglamento|Real\s+Decreto))\b)"
    rf"|(?P<citada>{_DE}(?:citad[ao]|mencionad[ao]|referid[ao]|dich[ao]|mism[ao])\s+(?:Ley|Reglamento|norma|Real\s+Decreto|texto))"
    rf"|(?P<trf>{_DE}texto\s+refundido\s+de\s+la\s+(?P<trf_materia>[^;]{{0,200}}?),?\s+aprobado\s+por\s+(?:el\s+)?"
    rf"Real\s+Decreto\s+Legislativo\s+(?P<trf_num>\d{{1,4}}/\d{{4}}))"
    rf"|(?P<numerada>{_DE}{_RANGO_NORMA}\s+(?P<num>\d{{1,4}}/\d{{4}}))"
    rf"|(?P<impuesto>{_DE}Ley\s+del\s+Impuesto\b(?P<imp_materia>\s+sobre\s+[^,;.()]{{3,120}})?)"
    rf"|(?P<reglamento>{_DE}Reglamento\s+(?:General\s+)?(?:del?|de\s+la|de\s+los)\s+(?P<reg_materia>[^,;.()]{{3,140}}))"
    rf"|(?P<lgt>{_DE}Ley\s+General\s+Tributaria\b)"
    rf"|(?P<ley_materia>{_DE}Ley\s+(?:del?|de\s+la|de\s+los)\s+(?P<ley_mat>[A-ZÁÉÍÓÚ][^,;.()]{{3,140}}))"
    rf"|(?P<cc>{_DE}C[óo]digo\s+Civil\b)"
    rf"|(?P<sigla>(?:{_DE}|\s*\(\s*)(?P<sigla_txt>{'|'.join(SIGLAS_CONOCIDAS)})\b)"
    # Any other named norm («del Código de Comercio», «de la Constitución», «de la Directiva 2006/112/CE»): not this
    # one, even if the index cannot say which.
    rf"|(?P<otra>{_DE}(?P<otra_txt>(?:C[óo]digo|Constituci[óo]n|Estatuto|Tratado|Directiva|Convenio|Carta|Reglamento\s*\("
    rf"|Reglamento\s+\(|Reglamento\s+[A-Z]|Ley\s+[A-ZÁÉÍÓÚ]|Decreto|Orden|Real\s+Decreto)[^,;.()]{{0,100}}))"
    rf")",
    re.IGNORECASE,
)
# A norm named in passing, to resolve «la citada Ley» later in the same text.
_NORMA_SUELTA = re.compile(rf"\b{_RANGO_NORMA}\s+(?P<num>\d{{1,4}}/\d{{4}})", re.IGNORECASE)
_APARTADO_PARRAFO = re.compile(r"^(\d{1,3})\.\s")
_FIN_MATERIA = re.compile(
    r"\s+(?:y\s+(?:de\s+)?(?:modificaci|se\s+modifica)|en\s+(?:su|la|el|los|las|relaci)|que\s|para\s|cuando\s|establec|dispon|seg[úu]n\s).*$",
    re.IGNORECASE,
)


def plano(texto: str) -> str:
    """Lower case, no accents, single spaces: the shape keys and titles are compared in."""
    sin = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return " ".join(sin.lower().split())


_DECENA_ESCRITA = re.compile(
    r"\b(vigesim|trigesim|cuadragesim|quincuagesim|sexagesim|septuagesim|octogesim)[oa]\s?"
    r"(primer|segund|tercer|cuart|quint|sext|septim|octav|noven)[oa]\b"
)


def titulo_canonico(titulo: str) -> str:
    """A provision's title as compared: plano, with the BOE's several spellings of a compound ordinal made one.

    The BOE writes «vigésima sexta», «vigésimo sexta» and «vigesimoprimera» for the same thing.
    """
    return _DECENA_ESCRITA.sub(lambda m: f"{m.group(1)}a {m.group(2)}a", plano(titulo))


@dataclass(frozen=True)
class NormaRef:
    """How a reference named its norm, before the index resolves it.

    ``clave`` is one of: ``propia``; ``boe:<id>`` (an explicit link); ``<rango>:<n>/<año>`` with rango ``ley``,
    ``lo``, ``rd``, ``rdley``, ``rdleg``, ``decreto``, ``orden``; ``sigla:<SIGLA>``; ``materia-ley:<plano>``;
    ``materia-reglamento:<plano>``; ``nombre:<plano>``; ``desarrollada`` («la Ley del Impuesto» said by a
    regulation: the law it develops).
    """

    clave: str
    texto: str = ""  # the words of the text: «Ley 37/1992», «Ley del Impuesto»

    @property
    def propia(self) -> bool:
        return self.clave == "propia"


PROPIA = NormaRef("propia")


@dataclass(frozen=True)
class Referencia:
    norma: NormaRef
    cita: str  # the literal words: «artículo 33.4 de esta Ley»
    articulo: str | None = None  # «33», «7 bis»; None: the article being read, or a provision
    disposicion: str | None = None  # «Disposición adicional cuarta»
    apartado: str = ""  # «4», «4.b)», «t)»; '' for the whole article
    origen_apartado: str = ""  # the apartado of the text the reference sits in
    bloque: str = ""  # the BOE block id, when an explicit link gave it
    forma: str = "texto"  # texto: «artículo 38 de la LIRPF»; encabezado: «Ley 35/2006 …, artículo 68» (norm first)


def _rango_clave(rango: str) -> str:
    r = plano(rango).replace(".", "").replace("-", " ")
    r = " ".join(r.split())
    if r.startswith("ley organica"):
        return "lo"
    if r == "ley":
        return "ley"
    if (
        r in ("real decreto ley", "rd ley", "rdley", "rd l")
        or r.endswith(" ley")
        and r.startswith(("real decreto", "rd"))
    ):
        return "rdley"
    if "legislativo" in r or r in ("rdleg", "rd leg"):
        return "rdleg" if r.startswith(("real", "rd")) else "dleg"
    if r.startswith(("real decreto", "rd")):
        return "rd"
    if r.startswith("decreto"):
        return "decreto"
    return "orden"


def clave_numerada(rango: str, numero: str) -> str:
    """«Real Decreto», «439/2007» → «rd:439/2007»: the key of a numbered norm."""
    n, anio = numero.split("/")
    return f"{_rango_clave(rango)}:{int(n)}/{anio}"


def _materia(texto: str) -> str:
    """The subject of a norm as named in a reference, cut where the name ends."""
    texto = _FIN_MATERIA.sub("", texto.strip())
    return plano(texto)


def _norma_de(m: re.Match[str], ultima: NormaRef | None) -> NormaRef | None:
    texto = re.sub(r"^(?:de\s+la|del|de\s+el|de|\()\s*", "", m.group("cuerpo").strip(), flags=re.IGNORECASE).strip()
    if m.group("propia"):
        return PROPIA
    if m.group("citada"):
        return ultima
    if m.group("trf"):
        n, anio = m.group("trf_num").split("/")
        return NormaRef(f"rdleg:{int(n)}/{anio}", texto)
    if m.group("numerada"):
        return NormaRef(clave_numerada(m.group("rango"), m.group("num")), texto)
    if m.group("impuesto"):
        materia = m.group("imp_materia")
        if materia:
            return NormaRef(f"materia-ley:{_materia('impuesto ' + materia)}", texto)
        return NormaRef("desarrollada", texto)
    if m.group("reglamento"):
        return NormaRef(f"materia-reglamento:{_materia(m.group('reg_materia'))}", texto)
    if m.group("lgt"):
        return NormaRef("materia-ley:general tributaria", texto)
    if m.group("ley_materia"):
        return NormaRef(f"materia-ley:{_materia(m.group('ley_mat'))}", texto)
    if m.group("cc"):
        return NormaRef("nombre:codigo civil", texto)
    if m.group("otra"):
        return NormaRef(f"nombre:{_materia(m.group('otra_txt'))}", texto)
    if m.group("sigla"):
        return NormaRef(f"sigla:{m.group('sigla_txt').upper()}", m.group("sigla_txt").upper())
    return None


def _apartado(sufijo: str) -> str:
    """«.4.b)» → «4.b)», «-p)» → «p)», « t)» → «t)», '' → ''."""
    s = sufijo.strip().lstrip(".-").replace(" ", "").replace("-", ".").lower()
    s = re.sub(r"\.(?=[a-zñ]\))", ".", s)
    return re.sub(r"(\d)([a-zñ](?:bis)?\))", r"\1.\2", s)


def _items(texto: str, inicio: int) -> tuple[list[tuple[str, str]], int]:
    """The list of article numbers that starts at ``inicio``: [(«33», «4»), …] and where it ends."""
    items: list[tuple[str, str]] = []
    pos = inicio
    m = _ITEM.match(texto, pos)
    if m is None:
        return items, pos
    while m is not None:
        num = m.group("num")
        partes = re.match(rf"(\d+)\s*({ORDINALES_LATINOS})?", num, re.IGNORECASE)
        assert partes is not None
        actual = (numero_canonico(partes.group(1), partes.group(2)), _apartado(m.group("suf")))
        if items and items[-1][1] == "__rango__":
            anterior = items.pop()[0]
            desde, hasta = (
                (int(anterior) if anterior.isdigit() else None),
                (int(actual[0]) if actual[0].isdigit() else None),
            )
            if desde is not None and hasta is not None and 0 < hasta - desde <= 40:
                items.extend((str(n), "") for n in range(desde, hasta))
            else:
                items.append((anterior, ""))
        items.append(actual)
        pos = m.end()
        sep = _SEP.match(texto, pos)
        if sep is None:
            break
        siguiente = _ITEM.match(texto, sep.end())
        if siguiente is None:
            break
        if _RANGO.match(sep.group(0)) and not actual[1]:
            items[-1] = (actual[0], "__rango__")
        m = siguiente
    if items and items[-1][1] == "__rango__":
        items[-1] = (items[-1][0], "")
    return items, pos


def _disposicion(clase: str, ordinal: str) -> str | None:
    clase = clase.lower()
    ordinal = ordinal.strip().lower()
    numero = re.match(r"(\d{1,2})", ordinal)
    if numero is not None:
        try:
            ordinal = ordinal_femenino(int(numero.group(1)))
        except ValueError:
            return None
    return f"Disposición {clase} {' '.join(ordinal.split())}"


_DISPOSICION_SUELTA = re.compile(
    rf"^\s*disposici[óo]n\s+(?P<clase>{_CLASES_DISPOSICION})\s+(?P<ord>{_ORDINAL_PALABRA}|\d{{1,2}}(?:\.?\s?[ªa]\b)?)",
    re.IGNORECASE,
)


def disposicion_de(texto: str) -> str | None:
    """«disposición adicional cuarta de la Ley …» → «Disposición adicional cuarta»; None if it is not one."""
    m = _DISPOSICION_SUELTA.match(texto)
    return None if m is None else _disposicion(m.group("clase"), m.group("ord"))


def _parrafos(texto: str) -> Iterator[tuple[str, str]]:
    """(apartado en curso, párrafo) for each line of ``texto``."""
    apartado = ""
    for parrafo in texto.split("\n"):
        m = _APARTADO_PARRAFO.match(parrafo)
        if m is not None:
            apartado = m.group(1)
        yield apartado, parrafo


def referencias(
    texto: str,
    *,
    articulo_propio: str | None = None,
    propia: bool = True,
    norma_por_defecto: NormaRef | None = None,
) -> list[Referencia]:
    """The references in ``texto``, in order of appearance and without repeats.

    ``articulo_propio`` is the number of the article being read: an unqualified reference to it without an
    apartado is left out, and «el apartado 2» or «el apartado anterior» point inside it. ``propia`` says whether an
    unqualified reference means the norm itself (inside a law: yes; in doctrine: no, it is dropped unless
    ``norma_por_defecto`` says which norm the document is about).
    """
    vistas: dict[tuple[str, str | None, str | None, str], Referencia] = {}
    ultima: NormaRef | None = norma_por_defecto
    defecto = PROPIA if propia else norma_por_defecto
    for apartado_actual, parrafo in _parrafos(texto):
        pos = 0
        while True:
            m = _CABEZA.search(parrafo, pos)
            if m is None:
                break
            # Norms named before this reference feed «la citada Ley».
            for suelta in _NORMA_SUELTA.finditer(parrafo, pos, m.start()):
                ultima = NormaRef(clave_numerada(suelta.group("rango"), suelta.group("num")), suelta.group(0))
            encontradas, fin = _leer(parrafo, m, apartado_actual, articulo_propio)
            pos = max(fin, m.end())
            tras = _NORMA_TRAS.match(parrafo[pos : pos + 320])
            norma: NormaRef | None
            if tras is not None:
                norma = _norma_de(tras, ultima)
                if norma is not None and not norma.propia and tras.group("citada") is None:
                    ultima = norma
                pos += tras.end()
            else:
                norma = defecto
            if norma is None:
                continue
            cita = parrafo[m.start() : pos].strip().rstrip(",")
            for art, disp, ap in encontradas:
                if art is None and disp is None:
                    if articulo_propio is None or not norma.propia:
                        continue
                    art = articulo_propio
                if norma.propia and art is not None and art == articulo_propio and not ap:
                    continue
                clave = (norma.clave, art, disp, ap)
                if clave not in vistas:
                    vistas[clave] = Referencia(
                        norma=norma,
                        cita=cita[:240],
                        articulo=art,
                        disposicion=disp,
                        apartado=ap,
                        origen_apartado=apartado_actual,
                    )
    return list(vistas.values())


# A norm named before its articles, as the DGT's «Normativa» field and doctrine headers do: «Ley 35/2006, de 28 de
# noviembre, del Impuesto sobre la Renta de las Personas Físicas, artículo 68», «LIRPF, Ley 35/2006 arts. 33-4-b), 38».
_NORMA_ANTES = re.compile(
    rf"(?P<numerada>\b{_RANGO_NORMA}\s+(?P<num>\d{{1,4}}/\d{{4}}))"
    rf"|(?P<sigla>\b(?P<sigla_txt>{'|'.join(SIGLAS_CONOCIDAS)})\b)",
)
# Between the norm and its articles only its own title may stand, closed by a comma («, de 28 de noviembre, del
# Impuesto…, artículo 68»): «la Ley 35/2006 y al artículo 5» is prose, not a header.
_ARTICULOS_TRAS_NORMA = re.compile(
    r"(?:\s+|,\s*|,[^.;()]{0,160}?,\s*)(?:art[íi]culos?|arts?\.)\s*(?=\d)", re.IGNORECASE
)


def _norma_antes(m: re.Match[str]) -> NormaRef:
    if m.group("numerada"):
        return NormaRef(clave_numerada(m.group("rango"), m.group("num")), m.group(0))
    return NormaRef(f"sigla:{m.group('sigla_txt')}", m.group("sigla_txt"))


def norma_principal(texto: str) -> NormaRef | None:
    """The first law a document names: what «la Ley del Impuesto» means in a consultation about it."""
    for m in _NORMA_ANTES.finditer(texto):
        norma = _norma_antes(m)
        if norma.clave.startswith(("ley:", "lo:", "rdleg:", "sigla:L", "sigla:TRL")):
            return norma
    return None


def referencias_doctrina(texto: str, *, principal: NormaRef | None = None) -> list[Referencia]:
    """The articles a piece of doctrine (a DGT consultation, a TEAC resolution, a ruling) cites.

    Two shapes: the usual «artículo 38 de la LIRPF» (the norm after the article; an article with no norm after it
    is dropped) and the header shape «Ley 35/2006 …, artículo 68» (the norm first). «La Ley del Impuesto» is
    ``principal`` (for a chunk of a longer document, the main law of its header) or the first law ``texto`` names.
    """
    vistas: dict[tuple[str, str | None, str | None, str], Referencia] = {}
    principal = principal or norma_principal(texto)
    for m in _NORMA_ANTES.finditer(texto):
        norma = _norma_antes(m)
        tras = _ARTICULOS_TRAS_NORMA.match(texto, m.end())
        if tras is None or _NORMA_ANTES.search(tras.group(0)):
            continue
        items, fin = _items(texto, tras.end())
        # «… Ley 35/2006, cuyo artículo 5 de la Ley 58/2003 …»: the norm after the list wins, and that is the
        # usual shape, read below.
        if not items or _NORMA_TRAS.match(texto[fin : fin + 320]):
            continue
        cita = texto[m.start() : fin].strip()
        for art, ap in items:
            vistas.setdefault(
                (norma.clave, art, None, ap),
                Referencia(norma=norma, cita=cita[:240], articulo=art, apartado=ap, forma="encabezado"),
            )
    for r in referencias(texto, propia=False):
        if r.norma.clave == "desarrollada":
            if principal is None:
                continue
            r = Referencia(
                principal, r.cita, r.articulo, r.disposicion, r.apartado, r.origen_apartado, r.bloque, r.forma
            )
        # The body says what the document holds about the article; the header only lists it: the body wins.
        vistas[(r.norma.clave, r.articulo, r.disposicion, r.apartado)] = r
    return list(vistas.values())


def _leer(
    parrafo: str, m: re.Match[str], apartado_actual: str, articulo_propio: str | None
) -> tuple[list[tuple[str | None, str | None, str]], int]:
    """What the reference that starts at ``m`` points at: [(artículo, disposición, apartado)] and where it ends.

    An article of None means «the article being read» (an apartado or a letter with no article after it)."""
    if m.group("art"):
        items, fin = _items(parrafo, m.end())
        if len(items) == 1 and not items[0][1]:
            inciso = _INCISO.match(parrafo, fin)
            if inciso is not None:
                ap = inciso.group(1) + (f".{inciso.group(2).lower()})" if inciso.group(2) else "")
                return [(items[0][0], None, ap)], inciso.end()
        return [(a, None, ap) for a, ap in items], fin
    if m.group("disp"):
        disp = _disposicion(m.group("clase"), m.group("ord"))
        return ([(None, disp, "")] if disp else []), m.end()
    if m.group("apr"):
        if not apartado_actual.isdigit():
            return [], m.end()
        delta = 1 if m.group("rel").lower() == "siguiente" else -1
        destino = int(apartado_actual) + delta
        return ([(None, None, str(destino))] if destino > 0 else []), m.end()
    if m.group("ap"):
        lista = _APARTADOS_LISTA.match(parrafo, m.end())
        if lista is None:
            return [], m.end()
        apartados = [lista.group(1) + (f".{lista.group(2).lower()})" if lista.group(2) else "")]
        apartados += re.findall(r"\d{1,3}", lista.group(3) or "")
        fin = lista.end()
        articulo = _articulo_tras(parrafo, fin)
        if articulo is not None:
            art, _ap, fin = articulo
            return [(art, None, ap) for ap in apartados], fin
        cola = _DEL_ARTICULO.match(parrafo, fin) or _ANTERIOR.match(parrafo, fin)
        if cola is not None:
            fin = cola.end()
        return [(None, None, ap) for ap in apartados], fin
    if m.group("letra"):
        lista = _LETRAS_LISTA.match(parrafo, m.end())
        if lista is None:
            return [], m.end()
        letras = [lista.group(1).lower(), *re.findall(r"([a-zñ])\)", lista.group(2) or "", re.IGNORECASE)]
        fin = lista.end()
        apartado = apartado_actual
        del_apartado = _DEL_APARTADO_N.match(parrafo, fin)
        if del_apartado is not None:
            apartado, fin = del_apartado.group(1), del_apartado.end()
        articulo = _articulo_tras(parrafo, fin)
        if articulo is not None:
            art, ap_articulo, fin = articulo
            if del_apartado is None:
                apartado = ap_articulo
            return [(art, None, f"{apartado}.{le})" if apartado else f"{le})") for le in letras], fin
        if del_apartado is None:
            cola = _DEL_ARTICULO.match(parrafo, fin) or _ANTERIOR.match(parrafo, fin)
            if cola is not None:
                fin = cola.end()
        return [(None, None, f"{apartado}.{le})" if apartado else f"{le})") for le in letras], fin
    return [], m.end()


def _articulo_tras(parrafo: str, pos: int) -> tuple[str, str, int] | None:
    """«del artículo 25.1» right after an apartado or a letter: the article's number, its apartado and where it ends."""
    del_articulo = _DEL_ARTICULO_N.match(parrafo, pos)
    if del_articulo is None:
        return None
    items, fin = _items(parrafo, del_articulo.end())
    return (items[0][0], items[0][1], fin) if items else None


__all__ = [
    "PROPIA",
    "SIGLAS_CONOCIDAS",
    "NormaRef",
    "Referencia",
    "clave_numerada",
    "disposicion_de",
    "norma_principal",
    "ordinal_femenino",
    "plano",
    "referencias",
    "referencias_doctrina",
    "titulo_canonico",
]
