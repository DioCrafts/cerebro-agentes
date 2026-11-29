"""Chat front (``Modulo``) for the AST-confined Python calculation sandbox capability."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal, InvalidOperation
import json
from typing import Any, get_args

from asistente.capacidades.sandbox_codigo.capacidad import CLAVE, ejecutar_python_aislado
from asistente.nucleo.agent.providers.base import ToolSpec
from asistente.nucleo.modulos.contrato import (
    AvisoModulo,
    CifraHerramienta,
    ContextoModulo,
    FuenteModulo,
    HechoModulo,
    HerramientaModulo,
    ResultadoHerramienta,
    UnidadCifra,
)
from asistente.nucleo.modulos.ganchos import Declaracion, Ganchos, GanchosAgente

_UNIDADES_VALIDAS: frozenset[str] = frozenset(get_args(UnidadCifra))


def _a_decimal(valor: Any) -> Decimal | None:
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, Decimal):
        return valor
    if isinstance(valor, int):
        return Decimal(valor)
    if isinstance(valor, float):
        try:
            return Decimal(str(round(valor, 6)))
        except InvalidOperation:
            return None
    if isinstance(valor, str):
        limpio = valor.strip().replace(",", ".")
        try:
            return Decimal(limpio)
        except InvalidOperation:
            return None
    return None


def _extraer_cifras_resultado(
    valor: Any,
    unidad_defecto: UnidadCifra | None = None,
    prefijo: str = "resultado",
) -> list[CifraHerramienta]:
    cifras: list[CifraHerramienta] = []
    dec = _a_decimal(valor)
    if dec is not None:
        cifras.append(
            CifraHerramienta(
                concepto=prefijo[:200],
                valor=dec,
                unidad=unidad_defecto,
                literal=str(dec),
            )
        )
        return cifras
    if isinstance(valor, Mapping):
        for k, v in list(valor.items())[:40]:
            sub_u: UnidadCifra | None = unidad_defecto
            if isinstance(v, Mapping) and "valor" in v:
                cand_u = str(v.get("unidad") or "").strip()
                if cand_u in _UNIDADES_VALIDAS:
                    sub_u = cand_u  # type: ignore[assignment]
                d_sub = _a_decimal(v.get("valor"))
                if d_sub is not None:
                    cifras.append(
                        CifraHerramienta(
                            concepto=str(k)[:200],
                            valor=d_sub,
                            unidad=sub_u,
                            literal=str(d_sub),
                        )
                    )
                    continue
            cifras.extend(_extraer_cifras_resultado(v, sub_u, prefijo=str(k)))
    elif isinstance(valor, (list, tuple)):
        for idx, item in enumerate(valor[:25], start=1):
            cifras.extend(_extraer_cifras_resultado(item, unidad_defecto, prefijo=f"{prefijo}_{idx}"))
    return cifras[:50]


def ejecutar_herramienta_sandbox(argumentos: Mapping[str, Any]) -> ResultadoHerramienta:
    codigo = str(argumentos.get("codigo") or "").strip()
    if not codigo:
        return ResultadoHerramienta(
            contenido="Falta el parámetro obligatorio 'codigo' con el bloque Python que asigne 'resultado'.",
            resumen="código Python vacío",
            es_error=True,
        )
    entradas_raw = argumentos.get("entradas")
    entradas = dict(entradas_raw) if isinstance(entradas_raw, Mapping) else {}
    try:
        timeout_s = float(argumentos.get("timeout_s", 3.0))
    except (TypeError, ValueError):
        timeout_s = 3.0
    unidad_str = str(argumentos.get("unidad") or "").strip()
    unidad: UnidadCifra | None = unidad_str if unidad_str in _UNIDADES_VALIDAS else None  # type: ignore[assignment]

    res = ejecutar_python_aislado(codigo, entradas=entradas, timeout_s=timeout_s)
    if not res.ok:
        return ResultadoHerramienta(
            contenido=f"El sandbox Python rechazó o falló la ejecución: {res.error}",
            resumen=f"error en sandbox: {res.error[:80]}",
            es_error=True,
        )
    cifras_lista: list[CifraHerramienta] = []
    for item in res.cifras:
        dec = _a_decimal(item.get("valor"))
        if dec is None:
            continue
        cand_u = str(item.get("unidad") or "").strip()
        u_item: UnidadCifra | None = (
            cand_u if cand_u in _UNIDADES_VALIDAS else unidad  # type: ignore[assignment]
        )
        cifras_lista.append(
            CifraHerramienta(
                concepto=str(item.get("concepto") or "cálculo")[:200],
                valor=dec,
                unidad=u_item,
                literal=str(dec),
            )
        )
    if not cifras_lista:
        cifras_lista.extend(_extraer_cifras_resultado(res.resultado, unidad_defecto=unidad))
    cifras = tuple(cifras_lista[:50])
    serializado = json.dumps(res.resultado, ensure_ascii=False, default=str)
    lineas = [f"Resultado exacto del sandbox Python: {serializado}"]
    if cifras:
        lineas.append(
            "Cifras verificadas: "
            + "; ".join(f"{c.concepto}={c.valor}{(' ' + c.unidad) if c.unidad else ''}" for c in cifras[:20])
        )
    contenido = "\n".join(lineas)
    return ResultadoHerramienta(
        contenido=contenido,
        resumen=f"sandbox Python ok: {serializado[:100]}",
        cifras=cifras,
    )


SPEC_SANDBOX_PYTHON = ToolSpec(
    name="sandbox_codigo_ejecutar_python",
    description=(
        "Ejecuta Python analítico determinista en un entorno aislado a nivel de kernel (`bwrap --unshare-all`, sin red "
        "ni acceso al `$HOME` del host). Soporta DuckDB, Polars, SciPy, NumPy, Pandas, `consultar_sql_memoria(sql, tablas)`, "
        "csv, decimal, statistics y math. El código lee `entradas` y DEBE asignar el resultado final a `resultado`."
    ),
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "codigo": {
                "type": "string",
                "description": "Código Python analítico que asigna la salida a la variable `resultado`.",
            },
            "entradas": {
                "type": "object",
                "description": "Diccionario opcional de tablas o parámetros de entrada accesible como `entradas`.",
            },
            "unidad": {
                "type": "string",
                "description": "Unidad canónica opcional de las cifras resultantes (ej. EUR, EUR/mes, %, kWh, mg/dL, m2).",
            },
            "timeout_s": {
                "type": "number",
                "description": "Tiempo máximo de ejecución en segundos (máximo 20).",
            },
        },
        "required": ["codigo"],
    },
)


def _ejecutar_modulo(argumentos: Mapping[str, Any], _contexto: ContextoModulo) -> ResultadoHerramienta:
    return ejecutar_herramienta_sandbox(argumentos)


class ModuloSandboxCodigo:
    clave = CLAVE
    nombre = "Sandbox Analítico Python"
    descripcion = (
        "Análisis cuantitativo, SQL analítico en memoria (DuckDB), DataFrames (Polars), optimización (SciPy/NumPy), "
        "series temporales y simulaciones financieras en un contenedor efímero aislado por kernel (`bwrap`)."
    )
    instrucciones = (
        "Eres el especialista de análisis cuantitativo en Python aislado por kernel (`sandbox_codigo`). "
        "Usa siempre `sandbox_codigo_ejecutar_python` (con DuckDB/`consultar_sql_memoria`, Polars, SciPy, NumPy o "
        "estadística exacta) para procesar curvas horarias, extractos bancarios, series clínicas o cuadros financieros "
        "asignando la salida a `resultado`. Nunca calcules de cabeza: reporta únicamente las cifras devueltas por la "
        "herramienta citando su fragmento `[F#]`."
    )
    hechos: tuple[HechoModulo, ...] = ()
    fuentes: tuple[FuenteModulo, ...] = ()
    herramientas: tuple[HerramientaModulo, ...] = (
        HerramientaModulo(
            spec=SPEC_SANDBOX_PYTHON,
            ejecutar=_ejecutar_modulo,
            efecto="lectura",
            sale_del_equipo=False,
        ),
    )
    ganchos = Ganchos(
        agente=GanchosAgente(
            especialista=True,
            directas=("sandbox_codigo_ejecutar_python",),
        ),
        capacidades=(CLAVE,),
        declaracion=Declaracion(
            capacidades=(
                "Ejecuta cálculos deterministas, simulaciones y cruces tabulares en Python aislado sin red ni disco.",
            ),
        ),
    )

    def avisos(self, _contexto: ContextoModulo) -> list[AvisoModulo]:
        return []


MODULO = ModuloSandboxCodigo()

__all__ = ["MODULO", "SPEC_SANDBOX_PYTHON", "ModuloSandboxCodigo", "ejecutar_herramienta_sandbox"]
