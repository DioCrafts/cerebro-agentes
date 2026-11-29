"""Clinical UCUM unit normalization and LOINC biomarker reference catalog (`salud.ucum`).

Uses exact `Decimal` molecular-weight conversion factors so longitudinal blood tests from
different laboratories (e.g., glucose in `mmol/L` vs `mg/dL`, vitamin D 25-OH in `nmol/L`
vs `ng/mL`, LDL cholesterol in `mmol/L` vs `mg/dL`, creatinine in `umol/L` vs `mg/dL`) are
normalized to canonical clinical units without LLM rounding errors.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP


@dataclass(frozen=True)
class BiomarcadorLOINC:
    """Canonical clinical biomarker metadata and adult reference range."""

    clave: str
    codigo_loinc: str
    nombre: str
    unidad_canonica: str
    rango_min: Decimal
    rango_max: Decimal
    sistema_fisiologico: str
    # unidad_origen -> multiplicative factor to convert INTO unidad_canonica
    factores_a_canonica: dict[str, Decimal]


CATALOGO_LOINC: dict[str, BiomarcadorLOINC] = {
    "glucosa_ayunas": BiomarcadorLOINC(
        clave="glucosa_ayunas",
        codigo_loinc="1558-6",
        nombre="Glucosa basal en suero/plasma",
        unidad_canonica="mg/dL",
        rango_min=Decimal("70"),
        rango_max=Decimal("99"),
        sistema_fisiologico="metabolico",
        factores_a_canonica={"mg/dL": Decimal("1"), "mmol/L": Decimal("18.0182")},
    ),
    "hba1c": BiomarcadorLOINC(
        clave="hba1c",
        codigo_loinc="4548-4",
        nombre="Hemoglobina glicosilada (HbA1c)",
        unidad_canonica="%",
        rango_min=Decimal("4.0"),
        rango_max=Decimal("5.6"),
        sistema_fisiologico="metabolico",
        factores_a_canonica={"%": Decimal("1")},
    ),
    "colesterol_ldl": BiomarcadorLOINC(
        clave="colesterol_ldl",
        codigo_loinc="13457-7",
        nombre="Colesterol LDL",
        unidad_canonica="mg/dL",
        rango_min=Decimal("0"),
        rango_max=Decimal("115"),
        sistema_fisiologico="cardiovascular",
        factores_a_canonica={"mg/dL": Decimal("1"), "mmol/L": Decimal("38.67")},
    ),
    "colesterol_hdl": BiomarcadorLOINC(
        clave="colesterol_hdl",
        codigo_loinc="2085-9",
        nombre="Colesterol HDL",
        unidad_canonica="mg/dL",
        rango_min=Decimal("40"),
        rango_max=Decimal("100"),
        sistema_fisiologico="cardiovascular",
        factores_a_canonica={"mg/dL": Decimal("1"), "mmol/L": Decimal("38.67")},
    ),
    "trigliceridos": BiomarcadorLOINC(
        clave="trigliceridos",
        codigo_loinc="2571-8",
        nombre="Triglicéridos",
        unidad_canonica="mg/dL",
        rango_min=Decimal("30"),
        rango_max=Decimal("150"),
        sistema_fisiologico="cardiovascular",
        factores_a_canonica={"mg/dL": Decimal("1"), "mmol/L": Decimal("88.57")},
    ),
    "ferritina": BiomarcadorLOINC(
        clave="ferritina",
        codigo_loinc="2276-4",
        nombre="Ferritina sérica",
        unidad_canonica="ng/mL",
        rango_min=Decimal("30"),
        rango_max=Decimal("300"),
        sistema_fisiologico="hematologico",
        factores_a_canonica={"ng/mL": Decimal("1")},
    ),
    "hemoglobina": BiomarcadorLOINC(
        clave="hemoglobina",
        codigo_loinc="718-7",
        nombre="Hemoglobina en sangre total",
        unidad_canonica="g/dL",
        rango_min=Decimal("12.5"),
        rango_max=Decimal("17.0"),
        sistema_fisiologico="hematologico",
        factores_a_canonica={"g/dL": Decimal("1"), "mmol/L": Decimal("1.61135")},
    ),
    "vitamina_d": BiomarcadorLOINC(
        clave="vitamina_d",
        codigo_loinc="1989-3",
        nombre="25-Hidroxivitamina D",
        unidad_canonica="ng/mL",
        rango_min=Decimal("30"),
        rango_max=Decimal("100"),
        sistema_fisiologico="endocrino_oseo",
        factores_a_canonica={"ng/mL": Decimal("1"), "nmol/L": Decimal("0.40064")},
    ),
    "tsh": BiomarcadorLOINC(
        clave="tsh",
        codigo_loinc="3016-3",
        nombre="Tirotropina (TSH)",
        unidad_canonica="mUI/L",
        rango_min=Decimal("0.4"),
        rango_max=Decimal("4.2"),
        sistema_fisiologico="endocrino_tiroideo",
        factores_a_canonica={"mUI/L": Decimal("1"), "UI/L": Decimal("1000")},
    ),
    "creatinina": BiomarcadorLOINC(
        clave="creatinina",
        codigo_loinc="2160-0",
        nombre="Creatinina sérica",
        unidad_canonica="mg/dL",
        rango_min=Decimal("0.6"),
        rango_max=Decimal("1.2"),
        sistema_fisiologico="renal",
        factores_a_canonica={"mg/dL": Decimal("1"), "umol/L": Decimal("0.011312")},
    ),
    "alt_gpt": BiomarcadorLOINC(
        clave="alt_gpt",
        codigo_loinc="1742-6",
        nombre="Alanina aminotransferasa (ALT/GPT)",
        unidad_canonica="UI/L",
        rango_min=Decimal("5"),
        rango_max=Decimal("41"),
        sistema_fisiologico="hepatico",
        factores_a_canonica={"UI/L": Decimal("1")},
    ),
    "vitamina_b12": BiomarcadorLOINC(
        clave="vitamina_b12",
        codigo_loinc="2132-9",
        nombre="Vitamina B12 (Cobalamina)",
        unidad_canonica="pg/mL",
        rango_min=Decimal("200"),
        rango_max=Decimal("900"),
        sistema_fisiologico="hematologico",
        factores_a_canonica={"pg/mL": Decimal("1")},
    ),
}

ALIAS_BIOMARCADOR: dict[str, str] = {
    "glucosa": "glucosa_ayunas",
    "glucemia": "glucosa_ayunas",
    "ldl": "colesterol_ldl",
    "hdl": "colesterol_hdl",
    "vitamina_d_25_oh": "vitamina_d",
    "25_oh_vitamina_d": "vitamina_d",
    "gpt": "alt_gpt",
    "alt": "alt_gpt",
    "b12": "vitamina_b12",
}


def resolver_biomarcador(clave_o_alias: str) -> BiomarcadorLOINC | None:
    limpia = clave_o_alias.strip().lower().replace(" ", "_").replace("-", "_")
    canonica = ALIAS_BIOMARCADOR.get(limpia, limpia)
    return CATALOGO_LOINC.get(canonica)


def normalizar_medicion_ucum(
    clave_biomarcador: str,
    valor: Decimal | float | int | str,
    unidad: str,
) -> tuple[Decimal, str, BiomarcadorLOINC]:
    """Convert `valor` from `unidad` to the biomarker's canonical UCUM unit with `Decimal` precision."""
    bio = resolver_biomarcador(clave_biomarcador)
    if bio is None:
        raise ValueError(f"Biomarcador clínico no reconocido en catálogo LOINC: '{clave_biomarcador}'")
    dec = valor if isinstance(valor, Decimal) else Decimal(str(valor))
    unidad_limpia = unidad.strip()
    factor = bio.factores_a_canonica.get(unidad_limpia)
    if factor is None:
        permitidas = ", ".join(sorted(bio.factores_a_canonica))
        raise ValueError(
            f"Unidad '{unidad_limpia}' incompatible con {bio.nombre} ({bio.codigo_loinc}). "
            f"Unidades admitidas: {permitidas}"
        )
    convertido = (dec * factor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return convertido, bio.unidad_canonica, bio


__all__ = [
    "ALIAS_BIOMARCADOR",
    "CATALOGO_LOINC",
    "BiomarcadorLOINC",
    "normalizar_medicion_ucum",
    "resolver_biomarcador",
]
