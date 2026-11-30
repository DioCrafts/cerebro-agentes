"""Neuro-symbolic Provenance Graph for deterministic figures (``{{cifra:<id_cifra>}}``).

Instead of relying exclusively on post-hoc regex heuristics over free-form prose, deterministic tools emit typed
:class:`TrazaProcedenciaCifra` nodes registered in a per-turn :class:`GrafoProcedenciaCifras` DAG. Each node carries:

* ``id_cifra`` — canonical deterministic identifier (e.g. ``irpf_2025.cuota_diferencial``);
* ``token`` — ``{{cifra:irpf_2025.cuota_diferencial}}``;
* ``formula`` — exact algebraic expression evaluated by Python code;
* ``casilla_aeat`` — official AEAT form box (e.g. ``Modelo 100 · Casilla [0670]``), when applicable;
* ``articulo_boe`` & ``boe_id`` — statutory basis in force;
* ``entradas`` & ``depende_de`` — upstream inputs and parent ``id_cifra`` edges in the provenance DAG.

The synthesizer writes ``{{cifra:<id_cifra>}}`` tokens (or fills verified templates). :func:`verificar_respuesta_neurosimbolica`
resolves all tokens deterministically and rejects both unknown tokens and any raw un-tokenized arithmetic figure not
present in the user's own words or cited statutory literals — making arithmetic hallucination structurally impossible.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from asistente.nucleo.cerebro.colaboracion.cifras import (
    coincide,
    escanear,
    formatear_valor,
    numeros_de,
    numeros_en_letras,
    unidades_compatibles,
)
from asistente.nucleo.cerebro.contrato import Cifra, Unidad

_ID_CIFRA_RE = r"^[a-z][a-z0-9_]{1,40}(?:\.[a-z0-9_]{1,50})+$"
TOKEN_CIFRA_RE = re.compile(r"\{\{\s*cifra\s*:\s*([a-zA-Z0-9_.-]+)\s*\}\}")


class TrazaProcedenciaCifra(BaseModel):
    """Typed provenance node produced by a deterministic calculation tool."""

    model_config = ConfigDict(extra="forbid")

    id_cifra: str = Field(pattern=_ID_CIFRA_RE)
    especialista: str = Field(min_length=2, max_length=32)
    herramienta: str = Field(min_length=2, max_length=80)
    concepto: str = Field(min_length=1, max_length=200)
    valor: Decimal
    unidad: Unidad | None = "EUR"
    literal: str = Field(default="", max_length=80)
    ejercicio: int | None = Field(default=None, ge=1990, le=2100)
    formula: str = Field(min_length=1, max_length=500)
    casilla_aeat: str | None = Field(default=None, max_length=80)
    articulo_boe: str = Field(min_length=1, max_length=160)
    boe_id: str | None = Field(default=None, max_length=40)
    fragment_id: str | None = None
    entradas: dict[str, str] = Field(default_factory=dict)
    depende_de: list[str] = Field(default_factory=list)

    @property
    def token(self) -> str:
        return f"{{{{cifra:{self.id_cifra}}}}}"

    @property
    def texto_formateado(self) -> str:
        return self.literal or formatear_valor(self.valor, self.unidad)

    def como_cifra(self, cid: str) -> Cifra:
        """Project this provenance node onto the collaboration runtime's ``Cifra`` contract."""
        return Cifra(
            id=cid,
            id_cifra=self.id_cifra,
            especialista=self.especialista,
            concepto=self.concepto,
            valor=self.valor,
            unidad=self.unidad,
            fragment_id=self.fragment_id,
            herramienta=self.herramienta,
            ejercicio=self.ejercicio,
            literal=self.texto_formateado,
            formula=self.formula,
            casilla_aeat=self.casilla_aeat,
            articulo_boe=self.articulo_boe,
        )


class ResultadoVerificacionProcedencia(BaseModel):
    """Outcome of neuro-symbolic token resolution and raw-figure blocking."""

    model_config = ConfigDict(extra="forbid")

    texto_expandido: str
    tokens_resueltos: list[str] = Field(default_factory=list)
    tokens_inexistentes: list[str] = Field(default_factory=list)
    cifras_no_tokenizadas: list[str] = Field(default_factory=list)
    nodos_usados: dict[str, TrazaProcedenciaCifra] = Field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.tokens_inexistentes and not self.cifras_no_tokenizadas


class GrafoProcedenciaCifras:
    """Acyclic Provenance Graph (DAG) of all deterministic figures computed during a turn."""

    def __init__(self) -> None:
        self._nodos: dict[str, TrazaProcedenciaCifra] = {}

    def registrar(self, nodo: TrazaProcedenciaCifra) -> TrazaProcedenciaCifra:
        for padre in nodo.depende_de:
            if padre == nodo.id_cifra:
                raise ValueError(f"El nodo {nodo.id_cifra} no puede depender de sí mismo.")
            if padre in self._nodos and self._alcanza(padre, nodo.id_cifra):
                raise ValueError(f"Ciclo detectado en el grafo de procedencia entre {nodo.id_cifra} y {padre}.")
        self._nodos[nodo.id_cifra] = nodo
        return nodo

    def _alcanza(self, origen: str, destino: str) -> bool:
        visitados: set[str] = set()
        pila = [origen]
        while pila:
            actual = pila.pop()
            if actual == destino:
                return True
            if actual in visitados:
                continue
            visitados.add(actual)
            nodo = self._nodos.get(actual)
            if nodo is not None:
                pila.extend(nodo.depende_de)
        return False

    def obtener(self, id_cifra: str) -> TrazaProcedenciaCifra | None:
        return self._nodos.get(id_cifra)

    def todos(self) -> list[TrazaProcedenciaCifra]:
        return list(self._nodos.values())

    def ascendencia(self, id_cifra: str) -> list[TrazaProcedenciaCifra]:
        """Topological upstream lineage of ``id_cifra`` (including itself last)."""
        orden: list[TrazaProcedenciaCifra] = []
        visitados: set[str] = set()

        def visitar(clave: str) -> None:
            if clave in visitados:
                return
            visitados.add(clave)
            nodo = self._nodos.get(clave)
            if nodo is None:
                return
            for padre in nodo.depende_de:
                visitar(padre)
            orden.append(nodo)

        visitar(id_cifra)
        return orden

    def como_bloque_prompt(self) -> str:
        """Render the token table injected into the synthesizer's system prompt."""
        if not self._nodos:
            return ""
        lineas = [
            "<grafo_procedencia_cifras>",
            "REGLA NEURO-SIMBÓLICA ESTRICTA: Prohibido escribir importes calculados en texto libre o hacer cuentas.",
            "Inserta SIEMPRE el token exacto {{cifra:<id_cifra>}} donde deba aparecer el importe:",
        ]
        for n in self._nodos.values():
            casilla = f" | {n.casilla_aeat}" if n.casilla_aeat else ""
            lineas.append(
                f"- {n.token} → {n.concepto} ({n.texto_formateado}{casilla} · {n.articulo_boe})"
            )
        lineas.append("</grafo_procedencia_cifras>")
        return "\n".join(lineas)

    def como_diccionario_ui(self, solo_ids: Sequence[str] | None = None) -> dict[str, dict[str, Any]]:
        """Serialize provenance subgraph (including upstream parents) for interactive UI popovers."""
        claves: set[str] = set()
        objetivo = solo_ids if solo_ids is not None else list(self._nodos)
        for cid in objetivo:
            for anc in self.ascendencia(cid):
                claves.add(anc.id_cifra)
        return {
            cid: {
                **self._nodos[cid].model_dump(mode="json"),
                "token": self._nodos[cid].token,
                "literal": self._nodos[cid].texto_formateado,
            }
            for cid in claves
            if cid in self._nodos
        }


def verificar_respuesta_neurosimbolica(
    respuesta: str,
    grafo: GrafoProcedenciaCifras,
    *,
    textos_usuario: Sequence[str] = (),
    textos_fuentes_citadas: Sequence[str] = (),
) -> ResultadoVerificacionProcedencia:
    """Verify a synthesized answer with ``{{cifra:<id_cifra>}}`` tokens.

    1. Every ``{{cifra:<id_cifra>}}`` must exist in ``grafo``.
    2. Outside ``{{cifra:...}}`` tokens, NO figure is allowed unless it literally comes from ``textos_usuario`` or
       ``textos_fuentes_citadas`` (statutory thresholds such as «22.000 euros» in art. 96 LIRPF).
    """
    tokens_resueltos: list[str] = []
    tokens_inexistentes: list[str] = []
    nodos_usados: dict[str, TrazaProcedenciaCifra] = {}

    # Mask valid/invalid tokens with neutral placeholders before scanning remaining prose for raw numbers.
    mascara_spans: list[tuple[int, int]] = []

    def _reemplazar(m: re.Match[str]) -> str:
        cid = m.group(1)
        mascara_spans.append(m.span())
        nodo = grafo.obtener(cid)
        if nodo is None:
            if cid not in tokens_inexistentes:
                tokens_inexistentes.append(cid)
            return m.group(0)
        if cid not in tokens_resueltos:
            tokens_resueltos.append(cid)
        for anc in grafo.ascendencia(cid):
            nodos_usados[anc.id_cifra] = anc
        return nodo.texto_formateado

    texto_expandido = TOKEN_CIFRA_RE.sub(_reemplazar, respuesta)
    texto_sin_tokens = TOKEN_CIFRA_RE.sub(" [TOKEN_CIFRA] ", respuesta)

    permitidos = [n for t in textos_usuario for n in numeros_de(t)]
    for fuente in textos_fuentes_citadas:
        permitidos.extend(numeros_de(fuente))
        permitidos.extend(numeros_en_letras(fuente))

    cifras_no_tokenizadas: list[str] = []
    for num in escanear(texto_sin_tokens):
        if not num.es_cifra or num.valor is None:
            continue
        es_permitida = any(
            p.valor is not None and unidades_compatibles(num.unidad, p.unidad) and coincide(num, p.valor)
            for p in permitidos
        )
        if not es_permitida and num.literal not in cifras_no_tokenizadas:
            cifras_no_tokenizadas.append(num.literal)

    return ResultadoVerificacionProcedencia(
        texto_expandido=texto_expandido,
        tokens_resueltos=tokens_resueltos,
        tokens_inexistentes=tokens_inexistentes,
        cifras_no_tokenizadas=cifras_no_tokenizadas,
        nodos_usados=nodos_usados,
    )


def enlazar_cifras_a_tokens(respuesta: str, grafo: GrafoProcedenciaCifras) -> str:
    """Upgrade plain-text figures that uniquely match a node in ``grafo`` into ``{{cifra:<id>}}`` tokens."""
    nodos = grafo.todos()
    if not nodos:
        return respuesta
    # Avoid touching spans already inside {{cifra:...}}
    ocupados = [m.span() for m in TOKEN_CIFRA_RE.finditer(respuesta)]
    reemplazos: list[tuple[int, int, str]] = []
    for num in escanear(respuesta):
        if not num.es_cifra or num.valor is None:
            continue
        if any(not (num.fin <= ini or num.inicio >= fin) for ini, fin in ocupados):
            continue
        candidatos = [n for n in nodos if unidades_compatibles(num.unidad, n.unidad) and coincide(num, n.valor)]
        if len(candidatos) > 1:
            hojas = [
                c
                for c in candidatos
                if not any(otro.id_cifra != c.id_cifra and c.id_cifra in otro.depende_de for otro in candidatos)
            ]
            if len(hojas) == 1:
                candidatos = hojas
        if len(candidatos) == 1:
            reemplazos.append((num.inicio, num.fin, candidatos[0].token))
    if not reemplazos:
        return respuesta
    out = respuesta
    for ini, fin, tok in reversed(reemplazos):
        out = f"{out[:ini]}{tok}{out[fin:]}"
    return out


__all__ = [
    "TOKEN_CIFRA_RE",
    "GrafoProcedenciaCifras",
    "ResultadoVerificacionProcedencia",
    "TrazaProcedenciaCifra",
    "enlazar_cifras_a_tokens",
    "verificar_respuesta_neurosimbolica",
]
