"""Isolated Python Code Sandbox capability (`sandbox_codigo`).

Provides deterministic numerical execution for simulations, regressions, cash-flow tables,
tariff optimizations, and longitudinal statistics without exposing the host filesystem,
network, or environment secrets:
* Static AST verifier rejects prohibited modules (`os`, `sys`, `subprocess`, `socket`, `http`,
  `urllib`, `pathlib`, `shutil`, `ctypes`, `pickle`, `inspect`, `importlib`, `builtins`) and
  dangerous builtins/dunder attributes (`eval`, `exec`, `compile`, `open`, `__import__`,
  `__subclasses__`, `__globals__`, `__builtins__`, `__code__`).
* Runs inside an isolated temporary directory via `python3 -I -S` with an empty environment,
  POSIX `RLIMIT_CPU` and `RLIMIT_AS` caps, and strict wall-clock timeout.
* Emits structured JSON + exact `Decimal`-compatible figures (`cifras`).
"""

from __future__ import annotations

import ast
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any

from asistente.capacidades.contrato import CapacidadBase, ContextoPeticion, OperacionCapacidad, ResultadoCapacidad

CLAVE = "sandbox_codigo"
MAX_CODIGO_CHARS = 12_000
MAX_SALIDA_BYTES = 64_000
TIMEOUT_DEFECTO_S = 4.0
TIMEOUT_MAX_S = 10.0

MODULOS_PERMITIDOS = frozenset(
    {
        "math",
        "statistics",
        "decimal",
        "fractions",
        "datetime",
        "collections",
        "itertools",
        "functools",
        "json",
        "re",
    }
)

LLAMADAS_PROHIBIDAS = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "open",
        "input",
        "__import__",
        "breakpoint",
        "globals",
        "locals",
        "vars",
        "getattr",
        "setattr",
        "delattr",
    }
)

ATRIBUTOS_PROHIBIDOS = frozenset(
    {
        "__subclasses__",
        "__bases__",
        "__mro__",
        "__globals__",
        "__builtins__",
        "__code__",
        "__closure__",
        "__dict__",
        "__class__",
        "__loader__",
        "__spec__",
    }
)


class CodigoInseguroError(ValueError):
    """Raised when candidate Python code violates the AST sandbox policy."""


@dataclass(frozen=True)
class ResultadoSandbox:
    ok: bool
    resultado: Mapping[str, Any]
    cifras: tuple[dict[str, Any], ...]
    stdout: str = ""
    error: str = ""


def validar_ast_seguro(codigo: str) -> list[str]:
    """Return all static security violations in `codigo` (empty list if safe)."""
    if not isinstance(codigo, str) or not codigo.strip():
        return ["el código está vacío"]
    if len(codigo) > MAX_CODIGO_CHARS:
        return [f"el código supera el máximo permitido ({MAX_CODIGO_CHARS} caracteres)"]
    try:
        arbol = ast.parse(codigo, mode="exec")
    except SyntaxError as exc:
        return [f"error de sintaxis en línea {exc.lineno}: {exc.msg}"]

    violaciones: list[str] = []
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            for alias in nodo.names:
                raiz = alias.name.split(".")[0]
                if raiz not in MODULOS_PERMITIDOS:
                    violaciones.append(f"importación no permitida: '{alias.name}'")
        elif isinstance(nodo, ast.ImportFrom):
            raiz = (nodo.module or "").split(".")[0]
            if nodo.level != 0 or raiz not in MODULOS_PERMITIDOS:
                violaciones.append(f"importación no permitida: 'from {nodo.module or '.'}'")
        elif isinstance(nodo, ast.Call):
            if isinstance(nodo.func, ast.Name) and nodo.func.id in LLAMADAS_PROHIBIDAS:
                violaciones.append(f"llamada prohibida: '{nodo.func.id}()'")
        elif isinstance(nodo, ast.Attribute):
            if nodo.attr in ATRIBUTOS_PROHIBIDOS or nodo.attr.startswith("__"):
                violaciones.append(f"acceso a atributo interno prohibido: '{nodo.attr}'")
        elif isinstance(nodo, ast.Name):
            if nodo.id in {"__builtins__", "__loader__", "__spec__"}:
                violaciones.append(f"referencia prohibida: '{nodo.id}'")
    return violaciones


_RUNNER_WRAPPER = """\
import json
import resource
import sys

# Enforce CPU (seconds) and virtual address space (256 MiB) limits
try:
    resource.setrlimit(resource.RLIMIT_CPU, (4, 5))
    resource.setrlimit(resource.RLIMIT_AS, (268435456, 268435456))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1048576, 1048576))
except Exception:
    pass

payload = json.loads(sys.stdin.read() or "{}")
ENTRADAS = payload.get("entradas") or {}
codigo_usuario = payload.get("codigo") or ""

_SAFE_MODULES = {
    "math", "statistics", "decimal", "fractions", "datetime",
    "collections", "itertools", "functools", "json", "re",
}
_real_import = __import__

def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
    root = str(name).split(".")[0]
    if level != 0 or root not in _SAFE_MODULES:
        raise ImportError(f"Módulo bloqueado en sandbox: {name}")
    return _real_import(name, globals, locals, fromlist, level)

safe_builtins = {
    "__import__": _guarded_import,
    "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict,
    "divmod": divmod, "enumerate": enumerate, "filter": filter, "float": float,
    "int": int, "isinstance": isinstance, "len": len, "list": list, "map": map,
    "max": max, "min": min, "pow": pow, "range": range, "reversed": reversed,
    "round": round, "set": set, "sorted": sorted, "str": str, "sum": sum,
    "tuple": tuple, "zip": zip, "Exception": Exception, "ValueError": ValueError,
    "ZeroDivisionError": ZeroDivisionError,
}

ns = {
    "__builtins__": safe_builtins,
    "ENTRADAS": ENTRADAS,
    "entradas": ENTRADAS,
    "RESULTADO": {},
    "CIFRAS": [],
}
exec(compile(codigo_usuario, "<sandbox>", "exec"), ns, ns)
res_out = ns.get("RESULTADO")
if res_out == {} and "resultado" in ns:
    res_out = ns.get("resultado")
cifras_out = ns.get("CIFRAS")
if not cifras_out and "cifras" in ns:
    cifras_out = ns.get("cifras")
salida = {
    "resultado": res_out,
    "cifras": cifras_out or [],
}
sys.stdout.write(json.dumps(salida, ensure_ascii=False, default=str))
"""


def ejecutar_python_aislado(
    codigo: str,
    entradas: Mapping[str, Any] | None = None,
    *,
    timeout_s: float = TIMEOUT_DEFECTO_S,
) -> ResultadoSandbox:
    """Validate and run pure calculation code inside an isolated `python3 -I` subprocess."""
    violaciones = validar_ast_seguro(codigo)
    if violaciones:
        return ResultadoSandbox(
            ok=False,
            resultado={},
            cifras=(),
            error="Código rechazado por seguridad: " + "; ".join(violaciones),
        )

    plazo = max(0.5, min(float(timeout_s), TIMEOUT_MAX_S))
    carga = json.dumps({"codigo": codigo, "entradas": dict(entradas or {})}, ensure_ascii=False, default=str)

    with tempfile.TemporaryDirectory(prefix="cerebro_sbx_") as tmpdir:
        runner_path = Path(tmpdir) / "_runner.py"
        runner_path.write_text(_RUNNER_WRAPPER, encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable or "python3", "-I", str(runner_path)],
                input=carga,
                capture_output=True,
                text=True,
                cwd=tmpdir,
                env={"LC_ALL": "C.UTF-8", "PYTHONIOENCODING": "utf-8"},
                timeout=plazo,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return ResultadoSandbox(
                ok=False,
                resultado={},
                cifras=(),
                error=f"Tiempo de ejecución agotado ({plazo:g} s) en el sandbox.",
            )

    if proc.returncode != 0:
        detalle = (proc.stderr or proc.stdout or "").strip()[-600:]
        return ResultadoSandbox(
            ok=False,
            resultado={},
            cifras=(),
            error=f"Fallo en ejecución aislada (código {proc.returncode}): {detalle}",
        )

    bruto = (proc.stdout or "")[:MAX_SALIDA_BYTES]
    try:
        datos = json.loads(bruto)
    except json.JSONDecodeError as exc:
        return ResultadoSandbox(ok=False, resultado={}, cifras=(), error=f"Salida JSON no válida: {exc}")

    resultado = datos.get("resultado") if isinstance(datos.get("resultado"), Mapping) else {"valor": datos.get("resultado")}
    cifras_limpias: list[dict[str, Any]] = []
    for item in datos.get("cifras") or ():
        if not isinstance(item, Mapping):
            continue
        try:
            valor_dec = Decimal(str(item.get("valor")))
        except (InvalidOperation, ValueError, TypeError):
            continue
        cifras_limpias.append(
            {
                "concepto": str(item.get("concepto") or "cálculo")[:120],
                "valor": str(valor_dec),
                "unidad": str(item.get("unidad") or "unidades"),
            }
        )
    return ResultadoSandbox(ok=True, resultado=dict(resultado), cifras=tuple(cifras_limpias), stdout=bruto)


ENTRADA_EJECUTAR: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "codigo": {"type": "string", "minLength": 1, "maxLength": MAX_CODIGO_CHARS},
        "entradas": {"type": "object"},
        "timeout_s": {"type": "number", "minimum": 0.5, "maximum": TIMEOUT_MAX_S},
    },
    "required": ["codigo"],
}

SALIDA_EJECUTAR: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "ok": {"type": "boolean"},
        "resultado": {"type": "object"},
        "cifras": {"type": "array", "items": {"type": "object"}},
        "error": {"type": "string"},
    },
    "required": ["ok", "resultado", "cifras", "error"],
}


def _op_ejecutar(args: Mapping[str, Any], _ctx: ContextoPeticion) -> ResultadoCapacidad:
    res = ejecutar_python_aislado(
        str(args["codigo"]),
        args.get("entradas") if isinstance(args.get("entradas"), Mapping) else {},
        timeout_s=float(args.get("timeout_s") or TIMEOUT_DEFECTO_S),
    )
    resumen = (
        f"Cálculo aislado completado ({len(res.cifras)} cifra(s))"
        if res.ok
        else f"Error en sandbox: {res.error[:140]}"
    )
    return ResultadoCapacidad(
        datos={
            "ok": res.ok,
            "resultado": dict(res.resultado),
            "cifras": list(res.cifras),
            "error": res.error,
        },
        resumen=resumen,
        citas=("capacidad://sandbox_codigo/ejecutar_calculo",),
        es_error=not res.ok,
    )


CAPACIDAD = CapacidadBase(
    clave=CLAVE,
    nombre="Sandbox de cálculo Python aislado",
    descripcion=(
        "Ejecuta simulaciones numéricas, series temporales, cuadros financieros y optimizaciones en un subproceso "
        "Python aislado sin red, sin acceso al disco del usuario y con verificación estática AST."
    ),
    consentimiento="ninguno",
    operaciones=(
        OperacionCapacidad(
            clave="ejecutar_calculo",
            descripcion="Ejecuta un bloque de cálculo puro sobre ENTRADAS y devuelve RESULTADO y CIFRAS exactas.",
            entrada=ENTRADA_EJECUTAR,
            salida=SALIDA_EJECUTAR,
            ejecutar=_op_ejecutar,
            efecto="lectura",
            datos_de_terceros=False,
        ),
    ),
)

__all__ = [
    "CAPACIDAD",
    "CLAVE",
    "MODULOS_PERMITIDOS",
    "CodigoInseguroError",
    "ResultadoSandbox",
    "ejecutar_python_aislado",
    "validar_ast_seguro",
]
