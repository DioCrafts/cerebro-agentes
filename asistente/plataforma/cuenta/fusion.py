"""Merge each owner's cases into ONE account expediente (docs/adr/0010-lo-personal-es-de-la-cuenta.md).

Before the accounts every conversation opened its own case, so the data, notices, pending actions, tasks,
decisions and the Gmail connection of one person are scattered over many cases. :func:`fusionar` gathers them:

1. **Backup first.** A consistent copy of the database (SQLite's online backup, encrypted with
   ``PLATAFORMA_CLAVE_COPIAS`` when it is set) is written before anything changes; without it nothing runs.
2. **Who owns what.** A case belongs to the account recorded in ``case_owners`` (accounts on), else to its
   ``user_id``. Cases with no owner are left alone.
3. **The survivor.** The owner's expediente (``cuenta_expedientes``) if there is one already, else the case updated
   most recently. Its id stays: the newest conversation keeps working with no redirection at all.
4. **Conflict rule: the most recent wins, the other goes to the history.**

   * *Facts* with the same name: the one with the latest ``updated_at`` stays; the other is written to
     ``cuenta_fusion_historial`` (with its value and its year) and to the expediente's audit trail. A fiscal fact
     gets the year of the case it came from as its ``ejercicio``, so a value never loses which year it was for.
   * *Rows of the other tables* (notices, actions, tasks, decisions, mail, council, events…) move to the survivor.
     Where a table allows only one row per case and key (one Gmail connection, one notice per key…), the row of the
     case updated most recently stays and the other goes to the history. Secrets are never copied there: an
     encrypted OAuth token is dropped (that Gmail connection must be connected again if it was the one wanted).
   * *The rest of the twin* (entities, series, relations, domain metadata, asked facts) is united; on the same key
     the most recently updated case wins.
5. **Aliases.** Each merged id is recorded in ``cuenta_alias``; the API rewrites it to the survivor's
   (``alias.py``), so an old conversation, link or bookmark keeps reaching the same data.

Everything after the backup runs in ONE ``BEGIN IMMEDIATE`` transaction: all owners merge, or none. Running it again
does nothing (``pendientes`` is empty). The save hooks of the case store (the event outbox) are not run: a merge
changes where data lives, not what it says. CLI: ``python -m asistente.plataforma.cli.plataforma cuentas``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
import json
import logging
from pathlib import Path
import sqlite3
from typing import Any

from pydantic import BaseModel, Field

from asistente.plataforma.cuenta.expediente import es_hecho_fiscal, registrar_expediente
from asistente.plataforma.migraciones import asegurar_esquema
from asistente.plataforma.sqlite import abrir_sqlite

logger = logging.getLogger(__name__)

# Tables the merge never re-keys: the twin itself (merged in Python), ownership (the old ids stay owned, so a
# redirected request still passes the ownership check), and this package's own bookkeeping.
_EXCLUIDAS = frozenset(
    {
        "gemelo_digital",
        "case_owners",
        "cuenta_expedientes",
        "cuenta_alias",
        "cuenta_fusion_historial",
        "cuenta_migraciones",
        "cuenta_reglas",
        "schema_migrations",
    }
)
_COLUMNAS_CASO = ("case_id", "gemelo_id")
# Columns never copied to the history (an encrypted credential has no business outliving its row).
_SECRETAS = frozenset({"token_cifrado", "verificador_cifrado", "password_hash", "token_hash"})


class FusionOwner(BaseModel):
    owner_id: str
    case_id_cuenta: str
    fusionados: list[str] = Field(default_factory=list)
    hechos_sustituidos: int = 0
    filas_movidas: dict[str, int] = Field(default_factory=dict)
    filas_al_historial: dict[str, int] = Field(default_factory=dict)


class InformeFusion(BaseModel):
    """What a run did (or, with ``dry_run``, would do)."""

    db_path: str
    dry_run: bool = False
    copia: str | None = None
    momento: datetime = Field(default_factory=lambda: datetime.now(UTC))
    cuentas: list[FusionOwner] = Field(default_factory=list)

    @property
    def casos_fusionados(self) -> int:
        return sum(len(c.fusionados) for c in self.cuentas)


@dataclass
class _Caso:
    case_id: str
    owner_id: str
    actualizado_el: str
    version: int
    payload: dict[str, Any]
    ejercicio: str | None = None
    tablas: dict[str, int] = field(default_factory=dict)


def _tablas_con_caso(conn: sqlite3.Connection) -> list[tuple[str, str, list[str]]]:
    """(table, case column, every column) of every table keyed by a case, except the excluded ones."""
    salida = []
    for (tabla,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name").fetchall():
        if tabla in _EXCLUIDAS or tabla.startswith("sqlite_"):
            continue
        columnas = [str(f[1]) for f in conn.execute(f'PRAGMA table_info("{tabla}")').fetchall()]
        columna = next((c for c in _COLUMNAS_CASO if c in columnas), None)
        if columna is not None:
            salida.append((str(tabla), columna, columnas))
    return salida


def _ejercicio(payload: dict[str, Any]) -> str | None:
    for fact in payload.get("facts") or []:
        if fact.get("name") == "periodo_fiscal" and str(fact.get("value", "")).isdigit():
            return str(fact["value"])
    valor = (payload.get("metadatos_dominio") or {}).get("fiscal", {}).get("ejercicio")
    return str(valor) if valor is not None and str(valor).isdigit() else None


def _casos(conn: sqlite3.Connection) -> dict[str, list[_Caso]]:
    """Owner -> their cases not merged yet, newest first."""
    tablas = {str(f[0]) for f in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    duenos: dict[str, str] = {}
    if "case_owners" in tablas:
        duenos = {str(f[0]): str(f[1]) for f in conn.execute("SELECT case_id, user_id FROM case_owners")}
    alias = {str(f[0]) for f in conn.execute("SELECT case_id FROM cuenta_alias")}
    por_owner: dict[str, list[_Caso]] = {}
    filas = conn.execute(
        "SELECT gemelo_id, user_id, version, actualizado_el, payload_json FROM gemelo_digital "
        "ORDER BY actualizado_el DESC, gemelo_id"
    ).fetchall()
    for gemelo_id, user_id, version, actualizado, payload_json in filas:
        if gemelo_id in alias:
            continue
        owner = duenos.get(gemelo_id) or (user_id or "")
        if not owner:
            continue
        payload = json.loads(payload_json)
        caso = _Caso(str(gemelo_id), owner, str(actualizado), int(version), payload, _ejercicio(payload))
        por_owner.setdefault(owner, []).append(caso)
    return por_owner


def _plan(conn: sqlite3.Connection) -> list[tuple[str, _Caso, list[_Caso]]]:
    """(owner, survivor, cases to merge into it) for every owner with something to do."""
    cuentas = {str(f[0]): str(f[1]) for f in conn.execute("SELECT owner_id, case_id FROM cuenta_expedientes")}
    plan = []
    for owner, casos in _casos(conn).items():
        registrado = cuentas.get(owner)
        superviviente = next((c for c in casos if c.case_id == registrado), casos[0])
        resto = [c for c in casos if c.case_id != superviviente.case_id]
        if resto or registrado != superviviente.case_id:
            plan.append((owner, superviviente, resto))
    return plan


def pendientes(db_path: str) -> int:
    """How many owners the merge would touch (0: nothing to do)."""
    if not Path(db_path).exists():
        return 0
    conn = abrir_sqlite(db_path, timeout=30.0)
    try:
        with conn:
            asegurar_esquema(conn, "cuenta")
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'gemelo_digital'").fetchone() is None:
            return 0
        return len(_plan(conn))
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# Merging the twin
# --------------------------------------------------------------------------- #


def _historial(
    conn: sqlite3.Connection, cuenta: str, origen: str, tabla: str, motivo: str, clave: str, fila: dict[str, Any]
) -> None:
    limpia = {k: v for k, v in fila.items() if k not in _SECRETAS}
    conn.execute(
        "INSERT INTO cuenta_fusion_historial (case_id_cuenta, case_id_origen, tabla, motivo, clave, fila_json, momento) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (cuenta, origen, tabla, motivo, clave, json.dumps(limpia, ensure_ascii=False, default=str), _ahora()),
    )


def _ahora() -> str:
    return datetime.now(UTC).isoformat()


def _sellar(caso: _Caso) -> list[dict[str, Any]]:
    """The case's facts, each fiscal one carrying the year of the case it comes from."""
    hechos = []
    for fact in caso.payload.get("facts") or []:
        fact = dict(fact)
        if fact.get("ejercicio") is None and caso.ejercicio and es_hecho_fiscal(str(fact.get("name", ""))):
            fact["ejercicio"] = caso.ejercicio
        hechos.append(fact)
    return hechos


def _unir_dict(destino: dict[str, Any], origen: dict[str, Any]) -> None:
    """``origen`` is OLDER: it only adds the keys ``destino`` lacks (dicts are merged one level down)."""
    for clave, valor in origen.items():
        if clave not in destino:
            destino[clave] = valor
        elif isinstance(destino[clave], dict) and isinstance(valor, dict):
            for k, v in valor.items():
                destino[clave].setdefault(k, v)


def _fusionar_gemelo(
    conn: sqlite3.Connection, superviviente: _Caso, resto: list[_Caso], informe: FusionOwner
) -> dict[str, Any]:
    """The survivor's payload with the older cases folded in (they come newest first)."""
    destino = json.loads(json.dumps(superviviente.payload))
    hechos: dict[str, tuple[dict[str, Any], str]] = {}
    for caso in [superviviente, *resto]:
        for fact in _sellar(caso):
            nombre = str(fact.get("name"))
            actual = hechos.get(nombre)
            if actual is None:
                hechos[nombre] = (fact, caso.case_id)
                continue
            gana_nuevo = str(fact.get("updated_at") or "") > str(actual[0].get("updated_at") or "")
            ganador, perdedor = ((fact, caso.case_id), actual) if gana_nuevo else (actual, (fact, caso.case_id))
            hechos[nombre] = ganador
            _historial(
                conn,
                superviviente.case_id,
                perdedor[1],
                "hechos",
                "sustituido_por_mas_reciente",
                nombre,
                perdedor[0],
            )
            conn.execute(
                "INSERT INTO audit_events (gemelo_id, event_time, event_json) VALUES (?, ?, ?)",
                (
                    superviviente.case_id,
                    _ahora(),
                    json.dumps(
                        {
                            "event_time": _ahora(),
                            "event_type": "hecho_sustituido_en_fusion",
                            "fact_name": nombre,
                            "value": perdedor[0].get("value"),
                            "ejercicio": perdedor[0].get("ejercicio"),
                            "caso_origen": perdedor[1],
                            "conservado": ganador[0].get("value"),
                        },
                        ensure_ascii=False,
                        default=str,
                    ),
                ),
            )
            informe.hechos_sustituidos += 1
    destino["facts"] = [f for f, _ in hechos.values()]
    for caso in resto:
        origen = caso.payload
        for clave in ("entidades", "series", "metadatos_dominio", "ask_counts"):
            if not isinstance(destino.get(clave), dict):
                destino[clave] = {}
            _unir_dict(destino[clave], origen.get(clave) or {})
        for clave in ("asked_facts", "gave_up_facts"):
            vistos = list(destino.get(clave) or [])
            vistos += [x for x in origen.get(clave) or [] if x not in vistos]
            destino[clave] = vistos
        relaciones = list(destino.get("relaciones") or [])
        relaciones += [r for r in origen.get("relaciones") or [] if r not in relaciones]
        destino["relaciones"] = relaciones
        candidatos = list(destino.get("obligation_candidates") or [])
        ids = {c.get("obligation_id") for c in candidatos}
        candidatos += [c for c in origen.get("obligation_candidates") or [] if c.get("obligation_id") not in ids]
        destino["obligation_candidates"] = candidatos
        creado = origen.get("creado_el") or origen.get("created_at")
        if creado and str(creado) < str(destino.get("creado_el") or destino.get("created_at") or "9999"):
            destino["creado_el"] = creado
    destino["user_id"] = superviviente.owner_id
    return destino


def _mover_filas(
    conn: sqlite3.Connection,
    tablas: list[tuple[str, str, list[str]]],
    cuenta: str,
    origen: str,
    informe: FusionOwner,
) -> None:
    for tabla, columna, columnas in tablas:
        sets = [f'"{columna}" = :cuenta']
        for col in columnas:
            if col.endswith("_json"):
                sets.append(
                    f'"{col}" = CASE WHEN json_valid("{col}") AND json_type("{col}", \'$.case_id\') = \'text\' '
                    f'THEN json_set("{col}", \'$.case_id\', :cuenta) ELSE "{col}" END'
                )
        cursor = conn.execute(
            f'UPDATE OR IGNORE "{tabla}" SET {", ".join(sets)} WHERE "{columna}" = :origen',
            {"cuenta": cuenta, "origen": origen},
        )
        if cursor.rowcount:
            informe.filas_movidas[tabla] = informe.filas_movidas.get(tabla, 0) + cursor.rowcount
        # What is left collided with a unique key the account already has: the account's (more recent) row stays.
        restos = conn.execute(f'SELECT * FROM "{tabla}" WHERE "{columna}" = ?', (origen,)).fetchall()
        for fila in restos:
            datos = dict(zip(columnas, fila, strict=False))
            _historial(conn, cuenta, origen, tabla, "conflicto_clave_unica", "", datos)
        if restos:
            conn.execute(f'DELETE FROM "{tabla}" WHERE "{columna}" = ?', (origen,))
            informe.filas_al_historial[tabla] = informe.filas_al_historial.get(tabla, 0) + len(restos)


def _aplicar(conn: sqlite3.Connection, plan: list[tuple[str, _Caso, list[_Caso]]], informe: InformeFusion) -> None:
    tablas = _tablas_con_caso(conn)
    for owner, superviviente, resto in plan:
        resultado = FusionOwner(owner_id=owner, case_id_cuenta=superviviente.case_id)
        registrar_expediente(conn, owner, superviviente.case_id)
        if resto:
            payload = _fusionar_gemelo(conn, superviviente, resto, resultado)
            for caso in resto:
                _mover_filas(conn, tablas, superviviente.case_id, caso.case_id, resultado)
                conn.execute(
                    "INSERT OR REPLACE INTO cuenta_alias (case_id, case_id_cuenta, fusionado_el) VALUES (?, ?, ?)",
                    (caso.case_id, superviviente.case_id, _ahora()),
                )
                # Earlier merges that pointed at this case now point at the survivor (no alias chains).
                conn.execute(
                    "UPDATE cuenta_alias SET case_id_cuenta = ? WHERE case_id_cuenta = ?",
                    (superviviente.case_id, caso.case_id),
                )
                conn.execute("DELETE FROM gemelo_digital WHERE gemelo_id = ?", (caso.case_id,))
                resultado.fusionados.append(caso.case_id)
            payload["version"] = superviviente.version + 1
            ahora = _ahora()
            payload["actualizado_el"] = ahora
            conn.execute(
                "UPDATE gemelo_digital SET user_id = ?, version = ?, actualizado_el = ?, payload_json = ? "
                "WHERE gemelo_id = ?",
                (
                    owner,
                    superviviente.version + 1,
                    ahora,
                    json.dumps(payload, ensure_ascii=False, default=str),
                    superviviente.case_id,
                ),
            )
            conn.execute(
                "INSERT INTO audit_events (gemelo_id, event_time, event_json) VALUES (?, ?, ?)",
                (
                    superviviente.case_id,
                    ahora,
                    json.dumps(
                        {
                            "event_time": ahora,
                            "event_type": "casos_fusionados_en_cuenta",
                            "casos": resultado.fusionados,
                            "hechos_sustituidos": resultado.hechos_sustituidos,
                        }
                    ),
                ),
            )
        informe.cuentas.append(resultado)


def fusionar(
    db_path: str,
    *,
    directorio_copia: str | None = None,
    clave_copia: str | None = None,
    dry_run: bool = False,
) -> InformeFusion:
    """Merge every owner's cases into their account expediente. Makes the backup first (see the module doc).

    ``directorio_copia`` defaults to ``copias-cuentas/`` next to the database. Raises ``CopiaError`` when the backup
    cannot be made: then nothing is touched.
    """
    from asistente.plataforma.operaciones import copiar

    informe = InformeFusion(db_path=db_path, dry_run=dry_run)
    if not Path(db_path).exists():
        return informe
    conn = abrir_sqlite(db_path, timeout=30.0, isolation_level=None)
    try:
        conn.execute("BEGIN")
        asegurar_esquema(conn, "cuenta")
        conn.execute("COMMIT")
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'gemelo_digital'").fetchone() is None:
            return informe
        plan = _plan(conn)
        if not plan:
            return informe
        if dry_run:
            for owner, superviviente, resto in plan:
                informe.cuentas.append(
                    FusionOwner(
                        owner_id=owner,
                        case_id_cuenta=superviviente.case_id,
                        fusionados=[c.case_id for c in resto],
                    )
                )
            return informe
        destino = directorio_copia or str(Path(db_path).parent / "copias-cuentas")
        copia = copiar(db_path, destino, clave=clave_copia)
        informe.copia = str(copia)
        conn.execute("BEGIN IMMEDIATE")
        try:
            plan = _plan(conn)  # read again inside the write lock: another process may have merged meanwhile
            _aplicar(conn, plan, informe)
            conn.execute(
                "INSERT INTO cuenta_migraciones (momento, copia, informe_json) VALUES (?, ?, ?)",
                (informe.momento.isoformat(), informe.copia, informe.model_dump_json()),
            )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    if informe.cuentas:
        logger.info(
            "account merge: %d owner(s), %d case(s) merged, backup at %s",
            len(informe.cuentas),
            informe.casos_fusionados,
            informe.copia,
        )
    return informe


__all__ = ["FusionOwner", "InformeFusion", "fusionar", "pendientes"]
