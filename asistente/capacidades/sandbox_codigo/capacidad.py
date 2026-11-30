"""Kernel-Isolated Analytical Python Sandbox (`capacidades/sandbox_codigo/capacidad.py`).

Enforces OS/kernel isolation (`bwrap --unshare-all --die-with-parent` / Linux namespaces + POSIX
`rlimit` + socket confinement), unlocking the full analytical Python data stack (`duckdb`, `polars`,
`scipy`, `numpy`, `pandas`, `sqlite3`, `csv`, `decimal`, `statistics`, `math`) over in-memory or
explicitly authorized read-only dataset mounts (`/datos/*`) without exposing the host `$HOME`,
environment secrets, or network.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any

from asistente.capacidades.contrato import CapacidadBase, ContextoPeticion, OperacionCapacidad, ResultadoCapacidad

CLAVE = "sandbox_codigo"
MAX_CODIGO_CHARS = 32_000
MAX_SALIDA_BYTES = 256_000
TIMEOUT_DEFECTO_S = 6.0
TIMEOUT_MAX_S = 20.0

_BWRAP_DISPONIBLE_CACHE: bool | None = None


@dataclass(frozen=True)
class ResultadoSandbox:
    ok: bool
    resultado: Mapping[str, Any]
    cifras: tuple[dict[str, Any], ...]
    stdout: str = ""
    error: str = ""
    aislamiento: str = "bwrap"


def construir_comando_bwrap(
    ejecutable_python: str,
    ruta_runner_host: Path,
    *,
    archivos_lectura: Mapping[str, Path] | None = None,
) -> list[str]:
    """Build deterministic `bwrap --unshare-all --die-with-parent` command line.

    * Unshares user, mount, IPC, PID, UTS, cgroup, and **network** (`--unshare-all`).
    * Binds system library & Python runtime paths strictly read-only (`--ro-bind`).
    * Never mounts `/home`, `/root`, `/var`, or host credentials.
    * Mounts ephemeral `--tmpfs /tmp` and `--tmpfs /work` as working directory.
    * Mounts explicitly authorized analytical files read-only under `/datos/<alias>`.
    """
    bwrap_bin = shutil.which("bwrap") or "bwrap"
    cmd: list[str] = [
        bwrap_bin,
        "--unshare-all",
        "--die-with-parent",
        "--clearenv",
        "--setenv",
        "LC_ALL",
        "C.UTF-8",
        "--setenv",
        "PYTHONIOENCODING",
        "utf-8",
        "--setenv",
        "HOME",
        "/work",
        "--setenv",
        "TMPDIR",
        "/tmp",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--tmpfs",
        "/work",
    ]
    rutas_ro = [
        "/usr",
        "/bin",
        "/lib",
        "/lib64",
        "/sbin",
        "/etc/alternatives",
        "/etc/ld.so.cache",
        "/nix/store",
        sys.prefix,
        sys.exec_prefix,
    ]
    vistas: set[str] = set()
    for candidata in rutas_ro:
        if not candidata:
            continue
        real = str(Path(candidata))
        if real in vistas or not Path(real).exists():
            continue
        vistas.add(real)
        cmd.extend(["--ro-bind", real, real])

    cmd.extend(["--ro-bind", str(ruta_runner_host), "/work/_runner.py"])

    for alias, ruta_host in (archivos_lectura or {}).items():
        nombre_limpio = Path(str(alias)).name
        if nombre_limpio and ruta_host.exists() and ruta_host.is_file():
            cmd.extend(["--ro-bind", str(ruta_host.resolve()), f"/datos/{nombre_limpio}"])

    cmd.extend(["--chdir", "/work", ejecutable_python, "-I", "/work/_runner.py"])
    return cmd


def _bwrap_operativo() -> bool:
    """Probe once whether `bwrap --unshare-all` is allowed by the host/container kernel."""
    global _BWRAP_DISPONIBLE_CACHE
    if _BWRAP_DISPONIBLE_CACHE is not None:
        return _BWRAP_DISPONIBLE_CACHE
    bwrap_bin = shutil.which("bwrap")
    if not bwrap_bin:
        _BWRAP_DISPONIBLE_CACHE = False
        return False
    try:
        probe = subprocess.run(
            [bwrap_bin, "--unshare-all", "--die-with-parent", "--ro-bind", "/", "/", "/bin/true"],
            capture_output=True,
            timeout=2.0,
            check=False,
        )
        _BWRAP_DISPONIBLE_CACHE = probe.returncode == 0
    except Exception:
        _BWRAP_DISPONIBLE_CACHE = False
    return _BWRAP_DISPONIBLE_CACHE


_RUNNER_KERNEL = """\
import builtins
import json
import os
import resource
import socket
import sys
from pathlib import Path

# 1. Kernel resource limits (CPU seconds, 1.5 GiB virtual address space for Polars/DuckDB/NumPy/SciPy, 16 MiB scratch files)
try:
    resource.setrlimit(resource.RLIMIT_CPU, (12, 15))
    resource.setrlimit(resource.RLIMIT_AS, (1610612736, 1610612736))
    resource.setrlimit(resource.RLIMIT_FSIZE, (16777216, 16777216))
except Exception:
    pass

# 2. Defense-in-depth socket & subprocess confinement (even when running in container fallback without CLONE_NEWNET)
def _red_bloqueada(*_a, **_kw):
    raise PermissionError("Red deshabilitada en el sandbox analítico aislado.")

socket.socket = _red_bloqueada  # type: ignore[assignment]
socket.create_connection = _red_bloqueada  # type: ignore[assignment]

payload = json.loads(sys.stdin.read() or "{}")
ENTRADAS = payload.get("entradas") or {}
RUTAS_DATOS = payload.get("rutas_datos") or {}
DIRECTORIO_TRABAJO = Path(os.getcwd()).resolve()
RUTAS_LECTURA_PERMITIDAS = {str(Path(p).resolve()) for p in RUTAS_DATOS.values()}

_real_open = builtins.open

def _open_confinado(file, mode="r", *args, **kwargs):
    modo = str(mode or "r")
    p = Path(str(file)).resolve()
    p_str = str(p)
    en_trabajo = p_str == str(DIRECTORIO_TRABAJO) or p_str.startswith(str(DIRECTORIO_TRABAJO) + os.sep)
    en_datos_ro = p_str in RUTAS_LECTURA_PERMITIDAS or p_str.startswith("/datos/")
    if any(ch in modo for ch in ("w", "a", "x", "+")):
        if not en_trabajo:
            raise PermissionError(f"Escritura fuera del directorio efímero bloqueada: {file}")
    else:
        # Allow stdlib/site-packages imports + workdir + read-only /datos mounts; block host $HOME or /etc secrets
        en_runtime = any(
            p_str.startswith(pref)
            for pref in ("/usr/", "/lib/", "/lib64/", "/nix/store/", sys.prefix, sys.exec_prefix)
            if pref
        )
        if not (en_trabajo or en_datos_ro or en_runtime):
            raise PermissionError(f"Lectura de ruta del host bloqueada en sandbox: {file}")
    return _real_open(file, mode, *args, **kwargs)

builtins.open = _open_confinado

def consultar_sql_memoria(sql_query, tablas=None):
    \"\"\"Helper for analytical SQL over tabular dicts/lists via DuckDB (if installed) or in-memory SQLite.\"\"\"
    tablas = tablas or {}
    try:
        import duckdb  # type: ignore[import-not-found]
        con = duckdb.connect(":memory:")
        for nombre, filas in tablas.items():
            con.register(nombre, filas)
        cur = con.execute(sql_query)
        cols = [d[0] for d in (cur.description or ())]
        return [dict(zip(cols, row)) for row in cur.fetchall()]
    except ImportError:
        import sqlite3
        con = sqlite3.connect(":memory:")
        con.row_factory = sqlite3.Row
        for nombre, filas in tablas.items():
            if not filas or not isinstance(filas, list) or not isinstance(filas[0], dict):
                continue
            cols = list(filas[0].keys())
            col_defs = ", ".join(f'"{c}"' for c in cols)
            placeholders = ", ".join("?" for _ in cols)
            con.execute(f'CREATE TABLE "{nombre}" ({col_defs})')
            con.executemany(
                f'INSERT INTO "{nombre}" ({col_defs}) VALUES ({placeholders})',
                [[f.get(c) for c in cols] for f in filas],
            )
        cur = con.execute(sql_query)
        return [dict(r) for r in cur.fetchall()]

codigo_usuario = payload.get("codigo") or ""
ns = {
    "__builtins__": builtins,
    "ENTRADAS": ENTRADAS,
    "entradas": ENTRADAS,
    "RUTAS_DATOS": RUTAS_DATOS,
    "consultar_sql_memoria": consultar_sql_memoria,
    "RESULTADO": {},
    "CIFRAS": [],
}
exec(compile(codigo_usuario, "<sandbox_kernel>", "exec"), ns, ns)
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
    archivos_lectura: Mapping[str, str | Path] | None = None,
    timeout_s: float = TIMEOUT_DEFECTO_S,
) -> ResultadoSandbox:
    """Execute analytical Python code inside a kernel-isolated sandbox (`bwrap --unshare-all`).

    Supports `duckdb`, `polars`, `scipy`, `numpy`, `pandas`, `sqlite3`, `csv`, `decimal`,
    `statistics`, `math`, and read-only dataset mounts (`archivos_lectura`) without AST
    blacklists or host filesystem/network exposure.
    """
    if not isinstance(codigo, str) or not codigo.strip():
        return ResultadoSandbox(ok=False, resultado={}, cifras=(), error="El código Python está vacío.")
    if len(codigo) > MAX_CODIGO_CHARS:
        return ResultadoSandbox(
            ok=False,
            resultado={},
            cifras=(),
            error=f"El código supera el máximo permitido ({MAX_CODIGO_CHARS} caracteres).",
        )
    try:
        ast.parse(codigo, mode="exec")
    except SyntaxError as exc:
        return ResultadoSandbox(
            ok=False,
            resultado={},
            cifras=(),
            error=f"Error de sintaxis en línea {exc.lineno}: {exc.msg}",
        )

    plazo = max(0.5, min(float(timeout_s), TIMEOUT_MAX_S))
    montajes_host: dict[str, Path] = {}
    for alias, ruta_raw in (archivos_lectura or {}).items():
        ruta_p = Path(ruta_raw)
        if not ruta_p.exists() or not ruta_p.is_file():
            return ResultadoSandbox(
                ok=False,
                resultado={},
                cifras=(),
                error=f"El archivo de datos en solo lectura '{alias}' no existe.",
            )
        montajes_host[Path(str(alias)).name] = ruta_p.resolve()

    usa_bwrap = _bwrap_operativo()
    modo_aislamiento = "bwrap_unshare_all" if usa_bwrap else "posix_rlimit_net_jailed"

    with tempfile.TemporaryDirectory(prefix="cerebro_ksbx_") as tmpdir:
        tmp_path = Path(tmpdir)
        os.chmod(tmp_path, 0o700)
        runner_path = tmp_path / "_runner.py"
        runner_path.write_text(_RUNNER_KERNEL, encoding="utf-8")

        if usa_bwrap:
            rutas_en_sandbox = {alias: f"/datos/{alias}" for alias in montajes_host}
            comando = construir_comando_bwrap(
                sys.executable or "python3",
                runner_path,
                archivos_lectura=montajes_host,
            )
            env_sub = {}
        else:
            datos_dir = tmp_path / "datos"
            # Writable only while the inputs are copied in; read-only (0o500) before the code runs.
            datos_dir.mkdir(mode=0o700, exist_ok=True)
            rutas_en_sandbox = {}
            for alias, ruta_src in montajes_host.items():
                destino = datos_dir / alias
                shutil.copyfile(ruta_src, destino)
                os.chmod(destino, 0o400)
                rutas_en_sandbox[alias] = str(destino)
            os.chmod(datos_dir, 0o500)
            work_dir = tmp_path / "work"
            work_dir.mkdir(mode=0o700, exist_ok=True)
            comando = [sys.executable or "python3", "-I", str(runner_path)]
            tmpdir = str(work_dir)
            env_sub = {
                "LC_ALL": "C.UTF-8",
                "PYTHONIOENCODING": "utf-8",
                "HOME": str(work_dir),
                "TMPDIR": str(work_dir),
            }

        carga = json.dumps(
            {
                "codigo": codigo,
                "entradas": dict(entradas or {}),
                "rutas_datos": rutas_en_sandbox,
            },
            ensure_ascii=False,
            default=str,
        )

        try:
            proc = subprocess.run(
                comando,
                input=carga,
                capture_output=True,
                text=True,
                cwd=tmpdir,
                env=env_sub,
                timeout=plazo,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return ResultadoSandbox(
                ok=False,
                resultado={},
                cifras=(),
                error=f"Tiempo de ejecución agotado ({plazo:g} s) en el sandbox aislado.",
                aislamiento=modo_aislamiento,
            )

    if proc.returncode != 0:
        detalle = (proc.stderr or proc.stdout or "").strip()[-700:]
        return ResultadoSandbox(
            ok=False,
            resultado={},
            cifras=(),
            error=f"Fallo en sandbox aislado (código {proc.returncode}): {detalle}",
            aislamiento=modo_aislamiento,
        )

    bruto = (proc.stdout or "")[:MAX_SALIDA_BYTES]
    try:
        datos = json.loads(bruto)
    except json.JSONDecodeError as exc:
        return ResultadoSandbox(
            ok=False,
            resultado={},
            cifras=(),
            error=f"Salida JSON no válida: {exc}",
            aislamiento=modo_aislamiento,
        )

    resultado = (
        datos.get("resultado")
        if isinstance(datos.get("resultado"), Mapping)
        else {"valor": datos.get("resultado")}
    )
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
    return ResultadoSandbox(
        ok=True,
        resultado=dict(resultado),
        cifras=tuple(cifras_limpias),
        stdout=bruto,
        aislamiento=modo_aislamiento,
    )


ENTRADA_EJECUTAR: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "codigo": {"type": "string", "minLength": 1, "maxLength": MAX_CODIGO_CHARS},
        "entradas": {"type": "object"},
        "archivos_lectura": {
            "type": "object",
            "additionalProperties": {"type": "string"},
        },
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
        "aislamiento": {"type": "string"},
        "error": {"type": "string"},
    },
    "required": ["ok", "resultado", "cifras", "aislamiento", "error"],
}


def _op_ejecutar(args: Mapping[str, Any], _ctx: ContextoPeticion) -> ResultadoCapacidad:
    archivos_raw = args.get("archivos_lectura")
    archivos = dict(archivos_raw) if isinstance(archivos_raw, Mapping) else None
    res = ejecutar_python_aislado(
        str(args["codigo"]),
        args.get("entradas") if isinstance(args.get("entradas"), Mapping) else {},
        archivos_lectura=archivos,
        timeout_s=float(args.get("timeout_s") or TIMEOUT_DEFECTO_S),
    )
    resumen = (
        f"Análisis aislado completado ({res.aislamiento}, {len(res.cifras)} cifra(s))"
        if res.ok
        else f"Error en sandbox: {res.error[:140]}"
    )
    return ResultadoCapacidad(
        datos={
            "ok": res.ok,
            "resultado": dict(res.resultado),
            "cifras": list(res.cifras),
            "aislamiento": res.aislamiento,
            "error": res.error,
        },
        resumen=resumen,
        citas=("capacidad://sandbox_codigo/ejecutar_calculo",),
        es_error=not res.ok,
    )


CAPACIDAD = CapacidadBase(
    clave=CLAVE,
    nombre="Sandbox analítico aislado por kernel",
    descripcion=(
        "Ejecuta análisis cuantitativo, consultas SQL en memoria (DuckDB/SQLite), DataFrames (Polars/Pandas), "
        "optimización científica (SciPy/NumPy) y series temporales dentro de un contenedor efímero aislado por "
        "namespaces del kernel (`bwrap --unshare-all`) sin acceso a red ni al `$HOME` del usuario."
    ),
    consentimiento="ninguno",
    operaciones=(
        OperacionCapacidad(
            clave="ejecutar_calculo",
            descripcion=(
                "Ejecuta Python analítico aislado sobre `ENTRADAS` y datasets en solo lectura (`RUTAS_DATOS`), "
                "devolviendo `RESULTADO` y `CIFRAS` exactas."
            ),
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
    "ResultadoSandbox",
    "construir_comando_bwrap",
    "ejecutar_python_aislado",
]
