# Temas desde el chat, sin plan

Fecha: 02-12-2026. Estado: implementado (ADR-0025). Aprobado por el usuario («puedes implementar lo que decimos»).

## Para qué

Organizar material de estudio (el primer caso: 20 papers de AI engineering, uno al día) en temas y en el calendario
**sin pasar por el plan ni por el roadmap**. Dicho por el usuario: «que el ayudante o el estudio libre le pase lo que
quiero, le diga haz un tema y ale: básicamente las funciones incluidas en roadmap pero diseccionadas»; y «repártemelos
en el calendario como mejor veas».

## Acciones (todas en Estudio libre, por escrito)

| Se pide | Qué hace | Modelo |
|---|---|---|
| «Haz un tema de harness» | Propone crear el tema (y meter lo adjuntado, si hay) | No |
| «Mete estos PDF en harness» | Propone asignar lo adjuntado a ese tema (existente o nuevo) | No |
| «Organiza mis papers por tema» | Haiku lee título y comienzo de cada documento y propone el reparto | Sí, una llamada |
| «Repártemelos en el calendario» | Una lectura al día a partir de mañana, en la agenda | No |
| «Hazme fichas del tema harness» | El documento a petición de siempre (ADR-0022), con los documentos del tema como contexto | El de siempre |

Igual que el borrador de proyecto: **el modelo (o la heurística) propone y aplicar es un botón**. La tarjeta deja
quitar documentos o cambiar el nombre antes de aceptar.

## Fuera de esta versión

- El asesor de proyectos: sigue con su lista cerrada; no gana estas acciones.
- Un tema sigue sin plan hasta que se pida uno con el flujo de siempre.
- Detección con modelo: frases que no casen siguen al tutor como hoy.

## Cómo funciona

### Una propuesta, un aplicar

El evento nuevo del chat es `temas_propuesta` y se guarda con el mensaje (`extra["temas"]`) para que la tarjeta vuelva
al recargar. Su forma:

```json
{"accion": "crear|meter|organizar|calendario",
 "temas": [{"nombre": "Harness", "tema_id": null, "documentos": [{"documento_id": 7, "titulo": "Meta-Harness"}]}],
 "lecturas": [{"fecha": "2026-12-03", "hora": null, "documento_id": 7, "titulo": "Meta-Harness", "tema": "Harness"}]}
```

Las lecturas llevan `tema` (el nombre de un tema de la propuesta o uno existente), no `tema_id`; sin él, el evento
toma el tema del documento.

`POST /api/temas/aplicar` recibe la propuesta (tal cual o editada) y, en una transacción, todo o nada: crea los temas
nuevos (o reutiliza el que ya se llame igual, sin distinguir mayúsculas ni espacios de más), asigna los documentos y
crea los eventos de agenda (`tipo = deber`, con el tema). El título de cada lectura sale del documento, no de la
propuesta, y un documento que ocupa varios días sale numerado («ReAct (1/2)»). Un documento o un tema que no existen,
un documento en dos temas, un tema sin nombre o una lectura que apunta a un tema que no está dan un 422 y no se
aplica nada.

`PUT /api/fuentes/documentos/{id}/tema` mueve un documento de tema (o lo deja sin tema) desde Biblioteca.

`POST /api/temas/organizar` (`{todos, idioma}`) devuelve la misma propuesta que «organiza mis papers por tema» en el
chat, para el botón «Organizar por tema» de Biblioteca: `{propuesta, quedan}`, con `propuesta` nula si no hay nada que
organizar y un 503 si el modelo no contesta. Tampoco aplica nada.

### Detección (`flujo/temas.py`, puro)

Como `flujo/documentos.py`: verbos y objetos en la misma frase, español e inglés, con tabla de frases en los tests.
El nombre del tema se saca del mensaje («un tema de X», «en el tema X», «en X»). Va en `atajo` antes que los documentos:
crear, meter y organizar ceden ante `pide_plan`; el calendario no, porque `detectar` ya descarta lo que nombra un plan,
un roadmap o un temario. «Del tema X» (`tema_nombrado`) no es una acción: convierte un documento pedido en documento
del tema, y `eventos_del_atajo` pasa a `pedir` las versiones de sus documentos (como mucho 20).

### Organizar (Haiku)

Prompt `temas_organizar.md` (tarea `extraer`), esquema con `estructurar`. Entra la lista de temas existentes y, por
documento, su id, título y los primeros 1.500 caracteres (`MAGISTER_TEMAS_COMIENZO`), marcados con `marcar_externo`.
Sale, por documento, el nombre del tema elegido; que sea nuevo lo decide el código comparando con los existentes. El
código comprueba que están todos una vez, que no hay ids inventados, y limita los temas nuevos
(`MAGISTER_TEMAS_NUEVOS_MAX`, 8). Entran como mucho `MAGISTER_TEMAS_ORGANIZAR_MAX` documentos (60) por llamada; si
quedan más, se avisa. Por defecto clasifica los documentos sin tema; «todos» los incluye todos.

### Calendario (código)

`plan/lecturas.py`, puro: reparte los documentos en orden, uno por día desde mañana, sin hora salvo que el mensaje la
diga. Los largos ocupan más días según su longitud (`dias_de_lectura`, la regla que escribe el usuario; de momento
devuelve 1). Sin `date.today()`: el día entra como argumento. Los documentos salen del tema nombrado o de lo
adjuntado, y lo que ya está en la agenda sin hacer desde mañana se deja fuera.

## Datos

Sin tablas nuevas: `documentos.tema_id`, `temas` y `eventos` ya existen.

## Cómo se comprueba

Sin red ni `claude`: tablas de frases de la detección, reglas del reparto, aplicar (crea, reutiliza, rechaza ids
inexistentes), y el recorrido del chat con `MAGISTER_MOTOR=eco`. A mano: los 20 papers, etiquetados a mano, para medir
cuántos clasifica bien Haiku (gasta cuota; se avisa antes).

## Por fases

1. API: mover documento y aplicar propuesta.
2. Chat: crear y meter, con la tarjeta.
3. Organizar con Haiku.
4. Calendario.
5. Material del tema.
6. Biblioteca (mover y «Organizar por tema»), ADR y `CLAUDE.md`.
