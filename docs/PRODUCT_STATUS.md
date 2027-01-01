# grokV2 — Estado de producto (consolidado)

> **Estado operativo actual (verificado 2026-12-19; corte 2026-12-17 16:07 UTC):**
> producción corre en Docker como el contenedor `grokv2-bot` en
> `/home/ubuntu/stacks/grokv2/` (servicio `bot`, `network_mode: host` para el túnel
> `colab-comfy`). El servicio systemd del host `grok-bot.service` quedó `inactive` y
> `disabled`. No ejecutes contenedor y systemd a la vez (doble polling `409` / doble
> sesión de Colab `429`). Operación, despliegue y rollback:
> `docs/CONTENEDORES.md`. Las menciones a `grok-bot.service`/`grokbot` en secciones
> históricas son registro de la etapa systemd (2026-09-04 a 2026-12-16/17); el reinicio
> operativo actual es del contenedor con `stackctl restart grokv2 bot --yes` o
> `deploy.sh grokv2` (con aprobación).

> Fuente única de estado del producto `grokbot` (@grokV2). Arquitectura objetivo:
> `docs/SPEC_REFACTOR.md`. Fecha de consolidación: 2026-09-05.
> HEAD verificado: `622ee5e` + fix Replicate i2i — suite completa **682 passed** · baseline `grok/**` intacto.
> Wave de hardening R8/R9/R10 + smoke live + deploy (2026-09-04) cerrados (detalle §3/§5) y
> **wave-2/R4 cerrada 2026-09-05**: los **9 flujos** que degradaban D8 ya NO degradan —
> operan con backing completo (§2/§3). `D8_COMMANDS == ()`. **Deploy histórico
> (2026-09-04, superseded 2026-12-17):** grokV2 corrió como `grok-bot.service`,
> administrado por el shell `grokbot`, hasta el corte a contenedores. Hoy producción es
> el contenedor `grokv2-bot`; systemd está `inactive`/`disabled` (detalle §4.2 y
> `docs/CONTENEDORES.md`).
> **Slice ComfyUI HTTP/WS (2026-09-05)**: `aa65651`→`e5ead0e` — el provider ComfyUI conduce
> la API nativa (REST+WS) vía túnel SSH; **refine 2-stage fuera del alcance (dormido)**.
> **Manejo por flujos (`b95dccd` + `ca37e72` + `622ee5e`, 2026-09-05)**: el `/config` de
> ComfyUI lista **flujos por nombre** — hoy **Grok Style**, **Donut Face**, **Ágil solo** y
> **Ágil NSFW** —, fuera el catálogo legacy de modelo/LoRA/refine; cada flujo = un workflow
> API-format con su modelo/LoRA horneados (`_meta`). Agregar flujo = template +
> `COMFYUI_FLOWS`. Detalle y estado en §2 y `docs/comfyui/AVANCE_VAST_HTTP.md`.

---

## 1. Resumen de producto

**@grokV2** (`src/grokbot/`) es la re-arquitectura greenfield del bot de Telegram `@grok`
(generación de imagen/video con xAI Grok Imagine, Replicate, Kie.ai y ComfyUI — vía su API
nativa HTTP/WS a través de un túnel SSH, slice 2026-09-05),
construida capa por capa a partir de las 6 fases de `SPEC_REFACTOR.md`. Reproduce la lógica
de negocio y el copy byte-a-byte de grok en los flujos **no degradados**, sobre una base
limpia y testeable. `grok/` (repo hermano) se usó solo como referencia de comportamiento
READ-ONLY; su baseline pre-existente se mantuvo intacto en todo momento.

### Arquitectura entregada (layering estricto)

| Capa | Rol |
|---|---|
| `domain/` | Entidades puras (dataclasses frozen, stdlib, sin I/O) |
| `application/` | Use cases como generadores de **9 eventos frozen** (JobsFull eliminado en R9); sin I/O |
| `providers/` + `repositories/` | Protocols; backend JSON; lazy re-exports PEP 562; tokens solo por constructor |
| `telegram/` | **Solo presentación** — traduce eventos↔mensajes/teclados; media I/O por seams inyectables `TelegramGateway`/`MediaDownloader` (offline-testable) |
| `shared/` | Helpers stdlib-only (logging, errores user-safe del entrypoint) |
| `main.py` | Composition root; sin side-effects en import; `grokbot` = console script |

### Características clave

- **Comandos funcionales**: `/start`, `/config` (FSM), `/listas` (CRUD paquetes/plantillas,
  ver ítems y exportar paquetes, creación pegando JSON y **familias de coherencia**), `/estado` (tarjeta de configuración),
  `/variables` + `/var` (batch random + prompt fijo, **`/variables N familia`**,
  multipose, shuffle/blacklist, skip-on-fail, cancel),
  generación de imagen (xai/replicate), video (kie/comfyui), comfyui (imagen por API
  HTTP/WS vía túnel SSH — por **flujos**: **Grok Style**, **Donut Face**, **Ágil solo** y
  **Ágil NSFW**; refine 2-stage
  **fuera del alcance, dormido**), jobs de imagen
  con `cancel_job`, allowlist en message y callback_query. Wave-2/R4 (2026-09-05): **Face
  Swap** (`/cambiar_source` + confirm single/batch) y **edición con referencia `/s`**
  (`/cambiar_referencia`, modo grok xAI) operativos con parity de copy grok.
- **Perímetro (R9, bot single-owner)**: SOLO chat privado (gate global en message y callback);
  sin límites de uso por decisión (sin tope de procesos activos ni cuota horaria); con la
  allowlist vacía el boot avisa y el bot queda abierto a quien te escriba en privado.
- **Calidad**: **828 tests passed**, política **0-red / 0-mock** — el bot se prueba 100%
  offline contra `FakeTelegramGateway` grabador; el review de cierre del pool rearch (3
  reviewers: general + security + plan) fue íntegramente offline y terminó en **0 issues
  (Round 3)**; cada ítem de la wave-2/R4 cerró su review-loop en **0 issues** tras fix
  rounds.
- **Errores user-safe**: los mensajes de boot/error jamás exponen tokens/IDs/payloads
  (solo nombres de campo o `type(exception).__name__`).

---

## 2. Funcionalidad vs degradaciones

### Flujos operativos (no degradados)

Operan con backing completo (0-red/0-mock). La paridad byte a byte con grok fue una
condición del desarrollo por capas y se retiró: el copy de usuario puede evolucionar.
Los flujos con
marca **[R4]** son exactamente los que en la wave rearch degradaban **D8** (respondían
"no disponible" user-safe) y que la **wave-2/R4** resolvió (2026-09-05,
`fa2d1e0`→`841df64`, suite **653 passed**):

- Imagen (xai/replicate), video (kie/comfyui), comfyui imagen (API HTTP/WS vía túnel SSH),
  `/variables`+`/var` (random y prompt fijo,
  incl. multipose), `/config`, `/listas` (CRUD),
  jobs single-image (`cancel_job:<id>`), allowlist, `/start`.
- **Crear paquete de variables pegando JSON** en `/listas` (FSM `pack_json` →
  `save_package` + activación) **[R4 · Item 1]**.
- **Long-prompt collection** — caption > 1020 no edita directo: guarda el file_id y pide el
  prompt por texto (foto con/sin caption, grok_video incluido) **[R4 · Item 1]**.
- **Álbumes entrantes / media groups** — colección (`AlbumStore`) + edición secuencial
  "Editando i/N" (máx. 10, cancel, long-prompt multi-file; Grok, Nano Banana y ComfyUI)
  **[R4 · Item 1]**.
- **`/estado`** — tarjeta de configuración byte-parity con grok `cmd_estado` (sin lista de
  jobs activos por decisión del owner) **[R4 · Item 1]**.
- **Face Swap completo** — modo `faceswap` con `/cambiar_source` (foto/álbum, confirm
  single/batch con fallback foto-a-foto del media group, progreso + cancel, terminales
  byte-parity) **[R4 · Item 2]**.
- **Edición con referencia `/s`** — `/cambiar_referencia` (fija la referencia en
  `data/integrate_refs/`, solo modo grok), foto single/álbum/long-prompt con caption `/s`
  que editan cada imagen con la referencia vía xAI (`edit_with_reference`, 2 imágenes), y
  **regen integrate** que re-descarga el source original y recarga la referencia
  **[R4 · Item 3]**.

Backing completo de capa `application` para los flujos R4 (use cases `faceswap` /
`integrate_refs`, repos binarios atómicos, seams de providers `swap_face` /
`edit_with_reference`).

### Familias de variables — coherencia entre campos (2026-10-28)

Una **familia** agrupa los valores que tienen sentido juntos para que el batch no
combine opciones incoherentes (p. ej. un selfie frente al espejo no sale caminando
por la calle). Modelo (`domain/families.py`):

- `pools`: por campo, la lista de valores **permitidos** (restricción dura, no un
  sesgo). Si un campo no declara pool, usa la lista completa.
- `avoid`: valores **vetados** por campo, aplicados aunque haya pool.
- La familia **activa** se guarda en el documento (`_family`) y se usa por defecto en
  `/variables N`; `/variables N familia` la sobrescribe puntualmente.
- Gestión en `/listas` → **Familias**: listar, ver, activar/desactivar, eliminar y
  crear/reemplazar pegando JSON (`fam_name` → `fam_json`). Los paquetes aceptan
  `families` (y `family` activa) y los validan contra sus propias listas. Al activar
  un paquete **sin** `families` se conservan las definiciones existentes y solo se
  limpia la familia activa (cambiar de paquete no destruye familias hechas a mano).
- Retrocompatible: documentos y paquetes sin `families` siguen funcionando igual.
- Esqueletos listos para pegar: `docs/familia_suelta.json` (flujo
  `/listas` → Familias) y `docs/paquete_con_familias.json` (flujo
  `/listas` → Paquetes; incluye **varias familias** en el mismo `families`).
- El pre-check del batch ahora solo mira los campos **referenciados** por la plantilla
  (una lista vacía no usada ya no aborta). Si un campo queda sin valores permitidos
  bajo la familia, el batch degrada con `EmptyList` antes de registrar el job.
- Switch visual por campo (aleatorio/fijo/anulado): **pendiente** para una iteración
  posterior; hoy se consigue quitando/poniendo placeholders en la plantilla.

### Paquetes de variables: ítems y exportación (2026-12-05)

`/listas` → **Paquetes** → tocar un paquete abre su pantalla de opciones sin
activarlo. Además de activar/eliminar, ahora:

- **Ver ítems por campo**: un botón por lista del paquete (`👁 poses (N)`,
  `👁 angles (N)`, …) muestra los ítems numerados de ese campo tal como están
  guardados, aunque el paquete no sea el activo. La vista ajusta cuántos ítems
  caben al presupuesto de caracteres de Telegram y resume el resto con
  "… y N más"; el botón **← Paquete** vuelve a la vista del paquete.
- **Exportar JSON**: envía `<slug>.json` como documento al chat, con el payload
  persistido tal cual (`lists`, `template` y, si existen, `families`/`family`).
  El archivo es round-trip con el flujo de creación de paquete pegando JSON.
- Los botones de campo usan el índice de la lista en el payload (no el nombre
  del campo) para que nombres arbitrarios no rompan el `callback_data`; se
  resuelven contra el paquete persistido y fallan con copy user-safe si el
  campo ya no existe. Paquetes legacy con `fields` (en vez de `lists`) también
  se pueden inspeccionar. Tests en
  `tests/unit/telegram/handlers/test_listas_cmd.py` y
  `tests/unit/application/test_manage_lists.py`.

### Lote de variables sin tope (2026-11-05)

`/variables N` y `/var N texto` ya **no recortan N a 10**: el número pedido se
respeta completo (`N ≥ 1`, sin máximo). Se retiró la constante
`domain.variables.VARIABLES_MAX` y el clamp de
`telegram/handlers/_common.py`; el copy de ayuda muestra `N ≥ 1`. El resto de
límites del engine no cambia (`MAX_COMBO_ATTEMPTS = 30` para evitar combos
repetidos y `MULTIPOSE_BATCH_SIZE = 5`), y `JobManager` sigue sin tope de
concurrencia (R9). El usuario puede cancelar el lote con el botón de siempre.

### La plantilla de variables siempre se respeta (2026-11-05)

Antes, la plantilla configurada en `/listas` (o importada con un paquete JSON)
podía ignorarse en silencio y el prompt salía combinando las listas como el
formato de siempre. Ahora la plantilla es siempre la fuente del prompt:

- `PromptTemplate.render` **nunca** descarta el texto configurado: un
  placeholder sin lista resuelta (p. ej. `{outfit}` sin lista `outfits`) se
  renderiza vacío y solo se limpian las comas sobrantes. El resto de la
  plantilla se respeta tal cual. Solo un `str.format` (`{pose.foo}`) mantiene el
  fallback histórico a join, porque no se puede sustituir con seguridad.
- Una plantilla **sin placeholders** es un prompt fijo: `/variables N` la usa
  tal cual (ya no dibuja una opción de cada lista) y el pre-check de listas
  vacías no aplica. `/var texto` la usa como base y añade el texto después
  (`plantilla, texto`).
- Sin cambios cuando la plantilla es el formato normal con placeholders: mismos
  prompts, mismos combos y misma blacklist. Docs: sección de variables de este
  archivo; tests en `tests/unit/domain/test_variables.py`,
  `tests/unit/application/test_run_variable_batch.py` y
  `tests/unit/telegram/handlers/test_variables_cmd.py`.

### Álbum de fotos con ComfyUI (2026-11-05)

Enviar un álbum (media group) de fotos con el prompt como caption ya funciona
también con `cfg.model == "comfyui"`: el drain secuencial recorre las fotos en
orden y, para cada una, corre la edición con **el mismo prompt** y esa foto como
fuente (`source_image`), enviando el resultado antes de pasar a la siguiente.
El flujo ComfyUI configurado debe aceptar foto de entrada (`supports_source`);
con un flujo T2I la generación falla con el mensaje user-safe del provider y el
álbum se detiene en esa foto. Antes, `handle_album` descartaba el media group en
silencio para todo modelo fuera de Grok/Nano Banana, así que ComfyUI no
respondía. Siguen en silencio para álbumes `seedream`, `grok_video` y los flujos
ComfyUI de video (`wan_i2v`, `minimax_h3_i2v`): un flujo de video no edita
imágenes y abriría un job condenado (parity grok). Tests:
`tests/unit/telegram/handlers/test_generation.py`
(`test_album_comfyui_edits_sequentially`, `test_album_comfyui_video_flow_silent`).

### Teclados transaccionales sobre `menu.buttons` y `ActionRouter` (2026-12-29)

Fase 4 del sistema de menús: todos los builders restantes de `keyboards.py`
(confirmar prompt, face swap, cancelar job, regenerar, cadena ComfyUI `pipe:*` y
refine) delegan en `telegram/menu/buttons.py`, manteniendo una única fuente de labels y
`callback_data`. `handlers/jobs.py` (`cancel_job`, `refine_noop`, `refine`) despacha
sus callbacks con `ActionRouter`, con garantía de respuesta única. Sin cambios visibles
para el usuario.

### Menú `/listas` jerárquico (2026-12-29)

`/listas` (junto con familias y paquetes) migra al framework `telegram/menu/` y retira
por completo el FSM de aiogram (`VarStates`, `VAR_TEXT_ENTRY_STATES` y `fsm_states.py`
eliminados; todos los paneles usan `MenuSessions`):

- **Inicio**: resumen (listas, familia activa, paquete activo, plantilla) con cuatro
  accesos: **📋 Listas**, **👪 Familias**, **📦 Paquetes** y **✏️ Plantilla**.
- **Listas**: selector de listas, vista de ítems, añadir (texto), editar y eliminar con
  pickers paginados (**sin el corte en 90 ítems**) y confirmación antes de borrar.
- **Familias**: lista, detalle (activar/desactivar, reemplazar JSON en un paso,
  eliminar con confirmación) y creación en dos pasos pegando JSON.
- **Paquetes**: lista, vista (ítems por campo, exportar JSON, activar, eliminar con
  confirmación) y creación en dos pasos pegando JSON.
- **Entradas de texto / foto+caption**: `generation.py` consulta
  `deps.menus.awaiting_input(uid)` para no encolar generaciones mientras cualquier menú
  espera entrada (incluye plantilla de `/listas` y búsqueda de LoRA en `/config`).
- Los paneles viejos abiertos antes del cambio quedan inertes con el aviso de pantalla no
  activa.

### Menú `/config` jerárquico (2026-12-29)

`/config` (y `/model`) migra al framework `telegram/menu/` y deja de usar el FSM
(`ConfigStates` retirado; el estado vive en `MenuSessions`). El panel se organiza como
árbol con breadcrumb y pie automático (`← Volver` / `✖ Cerrar`):

- **Inicio**: resumen del modelo activo con dos caminos: **⚙️ Ajustes de `<activo>`** y
  **🔁 Cambiar modelo** (pestañas **🖼 Imagen · 🎬 Video · 🧰 Herramientas**).
- **Grok Imagine / Nano Banana**: resumen + pickers de proveedor y calidad/variante que
  regresan solos a su pantalla.
- **Grok Imagine Video**: resumen + pickers de modelo, duración, aspecto, resolución,
  modo (solo con Kie.ai) y proveedor.
- **ComfyUI**: resumen (tarjeta, flujo, semilla, LoRAs extra, expansor) + tres
  submenús: **🧩 Flujo** (pestañas **🖼 Generar · ✏️ Editar · 🎬 Video** agrupadas
  desde `_meta`), **🎨 LoRAs** (stack extra, catálogo paginado, búsqueda con resultados
  paginados, vaciar con confirmación) y **⚙️ Ajustes** (semilla con entrada de número fijo
  por texto y toggle de expansor solo en flujos compatibles).
- **Atajos**: `/imagine`, `/nano` y `/video` activan el modelo y abren directo sus
  ajustes; `/semilla` sigue operando por comando.
- Los paneles viejos abiertos antes del cambio quedan inertes con el aviso de pantalla no
  activa.

### Avisos operativos por Telegram (`grokbot.avisos`) (2027-01-01)

Librería stdlib-only (`src/grokbot/avisos.py`) y CLI `avisar` (console script del
paquete, también `python3 -m grokbot.avisos`) para que scripts del host o del bot
envíen avisos operativos por el bot de Telegram:

- API `avisar(texto, categoria="info", origen="", ...)` con categorías `info`, `ok`,
  `aviso` y `error`; antepone icono si falta y marca `[origen]` (idempotente).
- Credenciales: primero variables de entorno (`TELEGRAM_BOT_TOKEN`/
  `ALLOWED_TELEGRAM_IDS` o `COLAB_NOTIFICAR_TOKEN`/`COLAB_NOTIFICAR_CHAT_IDS`) y, si
  faltan, el `.env` de grokV2 (`AVISOS_ENV_FILE`, por defecto
  `/home/ubuntu/repos/grokV2/.env`). El token nunca se imprime ni se registra.
- Trocea mensajes largos respetando saltos de línea/espacios, reintenta con espera y
  registra cada envío en un JSONL append-only (`AVISOS_LOG`, por defecto
  `~/.local/state/avisos/avisos.jsonl`) con hora, origen, categoría, chats alcanzados y
  último error saneado. `--sin-registro` omite el JSONL.
- Código de salida de la CLI: `0` si al menos un chat recibió el aviso, `1` si no.
- Tests: `tests/unit/test_avisos.py`.

### Integración ComfyUI por API HTTP/WS — slice 2026-09-05 (`aa65651`→`e5ead0e`)

El provider ComfyUI dejó de ejecutar scripts en la GPU (`gen_comfy.py` vía SSH/scp) y
conduce la **API nativa de ComfyUI (REST + WebSocket)** a través de un **túnel SSH
local-forward** (`transport.py` → `client.py` → plantillas API-format en
`workflows/templates/` → `provider.py`). Detalle completo: `docs/comfyui/AVANCE_VAST_HTTP.md`.

- **Validado en vivo**: imagen del flujo **Grok Style** real generada (PNG) contra el box;
  `GenerationResult` con `file_path` + `meta["file_paths"]` (convención intacta). Suite **653 passed**.
- **Refine 2-stage fuera del alcance (dormido)**: el provider no emite
  `meta["comfyui_remotes"]` → la confirmación de refine no se dispara; su toggle **salió de
  la UI** del `/config`. El código legacy de refine no se eliminó ni se tocó.
- **Manejo por flujos (`b95dccd`)**: el `/config` de ComfyUI lista **flujos por nombre**;
  fuera el catálogo legacy de modelo/LoRA/refine. Cada flujo es un workflow API-format con
  su modelo/LoRA **horneados** y una clave `_meta` (id, name, media_type, nodos
  prompt/seed/save, `positive_input`, `timeout`) que el resolver separa antes de encolar;
  el provider resuelve por `get_flow(id)`. `cfg.comfyui.model` = id de flujo
  (`domain/user_config.COMFYUI_FLOWS`); sesiones con ids del catálogo anterior se
  auto-normalizan al flujo default. **Agregar un flujo = `templates/<id>.json` + entrada en
  `COMFYUI_FLOWS`** (contrato en `AVANCE_VAST_HTTP.md` §5).
- **Flujo 2 — Donut Face (`ca37e72`, 2026-09-05)**: pipeline Krea2 del canvas (muestreo +
  2 pasadas de tiled-upscale + **DonutFaceDetailer**), exportado a
  `templates/donut_face.json` y **validado en vivo** contra el box (imagen final real
  descargada; prompt en el nodo "Everything Else", salida = preview del Face Detailer).
  El export dependía de nodos "Anything Everywhere" que no materializan sus conexiones en
  modo API: se cablearon explícitos (`vae`, `bbox_detector`, `sam_model_opt`, `model`).
- **Flujos 3 y 4 — Ágil solo / Ágil NSFW (`622ee5e`, 2026-09-05)**: grafos **krea2 turbo
  fp8_scaled single-pass** a resolución **FIJA 896×1600** (8 pasos, cfg 1, euler/simple),
  sin ResolutionSelector ni 2.ª pasada; **solo txt2img**. `agil_solo.json` (sin LoRA) y
  `agil_nsfw.json` (con la LoRA `Krea2NSFWV4.safetensors` @1.0 horneada). **Validados en
  vivo** contra el box (imagen real PNG 896×1600 desde el template); ~40% más rápidos.
- **Flujos siguientes (hasta 2026-10-03)**: a los 4 originales se sumaron **Ágil Moody**
  (Krea2 Mix nvfp4; 8 pasos euler_ancestral/beta, 9:16 @ 1.4 MP), **Ágil Edit**
  (Qwen-Image-Edit-2511 GGUF Q4_K_M + Lightning 4 pasos), **Ágil Edit NSFW** (checkpoint
  all-in-one Qwen-Rapid-AIO-NSFW v23), **Qwen 2.1** (int8_convrot, 25 pasos) y **Wan I2V**
  (video). Los de edición declaran `supports_source: true` y el provider sube la foto
  (`upload_image`) parcheando el nodo `LoadImage` del grafo.
- **Grok Style Edit (`grok_edit`, 2026-10-03)**: edición **por instrucción** sobre Krea 2 con
  los nodos `Krea2EditModelPatch` + `Krea2EditGroundedEncode` (pack `comfyui-krea2edit`) y dos
  LoRAs apiladas — `krea2_identity_edit_v1_2` (es la que **habilita editar**) + `grokstyle_krea2_v2`
  (aporta el look). **Medido en vivo**: con *solo* la LoRA de estilo el modelo **ignora la
  instrucción** y deja artefactos; con la de identidad (sola o apilada) la cumple con salida
  limpia (~12-16 s en caliente). El prompt es una **instrucción** en inglés ("Change the
  background to a beach at sunset."), no una descripción. Es un flujo **separado** de
  `grok_style` y ambos conviven en el menú: unificarlos en un solo botón exigiría una noción de
  *variante* en el provider, descartada a propósito (decisión del owner, 2026-10-03).
  **Reemplazado el 2026-11-16 por `agil_solo_edit`** (ver el punto de esa fecha al final de
  esta sección): mismo grafo krea2edit, sin la LoRA de estilo Grok.
- **Guard `requires_source` (2026-10-03)**: un flujo que **exige** foto lo declara en su `_meta`
  y el provider rechaza el request sin foto con mensaje user-safe. Sin ese flag un flujo de
  edición usado sin foto corría con el **placeholder horneado** (`example.png`, presente en el
  `input/` del box) y devolvía un resultado incorrecto **en silencio** — afectaba a los 4 flujos
  con `supports_source`. Es independiente de `supports_source`, que solo dice "admite".
  **Ojo**: con `COMFYUI_WORKFLOW_SOURCE=remote` el `_meta` de runtime vive en el
  `api_workflows/` del box y cambiarlo exige **desplegarlo**. En el deploy actual
  (`source=embed`, Colab) la fuente es `workflows/templates/` del repo; el aviso aplica
  al modo remoto histórico.
- **Dirty Realism (`dirty_realism` + `dirty_edit`, 2026-10-03)**: el finetune
  **Krea2-SAT-DirtyRealism "DirtyUncut"** (Civitai 2796522 / version 3372523, autor Sateluco) —
  realismo fotográfico crudo, sin pulir, sin censura. Es un **checkpoint, no una LoRA**:
  *reemplaza* el UNET (`krea2_turbo_fp8_scaled`), y **ninguno de los dos flujos lleva LoRA de
  estilo** — el look lo aporta el checkpoint; apilar `grokstyle` competiría con él.
  `dirty_realism` es txt2img; `dirty_edit` reusa el grafo krea2edit con la LoRA de identidad.
  **Medido**: es drop-in (UNET-only fp8, mismos prefijos que el turbo salvo el
  `model.diffusion_model.` que ComfyUI acepta), tolera 8-20 pasos y **funciona a CFG 1** (a
  diferencia del modelo *Raw* que menciona krea2edit), y **la LoRA de identidad transfiere al
  finetune** (la instrucción se cumple). 12 s txt2img / 16 s edición; la variante CFG 3 + 20
  pasos da algo más de detalle a ~3× el tiempo. **La descarga exige token de Civitai.**
- **Flux, Face Detail, InstantID y botones de cadena (2026-10-03, PR #11)**: se registran
  tres flujos con su template embebido: `flux1_dev_t2i` (**Flux.1 Dev**, txt2img),
  `face_detail_impact` (**Face Detail**, exige foto) e `instantid_sdxl` (**InstantID SDXL**,
  exige foto de la cara). `donut_face` y `wan_i2v` salen del teclado de `/config`
  (`COMFYUI_MENU_HIDDEN_FLOWS`), pero siguen en el catálogo y en `VALID_COMFYUI_MODELS`, así
  que una config guardada con ellos no se pierde. Bajo un resultado de **imagen de ComfyUI**
  (nunca de Grok/xAI, Kie o Replicate) aparecen botones de cadena. Tocar uno no genera:
  deja `model=comfyui` con el flujo destino, recuerda en memoria `last_comfy_path` y espera
  el siguiente texto.
  - **Editar**: solo si el flujo tiene hermano de edición (`agil_solo` / `agil_moody` →
    `agil_solo_edit`, `agil_solo_hq` / `agil_moody_hq` → `agil_edit_hq`, `ohwx_krea2` →
    `ohwx_edit`). Flux no tiene, así que no lo muestra. Los Dirty*, retirados el
    2026-11-07, ya no aparecen.
  - **Detalle cara**: manda la imagen a `face_detail_impact`; no aparece en video ni sobre
    un resultado de ese mismo flujo.
  - **Otra toma**: solo en txt2img; repite el flujo sin foto de entrada.
  - Editar y Detalle cara usan los bytes de `last_comfy_path` como `source_image` del
    siguiente prompt.
- **PNG grande como documento (2026-10-03, PR #12)**: un PNG local de ComfyUI de más de
  9.5 MiB (`MAX_PHOTO_BYTES`, bajo el tope de 10 MiB de `sendPhoto`) se envía intacto con
  `sendDocument`, sin reescalar ni pasar a JPEG; los que caben siguen como foto. La regla es
  por tamaño, no por flujo. Si Telegram rechaza el envío (`TelegramBadRequest`) o el archivo
  pasa de `MAX_MEDIA_BYTES` (50 MiB), el estado deja de decir «generando» y el usuario ve
  «No se pudo enviar la imagen por Telegram. Intenta de nuevo.». No se probó contra
  Telegram real con el PNG de 20–28 MiB de Face Detail.
- **Bloque HQ + migración a Colab (2026-10-24/25)**: el menú activo suma **7 flujos
  `*_hq`** (Grok Style, Ágil Solo, Ágil NSFW, Ágil Moody, Dirty Realism, Dirty Edit,
  Grok Edit) en **bf16** (Krea/Moody) o **fp8** (Dirty) y 1.5-2.0 MP, pensados para la
  **A100-SXM4-80GB de Colab**
  (runtime actual; ver `docs/comfyui/INVENTARIO_BOX_COLAB.md`). Ajuste **candid**
  (foto de teléfono, sin piel pulida): Dirty HQ 10 pasos/cfg 1.0 (negativo inerte a
  cfg 1.0); Grok Style HQ LoRA 0.5/refine 0.25/1.2 MP; Grok Edit HQ 10 pasos/LoRA 0.5;
  Ágil HQ 8 pasos; NSFW HQ LoRA 0.8. **Salud en Colab** (smoke 2026-10-25, 7/7): `grok_style_hq` 33.7 s,
  `agil_solo_hq` 12.5 s, `agil_nsfw_hq` 12.4 s, `agil_moody_hq` 29.8 s,
  `dirty_realism_hq` 19.8 s (B; A 23.5 s), `grok_edit_hq` 30.1 s
  (54.7 s en frío) y `dirty_edit_hq` 52.9 s (67.3 s en frío). El checkpoint Dirty
  (13.14 GB) y la LoRA de identidad (1.83 GB) se instalaron en la VM el 2026-10-25.
  A/B 2026-10-25 (seed 77777): se adopta B en ambos (Dirty 10/cfg 1.0; Grok refine
  0.25) por una textura un poco más suave; A queda como referencia.
  El bot usa `COMFYUI_WORKFLOW_SOURCE=embed`, así que los
  cambios de template aplican sin desplegar al box.
- **Ágil Edit reemplazado (`agil_edit_qwen`, 2026-10-29, commit directo `7c018bf`)**: el grafo pasa
  de Qwen-Image-Edit-2511 GGUF Q4_K_M a **Qwen-Image-Edit-2509 fp8** (`qwen_image_edit_2509_fp8_e4m3fn`)
  con la LoRA **Qwen-Image-Edit-2509-Lightning-4steps**. Un `ComfySwitchNode` (booleano `433:443`)
  alterna Lightning (4 pasos / cfg 1.0, el valor del template) y base (20 pasos / cfg 4.0). El `_meta`
  apunta a los ids del nuevo export: positivo `433:111`, negativo `433:110`, seed `433:3`, save `469`
  y fuente `78` (`LoadImage` → `FluxKontextImageScale`). Las entradas anteriores que describen
  Ágil Edit como 2511 GGUF quedan como histórico. Con `COMFYUI_WORKFLOW_SOURCE=embed` el repo es
  la fuente de verdad; en la etapa systemd aplicar el cambio incluía reiniciar `grok-bot.service`,
  hoy reinicia el contenedor `grokv2-bot` (`stackctl restart grokv2 bot --yes` o `deploy.sh grokv2`,
  con aprobación) (skill `comfy-add-flow`, modo «reemplazar»).
- **Ágil Edit HQ + vuelta a 2511 (`agil_edit_hq` nuevo, `agil_edit_qwen` retocado, 2026-10-30)**:
  el flujo de edición por defecto vuelve a **Qwen-Image-Edit-2511**, ahora en **fp8mixed**
  (antes 2509 fp8 desde `7c018bf`; el 2511 anterior era GGUF Q4_K_M), portado a mano de la
  plantilla oficial `image_qwen_image_edit_2511`: se añaden los dos
  `FluxKontextMultiReferenceLatentMethod` (`index_timestep_zero`, positivo y negativo),
  `ModelSamplingAuraFlow` shift **3.1**, `CFGNorm` 1/`pre_cfg` false y la rama base pasa a
  **40 pasos / cfg 3.0** (la plantilla oficial usa cfg 3, no 4). Cambia además el
  `_meta.timeout` de 600 a **900 s**: medido en el box, una primera pasada en frío (20 GB desde
  Drive) tardó **585,5 s** con 2509 y **456,3 s** con 2511, así que 600 s dejaba el flujo al
  borde. En caliente la rama base tarda ~79 s de muestreo.
  Se registra además **`agil_edit_hq`** («Ágil Edit (HQ A100)»), que usa el mismo grafo 2511
  con Lightning **apagado** (40 pasos / cfg 3.0), un **negativo** anti-plástico horneado
  (activo a cfg>1) y una etapa final **SeedVR2 7B int8 ×2** (`ResizeImageMaskNode` multiplier 2,
  tiles 512/128, `SeedVR2PostProcessing` = `lab`) → PNG ~4 MP. Medido con seed 4242 sobre una
  fuente de `agil_solo`: **208,7 s en frío** (carga del modelo SeedVR2) y ~4,2 MP de salida;
  SeedVR2 resultó **estructuralmente fiel** (RMSE 1,9 % contra la salida de 1 MP en un recorte
  al 100 % de la cara) y aporta detalle real al mirar al 100 %. Los flujos `*_hq` de texto
  (`agil_solo_hq`, `agil_moody_hq`) encadenan ahora a `agil_edit_hq` con el botón «Editar».
  **A/B del envoltorio de prompt (descartado)**: mismo seed, añadir
  «Photorealistic, natural skin texture, visible pores, no retouching» al prompt bajó la
  microtextura del recorte (edge_std 0,0673 → 0,0648); no se añade prefijo/sufijo automático
  al resolver. Con `COMFYUI_WORKFLOW_SOURCE=embed` el repo es la fuente de verdad; en la
  etapa systemd aplicar el cambio incluía reiniciar `grok-bot.service`, hoy reinicia el
  contenedor `grokv2-bot` (ver §4.2 y `docs/CONTENEDORES.md`).
- **Pesos bf16 restaurados en el runtime Colab (2026-10-30)**: la VM recreada había perdido
  `krea2_turbo_bf16` y `qwen3vl_4b_bf16`, así que **los 7 flujos `*_hq` fallaban** con
  `value_not_in_list`. Se descargaron de `Comfy-Org/Krea-2` (26,3 GB + 8,9 GB) y la
  comprobación cruzada de plantillas contra `GET /models/*` vuelve a dar 0 flujos de menú con
  pesos faltantes. Quedan como legacy/ocultos `instantid_sdxl`, `flux1_dev_t2i`,
  `qwen21_t2i` y los `ohwx_*` (fuera de los perfiles activos). `face_detail_impact`
  («Detalle cara») queda **retirado** (2026-11-09): arquitectura SDXL/Impact antigua, sin
  pesos en ningún perfil y sin botón en el resultado.
- **Set Krea unificado en fp8 + retiro temporal de Dirty* (2026-11-07)**: todos los flujos
  que corren Krea2 Turbo comparten **los mismos archivos** `krea2_turbo_fp8_scaled.safetensors`
  + `qwen3vl_4b_fp8_scaled.safetensors` + `qwen_image_vae.safetensors`, incluidos los `*_hq` y
  `agil_solo_edit`. Así cambiar de flujo no obliga a ComfyUI a cargar otra copia del mismo peso.
  `agil_moody` / `agil_moody_hq` conservan su UNET Moody propio y comparten el TE Krea.
  `donut_face` y `agil_edit_hq` mantienen su familia (Krea con extras y
  Qwen-Image-Edit fp8mixed). Los flujos **Dirty\*** (`dirty_realism`, `dirty_edit`,
  `dirty_realism_hq`, `dirty_edit_hq`) y `ohwx_dirty_edit` quedan **retirados temporalmente**:
  ids fuera de `COMFYUI_FLOWS`, templates en `workflows/templates/_disabled/` y checkpoint
  Dirty fuera de `descargar_local.py`. Una config guardada con un id retirado cae al flujo
  default (`agil_solo_edit` desde 2026-11-18). Reactivar = devolver las entradas a la tupla y mover los JSON de
  vuelta a `templates/`.
- **Preparación del box Vast RTX 5000 Ada (2026-11-08)**: instancia de 32 GB VRAM, 125 GB
  de RAM y 212 GB de disco; el set Krea canónico es **fp8** (`krea2_turbo_fp8_scaled` +
  `qwen3vl_4b_fp8_scaled`), que sí entra residente (17,1 GB). Los pesos de `agil_moody_hq`
  (`Moody-Krea-Mix-v7_00002__clean_fp8` + `Krea2-realism-V2`) forman parte del perfil `l4`;
  los de `face_detail_impact` ya no se descargan porque la función se retiró el 2026-11-09.
  Los templates del repo se mantienen en fp8; el bf16 de la A100 vive ahora en el perfil
  `a100` (ver el punto siguiente).
- **Perfiles de pesos por GPU (2026-11-09)**: el cuaderno y el bot dejan de usar una lista
  fija. `workflows/profiles/{a100,l4,t4}.json` declara flujos, pesos, sustituciones,
  symlinks y parches; `profiles.apply_profile()` adapta la plantilla base (bf16 en `a100`,
  Qwen Edit GGUF en `l4`, Krea GGUF Q4 en `t4`) y cambia `UNETLoader` → `UnetLoaderGGUF`
  cuando el archivo acaba en `.gguf`. El cuaderno detecta la GPU con `torch`; el bot con
  `/system_stats` (`COMFYUI_PERFIL=auto`), filtra el menú y cae al `default_flow` si el
  flujo guardado no existe en esa tarjeta. `t4` solo ofrece `agil_solo` y
  `agil_solo_edit`. Detalle en `docs/comfyui/PERFILES_GPU.md`.
- **MiniMax H3 (`minimax_h3_i2v`, 2026-10-04, commit directo `f6bbae3`)**: se registra en
  `COMFYUI_FLOWS` como flujo de video (también en `COMFY_VIDEO_MODELS`). Desde `737944c`
  quedó en `COMFYUI_MENU_HIDDEN_FLOWS`; desde `18bc56c` tiene plantilla y vuelve a estar
  visible en `/config`, y solo el perfil `a100` lo incluye (`l4` y `t4` no lo ofrecen).
- **Alcance actual**: **22 flujos registrados** en `COMFYUI_FLOWS`; el menú depende del
  perfil de GPU: **13 visibles en `a100`** (catálogo completo menos ocultos; incluye
  MiniMax H3), **11 en una L4 de 24 GB** y **12 en tarjetas `l4` con 28 GB o más**
  (`agil_edit_nsfw`, desde `237b0fc`, condicionado por `min_vram_gb`) y **7 en `t4`**;
  el resto son legacy/ocultos (`COMFYUI_MENU_HIDDEN_FLOWS`). Salud real de cada flujo y
  pesos instalados:
  `docs/comfyui/INVENTARIO_BOX_COLAB.md`; el inventario Vast queda como histórico.
- **Menú ágil consolidado + Ágil Solo Edit (2026-11-16)**: `grok_edit` se reemplaza por
  **`agil_solo_edit`** («Ágil Solo Edit»): mismo grafo krea2edit que corría Grok Style Edit,
  pero **sin la LoRA `grokstyle` ni la NSFW**, solo `krea2_identity_edit_v2`; sampler
  **er_sde/simple**, 10 pasos, cfg 1, 9:16 @ 1 MP. Así Ágil solo y Ágil Solo Edit comparten
  el mismo par UNET/TE Krea (cambiar de flujo no recarga pesos). El menú de la familia queda
  en **Ágil solo, Ágil Solo Edit y Ágil Moody** (+ sus HQ); salen del catálogo `grok_style`,
  `grok_edit`, `agil_nsfw`, `agil_edit_nsfw`, `agil_edit_qwen`, `grok_style_hq`,
  `agil_nsfw_hq` y `grok_edit_hq` (templates a `_disabled/`; una config guardada con esos
  ids cae al default). `agil_edit_hq` (Qwen 2511 + SeedVR2) se conserva como edición HQ.
  Los perfiles y `provision_vast_box.sh` descargan `krea2_identity_edit_v2.safetensors` (HF);
  `grokstyle_krea2_v2` sigue disponible para los flujos ocultos/legacy que aún la usan.
  Nuevo `COMFYUI_MENU_FLOWS` (CSV) para acotar el menú por box sin tocar el perfil.
- **Reintegro de Ágil Edit NSFW (Qwen) (2026-11-20)**: `agil_edit_nsfw` vuelve al
  catálogo como **«Ágil Edit NSFW (Qwen)»** y **convive** con `agil_solo_edit` (Krea):
  no sustituye a nadie. Regresa su `templates/agil_edit_nsfw.json` (checkpoint
  all-in-one `Qwen-Rapid-AIO-NSFW-v23`, foto obligatoria, 4 pasos, cfg 1) y su descarga
  en los perfiles `a100`/`l4` y en `provision_vast_box.sh`; `t4` sigue sin él (el
  checkpoint de ~25 GB no cabe en 16 GB).
- **MiniMax H3 por modalidad (2026-11-24)**: `minimax_h3_i2v` se muestra como
  **«MiniMax H3 Video»** y se registran dos flujos de imagen que comparten modelo:
  **`minimax_h3_image`** («MiniMax H3 Imagen», el visible) y **`minimax_h3_t2i`**
  (hermano solo-texto, oculto en el menú). El modelo genera y edita, así que el flujo
  visible **acepta texto o una foto de referencia**: con foto corre el grafo de edición
  (resolución derivada de la foto, 8 MP múltiplo de 32); sin foto, el provider cae al
  hermano T2I por `COMFYUI_TEXT_FALLBACKS` (`ResolutionSelector` 9:16 @ 8 MP múltiplo
  de 32). Ambos usan UNET `minimax_h3_image_pruned_int8_convrot` + TE
  `qwen3vl_32b_heretic_minimax_h3_nvfp4` (heretic/uncensored, 2026-11-27; el video
  sigue con el `qwen3vl_32b_minimax_h3_nvfp4_awq` original) + `minimax_h3_image_vae_fp16`,
  euler/simple 6 pasos cfg 1 y el PE heretic por defecto (`TextGenerateV2` con
  `p-h3-image_prompt_upsampler_heretic_w4a8`, upsampler Qwen3.5-9B sin censura);
  el T2I usa el `task_prompt` oficial de
  `MiniMaxAI/MiniMax-H3-Image-PE/prompt/t2i`. Los prompts del PE (sistema y tarea,
  nodos 36 y 39) llevan una **dirección erótica permanente** —adultos 25+, sin
  menores, personas reales ni no consentimiento— que empuja cada expansión hacia
  sensualismo y erotismo, incluso con prompts neutros. El LoRA **CROWN Douyin Influencer**
  (r16 slim, trigger `dy_chunyu_yujie`) queda **instalado en el box pero fuera del
  template**: se agrega por flujo desde `/config` → 🎨 LoRAs (stack extra con strength
  ajustable), así el flujo base corre solo con el modelo. El **expansor de prompt**
  (PE, modelo Qwen 9B) se puede apagar por usuario desde `/config` (botón
  🧠 Expansor de prompt, solo visible en flujos que lo declaran): apagado, el grafo
  usa el prompt crudo y no ejecuta el 9B; el default sigue encendido. Con el PE
  encendido, el **prompt expandido** (el `expanded_caption` que generó Qwen) se
  devuelve **junto a la imagen en un mensaje aparte**, completo —dividido en chunks de
  4096— y como respuesta a la foto. Se lee del `PreviewAny` (nodo 37) que alimenta la
  condicional positiva vía `/history` (`prompt_text_node` en `_meta`); no se muestra
  cuando el PE está apagado ni cuando el texto coincide con el prompt del usuario.
  Los tres pesos nuevos están en `weights` de los perfiles **`a100` y `l4`** (HF
  `Comfy-Org/MiniMax-H3-Image`); en L4 el grafo descarga/offloadea pesos y va lento,
  lo cual se acepta.
- **MiniMax H3 Video turbo por LoRA (2026-11-28)**: `minimax_h3_i2v` se reemplaza por
  el grafo nuevo (i2v 9:16 @ 0.4 MP, ~6 s @24fps con audio nativo) que **ya no hornea
  el turbo**. Por defecto corre con el UNET `minimax_h3_fl2va_pruned_int8_convrot` a
  **20 pasos** y el VAE de video `minimax_h3_video_vae_int8_convrot`. Los LoRAs
  **turbo 4-step** (`minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16`) y **8-step**
  (`minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16`) se eligen desde el **stack de
  LoRAs del flujo** (`/config` → 🎨 LoRAs) y el provider ajusta los pasos: el `_meta`
  declara `steps_node` (el `PrimitiveInt` cableado a `BasicScheduler.steps`) y
  `lora_steps` (nombre de LoRA → pasos); `steps_for_loras` detecta el turbo en el
  stack y `render(steps=...)` escribe 4 u 8. Sin turbo, el flujo queda en 20 pasos
  base. Sigue **exigiendo foto** (`requires_source`): la imagen subida entra como
  `first_frame` de `MiniMaxH3ImageToVideo` y el prompt va a su input `prompt`. El
  seed aleatorio se escribe en `RandomNoise.noise_seed`. Los dos LoRAs y el VAE int8
  están en `weights` del perfil `a100` (HF `Comfy-Org/MiniMax-H3`); el VAE fp16
  anterior sale de ese perfil. Los nodos huérfanos del export
  (`ImageScaleToTotalPixels` sin input y su `GetImageSize`) se descartan.
- **Edición Krea más rápida en T4 (2026-11-30)**: `agil_solo_edit`, su clon
  `agil_moody_edit` y `agil_general_edit` adoptan la geometría del workflow de CGPIXEL: la
  foto se reescala a **1024 px de alto** (aspecto original, `ResizeImageMaskNode` +
  `GetImageSize`) y el `EmptySD3LatentImage` toma ese tamaño, en vez de forzar 9:16 @
  1 MP; los dos primeros bajan además a **8 pasos** (General ya los tenía). Con el mismo
  grafo, en la T4 el UNET GGUF Q4 de Krea medía **242 s** y el fp8 **190 s** (el dequant
  por capa de ComfyUI-GGUF lo hace más lento), así que el perfil `t4` pasa de
  `Krea-2-Turbo-Q4_K_M.gguf` a `krea2_turbo_fp8_scaled.safetensors`; Moody conserva su
  GGUF Q4_0. Referencia medida en el box: el flujo del autor a 1024 px/8 pasos corre en
  **71–115 s**; el bot a 1 MP/10 pasos, **185–192 s**. Un stack de LoRAs del usuario sigue
  añadiendo carga y no forma parte de la comparación.

### Flujos degradados D8 — ninguno (wave-2/R4 resuelta 2026-09-05)

`D8_COMMANDS == ()` (tupla residual vacía en `telegram/handlers/_common.py`). No queda
ningún flujo de grok cableado a mensaje D8 de no-disponible por falta de backing: las
constantes `D8_*` (`D8_INTEGRATE_MSG`, `D8_ALBUM_MSG`, `D8_LONG_PROMPT_MSG`,
`D8_FACESWAP_MSG`, `D8_REPLY_NO_PHOTO`, `D8_CMD_MSG`), `_PACK_NEW_D8`, `is_d8_command` y
`_cmd_unavailable` están ausentes de `src/`+`tests/`. Si un provider no está configurado,
la degradación es `ProviderNotConfiguredError` user-safe (no un comando D8).

---

## 3. Pendientes / follow-ups (actualizado 2026-09-05 — wave de hardening R8/R9/R10 y wave-2/R4 cerradas)

Wave de hardening cerrada por decisión de producto (bot privado single-owner): R8, R9 y R10
resueltos; wave-2/R4 resuelta (R4 abajo). Ver commits y cierre en
`.grok/agent-memory/residuals/grokv2-rearch.md`.

| ID | Pendiente | Clase | Estado / Acción sugerida |
|---|---|---|---|
| **R8** | Botón "Regenerar" no scopeado al owner | hardening | **Resuelto** — `c25c1fe` (`owner_uid` en refs + validación en `regen`). |
| **R9** | Sin límites de uso + perímetro | hardening / decisión | **Cerrado por decisión** — sin tope de procesos ni cuota horaria (`2bbfdd3`, `5900809`); gate SOLO chat privado + aviso de allowlist abierta (`5e9e88b`). |
| **R10** | Tope 50MB duplicado; URL firmada | hardening / decisión | **Resuelto** — `096dd0d` (tope único `MAX_MEDIA_BYTES`); la URL se muestra: camino de recuperación por decisión del owner. |
| **R4** | Flujos degradados D8 (§2) — 9 flujos sin backing | follow-up de producto (wave 2) | **Resuelto (wave-2/R4, 2026-09-05)** — `fa2d1e0`→`841df64`, suite **653 passed**, review-loops 0-issues. Item 1 utilidades (`fa2d1e0`→`681ba13`): pack JSON en `/listas`, long-prompt >1020, álbumes, `/estado` tarjeta. Item 2 Face Swap (`db8a43b`→`3d0dc37`): `/cambiar_source` + confirm single/batch. Item 3 edición `/s` (`fd8dd43`→`841df64`): `/cambiar_referencia` + regen integrate. `D8_COMMANDS == ()`; §2 sin flujos degradados. |
| **Deploy** | grokV2 como bot permanente | decisión de deploy (owner) | **Resuelto 2026-09-04 (histórico; superseded 2026-12-17)** — `grok-bot.service` repunteado a grokV2 (`.venv/bin/grokbot`), administrado por el shell `grokbot`; `enable`+start, lingering activo, allowlist activa desde `.env` (detalle abajo). v1 decommissioned (unidad respaldada). **Actual:** producción en contenedor `grokv2-bot` (stack `/home/ubuntu/stacks/grokv2`); `grok-bot.service` `inactive`/`disabled`; ver §4.2 y `docs/CONTENEDORES.md`. |
| **Smoke live** | Probar con infraestructura real | follow-up (owner) | **Completado 2026-09-04** con credenciales reales de grok v1: bug del panel `/config` corregido (nota abajo) y recorrido §4.3 validado por el owner — **todo ok** (sesión 36 updates, 0 errores). Pendiente: decidir el deploy (abajo). |
| **T1** | Mostrar el **tiempo que tarda cada generación** (hoy NO se muestra) | follow-up de producto (request del owner, uso real 2026-09-05) | **Pendiente** — añadir el elapsed time al terminal/status de generación (single, batch, video, refine, faceswap, `/s`) y al terminal de resultados. |
| **T2** | ComfyUI por API HTTP/WS — flujos y plantillas | slice de integración (2026-09-05, `aa65651`→`e5ead0e`; **`b95dccd` flujos**, **`ca37e72` Donut Face**) | **Avance**: túnel + cliente (REST/WS) + provider HTTP + plantillas API-format self-describables, **manejo por flujos** (`b95dccd`: `/config` lista los flujos por nombre; fuera catálogo modelo/LoRA/refine). **Flujos operativos**: **Grok Style** (txt2img), **Donut Face** (`ca37e72`, krea2 + upscale + face detailer) y los ágiles **Ágil solo** / **Ágil NSFW** (`622ee5e`, krea2 turbo single-pass 896×1600, sin LoRA / con `Krea2NSFWV4`), todos **validados en vivo** (imagen real PNG). **Pendiente**: más flujos cuando haya pesos en el box — video (`wan_i2v`/`minimax_i2v`), variantes con foto/img2img (cada uno = template `_meta` + `COMFYUI_FLOWS`, contrato §5 de `AVANCE_VAST_HTTP.md`). **Refine fuera del alcance (dormido)**. Detalle: `docs/comfyui/AVANCE_VAST_HTTP.md`. |
| R1/R2 | Baseline sucio de `grok/**` + DeprecationWarnings pytest-asyncio (Py3.14) | out-of-scope | cosmético / no tocar |

Registro detallado con origen y archivos: `.grok/agent-memory/residuals/grokv2-rearch.md`
(proceso, no commiteado en el detalle por convención de artefactos de pool).

**Wave-2/R4 — flujos R4 operativos (2026-09-05):** la wave rearch dejó 9 flujos de grok
degradando D8 (§2). La wave-2 los habilitó en 3 ítems con parity de copy byte-byte
(seams de providers/repos, use cases en `application`, handlers de presentación, tests
0-mock) y retiró el registro D8 del árbol:

- **Item 1 — utilidades** (`fa2d1e0`→`681ba13`, suite 521→556): pack JSON en `/listas`,
  long-prompt collection (>1020), álbumes/media groups con edición secuencial, `/estado`
  como tarjeta de configuración.
- **Item 2 — Face Swap** (`db8a43b`→`3d0dc37`, suite →613): `/cambiar_source`, modo
  faceswap, swap Replicate de 2 imágenes con confirm single/batch y cancel, fallback
  foto-a-foto del media group.
- **Item 3 — edición con referencia `/s`** (`fd8dd43`→`841df64`, suite →653):
  `/cambiar_referencia`, `/s` en single/álbum/long-prompt/regen-integrate con prereq
  provider xAI, retiro total de D8.

Suite final **653 passed** (521→556→613→653). Detalle: SUMMARYs en
`.planning/quick/20260904-grokv2-r4-item{1,2,3}/`, reviews en
`.grok/agent-memory/review/`, learnings en `.grok/agent-memory/documentador/`.

**Smoke live — hallazgo corregido y validación completa (2026-09-04):** el panel de
`/config` se re-renderizaba con la config del PROPIO BOT en vez de la del dueño: en Telegram
real el mensaje del panel (bot-sent) lleva `from_user` = el bot, y los showers leían
`get_config(target.from_user.id)` → la pantalla siempre mostraba el default (Grok Imagine /
Kie / Alta calidad) sin importar el tap; seedream/faceswap "volvían" a Grok Imagine y
video/ComfyUI parecían no cambiar (la generación sí usaba el modelo correcto). Los **519
tests offline NO lo veían**: los fakes de telegram construyen el mensaje del panel con
`from_user` = el dueño. Fix `742b566` (`uid` explícito en los showers) + 2 regresiones que
simulan el mensaje del bot (from_user = bot). Suite **521 passed**. Tras el fix el owner
validó en vivo el recorrido completo de §4.3 y reportó **todo ok** (36 updates manejados,
0 errores). Registro completo en el residual registry.

**Replicate i2i — hallazgo 2026-09-06:** la conexión con la API está sana (token válido,
`POST /v1/predictions` 201). Face Swap y Seedream t2i llegan bien. La edición de foto con
Grok Imagine vía Replicate fallaba: el provider enviaba un `BytesIO` **sin nombre**, el SDK
lo codificaba como `application/octet-stream` (`.bin`) y el modelo respondía
`Invalid image format '.bin'`. Eso se envolvía como error transitorio y el retry de imagen
disparaba predicciones extra + HTTP 429. Fix: buffer con extensión según magic bytes
(paridad grok `image_data.name`) y `ModelError` de predicción mapeado a
`ProviderGenerationError` (terminal, sin retry). En la etapa systemd aplicaba al
reiniciar `grok-bot.service`; hoy el equivalente es reiniciar/desplegar el contenedor
`grokv2-bot` (ver §4.2 y `docs/CONTENEDORES.md`).

- **Flujo por defecto = `agil_solo_edit` (2026-11-18)**: `COMFYUI_FLOWS` lo pone primero
  (de ahí sale `DEFAULT_COMFYUI_MODEL`, el botón ✅ del menú y el fallback de una config
  guardada con un id retirado) y los tres perfiles de pesos (`t4/l4/a100`) lo declaran como
  `default_flow`. Motivo: edit acepta prompt **y** foto, y comparte modelo con `agil_solo`;
  el cuaderno sin Drive lo descarga primero (VAE, LoRA de identidad, TE, UNET). Un prompt de
  texto sin foto no falla: el provider cae a su hermano de texto (`COMFYUI_TEXT_FALLBACKS`:
  `agil_solo_edit` → `agil_solo`, `agil_edit_hq` → `agil_solo_hq`, `ohwx_edit` → `ohwx_krea2`)
  y genera desde el prompt. Con foto se queda en el flujo de edición. Suite **932 passed**.

---

## 4. ¿Listo para arrancar?

**Código: sí.** El entrypoint `grokbot` (`main.run()`) hace polling con fail-fast claro;
la suite completa vigente tiene **979 passed** al corte del 2026-12-17 en contenedor
aislado. Para levantarlo **en vivo** se necesita:

### 1. Credenciales (fail-fast al boot)

Para **desarrollo local**, copia `.env.example` → `.env` y completa valores. En
**producción**, los secretos viven en `/home/ubuntu/stacks/grokv2/secrets/` y se montan
en `/run/secrets` (los exporta `entrypoint.sh`); no hay que copiarlos al `.env` del repo
para el contenedor. **Obligatorias**: `TELEGRAM_BOT_TOKEN`, `REPLICATE_API_TOKEN`,
`XAI_API_KEY`. **Opcionales**: `KIE_API_KEY`, `COMFYUI_HOST`/`PORT`
(vacíos = provider deshabilitado; el registry degrada a `ProviderNotConfiguredError`
user-safe). Sin obligatorias el boot sale con código 2 listando solo nombres de campo.

```bash
# Desarrollo local (nunca junto al contenedor de producción)
cp .env.example .env   # y completar los valores
.venv/bin/grokbot      # arranca polling
```

### 2. Decisión de deploy actual (contenedores)

**Estado actual (corte 2026-12-17 16:07 UTC):** producción corre en Docker en el stack
`/home/ubuntu/stacks/grokv2/` como el servicio `bot` / contenedor `grokv2-bot`
(`network_mode: host` para reutilizar el túnel SSH `colab-comfy` en `127.0.0.1:8188`;
sin puertos publicados). `data/` y `tmp/` son bind mounts en las mismas rutas absolutas
del host, por lo que no hubo migración de datos. El servicio systemd del host
`grok-bot.service` quedó **`inactive` y `disabled`**. Detalle completo, mounts, secretos,
verificación, despliegue y rollback de emergencia: `docs/CONTENEDORES.md`.

- **Nunca** ejecutes el contenedor y el servicio systemd/host a la vez (doble polling
  `409`; doble sesión de Colab `429`). No reactives `grok-bot.service` salvo rollback de
  emergencia documentado y con aprobación explícita.
- Operación de lectura: `/home/ubuntu/stacks/scripts/stackctl ps grokv2`,
  `stackctl health grokv2`, `stackctl logs grokv2 bot`. Mutaciones (reiniciar, levantar,
  detener, desplegar) requieren aprobación explícita; prohibido `down`, `down -v`,
  `docker volume rm`, `docker rm -f` y `prune`.
- Despliegue versionado: `/home/ubuntu/stacks/scripts/deploy.sh grokv2 [--tag <version>] [--skip-build] [--dry-run]`
  (con aprobación; sin PostgreSQL omite backup previo; tag `YYYYMMDD-<shortsha>` por
  defecto; healthcheck, smoke y rollback automático a `.last_successful_tag`). Un `push`
  a `master` dispara auto-deploy vía webhook de GitHub → Komodo → `autodeploy.sh grokv2`
  → `deploy.sh grokv2`; si hay cambios locales sin commit en archivos versionados,
  autodeploy aborta y avisa por Telegram. Cada cambio se commitea y se pushea a
  `master`; deja el repo limpio antes de empujar.
- El healthcheck solo comprueba que el proceso `grokbot` siga vivo; no verifica
  Telegram. La verificación funcional es el log `grokbot listo ... Modo: polling` y una
  interacción real en Telegram.
- **`ALLOWED_TELEGRAM_IDS`**: con allowlist vacía el bot queda abierto a quien te escriba
  en privado (aviso en el boot); la operación real depende de la configuración no
  sensible del stack y de los secretos montados en `/run/secrets`.
- **`GROK_DATA_DIR`**: el stack define `GROK_DATA_DIR=/home/ubuntu/repos/grokV2/data`
  (misma ruta que el bind mount). En desarrollo local, el default sigue siendo `./data`
  relativo al cwd.
- Sin webhook (D9): solo polling. Sin límites de uso (por decisión): sin tope de procesos
  activos ni cuota horaria.

**Histórico (2026-09-04 a 2026-12-16/17) — deploy systemd:** grokV2 corrió como bot
permanente con la unidad systemd de usuario `grok-bot.service`
(`WorkingDirectory=/home/ubuntu/repos/grokV2`, `ExecStart=.venv/bin/grokbot`,
`enable` + `start` + lingering activo, administrable con el shell interactivo `grokbot`
con `grokbot status|start|stop|restart|logs|enable|disable` o el menú). Backup de la
unidad v1 en `grok-bot.service.bak-v1`. Esa etapa quedó **superseded** por el corte a
contenedores del 2026-12-17; las referencias dentro del historial de §2/§3/§5 describen
ese periodo.

### 3. Smoke live — EJECUTADO y validado (2026-09-04, registro histórico)

Los tests son **0-red por política**: ningún endpoint real ni el envío real a Telegram se
tocó en la suite. El smoke con infraestructura REAL sí se hizo (credenciales de grok v1
copiadas a `.env`, servicio v1 detenido → sin conflicto de polling) y el owner **validó todo
el recorrido: todo ok** (36 updates manejados, 0 errores). Lo que se usó, pieza por pieza
(queda como registro histórico del recorrido validado con systemd; no repitas
`.venv/bin/grokbot` en producción porque el bot corre en contenedor):

**a) Credenciales / entorno (las mismas que ya usa el bot en `.env`):**
1. `TELEGRAM_BOT_TOKEN` — token real del bot (BotFather). **Mueve el bot real al arrancar.**
2. Tu **ID numérico de Telegram** (owner) — para escribirle al bot en privado y para
   `ALLOWED_TELEGRAM_IDS`. Sin él el smoke no puede enviarte nada ni afirmar que el bot es
   tuyo. Conseguirlo: escribe a @userinfobot y léelo de su respuesta.
3. `XAI_API_KEY` — para el modelo Grok Imagine (imagen xai/grok).
4. `REPLICATE_API_TOKEN` — para Seedream 5.0 y modelos de Replicate.
5. `KIE_API_KEY` — para Kie (grok, el default; y video de imagen).
6. `COMFYUI_HOST` (+ `PORT` si no es 22) — host SSH de tu box de ComfyUI; solo hace falta si
   quieres probar multipose / refine 2-stage / modelos comfyui.
7. `GROK_DATA_DIR` — ruta absoluta del data dir (no dejar el `./data` relativo).

**b) Pasos interactivos en Telegram (recorrido ejecutado y validado por el owner):**
1. Arrancar con `ALLOWED_TELEGRAM_IDS=<tu id>` y el entorno de (a): `.venv/bin/grokbot`.
2. En privado: `/start` → debe responder con el estado actual.
3. Prompt de texto → confirmar (botón) → esperar la imagen real → debe llegar como foto.
4. Tocar **Regenerar** bajo esa imagen → debe regenerar (owner correcto).
5. `/config` → cambiar de modelo a `seedream` → prompt → imagen por Replicate.
6. Foto + caption de edición → imagen editada (Kie o el provider configurado).
7. Video: `grok_video` o ComfyUI video → llega un video; si Telegram lo rechaza por tamaño,
   el mensaje ofrece el enlace de recuperación.
8. ComfyUI: `/config` → modelo comfyui multipose/refine → confirmación de refine (botón) →
   refinada.
9. `/listas` y `/variables 3` → batch de 3 (con cancel en medio, opcional).

Cada proveedor se valida con un job real; si un provider falla, el mensaje degrada user-safe
(eso también es parte del smoke: ver que el error llega limpio). En esta corrida no hubo
ningún error ni degradación inesperada.

### 4. (Opcional) Harness live automatizable

Se puede añadir un runner opt-in (p. ej. `tools/live_smoke.py`) que ejecute un job por
proveedor con los providers REALES escribiendo el media a disco (sin Telegram), útil para
validar credenciales xai/replicate/kie/comfyui de forma repetible; el tramo de Telegram
(botones/media) se mantiene manual. No se incluye todavía: requiere decidir dónde vive y no
debe correr sin las credenciales de (a).

---

## 5. Cómo se construyó (trazabilidad corta)

- Pipeline hardener-agile: las 6 fases SPEC como **ítems del pool** (cada una con
  impacto→planner→executor→arch→test-guardian→tests+commit-gate) y el **review-loop de
  3 reviewers únicamente al cierre** sobre el diff acumulado de los 6 ítems.
- Review de cierre: 18 hallazgos crudos → **14 únicos (C1–C15)**: 12 fixed + 3 wontfix→
  residuales (R8/R9/R10) + 1 nit re-abierto (C15) → fixed en `2f7ab39`. **0 issues en
  Round 3**.
- Progresión de suite por gate: 48→204→300→302→304→482→487→493→502→503→511→**513**.
- Wave de hardening R8/R9/R10 (2026-09-04, decisión del owner): 513→514 (R10 `096dd0d`)→521
  (R8 `c25c1fe`)→**519** (R9 `2bbfdd3`+`5900809`+`5e9e88b`, elimina los tests de los límites).
- Smoke live (2026-09-04, infra real con credenciales de grok v1): 519→**521** — hallazgo:
  el panel de `/config` se re-renderizaba con la config del BOT (mensaje del bot con
  `from_user` = el bot) en vez de la del dueño; fix `742b566` + 2 regresiones que simulan el
  mensaje del bot. **Validación final del owner: todo ok** — recorrido §4.3 completo con
  36 updates manejados y 0 errores. Registro: `.grok/agent-memory/residuals/grokv2-rearch.md`.
- Wave-2/R4 (2026-09-05): 521→**653** — los 9 flujos D8 (R4) habilitados en 3 ítems con
  parity de copy grok: Item 1 utilidades →556, Item 2 Face Swap →613, Item 3 edición `/s`
  →653. Review-loop por ítem hasta 0 issues (R1: Item1 7 opens / 2 rounds, Item2 6+1 /
  3 rounds, Item3 6+1 / 3 rounds). `D8_COMMANDS == ()`.
- Slice ComfyUI HTTP/WS (2026-09-05, suite 653): `aa65651` transporte+cliente (túnel SSH
  local-forward + API REST/WS nativa con tests), `e5ead0e` provider sobre HTTP con
  plantillas API-format (`workflows/resolver.py` + `templates/krea2_t2i.json`) y borrado
  del camino SSH (`ssh_client.py`/`gen_comfy.py`); **refine fuera del alcance (dormido)**.
  Validado en vivo contra el box (imagen krea2 real). Detalle: `docs/comfyui/AVANCE_VAST_HTTP.md`.
- Manejo por flujos (2026-09-05, suite 653): `b95dccd` — ComfyUI se selecciona por **flujo
  por nombre** (hoy **Grok Style**): templates self-describables (`_meta`) descubiertos por
  `flows()`/`get_flow()`, `ComfyUIConfig.model` = id de flujo (`domain.COMFYUI_FLOWS`),
  `/config` lista el flujo (fuera modelo/LoRA/refine legacy del catálogo), provider valida el
  id (M1). Captions/`/estado` muestran "Grok Style". Suite **653 passed**.
- Flujo Donut Face (2026-09-05, suite 655): `ca37e72` — export del canvas de Krea2 +
  upscale + DonutFaceDetailer normalizado a template (`_meta`: prompt en Wildcard "Everything
  Else", salida = nodo 914, timeout 2400). Generaliza el contrato de flujo: `positive_input`
  (no solo `text`), `timeout` por flujo y descarte del `_meta` por nodo del export. Cablea
  explícito los inputs que "Anything Everywhere" no materializa en modo API (vae /
  bbox_detector / sam_model_opt / model). **Validado en vivo** contra el box (imagen final
  real). Suite **655 passed**.
- Flujos ágiles ComfyUI (2026-09-05, suite 659): `622ee5e` — dos flujos krea2 turbo
  fp8_scaled single-pass a 896×1600 fijos (8 pasos, cfg 1, euler/simple) validados en vivo
  contra el box (~40% más rápidos): **Ágil solo** (`agil_solo.json`, sin LoRA) y **Ágil NSFW**
  (`agil_nsfw.json`, con la LoRA `Krea2NSFWV4.safetensors` @1.0); SOLO txt2img, sin
  ResolutionSelector. `/config` de ComfyUI pasa a listar 4 flujos. Suite **659 passed**.
- Artefactos de proceso (sin commit, untracked por convención del pool):
  `.planning/quick/20260903-grokv2-rearch/CLOSURE.md` (resultado + learnings),
  `.grok/agent-memory/review/grokv2-rearch-poolclose.md` (review completo),
  `.grok/agent-memory/residuals/grokv2-rearch.md` (registry final, sí trackeado).

## Semillas ComfyUI (2026-11-03)

`/config` muestra la política de semilla y permite elegir aleatoria por imagen,
aleatoria por lote o fija con el último número guardado. `/semilla` consulta el
estado; `/semilla aleatoria`, `/semilla lote` y `/semilla 123456` guardan la
preferencia por usuario. Se acepta 0 hasta 9223372036854775807. Sesiones anteriores
conservan aleatoria por imagen. Para activar consistencia de lote usar `/semilla lote`.

En modo lote, `/variables` y `/var` eligen una semilla al comenzar y la comparten
entre imágenes, etapas y reintentos. Cambiar la configuración durante un lote
ComfyUI afecta al siguiente lote. Fuera de un lote, este modo elige una semilla por
imagen. La semilla efectiva se muestra en el caption del resultado ComfyUI local
(fila `Semilla`) y queda en sus metadatos. El alcance es generación de imágenes: los
flujos ComfyUI de video siguen sorteando su semilla en el provider. La configuración
persiste; la semilla elegida por lote no reemplaza la última semilla fija guardada.
Los demás parámetros del sampler siguen en el flujo.

Propuesta de edición automática por flujo: `comfyui/KSAMPLER_DINAMICO.md`.

## LoRAs extra por Telegram (2026-11-10)

`/config` → ComfyUI → **🎨 LoRAs** permite apilar LoRAs sobre el flujo activo sin
editar templates ni usar la UI web. El diseño es **append-only**: los LoRAs
horneados del workflow (identidad, estilo, Lightning de pocos pasos) **nunca** se
sustituyen ni se quitan; el stack del usuario se inserta al final de la cadena de
modelo con `LoraLoaderModelOnly` y se aplica solo al modelo (el CLIP queda como el
flujo). Un stack vacío deja el grafo idéntico al de fábrica.

- **Catálogo**: se lee de `GET /models/loras` del box (cache 60 s). El usuario
  descarga el archivo y lo deja en `models/loras/`; no hay subida por Telegram.
- **UI**: catálogo paginado (8/página) y búsqueda por fragmento de nombre. Por
  LoRA: `−`/`+` ajusta la intensidad (0.0–2.0, paso 0.1, default 0.8), `🗑` lo
  quita, y tocar el nombre muestra el archivo completo. `↩ Vaciar stack` deja el
  flujo como de fábrica.
- **Persistencia**: `ComfyUIConfig.lora_stacks` por usuario y **por flujo**
  (`comfyui_lora_stacks` en `sessions.json`), máximo 5 LoRAs por flujo. Cambiar
  de flujo no arrastra el stack de otro; un flujo retirado conserva el suyo.
- **Inyección**: `workflows/loras.py` descubre el ancla (el MODEL que consume el
  sampler principal; prioriza el que consume la condición positiva y descarta la
  rama SeedVR2 de los flujos HQ). Si el sampler consume dos modelos (`model` +
  `edit_model`, caso Donut), el ancla es el ancestro común para que el stack no se
  aplique a medias. Un grafo sin enlace de modelo se rechaza con copy user-safe
  **antes** de encolar, nunca corre sin el LoRA en silencio.
- **Flujo resuelto, no pedido**: los stacks viajan como mapa por flujo y el
  provider aplica el del flujo que realmente corre. Si la GPU no soporta el flujo
  guardado y cae al default del perfil, **no** se inyecta el stack de otro flujo.
- **Carga**: cambiar de LoRA obliga a ComfyUI a recargar pesos; la pantalla lo
  avisa. Un archivo recién copiado puede tardar hasta 60 s en aparecer por la
  cache del catálogo.
- **Compatibilidad**: no se filtra por arquitectura (decisión del owner: el
  usuario sabe para qué modelo es cada archivo). Un LoRA incompatible lo rechaza
  ComfyUI con el mensaje genérico user-safe.
- **Flujos dinámicos**: no requiere tocar `_meta` ni templates; el ancla se
  autodetecta. Suite completa: **924 passed**.

Propuesta de edición automática por flujo: `comfyui/KSAMPLER_DINAMICO.md`.


## MiniMax H3, LoRAs de perfil y espera del túnel (2026-11-14)

Commits directos a `master`: `18bc56c` y `9121d6c`.

- **MiniMax H3 visible en `a100`** (`18bc56c`): `minimax_h3_i2v` ya tiene plantilla
  (`workflows/templates/minimax_h3_i2v.json`: vídeo i2v con audio, 640×1152, 144
  frames) y sale de `COMFYUI_MENU_HIDDEN_FLOWS`, así que aparece en el teclado de
  `/config`. Solo el perfil `a100` lo incluye (14 flujos en ese perfil) y descarga sus
  4 pesos de `Comfy-Org/MiniMax-H3`: `minimax_h3_fl2va_pruned_int8_convrot` (difusión),
  `qwen3vl_32b_minimax_h3_nvfp4_awq` (text encoder), `minimax_h3_video_vae_fp16` y
  `minimax_h3_audio_vae_fp32`. Esto reemplaza la nota de §2 que lo daba por oculto.
- **Semilla en `noise_seed`** (`18bc56c`): el resolver parchea la semilla tanto en el
  input `seed` (KSampler) como en `noise_seed` (`RandomNoise`/`KSamplerAdvanced`),
  siempre que sea un entero literal. Antes solo escribía `seed` y H3 repetía siempre la
  semilla 42 de la plantilla.
- **Espera del túnel SSH** (`18bc56c`): `SshLocalForward` ya no duerme 3 s fijos tras
  abrir el forward. Sondea el puerto local cada 0,2 s hasta que acepta conexiones, con
  techo de 15 s. Si ssh sigue vivo pero el puerto no abre en ese tiempo, cierra el
  túnel y responde con el mensaje user-safe de túnel caído. En boxes con ~200 ms de
  latencia el forward tardaba ~4 s y el primer request fallaba con «ComfyUI no está
  disponible en este momento».
- **LoRAs que usa el menú en los perfiles** (`9121d6c`): los flujos de imagen fallaban
  al validar cuando la config del usuario tenía un LoRA extra que no estaba en el box.
  - `a100`, `l4` y `t4` descargan `loras/RealisticSnapshotKrea2.safetensors`
    (Civitai 3084537, `auth=civitai`, 228 MB).
  - Nuevo symlink `loras/KNP_000003000.safetensors` → `Krea2NSFWV4.safetensors`: los
    flujos `agil_nsfw*` llevan horneado el segundo nombre y la config del usuario pide el
    primero; un solo archivo sirve a los dos.

## Ficha homogénea de resultados (2026-12-23)

Se unificó el caption de entrega de imágenes y videos (priorizando ComfyUI):

- **ComfyUI (imagen, edit, álbum y video)**:
  ```text
  Flujo: <nombre del flujo resuelto>
  Modelo: <nombre del archivo efectivo del modelo>
  LoRAs: ninguna | <archivo> (<peso>[, extra]), ...
  Semilla: <n> (aleatoria por imagen | aleatoria por lote | fija)
  Tiempo: <duración>
  ```
  - `Flujo`, `Modelo` y `LoRAs` salen de los metadatos **reales** de ejecución
    (`meta["flow_id"]`, `meta["flow_name"]`, `meta["model_name"]`,
    `meta["loras"]`, `meta["seed"]`, `meta["seed_mode"]`), extraídos del grafo
    efectivo post-perfil GPU (refleja sustituciones `bf16`/`.gguf` y fallbacks sin
    foto o de perfil) y antes de inyectar el stack del usuario (los LoRAs de
    usuario se marcan `extra`). Se omiten UNETs de upscale (`seedvr2_*`) como
    modelo principal.
  - En `/variables` y `/var` se conserva la fila `Prompt:` al final (truncada
    bajo 1024 caracteres) y `seed_mode="batch"` se preserva como
    `aleatoria por lote` en vez de colapsar a `fija`.
  - Si hay demasiados LoRAs, la fila se acorta con `(+N más)` para respetar el
    tope de 1024 caracteres de Telegram.
  - **MiniMax PE**: se mantiene el mensaje aparte `Prompt expandido:`
    respondiendo a la imagen entregada.
  - **ComfyUI video**: se corrigió el override que mostraba `Modelo: Base` (label
    de Grok Video); ahora muestra la ficha real del flujo ComfyUI.
- **No-ComfyUI (Grok Imagine, Nano Banana, Seedream, Grok Video)**: muestran
  siempre `Modelo:` (con proveedor/variante) + `Tiempo:` (y `Prompt:` en batch).
- **Face Swap**: añade caption (`Modelo: Face Swap` + `Tiempo:`) y responde
  (`reply_to_message_id`) a la foto disparadora (single, álbum y fallback).
  `FaceswapPending` conserva `source_message_id`.
- **Regenerar / long-prompt**: se mantiene `reply_to` actual (imagen previa en
  `Regenerar`, mensaje de texto del prompt en `long-prompt`).

## Retiro de flujos HQ y limpieza de pesos (2026-12-29)

- Se retiran del catálogo (`COMFYUI_FLOWS`) y de los perfiles `a100`/`l4` los tres
  flujos HQ (`agil_solo_hq`, `agil_moody_hq`, `agil_edit_hq`) y `agil_edit_nsfw`
  (Qwen-Rapid-AIO-NSFW v23). Sus templates quedan en
  `workflows/templates/_disabled/`.
- Pesos eliminados de `profiles/*.json`: `seedvr2_7b_int8_convrot`,
  `seedvr2_ema_vae_fp16`, `Krea2-realism-V2` (solo HQ) y
  `Qwen-Rapid-AIO-NSFW-v23` (solo `agil_edit_nsfw`). El perfil `a100` queda con
  **10 flujos / 28 pesos**; `l4` con **9 / 22**; `t4` sigue con **7 / 14**.
  Se conservan `RealisticSnapshotKrea2` y el alias `KNP_000003000` →
  `Krea2NSFWV4` porque alimentan LoRAs extra de la config del usuario.
- Las plantillas activas usan ya los nombres **bf16 canónicos**
  (`krea2_turbo_bf16`, `qwen3vl_4b_bf16`, `qwen_image_edit_2511_bf16`). Las
  sustituciones a `fp8_scaled`, `fp8mixed` o GGUF viven solo en `l4`/`t4`
  (`a100` ya no declara sustituciones). La auditoría no encontró duplicados por
  perfil: había un único peso por modelo y tarjeta; el par fp8/bf16 era el
  mecanismo de sustitución por GPU.
- `agil_solo_hq`, `agil_moody_hq`, `agil_edit_hq` y `agil_edit_nsfw` salen de
  `COMFYUI_EDIT_SIBLINGS`, `COMFYUI_TEXT_FALLBACKS` y del menú de Telegram
  (menú visible del perfil `a100`: 9 flujos). Sesiones guardadas con esos ids
  caen al `default_flow` del perfil.
