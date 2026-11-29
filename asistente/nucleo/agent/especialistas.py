"""Consulting a household module's specialist outside a chat turn (luz, hipoteca, suscripciones…).

In the chat the brain runs the module specialists itself (``cerebro/colaboracion/modulos.py``). A long-running task
(``asistente.nucleo.tareas.motor``) asks one with :meth:`Coordinador.consultar`: a bounded sub-agent (the same loop
as the team's researchers, :func:`asistente.nucleo.agent.team.run_subagent`) whose tools are ONLY the module's tools
plus ``leer_expediente``, and whose system prompt carries the module's ``instrucciones``.

What the core guarantees, whatever the module does:

* every tool result is registered in the run's evidence ledger as a citable fragment (authority
  ``CALCULADORA``), so the specialist's figures keep the ``[F#]`` of the calculation that produced them;
* a tool with ``efecto="actua"`` is never executed here: the call becomes a pending action that only runs
  after the owner of the case confirms it (see :mod:`asistente.nucleo.modulos.acciones`);
* a ``prepara`` tool runs, and its result is labelled as a draft;
* a module can only write the facts it declared, validated (``ContextoModulo.registrar``);
* the specialist sees the shared facts and its own module's, never another module's;
* model calls are metered under the purpose ``especialista:<clave>``;
* a module tool that raises is reported to the model as an error, never crashes the turn.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
import json
import logging
from typing import Any, Protocol

from asistente.nucleo.agent.evidence import EvidenceLedger
from asistente.nucleo.agent.providers.base import LLMProvider, ToolCall, ToolSpec
from asistente.nucleo.agent.team import SubagentRun, run_subagent
from asistente.nucleo.agent.tools import ToolOutcome
from asistente.nucleo.evaluacion.variantes import prompt_activo
from asistente.nucleo.gemelo.modelo import GemeloDigital
from asistente.nucleo.modulos.acciones import AccionPendiente, describir
from asistente.nucleo.modulos.contrato import ContextoModulo, HerramientaModulo, Modulo, ResultadoHerramienta
from asistente.nucleo.modulos.perfil import (
    HechoInvalidoError,
    hechos_para_modulo,
    perfil_de,
    registrar_hechos_de_modulo,
)
from asistente.nucleo.proactive.jobs import hoy_en_espana
from asistente.plataforma import settings

logger = logging.getLogger(__name__)

Emit = Callable[..., None]

READ_PROFILE_TOOL = ToolSpec(
    name="leer_expediente",
    description=(
        "Devuelve los datos del hogar que constan en el expediente del usuario y que puedes usar: los datos "
        "compartidos (comunidad autónoma, estado civil, hijos, ingresos…) y los de tu ámbito. Consúltalo antes "
        "de decir que falta un dato."
    ),
    input_schema={"type": "object", "additionalProperties": False, "properties": {}},
)


def _error(message: str) -> ToolOutcome:
    return ToolOutcome(content=message, summary=message[:120], is_error=True)


def _render(resultado: ResultadoHerramienta) -> str:
    texto = resultado.contenido.strip()
    # Some tools (Luz) already end their text with their own sources line: never write it twice.
    if resultado.citas and not any(linea.startswith("Fuentes: ") for linea in texto.splitlines()):
        texto += "\nFuentes: " + "; ".join(resultado.citas)
    return texto


def _contiene_no_confiable(texto: str | None) -> bool:
    from asistente.capacidades.peticion import contiene_no_confiable

    return contiene_no_confiable(texto)


class CajaExpediente(Protocol):
    """The digital twin the specialists read and write (a task's own box)."""

    gemelo: GemeloDigital | None
    gemelo_changed: bool


class ModuleToolbox:
    """The specialist's tool set: its module's tools plus ``leer_expediente``. Duck-types :class:`Toolbox`."""

    def __init__(self, coordinador: Coordinador, modulo: Modulo) -> None:
        self._coordinador = coordinador
        self._modulo = modulo
        self._herramientas: dict[str, HerramientaModulo] = {h.spec.name: h for h in modulo.herramientas}

    def specs(self) -> list[ToolSpec]:
        return [*(h.spec for h in self._herramientas.values()), READ_PROFILE_TOOL]

    def execute(self, call: ToolCall) -> ToolOutcome:
        if call.arguments_error:
            return _error(f"No se pudo interpretar la llamada: {call.arguments_error}. Reenvíala con JSON válido.")
        if call.name == READ_PROFILE_TOOL.name:
            return self._leer_expediente()
        herramienta = self._herramientas.get(call.name)
        if herramienta is None:
            return _error(f"Herramienta no disponible: {call.name}.")
        if herramienta.efecto == "actua":
            return self._coordinador.proponer_accion(self._modulo, herramienta, call.arguments)
        # CaMeL privilege separation: allow safe public outbound reads without confidential case/PII secrets;
        # escalate to pending user confirmation if secrets or injection patterns are detected (same as modulos.py).
        if herramienta.sale_del_equipo and self._coordinador.leyo_no_confiable:
            guardian = self._coordinador.obtener_guardian_camel()
            if guardian is None:
                return self._coordinador.proponer_accion(self._modulo, herramienta, call.arguments)
            decision = guardian.evaluar_salida_externa(
                call.name,
                call.arguments,
                leyo_no_confiable=True,
            )
            if not decision.permitido or decision.requiere_confirmacion:
                return self._coordinador.proponer_accion(self._modulo, herramienta, call.arguments)
        # After third-party data a draft's writes are captured and wait for the user (see colaboracion/modulos.py).
        retenidos: list[Mapping[str, Any]] = []
        contexto = self._coordinador.contexto(self._modulo)
        if herramienta.efecto == "prepara" and self._coordinador.leyo_no_confiable and contexto.registrar is not None:
            contexto = replace(contexto, registrar=retenidos.append)
        try:
            resultado = herramienta.ejecutar(call.arguments, contexto)
        except Exception as exc:  # a module bug is reported to the model, never crashes the turn
            logger.exception("module tool %s failed", call.name)
            return _error(f"La herramienta {call.name} falló: {type(exc).__name__}: {exc}")
        if not isinstance(resultado, ResultadoHerramienta):
            return _error(f"La herramienta {call.name} no devolvió un resultado válido.")
        if _contiene_no_confiable(resultado.contenido):
            self._coordinador.leyo_no_confiable = True
        if resultado.es_error:
            return _error(resultado.contenido or resultado.resumen or f"La herramienta {call.name} devolvió un error.")
        if retenidos:
            return self._coordinador.proponer_accion(self._modulo, herramienta, call.arguments)
        texto = _render(resultado)
        if herramienta.efecto == "prepara":
            texto = "BORRADOR (no se ha enviado, firmado ni contratado nada):\n" + texto
        fragment = self._coordinador.ledger.register(
            text=texto,
            metadata={
                "title": f"{self._modulo.nombre} · {call.name}",
                "source": f"modulo://{self._modulo.clave}/{call.name}/{len(self._coordinador.ledger) + 1}",
                "source_authority": "CALCULADORA",
                "section": "Borrador del módulo" if herramienta.efecto == "prepara" else "Cálculo del módulo",
            },
        )
        return ToolOutcome(
            content=f"[{fragment.fragment_id}] {texto}",
            summary=f"{resultado.resumen or call.name}: {fragment.fragment_id}"[:160],
        )

    def _leer_expediente(self) -> ToolOutcome:
        perfil = hechos_para_modulo(self._coordinador.perfil(), self._modulo)
        return ToolOutcome(
            content=json.dumps({"hechos": perfil}, ensure_ascii=False, default=str),
            summary=f"{len(perfil)} datos del hogar",
        )


@dataclass
class Coordinador:
    """Per-run state of the module specialists consulted in one run (a task step)."""

    provider: LLMProvider
    ledger: EvidenceLedger
    modulos: Sequence[Modulo]
    emit: Emit
    max_steps: int = field(default_factory=lambda: settings.ESPECIALISTA_MAX_STEPS)
    runs: list[SubagentRun] = field(default_factory=list)
    acciones: list[AccionPendiente] = field(default_factory=list)
    # True once a specialist of this run read third-party data (see ModuleToolbox.execute).
    leyo_no_confiable: bool = False
    guardian_camel: Any | None = None
    _toolbox: CajaExpediente | None = None

    @classmethod
    def para(
        cls, provider: LLMProvider, ledger: EvidenceLedger, modulos: Sequence[Modulo] | None, emit: Emit
    ) -> Coordinador | None:
        """A coordinator when at least one of ``modulos`` has a specialist (the tax module does not); else None."""
        from asistente.nucleo.modulos.ganchos import tiene_especialista

        especialistas = [m for m in modulos or () if tiene_especialista(m)]
        if not especialistas:
            return None
        return cls(provider=provider, ledger=ledger, modulos=especialistas, emit=emit)

    def vincular(self, toolbox: CajaExpediente) -> None:
        """The box whose case is the household profile the specialists read and write."""
        self._toolbox = toolbox

    def obtener_guardian_camel(self) -> Any | None:
        if self.guardian_camel is not None:
            return self.guardian_camel
        try:
            from asistente.capacidades.camel import GuardianFlujoCaMeL

            gemelo = self._toolbox.gemelo if self._toolbox is not None else None
            self.guardian_camel = GuardianFlujoCaMeL.desde_expediente(gemelo=gemelo)
        except Exception:
            logger.exception("could not build GuardianFlujoCaMeL for task specialist coordinator")
        return self.guardian_camel

    # ------------------------------------------------------------------ #

    def perfil(self) -> dict[str, Any]:
        return perfil_de(self._toolbox.gemelo if self._toolbox is not None else None)

    def contexto(self, modulo: Modulo) -> ContextoModulo:
        gemelo = self._toolbox.gemelo if self._toolbox is not None else None

        def registrar(valores: Mapping[str, Any]) -> None:
            toolbox = self._toolbox
            if toolbox is None or toolbox.gemelo is None:
                raise HechoInvalidoError("No hay expediente en el que guardar los datos.")
            toolbox.gemelo = registrar_hechos_de_modulo(
                toolbox.gemelo, modulo, valores, fuente=f"modulo:{modulo.clave}"
            )
            toolbox.gemelo_changed = True

        return ContextoModulo(
            perfil=self.perfil(),
            hoy=hoy_en_espana(),
            case_id=gemelo.gemelo_id if gemelo is not None else None,
            registrar=registrar if gemelo is not None else None,
            gemelo=gemelo,
        )

    def proponer_accion(
        self, modulo: Modulo, herramienta: HerramientaModulo, argumentos: Mapping[str, Any]
    ) -> ToolOutcome:
        gemelo = self._toolbox.gemelo if self._toolbox is not None else None
        if gemelo is None:
            return _error(
                "Esta herramienta actúa fuera de la aplicación y solo puede quedar pendiente de confirmación en un "
                "expediente; esta conversación no tiene expediente. No se ha hecho nada."
            )
        accion = AccionPendiente(
            case_id=gemelo.gemelo_id,
            modulo=modulo.clave,
            herramienta=herramienta.spec.name,
            argumentos=dict(argumentos),
            resumen=describir(modulo.nombre, herramienta.spec.description, argumentos),
        )
        self.acciones.append(accion)
        return ToolOutcome(
            content=(
                "ACCIÓN PENDIENTE DE CONFIRMACIÓN — NO se ha ejecutado. Queda en «Acciones pendientes» del usuario, "
                f"que puede confirmarla o rechazarla: {accion.resumen} Di al usuario que está pendiente de su "
                "confirmación; no digas que se ha hecho."
            ),
            summary=f"acción pendiente de confirmación: {herramienta.spec.name}",
        )

    def consultar(self, modulo: Modulo, pregunta: str, contexto: str = "") -> ToolOutcome:
        """Ask ``modulo``'s specialist ``pregunta`` (``contexto``: what the caller knows that it needs). Its report,
        with the fragments it registered, or an error outcome when it could not answer."""
        pregunta = pregunta.strip()
        contexto = contexto.strip()
        if not pregunta:
            return _error("Falta la pregunta (texto no vacío).")
        agente = f"especialista_{modulo.clave}"
        provider = self.provider
        con_proposito = getattr(provider, "con_proposito", None)
        if callable(con_proposito):
            provider = con_proposito(f"especialista:{modulo.clave}")
        antes = len(self.ledger)
        mensaje = f"<consulta>\n{pregunta}\n</consulta>"
        if contexto:
            mensaje += f"\n\n<contexto_del_asistente>\n{contexto}\n</contexto_del_asistente>"
        # The user's decisions about THIS module only (asistente/nucleo/memoria): never another module's.
        from asistente.nucleo.memoria.agente import bloque_para_especialista

        memoria = bloque_para_especialista(self._toolbox.gemelo if self._toolbox is not None else None, modulo.clave)
        if memoria:
            mensaje += f"\n\n{memoria}"
        mensaje = f"Fecha de hoy: {hoy_en_espana().isoformat()}\n\n{mensaje}"
        self.emit("team", stage="specialist", agent=agente, status="start", modulo=modulo.clave)
        run = run_subagent(
            provider,
            agent=agente,
            system=prompt_activo("especialista").format(
                nombre=modulo.nombre, instrucciones=modulo.instrucciones.strip()
            ),
            toolbox=ModuleToolbox(self, modulo),
            user_message=mensaje,
            max_steps=self.max_steps,
            emit=self.emit,
        )
        self.runs.append(run)
        self.emit("team", stage="specialist", agent=agente, status="done", modulo=modulo.clave)
        nuevos = self.ledger.all()[antes:]
        if not run.memo:
            return _error(
                f"El especialista en «{modulo.nombre}» no ha podido responder. No des cifras de ese ámbito; dile al "
                "usuario que no has podido consultarlo."
            )
        partes = [f"Informe del especialista en «{modulo.nombre}»:\n{run.memo}"]
        if nuevos:
            partes.append("Fragmentos que puedes citar: " + "; ".join(f"[{f.fragment_id}] {f.title}" for f in nuevos))
        else:
            partes.append("El especialista no ha usado ninguna herramienta: su informe no lleva cifras citables.")
        return ToolOutcome(
            content="\n\n".join(partes),
            summary=f"especialista {modulo.clave}: {len(nuevos)} fragmento(s)",
        )


__all__ = ["READ_PROFILE_TOOL", "Coordinador", "ModuleToolbox"]
