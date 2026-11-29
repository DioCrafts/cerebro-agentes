"""``asistente.plataforma.turnos`` (``AlmacenTurnos``): durable chat turns, server-side conversations and stored jobs.

* ``conversaciones`` — one row per conversation of an owner (the account, or ``operador`` without accounts). The
  id is the client's, unique per owner, so ``/c/<id>`` is stable. ``importada`` marks the ones brought over from
  the browser's localStorage.
* ``turnos`` — one row per question: its state, the answer (``AgentResponse`` as JSON) or the error, how long it
  took and what it cost. An imported turn keeps the client's own record in ``cliente_json``.
* ``turno_eventos`` — what the turn emitted, numbered: a client that comes back replays from its ``Last-Event-ID``.
* ``encargos`` — jobs this package runs and keeps (today, the research): request, state, report.
* ``turnos_importaciones`` — when an owner's browser history was imported (once).

Everything goes when the account is deleted (trigger on ``users``, hence the dependency on ``auth``).
"""

from __future__ import annotations

from asistente.plataforma.migraciones.motor import Migracion, Propietario

CONVERSACIONES = """CREATE TABLE IF NOT EXISTS conversaciones (
    propietario TEXT NOT NULL,
    id TEXT NOT NULL,
    titulo TEXT NOT NULL,
    case_id TEXT,
    periodo_fiscal TEXT,
    creada TEXT NOT NULL,
    actualizada TEXT NOT NULL,
    importada INTEGER NOT NULL DEFAULT 0,
    extra_json TEXT NOT NULL DEFAULT '{}',
    busqueda TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (propietario, id)
)"""
TURNOS = """CREATE TABLE IF NOT EXISTS turnos (
    id TEXT PRIMARY KEY,
    propietario TEXT NOT NULL,
    conversacion_id TEXT NOT NULL,
    case_id TEXT,
    orden INTEGER NOT NULL,
    pregunta TEXT NOT NULL,
    estado TEXT NOT NULL,
    motivo TEXT,
    creado TEXT NOT NULL,
    actualizado TEXT NOT NULL,
    terminado TEXT,
    duracion_ms INTEGER,
    coste_usd REAL,
    eventos INTEGER NOT NULL DEFAULT 0,
    proceso TEXT,
    resultado_json TEXT,
    error_json TEXT,
    cliente_json TEXT,
    busqueda TEXT NOT NULL DEFAULT ''
)"""
EVENTOS = """CREATE TABLE IF NOT EXISTS turno_eventos (
    turno_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    nombre TEXT NOT NULL,
    datos_json TEXT NOT NULL,
    PRIMARY KEY (turno_id, seq)
)"""
ENCARGOS = """CREATE TABLE IF NOT EXISTS encargos (
    id TEXT PRIMARY KEY,
    propietario TEXT NOT NULL,
    tipo TEXT NOT NULL,
    case_id TEXT,
    titulo TEXT NOT NULL,
    estado TEXT NOT NULL,
    fase TEXT,
    creado TEXT NOT NULL,
    actualizado TEXT NOT NULL,
    terminado TEXT,
    proceso TEXT,
    peticion_json TEXT NOT NULL,
    resultado_json TEXT,
    error TEXT
)"""
IMPORTACIONES = """CREATE TABLE IF NOT EXISTS turnos_importaciones (
    propietario TEXT PRIMARY KEY,
    momento TEXT NOT NULL,
    importadas INTEGER NOT NULL,
    ya_estaban INTEGER NOT NULL,
    descartadas INTEGER NOT NULL
)"""
DISPARADOR_BORRADO = """CREATE TRIGGER IF NOT EXISTS turnos_borrar_con_usuario AFTER DELETE ON users
BEGIN
    DELETE FROM turno_eventos WHERE turno_id IN (SELECT id FROM turnos WHERE propietario = OLD.id);
    DELETE FROM turnos WHERE propietario = OLD.id;
    DELETE FROM conversaciones WHERE propietario = OLD.id;
    DELETE FROM encargos WHERE propietario = OLD.id;
    DELETE FROM turnos_importaciones WHERE propietario = OLD.id;
END"""

DDL: tuple[str, ...] = (
    CONVERSACIONES,
    "CREATE INDEX IF NOT EXISTS idx_conversaciones_actualizada ON conversaciones(propietario, actualizada)",
    TURNOS,
    "CREATE INDEX IF NOT EXISTS idx_turnos_conversacion ON turnos(propietario, conversacion_id, orden)",
    "CREATE INDEX IF NOT EXISTS idx_turnos_estado ON turnos(estado)",
    EVENTOS,
    ENCARGOS,
    "CREATE INDEX IF NOT EXISTS idx_encargos_propietario ON encargos(propietario, actualizado)",
    IMPORTACIONES,
)

PROPIETARIO = Propietario(
    nombre="turnos",
    paquete="asistente.plataforma.turnos",
    descripcion="Turnos duraderos del chat, conversaciones guardadas en el servidor y encargos (investigación).",
    tablas=("conversaciones", "turnos", "turno_eventos", "encargos", "turnos_importaciones"),
    depende_de=("auth",),
    otros_objetos=(
        "idx_conversaciones_actualizada",
        "idx_turnos_conversacion",
        "idx_turnos_estado",
        "idx_encargos_propietario",
        "turnos_borrar_con_usuario",
    ),
    migraciones=(
        Migracion(1, "esquema_inicial", DDL),
        Migracion(2, "borrar_con_la_cuenta", (DISPARADOR_BORRADO,), requiere_tablas=("users",)),
    ),
)
