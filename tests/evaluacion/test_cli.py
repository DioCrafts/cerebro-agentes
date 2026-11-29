"""The command line: model-free CI part, the operator's review flow, prompt registration."""

from __future__ import annotations

import json
from pathlib import Path
import shutil

from click.testing import CliRunner
import pytest

from asistente.nucleo.decision.schemas import CaseState, Fact, FactValueType
from asistente.nucleo.decision.state_store_sqlite import SQLiteCaseStateStore
from asistente.nucleo.evaluacion import suite as s
from asistente.nucleo.evaluacion import variantes as v
from asistente.nucleo.evaluacion.captura import CONSENTIMIENTO_VERSION, FeedbackEntrada, FeedbackStore, capturar
from asistente.plataforma.cli.evaluacion import cli

PRESTAMO = {
    "capital_inicial": "100000",
    "fecha_firma": "2020-01-15",
    "plazo_meses": 300,
    "tipo": "fijo",
    "tipo_inicial": "3",
}


@pytest.fixture
def suite_copia(tmp_path: Path) -> Path:
    destino = tmp_path / "casos"
    destino.mkdir()
    shutil.copy(s.CASOS_DIR / "suite.json", destino / "suite.json")
    for nombre in ("modulo/hipoteca-proxima-cuota.json", "calculo_fiscal/modelo-303-trimestre.json"):
        (destino / nombre).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(s.CASOS_DIR / nombre, destino / nombre)
    return destino


def test_validar_and_replay_are_the_model_free_ci_part(suite_copia: Path) -> None:
    runner = CliRunner()
    resultado = runner.invoke(cli, ["validar", "--casos", str(suite_copia)])
    assert resultado.exit_code in (0, 1)  # 1 only while an integrated prompt waits for registration
    assert "2 casos" in resultado.output
    resultado = runner.invoke(cli, ["run", "--reproduccion", "--casos", str(suite_copia)])
    assert resultado.exit_code == 0, resultado.output
    assert "Aprobados: 2/2" in resultado.output

    # A failing replay makes the command fail (the CI job goes red).
    ruta = suite_copia / "modulo" / "hipoteca-proxima-cuota.json"
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["guion"]["cerebro"][-1]["texto"] = "Tu cuota es de 1,00 €."
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    resultado = runner.invoke(cli, ["run", "--reproduccion", "--casos", str(suite_copia)])
    assert resultado.exit_code == 1 and "falta la cifra «cuota»" in resultado.output


def _db_con_feedback(tmp_path: Path, **correccion) -> tuple[str, str]:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "state.sqlite3")
    cases = SQLiteCaseStateStore(db)
    case = CaseState(
        case_id="case_1",
        user_id="u1",
        jurisdiction="ES",
        tax_period="2026",
        facts=[
            Fact(
                fact_id="fact_hipoteca_prestamo",
                name="hipoteca_prestamo",
                value=json.dumps(PRESTAMO),
                value_type=FactValueType.STRING,
                source="usuario",
                confidence=1.0,
            )
        ],
    )
    cases.save_case(case)
    pregunta = "¿Cuál es la cuota de mi hipoteca? Soy ana@example.com"
    cases.append_audit_event(
        "case_1",
        {
            "event_type": "agent_answer",
            "input": pregunta,
            "mode": "verified",
            "tool_trace": [
                {"tool": "hipoteca_cuadro", "agent": "especialista_hipoteca", "arguments": {"fecha": "2026-03-20"}},
            ],
            "claims": [],
            "informe_cerebro": {
                "intencion": {
                    "tipo": "ambito",
                    "encargos": [{"id": "e1", "especialista": "hipoteca", "pregunta": "Cuota de la hipoteca"}],
                    "confianza": 0.9,
                    "origen": "reglas",
                },
                "ruta": "sintesis",
                "informes": [{"encargo_id": "e1", "especialista": "hipoteca", "nombre": "Hipoteca", "estado": "ok"}],
            },
        },
    )
    registro = capturar(
        FeedbackEntrada(
            case_id="case_1",
            pregunta=pregunta,
            respuesta="Tu cuota es de 500,00 €.",
            valoracion="negativa",
            tipo="cifra_erronea",
            guardar_para_evaluacion=True,
            version_consentimiento=CONSENTIMIENTO_VERSION,
            **correccion,
        ),
        FeedbackStore(db),
        case=cases.get_case("case_1"),
        cases=cases,
    )
    return db, registro.id


def test_the_operator_reviews_and_promotes_a_case(tmp_path: Path, suite_copia: Path) -> None:
    db, feedback_id = _db_con_feedback(tmp_path, cifra_correcta="474,21 €")
    runner = CliRunner()
    salida = runner.invoke(cli, ["casos", "pendientes", "--db", db]).output
    assert feedback_id in salida and "cifra_erronea" in salida
    assert "474,21" in runner.invoke(cli, ["casos", "ver", feedback_id, "--db", db]).output

    borrador = tmp_path / "borrador.json"
    resultado = runner.invoke(cli, ["casos", "borrador", feedback_id, "--db", db, "--out", str(borrador)])
    assert resultado.exit_code == 0, resultado.output
    caso = json.loads(borrador.read_text(encoding="utf-8"))
    assert "[correo]" in caso["pregunta"] and any(e["tipo"] == "cifra" for e in caso["expectativas"])

    base = ["casos", "promover", feedback_id, "--db", db, "--casos", str(suite_copia), "--desde", str(borrador)]
    sin_confirmar = runner.invoke(cli, [*base, "--revisor", "Operadora"])
    assert sin_confirmar.exit_code != 0 and "--confirmo-anonimizado" in sin_confirmar.output

    # Anything that still looks personal is refused.
    caso_con_dni = {**caso, "pregunta": caso["pregunta"] + " DNI 12345678Z"}
    sucio = tmp_path / "sucio.json"
    sucio.write_text(json.dumps(caso_con_dni), encoding="utf-8")
    rechazo = runner.invoke(
        cli,
        [
            "casos",
            "promover",
            feedback_id,
            "--db",
            db,
            "--casos",
            str(suite_copia),
            "--desde",
            str(sucio),
            "--revisor",
            "Operadora",
            "--confirmo-anonimizado",
        ],
    )
    assert rechazo.exit_code != 0 and "datos personales" in rechazo.output

    ok = runner.invoke(cli, [*base, "--revisor", "Operadora", "--confirmo-anonimizado"])
    assert ok.exit_code == 0, ok.output
    # A real case never enters the repository: it is in the PRIVATE database, linked to its case for erasure.
    assert not (suite_copia / "regresion").exists()
    from asistente.nucleo.evaluacion.privado import store_de

    (real,) = store_de(db).todos()
    assert real.case_id == "case_1" and real.feedback_id == feedback_id
    assert real.caso.origen.revisado_por == "Operadora" and real.caso.origen.referencia.startswith("fb-")
    assert FeedbackStore(db).get(feedback_id).estado == "promovido"  # type: ignore[union-attr]
    revision = SQLiteCaseStateStore(db).list_audit_events("case_1")[-1]
    assert revision["event_type"] == "evaluacion_revision" and revision["estado"] == "promovido"
    # It runs with the suite and its expected figure still comes from the calculator.
    assert s.validar(suite_copia, casos=[real.caso]).ok
    listado = runner.invoke(cli, ["casos-reales", "listar", "--casos-reales-db", store_de(db).db_path])
    assert real.id in listado.output and "vigente" in listado.output
    otra_vez = runner.invoke(cli, [*base, "--revisor", "Operadora", "--confirmo-anonimizado"])
    assert otra_vez.exit_code != 0 and "no pendiente" in otra_vez.output


def test_discard_and_signals(tmp_path: Path) -> None:
    db, feedback_id = _db_con_feedback(tmp_path)
    runner = CliRunner()
    assert runner.invoke(cli, ["casos", "descartar", feedback_id, "--db", db]).exit_code == 0
    assert "No hay casos pendientes" in runner.invoke(cli, ["casos", "pendientes", "--db", db]).output
    estadisticas = json.loads(runner.invoke(cli, ["casos", "estadisticas", "--db", db]).output)
    assert estadisticas["por_estado"] == {"descartado": 1}
    senales = json.loads(runner.invoke(cli, ["senales", "--db", db]).output)
    assert senales["total"] == 0


def test_registering_a_prompt_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    registro = tmp_path / "registro.json"
    shutil.copy(v.REGISTRO_PROMPTS, registro)
    runner = CliRunner()
    ambos = runner.invoke(cli, ["prompts", "registrar", "--rol", "agente"])
    assert ambos.exit_code != 0 and "uno de los dos" in ambos.output

    # The current text of the specialist prompt is already registered: nothing to do.
    with pytest.raises(ValueError, match="no ha cambiado"):
        v.registrar_version("especialista", nota="x", ruta=registro)
    monkeypatch.setattr(v._prompts, "SPECIALIST_SYSTEM_PROMPT", v.texto_integrado("especialista") + "\nNuevo.")
    nueva = v.registrar_version("especialista", nota="Probado sin modelo", ruta=registro)
    assert nueva.version == "especialista@2"
    assert v.cargar_registro(registro)["especialista"][-1].nota == "Probado sin modelo"
    # The repository's registry was not touched.
    assert v.cargar_registro()["especialista"][-1].version == "especialista@1"


SINTETICOS = Path(__file__).parent / "datos" / "casos_reales_sinteticos.json"


def test_the_review_queue_from_the_command_line(tmp_path: Path) -> None:
    db, _feedback_id = _db_con_feedback(tmp_path, cifra_correcta="474,21 €")
    runner = CliRunner()
    cola = runner.invoke(cli, ["casos", "cola", "--db", db])
    assert cola.exit_code == 0 and "Cifra equivocada" in cola.output and "[correo]" in cola.output
    candidato_id = cola.output.split()[0]
    detalle = runner.invoke(cli, ["casos", "candidato", candidato_id, "--db", db])
    assert "example.com" not in detalle.output and "enmascarado" in detalle.output

    edicion = tmp_path / "edicion.json"
    edicion.write_text(
        json.dumps(
            {
                "categoria": "regresion",
                "esperado": {
                    "especialistas_obligatorios": ["hipoteca"],
                    "cifras_prohibidas": ["500,00 €"],
                    "cifra_esperada": {"herramienta": "hipoteca_cuadro", "argumentos": {"fecha": "2026-03-20"}},
                },
            }
        ),
        encoding="utf-8",
    )
    ok = runner.invoke(cli, ["casos", "aceptar", candidato_id, "--db", db, "--desde", str(edicion)])
    assert ok.exit_code == 0, ok.output
    assert "base privada" in ok.output
    otra = runner.invoke(cli, ["casos", "rechazar", candidato_id, "--db", db, "--motivo", "ya está"])
    assert otra.exit_code != 0 and "aceptado" in otra.output
    assert "No hay casos candidatos" in runner.invoke(cli, ["casos", "cola", "--db", db]).output
    assert runner.invoke(cli, ["casos", "detectar", "--db", db]).exit_code == 0


def test_real_cases_replay_without_a_model_and_only_opt_in_with_a_model() -> None:
    runner = CliRunner()
    comprobar = runner.invoke(cli, ["casos-reales", "comprobar", "--desde", str(SINTETICOS)])
    assert comprobar.exit_code == 0, comprobar.output
    assert "3 casos reales siguen detectando su error" in comprobar.output
    sin_opt_in = runner.invoke(cli, ["casos-reales", "reproducir", "--desde", str(SINTETICOS)])
    assert sin_opt_in.exit_code != 0 and "--modelo-real" in sin_opt_in.output
    sin_tope = runner.invoke(cli, ["casos-reales", "reproducir", "--desde", str(SINTETICOS), "--modelo-real"])
    assert sin_tope.exit_code != 0 and "--presupuesto-usd" in sin_tope.output


def test_the_synthetic_real_cases_are_not_real_data() -> None:
    datos = json.loads(SINTETICOS.read_text(encoding="utf-8"))
    assert all(d["case_id"] is None and d["user_id"] is None for d in datos)
    from asistente.nucleo.evaluacion.captura import comprobar_anonimizado
    from asistente.nucleo.evaluacion.privado import CasoReal

    assert all(comprobar_anonimizado(CasoReal.model_validate(d).caso) == [] for d in datos)
