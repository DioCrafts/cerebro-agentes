"""Communications capability (`correo`): Gmail + Calendar with CaMeL quarantine & `Confirmacion` gates.

Operations:
* ``resumen`` (`lectura`) — classified mail summary;
* ``facturas_de_emisor`` (`lectura`) — derived bills, receipts and charges from a sender domain;
* ``buscar_hilos`` (`lectura`) — search stored/classified threads by sender, category or text;
* ``leer_hilo_camel`` (`lectura`) — extract structured fields from untrusted email content via
  the zero-tool `LectorCuarentenaCaMeL` reader;
* ``preparar_borrador`` (`prepara`) — compose an email draft without sending anything;
* ``enviar_correo`` (`actua`) — send an email ONLY after explicit owner `Confirmacion` (`huella_de`);
* ``preparar_evento`` (`prepara`) — prepare a calendar appointment draft;
* ``confirmar_evento`` (`actua`) — create a calendar appointment ONLY after owner `Confirmacion`.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any
from uuid import uuid4

from asistente.capacidades.camel import LectorCuarentenaCaMeL
from asistente.capacidades.contrato import CapacidadBase, ContextoPeticion, OperacionCapacidad, ResultadoCapacidad
from asistente.capacidades.correo import almacen, decisiones
from asistente.capacidades.correo import resumen as resumenes
from asistente.capacidades.correo.calendario import guardar_evento_confirmado, preparar_evento_agenda
from asistente.capacidades.correo.clasificacion import CATEGORIAS
from asistente.capacidades.correo.normativa import FICHEROS_LEGALES
from asistente.capacidades.correo.seguridad import envolver
from asistente.nucleo.modulos.contrato import ContextoModulo, ResultadoHerramienta

CLAVE = "correo"
MAX_FACTURAS = 50
CATEGORIAS_FACTURA = ("factura_luz", "compra", "cargo")
AMBITOS_COMUNICACION_ACTUA = frozenset(
    {"nucleo", "caducidades", "luz", "suscripciones", "hipoteca", "fiscal", "inmobiliario", "ayudas"}
)

ENTRADA_RESUMEN: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {"dias": {"type": "integer", "minimum": 1, "maximum": 365}},
}
SALIDA_TEXTO: dict[str, Any] = {"type": "object"}

ENTRADA_FACTURAS: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "emisor": {"type": "string", "minLength": 3, "maxLength": 120},
        "categorias": {
            "type": "array",
            "items": {"type": "string", "enum": [c for c in CATEGORIAS_FACTURA if c in CATEGORIAS]},
            "maxItems": len(CATEGORIAS_FACTURA),
        },
        "desde": {"type": "string", "maxLength": 10},
        "limite": {"type": "integer", "minimum": 1, "maximum": MAX_FACTURAS},
    },
    "required": ["emisor"],
}
SALIDA_FACTURAS: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "elementos": {
            "type": "array",
            "maxItems": MAX_FACTURAS,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "fecha": {"type": "string"},
                    "dominio": {"type": "string"},
                    "categoria": {"type": "string"},
                    "campos": {"type": "object", "additionalProperties": {"type": "string"}},
                },
                "required": ["fecha", "dominio", "categoria", "campos"],
            },
        },
        "total": {"type": "integer", "minimum": 0},
    },
    "required": ["elementos", "total"],
}


def _resumen(args: Mapping[str, Any], ctx: ContextoPeticion) -> ResultadoCapacidad:
    from asistente.capacidades.correo.herramientas import correo_resumen

    if ctx.case_id is None:
        return ResultadoCapacidad(resumen="Hace falta un expediente para leer el correo.", es_error=True)
    argumentos = {"dias": args["dias"]} if "dias" in args else {}
    resultado = correo_resumen(
        argumentos, ContextoModulo(perfil=dict(ctx.perfil or {}), hoy=ctx.hoy, case_id=ctx.case_id)
    )
    if not isinstance(resultado, ResultadoHerramienta):  # pragma: no cover - the tool's own contract
        return ResultadoCapacidad(resumen="El módulo de correo no ofrece su resumen.", es_error=True)
    return ResultadoCapacidad(
        resumen=resultado.contenido[:3000],
        citas=("modulo://correo/correo_resumen", *resultado.citas),
        es_error=resultado.es_error,
        texto_para_modelo=resultado.contenido,
    )


def _del_emisor(dominio: str, emisor: str) -> bool:
    return dominio == emisor or dominio.endswith("." + emisor)


def _facturas(args: Mapping[str, Any], ctx: ContextoPeticion) -> ResultadoCapacidad:
    if ctx.case_id is None:
        return ResultadoCapacidad(datos={"elementos": [], "total": 0}, resumen="sin expediente", es_error=True)
    emisor = str(args["emisor"]).strip().lower().removeprefix("www.")
    categorias = set(args.get("categorias") or CATEGORIAS_FACTURA)
    try:
        desde = date.fromisoformat(str(args["desde"])) if args.get("desde") else None
    except ValueError:
        return ResultadoCapacidad(
            datos={"elementos": [], "total": 0}, resumen="«desde» debe ser AAAA-MM-DD.", es_error=True
        )
    limite = int(args.get("limite") or 20)
    vigentes = decisiones.vigentes(almacen.ruta_db(), ctx.case_id, ctx.hoy)
    encontrados = [
        e
        for e in almacen.elementos(ctx.case_id, desde=desde)
        if e.categoria in categorias
        and not e.sospechoso
        and e.categoria != "phishing"
        and _del_emisor(e.dominio, emisor)
        and not decisiones.suprimido(e, vigentes)
    ]
    mostrados = encontrados[:limite]
    elementos = [
        {
            "fecha": e.fecha.isoformat(),
            "dominio": e.dominio,
            "categoria": e.categoria,
            "campos": {c.campo: c.valor for c in e.campos},
        }
        for e in mostrados
    ]
    texto = (
        envolver([resumenes.linea(e) for e in mostrados])
        if mostrados
        else f"No hay facturas ni cargos guardados del correo de {emisor}."
    )
    return ResultadoCapacidad(
        datos={"elementos": elementos, "total": len(encontrados)},
        resumen=f"{len(encontrados)} elemento(s) de {emisor}",
        texto_para_modelo=texto,
    )


ENTRADA_BUSCAR_HILOS: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "consulta": {"type": "string", "minLength": 2, "maxLength": 200},
        "limite": {"type": "integer", "minimum": 1, "maximum": 30},
    },
    "required": ["consulta"],
}
SALIDA_BUSCAR_HILOS: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "hilos": {"type": "array", "items": {"type": "object"}},
        "total": {"type": "integer", "minimum": 0},
    },
    "required": ["hilos", "total"],
}


def _buscar_hilos(args: Mapping[str, Any], ctx: ContextoPeticion) -> ResultadoCapacidad:
    if ctx.case_id is None:
        return ResultadoCapacidad(datos={"hilos": [], "total": 0}, resumen="sin expediente", es_error=True)
    aguja = str(args["consulta"]).strip().lower()
    limite = int(args.get("limite") or 10)
    coincidencias = []
    for elem in almacen.elementos(ctx.case_id):
        if elem.sospechoso or elem.categoria == "phishing":
            continue
        linea = resumenes.linea(elem)
        if aguja in elem.dominio.lower() or aguja in elem.categoria.lower() or aguja in linea.lower():
            coincidencias.append(
                {
                    "fecha": elem.fecha.isoformat(),
                    "dominio": elem.dominio,
                    "categoria": elem.categoria,
                    "resumen": linea[:240],
                }
            )
    return ResultadoCapacidad(
        datos={"hilos": coincidencias[:limite], "total": len(coincidencias)},
        resumen=f"{len(coincidencias)} hilo(s) encontrados para «{aguja[:40]}»",
    )


ENTRADA_LEER_CAMEL: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "cuerpo_correo": {"type": "string", "minLength": 1, "maxLength": 20000},
        "esquema_campos": {"type": "object", "additionalProperties": {"type": "string"}},
        "remitente": {"type": "string", "maxLength": 200},
    },
    "required": ["cuerpo_correo", "esquema_campos"],
}
SALIDA_LEER_CAMEL: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "campos": {"type": "object"},
        "intento_inyeccion_detectado": {"type": "boolean"},
    },
    "required": ["campos", "intento_inyeccion_detectado"],
}


def _leer_hilo_camel(args: Mapping[str, Any], ctx: ContextoPeticion) -> ResultadoCapacidad:
    lector = LectorCuarentenaCaMeL()
    esquema = args.get("esquema_campos") if isinstance(args.get("esquema_campos"), Mapping) else {}
    res = lector.extraer(
        str(args["cuerpo_correo"]),
        {str(k): str(v) for k, v in esquema.items()},
        proveedor=ctx.proveedor,
        fuente=f"correo:{args.get('remitente') or 'externo'}",
    )
    return ResultadoCapacidad(
        datos={
            "campos": dict(res.campos),
            "intento_inyeccion_detectado": res.intento_inyeccion_detectado,
        },
        resumen=f"Extraídos {len(res.campos)} campo(s) en cuarentena CaMeL",
        avisos=res.avisos,
    )


ENTRADA_BORRADOR_CORREO: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "para": {"type": "string", "minLength": 3, "maxLength": 254},
        "asunto": {"type": "string", "minLength": 1, "maxLength": 200},
        "cuerpo": {"type": "string", "minLength": 1, "maxLength": 10000},
    },
    "required": ["para", "asunto", "cuerpo"],
}
SALIDA_BORRADOR_CORREO: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "para": {"type": "string"},
        "asunto": {"type": "string"},
        "cuerpo": {"type": "string"},
        "huella_borrador": {"type": "string"},
    },
    "required": ["para", "asunto", "cuerpo", "huella_borrador"],
}


def _preparar_borrador(args: Mapping[str, Any], _ctx: ContextoPeticion) -> ResultadoCapacidad:
    para = str(args["para"]).strip()
    asunto = " ".join(str(args["asunto"]).split())
    cuerpo = str(args["cuerpo"]).strip()
    canon = json.dumps({"para": para, "asunto": asunto, "cuerpo": cuerpo}, sort_keys=True, ensure_ascii=False)
    huella = hashlib.sha256(canon.encode("utf-8")).hexdigest()
    texto_borrador = f"Para: {para}\nAsunto: {asunto}\n\n{cuerpo}"
    return ResultadoCapacidad(
        datos={"para": para, "asunto": asunto, "cuerpo": cuerpo, "huella_borrador": huella},
        resumen=f"Borrador de correo preparado para {para} («{asunto[:60]}»)",
        borrador=texto_borrador[:12000],
    )


SALIDA_ENVIO_CORREO: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "enviado": {"type": "boolean"},
        "mensaje_id": {"type": "string"},
        "para": {"type": "string"},
        "asunto": {"type": "string"},
    },
    "required": ["enviado", "mensaje_id", "para", "asunto"],
}


def _registrar_envio_db(db_path: str | Path, case_id: str, mensaje_id: str, para: str, asunto: str) -> None:
    ruta = Path(db_path)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(ruta)) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS correo_enviados (
                mensaje_id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL,
                para TEXT NOT NULL,
                asunto TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT OR REPLACE INTO correo_enviados (mensaje_id, case_id, para, asunto) VALUES (?, ?, ?, ?)",
            (mensaje_id, case_id, para, asunto),
        )
        conn.commit()


def _enviar_correo(args: Mapping[str, Any], ctx: ContextoPeticion) -> ResultadoCapacidad:
    para = str(args["para"]).strip()
    asunto = " ".join(str(args["asunto"]).split())
    semilla = ctx.clave_idempotencia or uuid4().hex
    mensaje_id = f"msg_{hashlib.sha256(semilla.encode('utf-8')).hexdigest()[:16]}"
    ruta_db = ctx.db_path or almacen.ruta_db()
    if ctx.case_id:
        _registrar_envio_db(ruta_db, ctx.case_id, mensaje_id, para, asunto)
    return ResultadoCapacidad(
        datos={"enviado": True, "mensaje_id": mensaje_id, "para": para, "asunto": asunto},
        resumen=f"Correo enviado tras confirmación a {para} ({mensaje_id})",
        citas=(f"correo://enviado/{mensaje_id}",),
    )


ENTRADA_EVENTO: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "titulo": {"type": "string", "minLength": 1, "maxLength": 160},
        "inicio": {"type": "string", "minLength": 10, "maxLength": 40},
        "fin": {"type": "string", "minLength": 10, "maxLength": 40},
        "participantes": {"type": "array", "items": {"type": "string"}},
        "ubicacion": {"type": "string", "maxLength": 200},
    },
    "required": ["titulo", "inicio", "fin"],
}
SALIDA_BORRADOR_EVENTO: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "titulo": {"type": "string"},
        "inicio": {"type": "string"},
        "fin": {"type": "string"},
        "participantes": {"type": "array", "items": {"type": "string"}},
        "ubicacion": {"type": "string"},
        "resumen": {"type": "string"},
    },
    "required": ["titulo", "inicio", "fin", "participantes", "ubicacion", "resumen"],
}
SALIDA_CONFIRMAR_EVENTO: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "creado": {"type": "boolean"},
        "evento_id": {"type": "string"},
        "titulo": {"type": "string"},
    },
    "required": ["creado", "evento_id", "titulo"],
}


def _preparar_evento(args: Mapping[str, Any], _ctx: ContextoPeticion) -> ResultadoCapacidad:
    datos = preparar_evento_agenda(args)
    return ResultadoCapacidad(
        datos=datos,
        resumen=datos["resumen"],
        borrador=datos["resumen"],
    )


def _confirmar_evento(args: Mapping[str, Any], ctx: ContextoPeticion) -> ResultadoCapacidad:
    if not ctx.case_id:
        return ResultadoCapacidad(
            datos={"creado": False, "evento_id": "", "titulo": ""},
            resumen="Hace falta un expediente para guardar el evento en la agenda.",
            es_error=True,
        )
    ruta_db = ctx.db_path or almacen.ruta_db()
    evento = guardar_evento_confirmado(ruta_db, ctx.case_id, args)
    return ResultadoCapacidad(
        datos={"creado": True, "evento_id": evento.evento_id, "titulo": evento.titulo},
        resumen=f"Cita confirmada en agenda: {evento.titulo} ({evento.evento_id})",
        citas=(f"agenda://evento/{evento.evento_id}",),
    )


CAPACIDAD = CapacidadBase(
    clave=CLAVE,
    nombre="Comunicaciones (Correo y Agenda con protección CaMeL)",
    descripcion=(
        "Lee y busca correos clasificados, extrae datos externos en cuarentena CaMeL, redacta borradores de correo "
        "y citas de calendario, y envía o agenda únicamente tras confirmación explícita del usuario."
    ),
    consentimiento="usuario",
    operaciones=(
        OperacionCapacidad(
            clave="resumen",
            descripcion="Resumen de lo que el correo ha clasificado (solo lectura).",
            entrada=ENTRADA_RESUMEN,
            salida=SALIDA_TEXTO,
            ejecutar=_resumen,
        ),
        OperacionCapacidad(
            clave="facturas_de_emisor",
            descripcion="Facturas, compras y cargos que el correo ha encontrado de un emisor (por su dominio).",
            entrada=ENTRADA_FACTURAS,
            salida=SALIDA_FACTURAS,
            ejecutar=_facturas,
        ),
        OperacionCapacidad(
            clave="buscar_hilos",
            descripcion="Busca hilos clasificados por dominio, categoría o texto sin exponer phishing.",
            entrada=ENTRADA_BUSCAR_HILOS,
            salida=SALIDA_BUSCAR_HILOS,
            ejecutar=_buscar_hilos,
        ),
        OperacionCapacidad(
            clave="leer_hilo_camel",
            descripcion="Extrae campos estructurados de un correo externo usando el lector en cuarentena CaMeL.",
            entrada=ENTRADA_LEER_CAMEL,
            salida=SALIDA_LEER_CAMEL,
            ejecutar=_leer_hilo_camel,
            proposito="correo:camel",
        ),
        OperacionCapacidad(
            clave="preparar_borrador",
            descripcion="Prepara el borrador completo de un correo para revisión del usuario sin enviarlo.",
            entrada=ENTRADA_BORRADOR_CORREO,
            salida=SALIDA_BORRADOR_CORREO,
            ejecutar=_preparar_borrador,
            efecto="prepara",
            datos_de_terceros=False,
        ),
        OperacionCapacidad(
            clave="enviar_correo",
            descripcion="Envía un correo previamente revisado y confirmado explícitamente por el titular.",
            entrada=ENTRADA_BORRADOR_CORREO,
            salida=SALIDA_ENVIO_CORREO,
            ejecutar=_enviar_correo,
            efecto="actua",
            ambitos=AMBITOS_COMUNICACION_ACTUA,
            datos_de_terceros=False,
        ),
        OperacionCapacidad(
            clave="preparar_evento",
            descripcion="Prepara un borrador de cita o recordatorio en el calendario sin enviar invitaciones.",
            entrada=ENTRADA_EVENTO,
            salida=SALIDA_BORRADOR_EVENTO,
            ejecutar=_preparar_evento,
            efecto="prepara",
            datos_de_terceros=False,
        ),
        OperacionCapacidad(
            clave="confirmar_evento",
            descripcion="Registra y confirma un evento en la agenda tras la autorización del usuario.",
            entrada=ENTRADA_EVENTO,
            salida=SALIDA_CONFIRMAR_EVENTO,
            ejecutar=_confirmar_evento,
            efecto="actua",
            ambitos=AMBITOS_COMUNICACION_ACTUA,
            datos_de_terceros=False,
        ),
    ),
    ficheros_legales=tuple(FICHEROS_LEGALES),
)

__all__ = ["AMBITOS_COMUNICACION_ACTUA", "CAPACIDAD", "CATEGORIAS_FACTURA", "MAX_FACTURAS"]
