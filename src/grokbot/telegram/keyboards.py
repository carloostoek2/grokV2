"""Builders puros de teclados inline (item 5).

Devuelven :class:`InlineKeyboardMarkup` con los callback_data de grok
(bot.py 429-452/685-713, config_flow.py 66-219/241-303, variables_flow.py
190-251/680-727). No tienen estado ni I/O: reciben la config actual como
argumento y producen el markup. Los handlers eligen qué builder llamar según la
pantalla; los tests fijan los callback_data exactos.
"""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from grokbot.domain.catalog import (
    GROK_IMAGINE_VARIANTS,
    MODELS,
    NANO_BANANA_VARIANTS,
    resolve_grok_config,
    resolve_nano_banana_config,
)
from grokbot.domain.user_config import (
    COMFYUI_FLOW_LABELS,
    COMFYUI_MENU_HIDDEN_FLOWS,
    PIPE_DETAIL,
    PIPE_EDIT,
    PIPE_RETAKE,
    VALID_COMFYUI_MODELS,
    VALID_COMFYUI_SEED_MODES,
    comfy_chain_stages,
    VALID_VIDEO_ASPECT_RATIOS,
    VALID_VIDEO_DURATIONS,
    VALID_VIDEO_MODES,
    VALID_VIDEO_RESOLUTIONS,
    ComfyUIConfig,
    UserConfig,
    VideoConfig,
    kie_video_aspect_ratios,
)
from grokbot.telegram.formatters import (
    VIDEO_MODEL_LABELS,
    VIDEO_MODE_LABELS,
    comfyui_seed_label,
    prov_label,
)
from grokbot.telegram.lora_ids import lora_short_id

# Cuántos LoRAs por página en el catálogo (el catálogo real suele ser corto,
# pero la lista de Telegram no debe volverse un muro en el móvil).
COMFYUI_LORA_PAGE_SIZE = 8

# ---------------------------------------------------------------------------
# Generación (confirm / cancel / regen / refine) — bot.py 429-452 / 685-713
# ---------------------------------------------------------------------------

def confirmation_keyboard() -> InlineKeyboardMarkup:
    """Keyboard de confirmación de prompt (confirm:yes/no)."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Confirmar", callback_data="confirm:yes"),
         InlineKeyboardButton(text="Cancelar", callback_data="confirm:no")],
    ])


def faceswap_confirmation_keyboard() -> InlineKeyboardMarkup:
    """Confirmación de face swap (dedicada; no colisiona con confirm:yes/no)."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Confirmar", callback_data="faceswap:confirm:yes"),
         InlineKeyboardButton(text="Cancelar", callback_data="faceswap:confirm:no")],
    ])


def cancel_job_keyboard(job_id: str | None = None) -> InlineKeyboardMarkup:
    """Keyboard de cancelación con ``cancel_job:<job_id>`` (o ``cancel_job``)."""
    data = f"cancel_job:{job_id}" if job_id else "cancel_job"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Cancelar", callback_data=data)],
        ]
    )


def image_regenerate_keyboard(*, show_cancel: bool = False) -> InlineKeyboardMarkup:
    """Keyboard bajo imágenes generadas (Regenerar [+ Cancelar])."""
    row = [InlineKeyboardButton(text="Regenerar", callback_data="regen")]
    if show_cancel:
        row.append(InlineKeyboardButton(text="Cancelar", callback_data="cancel_job"))
    return InlineKeyboardMarkup(inline_keyboard=[row])


_PIPE_LABELS = {
    PIPE_EDIT: "Editar",
    PIPE_DETAIL: "Detalle cara",
    PIPE_RETAKE: "Otra toma",
}


def embed_flow_flags(flow_id: str) -> tuple[bool, bool, str] | None:
    """``(supports_source, requires_source, media_type)`` from the embed template.

    None when the id does not resolve. Callers treat that as "not a confirmed
    T2I" so Otra toma stays hidden.
    """
    from grokbot.providers.comfyui.workflows.resolver import get_flow

    flow = get_flow(flow_id)
    if flow is None:
        return None
    return (flow.supports_source, flow.requires_source, flow.media_type.value)


def flow_id_from_item(item: object) -> str | None:
    """Comfy flow id on an ItemResult, or None for other providers."""
    req = getattr(item, "request", None)
    if req is None or getattr(req, "provider", None) != "comfyui":
        return None
    params = getattr(req, "params", None) or {}
    model = params.get("model") or getattr(req, "model_id", None)
    if not model:
        return None
    return str(model)


def comfy_result_keyboard(flow_id: str | None) -> InlineKeyboardMarkup:
    """Regenerar plus chain buttons that the source flow actually supports.

    Non-Comfy and unknown ids get Regenerar only. Chain callbacks are
    ``pipe:edit|detail|retake`` and never appear for Grok/xAI results.
    """
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="Regenerar", callback_data="regen")],
    ]
    if flow_id and flow_id in VALID_COMFYUI_MODELS:
        flags = embed_flow_flags(flow_id)
        if flags is None:
            supports, requires, media = True, True, "image"
        else:
            supports, requires, media = flags
        from grokbot.providers.comfyui.workflows.resolver import active_flow_ids

        allowed = active_flow_ids()
        buttons = [
            InlineKeyboardButton(text=_PIPE_LABELS[stage], callback_data=f"pipe:{stage}")
            for stage, dest in comfy_chain_stages(
                flow_id,
                supports_source=supports,
                requires_source=requires,
                media_type=media,
            )
            if allowed is None or dest in allowed
        ]
        if buttons:
            rows.append(buttons)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def refine_confirm_keyboard(token: str) -> InlineKeyboardMarkup:
    """Keyboard de confirmación de refine (refine:<token>:yes|no)."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✨ Refinar", callback_data=f"refine:{token}:yes"),
                InlineKeyboardButton(text="⏭ Continuar", callback_data=f"refine:{token}:no"),
            ],
        ]
    )


def refining_keyboard() -> InlineKeyboardMarkup:
    """Placeholder mientras refina (el choice no se puede re-tap)."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Refinando…", callback_data="refine_noop")],
        ]
    )


# ---------------------------------------------------------------------------
# /config — config_flow.py 66-219 / 241-303
# ---------------------------------------------------------------------------

def config_model_keyboard(cfg: UserConfig) -> InlineKeyboardMarkup:
    """Pantalla de modelo con marca de selección."""
    buttons = []
    for key, m in MODELS.items():
        if key == "grok":
            res = resolve_grok_config(cfg.grok_imagine_provider, cfg.grok_imagine_variant)
            suffix = f"{prov_label(res['provider'])} • {GROK_IMAGINE_VARIANTS[res['variant']]['label']}"
            label = f"{'✅ ' if cfg.model == key else ''}Grok Imagine ({suffix})"
        elif key == "nano_banana":
            res = resolve_nano_banana_config(cfg.nano_banana_provider, cfg.nano_banana_variant)
            suffix = (
                f"{prov_label(res['provider'])} • "
                f"{NANO_BANANA_VARIANTS[res['variant']]['label']}"
            )
            label = f"{'✅ ' if cfg.model == key else ''}Nano Banana ({suffix})"
        else:
            label = f"{'✅ ' if cfg.model == key else ''}{m['name']}"
        buttons.append([InlineKeyboardButton(text=label, callback_data=f"cfg:model:{key}")])
    buttons.append([InlineKeyboardButton(text="Cerrar", callback_data="cfg:close")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def config_provider_keyboard(
    cfg: UserConfig, *, model_key: str = "grok"
) -> InlineKeyboardMarkup:
    """Pantalla de proveedor (Grok: kie/xai/replicate; Nano Banana: kie/replicate)."""
    if model_key == "nano_banana":
        res = resolve_nano_banana_config(cfg.nano_banana_provider, cfg.nano_banana_variant)
        providers = ("kie", "replicate")
    else:
        res = resolve_grok_config(cfg.grok_imagine_provider, cfg.grok_imagine_variant)
        providers = ("kie", "xai", "replicate")
    current = res["provider"]
    buttons = []
    for prov in providers:
        prefix = "✅ " if prov == current else ""
        buttons.append([
            InlineKeyboardButton(
                text=f"{prefix}{prov_label(prov)}",
                callback_data=f"cfg:provider:{prov}",
            )
        ])
    buttons.append([InlineKeyboardButton(text="← Modelo", callback_data="cfg:back:model")])
    buttons.append([InlineKeyboardButton(text="Cerrar", callback_data="cfg:close")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def config_variant_keyboard(
    cfg: UserConfig, *, model_key: str = "grok"
) -> InlineKeyboardMarkup:
    """Pantalla de variante (Grok Imagine calidad / Nano Banana familia)."""
    if model_key == "nano_banana":
        res = resolve_nano_banana_config(cfg.nano_banana_provider, cfg.nano_banana_variant)
        variants = NANO_BANANA_VARIANTS
    else:
        res = resolve_grok_config(cfg.grok_imagine_provider, cfg.grok_imagine_variant)
        variants = GROK_IMAGINE_VARIANTS
    buttons = []
    for var, spec in variants.items():
        prefix = "✅ " if var == res["variant"] else ""
        buttons.append([
            InlineKeyboardButton(
                text=f"{prefix}{spec['label']}",
                callback_data=f"cfg:variant:{var}",
            )
        ])
    buttons.append([InlineKeyboardButton(text="← Proveedor", callback_data="cfg:back:provider")])
    buttons.append([InlineKeyboardButton(text="Cerrar", callback_data="cfg:close")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def config_comfyui_keyboard(cfg: ComfyUIConfig) -> InlineKeyboardMarkup:
    """Pantalla ComfyUI: un botón por **flujo** (por nombre).

    Cada flujo trae su modelo/LoRA horneados en el workflow; el botón 🎨 LoRAs
    abre el stack **extra** del usuario (no sustituye los horneados). No hay
    selectores legacy de modelo/LoRA/refine. Flujos en
    ``COMFYUI_MENU_HIDDEN_FLOWS`` no se muestran, pero siguen siendo ids válidos.
    """
    rows = [
        [
            InlineKeyboardButton(
                text=("✅ " if cfg.seed_mode == mode else "")
                + f"Semilla {comfyui_seed_label(mode, cfg.seed)}",
                callback_data=f"cfg:comfyui:seed:{mode}",
            )
        ]
        for mode in VALID_COMFYUI_SEED_MODES
    ]
    from grokbot.providers.comfyui.workflows.resolver import (
        active_flow_ids,
        supports_prompt_expander,
    )

    allowed = active_flow_ids()
    for flow_id, flow_name in COMFYUI_FLOW_LABELS.items():
        if flow_id in COMFYUI_MENU_HIDDEN_FLOWS:
            continue
        if allowed is not None and flow_id not in allowed:
            continue
        mark = "✅ " if flow_id == cfg.model else "• "
        rows.append([
            InlineKeyboardButton(
                text=f"{mark}{flow_name}",
                callback_data=f"cfg:comfyui:flow:{flow_id}",
            )
        ])
    if supports_prompt_expander(cfg.model):
        estado = "activado" if cfg.prompt_expander else "desactivado"
        rows.append([
            InlineKeyboardButton(
                text=f"🧠 Expansor de prompt: {estado}",
                callback_data="cfg:comfyui:expander",
            )
        ])
    extra_loras = len(cfg.loras_for(cfg.model))
    rows.append([
        InlineKeyboardButton(
            text=f"🎨 LoRAs ({extra_loras})" if extra_loras else "🎨 LoRAs",
            callback_data="cfg:lora:open",
        )
    ])
    rows.append([InlineKeyboardButton(text="← Modelo", callback_data="cfg:back:model")])
    rows.append([InlineKeyboardButton(text="Cerrar", callback_data="cfg:close")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _lora_label(name: str, limit: int = 26) -> str:
    """Etiqueta corta de botón (los nombres completos no caben en móvil)."""
    return name if len(name) <= limit else name[: limit - 1] + "…"


def config_comfyui_lora_keyboard(cfg: ComfyUIConfig) -> InlineKeyboardMarkup:
    """Pantalla del stack extra del flujo activo.

    Cada fila ajusta/elimina UN LoRA; el botón del nombre muestra el archivo
    completo (los botones no tienen tooltip). Los LoRAs horneados del flujo no
    aparecen aquí: nunca se tocan.
    """
    entries = cfg.loras_for(cfg.model)
    rows = []
    for index, entry in enumerate(entries):
        rows.append([
            InlineKeyboardButton(text="−", callback_data=f"cfg:lora:d:{index}"),
            InlineKeyboardButton(
                text=_lora_label(entry.name, 22),
                callback_data=f"cfg:lora:s:{index}",
            ),
            InlineKeyboardButton(text="+", callback_data=f"cfg:lora:u:{index}"),
            InlineKeyboardButton(text="🗑", callback_data=f"cfg:lora:x:{index}"),
        ])
    rows.append([
        InlineKeyboardButton(text="➕ Agregar", callback_data="cfg:lora:add"),
        InlineKeyboardButton(text="🔎 Buscar", callback_data="cfg:lora:search"),
    ])
    if entries:
        rows.append([
            InlineKeyboardButton(text="↩ Vaciar stack", callback_data="cfg:lora:clear")
        ])
    rows.append([InlineKeyboardButton(text="← Flujos", callback_data="cfg:lora:back")])
    rows.append([InlineKeyboardButton(text="Cerrar", callback_data="cfg:close")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def config_comfyui_lora_search_keyboard() -> InlineKeyboardMarkup:
    """Prompt de búsqueda de LoRA: solo cancelar/vuelve a la pantalla ComfyUI."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="← Cancelar", callback_data="cfg:lora:back")],
    ])


def config_comfyui_lora_catalog_keyboard(
    names,
    *,
    page: int = 0,
    selected=(),
) -> InlineKeyboardMarkup:
    """Catálogo paginado de LoRAs del box (``cfg:lora:a:<short_id>``).

    ``selected`` marca con ✅ los que ya están en el stack; siguen siendo
    tocables para que el handler responda "ya está" en vez de ocultarlos.
    """
    items = tuple(names)
    total_pages = max(1, (len(items) + COMFYUI_LORA_PAGE_SIZE - 1) // COMFYUI_LORA_PAGE_SIZE)
    page = min(max(0, int(page)), total_pages - 1)
    start = page * COMFYUI_LORA_PAGE_SIZE
    chosen = set(selected)
    rows = []
    for name in items[start : start + COMFYUI_LORA_PAGE_SIZE]:
        prefix = "✅ " if name in chosen else ""
        rows.append([
            InlineKeyboardButton(
                text=f"{prefix}{_lora_label(name, 34)}",
                callback_data=f"cfg:lora:a:{lora_short_id(name)}",
            )
        ])
    if total_pages > 1:
        nav = []
        if page > 0:
            nav.append(
                InlineKeyboardButton(text="«", callback_data=f"cfg:lora:p:{page - 1}")
            )
        nav.append(
            InlineKeyboardButton(
                text=f"{page + 1}/{total_pages}", callback_data="cfg:lora:n"
            )
        )
        if page < total_pages - 1:
            nav.append(
                InlineKeyboardButton(text="»", callback_data=f"cfg:lora:p:{page + 1}")
            )
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="🔎 Buscar", callback_data="cfg:lora:search")])
    rows.append([InlineKeyboardButton(text="← LoRAs", callback_data="cfg:lora:open")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def config_video_keyboard(cfg: VideoConfig, *, is_kie: bool) -> InlineKeyboardMarkup:
    """Pantalla de video: modelo, duración, aspect, resolución (+ modo si Kie)."""
    def _btn(label: str, data: str, *, selected: bool) -> InlineKeyboardButton:
        prefix = "✅ " if selected else ""
        return InlineKeyboardButton(text=f"{prefix}{label}", callback_data=data)

    aspects = list(
        kie_video_aspect_ratios(cfg.model) if is_kie else VALID_VIDEO_ASPECT_RATIOS
    )
    aspect_rows = [aspects[i : i + 4] for i in range(0, len(aspects), 4)]

    buttons = [
        [
            _btn(VIDEO_MODEL_LABELS.get("grok-imagine-video", "Base"), "cfg:video:model:grok-imagine-video", selected=cfg.model == "grok-imagine-video"),
            _btn(VIDEO_MODEL_LABELS.get("grok-imagine-video-1.5", "1.5"), "cfg:video:model:grok-imagine-video-1.5", selected=cfg.model == "grok-imagine-video-1.5"),
        ],
        [_btn(f"{v}s", f"cfg:video:duration:{v}", selected=cfg.duration == v) for v in VALID_VIDEO_DURATIONS],
    ]
    for row in aspect_rows:
        buttons.append([_btn(v, f"cfg:video:aspect:{v}", selected=cfg.aspect_ratio == v) for v in row])
    buttons.append([
        _btn("480p", "cfg:video:resolution:480p", selected=cfg.resolution == "480p"),
        _btn("720p", "cfg:video:resolution:720p", selected=cfg.resolution == "720p"),
    ])
    if is_kie:
        buttons.append([
            _btn(VIDEO_MODE_LABELS.get(v, v), f"cfg:video:mode:{v}", selected=cfg.mode == v)
            for v in VALID_VIDEO_MODES
        ])
    buttons.append([InlineKeyboardButton(text="← Proveedor", callback_data="cfg:back:provider")])
    buttons.append([InlineKeyboardButton(text="Cerrar", callback_data="cfg:close")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def simple_close_keyboard() -> InlineKeyboardMarkup:
    """Teclado de cierre para modelos simples (config_flow.py:380-386)."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="← Modelo", callback_data="cfg:back:model")],
            [InlineKeyboardButton(text="Cerrar", callback_data="cfg:close")],
        ]
    )


# ---------------------------------------------------------------------------
# /listas — variables_flow.py 190-251 / 680-727
# ---------------------------------------------------------------------------

def variables_menu_keyboard(lists: dict[str, list[str]], labels: dict[str, str]) -> InlineKeyboardMarkup:
    """Menú principal del panel: una fila por lista con su count + template/paquetes."""
    buttons = []
    for name, items in lists.items():
        label = labels.get(name, name)
        buttons.append([
            InlineKeyboardButton(
                text=f"{label} ({len(items)})",
                callback_data=f"var:open:{name}",
            )
        ])
    buttons.append([
        InlineKeyboardButton(text="👪 Familias", callback_data="var:fam:list"),
    ])
    buttons.append([
        InlineKeyboardButton(text="✏️ Plantilla", callback_data="var:tmpl"),
        InlineKeyboardButton(text="📦 Paquetes", callback_data="var:packs"),
    ])
    buttons.append([InlineKeyboardButton(text="❌ Cerrar", callback_data="var:close")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def variables_list_keyboard(name: str) -> InlineKeyboardMarkup:
    """Pantalla de una lista: añadir/editar/eliminar/menú/cerrar."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="➕ Añadir", callback_data=f"var:add:{name}"),
            InlineKeyboardButton(text="✏️ Editar", callback_data=f"var:edit:{name}"),
        ],
        [
            InlineKeyboardButton(text="🗑 Eliminar", callback_data=f"var:del:{name}"),
            InlineKeyboardButton(text="← Menú", callback_data="var:back"),
        ],
        [InlineKeyboardButton(text="❌ Cerrar", callback_data="var:close")],
    ])


def _truncate(text: str, limit: int) -> str:
    """Trunca a ``limit`` reemplazando saltos por espacios (variables_flow 159-163)."""
    text = text.replace("\n", " ")
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def variables_picker_keyboard(name: str, items: list[str], action: str) -> InlineKeyboardMarkup:
    """Picker de ítems para editar/eliminar (hasta PICKER_MAX_ITEMS)."""
    rows = []
    for i, item in enumerate(items[:90]):
        rows.append([
            InlineKeyboardButton(
                text=f"{i + 1}. {_truncate(item, 40)}",
                callback_data=f"var:item:{action}:{name}:{i}",
            )
        ])
    rows.append([InlineKeyboardButton(text="← Volver", callback_data=f"var:open:{name}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def variables_cancel_keyboard() -> InlineKeyboardMarkup:
    """Cancelar una entrada de texto del panel (var:cancel)."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="← Cancelar", callback_data="var:cancel")]
    ])


def packages_keyboard(packages: list[str]) -> InlineKeyboardMarkup:
    """Pantalla de paquetes: ver/crear + volver al menú."""
    buttons = []
    for slug in packages:
        buttons.append([
            InlineKeyboardButton(text=f"📦 {slug}", callback_data=f"var:pack:view:{slug}")
        ])
    buttons.append([InlineKeyboardButton(text="➕ Crear paquete", callback_data="var:pack:new")])
    buttons.append([InlineKeyboardButton(text="← Menú", callback_data="var:pack:back")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def families_keyboard(families: dict[str, str]) -> InlineKeyboardMarkup:
    """Pantalla de familias: una fila por familia (id → label) + crear/volver."""
    buttons = [
        [InlineKeyboardButton(text=f"👪 {label}", callback_data=f"var:fam:view:{family_id}")]
        for family_id, label in families.items()
    ]
    buttons.append([InlineKeyboardButton(text="➕ Nueva familia", callback_data="var:fam:new")])
    buttons.append([InlineKeyboardButton(text="← Menú", callback_data="var:back")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def family_view_keyboard(family_id: str, active_id: str | None) -> InlineKeyboardMarkup:
    """Pantalla de una familia: activar/desactivar, reemplazar, eliminar, volver."""
    rows = []
    if active_id == family_id:
        rows.append([InlineKeyboardButton(text="✖ Desactivar", callback_data="var:fam:off")])
    else:
        rows.append([
            InlineKeyboardButton(text="✔ Activar", callback_data=f"var:fam:on:{family_id}")
        ])
    rows.append([
        InlineKeyboardButton(text="✏️ Reemplazar JSON", callback_data=f"var:fam:edit:{family_id}"),
        InlineKeyboardButton(text="🗑 Eliminar", callback_data=f"var:fam:del:{family_id}"),
    ])
    rows.append([
        InlineKeyboardButton(text="← Familias", callback_data="var:fam:list"),
        InlineKeyboardButton(text="← Menú", callback_data="var:back"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def package_view_keyboard(
    slug: str,
    active_slug: str | None,
    lists: dict[str, list[str]] | None = None,
) -> InlineKeyboardMarkup:
    """Pantalla de un paquete: ver ítems por campo, exportar, activar, eliminar.

    Los botones de campo usan el índice de inserción (``var:pack:list:<slug>:N``)
    para evitar nombres de campo con caracteres que rompan el callback_data; el
    handler resuelve el índice contra el paquete persistido.
    """
    rows = []
    for index, (field, items) in enumerate((lists or {}).items()):
        label = _truncate(str(field), 40)
        rows.append([
            InlineKeyboardButton(
                text=f"👁 {label} ({len(items)})",
                callback_data=f"var:pack:list:{slug}:{index}",
            )
        ])
    rows.append([
        InlineKeyboardButton(text="⬇️ Exportar JSON", callback_data=f"var:pack:export:{slug}"),
    ])
    if active_slug != slug:
        rows.append([
            InlineKeyboardButton(text="✔ Activar", callback_data=f"var:pack:activate:{slug}"),
        ])
    rows.append([
        InlineKeyboardButton(text="🗑 Eliminar", callback_data=f"var:pack:del:{slug}"),
        InlineKeyboardButton(text="← Paquetes", callback_data="var:packs"),
    ])
    rows.append([InlineKeyboardButton(text="← Menú", callback_data="var:pack:back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def package_list_keyboard(slug: str) -> InlineKeyboardMarkup:
    """Ítems de un campo de un paquete: volver a la vista del paquete."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="← Paquete", callback_data=f"var:pack:view:{slug}")],
    ])
