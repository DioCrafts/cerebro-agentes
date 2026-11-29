"""SQLite store of the durable turns, the conversations and the research jobs (same file as the cases).

Tables and their erasure: ``asistente/plataforma/migraciones/catalogo/turnos.py``. One connection per store, behind
a lock (the turns' threads and the request handlers share it); every write is one short transaction.

The owner (``propietario``) is the account id with accounts on and ``operador`` without them: every read and
write names it, so another owner's conversation or turn reads exactly like one that does not exist.
"""

from __future__ import annotations

from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any
import unicodedata

from asistente.plataforma.migraciones import asegurar_esquema, automaticas
from asistente.plataforma.migraciones.catalogo import turnos as catalogo
from asistente.plataforma.sqlite import abrir_sqlite
from asistente.plataforma.turnos.modelo import (
    Conversacion,
    ConversacionCliente,
    EncargoGuardado,
    EventoTurno,
    Importacion,
    ResumenConversacion,
    TurnoGuardado,
)

# A conversation's title when the client gave none: the first question, cut here.
LARGO_TITULO = 80
# The imported record of one turn is kept up to this size (JSON); a bigger one is dropped and counted.
MAX_TURNO_IMPORTADO_BYTES = 1_000_000
# What the search keeps of an answer (the normalised text of the question and the answer).
MAX_TEXTO_BUSQUEDA = 60_000
LARGO_EXTRACTO = 160


def ahora() -> datetime:
    return datetime.now(UTC)


def _ts(momento: datetime) -> str:
    return momento.astimezone(UTC).isoformat(timespec="microseconds")


def _fecha(texto: str | None) -> datetime | None:
    return None if texto is None else datetime.fromisoformat(texto)


def _json(datos: Any) -> str:
    return json.dumps(datos, ensure_ascii=False, default=str)


def _cargar(texto: str | None) -> Any:
    return None if texto is None else json.loads(texto)


def normalizar(texto: str) -> str:
    """Lower case, no accents, single spaces: what the search compares («Educación» finds «educacion»)."""
    sin_tildes = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return " ".join(sin_tildes.casefold().split())


def _patron(termino: str) -> str:
    escapado = termino.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escapado}%"


def titulo_de(pregunta: str) -> str:
    texto = " ".join(pregunta.split())
    return texto if len(texto) <= LARGO_TITULO else texto[: LARGO_TITULO - 1].rstrip() + "…"


def respuesta_de(resultado: dict[str, Any] | None, importado: dict[str, Any] | None) -> str:
    """The answer's text of a turn: the ``AgentResponse``'s, else the imported envelope's."""
    if isinstance(resultado, dict) and isinstance(resultado.get("answer"), str):
        return str(resultado["answer"])
    if isinstance(importado, dict):
        sobre = importado.get("envelope")
        if isinstance(sobre, dict) and isinstance(sobre.get("answer"), str):
            return str(sobre["answer"])
    return ""


def _busqueda(*textos: str) -> str:
    return normalizar(" \n ".join(textos))[:MAX_TEXTO_BUSQUEDA]


def extracto(texto: str, terminos: list[str]) -> str | None:
    """The piece of ``texto`` around the first search term found in it (accents and case ignored)."""
    if not texto or not terminos:
        return None
    # One normalised character per original one, so a position found in it is a position in the original.
    plano = "".join((normalizar(c) or " ")[:1] for c in texto)
    for termino in terminos:
        posicion = plano.find(termino)
        if posicion >= 0:
            inicio = max(0, posicion - LARGO_EXTRACTO // 3)
            trozo = " ".join(texto[inicio : inicio + LARGO_EXTRACTO].split())
            return ("…" if inicio > 0 else "") + trozo + ("…" if inicio + LARGO_EXTRACTO < len(texto) else "")
    return None


class AlmacenTurnos:
    def __init__(self, db_path: str) -> None:
        self.db_path = str(Path(db_path))
        self._lock = threading.RLock()
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = abrir_sqlite(self.db_path, timeout=30.0, check_same_thread=False, isolation_level=None, filas=True)
        # A deleted conversation is overwritten in the file, not only unlinked.
        self._conn.execute("PRAGMA secure_delete=ON;")
        with self._lock:
            asegurar_esquema(self._conn, "turnos")  # migrations (asistente/plataforma)
            if not automaticas():
                for sentencia in catalogo.DDL:
                    self._conn.execute(sentencia)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def _transaccion(self) -> Generator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("COMMIT")

    def _leer(self, sql: str, args: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, tuple(args)).fetchall()

    # --- conversations ------------------------------------------------------------------------------------------

    def asegurar_conversacion(
        self, propietario: str, conversacion_id: str, *, pregunta: str, case_id: str | None
    ) -> None:
        """Create the conversation on its first turn (titled after the question); later turns only touch it."""
        momento = _ts(ahora())
        titulo = titulo_de(pregunta) or "Nueva conversación"
        with self._transaccion() as conn:
            conn.execute(
                "INSERT INTO conversaciones (propietario, id, titulo, case_id, creada, actualizada, busqueda)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (propietario, id) DO UPDATE SET actualizada = excluded.actualizada,"
                " case_id = COALESCE(conversaciones.case_id, excluded.case_id)",
                (propietario, conversacion_id, titulo, case_id, momento, momento, normalizar(titulo)),
            )

    def _resumenes(self, filas: list[sqlite3.Row]) -> list[ResumenConversacion]:
        return [
            ResumenConversacion(
                id=f["id"],
                titulo=f["titulo"],
                case_id=f["case_id"],
                periodo_fiscal=f["periodo_fiscal"],
                creada=datetime.fromisoformat(f["creada"]),
                actualizada=datetime.fromisoformat(f["actualizada"]),
                turnos=int(f["n_turnos"]),
                en_curso=f["en_curso"],
                importada=bool(f["importada"]),
            )
            for f in filas
        ]

    _SELECT_RESUMEN = (
        "SELECT c.*, (SELECT COUNT(*) FROM turnos t WHERE t.propietario = c.propietario"
        " AND t.conversacion_id = c.id) AS n_turnos,"
        " (SELECT t.id FROM turnos t WHERE t.propietario = c.propietario AND t.conversacion_id = c.id"
        " AND t.estado = 'en_curso' ORDER BY t.orden DESC LIMIT 1) AS en_curso"
        " FROM conversaciones c"
    )

    def listar_conversaciones(
        self, propietario: str, *, q: str | None = None, limite: int = 50, antes: str | None = None
    ) -> tuple[list[ResumenConversacion], str | None]:
        """The owner's conversations, most recently updated first; with ``q``, those whose title or any turn's
        question or answer contains every word of it. ``antes`` is the cursor of the previous page."""
        condiciones = ["c.propietario = ?"]
        args: list[Any] = [propietario]
        if antes:
            condiciones.append("c.actualizada < ?")
            args.append(antes)
        terminos = normalizar(q or "").split()[:8]
        for termino in terminos:
            condiciones.append(
                "(c.busqueda LIKE ? ESCAPE '\\' OR EXISTS (SELECT 1 FROM turnos t WHERE t.propietario = c.propietario"
                " AND t.conversacion_id = c.id AND t.busqueda LIKE ? ESCAPE '\\'))"
            )
            args.extend([_patron(termino), _patron(termino)])
        sql = f"{self._SELECT_RESUMEN} WHERE {' AND '.join(condiciones)} ORDER BY c.actualizada DESC LIMIT ?"
        filas = self._leer(sql, [*args, limite + 1])
        siguiente = filas[limite - 1]["actualizada"] if len(filas) > limite else None
        resumenes = self._resumenes(filas[:limite])
        if terminos:
            for resumen in resumenes:
                resumen.extracto = self._extracto(propietario, resumen, terminos)
        return resumenes, siguiente

    def _extracto(self, propietario: str, resumen: ResumenConversacion, terminos: list[str]) -> str | None:
        filas = self._leer(
            "SELECT pregunta, resultado_json, cliente_json FROM turnos WHERE propietario = ? AND conversacion_id = ?"
            " AND busqueda LIKE ? ESCAPE '\\' ORDER BY orden LIMIT 1",
            (propietario, resumen.id, _patron(terminos[0])),
        )
        if not filas:
            return extracto(resumen.titulo, terminos)
        fila = filas[0]
        respuesta = respuesta_de(_cargar(fila["resultado_json"]), _cargar(fila["cliente_json"]))
        return extracto(fila["pregunta"], terminos) or extracto(respuesta, terminos)

    def conversacion(self, propietario: str, conversacion_id: str) -> Conversacion | None:
        filas = self._leer(
            f"{self._SELECT_RESUMEN} WHERE c.propietario = ? AND c.id = ?", (propietario, conversacion_id)
        )
        if not filas:
            return None
        resumen = self._resumenes(filas)[0]
        turnos = [
            self._turno(f)
            for f in self._leer(
                "SELECT * FROM turnos WHERE propietario = ? AND conversacion_id = ? ORDER BY orden",
                (propietario, conversacion_id),
            )
        ]
        extra = _cargar(filas[0]["extra_json"]) or {}
        return Conversacion(**resumen.model_dump(), lista_turnos=turnos, extra=extra)

    def borrar_conversacion(self, propietario: str, conversacion_id: str) -> bool:
        with self._transaccion() as conn:
            conn.execute(
                "DELETE FROM turno_eventos WHERE turno_id IN"
                " (SELECT id FROM turnos WHERE propietario = ? AND conversacion_id = ?)",
                (propietario, conversacion_id),
            )
            conn.execute(
                "DELETE FROM turnos WHERE propietario = ? AND conversacion_id = ?", (propietario, conversacion_id)
            )
            borradas = conn.execute(
                "DELETE FROM conversaciones WHERE propietario = ? AND id = ?", (propietario, conversacion_id)
            ).rowcount
        return borradas > 0

    def turnos_en_curso_de(self, propietario: str, conversacion_id: str) -> list[str]:
        filas = self._leer(
            "SELECT id FROM turnos WHERE propietario = ? AND conversacion_id = ? AND estado = 'en_curso'",
            (propietario, conversacion_id),
        )
        return [f["id"] for f in filas]

    # --- the one-time import of the browser's history -----------------------------------------------------------

    def importar(
        self,
        propietario: str,
        conversaciones: list[ConversacionCliente],
        *,
        caso_permitido: Callable[[str], bool],
    ) -> Importacion:
        """Bring the browser's conversations over. Idempotent: a conversation (or a turn) already here is never
        written again, so a second import — another tab, a retry — duplicates nothing. A case the owner does not
        own is dropped from the conversation (it stays, without its case)."""
        importadas = ya_estaban = descartadas = 0
        momento = ahora()
        with self._transaccion() as conn:
            for conv in conversaciones:
                existe = conn.execute(
                    "SELECT 1 FROM conversaciones WHERE propietario = ? AND id = ?", (propietario, conv.id)
                ).fetchone()
                if existe:
                    ya_estaban += 1
                    continue
                turnos = [t for t in conv.turns if (t.userText or "").strip()]
                if not turnos:
                    descartadas += 1
                    continue
                case_id = conv.caseId if conv.caseId and caso_permitido(conv.caseId) else None
                actualizada = (
                    datetime.fromtimestamp(conv.updatedAt / 1000, tz=UTC)
                    if conv.updatedAt and 0 < conv.updatedAt < 1e14
                    else momento
                )
                titulo = " ".join(conv.title.split()) or titulo_de(turnos[0].userText)
                extra = {"facts": conv.facts, "obligations": conv.obligations}
                conn.execute(
                    "INSERT INTO conversaciones (propietario, id, titulo, case_id, periodo_fiscal, creada, actualizada,"
                    " importada, extra_json, busqueda) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
                    (
                        propietario,
                        conv.id,
                        titulo[:500],
                        case_id,
                        conv.taxPeriod,
                        _ts(actualizada),
                        _ts(actualizada),
                        _json(extra),
                        normalizar(titulo),
                    ),
                )
                orden = 0
                for turno in turnos:
                    datos = turno.model_dump(mode="json")
                    texto = _json(datos)
                    if len(texto.encode("utf-8")) > MAX_TURNO_IMPORTADO_BYTES:
                        descartadas += 1
                        continue
                    orden += 1
                    duracion = int(turno.elapsedMs) if turno.elapsedMs and turno.elapsedMs > 0 else None
                    conn.execute(
                        "INSERT OR IGNORE INTO turnos (id, propietario, conversacion_id, case_id, orden, pregunta,"
                        " estado, creado, actualizado, terminado, duracion_ms, cliente_json, busqueda)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            f"imp_{propietario}_{conv.id}_{turno.id}"[:200],
                            propietario,
                            conv.id,
                            case_id,
                            orden,
                            turno.userText,
                            "fallido" if turno.errored else "terminado",
                            _ts(actualizada),
                            _ts(actualizada),
                            _ts(actualizada),
                            duracion,
                            texto,
                            _busqueda(turno.userText, turno.envelope.answer),
                        ),
                    )
                importadas += 1
            conn.execute(
                "INSERT INTO turnos_importaciones (propietario, momento, importadas, ya_estaban, descartadas)"
                " VALUES (?, ?, ?, ?, ?) ON CONFLICT (propietario) DO UPDATE SET momento = excluded.momento,"
                " importadas = turnos_importaciones.importadas + excluded.importadas,"
                " ya_estaban = excluded.ya_estaban, descartadas = turnos_importaciones.descartadas"
                " + excluded.descartadas",
                (propietario, _ts(momento), importadas, ya_estaban, descartadas),
            )
        return Importacion(momento=momento, importadas=importadas, ya_estaban=ya_estaban, descartadas=descartadas)

    def importacion(self, propietario: str) -> Importacion | None:
        filas = self._leer("SELECT * FROM turnos_importaciones WHERE propietario = ?", (propietario,))
        if not filas:
            return None
        f = filas[0]
        return Importacion(
            momento=datetime.fromisoformat(f["momento"]),
            importadas=f["importadas"],
            ya_estaban=f["ya_estaban"],
            descartadas=f["descartadas"],
        )

    # --- turns --------------------------------------------------------------------------------------------------

    @staticmethod
    def _turno(f: sqlite3.Row) -> TurnoGuardado:
        coste = f["coste_usd"]
        return TurnoGuardado(
            id=f["id"],
            conversacion_id=f["conversacion_id"],
            case_id=f["case_id"],
            orden=f["orden"],
            pregunta=f["pregunta"],
            estado=f["estado"],
            motivo=f["motivo"],
            creado=datetime.fromisoformat(f["creado"]),
            actualizado=datetime.fromisoformat(f["actualizado"]),
            terminado=_fecha(f["terminado"]),
            duracion_ms=f["duracion_ms"],
            coste_usd=None if coste is None else Decimal(str(coste)).quantize(Decimal("0.000001")),
            eventos=f["eventos"],
            resultado=_cargar(f["resultado_json"]),
            error=_cargar(f["error_json"]),
            importado=_cargar(f["cliente_json"]),
        )

    def crear_turno(
        self,
        turno_id: str,
        *,
        propietario: str,
        conversacion_id: str,
        case_id: str | None,
        pregunta: str,
        proceso: str,
    ) -> TurnoGuardado:
        self.asegurar_conversacion(propietario, conversacion_id, pregunta=pregunta, case_id=case_id)
        momento = _ts(ahora())
        with self._transaccion() as conn:
            fila = conn.execute(
                "SELECT COALESCE(MAX(orden), 0) FROM turnos WHERE propietario = ? AND conversacion_id = ?",
                (propietario, conversacion_id),
            ).fetchone()
            conn.execute(
                "INSERT INTO turnos (id, propietario, conversacion_id, case_id, orden, pregunta, estado, creado,"
                " actualizado, proceso, busqueda) VALUES (?, ?, ?, ?, ?, ?, 'en_curso', ?, ?, ?, ?)",
                (
                    turno_id,
                    propietario,
                    conversacion_id,
                    case_id,
                    int(fila[0]) + 1,
                    pregunta,
                    momento,
                    momento,
                    proceso,
                    _busqueda(pregunta),
                ),
            )
        turno = self.turno(turno_id)
        assert turno is not None
        return turno

    def turno(self, turno_id: str, *, propietario: str | None = None) -> TurnoGuardado | None:
        sql, args = "SELECT * FROM turnos WHERE id = ?", [turno_id]
        if propietario is not None:
            sql += " AND propietario = ?"
            args.append(propietario)
        filas = self._leer(sql, args)
        return self._turno(filas[0]) if filas else None

    def proceso_de(self, turno_id: str) -> str | None:
        filas = self._leer("SELECT proceso FROM turnos WHERE id = ?", (turno_id,))
        return filas[0]["proceso"] if filas else None

    def anadir_eventos(self, turno_id: str, eventos: list[EventoTurno]) -> None:
        """Append events (and refresh the turn's ``actualizado``: the heartbeat other processes read)."""
        if not eventos:
            return
        with self._transaccion() as conn:
            if conn.execute("SELECT 1 FROM turnos WHERE id = ?", (turno_id,)).fetchone() is None:
                return  # erased with its conversation while it ran: nothing to keep
            conn.executemany(
                "INSERT OR IGNORE INTO turno_eventos (turno_id, seq, nombre, datos_json) VALUES (?, ?, ?, ?)",
                [(turno_id, e.seq, e.nombre, _json(e.datos)) for e in eventos],
            )
            conn.execute(
                "UPDATE turnos SET eventos = MAX(eventos, ?), actualizado = ? WHERE id = ?",
                (max(e.seq for e in eventos), _ts(ahora()), turno_id),
            )

    def latido(self, turno_id: str) -> None:
        with self._transaccion() as conn:
            conn.execute(
                "UPDATE turnos SET actualizado = ? WHERE id = ? AND estado = 'en_curso'", (_ts(ahora()), turno_id)
            )

    def eventos(self, turno_id: str, *, desde: int = 0) -> list[EventoTurno]:
        filas = self._leer(
            "SELECT seq, nombre, datos_json FROM turno_eventos WHERE turno_id = ? AND seq > ? ORDER BY seq",
            (turno_id, desde),
        )
        return [EventoTurno(seq=f["seq"], nombre=f["nombre"], datos=json.loads(f["datos_json"])) for f in filas]

    def terminar_turno(
        self,
        turno_id: str,
        estado: str,
        *,
        motivo: str | None = None,
        resultado: dict[str, Any] | None = None,
        error: dict[str, Any] | None = None,
        duracion_ms: int | None = None,
        coste_usd: Decimal | None = None,
    ) -> bool:
        """Close a running turn (once: a turn already closed is left as it is). True when this call closed it."""
        momento = _ts(ahora())
        with self._transaccion() as conn:
            fila = conn.execute(
                "SELECT propietario, conversacion_id, pregunta FROM turnos WHERE id = ? AND estado = 'en_curso'",
                (turno_id,),
            ).fetchone()
            if fila is None:
                return False
            respuesta = respuesta_de(resultado, None)
            conn.execute(
                "UPDATE turnos SET estado = ?, motivo = ?, resultado_json = ?, error_json = ?, terminado = ?,"
                " actualizado = ?, duracion_ms = ?, coste_usd = ?, busqueda = ? WHERE id = ?",
                (
                    estado,
                    motivo,
                    None if resultado is None else _json(resultado),
                    None if error is None else _json(error),
                    momento,
                    momento,
                    duracion_ms,
                    None if coste_usd is None else float(coste_usd),
                    _busqueda(fila["pregunta"], respuesta),
                    turno_id,
                ),
            )
            conn.execute(
                "UPDATE conversaciones SET actualizada = ? WHERE propietario = ? AND id = ?",
                (momento, fila["propietario"], fila["conversacion_id"]),
            )
        return True

    def huerfanos(self, *, proceso: str, latido_antes_de: datetime) -> list[str]:
        """Running turns of ANOTHER process that stopped beating: that process is gone."""
        filas = self._leer(
            "SELECT id FROM turnos WHERE estado = 'en_curso' AND (proceso IS NULL OR proceso != ?) AND actualizado < ?",
            (proceso, _ts(latido_antes_de)),
        )
        return [f["id"] for f in filas]

    def en_curso_de_proceso(self, proceso: str) -> list[str]:
        filas = self._leer("SELECT id FROM turnos WHERE estado = 'en_curso' AND proceso = ?", (proceso,))
        return [f["id"] for f in filas]

    # --- research jobs ------------------------------------------------------------------------------------------

    @staticmethod
    def _encargo(f: sqlite3.Row) -> EncargoGuardado:
        return EncargoGuardado(
            id=f["id"],
            tipo=f["tipo"],
            case_id=f["case_id"],
            titulo=f["titulo"],
            estado=f["estado"],
            fase=f["fase"],
            creado=datetime.fromisoformat(f["creado"]),
            actualizado=datetime.fromisoformat(f["actualizado"]),
            terminado=_fecha(f["terminado"]),
            peticion=json.loads(f["peticion_json"]),
            resultado=_cargar(f["resultado_json"]),
            error=f["error"],
        )

    def crear_encargo(
        self,
        encargo_id: str,
        *,
        propietario: str,
        tipo: str,
        case_id: str | None,
        titulo: str,
        peticion: dict[str, Any],
        proceso: str,
    ) -> EncargoGuardado:
        momento = _ts(ahora())
        with self._transaccion() as conn:
            conn.execute(
                "INSERT INTO encargos (id, propietario, tipo, case_id, titulo, estado, fase, creado, actualizado,"
                " proceso, peticion_json) VALUES (?, ?, ?, ?, ?, 'en_cola', 'En cola', ?, ?, ?, ?)",
                (encargo_id, propietario, tipo, case_id, titulo, momento, momento, proceso, _json(peticion)),
            )
        encargo = self.encargo(encargo_id)
        assert encargo is not None
        return encargo

    def encargo(self, encargo_id: str, *, propietario: str | None = None) -> EncargoGuardado | None:
        sql, args = "SELECT * FROM encargos WHERE id = ?", [encargo_id]
        if propietario is not None:
            sql += " AND propietario = ?"
            args.append(propietario)
        filas = self._leer(sql, args)
        return self._encargo(filas[0]) if filas else None

    def encargos_de(self, propietario: str, *, case_id: str | None = None, limite: int = 100) -> list[EncargoGuardado]:
        sql, args = "SELECT * FROM encargos WHERE propietario = ?", [propietario]
        if case_id is not None:
            sql += " AND case_id = ?"
            args.append(case_id)
        filas = self._leer(sql + " ORDER BY actualizado DESC LIMIT ?", [*args, limite])
        return [self._encargo(f) for f in filas]

    def actualizar_encargo(
        self,
        encargo_id: str,
        *,
        estado: str | None = None,
        fase: str | None = None,
        resultado: dict[str, Any] | None = None,
        error: str | None = None,
        solo_si_en_marcha: bool = True,
    ) -> bool:
        """Move a job on. A job already in a final state is left alone (``solo_si_en_marcha``). True if written."""
        from asistente.plataforma.turnos.modelo import FINALES_INVESTIGACION

        momento = _ts(ahora())
        with self._transaccion() as conn:
            fila = conn.execute("SELECT estado FROM encargos WHERE id = ?", (encargo_id,)).fetchone()
            if fila is None or (solo_si_en_marcha and fila["estado"] in FINALES_INVESTIGACION):
                return False
            final = estado is not None and estado in FINALES_INVESTIGACION
            conn.execute(
                "UPDATE encargos SET estado = COALESCE(?, estado), fase = COALESCE(?, fase),"
                " resultado_json = COALESCE(?, resultado_json), error = COALESCE(?, error), actualizado = ?,"
                " terminado = CASE WHEN ? THEN ? ELSE terminado END WHERE id = ?",
                (
                    estado,
                    fase,
                    None if resultado is None else _json(resultado),
                    error,
                    momento,
                    int(final),
                    momento,
                    encargo_id,
                ),
            )
        return True

    def borrar_encargo(self, propietario: str, encargo_id: str) -> bool:
        with self._transaccion() as conn:
            return (
                conn.execute(
                    "DELETE FROM encargos WHERE id = ? AND propietario = ?", (encargo_id, propietario)
                ).rowcount
                > 0
            )

    def encargos_huerfanos(self, *, proceso: str) -> list[str]:
        """Jobs left running by another process (a restart): nothing runs them any more."""
        filas = self._leer(
            "SELECT id FROM encargos WHERE estado IN ('en_cola', 'en_curso') AND (proceso IS NULL OR proceso != ?)",
            (proceso,),
        )
        return [f["id"] for f in filas]

    # --- the account's data -------------------------------------------------------------------------------------

    def exportar(self, propietario: str) -> dict[str, Any]:
        """Everything kept for the owner: conversations with their turns (no stream events), and the jobs."""
        conversaciones = []
        for fila in self._leer(
            "SELECT id FROM conversaciones WHERE propietario = ? ORDER BY actualizada DESC", (propietario,)
        ):
            conv = self.conversacion(propietario, fila["id"])
            if conv is not None:
                conversaciones.append(conv.model_dump(mode="json"))
        return {
            "conversaciones": conversaciones,
            "encargos": [e.model_dump(mode="json") for e in self.encargos_de(propietario, limite=10_000)],
        }


__all__ = ["AlmacenTurnos", "ahora", "extracto", "normalizar", "respuesta_de", "titulo_de"]
