"""The calculation tools (``calculo_aritmetica``, ``calculo_prestamo``) as module tools and as brain tools.

``calculo_aritmetica`` is the ONE way the model combines figures: sums of several results, percentages, monthly ↔
yearly, prorations and the comparison of scenarios, as a chain of named steps (``aritmetica.py``). Every operand
must have an origin the turn vouches for (``agent/procedencia.ProcedenciaCifras``): a figure of a tool by its id
(C3) or by the fragment that holds it (F7), the user's own words, or a constant of the formula with its reason. An
operand with no origin is refused, so a sum done in the model's head cannot be laundered through the tool.

``calculo_prestamo`` runs the mortgage engine on a fixed-rate loan the user describes; its inputs are checked the same
way. Both validate their arguments with the Pydantic models of ``esquemas.py``, which also generate their schemas.

Every output figure is declared as a ``CifraHerramienta`` (concept, exact value, unit, literal): the collaboration
runtime turns them into the turn's ``Cifra`` and the figures gate attributes the answer's figures to them. The result
text lists the steps with their operands and origins (the audit trail) and the assumptions, which the answer states.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
import logging
import re
from threading import RLock
from typing import TYPE_CHECKING, Any

from asistente.nucleo.agent.procedencia import ProcedenciaCifras, SinProcedenciaError
from asistente.nucleo.agent.providers.base import ToolSpec
from asistente.nucleo.calculo.aritmetica import Paso, Valor, calcular
from asistente.nucleo.calculo.esquemas import (
    DESCRIPCION_OPERACIONES,
    UNIDADES,
    EntradaAritmetica,
    EntradaPrestamo,
    Operando,
    esquema_herramienta,
    validar,
)
from asistente.nucleo.calculo.operaciones import CalculoError, Resultado, calcular_prestamo, decimales_de, escribir
from asistente.nucleo.modulos.contrato import (
    CifraHerramienta,
    ContextoModulo,
    HerramientaModulo,
    ResultadoHerramienta,
    UnidadCifra,
)

if TYPE_CHECKING:  # pragma: no cover - agent.tools imports the modules, which import this
    from asistente.nucleo.agent.evidence import EvidenceLedger
    from asistente.nucleo.agent.tools import ToolOutcome
    from asistente.nucleo.cerebro.contrato import Cifra

logger = logging.getLogger(__name__)

ARITMETICA = "calculo_aritmetica"
PRESTAMO = "calculo_prestamo"

SPEC_ARITMETICA = ToolSpec(
    name=ARITMETICA,
    description=(
        "Calculadora auditada: la única forma de combinar cifras (sumar resultados de varias herramientas, pasar de "
        "mes a año, aplicar un porcentaje, prorratear, comparar escenarios). Recibe una cadena de pasos con nombre; "
        "un paso usa los anteriores por su nombre. Cada operando es una cifra de esta consulta por su id "
        "(«cifra»: «C3»), un paso anterior («paso») o un «valor» con su «unidad» y su «origen»: «usuario», el "
        "fragmento [F#] que lo contiene o «constante» con «motivo». Rechaza un valor sin origen y mezclar unidades "
        "(€/mes con €/año, € con %). Operaciones: " + DESCRIPCION_OPERACIONES + "."
    ),
    input_schema=esquema_herramienta(EntradaAritmetica),
)

SPEC_PRESTAMO = ToolSpec(
    name=PRESTAMO,
    description=(
        "Préstamo a TIPO FIJO (sistema francés, cuotas mensuales) con los datos que da el usuario, aunque el "
        "préstamo no esté guardado: cuota, intereses totales, cuadro de amortización y, con «amortizacion_eur», el "
        "ahorro de intereses al amortizar anticipadamente reduciendo cuota o reduciendo plazo. Las cifras de entrada "
        "deben ser del usuario o de una herramienta de esta consulta. Si el préstamo es variable o mixto, dilo: el "
        "cálculo supone el tipo fijo."
    ),
    input_schema=esquema_herramienta(EntradaPrestamo),
)


# --------------------------------------------------------------------------------------------------------------
# Execution
# --------------------------------------------------------------------------------------------------------------


def _resultado(res: Resultado) -> ResultadoHerramienta:
    lineas = [res.titulo + ":"]
    lineas += [f"- {linea.concepto}: {linea.literal}" for linea in res.lineas]
    if res.detalle:
        lineas += ["", "Cómo se ha calculado:", *[f"- {d}" for d in res.detalle]]
    if res.procedencia:
        lineas += ["", "Procedencia de los datos:", *[f"- {p}" for p in res.procedencia]]
    lineas += ["", "Supuestos (dilos en la respuesta):", *[f"- {s}" for s in res.supuestos]]
    cifras = tuple(
        CifraHerramienta(concepto=linea.concepto[:200], valor=linea.valor, unidad=linea.unidad, literal=linea.literal)
        for linea in res.lineas
    )
    principal = res.lineas[-1] if res.lineas else None
    resumen = f"{res.titulo}: {principal.concepto} {principal.literal}" if principal else res.titulo
    return ResultadoHerramienta(contenido="\n".join(lineas), resumen=resumen[:160], cifras=cifras)


def _error(mensaje: str) -> ResultadoHerramienta:
    return ResultadoHerramienta(
        contenido=f"No he podido calcular: {mensaje}", resumen="Error de cálculo", es_error=True
    )


def _rechazo(mensaje: str) -> ResultadoHerramienta:
    logger.info("calculation refused, operand without provenance: %s", mensaje)
    return _error(mensaje)


def _operando(operando: Operando, procedencia: ProcedenciaCifras | None) -> Valor | str:
    """An input operand resolved to its exact value, unit and origin (or the name of an earlier step)."""
    if operando.paso is not None:
        return operando.paso
    if operando.cifra is not None:
        cifra = procedencia.cifra(operando.cifra) if procedencia is not None else None
        if procedencia is None or cifra is None:
            raise SinProcedenciaError(f"No existe la cifra {operando.cifra} en esta consulta.")
        return Valor(
            cifra.valor, cifra.unidad, cifra.id, procedencia.origen(cifra.valor, declarado=cifra.id).describir()
        )
    assert operando.valor is not None  # the model validator guarantees exactly one form
    etiqueta = escribir(operando.valor, operando.unidad, max(2, decimales_de(operando.valor)))
    if operando.origen == "constante":
        return Valor(operando.valor, None, f"constante {etiqueta}", f"constante de la fórmula: {operando.motivo}")
    if procedencia is None:
        # Run directly by the user (API, MCP): the arguments are theirs.
        return Valor(operando.valor, operando.unidad, etiqueta, "dato de quien pide el cálculo")
    origen = procedencia.origen(operando.valor, unidad=operando.unidad, declarado=operando.origen)
    unidad = operando.unidad if operando.unidad is not None else _unidad(origen.unidad)
    return Valor(operando.valor, unidad, origen.cifra_id or etiqueta, origen.describir())


def _unidad(unidad: str | None) -> UnidadCifra | None:
    """A unit read from an origin, if it is one the calculator knows."""
    return next((u for u in UNIDADES if u == unidad), None)


def ejecutar_aritmetica(
    argumentos: Mapping[str, Any],
    contexto: ContextoModulo | None = None,
    *,
    procedencia: ProcedenciaCifras | None = None,
) -> ResultadoHerramienta:
    """``calculo_aritmetica``: validate, resolve every operand to its origin, compute the chain."""
    procedencia = procedencia or (contexto.procedencia if contexto is not None else None)
    try:
        entrada = validar(EntradaAritmetica, argumentos)
        pasos = [
            Paso(
                nombre=p.nombre,
                concepto=p.concepto,
                operacion=p.operacion,
                operandos=tuple(_operando(o, procedencia) for o in p.operandos),
                decimales=p.decimales,
            )
            for p in entrada.pasos
        ]
        res = calcular(pasos)
    except SinProcedenciaError as exc:
        return _rechazo(str(exc))
    except CalculoError as exc:
        return _error(str(exc))
    except ArithmeticError as exc:
        return _error(f"operación no válida ({type(exc).__name__}).")
    return _resultado(res)


def ejecutar_prestamo(
    argumentos: Mapping[str, Any],
    contexto: ContextoModulo | None = None,
    *,
    procedencia: ProcedenciaCifras | None = None,
) -> ResultadoHerramienta:
    """``calculo_prestamo``: validate, check that capital, rate, term and repayment have an origin, compute."""
    procedencia = procedencia or (contexto.procedencia if contexto is not None else None)
    try:
        entrada = validar(EntradaPrestamo, argumentos)
        origenes: list[str] = []
        if procedencia is not None:
            plazo = entrada.plazo_anos if entrada.plazo_anos is not None else entrada.plazo_meses
            for nombre, valor, unidad in (
                ("capital", entrada.capital_eur, "EUR"),
                ("tipo de interés", entrada.tipo_anual_pct, "%"),
                ("plazo", plazo, None),
                ("amortización", entrada.amortizacion_eur, "EUR"),
            ):
                if valor is not None:
                    origen = procedencia.origen(valor, unidad=unidad)
                    etiqueta = f"{nombre} ({origen.cifra_id})" if origen.cifra_id else nombre
                    origenes.append(f"{etiqueta}: {origen.describir()}")
        res = calcular_prestamo(
            entrada.capital_eur,
            entrada.tipo_anual_pct,
            entrada.meses,
            amortizacion=entrada.amortizacion_eur,
            tras_cuota=entrada.tras_cuota,
            filas_cuadro=entrada.filas_cuadro,
            hoy=contexto.hoy if contexto is not None else None,
        )
        res.procedencia = origenes
    except SinProcedenciaError as exc:
        return _rechazo(str(exc))
    except CalculoError as exc:
        return _error(str(exc))
    except (ValueError, ArithmeticError) as exc:
        return _error(f"datos no válidos ({exc}).")
    return _resultado(res)


# --------------------------------------------------------------------------------------------------------------
# As module tools
# --------------------------------------------------------------------------------------------------------------


def herramientas_de_modulo(clave: str, *, prestamo: bool = False) -> tuple[HerramientaModulo, ...]:
    """The tools for module ``clave``, named ``<clave>_calculo_aritmetica`` (and ``<clave>_calculo_prestamo``): the
    registry requires a module's tools to carry its prefix."""
    herramientas = [
        HerramientaModulo(replace(SPEC_ARITMETICA, name=f"{clave}_{ARITMETICA}"), ejecutar_aritmetica, "lectura")
    ]
    if prestamo:
        herramientas.append(
            HerramientaModulo(replace(SPEC_PRESTAMO, name=f"{clave}_{PRESTAMO}"), ejecutar_prestamo, "lectura")
        )
    return tuple(herramientas)


# --------------------------------------------------------------------------------------------------------------
# As brain tools
# --------------------------------------------------------------------------------------------------------------


@dataclass
class CalculadoraCerebro:
    """The two tools for the brain: each result is a CALCULADORA ledger fragment, and its declared figures are kept
    by fragment id so the turn takes them exactly (:meth:`cifras_de`) instead of re-reading them from the text."""

    ledger: EvidenceLedger
    procedencia: ProcedenciaCifras
    _declaradas: dict[str, list[Cifra]] = field(default_factory=dict)
    _lock: RLock = field(default_factory=RLock)

    def herramientas(self) -> list[tuple[ToolSpec, Callable[[dict[str, Any]], ToolOutcome]]]:
        return [
            (SPEC_ARITMETICA, self._envolver(ARITMETICA, ejecutar_aritmetica)),
            (SPEC_PRESTAMO, self._envolver(PRESTAMO, ejecutar_prestamo)),
        ]

    def cifras_de(self, contenido: str) -> list[Cifra] | None:
        """The figures declared by the result whose content starts with ``[F#]``; None if it is not one of ours."""
        m = re.match(r"\s*\[(F\d+)\]", contenido or "")
        with self._lock:
            return list(self._declaradas[m.group(1)]) if m and m.group(1) in self._declaradas else None

    def _envolver(
        self, nombre: str, funcion: Callable[..., ResultadoHerramienta]
    ) -> Callable[[dict[str, Any]], ToolOutcome]:
        from asistente.nucleo.agent.tools import ToolOutcome
        from asistente.nucleo.cerebro.colaboracion.modulos import cifra_de_herramienta
        from asistente.nucleo.cerebro.contrato import CLAVE_CEREBRO

        def ejecutar(argumentos: dict[str, Any]) -> ToolOutcome:
            resultado = funcion(argumentos, procedencia=self.procedencia)
            if resultado.es_error:
                return ToolOutcome(content=resultado.contenido, summary=resultado.resumen, is_error=True)
            fragmento = self.ledger.register(
                text=resultado.contenido,
                metadata={
                    "title": f"Calculadora · {nombre}",
                    "source": f"calculo://{nombre}",
                    "source_authority": "CALCULADORA",
                    "section": "Cálculo auditado",
                },
            )
            fid = fragmento.fragment_id
            cifras = [
                c
                for n, d in enumerate(resultado.cifras, start=1)
                if (
                    c := cifra_de_herramienta(
                        d, especialista=CLAVE_CEREBRO, fragment_id=fid, herramienta=nombre, numero=n
                    )
                )
                is not None
            ]
            with self._lock:
                self._declaradas[fid] = cifras
            return ToolOutcome(content=f"[{fid}] {resultado.contenido}", summary=f"{resultado.resumen}: {fid}"[:160])

        return ejecutar


__all__ = [
    "ARITMETICA",
    "PRESTAMO",
    "SPEC_ARITMETICA",
    "SPEC_PRESTAMO",
    "CalculadoraCerebro",
    "ejecutar_aritmetica",
    "ejecutar_prestamo",
    "herramientas_de_modulo",
]
