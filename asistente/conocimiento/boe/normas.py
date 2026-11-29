"""Which norm a reference names, and which law a regulation develops: resolved from the titles, without a model.

A reference carries a key (:class:`~.referencias.NormaRef`); the :class:`Catalogo` turns it into a BOE id with
what the index knows of each norm, its BOE id, its sigla and its official title. The title says almost everything:

* the rank and number: «Ley 35/2006, de 28 de noviembre, …» is ``ley:35/2006``; «Real Decreto 439/2007, …» is
  ``rd:439/2007``;
* the subject: «…, del Impuesto sobre el Valor Añadido» is the law on «impuesto sobre el valor anadido»;
* the development: «Real Decreto 439/2007, de 30 de marzo, por el que se aprueba el Reglamento del Impuesto sobre
  la Renta de las Personas Físicas …» approves the regulation of the IRPF, so it develops the law whose subject is
  the IRPF. Within that regulation, «la Ley del Impuesto» is that law.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
import re

from asistente.conocimiento.boe.referencias import NormaRef, clave_numerada, plano
from asistente.conocimiento.boe.siglas import SIGLAS

_CABEZA_TITULO = re.compile(
    r"^(?P<rango>Ley\s+Org[áa]nica|Ley|Real\s+Decreto-ley|Real\s+Decreto\s+Legislativo|Real\s+Decreto|"
    r"Decreto\s+Legislativo|Decreto|Orden\s+[A-Z]{2,4}|Orden)\s+(?P<num>\d{1,4}/\d{4})",
    re.IGNORECASE,
)
# «…, de 28 de noviembre, del Impuesto …»: the subject starts after the date.
_TRAS_FECHA = re.compile(r",\s+de\s+\d{1,2}\s+de\s+[a-záéíóú]+(?:\s+de\s+\d{4})?\s*,?\s*(?P<resto>.*)$", re.IGNORECASE)
_APRUEBA_REGLAMENTO = re.compile(
    r"por\s+(?:el|la)\s+que\s+se\s+aprueba\s+el\s+Reglamento\s+(?:General\s+)?(?:del?|de\s+la|de\s+los)\s+(?P<materia>.+)",
    re.IGNORECASE,
)
_DESARROLLA_LEY = re.compile(
    r"(?:de\s+desarrollo\s+de|que\s+desarrolla|por\s+(?:el|la)\s+que\s+se\s+desarrolla)\s+(?:parcialmente\s+)?"
    r"(?:la\s+)?(?P<rango>Ley(?:\s+Org[áa]nica)?)\s+(?P<num>\d{1,4}/\d{4})",
    re.IGNORECASE,
)
# Where the subject of a title ends: «del Impuesto sobre la Renta de las Personas Físicas y de modificación…».
_FIN_MATERIA = re.compile(
    r"\s*(?:,|\.|;|\s+y\s+(?:de\s+)?(?:se\s+)?(?:modifica|otras|por|de\s+modific)).*$", re.IGNORECASE
)
_ARTICULO_INICIAL = re.compile(r"^(?:del|de\s+la|de\s+los|de\s+las|de)\s+", re.IGNORECASE)


def _materia(texto: str) -> str:
    return plano(_ARTICULO_INICIAL.sub("", _FIN_MATERIA.sub("", texto.strip())))


@dataclass(frozen=True)
class FichaNorma:
    """What the catalog knows of one norm."""

    boe_id: str
    titulo: str = ""
    sigla: str = ""
    rango: str = ""  # ley | lo | rd | rdley | rdleg | dleg | decreto | orden ('' when the title does not say)
    numero: str = ""  # «35/2006»
    materia: str = ""  # «impuesto sobre la renta de las personas fisicas» (plano)
    reglamento_de: str = ""  # for a decree approving a regulation: the subject of that regulation (plano)
    desarrolla_clave: str = ""  # «ley:35/2006» when the title says it develops that law

    @classmethod
    def desde_titulo(cls, boe_id: str, titulo: str = "", sigla: str = "") -> FichaNorma:
        titulo = " ".join((titulo or "").split())
        rango = numero = materia = reglamento_de = desarrolla = ""
        cabeza = _CABEZA_TITULO.match(titulo)
        if cabeza is not None:
            clave = clave_numerada(cabeza.group("rango"), cabeza.group("num"))
            rango, numero = clave.split(":")
        resto = _TRAS_FECHA.search(titulo)
        if resto is not None:
            cuerpo = resto.group("resto")
            aprueba = _APRUEBA_REGLAMENTO.search(cuerpo)
            if aprueba is not None:
                reglamento_de = _materia(aprueba.group("materia"))
            elif not re.match(r"por\s+(?:el|la)\s+que", cuerpo, re.IGNORECASE):
                materia = _materia(cuerpo)
        explicito = _DESARROLLA_LEY.search(titulo)
        if explicito is not None:
            desarrolla = clave_numerada(explicito.group("rango"), explicito.group("num"))
        return cls(
            boe_id=boe_id,
            titulo=titulo,
            sigla=sigla or SIGLAS.get(boe_id, ""),
            rango=rango,
            numero=numero,
            materia=materia,
            reglamento_de=reglamento_de,
            desarrolla_clave=desarrolla,
        )

    @property
    def es_ley(self) -> bool:
        return self.rango in ("ley", "lo", "rdleg", "dleg", "rdley")

    @property
    def nombre_corto(self) -> str:
        return self.sigla or self.titulo.split(",")[0].strip() or self.boe_id


@dataclass
class Catalogo:
    """The norms of the index, to resolve references and development relations."""

    fichas: dict[str, FichaNorma] = field(default_factory=dict)

    @classmethod
    def de(cls, fichas: Iterable[FichaNorma]) -> Catalogo:
        return cls({f.boe_id: f for f in fichas})

    def ficha(self, boe_id: str) -> FichaNorma | None:
        return self.fichas.get(boe_id)

    def _unica(self, candidatas: list[FichaNorma]) -> str | None:
        ids = sorted({f.boe_id for f in candidatas})
        return ids[0] if len(ids) == 1 else None

    def por_numero(self, clave: str) -> str | None:
        rango, numero = clave.split(":", 1)
        # A «Ley 35/2006» is never a «Real Decreto 35/2006», but «Real Decreto-ley» and «Real Decreto» are often
        # written loosely: match the rank family first, the number alone as a fallback.
        exactas = [f for f in self.fichas.values() if f.numero == numero and f.rango == rango]
        if exactas:
            return self._unica(exactas)
        familia = {"ley": ("ley", "lo"), "lo": ("lo", "ley"), "rd": ("rd", "rdley", "rdleg"), "rdley": ("rdley", "rd")}
        return self._unica(
            [f for f in self.fichas.values() if f.numero == numero and f.rango in familia.get(rango, (rango,))]
        )

    def por_sigla(self, sigla: str) -> str | None:
        en_indice = [f for f in self.fichas.values() if f.sigla.upper() == sigla.upper()]
        if en_indice:
            return self._unica(en_indice)
        conocidas = [boe for boe, s in SIGLAS.items() if s.upper() == sigla.upper()]
        return conocidas[0] if len(conocidas) == 1 else None

    def por_materia(self, materia: str, *, reglamento: bool = False) -> str | None:
        """The law (or, with ``reglamento``, the regulation) whose subject the words start with; the longest wins."""
        candidatas = [
            (len(subject), f)
            for f in self.fichas.values()
            if (subject := (f.reglamento_de if reglamento else (f.materia if f.es_ley else "")))
            and (materia == subject or materia.startswith(subject + " "))
        ]
        if not candidatas:
            return None
        mejor = max(largo for largo, _ in candidatas)
        return self._unica([f for largo, f in candidatas if largo == mejor])

    def por_nombre(self, nombre: str) -> str | None:
        return self._unica([f for f in self.fichas.values() if nombre and nombre in plano(f.titulo)])

    def desarrolla(self, boe_id: str) -> str | None:
        """The law the regulation ``boe_id`` develops, or None when it is not one (or the law is not indexed)."""
        ficha = self.fichas.get(boe_id)
        if ficha is None:
            return None
        if ficha.desarrolla_clave:
            return self.por_numero(ficha.desarrolla_clave)
        if ficha.reglamento_de:
            return self.por_materia(ficha.reglamento_de)
        return None

    def reglamentos_de(self, boe_id: str) -> list[str]:
        """The regulations in the index that develop the law ``boe_id``."""
        return sorted(f for f in self.fichas if f != boe_id and self.desarrolla(f) == boe_id)

    def resolver(self, ref: NormaRef, *, origen: str) -> str | None:
        """The BOE id of the norm ``ref`` names, said from the norm ``origen``; None when it cannot be told."""
        clave = ref.clave
        if clave == "propia":
            return origen
        if clave.startswith("boe:"):
            return clave[4:]
        if clave == "desarrollada":
            # «La Ley del Impuesto» in a regulation is the law it develops; in a tax law, the law itself.
            desarrollada = self.desarrolla(origen)
            if desarrollada is not None:
                return desarrollada
            ficha = self.fichas.get(origen)
            return origen if ficha is not None and ficha.es_ley and ficha.materia.startswith("impuesto") else None
        tipo, _, valor = clave.partition(":")
        if tipo == "sigla":
            return self.por_sigla(valor)
        if tipo == "materia-ley":
            return self.por_materia(valor)
        if tipo == "materia-reglamento":
            if valor in ("impuesto", ""):
                # «el Reglamento del Impuesto» said by a tax law: its own regulation; by a regulation: itself.
                propios = self.reglamentos_de(origen)
                if len(propios) == 1:
                    return propios[0]
                return origen if self.desarrolla(origen) is not None else None
            return self.por_materia(valor, reglamento=True)
        if tipo == "nombre":
            return self.por_nombre(valor)
        if tipo in ("ley", "lo", "rd", "rdley", "rdleg", "dleg", "decreto", "orden"):
            return self.por_numero(clave)
        return None


__all__ = ["Catalogo", "FichaNorma"]
