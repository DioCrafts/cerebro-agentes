"""Dense Vector + Cross-Encoder Reranker Tool-RAG Catalog (``CatalogoSkills``).

Scales routing and tool selection to hundreds of declarative skills and dynamic MCP connector
tools without prompt bloat:

1. **Stage 1 (Hybrid Dense + Lexical Pre-Filtered Candidate Generation)**:
   Indexes each :class:`SkillDeclarativa` (and dynamic MCP tool via :meth:`registrar_herramienta_mcp`
   / :meth:`sincronizar_conectores_mcp`) with lock-free normalized embeddings from
   :func:`asistente.conocimiento.llm.embeddings.create_embeddings` fused via RRF with BM25 IDF
   and anchor phrases.
2. **Stage 2 (Cross-Encoder Reranking)**:
   Re-scores the Top-N Stage-1 candidates against the full user query using
   :func:`asistente.conocimiento.llm.reranker.create_reranker` to resolve semantic paraphrases
   (e.g. «me sangran las encías y estoy muy cansado tras ver mis análisis» -> ``salud``,
   «¿cuánto me clavan por kilovatio en punta?» -> ``luz``) and select only Top-K tools/specialists.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import math
import re
import threading
from typing import Any

from asistente.conocimiento.llm.embeddings import Embedder, create_embeddings
from asistente.conocimiento.llm.reranker import CrossEncoderReranker, create_reranker
from asistente.nucleo.cerebro.colaboracion.cifras import plano

_TOKEN_RE = re.compile(r"[a-z0-9ñ]{2,}")
_STOPWORDS = frozenset(
    "de del la el los las un una unos unas y e o u a al en por para con sin que mi mis tu tus su sus "
    "me te se nos como mas pero si no es son hacer quiero necesito puedes dime sobre".split()
)


def _tokenizar(texto: str) -> list[str]:
    limpio = plano(texto or "")
    return [t for t in _TOKEN_RE.findall(limpio) if t not in _STOPWORDS]


def _normalizar_l2(vec: Sequence[float]) -> tuple[float, ...]:
    norma = math.sqrt(sum(float(x) * float(x) for x in vec))
    if norma <= 1e-12:
        return tuple(0.0 for _ in vec)
    return tuple(float(x) / norma for x in vec)


def _coseno(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    return sum(x * y for x, y in zip(a, b))


@dataclass(frozen=True)
class SkillDeclarativa:
    """Declarative skill or MCP tool package describing an actionable capability or specialist sub-task."""

    id: str
    ambito: str
    nombre: str
    descripcion: str
    etiquetas: tuple[str, ...] = ()
    herramientas: tuple[str, ...] = ()
    frases_ancla: tuple[str, ...] = ()
    esquema_artefacto: str | None = None
    requiere_spawn_paralelo: bool = False
    es_conector_mcp: bool = False
    servidor_mcp: str | None = None
    esquema_entrada_mcp: Mapping[str, Any] | None = None

    def texto_indexable(self) -> str:
        partes = [
            f"[{self.ambito}] {self.nombre}: {self.descripcion}",
        ]
        if self.etiquetas:
            partes.append("Etiquetas: " + ", ".join(self.etiquetas))
        if self.frases_ancla:
            partes.append("Ejemplos: " + "; ".join(self.frases_ancla))
        if self.herramientas:
            partes.append("Herramientas: " + ", ".join(self.herramientas))
        if self.servidor_mcp:
            partes.append(f"Conector MCP: {self.servidor_mcp}")
        return " | ".join(partes)


@dataclass(frozen=True)
class SkillRecuperada:
    skill: SkillDeclarativa
    puntuacion: float
    terminos_coincidentes: tuple[str, ...]
    similitud_densa: float = 0.0
    puntuacion_reranker: float = 0.0


SKILLS_BASE: tuple[SkillDeclarativa, ...] = (
    SkillDeclarativa(
        id="salud.analitica_sanguinea",
        ambito="salud",
        nombre="Análisis longitudinal de biomarcadores clínicos",
        descripcion=(
            "Normaliza unidades UCUM (ng/mL, nmol/L, mg/dL, mmol/L), evalúa rangos LOINC, "
            "fatiga por anemia o déficit vitamínico, hemograma, perfil lipídico, hepático y tiroideo."
        ),
        etiquetas=(
            "salud",
            "sangre",
            "analitica",
            "biomarcadores",
            "loinc",
            "ucum",
            "vitamina",
            "ferritina",
            "hierro",
            "cansancio",
            "colesterol",
            "glucosa",
            "tsh",
        ),
        herramientas=("salud_registrar_analitica", "salud_analizar_biomarcadores"),
        frases_ancla=(
            "analisis de sangre",
            "historial clinico",
            "vitamina d",
            "ferritina baja",
            "hemograma",
            "tiroides",
            "resultados del laboratorio",
        ),
        esquema_artefacto="serie_biomarcadores",
    ),
    SkillDeclarativa(
        id="inmobiliario.busqueda_multicriterio",
        ambito="inmobiliario",
        nombre="Evaluación multicriterio de vivienda en compra o alquiler",
        descripcion=(
            "Puntúa anuncios (€/m², ITP/IVA, ratio de esfuerzo, minutos al trabajo, orientación, luz natural) "
            "y descarta bajos interiores."
        ),
        etiquetas=(
            "inmobiliario",
            "vivienda",
            "piso",
            "casa",
            "mudanza",
            "alquiler",
            "comprar",
            "idealista",
            "m2",
            "barrio",
            "exterior",
        ),
        herramientas=("inmobiliario_evaluar_inmueble", "inmobiliario_comparar_anuncios"),
        frases_ancla=(
            "buscar piso",
            "comparar anuncios",
            "bajos interiores",
            "alquilar o comprar",
            "precio por metro",
            "mudarme de casa",
        ),
        esquema_artefacto="ranking_inmuebles",
        requiere_spawn_paralelo=True,
    ),
    SkillDeclarativa(
        id="energia.optimizar_factura_luz",
        ambito="luz",
        nombre="Optimización de potencia y tarifa eléctrica horaria",
        descripcion=(
            "Simula curva horaria kWh, tramos punta/llano/valle (2.0TD), potencias P1/P2 en kW, "
            "excedentes solares y compara tarifas PVPC y mercado libre."
        ),
        etiquetas=(
            "luz",
            "electricidad",
            "factura",
            "kwh",
            "kilovatio",
            "kw",
            "potencia",
            "tarifa",
            "cups",
            "pvpc",
            "energia",
            "punta",
            "valle",
        ),
        herramientas=("luz_simular_factura", "luz_comparar_tarifas"),
        frases_ancla=(
            "factura de la luz",
            "bajar potencia",
            "cambiar de tarifa",
            "consumo horario",
            "precio kilovatio",
        ),
        esquema_artefacto="comparativa_tarifas_luz",
    ),
    SkillDeclarativa(
        id="fiscal.optimizacion_tributaria",
        ambito="fiscal",
        nombre="Liquidación y optimización fiscal verificada contra BOE",
        descripcion=(
            "Calcula IRPF, autónomos, deducciones autonómicas, patrimonio, ITP/AJD, "
            "ganancias patrimoniales y plusvalías."
        ),
        etiquetas=(
            "fiscal",
            "impuestos",
            "irpf",
            "renta",
            "hacienda",
            "autonomo",
            "deduccion",
            "iva",
            "patrimonio",
            "tributar",
        ),
        herramientas=("calcular_irpf", "optimizar_declaracion"),
        frases_ancla=(
            "declaracion de la renta",
            "exprimir impuestos",
            "deduccion autonomica",
            "cuota integra",
            "retencion nomina",
        ),
        esquema_artefacto="liquidacion_fiscal",
    ),
    SkillDeclarativa(
        id="hipoteca.amortizacion_subrogacion",
        ambito="hipoteca",
        nombre="Simulación de hipoteca, Euríbor y subrogación",
        descripcion=(
            "Calcula cuadro de amortización francés, ahorro por amortización anticipada "
            "(plazo vs cuota), novación, subrogación y comisiones máximas legales."
        ),
        etiquetas=("hipoteca", "euribor", "cuota", "amortizar", "subrogacion", "tin", "tae", "prestamo", "banco"),
        herramientas=("hipoteca_calcular_cuota", "hipoteca_amortizar"),
        frases_ancla=("amortizar hipoteca", "cambiar hipoteca", "revision euribor", "bajar letra del banco"),
        esquema_artefacto="escenario_hipotecario",
    ),
    SkillDeclarativa(
        id="comunicaciones.correo_y_agenda",
        ambito="correo",
        nombre="Gestión de correo electrónico, hilos y calendario",
        descripcion=(
            "Busca hilos en bandeja de entrada, extrae datos con cuarentena CaMeL, "
            "prepara borradores y agenda citas con confirmación."
        ),
        etiquetas=("correo", "email", "gmail", "bandeja", "responder", "borrador", "agenda", "calendario", "cita", "reunion"),
        herramientas=("correo.buscar_hilos", "correo.preparar_borrador", "correo.enviar_correo"),
        frases_ancla=("enviar correo", "responder email", "buscar en mi correo", "agendar cita"),
    ),
    SkillDeclarativa(
        id="sistema_operativo.ordenador_y_sandbox",
        ambito="ordenador_local",
        nombre="Automatización local confinada y cálculo en sandbox Python/SQL",
        descripcion=(
            "Inspecciona y organiza archivos autorizados con vista previa diff y ejecuta scripts "
            "cuantitativos aislados con DuckDB, Polars, SciPy y NumPy."
        ),
        etiquetas=(
            "ordenador",
            "archivos",
            "carpetas",
            "csv",
            "parquet",
            "duckdb",
            "script",
            "python",
            "sandbox",
            "ficheros",
            "descargas",
        ),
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


@dataclass(frozen=True)
class _SnapshotCatalogo:
    skills: dict[str, SkillDeclarativa]
    tokens_skill: dict[str, frozenset[str]]
    df: dict[str, int]
    vectores: dict[str, tuple[float, ...]]


class CatalogoSkills:
    """Lock-free read / copy-on-write write Tool-RAG catalog with Dense Embeddings + Cross-Encoder Reranking."""

    def __init__(
        self,
        skills: Iterable[SkillDeclarativa] = SKILLS_BASE,
        *,
        embedder: Embedder | None = None,
        reranker: CrossEncoderReranker | None = None,
        usar_reranker: bool = True,
    ) -> None:
        self._embedder = embedder or create_embeddings(backend="simhash")
        self._reranker = reranker or (create_reranker(backend="lexical_cross") if usar_reranker else None)
        self._usar_reranker = usar_reranker
        self._write_lock = threading.Lock()
        self._snapshot = _SnapshotCatalogo(skills={}, tokens_skill={}, df={}, vectores={})
        lista_inicial = list(skills)
        if lista_inicial:
            self.registrar_lote(lista_inicial)

    def registrar(self, skill: SkillDeclarativa) -> None:
        self.registrar_lote((skill,))

    def registrar_lote(self, skills: Sequence[SkillDeclarativa]) -> None:
        if not skills:
            return
        textos = [s.texto_indexable() for s in skills]
        vectores_crudos = self._embedder.embed_documents(textos)
        vectores_norm = [_normalizar_l2(v) for v in vectores_crudos]

        with self._write_lock:
            snap = self._snapshot
            nuevas_skills = dict(snap.skills)
            nuevos_tokens = dict(snap.tokens_skill)
            nuevo_df = dict(snap.df)
            nuevos_vectores = dict(snap.vectores)

            for skill, vec in zip(skills, vectores_norm):
                if skill.id in nuevas_skills:
                    for tok in nuevos_tokens.get(skill.id, ()):
                        nuevo_df[tok] = max(0, nuevo_df.get(tok, 1) - 1)
                nuevas_skills[skill.id] = skill
                bolsa = frozenset(_tokenizar(skill.texto_indexable()))
                nuevos_tokens[skill.id] = bolsa
                for tok in bolsa:
                    nuevo_df[tok] = nuevo_df.get(tok, 0) + 1
                nuevos_vectores[skill.id] = vec

            self._snapshot = _SnapshotCatalogo(
                skills=nuevas_skills,
                tokens_skill=nuevos_tokens,
                df=nuevo_df,
                vectores=nuevos_vectores,
            )

    def registrar_herramienta_mcp(
        self,
        *,
        servidor: str,
        nombre_herramienta: str,
        descripcion: str,
        esquema_entrada: Mapping[str, Any] | None = None,
        ambito: str = "conectores_mcp",
        etiquetas: Sequence[str] = (),
    ) -> SkillDeclarativa:
        """Index a dynamic external MCP tool into the dense + reranker Tool-RAG catalog."""
        servidor_limpio = re.sub(r"[^a-z0-9_.-]+", "_", servidor.strip().lower()).strip("_") or "mcp"
        nombre_limpio = nombre_herramienta.strip()
        props = tuple((esquema_entrada or {}).get("properties", {}).keys())
        skill = SkillDeclarativa(
            id=f"mcp.{servidor_limpio}.{nombre_limpio}",
            ambito=ambito,
            nombre=f"{servidor_limpio}:{nombre_limpio}",
            descripcion=descripcion.strip() or f"Herramienta MCP {nombre_limpio} en {servidor_limpio}",
            etiquetas=tuple(dict.fromkeys(("mcp", servidor_limpio, *etiquetas, *(str(p) for p in props)))),
            herramientas=(f"{servidor_limpio}.{nombre_limpio}",),
            es_conector_mcp=True,
            servidor_mcp=servidor_limpio,
            esquema_entrada_mcp=dict(esquema_entrada) if esquema_entrada is not None else None,
        )
        self.registrar(skill)
        return skill

    def sincronizar_conectores_mcp(self, herramientas_mcp: Sequence[Mapping[str, Any]]) -> int:
        """Batch-index MCP tool descriptors ``{"servidor", "nombre", "descripcion", "inputSchema"}``."""
        nuevas: list[SkillDeclarativa] = []
        for item in herramientas_mcp:
            servidor = str(item.get("servidor") or item.get("server") or "mcp").strip()
            nombre = str(item.get("nombre") or item.get("name") or "").strip()
            if not nombre:
                continue
            desc = str(item.get("descripcion") or item.get("description") or "").strip()
            schema = item.get("inputSchema") or item.get("input_schema")
            props = tuple(schema.get("properties", {}).keys()) if isinstance(schema, dict) else ()
            servidor_limpio = re.sub(r"[^a-z0-9_.-]+", "_", servidor.lower()).strip("_") or "mcp"
            nuevas.append(
                SkillDeclarativa(
                    id=f"mcp.{servidor_limpio}.{nombre}",
                    ambito=str(item.get("ambito") or "conectores_mcp"),
                    nombre=f"{servidor_limpio}:{nombre}",
                    descripcion=desc or f"Herramienta MCP {nombre}",
                    etiquetas=tuple(dict.fromkeys(("mcp", servidor_limpio, *(str(p) for p in props)))),
                    herramientas=(f"{servidor_limpio}.{nombre}",),
                    es_conector_mcp=True,
                    servidor_mcp=servidor_limpio,
                    esquema_entrada_mcp=dict(schema) if isinstance(schema, dict) else None,
                )
            )
        self.registrar_lote(nuevas)
        return len(nuevas)

    @property
    def total(self) -> int:
        return len(self._snapshot.skills)

    def todas(self) -> list[SkillDeclarativa]:
        return list(self._snapshot.skills.values())

    def recuperar_top_k(
        self,
        consulta: str,
        *,
        top_k: int = 5,
        ambitos_activos: set[str] | None = None,
        incluir_mcp: bool = True,
        solo_mcp: bool = False,
    ) -> list[SkillRecuperada]:
        """2-Stage Tool-RAG: Hybrid (Dense Vector + BM25/Anchor RRF) -> Cross-Encoder Reranking."""
        consulta_limpia = (consulta or "").strip()
        consulta_plana = plano(consulta_limpia)
        tokens_q = _tokenizar(consulta_limpia)
        if not tokens_q and not consulta_plana:
            return []

        snap = self._snapshot
        if not snap.skills:
            return []

        candidatas_ids: list[str] = []
        for skill_id, skill in snap.skills.items():
            if solo_mcp and not skill.es_conector_mcp:
                continue
            if not incluir_mcp and skill.es_conector_mcp:
                continue
            if ambitos_activos is not None and not skill.es_conector_mcp and skill.ambito not in ambitos_activos:
                continue
            candidatas_ids.append(skill_id)

        if not candidatas_ids:
            return []

        # 1a. Dense vector similarity
        vec_q = _normalizar_l2(self._embedder.embed_query(consulta_limpia))
        sim_densa: dict[str, float] = {
            sid: max(0.0, _coseno(vec_q, snap.vectores.get(sid, ())))
            for sid in candidatas_ids
        }
        orden_denso = sorted(candidatas_ids, key=lambda sid: (-sim_densa[sid], sid))
        rango_denso = {sid: idx + 1 for idx, sid in enumerate(orden_denso)}

        # 1b. Lexical BM25 IDF + anchor phrase score
        n_docs = max(1, len(snap.skills))
        score_lexico: dict[str, float] = {}
        terminos_por_skill: dict[str, tuple[str, ...]] = {}

        for sid in candidatas_ids:
            skill = snap.skills[sid]
            bolsa = snap.tokens_skill[sid]
            coincidentes: list[str] = []
            sc = 0.0
            for tok in dict.fromkeys(tokens_q):
                exacto = tok in bolsa
                prefijo = not exacto and len(tok) >= 4 and any(
                    b.startswith(tok[:5]) or tok.startswith(b[:5]) for b in bolsa if len(b) >= 4
                )
                if exacto or prefijo:
                    df = snap.df.get(tok, 1)
                    idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5)) + 1.0
                    peso = 1.0 if exacto else 0.65
                    if tok in {plano(e) for e in skill.etiquetas}:
                        peso += 0.6
                    sc += idf * peso
                    coincidentes.append(tok)
            for frase in skill.frases_ancla:
                if plano(frase) in consulta_plana:
                    sc += 3.5
                    coincidentes.append(frase)
            if plano(skill.ambito) in tokens_q:
                sc += 2.0
            score_lexico[sid] = sc
            terminos_por_skill[sid] = tuple(dict.fromkeys(coincidentes))

        orden_lexico = sorted(candidatas_ids, key=lambda sid: (-score_lexico[sid], sid))
        rango_lexico = {sid: idx + 1 for idx, sid in enumerate(orden_lexico)}

        # Stage-1 Reciprocal Rank Fusion + signal gate
        rrf_k = 20.0
        candidatos_etapa1: list[tuple[float, str]] = []
        for sid in candidatas_ids:
            tiene_lexico = score_lexico[sid] > 0.0
            tiene_denso = sim_densa[sid] >= 0.14
            if not (tiene_lexico or tiene_denso):
                continue
            rrf = (1.0 / (rrf_k + rango_denso[sid])) + (
                (1.25 / (rrf_k + rango_lexico[sid])) if tiene_lexico else 0.0
            )
            fused = rrf * 10.0 + score_lexico[sid] * 0.35 + sim_densa[sid] * 2.5
            candidatos_etapa1.append((fused, sid))

        if not candidatos_etapa1:
            return []

        candidatos_etapa1.sort(key=lambda par: (-par[0], par[1]))
        top_n = max(top_k * 4, 16)
        preseleccion = candidatos_etapa1[:top_n]

        # Stage 2: Cross-Encoder Reranking
        scores_rerank: dict[str, float] = {}
        if self._usar_reranker and self._reranker is not None and len(preseleccion) > 1:
            reordenados = self._reranker.rerank(
                consulta_limpia,
                preseleccion,
                texto_de=lambda par: snap.skills[par[1]].texto_indexable(),
                top_k=len(preseleccion),
            )
            for (_f, sid), score_rr in reordenados:
                scores_rerank[sid] = float(score_rr)

        resultados: list[SkillRecuperada] = []
        for fused_base, sid in preseleccion:
            rr = scores_rerank.get(sid, 0.0)
            puntuacion_final = fused_base * 0.55 + rr * 4.5 if scores_rerank else fused_base
            resultados.append(
                SkillRecuperada(
                    skill=snap.skills[sid],
                    puntuacion=round(puntuacion_final, 4),
                    terminos_coincidentes=terminos_por_skill[sid],
                    similitud_densa=round(sim_densa[sid], 4),
                    puntuacion_reranker=round(rr, 4),
                )
            )

        resultados.sort(key=lambda r: (-r.puntuacion, r.skill.id))
        return resultados[: max(1, top_k)]

    def recuperar_herramientas_mcp(
        self,
        consulta: str,
        *,
        top_k: int = 6,
    ) -> list[SkillDeclarativa]:
        """Retrieve only the Top-K relevant dynamic MCP tools for ``consulta`` (zero prompt bloat)."""
        return [
            r.skill
            for r in self.recuperar_top_k(
                consulta,
                top_k=top_k,
                incluir_mcp=True,
                solo_mcp=True,
            )
        ]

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

        # Dynamically index any ad-hoc specialist cards not yet in the catalog so dense Tool-RAG sees them too.
        snap = self._snapshot
        conocidos_ambitos = {s.ambito for s in snap.skills.values()}
        nuevas_fichas: list[SkillDeclarativa] = []
        for ficha in fichas:
            clave = str(getattr(ficha, "clave", ""))
            if clave and clave not in conocidos_ambitos:
                nuevas_fichas.append(
                    SkillDeclarativa(
                        id=f"dinamico.{clave}",
                        ambito=clave,
                        nombre=str(getattr(ficha, "nombre", clave)),
                        descripcion=str(getattr(ficha, "descripcion", "")),
                        etiquetas=(clave,),
                    )
                )
        if nuevas_fichas:
            self.registrar_lote(nuevas_fichas)

        top_skills = self.recuperar_top_k(
            consulta,
            top_k=max_especialistas * 2,
            ambitos_activos=activos,
            incluir_mcp=False,
        )
        score_por_ambito: dict[str, float] = {}
        for rank_idx, rec in enumerate(top_skills):
            prev = score_por_ambito.get(rec.skill.ambito, 0.0)
            score_por_ambito[rec.skill.ambito] = max(prev, 60.0 - rank_idx * 2.5 + rec.puntuacion)

        tokens_q = set(_tokenizar(consulta))
        puntuados: list[tuple[float, int, Any]] = []
        for idx, ficha in enumerate(fichas):
            clave = str(getattr(ficha, "clave", ""))
            base = 100.0 if clave in fijos else 0.0
            base += score_por_ambito.get(clave, 0.0)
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
