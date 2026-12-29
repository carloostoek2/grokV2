"""Smoke e2e offline de routing telegram (item 5, Task 4, D9).

`Dispatcher(storage=MemoryStorage())` + `Bot("42:TEST")` + `register_all` con
deps fake → `dp.feed_update` de updates reales de aiogram. Sin red/token;
los asserts fijan strings transcritos de grok. Fixtures anonimizados.
"""

from __future__ import annotations

from aiogram import Bot

from conftest import (
    CHAT_ID,
    USER_ID,
    callback_query,
    callback_update,
    make_deps,
    make_dispatcher,
    message_update,
    text_message,
)

_BOT = Bot("42:TEST")


def _send_texts(deps) -> list[str]:
    return [c["text"] for c in deps.gateway.calls_by_method("send_message")]


async def test_routing_start_welcome():
    deps = make_deps()
    dp, deps = make_dispatcher(deps)
    await dp.feed_update(_BOT, message_update(text_message("/start")))
    texts = _send_texts(deps)
    assert any("Modelo actual:" in t for t in texts)
    assert any("Envame un prompt y te genero la imagen" in t for t in texts)


async def test_routing_config_home_screen():
    deps = make_deps()
    dp, deps = make_dispatcher(deps)
    await dp.feed_update(_BOT, message_update(text_message("/config")))
    sent = deps.gateway.calls_by_method("send_message")[-1]
    assert sent["text"].startswith("<b>⚙️ Configuración</b>\n\nModelo activo:")


async def test_routing_comfyui_flow_tab_and_video_picker():
    deps = make_deps()
    deps.update_config.set_model(USER_ID, "comfyui")
    dp, deps = make_dispatcher(deps)
    await dp.feed_update(_BOT, message_update(text_message("/config")))
    mid = deps.gateway.calls_by_method("send_message")[-1]["sent"].message_id
    await dp.feed_update(_BOT, callback_update(callback_query("cfg:comfyui:~open", message_id=mid)))
    await dp.feed_update(_BOT, callback_update(callback_query("cfg:comfy_flow:~open", message_id=mid)))
    await dp.feed_update(
        _BOT, callback_update(callback_query("cfg:comfy_flow:~tab:group.generate", message_id=mid))
    )
    await dp.feed_update(
        _BOT, callback_update(callback_query("cfg:comfy_flow:pick:agil_moody", message_id=mid))
    )
    assert deps.sessions.get_config(USER_ID).comfyui.model == "agil_moody"

    await dp.feed_update(_BOT, message_update(text_message("/video")))
    vid = deps.gateway.calls_by_method("send_message")[-1]["sent"].message_id
    await dp.feed_update(_BOT, callback_update(callback_query("cfg:video_duration:~open", message_id=vid)))
    await dp.feed_update(_BOT, callback_update(callback_query("cfg:video_duration:pick:10", message_id=vid)))
    assert deps.sessions.get_config(USER_ID).video.duration == 10


async def test_routing_listas_add_item_and_plain_prompt_unaffected():
    deps = make_deps()
    dp, deps = make_dispatcher(deps)
    await dp.feed_update(_BOT, message_update(text_message("/listas")))
    mid = deps.gateway.calls_by_method("send_message")[-1]["sent"].message_id
    await dp.feed_update(_BOT, callback_update(callback_query("var:lists:~open", message_id=mid)))
    await dp.feed_update(_BOT, callback_update(callback_query("var:list:~open:poses", message_id=mid)))
    await dp.feed_update(_BOT, callback_update(callback_query("var:list_add:~open", message_id=mid)))
    await dp.feed_update(_BOT, message_update(text_message("saltando feliz", message_id=9)))
    assert "saltando feliz" in deps.manage_lists.get_list("poses")
    assert deps.menus.awaiting_input(USER_ID) is None


async def test_routing_confirm_no_cancels():
    deps = make_deps()
    deps.pending.set(USER_ID, "un prompt de ejemplo")
    dp, deps = make_dispatcher(deps)
    await dp.feed_update(_BOT, callback_update(callback_query("confirm:no", message_id=3)))
    edits = deps.gateway.calls_by_method("edit_message_text")
    assert edits[-1]["text"] == "Generacion cancelada."
    assert deps.pending.get(USER_ID) is None


async def test_routing_seedream_text_direct():
    deps = make_deps()
    deps.update_config.set_model(USER_ID, "seedream")
    dp, deps = make_dispatcher(deps)
    await dp.feed_update(_BOT, message_update(text_message("un pato de goma azul")))
    sends = deps.gateway.calls_by_method("send_message")
    assert sends[-1]["text"].startswith("Generando imagen con Seedream 5.0...")
    assert deps.gateway.calls_by_method("send_photo"), "esperaba el resultado en photo"
