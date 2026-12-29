"""Tests del menú `/config` sobre el framework (handlers config_cmd/comfyui/lora).

Árbol: inicio → Cambiar modelo (pestañas) / Ajustes de <activo>; Grok/Nano/Video
con pickers que regresan solos; ComfyUI → Flujo (pestañas) / LoRAs / Ajustes →
Semilla. Los taps llegan como en vivo: ``callback.message`` es el panel del BOT
(``from_user`` = bot), regresión del smoke 2026-09-04. 0 red / 0
``unittest.mock``. Fixtures anonimizados.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

from aiogram import Bot
from aiogram.types import CallbackQuery, Message

from grokbot.application.comfy_loras import ListComfyLorasUseCase
from grokbot.telegram.lora_ids import lora_short_id

from conftest import (
    CHAT_ID,
    USER_ID,
    FakeLoraCatalog,
    callback_query,
    callback_update,
    flat_callback_data,
    make_chat,
    make_deps,
    make_dispatcher,
    make_user,
    message_update,
    text_message,
)

_UID = USER_ID
_CHAT = CHAT_ID
_BOT = Bot("42:TEST")
_PANEL_BOT_ID = 999999999
_STALE = "Esta pantalla ya no está activa. Usa /config para empezar de nuevo."
_DENY = "La configuración solo está disponible en chats privados."


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _bot_panel_callback(data: str, message_id: int, *, user_id: int = _UID) -> CallbackQuery:
    panel = Message(
        message_id=message_id,
        date=datetime.now(timezone.utc),
        chat=make_chat(_CHAT, type="private"),
        from_user=make_user(_PANEL_BOT_ID, is_bot=True),
        text="base",
    )
    return CallbackQuery(
        id="cb-botpanel",
        from_user=make_user(user_id),
        chat_instance="chat-instance",
        message=panel,
        data=data,
    )


async def _open(command: str = "/config", deps=None):
    deps = deps if deps is not None else make_deps()
    dp, deps = make_dispatcher(deps)
    await dp.feed_update(_BOT, message_update(text_message(command)))
    mid = deps.gateway.calls_by_method("send_message")[-1]["sent"].message_id
    return dp, deps, mid


def _panel(deps) -> dict:
    for call in reversed(deps.gateway.calls):
        if call["method"] in ("send_message", "edit_message_text"):
            return call
    raise AssertionError("sin panel")


def _labels(call) -> list[str]:
    markup = call["reply_markup"]
    return [b.text for row in markup.inline_keyboard for b in row] if markup else []


def _data_for(call, prefix: str) -> str:
    for row in call["reply_markup"].inline_keyboard:
        for b in row:
            if b.text.startswith(prefix):
                return b.callback_data
    raise AssertionError(f"botón {prefix!r} no encontrado en {_labels(call)}")


def _answer(deps) -> dict:
    return deps.gateway.calls_by_method("answer_callback")[-1]


async def _tap(dp, deps, mid, data: str) -> dict:
    await dp.feed_update(_BOT, callback_update(_bot_panel_callback(data, mid)))
    return _answer(deps)


async def _press(dp, deps, mid, label_prefix: str) -> dict:
    return await _tap(dp, deps, mid, _data_for(_panel(deps), label_prefix))


async def _say(dp, text: str) -> None:
    await dp.feed_update(_BOT, message_update(text_message(text, message_id=50)))


def _cfg(deps):
    return deps.sessions.get_config(_UID)


async def _open_comfyui(deps=None):
    deps = deps if deps is not None else make_deps()
    deps.update_config.set_model(_UID, "comfyui")
    dp, deps, mid = await _open("/config", deps)
    await _press(dp, deps, mid, "⚙️ Ajustes de ComfyUI")
    return dp, deps, mid


# --------------------------------------------------------------------------- #
# Guards / panel
# --------------------------------------------------------------------------- #
async def test_config_denied_in_group():
    dp, deps = make_dispatcher(make_deps())
    await dp.feed_update(_BOT, message_update(text_message("/config", chat_type="group")))
    assert deps.gateway.calls_by_method("send_message")[-1]["text"] == _DENY


async def test_shortcut_denied_in_group_does_not_change_model():
    dp, deps = make_dispatcher(make_deps())
    await dp.feed_update(_BOT, message_update(text_message("/video", chat_type="group")))
    assert deps.gateway.calls_by_method("send_message")[-1]["text"] == _DENY
    assert _cfg(deps).model == "grok"


async def test_callback_denied_in_group():
    dp, deps, mid = await _open()
    cb = callback_query("cfg:models:~open", message_id=mid, chat_type="group")
    await dp.feed_update(_BOT, callback_update(cb))
    assert (_answer(deps)["text"], _answer(deps)["show_alert"]) == (_DENY, True)


async def test_stale_panel_and_close():
    dp, deps, mid = await _open()
    ans = await _tap(dp, deps, mid + 7, "cfg:models:~open")
    assert (ans["text"], ans["show_alert"]) == (_STALE, True)
    await _press(dp, deps, mid, "✖ Cerrar")
    assert _panel(deps)["text"] == "Configuración cerrada."
    assert _panel(deps)["reply_markup"] is None
    ans = await _tap(dp, deps, mid, "cfg:models:~open")
    assert ans["text"] == _STALE


async def test_new_config_makes_previous_panel_stale():
    dp, deps, first = await _open()
    await dp.feed_update(_BOT, message_update(text_message("/config")))
    ans = await _tap(dp, deps, first, "cfg:models:~open")
    assert ans["text"] == _STALE


# --------------------------------------------------------------------------- #
# Inicio y cambio de modelo
# --------------------------------------------------------------------------- #
async def test_home_summarizes_active_model_with_two_paths():
    dp, deps, mid = await _open()
    sent = _panel(deps)
    assert sent["text"].startswith("<b>⚙️ Configuración</b>\n\nModelo activo: <b>Grok Imagine")
    assert flat_callback_data(sent["reply_markup"]) == [
        "cfg:grok:~open",
        "cfg:models:~open",
        "cfg:_:~close",
    ]
    assert _labels(sent)[:2] == ["⚙️ Ajustes de Grok Imagine ▸", "🔁 Cambiar modelo ▸"]


async def test_models_tabs_and_pick_activates_and_opens_settings():
    dp, deps, mid = await _open()
    await _press(dp, deps, mid, "🔁 Cambiar modelo")
    panel = _panel(deps)
    assert panel["text"].startswith("<b>⚙️ Configuración › Modelo</b>")
    labels = _labels(panel)
    assert labels[:3] == ["• 🖼 Imagen •", "🎬 Video", "🧰 Herramientas"]
    assert any(label.startswith("✅ Grok Imagine (") for label in labels)
    assert "Seedream 5.0" in labels and "Grok Imagine Video" not in labels

    await _press(dp, deps, mid, "🎬 Video")
    assert "Grok Imagine Video" in _labels(_panel(deps))

    await _press(dp, deps, mid, "🖼 Imagen")
    ans = await _press(dp, deps, mid, "Seedream 5.0")
    assert _cfg(deps).model == "seedream"
    assert ans["text"] == "Modelo: Seedream 5.0"
    panel = _panel(deps)
    assert panel["text"].startswith("<b>⚙️ Configuración › Seedream 5.0</b>")
    assert "Modelo cambiado a <b>Seedream 5.0</b>." in panel["text"]


async def test_pick_same_model_says_already_using():
    dp, deps, mid = await _open()
    await _press(dp, deps, mid, "🔁 Cambiar modelo")
    ans = await _press(dp, deps, mid, "✅ Grok Imagine")
    assert ans["text"] == "Ya estás usando ese modelo."
    assert _panel(deps)["text"].startswith("<b>⚙️ Configuración › Grok Imagine</b>")


async def test_faceswap_screen_announces_real_flow():
    dp, deps, mid = await _open()
    await _press(dp, deps, mid, "🔁 Cambiar modelo")
    await _press(dp, deps, mid, "🧰 Herramientas")
    await _press(dp, deps, mid, "Face Swap")
    text = _panel(deps)["text"]
    assert "Usa /cambiar_source para configurar tu cara fuente." in text
    await _press(dp, deps, mid, "← Volver")
    assert _labels(_panel(deps))[0] == "⚙️ Ajustes de Face Swap ▸"


# --------------------------------------------------------------------------- #
# Grok / Nano
# --------------------------------------------------------------------------- #
async def test_grok_provider_picker_saves_and_returns():
    dp, deps, mid = await _open()
    await _press(dp, deps, mid, "⚙️ Ajustes de Grok Imagine")
    await _press(dp, deps, mid, "🔌 Proveedor")
    panel = _panel(deps)
    assert panel["text"].startswith("<b>⚙️ Configuración › Grok Imagine › Proveedor</b>")
    assert "✅ Kie.ai" in _labels(panel)

    ans = await _press(dp, deps, mid, "✅ Kie.ai")
    assert ans["text"] == "Ya está activo ese proveedor."

    ans = await _tap(dp, deps, mid, "cfg:grok_provider:pick:xai")
    assert _cfg(deps).grok_imagine_provider == "xai"
    assert ans["text"].startswith("Proveedor: xAI")
    panel = _panel(deps)
    assert "✅ Configuración de Grok Imagine actualizada y guardada." in panel["text"]
    assert any(label.startswith("🔌 Proveedor: xAI") for label in _labels(panel))


async def test_grok_variant_picker_toast():
    dp, deps, mid = await _open("/imagine")
    await _press(dp, deps, mid, "🎚 Calidad")
    ans = await _tap(dp, deps, mid, "cfg:grok_variant:pick:standard")
    assert _cfg(deps).grok_imagine_variant == "standard"
    assert ans["text"].startswith("Grok Imagine: Kie.ai • ")
    ans = await _tap(dp, deps, mid, "cfg:grok_variant:~open")
    ans = await _tap(dp, deps, mid, "cfg:grok_variant:pick:standard")
    assert ans["text"] == "Ya está activa esa configuración."


async def test_nano_offers_only_kie_and_replicate():
    dp, deps, mid = await _open("/nano")
    assert _cfg(deps).model == "nano_banana"
    await _press(dp, deps, mid, "🔌 Proveedor")
    data = flat_callback_data(_panel(deps)["reply_markup"])
    assert [d for d in data if ":pick:" in d] == [
        "cfg:nano_provider:pick:kie",
        "cfg:nano_provider:pick:replicate",
    ]
    ans = await _tap(dp, deps, mid, "cfg:nano_provider:pick:xai")
    assert (ans["text"], ans["show_alert"]) == ("Opción inválida.", True)


# --------------------------------------------------------------------------- #
# Video
# --------------------------------------------------------------------------- #
async def test_video_shortcut_opens_settings_with_kie_mode():
    dp, deps, mid = await _open("/video")
    assert _cfg(deps).model == "grok_video"
    panel = _panel(deps)
    assert panel["text"].startswith("<b>⚙️ Configuración › Grok Video</b>")
    labels = _labels(panel)
    assert any(label.startswith("🎭 Modo:") for label in labels)
    assert "Kie.ai: duración mínima 6s" in panel["text"]


async def test_video_aspect_picker_keeps_colon_values():
    dp, deps, mid = await _open("/video")
    await _press(dp, deps, mid, "📐 Aspecto")
    ans = await _tap(dp, deps, mid, "cfg:video_aspect:pick:16:9")
    assert ans["text"] == "Ya está activa esa relación de aspecto."
    ans = await _tap(dp, deps, mid, "cfg:video_aspect:pick:9:16")
    assert _cfg(deps).video.aspect_ratio == "9:16"
    assert ans["text"].startswith("Video: ")
    assert _panel(deps)["text"].startswith("<b>⚙️ Configuración › Grok Video</b>")


async def test_video_mode_hidden_and_blocked_without_kie():
    deps = make_deps()
    deps.update_config.set_grok_imagine_provider(_UID, "xai")
    dp, deps, mid = await _open("/video", deps)
    assert not any(label.startswith("🎭 Modo:") for label in _labels(_panel(deps)))
    ans = await _tap(dp, deps, mid, "cfg:video_mode:~open")
    assert ans["show_alert"] is True
    assert _cfg(deps).video.mode == make_deps().sessions.get_config(_UID).video.mode


async def test_video_duration_picker():
    dp, deps, mid = await _open("/video")
    await _press(dp, deps, mid, "⏱ Duración")
    ans = await _press(dp, deps, mid, "10s")
    assert _cfg(deps).video.duration == 10
    assert "10s" in ans["text"]


# --------------------------------------------------------------------------- #
# ComfyUI: resumen, flujos, ajustes y semilla
# --------------------------------------------------------------------------- #
async def test_comfyui_summary_has_three_sections():
    dp, deps, mid = await _open_comfyui()
    panel = _panel(deps)
    assert panel["text"].startswith("<b>⚙️ Configuración › ComfyUI</b>")
    assert "<b>Flujo:</b> Ágil Solo Edit" in panel["text"]
    assert "<b>Semilla (imágenes):</b> aleatoria por imagen" in panel["text"]
    assert _labels(panel)[:3] == ["🧩 Flujo: Ágil Solo Edit ▸", "🎨 LoRAs ▸", "⚙️ Ajustes ▸"]


async def test_comfyui_flow_tabs_group_by_meta_and_pick_returns():
    dp, deps, mid = await _open_comfyui()
    await _press(dp, deps, mid, "🧩 Flujo")
    panel = _panel(deps)
    labels = _labels(panel)
    assert labels[:3] == ["🖼 Generar", "• ✏️ Editar •", "🎬 Video"]
    assert "✅ Ágil Solo Edit" in labels and "Ágil solo" not in labels

    await _press(dp, deps, mid, "🖼 Generar")
    labels = _labels(_panel(deps))
    assert "Ágil solo" in labels and "Ágil Moody" in labels
    assert "Ágil Solo Edit" not in labels

    ans = await _press(dp, deps, mid, "Ágil Moody")
    assert _cfg(deps).comfyui.model == "agil_moody"
    assert ans["text"] == "ComfyUI flujo: Ágil Moody"
    panel = _panel(deps)
    assert panel["text"].startswith("<b>⚙️ Configuración › ComfyUI</b>\n\nConfiguración actualizada ✅")


async def test_comfyui_flow_rejects_unknown_id():
    dp, deps, mid = await _open_comfyui()
    await _press(dp, deps, mid, "🧩 Flujo")
    before = _cfg(deps)
    ans = await _tap(dp, deps, mid, "cfg:comfy_flow:pick:nope")
    assert (ans["text"], ans["show_alert"]) == ("Opción inválida.", True)
    assert _cfg(deps) == before


async def test_comfyui_seed_mode_and_number_input():
    dp, deps, mid = await _open_comfyui()
    await _press(dp, deps, mid, "⚙️ Ajustes")
    await _press(dp, deps, mid, "🎲 Semilla")
    panel = _panel(deps)
    assert panel["text"].startswith("<b>⚙️ Configuración › ComfyUI › Ajustes › Semilla</b>")
    assert "✅ Aleatoria por imagen" in _labels(panel)

    ans = await _press(dp, deps, mid, "Aleatoria por lote")
    assert _cfg(deps).comfyui.seed_mode == "batch"
    assert ans["text"] == "Semilla guardada para las próximas imágenes y lotes."
    assert _panel(deps)["text"].startswith("<b>⚙️ Configuración › ComfyUI › Ajustes</b>")

    await _press(dp, deps, mid, "🎲 Semilla")
    ans = await _press(dp, deps, mid, "✅ Aleatoria por lote")
    assert ans["text"] == "Ya está activa esa semilla."

    await _press(dp, deps, mid, "✏️ Fijar un número")
    await _say(dp, "abc")
    assert deps.gateway.calls_by_method("send_message")[-1]["text"].startswith("Usa /semilla")
    await _say(dp, "123456")
    cc = _cfg(deps).comfyui
    assert (cc.seed_mode, cc.seed) == ("fixed", 123456)
    panel = _panel(deps)
    assert panel["text"].startswith(
        "<b>⚙️ Configuración › ComfyUI › Ajustes</b>\n\n<i>Semilla fija guardada: 123456.</i>"
    )


async def test_pending_input_does_not_swallow_commands_and_cancel_returns():
    dp, deps, mid = await _open_comfyui()
    await _press(dp, deps, mid, "⚙️ Ajustes")
    await _press(dp, deps, mid, "🎲 Semilla")
    await _press(dp, deps, mid, "✏️ Fijar un número")
    await _say(dp, "/semilla lote")
    assert _cfg(deps).comfyui.seed_mode == "batch"
    assert deps.menus.awaiting_input(_UID) is not None
    await _say(dp, "/cancelar")
    assert deps.menus.awaiting_input(_UID) is None
    assert _panel(deps)["text"].startswith("<b>⚙️ Configuración › ComfyUI › Ajustes › Semilla</b>")


async def test_comfyui_seed_mode_rejects_unknown():
    dp, deps, mid = await _open_comfyui()
    await _press(dp, deps, mid, "⚙️ Ajustes")
    await _press(dp, deps, mid, "🎲 Semilla")
    before = _cfg(deps)
    ans = await _tap(dp, deps, mid, "cfg:comfy_seed:mode:bogus")
    assert (ans["text"], ans["show_alert"]) == ("Opción inválida.", True)
    assert _cfg(deps) == before


async def test_comfyui_prompt_expander_only_for_pe_flows_and_toggles():
    from grokbot.providers.comfyui.workflows.resolver import (
        configure_workflow_source,
        reset_workflow_source,
    )

    configure_workflow_source(source="embed", host="", profile="a100")
    try:
        dp, deps, mid = await _open_comfyui()
        await _press(dp, deps, mid, "⚙️ Ajustes")
        assert not any("Expansor" in label for label in _labels(_panel(deps)))

        cfg = _cfg(deps)
        deps.sessions.save_config(
            _UID, replace(cfg, comfyui=replace(cfg.comfyui, model="minimax_h3_image"))
        )
        await _tap(dp, deps, mid, "cfg:comfy_settings:~refresh")
        assert "🧠 Expansor de prompt: activado" in _labels(_panel(deps))

        ans = await _press(dp, deps, mid, "🧠 Expansor de prompt")
        assert _cfg(deps).comfyui.prompt_expander is False
        assert ans["text"] == "Expansor desactivado: se usará tu prompt tal cual."
        panel = _panel(deps)
        assert "Configuración actualizada ✅" in panel["text"]
        assert "<b>Expansor de prompt:</b> desactivado" in panel["text"]

        ans = await _press(dp, deps, mid, "🧠 Expansor de prompt")
        assert _cfg(deps).comfyui.prompt_expander is True
        assert ans["text"] == "Expansor de prompt activado."
    finally:
        reset_workflow_source()


# --------------------------------------------------------------------------- #
# ComfyUI: LoRAs extra
# --------------------------------------------------------------------------- #
async def _open_loras(deps=None):
    dp, deps, mid = await _open_comfyui(deps)
    await _press(dp, deps, mid, "🎨 LoRAs")
    return dp, deps, mid


async def test_lora_screen_and_catalog():
    dp, deps, mid = await _open_loras()
    panel = _panel(deps)
    assert panel["text"].startswith("<b>⚙️ Configuración › ComfyUI › LoRAs</b>")
    assert "LoRAs extra de <b>Ágil Solo Edit</b>" in panel["text"]
    assert "Sin LoRAs extra" in panel["text"]
    assert not any(label.startswith("↩ Vaciar") for label in _labels(panel))

    await _press(dp, deps, mid, "➕ Agregar")
    panel = _panel(deps)
    assert "LoRAs disponibles para <b>Ágil Solo Edit</b>" in panel["text"]
    assert "Mostrando 1–2 de 2." in panel["text"]
    labels = _labels(panel)
    assert any("style_a" in label for label in labels)
    assert any("style_b" in label for label in labels)


async def test_lora_add_adjust_show_and_remove():
    dp, deps, mid = await _open_loras()
    await _press(dp, deps, mid, "➕ Agregar")
    short = lora_short_id("style_b.safetensors")
    ans = await _tap(dp, deps, mid, f"cfg:lora_catalog:add:{short}")
    entries = _cfg(deps).comfyui.loras_for("agil_solo_edit")
    assert [e.name for e in entries] == ["style_b.safetensors"]
    assert entries[0].strength == 0.8
    assert ans["text"] == "LoRA agregado. Se aplicará a las próximas imágenes."
    panel = _panel(deps)
    assert panel["text"].startswith("<b>⚙️ Configuración › ComfyUI › LoRAs</b>")
    assert "<code>style_b.safetensors</code>" in panel["text"]

    ans = await _press(dp, deps, mid, "+")
    assert _cfg(deps).comfyui.loras_for("agil_solo_edit")[0].strength == 0.9
    assert ans["text"] == "Intensidad: 0.9"

    ans = await _press(dp, deps, mid, "style_b")
    assert (ans["text"], ans["show_alert"]) == ("style_b.safetensors", True)

    await _press(dp, deps, mid, "➕ Agregar")
    ans = await _tap(dp, deps, mid, f"cfg:lora_catalog:add:{short}")
    assert ans["text"] == "Ese LoRA ya está en el stack."

    await _press(dp, deps, mid, "← Volver")
    ans = await _press(dp, deps, mid, "🗑")
    assert _cfg(deps).comfyui.loras_for("agil_solo_edit") == ()
    assert ans["text"] == "LoRA extra quitado."

    ans = await _tap(dp, deps, mid, "cfg:lora:remove:5")
    assert (ans["text"], ans["show_alert"]) == ("Lista desactualizada. Abre 🎨 LoRAs de nuevo.", True)


async def test_lora_clear_asks_confirmation():
    dp, deps, mid = await _open_loras()
    await _press(dp, deps, mid, "➕ Agregar")
    await _tap(dp, deps, mid, f"cfg:lora_catalog:add:{lora_short_id('style_b.safetensors')}")
    await _press(dp, deps, mid, "↩ Vaciar stack")
    panel = _panel(deps)
    assert "¿Quitar los 1 LoRAs extra" in panel["text"]
    await _press(dp, deps, mid, "Cancelar")
    assert _cfg(deps).comfyui.loras_for("agil_solo_edit")
    await _press(dp, deps, mid, "↩ Vaciar stack")
    ans = await _press(dp, deps, mid, "✔ Sí")
    assert _cfg(deps).comfyui.loras_for("agil_solo_edit") == ()
    assert ans["text"] == "Stack vaciado: el flujo queda como de fábrica."


async def test_lora_search_filters_and_adds():
    dp, deps, mid = await _open_loras()
    await _press(dp, deps, mid, "🔎 Buscar")
    panel = _panel(deps)
    assert "Envía un fragmento" in panel["text"]
    assert _labels(panel) == ["← Cancelar"]

    await _say(dp, "style_b")
    panel = _panel(deps)
    assert panel["text"].startswith("<b>⚙️ Configuración › ComfyUI › LoRAs › Resultados</b>")
    assert "Coincidencias con «style_b»" in panel["text"]
    labels = _labels(panel)
    assert any("style_b" in label for label in labels)
    assert not any("style_a" in label for label in labels)

    await _press(dp, deps, mid, "style_b")
    assert [e.name for e in _cfg(deps).comfyui.loras_for("agil_solo_edit")] == ["style_b.safetensors"]

    await _press(dp, deps, mid, "🔎 Buscar")
    await _say(dp, "zzz")
    assert "Sin coincidencias con «zzz»" in _panel(deps)["text"]


async def test_lora_box_down_degrades_to_user_safe_copy():
    catalog = FakeLoraCatalog()
    catalog.fail = True
    deps = make_deps(comfy_loras=ListComfyLorasUseCase(catalog=catalog))
    dp, deps, mid = await _open_loras(deps)
    assert "No se pudo leer el catálogo de LoRAs" in _panel(deps)["text"]
    await _press(dp, deps, mid, "➕ Agregar")
    assert "No se pudo leer el catálogo de LoRAs" in _panel(deps)["text"]
    assert _cfg(deps).comfyui.loras_for("agil_solo_edit") == ()


async def test_lora_stack_is_isolated_per_flow():
    dp, deps, mid = await _open_loras()
    await _press(dp, deps, mid, "➕ Agregar")
    await _tap(dp, deps, mid, f"cfg:lora_catalog:add:{lora_short_id('style_b.safetensors')}")
    await _press(dp, deps, mid, "← Volver")
    await _press(dp, deps, mid, "🧩 Flujo")
    await _press(dp, deps, mid, "🖼 Generar")
    await _press(dp, deps, mid, "Ágil Moody")
    await _press(dp, deps, mid, "🎨 LoRAs")
    assert "Sin LoRAs extra" in _panel(deps)["text"]
    assert _cfg(deps).comfyui.loras_for("agil_solo_edit")


async def test_lora_catalog_paginates():
    names = tuple(f"lora_{n:02d}.safetensors" for n in range(11))
    deps = make_deps(comfy_loras=ListComfyLorasUseCase(catalog=FakeLoraCatalog(names)))
    dp, deps, mid = await _open_loras(deps)
    await _press(dp, deps, mid, "➕ Agregar")
    panel = _panel(deps)
    assert "Mostrando 1–8 de 11." in panel["text"]
    assert "1/2" in _labels(panel)
    await _press(dp, deps, mid, "»")
    panel = _panel(deps)
    assert "Mostrando 9–11 de 11." in panel["text"]
    assert any("lora_10" in label for label in _labels(panel))


# --------------------------------------------------------------------------- #
# /semilla (comando)
# --------------------------------------------------------------------------- #
async def test_seed_command_persists_and_rejects_invalid_input():
    dp, deps = make_dispatcher(make_deps())
    for command, mode, seed in (
        ("/semilla 0", "fixed", 0),
        ("/semilla lote", "batch", 0),
        ("/semilla aleatoria", "random", 0),
        ("/semilla 9223372036854775807", "fixed", 9223372036854775807),
    ):
        await dp.feed_update(_BOT, message_update(text_message(command)))
        cc = deps.sessions.get_config(_UID).comfyui
        assert (cc.seed_mode, cc.seed) == (mode, seed)
    before = deps.sessions.get_config(_UID)
    for value in ("-1", "9223372036854775808", "abc", "1 extra", "²"):
        await dp.feed_update(_BOT, message_update(text_message("/semilla " + value)))
        assert deps.sessions.get_config(_UID) == before


async def test_seed_command_status_noop_and_image_scope_copy():
    dp, deps = make_dispatcher(make_deps())
    await dp.feed_update(_BOT, message_update(text_message("/semilla")))
    texts = [c["text"] for c in deps.gateway.calls_by_method("send_message")]
    assert texts[-1].startswith("Semilla ComfyUI (imágenes): aleatoria por imagen.")

    await dp.feed_update(_BOT, message_update(text_message("/semilla 999")))
    assert deps.sessions.get_config(_UID).comfyui.seed == 999
    texts = [c["text"] for c in deps.gateway.calls_by_method("send_message")]
    assert "Semilla ComfyUI guardada" in texts[-1]
    assert "próximas imágenes y lotes" in texts[-1]

    await dp.feed_update(_BOT, message_update(text_message("/semilla 999")))
    texts = [c["text"] for c in deps.gateway.calls_by_method("send_message")]
    assert texts[-1] == "Ya está activa esa semilla."


# --------------------------------------------------------------------------- #
# Árbol completo
# --------------------------------------------------------------------------- #
async def test_config_tree_walk_all_buttons_resolve_and_fit():
    from grokbot.telegram.handlers import config_comfyui, config_lora  # noqa: F401
    from grokbot.telegram.handlers.config_menu import CONFIG_MENU
    from grokbot.telegram.menu import CALLBACK_DATA_MAX_BYTES

    deps = make_deps()
    await CONFIG_MENU.preview(deps, user_id=_UID, chat_id=_CHAT)  # validate + attach
    for model in ("grok", "nano_banana", "grok_video", "comfyui", "seedream", "faceswap"):
        deps.update_config.set_model(_UID, model)
        for screen_id in CONFIG_MENU.screens:
            if screen_id == "simple" and model not in ("seedream", "faceswap"):
                continue
            if screen_id == "video_mode":
                continue  # contextual: requiere Kie (cubierto aparte)
            _, markup = await CONFIG_MENU.preview(deps, user_id=_UID, chat_id=_CHAT, screen=screen_id)
            for row in markup.inline_keyboard:
                for b in row:
                    data = b.callback_data
                    assert len(data.encode()) <= CALLBACK_DATA_MAX_BYTES, data
                    ns, target, action = data.split(":", 3)[:3]
                    assert ns == "cfg"
                    if target != "_":
                        assert target in CONFIG_MENU.screens, data
                    if not action.startswith("~"):
                        assert action in CONFIG_MENU.screens[target].actions, data
