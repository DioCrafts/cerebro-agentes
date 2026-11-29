"""The usage log per turn: each row's duration, requested effort and turn id, the migration that adds them to an
existing log, and reading a whole turn back (store, CLI and the evaluation's per-call reader). No network."""

from __future__ import annotations

from collections.abc import Callable
import contextvars
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import json
import re
import sqlite3
import threading
import time
from typing import Any

from click.testing import CliRunner
import pytest

from asistente.nucleo.agent.providers.base import ModelTurn, ToolResult, Usage
from asistente.nucleo.evaluacion.trayectoria import llamadas_de_consumo
from asistente.plataforma.cli.consumo import cli
from asistente.plataforma.migraciones import TABLA_REGISTRO, estado, migrar, volcado
from asistente.plataforma.migraciones.catalogo.consumo import PROPIETARIO
from asistente.plataforma.migraciones.motor import DDL_REGISTRO
from asistente.plataforma.ops.consumo import (
    ConsumoStore,
    MeteredProvider,
    Precio,
    TablaPrecios,
    contexto_consumo,
)

PRECIOS = TablaPrecios(
    consultado_el=date(2026, 1, 1),
    moneda="USD",
    unidad="por millón de tokens",
    nota="de prueba",
    fuente="de prueba",
    modelos={"modelo-a": Precio(input=Decimal("2"), output=Decimal("10"))},
)
TURNO_RE = re.compile(r"[0-9a-f]{32}")


class _Conversacion:
    def __init__(self, proveedor: ProveedorDoble) -> None:
        self._proveedor = proveedor

    def step(self, *, allow_tools: bool = True, on_text: Callable[[str], None] | None = None) -> ModelTurn:
        time.sleep(self._proveedor.espera_s)
        return ModelTurn(
            text="hola", tool_calls=[], stop_reason="end", usage={"input_tokens": 100, "output_tokens": 10}
        )

    def add_tool_results(self, results: list[ToolResult]) -> None:
        pass

    def add_user_message(self, text: str) -> None:
        pass


class ProveedorDoble:
    """A provider with an effort setting and an ``on_usage`` hook; each ``complete_json`` reports ``peticiones``
    API requests (a call may bill more than one) and takes ``espera_s`` seconds."""

    name = "doble"

    def __init__(self, *, effort: str | None = "high", peticiones: int = 1, espera_s: float = 0.0) -> None:
        self.model = "modelo-a"
        self.effort = effort
        self.peticiones = peticiones
        self.espera_s = espera_s
        self.on_usage: Callable[[Usage], None] | None = None

    def start(self, *, system, tools, history, user_message) -> _Conversacion:
        return _Conversacion(self)

    def complete_json(self, *, system, user, schema, schema_name, attachments=None) -> dict[str, Any]:
        time.sleep(self.espera_s)
        for _ in range(self.peticiones):
            if self.on_usage is not None:
                self.on_usage(Usage(provider=self.name, model=self.model, input_tokens=1000, output_tokens=100))
        return {"ok": True}


def _pedir(proveedor: MeteredProvider) -> None:
    proveedor.complete_json(system="S", user="U", schema={}, schema_name="x")


def _filas(store: ConsumoStore) -> list[dict[str, Any]]:
    return [dict(fila) for fila in store._conn.execute("SELECT * FROM llm_usage ORDER BY id").fetchall()]


@pytest.fixture
def store(tmp_path) -> ConsumoStore:
    return ConsumoStore(str(tmp_path / "state.sqlite3"), precios=PRECIOS)


# --------------------------------------------------------------------------- #
# Migration
# --------------------------------------------------------------------------- #


def _base_en_la_version_1(path: str) -> None:
    """A cases database whose usage log is exactly what version 1 of ``consumo`` left, with one row in it."""
    conn = sqlite3.connect(path)
    conn.execute(DDL_REGISTRO)
    v1 = PROPIETARIO.migraciones[0]
    v1.aplicar(conn)
    conn.execute(
        f"INSERT INTO {TABLA_REGISTRO} (propietario, version, nombre, suma, aplicada_el) VALUES (?, ?, ?, ?, ?)",
        ("consumo", 1, v1.nombre, v1.suma(), "2026-01-01T00:00:00+00:00"),
    )
    conn.execute(
        "INSERT INTO llm_usage (ts, user_id, case_id, purpose, provider, model, input_tokens, output_tokens, "
        "cost_usd, tier) VALUES ('2026-11-01T10:00:00.000000+00:00', 'u1', 'c1', 'agente', 'doble', 'modelo-a', "
        "1000, 100, 0.003, 'mediano')"
    )
    conn.commit()
    conn.close()


def test_the_migration_adds_effort_duration_and_turn_to_a_log_of_the_previous_schema(tmp_path) -> None:
    path = str(tmp_path / "antigua.sqlite3")
    _base_en_la_version_1(path)
    columnas_antes = [f[1] for f in sqlite3.connect(path).execute("PRAGMA table_info(llm_usage)")]
    assert not {"effort", "duration_s", "turn_id"} & set(columnas_antes)

    informe = migrar(path, nombres=["consumo"])

    assert [(p.propietario, p.version) for p in informe.aplicadas] == [("consumo", 2)]
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    columnas = [f[1] for f in conn.execute("PRAGMA table_info(llm_usage)")]
    # Appended after the old ones, in the order the store adds them.
    assert columnas == [*columnas_antes, "effort", "duration_s", "turn_id"]
    indices = {f[1] for f in conn.execute("PRAGMA index_list(llm_usage)")}
    assert "idx_llm_usage_turn" in indices
    # The old row is kept as it was; it simply has no effort, duration or turn.
    (fila,) = conn.execute("SELECT * FROM llm_usage").fetchall()
    assert (fila["user_id"], fila["tier"], fila["input_tokens"]) == ("u1", "mediano", 1000)
    assert (fila["effort"], fila["duration_s"], fila["turn_id"]) == (None, None, None)
    conn.close()
    (consumo,) = [e for e in estado(path) if e.propietario == "consumo"]
    assert (consumo.version_actual, consumo.pendientes, consumo.sumas_distintas) == (2, [], [])
    # Idempotent, and the store writes the new columns on the migrated log.
    assert migrar(path, nombres=["consumo"]).aplicadas == []
    nuevo = ConsumoStore(path, precios=PRECIOS)
    nuevo.registrar(
        Usage(provider="doble", model="modelo-a", purpose="agente"), turn_id="t1", effort="low", duration_s=1.25
    )
    assert [(f["turn_id"], f["effort"], f["duration_s"]) for f in _filas(nuevo)][-1] == ("t1", "low", 1.25)
    nuevo.close()


def test_the_store_opening_an_old_log_migrates_it_like_the_catalogue(tmp_path) -> None:
    por_la_tienda, por_el_catalogo = str(tmp_path / "a.sqlite3"), str(tmp_path / "b.sqlite3")
    for path in (por_la_tienda, por_el_catalogo):
        _base_en_la_version_1(path)
    ConsumoStore(por_la_tienda).close()  # the store's hook applies version 2
    migrar(por_el_catalogo, nombres=["consumo"])
    assert volcado(por_la_tienda) == volcado(por_el_catalogo)


# --------------------------------------------------------------------------- #
# Duration and effort of each call
# --------------------------------------------------------------------------- #


def test_each_call_records_its_duration_and_the_effort_it_asked_for(store) -> None:
    proveedor = MeteredProvider(ProveedorDoble(effort="high", espera_s=0.05), store, purpose="agente")
    _pedir(proveedor)
    proveedor.start(system="S", tools=[], history=[], user_message="x").step()

    filas = _filas(store)
    assert [f["effort"] for f in filas] == ["high", "high"]
    assert all(0.05 <= f["duration_s"] < 5 for f in filas)
    # Rounded to the millisecond.
    assert all(round(f["duration_s"], 3) == f["duration_s"] for f in filas)


def test_a_provider_without_effort_records_none(store) -> None:
    _pedir(MeteredProvider(ProveedorDoble(effort=None), store, purpose="agente"))
    assert _filas(store)[0]["effort"] is None


def test_a_call_that_billed_several_requests_puts_its_duration_on_the_last_row_only(store) -> None:
    _pedir(MeteredProvider(ProveedorDoble(peticiones=3, espera_s=0.02), store, purpose="agente"))
    filas = _filas(store)
    assert [f["duration_s"] is None for f in filas] == [True, True, False]
    assert len({f["turn_id"] for f in filas}) == 1
    # So a turn's total time counts the call once.
    resumen = store.resumen_turno(filas[0]["turn_id"])
    assert resumen is not None and resumen.total.duracion_s == filas[-1]["duration_s"]


def test_a_failed_call_still_records_how_long_it_took(store) -> None:
    class Falla(ProveedorDoble):
        def complete_json(self, **kwargs: Any) -> dict[str, Any]:
            super().complete_json(**kwargs)
            raise RuntimeError("se cayó a mitad")

    with pytest.raises(RuntimeError):
        _pedir(MeteredProvider(Falla(espera_s=0.02), store, purpose="agente"))
    (fila,) = _filas(store)
    assert fila["duration_s"] >= 0.02


# --------------------------------------------------------------------------- #
# The turn id
# --------------------------------------------------------------------------- #


def test_two_concurrent_turns_get_distinct_ids_and_keep_their_own_calls(store) -> None:
    # One long-lived wrapper for the whole process, as the API builds it.
    proveedor = MeteredProvider(ProveedorDoble(espera_s=0.01), store, purpose="agente", compartido=True)
    a_la_vez = threading.Barrier(2)
    vistos: dict[str, str | None] = {}

    def turno(usuario: str) -> None:
        with contexto_consumo(user_id=usuario, case_id=f"caso_{usuario}") as contexto:
            vistos[usuario] = contexto.turno_id
            a_la_vez.wait()
            _pedir(proveedor)
            # A worker the turn fans out to runs in a copy of the context: same turn.
            hilo = threading.Thread(target=contextvars.copy_context().run, args=(_pedir, proveedor))
            hilo.start()
            hilo.join()
            a_la_vez.wait()
            _pedir(proveedor)

    hilos = [threading.Thread(target=turno, args=(u,)) for u in ("u1", "u2")]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()

    assert all(TURNO_RE.fullmatch(t or "") for t in vistos.values()) and vistos["u1"] != vistos["u2"]
    por_turno: dict[str, set[str]] = {}
    for fila in _filas(store):
        por_turno.setdefault(fila["turn_id"], set()).add(fila["user_id"])
    assert por_turno == {vistos["u1"]: {"u1"}, vistos["u2"]: {"u2"}}
    for usuario, turno_id in vistos.items():
        resumen = store.resumen_turno(turno_id or "")
        assert resumen is not None and resumen.total.llamadas == 3 and resumen.user_id == usuario


def test_the_turn_id_is_inherited_by_an_inner_block_and_can_be_given(store) -> None:
    proveedor = MeteredProvider(ProveedorDoble(), store, purpose="agente", compartido=True)
    with contexto_consumo(user_id="u1") as exterior:
        # A capability that opens its own block inside a chat turn stays in that turn.
        with contexto_consumo(user_id="u1", case_id="c1") as interior:
            _pedir(proveedor)
        assert interior.turno_id == exterior.turno_id
    with contexto_consumo(turno_id="turno-fijo") as fijo:
        _pedir(proveedor)
    assert fijo.turno_id == "turno-fijo"
    # Outside any turn a long-lived wrapper records no turn.
    _pedir(proveedor)
    assert [f["turn_id"] for f in _filas(store)] == [exterior.turno_id, "turno-fijo", None]


def test_a_per_question_wrapper_is_one_turn_until_the_next_question(store) -> None:
    proveedor = MeteredProvider(ProveedorDoble(), store, purpose="agente")
    _pedir(proveedor)
    _pedir(proveedor.con_proposito("verificador"))
    proveedor.nueva_pregunta(user_id="u2")
    _pedir(proveedor)
    turnos = [f["turn_id"] for f in _filas(store)]
    assert turnos[0] == turnos[1] != turnos[2] and all(TURNO_RE.fullmatch(t) for t in turnos)


def test_usage_recorded_outside_a_call_keeps_the_turn_and_the_effort(store) -> None:
    proveedor = MeteredProvider(ProveedorDoble(effort="medium"), store, purpose="lote", compartido=True)
    with contexto_consumo(turno_id="t-lote"):
        proveedor.registrar_externo(Usage(provider="doble", model="modelo-a", input_tokens=10, batch=True))
    (fila,) = _filas(store)
    assert (fila["turn_id"], fila["effort"], fila["duration_s"]) == ("t-lote", "medium", None)


# --------------------------------------------------------------------------- #
# Reading a whole turn back
# --------------------------------------------------------------------------- #


def test_resumen_turno_lays_out_every_call_with_its_totals(store) -> None:
    fin = datetime(2026, 11, 28, 10, 0, 40, tzinfo=UTC)

    def registrar(purpose: str, segundos_antes_del_fin: float, duracion: float, **tokens: int) -> None:
        store.registrar(
            Usage(provider="doble", model="modelo-a", purpose=purpose, **tokens),
            user_id="u1",
            case_id="c1",
            ts=fin - timedelta(seconds=segundos_antes_del_fin),
            turn_id="t1",
            effort="high",
            duration_s=duracion,
        )

    registrar("cerebro:intencion", 38, 2.0, input_tokens=1000, output_tokens=100)
    # Two researchers in parallel: 20 s each, overlapping.
    registrar("investigacion:web", 10, 20.0, input_tokens=10_000, output_tokens=2000)
    registrar("investigacion:web", 9, 20.0, input_tokens=10_000, output_tokens=2000)
    registrar("verificador", 0, 6.0, input_tokens=5000, output_tokens=500)
    store.registrar(Usage(provider="doble", model="modelo-a", purpose="agente"), turn_id="otro")

    resumen = store.resumen_turno("t1")

    assert resumen is not None
    assert (resumen.user_id, resumen.case_id, resumen.total.llamadas) == ("u1", "c1", 4)
    assert [ll.proposito for ll in resumen.llamadas] == [
        "cerebro:intencion",
        "investigacion:web",
        "investigacion:web",
        "verificador",
    ]
    assert all(ll.esfuerzo == "high" for ll in resumen.llamadas)
    # From the start of the first call (40 s before the end) to the end of the last one.
    assert resumen.transcurrido_s == 40.0
    assert resumen.inicio == fin - timedelta(seconds=40) and resumen.fin == fin
    # The calls' own time adds the overlapping researchers twice.
    assert resumen.total.duracion_s == 48.0
    assert resumen.por_proposito[0].clave == "investigacion:web"
    assert resumen.por_proposito[0].duracion_s == 40.0
    assert resumen.por_proposito[0].coste_usd == Decimal("0.08")
    assert resumen.total.coste_usd == Decimal("0.098")
    assert store.resumen_turno("no-existe") is None


def test_the_daily_summary_adds_the_durations_and_skips_rows_without_one(store) -> None:
    store.registrar(Usage(provider="doble", model="modelo-a", purpose="agente"), duration_s=1.5)
    store.registrar(Usage(provider="doble", model="modelo-a", purpose="agente"))
    hoy = datetime.now(UTC).date()
    assert store.resumen(desde=hoy - timedelta(days=1), hasta=hoy + timedelta(days=1)).total.duracion_s == 1.5


def test_cli_turno_prints_the_turn_as_json(tmp_path) -> None:
    db = tmp_path / "state.sqlite3"
    escritor = ConsumoStore(str(db), precios=PRECIOS)
    escritor.registrar(
        Usage(provider="doble", model="modelo-a", purpose="agente", input_tokens=1_000_000),
        turn_id="t1",
        effort="high",
        duration_s=3.0,
    )
    escritor.close()

    resultado = CliRunner().invoke(cli, ["turno", "t1", "--db", str(db)])

    assert resultado.exit_code == 0, resultado.output
    salida = json.loads(resultado.output)
    assert salida["turno_id"] == "t1" and salida["total"]["llamadas"] == 1
    assert (salida["llamadas"][0]["esfuerzo"], salida["llamadas"][0]["duracion_s"]) == ("high", 3.0)
    assert salida["total"]["coste_usd"] == "2.000000"
    desconocido = CliRunner().invoke(cli, ["turno", "nada", "--db", str(db)])
    assert desconocido.exit_code != 0 and "No hay llamadas registradas" in desconocido.output


def test_llamadas_de_consumo_reads_what_the_metering_wrapper_wrote(store) -> None:
    clave = "eval:abc:irpf:1"
    proveedor = MeteredProvider(ProveedorDoble(effort="low", espera_s=0.02), store, purpose="agente", compartido=True)
    with contexto_consumo(case_id=clave):
        _pedir(proveedor)
        _pedir(proveedor.con_proposito("verificador"))

    llamadas = llamadas_de_consumo(store, clave)

    assert [(ll.proposito, ll.esfuerzo) for ll in llamadas] == [("agente", "low"), ("verificador", "low")]
    assert all(ll.duracion_s is not None and ll.duracion_s >= 0.02 for ll in llamadas)
