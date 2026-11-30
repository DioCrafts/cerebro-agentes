"""Phase 4 of the UX redesign: the calculators stop asking twice.

* ``trimestres_130``: what each quarter of modelo 130 leaves for the next one, kept in the account so the
  Autónomos screen fills the next quarter by itself.
* ``origen`` on ``PUT /cases/{id}/facts/{name}``: a figure the user confirmed from a document keeps that document as
  its source, so every screen can say where it came from.
"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient
import pytest

from asistente.ambitos.fiscal.calculo.optimizador import DETALLE_A_TEXTO, detalle_a_texto
from asistente.ambitos.fiscal.profile import DETALLE_FACT_TYPES, TRIMESTRES_130, DatosInvalidosError
from asistente.ambitos.fiscal.vocabulario import HECHOS_FISCALES
from asistente.plataforma.api.api import app

client = TestClient(app)


def _nuevo_caso(usuario: str) -> str:
    respuesta = client.post("/cases", json={"user_id": usuario, "periodo_fiscal": "2026"})
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    return cuerpo.get("case_id") or cuerpo["gemelo_id"]


def _hecho(caso: dict, nombre: str) -> dict | None:
    return next((f for f in caso["facts"] if f["name"] == nombre), None)


def test_trimestres_130_is_a_structured_fact_of_the_tax_module() -> None:
    assert DETALLE_FACT_TYPES[TRIMESTRES_130] == "string"
    assert TRIMESTRES_130 in DETALLE_A_TEXTO
    assert any(h.nombre == TRIMESTRES_130 and h.tipo == "json" for h in HECHOS_FISCALES)


def test_trimestres_130_has_one_canonical_text() -> None:
    texto = detalle_a_texto(
        TRIMESTRES_130,
        {"2026": {"1": {"pago_previo": 450.0}, "2": {"pago_previo": "300.50", "minoracion_pendiente": 10}}},
    )
    assert json.loads(texto) == {
        "2026": {
            "1": {"pago_previo": "450", "minoracion_pendiente": "0"},
            "2": {"pago_previo": "300.5", "minoracion_pendiente": "10"},
        }
    }
    # The same figures written another way give the same text.
    assert texto == detalle_a_texto(
        TRIMESTRES_130, '{"2026":{"2":{"minoracion_pendiente":"10.00","pago_previo":300.5},"1":{"pago_previo":"450"}}}'
    )


@pytest.mark.parametrize(
    ("valor", "mensaje"),
    [
        ({"26": {}}, "no es un año"),
        ({"2026": {"5": {"pago_previo": 1}}}, "el trimestre «5» de 2026 no existe"),
        ({"2026": {"1": {"pago_previo": -1}}}, "1.º de 2026"),
        ({"2026": {"1": {"pago_previo": 1, "otra": 2}}}, "1.º de 2026"),
        ("no es json", "no se puede leer"),
    ],
)
def test_bad_quarters_are_refused_with_a_spanish_sentence(valor: object, mensaje: str) -> None:
    with pytest.raises(DatosInvalidosError, match=mensaje):
        detalle_a_texto(TRIMESTRES_130, valor)


def test_put_stores_the_quarters_canonical_and_refuses_bad_ones() -> None:
    case_id = _nuevo_caso("autonoma-trimestres")
    ruta = f"/cases/{case_id}/facts/{TRIMESTRES_130}"
    guardado = client.put(ruta, json={"value": json.dumps({"2026": {"1": {"pago_previo": 450}}})})
    assert guardado.status_code == 200, guardado.text
    hecho = _hecho(guardado.json(), TRIMESTRES_130)
    assert hecho is not None
    assert json.loads(hecho["value"]) == {"2026": {"1": {"pago_previo": "450", "minoracion_pendiente": "0"}}}
    # Stored once as JSON text (not a JSON string holding JSON text), like the spouse's figures.
    conyuge = client.put(f"/cases/{case_id}/facts/datos_conyuge", json={"value": json.dumps({"edad": 41})})
    assert _hecho(conyuge.json(), "datos_conyuge")["value"] == '{"edad":41}'
    malo = client.put(ruta, json={"value": json.dumps({"2026": {"7": {"pago_previo": 1}}})})
    assert malo.status_code == 422
    assert "no existe" in malo.json()["detail"]


def test_a_figure_confirmed_from_a_document_keeps_the_document_as_its_source() -> None:
    case_id = _nuevo_caso("origen-documento")
    leido = client.put(
        f"/cases/{case_id}/facts/retenciones",
        json={"value": 5780, "origen": "  Certificado de   retenciones "},
    )
    assert leido.status_code == 200, leido.text
    assert _hecho(leido.json(), "retenciones")["source"] == "documento:Certificado de retenciones"
    # A shared household fact too (it is stored by another branch of the endpoint).
    region = client.put(f"/cases/{case_id}/facts/comunidad_autonoma", json={"value": "Madrid", "origen": "Nómina"})
    assert _hecho(region.json(), "comunidad_autonoma")["source"] == "documento:Nómina"
    # Typed by hand, the origin is the user's edit.
    tecleado = client.put(f"/cases/{case_id}/facts/retenciones", json={"value": 5800})
    assert _hecho(tecleado.json(), "retenciones")["source"] == "user_edit"


def test_the_origin_is_bounded() -> None:
    case_id = _nuevo_caso("origen-largo")
    respuesta = client.put(f"/cases/{case_id}/facts/retenciones", json={"value": 1, "origen": "x" * 81})
    assert respuesta.status_code == 422
