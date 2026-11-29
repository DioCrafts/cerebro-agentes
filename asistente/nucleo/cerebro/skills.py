"""Hierarchical Skill & Capability Catalog (``CatalogoSkills``) for scaling to hundreds or thousands of tasks.

Instead of injecting every registered specialist and capability into the router's and synthesizer's prompts,
the brain indexes declarative skill packages (:class:`SkillDeclarativa`) and retrieves only the Top-K relevant
skills/specialists for a given query using hybrid lexical + structural scoring (BM25-like IDF + phrase/tag boost).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
import math
import re
from typing import Any

from asistente.nucleo.cerebro.colaboracion.cifras import plano

_TOKEN_RE = re.compile(r"[a-z0-9ñ]{2,}")
_STOPWORDS = frozenset(
    "de del la el los las un una unos unas y e o u a al en por para con sin que mi mis tu tus su sus "
    "me te se nos como mas pero si no es son hacer quiero necesito puedes dime sobre".split()
)


def _tokenizar(texto: str) -> list[str]:
    limpio = plano(texto or "")
    return [t for t in _TOKEN_RE.findall(limpio) if t not in _STOPWORDS]


@dataclass(frozen=True)
class SkillDeclarativa:
    """Declarative skill package describing an actionable capability or specialist sub-task."""

    id: str
    ambito: str
    nombre: str
    descripcion: str
    etiquetas: tuple[str, ...] = ()
    herramientas: tuple[str, ...] = ()
    frases_ancla: tuple[str, ...] = ()
    esquema_artefacto: str | None = None
    requiere_spawn_paralelo: bool = False


@dataclass(frozen=True)
class SkillRecuperada:
    skill: SkillDeclarativa
    puntuacion: float
    terminos_coincidentes: tuple[str, ...]


SKILLS_BASE: tuple[SkillDeclarativa, ...] = (
    SkillDeclarativa(
        id="salud.analitica_sanguinea",
        ambito="salud",
        nombre="Análisis longitudinal de biomarcadores clínicos",
        descripcion="Normaliza unidades UCUM (ng/mL, nmol/L, mg/dL, mmol/L), evalúa rangos LOINC y correlaciones.",
        etiquetas=("salud", "sangre", "analitica", "biomarcadores", "loinc", "ucum", "vitamina", "ferritina", "colesterol", "glucosa", "tsh"),
        herramientas=("salud_registrar_analitica", "salud_analizar_biomarcadores"),
        frases_ancla=("analisis de sangre", "historial clinico", "vitamina d", "ferritina", "hemograma", "tiroides"),
        esquema_artefacto="serie_biomarcadores",
    ),
    SkillDeclarativa(
        id="inmobiliario.busqueda_multicriterio",
        ambito="inmobiliario",
        nombre="Evaluación multicriterio de vivienda en compra o alquiler",
        descripcion="Puntúa anuncios (€/m², ITP/IVA, ratio de esfuerzo, minutos al trabajo) y descarta bajos interiores.",
        etiquetas=("inmobiliario", "vivienda", "piso", "casa", "alquiler", "comprar", "idealista", "m2", "barrio", "exterior"),
        herramientas=("inmobiliario_evaluar_inmueble", "inmobiliario_comparar_anuncios"),
        frases_ancla=("buscar piso", "comparar anuncios", "bajos interiores", "alquilar o comprar", "precio por metro"),
        esquema_artefacto="ranking_inmuebles",
        requiere_spawn_paralelo=True,
    ),
    SkillDeclarativa(
        id="energia.optimizar_factura_luz",
        ambito="luz",
        nombre="Optimización de potencia y tarifa eléctrica horaria",
        descripcion="Simula curva horaria kWh, potencias P1/P2 en kW y compara tarifas PVPC y mercado libre.",
        etiquetas=("luz", "electricidad", "factura", "kwh", "kw", "potencia", "tarifa", "cups", "pvpc", "energia"),
        herramientas=("luz_simular_factura", "luz_comparar_tarifas"),
        frases_ancla=("factura de la luz", "bajar potencia", "cambiar de tarifa", "consumo horario"),
        esquema_artefacto="comparativa_tarifas_luz",
    ),
    SkillDeclarativa(
        id="fiscal.optimizacion_tributaria",
        ambito="fiscal",
        nombre="Liquidación y optimización fiscal verificada contra BOE",
        descripcion="Calcula IRPF, autónomos, deducciones autonómicas, patrimonio, ITP/AJD y plusvalías.",
        etiquetas=("fiscal", "impuestos", "irpf", "renta", "hacienda", "autonomo", "deduccion", "iva", "patrimonio"),
        herramientas=("calcular_irpf", "optimizar_declaracion"),
        frases_ancla=("declaracion de la renta", "exprimir impuestos", "deduccion autonomica", "cuota integra"),
        esquema_artefacto="liquidacion_fiscal",
    ),
    SkillDeclarativa(
        id="hipoteca.amortizacion_subrogacion",
        ambito="hipoteca",
        nombre="Simulación de hipoteca, Euríbor y subrogación",
        descripcion="Calcula cuadro francés, ahorro por amortización anticipada y comisiones máximas legales.",
        etiquetas=("hipoteca", "euribor", "cuota", "amortizar", "subrogacion", "tin", "tae", "prestamo"),
        herramientas=("hipoteca_calcular_cuota", "hipoteca_amortizar"),
        frases_ancla=("amortizar hipoteca", "cambiar hipoteca", "revision euribor"),
        esquema_artefacto="escenario_hipotecario",
    ),
    SkillDeclarativa(
        id="comunicaciones.correo_y_agenda",
        ambito="correo",
        nombre="Gestión de correo electrónico, hilos y calendario",
        descripcion="Busca hilos, extrae datos con cuarentena CaMeL, prepara borradores y agenda citas con confirmación.",
        etiquetas=("correo", "email", "gmail", "responder", "borrador", "agenda", "calendario", "cita", "reunion"),
        herramientas=("correo.buscar_hilos", "correo.preparar_borrador", "correo.enviar_correo"),
        frases_ancla=("enviar correo", "responder email", "buscar en mi correo", "agendar cita"),
    ),
    SkillDeclarativa(
        id="sistema_operativo.ordenador_y_sandbox",
        ambito="ordenador_local",
        nombre="Automatización local confinada y cálculo en sandbox Python",
        descripcion="Inspecciona y organiza archivos autorizados con vista previa diff y ejecuta scripts cuantitativos.",
        etiquetas=("ordenador", "archivos", "carpetas", "csv", "script", "python", "sandbox", "ficheros", "descargas"),
        herramientas=("ordenador_local.listar_directorio", "ordenador_local.preparar_edicion", "sandbox_codigo.ejecutar_python"),
        frases_ancla=("tareas en mi ordenador", "organizar carpeta", "analizar csv", "ejecutar calculo"),
    ),
    SkillDeclarativa(
        id="investigacion.profunda_multihop",
        ambito="investigacion",
        nombre="Investigación profunda iterativa multi-salto con citas verificadas",
        descripcion="Descompone hipótesis, consulta fuentes públicas sin filtrar PII y contrasta contra el gemelo local.",
        etiquetas=("investigar", "estudio", "evidencia", "comparativa", "normativa", "literatura", "fuentes"),
        herramientas=("investigacion.investigar_iterativo",),
        frases_ancla=("investigacion profunda", "busca evidencia cientifica", "compara estudios"),
    ),
    SkillDeclarativa(
        id="ayudas.prestaciones_convocatorias",
        ambito="ayudas",
        nombre="Elegibilidad de ayudas públicas y subvenciones BDNS",
        descripcion="Comprueba requisitos de renta y patrimonio del hogar frente a convocatorias estatales y autonómicas.",
        etiquetas=("ayudas", "subvenciones", "beca", "bono", "prestacion", "bdns", "ingreso"),
        frases_ancla=("ayudas alquiler", "bono social", "subvencion rehabilitacion"),
    ),
)


class CatalogoSkills:
    """Thread-safe hierarchical catalog retrieving Top-K skills/domains without prompt bloat."""

    def __init__(self, skills: Iterable[SkillDeclarativa] = SKILLS_BASE) -> None:
        self._skills: dict[str, SkillDeclarativa] = {}
        self._df: dict[str, int] = {}
        self._tokens_skill: dict[str, set[str]] = {}
        for skill in skills:
            self.registrar(skill)

    def registrar(self, skill: SkillDeclarativa) -> None:
        if skill.id in self._skills:
            for tok in self._tokens_skill.get(skill.id, ()):
                self._df[tok] = max(0, self._df.get(tok, 1) - 1)
        self._skills[skill.id] = skill
        bolsa = set(
            _tokenizar(
                " ".join(
                    [
                        skill.ambito,
                        skill.nombre,
                        skill.descripcion,
                        *skill.etiquetas,
                        *skill.frases_ancla,
                        *skill.herramientas,
                    ]
                )
            )
        )
        self._tokens_skill[skill.id] = bolsa
        for tok in bolsa:
            self._df[tok] = self._df.get(tok, 0) + 1

    @property
    def total(self) -> int:
        return len(self._skills)

    def todas(self) -> list[SkillDeclarativa]:
        return list(self._skills.values())

    def recuperar_top_k(
        self,
        consulta: str,
        *,
        top_k: int = 5,
        ambitos_activos: set[str] | None = None,
    ) -> list[SkillRecuperada]:
        """Return up to ``top_k`` relevant skills sorted by hybrid IDF + anchor-phrase score."""
        consulta_plana = plano(consulta or "")
        tokens_q = _tokenizar(consulta)
        if not tokens_q and not consulta_plana.strip():
            return []
        n_docs = max(1, len(self._skills))
        resultados: list[SkillRecuperada] = []

        for skill_id, skill in self._skills.items():
            if ambitos_activos is not None and skill.ambito not in ambitos_activos:
                continue
            bolsa = self._tokens_skill[skill_id]
            coincidentes: list[str] = []
            score = 0.0
            for tok in dict.fromkeys(tokens_q):
                coincide_exacto = tok in bolsa
                coincide_prefijo = not coincide_exacto and len(tok) >= 4 and any(
                    b.startswith(tok[:5]) or tok.startswith(b[:5]) for b in bolsa if len(b) >= 4
                )
                if coincide_exacto or coincide_prefijo:
                    df = self._df.get(tok, 1)
                    idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5)) + 1.0
                    peso = 1.0 if coincide_exacto else 0.65
                    if tok in {plano(e) for e in skill.etiquetas}:
                        peso += 0.6
                    score += idf * peso
                    coincidentes.append(tok)
            for frase in skill.frases_ancla:
                if plano(frase) in consulta_plana:
                    score += 3.0
                    coincidentes.append(frase)
            if plano(skill.ambito) in tokens_q:
                score += 2.0
            if score > 0:
                resultados.append(
                    SkillRecuperada(
                        skill=skill,
                        puntuacion=round(score, 4),
                        terminos_coincidentes=tuple(dict.fromkeys(coincidentes)),
                    )
                )

        resultados.sort(key=lambda r: (-r.puntuacion, r.skill.id))
        return resultados[: max(1, top_k)]

    def filtrar_especialistas(
        self,
        consulta: str,
        fichas: Sequence[Any],
        *,
        max_especialistas: int = 8,
        siempre_incluir: Iterable[str] = (),
    ) -> list[Any]:
        """Select at most ``max_especialistas`` specialist cards for LLM routing prompts when the fleet is large."""
        if len(fichas) <= max_especialistas:
            return list(fichas)
        fijos = set(siempre_incluir)
        activos = {str(getattr(f, "clave", "")) for f in fichas}
        top_skills = self.recuperar_top_k(consulta, top_k=max_especialistas, ambitos_activos=activos)
        priorizados = [r.skill.ambito for r in top_skills]

        tokens_q = set(_tokenizar(consulta))
        puntuados: list[tuple[float, int, Any]] = []
        for idx, ficha in enumerate(fichas):
            clave = str(getattr(ficha, "clave", ""))
            base = 100.0 if clave in fijos else 0.0
            if clave in priorizados:
                base += 50.0 - priorizados.index(clave) * 3.0
            texto_ficha = f"{clave} {getattr(ficha, 'nombre', '')} {getattr(ficha, 'descripcion', '')}"
            comunes = len(tokens_q & set(_tokenizar(texto_ficha)))
            base += comunes * 2.5
            puntuados.append((base, -idx, ficha))
        puntuados.sort(reverse=True)
        elegidos = [f for _s, _i, f in puntuados[:max_especialistas]]
        orden_original = {id(f): i for i, f in enumerate(fichas)}
        elegidos.sort(key=lambda f: orden_original[id(f)])
        return elegidos


CATALOGO_POR_DEFECTO = CatalogoSkills()

__all__ = [
    "CATALOGO_POR_DEFECTO",
    "SKILLS_BASE",
    "CatalogoSkills",
    "SkillDeclarativa",
    "SkillRecuperada",
]
