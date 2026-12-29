# AGENTS.md

## Flujo de ramas (obligatorio)

Doc completo: `/home/ubuntu/stacks/FLUJO_RAMAS.md`.

- `dev` es la rama de integración. Cada cambio va en su propia rama desde `dev`
  (`feat/…`, `fix/…`, `docs/…`, `chore/…`, `refactor/…`), commit convencional,
  push de ESA rama y PR contra `dev` (squash merge).
- Prohibido pushear directo a `dev` o a `master`: GitHub lo rechaza (rama
  protegida) y el hook local `pre-push` lo bloquea. No trabajes en `master`.
- `master` es producción: solo entra por PR `dev` → `master` (release, merge
  commit); ese merge dispara el auto-deploy. Hotfix: rama desde `master`, PR a
  `master`, y back-merge a `dev`.
- Antes de mergear un PR: CI verde y revisión registrada en el PR con veredicto
  (en Claude Code, `/revisar-pr`). Herramientas: `scripts/nueva-rama.sh`,
  `scripts/cerrar-pr.sh` en `/home/ubuntu/stacks/scripts/`.

## Qué es este proyecto

**grokbot (@grokV2)** — bot de Telegram que genera/edita imagen y video con varios
proveedores (xAI Grok Imagine, Replicate, Kie.ai y ComfyUI remoto vía su API nativa
REST+WS sobre túnel SSH), más batch por variables (`/variables` `/var`), panel de
listas (`/listas`), configuración por usuario (`/config`), Face Swap
(`/cambiar_source`) y edición con referencia (`/s` `/cambiar_referencia`).

Es la re-implementación *por capas* de un monstruo de 5.497 líneas (`grok/bot.py`,
repo hermano usado como referencia **read-only**). La **paridad byte a byte** con grok
fue una condición del desarrollo por capas y **ya no aplica**: el copy de usuario
puede evolucionar. `D8_COMMANDS` debe seguir vacío (ningún flujo degradado).

- Arquitectura objetivo (capas, contratos, decisiones): `docs/SPEC_REFACTOR.md`.
- Estado de producto y flujos operativos: `docs/PRODUCT_STATUS.md`.
- Entorno de producción en contenedores y operación: `docs/CONTENEDORES.md`.
- Avance del slice ComfyUI HTTP/WS: `docs/comfyui/AVANCE_VAST_HTTP.md`.
- Runtime ComfyUI actual (Colab + A100 80 GB): `docs/comfyui/INVENTARIO_BOX_COLAB.md`.
  `docs/comfyui/INVENTARIO_BOX_VAST.md` queda como receta histórica del box Vast.

## Entorno de producción en contenedores

**Desde el corte del 2026-12-17 16:07 UTC, producción corre en Docker**, no en systemd.
La fuente de verdad de la configuración es `/home/ubuntu/stacks/grokv2/compose.yaml` y
el repo del host es `/home/ubuntu/repos/grokV2` (rama `master`).

- Stack: `/home/ubuntu/stacks/grokv2/`; servicio `bot`; contenedor `grokv2-bot`; imagen
  `grokv2-bot:${IMAGE_TAG:-local}` sobre `ubuntu:26.04` fijada por digest, con Python
  3.14.4 del sistema, venv `/opt/venv` editable `.[dev]` y comando `/opt/venv/bin/grokbot`.
- Red: `network_mode: host` para reutilizar el túnel SSH `colab-comfy` en
  `127.0.0.1:8188` (modo directo). Sin puertos publicados (polling). No cambies a
  `bridge` sin resolver el acceso al túnel.
- Datos: `data/` y `tmp/` son bind mounts en las mismas rutas absolutas del host; no
  hubo migración de datos. Los secretos de producción viven en
  `/home/ubuntu/stacks/grokv2/secrets/` y se montan en `/run/secrets`; `entrypoint.sh`
  los exporta. No leas, imprimas ni cites `.env`, `app.env` ni `secrets/`.
- El servicio systemd del host `grok-bot.service` quedó **`inactive` y `disabled`**.
  **Nunca ejecutes el contenedor y el servicio systemd/host a la vez** (doble polling
  `409` en Telegram; doble sesión de Colab `429`). No reactives `grok-bot.service` salvo
  el rollback de emergencia documentado en `docs/CONTENEDORES.md`, con aprobación
  explícita.
- Operación de solo lectura con `/home/ubuntu/stacks/scripts/stackctl`:
  `stackctl ps grokv2`, `stackctl health grokv2`, `stackctl logs grokv2 bot`.
  Reiniciar (`stackctl restart grokv2 bot --yes`), detener, levantar o desplegar es una
  operación mutante y requiere aprobación explícita. Prohibido `docker compose down`,
  `down -v`, `docker volume rm`, `docker rm -f` y `prune`.
- El healthcheck solo comprueba que el proceso `grokbot` siga vivo en `/proc/*/cmdline`;
  **no verifica Telegram**. La verificación funcional es el log
  `grokbot listo ... Modo: polling` y una interacción real en Telegram.
- Despliegue versionado: `/home/ubuntu/stacks/scripts/deploy.sh grokv2 [--tag <version>] [--skip-build] [--dry-run]`
  (con aprobación; sin PostgreSQL, omite backup previo; tag por defecto
  `YYYYMMDD-<shortsha>`; healthcheck, smoke y rollback automático a
  `.last_successful_tag`). El código vive en la imagen: un `restart` no aplica cambios
  nuevos; hay que reconstruir/desplegar.
- Auto-deploy: un `push` a `master` dispara webhook de GitHub → Komodo Action
  `autodeploy` → `autodeploy.sh grokv2` → `git fetch` + `merge --ff-only` →
  `deploy.sh grokv2`. Si hay cambios locales sin commit en archivos versionados, aborta
  sin tocar producción y avisa por Telegram. Pausa con `ENABLED_STACKS` en
  `/home/ubuntu/stacks/scripts/autodeploy.conf`. Ramas: se trabaja sobre `dev`;
  cada cambio sale en una rama propia desde `dev` y termina en commit + PR contra
  `dev` (no se pushea directo a `dev` ni a `master`). `master` solo recibe merges
  de `dev` (que disparan el auto-deploy); deja el repo limpio antes de empujar.
  Flujo completo en `/home/ubuntu/stacks/FLUJO_RAMAS.md`.
- Validaciones: `/home/ubuntu/stacks/scripts/check-all.sh` (compose config, permisos de
  secretos y `pytest` en contenedor efímero aislado con `grokv2-bot:local`; 979 tests al
  corte). Reglas completas en `/home/ubuntu/stacks/AGENTS.md` y detalle en
  `docs/CONTENEDORES.md`.

## Cómo correrlo (desarrollo local vs contenedor)

### Desarrollo local

Estos pasos son para desarrollo y pruebas **locales**, no para producción. No ejecutes
el bot local con credenciales de producción ni mientras el contenedor `grokv2-bot` esté
corriendo (doble polling / doble sesión de Colab).

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env     # y completar credenciales de desarrollo
grokbot                   # console script → polling; sin webhook
```

- Requiere Python ≥ 3.11.
- Env **obligatorias**: `TELEGRAM_BOT_TOKEN`, `REPLICATE_API_TOKEN`, `XAI_API_KEY`.
  Opcionales: `KIE_API_KEY` (vacío = provider no disponible), `COMFYUI_HOST`/`COMFYUI_*`
  (SSH del box; vacío = deshabilitado), `ALLOWED_TELEGRAM_IDS`/`VARIABLES_ADMIN_IDS`
  (CSV de IDs), `GROK_DATA_DIR`.
- `data/` (runtime JSON) y `tmp/` están en `.gitignore`; el `data_dir` default es
  `./data` relativo al cwd → correr desde la raíz del repo o setear `GROK_DATA_DIR`
  absoluto en deploy. En producción el contenedor monta `data/` y `tmp/` en las mismas
  rutas y el stack define `GROK_DATA_DIR`; usa un `GROK_DATA_DIR` temporal para pruebas
  locales que no quieran compartir datos con producción.
- Boot: `load_dotenv` → `Settings` fail-fast (pydantic) → `build_deps` (lanza
  `ValueError` si el token está vacío) → `assemble_dispatcher` → `start_polling`.
- Tests: `.venv/bin/pytest` (suite completa; **979 passed** al corte del 2026-12-17 en
  contenedor aislado).

### Contenedor (producción)

No levantado desde el repo local: lo administra `/home/ubuntu/stacks/grokv2/` con
`stackctl`, `deploy.sh` y el auto-deploy de Komodo. Consulta
[`docs/CONTENEDORES.md`](docs/CONTENEDORES.md) para operación, mounts, secretos,
verificación funcional, despliegue y rollback de emergencia a systemd.

## Estructura del repo

```
src/grokbot/
├── main.py                  # Composition root; 0 side-effects al importar; console script
├── settings.py              # Settings (pydantic-settings) + get_settings() LRU-cached
├── domain/                  # Entidades puras (dataclasses frozen, stdlib, sin I/O)
│   ├── catalog.py           #   MODELS + variantes Grok Imagine (catálogo estático)
│   ├── user_config.py       #   UserConfig/VideoConfig/ComfyUIConfig + COMFYUI_FLOWS
│   └── generation.py job.py variables.py
├── application/             # Use cases; emiten AsyncIterator de eventos frozen (events.py); sin I/O
├── providers/               # Integraciones externas
│   ├── base.py              #   Protocols (ImageProvider/VideoProvider/…) + errores tipados
│   ├── registry.py          #   Resuelve provider activo desde UserConfig + MediaType
│   ├── xai_provider.py replicate_provider.py kie_provider.py
│   └── comfyui/             #   transport (SSH tunnel) + client (REST+WS) + provider
│       └── workflows/       #   resolver.py + templates/<id>.json (flujos API-format)
├── repositories/            # Protocols (base.py) + impls JSON/binarias; write_json_atomic
├── telegram/                # SOLO presentación
│   ├── handlers/            #   un módulo por comando/flujo; cada uno expone register_*(dp, deps)
│   ├── deps.py              #   BotDeps + stores efímeros (PendingPrompts, …)
│   ├── ports.py             #   Seams TelegramGateway / MediaDownloader (Protocols)
│   ├── adapters/aiogram_gateway.py
│   ├── chat_ui.py keyboards.py formatters.py sender.py stream_presenter.py
│   ├── menu/                #   Framework de menús: Menu/Screen/View/Outcome, KeyboardBuilder,
│   │                        #   MenuSessions, botones prefabricados + ActionRouter
│   ├── fsm_states.py        #   ConfigStates / VarStates (legado; se retira al migrar al framework)
│   └── middlewares.py       #   PrivateChatOnly + Allowlist
└── shared/                  # Helpers stdlib-only (logging, errores user-safe del entrypoint)

scripts/
└── provision_vast_box.sh    # (re)construye el lado ComfyUI del box Vast; idempotente.
                             # Corre desde el repo y maneja el box por SSH. Ver
                             # docs/comfyui/INVENTARIO_BOX_VAST.md §9 (qué automatiza y qué no).
```

## Patrones que hay que seguir

**Layering estricto** (la regla dura del proyecto):

- `domain/`: entidades puras; solo stdlib; nunca importa otras capas ni hace I/O.
- `application/`: use cases que reciben repos/providers por **constructor**; corren la
  lógica y emiten eventos frozen (ver `events.py`) con `reason`/copy siempre
  **user-safe** (sin HTML/emoji/payloads — eso lo decide la capa telegram).
- `providers/` y `repositories/`: detrás de `Protocol` (`runtime_checkable`) declarados
  en `base.py`. Un provider NUEVO = clase que implementa el Protocol + registro en
  `registry.py` (el registry es la única puerta; la app no conoce providers concretos).
- `telegram/`: **nunca** importa `aiohttp`/`replicate`/`subprocess` ni toca JSON directo;
  **nunca** llama `message.answer`/`edit_text` directo. Todo outbound sale por los seams
  inyectados `TelegramGateway`/`MediaDownloader` (vía `ChatUI`/`ResultSender`). Un handler
  solo: parsea input Telegram → arma request de domain → llama use case → traduce eventos
  a UI.

**Registrar un handler nuevo**: módulo en `telegram/handlers/` con `register_*(dp, deps)`;
añadirlo a `register_all` en `handlers/__init__.py` **respetando el orden** — los comandos
de panel/estado primero (para que no los capture el texto genérico), los flujos de
texto/foto/video después, y los callbacks transaccionales al final. Registros típicos:
`dp.message.register(partial(cb, deps=deps), Command(...) | StateFilter(...) | F.text | is_plain_prompt)`.

**Callback data con prefijos de namespace** para no colisionar: `cfg:*`, `var:*`,
`confirm:yes/no`, `faceswap:confirm:*`, `regen:*`, `refine:*`, `cancel_job:*`.

**Menús con el framework `telegram/menu/`** (contrato en `SPEC_REFACTOR.md` §5.8). Todo
panel navegable nuevo, o que se toque a fondo, se declara como `Menu(ns, ...)`:
`@menu.screen(id, parent=...)` → `View`, `@menu.action(screen, name, arg=...)` →
`Outcome`, `menu.picker(...)` para selecciones simples, `@menu.on_text(screen)` para
entrada de texto y `menu.register(dp, deps)` (antes que los handlers de texto genérico).
La jerarquía se expresa con `submenu`/`tabs`/`section`/`paginate`/`visible=`, no apilando
botones; breadcrumb y Volver/Cerrar los pone el router. Los botones de mensajes que no
son panel salen de `menu.buttons` (confirmar, cancelar job, regenerar, `pipe:*`,
refine) y sus callbacks se despachan con `ActionRouter`. Textos de navegación en
`menu/labels.py`. No se arman `callback_data` a mano ni se registran lambdas `startswith`
nuevas.

**Estado efímero en stores de `BotDeps`, no en el FSM.** Los paneles guardan su estado
en `MenuSessions` (`(usuario, menú) → mensaje, pantalla, params, entrada pendiente`).
El FSM de aiogram (`ConfigStates`/`VarStates`, con `MemoryStorage`) es **legado**: solo
sigue en `/config` y `/listas` hasta que se migren al framework, y no se le agregan
estados nuevos. Las confirmaciones y demás estado efímero viven en stores de `BotDeps`
(`PendingPrompts`, `FaceswapPending`, `LongPromptStore`, `AlbumStore`,
`integrate_ref_pending`, `MenuSessions`), atados a su `(chat_id, message_id)` y dueño,
con esa semántica de ownership: un click de otro usuario no consume el pendiente ajeno.

**Jobs**: `JobManager` registra activos y cancela **cooperativamente** vía
`asyncio.Event` (sin tope de concurrencia — R9, decisión de producto); su `refine_hook`
se wirea a `ResolveRefineUseCase.cancel_for_job`.

**ComfyUI por flujos** (fuera el catálogo legacy modelo/LoRA/refine). Agregar un flujo =
dejar `templates/<id>.json` con grafo API-format (modelo/LoRA **horneados**) + `_meta`
(`id/name/media_type/positive_node/positive_input/negative_node/seed_nodes/save_nodes/
supports_source/timeout`) y registrar el id en `domain/user_config.COMFYUI_FLOWS`. El
resolver (`workflows/resolver.py`) separa `_meta`, nunca encola `_meta` a ComfyUI. El
refine 2-stage está **dormido**: no revivirlo sin sacarlo antes de ese estado. Módulo
**dinámico**: registrar/ajustar un flujo no exige doc ni tests propios (exención en la
Regla dura 1); el dueño mantiene los tests de cardinalidad de flujos si decide tocarlos.

**Idiomas**: el copy de usuario (formatters, keyboards, mensajes/errores user-safe) es
**siempre en español**; los docstrings/comentarios y nombres de código son **en inglés**;
los documentos de estado/avance, en español. El repo tiene docstrings históricos en español
en `telegram/`/`application/`: no se migran en masa; la regla se aplica al código nuevo.

## Límites — qué no hacer sin pensarlo dos veces

- **El copy de usuario puede evolucionar** — la paridad byte a byte con grok era una
  condición del desarrollo y se retiró. Los tests siguen fijando strings para detectar
  cambios accidentales, no como contrato externo. Si un flujo va a degradar, se registra
  en `PRODUCT_STATUS.md §2`; hoy `D8_COMMANDS == ()` y debe seguir vacío.
- **Nunca filtrar secretos/IDs/file_ids/payloads** en logs ni en errores: los mensajes
  user-safe listan solo nombres de campo o `type(exception).__name__` (C3/R6/R8). Un
  `ProviderError`/`MediaFetchError` lleva `user_message` seguro; el `file_id` nunca se expone.
- **La jerarquía de errores vive en su capa**: `ProviderError*` en `providers/base.py`;
  `MediaFetchError` en `telegram/ports.py`; `DownloadError` en `telegram/downloader.py`.
  No se crea jerarquía nueva en `shared/errors.py` (solo helpers user-safe del entrypoint).
- **Persistencia solo vía repositories**; las escrituras JSON usan `write_json_atomic`.
  No escribir `data/*.json` a mano ni commitear runtime (`data/`, `tmp/`, `.env`
  ignorados). La **lectura** de runtime está regulada por la regla dura n.º 2.
- **No se agrega estado al FSM** (es legado): paneles → `MenuSessions`; confirmaciones/long-prompt/álbumes van a los
  stores de `BotDeps`.
- Al añadir una env var nueva: `Settings` + `.env.example` + `tests/conftest.py`
  (`SETTINGS_ENV_VARS`) en el mismo cambio.
- **No se prueba con red ni con `unittest.mock`** (política 0-red/0-mock): se usan los
  fakes (`FakeTelegramGateway`, `FakeMediaDownloader`, `make_deps` en
  `tests/unit/telegram/conftest.py`) y `aioresponses` para HTTP.

## Reglas duras

1. **Documentar el cambio** — todo cambio de comportamiento visible (comando, flujo,
   proveedor, copy de usuario) actualiza `docs/PRODUCT_STATUS.md` — y
   `docs/comfyui/AVANCE_VAST_HTTP.md` si toca el slice ComfyUI — **en el mismo cambio**,
   junto con sus tests.
   *Excepción — módulo de flujos ComfyUI (dinámico):* registrar/ajustar un flujo
   (`templates/<id>.json` + `COMFYUI_FLOWS`) **no** requiere actualizar docs ni escribir
   tests; el contrato vive en `resolver.py` y `AVANCE_VAST_HTTP.md` §5, y el menú del
   `/config` es la UI. El dueño mantiene los tests de cardinalidad de flujos si decide
   tocarlos.
2. **No leer datos de runtime sin que el usuario lo pida** — `data/` y `tmp/` (los
   archivos que escriben los repos: `sessions.json`, `variables_lists.json`,
   `generation_refs.json`, `variables_packages/`, `sources/`, `integrate_refs/`)
   contienen datos **privados del usuario** (config, fotos fuente, referencias). Un
   agente no los consulta por su cuenta para responder, decidir ni documentar: solo se
   accede a ellos si el usuario lo solicita explícitamente.

## Notas para el agente

- Los docstrings referencian invariantes por código (`D#`, `C#`, `R#`, `A#`, `O#`, `M#`,
  `T#`) trazados a `SPEC_REFACTOR.md` y a los pools de `.planning/`/`.grok/agent-memory`.
  No se borran al tocar ese código: son el hilo de trazabilidad.
- Se corre la **suite completa**, no solo el módulo tocado: hay convenciones que se fijan
  en tests ajenos (p. ej. `tests/e2e/telegram/test_routing.py` fija el orden de registro).
- Agregar un modelo de catálogo = entrada en `domain/catalog.MODELS` + resolución en
  `registry.resolve_image`/`resolve_video`; los labels de UI (`VIDEO_MODEL_LABELS`, etc.)
  viven en la capa telegram, no en `domain/`.
- `UserConfig` tolera claves extra en lectura (sesiones viejas) y nunca las emite en
  `to_record`.
- Commits en español, atómicos (código + tests + docs del mismo cambio) y **sin
  coautoría**: no se agrega la línea de trailer Co-Authored-By.
- Flujo de ramas: rama de cambio desde `dev` → commit → push → PR contra `dev`.
  CI corre la suite completa en `.github/workflows/tests.yml`; la revisión local
  multi-agente se lanza con `/revisar-pr` antes de mergear.
