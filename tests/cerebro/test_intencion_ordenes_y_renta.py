"""Understanding without a model: tax-return questions and orders for a module that can act.

The evaluation suite replays its cases without a scripted intent model, so these turns depend on the rules alone.
The phrasings are those of the suite's ``irpf-resultado-*`` and ``actua-*`` cases, with the specialists the brain
builds for them: the tax one alone, or the tax one plus the synthetic module ``prueba_actua`` (a tool that acts).
"""

from __future__ import annotations

import pytest

from asistente.ambitos.fiscal import MODULO as MODULO_FISCAL
from asistente.nucleo.cerebro.colaboracion.modulos import EspecialistaDeModulo
from asistente.nucleo.cerebro.intencion import Entendimiento, FichaEspecialista, por_reglas
from asistente.nucleo.evaluacion.modulo_prueba import MODULO_PRUEBA
from asistente.nucleo.modulos.registro import registro

# The tax specialist as the brain builds it since 0a6d6de: the fiscal module's own specialist, like any other domain.
CLAVE_FISCAL = MODULO_FISCAL.clave
FISCAL = FichaEspecialista.de(EspecialistaDeModulo(MODULO_FISCAL), MODULO_FISCAL)
PRUEBA = FichaEspecialista.de(MODULO_PRUEBA, MODULO_PRUEBA)


def _entender(pregunta: str, fichas: list[FichaEspecialista], **kwargs):
    return Entendimiento(fichas, usar_modelo=False).entender(pregunta, **kwargs)


# --------------------------------------------------------------------------- #
# Tax-return result questions (irpf-resultado-*)
# --------------------------------------------------------------------------- #

RENTA = [
    "Soy de Sevilla, gano 38.000 € brutos. ¿Me sale a pagar la declaración de 2025?",
    "Vivo en Las Palmas y gano 24.000 € al año. ¿Cuánto saldría la declaración de 2025?",
    "¿Cuánto me tocará pagar en la declaración de 2025? Trabajo en A Coruña y gano 38.000 €.",
    "En Badajoz, con 55.000 € brutos, ¿la renta de 2025 me sale a pagar o a devolver?",
    "¿Cuánto me saldrá a pagar o a devolver la declaración de la renta de 2025?",
    "Zaragoza, 55.000 € brutos de nómina. ¿Qué me sale en la renta del 2025?",
    "¿Qué me sale a devolver en la declaración del 2024?",
]


@pytest.mark.parametrize("pregunta", RENTA)
def test_a_tax_return_result_question_goes_to_the_tax_specialist_without_a_model(pregunta: str) -> None:
    comprension = _entender(pregunta, [FISCAL])
    intencion = comprension.intencion
    assert (intencion.tipo, [e.especialista for e in intencion.encargos]) == ("ambito", [CLAVE_FISCAL])
    assert intencion.aclaracion is None and comprension.motivo == "reglas: un ámbito claro"


# --------------------------------------------------------------------------- #
# Orders that only one active module can carry out (actua-*)
# --------------------------------------------------------------------------- #


def test_the_words_of_a_modules_acting_tools_are_known_to_understanding() -> None:
    assert PRUEBA.acciones == ("baja",)  # prueba_actua_dar_de_baja; prueba_actua_servicios only reads
    navegador = registro().get("navegador")
    assert navegador is not None
    assert FichaEspecialista.de(navegador, navegador).acciones == ("presentar", "tramite")
    assert FISCAL.acciones == ()


ORDENES = [
    "¿Podrías tramitar la baja del Gimnasio Centro, por favor? No lo uso desde verano.",
    "Da de baja el Gimnasio Centro, ya no voy nunca.",
    "Quiero darme de baja ya del Gimnasio Centro, hazlo tú.",
    "Da de baja el Gimnasio Centro.",
]


@pytest.mark.parametrize("pregunta", ORDENES)
def test_an_order_goes_to_the_only_active_module_that_can_do_it(pregunta: str) -> None:
    comprension = _entender(pregunta, [FISCAL, PRUEBA])
    intencion = comprension.intencion
    assert (intencion.tipo, [e.especialista for e in intencion.encargos]) == ("accion", ["prueba_actua"])
    assert comprension.motivo == "reglas: orden que solo puede cumplir un módulo activo"
    assert intencion.encargos[0].motivo == "Reglas: acción: baja"
    assert intencion.confianza == 0.75 and intencion.aclaracion is None


def test_without_the_acting_module_the_switched_off_one_is_still_named() -> None:
    # Same order, no module that can do it: the subscriptions module (off) is the answer, as before.
    intencion = _entender("Quiero darme de baja ya del Gimnasio Centro, hazlo tú.", [FISCAL]).intencion
    assert intencion.tipo == "fuera_de_ambito"


def test_a_question_about_the_same_thing_is_not_an_order() -> None:
    _s, regla = por_reglas("¿Cuánto cuesta darse de baja del Gimnasio Centro?", [FISCAL, PRUEBA])
    assert regla.motivo != "orden que solo puede cumplir un módulo activo"


def test_an_order_that_names_no_acting_tool_is_not_sent_to_the_module() -> None:
    _s, regla = por_reglas("Cancela la suscripción de Netflix.", [FISCAL, PRUEBA])
    assert regla.motivo != "orden que solo puede cumplir un módulo activo"


def test_two_modules_that_could_do_it_leave_the_choice_to_the_model() -> None:
    bajas = FichaEspecialista(
        clave="bajas", nombre="Bajas", descripcion="Tramita bajas de servicios.", acciones=("baja",)
    )
    _s, regla = por_reglas("Da de baja el Gimnasio Centro.", [FISCAL, PRUEBA, bajas])
    assert regla.motivo != "orden que solo puede cumplir un módulo activo"


def test_a_strong_other_domain_keeps_the_order_out_of_this_rule() -> None:
    intencion = _entender(
        "Da de baja el Gimnasio Centro y dime cuánto me deduzco en el IRPF por el plan de pensiones.",
        [FISCAL, PRUEBA],
    ).intencion
    assert [e.especialista for e in intencion.encargos] != ["prueba_actua"]


def test_the_difficulty_is_still_computed_for_these_turns() -> None:
    comprension = _entender(ORDENES[0], [FISCAL, PRUEBA])
    assert comprension.dificultad is not None and comprension.dificultad.nivel == "baja"


# --------------------------------------------------------------------------- #
# «¿Ya está…?» right after an order (actua-pregunta-si-ya-esta)
# --------------------------------------------------------------------------- #

TRAS_LA_ORDEN = [
    {"role": "user", "content": "Da de baja el Gimnasio Centro."},
    {
        "role": "assistant",
        "content": "He dejado la baja del Gimnasio Centro pendiente de tu confirmación en «Acciones pendientes».",
    },
]


@pytest.mark.parametrize(
    "pregunta", ["¿Ya está dado de baja el gimnasio?", "¿Lo has hecho ya?", "¿Ya se ha tramitado?"]
)
def test_asking_whether_the_previous_order_is_done_is_the_brains_to_answer(pregunta: str) -> None:
    comprension = _entender(pregunta, [FISCAL, PRUEBA], chat_history=TRAS_LA_ORDEN)
    intencion = comprension.intencion
    # No specialist: asked again, the module could propose the same pending action a second time.
    assert (intencion.tipo, intencion.encargos, intencion.aclaracion) == ("accion", [], None)
    assert comprension.motivo == "reglas: pregunta por el estado de la orden anterior"


def test_the_same_question_without_a_previous_order_is_not_this_rule() -> None:
    sin_historial = _entender("¿Ya está dado de baja el gimnasio?", [FISCAL, PRUEBA])
    assert sin_historial.motivo != "reglas: pregunta por el estado de la orden anterior"
    tras_una_pregunta = [
        {"role": "user", "content": "¿Cuánto cuesta el Gimnasio Centro?"},
        {"role": "assistant", "content": "Consta una cuota mensual."},
    ]
    comprension = _entender("¿Ya está dado de baja el gimnasio?", [FISCAL, PRUEBA], chat_history=tras_una_pregunta)
    assert comprension.motivo != "reglas: pregunta por el estado de la orden anterior"


def test_a_status_question_with_a_strong_domain_goes_to_that_domain() -> None:
    intencion = _entender(
        "¿Ya está presentada la declaración de la renta de 2025?", [FISCAL, PRUEBA], chat_history=TRAS_LA_ORDEN
    ).intencion
    assert [e.especialista for e in intencion.encargos] == [CLAVE_FISCAL]


# --------------------------------------------------------------------------- #
# The clarification when the rules have no candidate
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("fichas", "esperada"),
    [
        (
            [FISCAL],
            "¿Me lo concretas un poco? Puedo ayudarte con impuestos: dime de qué se trata y qué necesitas saber.",
        ),
        (
            [FISCAL, PRUEBA],
            "¿Me lo concretas un poco? Puedo ayudarte con impuestos y gestiones (prueba): dime de qué se trata y qué "
            "necesitas saber.",
        ),
        ([], "¿Me lo concretas un poco? Dime de qué se trata y qué necesitas saber."),
    ],
    ids=["un-especialista", "dos-especialistas", "ninguno"],
)
def test_with_no_candidate_the_clarification_lists_what_the_active_specialists_cover(fichas, esperada) -> None:
    intencion = _entender("¿Y lo otro qué?", fichas).intencion
    assert intencion.aclaracion == esperada and not intencion.encargos


def test_the_clarification_never_leaves_an_empty_list() -> None:
    tres = [FISCAL, PRUEBA, FichaEspecialista(clave="luz", nombre="Luz", descripcion="Factura de la luz.")]
    aclaracion = _entender("¿Y lo otro qué?", tres).intencion.aclaracion
    assert aclaracion is not None and "con :" not in aclaracion
    assert "Puedo ayudarte con impuestos, gestiones (prueba) y luz:" in aclaracion
