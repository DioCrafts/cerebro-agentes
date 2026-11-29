"""Which model serves each PURPOSE of a model call (routing by tier), and escalation.

Every model call of the app is made through a metering wrapper with a purpose
(:func:`asistente.plataforma.ops.consumo.medir` / ``con_proposito``): ``agente``,
``verificador``, ``especialista:<clave>``, ``documentos``, ``recodificacion``…
This module maps each purpose to a TIER — ``pequeno`` (classify, route,
extract), ``mediano`` (module specialists, researchers, readers) or ``grande``
(reasoning, critic, reviewers) — in a declarative table, and each tier to a
model. The wrapper then asks the provider for that model (``con_modelo``).

Default: no routing setting → every purpose keeps the provider's own model, the
historical behaviour, byte for byte. The documented profile ``recomendado`` (see
``docs/operacion.md``) moves the small and medium tiers to cheaper Claude models.

Precedence for one purpose (first that applies):

1. ``LLM_ROUTE_<PURPOSE>`` (environment) or an entry of ``LLM_ROUTES`` (JSON,
   glob patterns allowed): a tier name or a model id.
2. A purpose-specific setting that already existed (``RECODE_MODEL``,
   ``VERIFIER_MODEL``…): when set, the provider was built with it and is kept.
3. The tier's model: ``LLM_MODEL_SMALL|MEDIUM|LARGE``, else the profile's.
4. The provider's model.

Escalation: an output that fails its validation on one tier may be retried ONCE
on the next tier up (``LLM_ESCALATION``, on by default), only when that tier
resolves to another model — so with no routing setting it never happens.

Difficulty of a turn. The understanding step (``cerebro/intencion.py``) reads cheap
signals off the question (how many domains and taxes, a possible conflict between
norms, a case dated before the norm in force, how many autonomous communities, a
calculation over several scenarios, the intent's confidence) into
:class:`SenalesDificultad`; :func:`evaluar_dificultad` turns them into a
:class:`Dificultad`: a level (``baja`` | ``media`` | ``alta``) with its points and
the reason, term by term. For purposes resolved inside :func:`en_turno`, while a
routing profile is active, :func:`resolver` adjusts each tier's model and effort to
the turn's level (``AJUSTES_DIFICULTAD``). With no profile the difficulty
is computed and recorded, and nothing else changes.

Escalation by difficulty: when the verifier or the critic rejects an answer,
:func:`escalar` gives the turn one level up (``maxima`` is reachable only this way),
skipping levels where the rejected purpose would run on the same model and effort,
and never above ``LLM_DIFICULTAD_TOPE``. :func:`con_escalado` drives the
produce → judge → escalate loop for any caller.
"""

from __future__ import annotations

from collections.abc import Callable, Generator, Iterable, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import date
import fnmatch
import json
import logging
import os
import re
from typing import Any, Generic, Literal, TypeVar

from asistente.plataforma import settings

T = TypeVar("T")

logger = logging.getLogger(__name__)

Nivel = Literal["pequeno", "mediano", "grande"]
NIVELES: tuple[Nivel, ...] = ("pequeno", "mediano", "grande")
_ALIAS_NIVEL: dict[str, Nivel] = {
    "pequeno": "pequeno",
    "pequeño": "pequeno",
    "small": "pequeno",
    "mediano": "mediano",
    "medium": "mediano",
    "grande": "grande",
    "large": "grande",
}
_SETTING_NIVEL: dict[Nivel, str] = {"pequeno": "SMALL", "mediano": "MEDIUM", "grande": "LARGE"}


@dataclass(frozen=True)
class Proposito:
    """One row of the routing table: a purpose (glob) and its tier, with the reason."""

    patron: str
    nivel: Nivel
    por_que: str


# The routing table. First matching row wins; a purpose matching no row is
# "grande" (an unknown purpose gets the strongest model, never a weaker one).
TABLA: tuple[Proposito, ...] = (
    Proposito("agente", "grande", "Asesor central: razona sobre varias fuentes y redacta la respuesta."),
    # The household brain (asistente/nucleo/cerebro). Exact names: "cerebro" must not swallow "cerebro:*".
    Proposito("cerebro", "grande", "Cerebro del hogar: une los informes de los especialistas en una respuesta."),
    Proposito("cerebro:intencion", "pequeno", "Entiende la petición y reparte encargos cuando las reglas dudan."),
    # The household council (asistente/nucleo/consejo): members deliberate, the chair rules, the dossier is prepared.
    Proposito("consejo:miembro:*", "mediano", "Miembro del consejo: propone, critica de forma anónima y revisa."),
    Proposito("consejo:presidente", "grande", "Presidente del consejo: agrega, mide el acuerdo y redacta el dictamen."),
    Proposito("consejo:expediente", "pequeno", "Reformula la pregunta de forma neutral y extrae las opciones."),
    Proposito("verificador", "grande", "Revisa cada afirmación de la respuesta contra sus fuentes."),
    # The per-claim verifier checks quotes, citations and validity in code; the model only judges the doubtful ones.
    Proposito(
        "verificador:juez",
        "pequeno",
        "Juzga si el texto citado dice lo que afirma una sola afirmación, cuando el cotejo literal no basta.",
    ),
    Proposito("equipo:planificador", "pequeno", "Clasifica la consulta (¿compleja?) y reparte encargos."),
    Proposito("equipo:investigador*", "mediano", "Busca normativa o doctrina con herramientas y resume."),
    Proposito("equipo:critico", "grande", "Crítica adversarial del borrador."),
    Proposito("especialista:*", "mediano", "Especialista de un módulo: instrucciones y herramientas acotadas."),
    # Reading figures from a scanned document has no deterministic check against the
    # image: kept one tier above plain extraction on purpose.
    Proposito("documentos", "mediano", "Lee cifras de un documento subido (escaneos incluidos)."),
    Proposito("hechos", "pequeno", "Extrae hechos de texto a un esquema."),
    Proposito("recodificacion", "mediano", "Lector de la recodificación: codifica la ley al esquema."),
    Proposito("recodificacion-revisor", "grande", "Revisor independiente de la recodificación."),
    Proposito("formatos", "mediano", "Diagnóstico de un formato externo que ha cambiado."),
    Proposito("formatos-revisor", "grande", "Reflexión independiente sobre el diagnóstico."),
    Proposito("ayudas*", "pequeno", "Clasificador de convocatorias de ayudas."),
    Proposito("correo:*", "pequeno", "Clasificador del correo: categoría de un correo ya reducido a datos."),
    Proposito("evaluacion-juez", "grande", "Juez de las evaluaciones del agente."),
    # The brain's proactive pass (asistente/nucleo/repaso): it only writes points code ranked, behind a gate.
    Proposito("cerebro:repaso", "pequeno", "Redacta el repaso semanal o diario a partir de puntos ya priorizados."),
    # The research capability (capacidades/investigacion): what it writes passes a literal-quote gate.
    Proposito("investigacion:planificar", "pequeno", "Divide una pregunta de investigación en subpreguntas."),
    Proposito("investigacion:web", "mediano", "Busca y lee páginas web con la herramienta del proveedor."),
    Proposito("investigacion:sintetizar", "mediano", "Redacta afirmaciones con citas literales de las fuentes."),
    # A browser mission (capacidades/navegador/agente.py): one action per call, each behind a deterministic gate.
    Proposito("navegador:agente", "mediano", "Elige la siguiente acción de una misión del navegador."),
    # Navigating the norm as a graph (agent/navegacion.py) and reading whole texts (agent/lectura_completa.py):
    # choosing which nodes to open and pulling out what an encargo asks are selection, not reasoning.
    Proposito("navegacion:*", "pequeno", "Elige qué nodos del grafo de la norma abrir a continuación."),
    Proposito("lectura:*", "pequeno", "Lector: extrae del texto completo de una norma lo que pide el encargo."),
)
NIVEL_POR_DEFECTO: Nivel = "grande"

# Settings that already chose a model for one purpose. When set (in ``settings`` or,
# for those read straight from the environment, there), the provider of that purpose
# is built with it (cli/proactive.py, cli/formatos.py, agent.py, decision/fact_extractor.py)
# and the routing profile leaves it alone; an explicit LLM_ROUTE_* still wins.
AJUSTES_PREVIOS: dict[str, str] = {
    "verificador": "VERIFIER_MODEL",
    "recodificacion": "RECODE_MODEL",
    "recodificacion-revisor": "RECODE_REVIEWER_MODEL",
    "formatos": "FORMAT_MODEL",
    "formatos-revisor": "FORMAT_REVIEWER_MODEL",
    "hechos": "DECISION_EXTRACTOR_MODEL",
}

# Documented profiles: provider -> tier -> (model or None = keep, effort or None = keep).
# A model of None for "grande" means the configured main model (ANTHROPIC_MODEL).
PERFILES: dict[str, dict[str, dict[Nivel, tuple[str | None, str | None]]]] = {
    "recomendado": {
        "anthropic": {
            "pequeno": ("claude-haiku-5-5", "low"),
            "mediano": ("claude-sonnet-5-5", None),
            "grande": (None, None),
        },
        "gemini": {
            "pequeno": (getattr(settings, "GEMINI_SMALL_MODEL", "gemini-4-hydrogen"), "low"),
            "mediano": (getattr(settings, "GEMINI_SMALL_MODEL", "gemini-4-hydrogen"), "high"),
            "grande": (None, None),
        },
    },
}


# --------------------------------------------------------------------------- #
# Difficulty of a turn: the criterion
# --------------------------------------------------------------------------- #

NivelDificultad = Literal["baja", "media", "alta", "maxima"]
DIFICULTADES: tuple[NivelDificultad, ...] = ("baja", "media", "alta", "maxima")
# The criterion gives one of the first three; "maxima" is only reached by escalation.

# Points per signal. Every point is explained in Dificultad.motivo; change them only with
# the classification battery (tests/agent/test_enrutado_dificultad.py) in front of you.
PUNTOS_DOMINIO_EXTRA = 2  # each domain (specialist) beyond the first
PUNTOS_TRIBUTO_EXTRA = 2  # each tax beyond the first
PUNTOS_COMUNIDAD_EXTRA = 2  # each autonomous community beyond the first
PUNTOS_REGIMEN_FORAL = 1  # Navarra or the Basque Country: their own tax law, not the common one
PUNTOS_NORMA_ANTERIOR = 2  # the case is dated before the norm in force (an older wording applies)
PUNTOS_CONFLICTO = 3  # rulings, binding consultations, prevalence…: norms that may disagree
PUNTOS_ESCENARIOS = 2  # the answer is a comparison of several calculations
PUNTOS_CONFIANZA_DUDOSA = 1  # intent confidence below CONFIANZA_DUDOSA
PUNTOS_CONFIANZA_BAJA = 2  # intent confidence below CONFIANZA_BAJA (instead of the above)
CONFIANZA_DUDOSA = 0.65
CONFIANZA_BAJA = 0.5
# Level thresholds over the total points.
UMBRAL_MEDIA = 2
UMBRAL_ALTA = 4


@dataclass(frozen=True)
class SenalesDificultad:
    """The cheap signals of one turn, as the understanding step read them (no model call)."""

    dominios: tuple[str, ...] = ()  # specialists the plan involves (or the rules' candidates)
    tributos: tuple[str, ...] = ()  # taxes named («IRPF», «ISD»…)
    comunidades: tuple[str, ...] = ()  # autonomous communities named or in the case
    forales: tuple[str, ...] = ()  # of those, the ones with their own (foral) tax law
    anios: tuple[int, ...] = ()  # years the case refers to
    norma_anterior: tuple[str, ...] = ()  # wording that points to an older norm («régimen transitorio»…)
    conflicto: tuple[str, ...] = ()  # terms that point to norms that may disagree
    escenarios: tuple[str, ...] = ()  # terms that ask to compare several calculations
    confianza: float = 1.0  # the intent's confidence (0..1)
    # The year the turn happens in: the last closed tax year (anio_actual - 1) is the current campaign, so only a
    # case older than that is "before the norm in force".
    anio_actual: int = field(default_factory=lambda: date.today().year)


@dataclass(frozen=True)
class Senal:
    """One signal that added points: its key, the points and a line in Spanish for the trace."""

    clave: str
    puntos: int
    detalle: str


@dataclass(frozen=True)
class Dificultad:
    """How hard a turn is: the level, the points and every signal behind them (explainable)."""

    nivel: NivelDificultad
    puntos: int = 0
    senales: tuple[Senal, ...] = ()
    # "criterio" (computed), "LLM_DIFICULTAD_FIJA" (pinned by setting).
    origen: str = "criterio"
    # One line per escalation, oldest first («verificador: 2 afirmaciones sin apoyo → alta»).
    escalados: tuple[str, ...] = ()

    @property
    def motivo(self) -> str:
        """The reason, in Spanish, for the trace and the logs."""
        if self.origen != "criterio":
            base = f"{self.nivel} (fijada por {self.origen})"
        elif self.senales:
            base = f"{self.nivel} ({self.puntos} puntos): " + "; ".join(
                f"{s.detalle} +{s.puntos}" for s in self.senales
            )
        else:
            base = f"{self.nivel} (0 puntos): sin señales de dificultad"
        return base + (" | escalado: " + "; ".join(self.escalados) if self.escalados else "")

    def como_dict(self) -> dict[str, Any]:
        """A JSON-ready record of the difficulty (for the turn's trace and the evaluation)."""
        return {
            "nivel": self.nivel,
            "puntos": self.puntos,
            "origen": self.origen,
            "motivo": self.motivo,
            "senales": [{"clave": s.clave, "puntos": s.puntos, "detalle": s.detalle} for s in self.senales],
            "escalados": list(self.escalados),
        }


def _lista(valores: Iterable[Any]) -> str:
    return ", ".join(str(v) for v in valores)


def _senales_puntuadas(s: SenalesDificultad) -> list[Senal]:
    senales: list[Senal] = []
    for clave, valores, puntos, nombre in (
        ("dominios", s.dominios, PUNTOS_DOMINIO_EXTRA, "dominios"),
        ("tributos", s.tributos, PUNTOS_TRIBUTO_EXTRA, "tributos"),
        ("comunidades", s.comunidades, PUNTOS_COMUNIDAD_EXTRA, "comunidades autónomas"),
    ):
        unicos = list(dict.fromkeys(valores))
        if len(unicos) > 1:
            senales.append(Senal(clave, puntos * (len(unicos) - 1), f"{len(unicos)} {nombre} ({_lista(unicos)})"))
    if s.forales:
        forales = list(dict.fromkeys(s.forales))
        senales.append(Senal("foral", PUNTOS_REGIMEN_FORAL, f"régimen foral ({_lista(forales)})"))
    anteriores = sorted({a for a in s.anios if a < s.anio_actual - 1})
    if anteriores or s.norma_anterior:
        pistas = [str(a) for a in anteriores] + list(dict.fromkeys(s.norma_anterior))
        senales.append(
            Senal("norma_anterior", PUNTOS_NORMA_ANTERIOR, f"caso anterior a la norma vigente ({_lista(pistas)})")
        )
    if s.conflicto:
        senales.append(
            Senal(
                "conflicto", PUNTOS_CONFLICTO, f"posible conflicto entre normas ({_lista(dict.fromkeys(s.conflicto))})"
            )
        )
    if s.escenarios:
        senales.append(
            Senal(
                "escenarios",
                PUNTOS_ESCENARIOS,
                f"cálculo con varios escenarios ({_lista(dict.fromkeys(s.escenarios))})",
            )
        )
    confianza = f"{s.confianza:.2f}".replace(".", ",")
    if s.confianza < CONFIANZA_BAJA:
        senales.append(Senal("confianza", PUNTOS_CONFIANZA_BAJA, f"intención poco segura (confianza {confianza})"))
    elif s.confianza < CONFIANZA_DUDOSA:
        senales.append(Senal("confianza", PUNTOS_CONFIANZA_DUDOSA, f"intención dudosa (confianza {confianza})"))
    return senales


def dificultad_fija() -> NivelDificultad | None:
    """The level pinned by ``LLM_DIFICULTAD_FIJA`` (to measure the battery at one level), or None."""
    valor = (getattr(settings, "LLM_DIFICULTAD_FIJA", "") or "").strip().lower()
    if valor in ("", "auto"):
        return None
    if valor not in DIFICULTADES:
        raise ValueError(f"LLM_DIFICULTAD_FIJA desconocida: {valor!r} (vacío o auto, o {', '.join(DIFICULTADES)}).")
    return valor  # type: ignore[return-value]


def evaluar_dificultad(senales: SenalesDificultad) -> Dificultad:
    """The criterion: points per signal, summed, against two thresholds. Pure and deterministic.

    ``LLM_DIFICULTAD_FIJA`` pins the level (the signals are kept, for the record).
    Raises ValueError on an invalid setting.
    """
    puntuadas = tuple(_senales_puntuadas(senales))
    puntos = sum(s.puntos for s in puntuadas)
    fija = dificultad_fija()
    if fija is not None:
        return Dificultad(fija, puntos, puntuadas, origen="LLM_DIFICULTAD_FIJA")
    nivel: NivelDificultad = "alta" if puntos >= UMBRAL_ALTA else "media" if puntos >= UMBRAL_MEDIA else "baja"
    return Dificultad(nivel, puntos, puntuadas)


# --------------------------------------------------------------------------- #
# Difficulty of a turn: what it changes in the routing
# --------------------------------------------------------------------------- #

# Profile -> provider -> turn difficulty -> table tier -> (tier it runs on, effort). Only while the profile is
# active and a turn difficulty is set (en_turno); explicit settings (LLM_ROUTE_*, LLM_ROUTES, the old per-purpose
# models, LLM_EFFORT_*) still win. Prices per MTok (input / output, 2026-11): Haiku 5.5 0.10 / 0.50, Sonnet 5.5
# 2 / 10, Opus 5.5 4 / 20. Opus 5.5 defaults to effort "medium", which the audit measured above Opus 5 at "high".
AJUSTES_DIFICULTAD: dict[str, dict[str, dict[NivelDificultad, dict[Nivel, tuple[Nivel, str]]]]] = {
    "recomendado": {
        "anthropic": {
            # One domain, one tax, nothing unusual: synthesis, verifier and critic on Opus 5.5 at its own default.
            "baja": {"pequeno": ("pequeno", "low"), "mediano": ("mediano", "medium"), "grande": ("grande", "medium")},
            # Two domains or taxes, or one unusual signal: the specialists think harder, the large model does not.
            "media": {"pequeno": ("pequeno", "low"), "mediano": ("mediano", "high"), "grande": ("grande", "medium")},
            # Several signals at once: specialists move to the large model; synthesis, verifier, critic at "high".
            "alta": {"pequeno": ("pequeno", "low"), "mediano": ("grande", "high"), "grande": ("grande", "high")},
            # Only after a rejection on "alta": the ceiling (never "max" unless measured to pay off).
            "maxima": {"pequeno": ("pequeno", "medium"), "mediano": ("grande", "xhigh"), "grande": ("grande", "xhigh")},
        },
        "gemini": {
            "baja": {"pequeno": ("pequeno", "low"), "mediano": ("mediano", "medium"), "grande": ("grande", "medium")},
            "media": {"pequeno": ("pequeno", "low"), "mediano": ("mediano", "high"), "grande": ("grande", "high")},
            "alta": {"pequeno": ("pequeno", "low"), "mediano": ("grande", "high"), "grande": ("grande", "high")},
            "maxima": {"pequeno": ("pequeno", "medium"), "mediano": ("grande", "xhigh"), "grande": ("grande", "xhigh")},
        },
    },
}

_DIFICULTAD: ContextVar[Dificultad | None] = ContextVar("dificultad_del_turno", default=None)


@contextmanager
def en_turno(dificultad: Dificultad | None) -> Generator[Dificultad | None]:
    """Run the enclosed calls at ``dificultad``: the purposes resolved inside it are routed for that level.

    Routing happens when a provider is re-purposed (``para`` / ``con_proposito``), so build the
    turn's providers inside the block. Nested blocks restore the outer level on exit.
    """
    token = _DIFICULTAD.set(dificultad)
    try:
        yield dificultad
    finally:
        _DIFICULTAD.reset(token)


def dificultad_activa() -> Dificultad | None:
    """The difficulty of the turn being routed, or None outside a turn."""
    return _DIFICULTAD.get()


def _ajuste_de_dificultad(nivel: Nivel, *, proveedor: str) -> tuple[Nivel, str, NivelDificultad] | None:
    """(tier, effort, level) the active turn difficulty gives ``nivel``, or None when it changes nothing."""
    dificultad = dificultad_activa()
    if dificultad is None:
        return None
    perfil = perfil_activo()
    if not perfil:
        return None
    por_nivel = AJUSTES_DIFICULTAD.get(perfil, {}).get(_proveedor_canonico(proveedor), {}).get(dificultad.nivel, {})
    ajuste = por_nivel.get(nivel)
    return None if ajuste is None else (ajuste[0], ajuste[1], dificultad.nivel)


@dataclass(frozen=True)
class Ruta:
    """Where one purpose runs. ``modelo`` / ``effort`` None = the provider's own."""

    proposito: str
    nivel: Nivel
    modelo: str | None = None
    effort: str | None = None
    # Which rule decided it (for logs and reports): "por_defecto", "perfil:<p>",
    # "LLM_MODEL_SMALL", "LLM_ROUTE_X", "LLM_ROUTES", "RECODE_MODEL"…
    origen: str = "por_defecto"
    # The turn difficulty that adjusted this route, when one did.
    dificultad: NivelDificultad | None = None

    def modelo_efectivo(self, modelo_base: str) -> str:
        return self.modelo or modelo_base


def _proveedor_canonico(proveedor: str) -> str:
    nombre = proveedor.strip().lower()
    if nombre in ("anthropic", "claude"):
        return "anthropic"
    if nombre in ("gemini", "google"):
        return "gemini"
    return nombre


def nivel_de_tabla(proposito: str) -> Nivel:
    """The tier the routing table gives ``proposito``."""
    for fila in TABLA:
        if fnmatch.fnmatchcase(proposito, fila.patron):
            return fila.nivel
    return NIVEL_POR_DEFECTO


def _nombre_variable(proposito: str) -> str:
    return "LLM_ROUTE_" + re.sub(r"[^A-Z0-9]+", "_", proposito.upper()).strip("_")


def _rutas_json() -> dict[str, str]:
    texto = (getattr(settings, "LLM_ROUTES", "") or "").strip()
    if not texto:
        return {}
    try:
        datos = json.loads(texto)
    except json.JSONDecodeError as exc:
        raise ValueError(f"LLM_ROUTES debe ser un objeto JSON propósito → nivel o modelo: {exc}") from exc
    if not isinstance(datos, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in datos.items()):
        raise ValueError("LLM_ROUTES debe ser un objeto JSON de textos: propósito → nivel o modelo.")
    return datos


def _sustitucion(proposito: str) -> tuple[str, str] | None:
    """An explicit per-purpose override: (value, where it came from)."""
    variable = _nombre_variable(proposito)
    valor = os.environ.get(variable, "").strip()
    if valor:
        return valor, variable
    for patron, destino in _rutas_json().items():
        if fnmatch.fnmatchcase(proposito, patron) and destino.strip():
            return destino.strip(), "LLM_ROUTES"
    return None


def perfil_activo() -> str:
    perfil = (getattr(settings, "LLM_ROUTING_PROFILE", "") or "").strip().lower()
    if perfil in ("", "actual", "ninguno"):
        return ""
    if perfil not in PERFILES:
        raise ValueError(
            f"LLM_ROUTING_PROFILE desconocido: {perfil!r} (vacío para el comportamiento de siempre, o "
            f"{', '.join(sorted(PERFILES))})."
        )
    return perfil


def modelo_de_nivel(nivel: Nivel, *, proveedor: str) -> tuple[str | None, str | None, str]:
    """(model, effort, origin) for ``nivel`` on ``proveedor``; None = keep the provider's."""
    sufijo = _SETTING_NIVEL[nivel]
    modelo = (getattr(settings, f"LLM_MODEL_{sufijo}", "") or "").strip() or None
    effort = (getattr(settings, f"LLM_EFFORT_{sufijo}", "") or "").strip() or None
    origen = f"LLM_MODEL_{sufijo}" if modelo else (f"LLM_EFFORT_{sufijo}" if effort else "por_defecto")
    perfil = perfil_activo()
    if perfil:
        del_perfil = PERFILES[perfil].get(_proveedor_canonico(proveedor), {}).get(nivel)
        if del_perfil is not None:
            modelo_perfil, effort_perfil = del_perfil
            canon = _proveedor_canonico(proveedor)
            if modelo_perfil is None and nivel == "grande":
                if canon == "anthropic":
                    modelo_perfil = settings.ANTHROPIC_MODEL
                elif canon == "gemini":
                    modelo_perfil = getattr(settings, "GEMINI_MODEL", "gemini-4-neon")
            if modelo is None and modelo_perfil is not None:
                modelo, origen = modelo_perfil, f"perfil:{perfil}"
            if effort is None and effort_perfil is not None:
                effort = effort_perfil
                origen = origen if origen != "por_defecto" else f"perfil:{perfil}"
    return modelo, effort, origen


def resolver(proposito: str, *, proveedor: str, nivel: Nivel | None = None) -> Ruta:
    """The route of ``proposito`` for a provider named ``proveedor``.

    ``nivel`` forces the tier (escalation); otherwise it comes from the overrides
    and the table. Inside :func:`en_turno`, with a routing profile active, the turn's
    difficulty then adjusts the tier and effort (``AJUSTES_DIFICULTAD``); explicit
    per-purpose overrides are left as they are. Raises ValueError on an invalid setting.
    """
    if nivel is None:
        sustitucion = _sustitucion(proposito)
        if sustitucion is not None:
            valor, origen = sustitucion
            nivel_pedido = _ALIAS_NIVEL.get(valor.lower())
            if nivel_pedido is None:
                # A model id pinned for this purpose.
                return Ruta(proposito, nivel_de_tabla(proposito), modelo=valor, origen=origen)
            modelo, effort, _ = modelo_de_nivel(nivel_pedido, proveedor=proveedor)
            return Ruta(proposito, nivel_pedido, modelo=modelo, effort=effort, origen=origen)
        nivel = nivel_de_tabla(proposito)
        previo = AJUSTES_PREVIOS.get(proposito)
        if previo and (getattr(settings, previo, "") or os.environ.get(previo, "") or "").strip():
            return Ruta(proposito, nivel, origen=previo)
    ajuste = _ajuste_de_dificultad(nivel, proveedor=proveedor)
    if ajuste is None:
        modelo, effort, origen = modelo_de_nivel(nivel, proveedor=proveedor)
        return Ruta(proposito, nivel, modelo=modelo, effort=effort, origen=origen)
    nivel, effort_turno, dificultad = ajuste
    modelo, effort, origen = modelo_de_nivel(nivel, proveedor=proveedor)
    if not (getattr(settings, f"LLM_EFFORT_{_SETTING_NIVEL[nivel]}", "") or "").strip():
        effort = effort_turno  # an explicit LLM_EFFORT_<TIER> still wins over the turn's difficulty
    return Ruta(
        proposito,
        nivel,
        modelo=modelo,
        effort=effort,
        origen=f"{origen}+dificultad:{dificultad}",
        dificultad=dificultad,
    )


def siguiente(ruta: Ruta, *, proveedor: str, modelo_base: str, effort_base: str | None = None) -> Ruta | None:
    """The route one tier up that runs on ANOTHER model (or effort), or None.

    Tiers that resolve to the same model are skipped, so escalation never repeats a
    call on the model that just failed. None when escalation is off or nothing is above.
    """
    if not getattr(settings, "LLM_ESCALATION", True):
        return None
    actual = (ruta.modelo_efectivo(modelo_base), ruta.effort or effort_base)
    for nivel in NIVELES[NIVELES.index(ruta.nivel) + 1 :]:
        candidata = resolver(ruta.proposito, proveedor=proveedor, nivel=nivel)
        if (candidata.modelo_efectivo(modelo_base), candidata.effort or effort_base) != actual:
            return Ruta(
                ruta.proposito,
                nivel,
                modelo=candidata.modelo_efectivo(modelo_base),
                effort=candidata.effort,
                origen=f"escalado:{candidata.origen}",
            )
    return None


# --------------------------------------------------------------------------- #
# Escalation by difficulty (the verifier or the critic rejected the answer)
# --------------------------------------------------------------------------- #


def tope_de_escalado() -> NivelDificultad:
    """The highest level an escalation may reach (``LLM_DIFICULTAD_TOPE``, ``maxima`` by default)."""
    valor = (getattr(settings, "LLM_DIFICULTAD_TOPE", "") or "maxima").strip().lower()
    if valor not in DIFICULTADES:
        raise ValueError(f"LLM_DIFICULTAD_TOPE desconocido: {valor!r} ({', '.join(DIFICULTADES)}).")
    return valor  # type: ignore[return-value]


def _destino(dificultad: Dificultad, proposito: str, *, proveedor: str, modelo_base: str) -> tuple[str, str | None]:
    with en_turno(dificultad):
        ruta = resolver(proposito, proveedor=proveedor)
    return ruta.modelo_efectivo(modelo_base), ruta.effort


def escalar(
    dificultad: Dificultad,
    *,
    proposito: str,
    proveedor: str,
    quien: str,
    motivo: str,
    modelo_base: str = "",
) -> Dificultad | None:
    """The turn one level up after ``quien`` (verifier, critic…) rejected the output of ``proposito``, or None.

    Levels where ``proposito`` would run on the same model and effort are skipped, so a retry
    never repeats the call that was just rejected. None when escalation is off
    (``LLM_ESCALATION``), at the ceiling (``LLM_DIFICULTAD_TOPE``) or when nothing above changes
    the route (always the case with no routing profile: the default behaviour is untouched).
    """
    if not getattr(settings, "LLM_ESCALATION", True):
        return None
    tope = DIFICULTADES.index(tope_de_escalado())
    actual = _destino(dificultad, proposito, proveedor=proveedor, modelo_base=modelo_base)
    for nivel in DIFICULTADES[DIFICULTADES.index(dificultad.nivel) + 1 : tope + 1]:
        candidata = replace(dificultad, nivel=nivel)
        if _destino(candidata, proposito, proveedor=proveedor, modelo_base=modelo_base) != actual:
            linea = f"{quien}: {' '.join(motivo.split())[:160]} → {nivel}"
            logger.info("Escalating turn difficulty %s -> %s (%s)", dificultad.nivel, nivel, linea)
            return replace(candidata, escalados=(*dificultad.escalados, linea))
    return None


@dataclass(frozen=True)
class Escalado(Generic[T]):
    """The outcome of :func:`con_escalado`: the last result, the level it ran at and why each retry happened."""

    resultado: T
    dificultad: Dificultad
    aceptado: bool
    intentos: int
    rechazos: tuple[str, ...] = ()


def con_escalado(
    producir: Callable[[Dificultad], T],
    juzgar: Callable[[T], str | None],
    *,
    dificultad: Dificultad,
    proposito: str,
    proveedor: str,
    quien: str,
    modelo_base: str = "",
) -> Escalado[T]:
    """Produce, judge, and on a rejection produce again one level up, until accepted or at the ceiling.

    ``producir`` runs inside :func:`en_turno` at the current level (build the routed providers
    there); ``juzgar`` returns the rejection reason, or None to accept. The last result is
    returned even when it was rejected: what to do with it is the caller's decision, as before.
    """
    rechazos: list[str] = []
    actual = dificultad
    while True:
        with en_turno(actual):
            resultado = producir(actual)
        motivo = juzgar(resultado)
        if motivo is None:
            return Escalado(resultado, actual, True, len(rechazos) + 1, tuple(rechazos))
        rechazos.append(motivo)
        siguiente_nivel = escalar(
            actual, proposito=proposito, proveedor=proveedor, quien=quien, motivo=motivo, modelo_base=modelo_base
        )
        if siguiente_nivel is None:
            return Escalado(resultado, actual, False, len(rechazos), tuple(rechazos))
        actual = siguiente_nivel


_SIN_VARIANTES: set[tuple[str, str]] = set()


def aplicar(provider: Any, ruta: Ruta) -> Any:
    """The provider that serves ``ruta``: ``provider`` itself when nothing changes.

    Providers that cannot switch model (test doubles, third-party providers without
    ``con_modelo``) are kept as they are, with a warning once.
    """
    modelo = ruta.modelo_efectivo(provider.model)
    effort = ruta.effort
    if modelo == provider.model and (effort is None or effort == getattr(provider, "effort", None)):
        return provider
    con_modelo = getattr(provider, "con_modelo", None)
    if not callable(con_modelo):
        clave = (str(getattr(provider, "name", "?")), ruta.proposito)
        if clave not in _SIN_VARIANTES:
            _SIN_VARIANTES.add(clave)
            logger.warning(
                "Provider %s cannot switch model: purpose %s keeps %s instead of %s.",
                clave[0],
                ruta.proposito,
                provider.model,
                modelo,
            )
        return provider
    return con_modelo(modelo, effort=effort)


def para(provider: Any, proposito: str) -> Any:
    """``provider`` re-purposed (and routed) for ``proposito`` when it is metered; as is otherwise."""
    con_proposito = getattr(provider, "con_proposito", None)
    return con_proposito(proposito) if callable(con_proposito) else provider


# --------------------------------------------------------------------------- #
# Validation of a structured output (the deterministic gate escalation uses)
# --------------------------------------------------------------------------- #

Validador = Callable[[dict[str, Any]], str | None]


def fallo_de_esquema(datos: dict[str, Any], schema: dict[str, Any]) -> str | None:
    """Why ``datos`` does not match ``schema`` (JSON Schema), or None.

    None as well when the schema itself cannot be checked here: this gate only
    ever ADDS a retry, it never rejects what the caller would have accepted.
    """
    if not schema:
        return None
    try:
        from jsonschema import Draft202012Validator
        from jsonschema.exceptions import SchemaError
    except ImportError:  # pragma: no cover - jsonschema ships with the dependencies
        return None
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError:
        return None
    error = next(iter(Draft202012Validator(schema).iter_errors(datos)), None)
    if error is None:
        return None
    ruta = "/".join(str(paso) for paso in error.absolute_path) or "(raíz)"
    return f"{ruta}: {error.message[:200]}"


def fallo_de_salida(datos: dict[str, Any], schema: dict[str, Any], validadores: Sequence[Validador]) -> str | None:
    """The first failure among the schema and the caller's own deterministic checks."""
    fallo = fallo_de_esquema(datos, schema)
    if fallo is not None:
        return f"esquema: {fallo}"
    for validar in validadores:
        fallo = validar(datos)
        if fallo:
            return fallo
    return None


def describir(
    proveedor: str,
    modelo_base: str,
    propositos: Sequence[str] | None = None,
    *,
    dificultad: NivelDificultad | None = None,
) -> list[dict[str, Any]]:
    """The effective routing table (for logs, docs and ``ops``): one row per purpose.

    ``dificultad`` shows the table a turn of that level would run on.
    """
    filas: list[dict[str, Any]] = []
    with en_turno(Dificultad(dificultad) if dificultad is not None else dificultad_activa()):
        for proposito in propositos or [fila.patron for fila in TABLA]:
            ruta = resolver(proposito, proveedor=proveedor)
            filas.append(
                {
                    "proposito": proposito,
                    "nivel": ruta.nivel,
                    "modelo": ruta.modelo_efectivo(modelo_base),
                    "effort": ruta.effort,
                    "origen": ruta.origen,
                    "dificultad": ruta.dificultad,
                }
            )
    return filas


__all__ = [
    "AJUSTES_DIFICULTAD",
    "AJUSTES_PREVIOS",
    "DIFICULTADES",
    "NIVELES",
    "PERFILES",
    "TABLA",
    "Dificultad",
    "Escalado",
    "Nivel",
    "NivelDificultad",
    "Proposito",
    "Ruta",
    "Senal",
    "SenalesDificultad",
    "Validador",
    "aplicar",
    "con_escalado",
    "describir",
    "dificultad_activa",
    "dificultad_fija",
    "en_turno",
    "escalar",
    "evaluar_dificultad",
    "fallo_de_esquema",
    "fallo_de_salida",
    "modelo_de_nivel",
    "nivel_de_tabla",
    "para",
    "perfil_activo",
    "resolver",
    "siguiente",
    "tope_de_escalado",
]
