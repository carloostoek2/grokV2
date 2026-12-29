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
from grokbot.telegram.menu.core import Int, InvalidArg, Lookup, OneOf, Str
from grokbot.telegram.menu.keyboard import Button, KeyboardBuilder, format_label, markup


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


def test_action_codec_rejects_empty_segments_and_oversized():
    assert decode_action("job:", "job") is None
    assert decode_action("job::abc", "job") is None
    ref = decode_action("job:stop:", "job")
    assert (ref.action, ref.arg) == ("stop", None)
    with pytest.raises(CallbackDataError):
        encode_action("job", "")
    with pytest.raises(CallbackDataError):
        encode_action("job", "a:b")
    with pytest.raises(CallbackDataError):
        encode_action("job", "stop", "x" * CALLBACK_DATA_MAX_BYTES)
    with pytest.raises(CallbackDataError):
        encode_action("job", "stop", "ñ" * 30)


def test_short_ids_resolve_and_forget():
    ids = ShortIds()
    tok = ids.token("a_very_long_lora_name_v2.safetensors")
    assert len(tok) == 8 and tok == short_id("a_very_long_lora_name_v2.safetensors")
    assert ids.resolve(tok) == "a_very_long_lora_name_v2.safetensors"
    assert ids.resolve("deadbeef") is None
    ids.clear()
    assert ids.resolve(tok) is None


def test_short_ids_remember_replaces_stale_values():
    ids = ShortIds()
    first, second = ids.remember(["uno", "dos"])
    assert (ids.resolve(first), ids.resolve(second)) == ("uno", "dos")
    (fresh,) = ids.remember(["tres"])
    assert ids.resolve(fresh) == "tres"
    assert ids.resolve(first) is None and ids.resolve(second) is None


# --- argument specs ---------------------------------------------------------------
def test_int_spec_bounds_and_malformed_values():
    spec = Int(min=-5, max=5)
    assert spec.parse(None, "-5") == -5
    assert spec.parse(None, "5") == 5
    for raw in (None, "", "-", "--1", "+1", "1.0", " 1", "١"):
        with pytest.raises(InvalidArg):
            spec.parse(None, raw)
    with pytest.raises(InvalidArg):
        spec.parse(None, "6")
    with pytest.raises(InvalidArg):
        spec.parse(None, "-6")


def test_str_and_lookup_specs():
    with pytest.raises(InvalidArg):
        Str().parse(None, None)
    with pytest.raises(InvalidArg):
        Str().parse(None, "")
    assert Str(max_len=3).parse(None, "abc") == "abc"
    with pytest.raises(InvalidArg):
        Str(max_len=3).parse(None, "abcd")

    values = {"tok": "long-name"}
    lookup = Lookup(lambda _ctx, raw: values.get(raw))
    assert lookup.parse(None, "tok") == "long-name"
    with pytest.raises(InvalidArg):
        lookup.parse(None, "missing")
    with pytest.raises(InvalidArg):
        lookup.parse(None, None)


def test_oneof_materializes_one_shot_iterables():
    spec = OneOf(x for x in ("a", "b"))
    assert spec.options(None) == ["a", "b"]
    assert spec.options(None) == ["a", "b"]
    assert spec.parse(None, "b") == "b"
    with pytest.raises(InvalidArg):
        spec.parse(None, "z")
    dynamic = OneOf(lambda ctx: (ctx,))
    marker = object()
    assert dynamic.parse(marker, str(marker)) is marker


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


def test_button_validates_callback_data_size_and_url_buttons():
    with pytest.raises(CallbackDataError):
        Button("x", "a" * (CALLBACK_DATA_MAX_BYTES + 1))
    with pytest.raises(CallbackDataError):
        markup(Button("x", "ñ" * 33))
    mk = markup(KeyboardBuilder("x", "s").url_btn("web", "https://example.com"))
    cell = mk.inline_keyboard[0][0]
    assert cell.url == "https://example.com" and cell.callback_data is None
    assert _data(markup(Button("x", "a" * CALLBACK_DATA_MAX_BYTES))) == [
        "a" * CALLBACK_DATA_MAX_BYTES
    ]


def test_keyboard_helpers_visibility_and_edges():
    kb = KeyboardBuilder("cfg", "s")
    assert format_label(None, 7) == "7"
    assert format_label(lambda v: f"#{v}", 2) == "#2"
    assert format_label("{}!", 2) == "2!"
    kb.row(kb.btn("oculto", "a"), visible=False)
    kb.button("oculto", "a", visible=False)
    kb.choice("pick", [1, 2], visible=False)
    kb.toggle("t", "T", True, visible=False)
    assert kb.tabs("tabs", {"a": "A"}, visible=False) == "a"
    assert kb.tabs("empty", {}) is None
    assert kb.section("sec", "Sec", visible=False) is False
    assert (
        kb.paginate(
            "p", [1, 2], page_size=1, render=lambda x, i: kb.btn(str(x), "x", x), visible=False
        )
        == []
    )
    kb.row(kb.refresh_btn("Refrescar"))
    mk = kb.build()
    assert _texts(mk) == ["Refrescar"]
    assert _data(mk) == ["cfg:s:~refresh"]


def test_paginate_clamps_corrupt_or_negative_page_and_empty_list():
    kb = KeyboardBuilder("var", "list", {"page.items": "abc"})
    assert kb.paginate(
        "items", [1, 2, 3], page_size=2, render=lambda it, i: kb.btn(str(it), "pick", it)
    ) == [1, 2]
    assert kb.view["page.items"] == "0"

    kb2 = KeyboardBuilder("var", "list", {"page.items": "-5"})
    assert kb2.paginate(
        "items", [1, 2, 3], page_size=2, render=lambda it, i: kb2.btn(str(it), "pick", it)
    ) == [1, 2]
    assert kb2.view["page.items"] == "0"

    kb3 = KeyboardBuilder("var", "list")
    shown = kb3.paginate(
        "items",
        [1, 2, 3, 4],
        page_size=0,
        per_row=2,
        render=lambda it, i: kb3.btn(str(it), "pick", it),
    )
    assert shown == [1]

    kb4 = KeyboardBuilder("var", "list")
    assert (
        kb4.paginate("items", [], page_size=5, render=lambda it, i: kb4.btn(str(it), "x"))
        == []
    )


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
    assert _data(B.keyboard(B.regen())) == ["regen"]
    assert _data(B.keyboard(B.button("Suelto", "ns", "act", "1"))) == ["ns:act:1"]
    custom = B.confirm_row(
        "x", yes_action="ok", no_action="ko", yes_label="Sí", no_label="No", arg="a"
    )
    assert [b.callback_data for b in custom] == ["x:ok:a", "x:ko:a"]
    assert [b.text for b in custom] == ["Sí", "No"]
