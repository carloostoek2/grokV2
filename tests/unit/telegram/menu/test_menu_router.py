"""Router tests of the menu framework with a toy menu on a real Dispatcher.

Exercises navigation, pickers, tabs, sections, pagination, confirmations, text
input, contextual screens, guards, stale/owner checks and the exactly-once
callback answer. 0 network / 0 ``unittest.mock``: FakeTelegramGateway only.
"""

from __future__ import annotations

import logging

import pytest
from aiogram import Bot

from conftest import (
    CHAT_ID,
    USER_ID,
    callback_query,
    callback_update,
    make_chat,
    make_deps,
    make_dispatcher,
    message_update,
    text_message,
)
from grokbot.telegram.menu import (
    ActionRouter,
    Int,
    Menu,
    MenuDefinitionError,
    OneOf,
    Outcome,
    View,
    admin_only,
    private_only,
)
from grokbot.telegram.menu.callbacks import CALLBACK_DATA_MAX_BYTES

_BOT = Bot("42:TEST")
OTHER_USER = 222222222


def build_toy_menu(store: dict) -> Menu:
    m = Menu(
        "tm",
        title="Toy",
        entry="home",
        guards=(private_only("Solo privado."),),
        stale_text="Pantalla vieja.",
        close_text="Toy cerrado.",
    )

    @m.screen("home")
    async def home(ctx):
        kb = ctx.keyboard()
        kb.submenu(f"Tamaño: {store['size']}", to="size")
        kb.submenu("Ajustes", to="settings")
        kb.submenu("Lista A", to="items", arg="a")
        kb.submenu("Buscar", to="search")
        kb.submenu("Secreto", to="secret", visible=store["unlock"])
        kb.toggle("flag", "Bandera", store["flag"])
        kb.button("Boom", "boom")
        prefix = "Guardado. " if ctx.flag("updated") else ""
        return View(f"{prefix}Inicio q={store['q']}", kb)

    @m.action("home", "flag")
    async def flag(ctx):
        store["flag"] = not store["flag"]
        return Outcome.changed("Bandera cambiada.")

    @m.action("home", "boom")
    async def boom(ctx):
        raise RuntimeError("kaboom")

    m.picker(
        "size",
        parent="home",
        title="Tamaño",
        options=lambda ctx: (1, 2, 3),
        get=lambda ctx: store["size"],
        set=lambda ctx, v: store.__setitem__("size", v),
        label="{} px",
        toast=lambda ctx, v: f"Tamaño: {v}",
        noop_text="Ya está ese tamaño.",
    )

    @m.screen("settings", parent="home", title="Ajustes")
    async def settings(ctx):
        kb = ctx.keyboard()
        kb.section("basic", "Básico", default_open=True)
        if kb.section("adv", "Avanzado"):
            kb.button("Reiniciar", "reset")
        kb.button("Nivel 5", "level", 5)
        return View("Ajustes", kb)

    @m.action("settings", "reset")
    async def reset(ctx):
        return Outcome.confirm("¿Reiniciar todo?", action="reset_do")

    @m.action("settings", "reset_do")
    async def reset_do(ctx):
        store["size"] = 1
        return Outcome.changed("Reiniciado.")

    @m.action("settings", "level", arg=Int(min=1, max=9))
    async def level(ctx, value):
        store["level"] = value
        return Outcome.noop(f"Nivel {value}")

    @m.screen("items", parent="home", title=lambda ctx: f"Lista {ctx.param('name')}", param="name")
    async def items(ctx):
        kb = ctx.keyboard()
        tab = kb.tabs("kind", {"even": "Pares", "odd": "Impares"})
        values = [n for n in range(40) if (n % 2 == 0) == (tab == "even")]
        kb.paginate("items", values, page_size=5, render=lambda v, i: kb.btn(str(v), "pick", v))
        return View(f"Lista {ctx.param('name')} ({tab})", kb)

    @m.action("items", "pick", arg=OneOf(range(40)))
    async def pick(ctx, value):
        store["picked"] = (ctx.param("name"), value)
        return Outcome.back(f"Elegido {value}")

    @m.screen("search", parent="home", title="Buscar")
    async def search(ctx):
        return View("Envía un texto.")

    @m.on_text("search")
    async def on_search(ctx, text):
        if text == "malo":
            return Outcome.invalid("Texto no válido.")
        store["q"] = text
        return Outcome.back("Búsqueda guardada.")

    @m.screen("secret", parent="home", title="Secreto", when=lambda ctx: store["unlock"])
    async def secret(ctx):
        return View("Secreto")

    return m


def new_store() -> dict:
    return {"size": 1, "flag": False, "q": "", "unlock": False, "level": None, "picked": None}


async def setup(**deps_kwargs):
    store = new_store()
    menu = build_toy_menu(store)
    deps = make_deps(**deps_kwargs)
    dp, deps = make_dispatcher(deps, register=False)
    menu.register(dp, deps)
    session = await menu.open_from(text_message("/toy"), deps)
    return store, menu, deps, dp, session


def last_panel(deps):
    for call in reversed(deps.gateway.calls):
        if call["method"] in ("send_message", "edit_message_text"):
            return call
    raise AssertionError("no panel output")


def button_data(call, text_prefix: str) -> str:
    for row in call["reply_markup"].inline_keyboard:
        for b in row:
            if b.text.startswith(text_prefix):
                return b.callback_data
    raise AssertionError(f"button {text_prefix!r} not found")


def answers(deps):
    return deps.gateway.calls_by_method("answer_callback")


async def tap(dp, deps, data, *, message_id, user_id=USER_ID, chat_type="private", cb_id="cb"):
    await dp.feed_update(
        _BOT,
        callback_update(
            callback_query(data, message_id=message_id, user_id=user_id, chat_type=chat_type, callback_id=cb_id)
        ),
    )
    return answers(deps)[-1]


async def tap_text(dp, deps, session, text_prefix):
    data = button_data(last_panel(deps), text_prefix)
    return await tap(dp, deps, data, message_id=session.message_id)


# --- definition -----------------------------------------------------------------
def test_validate_rejects_inconsistent_trees():
    m = Menu("x", title="X", entry="home")
    m.screen("home")(lambda ctx: View("h"))
    m.screen("child", parent="ghost")(lambda ctx: View("c"))
    with pytest.raises(MenuDefinitionError):
        m.validate()

    m2 = Menu("x", title="X", entry="a")
    m2.screen("a", parent="b")(lambda ctx: View("a"))
    m2.screen("b", parent="a")(lambda ctx: View("b"))
    with pytest.raises(MenuDefinitionError):
        m2.validate()

    m3 = Menu("x", title="X", entry="home")
    m3.screen("home")(lambda ctx: View("h"))
    with pytest.raises(MenuDefinitionError):
        m3.screen("home")
    m3.action("nope", "a")(lambda ctx: None)
    with pytest.raises(MenuDefinitionError):
        m3.validate()

    with pytest.raises(MenuDefinitionError):
        Menu("x", title="X", entry="missing").validate()
    with pytest.raises(MenuDefinitionError):
        m3.action("home", "~bad")


# --- open / navigation -------------------------------------------------------------
async def test_open_sends_panel_with_breadcrumb_and_close():
    store, menu, deps, dp, session = await setup()
    sent = deps.gateway.calls_by_method("send_message")[-1]
    assert sent["text"].startswith("<b>Toy</b>\n\nInicio")
    footer = sent["reply_markup"].inline_keyboard[-1]
    assert [b.text for b in footer] == ["✖ Cerrar"]
    assert deps.menus.get(USER_ID, "tm").message_id == sent["sent"].message_id
    # Contextual button hidden while locked.
    assert all(not b.text.startswith("Secreto") for r in sent["reply_markup"].inline_keyboard for b in r)


async def test_submenu_and_back_navigation():
    store, menu, deps, dp, session = await setup()
    await tap_text(dp, deps, session, "Ajustes")
    panel = last_panel(deps)
    assert panel["method"] == "edit_message_text"
    assert panel["text"].startswith("<b>Toy › Ajustes</b>")
    assert [b.text for b in panel["reply_markup"].inline_keyboard[-1]] == ["← Volver", "✖ Cerrar"]
    await tap_text(dp, deps, session, "← Volver")
    assert last_panel(deps)["text"].startswith("<b>Toy</b>\n\nInicio")
    assert deps.menus.get(USER_ID, "tm").screen == "home"


async def test_picker_saves_and_returns_to_parent():
    store, menu, deps, dp, session = await setup()
    await tap_text(dp, deps, session, "Tamaño")
    panel = last_panel(deps)
    assert "Actual: <b>1 px</b>" in panel["text"]
    assert [b.text for r in panel["reply_markup"].inline_keyboard[:3] for b in r] == ["✅ 1 px", "2 px", "3 px"]
    answer = await tap_text(dp, deps, session, "2 px")
    assert store["size"] == 2
    assert answer["text"] == "Tamaño: 2"
    assert "Guardado. Inicio" in last_panel(deps)["text"]
    # Same value → toast only, no redraw.
    await tap_text(dp, deps, session, "Tamaño")
    edits_before = len(deps.gateway.calls_by_method("edit_message_text"))
    answer = await tap_text(dp, deps, session, "✅ 2 px")
    assert answer["text"] == "Ya está ese tamaño."
    assert len(deps.gateway.calls_by_method("edit_message_text")) == edits_before


async def test_toggle_refreshes_with_updated_flag():
    store, menu, deps, dp, session = await setup()
    answer = await tap_text(dp, deps, session, "Bandera")
    assert store["flag"] is True
    assert answer["text"] == "Bandera cambiada."
    assert "Bandera: activado" in [b.text for r in last_panel(deps)["reply_markup"].inline_keyboard for b in r]


async def test_invalid_argument_alerts_without_mutation():
    store, menu, deps, dp, session = await setup()
    await tap_text(dp, deps, session, "Ajustes")
    answer = await tap(dp, deps, "tm:settings:level:99", message_id=session.message_id)
    assert (answer["text"], answer["show_alert"]) == ("Opción inválida.", True)
    answer = await tap(dp, deps, "tm:settings:level:--1", message_id=session.message_id)
    assert (answer["text"], answer["show_alert"]) == ("Opción inválida.", True)
    assert store["level"] is None
    answer = await tap(dp, deps, "tm:settings:level:5", message_id=session.message_id)
    assert answer["text"] == "Nivel 5" and store["level"] == 5
    answer = await tap(dp, deps, "tm:settings:unknown", message_id=session.message_id)
    assert answer["show_alert"] is True


async def test_stale_and_foreign_panels_are_inert():
    store, menu, deps, dp, session = await setup()
    flag_data = button_data(last_panel(deps), "Bandera")
    answer = await tap(dp, deps, flag_data, message_id=session.message_id + 50)
    assert (answer["text"], answer["show_alert"]) == ("Pantalla vieja.", True)
    answer = await tap(dp, deps, flag_data, message_id=session.message_id, user_id=OTHER_USER)
    assert answer["text"] == "Pantalla vieja."
    # Action of a screen that is not the current one.
    answer = await tap(dp, deps, "tm:settings:reset", message_id=session.message_id)
    assert answer["text"] == "Pantalla vieja."
    assert store["flag"] is False


async def test_every_callback_answered_exactly_once():
    store, menu, deps, dp, session = await setup()
    taps = 0
    for prefix in ("Ajustes", "Avanzado", "← Volver", "Tamaño", "3 px", "Bandera"):
        await tap_text(dp, deps, session, prefix)
        taps += 1
    await tap(dp, deps, "tm:home:zzz", message_id=session.message_id)
    await tap(dp, deps, "tm:home:flag", message_id=999)
    taps += 2
    assert len(answers(deps)) == taps


async def test_tabs_and_pagination_with_param():
    store, menu, deps, dp, session = await setup()
    await tap_text(dp, deps, session, "Lista A")
    panel = last_panel(deps)
    assert panel["text"].startswith("<b>Toy › Lista a</b>\n\nLista a (even)")
    await tap_text(dp, deps, session, "»")
    texts = [b.text for r in last_panel(deps)["reply_markup"].inline_keyboard for b in r]
    assert "10" in texts and "2/4" in texts
    await tap_text(dp, deps, session, "Impares")
    texts = [b.text for r in last_panel(deps)["reply_markup"].inline_keyboard for b in r]
    assert "1/4" in texts and "1" in texts and "• Impares •" in texts
    answer = await tap_text(dp, deps, session, "3")
    assert store["picked"] == ("a", 3) and answer["text"] == "Elegido 3"
    # Noop indicator answers silently.
    await tap_text(dp, deps, session, "Lista A")
    answer = await tap_text(dp, deps, session, "1/4")
    assert answer["text"] is None


async def test_section_and_confirmation_overlay():
    store, menu, deps, dp, session = await setup()
    store["size"] = 3
    await tap_text(dp, deps, session, "Ajustes")
    assert "Reiniciar" not in [b.text for r in last_panel(deps)["reply_markup"].inline_keyboard for b in r]
    await tap_text(dp, deps, session, "Avanzado")
    await tap_text(dp, deps, session, "Reiniciar")
    panel = last_panel(deps)
    assert panel["text"].endswith("¿Reiniciar todo?")
    assert [b.text for r in panel["reply_markup"].inline_keyboard for b in r] == ["✔ Sí, confirmar", "Cancelar"]
    await tap_text(dp, deps, session, "Cancelar")
    assert store["size"] == 3 and last_panel(deps)["text"].endswith("Ajustes")
    await tap_text(dp, deps, session, "Reiniciar")
    answer = await tap_text(dp, deps, session, "✔ Sí")
    assert store["size"] == 1 and answer["text"] == "Reiniciado."


async def test_default_open_section_closes_on_first_click():
    store, menu, deps, dp, session = await setup()
    await tap_text(dp, deps, session, "Ajustes")
    texts = [b.text for r in last_panel(deps)["reply_markup"].inline_keyboard for b in r]
    assert "Básico ▾" in texts
    await tap_text(dp, deps, session, "Básico")
    texts = [b.text for r in last_panel(deps)["reply_markup"].inline_keyboard for b in r]
    assert "Básico ▸" in texts
    await tap_text(dp, deps, session, "Básico")
    texts = [b.text for r in last_panel(deps)["reply_markup"].inline_keyboard for b in r]
    assert "Básico ▾" in texts


async def test_text_input_flow_and_cancel():
    store, menu, deps, dp, session = await setup()
    await tap_text(dp, deps, session, "Buscar")
    panel = last_panel(deps)
    assert [b.text for b in panel["reply_markup"].inline_keyboard[-1]] == ["← Cancelar"]
    assert deps.menus.awaiting_input(USER_ID) is not None

    await dp.feed_update(_BOT, message_update(text_message("malo", message_id=7)))
    assert deps.gateway.calls_by_method("send_message")[-1]["text"] == "Texto no válido."
    assert deps.menus.awaiting_input(USER_ID) is not None

    await dp.feed_update(_BOT, message_update(text_message("gatos", message_id=8)))
    assert store["q"] == "gatos"
    panel = last_panel(deps)
    assert panel["text"].startswith("<b>Toy</b>\n\n<i>Búsqueda guardada.</i>\n\n")
    assert deps.menus.awaiting_input(USER_ID) is None

    await tap_text(dp, deps, session, "Buscar")
    await dp.feed_update(_BOT, message_update(text_message("/cancelar", message_id=9)))
    assert deps.menus.get(USER_ID, "tm").screen == "home"
    assert store["q"] == "gatos"


async def test_text_not_consumed_without_pending_input():
    store, menu, deps, dp, session = await setup()
    assert await menu.handle_text(text_message("hola"), deps) is False
    await tap_text(dp, deps, session, "Buscar")
    assert await menu.handle_text(text_message("hola", user_id=OTHER_USER), deps) is False


async def test_contextual_screen_requires_condition():
    store, menu, deps, dp, session = await setup()
    answer = await tap(dp, deps, "tm:secret:~open", message_id=session.message_id)
    assert answer["show_alert"] is True and deps.menus.get(USER_ID, "tm").screen == "home"
    store["unlock"] = True
    await tap(dp, deps, "tm:home:~refresh", message_id=session.message_id)
    assert "Secreto ▸" in [b.text for r in last_panel(deps)["reply_markup"].inline_keyboard for b in r]
    await tap_text(dp, deps, session, "Secreto")
    assert last_panel(deps)["text"].startswith("<b>Toy › Secreto</b>")


async def test_close_ends_session():
    store, menu, deps, dp, session = await setup()
    await tap_text(dp, deps, session, "✖ Cerrar")
    panel = last_panel(deps)
    assert panel["text"] == "Toy cerrado." and panel["reply_markup"] is None
    assert deps.menus.get(USER_ID, "tm") is None
    answer = await tap(dp, deps, "tm:home:flag", message_id=session.message_id)
    assert answer["text"] == "Pantalla vieja."


async def test_guards_on_open_and_callback():
    store = new_store()
    menu = build_toy_menu(store)
    deps = make_deps()
    group_msg = text_message("/toy", chat_type="group")
    assert await menu.open_from(group_msg, deps) is None
    assert deps.gateway.calls_by_method("send_message")[-1]["text"] == "Solo privado."

    store, menu, deps, dp, session = await setup()
    answer = await tap(dp, deps, "tm:home:flag", message_id=session.message_id, chat_type="group")
    assert (answer["text"], answer["show_alert"]) == ("Solo privado.", True)

    admin_menu = Menu("adm", title="Adm", entry="home", guards=(admin_only("Sin permiso."),))
    admin_menu.screen("home")(lambda ctx: View("h"))
    deps = make_deps(variables_admin_ids={OTHER_USER})
    assert await admin_menu.open_from(text_message("/adm"), deps) is None
    assert deps.gateway.calls_by_method("send_message")[-1]["text"] == "Sin permiso."


async def test_action_error_still_answers_without_leaking_details(caplog):
    store, menu, deps, dp, session = await setup()
    data = button_data(last_panel(deps), "Boom")
    cb = callback_query(data, message_id=session.message_id)
    with caplog.at_level(logging.ERROR):
        with pytest.raises(RuntimeError):
            await menu.handle_callback(cb, deps)
    assert answers(deps)[-1]["show_alert"] is True
    assert "kaboom" not in caplog.text


async def test_open_specific_screen_and_preview():
    store = new_store()
    menu = build_toy_menu(store)
    deps = make_deps()
    session = await menu.open(deps, user_id=USER_ID, chat=make_chat(), screen="items", params={"name": "b"})
    assert session.screen == "items"
    assert deps.gateway.calls_by_method("send_message")[-1]["text"].startswith("<b>Toy › Lista b</b>")
    text, mk = await menu.preview(deps, user_id=USER_ID, chat_id=CHAT_ID, screen="settings", view={"sec.adv": "1"})
    assert "Reiniciar" in [b.text for r in mk.inline_keyboard for b in r]


async def test_tree_walk_all_callbacks_fit_and_resolve():
    store = new_store()
    store["unlock"] = True
    menu = build_toy_menu(store)
    deps = make_deps()
    menu.validate()
    for screen_id, screen in menu.screens.items():
        params = {"name": "a"} if screen.param else None
        _, mk = await menu.preview(deps, user_id=USER_ID, chat_id=CHAT_ID, screen=screen_id, params=params)
        for row in mk.inline_keyboard:
            for b in row:
                assert len(b.callback_data.encode()) <= CALLBACK_DATA_MAX_BYTES
                ns, target, action = b.callback_data.split(":", 3)[:3]
                assert ns == "tm"
                if action.startswith("~"):
                    continue
                assert action in menu.screens[target].actions, b.callback_data


# --- ActionRouter ----------------------------------------------------------------
async def test_action_router_dispatch_and_single_answer():
    calls = []
    router = ActionRouter("job", guards=(private_only("Solo privado."),))

    @router.on(None)
    async def bare(ctx, arg):
        calls.append(("bare", arg))

    @router.on("*")
    async def any_job(ctx, job_id, arg):
        calls.append(("job", job_id, arg))
        return ("Cancelado.", False)

    @router.on("stop")
    async def stop(ctx, arg):
        await ctx.answer("Parado.")
        return "ignorado"

    deps = make_deps()
    dp, deps = make_dispatcher(deps, register=False)
    router.register(dp, deps)
    await dp.feed_update(_BOT, callback_update(callback_query("job")))
    await dp.feed_update(_BOT, callback_update(callback_query("job:abc123")))
    await dp.feed_update(_BOT, callback_update(callback_query("job:stop:x")))
    await dp.feed_update(_BOT, callback_update(callback_query("job:abc", chat_type="group")))
    assert calls == [("bare", None), ("job", "abc123", None)]
    got = [(a["text"], a["show_alert"]) for a in answers(deps)]
    assert got == [(None, False), ("Cancelado.", False), ("Parado.", False), ("Solo privado.", True)]
    assert not router.matches("jobs:x")


async def test_action_router_error_logs_only_type(caplog):
    router = ActionRouter("boom")

    @router.on(None)
    async def fail(ctx, arg):
        raise RuntimeError("secret-token")

    deps = make_deps()
    with caplog.at_level(logging.ERROR):
        with pytest.raises(RuntimeError):
            await router.handle(callback_query("boom"), deps)
    assert answers(deps)[-1]["show_alert"] is True
    assert "secret-token" not in caplog.text
