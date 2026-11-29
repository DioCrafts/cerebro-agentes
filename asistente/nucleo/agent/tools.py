"""Tools the agent can call, and their execution against local state.

Tools are deliberately few and typed. Everything that must be *exact* — what
the law says, what the user declared, which rules fire — lives behind a tool,
so the model orchestrates and reasons but never has to recall a figure.

This file holds only the CORE tools: the corpus search, the doctrine validity graph, the case (read it,
record facts with their provenance, evaluate the rules). Domain tools come from the modules through the registry
(``modulos/contrato.py``): a module flagged ``herramientas_directas`` (the tax module) has its read-only tools
offered right after the corpus search and run with the run's evidence ledger; the other modules are the brain's
specialists (``cerebro/colaboracion/modulos.py``).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
import json
import logging
from typing import TYPE_CHECKING, Any

from asistente.conocimiento.doctrine.citas import extract_citations, identify_document
from asistente.conocimiento.doctrine.grafo import DoctrineGraph
from asistente.nucleo.agent.evidence import SOURCE_TYPES, EvidenceLedger, Fragment
from asistente.nucleo.agent.lectura_completa import LEER_NORMA_TOOL, leer_norma
from asistente.nucleo.agent.procedencia import AVISO_SIN_RESPALDO, sin_respaldo
from asistente.nucleo.agent.providers.base import ToolCall, ToolSpec
from asistente.nucleo.agent.search import CorpusSearcher, SearchFilters, normalize_date
from asistente.nucleo.decision.fact_extractor import SHARED_HOUSEHOLD_FACTS, _coerce_value
from asistente.nucleo.decision.interpreter import _merge_facts
from asistente.nucleo.decision.rules_engine import evaluate_rules
from asistente.nucleo.decision.schemas import Fact
from asistente.nucleo.gemelo.modelo import GemeloDigital
from asistente.nucleo.modulos.contrato import ContextoModulo
from asistente.nucleo.modulos.perfil import tipo_esperado
from asistente.nucleo.proactive.jobs import hoy_en_espana

if TYPE_CHECKING:
    from asistente.nucleo.modulos.contrato import HerramientaModulo, Modulo

logger = logging.getLogger(__name__)

MAX_SEARCH_RESULTS = 10

SEARCH_TOOL = ToolSpec(
    name="buscar_fuentes",
    description=(
        "Busca en el corpus fiscal español (legislación consolidada del BOE, consultas vinculantes de la DGT, "
        "resoluciones del TEAC, jurisprudencia y contenido de la AEAT) y devuelve fragmentos literales, cada uno con "
        "un identificador citable [F#], su autoridad, fecha y si es vinculante. Úsala antes de afirmar cualquier "
        "norma, cifra, plazo o criterio. La búsqueda es semántica: escribe la consulta como una frase descriptiva "
        "con los términos técnicos de la norma (p. ej. 'exención por reinversión en vivienda habitual artículo 38 "
        "LIRPF requisitos y plazo'), no como palabras sueltas. Usa `tipo_fuente` para pedir expresamente la ley, la "
        "jurisprudencia o la doctrina administrativa sobre un punto ya localizado."
    ),
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "consulta": {"type": "string", "description": "Qué buscar, en español, con terminología técnica."},
            "tipo_fuente": {
                "type": "string",
                "enum": list(SOURCE_TYPES),
                "description": (
                    "Restringe a un tipo: 'normativa' (leyes y reglamentos, BOE y boletines autonómicos), "
                    "'jurisprudencia' (TS, TC), 'doctrina_administrativa' (DGT, TEAC) o 'aeat' (manuales y páginas "
                    "informativas). Omítelo para buscar en todo."
                ),
            },
            "tributo": {
                "type": "string",
                "description": "Tributo al que acotar si procede: IRPF, IVA, ISD, ITP_AJD, IS, IP, IIVTNU…",
            },
            "ambito": {
                "type": "string",
                "description": (
                    "'estatal', o 'autonomico:<comunidad>' para normativa propia de una comunidad autónoma "
                    "(la estatal se incluye siempre)."
                ),
            },
            "solo_vinculante": {
                "type": "boolean",
                "description": "true para devolver solo doctrina marcada como vinculante.",
            },
            "desde_fecha": {
                "type": "string",
                "description": (
                    "AAAA o AAAA-MM-DD. Descarta consultas, resoluciones y sentencias anteriores a esa fecha; úsalo "
                    "cuando una reforma o una sentencia posterior haya podido dejar superada la doctrina antigua. "
                    "La legislación consolidada (sin fecha de resolución) se mantiene siempre."
                ),
            },
            "vigente_en": {
                "type": "string",
                "description": (
                    "AAAA-MM-DD (o AAAA: el 31 de diciembre de ese año). Devuelve la ley tal como estaba ese día, no "
                    "la de hoy. Úsalo siempre que la pregunta sea sobre un ejercicio o un hecho pasado: el IRPF de "
                    "2022 se rige por el texto vigente a 31 de diciembre de 2022."
                ),
            },
            "max_resultados": {"type": "integer", "description": f"Entre 1 y {MAX_SEARCH_RESULTS}. Por defecto 6."},
        },
        "required": ["consulta"],
    },
)

READ_ARTICLE_TOOL = ToolSpec(
    name="leer_articulo",
    description=(
        "Lee entero un artículo o una disposición de una norma del corpus por su identificador, con su fragmento "
        "citable [F#], sus fechas de vigencia y los artículos a los que remite. Úsala cuando ya sabes qué precepto "
        "necesitas: porque un fragmento de buscar_fuentes lo nombra o se queda corto, porque otro artículo remite a "
        "él, o porque el usuario lo cita («artículo 68 de la LIRPF»). Es exacta donde la búsqueda es aproximada. Con "
        "`fecha` devuelve la redacción que regía ese día. Las normas disponibles y sus artículos se ven con "
        "indice_norma."
    ),
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "norma": {
                "type": "string",
                "description": "La sigla (LIRPF, LIVA, LGT…), el identificador del BOE o «Ley 35/2006».",
            },
            "articulo": {"type": "string", "description": "Número del artículo: «68», «7 bis»."},
            "disposicion": {
                "type": "string",
                "description": "En vez de `articulo`: «Disposición adicional cuarta», «Disposición transitoria 18».",
            },
            "fecha": {
                "type": "string",
                "description": "AAAA-MM-DD o AAAA (31 de diciembre). La redacción vigente ese día; sin ella, la de hoy.",
            },
            "apartado": {
                "type": "string",
                "description": "Solo ese apartado numerado («2») de un artículo largo. Sin él, el artículo entero.",
            },
        },
        "required": ["norma"],
    },
)

LAW_INDEX_TOOL = ToolSpec(
    name="indice_norma",
    description=(
        "Sin argumentos, lista las normas del corpus que se pueden leer por artículos. Con `norma`, devuelve su "
        "índice: títulos, capítulos y el rótulo de cada artículo y disposición. Úsala para orientarte en una ley "
        "(qué capítulo trata las deducciones, qué artículos tiene) antes de leer con leer_articulo. No es una "
        "fuente citable: cita el artículo que leas."
    ),
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "norma": {"type": "string", "description": "La sigla, el identificador del BOE o «Ley 35/2006»."},
            "contiene": {
                "type": "string",
                "description": "Muestra solo los títulos, capítulos y artículos cuyo rótulo contiene este texto.",
            },
        },
    },
)

#: An article read whole can be long (the IRPF's article 68 runs past 40,000 characters): what one call returns.
MAX_CARACTERES_ARTICULO = 14_000

READ_CASE_TOOL = ToolSpec(
    name="consultar_expediente",
    description=(
        "Devuelve el expediente fiscal del usuario: ejercicio, hechos ya conocidos (residencia, tipo de renta, "
        "importes, actividad…), datos que faltan y obligaciones candidatas detectadas. Consúltalo antes de "
        "preguntar al usuario algo que quizá ya haya dicho."
    ),
    input_schema={"type": "object", "additionalProperties": False, "properties": {}},
)

RECORD_FACTS_TOOL = ToolSpec(
    name="registrar_hechos",
    # The core's own sentences. The toolbox appends the modules' ``ayuda_registrar_hechos`` (the shapes of the
    # facts they know): see :func:`registrar_hechos_spec`.
    description=(
        "Guarda en el expediente hechos que el usuario ha declarado expresamente en esta conversación (o que ha "
        "corregido). No registres inferencias ni supuestos tuyos. Se comprueba contra los mensajes del usuario: "
        "cada cifra tiene que ser una que él haya escrito, y un sí/no o un texto (y los JSON de abajo) necesitan "
        "`cita_del_usuario` con sus palabras literales que lo dicen; lo que salga de una fuente, un documento o un "
        "módulo se rechaza (pregúntaselo)."
    ),
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "hechos": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "nombre": {"type": "string", "minLength": 1},
                        "valor": {"type": ["string", "number", "boolean"]},
                        "cita_del_usuario": {"type": "string"},
                    },
                    "required": ["nombre", "valor"],
                },
            }
        },
        "required": ["hechos"],
    },
)

EVALUATE_RULES_TOOL = ToolSpec(
    name="evaluar_obligaciones",
    description=(
        "Ejecuta el catálogo determinista de reglas sobre el expediente y devuelve las obligaciones tributarias "
        "candidatas, los hechos que faltan para confirmarlas y las fuentes normativas de cada regla. El catálogo es "
        "parcial: que una obligación no aparezca no significa que no exista."
    ),
    input_schema={"type": "object", "additionalProperties": False, "properties": {}},
)


VALIDITY_TOOL = ToolSpec(
    name="consultar_vigencia",
    description=(
        "Consulta el grafo de doctrina para saber si una consulta de la DGT, una resolución del TEAC o una "
        "sentencia sigue vigente: qué resoluciones posteriores la confirman, matizan, superan o contradicen. "
        "Úsala antes de apoyarte en doctrina de hace años o cuando dos fuentes parezcan discrepar. El resultado es "
        "un indicio construido a partir de las citas entre resoluciones, no una fuente: para afirmar que algo está "
        "superado, busca y cita la resolución posterior con buscar_fuentes."
    ),
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "referencia": {
                "type": "string",
                "description": (
                    "La resolución tal como se cita: 'V1234-19', 'resolución TEAC 00/1234/2017', "
                    "'STS de 3 de junio de 2020 (rec. 1234/2019)', 'STC 182/2021'."
                ),
            }
        },
        "required": ["referencia"],
    },
)

_RELACION_VERBO = {
    "cita": "la cita",
    "confirma": "la confirma",
    "matiza": "la matiza",
    "supera": "la supera",
    "contradice": "la contradice",
}


def fecha_de_vigencia(valor: str) -> str | None:
    """«2022» → «2022-12-31» (a tax year is judged on its last day); «2022-06-30» as it is; None if malformed."""
    valor = valor.strip()
    if len(valor) == 4 and valor.isdigit():
        return f"{valor}-12-31"
    try:
        return datetime.strptime(valor[:10], "%Y-%m-%d").date().isoformat()
    except ValueError:
        return None


def _plano(texto: str) -> str:
    import unicodedata

    sin = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return " ".join(sin.lower().split())


def _apartado_de(texto: str, apartado: str) -> str | None:
    """The paragraphs of the numbered apartado ``apartado`` («2»): from «2. » up to the next «N. » paragraph."""
    numero = apartado.strip().rstrip(".")
    if not numero.isdigit():
        return None
    dentro: list[str] = []
    for parrafo in texto.split("\n"):
        cabeza = parrafo.split(". ", 1)[0]
        if cabeza.isdigit() and len(cabeza) <= 3 and parrafo.startswith(f"{cabeza}. "):
            if dentro:
                break
            if cabeza == numero:
                dentro.append(parrafo)
            continue
        if dentro:
            dentro.append(parrafo)
    return "\n".join(dentro) if dentro else None


@dataclass(frozen=True)
class ToolOutcome:
    content: str
    summary: str
    is_error: bool = False


def _error(message: str) -> ToolOutcome:
    return ToolOutcome(content=message, summary=message[:120], is_error=True)


def registrar_hechos_spec(ayudas: Iterable[str]) -> ToolSpec:
    """``registrar_hechos`` with the modules' help on the facts they know appended to the core's sentences."""
    partes = [RECORD_FACTS_TOOL.description, *(texto.strip() for texto in ayudas if texto and texto.strip())]
    return ToolSpec(
        name=RECORD_FACTS_TOOL.name, description=" ".join(partes), input_schema=RECORD_FACTS_TOOL.input_schema
    )


def modulos_del_nucleo() -> list[Modulo]:
    """The modules the operator has on, in registry order: where direct tools and fact helpers come from."""
    from asistente.nucleo.modulos.registro import modulos_activos

    return modulos_activos()


_CASE_ONLY_TOOLS = frozenset({READ_CASE_TOOL.name, RECORD_FACTS_TOOL.name, EVALUATE_RULES_TOOL.name})


# A tool the core adds to a run (the household modules' specialists): its spec and its handler.
ExtraTool = tuple[ToolSpec, Callable[[dict[str, Any]], ToolOutcome]]


class Toolbox:
    """Holds the per-run state the tools read and mutate."""

    def __init__(
        self,
        *,
        searcher: CorpusSearcher,
        ledger: EvidenceLedger,
        gemelo: GemeloDigital | None = None,
        default_k: int = 6,
        graph: DoctrineGraph | None = None,
        allowed: frozenset[str] | None = None,
        extra: Sequence[ExtraTool] = (),
        mensajes_usuario: Sequence[str] | None = None,
        modulos: Sequence[Modulo] | None = None,
    ) -> None:
        # Subagents get a subset of the tools (a researcher must not edit the twin).
        self._allowed = allowed
        # The user's own messages of this conversation: what registrar_hechos may record (agent/procedencia.py).
        # None (a toolbox outside a conversation) records nothing.
        self.mensajes_usuario = (
            [m for m in mensajes_usuario if isinstance(m, str)] if mensajes_usuario is not None else None
        )
        # Tools added by the caller for this run (the memory, the modules' proposals, ``pedir_dato``…), last.
        self._extra = tuple(extra)
        self._graph = graph
        self._searcher = searcher
        self.ledger = ledger
        self.gemelo = gemelo
        self.gemelo_changed = False
        self._default_k = default_k
        # The modules this toolbox draws on (default: every module the operator has on, from the registry).
        fuentes = tuple(modulos) if modulos is not None else tuple(modulos_del_nucleo())
        # Read-only tools a module declares direct (``GanchosAgente.directas``), offered right after the corpus search
        # (a tool that prepares or acts never runs without the specialist's confirmation flow: not offered here).
        self._directas: dict[str, tuple[Modulo, HerramientaModulo]] = {}
        # Shared facts whose shape a module knows: name -> validate and return the canonical text to store.
        self._estructurados: dict[str, Callable[[Any], str]] = {}
        from asistente.nucleo.modulos.ganchos import ganchos_de

        agentes = [(modulo, ganchos_de(modulo).agente) for modulo in fuentes]
        for modulo, agente in agentes:
            directas = set(agente.directas)
            for herramienta in modulo.herramientas:
                if herramienta.spec.name in directas and herramienta.efecto == "lectura":
                    self._directas.setdefault(herramienta.spec.name, (modulo, herramienta))
            estructurados: Mapping[str, Callable[[Any], str]] = agente.hechos_estructurados or {}
            for nombre, normalizar in estructurados.items():
                self._estructurados.setdefault(nombre, normalizar)
        self._record_spec = registrar_hechos_spec(agente.ayuda_registrar_hechos for _modulo, agente in agentes)

    def specs(self) -> list[ToolSpec]:
        from asistente.nucleo.agent.navegacion import especificaciones_navegacion

        specs = [SEARCH_TOOL]
        # Reading by identifier needs a corpus indexed by articles (the BOE's blocks): offered when the searcher
        # can do it, right after the search.
        if self._lee_por_articulos():
            specs.extend(
                [READ_ARTICLE_TOOL, LAW_INDEX_TOOL, *especificaciones_navegacion(self._searcher), LEER_NORMA_TOOL]
            )
        specs.extend(herramienta.spec for _modulo, herramienta in self._directas.values())
        if self._graph is not None:
            specs.append(VALIDITY_TOOL)
        if self.gemelo is not None:
            specs.extend([READ_CASE_TOOL, self._record_spec, EVALUATE_RULES_TOOL])
        specs.extend(spec for spec, _handler in self._extra)
        if self._allowed is not None:
            specs = [spec for spec in specs if spec.name in self._allowed]
        return specs

    def execute(self, call: ToolCall) -> ToolOutcome:
        from asistente.nucleo.agent.navegacion import manejadores_navegacion

        if call.arguments_error:
            return _error(f"No se pudo interpretar la llamada: {call.arguments_error}. Reenvíala con JSON válido.")
        handlers: dict[str, Callable[[dict[str, Any]], ToolOutcome]] = {
            SEARCH_TOOL.name: self._search,
            READ_ARTICLE_TOOL.name: self._read_article,
            LAW_INDEX_TOOL.name: self._law_index,
            LEER_NORMA_TOOL.name: lambda a: ToolOutcome(*leer_norma(a, buscador=self._searcher, ledger=self.ledger)),
            VALIDITY_TOOL.name: self._validity,
            READ_CASE_TOOL.name: self._read_case,
            RECORD_FACTS_TOOL.name: self._record_facts,
            EVALUATE_RULES_TOOL.name: self._evaluate_rules,
        }
        handlers.update(manejadores_navegacion(self._searcher, self.ledger, self._with_validity))
        for nombre, (modulo, herramienta) in self._directas.items():
            handlers.setdefault(nombre, self._directa(modulo, herramienta))
        handlers.update({spec.name: handler for spec, handler in self._extra if spec.name not in handlers})
        handler = handlers.get(call.name)
        unavailable = (
            (call.name in _CASE_ONLY_TOOLS and self.gemelo is None)
            or (self._allowed is not None and call.name not in self._allowed)
        ) or (call.name == VALIDITY_TOOL.name and self._graph is None)
        unavailable = unavailable or (
            call.name in (READ_ARTICLE_TOOL.name, LAW_INDEX_TOOL.name, LEER_NORMA_TOOL.name)
            and not self._lee_por_articulos()
        )
        if handler is None or unavailable:
            return _error(f"Herramienta no disponible: {call.name}.")
        try:
            return handler(call.arguments)
        except Exception as exc:  # a tool failure is reported to the model, never crashes the turn
            logger.exception("tool %s failed", call.name)
            return _error(f"La herramienta {call.name} falló: {exc}")

    # ------------------------------------------------------------------ #

    def _directa(self, modulo: Modulo, herramienta: HerramientaModulo) -> Callable[[dict[str, Any]], ToolOutcome]:
        """A direct module tool: it registers its own fragments in the run's ledger; its text goes as it is."""

        def ejecutar(arguments: dict[str, Any]) -> ToolOutcome:
            from asistente.nucleo.agent.procedencia import ProcedenciaCifras
            from asistente.nucleo.modulos.perfil import perfil_de
            from asistente.nucleo.modulos.puertas import POLITICA_DIRECTA, ejecutar_herramienta

            contexto = ContextoModulo(
                perfil=perfil_de(self.gemelo),
                hoy=hoy_en_espana(),
                case_id=self.gemelo.gemelo_id if self.gemelo is not None else None,
                evidencia=self.ledger,
                gemelo=self.gemelo,
                procedencia=ProcedenciaCifras(textos_usuario=self.mensajes_usuario or (), ledger=self.ledger),
            )
            salida = ejecutar_herramienta(modulo, herramienta, arguments, contexto, politica=POLITICA_DIRECTA)
            resultado = salida.resultado
            if resultado is None:
                if salida.excepcion is not None:
                    return _error(f"La herramienta {herramienta.spec.name} falló: {salida.excepcion}")
                return _error(salida.mensaje)
            contenido = resultado.contenido
            if resultado.citas:
                contenido += "\nFuentes: " + "; ".join(resultado.citas)
            return ToolOutcome(content=contenido, summary=resultado.resumen, is_error=resultado.es_error)

        return ejecutar

    def _search(self, arguments: dict[str, Any]) -> ToolOutcome:
        query = arguments.get("consulta")
        if not isinstance(query, str) or not query.strip():
            return _error("Falta 'consulta' (texto no vacío).")
        source_type = arguments.get("tipo_fuente")
        if source_type is not None and source_type not in SOURCE_TYPES:
            return _error(f"'tipo_fuente' debe ser uno de: {', '.join(SOURCE_TYPES)}.")
        raw_k = arguments.get("max_resultados", self._default_k)
        k = raw_k if isinstance(raw_k, int) and not isinstance(raw_k, bool) else self._default_k
        k = max(1, min(MAX_SEARCH_RESULTS, k))

        def _text(key: str) -> str | None:
            value = arguments.get(key)
            return value.strip() if isinstance(value, str) and value.strip() else None

        date_from = _text("desde_fecha")
        if date_from is not None and normalize_date(date_from) is None:
            return _error("'desde_fecha' debe tener formato AAAA o AAAA-MM-DD.")
        vigente_en = _text("vigente_en")
        if vigente_en is not None:
            vigente_en = fecha_de_vigencia(vigente_en)
            if vigente_en is None:
                return _error("'vigente_en' debe tener formato AAAA o AAAA-MM-DD.")
        filters = SearchFilters(
            vigente_en=vigente_en,
            date_from=date_from,
            source_type=source_type,
            tributo=_text("tributo"),
            jurisdiction_scope=_text("ambito"),
            binding_only=arguments.get("solo_vinculante") is True,
        )
        docs = self._searcher.search(query.strip(), k=k, filters=filters)
        if not docs:
            hint = " Prueba sin filtros o con otra formulación." if not filters.is_empty() else ""
            return ToolOutcome(
                content=f"Sin resultados para esta búsqueda.{hint}",
                summary="0 fragmentos",
            )
        fragments = [
            self.ledger.register(text=doc.texto or "", metadata=self._with_validity(dict(doc.metadatos or {})))
            for doc in docs
        ]
        # A repeated search can return chunks already registered; show each once.
        unique = list({fragment.fragment_id: fragment for fragment in fragments}.values())
        body = "\n\n".join(fragment.render() for fragment in unique)
        alerts = self._validity_alerts(unique)
        if alerts:
            body += "\n\n" + alerts
        return ToolOutcome(
            content=body,
            summary=f"{len(unique)} fragmentos: {', '.join(f.fragment_id for f in unique)}",
        )

    # ------------------------------------------------------------------ #
    # Reading the law by identifier
    # ------------------------------------------------------------------ #

    def _lee_por_articulos(self) -> bool:
        return callable(getattr(self._searcher, "leer_precepto", None))

    def _normas_disponibles(self) -> str:
        buscador: Any = self._searcher  # guarded by _lee_por_articulos
        normas = buscador.normas()
        if not normas:
            return "El corpus no tiene todavía ninguna norma indexada por artículos: usa buscar_fuentes."
        lineas = [
            f"- {n.sigla + ': ' if n.sigla else ''}{n.titulo or n.norma_id} ({n.norma_id}; {n.preceptos} preceptos)"
            for n in normas
        ]
        return "Normas que se pueden leer por artículos:\n" + "\n".join(lineas)

    def _read_article(self, arguments: dict[str, Any]) -> ToolOutcome:
        def _text(key: str) -> str | None:
            value = arguments.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                value = str(value)
            return value.strip() if isinstance(value, str) and value.strip() else None

        norma, articulo, disposicion = _text("norma"), _text("articulo"), _text("disposicion")
        if norma is None:
            return _error("Falta 'norma' (la sigla, el identificador del BOE o «Ley 35/2006»).")
        if (articulo is None) == (disposicion is None):
            return _error("Indica 'articulo' («68») o 'disposicion' («Disposición adicional cuarta»), uno de los dos.")
        fecha = _text("fecha")
        if fecha is not None:
            fecha = fecha_de_vigencia(fecha)
            if fecha is None:
                return _error("'fecha' debe tener formato AAAA o AAAA-MM-DD.")
        buscador: Any = self._searcher
        if buscador.resolver_norma(norma) is None:
            return _error(
                f"No encuentro la norma «{norma}» entre las indexadas por artículos.\n{self._normas_disponibles()}"
            )
        if articulo is not None:
            articulo = " ".join(articulo.lower().replace("artículo", "").replace("articulo", "").split())
        precepto = buscador.leer_precepto(norma, articulo=articulo, disposicion=disposicion, fecha=fecha)
        nombre = f"artículo {articulo}" if articulo is not None else str(disposicion)
        if precepto is None:
            versiones = buscador.versiones_de(norma, articulo=articulo, disposicion=disposicion)
            if versiones and fecha is not None:
                return ToolOutcome(
                    content=(
                        f"El {nombre} no existía el {fecha}: su primera redacción rige desde el "
                        f"{versiones[0].vigente_desde}."
                    ),
                    summary=f"{nombre}: no existía el {fecha}",
                )
            return _error(f"La norma no tiene {nombre}. Mira su índice con indice_norma.")
        if precepto.sin_contenido:
            anterior = next(
                (
                    v
                    for v in reversed(buscador.versiones_de(norma, articulo=articulo, disposicion=disposicion))
                    if not v.sin_contenido and v.vigente_desde < precepto.vigente_desde
                ),
                None,
            )
            pista = (
                f" Su última redacción con texto rigió del {anterior.vigente_desde} al {anterior.vigente_hasta}: "
                "pídela con `fecha` si la pregunta es sobre ese periodo."
                if anterior is not None
                else ""
            )
            return ToolOutcome(
                content=f"{precepto.rotulo} — sin contenido desde el {precepto.vigente_desde} ({precepto.texto.strip() or 'derogado'}).{pista}",
                summary=f"{nombre}: sin contenido",
            )
        from asistente.conocimiento.indice.buscador import fragmento_de_precepto
        from asistente.conocimiento.llm.security import sanitize_context_documents

        apartado = _text("apartado")
        if apartado is not None:
            recorte = _apartado_de(precepto.texto, apartado)
            if recorte is None:
                return _error(f"El {nombre} no tiene un apartado «{apartado}» numerado. Léelo entero sin 'apartado'.")
            from dataclasses import replace

            precepto = replace(precepto, texto=recorte)
        doc = fragmento_de_precepto(precepto, maximo=MAX_CARACTERES_ARTICULO)
        if apartado is not None:
            doc = doc.con(metadatos={**doc.metadatos, "chunk_id": f"{doc.metadatos['chunk_id']}:ap{apartado}"})
        # The law's text is still retrieved content: the same sanitising as a search result.
        doc = next(iter(sanitize_context_documents([doc])))
        fragment = self.ledger.register(text=doc.texto or "", metadata=self._with_validity(dict(doc.metadatos)))
        notas: list[str] = []
        if doc.metadatos.get("recortado"):
            notas.append(
                f"El artículo sigue: se muestran sus primeros {MAX_CARACTERES_ARTICULO} caracteres. Pide el apartado "
                "que necesites con `apartado`."
            )
        if precepto.vigente_hasta:
            notas.append(
                f"Esta redacción rigió del {precepto.vigente_desde} al {precepto.vigente_hasta}; NO es la vigente hoy."
            )
        else:
            notas.append(f"Redacción vigente, en vigor desde el {precepto.vigente_desde}.")
        if precepto.notas:
            notas.append("Última modificación según el BOE: " + precepto.notas[0])
        if precepto.remisiones:
            propias = [a for a, otra in precepto.remisiones if otra is None][:20]
            ajenas = [f"art. {a} de {otra}" for a, otra in precepto.remisiones if otra is not None][:10]
            if propias:
                notas.append("Remite a los artículos de esta norma: " + ", ".join(propias) + ".")
            if ajenas:
                notas.append("Remite a otras normas: " + "; ".join(ajenas) + ".")
        return ToolOutcome(
            content=fragment.render() + "\n\n" + "\n".join(notas),
            summary=f"{nombre} de {norma}: {fragment.fragment_id}",
        )

    def _law_index(self, arguments: dict[str, Any]) -> ToolOutcome:
        norma = arguments.get("norma")
        if not isinstance(norma, str) or not norma.strip():
            return ToolOutcome(content=self._normas_disponibles(), summary="normas disponibles")
        buscador: Any = self._searcher
        preceptos = buscador.indice_de_norma(norma.strip())
        if not preceptos:
            return _error(
                f"No encuentro la norma «{norma}» entre las indexadas por artículos.\n{self._normas_disponibles()}"
            )
        contiene = arguments.get("contiene")
        filtro = _plano(contiene) if isinstance(contiene, str) and contiene.strip() else None
        lineas: list[str] = []
        ruta_anterior: tuple[str, ...] = ()
        mostrados = 0
        for p in preceptos:
            if filtro is not None and not any(filtro in _plano(t) for t in (*p.jerarquia, p.rotulo)):
                continue
            # Print each heading once, when the path changes.
            for nivel, encabezado in enumerate(p.jerarquia):
                if nivel >= len(ruta_anterior) or ruta_anterior[nivel] != encabezado:
                    lineas.append(f"{'  ' * nivel}{encabezado}")
            ruta_anterior = p.jerarquia
            estado = " (sin contenido)" if p.sin_contenido else ""
            lineas.append(f"{'  ' * len(p.jerarquia)}{p.rotulo}{estado}")
            mostrados += 1
        if not lineas:
            return ToolOutcome(content=f"Ningún rótulo de la norma contiene «{contiene}».", summary="0 preceptos")
        cabeza = preceptos[0]
        titulo = cabeza.norma_titulo or cabeza.sigla or cabeza.norma_id
        return ToolOutcome(
            content=f"Índice de {titulo} ({cabeza.norma_id}). No es citable: lee el artículo.\n" + "\n".join(lineas),
            summary=f"índice de {norma.strip()}: {mostrados} preceptos",
        )

    # ------------------------------------------------------------------ #
    # Doctrine validity
    # ------------------------------------------------------------------ #

    def _with_validity(self, metadata: dict[str, Any]) -> dict[str, Any]:
        """Stamp a retrieved chunk with its document's validity status."""
        if self._graph is None:
            return metadata
        doc = identify_document(metadata)
        if doc is None:
            return metadata
        status = self._graph.vigencia(doc.clave)
        if status.estado != "desconocido":
            metadata["_doc_key"] = status.clave
            metadata["_vigencia_estado"] = status.estado
            metadata["_vigencia_resumen"] = status.resumen
        return metadata

    def _validity_alerts(self, fragments: list[Fragment]) -> str:
        """Warn the model about superseded/disputed doctrine among the results,
        and about results that disagree with each other."""
        if self._graph is None:
            return ""
        lines: list[str] = []
        for fragment in fragments:
            if fragment.vigencia in ("superada", "discutida", "matizada"):
                lines.append(f"- [{fragment.fragment_id}] {fragment.title}: {fragment.vigencia_resumen}")
        by_key = {fragment.doc_key: fragment for fragment in fragments if fragment.doc_key}
        for key, fragment in by_key.items():
            for arista in self._graph.salientes(key):
                other = by_key.get(arista.destino)
                if other is not None and arista.relacion in ("supera", "contradice", "matiza"):
                    lines.append(
                        f"- [{fragment.fragment_id}] {_RELACION_VERBO[arista.relacion].replace('la ', '')} a "
                        f"[{other.fragment_id}] (según el grafo de citas)."
                    )
        if not lines:
            return ""
        return (
            "ALERTAS DE VIGENCIA (indicios del grafo de citas entre resoluciones; compruébalos leyendo la resolución "
            "posterior antes de afirmarlos):\n" + "\n".join(dict.fromkeys(lines))
        )

    def _validity(self, arguments: dict[str, Any]) -> ToolOutcome:
        assert self._graph is not None
        reference = arguments.get("referencia")
        if not isinstance(reference, str) or not reference.strip():
            return _error("Falta 'referencia' (la resolución tal como se cita).")
        citas = extract_citations(reference)
        if not citas:
            return _error(
                "No reconozco esa referencia. Usa el número de consulta (V1234-19), el RG del TEAC (00/1234/2017), "
                "o 'STS … (rec. 1234/2019)' / 'STC 182/2021'."
            )
        blocks: list[str] = []
        for cita in citas[:3]:
            nodo = self._graph.get(cita.clave)
            if nodo is None:
                blocks.append(
                    f"{cita.texto}: no consta en el grafo (ni está en el corpus ni la cita ningún documento)."
                )
                continue
            status = self._graph.vigencia(nodo.clave)
            lines = [
                f"{self._graph.etiqueta(nodo)} — estado: {status.estado.upper()}. {status.resumen}"
                + (
                    ""
                    if nodo.en_corpus
                    else " (No está en el corpus: solo se conoce por las citas de otros documentos.)"
                )
            ]
            for arista in self._graph.entrantes(nodo.clave):
                otro = self._graph.get(arista.origen)
                if otro is not None:
                    evidencia = f" — «{arista.evidencia}»" if arista.evidencia and arista.relacion != "cita" else ""
                    lines.append(f"  · {self._graph.etiqueta(otro)} {_RELACION_VERBO[arista.relacion]}{evidencia}")
            for arista in self._graph.salientes(nodo.clave):
                otro = self._graph.get(arista.destino)
                if otro is not None and arista.relacion != "cita":
                    lines.append(f"  · {arista.relacion} a {self._graph.etiqueta(otro)}")
            blocks.append("\n".join(lines))
        blocks.append(
            "Esto es un indicio, no una fuente citable: para afirmar ante el usuario que un criterio está superado o "
            "discutido, localiza la resolución posterior con buscar_fuentes y cítala."
        )
        return ToolOutcome(content="\n\n".join(blocks), summary=f"vigencia de {len(citas[:3])} referencia(s)")

    def _case_snapshot(self) -> dict[str, Any]:
        gemelo = self.gemelo
        assert gemelo is not None
        return {
            "ejercicio": str(gemelo.obtener_metadato_dominio("fiscal", "ejercicio") or ""),
            "ambito_territorial": str(gemelo.obtener_metadato_dominio("fiscal", "ambito_territorial") or "ES"),
            "hechos": {fact.name: fact.value for fact in gemelo.facts},
            "datos_pendientes": [missing.fact_name for missing in gemelo.missing_facts],
            "obligaciones_candidatas": [
                {
                    "id": obligation.obligation_id,
                    "titulo": obligation.title,
                    "estado": obligation.status.value,
                    "faltan_para_confirmar": obligation.blocking_missing_facts,
                }
                for obligation in gemelo.obligation_candidates
            ],
        }

    def _read_case(self, arguments: dict[str, Any]) -> ToolOutcome:
        del arguments
        snapshot = self._case_snapshot()
        return ToolOutcome(
            content=json.dumps(snapshot, ensure_ascii=False, default=str),
            summary=f"{len(snapshot['hechos'])} hechos conocidos",
        )

    def _record_facts(self, arguments: dict[str, Any]) -> ToolOutcome:
        assert self.gemelo is not None
        raw_facts = arguments.get("hechos")
        if not isinstance(raw_facts, list) or not raw_facts:
            return _error("Falta 'hechos' (lista no vacía de {nombre, valor}).")

        accepted: list[Fact] = []
        rejected: list[str] = []
        sin_palabras = False
        for item in raw_facts:
            name = item.get("nombre") if isinstance(item, dict) else None
            value = item.get("valor") if isinstance(item, dict) else None
            expected = (SHARED_HOUSEHOLD_FACTS.get(name) or tipo_esperado(name)) if isinstance(name, str) else None
            if not isinstance(name, str) or expected is None:
                rejected.append(f"{name!r}: nombre de hecho desconocido")
                continue
            normalizar = self._estructurados.get(name)
            if normalizar is not None:
                try:
                    value = normalizar(value)
                except ValueError as exc:
                    rejected.append(f"{name}: {exc}")
                    continue
            coerced = _coerce_value(
                expected=expected,
                value_string=value if isinstance(value, str) else None,
                value_number=value if isinstance(value, int | float) and not isinstance(value, bool) else None,
                value_boolean=value if isinstance(value, bool) else None,
            )
            if coerced is None:
                rejected.append(f"{name}: valor {value!r} no es de tipo {expected.value}")
                continue
            motivo = sin_respaldo(
                coerced,
                expected,
                item.get("cita_del_usuario"),
                self.mensajes_usuario,
                detalle=normalizar is not None,
            )
            if motivo is not None:
                rejected.append(f"{name}: no se ha guardado, {motivo}")
                sin_palabras = True
                continue
            accepted.append(
                Fact(
                    fact_id=f"fact_{name}",
                    name=name,
                    value=coerced,
                    value_type=expected,
                    source="user_statement_via_agent",
                    confidence=0.9,
                )
            )

        if accepted:
            merged = _merge_facts(accepted, self.gemelo)
            known = {fact.name for fact in merged}
            metadatos_dom = {k: dict(v) for k, v in self.gemelo.metadatos_dominio.items()}
            period = next((fact for fact in accepted if fact.name == "periodo_fiscal"), None)
            if period is not None:
                metadatos_dom.setdefault("fiscal", {})["ejercicio"] = str(period.value)
            update: dict[str, Any] = {
                "facts": merged,
                "missing_facts": [m for m in self.gemelo.missing_facts if m.fact_name not in known],
                "metadatos_dominio": metadatos_dom,
                "updated_at": datetime.now(UTC),
            }
            # model_copy projects the updated facts onto the twin's graph (GemeloDigital._proyectar_hechos_a_grafo).
            self.gemelo = self.gemelo.model_copy(update=update)
            self.gemelo_changed = True

        lines = [f"Registrados: {', '.join(f'{fact.name}={fact.value}' for fact in accepted) or 'ninguno'}."]
        if rejected:
            lines.append("Rechazados: " + "; ".join(rejected) + ".")
        if sin_palabras:
            lines.append(AVISO_SIN_RESPALDO)
        return ToolOutcome(
            content=" ".join(lines),
            summary=f"{len(accepted)} registrados, {len(rejected)} rechazados",
            is_error=not accepted,
        )

    def _evaluate_rules(self, arguments: dict[str, Any]) -> ToolOutcome:
        del arguments
        assert self.gemelo is not None
        result = evaluate_rules(gemelo=self.gemelo, recent_facts=[])
        if list(result.candidate_obligations) != list(self.gemelo.obligation_candidates):
            self.gemelo = self.gemelo.model_copy(
                update={"obligation_candidates": result.candidate_obligations, "updated_at": datetime.now(UTC)}
            )
            self.gemelo_changed = True
        payload = {
            "ejercicio_evaluado": result.fiscal_year,
            "obligaciones_candidatas": [
                {
                    "id": obligation.obligation_id,
                    "titulo": obligation.title,
                    "descripcion": obligation.description,
                    "riesgo": obligation.risk_level.value,
                    "fuentes_de_la_regla": [f"{ref.title} ({ref.locator})" for ref in obligation.evidence_refs],
                }
                for obligation in result.candidate_obligations
            ],
            "reglas_no_activadas": [
                {"regla": trace.rule_id, "hechos_que_faltan": trace.missing_facts}
                for trace in result.rule_traces
                if not trace.matched
            ],
            "aviso": "Catálogo de reglas parcial: la ausencia de una obligación no implica que no exista.",
        }
        return ToolOutcome(
            content=json.dumps(payload, ensure_ascii=False, default=str),
            summary=f"{len(result.candidate_obligations)} obligaciones candidatas",
        )
