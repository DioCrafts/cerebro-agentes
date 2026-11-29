"""Tax-domain fact vocabulary (`FISCAL_FACT_TYPES`) and `HechoModulo` declarations (`HECHOS_FISCALES`).

Owned strictly by `asistente.ambitos.fiscal`: the central brain and core fact extractor no longer embed
IRPF/autónomos fact tables. Only cross-domain household demographics (`DATOS_COMPARTIDOS_HOGAR`) remain
shared across modules.
"""

from __future__ import annotations

import json

from asistente.ambitos.fiscal.calculo.optimizador import detalle_a_texto
from asistente.ambitos.fiscal.profile import ACTIVIDAD_FACT_TYPES, DETALLE_FACT_TYPES, PROFILE_FACT_TYPES
from asistente.nucleo.decision.schemas import FactValueType
from asistente.nucleo.modulos.contrato import HechoModulo, TipoHecho

# Cross-domain household/personal facts shared across multiple modules (ayudas, hipoteca, luz, inmobiliario, fiscal).
DATOS_COMPARTIDOS_HOGAR: frozenset[str] = frozenset(
    {
        "comunidad_autonoma",
        "estado_civil",
        "edad",
        "grado_discapacidad",
        "necesita_asistencia",
        "num_descendientes",
        "num_descendientes_menores_3",
        "miembros_unidad_familiar",
    }
)

_BASE_TRIBUTARIOS: dict[str, FactValueType] = {
    "residencia_fiscal": FactValueType.STRING,
    "periodo_fiscal": FactValueType.STRING,
    "tipo_renta": FactValueType.STRING,
    "menciona_ingresos": FactValueType.BOOLEAN,
    "importe_renta_aproximado": FactValueType.NUMBER,
    "categoria_contribuyente": FactValueType.STRING,
    "regimen_tributario": FactValueType.STRING,
    "volumen_facturacion": FactValueType.NUMBER,
    "actividad_economica": FactValueType.STRING,
    "plantilla": FactValueType.NUMBER,
    "alta_actividad_economica": FactValueType.BOOLEAN,
    "fecha_inicio_actividad": FactValueType.STRING,
    "regimen_cotizacion": FactValueType.STRING,
    "periodicidad_iva": FactValueType.STRING,
    "tema_tributario": FactValueType.STRING,
}

FISCAL_FACT_TYPES: dict[str, FactValueType] = {
    **_BASE_TRIBUTARIOS,
    **{name: FactValueType(kind) for name, kind in PROFILE_FACT_TYPES.items()},
    **{name: FactValueType(kind) for name, kind in ACTIVIDAD_FACT_TYPES.items()},
    **{name: FactValueType(kind) for name, kind in DETALLE_FACT_TYPES.items()},
}


def _etiqueta_legible(nombre: str) -> str:
    return nombre.replace("_", " ").capitalize()


def _construir_hecho_fiscal(nombre: str, fv: FactValueType) -> HechoModulo:
    if nombre in DETALLE_FACT_TYPES:
        return HechoModulo(
            nombre=nombre,
            tipo="json",
            etiqueta=_etiqueta_legible(nombre),
            descripcion=f"Detalle estructurado fiscal ({nombre}).",
            # The module stores the validator's result as canonical JSON text (``texto_json``): hand it the parsed
            # value, not the text, or the fact ends up as a JSON string inside a JSON string.
            validar=lambda valor, n=nombre: json.loads(detalle_a_texto(n, valor)),
        )
    mapa_tipo: dict[FactValueType, TipoHecho] = {
        FactValueType.STRING: "string",
        FactValueType.NUMBER: "number",
        FactValueType.BOOLEAN: "boolean",
    }
    return HechoModulo(
        nombre=nombre,
        tipo=mapa_tipo.get(fv, "string"),
        etiqueta=_etiqueta_legible(nombre),
        descripcion=f"Dato fiscal del ámbito de impuestos ({nombre}).",
    )


HECHOS_FISCALES: tuple[HechoModulo, ...] = tuple(
    _construir_hecho_fiscal(nombre, fv)
    for nombre, fv in FISCAL_FACT_TYPES.items()
    if nombre not in DATOS_COMPARTIDOS_HOGAR
)

__all__ = ["DATOS_COMPARTIDOS_HOGAR", "FISCAL_FACT_TYPES", "HECHOS_FISCALES"]
