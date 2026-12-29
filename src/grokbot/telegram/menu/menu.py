"""Declarative menu tree + router.

A :class:`Menu` owns one callback namespace and a tree of screens::

    cfg = Menu("cfg", title="⚙️ Config", entry="home", guards=(private_only(...),))

    @cfg.screen("comfyui", parent="home", title="ComfyUI")
    async def comfyui(ctx): ...  # -> View

    @cfg.action("comfyui", "expander")
    async def toggle(ctx): ...   # -> Outcome

    cfg.picker("video_duration", parent="video", title="Duración", ...)

    cfg.register(dp, deps)       # one callback handler (+ one text handler)

The router centralizes what every panel used to repeat: guards, stale/owner
check against :class:`MenuSessions`, argument validation, exactly-one callback
answer, breadcrumb, Back/Close footer, tabs/sections/pagination state, text
input with ``/cancelar`` and confirmation overlays.
"""

from __future__ import annotations

import html
import inspect
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from aiogram import Dispatcher, types
from aiogram.types import InlineKeyboardMarkup

from grokbot.telegram.chat_ui import ChatUI
from grokbot.telegram.menu import labels as L
from grokbot.telegram.menu.callbacks import (
    GLOBAL_SCREEN,
    RESERVED_PREFIX,
    CallbackRef,
    decode,
    encode,
)
from grokbot.telegram.menu.core import (
    ArgSpec,
    Confirm,
    InvalidArg,
    MenuContext,
    OneOf,
    Outcome,
    View,
)
from grokbot.telegram.menu.guards import Guard, first_denial
from grokbot.telegram.menu.keyboard import (
    BACK,
    CLOSE,
    NOOP,
    OPEN,
    PAGE,
    REFRESH,
    SECTION,
    TAB,
    Button,
    KeyboardBuilder,
    format_label,
)
from grokbot.telegram.menu.sessions import MenuSession

if TYPE_CHECKING:  # pragma: no cover
    from grokbot.telegram.deps import BotDeps

logger = logging.getLogger(__name__)

Render = Callable[[MenuContext], Any]
Title = str | Callable[[MenuContext], str] | None


class MenuDefinitionError(ValueError):
    """The menu tree is inconsistent (unknown parent/screen, cycle...)."""


@dataclass(frozen=True)
class ActionSpec:
    name: str
    handler: Callable[..., Any]
    arg: ArgSpec | None = None


@dataclass
class Screen:
    """One node of the tree."""

    id: str
    render: Render
    parent: str | None = None
    title: Title = None
    # Name of the navigation param filled from the ``~open`` argument.
    param: str | None = None
    # Contextual availability: when false the screen cannot be opened.
    when: Callable[[MenuContext], bool] | None = None
    footer: bool = True
    on_text: Callable[..., Any] | None = None
    actions: dict[str, ActionSpec] = field(default_factory=dict)


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


class Menu:
    """A navigable panel bound to one callback namespace."""

    def __init__(
        self,
        ns: str,
        *,
        title: str,
        entry: str,
        guards: Iterable[Guard] = (),
        stale_text: str = L.STALE,
        close_text: str = "Menú cerrado.",
        invalid_text: str = L.INVALID,
        breadcrumb: bool = True,
    ) -> None:
        if not ns or ":" in ns:
            raise MenuDefinitionError("invalid namespace")
        self.ns = ns
        self.title = title
        self.entry = entry
        self.guards = tuple(guards)
        self.stale_text = stale_text
        self.close_text = close_text
        self.invalid_text = invalid_text
        self.breadcrumb = breadcrumb
        self.screens: dict[str, Screen] = {}
        self._pending_actions: list[tuple[str, ActionSpec]] = []
        self._pending_text: list[tuple[str, Callable[..., Any]]] = []

    # ------------------------------------------------------------------ #
    # Declaration
    # ------------------------------------------------------------------ #
    def screen(
        self,
        id: str,
        *,
        parent: str | None = None,
        title: Title = None,
        param: str | None = None,
        when: Callable[[MenuContext], bool] | None = None,
        footer: bool = True,
    ) -> Callable[[Render], Render]:
        """Register a screen whose function returns a :class:`View`."""
        if not id or ":" in id or id == GLOBAL_SCREEN or id.startswith(RESERVED_PREFIX):
            raise MenuDefinitionError(f"invalid screen id {id!r}")
        if id in self.screens:
            raise MenuDefinitionError(f"duplicate screen {id!r}")

        def decorator(fn: Render) -> Render:
            self.screens[id] = Screen(
                id=id, render=fn, parent=parent, title=title, param=param, when=when, footer=footer
            )
            return fn

        return decorator

    def action(self, screen: str, name: str, *, arg: ArgSpec | None = None) -> Callable:
        """Register ``handler(ctx[, value]) -> Outcome | None`` for a button."""
        if not name or ":" in name or name.startswith(RESERVED_PREFIX):
            raise MenuDefinitionError(f"invalid action name {name!r}")

        def decorator(fn: Callable) -> Callable:
            self._pending_actions.append((screen, ActionSpec(name, fn, arg)))
            return fn

        return decorator

    def on_text(self, screen: str) -> Callable:
        """Make ``screen`` an input screen: ``handler(ctx, text) -> Outcome``.

        While it is shown the next text (or photo caption) of the owner is
        routed here; ``/cancelar`` goes back to the parent.
        """

        def decorator(fn: Callable) -> Callable:
            self._pending_text.append((screen, fn))
            return fn

        return decorator

    def picker(
        self,
        id: str,
        *,
        parent: str,
        title: Title,
        options: Iterable[Any] | Callable[[MenuContext], Iterable[Any]],
        get: Callable[[MenuContext], Any],
        set: Callable[[MenuContext, Any], Any],
        label: Any = None,
        per_row: int = 1,
        text: str | Callable[[MenuContext], str] | None = None,
        noop_text: str = L.ALREADY_ACTIVE,
        toast: str | Callable[[MenuContext, Any], str | None] | None = None,
        when: Callable[[MenuContext], bool] | None = None,
        back_after: bool = True,
    ) -> None:
        """Generate a selection screen that saves and returns to ``parent``.

        ``set`` may return an :class:`Outcome` to override the default
        "back to parent with ``updated=True``" (e.g. to reject a value).
        """
        spec = OneOf(options)

        async def render(ctx: MenuContext) -> View:
            current = await _maybe_await(get(ctx))
            if callable(text):
                body = text(ctx)
            elif text is not None:
                body = text
            else:
                body = f"Actual: <b>{html.escape(format_label(label, current))}</b>"
            kb = ctx.keyboard()
            kb.choice("pick", spec.options(ctx), selected=current, label=label, per_row=per_row)
            return View(body, kb)

        async def pick(ctx: MenuContext, value: Any) -> Outcome:
            if value == await _maybe_await(get(ctx)):
                return Outcome.noop(noop_text)
            result = await _maybe_await(set(ctx, value))
            if isinstance(result, Outcome):
                return result
            msg = toast(ctx, value) if callable(toast) else toast
            if back_after:
                return Outcome.back(msg, updated=True)
            return Outcome.changed(msg)

        self.screen(id, parent=parent, title=title, when=when)(render)
        self.action(id, "pick", arg=spec)(pick)

    def validate(self) -> None:
        """Attach pending actions and check the tree (idempotent)."""
        for screen_id, spec in self._pending_actions:
            if screen_id not in self.screens:
                raise MenuDefinitionError(f"action {spec.name!r} on unknown screen {screen_id!r}")
            actions = self.screens[screen_id].actions
            if spec.name in actions:
                raise MenuDefinitionError(
                    f"duplicate action {spec.name!r} on screen {screen_id!r}"
                )
            actions[spec.name] = spec
        self._pending_actions.clear()
        for screen_id, fn in self._pending_text:
            if screen_id not in self.screens:
                raise MenuDefinitionError(f"text handler on unknown screen {screen_id!r}")
            if self.screens[screen_id].on_text is not None:
                raise MenuDefinitionError(f"duplicate on_text on screen {screen_id!r}")
            self.screens[screen_id].on_text = fn
        self._pending_text.clear()
        if self.entry not in self.screens:
            raise MenuDefinitionError(f"unknown entry screen {self.entry!r}")
        for screen in self.screens.values():
            seen = {screen.id}
            parent = screen.parent
            while parent is not None:
                if parent not in self.screens:
                    raise MenuDefinitionError(f"unknown parent {parent!r} of {screen.id!r}")
                if parent in seen:
                    raise MenuDefinitionError(f"parent cycle at {screen.id!r}")
                seen.add(parent)
                parent = self.screens[parent].parent

    # ------------------------------------------------------------------ #
    # Rendering
    # ------------------------------------------------------------------ #
    def _title_of(self, ctx: MenuContext, screen: Screen) -> str | None:
        title = screen.title
        if callable(title):
            title = title(ctx.for_screen(screen.id))
        if title is None and screen.id == self.entry:
            title = self.title
        return title

    def breadcrumb_for(self, ctx: MenuContext, screen_id: str) -> str:
        """``Title › Child › Grandchild`` from the entry down to ``screen_id``."""
        chain: list[str] = []
        current: str | None = screen_id
        root = self.screens[screen_id]
        while current is not None:
            root = self.screens[current]
            title = self._title_of(ctx, root)
            if title:
                chain.append(title)
            current = root.parent
        # Detached roots (no parent, not the entry) still hang from the menu.
        if root.id != self.entry and (not chain or chain[-1] != self.title):
            chain.append(self.title)
        return L.BREADCRUMB_SEP.join(reversed(chain)) or self.title

    def _footer(self, kb: KeyboardBuilder, screen: Screen) -> list[list[Button]]:
        if screen.on_text is not None:
            return [[kb.back_btn(L.INPUT_CANCEL)]]
        if screen.parent is not None:
            return [[kb.back_btn(), kb.close_btn()]]
        return [[kb.close_btn()]]

    def _header(
        self, ctx: MenuContext, screen_id: str, view_breadcrumb: bool, notice: str | None
    ) -> str:
        parts = []
        if self.breadcrumb and view_breadcrumb:
            breadcrumb = html.escape(self.breadcrumb_for(ctx, screen_id), quote=False)
            parts.append(f"<b>{breadcrumb}</b>\n\n")
        if notice:
            parts.append(f"<i>{html.escape(notice, quote=False)}</i>\n\n")
        return "".join(parts)

    async def build(
        self,
        deps: "BotDeps",
        session: MenuSession,
        screen_id: str,
        *,
        flags: dict | None = None,
        notice: str | None = None,
        overlay: Confirm | None = None,
    ) -> tuple[str, InlineKeyboardMarkup]:
        """Text + markup of ``screen_id`` without any Telegram I/O."""
        self.validate()
        screen = self.screens[screen_id]
        ctx = MenuContext(self, deps, session, screen_id, flags=flags)
        kb = ctx.keyboard()
        if overlay is not None:
            text = self._header(ctx, screen_id, True, notice) + overlay.text
            rows = [
                [Button(overlay.yes_label, encode(self.ns, screen_id, overlay.action, overlay.arg))],
                [Button(overlay.no_label, encode(self.ns, screen_id, REFRESH))],
            ]
            return text, KeyboardBuilder(self.ns, screen_id).build(rows)
        view = await _maybe_await(screen.render(ctx))
        if not isinstance(view, View):
            raise MenuDefinitionError(f"screen {screen_id!r} must return a View")
        builder = view.keyboard or kb
        footer = self._footer(builder, screen) if (view.footer and screen.footer) else []
        text = self._header(ctx, screen_id, view.breadcrumb, notice) + view.text
        return text, builder.build(footer)

    async def _render(
        self,
        deps: "BotDeps",
        session: MenuSession,
        screen_id: str,
        *,
        flags: dict | None = None,
        notice: str | None = None,
        overlay: Confirm | None = None,
    ) -> None:
        text, markup = await self.build(
            deps, session, screen_id, flags=flags, notice=notice, overlay=overlay
        )
        screen = self.screens[screen_id]
        awaiting = screen_id if (screen.on_text is not None and overlay is None) else None
        # Mutate the session only after Telegram accepts the edit, so a failed
        # edit leaves the panel and its state consistent.
        await ChatUI(deps.gateway, session.chat_id).edit_text(
            session.message_id, text, reply_markup=markup
        )
        session.screen = screen_id
        session.awaiting = awaiting

    async def preview(
        self,
        deps: "BotDeps",
        *,
        user_id: int,
        chat_id: int,
        screen: str | None = None,
        params: dict | None = None,
        view: dict | None = None,
        flags: dict | None = None,
    ) -> tuple[str, InlineKeyboardMarkup]:
        """Render a screen on a throwaway session (tests / tree walkers)."""
        target = screen or self.entry
        session = MenuSession(self.ns, user_id, chat_id, 0, target)
        session.params_for(target).update({k: str(v) for k, v in (params or {}).items()})
        session.view_for(target).update(view or {})
        return await self.build(deps, session, target, flags=flags)

    # ------------------------------------------------------------------ #
    # Opening
    # ------------------------------------------------------------------ #
    async def open(
        self,
        deps: "BotDeps",
        *,
        user_id: int,
        chat: Any,
        screen: str | None = None,
        params: dict | None = None,
        flags: dict | None = None,
        edit_message_id: int | None = None,
    ) -> MenuSession | None:
        """Send (or take over ``edit_message_id``) a new panel for the user.

        Returns None when a guard denies access or the target screen is not
        available (denial/invalid text already sent).
        """
        self.validate()
        ui = ChatUI(deps.gateway, chat.id)
        denial = first_denial(self.guards, deps, user_id, chat)
        if denial:
            await ui.send_text(denial)
            return None
        target = screen or self.entry
        if target not in self.screens:
            raise MenuDefinitionError(f"unknown screen {target!r}")
        session = MenuSession(self.ns, user_id, chat.id, edit_message_id or 0, target)
        session.params_for(target).update({k: str(v) for k, v in (params or {}).items()})
        if not self._can_open(deps, session, target):
            await ui.send_text(self.invalid_text)
            return None
        text, markup = await self.build(deps, session, target, flags=flags)
        if edit_message_id is None:
            sent = await ui.send_text(text, reply_markup=markup)
            message_id = sent.message_id
        else:
            await ui.edit_text(edit_message_id, text, reply_markup=markup)
            message_id = edit_message_id
        stored = deps.menus.open(
            user_id, self.ns, chat_id=chat.id, message_id=message_id, screen=target
        )
        stored.params = session.params
        stored.view = session.view
        stored.data = session.data
        stored.awaiting = target if self.screens[target].on_text is not None else None
        return stored

    async def open_from(
        self,
        message: types.Message,
        deps: "BotDeps",
        *,
        screen: str | None = None,
        params: dict | None = None,
        flags: dict | None = None,
    ) -> MenuSession | None:
        """Shortcut for commands: open a new panel for ``message``'s sender."""
        return await self.open(
            deps,
            user_id=message.from_user.id,
            chat=message.chat,
            screen=screen,
            params=params,
            flags=flags,
        )

    # ------------------------------------------------------------------ #
    # Callback routing
    # ------------------------------------------------------------------ #
    def matches(self, data: str | None) -> bool:
        return bool(data) and data.startswith(f"{self.ns}:")

    async def handle_callback(self, callback: types.CallbackQuery, deps: "BotDeps") -> None:
        """Route one callback; answers it exactly once."""
        answered = False

        async def answer(text: str | None = None, alert: bool = False) -> None:
            nonlocal answered
            if answered:
                return
            answered = True
            await deps.gateway.answer_callback(callback.id, text, show_alert=alert)

        try:
            self.validate()
            ref = decode(callback.data, self.ns)
            message = callback.message
            if ref is None or message is None:
                await answer(self.invalid_text, True)
                return
            uid = callback.from_user.id
            denial = first_denial(self.guards, deps, uid, message.chat)
            if denial:
                await answer(denial, True)
                return
            if not deps.menus.owns(uid, self.ns, message.chat.id, message.message_id):
                await answer(self.stale_text, True)
                return
            session = deps.menus.get(uid, self.ns)
            assert session is not None
            outcome = await self._dispatch(ref, session, deps, callback)
            text, alert = await self._apply(outcome, session, deps)
            await answer(text, alert)
        except Exception as exc:
            logger.error("menu %s callback failed (%s)", self.ns, type(exc).__name__)
            await answer(L.ERROR, True)
            raise
        finally:
            if not answered:
                await answer()

    async def _dispatch(
        self,
        ref: CallbackRef,
        session: MenuSession,
        deps: "BotDeps",
        callback: types.CallbackQuery | None,
    ) -> Outcome:
        if ref.screen == GLOBAL_SCREEN:
            if ref.action == CLOSE:
                return Outcome.close()
            if ref.action == BACK:
                return Outcome.back()
            if ref.action == NOOP:
                return Outcome.noop()
            return Outcome.invalid(self.invalid_text)

        screen = self.screens.get(ref.screen)
        if screen is None:
            return Outcome.invalid(self.invalid_text)

        if ref.action == OPEN:
            params = {screen.param: ref.arg} if (screen.param and ref.arg is not None) else {}
            return Outcome.go(screen.id, params=params)

        # Everything else acts on the screen currently shown.
        if ref.screen != session.screen:
            return Outcome("stale", text=self.stale_text, alert=True)
        view = session.view_for(screen.id)

        if ref.action == REFRESH:
            return Outcome.refresh()
        if ref.action == TAB:
            name, _, key = (ref.arg or "").partition(".")
            if not name or not key:
                return Outcome.invalid(self.invalid_text)
            view[f"tab.{name}"] = key
            for k in [k for k in view if k.startswith("page.")]:
                view.pop(k)
            return Outcome.refresh()
        if ref.action == SECTION:
            if not ref.arg:
                return Outcome.invalid(self.invalid_text)
            key = f"sec.{ref.arg}"
            view[key] = "0" if view.get(key) == "1" else "1"
            return Outcome.refresh()
        if ref.action == PAGE:
            name, _, page = (ref.arg or "").partition(".")
            if not name or not page.isdecimal():
                return Outcome.invalid(self.invalid_text)
            view[f"page.{name}"] = page
            return Outcome.refresh()

        spec = screen.actions.get(ref.action)
        if spec is None:
            return Outcome.invalid(self.invalid_text)
        ctx = MenuContext(self, deps, session, screen.id, callback=callback)
        if spec.arg is not None:
            try:
                value = spec.arg.parse(ctx, ref.arg)
            except InvalidArg:
                return Outcome.invalid(self.invalid_text)
            result = await _maybe_await(spec.handler(ctx, value))
        else:
            result = await _maybe_await(spec.handler(ctx))
        return result if isinstance(result, Outcome) else Outcome.refresh()

    def _can_open(self, deps: "BotDeps", session: MenuSession, screen_id: str) -> bool:
        screen = self.screens.get(screen_id)
        if screen is None:
            return False
        if screen.when is None:
            return True
        return bool(screen.when(MenuContext(self, deps, session, screen_id)))

    async def _apply(
        self,
        outcome: Outcome,
        session: MenuSession,
        deps: "BotDeps",
        *,
        via_text: bool = False,
    ) -> tuple[str | None, bool]:
        """Execute an outcome; returns the ``(text, alert)`` callback answer.

        On text input there is no callback to answer: the toast becomes a
        one-shot notice on top of the redrawn panel.
        """
        notice = outcome.text if via_text else None
        flags = dict(outcome.flags)
        kind = outcome.kind
        if kind in ("noop", "invalid", "stale"):
            return outcome.text, outcome.alert
        if kind == "close":
            await ChatUI(deps.gateway, session.chat_id).edit_text(
                session.message_id, outcome.text or self.close_text, reply_markup=None
            )
            deps.menus.close(session.user_id, self.ns)
            return None, False
        if kind == "confirm":
            await self._render(
                deps, session, session.screen, overlay=outcome.confirm_spec
            )
            return None, False
        if kind == "refresh":
            target = session.screen
        elif kind == "go":
            target = outcome.screen or self.entry
            if target not in self.screens:
                return self.invalid_text, True
            # Apply navigation params before evaluating ``when`` so the gate
            # sees the target's actual params; roll back if the gate denies.
            target_params = session.params_for(target)
            backup = dict(target_params)
            if outcome.params:
                target_params.update({k: str(v) for k, v in outcome.params.items()})
            if not self._can_open(deps, session, target):
                target_params.clear()
                target_params.update(backup)
                return self.invalid_text, True
        elif kind == "back":
            current = self.screens.get(session.screen)
            target = outcome.screen or (current.parent if current else None) or self.entry
            if not self._can_open(deps, session, target):
                return self.invalid_text, True
        else:  # pragma: no cover - defensive
            return self.invalid_text, True
        await self._render(deps, session, target, flags=flags, notice=notice)
        return (None, False) if via_text else (outcome.text, outcome.alert)

    # ------------------------------------------------------------------ #
    # Text routing
    # ------------------------------------------------------------------ #
    def wants_text(self, message: types.Message, deps: "BotDeps") -> bool:
        """Filter: the sender has an input screen of this menu open in this chat.

        Bot commands other than ``/cancelar`` are never consumed as input, so a
        pending prompt cannot swallow ``/config``, ``/listas``, etc.
        """
        user = message.from_user
        if user is None or (message.text is None and message.caption is None):
            return False
        raw = (message.text or message.caption or "").lstrip()
        if raw.startswith("/") and len(raw) > 1 and raw[1].isalnum() and not self._is_cancel(raw):
            return False
        session = deps.menus.awaiting_input(user.id, self.ns)
        return session is not None and session.chat_id == message.chat.id

    @staticmethod
    def _is_cancel(text: str) -> bool:
        head = text.split(maxsplit=1)[0].split("@", 1)[0].lower() if text else ""
        return head == L.CANCEL_COMMAND

    async def handle_text(self, message: types.Message, deps: "BotDeps") -> bool:
        """Route a text to the input screen; returns False if not consumed."""
        self.validate()
        if not self.wants_text(message, deps):
            return False
        session = deps.menus.awaiting_input(message.from_user.id, self.ns)
        assert session is not None
        ui = ChatUI(deps.gateway, session.chat_id)
        text = (message.text or message.caption or "").strip()
        try:
            if self._is_cancel(text):
                answer_text, _alert = await self._apply(
                    Outcome.back(), session, deps, via_text=True
                )
            else:
                denial = first_denial(self.guards, deps, session.user_id, message.chat)
                if denial:
                    await ui.send_text(denial)
                    return True
                screen = self.screens[session.awaiting]
                ctx = MenuContext(self, deps, session, screen.id)
                result = await _maybe_await(screen.on_text(ctx, text))
                outcome = result if isinstance(result, Outcome) else Outcome.refresh()
                if outcome.kind in ("noop", "invalid", "stale"):
                    if outcome.text:
                        await ui.send_text(outcome.text)
                    return True
                answer_text, _alert = await self._apply(outcome, session, deps, via_text=True)
        except Exception as exc:
            logger.error("menu %s text failed (%s)", self.ns, type(exc).__name__)
            await ui.send_text(L.ERROR)
            return True
        if answer_text:
            await ui.send_text(answer_text)
        return True

    # ------------------------------------------------------------------ #
    # Registration
    # ------------------------------------------------------------------ #
    def register(self, dp: Dispatcher, deps: "BotDeps") -> None:
        """One callback handler for the namespace (+ one text handler if needed).

        Register the menu BEFORE generic text handlers so pending input wins.
        """
        self.validate()

        async def on_callback(callback: types.CallbackQuery) -> None:
            await self.handle_callback(callback, deps)

        dp.callback_query.register(on_callback, lambda c: self.matches(c.data))

        if any(s.on_text is not None for s in self.screens.values()):

            async def on_text(message: types.Message) -> None:
                await self.handle_text(message, deps)

            dp.message.register(on_text, lambda m: self.wants_text(m, deps))


__all__ = ["ActionSpec", "Menu", "MenuDefinitionError", "Screen"]
