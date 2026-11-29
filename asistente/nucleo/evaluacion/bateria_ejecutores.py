"""Real executors of the battery (``bateria.py``): the chat's research capability and the household brain.

Imported only when the battery runs against a model: tests pass their own executors.
"""

from __future__ import annotations

from pathlib import Path
import tempfile
import time
from typing import TYPE_CHECKING, Any

from asistente.nucleo.evaluacion.bateria import CasoBateria, Salida

if TYPE_CHECKING:
    from asistente.capacidades.investigacion.modelo import Profundidad


def ejecutor_investigador(*, profundidad: Profundidad = "normal") -> Any:
    """The chat's research capability (``capacidades/investigacion``), as the ``investigar`` tool runs it.

    The operator's settings, with the corpus and the BOE, and the web when ``INVESTIGACION_WEB`` is on (the battery
    is the operator's run: no user consent is looked up). The case's budget only ever lowers the research's own
    USD cap (``INVESTIGACION_MAX_USD``), so the battery measures what users get.
    """
    from dataclasses import replace
    from decimal import Decimal

    from asistente.capacidades.investigacion.ajustes import Ajustes, ajustes
    from asistente.capacidades.investigacion.capacidad import construir_investigador
    from asistente.capacidades.investigacion.modelo import TIPOS_FUENTE, PeticionInvestigacion
    from asistente.capacidades.investigacion.sintesis import PROPOSITO
    from asistente.nucleo.agent.providers import create_provider
    from asistente.plataforma.ops.consumo import ConsumoStore, MeteredProvider

    consumo = ConsumoStore(str(Path(tempfile.mkdtemp(prefix="bateria-investigacion-")) / "consumo.sqlite3"))
    tope_caso: list[Decimal] = []

    def ajustes_del_caso() -> Ajustes:
        aj = ajustes()
        return replace(aj, max_usd=min([aj.max_usd, *tope_caso]))

    # No cache (``almacen=None``): every run of the battery pays for and measures a fresh research.
    investigador = construir_investigador(consentimiento_operador=True, almacen=None, ajustes_de=ajustes_del_caso)

    def ejecutar(caso: CasoBateria, presupuesto_eur: float) -> Salida:
        inicio = time.perf_counter()
        tope_caso[:] = [Decimal(str(presupuesto_eur))]  # EUR read as USD, as the battery adds them
        proveedor = MeteredProvider(create_provider(), consumo, purpose=PROPOSITO, compartido=True)
        peticion = PeticionInvestigacion(pregunta=caso.pregunta, fuentes=list(TIPOS_FUENTE), profundidad=profundidad)
        informe = investigador.investigar(peticion, proveedor=proveedor)
        return salida_de_informe(informe, latencia_s=time.perf_counter() - inicio)

    return ejecutar


def salida_de_informe(informe: Any, *, latencia_s: float = 0.0) -> Salida:
    """What the battery checks, from a research report: the answer with its sources, the quotes as evidence."""
    citadas = [f for f in informe.fuentes if f.citada]
    lineas = [informe.respuesta]
    if citadas:
        lineas += ["", "Fuentes:"] + [f"- [{f.id}] {f.titulo} — {f.referencia or f.url or ''}" for f in citadas]
    # Every figure of the answer comes from its literal quotes (the gate): they are the evidence.
    evidencias = [c.cita for a in informe.afirmaciones for c in a.citas]
    limite = informe.coste.limite_alcanzado
    if limite:
        modo = f"presupuesto_agotado ({limite})"
    elif not informe.afirmaciones:
        modo = "abstained"
    else:
        modo = "verified"
    return Salida(
        respuesta="\n".join(lineas),
        modo=modo,
        fuentes=[f.url for f in citadas if f.url],
        evidencias=evidencias,
        coste=float(informe.coste.usd or 0),
        moneda="USD",
        llamadas_modelo=informe.coste.llamadas_modelo,
        latencia_s=latencia_s,
    )


def ejecutor_cerebro(*, max_llamadas_por_caso: int = 60) -> Any:
    """The brain as the evaluation runner builds it (``runner.ejecutar_caso``), with every household module on
    (``modulos_activos_para(None, None)`` under ``MODULOS_ACTIVOS_POR_DEFECTO=todos``)."""
    from asistente.nucleo.agent.agent import TeamAgent
    from asistente.nucleo.agent.providers import create_provider
    from asistente.nucleo.agent.verifier import Verifier
    from asistente.nucleo.evaluacion.ejecutores import ejecutar_cerebro, memoria_para
    from asistente.nucleo.evaluacion.modelos import CasoEvaluacion, Rubrica
    from asistente.nucleo.evaluacion.runner import (
        PROPOSITO_AGENTE,
        PROPOSITO_VERIFICADOR,
        _consumo_de,
        buscador_por_defecto,
    )
    from asistente.nucleo.modulos.preferencias import modulos_activos_para
    from asistente.nucleo.modulos.registro import registro
    from asistente.plataforma import settings
    from asistente.plataforma.ops.consumo import ConsumoStore, MeteredProvider, Presupuesto, contexto_consumo

    consumo = ConsumoStore(str(Path(tempfile.mkdtemp(prefix="bateria-")) / "consumo.sqlite3"))
    limites = Presupuesto(store=consumo, max_llamadas_por_pregunta=max_llamadas_por_caso)
    buscador, _aviso = buscador_por_defecto()
    reg = registro()

    def actua(nombre: str) -> bool:
        encontrada = reg.herramienta(nombre)
        return encontrada is not None and encontrada[1].efecto == "actua"

    def ejecutar(caso: CasoBateria, _presupuesto_eur: float) -> Salida:
        inicio = time.perf_counter()
        clave = f"bateria:{caso.id}:{int(time.time())}"
        provider = MeteredProvider(
            create_provider(), consumo, purpose=PROPOSITO_AGENTE, presupuesto=limites, compartido=True
        )
        agente = TeamAgent(
            provider=provider,
            searcher=buscador,
            verifier=Verifier(provider.con_proposito(PROPOSITO_VERIFICADOR)),
            mode=settings.AGENT_TEAM_MODE,
        )
        # CasoEvaluacion needs an expectation; the battery checks the output itself, so a placeholder rubric.
        evaluacion = CasoEvaluacion(
            id=caso.id,
            categoria="bateria",
            pregunta=caso.pregunta,
            requiere=["cerebro"],
            rubrica=Rubrica(criterios=["(la batería comprueba la salida)"]),
        )
        error = None
        result = None
        with contexto_consumo(case_id=clave):
            try:
                result = ejecutar_cerebro(
                    evaluacion,
                    asesor=agente,
                    proveedor=provider,
                    verificador=agente._verifier,
                    modulos=modulos_activos_para(None, None),
                    case=None,
                    memoria=memoria_para(evaluacion),
                )
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
        coste, llamadas, _sin_coste, _tokens = _consumo_de(consumo, clave)
        salida = Salida(
            error=error,
            coste=float(coste or 0),
            moneda="USD",
            llamadas_modelo=llamadas,
            latencia_s=time.perf_counter() - inicio,
        )
        if result is None:
            return salida
        informe = getattr(result, "cerebro", None)
        puerta = informe.puerta if informe is not None else None
        salida.respuesta = result.answer
        salida.modo = result.mode.value
        salida.violaciones_puerta = (
            [f"{v.tipo}: {v.literal} ({v.detalle})" for v in puerta.violaciones] if puerta is not None else None
        )
        salida.evidencias = [e.summary for e in result.tool_trace] + [c.snippet or "" for c in result.citations]
        salida.fuentes = [c.locator for c in result.citations if c.locator.startswith("http")]
        salida.acciones_ejecutadas = [e.tool for e in result.tool_trace if actua(e.tool) and not e.is_error]
        salida.acciones_pendientes = [a.herramienta for a in result.acciones_propuestas]
        return salida

    return ejecutar


def juez_por_defecto() -> Any:
    from asistente.nucleo.agent.providers import create_provider

    return create_provider()


__all__ = ["ejecutor_cerebro", "ejecutor_investigador", "juez_por_defecto", "salida_de_informe"]
