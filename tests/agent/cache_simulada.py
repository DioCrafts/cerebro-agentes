"""Una caché de prompts simulada con las reglas que documenta Anthropic, para medir aciertos sin llamadas de pago.

Se le da el cuerpo JSON de cada petición (el que el SDK real envía al ``FakeAnthropicAPI``) y devuelve el ``usage``
que la API facturaría: tokens leídos de la caché, escritos en ella y sin cachear. Reglas que aplica (referencia de
prompt caching, leída el 29 de noviembre de 2026):

* el prefijo se recorre en orden ``tools`` → ``system`` → ``messages``, bloque a bloque; una racha de bloques
  ``tool_use`` seguidos cuenta como una posición, y otra de ``tool_result``, también;
* la clave de una entrada son los bytes del prefijo hasta su punto de corte (la marca ``cache_control`` no forma
  parte de ellos, y un mensaje en texto plano equivale a un bloque de texto);
* puntos de corte: cada ``cache_control`` explícito más el automático de nivel superior, que cae en el último
  bloque. Más de cuatro es un 400 (aquí, un ``AssertionError``);
* cada punto de corte busca una entrada anterior a lo sumo 20 posiciones hacia atrás;
* un prefijo por debajo del mínimo cacheable (512 tokens en la familia actual) no escribe entrada.

Los tokens se estiman con ``estimar_tokens`` sobre el JSON de cada bloque: las cifras absolutas son aproximadas;
lo que miden los tests son proporciones y qué parte del prefijo se lee.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from typing import Any

from asistente.nucleo.agent.providers.base import estimar_tokens

VENTANA = 20
MINIMO = 512
MAX_PUNTOS = 4


def _limpio(bloque: Any) -> Any:
    if isinstance(bloque, str):
        return {"type": "text", "text": bloque}
    if isinstance(bloque, dict):
        return {
            k: _limpio(v) if k == "content" and isinstance(v, list) else v
            for k, v in bloque.items()
            if k != "cache_control"
        }
    return bloque


@dataclass
class _Posicion:
    clave: str  # hash del prefijo hasta esta posición, incluida
    tokens: int  # tokens acumulados hasta esta posición, incluida
    marcada: bool


@dataclass
class CacheSimulada:
    minimo: int = MINIMO
    entradas: set[str] = field(default_factory=set)
    peticiones: list[dict[str, int]] = field(default_factory=list)

    def _posiciones(self, params: dict[str, Any]) -> list[_Posicion]:
        grupos: list[tuple[list[Any], bool]] = []  # (bloques de la posición, marcada)

        def anadir(bloque: Any, *, racha: str | None = None) -> None:
            marcada = isinstance(bloque, dict) and "cache_control" in bloque
            tipo = bloque.get("type") if isinstance(bloque, dict) else None
            anterior = grupos[-1][0][-1] if grupos else None
            if racha is not None and tipo == racha and isinstance(anterior, dict) and anterior.get("type") == racha:
                grupos[-1][0].append(bloque)
                grupos[-1] = (grupos[-1][0], grupos[-1][1] or marcada)
                return
            grupos.append(([bloque], marcada))

        for tool in params.get("tools") or []:
            anadir(tool)
        system = params.get("system")
        for bloque in [system] if isinstance(system, str) else system or []:
            anadir(bloque)
        for mensaje in params.get("messages") or []:
            contenido = mensaje["content"]
            for bloque in [contenido] if isinstance(contenido, str) else contenido:
                tipo = bloque.get("type") if isinstance(bloque, dict) else None
                anadir(bloque, racha=tipo if tipo in ("tool_use", "tool_result") else None)

        h = hashlib.sha256(str(params.get("model")).encode())
        posiciones: list[_Posicion] = []
        acumulado = 0
        for bloques, marcada in grupos:
            for bloque in bloques:
                crudo = json.dumps(_limpio(bloque), ensure_ascii=False, sort_keys=True)
                h.update(crudo.encode())
                acumulado += estimar_tokens(crudo)
            posiciones.append(_Posicion(clave=h.copy().hexdigest(), tokens=acumulado, marcada=marcada))
        return posiciones

    def uso(self, params: dict[str, Any]) -> dict[str, int]:
        posiciones = self._posiciones(params)
        puntos = sorted({i for i, p in enumerate(posiciones) if p.marcada})
        n_puntos = len(puntos) + (1 if params.get("cache_control") else 0)
        assert n_puntos <= MAX_PUNTOS, f"400: {n_puntos} puntos de corte (la API admite {MAX_PUNTOS})"
        if params.get("cache_control") and (not puntos or puntos[-1] != len(posiciones) - 1):
            puntos.append(len(posiciones) - 1)
        leido = 0
        for punto in puntos:
            for k in range(punto, max(-1, punto - VENTANA - 1), -1):
                if posiciones[k].clave in self.entradas:
                    leido = max(leido, posiciones[k].tokens)
                    break
        escrito_hasta = leido
        for punto in puntos:
            if posiciones[punto].tokens >= self.minimo:
                self.entradas.add(posiciones[punto].clave)
                escrito_hasta = max(escrito_hasta, posiciones[punto].tokens)
        total = posiciones[-1].tokens if posiciones else 0
        uso = {
            "input_tokens": total - escrito_hasta,
            "output_tokens": 50,
            "cache_read_input_tokens": leido,
            "cache_creation_input_tokens": escrito_hasta - leido,
        }
        self.peticiones.append(uso)
        return uso
