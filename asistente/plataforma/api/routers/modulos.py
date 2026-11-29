"""Household modules: what each one is, who has it on, and the actions waiting for confirmation.

* ``GET /modulos`` — every module the operator offers, with its facts (for the profile form), its tools
  and its sources, and whether it is on for the caller.
* ``PUT /me/modulos/{clave}`` — the user switches a module on or off (accounts only). Switching off stops
  its specialist and its notices at once, removes its notices and rejects its pending actions; with
  ``borrar_datos`` its facts also leave every case of the user (and the audit trail).
* ``GET /acciones?case_id=…`` — the actions the specialists prepared for a case.
* ``GET /propuestas?case_id=…`` — tax facts a module can fill in (``modulos/puentes.py``), for the user to accept.
* ``POST /acciones/{id}/confirmar`` / ``/rechazar`` — only the owner of the case decides; an action runs at
  most once, and only while its module is still on.
* ``POST /modulos/{clave}/herramientas/{nombre}`` — the user runs one of an active module's tools from the UI
  (e.g. saving a purchase); a tool that acts outside the app still only becomes a pending action.
* ``POST /modulos/{clave}/documento`` — a module that reads documents (``Ganchos.documentos``, contract v2 in
  ``modulos/ganchos.py``; v1 ``leer_documento`` through the adapter) PROPOSES data from an upload; nothing is
  stored. Same consent as the tax document reader.

The document hook: ``documentos.leer(provider, *, filename, data)`` returning ``{"campos": [{"campo", "valor",
"evidencia"…}], "avisos": […], "descartados": […]}`` (a pydantic model is accepted), and
``documentos.herramienta_destino``, the tool the confirmed fields are passed to as ``{campo: valor}``. No module
is told apart by its key: an always-on module (``Ganchos.obligatorio``) cannot be switched off, and a module's
direct tools (``GanchosAgente.directas``) run only inside the central agent. ``GET /modulos`` lists the domains
and the modules that are the chat front of a capability (``capacidad``); ``GET /capacidades`` lists capabilities.

Built by :func:`build_router` with the stores passed in (see ``api.py``), like the auth router.
The module deliberately has no ``from __future__ import annotations`` (FastAPI resolves the local aliases).
"""

from collections.abc import Callable
from datetime import UTC, datetime
import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from asistente.capacidades.documentos.lectura import DocumentoNoLegibleError, decode_upload
from asistente.nucleo.agent.providers.base import LLMProvider, ProviderError
from asistente.nucleo.eventos import emitir_cambio_modulo
from asistente.nucleo.gemelo.almacen import AlmacenGemelo
from asistente.nucleo.memoria.almacen import almacen, tabla_existe
from asistente.nucleo.memoria.servicio import desde_accion
from asistente.nucleo.modulos.acciones import AccionPendiente, AccionStore, completar_accion, preparar
from asistente.nucleo.modulos.contrato import ContextoModulo, Modulo, ResultadoHerramienta
from asistente.nucleo.modulos.ganchos import directas_de, ganchos_de, obligatorio
from asistente.nucleo.modulos.perfil import HechoInvalidoError, perfil_de, registrar_hechos_de_modulo
from asistente.nucleo.modulos.preferencias import EstadoModulo, estado_para_usuario, modulos_activos_para_caso
from asistente.nucleo.modulos.registro import registro
from asistente.nucleo.proactive.bandeja import kind_de
from asistente.nucleo.proactive.jobs import hoy_en_espana
from asistente.nucleo.proactive.store import NotificationStore
from asistente.plataforma.api.security import require_api_key
from asistente.plataforma.auth.deps import CONSENT_DOCUMENTS_DETAIL, CaseAccess, get_case_access, require_session
from asistente.plataforma.auth.store import AuthStore

logger = logging.getLogger(__name__)


class HechoInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str
    tipo: str
    etiqueta: str
    descripcion: str
    sensible: bool


class HerramientaInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str
    efecto: str
    descripcion: str
    # The tool takes a whole file (``contenido`` text or ``contenido_base64``): the UI offers an upload that
    # goes straight to the tool, never through the model.
    acepta_fichero: bool = False


class FuenteInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    identificador: str
    descripcion: str
    url: str


class ModuloInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clave: str
    nombre: str
    descripcion: str
    activo: bool
    # The tax module cannot be switched off.
    obligatorio: bool
    # True when the user chose (False: the default applies).
    elegido: bool
    elegido_el: datetime | None = None
    hechos: list[HechoInfo] = Field(default_factory=list)
    herramientas: list[HerramientaInfo] = Field(default_factory=list)
    fuentes: list[FuenteInfo] = Field(default_factory=list)
    # The module reads uploaded documents (``Ganchos.documentos``) and where the fields go.
    lee_documentos: bool = False
    herramienta_de_documento: str | None = None
    # The key of the capability this module is the chat front of (``correo``, ``navegador``); None: a domain.
    capacidad: str | None = None


class ModulosResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # False without accounts: the operator's defaults apply and nobody can switch modules here.
    configurable: bool
    modulos: list[ModuloInfo]


class ModuloUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activo: bool
    # Only when switching off: also erase the module's facts from every case of the user.
    borrar_datos: bool = False


class EjecucionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1)
    argumentos: dict[str, Any] = Field(default_factory=dict)


class ResultadoInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contenido: str
    resumen: str
    es_error: bool
    citas: list[str] = Field(default_factory=list)


class EjecucionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # None when the tool acts outside the app: it became a pending action instead.
    resultado: ResultadoInfo | None = None
    accion: AccionPendiente | None = None
    # True when the tool wrote facts to the case.
    case_updated: bool = False


class DocumentoModuloRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1)
    filename: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=1)


class DocumentoModuloResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    modulo: str
    herramienta_destino: str | None
    propuesta: dict[str, Any]


class PropuestaInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str
    valor: float
    titulo: str
    explicacion: str
    modulo: str
    desglose: dict[str, str] = Field(default_factory=dict)


class PropuestasResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    propuestas: list[PropuestaInfo]


class AccionesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    acciones: list[AccionPendiente]


def _info(estado: EstadoModulo) -> ModuloInfo:
    modulo = estado.modulo
    return ModuloInfo(
        clave=modulo.clave,
        nombre=modulo.nombre,
        descripcion=modulo.descripcion,
        activo=estado.activo,
        obligatorio=estado.obligatorio,
        elegido=estado.elegido,
        elegido_el=estado.cuando,
        hechos=[
            HechoInfo(nombre=h.nombre, tipo=h.tipo, etiqueta=h.etiqueta, descripcion=h.descripcion, sensible=h.sensible)
            for h in modulo.hechos
        ],
        herramientas=[
            HerramientaInfo(
                nombre=h.spec.name,
                efecto=h.efecto,
                descripcion=h.spec.description,
                acepta_fichero=_acepta_fichero(h.spec.input_schema),
            )
            for h in modulo.herramientas
        ],
        fuentes=[
            FuenteInfo(identificador=f.identificador, descripcion=f.descripcion, url=f.url) for f in modulo.fuentes
        ],
        lee_documentos=ganchos_de(modulo).documentos is not None,
        herramienta_de_documento=_herramienta_de_documento(modulo),
        capacidad=_capacidad_de(modulo),
    )


def _acepta_fichero(schema: Any) -> bool:
    propiedades = schema.get("properties") if isinstance(schema, dict) else None
    return isinstance(propiedades, dict) and bool({"contenido", "contenido_base64"} & set(propiedades))


def _herramienta_de_documento(modulo: Modulo) -> str | None:
    documentos = ganchos_de(modulo).documentos
    nombre = documentos.herramienta_destino if documentos is not None else None
    if not isinstance(nombre, str) or nombre not in {h.spec.name for h in modulo.herramientas}:
        return None
    return nombre


def _capacidad_de(modulo: Modulo) -> str | None:
    """The capability whose chat front this module is (same key), or None for a domain."""
    try:
        from asistente.capacidades.registro import registro as registro_capacidades

        return modulo.clave if modulo.clave in registro_capacidades() else None
    except Exception:  # the capability registry never breaks the module list
        logger.warning("could not read the capability registry", exc_info=True)
        return None


def build_router(
    *,
    get_case_store: Callable[[], AlmacenGemelo],
    get_notification_store: Callable[[], NotificationStore],
    get_accion_store: Callable[..., AccionStore],
    get_document_provider: Callable[..., LLMProvider] | None = None,
) -> APIRouter:
    router = APIRouter()
    case_store_dep = Annotated[AlmacenGemelo, Depends(get_case_store)]
    notification_store_dep = Annotated[NotificationStore, Depends(get_notification_store)]
    accion_store_dep = Annotated[AccionStore, Depends(get_accion_store)]
    access_dep = Annotated[CaseAccess, Depends(get_case_access)]

    def _respuesta(access: CaseAccess) -> ModulosResponse:
        user_id = access.user.id if access.user is not None else None
        estados = estado_para_usuario(user_id, access.store)
        return ModulosResponse(configurable=access.user is not None, modulos=[_info(e) for e in estados])

    @router.get(
        "/modulos", response_model=ModulosResponse, dependencies=[Depends(require_api_key), Depends(require_session)]
    )
    def get_modulos(access: access_dep) -> ModulosResponse:
        return _respuesta(access)

    @router.put("/me/modulos/{clave}", response_model=ModulosResponse, dependencies=[Depends(require_api_key)])
    def put_modulo(
        clave: str,
        payload: ModuloUpdate,
        cases: case_store_dep,
        notifications: notification_store_dep,
        acciones: accion_store_dep,
        access: access_dep,
    ) -> ModulosResponse:
        if access.user is None or access.store is None:
            raise HTTPException(
                status_code=404,
                detail="Sin cuentas de usuario, los módulos los activa el operador del servicio.",
            )
        user, auth = access.user, access.store
        estados = {e.modulo.clave: e for e in estado_para_usuario(user.id, auth)}
        estado = estados.get(clave)
        if estado is None:
            raise HTTPException(status_code=404, detail="Ese módulo no existe o no está disponible.")
        if obligatorio(estado.modulo):
            raise HTTPException(
                status_code=409,
                detail=f"El módulo de {estado.modulo.nombre.lower()} es la base del asesor y no se desactiva.",
            )
        if payload.borrar_datos and payload.activo:
            raise HTTPException(status_code=422, detail="Solo se pueden borrar los datos de un módulo al desactivarlo.")
        if estado.activo != payload.activo or not estado.elegido:
            auth.record_module_choice(user.id, clave, payload.activo)
        if not payload.activo:
            nombres = {h.nombre for h in estado.modulo.hechos} if payload.borrar_datos else set()
            for case_id in auth.case_ids_of(user.id):
                # Derived data goes at once: its notices (rebuilt if switched on again) and its pending actions.
                notifications.remove_kind(case_id, kind_de(clave))
                acciones.rechazar_pendientes_de(case_id, clave)
                if nombres:
                    _borrar_hechos(cases, case_id, clave, nombres)
                    # The user's decisions about the module are its data too (asistente/nucleo/memoria).
                    if tabla_existe(cases.db_path):
                        almacen(cases.db_path).delete_where(case_id, modulo=clave)
                # What the module keeps outside the facts (``Ganchos.borrar_datos_de_caso``, modulos/ganchos.py).
                borrar_propios = ganchos_de(estado.modulo).borrar_datos_de_caso
                if payload.borrar_datos and borrar_propios is not None:
                    borrar_propios(case_id, cases.db_path)
        if estado.activo != payload.activo:  # event bus: wake the module now / cancel its scheduled wake-ups
            emitir_cambio_modulo(cases.db_path, auth.case_ids_of(user.id), clave, payload.activo)
        return _respuesta(access)

    @router.get("/acciones", response_model=AccionesResponse, dependencies=[Depends(require_api_key)])
    def get_acciones(
        case_id: str, cases: case_store_dep, acciones: accion_store_dep, access: access_dep
    ) -> AccionesResponse:
        """The actions of one case (``?case_id=``), newest first. Another user's case is a 404."""
        access.check(case_id)
        if cases.obtener(case_id) is None:
            raise HTTPException(status_code=404, detail="case not found")
        try:  # a confirmation whose process died half-way is shown as failed, never stuck «ejecutando»
            acciones.recuperar_atascadas()
        except Exception:
            logger.exception("stuck actions could not be recovered")
        return AccionesResponse(case_id=case_id, acciones=acciones.list(case_id))

    @router.get("/propuestas", response_model=PropuestasResponse, dependencies=[Depends(require_api_key)])
    def get_propuestas(case_id: str, cases: case_store_dep, access: access_dep) -> PropuestasResponse:
        """Tax facts the active modules can fill in (``?case_id=``). Nothing is written: the user accepts one
        through ``PUT /cases/{id}/facts/{nombre}``."""
        from dataclasses import asdict

        from asistente.nucleo.modulos.puentes import propuestas_para

        access.check(case_id)
        case = cases.obtener(case_id)
        if case is None:
            raise HTTPException(status_code=404, detail="case not found")
        propuestas = propuestas_para(case, modulos_activos_para_caso(case_id, access.store), hoy=hoy_en_espana())
        return PropuestasResponse(case_id=case_id, propuestas=[PropuestaInfo(**asdict(p)) for p in propuestas])

    def _accion_del_usuario(accion_id: str, acciones: AccionStore, access: CaseAccess) -> AccionPendiente:
        accion = acciones.get(accion_id)
        if accion is None:
            raise HTTPException(status_code=404, detail="action not found")
        # Somebody else's action reads exactly like one that does not exist.
        try:
            access.check(accion.case_id)
        except HTTPException as exc:
            raise HTTPException(status_code=404, detail="action not found") from exc
        return accion

    @router.post(
        "/acciones/{accion_id}/confirmar", response_model=AccionPendiente, dependencies=[Depends(require_api_key)]
    )
    def post_confirmar(
        accion_id: str, cases: case_store_dep, acciones: accion_store_dep, access: access_dep
    ) -> AccionPendiente:
        """The owner of the case confirms: the module's tool runs now, once."""
        accion = _accion_del_usuario(accion_id, acciones, access)
        return ejecutar_accion(
            accion, cases, acciones, access.store, user_id=access.user.id if access.user is not None else None
        )

    @router.post(
        "/acciones/{accion_id}/rechazar", response_model=AccionPendiente, dependencies=[Depends(require_api_key)]
    )
    def post_rechazar(
        accion_id: str, cases: case_store_dep, acciones: accion_store_dep, access: access_dep
    ) -> AccionPendiente:
        accion = _accion_del_usuario(accion_id, acciones, access)
        rechazada = acciones.transicion(accion_id, desde="pendiente", hacia="rechazada")
        if rechazada is None:
            raise HTTPException(status_code=409, detail="Esta acción ya se decidió.")
        # Remembered, so the specialist does not propose it again (asistente/nucleo/memoria; never raises).
        desde_accion(
            cases.db_path,
            case_id=accion.case_id,
            modulo=accion.modulo,
            herramienta=accion.herramienta,
            resumen=accion.resumen,
            decision="rechazo",
            user_id=access.user.id if access.user is not None else None,
        )
        cases.registrar_auditoria(
            accion.case_id,
            {
                "event_type": "accion_rechazada",
                "accion_id": accion_id,
                "modulo": accion.modulo,
                "herramienta": accion.herramienta,
            },
        )
        return rechazada

    def _modulo_activo(clave: str, case_id: str, access: CaseAccess, cases: AlmacenGemelo) -> Modulo:
        access.check(case_id)
        if cases.obtener(case_id) is None:
            raise HTTPException(status_code=404, detail="case not found")
        modulo = {m.clave: m for m in modulos_activos_para_caso(case_id, access.store)}.get(clave)
        if modulo is None:
            raise HTTPException(status_code=409, detail="Ese módulo no está activado para este expediente.")
        return modulo

    @router.post(
        "/modulos/{clave}/herramientas/{nombre}",
        response_model=EjecucionResponse,
        dependencies=[Depends(require_api_key)],
    )
    def post_herramienta(
        clave: str,
        nombre: str,
        payload: EjecucionRequest,
        cases: case_store_dep,
        acciones: accion_store_dep,
        access: access_dep,
    ) -> EjecucionResponse:
        """The user runs a module tool from the UI. Its facts are written (validated); acting tools only queue.

        This is also the upload path for files a module analyses (a bank statement as ``contenido`` or
        ``contenido_base64``): the file goes straight to the tool, never to the model, and only the names of
        the arguments are audited. What the tool derives is stored as its facts through ``registrar``.
        """
        modulo = _modulo_activo(clave, payload.case_id, access, cases)
        herramienta = next((h for h in modulo.herramientas if h.spec.name == nombre), None)
        # A direct tool runs only inside the central agent (it needs the run's evidence ledger and case).
        if herramienta is None or nombre in directas_de(modulo):
            raise HTTPException(status_code=404, detail="Ese módulo no tiene esa herramienta.")
        if herramienta.efecto == "actua":
            accion = acciones.add(
                preparar(
                    case_id=payload.case_id,
                    modulo=modulo,
                    herramienta=herramienta,
                    argumentos=payload.argumentos,
                    origen="usuario",
                )
            )
            return EjecucionResponse(accion=accion)
        case = cases.obtener(payload.case_id)
        assert case is not None
        escrito: dict[str, Any] = {"case": case, "cambiado": False}

        def registrar(valores: Any) -> None:
            escrito["case"] = registrar_hechos_de_modulo(escrito["case"], modulo, valores, fuente="user_edit")
            escrito["cambiado"] = True

        contexto = ContextoModulo(
            perfil=perfil_de(case),
            hoy=hoy_en_espana(),
            case_id=case.gemelo_id,
            registrar=registrar,
            gemelo=escrito["case"],
        )
        try:
            resultado = herramienta.ejecutar(dict(payload.argumentos), contexto)
            if not isinstance(resultado, ResultadoHerramienta):
                raise TypeError("la herramienta no devolvió un ResultadoHerramienta")
        except HechoInvalidoError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            logger.exception("module tool %s failed", nombre)
            raise HTTPException(status_code=500, detail=f"La herramienta falló: {type(exc).__name__}.") from exc
        guardado = bool(escrito["cambiado"]) and not resultado.es_error
        if guardado:
            cases.guardar(escrito["case"])
        # Only the argument NAMES: an uploaded file (a bank statement) must not be copied into the audit trail.
        cases.registrar_auditoria(
            payload.case_id,
            {
                "event_type": "module_tool_run_by_user",
                "modulo": clave,
                "herramienta": nombre,
                "argumentos_recibidos": sorted(payload.argumentos),
                "es_error": resultado.es_error,
            },
        )
        return EjecucionResponse(
            resultado=ResultadoInfo(
                contenido=resultado.contenido,
                resumen=resultado.resumen,
                es_error=resultado.es_error,
                citas=list(resultado.citas),
            ),
            case_updated=guardado,
        )

    def _sin_lector() -> LLMProvider:
        raise HTTPException(status_code=503, detail="El lector de documentos no está disponible.")

    @router.post(
        "/modulos/{clave}/documento", response_model=DocumentoModuloResponse, dependencies=[Depends(require_api_key)]
    )
    def post_documento(
        clave: str,
        payload: DocumentoModuloRequest,
        cases: case_store_dep,
        access: access_dep,
        provider: Annotated[LLMProvider, Depends(get_document_provider or _sin_lector)],
    ) -> DocumentoModuloResponse:
        """A module reads an uploaded document and PROPOSES data; nothing is stored, the file is not kept."""
        modulo = _modulo_activo(clave, payload.case_id, access, cases)
        if access.user is not None and access.store is not None:
            if not access.store.has_consent(access.user.id, "envio_documentos_a_proveedor_llm"):
                raise HTTPException(status_code=403, detail=CONSENT_DOCUMENTS_DETAIL)
        documentos = ganchos_de(modulo).documentos
        lector = documentos.leer if documentos is not None else None
        if lector is None:
            raise HTTPException(status_code=404, detail="Este módulo no lee documentos.")
        from asistente.plataforma.ops.consumo import PresupuestoAgotadoError, contexto_consumo

        try:
            data = decode_upload(payload.content_base64)
            with contexto_consumo(user_id=access.user.id if access.user else None, case_id=payload.case_id):
                propuesta = lector(provider, filename=payload.filename, data=data)
        except DocumentoNoLegibleError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except PresupuestoAgotadoError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except ProviderError as exc:
            # The provider's text goes to the log only (docs/seguridad.md, S-11).
            logger.error("module document reader failed (%s: %s)", type(exc).__name__, exc)
            raise HTTPException(
                status_code=503, detail="No se pudo leer el documento. Inténtalo de nuevo en unos minutos."
            ) from exc
        if isinstance(propuesta, BaseModel):
            datos: dict[str, Any] = propuesta.model_dump(mode="json")
        elif isinstance(propuesta, dict):
            datos = propuesta
        else:
            raise HTTPException(status_code=500, detail="El módulo devolvió una propuesta no válida.")
        cases.registrar_auditoria(
            payload.case_id,
            {
                "event_type": "module_document_read",
                "modulo": clave,
                "filename": payload.filename,
                "proposed_fields": [c.get("campo") for c in datos.get("campos", []) if isinstance(c, dict)],
            },
        )
        return DocumentoModuloResponse(
            modulo=clave, herramienta_destino=_herramienta_de_documento(modulo), propuesta=datos
        )

    return router


def ejecutar_accion(
    accion: AccionPendiente,
    cases: AlmacenGemelo,
    acciones: AccionStore,
    auth: AuthStore | None,
    *,
    user_id: str | None,
    evento: str = "accion_confirmada",
) -> AccionPendiente:
    """Run a pending action the owner allowed: confirmed by hand (``POST /acciones/{id}/confirmar``) or covered by a
    «no volver a preguntar» rule (asistente/plataforma/cuenta/reglas.py). Runs at most once, only while its module is
    on and still offers the tool; always leaves it decided. 409/404 as :class:`HTTPException`."""
    accion_id = accion.id
    if accion.estado != "pendiente":
        raise HTTPException(status_code=409, detail="Esta acción ya se decidió; no se puede ejecutar de nuevo.")
    case = cases.obtener(accion.case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="case not found")
    activos = {m.clave: m for m in modulos_activos_para_caso(accion.case_id, auth)}
    modulo = activos.get(accion.modulo)
    encontrada = registro().herramienta(accion.herramienta)
    if modulo is None or encontrada is None or encontrada[0].clave != modulo.clave:
        raise HTTPException(
            status_code=409,
            detail="El módulo de esta acción está desactivado o ya no la ofrece. No se ha hecho nada.",
        )
    herramienta = encontrada[1]
    # «prepara»: a draft whose writes were held because the turn had read third-party data.
    if herramienta.efecto not in ("actua", "prepara"):
        raise HTTPException(status_code=409, detail="Esta herramienta ya no es una acción. No se ha hecho nada.")
    if acciones.transicion(accion_id, desde="pendiente", hacia="ejecutando") is None:
        raise HTTPException(status_code=409, detail="Esta acción ya se decidió; no se puede ejecutar de nuevo.")

    valores_escritos: list[Any] = []
    escrito: dict[str, Any] = {"case": case}

    def registrar(valores: Any) -> None:
        # Validated now (an invalid fact fails the action); written by ``guardar`` on the case as it is then.
        escrito["case"] = registrar_hechos_de_modulo(escrito["case"], modulo, valores, fuente=f"modulo:{modulo.clave}")
        valores_escritos.append(valores)

    contexto = ContextoModulo(
        perfil=perfil_de(case), hoy=hoy_en_espana(), case_id=case.gemelo_id, registrar=registrar, gemelo=escrito["case"]
    )

    def ejecutar() -> tuple[str, bool]:
        try:
            resultado = herramienta.ejecutar(dict(accion.argumentos), contexto)
        except HechoInvalidoError as exc:
            return f"No se pudo completar: {exc}", True
        if not isinstance(resultado, ResultadoHerramienta):
            raise TypeError("la herramienta no devolvió un ResultadoHerramienta")
        return resultado.contenido, resultado.es_error

    def guardar() -> None:
        if not valores_escritos:
            return
        # Re-read on every attempt: another turn may have saved the case while the tool ran.
        actual = cases.obtener(accion.case_id)
        if actual is None:
            raise LookupError(accion.case_id)
        for valores in valores_escritos:
            actual = registrar_hechos_de_modulo(actual, modulo, valores, fuente=f"modulo:{modulo.clave}")
        cases.guardar(actual)

    # Always leaves the action decided, saving with retries on a version conflict (asistente/nucleo/modulos).
    final = completar_accion(acciones, accion_id, ejecutar=ejecutar, guardar=guardar)
    es_error = final.es_error
    if not es_error:  # remembered as done (asistente/nucleo/memoria; never raises)
        desde_accion(
            cases.db_path,
            case_id=accion.case_id,
            modulo=accion.modulo,
            herramienta=accion.herramienta,
            resumen=accion.resumen,
            decision="aceptacion",
            user_id=user_id,
        )
    auditado: dict[str, Any] = {
        "event_type": evento,
        "accion_id": accion_id,
        "modulo": accion.modulo,
        "herramienta": accion.herramienta,
        "argumentos": accion.argumentos,
        "estado": "fallida" if es_error else "ejecutada",
    }
    if final.regla_id:
        auditado["regla_id"] = final.regla_id
    cases.registrar_auditoria(accion.case_id, auditado)
    return final


_casos_por_ruta: dict[str, AlmacenGemelo] = {}


def ejecutar_por_regla(acciones: AccionStore, accion: AccionPendiente) -> None:
    """The executor of the «no volver a preguntar» rules (asistente/plataforma/cuenta/reglas.py): the action runs
    exactly as if its owner had confirmed it, audited as ``accion_confirmada_por_regla``."""
    from asistente.plataforma.auth.deps import auth_required, get_auth_store
    from asistente.plataforma.cuenta.expediente import owner_de_caso

    cases = _casos_por_ruta.get(acciones.db_path)
    if cases is None:
        cases = _casos_por_ruta.setdefault(acciones.db_path, AlmacenGemelo(acciones.db_path))
    ejecutar_accion(
        accion,
        cases,
        acciones,
        get_auth_store() if auth_required() else None,
        user_id=owner_de_caso(acciones.db_path, accion.case_id),
        evento="accion_confirmada_por_regla",
    )


def _borrar_hechos(cases: AlmacenGemelo, case_id: str, clave: str, nombres: set[str]) -> None:
    """Erase a module's facts from one case, and their values from its audit trail."""
    case = cases.obtener(case_id)
    if case is None:
        return
    borrados = sorted(f.name for f in case.facts if f.name in nombres)
    if not borrados:
        return
    cases.guardar(
        case.model_copy(
            update={"facts": [f for f in case.facts if f.name not in nombres], "updated_at": datetime.now(UTC)}
        )
    )
    redactados = sum(cases.redactar_hecho_auditoria(case_id, nombre) for nombre in borrados)
    cases.registrar_auditoria(
        case_id,
        {
            "event_type": "module_data_erased",
            "modulo": clave,
            "fact_names": borrados,
            "audit_events_redacted": redactados,
        },
    )
