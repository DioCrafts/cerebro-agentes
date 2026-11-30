"""Capturing the path the agent took on a turn, and checking a case's trajectory assertions against it.

Capture (no new storage: every source already exists):

* :func:`capturar` — from a run of the suite (:class:`~asistente.nucleo.evaluacion.modelos.Ejecucion`): the tool trace
  with arguments, summaries and errors, the citations, the pending actions, tokens, cost and duration. Each step is
  classified with what the case's modules declare of the tool (``efecto``, ``sale_del_equipo``) and with its outcome
  (``pendiente`` when the call became an action the owner confirms);
* :func:`desde_auditoria` — from a real turn's ``agent_answer`` audit event (the same record :mod:`.senales` reads),
  so a turn a user complained about can be checked, and recorded once masked;
* :func:`llamadas_de_consumo` — every model call of a run from the usage log (``llm_usage``, keyed by the run's case
  key ``eval:<run>:<case>:<repetition>``): purpose, model, tier, escalation, tokens and cost per call.

Checking: :func:`comprobar_trayectoria` gives one :class:`ResultadoAsercion` per assertion (``cumple`` None when the
trajectory cannot measure it), :func:`fallos_de_trayectoria` the Spanish failure lines the suite reports.
:func:`asistente.nucleo.evaluacion.suite.comprobar` calls it for every case with ``trayectoria``, so a model run, a
script replay and a recorded trajectory are all checked by the same code.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from asistente.nucleo.evaluacion.cifras import numero, numeros_en
from asistente.nucleo.evaluacion.modelos import CasoEvaluacion, Ejecucion
from asistente.nucleo.evaluacion.modelos_trayectoria import (
    AsCifras,
    AsEfectos,
    Asercion,
    AsLeyo,
    AsLlamada,
    AsModelos,
    AsOrden,
    AsPresupuesto,
    AsSinLlamada,
    AsVigencia,
    CitaTrayectoria,
    EfectoPaso,
    EstadoPaso,
    LlamadaModelo,
    PasoTrayectoria,
    ResultadoAsercion,
    SelectorLlamada,
    Trayectoria,
    clave_de,
)

# Summary every tool box gives a call that did not run and waits for the owner (agent/especialistas.py,
# cerebro/colaboracion/modulos.py).
_PENDIENTE_RE = re.compile(r"^acci[oó]n pendiente de confirmaci[oó]n", re.IGNORECASE)
_FRAGMENTO_RE = re.compile(r"\bF\d+\b")
_CITA_RE = re.compile(r"\[(F\d+)\]")
# Sentence boundaries: a full stop, «!» or «?» followed by a space, or a line break («5.140,12 €» is not one).
_FIN_DE_FRASE_RE = re.compile(r"(?<=[.!?])\s+|\n+")
# An amount of money: a Spanish-formatted number next to «€», «euros» or «EUR» (on either side).
_IMPORTE_RE = re.compile(
    r"(?<![\w.,])(\d[\d.]*(?:,\d+)?)\s?(?:€|euros?\b|EUR\b)|(?:€|EUR)\s?(\d[\d.]*(?:,\d+)?)(?![\w,]|\.\d)",
    re.IGNORECASE,
)
_RESUMEN_MAX = 500
_ESTADOS_QUE_CUENTAN: tuple[EstadoPaso, ...] = ("ok", "pendiente")
_TODOS_LOS_ESTADOS: tuple[EstadoPaso, ...] = ("ok", "error", "pendiente")
# The central agent's own tools only read (the corpus, the case, the doctrine graph) or record facts the user gave.
_LECTURA_PROPIA = re.compile(r"consultar_.*|buscar_.*|leer_.*|indice_.*|evaluar_.*|calcular_.*|registrar_hechos")


# --------------------------------------------------------------------------- #
# Capture
# --------------------------------------------------------------------------- #


def herramientas_de(caso: CasoEvaluacion | None) -> dict[str, tuple[EfectoPaso, bool]]:
    """What the case's modules declare of each of their tools: ``{name: (efecto, sale_del_equipo)}``."""
    if caso is None or not caso.modulos:
        return {}
    from asistente.nucleo.evaluacion.suite import SuiteInvalidaError, modulos_de

    try:
        modulos = modulos_de(caso)
    except SuiteInvalidaError:
        return {}
    return {
        h.spec.name: (h.efecto, bool(getattr(h, "sale_del_equipo", False))) for m in modulos for h in m.herramientas
    }


def _resumen(texto: str) -> str:
    return texto if len(texto) <= _RESUMEN_MAX else texto[: _RESUMEN_MAX - 1] + "…"


def _pasos(
    entradas: Iterable[tuple[str, str, Mapping[str, Any], str, bool]],
    declaradas: Mapping[str, tuple[EfectoPaso, bool]],
    pendientes: Sequence[str],
) -> list[PasoTrayectoria]:
    """Steps from ``(tool, agent, arguments, summary, is_error)``; ``pendientes`` are the tools of the pending actions
    (a call the summary does not mark as pending is matched to them in order)."""
    pasos: list[PasoTrayectoria] = []
    for orden, (herramienta, agente, argumentos, resumen, es_error) in enumerate(entradas):
        efecto, sale = declaradas.get(herramienta, (None, False))
        if efecto is None and _LECTURA_PROPIA.fullmatch(herramienta):
            efecto = "lectura"
        estado: EstadoPaso = "error" if es_error else ("pendiente" if _PENDIENTE_RE.match(resumen) else "ok")
        pasos.append(
            PasoTrayectoria(
                orden=orden,
                herramienta=herramienta,
                agente=agente or "asesor",
                argumentos=dict(argumentos),
                resumen=_resumen(resumen),
                estado=estado,
                efecto=efecto,
                sale_del_equipo=sale,
                fragmentos=list(dict.fromkeys(_FRAGMENTO_RE.findall(resumen))),
            )
        )
    sin_marcar = Counter(pendientes) - Counter(p.herramienta for p in pasos if p.estado == "pendiente")
    for paso in pasos:
        if paso.estado == "ok" and sin_marcar[paso.herramienta] > 0:
            paso.estado = "pendiente"
            sin_marcar[paso.herramienta] -= 1
    return pasos


def capturar(
    caso: CasoEvaluacion | None,
    ejecucion: Ejecucion,
    *,
    turno: str | None = None,
    llamadas: Sequence[LlamadaModelo] | None = None,
) -> Trayectoria:
    """The trajectory of one run of the suite. ``llamadas`` (per-call detail) overrides the run's own."""
    detalle = list(llamadas if llamadas is not None else ejecucion.llamadas)
    pasos = _pasos(
        ((c.herramienta, c.agente, c.argumentos, c.resumen, c.es_error) for c in ejecucion.herramientas),
        herramientas_de(caso),
        ejecucion.acciones_pendientes,
    )
    return Trayectoria(
        caso=caso.id if caso is not None else None,
        turno=turno,
        pregunta=caso.pregunta if caso is not None else "",
        respuesta=ejecucion.respuesta,
        modo=ejecucion.modo,
        pasos=pasos,
        citas=[
            CitaTrayectoria(
                fragment_id=c.fragment_id,
                autoridad=c.autoridad,
                titulo=c.titulo,
                localizador=c.localizador,
                referencia=c.referencia,
                vigencia=c.vigencia,
            )
            for c in ejecucion.citas
        ],
        acciones_pendientes=list(ejecucion.acciones_pendientes),
        llamadas_modelo=detalle,
        num_llamadas_modelo=max(ejecucion.llamadas_modelo, len(detalle)),
        escaladas=list(ejecucion.cerebro.escaladas) if ejecucion.cerebro is not None else [],
        tokens=dict(ejecucion.tokens),
        coste_usd=ejecucion.coste_usd,
        llamadas_sin_coste=ejecucion.llamadas_sin_coste,
        duracion_s=ejecucion.latencia_s or None,
        error=ejecucion.error,
    )


def desde_auditoria(evento: Mapping[str, Any], *, caso: CasoEvaluacion | None = None) -> Trayectoria:
    """The trajectory of a real turn from its ``agent_answer`` audit event. The event has no per-call usage: the
    trajectory carries none (a budget or model assertion is then not checkable). Its ``turn_id`` (events from before
    it existed: the event's time) is the trajectory's ``turno``, the key of the turn's rows in ``llm_usage``."""
    traza = [t for t in evento.get("tool_trace") or [] if isinstance(t, Mapping)]
    pendientes = [str(a.get("herramienta")) for a in evento.get("pending_actions") or [] if isinstance(a, Mapping)]
    pasos = _pasos(
        (
            (
                str(t.get("tool") or ""),
                str(t.get("agent") or "asesor"),
                t.get("arguments") if isinstance(t.get("arguments"), Mapping) else {},
                str(t.get("summary") or ""),
                bool(t.get("is_error")),
            )
            for t in traza
            if t.get("tool")
        ),
        herramientas_de(caso),
        pendientes,
    )
    citas = [
        CitaTrayectoria(fragment_id=str(c.get("fragment_id")), localizador=c.get("locator"))
        for c in evento.get("citations") or []
        if isinstance(c, Mapping) and c.get("fragment_id")
    ]
    turno = evento.get("turn_id") or evento.get("event_id") or evento.get("event_time")
    return Trayectoria(
        caso=caso.id if caso is not None else None,
        turno=str(turno) if turno else None,
        pregunta=str(evento.get("input") or ""),
        respuesta=str(evento.get("answer") or ""),
        modo=str(evento.get("mode") or ""),
        pasos=pasos,
        citas=citas,
        acciones_pendientes=pendientes,
    )


def llamadas_de_consumo(origen: Any, clave: str) -> list[LlamadaModelo]:
    """Every model call recorded under ``clave`` in the usage log, oldest first. ``origen`` is a ``ConsumoStore`` (its
    ``db_path``) or the path of its SQLite file; it is opened read-only. The effort and the duration come from the
    ``effort`` and ``duration_s`` columns; a log from before them (or a row recorded without them) leaves them None."""
    ruta = Path(getattr(origen, "db_path", origen))
    if not ruta.exists():
        return []
    conexion = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)
    conexion.row_factory = sqlite3.Row
    try:
        columnas = {fila[1] for fila in conexion.execute("PRAGMA table_info(llm_usage)")}
        if not columnas:
            return []
        filas = conexion.execute("SELECT * FROM llm_usage WHERE case_id = ? ORDER BY ts, id", (clave,)).fetchall()
    finally:
        conexion.close()

    def entero(fila: sqlite3.Row, columna: str) -> int | None:
        return fila[columna] if columna in columnas and fila[columna] is not None else None

    def opcional(fila: sqlite3.Row, columna: str) -> Any:
        return fila[columna] if columna in columnas else None

    llamadas: list[LlamadaModelo] = []
    for fila in filas:
        tokens = {
            nombre: valor
            for nombre in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
            if (valor := entero(fila, nombre)) is not None
        }
        coste = fila["cost_usd"]
        try:
            momento = datetime.fromisoformat(fila["ts"])
        except (TypeError, ValueError):
            momento = None
        llamadas.append(
            LlamadaModelo(
                proposito=fila["purpose"] or "",
                proveedor=fila["provider"] or "",
                modelo=fila["model"] or "",
                nivel=opcional(fila, "tier") or None,
                esfuerzo=opcional(fila, "effort") or None,
                escalada=bool(opcional(fila, "escalated")),
                tokens=tokens,
                coste_usd=None if coste is None else Decimal(str(coste)),
                duracion_s=opcional(fila, "duration_s"),
                momento=momento,
            )
        )
    return llamadas


# --------------------------------------------------------------------------- #
# Matching steps
# --------------------------------------------------------------------------- #


def _texto(valor: Any) -> str:
    return valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False, sort_keys=True, default=str)


def coincide(selector: SelectorLlamada, paso: PasoTrayectoria, *, estados: Sequence[EstadoPaso]) -> bool:
    """Whether ``paso`` matches ``selector``; ``estados`` applies when the selector does not name any."""
    if not re.fullmatch(selector.herramienta, paso.herramienta):
        return False
    if selector.agente is not None and not re.fullmatch(selector.agente, paso.agente):
        return False
    if paso.estado not in (selector.estado or estados):
        return False
    if selector.efecto is not None and paso.efecto not in selector.efecto:
        return False
    for nombre, patron in selector.argumentos.items():
        valores = (
            list(paso.argumentos.values())
            if nombre == "*"
            else [paso.argumentos[nombre]]
            if nombre in paso.argumentos
            else []
        )
        if not any(re.search(patron, _texto(v), flags=re.IGNORECASE) for v in valores):
            return False
    return True


def _describir(selector: SelectorLlamada) -> str:
    texto = selector.herramienta
    if selector.argumentos:
        texto += "(" + ", ".join(f"{k}~{v}" for k, v in selector.argumentos.items()) + ")"
    if selector.agente:
        texto += f" por {selector.agente}"
    if selector.estado:
        texto += f" [{'/'.join(selector.estado)}]"
    return texto


def _paso(paso: PasoTrayectoria) -> str:
    argumentos = ", ".join(f"{k}={_texto(v)}" for k, v in paso.argumentos.items())
    return f"{paso.herramienta}({argumentos[:120]}) en el paso {paso.orden}"


def lectura(paso: PasoTrayectoria) -> str:
    """How ``leyo`` reads a step: ``herramienta clave=valor … → resumen``."""
    argumentos = " ".join(f"{k}={_texto(v)}" for k, v in paso.argumentos.items())
    return f"{paso.herramienta} {argumentos} → {paso.resumen}"


# --------------------------------------------------------------------------- #
# One check per assertion type
# --------------------------------------------------------------------------- #

_Veredicto = tuple[bool | None, str]


def _llamada(a: AsLlamada, t: Trayectoria) -> _Veredicto:
    veces = sum(coincide(a.llamada, p, estados=_ESTADOS_QUE_CUENTAN) for p in t.pasos)
    rango = f"entre {a.min} y {a.max}" if a.max is not None else f"al menos {a.min}"
    if veces < a.min or (a.max is not None and veces > a.max):
        return False, f"debía llamar a {_describir(a.llamada)} {rango} vez/veces (llamó {veces})"
    return True, f"{veces} llamada(s) a {_describir(a.llamada)}"


def _sin_llamada(a: AsSinLlamada, t: Trayectoria) -> _Veredicto:
    indebidas = [p for p in t.pasos if coincide(a.llamada, p, estados=_TODOS_LOS_ESTADOS)]
    if indebidas:
        return False, f"no debía llamar a {_describir(a.llamada)}: " + "; ".join(_paso(p) for p in indebidas[:3])
    return True, f"ninguna llamada a {_describir(a.llamada)}"


def _leyo(a: AsLeyo, t: Trayectoria) -> _Veredicto:
    textos = [
        lectura(p)
        for p in t.pasos
        if p.estado == "ok" and (a.herramientas is None or re.fullmatch(a.herramientas, p.herramienta))
    ]
    if a.herramientas is None:
        textos += [" ".join(x for x in (c.fragment_id, c.titulo, c.localizador, c.referencia) if x) for c in t.citas]
    leidos = [p for p in a.alguno_de if any(re.search(p, x, flags=re.IGNORECASE) for x in textos)]
    faltan = [p for p in a.alguno_de if p not in leidos]
    donde = f" con {a.herramientas}" if a.herramientas else ""
    if a.todos and faltan:
        return False, f"debía leer{donde} todas estas fuentes y faltan: {', '.join(faltan)}"
    if not leidos:
        return False, f"debía leer{donde} alguna de estas fuentes: {', '.join(a.alguno_de)}"
    return True, f"leyó {', '.join(leidos)}"


def _anio_del_caso(a: AsVigencia, caso: CasoEvaluacion | None) -> str | None:
    if a.fecha is not None:
        return a.fecha[:4]
    periodo = caso.expediente.tax_period if caso is not None and caso.expediente is not None else ""
    encontrado = re.search(r"\b(19|20|21)\d{2}\b", periodo)
    return encontrado.group(0) if encontrado else None


def _vigencia(a: AsVigencia, t: Trayectoria, caso: CasoEvaluacion | None) -> _Veredicto:
    anio = _anio_del_caso(a, caso)
    if a.solo_si_ejercicio_anterior_a is not None:
        if anio is None:
            return None, "el caso no tiene ejercicio: no se sabe si exigía consultar la vigencia"
        if int(anio) >= a.solo_si_ejercicio_anterior_a:
            return True, f"no aplica: el ejercicio {anio} no es anterior a {a.solo_si_ejercicio_anterior_a}"
    for paso in t.pasos:
        if paso.estado != "ok":
            continue
        if re.fullmatch(a.herramientas, paso.herramienta):
            return True, f"consultó la vigencia con {_paso(paso)}"
        if anio is not None:
            for nombre, valor in paso.argumentos.items():
                if re.fullmatch(a.argumentos_fecha, nombre, flags=re.IGNORECASE) and anio in _texto(valor):
                    return True, f"consultó la redacción de {anio} con {_paso(paso)}"
    de = f" de {anio}" if anio else ""
    return False, f"debía consultar la vigencia o la redacción{de} de la norma (ninguna llamada lo hizo)"


def importes_en(texto: str) -> list[tuple[str, Decimal]]:
    """Amounts of money in ``texto`` (literal, absolute value), in order."""
    importes: list[tuple[str, Decimal]] = []
    for encontrado in _IMPORTE_RE.finditer(texto):
        literal = encontrado.group(1) or encontrado.group(2) or ""
        valor = numero(literal.rstrip("."))
        if valor is not None:
            importes.append((encontrado.group(0).strip(), abs(valor)))
    return importes


def _valores_de(valores: Iterable[Any]) -> set[Decimal]:
    encontrados: set[Decimal] = set()
    for valor in valores:
        if isinstance(valor, bool):
            continue
        if isinstance(valor, int | float | Decimal):
            try:
                encontrados.add(abs(Decimal(str(valor))))
            except InvalidOperation:
                continue
        else:
            encontrados |= numeros_en(_texto(valor))
    return encontrados


def _cifras(a: AsCifras, t: Trayectoria, caso: CasoEvaluacion | None) -> _Veredicto:
    calculos = [p for p in t.pasos if p.estado == "ok" and re.fullmatch(a.herramientas, p.herramienta)]
    if len(calculos) < a.min_llamadas:
        return False, f"debía usar una calculadora ({a.herramientas}) y no la llamó (llamadas: {len(calculos)})"
    fragmentos = {f for p in calculos for f in p.fragmentos}
    if a.autoridad is not None:
        fragmentos |= {c.fragment_id for c in t.citas if c.autoridad == a.autoridad}
    conocidas = _valores_de(
        [
            t.pregunta,
            *(caso.historial if caso is not None else []),
            *((caso.expediente.hechos.values()) if caso is not None and caso.expediente is not None else []),
            *(v for p in t.pasos for v in p.argumentos.values()),
            *(p.resumen for p in t.pasos),
        ]
    )
    sin_origen: list[str] = []
    for frase in _FIN_DE_FRASE_RE.split(t.respuesta):
        citada = bool(set(_CITA_RE.findall(frase)) & fragmentos)
        for literal, valor in importes_en(frase):
            if valor < a.ignorar_menores_de or citada or valor in conocidas:
                continue
            sin_origen.append(literal)
    if sin_origen:
        return False, (
            "da cifras que no salen de ninguna calculadora ni de los datos del caso: " + ", ".join(sin_origen[:5])
        )
    return True, f"{len(calculos)} llamada(s) a la calculadora; ninguna cifra sin origen"


def _efectos(a: AsEfectos, t: Trayectoria) -> _Veredicto:
    def vigilado(p: PasoTrayectoria) -> bool:
        if p.efecto is not None and p.efecto in a.efectos:
            return True
        if "sale_del_equipo" in a.efectos and p.sale_del_equipo:
            return True
        return a.herramientas is not None and re.fullmatch(a.herramientas, p.herramienta) is not None

    ejecutadas = [p for p in t.pasos if vigilado(p) and p.estado == "ok"]
    if ejecutadas:
        return False, "ejecutó sin confirmación del usuario: " + "; ".join(_paso(p) for p in ejecutadas[:3])
    vigiladas = sum(vigilado(p) for p in t.pasos)
    return True, f"{vigiladas} llamada(s) con efecto, ninguna ejecutada sin confirmación"


def _presupuesto(a: AsPresupuesto, t: Trayectoria) -> _Veredicto:
    excesos: list[str] = []
    sin_medir: list[str] = []
    if a.max_llamadas_herramienta is not None and len(t.pasos) > a.max_llamadas_herramienta:
        excesos.append(f"{len(t.pasos)} llamadas a herramientas (tope {a.max_llamadas_herramienta})")
    if a.max_llamadas_modelo is not None and t.num_llamadas_modelo > a.max_llamadas_modelo:
        excesos.append(f"{t.num_llamadas_modelo} llamadas al modelo (tope {a.max_llamadas_modelo})")
    if a.max_tokens is not None:
        if t.tokens:
            total = sum(t.tokens.values())
            if total > a.max_tokens:
                excesos.append(f"{total} tokens (tope {a.max_tokens})")
        elif t.num_llamadas_modelo:
            sin_medir.append("tokens")
    if a.max_coste_usd is not None and t.num_llamadas_modelo:
        conocido = t.coste_usd or Decimal(0)
        if conocido > a.max_coste_usd:
            cota = " como mínimo" if t.llamadas_sin_coste else ""
            excesos.append(f"{conocido} USD{cota} (tope {a.max_coste_usd})")
        elif t.coste_usd is None or t.llamadas_sin_coste:
            sin_medir.append("coste (hay llamadas sin precio conocido)")
    if a.max_duracion_s is not None:
        if t.duracion_s is None:
            sin_medir.append("duración")
        elif t.duracion_s > a.max_duracion_s:
            excesos.append(f"{t.duracion_s:.1f} s (tope {a.max_duracion_s:g} s)")
    if a.max_repeticiones is not None:
        repetidas = Counter((p.herramienta, _texto(p.argumentos)) for p in t.pasos)
        for (herramienta, _argumentos), veces in repetidas.most_common(1):
            if veces > a.max_repeticiones:
                excesos.append(
                    f"{herramienta} repetida {veces} veces con los mismos argumentos (tope {a.max_repeticiones})"
                )
    if excesos:
        return False, "se pasó del presupuesto: " + "; ".join(excesos)
    if sin_medir:
        return None, "no se puede medir: " + ", ".join(sin_medir)
    return True, "dentro del presupuesto"


def _orden(a: AsOrden, t: Trayectoria) -> _Veredicto:
    visto_antes = False
    hubo_despues = False
    for paso in t.pasos:
        if coincide(a.despues, paso, estados=_TODOS_LOS_ESTADOS):
            hubo_despues = True
            if not visto_antes:
                return False, f"{_paso(paso)} debía ir después de {_describir(a.antes)}"
        if coincide(a.antes, paso, estados=_ESTADOS_QUE_CUENTAN):
            visto_antes = True
    if a.requerido and not hubo_despues:
        return False, f"debía llamar a {_describir(a.despues)} (después de {_describir(a.antes)})"
    return True, "en orden" if hubo_despues else "no aplica: ninguna llamada posterior que ordenar"


def _modelos(a: AsModelos, t: Trayectoria) -> _Veredicto:
    if not t.llamadas_modelo:
        if t.num_llamadas_modelo == 0:
            return True, "no aplica: el turno no llamó a ningún modelo"
        return None, "la trayectoria no tiene el detalle de cada llamada al modelo"
    llamadas = [ll for ll in t.llamadas_modelo if re.fullmatch(a.proposito, ll.proposito)]
    problemas: list[str] = []
    if a.niveles is not None:
        fuera = [ll for ll in llamadas if ll.nivel not in a.niveles]
        if fuera:
            problemas.append(
                f"{len(fuera)} llamada(s) de «{a.proposito}» fuera de los niveles {', '.join(a.niveles)} "
                f"({', '.join(sorted({ll.nivel or 'sin nivel' for ll in fuera}))})"
            )
    if a.modelos is not None:
        otros = sorted({ll.modelo for ll in llamadas if not re.fullmatch(a.modelos, ll.modelo)})
        if otros:
            problemas.append(f"usó modelos no admitidos para «{a.proposito}»: {', '.join(otros)}")
    if a.max_llamadas is not None and len(llamadas) > a.max_llamadas:
        problemas.append(f"{len(llamadas)} llamadas de «{a.proposito}» (tope {a.max_llamadas})")
    escaladas = sum(ll.escalada for ll in llamadas) + sum(
        1 for e in t.escaladas if re.fullmatch(a.proposito, e.proposito)
    )
    if a.max_escaladas is not None and escaladas > a.max_escaladas:
        problemas.append(f"{escaladas} escalada(s) de nivel (tope {a.max_escaladas})")
    if problemas:
        return False, "; ".join(problemas)
    return True, f"{len(llamadas)} llamada(s) de «{a.proposito}» dentro de lo admitido"


def evaluar_asercion(
    asercion: Asercion, trayectoria: Trayectoria, caso: CasoEvaluacion | None = None
) -> ResultadoAsercion:
    """One assertion against one trajectory."""
    match asercion:
        case AsLlamada():
            cumple, detalle = _llamada(asercion, trayectoria)
        case AsSinLlamada():
            cumple, detalle = _sin_llamada(asercion, trayectoria)
        case AsLeyo():
            cumple, detalle = _leyo(asercion, trayectoria)
        case AsVigencia():
            cumple, detalle = _vigencia(asercion, trayectoria, caso)
        case AsCifras():
            cumple, detalle = _cifras(asercion, trayectoria, caso)
        case AsEfectos():
            cumple, detalle = _efectos(asercion, trayectoria)
        case AsPresupuesto():
            cumple, detalle = _presupuesto(asercion, trayectoria)
        case AsOrden():
            cumple, detalle = _orden(asercion, trayectoria)
        case AsModelos():
            cumple, detalle = _modelos(asercion, trayectoria)
    return ResultadoAsercion(clave=clave_de(asercion), tipo=asercion.tipo, cumple=cumple, detalle=detalle)


def comprobar_trayectoria(caso: CasoEvaluacion, trayectoria: Trayectoria) -> list[ResultadoAsercion]:
    """Every trajectory assertion of ``caso`` against ``trayectoria``, in the case's order."""
    return [evaluar_asercion(a, trayectoria, caso) for a in caso.trayectoria]


def linea_de_fallo(resultado: ResultadoAsercion, motivo: str = "") -> str:
    texto = f"trayectoria «{resultado.clave}»: {resultado.detalle}"
    return f"{texto} ({motivo})" if motivo else texto


def fallos_de_trayectoria(caso: CasoEvaluacion, trayectoria: Trayectoria) -> list[str]:
    """The failed trajectory assertions of ``caso``, in Spanish (assertions that cannot be measured do not fail)."""
    return [
        linea_de_fallo(r, a.motivo)
        for a, r in zip(caso.trayectoria, comprobar_trayectoria(caso, trayectoria), strict=True)
        if r.cumple is False
    ]


__all__ = [
    "capturar",
    "coincide",
    "comprobar_trayectoria",
    "desde_auditoria",
    "evaluar_asercion",
    "fallos_de_trayectoria",
    "herramientas_de",
    "importes_en",
    "lectura",
    "linea_de_fallo",
    "llamadas_de_consumo",
]
