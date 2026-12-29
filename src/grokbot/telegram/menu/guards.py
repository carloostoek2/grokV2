"""Access guards for menus and action routers.

A guard is a plain function ``(deps, user_id, chat) -> str | None``: ``None``
lets the update through, a string is the user-safe denial (alert on callbacks,
message on commands/text). Centralizes the private-chat and admin rules that
used to be copied per handler module.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover
    from grokbot.telegram.deps import BotDeps

Guard = Callable[["BotDeps", int, Any], "str | None"]


def private_only(text: str) -> Guard:
    """Deny updates from groups/channels."""

    def guard(deps: "BotDeps", user_id: int, chat: Any) -> str | None:
        from grokbot.telegram.middlewares import chat_is_private

        return None if chat is not None and chat_is_private(chat) else text

    return guard


def is_admin(deps: "BotDeps", user_id: int) -> bool:
    """Admin rule: ``variables_admin_ids`` → else allowlist → else everyone."""
    admins = deps.variables_admin_ids
    if admins is not None:
        return user_id in admins
    allowed = deps.allowed_telegram_ids
    if allowed is not None:
        return user_id in allowed
    return True


def admin_only(text: str) -> Guard:
    """Deny non-admin users (see :func:`is_admin`)."""

    def guard(deps: "BotDeps", user_id: int, chat: Any) -> str | None:
        return None if is_admin(deps, user_id) else text

    return guard


def requires(predicate: Callable[["BotDeps", int], bool], text: str) -> Guard:
    """Deny when ``predicate(deps, user_id)`` is false (feature availability)."""

    def guard(deps: "BotDeps", user_id: int, chat: Any) -> str | None:
        return None if predicate(deps, user_id) else text

    return guard


def first_denial(
    guards: Iterable[Guard], deps: "BotDeps", user_id: int, chat: Any
) -> str | None:
    for guard in guards:
        denial = guard(deps, user_id, chat)
        if denial:
            return denial
    return None


__all__ = ["Guard", "admin_only", "first_denial", "is_admin", "private_only", "requires"]
