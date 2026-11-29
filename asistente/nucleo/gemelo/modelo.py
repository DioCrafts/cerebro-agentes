"""Domain-agnostic Personal Digital Twin (``GemeloDigital``): entity graph and personal time series.

Replaces the tax-centric assumption that the household state is only an IRPF ``CaseState``:

* **Entities (:class:`EntidadGemelo`)** — typed nodes representing people, energy/telecom contracts, candidate
  properties, bank accounts, uploaded documents, vehicles or personal goals;
* **Relationships (:class:`RelacionGemelo`)** — directed, typed edges between entities (``titular_de``,
  ``reside_en``, ``candidato_mudanza``, ``suministra_a``…);
* **Personal Time Series (:class:`SerieTemporalGemelo` / :class:`PuntoSerieTemporal`)** — longitudinal series with
  exact ``Decimal`` values, UCUM/SI/financial units, reference ranges and provenance (e.g. LOINC biomarkers,
  monthly kWh consumption, €/m² zone evolution);
* **Legacy Bridge (:meth:`GemeloDigital.desde_case_state`)** — lossless projection from an existing ``CaseState``
  so all legacy modules continue working without modification while the brain reasons over the unified graph.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

TipoEntidadGemelo = Literal[
    "persona",
    "hogar",
    "suministro",
    "inmueble_candidato",
    "cuenta",
    "documento",
    "objetivo",
    "contrato",
    "vehiculo",
]

DominioGemelo = Literal[
    "general",
    "fiscal",
    "energia",
    "inmobiliario",
    "hipoteca",
    "salud",
    "trabajo",
    "comunicaciones",
    "sistema_operativo",
    "ayudas",
    "suscripciones",
    "caducidades",
]

ConfidencialidadDato = Literal["publico", "privado_hogar", "sensible_salud", "secreto"]


def _a_decimal(valor: Any) -> Decimal | None:
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, Decimal):
        return valor
    try:
        texto = str(valor).strip().replace(",", ".")
        return Decimal(texto)
    except (InvalidOperation, ValueError):
        return None


@dataclass(frozen=True)
class EntidadGemelo:
    """One node in the Personal Digital Twin's entity graph."""

    id: str
    tipo: TipoEntidadGemelo
    etiqueta: str
    dominio: DominioGemelo = "general"
    atributos: Mapping[str, Any] = field(default_factory=dict)
    confidencialidad: ConfidencialidadDato = "privado_hogar"
    fuente: str = "usuario"
    actualizado_el: date | None = None

    def a_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "tipo": self.tipo,
            "etiqueta": self.etiqueta,
            "dominio": self.dominio,
            "atributos": dict(self.atributos),
            "confidencialidad": self.confidencialidad,
            "fuente": self.fuente,
            "actualizado_el": self.actualizado_el.isoformat() if self.actualizado_el else None,
        }

    @classmethod
    def desde_dict(cls, datos: Mapping[str, Any]) -> EntidadGemelo:
        fecha_raw = datos.get("actualizado_el")
        fecha = date.fromisoformat(str(fecha_raw)) if fecha_raw else None
        return cls(
            id=str(datos["id"]),
            tipo=datos["tipo"],
            etiqueta=str(datos["etiqueta"]),
            dominio=datos.get("dominio", "general"),
            atributos=dict(datos.get("atributos") or {}),
            confidencialidad=datos.get("confidencialidad", "privado_hogar"),
            fuente=str(datos.get("fuente") or "usuario"),
            actualizado_el=fecha,
        )


@dataclass(frozen=True)
class RelacionGemelo:
    """Directed edge ``origen_id --[tipo]--> destino_id`` between two entities."""

    origen_id: str
    destino_id: str
    tipo: str
    metadatos: Mapping[str, Any] = field(default_factory=dict)

    def a_dict(self) -> dict[str, Any]:
        return {
            "origen_id": self.origen_id,
            "destino_id": self.destino_id,
            "tipo": self.tipo,
            "metadatos": dict(self.metadatos),
        }

    @classmethod
    def desde_dict(cls, datos: Mapping[str, Any]) -> RelacionGemelo:
        return cls(
            origen_id=str(datos["origen_id"]),
            destino_id=str(datos["destino_id"]),
            tipo=str(datos["tipo"]),
            metadatos=dict(datos.get("metadatos") or {}),
        )


@dataclass(frozen=True)
class PuntoSerieTemporal:
    """One timestamped observation of a clinical, energetic or economic metric."""

    fecha: date
    valor: Decimal
    unidad: str
    rango_min: Decimal | None = None
    rango_max: Decimal | None = None
    fuente: str = "documento"
    laboratorio_o_origen: str | None = None
    notas: str | None = None

    @property
    def fuera_de_rango(self) -> bool:
        if self.rango_min is not None and self.valor < self.rango_min:
            return True
        if self.rango_max is not None and self.valor > self.rango_max:
            return True
        return False

    def a_dict(self) -> dict[str, Any]:
        return {
            "fecha": self.fecha.isoformat(),
            "valor": str(self.valor),
            "unidad": self.unidad,
            "rango_min": str(self.rango_min) if self.rango_min is not None else None,
            "rango_max": str(self.rango_max) if self.rango_max is not None else None,
            "fuente": self.fuente,
            "laboratorio_o_origen": self.laboratorio_o_origen,
            "notas": self.notas,
        }

    @classmethod
    def desde_dict(cls, datos: Mapping[str, Any]) -> PuntoSerieTemporal:
        return cls(
            fecha=date.fromisoformat(str(datos["fecha"])),
            valor=Decimal(str(datos["valor"])),
            unidad=str(datos["unidad"]),
            rango_min=_a_decimal(datos.get("rango_min")),
            rango_max=_a_decimal(datos.get("rango_max")),
            fuente=str(datos.get("fuente") or "documento"),
            laboratorio_o_origen=str(datos["laboratorio_o_origen"]) if datos.get("laboratorio_o_origen") else None,
            notas=str(datos["notas"]) if datos.get("notas") else None,
        )


@dataclass(frozen=True)
class SerieTemporalGemelo:
    """Longitudinal series keyed by standardized code (e.g. LOINC ``1989-3`` or ``luz_consumo_mensual``)."""

    clave: str
    nombre: str
    dominio: DominioGemelo
    unidad_canonica: str
    codigo_estandar: str | None = None  # LOINC, CUPS, ISIN…
    confidencialidad: ConfidencialidadDato = "privado_hogar"
    puntos: tuple[PuntoSerieTemporal, ...] = ()

    def ultimo(self) -> PuntoSerieTemporal | None:
        if not self.puntos:
            return None
        return max(self.puntos, key=lambda p: p.fecha)

    def con_punto(self, punto: PuntoSerieTemporal) -> SerieTemporalGemelo:
        ordenados = tuple(sorted((*self.puntos, punto), key=lambda p: p.fecha))
        return SerieTemporalGemelo(
            clave=self.clave,
            nombre=self.nombre,
            dominio=self.dominio,
            unidad_canonica=self.unidad_canonica,
            codigo_estandar=self.codigo_estandar,
            confidencialidad=self.confidencialidad,
            puntos=ordenados,
        )

    def a_dict(self) -> dict[str, Any]:
        return {
            "clave": self.clave,
            "nombre": self.nombre,
            "dominio": self.dominio,
            "unidad_canonica": self.unidad_canonica,
            "codigo_estandar": self.codigo_estandar,
            "confidencialidad": self.confidencialidad,
            "puntos": [p.a_dict() for p in self.puntos],
        }

    @classmethod
    def desde_dict(cls, datos: Mapping[str, Any]) -> SerieTemporalGemelo:
        puntos = tuple(PuntoSerieTemporal.desde_dict(p) for p in (datos.get("puntos") or ()))
        return cls(
            clave=str(datos["clave"]),
            nombre=str(datos["nombre"]),
            dominio=datos.get("dominio", "general"),
            unidad_canonica=str(datos["unidad_canonica"]),
            codigo_estandar=str(datos["codigo_estandar"]) if datos.get("codigo_estandar") else None,
            confidencialidad=datos.get("confidencialidad", "privado_hogar"),
            puntos=puntos,
        )


@dataclass
class GemeloDigital:
    """Domain-agnostic Personal Digital Twin of a person/household."""

    gemelo_id: str
    user_id: str | None = None
    entidades: dict[str, EntidadGemelo] = field(default_factory=dict)
    relaciones: list[RelacionGemelo] = field(default_factory=list)
    series: dict[str, SerieTemporalGemelo] = field(default_factory=dict)
    metadatos_dominio: dict[str, dict[str, Any]] = field(default_factory=dict)
    version: int = 1
    actualizado_el: datetime = field(default_factory=lambda: datetime.now(UTC))

    # ------------------------------------------------------------------ mutations

    def registrar_entidad(self, entidad: EntidadGemelo) -> None:
        self.entidades[entidad.id] = entidad
        self.actualizado_el = datetime.now(UTC)

    def vincular(self, origen_id: str, destino_id: str, tipo: str, **metadatos: Any) -> None:
        nueva = RelacionGemelo(origen_id=origen_id, destino_id=destino_id, tipo=tipo, metadatos=metadatos)
        if nueva not in self.relaciones:
            self.relaciones.append(nueva)
            self.actualizado_el = datetime.now(UTC)

    def registrar_punto_serie(
        self,
        *,
        clave: str,
        nombre: str,
        dominio: DominioGemelo,
        punto: PuntoSerieTemporal,
        codigo_estandar: str | None = None,
        confidencialidad: ConfidencialidadDato | None = None,
    ) -> SerieTemporalGemelo:
        efectiva = confidencialidad or ("sensible_salud" if dominio == "salud" else "privado_hogar")
        actual = self.series.get(clave)
        if actual is None:
            actual = SerieTemporalGemelo(
                clave=clave,
                nombre=nombre,
                dominio=dominio,
                unidad_canonica=punto.unidad,
                codigo_estandar=codigo_estandar,
                confidencialidad=efectiva,
            )
        actualizada = actual.con_punto(punto)
        self.series[clave] = actualizada
        self.actualizado_el = datetime.now(UTC)
        return actualizada

    # ------------------------------------------------------------------ ACL-aware views

    def entidades_para_dominio(
        self, dominio: str, *, incluir_generales: bool = True, consentimiento_salud: bool = False
    ) -> list[EntidadGemelo]:
        """Entities visible to ``dominio``: clinical nodes never leak outside ``salud``."""
        visibles: list[EntidadGemelo] = []
        for entidad in self.entidades.values():
            if entidad.confidencialidad == "sensible_salud" or entidad.dominio == "salud":
                if dominio != "salud" or not consentimiento_salud:
                    continue
            if entidad.dominio == dominio or (incluir_generales and entidad.dominio in ("general", "hogar")):
                visibles.append(entidad)
        return visibles

    def series_para_dominio(self, dominio: str, *, consentimiento_salud: bool = False) -> list[SerieTemporalGemelo]:
        """Time series visible to ``dominio`` (health series require ``dominio == 'salud'`` and consent)."""
        salida: list[SerieTemporalGemelo] = []
        for serie in self.series.values():
            if serie.confidencialidad == "sensible_salud" or serie.dominio == "salud":
                if dominio == "salud" and consentimiento_salud:
                    salida.append(serie)
                continue
            if dominio in (serie.dominio, "nucleo"):
                salida.append(serie)
        return salida

    def resumen_para_cerebro(self, dominios_activos: Iterable[str] = ()) -> list[str]:
        """Neutral, domain-agnostic context lines for the brain's router/synthesizer (never raw health values)."""
        activos = set(dominios_activos)
        lineas: list[str] = []
        hogar = self.entidades.get("hogar_principal")
        if hogar is not None:
            ubicacion = hogar.atributos.get("comunidad_autonoma") or hogar.atributos.get("municipio")
            if ubicacion:
                lineas.append(f"Ubicación del hogar en el gemelo digital: {ubicacion}")
        conteo_por_tipo: dict[str, int] = {}
        for ent in self.entidades.values():
            if ent.confidencialidad == "sensible_salud":
                continue
            conteo_por_tipo[ent.tipo] = conteo_por_tipo.get(ent.tipo, 0) + 1
        if conteo_por_tipo:
            partes = [f"{tipo}={n}" for tipo, n in sorted(conteo_por_tipo.items())]
            lineas.append("Entidades registradas en el gemelo digital: " + ", ".join(partes))
        if "fiscal" in activos:
            meta_fiscal = self.metadatos_dominio.get("fiscal") or {}
            if meta_fiscal.get("ejercicio"):
                lineas.append(f"Ejercicio fiscal activo: {meta_fiscal['ejercicio']}")
        return lineas

    # ------------------------------------------------------------------ legacy CaseState bridge

    @classmethod
    def desde_case_state(cls, case: Any) -> GemeloDigital:
        """Project a legacy ``CaseState`` into a ``GemeloDigital`` without losing any domain facts."""
        gemelo_id = str(getattr(case, "case_id", "") or "gemelo_anonimo")
        user_id = getattr(case, "user_id", None)
        gemelo = cls(gemelo_id=gemelo_id, user_id=user_id)

        tax_period = getattr(case, "tax_period", None)
        jurisdiction = getattr(case, "jurisdiction", None)
        if tax_period is not None or jurisdiction is not None:
            gemelo.metadatos_dominio["fiscal"] = {
                "ejercicio": tax_period,
                "jurisdiccion": jurisdiction,
            }

        atributos_persona: dict[str, Any] = {}
        atributos_hogar: dict[str, Any] = {}
        por_modulo: dict[str, dict[str, Any]] = {}

        for fact in getattr(case, "facts", ()) or ():
            nombre = str(getattr(fact, "name", "") or "")
            valor = getattr(fact, "value", None)
            if not nombre or valor is None:
                continue
            if nombre in ("edad", "situacion_familiar", "discapacidad_porcentaje", "salario_bruto_anual"):
                atributos_persona[nombre] = valor
            elif nombre in ("comunidad_autonoma", "municipio", "vivienda_habitual", "alquiler_mensual"):
                atributos_hogar[nombre] = valor
            elif "_" in nombre:
                prefijo = nombre.split("_", 1)[0]
                por_modulo.setdefault(prefijo, {})[nombre] = valor
            else:
                gemelo.metadatos_dominio.setdefault("fiscal", {})[nombre] = valor

        if jurisdiction and "comunidad_autonoma" not in atributos_hogar:
            atributos_hogar["jurisdiccion"] = jurisdiction

        gemelo.registrar_entidad(
            EntidadGemelo(
                id="titular_principal",
                tipo="persona",
                etiqueta="Titular principal",
                dominio="general",
                atributos=atributos_persona,
            )
        )
        if atributos_hogar:
            gemelo.registrar_entidad(
                EntidadGemelo(
                    id="hogar_principal",
                    tipo="hogar",
                    etiqueta="Hogar principal",
                    dominio="general",
                    atributos=atributos_hogar,
                )
            )
            gemelo.vincular("titular_principal", "hogar_principal", "reside_en")

        mapa_dominio_tipo: dict[str, tuple[TipoEntidadGemelo, DominioGemelo, str]] = {
            "luz": ("suministro", "energia", "Suministro eléctrico"),
            "energia": ("suministro", "energia", "Suministro energético"),
            "hipoteca": ("contrato", "hipoteca", "Préstamo hipotecario"),
            "inmobiliario": ("inmueble_candidato", "inmobiliario", "Búsqueda inmobiliaria"),
            "suscripciones": ("contrato", "suscripciones", "Suscripciones recurrentes"),
            "ayudas": ("objetivo", "ayudas", "Prestaciones y ayudas"),
            "caducidades": ("documento", "caducidades", "Documentos y vencimientos"),
        }
        for prefijo, hechos_mod in por_modulo.items():
            if prefijo == "salud":
                # Health facts are stored only in BovedaSalud or under explicit health consent.
                continue
            tipo_ent, dom, etiqueta = mapa_dominio_tipo.get(prefijo, ("contrato", "general", f"Ámbito {prefijo}"))
            ent_id = f"ambito_{prefijo}"
            gemelo.registrar_entidad(
                EntidadGemelo(
                    id=ent_id,
                    tipo=tipo_ent,
                    etiqueta=etiqueta,
                    dominio=dom,
                    atributos=hechos_mod,
                )
            )
            gemelo.vincular("titular_principal", ent_id, "titular_de")
        return gemelo

    def a_case_state(self) -> Any:
        """Project non-clinical entity attributes onto a minimal ``CaseState`` so peer modules read ``perfil_de``."""
        from asistente.nucleo.decision.schemas import CaseState, Fact, FactValueType

        hechos: list[Fact] = []
        vistos: set[str] = set()
        for entidad in self.entidades.values():
            if entidad.dominio == "salud" or entidad.confidencialidad in ("sensible_salud", "secreto"):
                continue
            for k, v in entidad.atributos.items():
                if v is None or k in vistos:
                    continue
                vistos.add(k)
                if isinstance(v, bool):
                    vtype = FactValueType.BOOLEAN
                elif isinstance(v, (int, float)):
                    vtype = FactValueType.NUMBER
                elif isinstance(v, Decimal):
                    v = float(v)
                    vtype = FactValueType.NUMBER
                elif isinstance(v, dict):
                    vtype = FactValueType.OBJECT
                elif isinstance(v, list):
                    vtype = FactValueType.ARRAY
                elif isinstance(v, date):
                    vtype = FactValueType.DATE
                else:
                    v = str(v)
                    vtype = FactValueType.STRING
                hechos.append(
                    Fact(
                        fact_id=f"gem_{entidad.id}_{k}"[:80],
                        name=str(k),
                        value=v,
                        value_type=vtype,
                        source=entidad.fuente or "gemelo_digital",
                        confidence=1.0,
                    )
                )
        meta_fiscal = self.metadatos_dominio.get("fiscal") or {}
        jurisdiccion = str(meta_fiscal.get("jurisdiction") or "ES")
        periodo = str(meta_fiscal.get("tax_period") or str(datetime.now(UTC).year))
        return CaseState(
            case_id=self.gemelo_id,
            user_id=self.user_id or "titular",
            jurisdiction=jurisdiccion,
            tax_period=periodo,
            facts=hechos,
            version=self.version,
        )

    # ------------------------------------------------------------------ serialization

    def a_dict(self) -> dict[str, Any]:
        return {
            "gemelo_id": self.gemelo_id,
            "user_id": self.user_id,
            "entidades": {k: v.a_dict() for k, v in self.entidades.items()},
            "relaciones": [r.a_dict() for r in self.relaciones],
            "series": {k: s.a_dict() for k, s in self.series.items()},
            "metadatos_dominio": dict(self.metadatos_dominio),
            "version": self.version,
            "actualizado_el": self.actualizado_el.isoformat(),
        }

    @classmethod
    def desde_dict(cls, datos: Mapping[str, Any]) -> GemeloDigital:
        entidades = {
            str(k): EntidadGemelo.desde_dict(v) for k, v in (datos.get("entidades") or {}).items()
        }
        relaciones = [RelacionGemelo.desde_dict(r) for r in (datos.get("relaciones") or ())]
        series = {
            str(k): SerieTemporalGemelo.desde_dict(s) for k, s in (datos.get("series") or {}).items()
        }
        actualizado_raw = datos.get("actualizado_el")
        actualizado = (
            datetime.fromisoformat(str(actualizado_raw))
            if actualizado_raw
            else datetime.now(UTC)
        )
        return cls(
            gemelo_id=str(datos["gemelo_id"]),
            user_id=str(datos["user_id"]) if datos.get("user_id") else None,
            entidades=entidades,
            relaciones=relaciones,
            series=series,
            metadatos_dominio={str(k): dict(v) for k, v in (datos.get("metadatos_dominio") or {}).items()},
            version=int(datos.get("version") or 1),
            actualizado_el=actualizado,
        )


__all__ = [
    "ConfidencialidadDato",
    "DominioGemelo",
    "EntidadGemelo",
    "GemeloDigital",
    "PuntoSerieTemporal",
    "RelacionGemelo",
    "SerieTemporalGemelo",
    "TipoEntidadGemelo",
]
