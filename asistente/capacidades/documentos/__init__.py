"""Capability ``documentos``: read an uploaded document, and the paperwork of a procedure.

Operations (``capacidades/contrato.py``):

* ``extraer_texto`` (lectura, no model): the text of an upload, or that it must be read as an image;
* ``leer_campos`` (lectura, model purpose ``documentos``): the model reads the document with the CALLING
  DOMAIN's instructions and schema — once from the extracted text, or twice, independently, from a scan or a
  photo (see ``lectura.py``). It returns the raw readings and the text: checking every value against the literal
  passage it was read from stays the domain's job (``modulos/fiscal/documentos.py``,
  ``modulos/caducidades/ticket.py``), and nothing is saved;
* ``lista_de_comprobacion``, ``borrador`` (prepara: a draft the user sends), ``pedir_documento``: the paperwork
  of a long-running task (``tramites.py``).

No consent of its own (``consentimiento="ninguno"``): it only processes what the user hands over in that same
request; sending an upload to the model provider needs the user's consent, which the API checks before.
"""

from __future__ import annotations

import base64
from collections.abc import Mapping
import hashlib
import threading
from typing import Any

from asistente.capacidades.contrato import CapacidadBase, ContextoPeticion, OperacionCapacidad, ResultadoCapacidad
from asistente.conocimiento.arbol_documental import ArbolDocumental
from asistente.capacidades.documentos import lectura, tramites
from asistente.capacidades.documentos.lectura import (
    MAX_SCAN_PAGES,
    CeldaLayout,
    DocumentoEscaneadoError,
    DocumentoEstructurado,
    DocumentoNoLegibleError,
    TablaReconstruida,
    decode_upload,
    extract_text,
    extraer_documento_estructurado,
    normalizar_pasaje,
    reconstruir_layout_geometrico,
    tipo_de_imagen,
)

PROPOSITO = "documentos"

_FICHERO = {
    "nombre_fichero": {"type": "string", "minLength": 1, "maxLength": 255},
    "contenido_base64": {"type": "string", "minLength": 1},
}

ENTRADA_EXTRAER: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": _FICHERO,
    "required": ["nombre_fichero", "contenido_base64"],
}
SALIDA_EXTRAER: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "lectura": {"type": "string", "enum": ["texto", "imagen"]},
        "texto": {"type": "string"},
        "paginas": {"type": "integer", "minimum": 0},
        "tipo_medio": {"type": ["string", "null"]},
        "motor_layout": {"type": ["string", "null"]},
        "tablas": {"type": "array", "items": {"type": "object"}},
    },
    "required": ["lectura", "texto", "paginas"],
}

ENTRADA_LEER: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        **_FICHERO,
        "instrucciones": {"type": "string", "minLength": 1},
        "esquema": {"type": "object"},
        "nombre_esquema": {"type": "string", "minLength": 1, "maxLength": 64},
        "instrucciones_imagen": {"type": "string", "minLength": 1},
        "esquema_imagen": {"type": "object"},
        "nombre_esquema_imagen": {"type": "string", "minLength": 1, "maxLength": 64},
        "que_localizar": {"type": "string", "minLength": 1, "maxLength": 200},
        "max_caracteres": {"type": "integer", "minimum": 1},
        "max_paginas_escaneo": {"type": "integer", "minimum": 1, "maximum": MAX_SCAN_PAGES},
        "aviso_escaneo_largo": {"type": "string", "maxLength": 300},
    },
    "required": [
        "nombre_fichero",
        "contenido_base64",
        "instrucciones",
        "esquema",
        "nombre_esquema",
        "instrucciones_imagen",
        "esquema_imagen",
        "nombre_esquema_imagen",
        "que_localizar",
    ],
}
SALIDA_LEER: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "lectura": {"type": "string", "enum": ["texto", "imagen"]},
        "paginas": {"type": "integer", "minimum": 0},
        "texto": {"type": "string"},
        "motor_layout": {"type": "string"},
        "tablas": {"type": "array", "items": {"type": "object"}},
        "bloques_bbox": {"type": "array", "items": {"type": "object"}},
        "lecturas": {"type": "array", "items": {"type": "object"}, "maxItems": 1},
    },
    "required": ["lectura", "paginas", "texto", "lecturas"],
}


def contenido(data: bytes) -> str:
    """Bytes of an upload as the operations take them (base64)."""
    return base64.b64encode(data).decode("ascii")


def _extraer_texto(args: Mapping[str, Any], ctx: ContextoPeticion) -> ResultadoCapacidad:
    data = decode_upload(str(args["contenido_base64"]))
    nombre = str(args["nombre_fichero"])
    imagen = tipo_de_imagen(data)
    if imagen is not None:
        return ResultadoCapacidad(
            datos={
                "lectura": "imagen",
                "texto": "",
                "paginas": 1,
                "tipo_medio": imagen,
                "motor_layout": None,
                "tablas": [],
            },
            resumen="imagen",
        )
    try:
        doc = extraer_documento_estructurado(data, nombre)
    except DocumentoEscaneadoError as exc:
        return ResultadoCapacidad(
            datos={
                "lectura": "imagen",
                "texto": "",
                "paginas": exc.paginas,
                "tipo_medio": "application/pdf",
                "motor_layout": None,
                "tablas": [],
            },
            resumen="pdf escaneado",
        )
    return ResultadoCapacidad(
        datos={
            "lectura": "texto",
            "texto": doc.markdown,
            "paginas": doc.paginas,
            "tipo_medio": None,
            "motor_layout": doc.motor,
            "tablas": [t.a_dict() for t in doc.tablas],
        },
        resumen=f"{doc.paginas} páginas layout ({doc.motor}, {len(doc.tablas)} tablas)",
    )


def _leer_campos(args: Mapping[str, Any], ctx: ContextoPeticion) -> ResultadoCapacidad:
    if ctx.proveedor is None:
        raise DocumentoNoLegibleError("No hay un lector de documentos configurado en este servidor.")
    data = decode_upload(str(args["contenido_base64"]))
    leido = lectura.leer(
        ctx.proveedor,
        filename=str(args["nombre_fichero"]),
        data=data,
        instrucciones=str(args["instrucciones"]),
        esquema=dict(args["esquema"]),
        nombre_esquema=str(args["nombre_esquema"]),
        instrucciones_imagen=str(args["instrucciones_imagen"]),
        esquema_imagen=dict(args["esquema_imagen"]),
        nombre_esquema_imagen=str(args["nombre_esquema_imagen"]),
        que_localizar=str(args["que_localizar"]),
        max_caracteres=int(args["max_caracteres"]) if "max_caracteres" in args else None,
        max_paginas_escaneo=int(args.get("max_paginas_escaneo", MAX_SCAN_PAGES)),
        aviso_escaneo_largo=str(args["aviso_escaneo_largo"]) if "aviso_escaneo_largo" in args else None,
    )
    leido["lecturas"] = [raw if isinstance(raw, dict) else {} for raw in leido["lecturas"]]
    return ResultadoCapacidad(datos=leido, resumen=f"{len(leido['lecturas'])} lectura(s) de {leido['lectura']}")


_ARBOLES_LOCK = threading.Lock()
_ARBOLES_CACHE: dict[str, ArbolDocumental] = {}
_MAX_ARBOLES_CACHE = 64

ENTRADA_INDEXAR_ARBOL: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "texto": {"type": "string"},
        "nombre_fichero": {"type": "string", "minLength": 1, "maxLength": 255},
        "contenido_base64": {"type": "string", "minLength": 1},
        "titulo": {"type": "string", "maxLength": 200},
        "documento_id": {"type": "string", "maxLength": 64},
    },
}

SALIDA_INDEXAR_ARBOL: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "documento_id": {"type": "string"},
        "titulo": {"type": "string"},
        "total_secciones": {"type": "integer", "minimum": 0},
        "tabla_contenidos": {"type": "array", "items": {"type": "object"}},
    },
    "required": ["documento_id", "titulo", "total_secciones", "tabla_contenidos"],
}

ENTRADA_NAVEGAR_ARBOL: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "documento_id": {"type": "string", "maxLength": 64},
        "texto": {"type": "string"},
        "nombre_fichero": {"type": "string", "minLength": 1, "maxLength": 255},
        "contenido_base64": {"type": "string", "minLength": 1},
        "seccion_id": {"type": "string", "maxLength": 32},
        "consulta": {"type": "string", "maxLength": 300},
        "limite": {"type": "integer", "minimum": 1, "maximum": 20},
    },
}

SALIDA_NAVEGAR_ARBOL: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "documento_id": {"type": "string"},
        "secciones": {"type": "array", "items": {"type": "object"}},
    },
    "required": ["documento_id", "secciones"],
}


def _resolver_texto_arbol(args: Mapping[str, Any]) -> tuple[str, str]:
    texto_directo = args.get("texto")
    if isinstance(texto_directo, str) and texto_directo.strip():
        return texto_directo, str(args.get("titulo") or args.get("nombre_fichero") or "Documento")
    if args.get("contenido_base64") and args.get("nombre_fichero"):
        data = decode_upload(str(args["contenido_base64"]))
        nombre = str(args["nombre_fichero"])
        texto, _paginas = extract_text(data, nombre)
        return texto, str(args.get("titulo") or nombre)
    raise DocumentoNoLegibleError(
        "Debes proporcionar 'texto' o el par ('nombre_fichero', 'contenido_base64') para indexar el árbol documental."
    )


def _guardar_arbol(arbol: ArbolDocumental) -> None:
    with _ARBOLES_LOCK:
        if len(_ARBOLES_CACHE) >= _MAX_ARBOLES_CACHE and arbol.documento_id not in _ARBOLES_CACHE:
            primero = next(iter(_ARBOLES_CACHE))
            _ARBOLES_CACHE.pop(primero, None)
        _ARBOLES_CACHE[arbol.documento_id] = arbol


def _indexar_arbol(args: Mapping[str, Any], _ctx: ContextoPeticion) -> ResultadoCapacidad:
    texto, titulo = _resolver_texto_arbol(args)
    doc_id = str(args.get("documento_id") or "").strip() or (
        "doc_" + hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]
    )
    arbol = ArbolDocumental.desde_texto(texto, documento_id=doc_id, titulo=titulo)
    _guardar_arbol(arbol)
    toc = arbol.tabla_contenidos()
    return ResultadoCapacidad(
        datos={
            "documento_id": arbol.documento_id,
            "titulo": arbol.titulo,
            "total_secciones": len(arbol.secciones),
            "tabla_contenidos": toc,
        },
        resumen=f"árbol documental {arbol.documento_id}: {len(arbol.secciones)} secciones",
    )


def _navegar_arbol(args: Mapping[str, Any], _ctx: ContextoPeticion) -> ResultadoCapacidad:
    doc_id = str(args.get("documento_id") or "").strip()
    arbol: ArbolDocumental | None = None
    if doc_id:
        with _ARBOLES_LOCK:
            arbol = _ARBOLES_CACHE.get(doc_id)
    if arbol is None:
        texto, titulo = _resolver_texto_arbol(args)
        doc_id = doc_id or ("doc_" + hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16])
        arbol = ArbolDocumental.desde_texto(texto, documento_id=doc_id, titulo=titulo)
        _guardar_arbol(arbol)

    seccion_id = str(args.get("seccion_id") or "").strip()
    if seccion_id:
        nodo = arbol.leer_seccion(seccion_id)
        nodos = [nodo] if nodo is not None else []
    else:
        limite = int(args.get("limite", 5))
        nodos = arbol.localizar_secciones(str(args.get("consulta") or ""), limite=limite)

    secciones = [
        {
            "seccion_id": s.seccion_id,
            "nivel": s.nivel,
            "titulo": s.titulo,
            "contenido": s.contenido,
            "linea_inicio": s.linea_inicio,
            "linea_fin": s.linea_fin,
        }
        for s in nodos
    ]
    return ResultadoCapacidad(
        datos={"documento_id": arbol.documento_id, "secciones": secciones},
        resumen=f"{len(secciones)} sección(es) recuperada(s) de {arbol.documento_id}",
    )


OPERACIONES = (
    OperacionCapacidad(
        clave="extraer_texto",
        descripcion="Extrae el texto de un documento subido (o dice que hay que leerlo como imagen).",
        entrada=ENTRADA_EXTRAER,
        salida=SALIDA_EXTRAER,
        ejecutar=_extraer_texto,
    ),
    OperacionCapacidad(
        clave="leer_campos",
        descripcion=(
            "Lee un documento subido con las instrucciones del ámbito que lo pide (una lectura del texto, o dos "
            "independientes de un escaneo); el ámbito comprueba cada dato contra su pasaje literal."
        ),
        entrada=ENTRADA_LEER,
        salida=SALIDA_LEER,
        ejecutar=_leer_campos,
        proposito=PROPOSITO,
    ),
    OperacionCapacidad(
        clave="indexar_arbol",
        descripcion=(
            "Construye el índice jerárquico (ArbolDocumental) de un contrato, escritura, normativa o informe largo "
            "sin partir cláusulas a mitad de frase."
        ),
        entrada=ENTRADA_INDEXAR_ARBOL,
        salida=SALIDA_INDEXAR_ARBOL,
        ejecutar=_indexar_arbol,
        datos_de_terceros=True,
    ),
    OperacionCapacidad(
        clave="navegar_arbol",
        descripcion=(
            "Recupera secciones o cláusulas íntegras de un documento largo por `seccion_id` o consulta estructural."
        ),
        entrada=ENTRADA_NAVEGAR_ARBOL,
        salida=SALIDA_NAVEGAR_ARBOL,
        ejecutar=_navegar_arbol,
        datos_de_terceros=True,
    ),
    OperacionCapacidad(
        clave="lista_de_comprobacion",
        descripcion="Lista de lo que hay que tener a mano para un trámite.",
        entrada=tramites.ENTRADA_LISTA,
        salida=tramites.SALIDA_VACIA,
        ejecutar=tramites.lista_de_comprobacion,
        datos_de_terceros=False,
    ),
    OperacionCapacidad(
        clave="borrador",
        descripcion="Prepara un borrador de escrito para que el usuario lo revise y lo envíe él (nunca se envía).",
        entrada=tramites.ENTRADA_BORRADOR,
        salida=tramites.SALIDA_VACIA,
        ejecutar=tramites.borrador,
        efecto="prepara",
        datos_de_terceros=False,
    ),
    OperacionCapacidad(
        clave="pedir_documento",
        descripcion="Pide al usuario que tenga listo un documento.",
        entrada=tramites.ENTRADA_PEDIR,
        salida=tramites.SALIDA_VACIA,
        ejecutar=tramites.pedir_documento,
        datos_de_terceros=False,
    ),
)

CAPACIDAD = CapacidadBase(
    clave="documentos",
    nombre="Documentos",
    descripcion=(
        "Lee los documentos que subes (PDF, fotos, escaneos), construye árboles jerárquicos de contratos y escritos "
        "largos sin fragmentar cláusulas, y prepara listas de papeles y borradores."
    ),
    consentimiento="ninguno",
    operaciones=OPERACIONES,
)

__all__ = [
    "CAPACIDAD",
    "PROPOSITO",
    "DocumentoEscaneadoError",
    "DocumentoNoLegibleError",
    "contenido",
    "decode_upload",
    "extract_text",
    "normalizar_pasaje",
    "tipo_de_imagen",
]
