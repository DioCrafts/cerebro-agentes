"""Typed inputs of the calculation tools: one Pydantic model per tool is both the validator and the JSON schema.

The schema the model receives is generated from the same model that validates its arguments
(:func:`esquema_herramienta`), so the two never drift: every object is closed (``additionalProperties: false``), every
amount is a ``Decimal`` (a JSON number or a Spanish string, «13,99» or «180.000», never read through a float) and
every figure says its unit. :func:`validar` turns a validation error into one Spanish sentence for the model.
"""

from __future__ import annotations

from collections.abc import Mapping
import copy
from decimal import Decimal
from typing import Annotated, Any, get_args

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError, WithJsonSchema, model_validator

from asistente.nucleo.calculo.aritmetica import MAX_OPERANDOS, MAX_PASOS, OPERACIONES, Operacion
from asistente.nucleo.calculo.operaciones import MAX_PLAZO_MESES, CalculoError, leer_decimal
from asistente.nucleo.modulos.contrato import UnidadCifra

UNIDADES: tuple[UnidadCifra, ...] = get_args(UnidadCifra)


def _decimal(valor: Any) -> Decimal:
    return leer_decimal(valor, "valor")


Numero = Annotated[
    Decimal,
    BeforeValidator(_decimal),
    WithJsonSchema({"type": ["number", "string"], "description": "Número: 13.99, «13,99» o «180.000»."}),
]


class _Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# --------------------------------------------------------------------------------------------------------------
# calculo_aritmetica
# --------------------------------------------------------------------------------------------------------------

_NOMBRE = r"^[a-z][a-z0-9_]{0,39}$"


class Operando(_Entrada):
    """One operand: a figure of the turn by id, an earlier step, or a value with its unit and its origin."""

    cifra: str | None = Field(
        default=None,
        pattern=r"^C\d{1,4}$",
        description="Id de una cifra de esta consulta (C3), tal como aparece en la tabla de cifras.",
    )
    paso: str | None = Field(default=None, pattern=_NOMBRE, description="Nombre de un paso anterior de esta llamada.")
    valor: Numero | None = None
    unidad: UnidadCifra | None = Field(
        default=None,
        description="Unidad del valor: EUR, EUR/mes, EUR/año, %, kWh, kW, dias, meses, años, unidades. Omítela solo "
        "para un factor sin unidad.",
    )
    origen: str | None = Field(
        default=None,
        pattern=r"^(usuario|F\d{1,5}|constante)$",
        description="De dónde sale el valor: «usuario» (lo escribió él), el fragmento [F#] cuyo texto o resultado lo "
        "contiene, o «constante» (un factor sin unidad de la fórmula, con «motivo»).",
    )
    motivo: str | None = Field(default=None, max_length=160, description="Por qué se usa la constante.")

    @model_validator(mode="after")
    def _una_forma(self) -> Operando:
        formas = [f for f in ("cifra", "paso", "valor") if getattr(self, f) is not None]
        if len(formas) != 1:
            raise ValueError("cada operando es exactamente uno de: «cifra», «paso» o «valor»")
        if self.valor is None and (self.unidad or self.origen or self.motivo):
            raise ValueError("«unidad», «origen» y «motivo» solo acompañan a «valor»")
        if self.origen == "constante":
            if self.unidad not in (None, "unidades"):
                raise ValueError("una constante no lleva unidad: es un factor de la fórmula")
            if not (self.motivo or "").strip():
                raise ValueError("una constante necesita «motivo»")
        return self


class PasoEntrada(_Entrada):
    nombre: str = Field(pattern=_NOMBRE, description="Nombre corto del resultado (total, ahorro_anual…).")
    concepto: str = Field(
        min_length=1, max_length=120, description="Qué es el resultado, para la respuesta («gasto total al año»)."
    )
    operacion: Operacion
    operandos: list[Operando] = Field(min_length=1, max_length=MAX_OPERANDOS)
    decimales: int = Field(default=2, ge=0, le=6, description="Decimales del resultado (por defecto 2).")


class EntradaAritmetica(_Entrada):
    pasos: list[PasoEntrada] = Field(min_length=1, max_length=MAX_PASOS)

    @model_validator(mode="after")
    def _pasos_coherentes(self) -> EntradaAritmetica:
        vistos: set[str] = set()
        for paso in self.pasos:
            if paso.nombre in vistos:
                raise ValueError(f"el nombre de paso «{paso.nombre}» está repetido")
            for operando in paso.operandos:
                if operando.paso is not None and operando.paso not in vistos:
                    raise ValueError(f"el paso «{paso.nombre}» usa «{operando.paso}», que no es un paso anterior")
            vistos.add(paso.nombre)
        return self


# --------------------------------------------------------------------------------------------------------------
# calculo_prestamo
# --------------------------------------------------------------------------------------------------------------


class EntradaPrestamo(_Entrada):
    capital_eur: Numero = Field(description="Capital pendiente (o prestado), en euros.")
    tipo_anual_pct: Numero = Field(description="Tipo nominal anual en %: 3,2 es el 3,2 %.")
    plazo_meses: int | None = Field(default=None, ge=1, le=MAX_PLAZO_MESES, description="Plazo en meses.")
    plazo_anos: int | None = Field(default=None, ge=1, le=MAX_PLAZO_MESES // 12, description="Plazo en años.")
    amortizacion_eur: Numero | None = Field(
        default=None, description="Importe en euros a amortizar anticipadamente (opcional)."
    )
    tras_cuota: int = Field(default=0, ge=0, description="Tras qué cuota se amortiza (0 = ahora, antes de la primera).")
    filas_cuadro: int = Field(
        default=0,
        ge=0,
        le=12,
        description="Cuántas primeras cuotas del cuadro mostrar (0 = ninguna; con más de 0 añade el resumen de los "
        "primeros años).",
    )

    @model_validator(mode="after")
    def _plazo(self) -> EntradaPrestamo:
        if self.plazo_meses is None and self.plazo_anos is None:
            raise ValueError("indica el plazo (plazo_meses o plazo_anos)")
        if self.plazo_meses is not None and self.plazo_anos is not None and self.plazo_meses != self.plazo_anos * 12:
            raise ValueError("plazo_meses y plazo_anos no coinciden: indica solo uno")
        return self

    @property
    def meses(self) -> int:
        return self.plazo_meses if self.plazo_meses is not None else (self.plazo_anos or 0) * 12


# --------------------------------------------------------------------------------------------------------------
# Schema and validation
# --------------------------------------------------------------------------------------------------------------

_QUITAR = ("title", "default")


def _limpiar(nodo: Any, definiciones: Mapping[str, Any]) -> Any:
    if isinstance(nodo, list):
        return [_limpiar(n, definiciones) for n in nodo]
    if not isinstance(nodo, dict):
        return nodo
    if "$ref" in nodo:
        destino = definiciones[nodo["$ref"].rsplit("/", 1)[-1]]
        return _limpiar({**copy.deepcopy(destino), **{k: v for k, v in nodo.items() if k != "$ref"}}, definiciones)
    limpio = {k: _limpiar(v, definiciones) for k, v in nodo.items() if k not in _QUITAR and k != "$defs"}
    # «X | None» comes out as anyOf [X, null]: an optional field is simply not required, so keep X alone.
    variantes = limpio.get("anyOf")
    if isinstance(variantes, list) and {"type": "null"} in variantes:
        resto = [v for v in variantes if v != {"type": "null"}]
        if len(resto) == 1:
            limpio.pop("anyOf")
            limpio = {**resto[0], **limpio}
    if limpio.get("type") == "object":
        limpio["additionalProperties"] = False
    return limpio


def cerrar_esquema(esquema: Mapping[str, Any]) -> dict[str, Any]:
    """A copy of a hand-written JSON schema with every object closed (``additionalProperties: false``)."""
    return _limpiar(copy.deepcopy(dict(esquema)), {})


def esquema_herramienta(modelo: type[BaseModel]) -> dict[str, Any]:
    """The tool's ``input_schema``: the model's JSON schema with every reference inlined and every object closed."""
    bruto = modelo.model_json_schema()
    return _limpiar(bruto, bruto.get("$defs", {}))


def validar[M: BaseModel](modelo: type[M], argumentos: Mapping[str, Any] | None) -> M:
    """``argumentos`` as ``modelo``, or :class:`CalculoError` with the first problem in one Spanish sentence."""
    try:
        return modelo.model_validate(dict(argumentos or {}))
    except ValidationError as exc:
        error = exc.errors()[0]
        donde = ".".join(str(p) for p in error.get("loc", ())) or "argumentos"
        causa = error.get("ctx", {}).get("error")
        mensaje = str(causa) if isinstance(causa, CalculoError | ValueError) else error.get("msg", "no válido")
        raise CalculoError(f"Argumento «{donde}»: {mensaje.removeprefix('Value error, ')}.") from exc


DESCRIPCION_OPERACIONES = "; ".join(f"{nombre}: {texto}" for nombre, (texto, _a, _b) in OPERACIONES.items())

__all__ = [
    "DESCRIPCION_OPERACIONES",
    "UNIDADES",
    "cerrar_esquema",
    "EntradaAritmetica",
    "EntradaPrestamo",
    "Operando",
    "PasoEntrada",
    "esquema_herramienta",
    "validar",
]
