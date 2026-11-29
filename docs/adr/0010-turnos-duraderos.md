# Turnos duraderos, conversaciones en el servidor y encargos

Estado: aceptado (29 nov 2026).

## Contexto

Hasta ahora un turno del chat vivía en la petición `POST /agent/stream`. Si el cliente se iba (recarga, cambio de pestaña en el móvil, túnel sin cobertura), `_eventos_del_turno` ponía el testigo de cancelación y el turno se paraba en la siguiente llamada al modelo. La respuesta ya pagada se perdía, y el frontend solo tenía el turno en memoria (`shell/turnoEnCurso.ts`). Las conversaciones estaban en `localStorage`, con un máximo de 40 por navegador. La investigación era un `POST` síncrono: al cambiar de conversación el cliente abortaba la petición y el informe no se guardaba en ningún sitio. Las auditorías del 28 y del 29 de noviembre señalaron esto como el principal límite del producto. El consejo y las tareas del navegador ya sobrevivían a una reconexión porque su estado está en SQLite y se sirve con `Last-Event-ID`.

## Decisión

El paquete `asistente/plataforma/turnos` guarda el turno y lo separa de la petición HTTP.

- Cada pregunta es una fila de `turnos` y cada evento que emite es una fila de `turno_eventos` con su número (`seq`). El primer evento, `turno`, lleva `{turno_id, conversacion_id}`. El `id:` de cada trama SSE es ese `seq`, así que `GET /turnos/{id}/eventos` con `Last-Event-ID` devuelve exactamente lo que faltó y después sigue en directo. Es el mismo patrón del consejo, salvo que aquí el id es un número de secuencia y no un resumen del estado: los eventos de un turno se acumulan, no se sustituyen.
- El turno corre en un hilo propio (`vivos.GestorTurnos`). Los eventos van a memoria al instante y a SQLite cada medio segundo. Mientras corre, el proceso actualiza `turnos.actualizado` cada 10 s. Si ese latido lleva 60 s parado, quien lea el turno lo cierra como `interrumpido`.
- Cuando se va el último oyente, el turno sigue `TURNO_MARGEN_DESCONEXION_SEGUNDOS` (300 por defecto) esperando a que alguien vuelva; si nadie vuelve, se cancela como `abandonado`. Con 0 se recupera el comportamiento anterior. Antes de ese plazo solo lo para «Detener» (`POST /turnos/{id}/detener`). La parada pedida desde otro proceso se escribe en la fila y la recoge el proceso que corre el turno.
- Al cerrar el turno se guardan el estado, la respuesta (`AgentResponse`) o el error, la duración y el coste. Cada llamada al modelo ya lleva en `llm_usage` su duración (`duration_s`) y su turno (`turn_id`), según la migración 2 de `consumo` que introdujo 2904d36. El turno duradero pasa su propio id (`tur_…`) como `turn_id` y el evento de auditoría `agent_answer` lo repite. El coste del turno es la suma de sus llamadas (`ConsumoStore.coste_de_turno`), y `consumo turno tur_…` las lista una a una. La investigación hace lo mismo con su id (`enc_…`).
- Las conversaciones son filas de `conversaciones` con clave (propietario, id). El id es el del cliente, así que `/c/<id>` no cambia. Se sirven en `/chats` porque `/conversaciones` ya lo usa la memoria. `POST /chats/importar` acepta el formato de `frontend/src/lib/storage.ts` una vez y no vuelve a escribir una conversación que ya exista.
- La investigación es un encargo guardado (`POST /encargos/investigacion`, respuesta 202). Corre en un hilo con su propio testigo de cancelación, con como mucho `ENCARGOS_MAX_INVESTIGACIONES_SIMULTANEAS` a la vez, y guarda el informe en `encargos`. `GET /encargos` junta investigaciones, tareas de varios pasos, sesiones del consejo y misiones del navegador con cuatro estados comunes: `en_marcha`, `espera_visto_bueno`, `terminado` (con su `desenlace`) y `fallido`.
- Si un turno de más de `TURNO_AVISO_LARGO_SEGUNDOS` (30) o una investigación terminan sin ningún flujo abierto que los siga, sale un aviso push con un texto fijo y un enlace (`/c/<id>` o `/encargos/investigacion/<id>`). No lleva nada de la pregunta ni de la respuesta.

## Consecuencias

- Recargar la página o perder la cobertura ya no tira la respuesta. El cliente que vuelve se reengancha al turno, que sigue gastando hasta 5 minutos aunque nadie lo mire. El margen es configurable por ese motivo.
- Un turno ocupa su plaza de `AGENT_MAX_TURNOS_SIMULTANEOS` hasta que termina de verdad, no hasta que se cierra la conexión.
- Con varios procesos de API, quien sigue un turno desde otro proceso lo lee de SQLite cada medio segundo, y el proceso que lo corre no se entera de ese oyente: el margen de desconexión cuenta solo los oyentes locales. Con sesiones pegajosas no pasa.
- Las respuestas del chat ya se guardan en el servidor. La exportación de la cuenta las incluye en `chats` y el disparador `turnos_borrar_con_usuario` las borra con la cuenta.
- `POST /investigacion` sigue igual (síncrono) para los clientes que lo usan; la interfaz nueva debería pasar a `/encargos/investigacion`.
- El consejo, las tareas y el navegador mantienen sus propios endpoints para actuar. `/encargos` solo los lista, y no añade avisos push a esos tres tipos.
