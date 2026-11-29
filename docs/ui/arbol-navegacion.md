# Árbol de navegación (fase 2)

Este es el árbol que la fase 2 del rediseño (propuesta del 29 de noviembre de 2026) construye en el frontend. Está escrito para hacer con él un *tree test* antes de juzgar la interfaz: se enseña solo el árbol, sin pantallas, y se pide a cada participante que diga dónde buscaría algo. Si la gente no encuentra las cosas aquí, tampoco las encontrará con colores y botones.

## El árbol

Arriba del todo hay cinco destinos. Entre paréntesis, la dirección que abre cada nodo.

- Hoy (`/hoy`)
  - Necesita tu visto bueno
  - Vence pronto
  - En marcha
  - Novedades
  - Todos los avisos (`/hoy/avisos`)
- Preguntar (`/c/<id>`)
  - Conversaciones recientes
  - Conversación nueva
- Encargos (`/encargos`)
  - Investigación con fuentes (`/encargos/investigar`)
  - Tarea de varios pasos (`/encargos/tareas`)
  - Consejo para decisiones difíciles (`/encargos/consejo`)
  - Misión en una web (`/encargos/navegador`, solo si el servidor tiene el navegador activo)
- Áreas (`/areas`)
  - Dinero y gastos (`/areas/dinero/resumen`)
    - Resumen
    - Calcular
      - Planificar tu dinero (`/areas/dinero/calcular/planificar`)
    - Datos
    - Ajustes
  - Casa y suministros (`/areas/casa/resumen`)
    - Resumen
    - Calcular (todavía sin calculadoras)
    - Datos
    - Ajustes
  - Impuestos y trámites (`/areas/impuestos/resumen`)
    - Resumen
    - Calcular
      - Simulador de IRPF (`/areas/impuestos/calcular/simulador`)
      - Autónomos: modelos 130 y 303 (`/areas/impuestos/calcular/autonomos`)
      - Optimizar antes de fin de año (`/areas/impuestos/calcular/optimizador`)
    - Datos
    - Ajustes
- Tú (`/tu`)
  - Lo que sé de ti (`/tu/lo-que-se`)
    - Datos (`/tu/lo-que-se/datos`)
    - Preferencias (`/tu/lo-que-se/preferencias`)
    - Recuerdos (`/tu/lo-que-se/recuerdos`)
  - Conexiones (`/tu/conexiones`): Gmail y lo que no pertenece a un área
  - Avisos y dispositivos (`/tu/avisos`)
  - Privacidad y cuenta (`/tu/privacidad`, solo con cuenta)
  - Calidad del asistente (`/tu/calidad`, plegado): revisión de errores

La paleta (⌘K o Ctrl+K, y también la tecla `/`) llega a cualquier nodo por su nombre. Los atajos `g` seguida de una letra llevan a cada destino: `g h` Hoy, `g p` Preguntar, `g e` Encargos, `g a` Áreas, `g t` Tú.

## Enlaces antiguos

Las notificaciones push ya enviadas y los accesos directos de la app instalada llevan a `/?panel=<id>`. Al abrir la app, ese enlace se cambia por su dirección nueva sin crear una entrada en el historial:

| `?panel=` | Dirección nueva |
|---|---|
| `avisos` | `/hoy` (la hoja «Todos los avisos» sigue en `/hoy/avisos`) |
| `modulos` | `/areas` (con `?correo=` de vuelta de Google, `/tu/conexiones`) |
| `expediente` | `/tu/lo-que-se/datos` |
| `preferencias` | `/tu/lo-que-se/preferencias` |
| `recuerdos` | `/tu/lo-que-se/recuerdos` |
| `simulador` | `/areas/impuestos/calcular/simulador` |
| `autonomos` | `/areas/impuestos/calcular/autonomos` |
| `optimizador` | `/areas/impuestos/calcular/optimizador` |
| `planificar` | `/areas/dinero/calcular/planificar` |
| `investigar`, `tareas`, `consejo`, `navegador` | `/encargos/<id>` |
| `movil` | `/tu/avisos` |
| `revision` | `/tu/calidad` |
| `privacidad` | `/tu/privacidad` |
| cualquier otro | `/hoy` |

## Tareas para el test

Cada tarea lleva el nodo que cuenta como acierto. Se dan en orden aleatorio y sin nombrar ningún nodo del árbol.

1. «El asistente te ha preparado un correo para tu vecina. ¿Dónde lo apruebas?» Acierto: Hoy › Necesita tu visto bueno.
2. «Quieres saber qué plazos tienes este mes.» Acierto: Hoy › Vence pronto.
3. «Encargaste un estudio sobre coches eléctricos ayer. ¿Dónde miras cómo va?» Acierto: Hoy › En marcha, o Encargos › Investigación con fuentes.
4. «Quieres calcular cuánto te sale la renta si cambias de trabajo.» Acierto: Áreas › Impuestos y trámites › Calcular › Simulador de IRPF.
5. «Eres autónomo y quieres el importe del modelo 130 de este trimestre.» Acierto: Áreas › Impuestos y trámites › Calcular › Autónomos.
6. «Dudas entre amortizar hipoteca o aportar al plan de pensiones.» Acierto: Áreas › Dinero y gastos › Calcular › Planificar, o Preguntar.
7. «Cerebro cree que tienes un hijo y tienes dos. ¿Dónde lo corriges?» Acierto: Tú › Lo que sé de ti › Datos.
8. «Le dijiste que no te propusiera fondos de inversión y quieres quitarlo.» Acierto: Tú › Lo que sé de ti › Preferencias.
9. «Quieres que deje de leer tu Gmail.» Acierto: Tú › Conexiones.
10. «Quieres que el móvil te avise cuando algo venza.» Acierto: Tú › Avisos y dispositivos.
11. «Quieres apagar el seguimiento de la factura de la luz.» Acierto: Áreas › Casa y suministros › Ajustes.
12. «Buscas lo que hablasteis la semana pasada sobre la junta de la comunidad.» Acierto: Preguntar › Conversaciones recientes.

## Qué mirar en los resultados

Para cada tarea, el porcentaje de acierto directo (sin volver atrás) y el primer nodo elegido. Las tareas 3 y 6 tienen dos respuestas válidas a propósito: si casi todo el mundo elige la misma, la otra puerta sobra. Si la tarea 11 acaba en Tú y no en Áreas, encender o apagar un área se entiende como un ajuste de la cuenta y Ajustes debería pasar a Tú. Si la 7 acaba en Áreas › Impuestos › Datos, conviene que esa pestaña enseñe los mismos datos y lo diga.
