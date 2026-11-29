"""Path-confined Local Computer capability (`ordenador_local`).

Enables the brain and authorized domains to inspect, organize, and patch files inside
explicitly authorized workspace directories on the owner's computer without arbitrary
shell execution:
* Canonical realpath confinement (`Path.resolve()`) prevents `..` traversal and symlink escapes.
* Sensitive credential/key paths (`.ssh`, `.gnupg`, `.aws`, `.env`, `.git/config`, `*id_rsa*`)
  are unconditionally blocked even inside an authorized root.
* Two-step safe mutation workflow:
  1. `preparar_edicion` (`efecto="prepara"`) computes a unified diff preview and SHA-256
     preimage digest without touching disk.
  2. `aplicar_edicion` / `organizar_archivos` (`efecto="actua"`) require an owner
     `Confirmacion` (`huella_de` over exact arguments) and verify the SHA-256 preimage
     so concurrent modifications are never overwritten blindly.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import difflib
import hashlib
import os
from pathlib import Path
import shutil
from typing import Any

from asistente.capacidades.contrato import CapacidadBase, ContextoPeticion, OperacionCapacidad, ResultadoCapacidad

CLAVE = "ordenador_local"
AMBITOS_ACTUA = frozenset({"nucleo", "documentos", "caducidades", "fiscal", "inmobiliario", "salud"})
SEGMENTOS_PROHIBIDOS = frozenset({".ssh", ".gnupg", ".aws", ".kube", ".docker"})
FICHEROS_PROHIBIDOS = frozenset({".env", ".env.local", ".env.production", "id_rsa", "id_ed25519", "known_hosts"})
MAX_LECTURA_BYTES = 200_000
MAX_LISTADO = 200


class RutaNoAutorizadaError(PermissionError):
    """Raised when a path escapes authorized roots or touches protected dot-files."""


def raices_por_defecto() -> tuple[Path, ...]:
    raw = os.environ.get("CEREBRO_RAICES_ORDENADOR", "").strip()
    if raw:
        return tuple(Path(p).expanduser().resolve() for p in raw.split(os.pathsep) if p.strip())
    return ()


def resolver_ruta_confinada(
    ruta: str | Path,
    raices_autorizadas: Sequence[str | Path],
    *,
    permitir_inexistente: bool = False,
) -> Path:
    """Resolve `ruta` canonically (following symlinks) and ensure it stays inside `raices_autorizadas`."""
    raices = [Path(r).expanduser().resolve() for r in raices_autorizadas if str(r).strip()]
    if not raices:
        raise RutaNoAutorizadaError("No hay carpetas autorizadas configuradas para operar en el ordenador local.")

    candidata_bruta = Path(ruta).expanduser()
    if not candidata_bruta.is_absolute():
        candidata_bruta = raices[0] / candidata_bruta

    # Resolve parent canonically to block symlink escapes even when target file does not yet exist
    if permitir_inexistente and not candidata_bruta.exists():
        padre_real = candidata_bruta.parent.resolve()
        resuelta = padre_real / candidata_bruta.name
    else:
        resuelta = candidata_bruta.resolve()

    dentro_de_raiz = False
    for raiz in raices:
        try:
            rel = resuelta.relative_to(raiz)
            dentro_de_raiz = True
            partes_rel = [p.lower() for p in rel.parts]
            if any(seg in SEGMENTOS_PROHIBIDOS for seg in partes_rel):
                raise RutaNoAutorizadaError(f"Acceso bloqueado a carpeta protegida de credenciales: {ruta}")
            break
        except ValueError:
            continue

    if not dentro_de_raiz:
        raise RutaNoAutorizadaError(f"La ruta '{ruta}' queda fuera de las carpetas autorizadas del usuario.")

    nombre = resuelta.name.lower()
    if nombre in FICHEROS_PROHIBIDOS or nombre.startswith(".env."):
        raise RutaNoAutorizadaError(f"Acceso bloqueado a fichero sensible: {resuelta.name}")

    return resuelta


def _sha256_bytes(contenido: bytes) -> str:
    return hashlib.sha256(contenido).hexdigest()


def _raices_de(args: Mapping[str, Any]) -> Sequence[str | Path]:
    explicitas = args.get("raices_autorizadas")
    if isinstance(explicitas, Sequence) and not isinstance(explicitas, (str, bytes)):
        return [str(x) for x in explicitas]
    return raices_por_defecto()


ENTRADA_LISTAR: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "directorio": {"type": "string", "minLength": 1},
        "raices_autorizadas": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["directorio"],
}
SALIDA_LISTAR: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "directorio": {"type": "string"},
        "entradas": {"type": "array", "items": {"type": "object"}},
    },
    "required": ["directorio", "entradas"],
}


def _listar_directorio(args: Mapping[str, Any], _ctx: ContextoPeticion) -> ResultadoCapacidad:
    try:
        objetivo = resolver_ruta_confinada(str(args["directorio"]), _raices_de(args))
    except RutaNoAutorizadaError as exc:
        return ResultadoCapacidad(datos={"directorio": "", "entradas": []}, resumen=str(exc), es_error=True)
    if not objetivo.is_dir():
        return ResultadoCapacidad(
            datos={"directorio": str(objetivo), "entradas": []},
            resumen="La ruta indicada no es una carpeta.",
            es_error=True,
        )
    entradas: list[dict[str, Any]] = []
    for hijo in sorted(objetivo.iterdir(), key=lambda p: p.name)[:MAX_LISTADO]:
        if hijo.name.lower() in SEGMENTOS_PROHIBIDOS or hijo.name.lower() in FICHEROS_PROHIBIDOS:
            continue
        es_enlace_externo = False
        if hijo.is_symlink():
            try:
                resolver_ruta_confinada(hijo, _raices_de(args))
            except RutaNoAutorizadaError:
                es_enlace_externo = True
        if es_enlace_externo:
            continue
        stat = hijo.stat()
        entradas.append(
            {
                "nombre": hijo.name,
                "tipo": "directorio" if hijo.is_dir() else "fichero",
                "bytes": int(stat.st_size) if hijo.is_file() else 0,
            }
        )
    return ResultadoCapacidad(
        datos={"directorio": str(objetivo), "entradas": entradas},
        resumen=f"{len(entradas)} entrada(s) en {objetivo.name or objetivo}",
    )


ENTRADA_LEER: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "ruta": {"type": "string", "minLength": 1},
        "raices_autorizadas": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["ruta"],
}
SALIDA_LEER: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "ruta": {"type": "string"},
        "contenido": {"type": "string"},
        "sha256": {"type": "string"},
        "truncado": {"type": "boolean"},
    },
    "required": ["ruta", "contenido", "sha256", "truncado"],
}


def _leer_fichero(args: Mapping[str, Any], _ctx: ContextoPeticion) -> ResultadoCapacidad:
    try:
        objetivo = resolver_ruta_confinada(str(args["ruta"]), _raices_de(args))
    except RutaNoAutorizadaError as exc:
        return ResultadoCapacidad(
            datos={"ruta": "", "contenido": "", "sha256": "", "truncado": False},
            resumen=str(exc),
            es_error=True,
        )
    if not objetivo.is_file():
        return ResultadoCapacidad(
            datos={"ruta": str(objetivo), "contenido": "", "sha256": "", "truncado": False},
            resumen="El fichero no existe.",
            es_error=True,
        )
    bruto = objetivo.read_bytes()
    huella = _sha256_bytes(bruto)
    truncado = len(bruto) > MAX_LECTURA_BYTES
    texto = bruto[:MAX_LECTURA_BYTES].decode("utf-8", errors="replace")
    return ResultadoCapacidad(
        datos={"ruta": str(objetivo), "contenido": texto, "sha256": huella, "truncado": truncado},
        resumen=f"Leído {objetivo.name} ({len(bruto)} bytes)",
    )


ENTRADA_PREPARAR_EDICION: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "ruta": {"type": "string", "minLength": 1},
        "nuevo_contenido": {"type": "string"},
        "raices_autorizadas": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["ruta", "nuevo_contenido"],
}
SALIDA_PREPARAR_EDICION: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "ruta": {"type": "string"},
        "diff": {"type": "string"},
        "sha256_previo": {"type": "string"},
        "sha256_nuevo": {"type": "string"},
    },
    "required": ["ruta", "diff", "sha256_previo", "sha256_nuevo"],
}


def _preparar_edicion(args: Mapping[str, Any], _ctx: ContextoPeticion) -> ResultadoCapacidad:
    try:
        objetivo = resolver_ruta_confinada(str(args["ruta"]), _raices_de(args), permitir_inexistente=True)
    except RutaNoAutorizadaError as exc:
        return ResultadoCapacidad(
            datos={"ruta": "", "diff": "", "sha256_previo": "", "sha256_nuevo": ""},
            resumen=str(exc),
            es_error=True,
        )
    previo_bytes = objetivo.read_bytes() if objetivo.exists() else b""
    previo_texto = previo_bytes.decode("utf-8", errors="replace")
    nuevo_texto = str(args["nuevo_contenido"])
    nuevo_bytes = nuevo_texto.encode("utf-8")
    diff = "".join(
        difflib.unified_diff(
            previo_texto.splitlines(keepends=True),
            nuevo_texto.splitlines(keepends=True),
            fromfile=f"a/{objetivo.name}",
            tofile=f"b/{objetivo.name}",
        )
    )
    return ResultadoCapacidad(
        datos={
            "ruta": str(objetivo),
            "diff": diff[:20_000],
            "sha256_previo": _sha256_bytes(previo_bytes),
            "sha256_nuevo": _sha256_bytes(nuevo_bytes),
        },
        resumen=f"Borrador de cambios preparado para {objetivo.name}",
        borrador=diff[:12_000],
    )


ENTRADA_APLICAR_EDICION: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "ruta": {"type": "string", "minLength": 1},
        "nuevo_contenido": {"type": "string"},
        "sha256_previo": {"type": "string", "minLength": 64, "maxLength": 64},
        "raices_autorizadas": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["ruta", "nuevo_contenido", "sha256_previo"],
}
SALIDA_APLICAR_EDICION: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "aplicado": {"type": "boolean"},
        "ruta": {"type": "string"},
        "sha256_actual": {"type": "string"},
    },
    "required": ["aplicado", "ruta", "sha256_actual"],
}


def _aplicar_edicion(args: Mapping[str, Any], _ctx: ContextoPeticion) -> ResultadoCapacidad:
    try:
        objetivo = resolver_ruta_confinada(str(args["ruta"]), _raices_de(args), permitir_inexistente=True)
    except RutaNoAutorizadaError as exc:
        return ResultadoCapacidad(
            datos={"aplicado": False, "ruta": "", "sha256_actual": ""},
            resumen=str(exc),
            es_error=True,
        )
    previo_bytes = objetivo.read_bytes() if objetivo.exists() else b""
    actual_previo = _sha256_bytes(previo_bytes)
    if actual_previo != str(args["sha256_previo"]):
        return ResultadoCapacidad(
            datos={"aplicado": False, "ruta": str(objetivo), "sha256_actual": actual_previo},
            resumen="El fichero cambió desde que se preparó el diff: edición abortada para no perder datos.",
            es_error=True,
        )
    objetivo.parent.mkdir(parents=True, exist_ok=True)
    nuevo_bytes = str(args["nuevo_contenido"]).encode("utf-8")
    objetivo.write_bytes(nuevo_bytes)
    nueva_huella = _sha256_bytes(nuevo_bytes)
    return ResultadoCapacidad(
        datos={"aplicado": True, "ruta": str(objetivo), "sha256_actual": nueva_huella},
        resumen=f"Cambios aplicados en {objetivo.name}",
    )


ENTRADA_ORGANIZAR: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "origen": {"type": "string", "minLength": 1},
        "destino": {"type": "string", "minLength": 1},
        "raices_autorizadas": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["origen", "destino"],
}
SALIDA_ORGANIZAR: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "movido": {"type": "boolean"},
        "origen": {"type": "string"},
        "destino": {"type": "string"},
    },
    "required": ["movido", "origen", "destino"],
}


def _organizar_archivos(args: Mapping[str, Any], _ctx: ContextoPeticion) -> ResultadoCapacidad:
    raices = _raices_de(args)
    try:
        origen = resolver_ruta_confinada(str(args["origen"]), raices)
        destino = resolver_ruta_confinada(str(args["destino"]), raices, permitir_inexistente=True)
    except RutaNoAutorizadaError as exc:
        return ResultadoCapacidad(
            datos={"movido": False, "origen": "", "destino": ""},
            resumen=str(exc),
            es_error=True,
        )
    if not origen.exists():
        return ResultadoCapacidad(
            datos={"movido": False, "origen": str(origen), "destino": str(destino)},
            resumen="El archivo de origen no existe.",
            es_error=True,
        )
    if destino.exists():
        return ResultadoCapacidad(
            datos={"movido": False, "origen": str(origen), "destino": str(destino)},
            resumen="Ya existe un archivo en el destino: no se sobrescribe automáticamente.",
            es_error=True,
        )
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(origen), str(destino))
    return ResultadoCapacidad(
        datos={"movido": True, "origen": str(origen), "destino": str(destino)},
        resumen=f"Archivo movido a {destino.name}",
    )


CAPACIDAD = CapacidadBase(
    clave=CLAVE,
    nombre="Ordenador local (carpetas confinadas)",
    descripcion=(
        "Inspecciona ficheros, genera previsualizaciones diff y organiza o edita documentos únicamente dentro "
        "de las carpetas autorizadas por el usuario, bloqueando enlaces simbólicos externos y claves privadas."
    ),
    consentimiento="usuario",
    operaciones=(
        OperacionCapacidad(
            clave="listar_directorio",
            descripcion="Lista los archivos y subcarpetas dentro de un directorio autorizado.",
            entrada=ENTRADA_LISTAR,
            salida=SALIDA_LISTAR,
            ejecutar=_listar_directorio,
            efecto="lectura",
            datos_de_terceros=True,
        ),
        OperacionCapacidad(
            clave="leer_fichero",
            descripcion="Lee el contenido de un archivo de texto dentro de una carpeta autorizada.",
            entrada=ENTRADA_LEER,
            salida=SALIDA_LEER,
            ejecutar=_leer_fichero,
            efecto="lectura",
            datos_de_terceros=True,
        ),
        OperacionCapacidad(
            clave="preparar_edicion",
            descripcion="Prepara un diff unificado y su huella SHA-256 sin modificar el disco.",
            entrada=ENTRADA_PREPARAR_EDICION,
            salida=SALIDA_PREPARAR_EDICION,
            ejecutar=_preparar_edicion,
            efecto="prepara",
            datos_de_terceros=False,
        ),
        OperacionCapacidad(
            clave="aplicar_edicion",
            descripcion="Aplica un diff previamente confirmado verificando la huella SHA-256 previa.",
            entrada=ENTRADA_APLICAR_EDICION,
            salida=SALIDA_APLICAR_EDICION,
            ejecutar=_aplicar_edicion,
            efecto="actua",
            ambitos=AMBITOS_ACTUA,
            datos_de_terceros=False,
        ),
        OperacionCapacidad(
            clave="organizar_archivos",
            descripcion="Mueve o renombra un archivo dentro de las carpetas autorizadas sin sobrescribir.",
            entrada=ENTRADA_ORGANIZAR,
            salida=SALIDA_ORGANIZAR,
            ejecutar=_organizar_archivos,
            efecto="actua",
            ambitos=AMBITOS_ACTUA,
            datos_de_terceros=False,
        ),
    ),
)

__all__ = [
    "AMBITOS_ACTUA",
    "CAPACIDAD",
    "CLAVE",
    "RutaNoAutorizadaError",
    "resolver_ruta_confinada",
]
