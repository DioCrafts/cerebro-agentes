"""``leer_norma``: una ley entera, un título, un capítulo o sus disposiciones de una vez, en la redacción de una
fecha, con la estructura y los [F#] intactos, y un tope que se dice cuando recorta.

Contra un índice SQLite real con una ley inventada escrita a mano (versiones, artículos derogados, artículos que
aún no existían, una redacción futura y capítulos con el mismo número en dos títulos).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

pytest.importorskip("sqlite_vec")

from asistente.conocimiento.indice.almacen import IndiceLance, Precepto  # noqa: E402
from asistente.conocimiento.indice.buscador import LanceCorpusSearcher  # noqa: E402
from asistente.nucleo.agent.evidence import EvidenceLedger  # noqa: E402
from asistente.nucleo.agent.lectura_completa import LEER_NORMA_TOOL, Lectura, leer_norma  # noqa: E402
from asistente.nucleo.agent.providers.base import ToolCall  # noqa: E402
from asistente.nucleo.agent.tools import Toolbox  # noqa: E402
from .fakes import FakeSearcher  # noqa: E402

HOY = date(2026, 11, 29)
NORMA = "BOE-A-2099-7"
PRELIMINAR = "TÍTULO PRELIMINAR. Objeto"
T1 = "TÍTULO I. Hecho imponible"
T1C1 = "CAPÍTULO I. Disposiciones generales"
T1C2 = "CAPÍTULO II. Exenciones"
T2 = "TÍTULO II. Cuota"
T2C1 = "CAPÍTULO I. Escala"


def _p(bloque: str, titulo: str, rotulo: str, texto: str, desde: str, hasta: str | None = None, **kw) -> Precepto:
    return Precepto(
        norma_id=NORMA,
        bloque_id=bloque,
        titulo=titulo,
        rotulo=rotulo,
        texto=texto,
        vigente_desde=desde,
        vigente_hasta=hasta,
        sigla="LPR",
        norma_titulo="Ley 7/2099, de 1 de enero, de prueba",
        **kw,
    )


def _articulo(n: str, orden: int, jerarquia: tuple[str, ...], rotulo: str, texto: str, desde: str, **kw) -> Precepto:
    return _p(
        f"a{n.replace(' ', '')}",
        f"Artículo {n}",
        f"Artículo {n}. {rotulo}.",
        texto,
        desde,
        numero=n,
        orden=orden,
        jerarquia=jerarquia,
        **kw,
    )


PRECEPTOS = [
    _articulo("1", 1, (PRELIMINAR,), "Objeto", "Esta Ley regula el impuesto de prueba.", "2020-01-01"),
    _articulo(
        "2",
        2,
        (T1, T1C1),
        "Tipo",
        "1. El tipo es el 10 por ciento.\n2. Se aplica al año natural.",
        "2020-01-01",
        hasta="2023-01-01",
    ),
    _articulo(
        "2", 2, (T1, T1C1), "Tipo", "1. El tipo es el 15 por ciento.\n2. Se aplica al año natural.", "2023-01-01"
    ),
    _articulo("3", 3, (T1, T1C1), "Sujetos", "Son sujetos las personas físicas residentes.", "2020-01-01"),
    _articulo(
        "4", 4, (T1, T1C2), "Exención antigua", "Están exentas las becas públicas.", "2020-01-01", hasta="2024-01-01"
    ),
    _articulo("4", 4, (T1, T1C2), "Exención antigua", "(Derogado)", "2024-01-01", sin_contenido=True),
    _articulo("4 bis", 5, (T1, T1C2), "Exención nueva", "Están exentos los premios científicos.", "2025-01-01"),
    _articulo(
        "5",
        6,
        (T2, T2C1),
        "Escala",
        "La escala es la del anexo, del 9 al 24 por ciento.",
        "2020-01-01",
        hasta="2030-01-01",
    ),
    _articulo("5", 6, (T2, T2C1), "Escala", "La escala es la del anexo, del 8 al 25 por ciento.", "2030-01-01"),
    _p(
        "da1",
        "Disposición adicional primera",
        "Disposición adicional primera. Informe anual.",
        "El Gobierno informará cada año.",
        "2020-01-01",
        orden=7,
    ),
    _p(
        "dt1",
        "Disposición transitoria primera",
        "Disposición transitoria primera. Régimen transitorio de becas.",
        "Las becas concedidas antes de 2024 siguen exentas.",
        "2024-01-01",
        orden=8,
    ),
    _p(
        "df1",
        "Disposición final única",
        "Disposición final única. Entrada en vigor.",
        "Esta Ley entra en vigor el 1 de enero de 2020.",
        "2020-01-01",
        orden=9,
    ),
]


@pytest.fixture
def buscador(tmp_path: Path) -> LanceCorpusSearcher:
    indice = IndiceLance(tmp_path / "indice.sqlite")
    indice.guardar_preceptos("ley.boe.xml", PRECEPTOS)
    return LanceCorpusSearcher(indice, None, hibrido=False, usar_reranker=False)


def _leer(buscador: LanceCorpusSearcher, ledger: EvidenceLedger | None = None, **arguments) -> Lectura:
    return leer_norma(
        {"norma": "LPR", **arguments},
        buscador=buscador,
        ledger=ledger if ledger is not None else EvidenceLedger(),
        hoy=HOY,
    )


# --------------------------------------------------------------------------- #
# Registro en la caja de herramientas
# --------------------------------------------------------------------------- #


def test_se_ofrece_junto_a_la_lectura_por_articulos_y_solo_con_ella(buscador: LanceCorpusSearcher) -> None:
    caja = Toolbox(searcher=buscador, ledger=EvidenceLedger(), modulos=())
    nombres = [s.name for s in caja.specs()]
    assert nombres[:3] == ["buscar_fuentes", "leer_articulo", "indice_norma"]
    # Va en el bloque de lectura por artículos, después de las herramientas de navegación del grafo.
    assert "leer_norma" in nombres
    resultado = caja.execute(ToolCall(id="c1", name="leer_norma", arguments={"norma": "LPR", "titulo": "II"}))
    assert not resultado.is_error and "Artículo 5. Escala." in resultado.content

    sin_articulos = Toolbox(searcher=FakeSearcher([]), ledger=EvidenceLedger(), modulos=())
    assert "leer_norma" not in [s.name for s in sin_articulos.specs()]
    assert sin_articulos.execute(ToolCall(id="c2", name="leer_norma", arguments={"norma": "LPR"})).is_error


def test_la_descripcion_lleva_la_guia_de_uso() -> None:
    guia = LEER_NORMA_TOOL.description
    for pista in ("indice_norma", "leer_articulo", "buscar_fuentes", "caché", "[F#]", "31 de diciembre"):
        assert pista in guia
    assert LEER_NORMA_TOOL.input_schema["required"] == ["norma"]


# --------------------------------------------------------------------------- #
# Ámbito y estructura
# --------------------------------------------------------------------------- #


def test_un_titulo_sale_entero_en_orden_con_sus_encabezados_y_un_fragmento_citable_por_precepto(
    buscador: LanceCorpusSearcher,
) -> None:
    ledger = EvidenceLedger()
    lectura = _leer(buscador, ledger, titulo="Título I")
    assert not lectura.es_error
    texto = lectura.contenido
    assert texto.startswith("LPR — Ley 7/2099, de 1 de enero, de prueba (BOE-A-2099-7)")
    assert "Ámbito: título I. Redacción vigente el 2026-11-29 (hoy)." in texto
    assert "https://www.boe.es/buscar/act.php?id=BOE-A-2099-7" in texto
    orden = [
        texto.index(t)
        for t in (
            f"# {T1}",
            f"## {T1C1}",
            "Artículo 2. Tipo.",
            "Artículo 3.",
            f"## {T1C2}",
            "Artículo 4.",
            "Artículo 4 bis.",
        )
    ]
    assert orden == sorted(orden)
    assert "[F1] Artículo 2. Tipo. (rige desde 2023-01-01)\n1. El tipo es el 15 por ciento.\n2. Se aplica" in texto
    assert "Artículo 4. Exención antigua. (sin contenido desde el 2024-01-01)" in texto
    assert "Artículo 1." not in texto and "Artículo 5." not in texto and T2 not in texto
    # Tres preceptos con texto, tres fragmentos: el derogado no es una fuente citable.
    assert len(ledger) == 3 and ledger.get("F3").locator.endswith("#a4bis")
    assert lectura.resumen == "LPR, título I: 4 preceptos, ~" + lectura.resumen.split("~")[1]
    assert lectura.resumen.endswith("; F1–F3")


@pytest.mark.parametrize("titulo", ["I", "1", "título i", "TÍTULO I"])
def test_el_titulo_se_puede_pedir_en_romanos_arabigos_o_con_su_nombre(buscador, titulo: str) -> None:
    assert "Ámbito: título I." in _leer(buscador, titulo=titulo).contenido


def test_el_titulo_preliminar_y_un_capitulo_concreto(buscador: LanceCorpusSearcher) -> None:
    assert "Artículo 1. Objeto." in _leer(buscador, titulo="preliminar").contenido
    capitulo = _leer(buscador, titulo="I", capitulo="2").contenido
    assert "Ámbito: título I, capítulo II." in capitulo
    assert "Artículo 4 bis." in capitulo and "Artículo 2." not in capitulo


def test_un_capitulo_que_se_repite_en_dos_titulos_pide_el_titulo(buscador: LanceCorpusSearcher) -> None:
    lectura = _leer(buscador, capitulo="I")
    assert lectura.es_error and "varios títulos (I, II)" in lectura.contenido and "`titulo`" in lectura.contenido


def test_las_disposiciones_por_clases(buscador: LanceCorpusSearcher) -> None:
    transitorias = _leer(buscador, disposiciones="transitorias").contenido
    assert "# DISPOSICIONES TRANSITORIAS\n[F1] Disposición transitoria primera." in transitorias
    assert "Disposición adicional" not in transitorias
    todas = _leer(buscador, disposiciones="todas").contenido
    orden = [todas.index(f"# DISPOSICIONES {c}") for c in ("ADICIONALES", "TRANSITORIAS", "FINALES")]
    assert orden == sorted(orden)
    mezcla = _leer(buscador, titulo="I", disposiciones="finales")
    assert mezcla.es_error and "no están dentro de ningún título" in mezcla.contenido


def test_la_norma_entera_sin_ambito(buscador: LanceCorpusSearcher) -> None:
    lectura = _leer(buscador)
    assert "Ámbito: la norma entera." in lectura.contenido and "LECTURA RECORTADA" not in lectura.contenido
    assert "Artículo 1." in lectura.contenido and "Disposición final única." in lectura.contenido


def test_errores_que_orientan(buscador: LanceCorpusSearcher) -> None:
    desconocida = leer_norma({"norma": "LIVA"}, buscador=buscador, ledger=EvidenceLedger(), hoy=HOY)
    assert desconocida.es_error and "LIVA" in desconocida.contenido
    vacio = _leer(buscador, titulo="IX")
    assert vacio.es_error and f"- {T1}" in vacio.contenido and "indice_norma" in vacio.contenido
    assert _leer(buscador, fecha="ayer").es_error
    assert leer_norma({}, buscador=buscador, ledger=EvidenceLedger(), hoy=HOY).es_error


# --------------------------------------------------------------------------- #
# Vigencia
# --------------------------------------------------------------------------- #


def test_en_una_fecha_pasada_da_la_redaccion_de_entonces(buscador: LanceCorpusSearcher) -> None:
    texto = _leer(buscador, titulo="I", fecha="2022").contenido
    assert "Redacción vigente el 2022-12-31; NO es necesariamente la de hoy." in texto
    assert "Artículo 2. Tipo. (rigió 2020-01-01→2023-01-01)\n1. El tipo es el 10 por ciento." in texto
    assert "Están exentas las becas públicas." in texto and "sin contenido" not in texto
    assert "Artículo 4 bis." not in texto
    assert "1 preceptos del ámbito aún no existían el 2022-12-31" in texto
    assert "redacción posterior al 2022-12-31" in texto


def test_hoy_avisa_de_la_redaccion_que_aun_no_esta_en_vigor(buscador: LanceCorpusSearcher) -> None:
    texto = _leer(buscador, titulo="II").contenido
    assert "del 9 al 24 por ciento" in texto and "del 8 al 25" not in texto
    assert "1 preceptos del ámbito tienen una redacción posterior al 2026-11-29 que aún no está en vigor" in texto
    assert "del 8 al 25 por ciento" in _leer(buscador, titulo="II", fecha="2030-06-30").contenido


def test_cita_con_el_mismo_identificador_que_leer_articulo(buscador: LanceCorpusSearcher) -> None:
    caja = Toolbox(searcher=buscador, ledger=EvidenceLedger(), modulos=())
    suelto = caja.execute(ToolCall(id="c1", name="leer_articulo", arguments={"norma": "LPR", "articulo": "3"}))
    assert suelto.content.startswith("[F1]")
    entera = caja.execute(ToolCall(id="c2", name="leer_norma", arguments={"norma": "LPR", "titulo": "I"}))
    assert "[F1] Artículo 3. Sujetos." in entera.content and "[F2] Artículo 2. Tipo." in entera.content


def test_la_misma_lectura_da_los_mismos_bytes(buscador: LanceCorpusSearcher) -> None:
    # Lo que la caché de prompts necesita: nada variable (horas, ids aleatorios) en el texto leído.
    assert _leer(buscador, titulo="I").contenido == _leer(buscador, titulo="I").contenido


# --------------------------------------------------------------------------- #
# Tope de tokens
# --------------------------------------------------------------------------- #


@pytest.fixture
def buscador_largo(tmp_path: Path) -> LanceCorpusSearcher:
    """Seis artículos de unos 1.200 tokens cada uno en dos títulos."""
    largos = [
        _articulo(
            str(n),
            n,
            (T1 if n <= 3 else T2,),
            f"Largo {n}",
            f"Texto del artículo {n}. " + "Párrafo largo. " * 240,
            "2020-01-01",
        )
        for n in range(1, 7)
    ]
    indice = IndiceLance(tmp_path / "largo.sqlite")
    indice.guardar_preceptos("largo.boe.xml", largos)
    return LanceCorpusSearcher(indice, None, hibrido=False, usar_reranker=False)


def test_si_no_cabe_corta_entre_preceptos_y_lo_dice_al_principio_y_al_final(buscador_largo) -> None:
    ledger = EvidenceLedger()
    lectura = leer_norma({"norma": "LPR"}, buscador=buscador_largo, ledger=ledger, hoy=HOY, tope=4_000)
    texto = lectura.contenido
    assert texto.startswith("LECTURA RECORTADA por el tope de 4.000 tokens: se muestran 2 de 6 preceptos.")
    assert "Falta desde «Artículo 3. Largo 3.» hasta «Artículo 6. Largo 6.»" in texto
    assert texto.rstrip().endswith("o lee artículos sueltos con leer_articulo.")
    assert f"Partes sin leer: {T1}; {T2}." in texto
    # Cada precepto mostrado va entero, y solo los mostrados entran en el libro de evidencias.
    assert texto.count("Párrafo largo.") == 2 * 240 and len(ledger) == 2
    assert lectura.resumen.endswith("(recortada, faltan 4); F1–F2")


def test_el_modelo_puede_bajar_el_tope_pero_no_subirlo(buscador_largo, monkeypatch) -> None:
    from asistente.plataforma import settings

    monkeypatch.setattr(settings, "LECTURA_COMPLETA_MAX_TOKENS", 4_000, raising=False)
    subir = leer_norma({"norma": "LPR", "max_tokens": 10**9}, buscador=buscador_largo, ledger=EvidenceLedger(), hoy=HOY)
    assert "por el tope de 4.000 tokens" in subir.contenido
    bajar = leer_norma({"norma": "LPR", "max_tokens": 2_500}, buscador=buscador_largo, ledger=EvidenceLedger(), hoy=HOY)
    assert "por el tope de 2.500 tokens: se muestran 1 de 6" in bajar.contenido


def test_un_precepto_mayor_que_el_tope_remite_a_leer_articulo(buscador_largo) -> None:
    lectura = leer_norma({"norma": "LPR"}, buscador=buscador_largo, ledger=EvidenceLedger(), hoy=HOY, tope=1_000)
    assert not lectura.es_error and "(Artículo 1. Largo 1.) ya pasa del tope de 1.000 tokens" in lectura.contenido
    assert "leer_articulo" in lectura.contenido
