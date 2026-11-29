"""Cross-Domain Strategic Council Bridge (`nucleo.consejo.puente_cerebro`).

Connects the multi-specialist `Cerebro` runtime (`InformeEspecialista`, `ArtefactoPizarra`,
and `GemeloDigital`) with the multi-perspective `Consejo` (`Deliberacion`) for high-stakes
life and household dilemmas («¿Compro esta vivienda amortizando inversiones, alquilo e
invierto, o renegocio mi hipoteca actual?», «¿Me compensa pasar de autónomo a SL teniendo
en cuenta patrimonio, vivienda y previsión?»):
* Builds a pseudonymized, domain-neutral `ExpedienteConsejo` from specialist reports and
  blackboard artifacts while deterministically excluding raw health vault secrets unless
  explicitly requested and consented.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import uuid4

from asistente.nucleo.cerebro.colaboracion.cifras import formatear_valor
from asistente.nucleo.cerebro.contrato import ArtefactoPizarra, Cifra, InformeEspecialista
from asistente.nucleo.consejo.contrato import ExpedienteConsejo, HechoExpediente, Opcion
from asistente.nucleo.gemelo.modelo import GemeloDigital

UMBRAL_IMPACTO_EUR_CONSEJO = 15_000.0


def _opciones_por_defecto(pregunta: str, opciones: Sequence[str] = ()) -> list[Opcion]:
    limpias = [" ".join(o.split())[:400] for o in opciones if len(" ".join(o.split())) >= 3]
    if len(limpias) >= 2:
        return [Opcion(id=f"o{idx}", descripcion=desc) for idx, desc in enumerate(limpias[:6], start=1)]
    baja = (pregunta or "").lower()
    if "comprar" in baja and "alquilar" in baja:
        return [
            Opcion(id="o1", descripcion="Comprar vivienda con la financiación evaluada"),
            Opcion(id="o2", descripcion="Mantener o iniciar alquiler e invertir la liquidez"),
        ]
    if "amortizar" in baja and "invertir" in baja:
        return [
            Opcion(id="o1", descripcion="Amortizar deuda hipotecaria anticipadamente"),
            Opcion(id="o2", descripcion="Mantener préstamo actual y destinar ahorro a inversión"),
        ]
    return [
        Opcion(id="o1", descripcion="Ejecutar el escenario principal propuesto"),
        Opcion(id="o2", descripcion="Mantener la situación actual o alternativa conservadora"),
    ]


def requiere_deliberacion_consejo(
    pregunta: str,
    informes: Sequence[InformeEspecialista],
    *,
    umbral_eur: float = UMBRAL_IMPACTO_EUR_CONSEJO,
) -> bool:
    """Heuristic + quantitative trigger for escalating a multi-domain dilemma to the Strategic Council."""
    ambitos_ok = {i.especialista for i in informes if i.estado == "ok"}
    if len(ambitos_ok) < 2:
        return False
    baja = (pregunta or "").lower()
    palabras_dilema = ("conviene", "compensa", "comprar o alquilar", "amortizar o invertir", "estrategia", "escenario")
    hay_dilema = any(p in baja for p in palabras_dilema)
    max_eur = max(
        (float(c.valor) for i in informes for c in i.cifras if c.unidad in {"EUR", "EUR/año"}),
        default=0.0,
    )
    return hay_dilema or max_eur >= umbral_eur


def construir_expediente_desde_informes(
    pregunta: str,
    informes: Sequence[InformeEspecialista],
    *,
    gemelo: GemeloDigital | None = None,
    artefactos: Sequence[ArtefactoPizarra] = (),
    opciones: Sequence[str] = (),
    incluir_salud: bool = False,
) -> ExpedienteConsejo:
    """Assemble a pseudonymized `ExpedienteConsejo` from specialist reports, blackboard artifacts & Digital Twin."""
    hechos: list[HechoExpediente] = []
    cifras: list[Cifra] = []
    fragment_ids: list[str] = []
    anonimizado: list[str] = []

    if not incluir_salud:
        anonimizado.append("boveda_salud")

    if gemelo is not None:
        ambitos_activos = [i.especialista for i in informes if i.estado == "ok"]
        lineas_gemelo = gemelo.resumen_para_cerebro(ambitos_activos)
        if lineas_gemelo:
            hechos.append(
                HechoExpediente(
                    clave="gemelo_resumen",
                    texto="; ".join(lineas_gemelo)[:600],
                    origen="expediente",
                    referencia=gemelo.gemelo_id[:120],
                )
            )
        if incluir_salud:
            entidades_salud = gemelo.entidades_para_dominio("salud", incluir_generales=False, consentimiento_salud=True)
            if entidades_salud:
                hechos.append(
                    HechoExpediente(
                        clave="gemelo_entidades_salud",
                        texto=", ".join(e.etiqueta for e in entidades_salud)[:600],
                        origen="expediente",
                        referencia="boveda_salud",
                    )
                )

    for inf in informes:
        if inf.especialista == "salud" and not incluir_salud:
            continue
        if inf.estado != "ok":
            continue
        cifras_txt = "; ".join(
            f"{c.concepto}: {c.literal or formatear_valor(c.valor, c.unidad)}" for c in inf.cifras[:10]
        )
        hechos.append(
            HechoExpediente(
                clave=f"informe_{inf.especialista}",
                texto=(cifras_txt or inf.texto)[:600],
                origen="especialista",
                referencia=inf.especialista,
            )
        )
        for c in inf.cifras:
            if len(cifras) < 200:
                cifras.append(c)
        for fid in inf.fragment_ids:
            if fid not in fragment_ids:
                fragment_ids.append(fid)

    for art in artefactos:
        if art.productor == "salud" and not incluir_salud:
            continue
        hechos.append(
            HechoExpediente(
                clave=f"artefacto_{art.clave_logica}_v{art.version}"[:80],
                texto=f"{art.titulo} ({art.esquema})"[:600],
                origen="especialista",
                referencia=art.productor,
            )
        )

    pregunta_limpia = " ".join((pregunta or "").split())[:1500]
    if len(pregunta_limpia) < 10:
        pregunta_limpia = f"Análisis estratégico: {pregunta_limpia}".ljust(10, ".")

    return ExpedienteConsejo(
        id=f"exp_cons_{uuid4().hex[:12]}",
        pregunta=pregunta_limpia,
        opciones=_opciones_por_defecto(pregunta_limpia, opciones),
        hechos=hechos[:80],
        cifras=cifras,
        fragment_ids=fragment_ids,
        anonimizado=anonimizado,
    )


__all__ = [
    "UMBRAL_IMPACTO_EUR_CONSEJO",
    "construir_expediente_desde_informes",
    "requiere_deliberacion_consejo",
]
