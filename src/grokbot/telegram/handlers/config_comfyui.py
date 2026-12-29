"""`/config` → ComfyUI: resumen + submenús Flujo, LoRAs y Ajustes.

* ``comfyui`` — resumen (tarjeta, flujo, semilla, LoRAs extra, expansor) y tres
  entradas: **🧩 Flujo**, **🎨 LoRAs** (``config_lora``) y **⚙️ Ajustes**.
* ``comfy_flow`` — flujos del perfil activo en pestañas **Generar · Editar ·
  Video**. La pestaña sale del ``_meta`` de cada plantilla
  (``resolver.flow_menu_group``), así que agregar un flujo no exige tocar el
  menú. Elegir guarda, activa ComfyUI y regresa al resumen.
* ``comfy_settings`` — semilla y expansor de prompt (el interruptor solo aparece
  si el flujo activo tiene expansor).
* ``comfy_seed`` / ``comfy_seed_input`` — modo de semilla y número fijo por texto.
"""

from __future__ import annotations

import html

from grokbot.domain.user_config import (
    COMFYUI_FLOW_LABELS,
    COMFYUI_MENU_HIDDEN_FLOWS,
    VALID_COMFYUI_SEED_MODES,
)
from grokbot.telegram.formatters import comfyui_seed_label
from grokbot.telegram.handlers.config_cmd import SEED_USAGE, parse_fixed_seed
from grokbot.telegram.handlers.config_menu import CONFIG_MENU
from grokbot.telegram.menu import MenuContext, OneOf, Outcome, View

FLOW_GROUP_LABELS = {
    "generate": "🖼 Generar",
    "edit": "✏️ Editar",
    "video": "🎬 Video",
}
FLOW_GROUP_HINTS = {
    "generate": "Generan desde texto.",
    "edit": "Editan la foto que envíes (foto con caption o reply).",
    "video": "Animan la foto que envíes.",
}


def _esc(text: str) -> str:
    return html.escape(str(text), quote=False)


def flow_label(flow_id: str) -> str:
    return COMFYUI_FLOW_LABELS.get(flow_id, flow_id)


def menu_flows() -> tuple[str, ...]:
    """Flujos visibles en el menú: no ocultos y permitidos por el perfil/GPU."""
    from grokbot.providers.comfyui.workflows.resolver import active_flow_ids

    allowed = active_flow_ids()
    return tuple(
        flow_id
        for flow_id in COMFYUI_FLOW_LABELS
        if flow_id not in COMFYUI_MENU_HIDDEN_FLOWS
        and (allowed is None or flow_id in allowed)
    )


def flows_by_group() -> dict[str, tuple[str, ...]]:
    """Flujos visibles agrupados por pestaña (solo grupos con flujos)."""
    from grokbot.providers.comfyui.workflows.resolver import flow_menu_group

    groups: dict[str, list[str]] = {group: [] for group in FLOW_GROUP_LABELS}
    for flow_id in menu_flows():
        groups.setdefault(flow_menu_group(flow_id), []).append(flow_id)
    return {group: tuple(ids) for group, ids in groups.items() if ids}


def _supports_expander(flow_id: str) -> bool:
    from grokbot.providers.comfyui.workflows.resolver import supports_prompt_expander

    return supports_prompt_expander(flow_id)


async def _refresh_profile(ctx: MenuContext) -> None:
    """Refrescar el perfil de GPU (decide qué flujos existen). Best-effort."""
    provider = getattr(ctx.deps, "comfyui", None)
    if provider is not None:
        await provider.refresh_profile(force=True)


def _seed_label(cc) -> str:
    return comfyui_seed_label(cc.seed_mode, cc.seed)


# --------------------------------------------------------------------------- #
# Resumen
# --------------------------------------------------------------------------- #
def comfyui_screen_text(cfg, *, updated: bool = False) -> str:
    from grokbot.providers.comfyui.workflows.resolver import active_profile

    cc = cfg.comfyui
    lines = ["Configuración actualizada ✅" if updated else "ComfyUI (GPU propia)."]
    perfil = active_profile()
    if perfil is not None:
        lines.append(f"<b>Tarjeta:</b> {_esc(perfil.label)}")
    lines.append(f"<b>Flujo:</b> {_esc(flow_label(cc.model))}")
    lines.append(f"<b>Semilla (imágenes):</b> {_seed_label(cc)}")
    extra = len(cc.loras_for(cc.model))
    if extra:
        lines.append(f"<b>LoRAs extra:</b> {extra}")
    if _supports_expander(cc.model):
        lines.append(
            f"<b>Expansor de prompt:</b> {'activado' if cc.prompt_expander else 'desactivado'}"
        )
    lines.append("")
    lines.append(
        "🧩 Flujo cambia el modelo de trabajo, 🎨 LoRAs apila LoRAs extra sin "
        "modificar el flujo y ⚙️ Ajustes reúne semilla y expansor."
    )
    return "\n".join(lines)


@CONFIG_MENU.screen("comfyui", parent="home", title="ComfyUI")
async def comfyui_screen(ctx: MenuContext) -> View:
    await _refresh_profile(ctx)
    cfg = ctx.cfg
    cc = cfg.comfyui
    kb = ctx.keyboard()
    kb.submenu(f"🧩 Flujo: {flow_label(cc.model)}", to="comfy_flow")
    extra = len(cc.loras_for(cc.model))
    kb.row(
        kb.nav_btn(f"🎨 LoRAs ({extra})" if extra else "🎨 LoRAs", "lora"),
        kb.nav_btn("⚙️ Ajustes", "comfy_settings"),
    )
    return View(comfyui_screen_text(cfg, updated=ctx.flag("updated")), kb)


# --------------------------------------------------------------------------- #
# Flujo (pestañas)
# --------------------------------------------------------------------------- #
@CONFIG_MENU.screen("comfy_flow", parent="comfyui", title="Flujo")
async def comfy_flow_screen(ctx: MenuContext) -> View:
    from grokbot.providers.comfyui.workflows.resolver import flow_menu_group

    await _refresh_profile(ctx)
    current = ctx.cfg.comfyui.model
    groups = flows_by_group()
    kb = ctx.keyboard()
    if not groups:
        return View("No hay flujos disponibles en esta GPU.", kb)
    tab = kb.tabs(
        "group",
        {group: FLOW_GROUP_LABELS[group] for group in groups},
        default=flow_menu_group(current),
    )
    kb.choice("pick", groups[tab], selected=current, label=flow_label)
    text = (
        f"Actual: <b>{_esc(flow_label(current))}</b>\n\n"
        f"{FLOW_GROUP_HINTS.get(tab, '')}\n"
        "Cada flujo trae su modelo y LoRA configurados en la GPU."
    )
    return View(text, kb)


@CONFIG_MENU.action("comfy_flow", "pick", arg=OneOf(lambda ctx: menu_flows()))
async def pick_flow(ctx: MenuContext, flow_id: str) -> Outcome:
    if flow_id == ctx.cfg.comfyui.model:
        return Outcome.noop("Ya está activo ese flujo.")
    result = ctx.deps.update_config.set_comfyui(ctx.uid, model=flow_id)
    if not result.ok:
        return Outcome.invalid("Flujo no disponible.")
    ctx.deps.update_config.set_model(ctx.uid, "comfyui")
    return Outcome.back(f"ComfyUI flujo: {flow_label(flow_id)}", updated=True)


# --------------------------------------------------------------------------- #
# Ajustes (semilla + expansor)
# --------------------------------------------------------------------------- #
@CONFIG_MENU.screen("comfy_settings", parent="comfyui", title="Ajustes")
async def comfy_settings_screen(ctx: MenuContext) -> View:
    cc = ctx.cfg.comfyui
    has_pe = _supports_expander(cc.model)
    kb = ctx.keyboard()
    kb.submenu(f"🎲 Semilla: {_seed_label(cc)}", to="comfy_seed")
    kb.toggle("expander", "🧠 Expansor de prompt", cc.prompt_expander, visible=has_pe)
    lines = []
    if ctx.flag("updated"):
        lines.append("Configuración actualizada ✅\n")
    lines.append(f"<b>Semilla (imágenes):</b> {_seed_label(cc)}")
    if has_pe:
        lines.append(
            f"<b>Expansor de prompt:</b> {'activado' if cc.prompt_expander else 'desactivado'}"
        )
        lines.append(
            "\nEl expansor reescribe tu prompt con un modelo 9B (más lento y más "
            "fiel); desactívalo para enviar tu texto tal cual."
        )
    return View("\n".join(lines), kb)


@CONFIG_MENU.action("comfy_settings", "expander")
async def toggle_expander(ctx: MenuContext) -> Outcome:
    new_value = not ctx.cfg.comfyui.prompt_expander
    result = ctx.deps.update_config.set_comfyui_prompt_expander(ctx.uid, new_value)
    if not result.ok:
        return Outcome.invalid("No se pudo cambiar el expansor.")
    return Outcome.refresh(
        "Expansor de prompt activado."
        if new_value
        else "Expansor desactivado: se usará tu prompt tal cual.",
        updated=result.changed,
    )


# --------------------------------------------------------------------------- #
# Semilla
# --------------------------------------------------------------------------- #
_SEED_SAVED = "Semilla guardada para las próximas imágenes y lotes."


@CONFIG_MENU.screen("comfy_seed", parent="comfy_settings", title="Semilla")
async def comfy_seed_screen(ctx: MenuContext) -> View:
    cc = ctx.cfg.comfyui
    kb = ctx.keyboard()
    kb.choice(
        "mode",
        VALID_COMFYUI_SEED_MODES,
        selected=cc.seed_mode,
        label=lambda mode: comfyui_seed_label(mode, cc.seed).capitalize(),
    )
    kb.submenu("✏️ Fijar un número", to="comfy_seed_input")
    text = (
        f"Actual: <b>{_seed_label(cc)}</b>\n\n"
        "• <b>Aleatoria</b>: una semilla nueva por imagen.\n"
        "• <b>Lote</b>: la misma semilla en todo un lote.\n"
        "• <b>Fija</b>: siempre la misma (reproducible).\n\n"
        "También puedes usar /semilla 123456."
    )
    return View(text, kb)


@CONFIG_MENU.action("comfy_seed", "mode", arg=OneOf(VALID_COMFYUI_SEED_MODES))
async def pick_seed_mode(ctx: MenuContext, mode: str) -> Outcome:
    result = ctx.deps.update_config.set_comfyui_seed(ctx.uid, mode)
    if not result.ok:
        return Outcome.invalid()
    if not result.changed:
        return Outcome.noop("Ya está activa esa semilla.")
    return Outcome.back(_SEED_SAVED, updated=True)


@CONFIG_MENU.screen("comfy_seed_input", parent="comfy_seed", title="Número fijo")
async def comfy_seed_input_screen(ctx: MenuContext) -> View:
    return View(
        "Envía el número de semilla (entero). Escribe /cancelar para volver."
    )


@CONFIG_MENU.on_text("comfy_seed_input")
async def on_seed_number(ctx: MenuContext, text: str) -> Outcome:
    seed = parse_fixed_seed(text)
    if seed is None:
        return Outcome.invalid(SEED_USAGE)
    ctx.deps.update_config.set_comfyui_seed(ctx.uid, "fixed", seed)
    return Outcome.back(f"Semilla fija guardada: {seed}.", to="comfy_settings", updated=True)


__all__ = [
    "FLOW_GROUP_LABELS",
    "comfyui_screen_text",
    "flow_label",
    "flows_by_group",
    "menu_flows",
]
