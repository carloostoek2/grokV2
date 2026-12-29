"""Tests de builders puros de teclados (keyboards.py).

Fija los callback_data exactos de grok (bot.py, config_flow.py,
variables_flow.py). Sin red ni Telegram.
"""

from __future__ import annotations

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
