# Fixtures del grafo de la norma

Texto consolidado real de dos normas, descargado de www.boe.es el 29 de noviembre de 2026 (última actualización
consolidada: 25 de noviembre de 2026):

- `BOE-A-2006-20764`: Ley 35/2006, del IRPF (LIRPF).
- `BOE-A-2007-6820`: Real Decreto 439/2007, Reglamento del IRPF (RIRPF).

De cada una hay dos formatos:

- `<ID>.boe.xml`: la API de datos abiertos (`/datosabiertos/api/legislacion-consolidada/id/<ID>/texto`), con todas
  las versiones de cada bloque, y su sidecar `<ID>.boe.json` (título y rango tomados de `/metadatos`).
- `<ID>.html`: la página consolidada (`/buscar/act.php?id=<ID>`).

Los ficheros están recortados para que pesen poco. Se conservan el marcado y el texto del BOE tal cual; solo se
quitan bloques enteros, scripts, estilos y la lista de marcadores. Se dejan todos los encabezados (títulos,
capítulos, secciones) y estos preceptos:

| Norma | XML | HTML |
| --- | --- | --- |
| LIRPF | a33, a38, a68 (solo sus dos últimas versiones), davigesimatercera | a7, a33, a38, a68, davigesimatercera |
| RIRPF | a41, a41bis, a54, dtnovena | a41, a41bis, dtnovena |

El artículo 54 del RIRPF está marcado con `fecha_caducidad="20131206"` en el XML y la página ya no lo muestra.

La doctrina de los tests (`tests/conocimiento/corpus_grafo.py`) es inventada y usa números que no existen
(V9901-26, V9902-12, TEAC 00/09901/2024).
