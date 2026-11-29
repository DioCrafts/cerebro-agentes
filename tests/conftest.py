import os
import socket
import sys
import tempfile

import pytest

from tests.aislamiento import DATA, diferencias, huella

# The format watch (asistente/conocimiento/formatos.py) records every real read under ./data by default.
# Switched off through the environment, before ``settings`` is first imported, so that it also holds
# for module- and session-scoped fixtures and survives the tests that reload ``settings``.
os.environ["FORMAT_WATCH"] = "false"
# The API's edge defaults (asistente/plataforma/api/security.py) are for real deployments: the TestClient's
# host is "testserver", one process sends thousands of requests and most tests run without authentication.
# Tests of those defaults set or remove these variables themselves.
os.environ.setdefault("API_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")
os.environ.setdefault("API_RATE_LIMIT_PER_MIN", "0")
os.environ.setdefault("PERMITIR_SIN_AUTENTICACION", "1")
os.environ["FORMAT_STATE_PATH"] = os.path.join(tempfile.gettempdir(), "hacienda-tests-formatos", "_estado.json")
os.environ["FORMAT_DIR"] = os.path.join(tempfile.gettempdir(), "hacienda-tests-formatos", "formatos")
# Same for the baseline of the household modules' BOE sources (params-check).
os.environ["MODULOS_FUENTES_STATE_PATH"] = os.path.join(
    tempfile.gettempdir(), "hacienda-tests-formatos", "_modulos_fuentes.json"
)
# The cases' database: the default is ./data/decision_state.sqlite3, the one ``make dev`` works on. Every test gets
# its own below (``_sin_claves_ni_estado_real``); this covers what runs outside a test function (imports, and
# module- or session-scoped fixtures), which would otherwise still see the default.
_ESTADO_DE_PROCESO = tempfile.mkdtemp(prefix="cerebro-tests-estado-")
os.environ["DECISION_STATE_DB_PATH"] = os.path.join(_ESTADO_DE_PROCESO, "decision_state.sqlite3")
# The conversation memory (the bitemporal graph, asistente/nucleo/memoria/grafo_bitemporal.py) has its own file,
# ./data/memoria_bitemporal.sqlite3 by default: same treatment.
os.environ["MEMORIA_GRAFO_DB_PATH"] = os.path.join(_ESTADO_DE_PROCESO, "memoria_bitemporal.sqlite3")


_LOCALES = {"127.0.0.1", "::1", "localhost"}
_connect_real = socket.socket.connect
_connect_ex_real = socket.socket.connect_ex


def _destino_local(sock: socket.socket, direccion) -> bool:
    if sock.family == getattr(socket, "AF_UNIX", None):
        return True
    host = direccion[0] if isinstance(direccion, tuple) else direccion
    return str(host) in _LOCALES


def _connect_vigilado(self, direccion):
    if not _destino_local(self, direccion):
        raise RuntimeError(f"Test sin red: conexión a {direccion!r} bloqueada (márcalo con @pytest.mark.en_vivo)")
    return _connect_real(self, direccion)


def _connect_ex_vigilado(self, direccion):
    if not _destino_local(self, direccion):
        raise RuntimeError(f"Test sin red: conexión a {direccion!r} bloqueada (márcalo con @pytest.mark.en_vivo)")
    return _connect_ex_real(self, direccion)


@pytest.fixture(autouse=True)
def _sin_red(request, monkeypatch):
    """Ningún test sale de 127.0.0.1 salvo los marcados ``en_vivo``."""
    if request.node.get_closest_marker("en_vivo") is not None:
        return
    monkeypatch.setattr(socket.socket, "connect", _connect_vigilado)
    monkeypatch.setattr(socket.socket, "connect_ex", _connect_ex_vigilado)


@pytest.fixture(autouse=True)
def _sin_claves_ni_estado_real(monkeypatch, tmp_path):
    """Ni claves reales de proveedores ni la base de casos de ./data: cada test usa la suya en tmp_path."""
    from asistente.plataforma import settings

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    ruta = str(tmp_path / "decision_state.sqlite3")
    monkeypatch.setenv("DECISION_STATE_DB_PATH", ruta)
    monkeypatch.setattr(settings, "DECISION_STATE_DB_PATH", ruta, raising=False)
    memoria = str(tmp_path / "memoria_bitemporal.sqlite3")
    monkeypatch.setenv("MEMORIA_GRAFO_DB_PATH", memoria)
    monkeypatch.setattr(settings, "MEMORIA_GRAFO_DB_PATH", memoria, raising=False)


# Process-wide stores keyed by database path: ``(module, attribute)``. A module that was never imported is skipped.
_ALMACENES_POR_RUTA = (
    ("asistente.plataforma.api.api", "_accion_stores"),
    ("asistente.plataforma.auth.deps", "_stores"),
    ("asistente.plataforma.api.routers.evaluacion", "_stores"),
    ("asistente.plataforma.api.routers.push", "_stores"),
    ("asistente.plataforma.cuenta.expediente", "CONEXIONES"),
    ("asistente.plataforma.turnos", "_almacenes"),
)


@pytest.fixture(autouse=True)
def _sin_almacenes_de_otro_test():
    """The API keeps one store per database file for the whole process. Each test has its own file, so the stores
    of the test that just finished are forgotten: none outlives its ``tmp_path`` and the caches do not grow with
    the suite."""
    yield
    api = sys.modules.get("asistente.plataforma.api.api")
    if api is not None:
        # ``_build_case_store`` became ``_build_gemelo_store`` with the case -> twin refactor.
        for nombre in ("_build_gemelo_store", "_build_case_store", "_build_notification_store"):
            fabrica = getattr(api, nombre, None)
            if fabrica is not None:
                fabrica.cache_clear()
    for modulo, atributo in _ALMACENES_POR_RUTA:
        cargado = sys.modules.get(modulo)
        if cargado is not None:
            getattr(cargado, atributo).clear()


_huella_de_data = [huella(DATA)]


@pytest.fixture(autouse=True)
def _data_intacto():
    """No test creates, modifies or deletes anything under ./data (the databases and state of ``make dev``): the
    directory is photographed after every test and whatever changed fails the test that was running.

    With the application running against the same checkout, ./data changes on its own and this would blame the
    tests: ``TESTS_SIN_VIGILAR_DATA=1`` switches the watch off for that run."""
    yield
    if os.environ.get("TESTS_SIN_VIGILAR_DATA"):
        return
    despues = huella(DATA)
    cambios = diferencias(_huella_de_data[0], despues)
    _huella_de_data[0] = despues
    if cambios:
        pytest.fail(
            "El test ha tocado ./data, el directorio de la aplicación real: "
            + "; ".join(cambios)
            + ". Dale su ruta en tmp_path (o TESTS_SIN_VIGILAR_DATA=1 si la aplicación está en marcha).",
            pytrace=False,
        )


@pytest.fixture(autouse=True)
def _formatos_sin_rastro(monkeypatch, tmp_path):
    """The format watch writes state and samples on every real read: keep tests from touching ./data."""
    from asistente.plataforma import settings

    monkeypatch.setattr(settings, "FORMAT_WATCH", False, raising=False)
    monkeypatch.setattr(settings, "FORMAT_STATE_PATH", str(tmp_path / "_formatos_state.json"), raising=False)
    monkeypatch.setattr(settings, "FORMAT_DIR", str(tmp_path / "formatos"), raising=False)


@pytest.fixture(autouse=True)
def _registro_de_modulos_sin_rastro():
    """No test leaves its module registry behind: a fake one (``reiniciar(nuevo)``), or a real one built while
    the test had patched settings (``MODULOS_DESACTIVADOS``…), is forgotten after the test, so the next test
    discovers the real modules again. Tests that leave the registry untouched pay nothing."""
    from asistente.nucleo.modulos import registro

    antes = list(registro._cache)
    yield
    despues = list(registro._cache)
    if len(antes) != len(despues) or any(a is not d for a, d in zip(antes, despues, strict=False)):
        registro.reiniciar()


@pytest.fixture(autouse=True)
def _sin_red_por_el_cliente_comun(monkeypatch):
    """No test reaches the network through the shared HTTP client: any request it makes fails the test,
    unless the test installs answers with ``red_falsa``."""
    import httpx

    from asistente.plataforma import http

    def _prohibido(request):
        pytest.fail(f"network access in a test: {request.method} {request.url}")

    monkeypatch.setattr(
        http, "_por_defecto", [http.Cliente(transport=httpx.MockTransport(_prohibido), dormir=lambda _s: None)]
    )


@pytest.fixture(autouse=True)
def memoria_de_conversaciones():
    """The conversation memory is the in-process bitemporal graph (Hindsight is gone): each test gets its own file
    (``MEMORIA_GRAFO_DB_PATH`` above) and the per-path services are forgotten afterwards, so no test reads another's
    memories."""
    from asistente.nucleo.recuerdos import servicio

    servicio.olvidar_servicios()
    yield
    servicio.olvidar_servicios()


@pytest.fixture
def red_falsa(monkeypatch):
    """``red_falsa(handler)`` answers every request of the shared HTTP client with ``handler(request)``
    (an ``httpx.Response``, or an exception to raise) and returns the list of requests seen."""
    import httpx

    from asistente.plataforma import http

    def instalar(handler, **opciones):
        vistas = []

        def _responder(request):
            vistas.append(request)
            salida = handler(request)
            if isinstance(salida, BaseException):
                raise salida
            return salida

        cliente = http.Cliente(transport=httpx.MockTransport(_responder), dormir=lambda _s: None, **opciones)
        monkeypatch.setattr(http, "_por_defecto", [cliente])
        return vistas

    return instalar
