"""Ephemeral menu sessions (one active panel per user and menu).

Replaces the aiogram FSM for panels: a session ties a menu to the single
message that renders it, so a tap on an old or foreign panel is detected as
stale (the clicker has no session for that message). Like the other
``BotDeps`` stores it lives in memory and is lost on restart, which matches the
previous ``MemoryStorage`` behaviour.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class MenuSession:
    """State of one open panel."""

    menu_id: str
    user_id: int
    chat_id: int
    message_id: int
    screen: str
    # Navigation params remembered per screen (restored on "Volver").
    params: dict[str, dict[str, str]] = field(default_factory=dict)
    # View state per screen: active tab, open sections, current page.
    view: dict[str, dict[str, str]] = field(default_factory=dict)
    # Screen id waiting for a text message, or None.
    awaiting: str | None = None
    # Free scratch space for handlers (e.g. a search query, short-id maps).
    data: dict[str, Any] = field(default_factory=dict)

    def params_for(self, screen: str) -> dict[str, str]:
        return self.params.setdefault(screen, {})

    def view_for(self, screen: str) -> dict[str, str]:
        return self.view.setdefault(screen, {})


class MenuSessions:
    """In-memory store ``(user_id, menu_id) → MenuSession``."""

    def __init__(self) -> None:
        self._sessions: dict[tuple[int, str], MenuSession] = {}

    def open(
        self,
        user_id: int,
        menu_id: str,
        *,
        chat_id: int,
        message_id: int,
        screen: str,
    ) -> MenuSession:
        """Start (or replace) the user's panel for ``menu_id``."""
        session = MenuSession(
            menu_id=menu_id,
            user_id=user_id,
            chat_id=chat_id,
            message_id=message_id,
            screen=screen,
        )
        self._sessions[(user_id, menu_id)] = session
        return session

    def get(self, user_id: int, menu_id: str) -> MenuSession | None:
        return self._sessions.get((user_id, menu_id))

    def owns(self, user_id: int, menu_id: str, chat_id: int, message_id: int) -> bool:
        session = self.get(user_id, menu_id)
        return (
            session is not None
            and session.chat_id == chat_id
            and session.message_id == message_id
        )

    def close(self, user_id: int, menu_id: str) -> None:
        self._sessions.pop((user_id, menu_id), None)

    def awaiting_input(self, user_id: int, menu_id: str | None = None) -> MenuSession | None:
        """Session of ``user_id`` waiting for text (any menu unless given)."""
        for (uid, mid), session in self._sessions.items():
            if uid != user_id or session.awaiting is None:
                continue
            if menu_id is None or mid == menu_id:
                return session
        return None


__all__ = ["MenuSession", "MenuSessions"]
