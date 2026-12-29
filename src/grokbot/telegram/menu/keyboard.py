"""Inline keyboard builder for menu screens.

A :class:`KeyboardBuilder` is bound to one ``(namespace, screen)`` and to the
screen's view state (active tab, open sections, current page), so the
structural helpers — submenus, choices, toggles, tabs, collapsible sections and
pagination — encode their callbacks and read their state without the caller
handling ``callback_data`` by hand. Every button is size-checked on creation.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from grokbot.telegram.menu import labels as L
from grokbot.telegram.menu.callbacks import (
    CALLBACK_DATA_MAX_BYTES,
    GLOBAL_SCREEN,
    RESERVED_PREFIX,
    CallbackDataError,
    encode,
)

logger = logging.getLogger(__name__)

# Reserved actions understood by the menu router.
OPEN = "~open"
BACK = "~back"
CLOSE = "~close"
NOOP = "~noop"
TAB = "~tab"
SECTION = "~sec"
PAGE = "~pg"
REFRESH = "~refresh"


@dataclass(frozen=True)
class Button:
    """Framework-neutral button; converted to aiogram on :meth:`build`."""

    text: str
    callback_data: str | None = None
    url: str | None = None

    def __post_init__(self) -> None:
        if self.callback_data is not None and (
            len(self.callback_data.encode("utf-8")) > CALLBACK_DATA_MAX_BYTES
        ):
            raise CallbackDataError(
                f"callback_data exceeds {CALLBACK_DATA_MAX_BYTES} bytes"
            )

    def to_aiogram(self) -> InlineKeyboardButton:
        if self.url is not None:
            return InlineKeyboardButton(text=self.text, url=self.url)
        return InlineKeyboardButton(text=self.text, callback_data=self.callback_data)


Label = Callable[[Any], str] | str | None


def format_label(label: Label, value: Any) -> str:
    """Apply a label spec: callable, ``"{}"``-style format string or ``str``."""
    if label is None:
        return str(value)
    if callable(label):
        return label(value)
    return label.format(value)


def _chunks(items: Sequence[Button], size: int) -> list[list[Button]]:
    size = max(1, int(size))
    return [list(items[i : i + size]) for i in range(0, len(items), size)]


class KeyboardBuilder:
    """Row-oriented builder bound to a menu screen."""

    def __init__(self, ns: str, screen: str, view: dict[str, str] | None = None) -> None:
        self.ns = ns
        self.screen = screen
        self.view = view if view is not None else {}
        self._rows: list[list[Button]] = []

    # -- button factories (do not add rows) --------------------------------
    def btn(self, text: str, action: str, arg: object | None = None) -> Button:
        """Button that runs ``action`` on this screen."""
        if action.startswith(RESERVED_PREFIX):
            raise CallbackDataError("actions starting with '~' are reserved")
        return Button(text, encode(self.ns, self.screen, action, arg))

    def nav_btn(
        self, text: str, to: str, arg: object | None = None, *, suffix: bool = True
    ) -> Button:
        """Button that opens screen ``to`` (optionally with its param)."""
        label = f"{text}{L.SUBMENU_SUFFIX}" if suffix else text
        return Button(label, encode(self.ns, to, OPEN, arg))

    def url_btn(self, text: str, url: str) -> Button:
        return Button(text, url=url)

    def _reserved(
        self,
        text: str,
        action: str,
        arg: object | None = None,
        *,
        screen: str | None = None,
    ) -> Button:
        return Button(text, encode(self.ns, screen or self.screen, action, arg))

    def back_btn(self, text: str = L.BACK) -> Button:
        return self._reserved(text, BACK, screen=GLOBAL_SCREEN)

    def close_btn(self, text: str = L.CLOSE) -> Button:
        return self._reserved(text, CLOSE, screen=GLOBAL_SCREEN)

    def noop_btn(self, text: str) -> Button:
        return self._reserved(text, NOOP, screen=GLOBAL_SCREEN)

    def refresh_btn(self, text: str) -> Button:
        return self._reserved(text, REFRESH)

    # -- row adders -----------------------------------------------------------
    def row(self, *buttons: Button | None, visible: bool = True) -> "KeyboardBuilder":
        """Add a row with the given buttons (``None`` entries are skipped)."""
        if not visible:
            return self
        cells = [b for b in buttons if b is not None]
        if cells:
            self._rows.append(cells)
        return self

    def button(self, text: str, action: str, arg: object | None = None, *, visible: bool = True) -> "KeyboardBuilder":
        if visible:
            self.row(self.btn(text, action, arg))
        return self

    def submenu(self, text: str, to: str, arg: object | None = None, *, visible: bool = True) -> "KeyboardBuilder":
        """Row with one entry into a child screen (``text ▸``)."""
        if visible:
            self.row(self.nav_btn(text, to, arg))
        return self

    def choice(
        self,
        action: str,
        options: Iterable[Any],
        *,
        selected: Any = None,
        label: Label = None,
        per_row: int = 1,
        visible: bool = True,
    ) -> "KeyboardBuilder":
        """One button per option, ✅ on the selected one; arg = ``str(option)``."""
        if not visible:
            return self
        cells = []
        for option in options:
            prefix = L.SELECTED_PREFIX if option == selected else ""
            cells.append(self.btn(f"{prefix}{format_label(label, option)}", action, option))
        for chunk in _chunks(cells, per_row):
            self._rows.append(chunk)
        return self

    def toggle(
        self,
        action: str,
        label: str,
        value: bool,
        *,
        on: str = L.TOGGLE_ON,
        off: str = L.TOGGLE_OFF,
        visible: bool = True,
    ) -> "KeyboardBuilder":
        """Switch whose label shows its state: ``label: activado``."""
        if visible:
            self.row(self.btn(f"{label}: {on if value else off}", action))
        return self

    def tabs(
        self,
        name: str,
        options: Mapping[str, str] | Sequence[tuple[str, str]],
        *,
        default: str | None = None,
        visible: bool = True,
    ) -> str | None:
        """Render a tab row and return the active tab key.

        A single tab is not drawn (nothing to switch) but is still returned.
        """
        items = list(options.items()) if isinstance(options, Mapping) else list(options)
        if not items:
            return None
        keys = [k for k, _ in items]
        current = self.view.get(f"tab.{name}")
        if current not in keys:
            current = default if default in keys else keys[0]
        if visible and len(items) > 1:
            cells = []
            for key, text in items:
                shown = L.TAB_ACTIVE.format(label=text) if key == current else text
                cells.append(self._reserved(shown, TAB, f"{name}.{key}"))
            self._rows.append(cells)
        return current

    def section(
        self,
        name: str,
        label: str,
        *,
        default_open: bool = False,
        visible: bool = True,
    ) -> bool:
        """Collapsible header (``label ▸`` / ``label ▾``); returns whether it is open."""
        if not visible:
            return False
        state = self.view.get(f"sec.{name}")
        if state is None:
            state = "1" if default_open else "0"
            self.view[f"sec.{name}"] = state
        is_open = state == "1"
        suffix = L.SECTION_OPEN if is_open else L.SECTION_CLOSED
        self.row(self._reserved(f"{label}{suffix}", SECTION, name))
        return is_open

    def paginate(
        self,
        name: str,
        items: Sequence[Any],
        *,
        page_size: int,
        render: Callable[[Any, int], Button],
        per_row: int = 1,
        visible: bool = True,
    ) -> list[Any]:
        """Render one page of ``items`` plus a « n/m » row; returns the shown items.

        ``render(item, absolute_index)`` builds each item button.
        """
        if not visible:
            return []
        items = list(items)
        page_size = max(1, int(page_size))
        total = max(1, (len(items) + page_size - 1) // page_size)
        try:
            page = int(self.view.get(f"page.{name}", 0))
        except ValueError as exc:
            logger.warning(
                "invalid page state for %s (%s)", name, type(exc).__name__
            )
            page = 0
        page = min(max(0, page), total - 1)
        self.view[f"page.{name}"] = str(page)
        start = page * page_size
        shown = items[start : start + page_size]
        cells = [render(item, start + i) for i, item in enumerate(shown)]
        for chunk in _chunks(cells, per_row):
            self._rows.append(chunk)
        if total > 1:
            nav: list[Button] = []
            if page > 0:
                nav.append(self._reserved(L.PAGE_PREV, PAGE, f"{name}.{page - 1}"))
            nav.append(self.noop_btn(L.PAGE_INDICATOR.format(page=page + 1, total=total)))
            if page < total - 1:
                nav.append(self._reserved(L.PAGE_NEXT, PAGE, f"{name}.{page + 1}"))
            self._rows.append(nav)
        return shown

    # -- output ----------------------------------------------------------------
    @property
    def rows(self) -> list[list[Button]]:
        return [list(r) for r in self._rows]

    def build(self, footer: Iterable[Sequence[Button]] = ()) -> InlineKeyboardMarkup:
        rows = [list(r) for r in self._rows] + [list(r) for r in footer if r]
        return InlineKeyboardMarkup(
            inline_keyboard=[[b.to_aiogram() for b in row] for row in rows]
        )


def markup(*rows: Sequence[Button] | Button) -> InlineKeyboardMarkup:
    """Build a markup from rows (a bare :class:`Button` is a one-button row)."""
    out = []
    for row in rows:
        cells = [row] if isinstance(row, Button) else [b for b in row if b is not None]
        if cells:
            out.append([b.to_aiogram() for b in cells])
    return InlineKeyboardMarkup(inline_keyboard=out)


__all__ = [
    "BACK",
    "CLOSE",
    "NOOP",
    "OPEN",
    "PAGE",
    "REFRESH",
    "SECTION",
    "TAB",
    "Button",
    "KeyboardBuilder",
    "format_label",
    "markup",
]
