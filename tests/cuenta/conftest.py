"""Fixtures for the account tests (asistente/plataforma/cuenta): a database in tmp_path, never ./data.

``tests/conftest.py`` already points ``DECISION_STATE_DB_PATH`` at ``tmp_path`` for every test and forgets the
per-path stores afterwards; these fixtures only build on that path.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient
import pytest

from asistente.nucleo.agent.providers.base import ToolSpec
from asistente.nucleo.decision.schemas import Fact, FactValueType
from asistente.nucleo.gemelo.almacen import AlmacenGemelo
from asistente.nucleo.gemelo.modelo import GemeloDigital
from asistente.nucleo.modulos import registro as registro_mod
from asistente.nucleo.modulos.contrato import ContextoModulo, HerramientaModulo, ModuloBase, ResultadoHerramienta
from asistente.plataforma import settings

_ESQUEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "calendario": {"type": "string", "title": "Calendario"},
        "texto": {"type": "string", "description": "Lo que dirá el recordatorio. Breve."},
        "fecha_aviso": {"type": "string"},
        "contenido_base64": {"type": "string"},
    },
}


@dataclass
class Agenda:
    """A fake module with one action that can be undone and one that cannot."""

    llamadas: list[dict[str, Any]] = field(default_factory=list)
    modulo: ModuloBase | None = None

    def ejecutar(self, argumentos: Mapping[str, Any], contexto: ContextoModulo) -> ResultadoHerramienta:
        self.llamadas.append(dict(argumentos))
        return ResultadoHerramienta(contenido="Recordatorio creado.", resumen="ok")


def herramienta(agenda: Agenda, nombre: str, *, reversible: bool, descripcion: str) -> HerramientaModulo:
    return HerramientaModulo(
        spec=ToolSpec(name=nombre, description=descripcion, input_schema=_ESQUEMA),
        ejecutar=agenda.ejecutar,
        efecto="actua",
        reversible=reversible,
        argumento_destinatario="calendario",
    )


@pytest.fixture
def agenda(monkeypatch: pytest.MonkeyPatch) -> Iterator[Agenda]:
    """Installs the «agenda» module (on by default) and runs the rules inline."""
    estado = Agenda()
    modulo = ModuloBase(
        clave="agenda",
        nombre="Agenda",
        descripcion="Módulo de pruebas de agenda.",
        instrucciones="Usa las herramientas.",
        herramientas=(
            herramienta(
                estado, "agenda_crear_recordatorio", reversible=True, descripcion="Crea un recordatorio. Se borra."
            ),
            herramienta(estado, "agenda_enviar_carta", reversible=False, descripcion="Envía una carta certificada."),
        ),
    )
    estado.modulo = modulo
    registro_mod.reiniciar(registro_mod.construir_registro([("agenda", modulo)]))
    monkeypatch.setattr(settings, "MODULOS_ACTIVOS_POR_DEFECTO", "agenda", raising=False)
    monkeypatch.setenv("REGLAS_EN_SEGUNDO_PLANO", "false")
    yield estado
    registro_mod.reiniciar()


@pytest.fixture
def db() -> str:
    """The test's database with every table of the product (as after ``migrar`` at start-up)."""
    from asistente.plataforma.migraciones import migrar

    ruta = str(settings.DECISION_STATE_DB_PATH)
    migrar(ruta)
    return ruta


@pytest.fixture
def casos(db: str) -> Iterator[AlmacenGemelo]:
    store = AlmacenGemelo(db)
    yield store
    store.close()


@pytest.fixture
def cliente() -> TestClient:
    """The API without its start-up (the start-up merge has its own test)."""
    from asistente.plataforma.api.api import app

    return TestClient(app)


def hecho(nombre: str, valor: Any, *, cuando: datetime, tipo: FactValueType = FactValueType.STRING) -> Fact:
    return Fact(
        fact_id=f"fact_{nombre}",
        name=nombre,
        value=valor,
        value_type=tipo,
        source="test",
        confidence=1.0,
        updated_at=cuando,
    )


def caso_antiguo(
    casos: AlmacenGemelo, case_id: str, user_id: str, *, ejercicio: str, hechos: list[Fact]
) -> GemeloDigital:
    """A case as the frontend created them before the accounts: one per conversation."""
    gemelo = GemeloDigital(
        gemelo_id=case_id,
        user_id=user_id,
        facts=[hecho("periodo_fiscal", ejercicio, cuando=datetime(2025, 1, 1, tzinfo=UTC)), *hechos],
        metadatos_dominio={"fiscal": {"ejercicio": ejercicio}},
    )
    return casos.guardar(gemelo)
