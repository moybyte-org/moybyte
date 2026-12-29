"""Deleting a cart asks first, on every route (owner, 2026-10-20): a delete
is permanent -- the Trash holds a kid's files, never a cart -- so Make's Del
key and DEL verb, the desk PROJECTS window's Delete, a card menu's Delete and the
system menu's "Delete cart" all open one dialog (`DeleteConfirm`, the
public UI API's `ui.dialog`): "Delete <title>?", "This can't be undone.",
Cancel and Delete, Cancel where focus opens. Cancel keeps the cart; Delete
removes it. Driven through the real input feeds: keys, the T-Deck's
matrix, a pad and touch."""

import pytest

from runtime import host_app, moy_carts, ui_draw
from ws_helpers import build_ws, shelf
from ws_helpers import hint_rects, hint_tap


@pytest.fixture(autouse=True)
def _keys():
    from runtime import layout_base
    was = (layout_base.metric_class(), layout_base.render_scale())
    yield
    ui_draw.input_kind("keys")
    layout_base.place_class(*was)         # the desk's metrics are one per process


def _drv(ws):
    drv = host_app.ConsoleDriver(ws)
    drv.frame(1 / 30)
    return drv


def _frames(drv, n=3):
    for _ in range(n):
        drv.frame(1 / 30)


def _own(ws, title="Extra"):
    """A cart of the kid's own, selected on Make (a built-in is copied,
    never deleted)."""
    moy_carts.create(title, str(ws.carts_root), src="def _draw():\n    cls(1)\n",
                     type="game")
    ws.carts.apply(shelf(str(ws.carts_root)))
    ws.home.set_home_tab("make")
    ws.launcher.sel = next(i for i, it in enumerate(ws.launcher.items)
                           if it.get("title") == title)
    return ws.launcher.selected()


def _there(ws, title="Extra"):
    return any(c.get("title") == title for c in ws.carts.all)


def _asked(ws, drv, title="Extra"):
    """The confirm is up over `title`, drawn, with focus on Cancel."""
    _frames(drv)
    c = ws.confirm
    assert c.open and c.title == "Delete %s?" % title
    assert c.focused == "Cancel", "Cancel takes the default focus"
    assert _there(ws, title), "nothing goes before the answer"
    return c


def _press(drv, *names):
    for n in names:
        drv.press(n)
        _frames(drv, 1)
    _frames(drv, 2)


def _tap(ws, drv, label):
    x, y, w, h = ws.confirm._host.box(label)
    drv.click(x + w // 2, y + h // 2)
    _frames(drv, 2)


class _Pad:
    """A frame's input with one gamepad button pressed."""

    def __init__(self, name):
        self.name = name

    def steps(self, n):
        return int(bool(self.pressed(n)))

    def pressed(self, name):
        return name == self.name


def _verb_tap(ws, verb):
    layer = ws.launcher_layer
    x, y, w, h = hint_rects(layer)[verb]
    return hint_tap(layer, x + w // 2, y + h // 2)


def test_make_del_key_asks_and_cancel_keeps_the_cart(tmp_path):
    ws = build_ws(tmp_path)
    drv = _drv(ws)
    _own(ws)
    drv.type_char(0x7F)                           # Del
    c = _asked(ws, drv)
    assert ws.menu_ui.scrims(), "the dialog dims what is behind it (D-01)"
    assert ws.modal_layer() == ("confirm",)
    _press(drv, "a")                              # A on Cancel
    assert not c.open and _there(ws)


def test_make_del_asks_and_delete_removes_the_cart(tmp_path):
    ws = build_ws(tmp_path, sys_size=(800, 480))
    drv = _drv(ws)
    _own(ws)
    n0 = len(ws.carts.all)
    assert ws.launcher_layer.zone_verbs()[-1] == "delete"
    assert _verb_tap(ws, "delete")
    c = _asked(ws, drv)
    _press(drv, "right", "a")                     # over to Delete, then A
    assert not c.open and not _there(ws)
    assert len(ws.carts.all) == n0 - 1


def test_b_esc_and_home_cancel(tmp_path):
    ws = build_ws(tmp_path)
    drv = _drv(ws)
    _own(ws)
    for how in ("b", "home", "esc"):
        ws.launcher_layer._do_verb("delete")
        c = _asked(ws, drv)
        if how == "esc":
            drv.escape()
            _frames(drv, 1)
        else:
            _press(drv, how)
        assert not c.open and _there(ws), how


def test_touch_answers_on_the_buttons_and_outside_the_card_cancels(tmp_path):
    ws = build_ws(tmp_path)
    drv = _drv(ws)
    ui_draw.input_kind("touch")
    _own(ws)
    home = ws.launcher_layer
    home._do_verb("delete")
    _asked(ws, drv)
    _tap(ws, drv, "Cancel")
    assert not ws.confirm.open and _there(ws)
    home._do_verb("delete")
    _asked(ws, drv)
    card = ws.confirm._host.box(ws.confirm.title)
    drv.click(card[0] + card[2] // 2, max(0, card[1] - 6))    # the scrim above it
    _frames(drv, 2)
    assert not ws.confirm.open and _there(ws)
    home._do_verb("delete")
    _asked(ws, drv)
    _tap(ws, drv, "Delete")
    assert not ws.confirm.open and not _there(ws)


def test_the_tdeck_menu_delete_asks_enter_keeps_and_mic_cancels(tmp_path):
    """The T-Deck's keyboard in raw mode, the home's: it has no Del, so M
    opens the card's menu, whose Delete asks; Enter on the default focus is
    Cancel, and Mic, the console's key, cancels."""
    from test_system_key import MIC, _mic, _tdeck_frame
    from test_tdeck_keymap import _chord, _input_module
    mod = _input_module()
    ws = build_ws(tmp_path)
    drv = _drv(ws)
    ui_draw.input_kind("tdeck")
    _own(ws)

    def menu_delete():
        _tdeck_frame(ws, _chord(mod, ord("m")))
        _frames(drv, 1)
        m = ws.sysmenu
        assert m.open, "M: the card's menu"
        m.sel = next(j for j, it in enumerate(m.items)
                     if it[0] == "item" and getattr(it[2], "verb", None) == "delete")
        _tdeck_frame(ws, _chord(mod, 13))         # Enter on Delete
        return _asked(ws, drv)

    c = menu_delete()
    _tdeck_frame(ws, _chord(mod, 13))             # Enter, on Cancel
    ws.frame(1 / 30)                              # the frame it lands in draws the answer
    _frames(drv, 2)
    assert not c.open and _there(ws)
    menu_delete()
    _mic(ws, MIC)
    assert not c.open and not ws.sysmenu.open and _there(ws)


def test_the_pad_reaches_it_through_the_card_menu(tmp_path):
    """A pad's X opens the card's verbs; its Delete row asks; B cancels and
    the pad's A on Delete removes the cart."""
    ws = build_ws(tmp_path)
    drv = _drv(ws)
    ui_draw.input_kind("pad")
    _own(ws)
    for answer in ("b", "delete"):
        ws.launcher_layer.handle_input(_Pad("x"))
        _frames(drv, 1)
        m = ws.sysmenu
        assert m.open
        m.sel = next(j for j, it in enumerate(m.items)
                     if it[0] == "item" and getattr(it[2], "verb", None) == "delete")
        _press(drv, "a")
        c = _asked(ws, drv)
        if answer == "b":
            _press(drv, "b")
            assert not c.open and _there(ws)
        else:
            _press(drv, "right", "a")
            assert not c.open and not _there(ws)


def test_a_long_press_card_menu_asks(tmp_path):
    ws = build_ws(tmp_path)
    drv = _drv(ws)
    ui_draw.input_kind("touch")
    _own(ws)
    assert ws.menu_ui.open_card(ws.launcher_layer, (100, 100))
    m = ws.sysmenu
    row = next(it for it in m.items
               if it[0] == "item" and getattr(it[2], "verb", None) == "delete")
    m.close()
    row[2]()
    _asked(ws, drv)


def test_the_system_menus_delete_cart_asks_over_the_open_cart(tmp_path):
    ws = build_ws(tmp_path)
    drv = _drv(ws)
    cart = _own(ws)
    ws.open_in_editor(cart)
    _frames(drv)
    assert ws.screen == "menu" and ws.cart.get("title") == "Extra"
    for answer in ("cancel", "delete"):
        ws.toggle_sysmenu()
        m = ws.sysmenu
        m.sel = next(j for j, it in enumerate(m.items)
                     if it[0] == "item" and it[2] == ws.menu_ui._menu_delete_cart)
        _press(drv, "a")
        c = _asked(ws, drv)
        if answer == "cancel":
            _press(drv, "a")
            assert not c.open and _there(ws) and ws.screen == "menu"
        else:
            _press(drv, "right", "a")
            assert not c.open and not _there(ws)
            assert ws.screen == "launcher", "a deleted open cart goes home"


def test_the_desk_projects_windows_delete_asks(tmp_path):
    """The desk's PROJECTS window: its Delete button and its card menu's
    Delete both ask, the dialog over the glass's content."""
    import moy_ui
    import test_shell_goldens as g
    moy_ui.theme_uninstall()
    ws = g._build(dict(g.CONFIGS["p4_1024x600_cs2_fs1_windowed"], variant="dark",
                       theme="moy"), tmp_path / "carts")
    drv = _drv(ws)
    ws.home.open_desk()
    ws.home.open_projects()
    _frames(drv)
    grid = ws.projects_grid
    _own(ws)
    ws.home.set_home_tab("make", grid)
    grid.sel = next(i for i, it in enumerate(grid.items) if it.get("title") == "Extra")
    _frames(drv)
    home = ws.projects_layer
    win = ws.wm.windows["projects"]
    ws.wm.install_window(win.ctx)
    try:
        buttons = home._desk_buttons()
        r = next(r for v, r, _k in buttons if v == "delete")
        home.handle_pointer(r[0] + r[2] // 2, r[1] + r[3] // 2, True)
    finally:
        ws.wm.install_window(ws.wm.root_ctx)
    _frames(drv)                     # (the tap's press and release frames, its verb behind them)
    c = _asked(ws, drv)
    _press(drv, "a")
    assert not c.open and _there(ws)
    assert ws.menu_ui.open_card(home, (0, 0))
    row = next(it for it in ws.sysmenu.items
               if it[0] == "item" and getattr(it[2], "verb", None) == "delete")
    ws.sysmenu.close()
    row[2]()
    _asked(ws, drv)
    _press(drv, "right", "a")
    assert not c.open and not _there(ws)
    moy_ui.theme_uninstall()


@pytest.mark.parametrize("kind", ["keys", "pad", "tdeck"])
def test_the_hint_strip_names_the_dialogs_keys(tmp_path, monkeypatch, kind):
    """While the confirm is up the home's hint strip names the dialog's
    keys, Choose and Cancel in the input's own keycaps, never the home's
    verbs (design review F6-02), as it names Close under the system menu;
    it names the home's verbs again once the dialog is answered."""
    from runtime import home_hints
    ws = build_ws(tmp_path)
    drv = _drv(ws)
    ui_draw.input_kind(kind)
    _own(ws)
    def shown():
        # (the strip's rows as its page was last put: keys and words in turn)
        return tuple(w for r in ws.launcher_layer._hrows for w in r[1:3])

    def strip():
        cv = ws.glass_canvas
        x, y, w, h = ws.launcher_layer.grid.foot()[5]
        return [bytes(cv._buf[2 * (yy * cv.w + x):2 * (yy * cv.w + x + w)])
                for yy in range(y, y + h)]

    ws.mark_dirty()
    _frames(drv)
    home = strip()
    assert shown() != home_hints._CONFIRM_KEYS
    assert ws.confirm.ask(ws.launcher.selected())
    c = _asked(ws, drv)
    assert shown() == home_hints._CONFIRM_KEYS
    assert strip() != home
    c.cancel()
    _frames(drv)
    assert strip() == home, "the home's verbs come back with the dialog gone"


def test_a_verb_that_loses_something_is_the_danger_button(tmp_path):
    """Delete, Close, Stop & play and Format lose something: their dialogs draw the
    verb in the danger look (`ui.dialog(kind="danger")`, the goldens'
    desk_close_refusal and status_vmstop pin its pixels); Receive and Open
    lose nothing and are primary, and so are a `tell`'s OK and the Move of
    a Wi-Fi switch (which goes back where it fails), and Use and Run, a
    command's own question. Settings' Restore is no dialog, and what it
    replaces it copies first: primary."""
    ws = build_ws(tmp_path)
    drv = _drv(ws)
    ws.confirm.ask(_own(ws))
    _asked(ws, drv)
    kinds = {ln.split("buttons=")[1].split(",")[-1]: "kind='danger'" in ln
             for ln in ws.confirm._page.dump().splitlines() if " dialog " in ln}
    assert kinds == {"delete": True, "remove": True, "close": True, "stop_play": True, "receive": False,
                     "open": False, "use": False, "run": False, "cancel": False, "ok": False, "switch": False,
                     "format": True, "make_own": False, "restart": True}, kinds


@pytest.mark.parametrize("sys_size", [None, (1024, 600)], ids=["tdeck", "p4"])
@pytest.mark.parametrize("kind", ["errors", "format", "builtins"])
def test_a_card_in_trouble_is_told_once_and_ok_dismisses_it(tmp_path, sys_size, kind):
    """The boot's card verdict (`Notices.card_trouble`): a dialog with OK over
    the home, its title and lines the verdict's; OK (or any cancel) takes it
    down, and the home works under it."""
    from runtime import console_notices
    ws = build_ws(tmp_path, sys_size=sys_size)
    drv = _drv(ws)
    assert ws.notices.card_trouble(None) is False and not ws.confirm.open
    why = "SD carts: OSError: [Errno 5] EIO"
    assert ws.notices.card_trouble(kind, why)
    _frames(drv)
    c = ws.confirm
    title, rows = console_notices.CARD_TROUBLE[kind]
    assert c.open and c.verb == "tell" and c.title == title
    assert c.line_rows() == rows + ((why, "dim"),), "the cause exact, last and whole"
    assert c.focused == "OK"
    x, y, w, h = c._host.box("OK")
    assert 0 <= x and x + w <= ws.sys_canvas.w and y + h <= ws.sys_canvas.h
    _press(drv, "a")
    assert not c.open
    ws.home.set_home_tab("apps")
    _frames(drv)
    assert ws.launcher.tab == "apps" and not c.open


def test_a_store_full_at_boot_is_the_full_stores_notice(tmp_path):
    """A store that opened with no room for every built-in (the boot's
    `seed_full`) is the full store's notice: what happened and what to do,
    in the T-Deck banner's room (test_link_beam's limits), not a dialog."""
    from runtime import console_notices, ui_draw
    ws = build_ws(tmp_path)
    assert ws.notices.seed_full(None) is False and ws.notice_up is None
    assert ws.notices.seed_full("flash carts: OSError: [Errno 28] ENOSPC")
    assert ws.notice_up == (console_notices.SEED_FULL_TITLE, ui_draw.s("notice.store_full"),
                            "warn")
    assert len(console_notices.SEED_FULL_TITLE) <= 26 and not ws.confirm.open


def test_a_restore_that_stopped_is_said_at_the_start(tmp_path):
    ws = build_ws(tmp_path)
    assert ws.notices.restore_left(False) is False and ws.notice_up is None
    assert ws.notices.restore_left(True)
    title, line, kind = ws.notice_up
    assert kind == "warn" and len(title) <= 26 and len(line) <= 33 and "Settings, Backups" in line


def test_the_card_errors_name_what_the_user_must_know():
    """The facts the words keep (docs/os_voice_v1.md §5, a dead end): what
    happened, that the console is on its own memory and the carts are still
    on the card, and what to do -- copy them on a computer, then reformat or
    try another card; never the banned words, never in the danger tone."""
    from runtime import console_notices
    title, rows = console_notices.CARD_TROUBLE["errors"]
    words = " ".join([title] + [t for t, _tone in rows])
    for fact in ("Can't use this card", "its own memory", "still on the card",
                 "on a computer", "reformat", "another card"):
        assert fact in words, fact
    title, rows = console_notices.CARD_TROUBLE["format"]
    words = " ".join([title] + [t for t, _tone in rows])
    assert "FAT32 or exFAT" in words and "its own memory" in words
    title, rows = console_notices.CARD_TROUBLE["builtins"]
    assert title == "Changes won't be kept"
    words = " ".join([title] + [t for t, _tone in rows])
    assert "storage" in words and "memory" not in words, "storage, not memory (owner)"
    assert "built-in carts" in words and rows[-1] == ("Restart to try again.", "dim")
    for title, rows in console_notices.CARD_TROUBLE.values():
        words = " ".join([title] + [t for t, _tone in rows]).lower()
        assert not any(b in words for b in ("error", "fail", "invalid", "wrong")), words
        assert all(tone != "danger" for _t, tone in rows)


def test_a_card_that_opens_by_itself_answers_no_key_before_its_first_frame(tmp_path):
    """A card a key did not ask for (a verdict that came in, told at a
    frame's tail) has no button until its first frame: the press that lands
    in that frame answers nothing, `drawn` says which frame that was, and
    the next press answers. A harness's state shows a card only once it is
    drawn (web_boot's `_card`), so a key sent on first sight is taken."""
    ws = build_ws(tmp_path)
    drv = _drv(ws)
    c = ws.confirm
    c.tell("Still on Home", (("It couldn't join the other one.", "plain"),))
    assert c.open and not c.drawn
    drv.hold("a", True)
    drv.frame(1 / 30)                             # its first frame: the press finds no button
    drv.hold("a", False)
    assert c.open and c.drawn, "the card stands, and now it has been on the glass"
    _frames(drv, 1)
    _press(drv, "a")
    assert not c.open
    c.tell("Again", ())
    assert not c.drawn, "each question is drawn anew"
