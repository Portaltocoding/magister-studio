# Adjuntos que se ven avanzar y se leen más rápido (diseño corto)

## Por qué

El 09-12 se adjuntaron en el chat tres libros en PDF (unas 400 páginas cada uno). El primero tardó 8 minutos en quedar listo y la caja solo decía «leyéndolo…»: no se distinguía de un cuelgue. Medido con el código del servidor sobre ese libro (1,1 M de caracteres, 1.035 trozos):

- **Trocear: 71 s.** `_partir`, `_con_solape` y `_juntar_cortas` llaman a `contar_tokens` 52.856 veces sobre tramos que se solapan: tokenizan 13,6 M de caracteres para un texto de 1,1 M.
- **Embeber: unos 2–4 min.** `embeber` codifica los 1.035 trozos en una sola llamada, en CPU, sin avance visible.
- Los otros dos libros esperaron sin empezar: el bucle de fondo hace una pasada cada vez y en fila.

## Objetivos

- **A. Que se vea qué pasa.** Cada adjunto enseña su etapa y su avance: «en cola», «sacando el texto», «troceando», «340 de 1.035 · quedan unos 2 min», «listo».
- **C. Que vaya más rápido.** Un libro de 400 páginas se trocea en segundos, no en un minuto. Los vectores se calculan por tandas y avisan de su avance.

## Fuera de este cambio (vendrán después, en este orden)

- **B.** Que un documento corto no espere en la fila detrás de uno largo, con dos documentos a la vez como mucho.
- **D.** Que el tutor conteste con lo ya leído y diga qué falta, en vez de esperar a todos los adjuntos.
- Usar la GPU, o cambiar de modelo de embeddings o de configuración del índice.

## Lo que no puede pasar

- Que un trozo pase de los 400 tokens de la configuración, o que se rompa `version.texto[inicio:fin] == fragmento.texto`.
- Que los vectores cambien: mismo modelo, mismos prefijos, mismo `normalize`.
- Que el avance se quede «atascado» en la web si la API se reinicia: sin dato de avance, la caja vuelve a decir «leyéndolo…», como ahora.

## Enfoques considerados

1. **Contar los tokens una sola vez (elegido para C).** Se tokeniza el texto entero una vez, con las posiciones de cada token (`return_offsets_mapping` del tokenizador rápido), y se cuenta un tramo `[a, b)` restando en una tabla acumulada: O(1) por consulta. La cuenta puede diferir en uno o dos tokens de tokenizar el tramo suelto (por los bordes de palabra). Por eso cada trozo final se cuenta de verdad una vez y, si pasa del máximo, se vuelve a partir. Un trozo nunca pasa de 400.
2. Memorizar `contar_tokens`: casi no ayuda, porque los 52.856 tramos son casi todos distintos.
3. Paralelizar el troceo en hilos: el tokenizador ya usa Rust y el bucle voraz es secuencial. Se complica mucho para ganar poco.

**Para A:** el avance se guarda **en memoria**, en un registro de la API (`fuentes/progreso.py`: `version_id → etapa, hechos, total, desde`), y no en la base. El bucle de ingesta corre dentro de la API (`app.py`), así que la ruta lo ve sin coste. Si la API se reinicia, el trabajo vuelve a empezar de todos modos, así que no se pierde nada que valga la pena guardar. Persistirlo en una columna obligaría a una migración y a escribir en la base cada pocos segundos. Si lo indexa la orden `magister indexar` (otro proceso), la web no ve el avance y sigue diciendo «leyéndolo…».

## Diseño

**Servidor**
- `fuentes/trocear.py`: un `Contador` por llamada a `trocear` que tokeniza el texto una vez y responde `tokens(a, b)`. `_partir`, `_con_solape`, `_juntar_cortas` y `_trocear_rangos` lo usan en vez de `contar_tokens(texto[a:b])`. Al final, una comprobación exacta por trozo. Con `MAGISTER_EMBEDDINGS=falso`, el contador hace lo mismo que hoy (regex).
- `fuentes/embeber.py`: `embeber(..., al_avanzar=None)` codifica en tandas (p. ej., 64 trozos) y llama a `al_avanzar(hechos, total)` tras cada una. Mismos vectores que hoy.
- `fuentes/progreso.py` (nuevo, puro): `marcar(vid, etapa, hechos=None, total=None)`, `leer(vid)` y `quitar(vid)`. Lo usa `ingesta.py`: «en cola» al ver la versión en la pasada, y luego «texto», «troceando», «vectores» (con hechos y total) y quitar al quedar lista o en cuarentena.
- `GET /api/versiones/{vid}` añade `progreso` cuando lo hay: `{etapa, hechos, total, segundos}`.

**Web**
- `componentes/adjuntosPuro.ts`: una función pura `textoDeAvance(progreso)` que da «en cola», «sacando el texto…», «troceando…» o «340 de 1.035 · quedan unos 2 min». El tiempo que queda se calcula con el ritmo observado y no se enseña hasta tener al menos una tanda.
- `usarAdjuntos.ts` guarda `progreso` en cada adjunto al consultar su versión; el chip lo muestra en lugar de «leyéndolo…».
- Textos nuevos en `i18n/es.ts` y `en.ts`.

## Cómo se comprueba

- `uv run pytest`: los trozos de `trocear` cumplen el máximo y el invariante de rangos en textos de prueba (incluido uno sin encabezados y largo); `embeber` por tandas da los mismos vectores que de una vez; el registro de avance.
- `npm test`: `textoDeAvance` en cada etapa, sin datos y con tiempo estimado.
- A mano: volver a medir el libro 28 con el script de medición (objetivo: trocear en menos de 10 s) y adjuntar un PDF largo para ver el avance en la caja.

## Queda a criterio de quien lo construya

El tamaño exacto de la tanda, la frecuencia de consulta de la web (hoy, 2,5 s) y la redacción de los textos del chip.
