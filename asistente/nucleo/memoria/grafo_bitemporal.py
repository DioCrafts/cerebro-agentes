"""Native Bitemporal Knowledge Graph (`nucleo.memoria.grafo_bitemporal`).

Embedded, zero-daemon SQLite WAL + FTS5 + shared :class:`Embedder` / :class:`CrossEncoderReranker`
bitemporal knowledge graph inspired by Graphiti / Zep:

* **Bi-Temporal Validity**: every extracted fact edge tracks two orthogonal timelines:
  - *World validity* (`valid_from` .. `valid_to`): when the fact was true in reality.
  - *System transaction time* (`recorded_at` .. `superseded_at`): when the assistant learnt
    and superseded the fact.
* **Automatic Contradiction Superseding**: when a user states a newer value for an active
  ``(sujeto, predicado)`` slot (e.g., «me he cambiado de comercializadora a Octopus»,
  «ahora vivo en Valencia», «subrogué la hipoteca a CaixaBank»), the previous active edge is
  closed (`valid_to = nueva_valid_from`, `superseded_at = recorded_at`) rather than deleted or
  blindly coexisting as a contradiction, preserving point-in-time historical queries!
* **Single Shared Embedder & Reranker**: reuses `conocimiento.llm.embeddings` and
  `conocimiento.llm.reranker` in-process with zero background daemons.
* **Clinical Vault Invariant**: strictly refuses `dominio == "salud"` edges so clinical data
  lives exclusively in `BovedaSalud`.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
import json
import math
from pathlib import Path
import re
import sqlite3
import struct
import threading
from typing import Any, Literal
from uuid import uuid4

from asistente.conocimiento.llm.embeddings import Embedder, create_embeddings
from asistente.conocimiento.llm.reranker import CrossEncoderReranker, create_reranker

TipoAristaMemoria = Literal["hecho", "vivencia", "observacion"]


def _a_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    asegurado = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    return asegurado.astimezone(UTC).isoformat()


def _desde_iso(valor: str | None) -> datetime | None:
    if not valor:
        return None
    try:
        dt = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _empaquetar_f32(vec: Sequence[float]) -> bytes:
    norma = math.sqrt(sum(float(x) * float(x) for x in vec)) or 1.0
    normalizado = [float(x) / norma for x in vec]
    return struct.pack(f"<{len(normalizado)}f", *normalizado)


def _desempaquetar_f32(blob: bytes) -> tuple[float, ...]:
    if not blob:
        return ()
    n = len(blob) // 4
    return struct.unpack(f"<{n}f", blob[: n * 4])


def _coseno(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


# Deterministic Spanish relational extractors for canonical (sujeto, predicado, objeto, dominio) edges
_PATRONES_PREDICADO: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "comercializadora_luz",
        "energia",
        re.compile(
            r"(?:comercializadora(?:\s+de\s+luz)?|luz\s+con|electricidad\s+con|cambiado\s+(?:la\s+luz\s+)?a)\s+"
            r"([A-ZÁÉÍÓÚÑa-záéíóúñ0-9][A-ZÁÉÍÓÚÑa-záéíóúñ0-9 ._-]{1,40})",
            re.IGNORECASE,
        ),
    ),
    (
        "entidad_hipoteca",
        "hipoteca",
        re.compile(
            r"(?:hipoteca\s+(?:con|en)|subrog(?:ué|ado|ar)\s+(?:la\s+hipoteca\s+)?a)\s+"
            r"([A-ZÁÉÍÓÚÑa-záéíóúñ0-9][A-ZÁÉÍÓÚÑa-záéíóúñ0-9 ._-]{1,40})",
            re.IGNORECASE,
        ),
    ),
    (
        "residencia_habitual",
        "inmobiliario",
        re.compile(
            r"(?:vivo\s+en|resido\s+en|me\s+he\s+mudado\s+a|nos\s+mudamos\s+a)\s+"
            r"([A-ZÁÉÍÓÚÑa-záéíóúñ][A-ZÁÉÍÓÚÑa-záéíóúñ -]{1,40})",
            re.IGNORECASE,
        ),
    ),
    (
        "salario_bruto_anual",
        "trabajo",
        re.compile(
            r"(?:sueldo(?:\s+bruto)?|salario(?:\s+bruto)?|cobro|gano)\s+(?:es\s+de\s+|de\s+|ahora\s+)?"
            r"([0-9][0-9.,]*\s*(?:€|euros|eur)(?:\s*(?:al\s+año|anuales|/año|/mes))?)",
            re.IGNORECASE,
        ),
    ),
    (
        "potencia_contratada",
        "energia",
        re.compile(
            r"(?:potencia(?:\s+contratada)?\s+(?:de|es|a))\s+([0-9]+(?:[.,][0-9]+)?\s*kW)",
            re.IGNORECASE,
        ),
    ),
    (
        "alquiler_mensual",
        "inmobiliario",
        re.compile(
            r"(?:pago\s+de\s+alquiler|alquiler\s+(?:de|es\s+de))\s+([0-9][0-9.,]*\s*(?:€|euros|eur))",
            re.IGNORECASE,
        ),
    ),
)

_VERBOS_VIVENCIA = re.compile(
    r"\b(firmé|firme|compré|compre|vendí|vendi|cambié|cambie|mudé|mude|solicité|solicite|cancelé|cancele)\b",
    re.IGNORECASE,
)


def extraer_hechos_estructurados(texto: str) -> list[tuple[TipoAristaMemoria, str, str, str, str]]:
    """Extract `(tipo, sujeto, predicado, objeto, dominio)` tuples from clean Spanish user text."""
    limpio = " ".join((texto or "").split()).strip()
    if not limpio:
        return []

    hallazgos: list[tuple[TipoAristaMemoria, str, str, str, str]] = []
    for predicado, dominio, patron in _PATRONES_PREDICADO:
        m = patron.search(limpio)
        if m:
            objeto = m.group(1).strip(" .,;:!?")
            if objeto:
                hallazgos.append(("hecho", "usuario", predicado, objeto, dominio))

    if not hallazgos:
        tipo: TipoAristaMemoria = "vivencia" if _VERBOS_VIVENCIA.search(limpio) else "hecho"
        # Keyed by unique predicate when unstructured so independent statements don't overwrite each other,
        # unless corrected explicitly via `corregir_arista`.
        predicado_unico = f"declaracion_{uuid4().hex[:10]}"
        hallazgos.append((tipo, "usuario", predicado_unico, limpio[:500], "general"))

    return hallazgos


@dataclass(frozen=True)
class EpisodioMemoria:
    documento_id: str
    banco_id: str
    conversacion_id: str | None
    texto_original: str
    recorded_at: datetime
    etiquetas: tuple[str, ...] = ()
    metadatos: dict[str, Any] | None = None


@dataclass(frozen=True)
class AristaBitemporal:
    id: str
    banco_id: str
    documento_id: str | None
    conversacion_id: str | None
    tipo: TipoAristaMemoria
    sujeto: str
    predicado: str
    objeto: str
    dominio: str
    texto: str
    valid_from: datetime
    valid_to: datetime | None
    recorded_at: datetime
    superseded_at: datetime | None
    corregido: bool = False
    cita_fuente: str | None = None
    puntuacion: float = 0.0

    @property
    def vigente(self) -> bool:
        return self.valid_to is None and self.superseded_at is None


ESQUEMA_GRAFO_SQL = """
CREATE TABLE IF NOT EXISTS episodios_memoria (
    documento_id TEXT NOT NULL,
    banco_id TEXT NOT NULL,
    conversacion_id TEXT,
    texto_original TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    etiquetas_json TEXT NOT NULL DEFAULT '[]',
    metadatos_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (banco_id, documento_id)
);
CREATE INDEX IF NOT EXISTS idx_episodios_banco_conv
    ON episodios_memoria (banco_id, conversacion_id, recorded_at);

CREATE TABLE IF NOT EXISTS aristas_bitemporales (
    id TEXT PRIMARY KEY,
    banco_id TEXT NOT NULL,
    documento_id TEXT,
    conversacion_id TEXT,
    tipo TEXT NOT NULL,
    sujeto TEXT NOT NULL,
    predicado TEXT NOT NULL,
    objeto TEXT NOT NULL,
    dominio TEXT NOT NULL DEFAULT 'general',
    texto TEXT NOT NULL,
    valid_from TEXT NOT NULL,
    valid_to TEXT,
    recorded_at TEXT NOT NULL,
    superseded_at TEXT,
    invalidada_motivo TEXT,
    corregido INTEGER NOT NULL DEFAULT 0,
    vector_f32 BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_aristas_banco_slot
    ON aristas_bitemporales (banco_id, sujeto, predicado, superseded_at);
CREATE INDEX IF NOT EXISTS idx_aristas_banco_doc
    ON aristas_bitemporales (banco_id, documento_id);
"""


class GrafoMemoriaBitemporal:
    """Thread-safe embedded Bitemporal Knowledge Graph with Hybrid Dense + Lexical + Reranker recall."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        embedder: Embedder | None = None,
        reranker: CrossEncoderReranker | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self._embedder = embedder or create_embeddings(backend="simhash")
        self._reranker = reranker or create_reranker(backend="lexical_cross")
        self._write_lock = threading.Lock()
        self._inicializar()

    def _conectar(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA secure_delete=ON;")
        return conn

    def _inicializar(self) -> None:
        with self._write_lock, self._conectar() as conn:
            conn.executescript(ESQUEMA_GRAFO_SQL)

    def retener_episodio(
        self,
        banco_id: str,
        *,
        documento_id: str,
        contenido: str,
        fecha_evento: datetime | None = None,
        conversacion_id: str | None = None,
        etiquetas: Sequence[str] = (),
        metadatos: dict[str, Any] | None = None,
        corregido: bool = False,
        hechos_explicitos: Sequence[tuple[TipoAristaMemoria, str, str, str, str]] | None = None,
    ) -> list[AristaBitemporal]:
        """Record an episode and upsert bitemporal edges, superseding contradicted active slots."""
        ahora = datetime.now(UTC)
        momento_valido = (fecha_evento if fecha_evento else ahora)
        if momento_valido.tzinfo is None:
            momento_valido = momento_valido.replace(tzinfo=UTC)

        extraidos = list(hechos_explicitos) if hechos_explicitos is not None else extraer_hechos_estructurados(contenido)
        for _tipo, _suj, _pred, _obj, dom in extraidos:
            if dom == "salud":
                raise PermissionError(
                    "Los datos clínicos ('salud') están prohibidos en GrafoMemoriaBitemporal; usa BovedaSalud."
                )

        textos_arista: list[str] = []
        normalizados: list[tuple[TipoAristaMemoria, str, str, str, str, str]] = []
        for tipo, sujeto, predicado, objeto, dominio in extraidos:
            if predicado.startswith("declaracion_"):
                texto_legible = objeto
            else:
                etiqueta_pred = predicado.replace("_", " ")
                texto_legible = f"{etiqueta_pred.capitalize()}: {objeto} (según: {contenido[:220]})"
            textos_arista.append(texto_legible)
            normalizados.append((tipo, sujeto, predicado, objeto, dominio, texto_legible))

        vectores = self._embedder.embed_documents(textos_arista) if textos_arista else []
        blobs = [_empaquetar_f32(v) for v in vectores]

        creadas: list[AristaBitemporal] = []
        with self._write_lock, self._conectar() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO episodios_memoria
                    (documento_id, banco_id, conversacion_id, texto_original, recorded_at, etiquetas_json, metadatos_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    documento_id,
                    banco_id,
                    conversacion_id,
                    contenido,
                    _a_iso(momento_valido),
                    json.dumps(list(etiquetas), ensure_ascii=False),
                    json.dumps(metadatos or {}, ensure_ascii=False),
                ),
            )

            for (tipo, sujeto, predicado, objeto, dominio, texto_legible), blob in zip(normalizados, blobs):
                # Bitemporal contradiction check on canonical (sujeto, predicado) slots
                if not predicado.startswith("declaracion_"):
                    previas = conn.execute(
                        """
                        SELECT id, objeto FROM aristas_bitemporales
                        WHERE banco_id = ? AND sujeto = ? AND predicado = ?
                          AND superseded_at IS NULL AND valid_to IS NULL
                        """,
                        (banco_id, sujeto, predicado),
                    ).fetchall()
                    for prev in previas:
                        if str(prev["objeto"]).strip().lower() != objeto.strip().lower():
                            conn.execute(
                                """
                                UPDATE aristas_bitemporales
                                SET valid_to = ?, superseded_at = ?, invalidada_motivo = ?
                                WHERE id = ?
                                """,
                                (
                                    _a_iso(momento_valido),
                                    _a_iso(ahora),
                                    f"sustituido por nuevo valor: {objeto}",
                                    str(prev["id"]),
                                ),
                            )
                            # Record a derived bitemporal consolidation observation
                            obs_id = f"obs_{uuid4().hex[:14]}"
                            obs_txt = (
                                f"Cambio registrado en {predicado.replace('_', ' ')}: "
                                f"pasó de «{prev['objeto']}» a «{objeto}»."
                            )
                            obs_vec = _empaquetar_f32(self._embedder.embed_query(obs_txt))
                            conn.execute(
                                """
                                INSERT INTO aristas_bitemporales (
                                    id, banco_id, documento_id, conversacion_id, tipo,
                                    sujeto, predicado, objeto, dominio, texto,
                                    valid_from, valid_to, recorded_at, superseded_at,
                                    corregido, vector_f32
                                ) VALUES (?, ?, ?, ?, 'observacion', ?, ?, ?, ?, ?, ?, NULL, ?, NULL, 0, ?)
                                """,
                                (
                                    obs_id,
                                    banco_id,
                                    documento_id,
                                    conversacion_id,
                                    sujeto,
                                    f"evolucion_{predicado}",
                                    objeto,
                                    dominio,
                                    obs_txt,
                                    _a_iso(momento_valido),
                                    _a_iso(ahora),
                                    obs_vec,
                                ),
                            )

                arista_id = f"mem_{uuid4().hex[:16]}"
                conn.execute(
                    """
                    INSERT INTO aristas_bitemporales (
                        id, banco_id, documento_id, conversacion_id, tipo,
                        sujeto, predicado, objeto, dominio, texto,
                        valid_from, valid_to, recorded_at, superseded_at,
                        corregido, vector_f32
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, NULL, ?, ?)
                    """,
                    (
                        arista_id,
                        banco_id,
                        documento_id,
                        conversacion_id,
                        tipo,
                        sujeto,
                        predicado,
                        objeto,
                        dominio,
                        texto_legible,
                        _a_iso(momento_valido),
                        _a_iso(ahora),
                        1 if corregido else 0,
                        blob,
                    ),
                )
                creadas.append(
                    AristaBitemporal(
                        id=arista_id,
                        banco_id=banco_id,
                        documento_id=documento_id,
                        conversacion_id=conversacion_id,
                        tipo=tipo,
                        sujeto=sujeto,
                        predicado=predicado,
                        objeto=objeto,
                        dominio=dominio,
                        texto=texto_legible,
                        valid_from=momento_valido,
                        valid_to=None,
                        recorded_at=ahora,
                        superseded_at=None,
                        corregido=corregido,
                        cita_fuente=contenido[:400],
                        puntuacion=1.0,
                    )
                )
            conn.commit()
        return creadas

    def recordar(
        self,
        banco_id: str,
        consulta: str,
        *,
        limite: int = 8,
        excluir_conversacion_id: str | None = None,
        en_vigor_en: datetime | None = None,
        incluir_historico: bool = False,
    ) -> list[AristaBitemporal]:
        """Hybrid Dense + Lexical + Temporal + Cross-Encoder recall over bitemporal edges."""
        consulta_limpia = (consulta or "").strip()
        if not consulta_limpia:
            return []

        with self._conectar() as conn:
            sql = """
                SELECT a.*, e.texto_original AS cita_fuente
                FROM aristas_bitemporales a
                LEFT JOIN episodios_memoria e
                  ON a.banco_id = e.banco_id AND a.documento_id = e.documento_id
                WHERE a.banco_id = ?
            """
            params: list[Any] = [banco_id]
            if excluir_conversacion_id:
                sql += " AND (a.conversacion_id IS NULL OR a.conversacion_id != ?)"
                params.append(excluir_conversacion_id)

            if en_vigor_en is not None:
                iso_ref = _a_iso(en_vigor_en)
                sql += " AND a.valid_from <= ? AND (a.valid_to IS NULL OR a.valid_to > ?)"
                params.extend([iso_ref, iso_ref])
            elif not incluir_historico:
                sql += " AND a.superseded_at IS NULL AND a.valid_to IS NULL"

            filas = conn.execute(sql, params).fetchall()

        if not filas:
            return []

        vec_q = _desempaquetar_f32(_empaquetar_f32(self._embedder.embed_query(consulta_limpia)))
        tokens_q = {t for t in re.findall(r"[a-záéíóúñ0-9]{3,}", consulta_limpia.lower())}

        pre_puntuadas: list[tuple[float, sqlite3.Row]] = []
        for fila in filas:
            vec_doc = _desempaquetar_f32(bytes(fila["vector_f32"]))
            sim = max(0.0, _coseno(vec_q, vec_doc))
            texto_doc = f"{fila['predicado']} {fila['objeto']} {fila['texto']} {fila['cita_fuente'] or ''}".lower()
            solapamiento = sum(1 for t in tokens_q if t in texto_doc)
            lex = solapamiento / max(1, len(tokens_q)) if tokens_q else 0.0
            score_1 = sim * 0.65 + lex * 0.35
            pre_puntuadas.append((score_1, fila))

        pre_puntuadas.sort(key=lambda x: x[0], reverse=True)
        candidatas = pre_puntuadas[: max(limite * 4, 20)]

        reordenados = self._reranker.rerank(
            consulta_limpia,
            candidatas,
            texto_de=lambda par: f"{par[1]['texto']} | Fuente: {par[1]['cita_fuente'] or ''}",
            top_k=min(limite, len(candidatas)),
        )

        salida: list[AristaBitemporal] = []
        for (score_1, fila), score_rr in reordenados:
            norm_rr = 1.0 - math.exp(-max(0.0, float(score_rr)) / 6.0)
            punt_final = max(0.0, min(1.0, round(score_1 * 0.45 + norm_rr * 0.55, 4)))
            salida.append(self._fila_a_arista(fila, puntuacion=punt_final))
        return salida

    def listar_aristas(
        self,
        banco_id: str,
        *,
        tipos: Iterable[TipoAristaMemoria] = ("hecho", "vivencia"),
        documento_id: str | None = None,
        solo_vigentes: bool = True,
    ) -> list[AristaBitemporal]:
        tipos_lista = list(tipos)
        if not tipos_lista:
            return []
        marcadores = ",".join("?" for _ in tipos_lista)
        sql = f"""
            SELECT a.*, e.texto_original AS cita_fuente
            FROM aristas_bitemporales a
            LEFT JOIN episodios_memoria e
              ON a.banco_id = e.banco_id AND a.documento_id = e.documento_id
            WHERE a.banco_id = ? AND a.tipo IN ({marcadores})
        """
        params: list[Any] = [banco_id, *tipos_lista]
        if solo_vigentes:
            sql += " AND a.superseded_at IS NULL AND a.valid_to IS NULL"
        if documento_id is not None:
            sql += " AND a.documento_id = ?"
            params.append(documento_id)
        sql += " ORDER BY a.recorded_at DESC"
        with self._conectar() as conn:
            filas = conn.execute(sql, params).fetchall()
        return [self._fila_a_arista(f) for f in filas]

    def obtener_arista(self, banco_id: str, arista_id: str) -> AristaBitemporal | None:
        with self._conectar() as conn:
            fila = conn.execute(
                """
                SELECT a.*, e.texto_original AS cita_fuente
                FROM aristas_bitemporales a
                LEFT JOIN episodios_memoria e
                  ON a.banco_id = e.banco_id AND a.documento_id = e.documento_id
                WHERE a.banco_id = ? AND a.id = ?
                """,
                (banco_id, arista_id),
            ).fetchone()
        return self._fila_a_arista(fila) if fila is not None else None

    def invalidar_arista(self, banco_id: str, arista_id: str, *, motivo: str) -> bool:
        ahora_iso = _a_iso(datetime.now(UTC))
        with self._write_lock, self._conectar() as conn:
            cur = conn.execute(
                """
                UPDATE aristas_bitemporales
                SET valid_to = COALESCE(valid_to, ?),
                    superseded_at = COALESCE(superseded_at, ?),
                    invalidada_motivo = ?
                WHERE banco_id = ? AND id = ?
                """,
                (ahora_iso, ahora_iso, motivo, banco_id, arista_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def listar_episodios(
        self,
        banco_id: str,
        *,
        conversacion_id: str | None = None,
    ) -> list[EpisodioMemoria]:
        sql = "SELECT * FROM episodios_memoria WHERE banco_id = ?"
        params: list[Any] = [banco_id]
        if conversacion_id is not None:
            sql += " AND conversacion_id = ?"
            params.append(conversacion_id)
        sql += " ORDER BY recorded_at ASC"
        with self._conectar() as conn:
            filas = conn.execute(sql, params).fetchall()
        return [
            EpisodioMemoria(
                documento_id=str(f["documento_id"]),
                banco_id=str(f["banco_id"]),
                conversacion_id=str(f["conversacion_id"]) if f["conversacion_id"] else None,
                texto_original=str(f["texto_original"]),
                recorded_at=_desde_iso(str(f["recorded_at"])) or datetime.now(UTC),
                etiquetas=tuple(json.loads(str(f["etiquetas_json"] or "[]"))),
                metadatos=json.loads(str(f["metadatos_json"] or "{}")),
            )
            for f in filas
        ]

    def obtener_episodio(self, banco_id: str, documento_id: str) -> EpisodioMemoria | None:
        with self._conectar() as conn:
            f = conn.execute(
                "SELECT * FROM episodios_memoria WHERE banco_id = ? AND documento_id = ?",
                (banco_id, documento_id),
            ).fetchone()
        if f is None:
            return None
        return EpisodioMemoria(
            documento_id=str(f["documento_id"]),
            banco_id=str(f["banco_id"]),
            conversacion_id=str(f["conversacion_id"]) if f["conversacion_id"] else None,
            texto_original=str(f["texto_original"]),
            recorded_at=_desde_iso(str(f["recorded_at"])) or datetime.now(UTC),
            etiquetas=tuple(json.loads(str(f["etiquetas_json"] or "[]"))),
            metadatos=json.loads(str(f["metadatos_json"] or "{}")),
        )

    def borrar_documento(self, banco_id: str, documento_id: str) -> bool:
        with self._write_lock, self._conectar() as conn:
            conn.execute(
                "DELETE FROM aristas_bitemporales WHERE banco_id = ? AND documento_id = ?",
                (banco_id, documento_id),
            )
            cur = conn.execute(
                "DELETE FROM episodios_memoria WHERE banco_id = ? AND documento_id = ?",
                (banco_id, documento_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def borrar_banco(self, banco_id: str) -> None:
        with self._write_lock, self._conectar() as conn:
            conn.execute("DELETE FROM aristas_bitemporales WHERE banco_id = ?", (banco_id,))
            conn.execute("DELETE FROM episodios_memoria WHERE banco_id = ?", (banco_id,))
            conn.commit()

    @staticmethod
    def _fila_a_arista(fila: sqlite3.Row, *, puntuacion: float = 1.0) -> AristaBitemporal:
        ahora = datetime.now(UTC)
        return AristaBitemporal(
            id=str(fila["id"]),
            banco_id=str(fila["banco_id"]),
            documento_id=str(fila["documento_id"]) if fila["documento_id"] else None,
            conversacion_id=str(fila["conversacion_id"]) if fila["conversacion_id"] else None,
            tipo=fila["tipo"],
            sujeto=str(fila["sujeto"]),
            predicado=str(fila["predicado"]),
            objeto=str(fila["objeto"]),
            dominio=str(fila["dominio"]),
            texto=str(fila["texto"]),
            valid_from=_desde_iso(str(fila["valid_from"])) or ahora,
            valid_to=_desde_iso(str(fila["valid_to"])) if fila["valid_to"] else None,
            recorded_at=_desde_iso(str(fila["recorded_at"])) or ahora,
            superseded_at=_desde_iso(str(fila["superseded_at"])) if fila["superseded_at"] else None,
            corregido=bool(fila["corregido"]),
            cita_fuente=str(fila["cita_fuente"]) if fila["cita_fuente"] else None,
            puntuacion=puntuacion,
        )


__all__ = [
    "AristaBitemporal",
    "EpisodioMemoria",
    "GrafoMemoriaBitemporal",
    "TipoAristaMemoria",
    "extraer_hechos_estructurados",
]
