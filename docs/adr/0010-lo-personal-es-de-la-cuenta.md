# ADR 0010: Lo personal es de la cuenta, no de la conversación

- Estado: Aprobado
- Fecha: 2026-11-29
- Decisores: Plataforma del asistente
- Ámbito: `asistente/plataforma/cuenta`, `POST /cases`, el router `/cuenta`, `AccionPendiente`
  (`asistente/nucleo/modulos/acciones.py`), `Fact.ejercicio` y los clientes `frontend/src/api*.ts`
- Origen: auditoría de UX del 29 de noviembre de 2026, problema de gravedad 4

## 1) Contexto

El frontend creaba un caso nuevo por conversación (`frontend/src/shell/useConsulta.ts`) y todo lo personal colgaba
de ese `case_id`: los hechos del expediente, los avisos, las acciones pendientes, las tareas, las decisiones
recordadas y la conexión de Gmail con sus propuestas. Al pulsar «Nueva», la persona perdía sus datos y sus avisos,
y si conectaba Gmail en una conversación, la siguiente no lo veía. El ejercicio fiscal era un atributo del caso
(`periodo_fiscal`), de modo que tener dos años obligaba a tener dos casos.

Casi todos los almacenes guardan su `case_id` en la misma base SQLite (`DECISION_STATE_DB_PATH`); el inventario del
29 de noviembre encontró 28 tablas con esa columna.

## 2) Decisión

1. Un expediente por cuenta. `cuenta_expedientes` asocia cada dueño con un único `gemelo_digital`. El dueño es
   el usuario de la sesión con `AUTH_MODE=required` y, sin cuentas, el `user_id` que manda el cliente (el usuario
   único de una instalación personal). `POST /cases` pasa a ser idempotente: devuelve el expediente de la cuenta y
   solo lo crea la primera vez. Ningún almacén cambia de esquema; al ser el mismo `case_id` en todas las
   conversaciones, lo que guardan pasa a ser de la cuenta, y las conversaciones siguen leyendo y escribiendo igual.
2. El ejercicio es un atributo del dato. `Fact.ejercicio` guarda el año para el que se dio un hecho fiscal (los
   del vocabulario `FISCAL_FACT_TYPES`, salvo `periodo_fiscal` y los del hogar). Cada guardado del expediente sella
   el año de trabajo en los hechos fiscales nuevos que no lo traen, escriba quien escriba: el turno, una edición o un
   módulo. El expediente sigue teniendo un año de trabajo (`periodo_fiscal`).
3. Migración con copia previa. `asistente/plataforma/cuenta/fusion.py` fusiona los casos de cada dueño. Antes de
   tocar nada hace una copia consistente de la base (la API de copia de SQLite, cifrada con `PLATAFORMA_CLAVE_COPIAS`
   si está definida, en `copias-cuentas/` junto a la base); si la copia falla, no cambia nada. Después, todo va en una
   sola transacción. Se ejecuta al arrancar la API (`MIGRACION_CUENTAS_AUTOMATICA=false` lo desactiva) y a mano con
   `python -m asistente.plataforma.cli.plataforma cuentas [--dry-run]`. Volver a ejecutarla no hace nada.
4. Regla de conflictos: gana el dato más reciente y el anterior va al historial. Superviviente: el expediente ya
   registrado o, si no lo hay, el caso actualizado más recientemente, que conserva su id. Si dos casos tienen el
   mismo hecho, se queda el de `updated_at` más reciente; el otro se guarda en `cuenta_fusion_historial` (con su valor
   y su año) y en la auditoría del expediente (`hecho_sustituido_en_fusion`). Las filas de las demás tablas se mueven
   al superviviente, incluido el `case_id` que llevan dentro del JSON. Cuando una tabla admite una sola fila por caso
   y clave (una conexión de Gmail, un aviso por clave), se queda la del caso más reciente y la otra va al historial,
   sin secretos: el token cifrado de una conexión descartada se elimina. Borrar un dato
   (`DELETE /cases/{id}/facts/{nombre}`) borra también su historial.
5. Los ids antiguos siguen funcionando. Cada caso fusionado queda en `cuenta_alias`. Un middleware ASGI
   (`cuenta/alias.py`) reescribe el id antiguo al de la cuenta en la ruta (`/cases/{id}/…`), en la query
   (`?case_id=`) y en el `case_id` del cuerpo JSON, antes de la comprobación de propiedad. Es temporal: se retira
   cuando el frontend deje de guardar un `caseId` por conversación.
6. La acción pendiente dice de dónde viene. `AccionPendiente` gana `origen` (especialista, tarea, cliente_mcp,
   navegador, correo o usuario), `datos_que_salen` (etiquetas para una persona, sacadas del `title` o la
   `description` del esquema; un fichero aparece como «fichero adjunto»), `reversible`, `destinatario` y
   `conversacion_id`. El `resumen` ya no lista los argumentos por su nombre interno. Las acciones guardadas antes se
   leen con valores por defecto (`origen="especialista"`, `reversible=false`).
7. Bandeja de la cuenta. `GET /cuenta/bandeja` reúne lo que espera visto bueno (acciones de módulos, pasos de
   tareas que preguntan, tareas propuestas, propuestas de correo y sesiones del consejo con su coste estimado), los
   plazos ordenados por fecha con `dias_restantes` calculado en cada petición con el día de España, los encargos en
   marcha y las novedades de los últimos 7 días. Es de solo lectura; una fuente que falla se registra en el log y
   sale en `fuentes_con_error`, sin vaciar el resto.
8. «No volver a preguntar» solo para lo que se deshace. `cuenta_reglas` guarda (módulo, herramienta,
   destinatario). Solo se admite para herramientas declaradas `reversible=True` en `HerramientaModulo`, y la regla se
   vuelve a comprobar al aplicarla: si la herramienta deja de ser reversible, se pregunta otra vez. Cuando se guarda
   una acción que cumple una regla, se ejecuta por el mismo camino que una confirmación manual
   (`routers/modulos.ejecutar_accion`), queda auditada como `accion_confirmada_por_regla` y aparece en las
   novedades con `por_regla`. Ninguna herramienta actual se declara reversible: cada módulo tiene que optar por ello.

## 3) Consecuencias

- «Nueva» ya no pierde nada: hay un test que lo comprueba (`tests/cuenta/test_bandeja.py`).
- Los datos de dos ejercicios conviven en un expediente, pero sigue habiendo un valor por nombre de hecho. Si 2025 y
  2026 tienen valores distintos del mismo hecho, gana el más reciente y el otro queda en el historial. Guardar a la
  vez varios años del mismo hecho exige cambiar el motor de reglas, que hoy espera un valor por nombre.
- La fusión no ejecuta los ganchos de guardado del expediente (el outbox de eventos): cambia dónde están los datos,
  no qué dicen.
- Si se descarta la conexión de Gmail de un caso antiguo, no se revoca en Google: la persona la ve en su cuenta de
  Google y puede quitarla allí.
- Los tests que creaban dos casos del mismo usuario y esperaban que fueran independientes tienen que usar usuarios
  distintos.
