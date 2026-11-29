"""Contract v2 of a domain (``ámbito``): its optional integrations, DECLARED, in one object.

Every domain declares its integrations in :class:`Ganchos`, one dataclass per concern, each with defaults, and the
registry validates them (``registro.problemas_de``)::

    class ModuloLuz:
        ...
        @cached_property
        def ganchos(self) -> Ganchos:
            return Ganchos(eventos=GanchosEventos(tipos=(...), hechos_leidos=("comunidad_autonoma",)), ...)

The core reads a domain's hooks ONLY through :func:`ganchos_de`, which returns ``modulo.ganchos`` (or default
``Ganchos()`` when omitted).

What each concern means:

* :class:`GanchosEventos` — event types the domain subscribes to (``tipos``; empty: the core's default), the
  shared facts it reads without declaring them (``hechos_leidos``; ``("*",)`` = all), what to do when woken
  (``al_evento``; default: its ``avisos``) and when to wake it next without any event (``proxima_revision``).
* :class:`GanchosBandeja` — a domain that writes its own notifications instead of returning ``avisos``: the
  runner, the kinds it writes (``tipos``, counted in the daily summary; ``otros_tipos``, written by the core on its
  behalf), its reaction to an event (``al_evento``; default: the runner) and its next wake-up for a case.
* :class:`GanchosDocumentos` — it reads an uploaded document and proposes the arguments of one of its tools.
* :class:`GanchosAgente` — integration with the central agent: tools offered DIRECTLY (by name; read-only,
  checked), whether it has a specialist, the text added to ``registrar_hechos`` and the shared facts whose shape
  it knows.
* ``tarea_diaria`` — preparation once a day before the per-case notices; ``borrar_datos_de_caso`` — erase what it
  keeps outside the case's facts; ``ficheros_legales`` — its legal data files (``conocimiento.FicheroLegal``);
  ``puentes`` — values it proposes to OTHER domains (never written without the user); ``entradas`` — data other
  parts of the app may PROPOSE to it (kind -> its tool or fact; the user confirms each); ``capacidades`` — the
  capabilities it asks for with ``capacidades.pedir`` (``"documentos"`` or ``"documentos.leer_campos"``);
  ``obligatorio`` — always on (the user cannot switch it off: the tax module, the advisor's base);
  ``fuentes_vigiladas_aparte`` — its ``fuentes`` are watched by its own maintenance (the tax module's laws: the
  tax parameters' ``params-check``), so the household modules' BOE watch (``modulos/fuentes.py``) leaves them out.
* :class:`Declaracion` — what the domain PROMISES, for the plan's rule «a module only counts if it passes its own
  evaluation»: the capabilities it claims (Spanish sentences), its own evaluation cases (a JSONL file under
  ``eval_data/modulos/``, run by ``asistente.nucleo.evaluacion.modulos``) and the minimum score it must reach, the
  data it OFFERS other domains (:class:`DatoOfrecido`: one of its facts or read-only tools) and the data it may ASK
  of them (:class:`DatoPedido`), served by ``asistente.nucleo.modulos.datos.pedir_dato``. A v1 module (or a v2 one
  that declares nothing) gets an empty declaration: it still loads, but the contract test flags it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any, Literal

from asistente.nucleo.modulos.contrato import AvisoModulo, ContextoModulo

if TYPE_CHECKING:
    from asistente.nucleo.gemelo.modelo import GemeloDigital
    from asistente.nucleo.modulos.puentes import PropuestaHecho
    from asistente.nucleo.proactive.store import NotificationStore

TODOS: Literal["*"] = "*"


@dataclass(frozen=True)
class GanchosEventos:
    tipos: tuple[str, ...] = ()
    hechos_leidos: tuple[str, ...] = ()
    al_evento: Callable[[Any, ContextoModulo], Sequence[AvisoModulo]] | None = None
    proxima_revision: Callable[[ContextoModulo], date | None] | None = None
    # (calendario_id, hechos, hoy) -> (fecha | None, nota)
    resolver_calendario: Callable[[str, Mapping[str, Any], date], tuple[date | None, str]] | None = None


@dataclass(frozen=True)
class GanchosBandeja:
    # (case, *, hoy, store) -> notices created per kind
    ejecutar: Callable[..., Mapping[str, int]]
    tipos: tuple[str, ...] = ()
    otros_tipos: tuple[str, ...] = ()
    # (evento, case, *, hoy, store) -> notices created, or None to run ``ejecutar`` (and ``proxima_revision``).
    al_evento: Callable[..., int | None] | None = None
    # (case, *, hoy) -> next wake-up for the case
    proxima_revision: Callable[..., date | None] | None = None


@dataclass(frozen=True)
class GanchosDocumentos:
    # (provider, *, filename, data) -> {"campos": [...], "avisos": [...], "descartados": [...]} or a pydantic model
    leer: Callable[..., Any]
    # The domain's tool that receives the confirmed fields (None: shown, not applied).
    herramienta_destino: str | None = None


@dataclass(frozen=True)
class GanchosAgente:
    # Tools the central agent offers directly (no specialist): names of the domain's READ-ONLY tools.
    directas: tuple[str, ...] = ()
    # False: the domain is never consulted through a ``consultar_<clave>`` specialist.
    especialista: bool = True
    ayuda_registrar_hechos: str = ""
    hechos_estructurados: Mapping[str, Callable[[Any], str]] = field(default_factory=dict)


Puente = Callable[["GemeloDigital", dict[str, Any], date], "PropuestaHecho | None"]


@dataclass(frozen=True)
class PuenteAmbito:
    """A value this domain proposes to another (``destino``): computed by ``proponer``, never written by it."""

    destino: str
    proponer: Puente


@dataclass(frozen=True)
class DatoOfrecido:
    """A datum this domain serves to others: ``nombre`` (unique within the domain) from ``origen``.

    ``origen`` is ``hecho:<one of its facts>`` (the stored value) or ``herramienta:<one of its read-only tools>``
    (its result, run with ``argumentos``).
    """

    nombre: str
    descripcion: str
    origen: str
    argumentos: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DatoPedido:
    """A datum this domain may ask of another (``modulo``'s :class:`DatoOfrecido` ``dato``) and what for."""

    modulo: str
    dato: str
    para: str


@dataclass(frozen=True)
class Declaracion:
    capacidades: tuple[str, ...] = ()
    # Path relative to the repository root (``eval_data/modulos/<clave>.jsonl``); None: no evaluation (flagged).
    evaluacion: str | None = None
    # Minimum share of its cases the domain must pass (0..1) to count.
    umbral_evaluacion: float = 1.0
    ofrece: tuple[DatoOfrecido, ...] = ()
    pide: tuple[DatoPedido, ...] = ()


@dataclass(frozen=True)
class Ganchos:
    version: int = 2
    obligatorio: bool = False
    eventos: GanchosEventos = field(default_factory=GanchosEventos)
    bandeja: GanchosBandeja | None = None
    documentos: GanchosDocumentos | None = None
    agente: GanchosAgente = field(default_factory=GanchosAgente)
    tarea_diaria: Callable[[date], Any] | None = None
    borrar_datos_de_caso: Callable[[str, str], None] | None = None
    ficheros_legales: tuple[Any, ...] = ()
    puentes: tuple[PuenteAmbito, ...] = ()
    # kind of proposed data -> the domain's tool (``herramienta:<nombre>``) or fact (``hecho:<nombre>``)
    entradas: Mapping[str, str] = field(default_factory=dict)
    capacidades: tuple[str, ...] = ()
    fuentes_vigiladas_aparte: bool = False
    nombres_sin_prefijo: bool = False
    declaracion: Declaracion = field(default_factory=Declaracion)

    @property
    def directas(self) -> tuple[str, ...]:
        return self.agente.directas


def ganchos_de(modulo: Any) -> Ganchos:
    """Return the v2 `Ganchos` declared by `modulo`, or default `Ganchos()` when omitted."""
    declarados = getattr(modulo, "ganchos", None)
    if isinstance(declarados, Ganchos):
        return declarados
    return Ganchos()


def declaracion_de(modulo: Any) -> Declaracion:
    return ganchos_de(modulo).declaracion


# --------------------------------------------------------------------------- #
# Questions the core asks (so no caller looks at a module's key)
# --------------------------------------------------------------------------- #


def obligatorio(modulo: Any) -> bool:
    """Always on: the user cannot switch it off and the operator's switch does not apply."""
    return ganchos_de(modulo).obligatorio


def fuentes_vigiladas_aparte(modulo: Any) -> bool:
    """Its sources are watched by its own maintenance, not by the household modules' BOE watch."""
    return ganchos_de(modulo).fuentes_vigiladas_aparte


def tiene_especialista(modulo: Any) -> bool:
    return ganchos_de(modulo).agente.especialista


def escribe_su_bandeja(modulo: Any) -> bool:
    return ganchos_de(modulo).bandeja is not None


def directas_de(modulo: Any) -> tuple[str, ...]:
    return ganchos_de(modulo).agente.directas


def proxima_revision_de_caso(modulo: Any, gemelo: GemeloDigital, *, hoy: date) -> date | None:
    """The next wake-up of a domain for a digital twin, without producing or storing any notice (cheap)."""
    ganchos = ganchos_de(modulo)
    if ganchos.bandeja is not None:
        propia_caso = ganchos.bandeja.proxima_revision
        if propia_caso is None:
            return None
        valor = propia_caso(gemelo, hoy=hoy)
        return valor if isinstance(valor, date) and valor > hoy else None
    propia = ganchos.eventos.proxima_revision
    if propia is None:
        return None
    from asistente.nucleo.modulos.perfil import perfil_de

    valor = propia(ContextoModulo(perfil=perfil_de(gemelo), hoy=hoy, case_id=gemelo.gemelo_id))
    return valor if isinstance(valor, date) and valor > hoy else None


def propietario_de_tipo(kind: str, modulos: Sequence[Any]) -> str | None:
    """The domain that writes notifications of ``kind`` itself (its ``bandeja`` kinds), or None."""
    for modulo in modulos:
        bandeja = ganchos_de(modulo).bandeja
        if bandeja is not None and (kind in bandeja.tipos or kind in bandeja.otros_tipos):
            return str(modulo.clave)
    return None


def destino_de_entrada(tipo: str, modulos: Sequence[Any]) -> tuple[Any, str, str] | None:
    """The domain that accepts proposed data of ``tipo``: (module, "herramienta"|"hecho", name), or None."""
    for modulo in modulos:
        destino = ganchos_de(modulo).entradas.get(tipo)
        if not destino or ":" not in destino:
            continue
        clase, nombre = destino.split(":", 1)
        if clase in ("herramienta", "hecho"):
            return modulo, clase, nombre
    return None


__all__ = [
    "TODOS",
    "DatoOfrecido",
    "DatoPedido",
    "Declaracion",
    "Ganchos",
    "GanchosAgente",
    "GanchosBandeja",
    "GanchosDocumentos",
    "GanchosEventos",
    "Puente",
    "PuenteAmbito",
    "declaracion_de",
    "destino_de_entrada",
    "directas_de",
    "escribe_su_bandeja",
    "fuentes_vigiladas_aparte",
    "ganchos_de",
    "obligatorio",
    "propietario_de_tipo",
    "proxima_revision_de_caso",
    "tiene_especialista",
]
