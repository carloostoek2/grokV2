"""Unit tests of the menu codec, keyboard builder and ready-made buttons."""

from __future__ import annotations

import pytest

from grokbot.telegram import keyboards as legacy
from grokbot.telegram.menu import buttons as B
from grokbot.telegram.menu.callbacks import (
    CALLBACK_DATA_MAX_BYTES,
    CallbackDataError,
    ShortIds,
    decode,
    decode_action,
    encode,
    encode_action,
    short_id,
)
from grokbot.telegram.menu.keyboard import KeyboardBuilder, markup


def _data(mk) -> list[str]:
    return [b.callback_data for row in mk.inline_keyboard for b in row]


def _texts(mk) -> list[str]:
    return [b.text for row in mk.inline_keyboard for b in row]


# --- codec --------------------------------------------------------------------
def test_encode_decode_roundtrip_with_colon_in_arg():
    data = encode("cfg", "video", "aspect", "16:9")
    assert data == "cfg:video:aspect:16:9"
    ref = decode(data, "cfg")
    assert (ref.ns, ref.screen, ref.action, ref.arg) == ("cfg", "video", "aspect", "16:9")


def test_decode_rejects_foreign_or_malformed():
    assert decode("var:x:y", "cfg") is None
    assert decode("cfg:x", "cfg") is None
    assert decode("", "cfg") is None
    assert decode("cfg::y", "cfg") is None


def test_encode_enforces_64_bytes_and_tokens():
    with pytest.raises(CallbackDataError):
        encode("cfg", "screen", "act", "x" * CALLBACK_DATA_MAX_BYTES)
    with pytest.raises(CallbackDataError):
        encode("cfg", "a:b", "act")
    # Multibyte characters count as bytes, not characters.
    with pytest.raises(CallbackDataError):
        encode("cfg", "s", "a", "ñ" * 30)


def test_action_codec():
    assert encode_action("regen") == "regen"
    assert encode_action("cancel_job", "abc") == "cancel_job:abc"
    assert encode_action("refine", "tok", "yes") == "refine:tok:yes"
    ref = decode_action("refine:tok:yes", "refine")
    assert (ref.action, ref.arg) == ("tok", "yes")
    assert decode_action("regenerate", "regen") is None
    assert decode_action("regen", "regen").action is None
    with pytest.raises(CallbackDataError):
        encode_action("x", None, "arg")


def test_short_ids_resolve_and_forget():
    ids = ShortIds()
    tok = ids.token("a_very_long_lora_name_v2.safetensors")
    assert len(tok) == 8 and tok == short_id("a_very_long_lora_name_v2.safetensors")
    assert ids.resolve(tok) == "a_very_long_lora_name_v2.safetensors"
    assert ids.resolve("deadbeef") is None
    ids.clear()
    assert ids.resolve(tok) is None


# --- keyboard builder ---------------------------------------------------------------
def test_choice_marks_selected_and_chunks_rows():
    kb = KeyboardBuilder("cfg", "video")
    kb.choice("duration", [6, 10, 15], selected=10, label="{}s", per_row=2)
    mk = kb.build()
    assert [len(r) for r in mk.inline_keyboard] == [2, 1]
    assert _texts(mk) == ["6s", "✅ 10s", "15s"]
    assert _data(mk) == ["cfg:video:duration:6", "cfg:video:duration:10", "cfg:video:duration:15"]


def test_toggle_submenu_and_visibility():
    kb = KeyboardBuilder("cfg", "comfyui")
    kb.toggle("expander", "🧠 Expansor", True)
    kb.toggle("hidden", "Oculto", False, visible=False)
    kb.submenu("🧩 Flujo: Ágil", to="comfy_flow")
    kb.row(None, kb.btn("A", "a"), None)
    mk = kb.build()
    assert _texts(mk) == ["🧠 Expansor: activado", "🧩 Flujo: Ágil ▸", "A"]
    assert _data(mk) == ["cfg:comfyui:expander", "cfg:comfy_flow:~open", "cfg:comfyui:a"]


def test_reserved_action_names_rejected():
    kb = KeyboardBuilder("cfg", "s")
    with pytest.raises(CallbackDataError):
        kb.btn("x", "~open")


def test_tabs_single_tab_not_drawn_and_state_read():
    kb = KeyboardBuilder("cfg", "flow", {"tab.group": "edit"})
    assert kb.tabs("group", {"gen": "Generar", "edit": "Editar"}) == "edit"
    assert _texts(kb.build()) == ["Generar", "• Editar •"]
    kb2 = KeyboardBuilder("cfg", "flow")
    assert kb2.tabs("group", [("gen", "Generar")]) == "gen"
    assert kb2.build().inline_keyboard == []
    kb3 = KeyboardBuilder("cfg", "flow", {"tab.group": "gone"})
    assert kb3.tabs("group", {"gen": "G", "edit": "E"}, default="edit") == "edit"


def test_section_state():
    kb = KeyboardBuilder("cfg", "s", {"sec.adv": "1"})
    assert kb.section("adv", "⚙️ Avanzado") is True
    assert kb.section("other", "Otro") is False
    assert _texts(kb.build()) == ["⚙️ Avanzado ▾", "Otro ▸"]
    assert _data(kb.build())[0] == "cfg:s:~sec:adv"


def test_paginate_pages_and_clamps():
    items = [f"i{n}" for n in range(25)]
    kb = KeyboardBuilder("var", "list", {"page.items": "1"})
    shown = kb.paginate("items", items, page_size=10, render=lambda it, i: kb.btn(it, "pick", i))
    assert shown == items[10:20]
    nav = kb.build().inline_keyboard[-1]
    assert [b.text for b in nav] == ["«", "2/3", "»"]
    assert [b.callback_data for b in nav] == ["var:list:~pg:items.0", "var:_:~noop", "var:list:~pg:items.2"]
    kb2 = KeyboardBuilder("var", "list", {"page.items": "99"})
    assert kb2.paginate("items", items, page_size=10, render=lambda it, i: kb2.btn(it, "pick", i)) == items[20:]
    kb3 = KeyboardBuilder("var", "list")
    kb3.paginate("items", items[:3], page_size=10, render=lambda it, i: kb3.btn(it, "pick", i))
    assert len(kb3.build().inline_keyboard) == 3  # no nav row for a single page


def test_markup_helper_skips_empty_rows():
    kb = KeyboardBuilder("x", "s")
    mk = markup(kb.btn("A", "a"), [], [kb.btn("B", "b"), None])
    assert _texts(mk) == ["A", "B"]


# --- ready-made buttons keep the callback contracts of the handlers ------------
def test_ready_made_buttons_match_current_keyboards():
    assert _data(B.keyboard(B.prompt_confirm())) == _data(legacy.confirmation_keyboard())
    assert _data(B.keyboard(B.faceswap_confirm())) == _data(legacy.faceswap_confirmation_keyboard())
    assert _data(B.keyboard(B.cancel_job("job1"))) == _data(legacy.cancel_job_keyboard("job1"))
    assert _data(B.keyboard(B.cancel_job())) == _data(legacy.cancel_job_keyboard())
    assert _data(B.keyboard(B.regen(show_cancel=True))) == _data(
        legacy.image_regenerate_keyboard(show_cancel=True)
    )
    assert _data(B.keyboard(B.refine("tk"))) == _data(legacy.refine_confirm_keyboard("tk"))
    assert _data(B.keyboard(B.refining())) == _data(legacy.refining_keyboard())
    assert _texts(B.keyboard(B.refine("tk"))) == _texts(legacy.refine_confirm_keyboard("tk"))
    assert _data(B.keyboard(B.chain([("edit", "Editar"), ("retake", "Otra toma")]))) == [
        "pipe:edit",
        "pipe:retake",
    ]
    assert B.keyboard(None, []).inline_keyboard == []
