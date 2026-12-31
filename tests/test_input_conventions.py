"""The input conventions (#242), each driven through the real input path on
every path a desk keyboard and mouse take (`test_desk_keys.Keyboard`: the
simulator's driver, the browser page's events through
`web_input.apply_events`, a BLE keyboard's HID reports), and each answered
by the shared layer that owns it, not by one app.
"""

import os

import pytest

from runtime import files_app, moy_input as mi, ui_draw
from test_desk_keys import Keyboard, _code, _px, _sprite, path  # noqa: F401 (the fixture)
from ws_helpers import open_calc


# -- Ctrl+Shift+Z is redo, beside Ctrl+Y ----------------------------------------------

def test_ctrl_shift_z_types_ctrl_ys_byte():
    """The one place a key event becomes the byte every undo reads."""
    assert mi.typed(ord("Z") | (mi.CTRL | mi.SHIFT) << mi.MODS_AT) == 0x19
    assert mi.typed(ord("z") | mi.CTRL << mi.MODS_AT) == 0x1A


def test_ctrl_shift_z_redoes_on_the_sprite_tab(tmp_path, path):
    ws, kb = _sprite(tmp_path, path)
    kb.tap(ord("z"), mi.CTRL)
    assert _px(ws, 0, 0) == 0
    kb.tap(ord("Z"), mi.CTRL | mi.SHIFT)
    assert _px(ws, 0, 0) == 7, "Ctrl+Shift+Z redid the stroke"


def test_ctrl_shift_z_redoes_in_the_code_tab(tmp_path, path):
    ws, kb, ed = _code(tmp_path, path, "")
    for c in "ab":
        kb.tap(ord(c))
    kb.tap(ord("z"), mi.CTRL)
    assert ed.text() != "ab"
    kb.tap(ord("Z"), mi.CTRL | mi.SHIFT)
    assert ed.text() == "ab", "Ctrl+Shift+Z redid the typing"


# -- Home, End, PgUp and PgDn ------------------------------------------------------------

def test_home_and_end_reach_every_path_as_their_own_keys():
    from runtime import web_input  # noqa: F401 (the page's table is page_core.html's KC)
    assert (mi.KEY_PGUP, mi.KEY_PGDN, mi.KEY_HOME, mi.KEY_END) == (0x114, 0x115, 0x116, 0x117)
    assert mi.typed(mi.KEY_HOME) == 0 and mi.typed(mi.KEY_END) == 0, "they type no byte"


def test_home_end_and_ctrl_take_the_code_tabs_caret_to_the_line_and_text_ends(tmp_path, path):
    ws, kb, ed = _code(tmp_path, path, "ab\ncde\nf")
    ed.row, ed.col = 1, 1
    kb.tap(mi.KEY_END)
    assert (ed.row, ed.col) == (1, 3)
    kb.tap(mi.KEY_HOME)
    assert (ed.row, ed.col) == (1, 0)
    kb.tap(mi.KEY_END, mi.CTRL)
    assert (ed.row, ed.col) == (2, 1)
    kb.tap(mi.KEY_HOME, mi.CTRL)
    assert (ed.row, ed.col) == (0, 0)
    kb.tap(mi.KEY_END, mi.SHIFT)
    assert ed.selected_text() == "ab", "Shift+End selects to the line's end"


def test_pgdn_and_pgup_move_the_code_tabs_caret_a_view(tmp_path, path):
    ws, kb, ed = _code(tmp_path, path, "\n".join(str(n) for n in range(200)))
    ed.row, ed.col = 0, 0
    kb.tap(mi.KEY_PGDN)
    view = ed.ROWS - 1
    assert ed.row == view
    kb.tap(mi.KEY_PGUP)
    assert ed.row == 0


def test_home_and_end_move_a_notes_caret(tmp_path, path):
    from runtime import moy_carts
    from ws_helpers import build_ws, select_on_home
    ws = build_ws(tmp_path)
    moy_carts.save_file("docs", "clip", "abc\ndef", ws.carts_root)
    assert select_on_home(ws, "Notes") is not None
    ws.open()
    kb = Keyboard(ws, path)
    kb.frame(3)
    ws.run.player.tree.act("open_name", "clip")
    kb.frame(3)
    ed = ws.run.player.ns["ed"].ed
    ed.row, ed.col = 0, 1
    kb.tap(mi.KEY_END)
    assert (ed.row, ed.col) == (0, 3)
    kb.tap(mi.KEY_END, mi.CTRL)
    assert (ed.row, ed.col) == (1, 3)
    kb.tap(mi.KEY_HOME)
    assert (ed.row, ed.col) == (1, 0)


def _files_kb(tmp_path, path, n):
    from runtime import moy_carts
    from ws_helpers import build_ws, select_on_home
    ws = build_ws(tmp_path)
    for k in range(n):
        blob = moy_carts.encode_moyimg(8, 8, bytes((k % 16,)) * 64)
        moy_carts.save_file("drawings", "pic%02d" % k, blob, ws.carts_root)
    select_on_home(ws, "Files")
    ws.open()
    kb = Keyboard(ws, path)
    kb.frame(3)
    return ws, kb, ws.app("files")


def test_home_and_end_walk_a_page_of_stops_to_its_ends(tmp_path, path):
    """Files' places are a page of stops: End is the last, Home the first."""
    ws, kb, app = _files_kb(tmp_path, path, 0)
    first = app.engine.focus_key
    kb.tap(mi.KEY_END)
    last = app.engine.focus_key
    assert last != first and last.endswith("/open_place")
    kb.tap(mi.KEY_HOME)
    assert app.engine.focus_key == first


def test_pgdn_steps_a_page_of_rows_a_view_and_end_reaches_the_last(tmp_path, path):
    ws, kb, app = _files_kb(tmp_path, path, 40)
    kb.tap(mi.KEY_DOWN)
    kb.tap(mi.KEY_DOWN)
    kb.tap(0x0D)
    kb.frame(3)
    assert app.level == "files"
    top = app.engine.focus_key
    kb.tap(mi.KEY_PGDN)
    kb.frame(2)
    paged = app.engine.focus_key
    assert paged != top
    kb.tap(mi.KEY_END)
    kb.frame(20)
    assert app.engine.focus_key == files_app.row_id(39) + "/open", app.engine.focus_key
    kb.tap(mi.KEY_HOME)
    kb.frame(20)
    assert app.engine.focus_key == top


# -- Q and E (a gamepad's L and R), Ctrl+Tab: the Editor's tabs ---------------------------

def _editor_on(tmp_path, path, tab):
    from ws_helpers import build_ws
    ws = build_ws(tmp_path)
    ws.launcher.sel = 0
    ws.open_in_editor()
    ws.text.set_menu_view(tab)
    kb = Keyboard(ws, path)
    kb.frame(2)
    return ws, kb


def _tabs(ws):
    from runtime.editors import editor_app as ea
    return [t for t, _g in ea.ZONE_ITEMS if t in ea._OPENS and ws.editor_app._offers(t)]


@pytest.mark.parametrize("tab", ("map", "music", "cards"))
def test_q_and_e_step_the_editors_tabs(tmp_path, path, tab):
    ws, kb = _editor_on(tmp_path, path, tab)
    tabs = _tabs(ws)
    at = tabs.index(ws.editor_app.tab)
    kb.tap(ord("e"))
    assert ws.editor_app.tab == tabs[(at + 1) % len(tabs)]
    kb.tap(ord("q"))
    assert ws.editor_app.tab == tabs[at]


def test_ctrl_tab_and_ctrl_pgdn_step_the_editors_tabs(tmp_path, path):
    ws, kb = _editor_on(tmp_path, path, "map")
    tabs = _tabs(ws)
    at = tabs.index("map")
    kb.tap(0x09, mi.CTRL)
    assert ws.editor_app.tab == tabs[(at + 1) % len(tabs)]
    kb.tap(0x09, mi.CTRL | mi.SHIFT)
    assert ws.editor_app.tab == "map"
    kb.tap(mi.KEY_PGDN, mi.CTRL)
    assert ws.editor_app.tab == tabs[(at + 1) % len(tabs)]
    kb.tap(mi.KEY_PGUP, mi.CTRL)
    assert ws.editor_app.tab == "map"


def test_a_gamepads_shoulders_step_the_editors_tabs(tmp_path, monkeypatch):
    """The browser page's pad sends L and R as the `l` and `r` buttons
    (page_tail.js), which the router makes the tab keys."""
    from runtime import web_input, host_app, moy_input
    monkeypatch.setattr(host_app, "InputState", moy_input.InputTable)   # the boards' names
    ws, kb = _editor_on(tmp_path, "browser", "map")
    tabs = _tabs(ws)
    at = tabs.index("map")
    d = kb.drv
    for down in (True, False):
        web_input.apply_events([{"type": "hold", "name": "r", "down": down, "src": "gamepad"}],
                               d.input, d.pointer, on_hold=d.hold)
        kb.frame(1)
    kb.frame(1)
    assert ws.editor_app.tab == tabs[(at + 1) % len(tabs)]


def test_the_sprite_tab_keeps_q_and_e_for_its_sprites(tmp_path, path):
    ws, kb = _sprite(tmp_path, path)
    n = ws.paint.n
    kb.tap(ord("e"))
    assert ws.editor_app.tab == "paint" and ws.paint.n == n + 1


def test_q_and_e_step_junior_s_rail(tmp_path):
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True,
                                    first_variant="dark")
    ws.home.open_desk()
    cart = [c for c in ws.carts.all if c.get("title") == "Moy's Jump"][0]
    ws.open_in_editor(cart)
    kb = Keyboard(ws, "host")
    kb.frame(4)
    j = ws.editor_desk.junior_view()
    assert ws.editor_app.junior and j.tab == "rules"
    kb.tap(ord("e"))
    assert j.tab == "paint"
    kb.tap(ord("q"))
    kb.tap(ord("q"))
    assert j.tab == "music", "Q steps back round the rail"


# -- the right button: the menu of what is under it -------------------------------------

MICE = ("host", "browser")


def _right_click(drv, x, y, mouse):
    """The right button down and up at (x, y), on the simulator's path or
    the browser page's (its rdown/rup through web_input)."""
    from runtime import web_input
    for down in (True, False):
        if mouse == "host":
            drv.secondary(x, y, down)
        else:
            web_input.apply_events([{"type": "rdown" if down else "rup", "x": x, "y": y}],
                                   drv.input, drv.pointer, on_secondary=drv.secondary)
        drv.frame(1 / 30)


@pytest.mark.parametrize("mouse", MICE)
def test_a_right_click_on_a_home_card_opens_its_verbs_and_launches_nothing(tmp_path, mouse):
    from test_home_card_verbs import _card_centre, _select, _ws as _home_ws
    from ws_helpers import make_drv
    ws = _home_ws(tmp_path)
    drv = make_drv(ws)
    drv.frame(1 / 30)
    _select(ws, "make", "own")
    drv.frame(1 / 30)
    x, y = _card_centre(ws)
    _right_click(drv, x, y, mouse)
    assert ws.screen == "launcher", "a right click is never the finger"
    assert ws.sysmenu.open and ws.sysmenu.widget == "card"


@pytest.mark.parametrize("mouse", MICE)
def test_a_right_click_on_a_my_art_card_makes_it_current_and_opens_its_menu(tmp_path, mouse):
    from runtime import host_app, moy_carts
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    for name in ("comet", "rocket"):
        moy_carts.save_file("drawings", name, moy_carts.encode_moyimg(8, 8, bytes([8]) * 64),
                            ws.carts_root)
    drv = host_app.ConsoleDriver(ws)
    app = ws.app("myart")
    assert ws.spine.open_app(app)
    for _ in range(5):
        ws.mark_dirty()
        drv.frame(1 / 30)
    x, y, w, h = app.page_host().box("comet/open")
    app.focus_card("rocket")
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(1 / 30)
    assert app.cur == "rocket"
    _right_click(drv, x + w // 2, y + h // 2, mouse)
    drv.frame(1 / 30)
    assert app.cur == "comet" and app.menu, "the card under the click, its menu"
    assert ws.wm.top_kind() == "myart", "nothing opened in Paint"


def test_a_right_click_in_a_desk_window_focuses_it_and_opens_the_cards_menu(tmp_path):
    from runtime import host_app, moy_carts
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    for name in ("comet", "rocket"):
        moy_carts.save_file("drawings", name, moy_carts.encode_moyimg(8, 8, bytes([8]) * 64),
                            ws.carts_root)
    drv = host_app.ConsoleDriver(ws)
    app = ws.app("myart")
    assert ws.spine.open_app(app)
    for _ in range(5):
        ws.mark_dirty()
        drv.frame(1 / 30)
    win = ws.wm.windows["myart"]
    cx, cy, _w, _h = win.content_rect()
    # the two are saved in the same instant, so either may be listed first:
    # the click goes to the one not picked
    assert app.cur in ("comet", "rocket")
    other = "rocket" if app.cur == "comet" else "comet"
    x, y, w, h = app.page_host().box(other + "/open")
    _right_click(drv, cx + x + w // 2, cy + y + h // 2, "host")
    drv.frame(1 / 30)
    assert app.cur == other and app.menu


# -- Esc: the topmost transient, else a step back, in play the pause --------------------

def _esc(kb):
    """Esc on the keyboard's path: the simulator's (`ConsoleDriver.escape`),
    the browser page's `esc` event, a BLE keyboard's HID usage."""
    from runtime import web_input
    if kb.path == "host":
        kb.drv.escape()
    elif kb.path == "browser":
        web_input.apply_events([{"type": "esc"}], kb.drv.input, kb.drv.pointer,
                               on_esc=kb.drv.escape)
    else:
        kb.down(0x1B)
        kb.frame()
        kb.up(0x1B)
    kb.frame(2)


def test_esc_closes_the_sprite_tabs_popover_and_stays_on_the_tab(tmp_path, path):
    ws, kb = _sprite(tmp_path, path)
    kb.tap(ord("m"))
    layer = ws.editor_layer()
    assert layer._pop == "more"
    _esc(kb)
    assert ws.menu_view == "paint" and ws.wm.input_kind() == "menu"
    assert not ws.input_policy.has_page(ws.editor_layer()), "Esc closed the popover"


def test_esc_closes_a_note_and_stays_in_notes(tmp_path, path):
    from runtime import moy_carts
    from ws_helpers import build_ws, select_on_home
    ws = build_ws(tmp_path)
    moy_carts.save_file("docs", "clip", "abc", ws.carts_root)
    assert select_on_home(ws, "Notes") is not None
    ws.open()
    kb = Keyboard(ws, path)
    kb.frame(3)
    ws.run.player.tree.act("open_name", "clip")
    kb.frame(3)
    assert ws.run.player.ns["ed"] is not None
    _esc(kb)
    kb.frame(2)
    assert ws.run.player.ns["ed"] is not None, "in text Esc first drops the text's focus"
    _esc(kb)
    kb.frame(2)
    assert ws.run.player.ns["ed"] is None, "then Esc closes the note"
    assert ws.screen == "desktop", "and Notes stays open"


def test_esc_in_the_code_drops_its_selection_before_it_leaves(tmp_path, path):
    """In text Esc dismisses before it navigates (§5.1 rule 4): the Code
    tab's selection goes first, the code kept, and the tab stays."""
    ws, kb = _editor_on(tmp_path, path, "code")
    ed = ws.editor
    text = "\n".join(ed.lines)
    kb.tap(ord("a"), mi.CTRL)
    kb.frame(2)
    assert ed.has_selection()
    _esc(kb)
    kb.frame(2)
    assert not ed.has_selection() and "\n".join(ed.lines) == text
    assert ws.menu_view == "code" and ws.wm.input_kind() == "menu", "the tab stays"


def test_esc_pauses_a_game_that_declares_no_input(tmp_path, path):
    from ws_helpers import build_ws, open_cart
    ws = build_ws(tmp_path)
    open_cart(ws, "Star Catcher")
    kb = Keyboard(ws, path)
    kb.frame(3)
    _esc(kb)
    assert ws.pause.open, "Esc in play is the pause menu"
    _esc(kb)
    assert not ws.pause.open, "and Esc resumes"


# -- the right button on the rest of the surfaces -----------------------------------------

from test_music_editor_ui import DT, _hit, _lanes_node, _menu, _on, desk, hh, lanes  # noqa: E402,F401 (the fixtures)


@pytest.mark.parametrize("mouse", MICE)
def test_a_right_click_on_a_music_slot_opens_its_menu(lanes, mouse):
    """The lanes' canvas is handed a "menu" event (`uitree_c.CEngine.context`)."""
    ws, drv, mu, me = lanes
    x, y = _on(mu.page, _lanes_node(mu), _hit(mu.view, mu._lanes_key, "slot", (2, 0)))
    _right_click(drv, x, y, mouse)
    drv.frame(DT)
    assert me.slot == 2 and _menu(ws)[0] == "copy"


def test_a_right_click_on_a_desk_song_slot_opens_its_menu(desk):
    ws, drv, mu, me = desk
    part = ws.editor_desk.part("song")
    x, y = _on(part, "0/slots", _hit(mu.view, "lanes:0", "slot", (1, 1)))
    cx, cy, _w, _h = ws.wm.windows["menu"].content_rect()
    _right_click(drv, cx + x, cy + y, "host")
    drv.frame(DT)
    assert (me.slot, me.lane) == (1, 1) and _menu(ws)[0] == "copy"


def _grid_xy(ws, lx, ly):
    """Pixel (lx, ly) of the sprite tab's grid on the glass."""
    pl = ws.paint_layer
    r = pl.rect_of("grid")
    c = pl._cell()
    return r[0] + pl.layout.gm + lx * c + c // 2, r[1] + pl.layout.gmv + ly * c + c // 2


@pytest.mark.parametrize("mouse", MICE)
def test_a_right_click_on_the_sprite_grid_picks_its_colour_and_draws_nothing(tmp_path, mouse):
    ws, kb = _sprite(tmp_path, "host")
    ws.paint.color = 3
    _right_click(kb.drv, *_grid_xy(ws, 0, 0), mouse)
    assert ws.paint.color == 7, "the colour under it"
    _right_click(kb.drv, *_grid_xy(ws, 1, 0), mouse)
    assert ws.paint.color == 0 and _px(ws, 1, 0) == 0 and _px(ws, 0, 0) == 7


def _paint(tmp_path, **kw):
    from runtime import host_app
    from ws_helpers import build_ws
    ws = build_ws(tmp_path, **kw)
    drv = host_app.ConsoleDriver(ws)
    app = ws.app("artwork")
    assert ws.spine.open_app(app)
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(1 / 30)
    return ws, drv, app


def _doc_xy(app, d):
    """The drawing's pixel `d` pixels into the view, and its middle on the
    app's surface."""
    x, y, _w, _h, sx, sy, _sw, _sh, q = app._spec()
    p = (sx + d, sy + d)
    gx, gy = app._to_glass(p)
    return p, (gx + q // 128, gy + q // 128)


@pytest.mark.parametrize("mouse", MICE)
def test_a_right_click_on_a_paint_drawing_picks_its_colour(tmp_path, mouse):
    ws, drv, app = _paint(tmp_path)
    p, at = _doc_xy(app, 5)
    app.doc.put(p[0], p[1], 11)
    app.color = 3
    _right_click(drv, *at, mouse)
    assert app.color == 11 and app.doc.get(p[0], p[1]) == 11
    assert ws.wm.top_kind() == "artwork"


def _desk_ws(tmp_path):
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    drv = host_app.ConsoleDriver(ws)
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(1 / 30)
    return ws, drv


def _menu_words(ws):
    return [r[4] for r in ws.sysmenu.items if r[0] == "item"]


def _pick(ws, word):
    m = ws.sysmenu
    m.sel = next(i for i, r in enumerate(m.items) if r[0] == "item" and r[4] == word)
    m.activate()


def test_a_right_click_on_a_title_strip_opens_the_windows_menu(tmp_path):
    ws, drv = _desk_ws(tmp_path)
    app = ws.app("files")
    assert ws.spine.open_app(app)
    drv.frame(1 / 30)
    win = ws.wm.windows["files"]
    _right_click(drv, win.x + win.w // 3, win.y + win.title_h // 2, "host")
    assert ws.sysmenu.open and _menu_words(ws) == ["Minimise", "Full screen", "Close"]
    assert ws.wm.top_kind() == "files", "the strip's press dragged and closed nothing"
    _pick(ws, "Minimise")
    drv.frame(1 / 30)
    assert win.minimized


def test_a_right_click_on_a_taskbar_chip_opens_its_windows_menu(tmp_path):
    ws, drv = _desk_ws(tmp_path)
    assert ws.spine.open_app(ws.app("files"))
    for _ in range(2):
        ws.mark_dirty()
        drv.frame(1 / 30)
    key, r, _label = next(c for c in ws.wm.chip_rects() if c[0] == "files")
    _right_click(drv, r[0] + r[2] // 2, r[1] + r[3] // 2, "host")
    assert ws.sysmenu.open and "Close" in _menu_words(ws)
    assert not ws.wm.windows["files"].minimized, "the chip's tap was not made"
    _pick(ws, "Close")
    drv.frame(1 / 30)
    assert "files" not in ws.wm.windows


def test_a_right_click_on_the_desk_offers_theme_and_wallpaper_and_on_a_tile_open(tmp_path):
    ws, drv = _desk_ws(tmp_path)
    back = ws.wm._backdrop_layer
    key, box, _lr, label, _cart = next(t for t in back._icon_rects() if t[0] == "files")
    _right_click(drv, box[0] + box[2] // 2, box[1] + box[3] // 2, "host")
    assert ws.sysmenu.open and _menu_words(ws) == ["Open"]
    assert ws.sysmenu.items[0][4] == label
    _pick(ws, "Open")
    for _ in range(3):
        drv.frame(1 / 30)
    assert "files" in ws.wm.windows
    d = ws.wm.desk_rect()
    _right_click(drv, d[0] + d[2] - 40, d[1] + d[3] - 40, "host")
    assert ws.sysmenu.open and _menu_words(ws) == ["Theme and wallpaper"]


def _files_with(tmp_path, *names):
    from runtime import moy_carts
    from ws_helpers import build_ws, select_on_home
    ws = build_ws(tmp_path)
    for n in names:
        moy_carts.save_file("docs", n, "hi", ws.carts_root)
        # one second in the past for all: a listing sorts newest first by the
        # second (moy_ufiles.h), so they list by name, and a file the test
        # makes lists before them, wherever the wall clock's seconds turn
        p = moy_carts.file_path("docs", n, ws.carts_root)
        os.utime(p, (1000, 1000))
    from runtime import host_app
    select_on_home(ws, "Files")
    ws.open()
    drv = host_app.ConsoleDriver(ws)
    app = ws.app("files")
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(1 / 30)
    app.open_place(files_app.DOCUMENTS, keep=names[0], show=True)
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(1 / 30)
    return ws, drv, app


def _row_mid(host, rid):
    x, y, w, h = host.box(rid)
    return x + w // 2, y + h // 2


@pytest.mark.parametrize("mouse", MICE)
def test_a_right_click_on_a_files_row_makes_it_current_and_opens_its_verbs(tmp_path, mouse):
    ws, drv, app = _files_with(tmp_path, "alpha", "beta")
    i = app.names_shown().index("beta")
    _right_click(drv, *_row_mid(app.page_host(), files_app.row_id(i) + "/open"), mouse)
    drv.frame(1 / 30)
    s = app.engine.s._v
    assert app.sel_name() == "beta" and s["menu"] and s["menu_title"] == "beta"
    assert ws.wm.top_kind() == "files", "nothing opened"
    eng = app.engine
    a = eng.actions["v_copy"]
    eng.run_action(a, eng.args_for(a), "the menu's Duplicate")
    assert not s["menu"]


def _notes_with(tmp_path, *names):
    from runtime import host_app, moy_carts
    from ws_helpers import build_ws, select_on_home
    ws = build_ws(tmp_path)
    for n in names:
        moy_carts.save_file("docs", n, "body", ws.carts_root)
    assert select_on_home(ws, "Notes") is not None
    ws.open()
    drv = host_app.ConsoleDriver(ws)
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(1 / 30)
    return ws, drv


def test_a_right_click_on_a_notes_row_opens_its_menu(tmp_path):
    ws, drv = _notes_with(tmp_path, "plans", "ideas")
    tree = ws.run.player.tree
    s = tree.engine.s._v
    row = next(r for r in s["notes"] if r.name == "ideas")
    x, y, w, h = ws.run.player.face.host().box(row._f[row._m.key] + "/open")
    _right_click(drv, x + w // 2, y + h // 2, "host")
    drv.frame(1 / 30)
    assert s["menu"] and s["cur"] == "ideas" and s["menu_title"] == "Ideas"
    assert ws.run.player.ns["ed"] is None, "the note did not open"


# -- a finger's long press: the same menus ------------------------------------------------

def _fingers(ws):
    """The console's glass takes a finger, as a board's and a phone page's
    do (`web_boot.WEB_TOUCH_INPUTS`): a touch makes touch the input in use."""
    ws.use_inputs((("touch", "touch"), ("local", "keys")))


def _long_press(drv, x, y, frames=20):
    drv.touch(x, y)
    for _ in range(frames):
        drv.frame(1 / 30)
    drv.touch_up()
    for _ in range(2):
        drv.frame(1 / 30)


def test_a_long_press_on_a_my_art_card_opens_its_menu_and_its_release_opens_nothing(tmp_path):
    from runtime import host_app, moy_carts
    from runtime.input_policy import LONG_PRESS_MS
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _fingers(ws)
    for name in ("comet", "rocket"):
        moy_carts.save_file("drawings", name, moy_carts.encode_moyimg(8, 8, bytes([8]) * 64),
                            ws.carts_root)
    drv = host_app.ConsoleDriver(ws)
    app = ws.app("myart")
    assert ws.spine.open_app(app)
    for _ in range(5):
        ws.mark_dirty()
        drv.frame(1 / 30)
    x, y, w, h = app.page_host().box("rocket/open")
    _long_press(drv, x + w // 2, y + h // 2, frames=LONG_PRESS_MS * 30 // 1000 + 3)
    assert app.cur == "rocket" and app.menu
    assert ws.wm.top_kind() == "myart", "the release opened nothing in Paint"


def test_a_short_press_on_a_my_art_card_opens_no_menu(tmp_path):
    from runtime import host_app, moy_carts
    from runtime.input_policy import LONG_PRESS_MS
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _fingers(ws)
    moy_carts.save_file("drawings", "comet", moy_carts.encode_moyimg(8, 8, bytes([8]) * 64),
                        ws.carts_root)
    drv = host_app.ConsoleDriver(ws)
    app = ws.app("myart")
    assert ws.spine.open_app(app)
    for _ in range(5):
        ws.mark_dirty()
        drv.frame(1 / 30)
    x, y, w, h = app.page_host().box("comet/open")
    _long_press(drv, x + w // 2, y + h // 2, frames=LONG_PRESS_MS * 30 // 1000 - 5)
    assert not app.menu


def test_a_long_press_on_a_title_strip_opens_the_windows_menu(tmp_path):
    ws, drv = _desk_ws(tmp_path)
    _fingers(ws)
    assert ws.spine.open_app(ws.app("files"))
    drv.frame(1 / 30)
    win = ws.wm.windows["files"]
    at = (win.x, win.y)
    _long_press(drv, win.x + win.w // 3, win.y + win.title_h // 2)
    assert ws.sysmenu.open and "Minimise" in _menu_words(ws)
    assert (win.x, win.y) == at


def test_a_mouse_held_still_opens_no_menu(tmp_path):
    """A mouse has its right button: a held left one is a press, never a menu."""
    ws, drv = _desk_ws(tmp_path)
    assert ws.spine.open_app(ws.app("files"))
    drv.frame(1 / 30)
    win = ws.wm.windows["files"]
    x, y = win.x + win.w // 3, win.y + win.title_h // 2
    drv.touch(x, y)
    for _ in range(25):
        drv.frame(1 / 30)
    drv.touch_up()
    drv.frame(1 / 30)
    assert not ws.sysmenu.open


# -- the wheel and Ctrl+wheel zoom the pixel editors ------------------------------------

@pytest.mark.parametrize("mods", (0, mi.CTRL))
def test_the_wheel_over_the_sprite_grid_steps_its_zoom(tmp_path, mods):
    ws, kb = _sprite(tmp_path, "host")
    pe = ws.paint
    assert pe.size == 1
    kb.drv.hover(*_grid_xy(ws, 2, 2))
    kb.drv.wheel(0, 1, mods)
    kb.frame(2)
    assert pe.size == 2, "the wheel down: further out, a larger sprite"
    kb.drv.wheel(0, -1, mods)
    kb.frame(2)
    assert pe.size == 1
    kb.drv.wheel(0, -1, mods)
    kb.frame(2)
    assert pe.size == 1, "the closest stays"


@pytest.mark.parametrize("mods", (0, mi.CTRL))
def test_the_wheel_over_a_paint_drawing_zooms_about_the_pointer(tmp_path, mods):
    ws, drv, app = _paint(tmp_path, sys_size=(1024, 600), panel_diagonal_in=7.0)
    app.zoom = 8                        # 2x: the drawing overflows the view both ways
    for _ in range(2):
        ws.mark_dirty()
        drv.frame(1 / 30)
    _p, at = _doc_xy(app, 60)
    p = app._to_doc(*at)
    q = app._scale()
    drv.hover(*at)
    drv.wheel(0, -1, mods)
    for _ in range(2):
        drv.frame(1 / 30)
    assert app._scale() > q, "the wheel up: closer"
    assert app._to_doc(*at) == p, "the pixel under the pointer stays under it"
    q = app._scale()
    drv.wheel(0, 1, mods)
    for _ in range(2):
        drv.frame(1 / 30)
    assert app._scale() < q, "the wheel down: further out"


@pytest.mark.parametrize("dx,dy,mods", ((1, 0, 0), (0, 1, mi.SHIFT)))
def test_shift_wheel_and_the_wheel_across_pan_a_paint_drawing(tmp_path, dx, dy, mods):
    """The wheel across, and Shift+wheel, move the drawing across under the
    view (the Map's and the Scene's pan), at the scale it has."""
    ws, drv, app = _paint(tmp_path, sys_size=(1024, 600), panel_diagonal_in=7.0)
    app.zoom = 8                        # 2x: the drawing overflows the view both ways
    for _ in range(2):
        ws.mark_dirty()
        drv.frame(1 / 30)
    _p, at = _doc_xy(app, 60)
    q = app._scale()
    x0, y0 = app.pan
    drv.hover(*at)
    drv.wheel(dx, dy, mods)
    for _ in range(2):
        drv.frame(1 / 30)
    assert app.pan[0] > x0 and app.pan[1] == y0, "the notch right: the drawing across"
    assert app._scale() == q, "a pan zooms nothing"
    drv.wheel(-dx, -dy, mods)
    for _ in range(2):
        drv.frame(1 / 30)
    assert app.pan == [x0, y0]


# -- a gamepad held at the simulator ----------------------------------------------------

def test_a_gamepad_at_the_simulator_presses_the_boards_buttons_and_types_q_and_e(tmp_path):
    import os
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
    import simulate_desktop as sim
    args = sim.parse_args(["--save-dir", str(tmp_path / "carts")])
    ws = sim.build_workstation(args)
    ws.system.delete("setup")           # a new save dir's first-run setup is not this test's
    from runtime import host_app
    drv = host_app.ConsoleDriver(ws)
    drv.frame(1 / 30)
    pads = sim.Pads()
    sim.pad_apply(drv, pads.events(True, {"x", "start"}))
    assert ws.input_kinds.get("gamepad") == "pad"
    ws.input.begin_frame()
    assert ws.input.held("x") and ws.input.held("start")
    sim.pad_apply(drv, pads.events(True, set()))
    ws.input.begin_frame()
    assert not ws.input.held("x")
    ws.launcher.sel = 0
    ws.open_in_editor()
    ws.text.set_menu_view("map")
    drv.frame(1 / 30)
    tabs = _tabs(ws)
    at = tabs.index("map")
    sim.pad_apply(drv, pads.events(True, {"r"}))
    drv.frame(1 / 30)
    assert ws.editor_app.tab == tabs[(at + 1) % len(tabs)], "R steps the tab"
    sim.pad_apply(drv, pads.events(False, set()))
    assert "gamepad" not in (ws.input_kinds or {})


# -- a double click on a title strip ----------------------------------------------------

def _click_at(drv, x, y):
    drv.touch(x, y)
    drv.frame(1 / 30)
    drv.touch_up()
    drv.frame(1 / 30)


def test_a_double_click_on_a_title_strip_toggles_full_screen_and_back(tmp_path):
    ws, drv = _desk_ws(tmp_path)
    assert ws.spine.open_app(ws.app("files"))
    drv.frame(1 / 30)
    win = ws.wm.windows["files"]
    at = (win.x, win.y, win.w, win.h)
    x, y = win.x + win.w // 3, win.y + win.title_h // 2
    _click_at(drv, x, y)
    assert not win.full(), "one click on the strip is a press, not full screen"
    _click_at(drv, x, y)
    assert win.full()
    hx, hy = win.x + 6, win.y + ws.wm.row_h() // 2
    assert ws.wm._on_row_head(win, hx, hy)
    _click_at(drv, hx, hy)
    _click_at(drv, hx, hy)
    assert not win.full() and (win.x, win.y, win.w, win.h) == at


def test_two_slow_clicks_on_a_title_strip_are_two_presses(tmp_path, monkeypatch):
    from runtime import wm_route, ui_draw
    clock = [1000]
    monkeypatch.setattr(wm_route, "_ticks_ms", lambda: clock[0])
    ws, drv = _desk_ws(tmp_path)
    assert ws.spine.open_app(ws.app("files"))
    drv.frame(1 / 30)
    win = ws.wm.windows["files"]
    x, y = win.x + win.w // 3, win.y + win.title_h // 2
    _click_at(drv, x, y)
    clock[0] += ui_draw.DOUBLE_MS
    _click_at(drv, x, y)
    assert not win.full()
    clock[0] += ui_draw.DOUBLE_MS // 2
    _click_at(drv, x, y)
    assert win.full(), "the second press is the first of a double click"


# -- Files: F2 renames and Ctrl+D duplicates the current row -----------------------------

def test_ctrl_d_duplicates_the_current_files_row(tmp_path, path):
    ws, _drv, app = _files_with(tmp_path, "alpha", "beta")
    kb = Keyboard(ws, path)
    kb.tap(ord("d"), mi.CTRL)
    kb.frame(2)
    assert app.names_shown() == ["alpha_2", "alpha", "beta"], "the copy is the newest"


def test_f2_asks_the_current_files_rows_new_name(tmp_path, path):
    ws, _drv, app = _files_with(tmp_path, "alpha", "beta")
    kb = Keyboard(ws, path)
    kb.tap(mi.KEY_F1 + 1)
    kb.frame(2)
    assert app.dialog == "rename" and app.rename_text == "alpha"
    kb.tap(ord("d"), mi.CTRL)
    kb.frame(2)
    assert app.names_shown() == ["alpha", "beta"], "the dialog holds the keys: Ctrl+D is no duplicate"


def test_files_keys_act_only_where_the_files_show(tmp_path):
    ws, _drv, app = _files_with(tmp_path, "alpha", "beta")
    kb = Keyboard(ws, "host")
    app._in(files_app.back)
    kb.frame(2)
    kb.tap(ord("d"), mi.CTRL)
    kb.tap(mi.KEY_F1 + 1)
    kb.frame(2)
    assert app.names_shown() == ["alpha", "beta"] and app.dialog is None


# -- Ctrl+Left/Right step a word, Ctrl+Backspace and Ctrl+Delete delete one -------------

@pytest.mark.parametrize("desk", [False, True], ids=["handheld", "desk"])
def test_ctrl_backspace_and_ctrl_delete_delete_a_word_in_the_code_tab(tmp_path, path, desk):
    from test_desk_keys import _code_pane
    ws, kb, ed = (_code_pane if desk else _code)(tmp_path, path, "foo bar(baz)\nqux")
    ed.row, ed.col, ed.sel = 0, 7, None
    kb.tap(0x08, mi.CTRL)
    assert ed.lines[0] == "foo (baz)" and ed.col == 4
    kb.tap(0x7F, mi.CTRL)
    assert ed.lines[0] == "foo baz)" and ed.col == 4
    kb.tap(mi.KEY_RIGHT, mi.CTRL)
    assert ed.col == 7
    ed.row, ed.col = 1, 0
    kb.tap(0x08, mi.CTRL)
    assert ed.lines == ["foo baz)qux"], "at a line's start it joins the line above, as Backspace"
    kb.tap(ord("z"), mi.CTRL)
    assert ed.lines == ["foo baz)", "qux"], "the deletes are one undo step"


def _note(tmp_path, path, text):
    from runtime import moy_carts
    from ws_helpers import build_ws, select_on_home
    ws = build_ws(tmp_path)
    moy_carts.save_file("docs", "clip", text, ws.carts_root)
    assert select_on_home(ws, "Notes") is not None
    ws.open()
    kb = Keyboard(ws, path)
    kb.frame(3)
    ws.run.player.tree.act("open_name", "clip")
    kb.frame(3)
    return ws, kb, ws.run.player.ns["ed"].ed


def test_ctrl_left_and_right_step_a_notes_caret_a_word(tmp_path, path):
    ws, kb, ed = _note(tmp_path, path, "one two three\nfour")
    ed.row, ed.col = 0, 0
    kb.tap(mi.KEY_RIGHT, mi.CTRL)
    assert (ed.row, ed.col) == (0, 3)
    kb.tap(mi.KEY_RIGHT, mi.CTRL)
    assert (ed.row, ed.col) == (0, 7)
    kb.tap(mi.KEY_RIGHT, mi.CTRL | mi.SHIFT)
    assert ed.selected_text() == " three", "Shift extends the selection a word"
    kb.tap(mi.KEY_LEFT, mi.CTRL)
    assert (ed.row, ed.col) == (0, 8) and not ed.has_selection()


def _still(ws, kb):
    """The desk at rest: no banner's frames, none a page owes."""
    from ws_helpers import no_unlock_banner, quiesce
    no_unlock_banner(ws)
    quiesce(ws)
    kb.frame(6)
    assert not ws.animating(0)
    return ws.frame_state.frames_drawn


def test_a_key_that_types_nothing_reaches_a_still_note(tmp_path, path):
    """A page that draws on a change draws for a key event with no byte too
    (`PlayerFace._keys_active`), with nothing on the screen moving; a
    modifier held alone and a key let go draw nothing. On a stopped clock: a
    note saves itself 2.5 s after an edit, and draws to say so."""
    from ws_helpers import stopped_clock
    with stopped_clock(100000):
        _keys_reach_a_still_note(tmp_path, path)


def _keys_reach_a_still_note(tmp_path, path):
    ws, kb, ed = _note(tmp_path, path, "one two three")
    for code, mods, col, text in ((mi.KEY_RIGHT, mi.CTRL, 3, "one two three"),
                                  (0x7F, mi.CTRL, 3, "one three"),
                                  (0x08, mi.CTRL, 0, " three"),
                                  (mi.KEY_RIGHT, 0, 1, " three"),
                                  (mi.KEY_LEFT, 0, 0, " three")):
        _still(ws, kb)
        kb.tap(code, mods)
        assert (ed.col, ed.lines[0]) == (col, text)
    seen = []
    keys = ws.run.player.tree.engine.keys
    ws.run.player.tree.engine.keys = lambda i, *a: (seen.append(i.key_event & 0xFFFF), keys(i, *a))[1]
    _still(ws, kb)
    kb.tap(mi.KEY_F1 + 5)
    assert mi.KEY_F1 + 5 in seen
    drawn = _still(ws, kb)
    kb.mods(mi.CTRL)
    kb.frame(8)
    assert ws.frame_state.frames_drawn == drawn, "Ctrl held alone draws"
    kb.mods(0)
    kb.frame(4)
    assert ws.frame_state.frames_drawn == drawn


def test_ctrl_backspace_alone_arms_the_code_tabs_autosave(tmp_path, path):
    """An edit whose key types no byte is saved like one that types."""
    from test_desk_keys import _code
    ws, kb, ed = _code(tmp_path, path, "one two")
    ed.row, ed.col = 0, 7
    ws.history.edit_ms = None
    kb.tap(0x08, mi.CTRL)
    assert ed.lines[0] == "one " and ws.history.edit_ms


def test_ctrl_backspace_and_ctrl_delete_delete_a_word_in_a_note(tmp_path, path):
    ws, kb, ed = _note(tmp_path, path, "one two three")
    ed.row, ed.col = 0, 7
    kb.tap(0x08, mi.CTRL)
    assert ed.lines[0] == "one  three" and ed.col == 4
    kb.tap(0x7F, mi.CTRL)
    assert ed.lines[0] == "one " and ed.col == 4
    kb.tap(ord("z"), mi.CTRL)
    assert ed.lines[0] == "one two three"


# -- the home: Tab walks the shelf, the details' buttons and the tabs --------------------

def _home_part(ws, home):
    bl = ws.bar_layer
    if bl.focus is not None and bl.focus_where == "home":
        return "tabs"
    return "buttons" if home._button_focus is not None else "shelf"


HOMES = {"handheld": ({}, ["tabs", "shelf", "tabs"]),
         "p4": (dict(sys_size=(1024, 600), panel_diagonal_in=7.0), ["buttons", "tabs", "shelf"])}


@pytest.mark.parametrize("home", HOMES)
def test_tab_walks_the_homes_shelf_buttons_and_tabs_and_shift_tab_walks_back(tmp_path, path, home):
    """The handheld's home has no buttons beside its cards; a P4's console
    mode home has the details pane's."""
    from ws_helpers import build_ws
    kw, walk = HOMES[home]
    ws = build_ws(tmp_path, **kw)
    kb = Keyboard(ws, path)
    kb.frame(3)
    layer = ws.launcher_layer
    assert _home_part(ws, layer) == "shelf"
    seen = []
    for _ in range(3):
        kb.tap(0x09)
        seen.append(_home_part(ws, layer))
    assert seen == walk
    assert ws.launcher.tab == "games", "Tab onto the bar lands on the open tab and opens none"
    kb.tap(0x09, mi.SHIFT)
    assert _home_part(ws, layer) == walk[-2]
    kb.tap(0x09, mi.SHIFT)
    assert _home_part(ws, layer) == (walk[0] if home == "p4" else "tabs")


def test_tab_in_the_desks_projects_window_walks_its_shelf_and_buttons(tmp_path):
    from ws_helpers import build_desktop_ws
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    ws.home.open_desk()
    kb = Keyboard(ws, "host")
    kb.frame(3)
    ws.home.open_projects()
    kb.frame(4)
    home = ws.projects_layer
    assert ws.wm.focus_key == "projects"
    seen = []
    for _ in range(3):
        kb.tap(0x09)
        seen.append(_home_part(ws, home))
    assert seen == ["buttons", "shelf", "buttons"], "a window's tabs are its band's: Q and E"


# -- the desk with no window focused: its tiles by key, a press opens on release ---------

def test_the_desks_arrows_step_its_tiles_and_enter_opens_one(tmp_path, path):
    ws, _drv = _desk_ws(tmp_path)
    kb = Keyboard(ws, path)
    keys = [t[0] for t in ws.wm._backdrop_layer._icon_rects()]
    for code in (mi.KEY_DOWN, mi.KEY_DOWN, 13):
        kb.tap(code)
    kb.frame(3)
    assert list(ws.wm.windows) == [keys[2]]


def test_a_drag_that_starts_on_a_desk_tile_opens_nothing_and_a_tap_opens_on_release(tmp_path):
    ws, drv = _desk_ws(tmp_path)
    _key, box, *_ = next(t for t in ws.wm._backdrop_layer._icon_rects() if t[0] == "files")
    x, y = box[0] + box[2] // 2, box[1] + box[3] // 2
    drv.touch(x, y)
    drv.frame(1 / 30)
    assert not ws.wm.windows, "the press opens nothing"
    for k in range(1, 8):
        drv.touch_drag(x + 30 * k, y + 20 * k)
        drv.frame(1 / 30)
    drv.touch_up()
    for _ in range(3):
        drv.frame(1 / 30)
    assert not ws.wm.windows
    drv.touch(x, y)
    drv.frame(1 / 30)
    drv.touch_up()
    for _ in range(3):
        drv.frame(1 / 30)
    assert list(ws.wm.windows) == ["files"]


# -- Get Carts: the wheel over the licence scrolls it ------------------------------------

def test_the_wheel_over_get_carts_licence_scrolls_it(tmp_path):
    from runtime import host_app
    from test_cart_store import _shelves, _long_licence, _app_ws, _open, _lic_open
    from test_settings_scroll import _band
    gpl, mit, net = _shelves(tmp_path)
    _long_licence(gpl, net, "dm", "game.wad")
    ws, app = _app_ws(tmp_path, net, [gpl.url("index.json"), mit.url("index.json")])
    _open(ws, app)
    _lic_open(ws, app)
    drv = host_app.ConsoleDriver(ws)

    def frames(n=20):
        for _ in range(n):
            ws.mark_dirty()
            drv.frame(1 / 30)
    x, y, w, h = app.page_host().box("licence")
    drv.hover(x + w // 2, y + h // 2)
    frames(2)
    top = _band(ws)
    drv.wheel(0, 3)
    frames()
    assert _band(ws) != top, "a notch down scrolled the licence"
    drv.wheel(0, -3)
    frames()
    assert _band(ws) == top and app.phase == "licence"


# -- the desk's window keys: Super+Up, Super+Down, Super+W --------------------------------

def test_super_up_down_and_w_full_screen_restore_minimise_and_close_the_window(tmp_path, path):
    """Super+Up full screen, Super+Down back and then to its chip, Super+W
    closed: what the strip's buttons do, from every keyboard path. The
    arrow moves nothing in the window, and Super's tap opens no menu."""
    ws, _drv = _desk_ws(tmp_path)
    kb = Keyboard(ws, path)
    assert ws.spine.open_app(ws.app("files"))
    kb.frame()
    open_calc(ws)
    for _ in range(3):
        kb.frame()
    wm = ws.wm
    win = wm.windows["desktop"]
    at = (win.x, win.y, win.w, win.h)
    assert wm.focus_key == "desktop"
    kb.tap(mi.KEY_UP, mi.SUPER)
    assert win.full() and not ws.sysmenu.open, "Super+Up: full screen, and no menu"
    kb.tap(mi.KEY_UP, mi.SUPER)
    assert win.full(), "Super+Up again stays full screen"
    kb.tap(mi.KEY_DOWN, mi.SUPER)
    assert not win.full() and (win.x, win.y, win.w, win.h) == at
    kb.tap(mi.KEY_DOWN, mi.SUPER)
    assert win.minimized and wm.focus_key is None
    wm.bring_to_front("files")
    kb.frame()
    kb.tap(ord("w"), mi.SUPER)
    kb.frame(2)
    assert "files" not in wm.windows and not ws.sysmenu.open


def test_super_keys_do_nothing_with_no_window_focused(tmp_path):
    ws, _drv = _desk_ws(tmp_path)
    kb = Keyboard(ws, "host")
    assert ws.spine.open_app(ws.app("files"))
    kb.frame()
    ws.wm.move_focus(None)
    kb.tap(ord("w"), mi.SUPER)
    kb.tap(mi.KEY_UP, mi.SUPER)
    assert "files" in ws.wm.windows and not ws.wm.windows["files"].full()


# -- Ctrl+Z after Del: the item back out of the Trash ------------------------------------

def test_ctrl_z_after_del_brings_a_files_row_back(tmp_path, path):
    ws, _drv, app = _files_with(tmp_path, "alpha", "beta")
    kb = Keyboard(ws, path)
    app.select("beta")
    kb.tap(0x7F)
    kb.frame(2)
    assert app.names_shown() == ["alpha"]
    app.select("alpha")
    kb.tap(0x7F)
    kb.frame(2)
    assert app.names_shown() == []
    kb.tap(ord("z"), mi.CTRL)
    kb.frame(2)
    assert app.names_shown() == ["alpha"] and app.sel_name() == "alpha"
    kb.tap(ord("z"), mi.CTRL)
    kb.frame(2)
    assert app.names_shown() == ["alpha", "beta"] and app.sel_name() == "beta"
    kb.tap(ord("z"), mi.CTRL)
    kb.frame(2)
    assert app.names_shown() == ["alpha", "beta"], "nothing more to take back"


def test_ctrl_z_after_del_brings_a_my_art_drawing_back(tmp_path, path):
    from runtime import host_app, moy_carts
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    for name in ("comet", "rocket"):
        moy_carts.save_file("drawings", name, moy_carts.encode_moyimg(8, 8, bytes([8]) * 64),
                            ws.carts_root)
    app = ws.app("myart")
    assert ws.spine.open_app(app)
    kb = Keyboard(ws, path)
    kb.frame(5)
    app.focus_card("rocket")
    kb.frame(2)
    kb.tap(0x7F)
    kb.frame(2)
    assert "rocket" not in app.drawings
    kb.tap(ord("z"), mi.CTRL)
    kb.frame(2)
    assert "rocket" in app.drawings and app.cur == "rocket"
    trash, _err = app._files.trash_list()
    assert not trash


@pytest.mark.parametrize("key", [0x7F], ids=["del"])
def test_ctrl_z_after_del_brings_a_note_back(tmp_path, key):
    ws, _drv = _notes_with(tmp_path, "plans", "ideas")
    kb = Keyboard(ws, "host")
    s = ws.run.player.tree.engine.s._v
    names = lambda: [r.name for r in s["notes"]][1:]  # noqa: E731 (New note leads)
    kb.frame(2)
    assert sorted(names()) == ["ideas", "plans"]
    ws.run.player.tree.act("open_name", "plans")
    kb.frame(2)
    ws.run.player.tree.act("close")
    kb.frame(2)
    s["cur"] = "ideas"
    kb.frame()
    kb.tap(key)
    kb.frame(2)
    assert names() == ["plans"]
    kb.tap(ord("z"), mi.CTRL)
    kb.frame(2)
    assert sorted(names()) == ["ideas", "plans"] and s["cur"] == "ideas"


def test_del_in_an_open_note_on_the_desk_deletes_a_character_and_trashes_nothing(tmp_path):
    """On the desk the vault stands beside the open note: Del with the
    note's text holding the keys is the text's, never the list's Trash."""
    from test_notes_cart import _desk, _box, _tap
    ws, ns, drv = _desk(tmp_path)
    _tap(drv, _box(ws, "story/open"), finger=True)
    kb = Keyboard(ws, "host")
    kb.drv = drv
    ed = ns["ed"].ed
    text = ed.text()
    ed.row, ed.col = 0, 0
    ws.run.player.face.host().focus("note")
    kb.frame(2)
    kb.tap(0x7F)
    kb.frame(2)
    assert ed.text() == text[1:]
    assert [r.name for r in ws.run.player.tree.engine.s._v["notes"]][1:] == ["story"]


# -- one click rule: a click picks, a double click or Enter opens; a tap opens --------------

def _desk_app(tmp_path, app_id):
    from runtime import moy_carts
    from ws_helpers import build_desktop_ws
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    for n in ("alpha", "beta"):
        moy_carts.save_file("docs", n, "hi", ws.carts_root)
    for n in ("comet", "rocket"):
        moy_carts.save_file("drawings", n, moy_carts.encode_moyimg(8, 8, bytes([8]) * 64),
                            ws.carts_root)
    ws.home.open_desk()
    from runtime import host_app
    drv = host_app.ConsoleDriver(ws)
    app = ws.app(app_id)
    assert ws.spine.open_app(app)
    _frames(ws, drv)
    if app_id == "files":
        app.open_place(files_app.DOCUMENTS, keep="alpha", show=True)
        _frames(ws, drv)
    return ws, drv, app


def _frames(ws, drv, n=3):
    for _ in range(n):
        ws.mark_dirty()
        drv.frame(1 / 30)


def _item_at(ws, app_id, app, name):
    """Where item `name` stands on the glass, and the window it is in."""
    host = app.page_host()
    rid = files_app.row_id(app.names_shown().index(name)) + "/open" if app_id == "files" \
        else name + "/open"
    x, y, w, h = host.box(rid)
    cx, cy, _cw, _ch = ws.wm.windows[app_id].content_rect()
    return cx + x + w // 2, cy + y + h // 2


def _opened(ws, app_id):
    return [k for k in ws.wm.windows if k != app_id]


@pytest.mark.parametrize("app_id", ["files", "myart"])
def test_a_click_picks_an_item_and_a_double_click_opens_it(tmp_path, app_id):
    from runtime import ui_draw as _ud
    ws, drv, app = _desk_app(tmp_path, app_id)
    name = "beta" if app_id == "files" else "rocket"
    x, y = _item_at(ws, app_id, app, name)
    _ud.input_kind("keys")
    _click_at(drv, x, y)
    _frames(ws, drv)
    cur = app.sel_name() if app_id == "files" else app.cur
    assert cur == name and _opened(ws, app_id) == [], "one click picks, opens nothing"
    _frames(ws, drv, _ud.DOUBLE_MS * 30 // 1000 + 1)
    _click_at(drv, x, y)
    _frames(ws, drv)
    assert _opened(ws, app_id) == [], "a second click past DOUBLE_MS is a pick again"
    _frames(ws, drv, _ud.DOUBLE_MS * 30 // 1000 + 1)
    _click_at(drv, x, y)
    _click_at(drv, x, y)
    _frames(ws, drv)
    assert _opened(ws, app_id) != [], "a double click opens it"


def test_enter_opens_the_picked_file(tmp_path):
    ws, drv, app = _desk_app(tmp_path, "files")
    x, y = _item_at(ws, "files", app, "beta")
    ui_draw.input_kind("keys")
    _click_at(drv, x, y)
    _frames(ws, drv)
    kb = Keyboard(ws, "host")
    kb.drv = drv
    kb.tap(0x0D)
    _frames(ws, drv)
    assert _opened(ws, "files") != []


@pytest.mark.parametrize("app_id", ["files", "myart"])
def test_under_touch_a_tap_opens_an_item(tmp_path, app_id):
    ws, drv, app = _desk_app(tmp_path, app_id)
    x, y = _item_at(ws, app_id, app, "beta" if app_id == "files" else "rocket")
    try:
        ui_draw.input_kind("touch")
        _click_at(drv, x, y)
        _frames(ws, drv)
    finally:
        ui_draw.input_kind("keys")
    assert _opened(ws, app_id) != []


# -- ui.field: Delete forward, a click places the caret, Shift selects, Ctrl+A --------------

def _rename(tmp_path, path):
    """Files' Rename dialog over "alpha": an edit="open" field, its caret at
    the end, on keyboard path `path`."""
    ws, drv, app = _files_with(tmp_path, "alpha", "beta")
    kb = Keyboard(ws, path)
    kb.tap(mi.KEY_F1 + 1)
    kb.frame(2)
    assert app.dialog == "rename" and app.rename_text == "alpha"
    return ws, drv, kb, app


def test_delete_in_a_field_deletes_the_character_after_the_caret(tmp_path, path):
    ws, drv, kb, app = _rename(tmp_path, path)
    kb.tap(mi.KEY_HOME)
    kb.tap(0x7F)
    assert app.rename_text == "lpha"
    kb.tap(mi.KEY_END)
    kb.tap(0x7F)
    assert app.rename_text == "lpha", "Delete at the end deletes nothing"
    kb.tap(0x08)
    assert app.rename_text == "lph", "Backspace still deletes the one before"


def test_shift_arrows_select_in_a_field_and_a_key_replaces_the_selection(tmp_path, path):
    ws, drv, kb, app = _rename(tmp_path, path)
    kb.tap(mi.KEY_LEFT, mi.SHIFT)
    kb.tap(mi.KEY_LEFT, mi.SHIFT)
    kb.tap(ord("x"))
    assert app.rename_text == "alpx"
    kb.tap(mi.KEY_HOME, mi.SHIFT)
    kb.tap(0x7F)
    assert app.rename_text == "", "Delete takes the selection"


def test_an_arrow_ends_a_selection_at_its_end_that_way(tmp_path, path):
    ws, drv, kb, app = _rename(tmp_path, path)
    kb.tap(mi.KEY_HOME, mi.SHIFT)
    kb.tap(mi.KEY_RIGHT)
    kb.tap(ord("y"))
    assert app.rename_text == "alphay"
    kb.tap(mi.KEY_LEFT, mi.SHIFT)
    kb.tap(mi.KEY_LEFT)
    kb.tap(ord("z"))
    assert app.rename_text == "alphazy"


def test_ctrl_a_selects_a_fields_whole_text(tmp_path, path):
    ws, drv, kb, app = _rename(tmp_path, path)
    kb.tap(ord("a"), mi.CTRL)
    kb.tap(ord("q"))
    assert app.rename_text == "q"
    kb.tap(ord("a"), mi.CTRL)
    kb.tap(0x08)
    assert app.rename_text == ""


def test_a_paste_replaces_a_fields_selection(tmp_path):
    ws, drv, kb, app = _rename(tmp_path, "host")
    kb.tap(ord("a"), mi.CTRL)
    kb.drv.paste("omega")
    kb.frame(2)
    assert app.rename_text == "omega"


def test_a_click_in_a_field_places_its_caret(tmp_path):
    """A click at the field's left places the caret before the first
    letter, at its right after the last; Shift+click selects to it."""
    ws, drv, kb, app = _rename(tmp_path, "host")
    x, y, w, h = app.page_host().box("typed")
    cx = cy = 0
    drv = kb.drv
    _click_at(drv, cx + x + 2, cy + y + h - 4)
    kb.tap(ord("q"))
    assert app.rename_text == "qalpha"
    _click_at(drv, cx + x + w - 2, cy + y + h - 4)
    kb.tap(ord("z"))
    assert app.rename_text == "qalphaz"
    drv.set_mods(mi.SHIFT)
    _click_at(drv, cx + x + 2, cy + y + h - 4)
    drv.set_mods(0)
    kb.tap(0x7F)
    assert app.rename_text == "", "Shift+click selected from the caret to the start"


def test_a_fields_selection_draws_on_the_selection_ground(tmp_path):
    from collections import Counter
    ws, drv, kb, app = _rename(tmp_path, "host")
    x, y, w, h = app.page_host().box("typed")

    def ground():
        ws.mark_dirty()
        kb.frame(2)
        rgb, gw = bytes(kb.drv.rgb888()), ws.glass_canvas.w
        return Counter(rgb[(yy * gw + xx) * 3:(yy * gw + xx) * 3 + 3]
                       for yy in range(y, y + h) for xx in range(x, x + w))
    before = ground()
    kb.tap(ord("a"), mi.CTRL)
    after = ground()
    grown = [c for c in after if after[c] > before.get(c, 0) + 20]
    assert grown, "the selection drew its ground in the field"


# -- a pick list's create item is an action: one click or tap makes the thing ----------

@pytest.mark.parametrize("kind", ["keys", "touch"], ids=["mouse", "touch"])
def test_one_click_on_new_drawing_makes_one(tmp_path, kind):
    ws, drv, app = _desk_app(tmp_path, "myart")
    from runtime import myart_app
    x, y = _item_at(ws, "myart", app, myart_app.NEW)
    try:
        ui_draw.input_kind(kind)
        _click_at(drv, x, y)
        _frames(ws, drv)
    finally:
        ui_draw.input_kind("keys")
    assert "artwork" in _opened(ws, "myart"), "New drawing acted on one click"


@pytest.mark.parametrize("finger", [False, True], ids=["mouse", "touch"])
def test_one_click_on_new_note_asks_its_name(tmp_path, finger):
    from test_notes_cart import _desk, _box, _tap
    ws, ns, drv = _desk(tmp_path)
    _tap(drv, _box(ws, ns["NEW"] + "/open"), finger=finger)
    s = ws.run.player.tree.engine.s._v
    assert s["asking"] == "new", "New note acted on one click"
    ws.run.player.tree.act("cancel")
    drv.frame(1 / 30)
    _tap(drv, _box(ws, "story/open"), finger=finger)
    assert (ns["ed"] is not None) == finger, "a note itself: a click picks, a tap opens"


# -- Desk: hover and the wheel reach the window under the pointer ------------------------

def _two_windows(tmp_path):
    """My Art focused on the left, Files beside it on the right, unfocused,
    its Documents a list longer than its window."""
    from runtime import host_app, moy_carts
    ws, drv = _desk_ws(tmp_path)
    for n in range(40):
        moy_carts.save_file("docs", "doc%02d" % n, "hi", ws.carts_root)
    files = ws.app("files")
    assert ws.spine.open_app(files)
    drv.frame(1 / 30)
    files.open_place(files_app.DOCUMENTS, show=True)
    assert ws.spine.open_app(ws.app("myart"))
    drv.frame(1 / 30)
    wm = ws.wm
    art, fw = wm.windows["myart"], wm.windows["files"]
    art.x, fw.x = 0, 500
    wm.resize_window(art, 480, 500)
    wm.resize_window(fw, 500, 500)
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(1 / 30)
    assert wm.focus_key == "myart"
    return ws, drv, files, fw


def _glass_in(ws, rect):
    """The glass's bytes in rect (x, y, w, h)."""
    cv = ws.glass_canvas
    b = bytes(cv._buf)
    x, y, w, h = rect
    return b"".join(b[2 * (r * cv.w + x):2 * (r * cv.w + x + w)] for r in range(y, y + h))


def _settle(drv, n):
    for _ in range(n):
        drv.frame(1 / 30)


def test_the_wheel_over_an_unfocused_window_scrolls_it_and_leaves_the_focus(tmp_path):
    ws, drv, files, fw = _two_windows(tmp_path)
    cx, cy, cw, _ch = fw.content_rect()
    x, y, w, h = files.page_host().box(files_app.row_id(2) + "/open")
    rows = (cx + x, cy + y - 60, w, 300)            # the list's rows, clear of any toast
    drv.hover(cx + x + 40, cy + y + h // 2)
    _settle(drv, 3)
    top = _glass_in(ws, rows)
    ax, ay, aw, _ah = ws.wm.windows["myart"].content_rect()
    art = _glass_in(ws, (ax, ay, aw, 300))          # clear of any toast
    for _ in range(3):
        drv.wheel(0, 1)
        drv.frame(1 / 30)
    _settle(drv, 20)
    assert _glass_in(ws, rows) != top, "the wheel scrolled the list under the pointer"
    assert ws.wm.focus_key == "myart" and ws.wm.z_order[-1] == "myart", \
        "the window under the wheel took no focus and stayed behind"
    assert _glass_in(ws, (ax, ay, aw, 300)) == art
    settled = _glass_in(ws, rows)
    _settle(drv, 5)
    assert _glass_in(ws, rows) == settled, "the glide drew until it rested"
    for _ in range(3):
        drv.wheel(0, -1)
        drv.frame(1 / 30)
    _settle(drv, 20)
    assert _glass_in(ws, rows) == top


def test_a_mouse_over_an_unfocused_window_hovers_in_it_and_its_mark_goes_when_it_leaves(tmp_path):
    ws, drv, files, fw = _two_windows(tmp_path)
    cx, cy, cw, _ch = fw.content_rect()
    host = files.page_host()
    x, y, w, h = host.box(files_app.row_id(2) + "/open")
    rows = (cx, cy + y, cw, 300)
    drv.hover(cx + x + 40, cy + y + h // 2)        # rests on a row: no tool's tooltip
    _settle(drv, 3)
    rest = _glass_in(ws, rows)
    tools = (cx, cy + 360, cw, 70)                  # the foot's tools and their tooltips
    still = _glass_in(ws, tools)
    bx = by = None
    for gx in range(cx + cw - 40, cx + cw // 2, -6):       # the foot's tools, right to left
        drv.hover(gx, cy + 393)
        _settle(drv, 3)
        if _glass_in(ws, tools) != still:
            bx, by = gx, cy + 393
            break
    assert bx is not None, "a tool of the unfocused window's foot shows the pointer on it"
    assert ws.wm.focus_key == "myart"
    drv.hover(200, 300)                             # into the focused window
    _settle(drv, 3)
    assert _glass_in(ws, tools) == still, "the mark went with the pointer"
    assert _glass_in(ws, rows) == rest


# -- Code tab and a note: a held finger takes the word and offers Cut, Copy and Paste ----

def _code_at(ws, row, col):
    """The glass pixel of the Code tab's text at document (row, col): the
    handheld tab's, or on a desk its pane's, whose view is in its body's
    coordinates (the Editor's window's content at the glass's corner)."""
    rect, top, cell, lh, x0 = ws.layer_of("code").view()
    ox = oy = 0
    if ws.windowed_chrome:
        d = ws.editor_desk
        pane, r, _p = next(t for t in d.panes() if t[0] == ("code",))
        ox, oy = d._body(r, d._unit(), pane)[:2]
    return ox + x0 + col * cell + cell // 2, oy + rect[1] + (row - top) * lh + lh // 2


def _held(drv, x, y):
    from runtime.input_policy import LONG_PRESS_MS
    _long_press(drv, x, y, frames=LONG_PRESS_MS * 30 // 1000 + 3)


@pytest.mark.parametrize("desk", [False, True], ids=["handheld", "desk"])
def test_a_long_press_on_code_selects_the_word_and_offers_cut_copy_and_paste(tmp_path, path, desk):
    from test_desk_keys import _code, _code_pane
    ws, kb, ed = (_code_pane if desk else _code)(tmp_path, path, "abc def\nghi jkl")
    _fingers(ws)
    drv = kb.drv
    drv.frame(1 / 30)
    _held(drv, *_code_at(ws, 0, 5))
    assert ed.selected_text() == "def", "the held finger took the word under it"
    assert ws.sysmenu.open and _menu_words(ws) == ["Cut", "Copy", "Paste"]
    _pick(ws, "Cut")
    for _ in range(3):
        drv.frame(1 / 30)
    assert ed.lines == ["abc ", "ghi jkl"] and not ws.sysmenu.open
    _held(drv, *_code_at(ws, 1, 1))
    assert ed.selected_text() == "ghi"
    _pick(ws, "Paste")
    for _ in range(3):
        drv.frame(1 / 30)
    assert ed.lines == ["abc ", "def jkl"], "Paste put the cut word over the selection"


def test_a_held_finger_s_paste_with_nothing_copied_keeps_the_word(tmp_path):
    """Paste from the held finger's menu while the clipboard holds nothing
    leaves the word the finger took, selected as it was."""
    from test_desk_keys import _code
    ws, kb, ed = _code(tmp_path, "host", "abc def\nghi jkl")
    _fingers(ws)
    drv = kb.drv
    drv.frame(1 / 30)
    _held(drv, *_code_at(ws, 0, 5))
    assert ed.selected_text() == "def" and ed.paste_text() == ""
    _pick(ws, "Paste")
    for _ in range(3):
        drv.frame(1 / 30)
    assert list(ed.lines) == ["abc def", "ghi jkl"] and ed.selected_text() == "def"
    assert not ws.sysmenu.open


def test_a_right_click_in_a_selection_keeps_it_and_offers_the_menu(tmp_path):
    from test_desk_keys import _code
    ws, kb, ed = _code(tmp_path, "host", "abc def ghi")
    drv = kb.drv
    ed.row, ed.col = 0, 0
    ed.sel = (0, 0)
    ed.col = 7                                   # "abc def" selected
    ws.mark_dirty()
    drv.frame(1 / 30)
    _right_click(drv, *_code_at(ws, 0, 5), "host")
    assert ed.selected_text() == "abc def" and _menu_words(ws) == ["Cut", "Copy", "Paste"]


def test_a_held_finger_that_moves_on_code_still_pans(tmp_path):
    from test_desk_keys import _code
    ws, kb, ed = _code(tmp_path, "host", "\n".join("line %d" % n for n in range(80)))
    _fingers(ws)
    drv = kb.drv
    drv.frame(1 / 30)
    x, y = _code_at(ws, 3, 2)
    drv.touch(x, y)
    drv.frame(1 / 30)
    for n in range(1, 25):
        drv.touch_drag(x, y - 2 * n)
        drv.frame(1 / 30)
    drv.touch_up()
    for _ in range(3):
        drv.frame(1 / 30)
    assert not ws.sysmenu.open and not ed.has_selection()
    assert ws.layer_of("code").view()[1] > 0, "the drag scrolled the code"


def _note_at(ws, row, col):
    """The glass pixel of an open note's text at document (row, col) on the
    handheld, whose app draws on the glass's own coordinates."""
    tree = ws.run.player.tree
    cv = ws.run.canvas
    for y in range(0, cv.h, 2):
        for x in range(0, cv.w, 2):
            if ui_draw.text_at(tree._host, "note", x, y) == (row, col):
                return x, y
    raise AssertionError("no pixel of the note shows (%d, %d)" % (row, col))


def test_a_long_press_on_a_note_selects_the_word_and_offers_cut_copy_and_paste(tmp_path):
    ws, kb, ed = _note(tmp_path, "host", "one two three\nfour")
    _fingers(ws)
    drv = kb.drv
    drv.frame(1 / 30)
    x, y = _note_at(ws, 0, 5)
    _held(drv, x, y)
    assert ed.selected_text() == "two", "the held finger took the word under it"
    assert ws.sysmenu.open and _menu_words(ws) == ["Cut", "Copy", "Paste"]
    assert not ws.run.player.tree.engine.s._v["menu"], "the vault's row menu stays shut"
    _pick(ws, "Copy")
    for _ in range(3):
        drv.frame(1 / 30)
    _held(drv, *_note_at(ws, 1, 1))
    assert ed.selected_text() == "four"
    _pick(ws, "Paste")
    for _ in range(3):
        drv.frame(1 / 30)
    assert ed.lines == ["one two three", "two"], "Paste put the copied word over the selection"
