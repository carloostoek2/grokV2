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
    make_photo_message,
    message_update,
    text_message,
)
from grokbot.telegram.menu import (
    ActionRouter,
    Int,
    Lookup,
    Menu,
    MenuDefinitionError,
    MenuSession,
    MenuSessions,
    OneOf,
    Outcome,
    ShortIds,
    Str,
    View,
    admin_only,
    is_admin,
    private_only,
    requires,
)
from grokbot.telegram.menu.callbacks import CALLBACK_DATA_MAX_BYTES
from grokbot.telegram.menu.guards import first_denial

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


# --- review regressions: when gate, text errors, specs, sessions ------------------
async def test_when_gate_uses_navigation_params_and_guards_entry_points():
    seen: list[str | None] = []

    def allowed(ctx):
        seen.append(ctx.param("name"))
        return ctx.param("name") == "ok"

    m = Menu("wg", title="Gate", entry="home")

    @m.screen("home")
    async def home(ctx):
        kb = ctx.keyboard()
        kb.submenu("OK", to="target", arg="ok")
        kb.submenu("Bad", to="target", arg="bad")
        kb.button("Atajo", "jump_back")
        return View("home", kb)

    @m.screen("target", parent="home", title="Target", param="name", when=allowed)
    async def target(ctx):
        return View(f"target {ctx.param('name')}")

    @m.action("home", "jump_back")
    async def jump_back(ctx):
        return Outcome.back(to="target")

    deps = make_deps()
    dp, deps = make_dispatcher(deps, register=False)
    m.register(dp, deps)
    session = await m.open_from(text_message("/gate"), deps)
    assert session is not None

    answer = await tap(dp, deps, button_data(last_panel(deps), "Bad"), message_id=session.message_id)
    assert answer["show_alert"] is True
    stored = deps.menus.get(USER_ID, "wg")
    assert stored.screen == "home" and stored.params_for("target") == {}

    # back(to=...) also honors when.
    answer = await tap(
        dp, deps, button_data(last_panel(deps), "Atajo"), message_id=session.message_id
    )
    assert answer["show_alert"] is True and stored.screen == "home"

    answer = await tap(dp, deps, button_data(last_panel(deps), "OK"), message_id=session.message_id)
    assert answer["show_alert"] is False
    assert stored.screen == "target" and stored.params_for("target") == {"name": "ok"}
    assert last_panel(deps)["text"].endswith("target ok")
    assert "bad" in seen and "ok" in seen

    # Menu.open() also enforces when with the provided params.
    denied = await m.open(
        deps, user_id=USER_ID, chat=make_chat(), screen="target", params={"name": "bad"}
    )
    assert denied is None
    assert deps.gateway.calls_by_method("send_message")[-1]["text"] == "Opción inválida."
    opened = await m.open(
        deps, user_id=USER_ID, chat=make_chat(), screen="target", params={"name": "ok"}
    )
    assert opened is not None and opened.screen == "target"


async def test_text_rejection_and_errors_send_user_safe_feedback(caplog):
    m = Menu("tx", title="Tx", entry="home")

    @m.screen("home")
    async def home(ctx):
        kb = ctx.keyboard()
        kb.submenu("Buscar", to="search")
        return View("home", kb)

    @m.screen("search", parent="home", title="Buscar")
    async def search(ctx):
        return View("envía texto")

    @m.on_text("search")
    async def on_search(ctx, text):
        if text == "boom":
            raise RuntimeError("secret-payload")
        return Outcome.go("secret")

    @m.screen("secret", parent="home", title="Secreto", when=lambda ctx: False)
    async def secret(ctx):
        return View("secret")

    deps = make_deps()
    dp, deps = make_dispatcher(deps, register=False)
    m.register(dp, deps)
    session = await m.open_from(text_message("/tx"), deps)
    await tap_text(dp, deps, session, "Buscar")

    await dp.feed_update(_BOT, message_update(text_message("hola", message_id=7)))
    assert deps.gateway.calls_by_method("send_message")[-1]["text"] == "Opción inválida."

    with caplog.at_level(logging.ERROR):
        await dp.feed_update(_BOT, message_update(text_message("boom", message_id=8)))
    assert (
        deps.gateway.calls_by_method("send_message")[-1]["text"]
        == "No se pudo completar la acción. Intenta de nuevo."
    )
    assert "secret-payload" not in caplog.text
    assert deps.menus.awaiting_input(USER_ID, "tx") is not None


async def test_str_and_lookup_actions_with_short_ids():
    values = ["archivo_largo_uno", "archivo_largo_dos"]
    m = Menu("lk", title="Lookup", entry="home")

    @m.screen("home")
    async def home(ctx):
        ids = ShortIds()
        tokens = ids.remember(values)
        ctx.session.data["ids"] = ids
        kb = ctx.keyboard()
        for token, value in zip(tokens, values):
            kb.button(value, "pick", arg=token)
        return View("home", kb)

    @m.action("home", "pick", arg=Lookup(lambda ctx, raw: ctx.data["ids"].resolve(raw)))
    async def pick(ctx, value):
        ctx.session.data["picked"] = value
        return Outcome.noop("ok")

    @m.action("home", "label", arg=Str(max_len=5))
    async def label(ctx, text):
        ctx.session.data["label"] = text
        return Outcome.noop(text)

    deps = make_deps()
    dp, deps = make_dispatcher(deps, register=False)
    m.register(dp, deps)
    session = await m.open_from(text_message("/lk"), deps)

    answer = await tap_text(dp, deps, session, "archivo_largo_uno")
    assert answer["text"] == "ok"
    assert deps.menus.get(USER_ID, "lk").data["picked"] == "archivo_largo_uno"

    deps.menus.get(USER_ID, "lk").data["ids"].remember(["otro"])
    stale = button_data(last_panel(deps), "archivo_largo_uno")
    answer = await tap(dp, deps, stale, message_id=session.message_id)
    assert (answer["text"], answer["show_alert"]) == ("Opción inválida.", True)

    answer = await tap(dp, deps, "lk:home:label:hello", message_id=session.message_id)
    assert answer["text"] == "hello"
    assert deps.menus.get(USER_ID, "lk").data["label"] == "hello"
    answer = await tap(dp, deps, "lk:home:label:toolong", message_id=session.message_id)
    assert (answer["text"], answer["show_alert"]) == ("Opción inválida.", True)


async def test_picker_rejection_back_after_false_text_and_async_get():
    state = {"value": 1}
    m = Menu("pk", title="Pickers", entry="home")

    @m.screen("home")
    async def home(ctx):
        kb = ctx.keyboard()
        kb.submenu("Rechazo", to="reject")
        kb.submenu("Quedarse", to="stay")
        return View("home", kb)

    async def get_value(ctx):
        return state["value"]

    def set_reject(ctx, value):
        return Outcome.invalid("No permitido.")

    def set_ok(ctx, value):
        state["value"] = value

    m.picker(
        "reject",
        parent="home",
        title="Rechazo",
        options=(1, 2),
        get=get_value,
        set=set_reject,
        text=lambda ctx: f"Valor {state['value']}",
        toast="Guardado.",
    )
    m.picker(
        "stay",
        parent="home",
        title="Quedarse",
        options=(1, 2),
        get=get_value,
        set=set_ok,
        back_after=False,
        toast="Cambiado.",
    )

    deps = make_deps()
    dp, deps = make_dispatcher(deps, register=False)
    m.register(dp, deps)
    session = await m.open_from(text_message("/pk"), deps)
    await tap_text(dp, deps, session, "Rechazo")
    assert "Valor 1" in last_panel(deps)["text"]

    answer = await tap_text(dp, deps, session, "2")
    assert (answer["text"], answer["show_alert"]) == ("No permitido.", True)
    assert state["value"] == 1 and deps.menus.get(USER_ID, "pk").screen == "reject"

    await tap_text(dp, deps, session, "← Volver")
    await tap_text(dp, deps, session, "Quedarse")
    answer = await tap_text(dp, deps, session, "2")
    assert answer["text"] == "Cambiado."
    assert state["value"] == 2 and deps.menus.get(USER_ID, "pk").screen == "stay"
    assert "Actual: <b>2</b>" in last_panel(deps)["text"]


def test_validate_rejects_bad_ids_duplicates_and_orphan_on_text():
    with pytest.raises(MenuDefinitionError):
        Menu("bad:ns", title="X", entry="h")
    with pytest.raises(MenuDefinitionError):
        Menu("", title="X", entry="h")

    m = Menu("x", title="X", entry="home")
    for bad_id in ("", "a:b", "_", "~open"):
        with pytest.raises(MenuDefinitionError):
            m.screen(bad_id)
    m.screen("home")(lambda ctx: View("h"))
    m.on_text("ghost")(lambda ctx, text: None)
    with pytest.raises(MenuDefinitionError):
        m.validate()

    dup_action = Menu("x", title="X", entry="home")
    dup_action.screen("home")(lambda ctx: View("h"))
    dup_action.action("home", "dup")(lambda ctx: None)
    dup_action.action("home", "dup")(lambda ctx: None)
    with pytest.raises(MenuDefinitionError):
        dup_action.validate()

    dup_text = Menu("x", title="X", entry="home")
    dup_text.screen("home")(lambda ctx: View("h"))
    dup_text.on_text("home")(lambda ctx, text: None)
    dup_text.on_text("home")(lambda ctx, text: None)
    with pytest.raises(MenuDefinitionError):
        dup_text.validate()


async def test_build_requires_view_and_open_validates_screen():
    deps = make_deps()
    bad = Menu("nv", title="NV", entry="home")
    bad.screen("home")(lambda ctx: "not a view")
    with pytest.raises(MenuDefinitionError):
        await bad.preview(deps, user_id=USER_ID, chat_id=CHAT_ID)

    ok = Menu("ok", title="OK", entry="home")
    ok.screen("home")(lambda ctx: View("h"))
    with pytest.raises(MenuDefinitionError):
        await ok.open(deps, user_id=USER_ID, chat=make_chat(), screen="ghost")


async def test_dispatch_rejects_malformed_and_invalid_reserved_actions():
    store, menu, deps, dp, session = await setup()
    for data in (
        "tm:_:bogus:",
        "tm:ghost:~refresh",
        "tm:home:~tab:",
        "tm:home:~tab:name",
        "tm:home:~sec:",
        "tm:home:~pg:",
        "tm:home:~pg:items.abc",
        "tm:home:~pg:items",
    ):
        answer = await tap(dp, deps, data, message_id=session.message_id)
        assert (answer["text"], answer["show_alert"]) == ("Opción inválida.", True), data
        assert deps.menus.get(USER_ID, "tm").screen == "home"
        assert store["flag"] is False


async def test_stale_detects_chat_mismatch():
    store, menu, deps, dp, session = await setup()
    data = button_data(last_panel(deps), "Bandera")
    await dp.feed_update(
        _BOT,
        callback_update(
            callback_query(data, message_id=session.message_id, chat_id=CHAT_ID + 1)
        ),
    )
    answer = answers(deps)[-1]
    assert (answer["text"], answer["show_alert"]) == ("Pantalla vieja.", True)
    assert store["flag"] is False


async def test_reopen_replaces_session_and_makes_old_panel_stale():
    store, menu, deps, dp, session = await setup()
    old_data = button_data(last_panel(deps), "Bandera")
    await menu.open(deps, user_id=USER_ID, chat=make_chat(), screen="home")
    answer = await tap(dp, deps, old_data, message_id=session.message_id)
    assert (answer["text"], answer["show_alert"]) == ("Pantalla vieja.", True)
    assert store["flag"] is False


async def test_open_with_edit_message_id_records_session():
    store = new_store()
    menu = build_toy_menu(store)
    deps = make_deps()
    session = await menu.open(
        deps, user_id=USER_ID, chat=make_chat(), screen="search", edit_message_id=555
    )
    assert session is not None
    assert session.message_id == 555 and session.awaiting == "search"
    assert deps.gateway.calls_by_method("edit_message_text")[-1]["message_id"] == 555
    assert deps.menus.get(USER_ID, "tm").awaiting == "search"


async def test_text_router_accepts_caption_and_cancel_variants():
    store, menu, deps, dp, session = await setup()
    await tap_text(dp, deps, session, "Buscar")
    await dp.feed_update(
        _BOT, message_update(make_photo_message(caption="foto", message_id=10))
    )
    assert store["q"] == "foto"
    assert deps.menus.get(USER_ID, "tm").awaiting is None

    await tap_text(dp, deps, session, "Buscar")
    await dp.feed_update(
        _BOT, message_update(text_message("/CANCELAR@ToyBot", message_id=11))
    )
    assert deps.menus.get(USER_ID, "tm").screen == "home"


async def test_text_noop_and_guard_denial():
    allowed = {"ok": True}
    m = Menu(
        "tn",
        title="TN",
        entry="home",
        guards=(requires(lambda deps, uid: allowed["ok"], "Sin permiso."),),
    )

    @m.screen("home")
    async def home(ctx):
        kb = ctx.keyboard()
        kb.submenu("Entrada", to="input")
        return View("home", kb)

    @m.screen("input", parent="home", title="Entrada")
    async def input_view(ctx):
        return View("escribe")

    @m.on_text("input")
    async def on_input(ctx, text):
        if text == "nada":
            return Outcome.noop("Ignorado.")
        return Outcome.noop()

    deps = make_deps()
    dp, deps = make_dispatcher(deps, register=False)
    m.register(dp, deps)
    session = await m.open_from(text_message("/tn"), deps)
    await tap_text(dp, deps, session, "Entrada")

    await dp.feed_update(_BOT, message_update(text_message("nada", message_id=20)))
    assert deps.gateway.calls_by_method("send_message")[-1]["text"] == "Ignorado."
    assert deps.menus.awaiting_input(USER_ID, "tn") is not None

    sent_before = len(deps.gateway.calls_by_method("send_message"))
    await dp.feed_update(_BOT, message_update(text_message("otro", message_id=21)))
    assert len(deps.gateway.calls_by_method("send_message")) == sent_before

    allowed["ok"] = False
    await dp.feed_update(_BOT, message_update(text_message("tercero", message_id=22)))
    assert deps.gateway.calls_by_method("send_message")[-1]["text"] == "Sin permiso."


async def test_header_escapes_and_respects_breadcrumb_footer_flags():
    plain = Menu("plain", title="Menú & <b>", entry="home")

    @plain.screen("home", title="A <b>B</b>")
    async def home(ctx):
        return View("cuerpo")

    deps = make_deps()
    session = MenuSession("plain", USER_ID, CHAT_ID, 0, "home")
    text, markup_ = await plain.build(deps, session, "home", notice="<i>x</i>")
    assert text.startswith("<b>A &lt;b&gt;B&lt;/b&gt;</b>\n\n")
    assert "&lt;i&gt;x&lt;/i&gt;" in text and text.endswith("cuerpo")
    assert [b.text for r in markup_.inline_keyboard for b in r] == ["✖ Cerrar"]

    quiet = Menu("quiet", title="Q", entry="home")

    @quiet.screen("home", title="T", footer=False)
    async def quiet_home(ctx):
        return View("cuerpo", footer=False, breadcrumb=False)

    quiet_session = MenuSession("quiet", USER_ID, CHAT_ID, 0, "home")
    quiet_text, quiet_markup = await quiet.build(deps, quiet_session, "home")
    assert quiet_text == "cuerpo"
    assert quiet_markup.inline_keyboard == []


async def test_outcome_back_to_close_text_and_confirm_custom():
    m = Menu("ov", title="OV", entry="home")

    @m.screen("home")
    async def home(ctx):
        kb = ctx.keyboard()
        kb.submenu("Hijo", to="child")
        kb.button("Saltar", "jump")
        kb.button("Preguntar", "ask")
        kb.button("Cerrar", "bye")
        return View("home", kb)

    @m.screen("child", parent="home", title="Hijo")
    async def child(ctx):
        return View("child")

    @m.action("home", "jump")
    async def jump(ctx):
        return Outcome.back(to="child")

    @m.action("home", "ask")
    async def ask(ctx):
        return Outcome.confirm(
            "¿Seguro?",
            action="yes_custom",
            arg="tk",
            yes_label="👍",
            no_label="👎",
        )

    @m.action("home", "yes_custom", arg=Str())
    async def yes_custom(ctx, value):
        ctx.session.data["confirmed"] = value
        return Outcome.refresh("ok")

    @m.action("home", "bye")
    async def bye(ctx):
        return Outcome.close("Adiós.")

    deps = make_deps()
    dp, deps = make_dispatcher(deps, register=False)
    m.register(dp, deps)
    session = await m.open_from(text_message("/ov"), deps)

    await tap_text(dp, deps, session, "Saltar")
    assert deps.menus.get(USER_ID, "ov").screen == "child"
    assert last_panel(deps)["text"].startswith("<b>OV › Hijo</b>")
    await tap_text(dp, deps, session, "← Volver")

    await tap_text(dp, deps, session, "Preguntar")
    panel = last_panel(deps)
    assert panel["text"].endswith("¿Seguro?")
    assert [b.text for r in panel["reply_markup"].inline_keyboard for b in r] == ["👍", "👎"]
    answer = await tap_text(dp, deps, session, "👍")
    assert answer["text"] == "ok"
    assert deps.menus.get(USER_ID, "ov").data["confirmed"] == "tk"

    await tap_text(dp, deps, session, "Cerrar")
    panel = last_panel(deps)
    assert panel["text"] == "Adiós." and panel["reply_markup"] is None
    assert deps.menus.get(USER_ID, "ov") is None


def test_guard_admin_rules_and_requires():
    admin_deps = make_deps(variables_admin_ids={OTHER_USER})
    assert is_admin(admin_deps, OTHER_USER) is True
    assert is_admin(admin_deps, USER_ID) is False

    allow_deps = make_deps(allowed_telegram_ids={USER_ID})
    assert is_admin(allow_deps, USER_ID) is True
    assert is_admin(allow_deps, OTHER_USER) is False

    open_deps = make_deps()
    assert is_admin(open_deps, USER_ID) is True

    chat = make_chat()
    assert admin_only("no")(allow_deps, USER_ID, chat) is None
    assert admin_only("no")(allow_deps, OTHER_USER, chat) == "no"

    predicate = lambda deps, uid: uid == USER_ID  # noqa: E731
    assert requires(predicate, "no")(open_deps, USER_ID, chat) is None
    assert requires(predicate, "no")(open_deps, OTHER_USER, chat) == "no"

    calls: list[str] = []

    def guard(text):
        def check(deps, uid, chat):
            calls.append(text)
            return text

        return check

    assert first_denial([guard("uno"), guard("dos")], open_deps, USER_ID, chat) == "uno"
    assert calls == ["uno"]


async def test_requires_guard_denies_menu_open_and_allows():
    menu = Menu(
        "req",
        title="Req",
        entry="home",
        guards=(requires(lambda deps, uid: uid == OTHER_USER, "Sin función."),),
    )
    menu.screen("home")(lambda ctx: View("h"))
    deps = make_deps()
    assert await menu.open_from(text_message("/r"), deps) is None
    assert deps.gateway.calls_by_method("send_message")[-1]["text"] == "Sin función."

    allowed = make_deps(variables_admin_ids={OTHER_USER})
    opened = await menu.open_from(text_message("/r", user_id=OTHER_USER), allowed)
    assert opened is not None and opened.user_id == OTHER_USER


async def test_action_router_invalid_duplicate_and_wildcard_args():
    seen: list[str | None] = []
    router = ActionRouter("only")

    @router.on("go")
    async def go(ctx, arg):
        seen.append(arg)
        return ("Hecho.", True)

    with pytest.raises(ValueError):
        router.on("go")(lambda ctx, arg: None)

    deps = make_deps()
    await router.handle(callback_query("only:go:x"), deps)
    assert seen == ["x"]
    assert answers(deps)[-1]["text"] == "Hecho."
    assert answers(deps)[-1]["show_alert"] is True

    await router.handle(callback_query("only:missing"), deps)
    assert (
        answers(deps)[-1]["text"],
        answers(deps)[-1]["show_alert"],
    ) == ("Opción inválida.", True)

    before = len(answers(deps))
    await router.handle(callback_query("only::x"), deps)
    assert len(answers(deps)) == before
    assert router.matches("only:go")
    assert not router.matches("only:")
    assert not router.matches("only::x")


def test_menu_sessions_owns_replace_awaiting_and_close():
    store = MenuSessions()
    first = store.open(USER_ID, "m", chat_id=CHAT_ID, message_id=10, screen="home")
    assert store.owns(USER_ID, "m", CHAT_ID, 10) is True
    assert store.owns(USER_ID, "m", CHAT_ID + 1, 10) is False
    assert store.owns(USER_ID, "m", CHAT_ID, 11) is False
    assert store.owns(OTHER_USER, "m", CHAT_ID, 10) is False

    second = store.open(USER_ID, "m", chat_id=CHAT_ID, message_id=20, screen="home")
    assert first is not second
    assert store.owns(USER_ID, "m", CHAT_ID, 10) is False
    assert store.owns(USER_ID, "m", CHAT_ID, 20) is True

    second.awaiting = "search"
    other = store.open(USER_ID, "other", chat_id=CHAT_ID, message_id=30, screen="home")
    other.awaiting = "input"
    assert store.awaiting_input(USER_ID, "m") is second
    assert store.awaiting_input(USER_ID, "other") is other
    assert store.awaiting_input(USER_ID) in (second, other)

    store.close(USER_ID, "m")
    store.close(USER_ID, "missing")
    assert store.get(USER_ID, "m") is None
    assert store.awaiting_input(USER_ID, "m") is None
