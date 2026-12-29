"""Menu framework of the telegram layer (presentation only).

* :class:`Menu` — declarative tree of screens with one router per namespace:
  submenus, auto-returning pickers, tabs, collapsible sections, pagination,
  contextual visibility, breadcrumb, confirmations and text input.
* :mod:`buttons` + :class:`ActionRouter` — ready-made stateless buttons
  (confirm, cancel job, regenerate, chain, refine) and their router.
* :class:`MenuSessions` — ephemeral panel state stored in ``BotDeps``.

See ``docs/SPEC_REFACTOR.md`` (Menús) for the contract.
"""

from __future__ import annotations

from grokbot.telegram.menu import buttons, labels
from grokbot.telegram.menu.actions import ActionContext, ActionRouter
from grokbot.telegram.menu.callbacks import (
    CALLBACK_DATA_MAX_BYTES,
    CallbackDataError,
    ShortIds,
    decode,
    encode,
)
from grokbot.telegram.menu.core import (
    Int,
    Lookup,
    MenuContext,
    OneOf,
    Outcome,
    Str,
    View,
)
from grokbot.telegram.menu.guards import admin_only, is_admin, private_only, requires
from grokbot.telegram.menu.keyboard import Button, KeyboardBuilder, markup
from grokbot.telegram.menu.menu import Menu, MenuDefinitionError
from grokbot.telegram.menu.sessions import MenuSession, MenuSessions

__all__ = [
    "CALLBACK_DATA_MAX_BYTES",
    "ActionContext",
    "ActionRouter",
    "Button",
    "CallbackDataError",
    "Int",
    "KeyboardBuilder",
    "Lookup",
    "Menu",
    "MenuContext",
    "MenuDefinitionError",
    "MenuSession",
    "MenuSessions",
    "OneOf",
    "Outcome",
    "ShortIds",
    "Str",
    "View",
    "admin_only",
    "buttons",
    "decode",
    "encode",
    "is_admin",
    "labels",
    "markup",
    "private_only",
    "requires",
]
