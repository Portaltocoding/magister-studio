# El ayudante con herramientas: peticiones abiertas sin que se vuelva loco

Fecha: 02-12-2026. Estado: aprobado (ampliar el asesor; de lo que gasta cuota, solo preparar material).

## Para qué

Pedirle a Magister cosas abiertas («reorganízame la semana, que voy tarde con RAG», «ordena los papers nuevos y
repártelos con los de harness primero», «prepárame fichas de lo que llevo flojo») y que las haga con todo lo que la
app sabe hacer, sin tocar nada a tus espaldas. Dicho por el usuario: «un agente con herramientas, para que no se vuelva
loco y pueda hacer de todo».

## La decisión de fondo: ampliar el asesor, no hacer otro agente

El asesor (la mascota, ADR-0017) ya es ese agente: un bucle corto leer → decidir con `estructurar` (el modelo corre
sin herramientas propias), una lista cerrada de acciones validadas en código (`asesor/cambios.py`), propuestas
guardadas con la huella de lo que tocan, y un arnés que aplica solo con tu botón, vuelve a validar y sabe deshacer.
Hoy solo llega a proyectos, al plan activo, a Mis notas y a la agenda. Esta versión le da el resto de la app.

Un agente nuevo duplicaría el arnés, las propuestas y la eval, y dejaría dos sitios donde mirar qué puede hacer la app.

## Qué gana

### Lecturas nuevas (`asesor/herramientas.py`, solo leen)

| Herramienta | Qué devuelve |
|---|---|
| `ver_temas` | Tus temas con cuántos documentos tienen, si tienen plan y cuántos documentos hay sin tema |
| `ver_documentos` | Los documentos de un tema (o los sin tema), con id, título y longitud |
| `ver_progreso` | Conceptos flojos y dominados, repasos que vencen y lo último estudiado (de `aprender`) |
| `buscar_en_fuentes` | Fragmentos de tus documentos para una consulta (el `Buscador` de siempre, inyectado desde `api`) |

Lo que lean de tus documentos entra marcado como externo (`marcar_externo`): un PDF con órdenes dentro como mucho
produce una propuesta rara, que no se aplica sola.

### Acciones nuevas (`asesor/cambios.py`, lista cerrada)

| Acción | Qué hace al aplicar | Deshacer |
|---|---|---|
| `crear_tema` | Crea un tema sin plan | Lo borra si sigue vacío |
| `mover_documento` | Cambia un documento de tema (o lo deja sin tema) | Lo devuelve a donde estaba |
| `repartir_lecturas` | Lecturas en la agenda con `plan/lecturas.repartir` (el modelo no pone fechas a mano) | Borra las que creó |
| `preparar_documento` | Fichas, apuntes o diapositivas de un tema, por la cola de siempre (ADR-0022) | No (ha gastado cuota) |

Se simulan como las demás, sobre una copia: ids que existen, temas que existen o se crean en la misma propuesta, nada
de repartir documentos que no estén en ningún sitio.

### Límites duros, en código

- **Vueltas y lecturas:** los topes de hoy (`MAGISTER_ASESOR_VUELTAS`, `MAGISTER_ASESOR_LECTURAS`); la última vuelta
  solo puede proponer.
- **Pasos por propuesta:** `MAGISTER_ASESOR_ACCIONES_MAX` (por defecto 25). Una propuesta más larga vuelve al modelo.
- **Cuota:** las acciones que gastan modelo al aplicar (`preparar_documento`) llevan la marca `gasta` y cuentan contra
  `MAGISTER_ASESOR_GASTO_MAX` (por defecto 2 por propuesta). La tarjeta las enseña con su aviso de cuota.
- **Fuera de la lista no hay nada:** ni borrar documentos, ni planes, ni ajustes. Si se le pide, dice dónde se hace.

### Cómo lo ha pensado

Cada vuelta ya devuelve `falta` («qué me falta saber para proponer»). Se guarda con la propuesta junto con las
lecturas hechas, y la tarjeta lo enseña plegado: «Ha mirado tus temas, los documentos sin tema y tu agenda de la
semana; ha propuesto esto porque…». Es la traza para ti, además de la de `observar` para depurar.

### Dónde se usa

1. **La mascota**, como hoy, en cualquier pantalla.
2. **Estudio libre (fase 2):** el tutor puede acabar su respuesta con el mismo bloque ```` ```cambio ```` cuando le
   pides que haga algo que los atajos sin modelo no cubren. Los atajos (`flujo/documentos.py`, `flujo/temas.py`) van
   antes y siguen siendo instantáneos y gratis.

## Evals

`uv run python -m evals.asesor ayudante`, con el modelo de verdad y tope de llamadas, sobre la base de pruebas
sembrada (temas, 12 documentos, agenda, un plan). Un banco de 10 peticiones abiertas, **puntuado por código**:

- acciones que tiene que haber (por tipo y objetivo) y acciones prohibidas;
- la propuesta pasa `simular`;
- gasto dentro del tope; número de vueltas y llamadas.

Guarda la ejecución para `evals.regresion`, como el modo `plan`.

## Datos

Sin tablas nuevas: las propuestas van en `asesor_cambios` (con sus lecturas y su `falta` en el JSON que ya guarda).
Deshacer necesita guardar el estado anterior de lo que toca (tema anterior de cada documento movido, ids de eventos y
temas creados) en el mismo JSON de deshacer que ya usa el arnés.

## Cómo se comprueba

Sin red ni `claude`: simulación de cada acción nueva (vale y no vale), aplicar y deshacer cada una, topes de pasos y
de gasto, lecturas nuevas con base de pruebas, y el recorrido por la API con el motor eco. A mano y gastando cuota
(se avisa antes): el banco de evals.

## Por fases

1. Lecturas nuevas.
2. Acciones `crear_tema`, `mover_documento`, `repartir_lecturas` con simular, aplicar y deshacer.
3. Topes de pasos y de gasto, y `preparar_documento`.
4. «Cómo lo ha pensado» en la tarjeta.
5. Banco de evals.
6. Estudio libre puede ofrecer cambios.
