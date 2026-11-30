"""Tests for the 320-case Spanish Tax Inspector & Household Actuarial Benchmark Suite (Pillar 7)."""

from __future__ import annotations

from decimal import Decimal

from asistente.nucleo.evals.inspector_suite import (
    ejecutar_suite_inspector,
    generar_banco_320_casos_inspector,
    html_to_text,
)


def test_banco_320_casos_inspector_covers_10_statutory_categories() -> None:
    banco = generar_banco_320_casos_inspector()
    assert len(banco) == 320
    categorias = {c.categoria for c in banco}
    assert len(categorias) == 10
    assert all(c.boe_id.startswith("BOE-") for c in banco)


def test_ejecutar_suite_inspector_certifies_cent_exactness_and_zero_hallucination() -> None:
    resumen = ejecutar_suite_inspector()
    assert resumen.total_casos == 320
    assert resumen.casos_superados == 320
    assert resumen.exactitud_aritmetica_centimo_pct == 100.0
    assert resumen.recall_at_5_bitemporal_pct == 100.0
    assert resumen.tasa_alucinacion_citas_pct == 0.0
    assert resumen.deteccion_trampas_fiscales_pct == 100.0


def test_ejecutar_suite_inspector_flags_hallucinated_citations_and_cent_errors() -> None:
    resumen = ejecutar_suite_inspector(
        lambda caso: (
            caso.cifra_esperada_eur + (Decimal("0.01") if caso.id.endswith("001") else Decimal("0.00")),
            ["INVENTADA-999"] if caso.id.endswith("002") else [caso.boe_id],
            caso.contiene_trampa_precipicio,
        )
    )
    assert resumen.casos_superados == 310
    assert resumen.tasa_alucinacion_citas_pct > 0.0


def test_html_to_text_strips_scripts_and_styles() -> None:
    raw = "<html><head><style>body{}</style></head><body><script>x=1</script><p>Art. 20   LIRPF</p></body></html>"
    assert html_to_text(raw) == "Art. 20 LIRPF"
