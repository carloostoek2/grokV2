"""Tests del copy puro (formatters.py) — strings byte a byte de grok.

Sin red ni Telegram. Verifica truncado a 1024 por binary search, labels de
modelos/video/comfyui, resúmenes de batch, mensajes de status de video y el
dict ``model_display`` para mostrar (nunca resuelve providers).
"""

from __future__ import annotations

from grokbot.domain.user_config import ComfyUIConfig, UserConfig, VideoConfig
from grokbot.telegram import formatters as f


def test_escape():
    assert f.escape("<b>hola</b> & amigo") == "&lt;b&gt;hola&lt;/b&gt; &amp; amigo"


def test_prov_label():
    assert f.prov_label("xai") == "xAI"
    assert f.prov_label("replicate") == "Replicate"
    assert f.prov_label("kie") == "Kie.ai"
    assert f.prov_label("otro") == "otro"


def test_format_elapsed():
    assert f.format_elapsed(None) == "…"
    assert f.format_elapsed(45) == "45s"
    assert f.format_elapsed(185) == "3m 05s"


def test_append_prompt_to_caption_appends():
    caption = "<b>Imagen:</b> 45s"
    out = f.append_prompt_to_caption(caption, "un retrato")
    assert out == f"{caption}\n<b>Prompt:</b> un retrato"


def test_append_prompt_to_caption_truncates_under_1024():
    prompt = "x" * 5000
    caption = "<b>Imagen:</b> …"
    out = f.append_prompt_to_caption(caption, prompt)
    assert len(out) <= 1024
    assert out.endswith("…")
    assert "\n<b>Prompt:</b> " in out


def test_append_prompt_to_caption_no_prompt_returns_caption():
    caption = "solo"
    assert f.append_prompt_to_caption(caption, "") == caption


def test_format_expanded_prompt_headers_first_chunk_and_escapes():
    out = f.format_expanded_prompt("un retrato <oscuro> & sensual")

    assert out == [
        f"{f.EXPANDED_PROMPT_HEADER}un retrato &lt;oscuro&gt; &amp; sensual"
    ]


def test_format_expanded_prompt_splits_under_telegram_limit_without_breaking_entities():
    prompt = ("a & b <c> " * 900).strip()
    out = f.format_expanded_prompt(prompt)

    assert len(out) > 1
    assert out[0].startswith(f.EXPANDED_PROMPT_HEADER)
    assert all(len(chunk) <= f.TELEGRAM_MAX_TEXT_LEN for chunk in out)
    # Each chunk is escaped on its own; joining them must reproduce the full
    # escaped prompt (no entity was cut in half).
    joined = "".join(
        chunk.replace(f.EXPANDED_PROMPT_HEADER, "") for chunk in out
    )
    assert joined == f.escape(prompt)


def test_format_expanded_prompt_empty_returns_no_messages():
    assert f.format_expanded_prompt("") == []


def test_format_expanded_prompt_measures_utf16_units():
    """Telegram counts UTF-16 units: non-BMP emoji take two, not one."""
    prompt = "😀" * (f.TELEGRAM_MAX_TEXT_LEN // 2 + 100)

    out = f.format_expanded_prompt(prompt)

    assert len(out) > 1
    assert all(
        len(chunk.encode("utf-16-le")) // 2 <= f.TELEGRAM_MAX_TEXT_LEN
        for chunk in out
    )


def test_format_model_caption_comfyui():
    # El caption ComfyUI unificado muestra Flujo/Modelo/LoRAs/Tiempo (+ Prompt).
    model = {
        "comfyui_model": "agil_solo",
        "model_name": "krea2_turbo_fp8_scaled.safetensors",
        "loras": [],
    }
    out = f.format_model_caption(model, None, prompt="perro")
    assert out == (
        "<b>Flujo:</b> Ágil solo\n"
        "<b>Modelo:</b> krea2_turbo_fp8_scaled.safetensors\n"
        "<b>LoRAs:</b> ninguna\n"
        "<b>Tiempo:</b> …\n"
        "<b>Prompt:</b> perro"
    )


def test_format_model_caption_comfyui_loras_and_seed_mode():
    model = {
        "comfyui_model": "agil_moody_edit",
        "model_name": "Moody-Krea-Mix-v7_00002__clean_fp8.safetensors",
        "loras": [
            {"name": "krea2_identity_edit_v2.safetensors", "strength": 1.0, "extra": False},
            {"name": "mi_lora.safetensors", "strength": 0.8, "extra": True},
        ],
        "seed": 4242,
        "seed_mode": "batch",
    }
    out = f.format_model_caption(model, 10, prompt="perro")
    assert out == (
        "<b>Flujo:</b> Ágil Moody Edit\n"
        "<b>Modelo:</b> Moody-Krea-Mix-v7_00002__clean_fp8.safetensors\n"
        "<b>LoRAs:</b> krea2_identity_edit_v2.safetensors (1), mi_lora.safetensors (0.8, extra)\n"
        "<b>Semilla:</b> 4242 (aleatoria por lote)\n"
        "<b>Tiempo:</b> 10s\n"
        "<b>Prompt:</b> perro"
    )


def test_format_comfyui_loras_truncates_long_lists():
    loras = [
        {"name": f"lora_muy_larga_de_prueba_{i:02d}_{'x' * 70}.safetensors", "strength": 0.8, "extra": True}
        for i in range(8)
    ]
    out = f.format_comfyui_loras(loras, max_len=250)
    assert "(+" in out and "más)" in out
    assert len(out) <= 250


def test_format_model_caption_plain_model():
    model = {"name": "Seedream 5.0"}
    out = f.format_model_caption(model, 90)
    assert "<b>Modelo:</b> Seedream 5.0" in out
    assert "1m 30s" in out


def test_format_model_caption_plain_model_with_variant():
    model = {"name": "Grok Imagine (Kie.ai • Alta calidad)"}
    out = f.format_result_caption("Prompt", 12, variant="1/4", model=model)
    assert out == (
        "<b>Modelo:</b> Grok Imagine (Kie.ai • Alta calidad) (1/4)\n"
        "<b>Tiempo:</b> 12s"
    )


def test_format_model_caption_comfyui_with_seed():
    model = {"comfyui_model": "agil_solo", "seed": 4242, "seed_mode": "random"}
    out = f.format_model_caption(model, 10, prompt="perro")
    assert "<b>Semilla:</b> 4242 (aleatoria por imagen)" in out
    assert "<b>Prompt:</b> perro" in out


def test_format_model_caption_ignores_non_int_seed():
    out = f.format_model_caption({"comfyui_model": "agil_solo", "seed": True}, 10)
    assert "Semilla" not in out


def test_comfyui_seed_mode_label_variants():
    assert f.comfyui_seed_mode_label("random") == "aleatoria por imagen"
    assert f.comfyui_seed_mode_label("batch") == "aleatoria por lote"
    assert f.comfyui_seed_mode_label("fixed") == "fija"


def test_format_result_caption_variant():
    out = f.format_result_caption("Imagen generada", 12, variant="1/4")
    assert out == "<b>Imagen generada (1/4):</b> 12s"


def test_format_result_caption_no_variant():
    out = f.format_result_caption("Imagen generada", None)
    assert out == "<b>Imagen generada:</b> …"


def test_model_display_grok_default():
    cfg = UserConfig.defaults()  # grok + kie + quality
    m = f.model_display(cfg)
    assert m["name"] == "Grok Imagine (Kie.ai • Alta calidad)"
    assert m["provider"] == "kie"
    assert m["imagine_provider"] == "kie"
    assert m["imagine_variant"] == "quality"


def test_model_display_grok_video_with_replicate():
    cfg = UserConfig.defaults()
    cfg = UserConfig(
        model="grok_video",
        grok_imagine_provider="replicate",
        grok_imagine_variant="quality",
        video=VideoConfig(),
        comfyui=ComfyUIConfig(),
    )
    m = f.model_display(cfg)
    assert m["name"] == "Grok Imagine Video (Replicate)"
    assert m["provider"] == "replicate"


def test_model_display_comfyui():
    cfg = UserConfig(
        model="comfyui",
        comfyui=ComfyUIConfig(model="agil_solo"),
    )
    m = f.model_display(cfg)
    assert m["name"] == "Ágil solo"
    assert m["comfyui_model"] == "agil_solo"
    assert "Ágil solo" in m["desc"]


def test_validate_prompt_rules():
    assert f.validate_prompt("ab") == "El prompt es muy corto. Dame algo mas descriptivo."
    assert f.validate_prompt("un perro") is None
    too_long = "x" * (f.TELEGRAM_MAX_TEXT_LEN + 1)
    assert f.validate_prompt(too_long) == (
        f"El prompt es demasiado largo (máximo {f.TELEGRAM_MAX_TEXT_LEN} caracteres)."
    )


def test_video_start_message_escapes():
    out = f.video_start_message("grok-imagine-video", "un <gato>")
    assert "Generando video con <b>grok-imagine-video</b>..." in out
    assert "<i>un &lt;gato&gt;</i>" in out


def test_video_status_message_detail():
    out = f.video_status_message("vid-model", "procesando", "un perro")
    assert "Generando video con <b>vid-model</b>... procesando" in out
    assert "<i>un perro</i>" in out


def test_retry_status_text():
    assert f.retry_status_text("Generando imagen", 2, 6) == (
        "Generando imagen (intento 2/6)"
    )


def test_variables_batch_summary_cases():
    assert f.format_variables_batch_summary(5, 0, 5) == "✅ Listo: 5/5 imágenes generadas."
    assert f.format_variables_batch_summary(4, 1, 5) == (
        "✅ Listo: 4/5 imágenes generadas (1 error)."
    )
    assert f.format_variables_batch_summary(0, 3, 5) == (
        "⚠️ Listo: 0/5 imágenes generadas (3 errores)."
    )


def test_failed_item_message_escapes_prompt():
    out = f.format_failed_item_message("Edición", 2, 5, "a <b>prompt</b>")
    assert out == (
        "Edición 2/5 falló con el siguiente prompt:\n\n"
        "a &lt;b&gt;prompt&lt;/b&gt;"
    )


def test_multipose_summary_numbers_combos():
    out = f.format_multipose_summary(("de pie, frontal", "sentada, perfil"))
    lines = out.splitlines()
    assert lines[0] == "<b>🎲 Multi-pose ×5</b> — poses usadas:"
    assert lines[1] == "  1. de pie, frontal"
    assert lines[2] == "  2. sentada, perfil"


def test_labels_constants_transcribed():
    assert f.VIDEO_MODEL_LABELS["grok-imagine-video"] == "Base"
    assert f.VIDEO_MODE_LABELS["spicy"] == "Spicy"
    assert f.COMFYUI_FLOW_LABELS["agil_solo"] == "Ágil solo"
    assert f.LIST_LABELS["poses"] == "Poses"
