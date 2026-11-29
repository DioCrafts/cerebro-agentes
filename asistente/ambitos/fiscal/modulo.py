"""Peer domain module for Spanish taxes (`asistente.ambitos.fiscal.MODULO`).

Registered as an ordinary, switchable v2 `Modulo` alongside `salud`, `inmobiliario`, `luz`, `hipoteca`,
`ayudas`, `suscripciones`, and `caducidades`:
* `obligatorio = False` (no domain is privileged or forced on in the central brain);
* `agente.especialista = True`, `directas = ()` (runs via `EspecialistaDeModulo` like every peer domain);
* `hechos = HECHOS_FISCALES` (owns its IRPF/autónomos vocabulary instead of polluting `nucleo/`);
* `eventos.resolver_calendario` & `ids_calendario()` expose filing deadlines polymorphically to `nucleo/tareas`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date, timedelta
from functools import cached_property
from typing import Any

from asistente.ambitos.fiscal.avisos import TIPOS_EN_BANDEJA, ejecutar_para_caso, ejercicio_de_gemelo
from asistente.ambitos.fiscal.calculo.optimizador import detalle_a_texto
from asistente.ambitos.fiscal.especificaciones import AYUDA_REGISTRAR_HECHOS
from asistente.ambitos.fiscal.herramientas import HERRAMIENTAS, gemelo_desde_perfil
from asistente.ambitos.fiscal.profile import DETALLE_FACT_TYPES
from asistente.ambitos.fiscal.vocabulario import HECHOS_FISCALES
from asistente.nucleo.eventos.tipos import CAMBIO_NORMATIVO, FECHA_UMBRAL, NORMA_BOE, PERFIL_CAMBIADO
from asistente.nucleo.gemelo.modelo import GemeloDigital
from asistente.nucleo.modulos.contrato import AvisoModulo, ContextoModulo, FuenteModulo, HechoModulo, HerramientaModulo
from asistente.nucleo.modulos.ganchos import (
    DatoOfrecido,
    DatoPedido,
    Declaracion,
    Ganchos,
    GanchosAgente,
    GanchosBandeja,
    GanchosEventos,
)
from asistente.nucleo.proactive.store import NotificationStore

DIAS_AVISO_PLAZO = 30
EVENTOS = (PERFIL_CAMBIADO, FECHA_UMBRAL, NORMA_BOE, CAMBIO_NORMATIVO)


def resolver_calendario_fiscal(identificador: str, hechos: Mapping[str, Any], hoy: date) -> tuple[date | None, str]:
    """Resolve a filing deadline id polymorphically for `nucleo/tareas`."""
    from asistente.ambitos.fiscal.calculo.calendario import proximos_vencimientos

    for vencimiento in proximos_vencimientos(dict(hechos), hoy=hoy, dias=730):
        if vencimiento.id.startswith(f"{identificador}:") or vencimiento.id == identificador:
            nota = f"{vencimiento.titulo}: {vencimiento.fecha:%d/%m/%Y} ({vencimiento.referencia})."
            if not vencimiento.verificado:
                nota += " Fecha sin verificar: " + (vencimiento.nota or "compruébala en la orden de la campaña.")
            return vencimiento.fecha, nota[:500]
    return None, ""


def proxima_revision(gemelo: GemeloDigital, *, hoy: date) -> date | None:
    """Next day the tax jobs could write a new notice for `gemelo` without an external event."""
    from asistente.ambitos.fiscal.avisos import _CIERRE_EJERCICIO_ID, facts_de
    from asistente.ambitos.fiscal.calculo.calendario import proximos_vencimientos

    candidatos: list[date] = []
    for vencimiento in proximos_vencimientos(facts_de(gemelo), hoy=hoy, dias=400):
        if vencimiento.id.split(":", 1)[0] == _CIERRE_EJERCICIO_ID:
            continue
        entra = vencimiento.fecha - timedelta(days=DIAS_AVISO_PLAZO)
        if entra > hoy:
            candidatos.append(entra)
    inicio_plan = date(hoy.year, 10, 1)
    if ejercicio_de_gemelo(gemelo, defecto=hoy.year) == hoy.year and hoy < inicio_plan:
        candidatos.append(inicio_plan)
    return min(candidatos, default=None)


def al_evento_en_bandeja(evento: Any, gemelo: GemeloDigital, *, hoy: date, store: NotificationStore) -> int | None:
    """Match new BOE norms or consolidated law changes against `gemelo`."""
    tipo = getattr(evento, "tipo", None)
    if tipo == NORMA_BOE:
        from asistente.nucleo.proactive.novedades import Novedad, notificar_novedad

        novedad = Novedad.model_validate(evento.payload["novedad"])
        return int(notificar_novedad(novedad, [gemelo], store))
    if tipo == CAMBIO_NORMATIVO:
        from asistente.nucleo.proactive.impacto import CambioNormativo, notificar_cambio

        cambio = CambioNormativo.model_validate(evento.payload["cambio"])
        return int(notificar_cambio(cambio, [gemelo], store))
    return None


def _normalizador(nombre: str) -> Callable[[Any], str]:
    def normalizar(valor: Any) -> str:
        return detalle_a_texto(nombre, valor)

    return normalizar


class ModuloFiscal:
    clave = "fiscal"
    nombre = "Impuestos"
    descripcion = (
        "Impuestos de las personas en España: IRPF (cálculo, deducciones estatales y autonómicas, declaración "
        "conjunta, optimización antes de fin de año), autónomos (modelos 130 y 303), Sociedades, Patrimonio, "
        "Sucesiones y Donaciones, calendario fiscal y normativa, doctrina y jurisprudencia tributarias."
    )
    instrucciones = (
        "Eres el especialista fiscal del cerebro de agentes. Calcula siempre con las calculadoras deterministas y "
        "cita su resultado; nunca calcules impuestos de cabeza ni sumes ahorros calculados por separado."
    )
    hechos: Sequence[HechoModulo] = HECHOS_FISCALES
    herramientas: Sequence[HerramientaModulo] = HERRAMIENTAS

    def ids_calendario(self) -> frozenset[str]:
        from asistente.ambitos.fiscal.calculo.calendario import _load

        return frozenset(o.id for o in _load().obligaciones)

    @cached_property
    def ganchos(self) -> Ganchos:
        from asistente.conocimiento.citas_fiscales import FICHEROS_LEGALES

        return Ganchos(
            obligatorio=False,
            eventos=GanchosEventos(
                tipos=EVENTOS,
                hechos_leidos=("*",),
                resolver_calendario=resolver_calendario_fiscal,
            ),
            bandeja=GanchosBandeja(
                ejecutar=self.ejecutar_en_bandeja,
                tipos=TIPOS_EN_BANDEJA,
                otros_tipos=("cambio_normativo",),
                al_evento=al_evento_en_bandeja,
                proxima_revision=proxima_revision,
            ),
            agente=GanchosAgente(
                directas=(),
                especialista=True,
                ayuda_registrar_hechos=AYUDA_REGISTRAR_HECHOS,
                hechos_estructurados={nombre: _normalizador(nombre) for nombre in DETALLE_FACT_TYPES},
            ),
            ficheros_legales=tuple(FICHEROS_LEGALES),
            capacidades=("documentos.leer_campos", "investigacion"),
            fuentes_vigiladas_aparte=True,
            nombres_sin_prefijo=True,
            declaracion=Declaracion(
                capacidades=(
                    "Calcula IRPF, declaración conjunta, modelos 130 y 303, Sociedades, Patrimonio y Sucesiones y Donaciones con los parámetros del BOE.",
                    "Dice si hay obligación de declarar y propone el plan de fin de ejercicio.",
                    "Mantiene el calendario fiscal del usuario.",
                ),
                evaluacion="eval_data/modulos/fiscal.jsonl",
                ofrece=(
                    DatoOfrecido(
                        nombre="calendario",
                        descripcion="Obligaciones fiscales de los próximos 90 días.",
                        origen="herramienta:calendario_fiscal",
                        argumentos={"dias": 90},
                    ),
                ),
                pide=(
                    DatoPedido(
                        modulo="hipoteca",
                        dato="pagos_del_ejercicio",
                        para="Deducción transitoria por vivienda habitual adquirida antes de 2013.",
                    ),
                    DatoPedido(
                        modulo="ayudas",
                        dato="prestaciones",
                        para="Saber qué prestaciones públicas cobra o puede cobrar el hogar (rentas exentas y deducciones del art. 81 LIRPF).",
                    ),
                ),
            ),
        )

    @cached_property
    def fuentes(self) -> Sequence[FuenteModulo]:
        from asistente.conocimiento.fuentes import normas_de_parametros

        return tuple(
            FuenteModulo(
                identificador=norma.boe_id,
                descripcion=norma.norma,
                url=f"https://www.boe.es/buscar/act.php?id={norma.boe_id}",
            )
            for norma in normas_de_parametros()
        )

    def avisos(self, contexto: ContextoModulo) -> list[AvisoModulo]:
        gemelo = gemelo_desde_perfil(contexto.perfil, hoy=contexto.hoy, gemelo_id=contexto.case_id)
        store = NotificationStore(":memory:")
        try:
            ejecutar_para_caso(gemelo, hoy=contexto.hoy, store=store)
            notas = store.list(gemelo.gemelo_id)
        finally:
            store.close()
        return [
            AvisoModulo(
                clave=n.key,
                titulo=n.title,
                cuerpo=n.body,
                gravedad=n.severity,
                acciones=tuple(n.actions),
                fuentes=tuple(n.sources),
                importe=n.amount,
                vence=n.due_date,
                sustituye_prefijo=":".join(n.key.split(":")[:2]) + ":" if n.kind == "fin_de_ejercicio" else None,
            )
            for n in reversed(notas)
        ]

    def ejecutar_en_bandeja(self, gemelo: GemeloDigital, *, hoy: date, store: NotificationStore) -> dict[str, int]:
        return ejecutar_para_caso(gemelo, hoy=hoy, store=store)


MODULO = ModuloFiscal()

__all__ = [
    "DIAS_AVISO_PLAZO",
    "EVENTOS",
    "MODULO",
    "ModuloFiscal",
    "al_evento_en_bandeja",
    "proxima_revision",
    "resolver_calendario_fiscal",
]
