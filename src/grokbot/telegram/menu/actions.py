"""Stateless action router for ready-made buttons.

Counterpart of :mod:`grokbot.telegram.menu.buttons` on the handler side: one
callback handler per namespace dispatches ``ns[:action[:arg]]`` to the
registered function and guarantees a single callback answer::

    jobs = ActionRouter("cancel_job")

    @jobs.on(None)                    # bare "cancel_job" -> handler(ctx, arg)
    async def cancel_any(ctx, arg): ...

    @jobs.on("*")                     # "cancel_job:<id>" -> handler(ctx, action, arg)
    async def cancel_one(ctx, job_id, arg): ...

Handlers receive an :class:`ActionContext` and return an optional toast text
(or ``(text, alert)``). Ownership/pending checks stay in the handler: this
router only centralizes parsing, guards and answering.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from aiogram import Dispatcher, types

from grokbot.telegram.chat_ui import ChatUI
from grokbot.telegram.menu import labels as L
from grokbot.telegram.menu.callbacks import ActionRef, decode_action
from grokbot.telegram.menu.guards import Guard, first_denial

if TYPE_CHECKING:  # pragma: no cover
    from grokbot.telegram.deps import BotDeps

logger = logging.getLogger(__name__)

WILDCARD = "*"


class ActionContext:
    """Context of one stateless action callback."""

    def __init__(self, deps: "BotDeps", callback: types.CallbackQuery, ref: ActionRef) -> None:
        self.deps = deps
        self.callback = callback
        self.ref = ref
        self._answered = False

    @property
    def uid(self) -> int:
        return self.callback.from_user.id

    @property
    def message(self) -> types.Message | None:
        return self.callback.message

    @property
    def chat_id(self) -> int | None:
        return self.callback.message.chat.id if self.callback.message else None

    @property
    def message_id(self) -> int | None:
        return self.callback.message.message_id if self.callback.message else None

    @property
    def ui(self) -> ChatUI | None:
        return ChatUI(self.deps.gateway, self.chat_id) if self.chat_id is not None else None

    @property
    def answered(self) -> bool:
        return self._answered

    async def answer(self, text: str | None = None, *, alert: bool = False) -> None:
        """Answer the callback (later calls are ignored)."""
        if self._answered:
            return
        self._answered = True
        await self.deps.gateway.answer_callback(self.callback.id, text, show_alert=alert)


class ActionRouter:
    """One callback handler per namespace for stateless buttons."""

    def __init__(self, ns: str, *, guards: Iterable[Guard] = ()) -> None:
        self.ns = ns
        self.guards = tuple(guards)
        self._handlers: dict[str | None, Callable[..., Any]] = {}

    def on(self, action: str | None) -> Callable:
        """Register a handler for ``action`` (``None`` = bare ns, ``"*"`` = any)."""

        def decorator(fn: Callable) -> Callable:
            if action in self._handlers:
                raise ValueError(f"duplicate action {action!r} in {self.ns!r}")
            self._handlers[action] = fn
            return fn

        return decorator

    def matches(self, data: str | None) -> bool:
        return decode_action(data, self.ns) is not None

    async def handle(self, callback: types.CallbackQuery, deps: "BotDeps") -> None:
        ref = decode_action(callback.data, self.ns)
        if ref is None:
            return
        ctx = ActionContext(deps, callback, ref)
        try:
            chat = callback.message.chat if callback.message else None
            denial = first_denial(self.guards, deps, ctx.uid, chat)
            if denial:
                await ctx.answer(denial, alert=True)
                return
            handler = self._handlers.get(ref.action)
            wildcard = False
            if handler is None and ref.action is not None:
                handler = self._handlers.get(WILDCARD)
                wildcard = handler is not None
            if handler is None:
                await ctx.answer(L.INVALID, alert=True)
                return
            if wildcard:
                # "*" handlers get the action token too (e.g. a job id).
                result = await handler(ctx, ref.action, ref.arg)
            else:
                result = await handler(ctx, ref.arg)
            if isinstance(result, tuple):
                await ctx.answer(result[0], alert=bool(result[1]))
            else:
                await ctx.answer(result)
        except Exception as exc:
            logger.error("action router %s failed (%s)", self.ns, type(exc).__name__)
            await ctx.answer(L.ERROR, alert=True)
            raise
        finally:
            if not ctx.answered:
                await ctx.answer()

    def register(self, dp: Dispatcher, deps: "BotDeps") -> None:
        async def on_callback(callback: types.CallbackQuery) -> None:
            await self.handle(callback, deps)

        dp.callback_query.register(on_callback, lambda c: self.matches(c.data))


__all__ = ["ActionContext", "ActionRouter", "WILDCARD"]
