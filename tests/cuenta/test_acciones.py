"""Pending actions say where they came from, what leaves, whether it can be undone and from which conversation."""

from __future__ import annotations

from types import SimpleNamespace

from asistente.nucleo.modulos import puertas
from asistente.nucleo.modulos.acciones import AccionPendiente, AccionStore, preparar
from asistente.nucleo.modulos.contrato import ContextoModulo
from tests.cuenta.conftest import Agenda


def _herramienta(agenda: Agenda, nombre: str):
    assert agenda.modulo is not None
    return next(h for h in agenda.modulo.herramientas if h.spec.name == nombre)


def test_el_resumen_no_lleva_nombres_internos_de_argumentos(agenda: Agenda) -> None:
    argumentos = {
        "calendario": "familia@example.com",
        "texto": "Pagar el IBI",
        "fecha_aviso": "2026-12-01",
        "contenido_base64": "UEsDBBQ...",
    }
    accion = preparar(
        case_id="c",
        modulo=agenda.modulo,
        herramienta=_herramienta(agenda, "agenda_crear_recordatorio"),
        argumentos=argumentos,
        origen="especialista",
        conversacion_id="conversacion-1",
    )
    assert accion.resumen == "Agenda — Crea un recordatorio (4 datos)."
    for nombre in argumentos:
        assert nombre not in accion.resumen
    etiquetas = {d.etiqueta: d.valor for d in accion.datos_que_salen}
    # The schema's title, the first clause of its description, the name as words; a file is never shown.
    assert etiquetas == {
        "Calendario": "familia@example.com",
        "Lo que dirá el recordatorio": "Pagar el IBI",
        "Fecha aviso": "2026-12-01",
        "Contenido base64": "(fichero adjunto)",
    }
    assert accion.destinatario == "familia@example.com"
    assert accion.reversible is True
    assert accion.origen == "especialista" and accion.conversacion_id == "conversacion-1"
    no = preparar(
        case_id="c",
        modulo=agenda.modulo,
        herramienta=_herramienta(agenda, "agenda_enviar_carta"),
        argumentos={},
        origen="tarea",
    )
    assert no.reversible is False and no.resumen == "Agenda — Envía una carta certificada (sin datos adicionales)."


def test_las_acciones_guardadas_antes_se_siguen_leyendo(db: str) -> None:
    import sqlite3

    viejo = (
        '{"id": "acc_1", "case_id": "c", "modulo": "m", "herramienta": "h", "argumentos": {}, "resumen": "r", '
        '"estado": "pendiente", "created_at": "2026-01-01T00:00:00Z", "decided_at": null, "iniciada_at": null, '
        '"resultado": null, "es_error": false}'
    )
    AccionStore(db).list("c")  # creates the table
    conn = sqlite3.connect(db)
    with conn:
        conn.execute(
            "INSERT INTO acciones_pendientes (id, case_id, estado, payload_json) VALUES ('acc_1', 'c', 'pendiente', ?)",
            (viejo,),
        )
    conn.close()
    [accion] = AccionStore(db).list("c")
    assert accion.origen == "especialista" and accion.reversible is False and accion.datos_que_salen == []


def test_la_puerta_anota_el_origen_de_quien_llama(agenda: Agenda) -> None:
    guardadas: list[AccionPendiente] = []
    contexto = ContextoModulo(perfil={}, hoy=None, case_id="c")  # type: ignore[arg-type]
    for politica, origen in (
        (puertas.POLITICA_TAREA_ACCION, "tarea"),
        (puertas.POLITICA_CLIENTE_MCP, "cliente_mcp"),
    ):
        salida = puertas.ejecutar_herramienta(
            agenda.modulo,
            _herramienta(agenda, "agenda_crear_recordatorio"),
            {"calendario": "yo", "texto": "x"},
            contexto,
            politica=politica,
            bandeja=lambda a: guardadas.append(a) or a,
        )
        assert salida.accion is not None and salida.accion.origen == origen, politica.nombre


def test_el_turno_anota_la_conversacion_de_procedencia(db: str) -> None:
    from asistente.plataforma.api.api import _guardar_acciones

    propuesta = AccionPendiente(case_id="c", modulo="m", herramienta="h", resumen="r")
    resultado = SimpleNamespace(acciones_propuestas=[propuesta, propuesta])
    [guardada] = _guardar_acciones(resultado, AccionStore(db), "conversacion-7")  # type: ignore[arg-type]
    assert guardada.conversacion_id == "conversacion-7"


def test_una_accion_lanzada_desde_la_interfaz_es_del_usuario(agenda: Agenda, cliente) -> None:
    case_id = cliente.post("/cases", json={"user_id": "u1"}).json()["gemelo_id"]
    r = cliente.post(
        "/modulos/agenda/herramientas/agenda_enviar_carta",
        json={"case_id": case_id, "argumentos": {"calendario": "notaria@example.com", "texto": "Hola"}},
    )
    assert r.status_code == 200, r.text
    accion = r.json()["accion"]
    assert accion["origen"] == "usuario" and accion["destinatario"] == "notaria@example.com"
    assert agenda.llamadas == []  # an acting tool only queues
