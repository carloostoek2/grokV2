"""Shared menu instance and helpers for the ``/listas`` admin panel.

The :data:`LISTAS_MENU` instance lives here so ``listas_cmd`` (lists, template,
packages) and ``familias_cmd`` (families) can declare their screens without
circular imports. ``listas_cmd.register_listas`` imports ``familias_cmd`` and
registers the menu once.

Tree::

    home ─┬─ lists ── list ─┬─ list_add (texto)
          │                 ├─ list_edit_pick (paginado) ── list_edit (texto)
          │                 └─ list_del_pick (paginado + confirmar)
          ├─ families ── fam_view ─┬─ fam_edit_json (texto)
          │             └── fam_new_name (texto) ── fam_new_json (texto)
          ├─ packages ── pack_view ── pack_list
          │             └── pack_new_name (texto) ── pack_new_json (texto)
          └─ tmpl (texto)
"""

from __future__ import annotations

import html
import re

from grokbot.domain.variables import normalize_items
from grokbot.telegram.menu import Menu, admin_only, private_only

DENY_PRIVATE_TEXT = "La administración de variables solo está disponible en chats privados."
DENY_ADMIN_TEXT = "No tienes permiso para administrar las variables."
STALE_TEXT = "Esta pantalla ya no está activa. Usa /listas para empezar de nuevo."
CLOSE_TEXT = "Panel de variables cerrado."

LIST_LABELS = {
    "poses": "Poses",
    "angles": "Ángulos",
    "actions": "Acciones",
}

LISTAS_MENU = Menu(
    "var",
    title="🎛 Listas",
    entry="home",
    guards=(private_only(DENY_PRIVATE_TEXT), admin_only(DENY_ADMIN_TEXT)),
    stale_text=STALE_TEXT,
    close_text=CLOSE_TEXT,
)


def esc(text: str) -> str:
    return html.escape(str(text), quote=False)


def truncate(text: str, limit: int) -> str:
    """Truncate to ``limit`` replacing newlines with spaces."""
    text = str(text).replace("\n", " ")
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def pluralized(count: int) -> str:
    return "s" if count != 1 else "n"


def slugify_package_name(name: str) -> str:
    """Slugify mirrored from ``json_variables_repo._slugify``."""
    return re.sub(r"\W+", "_", name.strip().lower()).strip("_")


def package_lists(payload: dict) -> dict[str, list[str]]:
    """Lists from a package payload (``lists`` or legacy ``fields``)."""
    raw = payload.get("lists")
    if not isinstance(raw, dict):
        raw = payload.get("fields")
    if not isinstance(raw, dict):
        return {}
    return {str(field): normalize_items(items) for field, items in raw.items()}


__all__ = [
    "CLOSE_TEXT",
    "DENY_ADMIN_TEXT",
    "DENY_PRIVATE_TEXT",
    "LISTAS_MENU",
    "LIST_LABELS",
    "STALE_TEXT",
    "esc",
    "package_lists",
    "pluralized",
    "slugify_package_name",
    "truncate",
]
