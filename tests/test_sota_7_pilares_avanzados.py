"""Comprehensive SOTA verification suite for all 7 architectural upgrades and zero-legacy invariants."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from decimal import Decimal
import json
from pathlib import Path
import re
import tempfile
from typing import Any
import unittest

from tests._pydantic_shim import instalar_si_falta

instalar_si_falta()

from asistente.capacidades.documentos.lectura import (
    CeldaLayout,
    leer as leer_documento_multimodal,
    normalizar_pasaje,
    reconstruir_layout_geometrico,
    reconstruir_tablas_texto_alineado,
)
from asistente.capacidades.navegador.agente import ESQUEMA_DECISION, SYSTEM as SYSTEM_NAVEGADOR
from asistente.capacidades.navegador.commit_gate import clasificar_accion_transaccional
from asistente.capacidades.navegador.som import capturar_set_of_marks
from asistente.capacidades.sandbox_codigo import construir_comando_bwrap, ejecutar_python_aislado
from asistente.conocimiento.arbol_documental import ArbolDocumental
from asistente.conocimiento.indice.almacen import Fragmento, IndiceLance
from asistente.conocimiento.indice.buscador import LanceCorpusSearcher
from asistente.conocimiento.llm.embeddings import (
    SimHashProjectionEmbeddings,
    create_embeddings,
)
from asistente.conocimiento.llm.reranker import (
    CrossInteractionReranker,
    create_reranker,
)
from asistente.nucleo.agent import enrutado
from asistente.nucleo.agent.providers.base import ToolSpec
from asistente.nucleo.agent.providers.gemini_provider import (
    GestorCacheContextoGemini,
    limpiar_esquema_gemini,
    resolver_thinking_level,
    validar_modelo_gemini,
)
from asistente.nucleo.agent.search import SearchFilters
from asistente.nucleo.cerebro.skills import CatalogoSkills
from asistente.nucleo.consejo.miembros import (
    FAMILIAS_CONOCIDAS,
    ROLES_POR_DEFECTO,
    asignar_asientos,
    familias_configuradas,
)
from asistente.nucleo.evaluacion.optimizador_dspy import (
    EjemploCalibracion,
    OptimizadorPromptsMIPROv2,
)
from asistente.nucleo.evaluacion.variantes import texto_prompt
from asistente.nucleo.gemelo import (
    AlmacenGemelo,
    ConflictoVersionGemeloError,
    EntidadGemelo,
    GemeloDigital,
)
from asistente.nucleo.memoria.grafo_bitemporal import GrafoMemoriaBitemporal
from asistente.nucleo.recuerdos.servicio import ServicioMemoria


class TestSota7PilaresAvanzados(unittest.TestCase):
    """End-to-end verification of the 7 SOTA upgrades and complete removal of legacy infrastructure."""

    def test_pilar_1_parsing_multimodal_layout_tablas_y_arbol_documental(self) -> None:
        # 1. flake.nix must have removed tesseract and added onnxruntime + bubblewrap
        flake_txt = Path("flake.nix").read_text(encoding="utf-8")
        self.assertNotIn("tesseract", flake_txt.lower())
        self.assertIn("onnxruntime", flake_txt)
        self.assertIn("bubblewrap", flake_txt)

        # 2. Geometric bounding-box reconstructor preserves multi-column clinical tables + UCUM units
        celdas = [
            CeldaLayout(1, 40, 20, 180, 34, "ANALÍTICA HEMATOLÓGICA — LABORATORIO CENTRAL"),
            CeldaLayout(1, 40, 60, 120, 72, "Biomarcador"),
            CeldaLayout(1, 180, 60, 240, 72, "Resultado"),
            CeldaLayout(1, 290, 60, 340, 72, "Unidad"),
            CeldaLayout(1, 400, 60, 500, 72, "Rango Ref."),
            CeldaLayout(1, 40, 82, 120, 94, "Ferritina"),
            CeldaLayout(1, 180, 82, 240, 94, "16,8"),
            CeldaLayout(1, 290, 82, 340, 94, "ng/mL"),
            CeldaLayout(1, 400, 82, 500, 94, "30 - 300"),
            CeldaLayout(1, 40, 104, 120, 116, "Glucosa basal"),
            CeldaLayout(1, 180, 104, 240, 116, "5,3"),
            CeldaLayout(1, 290, 104, 340, 116, "mmol/L"),
            CeldaLayout(1, 400, 104, 500, 116, "3,9 - 5,6"),
        ]
        doc_geo = reconstruir_layout_geometrico(celdas, paginas=1)
        self.assertEqual(doc_geo.motor, "geometrico_bbox")
        self.assertEqual(len(doc_geo.tablas), 1)
        self.assertIn("| Ferritina | 16,8 | ng/mL | 30 - 300 |", doc_geo.markdown)
        self.assertIn("| Glucosa basal | 5,3 | mmol/L | 3,9 - 5,6 |", doc_geo.markdown)

        # Grounded passage matcher handles Markdown table pipes seamlessly
        self.assertIn(
            normalizar_pasaje("Ferritina 16,8 ng/mL"),
            normalizar_pasaje(doc_geo.markdown),
        )

        # Feeds cleanly into ArbolDocumental preserving table structure
        arbol = ArbolDocumental.desde_texto(
            "SECCIÓN 1: BIOQUÍMICA Y HIERRO\n" + doc_geo.markdown,
            documento_id="lab_2026",
            titulo="Analítica 2026",
        )
        secciones = arbol.localizar_secciones("ferritina ng/mL")
        self.assertTrue(secciones)
        self.assertIn("| Ferritina | 16,8 | ng/mL | 30 - 300 |", secciones[0].contenido)

        # 3. Single-pass VLM layout + bounding-box extraction on image/scan (exact 1 call, never 2x blind PDF)
        png_1x1 = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
            b"\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        llamadas_vlm: list[dict[str, Any]] = []

        class _ProvVLMUnicoPaso:
            def complete_json(self, **kwargs: Any) -> dict[str, Any]:
                llamadas_vlm.append(kwargs)
                return {
                    "cups": "ES0021000000000001AB",
                    "potencia_p1_kw": 4.6,
                    "markdown_tabular": "| Tramo | Potencia | Precio |\n| --- | --- | --- |\n| P1 Punta | 4,6 kW | 0,118 EUR/kWh |",
                    "bloques_bbox": [
                        {"pagina": 1, "bbox": [120, 80, 165, 520], "texto": "P1 Punta | 4,6 kW | 0,118 EUR/kWh"}
                    ],
                }

        salida_vlm = leer_documento_multimodal(
            _ProvVLMUnicoPaso(),
            filename="factura_20td.png",
            data=png_1x1,
            instrucciones="Extrae datos de factura.",
            esquema={"type": "object", "properties": {"cups": {"type": "string"}}},
            nombre_esquema="factura_txt",
            instrucciones_imagen="Extrae datos visuales de factura 2.0TD.",
            esquema_imagen={
                "type": "object",
                "properties": {"cups": {"type": "string"}, "potencia_p1_kw": {"type": "number"}},
                "required": ["cups", "potencia_p1_kw"],
            },
            nombre_esquema_imagen="factura_img",
            que_localizar="el CUPS y la tabla de potencias 2.0TD",
        )
        self.assertEqual(len(llamadas_vlm), 1)  # Single pass!
        self.assertEqual(salida_vlm["motor_layout"], "vlm_bbox")
        self.assertIn("| P1 Punta | 4,6 kW | 0,118 EUR/kWh |", salida_vlm["texto"])
        self.assertEqual(len(salida_vlm["bloques_bbox"]), 1)

        # Plain aligned text table reconstruction also preserves 2.0TD columns
        doc_txt = reconstruir_tablas_texto_alineado("Tramo    Energía kWh    Importe EUR\nPunta    120,5          18,08\nValle    210,0          16,80")
        self.assertEqual(len(doc_txt.tablas), 1)
        self.assertIn("| Valle | 210,0 | 16,80 |", doc_txt.markdown)

    def test_pilar_2_lancedb_prefilter_reranker_etapa2_y_embeddings_sin_lock(self) -> None:
        embedder = SimHashProjectionEmbeddings(dimension=256)
        reranker = CrossInteractionReranker()

        # Verify concurrent lock-free embedding across 16 worker threads
        consultas = [f"Deducción autonómica alquiler vivienda joven {i}" for i in range(32)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            vectores_paralelos = list(pool.map(embedder.embed_query, consultas))
        self.assertEqual(len(vectores_paralelos), 32)
        self.assertTrue(all(len(v) == 256 for v in vectores_paralelos))

        with tempfile.TemporaryDirectory() as tmp:
            ruta_db = Path(tmp) / "corpus_lance.sqlite"
            ruta_lance = Path(tmp) / "lancedb_dir"
            indice = IndiceLance(ruta_db, ruta_lance=ruta_lance)
            try:
                fragmentos = [
                    Fragmento(
                        chunk_id="lirpf_art68",
                        texto=(
                            "Ley 35/2006 IRPF artículo 68: deducción por inversión en vivienda habitual "
                            "régimen transitorio con base máxima de 9.040 euros anuales."
                        ),
                        metadatos={
                            "norma": "Ley 35/2006",
                            "norma_id": "BOE-A-2006-20764",
                            "bloque_id": "a68",
                            "source_authority": "NORMATIVA",
                            "vigente_desde": "2013-01-01",
                        },
                        fuente="BOE-A-2006-20764",
                    ),
                    Fragmento(
                        chunk_id="lau_art11",
                        texto=(
                            "Ley 29/1994 LAU artículo 11: desistimiento del contrato de arrendamiento de vivienda "
                            "transcurridos al menos seis meses con preaviso de treinta días."
                        ),
                        metadatos={
                            "norma": "Ley 29/1994",
                            "norma_id": "BOE-A-1994-26003",
                            "bloque_id": "a11",
                            "source_authority": "NORMATIVA",
                            "vigente_desde": "2019-03-06",
                        },
                        fuente="BOE-A-1994-26003",
                    ),
                    Fragmento(
                        chunk_id="dgt_v0123",
                        texto=(
                            "Consulta vinculante DGT V0123-25 sobre deducción autonómica de alquiler y fianza "
                            "depositada en organismo autonómico."
                        ),
                        metadatos={
                            "norma": "DGT",
                            "norma_id": "DGT-V0123-25",
                            "bloque_id": "c1",
                            "source_authority": "DGT",
                            "vigente_desde": "2025-02-01",
                        },
                        fuente="DGT-V0123-25",
                    ),
                ]
                vecs = embedder.embed_documents([f.texto for f in fragmentos])
                indice.anadir(fragmentos, vecs)

                buscador = LanceCorpusSearcher(
                    indice,
                    embedder,
                    hibrido=True,
                    reranker=reranker,
                    usar_reranker=True,
                    reranker_top_n=40,
                )

                # Pre-filtered search restricts strictly to doctrina_administrativa BEFORE vector/rerank output
                filtrados = buscador.search(
                    "deducción alquiler fianza depositada",
                    k=3,
                    filters=SearchFilters(source_type="doctrina_administrativa"),
                )
                self.assertEqual([f.id for f in filtrados], ["dgt_v0123"])
                self.assertIn("rerank_score", filtrados[0].metadatos)

                # Stage-2 Cross-Encoder promotes exact statutory identifier (`artículo 68`, `9.040`) to Top-1
                top_irpf = buscador.search(
                    "artículo 68 Ley 35/2006 deducción vivienda habitual 9.040 euros",
                    k=2,
                    filters=SearchFilters(),
                )
                self.assertEqual(top_irpf[0].id, "lirpf_art68")
                self.assertIn("rerank_score", top_irpf[0].metadatos)
            finally:
                indice.cerrar()

    def test_pilar_3_vision_set_of_marks_navegador_y_commit_gate(self) -> None:
        png_bytes = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x02\x00\x00\x00\x02"
            b"\x08\x02\x00\x00\x00\xfd\xd4\x9as\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
            b"\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        llamadas_js: list[str] = []

        class _PaginaMockSoM:
            def evaluate(self, script: str, arg: Any = None) -> Any:
                llamadas_js.append(script)
                if "__cerebro_som_overlay__" in script and arg is not None:
                    return [
                        {
                            "marca": 1,
                            "tag": "img",
                            "rol": "img",
                            "etiqueta": "Plano planta 3ª orientación sur",
                            "bbox": [40, 90, 420, 310],
                            "shadow_dom": False,
                        },
                        {
                            "marca": 2,
                            "tag": "button",
                            "rol": "button",
                            "etiqueta": "Contratar y pagar reserva",
                            "bbox": [520, 360, 180, 44],
                            "shadow_dom": True,
                        },
                    ]
                return None

            def screenshot(self, **_kwargs: Any) -> bytes:
                return png_bytes

        som = capturar_set_of_marks(_PaginaMockSoM(), paso=1)
        self.assertIsNotNone(som.adjunto_png)
        assert som.adjunto_png is not None
        self.assertEqual(som.adjunto_png.media_type, "image/png")
        self.assertEqual(len(som.marcas), 2)
        self.assertIn("[#1] img", som.leyenda)
        self.assertIn("shadow-dom", som.leyenda)
        # Overlay was injected AND cleaned up after screenshot
        self.assertGreaterEqual(len(llamadas_js), 2)

        # Browser decision schema and system prompt include Set-of-Marks `marca` and visual grounding
        self.assertIn("marca", ESQUEMA_DECISION["properties"])
        self.assertIn("Set-of-Marks", SYSTEM_NAVEGADOR)

        # Commit gate still blocks irreversible payment/contract button deterministically
        gate = clasificar_accion_transaccional(
            {"texto": "Contratar y pagar reserva", "tipo_efectivo": "submit", "en_formulario": True}
        )
        self.assertTrue(gate.requiere_detener)

    def test_pilar_4_sandbox_kernel_bwrap_y_analitica_sql_memoria(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_host = Path(tmp) / "curva_horaria.csv"
            csv_host.write_text("hora,kwh,precio\n1,1.5,0.10\n2,2.5,0.20\n", encoding="utf-8")

            cmd = construir_comando_bwrap(
                "/usr/bin/python3",
                Path(tmp) / "_runner.py",
                archivos_lectura={"curva.csv": csv_host},
            )
            self.assertIn("--unshare-all", cmd)
            self.assertIn("--die-with-parent", cmd)
            self.assertIn("/datos/curva.csv", cmd)
            # Host /home and /root must NEVER be mounted
            self.assertNotIn("/home", cmd)
            self.assertNotIn("/root", cmd)

            # Analytical SQL + CSV computation inside isolated runner
            codigo_analitico = (
                "import csv\n"
                "with open(RUTAS_DATOS['curva.csv'], 'r', encoding='utf-8') as fh:\n"
                "    filas = [{ 'hora': int(r['hora']), 'kwh': float(r['kwh']), 'precio': float(r['precio']) } for r in csv.DictReader(fh)]\n"
                "res_sql = consultar_sql_memoria(\n"
                "    'SELECT ROUND(SUM(kwh * precio), 4) AS coste_total, ROUND(SUM(kwh), 2) AS kwh_total FROM consumos',\n"
                "    {'consumos': filas},\n"
                ")\n"
                "RESULTADO = res_sql[0]\n"
                "CIFRAS = [{'concepto': 'Coste horario simulado', 'valor': str(res_sql[0]['coste_total']), 'unidad': 'EUR'}]\n"
            )
            res = ejecutar_python_aislado(codigo_analitico, archivos_lectura={"curva.csv": csv_host})
            self.assertTrue(res.ok, msg=res.error)
            self.assertAlmostEqual(float(res.resultado["coste_total"]), 0.65, places=4)
            self.assertAlmostEqual(float(res.resultado["kwh_total"]), 4.0, places=2)

    def test_pilar_5_gemini_nativo_context_caching_y_consejo_trimodal(self) -> None:
        # 1. Deprecated Gemini 1.5/2.0 models are strictly rejected; Gemini 4 models accepted
        for prohibido in ("gemini-1.5-pro", "gemini-1.5-flash", "gemini-2.0-flash", "gemini-pro"):
            with self.assertRaises(ValueError):
                validar_modelo_gemini(prohibido)
        self.assertEqual(validar_modelo_gemini("gemini-4-neon"), "gemini-4-neon")
        self.assertEqual(validar_modelo_gemini("gemini-4-hydrogen"), "gemini-4-hydrogen")

        # 2. ThinkingLevel mapping clamps XHIGH -> HIGH on gemini-4-argon/carbon and maps MINIMAL -> LOW on Gemini 4
        self.assertEqual(resolver_thinking_level("gemini-4-neon", "xhigh"), "XHIGH")
        self.assertEqual(resolver_thinking_level("gemini-4-argon", "xhigh"), "HIGH")
        self.assertEqual(resolver_thinking_level("gemini-4-hydrogen", "minimal"), "LOW")

        # 3. Schema cleaner strips unsupported keywords and normalizes nullable unions
        esquema_limpio = limpiar_esquema_gemini(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "importe": {"anyOf": [{"type": "number"}, {"type": "null"}], "default": 0},
                },
            }
        )
        self.assertNotIn("$schema", esquema_limpio)
        self.assertNotIn("additionalProperties", esquema_limpio)
        self.assertEqual(esquema_limpio["properties"]["importe"]["type"], "NUMBER")
        self.assertTrue(esquema_limpio["properties"]["importe"]["nullable"])

        # 4. Explicit SHA-256 Context Cache manager creates once and reuses handle across turns
        creaciones_remotas: list[Any] = []

        class _CachesMock:
            def create(self, *, model: str, config: Any) -> Any:
                creaciones_remotas.append((model, config))

                class _Handle:
                    name = f"cachedContents/sha_{len(creaciones_remotas)}"

                return _Handle()

        class _ClientMock:
            caches = _CachesMock()

        gestor_cache = GestorCacheContextoGemini(ttl_s=1800, min_tokens=512, reloj=lambda: 1000.0)
        prefijo_largo = [{"role": "user", "parts": [{"text": "Artículo legal consolidado. " * 400}]}]
        spec_tool = ToolSpec(name="consultar_boe", description="Consulta BOE", input_schema={"type": "object"})

        c1 = gestor_cache.obtener_o_crear(
            client=_ClientMock(),
            model="gemini-4-neon",
            system="Asesor jurídico multimodelo.",
            tools_wire=[],
            tools_spec=[spec_tool],
            prefijo_contenido=prefijo_largo,
        )
        c2 = gestor_cache.obtener_o_crear(
            client=_ClientMock(),
            model="gemini-4-neon",
            system="Asesor jurídico multimodelo.",
            tools_wire=[],
            tools_spec=[spec_tool],
            prefijo_contenido=prefijo_largo,
        )
        self.assertIsNotNone(c1)
        self.assertIsNotNone(c2)
        assert c1 is not None and c2 is not None
        self.assertEqual(c1.nombre_remoto, c2.nombre_remoto)
        self.assertEqual(len(creaciones_remotas), 1)  # Cached & reused!

        # 5. Trimodal Council (`anthropic`, `openai`, `gemini`) & Gemini routing tiers
        self.assertIn("gemini", FAMILIAS_CONOCIDAS)
        fams = familias_configuradas(["anthropic", "openai", "gemini"], disponible=lambda _f: True)
        self.assertEqual(fams, ["anthropic", "openai", "gemini"])
        asientos = asignar_asientos(ROLES_POR_DEFECTO, fams)
        self.assertEqual({a.familia for a in asientos}, {"anthropic", "openai", "gemini"})
        perfil_gemini = enrutado.PERFILES["recomendado"]["gemini"]
        self.assertEqual(perfil_gemini["pequeno"][0], "gemini-4-hydrogen")
        self.assertEqual(perfil_gemini["mediano"][0], "gemini-4-hydrogen")

    def test_pilar_6_grafo_memoria_bitemporal_sin_hindsight_y_almacen_gemelo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ruta_mem = Path(tmp) / "bitemporal.sqlite3"
            grafo = GrafoMemoriaBitemporal(ruta_mem)

            t_enero = datetime(2026, 1, 15, 10, 0, tzinfo=UTC)
            t_junio = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)

            # January: user has electricity with Iberdrola
            grafo.retener_episodio(
                "user_bt",
                documento_id="ep_ene",
                contenido="Tengo la electricidad con Iberdrola Clientes.",
                fecha_evento=t_enero,
            )
            # June: user switches electricity to Octopus Energy -> supersedes Iberdrola automatically!
            grafo.retener_episodio(
                "user_bt",
                documento_id="ep_jun",
                contenido="Me he cambiado la luz a Octopus Energy.",
                fecha_evento=t_junio,
            )

            vigentes_hoy = grafo.recordar("user_bt", "¿Qué comercializadora de luz tengo?", limite=5)
            objetos_vigentes = [a.objeto for a in vigentes_hoy if a.predicado == "comercializadora_luz"]
            self.assertEqual(objetos_vigentes, ["Octopus Energy"])

            # Point-in-time historical query in March 2026 still recovers Iberdrola!
            t_marzo = datetime(2026, 3, 10, 12, 0, tzinfo=UTC)
            vigentes_marzo = grafo.recordar(
                "user_bt",
                "¿Qué comercializadora de luz tenía?",
                en_vigor_en=t_marzo,
                limite=5,
            )
            objetos_marzo = [a.objeto for a in vigentes_marzo if a.predicado == "comercializadora_luz"]
            self.assertEqual(objetos_marzo, ["Iberdrola Clientes"])

            # Clinical privacy invariant: "salud" edges are strictly rejected by GrafoMemoriaBitemporal
            with self.assertRaises(PermissionError):
                grafo.retener_episodio(
                    "user_bt",
                    documento_id="ep_salud_prohibido",
                    contenido="Ferritina 14 ng/mL",
                    hechos_explicitos=[("hecho", "usuario", "ferritina", "14 ng/mL", "salud")],
                )

            # ServicioMemoria works natively on GrafoMemoriaBitemporal with zero external daemon
            from unittest.mock import patch

            from asistente.nucleo.recuerdos.servicio import Titular
            from asistente.plataforma import settings as app_settings

            servicio = ServicioMemoria(str(Path(tmp) / "pausa_srv.sqlite3"), grafo=grafo)
            titular_bt = Titular.de("gem_1", "user_bt")
            servicio.sembrar(
                titular_bt,
                texto="Ahora vivo en Valencia por mi nuevo contrato laboral.",
                conversacion_id="conv_1",
                fecha=t_junio,
                documento_id="msg_conv1_1",
            )
            with patch.object(app_settings, "MEMORIA_CONVERSACIONES", True):
                bloque = servicio.recuperar(
                    case_id="gem_1",
                    user_id="user_bt",
                    consulta="¿Dónde resido actualmente?",
                    conversacion_id="conv_2",
                )
            self.assertTrue(any("Valencia" in r.texto for r in bloque.recuerdos))

            # AlmacenGemelo optimistic concurrency + audit redaction (replaces SQLiteCaseStateStore)
            almacen = AlmacenGemelo(Path(tmp) / "gemelo_core.sqlite3")
            gem = GemeloDigital(gemelo_id="gem_opt_1", user_id="user_bt")
            gem.registrar_entidad(
                EntidadGemelo(
                    id="hogar_bt",
                    tipo="hogar",
                    etiqueta="Residencia habitual",
                    dominio="general",
                    atributos={"comunidad_autonoma": "Comunidad Valenciana"},
                )
            )
            g_v1 = almacen.guardar(gem)
            self.assertEqual(g_v1.version, 1)

            # Stale version write must raise ConflictoVersionGemeloError
            gem_obsoleto = GemeloDigital(gemelo_id="gem_opt_1", user_id="user_bt", version=0)
            with self.assertRaises(ConflictoVersionGemeloError):
                almacen.guardar(gem_obsoleto)
            almacen.close()

    def test_pilar_7_tool_rag_denso_mcp_y_optimizador_miprov2(self) -> None:
        # 1. Dense + Cross-Encoder Tool-RAG with 60 dynamic MCP tools (zero prompt bloat)
        catalogo = CatalogoSkills(
            embedder=create_embeddings(backend="projection"),
            reranker=create_reranker(backend="interaction"),
        )
        herramientas_mcp = [
            {
                "servidor": f"erp_corp_{i}",
                "nombre": f"consultar_inventario_almacen_{i}",
                "descripcion": f"Consulta stock logístico industrial del almacén {i}",
                "inputSchema": {"type": "object", "properties": {"sku": {"type": "string"}}},
            }
            for i in range(55)
        ]
        herramientas_mcp.append(
            {
                "servidor": "catastro_oficial",
                "nombre": "obtener_superficie_y_ano_construccion",
                "descripcion": "Consulta referencia catastral oficial, metros cuadrados construidos, planta y orientación.",
                "inputSchema": {"type": "object", "properties": {"referencia_catastral": {"type": "string"}}},
            }
        )
        insertadas = catalogo.sincronizar_conectores_mcp(herramientas_mcp)
        self.assertEqual(insertadas, 56)

        top_mcp = catalogo.recuperar_herramientas_mcp(
            "Comprueba los metros cuadrados y año de construcción por referencia catastral",
            top_k=3,
        )
        self.assertGreaterEqual(len(top_mcp), 1)
        self.assertLessEqual(len(top_mcp), 3)
        self.assertEqual(top_mcp[0].id, "mcp.catastro_oficial.obtener_superficie_y_ano_construccion")

        # Paraphrased household query without exact domain keyword still routes accurately
        top_salud = catalogo.recuperar_top_k(
            "Me han salido bajos los depósitos de hierro y hemoglobina en el laboratorio",
            top_k=2,
            incluir_mcp=False,
        )
        self.assertEqual(top_salud[0].skill.ambito, "salud")

        # 2. Automatic MIPROv2 Prompt Compiler produces a self-contained, higher-scoring `Variante`
        esquema_router = {
            "type": "object",
            "properties": {"ambito": {"type": "string"}, "requiere_calculo": {"type": "boolean"}},
            "required": ["ambito", "requiere_calculo"],
        }

        class _ProveedorCalibracionMIPRO:
            name = "mock"
            model = "mock-mipro"

            def start(self, **_kw: Any) -> Any:
                raise NotImplementedError

            def complete_json(self, *, system: str, user: str, schema_name: str, **_kw: Any) -> dict[str, Any]:
                if schema_name == "propuesta_miprov2":
                    return {
                        "candidatos": [
                            {
                                "estrategia": "regla_explicita_unidades_clinicas_y_energia",
                                "instruccion_sistema": (
                                    "Clasifica con precisión estricta: biomarcadores en ng/mL o mmol/L van a 'salud'; "
                                    "potencia en kW o tramos 2.0TD van a 'luz'.\nEspecialista: {nombre}\nCatálogo:\n{instrucciones}"
                                ),
                            }
                        ]
                    }
                # Improved instruction or bootstrapped few-shot demos unlock 100% accuracy
                mejorado = "2.0td" in system.lower() or "<ejemplos_calibrados_miprov2>" in system
                if "ng/ml" in user.lower() or "ferritina" in user.lower():
                    return {"ambito": "salud", "requiere_calculo": True}
                if "2.0td" in user.lower() or "punta" in user.lower():
                    return {
                        "ambito": "luz" if mejorado else "general",
                        "requiere_calculo": mejorado,
                    }
                return {"ambito": "inmobiliario", "requiere_calculo": True}

        trainset = [
            EjemploCalibracion(
                id="cal_1",
                entrada="Mi ferritina está en 15 ng/mL",
                esperado={"ambito": "salud", "requiere_calculo": True},
                variables_plantilla={"nombre": "Hogar", "instrucciones": "salud, luz, inmobiliario"},
            ),
            EjemploCalibracion(
                id="cal_2",
                entrada="Optimiza mi tarifa 2.0TD en horario punta",
                esperado={"ambito": "luz", "requiere_calculo": True},
                variables_plantilla={"nombre": "Hogar", "instrucciones": "salud, luz, inmobiliario"},
            ),
        ]

        compilador = OptimizadorPromptsMIPROv2(
            proveedor_ejecutor=_ProveedorCalibracionMIPRO(),  # type: ignore[arg-type]
            esquema_salida=esquema_router,
            num_candidatos_instruccion=2,
            max_demos_bootstrapped=2,
            usar_dspy_nativo=False,
        )
        compilado = compilador.compilar(
            rol="especialista",
            trainset=trainset,
            prompt_inicial="Eres {nombre}. Clasifica la consulta del usuario.\nEspecialistas:\n{instrucciones}",
        )
        self.assertLess(compilado.puntuacion_base, 1.0)
        self.assertEqual(compilado.puntuacion_compilada, 1.0)
        self.assertGreater(compilado.mejora_absoluta, 0.0)
        # Validated Variante renders cleanly via `variantes.texto_prompt` with the role's mandatory placeholders intact
        # (the «modulos» role was retired in 7be68d7; «especialista» takes {nombre} and {instrucciones}).
        renderizado = texto_prompt(compilado.variante, "especialista").format(nombre="Hogar", instrucciones="salud, luz")
        self.assertIn("salud, luz", renderizado)

    def test_invariante_global_cero_codigo_legacy_en_repositorio(self) -> None:
        # 1. Deleted legacy modules must not exist on disk
        for ruta_eliminada in (
            "asistente/nucleo/decision/state_store.py",
            "asistente/nucleo/decision/state_store_sqlite.py",
            "asistente/nucleo/recuerdos/cliente.py",
            "asistente/nucleo/cerebro/fiscal.py",
            "asistente/nucleo/memoria/optimizador.py",
        ):
            self.assertFalse(Path(ruta_eliminada).exists(), f"Archivo legacy aún existe: {ruta_eliminada}")

        # 2. Zero occurrences of retired classes/tables/daemons anywhere in `asistente/`
        patron_prohibido = re.compile(
            r"\b("
            r"CaseState|CaseStatus|CaseVersionConflictError|SQLiteCaseStateStore|CaseStateStore|"
            r"case_states|SqliteCorpusSearcher|IndiceHibrido|MLXEmbeddings|validar_ast_seguro|"
            r"HindsightError|HindsightClient|HaciendaGPT|sqlite_vec"
            r")\b"
        )
        hallazgos: list[str] = []
        for py_file in sorted(Path("asistente").rglob("*.py")):
            texto = py_file.read_text(encoding="utf-8")
            m = patron_prohibido.search(texto)
            if m:
                hallazgos.append(f"{py_file}: {m.group(0)}")
        self.assertEqual(hallazgos, [], f"Símbolos legacy detectados: {hallazgos}")


if __name__ == "__main__":
    unittest.main()
