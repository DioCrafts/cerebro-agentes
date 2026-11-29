"""The effect gates: the ONE function that runs a household module's tool (``HerramientaModulo.ejecutar``).

Every caller — the brain's specialists, the tax advisor's direct tools, the long-running tasks and their
specialist, the MCP server, the API (a tool run from the UI, a confirmed action), a browser task's import, a
confirmed mail proposal, the cross-domain data, the evaluations — goes through :func:`ejecutar_herramienta`. A test
(``tests/modulos/test_puertas.py``) fails if anything else calls ``.ejecutar(`` on a module tool. Until 29
November 2026 each caller had its own copy of these rules and the copies had drifted apart (docs/adr/
borrador-puertas-de-efecto.md lists how).

What differs between callers is WHO wrote the arguments and what may happen with no one watching. That is a
:class:`Politica`, one per kind of caller (the constants below), never a copy of the code. The gates run in this
fixed order:

1. **The effect is offered here** (``Politica.efectos``). A tool whose effect this caller never runs is refused
   before anything else (the tax advisor's direct tools are read-only, a task's calculation step never acts, an
   evaluation never acts).
2. **Provenance is wired** (``Politica.exige_procedencia``). When a model wrote the arguments, the context must
   carry ``ContextoModulo.procedencia`` (the origins the turn vouches for), so a calculator can refuse a figure the
   model made up. A caller that forgets it is a programming error and raises :class:`PuertaMalConfiguradaError`.
3. **Acting waits for the owner.** ``efecto="actua"`` never runs unless ``Politica.confirmada`` (the owner already
   confirmed THIS call): it becomes a pending action in the caller's :data:`Bandeja`.
4. **Nothing leaves the machine after third-party data.** A tool with ``sale_del_equipo`` waits for the owner once
   the turn is tainted (``terceros`` is set, or ``Politica.terceros_siempre``): a model steered by an e-mail or a
   web page could otherwise put the case's data in its arguments.
5. **Nothing is written after third-party data.** Once tainted, whatever the tool writes through
   ``ContextoModulo.registrar`` is only captured, whatever its declared effect (a ``lectura`` that stores what it
   read is a write too). The tool still runs and its result is shown; the writes wait as a pending action.
6. **The tool runs guarded.** An exception or a result that is not a ``ResultadoHerramienta`` is a failure
   (:attr:`Salida.excepcion`), never a crash of the caller's loop.
7. **The result may taint the turn.** A result carrying the project's untrusted-data marks sets ``terceros``:
   from the next call on, gates 4 and 5 apply to every specialist that shares that mark.
8. **Captured writes become a pending action** (unless the tool reported an error: there is nothing to confirm).
9. **Audit** (``Politica.auditoria``): one event per call with the argument NAMES only (an uploaded statement must
   never be copied into the audit trail) and the outcome.

Why this order: refusals that need nothing run first, so a refused call has no side effect at all; the two gates
that keep a call from running (3, 4) come before running it; the write capture (5) must be in place before the
tool runs; tainting (7) can only follow the result that carries the marks; the audit records the final outcome.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
import logging
from threading import Event
from typing import Any, Literal

from asistente.nucleo.modulos.acciones import AccionPendiente, OrigenAccion, preparar
from asistente.nucleo.modulos.contrato import ContextoModulo, Efecto, HerramientaModulo, Modulo, ResultadoHerramienta

logger = logging.getLogger(__name__)

Desenlace = Literal["ejecutada", "pendiente", "rechazada", "fallida"]
MotivoPendiente = Literal["actua", "sale_del_equipo", "escrituras"]
MotivoRechazo = Literal["efecto", "sin_expediente", "bandeja"]

# The caller's pending actions: stores ``accion`` (or returns an identical one it already holds) and returns what it
# stored. Raises :class:`AccionNoAdmitidaError` when it cannot take one (the encargo was cancelled, a session's limit).
Bandeja = Callable[[AccionPendiente], AccionPendiente]

TODOS: frozenset[Efecto] = frozenset({"lectura", "prepara", "actua"})
SIN_ACTUAR: frozenset[Efecto] = frozenset({"lectura", "prepara"})
SOLO_LECTURA: frozenset[Efecto] = frozenset({"lectura"})

BORRADOR = "BORRADOR (no se ha guardado, enviado, firmado ni contratado nada):\n"


class AccionNoAdmitidaError(Exception):
    """The caller's tray refuses the pending action. The message is Spanish, for the model or the client."""


class PuertaMalConfiguradaError(RuntimeError):
    """A caller wired the gates wrong (a model's arguments without provenance). A bug, never a user's error."""


@dataclass(frozen=True)
class Politica:
    """What one kind of caller allows. Each field is a reason a caller differs, written down once.

    ``efectos``: the effects that may run (or be proposed) here at all. ``confirmada``: the owner confirmed this very
    call (the confirmation endpoint, a confirmed proposal): an ``actua`` runs, and neither the outbound nor the write
    gate applies, because a person read the arguments. ``terceros_siempre``: the caller is a program we do not control
    (an MCP client, which usually carries its own model), treated as a turn that already read third-party data.
    ``exige_procedencia``: a model wrote the arguments. ``auditoria``: the audit event type, when the caller keeps
    one per call (the loops of a chat turn keep their trace instead).
    """

    nombre: str
    efectos: frozenset[Efecto] = TODOS
    confirmada: bool = False
    terceros_siempre: bool = False
    exige_procedencia: bool = False
    auditoria: str | None = None


# A specialist of the brain or of a long-running task: a model chose the tool and wrote the arguments.
POLITICA_ESPECIALISTA = Politica("especialista", exige_procedencia=True)
# The tax advisor's direct tools (``herramientas_directas``): read-only by contract, run with the run's ledger.
POLITICA_DIRECTA = Politica("directa", efectos=SOLO_LECTURA, exige_procedencia=True)
# A long-running task's ``calculo`` step: its arguments come from the plan a model proposed from the user's objective,
# and it runs with nobody watching, so it never writes (``registrar=None``) and never acts.
POLITICA_TAREA_CALCULO = Politica("tarea_calculo", efectos=SIN_ACTUAR, exige_procedencia=True)
# A task's ``accion`` step: only acting tools, and only as a pending action.
POLITICA_TAREA_ACCION = Politica("tarea_accion", efectos=frozenset({"actua"}))
# The MCP server: the other side is a program we do not control (ADR 0008, 2.2).
POLITICA_CLIENTE_MCP = Politica("cliente_mcp", terceros_siempre=True)
# The user runs a tool from the UI (``POST /modulos/{clave}/herramientas/{nombre}``): the arguments are theirs.
POLITICA_USUARIO = Politica("usuario", auditoria="module_tool_run_by_user")
# The owner confirmed a pending action (``POST /acciones/{id}/confirmar``): it runs once, whatever held it.
POLITICA_CONFIRMADA = Politica("confirmada", confirmada=True)
# A confirmed proposal of the mail module: the user confirmed it, but a proposal never acts outside the app.
POLITICA_PROPUESTA_CORREO = Politica("propuesta_correo", efectos=SIN_ACTUAR, confirmada=True)
# A browser task hands its download to the tool its site or script declares (``descarga.destino``): the operator
# chose the tool, the user started the task, the file is the user's own data from that site.
POLITICA_NAVEGADOR = Politica("navegador", efectos=SIN_ACTUAR, auditoria="module_tool_run_by_navegador")
# One domain asks another for a datum both declared (``modulos/datos.py``): a read, nothing written.
POLITICA_DATO_DECLARADO = Politica("dato_declarado", efectos=SOLO_LECTURA)
# The evaluations (module cases, expected figures): never an acting tool, whatever a case file says.
POLITICA_EVALUACION = Politica("evaluacion", efectos=SIN_ACTUAR)

# The pending action's ``origen`` for each caller (``AccionPendiente.origen``; the rest are a specialist's).
_ORIGENES: dict[str, OrigenAccion] = {
    "tarea_accion": "tarea",
    "tarea_calculo": "tarea",
    "cliente_mcp": "cliente_mcp",
    "usuario": "usuario",
    "navegador": "navegador",
    "propuesta_correo": "correo",
}


@dataclass(frozen=True)
class Salida:
    """What came of one call.

    ``ejecutada``: the tool ran and ``resultado`` is its answer (``resultado.es_error`` may still be true: a tool's
    own refusal). ``pendiente``: ``accion`` waits for the owner (``motivo_pendiente`` says which gate held it); after
    captured writes, ``resultado`` is the draft the tool computed. ``rechazada``: nothing ran (``mensaje`` says why,
    in Spanish). ``fallida``: the tool raised or returned something invalid (``excepcion``, ``mensaje``).
    """

    desenlace: Desenlace
    resultado: ResultadoHerramienta | None = None
    accion: AccionPendiente | None = None
    motivo_pendiente: MotivoPendiente | None = None
    motivo_rechazo: MotivoRechazo | None = None
    mensaje: str = ""
    excepcion: BaseException | None = None
    escrituras: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)

    @property
    def es_error(self) -> bool:
        if self.desenlace in ("rechazada", "fallida"):
            return True
        return self.desenlace == "ejecutada" and self.resultado is not None and self.resultado.es_error


def renderizar(resultado: ResultadoHerramienta, herramienta: HerramientaModulo) -> str:
    """The text a model or a client reads: the tool's text, its sources once, a draft's label."""
    texto = resultado.contenido.strip()
    # Some tools (Luz) already end their text with their own sources line: never write it twice.
    if resultado.citas and not any(linea.startswith("Fuentes: ") for linea in texto.splitlines()):
        texto += "\nFuentes: " + "; ".join(resultado.citas)
    if herramienta.efecto == "prepara":
        texto = BORRADOR + texto
    return texto


def aviso_pendiente(accion: AccionPendiente) -> str:
    """What a model is told about a pending action (it must not say the thing was done)."""
    return (
        "ACCIÓN PENDIENTE DE CONFIRMACIÓN — NO se ha ejecutado. Queda en «Acciones pendientes» del usuario, que puede "
        f"confirmarla o rechazarla: {accion.resumen} Di que está pendiente de su confirmación; no digas que se ha hecho."
    )


def error_para_modelo(salida: Salida, nombre: str) -> str | None:
    """What a model loop reports as the call's error (Spanish), or None when the call ran fine or is pending."""
    if salida.desenlace == "pendiente":
        return None
    if salida.desenlace == "rechazada":
        return salida.mensaje
    if salida.desenlace == "fallida" or salida.resultado is None:
        exc = salida.excepcion
        return salida.mensaje if exc is None else f"La herramienta {nombre} falló: {type(exc).__name__}: {exc}"
    if salida.resultado.es_error:
        return salida.resultado.contenido or salida.resultado.resumen or f"La herramienta {nombre} devolvió un error."
    return None


def _contiene_no_confiable(texto: str | None) -> bool:
    from asistente.capacidades.peticion import contiene_no_confiable

    return contiene_no_confiable(texto)


def ejecutar_herramienta(
    modulo: Modulo,
    herramienta: HerramientaModulo,
    argumentos: Mapping[str, Any],
    contexto: ContextoModulo,
    *,
    politica: Politica,
    terceros: Event | None = None,
    bandeja: Bandeja | None = None,
    auditar: Callable[[dict[str, Any]], None] | None = None,
) -> Salida:
    """Run ``herramienta`` of ``modulo`` with ``argumentos`` through the gates, in the order of the module docstring.

    ``contexto`` is what the tool sees (its ``registrar`` is the caller's way to write the case, None for no writes).
    ``terceros`` is the turn's third-party mark (``ContextoTurno.marca_terceros``), shared by every specialist of the
    turn; None for a caller that never reads third-party data on a model's behalf. ``bandeja`` takes the pending
    actions; without one an action is refused. ``auditar`` receives the audit event when ``politica.auditoria`` is
    set. Never raises, except :class:`PuertaMalConfiguradaError`.
    """
    args = dict(argumentos)
    nombre = herramienta.spec.name

    def terminar(salida: Salida) -> Salida:
        if politica.auditoria is not None and auditar is not None:
            evento: dict[str, Any] = {
                "event_type": politica.auditoria,
                "modulo": modulo.clave,
                "herramienta": nombre,
                "efecto": herramienta.efecto,
                "argumentos_recibidos": sorted(args),
                "desenlace": salida.desenlace,
                "es_error": salida.es_error,
            }
            if salida.accion is not None:
                evento["accion_id"] = salida.accion.id
            try:
                auditar(evento)
            except Exception:  # the audit never undoes what already happened
                logger.exception("could not audit the call of %s", nombre)
        return salida

    def pendiente(motivo: MotivoPendiente, resultado: ResultadoHerramienta | None = None) -> Salida:
        if bandeja is None or not contexto.case_id:
            mensaje = (
                "Esta herramienta solo puede quedar pendiente de confirmación en un expediente, y aquí no lo hay. "
                "No se ha hecho nada."
            )
            return terminar(Salida("rechazada", resultado=resultado, motivo_rechazo="sin_expediente", mensaje=mensaje))
        accion = preparar(
            case_id=contexto.case_id,
            modulo=modulo,
            herramienta=herramienta,
            argumentos=args,
            origen=_ORIGENES.get(politica.nombre, "especialista"),
        )
        try:
            guardada = bandeja(accion)
        except AccionNoAdmitidaError as exc:
            return terminar(Salida("rechazada", resultado=resultado, motivo_rechazo="bandeja", mensaje=str(exc)))
        return terminar(
            Salida(
                "pendiente",
                resultado=resultado,
                accion=guardada,
                motivo_pendiente=motivo,
                mensaje=guardada.resumen,
                escrituras=tuple(retenidas),
            )
        )

    retenidas: list[Mapping[str, Any]] = []
    # 1. The effect is offered here.
    if herramienta.efecto not in politica.efectos:
        mensaje = f"La herramienta {nombre} ({herramienta.efecto}) no se ejecuta por este camino. No se ha hecho nada."
        return terminar(Salida("rechazada", motivo_rechazo="efecto", mensaje=mensaje))
    # 2. A model's arguments are checked against the turn's origins.
    if politica.exige_procedencia and contexto.procedencia is None:
        raise PuertaMalConfiguradaError(f"{politica.nombre}: {nombre} sin ContextoModulo.procedencia")
    # 3. Acting waits for the owner.
    if herramienta.efecto == "actua" and not politica.confirmada:
        return pendiente("actua")
    manchado = not politica.confirmada and (politica.terceros_siempre or (terceros is not None and terceros.is_set()))
    # 4. Nothing leaves the machine after third-party data.
    if herramienta.sale_del_equipo and manchado:
        return pendiente("sale_del_equipo")
    # 5. Nothing is written after third-party data: the writes are only captured.
    if manchado and contexto.registrar is not None:
        contexto = replace(contexto, registrar=retenidas.append)
    # 6. The tool runs guarded.
    try:
        resultado = herramienta.ejecutar(args, contexto)
    except Exception as exc:  # a module's bug is a failure of this call, never of the caller's loop
        from asistente.nucleo.modulos.perfil import HechoInvalidoError

        if not isinstance(exc, HechoInvalidoError):
            logger.exception("module tool %s failed (%s)", nombre, politica.nombre)
        return terminar(Salida("fallida", mensaje=str(exc), excepcion=exc))
    if not isinstance(resultado, ResultadoHerramienta):
        return terminar(Salida("fallida", mensaje=f"La herramienta {nombre} no devolvió un resultado válido."))
    # 7. The result may taint the turn.
    if terceros is not None and _contiene_no_confiable(resultado.contenido):
        terceros.set()
    # 8. Captured writes wait for the owner.
    if retenidas and not resultado.es_error:
        return pendiente("escrituras", resultado)
    return terminar(Salida("ejecutada", resultado=resultado))


__all__ = [
    "BORRADOR",
    "POLITICA_CLIENTE_MCP",
    "POLITICA_CONFIRMADA",
    "POLITICA_DATO_DECLARADO",
    "POLITICA_DIRECTA",
    "POLITICA_ESPECIALISTA",
    "POLITICA_EVALUACION",
    "POLITICA_NAVEGADOR",
    "POLITICA_PROPUESTA_CORREO",
    "POLITICA_TAREA_ACCION",
    "POLITICA_TAREA_CALCULO",
    "POLITICA_USUARIO",
    "SIN_ACTUAR",
    "SOLO_LECTURA",
    "TODOS",
    "AccionNoAdmitidaError",
    "Bandeja",
    "Politica",
    "PuertaMalConfiguradaError",
    "Salida",
    "aviso_pendiente",
    "ejecutar_herramienta",
    "error_para_modelo",
    "renderizar",
]
