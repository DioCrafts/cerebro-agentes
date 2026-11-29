# Privacidad y datos personales en HaciendaGPT

> **Qué es este documento y qué no es.** Describe lo que hace el *software* con los datos
> personales y lo que queda en manos de quien lo despliega (el «operador»). Es trabajo de
> ingeniería: cuentas, aislamiento entre usuarios, consentimientos, exportación y borrado.
> **No es un aviso de privacidad, no es asesoramiento jurídico y no convierte un despliegue en
> conforme con el RGPD ni con la LOPDGDD.** La sección [Lo que el operador tiene que hacer](#lo-que-el-operador-tiene-que-hacer)
> enumera lo que ningún programa puede resolver por él.

Las referencias a artículos remiten al Reglamento (UE) 2016/679 (RGPD,
[DOUE-L-2016-80807](https://www.boe.es/buscar/doc.php?id=DOUE-L-2016-80807)) y a la Ley Orgánica
3/2018 (LOPDGDD, [BOE-A-2018-16673](https://www.boe.es/buscar/act.php?id=BOE-A-2018-16673)). Se
han cotejado los números y títulos de los artículos citados con esos textos en boe.es (12-11-2026);
sirven para orientar la lectura, no para sustituirla.

## Por qué importa aquí

Un expediente de HaciendaGPT contiene datos fiscales (ingresos, retenciones, patrimonio), datos
familiares (estado civil, hijos, ascendientes a cargo, que son datos de terceros) y, cuando el
usuario los aporta para una deducción o un mínimo, **datos de discapacidad**, que son datos
relativos a la salud: una categoría especial cuyo tratamiento está prohibido salvo las excepciones
del art. 9 RGPD.

## Dos modos de funcionamiento

`AUTH_MODE` (variable de entorno, ver `asistente/plataforma/settings.py`):

| Valor | Comportamiento |
|---|---|
| `off` (por defecto) | Sin cuentas. **Cualquiera que conozca el identificador de un expediente puede leerlo y modificarlo.** Solo es aceptable en un equipo de un único usuario o en desarrollo. Nada de lo descrito abajo sobre cuentas, consentimientos, exportación o borrado está activo. |
| `required` | Cada petición sobre un expediente exige sesión; un expediente solo es visible para la cuenta que lo creó. Es el modo para cualquier despliegue con datos de personas reales. |

Un valor desconocido impide arrancar el servicio (una errata no debe dejar los expedientes abiertos).

Lo que sigue describe el modo `required`.

## Qué datos se guardan y dónde

Casi todo lo persistente está en **un único fichero SQLite** (`DECISION_STATE_DB_PATH`, por defecto
`./data/decision_state.sqlite3`), más sus ficheros `-wal` y `-shm`. La excepción es la memoria de conversaciones,
que vive en la base PostgreSQL de Hindsight (ver «Memoria de conversaciones» más abajo).

| Tabla | Contenido | Observaciones |
|---|---|---|
| `users` | Identificador, correo normalizado, huella de la contraseña, fecha de alta | La contraseña nunca se guarda: se deriva con scrypt (sal aleatoria por usuario; el coste se guarda con la huella). |
| `auth_sessions` | SHA-256 del token de sesión, usuario, alta, caducidad, revocación | El token solo lo tiene el navegador. Caduca a las `AUTH_SESSION_TTL_HOURS` horas (24 por defecto). |
| `user_consents` | Tipo, concedido/retirado, fecha y hora, versión del texto | Solo se añaden filas: el historial es la prueba del consentimiento. |
| `case_owners` | Qué cuenta es dueña de cada expediente | |
| `case_states` | El expediente: hechos fiscales, familiares y de discapacidad, datos pendientes, obligaciones candidatas | JSON en claro. |
| `audit_events` | Rastro de cada expediente: **el texto de cada pregunta del usuario y de cada respuesta** (la respuesta, hasta 20.000 caracteres), los hechos editados, las herramientas usadas, las afirmaciones verificadas, el nombre de los documentos analizados y, con el cerebro del hogar, su informe del turno (plan, especialistas, cifras y su origen, ids de los recuerdos usados —no su texto—), la variante de instrucciones y el modelo de cada propósito | Contiene, por tanto, datos personales en texto libre. Olvidar un recuerdo de «Lo que sé de ti» no lo borra de las preguntas y respuestas ya guardadas en este rastro: se borran con el expediente o con la cuenta. |
| `notifications` | Avisos generados para cada expediente (plazos, plan de fin de año, cambios normativos), con importes estimados | |
| `notification_deliveries` | Qué aviso se envió por qué canal y cuándo | Solo existe si se ha usado la entrega fuera de la aplicación. |
| `user_module_choices` | Qué módulos del hogar ha activado o desactivado cada usuario, y cuándo | Solo se añaden filas (el historial es el registro de la elección). Se borra con la cuenta. |
| `acciones_pendientes` | Acciones que un especialista preparó y que esperan confirmación (módulo, herramienta, datos, estado, resultado) | Se borran con el expediente. |
| `llm_usage` | Registro de cada llamada al modelo: fecha y hora, identificador del usuario y del expediente, propósito, proveedor, modelo, esfuerzo pedido, duración, identificador aleatorio del turno, tokens y coste estimado (ningún texto) | Sirve para los límites diarios y para `GET /usage` (solo el operador). Al eliminar la cuenta las filas se conservan para los totales del operador, pero pierden el usuario y el expediente. Conservan el turno: es aleatorio, y el evento de auditoría que lo une a la conversación se borra con el expediente. |
| `conversaciones`, `turnos`, `turno_eventos`, `encargos`, `turnos_importaciones` | Las conversaciones del chat de cada cuenta: título, expediente, **cada pregunta tal como se escribió y la respuesta completa**, los eventos de progreso que emitió el turno (para reanudarlo tras una desconexión), duración y coste; lo importado una vez del `localStorage` del navegador tal como estaba allí; y las investigaciones lanzadas como encargo, con su pregunta y su informe | Se exportan en `/me/export` (`chats`). Se borran al borrar la conversación o el encargo y, con la cuenta, por el disparador `turnos_borrar_con_usuario`. El borrado sobrescribe el fichero (`secure_delete`). [adr/0011-turnos-duraderos.md](adr/0011-turnos-duraderos.md) |
| `eventos`, `eventos_entregas`, `eventos_temporizadores` (bus de eventos) | Qué pasó y a qué módulo se despertó: tipo de evento, identificador del expediente, **nombres** de los hechos cambiados (nunca sus valores), clave del módulo, fecha de la próxima revisión; los eventos globales llevan datos públicos del BOE | Se borran en la misma transacción que el expediente; el trabajador del bus (`cli.eventos worker`) borra a diario lo terminado hace más de 30 días. `eventos_cursores` y `eventos_trabajadores` no contienen datos de nadie. |
| `consejo_sesiones` | Sesiones del consejo del hogar (decisiones difíciles que el usuario confirmó estudiar): **la pregunta tal como la escribió**, la estimación y el coste, y el **expediente seudonimizado** que leen los miembros (pregunta neutral, opciones, cifras de los especialistas con su origen, perfil mínimo sin nombre ni sexo ni origen —la discapacidad solo como categoría legal, los ingresos por tramos—, restricciones de sus decisiones, recuerdos con su origen y su preferencia, que se sella hasta la ronda de revisión), las propuestas, las críticas anónimas, los rankings y el dictamen | Lo que va al proveedor del modelo es SOLO ese expediente seudonimizado (la lista de lo retirado está en `anonimizado`, nunca los valores). Se exporta en `/me/export` (`consejo` de cada expediente) y se borra con el expediente o la cuenta (disparadores y `DELETE /me`); las terminadas se purgan a los `CONSEJO_RETENCION_DIAS` (365). [consejo/arquitectura.md](consejo/arquitectura.md) |

### Lo que guarda el optimizador fiscal

La pantalla «Optimizar mis impuestos» (y el asesor, con `registrar_hechos`) guarda en el
expediente, como dos hechos más de `case_states`, lo que el usuario escribe en ella para no
tener que repetirlo en cada consulta:

| Hecho | Contenido | Para qué |
|---|---|---|
| `datos_conyuge` | Cifras propias del cónyuge: salario, cotizaciones, retenciones, rendimientos, ganancias, aportaciones a planes de pensiones, donativos, **edad, grado de discapacidad y si necesita ayuda de terceros** (lista cerrada en `DatosConyuge`, `asistente/ambitos/fiscal/profile.py`). | Comparar la declaración conjunta con las individuales. Se usan solo si el expediente dice que el usuario está casado (o si una consulta trae cifras del cónyuge). |
| `preferencias_optimizacion` | Lo que el usuario puede y quiere hacer antes del 31 de diciembre: dinero disponible para planes de pensiones (suyo y del cónyuge), si acepta inmovilizarlo, donativo previsto y presupuesto, donativo del año anterior a la misma entidad, inversiones con pérdidas o ganancias latentes (importe, descripción libre de hasta 200 caracteres, tipo, titular) y cómo pensaba declarar la pareja (lista cerrada en `PreferenciasOptimizacion`, `asistente/ambitos/fiscal/calculo/optimizador.py`). | Que el optimizador, el asesor y el plan de fin de año respeten esos límites en vez de suponer los máximos legales. |

Son **datos de un tercero** (el cónyuge, que no ha aceptado nada) y, si se indica su
discapacidad, **datos de salud** del art. 9 RGPD; el operador debe contemplarlos (puntos 1 y 11
de «Lo que el operador tiene que hacer»). Solo se guardan cuando el usuario pulsa «Guardar en mi
expediente» (o se lo dice al asesor); se validan antes de guardarse y no se guarda nada derivado
de ellos ni la fecha del plan. Las cifras del cónyuge también aparecen en los supuestos del plan
de fin de año (tabla `notifications`) y, como cualquier hecho editado, en el rastro de auditoría.
Se exportan y se borran exactamente como el resto del expediente (ver más abajo; lo comprueba
`tests/auth/test_datos_optimizador_privacidad.py`). No van al proveedor del modelo salvo en una
pregunta al asesor, cuando sus herramientas leen el expediente (como cualquier otro hecho).

Además:

- **Navegador del usuario** (`localStorage`): el texto de las conversaciones y el tema visual. El token
  de sesión no está ahí: va en una *cookie* `HttpOnly` que ningún script de la página puede leer. Las
  conversaciones también se guardan en el servidor (tablas `conversaciones` y `turnos`, arriba), y la copia
  del navegador se sube una vez con `POST /chats/importar`. Con cuentas activadas
  duran lo que la sesión: la aplicación web las borra de ese navegador al cerrar sesión, al eliminar la
  cuenta, cuando el servidor da la sesión por caducada o revocada (también si caducó con la aplicación
  cerrada) y al migrar una sesión antigua que guardaba el token en `localStorage`.
- **Documentos subidos** (nóminas, certificados…): se procesan en memoria y **no se almacenan**. En
  el rastro de auditoría queda el nombre del fichero, el tipo de documento detectado y los nombres
  (no los valores) de los datos propuestos.
- **Vigilancia del lector de documentos** (`asistente/conocimiento/formatos_documentos.py`): por cada
  documento analizado se anota, en `FORMAT_STATE_PATH` y sin vínculo con el expediente ni con el
  usuario, el tipo de documento detectado, cuántos datos se propusieron y los nombres (no los
  valores) de los descartados. Sirve para detectar que un tipo de documento ha dejado de leerse
  bien. Si el operador activa `FORMAT_DOCUMENT_SKELETONS` (desactivado por defecto), de cada
  documento **mal leído** se guarda además un *esqueleto anónimo* (los tres últimos por tipo, en
  `FORMAT_DIR/esqueletos/`): la disposición de las líneas, conservando solo las palabras de una
  lista cerrada de rótulos fiscales genéricos («importe», «retenciones», «líquido»…) y
  sustituyendo cualquier otra palabra por `_` y cualquier cifra por `#`. Nombres, NIF,
  direcciones, razones sociales e importes no pueden sobrevivir a ese filtro salvo que coincidan
  con una de esas palabras genéricas. Ese esqueleto es lo único que se envía al proveedor del
  modelo cuando se diagnostica el lector (`ops formatos diagnose`). No está ligado a una cuenta,
  así que **no se borra al eliminar la cuenta** ni figura en la exportación: quien active la
  opción debe valorar si ese residuo es admisible en su despliegue.
- **Vigilancia del lector de sentencias del CENDOJ** (`asistente/conocimiento/formatos_esqueleto.py`): las
  sentencias no son datos de los usuarios, pero las condiciones de reutilización del CENDOJ prohíben
  la descarga masiva y la creación de bases de datos de resoluciones sin autorización del CGPJ. La
  vigilancia de formatos no hace ninguna petición al CENDOJ y **no guarda el texto de ninguna
  resolución**: de cada sentencia que el operador ya ha descargado o leído de su disco se guarda,
  como mucho (la última buena, la anterior y la última mala), un *esqueleto* estructural en
  `FORMAT_DIR/muestras/cendoj_documento/`: las etiquetas y nombres de atributo del marcado, los
  rótulos de una lista cerrada («ROJ», «ECLI», «Ponente», «Fecha», «Sala», «Sección», «Nº de
  Recurso»…), `_` en lugar de cualquier otra palabra y `1` en lugar de cada cifra, con un máximo de
  20 000 caracteres. Nombres de ponentes, partes y lugares, y el razonamiento de la sentencia, no
  sobreviven al filtro. Lo que se espera de cada muestra se guarda como forma («STS ####/####»), no
  como valor; la observación anota la URL, nunca la ruta de un fichero local. Ese esqueleto es lo
  único que recibe el proveedor del modelo cuando se diagnostica el lector. De las ejecuciones de
  `supremo_seed` solo se guardan recuentos.
- **Registros del servidor**: el registro estructurado de la aplicación anota método, plantilla de
  ruta, estado y latencia; no anota cuerpos, identificadores de expediente ni direcciones IP. Pero
  el registro de accesos de uvicorn, activo por defecto, sí escribe la IP del cliente y la ruta
  completa (con el identificador del expediente), y el proxy inverso suele hacer lo mismo: su
  contenido y su conservación dependen del despliegue.
- **Límite de intentos de acceso**: los correos y direcciones con intentos fallidos se guardan solo
  en memoria del proceso, como mucho durante la ventana configurada (15 minutos por defecto).

Nada de lo anterior está cifrado por la aplicación.

## Qué se envía al proveedor del modelo de lenguaje y cuándo

El proveedor se elige con `LLM_PROVIDER` (`anthropic`, `openai` o `local`). Con `local` los datos
no salen de la máquina que ejecuta el modelo; con los otros dos salen hacia un tercero.

| Acción del usuario | Qué recibe el proveedor |
|---|---|
| Hacer una pregunta al asesor (`/agent`, `/agent/stream`) | La pregunta, los turnos anteriores de la conversación y, si hay expediente, los hechos de ese expediente que las herramientas del asesor lean o escriban, junto con los fragmentos de normativa recuperados. Puede incluir datos de discapacidad y de familiares si están en el expediente o en la conversación. |
| Turno del motor de decisión (`/cases/{id}/turn`) | La frase del usuario y el historial reciente, para extraer hechos (cuando el extractor configurado es un modelo de lenguaje). |
| Pregunta al flujo antiguo (`/qa`) | La pregunta, el historial y los fragmentos recuperados, a OpenAI. |
| Subir un documento (`/cases/{id}/documents`) | El texto extraído del documento, o el propio fichero si es un escaneado o una foto. **Solo si el usuario ha dado el consentimiento `envio_documentos_a_proveedor_llm`**; sin él el servidor responde 403 antes de leer el fichero. |
| Escribir al asistente con la memoria de conversaciones activa | Después de responder, el mensaje del usuario (no la respuesta) pasa por las puertas de privacidad y Hindsight lo manda al proveedor de `HINDSIGHT_LLM_PROVEEDOR` (por defecto Anthropic, `claude-haiku-5-5`) para extraer los hechos y consolidar las observaciones. Con `LLM_PROVIDER=local` esto sigue saliendo de la máquina salvo que se cambie también `HINDSIGHT_LLM_PROVEEDOR`. |
| Simulador, calendario, avisos proactivos, edición manual del expediente | Nada. Son cálculos deterministas locales. |
| Diagnóstico de un formato externo (`ops formatos diagnose`, lo lanza el operador) | Muestras de fuentes públicas (BOE, boletines, TEAC, DGT, sede de la AEAT). De los documentos de usuarios, solo esqueletos anónimos y solo si el operador los ha activado; de las sentencias del CENDOJ, solo su esqueleto estructural. Ningún dato de expedientes. |

Los *embeddings* y el reordenado de resultados se calculan en local.

Lo que el proveedor haga con lo recibido (conservación, uso para entrenamiento, ubicación de los
servidores) lo fijan sus condiciones y el contrato que el operador tenga con él, no este código.

### Otros destinatarios

- **Entrega de avisos fuera de la aplicación** (`NOTIFY_WEBHOOK_URL`, `NOTIFY_SMTP_*`): si el
  operador la configura, el texto de los avisos de **todos** los expedientes (con importes
  estimados y el identificador del expediente) se envía a un único destino del operador, a través
  del servicio de correo o del *webhook* elegido. Con `AUTH_MODE=required`, `ops deliver` solo envía
  los avisos de los usuarios que han dado `avisos_por_correo`, **pero los envía a ese destino del
  operador, no al correo de cada usuario**: marcar la casilla hace que sus avisos salgan hacia el
  buzón o el *webhook* del operador, que no es lo que la casilla dice al usuario. Con usuarios
  reales, no active estos canales hasta que exista el envío a cada usuario (ver `docs/seguridad.md`,
  hallazgo S-10).
- **Vigilancia de tareas** (`HEALTHCHECK_URL`): solo indica si una tarea programada ha terminado
  bien; no lleva datos personales.
- **Avisos en el móvil** (`PUSH_VAPID_*`): a cada usuario que los activa, a través del servicio de
  *push* de su navegador, una frase fija sin datos personales (ver «Avisos en el móvil»).

## Módulos del hogar

Además de los impuestos, el asistente puede llevar otros ámbitos del hogar (luz, caducidades, ayudas,
suscripciones, hipoteca…), cada uno en un **módulo**. Lo que cambia para la privacidad:

- **Desactivados por defecto.** Salvo el fiscal (el servicio para el que se abre la cuenta), ningún
  módulo trata datos hasta que el usuario lo activa en «Módulos» (privacidad desde el diseño y por defecto,
  art. 25 RGPD). La elección queda registrada con fecha (`user_module_choices`). Con `AUTH_MODE=off` decide
  el operador (`MODULOS_ACTIVOS_POR_DEFECTO`).
- **Datos de cada módulo.** Son hechos del expediente, con el nombre prefijado por el módulo
  (`luz_potencia_p1_kw`…). Se exportan con `GET /me/export` (entre los hechos de cada expediente, junto con
  los avisos del módulo, sus acciones pendientes en `pending_actions` y el historial `module_choices`) y se
  borran con la cuenta. Quitar uno con la papelera lo anonimiza en la auditoría como cualquier hecho y
  quita los avisos de su módulo. Los que el módulo marca como sensibles (`sensible=True`) aparecen señalados
  en el formulario.
- **Desactivar un módulo** detiene en el acto su especialista y sus avisos, borra sus avisos y rechaza sus
  acciones pendientes. Sus datos se conservan salvo que el usuario elija «Desactivar y borrar sus datos»
  (`PUT /me/modulos/{clave}` con `borrar_datos`), que los quita de todos sus expedientes y de la auditoría.
- **Qué ve el proveedor del modelo.** Cuando el asistente consulta a un especialista, a ese especialista
  solo se le muestran los datos compartidos (comunidad, familia, ingresos…) y los de su propio módulo, nunca
  los de otro módulo. Los cálculos de los módulos son deterministas y locales; los avisos diarios y el
  resumen semanal no usan ningún modelo.
- **Leer documentos con un módulo** (por ejemplo, un tique para las garantías) exige el mismo
  consentimiento `envio_documentos_a_proveedor_llm` que el lector fiscal; el documento no se guarda.
- **Acciones fuera de la aplicación.** Ninguna se ejecuta sin que el dueño del caso la confirme; la
  confirmación y su resultado quedan en la auditoría.

### Agente con navegador

El módulo «Agente con navegador» (`asistente/capacidades/navegador/`) maneja un navegador en webs oficiales en nombre del
usuario (descargar su consumo de Datadis, preparar un trámite sin presentarlo). Lo que trata y cómo:

- **Interruptor y consentimiento.** No funciona si el operador no pone `NAVEGADOR_ACTIVO=true`. Con cuentas, el
  usuario tiene que activar **él mismo** el módulo (la elección queda en `user_module_choices`, con fecha, se
  exporta y se borra con la cuenta; un valor por defecto del operador no cuenta) y aceptar en cada tarea el texto
  que explica qué hará (su versión queda en la auditoría). Con `AUTH_MODE=off` decide el operador.
- **Credenciales: nunca.** La contraseña de Datadis, el PIN de Cl@ve o el certificado los usa el usuario en la
  ventana del navegador; la aplicación no los ve, no los guarda, no los registra y no los envía a ningún modelo.
  Si el usuario entrega una sesión para una tarea (modo «sesión»), se filtra a los sitios de la tarea, se carga en
  un navegador nuevo y se descarta con él; no se escribe en disco ni en la auditoría.
- **Capturas y páginas: solo durante la tarea.** La última captura y el resumen de lo que se enviaría viven en la
  memoria del servicio, solo los ve el dueño del expediente (`Cache-Control: no-store`) y se descartan al cerrar
  la tarea o 30 minutos después de terminar. Mientras el usuario inicia sesión no se hace ninguna captura.
- **Lo que queda en el expediente.** En la auditoría, que la tarea empezó y terminó, sus pasos y su resultado,
  los **nombres** de los parámetros y los sitios bloqueados, **sin valores** (ni CUPS, ni fechas, ni datos del
  trámite). El consumo descargado lo guarda el módulo de luz como sus propios hechos (`luz_consumo`, `luz_cups`).
  Un trámite detenido deja una acción pendiente con las **etiquetas** de los campos, no sus valores.
- **Diagnóstico anonimizado.** Si un paso falla porque la página cambió, se guarda un esqueleto de la página
  (estructura y etiquetas genéricas; nada escrito por el usuario; identificadores, correos, teléfonos y nombres
  tras un saludo enmascarados) en `NAVEGADOR_DIR/diagnostico/<expediente>/`, como máximo 30 días; se borra con
  el expediente o la cuenta (en cuanto el servicio detecta que el expediente ya no existe) y lo puede borrar
  `vigilancia.borrar_de_caso`. La vigilancia de formatos solo guarda qué paso falló, nunca la página.
- **Modelo de lenguaje.** No interviene en la tarea. Solo si el operador activa `NAVEGADOR_REPARAR_SELECTORES`,
  cuando una página cambió se le envía el paso **sin su valor** y el esqueleto anonimizado para que proponga un
  selector; nunca la página de acceso, nunca un dato del usuario, y su propuesta solo se usa si la comprueba una
  regla determinista.
- **Terceros.** El navegador solo se conecta a los sitios de la tarea (Datadis, la sede y su pasarela de
  identificación): cualquier otra petición (rastreadores, analítica) se bloquea. Esos sitios tratan los datos
  como responsables propios; la aplicación no les envía nada en nombre del usuario (no presenta, no firma, no paga).

### Correo (Gmail, solo lectura)

El módulo `correo` (`asistente/capacidades/correo/`, detalle en [`docs/modulos/correo.md`](modulos/correo.md)) lee el
Gmail del usuario **solo si él lo conecta** («Conectar Gmail») y con un único permiso de Google,
`gmail.readonly`: no puede enviar, borrar, mover ni marcar nada.

- **Qué se lee.** El correo recibido de los últimos 30 días al conectar (configurable, máximo 90) y después solo
  el nuevo; no spam, papelera, borradores, enviados ni chats. De las promociones y redes sociales solo las
  cabeceras. Cada mensaje se procesa **en memoria** y se descarta: el cuerpo, el HTML, los adjuntos (ni siquiera
  se descargan) y los enlaces (nunca se abren) no se guardan.
- **Qué se guarda** (tablas `correo_*` del mismo SQLite que los expedientes): la cuenta de Gmail conectada, el
  permiso de Google **cifrado** (Fernet, clave del operador, ligado al expediente y al usuario) y, por mensaje,
  solo datos derivados: identificador, fecha, **dominio** del remitente (la dirección completa solo de los
  contactos que el usuario fija), categoría, motivos de una sospecha de fraude, importes y fechas con su
  fragmento literal (≤ 200 caracteres, con números de tarjeta, referencias y localizadores enmascarados), plazo
  y, en los mensajes que importan, el asunto recortado. Se purgan a los 180 días (`CORREO_CONSERVACION_DIAS`).
- **Datos de terceros.** Los remitentes son terceros: de ellos solo se guarda el dominio. Los fragmentos pueden
  contener datos de terceros que estaban en la misma línea que la cifra; por eso se recortan y enmascaran.
- **Qué se envía a un modelo.** Nada al conectar ni al sincronizar: la clasificación es determinista. Cuando el
  usuario pregunta por su correo, el especialista recibe el **resumen derivado** (no los correos), marcado como
  datos no confiables. El clasificador opcional por LLM (`CORREO_CLASIFICADOR_LLM=1`, apagado por defecto) envía
  el asunto y hasta 4 000 caracteres del texto visible de los mensajes que las reglas no saben clasificar, solo
  si el usuario aceptó `envio_documentos_a_proveedor_llm`.
- **Proponer no es guardar.** Lo que el correo propone a otros módulos (una compra para las garantías, la potencia
  de la luz…) solo se escribe en el expediente cuando el usuario pulsa «Confirmar», con el correo de origen a la
  vista; queda en la auditoría solo con los **nombres** de los datos.
- **Exportar y borrar.** `GET /correo/exportar?case_id=…` devuelve todo lo guardado (sin el token). Todo se borra
  con el expediente y con la cuenta (en la misma transacción que borra el expediente; el permiso se revoca
  además en Google en segundo plano), y al pulsar «Desconectar y borrar». «Desconectar» revoca el permiso en
  Google y borra el token aunque Google no responda.
- **Política de uso limitado de Google.** `gmail.readonly` es un permiso *restringido*. El operador que publique la
  aplicación debe cumplir la *Google API Services User Data Policy* y sus requisitos de **uso limitado**: usar los
  datos de Gmail solo para dar al usuario las funciones que ve en la aplicación; no transferirlos a terceros salvo
  para esas funciones, por obligación legal o en una fusión o adquisición con aviso; no usarlos para publicidad; no
  permitir que personas los lean salvo con consentimiento expreso del usuario para mensajes concretos, por
  seguridad o por obligación legal; y no usarlos para entrenar modelos generales. Una aplicación en producción con
  este permiso necesita además la **verificación de Google** y una **evaluación de seguridad anual por un tercero**
  (CASA). Este resumen está escrito de memoria, sin poder consultar las páginas de Google desde la máquina de
  desarrollo: el operador debe leer la versión vigente. El operador también debe declarar en su política de
  privacidad qué datos de Gmail trata, para qué y cuánto tiempo, y el encargado del tratamiento si usa un
  proveedor de modelo con el clasificador opcional.

## Memoria de conversaciones («Lo que sé de ti»)

El asistente recuerda lo que el usuario le contó en conversaciones anteriores para no preguntárselo dos veces
(`asistente/nucleo/recuerdos/`, [cerebro/memoria.md](cerebro/memoria.md)). La memoria la lleva
[Hindsight](https://github.com/vectorize-io/hindsight), un motor de memoria de código abierto (licencia MIT) que
corre en la misma máquina.

Solo se guarda lo que escribe el usuario, nunca las respuestas del asistente. Cada mensaje se guarda tal como queda
tras las puertas de privacidad, y de él Hindsight saca hechos («tiene la hipoteca con ING»), cada uno con la
conversación, la fecha y el fragmento del mensaje del que sale. También escribe observaciones que resumen varios
hechos.

Las puertas (`asistente/nucleo/privacidad.py`) son reglas fijas, sin modelo, y se aplican antes de que el mensaje
salga del proceso. Las contraseñas, PIN, códigos, *tokens* y claves se sustituyen por «[dato secreto omitido]»; el
IBAN y las tarjetas se quedan en sus cuatro últimas cifras; DNI/NIE, teléfonos, correos y números largos se tapan.
Un mensaje con datos de salud, religión, ideología, afiliación sindical, orientación sexual, origen étnico, datos
biométricos o genéticos o antecedentes penales (RGPD, arts. 9 y 10) no se guarda, salvo que en ese mismo mensaje el
usuario pida que se recuerde. El texto pegado (correos citados, reenvíos, bloques de código) no son palabras del
usuario y se quita.

Los datos están en la base PostgreSQL embebida de Hindsight (`~/.pg0/instances/hindsight-embed-cerebro/` del
usuario del sistema que ejecuta la API) o, si el operador configura `HINDSIGHT_URL`, en ese servidor. Hay un banco
por usuario y expediente, con un nombre derivado por SHA-256, así que Hindsight no ve identificadores de usuario ni de
expediente. En SQLite solo queda el interruptor de pausa (`recuerdos_pausa`).

El proveedor del modelo recibe dos cosas: cada mensaje retenido, para que el modelo de Hindsight extraiga los hechos
(tabla de arriba), y los recuerdos relevantes para cada pregunta, como datos en el contexto del cerebro cuando
responde. La búsqueda de esos recuerdos se hace en local, sin modelo de lenguaje.

En «Lo que sé de ti» el usuario ve cada hecho con su conversación y su fecha. Puede corregirlo (la corrección se
guarda como palabras suyas y el hecho anterior queda invalidado), olvidarlo (se borra el mensaje del que salió, con
todo lo que se extrajo de él), borrar una conversación entera, olvidar todo (se borra su banco) o pausar la memoria
(no se guarda ni se usa nada nuevo y no se borra nada). No hay plazo de conservación automático: lo guardado se queda
hasta que el usuario lo borra, borra su cuenta o el operador lo elimina.

La memoria va en `GET /me/export` (`recuerdos` de cada expediente y de fuera de expediente: los hechos y los
mensajes guardados, sin las observaciones). `DELETE /me` borra todos los bancos de la cuenta; si no puede hablar con
Hindsight, se detiene antes de borrar la cuenta para que el usuario lo repita.

Dos límites conocidos. Borrar un expediente suelto todavía no borra su banco en Hindsight, y después `DELETE /me` ya
no lo alcanza. Y PostgreSQL no sobrescribe al momento lo borrado: los bytes pueden quedar en sus ficheros hasta el
siguiente `VACUUM`, y en las copias de `~/.pg0` que haga el operador.

## Memoria de decisiones («Lo que sé de tus preferencias»)

El asistente guarda lo que el usuario **decide** sobre lo que se le propone (no quiere planes de pensiones
porque necesita liquidez, rechazó cambiar de tarifa por la permanencia, prefiere la declaración conjunta, ya
presentó un modelo), para no volver a proponérselo (`asistente/nucleo/memoria/`).

- **Qué se guarda y dónde.** Tabla `decisiones` del mismo fichero SQLite que los expedientes, una fila por
  decisión: sobre qué (módulo y palanca), qué decidió, **sus palabras** (pueden contener datos personales,
  incluso de salud o de terceros, si el usuario los escribe al explicar el porqué), de dónde viene (chat,
  botón, ajustes, acción pendiente), cuándo, hasta cuándo, condiciones para volver a proponerlo y cuántas
  veces se ha dejado de avisar por ella. La tabla `decisiones_historial` registra lo que pasó con cada una
  (creada, cambiada, vuelta a proponer, borrada).
- **Sin copia de otros datos.** Una condición «si cambia este dato» guarda solo una huella (hash) del valor
  que tenía, nunca el valor: borrar el dato del expediente no deja una copia aquí.
- **Solo lo que el usuario dice.** El asistente solo puede registrar una decisión con las palabras literales
  del usuario en esa conversación (lo comprueba el código, no solo el *prompt*); nunca la deduce.
- **Visible y editable.** En «Avisos» → «Lo que sé de tus preferencias» (`GET/POST/PUT/DELETE
  /cases/{id}/decisiones`) el usuario ve todas, con sus palabras y fechas, y puede añadir, cambiar u olvidar
  cualquiera. **Olvidar** borra la decisión y sustituye sus palabras por «[borrado]» en el historial, con
  `secure_delete` y volcado del WAL para que no queden legibles en el fichero.
- **Caducan.** Por defecto un rechazo o una restricción valen 12 meses, «ya lo hice» 6 y las preferencias
  hasta que el usuario las cambie; pasado ese plazo dejan de aplicarse, aunque **siguen guardadas** (el
  usuario las ve como «caducadas» y puede olvidarlas). El software no las borra por antigüedad: es parte de
  la conservación que tiene que fijar el operador.
- **Qué ve el proveedor del modelo.** Las decisiones que siguen contando van en el contexto del asistente
  cuando el usuario le pregunta con su expediente (son necesarias para no proponerle lo que rechazó); cada
  especialista recibe solo las de su módulo. Los avisos, el resumen semanal y el optimizador las aplican sin
  modelo.
- **Exportación y borrado.** Van en `GET /me/export` (`decisiones` de cada expediente, con el historial) y se
  borran con el expediente —un *trigger* sobre `case_states` las elimina en la misma transacción, sea cual sea
  el camino— y por tanto con la cuenta. «Desactivar y borrar sus datos» de un módulo borra también sus
  decisiones. Lo comprueban `tests/memoria/test_api.py`.

## Avisos en el móvil (notificaciones *push*) y app instalable

Solo existen si el operador configura `PUSH_VAPID_*` y solo para quien los activa.

- **Consentimiento propio y por dispositivo.** En «Avisos en el móvil» el usuario marca una casilla que dice
  lo que se envía y por dónde pasa; sin ella el botón no se activa, y la API rechaza una suscripción sin
  `consentimiento: true`. Cada decisión queda en `push_consentimientos` (sí/no, fecha y versión del texto,
  `2026-11-push-1`), como los demás consentimientos. «Desactivar en este dispositivo» quita ese dispositivo;
  «Retirar mi consentimiento» los quita todos y lo anota. Al cerrar sesión, la app quita también el
  dispositivo en el que se cierra.
- **Qué se guarda** (`push_suscripciones`, en la misma base que los expedientes): por dispositivo, la
  dirección del servicio de *push* del navegador (una URL secreta), las dos claves públicas que el navegador
  da para cifrar, la fecha de alta y el último envío. Ni el modelo del teléfono ni nada más.
- **Qué sale y hacia quién.** El mensaje va al servicio de *push* del navegador del usuario (Google para
  Chrome/Android, Apple para Safari/iPhone, Mozilla para Firefox, Microsoft para Edge en Windows), que lo
  entrega al dispositivo. Va **cifrado de extremo a extremo** para el dispositivo (RFC 8291), y su contenido
  es fijo: «HaciendaGPT — Tienes un aviso urgente: abre la app» (o «Tienes un aviso nuevo: abre la app») y el
  enlace `/?panel=avisos`. **Ninguna cifra, fecha, concepto, identificador de expediente ni dato del
  usuario**: el servicio de *push* y quien mire la pantalla bloqueada solo saben que hay un aviso. El servicio
  de *push* sí ve la dirección IP del servidor, la hora y el tamaño del mensaje. Se envían los avisos de
  gravedad `urgente` y `aviso` creados después de activarlos; los `info` se quedan en la app.
- **Sin cuentas** (`AUTH_MODE=off`) todos los avisos son del operador, como en los demás canales: los
  reciben los dispositivos que el operador active.
- **A dónde puede llamar el servidor.** Solo a los servicios de *push* conocidos (lista en
  `asistente/plataforma/push/envio.py`, ampliable con `PUSH_HOSTS_PERMITIDOS`), por HTTPS y sin seguir
  redirecciones: una suscripción no puede hacer que el servidor llame a otra máquina.
- **Acceso y borrado.** `GET /push/suscripciones` devuelve los dispositivos (solo el servicio, sin la URL ni
  las claves) y el historial del consentimiento. Al eliminar la cuenta (`DELETE /me`), unos disparadores de
  SQLite borran sus suscripciones y consentimientos de *push* en la misma operación que la cuenta. Lo
  comprueba `tests/push/test_api.py`. **Pendiente**: `GET /me/export` aún no incluye estos datos (hay que
  añadirlos en `asistente/plataforma/api/routers/auth.py`; ver el informe del cambio).
- **La app instalada y la caché del navegador.** El *service worker* (`frontend/pwa/sw.js`) guarda solo los
  ficheros de la aplicación; **nunca** respuestas de la API, que van siempre a la red y llegan con
  `Cache-Control: no-store`. Las conversaciones siguen donde estaban: en el almacenamiento del navegador
  (ver «Qué datos se guardan y dónde»). Sin conexión, la app abre pero no muestra datos.

## Consentimientos

Se registran como hechos fechados (tipo, concedido o retirado, instante, versión del texto):

| Tipo | Para qué | Efecto en el software |
|---|---|---|
| `tratamiento_datos` | Guardar y tratar los datos del expediente | Obligatorio para registrarse. No se puede retirar sin eliminar la cuenta. |
| `envio_documentos_a_proveedor_llm` | Enviar documentos al proveedor del modelo | Sin él, subir documentos devuelve 403. Se puede dar y retirar en cualquier momento. |
| `avisos_por_correo` | Recibir avisos por correo | Con `AUTH_MODE=required` decide qué avisos entrega `ops deliver`, pero al destino único del operador; ver «Otros destinatarios». |

La versión del texto mostrado es `CONSENT_TEXT_VERSION` (`asistente/plataforma/auth/store.py`). Hay que
cambiarla cada vez que cambie la redacción que ve el usuario (`frontend/src/components/AuthScreen.tsx`
y `PrivacyPanel.tsx`).

Dos advertencias:

1. Que el software pida una casilla no decide que el consentimiento sea la base jurídica adecuada,
   ni que el texto de la casilla sea suficiente para el consentimiento explícito que exige el
   art. 9.2.a) RGPD para datos de salud. Eso lo decide el operador con su asesor jurídico.
2. **Las preguntas al asesor envían datos del expediente al proveedor sin un consentimiento
   separado**: forman parte del servicio que el usuario pide. Si el operador concluye que necesita
   un consentimiento específico también para eso, hay que añadirlo.

## Conservación

**El software no borra nada por antigüedad.** Expedientes, rastro de auditoría, avisos y
consentimientos permanecen hasta que el usuario elimina su cuenta o el operador los borra. Las
únicas caducidades automáticas son las sesiones (dejan de valer al caducar; sus filas se eliminan
pasados 30 días, cuando alguien vuelve a iniciar sesión) y los contadores de intentos de acceso. Fijar plazos de conservación y aplicarlos
(por ejemplo, cuentas inactivas) es tarea pendiente del operador.

Los expedientes creados con `AUTH_MODE=off` no tienen dueño: al pasar a `required` dejan de ser
accesibles por la API, pero **siguen en la base de datos** hasta que el operador los elimine.

## Exportar mis datos

`GET /me/export` (en la web: «Privacidad y datos» → «Exportar mis datos») devuelve un JSON con:
perfil (identificador, correo, fecha de alta), sesiones (fechas, sin credenciales), historial
completo de consentimientos y, por cada expediente, su estado con todos los hechos, su rastro de
auditoría, sus avisos y los registros de entrega de esos avisos. La aplicación web añade al fichero
descargado las conversaciones guardadas en ese navegador.

Las cifras del cónyuge y las preferencias del optimizador (`datos_conyuge`,
`preferencias_optimizacion`) van entre los hechos de cada expediente, como texto JSON.

Las decisiones que recuerda el asistente («Lo que sé de tus preferencias») van en `decisiones` de cada
expediente: `decisiones` (cada una con las palabras del usuario, fechas y estado) e `historial`.

La memoria de conversaciones («Lo que sé de ti») va en `recuerdos`, dentro de cada expediente y en la raíz para lo
que no tiene expediente: el estado de la pausa, los hechos con su conversación y fecha, y los mensajes guardados de
cada conversación, y las observaciones que Hindsight deriva de los hechos. Si Hindsight no responde, la exportación
sale igual y `recuerdos` lleva un aviso de que la memoria no está incluida y de que hay que pedirla otra vez.

No incluye lo que el servidor no tiene (los documentos subidos) ni lo que haya quedado en poder de
terceros (proveedor del modelo, correo ya enviado).

## Eliminar mi cuenta

`DELETE /me` con la contraseña (en la web: «Privacidad y datos» → «Eliminar mi cuenta») borra, por
este orden, los avisos y registros de entrega de cada expediente, sus acciones pendientes, cada expediente
con su rastro de auditoría (y con él los datos de los módulos) y, al final, la cuenta con sus sesiones,
consentimientos, elecciones de módulos y relaciones de propiedad. Antes de los expedientes borra en Hindsight los
bancos de la memoria de conversaciones de la cuenta; si Hindsight no responde, se detiene ahí. Es
irreversible. Si el proceso falla a medias, la cuenta sigue existiendo y basta repetirlo.

Quitar un solo dato del expediente (la papelera de «Tu expediente», `DELETE /cases/{id}/facts/{nombre}`,
por ejemplo las cifras del cónyuge) lo saca del expediente y de los cálculos y **borra su valor del
rastro de auditoría**: en cada sitio estructurado donde quedó escrito (las ediciones del usuario, los
hechos en que se apoyó una recomendación, los hechos que registró el asesor y los argumentos de sus
herramientas, también con los nombres con que viajan allí, como `conyuge` o `restricciones`) el valor
pasa a ser «[eliminado por el usuario]». También se quita el plan de fin de año que se calculó con él
(la siguiente ejecución lo rehace con lo que queda). Queda constancia del borrado, sin el valor: el
evento `fact_value_erased` dice qué dato se quitó y cuántos registros se anonimizaron. La base de datos
tiene `secure_delete` activado y el registro de escritura anticipada (WAL) se vuelca al terminar, para
que los bytes antiguos no queden legibles en el fichero.

Lo que ese borrado **no** toca: el texto libre de la conversación (lo que el usuario escribió y lo que
respondió el asesor, también los resúmenes de una línea de cada herramienta), que es el registro de la
conversación y no un dato guardado. Si en una pregunta se escribió la cifra, sigue ahí hasta que se
borra el expediente o la cuenta. Lo comprueba `tests/auth/test_datos_optimizador_privacidad.py`.

Lo que **no** alcanza ese borrado:

- **Copias de seguridad** y réplicas del fichero SQLite hechas por el operador, y las copias de la base de
  Hindsight (memoria de conversaciones).
- **Restos en el propio fichero**: SQLite marca las páginas como libres pero no las sobrescribe.
  Hasta un `VACUUM` (o con `PRAGMA secure_delete=ON`, que este código no activa) los datos pueden
  recuperarse con herramientas forenses; también pueden quedar en el fichero `-wal`.
- **El proveedor del modelo de lenguaje**: lo ya enviado se rige por su política de conservación.
- **Correos o mensajes de *webhook* ya enviados** al operador con avisos de ese usuario.
- **Registros** del proxy o del sistema que el operador conserve.
- La prueba de los consentimientos se borra con la cuenta. Si el operador necesita conservarla para
  acreditar que el tratamiento fue lícito, tiene que decidirlo y cambiar este comportamiento.

## Medidas de seguridad que sí implementa el software

- Contraseñas: mínimo 10 caracteres; scrypt de la biblioteca estándar con sal por usuario
  (`AUTH_SCRYPT_N`, 2^17 por defecto); comparación en tiempo constante.
- Sesiones: token aleatorio de 256 bits entregado una sola vez; en la base de datos solo su
  SHA-256; caducidad y revocación al cerrar sesión.
- Aislamiento: el acceso a un expediente ajeno responde 404, igual que uno inexistente, en todos
  los puntos de la API que tocan un expediente (incluidos avisos, auditoría, simulador y asesor).
  El dueño de un expediente es siempre la sesión que lo crea, nunca un dato enviado por el cliente.
- Acceso: mismo mensaje y mismo coste de cálculo para «correo desconocido» y «contraseña
  incorrecta»; límite de intentos fallidos por correo y dirección (`AUTH_LOGIN_MAX_ATTEMPTS` en
  `AUTH_LOGIN_WINDOW_SECONDS`), también al confirmar el borrado; por dirección sola, cuatro veces ese
  número de intentos fallidos con cualquier correo y de altas de cuenta (cada alta cuenta).
- Las cifras de todo el servicio (`GET /usage`, `GET /eventos/salud`) son solo del operador: con
  cuentas exigen `HACIENDA_OPERATOR_KEY` en `X-Operator-Key`. Revisión de seguridad completa en
  `docs/seguridad.md`.
- La clave de API compartida (`HACIENDA_API_KEY`) sigue funcionando igual y se suma a la sesión.

### Límites conocidos

- **No se verifica el correo.** Cualquiera puede registrar una dirección que no es suya, y no hay
  recuperación de contraseña: quien la olvida pierde el acceso y el operador tiene que intervenir.
- El registro revela si una dirección ya tiene cuenta (responde 409). Sin verificación por correo
  no hay forma limpia de evitarlo; el límite de intentos solo lo frena.
- No hay segundo factor, ni cambio de contraseña, ni «cerrar todas mis sesiones» (eliminar la
  cuenta sí las cierra todas).
- El límite de intentos vive en la memoria de un proceso. Con varios procesos, o detrás de un proxy
  sin `--proxy-headers`, deja de ser fiable: hace falta un limitador en el proxy.
- **Los accesos que no pasan por la API no tienen control de acceso**: las tareas proactivas y los
  CLI leen todos los expedientes (es necesario para que funcionen sin sesión).
- Quien tenga acceso al fichero SQLite o a sus copias lo lee todo.
- Este diseño no ha pasado una auditoría de seguridad externa ni una prueba de intrusión (la revisión
  interna está en `docs/seguridad.md`).

## Lo que el operador tiene que hacer

Nada de esto lo resuelve el código. Sin ello, el despliegue no debería recibir datos de personas reales.

1. **Identificarse como responsable del tratamiento y fijar la base jurídica** (art. 6 RGPD) y,
   para los datos de discapacidad, la excepción del art. 9 que le ampara. Decidir si las casillas
   que muestra la aplicación son la vía adecuada y si su redacción vale (art. 7 RGPD).
2. **Redactar y publicar el aviso de privacidad** (arts. 12 y 13 RGPD): quién es el responsable,
   fines, base jurídica, destinatarios, transferencias internacionales, plazos de conservación,
   derechos y cómo ejercerlos, derecho a reclamar ante la autoridad de control. Indicar su dirección
   en `PRIVACY_NOTICE_URL`; mientras esté vacía la aplicación avisa al usuario de que no existe.
   El resumen incorporado en la aplicación describe el software, no sustituye ese aviso.
3. **Contrato de encargo con el proveedor del modelo de lenguaje** (art. 28 RGPD) y con cualquier
   otro encargado (alojamiento, correo, *webhook*). Comprobar dónde trata los datos y, si es fuera
   del Espacio Económico Europeo, las garantías de la transferencia (arts. 44 y siguientes).
   Revisar su conservación de datos y si los usa para entrenar modelos. Valorar `LLM_PROVIDER=local`.
4. **Evaluación de impacto** (art. 35 RGPD): hay datos de salud, perfilado fiscal y una tecnología
   nueva. Valorarla y, si procede, hacerla **antes** de tratar datos reales.
5. **Registro de actividades de tratamiento** (art. 30 RGPD) y valorar si hay que designar delegado
   de protección de datos (art. 37 RGPD).
6. **Procedimiento ante brechas de seguridad** (arts. 33 y 34 RGPD): quién decide, cómo se detecta,
   cómo se notifica a la autoridad de control —el art. 33 habla de hacerlo sin dilación indebida y,
   de ser posible, en un máximo de 72 horas desde que se tiene constancia— y a los afectados. El
   software no detecta ni notifica brechas.
7. **Atender los derechos por una vía humana** (arts. 12, 15 y siguientes RGPD): acceso y supresión tienen
   autoservicio, pero rectificación de la cuenta, oposición, limitación o un usuario que ha perdido
   la contraseña necesitan un contacto y un procedimiento.
8. **Seguridad del despliegue** (art. 32 RGPD):
   - **HTTPS obligatorio.** El token de sesión y las contraseñas viajan en la petición; sin TLS
     cualquiera en la red los lee. El servidor no lo impone: hay que terminar TLS en un proxy.
   - **Cifrado en reposo** del disco o volumen donde están el fichero SQLite y sus copias.
   - **Copias de seguridad** cifradas, con plazo de retención, y un procedimiento para que un
     borrado de cuenta se propague a ellas (o caduquen en un plazo que se comunique al usuario).
   - Permisos del fichero SQLite y quién puede ejecutar los CLI y las tareas proactivas.
   - `AUTH_MODE=required`, `HACIENDA_API_KEY` si procede, `API_RATE_LIMIT_PER_MIN` y un limitador
     en el proxy; orígenes CORS acordes con el dominio real (`_ALLOWED_ORIGINS` en `asistente/plataforma/api/api.py`).
   - Cabeceras de seguridad en el proxy (como mínimo una política de contenido que limite los
     scripts), porque el token de sesión está al alcance del JavaScript de la página.
9. **Plazos de conservación** y su aplicación (cuentas inactivas, expedientes sin dueño heredados
   del modo `off`, registros).
10. **Menores**: el software no pregunta la edad de quien se registra (art. 7 LOPDGDD).
11. **Datos de terceros**: el expediente incluye datos de familiares que no han aceptado nada
    (hijos, ascendientes y, con el optimizador, las cifras, la edad y la discapacidad del cónyuge).
    El aviso de privacidad y la base jurídica tienen que contemplarlo.

## Dónde está cada cosa en el código

| Qué | Dónde |
|---|---|
| Usuarios, sesiones, consentimientos, propiedad | `asistente/plataforma/auth/store.py` |
| Contraseñas (scrypt) | `asistente/plataforma/auth/passwords.py` |
| Límite de intentos | `asistente/plataforma/auth/ratelimit.py` |
| Comprobación de sesión, propiedad y consentimiento | `asistente/plataforma/auth/deps.py` |
| Endpoints de cuenta, exportación y borrado | `asistente/plataforma/api/routers/auth.py` |
| Pruebas | `tests/auth/` |
| Memoria de conversaciones: puertas de privacidad, bancos de Hindsight, exportación y borrado | `asistente/nucleo/privacidad.py`, `asistente/nucleo/recuerdos/`, `asistente/plataforma/api/routers/recuerdos.py` |
| Decisiones y preferencias recordadas (tabla, exportación, borrado) | `asistente/nucleo/memoria/`, `asistente/plataforma/api/routers/memoria.py`, `tests/memoria/` |
| Consejo del hogar: seudonimización del expediente, sesiones, exportación y borrado | `asistente/nucleo/consejo/seudonimos.py`, `expediente.py`, `almacen.py`, `asistente/plataforma/api/routers/consejo.py`, `tests/consejo/` |
| Pantalla de acceso y panel de privacidad | `frontend/src/components/Auth*.tsx`, `PrivacyPanel.tsx` |
