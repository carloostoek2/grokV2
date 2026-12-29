"""Shared button labels (user copy, Spanish) for menus and action buttons.

One place for navigation/transactional labels so "Volver", "Cerrar",
"Cancelar"... read the same across the whole bot.
"""

from __future__ import annotations

BACK = "← Volver"
CLOSE = "✖ Cerrar"
INPUT_CANCEL = "← Cancelar"
CONFIRM = "Confirmar"
CANCEL = "Cancelar"
CONFIRM_YES = "✔ Sí, confirmar"
REGEN = "Regenerar"
REFINE = "✨ Refinar"
REFINE_SKIP = "⏭ Continuar"
REFINING = "Refinando…"

SELECTED_PREFIX = "✅ "
SUBMENU_SUFFIX = " ▸"
SECTION_OPEN = " ▾"
SECTION_CLOSED = " ▸"
TAB_ACTIVE = "• {label} •"
PAGE_PREV = "«"
PAGE_NEXT = "»"
PAGE_INDICATOR = "{page}/{total}"
BREADCRUMB_SEP = " › "

TOGGLE_ON = "activado"
TOGGLE_OFF = "desactivado"

# Default answers of the framework (user-safe).
INVALID = "Opción inválida."
STALE = "Esta pantalla ya no está activa. Abre el menú de nuevo."
ALREADY_ACTIVE = "Ya está activa esa opción."
ERROR = "No se pudo completar la acción. Intenta de nuevo."
CANCEL_COMMAND = "/cancelar"
