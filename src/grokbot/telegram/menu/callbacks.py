"""Callback data codec for the menu framework.

Every panel button is encoded as ``<ns>:<screen>:<action>[:<arg>]``; stateless
action buttons (see :mod:`grokbot.telegram.menu.actions`) use the shorter
``<ns>[:<action>[:<arg>]]``. Telegram rejects ``callback_data`` longer than 64
bytes, so :func:`encode` validates the size when the keyboard is built: an
oversized button fails in tests instead of silently breaking in production.

Long or unsafe arguments (file names, free text) go through :class:`ShortIds`,
which maps them to a stable 8-char token that fits the budget.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass

CALLBACK_DATA_MAX_BYTES = 64
SEP = ":"

# Screen id reserved for menu-wide actions (back/close/noop).
GLOBAL_SCREEN = "_"
# Prefix of framework-reserved actions; user actions cannot start with it.
RESERVED_PREFIX = "~"


class CallbackDataError(ValueError):
    """Invalid callback data (bad token or over the 64-byte Telegram limit)."""


def _check_token(kind: str, value: str) -> None:
    if not value or SEP in value:
        raise CallbackDataError(f"invalid {kind} token")


def _check_size(data: str) -> str:
    if len(data.encode("utf-8")) > CALLBACK_DATA_MAX_BYTES:
        raise CallbackDataError(
            f"callback_data exceeds {CALLBACK_DATA_MAX_BYTES} bytes"
        )
    return data


@dataclass(frozen=True)
class CallbackRef:
    """Decoded panel callback."""

    ns: str
    screen: str
    action: str
    arg: str | None = None


def encode(ns: str, screen: str, action: str, arg: object | None = None) -> str:
    """Encode a panel callback; ``arg`` may contain ``:`` (it goes last)."""
    _check_token("namespace", ns)
    _check_token("screen", screen)
    _check_token("action", action)
    parts = [ns, screen, action]
    if arg is not None:
        parts.append(str(arg))
    return _check_size(SEP.join(parts))


def decode(data: str | None, ns: str | None = None) -> CallbackRef | None:
    """Decode a panel callback; None when malformed or from another namespace."""
    if not data:
        return None
    parts = data.split(SEP, 3)
    if len(parts) < 3 or not all(parts[:3]):
        return None
    if ns is not None and parts[0] != ns:
        return None
    arg = parts[3] if len(parts) == 4 else None
    return CallbackRef(ns=parts[0], screen=parts[1], action=parts[2], arg=arg)


@dataclass(frozen=True)
class ActionRef:
    """Decoded stateless action callback (``ns[:action[:arg]]``)."""

    ns: str
    action: str | None = None
    arg: str | None = None


def encode_action(ns: str, action: str | None = None, arg: object | None = None) -> str:
    """Encode a stateless action callback (e.g. ``cancel_job:<id>``, ``regen``)."""
    _check_token("namespace", ns)
    parts = [ns]
    if action is not None:
        _check_token("action", action)
        parts.append(action)
    elif arg is not None:
        raise CallbackDataError("arg requires an action")
    if arg is not None:
        parts.append(str(arg))
    return _check_size(SEP.join(parts))


def decode_action(data: str | None, ns: str) -> ActionRef | None:
    """Decode ``ns[:action[:arg]]``; None for another namespace or malformed."""
    if not data:
        return None
    parts = data.split(SEP, 2)
    if parts[0] != ns:
        return None
    if len(parts) > 1:
        if not parts[1]:
            # "ns:" and "ns::arg" are malformed: reject empty action segments.
            return None
        action: str | None = parts[1]
    else:
        action = None
    arg = parts[2] if len(parts) > 2 and parts[2] else None
    return ActionRef(ns=ns, action=action, arg=arg)


def short_id(value: str, length: int = 8) -> str:
    """Stable short token for ``value`` (hex prefix of its SHA-1)."""
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:length]


class ShortIds:
    """Bidirectional map value ↔ short token for long callback arguments.

    ``remember`` registers the values currently on screen; ``resolve`` returns
    None for tokens that are no longer known (stale keyboard), which callers
    turn into a user-safe "lista desactualizada" answer.
    """

    __slots__ = ("_by_token",)

    def __init__(self) -> None:
        self._by_token: dict[str, str] = {}

    def token(self, value: str) -> str:
        tok = short_id(value)
        self._by_token[tok] = value
        return tok

    def remember(self, values: Iterable[str]) -> tuple[str, ...]:
        """Replace the known values with the ones currently on screen."""
        tokens: list[str] = []
        by_token: dict[str, str] = {}
        for value in values:
            tok = short_id(value)
            by_token[tok] = value
            tokens.append(tok)
        self._by_token = by_token
        return tuple(tokens)

    def resolve(self, token: str | None) -> str | None:
        if token is None:
            return None
        return self._by_token.get(token)

    def clear(self) -> None:
        self._by_token.clear()


__all__ = [
    "CALLBACK_DATA_MAX_BYTES",
    "GLOBAL_SCREEN",
    "RESERVED_PREFIX",
    "ActionRef",
    "CallbackDataError",
    "CallbackRef",
    "ShortIds",
    "decode",
    "decode_action",
    "encode",
    "encode_action",
    "short_id",
]
