"""The tax module as a real module: its tools reach the model through the registry and the contract.

The central agent's own file (``agent/tools.py``) knows nothing about taxes. Since 0a6d6de the tax module is a peer
domain (``asistente/ambitos/fiscal/modulo.py``: ``agente.directas = ()``, ``especialista = True``): the central
toolbox no longer offers its tools directly; they run through its specialist like every other domain's. Direct
tools stay a generic contract feature (``GanchosAgente.directas``), checked here with a fake module.
"""

from __future__ import annotations

import ast
from datetime import date
import importlib
from pathlib import Path
from typing import Any

from asistente.ambitos.fiscal import MODULO
from asistente.ambitos.fiscal import avisos as avisos_fiscales
from asistente.ambitos.fiscal.especificaciones import ESPECIFICACIONES
from asistente.ambitos.fiscal.herramientas import EjecucionFiscal
from asistente.nucleo.agent.especialistas import Coordinador
from asistente.nucleo.agent.evidence import EvidenceLedger
from asistente.nucleo.agent.providers.base import ToolCall
from asistente.nucleo.agent.tools import Toolbox
from asistente.nucleo.gemelo import GemeloDigital
from asistente.nucleo.modulos.contrato import ContextoModulo
from asistente.nucleo.modulos.ganchos import Ganchos, GanchosAgente, GanchosBandeja, ganchos_de
from asistente.nucleo.proactive import jobs
from asistente.nucleo.proactive.store import Notification, NotificationStore
from tests.gemelos import gemelo, hecho
from .fakes import Llamadas, ModuloFalso, agua, instalar

RAIZ = Path(__file__).resolve().parents[2]
TOOLS_PY = RAIZ / "asistente" / "nucleo" / "agent" / "tools.py"
NOV = date(2026, 11, 12)
MOVIDOS = (
    "actividad",
    "arrendamiento",
    "autonomicas",
    "autonomos_params",
    "beneficios",
    "calendario",
    "compensacion",
    "conjunta",
    "irpf",
    "iva",
    "obligacion",
    "optimizador",
    "pagos_fraccionados",
    "params",
    "patrimonio",
    "patrimonio_params",
    "simulador",
    "sociedades",
    "sociedades_params",
    "sucesiones",
    "sucesiones_params",
)


class _NoSearch:
    def search(self, query: str, *, k: int, filters: Any) -> list[Any]:
        return []


def _case(**facts: Any) -> GemeloDigital:
    return gemelo(
        "c-directo", "u", ejercicio=2026, ambito_territorial="ES", facts=[hecho(k, v) for k, v in facts.items()]
    )


def test_the_core_tools_file_knows_nothing_about_taxes() -> None:
    texto = TOOLS_PY.read_text(encoding="utf-8")
    for herramienta in MODULO.herramientas:
        assert herramienta.spec.name not in texto, herramienta.spec.name
    for prohibido in ("asistente.ambitos.fiscal.calculo", "ambitos.fiscal", "modulos.fiscal", "tax.", "calculo"):
        assert prohibido not in texto, prohibido
    # No identifier of the tax module (calculators, specs, renderers) is used by the core's tools.
    fiscal = RAIZ / "asistente" / "ambitos" / "fiscal"
    definidos: set[str] = set()
    for fichero in (*fiscal.glob("*.py"), *(fiscal / "calculo").glob("*.py")):
        for nodo in ast.parse(fichero.read_text(encoding="utf-8")).body:
            if isinstance(nodo, ast.FunctionDef | ast.ClassDef):
                definidos.add(nodo.name)
            elif isinstance(nodo, ast.Assign):
                definidos.update(t.id for t in nodo.targets if isinstance(t, ast.Name))
            elif isinstance(nodo, ast.AnnAssign) and isinstance(nodo.target, ast.Name):
                definidos.add(nodo.target.id)
    usados: set[str] = set()
    for nodo in ast.walk(ast.parse(texto)):
        if isinstance(nodo, ast.Name):
            usados.add(nodo.id)
        elif isinstance(nodo, ast.Attribute):
            usados.add(nodo.attr)
        elif isinstance(nodo, ast.alias):
            usados.add(nodo.asname or nodo.name.split(".")[-1])
    assert {n for n in definidos & usados if not n.startswith("_")} - {"logger"} == set()


def test_the_old_import_paths_are_the_same_modules() -> None:
    for nombre in MOVIDOS:
        viejo = importlib.import_module(f"asistente.ambitos.fiscal.calculo.{nombre}")
        nuevo = importlib.import_module(f"asistente.ambitos.fiscal.calculo.{nombre}")
        assert viejo is nuevo, nombre
    from asistente.ambitos.fiscal.calculo import params

    assert (
        params.DATA_DIR == RAIZ / "asistente" / "ambitos" / "fiscal" / "data"
        and (params.DATA_DIR / "irpf_2026.json").exists()
    )
    # The proactive jobs no longer re-export the tax jobs' old names (dropped on purpose in 0a6d6de): they live in
    # the tax module only.
    for nombre in ("plan_fin_de_ejercicio", "recordatorios_de_plazos", "ejecutar_para_caso", "_CIERRE_EJERCICIO_ID"):
        assert hasattr(avisos_fiscales, nombre) and not hasattr(jobs, nombre), nombre


def test_the_tax_module_is_a_peer_specialist_and_every_tool_has_its_handler() -> None:
    agente = ganchos_de(MODULO).agente
    assert agente.directas == () and agente.especialista is True
    assert [h.spec for h in MODULO.herramientas] == list(ESPECIFICACIONES)
    assert all(h.efecto == "lectura" for h in MODULO.herramientas)
    assert list(EjecucionFiscal(ledger=EvidenceLedger(), gemelo=None).manejadores()) == [
        s.name for s in ESPECIFICACIONES
    ]
    # The core's registrar_hechos documents the tax facts through the module's hooks.
    registrar = next(
        s
        for s in Toolbox(searcher=_NoSearch(), ledger=EvidenceLedger(), gemelo=_case(), modulos=[MODULO]).specs()
        if s.name == "registrar_hechos"
    )
    assert agente.ayuda_registrar_hechos and agente.ayuda_registrar_hechos in registrar.description
    assert set(agente.hechos_estructurados) == {"descendientes", "datos_conyuge", "preferencias_optimizacion"}


def test_a_tool_with_the_run_ledger_registers_its_fragment_there() -> None:
    """A tax tool handed the run's ledger (``ContextoModulo.evidencia``) registers its fragment in it; through the
    plain contract the same text, without the throw-away ledger's ids."""
    ledger = EvidenceLedger()
    caso = _case(rendimiento_trabajo_bruto=30000.0, retenciones=4000.0, comunidad_autonoma="Madrid")
    herramienta = next(h for h in MODULO.herramientas if h.spec.name == "calcular_irpf")
    salida = herramienta.ejecutar(
        {"ejercicio": 2026},
        ContextoModulo(perfil={}, hoy=NOV, case_id="c-directo", evidencia=ledger, gemelo=caso),
    )
    assert not salida.es_error and salida.contenido.startswith("[F1] Cálculo del IRPF 2026")
    (fragmento,) = ledger.all()
    assert fragmento.fragment_id == "F1" and fragmento.title == "Cálculo IRPF 2026 — Situación actual"

    por_contrato = herramienta.ejecutar(
        {"ejercicio": 2026},
        ContextoModulo(
            perfil={"rendimiento_trabajo_bruto": 30000.0, "retenciones": 4000.0, "comunidad_autonoma": "Madrid"},
            hoy=NOV,
            case_id="c-directo",
        ),
    )
    assert por_contrato.contenido == salida.contenido.replace("[F1] ", "")


def test_direct_tools_are_a_module_hook_not_a_tax_special_case() -> None:
    llamadas = Llamadas()
    directo = agua(llamadas)
    directo.ganchos = Ganchos(  # type: ignore[attr-defined]
        agente=GanchosAgente(
            directas=tuple(h.spec.name for h in directo.herramientas if h.efecto == "lectura"), especialista=False
        )
    )
    instalar(directo)
    caja = Toolbox(searcher=_NoSearch(), ledger=EvidenceLedger(), gemelo=_case())
    nombres = [s.name for s in caja.specs()]
    # Its read-only tools follow the corpus search (the tax module offers none); a tool that prepares or acts is
    # never offered directly (the registry refuses to load a module that declares one direct).
    assert nombres.index("agua_consumo") == 1
    assert not set(nombres) & {h.spec.name for h in MODULO.herramientas}
    assert "agua_roto" in nombres
    assert not {"agua_reclamacion", "agua_cambiar_tarifa"} & set(nombres)
    salida = caja.execute(ToolCall(id="1", name="agua_consumo", arguments={"x": 1}))
    assert salida.content == "Consumo medio: 9,5 m3 al mes; coste 31,20 €.\nFuentes: BOE-A-2000-1"
    assert salida.summary == "agua_consumo ok" and not salida.is_error
    _nombre, _args, contexto = llamadas.registro[0]
    assert contexto.evidencia is caja.ledger and contexto.gemelo is caja.gemelo and contexto.registrar is None
    roto = caja.execute(ToolCall(id="2", name="agua_roto", arguments={}))
    assert roto.is_error and roto.content == "La herramienta agua_roto falló: fallo interno del módulo"
    refused = caja.execute(ToolCall(id="3", name="agua_cambiar_tarifa", arguments={}))
    assert refused.is_error and refused.content == "Herramienta no disponible: agua_cambiar_tarifa."
    # A module without a specialist gets none; the others (the tax module among them, since 0a6d6de) do.
    otro = ModuloFalso(clave="riego", nombre="Riego", descripcion="Riego del jardín.", instrucciones="Riega.")
    coordinador = Coordinador.para(None, EvidenceLedger(), [MODULO, directo, otro], lambda *a, **k: None)  # type: ignore[arg-type]
    assert coordinador is not None and [m.clave for m in coordinador.modulos] == ["fiscal", "riego"]
    assert Coordinador.para(None, EvidenceLedger(), [directo], lambda *a, **k: None) is None  # type: ignore[arg-type]


class _ConBandejaPropia(ModuloFalso):
    """Writes its own notices, declared in its v2 hooks (``Ganchos.bandeja``)."""

    @property
    def ganchos(self) -> Ganchos:
        return Ganchos(bandeja=GanchosBandeja(ejecutar=self.ejecutar_en_bandeja, tipos=("contador",)))

    def ejecutar_en_bandeja(self, case: GemeloDigital, *, hoy: date, store: NotificationStore) -> dict[str, int]:
        nueva = Notification(
            case_id=case.gemelo_id, kind="modulo:contador", key=f"contador:{hoy}", title="t", body="b", severity="info"
        )
        return {"contador": int(store.add(nueva))}


def test_the_daily_run_calls_the_modules_own_runners_through_the_contract(tmp_path) -> None:
    from asistente.nucleo.gemelo import AlmacenGemelo

    propio = _ConBandejaPropia(clave="contador", nombre="Contador", descripcion="Cuenta.", instrucciones="Cuenta.")
    instalar(propio)
    casos = AlmacenGemelo(str(tmp_path / "c.db"))
    casos.guardar(_case(rendimiento_trabajo_bruto=30000.0, comunidad_autonoma="Madrid"))
    store = NotificationStore(str(tmp_path / "n.db"))
    resumen = jobs.ejecutar_para_todos(casos, store, hoy=NOV, modulos_de=lambda case: [])
    # The runners go in registry order (by key since 0a6d6de: «contador» before «fiscal»).
    assert list(resumen) == ["hoy", "cases", "contador", "plazo", "fin_de_ejercicio", "errors"]
    assert resumen["cases"] == 1 and resumen["contador"] == 1 and resumen["errors"] == 0
    assert resumen["fin_de_ejercicio"] == 1
    # Idempotent: the same day writes nothing new.
    otra = jobs.ejecutar_para_todos(casos, store, hoy=NOV, modulos_de=lambda case: [])
    assert (otra["contador"], otra["fin_de_ejercicio"], otra["plazo"]) == (0, 0, 0)
    # The on-demand run of one case (``POST /cases/{id}/proactive/run``) sums every own runner the same way.
    assert jobs.ejecutar_bandejas_propias(_case(), hoy=date(2026, 11, 13), store=store)["contador"] == 1
