"""Audited arithmetic: a short chain of named steps over figures whose origin is known.

Why a chain and not a formula: every step is one operation with a fixed meaning and a fixed unit rule, so the
result can be read back as an audit trail («total = C3 (1.500,00 €/año) + C5 (850,00 €/año) = 2.350,00 €/año»)
and nothing is ever evaluated (no ``eval``, no expression parser). A later step uses an earlier one by its name.

Units are checked, not assumed. Money carries its period (``EUR``, ``EUR/mes``, ``EUR/año``) and a sum never mixes
periods: «50 €/mes + 600 €/año» is refused until one side is converted with ``anualizar`` or ``mensualizar``. A
percentage is a unit of its own («21 %» is not 21 euros), and a factor without unit (``None``) only scales.

Rounding: each step is computed exactly in ``Decimal`` and rounded half-up to its ``decimales`` (2 by default); a
later step uses the ROUNDED value, which is the one the user sees, so the trail always adds up on paper.

The operands arrive already resolved to an exact value, a unit and an origin (:class:`Valor`); checking that the
origin is real is the tool layer's job (``herramientas.py`` with ``agent/procedencia.ProcedenciaCifras``).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Literal

from asistente.nucleo.calculo.operaciones import CalculoError, Resultado, decimales_de, escribir
from asistente.nucleo.modulos.contrato import UnidadCifra

Operacion = Literal[
    "sumar",
    "restar",
    "multiplicar",
    "dividir",
    "porcentaje",
    "variacion_porcentual",
    "anualizar",
    "mensualizar",
    "prorratear",
    "minimo",
    "maximo",
]

# What each operation does, with its arity: the tool description is built from this table.
OPERACIONES: dict[Operacion, tuple[str, int, int | None]] = {
    "sumar": ("suma de todos los operandos (misma unidad)", 2, None),
    "restar": ("el primero menos el segundo (misma unidad)", 2, 2),
    "multiplicar": ("producto; como mucho un operando con unidad, los demás son factores sin unidad", 2, None),
    "dividir": (
        "el primero entre el segundo; entre un factor sin unidad conserva la unidad, entre la misma unidad da "
        "un cociente sin unidad",
        2,
        2,
    ),
    "porcentaje": ("el porcentaje (2.º operando, en %) del importe (1.º)", 2, 2),
    "variacion_porcentual": ("cambio en % del 1.º al 2.º: (2.º − 1.º) ÷ |1.º| × 100", 2, 2),
    "anualizar": ("de €/mes a €/año (× 12)", 1, 1),
    "mensualizar": ("de €/año a €/mes (÷ 12)", 1, 1),
    "prorratear": ("importe (1.º) × parte (2.º) ÷ total (3.º); parte y total en la misma unidad (días, meses…)", 3, 3),
    "minimo": ("el menor de los operandos (misma unidad): para comparar escenarios", 2, None),
    "maximo": ("el mayor de los operandos (misma unidad): para comparar escenarios", 2, None),
}

MAX_PASOS = 12
MAX_OPERANDOS = 20
_PRECISION = 34  # digits of the Decimal context: far beyond any household amount, so only the final rounding counts
_PERIODO: dict[str, str] = {"EUR/mes": "al mes", "EUR/año": "al año"}


@dataclass(frozen=True)
class Valor:
    """One resolved operand: its exact value, its unit (None = a factor without unit) and how the trail names it."""

    valor: Decimal
    unidad: UnidadCifra | None
    etiqueta: str  # «C3», «dato del usuario», «paso subtotal», «constante»
    origen: str  # «C3 · hipoteca_simular (hipoteca), F7», «dato del usuario»…


@dataclass(frozen=True)
class Paso:
    nombre: str
    concepto: str
    operacion: Operacion
    operandos: tuple[Valor | str, ...]  # a str is the name of an earlier step
    decimales: int = 2


def _texto(valor: Valor) -> str:
    escrito = escribir(valor.valor, valor.unidad, max(2, decimales_de(valor.valor)))
    return escrito if valor.etiqueta == escrito else f"{valor.etiqueta} ({escrito})"


def _misma_unidad(operacion: str, valores: Sequence[Valor]) -> UnidadCifra | None:
    unidades = {v.unidad for v in valores}
    if len(unidades) > 1:
        detalle = ", ".join(f"{v.etiqueta}: {v.unidad or 'sin unidad'}" for v in valores)
        pista = ""
        if unidades <= {"EUR/mes", "EUR/año"}:
            pista = " Convierte antes uno de ellos con «anualizar» o «mensualizar»."
        raise CalculoError(f"«{operacion}» necesita operandos de la misma unidad ({detalle}).{pista}")
    return next(iter(unidades))


def _aplicar(operacion: Operacion, valores: Sequence[Valor]) -> tuple[Decimal, UnidadCifra | None, str]:
    """(exact value, unit, formula) of one operation; :class:`CalculoError` when the units or values do not fit."""
    nombres = [_texto(v) for v in valores]
    if operacion == "sumar":
        unidad = _misma_unidad(operacion, valores)
        return sum((v.valor for v in valores), Decimal(0)), unidad, " + ".join(nombres)
    if operacion == "restar":
        unidad = _misma_unidad(operacion, valores)
        return valores[0].valor - valores[1].valor, unidad, f"{nombres[0]} − {nombres[1]}"
    if operacion == "multiplicar":
        con_unidad = [v for v in valores if v.unidad not in (None, "unidades")]
        if len(con_unidad) > 1:
            raise CalculoError(
                "«multiplicar» admite como mucho un operando con unidad (los demás deben ser factores sin unidad)."
            )
        producto = Decimal(1)
        for v in valores:
            producto *= v.valor
        unidad = con_unidad[0].unidad if con_unidad else None
        return producto, unidad, " × ".join(nombres)
    if operacion == "dividir":
        dividendo, divisor = valores
        if divisor.valor == 0:
            raise CalculoError(f"División entre cero ({divisor.etiqueta} vale 0).")
        if divisor.unidad in (None, "unidades"):
            unidad = dividendo.unidad
        elif divisor.unidad == dividendo.unidad:
            unidad = None
        else:
            raise CalculoError(
                f"No se puede dividir {dividendo.unidad or 'un factor'} entre {divisor.unidad}: usa la misma unidad "
                "o un factor sin unidad."
            )
        return dividendo.valor / divisor.valor, unidad, f"{nombres[0]} ÷ {nombres[1]}"
    if operacion == "porcentaje":
        base, pct = valores
        if pct.unidad != "%":
            raise CalculoError(f"El segundo operando de «porcentaje» debe estar en % ({pct.etiqueta} no lo está).")
        if base.unidad == "%":
            raise CalculoError("El primer operando de «porcentaje» es el importe, no un porcentaje.")
        return base.valor * pct.valor / 100, base.unidad, f"{nombres[1]} de {nombres[0]}"
    if operacion == "variacion_porcentual":
        inicial, final = valores
        _misma_unidad(operacion, valores)
        if inicial.valor == 0:
            raise CalculoError(f"El valor inicial ({inicial.etiqueta}) es 0: no hay variación porcentual.")
        cambio = (final.valor - inicial.valor) / abs(inicial.valor) * 100
        return cambio, "%", f"({nombres[1]} − {nombres[0]}) ÷ |{inicial.etiqueta}| × 100"
    if operacion in ("anualizar", "mensualizar"):
        (v,) = valores
        origen, destino = ("EUR/mes", "EUR/año") if operacion == "anualizar" else ("EUR/año", "EUR/mes")
        if v.unidad != origen:
            raise CalculoError(
                f"«{operacion}» convierte {origen} en {destino}; {v.etiqueta} está en {v.unidad or 'sin unidad'}."
            )
        if operacion == "anualizar":
            return v.valor * 12, destino, f"{nombres[0]} × 12"
        return v.valor / 12, destino, f"{nombres[0]} ÷ 12"
    if operacion == "prorratear":
        importe, parte, total = valores
        _misma_unidad("prorratear (parte y total)", (parte, total))
        if total.valor == 0:
            raise CalculoError(f"El total del prorrateo ({total.etiqueta}) es 0.")
        if parte.valor < 0 or parte.valor > total.valor:
            raise CalculoError("En un prorrateo la parte debe estar entre 0 y el total.")
        return importe.valor * parte.valor / total.valor, importe.unidad, f"{nombres[0]} × {nombres[1]} ÷ {nombres[2]}"
    # minimo / maximo
    unidad = _misma_unidad(operacion, valores)
    elegido = (min if operacion == "minimo" else max)(valores, key=lambda v: v.valor)
    return (
        elegido.valor,
        unidad,
        f"{'mín' if operacion == 'minimo' else 'máx'}({', '.join(nombres)}) = {elegido.etiqueta}",
    )


def calcular(pasos: Sequence[Paso], *, titulo: str = "Cálculo auditado") -> Resultado:
    """Run the chain. Every step adds one figure (its concept, rounded value and unit) and one trail line."""
    if not pasos:
        raise CalculoError("Indica al menos un paso.")
    if len(pasos) > MAX_PASOS:
        raise CalculoError(f"Como mucho {MAX_PASOS} pasos por cálculo.")
    res = Resultado(titulo=titulo)
    hechos: dict[str, Valor] = {}
    origenes: dict[str, str] = {}
    with localcontext() as ctx:
        ctx.prec = _PRECISION
        for paso in pasos:
            if paso.nombre in hechos:
                raise CalculoError(f"El nombre de paso «{paso.nombre}» está repetido.")
            if paso.operacion not in OPERACIONES:
                raise CalculoError(f"Operación «{paso.operacion}» desconocida. Válidas: {', '.join(OPERACIONES)}.")
            _descripcion, minimo, maximo = OPERACIONES[paso.operacion]
            if len(paso.operandos) < minimo or (maximo is not None and len(paso.operandos) > maximo):
                cuantos = (
                    str(minimo)
                    if maximo == minimo
                    else f"al menos {minimo}"
                    if maximo is None
                    else f"{minimo}-{maximo}"
                )
                raise CalculoError(f"«{paso.operacion}» necesita {cuantos} operandos (paso «{paso.nombre}»).")
            valores: list[Valor] = []
            for operando in paso.operandos:
                if isinstance(operando, str):
                    if operando not in hechos:
                        raise CalculoError(
                            f"El paso «{paso.nombre}» usa «{operando}», que no es un paso anterior de este cálculo."
                        )
                    valores.append(hechos[operando])
                else:
                    valores.append(operando)
                    origenes.setdefault(operando.etiqueta, operando.origen)
            exacto, unidad, formula = _aplicar(paso.operacion, valores)
            linea = res.anadir(paso.concepto, exacto, unidad, paso.decimales)
            hechos[paso.nombre] = Valor(linea.valor, unidad, f"«{paso.nombre}»", "paso anterior")
            res.detalle.append(f"{paso.nombre} = {formula} = {linea.literal}")
    res.supuestos.append(
        "Cada paso se calcula de forma exacta y se redondea a sus decimales (mitad hacia arriba); los pasos siguientes "
        "usan el valor redondeado."
    )
    if any(p.operacion in ("anualizar", "mensualizar") for p in pasos):
        res.supuestos.append("Mensual ↔ anual con el factor 12 (prorrateo lineal: sin pagas extra ni meses distintos).")
    res.procedencia = [f"{etiqueta}: {origen}" for etiqueta, origen in origenes.items()]
    return res


def periodo(unidad: str | None) -> str:
    """«al mes» / «al año» / «» for a money unit (for concepts built by callers)."""
    return _PERIODO.get(unidad or "", "")


__all__ = ["MAX_OPERANDOS", "MAX_PASOS", "OPERACIONES", "Operacion", "Paso", "Valor", "calcular", "periodo"]
