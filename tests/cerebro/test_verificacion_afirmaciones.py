"""The brain's claim gate: what does not stand after the revisions is cut from the answer and reported, claim by claim."""

from __future__ import annotations

from typing import Any

from asistente.nucleo.agent.agent import AgentMode
from asistente.nucleo.cerebro.cerebro import AVISO_AFIRMACIONES_RETIRADAS
from tests.agent.fakes import text_turn
from tests.cerebro.fakes import HIPOTECA, LUZ, EspecialistaFalso, Grabador, caso, cerebro, modulos

PREGUNTA = "¿Me compensa más amortizar la hipoteca o cambiar la tarifa de luz?"


def _plan() -> dict[str, Any]:
    return {
        "tipo": "cruzada",
        "encargos": [
            {"id": "e1", "especialista": "hipoteca", "pregunta": "Ahorro amortizando", "depende_de": []},
            {"id": "e2", "especialista": "luz", "pregunta": "Pago con el PVPC", "depende_de": []},
        ],
        "confianza": 0.9,
        "motivo": "dos dominios",
        "aclaracion": None,
    }


def _brain(sintesis: Grabador, verificador: Grabador, **ajustes: Any):
    hipoteca = EspecialistaFalso(
        "hipoteca",
        "Hipoteca",
        calculo="Amortizando 10.000 € ahorras 1.200,00 € al año en intereses.",
        cifras=[("ahorro anual en intereses", "1200.00", "EUR/año"), ("importe amortizado", "10000", "EUR")],
    )
    luz = EspecialistaFalso(
        "luz", "Luz", calculo="Con el PVPC pagarías 41,20 € al mes.", cifras=[("pago mensual", "41.20", "EUR/mes")]
    )
    return cerebro(
        sintesis=sintesis,
        intencion=Grabador([], [_plan()]),
        verificador=verificador,
        especialistas={"hipoteca": hipoteca, "luz": luz},
        max_paralelo=1,  # one after another: hipoteca registers F1, luz F2
        **ajustes,
    )


def test_a_claim_that_does_not_stand_is_cut_and_reported_with_its_reason() -> None:
    respuesta = (
        "Hipoteca: amortizando 10.000 € ahorras 1.200,00 € al año en intereses [F1]. "
        "Luz: con el PVPC pagarías 41,20 € al mes [F2]. "
        "Además, la tarifa regulada siempre sale más barata que el mercado libre [F2]."
    )
    sintesis = Grabador([text_turn(respuesta)])
    # The two figures are literal restatements of the calculators: only the third claim reaches the judge.
    juez = Grabador(
        [],
        [
            {
                "tipo_respuesta": "respuesta",
                "declara_falta_de_criterio": False,
                "afirmaciones": [
                    {"id": "A1", "veredicto": "no_respaldada", "motivo": "El cálculo citado no compara tarifas."}
                ],
            }
        ],
    )

    resultado = _brain(sintesis, juez, max_revisiones=0).run(PREGUNTA, modulos=modulos(HIPOTECA, LUZ))

    assert "siempre sale más barata" not in resultado.answer
    assert "1.200,00 € al año" in resultado.answer and "41,20 € al mes [F2]." in resultado.answer
    assert resultado.mode is AgentMode.PARTIALLY_VERIFIED
    assert [(c.verdict.value, c.method.value if c.method else None, c.withdrawn) for c in resultado.claims] == [
        ("respaldada", "literal", False),
        ("respaldada", "literal", False),
        ("no_respaldada", "juez", True),
    ]
    assert resultado.claims[2].reason == "El cálculo citado no compara tarifas."
    assert any(w.startswith(AVISO_AFIRMACIONES_RETIRADAS + " una afirmación") for w in resultado.warnings)
    # Only the doubtful claim was sent to the judge.
    assert len(juez.json_requests) == 1 and "id=A2" not in juez.json_requests[0]["user"]


def test_the_case_tax_year_is_the_date_the_sources_must_apply_on() -> None:
    respuesta = "Hipoteca: con lo que amortizas ahorras algo cada año [F1]."
    juez = Grabador(
        [],
        [
            {
                "tipo_respuesta": "respuesta",
                "declara_falta_de_criterio": False,
                "afirmaciones": [{"id": "A1", "veredicto": "respaldada", "motivo": ""}],
            }
        ],
    )
    brain = _brain(Grabador([text_turn(respuesta)]), juez, max_revisiones=0)
    fechas: list[str | None] = []
    original = brain._verificador.verify

    def verify(**kwargs: Any):
        fechas.append(kwargs.get("fecha_caso"))
        return original(**kwargs)

    brain._verificador.verify = verify  # type: ignore[method-assign]
    expediente = caso()
    brain.run(PREGUNTA, modulos=modulos(HIPOTECA, LUZ), gemelo=expediente)
    assert fechas == [expediente.obtener_metadato_dominio("fiscal", "ejercicio")]
