"""Segregated Health & Biomarkers domain module (`asistente.ambitos.salud`).

First-class household specialist operating strictly over the segregated `BovedaSalud`
vault (GDPR Art. 9) with exact `Decimal` UCUM normalization, LOINC codes, longitudinal
trend detection, and non-prescriptive safety guardrails.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
import os
from pathlib import Path
from typing import Any

from asistente.ambitos.salud.analisis import AVISO_CLINICO_OBLIGATORIO, analizar_series_clinicas
from asistente.ambitos.salud.boveda import BovedaSalud, ConsentimientoSaludRequeridoError
from asistente.nucleo.agent.providers.base import ToolSpec
from asistente.nucleo.modulos.contrato import (
    AvisoModulo,
    CifraHerramienta,
    ContextoModulo,
    FuenteModulo,
    HechoModulo,
    HerramientaModulo,
    ResultadoHerramienta,
)
from asistente.nucleo.modulos.ganchos import DatoOfrecido, Declaracion, Ganchos
from asistente.plataforma import settings

CLAVE = "salud"


def ruta_boveda_salud(db_path: str | None = None) -> Path:
    explicita = os.environ.get("CEREBRO_SALUD_DB_PATH", "").strip()
    if explicita:
        return Path(explicita)
    base = Path(db_path or settings.DECISION_STATE_DB_PATH)
    return base.with_name(base.stem + "_boveda_salud.sqlite3")


def boveda_por_defecto(db_path: str | None = None) -> BovedaSalud:
    return BovedaSalud(ruta_boveda_salud(db_path))


HECHOS: tuple[HechoModulo, ...] = (
    HechoModulo(
        nombre="salud_consentimiento_boveda",
        tipo="boolean",
        etiqueta="Consentimiento explícito para Bóveda Clínica segregada (RGPD art. 9)",
        descripcion="Autorización expresa de la persona titular para almacenar biomarcadores en la bóveda segregada.",
        sensible=True,
    ),
    HechoModulo(
        nombre="salud_ultima_analitica_fecha",
        tipo="string",
        etiqueta="Fecha de la última analítica registrada",
        descripcion="Fecha ISO AAAA-MM-DD de la última extracción analítica registrada en la bóveda.",
        sensible=True,
    ),
)

FUENTES: tuple[FuenteModulo, ...] = (
    FuenteModulo(
        identificador="LOINC-UCUM-2026",
        descripcion="Catálogo internacional LOINC y factores moleculares UCUM de laboratorio clínico",
        url="https://loinc.org",
    ),
)


def _registrar_analitica(args: Mapping[str, Any], ctx: ContextoModulo) -> ResultadoHerramienta:
    if not ctx.case_id:
        return ResultadoHerramienta(
            contenido="Se requiere un expediente activo para usar la Bóveda de Salud.",
            resumen="sin expediente",
            es_error=True,
        )
    boveda = boveda_por_defecto()
    if bool(args.get("otorgar_consentimiento_explicito")) or bool(ctx.perfil.get("salud_consentimiento_boveda")):
        boveda.fijar_consentimiento(ctx.case_id, consentido=True, hoy=ctx.hoy)

    try:
        fecha_med = date.fromisoformat(str(args.get("fecha") or ctx.hoy.isoformat()))
    except ValueError:
        return ResultadoHerramienta(
            contenido="La fecha debe tener formato AAAA-MM-DD.",
            resumen="fecha no válida",
            es_error=True,
        )

    mediciones_entrada = args.get("mediciones")
    if not isinstance(mediciones_entrada, list) or not mediciones_entrada:
        return ResultadoHerramienta(
            contenido="Debes indicar al menos una medición en 'mediciones'.",
            resumen="sin mediciones",
            es_error=True,
        )

    guardadas = []
    cifras: list[CifraHerramienta] = []
    try:
        for item in mediciones_entrada:
            if not isinstance(item, Mapping):
                continue
            med = boveda.registrar_medicion(
                ctx.case_id,
                biomarcador=str(item.get("biomarcador") or ""),
                valor=item.get("valor"),
                unidad=str(item.get("unidad") or ""),
                fecha=fecha_med,
                rango_min=item.get("rango_min"),
                rango_max=item.get("rango_max"),
                laboratorio=str(item.get("laboratorio") or args.get("laboratorio") or ""),
            )
            guardadas.append(med)
            cifras.append(
                CifraHerramienta(
                    concepto=f"{med.biomarcador} ({med.codigo_loinc})",
                    valor=med.valor_canonico,
                    unidad=med.unidad_canonica,  # type: ignore[arg-type]
                )
            )
    except ConsentimientoSaludRequeridoError as exc:
        return ResultadoHerramienta(contenido=str(exc), resumen="falta consentimiento salud", es_error=True)
    except ValueError as exc:
        return ResultadoHerramienta(contenido=str(exc), resumen="error de unidad o biomarcador", es_error=True)

    if ctx.registrar is not None and guardadas:
        ctx.registrar({"salud_consentimiento_boveda": True, "salud_ultima_analitica_fecha": fecha_med})

    lineas = [
        f"Registradas {len(guardadas)} medición(es) normalizadas en UCUM en la Bóveda Clínica segregada ({fecha_med.isoformat()}):"
    ]
    for m in guardadas:
        lineas.append(
            f"- {m.biomarcador} [{m.codigo_loinc}]: {m.valor_canonico} {m.unidad_canonica} "
            f"(rango ref. {m.rango_min}–{m.rango_max} {m.unidad_canonica})"
        )
    lineas.append(AVISO_CLINICO_OBLIGATORIO)
    return ResultadoHerramienta(
        contenido="\n".join(lineas),
        resumen=f"{len(guardadas)} biomarcadores registrados",
        cifras=tuple(cifras),
        citas=("LOINC-UCUM-2026",),
    )


def _analizar_evolucion(args: Mapping[str, Any], ctx: ContextoModulo) -> ResultadoHerramienta:
    if not ctx.case_id:
        return ResultadoHerramienta(contenido="Sin expediente activo.", resumen="sin expediente", es_error=True)
    boveda = boveda_por_defecto()
    bio_filtro = str(args.get("biomarcador") or "").strip() or None
    mediciones = boveda.listar_mediciones(ctx.case_id, biomarcador=bio_filtro)
    if not mediciones:
        return ResultadoHerramienta(
            contenido="No hay analíticas registradas todavía en la Bóveda Clínica para este expediente.",
            resumen="sin analíticas",
        )
    informe = analizar_series_clinicas(mediciones)
    cifras: list[CifraHerramienta] = []
    lineas = ["Evolución longitudinal de biomarcadores clínicos:"]
    for ev in informe.evoluciones:
        var_txt = f", variación {ev.variacion_pct:+} %" if ev.variacion_pct is not None else ""
        lineas.append(
            f"- {ev.nombre} [{ev.codigo_loinc}]: {ev.ultimo_valor} {ev.unidad} ({ev.ultima_fecha}) → "
            f"{ev.estado_rango}, tendencia {ev.tendencia}{var_txt} [ref. {ev.rango_min}–{ev.rango_max} {ev.unidad}]"
        )
        cifras.append(
            CifraHerramienta(
                concepto=f"{ev.nombre} último valor",
                valor=ev.ultimo_valor,
                unidad=ev.unidad,  # type: ignore[arg-type]
            )
        )
    if informe.patrones_fisiologicos:
        lineas.append("\nCorrelaciones fisiológicas observadas:")
        for p in informe.patrones_fisiologicos:
            lineas.append(f"- {p}")
    if informe.preguntas_para_medico:
        lineas.append("\nPreguntas sugeridas para tu consulta médica:")
        for q in informe.preguntas_para_medico:
            lineas.append(f"- {q}")
    lineas.append(f"\n{informe.aviso_no_prescriptivo}")
    return ResultadoHerramienta(
        contenido="\n".join(lineas),
        resumen=f"Evolución de {len(informe.evoluciones)} biomarcador(es)",
        cifras=tuple(cifras),
        citas=("LOINC-UCUM-2026",),
    )


HERRAMIENTAS: tuple[HerramientaModulo, ...] = (
    HerramientaModulo(
        spec=ToolSpec(
            name="salud_registrar_analitica",
            description=(
                "Normaliza a unidades clínicas UCUM (mg/dL, mmol/L, ng/mL, mUI/L, UI/L…) y guarda resultados "
                "de análisis de sangre en la Bóveda Clínica segregada con consentimiento explícito."
            ),
            input_schema={
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "fecha": {"type": "string", "description": "Fecha de extracción AAAA-MM-DD."},
                    "laboratorio": {"type": "string", "description": "Nombre del laboratorio clínico."},
                    "otorgar_consentimiento_explicito": {
                        "type": "boolean",
                        "description": "True si la persona usuaria autoriza guardar datos clínicos en la bóveda.",
                    },
                    "mediciones": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "properties": {
                                "biomarcador": {"type": "string"},
                                "valor": {"type": "number"},
                                "unidad": {"type": "string"},
                                "rango_min": {"type": "number"},
                                "rango_max": {"type": "number"},
                            },
                            "required": ["biomarcador", "valor", "unidad"],
                        },
                    },
                },
                "required": ["mediciones"],
            },
        ),
        ejecutar=_registrar_analitica,
        efecto="lectura",
    ),
    HerramientaModulo(
        spec=ToolSpec(
            name="salud_analizar_evolucion",
            description=(
                "Analiza la serie longitudinal de análisis de sangre del titular, detecta desviaciones de rango, "
                "tendencias y correlaciones fisiológicas, y prepara preguntas para su médico sin prescribir fármacos."
            ),
            input_schema={
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "biomarcador": {
                        "type": "string",
                        "description": "Opcional: clave concreta de biomarcador (ej. ferritina, glucosa_ayunas).",
                    }
                },
            },
        ),
        ejecutar=_analizar_evolucion,
        efecto="lectura",
    ),
)


class ModuloSalud:
    clave = CLAVE
    nombre = "Salud y biomarcadores clínicos"
    descripcion = (
        "Analiza análisis de sangre, series longitudinales de biomarcadores (LOINC/UCUM) e informes clínicos en "
        "una bóveda segregada con consentimiento explícito, detectando tendencias y preparando preguntas médicas."
    )
    instrucciones = (
        "Eres el especialista de Salud e Historial Analítico. Trabajas sobre la Bóveda Clínica segregada con rigor "
        "cuantitativo UCUM/LOINC. NUNCA diagnostiques enfermedades ni prescribas o modifiques dosis de medicamentos: "
        "explica los valores frente a sus rangos de referencia, destaca tendencias longitudinales y formula preguntas "
        "concretas para que la persona las contraste con su médico."
    )
    hechos = HECHOS
    herramientas = HERRAMIENTAS
    fuentes = FUENTES
    ganchos = Ganchos(
        borrar_datos_de_caso=lambda case_id, db_path: boveda_por_defecto(db_path).borrar_datos_de_caso(case_id),
        declaracion=Declaracion(
            capacidades=(
                "Normalizar analíticas de sangre entre unidades de distintos laboratorios (mmol/L, mg/dL, ng/mL, nmol/L)",
                "Detectar tendencias longitudinales y correlaciones fisiológicas en biomarcadores clínicos",
                "Preparar guiones de preguntas clínicas fundamentadas para consulta médica sin prescribir fármacos",
            ),
            ofrece=(
                DatoOfrecido(
                    nombre="evolucion_biomarcadores",
                    descripcion="Resumen longitudinal de biomarcadores clínicos y rangos de referencia LOINC.",
                    origen="herramienta:salud_analizar_evolucion",
                ),
            ),
        ),
    )

    def avisos(self, contexto: ContextoModulo) -> list[AvisoModulo]:
        ultima = contexto.perfil.get("salud_ultima_analitica_fecha")
        if isinstance(ultima, str):
            try:
                ultima = date.fromisoformat(ultima)
            except ValueError:
                ultima = None
        if isinstance(ultima, date) and (contexto.hoy - ultima).days >= 365:
            return [
                AvisoModulo(
                    clave="salud_revision_anual",
                    titulo="Más de un año desde tu última analítica registrada",
                    cuerpo="Ha pasado más de un año desde el último control analítico en tu Bóveda Clínica.",
                    gravedad="info",
                )
            ]
        return []


MODULO = ModuloSalud()

__all__ = ["CLAVE", "MODULO", "ModuloSalud", "boveda_por_defecto", "ruta_boveda_salud"]
