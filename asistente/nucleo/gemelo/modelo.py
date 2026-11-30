"""Domain-agnostic Personal Digital Twin (``GemeloDigital``): entity graph, personal time series, and facts.

Single canonical state representation across the entire platform (zero ``tax_period`` or ``jurisdiction``
root fields, zero legacy bridge methods):

* **Entities (:class:`EntidadGemelo`)** — typed nodes representing people, energy/telecom contracts, candidate
  properties, bank accounts, uploaded documents, vehicles or personal goals;
* **Relationships (:class:`RelacionGemelo`)** — directed, typed edges between entities (``titular_de``,
  ``reside_en``, ``candidato_mudanza``, ``suministra_a``…);
* **Personal Time Series (:class:`SerieTemporalGemelo` / :class:`PuntoSerieTemporal`)** — longitudinal series with
  exact ``Decimal`` values, UCUM/SI/financial units, reference ranges and provenance (e.g. LOINC biomarkers,
  monthly kWh consumption, €/m² zone evolution);
* **Provenance Facts & Question Bookkeeping** — typed ``Fact``, ``MissingFact`` and ``ObligationCandidate`` lists
  kept synchronized with ``entidades`` and ``metadatos_dominio`` without any tax-centric root fields.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import copy
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
import json
from typing import Any, Literal

from collections.abc import Callable
from asistente.nucleo.decision.schemas import (
    SCHEMA_VERSION,
    EstadoExpediente,
    Fact,
    FactValueType,
    MissingFact,
    ObligationCandidate,
)
from asistente.nucleo.gemelo.evsi import (
    PreguntaOptimaEVSI,
    VariableIncierta,
    ordenar_preguntas_por_evsi,
)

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
    codigo_estandar: str | None = None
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


_MAPA_DOMINIO_PREFIJO: dict[str, tuple[TipoEntidadGemelo, DominioGemelo, str]] = {
    "luz": ("suministro", "energia", "Suministro eléctrico"),
    "energia": ("suministro", "energia", "Suministro energético"),
    "hipoteca": ("contrato", "hipoteca", "Préstamo hipotecario"),
    "inmobiliario": ("inmueble_candidato", "inmobiliario", "Búsqueda inmobiliaria"),
    "suscripciones": ("contrato", "suscripciones", "Suscripciones recurrentes"),
    "ayudas": ("objetivo", "ayudas", "Prestaciones y ayudas"),
    "caducidades": ("documento", "caducidades", "Documentos y vencimientos"),
}


def _inferir_tipo_hecho(valor: Any) -> tuple[Any, FactValueType]:
    if isinstance(valor, bool):
        return valor, FactValueType.BOOLEAN
    if isinstance(valor, Decimal):
        return float(valor), FactValueType.NUMBER
    if isinstance(valor, (int, float)):
        return valor, FactValueType.NUMBER
    if isinstance(valor, dict):
        return valor, FactValueType.OBJECT
    if isinstance(valor, list):
        return valor, FactValueType.ARRAY
    if isinstance(valor, date) and not isinstance(valor, datetime):
        return valor, FactValueType.DATE
    return str(valor), FactValueType.STRING


@dataclass
class GemeloDigital:
    """Domain-agnostic Personal Digital Twin of a person/household."""

    gemelo_id: str
    user_id: str | None = None
    status: EstadoExpediente = EstadoExpediente.OPEN
    schema_version: str = SCHEMA_VERSION
    entidades: dict[str, EntidadGemelo] = field(default_factory=dict)
    relaciones: list[RelacionGemelo] = field(default_factory=list)
    series: dict[str, SerieTemporalGemelo] = field(default_factory=dict)
    metadatos_dominio: dict[str, dict[str, Any]] = field(default_factory=dict)
    facts: list[Fact] = field(default_factory=list)
    missing_facts: list[MissingFact] = field(default_factory=list)
    incertidumbres: list[VariableIncierta] = field(default_factory=list)
    asked_facts: list[str] = field(default_factory=list)
    ask_counts: dict[str, int] = field(default_factory=dict)
    gave_up_facts: list[str] = field(default_factory=list)
    obligation_candidates: list[ObligationCandidate] = field(default_factory=list)
    version: int = 0
    creado_el: datetime = field(default_factory=lambda: datetime.now(UTC))
    actualizado_el: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if isinstance(self.status, str) and not isinstance(self.status, EstadoExpediente):
            self.status = EstadoExpediente(self.status)
        if self.facts:
            self._proyectar_hechos_a_grafo(self.facts)

    @property
    def id(self) -> str:
        return self.gemelo_id

    @property
    def created_at(self) -> datetime:
        return self.creado_el

    @property
    def updated_at(self) -> datetime:
        return self.actualizado_el

    # ------------------------------------------------------------------ domain metadata (agnostic)

    def obtener_metadato_dominio(self, dominio: str, clave: str, defecto: Any = None) -> Any:
        return (self.metadatos_dominio.get(dominio) or {}).get(clave, defecto)

    def fijar_metadato_dominio(self, dominio: str, clave: str, valor: Any) -> None:
        bloque = dict(self.metadatos_dominio.get(dominio) or {})
        bloque[clave] = valor
        self.metadatos_dominio[dominio] = bloque
        self.actualizado_el = datetime.now(UTC)

    # ------------------------------------------------------------------ graph mutations

    def registrar_entidad(self, entidad: EntidadGemelo) -> None:
        self.entidades[entidad.id] = entidad
        if entidad.dominio != "salud" and entidad.confidencialidad not in ("sensible_salud", "secreto"):
            por_nombre = {f.name: f for f in self.facts}
            for k, v in entidad.atributos.items():
                if v is None:
                    continue
                val_norm, vtype = _inferir_tipo_hecho(v)
                por_nombre[str(k)] = Fact(
                    fact_id=f"gem_{entidad.id}_{k}"[:80],
                    name=str(k),
                    value=val_norm,
                    value_type=vtype,
                    source=entidad.fuente or "gemelo_digital",
                    confidence=1.0,
                )
            self.facts = list(por_nombre.values())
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

    def _proyectar_hechos_a_grafo(self, hechos: Sequence[Fact]) -> None:
        """Project ``hechos`` (the twin's whole fact list) onto its general entities and ``hechos_dominio``.

        The projection is derived data: a fact that is no longer in ``hechos`` (the user deleted it) leaves every
        place it was projected to, or ``hechos_planos`` and the profile would still serve it.
        """
        self._retirar_proyecciones_sin_hecho({f.name for f in hechos})
        atributos_persona = dict(
            self.entidades["titular_principal"].atributos if "titular_principal" in self.entidades else {}
        )
        atributos_hogar = dict(
            self.entidades["hogar_principal"].atributos if "hogar_principal" in self.entidades else {}
        )
        por_prefijo: dict[str, dict[str, Any]] = {}

        for fact in hechos:
            nombre = fact.name
            valor = fact.value
            if nombre in ("edad", "estado_civil", "situacion_familiar", "discapacidad_porcentaje", "salario_bruto_anual"):
                atributos_persona[nombre] = valor
            elif nombre in ("comunidad_autonoma", "municipio", "vivienda_habitual", "alquiler_mensual", "num_descendientes"):
                atributos_hogar[nombre] = valor
            elif "_" in nombre and nombre.split("_", 1)[0] in _MAPA_DOMINIO_PREFIJO:
                pref = nombre.split("_", 1)[0]
                por_prefijo.setdefault(pref, {})[nombre] = valor
            else:
                self.metadatos_dominio.setdefault("hechos_dominio", {})[nombre] = valor

        if atributos_persona:
            self.entidades["titular_principal"] = EntidadGemelo(
                id="titular_principal",
                tipo="persona",
                etiqueta="Titular principal",
                dominio="general",
                atributos=atributos_persona,
            )
        if atributos_hogar:
            self.entidades["hogar_principal"] = EntidadGemelo(
                id="hogar_principal",
                tipo="hogar",
                etiqueta="Hogar principal",
                dominio="general",
                atributos=atributos_hogar,
            )
            if "titular_principal" in self.entidades:
                self.vincular("titular_principal", "hogar_principal", "reside_en")

        for pref, datos_pref in por_prefijo.items():
            tipo_ent, dom, etiq = _MAPA_DOMINIO_PREFIJO[pref]
            ent_id = f"ambito_{pref}"
            prev_atrib = dict(self.entidades[ent_id].atributos) if ent_id in self.entidades else {}
            prev_atrib.update(datos_pref)
            self.entidades[ent_id] = EntidadGemelo(
                id=ent_id,
                tipo=tipo_ent,
                etiqueta=etiq,
                dominio=dom,
                atributos=prev_atrib,
            )

    def _retirar_proyecciones_sin_hecho(self, nombres: set[str]) -> None:
        proyectadas = ("titular_principal", "hogar_principal", *(f"ambito_{p}" for p in _MAPA_DOMINIO_PREFIJO))
        for ent_id in proyectadas:
            entidad = self.entidades.get(ent_id)
            if entidad is None:
                continue
            atributos = {k: v for k, v in entidad.atributos.items() if k in nombres}
            if len(atributos) == len(entidad.atributos):
                continue
            if atributos:
                self.entidades[ent_id] = replace(entidad, atributos=atributos)
            else:
                del self.entidades[ent_id]
                self.relaciones = [r for r in self.relaciones if ent_id not in (r.origen_id, r.destino_id)]
        sueltos = self.metadatos_dominio.get("hechos_dominio")
        if sueltos:
            self.metadatos_dominio["hechos_dominio"] = {k: v for k, v in sueltos.items() if k in nombres}

    def hechos_planos(self) -> dict[str, Any]:
        """Non-clinical attributes merged from ``entidades`` and ``facts``."""
        salida: dict[str, Any] = {}
        for ent in self.entidades.values():
            if ent.dominio == "salud" or ent.confidencialidad in ("sensible_salud", "secreto"):
                continue
            for k, v in ent.atributos.items():
                if v is not None:
                    salida[str(k)] = v
        for fact in self.facts:
            salida[fact.name] = fact.value
        return salida

    def preguntas_activas_evsi(
        self,
        evaluador_perdida_euros: Callable[[dict[str, Any]], tuple[Decimal, Decimal]],
    ) -> list[PreguntaOptimaEVSI]:
        """Rank unobserved household uncertainties strictly by Expected Value of Sample Information in Euros."""
        conocidos = self.hechos_planos()
        pendientes = [
            v for v in self.incertidumbres if v.clave_hecho not in self.gave_up_facts
        ]
        return ordenar_preguntas_por_evsi(pendientes, conocidos, evaluador_perdida_euros)

    def model_copy(self, *, update: Mapping[str, Any] | None = None, deep: bool = False) -> GemeloDigital:
        """Return an updated copy (compatible with immutable turn pipelines)."""
        base = self.a_dict()
        copia = GemeloDigital.desde_dict(copy.deepcopy(base) if deep else base)
        if update:
            for k, v in update.items():
                if k == "updated_at":
                    copia.actualizado_el = v
                elif k == "created_at":
                    copia.creado_el = v
                elif hasattr(copia, k):
                    setattr(copia, k, v)
            if "facts" in update:
                copia._proyectar_hechos_a_grafo(copia.facts)
        return copia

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
        for dom in sorted(activos):
            meta_dom = self.metadatos_dominio.get(dom) or {}
            if dom == "fiscal" and meta_dom.get("ejercicio"):
                lineas.append(f"Ejercicio fiscal activo: {meta_dom['ejercicio']}")
        return lineas

    # ------------------------------------------------------------------ serialization

    def a_dict(self) -> dict[str, Any]:
        estado_val = self.status.value if isinstance(self.status, EstadoExpediente) else str(self.status)
        return {
            "gemelo_id": self.gemelo_id,
            "user_id": self.user_id,
            "status": estado_val,
            "schema_version": self.schema_version,
            "entidades": {k: v.a_dict() for k, v in self.entidades.items()},
            "relaciones": [r.a_dict() for r in self.relaciones],
            "series": {k: s.a_dict() for k, s in self.series.items()},
            "metadatos_dominio": {k: dict(v) for k, v in self.metadatos_dominio.items()},
            "facts": [f.model_dump(mode="json") for f in self.facts],
            "missing_facts": [m.model_dump(mode="json") for m in self.missing_facts],
            "asked_facts": list(self.asked_facts),
            "ask_counts": dict(self.ask_counts),
            "gave_up_facts": list(self.gave_up_facts),
            "obligation_candidates": [o.model_dump(mode="json") for o in self.obligation_candidates],
            "version": self.version,
            "creado_el": self.creado_el.isoformat(),
            "actualizado_el": self.actualizado_el.isoformat(),
        }

    def model_dump(self, *, mode: str = "python") -> dict[str, Any]:
        return self.a_dict()

    def model_dump_json(self) -> str:
        return json.dumps(self.a_dict(), ensure_ascii=False, sort_keys=True, default=str)

    @classmethod
    def desde_dict(cls, datos: Mapping[str, Any]) -> GemeloDigital:
        entidades = {
            str(k): EntidadGemelo.desde_dict(v) for k, v in (datos.get("entidades") or {}).items()
        }
        relaciones = [RelacionGemelo.desde_dict(r) for r in (datos.get("relaciones") or ())]
        series = {
            str(k): SerieTemporalGemelo.desde_dict(s) for k, s in (datos.get("series") or {}).items()
        }
        facts = [
            f if isinstance(f, Fact) else Fact.model_validate(f)
            for f in (datos.get("facts") or ())
        ]
        missing = [
            m if isinstance(m, MissingFact) else MissingFact.model_validate(m)
            for m in (datos.get("missing_facts") or ())
        ]
        obligations = [
            o if isinstance(o, ObligationCandidate) else ObligationCandidate.model_validate(o)
            for o in (datos.get("obligation_candidates") or ())
        ]
        creado_raw = datos.get("creado_el") or datos.get("created_at")
        actualizado_raw = datos.get("actualizado_el") or datos.get("updated_at")
        ahora = datetime.now(UTC)
        creado = datetime.fromisoformat(str(creado_raw)) if creado_raw else ahora
        actualizado = datetime.fromisoformat(str(actualizado_raw)) if actualizado_raw else ahora
        estado_raw = datos.get("status", EstadoExpediente.OPEN)
        estado = estado_raw if isinstance(estado_raw, EstadoExpediente) else EstadoExpediente(str(estado_raw))
        return cls(
            gemelo_id=str(datos["gemelo_id"]),
            user_id=str(datos["user_id"]) if datos.get("user_id") else None,
            status=estado,
            schema_version=str(datos.get("schema_version") or SCHEMA_VERSION),
            entidades=entidades,
            relaciones=relaciones,
            series=series,
            metadatos_dominio={str(k): dict(v) for k, v in (datos.get("metadatos_dominio") or {}).items()},
            facts=facts,
            missing_facts=missing,
            asked_facts=[str(x) for x in (datos.get("asked_facts") or ())],
            ask_counts={str(k): int(v) for k, v in (datos.get("ask_counts") or {}).items()},
            gave_up_facts=[str(x) for x in (datos.get("gave_up_facts") or ())],
            obligation_candidates=obligations,
            version=int(datos.get("version") or 0),
            creado_el=creado,
            actualizado_el=actualizado,
        )

    @classmethod
    def model_validate(cls, datos: Any) -> GemeloDigital:
        if isinstance(datos, cls):
            return datos
        if isinstance(datos, Mapping):
            return cls.desde_dict(datos)
        raise TypeError(f"No se puede validar GemeloDigital desde {type(datos).__name__}")

    @classmethod
    def model_validate_json(cls, raw: str | bytes) -> GemeloDigital:
        texto = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        return cls.desde_dict(json.loads(texto))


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
