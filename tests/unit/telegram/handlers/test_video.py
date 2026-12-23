"""Tests de orquestación de video (item 5, handlers/video.py).

Cubre text→video (confirm grok_video), foto+caption→video (imagen a video) y la
finalización O3 ante un ``ItemFailed`` (aun ``terminal=False``). 0 red / 0
``unittest.mock``.
"""

from __future__ import annotations

from aiogram import Bot

from conftest import (
    CHAT_ID,
    USER_ID,
    FakeVideoProvider,
    callback_query,
    callback_update,
    flat_callback_data,
    make_deps,
    make_dispatcher,
    make_photo_message,
    make_registry,
    message_update,
    text_message,
)
from grokbot.providers.base import ProviderError
from grokbot.telegram.handlers._common import SOURCE_MEDIA_UNAVAILABLE_MSG

_UID = USER_ID
_CHAT = CHAT_ID
_BOT = Bot("42:TEST")


async def _msg(deps, message):
    dp, deps = make_dispatcher(deps)
    await dp.feed_update(_BOT, message_update(message))
    return deps


async def _cb(deps, callback):
    dp, deps = make_dispatcher(deps)
    await dp.feed_update(_BOT, callback_update(callback))
    return deps


def _send_texts(deps) -> list[str]:
    return [c["text"] for c in deps.gateway.calls_by_method("send_message")]


async def test_video_text_confirm_yes_sends_video():
    deps = make_deps()
    deps.update_config.set_model(_UID, "grok_video")
    deps = await _msg(deps, text_message("un pato volando sobre un lago"))
    confirm = deps.gateway.calls_by_method("send_message")[-1]
    assert confirm["text"].startswith("¿Confirmas generar este video?")
    assert flat_callback_data(confirm["reply_markup"]) == ["confirm:yes", "confirm:no"]
    mid = confirm["sent"].message_id
    deps = await _cb(deps, callback_query("confirm:yes", message_id=mid))
    videos = deps.gateway.calls_by_method("send_video")
    assert videos, "esperaba el video enviado"
    # el video responde al prompt ORIGINAL del usuario (message_id=1), no al confirm.
    assert videos[-1]["reply_to_message_id"] == 1


async def test_video_photo_caption_i2v():
    deps = make_deps()
    deps.update_config.set_model(_UID, "grok_video")
    deps = await _msg(
        deps, make_photo_message(caption="haz que el agua caiga", file_id="FAKE:src_video")
    )
    texts = _send_texts(deps)
    assert any(t.startswith("Animando imagen con <b>grok-imagine-video</b>") for t in texts)
    videos = deps.gateway.calls_by_method("send_video")
    assert videos
    # el video imagen-a-video responde a la foto que lo invocó (message_id=1).
    assert videos[-1]["reply_to_message_id"] == 1


async def test_video_photo_caption_source_fetch_failure_degrades():
    """M2: foto+caption i2v con file_id expirado → degrada user-safe, sin video."""
    deps = make_deps()
    deps.update_config.set_model(_UID, "grok_video")
    deps = await _msg(
        deps,
        make_photo_message(caption="haz que el agua caiga", file_id="EXPIRED:src_video"),
    )
    texts = _send_texts(deps)
    assert SOURCE_MEDIA_UNAVAILABLE_MSG in texts
    assert "EXPIRED" not in texts[-1], "no filtra el file_id al usuario"
    assert deps.gateway.calls_by_method("send_video") == []
    assert deps.job_manager.active_jobs(_UID) == (), "el flujo i2v no abre job"


async def test_video_itemfailed_terminal_false_finalizes():
    """O3: ItemFailed aun ``terminal=False`` finaliza el flujo (sin reintento)."""
    registry = make_registry(
        kie=FakeVideoProvider(
            outcomes=[ProviderError("fallo video", user_message="Fallo el video.")]  # base retryable=True
        )
    )
    deps = make_deps(registry=registry)
    deps.update_config.set_model(_UID, "grok_video")
    deps = await _msg(deps, text_message("un dron sobrevolando una ciudad"))
    confirm = deps.gateway.calls_by_method("send_message")[-1]
    mid = confirm["sent"].message_id
    deps = await _cb(deps, callback_query("confirm:yes", message_id=mid))
    assert not deps.gateway.calls_by_method("send_video"), "video fallido no se envía"
    out = [c["text"] for c in deps.gateway.calls_by_method("edit_message_text")]
    out += _send_texts(deps)
    assert any("Fallo el video." in t for t in out)


async def test_video_grok_caption_uses_display_model_name():
    deps = make_deps()
    deps.update_config.set_model(_UID, "grok_video")
    deps = await _msg(
        deps, make_photo_message(caption="anima", file_id="FAKE:src_video")
    )
    caption = deps.gateway.calls_by_method("send_video")[-1]["caption"]
    assert "<b>Modelo:</b> Grok Imagine Video" in caption
    assert "<b>Tiempo:</b> " in caption


async def test_video_comfyui_caption_uses_comfy_flow_not_base_label(tmp_path):
    """Regression: ComfyUI video must NOT show Grok Video's 'Modelo: Base'."""
    from grokbot.domain.generation import GenerationResult, MediaType

    vid = tmp_path / "wan.mp4"
    vid.write_bytes(b"mp4-bytes")

    class _FakeComfyVideo:
        available = True

        def supports(self, request):
            return request.provider == "comfyui" and request.media_type is MediaType.VIDEO

        async def generate(self, request, *, source_image=None):
            return GenerationResult(
                provider="comfyui",
                model_id=request.model_id,
                media_type=MediaType.VIDEO,
                file_path=str(vid),
                meta={
                    "file_paths": [str(vid)],
                    "flow_id": "wan_i2v",
                    "flow_name": "Wan I2V",
                    "model_name": "wan2.2_ti2v_5B_fp16.safetensors",
                    "loras": [],
                    "seed": 42,
                    "seed_mode": "random",
                },
            )

    deps = make_deps(registry=make_registry(comfyui=_FakeComfyVideo()))
    deps.update_config.set_model(_UID, "comfyui")
    deps.update_config.set_comfyui(_UID, model="wan_i2v")
    deps = await _msg(
        deps, make_photo_message(caption="anima", file_id="FAKE:src_video")
    )
    caption = deps.gateway.calls_by_method("send_video")[-1]["caption"]
    assert "<b>Flujo:</b> Wan I2V" in caption
    assert "<b>Modelo:</b> wan2.2_ti2v_5B_fp16.safetensors" in caption
    assert "<b>LoRAs:</b> ninguna" in caption
    assert "<b>Semilla:</b> 42 (aleatoria por imagen)" in caption
    assert "Base" not in caption
