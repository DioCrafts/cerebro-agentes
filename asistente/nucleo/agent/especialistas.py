"""Consulting a household module's specialist outside a chat turn (luz, hipoteca, suscripciones…).

In the chat the brain runs the module specialists itself (``cerebro/colaboracion/modulos.py``). A long-running task
(``asistente.nucleo.tareas.motor``) asks one with :meth:`Coordinador.consultar`: a bounded sub-agent (the same loop
as the team's researchers, :func:`asistente.nucleo.agent.team.run_subagent`) whose tools are ONLY the module's tools
plus ``leer_expediente``, and whose system prompt carries the module's ``instrucciones``.

What the core guarantees, whatever the module does:

* every tool result is registered in the run's evidence ledger as a citable fragment (authority
  ``CALCULADORA``), so the specialist's figures keep the ``[F#]`` of the calculation that produced them;
* every tool runs through the effect gates (:mod:`asistente.nucleo.modulos.puertas`, ``POLITICA_ESPECIALISTA``): a
  tool with ``efecto="actua"`` becomes a pending action that only runs after the owner of the case confirms it;
  after third-party data, outbound reads and writes wait too (the run's ``marca_terceros``); every calculator
  checks its figures against the consultation's question and the run's ledger (``procedencia``);
* a ``prepara`` tool runs, and its result is labelled as a draft;
* a module can only write the facts it declared, validated (``ContextoModulo.registrar``);
* the specialist sees the shared facts and its own module's, never another module's;
* model calls are metered under the purpose ``especialista:<clave>``;
* a module tool that raises is reported to the model as an error, never crashes the turn.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
import json
import logging
from threading import Event
from typing import Any, Protocol

from asistente.nucleo.agent.evidence import EvidenceLedger
from asistente.nucleo.agent.procedencia import ProcedenciaCifras
from asistente.nucleo.agent.providers.base import LLMProvider, ToolCall, ToolSpec
from asistente.nucleo.agent.team import SubagentRun, run_subagent
from asistente.nucleo.agent.tools import ToolOutcome
from asistente.nucleo.evaluacion.variantes import prompt_activo
from asistente.nucleo.gemelo.modelo import GemeloDigital
from asistente.nucleo.modulos.acciones import AccionPendiente
from asistente.nucleo.modulos.contrato import ContextoModulo, HerramientaModulo, Modulo
from asistente.nucleo.modulos.perfil import (
    HechoInvalidoError,
    hechos_para_modulo,
    perfil_de,
    registrar_hechos_de_modulo,
)
from asistente.nucleo.modulos.puertas import (
    POLITICA_ESPECIALISTA,
    aviso_pendiente,
    ejecutar_herramienta,
    error_para_modelo,
    renderizar,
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
        terceros = self._coordinador.marca_terceros
        # CaMeL privilege separation (same as colaboracion/modulos.py): after third-party data, the guardian may let
        # an outbound read through when its arguments carry no confidential case data or PII; otherwise the gates
        # keep the run's mark and the call becomes a pending action the owner confirms.
        if herramienta.sale_del_equipo and terceros.is_set():
            guardian = self._coordinador.obtener_guardian_camel()
            if guardian is not None:
                decision = guardian.evaluar_salida_externa(call.name, call.arguments, leyo_no_confiable=True)
                if decision.permitido and not decision.requiere_confirmacion:
                    terceros = Event()
        salida = ejecutar_herramienta(
            self._modulo,
            herramienta,
            call.arguments,
            self._coordinador.contexto(self._modulo),
            politica=POLITICA_ESPECIALISTA,
            terceros=terceros,
            bandeja=self._coordinador.anotar_accion,
        )
        if terceros.is_set():  # what a let-through call read marks the whole run
            self._coordinador.marca_terceros.set()
        if salida.desenlace == "pendiente" and salida.accion is not None:
            return ToolOutcome(
                content=aviso_pendiente(salida.accion),
                summary=f"acción pendiente de confirmación: {herramienta.spec.name}",
            )
        error = error_para_modelo(salida, call.name)
        if error is not None or salida.resultado is None:
            return _error(error or f"La herramienta {call.name} no devolvió un resultado válido.")
        resultado = salida.resultado
        texto = renderizar(resultado, herramienta)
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
    # Set once a specialist of this run read third-party data (the gates in ``modulos/puertas.py``).
    marca_terceros: Event = field(default_factory=Event, repr=False, compare=False)
    guardian_camel: Any | None = None
    # The origins this run vouches for (the consultation's question and the run's own ledger): a calculator refuses
    # any other figure. Set by :meth:`consultar`, read by :meth:`contexto`.
    procedencia: ProcedenciaCifras | None = None
    _toolbox: CajaExpediente | None = None

    @property
    def leyo_no_confiable(self) -> bool:
        """Whether a specialist of this run read third-party data (the gates' mark, ``marca_terceros``)."""
        return self.marca_terceros.is_set()

    @leyo_no_confiable.setter
    def leyo_no_confiable(self, valor: bool) -> None:
        # As in ContextoTurno: once tainted, the run stays tainted.
        if not valor:
            raise ValueError("La marca de datos de terceros de una ejecución no se puede quitar.")
        self.marca_terceros.set()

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
            procedencia=self.procedencia or ProcedenciaCifras(ledger=self.ledger),
            gemelo=gemelo,
        )

    def anotar_accion(self, accion: AccionPendiente) -> AccionPendiente:
        """The run's tray of pending actions (``puertas.Bandeja``)."""
        self.acciones.append(accion)
        return accion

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
        # What this consultation vouches for: its question (written from the user's objective) and what the run's
        # tools and sources put in the ledger. Nothing else reaches a calculator as a figure.
        self.procedencia = ProcedenciaCifras(textos_usuario=[pregunta], ledger=self.ledger)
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
