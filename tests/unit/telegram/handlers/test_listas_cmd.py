"""Tests del menú admin `/listas` sobre el framework `telegram/menu/`.

Árbol: inicio → Listas / Familias / Paquetes / Plantilla. Pickers paginados
(sin corte en 90) y confirmaciones antes de eliminar ítems o paquetes.
0 red / 0 ``unittest.mock``. Fixtures anonimizados.
"""

from __future__ import annotations

from aiogram import Bot

from conftest import (
    CHAT_ID,
    USER_ID,
    FakeVariablesRepo,
    callback_query,
    callback_update,
    flat_callback_data,
    make_deps,
    make_dispatcher,
    make_photo_message,
    message_update,
    text_message,
)

_UID = USER_ID
_CHAT = CHAT_ID
_OTHER = 222222222
_BOT = Bot("42:TEST")
_STALE = "Esta pantalla ya no está activa. Usa /listas para empezar de nuevo."
_DENY_PRIVATE = "La administración de variables solo está disponible en chats privados."
_DENY_ADMIN = "No tienes permiso para administrar las variables."


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
async def _open(deps=None):
    deps = deps if deps is not None else make_deps()
    dp, deps = make_dispatcher(deps)
    await dp.feed_update(_BOT, message_update(text_message("/listas")))
    mid = deps.gateway.calls_by_method("send_message")[-1]["sent"].message_id
    return dp, deps, mid


def _panel(deps) -> dict:
    for call in reversed(deps.gateway.calls):
        if call["method"] in ("send_message", "edit_message_text"):
            return call
    raise AssertionError("sin panel")


def _labels(call) -> list[str]:
    markup = call["reply_markup"]
    return [b.text for row in markup.inline_keyboard for b in row] if markup else []


def _data_for(call, prefix: str) -> str:
    for row in call["reply_markup"].inline_keyboard:
        for b in row:
            if b.text.startswith(prefix):
                return b.callback_data
    raise AssertionError(f"botón {prefix!r} no encontrado en {_labels(call)}")


def _answer(deps) -> dict:
    return deps.gateway.calls_by_method("answer_callback")[-1]


def _sends(deps) -> list[str]:
    return [c["text"] for c in deps.gateway.calls_by_method("send_message")]


async def _tap(dp, deps, mid, data: str, *, user_id: int = _UID, chat_type: str = "private") -> dict:
    await dp.feed_update(
        _BOT, callback_update(callback_query(data, message_id=mid, user_id=user_id, chat_type=chat_type))
    )
    return _answer(deps)


async def _press(dp, deps, mid, prefix: str) -> dict:
    return await _tap(dp, deps, mid, _data_for(_panel(deps), prefix))


async def _say(dp, text: str, *, message_id: int = 50) -> None:
    await dp.feed_update(_BOT, message_update(text_message(text, message_id=message_id)))


def _pack_repo(*, active: str | None = "2b_outfits") -> FakeVariablesRepo:
    return FakeVariablesRepo(
        lists={"poses": ["de pie"], "angles": ["frontal"], "actions": ["sonriendo"]},
        packages={
            "2b_outfits": {
                "name": "2b_outfits",
                "lists": {"poses": ["de pie"], "angles": ["frontal"], "actions": ["sonriendo"]},
                "template": "t {pose}",
            },
            "otro": {
                "name": "otro",
                "lists": {"poses": ["sentada"], "angles": ["perfil"], "actions": ["saltando"]},
                "template": "o {pose}",
            },
        },
        active_package=active,
    )


# --------------------------------------------------------------------------- #
# Guards / inicio / navegación
# --------------------------------------------------------------------------- #
async def test_listas_home_and_guards():
    dp, deps, mid = await _open()
    sent = _panel(deps)
    assert sent["text"].startswith("<b>🎛 Listas</b>")
    assert _labels(sent)[:4] == ["📋 Listas ▸", "👪 Familias ▸", "📦 Paquetes ▸", "✏️ Plantilla ▸"]
    assert flat_callback_data(sent["reply_markup"]) == [
        "var:lists:~open",
        "var:families:~open",
        "var:packages:~open",
        "var:tmpl:~open",
        "var:_:~close",
    ]

    dp_g, deps_g = make_dispatcher(make_deps())
    await dp_g.feed_update(_BOT, message_update(text_message("/listas", chat_type="group")))
    assert _sends(deps_g)[-1] == _DENY_PRIVATE

    dp_na, deps_na = make_dispatcher(make_deps(variables_admin_ids={_OTHER}))
    await dp_na.feed_update(_BOT, message_update(text_message("/listas")))
    assert _sends(deps_na)[-1] == _DENY_ADMIN

    ans = await _tap(dp, deps, mid, "var:lists:~open", chat_type="group")
    assert (ans["text"], ans["show_alert"]) == (_DENY_PRIVATE, True)


async def test_listas_admin_callback_denied_and_allowed():
    deps = make_deps(variables_admin_ids={_OTHER})
    dp, deps, mid = await _open(make_deps(variables_admin_ids={_UID}))
    ans = await _tap(dp, deps, mid, "var:lists:~open", user_id=_OTHER)
    assert (ans["text"], ans["show_alert"]) == (_DENY_ADMIN, True)
    ans = await _tap(dp, deps, mid, "var:lists:~open", user_id=_UID)
    assert ans["show_alert"] is False


async def test_close_and_stale_panel():
    dp, deps, mid = await _open()
    ans = await _tap(dp, deps, mid + 9, "var:lists:~open")
    assert (ans["text"], ans["show_alert"]) == (_STALE, True)
    await _press(dp, deps, mid, "✖ Cerrar")
    assert _panel(deps)["text"] == "Panel de variables cerrado."
    assert _panel(deps)["reply_markup"] is None
    assert (await _tap(dp, deps, mid, "var:lists:~open"))["text"] == _STALE


# --------------------------------------------------------------------------- #
# Listas CRUD + paginación + confirmación
# --------------------------------------------------------------------------- #
async def test_open_list_add_edit_and_cancel():
    dp, deps, mid = await _open()
    await _press(dp, deps, mid, "📋 Listas")
    await _press(dp, deps, mid, "Poses")
    assert "<b>📌 Poses</b>" in _panel(deps)["text"]

    # Añadir: error corto, éxito, error duplicado
    await _press(dp, deps, mid, "➕ Añadir")
    assert deps.menus.awaiting_input(_UID) is not None
    await _say(dp, "a")
    assert "corto" in _sends(deps)[-1].lower()
    await _say(dp, "en cuclillas")
    assert "en cuclillas" in deps.manage_lists.get_list("poses")
    assert deps.menus.awaiting_input(_UID) is None

    await _press(dp, deps, mid, "➕ Añadir")
    await _say(dp, "en cuclillas")
    assert "ya existe" in _sends(deps)[-1].lower()
    await _say(dp, "/cancelar")
    assert deps.menus.awaiting_input(_UID) is None
    assert "<b>📌 Poses</b>" in _panel(deps)["text"]

    # Editar
    await _press(dp, deps, mid, "✏️ Editar")
    await _press(dp, deps, mid, "1. de pie")
    await _say(dp, "sentada")
    assert "no se pudo editar" in _sends(deps)[-1].lower()
    await _say(dp, "de rodillas")
    assert deps.manage_lists.get_list("poses")[0] == "de rodillas"


async def test_delete_item_asks_confirmation():
    dp, deps, mid = await _open()
    await _press(dp, deps, mid, "📋 Listas")
    await _press(dp, deps, mid, "Poses")
    await _press(dp, deps, mid, "🗑 Eliminar")
    await _press(dp, deps, mid, "1. de pie")
    assert "¿Eliminar elemento 1?" in _panel(deps)["text"]
    await _press(dp, deps, mid, "Cancelar")
    assert "de pie" in deps.manage_lists.get_list("poses")
    await _press(dp, deps, mid, "1. de pie")
    ans = await _press(dp, deps, mid, "✔ Sí")
    assert "de pie" not in deps.manage_lists.get_list("poses")
    assert "Eliminado:" in ans["text"]


async def test_list_picker_paginates_past_90_items():
    items = [f"pose_{n:03d}" for n in range(105)]
    repo = FakeVariablesRepo(lists={"poses": items, "angles": ["a"], "actions": ["b"]})
    dp, deps, mid = await _open(make_deps(variables=repo))
    await _press(dp, deps, mid, "📋 Listas")
    await _press(dp, deps, mid, "Poses")
    await _press(dp, deps, mid, "✏️ Editar")
    assert "1/11" in _labels(_panel(deps))
    await _tap(dp, deps, mid, "var:list_edit_pick:~pg:items.10")
    labels = _labels(_panel(deps))
    assert any("pose_104" in lbl for lbl in labels)


# --------------------------------------------------------------------------- #
# Plantilla (incluye foto+caption y no-generación)
# --------------------------------------------------------------------------- #
async def test_template_text_and_validation():
    dp, deps, mid = await _open()
    await _press(dp, deps, mid, "✏️ Plantilla")
    await _say(dp, "ab")
    assert "demasiado corta" in _sends(deps)[-1].lower()
    await _say(dp, "nueva plantilla {pose} {angle} {action}")
    assert deps.variables.get_template() == "nueva plantilla {pose} {angle} {action}"
    assert _panel(deps)["text"].startswith("<b>🎛 Listas</b>")


async def test_template_photo_caption_and_no_caption_do_not_generate():
    deps = make_deps()
    deps.update_config.set_model(_UID, "comfyui")
    deps.update_config.set_comfyui(_UID, model="agil_solo_edit")
    dp, deps, mid = await _open(deps)
    await _press(dp, deps, mid, "✏️ Plantilla")
    assert deps.menus.awaiting_input(_UID) is not None

    # Foto sin caption: no genera
    await dp.feed_update(_BOT, message_update(make_photo_message(caption=None, message_id=60)))
    assert deps.gateway.calls_by_method("send_photo") == []
    assert deps.menus.awaiting_input(_UID) is not None

    # Foto con caption: guarda plantilla sin generar
    await dp.feed_update(
        _BOT,
        message_update(make_photo_message(caption="tpl {pose} {angle} {action}", message_id=61)),
    )
    assert deps.variables.get_template() == "tpl {pose} {angle} {action}"
    assert deps.gateway.calls_by_method("send_photo") == []
    assert deps.menus.awaiting_input(_UID) is None


# --------------------------------------------------------------------------- #
# Paquetes
# --------------------------------------------------------------------------- #
async def test_packages_view_items_export_activate_and_delete():
    dp, deps, mid = await _open(make_deps(variables=_pack_repo()))
    await _press(dp, deps, mid, "📦 Paquetes")
    labels = _labels(_panel(deps))
    assert any("2b_outfits ✅" in lbl for lbl in labels)
    assert any("otro" in lbl for lbl in labels)

    # Ver ítems de un campo sin activar
    await _press(dp, deps, mid, "📦 otro")
    await _press(dp, deps, mid, "👁 poses")
    assert "sentada" in _panel(deps)["text"]
    assert deps.variables.active_package_name() == "2b_outfits"
    await _press(dp, deps, mid, "← Volver")

    # Exportar JSON
    ans = await _press(dp, deps, mid, "⬇️ Exportar JSON")
    assert ans["text"] == "Paquete exportado."
    docs = deps.gateway.calls_by_method("send_document")
    assert len(docs) == 1 and docs[0]["filename"] == "otro.json"

    # Eliminar inactivo pide confirmación
    await _press(dp, deps, mid, "🗑 Eliminar")
    assert "¿Eliminar el paquete <b>otro</b>?" in _panel(deps)["text"]
    await _press(dp, deps, mid, "Cancelar")
    assert deps.variables.package_exists("otro")
    await _press(dp, deps, mid, "🗑 Eliminar")
    await _press(dp, deps, mid, "✔ Sí")
    assert not deps.variables.package_exists("otro")

    # Activo no se puede eliminar
    await _press(dp, deps, mid, "📦 2b_outfits")
    ans = await _press(dp, deps, mid, "🗑 Eliminar")
    assert ans["show_alert"] is True
    assert "activo no se puede eliminar" in ans["text"]


async def test_package_create_from_json_and_cancel():
    dp, deps, mid = await _open(make_deps(variables=_pack_repo(active=None)))
    await _press(dp, deps, mid, "📦 Paquetes")
    await _press(dp, deps, mid, "➕ Crear paquete")
    await _say(dp, "!!!")
    assert "no es válido" in _sends(deps)[-1].lower()
    await _say(dp, "/cancelar")
    assert _panel(deps)["text"].startswith("<b>🎛 Listas › Paquetes</b>")

    await _press(dp, deps, mid, "➕ Crear paquete")
    await _say(dp, "Mi Pack")
    await _say(dp, "{bad json")
    assert "JSON inválido" in _sends(deps)[-1]
    await _say(
        dp,
        '{"lists": {"poses": ["p1"], "angles": ["a1"], "actions": ["x1"]}, "template": "t {pose}"}',
    )
    assert deps.variables.package_exists("mi_pack")
    assert deps.variables.active_package_name() == "mi_pack"
    assert _panel(deps)["text"].startswith("<b>🎛 Listas</b>")


async def test_package_activate_from_view():
    dp, deps, mid = await _open(make_deps(variables=_pack_repo(active="2b_outfits")))
    await _press(dp, deps, mid, "📦 Paquetes")
    await _press(dp, deps, mid, "📦 otro")
    ans = await _press(dp, deps, mid, "✔ Activar")
    assert deps.variables.active_package_name() == "otro"
    assert "activado: otro" in ans["text"]


async def test_package_save_error_escapes_html():
    class _FailingPackageRepo(FakeVariablesRepo):
        def save_package(self, name, payload):
            return False, "El campo '<b>x</b>' & 'y' no es válido."

    repo = _FailingPackageRepo(
        lists={"poses": ["de pie"], "angles": ["frontal"], "actions": ["sonriendo"]},
        packages={},
        active_package=None,
    )
    dp, deps, mid = await _open(make_deps(variables=repo))
    await _press(dp, deps, mid, "📦 Paquetes")
    await _press(dp, deps, mid, "➕ Crear paquete")
    await _say(dp, "Mi Pack")
    await _say(
        dp,
        '{"lists": {"poses": ["p1"]}, "template": "t {pose}"}',
    )

    assert "&lt;b&gt;x&lt;/b&gt;' &amp; 'y'" in _sends(deps)[-1]


async def test_listas_tree_walk_all_buttons_resolve_and_fit():
    from grokbot.telegram.handlers import familias_cmd  # noqa: F401
    from grokbot.telegram.handlers.listas_menu import LISTAS_MENU
    from grokbot.telegram.menu import CALLBACK_DATA_MAX_BYTES

    deps = make_deps(variables=_pack_repo())
    await LISTAS_MENU.preview(deps, user_id=_UID, chat_id=_CHAT)
    checks = [
        ("home", None),
        ("lists", None),
        ("list", {"name": "poses"}),
        ("tmpl", None),
        ("packages", None),
        ("pack_view", {"slug": "otro"}),
        ("families", None),
        ("fam_new_name", None),
        ("pack_new_name", None),
    ]
    for screen_id, params in checks:
        _, markup = await LISTAS_MENU.preview(
            deps, user_id=_UID, chat_id=_CHAT, screen=screen_id, params=params
        )
        for row in markup.inline_keyboard:
            for b in row:
                data = b.callback_data
                assert len(data.encode()) <= CALLBACK_DATA_MAX_BYTES, data
                ns, target, action = data.split(":", 3)[:3]
                assert ns == "var"
                if target != "_":
                    assert target in LISTAS_MENU.screens, data
                if not action.startswith("~"):
                    assert action in LISTAS_MENU.screens[target].actions, data
