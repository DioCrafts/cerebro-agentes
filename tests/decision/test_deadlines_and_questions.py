from datetime import UTC, date, datetime, timedelta

from asistente.nucleo.decision.interpreter import interpret_turn
from asistente.nucleo.decision.planner import Planner
from asistente.nucleo.decision.rules import ObligationDeadline
from asistente.nucleo.decision.rules_engine import evaluate_rules
from asistente.nucleo.decision.schemas import Fact, FactValueType, ObligationCandidate, RiskLevel
from asistente.nucleo.gemelo import GemeloDigital
from tests.gemelos import gemelo


def _fact(name: str, value) -> Fact:
    value_type = FactValueType.BOOLEAN if isinstance(value, bool) else FactValueType.STRING
    return Fact(fact_id=f"fact_{name}", name=name, value=value, value_type=value_type, source="t", confidence=0.9)


def _case(tax_period: str, **facts) -> GemeloDigital:
    return gemelo(
        gemelo_id="c",
        user_id="u",
        ambito_territorial="ES",
        ejercicio=tax_period,
        facts=[_fact(name, value) for name, value in facts.items()],
    )


def test_deadline_resolves_relative_to_fiscal_year() -> None:
    assert ObligationDeadline(month=6, day=30, year_offset=1).resolve(2025) == date(2026, 6, 30)
    assert ObligationDeadline(month=2, day=30).resolve(2025) is None  # impossible date → no deadline, not a crash


def test_irpf_obligation_is_due_the_following_june_not_on_december_31() -> None:
    case = _case("2025", residencia_fiscal="ES", periodo_fiscal="2025", tipo_renta="trabajo", menciona_ingresos=True)

    (obligation,) = evaluate_rules(gemelo=case, recent_facts=[]).candidate_obligations
    plan = Planner().plan(case, [obligation])

    assert obligation.due_date == date(2026, 6, 30)
    assert "campaña de Renta" in obligation.due_date_note
    assert plan.ranked_actions[0].action.due_date == date(2026, 6, 30)


def test_rules_cover_non_prescribed_past_years() -> None:
    case = _case("2022", residencia_fiscal="ES", periodo_fiscal="2022", tipo_renta="trabajo", menciona_ingresos=True)
    assert [o.obligation_id for o in evaluate_rules(gemelo=case, recent_facts=[]).candidate_obligations] == [
        "obl_irpf_candidate"
    ]


def test_urgency_follows_the_real_deadline() -> None:
    planner = Planner()
    today = datetime.now(UTC).date()

    def urgency(due: date | None) -> float:
        obligation = ObligationCandidate(
            obligation_id="o",
            title="t",
            description="d",
            ambito_territorial="ES",
            periodo_referencia=str(today.year),
            risk_level=RiskLevel.MEDIUM,
            confidence=0.5,
            due_date=due,
        )
        return planner.plan(_case(str(today.year)), [obligation]).ranked_actions[0].score_breakdown["urgency"]

    assert urgency(today - timedelta(days=1)) == 1.0
    assert urgency(today + timedelta(days=10)) == 0.9
    assert urgency(today + timedelta(days=60)) == 0.7
    assert urgency(today + timedelta(days=300)) == 0.4
    assert urgency(None) == 0.4


def test_planning_intent_asks_for_the_fact_it_requires() -> None:
    result = interpret_turn("Quiero planificar el presupuesto del hogar", [], None)

    targets = {question.target_fact for question in result.next_questions}
    assert targets == {"comunidad_autonoma"}


def test_known_facts_are_not_asked_again() -> None:
    case = _case("2025", comunidad_autonoma="Madrid")
    result = interpret_turn("Quiero planificar el presupuesto del hogar", [], case)
    assert {q.target_fact for q in result.next_questions} == set()
