---
name: comfyui-deploy
description: "Use when el usuario pida desplegar, arrancar, apagar, reparar o diagnosticar ComfyUI para grokbot en Google Colab o en una instancia vast.ai, o cuando pregunte cómo se preparan los pesos, qué scripts se usan, cómo se conecta el bot con la GPU, o por qué el bot no genera. Cubre el registro de la instancia de la sesión (dirección SSH que el usuario envía una sola vez, especificaciones y accesos en un archivo plano local), el reconocimiento previo de la máquina (GPU, disco, velocidad), la elección de perfil, la instalación de ComfyUI desde cero en una imagen Vast limpia (sistema, torch, ComfyUI, nodos y supervisor), el arranque mínimo con agil_solo y el resto en segundo plano, fases CPU→GPU, perfiles a100/l4/t4, túneles SSH y verificación."
metadata:
  version: "1.6.0"
  source: repo-docs-and-deploy-scripts
---

# Despliegue de ComfyUI para grokbot (Colab y vast.ai)

Skill operativa de despliegue. Responde **dónde está cada archivo, qué comando correr y
cómo verificar** que el bot puede generar. No sustituye a las otras dos skills de ComfyUI:

| Skill | Para qué |
|---|---|
| `comfy-add-flow` | Registrar o reemplazar un **flujo** (`templates/<id>.json` + `COMFYUI_FLOWS`) |
| `comfyui-hyperrealism-krea2` | Diseñar/optimizar un **workflow** (modelo, sampler, pasos, LoRA) |
| **`comfyui-deploy`** (esta) | **Llevar ComfyUI a una GPU y conectarlo con el bot** |

> **Alcance de esta versión (1.6.0).** El bot corre en **Docker**, no en systemd: contenedor
> `grokv2-bot` del stack `/home/ubuntu/stacks/grokv2`, gestionado con `stackctl`/`deploy.sh`
> (§6, `references/bot-connection.md`). El servicio `grok-bot.service` y el wrapper `grokbot`
> están retirados (`inactive`/`disabled`) y no son fuente de verdad del estado del bot.
> Antes de desplegar se **registra la instancia**
> (§0): la dirección SSH que el usuario envía una sola vez y las especificaciones quedan en
> un archivo plano local, y las sesiones siguientes lo reutilizan sin volver a pedir acceso.
> El despliegue **Vast** sigue siendo por fases obligatorias:
> **medir la máquina → elegir perfil → asegurar la base de ComfyUI → dejar `agil_solo`
> funcionando de punta a punta → recién entonces descargar el resto en segundo plano.**
> La fase «asegurar la base» **no asume** que la imagen traiga ComfyUI: si la instancia
> está limpia, se instala desde cero (`references/vast-clean-install.md`). Esa fase
> incluye,**siempre**, dejar el ComfyUI-Manager en condiciones de instalar desde la UI
> (§5.3.1): en un box nuevo los flags de instalación nacen en `False` y cualquier
> instalación falla con «A security error has occurred». Además se instala el Manager por
> pip y se arranca con `--enable-manager` (§5.3.2): es el que sustituye al nodo y pone el
> botón **«Install all»** para resolver de golpe los nodos que falten. **Colab no cambia**:
> su ruta sigue igual en `references/colab.md`.

## 0. Registrar la instancia (una vez por sesión)

Antes de desplegar, deja constancia local de **a qué máquina estamos conectados**. El
usuario envía la dirección SSH **solo en el primer mensaje**; después se reutiliza el
registro y no se vuelve a pedir.

**Archivo canónico:** `/home/ubuntu/comfy-colab/instancia_actual.txt` — texto plano,
`0600`, en `.gitignore`. Contiene host y puerto SSH: **no se commitea, no se pega en el
chat, no se copia a `docs/`**. Plantilla, sondas y rotación: `references/instancia.md`.

Secuencia:

1. **Al empezar**, lee el archivo si existe. Si el primer mensaje trae una dirección SSH
   (`ssh ...`, `root@host -p N`, `host:N`, `host:puerto` o el alias `colab-comfy`),
   normaliza host, puerto y usuario.
2. **Mismo `host:puerto`** → reutiliza el registro; no vuelvas a probar el acceso ni a
   preguntar. **Distinto** → es una instancia nueva: avisa en una línea, pasa la anterior
   a `[historial]` y reescribe.
3. **Sin dirección y sin archivo** → pide el acceso **una sola vez**. No inventes
   coordenadas ni asumas las de la configuración del bot (`/home/ubuntu/stacks/grokv2/app.env`
   ni el `.env` del repo).
4. **Mide y guarda** en una sola conexión: GPU/VRAM/driver, RAM, CPU, SO, disco y tipo de
   montaje, si la base es `con-comfyui` o `limpia`, puerto/versión de ComfyUI y MB/s contra
   HF. En Colab **no abras un segundo `colab ssh`**: usa el alias y el túnel vivos
   (regla dura 3).
5. Escribe el archivo con `umask 077` y `chmod 600`. Si el acceso falla, **no sobrescribas**
   un registro bueno: reporta y conserva el anterior.
6. Resume sin filtrar acceso: «instancia registrada: L4 23.7 GB, perfil l4, 118 GB libres».
   Host y puerto se quedan en el archivo salvo que el usuario los pida.

Los números de §5.1–§5.2 (GPU, VRAM, disco, MB/s, base limpia) se anotan **en este mismo
archivo**, no solo en la conversación: una sesión posterior los recupera sin volver a medir.

## 1. Los cuatro lugares que hay que distinguir

| Lugar | Ruta | Qué vive ahí | ¿Se commitea? |
|---|---|---|---|
| **Repo del bot** | `/home/ubuntu/repos/grokV2` | Código del bot, `templates/` de flujos, `profiles/` de pesos, docs, `scripts/provision_vast_box.sh`. El código y los templates se **hornean en la imagen Docker** al desplegar | Sí |
| **Stack Docker del bot** | `/home/ubuntu/stacks/grokv2` | `compose.yaml` (proyecto `grokv2`, servicio `bot`, contenedor `grokv2-bot`, `network_mode: host`), `app.env` (config `COMFYUI_*` del contenedor), `secrets/`, `Dockerfile`, `entrypoint.sh` | No (config del host) |
| **Repo de despliegue** | `/home/ubuntu/comfy-colab` | Lanzador de Colab, cuaderno, descargadores, proxy, tokens, provisión Vast | Sí (salvo `secrets.env`, `sessions.json`, logs) |
| **Runtime ComfyUI** | VM de Colab o instancia Vast | ComfyUI, modelos, custom nodes, salidas | No |

El bot **no** ejecuta el servicio systemd `grok-bot.service` (quedó `inactive`/`disabled` en
el corte del 2026-12-17): corre en el contenedor `grokv2-bot`. Solo `data/` y `tmp/` son bind
mounts; el resto del código vive dentro de la imagen. Operación en §6.

El usuario suele decir «la carpeta `colab-comfy`». La carpeta es **`/home/ubuntu/comfy-colab`**;
`colab-comfy` es el **comando** (symlink a `arrancar_comfy.sh`) y el **alias SSH** de
`~/.ssh/config`. No existe una carpeta `colab-comfy`.

## 2. Mapa rápido de rutas

### Repo del bot (`/home/ubuntu/repos/grokV2`)

```
src/grokbot/providers/comfyui/
├── transport.py              # túnel SSH local-forward (SshLocalForward)
├── client.py                 # ComfyApiClient: REST + WebSocket
├── provider.py               # ComfyUIProvider: flujo → render → encolar → descargar
└── workflows/
    ├── resolver.py           # carga templates, separa _meta, parchea prompt/seeds
    ├── loras.py              # inyección de LoRAs extra del usuario
    ├── profiles.py           # resuelve perfiles por GPU
    ├── profiles/{a100,l4,t4}.json  # fuente única de pesos y flujos por tarjeta
    └── templates/<id>.json   # grafos API-format (fuente de verdad en embed)
scripts/provision_vast_box.sh # reconstrucción completa del box Vast (fases)
docs/comfyui/
├── INVENTARIO_BOX_COLAB.md   # foto del runtime Colab (túnel, pesos, flujos)
├── INVENTARIO_BOX_VAST.md    # receta histórica Vast + §9 provisión
├── AVANCE_VAST_HTTP.md       # diseño del provider y estado del slice
├── PERFILES_GPU.md           # a100/l4/t4 y qué baja cada uno
└── REMOTE_API_WORKFLOWS.md   # modo remote (SSH-cat al box)
```

### Stack Docker del bot (`/home/ubuntu/stacks/grokv2`)

```
compose.yaml                 # proyecto `grokv2`, servicio `bot`, contenedor `grokv2-bot`
                             # network_mode: host → reutiliza el túnel 127.0.0.1:8188
app.env                      # config NO sensible del contenedor (COMFYUI_*, GROK_DATA_DIR…)
                             # 0600; no leer ni imprimir su contenido
secrets/                     # telegram_bot_token, replicate_api_token, xai_api_key, kie_api_key
entrypoint.sh                # exporta /run/secrets a variables y hace exec
Dockerfile                   # imagen grokv2-bot:<tag>; copia src/ del repo (código NO es bind mount)
```

Operación (solo lectura): `/home/ubuntu/stacks/scripts/stackctl ps|health|logs grokv2`.
Despliegue de código: `/home/ubuntu/stacks/scripts/deploy.sh grokv2`. Detalle:
`docs/CONTENEDORES.md` del repo.

### Repo de despliegue (`/home/ubuntu/comfy-colab`)

```
arrancar_comfy.sh            # ENTRYPOINT Colab (symlink ~/bin/colab-comfy)
actualizar_cuaderno.py       # regenera celdas 1/5/7 del cuaderno desde el repo
Untitled0.ipynb              # cuaderno que ejecuta `colab exec` en la VM
preparar_modelos.py          # GENERADO: verifica/descarga pesos en fase CPU
descargar_local.py           # descarga pesos/nodos en un ComfyUI existente (Vast/local)
provision_vast.sh            # provisión rápida de una instancia Vast nueva
parar_comfy.sh               # apaga túnel, nginx, auto-off y sesión Colab
apagado_comfy.sh             # programa/amplía/cancela el apagado automático
colab_ssh_proxy.sh           # ProxyCommand: refresca el token y ejecuta colab ssh
refresh_runtime_token.py     # refresca/recupera el token del runtime (caduca ~1 h)
nginx_comfy.conf             # proxy con caché 8189 → 8188
nginx/                       # estado del proxy (run/cache/logs)
secrets.env                  # CIVITAI_TOKEN / HF_TOKEN (0600, NO versionar)
sessions.json                # estado de colab-cli (symlink a ~/.config/colab-cli/)
instancia_actual.txt         # registro local de la instancia (0600, NO versionar) — §0
```

### Runtime Colab (dentro de la VM)

```
/content/ComfyUI                                  # código (efímero, se reclona)
/content/drive/MyDrive/ComfyUI                    # datos persistentes en Drive
  ├── models/{diffusion_models,text_encoders,vae,loras}
  ├── custom_nodes/
  ├── user/default/api_workflows/                 # flujos para la UI (no para el bot)
  ├── input/ output/ user/
  └── .perfil_activo                              # perfil detectado por el cuaderno
/content/comfy_local                              # SQLite, temp, previews (efímero)
/content/ComfyUI/comfyui.log                      # log de ComfyUI
/content/.comfy_reqs                              # marca de requirements ya instalados
/home/ubuntu/comfy-colab/preparacion.log          # log de la fase CPU
```

### Runtime Vast

```
/workspace/ComfyUI                                # ComfyUI
/workspace/ComfyUI/models/                        # pesos
/workspace/ComfyUI/user/default/api_workflows/    # flujos (nombrados por _meta.id)
/workspace/ComfyUI/custom_nodes/
/venv/main/bin/python                             # Python del entorno
/etc/supervisor/conf.d/comfyui.conf               # servicio supervisor
/var/log/portal/comfyui.log                       # log
/root/descargar_local.py                          # copia dejada por provision_vast.sh
/root/secrets.env                                 # tokens (0600)
/root/comfy_profiles/                             # profiles.py + profiles/ para la fase 2
/root/descarga.log                                # log de descargas en segundo plano
/usr/local/bin/comfyui-restart                    # solo instalación limpia (supervisor o nohup)
```

Estas rutas son también las que crea la **instalación limpia** (`references/vast-clean-install.md`),
para que las fases 1 y 2 trabajen sobre las mismas rutas sea cual sea el tipo de imagen.

## 3. Decidir el destino

| Situación | Camino |
|---|---|
| Uso diario del bot | **Colab A100 80 GB** (runtime actual desde 2026-10-24) |
| Probar en GPU chica | Colab T4/L4 (perfil de pesos automático) |
| Colab no disponible / se quiere un box persistente | **Vast** con imagen de ComfyUI |
| **Vast con imagen limpia (sin ComfyUI)** | **§5.3** instala sistema, torch, ComfyUI y nodos; luego se sigue en §5.4 |
| Instancia Vast nueva o recreada | **§5 en orden 5.1 → 5.2 → 5.3 → 5.4 → 5.5** (nunca `--download` de entrada) |
| Reconstruir Vast desde cero | `scripts/provision_vast_box.sh` (fases; exige ComfyUI ya instalado) |
| Preparar Vast rápido tras recrear | `~/comfy-colab/provision_vast.sh` (exige ComfyUI ya instalado) |

## 4. Colab en 60 segundos

```bash
# Arranque normal: A100 High-RAM, dos fases (CPU prepara pesos → GPU arranca ComfyUI)
colab-comfy

# Otras tarjetas / opciones
colab-comfy T4
colab-comfy L4
colab-comfy --sin-preparar      # omite la fase CPU (ComfyUI verifica/descarga en GPU)
colab-comfy --preparar          # fuerza re-verificar aunque la sesión esté activa
colab-comfy --no-drive          # sin Drive: pesos efímeros en /content, descarga de fondo en la GPU mientras arranca
colab-comfy --extras            # instala requirements de nodos viejos (lento)
COMFY_REF=v0.43.2 colab-comfy   # fija versión de ComfyUI

# Operación
colab-comfy status              # cuenta, sesión, túnel
colab-comfy logs                # últimas líneas de comfyui.log
colab-comfy tunnel              # reconecta solo el túnel SSH
colab-comfy apagado             # cuánto queda de auto-off
colab-comfy ampliar 1h          # suma tiempo sin reiniciar nada
colab-comfy stop                # cierra túnel/nginx/auto-off y apaga la VM
colab-comfy cache               # limpia la caché nginx
```

Qué hace `arrancar_comfy.sh`, en orden:

1. Carga `secrets.env` (`CIVITAI_TOKEN`, `HF_TOKEN`).
2. Ejecuta `actualizar_cuaderno.py` → regenera celdas 1, 5 y 7 del `.ipynb` y
   `preparar_modelos.py` desde `profiles/` del repo. **No se edita el cuaderno a mano.**
3. **Fase CPU** (`comfy-prep`): monta Drive y corre `preparar_modelos.py` con
   `MODO_PREPARACION=1`; verifica pesos por tamaño y solo descarga lo que falte.
   Si falta algo, **no abre la GPU** (revisa `preparacion.log`).
4. **Fase GPU** (`comfy`): crea/reutiliza la sesión y ejecuta el cuaderno
   (clonar/actualizar ComfyUI, deps, pesos, custom nodes, arrancar `main.py`).
5. Abre el túnel SSH local-forward `127.0.0.1:8188 → 127.0.0.1:8188`.
6. Levanta nginx con caché en `127.0.0.1:8189` (el navegador usa este puerto).
7. Despliega a Drive los flujos del perfil que falten.
8. Programa el apagado automático (2 h por defecto).

Detalle completo: `references/colab.md`.

## 5. Vast: despliegue por fases (obligatorio)

El orden no se negocia: **primero se mide, después se descarga; primero la base y un flujo
funcionando, después el resto.** `--download` no se usa hasta cerrar la fase 1.

### 5.1 Fase 0 — Reconocer la máquina (antes de descargar nada)

```bash
SSH="ssh -o BatchMode=yes -p <SSH_PORT> root@<HOST>"

# GPU real, VRAM y driver
$SSH 'nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader'

# Disco donde viven los pesos: libres en GB y tipo de montaje
$SSH 'P=/workspace; [ -d "$P" ] || P=/; \
      df -B1 "$P" | tail -1 | awk "{printf \"libres: %.1f GB\n\", \$4/1e9}"; \
      findmnt -T "$P" -o TARGET,SOURCE,FSTYPE'

# ¿La imagen ya trae ComfyUI o está limpia?
$SSH 'test -f /workspace/ComfyUI/main.py && test -x /venv/main/bin/python \
  && echo "imagen con ComfyUI" || echo "instalación limpia"'

# Velocidad real contra Hugging Face (fuente de todos los pesos del mínimo)
$SSH 'curl -L -r 0-104857600 --max-time 15 -o /dev/null -w "HF: %{speed_download} B/s\n" \
  https://huggingface.co/Comfy-Org/Krea-2/resolve/main/diffusion_models/krea2_turbo_fp8_scaled.safetensors'
```

Anotar **GPU/VRAM, GB libres, MB/s y si la base está limpia** en
`instancia_actual.txt` (§0). Sin esos números no se elige perfil ni se lanza descarga
alguna. Si `curl` no existe en la imagen, instalarlo (`apt-get install -y curl`) y repetir
la medición antes de elegir perfil. El `SSH=...` sale de `host`/`puerto_ssh` del registro:
no se vuelve a pedir el acceso al usuario, y los bloques siguientes lo reutilizan.

### 5.2 Fase 0.5 — Elegir el perfil

La GPU/VRAM fija el **techo**; el disco puede forzar un perfil menor; la velocidad decide
**qué se baja ahora y qué queda para segundo plano**, no el perfil.

| GPU real | Perfil | Mínimo `agil_solo` | Perfil completo |
|---|---|---|---|
| A100/H100 (≥ 40 GB) | `a100` | ≈ 33 GB | ≈ 120 GB |
| L4/L40 (≥ 20 GB) | `l4` | ≈ 17 GB | ≈ 58 GB |
| T4 o < 20 GB | `t4` | ≈ 12 GB | ≈ 14 GB |

Tamaños según `weights[].min_size` de `profiles/*.json`; reservar 15 % de margen.
**Si la imagen no trae ComfyUI**, sumar antes **12–18 GB** de stack (venv + torch CUDA +
código de ComfyUI + dependencias de nodos): `t4` mínimo pasa a ≈ 30 GB y `a100` completo a
≈ 138 GB. Sin ese margen la instalación limpia puede llenar el disco a mitad de la fase 2.

Reglas:

1. **Disco**: libres ≥ completo + margen → plan completo, pero igual se empieza por la
   fase 1. Libres ≥ mínimo + margen pero < completo → solo el mínimo, el resto no se
   lanza y se reporta cuánto falta. Libres < mínimo → no descargar; bajar a `t4` si la
   tarjeta lo permite o pedir más disco.
2. **Velocidad** contra HF: ≥ 50 MB/s → el resto acaba en < 1 h; 10–50 MB/s → mínimo
   primero y resto en segundo plano; < 10 MB/s → mínimo primero, resto en segundo plano
   y avisar el ETA.
3. **GPU desconocida o VRAM < 20 GB** → `t4`. Nunca se elige un perfil mayor que la
   tarjeta.

El perfil elegido manda en todo: pesos, `COMFYUI_PERFIL` y flujos visibles en el menú.

### 5.3 Fase 0.7 — Asegurar la base de ComfyUI (imagen limpia o no)

No toda instancia Vast trae ComfyUI: puede venir un sistema base limpio, sin
`/workspace/ComfyUI` ni `/venv/main`. Esta fase lo resuelve **antes** de bajar pesos; no se
recrea la instancia solo por esto.

```bash
$SSH 'test -f /workspace/ComfyUI/main.py && test -x /venv/main/bin/python \
  && echo "imagen con ComfyUI" || echo "instalación limpia"'
```

- **Imagen con ComfyUI** → no hay nada que hacer; seguir en §5.4.
- **Instalación limpia** → instalar sistema (apt), venv `/venv/main`, torch según driver,
  ComfyUI, dependencias, custom nodes y supervisor en `18188`. Receta completa:
  `references/vast-clean-install.md`.

La fase 0.7 deja **las mismas rutas** que asume el resto de la skill; §5.4–§5.5 siguen
igual salvo que se **omite `provision_vast.sh`** y el reinicio se hace con
`comfyui-restart`. Puerta obligatoria antes de seguir:

```bash
$SSH 'curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:18188/system_stats'  # 200
$SSH 'curl -s http://127.0.0.1:18188/object_info/CLIPLoader | grep -o "\"krea2\""' # "krea2"
```

Si `krea2` no aparece, ComfyUI es viejo o el stack no cargó: actualizar o corregir **antes**
de la fase 1.

### 5.3.1 Fase 0.8 — Dejar el Manager instalable desde la UI (obligatorio)

En **cualquier** instalación nueva, el botón *Install* del ComfyUI-Manager falla con
`A security error has occurred. Please check the terminal logs` (HTTP 403/404). No es culpa
del nodo que se intenta instalar: Manager 3.x escribió `allow_git_url_install = False` en
`user/__manager/config.ini`, y ese flag —junto con un `--listen` de loopback— es requisito.
El terminal lo explica sin ambigüedad:

```
ERROR: This action requires BOTH: (1) 'allow_git_url_install = true' in config.ini
([default] section), AND (2) ComfyUI launched with a loopback --listen (127.0.0.1 or ::1)
... Both values are read once at ComfyUI startup ... Both are independent of security_level.
```

Los flags se leen **una sola vez al arrancar** y `config.ini` **no existe hasta el primer
arranque** del Manager; por eso el paso va aquí y en este orden, con el servidor apagado:

```bash
$SSH 'supervisorctl stop comfyui'      # o: pkill -f "main.py --listen 127.0.0.1 --port 18188"
$SSH 'CFG=/workspace/ComfyUI/user/__manager/config.ini
  sed -i -E "s/^allow_git_url_install = .*/allow_git_url_install = True/;
             s/^allow_pip_install = .*/allow_pip_install = True/" "$CFG"
  grep -E "allow_git_url_install|allow_pip_install|security_level" "$CFG"'
$SSH 'comfyui-restart'
```

Verificación sin instalar nada: la petición debe fallar por falta de `url`, **no** por
seguridad.

```bash
$SSH 'curl -s -o /dev/null -w "%{http_code}\n" -X POST \
  -H "Content-Type: application/json" -d "{}" \
  http://127.0.0.1:18188/customnode/install/git_url'   # 400 (3.x) / 405 (4.x) = abierta
```

`403`/`404` = sigue bloqueado: comprobar que el arranque sea con `--listen 127.0.0.1` y que
el `sed` haya tocado el `config.ini` del Manager (no el de otro nodo).

Reglas de este paso:

- `security_level` se queda en `normal`; **`--enable-manager` no arregla esto** (§8).
- Los dos flags están AND-ados con un *listener de loopback*: si el box se expone algún día
  con `--listen 0.0.0.0`, las puertas se cierran solas. Es seguro dejarlos activados.
- `allow_flagged_nodepack_install` no se toca: en loopback ya se permite.
- `user/` es efímero por instancia: **cada box nuevo vuelve a nacer en `False`**. Por eso es
  parte del despliegue y no un arreglo de una vez.

### 5.3.2 Fase 0.9 — Manager pip con «Install all» (obligatorio)

El Manager que se instala con pip **sustituye al nodo** y es el que habilita el botón
**«Install all»** en el aviso de nodos faltantes: ComfyUI enumera las clases que faltan y las
instala todas de una vez, sin buscarlas ni una por una en el gestor. Por eso es un paso fijo
del despliegue, no un arreglo de emergencia.

```bash
$SSH '/venv/main/bin/pip install -U --pre comfyui-manager'
$SSH 'supervisorctl stop comfyui
  for f in /etc/environment /etc/supervisor/conf.d/comfyui.conf; do
    [ -f "$f" ] && sed -i "s|--enable-cors-header|--enable-cors-header --enable-manager|" "$f"
  done
  supervisorctl reread && supervisorctl update comfyui && supervisorctl restart comfyui
  ps -eo args= | grep "[m]ain.py"'
```

- El paquete pip es el Manager activo; **no** hay que conservar además el nodo git. Si la
  imagen trae `custom_nodes/ComfyUI-Manager`, el pip toma el relevo y la copia del nodo queda
  inerte.
- La bandera tiene que verse en el `ps` del proceso. Si el supervisor define su propio
  `COMFYUI_ARGS` en `comfyui.conf`, editar **ese** archivo también: `/etc/environment` solo
  no basta.
- **Para que sobreviva a los reinicios**, dejar el valor en `${WORKSPACE}/.env` (0600), que
  `comfyui.sh` carga **después** de `/etc/environment`. Ese último lo regenera Vast en cada
  arranque desde el entorno del contenedor y se lleva la bandera consigo:

  ```bash
  # /workspace/.env  (solo esta línea; respetar las comillas simples)
  COMFYUI_ARGS='--disable-auto-launch --enable-cors-header --enable-manager --port 18188'
  ```

  Verificado: quitando la bandera de `/etc/environment` y reiniciando, el proceso sigue
  arrancando con `--enable-manager`.
- `--enable-manager` es lo que lo carga al arrancar: sin la bandera no aparece el botón.
- Al abrir o encolar un flujo con nodos desconocidos sale el aviso con **Install all**:
  pulsarlo instala todo lo que falta. Después, reiniciar ComfyUI y comprobar que cada clase
  devuelve `200`:

  ```bash
  $SSH 'for n in <Clase1> <Clase2>; do printf "%s: " "$n"; \
    curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:18188/object_info/$n; done'
  ```

- Si el flujo falla y todas sus clases responden `200`, el problema **no** son los nodos:
  revisar pesos, nombres de archivo y `lora_name` (§8).

### 5.4 Fase 1 — Mínimo viable (bloqueante)

Meta: **`agil_solo` generando de verdad desde Telegram**. Nada de descargas completas
hasta que esto pase.

1. **ComfyUI base.** Ya quedó asegurada en §5.3. `agil_solo` solo usa nodos core
   (`UNETLoader`/`CLIPLoader`/`VAELoader`/`KSampler`); la excepción es `t4`, que usa GGUF
   y necesita `ComfyUI-GGUF` con el parche `krea2`. No recrear la instancia si falta la
   base: se instala en §5.3.
2. **Copiar descargador, tokens y shim** (sin descargar todavía):

   ```bash
   cd /home/ubuntu/comfy-colab
   ./provision_vast.sh <HOST> <SSH_PORT>     # sin --download: inventario + copia + Manager
   ```

   **En instalación limpia, omitir este paso.** La fase 0.7 ya copió `descargar_local.py`,
   `secrets.env`, `sitecustomize.py` y los perfiles, e instaló los nodos.
   `provision_vast.sh` aborta si no encuentra ComfyUI y, si se ejecuta después, duplicaría
   el Manager (pip + nodo git). No mezclar las dos vías.

3. **Pesos mínimos** — solo los 3 archivos que referencia `agil_solo` tras aplicar el
   perfil. Todos son HF sin token:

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

   Quedan: el UNET del perfil (`krea2_turbo_bf16` en `a100`,
   `krea2_turbo_fp8_scaled` en `l4` y `t4`), el TE
   `qwen3vl_4b_{bf16|fp8_scaled}.safetensors` y `vae/qwen_image_vae.safetensors`.
4. **Perfiles al box (siempre) y nodo solo si `t4`**. La fase 2 necesita `profiles.py` +
   `profiles/` en el box; en `t4` además se aplica el parche GGUF. `descargar_local.py`
   lee esos perfiles por `--perfiles`:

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

   Pasar `--perfil <PERFIL>` siempre es seguro: solo `t4` declara `node_patches` (el parche
   GGUF); en `a100`/`l4` no hay nada que parchear. **En instalación limpia los nodos y los
   perfiles ya están** (fase 0.7): este bloque es idempotente y se puede omitir.

5. **Flujo**: copiar **solo** `agil_solo.json`, nombrado por `_meta.id`:

   ```bash
   cd /home/ubuntu/repos/grokV2
   scp -P <SSH_PORT> src/grokbot/providers/comfyui/workflows/templates/agil_solo.json \
     root@<HOST>:/workspace/ComfyUI/user/default/api_workflows/agil_solo.json
   ```

6. **Arrancar el box y comprobar salud**:

   ```bash
   # Imagen con ComfyUI:
   $SSH 'supervisorctl restart comfyui'
   # Instalación limpia (creado por la fase 0.7; usa supervisor si existe, si no nohup):
   $SSH 'comfyui-restart'

   $SSH 'curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:18188/system_stats'  # 200
   $SSH 'tail -200 /var/log/portal/comfyui.log | grep -iE "IMPORT FAILED|Traceback"'   # vacío
   $SSH 'curl -s http://127.0.0.1:18188/object_info/CLIPLoader | grep -o "\"krea2\""' # debe salir "krea2"
   ```

7. **Túnel y bot**: fijar las coordenadas (§6) y `COMFYUI_PERFIL=<PERFIL>` en
   `/home/ubuntu/stacks/grokv2/app.env` (config del contenedor, no el `.env` del repo), sin
   volcar el archivo; recrear el contenedor para que relea el `env_file`:
   `/home/ubuntu/stacks/scripts/stackctl up grokv2 bot --yes` (con aprobación del usuario).
   Comprobar `curl -s http://127.0.0.1:18188/system_stats` desde la máquina del bot.
8. **Prueba real**: un prompt de texto con `agil_solo` desde Telegram. La fase 1 se
   cierra solo si la imagen llega y los logs del bot
   (`/home/ubuntu/stacks/scripts/stackctl logs grokv2 bot`) dicen
   `Loaded ComfyUI workflow agil_solo from remote`.

Si algo falla, se arregla **antes** de la fase 2; la descarga completa no se lanza "por
si acaso". Mientras corre la fase 2, los demás flujos del menú fallarán: el único
garantizado es `agil_solo`.

### 5.5 Fase 2 — El resto, en segundo plano

Solo con la fase 1 cerrada. Descarga el perfil completo (pesos restantes + nodos):

```bash
cd /home/ubuntu/repos/grokV2
$SSH 'cd /root && setsid nohup python3 -u descargar_local.py /workspace/ComfyUI \
  --perfil <PERFIL> --perfiles /root/comfy_profiles/profiles.py \
  --python /venv/main/bin/python > /root/descarga.log 2>&1 < /dev/null & \
  echo "PID=$! log=/root/descarga.log"'

$SSH 'tail -f /root/descarga.log'      # seguimiento
```

Al terminar:

```bash
# Imagen con ComfyUI:
$SSH 'supervisorctl restart comfyui'   # cargar nodos nuevos
# Instalación limpia (supervisor o nohup, lo resuelve el wrapper):
$SSH 'comfyui-restart'

scripts/provision_vast_box.sh --only verify
```

`descargar_local.py` salta por tamaño lo ya presente: los 3 pesos de la fase 1 no se
re-descargan. El reinicio de ComfyUI para cargar nodos va al final, no a mitad de la
descarga.

> `provision_vast.sh --download` lanza el mismo `descargar_local.py` pero **sin**
> `--perfiles`: en un box sin `/home/ubuntu/repos/grokV2` falla. En ese caso usar el
> comando directo de arriba.

### Camino completo (reconstruir el box desde el repo)

```bash
cd /home/ubuntu/repos/grokV2

scripts/provision_vast_box.sh                     # todo
scripts/provision_vast_box.sh --only verify       # solo reporta
scripts/provision_vast_box.sh --skip models       # sin descargas grandes
scripts/provision_vast_box.sh --only env,links
CIVITAI_TOKEN=... scripts/provision_vast_box.sh   # necesario para Civitai
```

Fases: `preflight → env → nodes → models → links → workflows → restart → verify`.
Lee `COMFYUI_HOST`/`COMFYUI_PORT` de `.env` (o `--host`/`--port`).

> El manifiesto de pesos de `provision_vast_box.sh` es histórico y **no** conoce los
> perfiles `a100/l4/t4`. Úsalo para infraestructura (`--skip models --only ...`) y deja
> los pesos al flujo por perfil de §5.4–5.5. Su `preflight` **exige** que ComfyUI ya
> exista: en una imagen limpia, ejecutarlo solo después de §5.3.

Detalle completo, rutas y gotchas: `references/vast.md`.

## 6. Conexión con el bot

El bot **nunca** expone ComfyUI a Internet. Abre un **túnel SSH local-forward** y habla
por loopback con la API nativa (REST + WebSocket):

```
Telegram → use case → registry → ComfyUIProvider
                                    └─ SshLocalForward.ensure()
                                         ssh -N -L 127.0.0.1:<local>:127.0.0.1:<remote> root@host
                                         └─ ComfyApiClient http://127.0.0.1:<local>
```

### Variables según destino

| Variable | Colab (actual) | Vast |
|---|---|---|
| `COMFYUI_HOST` | `colab-comfy` (alias SSH) | IP/host de la instancia |
| `COMFYUI_PORT` | `22` | puerto SSH de la instancia |
| `COMFYUI_REMOTE_PORT` | `8188` | `18188` |
| `COMFYUI_TUNNEL_LOCAL_PORT` | `0` (efímero) | `0` (o `18188`) |
| `COMFYUI_WORKFLOW_SOURCE` | `embed` | `remote` (o `embed` si se prefiere) |
| `COMFYUI_WORKFLOWS_DIR` | `/content/drive/MyDrive/ComfyUI/user/default/api_workflows` | `/workspace/ComfyUI/user/default/api_workflows` |
| `COMFYUI_WORKFLOW_CACHE_TTL` | `45` | `45` |
| `COMFYUI_PERFIL` | `auto` | `auto` |

**El bot corre en Docker, no en systemd.** El servicio de usuario `grok-bot.service` y el
wrapper `grokbot` están retirados (`inactive`/`disabled`): `grokbot status` puede decir
«detenido» con el bot real vivo. La configuración del contenedor está en
`/home/ubuntu/stacks/grokv2/app.env` (**no** en el `.env` del repo, que queda para scripts del
host como el puente de alertas); `app.env` y `secrets/` no se imprimen ni se citan. El bot no
recarga solo:

| Qué cambió | Dónde vive | Cómo se aplica (mutación: aprobación explícita) |
|---|---|---|
| `COMFYUI_*` / `COMFYUI_PERFIL` | `/home/ubuntu/stacks/grokv2/app.env` | `stackctl up grokv2 bot --yes` (recrea y relee `env_file`; `restart` no lo relee) |
| Código, `templates/` (`embed`), `profiles/` | imagen `grokv2-bot` | `deploy.sh grokv2` (reconstruye y redespliega) |
| Flujo en `remote` | `<workflows_dir>/<id>.json` en el box | copiar al box; esperar TTL (45 s) |
| Solo reiniciar el proceso (misma imagen y env) | — | `stackctl restart grokv2 bot --yes` |

```bash
STACKCTL=/home/ubuntu/stacks/scripts/stackctl
$STACKCTL ps grokv2          # contenedor Up (healthy)
$STACKCTL health grokv2
$STACKCTL logs grokv2 bot    # logs del bot (sustituye al journal)
```

Cosas que distinguir:

- `stackctl restart` no recarga código ni `app.env`; `stackctl up -d` sí recrea al cambiar
  `env_file`; el código/templates nuevos solo entran con `deploy.sh grokv2`.
- Prohibido `docker compose down`, `down -v`, `docker rm -f` o `prune`.
- El contenedor usa `network_mode: host` para ver el túnel compartido `127.0.0.1:8188` que
  abre `colab-comfy` y reutilizarlo en **modo directo**. Si el túnel compartido está caído,
  el bot intentará abrir su propio `colab ssh` y puede chocar con HTTP 429 (§8).

- En Colab, el alias `colab-comfy` usa `~/.ssh/config` y `colab_ssh_proxy.sh`; el token
  del runtime caduca a la hora y se refresca con `refresh_runtime_token.py`.
- En Vast, el bot entra directo con `ssh -p <PORT> root@<HOST>` (`BatchMode=yes`): la
  clave debe funcionar sin interacción.
- Si `127.0.0.1:<local>` ya está abierto, el provider usa **modo directo** y no lanza otro SSH.

Detalle completo: `references/bot-connection.md`.

## 7. Verificación mínima

```bash
# Colab
colab-comfy status
curl -s http://127.0.0.1:8188/system_stats | python3 -m json.tool
curl -s http://127.0.0.1:8188/object_info/UNETLoader | head -c 300

# Vast
ssh -p <SSH_PORT> root@<HOST> 'supervisorctl status comfyui; \
  curl -s http://127.0.0.1:18188/system_stats | head -c 300'

# Vast con instalación limpia: stack y arranque
ssh -p <SSH_PORT> root@<HOST> '/venv/main/bin/python -c \
  "import torch; print(torch.__version__, torch.cuda.is_available())"; \
  test -f /workspace/ComfyUI/main.py && echo ComfyUI OK'

# Bot (contenedor Docker grokv2-bot; red del host → mismo loopback)
/home/ubuntu/stacks/scripts/stackctl ps grokv2
/home/ubuntu/stacks/scripts/stackctl health grokv2
/home/ubuntu/stacks/scripts/stackctl logs grokv2 bot   # buscar "grokbot listo ... Modo: polling"
# el contenedor alcanza el túnel compartido (misma red del host):
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8188/system_stats   # 200
.venv/bin/pytest -q          # suite completa, no solo el módulo tocado
```

Una generación real vale más que un `200`: manda un prompt de texto y, si el flujo es de
edición, una foto con caption.

**Puerta de la fase 1 (Vast):** no se considera desplegado hasta que una generación real
con `agil_solo` llega a Telegram y los logs del bot (`stackctl logs grokv2 bot`) registran
`Loaded ComfyUI workflow agil_solo from remote`. Un `200` en `/system_stats` solo prueba
que ComfyUI está vivo, no que el bot puede generar.

## 8. Diagnóstico rápido

| Síntoma | Causa probable | Qué hacer |
|---|---|---|
| `Endpoint not found (HTTP 404)` / `Session not found` | Token del runtime Colab caducado o sesión desregistrada | `refresh_runtime_token.py --config ... --session comfy --recover`; reconectar con `colab-comfy tunnel` |
| `Already-active SSH session (HTTP 429): another colab ssh is connected to this runtime` (en el bot o en `colab-comfy tunnel`) | El túnel anterior murió (p. ej. `Broken pipe`) y dejó un `sshd: root@notty` colgado en la VM; ocupa el único cupo SSH del runtime y el túnel compartido en `8188` está caído | No abrir otro `colab ssh`: entrar por `colab exec` (kernel) y matar el `sshd: root@notty` huérfano (`ps -eo pid,etime,args \| grep sshd`; `kill <PID>`), luego `colab-comfy tunnel` y verificar `curl http://127.0.0.1:8188/system_stats` = 200. El bot reutiliza `8188` en modo directo sin reiniciarse |
| El bot dice «ComfyUI no está disponible» | `COMFYUI_HOST` vacío o túnel caído | Revisar `COMFYUI_*` en `/home/ubuntu/stacks/grokv2/app.env` (sin volcar el archivo), `colab-comfy status`, `ss -tulpn \| grep 8188` |
| ComfyUI no responde tras arrancar | Arranque en frío (7–10 min desde Drive) | `colab-comfy logs`; esperar; no abrir otra sesión |
| `PREPARACION_INCOMPLETA=n` | Faltan pesos o tokens | Revisar `preparacion.log`, `secrets.env`; **no** abrir GPU a ciegas |
| El perfil no coincide | Colab entregó otra tarjeta | `COMFYUI_PERFIL=auto`; el cuaderno escribe `.perfil_activo` con la GPU real |
| Cambié un flujo y el bot usa el viejo | `embed`: el template viaja en la imagen y no se redesplegó; `remote`: no se desplegó al box | `embed`: `deploy.sh grokv2` (no basta `restart`); `remote`: copiar `<id>.json` por `_meta.id` al box y esperar TTL |
| `grokbot status` dice «detenido» pero el bot responde | El wrapper/systemd está retirado; el bot real es el contenedor | Usar `stackctl ps grokv2`, `stackctl health grokv2`, `stackctl logs grokv2 bot` |
| En Vast `python: not found` | SSH no interactivo no activa el venv | Usar `/venv/main/bin/python` |
| Falta `/workspace/ComfyUI/main.py` o `/venv/main`; `provision_vast.sh` aborta | Imagen Vast limpia, sin ComfyUI | **No recrear**: instalar con la fase 0.7 (`references/vast-clean-install.md`) |
| `torch` no importa / `CUDA error: no kernel image` | Wheel CUDA más nueva que el driver | Driver ≥ 580.65 para `cu130`; si no, `cu128` (fase 0.7) |
| `--enable-manager` «ignorado» o aparecen dos Managers | Se dudó entre el paquete pip y el nodo git | Desde Manager 3.x el pip **sustituye** al nodo: dejar el pip con `--enable-manager` (§5.3.2) y reiniciar |
| ComfyUI avisa de nodos faltantes y ofrece «Install all» | El flujo usa clases no instaladas | Pulsar **Install all** (Manager pip, §5.3.2); luego reiniciar y comprobar `object_info/<Clase>` = 200 |
| Un custom node nuevo no carga | ComfyUI no se reinició | `supervisorctl restart comfyui` |
| El auto-off corta una generación | Límite de 2 h | `colab-comfy ampliar 1h` (no reinicia nada) |
| Workflow remoto «funciona» pero ignora el box | El archivo no se llama por `_meta.id`; cayó a embed sin fallar | Renombrar a `<id>.json`; los logs sanos (`stackctl logs grokv2 bot`) dicen `Loaded ... from remote` |
| Manager: «A security error has occurred. Please check the terminal logs» al instalar | Manager nace con `allow_git_url_install = False` (y `allow_pip_install = False`) | §5.3.1: parar, poner ambos en `True`, arrancar; el `POST` de prueba debe dar `400` (3.x) o `405` (4.x), nunca `403`/`404` |
| El flag del Manager «no hace efecto» tras editarlo | Los flags se leen **solo al arrancar** y `config.ini` nace en el primer arranque | Editar con ComfyUI **parado** y volver a arrancarlo; comprobar la ruta `user/__manager/config.ini` |

## 9. Reglas duras

1. **Nunca** imprimir, commitear ni pegar `secrets.env`, `sessions.json`, tokens, IPs o
   puertos SSH en docs/commits. Las coordenadas de Vast rotan al recrear la instancia. La
   **única excepción** es `/home/ubuntu/comfy-colab/instancia_actual.txt`: registro local,
   `0600`, gitignored, nunca versionado ni citado en la conversación. Tampoco se leen, imprimen
   ni citan completos `/home/ubuntu/stacks/grokv2/app.env`, su `.env` ni `secrets/`: editar o
   consultar solo las claves necesarias.
2. **No** editar a mano `Untitled0.ipynb` ni `preparar_modelos.py`: son generados por
   `actualizar_cuaderno.py` desde `profiles/` del repo. Editar el generador o el perfil.
3. **No** abrir un segundo `colab ssh` con una sesión viva: puede dar 429 y tumbar la
   sesión. El bot (`grokv2-bot`, red del host) solo usa el túnel compartido ya abierto en
   `127.0.0.1:8188` (modo directo). Si ese túnel está caído, el bot intenta abrir el suyo y
   choca con el 429; primero restaurar el túnel compartido (§8).
4. **No** leer ni tocar `data/` ni `tmp/` del bot sin que el usuario lo pida (regla dura 2
   de `AGENTS.md`).
5. **No** purgar paquetes `nvidia-*` en Vast: cu12/cu13 comparten rutas y se rompe torch.
   Si se toca, reinstalar el set cu13 y verificar `ldd ... | grep -c "not found"` = 0.
6. **El bot es el contenedor Docker `grokv2-bot`** (stack `/home/ubuntu/stacks/grokv2`),
   no `grok-bot.service` ni el wrapper `grokbot` (retirados). Aplicar cambios con la vía
   correcta y **aprobación explícita del usuario** (es producción): `app.env` →
   `stackctl up grokv2 bot --yes`; código/templates `embed`/perfiles → `deploy.sh grokv2`;
   reinicio simple → `stackctl restart grokv2 bot --yes`. Nunca `docker compose down` ni
   `prune`, y nunca levantar el servicio systemd junto al contenedor (doble polling 409 /
   doble sesión Colab 429).
7. Un cambio de flujo va por `comfy-add-flow`; uno de calidad, por
   `comfyui-hyperrealism-krea2`. Esta skill no redefine grafos.
8. **Vast por fases**: prohibido lanzar `--download` o una descarga completa antes de
   medir GPU, disco y velocidad (§5.1), elegir perfil (§5.2), asegurar la base de ComfyUI
   (§5.3) y cerrar `agil_solo` de punta a punta (§5.4). El resto va en segundo plano (§5.5).
9. **No asumir que la imagen Vast trae ComfyUI.** Comprobar `/workspace/ComfyUI/main.py` y
   `/venv/main/bin/python` al inicio. Si faltan, instalar desde cero con
   `references/vast-clean-install.md`; no recrear la instancia solo por esto y no mezclar
   la instalación limpia con `provision_vast.sh`.
10. **Colab no cambia**: esta política por fases y la instalación limpia son solo para
    Vast. Colab sigue con `references/colab.md` y su arranque CPU→GPU.
11. **La instancia se registra una vez.** Antes de pedir host/puerto, lee
    `instancia_actual.txt` (§0). Solo se pide si no existe o si el usuario envía otra
    dirección; un cambio de `host:puerto` se trata como instancia nueva y la anterior pasa
    al historial.
12. **El Manager se deja instalable y con «Install all»** (§5.3.1 y §5.3.2). Todo box nuevo
    nace con `allow_git_url_install = False` en `user/__manager/config.ini`, así que
    cualquier *Install* desde la UI falla con «A security error has occurred». No se
    entrega un box sin haber abierto esa puerta (con `--listen 127.0.0.1`) y verificado
    con el `POST` (400 en 3.x, 405 en 4.x). El Manager activo es el del **paquete pip** con
    `--enable-manager`: sustituye al nodo y habilita el botón **«Install all»** del aviso
    de nodos faltantes.
13. **Calidad máxima primero; nunca degradar por precaución.** Se despliega y se elige
    variante con la **mayor calidad que la máquina pueda ejecutar**, aunque quede al límite
    de VRAM. Bajar de cuantización, recortar pasos o caer a GGUF solo **después de medir**
    que la variante máxima no se sostiene (OOM reproducible o tiempo inservible), y dejando
    el número que lo justifica. Si el hardware hace imposible una pieza concreta (nvfp4
    exige sm_100), se sustituye **esa pieza**, no todo el stack. Un flujo que corre pero
    entrega baja calidad no cuenta como desplegado.

## 10. Referencias

- `references/colab.md` — despliegue Colab completo (fases, cuaderno, perfiles, rutas).
- `references/instancia.md` — registro local de la instancia: formato, sondas, rotación y
  consistencia con la config del bot (`/home/ubuntu/stacks/grokv2/app.env`).
- `references/vast.md` — despliegue Vast por fases, provisión rápida y reconstrucción completa.
- `references/vast-clean-install.md` — instalación de ComfyUI desde cero en una imagen Vast
  limpia: sistema, venv, torch, ComfyUI, nodos, supervisor y verificación.
- `references/bot-connection.md` — túnel, variables, `embed` vs `remote`, perfiles y errores.
- Docs del repo: `docs/CONTENEDORES.md` (operación del bot en Docker: stack, secretos,
  `stackctl`, despliegue y rollback), `docs/comfyui/INVENTARIO_BOX_COLAB.md`,
  `docs/comfyui/INVENTARIO_BOX_VAST.md`, `docs/comfyui/AVANCE_VAST_HTTP.md`,
  `docs/comfyui/PERFILES_GPU.md`.
