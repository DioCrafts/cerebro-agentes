# Una sola función para las puertas de efecto

Estado: borrador (se numera al integrar).

## Contexto

La auditoría del 28 de noviembre de 2026 (commit `fc1541c`) contó diez sitios que llamaban a `HerramientaModulo.ejecutar`, cada uno con su copia de las reglas, y de esa duplicación salió un fallo real: la marca de datos de terceros no pasaba de un especialista a otro (PR #29). Rehecho el inventario sobre `929cd38`, ya sin modo fiscal, eran doce llamadas en once ficheros:

| Sitio | Quién escribe los argumentos | Qué aplicaba |
|---|---|---|
| `cerebro/colaboracion/modulos.py`, `_Caja` | el modelo (especialista del chat) | `actua` pendiente; conector manchado pendiente; escrituras de `prepara` retenidas tras terceros; marca; procedencia |
| `agent/tools.py`, `Toolbox._directa` | el modelo (asesor fiscal) | solo `lectura` (filtrado al construir); sin procedencia; sin marca |
| `agent/especialistas.py`, `ModuleToolbox` | el modelo (especialista de una tarea larga) | lo mismo que `_Caja`, sin procedencia y con un `bool` propio como marca |
| `tareas/motor.py`, paso `calculo` y paso `accion` | el planificador (un modelo) | `calculo` sin `actua` ni escrituras; `accion` solo `actua`, como pendiente con id fijo; sin procedencia |
| `plataforma/mcp/servidor.py` | un cliente externo | `actua` pendiente; escrituras de `prepara` retenidas; `lectura` sin `registrar`; tope de 10 acciones por sesión |
| `api/routers/modulos.py`, `POST /modulos/{clave}/herramientas/{nombre}` | la persona | `actua` pendiente; auditoría con nombres de argumentos (salvo en `actua`) |
| `api/routers/modulos.py`, `POST /acciones/{id}/confirmar` | la persona, que confirmó | solo `actua` y `prepara` |
| `navegador/tareas.py`, importación de la descarga | el guion o el sitio declara la herramienta | sin `actua`; auditoría con nombres |
| `correo/propuestas.py`, propuesta confirmada | la persona, que confirmó | sin `actua` |
| `modulos/datos.py`, dato declarado entre ámbitos | la declaración `ofrece` | solo `lectura`, sin escrituras |
| `evaluacion/cifras.py` | el fichero de casos | sin `actua` |
| `evaluacion/modulos.py` | el fichero de casos | nada: ejecutaba cualquier efecto |

Además, cuatro de ellos construían la `AccionPendiente` a mano y tres pegaban su propia etiqueta de borrador.

Comparando las copias salieron cuatro diferencias que eran fallos:

1. Tras leer datos de terceros solo se retenían las escrituras de una `prepara`. Una `lectura` que guarda lo que lee, como `suscripciones_analizar_extracto`, seguía escribiendo en el expediente lo que un correo hubiera dictado al modelo.
2. La confirmación solo aceptaba `actua` y `prepara`. Una lectura de conector retenida porque el turno había leído datos de terceros quedaba como acción pendiente, pero al confirmarla la API respondía 409 («ya no es una acción»): no se podía ejecutar nunca.
3. El especialista de las tareas largas llamaba a sus herramientas sin `ContextoModulo.procedencia`. Las calculadoras de luz, suscripciones, ayudas e hipoteca daban por buena cualquier cifra como «dato de quien pide el cálculo», así que el modelo podía hacer una cuenta de cabeza y blanquearla con la calculadora. El paso `calculo` de una tarea tenía el mismo hueco con los argumentos del planificador.
4. La evaluación de módulos (`ejecutar_caso`) ejecutaba la herramienta que nombrara el caso, también una que actúa. Hoy ningún caso lo hace; la puerta no dependía de eso.

Las demás diferencias eran de forma: el texto del aviso de acción pendiente, la etiqueta del borrador, qué se audita y cuándo.

## Decisión

`asistente/nucleo/modulos/puertas.py` tiene la única función que ejecuta una herramienta de módulo, `ejecutar_herramienta(modulo, herramienta, argumentos, contexto, *, politica, terceros, bandeja, auditar)`. Devuelve una `Salida` con uno de cuatro desenlaces (`ejecutada`, `pendiente`, `rechazada`, `fallida`), el resultado de la herramienta si llegó a correr, la acción pendiente si la hay y el motivo. Cada llamador decide qué hace con ella (un `ToolOutcome` para el modelo, una respuesta HTTP, una `Respuesta` MCP), pero ninguno decide si la herramienta corre.

Lo que cambia de un llamador a otro es una `Politica` con cinco campos: los efectos que se ofrecen por ese camino, si la dueña ya confirmó la llamada, si el otro lado cuenta como manchado desde el principio, si los argumentos los escribió un modelo y el tipo de evento de auditoría. Hay una constante por clase de llamador (`POLITICA_ESPECIALISTA`, `POLITICA_DIRECTA`, `POLITICA_TAREA_CALCULO`, `POLITICA_TAREA_ACCION`, `POLITICA_CLIENTE_MCP`, `POLITICA_USUARIO`, `POLITICA_CONFIRMADA`, `POLITICA_PROPUESTA_CORREO`, `POLITICA_NAVEGADOR`, `POLITICA_DATO_DECLARADO`, `POLITICA_EVALUACION`), cada una con el motivo escrito al lado. Lo que guarda las acciones también varía: el turno del chat las acumula en memoria, el servidor MCP reutiliza una idéntica y corta en 10, la tarea les da un id fijo para no duplicarlas al repetir una pasada. Eso es la `bandeja`, una función que recibe la acción y devuelve la que guardó, o lanza `AccionNoAdmitidaError` con el motivo.

Las puertas van siempre en este orden:

1. El efecto se ofrece por este camino. Si no, se rechaza antes de nada.
2. Si los argumentos los escribió un modelo, el contexto lleva `procedencia`. Si falta, es un error de programación (`PuertaMalConfiguradaError`), no un rechazo: así un llamador nuevo no puede olvidarla en silencio.
3. Una `actua` sin confirmar queda pendiente y no corre.
4. Una herramienta que saca sus argumentos del equipo (`sale_del_equipo`) queda pendiente si el turno está manchado.
5. Con el turno manchado, todo lo que la herramienta escriba por `registrar` se captura, sea cual sea su efecto declarado.
6. La herramienta corre protegida: una excepción o un resultado que no es `ResultadoHerramienta` es un desenlace `fallida`.
7. Si el resultado trae las marcas de datos no confiables, se marca el turno (`terceros`, el `threading.Event` que comparten las copias del contexto desde el PR #29).
8. Si hubo escrituras capturadas y la herramienta no dio error, la llamada queda pendiente con el borrador que calculó.
9. Si la política lo pide, se audita la llamada con los nombres de los argumentos, nunca sus valores, y el desenlace.

El orden tiene su razón. Lo que se puede rechazar sin ejecutar nada va primero, para que una llamada rechazada no deje ningún rastro. Las dos puertas que impiden ejecutar (3 y 4) van antes de ejecutar. La captura de escrituras tiene que estar puesta antes de que la herramienta corra. La marca solo puede venir después del resultado que la trae. La auditoría va al final porque registra el desenlace. Actuar va antes que salir del equipo para que una `actua` que además sale del equipo se presente como lo que es, una acción.

Las cuatro diferencias que eran fallos quedan resueltas por las propias puertas. La 5 vale para cualquier efecto. `POST /acciones/{id}/confirmar` usa `POLITICA_CONFIRMADA`, que acepta cualquier efecto: una acción solo existe si una puerta la creó, y confirmarla es justo lo que esa puerta pedía. El `Coordinador` de las tareas crea en cada consulta una `ProcedenciaCifras` con la pregunta y su propio registro de evidencias, y el paso `calculo` usa el objetivo de la tarea, que es texto de la persona (lo exige `crear_tarea`). La evaluación usa `POLITICA_EVALUACION`, que no ofrece `actua`.

Dos casos se quedan con una política distinta a propósito. El servidor MCP cuenta como turno manchado desde la primera llamada, como ya decía el ADR 0008: ahora también una `lectura` que escribe deja la escritura pendiente, donde antes se ejecutaba sin `registrar` y no guardaba nada. La importación del navegador escribe sin preguntar aunque el fichero venga de una web, porque la herramienta la declara el operador en el guion o el sitio, los argumentos los pone el código (`{"csv": texto}`) y la tarea la inició la persona para eso.

Lo que no pasa por aquí:

- Las operaciones de capacidades tienen su propia función única, `capacidades/peticion.pedir()`, con consentimiento, esquemas y envoltorio de datos de terceros. Las herramientas del módulo de conectores llaman a `pedir()` por dentro, de modo que pasan por las dos.
- El tamaño y el esquema de los argumentos en el servidor MCP se comprueban en `llamar()`, que también atiende capacidades, y su auditoría (`mcp_herramienta`) cubre las dos clases de llamada. Por eso esa política no usa `auditoria`.
- Los topes por pregunta (pasos de `run_subagent`, llamadas al modelo, presupuesto diario) son del bucle, no de una llamada a herramienta.

`tests/modulos_nucleo/test_puertas.py` ejercita cada puerta a través de la función, el orden entre ellas y los cuatro fallos por el llamador real. Un test recorre el árbol sintáctico de `asistente/` y falla si aparece un `.ejecutar` que no esté en `puertas.py` ni en la lista de los que no son herramientas de módulo (el despachador, el optimizador fiscal, las operaciones de capacidades…). Esa lista tampoco puede guardar entradas que ya no existen.

## Consecuencias

- Doce llamadas a `HerramientaModulo.ejecutar` pasan a una. Desaparecen `Coordinador.proponer_accion`, `Coordinador.leyo_no_confiable` (ahora `marca_terceros`, un `Event` como el del turno), `_Caja._proponer_accion`, `especialistas._render`, `_pendiente` del servidor MCP y la construcción a mano de la acción en el paso `accion` de las tareas y en la API.
- Una acción pendiente del chat sin expediente responde con un texto genérico («solo puede quedar pendiente de confirmación en un expediente»), igual en todos los caminos.
- La etiqueta de borrador es una sola: «BORRADOR (no se ha guardado, enviado, firmado ni contratado nada)».
- La API audita ahora también la llamada a una `actua` desde la interfaz y la que falla, con el campo `desenlace`. El navegador audita también el rechazo.
- Cuando un cliente MCP llama a una `lectura` que guarda datos, antes la lectura corría sin guardar nada; ahora deja una acción pendiente, que cuenta para el tope de 10 por sesión.
- Una herramienta nueva de un módulo no necesita nada: hereda las puertas. Un llamador nuevo tiene que elegir una política, y si su caso no encaja en ninguna, añadir una con su motivo, no copiar las reglas.

## Enrutado por dificultad

Las puertas no llaman a ningún modelo y no necesitan sitio para el enrutado (`enrutado.en_turno`, `escalar`, ver `docs/operacion.md`). Una herramienta que sí usa un modelo lo hace a través de `pedir()`, que re-propone el proveedor con el `proposito` de la operación; ahí es donde mira el enrutado. Si algún día una puerta necesitara decidir con un modelo, por ejemplo clasificar si unos argumentos llevan datos del expediente antes de dejarlos salir, el proveedor entraría como un campo más del contexto que recibe `ejecutar_herramienta`, ya medido y con su propósito, igual que hoy lo reciben los especialistas.
