"""`/config` sobre el framework de menús: inicio, modelos, Grok/Nano/Video y simples.

Árbol completo y reparto por módulos en :mod:`config_menu`. Aquí viven:

* ``home`` — resumen del modelo activo con dos caminos: **⚙️ Ajustes de
  <activo>** (lo más frecuente, a un toque) y **🔁 Cambiar modelo**.
* ``models`` — pestañas Imagen · Video · Herramientas; elegir activa el modelo
  y abre sus ajustes.
* ``grok`` / ``nano`` / ``video`` — resumen + un picker por opción (proveedor,
  calidad/variante, modelo de video, duración, aspecto, resolución, modo Kie);
  cada picker guarda y regresa solo a su pantalla.
* ``simple`` — Seedream / Face Swap (sin opciones).

Atajos: ``/config`` y ``/model`` abren el inicio; ``/imagine``, ``/nano`` y
``/video`` activan el modelo y abren directo sus ajustes; ``/semilla`` fija la
semilla de ComfyUI por texto. Guards, panel viejo y respuesta del callback los
resuelve el framework (``telegram/menu``).
"""

from __future__ import annotations

import html
from functools import partial

from aiogram import Dispatcher, types
from aiogram.filters import Command

from grokbot.domain.catalog import (
    GROK_IMAGINE_VARIANTS,
    MODELS,
    NANO_BANANA_VARIANTS,
    resolve_grok_config,
    resolve_nano_banana_config,
)
from grokbot.domain.user_config import (
    COMFYUI_FLOW_LABELS,
    COMFYUI_SEED_LIMIT,
    VALID_VIDEO_ASPECT_RATIOS,
    VALID_VIDEO_DURATIONS,
    VALID_VIDEO_MODELS,
    VALID_VIDEO_MODES,
    VALID_VIDEO_RESOLUTIONS,
    kie_video_aspect_ratios,
    video_provider_for_config,
)
from grokbot.telegram.chat_ui import ChatUI
from grokbot.telegram.deps import BotDeps
from grokbot.telegram.formatters import (
    VIDEO_MODEL_LABELS,
    VIDEO_MODE_LABELS,
    comfyui_seed_label,
    model_display,
    prov_label,
)
from grokbot.telegram.handlers.config_menu import (
    CONFIG_MENU,
    DENY_PRIVATE_TEXT,
    MODEL_GROUPS,
    model_group,
    model_name,
    settings_screen_for,
)
from grokbot.telegram.menu import MenuContext, OneOf, Outcome, View

GROK_PROVIDERS = ("kie", "xai", "replicate")
NANO_PROVIDERS = ("kie", "replicate")
SIMPLE_MODELS = ("seedream", "faceswap")


def _esc(text: str) -> str:
    return html.escape(str(text), quote=False)


# --------------------------------------------------------------------------- #
# Copy
# --------------------------------------------------------------------------- #
def _grok(cfg) -> dict:
    return resolve_grok_config(cfg.grok_imagine_provider, cfg.grok_imagine_variant)


def _nano(cfg) -> dict:
    return resolve_nano_banana_config(cfg.nano_banana_provider, cfg.nano_banana_variant)


def model_label(cfg, key: str) -> str:
    """Etiqueta de un modelo en el selector (Grok/Nano muestran proveedor • variante)."""
    if key == "grok":
        res = _grok(cfg)
        return (
            f"Grok Imagine ({prov_label(res['provider'])} • "
            f"{GROK_IMAGINE_VARIANTS[res['variant']]['label']})"
        )
    if key == "nano_banana":
        res = _nano(cfg)
        return (
            f"Nano Banana ({prov_label(res['provider'])} • "
            f"{NANO_BANANA_VARIANTS[res['variant']]['label']})"
        )
    return model_name(key)


def _kie_map_duration(duration: int) -> int:
    return max(6, min(duration, 30))


def _video_duration_display(configured: int, provider: str | None) -> str:
    if provider == "kie":
        effective = _kie_map_duration(configured)
        if effective != configured:
            return f"{configured}s → {effective}s (Kie.ai)"
    return f"{configured}s"


def _video_summary(cfg) -> str:
    prov = video_provider_for_config(cfg)
    model_lbl = VIDEO_MODEL_LABELS.get(cfg.video.model, cfg.video.model)
    dur = _video_duration_display(cfg.video.duration, prov)
    summary = f"<b>{model_lbl}</b> • {dur} • {cfg.video.aspect_ratio} • {cfg.video.resolution}"
    if prov == "kie":
        summary += f" • {VIDEO_MODE_LABELS.get(cfg.video.mode, cfg.video.mode)}"
    return summary


def _video_toast(cfg) -> str:
    prov = video_provider_for_config(cfg)
    model_lbl = VIDEO_MODEL_LABELS.get(cfg.video.model, cfg.video.model)
    dur = _video_duration_display(cfg.video.duration, prov)
    text = f"Video: {model_lbl} • {dur} • {cfg.video.aspect_ratio} • {cfg.video.resolution}"
    if prov == "kie":
        text += f" • {VIDEO_MODE_LABELS.get(cfg.video.mode, cfg.video.mode)}"
    return text


def _aspect_reset_text(aspect: str | None) -> str:
    return (
        f" Relación de aspecto de video ajustada a {aspect} (compatible con Kie.ai)."
        if aspect
        else ""
    )


def _video_screen_text(cfg, *, updated: bool = False) -> str:
    prefix = "✅ Configuración de video actualizada y guardada.\n\n" if updated else ""
    text = (
        f"{prefix}"
        f"Actual: {_video_summary(cfg)}\n\n"
        "Toca una opción para cambiarla. El cambio se guarda inmediatamente."
    )
    if video_provider_for_config(cfg) == "kie":
        text += (
            "\n\n<i>Kie.ai: duración mínima 6s (3/5s se ajustan a 6s). "
            "Modelo 1.5 solo soporta imagen a video en Kie.ai. "
            "Modo Spicy solo funciona al animar imágenes generadas por el bot "
            "(reply a imagen del bot).</i>"
        )
    return text


def _variant_text(title: str, res: dict, variants: dict, *, updated: bool) -> str:
    spec = variants[res["variant"]]
    prefix = f"✅ Configuración de {title} actualizada y guardada.\n\n" if updated else ""
    return (
        f"{prefix}"
        f"Proveedor: <b>{prov_label(res['provider'])}</b>\n"
        f"Variante: <b>{spec['label']}</b>\n"
        f"<i>{spec['desc']}</i>\n\n"
        "Toca una opción para cambiarla. El cambio se guarda inmediatamente."
    )


def _variants_list_text(variants: dict, current: str) -> str:
    lines = []
    for key, spec in variants.items():
        mark = "✅ " if key == current else "• "
        lines.append(f"{mark}<b>{spec['label']}</b> — <i>{spec['desc']}</i>")
    return "\n".join(lines)


def _simple_model_text(cfg, *, activated: bool) -> str:
    model = MODELS.get(cfg.model, MODELS["grok"])
    head = "Modelo cambiado a" if activated else "Modelo activo:"
    lines = [f"{head} <b>{model['name']}</b>.\n", f"<i>{model['desc']}</i>\n"]
    if cfg.model == "faceswap":
        lines.append("Usa /cambiar_source para configurar tu cara fuente.\n")
        lines.append("Luego Envía fotos (incluso albumes) para hacer face swap.")
    elif cfg.model == "seedream":
        lines.append("Envíame un prompt para generar una imagen.")
        lines.append("O Envía una foto con caption para editarla.")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Inicio y cambio de modelo
# --------------------------------------------------------------------------- #
@CONFIG_MENU.screen("home")
async def home_screen(ctx: MenuContext) -> View:
    cfg = ctx.cfg
    lines = [f"Modelo activo: <b>{_esc(model_display(cfg)['name'])}</b>"]
    if cfg.model == "grok_video":
        lines.append(f"Video: {_video_summary(cfg)}")
    elif cfg.model == "comfyui":
        flow = COMFYUI_FLOW_LABELS.get(cfg.comfyui.model, cfg.comfyui.model)
        lines.append(f"Flujo: <b>{_esc(flow)}</b>")
    lines.append("")
    lines.append("Ajusta el modelo activo o cambia a otro. Los cambios se guardan al momento.")
    kb = ctx.keyboard()
    kb.submenu(f"⚙️ Ajustes de {model_name(cfg.model)}", to=settings_screen_for(cfg.model))
    kb.submenu("🔁 Cambiar modelo", to="models")
    return View("\n".join(lines), kb)


@CONFIG_MENU.screen("models", parent="home", title="Modelo")
async def models_screen(ctx: MenuContext) -> View:
    cfg = ctx.cfg
    kb = ctx.keyboard()
    tab = kb.tabs(
        "group",
        {group: label for group, (label, _) in MODEL_GROUPS.items()},
        default=model_group(cfg.model),
    )
    kb.choice(
        "pick",
        MODEL_GROUPS[tab][1],
        selected=cfg.model,
        label=lambda key: model_label(cfg, key),
    )
    return View(
        "Elige el modelo. Al tocarlo se activa y se abren sus ajustes.", kb
    )


@CONFIG_MENU.action("models", "pick", arg=OneOf(tuple(MODELS)))
async def pick_model(ctx: MenuContext, key: str) -> Outcome:
    same = ctx.cfg.model == key
    if not same:
        ctx.deps.update_config.set_model(ctx.uid, key)
    text = "Ya estás usando ese modelo." if same else f"Modelo: {MODELS[key]['name']}"
    return Outcome.go(settings_screen_for(key), text, flags={"activated": not same})


# --------------------------------------------------------------------------- #
# Grok Imagine
# --------------------------------------------------------------------------- #
@CONFIG_MENU.screen("grok", parent="home", title="Grok Imagine")
async def grok_screen(ctx: MenuContext) -> View:
    res = _grok(ctx.cfg)
    kb = ctx.keyboard()
    kb.submenu(f"🔌 Proveedor: {prov_label(res['provider'])}", to="grok_provider")
    kb.submenu(
        f"🎚 Calidad: {GROK_IMAGINE_VARIANTS[res['variant']]['label']}", to="grok_variant"
    )
    return View(
        _variant_text("Grok Imagine", res, GROK_IMAGINE_VARIANTS, updated=ctx.flag("updated")),
        kb,
    )


def _grok_toast(ctx: MenuContext) -> str:
    res = _grok(ctx.cfg)
    return (
        f"Grok Imagine: {prov_label(res['provider'])} • "
        f"{GROK_IMAGINE_VARIANTS[res['variant']]['label']}"
    )


def _set_grok_provider(model_key: str):
    def setter(ctx: MenuContext, provider: str) -> Outcome:
        result = ctx.deps.update_config.set_grok_imagine_provider(ctx.uid, provider)
        if not result.ok:
            return Outcome.invalid("Proveedor no disponible.")
        ctx.deps.update_config.set_model(ctx.uid, model_key)
        reset = _aspect_reset_text(result.aspect_reset_to)
        return Outcome.back(f"Proveedor: {prov_label(provider)}.{reset}", updated=True)

    return setter


CONFIG_MENU.picker(
    "grok_provider",
    parent="grok",
    title="Proveedor",
    options=GROK_PROVIDERS,
    get=lambda ctx: _grok(ctx.cfg)["provider"],
    set=_set_grok_provider("grok"),
    label=prov_label,
    text=lambda ctx: (
        f"Actual: <b>{prov_label(_grok(ctx.cfg)['provider'])}</b>\n\n"
        "Elige el proveedor de API de Grok Imagine."
    ),
    noop_text="Ya está activo ese proveedor.",
)


def _set_grok_variant(ctx: MenuContext, variant: str) -> Outcome:
    ctx.deps.update_config.set_grok_imagine_variant(ctx.uid, variant)
    ctx.deps.update_config.set_model(ctx.uid, "grok")
    return Outcome.back(_grok_toast(ctx), updated=True)


CONFIG_MENU.picker(
    "grok_variant",
    parent="grok",
    title="Calidad",
    options=tuple(GROK_IMAGINE_VARIANTS),
    get=lambda ctx: _grok(ctx.cfg)["variant"],
    set=_set_grok_variant,
    label=lambda v: GROK_IMAGINE_VARIANTS[v]["label"],
    text=lambda ctx: _variants_list_text(GROK_IMAGINE_VARIANTS, _grok(ctx.cfg)["variant"]),
    noop_text="Ya está activa esa configuración.",
)


# --------------------------------------------------------------------------- #
# Nano Banana
# --------------------------------------------------------------------------- #
@CONFIG_MENU.screen("nano", parent="home", title="Nano Banana")
async def nano_screen(ctx: MenuContext) -> View:
    res = _nano(ctx.cfg)
    kb = ctx.keyboard()
    kb.submenu(f"🔌 Proveedor: {prov_label(res['provider'])}", to="nano_provider")
    kb.submenu(
        f"🎚 Variante: {NANO_BANANA_VARIANTS[res['variant']]['label']}", to="nano_variant"
    )
    return View(
        _variant_text("Nano Banana", res, NANO_BANANA_VARIANTS, updated=ctx.flag("updated")),
        kb,
    )


def _nano_toast(ctx: MenuContext) -> str:
    res = _nano(ctx.cfg)
    return (
        f"Nano Banana: {prov_label(res['provider'])} • "
        f"{NANO_BANANA_VARIANTS[res['variant']]['label']}"
    )


def _set_nano_provider(ctx: MenuContext, provider: str) -> Outcome:
    result = ctx.deps.update_config.set_nano_banana_provider(ctx.uid, provider)
    if not result.ok:
        return Outcome.invalid("Proveedor no disponible.")
    ctx.deps.update_config.set_model(ctx.uid, "nano_banana")
    return Outcome.back(f"Proveedor: {prov_label(provider)}", updated=True)


def _set_nano_variant(ctx: MenuContext, variant: str) -> Outcome:
    ctx.deps.update_config.set_nano_banana_variant(ctx.uid, variant)
    ctx.deps.update_config.set_model(ctx.uid, "nano_banana")
    return Outcome.back(_nano_toast(ctx), updated=True)


CONFIG_MENU.picker(
    "nano_provider",
    parent="nano",
    title="Proveedor",
    options=NANO_PROVIDERS,
    get=lambda ctx: _nano(ctx.cfg)["provider"],
    set=_set_nano_provider,
    label=prov_label,
    text=lambda ctx: (
        f"Actual: <b>{prov_label(_nano(ctx.cfg)['provider'])}</b>\n\n"
        "Elige el proveedor de API de Nano Banana."
    ),
    noop_text="Ya está activo ese proveedor.",
)

CONFIG_MENU.picker(
    "nano_variant",
    parent="nano",
    title="Variante",
    options=tuple(NANO_BANANA_VARIANTS),
    get=lambda ctx: _nano(ctx.cfg)["variant"],
    set=_set_nano_variant,
    label=lambda v: NANO_BANANA_VARIANTS[v]["label"],
    text=lambda ctx: _variants_list_text(NANO_BANANA_VARIANTS, _nano(ctx.cfg)["variant"]),
    noop_text="Ya está activa esa configuración.",
)


# --------------------------------------------------------------------------- #
# Grok Imagine Video
# --------------------------------------------------------------------------- #
def _is_kie(ctx: MenuContext) -> bool:
    return video_provider_for_config(ctx.cfg) == "kie"


@CONFIG_MENU.screen("video", parent="home", title="Grok Video")
async def video_screen(ctx: MenuContext) -> View:
    cfg = ctx.cfg
    v = cfg.video
    kb = ctx.keyboard()
    kb.row(
        kb.nav_btn(f"🎞 Modelo: {VIDEO_MODEL_LABELS.get(v.model, v.model)}", "video_model"),
        kb.nav_btn(f"⏱ Duración: {v.duration}s", "video_duration"),
    )
    kb.row(
        kb.nav_btn(f"📐 Aspecto: {v.aspect_ratio}", "video_aspect"),
        kb.nav_btn(f"🖥 Resolución: {v.resolution}", "video_resolution"),
    )
    kb.submenu(
        f"🎭 Modo: {VIDEO_MODE_LABELS.get(v.mode, v.mode)}", to="video_mode", visible=_is_kie(ctx)
    )
    kb.submenu(f"🔌 Proveedor: {prov_label(_grok(cfg)['provider'])}", to="video_provider")
    return View(_video_screen_text(cfg, updated=ctx.flag("updated")), kb)


def _video_setter(field: str):
    def setter(ctx: MenuContext, value) -> Outcome:
        result = ctx.deps.update_config.set_video(ctx.uid, **{field: value})
        if not result.ok:
            return Outcome.invalid("Opción no disponible.")
        reset = _aspect_reset_text(result.aspect_reset_to)
        toast = _video_toast(ctx.cfg)
        return Outcome.back(f"{toast}.{reset}" if reset else toast, updated=True)

    return setter


def _video_aspects(ctx: MenuContext) -> tuple[str, ...]:
    if _is_kie(ctx):
        return tuple(kie_video_aspect_ratios(ctx.cfg.video.model))
    return VALID_VIDEO_ASPECT_RATIOS


CONFIG_MENU.picker(
    "video_model",
    parent="video",
    title="Modelo",
    options=VALID_VIDEO_MODELS,
    get=lambda ctx: ctx.cfg.video.model,
    set=_video_setter("model"),
    label=lambda v: VIDEO_MODEL_LABELS.get(v, v),
    noop_text="Ya está activo ese modelo.",
)
CONFIG_MENU.picker(
    "video_duration",
    parent="video",
    title="Duración",
    options=VALID_VIDEO_DURATIONS,
    get=lambda ctx: ctx.cfg.video.duration,
    set=_video_setter("duration"),
    label="{}s",
    per_row=4,
    noop_text="Ya está activa esa duración.",
)
CONFIG_MENU.picker(
    "video_aspect",
    parent="video",
    title="Aspecto",
    options=_video_aspects,
    get=lambda ctx: ctx.cfg.video.aspect_ratio,
    set=_video_setter("aspect_ratio"),
    per_row=4,
    noop_text="Ya está activa esa relación de aspecto.",
)
CONFIG_MENU.picker(
    "video_resolution",
    parent="video",
    title="Resolución",
    options=VALID_VIDEO_RESOLUTIONS,
    get=lambda ctx: ctx.cfg.video.resolution,
    set=_video_setter("resolution"),
    per_row=2,
    noop_text="Ya está activa esa resolución.",
)
CONFIG_MENU.picker(
    "video_mode",
    parent="video",
    title="Modo",
    options=VALID_VIDEO_MODES,
    get=lambda ctx: ctx.cfg.video.mode,
    set=_video_setter("mode"),
    label=lambda v: VIDEO_MODE_LABELS.get(v, v),
    per_row=3,
    noop_text="Ya está activo ese modo.",
    when=_is_kie,
)
CONFIG_MENU.picker(
    "video_provider",
    parent="video",
    title="Proveedor",
    options=GROK_PROVIDERS,
    get=lambda ctx: _grok(ctx.cfg)["provider"],
    set=_set_grok_provider("grok_video"),
    label=prov_label,
    text=lambda ctx: (
        f"Actual: <b>{prov_label(_grok(ctx.cfg)['provider'])}</b>\n\n"
        "El proveedor es compartido con Grok Imagine (imagen)."
    ),
    noop_text="Ya está activo ese proveedor.",
)


# --------------------------------------------------------------------------- #
# Modelos sin opciones (Seedream / Face Swap)
# --------------------------------------------------------------------------- #
@CONFIG_MENU.screen(
    "simple",
    parent="home",
    title=lambda ctx: model_name(ctx.cfg.model),
    when=lambda ctx: ctx.cfg.model in SIMPLE_MODELS,
)
async def simple_screen(ctx: MenuContext) -> View:
    return View(_simple_model_text(ctx.cfg, activated=ctx.flag("activated")))


# --------------------------------------------------------------------------- #
# Comandos
# --------------------------------------------------------------------------- #
_SEED_MAX = COMFYUI_SEED_LIMIT - 1
SEED_USAGE = f"Usa /semilla aleatoria, /semilla lote o un entero entre 0 y {_SEED_MAX}."


def parse_fixed_seed(value: str) -> int | None:
    """Entero de semilla fija válido (0…límite) o None."""
    value = value.strip()
    if value.isascii() and value.isdecimal() and len(value) <= len(str(_SEED_MAX)):
        seed = int(value)
        if seed <= _SEED_MAX:
            return seed
    return None


async def _reject_non_private_message(message: types.Message, deps: BotDeps) -> bool:
    from grokbot.telegram.middlewares import chat_is_private

    if chat_is_private(message.chat):
        return False
    await ChatUI.for_message(deps.gateway, message).send_text(DENY_PRIVATE_TEXT)
    return True


async def cmd_seed(message: types.Message, deps: BotDeps) -> None:
    if await _reject_non_private_message(message, deps):
        return
    parts = (message.text or "").split()
    uid = message.from_user.id
    ui = ChatUI.for_message(deps.gateway, message)
    cc = deps.sessions.get_config(uid).comfyui
    if len(parts) == 1:
        await ui.send_text(
            f"Semilla ComfyUI (imágenes): {comfyui_seed_label(cc.seed_mode, cc.seed)}.\n"
            "Usa /semilla aleatoria, /semilla lote o /semilla 123456."
        )
        return
    value = parts[1].lower()
    mode = {"aleatoria": "random", "lote": "batch"}.get(value)
    seed = None
    if mode is None:
        seed = parse_fixed_seed(value)
        mode = "fixed" if seed is not None else None
    result = deps.update_config.set_comfyui_seed(uid, mode, seed) if len(parts) == 2 and mode else None
    if result is None or not result.ok:
        await ui.send_text(SEED_USAGE)
        return
    if not result.changed:
        await ui.send_text("Ya está activa esa semilla.")
        return
    cc = deps.sessions.get_config(uid).comfyui
    await ui.send_text(
        f"Semilla ComfyUI guardada: {comfyui_seed_label(cc.seed_mode, cc.seed)}. "
        "Se aplicará a las próximas imágenes y lotes."
    )


async def cmd_config(message: types.Message, deps: BotDeps) -> None:
    """/config y /model: abre el inicio del menú."""
    await CONFIG_MENU.open_from(message, deps)


async def _activate_and_open(message: types.Message, deps: BotDeps, model_key: str) -> None:
    if await _reject_non_private_message(message, deps):
        return
    deps.update_config.set_model(message.from_user.id, model_key)
    await CONFIG_MENU.open_from(message, deps, screen=settings_screen_for(model_key))


async def cmd_imaginess(message: types.Message, deps: BotDeps) -> None:
    """/imagine e /imaginess: activa Grok Imagine y abre sus ajustes."""
    await _activate_and_open(message, deps, "grok")


async def cmd_nano(message: types.Message, deps: BotDeps) -> None:
    """/nano e /nanobanana: activa Nano Banana y abre sus ajustes."""
    await _activate_and_open(message, deps, "nano_banana")


async def cmd_video(message: types.Message, deps: BotDeps) -> None:
    """/video: activa Grok Imagine Video y abre sus ajustes."""
    await _activate_and_open(message, deps, "grok_video")


# --------------------------------------------------------------------------- #
# Registro
# --------------------------------------------------------------------------- #
def register_config(dp: Dispatcher, deps: BotDeps) -> None:
    """Comandos de /config + el menú ``cfg`` (callbacks y entradas de texto).

    Importa ``config_comfyui`` y ``config_lora`` para que sus pantallas queden
    declaradas antes de validar el árbol. Va antes de los flujos de texto
    genérico: una entrada pendiente (semilla, búsqueda de LoRA) gana al prompt.
    """
    from grokbot.telegram.handlers import config_comfyui, config_lora  # noqa: F401

    dp.message.register(partial(cmd_seed, deps=deps), Command("semilla"))
    dp.message.register(partial(cmd_config, deps=deps), Command("config", "model"))
    dp.message.register(partial(cmd_imaginess, deps=deps), Command("imagine", "imaginess"))
    dp.message.register(partial(cmd_nano, deps=deps), Command("nano", "nanobanana"))
    dp.message.register(partial(cmd_video, deps=deps), Command("video"))
    CONFIG_MENU.register(dp, deps)


__all__ = [
    "SEED_USAGE",
    "cmd_config",
    "cmd_imaginess",
    "cmd_nano",
    "cmd_seed",
    "cmd_video",
    "model_label",
    "parse_fixed_seed",
    "register_config",
]
