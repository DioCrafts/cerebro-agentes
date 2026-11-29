"""``asistente.nucleo.recuerdos``: pause switch and native bitemporal memory tables."""

from __future__ import annotations

from asistente.plataforma.migraciones.motor import Migracion, Propietario

RETIRADA: tuple[str, ...] = (
    "DROP TRIGGER IF EXISTS recuerdos_borrar_con_caso",
    "DROP TRIGGER IF EXISTS recuerdos_borrar_con_usuario",
    "DROP TRIGGER IF EXISTS recuerdos_pausa_borrar_con_caso",
    "DROP TABLE IF EXISTS recuerdos_mensajes",
    "DROP TABLE IF EXISTS recuerdos_lotes",
    "DROP TABLE IF EXISTS recuerdos_interruptor",
    "DROP TABLE IF EXISTS recuerdos",
    "DROP TABLE IF EXISTS recuerdos_conversaciones",
)
PAUSA = """
    CREATE TABLE IF NOT EXISTS recuerdos_pausa (
        case_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        desde TEXT NOT NULL,
        PRIMARY KEY (case_id, user_id)
    )
    """
DISPARADOR_GEMELO = """
    CREATE TRIGGER IF NOT EXISTS recuerdos_pausa_borrar_con_gemelo AFTER DELETE ON gemelo_digital
    BEGIN
        DELETE FROM recuerdos_pausa WHERE case_id = OLD.gemelo_id;
    END
    """
DISPARADOR_USUARIO = """
    CREATE TRIGGER IF NOT EXISTS recuerdos_pausa_borrar_con_usuario AFTER DELETE ON users
    BEGIN
        DELETE FROM recuerdos_pausa WHERE user_id = OLD.id;
    END
    """

PROPIETARIO = Propietario(
    nombre="recuerdos",
    paquete="asistente.nucleo.recuerdos",
    descripcion="Memoria bitemporal de conversaciones: interruptor de pausa por titular.",
    tablas=("recuerdos_pausa",),
    depende_de=("decision", "auth"),
    otros_objetos=("recuerdos_pausa_borrar_con_gemelo", "recuerdos_pausa_borrar_con_usuario"),
    migraciones=(
        Migracion(1, "pausa_memoria_bitemporal", (*RETIRADA, PAUSA)),
        Migracion(
            2,
            "borrar_con_el_gemelo_y_la_cuenta",
            (DISPARADOR_GEMELO, DISPARADOR_USUARIO),
            requiere_tablas=("gemelo_digital", "users"),
        ),
    ),
)
