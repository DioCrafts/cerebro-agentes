"""Real Estate & Housing Search specialist module (`asistente.ambitos.inmobiliario`).

Evaluates rental and purchase listings (`EUR/m2`, closing taxes ITP vs IVA+AJD,
mortgage effort %, commute minutes `min`, floor/daylight constraints like excluding
`bajos interiores`) with exact dimensional figures (`m2`, `EUR/m2`, `EUR/mes`, `min`).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from asistente.ambitos.inmobiliario.evaluador import (
    calcular_coste_compra,
    evaluar_anuncio,
    ranking_anuncios,
)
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
from asistente.nucleo.modulos.ganchos import DatoOfrecido, DatoPedido, Declaracion, Ganchos

CLAVE = "inmobiliario"

HECHOS: tuple[HechoModulo, ...] = (
    HechoModulo(
        nombre="inmobiliario_presupuesto_max_eur",
        tipo="number",
        etiqueta="Presupuesto máximo de vivienda (EUR o EUR/mes)",
        descripcion="Tope máximo de precio de compra (EUR) o renta mensual de alquiler (EUR/mes).",
    ),
    HechoModulo(
        nombre="inmobiliario_superficie_min_m2",
        tipo="number",
        etiqueta="Superficie mínima deseada (m2)",
        descripcion="Superficie construida mínima aceptable en metros cuadrados (m2).",
    ),
    HechoModulo(
        nombre="inmobiliario_tiempo_max_trabajo_min",
        tipo="number",
        etiqueta="Tiempo máximo de trayecto al trabajo (min)",
        descripcion="Duración máxima admisible del trayecto puerta a puerta en minutos.",
    ),
)

FUENTES: tuple[FuenteModulo, ...] = (
    FuenteModulo(
        identificador="LITP-RDL-1-1993",
        descripcion="Real Decreto Legislativo 1/1993 del Impuesto sobre Transmisiones Patrimoniales y AJD",
        url="https://www.boe.es/buscar/act.php?id=BOE-A-1993-25359",
    ),
    FuenteModulo(
        identificador="LAU-29-1994",
        descripcion="Ley 29/1994 de Arrendamientos Urbanos",
        url="https://www.boe.es/buscar/act.php?id=BOE-A-1994-26003",
    ),
)


def _dec_opt(valor: Any) -> Decimal | None:
    if valor is None or valor == "":
        return None
    return Decimal(str(valor))


def _comparar_anuncios(args: Mapping[str, Any], ctx: ContextoModulo) -> ResultadoHerramienta:
    anuncios = args.get("anuncios")
    if not isinstance(anuncios, list) or not anuncios:
        return ResultadoHerramienta(
            contenido="Indica una lista no vacía en 'anuncios'.",
            resumen="sin anuncios",
            es_error=True,
        )

    operacion = str(args.get("operacion") or "alquiler").lower()
    validos, descartados = ranking_anuncios(
        [a for a in anuncios if isinstance(a, Mapping)],
        operacion="compra" if operacion == "compra" else "alquiler",
        descartar_bajos_interiores=bool(args.get("descartar_bajos_interiores", True)),
        precio_max_eur=_dec_opt(args.get("precio_max_eur") or ctx.perfil.get("inmobiliario_presupuesto_max_eur")),
        superficie_min_m2=_dec_opt(args.get("superficie_min_m2") or ctx.perfil.get("inmobiliario_superficie_min_m2")),
        tiempo_max_trabajo_min=_dec_opt(
            args.get("tiempo_max_trabajo_min") or ctx.perfil.get("inmobiliario_tiempo_max_trabajo_min")
        ),
        ingresos_netos_mes_eur=_dec_opt(args.get("ingresos_netos_mes_eur")),
        eur_m2_referencia_zona=_dec_opt(args.get("eur_m2_referencia_zona")),
        comunidad_autonoma=str(args.get("comunidad_autonoma") or "madrid"),
        ahorro_aportado_eur=_dec_opt(args.get("ahorro_aportado_eur")) or Decimal("0"),
    )

    cifras: list[CifraHerramienta] = []
    lineas = [
        f"Evaluados {len(anuncios)} inmueble(s) ({operacion}): "
        f"{len(validos)} seleccionado(s) y {len(descartados)} descartado(s)."
    ]
    for pos, ev in enumerate(validos[:10], start=1):
        esfuerzo_txt = f", esfuerzo {ev.ratio_esfuerzo_pct} %" if ev.ratio_esfuerzo_pct is not None else ""
        lineas.append(
            f"{pos}. {ev.titulo} [{ev.anuncio_id}]: nota {ev.puntuacion}/100 | "
            f"{ev.cuota_mensual_eur} EUR/mes | {ev.superficie_m2} m2 ({ev.eur_m2} EUR/m2) | "
            f"trayecto {ev.minutos_trabajo} min{esfuerzo_txt}"
        )
        if pos <= 3:
            cifras.extend(
                [
                    CifraHerramienta(
                        concepto=f"{ev.titulo[:40]} cuota/renta",
                        valor=ev.cuota_mensual_eur,
                        unidad="EUR/mes",
                    ),
                    CifraHerramienta(
                        concepto=f"{ev.titulo[:40]} precio unitario",
                        valor=ev.eur_m2,
                        unidad="EUR/m2",
                    ),
                    CifraHerramienta(
                        concepto=f"{ev.titulo[:40]} trayecto trabajo",
                        valor=ev.minutos_trabajo,
                        unidad="min",
                    ),
                ]
            )
    if descartados:
        lineas.append("\nDescartados automáticamente:")
        for d in descartados[:10]:
            lineas.append(f"- {d.titulo} [{d.anuncio_id}]: {'; '.join(d.motivos_descarte)}")

    return ResultadoHerramienta(
        contenido="\n".join(lineas),
        resumen=f"Ranking inmobiliario: {len(validos)} apto(s), {len(descartados)} descartado(s)",
        cifras=tuple(cifras),
        citas=("LAU-29-1994" if operacion != "compra" else "LITP-RDL-1-1993",),
    )


def _coste_compra(args: Mapping[str, Any], _ctx: ContextoModulo) -> ResultadoHerramienta:
    precio = Decimal(str(args["precio_eur"]))
    m2 = max(Decimal("1"), Decimal(str(args.get("superficie_m2") or "1")))
    ccaa = str(args.get("comunidad_autonoma") or "madrid")
    obra_nueva = bool(args.get("obra_nueva", False))
    desglose = calcular_coste_compra(precio, comunidad_autonoma=ccaa, obra_nueva=obra_nueva)
    eur_m2 = (precio / m2).quantize(Decimal("0.01"))
    ev = evaluar_anuncio(
        {"id": "simulacion", "titulo": "Compra simulada", "precio_eur": precio, "superficie_m2": m2},
        operacion="compra",
        descartar_bajos_interiores=False,
        comunidad_autonoma=ccaa,
        ahorro_aportado_eur=Decimal(str(args.get("ahorro_aportado_eur") or "0")),
        tin_hipoteca_pct=Decimal(str(args.get("tin_hipoteca_pct") or "2.95")),
        plazo_hipoteca_anios=int(args.get("plazo_hipoteca_anios") or 30),
    )
    texto = (
        f"Coste total adquisición ({ccaa}, {'obra nueva' if obra_nueva else 'segunda mano'}): "
        f"{desglose['coste_total_eur']} EUR (precio {desglose['precio_eur']} EUR + impuestos {desglose['impuestos_eur']} EUR "
        f"+ notaría/registro/tasación {desglose['gastos_formalizacion_eur']} EUR). "
        f"Precio unitario: {eur_m2} EUR/m2. Cuota estimada: {ev.cuota_mensual_eur} EUR/mes."
    )
    return ResultadoHerramienta(
        contenido=texto,
        resumen=f"Coste total compra {desglose['coste_total_eur']} EUR",
        cifras=(
            CifraHerramienta(concepto="Coste total con impuestos y gastos", valor=desglose["coste_total_eur"], unidad="EUR"),
            CifraHerramienta(concepto="Impuestos de compra (ITP / IVA+AJD)", valor=desglose["impuestos_eur"], unidad="EUR"),
            CifraHerramienta(concepto="Precio por metro cuadrado", valor=eur_m2, unidad="EUR/m2"),
            CifraHerramienta(concepto="Cuota hipotecaria mensual estimada", valor=ev.cuota_mensual_eur, unidad="EUR/mes"),
        ),
        citas=("LITP-RDL-1-1993",),
    )


HERRAMIENTAS: tuple[HerramientaModulo, ...] = (
    HerramientaModulo(
        spec=ToolSpec(
            name="inmobiliario_comparar_anuncios",
            description=(
                "Filtra y puntúa una lista de anuncios de alquiler o compra aplicando exclusión de bajos interiores, "
                "tope de presupuesto, €/m², minutos de trayecto al trabajo y ratio de esfuerzo financiero."
            ),
            input_schema={
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "operacion": {"type": "string", "enum": ["alquiler", "compra"]},
                    "descartar_bajos_interiores": {"type": "boolean"},
                    "precio_max_eur": {"type": "number"},
                    "superficie_min_m2": {"type": "number"},
                    "tiempo_max_trabajo_min": {"type": "number"},
                    "ingresos_netos_mes_eur": {"type": "number"},
                    "eur_m2_referencia_zona": {"type": "number"},
                    "comunidad_autonoma": {"type": "string"},
                    "ahorro_aportado_eur": {"type": "number"},
                    "anuncios": {"type": "array", "items": {"type": "object"}},
                },
                "required": ["anuncios"],
            },
        ),
        ejecutar=_comparar_anuncios,
        efecto="lectura",
    ),
    HerramientaModulo(
        spec=ToolSpec(
            name="inmobiliario_calcular_coste_compra",
            description=(
                "Calcula el desembolso total de compraventa (ITP autonómico o IVA+AJD, notaría, registro, €/m² "
                "y cuota mensual) para una vivienda."
            ),
            input_schema={
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "precio_eur": {"type": "number"},
                    "superficie_m2": {"type": "number"},
                    "comunidad_autonoma": {"type": "string"},
                    "obra_nueva": {"type": "boolean"},
                    "ahorro_aportado_eur": {"type": "number"},
                    "tin_hipoteca_pct": {"type": "number"},
                    "plazo_hipoteca_anios": {"type": "integer"},
                },
                "required": ["precio_eur"],
            },
        ),
        ejecutar=_coste_compra,
        efecto="lectura",
    ),
)


class ModuloInmobiliario:
    clave = CLAVE
    nombre = "Vivienda e inmobiliario"
    descripcion = (
        "Busca, filtra y puntúa viviendas en alquiler o compra: calcula €/m², impuestos autonómicos (ITP, IVA+AJD), "
        "ratio de esfuerzo salarial, tiempos de desplazamiento y descarta anuncios que incumplen tus criterios."
    )
    instrucciones = (
        "Eres el especialista en Vivienda y Mercado Inmobiliario. Usa siempre tus herramientas deterministas para "
        "calcular €/m², impuestos de compra, esfuerzo mensual y ranking de anuncios. Respeta de forma estricta las "
        "exclusiones del usuario (como descartar bajos interiores o topes de minutos al trabajo) y pide datos a "
        "`hipoteca` o `fiscal` mediante `pedir_dato` cuando necesites afinar financiación o impacto tributario."
    )
    hechos = HECHOS
    herramientas = HERRAMIENTAS
    fuentes = FUENTES
    ganchos = Ganchos(
        capacidades=("documentos",),
        declaracion=Declaracion(
            capacidades=(
                "Comparar y puntuar decenas de anuncios de alquiler o compra descartando bajos interiores",
                "Calcular precio por metro cuadrado (EUR/m2), ITP/IVA+AJD autonómico y esfuerzo financiero mensual",
            ),
            ofrece=(
                DatoOfrecido(
                    nombre="coste_adquisicion_vivienda",
                    descripcion="Coste total de compra con impuestos autonómicos y €/m².",
                    origen="herramienta:inmobiliario_calcular_coste_compra",
                ),
            ),
            pide=(
                DatoPedido(
                    modulo="hipoteca",
                    dato="Condiciones y cuota hipotecaria actual o simulada del hogar",
                    para="Comparar cambio de vivienda o compra frente a alquiler",
                ),
                DatoPedido(
                    modulo="fiscal",
                    dato="Ingresos netos y deducciones autonómicas por alquiler o compra de vivienda habitual",
                    para="Ajustar el coste neto mensual real y el ratio de esfuerzo",
                ),
            ),
        )
    )

    def avisos(self, _contexto: ContextoModulo) -> list[AvisoModulo]:
        return []


MODULO = ModuloInmobiliario()

__all__ = ["CLAVE", "MODULO", "ModuloInmobiliario"]
