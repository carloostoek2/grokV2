# Despliegue en vast.ai

> **Estado:** Vast es la receta de respaldo. El runtime diario del bot es Google Colab
> (ver `references/colab.md`). Las coordenadas de una instancia Vast —IP, puerto SSH, GPU,
> driver, disco— **rotan al recrearla** y viven en el `env_file` del contenedor
> (`/home/ubuntu/stacks/grokv2/app.env`), nunca en documentación.
>
> Esta guía conserva las tres vías: provisión rápida sobre una imagen de ComfyUI,
> reconstrucción completa desde el repo e **instalación desde cero** en una imagen limpia.
>
> **Desde 2026-11-11:** el despliegue Vast es por fases (medir → elegir perfil → asegurar
> la base → `agil_solo` → resto en segundo plano). `Colab no cambia`.

## 0. Orden obligatorio del despliegue (fases)

Una instancia nueva o recreada **no** se provee con `--download` de entrada. El orden es:

| Fase | Objetivo | ¿Bloquea a la siguiente? |
|---|---|---|
| **0. Reconocer** | GPU/VRAM, disco libre, velocidad real de descarga y si la base está limpia | Sí |
| **0.5. Elegir perfil** | `a100` / `l4` / `t4` según esos números | Sí |
| **0.7. Asegurar base** | ComfyUI instalado (o instalarlo desde cero si la imagen está limpia) | Sí |
| **1. Mínimo viable** | ComfyUI arriba + túnel + bot conectado + `agil_solo` generando | Sí |
| **2. Resto** | Pesos y nodos del perfil completo, en segundo plano | No |

### 0.1 Fase 0 — Medir la máquina

```bash
SSH="ssh -o BatchMode=yes -p <SSH_PORT> root@<HOST>"

# GPU, VRAM y driver
$SSH 'nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader'

# Almacenamiento: libres y tipo de montaje (/workspace puede no existir en una imagen limpia)
$SSH 'P=/workspace; [ -d "$P" ] || P=/; \
      df -B1 "$P" | tail -1 | awk "{printf \"libres: %.1f GB\n\", \$4/1e9}"; \
      findmnt -T "$P" -o TARGET,SOURCE,FSTYPE'

# ¿La imagen ya trae ComfyUI?
$SSH 'test -f /workspace/ComfyUI/main.py && test -x /venv/main/bin/python \
  && echo "imagen con ComfyUI" || echo "instalación limpia"'

# Velocidad real contra Hugging Face (de ahí salen todos los pesos del mínimo)
$SSH 'curl -L -r 0-104857600 --max-time 15 -o /dev/null -w "HF: %{speed_download} B/s\n" \
  https://huggingface.co/Comfy-Org/Krea-2/resolve/main/diffusion_models/krea2_turbo_fp8_scaled.safetensors'
```

Interpretación:

- `speed_download` viene en **bytes/s**. Dividir entre 1e6 para MB/s.
- La prueba tarda ~15 s y corta con `-r`; no descarga el archivo completo.
- Si `curl` no existe, instalarlo (`apt-get install -y curl`) y repetir la medición; no se
  elige perfil sin ese dato.
- Si `/workspace` es un montaje de red (`FSTYPE` tipo `nfs`, `fuse`, `9p`), la descarga y
  la carga de pesos serán más lentas aunque la red vaya bien: anotarlo.
- `instalación limpia` significa que hay que instalar ComfyUI en la fase 0.7; no se recrea
  la instancia por eso.
- Guardar los números (GPU/VRAM, GB libres, MB/s, base limpia o no) en el reporte del
  despliegue.

### 0.2 Fase 0.5 — Elegir el perfil

| GPU real | Perfil | Mínimo `agil_solo` | Perfil completo |
|---|---|---|---|
| A100/H100 (≥ 40 GB) | `a100` | ≈ 33 GB | ≈ 120 GB |
| L4/L40 (≥ 20 GB) | `l4` | ≈ 17 GB | ≈ 58 GB |
| T4 o < 20 GB | `t4` | ≈ 12 GB | ≈ 14 GB |

Cifras a partir de `weights[].min_size` en `profiles/*.json`; reservar **15 %** de margen
para temporales, outputs y `.download` parciales.

**Imagen limpia:** sumar al total **12–18 GB** de stack (venv, torch CUDA, código de
ComfyUI y dependencias de nodos) antes de aplicar las reglas. Queda `a100` completo
≈ 138 GB, `l4` mínimo ≈ 35 GB y `t4` mínimo ≈ 30 GB. Sin ese margen, la fase 2 puede
llenar el disco.

Reglas:

1. **Perfil = techo de la GPU.** A100/H100 → `a100`; L4/L40 o ≥ 20 GB → `l4`; resto →
   `t4` (misma regla que `profile_for_device()`). Nunca un perfil mayor que la tarjeta.
2. **Disco.** Libres ≥ completo + 15 % → plan completo. Libres ≥ mínimo + 15 % pero
   < completo → instalar solo el mínimo y **no** lanzar la fase 2. Libres < mínimo → no
   descargar: bajar a `t4` si la tarjeta lo permite o pedir más disco.
3. **Velocidad.** No cambia el perfil; cambia el escalonado:
   - ≥ 50 MB/s → el completo tarda < 1 h; aun así se valida `agil_solo` primero.
   - 10–50 MB/s → fase 1 y resto en segundo plano.
   - < 10 MB/s → fase 1 y resto en segundo plano; reportar ETA
     (`GB × 1000 / MB/s / 3600` horas).

### 0.3 Fase 0.7 — Asegurar la base de ComfyUI

```bash
$SSH 'test -f /workspace/ComfyUI/main.py && test -x /venv/main/bin/python \
  && echo "imagen con ComfyUI" || echo "instalación limpia"'
```

- **Imagen con ComfyUI** → nada que hacer; pasar a §0.4.
- **Instalación limpia** → instalar sistema (apt), venv `/venv/main`, torch según driver,
  ComfyUI, dependencias, custom nodes y supervisor en `18188`. Receta completa:
  [`vast-clean-install.md`](vast-clean-install.md).

La instalación limpia deja las mismas rutas que asume el resto de esta guía. Puerta antes
de la fase 1:

```bash
$SSH 'curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:18188/system_stats'  # 200
$SSH 'curl -s http://127.0.0.1:18188/object_info/CLIPLoader | grep -o "\"krea2\""' # "krea2"
```

#### Fase 0.8 — Manager instalable (en las dos vías)

También con imagen «con ComfyUI»: el Manager de esa imagen suele ser el mismo 3.x y **nace
con los flags de instalación en `False`**, así que el primer *Install* desde la UI falla con
«A security error has occurred». No es un fallo del nodo.

```bash
$SSH 'supervisorctl stop comfyui'
$SSH 'CFG=/workspace/ComfyUI/user/__manager/config.ini;
  [ -f "$CFG" ] || { echo "arranca ComfyUI una vez primero"; exit 1; }
  sed -i -E "s/^allow_git_url_install = .*/allow_git_url_install = True/;
             s/^allow_pip_install = .*/allow_pip_install = True/" "$CFG";
  grep -E "allow_(git_url|pip)_install" "$CFG"'
$SSH 'supervisorctl restart comfyui'
$SSH 'curl -s -o /dev/null -w "%{http_code}\n" -X POST -H "Content-Type: application/json" \
  -d "{}" http://127.0.0.1:18188/customnode/install/git_url'   # 400 = puerta abierta
```

Va con el servidor parado porque los flags se leen una sola vez al arrancar, y `config.ini`
solo existe después del primer arranque. Detalle y diagnóstico:
[`vast-clean-install.md`](vast-clean-install.md) §9.1.

### 0.4 Fase 1 — Mínimo viable

Objetivo único: **`agil_solo` generando desde Telegram**. Pesos necesarios (todos HF sin
token, tras aplicar sustituciones del perfil):

| Perfil | UNET | Text encoder | VAE |
|---|---|---|---|
| `a100` | `diffusion_models/krea2_turbo_bf16.safetensors` | `text_encoders/qwen3vl_4b_bf16.safetensors` | `vae/qwen_image_vae.safetensors` |
| `l4` | `diffusion_models/krea2_turbo_fp8_scaled.safetensors` | `text_encoders/qwen3vl_4b_fp8_scaled.safetensors` | `vae/qwen_image_vae.safetensors` |
| `t4` | `diffusion_models/krea2_turbo_fp8_scaled.safetensors` | `text_encoders/qwen3vl_4b_fp8_scaled.safetensors` | `vae/qwen_image_vae.safetensors` |

Pasos:

1. **ComfyUI base**: la fase 0.7 ya la aseguró. Si `/workspace/ComfyUI/main.py` o
   `/venv/main` faltan, instalar con [`vast-clean-install.md`](vast-clean-install.md); no
   recrear la instancia solo por eso.
2. **Preparar `/root` sin descargar**: `./provision_vast.sh <HOST> <SSH_PORT>` (sin
   `--download`). **En instalación limpia se omite**: la fase 0.7 ya copió el descargador,
   los secretos, el shim y los perfiles, e instaló los nodos. Ejecutarlo después duplica
   el Manager (pip + nodo git).
3. **Bajar solo esos 3 pesos**. El siguiente bloque los deriva del repo (plantilla
   `agil_solo` + perfil) para no duplicar URLs:

   ```bash
   cd /home/ubuntu/repos/grokV2
   PERFIL=<a100|l4|t4>
   .venv/bin/python - "$PERFIL" <<'PY' > /tmp/minimo_agil.sh
   import json, sys
   from pathlib import Path
   from grokbot.providers.comfyui.workflows.profiles import (
       apply_profile, get_profile, TEMPLATES_DIR)
   p = get_profile(sys.argv[1])
   g = apply_profile(json.loads((TEMPLATES_DIR / "agil_solo.json").read_text()), p)
   names = {n["inputs"][k] for n in g.values() if isinstance(n, dict)
            for k in ("unet_name", "clip_name", "vae_name") if k in n.get("inputs", {})}
   print("set -euo pipefail")
   for w in p.weights:
       if Path(w["path"]).name not in names:
           continue
       dest = "/workspace/ComfyUI/models/" + w["path"]
       print(f'mkdir -p "$(dirname {dest})"')
       print(f'if [ ! -s {dest} ]; then')
       print(f'  curl -L --fail --show-error -o "{dest}.part" "{w["url"]}"')
       print(f'  mv "{dest}.part" "{dest}"')
       print("fi")
   PY
   ssh -p <SSH_PORT> root@<HOST> 'bash -s' < /tmp/minimo_agil.sh
   ```

4. **Perfiles al box (siempre) y nodo solo en `t4`** (GGUF). La fase 2 necesita
   `profiles.py` + `profiles/` en el box; el script los lee por `--perfiles`.

   ```bash
   cd /home/ubuntu/repos/grokV2
   ssh -p <SSH_PORT> root@<HOST> 'mkdir -p /root/comfy_profiles'
   scp -P <SSH_PORT> src/grokbot/providers/comfyui/workflows/profiles.py \
     root@<HOST>:/root/comfy_profiles/
   scp -P <SSH_PORT> -r src/grokbot/providers/comfyui/workflows/profiles \
     root@<HOST>:/root/comfy_profiles/
   $SSH 'python3 /root/descargar_local.py /workspace/ComfyUI --solo-nodos --perfil <PERFIL> \
     --perfiles /root/comfy_profiles/profiles.py --python /venv/main/bin/python'
   ```

5. **Desplegar solo el flujo** `agil_solo.json` (nombre = `_meta.id`):

   ```bash
   cd /home/ubuntu/repos/grokV2
   scp -P <SSH_PORT> src/grokbot/providers/comfyui/workflows/templates/agil_solo.json \
     root@<HOST>:/workspace/ComfyUI/user/default/api_workflows/agil_solo.json
   ```

6. **Arrancar y comprobar**:

   ```bash
   $SSH 'supervisorctl restart comfyui'
   $SSH 'curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:18188/system_stats'
   $SSH 'tail -200 /var/log/portal/comfyui.log | grep -iE "IMPORT FAILED|Traceback"'
   $SSH 'curl -s http://127.0.0.1:18188/object_info/CLIPLoader | grep -o "\"krea2\""'
   ```

   El último comando debe imprimir `"krea2"`: si no, la imagen trae un ComfyUI sin soporte
   Krea2 y hay que actualizarlo o recrear la instancia.

7. **Túnel + bot**: fijar §5 y `COMFYUI_PERFIL=<PERFIL>` en
   `/home/ubuntu/stacks/grokv2/app.env` (sin volcar el archivo); recrear el contenedor con
   `stackctl up grokv2 bot --yes` (con aprobación). Verificar
   `curl -s http://127.0.0.1:18188/system_stats` desde la máquina del bot.
8. **Prueba real**: prompt de texto con `agil_solo`. Cierre de fase: llega la imagen y los
   logs del bot (`stackctl logs grokv2 bot`) dicen
   `Loaded ComfyUI workflow agil_solo from remote`.

### 0.5 Fase 2 — Resto en segundo plano

Solo tras cerrar la fase 1:

```bash
$SSH 'cd /root && setsid nohup python3 -u descargar_local.py /workspace/ComfyUI \
  --perfil <PERFIL> --perfiles /root/comfy_profiles/profiles.py \
  --python /venv/main/bin/python > /root/descarga.log 2>&1 < /dev/null & \
  echo "PID=$! log=/root/descarga.log"'
$SSH 'tail -f /root/descarga.log'
```

Al terminar: `$SSH 'supervisorctl restart comfyui'` (o `$SSH 'comfyui-restart'` si vienes
de la instalación limpia) y `scripts/provision_vast_box.sh --only verify`. Los 3 pesos de
la fase 1 se saltan por tamaño. Mientras descarga, `agil_solo` sigue operativo; el resto de
flujos del menú fallará hasta que termine.

## 1. Tres caminos

| Camino | Script | Cuándo usarlo |
|---|---|---|
| **Provisión rápida** | `~/comfy-colab/provision_vast.sh` | La instancia ya trae imagen de ComfyUI (`/workspace/ComfyUI`, `/venv/main`, supervisor en 18188); solo faltan modelos, nodos y Manager |
| **Reconstrucción completa** | `/home/ubuntu/repos/grokV2/scripts/provision_vast_box.sh` | Hay que dejar igual el stack de torch, los custom nodes, los pesos y los workflows. Exige ComfyUI ya instalado |
| **Instalación limpia** | [`vast-clean-install.md`](vast-clean-install.md) | La imagen **no** trae ComfyUI: instala sistema, torch, ComfyUI, nodos y supervisor desde cero |

No confundir los descargadores:

| Script | Dónde corre | Qué hace |
|---|---|---|
| `~/comfy-colab/descargar_local.py` | Vast o cualquier ComfyUI existente | Descarga pesos y clona nodos leyendo los perfiles del repo |
| `~/comfy-colab/preparar_modelos.py` | **Solo Colab** (fase CPU) | **Generado** por `actualizar_cuaderno.py`; no usarlo en Vast |

## 2. Camino rápido: `provision_vast.sh`

### 2.1 Requisitos

En la instancia Vast:

- Imagen con ComfyUI: `/workspace/ComfyUI/main.py`, `/venv/main/bin/python`. Si faltan,
  instalar primero con [`vast-clean-install.md`](vast-clean-install.md); este script aborta
  sin ellos.
- Servicio supervisor `comfyui` escuchando en `127.0.0.1:18188`.
- Acceso SSH como `root` con clave (sin contraseña interactiva).

En la máquina local (`/home/ubuntu/comfy-colab`):

- `descargar_local.py`
- `secrets.env` con `CIVITAI_TOKEN` y `HF_TOKEN` (permisos 600)
- `DESCARGAS_LOCALES.md`
- `sitecustomize.py`

### 2.2 Uso

`provision_vast.sh` **no** es el primer comando del despliegue: antes van las fases 0, 0.5
y 0.7 de §0. Con el perfil ya elegido:

```bash
cd /home/ubuntu/comfy-colab

# Fase 1: inventario + copia de archivos + ComfyUI-Manager + lista (no descarga)
./provision_vast.sh <HOST> <SSH_PORT>

# Ahora los 3 pesos mínimos y el flujo agil_solo (§0.4), y se cierra la fase 1
# con túnel + bot + una generación real.

# Fase 2 (solo tras cerrar la fase 1): descarga el perfil completo en segundo plano
./provision_vast.sh <HOST> <SSH_PORT> --download

# Seguimiento de la fase 2
ssh -p <SSH_PORT> root@<HOST> 'tail -f /root/descarga.log'
```

> `--download` ejecuta `descargar_local.py` **sin** `--perfiles`. En un box sin
> `/home/ubuntu/repos/grokV2` falla al cargar los perfiles: para la fase 2 usar el comando
> directo de §0.5, que copia `profiles.py` + `profiles/` y pasa `--perfiles`.

### 2.3 Qué hace, paso a paso

1. **Inventario**: `nvidia-smi` (nombre y VRAM), `df -h /workspace`, y verifica que exista
   `/workspace/ComfyUI/main.py`. Si no existe, aborta: usar la fase 0.7
   ([`vast-clean-install.md`](vast-clean-install.md)) y volver a correrlo.
2. **Copia a `/root/`**: `descargar_local.py`, `secrets.env`, `DESCARGAS_LOCALES.md`,
   `sitecustomize.py`.
3. **Shim**: `chmod 600 /root/secrets.env`; copia `sitecustomize.py` al `purelib` del venv
   (`/venv/main/lib/python3.x/site-packages/sitecustomize.py`) y verifica que
   `os.memfd_create` exista. Es necesario para ComfyUI 0.43+ en builds de Python que no
   exponen `memfd_create`.
4. **ComfyUI-Manager**: `pip install -U --pre comfyui-manager` con `/venv/main/bin/pip`.
5. **Habilitar Manager**: añade `--enable-manager` a `COMFYUI_ARGS` en
   `/etc/supervisor/conf.d/comfyui.conf` (y a `/etc/environment` si aplica), luego
   `supervisorctl reread` + `update comfyui`.
6. **Descargas**:
   - Sin `--download`: `descargar_local.py ... --listar` (no descarga). Es lo que se usa
     en la fase 1.
   - Con `--download`: `setsid nohup python3 -u descargar_local.py /workspace/ComfyUI
     --python /venv/main/bin/python > /root/descarga.log 2>&1 &`. Solo en la fase 2, y
     requiere `--perfiles` si el box no tiene el repo (ver §0.5).

### 2.4 `descargar_local.py`

Descarga pesos en `ComfyUI/models/` y clona nodos en `ComfyUI/custom_nodes/`. **No**
instala ComfyUI, PyTorch ni arranca el servidor.

```bash
# Listar sin descargar
python3 descargar_local.py /workspace/ComfyUI --listar

# Perfil explícito
python3 descargar_local.py /workspace/ComfyUI --perfil t4

# Perfil detectado con nvidia-smi
python3 descargar_local.py /workspace/ComfyUI --perfil auto

# Python del entorno de ComfyUI (ahí se instalan los requirements de los nodos)
python3 descargar_local.py /workspace/ComfyUI --python /venv/main/bin/python

# Solo modelos o solo nodos
python3 descargar_local.py /workspace/ComfyUI --solo-modelos
python3 descargar_local.py /workspace/ComfyUI --solo-nodos

# Perfiles desde otra copia del repo
python3 descargar_local.py /workspace/ComfyUI --perfiles /ruta/a/profiles.py

# Otro archivo de secretos
python3 descargar_local.py /workspace/ComfyUI --secrets /ruta/secrets.env
```

Comportamiento:

- Lee `profiles.py` del repo grokV2 por defecto; los perfiles son la fuente única de pesos,
  URLs y sustituciones.
- Carga `secrets.env` del mismo directorio si existe; las variables ya exportadas tienen
  prioridad.
- Guarda las descargas con extensión `.download`; si se interrumpe, vuelve a empezar.
- Conserva archivos existentes que alcanzan el tamaño mínimo; no verifica hash.
- No borra modelos.
- Aplica el parche `krea2` a `ComfyUI-GGUF` cuando el perfil es `t4`.

Al terminar una descarga de nodos, **reiniciar ComfyUI** para que los cargue:

```bash
ssh -p <SSH_PORT> root@<HOST> 'supervisorctl restart comfyui'
```

## 3. Camino completo: `scripts/provision_vast_box.sh`

Corre **desde el repo del bot** (necesita `templates/` y `.env`) y maneja el box por SSH.
Es idempotente: volver a correrlo es un no-op y sirve como reporte de estado.

```bash
cd /home/ubuntu/repos/grokV2

scripts/provision_vast_box.sh                     # todo
scripts/provision_vast_box.sh --only verify       # solo reporta, no cambia nada
scripts/provision_vast_box.sh --skip models       # sin descargas grandes
scripts/provision_vast_box.sh --only env,links
scripts/provision_vast_box.sh --host <HOST> --port <PORT>

CIVITAI_TOKEN=... scripts/provision_vast_box.sh   # necesario para Civitai
```

Lee `COMFYUI_HOST` y `COMFYUI_PORT` de `.env` si no se pasan por parámetro.

### 3.1 Fases

| Fase | Qué hace |
|---|---|
| `preflight` | SO, GPU, driver, disco, presencia de ComfyUI y del venv. Avisa si el driver es < 580.65 |
| `env` | Instala/verifica torch `2.11.0+cu130` (torchvision/torchaudio `0.26.0+cu130`) y comprueba `ldd` sin faltantes. `cu130` exige driver ≥ 580.65; si la instancia es anterior, usar `cu128` (ver `vast-clean-install.md` §5) o no ejecutar esta fase |
| `nodes` | Clona `ComfyUI-Krea2-NAG` (`0afb38d`) y `comfyui-krea2edit` (`13ef60f`) |
| `models` | Descarga los pesos con origen verificado del manifiesto (tokens en un archivo 0600, nunca en `argv`) |
| `links` | Symlink `vae/qwen-image/qwen_image_vae.safetensors` y hardlink `Wan2_1_VAE_fp32` |
| `workflows` | Copia los templates a `api_workflows/`, **nombrados por `_meta.id`** |
| `restart` | `supervisorctl restart comfyui` y espera HTTP 200 en `/system_stats` |
| `verify` | Chequeos de stack, imports, flujos (nodos/pesos faltantes) y pesos manuales |

### 3.2 Qué queda manual

1. **La imagen base del box.** El script asume una instancia Vast con la imagen de ComfyUI:
   `/workspace/ComfyUI`, `/venv/main`, supervisor `comfyui` en 18188, portal, `comfy-cli` y
   los packs base (Manager, GGUF, rgthree, ...). Nada de eso lo crea el script. Si la imagen
   está limpia, instalar primero con [`vast-clean-install.md`](vast-clean-install.md); el
   `preflight` aborta mientras falte ComfyUI.
2. **Pesos sin origen verificado.** El manifiesto solo descarga los que tienen URL
   comprobada; el resto se reporta como `FALTA`/`ok`. Lista histórica:
   `qwen-image-edit-2511-Q4_K_M.gguf`, `qwen_image_2.1_int8_convrot`,
   `qwen3vl_8b_int8_convrot`, `qwen_2.5_vl_7b_fp8_scaled`, `qwen_image_2.1_vae_bf16`,
   `Qwen-Image-Edit-2511-Lightning-4steps`, `Krea2NSFWV4`. (`Qwen-Rapid-AIO-NSFW-v23`
   se retiró con el flujo `agil_edit_nsfw` el 2026-12-29.)
   Si se re-descarga alguno, anotar la URL en el manifiesto y en `INVENTARIO_BOX_VAST.md` §5.
3. **Secretos**: `CIVITAI_TOKEN` (Civitai da 401 sin él) y `HF_TOKEN` (solo repos gated).
4. **Aplicar el cambio al bot**: vive en su máquina (contenedor `grokv2-bot`), no en el box
   → `app.env` + `stackctl up grokv2 bot --yes` (recrea); si cambió código/templates,
   `deploy.sh grokv2` (con aprobación).
5. **La decisión de flujos**: el script despliega lo que haya en `templates/`; no decide qué
   flujos quedan habilitados ni con qué parámetros.

> **Aviso de vigencia:** el manifiesto del script es histórico. Todavía incluye el checkpoint
> Dirty (`krea2SATDirtyRealism_uncut_fp8`), retirado del bot el 2026-11-07. Antes de correrlo,
> revisar el manifiesto o usar `--skip models` y descargar solo lo que el runtime actual
> necesita. Los templates Dirty viven en `workflows/templates/_disabled/` y no se despliegan.

## 4. Checklist para preparar una instancia Vast

1. **Crear la instancia** con VRAM acorde al perfil:
   - `a100` → 80 GB (A100/H100).
   - `l4` → 24 GB.
   - `t4` → 16 GB.

   Si se puede, usar la imagen de ComfyUI (ahorra la fase 0.7). Si es una imagen limpia,
   no recrear por eso: instalar con [`vast-clean-install.md`](vast-clean-install.md).
2. **Anotar** host y puerto SSH (rotan; no hardcodearlos en docs).
3. **Fase 0 — medir** GPU/VRAM, GB libres, MB/s contra HF y si la base está limpia
   (§0.1). No seguir sin esos números.
4. **Fase 0.5 — elegir perfil** con las reglas de §0.2 (GPU fija el techo; disco y
   velocidad ajustan el plan; la imagen limpia suma 12–18 GB).
5. **Verificar** que la imagen trae lo esperado:

```bash
SSH="ssh -p <PORT> root@<HOST>"
$SSH 'nvidia-smi; df -h /workspace; test -f /workspace/ComfyUI/main.py && echo ComfyUI OK; \
      test -x /venv/main/bin/python && echo venv OK; supervisorctl status comfyui'
```

Si falta ComfyUI o el venv → **fase 0.7** antes de seguir.

6. **Fase 1 — mínimo viable** (§0.4): `provision_vast.sh` sin `--download` (omitir en
   instalación limpia), los 3 pesos de `agil_solo`, el flujo `agil_solo.json`, túnel,
   `app.env` + `stackctl up grokv2 bot --yes` y **una generación real**. Sin este cierre no
   se pasa a la fase 2.
7. **Fase 2 — resto en segundo plano** (§0.5): `descargar_local.py --perfil <PERFIL>
   --perfiles ...` con `nohup`, seguimiento por `/root/descarga.log` y reinicio de ComfyUI
   al terminar.
8. **Verificar** ComfyUI, nodos y flujos (sección 7).
9. **Elegir la fuente de flujos**: `remote` (desplegar a `api_workflows` por `_meta.id`) o
   `embed` (templates del repo). No mezclar sin querer: si `remote` no encuentra el archivo,
   cae a `embed` **sin fallar**.

## 5. Conexión con el bot en Vast

El bot abre un túnel local-forward y habla con `127.0.0.1:18188` dentro del box.

`/home/ubuntu/stacks/grokv2/app.env` del contenedor `grokv2-bot` (config no sensible; no
volcarlo):

```dotenv
COMFYUI_HOST=<HOST_O_IP>
COMFYUI_PORT=<PUERTO_SSH>
COMFYUI_REMOTE_PORT=18188
COMFYUI_TUNNEL_LOCAL_PORT=0
COMFYUI_WORKFLOW_SOURCE=remote
COMFYUI_WORKFLOWS_DIR=/workspace/ComfyUI/user/default/api_workflows
COMFYUI_WORKFLOW_CACHE_TTL=45
COMFYUI_PERFIL=auto
```

Equivalente manual al túnel que abre el provider:

```bash
ssh -p <PUERTO_SSH> -N \
  -L 127.0.0.1:18188:127.0.0.1:18188 \
  -o BatchMode=yes -o ExitOnForwardFailure=yes \
  root@<HOST_O_IP>
```

Después de cambiar `app.env` (aprobación explícita del usuario):

```bash
/home/ubuntu/stacks/scripts/stackctl up grokv2 bot --yes    # recrea y relee env_file
/home/ubuntu/stacks/scripts/stackctl ps grokv2
/home/ubuntu/stacks/scripts/stackctl logs grokv2 bot
```

`stackctl restart` no relee `app.env`; el contenedor corre con `network_mode: host` y
reutiliza el túnel local en modo directo si el puerto ya está abierto.

Notas:

- El provider usa `BatchMode=yes`: la clave debe autenticar sin interacción.
- Si el puerto local ya está abierto, usa **modo directo** y no lanza otro SSH.
- Si se prefiere `COMFYUI_WORKFLOW_SOURCE=embed`, no hace falta desplegar templates al box;
  el bot usa `templates/` del repo y el box solo aporta GPU y pesos.

## 6. Rutas del runtime Vast

```
/workspace/ComfyUI/                                  # ComfyUI
/workspace/ComfyUI/main.py
/workspace/ComfyUI/models/                           # pesos
/workspace/ComfyUI/custom_nodes/
/workspace/ComfyUI/user/default/api_workflows/       # flujos, nombrados por _meta.id
/venv/main/bin/python                                # Python del entorno
/etc/supervisor/conf.d/comfyui.conf                  # servicio supervisor
/var/log/portal/comfyui.log                          # log
/root/descargar_local.py                             # dejado por provision_vast.sh o fase 0.7
/root/secrets.env                                    # tokens 0600
/root/comfy_profiles/                                # profiles.py + profiles/ para la fase 2
/root/descarga.log                                   # log de descargas
/usr/local/bin/comfyui-restart                       # solo instalación limpia (supervisor o nohup)
```

Comando de arranque típico de la imagen (supervisor):

```
COMFYUI_ARGS = --disable-auto-launch --enable-cors-header --port 18188
```

Tras `provision_vast.sh` se añade `--enable-manager`. **En instalación limpia no**: allí el
Manager es el nodo git `custom_nodes/ComfyUI-Manager` y el flag no se usa. Elegir una vía,
no mezclarlas.

## 7. Verificación

```bash
SSH="ssh -p <PORT> root@<HOST>"

# Stack
$SSH '/venv/main/bin/python -c "import torch; print(torch.__version__, torch.version.cuda, torch.cuda.is_available(), torch.cuda.get_device_capability())"'
$SSH 'ldd /venv/main/lib/python3.12/site-packages/torch/lib/libtorch_cuda.so | grep -c "not found"'   # debe dar 0

# ComfyUI
$SSH 'supervisorctl status comfyui || true'
$SSH 'test -x /usr/local/bin/comfyui-restart && echo "instalación limpia: usar comfyui-restart" || true'
$SSH 'curl -s http://127.0.0.1:18188/system_stats'
$SSH 'tail -200 /var/log/portal/comfyui.log | grep -iE "IMPORT FAILED|Failed to import|Traceback"'

# Flujos vs nodos/pesos reales
$SSH '/venv/main/bin/python -' <<'PY'
import json, os, glob, urllib.request
oi = json.load(urllib.request.urlopen("http://127.0.0.1:18188/object_info", timeout=60))
KEYS = {"unet_name":"diffusion_models","ckpt_name":"checkpoints","clip_name":"text_encoders",
        "vae_name":"vae","lora_name":"loras"}
M = "/workspace/ComfyUI/models"
for f in sorted(glob.glob("/workspace/ComfyUI/user/default/api_workflows/*.json")):
    wf = json.load(open(f)); meta = wf.pop("_meta", {})
    mn = sorted({n["class_type"] for n in wf.values()
                 if isinstance(n, dict) and n.get("class_type") not in oi})
    mm = sorted({f"{KEYS[k]}={v}" for n in wf.values() if isinstance(n, dict)
                 for k, v in (n.get("inputs") or {}).items()
                 if k in KEYS and isinstance(v, str)
                 and not os.path.exists(os.path.join(M, KEYS[k], v))})
    print(f"{meta.get('id'):16} nodos_faltan={mn or '-'} pesos_faltan={mm or '-'}")
PY
```

## 8. Gotchas de Vast

1. **Puerto 18188**, no 8188. El 8188 histórico ya no existe en esta receta.
2. **`python`/`pip` no existen en SSH no interactivo**: usar `/venv/main/bin/python` o
   `source /venv/main/bin/activate`.
3. **Los workflows se llaman por `_meta.id`**, no por el nombre del template. Si no coincide,
   el bot registra `SSH fetch workflow ... rc=1` y **cae a embed sin fallar**; parece
   funcionar y en realidad ignora el box. El log sano (`stackctl logs grokv2 bot`) dice
   `Loaded ComfyUI workflow <id> from remote`.
4. **`_meta` nunca se envía a ComfyUI**: `resolver.py` lo separa antes de encolar. Enviarlo
   crudo da `missing_node_type: Node 'ID #_meta' has no class_type`.
5. **Tras instalar un custom node hay que reiniciar ComfyUI** (`supervisorctl restart
   comfyui`; en instalación limpia, `comfyui-restart`). El bot es otro proceso: reiniciarlo
   no recarga los nodos del box.
6. **No purgar paquetes `nvidia-*`.** Las variantes cu12 y cu13 comparten rutas
   (`nvidia/cusparselt/lib`, `nvidia/nccl`, `nvidia/nvshmem`) y desinstalar una borra `.so`
   de la otra. Síntoma: `ImportError: libcusparseLt.so.0`. `uv pip check` no lo detecta.
   Si hay que tocar el set, reinstalar cu13 completo y verificar con `ldd`.
7. **`/object_info/<nodo>` devuelve 200 con `{}`** para un nodo inexistente. Comparar contra
   el listado completo, no contra el status HTTP.
8. **Secretos**: viajan en archivo 0600, nunca en `argv` ni en la salida de la terminal.
9. **Coordenadas**: IP, puerto, GPU y driver cambian al recrear la instancia. Solo en la
   config del bot (`/home/ubuntu/stacks/grokv2/app.env`) o en `instancia_actual.txt`, nunca
   en documentación.
10. **`sitecustomize.py`**: si el Python del box no trae `os.memfd_create`, ComfyUI 0.43+
    falla al streamear safetensors. El shim debe quedar en el `site-packages` del venv.
11. **No lanzar `--download` de entrada.** Sin la fase 0 no se sabe si el disco alcanza
    (`a100` completo ≈ 120 GB, ≈ 138 GB si hay que instalar el stack) ni cuánto va a
    tardar; y sin la fase 1 el bot puede quedarse horas sin un solo flujo operativo.
    Primero `agil_solo`, después el resto.
12. **El toolchain de `descargar_local.py` necesita los perfiles**: `profiles.py` busca
    `profiles/*.json` junto a él. En el box no existen salvo que se copien; pasar
    `--perfiles /root/comfy_profiles/profiles.py` (con el directorio `profiles/` al lado).
13. **Disco por debajo del mínimo del perfil** → no descargar. Bajar a `t4` si la tarjeta lo
    permite; nunca dejar el disco al 100 % (los `.download` parciales y los outputs
    necesitan margen).
14. **Imagen limpia ≠ instancia rota.** Si falta `/workspace/ComfyUI/main.py`, la ruta es
    [`vast-clean-install.md`](vast-clean-install.md), no recrear la instancia. Tras
    instalarla, no correr `provision_vast.sh` (duplica el Manager).
15. **`cu130` exige driver ≥ 580.65.** Con un driver anterior, `cu128`; una wheel CUDA más
    nueva que el driver da `no kernel image is available`. Verificarlo en la fase 0.
16. **El stack ocupa 12–18 GB.** Sumarlo al presupuesto de disco antes de elegir perfil;
    `--no-cache-dir` y limpiar `/var/lib/apt/lists` al instalar.
17. **El Manager nace cerrado a instalaciones.** `allow_git_url_install = False` en
    `user/__manager/config.ini` de fábrica → cualquier *Install* de la UI responde
    «A security error has occurred. Please check the terminal logs» (403/404). Se abre con
    ComfyUI parado (`True` en `allow_git_url_install` y `allow_pip_install`) y solo vale con
    `--listen` de loopback. Es parte del despliegue (fase 0.8), no un arreglo posterior.
