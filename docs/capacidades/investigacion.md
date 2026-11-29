# Investigar con fuentes (`asistente/capacidades/investigacion`)

Esta capacidad responde a preguntas que los datos estructurados de la aplicación no cubren («¿qué documentos
necesito para renovar el pasaporte?», «¿qué dice la DGT sobre deducir el gimnasio?», «compara seguros de hogar»,
«¿cuándo empieza la campaña de la renta 2026?»). Devuelve un informe en el que cada afirmación lleva una cita
literal de una fuente recuperada, y esa cita la comprueba el código.

Es el único investigador de la aplicación. La herramienta `investigar` del chat, las tareas largas, la API, la
línea de órdenes y la batería de regresión usan este mismo código. El antiguo ejército investigador
(`asistente/investigador/`) no estaba conectado al chat y se retiró el 29 de noviembre de 2026; lo que tenía de
aprovechable está aquí (ver «Lo que vino del investigador retirado»).

Funciona bajo el contrato de capacidades (`asistente/capacidades/contrato.py`): se llama con
`pedir("investigacion", "investigar", …)`. Tiene una sola operación y es de lectura (`efecto="lectura"`): nunca
escribe, envía ni actúa sobre nada.

## Método

El modelo trabaja entre pasos deterministas (`servicio.py`):

1. Plan (`plan.py`, propósito `investigacion:planificar`, nivel pequeño). El modelo divide la pregunta en
   subpreguntas, cada una con una consulta al corpus, de una a tres palabras para los títulos del BOE y una
   consulta web. El código recorta el plan al tamaño que permite la profundidad. Sin modelo, sin presupuesto o con
   un plan inservible, el plan es la propia pregunta.
2. Recogida, por orden de prioridad (`fuentes.py`, `web.py`):
   1. el corpus legal de la aplicación, con el mismo buscador que `buscar_fuentes` del agente (índice SQLite) y el
      grafo de vigencia de la doctrina, que anota la doctrina superada o discutida;
   2. el BOE: la API de datos abiertos de legislación consolidada (`/datosabiertos/api/legislacion-consolidada`;
      busca por título y solo por texto si ningún título casa, y salta las normas derogadas) y el texto consolidado
      de la norma (`buscar/act.php?id=…`, leído con `conocimiento/texto.py`);
   3. la web abierta, solo con las herramientas de búsqueda y lectura del lado del servidor del proveedor del
      modelo (la aplicación nunca descarga una página arbitraria), solo si el operador la ha activado, el usuario
      ha dado su consentimiento y el proveedor lo admite (ver «La web»).

   Cada fuente recibe un identificador (`S1`, `S2`…, en ese orden), su fecha de consulta, si es oficial (según el
   nombre de su servidor, `dominios.py`) y si lleva cebos de inyección.
3. Síntesis (`sintesis.py`, propósito `investigacion:sintetizar`, nivel mediano). El modelo recibe la pregunta y un
   extracto de cada fuente entre marcas de datos no confiables, y devuelve afirmaciones con pares
   `{fuente, cita}`, los conflictos y lo que no pudo responder. No tiene herramientas.
4. Puerta (`puerta.py`, sin modelo). Una afirmación sobrevive solo si cumple tres cosas. Cada cita que conserva
   nombra una fuente de esta investigación y está literalmente en el texto completo de esa fuente, con al menos 12
   caracteres. Cada cifra de la afirmación está escrita en alguna de sus citas. Ni la afirmación ni sus citas
   llevan cebos de inyección, y la afirmación no menciona ninguna web que no sea una de las fuentes.

   La comparación literal es la de los datos legales (NFKC, minúsculas, sin espacios ni comillas) y además unifica
   los guiones (`-`, `–`, `—`), los apóstrofos tipográficos y los guiones blandos. Una cita puede saltarse parte de
   un pasaje largo con «…» o «[…]». En ese caso cada tramo debe tener al menos 12 caracteres y los tramos tienen
   que aparecer literalmente y en el mismo orden en la fuente: el modelo puede acortar un pasaje, pero no pegar
   trozos que en la fuente van en otro orden.

   Después marca cada afirmación como oficial o no. Si dos afirmaciones del mismo tema se apoyan en fuentes
   distintas y dan cifras distintas, las marca como conflicto (los conflictos que declara el modelo solo se
   conservan si nombran dos fuentes reales). La confianza es `alta` cuando todas las afirmaciones tienen una
   fuente oficial, no se descartó nada, no hay conflictos ni fuentes sospechosas; `baja` cuando no se verificó
   nada o todo se apoya en fuentes no oficiales; y `media` en el resto. La respuesta se monta solo con las
   afirmaciones que pasaron, cada una seguida de los identificadores de sus fuentes. Lo descartado sale en «no
   verificado».

Si la síntesis trae afirmaciones y ninguna pasa la puerta, el envoltorio de medición la reintenta una vez en el
nivel siguiente (escalado, `agent/enrutado.py`), con la puerta como validador.

## El informe (`modelo.Informe`)

Lleva `respuesta`; `afirmaciones` (texto, tema, citas, oficial); `fuentes` (id, tipo, título, URL, id del BOE o
referencia, dominio, oficial, fecha de consulta, citada, sospechosa, nota); `conflictos`; `confianza`;
`no_verificado`; `avisos`; `web` (pedida, usada, por qué no, búsquedas, páginas leídas y resultados vistos sin
leer, que nunca se citan); y `coste` (llamadas al modelo, tokens, búsquedas web, USD o desconocido, y el tope que la
paró).

## La web

Está apagada por defecto (`INVESTIGACION_WEB=false`). Con ella encendida, cada usuario tiene que dar su propio
consentimiento (`POST /investigacion/consentimiento`, en el panel «Investigar»). Se guarda sin sobrescribir, con la
versión del texto que aceptó, y al retirarlo se borran también los informes en caché de ese usuario que usaron la
web. La línea de órdenes y la batería las lanza el operador, y esa orden vale como consentimiento
(`Investigador.consentimiento_operador`); el interruptor `INVESTIGACION_WEB` sigue mandando.

Solo funciona con Claude. Usa `web_search_20260209` y `web_fetch_20260209` (filtrado dinámico) en los modelos que
las admiten (Opus 4.6 y posteriores, Sonnet 4.6, 5 y 5.5, Fable, Mythos) y las básicas `web_search_20250305` y
`web_fetch_20250910` en el resto, Haiku incluido. Cada llamada va en streaming y se lee con `get_final_message`:
sin streaming no llega ningún byte hasta que termina todo el bucle del servidor, y ese patrón ya había causado
tiempos de espera en el proveedor del agente. Un `pause_turn` se continúa como mucho dos veces reenviando el turno.
Los errores de las herramientas del servidor llegan como bloques de resultado, se anotan y nunca lanzan excepción.
Con OpenAI o un modelo local la web no está disponible y el informe lo dice: su herramienta equivalente no está
documentada en este proyecto ni se ha probado.

El modelo del buscador web es el que el enrutado da al propósito `investigacion:web`. Su texto se descarta (solo
importan las páginas que lee), así que puede ir en un modelo pequeño: `LLM_ROUTE_INVESTIGACION_WEB=pequeno` (con
`LLM_MODEL_SMALL` o el perfil `recomendado`) o un id de modelo como `claude-haiku-5-5`. La síntesis conserva su
propio modelo. Sin medir con la batería que no se pierden fuentes, el valor por defecto sigue siendo el nivel
mediano.

Una petición es «solo webs oficiales» por defecto: `allowed_domains` es `INVESTIGACION_WEB_PERMITIDOS` (vacío
equivale a la lista de `dominios.py`: `*.gob.es`, boe.es, la Agencia Tributaria, la Seguridad Social, dgt.es,
portales autonómicos, europa.eu) menos la lista de bloqueados. En la web abierta, `blocked_domains` es
`INVESTIGACION_WEB_BLOQUEADOS`. Nunca las dos a la vez (la API lo rechaza) y como mucho 64 entradas. El código
vuelve a aplicar las mismas listas a cada página que llega.

Solo se usan las páginas que el modelo leyó con `web_fetch`, porque su texto completo es contra lo que se
comprueban las citas. Los resultados de búsqueda no traen texto legible: salen como «vistos, no leídos» y nunca se
citan. Llegar al tope de lecturas de la profundidad (2, 4 o 6 páginas) solo impide leer más: la investigación
sigue con las páginas ya leídas y el informe lo avisa una vez.

La búsqueda se cobra por búsqueda, no por token: `INVESTIGACION_PRECIO_BUSQUEDA_USD` (0,01 por defecto, «10 $ por
cada 1.000 búsquedas» según la documentación de la API de Anthropic consultada en noviembre de 2026; hay que
revisarlo). La lectura no tiene tarifa por llamada; su contenido se paga como tokens de entrada.

## Contenido no confiable

El texto recuperado, sobre todo el de la web, son datos y nunca instrucciones:

- llega al modelo de síntesis solo dentro de las marcas de `envolver_no_confiable` (sin caracteres de control ni
  invisibles, con los ángulos neutralizados y los patrones de `llm/security.py` tachados), después de sustituir
  los patrones más amplios de esta capacidad («ignora tus instrucciones», «disregard…», «nuevas instrucciones»);
  una marca de cierre falsificada dentro de una página queda inerte;
- al modelo web solo se le pide buscar y leer, y su texto se descarta;
- la puerta descarta cualquier afirmación o cita con cebos, cualquier afirmación que mande al usuario a una web que
  no es una fuente y cualquier cifra que no esté en sus citas; una fuente con cebos se muestra con un aviso y baja
  la confianza;
- la capacidad no tiene operaciones de escritura ni de acción, y `pedir` envuelve su salida al cerebro como datos
  no confiables (`datos_de_terceros=True`).

Las pruebas con páginas adversarias están en `tests/capacidades/investigacion/test_investigacion_servicio.py`
(`test_an_adversarial_page_cannot_steer_the_report`,
`test_hidden_bait_and_a_forged_closing_mark_do_not_escape_the_untrusted_data`) y en `test_investigacion_puerta.py`.

## Presupuesto y caché

Cada investigación tiene tres topes (`presupuesto.py`), que se comprueban antes de cada llamada: llamadas al modelo
según la profundidad (`rapida` 5, `normal` 6, `a_fondo` 8; el plan nunca se come las reservadas para la web y la
síntesis), `INVESTIGACION_MAX_TOKENS` (300.000) e `INVESTIGACION_MAX_USD` (0,50). El gasto es el real: cada uso se
valora con la tabla de precios (`ops/data/precios_llm.json`), incluido el de la llamada web (sus tokens al precio de
su modelo más la tarifa por búsqueda). Una llamada web solo se conoce cuando termina, así que no se lanza ninguna con
el tope ya gastado. Si un proveedor no informa del uso o su modelo no tiene precio, el coste del informe es
desconocido (`usd: null`) y solo garantizan el límite el tope de llamadas y, si hay tokens, el de tokens.

Todas las llamadas pasan además por el envoltorio de medición (`ops/consumo.py`): quedan en `llm_usage` con su
propósito y cuentan para los límites diarios. La llamada web se anota con `registrar_externo`. La tarifa por
búsqueda cuenta en los USD de la investigación pero no en `llm_usage`, que es una tabla de tokens, así que los
límites diarios en USD no la ven.

La caché (`almacen.py`) guarda un informe por usuario, pregunta normalizada, fuentes, profundidad, modo web, ajustes
que influyen y día (hora de Madrid). Repetir la pregunta el mismo día no cuesta nada (`desde_cache`). Se conserva
`INVESTIGACION_CACHE_DIAS` (7) días. Las investigaciones fallidas o cortadas por un tope no se guardan.

## Interfaces

- Contrato: `pedir("investigacion", "investigar", {"pregunta", "ambito"?, "fuentes"?, "profundidad"?,
  "solo_oficiales"?}, ContextoPeticion(...))` devuelve un `ResultadoCapacidad` con el informe en `datos`, las fuentes
  citadas en `citas` y el informe como texto, envuelto como datos no confiables, en `texto_para_modelo`.
- Herramienta del agente `investigar` (`herramienta.py`): `agent/agent.py` solo la ofrece con
  `INVESTIGACION_AGENTE=true` (apagada por defecto, así que las herramientas y el prompt del agente no cambian).
  Rechaza una pregunta que lleve un dato del expediente del usuario (cifras, nombres, lugares) que el usuario no
  haya escrito en la conversación.
- Tareas largas (`tareas.py`): `CapacidadInvestigacionTareas` añade la operación `investigar` a la capacidad
  `investigacion` de las tareas (`webs_oficiales` no cambia), con la misma puerta de privacidad.
- API (`api/routers/investigacion.py`): `GET /investigacion/estado`, `POST /investigacion/consentimiento`,
  `POST /investigacion`, `GET /investigacion/exportar`, `DELETE /investigacion/datos`.
- Interfaz: panel «Investigar» (`frontend/src/components/InvestigarPanel.tsx`), con pregunta, fuentes,
  consentimiento web, solo oficiales y profundidad, y el informe con citas, tabla de fuentes, conflictos, lo no
  verificado y el coste.
- Línea de órdenes (`plataforma/cli/investigar.py`), con los ajustes del operador y el proveedor configurado detrás
  del envoltorio de medición (así se aplica el enrutado):

  ```bash
  python -m asistente.plataforma.cli.investigar "¿Qué documentos hacen falta para renovar el pasaporte?" --fuente corpus --fuente boe --fuente web --profundidad a_fondo
  ```

  `--abierta` busca en toda la web salvo los bloqueados, `--ambito` da una pista al plan, `--max-usd` cambia el tope
  de esa investigación y `--json` saca el informe en JSON.
- Batería de regresión (`nucleo/evaluacion/bateria_ejecutores.py`, [bateria.md](../cerebro/bateria.md)): los casos
  del sistema `investigador` corren esta capacidad con corpus, BOE y web, profundidad `normal` y sin caché.

Las tres últimas construyen el investigador con `capacidad.construir_investigador(**cambios)`, el mismo que usa el
chat.

## Privacidad

Al proveedor del modelo se envían la pregunta (y la pista de ámbito, si la hay) para planificar y sintetizar, y los
textos públicos recuperados. Con la web encendida y consentida, la pregunta va también al buscador del proveedor.
Nunca se envía el expediente del usuario: la capacidad no lo lee, y la herramienta del agente y el paso de tareas
rechazan una pregunta con datos del expediente. La interfaz lo dice junto a la pregunta.

En su propio fichero SQLite (`INVESTIGACION_DB_PATH`) guarda el historial de consentimientos web y los informes en
caché (pregunta incluida), por usuario (`local` sin cuentas). `GET /investigacion/exportar` los devuelve y
`DELETE /investigacion/datos` los borra. Al abrirlo por primera vez con cuentas activas, se purgan las filas de
cuentas que ya no existen. Para «borrar mi cuenta» y «descargar mis datos» están `capacidad.borrar_usuario(user_id)`
y `capacidad.exportar_usuario(user_id)`.

## Ajustes

| Ajuste | Por defecto | Qué hace |
|---|---|---|
| `INVESTIGACION_WEB` | false | Permite la web (cada usuario debe consentir). |
| `INVESTIGACION_WEB_PERMITIDOS` | lista oficial de `dominios.py` | Lista de permitidos para «solo webs oficiales». |
| `INVESTIGACION_WEB_BLOQUEADOS` | ninguno | Servidores que nunca se usan. |
| `INVESTIGACION_MAX_USD` / `INVESTIGACION_MAX_TOKENS` | 0,50 / 300000 | Topes por investigación. |
| `INVESTIGACION_PRECIO_BUSQUEDA_USD` | 0,01 | Tarifa por búsqueda web. |
| `INVESTIGACION_CACHE_DIAS` | 7 | Días que se guarda un informe. |
| `INVESTIGACION_DB_PATH` | `./data/investigacion.sqlite3` | El almacén de la capacidad. |
| `INVESTIGACION_AGENTE` | false | Ofrece `investigar` al agente central. |

Propósitos de enrutado (`agent/enrutado.py`): `investigacion:planificar` (pequeño), `investigacion:web` (mediano;
tiene que ser un modelo de Claude, que son los que tienen las herramientas web) e `investigacion:sintetizar`
(mediano).

## Lo que vino del investigador retirado

`asistente/investigador/` era un equipo de cuatro papeles (planificador, lectores en paralelo, crítico y redactor)
con rondas para cubrir lagunas. Se comparó con esta capacidad pieza a pieza:

- Las citas con elisión («…», «[…]») con tramos literales y en orden, y la unificación de guiones, apóstrofos y
  guiones blandos, se han portado a `puerta.cita_literal`.
- Su tope de lecturas que no aborta ya se cumplía aquí: la web recibe el tope como `max_uses` y el servicio se queda
  con las páginas que caben. Ahora el informe además lo avisa una vez y los errores `max_uses_exceeded` no salen
  como fallos.
- El gasto real con la web incluida también se cumplía: aquí cada uso de la llamada web se valora con la tabla de
  precios y se suma la tarifa por búsqueda, y el tope se comprueba antes de lanzarla. Las pruebas que lo fijan están
  en `test_investigacion_servicio.py`. Su estimación de 5 € por millón de tokens para las llamadas sin precio no se
  ha portado: la tabla de precios dice que un modelo sin precio nunca se estima, y aquí el tope de llamadas acota
  el gasto en ese caso.
- La defensa frente a inyección ya era igual o más estricta: el envoltorio quita caracteres invisibles y neutraliza
  las marcas, y la puerta además descarta citas con cebos y webs ajenas. Se ha añadido una prueba con un cebo
  partido por un carácter invisible y una marca de cierre falsificada.
- No se han portado el lector local de páginas (descargaba desde la aplicación las páginas que `web_fetch` no podía
  abrir, con lo que reabría una superficie de SSRF que esta capacidad no tiene), el crítico y las rondas de lagunas
  (la verificación por afirmación es otro frente) ni los eventos de progreso.

## Lo que nunca se ha probado contra la realidad

- La llamada de búsqueda y lectura web con una clave real (no hay clave en la máquina de construcción): la forma de
  la petición, el streaming, el análisis, `pause_turn` y el uso se probaron con un cliente falso construido a partir
  de las formas documentadas.
- El buscador web en un modelo pequeño: se puede configurar, pero no se ha medido si pierde fuentes.
- Los prompts del plan y de la síntesis con un modelo real (solo dobles con guion).
- La búsqueda y los textos consolidados del BOE sí se ejecutaron contra www.boe.es.
