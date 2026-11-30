from asistente.nucleo.decision.fact_extractor import ExtractionPayload
from asistente.nucleo.decision.interpreter import Intent, interpret_turn
from asistente.nucleo.decision.schemas import Fact, FactValueType
from tests.gemelos import gemelo


class _StaticExtractor:
    """Returns a fixed payload regardless of input, for deterministic tests."""

    def __init__(self, payload: ExtractionPayload) -> None:
        self._payload = payload

    def extract(self, user_input, chat_history, current_gemelo):
        del user_input, chat_history, current_gemelo
        return self._payload


def test_interpret_turn_detects_planning_intent_in_colloquial_spanish() -> None:
    result = interpret_turn(
        user_input="Oye, quiero planificar los gastos de casa para el año que viene, ¿me ayudas?",
        chat_history=[],
        current_gemelo=None,
    )
    assert result.intent is Intent.PLANIFICACION
    assert result.confidence > 0.8


def test_interpret_turn_detects_planning_intent_and_missing_region() -> None:
    result = interpret_turn(
        user_input="Compara las tarifas de luz que tengo y dime cuál me conviene",
        chat_history=[],
        current_gemelo=None,
    )
    assert result.intent is Intent.PLANIFICACION
    missing = {item.fact_name for item in result.missing_facts}
    assert "comunidad_autonoma" in missing


def _gemelo_con_region(source: str):
    return gemelo(
        "case1",
        "u1",
        ejercicio="2025",
        ambito_territorial="ES",
        facts=[
            Fact(
                fact_id="fact_comunidad_autonoma",
                name="comunidad_autonoma",
                value="Madrid",
                value_type=FactValueType.STRING,
                source=source,
                confidence=0.9,
            )
        ],
    )


def test_interpret_turn_merges_facts_from_current_gemelo() -> None:
    result = interpret_turn(
        user_input="Tengo 39 años",
        chat_history=[{"role": "assistant", "content": "cuéntame más"}],
        current_gemelo=_gemelo_con_region("user_input"),
    )
    # The merge lives in `all_facts` (accumulated); `extracted_facts` is only
    # this turn's input.
    names = {fact.name for fact in result.all_facts}
    assert "comunidad_autonoma" in names
    assert "edad" in names


def test_interpret_turn_separates_turn_facts_from_accumulated() -> None:
    # Regression: `extracted_facts` must hold ONLY this turn's facts, `all_facts`
    # the merge with the twin. Conflating them made audit/explainer report prior
    # facts as "detected this turn" and risked overwriting history on persist.
    result = interpret_turn(
        user_input="Tengo 39 años",
        chat_history=[],
        current_gemelo=_gemelo_con_region("prior_turn"),
    )

    turn_names = {f.name for f in result.extracted_facts}
    all_names = {f.name for f in result.all_facts}
    # comunidad_autonoma came from a PRIOR turn -> only in the accumulated view.
    assert "comunidad_autonoma" not in turn_names
    assert "comunidad_autonoma" in all_names
    # edad came from THIS turn -> in both.
    assert "edad" in turn_names
    assert "edad" in all_names


def test_planning_asks_region_even_when_other_facts_are_mentioned() -> None:
    # Regression for the deadlock: mentioning other facts must NOT suppress the
    # question for a fact the intent requires, or the dialog stops asking for a
    # fact the downstream logic is still blocked on.
    extractor = _StaticExtractor(
        ExtractionPayload(
            intent="planificacion",
            intent_confidence=0.9,
            extracted_facts=[
                Fact(
                    fact_id="fact_edad",
                    name="edad",
                    value=39.0,
                    value_type=FactValueType.NUMBER,
                    source="llm_extractor",
                    confidence=0.9,
                ),
                Fact(
                    fact_id="fact_num_descendientes",
                    name="num_descendientes",
                    value=2.0,
                    value_type=FactValueType.NUMBER,
                    source="llm_extractor",
                    confidence=0.9,
                ),
            ],
        )
    )

    result = interpret_turn(
        user_input="Tengo 39 años y dos hijos, ayúdame a planificar",
        chat_history=[],
        current_gemelo=None,
        extractor=extractor,
    )

    missing = {item.fact_name for item in result.missing_facts}
    assert "comunidad_autonoma" in missing
    assert any(q.target_fact == "comunidad_autonoma" for q in result.next_questions)


def test_interpret_turn_unknown_intent_adds_uncertainty() -> None:
    result = interpret_turn(
        user_input="¿?",
        chat_history=[],
        current_gemelo=None,
    )
    assert result.intent is Intent.UNKNOWN
    assert any(item.code == "intent_ambiguous" for item in result.uncertainties)
