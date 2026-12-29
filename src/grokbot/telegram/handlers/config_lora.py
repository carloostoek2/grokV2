"""`/config` → ComfyUI → 🎨 LoRAs: stack extra del flujo activo.

Apila LoRAs del usuario **encima** del flujo: los horneados en el template no se
tocan. El catálogo sale del box por el caso de uso (``ListComfyLorasUseCase``),
nunca por el provider directo; los nombres viajan en el ``callback_data`` como
short-id (``LoraCatalogStore``) para respetar los 64 bytes.

* ``lora`` — stack con −/+ (intensidad), nombre (alerta con el archivo completo)
  y 🗑 por fila; **➕ Agregar**, **🔎 Buscar** y **↩ Vaciar stack** (con
  confirmación).
* ``lora_catalog`` — catálogo paginado (✅ = ya en el stack).
* ``lora_search`` — pide un fragmento de nombre (entrada de texto).
* ``lora_results`` — coincidencias paginadas.
"""

from __future__ import annotations

import html

from grokbot.domain.user_config import COMFYUI_FLOW_LABELS, MAX_COMFYUI_LORAS_PER_FLOW
from grokbot.telegram.deps import BotDeps
from grokbot.telegram.handlers.config_menu import CONFIG_MENU
from grokbot.telegram.lora_ids import lora_short_id
from grokbot.telegram.menu import Int, KeyboardBuilder, MenuContext, Outcome, Str, View

COMFYUI_LORA_PAGE_SIZE = 8

_LORA_STALE_LIST = "Lista desactualizada. Abre 🎨 LoRAs de nuevo."
_LORA_NO_CATALOG = (
    "No se pudo leer el catálogo de LoRAs del box. Revisa la conexión e intenta de nuevo."
)
_LORA_FULL = (
    f"Este flujo ya tiene {MAX_COMFYUI_LORAS_PER_FLOW} LoRAs extra. "
    "Quita uno para agregar otro."
)
_LORA_ALREADY = "Ese LoRA ya está en el stack."
_LORA_ADDED = "LoRA agregado. Se aplicará a las próximas imágenes."
_LORA_REMOVED = "LoRA extra quitado."
_LORA_CLEARED = "Stack vaciado: el flujo queda como de fábrica."
_LORA_SEARCH_PROMPT = (
    "Envía un fragmento del nombre del LoRA. Escribe /cancelar para volver."
)
_LORA_LOAD_NOTE = (
    "Agregar o quitar un LoRA obliga a ComfyUI a recargar pesos: "
    "la siguiente imagen puede tardar más."
)
_QUERY_KEY = "lora_query"


def _esc(text: str) -> str:
    return html.escape(str(text), quote=False)


def _flow_name(cfg) -> str:
    return COMFYUI_FLOW_LABELS.get(cfg.comfyui.model, cfg.comfyui.model)


def _short_label(name: str, limit: int) -> str:
    """Etiqueta corta de botón (los nombres completos no caben en móvil)."""
    return name if len(name) <= limit else name[: limit - 1] + "…"


async def refresh_lora_catalog(deps: BotDeps) -> bool:
    """Consultar el box (cache del provider) y guardar el mapa short-id."""
    if deps.comfy_loras is None:
        return False
    result = await deps.comfy_loras.execute()
    if not result.ok:
        return False
    deps.lora_catalog.remember(result.names)
    return True


def _stack_names(cfg) -> set[str]:
    return {entry.name for entry in cfg.comfyui.loras_for(cfg.comfyui.model)}


# --------------------------------------------------------------------------- #
# Stack
# --------------------------------------------------------------------------- #
def lora_screen_text(cfg, *, updated: bool = False, note: str | None = None) -> str:
    cc = cfg.comfyui
    entries = cc.loras_for(cc.model)
    header = "LoRA agregado ✅\n" if updated else ""
    lines = [
        f"{header}LoRAs extra de <b>{_esc(_flow_name(cfg))}</b>.",
        f"<b>Stack:</b> {len(entries)}/{MAX_COMFYUI_LORAS_PER_FLOW}",
        "",
    ]
    if entries:
        for index, entry in enumerate(entries, 1):
            lines.append(f"{index}. <code>{_esc(entry.name)}</code> · {entry.strength:.1f}")
    else:
        lines.append("Sin LoRAs extra: el flujo usa solo los que trae de fábrica.")
    lines.extend(
        [
            "",
            "Se apilan al final de la cadena de modelo. Los LoRAs del flujo no se tocan.",
            "<i>Toca el nombre para ver el archivo completo; −/+ ajusta la "
            "intensidad (0.0–2.0); 🗑 quita solo ese LoRA extra.</i>",
            f"<i>{_LORA_LOAD_NOTE}</i>",
        ]
    )
    if note:
        lines.extend(["", f"<i>{note}</i>"])
    return "\n".join(lines)


@CONFIG_MENU.screen("lora", parent="comfyui", title="LoRAs")
async def lora_screen(ctx: MenuContext) -> View:
    catalog_ok = await refresh_lora_catalog(ctx.deps)
    cfg = ctx.cfg
    entries = cfg.comfyui.loras_for(cfg.comfyui.model)
    kb = ctx.keyboard()
    for index, entry in enumerate(entries):
        kb.row(
            kb.btn("−", "down", index),
            kb.btn(_short_label(entry.name, 22), "show", index),
            kb.btn("+", "up", index),
            kb.btn("🗑", "remove", index),
        )
    kb.row(kb.nav_btn("➕ Agregar", "lora_catalog"), kb.nav_btn("🔎 Buscar", "lora_search"))
    kb.button("↩ Vaciar stack", "clear", visible=bool(entries))
    text = lora_screen_text(
        cfg,
        updated=ctx.flag("updated"),
        note=None if catalog_ok else _LORA_NO_CATALOG,
    )
    return View(text, kb)


def _flow_id(ctx: MenuContext) -> str:
    return ctx.cfg.comfyui.model


def _shift(delta: float):
    async def handler(ctx: MenuContext, index: int) -> Outcome:
        flow_id = _flow_id(ctx)
        result = ctx.deps.update_config.shift_comfyui_lora_strength(ctx.uid, flow_id, index, delta)
        if not result.ok:
            return Outcome.invalid(_LORA_STALE_LIST)
        entries = ctx.cfg.comfyui.loras_for(flow_id)
        strength = entries[index].strength if 0 <= index < len(entries) else 0.0
        return Outcome.refresh(f"Intensidad: {strength:.1f}")

    return handler


CONFIG_MENU.action("lora", "down", arg=Int(min=0))(_shift(-0.1))
CONFIG_MENU.action("lora", "up", arg=Int(min=0))(_shift(0.1))


@CONFIG_MENU.action("lora", "remove", arg=Int(min=0))
async def remove_lora(ctx: MenuContext, index: int) -> Outcome:
    result = ctx.deps.update_config.remove_comfyui_lora(ctx.uid, _flow_id(ctx), index)
    if not result.ok:
        return Outcome.invalid(_LORA_STALE_LIST)
    return Outcome.refresh(_LORA_REMOVED)


@CONFIG_MENU.action("lora", "show", arg=Int(min=0))
async def show_lora(ctx: MenuContext, index: int) -> Outcome:
    entries = ctx.cfg.comfyui.loras_for(_flow_id(ctx))
    if 0 <= index < len(entries):
        # Alert with the full file name (buttons have no tooltip).
        return Outcome("noop", text=entries[index].name, alert=True)
    return Outcome.invalid(_LORA_STALE_LIST)


@CONFIG_MENU.action("lora", "clear")
async def clear_lora(ctx: MenuContext) -> Outcome:
    entries = ctx.cfg.comfyui.loras_for(_flow_id(ctx))
    if not entries:
        return Outcome.noop()
    return Outcome.confirm(
        f"¿Quitar los {len(entries)} LoRAs extra de <b>{_esc(_flow_name(ctx.cfg))}</b>? "
        "El flujo queda como de fábrica.",
        action="clear_do",
    )


@CONFIG_MENU.action("lora", "clear_do")
async def clear_lora_confirmed(ctx: MenuContext) -> Outcome:
    ctx.deps.update_config.clear_comfyui_loras(ctx.uid, _flow_id(ctx))
    return Outcome.refresh(_LORA_CLEARED)


# --------------------------------------------------------------------------- #
# Catálogo, búsqueda y resultados
# --------------------------------------------------------------------------- #
def _catalog_buttons(ctx: MenuContext, kb: KeyboardBuilder, names) -> None:
    chosen = _stack_names(ctx.cfg)
    kb.paginate(
        "names",
        names,
        page_size=COMFYUI_LORA_PAGE_SIZE,
        render=lambda name, _i: kb.btn(
            f"{'✅ ' if name in chosen else ''}{_short_label(name, 34)}",
            "add",
            lora_short_id(name),
        ),
    )


def _page_range(ctx: MenuContext, total: int) -> tuple[int, int]:
    page = int(ctx.view.get("page.names", 0) or 0)
    start = page * COMFYUI_LORA_PAGE_SIZE + 1
    return start, min(start + COMFYUI_LORA_PAGE_SIZE - 1, total)


@CONFIG_MENU.screen("lora_catalog", parent="lora", title="Catálogo")
async def lora_catalog_screen(ctx: MenuContext) -> View:
    kb = ctx.keyboard()
    if not await refresh_lora_catalog(ctx.deps):
        return View(_LORA_NO_CATALOG, kb)
    names = ctx.deps.lora_catalog.names
    if not names:
        return View(
            "No hay LoRAs en <code>models/loras</code> del box.\n\n"
            "Descarga el archivo y colócalo en esa carpeta; luego reabre esta pantalla.",
            kb,
        )
    _catalog_buttons(ctx, kb, names)
    kb.submenu("🔎 Buscar", to="lora_search")
    start, end = _page_range(ctx, len(names))
    text = (
        f"LoRAs disponibles para <b>{_esc(_flow_name(ctx.cfg))}</b>.\n\n"
        f"Mostrando {start}–{end} de {len(names)}.\n"
        "✅ = ya está en el stack.\n\n"
        "<i>Solo se agrega: los LoRAs horneados del flujo no se modifican.</i>"
    )
    return View(text, kb)


@CONFIG_MENU.screen("lora_search", parent="lora", title="Buscar")
async def lora_search_screen(ctx: MenuContext) -> View:
    return View(_LORA_SEARCH_PROMPT)


@CONFIG_MENU.on_text("lora_search")
async def on_lora_search(ctx: MenuContext, text: str) -> Outcome:
    query = text.strip()
    if not query:
        return Outcome.invalid(_LORA_SEARCH_PROMPT)
    ctx.data[_QUERY_KEY] = query
    # Resultados nuevos empiezan en la primera página.
    ctx.session.view_for("lora_results").pop("page.names", None)
    return Outcome.go("lora_results")


@CONFIG_MENU.screen("lora_results", parent="lora", title="Resultados")
async def lora_results_screen(ctx: MenuContext) -> View:
    query = str(ctx.data.get(_QUERY_KEY, ""))
    catalog_ok = await refresh_lora_catalog(ctx.deps)
    needle = query.casefold()
    names = tuple(n for n in ctx.deps.lora_catalog.names if needle in n.casefold())
    kb = ctx.keyboard()
    safe_query = _esc(query)
    if names:
        _catalog_buttons(ctx, kb, names)
        text = (
            f"Coincidencias con «{safe_query}» en <b>{_esc(_flow_name(ctx.cfg))}</b>: "
            f"{len(names)}.\n\n"
            "<i>Toca uno para agregarlo; los horneados del flujo no se tocan.</i>"
        )
    else:
        text = (
            f"Sin coincidencias con «{safe_query}».\n\n"
            "Prueba con otro fragmento o vuelve al catálogo."
        )
    kb.row(kb.nav_btn("🔎 Otra búsqueda", "lora_search"), kb.nav_btn("📚 Catálogo", "lora_catalog"))
    if not catalog_ok:
        text += "\n\n<i>No se pudo leer el catálogo del box.</i>"
    return View(text, kb)


async def add_lora(ctx: MenuContext, short_id: str) -> Outcome:
    name = ctx.deps.lora_catalog.resolve(short_id)
    if name is None and await refresh_lora_catalog(ctx.deps):
        name = ctx.deps.lora_catalog.resolve(short_id)
    if name is None:
        return Outcome.invalid(_LORA_STALE_LIST)
    result = ctx.deps.update_config.add_comfyui_lora(ctx.uid, _flow_id(ctx), name)
    if not result.ok:
        return Outcome.invalid(_LORA_FULL)
    if not result.changed:
        return Outcome.noop(_LORA_ALREADY)
    return Outcome.back(_LORA_ADDED, to="lora", updated=True)


CONFIG_MENU.action("lora_catalog", "add", arg=Str(max_len=16))(add_lora)
CONFIG_MENU.action("lora_results", "add", arg=Str(max_len=16))(add_lora)


__all__ = [
    "COMFYUI_LORA_PAGE_SIZE",
    "add_lora",
    "lora_screen_text",
    "refresh_lora_catalog",
]
