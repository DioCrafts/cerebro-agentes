"""``asistente.plataforma.cuenta``: what is personal belongs to the account, not to a conversation.

* ``cuenta_expedientes`` — the one expediente (``gemelo_digital``) of each account: ``owner_id`` is the user's id
  with accounts, or the ``user_id`` the client sends without them (the single user of a personal deployment).
* ``cuenta_alias`` — a case merged into its account's expediente by the migration (``plataforma/cuenta/fusion.py``)
  keeps answering under its old id: the API rewrites it to the account's (``plataforma/cuenta/alias.py``).
* ``cuenta_fusion_historial`` — what lost a conflict during a merge (a fact replaced by a more recent one, a row
  whose unique key the account already had), so nothing is lost without a trace. Secrets are never copied here.
* ``cuenta_migraciones`` — one row per merge run: when, where the backup went and what it did.
* ``cuenta_reglas`` — «no volver a preguntar»: a kind of action (module, tool, recipient) the owner allowed to
  run without asking. Only for actions that can be undone; enforced by ``plataforma/cuenta/reglas.py``.

The trigger forgets the account's mapping, its aliases and its rules with its expediente, so erasing the twin
(account deletion, the right to erasure) leaves nothing behind. It only matches the ACCOUNT's id: the merge deletes
the merged cases' rows and their aliases must survive that.
"""

from __future__ import annotations

from asistente.plataforma.migraciones.motor import Migracion, Propietario

EXPEDIENTES = """
        CREATE TABLE IF NOT EXISTS cuenta_expedientes (
            owner_id TEXT PRIMARY KEY,
            case_id TEXT NOT NULL UNIQUE,
            creada_el TEXT NOT NULL
        )
        """

ALIAS = """
        CREATE TABLE IF NOT EXISTS cuenta_alias (
            case_id TEXT PRIMARY KEY,
            case_id_cuenta TEXT NOT NULL,
            fusionado_el TEXT NOT NULL
        )
        """

HISTORIAL = """
        CREATE TABLE IF NOT EXISTS cuenta_fusion_historial (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id_cuenta TEXT NOT NULL,
            case_id_origen TEXT NOT NULL,
            tabla TEXT NOT NULL,
            motivo TEXT NOT NULL,
            clave TEXT NOT NULL DEFAULT '',
            fila_json TEXT NOT NULL,
            momento TEXT NOT NULL
        )
        """

MIGRACIONES = """
        CREATE TABLE IF NOT EXISTS cuenta_migraciones (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            momento TEXT NOT NULL,
            copia TEXT,
            informe_json TEXT NOT NULL
        )
        """

REGLAS = """
        CREATE TABLE IF NOT EXISTS cuenta_reglas (
            id TEXT PRIMARY KEY,
            case_id TEXT NOT NULL,
            modulo TEXT NOT NULL,
            herramienta TEXT NOT NULL,
            destinatario TEXT NOT NULL DEFAULT '',
            creada_el TEXT NOT NULL,
            UNIQUE (case_id, modulo, herramienta, destinatario)
        )
        """

DISPARADOR = """
        CREATE TRIGGER IF NOT EXISTS cuenta_borrar_con_expediente AFTER DELETE ON gemelo_digital
        BEGIN
            DELETE FROM cuenta_expedientes WHERE case_id = OLD.gemelo_id;
            DELETE FROM cuenta_alias WHERE case_id_cuenta = OLD.gemelo_id;
            DELETE FROM cuenta_reglas WHERE case_id = OLD.gemelo_id;
            DELETE FROM cuenta_fusion_historial WHERE case_id_cuenta = OLD.gemelo_id;
        END
        """

PROPIETARIO = Propietario(
    nombre="cuenta",
    paquete="asistente.plataforma.cuenta",
    descripcion="El expediente de cada cuenta, los casos fusionados en él y las reglas «no volver a preguntar».",
    tablas=("cuenta_expedientes", "cuenta_alias", "cuenta_fusion_historial", "cuenta_migraciones", "cuenta_reglas"),
    otros_objetos=("idx_cuenta_alias_cuenta", "idx_cuenta_historial", "cuenta_borrar_con_expediente"),
    depende_de=("decision",),
    migraciones=(
        Migracion(
            1,
            "esquema_inicial",
            (
                EXPEDIENTES,
                ALIAS,
                "CREATE INDEX IF NOT EXISTS idx_cuenta_alias_cuenta ON cuenta_alias(case_id_cuenta)",
                HISTORIAL,
                "CREATE INDEX IF NOT EXISTS idx_cuenta_historial ON cuenta_fusion_historial(case_id_cuenta, seq)",
                MIGRACIONES,
                REGLAS,
            ),
        ),
        Migracion(2, "borrar_con_expediente", (DISPARADOR,), requiere_tablas=("gemelo_digital",)),
    ),
)
