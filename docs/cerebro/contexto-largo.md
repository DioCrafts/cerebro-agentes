# Leer una ley entera con la caché de prompts

Desde el 29 de noviembre de 2026 el agente puede leer de una vez una norma del corpus, un título, un capítulo o un bloque de disposiciones con la herramienta `leer_norma` (`asistente/nucleo/agent/lectura_completa.py`). Sirve para las preguntas que caben en una sola ley y piden varios artículos de la misma parte: el régimen de los rendimientos del trabajo, las reducciones de la base, las deducciones autonómicas de un capítulo. Antes, el agente juntaba esa materia con veinte fragmentos de `buscar_fuentes` y lecturas sueltas de `leer_articulo`, y se perdía las remisiones entre artículos vecinos y las excepciones del apartado de al lado.

## Qué devuelve

La redacción de cada precepto vigente en una fecha (hoy, si el modelo no pide otra), en el orden de la ley y con sus encabezados de título y capítulo. Cada precepto con texto entra en el libro de evidencias con el mismo identificador [F#] que le daría `leer_articulo`, así que la respuesta cita el artículo 63 y no «la lectura». Un artículo derogado aparece con una línea («sin contenido desde el 2024-01-01») para que la estructura no tenga huecos, pero no se registra como fuente.

Al final van tres avisos cuando tocan: cuántos preceptos del ámbito aún no existían en la fecha pedida, cuántos tienen una redacción posterior (hoy, eso quiere decir que el BOE ya publicó una que aún no está en vigor) y, si la lectura se recortó, qué falta.

Los argumentos son `norma` (sigla, identificador del BOE o «Ley 35/2006»), `titulo` («VI», «6», «Título VI» o «preliminar»), `capitulo`, `disposiciones` (`adicionales`, `transitorias`, `derogatorias`, `finales` o `todas`), `fecha` y `max_tokens`. Un capítulo cuyo número se repite en varios títulos devuelve un error que pide el título. La guía de uso para el modelo está en la descripción de la herramienta, no en el prompt del sistema.

La herramienta lee del índice SQLite por la misma interfaz del buscador que usa `leer_articulo` (`resolver_norma`, `indice_de_norma`, `versiones_de`). No escribe en el índice ni en `conocimiento/boe/`. Se ofrece solo cuando el buscador lee por artículos, igual que `leer_articulo` e `indice_norma`.

## El tope de tokens

`LECTURA_COMPLETA_MAX_TOKENS` (100.000 por defecto) limita una lectura. El modelo puede pedir menos con `max_tokens`, nunca más. Si el ámbito no cabe, la lectura se corta entre preceptos, nunca dentro de uno, y lo dice dos veces: en la primera línea («LECTURA RECORTADA por el tope de 100.000 tokens: se muestran 98 de 227 preceptos. Falta desde «Artículo 95 bis…» hasta «Disposición final octava…».») y al final, con los títulos o bloques de disposiciones que quedaron sin leer.

Los tokens se estiman a tres caracteres por token (`providers/base.estimar_tokens`). La regla de cuatro que se usaba antes viene del inglés con tokenizadores antiguos; el de Claude desde Opus 4.7 produce entre 1 y 1,35 veces más tokens para el mismo texto, y la auditoría del 28 de noviembre calculaba que la regla se quedaba corta en torno a un 30 %. Tres caracteres yerra hacia arriba, que es el lado seguro para un tope.

### Medido sobre la LIRPF

Con el texto consolidado de la LIRPF descargado de la API de datos abiertos del BOE el 29 de noviembre de 2026 (`BOE-A-2006-20764`, 227 preceptos, 657 versiones), en un índice local y sin modelo:

| Ámbito | Preceptos | Tokens estimados |
|---|---:|---:|
| Título III (base imponible), el mayor | 34 | 37.559 |
| Título III, capítulo II | 23 | 31.466 |
| Título VI (cálculo del impuesto estatal) | 9 | 8.078 |
| Disposiciones adicionales | 66 | 58.285 |
| Disposiciones transitorias | 38 | 18.223 |
| Disposiciones finales | 8 | 37.618 |
| La ley entera | 227 | unos 233.000 |

Con el tope por defecto cabe cualquier título y cualquier clase de disposiciones; la ley entera no (se corta en el artículo 95 bis, a los 96.165 tokens) y se lee por partes. Una lectura de título tarda entre 0,1 y 0,3 segundos en caliente; la primera del proceso, hasta 2 segundos.

## La caché en el proveedor de Claude

Leer un título de 37.000 tokens sale caro una vez. Lo que lo hace razonable es que en los pasos siguientes de la conversación ese texto se relee de la caché: en Claude Opus 5.5 una lectura de caché cuesta 0,20 $ por millón de tokens, la vigésima parte de la entrada normal (4 $), y escribirla cuesta 1,25 veces la entrada con el TTL de 5 minutos.

Las reglas de la API que condicionan el diseño (referencia de prompt caching, leída el 29 de noviembre de 2026): cuatro puntos de corte como máximo por petición, contando el automático; un prefijo por debajo del mínimo cacheable (512 tokens en la familia actual) no se cachea y la API no avisa; cada punto de corte busca una entrada anterior como mucho 20 posiciones atrás; y una entrada de 1 hora no puede ir detrás de una de 5 minutos.

`AnthropicProvider` reparte los cuatro puntos así en cada paso del bucle de herramientas:

1. El automático de nivel superior, que cae en el último bloque de la petición y avanza con la conversación.
2. Uno en el prompt del sistema, que cubre también las herramientas, cuando herramientas y sistema juntos pasan de 512 tokens. Antes solo se miraba la longitud del sistema, y un sistema corto detrás de una lista larga de herramientas se quedaba sin caché propia.
3. Los que sobran (dos, o tres si el sistema no lleva marca) van a los bloques largos más recientes del lado del usuario, a partir de 2.048 tokens: un título leído entero, una página de resultados de búsqueda, los informes de los especialistas que recibe la síntesis. Nunca al último bloque, donde ya está el automático. Las marcas se ponen en una copia de la petición y el historial no cambia, así que no se acumulan de un paso a otro (la posición de una marca no forma parte del prefijo y moverla no invalida nada).

El tercer punto es lo que protege la lectura larga. El automático basta mientras cada petición encuentra la anterior dentro de su ventana de 20 posiciones. Un turno en que el modelo alterna texto y llamadas doce veces añade 24 posiciones, la ventana no llega y, sin marca propia, el paso siguiente reescribe la ley entera en la caché. Con la marca en el bloque de la ley, ese paso la lee.

Todas las marcas usan el mismo TTL (`LLM_CACHE_TTL`), de modo que la regla del orden de TTL no puede romperse.

En las peticiones sueltas de JSON con adjuntos (`complete_json` con un PDF o una imagen), el punto de corte va en el último fichero: sistema y escaneo quedan en caché y solo cambia la pregunta, que es lo que pasa cuando el mismo documento se clasifica, se extrae y se consulta otra vez. Sin adjuntos, la petición suelta sigue sin punto automático, porque caería después de la parte única y solo añadiría coste de escritura.

### Aciertos esperados

`tests/agent/cache_simulada.py` reproduce esas reglas sobre el cuerpo JSON que el SDK real envía, y `tests/agent/test_cache_contexto_largo.py` mide con ella un bucle de agente que lee un título de unos 30.000 tokens:

| Paso | Leído de caché | Escrito en caché |
|---|---:|---:|
| 1 (pregunta) | 0 | 1.436 |
| 2 (llega el título) | 1.436 | 29.379 |
| 3 | 30.815 | 49 |
| 4 | 30.864 | 49 |
| 5 | 30.913 | 49 |

Con los factores de Opus 5.5, la entrada de ese bucle cuesta menos del 45 % de lo que costaría sin caché, y la proporción mejora con cada paso más. En el escenario del turno de 24 posiciones, el paso siguiente lee 30.815 tokens con la marca propia y 1.411 sin ella (y reescribe 30.208). Las cifras son estimaciones sobre el JSON: valen como proporciones, no como factura.

## Arreglos de la auditoría del 28 de noviembre en los proveedores

El techo de salida (`max_tokens`) es ahora el máximo de cada modelo (`max_tokens_de`): 128.000 en la familia actual (Claude 5, Opus 4.6 y posteriores, Sonnet 4.6) y 64.000 en las anteriores. Era 64.000 para todos. Todo va en streaming y el techo no se factura; con una ley en contexto el pensamiento adaptativo puede alargarse, y un corte por `max_tokens` obliga a repetir el paso pagando otra vez ese pensamiento.

Cuando un modelo declina a medias y el fallback del servidor pasa el turno a otro, la respuesta trae lo que escribió el primero, un bloque `fallback` y lo del segundo. El proveedor convertía en llamada cada `tool_use`, también los del modelo que declinó. Ahora (`tras_el_fallback`) solo se ejecutan las llamadas posteriores al último bloque `fallback`, y al reenviar el turno se quitan, antes de ese bloque, los `thinking`, `redacted_thinking`, `tool_use` y las llamadas de servidor sin su resultado, como pide la referencia de Anthropic. El texto y el bloque `fallback` se quedan donde estaban.

Quitar `maxItems` y `maxLength` de los esquemas ya estaba hecho en `main` (`esquema_para_claude`, commit `8f28496`): el esquema que va a la salida estructurada sale sin esas restricciones y el completo se sigue comprobando después. Sus tests están en `tests/agent/test_esquema_claude.py`. La estimación de cuatro caracteres por token se explica en el apartado del tope.

En OpenAI, `input_tokens` (o `prompt_tokens`) incluye tanto lo leído de su caché (`cached_tokens`) como lo escrito en ella (`cache_write_tokens`). El proveedor solo restaba lo leído, de modo que las escrituras se cobraban como entrada normal y el registro de consumo no las veía. Ahora van a `cache_write_tokens` y se precian con la columna de escritura de la tabla de precios, la de 30 minutos, que es la retención por defecto (el proveedor no pide otra). El uso por turno de Chat Completions también separa ya lo cacheado, como hacía el de Responses.

## Lo que queda fuera

- Los investigadores del equipo (`agent/team.py`, `RESEARCH_TOOLS`) no reciben `leer_norma`; añadirla es una línea en ese fichero.
- El verificador manda las fuentes y la respuesta en un solo texto de usuario a `complete_json`, así que la caché no puede separar las fuentes, que se releen en cada revisión. Haría falta que `complete_json` aceptara un contexto estable aparte, y eso toca el protocolo de proveedores y los envoltorios de `ops/consumo.py`.
- Las lecturas de una conversación no se reaprovechan en otra: los [F#] dependen del orden del libro de evidencias de cada turno, así que el texto de la misma lectura cambia de una conversación a otra.
- `consejo/estimacion.py` y `investigador/presupuesto.py` siguen estimando a cuatro caracteres por token; pueden usar `estimar_tokens`.
