"""Tests de builders puros de teclados (keyboards.py).

Fija los callback_data exactos de grok (bot.py, config_flow.py,
variables_flow.py). Sin red ni Telegram.
"""

from __future__ import annotations

from grokbot.domain.user_config import (
    ComfyUIConfig,
    LoraStackEntry,
    UserConfig,
    VideoConfig,
)
from grokbot.telegram import keyboards as kb
from conftest import flat_callback_data


def test_confirmation_keyboard():
    assert flat_callback_data(kb.confirmation_keyboard()) == ["confirm:yes", "confirm:no"]


def test_faceswap_confirmation_keyboard_dedicated_no_collision():
    """Confirm faceswap usa store/keyboard dedicados (sin colisión con prompts)."""
    data = flat_callback_data(kb.faceswap_confirmation_keyboard())
    assert data == ["faceswap:confirm:yes", "faceswap:confirm:no"]
    assert data != flat_callback_data(kb.confirmation_keyboard())


def test_cancel_job_keyboard_with_and_without_id():
    assert flat_callback_data(kb.cancel_job_keyboard("abc123")) == ["cancel_job:abc123"]
    assert flat_callback_data(kb.cancel_job_keyboard()) == ["cancel_job"]
    assert flat_callback_data(kb.cancel_job_keyboard(None)) == ["cancel_job"]


def test_image_regenerate_keyboard():
    assert flat_callback_data(kb.image_regenerate_keyboard()) == ["regen"]
    assert flat_callback_data(kb.image_regenerate_keyboard(show_cancel=True)) == [
        "regen",
        "cancel_job",
    ]


def test_refine_keyboards():
    assert flat_callback_data(kb.refine_confirm_keyboard("tok123")) == [
        "refine:tok123:yes",
        "refine:tok123:no",
    ]
    assert flat_callback_data(kb.refining_keyboard()) == ["refine_noop"]


def test_config_model_keyboard_default_marks_grok():
    cfg = UserConfig.defaults()
    data = flat_callback_data(kb.config_model_keyboard(cfg))
    for key in ("grok", "nano_banana", "seedream", "faceswap", "grok_video", "comfyui"):
        assert f"cfg:model:{key}" in data
    assert data[-1] == "cfg:close"
    # Label del modelo activo incluye la variante resuelta.
    buttons = kb.config_model_keyboard(cfg).inline_keyboard
    first_label = buttons[0][0].text
    assert first_label == "✅ Grok Imagine (Kie.ai • Alta calidad)"


def test_config_provider_keyboard():
    cfg = UserConfig.defaults()  # kie activo
    data = flat_callback_data(kb.config_provider_keyboard(cfg))
    assert data[:3] == ["cfg:provider:kie", "cfg:provider:xai", "cfg:provider:replicate"]
    assert data[-2:] == ["cfg:back:model", "cfg:close"]
    rows = kb.config_provider_keyboard(cfg).inline_keyboard
    assert rows[0][0].text == "✅ Kie.ai"


def test_config_variant_keyboard():
    cfg = UserConfig.defaults()
    data = flat_callback_data(kb.config_variant_keyboard(cfg))
    assert data[:2] == ["cfg:variant:standard", "cfg:variant:quality"]
    assert data[-2:] == ["cfg:back:provider", "cfg:close"]
    rows = kb.config_variant_keyboard(cfg).inline_keyboard
    assert rows[1][0].text == "✅ Alta calidad"


def test_config_comfyui_keyboard_shows_prompt_expander_only_for_pe_flows():
    from grokbot.providers.comfyui.workflows.resolver import (
        configure_workflow_source,
        reset_workflow_source,
    )

    configure_workflow_source(source="embed", host="", profile="a100")

    cfg = ComfyUIConfig(model="minimax_h3_image", prompt_expander=False)
    rows = kb.config_comfyui_keyboard(cfg).inline_keyboard
    data = flat_callback_data(kb.config_comfyui_keyboard(cfg))
    labels = [b.text for row in rows for b in row]
    assert "cfg:comfyui:expander" in data
    assert "🧠 Expansor de prompt: desactivado" in labels

    on = flat_callback_data(
        kb.config_comfyui_keyboard(
            ComfyUIConfig(model="minimax_h3_image", prompt_expander=True)
        )
    )
    assert "cfg:comfyui:expander" in on
    labels_on = [
        b.text
        for row in kb.config_comfyui_keyboard(
            ComfyUIConfig(model="minimax_h3_image", prompt_expander=True)
        ).inline_keyboard
        for b in row
    ]
    assert "🧠 Expansor de prompt: activado" in labels_on

    # Un flujo sin PE no muestra el toggle.
    other = flat_callback_data(kb.config_comfyui_keyboard(ComfyUIConfig(model="agil_solo")))
    assert "cfg:comfyui:expander" not in other
    reset_workflow_source()


def test_config_comfyui_keyboard_lists_seeds_and_flows():
    cfg = ComfyUIConfig(model="agil_solo")
    data = flat_callback_data(kb.config_comfyui_keyboard(cfg))
    # Flujos del menú + navegación; sin legacy, sin flujos ocultos y sin Dirty*.
    assert data == [
        "cfg:comfyui:seed:random",
        "cfg:comfyui:seed:batch",
        "cfg:comfyui:seed:fixed",
        "cfg:comfyui:flow:agil_solo_edit",
        "cfg:comfyui:flow:agil_general_edit",
        "cfg:comfyui:flow:agil_edit_nsfw",
        "cfg:comfyui:flow:agil_solo",
        "cfg:comfyui:flow:agil_moody",
        "cfg:comfyui:flow:agil_moody_edit",
        "cfg:comfyui:flow:agil_solo_hq",
        "cfg:comfyui:flow:agil_moody_hq",
        "cfg:comfyui:flow:agil_edit_hq",
        "cfg:comfyui:flow:minimax_h3_i2v",
        "cfg:comfyui:flow:minimax_h3_image",
        "cfg:comfyui:flow:agil_edit_qwen",
        "cfg:comfyui:flow:qwen2512_t2i",
        "cfg:lora:open",
        "cfg:back:model",
        "cfg:close",
    ]
    assert "cfg:comfyui:flow:donut_face" not in data
    assert "cfg:comfyui:flow:wan_i2v" not in data
    assert "cfg:comfyui:flow:flux1_dev_t2i" not in data
    assert "cfg:comfyui:flow:ohwx_krea2" not in data


def test_config_comfyui_has_no_legacy_model_lora_refine_rows():
    cfg = ComfyUIConfig(model="agil_solo")
    rows = kb.config_comfyui_keyboard(cfg).inline_keyboard
    labels = [b.text for row in rows for b in row]
    assert labels[0] == "✅ Semilla aleatoria por imagen"
    # El flujo por defecto (edit) va primero; el seleccionado lleva ✅.
    assert labels[3] == "• Ágil Solo Edit"
    assert labels[4] == "• Ágil Edit General"
    assert labels[5] == "• Ágil Edit NSFW (Qwen)"
    assert labels[6] == "✅ Ágil solo"
    for row in rows:
        for b in row:
            if b.callback_data is None:
                continue
            assert not b.callback_data.startswith("cfg:comfyui:model:")
            assert not b.callback_data.startswith("cfg:comfyui:lora:")
            assert not b.callback_data.startswith("cfg:comfyui:refine:")
    assert not any("Refinar" in b.text for row in rows for b in row)


def test_config_video_keyboard_kie_includes_modes():
    cfg = VideoConfig()  # 16:9, 720p, grok-imagine-video
    data = flat_callback_data(kb.config_video_keyboard(cfg, is_kie=True))
    assert "cfg:video:model:grok-imagine-video" in data
    assert "cfg:video:duration:5" in data
    assert "cfg:video:aspect:16:9" in data
    assert "cfg:video:aspect:4:3" not in data  # base kie no permite 4:3
    assert "cfg:video:resolution:720p" in data
    assert "cfg:video:mode:spicy" in data  # solo con kie
    assert data[-2:] == ["cfg:back:provider", "cfg:close"]


def test_config_video_keyboard_non_kie_no_mode_row():
    data = flat_callback_data(kb.config_video_keyboard(VideoConfig(), is_kie=False))
    assert "cfg:video:mode:spicy" not in data
    assert "cfg:video:aspect:4:3" in data


def test_simple_close_keyboard():
    assert flat_callback_data(kb.simple_close_keyboard()) == ["cfg:back:model", "cfg:close"]


def test_variables_menu_keyboard():
    lists = {"poses": ["de pie"], "angles": [], "actions": []}
    labels = {"poses": "Poses", "angles": "Ángulos", "actions": "Acciones"}
    data = flat_callback_data(kb.variables_menu_keyboard(lists, labels))
    assert data[:3] == ["var:open:poses", "var:open:angles", "var:open:actions"]
    assert data[3] == "var:fam:list"
    assert data[4:6] == ["var:tmpl", "var:packs"]
    assert data[-1] == "var:close"


def test_variables_list_keyboard():
    data = flat_callback_data(kb.variables_list_keyboard("poses"))
    assert data == [
        "var:add:poses",
        "var:edit:poses",
        "var:del:poses",
        "var:back",
        "var:close",
    ]


def test_variables_picker_keyboard():
    data = flat_callback_data(kb.variables_picker_keyboard("poses", ["de pie", "sentada"], "edit"))
    assert data[:2] == ["var:item:edit:poses:0", "var:item:edit:poses:1"]
    assert data[-1] == "var:open:poses"
    assert flat_callback_data(kb.variables_cancel_keyboard()) == ["var:cancel"]


def test_packages_keyboards():
    data = flat_callback_data(kb.packages_keyboard(["2b_outfits"]))
    assert data == ["var:pack:view:2b_outfits", "var:pack:new", "var:pack:back"]
    lst = {"poses": ["a", "b"], "angles": ["c"]}
    view_active = flat_callback_data(kb.package_view_keyboard("2b_outfits", "2b_outfits", lst))
    assert view_active == [
        "var:pack:list:2b_outfits:0",
        "var:pack:list:2b_outfits:1",
        "var:pack:export:2b_outfits",
        "var:pack:del:2b_outfits",
        "var:packs",
        "var:pack:back",
    ]
    view_inactive = flat_callback_data(kb.package_view_keyboard("otro", "2b_outfits"))
    assert view_inactive == [
        "var:pack:export:otro",
        "var:pack:activate:otro",
        "var:pack:del:otro",
        "var:packs",
        "var:pack:back",
    ]
    assert flat_callback_data(kb.package_list_keyboard("otro")) == ["var:pack:view:otro"]


def test_config_provider_keyboard_nano_banana_only_kie_replicate():
    cfg = UserConfig.defaults()
    data = flat_callback_data(kb.config_provider_keyboard(cfg, model_key="nano_banana"))
    assert data[:2] == ["cfg:provider:kie", "cfg:provider:replicate"]
    assert "cfg:provider:xai" not in data


def test_config_variant_keyboard_nano_banana():
    cfg = UserConfig.defaults()
    data = flat_callback_data(kb.config_variant_keyboard(cfg, model_key="nano_banana"))
    assert data[:3] == [
        "cfg:variant:classic",
        "cfg:variant:banana2",
        "cfg:variant:pro",
    ]
    rows = kb.config_variant_keyboard(cfg, model_key="nano_banana").inline_keyboard
    assert rows[1][0].text == "✅ Nano Banana 2"


def test_comfy_result_keyboard_is_stage_gated():
    grok = flat_callback_data(kb.comfy_result_keyboard("agil_solo"))
    assert grok == ["regen", "pipe:edit", "pipe:detail", "pipe:retake"]
    flux = flat_callback_data(kb.comfy_result_keyboard("flux1_dev_t2i"))
    assert flux == ["regen", "pipe:detail", "pipe:retake"]
    assert "pipe:edit" not in flux
    edit = flat_callback_data(kb.comfy_result_keyboard("agil_solo_edit"))
    assert edit == ["regen", "pipe:detail"]
    detail = flat_callback_data(kb.comfy_result_keyboard("face_detail_impact"))
    assert detail == ["regen"]
    instant = flat_callback_data(kb.comfy_result_keyboard("instantid_sdxl"))
    assert instant == ["regen", "pipe:detail"]
    assert "pipe:retake" not in instant
    ohwx = flat_callback_data(kb.comfy_result_keyboard("ohwx_krea2"))
    assert ohwx == ["regen", "pipe:edit", "pipe:detail", "pipe:retake"]
    ohwx_edit = flat_callback_data(kb.comfy_result_keyboard("ohwx_edit"))
    assert ohwx_edit == ["regen", "pipe:detail"]
    # Dirty* retirados: el id ya no es válido y solo deja Regenerar.
    ohwx_dirty = flat_callback_data(kb.comfy_result_keyboard("ohwx_dirty_edit"))
    assert ohwx_dirty == ["regen"]
    assert "pipe:retake" not in ohwx_edit
    # Unknown / non-catalog ids stay regen-only (Grok results never use this builder).
    assert flat_callback_data(kb.comfy_result_keyboard("krea2")) == ["regen"]
    assert flat_callback_data(kb.comfy_result_keyboard(None)) == ["regen"]
    assert flat_callback_data(kb.image_regenerate_keyboard()) == ["regen"]


def test_config_comfyui_lora_stack_keyboard_rows():
    cfg = ComfyUIConfig(
        model="agil_solo",
        lora_stacks=(
            (
                "agil_solo",
                (LoraStackEntry("krea2/very_long_style_name.safetensors", 0.8),),
            ),
        ),
    )
    rows = kb.config_comfyui_lora_keyboard(cfg).inline_keyboard

    assert [b.callback_data for b in rows[0]] == [
        "cfg:lora:d:0",
        "cfg:lora:s:0",
        "cfg:lora:u:0",
        "cfg:lora:x:0",
    ]
    assert rows[0][1].text.endswith("…")
    assert [b.callback_data for b in rows[1]] == ["cfg:lora:add", "cfg:lora:search"]
    assert rows[2][0].callback_data == "cfg:lora:clear"
    assert rows[3][0].callback_data == "cfg:lora:back"
    assert rows[4][0].callback_data == "cfg:close"


def test_config_comfyui_lora_stack_keyboard_without_entries():
    cfg = ComfyUIConfig(model="agil_solo")

    rows = kb.config_comfyui_lora_keyboard(cfg).inline_keyboard

    assert [b.callback_data for b in rows[0]] == ["cfg:lora:add", "cfg:lora:search"]
    assert all(
        b.callback_data != "cfg:lora:clear" for row in rows for b in row
    )


def test_config_comfyui_lora_catalog_paginates_and_marks_selected():
    from grokbot.telegram.lora_ids import lora_short_id

    names = tuple(f"lora_{index}.safetensors" for index in range(10))
    rows = kb.config_comfyui_lora_catalog_keyboard(
        names, page=0, selected=("lora_0.safetensors",)
    ).inline_keyboard

    assert len(rows) == 8 + 1 + 2  # 8 items + nav + buscar + volver
    assert rows[0][0].text.startswith("✅ ")
    assert rows[0][0].callback_data == (
        f"cfg:lora:a:{lora_short_id('lora_0.safetensors')}"
    )
    nav = rows[8]
    assert nav[0].callback_data == "cfg:lora:n"
    assert nav[-1].callback_data == "cfg:lora:p:1"

    second = kb.config_comfyui_lora_catalog_keyboard(names, page=1).inline_keyboard
    assert second[0][0].callback_data == (
        f"cfg:lora:a:{lora_short_id('lora_8.safetensors')}"
    )


def test_config_comfyui_lora_search_keyboard_offers_cancel():
    data = flat_callback_data(kb.config_comfyui_lora_search_keyboard())

    assert data == ["cfg:lora:back"]
