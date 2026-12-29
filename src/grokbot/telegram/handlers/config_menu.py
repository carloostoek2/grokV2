"""Árbol del menú `/config` (instancia compartida + helpers de copy).

La instancia :data:`CONFIG_MENU` se declara aquí para que las pantallas vivan
repartidas en ``config_cmd`` (inicio, modelos, Grok/Nano/Video, simples),
``config_comfyui`` (ComfyUI: flujo, ajustes, semilla) y ``config_lora`` (LoRAs
extra) sin ciclos de import. ``config_cmd.register_config`` importa los otros
módulos (sus decoradores registran las pantallas) y registra el menú una vez.

Árbol::

    home ─┬─ models (pestañas Imagen · Video · Herramientas)
          ├─ grok ── grok_provider · grok_variant
          ├─ nano ── nano_provider · nano_variant
          ├─ video ─ video_model · video_duration · video_aspect ·
          │          video_resolution · video_mode (Kie) · video_provider
          ├─ comfyui ─┬─ comfy_flow (pestañas Generar · Editar · Video)
          │           ├─ lora ─ lora_catalog · lora_search → lora_results
          │           └─ comfy_settings ─ comfy_seed ─ comfy_seed_input
          └─ simple (Seedream / Face Swap)
"""

from __future__ import annotations

from grokbot.domain.catalog import MODELS
from grokbot.telegram.menu import Menu, private_only

DENY_PRIVATE_TEXT = "La configuración solo está disponible en chats privados."
STALE_TEXT = "Esta pantalla ya no está activa. Usa /config para empezar de nuevo."
CLOSE_TEXT = "Configuración cerrada."

CONFIG_MENU = Menu(
    "cfg",
    title="⚙️ Configuración",
    entry="home",
    guards=(private_only(DENY_PRIVATE_TEXT),),
    stale_text=STALE_TEXT,
    close_text=CLOSE_TEXT,
)

# Pantalla de ajustes de cada modelo top-level.
SETTINGS_SCREEN = {
    "grok": "grok",
    "nano_banana": "nano",
    "grok_video": "video",
    "comfyui": "comfyui",
    "seedream": "simple",
    "faceswap": "simple",
}

# Pestañas de "Cambiar modelo" (orden = orden de botones).
MODEL_GROUPS = {
    "image": ("🖼 Imagen", ("grok", "nano_banana", "seedream", "comfyui")),
    "video": ("🎬 Video", ("grok_video",)),
    "tools": ("🧰 Herramientas", ("faceswap",)),
}


def model_group(model_key: str) -> str:
    for group, (_, keys) in MODEL_GROUPS.items():
        if model_key in keys:
            return group
    return "image"


def settings_screen_for(model_key: str) -> str:
    return SETTINGS_SCREEN.get(model_key, "simple")


def model_name(model_key: str) -> str:
    return MODELS.get(model_key, {}).get("name", model_key)


__all__ = [
    "CLOSE_TEXT",
    "CONFIG_MENU",
    "DENY_PRIVATE_TEXT",
    "MODEL_GROUPS",
    "SETTINGS_SCREEN",
    "STALE_TEXT",
    "model_group",
    "model_name",
    "settings_screen_for",
]
