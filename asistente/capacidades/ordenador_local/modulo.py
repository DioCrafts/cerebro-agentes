"""Chat front (``Modulo``) for the path-confined Local Computer capability."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
import json
from typing import Any

from asistente.capacidades.contrato import ContextoPeticion
from asistente.capacidades.ordenador_local.capacidad import CAPACIDAD, CLAVE
from asistente.nucleo.agent.providers.base import ToolSpec
from asistente.nucleo.modulos.contrato import (
    AvisoModulo,
    ContextoModulo,
    FuenteModulo,
    HechoModulo,
    HerramientaModulo,
    ResultadoHerramienta,
)
from asistente.nucleo.modulos.ganchos import Declaracion, Ganchos, GanchosAgente


def _raices_de_contexto(argumentos: Mapping[str, Any], contexto: ContextoModulo) -> list[str]:
    for clave in ("raices_autorizadas", "raices_permitidas"):
        explicitas = argumentos.get(clave)
        if isinstance(explicitas, (list, tuple)) and explicitas:
            return [str(r) for r in explicitas if str(r).strip()]
    for clave_perfil in ("ordenador_local_raices_permitidas", "ordenador_local_raices_autorizadas"):
        del_perfil = contexto.perfil.get(clave_perfil)
        if isinstance(del_perfil, (list, tuple)):
            return [str(r) for r in del_perfil if str(r).strip()]
        if isinstance(del_perfil, str) and del_perfil.strip():
            try:
                parsed = json.loads(del_perfil)
                if isinstance(parsed, list):
                    return [str(r) for r in parsed if str(r).strip()]
            except ValueError:
                return [p.strip() for p in del_perfil.split(",") if p.strip()]
    return []


def _delegar_operacion(
    operacion: str,
    argumentos: Mapping[str, Any],
    contexto: ContextoModulo,
    *,
    confirmada: bool = False,
) -> ResultadoHerramienta:
    params: dict[str, Any] = {
        k: v for k, v in argumentos.items() if k not in {"raices_permitidas", "contenido_nuevo"}
    }
    if "contenido_nuevo" in argumentos and "nuevo_contenido" not in params:
        params["nuevo_contenido"] = argumentos["contenido_nuevo"]
    raices = _raices_de_contexto(argumentos, contexto)
    if raices:
        params["raices_autorizadas"] = raices

    ctx = ContextoPeticion(
        ambito=CLAVE,
        hoy=contexto.hoy,
        case_id=contexto.case_id,
        perfil=dict(contexto.perfil),
        confirmacion="confirmada" if confirmada else None,
    )
    ops = {o.clave: o for o in CAPACIDAD.operaciones}
    if operacion == "aplicar_edicion" and "sha256_previo" not in params:
        prep = ops["preparar_edicion"].ejecutar(
            {
                "ruta": params.get("ruta", ""),
                "nuevo_contenido": params.get("nuevo_contenido", ""),
                **({"raices_autorizadas": raices} if raices else {}),
            },
            ctx,
        )
        if prep.es_error:
            return ResultadoHerramienta(
                contenido=prep.resumen,
                resumen=prep.resumen[:160],
                es_error=True,
                citas=tuple(prep.citas),
            )
        params["sha256_previo"] = prep.datos["sha256_previo"]

    res = ops[operacion].ejecutar(params, ctx)
    partes = [res.resumen]
    if "contenido" in res.datos and res.datos["contenido"]:
        partes.append(str(res.datos["contenido"]))
    elif "entradas" in res.datos:
        partes.append(json.dumps(res.datos["entradas"], ensure_ascii=False))
    if res.borrador:
        partes.append(f"Diff:\n{str(res.borrador)}")
    detalle = "\n".join(partes)
    return ResultadoHerramienta(
        contenido=detalle,
        resumen=res.resumen[:160],
        es_error=res.es_error,
        citas=tuple(res.citas) or (f"local://{CLAVE}/{operacion}",),
    )


SPEC_LISTAR = ToolSpec(
    name="ordenador_local_listar_directorio",
    description="Lista entradas dentro de una carpeta local explícitamente autorizada por el usuario.",
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "ruta": {"type": "string", "description": "Ruta del directorio a inspeccionar."},
            "raices_permitidas": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Lista opcional de carpetas raíz autorizadas si no están en el perfil.",
            },
        },
        "required": ["ruta"],
    },
)

SPEC_LEER = ToolSpec(
    name="ordenador_local_leer_fichero",
    description="Lee un fichero de texto local dentro de las carpetas autorizadas por el usuario.",
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "ruta": {"type": "string", "description": "Ruta del fichero a leer."},
            "raices_permitidas": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Lista opcional de carpetas raíz autorizadas si no están en el perfil.",
            },
        },
        "required": ["ruta"],
    },
)

SPEC_PREPARAR_EDICION = ToolSpec(
    name="ordenador_local_preparar_edicion",
    description="Prepara una vista previa diff unificada para editar un fichero local sin escribir aún en disco.",
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "ruta": {"type": "string", "description": "Ruta del fichero objetivo."},
            "contenido_nuevo": {"type": "string", "description": "Contenido completo propuesto."},
            "raices_permitidas": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Lista opcional de carpetas raíz autorizadas.",
            },
        },
        "required": ["ruta", "contenido_nuevo"],
    },
)

SPEC_APLICAR_EDICION = ToolSpec(
    name="ordenador_local_aplicar_edicion",
    description=(
        "Propone escribir contenido nuevo en un fichero local confinado (crea copia .bak previa). "
        "Queda pendiente hasta que el titular confirme la acción."
    ),
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "ruta": {"type": "string", "description": "Ruta del fichero a escribir."},
            "contenido_nuevo": {"type": "string", "description": "Contenido nuevo a guardar tras confirmación."},
            "raices_permitidas": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Lista opcional de carpetas raíz autorizadas.",
            },
        },
        "required": ["ruta", "contenido_nuevo"],
    },
)

SPEC_ORGANIZAR = ToolSpec(
    name="ordenador_local_organizar_archivos",
    description=(
        "Propone mover o renombrar un conjunto de ficheros dentro de carpetas autorizadas. "
        "Queda pendiente hasta que el titular confirme la acción."
    ),
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "movimientos": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "origen": {"type": "string"},
                        "destino": {"type": "string"},
                    },
                    "required": ["origen", "destino"],
                },
                "description": "Pares {origen, destino} dentro de las carpetas autorizadas.",
            },
            "raices_permitidas": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Lista opcional de carpetas raíz autorizadas.",
            },
        },
        "required": ["movimientos"],
    },
)


class ModuloOrdenadorLocal:
    clave = CLAVE
    nombre = "Ordenador local"
    descripcion = (
        "Inspección, lectura, vistas previas diff y organización segura de archivos y carpetas locales del equipo "
        "bajo rutas autorizadas y confirmación explícita para cualquier escritura o movimiento."
    )
    instrucciones = (
        "Eres el especialista de ordenador local (`ordenador_local`). "
        "Opera únicamente sobre las carpetas autorizadas (`ordenador_local_raices_permitidas`). "
        "Usa `ordenador_local_listar_directorio` y `ordenador_local_leer_fichero` para inspeccionar, "
        "`ordenador_local_preparar_edicion` para mostrar un diff antes de modificar, y "
        "`ordenador_local_aplicar_edicion` u `ordenador_local_organizar_archivos` para dejar lista la acción "
        "pendiente de confirmación del titular."
    )
    hechos: tuple[HechoModulo, ...] = (
        HechoModulo(
            nombre="ordenador_local_raices_permitidas",
            tipo="json",
            etiqueta="Carpetas locales autorizadas",
            descripcion="Lista de rutas absolutas donde el asistente puede leer u organizar archivos.",
        ),
    )
    fuentes: tuple[FuenteModulo, ...] = ()
    herramientas: tuple[HerramientaModulo, ...] = (
        HerramientaModulo(
            spec=SPEC_LISTAR,
            ejecutar=lambda a, c: _delegar_operacion("listar_directorio", a, c),
            efecto="lectura",
        ),
        HerramientaModulo(
            spec=SPEC_LEER,
            ejecutar=lambda a, c: _delegar_operacion("leer_fichero", a, c),
            efecto="lectura",
        ),
        HerramientaModulo(
            spec=SPEC_PREPARAR_EDICION,
            ejecutar=lambda a, c: _delegar_operacion("preparar_edicion", a, c),
            efecto="prepara",
        ),
        HerramientaModulo(
            spec=SPEC_APLICAR_EDICION,
            ejecutar=lambda a, c: _delegar_operacion("aplicar_edicion", a, c, confirmada=True),
            efecto="actua",
        ),
        HerramientaModulo(
            spec=SPEC_ORGANIZAR,
            ejecutar=lambda a, c: _delegar_operacion("organizar_archivos", a, c, confirmada=True),
            efecto="actua",
        ),
    )
    ganchos = Ganchos(
        agente=GanchosAgente(especialista=True),
        capacidades=(CLAVE,),
        declaracion=Declaracion(
            capacidades=(
                "Explora, lee y organiza archivos locales bajo carpetas autorizadas con confirmación para escrituras.",
            ),
        ),
    )

    def avisos(self, _contexto: ContextoModulo) -> list[AvisoModulo]:
        return []


MODULO = ModuloOrdenadorLocal()

__all__ = ["MODULO", "ModuloOrdenadorLocal"]
