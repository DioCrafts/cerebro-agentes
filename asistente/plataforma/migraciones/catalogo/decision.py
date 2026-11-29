"""``asistente.nucleo.gemelo`` (``AlmacenGemelo``): Personal Digital Twin instances and their audit trail."""

from __future__ import annotations

from asistente.plataforma.migraciones.motor import Migracion, Propietario

GEMELO_DIGITAL = """
CREATE TABLE IF NOT EXISTS gemelo_digital (
    gemelo_id TEXT PRIMARY KEY,
    user_id TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    version INTEGER NOT NULL DEFAULT 0,
    actualizado_el TEXT NOT NULL,
    payload_json TEXT NOT NULL
)
"""

AUDIT_EVENTS = """
CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gemelo_id TEXT NOT NULL,
    event_time TEXT NOT NULL,
    event_json TEXT NOT NULL,
    FOREIGN KEY (gemelo_id) REFERENCES gemelo_digital(gemelo_id) ON DELETE CASCADE
)
"""

PROPIETARIO = Propietario(
    nombre="decision",
    paquete="asistente.nucleo.gemelo",
    descripcion="Gemelo Digital Personal (grafo de entidades, series temporales y hechos) y registro de auditoría.",
    tablas=("gemelo_digital", "audit_events"),
    otros_objetos=("idx_gemelo_user", "idx_gemelo_actualizado", "idx_audit_gemelo_time"),
    migraciones=(
        Migracion(
            1,
            "esquema_gemelo_digital",
            (
                GEMELO_DIGITAL,
                AUDIT_EVENTS,
                "CREATE INDEX IF NOT EXISTS idx_gemelo_user ON gemelo_digital(user_id)",
                "CREATE INDEX IF NOT EXISTS idx_gemelo_actualizado ON gemelo_digital(actualizado_el)",
                "CREATE INDEX IF NOT EXISTS idx_audit_gemelo_time ON audit_events(gemelo_id, event_time)",
            ),
        ),
    ),
)
