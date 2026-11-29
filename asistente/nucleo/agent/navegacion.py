"""Navigating the law as a graph: the agent's tools over the norm graph of the index (``conocimiento.indice.grafo``).

``buscar_fuentes`` is the way in: it finds fragments by meaning. Once the agent stands on an article, these tools
move along the law the way a tax adviser does, exactly and without a model:

* ``seguir_remisiones`` — what the article refers to («véase el artículo 33.4», «lo dispuesto en el apartado 2»)
  and what refers to it;
* ``ver_desarrollo`` — which articles of the regulation develop it, or which article of the law it develops;
* ``doctrina_de_articulo`` — the DGT consultations, TEAC resolutions and rulings that cite it, each with the
  passage as a citable fragment;
* ``buscar_en_norma`` — a literal string inside one norm, grep-style, with the paragraphs as citable fragments.

All four take ``vigente_en``: the article's wording on that date and the references of that wording. The usage
guidance lives in each tool's description, where the model reads it when it decides.

The tools are offered when the searcher has a norm graph (``SqliteCorpusSearcher.navegador``); ``tools.Toolbox``
registers them with :func:`especificaciones_navegacion` and :func:`manejadores_navegacion`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
import hashlib
from typing import TYPE_CHECKING, Any

from asistente.conocimiento.boe.bloques import numero_de_articulo
from asistente.nucleo.agent.providers.base import ToolSpec
from asistente.nucleo.agent.tools import ToolOutcome, fecha_de_vigencia

if TYPE_CHECKING:
    from asistente.conocimiento.indice.almacen import AristaNorma, Precepto
    from asistente.conocimiento.indice.grafo import NavegadorNorma
    from asistente.nucleo.agent.evidence import EvidenceLedger

#: How many lines of a list each direction shows before «y N más».
MAX_LINEAS = 40
MAX_DOCTRINA = 10
MAX_COINCIDENCIAS = 20
#: The passage of a doctrine fragment shown with its citation.
MAX_CARACTERES_PASAJE = 1600

_PRECEPTO = {
    "norma": {
        "type": "string",
        "description": "La sigla (LIRPF, RIRPF, LIVA, LGT…), el identificador del BOE o «Ley 35/2006».",
    },
    "articulo": {"type": "string", "description": "Número del artículo: «38», «41 bis»."},
    "disposicion": {
        "type": "string",
        "description": "En vez de `articulo`: «Disposición adicional cuarta», «Disposición transitoria 18».",
    },
}
_VIGENTE_EN = {
    "type": "string",
    "description": "AAAA-MM-DD o AAAA (31 de diciembre). La redacción que regía ese día y sus remisiones; sin ella, la de hoy.",
}

SEGUIR_REMISIONES_TOOL = ToolSpec(
    name="seguir_remisiones",
    description=(
        "Sigue las remisiones de un artículo o disposición de una norma del corpus, sacadas del propio texto "
        "consolidado del BOE: a qué preceptos remite su texto (salientes: «véase el artículo 33.4», «lo dispuesto "
        "en el apartado 2», «el artículo 20 de la Ley 29/1987») y qué preceptos remiten a él (entrantes). Úsala "
        "cuando un artículo no se entiende sin otro (una definición, un límite o un requisito que está en otro "
        "sitio), antes de responder sobre un artículo que remite a otros, o para saber qué preceptos dependen del "
        "que estás leyendo. Con `apartado`, solo las remisiones de ese apartado y las que llegan a él. Con "
        "`vigente_en`, las de la redacción que regía ese día. Devuelve un mapa, no texto citable: lee con "
        "leer_articulo los preceptos que necesites y cita esos."
    ),
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            **_PRECEPTO,
            "apartado": {"type": "string", "description": "Solo ese apartado («4», «4.b)»)."},
            "sentido": {
                "type": "string",
                "enum": ["salientes", "entrantes", "ambos"],
                "description": "Qué remisiones: las que salen del precepto, las que llegan o ambas (por defecto).",
            },
            "vigente_en": _VIGENTE_EN,
        },
        "required": ["norma"],
    },
)

VER_DESARROLLO_TOOL = ToolSpec(
    name="ver_desarrollo",
    description=(
        "Dice qué desarrolla un precepto y qué lo desarrolla a él. Para un artículo de una ley, los artículos del "
        "reglamento que lo desarrollan (del artículo 38 de la LIRPF al 41 bis del RIRPF); para un artículo de un "
        "reglamento, los artículos de la ley que desarrolla. Úsala cuando la ley remite a lo que "
        "«reglamentariamente se determine» o cuando la respuesta depende de plazos, requisitos o importes que fija "
        "el reglamento, y antes de dar por cerrada una respuesta basada solo en la ley. Sale de las citas "
        "explícitas del reglamento a la ley: un artículo que desarrolla otro sin citarlo no aparece, así que si la "
        "lista está vacía mira el índice del reglamento con indice_norma. Con `vigente_en`, el desarrollo de la "
        "redacción de ese día. No es citable: lee con leer_articulo."
    ),
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {**_PRECEPTO, "vigente_en": _VIGENTE_EN},
        "required": ["norma"],
    },
)

DOCTRINA_TOOL = ToolSpec(
    name="doctrina_de_articulo",
    description=(
        "Lista la doctrina del corpus que cita o interpreta un artículo: consultas vinculantes de la DGT, "
        "resoluciones del TEAC y sentencias, de la más reciente a la más antigua, cada una con el pasaje que lo "
        "cita como fragmento citable [F#] y su estado según el grafo de citas. Úsala cuando ya sabes qué artículo "
        "aplica y necesitas cómo lo interpreta la Administración o los tribunales, o para comprobar si hay criterio "
        "sobre un apartado concreto. Con `vigente_en` indica si cada documento es anterior a la redacción que regía "
        "ese día (puede interpretar un texto que ya cambió). La lista sale de las citas literales al artículo: para "
        "un criterio que no cita el número del artículo, usa también buscar_fuentes."
    ),
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            **_PRECEPTO,
            "apartado": {
                "type": "string",
                "description": "Solo la doctrina que cita ese apartado («1», «4.b)») o el artículo entero.",
            },
            "vigente_en": _VIGENTE_EN,
            "max_resultados": {"type": "integer", "description": f"Entre 1 y {MAX_DOCTRINA}. Por defecto 5."},
        },
        "required": ["norma"],
    },
)

BUSCAR_EN_NORMA_TOOL = ToolSpec(
    name="buscar_en_norma",
    description=(
        "Busca una cadena literal dentro del texto de una norma, al estilo grep, y devuelve los párrafos que la "
        "contienen como fragmentos citables [F#] con su artículo. Sin `exacto` no distingue tildes ni mayúsculas. "
        "Úsala para localizar dónde una ley usa una expresión concreta («reglamentariamente», «vivienda habitual», "
        "«1.500 euros», «tres años»), para comprobar si una cifra o un plazo aparece en la norma, o cuando "
        "buscar_fuentes trae otros artículos por parecido. No es semántica: busca la expresión tal cual, así que "
        "prueba variantes (singular y plural, con y sin artículo). Con `vigente_en`, en la redacción de ese día."
    ),
    input_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "norma": _PRECEPTO["norma"],
            "texto": {"type": "string", "description": "La expresión literal que buscar (al menos 3 caracteres)."},
            "exacto": {"type": "boolean", "description": "Distinguir tildes, mayúsculas y signos. Por defecto no."},
            "vigente_en": _VIGENTE_EN,
            "max_resultados": {"type": "integer", "description": f"Entre 1 y {MAX_COINCIDENCIAS}. Por defecto 8."},
        },
        "required": ["norma", "texto"],
    },
)

ESPECIFICACIONES = (SEGUIR_REMISIONES_TOOL, VER_DESARROLLO_TOOL, DOCTRINA_TOOL, BUSCAR_EN_NORMA_TOOL)

Manejador = Callable[[dict[str, Any]], ToolOutcome]
ConVigencia = Callable[[dict[str, Any]], dict[str, Any]]


def _navegador(searcher: Any) -> NavegadorNorma | None:
    fabrica = getattr(searcher, "navegador", None)
    return fabrica() if callable(fabrica) else None


def especificaciones_navegacion(searcher: Any) -> list[ToolSpec]:
    """The navigation tools, when ``searcher`` has a norm graph; none otherwise."""
    return list(ESPECIFICACIONES) if callable(getattr(searcher, "navegador", None)) else []


def manejadores_navegacion(searcher: Any, ledger: EvidenceLedger, con_vigencia: ConVigencia) -> dict[str, Manejador]:
    """Name → handler of each navigation tool over ``searcher``'s norm graph (empty when it has none).

    ``con_vigencia`` stamps a fragment's metadata with its doctrine validity before it enters ``ledger``.
    """
    if not callable(getattr(searcher, "navegador", None)):
        return {}
    navegacion = _Navegacion(searcher, ledger, con_vigencia)
    return {
        SEGUIR_REMISIONES_TOOL.name: navegacion.seguir_remisiones,
        VER_DESARROLLO_TOOL.name: navegacion.ver_desarrollo,
        DOCTRINA_TOOL.name: navegacion.doctrina,
        BUSCAR_EN_NORMA_TOOL.name: navegacion.buscar_en_norma,
    }


# --------------------------------------------------------------------------------------------------- helpers


def _error(mensaje: str) -> ToolOutcome:
    return ToolOutcome(content=mensaje, summary=mensaje[:120], is_error=True)


def _texto(arguments: dict[str, Any], clave: str) -> str | None:
    valor = arguments.get(clave)
    if isinstance(valor, int) and not isinstance(valor, bool):
        valor = str(valor)
    return valor.strip() if isinstance(valor, str) and valor.strip() else None


def _entero(arguments: dict[str, Any], clave: str, defecto: int, maximo: int) -> int:
    valor = arguments.get(clave, defecto)
    valor = valor if isinstance(valor, int) and not isinstance(valor, bool) else defecto
    return max(1, min(maximo, valor))


def _etiqueta(precepto: Precepto | None, rotulo: str = "") -> str:
    """«art. 41 bis» or «disposición adicional cuarta»: how a precept is named in a list."""
    texto = precepto.rotulo if precepto is not None else rotulo
    numero = precepto.numero if precepto is not None else numero_de_articulo(texto)
    if numero:
        return f"art. {numero}"
    titulo = precepto.titulo if precepto is not None and precepto.titulo else texto.split(".")[0]
    return titulo[:1].lower() + titulo[1:] if titulo else "precepto"


def _apartado(apartado: str) -> str:
    return f".{apartado}" if apartado and apartado[0].isdigit() else (f" {apartado}" if apartado else "")


def _recortar(lineas: list[str], maximo: int = MAX_LINEAS) -> list[str]:
    if len(lineas) <= maximo:
        return lineas
    return [*lineas[:maximo], f"- … y {len(lineas) - maximo} más."]


class _Navegacion:
    """The handlers, bound to one run's searcher and evidence ledger."""

    def __init__(self, searcher: Any, ledger: EvidenceLedger, con_vigencia: ConVigencia) -> None:
        self._searcher = searcher
        self._ledger = ledger
        self._con_vigencia = con_vigencia

    @property
    def _nav(self) -> NavegadorNorma:
        navegador = _navegador(self._searcher)
        assert navegador is not None  # guarded by manejadores_navegacion
        return navegador

    def _normas_disponibles(self) -> str:
        normas = self._searcher.normas()
        if not normas:
            return "El corpus no tiene ninguna norma indexada por artículos."
        return "Normas que se pueden navegar: " + "; ".join(
            f"{n.sigla or n.titulo.split(',')[0] or n.norma_id} ({n.norma_id})" for n in normas
        )

    def _fecha(self, arguments: dict[str, Any]) -> tuple[str | None, ToolOutcome | None]:
        bruta = _texto(arguments, "vigente_en")
        if bruta is None:
            return None, None
        fecha = fecha_de_vigencia(bruta)
        if fecha is None:
            return None, _error("'vigente_en' debe tener formato AAAA o AAAA-MM-DD.")
        return fecha, None

    def _localizar(self, arguments: dict[str, Any]) -> tuple[Precepto | None, str | None, ToolOutcome | None]:
        """(la versión del precepto pedido en la fecha pedida, la fecha, o el error que explica por qué no)."""
        norma = _texto(arguments, "norma")
        if norma is None:
            return None, None, _error("Falta 'norma' (la sigla, el identificador del BOE o «Ley 35/2006»).")
        articulo, disposicion = _texto(arguments, "articulo"), _texto(arguments, "disposicion")
        if (articulo is None) == (disposicion is None):
            return None, None, _error("Indica 'articulo' («38») o 'disposicion' («Disposición adicional cuarta»).")
        fecha, error = self._fecha(arguments)
        if error is not None:
            return None, None, error
        nav = self._nav
        norma_id = nav.resolver_norma(norma)
        if norma_id is None:
            return (
                None,
                None,
                _error(f"No encuentro la norma «{norma}» entre las indexadas. {self._normas_disponibles()}"),
            )
        if articulo is not None:
            articulo = " ".join(articulo.lower().replace("artículo", "").replace("articulo", "").split())
        nombre = f"artículo {articulo}" if articulo is not None else str(disposicion)
        precepto = nav.precepto(norma_id, articulo=articulo, disposicion=disposicion, fecha=fecha)
        if precepto is None:
            versiones = nav.versiones(norma_id, articulo=articulo, disposicion=disposicion)
            if versiones and fecha is not None:
                ultima = versiones[-1]
                if ultima.vigente_hasta and fecha >= ultima.vigente_hasta:
                    return (
                        None,
                        fecha,
                        _error(
                            f"El {nombre} dejó de regir el {ultima.vigente_hasta}: su última redacción rigió del "
                            f"{ultima.vigente_desde} al {ultima.vigente_hasta}. Pide `vigente_en` dentro de ese periodo."
                        ),
                    )
                return (
                    None,
                    fecha,
                    _error(
                        f"El {nombre} no existía el {fecha}: su primera redacción rige desde el {versiones[0].vigente_desde}."
                    ),
                )
            return None, fecha, _error(f"La norma no tiene {nombre}. Mira su índice con indice_norma.")
        return precepto, fecha, None

    def _cabecera(self, precepto: Precepto, fecha: str | None) -> str:
        sigla = self._nav.nombre(precepto.norma_id)
        if precepto.vigente_hasta:
            vigencia = f"redacción que rigió del {precepto.vigente_desde} al {precepto.vigente_hasta}"
        else:
            vigencia = f"redacción vigente desde el {precepto.vigente_desde}"
        cuando = f", tal como estaba el {fecha}" if fecha else ""
        return f"{precepto.rotulo.rstrip('.')} ({sigla}{cuando}; {vigencia})"

    def _linea_destino(self, arista: AristaNorma, fecha: str | None) -> str:
        nav = self._nav
        destino = nav.destino(arista, fecha)
        desde = f"ap. {arista.origen_apartado} → " if arista.origen_apartado else "→ "
        cita = f" — «{arista.cita}»" if arista.cita else ""
        if arista.destino_articulo:
            donde = f"art. {arista.destino_articulo}{_apartado(arista.destino_apartado)}"
        elif arista.destino_disposicion:
            donde = arista.destino_disposicion + (f", ap. {arista.destino_apartado}" if arista.destino_apartado else "")
        else:
            donde = "precepto"
        if destino.rotulo:
            relacion = " (lo desarrolla)" if arista.tipo == "desarrolla" else ""
            return f"- {desde}{destino.sigla} {donde}: {destino.rotulo.rstrip('.')}{relacion}{cita}"
        if destino.sigla and not destino.existe:
            cuando = f" el {fecha}" if fecha else " hoy"
            return f"- {desde}{destino.sigla} {donde} (no tiene ese precepto con texto{cuando}){cita}"
        norma = nav.nombre(arista.destino, arista.destino_texto)
        fuera = f" ({arista.destino}; no está en el corpus)" if arista.destino else " (no está en el corpus)"
        return f"- {desde}{norma} {donde}{fuera}{cita}"

    def _lineas_entrantes(self, aristas: list[AristaNorma], fecha: str | None) -> list[str]:
        nav = self._nav
        por_origen: dict[tuple[str, str], list[AristaNorma]] = {}
        for a in aristas:
            por_origen.setdefault((a.origen, a.origen_bloque), []).append(a)
        lineas = []
        for (origen, bloque), grupo in por_origen.items():
            rotulo = nav.rotulo_de(origen, bloque, fecha)
            apartados = sorted({a.destino_apartado for a in grupo if a.destino_apartado})
            a_que = f" (a su ap. {', '.join(apartados)})" if apartados else ""
            relacion = "lo desarrolla" if any(a.tipo == "desarrolla" for a in grupo) else "remite a él"
            cita = f" — «{grupo[0].cita}»" if grupo[0].cita else ""
            lineas.append(
                f"- {nav.nombre(origen)} {_etiqueta(None, rotulo)}: {rotulo.rstrip('.')} — {relacion}{a_que}{cita}"
            )
        return lineas

    # ------------------------------------------------------------------------------------------- tools

    def seguir_remisiones(self, arguments: dict[str, Any]) -> ToolOutcome:
        precepto, fecha, error = self._localizar(arguments)
        if error is not None or precepto is None:
            return error or _error("Precepto no encontrado.")
        sentido = _texto(arguments, "sentido") or "ambos"
        if sentido not in ("salientes", "entrantes", "ambos"):
            return _error("'sentido' debe ser «salientes», «entrantes» o «ambos».")
        apartado = (_texto(arguments, "apartado") or "").rstrip(".")
        nav = self._nav
        partes = [
            f"Remisiones de {self._cabecera(precepto, fecha)}. Es un mapa sacado del texto del BOE, no una fuente "
            "citable: lee con leer_articulo los preceptos que necesites."
        ]
        n_salientes = n_entrantes = 0
        if sentido in ("salientes", "ambos"):
            salientes = [
                a
                for a in nav.salientes(
                    precepto.norma_id, precepto.bloque_id, fecha=fecha, tipos=("remite", "desarrolla")
                )
                if not apartado or a.origen_apartado == apartado.split(".")[0]
            ]
            n_salientes = len(salientes)
            lineas = [self._linea_destino(a, fecha) for a in salientes]
            partes.append(
                "Salientes (a qué remite su texto):\n" + "\n".join(_recortar(lineas))
                if lineas
                else "Salientes: su texto no remite a ningún otro precepto."
            )
        if sentido in ("entrantes", "ambos"):
            entrantes = nav.entrantes(precepto, fecha=fecha, apartado=apartado or None)
            n_entrantes = len({(a.origen, a.origen_bloque) for a in entrantes})
            lineas = self._lineas_entrantes(entrantes, fecha)
            cuando = f"el {fecha}" if fecha else "hoy"
            partes.append(
                f"Entrantes (qué preceptos remiten a él en su redacción vigente {cuando}):\n"
                + "\n".join(_recortar(lineas))
                if lineas
                else f"Entrantes: ningún precepto del corpus remite a él en su redacción vigente {cuando}."
            )
        nombre = _etiqueta(precepto)
        return ToolOutcome(
            content="\n\n".join(partes),
            summary=f"{nombre} de {nav.nombre(precepto.norma_id)}: {n_salientes} salientes, {n_entrantes} entrantes",
        )

    def ver_desarrollo(self, arguments: dict[str, Any]) -> ToolOutcome:
        precepto, fecha, error = self._localizar(arguments)
        if error is not None or precepto is None:
            return error or _error("Precepto no encontrado.")
        nav = self._nav
        sigla = nav.nombre(precepto.norma_id)
        partes = [f"Desarrollo de {self._cabecera(precepto, fecha)}. No es citable: lee con leer_articulo."]
        ley = nav.desarrolla(precepto.norma_id)
        reglamentos = nav.reglamentos(precepto.norma_id)
        if ley is not None:
            desarrolla = nav.salientes(precepto.norma_id, precepto.bloque_id, fecha=fecha, tipos=("desarrolla",))
            lineas = [self._linea_destino(a, fecha) for a in desarrolla]
            partes.append(
                f"{sigla} es el reglamento de {nav.nombre(ley)}. Este precepto desarrolla:\n"
                + "\n".join(_recortar(lineas))
                if lineas
                else f"{sigla} es el reglamento de {nav.nombre(ley)}, pero este precepto no cita ningún artículo de la ley."
            )
        if reglamentos:
            nombres = ", ".join(nav.nombre(r) for r in reglamentos)
            entrantes = nav.entrantes(precepto, fecha=fecha, tipos=("desarrolla",))
            lineas = self._lineas_entrantes(entrantes, fecha)
            partes.append(
                f"{sigla} se desarrolla en {nombres}. Desarrollan este precepto:\n" + "\n".join(_recortar(lineas))
                if lineas
                else f"{sigla} se desarrolla en {nombres}, pero ningún artículo del reglamento cita este precepto "
                "(puede desarrollarlo sin citarlo: mira el índice del reglamento con indice_norma)."
            )
        if ley is None and not reglamentos:
            partes.append(
                f"El corpus no tiene ningún reglamento de {sigla} ni {sigla} es reglamento de otra norma indexada."
            )
        return ToolOutcome(content="\n\n".join(partes), summary=f"desarrollo de {_etiqueta(precepto)} de {sigla}")

    def doctrina(self, arguments: dict[str, Any]) -> ToolOutcome:
        precepto, fecha, error = self._localizar(arguments)
        if error is not None or precepto is None:
            return error or _error("Precepto no encontrado.")
        from asistente.conocimiento.llm.security import sanitize_context_documents

        nav = self._nav
        apartado = (_texto(arguments, "apartado") or "").rstrip(".") or None
        maximo = _entero(arguments, "max_resultados", 5, MAX_DOCTRINA)
        aristas = nav.doctrina(precepto, apartado=apartado)
        sigla = nav.nombre(precepto.norma_id)
        nombre = _etiqueta(precepto) + (_apartado(apartado) if apartado else "")
        if not aristas:
            return ToolOutcome(
                content=(
                    f"Ningún documento de doctrina del corpus cita el {nombre} de {sigla} por su número. Prueba con "
                    "buscar_fuentes y tipo_fuente=doctrina_administrativa o jurisprudencia."
                ),
                summary=f"{nombre} de {sigla}: sin doctrina",
            )
        bloques: list[str] = [
            f"Doctrina que cita el {nombre} de {sigla} ({len(aristas)} documentos; los más recientes primero). "
            "Cada pasaje es citable."
        ]
        ids: list[str] = []
        for arista in aristas[:maximo]:
            situacion = nav.redaccion_interpretada(arista, precepto)
            nota = f"Cita «{arista.cita}» — {situacion}."
            fragmento = nav.fragmento(arista.chunk_id) if arista.chunk_id else None
            if fragmento is None:
                bloques.append(f"- {arista.origen_titulo or arista.origen} ({arista.vigente_desde or 's/f'}). {nota}")
                continue
            texto = fragmento.texto
            if len(texto) > MAX_CARACTERES_PASAJE:
                inicio = max(0, texto.find(arista.cita) - MAX_CARACTERES_PASAJE // 3) if arista.cita in texto else 0
                texto = ("[…] " if inicio else "") + texto[inicio : inicio + MAX_CARACTERES_PASAJE] + " […]"
            doc = next(iter(sanitize_context_documents([fragmento.con(texto=texto)])))
            registrado = self._ledger.register(text=doc.texto or "", metadata=self._con_vigencia(dict(doc.metadatos)))
            ids.append(registrado.fragment_id)
            bloques.append(f"{registrado.render()}\n{nota}")
        if len(aristas) > maximo:
            resto = ", ".join(
                f"{a.origen_titulo or a.origen} ({a.vigente_desde or 's/f'})" for a in aristas[maximo:][:20]
            )
            bloques.append(f"Otros documentos que lo citan (pide más con max_resultados): {resto}.")
        return ToolOutcome(
            content="\n\n".join(bloques), summary=f"{nombre} de {sigla}: {len(aristas)} documentos, {', '.join(ids)}"
        )

    def buscar_en_norma(self, arguments: dict[str, Any]) -> ToolOutcome:
        from asistente.conocimiento.indice.buscador import fragmento_de_precepto
        from asistente.conocimiento.llm.security import sanitize_context_documents

        norma, texto = _texto(arguments, "norma"), _texto(arguments, "texto")
        if norma is None or texto is None:
            return _error("Faltan 'norma' y 'texto'.")
        if len(texto) < 3:
            return _error("'texto' debe tener al menos 3 caracteres.")
        fecha, error = self._fecha(arguments)
        if error is not None:
            return error
        nav = self._nav
        norma_id = nav.resolver_norma(norma)
        if norma_id is None:
            return _error(f"No encuentro la norma «{norma}» entre las indexadas. {self._normas_disponibles()}")
        maximo = _entero(arguments, "max_resultados", 8, MAX_COINCIDENCIAS)
        exacto = arguments.get("exacto") is True
        coincidencias = nav.buscar_texto(norma_id, texto, fecha=fecha, exacto=exacto, limite=maximo + 1)
        sigla = nav.nombre(norma_id)
        cuando = f" en su redacción del {fecha}" if fecha else ""
        if not coincidencias:
            return ToolOutcome(
                content=f"«{texto}» no aparece en {sigla}{cuando}. Prueba otra forma (plural, sin artículo) o buscar_fuentes.",
                summary=f"«{texto}» en {sigla}: 0",
            )
        bloques = [f"«{texto}» aparece en {sigla}{cuando} en estos preceptos (párrafos literales, citables):"]
        ids: list[str] = []
        for c in coincidencias[:maximo]:
            parrafos = c.parrafos or tuple(c.precepto.texto.split("\n")[:1])
            huella = hashlib.sha256("\n".join(parrafos).encode()).hexdigest()[:10]
            doc = fragmento_de_precepto(replace(c.precepto, texto="\n".join(parrafos)))
            doc = doc.con(metadatos={**doc.metadatos, "chunk_id": f"{doc.metadatos['chunk_id']}:grep:{huella}"})
            doc = next(iter(sanitize_context_documents([doc])))
            registrado = self._ledger.register(text=doc.texto or "", metadata=self._con_vigencia(dict(doc.metadatos)))
            ids.append(registrado.fragment_id)
            bloques.append(registrado.render())
        if len(coincidencias) > maximo:
            bloques.append("Hay más preceptos que la contienen: pide más con max_resultados o afina el texto.")
        return ToolOutcome(content="\n\n".join(bloques), summary=f"«{texto}» en {sigla}: {', '.join(ids)}")


__all__ = [
    "BUSCAR_EN_NORMA_TOOL",
    "DOCTRINA_TOOL",
    "ESPECIFICACIONES",
    "SEGUIR_REMISIONES_TOOL",
    "VER_DESARROLLO_TOOL",
    "especificaciones_navegacion",
    "manejadores_navegacion",
]
