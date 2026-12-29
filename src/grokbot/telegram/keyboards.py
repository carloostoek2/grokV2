"""Builders de teclados transaccionales sobre :mod:`grokbot.telegram.menu.buttons`.

Los paneles navegables (``/config`` y ``/listas``) viven en sus propios módulos
sobre :class:`~grokbot.telegram.menu.Menu`. Aquí solo quedan las fachadas para
mensajes de acción (confirmar prompt, face swap, cancelar job, regenerar,
cadena ComfyUI y refine), todas delegando en ``menu.buttons`` para mantener
una única fuente de labels y ``callback_data``.
"""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup

from grokbot.domain.user_config import (
    PIPE_DETAIL,
    PIPE_EDIT,
    PIPE_RETAKE,
    VALID_COMFYUI_MODELS,
    comfy_chain_stages,
)
from grokbot.telegram.menu import buttons as B


def confirmation_keyboard() -> InlineKeyboardMarkup:
    """Keyboard de confirmación de prompt (confirm:yes/no)."""
    return B.keyboard(B.prompt_confirm())


def faceswap_confirmation_keyboard() -> InlineKeyboardMarkup:
    """Confirmación de face swap (dedicada; no colisiona con confirm:yes/no)."""
    return B.keyboard(B.faceswap_confirm())


def cancel_job_keyboard(job_id: str | None = None) -> InlineKeyboardMarkup:
    """Keyboard de cancelación con ``cancel_job:<job_id>`` (o ``cancel_job``)."""
    return B.keyboard(B.cancel_job(job_id))


def image_regenerate_keyboard(*, show_cancel: bool = False) -> InlineKeyboardMarkup:
    """Keyboard bajo imágenes generadas (Regenerar [+ Cancelar])."""
    return B.keyboard(B.regen(show_cancel=show_cancel))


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
    chain_row = None
    if flow_id and flow_id in VALID_COMFYUI_MODELS:
        flags = embed_flow_flags(flow_id)
        if flags is None:
            supports, requires, media = True, True, "image"
        else:
            supports, requires, media = flags
        from grokbot.providers.comfyui.workflows.resolver import active_flow_ids

        allowed = active_flow_ids()
        stages = [
            (stage, _PIPE_LABELS[stage])
            for stage, dest in comfy_chain_stages(
                flow_id,
                supports_source=supports,
                requires_source=requires,
                media_type=media,
            )
            if allowed is None or dest in allowed
        ]
        if stages:
            chain_row = B.chain(stages)
    return B.keyboard(B.regen(), chain_row)


def refine_confirm_keyboard(token: str) -> InlineKeyboardMarkup:
    """Keyboard de confirmación de refine (refine:<token>:yes|no)."""
    return B.keyboard(B.refine(token))


def refining_keyboard() -> InlineKeyboardMarkup:
    """Placeholder mientras refina (el choice no se puede re-tap)."""
    return B.keyboard(B.refining())
