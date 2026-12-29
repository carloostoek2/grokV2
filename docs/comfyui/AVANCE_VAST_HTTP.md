> **Update 2026-10-25 — runtime actual: Google Colab + A100-SXM4-80GB (no Vast).**
> ComfyUI 0.42.0 escucha en `127.0.0.1:8188`; el bot entra por
> `ssh -N -L 127.0.0.1:8188:127.0.0.1:8188` vía `colab ssh --proxy-mode`, y
> `COMFYUI_WORKFLOW_SOURCE=embed` (los templates del repo son la fuente de verdad).
> Estado del runtime, pesos y salud de cada flujo:
> [INVENTARIO_BOX_COLAB.md](./INVENTARIO_BOX_COLAB.md).
>
> **Bloque HQ (2026-10-25):** los 7 flujos `*_hq` se afinaron para **candid/phone**
> (piel con textura, sin retoque): Dirty HQ 10 pasos/cfg 1.0,
> Grok Style HQ LoRA 0.5 + refine 0.25, Grok Edit HQ 10 pasos/LoRA 0.5, Ágil HQ 8 pasos,
> NSFW HQ LoRA 0.8. En la VM actual corren **7/7**: el checkpoint Dirty (13.14 GB) y la
> LoRA de identidad (1.83 GB) se instalaron el 2026-10-25; smoke con `success` en los 7,
> ver el inventario Colab.
>
> **Histórico Vast:** las secciones §1-§6 describen el box Vast (`18188`,
> `/workspace/ComfyUI`, pesos fp8). Se conservan como receta histórica; donde digan
> Vast/18188, leer Colab/8188. El diseño del slice (transporte, cliente, render,
> descarga) sigue vigente.
>
> **Update 2026-11-10 — LoRAs extra desde Telegram.** `/config` → ComfyUI →
> 🎨 LoRAs apila LoRAs del usuario sobre el flujo activo sin tocar el template:
> se insertan al final de la cadena de modelo (`LoraLoaderModelOnly`) y los
> horneados quedan intactos. Catálogo desde `GET /models/loras` (cache 60 s),
> stack persistido por usuario y flujo (`comfyui_lora_stacks`), UI paginada con
> búsqueda y ajuste de intensidad. La inyección y la detección del ancla viven en
> `workflows/loras.py`; el detalle de producto, en `docs/PRODUCT_STATUS.md`.
>
> **Update 2026-11-07 — set Krea en fp8 y Dirty\* retirados:** todos los flujos Krea
> comparten `krea2_turbo_fp8_scaled` + `qwen3vl_4b_fp8_scaled` + `qwen_image_vae`
> (incluidos los `*_hq` y `agil_solo_edit`) para no cargar dos copias del mismo peso al
> cambiar de flujo. `agil_moody` / `agil_moody_hq` conservan su UNET Moody y comparten
> el TE. Los flujos Dirty\* y `ohwx_dirty_edit` se retiran temporalmente: ids fuera de
> `COMFYUI_FLOWS` y templates en `workflows/templates/_disabled/`. Detalle de producto:
> `docs/PRODUCT_STATUS.md` §2.
>
> **Update 2026-11-16 — menú ágil consolidado:** `grok_edit` se sustituye por
> `agil_solo_edit` («Ágil Solo Edit»), el mismo grafo krea2edit **sin** las LoRAs
> `grokstyle`/NSFW y con `krea2_identity_edit_v2` + `er_sde/simple`. `grok_style`,
> `agil_nsfw`, `agil_edit_nsfw`, `agil_edit_qwen`, `grok_style_hq`, `agil_nsfw_hq` y
> `grok_edit_hq` salen del catálogo (templates a `_disabled/`); `agil_edit_hq` se conserva.
> Nuevo `COMFYUI_MENU_FLOWS` (CSV) para acotar el menú por box sin tocar el perfil.
>
> **Update 2026-11-20 — vuelve Ágil Edit NSFW (Qwen):** `agil_edit_nsfw` regresa al
> catálogo como «Ágil Edit NSFW (Qwen)» junto a `agil_solo_edit` (Krea), con su checkpoint
> `Qwen-Rapid-AIO-NSFW-v23` de nuevo en los perfiles `a100`/`l4` y en
> `provision_vast_box.sh`; `t4` no lo ofrece (25 GB no caben en 16 GB).
>
> **Update 2026-11-30 — edición Krea más rápida:** `agil_solo_edit`, `agil_moody_edit`
> y `agil_general_edit` reescalan la fuente a 1024 px de alto (`ResizeImageMaskNode` +
> `GetImageSize`) y derivan de ella el latente objetivo (aspecto de la fuente) en vez de
> forzar 9:16 @ 1 MP; los dos primeros bajan a 8 pasos. El perfil `t4` pasa a
> `krea2_turbo_fp8_scaled`: el GGUF Q4 de Krea era más lento (242 s vs 190 s con el mismo
> grafo) por el dequant por capa. Detalle:
> `docs/PRODUCT_STATUS.md` §2 y `docs/comfyui/PERFILES_GPU.md`.

> **Update 2026-12-29 — retiro de HQ y limpieza de pesos.** Salen del catálogo
> y de los perfiles `a100`/`l4` los flujos `agil_solo_hq`, `agil_moody_hq`,
> `agil_edit_hq` y `agil_edit_nsfw` (templates a `_disabled/`); con ellos salen
> sus pesos exclusivos (`seedvr2_7b_int8_convrot`, `seedvr2_ema_vae_fp16`,
> `Krea2-realism-V2`, `Qwen-Rapid-AIO-NSFW-v23`). Las plantillas activas usan
> nombres bf16 canónicos (`krea2_turbo_bf16`, `qwen3vl_4b_bf16`,
> `qwen_image_edit_2511_bf16`) y las sustituciones a fp8/GGUF/fp8mixed quedan
> solo en `l4`/`t4`. Sin duplicados por perfil. Detalle:
> `docs/PRODUCT_STATUS.md` §«Retiro de flujos HQ y limpieza de pesos» y
> `docs/comfyui/PERFILES_GPU.md`.

# ComfyUI en grokV2 — integración por API HTTP/WS (avance y estado)

Fecha: 2026-09-05 · Slice `aa65651` → `e5ead0e` (rama `master`).
Sigue a la investigación `API_COMFYUI.md` y documenta **cómo quedó implementado** el
flujo, el estado del proyecto y lo que falta. Los commits previos del slice llevan
co-autoría; los siguientes **no** (decisión del owner).

> **Actualización 2026-09-05 — ComfyUI se maneja por FLUJOS (no por catálogo de
> modelo/LoRA).** El `/config` de ComfyUI ya no lista modelos (qwen, krea2_raw/moody,
> wan_i2v, …), LoRAs ni el toggle Refinar. Ahora lista **flujos por nombre**; hoy hay
> cuatro: **Grok Style** (`workflows/templates/krea2_t2i.json`, que hornea la LoRA
> `grokstyle_krea2_v2`), **Donut Face** (`donut_face.json`, pipeline Krea2 con upscale +
> DonutFaceDetailer, validado en vivo), **Ágil solo** (`agil_solo.json`, krea2 turbo
> single-pass 896×1600 sin LoRA) y **Ágil NSFW** (`agil_nsfw.json`, idem + LoRA
> `Krea2NSFWV4.safetensors` @1.0), ambos validados en vivo. Cada flujo es un workflow API-format con su
> modelo/LoRA horneados + una clave `_meta` (id, name, media_type, nodos prompt/seed/save,
> `positive_input`, `timeout`) que el resolver separa antes de encolar. El provider
> resuelve por `get_flow(id)`; el id vive en `domain/user_config.COMFYUI_FLOWS`. Sesiones
> legacy con modelos del catálogo anterior se auto-normalizan al flujo default.
> **Agregar un flujo = dejar caer `templates/<id>.json` con su `_meta` + registrar
> `(id, name)` en `COMFYUI_FLOWS`** (esta sección actualiza §1-§6).

## 1. Decisión de la integración

grokbot ya no depende de scripts dentro de la GPU (`/workspace/gen_comfy.py` vía
SSH/scp). El provider ComfyUI conduce la **API nativa de ComfyUI (REST + WebSocket)**
a través de un **túnel SSH local-forward** al box Vast:

- **Refine (2-stage) queda fuera de esta integración**: no se eliminó del repo, pero
  no se toma en cuenta. El nuevo provider **no emite `meta["comfyui_remotes"]`**, y ese
  key es el disparo de `ResolveRefineUseCase.offer(...)` → ninguna generación entra a la
  confirmación de refine. El toggle "Refinar" **salió de la UI** del `/config` (ya no se
  ofrece; refine sigue dormido en el código).
- Alcance v1: **imagen** con el flujo **Grok Style** (txt2img) validado en vivo. Video y
  variantes con foto quedan pendientes de plantillas/pesos (ver §6).

## 2. Cómo está implementado el flujo

```
Telegram handler / use case (application)
   └─ registry.resolve_image(cfg) ──► ComfyUIProvider.generate(request[, source_image])
                                          │ 1. get_flow(id) → Flow (workflow horneado + nodos)
                                          │ 2. transport.ensure() → base_url (túnel ssh -N -L)
                                          │ 3. ComfyApiClient(base_url)
                                          │ 4. render(flow, prompt, seeds) → grafo API-format
                                          │ 5. run_workflow(graph)  (POST /prompt + WS + /history)
                                          │ 6. history(prompt_id) → outputs de save_nodes
                                          │ 7. view(...) → bytes → archivo local en tmp/comfyui
                                          ▼
                              GenerationResult(file_path, meta["file_paths"], ...)
                                          ▼
                              ResultSender → foto/video a Telegram (sin refine)
```

Componentes (bajo `src/grokbot/providers/comfyui/`):

| Módulo | Rol |
|---|---|
| `transport.py` | `SshLocalForward`: abre/mantiene `ssh -N -L 127.0.0.1:<local>:127.0.0.1:<remote>` al box. `ensure()/restart()/close()`; spawner inyectable (tests). No ejecuta comandos remotos. |
| `client.py` | `ComfyApiClient` (aiohttp): `enqueue`, `run_workflow` (fin por WS con match de `prompt_id` y fallback a `/history`; deadline único), `history`, `view` (acepta MP4), `upload_image`, `health`, `object_info`. Errores tipados de `providers/base.py`. Sesión y fuente WS inyectables. |
| `workflows/resolver.py` | Registro de **flujos** por id: `flows()`/`get_flow(id)` → `Flow` (grafo limpio + nodos prompt/seed/save + `supports_source`), descubriendo los `templates/*.json`. `render()` copia el grafo (sin `_meta`) y parchea prompt + seeds. |
| `workflows/templates/*.json` | Workflows API-format versionados, **self-describables** (`_meta`: id, name, media_type, nodos a parchear). Hoy `agil_solo.json` = flujo `agil_solo` y `agil_solo_edit.json` = `agil_solo_edit`. |
| `provider.py` | `ComfyUIProvider` (implements `ImageProvider`/`VideoProvider`): valida el **id de flujo** (M1), resuelve el flujo, corre y descarga a `tmp/comfyui`, normaliza a `GenerationResult`. |

Detalles del flujo por generación:

1. `_resolve_flow(request)` resuelve el flujo por su id (`get_flow(flow_id)`); un id
   desconocido es `ProviderInputError` (M1: nunca se interpolan valores crudos a ningún
   shell; solo se parchean inputs del JSON).
2. `supports()` = existe el flujo y su `media_type` coincide con el request; si no, el
   request **no** es soportado (`supports()==False` → mensaje user-safe) o
   `ProviderInputError` directo.
3. `transport.ensure()` devuelve `http://127.0.0.1:<puerto_local>` (túnel al
   `COMFYUI_REMOTE_PORT` dentro del box; **Colab actual: 8188**, Vast histórico: 18188).
4. `render()` copia la plantilla, pone el prompt del usuario en el nodo positivo y
   randomiza los seeds de los nodos KSampler.
5. `run_workflow()` encola con `client_id`; escucha `/ws` hasta `executing node=None`
   (filtra binarios/previews); si el WS no termina cae a polling de `/history`; al final
   verifica `status_str == "success"`.
6. `history()` → de los `save_nodes` (p. ej. `19`) junta `images`/`gifs`/`videos` →
   refs `{filename, subfolder, type}`.
7. `view(...)` descarga cada media a `tmp/comfyui/comfyui_<ts>_<hex><ext>` (ext
   permitido: png/jpg/webp/mp4/webm/…).
8. Resultado: `GenerationResult(provider="comfyui", file_path=<local>, media_type,
   meta={"file_paths": [...] , "download_allowlist": None})`. **Sin `comfyui_remotes`.**

Settings/env: `COMFYUI_HOST`/`COMFYUI_PORT` = SSH al box (host vacío = deshabilitado);
`COMFYUI_REMOTE_PORT` = puerto HTTP de ComfyUI dentro del box (default 18188;
Colab actual: **8188**);
`COMFYUI_TUNNEL_LOCAL_PORT` = puerto local a bindear (0 = efímero).

## 3. Qué se validó (smoke en vivo)

Con el flujo **Grok Style** (`krea2_t2i.json`, txt2img, 2 pasadas + upscale + `SaveImage`):

- Generación real contra el box por el flujo HTTP: **imagen krea2 PNG generada y
  descargada** (2.4 MB, magic PNG verificado).
- `media_type=image`, `file_path` local, `meta = {"file_paths", "download_allowlist"}` →
  **refine no se dispara**.
- **Flujo 2 — Donut Face (2026-09-05)**: export del canvas (muestreo + 2 pasadas de
  tiled-upscale + DonutFaceDetailer) normalizado a `donut_face.json` y generado en vivo:
  **imagen final real descargada** (~4.8 MB, magic PNG). El export usaba nodos "Anything
  Everywhere" cuyas conexiones **no se materializan en modo API** (inputs requeridos
  `vae`/`bbox_detector`/`model` faltantes) → se cablearon **explícitos** en el template
  (VAE 468 a los decode/upscale/detailer; detector 50 + SAM 52 al FaceDetailer; model 1055
  al DonutKrea2FusionControl). Suite completa **655 passed** (0-red/0-mock).
- **Flujos 3 y 4 — Ágil solo / Ágil NSFW (2026-09-05)**: grafos **krea2 turbo
  fp8_scaled single-pass** a resolución **FIJA 896×1600** (8 pasos, cfg 1, euler/simple,
  1 VAE + 1 KSampler + SaveImage), **sin** ResolutionSelector ni 2.ª pasada; **solo
  txt2img** (`supports_source: false`). `agil_solo.json` (sin LoRA) y `agil_nsfw.json`
  (con la LoRA `Krea2NSFWV4.safetensors` @1.0 horneada en un `LoraLoader`). Ambos
  renderizados desde el template (vía `resolver.render`) y generados en vivo contra el box
  (PNG 896×1600); son ~40% más rápidos que Grok Style/Donut Face. Suite completa
  **659 passed** (0-red/0-mock).

## 4. Estado del proyecto (resumen)

- El camino SSH (`ssh_client.py`, `gen_comfy.py`) se eliminó del árbol; exports y
  `main.py` apuntan al provider HTTP.
- **ComfyUI se configura por flujos** (hoy `agil_solo`/Ágil solo, `agil_solo_edit`/Ágil
  Solo Edit, `agil_moody`/Ágil Moody y sus `*_hq`, más los legacy/ocultos): el `/config`
  lista los flujos por
  nombre; el catálogo legacy de modelo/LoRA (qwen,
  krea2_raw/moody, wan_i2v, LoRAs, refine) salió de la UI y de la validación — las sesiones
  viejas se auto-normalizan al flujo default al cargar.
- El bot sigue operando igual en Telegram para lo que ya corría; la única diferencia
  visible: los resultados ComfyUI **no** ofrecen refine.
- `refine` queda dormido (código legacy intacto, sin `comfyui_remotes`; su toggle ya no
  se ofrece en `/config`).

## 5. Cómo añadir un flujo nuevo

Cada flujo = **un archivo JSON + una entrada de dominio**; nada más (la conexión
directa no se toca). Contrato:

1. Exportar el workflow desde el canvas de ComfyUI (API-format) y dejarlo en
   `workflows/templates/<id>.json` con su modelo/LoRA **horneados** en los nodos y una
   clave `_meta`: id, name, media_type, positive_node, **positive_input** (default
   `"text"`; p. ej. `"prompt"` si el nodo es un Wildcard Processor), negative_node,
   seed_nodes, save_nodes, supports_source, **requires_source**, **prompt_expander_node**,
   **prompt_text_node**, **steps_node**, **lora_steps** y **timeout** (override del
   default por media).
   - `supports_source: true` + `source_node`/`source_input` = el flujo **admite** foto (el
     provider la sube y parchea ese nodo).
   - `prompt_expander_node` = id del nodo booleano que enciende/apaga el expansor de prompt
     (PE). El usuario puede apagarlo por flujo desde `/config` → ComfyUI → **⚙️ Ajustes**
     (🧠 Expansor de prompt): `render(prompt_expander=False)` escribe `false` en ese nodo
     y el grafo usa el prompt crudo. Un flujo sin la clave no muestra el toggle y no
     ejecuta ningún PE.
   - `menu_group` *(opcional)* = pestaña de `/config` → ComfyUI → **🧩 Flujo**
     (`"generate"` | `"edit"` | `"video"`). Si se omite, `resolver.flow_menu_group` la
     deriva de `media_type` (video → `video`) y `requires_source` (true → `edit`; resto →
     `generate`). Agregar un flujo sigue sin exigir tocar el menú.
   - `prompt_text_node` = id del nodo cuyo output de texto publica el prompt **efectivo**
     que consumió el grafo (los flujos MiniMax apuntan al `PreviewAny` que alimenta la
     condicional positiva). El provider lo lee de `/history` →
     `outputs[<nodo>]["text"][0]` y, con el PE encendido y el texto distinto del prompt
     del usuario, lo expone en `meta["expanded_prompt"]`; la capa Telegram lo manda en
     un mensaje aparte (chunks de 4096, sin truncar). Un flujo sin la clave no expone
     texto final.
  - `steps_node` + `lora_steps` = pasos ajustables desde el **stack de LoRAs** del
     usuario. `steps_node` apunta a un nodo con input entero `value` cableado a los
     pasos del sampler (p. ej. `PrimitiveInt` → `BasicScheduler.steps`) y `lora_steps`
     mapea **nombre de archivo de LoRA → pasos** (los turbo 4-step/8-step de MiniMax H3
     Video). Si el stack del flujo incluye uno de esos LoRAs, `steps_for_loras` devuelve
     sus pasos y `render(steps=...)` reescribe el nodo; el LoRA se inyecta como
     cualquier otro del stack (no se hornea). Sin un LoRA del mapa, el flujo usa el
     entero horneado en `steps_node`. Un flujo sin la clave no expone pasos.
   - El PE de referencia de MiniMax H3 Imagen es
     `p-h3-image_prompt_upsampler_heretic_w4a8.safetensors` (Qwen3.5-9B heretic en
     `text_encoders/`); sus prompts (sistema y tarea) llevan la dirección erótica del
     bot (adultos 25+, sin menores ni personas reales). Cambiar de PE = ajustar el
     `clip_name` del `CLIPLoader` y declarar el peso en los perfiles.
   - `requires_source: true` = el flujo **exige** foto. Sin foto el grafo correría con el
     placeholder horneado (`example.png`, que existe en el `input/` del box) y devolvería un
     resultado incorrecto **en silencio**; el provider lo rechaza con mensaje user-safe. Van
     juntos en los flujos de edición, pero son flags distintos a propósito (un flujo futuro
     podría admitir foto *opcionalmente*).
   - **El `_meta` que se usa en runtime vive en el `api_workflows/` del box** (ver
     [REMOTE_API_WORKFLOWS.md](./REMOTE_API_WORKFLOWS.md)): tras tocar cualquier flag hay que
     **desplegarlo**, no basta con el template del repo.
2. Registrar el flujo en `domain/user_config.COMFYUI_FLOWS`:
   `(("agil_solo", "Ágil solo"), ("<id>", "<Nombre>"))`. El id entra a
   `VALID_COMFYUI_MODELS` (validación/normalización) y la UI lo lista por `name`.
3. Los **LoRAs extra del usuario** no se declaran en el `_meta`. El provider
   descubre el ancla —el MODEL que consume el sampler principal— y apila
   `LoraLoaderModelOnly` al final de esa cadena (`workflows/loras.py`). Si el
   sampler consume más de un MODEL (`model` + `edit_model`, caso Donut), el ancla
   es el ancestro común más cercano y el stack entra en ambas ramas. Si el grafo
   tiene una rama secundaria (p. ej. el UNET SeedVR2 de upscale), esa rama **no**
   recibe el stack. El stack se elige por el **flujo resuelto** (mapa por id): un
   fallback de perfil nunca hereda el stack de otro flujo. Un grafo sin enlace de
   modelo se rechaza antes de encolar con copy user-safe.

El resolver descubre el template solo (`flows()`/`get_flow`); `_meta` (top-level y el de
*cada nodo* del export) se descarta antes de encolar (ComfyUI nunca lo ve). Probar offline
(tests con fakes) y validar en vivo una generación. Si el flujo admite foto (`LoadImage`),
declarar `supports_source: true` (el provider sube la foto con `upload_image`).
**Ojo con los exports que usan nodos "Anything Everywhere"** (conexiones virtuales): en
modo API no se materializan → hay que cablear **explícitos** los inputs requeridos que esos
nodos inyectaban (caso `donut_face`: `vae`, `bbox_detector`, `sam_model_opt`, `model`).

## 6. Pendientes / siguientes pasos

| Pendiente | Detalle |
|---|---|
| Más flujos (video `wan_i2v` / `minimax_i2v`) | El box tiene los nodos (Wan i2v, MiniMax H3) pero **no los pesos** (solo VAE Wan). Cuando haya pesos/receta, añadirlos como flujos (contrato §5) → template + `COMFYUI_FLOWS` → validar. |
| Variantes con foto (img2img / i2v) | Como flujo con `supports_source: true` (+ `upload_image`); requiere los grafos con `LoadImage`. |
| Catálogo v1 (recorte UI) | **Hecho (2026-09-05)** — ComfyUI se maneja por flujos; la UI solo ofrece los flujos registrados (**Grok Style**, **Donut Face**, **Ágil solo**, **Ágil NSFW**). |
| Smoke Telegram | Recorrido manual en vivo de los flujos ComfyUI imagen (sin refine) — flujos validados por API directa (Grok Style, Donut Face, Ágil solo y Ágil NSFW generaron imagen real). |
| Hosted API nodes | El box expone también nodos de API alojada (Krea2ImageNode, QwenImage…); fuera de alcance si se decide difusión local. |

## Política de semillas (2026-11-03)

ComfyUIConfig persiste seed_mode (random/fixed/batch) y seed. La petición de imagen
resuelve el número antes de los reintentos; el lote batch transforma una copia de
su configuración en fixed, sin modificar la preferencia persistida. El provider usa
la semilla efectiva para todos los seed_nodes del workflow que exponen un input
literal `seed` y la devuelve en GenerationResult.meta solo si parcheó al menos un
nodo. Las peticiones sin seed (incluido video) eligen una semilla en el provider. El
selector se refiere a generaciones de imagen; la extensión de configuración de
semillas a video no está incluida y el copy de `/config` y `/semilla` lo acota a
imágenes.

La interfaz ofrece `/semilla` y botones en `/config`. El rango soportado es
0..2^63-1. No requiere cambiar Colab. El análisis del editor dinámico basado en
object_info y el grafo API está en `KSAMPLER_DINAMICO.md`.

## Metadatos runtime en `GenerationResult.meta` (2026-12-23)

`ComfyUIProvider` emite ahora en `result.meta` los datos efectivos del run para
la ficha homogénea de Telegram:

- `flow_id` / `flow_name`: flujo realmente ejecutado (tras fallbacks de perfil
  GPU o hermano de texto sin foto).
- `model_name`: nombre de archivo del modelo principal extraído del grafo
  efectivo post-perfil (`UNETLoader`, `UnetLoaderGGUF`, `CheckpointLoaderSimple`),
  ignorando cargadores auxiliares `seedvr2_*`.
- `loras`: lista `[{"name", "strength", "extra"}]` con los LoRAs horneados
  (`LoraLoader`, `LoraLoaderModelOnly`, `DonutLoRAStack` con `switch == "On"`)
  seguidos del stack extra del usuario (`extra: true`); lista vacía `[]` cuando
  no hay ninguno (`LoRAs: ninguna` en UI).
- `seed_mode`: política efectiva (`random` | `batch` | `fixed`). En lotes
  `/variables` y `/var`, `RunVariableBatchUseCase` preserva `"batch"` para la
  ficha aunque internamente congele la semilla del lote como `fixed`.
