# Un plan sobre una carpeta tuya

Fecha: 30-11-2026. Estado: pendiente de aprobar.

## Para qué

Darle a Magister la ruta de una carpeta del equipo y que prepare un plan con calendario **sobre ese material**, en vez de inventar lecciones. El primer caso es `C:\Users\Nuria\ai-engineering-drills`: 15 cuadernos de drills para hacer en diciembre de 2026, antes de los proyectos propios, dentro de la búsqueda de trabajo de AI engineer.

Dicho por el usuario: en local; dar rutas y volcar carpetas y cosas grandes; que estructure el plan y no solo cree cosas; que sugiera teoría por si la quiere; los drills, de momento, en su propio Jupyter; los cuadernos pueden venir bien para estudiar en algunos casos, pero no en todos.

## Objetivos

1. Registrar una carpeta por su ruta, ver qué hay antes de leer el contenido y decidir qué se queda fuera.
2. Un plan que cubre todas las unidades de la carpeta, una sola vez, con su calendario.
3. Saber qué drills están superados sin apuntarlos a mano, y proponer el reajuste si se va tarde.
4. Sugerir teoría por lección, y generarla solo si se pide.
5. Que el tutor pueda citar los cuadernos sin enseñar sus soluciones.

## Fuera de esta versión

- **Jupyter dentro de Magister.** Va en un diseño aparte (fase 2), junto con cuadernos que genere Magister para las materias a las que les convengan. Aquí solo se deja preparado: cada lección guarda qué unidades contiene, sin suponer dónde se abren.
- **Arrastrar una carpeta en el navegador.** El navegador no da la ruta, así que no se podría leer el marcador ni volver a mirar los cambios. Se pega la ruta.
- **Escribir en la carpeta.** Magister solo lee. Nunca ejecuta cuadernos ni modifica el marcador.
- **Repasar los drills difíciles a los tres días.** Los repasos de conceptos siguen como hasta ahora.
- **La versión Docker**, que no ve las carpetas del equipo.

## Lo que la haría fracasar

- Que se cuele un secreto o una solución en el índice o en un prompt.
- Que gaste cuota sin pedirlo: ni teoría, ni research, ni material automático en estas lecciones.
- Que el plan se deje drills, repita alguno o recorte horas sin decirlo.
- Que cambie el calendario sin que se acepte.

## Formas consideradas

- **A. Inventario por código y plan sobre él. Elegida.** El código saca las unidades y el modelo solo ordena, agrupa y sugiere. Gasta poco y se comprueba. A cambio, cada tipo de carpeta necesita su lector.
- **B. Un agente que explora la carpeta.** Más flexible, pero gasta más cuota, rompe la regla de lanzar `claude` sin herramientas y podría leer secretos.
- **C. Volcarlo al buscador y usar el planificador actual.** Más rápido, pero solo ve títulos y 12 apartados por documento, seguiría inventando lecciones y no sabría qué está hecho.

## Cómo se ve

En Biblioteca, «Añadir carpeta». En Estudio libre, si el mensaje contiene una ruta, aparece un botón «Ver esta carpeta»; nunca se lee sola por escribirla.

```
C:\Users\Nuria\ai-engineering-drills
Taller con marcador · 15 cuadernos · ~60 h (estimadas)
Se lee:    taller\m01…m10, e01…e04, d01
Fuera:     fabrica\, _antiguo\, .env              [Cambiar]
                              [Preparar el plan]

L1  La llamada · drills 1–7      2 h    mar 1, 18:00
    [Abrir cuaderno]  Teoría: conviene · «qué es un token»  [+ Teoría]
L2  La llamada · drills 8–15     2 h    mié 2, 18:00
Marcador leído a las 20:14 · 0 de 225 superados        [Actualizar]
```

Las cifras del dibujo son de ejemplo. «Preparar el plan» abre el diagnóstico de siempre, que solo pregunta lo que falta (días, horas, plazo). Después se propone y se acepta como cualquier plan.

## Cómo funciona

### 1. Recorrer (`magister/carpetas`, sin modelo)

- `recorrer(ruta)` lista nombres, tamaños y tipos, y devuelve un inventario. El contenido solo se lee tras confirmar.
- Lectores, del más específico al más general:
  1. **Taller con marcador:** hay un `lab/_temario.json`. Las unidades son los drills de ese fichero y solo cuentan los cuadernos que nombra; `fabrica/` y `_antiguo/` quedan fuera.
  2. **Cuadernos sueltos** (`.ipynb`): una unidad por apartado de segundo nivel.
  3. **Documentos** (`.md`, `.pdf`, `.txt`, `.html`): una unidad por fichero; si es largo, por apartado.
- Una unidad tiene `id` estable (ruta relativa y número de drill o apartado), `fichero`, `titulo`, `orden`, `nivel` y `minutos`.
- `minutos` los pone el código según el nivel (🟢🟡🔴⚫) o el tamaño del texto. Se calibra para que un cuaderno dé entre 3 y 5 h, lo que dice el LEEME. El reparto por nivel es una función corta, `minutos_de`, reservada para que la escriba el usuario si quiere; si no, se usa un valor por defecto.
- Topes en `MAGISTER_CARPETA_*`: 5.000 ficheros y 50 MB por fichero. Lo que se queda fuera se enseña, nunca se omite en silencio.
- Con más de 400 unidades, el modelo ordena ficheros en vez de unidades y el código agrupa dentro de cada uno.

### 2. Leer e indexar (trabajo en la cola)

- `.ipynb` se convierte a Markdown: celdas de texto y de código, sin salidas, sin imágenes y sin los bloques `<details>` de solución. Se cumple `version.texto[inicio:fin] == fragmento.texto` sobre ese Markdown.
- Reutiliza `ingesta` y `reingerir`, que ya retira lo borrado. No hay dependencias nuevas: un cuaderno es JSON.
- Todo va marcado con `marcar_externo` al entrar en un prompt.

### 3. Planificar

- Prompt nuevo, `planificar_carpeta.md`, y esquema `PlanSobreUnidades`: título, lista de ids de unidad, objetivos, conceptos, dependencias, `teoria` (no, conviene o imprescindible) y por qué. **El modelo no escribe horas.**
- Reglas en código: cada unidad exactamente una vez, ninguna inventada, el orden dentro de un cuaderno se respeta, y ninguna lección pasa de `horas_max_leccion`. Si tras los reintentos falla, el código reparte las unidades en su orden y lo dice.
- Las horas son la suma de `minutos`. No se aplican `error_alcance` ni `ajustar_a_alcance`: ese tope (30 h) recortaría el plan.
- Si no cabe en el plazo, se usa `negociar`. No se quita ningún drill sin que se acepte.
- El plan propuesto en el LEEME del repo entra como sugerencia de orden, marcada como contenido externo.

### 4. Marcador y reajuste

- Se lee `taller/.progreso.json` al abrir el plan y con «Actualizar». Si no existe, el progreso es cero. Si está a medio escribir, se conserva la última lectura y se avisa.
- Una unidad está hecha cuando **todas** sus comprobaciones tienen `superado`.
- Una lección con todas sus unidades hechas se marca hecha. Si está a medias, sus horas pendientes bajan en proporción a los minutos hechos; entre eso y las sesiones hechas cuenta el mayor, sin sumarlos.
- El calendario solo cambia con el reajuste que ya existe y hay que aceptar.

### 5. Teoría

- `teoria` es una sugerencia aparte de `necesita_fuentes`. «+ Teoría» lanza los apuntes de la lección con sus conceptos y el texto de sus unidades (sin soluciones).
- Las lecciones con unidades quedan fuera del research automático y de la generación automática, aunque el tema tenga material propio.

### 6. Abrir

- Con `MAGISTER_JUPYTER_URL`, el botón abre el cuaderno en ese Jupyter. Sin ella, el servidor lo abre con el programa predeterminado: solo por id de unidad, solo `.ipynb` y solo dentro de una carpeta registrada.

## Datos

Migración de Alembic con dos tablas, que también entran en «Descargar mis datos» y en el borrado:

- `carpetas`: ruta, nombre, tema, lector, exclusiones, inventario y última lectura.
- `lecciones_unidades`: plan, lección, carpeta, id de unidad y orden. Al sustituir un plan, el progreso se vuelve a calcular del marcador.

Módulo nuevo `carpetas`: importa de `datos`, `fuentes`, `seguridad` y `config`; `api` y `trabajos` importan de él. La parte pura (`plan/unidades.py`) no importa de nada de eso. `flujo` recibe el inventario ya hecho. Se añade a `CLAUDE.md` y lleva su ADR, la siguiente libre.

## Seguridad

- Solo con `MAGISTER_CARPETAS_LOCALES=1`, que pone `arrancar.ps1`. Apagado por defecto y en Docker.
- La ruta se resuelve y tiene que estar dentro de la carpeta del usuario, sin ser ella. Nunca `AppData`, carpetas que empiecen por punto, ni los secretos de Magister. No se siguen enlaces ni uniones que salgan de la carpeta.
- Siempre fuera: `.env*`, `.git`, `secretos`, entornos virtuales, `node_modules`, cachés y ficheros de claves. No se pueden volver a incluir.
- Un fichero que contenga algo con forma de clave no se indexa y se enseña cuál es, sin enseñar la clave.
- Lo indexado que se recupere, y los títulos del inventario, viajan a Claude. La pantalla lo dice antes de confirmar.

## Cómo se comprueba

- Sin red ni `claude`: lectores con una carpeta de prueba, soluciones retiradas, exclusiones, enlaces que salen, rutas prohibidas, reglas del plan, marcador ausente, a medias y roto, reparto de respaldo.
- Una prueba con `MAGISTER_MOTOR=eco` del recorrido entero hasta guardar.
- A mano, al final: registrar `ai-engineering-drills`, comprobar que el plan tiene los 15 cuadernos y que buscar «solución» no devuelve ninguna. Esa prueba gasta cuota y se avisa antes.

## Decidido por quien lo construye

Los nombres internos, la disposición exacta de Biblioteca y los textos, en español e inglés con las mismas claves.

## Antes de empezar

La rama `video-desde-estudio-libre` tiene 46 ficheros modificados y unos 30 nuevos sin commit, tres de ellos migraciones, y toca ficheros que este trabajo también toca (`config.py`, `tus_datos.py`, `trabajador.py`, `i18n`). La migración nueva tiene que ir detrás de esas tres, así que ese trabajo se cierra primero.
