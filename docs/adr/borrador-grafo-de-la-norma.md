# ADR (borrador): el agente navega la normativa como un grafo extraído del texto del BOE

- Estado: Propuesto
- Fecha: 2026-11-29
- Decisores: Plataforma del asistente
- Ámbito: `asistente/conocimiento/boe`, `asistente/conocimiento/indice` (esquema 3 del índice) y las herramientas
  de `asistente/nucleo/agent/navegacion.py`
- Parte de: [ADR 0009](0009-recuperacion-por-articulo.md), que indexa la ley por artículo y con sus versiones

## 1) Contexto

Con el ADR 0009 el agente lee un artículo por su número y en una fecha (`leer_articulo`), pero sigue llegando a él
por parecido (`buscar_fuentes`). Un asesor fiscal no trabaja así. El artículo 38 de la LIRPF exime la ganancia de
vender la vivienda habitual si se reinvierte «en las condiciones que reglamentariamente se determinen»; la
respuesta está en los artículos 41 y 41 bis del RIRPF, y el criterio de la DGT, en consultas que citan el 38.1.
Ninguna de esas tres piezas se parece mucho a la pregunta del usuario, y `leer_articulo` solo listaba las
remisiones salientes de un artículo como texto, sin resolver la norma ni la dirección contraria.

El texto consolidado ya contiene ese grafo. El artículo 41 bis del RIRPF dice «a los efectos previstos en los
artículos 7.t), 33.4.b), y 38 de la Ley del Impuesto»; el título del Real Decreto 439/2007 dice que aprueba «el
Reglamento del Impuesto sobre la Renta de las Personas Físicas»; la página `act.php` enlaza «artículo 42 del Código
de Comercio» con el ancla exacta del otro texto.

## 2) Decisión

1. Las referencias se extraen del texto, sin modelo (`boe/referencias.py`). Se reconocen listas («artículos 7.t),
   33.4.b) y 38»), rangos («33 a 37»), apartados y letras («la letra b) del apartado 1», «el apartado anterior»),
   disposiciones con ordinal escrito o numérico, y la norma de destino tal como la nombra el texto: «de esta Ley»,
   «de la Ley 37/1992», «del texto refundido…, aprobado por el Real Decreto Legislativo 5/2004», «de la Ley General
   Tributaria», «de la LIRPF», «de la citada Ley», «de la Ley del Impuesto». En doctrina se lee además la forma de
   cabecera de la DGT, con la norma delante («LIRPF, Ley 35/2006 arts. 33-4-b), 38-1»), y una referencia sin norma
   se descarta.
2. La norma de destino se resuelve con los títulos (`boe/normas.py`). Del título sale el rango y el número, la materia
   («del Impuesto sobre el Valor Añadido») y si la norma aprueba un reglamento y de qué materia. Así se sabe que el
   RIRPF desarrolla la LIRPF y que «la Ley del Impuesto», dicha por el RIRPF, es la LIRPF.
3. La página consolidada se lee con lxml (`boe/html.py`), por sus clases fijas (`div.bloque[id]`,
   `h4.titulo_*`, `h4.capitulo_*`, `h4.seccion`, `h5.articulo`), y devuelve la misma `Norma` que el XML. Sobre las
   piezas comunes de los fixtures, texto, jerarquía, identificadores y fecha de vigor coinciden con el XML. La
   página solo trae la redacción vigente; lo que aporta son los enlaces explícitos a otras normas. Si una norma
   llega por los dos caminos, los artículos salen del XML y de la página solo se guardan sus enlaces.
4. El esquema 3 del índice añade tres tablas. `referencias` guarda lo que cada texto cita, sin resolver: por fichero para los
   artículos (una fila por versión) y por fragmento para la doctrina, de modo que la ingesta incremental borra y
   reescribe solo lo suyo. `aristas` y `desarrollos` son el grafo resuelto, con tres tipos de arista: `remite`,
   `desarrolla` (de un artículo de un reglamento a la ley que desarrolla) e `interpreta` (de un documento de
   doctrina a un artículo). Cada arista lleva el intervalo de vigencia de la versión que la contiene.
5. El grafo se reconstruye entero cuando hace falta. La ingesta lo marca pendiente y la primera consulta lo
   rehace (0,3 s con la LIRPF y el RIRPF completos: 4.923 referencias y 4.611 aristas). No hay regex en ese
   paso, porque las referencias ya están extraídas. Un índice del esquema 2 se migra al abrirlo para escribir,
   extrayendo las referencias del texto que ya guarda; abierto en solo lectura, el grafo se calcula en tablas
   temporales.
6. Hay cuatro herramientas nuevas en un módulo propio (`nucleo/agent/navegacion.py`), ofrecidas tras `leer_articulo` e
   `indice_norma` cuando el buscador tiene grafo: `seguir_remisiones` (salientes y entrantes), `ver_desarrollo`,
   `doctrina_de_articulo` (cada pasaje como fragmento citable, con su estado en el grafo de citas y si es anterior
   a la redacción vigente en la fecha pedida) y `buscar_en_norma` (cadena literal, al estilo grep, con los
   párrafos citables). Todas aceptan `vigente_en`. La guía de uso va en la descripción de cada herramienta.
7. El lector del XML respeta `fecha_caducidad`: el artículo 54 del RIRPF (deducción por compra de
   vivienda) dejó de regir el 6 de diciembre de 2013 sin versión nueva y antes figuraba como vigente.

## 3) Alternativas

- A. Que un modelo lea cada artículo y escriba sus relaciones. Caro de construir y de mantener al día con cada
  reforma, y sin garantía de que la arista exista en el texto. La redacción legal española remite con fórmulas
  fijas que una gramática pequeña cubre.
- B. Resolver la norma de destino en la ingesta. Obliga a reindexar todo cuando entra una norma nueva, porque la
  resolución depende del catálogo entero. Separar extracción (incremental) y resolución (global y barata) lo evita.
- C. Ofrecer el grafo solo dentro de `leer_articulo`. Mezcla leer y navegar en una herramienta con demasiados
  parámetros, y no da las entrantes ni la doctrina.
- D. Sustituir `buscar_fuentes` por la navegación. La búsqueda sigue siendo la puerta de entrada cuando el agente
  no sabe todavía qué artículo aplica.

## 4) Consecuencias

- `bloques.remisiones()` desaparece; `Precepto.remisiones` se rellena con el extractor nuevo y `leer_articulo` no
  cambia.
- El desarrollo por artículo sale de citas explícitas. El artículo 41 del RIRPF desarrolla el 38 de la LIRPF sin
  citarlo por número, así que `ver_desarrollo` no lo lista; la descripción de la herramienta lo advierte y remite a
  `indice_norma`. Un emparejamiento por rúbricas y por la estructura paralela de ley y reglamento queda pendiente.
- La doctrina se enlaza por citas literales al número del artículo. Una consulta que trata el mismo asunto sin
  citarlo sigue llegando por `buscar_fuentes`.
- Las referencias a normas que no están en el corpus se guardan con el nombre del texto (o con el id del BOE si
  hay enlace) y la herramienta las muestra como «no está en el corpus».
- La estrategia del procesador para el HTML consolidado (`boe-consolidado-html-v1`, en
  `processor/strategies/boe.py`) lee la página con `boe/cargar.py` y la trocea con el mismo `fragmentos_de` que el
  XML, sin Docling. Un artículo que está en las dos copias tiene los mismos `chunk_id`.
- Pendiente fuera de este ámbito: que los investigadores del equipo fiscal (`RESEARCH_TOOLS` en `agent/team.py`)
  reciban las herramientas nuevas.
