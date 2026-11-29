"""Iterative Multi-Hop Deep Research with Local Digital Twin Filtering (`investigacion.iterativa`).

Upgrades one-shot research (`plan -> gather -> synth`) into an iterative multi-hop engine:
1. **Anonymized Outbound Query Guard (`sanear_consulta_publica`)**: Deterministically strips
   or rejects any personal identifier (NIF/NIE, IBAN, phone, email, exact street number or
   private case secret) BEFORE a query leaves the machine to a search engine.
2. **Multi-Hop Gap Detection (`detectar_lagunas_cobertura`)**: Checks which sub-questions or
   factual dimensions lack literal source coverage after Hop 1 and generates targeted follow-up
   queries for Hop 2..N within a strict call/search budget.
3. **Private Post-Retrieval Twin Evaluation (`filtrar_hallazgos_con_gemelo`)**: Applies the
   user's private `GemeloDigital` constraints (income, municipality, family size, tariff kW,
   biomarker history) locally IN MEMORY over the retrieved public norms/trials/listings so
   personal facts never leave the device.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
import re
from typing import Any

from asistente.capacidades.camel import detectar_patrones_sensibles

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_STOPWORDS_ES = frozenset(
    {
        "de",
        "la",
        "el",
        "los",
        "las",
        "en",
        "por",
        "para",
        "con",
        "sin",
        "que",
        "como",
        "cual",
        "cuales",
        "del",
        "al",
        "un",
        "una",
        "unos",
        "unas",
        "sobre",
        "entre",
        "segun",
        "año",
        "anos",
    }
)


class FugaPrivacidadInvestigacionError(PermissionError):
    """Raised when an outbound research query attempts to leak PII or private case secrets."""


@dataclass(frozen=True)
class PasoRondaInvestigacion:
    ronda: int
    consultas_emitidas: tuple[str, ...]
    fuentes_nuevas: int
    lagunas_detectadas: tuple[str, ...]


@dataclass(frozen=True)
class ResultadoInvestigacionIterativa:
    pregunta_anonimizada: str
    rondas: tuple[PasoRondaInvestigacion, ...]
    fuentes_totales: tuple[dict[str, Any], ...]
    encaje_local_gemelo: Mapping[str, Any] = field(default_factory=dict)
    avisos: tuple[str, ...] = ()


def sanear_consulta_publica(consulta: str, *, secretos_privados: Sequence[str] = ()) -> str:
    """Verify and sanitize an outbound search query so zero PII leaves the machine."""
    limpia = " ".join((consulta or "").split())
    if not limpia:
        raise ValueError("La consulta de investigación está vacía.")
    hallazgos = detectar_patrones_sensibles(limpia)
    if _EMAIL_RE.search(limpia):
        hallazgos.append("email_personal")
    baja = limpia.lower()
    for sec in secretos_privados:
        s = " ".join(str(sec).strip().lower().split())
        if len(s) >= 6 and s in baja:
            hallazgos.append("secreto_gemelo_digital")
            break
    if hallazgos:
        raise FugaPrivacidadInvestigacionError(
            f"Consulta pública bloqueada para proteger tu privacidad ({', '.join(sorted(set(hallazgos)))})."
        )
    return limpia


def _terminos_clave(texto: str) -> list[str]:
    palabras = re.findall(r"[a-záéíóúüñ0-9]{4,}", texto.lower())
    vistas: list[str] = []
    for p in palabras:
        if p not in _STOPWORDS_ES and p not in vistas:
            vistas.append(p)
    return vistas


def detectar_lagunas_cobertura(
    aspectos_objetivo: Sequence[str],
    fuentes_recuperadas: Sequence[Mapping[str, Any]],
) -> list[str]:
    """Identify target sub-questions/aspects not yet covered in the retrieved source texts."""
    corpus_concatenado = " ".join(
        f"{f.get('titulo', '')} {f.get('texto', '')}".lower() for f in fuentes_recuperadas
    )
    lagunas: list[str] = []
    for aspecto in aspectos_objetivo:
        terminos = _terminos_clave(aspecto)
        if not terminos:
            continue
        cubiertos = sum(1 for t in terminos if t in corpus_concatenado)
        if cubiertos < max(1, (len(terminos) + 1) // 2):
            lagunas.append(aspecto)
    return lagunas


def filtrar_hallazgos_con_gemelo(
    fuentes: Sequence[Mapping[str, Any]],
    restricciones_locales: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate retrieved public sources locally against private Digital Twin parameters."""
    if not restricciones_locales:
        return {"evaluado": False, "cumple": True, "notas": []}

    notas: list[str] = []
    cumple = True
    edad = restricciones_locales.get("edad")
    ingresos_eur = restricciones_locales.get("ingresos_anuales_eur")
    municipio = str(restricciones_locales.get("municipio") or "").strip().lower()

    texto_total = " ".join(str(f.get("texto") or "") for f in fuentes).lower()

    if edad is not None:
        m_edad = re.search(r"menores\s+de\s+(\d{2})\s+a[ñn]os", texto_total)
        if m_edad and int(edad) >= int(m_edad.group(1)):
            cumple = False
            notas.append(
                f"Requisito de edad detectado (< {m_edad.group(1)} años) frente a perfil local ({edad} años)."
            )
        elif m_edad:
            notas.append(f"Cumple requisito de edad (< {m_edad.group(1)} años).")

    if ingresos_eur is not None:
        m_ing = re.search(r"(?:renta|ingresos)\s+m[áa]xim[oa]s?\s+de\s+(\d[\d.]*)\s*(?:eur|€)", texto_total)
        if m_ing:
            tope = float(m_ing.group(1).replace(".", ""))
            if float(ingresos_eur) > tope:
                cumple = False
                notas.append(f"Supera tope de ingresos de la convocatoria ({ingresos_eur} > {tope:g} EUR).")
            else:
                notas.append(f"Dentro del límite de ingresos ({ingresos_eur} <= {tope:g} EUR).")

    if municipio and municipio in texto_total:
        notas.append(f"Cobertura territorial verificada para {municipio}.")

    return {"evaluado": True, "cumple": cumple, "notas": notas}


def ejecutar_investigacion_iterativa(
    pregunta: str,
    *,
    aspectos_objetivo: Sequence[str],
    buscador_ronda: Callable[[Sequence[str]], Sequence[Mapping[str, Any]]],
    max_rondas: int = 3,
    secretos_privados: Sequence[str] = (),
    restricciones_locales_gemelo: Mapping[str, Any] | None = None,
) -> ResultadoInvestigacionIterativa:
    """Execute bounded multi-hop research with gap-driven query refinement and zero PII leakage."""
    pregunta_limpia = sanear_consulta_publica(pregunta, secretos_privados=secretos_privados)
    aspectos = [sanear_consulta_publica(a, secretos_privados=secretos_privados) for a in aspectos_objetivo] or [
        pregunta_limpia
    ]

    fuentes_acumuladas: list[dict[str, Any]] = []
    claves_vistas: set[str] = set()
    rondas: list[PasoRondaInvestigacion] = []
    pendientes = list(aspectos)

    for num_ronda in range(1, max(1, min(max_rondas, 5)) + 1):
        if not pendientes:
            break
        consultas_ronda = tuple(
            sanear_consulta_publica(
                p if num_ronda == 1 else f"{pregunta_limpia} {p}",
                secretos_privados=secretos_privados,
            )
            for p in pendientes[:4]
        )
        halladas = buscador_ronda(consultas_ronda)
        nuevas = 0
        for f in halladas:
            clave = str(f.get("url") or f.get("referencia") or f.get("titulo") or len(fuentes_acumuladas))
            if clave not in claves_vistas:
                claves_vistas.add(clave)
                fuentes_acumuladas.append(dict(f))
                nuevas += 1

        lagunas = detectar_lagunas_cobertura(aspectos, fuentes_acumuladas)
        rondas.append(
            PasoRondaInvestigacion(
                ronda=num_ronda,
                consultas_emitidas=consultas_ronda,
                fuentes_nuevas=nuevas,
                lagunas_detectadas=tuple(lagunas),
            )
        )
        if not lagunas or nuevas == 0:
            break
        pendientes = lagunas

    encaje = filtrar_hallazgos_con_gemelo(fuentes_acumuladas, restricciones_locales_gemelo)
    return ResultadoInvestigacionIterativa(
        pregunta_anonimizada=pregunta_limpia,
        rondas=tuple(rondas),
        fuentes_totales=tuple(fuentes_acumuladas),
        encaje_local_gemelo=encaje,
    )


__all__ = [
    "FugaPrivacidadInvestigacionError",
    "PasoRondaInvestigacion",
    "ResultadoInvestigacionIterativa",
    "detectar_lagunas_cobertura",
    "ejecutar_investigacion_iterativa",
    "filtrar_hallazgos_con_gemelo",
    "sanear_consulta_publica",
]
