"""Sub-panel de familias dentro de `/listas` (sobre :data:`LISTAS_MENU`).

Una familia restringe cada lista referenciada a un subconjunto coherente de
valores para que el batch no mezcle opciones incompatibles. Aquí viven:

* ``families`` — lista de familias con marca en la activa + crear.
* ``fam_view`` — detalle, activar/desactivar, reemplazar JSON y eliminar (con
  confirmación).
* ``fam_new_name`` / ``fam_new_json`` — creación en 2 pasos pegando JSON.
* ``fam_edit_json`` — reemplazo de JSON de una familia existente.

Las pantallas se registran en :data:`LISTAS_MENU` (importado desde
``listas_cmd.register_listas``).
"""

from __future__ import annotations

import json

from grokbot.domain.families import Family, family_to_record
from grokbot.telegram.handlers.listas_menu import (
    LISTAS_MENU,
    LIST_LABELS,
    esc,
    slugify_package_name,
    truncate,
)
from grokbot.telegram.menu import MenuContext, Outcome, View


def _families_text(families: dict[str, Family], active: str | None) -> str:
    lines = []
    if active:
        lines.append(f"Activa: <b>{esc(active)}</b>\n")
    else:
        lines.append("Activa: <i>ninguna</i>\n")
    if not families:
        lines.append("<i>No hay familias creadas.</i>\n")
    for family_id, family in families.items():
        mark = " ✅" if family_id == active else ""
        lines.append(f"• <b>{esc(family.label)}</b> (<code>{esc(family_id)}</code>){mark}")
    lines.append(
        "\n<i>Una familia limita los valores permitidos por campo para que las "
        "combinaciones sean coherentes (p. ej. un selfie no camina por la calle).</i>"
    )
    return "\n".join(lines)


def _family_view_text(family: Family, active: str | None) -> str:
    lines = [f"<b>👪 {esc(family.label)}</b> (<code>{esc(family.id)}</code>)", ""]
    if family.description:
        lines.append(esc(family.description))
        lines.append("")
    lines.append("✅ Activa" if family.id == active else "Inactiva")
    if family.pools:
        lines.append("\n<b>Valores permitidos:</b>")
        for field, values in family.pools.items():
            label = esc(LIST_LABELS.get(field, field))
            shown = ", ".join(esc(truncate(value, 40)) for value in values[:6])
            extra = f" … (+{len(values) - 6})" if len(values) > 6 else ""
            lines.append(f"• <b>{label}</b> ({len(values)}): {shown}{extra}")
    else:
        lines.append("\n<i>Sin restricciones: usa todas las listas.</i>")
    if family.avoid:
        lines.append("\n<b>Vetados:</b>")
        for field, values in family.avoid.items():
            label = esc(LIST_LABELS.get(field, field))
            shown = ", ".join(esc(value) for value in values[:6])
            extra = f" … (+{len(values) - 6})" if len(values) > 6 else ""
            lines.append(f"• <b>{label}</b>: {shown}{extra}")
    return "\n".join(lines)


def _active_family_id(ctx: MenuContext) -> str | None:
    fid = ctx.data.get("fam_id")
    return fid if isinstance(fid, str) and fid else None


def _family_exists(ctx: MenuContext, fid: str | None) -> bool:
    return bool(fid) and ctx.deps.manage_lists.get_family(fid) is not None


# --------------------------------------------------------------------------- #
# Lista y detalle
# --------------------------------------------------------------------------- #
@LISTAS_MENU.screen("families", parent="home", title="Familias")
async def families_screen(ctx: MenuContext) -> View:
    families = ctx.deps.manage_lists.list_families()
    active = ctx.deps.manage_lists.active_family_name()
    kb = ctx.keyboard()
    for family_id, family in families.items():
        mark = " ✅" if family_id == active else ""
        kb.submenu(f"👪 {family.label}{mark}", to="fam_view", arg=family_id)
    kb.submenu("➕ Nueva familia", to="fam_new_name")
    return View(_families_text(families, active), kb)


@LISTAS_MENU.screen(
    "fam_view",
    parent="families",
    title=lambda ctx: (
        (fam.label if (fam := ctx.deps.manage_lists.get_family(ctx.param("id") or "")) else None)
        or "Familia"
    ),
    param="id",
    when=lambda ctx: _family_exists(ctx, ctx.param("id")),
)
async def fam_view_screen(ctx: MenuContext) -> View:
    family_id = ctx.param("id") or ""
    family = ctx.deps.manage_lists.get_family(family_id)
    if family is None:
        return View("<b>👪 Familia no encontrada.</b>")
    ctx.data["fam_id"] = family.id
    active = ctx.deps.manage_lists.active_family_name()
    kb = ctx.keyboard()
    if active == family.id:
        kb.button("✖ Desactivar", "off")
    else:
        kb.button("✔ Activar", "on")
    kb.row(
        kb.nav_btn("✏️ Reemplazar JSON", "fam_edit_json"),
        kb.btn("🗑 Eliminar", "del_ask"),
    )
    return View(_family_view_text(family, active), kb)


@LISTAS_MENU.action("fam_view", "on")
async def activate_family(ctx: MenuContext) -> Outcome:
    family_id = _active_family_id(ctx)
    family = ctx.deps.manage_lists.get_family(family_id) if family_id else None
    if family is None:
        return Outcome.invalid("Familia no encontrada.")
    ok, err = ctx.deps.manage_lists.activate_family(family.id)
    if not ok:
        return Outcome.invalid(err or "No se pudo activar la familia.")
    return Outcome.refresh(f"✅ Familia activada: {family.label}")


@LISTAS_MENU.action("fam_view", "off")
async def deactivate_family(ctx: MenuContext) -> Outcome:
    ctx.deps.manage_lists.activate_family(None)
    return Outcome.back("Familia desactivada.", to="families")


@LISTAS_MENU.action("fam_view", "del_ask")
async def ask_delete_family(ctx: MenuContext) -> Outcome:
    family_id = _active_family_id(ctx)
    if not family_id:
        return Outcome.invalid("Familia no encontrada.")
    if ctx.deps.manage_lists.active_family_name() == family_id:
        return Outcome.invalid("La familia activa no se puede eliminar. Desactívala primero.")
    return Outcome.confirm(
        f"¿Eliminar la familia <b>{esc(family_id)}</b>?",
        action="del_do",
    )


@LISTAS_MENU.action("fam_view", "del_do")
async def delete_family_confirmed(ctx: MenuContext) -> Outcome:
    family_id = _active_family_id(ctx)
    if not family_id:
        return Outcome.invalid("Familia no encontrada.")
    if ctx.deps.manage_lists.active_family_name() == family_id:
        return Outcome.invalid("La familia activa no se puede eliminar. Desactívala primero.")
    if not ctx.deps.manage_lists.delete_family(family_id):
        return Outcome.invalid("No se pudo eliminar la familia.")
    return Outcome.back(f"Eliminada: {family_id}", to="families")


# --------------------------------------------------------------------------- #
# Crear y reemplazar por JSON
# --------------------------------------------------------------------------- #
@LISTAS_MENU.screen("fam_new_name", parent="families", title="Nueva familia")
async def fam_new_name_screen(ctx: MenuContext) -> View:
    return View(
        "➕ <b>Nueva familia</b>\n\n"
        "Envía el <b>identificador</b> de la familia (ej. <i>mirror</i>). "
        "Se usa en <b>/variables N mirror</b>.\n"
        "Escribe /cancelar para volver."
    )


@LISTAS_MENU.on_text("fam_new_name")
async def on_fam_name_text(ctx: MenuContext, text: str) -> Outcome:
    # Keep callback_data under Telegram's 64-byte cap (var:fam_view:~open:<id>).
    slug = slugify_package_name(text)[:40]
    if not slug:
        return Outcome.invalid("El identificador no es válido. Usa letras, números o espacios.")
    if ctx.deps.manage_lists.get_family(slug) is not None:
        return Outcome.invalid(
            "Ya existe una familia con ese identificador. "
            "Usa «Reemplazar JSON» para editarla."
        )
    ctx.data["fam_new_id"] = slug
    return Outcome.go("fam_new_json")


@LISTAS_MENU.screen(
    "fam_new_json",
    parent="families",
    title="JSON de familia",
    when=lambda ctx: bool(ctx.data.get("fam_new_id")),
)
async def fam_new_json_screen(ctx: MenuContext) -> View:
    return View(
        "Ahora envía el <b>JSON</b> de la familia:\n\n"
        '<code>{ "label": "Mirror / Selfie", "description": "...", '
        '"pools": { "poses": ["..."], "camera": ["..."] }, '
        '"avoid": { "actions": ["..."] } }</code>\n\n'
        "Los campos y valores deben existir en las listas activas. "
        "También acepta <code>preferred</code> en lugar de <code>pools</code>.\n"
        "Escribe /cancelar para volver."
    )


@LISTAS_MENU.on_text("fam_new_json")
async def on_fam_new_json_text(ctx: MenuContext, text: str) -> Outcome:
    family_id = ctx.data.get("fam_new_id")
    if not isinstance(family_id, str) or not family_id:
        return Outcome.go("families", "Sesión desactualizada.")
    return _save_family_json(ctx, family_id, text, activate=True)


@LISTAS_MENU.screen(
    "fam_edit_json",
    parent="fam_view",
    title="Reemplazar JSON",
    when=lambda ctx: _family_exists(ctx, _active_family_id(ctx)),
)
async def fam_edit_json_screen(ctx: MenuContext) -> View:
    family_id = _active_family_id(ctx) or ""
    family = ctx.deps.manage_lists.get_family(family_id)
    if family is None:
        return View("<b>👪 Familia no encontrada.</b>")
    current = json.dumps(family_to_record(family), ensure_ascii=False)
    return View(
        f"✏️ <b>Reemplazar {esc(family.label)}</b>\n\n"
        f"Actual: <code>{esc(truncate(current, 600))}</code>\n\n"
        "Envía el JSON nuevo (o /cancelar para volver):"
    )


@LISTAS_MENU.on_text("fam_edit_json")
async def on_fam_edit_json_text(ctx: MenuContext, text: str) -> Outcome:
    family_id = _active_family_id(ctx)
    if not family_id:
        return Outcome.go("families", "Sesión desactualizada.")
    return _save_family_json(ctx, family_id, text, activate=False)


def _save_family_json(ctx: MenuContext, family_id: str, text: str, *, activate: bool) -> Outcome:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return Outcome.invalid("JSON inválido. Revisa el formato e inténtalo de nuevo.")
    if not isinstance(payload, dict):
        return Outcome.invalid("El JSON debe ser un objeto.")
    ok, err = ctx.deps.manage_lists.save_family(family_id, payload)
    if not ok:
        return Outcome.invalid(f"No se pudo guardar la familia: {esc(str(err))}")
    if activate:
        ctx.deps.manage_lists.activate_family(family_id)
    family = ctx.deps.manage_lists.get_family(family_id)
    if family is None:
        return Outcome.go("families", "Sesión desactualizada.")
    suffix = "guardada y activada" if activate else "actualizada"
    return Outcome.go(
        "fam_view",
        f"✅ Familia {family.label} {suffix}.",
        params={"id": family_id},
    )


__all__ = ["_families_text", "_family_view_text"]
