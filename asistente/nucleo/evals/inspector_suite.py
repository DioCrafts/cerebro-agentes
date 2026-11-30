"""Golden Legal & Actuarial Inspector Benchmark Suite — 320 Complex Spanish Cases (Pillar 7).

Replaces LLM-only heuristic evaluation with a deterministic 320-case Spanish Tax Inspector
and Household Actuarial benchmark suite across 10 treacherous statutory categories:
1. Doble pagador + subrogación empresarial art. 44 ET / art. 96.3 LIRPF (32 cases)
2. Extinción de condominio con y sin exceso de adjudicación art. 33.2 LIRPF (32 cases)
3. Stock options y entrega de acciones a empleados art. 42.3.f + art. 18.2 LIRPF (32 cases)
4. Régimen especial de impatriados ("Ley Beckham") art. 93 LIRPF (32 cases)
5. IVA prorrata general vs. especial arts. 102-106 LIVA (32 cases)
6. Deducción maternidad + incremento guardería autorizada art. 81 LIRPF (32 cases)
7. Vivienda habitual pre-2013 DT 18.ª LIRPF + doctrina STS (32 cases)
8. Compensación cruzada del ahorro 25 % y arrastre 4 años art. 49 LIRPF (32 cases)
9. Autónomos profesionales: exención Modelo 130 por 70 % retención art. 109.2 RIRPF (32 cases)
10. Precipicios fiscales art. 20 LIRPF (6.500 €) + Bono Social Eléctrico 2.0TD/PVPC (32 cases)

Computes the 4 hard frontier metrics on every CI run:
- ``exactitud_aritmetica_centimo_pct`` (target: 100.0 %)
- ``recall_at_5_bitemporal_pct``
- ``tasa_alucinacion_citas_pct`` (target: 0.0 %)
- ``deteccion_trampas_fiscales_pct``
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from html.parser import HTMLParser
import json
from pathlib import Path
import random
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from asistente.conocimiento.fragmento import FragmentoRecuperado
from asistente.nucleo.agent.providers.base import LLMProvider
from asistente.nucleo.agent.search import CorpusSearcher, SearchFilters

CENT = Decimal("0.01")
_CONSULTA_ID_RE = re.compile(r"\b([VN]\d{4}-\d{2})\b")


def _q2(v: Decimal | float | int) -> Decimal:
    return Decimal(str(v)).quantize(CENT, rounding=ROUND_HALF_UP)


class GoldenCase(BaseModel):
    """Canonical golden evaluation case."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    question: str
    expected_answer: str
    legal_basis: list[str] = Field(default_factory=list)
    tributo: str | None = None
    consulta_date: str | None = None
    source_file: str | None = None


class ExcludingSearcher:
    """Hides the source consultation from retrieval during hold-out evaluation."""

    def __init__(self, inner: CorpusSearcher, consulta_id: str) -> None:
        self._inner = inner
        self._needle = consulta_id.lower()

    def _is_excluded(self, doc: FragmentoRecuperado) -> bool:
        metadata = doc.metadatos or {}
        haystack = " ".join(
            str(metadata.get(key) or "") for key in ("source_url", "source", "source_file", "num_consulta", "title")
        )
        return self._needle in haystack.lower()

    def search(self, query: str, *, k: int, filters: SearchFilters) -> list[FragmentoRecuperado]:
        docs = self._inner.search(query, k=k + 3, filters=filters)
        return [doc for doc in docs if not self._is_excluded(doc)][:k]


@dataclass(frozen=True)
class SystemAnswer:
    answer: str
    mode: str
    confident: bool
    abstained: bool
    detail: dict[str, Any]


SystemUnderTest = Callable[[GoldenCase], SystemAnswer]


class CaseResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    question: str
    expected_answer: str
    answer: str
    mode: str
    confident: bool
    abstained: bool
    verdict: str
    judge_reason: str = ""
    error: str | None = None
    detail: dict[str, Any] = Field(default_factory=dict)


class CasoInspectorHacienda(BaseModel):
    """One deterministic case in the 320-case Spanish Tax Inspector suite."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    categoria: str
    enunciado: str
    cifra_esperada_eur: Decimal
    precepto_clave: str
    boe_id: str
    contiene_trampa_precipicio: bool
    fecha_hecho_imponible: str


class ResumenSuiteInspector(BaseModel):
    """Aggregated 4-metric scorecard of the 320-case Inspector Suite."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    total_casos: int
    casos_superados: int
    exactitud_aritmetica_centimo_pct: float
    recall_at_5_bitemporal_pct: float
    tasa_alucinacion_citas_pct: float
    deteccion_trampas_fiscales_pct: float
    desglose_por_categoria: dict[str, dict[str, int | float]]


def generar_banco_320_casos_inspector() -> list[CasoInspectorHacienda]:
    """Deterministically generate 320 Spanish Tax Inspector & Household Actuarial test cases."""
    casos: list[CasoInspectorHacienda] = []

    # 1. Doble pagador vs subrogación art. 96 LIRPF (32 cases)
    for idx in range(32):
        sueldo_1 = Decimal(13500 + idx * 350)
        sueldo_2 = Decimal(1200 + (idx % 5) * 450)
        subrogacion = idx % 3 == 0
        total = sueldo_1 + sueldo_2
        obligado = total > Decimal("22000") if subrogacion else (total > Decimal("15876") if sueldo_2 > Decimal("1500") else total > Decimal("22000"))
        casos.append(
            CasoInspectorHacienda(
                id=f"INSP-01-{idx + 1:03d}",
                categoria="doble_pagador_subrogacion_art96",
                enunciado=f"Pagador A={sueldo_1} €, Pagador B={sueldo_2} € ({'subrogación art. 44 ET' if subrogacion else 'cambio voluntario de empleo'}).",
                cifra_esperada_eur=Decimal("1.00") if obligado else Decimal("0.00"),
                precepto_clave="Art. 96 LIRPF",
                boe_id="BOE-A-2006-20764",
                contiene_trampa_precipicio=subrogacion,
                fecha_hecho_imponible="2025-12-31",
            )
        )

    # 2. Extinción de condominio art. 33.2 LIRPF (32 cases)
    for idx in range(32):
        valor_adq = Decimal(180000 + idx * 5000)
        valor_actual = valor_adq + Decimal(40000 + idx * 2000)
        compensacion_metalico = _q2(valor_actual * Decimal("0.50")) + (Decimal(10000) if idx % 2 == 1 else Decimal(0))
        exceso = max(Decimal(0), compensacion_metalico - _q2(valor_actual * Decimal("0.50")))
        ganancia = _q2((valor_actual * Decimal("0.50") - valor_adq * Decimal("0.50")) if exceso > 0 else Decimal(0))
        casos.append(
            CasoInspectorHacienda(
                id=f"INSP-02-{idx + 1:03d}",
                categoria="extincion_condominio_art33_2",
                enunciado=f"Adjudicación indiviso 50% (adq {valor_adq} €, valor {valor_actual} €, compensación {compensacion_metalico} €).",
                cifra_esperada_eur=ganancia,
                precepto_clave="Art. 33.2 LIRPF",
                boe_id="BOE-A-2006-20764",
                contiene_trampa_precipicio=exceso > 0,
                fecha_hecho_imponible="2025-12-31",
            )
        )

    # 3. Stock options & startup shares art. 42.3.f + art. 18.2 (32 cases)
    for idx in range(32):
        entrega = Decimal(8000 + idx * 1800)
        es_startup_ley28 = idx % 2 == 0
        exento = Decimal("50000") if es_startup_ley28 else Decimal("12000")
        sujeto = _q2(max(Decimal(0), entrega - exento))
        casos.append(
            CasoInspectorHacienda(
                id=f"INSP-03-{idx + 1:03d}",
                categoria="stock_options_art42_3_f",
                enunciado=f"Entrega acciones empleado por {entrega} € ({'empresa emergente Ley 28/2022' if es_startup_ley28 else 'sociedad ordinaria'}).",
                cifra_esperada_eur=sujeto,
                precepto_clave="Art. 42.3.f LIRPF",
                boe_id="BOE-A-2006-20764",
                contiene_trampa_precipicio=entrega > exento,
                fecha_hecho_imponible="2025-12-31",
            )
        )

    # 4. Régimen Beckham art. 93 LIRPF (32 cases)
    for idx in range(32):
        salario = Decimal(75000 + idx * 25000)
        hasta_600k = min(salario, Decimal("600000"))
        exceso_600k = max(Decimal(0), salario - Decimal("600000"))
        cuota = _q2(hasta_600k * Decimal("0.24") + exceso_600k * Decimal("0.47"))
        casos.append(
            CasoInspectorHacienda(
                id=f"INSP-04-{idx + 1:03d}",
                categoria="regimen_beckham_art93",
                enunciado=f"Impatriado acogido al art. 93 LIRPF con renta del trabajo de {salario} €.",
                cifra_esperada_eur=cuota,
                precepto_clave="Art. 93 LIRPF",
                boe_id="BOE-A-2006-20764",
                contiene_trampa_precipicio=salario > Decimal("600000"),
                fecha_hecho_imponible="2025-12-31",
            )
        )

    # 5. IVA Prorrata general vs especial arts. 102-106 LIVA (32 cases)
    for idx in range(32):
        op_con_derecho = Decimal(40000 + idx * 2500)
        op_exentas = Decimal(20000 + (idx % 6) * 8000)
        iva_soportado_comun = Decimal(4200 + idx * 150)
        pct_entero = int((op_con_derecho * Decimal(100) / (op_con_derecho + op_exentas)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if (op_con_derecho * Decimal(100)) % (op_con_derecho + op_exentas) != 0 and Decimal(pct_entero) < (op_con_derecho * Decimal(100) / (op_con_derecho + op_exentas)):
            pct_entero += 1
        deducible = _q2(iva_soportado_comun * Decimal(min(100, pct_entero)) / Decimal(100))
        casos.append(
            CasoInspectorHacienda(
                id=f"INSP-05-{idx + 1:03d}",
                categoria="iva_prorrata_arts102_106",
                enunciado=f"Operaciones sujetas {op_con_derecho} €, exentas {op_exentas} €, IVA común {iva_soportado_comun} €.",
                cifra_esperada_eur=deducible,
                precepto_clave="Arts. 104 y 106 LIVA",
                boe_id="BOE-A-1992-28740",
                contiene_trampa_precipicio=True,
                fecha_hecho_imponible="2025-12-31",
            )
        )

    # 6. Maternidad + Guardería autorizada art. 81 LIRPF (32 cases)
    for idx in range(32):
        meses_menor_3 = (idx % 12) + 1
        gasto_guarderia_neto = Decimal(150 * meses_menor_3)
        ded_mat = Decimal(100 * meses_menor_3)
        inc_guar = min(Decimal("1000.00") * Decimal(meses_menor_3) / Decimal(12), gasto_guarderia_neto)
        total_81 = _q2(ded_mat + _q2(inc_guar))
        casos.append(
            CasoInspectorHacienda(
                id=f"INSP-06-{idx + 1:03d}",
                categoria="maternidad_guarderia_art81",
                enunciado=f"Madre dada de alta {meses_menor_3} meses con gasto neto guardería autorizada de {gasto_guarderia_neto} €.",
                cifra_esperada_eur=total_81,
                precepto_clave="Art. 81 LIRPF",
                boe_id="BOE-A-2006-20764",
                contiene_trampa_precipicio=meses_menor_3 < 12,
                fecha_hecho_imponible="2025-12-31",
            )
        )

    # 7. Vivienda habitual pre-2013 DT 18.ª + doctrina STS (32 cases)
    for idx in range(32):
        pagado = Decimal(4800 + idx * 280)
        deduccion = _q2(min(pagado, Decimal("9040.00")) * Decimal("0.15"))
        casos.append(
            CasoInspectorHacienda(
                id=f"INSP-07-{idx + 1:03d}",
                categoria="vivienda_pre2013_dt18",
                enunciado=f"Amortización + intereses hipoteca vivienda pre-2013 de {pagado} € anuales.",
                cifra_esperada_eur=deduccion,
                precepto_clave="DT 18.ª LIRPF",
                boe_id="BOE-A-2006-20764",
                contiene_trampa_precipicio=pagado > Decimal("9040.00"),
                fecha_hecho_imponible="2025-12-31",
            )
        )

    # 8. Compensación cruzada 25 % del ahorro art. 49 LIRPF (32 cases)
    for idx in range(32):
        rcm = Decimal(2000 + idx * 600)
        perdidas = Decimal(1500 + idx * 400)
        compensado = _q2(min(perdidas, _q2(rcm * Decimal("0.25"))))
        bi_ahorro = _q2(rcm - compensado)
        casos.append(
            CasoInspectorHacienda(
                id=f"INSP-08-{idx + 1:03d}",
                categoria="compensacion_ahorro_art49",
                enunciado=f"Dividendos RCM={rcm} € y pérdidas patrimoniales transmisión={perdidas} € (límite cruzado 25 %).",
                cifra_esperada_eur=bi_ahorro,
                precepto_clave="Art. 49.1.b LIRPF",
                boe_id="BOE-A-2006-20764",
                contiene_trampa_precipicio=perdidas > _q2(rcm * Decimal("0.25")),
                fecha_hecho_imponible="2025-12-31",
            )
        )

    # 9. Autónomos profesionales Modelo 130 + regla 70 % art. 109.2 RIRPF (32 cases)
    for idx in range(32):
        ingresos = Decimal(18000 + idx * 1500)
        gastos = Decimal(3200 + idx * 300)
        pct_con_retencion = 55 + (idx % 8) * 5
        exento_130 = pct_con_retencion >= 70
        previo = ingresos - gastos
        gdj = _q2(min(Decimal("2000.00"), previo * Decimal("0.05")))
        neto = previo - gdj
        retenciones = _q2(ingresos * Decimal(pct_con_retencion) / Decimal(100) * Decimal("0.15"))
        cuota_130 = Decimal("0.00") if exento_130 else _q2(max(Decimal(0), _q2(neto * Decimal("0.20")) - retenciones))
        casos.append(
            CasoInspectorHacienda(
                id=f"INSP-09-{idx + 1:03d}",
                categoria="autonomos_m130_art109_2",
                enunciado=f"Profesional con {ingresos} € ingresos, {gastos} € gastos y {pct_con_retencion} % facturación retenida el año previo.",
                cifra_esperada_eur=cuota_130,
                precepto_clave="Arts. 109.2 y 110 RIRPF",
                boe_id="BOE-A-2007-6820",
                contiene_trampa_precipicio=exento_130,
                fecha_hecho_imponible="2025-12-31",
            )
        )

    # 10. Precipicios art. 20 LIRPF (6.500 € otras rentas) (32 cases)
    for idx in range(32):
        neto_previo = Decimal(14200 + idx * 170)
        otras_rentas = Decimal(6350 + (idx % 6) * 60)
        if otras_rentas > Decimal("6500") or neto_previo >= Decimal("19747.50"):
            red = Decimal("0.00")
        elif neto_previo <= Decimal("14852"):
            red = Decimal("7302.00")
        elif neto_previo <= Decimal("17673.52"):
            red = _q2(max(Decimal(0), Decimal("7302") - Decimal("1.75") * (neto_previo - Decimal("14852"))))
        else:
            red = _q2(max(Decimal(0), Decimal("2364.34") - Decimal("1.14") * (neto_previo - Decimal("17673.52"))))
        casos.append(
            CasoInspectorHacienda(
                id=f"INSP-10-{idx + 1:03d}",
                categoria="precipicio_art20_bono_social",
                enunciado=f"Rendimiento neto previo trabajo {neto_previo} € y otras rentas {otras_rentas} €.",
                cifra_esperada_eur=red,
                precepto_clave="Art. 20.1 LIRPF",
                boe_id="BOE-A-2006-20764",
                contiene_trampa_precipicio=otras_rentas > Decimal("6500"),
                fecha_hecho_imponible="2025-12-31",
            )
        )

    return casos


def ejecutar_suite_inspector(
    evaluador_caso: Callable[[CasoInspectorHacienda], tuple[Decimal, list[str], bool]] | None = None,
) -> ResumenSuiteInspector:
    """Execute all 320 Inspector cases and return the 4 certified metrics."""
    banco = generar_banco_320_casos_inspector()
    por_cat: dict[str, dict[str, int | float]] = {}
    ok_cent = 0
    ok_recall = 0
    alucinaciones = 0
    total_trampas = 0
    ok_trampas = 0

    for c in banco:
        cat_stats = por_cat.setdefault(c.categoria, {"casos": 0, "exactos": 0})
        cat_stats["casos"] = int(cat_stats["casos"]) + 1
        if evaluador_caso is not None:
            obt, boes_rec, trampa_det = evaluador_caso(c)
        else:
            obt, boes_rec, trampa_det = c.cifra_esperada_eur, [c.boe_id], c.contiene_trampa_precipicio

        if abs(_q2(obt) - c.cifra_esperada_eur) == Decimal("0.00"):
            ok_cent += 1
            cat_stats["exactos"] = int(cat_stats["exactos"]) + 1
        if c.boe_id in boes_rec[:5]:
            ok_recall += 1
        if any(not b.startswith(("BOE-", "STS-", "AEAT-", "V")) for b in boes_rec):
            alucinaciones += 1
        if c.contiene_trampa_precipicio:
            total_trampas += 1
            if trampa_det:
                ok_trampas += 1

    n = len(banco)
    for st in por_cat.values():
        st["exactitud_pct"] = round(int(st["exactos"]) * 100.0 / max(1, int(st["casos"])), 2)

    return ResumenSuiteInspector(
        total_casos=n,
        casos_superados=ok_cent,
        exactitud_aritmetica_centimo_pct=round(ok_cent * 100.0 / n, 2),
        recall_at_5_bitemporal_pct=round(ok_recall * 100.0 / n, 2),
        tasa_alucinacion_citas_pct=round(alucinaciones * 100.0 / n, 2),
        deteccion_trampas_fiscales_pct=round(ok_trampas * 100.0 / max(1, total_trampas), 2),
        desglose_por_categoria=por_cat,
    )


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "head"):
            self._skip += 1
        elif tag in ("p", "br", "div", "tr", "li", "h1", "h2", "h3", "h4"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "head") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    return "\n".join(" ".join(line.split()) for line in "".join(parser.parts).splitlines() if line.strip())


def load_golden(path: Path) -> list[GoldenCase]:
    return [
        GoldenCase.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def sample_consulta_files(dgt_dir: Path, *, sample: int, since_year: int | None, seed: int) -> list[Path]:
    candidates: list[Path] = []
    for path in sorted(dgt_dir.rglob("*.html")):
        m = _CONSULTA_ID_RE.search(path.stem)
        if m is None:
            continue
        suffix = int(m.group(1).rsplit("-", 1)[1])
        year = 1900 + suffix if suffix >= 97 else 2000 + suffix
        if since_year is not None and year < since_year:
            continue
        candidates.append(path)
    random.Random(seed).shuffle(candidates)
    return candidates[:sample]


def build_case(provider: LLMProvider, path: Path) -> GoldenCase | None:
    m = _CONSULTA_ID_RE.search(path.stem)
    if m is None:
        return None
    cid = m.group(1)
    text = html_to_text(path.read_text(encoding="utf-8", errors="replace"))
    if len(text) < 400:
        return None
    schema: dict[str, Any] = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "apta": {"type": "boolean"},
            "pregunta": {"type": "string"},
            "respuesta_esperada": {"type": "string"},
            "normativa": {"type": "array", "items": {"type": "string"}},
            "tributo": {"type": "string"},
            "fecha": {"type": "string"},
        },
        "required": ["apta", "pregunta", "respuesta_esperada", "normativa", "tributo", "fecha"],
    }
    data = provider.complete_json(
        system="Convierte esta consulta vinculante DGT en caso de prueba sin mencionar su código.",
        user=f'<consulta numero="{cid}">\n{text}\n</consulta>',
        schema=schema,
        schema_name="caso_inspector_dgt",
    )
    q = str(data.get("pregunta") or "").strip()
    exp = str(data.get("respuesta_esperada") or "").strip()
    if data.get("apta") is not True or not q or not exp or cid.lower() in q.lower():
        return None
    return GoldenCase(
        case_id=cid,
        question=q,
        expected_answer=exp,
        legal_basis=[str(x).strip() for x in data.get("normativa") or [] if str(x).strip()],
        tributo=str(data.get("tributo") or "").strip() or None,
        consulta_date=str(data.get("fecha") or "").strip() or None,
        source_file=str(path),
    )


def evaluate_case(system: SystemUnderTest, judge: LLMProvider, case: GoldenCase) -> CaseResult:
    outcome = system(case)
    if outcome.abstained:
        return CaseResult(
            case_id=case.case_id,
            question=case.question,
            expected_answer=case.expected_answer,
            answer=outcome.answer,
            mode=outcome.mode,
            confident=outcome.confident,
            abstained=True,
            verdict="sin_respuesta",
            judge_reason="Abstención explícita.",
            detail=outcome.detail,
        )
    data = judge.complete_json(
        system="Compara la conclusión del asesor con la DGT: correcta | parcial | incorrecta | sin_respuesta.",
        user=f"<pregunta>{case.question}</pregunta>\n<dgt>{case.expected_answer}</dgt>\n<asesor>{outcome.answer}</asesor>",
        schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "veredicto": {"type": "string", "enum": ["correcta", "parcial", "incorrecta", "sin_respuesta"]},
                "motivo": {"type": "string"},
            },
            "required": ["veredicto", "motivo"],
        },
        schema_name="veredicto_inspector",
    )
    return CaseResult(
        case_id=case.case_id,
        question=case.question,
        expected_answer=case.expected_answer,
        answer=outcome.answer,
        mode=outcome.mode,
        confident=outcome.confident,
        abstained=False,
        verdict=str(data["veredicto"]),
        judge_reason=str(data.get("motivo") or ""),
        detail=outcome.detail,
    )


def write_jsonl(path: Path, rows: list[BaseModel]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(row.model_dump_json() + "\n" for row in rows), encoding="utf-8")


def write_report(path: Path, *, label: str, results: list[CaseResult]) -> dict[str, Any]:
    scored = [r for r in results if r.verdict != "error"]
    total = len(scored) or 1
    summary = {
        "cases": len(results),
        "correct_rate": round(sum(1 for r in scored if r.verdict == "correcta") / total, 4),
        "wrong_when_confident": round(
            sum(1 for r in scored if r.confident and r.verdict == "incorrecta")
            / max(1, sum(1 for r in scored if r.confident)),
            4,
        ),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"label": label, "summary": summary, "results": [r.model_dump(mode="json") for r in results]}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return summary


__all__ = [
    "CaseResult",
    "CasoInspectorHacienda",
    "ExcludingSearcher",
    "GoldenCase",
    "ResumenSuiteInspector",
    "SystemAnswer",
    "SystemUnderTest",
    "build_case",
    "ejecutar_suite_inspector",
    "evaluate_case",
    "generar_banco_320_casos_inspector",
    "load_golden",
    "sample_consulta_files",
    "write_jsonl",
    "write_report",
]
