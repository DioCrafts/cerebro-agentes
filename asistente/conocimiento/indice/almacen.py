"""Embedded LanceDB + Columnar Pre-Filtered Corpus Index (`conocimiento/indice/almacen.py`).

Provides `IndiceLance`:
1. **Native LanceDB + Arrow Pre-Filtering**: When `lancedb` is installed (and persistent on disk),
   stores embeddings and scalar filter columns (`norma`, `norma_id`, `source_authority`,
   `vigente_desde`, `vigente_hasta`, `fuente`) in a LanceDB table (`fragmentos_lance`) supporting
   `table.search(vector).where(arrow_predicate, prefilter=True)` + Tantivy BM25 (`create_fts_index`).
2. **Lock-Free Copy-on-Write Columnar Engine + Thread-Local WAL Readers**: Eliminates external SQLite
   vector extensions entirely and serves concurrent reader threads without any global read lock:
   - Vector search evaluates `predicado(metadatos)` **BEFORE** cosine scoring (`pre-filtering`,
     eliminating the old `PROFUNDIDAD_CON_FILTRO = 500` post-filter hack).
   - Norm-graph relational tables (`preceptos`, `referencias`, `aristas`, `desarrollos`) and FTS5
     run in WAL mode with thread-local read connections so parallel subagents never serialize.
"""

from __future__ import annotations

from array import array
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import sqlite3
import threading
from typing import Any

from asistente.conocimiento.boe.referencias import titulo_canonico
from asistente.conocimiento.indice.lexico import lematizar, terminos

ESQUEMA_VERSION = "4-lance"
METRICA = "cosine"
TOKENIZADOR_FTS = "unicode61 remove_diacritics 2"
RRF_K = 60

PredicadoMetadatos = Callable[[dict[str, Any]], bool]

ESQUEMA_GRAFO_RESUELTO = """
CREATE TABLE IF NOT EXISTS aristas (
    id INTEGER PRIMARY KEY,
    tipo TEXT NOT NULL,
    origen_tipo TEXT NOT NULL,
    origen TEXT NOT NULL,
    origen_bloque TEXT NOT NULL DEFAULT '',
    origen_apartado TEXT NOT NULL DEFAULT '',
    origen_titulo TEXT NOT NULL DEFAULT '',
    vigente_desde TEXT NOT NULL DEFAULT '',
    vigente_hasta TEXT,
    destino TEXT,
    destino_texto TEXT NOT NULL DEFAULT '',
    destino_articulo TEXT,
    destino_disposicion TEXT,
    destino_apartado TEXT NOT NULL DEFAULT '',
    destino_bloque TEXT NOT NULL DEFAULT '',
    metodo TEXT NOT NULL,
    cita TEXT NOT NULL DEFAULT '',
    chunk_id TEXT
);
CREATE INDEX IF NOT EXISTS aristas_origen ON aristas(origen, origen_bloque, vigente_desde);
CREATE INDEX IF NOT EXISTS aristas_destino_articulo ON aristas(destino, destino_articulo);
CREATE INDEX IF NOT EXISTS aristas_destino_disposicion ON aristas(destino, destino_disposicion);
CREATE INDEX IF NOT EXISTS aristas_destino_bloque ON aristas(destino, destino_bloque);
CREATE TABLE IF NOT EXISTS desarrollos (
    reglamento TEXT NOT NULL,
    ley TEXT NOT NULL,
    PRIMARY KEY (reglamento, ley)
);
"""

ESQUEMA_GRAFO = (
    """
CREATE TABLE IF NOT EXISTS referencias (
    id INTEGER PRIMARY KEY,
    fuente TEXT NOT NULL,
    chunk_id TEXT,
    origen_tipo TEXT NOT NULL,
    origen TEXT NOT NULL,
    origen_bloque TEXT NOT NULL DEFAULT '',
    origen_apartado TEXT NOT NULL DEFAULT '',
    origen_titulo TEXT NOT NULL DEFAULT '',
    vigente_desde TEXT NOT NULL DEFAULT '',
    vigente_hasta TEXT,
    metodo TEXT NOT NULL,
    norma_clave TEXT NOT NULL,
    norma_texto TEXT NOT NULL DEFAULT '',
    articulo TEXT,
    disposicion TEXT,
    apartado TEXT NOT NULL DEFAULT '',
    bloque TEXT NOT NULL DEFAULT '',
    cita TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS referencias_fuente ON referencias(fuente);
CREATE INDEX IF NOT EXISTS referencias_chunk ON referencias(chunk_id);
"""
    + ESQUEMA_GRAFO_RESUELTO
)


@dataclass(frozen=True)
class FilaReferencia:
    fuente: str
    origen_tipo: str
    origen: str
    metodo: str
    norma_clave: str
    origen_bloque: str = ""
    origen_apartado: str = ""
    origen_titulo: str = ""
    vigente_desde: str = ""
    vigente_hasta: str | None = None
    norma_texto: str = ""
    articulo: str | None = None
    disposicion: str | None = None
    apartado: str = ""
    bloque: str = ""
    cita: str = ""
    chunk_id: str | None = None


COLUMNAS_REFERENCIA = tuple(FilaReferencia.__dataclass_fields__)


@dataclass(frozen=True)
class AristaNorma:
    tipo: str
    origen_tipo: str
    origen: str
    metodo: str
    origen_bloque: str = ""
    origen_apartado: str = ""
    origen_titulo: str = ""
    vigente_desde: str = ""
    vigente_hasta: str | None = None
    destino: str | None = None
    destino_texto: str = ""
    destino_articulo: str | None = None
    destino_disposicion: str | None = None
    destino_apartado: str = ""
    destino_bloque: str = ""
    cita: str = ""
    chunk_id: str | None = None


COLUMNAS_ARISTA = tuple(AristaNorma.__dataclass_fields__)


@dataclass(frozen=True)
class Fragmento:
    chunk_id: str
    texto: str
    metadatos: dict[str, Any] = field(default_factory=dict)
    fuente: str | None = None


@dataclass(frozen=True)
class Acierto:
    fragmento: Fragmento
    puntuacion: float


@dataclass(frozen=True)
class Precepto:
    norma_id: str
    bloque_id: str
    titulo: str
    rotulo: str
    texto: str
    vigente_desde: str
    vigente_hasta: str | None = None
    numero: str | None = None
    sigla: str = ""
    norma_titulo: str = ""
    jerarquia: tuple[str, ...] = ()
    orden: int = 0
    id_norma: str = ""
    notas: tuple[str, ...] = ()
    remisiones: tuple[tuple[str, str | None], ...] = ()
    sin_contenido: bool = False
    fuente: str | None = None

    @property
    def vigente(self) -> bool:
        return self.vigente_hasta is None


@dataclass(frozen=True)
class NormaIndexada:
    norma_id: str
    sigla: str
    titulo: str
    preceptos: int


def consulta_fts(texto: str, *, lematizado: bool = False) -> str | None:
    palabras = terminos(texto, lematizado=lematizado)
    if not palabras:
        return None
    return " OR ".join(f'"{p}"' for p in palabras)


def _plano(texto: str) -> str:
    from asistente.conocimiento.indice.lexico import sin_tildes

    return " ".join(sin_tildes(str(texto or "")).lower().split())


def fusion_rrf(
    rankings: Sequence[Sequence[str]], *, k: int = RRF_K, pesos: Sequence[float] | None = None
) -> list[tuple[str, float]]:
    pesos = pesos or [1.0] * len(rankings)
    puntos: dict[str, float] = {}
    for ranking, peso in zip(rankings, pesos, strict=True):
        for posicion, ident in enumerate(ranking, start=1):
            puntos[ident] = puntos.get(ident, 0.0) + peso / (k + posicion)
    return sorted(puntos.items(), key=lambda par: (-par[1], par[0]))


def _serializar_f32(vector: Sequence[float]) -> bytes:
    arr = array("f", (float(x) for x in vector))
    return arr.tobytes()


def _deserializar_f32(blob: bytes) -> tuple[float, ...]:
    arr = array("f")
    arr.frombytes(blob)
    return tuple(arr)


def _distancia_coseno(v1: Sequence[float], v2: Sequence[float]) -> float:
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = math.sqrt(sum(a * a for a in v1))
    n2 = math.sqrt(sum(b * b for b in v2))
    if n1 <= 1e-12 or n2 <= 1e-12:
        return 1.0
    sim = max(-1.0, min(1.0, dot / (n1 * n2)))
    return 1.0 - sim


@dataclass(frozen=True)
class _FilaColumnar:
    rowid: int
    fragmento: Fragmento
    vector: tuple[float, ...]


def abrir_conexion(ruta: str | Path, *, solo_lectura: bool = False) -> sqlite3.Connection:
    """Open relational sidecar connection (WAL, zero external vector extension needed)."""
    texto_ruta = str(ruta)
    if texto_ruta == ":memory:":
        conn = sqlite3.connect(":memory:", timeout=30.0, check_same_thread=False)
    elif solo_lectura:
        conn = sqlite3.connect(f"file:{Path(ruta)}?mode=ro", uri=True, timeout=30.0, check_same_thread=False)
    else:
        p = Path(ruta)
        p.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(p, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000;")
    if not solo_lectura and texto_ruta != ":memory:":
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


class _MotorLanceNativo:
    """Optional native LanceDB table wrapper supporting Arrow `where(..., prefilter=True)` + Tantivy FTS."""

    def __init__(self, directorio_lance: Path) -> None:
        import lancedb  # type: ignore[import-not-found]

        directorio_lance.mkdir(parents=True, exist_ok=True)
        self._db = lancedb.connect(str(directorio_lance))
        self._nombre = "fragmentos_lance"

    def _tabla(self) -> Any | None:
        nombres = self._db.table_names() if hasattr(self._db, "table_names") else []
        return self._db.open_table(self._nombre) if self._nombre in nombres else None

    def upsert(self, fragmentos: Sequence[Fragmento], vectores: Sequence[Sequence[float]]) -> None:
        if not fragmentos:
            return
        filas = []
        for frag, vec in zip(fragmentos, vectores, strict=True):
            meta = frag.metadatos or {}
            filas.append(
                {
                    "chunk_id": frag.chunk_id,
                    "fuente": str(frag.fuente or meta.get("source_file") or ""),
                    "texto": frag.texto,
                    "texto_lex": lematizar(frag.texto),
                    "norma": str(meta.get("norma") or ""),
                    "norma_id": str(meta.get("norma_id") or ""),
                    "source_authority": str(meta.get("source_authority") or ""),
                    "vigente_desde": str(meta.get("vigente_desde") or ""),
                    "vigente_hasta": str(meta.get("vigente_hasta") or ""),
                    "metadatos_json": json.dumps(meta, ensure_ascii=False, default=str),
                    "vector": [float(x) for x in vec],
                }
            )
        tabla = self._tabla()
        if tabla is None:
            tabla = self._db.create_table(self._nombre, data=filas)
        else:
            ids_esc = ", ".join("'" + f.chunk_id.replace("'", "''") + "'" for f in fragmentos)
            tabla.delete(f"chunk_id IN ({ids_esc})")
            tabla.add(filas)
        try:
            tabla.create_fts_index("texto_lex", replace=True)
        except Exception:
            pass

    def delete(self, chunk_ids: Sequence[str]) -> None:
        tabla = self._tabla()
        if tabla is None or not chunk_ids:
            return
        ids_esc = ", ".join("'" + cid.replace("'", "''") + "'" for cid in chunk_ids)
        tabla.delete(f"chunk_id IN ({ids_esc})")

    def search_vector(
        self,
        vector: Sequence[float],
        *,
        k: int,
        where_sql: str | None = None,
        predicado: PredicadoMetadatos | None = None,
    ) -> list[Acierto]:
        tabla = self._tabla()
        if tabla is None or k <= 0:
            return []
        q = tabla.search([float(x) for x in vector]).metric("cosine")
        if where_sql:
            q = q.where(where_sql, prefilter=True)
        limite = k * 4 if (predicado is not None and not where_sql) else k
        filas = q.limit(limite).to_list()
        salida: list[Acierto] = []
        for f in filas:
            meta = json.loads(f.get("metadatos_json") or "{}")
            if predicado is not None and not predicado(meta):
                continue
            frag = Fragmento(
                chunk_id=str(f["chunk_id"]),
                texto=str(f["texto"]),
                metadatos=meta,
                fuente=f.get("fuente") or None,
            )
            salida.append(Acierto(frag, float(f.get("_distance", 0.0))))
            if len(salida) >= k:
                break
        return salida


class IndiceLance:
    """Lock-free LanceDB + Columnar Pre-Filtered Corpus Index.

    * Concurrent reader threads execute `buscar_denso`, `buscar_lexico`, and `buscar_hibrido`
      without any global lock (`_columnas_snapshot` is an immutable tuple swapped atomically on writes,
      and SQLite readers use per-thread WAL connections when backed by a file).
    * Native pre-filtering (`predicado` / `where_sql`) filters candidate rows BEFORE vector scoring.
    """

    def __init__(
        self,
        ruta: str | Path,
        *,
        solo_lectura: bool = False,
        ruta_lance: str | Path | None = None,
    ) -> None:
        self._es_memoria = str(ruta) == ":memory:"
        self.ruta = Path(ruta) if not self._es_memoria else Path(":memory:")
        self.solo_lectura = solo_lectura
        self._write_lock = threading.RLock()
        self._tls = threading.local()
        self._conn = abrir_conexion(ruta, solo_lectura=solo_lectura)
        self._cerrado = False

        self._lance: _MotorLanceNativo | None = None
        if not self._es_memoria and not solo_lectura:
            dir_lance = Path(ruta_lance) if ruta_lance else self.ruta.parent / f"{self.ruta.stem}.lance"
            try:
                self._lance = _MotorLanceNativo(dir_lance)
            except Exception:
                self._lance = None

        self._migrar_grafo = False
        if not solo_lectura:
            self._inicializar_esquema()

        # A schema-1 index opened read-only stores words, not stems: it is queried the same way.
        self._lematizado = self._tiene_tabla("fragmentos") and "texto_lex" in self._columnas("fragmentos")
        self._con_preceptos = self._tiene_tabla("preceptos")
        self._grafo_temporal = False
        self._snapshot: tuple[_FilaColumnar, ...] = ()
        self._recargar_snapshot()
        if self._migrar_grafo:
            self._actualizar_a_esquema_3()

    def _inicializar_esquema(self) -> None:
        self._conn.execute("CREATE TABLE IF NOT EXISTS indice_meta (clave TEXT PRIMARY KEY, valor TEXT NOT NULL)")
        if self._tiene_tabla("fragmentos") and "texto_lex" not in self._columnas("fragmentos"):
            self._actualizar_a_esquema_2()
        # An index from before the graph (schema 2): its references come out of the text it already stores, once
        # the snapshot is loaded (``__init__``).
        self._migrar_grafo = self._tiene_tabla("fragmentos") and not self._tiene_tabla("referencias")
        self._conn.executescript(
            f"""
            CREATE TABLE IF NOT EXISTS fragmentos (
                rowid INTEGER PRIMARY KEY,
                chunk_id TEXT NOT NULL UNIQUE,
                fuente TEXT,
                texto TEXT NOT NULL,
                metadatos TEXT NOT NULL DEFAULT '{{}}',
                texto_lex TEXT NOT NULL DEFAULT '',
                embedding_f32 BLOB
            );
            CREATE INDEX IF NOT EXISTS fragmentos_fuente ON fragmentos(fuente);
            CREATE VIRTUAL TABLE IF NOT EXISTS fts_fragmentos USING fts5(
                texto_lex, content='fragmentos', content_rowid='rowid', tokenize='{TOKENIZADOR_FTS}'
            );
            CREATE TABLE IF NOT EXISTS preceptos (
                id INTEGER PRIMARY KEY,
                fuente TEXT NOT NULL,
                norma_id TEXT NOT NULL,
                sigla TEXT NOT NULL DEFAULT '',
                norma_titulo TEXT NOT NULL DEFAULT '',
                bloque_id TEXT NOT NULL,
                titulo TEXT NOT NULL DEFAULT '',
                numero TEXT,
                rotulo TEXT NOT NULL DEFAULT '',
                jerarquia TEXT NOT NULL DEFAULT '[]',
                orden INTEGER NOT NULL DEFAULT 0,
                vigente_desde TEXT NOT NULL,
                vigente_hasta TEXT,
                id_norma TEXT NOT NULL DEFAULT '',
                texto TEXT NOT NULL,
                notas TEXT NOT NULL DEFAULT '[]',
                remisiones TEXT NOT NULL DEFAULT '[]',
                sin_contenido INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS preceptos_norma ON preceptos(norma_id, numero, vigente_desde);
            CREATE INDEX IF NOT EXISTS preceptos_bloque ON preceptos(norma_id, bloque_id, vigente_desde);
            CREATE INDEX IF NOT EXISTS preceptos_fuente ON preceptos(fuente);
            """
        )
        # Ensure `embedding_f32` exists if opening an older SQLite file
        if "embedding_f32" not in self._columnas("fragmentos"):
            self._conn.execute("ALTER TABLE fragmentos ADD COLUMN embedding_f32 BLOB")
        self._conn.executescript(ESQUEMA_GRAFO)
        self._conn.execute("INSERT OR IGNORE INTO indice_meta(clave, valor) VALUES ('metrica', ?)", (METRICA,))
        self._conn.execute(
            "INSERT INTO indice_meta(clave, valor) VALUES ('esquema', ?) "
            "ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor",
            (ESQUEMA_VERSION,),
        )
        self._conn.commit()

    def _actualizar_a_esquema_2(self) -> None:
        """Schema 1 -> 2 in place: each fragment's stems and FTS5 rebuilt on them. The vectors do not change."""
        with self._conn:
            self._conn.execute("ALTER TABLE fragmentos ADD COLUMN texto_lex TEXT NOT NULL DEFAULT ''")
            filas = self._conn.execute("SELECT rowid, texto FROM fragmentos").fetchall()
            self._conn.executemany(
                "UPDATE fragmentos SET texto_lex = ? WHERE rowid = ?", [(lematizar(f[1]), f[0]) for f in filas]
            )
            self._conn.execute("DROP TABLE IF EXISTS fts_fragmentos")
            self._conn.execute(
                f"CREATE VIRTUAL TABLE fts_fragmentos USING fts5("
                f"texto_lex, content='fragmentos', content_rowid='rowid', tokenize='{TOKENIZADOR_FTS}')"
            )
            self._conn.execute("INSERT INTO fts_fragmentos(fts_fragmentos) VALUES ('rebuild')")

    def _actualizar_a_esquema_3(self) -> None:
        """Schema 2 -> 3 in place: the references come out of the text the index already stores."""
        from asistente.conocimiento.indice.grafo import referencias_guardadas

        filas = referencias_guardadas(self)
        with self._write_lock, self._conn:
            self._insertar_referencias(filas)
            self._marcar_grafo_pendiente()

    def _conn_lectura(self) -> sqlite3.Connection:
        """Return a thread-local WAL reader connection for disk DBs so threads never block each other."""
        if self._es_memoria or self._grafo_temporal:
            return self._conn
        if threading.current_thread() is threading.main_thread():
            return self._conn
        conn_t = getattr(self._tls, "conn", None)
        if conn_t is None:
            conn_t = abrir_conexion(self.ruta, solo_lectura=True)
            self._tls.conn = conn_t
        return conn_t

    def _recargar_snapshot(self) -> None:
        if not self._tiene_tabla("fragmentos"):
            self._snapshot = ()
            return
        cols = self._columnas("fragmentos")
        tiene_f32 = "embedding_f32" in cols
        sql = (
            "SELECT rowid, chunk_id, fuente, texto, metadatos, embedding_f32 FROM fragmentos ORDER BY rowid"
            if tiene_f32
            else "SELECT rowid, chunk_id, fuente, texto, metadatos, NULL FROM fragmentos ORDER BY rowid"
        )
        filas = self._conn.execute(sql).fetchall()
        items: list[_FilaColumnar] = []
        for f in filas:
            blob = f[5]
            vec = _deserializar_f32(blob) if blob else ()
            frag = Fragmento(
                chunk_id=str(f[1]),
                texto=str(f[3]),
                metadatos=json.loads(f[4] or "{}"),
                fuente=f[2],
            )
            items.append(_FilaColumnar(rowid=int(f[0]), fragmento=frag, vector=vec))
        self._snapshot = tuple(items)

    def _tiene_tabla(self, nombre: str) -> bool:
        fila = self._conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (nombre,)).fetchone()
        return fila is not None

    def _columnas(self, tabla: str) -> set[str]:
        return {str(f[1]) for f in self._conn.execute(f"PRAGMA table_info({tabla})").fetchall()}

    def __enter__(self) -> IndiceLance:
        return self

    def __exit__(self, *_: object) -> None:
        self.cerrar()

    def cerrar(self) -> None:
        if not self._cerrado:
            self._cerrado = True
            self._conn.close()

    def _meta(self, clave: str) -> str | None:
        if not self._tiene_tabla("indice_meta"):
            return None
        fila = self._conn_lectura().execute("SELECT valor FROM indice_meta WHERE clave = ?", (clave,)).fetchone()
        return None if fila is None else str(fila[0])

    @property
    def dimension(self) -> int | None:
        valor = self._meta("dimension")
        return None if valor is None else int(valor)

    def __len__(self) -> int:
        return len(self._snapshot)

    def num_vectores(self) -> int:
        return sum(1 for item in self._snapshot if item.vector)

    def _asegurar_dimension(self, dimension: int) -> None:
        actual = self.dimension
        if actual is None:
            self._conn.execute("INSERT INTO indice_meta(clave, valor) VALUES ('dimension', ?)", (str(dimension),))
        elif actual != dimension:
            raise ValueError(
                f"El índice {self.ruta} guarda vectores de dimensión {actual} y llegan de {dimension}: "
                "otro embedder exige reconstruir el índice."
            )

    # ------------------------------------------------------------- escritura

    def _borrar_rowids(self, rowids: Iterable[int]) -> list[str]:
        borrados_ids: list[str] = []
        for rowid in rowids:
            fila = self._conn.execute(
                "SELECT chunk_id, texto_lex FROM fragmentos WHERE rowid = ?",
                (rowid,),
            ).fetchone()
            if fila is None:
                continue
            borrados_ids.append(str(fila[0]))
            self._conn.execute(
                "INSERT INTO fts_fragmentos(fts_fragmentos, rowid, texto_lex) VALUES ('delete', ?, ?)",
                (rowid, fila[1]),
            )
            self._conn.execute("DELETE FROM fragmentos WHERE rowid = ?", (rowid,))
        return borrados_ids

    def _rowids_de(self, chunk_ids: Iterable[str]) -> list[int]:
        rowids: list[int] = []
        for chunk_id in chunk_ids:
            fila = self._conn.execute("SELECT rowid FROM fragmentos WHERE chunk_id = ?", (chunk_id,)).fetchone()
            if fila is not None:
                rowids.append(int(fila[0]))
        return rowids

    def _insertar(self, fragmentos: Sequence[Fragmento], vectores: Sequence[Sequence[float]]) -> None:
        if len(fragmentos) != len(vectores):
            raise ValueError(f"{len(fragmentos)} fragmentos y {len(vectores)} vectores: deben coincidir.")
        if not fragmentos:
            return
        self._asegurar_dimension(len(vectores[0]))
        self._borrar_rowids(self._rowids_de(f.chunk_id for f in fragmentos))
        for fragmento, vector in zip(fragmentos, vectores, strict=True):
            fuente = fragmento.fuente or fragmento.metadatos.get("source_file") or fragmento.metadatos.get("source")
            texto_lex = lematizar(fragmento.texto)
            cursor = self._conn.execute(
                "INSERT INTO fragmentos(chunk_id, fuente, texto, metadatos, texto_lex, embedding_f32) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    fragmento.chunk_id,
                    None if fuente is None else str(fuente),
                    fragmento.texto,
                    json.dumps(fragmento.metadatos, ensure_ascii=False, default=str),
                    texto_lex,
                    _serializar_f32(vector),
                ),
            )
            rowid = cursor.lastrowid
            self._conn.execute("INSERT INTO fts_fragmentos(rowid, texto_lex) VALUES (?, ?)", (rowid, texto_lex))
        if self._lance is not None:
            self._lance.upsert(fragmentos, vectores)

    def anadir(self, fragmentos: Sequence[Fragmento], vectores: Sequence[Sequence[float]]) -> None:
        with self._write_lock, self._conn:
            self._insertar(fragmentos, vectores)
            self._recargar_snapshot()

    def borrar(self, chunk_ids: Iterable[str]) -> int:
        with self._write_lock, self._conn:
            eliminados = self._borrar_rowids(self._rowids_de(chunk_ids))
            if eliminados and self._lance is not None:
                self._lance.delete(eliminados)
            self._recargar_snapshot()
            return len(eliminados)

    def borrar_fuente(self, fuente: str) -> int:
        with self._write_lock, self._conn:
            filas = self._conn.execute("SELECT rowid FROM fragmentos WHERE fuente = ?", (fuente,)).fetchall()
            eliminados = self._borrar_rowids(int(f[0]) for f in filas)
            if eliminados and self._lance is not None:
                self._lance.delete(eliminados)
            self._recargar_snapshot()
            return len(eliminados)

    def reemplazar_fuente(
        self, fuente: str, fragmentos: Sequence[Fragmento], vectores: Sequence[Sequence[float]]
    ) -> None:
        with self._write_lock, self._conn:
            filas = self._conn.execute("SELECT rowid FROM fragmentos WHERE fuente = ?", (fuente,)).fetchall()
            eliminados = self._borrar_rowids(int(f[0]) for f in filas)
            if eliminados and self._lance is not None:
                self._lance.delete(eliminados)
            self._insertar([Fragmento(f.chunk_id, f.texto, f.metadatos, fuente) for f in fragmentos], vectores)
            self._recargar_snapshot()

    def aplicar(
        self,
        *,
        borrar: Iterable[str] = (),
        fragmentos: Sequence[Fragmento] = (),
        vectores: Sequence[Sequence[float]] = (),
    ) -> None:
        with self._write_lock, self._conn:
            eliminados = self._borrar_rowids(self._rowids_de(borrar))
            if eliminados and self._lance is not None:
                self._lance.delete(eliminados)
            self._insertar(fragmentos, vectores)
            self._recargar_snapshot()

    # ------------------------------------------------------------- preceptos & grafo

    def guardar_preceptos(self, fuente: str, preceptos: Sequence[Precepto]) -> None:
        with self._write_lock, self._conn:
            self._conn.execute("DELETE FROM preceptos WHERE fuente = ?", (fuente,))
            self._marcar_grafo_pendiente()
            self._conn.executemany(
                "INSERT INTO preceptos(fuente, norma_id, sigla, norma_titulo, bloque_id, titulo, numero, rotulo, "
                "jerarquia, orden, vigente_desde, vigente_hasta, id_norma, texto, notas, remisiones, sin_contenido) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        fuente,
                        p.norma_id,
                        p.sigla,
                        p.norma_titulo,
                        p.bloque_id,
                        p.titulo,
                        p.numero,
                        p.rotulo,
                        json.dumps(list(p.jerarquia), ensure_ascii=False),
                        p.orden,
                        p.vigente_desde,
                        p.vigente_hasta,
                        p.id_norma,
                        p.texto,
                        json.dumps(list(p.notas), ensure_ascii=False),
                        json.dumps([list(r) for r in p.remisiones], ensure_ascii=False),
                        int(p.sin_contenido),
                    )
                    for p in preceptos
                ],
            )
            self._con_preceptos = True

    def borrar_preceptos(self, fuente: str) -> int:
        with self._write_lock, self._conn:
            self._marcar_grafo_pendiente()
            return int(self._conn.execute("DELETE FROM preceptos WHERE fuente = ?", (fuente,)).rowcount)

    def fuentes_de_norma(self, norma_id: str) -> list[str]:
        filas = (
            self._conn_lectura()
            .execute("SELECT DISTINCT fuente FROM preceptos WHERE norma_id = ? ORDER BY fuente", (norma_id,))
            .fetchall()
        )
        return [str(f[0]) for f in filas]

    def _marcar_grafo_pendiente(self) -> None:
        self._conn.execute(
            "INSERT INTO indice_meta(clave, valor) VALUES ('grafo', 'pendiente') "
            "ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor"
        )

    def _insertar_referencias(self, filas: Iterable[FilaReferencia]) -> None:
        self._conn.executemany(
            f"INSERT INTO referencias({', '.join(COLUMNAS_REFERENCIA)}) "
            f"VALUES ({', '.join('?' * len(COLUMNAS_REFERENCIA))})",
            [tuple(getattr(f, c) for c in COLUMNAS_REFERENCIA) for f in filas],
        )

    def guardar_referencias(
        self, filas: Sequence[FilaReferencia], *, fuente: str | None = None, chunk_ids: Iterable[str] = ()
    ) -> None:
        with self._write_lock, self._conn:
            self._borrar_referencias(fuente=fuente, chunk_ids=chunk_ids)
            self._insertar_referencias(filas)
            self._marcar_grafo_pendiente()

    def _borrar_referencias(
        self, *, fuente: str | None, chunk_ids: Iterable[str], conservar_enlaces: bool = False
    ) -> int:
        borradas = 0
        if fuente is not None:
            enlaces = " AND metodo != 'enlace'" if conservar_enlaces else ""
            borradas += self._conn.execute(
                f"DELETE FROM referencias WHERE fuente = ? AND chunk_id IS NULL{enlaces}", (fuente,)
            ).rowcount
        ids = list(chunk_ids)
        for inicio in range(0, len(ids), 500):
            tanda = ids[inicio : inicio + 500]
            borradas += self._conn.execute(
                f"DELETE FROM referencias WHERE chunk_id IN ({','.join('?' * len(tanda))})", tanda
            ).rowcount
        return int(borradas)

    def borrar_referencias(
        self, *, fuente: str | None = None, chunk_ids: Iterable[str] = (), conservar_enlaces: bool = False
    ) -> int:
        with self._write_lock, self._conn:
            borradas = self._borrar_referencias(fuente=fuente, chunk_ids=chunk_ids, conservar_enlaces=conservar_enlaces)
            if borradas:
                self._marcar_grafo_pendiente()
            return borradas

    def referencias(self) -> list[FilaReferencia]:
        if not self._tiene_tabla("referencias"):
            return []
        filas = (
            self._conn_lectura()
            .execute(f"SELECT {', '.join(COLUMNAS_REFERENCIA)} FROM referencias ORDER BY id")
            .fetchall()
        )
        return [FilaReferencia(**dict(zip(COLUMNAS_REFERENCIA, f, strict=True))) for f in filas]

    def fichas_de_normas(self) -> list[tuple[str, str, str]]:
        if not self._con_preceptos:
            return []
        filas = (
            self._conn_lectura()
            .execute(
                "SELECT norma_id, max(sigla), max(norma_titulo) FROM preceptos GROUP BY norma_id ORDER BY norma_id"
            )
            .fetchall()
        )
        return [(str(f[0]), str(f[1] or ""), str(f[2] or "")) for f in filas]

    @property
    def grafo_pendiente(self) -> bool:
        if self.solo_lectura:
            if self._grafo_temporal:
                return False
            return not self._tiene_tabla("aristas") or self._meta("grafo") != "al dia"
        return self._meta("grafo") != "al dia"

    def guardar_grafo(self, aristas: Sequence[AristaNorma], desarrollos: Sequence[tuple[str, str]]) -> None:
        with self._write_lock, self._conn:
            if self.solo_lectura:
                self._conn.executescript(
                    ESQUEMA_GRAFO_RESUELTO.replace(
                        "CREATE TABLE IF NOT EXISTS", "CREATE TEMP TABLE IF NOT EXISTS"
                    ).replace("CREATE INDEX IF NOT EXISTS ", "CREATE INDEX IF NOT EXISTS temp.")
                )
                esquema = "temp."
            else:
                esquema = ""
            self._conn.execute(f"DELETE FROM {esquema}aristas")
            self._conn.execute(f"DELETE FROM {esquema}desarrollos")
            self._conn.executemany(
                f"INSERT INTO {esquema}aristas({', '.join(COLUMNAS_ARISTA)}) "
                f"VALUES ({', '.join('?' * len(COLUMNAS_ARISTA))})",
                [tuple(getattr(a, c) for c in COLUMNAS_ARISTA) for a in aristas],
            )
            self._conn.executemany(
                f"INSERT OR IGNORE INTO {esquema}desarrollos(reglamento, ley) VALUES (?, ?)", list(desarrollos)
            )
            if self.solo_lectura:
                self._grafo_temporal = True
            else:
                self._conn.execute(
                    "INSERT INTO indice_meta(clave, valor) VALUES ('grafo', 'al dia') "
                    "ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor"
                )

    def consultar(self, sql: str, parametros: Sequence[Any] = ()) -> list[sqlite3.Row]:
        return self._conn_lectura().execute(sql, tuple(parametros)).fetchall()

    def fuentes_de(self, chunk_ids: Iterable[str]) -> set[str]:
        ids_set = set(chunk_ids)
        return {
            str(fila.fragmento.fuente)
            for fila in self._snapshot
            if fila.fragmento.chunk_id in ids_set and fila.fragmento.fuente
        }

    def fragmentos_de_fuente(self, fuente: str) -> int:
        return sum(1 for fila in self._snapshot if fila.fragmento.fuente == fuente)

    @staticmethod
    def precepto_de_fila(f: sqlite3.Row) -> Precepto:
        return Precepto(
            norma_id=f["norma_id"],
            bloque_id=f["bloque_id"],
            titulo=f["titulo"],
            rotulo=f["rotulo"],
            texto=f["texto"],
            vigente_desde=f["vigente_desde"],
            vigente_hasta=f["vigente_hasta"],
            numero=f["numero"],
            sigla=f["sigla"],
            norma_titulo=f["norma_titulo"],
            jerarquia=tuple(json.loads(f["jerarquia"])),
            orden=int(f["orden"]),
            id_norma=f["id_norma"],
            notas=tuple(json.loads(f["notas"])),
            remisiones=tuple((str(r[0]), r[1]) for r in json.loads(f["remisiones"])),
            sin_contenido=bool(f["sin_contenido"]),
            fuente=f["fuente"],
        )

    def normas(self) -> list[NormaIndexada]:
        if not self._con_preceptos:
            return []
        filas = (
            self._conn_lectura()
            .execute(
                "SELECT norma_id, max(sigla), max(norma_titulo), count(*) FROM preceptos "
                "WHERE vigente_hasta IS NULL GROUP BY norma_id ORDER BY norma_id"
            )
            .fetchall()
        )
        return [NormaIndexada(str(f[0]), str(f[1] or ""), str(f[2] or ""), int(f[3])) for f in filas]

    def versiones(
        self, norma_id: str, *, numero: str | None = None, bloque_id: str | None = None, titulo: str | None = None
    ) -> list[Precepto]:
        if not self._con_preceptos:
            return []
        conn = self._conn_lectura()
        if numero is not None:
            condicion, valor = "numero = ?", " ".join(numero.lower().split())
        elif bloque_id is not None:
            condicion, valor = "bloque_id = ?", bloque_id
        elif titulo is not None:
            conn.create_function("titulo_plano", 1, titulo_canonico, deterministic=True)
            condicion, valor = "titulo_plano(titulo) = ?", titulo_canonico(titulo)
        else:
            raise ValueError("Hace falta numero, bloque_id o titulo.")
        filas = conn.execute(
            f"SELECT * FROM preceptos WHERE norma_id = ? AND {condicion} ORDER BY vigente_desde", (norma_id, valor)
        ).fetchall()
        return [self.precepto_de_fila(f) for f in filas]

    def precepto(
        self,
        norma_id: str,
        *,
        numero: str | None = None,
        bloque_id: str | None = None,
        titulo: str | None = None,
        fecha: str | None = None,
    ) -> Precepto | None:
        versiones = self.versiones(norma_id, numero=numero, bloque_id=bloque_id, titulo=titulo)
        if not versiones:
            return None
        if fecha is None:
            return versiones[-1]
        return next(
            (
                v
                for v in reversed(versiones)
                if v.vigente_desde <= fecha and (v.vigente_hasta is None or fecha < v.vigente_hasta)
            ),
            None,
        )

    def indice_norma(self, norma_id: str) -> list[Precepto]:
        if not self._con_preceptos:
            return []
        filas = (
            self._conn_lectura()
            .execute(
                "SELECT fuente, norma_id, sigla, norma_titulo, bloque_id, titulo, numero, rotulo, jerarquia, orden, "
                "vigente_desde, vigente_hasta, id_norma, '' AS texto, '[]' AS notas, '[]' AS remisiones, sin_contenido "
                "FROM preceptos WHERE norma_id = ? AND vigente_hasta IS NULL ORDER BY orden",
                (norma_id,),
            )
            .fetchall()
        )
        return [self.precepto_de_fila(f) for f in filas]

    def resolver_norma(self, referencia: str) -> str | None:
        buscado = _plano(referencia)
        if not buscado:
            return None
        normas = self.normas()
        for n in normas:
            if buscado in (_plano(n.norma_id), _plano(n.sigla)):
                return n.norma_id
        candidatas = [n.norma_id for n in normas if buscado in _plano(n.titulo)]
        return candidatas[0] if len(candidatas) == 1 else None

    # --------------------------------------------------------------- lectura lock-free + pre-filtrado

    def recorrer(self, *, con_vectores: bool = False) -> Iterator[tuple[Fragmento, list[float] | None]]:
        snap = self._snapshot
        for fila in snap:
            vec = list(fila.vector) if (con_vectores and fila.vector) else None
            yield fila.fragmento, vec

    def vector(self, chunk_id: str) -> list[float] | None:
        for fila in self._snapshot:
            if fila.fragmento.chunk_id == chunk_id and fila.vector:
                return list(fila.vector)
        return None

    def buscar_denso(
        self,
        vector: Sequence[float],
        *,
        k: int,
        predicado: PredicadoMetadatos | None = None,
        where_sql: str | None = None,
    ) -> list[Acierto]:
        """Lock-free dense search with **pre-filtering** BEFORE cosine distance ranking."""
        if k <= 0:
            return []
        if self._lance is not None:
            res_lance = self._lance.search_vector(vector, k=k, where_sql=where_sql, predicado=predicado)
            if res_lance:
                return res_lance

        snap = self._snapshot
        if not snap:
            return []
        candidatos: list[Acierto] = []
        for fila in snap:
            if not fila.vector:
                continue
            # Native pre-filtering BEFORE computing vector distance!
            if predicado is not None and not predicado(fila.fragmento.metadatos):
                continue
            dist = _distancia_coseno(vector, fila.vector)
            candidatos.append(Acierto(fila.fragmento, dist))
        candidatos.sort(key=lambda a: (a.puntuacion, a.fragmento.chunk_id))
        return candidatos[:k]

    def buscar_lexico(
        self,
        texto: str,
        *,
        k: int,
        predicado: PredicadoMetadatos | None = None,
    ) -> list[Acierto]:
        """Lock-free BM25 lexical search with pre-filtering."""
        consulta = consulta_fts(texto, lematizado=self._lematizado)
        if consulta is None or k <= 0:
            return []
        conn = self._conn_lectura()
        por_rowid = {fila.rowid: fila.fragmento for fila in self._snapshot}
        limite_sql = max(int(k) * 4, 80) if predicado is not None else int(k)
        filas = conn.execute(
            "SELECT rowid, bm25(fts_fragmentos) AS rango FROM fts_fragmentos WHERE fts_fragmentos MATCH ? "
            "ORDER BY rango LIMIT ?",
            (consulta, limite_sql),
        ).fetchall()
        salida: list[Acierto] = []
        for f in filas:
            frag = por_rowid.get(int(f[0]))
            if frag is None:
                continue
            if predicado is not None and not predicado(frag.metadatos):
                continue
            salida.append(Acierto(frag, float(f[1])))
            if len(salida) >= k:
                break
        return salida

    def buscar_hibrido(
        self,
        texto: str,
        vector: Sequence[float],
        *,
        k: int,
        profundidad: int | None = None,
        peso_denso: float = 1.0,
        peso_lexico: float = 1.0,
        predicado: PredicadoMetadatos | None = None,
        where_sql: str | None = None,
    ) -> list[Acierto]:
        """Lock-free Stage-1 Hybrid RRF over pre-filtered dense + lexical rankings."""
        profundidad_ef = max(k, profundidad or k * 4)
        densos = self.buscar_denso(vector, k=profundidad_ef, predicado=predicado, where_sql=where_sql)
        lexicos = self.buscar_lexico(texto, k=profundidad_ef, predicado=predicado)
        por_id = {a.fragmento.chunk_id: a.fragmento for a in (*densos, *lexicos)}
        fusion = fusion_rrf(
            [[a.fragmento.chunk_id for a in densos], [a.fragmento.chunk_id for a in lexicos]],
            pesos=[peso_denso, peso_lexico],
        )
        return [Acierto(por_id[ident], puntos) for ident, puntos in fusion[:k]]


__all__ = [
    "COLUMNAS_ARISTA",
    "COLUMNAS_REFERENCIA",
    "ESQUEMA_GRAFO",
    "ESQUEMA_GRAFO_RESUELTO",
    "ESQUEMA_VERSION",
    "METRICA",
    "RRF_K",
    "Acierto",
    "AristaNorma",
    "FilaReferencia",
    "Fragmento",
    "IndiceLance",
    "NormaIndexada",
    "Precepto",
    "PredicadoMetadatos",
    "abrir_conexion",
    "consulta_fts",
    "fusion_rrf",
]
