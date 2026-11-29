"""The account's inbox for «Hoy» (GET /cuenta/bandeja) and the promise of the account: a new conversation keeps all."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from asistente.nucleo.modulos.acciones import AccionPendiente, AccionStore
from asistente.nucleo.proactive.store import Notification, NotificationStore
from asistente.plataforma.cuenta import bandeja


def _aviso(case_id: str, key: str, *, vence: date | None = None) -> Notification:
    return Notification(
        case_id=case_id, kind="plazo", key=key, title=f"Aviso {key}", body="cuerpo", severity="aviso", due_date=vence
    )


def _accion(case_id: str, **extra: object) -> AccionPendiente:
    return AccionPendiente(
        case_id=case_id, modulo="agenda", herramienta="agenda_crear_recordatorio", resumen="Agenda — Crea.", **extra
    )


def test_una_conversacion_nueva_no_pierde_avisos_ni_pendientes(cliente, db: str) -> None:
    primera = cliente.post("/cases", json={"user_id": "u1", "periodo_fiscal": "2026"}).json()["gemelo_id"]
    avisos = NotificationStore(db)
    avisos.add(_aviso(primera, "renta", vence=date.today() + timedelta(days=10)))
    avisos.add(_aviso(primera, "novedad"))
    avisos.close()
    acciones = AccionStore(db)
    acciones.add(_accion(primera, origen="especialista", conversacion_id="conversacion-uno"))
    acciones.close()

    # «Nueva»: the frontend asks for a case again from a fresh conversation.
    segunda = cliente.post("/cases", json={"user_id": "u1", "periodo_fiscal": "2026"}).json()["gemelo_id"]
    assert segunda == primera
    assert len(cliente.get(f"/cases/{segunda}/notifications").json()["notifications"]) == 2
    assert len(cliente.get("/acciones", params={"case_id": segunda}).json()["acciones"]) == 1
    hoy = cliente.get("/cuenta/bandeja", params={"user_id": "u1"}).json()
    assert hoy["case_id"] == primera
    assert [v["conversacion_id"] for v in hoy["visto_bueno"]] == ["conversacion-uno"]
    assert [p["titulo"] for p in hoy["plazos"]] == ["Aviso renta"]
    assert [n["titulo"] for n in hoy["novedades"]] == ["Aviso novedad"]
    # Another person never sees it.
    otra = cliente.get("/cuenta/bandeja", params={"user_id": "u2"}).json()
    assert otra["case_id"] != primera and otra["visto_bueno"] == [] and otra["plazos"] == []


def test_la_bandeja_reune_todas_las_fuentes(db: str, casos) -> None:
    from asistente.capacidades.correo import almacen as correo
    from asistente.nucleo.consejo.almacen import AlmacenConsejo, ExtraSesion
    from asistente.nucleo.consejo.contrato import SesionConsejo
    from asistente.nucleo.tareas.almacen import TareaStore
    from asistente.nucleo.tareas.modelo import Paso, Tarea

    case_id = "case_cuenta"
    hoy = date(2026, 11, 29)
    ahora = datetime(2026, 11, 29, 9, tzinfo=UTC)
    avisos = NotificationStore(db)
    avisos.add(_aviso(case_id, "vencido", vence=hoy - timedelta(days=2)))
    avisos.add(_aviso(case_id, "pronto", vence=hoy + timedelta(days=3)))
    avisos.close()
    acciones = AccionStore(db)
    acciones.add(_accion(case_id, origen="tarea"))
    hecha = acciones.add(_accion(case_id, origen="cliente_mcp"))
    acciones.transicion(hecha.id, desde="pendiente", hacia="ejecutando")
    acciones.transicion(hecha.id, desde="ejecutando", hacia="ejecutada", resultado="Creado.")
    correo.anadir_propuesta(
        correo.Propuesta(
            case_id=case_id,
            elemento_id="m1",
            destino="luz",
            tipo="hechos",
            hechos={"luz_importe_factura": "62,10"},
            titulo="Guardar la factura de la luz",
            explicacion="Llegó una factura.",
            evidencias=[correo.CampoGuardado(campo="importe_total", valor="62,10", literal="62,10", fragmento="62,10")],
            origen=correo.OrigenPropuesta(dominio="luz.example", fecha=hoy),
        ),
        db_path=db,
    )
    AlmacenConsejo(db).crear(
        SesionConsejo(
            id="cons_" + "a" * 32,
            case_id=case_id,
            estado="pendiente_confirmacion",
            pregunta_usuario="¿Amortizo la hipoteca?",
            creada=ahora,
            actualizada=ahora,
            estimacion_usd=Decimal("0.40"),
            tope_usd=Decimal("0.80"),
        ),
        ExtraSesion(),
        huella="h",
    )
    tareas = TareaStore(db)
    tareas.add(
        Tarea(
            case_id=case_id,
            titulo="Renovar el DNI",
            objetivo="Renovar el DNI antes de que caduque.",
            origen="plan",
            estado="activa",
            vence=hoy + timedelta(days=20),
            pasos=[
                Paso(id="p1", titulo="Pedir cita", tipo="confirmacion_usuario", estado="esperando", espera_actual=None)
            ],
        )
    )
    tareas.close()

    resultado = bandeja.construir(
        db, case_id, acciones=acciones, avisos=NotificationStore(db), hoy=hoy, ahora=ahora
    )
    fuentes = sorted(v.fuente for v in resultado.visto_bueno)
    assert fuentes == ["accion", "consejo", "correo"]
    consejo = next(v for v in resultado.visto_bueno if v.fuente == "consejo")
    assert consejo.coste_estimado_usd == Decimal("0.40") and consejo.confirmar.ruta.endswith("/confirmar")
    accion = next(v for v in resultado.visto_bueno if v.fuente == "accion")
    assert accion.origen == "tarea"
    correo_vb = next(v for v in resultado.visto_bueno if v.fuente == "correo")
    assert [d.etiqueta for d in correo_vb.datos_que_salen] == ["Importe total"]

    # Deadlines sorted by date, with the countdown of the day asked for.
    assert [(p.titulo, p.dias_restantes, p.urgencia) for p in resultado.plazos] == [
        ("Aviso vencido", -2, "vencido"),
        ("Aviso pronto", 3, "pronto"),
        ("Renovar el DNI", 20, "mas_adelante"),
    ]
    assert [e.titulo for e in resultado.en_marcha] == ["Renovar el DNI"]
    assert [n.fuente for n in resultado.novedades] == ["accion"]
    assert resultado.contadores.visto_bueno == 3 and resultado.contadores.plazos_vencidos == 1
    assert resultado.fuentes_con_error == []

    # The countdown is computed on every request, never stored.
    manana = bandeja.construir(
        db, case_id, acciones=acciones, avisos=NotificationStore(db), hoy=hoy + timedelta(days=1), ahora=ahora
    )
    assert [p.dias_restantes for p in manana.plazos] == [-3, 2, 19]


def test_un_paso_que_pide_al_usuario_aparece_para_visto_bueno(db: str) -> None:
    from asistente.nucleo.tareas.almacen import TareaStore
    from asistente.nucleo.tareas.modelo import EsperaActual, Paso, Tarea

    tareas = TareaStore(db)
    tarea = tareas.add(
        Tarea(
            case_id="case_x",
            titulo="Cambiar la tarifa",
            objetivo="Pasar a una tarifa más barata.",
            origen="plan",
            estado="esperando_usuario",
            pasos=[
                Paso(
                    id="p1",
                    titulo="Revisar la oferta",
                    tipo="confirmacion_usuario",
                    estado="esperando",
                    espera_actual=EsperaActual(motivo="usuario", detalle="¿Te parece bien la oferta?"),
                )
            ],
        )
    )
    tareas.close()
    resultado = bandeja.construir(
        db, "case_x", acciones=AccionStore(db), avisos=NotificationStore(db), hoy=date(2026, 11, 29)
    )
    [paso] = resultado.visto_bueno
    assert paso.fuente == "paso_tarea"
    assert paso.confirmar.ruta == f"/tareas/{tarea.id}/pasos/p1/confirmar"


def test_una_fuente_rota_no_vacia_la_bandeja(db: str, monkeypatch) -> None:
    acciones = AccionStore(db)
    acciones.add(_accion("case_y"))

    def rota(self) -> None:
        raise RuntimeError("tabla corrupta")

    monkeypatch.setattr(bandeja._Recolector, "consejo", rota)
    resultado = bandeja.construir(db, "case_y", acciones=acciones, avisos=NotificationStore(db), hoy=date.today())
    assert resultado.fuentes_con_error == ["consejo"]
    assert len(resultado.visto_bueno) == 1


def test_sin_cuentas_hace_falta_user_id(cliente) -> None:
    assert cliente.get("/cuenta/bandeja").status_code == 422


def test_con_cuentas_la_bandeja_es_del_usuario_de_la_sesion(cliente, db: str, monkeypatch) -> None:
    from asistente.plataforma import settings
    from asistente.plataforma.auth.deps import get_auth_store

    monkeypatch.setattr(settings, "AUTH_MODE", "required", raising=False)
    auth = get_auth_store()
    ana = auth.create_user("ana@example.com", "una-clave-larga-123")
    bea = auth.create_user("bea@example.com", "una-clave-larga-456")
    token_ana, _ = auth.create_session(ana.id)
    token_bea, _ = auth.create_session(bea.id)

    assert cliente.get("/cuenta/bandeja").status_code == 401
    cuenta_ana = cliente.get("/cuenta", headers={"Authorization": f"Bearer {token_ana}"}).json()["case_id"]
    # The user_id a client sends is ignored with accounts: the session decides.
    caso = cliente.post(
        "/cases", json={"user_id": bea.id}, headers={"Authorization": f"Bearer {token_ana}"}
    ).json()["gemelo_id"]
    assert caso == cuenta_ana
    AccionStore(db).add(_accion(cuenta_ana))
    vista_bea = cliente.get("/cuenta/bandeja", headers={"Authorization": f"Bearer {token_bea}"}).json()
    assert vista_bea["case_id"] != cuenta_ana and vista_bea["visto_bueno"] == []
    vista_ana = cliente.get("/cuenta/bandeja", headers={"Authorization": f"Bearer {token_ana}"}).json()
    assert len(vista_ana["visto_bueno"]) == 1
