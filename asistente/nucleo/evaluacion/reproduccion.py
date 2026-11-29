"""A provider that replays a case's reference script (``guion``): the suite's model-free mode.

It drives the REAL household brain — its understanding, the tax specialist and the module specialists with their
tools, the shared evidence ledger, the collaboration runtime, the synthesis, the figures gate, the verifier and the
pending-action logic — and only the model's decisions come from the script. That proves, without any key, that each
case is satisfiable (its expected figures can appear with a citation and pass the figures gate), that the
expectations are checked correctly, and that routing, the calculators and the ``actua`` guarantee still work. It says
nothing about how a real model behaves: that is what ``run`` with a provider measures.

The script has one list of turns per conversation the brain opens: ``fiscal`` (the tax specialist; its answer IS the
answer when the turn goes straight to it), ``especialista:<clave>`` (each module specialist, consumed in order if it is
consulted more than once), ``cerebro`` (the brain's synthesis, or its own answer when no specialist is needed) and
``intencion`` (the plan the intent model would write, read only when the brain's rules are not confident; without
it the brain falls back to its rules). Final texts may use ``{cifra:<nombre>}`` (the calculator's figure for that
expectation) and ``{fragmento:<herramienta>}`` (the fragment id the latest call to that tool produced). The verifier
is answered with every cited claim supported: this mode does not test the verifier.

Captured real cases have no reference script, but they have the turn that actually happened (masked):
:func:`guion_de_captura` turns it into a script that replays THAT turn. Replaying it is the accepted case's standing
negative control (:func:`reproducir_capturas`): the case must still FAIL on the answer that was given — if it passes,
the case no longer detects the mistake it was accepted for (a calculator or the expectations changed) and the report
says so. Re-running real cases against a candidate VARIANT is a normal run of the suite (``runner.evaluar``) with
these cases: scripted providers in tests, a real model only on explicit opt-in with a USD cap
(``casos-reales reproducir``).

**Recorded trajectories** (``eval_data/trayectorias/<caso>/<nombre>.json``, :class:`TrayectoriaGrabada`) are the cheapest
regression of all: no agent runs. :func:`reproducir_trayectorias` checks each recording against the trajectory
assertions of its case and compares with what the recording says must happen — pass, or fail exactly the named
assertions. A recording of a bad path that stops failing means an assertion no longer catches what it was written
for; a good one that starts failing means an assertion became stricter than intended. :func:`grabar_trayectoria` and
:func:`grabar_informe` store new ones (from a run of the suite, a real turn's audit record, or written by hand).
Run them with ``python -m asistente.nucleo.evaluacion.reproduccion trayectorias``.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
import re
import sys
import threading
from typing import Any

from pydantic import ValidationError

from asistente.nucleo.agent.providers.base import ModelTurn, ProviderError, TextCallback, ToolCall, ToolResult, ToolSpec
from asistente.nucleo.evaluacion.modelos import CasoEvaluacion, InformeEvaluacion, LlamadaGuion, PasoGuion
from asistente.nucleo.evaluacion.modelos_trayectoria import (
    Esperado,
    OrigenGrabacion,
    ResultadoAsercion,
    Trayectoria,
    TrayectoriaGrabada,
    clave_de,
)

_FRAGMENTO_RE = re.compile(r"\[(F\d+)\]")
_MARCADOR_RE = re.compile(r"\{(cifra|fragmento):([A-Za-z0-9_]+)\}")
_FRASE_RE = re.compile(r"[^.!?\n]+(?:[.!?]+|$)")
_RESPUESTA_RE = re.compile(r"<respuesta>\n(.*?)\n</respuesta>", re.DOTALL)
# The verifier's claim-by-claim protocol: the code splits the answer and asks only about the doubtful claims.
_DUDOSA_RE = re.compile(r"^- id=(A\d+) \| cita: (.+)$", re.MULTILINE)
_USO = {"input_tokens": 0, "output_tokens": 0}
# Conversations of a script. ``intencion`` holds the plan the intent model would write (one ``datos`` step).
CONVERSACION_FISCAL = "fiscal"
CONVERSACION_CEREBRO = "cerebro"
CONVERSACION_INTENCION = "intencion"
# A tool only the tax specialist has: it tells its conversation apart from the brain's own (synthesis) one.
_HERRAMIENTA_FISCAL = "buscar_fuentes"


class _Conversacion:
    def __init__(self, proveedor: ProveedorReproduccion, clave: str) -> None:
        self._proveedor = proveedor
        self._clave = clave
        self._nombres: dict[str, str] = {}

    def step(self, *, allow_tools: bool = True, on_text: TextCallback | None = None) -> ModelTurn:
        paso = self._proveedor.siguiente(self._clave)
        if paso is None:
            texto = "No tengo más pasos en el guion."
            return ModelTurn(text=texto, tool_calls=[], stop_reason="end", usage=dict(self._proveedor.uso))
        if paso.herramientas:
            llamadas = []
            for indice, llamada in enumerate(paso.herramientas):
                identificador = f"guion_{self._proveedor.numero()}_{indice}"
                self._nombres[identificador] = llamada.nombre
                llamadas.append(ToolCall(id=identificador, name=llamada.nombre, arguments=dict(llamada.argumentos)))
            return ModelTurn(text="", tool_calls=llamadas, stop_reason="tool_use", usage=dict(self._proveedor.uso))
        texto = self._proveedor.resolver(paso.texto or "")
        if on_text is not None:
            on_text(texto)
        return ModelTurn(text=texto, tool_calls=[], stop_reason="end", usage=dict(self._proveedor.uso))

    def add_tool_results(self, results: list[ToolResult]) -> None:
        for resultado in results:
            nombre = self._nombres.get(resultado.call_id)
            ids = _FRAGMENTO_RE.findall(resultado.content)
            if nombre is not None and ids and not resultado.is_error:
                self._proveedor.fragmentos[nombre] = ids[0]

    def add_user_message(self, text: str) -> None:
        self._proveedor.mensajes.append(text)


class ProveedorReproduccion:
    """Replays ``caso.guion`` through the household brain. Satisfies the :class:`LLMProvider` protocol.

    Each conversation the brain opens is recognised by the tools it offers: a module specialist has
    ``leer_expediente`` and its module's tools (``especialista:<clave>``), the tax specialist has the corpus search
    (``fiscal``) and anything else is the brain's own synthesis (``cerebro``). The specialists run in parallel
    threads, so the shared state is guarded by a lock."""

    name = "reproduccion"
    model = "guion"

    def __init__(
        self,
        caso: CasoEvaluacion,
        cifras: dict[str, str],
        *,
        modelo: str | None = None,
        uso: dict[str, int] | None = None,
    ) -> None:
        # ``modelo``/``uso`` let a test meter a replay as if it were a priced model.
        if modelo is not None:
            self.model = modelo
        self.uso = dict(uso or _USO)
        self._caso = caso
        self._cifras = cifras
        self._cerrojo = threading.Lock()
        self.colas: dict[str, list[PasoGuion]] = {clave: list(pasos) for clave, pasos in (caso.guion or {}).items()}
        self.fragmentos: dict[str, str] = {}
        self.mensajes: list[str] = []
        self._contador = 0

    def siguiente(self, clave: str) -> PasoGuion | None:
        with self._cerrojo:
            cola = self.colas.get(clave)
            return cola.pop(0) if cola else None

    def numero(self) -> int:
        with self._cerrojo:
            self._contador += 1
            return self._contador

    def resolver(self, texto: str) -> str:
        def sustituir(encontrado: re.Match[str]) -> str:
            tipo, nombre = encontrado.group(1), encontrado.group(2)
            if tipo == "cifra":
                return self._cifras.get(nombre, encontrado.group(0))
            fragmento = self.fragmentos.get(nombre)
            return f"[{fragmento}]" if fragmento else encontrado.group(0)

        return _MARCADOR_RE.sub(sustituir, texto)

    def _clave(self, tools: Sequence[ToolSpec]) -> str:
        nombres = [t.name for t in tools]
        if "leer_expediente" in nombres:
            claves = sorted(self._caso.modulos, key=len, reverse=True)
            for nombre in nombres:
                for clave in claves:
                    if nombre.startswith(f"{clave}_"):
                        return f"especialista:{clave}"
            return "especialista:desconocido"
        if _HERRAMIENTA_FISCAL in nombres:
            return CONVERSACION_FISCAL
        return CONVERSACION_CEREBRO

    def start(
        self, *, system: str, tools: list[ToolSpec], history: list[dict[str, Any]], user_message: str
    ) -> _Conversacion:
        return _Conversacion(self, self._clave(tools))

    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], schema_name: str, attachments: Any = None
    ) -> dict[str, Any]:
        propiedades = schema.get("properties", {})
        if schema_name == "intencion":
            paso = self.siguiente(CONVERSACION_INTENCION)
            if paso is None or paso.datos is None:
                # No scripted plan: the brain falls back to its rules, as it does when the intent model fails.
                raise ProviderError("El guion no tiene plan para el modelo de intención.")
            return dict(paso.datos)
        if "afirmaciones" not in propiedades:
            raise ProviderError(f"El modo reproducción no responde a «{schema_name}».")
        return _veredictos(user, propiedades["afirmaciones"])


def _veredictos(user: str, esquema: dict[str, Any]) -> dict[str, Any]:
    """The verifier's answer with every cited claim supported (this mode does not test the verifier)."""
    campos = esquema.get("items", {}).get("properties", {})
    if "id" in campos:
        # Claim by claim: the code sent only the doubtful claims, one per line.
        afirmaciones = [
            {"id": juez_id, "veredicto": "no_normativa" if cita == "sin cita" else "respaldada", "motivo": ""}
            for juez_id, cita in _DUDOSA_RE.findall(user)
        ]
    else:
        # The extraction protocol (until the claim-by-claim verifier is integrated): every cited sentence.
        encontrada = _RESPUESTA_RE.search(user)
        respuesta = encontrada.group(1) if encontrada else ""
        afirmaciones = [
            {"texto": frase.strip(), "fragmentos": ids, "veredicto": "respaldada", "motivo": ""}
            for frase in _FRASE_RE.findall(respuesta)
            if (ids := _FRAGMENTO_RE.findall(frase))
        ]
    return {"tipo_respuesta": "respuesta", "declara_falta_de_criterio": False, "afirmaciones": afirmaciones}


def guion_de_captura(contenido: Any) -> dict[str, list[PasoGuion]] | None:
    """A script replaying a captured turn of the household brain (``revision.ContenidoCandidato``). None without the
    answer.

    The plan is the brain's own (its report's ``intencion``), or one encargo per specialist that reported; each
    specialist repeats its calls and gives a short report; the answer that was given is the tax specialist's when the
    turn went straight to it (``paso_directo``), else the brain's synthesis, after the brain's own calls."""
    respuesta = getattr(contenido, "respuesta", None)
    if not respuesta:
        return None
    traza = [t for t in getattr(contenido, "tool_trace", []) or [] if isinstance(t, dict) and not t.get("is_error")]
    por_agente: dict[str, list[LlamadaGuion]] = {}
    for entrada in traza:
        agente = str(entrada.get("agent") or "asesor")
        bruto = entrada.get("arguments")
        argumentos: dict[str, Any] = dict(bruto) if isinstance(bruto, dict) else {}
        por_agente.setdefault(agente, []).append(LlamadaGuion(nombre=str(entrada.get("tool")), argumentos=argumentos))
    cerebro = getattr(contenido, "cerebro", None) or {}
    resumen = getattr(contenido, "cerebro_resumen", None) or {}
    ruta = cerebro.get("ruta") or resumen.get("ruta")
    especialistas = list(getattr(contenido, "modos_especialistas", {}) or {})
    if por_agente.get("asesor") and "fiscal" not in especialistas:
        especialistas.insert(0, "fiscal")
    especialistas += [a.removeprefix("especialista_") for a in por_agente if a.startswith("especialista_")]
    especialistas = [e for e in dict.fromkeys(especialistas) if e != "cerebro"]

    def con_informe(llamadas: list[LlamadaGuion], texto: str) -> list[PasoGuion]:
        return [*([PasoGuion(herramientas=llamadas)] if llamadas else []), PasoGuion(texto=texto)]

    guion: dict[str, list[PasoGuion]] = {}
    plan = cerebro.get("intencion") if isinstance(cerebro.get("intencion"), dict) else None
    if plan is None and especialistas:
        plan = {
            "tipo": "ambito" if len(especialistas) == 1 else "cruzada",
            "encargos": [
                {
                    "id": f"e{i}",
                    "especialista": e,
                    "pregunta": str(getattr(contenido, "pregunta", "")),
                    "depende_de": [],
                }
                for i, e in enumerate(especialistas, start=1)
            ],
        }
    if plan is not None:
        guion[CONVERSACION_INTENCION] = [PasoGuion(datos=_plan_del_modelo(plan))]
    directo = ruta == "paso_directo" or (ruta is None and especialistas == ["fiscal"])
    informe = "Informe del especialista (reproducción de lo capturado)."
    if "fiscal" in especialistas:
        guion[CONVERSACION_FISCAL] = con_informe(por_agente.get("asesor", []), str(respuesta) if directo else informe)
    for agente, llamadas in por_agente.items():
        if agente.startswith("especialista_"):
            guion[f"especialista:{agente.removeprefix('especialista_')}"] = con_informe(llamadas, informe)
    if not directo:
        guion[CONVERSACION_CEREBRO] = con_informe(por_agente.get(CONVERSACION_CEREBRO, []), str(respuesta))
    return guion


def _plan_del_modelo(plan: dict[str, Any]) -> dict[str, Any]:
    """A captured ``Intencion`` as the intent model writes it (the schema's fields, nothing else)."""
    return {
        "tipo": str(plan.get("tipo") or "ambito"),
        "encargos": [
            {
                "id": str(e.get("id") or f"e{i}"),
                "especialista": str(e.get("especialista") or ""),
                "pregunta": str(e.get("pregunta") or ""),
                "depende_de": [str(d) for d in e.get("depende_de") or []],
                "motivo": str(e.get("motivo") or ""),
            }
            for i, e in enumerate(plan.get("encargos") or [], start=1)
            if isinstance(e, dict)
        ],
        "necesita_memoria": bool(plan.get("necesita_memoria")),
        "confianza": 0.9,
        "resumen": str(plan.get("resumen") or ""),
        "aclaracion": "",
    }


def reproducir_capturas(
    casos: Sequence[tuple[CasoEvaluacion, dict[str, list[PasoGuion]] | None]], **kwargs: Any
) -> tuple[Any, list[str]]:
    """Replay each accepted case's captured run (no model). Returns (report, ids of the cases that PASS on it).

    A real case that passes on its own captured mistake catches nothing any more: those ids need a review.
    ``kwargs`` go to ``runner.evaluar`` (``config``, ``suite_huella``); the environment is a replay one.
    """
    from pathlib import Path
    import tempfile

    from asistente.nucleo.evaluacion.runner import Entorno, evaluar, proveedor_reproduccion
    from asistente.nucleo.evaluacion.variantes import VARIANTE_BASE
    from asistente.plataforma.ops.consumo import ConsumoStore

    con_guion = [
        CasoEvaluacion.model_validate({**c.model_dump(), "guion": g, "requiere": sorted({*c.requiere, "cerebro"})})
        for c, g in casos
        if g is not None
    ]
    consumo = ConsumoStore(str(Path(tempfile.mkdtemp(prefix="evaluacion-capturas-")) / "consumo.sqlite3"))
    entorno = Entorno(proveedor=proveedor_reproduccion, consumo=consumo, modo="reproduccion")
    informe = evaluar(con_guion, VARIANTE_BASE, entorno, casos_reales=len(con_guion), **kwargs)
    siguen_aprobando = [r.id for r in informe.casos if r.aprobado and not r.omitido]
    return informe, siguen_aprobando


# --------------------------------------------------------------------------- #
# Recorded trajectories
# --------------------------------------------------------------------------- #

TRAYECTORIAS_DIR = Path(__file__).resolve().parents[3] / "eval_data" / "trayectorias"


class GrabacionesInvalidasError(ValueError):
    """The recordings cannot be loaded or point at nothing (Spanish message with every problem)."""


@dataclass
class ResultadoGrabacion:
    ruta: Path
    grabacion: TrayectoriaGrabada
    resultados: list[ResultadoAsercion] = field(default_factory=list)

    @property
    def fallan(self) -> list[str]:
        return sorted({r.clave for r in self.resultados if r.cumple is False})

    @property
    def coincide(self) -> bool:
        """Replaying gave exactly what the recording expects."""
        return set(self.fallan) == set(self.grabacion.esperado.fallan)

    def explicacion(self) -> str:
        esperado = self.grabacion.esperado
        if self.coincide:
            return (
                "aprueba, como se espera" if esperado.aprueba else f"falla en {', '.join(self.fallan)}, como se espera"
            )
        sobran = sorted(set(self.fallan) - set(esperado.fallan))
        faltan = sorted(set(esperado.fallan) - set(self.fallan))
        partes = []
        if sobran:
            partes.append(f"falla también en {', '.join(sobran)}")
        if faltan:
            partes.append(f"ya no falla en {', '.join(faltan)} (la aserción no detecta el error grabado)")
        return "; ".join(partes)


@dataclass
class InformeTrayectorias:
    grabaciones: list[ResultadoGrabacion] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(g.coincide for g in self.grabaciones)

    @property
    def discrepancias(self) -> list[ResultadoGrabacion]:
        return [g for g in self.grabaciones if not g.coincide]

    def formatear(self) -> str:
        buenas = sum(g.grabacion.esperado.aprueba for g in self.grabaciones)
        lineas = [
            f"Trayectorias grabadas: {len(self.grabaciones)} ({buenas} buenas, {len(self.grabaciones) - buenas} malas); "
            f"coinciden con lo esperado: {len(self.grabaciones) - len(self.discrepancias)}"
        ]
        for g in self.grabaciones:
            marca = "ok " if g.coincide else "MAL"
            lineas.append(f"  [{marca}] {g.grabacion.caso}/{g.grabacion.nombre}: {g.explicacion()}")
            if not g.coincide:
                lineas.extend(f"        · {r.clave}: {r.detalle}" for r in g.resultados if r.cumple is False)
        return "\n".join(lineas)


def cargar_grabaciones(directorio: Path = TRAYECTORIAS_DIR) -> list[tuple[Path, TrayectoriaGrabada]]:
    """Every recording under ``directorio``. Raises :class:`GrabacionesInvalidasError` with every problem found."""
    grabaciones: list[tuple[Path, TrayectoriaGrabada]] = []
    problemas: list[str] = []
    for ruta in sorted(directorio.rglob("*.json")) if directorio.exists() else []:
        try:
            grabacion = TrayectoriaGrabada.model_validate_json(ruta.read_text(encoding="utf-8"))
        except (OSError, ValidationError) as exc:
            problemas.append(f"{ruta.relative_to(directorio)}: {exc}")
            continue
        if ruta.stem != grabacion.nombre or ruta.parent.name != grabacion.caso:
            problemas.append(
                f"{ruta.relative_to(directorio)}: debe estar en «{grabacion.caso}/{grabacion.nombre}.json»"
            )
            continue
        grabaciones.append((ruta, grabacion))
    if problemas:
        raise GrabacionesInvalidasError("Las trayectorias grabadas tienen errores:\n- " + "\n- ".join(problemas))
    return grabaciones


def reproducir_trayectorias(
    directorio: Path = TRAYECTORIAS_DIR, *, casos: Sequence[CasoEvaluacion] | None = None
) -> InformeTrayectorias:
    """Check every recording against its case's trajectory assertions (no model, no agent, no tools).

    ``casos`` defaults to the versioned suite. Raises :class:`GrabacionesInvalidasError` when a recording names a case
    that does not exist or has no trajectory assertions, or expects a failure of an assertion the case does not have.
    """
    from asistente.nucleo.evaluacion.suite import cargar_casos
    from asistente.nucleo.evaluacion.trayectoria import comprobar_trayectoria

    por_id = {c.id: c for c in (casos if casos is not None else cargar_casos())}
    informe = InformeTrayectorias()
    problemas: list[str] = []
    for ruta, grabacion in cargar_grabaciones(directorio):
        caso = por_id.get(grabacion.caso)
        nombre = f"{grabacion.caso}/{grabacion.nombre}"
        if caso is None:
            problemas.append(f"{nombre}: el caso «{grabacion.caso}» no existe en la suite")
            continue
        if not caso.trayectoria:
            problemas.append(f"{nombre}: el caso no tiene aserciones de trayectoria")
            continue
        claves = {clave_de(a) for a in caso.trayectoria}
        desconocidas = sorted(set(grabacion.esperado.fallan) - claves)
        if desconocidas:
            problemas.append(f"{nombre}: espera que fallen aserciones que el caso no tiene: {', '.join(desconocidas)}")
            continue
        informe.grabaciones.append(
            ResultadoGrabacion(
                ruta=ruta, grabacion=grabacion, resultados=comprobar_trayectoria(caso, grabacion.trayectoria)
            )
        )
    if problemas:
        raise GrabacionesInvalidasError("Las trayectorias grabadas tienen errores:\n- " + "\n- ".join(problemas))
    return informe


def grabar_trayectoria(
    caso: CasoEvaluacion,
    trayectoria: Trayectoria,
    directorio: Path = TRAYECTORIAS_DIR,
    *,
    nombre: str,
    descripcion: str = "",
    origen: OrigenGrabacion = "modelo",
    hoy: date | None = None,
) -> Path:
    """Store ``trayectoria`` as a recording of ``caso``, expecting what its assertions give NOW (review it before
    committing: a recording pins a behaviour). A trajectory of a real user's turn must be masked first
    (:mod:`.redaccion`) and, like any real case, stays out of the repository."""
    from asistente.nucleo.evaluacion.trayectoria import comprobar_trayectoria

    fallan = sorted({r.clave for r in comprobar_trayectoria(caso, trayectoria) if r.cumple is False})
    grabacion = TrayectoriaGrabada(
        caso=caso.id,
        nombre=nombre,
        descripcion=descripcion,
        origen=origen,
        grabada_el=hoy or date.today(),
        esperado=Esperado(aprueba=not fallan, fallan=fallan),
        trayectoria=trayectoria.model_copy(update={"caso": caso.id}),
    )
    ruta = directorio / caso.id / f"{nombre}.json"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(grabacion.model_dump_json(indent=2, exclude_defaults=True) + "\n", encoding="utf-8")
    return ruta


def grabar_informe(
    informe: InformeEvaluacion,
    casos: Sequence[CasoEvaluacion],
    directorio: Path = TRAYECTORIAS_DIR,
    *,
    prefijo: str | None = None,
) -> list[Path]:
    """Record the trajectory of every case of a run report that has trajectory assertions (omitted cases and runs
    that failed outright are skipped). Each recording is named ``<prefix>-<variant>``."""
    from asistente.nucleo.evaluacion.trayectoria import capturar

    if informe.con_casos_reales:
        raise ValueError("el informe incluye casos reales (privados): sus trayectorias no se graban en el repositorio")
    por_id = {c.id: c for c in casos}
    nombre = re.sub(r"[^a-z0-9_-]", "-", f"{prefijo or informe.modo}-{informe.variante}".lower())[:64]
    rutas: list[Path] = []
    for resultado in informe.casos:
        caso = por_id.get(resultado.id)
        if caso is None or not caso.trayectoria or resultado.omitido or resultado.ejecucion.error:
            continue
        trayectoria = capturar(caso, resultado.ejecucion)
        origen: OrigenGrabacion = "modelo" if informe.modo == "modelo" else "sintetica"
        rutas.append(grabar_trayectoria(caso, trayectoria, directorio, nombre=nombre, origen=origen))
    return rutas


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m asistente.nucleo.evaluacion.reproduccion",
        description="Trayectorias grabadas: reprodúcelas sin modelo o graba las de un informe de evaluación.",
    )
    sub = parser.add_subparsers(dest="orden", required=True)
    reproducir = sub.add_parser(
        "trayectorias", help="Comprueba cada trayectoria grabada contra las aserciones de su caso."
    )
    reproducir.add_argument("--dir", type=Path, default=TRAYECTORIAS_DIR)
    grabar = sub.add_parser("grabar", help="Graba las trayectorias de un informe de evaluación (JSON).")
    grabar.add_argument("informe", type=Path)
    grabar.add_argument("--dir", type=Path, default=TRAYECTORIAS_DIR)
    grabar.add_argument("--prefijo", default=None)
    args = parser.parse_args(argv)

    from asistente.nucleo.evaluacion.suite import cargar_casos

    if args.orden == "grabar":
        informe = InformeEvaluacion.model_validate_json(args.informe.read_text(encoding="utf-8"))
        rutas = grabar_informe(informe, cargar_casos(), args.dir, prefijo=args.prefijo)
        for ruta in rutas:
            print(ruta)
        print(f"{len(rutas)} trayectoria(s) grabada(s). Revísalas antes de versionarlas.")
        return 0
    try:
        resultado = reproducir_trayectorias(args.dir)
    except GrabacionesInvalidasError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(resultado.formatear())
    return 0 if resultado.ok else 1


__all__ = [
    "TRAYECTORIAS_DIR",
    "GrabacionesInvalidasError",
    "InformeTrayectorias",
    "ProveedorReproduccion",
    "ResultadoGrabacion",
    "cargar_grabaciones",
    "grabar_informe",
    "grabar_trayectoria",
    "guion_de_captura",
    "main",
    "reproducir_capturas",
    "reproducir_trayectorias",
]


if __name__ == "__main__":
    raise SystemExit(main())
