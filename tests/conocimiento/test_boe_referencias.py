"""Las referencias que un texto legal hace a artículos, apartados y disposiciones, y la norma a la que apuntan."""

from __future__ import annotations

import pytest

from asistente.conocimiento.boe.normas import Catalogo, FichaNorma
from asistente.conocimiento.boe.referencias import (
    NormaRef,
    disposicion_de,
    norma_principal,
    ordinal_femenino,
    referencias,
    referencias_doctrina,
    titulo_canonico,
)

LIRPF = "BOE-A-2006-20764"
RIRPF = "BOE-A-2007-6820"


def _claves(texto: str, **opciones) -> list[tuple[str, str | None, str | None, str]]:
    return [(r.norma.clave, r.articulo, r.disposicion, r.apartado) for r in referencias(texto, **opciones)]


# ------------------------------------------------------------------------------------------- formas del texto


def test_lista_de_articulos_con_apartados_y_letras_a_la_ley_que_desarrolla() -> None:
    # RIRPF, artículo 41 bis.1 (texto real del BOE).
    texto = (
        "1. A los efectos previstos en los artículos 7.t), 33.4.b), y 38 de la Ley del Impuesto se considera vivienda "
        "habitual del contribuyente la edificación que constituya su residencia."
    )
    assert _claves(texto, articulo_propio="41 bis") == [
        ("desarrollada", "7", None, "t)"),
        ("desarrollada", "33", None, "4.b)"),
        ("desarrollada", "38", None, ""),
    ]
    assert {r.origen_apartado for r in referencias(texto, articulo_propio="41 bis")} == {"1"}


def test_apartado_de_un_articulo_de_otra_norma_y_de_la_propia() -> None:
    # LIRPF, artículo 33.3.c) y 33.4.a).
    assert _claves(
        "c) Con ocasión de las transmisiones a las que se refiere el apartado 6 del artículo 20 de la Ley 29/1987, "
        "de 18 de diciembre.",
        articulo_propio="33",
    ) == [("ley:29/1987", "20", None, "6")]
    assert _claves("a) A las entidades citadas en el artículo 68.3 de esta Ley.", articulo_propio="33") == [
        ("propia", "68", None, "3")
    ]
    assert _claves("el artículo 20, apartado 6, de la Ley 29/1987") == [("ley:29/1987", "20", None, "6")]
    assert _claves("La letra a) del artículo 25.1 de esta Ley") == [("propia", "25", None, "1.a)")]


def test_remisiones_dentro_del_mismo_articulo() -> None:
    texto = "1. Regla general.\n2. Salvo lo dispuesto en el apartado 1 de este artículo y en el apartado anterior."
    assert _claves(texto, articulo_propio="41 bis") == [("propia", "41 bis", None, "1")]
    texto = "1. Regla.\n2. Excepción.\n3. Lo previsto en el apartado anterior y en la letra b) del apartado 1."
    assert _claves(texto, articulo_propio="35") == [("propia", "35", None, "2"), ("propia", "35", None, "1.b)")]
    # A bare reference to the article being read is not an edge.
    assert _claves("Según el artículo 5.", articulo_propio="5") == []


def test_rangos_y_disposiciones() -> None:
    assert _claves(
        "Lo previsto en los artículos 33 a 36 y en la disposición adicional trigésima tercera de esta Ley."
    ) == [
        ("propia", "33", None, ""),
        ("propia", "34", None, ""),
        ("propia", "35", None, ""),
        ("propia", "36", None, ""),
        ("propia", None, "Disposición adicional trigésima tercera", ""),
    ]
    assert _claves("según la disposición transitoria 18.ª de la LIRPF", propia=False) == [
        ("sigla:LIRPF", None, "Disposición transitoria decimoctava", "")
    ]
    assert disposicion_de("disposición final séptima de la Ley 35/2006") == "Disposición final séptima"
    assert disposicion_de("artículo 7") is None


@pytest.mark.parametrize(
    ("texto", "clave"),
    [
        (
            "artículo 108 del texto refundido de la Ley del Mercado de Valores, aprobado por el Real Decreto Legislativo 4/2015",
            "rdleg:4/2015",
        ),
        ("artículo 33 de la Ley General Tributaria", "materia-ley:general tributaria"),
        (
            "artículo 14 del Reglamento del Impuesto sobre el Valor Añadido",
            "materia-reglamento:impuesto sobre el valor anadido",
        ),
        ("artículo 20 del Real Decreto-ley 8/2014", "rdley:8/2014"),
        ("artículo 42 del Código de Comercio", "nombre:codigo de comercio"),
        ("artículo 41 del RIRPF", "sigla:RIRPF"),
    ],
)
def test_como_nombra_el_texto_la_otra_norma(texto: str, clave: str) -> None:
    assert [r.norma.clave for r in referencias(texto)] == [clave]


def test_la_citada_ley_es_la_ultima_nombrada() -> None:
    assert _claves("El artículo 33 de la Ley 58/2003 y el artículo 5 de la citada Ley.") == [
        ("ley:58/2003", "33", None, ""),
        ("ley:58/2003", "5", None, ""),
    ]


# ------------------------------------------------------------------------------------------------- doctrina


def test_doctrina_con_la_norma_delante_y_detras() -> None:
    normativa = "LIRPF, Ley 35/2006 arts. 33-4-b), 38-1. RIRPF, RD 439/2007 art. 41 bis."
    assert [(r.norma.clave, r.articulo, r.apartado, r.forma) for r in referencias_doctrina(normativa)] == [
        ("ley:35/2006", "33", "4.b)", "encabezado"),
        ("ley:35/2006", "38", "1", "encabezado"),
        ("rd:439/2007", "41 bis", "", "encabezado"),
    ]
    cuerpo = "El artículo 38.1 de la Ley del Impuesto exige reinvertir. Según el artículo 5, nada."
    # «la Ley del Impuesto» is the document's main law; an article with no norm is dropped in doctrine.
    principal = norma_principal("Ley 35/2006, de 28 de noviembre, del Impuesto sobre la Renta, artículo 68.")
    assert principal == NormaRef("ley:35/2006", "Ley 35/2006")
    assert [(r.norma.clave, r.articulo, r.apartado) for r in referencias_doctrina(cuerpo, principal=principal)] == [
        ("ley:35/2006", "38", "1")
    ]
    # Prose is not a header: «la Ley 35/2006 y al artículo 5 de este» attaches nothing to the law.
    assert referencias_doctrina("conforme a la Ley 35/2006 y al artículo 5 de este") == []


# ---------------------------------------------------------------------------------------------- vocabulario


def test_ordinales_y_titulos_canonicos() -> None:
    assert [ordinal_femenino(n) for n in (1, 13, 18, 20, 33)] == [
        "primera",
        "decimotercera",
        "decimoctava",
        "vigésima",
        "trigésima tercera",
    ]
    # The BOE spells the same provision three ways.
    assert (
        titulo_canonico("Disposición adicional vigésimo sexta")
        == titulo_canonico("Disposición adicional vigésima sexta")
        == "disposicion adicional vigesima sexta"
    )
    assert titulo_canonico("Disposición transitoria vigesimoprimera") == "disposicion transitoria vigesima primera"


# ------------------------------------------------------------------------------------------------ catálogo


@pytest.fixture
def catalogo() -> Catalogo:
    return Catalogo.de(
        [
            FichaNorma.desde_titulo(
                LIRPF,
                "Ley 35/2006, de 28 de noviembre, del Impuesto sobre la Renta de las Personas Físicas y de "
                "modificación parcial de las leyes de los Impuestos sobre Sociedades, sobre la Renta de no Residentes "
                "y sobre el Patrimonio",
            ),
            FichaNorma.desde_titulo(
                RIRPF,
                "Real Decreto 439/2007, de 30 de marzo, por el que se aprueba el Reglamento del Impuesto sobre la "
                "Renta de las Personas Físicas y se modifica el Reglamento de Planes y Fondos de Pensiones, aprobado "
                "por Real Decreto 304/2004, de 20 de febrero",
            ),
            FichaNorma.desde_titulo("BOE-A-2003-23186", "Ley 58/2003, de 17 de diciembre, General Tributaria"),
            FichaNorma.desde_titulo(
                "BOE-A-1992-28740", "Ley 37/1992, de 28 de diciembre, del Impuesto sobre el Valor Añadido"
            ),
        ]
    )


def test_el_titulo_dice_rango_numero_materia_y_desarrollo(catalogo: Catalogo) -> None:
    lirpf, rirpf = catalogo.ficha(LIRPF), catalogo.ficha(RIRPF)
    assert lirpf is not None and rirpf is not None
    assert (lirpf.rango, lirpf.numero, lirpf.materia, lirpf.sigla) == (
        "ley",
        "35/2006",
        "impuesto sobre la renta de las personas fisicas",
        "LIRPF",
    )
    assert (rirpf.rango, rirpf.reglamento_de) == ("rd", "impuesto sobre la renta de las personas fisicas")
    assert catalogo.desarrolla(RIRPF) == LIRPF
    assert catalogo.desarrolla(LIRPF) is None
    assert catalogo.reglamentos_de(LIRPF) == [RIRPF]


@pytest.mark.parametrize(
    ("clave", "origen", "esperado"),
    [
        ("propia", RIRPF, RIRPF),
        ("desarrollada", RIRPF, LIRPF),  # «la Ley del Impuesto» said by the regulation
        ("desarrollada", LIRPF, LIRPF),  # … and by the tax law itself
        ("ley:35/2006", RIRPF, LIRPF),
        ("rd:439/2007", LIRPF, RIRPF),
        ("sigla:LIRPF", "", LIRPF),
        ("materia-ley:general tributaria", LIRPF, "BOE-A-2003-23186"),
        ("materia-ley:impuesto sobre el valor anadido en relacion con", LIRPF, "BOE-A-1992-28740"),
        ("materia-reglamento:impuesto", LIRPF, RIRPF),  # «el Reglamento del Impuesto» said by the law
        ("ley:29/1987", LIRPF, None),  # not in the index
        ("boe:BOE-A-1885-6627", LIRPF, "BOE-A-1885-6627"),  # an explicit link needs no catalog
    ],
)
def test_resolucion_de_la_norma(catalogo: Catalogo, clave: str, origen: str, esperado: str | None) -> None:
    assert catalogo.resolver(NormaRef(clave), origen=origen) == esperado
