"""Builders puros de teclados inline (item 5).

Devuelven :class:`InlineKeyboardMarkup` con los callback_data de grok
(bot.py 429-452/685-713, config_flow.py 66-219/241-303, variables_flow.py
190-251/680-727). No tienen estado ni I/O: reciben la config actual como
argumento y producen el markup. Los handlers eligen qué builder llamar según la
pantalla; los tests fijan los callback_data exactos.
"""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from grokbot.domain.user_config import (
    PIPE_DETAIL,
    PIPE_EDIT,
    PIPE_RETAKE,
    VALID_COMFYUI_MODELS,
    comfy_chain_stages,
)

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
