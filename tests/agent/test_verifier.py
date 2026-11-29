"""Claim-by-claim verification: existence of the citation, validity on the case date, literal check, small judge."""

from datetime import date

from asistente.nucleo.agent.afirmaciones import descomponer, retirar
from asistente.nucleo.agent.cotejo import cotejar
from asistente.nucleo.agent.evidence import EvidenceLedger, Fragment
from asistente.nucleo.agent.providers.base import ProviderError
from asistente.nucleo.agent.verifier import (
    JUDGE_SCHEMA,
    PROPOSITO_JUEZ,
    CheckMethod,
    ResponseType,
    Verdict,
    Verifier,
    retirar_afirmaciones,
)
from asistente.nucleo.agent.vigencia_citas import fechas_del_caso, vigencia_de
from .fakes import ScriptedProvider

ART_38 = (
    "Podrán excluirse de gravamen las ganancias patrimoniales obtenidas por la transmisión de la vivienda habitual "
    "del contribuyente, siempre que el importe total obtenido se reinvierta en la adquisición de una nueva vivienda "
    "habitual."
)
PLAZO = "La reinversión deberá efectuarse en un período no superior a dos años desde la fecha de transmisión."
# The 2015-2022 wording of a deduction, superseded on 1 January 2023.
DEDUCCION_ANTIGUA = "Los contribuyentes podrán deducir el 15 por ciento de las cantidades satisfechas por alquiler."


def _ledger() -> tuple[Fragment, Fragment, Fragment]:
    ledger = EvidenceLedger()
    art38 = ledger.register(
        text=ART_38,
        metadata={
            "title": "Ley 35/2006 IRPF",
            "section": "Artículo 38",
            "source_url": "https://www.boe.es/buscar/act.php?id=BOE-A-2006-20764#a38",
            "source_authority": "BOE",
            "chunk_id": "a38",
            "vigente_desde": "2015-01-01",
        },
    )
    plazo = ledger.register(
        text=PLAZO,
        metadata={"title": "Consulta V0058-25", "num_consulta": "V0058-25", "chunk_id": "v0058", "vinculante": True},
    )
    antigua = ledger.register(
        text=DEDUCCION_ANTIGUA,
        metadata={
            "title": "Ley 35/2006 IRPF",
            "section": "Disposición transitoria decimoquinta",
            "source_authority": "BOE",
            "chunk_id": "dt15:2015",
            "vigente_desde": "2015-01-01",
            "vigente_hasta": "2023-01-01",
        },
    )
    return art38, plazo, antigua


def _judge(*claims: tuple[str, str], tipo: str = "respuesta", criterio: bool = False) -> dict:
    return {
        "tipo_respuesta": tipo,
        "declara_falta_de_criterio": criterio,
        "afirmaciones": [
            {"id": i, "veredicto": v, "motivo": "" if v == "respaldada" else "no lo dice"} for i, v in claims
        ],
    }


# --------------------------------------------------------------------------- #
# The mixed answer: every case of the ladder at once
# --------------------------------------------------------------------------- #

MIXTA = (
    "Las ganancias patrimoniales obtenidas por la transmisión de la vivienda habitual podrán excluirse de gravamen "
    "siempre que el importe total se reinvierta en una nueva vivienda habitual [F1]. "
    "El plazo para reinvertir es de cuatro años [F2]. "
    "Además, la reinversión parcial da derecho a una exención proporcional [F9]. "
    "En 2024 puedes deducir el 15 por ciento de lo que pagas de alquiler [F3]. "
    "La vivienda debe haberse ocupado durante tres años como mínimo. "
    "Te recomiendo guardar las escrituras de las dos viviendas."
)


def test_mixed_answer_each_claim_classified_by_the_right_rung() -> None:
    art38, plazo, antigua = _ledger()
    provider = ScriptedProvider([], [_judge(("A1", "no_respaldada"), ("A2", "no_respaldada"), ("A3", "no_normativa"))])

    report = Verifier(provider).verify(
        question="Vendí mi casa, ¿pago IRPF?", answer=MIXTA, fragments=[art38, plazo, antigua], fecha_caso="2024"
    )

    assert report.error is None and report.response_type is ResponseType.ANSWER
    assert report.case_dates == ["2024-12-31"]
    estados = [(c.verdict, c.method, c.fragment_ids) for c in report.claims]
    assert estados == [
        # Literal restatement of article 38: settled without a model.
        (Verdict.SUPPORTED, CheckMethod.LITERAL, ["F1"]),
        # The cited text says two years, not four: the judge, warned by the figure check.
        (Verdict.UNSUPPORTED, CheckMethod.JUDGE, ["F2"]),
        # F9 was never retrieved: a fabricated source, decided by code.
        (Verdict.MISSING_SOURCE, CheckMethod.RULES, ["F9"]),
        # The 2015-2022 wording does not apply to 2024.
        (Verdict.NOT_IN_FORCE, CheckMethod.RULES, ["F3"]),
        # A rule stated without any source.
        (Verdict.UNCITED, CheckMethod.JUDGE, []),
        # The advice is not a claim: the judge said so and it is dropped.
    ]
    cuatro, inexistente, derogada, sin_cita = report.claims[1:]
    assert "no lo dice" in cuatro.reason
    assert "no corresponde a ninguna fuente" in inexistente.reason
    assert inexistente.sources[0].exists is False
    assert "rigió del 01/01/2015 al 01/01/2023" in derogada.reason and "31/12/2024" in derogada.reason
    assert derogada.sources[0].in_force is False and derogada.sources[0].rige == "2015-01-01→2023-01-01"
    assert sin_cita.reason
    assert report.claims[0].sources[0].in_force is True

    # One judge call, only for what code could not settle, under the small-model purpose.
    request = provider.json_requests[0]
    assert request["schema"] is JUDGE_SCHEMA and request["schema_name"] == "informe_verificacion"
    assert "id=A1 | cita: F2" in request["user"] and "pista: La cifra «cuatro» no aparece" in request["user"]
    assert "id=A2 | cita: sin cita" in request["user"]
    assert "[F1]" not in request["user"].split("<fragmentos_citados>")[1]  # settled claims are not re-sent
    assert "[F3]" not in request["user"].split("<fragmentos_citados>")[1]


def test_withdrawing_cuts_what_failed_and_keeps_what_stood() -> None:
    art38, plazo, antigua = _ledger()
    provider = ScriptedProvider([], [_judge(("A1", "no_respaldada"), ("A2", "no_respaldada"), ("A3", "no_normativa"))])
    report = Verifier(provider).verify(
        question="Vendí mi casa", answer=MIXTA, fragments=[art38, plazo, antigua], fecha_caso="2024"
    )

    texto, depurado = retirar_afirmaciones(MIXTA, report)

    assert texto == (
        "Las ganancias patrimoniales obtenidas por la transmisión de la vivienda habitual podrán excluirse de "
        "gravamen siempre que el importe total se reinvierta en una nueva vivienda habitual [F1]. "
        "Te recomiendo guardar las escrituras de las dos viviendas."
    )
    assert [c.withdrawn for c in depurado.claims] == [False, True, True, True, True]
    # The span is internal: never serialised to the API.
    assert "span" not in depurado.claims[0].model_dump()


def test_nothing_withdrawn_when_nothing_stands_or_the_check_failed() -> None:
    art38, *_ = _ledger()
    answer = "El plazo es de cuatro años [F9]."
    report = Verifier(ScriptedProvider([], [])).verify(question="q", answer=answer, fragments=[art38])
    assert [c.verdict for c in report.claims] == [Verdict.MISSING_SOURCE]
    # No supported claim: the caller abstains instead of showing an empty answer.
    assert retirar_afirmaciones(answer, report) == (answer, report)


# --------------------------------------------------------------------------- #
# Rungs one by one
# --------------------------------------------------------------------------- #


def test_all_settled_by_code_needs_no_model_call() -> None:
    art38, *_ = _ledger()
    answer = (
        "Las ganancias patrimoniales obtenidas por la transmisión de la vivienda habitual podrán excluirse de "
        "gravamen siempre que el importe total se reinvierta en una nueva vivienda habitual [F1]."
    )
    provider = ScriptedProvider([], [])
    report = Verifier(provider).verify(question="q", answer=answer, fragments=[art38])
    assert provider.json_requests == []
    assert [c.verdict for c in report.claims] == [Verdict.SUPPORTED]
    assert report.response_type is ResponseType.ANSWER


def test_a_real_citation_next_to_a_fabricated_one_is_noted() -> None:
    _, plazo, _ = _ledger()
    provider = ScriptedProvider([], [_judge(("A1", "respaldada"))])
    report = Verifier(provider).verify(
        question="q", answer="Tienes dos años para reinvertir [F2, F7].", fragments=[plazo]
    )
    (claim,) = report.claims
    assert claim.verdict is Verdict.SUPPORTED and claim.method is CheckMethod.JUDGE
    assert [s.exists for s in claim.sources] == [True, False]
    assert "F7" in claim.reason


def test_superseded_doctrine_is_not_in_force_unless_the_claim_is_about_the_change() -> None:
    ledger = EvidenceLedger()
    vieja = ledger.register(
        text="El criterio de la consulta es que la ganancia no está exenta en ese caso concreto.",
        metadata={
            "title": "Consulta V1234-19",
            "chunk_id": "v1234",
            "_vigencia_estado": "superada",
            "_vigencia_resumen": "Superada por la STS 1234/2022.",
        },
    )
    provider = ScriptedProvider([], [_judge(("A1", "respaldada"))])
    report = Verifier(provider).verify(
        question="q",
        answer="La DGT entendía que la ganancia no estaba exenta [F1]. Ese criterio quedó superado en 2022 [F1].",
        fragments=[vieja],
    )
    primera, segunda = report.claims
    assert primera.verdict is Verdict.NOT_IN_FORCE and "STS 1234/2022" in primera.reason
    # Citing the superseded ruling to say it was superseded is fine: it goes to the judge.
    assert segunda.verdict is Verdict.SUPPORTED and segunda.method is CheckMethod.JUDGE


def test_without_a_case_any_year_the_question_names_or_today_counts() -> None:
    _, _, antigua = _ledger()
    hoy = date(2026, 11, 29)
    assert fechas_del_caso(None, "¿Qué deducción tenía en 2021?", hoy=hoy) == ("2021-12-31", "2026-11-29")
    assert vigencia_de(antigua, fechas_del_caso(None, "¿Qué deducción tenía en 2021?", hoy=hoy)).vigente is True
    assert vigencia_de(antigua, fechas_del_caso(None, "¿Qué deducción tengo?", hoy=hoy)).vigente is False
    futura = Fragment(fragment_id="F9", title="Ley", locator="x", text="t", section="Artículo 1", rige="2027-01-01")
    motivo = vigencia_de(futura, ("2026-11-29",)).motivo
    assert "rige desde el 01/01/2027" in motivo and "todavía no estaba en vigor" in motivo


def test_the_judge_classifies_answers_without_citations() -> None:
    provider = ScriptedProvider([], [_judge(tipo="pregunta_aclaratoria")])
    report = Verifier(provider).verify(question="¿Pago IRPF?", answer="¿En qué comunidad autónoma vives?", fragments=[])
    assert report.response_type is ResponseType.CLARIFICATION and report.claims == []
    assert "(ninguna)" in provider.json_requests[0]["user"]


def test_judge_failure_is_reported_never_passed() -> None:
    _, plazo, _ = _ledger()
    provider = ScriptedProvider([], [ProviderError("timeout")])
    report = Verifier(provider).verify(question="q", answer="Tienes dos años [F2].", fragments=[plazo])
    assert report.error == "timeout"
    assert [(c.verdict, c.reason) for c in report.claims] == [
        (Verdict.UNCHECKED, "No se pudo consultar al verificador.")
    ]
    assert retirar_afirmaciones("Tienes dos años [F2].", report)[0] == "Tienes dos años [F2]."


def test_judge_silence_or_bad_ids_leave_a_claim_unchecked() -> None:
    _, plazo, _ = _ledger()
    provider = ScriptedProvider(
        [], [{"tipo_respuesta": "otra", "afirmaciones": [{"id": "A7", "veredicto": "respaldada"}, "basura"]}]
    )
    report = Verifier(provider).verify(question="q", answer="Tienes dos años [F2].", fragments=[plazo])
    assert report.response_type is ResponseType.ANSWER  # unknown type → the conservative reading
    assert [c.verdict for c in report.claims] == [Verdict.UNCHECKED]
    assert report.declares_no_settled_criterion is False


def test_unsettled_criterion_read_from_the_answer_or_the_judge() -> None:
    art38, *_ = _ledger()
    literal = (
        "Las ganancias patrimoniales obtenidas por la transmisión de la vivienda habitual podrán excluirse de "
        "gravamen siempre que el importe total se reinvierta en una nueva vivienda habitual [F1]."
    )
    # The closing sentence is uncited, so the judge is asked; code reads the phrase even if the judge misses it.
    por_codigo = Verifier(ScriptedProvider([], [_judge(("A1", "no_normativa"))])).verify(
        question="q", answer=literal + "\n\nNo hay criterio firme sobre los garajes.", fragments=[art38]
    )
    assert por_codigo.declares_no_settled_criterion is True and len(por_codigo.claims) == 1
    por_juez = Verifier(ScriptedProvider([], [_judge(("A1", "no_normativa"), criterio=True)])).verify(
        question="q", answer=literal + "\n\nLos tribunales lo ven de dos maneras distintas.", fragments=[art38]
    )
    assert por_juez.declares_no_settled_criterion is True


def test_routes_the_judge_through_its_own_purpose() -> None:
    class Metered(ScriptedProvider):
        propositos: list[str] = []

        def con_proposito(self, proposito: str) -> Metered:
            self.propositos.append(proposito)
            return self

    _, plazo, _ = _ledger()
    provider = Metered([], [_judge(("A1", "respaldada"))])
    Verifier(provider).verify(question="q", answer="Tienes dos años [F2].", fragments=[plazo])
    assert provider.propositos == [PROPOSITO_JUEZ]


# --------------------------------------------------------------------------- #
# The pieces: splitting, literal check, cutting
# --------------------------------------------------------------------------- #


def test_split_by_sentence_and_citation_group() -> None:
    answer = (
        "**Respuesta corta:** sí, puedes evitar tributar.\n\n"
        "Según el art. 38 de la Ley 35/2006 [F1], la ganancia queda exenta si reinviertes todo. "
        "El plazo es de dos años [F2] y la reinversión parcial da una exención proporcional [F3]. "
        "Lo dice la DGT. [F4]\n"
        "- Debes declararlo en el modelo 100 [F5].\n"
        "- Guarda las facturas.\n\n"
        "¿Quieres que lo calculemos?\n\n"
        "Fuentes:\n- [F1] Ley 35/2006, art. 38\n"
    )
    piezas = [(a.texto, a.citas) for a in descomponer(answer)]
    assert piezas == [
        ("Respuesta corta: sí, puedes evitar tributar.", ()),
        ("Según el art. 38 de la Ley 35/2006, la ganancia queda exenta si reinviertes todo.", ("F1",)),
        ("El plazo es de dos años", ("F2",)),
        ("La reinversión parcial da una exención proporcional", ("F3",)),
        ("Lo dice la DGT.", ("F4",)),
        ("Debes declararlo en el modelo 100.", ("F5",)),
        ("Guarda las facturas.", ()),
    ]
    for afirmacion in descomponer(answer):
        assert answer[afirmacion.inicio : afirmacion.fin].strip()


def test_cutting_leaves_no_trace() -> None:
    answer = (
        "El plazo es de dos años [F2] y la reinversión parcial da una exención proporcional [F9].\n- Uno [F9].\n- Dos."
    )
    piezas = descomponer(answer)
    texto = retirar(answer, [(piezas[1].inicio, piezas[1].fin)])
    assert texto.startswith("El plazo es de dos años [F2].")
    primero = retirar(answer, [(piezas[0].inicio, piezas[0].fin)])
    assert primero.startswith("La reinversión parcial da una exención proporcional [F9].")


def test_literal_check_is_strict_about_figures_negations_and_quotes() -> None:
    art38, plazo, _ = _ledger()
    assert cotejar(
        "La reinversión deberá efectuarse en un período no superior a dos años desde la fecha de transmisión", [plazo]
    ).literal
    cuatro = cotejar(
        "La reinversión deberá efectuarse en un período no superior a cuatro años desde la fecha de transmisión",
        [plazo],
    )
    assert not cuatro.literal and cuatro.pistas == ("La cifra «cuatro» no aparece en el texto citado.",)
    sin_negacion = cotejar(
        "La reinversión deberá efectuarse en un período superior a dos años desde la fecha de transmisión", [plazo]
    )
    assert not sin_negacion.literal and "negación" in sin_negacion.pistas[0]
    cita = cotejar("La ley dice «se reinvierta en el plazo de un mes» para la vivienda habitual", [art38])
    assert not cita.literal and "no aparece tal cual" in cita.pistas[0]
    # Short claims carry their meaning in what they leave out: always the judge's.
    assert not cotejar("El plazo es de dos años", [plazo]).literal


# --------------------------------------------------------------------------- #
# The tax advisor answering on its own
# --------------------------------------------------------------------------- #


def test_the_advisor_cuts_what_failed_and_checks_against_the_case_year() -> None:
    from asistente.nucleo.agent.agent import AgentMode, TaxAgent
    from asistente.nucleo.decision.schemas import CaseState
    from .fakes import FakeSearcher, corpus, text_turn, tool_turn, verdict

    answer = "El plazo para reinvertir es de dos años [F2]. Además hay una deducción del 15 % por la venta [F9]."
    provider = ScriptedProvider(
        [tool_turn(("buscar_fuentes", {"consulta": "reinversión vivienda habitual plazo"})), text_turn(answer)],
        [verdict("respuesta", ("Plazo dos años", ["F2"], "respaldada"))],
    )
    agent = TaxAgent(provider=provider, searcher=FakeSearcher(corpus()), max_revisions=0)
    fechas: list[str | None] = []
    original = agent._verifier.verify

    def verify(**kwargs):
        fechas.append(kwargs.get("fecha_caso"))
        return original(**kwargs)

    agent._verifier.verify = verify  # type: ignore[method-assign]
    case = CaseState(case_id="case_1", user_id="u1", jurisdiction="ES", tax_period="2025")

    result = agent.run("¿Qué plazo tengo para reinvertir?", case=case)

    assert fechas == ["2025"]
    assert result.answer == "El plazo para reinvertir es de dos años [F2]."
    assert result.mode is AgentMode.PARTIALLY_VERIFIED
    assert [(c.verdict, c.withdrawn) for c in result.claims] == [
        (Verdict.SUPPORTED, False),
        (Verdict.MISSING_SOURCE, True),
    ]
