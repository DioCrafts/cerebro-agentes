from datetime import UTC, datetime

from asistente.nucleo.decision.fact_extractor import ExtractionPayload, RegexFactExtractor
from asistente.nucleo.decision.turn_service import process_turn, resolve_periodo_fiscal
from asistente.nucleo.gemelo import GemeloDigital
from tests.gemelos import gemelo, hecho


def _fresh_case() -> GemeloDigital:
    now = datetime.now(UTC)
    return gemelo("case_ts", "u", ejercicio="2025", ambito_territorial="ES", creado_el=now, actualizado_el=now)


class _PeriodExtractor:
    """An extractor that reads the fiscal period from the turn (what the LLM extractor did for tax turns)."""

    def extract(self, user_input, chat_history, current_gemelo):
        del user_input, chat_history, current_gemelo
        return ExtractionPayload(
            intent="consulta_general",
            intent_confidence=0.9,
            extracted_facts=[hecho("periodo_fiscal", "2023", source="user_input")],
        )


def test_process_turn_tracks_ask_counts_and_eventually_gives_up() -> None:
    extractor = RegexFactExtractor()
    case = _fresh_case()

    # The same fact-less planning query keeps the required fact missing, so the
    # question policy re-asks the top fact each turn until it gives up.
    asked_fact = None
    for expected_count in (1, 2, 3):
        outcome = process_turn(
            gemelo=case, user_input="Quiero planificar el presupuesto del hogar", extractor=extractor
        )
        case = outcome.gemelo
        assert outcome.selected_questions, "policy should ask while required facts are missing"
        asked_fact = outcome.selected_questions[0].target_fact
        assert case.ask_counts[asked_fact] == expected_count
        assert asked_fact in case.asked_facts

    # Fourth ask exceeds MAX_ASKS_PER_FACT (3): the fact is abandoned and no
    # longer reported as missing.
    outcome = process_turn(gemelo=case, user_input="Quiero planificar el presupuesto del hogar", extractor=extractor)
    case = outcome.gemelo
    assert asked_fact in case.gave_up_facts
    assert all(m.fact_name != asked_fact for m in case.missing_facts)


def test_process_turn_resolves_periodo_fiscal_from_extracted_fact() -> None:
    outcome = process_turn(
        gemelo=_fresh_case(),
        user_input="Soy residente en España y consulto el IRPF de 2023",
        extractor=_PeriodExtractor(),
    )
    assert outcome.gemelo.obtener_metadato_dominio("fiscal", "ejercicio") == "2023"


def test_resolve_periodo_fiscal_defaults_to_gemelo_when_absent() -> None:
    case = _fresh_case()
    assert resolve_periodo_fiscal(case, facts=[]) == "2025"
