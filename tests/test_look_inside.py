"""A shipped cart its manifest flags `read_only` opens in the Editor
read-only (owner, 2026-12-20, #452): the shell's apps, Calc among them.

Every door into the Editor asks `Workstation.looks_inside`, and a flagged
cart opens with `ProjectStore.read_only` set: an edit on any tab is taken
back on the frame it lands (`EditorApp.refuse_edit`), the cart's files stay
byte for byte as they shipped, and the card it answers with offers Make my
own, which opens the user's own copy, flag dropped, to change. A game
carries no flag and opens to change, as do the user's own carts."""

import hashlib
import json
import os

from runtime.editor_app import SHIPPED_TITLE
from runtime.run.host_api import ConsoleDriver
from runtime.ticks import _ticks_ms
from ws_helpers import build_desktop_ws, build_ws, paint_grid_at, ship_shelf


def _ws(tmp_path):
    return ship_shelf(build_desktop_ws(tmp_path, panel_diagonal_in=7.0), "device")


def _digest(path):
    """Every file under `path`, names and bytes, as one digest."""
    h = hashlib.sha256()
    for root, dirs, files in os.walk(path):
        dirs.sort()
        for f in sorted(files):
            h.update(os.path.relpath(os.path.join(root, f), path).encode())
            with open(os.path.join(root, f), "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()


def _select(ws, tab, cart):
    ws.home.set_home_tab(tab)
    g = ws.launcher
    g.sel = [it.get("path") for it in g.items].index(cart["path"])
    return g


def _game(ws):
    return next(c for c in ws.carts.all if c["path"].endswith("/moybyte.star_catcher.moy"))


def _calc(ws):
    return next(c for c in ws.carts.all if c["path"].endswith("/moybyte.calc.moy"))


def _input_frame(ws):
    """The frame after an input reached the Editor's tab: it arms the idle
    debounce (`console_input`), and the frame's tick asks it."""
    ws.history.edit_ms = _ticks_ms()
    ws.history.idle_tick(ws.editor_app)


def _paint_a_pixel(ws):
    ws.editor_app.set_tab("paint")
    pe = ws.paint
    pe.n = 0
    pe.color = 11 if ws.sheet.pget(0, 0) != 11 else 12
    pe.paint(0, 0)


def _owns(ws):
    return [c["path"] for c in ws.carts.all if ws.carts.is_own(c)]


def test_the_shell_apps_carry_the_flag_and_the_games_do_not(tmp_path):
    ws = _ws(tmp_path)
    flagged = {c["path"].rsplit("/", 1)[-1] for c in ws.carts.all if c.get("read_only")}
    assert "moybyte.calc.moy" in flagged
    assert all(c.get("type") == "app" for c in ws.carts.all if c.get("read_only"))
    assert not any(c.get("read_only") for c in ws.carts.all if c.get("type") == "game")


def test_look_inside_opens_a_flagged_app_read_only(tmp_path):
    ws = _ws(tmp_path)
    calc = _calc(ws)
    g = _select(ws, "apps", calc)
    assert ws.launcher_layer.zone_verbs() == ("open", "inside")
    ws.home.change_selected(g)
    assert ws.cart["path"] == calc["path"] and ws.run.project.read_only
    assert not ws.editor_app.unsaved()
    ws.home.go_home()
    g = _select(ws, "make", calc)
    assert ws.launcher_layer.zone_verbs()[:2] == ("new", "inside")
    ws.home.launch_selected(g)                # Make's tap, the same door
    assert ws.cart["path"] == calc["path"] and ws.run.project.read_only


def test_a_shipped_game_opens_to_change(tmp_path):
    """No flag: a seed game is there to be changed, and its Change opens it
    editable in place, its edit committed."""
    ws = _ws(tmp_path)
    game = _game(ws)
    g = _select(ws, "games", game)
    assert ws.launcher_layer.zone_verbs() == ("play", "change", "search")
    ws.home.change_selected(g)
    assert ws.cart["path"] == game["path"] and not ws.run.project.read_only
    shipped = _digest(game["path"])
    _paint_a_pixel(ws)
    _input_frame(ws)
    assert not ws.confirm.open and ws.editor_app.unsaved()
    ws.editor_app.save_current()
    assert _digest(game["path"]) != shipped and _owns(ws) == []


def test_an_edit_on_a_flagged_app_is_taken_back_and_offers_make_my_own(tmp_path):
    ws = _ws(tmp_path)
    calc = _calc(ws)
    shipped = _digest(calc["path"])
    ws.home.edit(calc)
    before = ws.sheet.pget(0, 0)
    _paint_a_pixel(ws)
    assert ws.sheet.dirty
    _input_frame(ws)
    assert ws.confirm.open and ws.confirm.verb == "make_own"
    assert ws.confirm.title == SHIPPED_TITLE
    assert not ws.editor_app.unsaved() and ws.sheet.pget(0, 0) == before
    ws.confirm.cancel()
    # a field on Config, and every exit path's commit, write nothing
    key = next(iter(ws.run.project.config), None)
    if key is not None:
        ws.run.project.config[key] = "changed"
    ws.editor_app.save_current()
    ws.editor_app.leave()                     # Play stays allowed
    ws.home.go_home()
    assert _digest(calc["path"]) == shipped


def test_typing_in_a_flagged_apps_code_is_taken_back(tmp_path):
    ws = _ws(tmp_path)
    calc = _calc(ws)
    shipped = _digest(calc["path"])
    ws.home.edit(calc)
    ws.editor_app.set_tab("code")
    drv = ConsoleDriver(ws)
    drv.frame(1 / 30)
    src = ws.editor.text()
    for ch in "xyz":
        drv.type_char(ord(ch))
        drv.frame(1 / 30)
    assert ws.confirm.open and ws.confirm.verb == "make_own"
    assert ws.editor.text() == src
    ws.history.undo()                     # no journal walk over a shipped cart
    ws.editor_app.save_current()
    assert _digest(calc["path"]) == shipped


def test_make_my_own_opens_the_users_copy_without_the_flag(tmp_path):
    ws = _ws(tmp_path)
    calc = _calc(ws)
    shipped = _digest(calc["path"])
    ws.home.edit(calc)
    _paint_a_pixel(ws)
    _input_frame(ws)
    ws.confirm.answer()
    ConsoleDriver(ws).frame(1 / 30)        # the answer runs at the frame's tail
    own = ws.cart
    assert own["path"] != calc["path"] and ws.carts.is_own(own)
    assert not own.get("read_only") and not ws.run.project.read_only
    with open(os.path.join(own["path"], "manifest.json")) as f:
        assert "read_only" not in json.load(f).get("moybyte", {})
    _paint_a_pixel(ws)
    _input_frame(ws)
    assert not ws.confirm.open and ws.editor_app.unsaved()
    ws.editor_app.save_current()
    assert not ws.editor_app.unsaved()
    assert _digest(calc["path"]) == shipped
    assert _digest(own["path"]) != shipped
    # the copy is the one Make my own gives again, and the home offers Change on it
    assert ws.home.own_copy(calc)["path"] == own["path"]
    ws.home.go_home()
    _select(ws, "apps", own)
    assert ws.launcher_layer.zone_verbs() == ("open", "change")


def test_a_stroke_that_opened_the_card_never_answers_it(tmp_path):
    """The card's buttons take only a press that starts on them (the
    toolkit's tap, `ui_host.AppHost.point`): a paint stroke on the T-Deck's
    glass opens the card, goes on over Make my own and lifts there, and no
    copy is made; a tap on the button then makes it."""
    ws = ship_shelf(build_ws(tmp_path), "device")
    drv = ConsoleDriver(ws)
    calc = _calc(ws)
    ws.home.edit(calc)
    ws.editor_app.set_tab("paint")
    for _ in range(3):
        drv.frame(1 / 30)
    x, y = paint_grid_at(ws.paint_layer)
    drv.touch(x + 3, y + 3)
    drv.frame(1 / 30)
    assert ws.confirm.open and ws.confirm.verb == "make_own"
    bx, by, bw, bh = ws.confirm._host.box("Make my own")
    drv.touch_drag(bx + bw // 2, by + bh // 2)
    drv.frame(1 / 30)
    drv.touch_up()
    for _ in range(3):
        drv.frame(1 / 30)
    assert ws.confirm.open and ws.cart["path"] == calc["path"] and _owns(ws) == []
    drv.touch(bx + bw // 2, by + bh // 2)
    drv.frame(1 / 30)
    drv.touch_up()
    for _ in range(3):
        drv.frame(1 / 30)
    assert not ws.confirm.open and _owns(ws) == [ws.cart["path"]]


def test_a_press_held_while_the_card_opens_never_answers_it(tmp_path):
    """On the desk too: a press made before the card, held still while it
    opens with Make my own under it, lifts and answers nothing."""
    ws = _ws(tmp_path)
    drv = ConsoleDriver(ws)
    calc = _calc(ws)
    ws.home.edit(calc)
    ws.editor_app.set_tab("paint")
    for _ in range(3):
        drv.frame(1 / 30)
    ws.editor_app.offer_own()
    drv.frame(1 / 30)
    bx, by, bw, bh = ws.confirm._host.box("Make my own")
    ws.confirm.cancel()
    drv.frame(1 / 30)
    drv.touch(bx + bw // 2, by + bh // 2)
    drv.frame(1 / 30)
    ws.editor_app.offer_own()
    drv.frame(1 / 30)
    drv.touch_up()
    for _ in range(3):
        drv.frame(1 / 30)
    assert ws.confirm.open and ws.cart["path"] == calc["path"] and _owns(ws) == []


def test_see_why_on_a_flagged_app_opens_it_read_only(tmp_path):
    """Every door into the Editor asks `Workstation.looks_inside`: the stop
    card's See why on a flagged app that crashed opens its code read-only,
    and an edit there is taken back; on the user's own copy it opens to
    change."""
    ws = _ws(tmp_path)
    drv = ConsoleDriver(ws)
    calc = _calc(ws)
    own = ws.carts.dup(calc)
    for cart in (calc, own):
        with open(os.path.join(cart["path"], "main.py"), "w") as f:
            f.write("def _draw():\n    cls(0)\n    boom()\n")
        ws.carts.rescan([cart["path"]])
    shipped = _digest(calc["path"])
    for cart, ro in ((calc, True), (own, False)):
        ws.home.go_home()
        ws.open(next(c for c in ws.carts.all if c["path"] == cart["path"]))
        for _ in range(3):
            drv.frame(1 / 30)
        assert ws.cart_error and ws.pause.open
        ws.pause.choose_row(ws.pause.SEE_WHY)   # the stop card's See why
        drv.frame(1 / 30)
        assert ws.menu_view == "code" and ws.run.project.read_only is ro
        ws.crash_popup = None             # read: See why's popover goes, as at a tap
        drv.type_char(ord("x"))
        drv.frame(1 / 30)
        assert ws.confirm.open is ro
        if ro:
            ws.confirm.cancel()
    assert _digest(calc["path"]) == shipped
