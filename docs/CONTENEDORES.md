# Contenedores — operación de grokV2

> **Estado verificado:** 2026-12-19. **Corte ejecutado:** 2026-12-17 16:07 UTC.
> **Fuente de verdad de la configuración:** `/home/ubuntu/stacks/grokv2/compose.yaml`.
> **Repo:** `/home/ubuntu/repos/grokV2` (rama `master`).
>
> Este documento describe el entorno de producción en Docker y cómo trabajarlo.
> Para desarrollo local, consulta la sección [Desarrollo local vs contenedor](#desarrollo-local-vs-contenedor).

## 1. Estado actual

- Producción corre en Docker en el stack `/home/ubuntu/stacks/grokv2/` (servicio `bot`, contenedor `grokv2-bot`).
- Al corte del 2026-12-17 16:07 UTC, el contenedor estaba **running** y **healthy**.
- El servicio systemd del host `grok-bot.service` quedó **`inactive`** y **`disabled`**.
- No se migraron datos: `data/` y `tmp/` son bind mounts en las mismas rutas absolutas del host.
- Backup previo al corte: `/home/ubuntu/backups/pre-ajuste-2026-12-17/grokv2/`.
- Este repositorio **no está vinculado a Railway**.
- **Regla crítica:** nunca ejecutes a la vez el contenedor y el servicio systemd/host. Eso provoca doble polling (`409` de Telegram) y doble sesión de Colab (`429`). No reactives `grok-bot.service` salvo el rollback de emergencia documentado en la sección [Rollback de emergencia a systemd](#rollback-de-emergencia-a-systemd-solo-con-aprobación) y con aprobación explícita.

Comprobación de solo lectura:

```bash
/home/ubuntu/stacks/scripts/stackctl ps grokv2
/home/ubuntu/stacks/scripts/stackctl health grokv2
```

## 2. Servicio, imagen y límites

| Campo | Valor |
| --- | --- |
| Proyecto Compose | `grokv2` (`/home/ubuntu/stacks/grokv2/compose.yaml`) |
| Servicio | `bot` |
| Contenedor | `grokv2-bot` |
| Imagen | `grokv2-bot:${IMAGE_TAG:-local}` |
| Base | `ubuntu:26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd` |
| Runtime | Python 3.14.4 del sistema (Ubuntu 26.04) + `openssh-client` |
| Usuario | `ubuntu` (uid/gid 1000) |
| Venv | `/opt/venv` con instalación editable `.[dev]` |
| Entrypoint | `/usr/local/bin/grokv2-entrypoint.sh` (montado desde `./entrypoint.sh`) |
| Comando | `/opt/venv/bin/grokbot` |
| Reinicio | `unless-stopped` |
| `init` | `true` |
| Seguridad | `no-new-privileges:true` |
| Límites | `mem_limit: 384m`, `memswap_limit: 384m`, `cpus: 0.5`, `pids_limit: 256` |
| Logs | `json-file`, `max-size: 10m`, `max-file: 3` |
| Puertos publicados | Ninguno (el bot usa polling; no abre HTTP ni webhook) |

### Healthcheck y verificación funcional

El healthcheck del contenedor comprueba que el proceso `grokbot` siga vivo en `/proc/*/cmdline`:

- `interval: 30s`, `timeout: 5s`, `retries: 3`, `start_period: 30s`.
- **No verifica Telegram**: un contenedor puede estar `healthy` aunque no pueda autenticarse o responder en Telegram.

La verificación funcional real es:

1. En los logs debe aparecer `grokbot listo ... Modo: polling` y no deben verse errores de `Settings` ni conflictos `409`.
2. Una interacción real en Telegram (`/start`, `/config` o una generación) debe responder una sola vez.
3. Confirmar que `data/sessions.json` cambia con esa interacción y que no queda un segundo poller en el host.

## 3. Red y túnel a Colab

El contenedor usa `network_mode: host` para reutilizar el túnel SSH `colab-comfy` que escucha en `127.0.0.1:8188` del host (modo directo).

- En modo `bridge`, el bot no veía el túnel del host e intentaba abrir otro `colab ssh`, chocando con HTTP `429`.
- **No cambies a `bridge` sin resolver antes el acceso al túnel** y sin validar el cambio con aprobación.
- Sigue sin haber puertos publicados; el tráfico de Telegram y proveedores es saliente y el bot no expone un servidor público.
- El alias `colab-comfy` y su `ProxyCommand` viven en `/home/ubuntu/.ssh/config` y `/home/ubuntu/comfy-colab/`; el contenedor replica esas rutas absolutas.

## 4. Montajes y por qué

El contenedor replica las mismas rutas absolutas del host porque el código, el alias SSH y el proxy esperan esas ubicaciones.

| Host | Contenedor | Modo | Motivo |
| --- | --- | --- | --- |
| `/home/ubuntu/repos/grokV2/data` | misma ruta | `rw` | Estado del bot (`sessions.json`, listas, referencias, paquetes y fuentes). Al ser la misma ruta, no requirió migración de datos. |
| `/home/ubuntu/repos/grokV2/tmp` | misma ruta | `rw` | Salida temporal de ComfyUI y archivos de trabajo (`tmp/comfyui`). |
| `/home/ubuntu/.ssh` | misma ruta | `ro` | Configuración SSH (alias `colab-comfy`) y llaves de identidad. El contenedor no necesita escribir ahí. |
| `/home/ubuntu/comfy-colab/colab_ssh_proxy.sh` | misma ruta | `ro` | `ProxyCommand` que usa el alias SSH de Colab. |
| `/home/ubuntu/comfy-colab/refresh_runtime_token.py` | misma ruta | `ro` | Helper de renovación del runtime token de Colab. |
| `/home/ubuntu/.config/colab-cli` | misma ruta | `rw` | Estado de `colab-cli`: sesiones, locks, logs/historial y tokens OAuth. |
| `/home/ubuntu/.local/share/python_keyring` | misma ruta | `rw` | Keyring de archivo usado por `colab-cli`. |
| `/home/ubuntu/.local/share/uv/tools/google-colab-cli` | misma ruta | `ro` | Herramienta `colab` instalada en el host; la imagen usa Python 3.14.4 para coincidir con sus extensiones compiladas. |
| `/home/ubuntu/stacks/grokv2/entrypoint.sh` | `/usr/local/bin/grokv2-entrypoint.sh` | `ro` | Exporta secretos desde `/run/secrets` antes de ejecutar el comando. |

La imagen además crea:

- `/home/ubuntu/.local/bin/colab` como symlink a `/home/ubuntu/.local/share/uv/tools/google-colab-cli/bin/colab`.
- `/home/ubuntu/comfy-colab/sessions.json` como symlink a `/home/ubuntu/.config/colab-cli/sessions.json`.
- `/home/ubuntu/comfy-colab/sessions.json.lock` local del contenedor.

No leas `data/` ni `tmp/` por tu cuenta: contienen datos privados del usuario (regla dura 2 de `AGENTS.md`). Solo se accede si el usuario lo solicita explícitamente.

## 5. Secretos y configuración

- Los secretos de producción viven en `/home/ubuntu/stacks/grokv2/secrets/` (directorio `700`, archivos `600`) y se montan como Docker Compose secrets en `/run/secrets`:
  - `telegram_bot_token`
  - `replicate_api_token`
  - `xai_api_key`
  - `kie_api_key`
- `entrypoint.sh` los exporta como variables de entorno (`TELEGRAM_BOT_TOKEN`, `REPLICATE_API_TOKEN`, `XAI_API_KEY` obligatorias; `KIE_API_KEY` opcional) y hace `exec`. Los secretos nunca se imprimen ni se pasan por la línea de comandos.
- `.env` (del stack) y `app.env` contienen solo configuración no sensible; `app.env` incluye `GROK_DATA_DIR` y configuración de proveedores/ComfyUI. **No leas, imprimas ni cites el contenido de `.env`, `app.env` ni `secrets/`**.
- Nota: el puente de alertas de Komodo en el host lee credenciales de `/home/ubuntu/repos/grokV2/.env` para `telegram_aviso.py`. No borres ni muevas ese archivo: el stack de producción usa sus propios `secrets/`, pero el puente de alertas sigue dependiendo de él.

## 6. Operación

Usa el wrapper `/home/ubuntu/stacks/scripts/stackctl` (ya re-ejecuta con `sg docker` cuando hace falta). Si trabajas directo con Docker Compose en una sesión sin el grupo `docker`, usa `sg docker -c '...'`.

### Lectura (segura)

```bash
/home/ubuntu/stacks/scripts/stackctl list
/home/ubuntu/stacks/scripts/stackctl ps grokv2
/home/ubuntu/stacks/scripts/stackctl health grokv2
/home/ubuntu/stacks/scripts/stackctl logs grokv2 bot
```

Revisa en los logs:

- `grokbot listo ... Modo: polling`
- ausencia de `409` / `TelegramConflictError` y de errores de `Settings`
- ausencia de intentos repetidos de abrir otro túnel de Colab (`429`)

También puedes comprobar que no quede un proceso del bot del host:

```bash
ps -ef | grep -E 'grokV2/.venv/bin/grokbot' | grep -v grep || true
```

### Mutaciones (requieren aprobación explícita)

Reiniciar, levantar, detener, reconstruir o desplegar producción es una operación mutante y necesita aprobación explícita del usuario:

```bash
# Reiniciar el contenedor (misma imagen; no recarga código nuevo)
/home/ubuntu/stacks/scripts/stackctl restart grokv2 bot --yes
```

- `stackctl` pide confirmación interactiva o exige `--yes` cuando no hay TTY.
- Está prohibido ejecutar `docker compose down`, `docker compose down -v`, `docker volume rm`, `docker rm -f` o `prune`. Para detener usa `stackctl stop grokv2 bot --yes` (o `docker compose stop bot`), nunca `down`.
- No uses `docker exec` arbitrario ni toques producción sin inspeccionar primero.
- `stackctl restart` reinicia el contenedor con la imagen actual; **los cambios de código no entran solos** porque el código vive en la imagen (solo `data/` y `tmp/` son bind mounts). Para aplicar código nuevo usa `deploy.sh grokv2` con aprobación.

## 7. Despliegue, autodeploy y rollback

### Despliegue manual versionado

```bash
/home/ubuntu/stacks/scripts/deploy.sh grokv2 [--tag <version>] [--skip-build] [--dry-run]
```

Requiere aprobación explícita antes de ejecutarlo contra producción. `--dry-run` solo muestra el plan y no modifica nada.

Flujo de `deploy.sh grokv2`:

1. Comprueba la salud previa del stack.
2. No tiene PostgreSQL, así que **omite el backup previo** de base de datos (`stack sin PostgreSQL; respaldo omitido`).
3. Construye la imagen con el tag indicado o, por defecto, `YYYYMMDD-<shortsha>` (fecha UTC + `git rev-parse --short HEAD`).
4. Levanta con `IMAGE_TAG=<tag> docker compose up -d` (nunca `down` ni `down -v`).
5. Espera el estado `healthy` del contenedor con la imagen del tag esperado (timeout por defecto `180` s).
6. Corre el smoke de `grokv2`: verifica que `grokv2-bot` esté `running`, `healthy` y con `RestartCount == 0`. **Ojo:** el smoke de `deploy.sh` para `grokv2` no revisa automáticamente logs críticos; esa verificación queda manual en logs y Telegram.
7. Guarda el tag sano en `/home/ubuntu/stacks/grokv2/.last_successful_tag` (`600`), actualiza `grokv2-bot:local` al tag sano y aplica retención de etiquetas antiguas (conserva las últimas 3 etiquetas versionadas más `:local`, `:latest` y la anterior; nunca hace `docker image prune -a`).

Si falla build, `up`, health o smoke, `deploy.sh` intenta rollback automático a la etiqueta anterior usando `IMAGE_TAG=<tag_anterior> docker compose up -d`, vuelve a verificar salud/smoke y reporta el resultado. Los logs del despliegue sin secretos quedan en `/home/ubuntu/backups/deploy/deploy-grokv2-*.log`.

### Auto-deploy en `push`

Un `push` a la rama `master` dispara:

1. Webhook de GitHub hacia el panel Komodo (`admon.srtak.ink`).
2. Action `autodeploy` de Komodo, que ejecuta `/home/ubuntu/stacks/scripts/autodeploy.sh grokv2 <sha>`.
3. `autodeploy.sh` toma un candado global con `flock`, verifica la rama y que no haya cambios locales sin commit en archivos versionados. Si los hay (`ALLOW_DIRTY` vacío), **aborta sin tocar producción y avisa por Telegram**.
4. Hace `git fetch` + `git merge --ff-only` (nunca `reset --hard` ni `force`) y omite el build duplicado si el `HEAD` ya fue desplegado por la misma corrida.
5. Ejecuta `/home/ubuntu/stacks/scripts/deploy.sh grokv2` y envía el resultado por Telegram.

Por eso, **cualquier `push` a `master` despliega en producción** (y el webhook es la vía normal de despliegue). Los cambios entran por PR a `dev` y llegan a `master` con el PR de release `dev` → `master` (ver `/home/ubuntu/stacks/FLUJO_RAMAS.md`); deja el repo limpio antes de empujar. Para pausar el auto-deploy de `grokv2`, se edita `ENABLED_STACKS` en `/home/ubuntu/stacks/scripts/autodeploy.conf`.

### Rollback de versión

El rollback automático de `deploy.sh` cubre fallos de build, `up`, health o smoke y restaura la etiqueta anterior guardada en `.last_successful_tag`. Si el stack no tiene etiqueta previa, `deploy.sh` intenta usar `grokv2-bot:local` como versión anterior. Este rollback es de imagen; no borra `data/` ni `tmp/`.

## 8. Validaciones

```bash
/home/ubuntu/stacks/scripts/check-all.sh
```

Para `grokv2`, `check-all.sh` ejecuta:

- `docker compose config -q` (sintaxis y resolución del compose).
- Verificación de permisos de `secrets/` (directorio `700`, archivos `600`).
- `pytest` en un contenedor efímero aislado (`--rm --network none --user ubuntu`) con la imagen `grokv2-bot:local`. Al corte del 2026-12-17 eran **979 tests**.

`check-all.sh` no toca contenedores en ejecución, no lee `.env` ni `secrets/` y no usa `docker compose down`. Revisa el resultado real `PASS`/`FAIL`/`SKIP`; no ocultes fallos. Si cambiaste código, reconstruye o despliega la imagen antes de confiar en la validación de la imagen `:local`.

## 9. Regla de no doble poller / systemd deshabilitado

- **Nunca** ejecutes a la vez el contenedor `grokv2-bot` y el servicio systemd `grok-bot.service` (ni un `grokbot` local con el token de producción).
- Motivos:
  - Telegram: dos pollers con el mismo token producen conflictos `409` y respuestas duplicadas o intermitentes.
  - Colab: comparten `/home/ubuntu/.config/colab-cli` y el keyring; dos sesiones pueden chocar con `429` o corromper el estado del túnel.
- `grok-bot.service` está `inactive`/`disabled`. **No lo reactives** salvo el procedimiento de emergencia siguiente, con aprobación explícita.
- Antes de cualquier arranque, confirma con `stackctl ps grokv2` y, si sospechas de un proceso del host, revisa `ps -ef` como se indicó en la sección de operación.

## 10. Rollback de emergencia a systemd (solo con aprobación)

Este procedimiento es solo para una emergencia en la que el contenedor falle de forma sostenida y se decida volver temporalmente al servicio systemd del host. **Requiere aprobación explícita del usuario** y no debe ejecutarse si el contenedor sigue corriendo.

1. **Aprobar y pausar auto-deploy si el rollback durará.** Si el rollback va a extenderse, pausa `grokv2` en `ENABLED_STACKS` de `/home/ubuntu/stacks/scripts/autodeploy.conf` para evitar que un `push` reconstruya e inicie el contenedor mientras el host corre.
2. **Detener el contenedor sin borrar nada:**

   ```bash
   /home/ubuntu/stacks/scripts/stackctl stop grokv2 bot --yes
   # Alternativa equivalente sin down:
   sg docker -c 'cd /home/ubuntu/stacks/grokv2 && docker compose stop bot'
   ```

   Verifica que quedó detenido con `stackctl ps grokv2` o `docker compose ps`. No uses `down`, `down -v` ni borres volúmenes.

3. **Reactivar el servicio systemd del host** (esta es la única excepción documentada a la regla de no reactivarlo):

   ```bash
   systemctl --user enable --now grok-bot.service
   # Si no estaba deshabilitado, basta con:
   # systemctl --user start grok-bot.service
   ```

4. **Verificar el host:**

   ```bash
   systemctl --user is-active grok-bot.service
   journalctl --user -u grok-bot.service -n 80 --no-pager
   /home/ubuntu/stacks/scripts/stackctl ps grokv2
   ```

   Confirma en el journal el arranque en polling, que no haya `409`/`429` y que el contenedor esté detenido (sin dos pollers).

5. **Datos:** `data/` y `tmp/` son bind mounts en las mismas rutas absolutas del host, así que no hay copia ni migración pendiente. El backup `/home/ubuntu/backups/pre-ajuste-2026-12-17/grokv2/` solo es necesario si algo se corrompe durante la maniobra.

6. **Volver al contenedor después:** detén el servicio systemd (`systemctl --user stop grok-bot.service` y `systemctl --user disable grok-bot.service`), verifica que no quede proceso `grokbot` del host y levanta el contenedor con `stackctl up grokv2 bot --yes` o `deploy.sh grokv2` (con aprobación). Nunca dejes ambos activos.

## 11. Desarrollo local vs contenedor

| Contexto | Uso | Notas |
| --- | --- | --- |
| Desarrollo local | Editar código, correr tests offline y probar cambios sin tocar producción. | Usa `.venv` y tu `.env` local de desarrollo. No uses el token de producción ni corras el bot local mientras el contenedor esté activo. |
| Contenedor de producción | Ejecutar el bot real (`grokv2-bot`) con secretos y mounts del stack. | El código y dependencias viven en la imagen; los cambios de código requieren reconstruir/desplegar con `deploy.sh grokv2` (con aprobación), no un simple `restart`. |

Setup local para desarrollo:

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env     # completar credenciales SOLO para desarrollo local
.venv/bin/pytest tests/unit -q
```

Consideraciones:

- La suite local es offline (política 0-red/0-mock); no requiere credenciales reales ni red.
- El `data_dir` por defecto es `./data` relativo al cwd. Si pruebas en local contra el repo de producción sin cambiar `GROK_DATA_DIR`, compartirás el `data/` montado por el contenedor; usa un directorio temporal o `GROK_DATA_DIR` propio para pruebas.
- No corras `.venv/bin/grokbot` con el entorno de producción: doble polling (`409`) y posible doble sesión de Colab (`429`).
- No leas ni modifiques `data/` ni `tmp/` de producción sin solicitud explícita del usuario.

## 12. Referencias

- `/home/ubuntu/stacks/grokv2/compose.yaml` — fuente de verdad del stack, mounts, límites, red y healthcheck.
- `/home/ubuntu/stacks/grokv2/Dockerfile` y `/home/ubuntu/stacks/grokv2/entrypoint.sh` — imagen y exportación de secretos.
- `/home/ubuntu/stacks/grokv2/MIGRATION_NOTES.md` — notas de preparación/corte del stack; algunas secciones describen el estado previo al corte y pueden estar desactualizadas respecto al estado actual.
- `/home/ubuntu/stacks/AGENTS.md` — reglas operativas y de seguridad de la infraestructura.
- `/home/ubuntu/stacks/scripts/README.md` — uso de `stackctl`, `deploy.sh`, `check-all.sh` y scripts de respaldo.
- `/home/ubuntu/stacks/komodo/README.md` — autodeploy, webhook de GitHub, alertas y pausa por `ENABLED_STACKS`.
- `/home/ubuntu/repos/MIGRACION_SEGUNDA_OLA_RUNBOOK.md` — runbook del corte de la segunda ola (estado y comandos operativos).
- `/home/ubuntu/repos/grokV2/docs/comfyui/INVENTARIO_BOX_COLAB.md` — runtime actual de ComfyUI en Colab y túnel SSH.
