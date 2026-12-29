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
