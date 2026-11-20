# Reglas para agentes de código

Este fichero es para cualquier agente que trabaje en este repo (Codex, OpenCode, Cline, Pi, Hermes, Aider, Claude Code…). Léelo entero antes de tocar nada. Las reglas de arquitectura completas están en [`CLAUDE.md`](CLAUDE.md): léelo también, vale para todos.

## Cómo trabajar

- **Una tarea pequeña y concreta cada vez.** Si la tarea no está clara, pregunta; no «mejores» cosas por tu cuenta.
- **Trabaja en tu propia rama** (`git switch -c nombre-de-la-tarea`), nunca directamente en `main`. Si hay otro agente trabajando en el repo, usa una copia aparte con `git worktree add`.
- **Antes de empezar**, comprueba que `git status` está limpio. Si no lo está, para y avisa: hay trabajo de otra persona o de otro agente.
- **Toca solo lo necesario.** No reformatees ficheros enteros, no cambies finales de línea y no renombres cosas que no te piden.
- **No añadas dependencias** (Python ni npm) sin decirlo antes.
- **Commits:** una frase corta en español que diga qué cambia para quien usa la app, sin prefijos tipo `feat:`, con las rutas explícitas (`git add ruta/fichero`, nunca `git add -A` ni `git add .`). **Sin marcas de ninguna herramienta o IA** (nada de `Co-Authored-By` ni «Generated with»). No hagas `push`.

## Cómo comprobar que funciona

- Servidor (desde `servidor/`): `uv run pytest -q`. No llama al modelo real: usa el motor falso (`MAGISTER_MOTOR=eco`).
- Web (desde `web/`): `npm test`, `npx tsc -b` y `npm run build`.
- Si algo falla, dilo tal cual. No des por bueno un cambio con pruebas rotas.
- Las pruebas **no** pueden usar red ni lanzar `claude`. Los mocks van en los tests.

## Prohibido

- **No toques la base de datos real** (`magister`) ni sus copias. Las pruebas usan su propia base.
- **No ejecutes los arrancadores** (`arrancar.ps1`, `Magister-docker.*`, `magister.sh`, `Magister.command`), ni `docker compose --profile docker`, ni `docker system prune`.
- **No leas, imprimas ni subas secretos:** `servidor/.env`, `secretos/`, `servidor/datos_locales/`, tokens, claves. Nunca aparecen en código, commits ni mensajes.
- **No mandes a servicios externos datos del usuario** (correo, nombre, proyectos).
- **No borres ni reescribas historia de git** (`reset --hard`, `push --force`, `filter-branch`…) sin que te lo pidan expresamente.
- **No arranques el servidor en los puertos 8000 ni 8001**: son instancias en uso.

## Reglas del código (resumen; el detalle está en `CLAUDE.md`)

- Nombres de funciones, variables, tablas y columnas **en castellano sin tildes**. Mensajes al usuario en español de España (y su versión en inglés en `web/src/i18n/`, con las mismas claves en `es.ts` y `en.ts`).
- **Toda llamada a un modelo pasa por `servidor/src/magister/cerebro`.** Nadie más lanza `claude`.
- **El texto de fuera es dato no confiable:** lo que escribe el alumno y lo que viene de la web se delimita y se marca (`seguridad.entrada.marcar_externo`) antes de entrar en un prompt. Nunca da órdenes.
- Todo `open` con `encoding="utf-8"`. Nada de URLs con `localhost` en `web/src`. Los ajustes van en variables `MAGISTER_*`.
- Toda tabla nueva va en una **migración de Alembic**. Nada de `date.today()` ni `datetime.now()` dentro de funciones de dominio: el momento entra como argumento.
- Nada de llamadas bloqueantes dentro de código `async`.
- Las dependencias entre módulos (`api`, `flujo`, `cerebro`, `plan`, `datos`, `fuentes`…) están fijadas en `CLAUDE.md`. No las rompas con imports nuevos.

## Cuando acabes

Cuenta, en pocas líneas: qué has cambiado, qué ficheros, qué pruebas has pasado y con qué resultado, y qué has dejado sin hacer. Si no has podido comprobar algo, dilo.
