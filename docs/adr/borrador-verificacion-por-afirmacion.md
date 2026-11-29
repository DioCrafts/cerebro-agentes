# Verificación por afirmación

Estado: borrador (se numera al integrar).

## Contexto

Hasta ahora el verificador hacía una sola llamada al modelo grande con la pregunta, la respuesta entera y todos los fragmentos citados. El modelo extraía las afirmaciones, les ponía veredicto (`respaldada`, `parcial`, `no_respaldada`) y clasificaba la respuesta. Eso tenía cuatro problemas:

1. Una cita inventada (`[F9]` cuando el turno solo tiene `F1` a `F3`) se descubría en código, pero el veredicto de la afirmación seguía saliendo del modelo, que a veces la daba por buena con otro fragmento.
2. Nadie comprobaba que la norma citada estuviera en vigor en la fecha del caso. El índice ya sabe desde cuándo y hasta cuándo rige cada redacción de un artículo (`vigente_desde`, `vigente_hasta`), y el grafo de doctrina sabe qué resoluciones están superadas, pero el verificador no lo usaba.
3. El modelo veía todos los fragmentos a la vez y podía respaldar una afirmación con un fragmento que no era el suyo.
4. Cada verificación costaba una llamada al modelo grande, aunque la afirmación copiara el artículo palabra por palabra.

## Decisión

El verificador parte la respuesta en afirmaciones en código (`agent/afirmaciones.py`): una por frase y, si la frase cita varias fuentes en sitios distintos, una por grupo de citas. Cada afirmación guarda sus `[F#]` y su posición en el texto.

Cada afirmación pasa por estos escalones, y el primero que la resuelve decide:

1. Existencia de la cita. Si ninguno de sus `[F#]` está en el registro de evidencias del turno, queda `cita_inexistente`.
2. Vigencia de la fuente en la fecha del caso (`agent/vigencia_citas.py`). Una redacción de artículo rige el día `f` si `vigente_desde <= f < vigente_hasta`, la misma regla que `Version.vigente_en` y el filtro `vigente_en` del buscador. La fecha es el ejercicio del expediente, juzgado el 31 de diciembre. Sin expediente vale cualquier año que nombre la pregunta o la fecha de hoy, para no rechazar «lo que pagué en 2019» por citar la redacción de 2019. Una resolución que el grafo marca como superada (el mismo estado que devuelve `consultar_vigencia`) tampoco cuenta, salvo que la afirmación hable de ese cambio de criterio o que la respuesta cite también doctrina vigente. Si ninguna fuente de la afirmación regía, queda `no_vigente`.
3. Cotejo literal con el texto citado (`agent/cotejo.py`). Hacen falta al menos cinco palabras con contenido, el 90 % de ellas presentes en el fragmento y el 80 % en el mismo orden, todas las cifras de la afirmación en el fragmento, el mismo número de negaciones en el tramo que coincide y cualquier cita entre comillas copiada tal cual. Si se cumple, queda `respaldada` sin llamar a ningún modelo. Si no, el cotejo no rechaza nada: deja pistas para el juez («la cifra 21 % no aparece en el texto citado»).
4. Un juez de modelo pequeño decide el resto en una sola llamada con salida estructurada, propósito `verificador:juez` (nivel `pequeno` en la tabla de enrutado; con el perfil `recomendado`, Claude Haiku 5.5). Ve cada afirmación junto a los fragmentos que ella cita y nada del razonamiento del agente. También clasifica la respuesta (respuesta, pregunta aclaratoria o abstención) y separa las frases sin cita que afirman una regla (`sin_cita`) de las que solo enlazan, recomiendan o preguntan, que se descartan.

Si el juez no se pronuncia sobre una afirmación citada, queda `sin_comprobar`. Si la llamada falla, se rellena `error` y la respuesta sale como no verificada.

Cuando se acaban las revisiones, `retirar_afirmaciones` quita del texto lo que quedó `no_respaldada`, `cita_inexistente`, `no_vigente` o `sin_cita`, siempre que quede al menos una afirmación respaldada; si no queda ninguna, el llamador se abstiene como antes. Lo retirado sigue en `claims` con `withdrawn: true` y su motivo. `parcial` y `sin_comprobar` se quedan en el texto, marcadas.

La salida por afirmación (`ClaimCheck`) lleva estado, motivo, método (`reglas`, `literal`, `juez`), si se retiró y una entrada por cita con su existencia, su vigencia y desde cuándo rige. Llega tal cual a la API (`AgentResponse.claims`) y el panel «Comprobación afirmación por afirmación» la pinta con Primer: etiqueta de estado, cita tachada si no existe, icono de historial si no regía, motivo y método.

## Consecuencias

- Una afirmación que copia el artículo no gasta llamada al modelo, y una respuesta en la que todo se resuelve en código tampoco.
- Una cita inventada o una redacción derogada nunca dependen del criterio de un modelo.
- El juez es más barato y ve menos texto, así que se equivoca menos al cruzar fragmentos.
- Una respuesta apoyada solo en doctrina superada ahora se abstiene después de la revisión, en vez de mostrarse como verificada en parte. Si junto a ella se cita la resolución que la supera, se verifica como antes.
- Las pruebas que guionizan al verificador numeran las afirmaciones que llegan al juez (`A1`, `A2`…, primero las citadas). El proveedor de reproducción de `nucleo/evaluacion/reproduccion.py` tiene que contestar con ese esquema.
- Desaparecen `VERIFIER_SYSTEM_PROMPT` y `VERIFIER_SCHEMA` de `agent/prompts.py`: el prompt y el esquema del juez están en `agent/verifier.py`.
- El asesor fiscal hace lo mismo cuando responde solo (paso directo): `agent/agent.py` pasa el ejercicio del expediente como `fecha_caso` y llama a `retirar_afirmaciones` antes del veredicto.
