"""Value objects of the menu framework: View, Outcome, argument specs, context.

* :class:`View` — what a screen renders (body text + keyboard builder).
* :class:`Outcome` — what an action asks the router to do next (refresh, go
  to a screen, go back, confirm, close, answer with a toast/alert...).
* Argument specs (:class:`OneOf`, :class:`Int`, :class:`Str`, :class:`Lookup`)
  validate the raw callback argument before the action runs.
* :class:`MenuContext` — per-update context handed to screens and actions.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from grokbot.telegram.chat_ui import ChatUI
from grokbot.telegram.menu import labels as L
from grokbot.telegram.menu.keyboard import KeyboardBuilder
from grokbot.telegram.menu.sessions import MenuSession

if TYPE_CHECKING:  # pragma: no cover
    from aiogram.types import CallbackQuery

    from grokbot.domain.user_config import UserConfig
    from grokbot.telegram.deps import BotDeps
    from grokbot.telegram.menu.menu import Menu


@dataclass(frozen=True)
class View:
    """Rendered screen: HTML body plus the keyboard built by the screen."""

    text: str
    keyboard: KeyboardBuilder | None = None
    footer: bool = True
    breadcrumb: bool = True


@dataclass(frozen=True)
class Confirm:
    """Confirmation overlay: the yes button runs ``action`` on the same screen."""

    text: str
    action: str
    arg: str | None = None
    yes_label: str = L.CONFIRM_YES
    no_label: str = L.CANCEL


@dataclass(frozen=True)
class Outcome:
    """Next step requested by an action (see classmethods)."""

    kind: str
    text: str | None = None
    alert: bool = False
    screen: str | None = None
    params: Mapping[str, Any] = field(default_factory=dict)
    flags: Mapping[str, Any] = field(default_factory=dict)
    confirm_spec: Confirm | None = None

    @classmethod
    def refresh(cls, text: str | None = None, **flags: Any) -> "Outcome":
        """Re-render the current screen (``flags`` reach the render once)."""
        return cls("refresh", text=text, flags=flags)

    @classmethod
    def changed(cls, text: str | None = None, **flags: Any) -> "Outcome":
        """Something was saved: re-render with ``updated=True``."""
        return cls("refresh", text=text, flags={"updated": True, **flags})

    @classmethod
    def noop(cls, text: str | None = None) -> "Outcome":
        """Only answer (toast); the panel is not redrawn."""
        return cls("noop", text=text)

    @classmethod
    def invalid(cls, text: str = L.INVALID) -> "Outcome":
        """Answer with an alert; the panel is not redrawn."""
        return cls("invalid", text=text, alert=True)

    @classmethod
    def go(
        cls,
        screen: str,
        text: str | None = None,
        *,
        params: Mapping[str, Any] | None = None,
        flags: Mapping[str, Any] | None = None,
    ) -> "Outcome":
        """Navigate to ``screen`` with navigation ``params``."""
        return cls(
            "go",
            text=text,
            screen=screen,
            params=dict(params or {}),
            flags=dict(flags or {}),
        )

    @classmethod
    def back(cls, text: str | None = None, *, to: str | None = None, **flags: Any) -> "Outcome":
        """Return to the parent screen (or ``to``)."""
        return cls("back", text=text, screen=to, flags=flags)

    @classmethod
    def close(cls, text: str | None = None) -> "Outcome":
        """Close the panel (edits it to ``text`` or the menu close text)."""
        return cls("close", text=text)

    @classmethod
    def confirm(
        cls,
        text: str,
        *,
        action: str,
        arg: object | None = None,
        yes_label: str = L.CONFIRM_YES,
        no_label: str = L.CANCEL,
    ) -> "Outcome":
        """Show a confirmation overlay before running ``action``."""
        spec = Confirm(text, action, None if arg is None else str(arg), yes_label, no_label)
        return cls("confirm", confirm_spec=spec)


# --------------------------------------------------------------------------- #
# Argument specs
# --------------------------------------------------------------------------- #
class InvalidArg(Exception):
    """Raised by a spec when the raw callback argument is not acceptable."""


class ArgSpec:
    """Base spec: ``parse(ctx, raw)`` returns the typed value or raises."""

    def parse(self, ctx: "MenuContext", raw: str | None) -> Any:  # pragma: no cover
        raise NotImplementedError


class OneOf(ArgSpec):
    """Argument must be one of ``options`` (matched by ``str(option)``).

    ``options`` may be an iterable or a callable ``(ctx) -> iterable`` so the
    allowed set follows the context (e.g. flows of the active GPU profile).
    """

    def __init__(self, options: Iterable[Any] | Callable[["MenuContext"], Iterable[Any]]) -> None:
        # Materialize one-shot iterables so repeated renders/parses keep them.
        self._options = options if callable(options) else tuple(options)

    def options(self, ctx: "MenuContext") -> list[Any]:
        source = self._options(ctx) if callable(self._options) else self._options
        return list(source)

    def parse(self, ctx: "MenuContext", raw: str | None) -> Any:
        if raw is None:
            raise InvalidArg
        for option in self.options(ctx):
            if str(option) == raw:
                return option
        raise InvalidArg


class Int(ArgSpec):
    """Decimal integer within optional bounds."""

    def __init__(self, min: int | None = None, max: int | None = None) -> None:
        self.min = min
        self.max = max

    def parse(self, ctx: "MenuContext", raw: str | None) -> int:
        if raw is None or not raw.isascii():
            raise InvalidArg
        digits = raw[1:] if raw.startswith("-") else raw
        if not digits or not digits.isdecimal():
            raise InvalidArg
        value = int(raw)
        if (self.min is not None and value < self.min) or (
            self.max is not None and value > self.max
        ):
            raise InvalidArg
        return value


class Str(ArgSpec):
    """Non-empty string up to ``max_len`` characters."""

    def __init__(self, max_len: int = 48) -> None:
        self.max_len = max_len

    def parse(self, ctx: "MenuContext", raw: str | None) -> str:
        if not raw or len(raw) > self.max_len:
            raise InvalidArg
        return raw


class Lookup(ArgSpec):
    """Resolve the argument with ``fn(ctx, raw)``; ``None`` means invalid.

    Typical use: short-id tokens resolved against :class:`ShortIds`.
    """

    def __init__(self, fn: Callable[["MenuContext", str], Any]) -> None:
        self.fn = fn

    def parse(self, ctx: "MenuContext", raw: str | None) -> Any:
        if raw is None:
            raise InvalidArg
        value = self.fn(ctx, raw)
        if value is None:
            raise InvalidArg
        return value


# --------------------------------------------------------------------------- #
# Context
# --------------------------------------------------------------------------- #
class MenuContext:
    """Everything a screen render or an action needs for one update."""

    def __init__(
        self,
        menu: "Menu",
        deps: "BotDeps",
        session: MenuSession,
        screen: str,
        *,
        flags: Mapping[str, Any] | None = None,
        callback: "CallbackQuery | None" = None,
    ) -> None:
        self.menu = menu
        self.deps = deps
        self.session = session
        self.screen = screen
        self.flags = dict(flags or {})
        self.callback = callback

    @property
    def uid(self) -> int:
        return self.session.user_id

    @property
    def chat_id(self) -> int:
        return self.session.chat_id

    @property
    def message_id(self) -> int:
        return self.session.message_id

    @property
    def ui(self) -> ChatUI:
        return ChatUI(self.deps.gateway, self.session.chat_id)

    @property
    def params(self) -> dict[str, str]:
        return self.session.params_for(self.screen)

    def param(self, name: str, default: str | None = None) -> str | None:
        return self.params.get(name, default)

    @property
    def view(self) -> dict[str, str]:
        return self.session.view_for(self.screen)

    @property
    def data(self) -> dict[str, Any]:
        return self.session.data

    def flag(self, name: str, default: Any = False) -> Any:
        return self.flags.get(name, default)

    @property
    def cfg(self) -> "UserConfig":
        """Current :class:`UserConfig` of the panel owner (fresh read)."""
        return self.deps.sessions.get_config(self.uid)

    def keyboard(self) -> KeyboardBuilder:
        return KeyboardBuilder(self.menu.ns, self.screen, self.view)

    def for_screen(self, screen: str) -> "MenuContext":
        return MenuContext(self.menu, self.deps, self.session, screen, callback=self.callback)


__all__ = [
    "ArgSpec",
    "Confirm",
    "Int",
    "InvalidArg",
    "Lookup",
    "MenuContext",
    "OneOf",
    "Outcome",
    "Str",
    "View",
]
