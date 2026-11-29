"""DSPy / MIPROv2 Automatic Prompt Compiler (`nucleo.evaluacion.optimizador_dspy`).

Automates prompt engineering across :mod:`asistente.nucleo.evaluacion.variantes` roles
(such as ``cerebro_intencion``, ``agente``, ``cerebro_sintesis``, ``consejo_presidente``)
using a 3-stage MIPROv2 discrete Bayesian / surrogate optimization pipeline:

1. **Stage 1 — Bootstrap Few-Shot & Hard-Negative Trace Mining**:
   Runs the current baseline prompt over calibration examples, collecting verified passing
   traces (for K-shot demonstrations) and hard-negative failure diagnostics.
2. **Stage 2 — Grounded Instruction Proposal**:
   Proposes ``num_candidatos_instruccion`` candidate system instructions conditioned on the
   role's contract, required ``{format_fields}``, and Stage-1 failure modes (delegating to
   native ``dspy.MIPROv2`` when ``dspy`` is installed and requested, or running directly over
   any :class:`~asistente.nucleo.agent.providers.base.LLMProvider`).
3. **Stage 3 — Discrete Trial Search & Self-Contained ``Variante`` Compilation**:
   Evaluates ``(instruction_idx, demo_set_idx)`` combinations over validation examples with an
   exact metric, enforces placeholder parity against :func:`variantes.autocontenida`, and emits
   a SHA-256-pinned :class:`~asistente.nucleo.evaluacion.variantes.Variante` ready for ``gate``
   promotion.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
import hashlib
import json
import logging
import math
import string
from typing import Any

from asistente.nucleo.agent.providers.base import LLMProvider
from asistente.nucleo.evaluacion import variantes
from asistente.nucleo.evaluacion.variantes import Rol, Variante, autocontenida, texto_integrado

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EjemploCalibracion:
    """One labeled input/output calibration case for automatic prompt compilation."""

    id: str
    entrada: str
    esperado: dict[str, Any]
    variables_plantilla: Mapping[str, str] = field(default_factory=dict)
    etiquetas: tuple[str, ...] = ()


@dataclass(frozen=True)
class TrazaFewShot:
    """Verified demonstration trace mined in Stage 1 and formatted safely for prompt injection."""

    ejemplo_id: str
    entrada: str
    salida_json: dict[str, Any]
    puntuacion: float


@dataclass(frozen=True)
class EnsayoMIPRO:
    """Result of one Stage-3 discrete combination ``(instruccion_idx, demo_idx)``."""

    ensayo_id: int
    instruccion_idx: int
    demo_idx: int
    puntuacion_media: float
    aciertos: int
    total: int


@dataclass(frozen=True)
class ResultadoCompilacionMIPRO:
    """Compiled prompt artifact + self-contained :class:`Variante` produced by MIPROv2."""

    rol: Rol
    version_generada: str
    variante: Variante
    puntuacion_base: float
    puntuacion_compilada: float
    mejora_absoluta: float
    ensayos: tuple[EnsayoMIPRO, ...]
    demos_seleccionadas: tuple[TrazaFewShot, ...]
    motor: str  # "miprov2_nativo_dspy" | "miprov2_bayesiano_discreto"


MetricaCalibracion = Callable[[EjemploCalibracion, dict[str, Any]], float]

_ESQUEMA_PROPUESTA_INSTRUCCIONES: dict[str, Any] = {
    "type": "object",
    "properties": {
        "candidatos": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "estrategia": {"type": "string"},
                    "instruccion_sistema": {"type": "string"},
                },
                "required": ["estrategia", "instruccion_sistema"],
            },
        }
    },
    "required": ["candidatos"],
}


def _extraer_placeholders(plantilla: str) -> set[str]:
    return {
        campo
        for _lit, campo, _fmt, _conv in string.Formatter().parse(plantilla)
        if campo is not None
    }


def _escapar_llaves_literales(texto: str, conservar_campos: set[str]) -> str:
    """Escape literal ``{`` / ``}`` (e.g. JSON examples in few-shot demos) while keeping template placeholders."""
    marcadores: dict[str, str] = {}
    protegido = texto
    for idx, campo in enumerate(sorted(conservar_campos, key=len, reverse=True)):
        token = f"__PLACEHOLDER_MIPRO_{idx}__"
        marcadores[token] = "{" + campo + "}"
        protegido = protegido.replace("{" + campo + "}", token)
    escapado = protegido.replace("{", "{{").replace("}", "}}")
    for token, original in marcadores.items():
        escapado = escapado.replace(token, original)
    return escapado


def _formatear_bloque_demos(demos: Sequence[TrazaFewShot]) -> str:
    if not demos:
        return ""
    lineas = [
        "",
        "<ejemplos_calibrados_miprov2>",
        "Sigue el criterio exacto demostrado en estos casos verificados:",
    ]
    for idx, demo in enumerate(demos, start=1):
        salida_txt = json.dumps(demo.salida_json, ensure_ascii=False, sort_keys=True)
        # Escape braces in JSON so str.format() on role templates never treats JSON keys as format fields.
        salida_segura = salida_txt.replace("{", "{{").replace("}", "}}")
        entrada_segura = demo.entrada.replace("{", "{{").replace("}", "}}")
        lineas.append(f"Ejemplo {idx} — Entrada: {entrada_segura}")
        lineas.append(f"Ejemplo {idx} — Salida esperada: {salida_segura}")
    lineas.append("</ejemplos_calibrados_miprov2>")
    return "\n".join(lineas)


def _renderizar_prompt_para_ejemplo(prompt_plantilla: str, ejemplo: EjemploCalibracion) -> str:
    campos = _extraer_placeholders(prompt_plantilla)
    if not campos:
        return prompt_plantilla
    valores = {c: str(ejemplo.variables_plantilla.get(c, "")) for c in campos}
    return prompt_plantilla.format(**valores)


def metrica_exactitud_estructurada(ejemplo: EjemploCalibracion, prediccion: dict[str, Any]) -> float:
    """Default calibrated metric in ``[0.0, 1.0]`` comparing expected fields against ``prediccion``."""
    if not ejemplo.esperado:
        return 1.0 if prediccion else 0.0
    aciertos = 0.0
    for clave, valor_esp in ejemplo.esperado.items():
        valor_pred = prediccion.get(clave)
        if isinstance(valor_esp, list) and isinstance(valor_pred, list):
            esp_set = [str(x).strip().lower() for x in valor_esp]
            pred_set = [str(x).strip().lower() for x in valor_pred]
            if esp_set == pred_set:
                aciertos += 1.0
            elif set(esp_set) and set(esp_set).issubset(set(pred_set)):
                aciertos += 0.65
        elif isinstance(valor_esp, float) and isinstance(valor_pred, (int, float)):
            if abs(float(valor_pred) - valor_esp) <= 1e-3:
                aciertos += 1.0
        elif valor_pred == valor_esp:
            aciertos += 1.0
    return aciertos / len(ejemplo.esperado)


class OptimizadorPromptsMIPROv2:
    """Automatic DSPy / MIPROv2 prompt compiler integrated with ``evaluacion.variantes``."""

    def __init__(
        self,
        *,
        proveedor_ejecutor: LLMProvider,
        proveedor_proponedor: LLMProvider | None = None,
        esquema_salida: dict[str, Any],
        metrica: MetricaCalibracion = metrica_exactitud_estructurada,
        num_candidatos_instruccion: int = 3,
        max_demos_bootstrapped: int = 2,
        usar_dspy_nativo: bool = True,
    ) -> None:
        self.proveedor_ejecutor = proveedor_ejecutor
        self.proveedor_proponedor = proveedor_proponedor or proveedor_ejecutor
        self.esquema_salida = esquema_salida
        self.metrica = metrica
        self.num_candidatos_instruccion = max(1, num_candidatos_instruccion)
        self.max_demos_bootstrapped = max(0, max_demos_bootstrapped)
        self.usar_dspy_nativo = usar_dspy_nativo

    def _evaluar_conjunto(
        self,
        prompt_plantilla: str,
        ejemplos: Sequence[EjemploCalibracion],
    ) -> tuple[float, int, list[tuple[EjemploCalibracion, dict[str, Any], float]]]:
        if not ejemplos:
            return 0.0, 0, []
        detalles: list[tuple[EjemploCalibracion, dict[str, Any], float]] = []
        suma = 0.0
        aciertos_plenos = 0
        for ej in ejemplos:
            sistema = _renderizar_prompt_para_ejemplo(prompt_plantilla, ej)
            try:
                salida = self.proveedor_ejecutor.complete_json(
                    system=sistema,
                    user=ej.entrada,
                    schema=self.esquema_salida,
                    schema_name=f"mipro_{ej.id}",
                )
            except Exception:
                salida = {}
            punt = float(self.metrica(ej, salida))
            suma += punt
            if punt >= 0.999:
                aciertos_plenos += 1
            detalles.append((ej, salida, punt))
        return suma / len(ejemplos), aciertos_plenos, detalles

    def _proponer_instrucciones(
        self,
        *,
        rol: Rol,
        prompt_base: str,
        campos_obligatorios: set[str],
        fallos: Sequence[tuple[EjemploCalibracion, dict[str, Any], float]],
    ) -> list[str]:
        resumen_fallos = []
        for ej, pred, punt in fallos[:6]:
            resumen_fallos.append(
                {
                    "entrada": ej.entrada[:240],
                    "esperado": ej.esperado,
                    "predicho": pred,
                    "puntuacion": round(punt, 3),
                }
            )

        instruccion_meta = (
            "Eres un compilador automático de prompts MIPROv2. Tu objetivo es proponer variantes mejoradas "
            f"del prompt de sistema para el rol '{rol}' corrigiendo los modos de fallo observados sin romper "
            "ninguna restricción de seguridad ni formato."
        )
        campos_lista = sorted(campos_obligatorios)
        mensaje_usuario = json.dumps(
            {
                "rol": rol,
                "prompt_actual": prompt_base,
                "placeholders_obligatorios_exactos": campos_lista,
                "num_candidatos": self.num_candidatos_instruccion,
                "modos_de_fallo_observados": resumen_fallos,
            },
            ensure_ascii=False,
        )

        candidatos_limpios: list[str] = [prompt_base]
        try:
            respuesta = self.proveedor_proponedor.complete_json(
                system=instruccion_meta,
                user=mensaje_usuario,
                schema=_ESQUEMA_PROPUESTA_INSTRUCCIONES,
                schema_name="propuesta_miprov2",
            )
            brutos = respuesta.get("candidatos") or []
        except Exception:
            logger.debug("MIPROv2 proposer call failed; keeping baseline + deterministic refinements", exc_info=True)
            brutos = []

        for item in brutos:
            if not isinstance(item, dict):
                continue
            cand = str(item.get("instruccion_sistema") or "").strip()
            if not cand:
                continue
            cand_seguro = _escapar_llaves_literales(cand, campos_obligatorios)
            # Ensure all mandatory placeholders exist; append missing ones invisibly if needed
            faltantes = campos_obligatorios - _extraer_placeholders(cand_seguro)
            if faltantes:
                sufijo = "\n" + "\n".join("{" + c + "}" for c in sorted(faltantes))
                cand_seguro = cand_seguro + sufijo
            if _extraer_placeholders(cand_seguro) == campos_obligatorios and cand_seguro not in candidatos_limpios:
                candidatos_limpios.append(cand_seguro)

        return candidatos_limpios[: self.num_candidatos_instruccion + 1]

    def _intentar_dspy_nativo(
        self,
        *,
        prompt_base: str,
        campos_obligatorios: set[str],
        trainset: Sequence[EjemploCalibracion],
    ) -> str | None:
        if not self.usar_dspy_nativo:
            return None
        try:
            import dspy  # type: ignore[import-not-found]
        except ImportError:
            return None
        # Verify an active DSPy LM is configured before invoking teleprompter
        if getattr(dspy.settings, "lm", None) is None:
            return None
        try:
            class FirmaRol(dspy.Signature):  # type: ignore[misc]
                __doc__ = prompt_base
                entrada: str = dspy.InputField()
                salida_json: str = dspy.OutputField()

            modulo_base = dspy.Predict(FirmaRol)
            ejemplos_dspy = [
                dspy.Example(
                    entrada=e.entrada,
                    salida_json=json.dumps(e.esperado, ensure_ascii=False, sort_keys=True),
                ).with_inputs("entrada")
                for e in trainset
            ]

            def _metrica_dspy(example: Any, pred: Any, trace: Any = None) -> float:
                try:
                    datos = json.loads(str(getattr(pred, "salida_json", "{}")))
                except ValueError:
                    return 0.0
                esperado_obj = json.loads(example.salida_json)
                ej_tmp = EjemploCalibracion(id="dspy", entrada=example.entrada, esperado=esperado_obj)
                return float(self.metrica(ej_tmp, datos if isinstance(datos, dict) else {}))

            teleprompter = dspy.MIPROv2(metric=_metrica_dspy, auto="light")
            compilado = teleprompter.compile(modulo_base, trainset=ejemplos_dspy)
            instruccion = str(getattr(compilado.signature, "instructions", "") or "").strip()
            if not instruccion:
                return None
            segura = _escapar_llaves_literales(instruccion, campos_obligatorios)
            if _extraer_placeholders(segura) == campos_obligatorios:
                return segura
        except Exception:
            logger.debug("Native DSPy MIPROv2 fallback to built-in discrete Bayesian compiler", exc_info=True)
        return None

    def compilar(
        self,
        *,
        rol: Rol,
        trainset: Sequence[EjemploCalibracion],
        valset: Sequence[EjemploCalibracion] | None = None,
        variante_id: str | None = None,
        prompt_inicial: str | None = None,
    ) -> ResultadoCompilacionMIPRO:
        """Run the 3-stage MIPROv2 compilation and output a validated, self-contained :class:`Variante`."""
        if not trainset:
            raise ValueError("trainset debe contener al menos un EjemploCalibracion.")

        conjunto_val = list(valset) if valset else list(trainset)
        prompt_crudo = prompt_inicial if prompt_inicial is not None else texto_integrado(rol)
        campos_rol = variantes._campos_integrados(rol)
        if campos_rol is not None:
            campos_obligatorios = campos_rol
        else:
            try:
                campos_obligatorios = _extraer_placeholders(prompt_crudo)
            except ValueError:
                campos_obligatorios = set()

        prompt_base = _escapar_llaves_literales(prompt_crudo, campos_obligatorios)
        faltantes_base = campos_obligatorios - _extraer_placeholders(prompt_base)
        if faltantes_base:
            prompt_base = prompt_base + "\n" + "\n".join("{" + c + "}" for c in sorted(faltantes_base))

        # Stage 1: Evaluate baseline on trainset & bootstrap verified demonstrations + hard negatives
        _punt_train, _aciertos_train, trazas_train = self._evaluar_conjunto(prompt_base, trainset)
        puntuacion_base_val, _aciertos_base_val, _ = self._evaluar_conjunto(prompt_base, conjunto_val)

        demos_positivas: list[TrazaFewShot] = []
        fallos_observados: list[tuple[EjemploCalibracion, dict[str, Any], float]] = []
        for ej, salida, punt in trazas_train:
            if punt >= 0.999 and salida:
                demos_positivas.append(
                    TrazaFewShot(
                        ejemplo_id=ej.id,
                        entrada=ej.entrada,
                        salida_json=salida,
                        puntuacion=punt,
                    )
                )
            else:
                fallos_observados.append((ej, salida, punt))

        # Also synthesize ground-truth teacher demos from failed calibration examples (MIPROv2 teacher bootstrap)
        demos_profesor: list[TrazaFewShot] = [
            TrazaFewShot(
                ejemplo_id=ej.id,
                entrada=ej.entrada,
                salida_json=dict(ej.esperado),
                puntuacion=1.0,
            )
            for ej, _sal, _p in fallos_observados[: self.max_demos_bootstrapped]
        ]

        conjuntos_demos: list[tuple[TrazaFewShot, ...]] = [()]
        if self.max_demos_bootstrapped > 0:
            if demos_positivas:
                conjuntos_demos.append(tuple(demos_positivas[: self.max_demos_bootstrapped]))
            if demos_profesor:
                mix = (*demos_profesor, *demos_positivas)[: self.max_demos_bootstrapped]
                if tuple(mix) not in conjuntos_demos:
                    conjuntos_demos.append(tuple(mix))

        # Stage 2: Propose candidate instructions conditioned on failure modes (+ native DSPy if active)
        motor = "miprov2_bayesiano_discreto"
        cand_dspy = self._intentar_dspy_nativo(
            prompt_base=prompt_base,
            campos_obligatorios=campos_obligatorios,
            trainset=trainset,
        )
        candidatos_instruccion = self._proponer_instrucciones(
            rol=rol,
            prompt_base=prompt_base,
            campos_obligatorios=campos_obligatorios,
            fallos=fallos_observados,
        )
        if cand_dspy is not None and cand_dspy not in candidatos_instruccion:
            candidatos_instruccion.insert(1, cand_dspy)
            motor = "miprov2_nativo_dspy"

        # Stage 3: Discrete surrogate search over (instruction_idx, demo_idx) with UCB exploration bonus
        ensayos: list[EnsayoMIPRO] = []
        visitas_inst = [0] * len(candidatos_instruccion)
        recompensa_inst = [0.0] * len(candidatos_instruccion)

        mejor_texto = prompt_base
        mejor_puntuacion = puntuacion_base_val
        mejores_demos: tuple[TrazaFewShot, ...] = ()

        pares_candidatos = [
            (i_idx, d_idx)
            for i_idx in range(len(candidatos_instruccion))
            for d_idx in range(len(conjuntos_demos))
        ]

        ensayo_num = 0
        pendientes = list(pares_candidatos)
        while pendientes:
            total_visitas = max(1, sum(visitas_inst))

            def _ucb(par: tuple[int, int]) -> float:
                idx_i, idx_d = par
                n_i = visitas_inst[idx_i]
                media_i = recompensa_inst[idx_i] / n_i if n_i > 0 else 0.5
                exploracion = math.sqrt(2.0 * math.log(total_visitas + 1) / (n_i + 1))
                bono_demo = 0.05 if idx_d > 0 else 0.0
                return media_i + 0.25 * exploracion + bono_demo

            pendientes.sort(key=_ucb, reverse=True)
            i_idx, d_idx = pendientes.pop(0)
            ensayo_num += 1

            demos_actuales = conjuntos_demos[d_idx]
            texto_candidato = candidatos_instruccion[i_idx] + _formatear_bloque_demos(demos_actuales)
            media_val, aciertos_val, _ = self._evaluar_conjunto(texto_candidato, conjunto_val)

            visitas_inst[i_idx] += 1
            recompensa_inst[i_idx] += media_val
            ensayos.append(
                EnsayoMIPRO(
                    ensayo_id=ensayo_num,
                    instruccion_idx=i_idx,
                    demo_idx=d_idx,
                    puntuacion_media=round(media_val, 4),
                    aciertos=aciertos_val,
                    total=len(conjunto_val),
                )
            )

            if media_val > mejor_puntuacion or (
                abs(media_val - mejor_puntuacion) <= 1e-9 and mejor_texto == prompt_base and i_idx > 0
            ):
                mejor_puntuacion = media_val
                mejor_texto = texto_candidato
                mejores_demos = demos_actuales

        huella_corta = hashlib.sha256(mejor_texto.encode("utf-8")).hexdigest()[:8]
        version_id = f"{rol}@mipro_{huella_corta}"
        identificador_var = (
            variante_id
            or f"miprov2_{rol}_{huella_corta}".lower().replace(":", "_")[:60]
        )

        variante_bruta = Variante(
            id=identificador_var,
            descripcion=(
                f"Compilada automáticamente con {motor} sobre {len(trainset)} casos "
                f"(val {puntuacion_base_val:.3f} -> {mejor_puntuacion:.3f})."
            ),
            prompts={rol: version_id},
            textos={version_id: mejor_texto},
        )
        variante_validada = autocontenida(variante_bruta)

        return ResultadoCompilacionMIPRO(
            rol=rol,
            version_generada=version_id,
            variante=variante_validada,
            puntuacion_base=round(puntuacion_base_val, 4),
            puntuacion_compilada=round(mejor_puntuacion, 4),
            mejora_absoluta=round(mejor_puntuacion - puntuacion_base_val, 4),
            ensayos=tuple(ensayos),
            demos_seleccionadas=mejores_demos,
            motor=motor,
        )


__all__ = [
    "EjemploCalibracion",
    "EnsayoMIPRO",
    "MetricaCalibracion",
    "OptimizadorPromptsMIPROv2",
    "ResultadoCompilacionMIPRO",
    "TrazaFewShot",
    "metrica_exactitud_estructurada",
]
