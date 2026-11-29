"""The audited calculator and the fixed-rate loan: typed inputs, provenance of every operand, and their figures
through the figures gate. No model is called: the specialists run on scripted providers."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import logging
from typing import Any

import pytest

from asistente.ambitos.hipoteca import MODULO as HIPOTECA
from asistente.ambitos.suscripciones import MODULO as SUSCRIPCIONES
from asistente.nucleo.agent.evidence import EvidenceLedger
from asistente.nucleo.agent.procedencia import ProcedenciaCifras, auditar_cifras
from asistente.nucleo.calculo.esquemas import EntradaAritmetica, EntradaPrestamo, esquema_herramienta
from asistente.nucleo.calculo.herramientas import (
    ARITMETICA,
    PRESTAMO,
    SPEC_ARITMETICA,
    SPEC_PRESTAMO,
    CalculadoraCerebro,
    ejecutar_aritmetica,
    ejecutar_prestamo,
)
from asistente.nucleo.calculo.operaciones import CalculoError, calcular_prestamo, leer_decimal
from asistente.nucleo.cerebro.colaboracion import Despachador, EspecialistaDeModulo, revisar_cifras
from asistente.nucleo.cerebro.colaboracion.modulos import cifra_de_herramienta
from asistente.nucleo.cerebro.contrato import Encargo, InformeEspecialista
from tests.cerebro.colaboracion.fakes import ProveedorGuion, cifra, herramientas, texto, turno

D = Decimal
USUARIO_SUSC = "Netflix 13,99, Spotify 10,99, HBO 9,99, gimnasio 39,90 al mes, ¿cuánto gasto al año?"
USUARIO = ProcedenciaCifras(textos_usuario=[USUARIO_SUSC])
SUSCRIPCIONES_PASOS = {
    "pasos": [
        {
            "nombre": "mes",
            "concepto": "gasto total al mes",
            "operacion": "sumar",
            "operandos": [
                {"valor": 13.99, "unidad": "EUR/mes", "origen": "usuario"},
                {"valor": "10,99", "unidad": "EUR/mes", "origen": "usuario"},
                {"valor": "9.99", "unidad": "EUR/mes", "origen": "usuario"},
                {"valor": 39.90, "unidad": "EUR/mes", "origen": "usuario"},
            ],
        },
        {"nombre": "ano", "concepto": "gasto total al año", "operacion": "anualizar", "operandos": [{"paso": "mes"}]},
    ]
}
USUARIO_HIPOTECA = "hipoteca 180.000 € al 3,2 % a 25 años, ¿amortizo 20.000 € en cuota o plazo?"
HIPOTECA_ARGS = {"capital_eur": "180.000", "tipo_anual_pct": "3,2", "plazo_anos": 25, "amortizacion_eur": 20000}


def valores(resultado: Any) -> dict[str, Decimal]:
    return {c.concepto: c.valor for c in resultado.cifras}


def un_paso(operacion: str, *operandos: dict[str, Any], decimales: int = 2) -> dict[str, Any]:
    return {
        "pasos": [
            {
                "nombre": "r",
                "concepto": "resultado",
                "operacion": operacion,
                "operandos": list(operandos),
                "decimales": decimales,
            }
        ]
    }


def v(valor: Any, unidad: str | None = "EUR") -> dict[str, Any]:
    """An operand typed by the user (no provenance object: the direct-call path, the user's own arguments)."""
    return {"valor": valor, "unidad": unidad} if unidad else {"valor": valor, "origen": "constante", "motivo": "factor"}


# --- numbers in --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [(13.99, "13.99"), ("13,99", "13.99"), ("180.000", "180000"), ("1.234,56 €", "1234.56"), ("3.2", "3.2"), (7, "7")],
)
def test_numbers_are_read_exactly(entrada: Any, esperado: str) -> None:
    assert leer_decimal(entrada, "x") == D(esperado)


@pytest.mark.parametrize("entrada", ["2+2", "__import__('os')", None, True, "1e400", float("inf"), [1]])
def test_nothing_is_evaluated(entrada: Any) -> None:
    with pytest.raises(CalculoError):
        leer_decimal(entrada, "x")


# --- typed schemas -----------------------------------------------------------------------------------------------


def _objetos(nodo: Any) -> list[dict[str, Any]]:
    if isinstance(nodo, list):
        return [o for n in nodo for o in _objetos(n)]
    if not isinstance(nodo, dict):
        return []
    return ([nodo] if nodo.get("type") == "object" else []) + [o for n in nodo.values() for o in _objetos(n)]


@pytest.mark.parametrize(("spec", "modelo"), [(SPEC_ARITMETICA, EntradaAritmetica), (SPEC_PRESTAMO, EntradaPrestamo)])
def test_the_schemas_are_generated_from_the_validators_and_closed(spec: Any, modelo: Any) -> None:
    assert spec.input_schema == esquema_herramienta(modelo)
    objetos = _objetos(spec.input_schema)
    assert objetos and all(o["additionalProperties"] is False for o in objetos)
    assert "$ref" not in str(spec.input_schema) and "$defs" not in spec.input_schema


def test_every_amount_states_its_unit() -> None:
    operando = SPEC_ARITMETICA.input_schema["properties"]["pasos"]["items"]["properties"]["operandos"]["items"]
    assert "EUR/mes" in operando["properties"]["unidad"]["enum"]
    assert set(SPEC_PRESTAMO.input_schema["properties"]) >= {"capital_eur", "tipo_anual_pct", "amortizacion_eur"}


@pytest.mark.parametrize(
    "args",
    [
        {"pasos": []},
        {"pasos": [{"nombre": "r", "concepto": "x", "operacion": "sumar", "operandos": [{}]}]},
        {"pasos": [{"nombre": "r", "concepto": "x", "operacion": "sumar", "operandos": [{"valor": 1, "cifra": "C1"}]}]},
        {"pasos": [{"nombre": "r", "concepto": "x", "operacion": "elevar", "operandos": [{"valor": 1}]}]},
        {"pasos": [{"nombre": "r", "concepto": "x", "operacion": "sumar", "operandos": [{"paso": "luego"}]}]},
        {"pasos": [{"nombre": "r", "concepto": "x", "operacion": "sumar", "operandos": [{"valor": 1}]}], "extra": 1},
        un_paso("multiplicar", v(1), {"valor": 2, "origen": "constante"}),  # a constant needs its reason
        un_paso("sumar", v("os.system"), v(1)),
    ],
)
def test_bad_arguments_are_errors_not_exceptions(args: dict[str, Any]) -> None:
    r = ejecutar_aritmetica(args)
    assert r.es_error and r.contenido.startswith("No he podido calcular")


# --- audited arithmetic ------------------------------------------------------------------------------------------


def test_the_subscriptions_question_gives_898_44_a_year() -> None:
    r = ejecutar_aritmetica(SUSCRIPCIONES_PASOS, procedencia=USUARIO)
    assert not r.es_error, r.contenido
    assert valores(r) == {"gasto total al mes": D("74.87"), "gasto total al año": D("898.44")}
    assert {c.unidad for c in r.cifras} == {"EUR/mes", "EUR/año"}
    # The audit trail: the formula of each step, the origin of each operand and the assumptions.
    assert "ano = «mes» (74,87 €/mes) × 12 = 898,44 €/año" in r.contenido
    assert "13,99 €/mes: dato del usuario" in r.contenido and "factor 12" in r.contenido


@pytest.mark.parametrize(
    ("operacion", "operandos", "valor", "unidad"),
    [
        ("restar", [v(100), v("30,5")], "69.50", "EUR"),
        ("multiplicar", [v("10,005"), v(3, None)], "30.02", "EUR"),
        ("dividir", [v(100), v(3, None)], "33.33", "EUR"),
        ("dividir", [v(50), v(200)], "0.25", None),
        ("porcentaje", [v(1200), v(21, "%")], "252.00", "EUR"),
        ("variacion_porcentual", [v(80), v(100)], "25.00", "%"),
        ("anualizar", [v(50, "EUR/mes")], "600.00", "EUR/año"),
        ("mensualizar", [v(400, "EUR/año")], "33.33", "EUR/mes"),
        ("prorratear", [v(365, "EUR/año"), v(90, "dias"), v(365, "dias")], "90.00", "EUR/año"),
        ("minimo", [v(812, "EUR/año"), v(799, "EUR/año")], "799.00", "EUR/año"),
        ("maximo", [v("12,5", "%"), v(9, "%")], "12.50", "%"),
    ],
)
def test_each_operation(operacion: str, operandos: list[dict[str, Any]], valor: str, unidad: str | None) -> None:
    r = ejecutar_aritmetica(un_paso(operacion, *operandos))
    assert not r.es_error, r.contenido
    (resultado,) = r.cifras
    assert (resultado.valor, resultado.unidad) == (D(valor), unidad)


@pytest.mark.parametrize(
    ("operacion", "operandos", "motivo"),
    [
        ("sumar", [v(50, "EUR/mes"), v(600, "EUR/año")], "anualizar"),
        ("sumar", [v(50), v(21, "%")], "misma unidad"),
        ("porcentaje", [v(100), v(21)], "en %"),
        ("multiplicar", [v(2), v(3)], "como mucho un operando"),
        ("dividir", [v(1), v(0, None)], "cero"),
        ("variacion_porcentual", [v(0), v(5)], "es 0"),
        ("anualizar", [v(50, "EUR/año")], "convierte EUR/mes"),
        ("prorratear", [v(100), v(40, "dias"), v(30, "dias")], "entre 0 y el total"),
        ("restar", [v(1), v(2), v(3)], "necesita 2 operandos"),
    ],
)
def test_units_and_arity_are_checked(operacion: str, operandos: list[dict[str, Any]], motivo: str) -> None:
    r = ejecutar_aritmetica(un_paso(operacion, *operandos))
    assert r.es_error and motivo in r.contenido, r.contenido


def test_rounding_is_half_up_and_the_next_step_uses_the_rounded_value() -> None:
    r = ejecutar_aritmetica(un_paso("mensualizar", v(100, "EUR/año"), decimales=4))
    assert valores(r)["resultado"] == D("8.3333")
    cadena = {
        "pasos": [
            {"nombre": "a", "concepto": "a", "operacion": "dividir", "operandos": [v(10), v(3, None)]},
            {"nombre": "b", "concepto": "b", "operacion": "multiplicar", "operandos": [{"paso": "a"}, v(3, None)]},
        ]
    }
    # 10 / 3 = 3,33 (shown) and 3,33 × 3 = 9,99: the trail adds up on paper.
    assert valores(ejecutar_aritmetica(cadena)) == {"a": D("3.33"), "b": D("9.99")}


# --- provenance of the operands ----------------------------------------------------------------------------------


def test_a_figure_computed_in_the_models_head_cannot_be_laundered() -> None:
    """The model added 1.500 + 850 by itself and asks the calculator to «sum» 2.350: refused, nothing produced."""
    turno_cifras = [cifra("C1", "hipoteca", "ahorro anual", "1500", "EUR/año"), cifra("C2", "fiscal", "ahorro", "850")]
    procedencia = ProcedenciaCifras(textos_usuario=["¿cuánto ahorro en total?"], cifras=turno_cifras)
    r = ejecutar_aritmetica(un_paso("sumar", v(2350), v(0)), procedencia=procedencia)
    assert r.es_error and r.cifras == ()
    assert "no sale de ninguna herramienta" in r.contenido and "C#" in r.contenido


def test_operands_by_id_carry_their_unit_and_origin() -> None:
    turno_cifras = [
        cifra("C1", "hipoteca", "ahorro de intereses al año", "1500", "EUR/año", fragment="F1"),
        cifra("C2", "fiscal", "ahorro en la declaración", "850", "EUR/año", fragment="F2"),
    ]
    procedencia = ProcedenciaCifras(cifras=turno_cifras)
    r = ejecutar_aritmetica(un_paso("sumar", {"cifra": "C1"}, {"cifra": "C2"}), procedencia=procedencia)
    assert not r.es_error, r.contenido
    assert r.cifras[0].valor == D("2350.00") and r.cifras[0].unidad == "EUR/año"
    assert "C1 (1.500,00 €/año) + C2 (850,00 €/año)" in r.contenido
    assert "- C1: " in r.contenido and "(hipoteca), F1" in r.contenido
    falta = ejecutar_aritmetica(un_paso("sumar", {"cifra": "C1"}, {"cifra": "C9"}), procedencia=procedencia)
    assert falta.es_error and "C9" in falta.contenido


def test_a_value_is_accepted_from_a_tool_figure_the_users_words_or_a_cited_source() -> None:
    ledger = EvidenceLedger()
    ledger.register(text="La deducción es del 15 % de las cantidades satisfechas.", metadata={"source": "BOE-A-1"})
    procedencia = ProcedenciaCifras(
        textos_usuario=["pagué 9.040 € de hipoteca"],
        cifras=[cifra("C1", "hipoteca", "intereses", "4210.55", "EUR")],
        ledger=ledger,
    )
    bien = ejecutar_aritmetica(
        un_paso("porcentaje", {"valor": "9.040", "unidad": "EUR"}, {"valor": 15, "unidad": "%", "origen": "F1"}),
        procedencia=procedencia,
    )
    assert not bien.es_error, bien.contenido
    assert bien.cifras[0].valor == D("1356.00") and "literal de la fuente F1" in bien.contenido
    de_herramienta = ejecutar_aritmetica(un_paso("sumar", v("4210.55"), v(9040)), procedencia=procedencia)
    assert not de_herramienta.es_error, de_herramienta.contenido
    otra_cifra = ejecutar_aritmetica(
        un_paso("porcentaje", v(9040), {"valor": 20, "unidad": "%", "origen": "F1"}), procedencia=procedencia
    )
    assert otra_cifra.es_error and "F1 no contiene la cifra 20" in otra_cifra.contenido


def test_without_a_turn_the_arguments_are_the_users_own() -> None:
    """Run directly (the API, the MCP server): no provenance object, the caller is the user."""
    assert not ejecutar_aritmetica(un_paso("sumar", v(2350), v(1))).es_error


# --- loans -------------------------------------------------------------------------------------------------------


def test_the_mortgage_question() -> None:
    r = ejecutar_prestamo(HIPOTECA_ARGS, procedencia=ProcedenciaCifras(textos_usuario=[USUARIO_HIPOTECA]))
    assert not r.es_error, r.contenido
    v_ = valores(r)
    assert v_["cuota mensual"] == D("872.42")
    assert v_["número de cuotas"] == 300
    assert v_["reducir cuota: nueva cuota mensual"] == D("775.49")
    assert v_["reducir plazo: cuotas menos"] == 47
    assert v_["reducir plazo: intereses ahorrados"] > v_["reducir cuota: intereses ahorrados"] > 0
    assert v_["diferencia de intereses ahorrados (plazo − cuota)"] == (
        v_["reducir plazo: intereses ahorrados"] - v_["reducir cuota: intereses ahorrados"]
    )
    assert "Tipo fijo del 3,20 %" in r.contenido and "Sin comisiones" in r.contenido
    assert "capital: dato del usuario" in r.contenido


def test_a_loan_with_an_invented_capital_is_refused() -> None:
    r = ejecutar_prestamo(
        {**HIPOTECA_ARGS, "capital_eur": "175.000"}, procedencia=ProcedenciaCifras(textos_usuario=[USUARIO_HIPOTECA])
    )
    assert r.es_error and "175000" in r.contenido


def test_the_loan_reuses_the_mortgage_engine() -> None:
    from asistente.ambitos.hipoteca.calculo import cuota_francesa

    r = calcular_prestamo(D(100000), D(3), 240, hoy=date(2026, 1, 1))
    assert r.lineas[0].valor == cuota_francesa(D(100000), D(3), 240)
    r0 = calcular_prestamo(D(12000), D(0), 12, hoy=date(2026, 1, 1))
    assert [x.valor for x in r0.lineas[:2]] == [D("1000.00"), D("0.00")]


def test_repaying_after_some_instalments_and_the_schedule() -> None:
    r = calcular_prestamo(
        D(180000), D("3.2"), 300, amortizacion=D(20000), tras_cuota=12, filas_cuadro=3, hoy=date(2026, 1, 1)
    )
    v_ = {x.concepto: x.valor for x in r.lineas}
    assert v_["capital pendiente antes de amortizar"] == D("175221.27")
    assert v_["cuota 1: intereses"] == D("480.00")
    assert v_["cuota 1: capital amortizado"] == D("392.42")
    assert "año 1: capital pendiente al final" in v_
    assert len(r.lineas) <= 60


def test_repaying_everything_cancels_the_loan() -> None:
    r = calcular_prestamo(D(10000), D(5), 24, amortizacion=D(50000), hoy=date(2026, 1, 1))
    v_ = {x.concepto: x.valor for x in r.lineas}
    assert v_["reducir plazo: intereses ahorrados"] == v_["intereses totales"]


@pytest.mark.parametrize(
    "args",
    [
        {"capital_eur": 0, "tipo_anual_pct": 3, "plazo_meses": 12},
        {"capital_eur": 1000, "tipo_anual_pct": 40, "plazo_meses": 12},
        {"capital_eur": 1000, "tipo_anual_pct": 3},
        {"capital_eur": 1000, "tipo_anual_pct": 3, "plazo_meses": 12, "plazo_anos": 2},
        {"capital_eur": 1000, "tipo_anual_pct": 3, "plazo_meses": 12, "tras_cuota": 12},
        {"capital": 1000, "tipo_anual_pct": 3, "plazo_meses": 12},
    ],
)
def test_bad_loans_are_errors(args: dict[str, Any]) -> None:
    assert ejecutar_prestamo(args).es_error


# --- availability ------------------------------------------------------------------------------------------------


def test_the_specialists_have_the_tools() -> None:
    from asistente.ambitos.ayudas.modulo import MODULO as AYUDAS
    from asistente.ambitos.luz.modulo import MODULO as LUZ
    from asistente.nucleo.modulos.registro import problemas_de

    for modulo in (SUSCRIPCIONES, HIPOTECA, LUZ, AYUDAS):
        assert f"{modulo.clave}_{ARITMETICA}" in {h.spec.name for h in modulo.herramientas}
        assert problemas_de(modulo) == []
    assert f"hipoteca_{PRESTAMO}" in {h.spec.name for h in HIPOTECA.herramientas}
    assert "hipoteca_calculo_prestamo" in HIPOTECA.instrucciones and "tipo fijo" in HIPOTECA.instrucciones
    assert "suscripciones_calculo_aritmetica" in SUSCRIPCIONES.instrucciones


# --- the figures gate --------------------------------------------------------------------------------------------


def _informe(resultado: Any, especialista: str, herramienta: str, ledger: EvidenceLedger) -> InformeEspecialista:
    fid = ledger.register(
        text=resultado.contenido, metadata={"source": f"modulo://{especialista}/{herramienta}/1"}
    ).fragment_id
    cifras = [
        c
        for i, d in enumerate(resultado.cifras, 1)
        if (c := cifra_de_herramienta(d, especialista=especialista, fragment_id=fid, herramienta=herramienta, numero=i))
    ]
    return InformeEspecialista(
        encargo_id="e1",
        especialista=especialista,
        nombre=especialista.title(),
        estado="ok",
        cifras=cifras,
        fragment_ids=[fid],
    )


def test_the_gate_accepts_the_tools_yearly_total_and_rejects_the_models_own() -> None:
    ledger = EvidenceLedger()
    informe = _informe(
        ejecutar_aritmetica(SUSCRIPCIONES_PASOS, procedencia=USUARIO), "suscripciones", ARITMETICA, ledger
    )
    bien = revisar_cifras(
        "Gastas 74,87 € al mes, es decir 898,44 € al año [F1].", [informe], ledger=ledger, textos_usuario=[USUARIO_SUSC]
    )
    assert bien.violaciones == []
    malo = revisar_cifras(
        "Son 900,00 € al año y 449,22 € al semestre.", [informe], ledger=ledger, textos_usuario=[USUARIO_SUSC]
    )
    assert sorted(x.literal for x in malo.violaciones) == ["449,22 €", "900,00 € al año"]


def test_an_answer_with_an_invented_figure_is_detected_and_logged(caplog: pytest.LogCaptureFixture) -> None:
    ledger = EvidenceLedger()
    informe = _informe(
        ejecutar_aritmetica(SUSCRIPCIONES_PASOS, procedencia=USUARIO), "suscripciones", ARITMETICA, ledger
    )
    with caplog.at_level(logging.WARNING, logger="asistente.nucleo.agent.procedencia"):
        resultado = auditar_cifras(
            "Gastas 898,44 € al año [F1], unos 1.100 € si sumas Disney+.",
            [informe],
            ledger=ledger,
            textos_usuario=[USUARIO_SUSC],
            ambito="sintesis",
        )
    assert resultado is not None and [x.literal for x in resultado.violaciones] == ["1.100 €"]
    (registro,) = [r for r in caplog.records if getattr(r, "evento", None) == "cifras_sin_procedencia"]
    assert registro.ambito == "sintesis" and registro.violaciones[0]["tipo"] == "cifra_sin_origen"


def test_the_brains_calculator_combines_two_specialists_and_declares_the_total() -> None:
    """«Ahorras 1.500 € + 850 €»: written by the model it is a sum nobody verified; computed by the calculator from
    C1 and C2 it is a figure of the turn with its fragment."""
    ledger = EvidenceLedger()
    f1 = ledger.register(text="ahorro de intereses 1.500,00 €/año", metadata={"source": "modulo://hipoteca/x/1"})
    f2 = ledger.register(text="ahorro en el IRPF 850,00 €/año", metadata={"source": "modulo://fiscal/y/1"})
    informes = [
        InformeEspecialista(
            encargo_id="e1",
            especialista="hipoteca",
            nombre="Hipoteca",
            estado="ok",
            cifras=[cifra("C1", "hipoteca", "ahorro de intereses", "1500", "EUR/año", fragment=f1.fragment_id)],
            fragment_ids=[f1.fragment_id],
        ),
        InformeEspecialista(
            encargo_id="e2",
            especialista="fiscal",
            nombre="Fiscal",
            estado="ok",
            cifras=[cifra("C2", "fiscal", "ahorro en el IRPF", "850", "EUR/año", fragment=f2.fragment_id)],
            fragment_ids=[f2.fragment_id],
        ),
    ]
    respuesta = "Según Hipoteca ahorras 1.500 €/año [F1]; según Fiscal, 850 €/año [F2]. Juntos suman 2.350 €/año."
    sin_calculo = revisar_cifras(respuesta, informes, ledger=ledger, textos_usuario=["¿qué ahorro?"])
    assert [x.tipo for x in sin_calculo.violaciones] == ["suma_no_combinada"]

    procedencia = ProcedenciaCifras(cifras=[c for i in informes for c in i.cifras], ledger=ledger)
    calculadora = CalculadoraCerebro(ledger=ledger, procedencia=procedencia)
    (spec, ejecutar), _prestamo = calculadora.herramientas()
    salida = ejecutar(un_paso("sumar", {"cifra": "C1"}, {"cifra": "C2"}))
    assert spec.name == ARITMETICA and not salida.is_error and salida.content.startswith("[F3] ")
    declaradas = calculadora.cifras_de(salida.content)
    assert declaradas is not None and [(c.valor, c.unidad, c.fragment_id) for c in declaradas] == [
        (D("2350.00"), "EUR/año", "F3")
    ]
    propio = InformeEspecialista(
        encargo_id="cerebro",
        especialista="cerebro",
        nombre="Asistente",
        estado="ok",
        cifras=[c.model_copy(update={"id": "C3"}) for c in declaradas],
        fragment_ids=["F3"],
    )
    con_calculo = revisar_cifras(
        respuesta.replace("2.350 €/año.", "2.350 €/año [F3]."), [*informes, propio], ledger=ledger, textos_usuario=[]
    )
    assert con_calculo.violaciones == []
    assert calculadora.cifras_de("[F1] otra cosa") is None
    error = ejecutar(un_paso("sumar", v(2350), v(1)))
    assert error.is_error and ledger.get("F4") is None


# --- through the real module specialists -------------------------------------------------------------------------


def test_the_subscriptions_specialist_uses_it_without_a_statement() -> None:
    proveedor = ProveedorGuion(
        {
            "especialista:suscripciones": [
                [
                    herramientas((f"suscripciones_{ARITMETICA}", SUSCRIPCIONES_PASOS)),
                    texto("Gastas 898,44 € al año [F1]."),
                ]
            ]
        }
    )
    contexto = turno(proveedor, mensajes=[USUARIO_SUSC])
    encargo = Encargo(id="e1", especialista="suscripciones", pregunta=USUARIO_SUSC)
    (informe,) = Despachador({"suscripciones": EspecialistaDeModulo(SUSCRIPCIONES)}).ejecutar([encargo], contexto)
    assert informe.estado == "ok"
    total = next(c for c in informe.cifras if c.valor == D("898.44"))
    assert (
        total.herramienta == f"suscripciones_{ARITMETICA}" and total.unidad == "EUR/año" and total.fragment_id == "F1"
    )
    resultado = revisar_cifras(
        "Gastas 898,44 € al año [F1].", [informe], ledger=contexto.ledger, textos_usuario=[USUARIO_SUSC]
    )
    assert resultado.violaciones == []


def test_a_specialist_cannot_feed_its_own_arithmetic_to_the_calculator() -> None:
    """The brain wrote a number into the encargo that the user never said: the specialist's calculator refuses it."""
    proveedor = ProveedorGuion(
        {
            "especialista:suscripciones": [
                [
                    herramientas((f"suscripciones_{ARITMETICA}", un_paso("anualizar", v("80,00", "EUR/mes")))),
                    texto("No he podido calcularlo."),
                ]
            ]
        }
    )
    contexto = turno(proveedor, mensajes=[USUARIO_SUSC])
    encargo = Encargo(id="e1", especialista="suscripciones", pregunta="Pasa 80,00 €/mes a año.")
    (informe,) = Despachador({"suscripciones": EspecialistaDeModulo(SUSCRIPCIONES)}).ejecutar([encargo], contexto)
    assert informe.cifras == [] and contexto.ledger.get("F1") is None


def test_the_mortgage_specialist_computes_without_a_stored_loan() -> None:
    proveedor = ProveedorGuion(
        {
            "especialista:hipoteca": [
                [herramientas((f"hipoteca_{PRESTAMO}", HIPOTECA_ARGS)), texto("Cuota 872,42 €/mes [F1].")]
            ]
        }
    )
    contexto = turno(proveedor, mensajes=[USUARIO_HIPOTECA])
    encargo = Encargo(id="e1", especialista="hipoteca", pregunta="¿Amortizo 20.000 € en cuota o plazo?")
    (informe,) = Despachador({"hipoteca": EspecialistaDeModulo(HIPOTECA)}).ejecutar([encargo], contexto)
    assert informe.estado == "ok"
    assert any(c.valor == D("775.49") and c.herramienta == f"hipoteca_{PRESTAMO}" for c in informe.cifras)
    fragmento = contexto.ledger.get("F1")
    assert fragmento is not None and "Tipo fijo" in fragmento.text
