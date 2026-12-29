"""Ready-made action buttons for non-panel messages.

Results, prompt confirmations and running jobs carry small keyboards that are
not navigable panels. These factories return :class:`Button` rows with the
exact callback data their handlers expect, so handlers just call them::

    from grokbot.telegram.menu import buttons as B

    markup = B.keyboard(B.prompt_confirm())
    markup = B.keyboard(B.regen(), B.chain(stages))
"""

from __future__ import annotations

from collections.abc import Iterable

from aiogram.types import InlineKeyboardMarkup

from grokbot.telegram.menu import labels as L
from grokbot.telegram.menu.callbacks import encode_action
from grokbot.telegram.menu.keyboard import Button, markup

Row = list[Button]


def button(text: str, ns: str, action: str | None = None, arg: object | None = None) -> Button:
    """Generic stateless action button (``ns[:action[:arg]]``)."""
    return Button(text, encode_action(ns, action, arg))


def confirm_row(
    ns: str,
    *,
    yes_action: str = "yes",
    no_action: str = "no",
    yes_label: str = L.CONFIRM,
    no_label: str = L.CANCEL,
    arg: object | None = None,
) -> Row:
    """``[Confirmar][Cancelar]`` row for namespace ``ns``."""
    if arg is None:
        return [button(yes_label, ns, yes_action), button(no_label, ns, no_action)]
    return [
        Button(yes_label, encode_action(ns, yes_action, arg)),
        Button(no_label, encode_action(ns, no_action, arg)),
    ]


def prompt_confirm() -> Row:
    """Prompt confirmation (``confirm:yes`` / ``confirm:no``)."""
    return confirm_row("confirm")


def faceswap_confirm() -> Row:
    """Face swap confirmation (``faceswap:confirm:yes|no``)."""
    return [
        button(L.CONFIRM, "faceswap", "confirm", "yes"),
        button(L.CANCEL, "faceswap", "confirm", "no"),
    ]


def cancel_job(job_id: str | None = None) -> Row:
    """``Cancelar`` for a running job (``cancel_job[:<id>]``)."""
    return [button(L.CANCEL, "cancel_job", job_id or None)]


def regen(*, show_cancel: bool = False) -> Row:
    """``Regenerar`` [+ ``Cancelar``] under a generated result."""
    row = [button(L.REGEN, "regen")]
    if show_cancel:
        row.append(button(L.CANCEL, "cancel_job"))
    return row


def chain(stages: Iterable[tuple[str, str]]) -> Row:
    """ComfyUI chain buttons from ``(stage, label)`` pairs (``pipe:<stage>``)."""
    return [button(label, "pipe", stage) for stage, label in stages]


def refine(token: str) -> Row:
    """Refine choice (``refine:<token>:yes|no``)."""
    return [
        button(L.REFINE, "refine", token, "yes"),
        button(L.REFINE_SKIP, "refine", token, "no"),
    ]


def refining() -> Row:
    """Inert placeholder while refining."""
    return [button(L.REFINING, "refine_noop")]


def keyboard(*rows: Iterable[Button] | Button | None) -> InlineKeyboardMarkup:
    """Assemble rows into a markup (empty rows and ``None`` are skipped)."""
    return markup(*[list(r) if not isinstance(r, Button) else r for r in rows if r])


__all__ = [
    "button",
    "cancel_job",
    "chain",
    "confirm_row",
    "faceswap_confirm",
    "keyboard",
    "prompt_confirm",
    "refine",
    "refining",
    "regen",
]
