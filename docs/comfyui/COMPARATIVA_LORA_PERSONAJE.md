# LoRA de personaje: Qwen-Image-Edit-2511 vs MiniMax-H3-Image

Investigación del 2026-12-09. Pregunta: **¿en qué modelo conviene tener una LoRA de
personaje?** Fuentes: model cards oficiales, docs de ComfyUI, guías de entrenadores
(AI Toolkit, Unsloth, Fizgig, Stable Yogi), hilos de r/StableDiffusion y un censo propio
de la API de Civitai el mismo día.

---

## Veredicto

**Qwen-Image-Edit-2511 es hoy la mejor base para una LoRA de personaje.** No porque el
modelo sea mejor —H3-Image lo supera en calidad bruta, resolución e instrucciones— sino
porque la LoRA de personaje en Qwen está resuelta (recetas medidas, ecosistema, VRAM,
licencia) y en H3-Image sigue siendo un terreno inmaduro y con resultados contradictorios.

La jugada óptima no es elegir: **identidad con Qwen (LoRA + referencia), render final con
H3-Image (referencias, sin LoRA propia)**.

---

## 1. Ficha técnica

| | Qwen-Image-Edit-2511 | MiniMax-H3-Image |
|---|---|---|
| Parámetros | 20.4B (MMDiT) | 33.1B (DiT denso, 50 capas) |
| Text encoder | Qwen2.5-VL-7B | Qwen3-VL-32B |
| Salida nativa | ~1-2 MP | ~16 MP (4096² a 6272×2688) |
| Pasos | 20-40 (o 4 con Lightning) | 6 fijos, CFG 1 (sin negativo) |
| Referencias de imagen | hasta 3 | hasta 16 (`<Picture N>`) |
| Tarea | edición por instrucción | T2I + edición en el mismo checkpoint |
| Licencia | Apache 2.0 | Comunidad H3: **excluye UE, UK, EEUU y Corea del Sur**; autorización escrita >1 M USD o servicio alojado |
| Pesos que ya tenemos | `qwen_image_edit_2511_fp8mixed` (20 GB, a100) / GGUF Q4_K_M (10 GB, l4) | `minimax_h3_image_pruned_int8` (21 GB) + TE 15.7 GB + VAE 1.2 GB |

---

## 2. LoRA de personaje en Qwen-Image-Edit-2511

**Estado: resuelta y con receta.**

- **Oficial**: 2511 se vendió como "mejor consistencia de personaje", consistencia
  multi-persona y "LoRA integradas". Ojo a la letra pequeña: lo integrado son LoRAs
  *populares de estilo/ángulo* horneadas en el modelo; las LoRAs de personaje se siguen
  cargando aparte con `LoraLoaderModelOnly`.
- **Prueba de comunidad**: una LoRA de personaje entrenada para Qwen-Image funciona tal
  cual en Edit 2511 y mejora incluso las zonas débiles del entrenamiento (cola, corona).
- **Receta medida** (AI Toolkit, 20 h en H200, LoRAs realistas):
  `batch 1 + grad_accum 1`, **80-100 repeticiones por imagen**, `lr 2e-4`, timestep
  **sigmoid**, scheduler **constant**, **rank 32**, 40-60 imágenes con proporción
  **60 % close-up / 30 % medio / 10 % cuerpo entero**, y captions de 30-50 palabras que
  **no** nombren cara, ojos, boca ni "mujer/persona".
- **Particularidad del 2511**: al entrenar hay que pasar un **control map negro de
  1024×1024**; consume **30-50 % más VRAM** que Qwen-Image-2512 por ese mapa. Las LoRAs
  de 2512 y 2511 son interoperables, pero entrenar para cada versión da mejor resultado.
- **Identidad en inferencia** (RunComfy): para que no derive, el flujo debe reforzar la
  cara — `control_1` = imagen original, `control_2` = recorte de cara como referencia
  aparte, instrucciones explícitas de "preserva el rostro", y **`zero_cond_t` activo**.
  Con Lightning / 4 pasos la identidad se degrada.
- **Límites conocidos**: el rostro se difumina en planos abiertos y en ángulos extremos;
  el "180° de la cara" puede inventar una segunda cara (problema de sesgo del modelo, se
  mitiga quitando descriptores faciales del prompt).

## 3. LoRA de personaje en MiniMax-H3-Image

**Estado: funciona, pero es caro y errático.**

- **Entrenamiento**: 24.3 GB de VRAM en int8 (45.5 GB en bf16), ~95 GB de disco, 0.8-1.5
  steps/s. Una corrida real de personaje (40 fotos, rank 32, lr 2.5e-4, 2500 pasos,
  1024 px) tardó **~130 min** en una RTX PRO 6000. Unsloth reporta 45.5 GB de pico en
  bf16 y 24.3 GB en int8.
- **Dos escuelas contradictorias**:
  - *En contra*: un usuario con **el mismo dataset** sacó resultados excelentes en Qwen
    2.1, Krea 2 y Moss y pobres en H3-Image — "aprende una aproximación del sujeto, no a
    la persona"; subir epochs o pasos no lo arregla. Otro hilo con 70 comentarios:
    "todas las LoRAs de H3 que se ven en Civitai son malas".
  - *A favor*: Fizgig v9.7.0 (nov-2026) reporta que con su preset (0.25 MP, 30 epochs,
    schedule de "likeness", scoring con **AdaFace ViT**) los previews quedan **más cerca
    de la persona que 43 de sus 45 fotos**. Es el autor de la herramienta y su preset,
    así que hay que leerlo como demostración de que *se puede*, no como promedio.
- **Dato clave**: la LoRA de personaje en H3 no basta; los propios usuarios recomiendan
  referencias (hasta 16) o RefMods, y **no se pueden apilar varias LoRAs de personaje**.
- **Ecosistema**: ver §4. Lo que existe son LoRAs de **estilo** (cine 80s, Ghibli, grano
  fotográfico) y un adaptador genérico de *character swap* (rank 16, 140 pares, 13.8 k
  descargas al mes) que no es una LoRA por personaje.

---

## 4. Censo Civitai (API oficial, 2026-12-09)

| Filtro | Qwen (familia) | MiniMax H3 Image |
|---|---|---|
| LoRAs totales | **≥ 1 188** (cortó paginación) | **140** |
| Descargas sumadas | 2 573 344 | 325 336 |
| LoRAs que mencionan "character" | **58** | **3** |
| Top del nicho | UltraReal (238 k), Aesthetic Modifiers (201 k), NiceGirls (174 k), Anything to Real Characters 2511 (5.3 k), Woman041 (2.6 k) | 80s Fantasy Movie (49 k), Dark Ghibli (29 k), HighQuality (19.6 k) — **todo estilo**; el mejor de personaje es "Fyre" con 3.3 k |

Lectura: en Qwen hay un mercado de LoRAs de personaje/influencer con métricas; en H3-Image
el mercado es de *look*, y las tres de personaje son anecdóticas.

---

## 5. Qué significa para nuestro stack

- Ya tenemos **los dos** en `profiles/a100.json` y `profiles/l4.json`, más una LoRA
  `CROWN_MiniMax_H3_Image_Douyin...r16_slim` (personaje/estilo) que nadie está usando.
- **VRAM**: H3-Image necesita 21 + 15.7 + 1.2 ≈ **38 GB** solo de pesos → en la L4 (23 GB)
  vive de offload y va lento; en la A100 80 GB cabe. Qwen 2511 en GGUF Q4 (10 GB) + TE
  (8 GB) **cabe en L4** — es el flujo que ya medimos en ~36 s por edición.
- Nuestro `agil_edit_nsfw` corre sobre **Qwen-Rapid-AIO-NSFW-v23**, un checkpoint ya
  fusionado. Para una LoRA de personaje conviene el **2511 limpio + LoRA**, no encima del
  checkpoint fusionado: el fusionado ya arrastra su propio sesgo de estilo.
- El registro de la caja A100 avisa que H3 ya deja la GPU al límite (48.2/49.1 GB con
  dynamic VRAM) en vídeo; sumarle entrenamiento no es gratis.

---

## 6. Recomendación

1. **Entrenar la LoRA de personaje en Qwen-Image-Edit-2511** (rank 32, 1024 px, sigmoid +
   constant, lr 2e-4, 40-60 fotos 60/30/10, captions sin vocabulario facial). Inferencia
   con referencia de cara + `zero_cond_t`; sin Lightning cuando la identidad es el KPI.
2. **Usar H3-Image como render final**, alimentado con la imagen ya resuelta como
   `<Picture 1>` (y hasta 16 referencias). Ahí gana de calle: 16 MP, 6 pasos, mejor
   seguimiento de instrucciones. Sin LoRA propia.
3. **Si hay que quedarse con una sola**: Qwen. La LoRA de personaje en H3 es hoy una
   apuesta que exige trainer concreto (Fizgig/AI Toolkit ≥0.13.42 + adaptador de
   Circlestone), 24-45 GB de VRAM y una curva de prueba que aún no está escrita.
4. **Antes de decidir con dinero**: A/B con el mismo dataset y el mismo scorer (AdaFace).
   Es la única forma de saber si en *nuestro* caso H3 alcanza a Qwen.

---

## 7. Fuentes

- Model cards: `Qwen/Qwen-Image-Edit-2511`, `MiniMaxAI/MiniMax-H3-Image`.
- ComfyUI docs: tutorial 2511 y tutorial MiniMax-H3-Image.
- Guías de entrenamiento: RunComfy (identity LoRA 2511), Stable Yogi (H3 Image, 40 fotos,
  rank 32, 2500 pasos), Unsloth (H3 Image, 32 GB+, int8/bf16), PR de Unsloth #17863
  (curvas de drift por LR/pasos), Fizgig v9.7.0.
- Hilos r/StableDiffusion: 1q5u4e8 (guía Qwen 2511/2512), 1pux31k (LoRA de personaje en
  2511), 1xxokgy (LoRAs de sujeto en H3: malos), 1wbd17p (H3: "likeness nowhere near
  Wan 2.2"), 1xbobrr (LoRA de personaje H3 en vídeo, 419 pts).
- Censo: API pública de Civitai, `types=LORA` + `baseModels`.
