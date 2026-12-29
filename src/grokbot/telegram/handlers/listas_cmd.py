"""Panel admin `/listas` sobre el framework de menús (`telegram/menu/`).

Árbol y helpers compartidos en :mod:`listas_menu`. Aquí viven:

* ``home`` — resumen (listas, familia activa, paquete activo, plantilla) y
  cuatro accesos: **📋 Listas**, **👪 Familias** (``familias_cmd``),
  **📦 Paquetes** y **✏️ Plantilla**.
* ``lists`` / ``list`` — selector de listas y vista de ítems (añadir/editar/
  eliminar). Los pickers de edición y borrado usan paginación (adiós corte en
  90) y eliminar pide confirmación.
* ``tmpl`` — entrada de texto (o caption de foto) para la plantilla.
* ``packages`` / ``pack_view`` / ``pack_list`` — paquetes persistidos (ver
  ítems por campo, exportar JSON, activar, eliminar con confirmación).
* ``pack_new_name`` / ``pack_new_json`` — creación en 2 pasos pegando JSON.

Autorización (privado + admin) y panel viejo los resuelve el framework.
"""

from __future__ import annotations

import json
from functools import partial

from aiogram import Dispatcher, types
from aiogram.filters import Command

from grokbot.telegram.deps import BotDeps
from grokbot.telegram.handlers.listas_menu import (
    LISTAS_MENU,
    LIST_LABELS,
    esc,
    package_lists,
    pluralized,
    slugify_package_name,
    truncate,
)
from grokbot.telegram.menu import Int, MenuContext, OneOf, Outcome, View

# Ítems visibles en la pantalla de lista (límite de texto de Telegram).
LIST_DISPLAY_MAX = 30
# Ítems por página en los pickers de editar/eliminar.
PICKER_PAGE_SIZE = 10
# Presupuesto de caracteres del cuerpo al listar ítems de un paquete.
PACKAGE_ITEMS_TEXT_MAX = 3500


# --------------------------------------------------------------------------- #
# Copy
# --------------------------------------------------------------------------- #
def _menu_text(
    lists: dict[str, list[str]],
    template: str,
    families: dict | None = None,
    active_family: str | None = None,
    active_package: str | None = None,
) -> str:
    lines = [
        "Se usan en <b>/variables N [familia]</b> para editar imágenes "
        "combinando una opción aleatoria de cada lista.\n",
    ]
    for name, items in lists.items():
        count = len(items)
        label = LIST_LABELS.get(name, name)
        lines.append(f"• <b>{label}</b>: {count} opcione{pluralized(count)}")
    families = families or {}
    active_fam = esc(active_family) if active_family else "ninguna"
    lines.append(f"\n👪 <b>Familias:</b> {len(families)} · activa: <b>{active_fam}</b>")
    if active_package:
        lines.append(f"📦 <b>Paquete activo:</b> <b>{esc(active_package)}</b>")
    lines.append(f"\n<b>Plantilla:</b> <code>{esc(truncate(template, 80))}</code>")
    lines.append("\n<i>Placeholders: {pose}, {angle}, {action}.</i>")
    return "\n".join(lines)


def _list_text(name: str, items: list[str]) -> str:
    label = LIST_LABELS.get(name, name)
    count = len(items)
    lines = [f"<b>📌 {label}</b> — {count} opcione{pluralized(count)}\n"]
    if not items:
        lines.append("<i>La lista está vacía.</i>")
    shown = items[:LIST_DISPLAY_MAX]
    for i, item in enumerate(shown, 1):
        lines.append(f"{i}. {esc(truncate(item, 80))}")
    hidden = len(items) - len(shown)
    if hidden > 0:
        lines.append(f"\n<i>… y {hidden} más (usa Editar/Eliminar para verlas).</i>")
    return "\n".join(lines)


def _packages_text(packages: list[str], active: str | None) -> str:
    lines = []
    if active:
        lines.append(f"Activo: <b>{esc(active)}</b>\n")
    else:
        lines.append("Activo: <i>personalizado (editado a mano)</i>\n")
    if not packages:
        lines.append("<i>No hay paquetes guardados todavía.</i>\n")
    lines.append(
        "Cada paquete es un conjunto de listas + plantilla. Toca uno para ver "
        "sus ítems, activarlo o exportarlo, o crea uno pegando su JSON."
    )
    return "\n".join(lines)


def _package_view_text(payload: dict) -> str:
    slug = str(payload.get("name") or payload.get("slug") or "?")
    lists = package_lists(payload)
    template = payload.get("template") or ""
    lines = [f"<b>📦 {esc(slug)}</b>", ""]
    for field, items in lists.items():
        label = LIST_LABELS.get(field, field)
        count = len(items)
        lines.append(
            f"• <b>{label}</b> (<code>{esc(str(field))}</code>): "
            f"{count} opcione{pluralized(count)}"
        )
    families = payload.get("families") or {}
    if families:
        active = payload.get("family")
        lines.append("\n<b>Familias:</b>")
        for family_id, entry in families.items():
            label = entry.get("label") if isinstance(entry, dict) else family_id
            mark = " ✅" if family_id == active else ""
            lines.append(
                f"• <b>{esc(str(label))}</b> (<code>{esc(str(family_id))}</code>){mark}"
            )
    lines.append(f"\n<b>Plantilla:</b> <code>{esc(truncate(template, 200))}</code>")
    return "\n".join(lines)


def _package_list_text(slug: str, field: str, items: list[str]) -> str:
    label = LIST_LABELS.get(field, field)
    count = len(items)
    lines = [
        f"<b>📦 {esc(slug)} · {esc(label)}</b> — {count} opcione{pluralized(count)}\n"
    ]
    if not items:
        lines.append("<i>La lista está vacía.</i>")
        return "\n".join(lines)
    used = len(lines[0]) + 1
    shown = 0
    for i, item in enumerate(items, 1):
        line = f"{i}. {esc(truncate(item, 100))}"
        if used + len(line) + 1 > PACKAGE_ITEMS_TEXT_MAX:
            break
        lines.append(line)
        used += len(line) + 1
        shown += 1
    hidden = count - shown
    if hidden > 0:
        lines.append(f"\n<i>… y {hidden} más.</i>")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Helpers de sesión / params
# --------------------------------------------------------------------------- #
def _valid_list(ctx: MenuContext, name: str | None) -> bool:
    return isinstance(name, str) and ctx.deps.variables.is_valid_list_name(name)


def _active_list(ctx: MenuContext) -> str | None:
    name = ctx.data.get("list")
    return name if _valid_list(ctx, name) else None


def _active_pack(ctx: MenuContext) -> str | None:
    slug = ctx.data.get("pack_slug_view")
    return slug if isinstance(slug, str) and slug else None


def _has_items(ctx: MenuContext) -> bool:
    name = _active_list(ctx)
    return bool(name and (ctx.deps.manage_lists.get_list(name) or []))


# --------------------------------------------------------------------------- #
# Inicio
# --------------------------------------------------------------------------- #
@LISTAS_MENU.screen("home")
async def home_screen(ctx: MenuContext) -> View:
    lists = ctx.deps.variables.get_lists()
    template = ctx.deps.variables.get_template()
    families = ctx.deps.manage_lists.list_families()
    active_fam = ctx.deps.manage_lists.active_family_name()
    active_pack = ctx.deps.variables.active_package_name()
    kb = ctx.keyboard()
    kb.row(
        kb.nav_btn("📋 Listas", "lists"),
        kb.nav_btn("👪 Familias", "families"),
    )
    kb.row(
        kb.nav_btn("📦 Paquetes", "packages"),
        kb.nav_btn("✏️ Plantilla", "tmpl"),
    )
    return View(_menu_text(lists, template, families, active_fam, active_pack), kb)


# --------------------------------------------------------------------------- #
# Listas (selector + vista + añadir / editar / eliminar)
# --------------------------------------------------------------------------- #
@LISTAS_MENU.screen("lists", parent="home", title="Listas")
async def lists_screen(ctx: MenuContext) -> View:
    lists = ctx.deps.variables.get_lists()
    kb = ctx.keyboard()
    for name, items in lists.items():
        label = LIST_LABELS.get(name, name)
        kb.submenu(f"{label} ({len(items)})", to="list", arg=name)
    return View("Toca una lista para gestionarla.", kb)


@LISTAS_MENU.screen(
    "list",
    parent="lists",
    title=lambda ctx: LIST_LABELS.get(ctx.param("name") or "", ctx.param("name") or "Lista"),
    param="name",
    when=lambda ctx: _valid_list(ctx, ctx.param("name")),
)
async def list_screen(ctx: MenuContext) -> View:
    name = ctx.param("name") or ""
    ctx.data["list"] = name
    items = ctx.deps.manage_lists.get_list(name) or []
    kb = ctx.keyboard()
    kb.row(
        kb.nav_btn("➕ Añadir", "list_add"),
        kb.nav_btn("✏️ Editar", "list_edit_pick") if items else None,
    )
    kb.button("🗑 Eliminar", "del_open", visible=bool(items))
    return View(_list_text(name, items), kb)


@LISTAS_MENU.action("list", "del_open")
async def open_del_pick(ctx: MenuContext) -> Outcome:
    if not _has_items(ctx):
        return Outcome.invalid("La lista está vacía. Añade elementos primero.")
    return Outcome.go("list_del_pick")


@LISTAS_MENU.screen(
    "list_add",
    parent="list",
    title="Añadir",
    when=lambda ctx: _active_list(ctx) is not None,
)
async def list_add_screen(ctx: MenuContext) -> View:
    name = _active_list(ctx) or ""
    label = LIST_LABELS.get(name, name)
    return View(
        f"➕ <b>Añadir a {label}</b>\n\n"
        "Envía el nuevo elemento de la lista. Un elemento por mensaje.\n"
        "Escribe /cancelar para volver."
    )


@LISTAS_MENU.on_text("list_add")
async def on_add_text(ctx: MenuContext, text: str) -> Outcome:
    name = _active_list(ctx)
    if name is None:
        return Outcome.go("lists", "Sesión desactualizada.")
    err = ctx.deps.manage_lists.validate_item(text)
    if err:
        return Outcome.invalid(err)
    if not ctx.deps.manage_lists.add_item(name, text):
        return Outcome.invalid("Ese elemento ya existe en la lista.")
    return Outcome.back("Elemento añadido.", to="list")


@LISTAS_MENU.screen(
    "list_edit_pick",
    parent="list",
    title="Editar",
    when=lambda ctx: _has_items(ctx),
)
async def list_edit_pick_screen(ctx: MenuContext) -> View:
    name = _active_list(ctx) or ""
    label = LIST_LABELS.get(name, name)
    items = ctx.deps.manage_lists.get_list(name) or []
    kb = ctx.keyboard()
    kb.paginate(
        "items",
        items,
        page_size=PICKER_PAGE_SIZE,
        render=lambda item, i: kb.btn(f"{i + 1}. {truncate(item, 40)}", "pick", i),
    )
    return View(f"<b>Editar {label}</b>\n\nToca el elemento:", kb)


@LISTAS_MENU.action("list_edit_pick", "pick", arg=Int(min=0))
async def pick_item_to_edit(ctx: MenuContext, index: int) -> Outcome:
    name = _active_list(ctx)
    items = ctx.deps.manage_lists.get_list(name) if name else None
    if not items or not 0 <= index < len(items):
        return Outcome.invalid("El elemento ya no existe.")
    ctx.data["edit_index"] = index
    return Outcome.go("list_edit")


@LISTAS_MENU.screen(
    "list_edit",
    parent="list",
    title="Editar texto",
    when=lambda ctx: _active_list(ctx) is not None and isinstance(ctx.data.get("edit_index"), int),
)
async def list_edit_screen(ctx: MenuContext) -> View:
    name = _active_list(ctx) or ""
    index = int(ctx.data.get("edit_index", 0))
    items = ctx.deps.manage_lists.get_list(name) or []
    label = LIST_LABELS.get(name, name)
    current = items[index] if 0 <= index < len(items) else ""
    return View(
        f"✏️ <b>Editar {label}</b> — elemento {index + 1}\n\n"
        f"Actual: {esc(truncate(current, 120))}\n\n"
        "Envía el nuevo texto (o /cancelar para volver):"
    )


@LISTAS_MENU.on_text("list_edit")
async def on_edit_text(ctx: MenuContext, text: str) -> Outcome:
    name = _active_list(ctx)
    index = ctx.data.get("edit_index")
    if name is None or not isinstance(index, int):
        return Outcome.go("lists", "Sesión desactualizada.")
    err = ctx.deps.manage_lists.validate_item(text)
    if err:
        return Outcome.invalid(err)
    if not ctx.deps.manage_lists.update_item(name, index, text):
        return Outcome.invalid("No se pudo editar (¿elemento eliminado o duplicado?).")
    return Outcome.back("Elemento actualizado.", to="list")


@LISTAS_MENU.screen(
    "list_del_pick",
    parent="list",
    title="Eliminar",
    when=lambda ctx: _has_items(ctx),
)
async def list_del_pick_screen(ctx: MenuContext) -> View:
    name = _active_list(ctx) or ""
    label = LIST_LABELS.get(name, name)
    items = ctx.deps.manage_lists.get_list(name) or []
    kb = ctx.keyboard()
    kb.paginate(
        "items",
        items,
        page_size=PICKER_PAGE_SIZE,
        render=lambda item, i: kb.btn(f"{i + 1}. {truncate(item, 40)}", "ask", i),
    )
    return View(f"<b>Eliminar de {label}</b>\n\nToca el elemento:", kb)


@LISTAS_MENU.action("list_del_pick", "ask", arg=Int(min=0))
async def ask_delete_item(ctx: MenuContext, index: int) -> Outcome:
    name = _active_list(ctx)
    items = ctx.deps.manage_lists.get_list(name) if name else None
    if not items or not 0 <= index < len(items):
        return Outcome.invalid("El elemento ya no existe.")
    return Outcome.confirm(
        f"¿Eliminar elemento {index + 1}?\n\n<i>{esc(truncate(items[index], 120))}</i>",
        action="del_do",
        arg=index,
    )


@LISTAS_MENU.action("list_del_pick", "del_do", arg=Int(min=0))
async def delete_item_confirmed(ctx: MenuContext, index: int) -> Outcome:
    name = _active_list(ctx)
    items = ctx.deps.manage_lists.get_list(name) if name else None
    if not items or not 0 <= index < len(items):
        return Outcome.invalid("El elemento ya no existe.")
    removed = items[index]
    ctx.deps.manage_lists.delete_item(name, index)
    return Outcome.back(f"Eliminado: {truncate(removed, 40)}", to="list")


# --------------------------------------------------------------------------- #
# Plantilla
# --------------------------------------------------------------------------- #
@LISTAS_MENU.screen("tmpl", parent="home", title="Plantilla")
async def tmpl_screen(ctx: MenuContext) -> View:
    template = ctx.deps.variables.get_template()
    return View(
        "✏️ <b>Plantilla del prompt</b>\n\n"
        "Usa los placeholders <code>{pose}</code>, "
        "<code>{angle}</code> y <code>{action}</code> para insertar las "
        "opciones aleatorias.\n\n"
        f"Actual: <code>{esc(truncate(template, 200))}</code>\n\n"
        "Envía la nueva plantilla (o /cancelar para volver):"
    )


@LISTAS_MENU.on_text("tmpl")
async def on_template_text(ctx: MenuContext, text: str) -> Outcome:
    if len(text) < 3:
        return Outcome.invalid("La plantilla es demasiado corta.")
    if not ctx.deps.manage_lists.set_template(text):
        return Outcome.invalid("No se pudo guardar la plantilla.")
    return Outcome.back("Plantilla actualizada.", to="home")


# --------------------------------------------------------------------------- #
# Paquetes (ver / ítems / exportar / activar / eliminar / crear)
# --------------------------------------------------------------------------- #
@LISTAS_MENU.screen("packages", parent="home", title="Paquetes")
async def packages_screen(ctx: MenuContext) -> View:
    packages = ctx.deps.variables.list_packages()
    active = ctx.deps.variables.active_package_name()
    kb = ctx.keyboard()
    for slug in packages:
        mark = " ✅" if slug == active else ""
        kb.submenu(f"📦 {slug}{mark}", to="pack_view", arg=slug)
    kb.submenu("➕ Crear paquete", to="pack_new_name")
    return View(_packages_text(packages, active), kb)


@LISTAS_MENU.screen(
    "pack_view",
    parent="packages",
    title=lambda ctx: ctx.param("slug") or "Paquete",
    param="slug",
    when=lambda ctx: bool(ctx.param("slug")) and ctx.deps.variables.package_exists(ctx.param("slug") or ""),
)
async def pack_view_screen(ctx: MenuContext) -> View:
    slug = ctx.param("slug") or ""
    ctx.data["pack_slug_view"] = slug
    payload = ctx.deps.variables.load_package(slug)
    if payload is None:
        return View("<b>📦 Paquete no encontrado.</b>")
    payload.setdefault("name", slug)
    active = ctx.deps.variables.active_package_name()
    lists = package_lists(payload)
    text = _package_view_text(payload)
    if active == slug:
        text += "\n<i>✅ Este paquete está activo.</i>"
    kb = ctx.keyboard()
    for index, (field, items) in enumerate(lists.items()):
        kb.submenu(f"👁 {truncate(field, 40)} ({len(items)})", to="pack_list", arg=index)
    kb.button("⬇️ Exportar JSON", "export")
    kb.button("✔ Activar", "activate", visible=active != slug)
    kb.button("🗑 Eliminar", "del_ask")
    return View(text, kb)


@LISTAS_MENU.action("pack_view", "export")
async def export_package(ctx: MenuContext) -> Outcome:
    slug = _active_pack(ctx)
    document = ctx.deps.manage_lists.package_export(slug) if slug else None
    if document is None:
        return Outcome.invalid("Paquete no encontrado.")
    await ctx.ui.send_document(
        document,
        filename=f"{slug}.json",
        caption=f"📦 Paquete <b>{esc(slug)}</b>",
    )
    return Outcome.noop("Paquete exportado.")


@LISTAS_MENU.action("pack_view", "activate")
async def activate_package(ctx: MenuContext) -> Outcome:
    slug = _active_pack(ctx)
    if not slug or not ctx.deps.variables.activate_package(slug):
        return Outcome.invalid("No se pudo activar el paquete.")
    return Outcome.refresh(f"✅ Paquete activado: {slug}")


@LISTAS_MENU.action("pack_view", "del_ask")
async def ask_delete_package(ctx: MenuContext) -> Outcome:
    slug = _active_pack(ctx)
    if not slug:
        return Outcome.invalid("Paquete no encontrado.")
    if ctx.deps.variables.active_package_name() == slug:
        return Outcome.invalid("El paquete activo no se puede eliminar.")
    return Outcome.confirm(
        f"¿Eliminar el paquete <b>{esc(slug)}</b>?",
        action="del_do",
    )


@LISTAS_MENU.action("pack_view", "del_do")
async def delete_package_confirmed(ctx: MenuContext) -> Outcome:
    slug = _active_pack(ctx)
    if not slug:
        return Outcome.invalid("Paquete no encontrado.")
    if ctx.deps.variables.active_package_name() == slug:
        return Outcome.invalid("El paquete activo no se puede eliminar.")
    if not ctx.deps.variables.delete_package(slug):
        return Outcome.invalid("No se pudo eliminar el paquete.")
    return Outcome.back(f"Eliminado: {slug}", to="packages")


@LISTAS_MENU.screen(
    "pack_list",
    parent="pack_view",
    title="Ítems",
    param="index",
    when=lambda ctx: _active_pack(ctx) is not None and ctx.deps.variables.package_exists(_active_pack(ctx) or ""),
)
async def pack_list_screen(ctx: MenuContext) -> View:
    slug = _active_pack(ctx) or ""
    payload = ctx.deps.variables.load_package(slug)
    if payload is None:
        return View("<b>📦 Paquete no encontrado.</b>")
    raw_index = ctx.param("index") or ""
    try:
        index = int(raw_index)
    except ValueError:
        return View("<b>📦 Campo no válido.</b>")
    fields = list(package_lists(payload).items())
    if not 0 <= index < len(fields):
        return View("<b>📦 Ese campo ya no existe en el paquete.</b>")
    field, items = fields[index]
    return View(_package_list_text(slug, field, items))


@LISTAS_MENU.screen("pack_new_name", parent="packages", title="Nuevo paquete")
async def pack_new_name_screen(ctx: MenuContext) -> View:
    return View(
        "➕ <b>Crear paquete</b>\n\n"
        "Envía el <b>nombre</b> del paquete (ej. <i>2b_outfits</i>).\n"
        "Escribe /cancelar para volver."
    )


@LISTAS_MENU.on_text("pack_new_name")
async def on_pack_name_text(ctx: MenuContext, text: str) -> Outcome:
    slug = slugify_package_name(text)
    if not slug:
        return Outcome.invalid("El nombre no es válido. Usa letras, números o espacios.")
    ctx.data["pack_name"] = text
    ctx.data["pack_slug"] = slug
    return Outcome.go("pack_new_json")


@LISTAS_MENU.screen(
    "pack_new_json",
    parent="packages",
    title="JSON del paquete",
    when=lambda ctx: bool(ctx.data.get("pack_name")) and bool(ctx.data.get("pack_slug")),
)
async def pack_new_json_screen(ctx: MenuContext) -> View:
    return View(
        "Ahora envía el <b>JSON</b> del paquete:\n\n"
        '<code>{ "lists": { "poses": [...], "angles": [...], "actions": [...] }, '
        '"template": "..." }</code>\n\n'
        "También acepta <code>fields</code> en lugar de <code>lists</code>.\n"
        "Escribe /cancelar para volver."
    )


@LISTAS_MENU.on_text("pack_new_json")
async def on_pack_json_text(ctx: MenuContext, text: str) -> Outcome:
    name = ctx.data.get("pack_name")
    slug = ctx.data.get("pack_slug")
    if not name or not slug:
        return Outcome.go("packages", "Sesión desactualizada.")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return Outcome.invalid("JSON inválido. Revisa el formato e inténtalo de nuevo.")
    ok, err = ctx.deps.variables.save_package(name, payload)
    if not ok:
        return Outcome.invalid(f"No se pudo guardar el paquete: {esc(str(err))}")
    ctx.deps.variables.activate_package(name)
    return Outcome.go("home", f"✅ Paquete {slug} creado y activado.")


# --------------------------------------------------------------------------- #
# Comando y registro
# --------------------------------------------------------------------------- #
async def cmd_listas(message: types.Message, deps: BotDeps) -> None:
    await LISTAS_MENU.open_from(message, deps)


def register_listas(dp: Dispatcher, deps: BotDeps) -> None:
    """Registra `/listas` y el menú ``var`` (callbacks + entradas de texto).

    Importa ``familias_cmd`` para que sus pantallas queden registradas en
    :data:`LISTAS_MENU` antes de validar el árbol.
    """
    from grokbot.telegram.handlers import familias_cmd  # noqa: F401

    dp.message.register(partial(cmd_listas, deps=deps), Command("listas"))
    LISTAS_MENU.register(dp, deps)


__all__ = [
    "LIST_DISPLAY_MAX",
    "PICKER_PAGE_SIZE",
    "_list_text",
    "_menu_text",
    "_package_list_text",
    "_package_view_text",
    "_packages_text",
    "cmd_listas",
    "register_listas",
]
