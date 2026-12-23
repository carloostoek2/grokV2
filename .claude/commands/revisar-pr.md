---
description: Revisión local multi-agente de un PR (por defecto la rama actual contra dev), con suite pytest y chequeos de AGENTS.md.
argument-hint: "[PR-number-or-URL] [--fix]"
---

# Revisión local de PR

Revisa en local un PR de `grokV2` sin publicar nada en GitHub. No lee `data/`,
`tmp/` ni `.env` (regla dura n.º 2).

## Entrada

`$ARGUMENTS` puede ser un número/URL de PR y/o `--fix`.

## Paso 1 — Identificar el alcance

- Sin argumento de PR: revisa la rama actual contra `dev`.
  1. Verifica que no sea `dev` ni `master` (`git branch --show-current`).
  2. `git fetch origin dev`
  3. `base=origin/dev`; rango `git diff $base...HEAD`, lista con `--name-only` y commits con `git log $base..HEAD --oneline`.
- Con número/URL de PR: obtén metadata con `gh pr view <n> --json number,title,body,baseRefName,headRefName,files,url` y el diff con `gh pr diff <n>`. Si la rama local actual no coincide con `headRefName`, revisa el diff de GitHub y menciona el mismatch; no hagas checkout sin pedirlo.
- Si no hay cambios, termina indicando que no hay nada que revisar.

## Paso 2 — Tests locales

1. Corre la suite completa (no solo el módulo tocado): `.venv/bin/pytest -q` (si no existe `.venv`, `pytest -q`).
2. Registra PASS/FAIL, número de tests y el primer error relevante si falla.
3. No uses red real ni `unittest.mock`; no modifiques tests para hacerlos pasar.

## Paso 3 — Agentes especializados en paralelo

Lanza **en un solo mensaje** (paralelo) estos agentes, pasando a cada uno el rango/diff, los archivos cambiados y el contexto del PR. Pídeles leer los archivos completos afectados, reportar solo hallazgos con confianza ≥ 80, con severidad (CRITICAL/HIGH/MEDIUM/LOW), `archivo:línea`, explicación y fix sugerido; sin escribir archivos:

1. `python-reviewer` — calidad Python, tipos, manejo de errores, rendimiento.
2. `security-reviewer` — secretos, XSS/injection, validación de input, fuga de file_id/payloads, SSRF, path traversal.
3. `pr-test-analyzer` — cobertura conductual de los cambios, tests faltantes, fakes vs mocks, política 0-red/0-mock.
4. `silent-failure-hunter` — errores tragados, fallbacks silenciosos, excepciones sin contexto.

## Paso 4 — Chequeos propios de grokV2

Audita además contra `AGENTS.md` y reporta cualquier violación:

- Capas: `domain/` solo stdlib sin I/O; `application/` sin I/O y eventos con copy user-safe; `telegram/` sin `aiohttp`/`replicate`/`subprocess`, sin JSON directo y sin `message.answer`/`edit_text` directo; providers/repos detrás de `Protocol` y providers nuevos registrados en `registry.py`.
- Handlers: orden en `handlers/__init__.py`, prefijos de callback (`cfg:*`, `var:*`, `confirm:*`, `faceswap:*`, `regen:*`, `refine:*`, `cancel_job:*`).
- FSM solo para `/config` y `/listas`; estado efímero en stores de `BotDeps` con ownership por `(chat_id, message_id)`.
- Copy de usuario en español; sin secretos/IDs/file_ids/payloads en logs ni errores; `ProviderError`/`MediaFetchError` con `user_message` seguro.
- Env vars nuevas: `Settings` + `.env.example` + `tests/conftest.py` (`SETTINGS_ENV_VARS`).
- Documentación en el mismo cambio: `docs/PRODUCT_STATUS.md` (y `docs/comfyui/AVANCE_VAST_HTTP.md` si toca ComfyUI); excepción: registrar/ajustar un flujo ComfyUI.
- `D8_COMMANDS` sigue vacío; runtime (`data/`, `tmp/`, `.env`) no commiteado.
- Commit convencional en español, atómico y sin trailer `Co-Authored-By`.

## Paso 5 — Veredicto y reporte

- Deduplica hallazgos y ordénalos por severidad.
- Veredicto: **BLOQUEAR** si hay CRITICAL o tests en rojo; **SOLICITAR CAMBIOS** si hay HIGH; **APROBAR CON NOTAS** si solo hay MEDIUM/LOW; **APROBAR** si no hay hallazgos y los tests pasan.
- Formato: resumen (1-3 líneas), tabla de validación (pytest y agentes), hallazgos por severidad con `archivo:línea`, y veredicto final.
- No publiques comentarios ni apruebes en GitHub salvo que el usuario lo pida explícitamente.

Si se pasó `--fix`: aplica solo los arreglos de CRITICAL/HIGH con cambios mínimos, vuelve a correr la suite y muestra el diff resultante; no commitees ni pushees automáticamente salvo que el usuario lo pida.
