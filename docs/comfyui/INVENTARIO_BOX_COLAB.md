# Inventario de ComfyUI en el box actual — Google Colab + A100 80 GB

> **Estado:** 2026-10-25. El bot **ya no corre contra Vast**: desde el 2026-10-24 usa una
> sesión de **Google Colab** con **A100-SXM4-80GB**. Este documento es la foto del runtime
> actual. La receta histórica del box Vast sigue en
> [INVENTARIO_BOX_VAST.md](./INVENTARIO_BOX_VAST.md) y **no** describe el entorno actual.
>
> **Nota 2026-11-07:** es una foto histórica. Los templates del repo ya no usan bf16
> (todo el set Krea comparte `krea2_turbo_fp8_scaled` + `qwen3vl_4b_fp8_scaled`) y los
> flujos Dirty\* están retirados. Ver `PRODUCT_STATUS.md` §2 y
> [AUDITORIA_FLUJOS_5000ADA.md](./AUDITORIA_FLUJOS_5000ADA.md).
>
> **Nota 2026-12-29:** se retiran los flujos HQ (`agil_solo_hq`, `agil_moody_hq`,
> `agil_edit_hq`) y `agil_edit_nsfw`, con sus pesos (`seedvr2_7b_int8_convrot`,
> `seedvr2_ema_vae_fp16`, `Krea2-realism-V2`, `Qwen-Rapid-AIO-NSFW-v23`). Las plantillas
> activas vuelven a usar nombres bf16 canónicos; las tablas de este inventario quedan
> como registro histórico.

## 1. Conexión del bot (contrato)

El bot no expone ComfyUI a Internet: abre un **túnel SSH local-forward** y entra por
loopback.

| Clave (.env) | Valor actual | Nota |
|---|---|---|
| `COMFYUI_HOST` | `colab-comfy` | Alias de `~/.ssh/config`; host vacío = provider deshabilitado |
| `COMFYUI_PORT` | `22` | Puerto SSH del alias |
| `COMFYUI_REMOTE_PORT` | `8188` | ComfyUI escucha en `127.0.0.1:8188` dentro de la VM |
| `COMFYUI_TUNNEL_LOCAL_PORT` | `0` | Puerto local efímero; el bot publica `127.0.0.1:<libre>` |
| `COMFYUI_WORKFLOW_SOURCE` | `embed` | **Fuente de verdad: `workflows/templates/` del repo** |
| `COMFYUI_WORKFLOWS_DIR` | `/content/drive/MyDrive/ComfyUI/user/default/api_workflows` | Solo para la UI de ComfyUI; el bot no lo lee en `embed` |
| `COMFYUI_WORKFLOW_CACHE_TTL` | `45` | Segundos |

El alias SSH está en `~/.ssh/config`:

```
Host colab-comfy
    HostName colab-runtime
    User root
    IdentityFile ~/.ssh/id_ed25519
    IdentitiesOnly yes
    ProxyCommand /home/ubuntu/.local/bin/colab --config /home/ubuntu/comfy-colab/sessions.json \
        ssh --proxy-mode -s comfy -i ~/.ssh/id_ed25519
    ServerAliveInterval 25
    ServerAliveCountMax 3
```

El túnel vivo observado el 2026-10-25:

```
ssh -N -L 127.0.0.1:8188:127.0.0.1:8188 \
    -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3 \
    root@colab-comfy
```

- ComfyUI escucha **solo en loopback** (`--listen 127.0.0.1 --port 8188`).
- El puerto local `8188` de esta máquina queda ocupado por el túnel. Si se cae, el bot
  reintenta; el helper `~/bin/colab-comfy tunnel` lo vuelve a abrir (ver §7).
- El provider del bot usa **modo directo** cuando `127.0.0.1:8188` ya está abierto
  (`ComfyUI port 8188 is already open locally; using direct connection`): no lanza otro
  SSH. Con el túnel vivo, el alias CLI roto **no** bloquea al bot; solo afecta a
  reconectar si el túnel se cae.

## 2. ComfyUI

| | |
|---|---|
| ComfyUI | **0.42.0** |
| Frontend | `comfyui-frontend-package` 1.57.1 |
| Python | 3.13.16 |
| PyTorch | **2.11.0+cu130** |
| `comfy-kitchen` | 0.2.40 |
| GPU | **NVIDIA A100-SXM4-80GB** (VRAM total ~85.09 GB; ~50.4 GB libres con modelos cargados) |
| Shape | High-RAM (~179 GB de RAM) |

Arranque observado (`/system_stats.argv`):

```
main.py --listen 127.0.0.1 --port 8188 --enable-compress-response-body \
  --base-directory /content/drive/MyDrive/ComfyUI \
  --temp-directory /content/comfy_local \
  --database-url sqlite:////content/comfy_local/comfyui.db
```

- **Base de datos, modelos y workflows viven en Google Drive** (`/content/drive/MyDrive/ComfyUI`).
- Temporales/DB de la sesión viven en `/content/comfy_local` (se pierden al recrear la VM).
- No hay `--use-sage-attention` en el arranque actual; si se prueba, hacer A/B de calidad.

## 3. Stack de software

| Paquete | Versión |
|---|---|
| ComfyUI | 0.42.0 |
| Python | 3.13.16 |
| torch / torchvision / torchaudio | 2.11.0+cu130 / 0.26.0+cu130 / 2.11.0+cu130 |
| Runtime CUDA (torch) | 13.0 |
| `comfy-kitchen` | 0.2.40 |
| `comfyui-frontend-package` | 1.57.1 |
| `comfyui-workflow-templates` | 0.11.96 |

Verificación rápida:

```bash
curl -s http://127.0.0.1:8188/system_stats | python3 -m json.tool
```

## 4. Custom nodes

El cuaderno `~/comfy-colab/Untitled0.ipynb` instala en Drive:

| Pack | Aporta |
|---|---|
| `ComfyUI-Manager` | Gestión de nodos |
| `ComfyUI-GGUF` | UNET/CLIP `.gguf` |
| `ComfyUI-Krea2-NAG` (`0afb38d`) | `Krea2NormalizedAttentionGuidance`, `Krea2EditNormalizedAttentionGuidance` |
| `comfyui-krea2edit` (`13ef60f`, v2.0.0) | `Krea2EditModelPatch`, `Krea2EditGroundedEncode`, `ref_position`/`ref_position_a` |
| `rgthree-comfy` | Utilidades de canvas |

Verificado por API el 2026-10-25: las 4 clases de Krea2/NAG, `SeedNode`,
`ResolutionSelector`, `ConditioningConcat`, `EmptySD3LatentImage`, `ImageScaleBy`,
`VAEEncode`/`VAEDecode`, `UnetLoaderGGUF` y `CheckpointLoaderSimple` están cargadas.

## 5. Pesos instalados (Google Drive)

Listado real (`GET /models/...`), **revisado 2026-10-30** tras recrear la VM (los nombres
bf16 volvieron a descargarse ese día; ver §6.2):

| Carpeta | Archivos |
|---|---|
| `diffusion_models/` | `Moody-Krea-Mix-v4.1G_00001__clean_nvfp4.safetensors`, `Moody-Krea-Mix-v7_00002__clean_fp8.safetensors`, `krea2_turbo_bf16.safetensors`, `krea2_turbo_fp8_scaled.safetensors`, `krea2SATDirtyRealism_uncut_fp8.safetensors`, `z_image_turbo_bf16.safetensors`, `qwen_image_edit_2509_fp8_e4m3fn.safetensors`, `qwen_image_edit_2511_fp8mixed.safetensors`, `qwen-image-2.1-UC-fp8.safetensors`, `qwen_image_2.1_int8_convrot.safetensors`, `moss_image_sft_bf16.safetensors`, `moss_image_sft_int8_convrot.safetensors`, `ernie-image-turbo.safetensors`, `wan2.2_ti2v_5B_fp16.safetensors`, `turbo.safetensors`, **`seedvr2_7b_int8_convrot.safetensors`** |
| `text_encoders/` | `qwen3vl_4b_bf16.safetensors`, `qwen3vl_4b_fp8_scaled.safetensors`, `qwen_3_4b.safetensors`, `qwen_2.5_vl_7b_fp8_scaled.safetensors`, `umt5_xxl_fp8_e4m3fn_scaled.safetensors`, `qwen3.5_9b_*`, `ministral-3-3b` |
| `vae/` | `qwen_image_vae.safetensors`, `qwen_image_2.1_vae_bf16.safetensors`, `Wan2_1_VAE_fp32.safetensors`, `wan2.2_vae.safetensors`, `ae.safetensors`, **`seedvr2_ema_vae_fp16.safetensors`** |
| `loras/` | `grokstyle_krea2_v2.safetensors`, `Krea2NSFWV4.safetensors`, `Krea2-realism-V2.safetensors`, `Qwen-Image-Edit-2509-Lightning-4steps-V1.0-bf16.safetensors`, `Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors`, `krea2_identity_edit_v2.safetensors`, `krea2_general_edit_v2.safetensors` |

**Instalados el 2026-10-25** (descargados en la VM con
`comfyui-workflow-models-downloader`; los flujos HQ corren):

- `diffusion_models/krea2SATDirtyRealism_uncut_fp8.safetensors` — checkpoint Dirty
  (Civitai 2796522 / version 3372523; 13.14 GB).
- `loras/krea2_identity_edit_v2.safetensors` — LoRA que **habilita la edición**
  sobre Krea 2 (Hugging Face `conradlocke/krea2-identity-edit`; 1.83 GB). Es la que
  hornea `agil_solo_edit` desde el 2026-11-16 (antes se usaba `v1_2` en `krea2/`).

## 6. Flujos: bloque HQ (menú activo)

El `COMFYUI_FLOWS` registra **20** ids; el menú de Telegram oculta 9 y muestra **11**
(Ágil solo, Ágil Solo Edit, **Ágil Edit General**, Ágil Edit NSFW (Qwen), Ágil Moody, Ágil
Moody Edit, tres `*_hq`, MiniMax H3 Video y MiniMax H3 Imagen; el hermano T2I de imagen
queda oculto y se usa en automático) en el perfil `a100` desde el 2026-11-30. **Ágil Edit
General** usa `krea2_general_edit_v2` (ref_boost 4, 8 pasos) para fondos/objetos/ropa;
**Ágil Moody Edit** es un clon de Ágil Solo Edit con el UNET de Moody v7 (en `t4` usa el
GGUF Q4_0 y por eso ese perfil declara el parche `krea2` de ComfyUI-GGUF). Los tres flujos
de edición usan `comfyui-krea2edit` v2.0.0, `euler/simple`, `ref_position: aligned` y
`target_latent` cableado. El tuning **candid** del 2026-10-25 vive en
`src/grokbot/providers/comfyui/workflows/templates/*_hq.json` y, como el bot está en
`COMFYUI_WORKFLOW_SOURCE=embed`, **aplica sin desplegar nada al box**. El resolver cachea
los flujos embebidos por proceso (`_flows_cached`): tras editar un template hay que
**reiniciar el bot** para que recargue.

| Flujo | Modelo / LoRA | Muestreo | Resolución | Corre en Colab |
|---|---|---|---|---|
| `agil_solo_edit` | Krea2 Turbo + `krea2_identity_edit_v2` 1.0 (sin estilo ni NSFW) | er_sde/simple · 10 pasos · cfg 1 | 9:16 @ 1.0 MP (ResolutionSelector) | ✅ |
| `agil_edit_nsfw` | Qwen-Rapid-AIO-NSFW v23 (checkpoint all-in-one) | euler/simple · 4 pasos · cfg 1 | según foto (FluxKontextImageScale) | ✅ si el checkpoint está en Drive |
| `agil_solo_hq` | Krea2 Turbo bf16, sin LoRA | euler/simple · 8 pasos · cfg 1 | 1024×1792 (1.83 MP) | ✅ |
| `agil_moody_hq` | Moody v7 fp8 + `Krea2-realism-V2` 1.0/1.0 + `Krea2NSFWV4` 1.0 (model-only) | er_sde/simple · 8 pasos · cfg 1 | 9:16 @ 2.0 MP | ✅ (excepción estilística) |
| `agil_edit_hq` | Qwen-Image-Edit-2511 fp8mixed, Lightning **apagado** + negativo anti-plástico, y **SeedVR2 7B int8 ×2** al final | euler/simple · 40 pasos · cfg 3.0 → SeedVR2 1 paso (`lab`) | 1 MP (FluxKontextImageScale) → ~4 MP | ✅ (208,7 s en frío, seed 4242) |

`grok_style_hq`, `agil_nsfw_hq`, `grok_edit_hq` y `grok_edit` se retiraron el 2026-11-16
(templates en `_disabled/`; sus mediciones quedan como histórico). `agil_edit_qwen` (Ágil
Edit base, 2511 fp8mixed + Lightning 4 pasos) también se retiró; la edición HQ sigue en
`agil_edit_hq`, con `_meta.timeout` 900 s porque la primera pasada en frío tarda 456–585 s
(ver §6.2). `agil_edit_nsfw` volvió el 2026-11-20 como «Ágil Edit NSFW (Qwen)» junto a
`agil_solo_edit`; necesita `checkpoints/Qwen-Rapid-AIO-NSFW-v23.safetensors` (26,48 GB),
que los perfiles `a100`/`l4` vuelven a declarar en `weights` y `provision_vast_box.sh`
lista en `MANUAL_WEIGHTS`.

**MiniMax H3 Imagen NSFW (2026-11-27):** los dos flujos de imagen
(`minimax_h3_image`/`minimax_h3_t2i`) usan el text encoder **heretic/uncensored**
`text_encoders/qwen3vl_32b_heretic_minimax_h3_nvfp4.safetensors` (HF
`Momoking/Qwen3-VL-32B-Heretic-MiniMax-H3-NVFP4`, 15,68 GB). El LoRA
`loras/CROWN_MiniMax_H3_Image_Douyin_Chunyu_Yujie_V1_r16_slim.safetensors` (Civitai
model 3047887 / version 3465545, 155,1 MB, trigger `dy_chunyu_yujie`) queda
**instalado en el box pero no horneado**: aparece en el catálogo de `/config` → 🎨
LoRAs y se apila por flujo (strength ajustable; 0.85 recomendado), así el template
base queda solo con el modelo. El video (`minimax_h3_i2v`) conserva el encoder
alineado original.

El PE de los dos flujos es
`text_encoders/p-h3-image_prompt_upsampler_heretic_w4a8.safetensors` (HF
`DeepNeuralNerd/Minimax_H3_Image_Prompt_Upsampler_Uncensored_Heretic`, 7,46 GB,
Apache-2.0; upsampler Qwen3.5-9B heretic, refusals 95/100 → 6/100, KL 0,0069).
Sustituye al `qwen3.5_9b_w4a8_gptq` oficial. Los prompts del PE (nodos 36 y 39)
llevan una **dirección erótica permanente** (adultos 25+, sin menores, personas
reales ni no consentimiento) y el toggle 🧠 Expansor de prompt sigue disponible.
Los perfiles `a100`/`l4`, `preparar_modelos.py` y `scripts/provision_vast_box.sh`
declaran y descargan el PE heretic, el TE heretic y CROWN. **Civitai va por curl**
(2026-11-30): `b2.civitai.com` responde `403` a aria2 en algunos archivos —pasó con
`grokstyle_krea2_v2.safetensors`, que quedó fuera de la sesión— aunque se use una sola
conexión (`-x1 -s1`); curl sigue la redirección firmada y lo baja con `200`. HF sigue
por aria2 multi-conexión. `descargar_local.py` (Vast) reintenta hasta 3 veces para cubrir
los `403` transitorios del CDN.
Los pesos van al `models/` **activo** del runtime (`/content/ComfyUI_data/models/`, no
`/content/ComfyUI/models/`): ese runtime arranca con `--base-directory`. En el box
actual no está instalado el nodo downloader; se descargaron por SSH con `aria2c`/`curl`.
`loras/grokstyle_krea2_v2.safetensors` (228.587.784 bytes) se instaló en el box activo el
2026-11-30 y ya aparece en `GET /models/loras`.

Notas de diseño:

- **`grok_style_hq`** usa un `SeedNode` compartido (nodo `200`) por los dos KSamplers, así
  el resultado de dos pasadas es reproducible. Antes cada pasada recibía una seed aleatoria
  distinta.
- **Dirty HQ** lleva el negativo de piel en el nodo 5
  (`airbrushed skin, plastic skin, waxy skin, beauty filter, retouched, studio lighting,
  glossy skin, cgi, …`). Con `cfg 2.0` el negativo sí actúa.
- En los flujos Turbo a **cfg 1** el negative prompt **no tiene efecto**; la textura de piel
  se pide en positivo (`visible pores, natural skin shine, no retouching`).
- `dirty_edit_hq` usa el mismo negativo en el `Krea2EditGroundedEncode` de la rama negativa
  (nodo 9). Es un A/B pendiente: si la edición se resiste, dejar ese prompt vacío.
- `agil_moody_hq` se resincronizó el 2026-10-25 con el grafo que el dueño corre en el
  navegador: Moody v7 fp8 + `Krea2-realism-V2` 1.0/1.0 + `Krea2NSFWV4` 1.0, `er_sde`/simple
  a 8 pasos, y se subió la resolución del navegador (896×1600) a 9:16 @ 2.0 MP. Es el flujo
  "moody/cine", no el candid.

### 6.1 Smoke test (2026-10-25)

Ejecutado por la API contra el túnel vivo, con prompt candid y seed fijo:

| Flujo | Resultado | Tiempo | Output |
|---|---|---|---|
| `grok_style_hq` | ✅ `success` | 33.7 s | `grokbot/comfyui_00107_.png` |
| `agil_solo_hq` | ✅ `success` | 12.5 s | `grokbot/comfyui_00108_.png` |
| `agil_nsfw_hq` | ✅ `success` | 12.4 s | `grokbot/comfyui_00109_.png` |
| `agil_moody_hq` | ✅ `success` | 29.8 s | `grokbot/comfyui_00110_.png` |
| `dirty_realism_hq` | ✅ `success` | 93.4 s (frío) / 23.5 s (caliente) | `grokbot/dirty_realism_00003_.png` / `00004` |
| `grok_edit_hq` | ✅ `success` | 54.7 s (frío) / 30.1 s (caliente) | `grokbot/comfyui_00114_.png` / `00115` |
| `dirty_edit_hq` | ✅ `success` | 67.3 s (frío) / 52.9 s (caliente) | `grokbot/dirty_edit_00001_.png` / `00002` |

Los tiempos "frío" incluyen la carga de 13.14 GB del checkpoint Dirty desde Drive; los
"caliente" son una segunda ejecución con seed nueva. Los PNG quedaron en el `output/` de
Drive (`grokbot/`); se pueden borrar desde la UI o Drive. Los dos flujos de edición se
probaron subiendo `grok_style_hq` como `source.png` y la instrucción
"Change her t-shirt to a red raincoat.".

La tabla de arriba es del baseline A. El default elegido el 2026-10-25 es **B**: smoke
con seed 88888: `dirty_realism_hq` 19.8 s (10/cfg 1.0) y `grok_style_hq` 33.7 s
(refine 0.25).

### 6.2 A/B candid (2026-10-25, seed 77777)

Mismo prompt, seed fijo y resolución comparable. Salidas en `/tmp/ab/` (local) y
`grokbot/ab_*` (Drive); contact sheets al 100% en `/tmp/ab/*_ab.png`.

- **Dirty:** A (12 pasos/cfg 2.0) 23.6 s; B (10/cfg 1.0) 11.1 s; C (20/cfg 3.0) 37.4 s.
  A y B quedan casi iguales en textura (high-pass medio/RMS 4.89/7.99 vs 4.92/7.91);
  B es más suave y ~2× más rápido; C sube contraste/rojez y high-pass (5.46/9.35) sin
  verse más "casero". **Default: B (elegido 2026-10-25 por textura más suave); A queda como referencia.**
- **Grok Style:** A (refine 0.18), B (0.25), C (sin refine). A/B casi idénticos
  (1.51/2.41); C es visiblemente más liso (1.32/2.22) y más "beauty". **Default: B (0.25,
  elegido 2026-10-25 por el suavizado mínimo); A queda como referencia.** Los tiempos de Grok no son comparables
  entre sí: ComfyUI reutilizó la primera pasada cacheada; la comparación de calidad sí
  es válida.
- Un solo seed/prompt: repetir con 2-3 seeds antes de cambiar el default.

### 6.3 A/B edición Qwen (2026-10-30, seed 4242)

Fuente: una salida de `agil_solo` (896×1600) con prompt de retrato y seed 77777. Instrucción
`Change her grey shirt to a deep red silk blouse.` en los cuatro brazos, misma seed.

| Brazo | Resultado | Tiempo | Nota |
|---|---|---|---|
| `agil_edit_qwen` 2509 fp8 + Lightning (4/cfg 1) | ✅ | 585,5 s (frío) | `edge_std` en el recorte 0,0536 |
| 2511 fp8mixed + Lightning (4/cfg 1) | ✅ | 456,3 s (frío) | `edge_std` 0,0594 |
| 2511 fp8mixed rama base (40/cfg 3) | ✅ | 82,9 s (caliente) | `edge_std` 0,0673 — el más texturado |
| 2511 base 40 + SeedVR2 ×2 | ✅ | 208,7 s (frío) | salida 1504×2784; RMSE 1,9 % vs 1 MP; `edge_std` 0,0867 al 100 % |

Conclusiones: **2511 ≥ 2509** en microtextura y el modelo nuevo conserva mejor identidad
(coincide con la ficha y con la medición previa del owner); la rama base a 40 pasos es la que
más detalle da; SeedVR2 ×2 **no inventa** (reducido a 1 MP se parece al original, RMSE 1,9 %)
y aporta detalle real al 100 %. El envoltorio de prompt probado («Photorealistic, natural skin
texture, visible pores, no retouching») **empeoró** la microtextura (0,0673 → 0,0648) y se
descartó.

### 6.4 Arranque en dos fases (CPU → GPU)

Desde 2026-11-10 `colab-comfy` no crea la VM de GPU para verificar/descargar pesos. Antes de
abrir la tarjeta levanta una sesión **solo CPU** (`<sesión>-prep`): monta Drive y ejecuta
`preparar_modelos.py` (el mismo código de la celda 5 con `MODO_PREPARACION=1`, donde el perfil
sale de `PERFIL_PESOS` sin importar `torch`). Si no falta ningún peso **no instala `aria2`**;
si falta algo, lo instala y descarga ahí, sin gastar unidades de GPU. Al terminar cierra la
VM CPU y solo entonces crea la sesión GPU y corre el cuaderno.

Si la fase CPU deja `PREPARACION_INCOMPLETA` (Drive sin montar, token de Civitai ausente,
descarga fallida), el lanzador **aborta antes de abrir la GPU**; `--sin-preparar` fuerza el
comportamiento antiguo (verificar/descargar dentro de la GPU). Con la sesión GPU ya activa no
se repite la fase CPU; `--preparar` la reinicia para re-verificar. Detalle en
`~/comfy-colab/preparacion.log`.

### 6.5 Arranque en frío tras recrear la VM

Tras un reinicio del runtime, la primera pasada de un flujo que carga 20 GB desde Drive tarda
**7–10 min** (ComfyUI 0.43 los lee de Drive con `fast_disk=False`); las siguientes son
rápidas (la rama base de 2511: 79 s de muestreo). Por eso `agil_edit_qwen` lleva
`timeout: 900` y `agil_edit_hq` `timeout: 1200`. `colab-comfy status` + `curl /system_stats`
siguen siendo el chequeo previo a cualquier smoke.

## 7. Gotchas operativos

### 7.1 El alias `comfy` no está registrado en la CLI

El 2026-10-25, `colab --config /home/ubuntu/comfy-colab/sessions.json sessions` muestra la
sesión como `[?] gpu-a100-hm-euw4a0-7eczkl7gsedr` y `-s comfy` responde **"Session not
found"**. El keep-alive daemon ya no está vivo y no hay socket ControlMaster. El túnel
actual es un `ssh` suelto que sigue funcionando; **si se cae, `colab-comfy tunnel` no lo
podrá reconectar** hasta que la sesión vuelva a registrarse.

Opciones (elegir una, no editar `sessions.json` a mano):

1. Reiniciar el stack con `colab-comfy A100 --high-mem` (crea una sesión nueva y registra
   el alias; los modelos viven en Drive, así que no se pierden).
2. Investigar el estado de la CLI con `colab --config ... log` antes de recrear.
3. Mientras tanto, usar la API por el túnel vivo y evitar cerrarlo.
4. **Reutilizar la sesión sin recrearla** (lo que funcionó el 2026-10-25): reconstruir el
   `SessionState` desde la API en un config temporal y usar `colab exec` con ese config:

   ```python
   from colab_cli.common import state
   from colab_cli.state import SessionState, StateStore

   a = state.client.list_assignments()[0]
   s = SessionState(
       name="comfy",
       token=a.runtime_proxy_info.token,
       url=a.runtime_proxy_info.url,
       endpoint=a.endpoint,
       variant=a.variant.name,
       accelerator=a.accelerator.value,
       machine_shape=a.machine_shape.name,
   )
   StateStore("/tmp/colab_attach.json").add(s)
   ```

   Luego `colab --config /tmp/colab_attach.json exec -s comfy -f script.py`. El token de
   `runtime_proxy_info` dura ~1 h; si expira, repetir el paso. No toca el túnel vivo.

### 7.2 `colab ssh` directo devuelve 404

Intentar un segundo `ssh colab-comfy` puede responder
`[colab] Endpoint not found (HTTP 404): this runtime does not expose the /colab/ssh
endpoint`. El túnel HTTP existente sigue sano. No cerrar el túnel vivo para "probar" SSH.

### 7.3 El token de Civitai está hardcodeado en el cuaderno

`~/comfy-colab/Untitled0.ipynb` contiene un `CIVITAI_TOKEN` como valor por defecto en una
celda. El owner lo considera descartable (solo descargas, sin crédito), pero conviene
sacarlo del notebook y leerlo de `~/comfy-colab/secrets.env` (`CIVITAI_TOKEN`) para no
filtrarlo en capturas o commits. No pegar el token en docs, logs ni commits.

### 7.4 Descargar/reinstalar los pesos del bloque HQ

**Ejecutado el 2026-10-25** para instalar el checkpoint Dirty y la LoRA de identidad; se
conserva para reinstalar tras recrear la VM. La vía más simple es el nodo
**comfyui-workflow-models-downloader**, que ya
tiene `civitai_api_key` y `huggingface_token` guardados en su `settings.json`. Encolar por
HTTP a través del túnel (no hay que pasar tokens a mano):

```bash
curl -s -X POST http://127.0.0.1:8188/workflow-models/download-url \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://civitai.com/api/download/models/3372523?type=Model&format=SafeTensor",
       "filename":"krea2SATDirtyRealism_uncut_fp8.safetensors",
       "directory":"diffusion_models"}'

curl -s -X POST http://127.0.0.1:8188/workflow-models/download-url \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://huggingface.co/conradlocke/krea2-identity-edit/resolve/main/krea2_identity_edit_v2.safetensors",
       "filename":"krea2_identity_edit_v2.safetensors",
       "directory":"loras"}'
```

Seguimiento:

```bash
curl -s http://127.0.0.1:8188/workflow-models/progress
curl -s http://127.0.0.1:8188/workflow-models/download-history
```

También se puede usar la celda del cuaderno (con `CIVITAI_TOKEN` en el entorno). Al
terminar, **reiniciar ComfyUI** (celda 9 del cuaderno, o `pkill -f main.py` y relanzar el
mismo `main.py` con `--base-directory /content/drive/MyDrive/ComfyUI`) y validar:

```bash
curl -s http://127.0.0.1:8188/models/diffusion_models
curl -s http://127.0.0.1:8188/models/loras
```

### 7.5 La UI y el bot no comparten los grafos

- El bot usa `templates/` del repo (`embed`).
- La UI de ComfyUI lee `/content/drive/MyDrive/ComfyUI/user/default/api_workflows`.
- `~/comfy-colab/actualizar_cuaderno.py` solo sincroniza **9 flujos base**, no los `*_hq`.
  Para probar los HQ en la UI hay que copiarlos a `api_workflows/` o extender ese script.

## 8. Verificación (qué correr)

```bash
# Túnel + GPU + ComfyUI
~/bin/colab-comfy status
ps -eo pid,etime,args | grep -E 'ssh .*8188|colab.*keep-alive' | grep -v grep
curl -s http://127.0.0.1:8188/system_stats | python3 -m json.tool

# Pesos realmente visibles para los loaders
curl -s http://127.0.0.1:8188/object_info/UNETLoader
curl -s http://127.0.0.1:8188/object_info/CLIPLoader
curl -s http://127.0.0.1:8188/object_info/VAELoader
curl -s http://127.0.0.1:8188/object_info/LoraLoader

# Nodos que exigen los flujos HQ
for n in Krea2EditModelPatch Krea2EditGroundedEncode SeedNode ResolutionSelector; do
  curl -s "http://127.0.0.1:8188/object_info/$n" | grep -q "\"$n\"" \
    && echo "$n OK" || echo "$n MISSING"
done
```

## 9. Histórico

- **Vast**: la receta anterior (puerto `18188`, `/workspace/ComfyUI`, pesos fp8, script
  `scripts/provision_vast_box.sh`) sigue en
  [INVENTARIO_BOX_VAST.md](./INVENTARIO_BOX_VAST.md). No usarla para diagnosticar el
  runtime actual.
- **Diseño del slice** (transporte, cliente, resolver, provider):
  [AVANCE_VAST_HTTP.md](./AVANCE_VAST_HTTP.md).
