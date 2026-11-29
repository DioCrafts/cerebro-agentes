"""The tax module through the contract: same tools, same notices (its code now lives in modulos/fiscal)."""

from __future__ import annotations

from datetime import date

from asistente.ambitos.fiscal import MODULO
from asistente.ambitos.fiscal.avisos import ejecutar_para_caso
from asistente.nucleo.agent.evidence import EvidenceLedger
from asistente.nucleo.agent.providers.base import ToolCall
from asistente.nucleo.agent.tools import Toolbox
from asistente.nucleo.gemelo import GemeloDigital
from asistente.nucleo.modulos.contrato import ContextoModulo, Modulo
from asistente.nucleo.proactive.store import NotificationStore
from tests.gemelos import gemelo, hecho

PERFIL = {"rendimiento_trabajo_bruto": 30000.0, "retenciones": 4000.0, "comunidad_autonoma": "Madrid"}
NOV = date(2026, 11, 12)


def _case() -> GemeloDigital:
    return gemelo(
        "c-fiscal", "u", ejercicio=2026, ambito_territorial="ES", facts=[hecho(k, v) for k, v in PERFIL.items()]
    )


def test_it_satisfies_the_contract_and_keeps_its_tool_names() -> None:
    assert isinstance(MODULO, Modulo)
    nombres = {h.spec.name for h in MODULO.herramientas}
    assert {"calcular_irpf", "optimizar_impuestos", "calendario_fiscal"} <= nombres
    # The corpus search and the case tools stay core tools of the agent.
    assert not nombres & {"buscar_fuentes", "registrar_hechos", "consultar_expediente"}
    assert all(h.efecto == "lectura" for h in MODULO.herramientas)
    assert any(f.identificador == "BOE-A-2006-20764" for f in MODULO.fuentes)


def test_a_tool_through_the_contract_says_what_the_engine_says() -> None:
    """Since 0a6d6de the tax module declares no direct tools (``directas = ()``): the central toolbox no longer
    offers ``calcular_irpf`` and the tool runs through the contract, as the tax engine on the twin computes it."""
    from asistente.ambitos.fiscal.herramientas import EjecucionFiscal

    herramienta = next(h for h in MODULO.herramientas if h.spec.name == "calcular_irpf")
    resultado = herramienta.ejecutar({"ejercicio": 2026}, ContextoModulo(perfil=PERFIL, hoy=NOV, case_id="c-fiscal"))
    motor = EjecucionFiscal(ledger=EvidenceLedger(), gemelo=_case()).manejadores()["calcular_irpf"]({"ejercicio": 2026})
    assert not resultado.es_error and not motor.es_error
    assert resultado.contenido == motor.contenido.replace("[F1] ", "")
    fuera = Toolbox(searcher=None, ledger=EvidenceLedger(), gemelo=_case()).execute(  # type: ignore[arg-type]
        ToolCall(id="1", name="calcular_irpf", arguments={"ejercicio": 2026})
    )
    assert fuera.content == "Herramienta no disponible: calcular_irpf."


def test_its_notices_are_the_jobs_notices(tmp_path) -> None:
    avisos = MODULO.avisos(ContextoModulo(perfil=PERFIL, hoy=NOV, case_id="c-fiscal"))
    store = NotificationStore(str(tmp_path / "n.db"))
    assert ejecutar_para_caso(_case(), hoy=NOV, store=store) == {"plazo": 0, "fin_de_ejercicio": 1}
    (nota,) = store.list("c-fiscal")
    (aviso,) = avisos
    assert (aviso.clave, aviso.titulo, aviso.cuerpo, aviso.importe) == (nota.key, nota.title, nota.body, nota.amount)
    assert aviso.sustituye_prefijo == "fin_de_ejercicio:2026:"
    # The inbox keeps writing them exactly as before.
    assert MODULO.ejecutar_en_bandeja(_case(), hoy=NOV, store=store) == {"plazo": 0, "fin_de_ejercicio": 0}


def test_la_retencion_de_profesionales_tiene_herramienta_y_sus_cifras_se_leen_bien() -> None:
    """The engine of art. 95.1 RIRPF had no tool; and the result line writes decimals with a comma, so the figures
    reader does not take «15.000» (a rate) for fifteen thousand."""
    from decimal import Decimal

    from asistente.ambitos.fiscal.herramientas import EjecucionFiscal
    from asistente.nucleo.cerebro.colaboracion.cifras import numeros_de

    ejecucion = EjecucionFiscal(ledger=EvidenceLedger(), gemelo=None)
    general = ejecucion.manejadores()["calcular_retencion_profesional"]({"ejercicio": 2025})
    inicio = ejecucion.manejadores()["calcular_retencion_profesional"]({"ejercicio": 2025, "inicio_actividad": True})
    assert not general.es_error and not inicio.es_error, general.contenido
    linea = next(x for x in general.contenido.splitlines() if x.startswith("Resultado:"))
    assert "tipo_porcentaje = 15" in linea and "." not in linea.split("tipo_porcentaje = ")[1].split(";")[0]
    valores = {n.valor for n in numeros_de(linea)}
    assert Decimal(15) in valores and Decimal(15000) not in valores
    assert "tipo_porcentaje = 7" in inicio.contenido


def test_las_calculadoras_fiscales_declaran_sus_cifras() -> None:
    from asistente.ambitos.fiscal.herramientas import EjecucionFiscal

    ejecucion = EjecucionFiscal(ledger=EvidenceLedger(), gemelo=None)
    resultado = ejecucion.manejadores()["calcular_rendimiento_actividad"](
        {"ejercicio": 2025, "ingresos_integros": 40000, "suministros": 1200}
    )
    assert not resultado.es_error, resultado.contenido
    assert resultado.cifras and all(c.unidad == "EUR" and c.ejercicio == 2025 for c in resultado.cifras)
    assert all(c.literal in resultado.contenido for c in resultado.cifras)


def test_el_ahorro_entre_escenarios_del_irpf_es_una_cifra_del_calculo_y_pasa_la_puerta() -> None:
    """«¿Cuánto ahorro si aporto 1.500 € al plan?»: calcular_irpf compara dos escenarios. La diferencia entra en el
    resultado y se declara, así que el informe del especialista fiscal la lleva como cifra suya y la puerta no la toma
    por una resta hecha por el modelo.

    Desde 0a6d6de el especialista fiscal es un ámbito más (``EspecialistaDeModulo``, ``colaboracion/modulos.py``) y
    ``cerebro/fiscal.py`` (con su ``LedgerAnotado``, un fragmento por escenario) se retiró: la herramienta corre por
    el contrato, su resultado es UN fragmento y sus cifras se leen de ese texto (``_Caja._registrar``)."""
    from asistente.ambitos.fiscal.herramientas import EjecucionFiscal
    from asistente.nucleo.cerebro.colaboracion import revisar_cifras
    from asistente.nucleo.cerebro.colaboracion.cifras import extraer_cifras
    from asistente.nucleo.cerebro.colaboracion.modulos import renderizar_resultado
    from asistente.nucleo.cerebro.contrato import InformeEspecialista

    argumentos = {
        "ejercicio": 2025,
        "datos": {"rendimiento_trabajo_bruto": 40000, "cotizaciones_seguridad_social": 2540},
        "escenarios": [
            {"nombre": "sin plan", "cambios": {}},
            {"nombre": "con plan", "cambios": {"aportacion_plan_pensiones": 1500}},
        ],
    }
    # The engine declares the saving as a figure of the calculation.
    motor = EjecucionFiscal(ledger=EvidenceLedger(), gemelo=None).manejadores()["calcular_irpf"](dict(argumentos))
    assert not motor.es_error, motor.contenido
    (ahorro,) = [c for c in motor.cifras if "frente a" in c.concepto]
    assert ahorro.valor > 0 and ahorro.unidad == "EUR" and ahorro.literal in motor.contenido

    # What the tax specialist registers: the tool through the contract, one fragment, its figures read from it.
    herramienta = next(h for h in MODULO.herramientas if h.spec.name == "calcular_irpf")
    resultado = herramienta.ejecutar(argumentos, ContextoModulo(perfil={}, hoy=NOV, case_id="c-fiscal"))
    assert not resultado.es_error, resultado.contenido
    texto = renderizar_resultado(resultado)
    assert f"Frente a «sin plan»: ahorra {ahorro.literal}" in texto
    ledger = EvidenceLedger()
    fid = ledger.register(
        text=texto, metadata={"title": "Impuestos · calcular_irpf", "source": "modulo://f"}
    ).fragment_id
    cifras = extraer_cifras(texto, especialista="fiscal", fragment_id=fid, herramienta="calcular_irpf")
    assert ahorro.valor in [c.valor for c in cifras]

    respuesta = f"Si aportas 1.500 € al plan, tu IRPF baja {ahorro.literal} [{fid}]."
    informe = InformeEspecialista(
        encargo_id="e1",
        especialista="fiscal",
        nombre="Impuestos",
        estado="ok",
        texto=respuesta,
        cifras=cifras,
        fragment_ids=[fid],
    )
    usuario = ["Gano 40.000 € brutos; ¿cuánto ahorro si aporto 1.500 € al plan de pensiones?"]
    sintesis = f"Según Impuestos, aportando 1.500 € al plan pagas {ahorro.literal} menos de IRPF [{fid}]."
    assert revisar_cifras(sintesis, [informe], ledger=ledger, textos_usuario=usuario).violaciones == []
