# Adjuntos rápidos y con avance visible: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Que trocear un libro grande tarde segundos y que cada adjunto del chat enseñe su etapa y su avance.

**Architecture:** `trocear` cuenta tokens con un `Contador` que tokeniza el texto una vez (tabla de posiciones + `bisect`) y comprueba cada trozo final con la cuenta exacta. `embeber` va por tandas con un callback de avance. Un registro en memoria (`fuentes/progreso.py`) guarda la etapa por versión; `GET /api/versiones/{vid}` lo devuelve y la web lo pinta con una función pura.

**Tech Stack:** Python 3.12, FastAPI, transformers (tokenizador rápido), sentence-transformers; React + TS.

**Spec:** `docs/superpowers/specs/2026-12-09-adjuntos-rapidos-design.md`

## Global Constraints

- Ningún trozo pasa de `params["tokens"]` según `contar_tokens` (la cuenta exacta de hoy).
- `version.texto[inicio:fin] == fragmento.texto` se sigue cumpliendo.
- Mismos vectores: mismo modelo, prefijos y `normalize_embeddings`.
- Nada de llamadas bloqueantes en `async`; nombres en castellano sin tildes; textos al usuario en español de España (y su par en `en.ts`).
- No añadir dependencias. No tocar los ficheros con cambios sin commitear del usuario. Sin commits salvo permiso explícito.

## Review Focus

- Texto sin encabezados y muy largo (PDF de 400 páginas): pocos trozos por encima del máximo tras la comprobación exacta y ninguno por encima al final.
- Texto con emojis, tildes y saltos raros: las posiciones de tokens no desfasan el contador (`return_offsets_mapping` cuenta en caracteres de Python).
- `MAGISTER_EMBEDDINGS=falso` (las pruebas): el contador usa la misma regex que `contar_tokens`.
- Versión sin avance en memoria (API reiniciada, o la indexó `magister indexar`): la web dice «leyéndolo…» como hoy.
- Fallo al indexar: el avance se quita y la versión queda en cuarentena; el chip no se queda en «340 de 1.035».

---

### Task 1: Contador de tokens único en `trocear`

**Files:**
- Modify: `servidor/src/magister/fuentes/embeber.py` (añadir `inicios_tokens`)
- Modify: `servidor/src/magister/fuentes/trocear.py`
- Test: `servidor/tests/test_trocear_contador.py`

**Interfaces:**
- Produces: `inicios_tokens(texto: str, modelo: str | None = None) -> list[int]` en `embeber.py` (posición en caracteres del inicio de cada token; con `falso`, los `m.start()` de la regex de `contar_tokens`).
- Produces: `class Contador` en `trocear.py` con `__init__(texto, modelo)` y `tokens(a: int, b: int) -> int` (= número de inicios en `[a, b)`, con `bisect`).

- [ ] Test `test_contador_aproxima_a_la_cuenta_exacta`: en un texto de prueba de unos 5.000 caracteres, para 200 tramos al azar, `abs(c.tokens(a, b) - contar_tokens(texto[a:b])) <= 2`.
- [ ] Test `test_libro_sin_encabezados_ningun_trozo_pasa_del_maximo`: un texto de unas 2.000 líneas sin `#`, `params={"tokens": 60, "solape": 10}`, tipo `pdf` → todos `contar_tokens(t.texto) <= 60` y `texto[t.inicio:t.fin] == t.texto`.
- [ ] Test `test_trocear_largo_cuenta_pocas_veces`: el mismo texto, con `contar_tokens` envuelto en un contador de llamadas → llamadas ≤ número de trozos + 5 (la comprobación exacta por trozo y poco más).
- [ ] Ejecutar: `uv run pytest tests/test_trocear_contador.py -q` → FALLA.
- [ ] Implementar: `trocear` crea un `Contador(texto, modelo)` y lo pasa a `_partir`, `_con_solape`, `_juntar_cortas` y `_trocear_rangos`, que llaman `cont.tokens(a, b)` en vez de `contar_tokens(texto[a:b], modelo)`. La comprobación inicial de vault (`contar_tokens(texto) <= maximo`) usa también el contador. Al final de `_trocear_rangos`, cada tramo `(a, b)` se cuenta con `contar_tokens`; si pasa de `maximo`, se vuelve a partir con `_partir` usando un `ContadorExacto` (misma interfaz, tokeniza el tramo) y sin solape, hasta que cumple.
- [ ] Ejecutar: `uv run pytest tests/test_trocear_contador.py tests/test_trocear_secciones.py tests/test_fuentes.py -q` → PASA.
- [ ] Medir con el script `medir_indexado.py` sobre la versión 28: objetivo trocear < 10 s.

### Task 2: `embeber` por tandas con avance

**Files:**
- Modify: `servidor/src/magister/fuentes/embeber.py`
- Test: `servidor/tests/test_embeber_tandas.py`

**Interfaces:**
- Produces: `embeber(textos, tipo, params=None, al_avanzar: Callable[[int, int], None] | None = None, tanda: int = 64)`; llama `al_avanzar(hechos, total)` tras cada tanda.

- [ ] Test `test_por_tandas_mismos_vectores_y_avisa`: con `falso`, 150 textos, `tanda=64` → mismos vectores que sin callback; avisos `[(64,150),(128,150),(150,150)]`.
- [ ] Implementar y pasar la prueba.

### Task 3: Registro de avance y la ruta

**Files:**
- Create: `servidor/src/magister/fuentes/progreso.py`
- Modify: `servidor/src/magister/fuentes/ingesta.py` (`procesar_recibida`, `indexar_version`, `procesar_pendientes`)
- Modify: `servidor/src/magister/api/rutas_fuentes.py` (`ver_version`)
- Test: `servidor/tests/test_progreso_ingesta.py`

**Interfaces:**
- Produces: `marcar(vid: int, etapa: str, hechos: int | None = None, total: int | None = None) -> None`, `leer(vid: int) -> dict | None` (`{"etapa", "hechos", "total", "segundos"}`; `segundos` = desde que empezó la etapa), `quitar(vid: int) -> None`. Etapas: `"cola"`, `"texto"`, `"troceando"`, `"vectores"`.
- `GET /api/versiones/{vid}` añade `"progreso": leer(vid)` (puede ser `null`).

- [ ] Test `test_registro_etapas`: `marcar(1,"vectores",64,150)` → `leer(1)` tiene etapa, hechos y total; `quitar(1)` → `None`.
- [ ] Test `test_indexar_deja_sin_avance_al_terminar`: subir un fichero de prueba y procesar pendientes (como `test_fuentes.py`) → al quedar lista, `leer(vid) is None`; durante la indexación, el callback ha marcado `"vectores"` (se comprueba con un `monkeypatch` de `progreso.marcar` que apunta las etapas: incluye `"troceando"` y `"vectores"`).
- [ ] Test `test_ruta_version_devuelve_progreso`: con `marcar(vid, "troceando")`, `GET /api/versiones/{vid}` → `progreso.etapa == "troceando"`.
- [ ] Implementar: `procesar_pendientes` marca `"cola"` en todas las recibidas y pendientes al empezar la pasada; `procesar_recibida` marca `"texto"`; `indexar_version` marca `"troceando"` y luego `"vectores"` con `al_avanzar`; `quitar` al quedar lista y en cuarentena (también en el `except`).
- [ ] `uv run pytest -q` entero → PASA.

### Task 4: El chip de la caja

**Files:**
- Modify: `web/src/componentes/adjuntosPuro.ts` (`textoDeAvance`)
- Modify: `web/src/componentes/usarAdjuntos.ts` (guardar `progreso` en el adjunto)
- Modify: `web/src/componentes/Hilo.tsx:420` (pintar el texto)
- Modify: `web/src/api.ts` (`VersionInfo.progreso?`)
- Modify: `web/src/i18n/es.ts`, `web/src/i18n/en.ts`
- Test: `web/pruebas/adjuntos.test.ts`

**Interfaces:**
- Produces: `interface Avance { etapa: 'cola' | 'texto' | 'troceando' | 'vectores'; hechos: number | null; total: number | null; segundos: number }` y `textoDeAvance(a: Avance | null | undefined): string | null` (null → el chip usa el texto de hoy).

- [ ] Tests: `null` → `null`; `cola` → «en cola»; `texto` → «sacando el texto…»; `troceando` → «troceando…»; `vectores` con hechos 0 → «leyendo 0 de 1.035…» sin tiempo; con `hechos 340, total 1035, segundos 60` → «leyendo 340 de 1.035 · quedan unos 2 min»; si quedan < 60 s → «· menos de un minuto».
- [ ] Implementar (resto = `segundos / hechos * (total - hechos)`, redondeado a minutos hacia arriba; números con `toLocaleString('es-ES')` vía i18n).
- [ ] `npm test` y `npm run build` en `web/` → PASAN.

### Task 5: Prueba de verdad

- [ ] Reconstruir la web, arrancar Magister y adjuntar un PDF largo: el chip pasa por las etapas y cuenta trozos.
- [ ] Repetir la medición de la versión 28 y anotar los tiempos.
