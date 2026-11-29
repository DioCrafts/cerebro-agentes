# Contrato de la cuenta y de la pantalla «Hoy»

Para quien haga el frontend de «Hoy» y la migración de las pantallas a la cuenta. La decisión está en el
[ADR 0010](../adr/0010-lo-personal-es-de-la-cuenta.md). Los tipos salen de `frontend/openapi.json` y el cliente es
`frontend/src/apiCuenta.ts`.

## La cuenta

Cada persona tiene un expediente, y su `case_id` es el que piden todos los endpoints «por caso» (`apiCorreo`,
`apiMemoria`, `apiModulos`, avisos, tareas, consejo), se abra la conversación que se abra.

- `GET /cuenta` devuelve `{case_id, owner_id, ejercicio, casos_fusionados, creada_el}` y crea el expediente la
  primera vez. Con cuentas (`AUTH_MODE=required`) decide la sesión. Sin cuentas hay que mandar `?user_id=` con el
  mismo id que se manda a `POST /cases` (hoy, `haciendagpt_user_id` de `localStorage`). Sin él responde 422.
- `POST /cases` sigue existiendo y devuelve siempre el mismo expediente para la misma persona; `periodo_fiscal` solo
  se usa si lo crea. Responde un `GemeloDigital` (`gemelo_id`, no `case_id`): `api.ts` lo adapta a `CaseState` con
  `caseStateDe`, así que las pantallas actuales no cambian. Antes el cliente mandaba `tax_period` y `jurisdiction`
  y el backend respondía 422; ya manda `periodo_fiscal`.
- Los `caseId` que el navegador guardó por conversación siguen valiendo: la API los reescribe al de la cuenta. Se
  puede dejar de guardar un `caseId` por conversación y pedir `GET /cuenta` una vez por sesión.
- Cada hecho fiscal trae `ejercicio` (`"2025"`); los del hogar y los de los módulos lo traen a `null`. `ejercicio`
  de la cuenta es el año de trabajo.
- `GET /cuenta/historial` devuelve lo que se descartó al fusionar los casos antiguos (`tabla: "hechos"`, `clave` es el
  nombre del dato y `datos.value`, el valor que perdió).

## La bandeja: `GET /cuenta/bandeja`

Es de solo lectura y se puede pedir cada vez que se abre «Hoy». Devuelve:

- `hoy` (fecha de España) y `generada_el`.
- `visto_bueno`: lo que espera el visto bueno de la persona, del más nuevo al más antiguo. `fuente` es una de
  `accion`, `paso_tarea`, `tarea_propuesta`, `correo` o `consejo`. Cada elemento trae `titulo`, `detalle`,
  `creada_el` y dos respuestas, `confirmar` y `rechazar`, con la forma `{ruta, cuerpo}`: se contesta con un `POST`
  a `ruta` (cuerpo `{}`), que es el endpoint de siempre de esa fuente. `responder()` del cliente lo hace.
  - En una acción: `origen` (`especialista`, `tarea`, `cliente_mcp`, `navegador`, `correo`, `usuario`), `modulo`,
    `datos_que_salen` (lista de `{etiqueta, valor}` para enseñar tal cual; un fichero viene como «(fichero
    adjunto)»), `reversible`, `destinatario` y `conversacion_id`, con el que se puede enlazar a la conversación.
  - En el consejo: `coste_estimado_usd` y `tope_usd`, que hay que enseñar antes de confirmar.
  - `admite_regla: true` significa que se puede ofrecer «No volver a preguntar» (solo acciones que se deshacen).
- `plazos`: ordenados por fecha. `fuente` es `aviso`, `tarea` o `correo`. `dias_restantes` se calcula en cada
  petición (negativo si ya pasó) y `urgencia` vale `vencido`, `hoy`, `pronto` (7 días o menos) o `mas_adelante`. Los
  avisos traen `importe` cuando lo hay.
- `en_marcha`: tareas activas, pausadas o esperando, sesiones del consejo deliberando y tareas del navegador, con
  `estado` y `detalle` (en las tareas, «3 de 5 pasos»).
- `novedades`: lo de los últimos 7 días. Avisos sin fecha (`leida`), acciones que se hicieron o fallaron (`es_error`,
  y `por_regla` si las hizo una regla sin preguntar), y tareas y sesiones del consejo terminadas.
- `contadores`: `visto_bueno`, `plazos_vencidos`, `plazos_esta_semana`, `en_marcha` y `novedades_sin_leer`, para
  insignias.
- `fuentes_con_error`: las fuentes que no se pudieron leer esta vez. El resto de la bandeja es correcto; conviene
  avisar de que falta algo, sin dar la pantalla por vacía.

`getBandeja()` descarta los elementos de una `fuente` o `urgencia` que el cliente no conozca, para que un backend
más nuevo no rompa `FUENTE_LABEL` ni `URGENCIA_LABEL`.

## «No volver a preguntar»

- `POST /cuenta/reglas` con `{modulo, herramienta, destinatario}` (sale del elemento de la bandeja). Repetir la misma
  regla devuelve la existente. Si la acción no se puede deshacer, responde 409 con el texto que hay que enseñar.
- `GET /cuenta/reglas` lista las reglas con su `descripcion` («Agenda — Crea un recordatorio») y
  `DELETE /cuenta/reglas/{id}` borra una (204).
- La regla cubre ese destinatario y no otros. Una acción que la cumple se hace sin pasar por la bandeja y aparece
  en `novedades` con `por_regla: true`.
- Hoy ninguna herramienta real está marcada como reversible, así que `admite_regla` siempre llega a `false` hasta
  que un módulo lo declare.

## Cambios en los tipos

`AccionPendiente` y `Fact` tienen campos nuevos que la API siempre manda. En `apiModulos.ts` y `api.ts` son
opcionales, para que los objetos que se crean en el cliente (fixtures, actualizaciones optimistas) no tengan que
inventarlos.

Al regenerar los tipos quedan tres errores de `typecheck` que no vienen de este cambio: el backend de main añadió
campos a la respuesta del cerebro (`artefactos`, `avisos_puertas_dominio`, `expediente_consejo_id`,
`sugiere_consejo`; afecta a `DictamenConsejo.tsx` y `ProcedenciaRespuesta.test.tsx`) y quitó `jurisdiction` de
`ObligationCandidate` (`ObligationCard.test.tsx`).
