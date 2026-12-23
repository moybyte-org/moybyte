"""A mouse beside the keyboard: the wheel, the middle button and the left
button's text gestures, in the one input table (native/moy_input) and the
shared text editor (`editors_code.TextMouse`, which the Code tab and an
editor handle -- Notes' -- both use).

  * the wheel's notches and the pointer's buttons are a source's, summed and
    edged by the merge; the host's and the browser's events reach them;
  * the public UI engine scrolls the page under the pointer with the wheel
    and drags it with the middle button;
  * in the text views the wheel scrolls, the middle button autoscrolls (an
    exact trajectory under an injected dt), and a mouse's press, drag,
    Shift+press, double and triple press select -- while a finger's drag
    still pans.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from runtime import editors_code, moy_carts, moy_input as mi, ui_draw, web_input  # noqa: E402
from ws_helpers import build_ws, make_drv  # noqa: E402

DT = 1 / 30


# -- the table ----------------------------------------------------------------

def test_the_wheel_is_summed_once_a_merge_and_the_buttons_edged():
    t = mi.InputTable()
    a, b = t.source("mouse"), t.source("ble")
    a.scroll(0, 2)
    a.scroll(1, -1)
    b.scroll(0, 3)
    t.begin_frame()
    assert (t.wheel_x, t.wheel_y) == (1, 4)
    t.begin_frame()
    assert (t.wheel_x, t.wheel_y) == (0, 0), "a notch is one frame's"
    a.pointer_buttons = mi.PB_MIDDLE
    t.begin_frame()
    assert t.pointer_buttons == mi.PB_MIDDLE and t.pointer_pressed == mi.PB_MIDDLE
    t.begin_frame()
    assert t.pointer_buttons == mi.PB_MIDDLE and t.pointer_pressed == 0
    a.pointer_buttons = 0
    t.begin_frame()
    assert t.pointer_buttons == 0


def test_the_pages_wheel_and_middle_button_reach_the_table(tmp_path):
    ws = build_ws(tmp_path)
    d = make_drv(ws)
    web_input.apply_events(
        [{"type": "wheel", "dx": 0, "dy": 2, "mods": mi.SHIFT},
         {"type": "mdown", "x": 40, "y": 50}],
        d.input, d.pointer, on_wheel=d.wheel, on_middle=d.middle, on_mods=d.set_mods)
    ws.input.begin_frame()
    assert ws.input.wheel_y == 2 and ws.input.mods & mi.SHIFT
    assert ws.input.pointer_buttons == mi.PB_MIDDLE
    assert (d.pointer.x, d.pointer.y) == (40, 50)


# -- the engine ---------------------------------------------------------------

def _settings(tmp_path):
    from test_settings_scroll import _drv, _force_ota_rows, _ws
    ws = _ws(tmp_path)
    _force_ota_rows(ws)
    d = _drv(ws)
    lay = ws.layout
    x, y = lay.cx + lay.cw // 2, lay.cy + lay.ch * 2 // 3
    d.hover(x, y)
    d.frame(DT)
    return ws, d, x, y


def _band(ws):
    from test_settings_scroll import _band
    return _band(ws)


def _frames(d, n=2):
    """n frames, then on until the page's glide lands (a notch glides)."""
    for _ in range(n):
        d.frame(DT)
    for _ in range(60):
        if not d.ws.settings_layer._host.moving:
            return
        d.frame(DT)


def test_the_wheel_scrolls_the_page_under_the_pointer(tmp_path):
    ws, d, _x, _y = _settings(tmp_path)
    top = _band(ws)
    d.wheel(0, 1)
    _frames(d)
    down = _band(ws)
    assert down != top, "a notch down scrolled the rows"
    d.wheel(0, 1, mi.SHIFT)             # Shift turns it across: no page does
    _frames(d)
    assert _band(ws) == down
    d.wheel(0, -1)
    _frames(d)
    assert _band(ws) == top, "and a notch up brings them back"


def test_the_middle_button_drags_the_page_as_far_as_a_finger(tmp_path):
    ws, d, x, y = _settings(tmp_path)
    d.middle(x, y, True)
    _frames(d, 1)
    for i in range(1, 7):
        d.hover(x, y - 5 * i)
        _frames(d, 1)
    d.middle(x, y - 30, False)
    _frames(d)
    by_middle = _band(ws)
    ws2, d2, x2, y2 = _settings(tmp_path / "finger")
    from test_settings_scroll import _drag
    _drag(ws2, d2, x2, y2, -30, steps=6)
    _frames(d2)
    assert by_middle == _band(ws2)
    assert not (ws.settings_layer.showing("wifi") or ws.settings_layer.showing("bt")), "and taps nothing"


# -- the autoscroll, an exact trajectory ------------------------------------------

def _ed(n=200):
    ed = editors_code.CodeEditor("\n".join("line %d" % i for i in range(n)), 30, 10)
    return ed


def test_the_autoscroll_speed_grows_past_a_dead_zone_and_is_capped():
    m = editors_code.TextMouse()
    ed = _ed()
    m.middle(50, 100, True)
    assert m.armed
    # inside the dead zone (one line, 10 px): nothing
    assert [m.autoscroll(ed, 50, 108, DT, 10) for _ in range(30)] == [0] * 30
    # one line past it: 8 rows a second, 33 ms frames -> 264 milli-rows each
    got = [m.autoscroll(ed, 50, 120, DT, 10) for _ in range(8)]
    assert got == [0, 0, 0, 1, 0, 0, 0, 1], got
    # far past it: capped at 60 rows a second, a second of frames
    m.stop()
    m.middle(50, 100, True)
    got = [m.autoscroll(ed, 50, 600, DT, 10) for _ in range(30)]
    assert sum(got) in (59, 60) and set(got) <= {1, 2, 3}, got
    # above the anchor scrolls up
    top = ed.top
    assert m.autoscroll(ed, 50, -400, DT, 10) < 0 and ed.top < top


def test_a_middle_click_latches_and_a_press_and_drag_runs_only_while_held():
    m = editors_code.TextMouse()
    ed = _ed()
    m.middle(50, 100, True)
    m.middle(50, 100, False)            # a click: it latches
    assert m.armed and m.latched
    assert sum(m.autoscroll(ed, 50, 140, DT, 10) for _ in range(30)) > 0
    m.middle(50, 140, True)             # the next click ends it
    m.middle(50, 140, False)
    assert not m.armed
    m.middle(50, 100, True)
    m.autoscroll(ed, 50, 140, DT, 10)   # it moved: a drag
    m.middle(50, 140, False)
    assert not m.armed, "released, a dragged run ends"


def test_the_caret_does_not_move_while_it_autoscrolls():
    m = editors_code.TextMouse()
    ed = _ed()
    m.middle(50, 100, True)
    m.middle(50, 100, False)
    for _ in range(60):
        m.autoscroll(ed, 50, 200, DT, 10)
    assert ed.top > 0 and (ed.row, ed.col) == (0, 0)


# -- the left button in the text --------------------------------------------------

def test_press_drag_shift_double_and_triple_select():
    m = editors_code.TextMouse()
    ed = editors_code.CodeEditor("alpha beta_2 gamma\nsecond line", 40, 10)
    m.press(ed, 0, 2, False, 1000)
    m.drag(ed, 0, 9)
    m.release(ed)
    assert ed.selected_text() == "pha bet"
    m.press(ed, 1, 3, False, 5000)
    m.press(ed, 0, 14, True, 9000)      # Shift extends from the caret
    assert ed.selected_text() == "amma\nsec"
    m.press(ed, 0, 8, False, 20000)
    m.press(ed, 0, 8, False, 20200)     # a double press: the word
    assert ed.selected_text() == "beta_2"
    m.press(ed, 0, 8, False, 20400)     # a triple: the line
    assert ed.selected_text() == "alpha beta_2 gamma\n"
    m.press(ed, 0, 8, False, 21000)     # too late: one press again
    assert not ed.has_selection()


def _code(tmp_path, text):
    ws = build_ws(tmp_path)
    ws.launcher.sel = 0
    ws.open_in_editor()
    ws.text.set_menu_view("code")
    ed = ws.editor
    ed.set_text(text)
    d = make_drv(ws)
    d.frame(DT)
    return ws, d, ed


def _code_xy(ws, ed, row, col):
    rect, _top, cell, lh, x0 = ws.code_layer.view()
    return x0 + col * cell + cell // 2, rect[1] + (row - ed.top) * lh + lh // 2


def test_a_mouse_selects_in_the_code_tab_and_a_finger_still_pans(tmp_path):
    ws, d, ed = _code(tmp_path, "\n".join("row%d = %d" % (i, i) for i in range(80)))
    x, y = _code_xy(ws, ed, 1, 0)
    x2, y2 = _code_xy(ws, ed, 1, 4)
    d.touch(x, y)                       # a finger: the press places, the drag pans
    d.frame(DT)
    d.touch_drag(x, y - 3 * ws.code_layout.lh)
    d.frame(DT)
    d.touch_up()
    d.frame(DT)
    assert not ed.has_selection()
    ed.top = 0
    for _ in range(30):                 # the pan's coast and the glide back settle
        d.frame(DT)
    d.hover(x, y)                       # a mouse hovers: its drag selects
    d.frame(DT)
    d.touch(x, y)
    d.frame(DT)
    d.touch_drag(x2, y2)
    d.frame(DT)
    d.touch_up()
    d.frame(DT)
    assert ed.selected_text() == "row1"


def test_the_wheel_scrolls_the_code_and_shift_scrolls_it_across(tmp_path):
    ws, d, ed = _code(tmp_path, "\n".join("x" * 200 for _ in range(80)))
    d.wheel(0, 2)
    for _ in range(30):                 # the view glides three lines a notch
        d.frame(DT)
    assert ed.top == 6 and (ed.row, ed.col) == (0, 0)
    d.wheel(0, 1, mi.SHIFT)
    d.frame(DT)
    assert ed.left == 3 and ed.top == 6


def test_the_code_tab_autoscrolls_until_a_key(tmp_path):
    ws, d, ed = _code(tmp_path, "\n".join("v%d = 1" % i for i in range(300)))
    x, y = _code_xy(ws, ed, 2, 0)
    d.hover(x, y)
    d.middle(x, y, True)
    d.frame(DT)
    d.middle(x, y, False)               # a click latches it
    d.frame(DT)
    d.hover(x, y + 6 * ws.code_layout.lh)
    for _ in range(30):
        d.frame(DT)
    assert ed.top > 0 and ws.code_layer.autoscrolling()
    assert (ed.row, ed.col) == (0, 0), "the caret stays"
    d.key_down(mi.KEY_DOWN)
    d.frame(DT)
    d.key_up(mi.KEY_DOWN)
    assert not ws.code_layer.autoscrolling(), "a key ends it"


# -- an editor handle (Notes') ------------------------------------------------------

def _handle(ws, name):
    ctx = ws.app_context("probe", ("files", "clipboard"))
    return ws.run.player._open_cart_editor(ctx.files, "docs", name, None, ws.run.canvas, ctx.clipboard)


def _cell(h, col, row=0):
    """The point over column `col` of view row `row` of handle `h`'s text
    view, as it drew last."""
    s = getattr(h._canvas, "font_scale", 1) or 1
    cell = ui_draw.font("mono")[1] * s
    x, y, _w, _h = h._vr
    return x + 8 * s + col * cell + cell // 2, y + row * h._lh() + 2


def test_an_editor_handle_takes_the_wheel_the_middle_button_and_mouse_selection(tmp_path):
    ws = build_ws(tmp_path)
    moy_carts.save_file("docs", "long", "\n".join("word%d and more" % i for i in range(80)),
                        ws.carts_root)
    h = _handle(ws, "long")
    h.draw(0, 0, 320, 200)
    inp = ws.input
    src = inp.source("mouse")
    src.scroll(0, 2)
    inp.begin_frame()
    assert h.mouse_frame(inp, 100, 100, DT)
    for _ in range(20):
        h.draw(0, 0, 320, 200)          # the view takes the wheel and glides
    assert h.ed.top > 0
    inp.begin_frame()
    src.pointer_buttons = mi.PB_MIDDLE
    inp.begin_frame()
    h.mouse_frame(inp, 100, 100, DT)
    src.pointer_buttons = 0
    inp.begin_frame()
    h.mouse_frame(inp, 100, 100, DT)
    assert h.autoscrolling() == (100, 100)
    top = h.ed.top
    for _ in range(30):
        h.mouse_frame(inp, 100, 160, DT)
    assert h.ed.top > top
    h.key(0x1B)
    assert h.autoscrolling() is None, "a key ends it"
    # a mouse's press and drag select; a double press takes the word
    h.ed.top = 0
    h.draw(0, 0, 320, 200)
    assert h.ed.top == 0
    ws.pointer.hovers = True
    h.tap(*_cell(h, 0))
    h.drag(*_cell(h, 5), True)
    assert h.ed.selected_text() == "word0"
    h.drag(0, 0, False)
    h.tap(*_cell(h, 7))
    h.tap(*_cell(h, 7))
    assert h.ed.selected_text() == "and"


def test_a_click_between_two_merges_is_held_for_one_frame():
    t = mi.InputTable()
    a = t.source("mouse")
    a.pointer_buttons = mi.PB_MIDDLE
    a.pointer_buttons = 0
    t.begin_frame()
    assert t.pointer_buttons == mi.PB_MIDDLE and t.pointer_pressed == mi.PB_MIDDLE
    t.begin_frame()
    assert t.pointer_buttons == 0


def test_the_code_window_autoscrolls_in_its_own_space(tmp_path):
    """On the desk the Code tab is a window: the anchor and the pointer are
    the window's content coordinates, not the glass's."""
    from ws_helpers import build_desktop_ws
    ws = build_desktop_ws(tmp_path)
    ws.launcher.sel = 0
    ws.open_in_editor()
    ws.text.set_menu_view("code")
    ed = ws.editor
    ed.set_text("\n".join("v%d = 1" % i for i in range(300)))
    d = make_drv(ws)
    for _ in range(3):
        d.frame(DT)
    rect, _top, _cell, lh, tx0 = ws.code_layer.view()
    cx, cy, _w, _h = ws.wm.windows[ws.wm.focus_key].content_rect()
    x, y = cx + tx0 + 10, cy + rect[1] + 4 * lh
    d.hover(x, y)
    d.frame(DT)
    d.middle(x, y, True)
    d.frame(DT)
    d.middle(x, y, False)
    d.frame(DT)
    assert ws.code_layer.autoscrolling()
    d.hover(x, y + 8 * lh)
    for _ in range(30):
        d.frame(DT)
    assert ed.top > 0 and ws.code_layer.autoscrolling()


# -- the desk: a held press is its window's, a window-bound app its window's size --

def _desk_files(tmp_path, n=60):
    """Files on the desk over `n` drawings, its Pictures place open: (ws, driver,
    a point on the list, the window's content rect)."""
    from ws_helpers import build_desktop_ws
    from test_files_app import _files, _frames, _press, _seed_drawing
    ws = build_desktop_ws(tmp_path)
    for i in range(n):
        _seed_drawing(str(tmp_path / "carts"), "pic%02d" % i, 8, 8, i % 16)
    _app, d = _files(ws)
    _press(d, "down", "down", "a")
    cr = ws.wm.windows[ws.wm.focus_key].content_rect()
    x, y = cr[0] + cr[2] // 2, cr[1] + cr[3] * 3 // 4
    d.hover(x, y)
    _frames(d)
    return ws, d, x, y, cr


def _shot(ws):
    import hashlib
    return hashlib.sha1(bytes(ws.sys_canvas._buf)).hexdigest()


@pytest.mark.parametrize("by", ["middle", "finger"])
def test_a_drag_that_leaves_the_window_still_scrolls_it(tmp_path, by):
    """A middle-button drag (or a finger's) that went down on a window's
    list keeps scrolling it once the pointer is past the window's top, and
    its release there ends it: the press is the window's until it comes up."""
    from test_files_app import _frames
    ws, d, x, y, cr = _desk_files(tmp_path)
    if by == "middle":
        d.middle(x, y, True)
    else:
        d.touch(x, y)
    _frames(d, 1)
    out = []
    for yy in range(y - 20, -1, -20):
        if by == "middle":
            d.hover(x, yy)
        else:
            d.touch_drag(x, yy)
        _frames(d, 1)
        if yy < cr[1]:
            out.append(_shot(ws))
    assert len(set(out)) == len(out) >= 3, "the list stopped when the pointer left the window"
    if by == "middle":
        d.middle(x, 0, False)
    else:
        d.touch_up()
    _frames(d)
    assert ws.wm._held_in is None


def test_a_window_bound_app_lays_out_in_its_window_and_scrolls_to_its_end(tmp_path):
    """Notes on the desk lays out in the content its window shows -- the
    size the window opened at on this desk, clamped to it -- so the wheel and
    the middle button bring its last note into the window."""
    from ws_helpers import build_desktop_ws, open_cart
    from runtime import ui_draw
    ws = build_desktop_ws(tmp_path)
    for i in range(40):
        moy_carts.save_file("docs", "note%02d.md" % i, b"hello\n", str(tmp_path / "carts"))
    d = make_drv(ws)
    d.frame(DT)
    open_cart(ws, "Notes")
    for _ in range(4):
        d.frame(DT)
    cx, cy, cw, ch = ws.wm.windows["desktop"].content_rect()
    assert tuple(ws.run.player.ns["content_rect"]()[2:]) == (cw, ch)
    x, y = cx + 60, cy + ch // 2
    d.hover(x, y)
    d.frame(DT)
    for _ in range(30):
        d.wheel(0, 1)
        d.frame(DT)
        d.frame(DT)
    # the list is newest first (moy_ufiles.c), so the last row is whichever
    # note the clock's second boundary left oldest, not always note39
    last = ws.run.player.ns["names"][-1]
    bx, by, bw, bh = ui_draw._C.api_box(ws.run.player.ui[0], last.replace(".", "") + "/open")
    assert cy <= by and by + bh <= cy + ch, "the last note's row is not in the window"


# -- the pointer's shape --------------------------------------------------------

def test_the_pointer_is_a_hand_on_a_row_a_beam_on_a_field_and_an_arrow_elsewhere(tmp_path):
    """The console draws the pointer's shape from the page under it
    (`Workstation.pointer_shape`, `AppHost.cursor`): down Settings' window
    on the desk, its rows show the hand, its Name field the text beam, and
    the ground between the groups the arrow; a pointer the page has not
    seen where it stands is the arrow."""
    from runtime import host_app
    from ws_helpers import build_desktop_ws, quiesce
    ws = build_desktop_ws(tmp_path)
    d = host_app.ConsoleDriver(ws)
    d.frame(DT)
    ws.open_settings()
    for _ in range(4):
        d.frame(DT)
    quiesce(ws)
    win = ws.wm.windows[ws.wm.focus_key]
    x = win.x + win.w // 2
    seen = []
    for y in range(win.y + win.title_h, win.y + win.h, 3):
        d.hover(x, y)
        d.frame(DT)
        shape = ws.pointer_shape()
        if not seen or seen[-1] != shape:
            seen.append(shape)
    assert "hand" in seen and "text" in seen and None in seen, seen
    assert seen.count("hand") > 1, "a hand on the rows, an arrow between their groups"
    ws.pointer.x += 1                       # where the page has not seen it
    assert ws.pointer_shape() is None


def test_the_desks_tiles_are_a_hand_and_its_ground_the_arrow(tmp_path):
    """The desk's column of tiles is one table: the hand on a tile, the
    arrow on the ground beside the column, which a press opens nothing on
    (the stop's `bare`)."""
    from runtime import host_app
    from ws_helpers import build_desktop_ws
    ws = build_desktop_ws(tmp_path)
    d = host_app.ConsoleDriver(ws)
    d.frame(DT)
    w, h = ws.sys_canvas.w, ws.sys_canvas.h
    shapes = {}
    for at in ((54, 154), (w * 2 // 3, h * 2 // 3)):
        d.hover(*at)
        d.frame(DT)
        d.frame(DT)
        shapes[at] = ws.pointer_shape()
    assert list(shapes.values()) == ["hand", None], shapes


def test_a_mouse_over_the_desk_repaints_nothing(tmp_path):
    """A mouse crossing the desk's ground, onto a tile of the icon column
    and off it again paints no column and restores no desk (a whole-desk
    restore under every motion held a moving mouse at a fraction of the
    frame rate): no tile wears a hover. Its shape is the hand over a tile
    and the arrow on the ground."""
    from runtime import host_app
    from ws_helpers import build_desktop_ws
    ws = build_desktop_ws(tmp_path)
    d = host_app.ConsoleDriver(ws)
    d.frame(DT)
    desk = ws.wm._backdrop_layer
    w, h = ws.sys_canvas.w, ws.sys_canvas.h

    def sweep(points):
        fed, painted = desk._fed, 0
        for at in points:
            d.hover(*at)
            d.frame(DT)
            painted += ws.wm._desk_painted
        return desk._fed - fed, painted

    for _ in range(4):
        ws.mark_dirty()                            # every buffer takes the desk
        d.frame(DT)
    assert sweep([(w // 2, h // 2)] * 4) == (0, 0)
    assert ws.pointer_shape() is None
    assert sweep([(w // 2 + 9 * i, h // 2) for i in range(1, 9)]) == (0, 0)
    assert ws.pointer_shape() is None
    assert sweep([(49, 60), (50, 62)]) == (0, 0)  # onto a tile
    assert ws.pointer_shape() == "hand"
    assert sweep([(w // 2, h // 2)]) == (0, 0)     # off the column
    assert ws.pointer_shape() is None              # the arrow on the ground


def _cards_hover(tmp_path, where):
    """The desk's column of tiles (`where` "desk") or the Projects window's
    shelf ("projects") drawn with a mouse resting on its first card, in its
    page's coordinates: the cards table's host, a function moving the mouse
    to (x, y) for a frame, one answering whether a hover at (x, y) marks
    what the resting one did (`api_hover_same`), one answering the card the
    engine lays out under (x, y) (-1 none), the first two cards' boxes, and
    the console."""
    from runtime import host_app
    from ws_helpers import build_desktop_ws
    ws = build_desktop_ws(tmp_path)
    d = host_app.ConsoleDriver(ws)
    for _ in range(3):
        d.frame(DT)
    if where == "desk":
        desk = ws.wm._backdrop_layer
        host, card_at, ox, oy = desk._host, desk._page.cells_at, 0, 0
        boxes = [r[1] for r in desk._icon_rects()[:2]]
    else:
        ws.home.open_projects()
        for _ in range(6):
            d.frame(DT)
        g = ws.projects_grid
        host = g._band_host()
        ox, oy = ws.wm.windows["projects"].content_rect()[:2]
        boxes = [g.tile_rect(0), g.tile_rect(1)]

        def card_at(px, py):
            i = g.tile_at(px, py)
            return -1 if i is None else i

    def hover(px, py, frames=1):
        d.hover(px + ox, py + oy)
        for _ in range(frames):
            d.frame(DT)

    def same(px, py):
        return ui_draw._C.api_hover_same(host.ctx, px, py, 1)
    x, y, w, h = boxes[0]
    hover(x + w // 2, y + h // 2, 3)
    return host, hover, same, card_at, boxes, ws


def _ground_beside(card_at, box):
    """Points of the ground beside card `box`, right of it and under it."""
    x, y, w, h = box
    return [p for p in [(x + w + i, y + h // 2) for i in range(60)]
            + [(x + w // 2, y + h + i) for i in range(60)] if card_at(*p) < 0]


@pytest.mark.parametrize("where", ["desk", "projects"])
def test_a_hover_over_cards_marks_no_card(tmp_path, where):
    """A cards table draws no card a hover is over: a move on one card,
    onto another or onto the ground between them marks what it marked and
    owes no pass (the desk's column and the Projects window's shelf, whose
    every move onto another card repainted the page three frames over,
    160 and 280 ms of frames on the Guition P4). The cursor's shape is the card's
    or the ground's, answered where the pointer stands from the cards as
    their pass laid them out."""
    host, hover, same, card_at, (b0, b1), _ws = _cards_hover(tmp_path, where)
    x, y, w, h = b0
    assert card_at(x + w // 2, y + h // 2) == 0
    assert same(x + w // 2 + 3, y + h // 2 - 2)        # the same card
    assert same(x + 1, y + 1) and same(x + w - 2, y + h - 2)
    assert same(b1[0] + b1[2] // 2, b1[1] + b1[3] // 2)        # another card
    ground = _ground_beside(card_at, b0)
    assert len(ground) >= 2, "no ground beside the card"
    assert same(*ground[0])                            # the ground between them
    assert host.cursor(host._gx, host._gy) == "hand"
    hover(*ground[0])
    assert host.cursor(host._gx, host._gy) is None     # the arrow on the ground
    hover(b1[0] + b1[2] // 2, b1[1] + b1[3] // 2)
    assert host.cursor(host._gx, host._gy) == "hand"


@pytest.mark.parametrize("where", ["desk", "projects"])
def test_a_mouse_across_cards_paints_nothing(tmp_path, monkeypatch, where):
    """A mouse moving along one card, onto the next and over the ground
    between them draws no pass of its cards' page, and its layer puts
    nothing back under it (the desk restores none of its cache, the
    Projects window draws none of its content), every buffer of three
    holding what the glass shows; only the cursor moves."""
    host, hover, _same, card_at, (b0, b1), ws = _cards_hover(tmp_path, where)
    ws.wm.root_canvas.RETAINED_FRAMES = 3
    passes = [0]
    run = ui_draw.AppHost.run

    def counted(self, *a, **k):
        passes[0] += self is host
        return run(self, *a, **k)

    monkeypatch.setattr(ui_draw.AppHost, "run", counted)
    from runtime import launcher_layer
    layer = launcher_layer.HomeWindowLayer
    content = layer.draw
    drew = [0]

    def window_drawn(self, dt):
        drew[0] += 1
        return content(self, dt)

    monkeypatch.setattr(layer, "draw", window_drawn)
    x, y, w, h = b0
    for _ in range(6):
        ws.mark_dirty()                                # every buffer takes the desk
        hover(x + w // 2, y + h // 2)
    hover(x + w // 2, y + h // 2, 30)
    passes[0] = drew[0] = 0
    painted = [0]
    step = hover

    def hover(px, py, frames=1):
        for _ in range(frames):
            step(px, py)
            painted[0] += ws.wm._desk_painted
    g = _ground_beside(card_at, b0)[0]
    c1 = (b1[0] + b1[2] // 2, b1[1] + b1[3] // 2)
    for i in range(1, 8):
        hover(x + w // 2 + (i % 3) - 1, y + h // 2 + i - 4)
    for at in (c1, g, (x + w // 2, y + h // 2), g, c1, (x + w // 2, y + h // 2)):
        hover(*at, 4)
    assert passes[0] == 0, "a move across the cards drew their page"
    assert painted[0] == 0, "a move across the cards restored the desk"
    assert drew[0] == 0, "a move across the cards drew the Projects window"


@pytest.mark.parametrize("app", ["Notes", "Files"])
def test_a_mouse_over_an_app_window_owes_a_pass_only_where_its_hover_mark_moves(
        tmp_path, monkeypatch, app):
    """A mouse moving over an app's window on the desk -- Notes, a run's
    page (`PlayerFace.still`), and Files, a shell app's (`AppHost.point`)
    -- owes its page a pass only where what the hover marks changes
    (`api_hover_same`: the stop, a list's row, a table's ground, a greyed
    control's tooltip). Along one row it draws nothing (a pass a sample
    held a mouse over Notes at 17 fps on the Guition P4), across the rows
    each new mark is drawn, and what the glass shows where the mouse came
    to rest without a pass is what a pass there draws."""
    from runtime import host_app
    from ws_helpers import build_desktop_ws, open_cart, quiesce
    from test_files_app import _open_app
    ws = build_desktop_ws(tmp_path)
    for i in range(10):
        moy_carts.save_file("docs", "note%02d.md" % i, b"hello\n", str(tmp_path / "carts"))
    d = host_app.ConsoleDriver(ws)
    d.frame(DT)
    if app == "Notes":
        open_cart(ws, "Notes")
    else:
        _open_app(ws, "Files")
    for _ in range(6):
        d.frame(DT)
    quiesce(ws)
    passes = [0]
    run = ui_draw.AppHost.run

    def counted(self, *a, **k):
        passes[0] += 1
        return run(self, *a, **k)

    monkeypatch.setattr(ui_draw.AppHost, "run", counted)
    cx, cy, cw, ch = ws.wm.windows[ws.wm.focus_key].content_rect()

    def rest(n=30):
        for _ in range(n):              # a mark's fade settles
            d.frame(DT)

    def sweep(points):
        passes[0] = 0
        for at in points:
            d.hover(*at)
            d.frame(DT)
        return passes[0]

    for y in range(cy + 4, cy + ch - 4, 2):
        x0 = cx + cw // 4
        sweep([(x0, y)])
        rest(4)
        if sweep([(x0 + i, y) for i in range(1, 31)]) == 0:
            break
    else:
        assert False, "every hover along a row drew its page"
    rest()
    held = _shot(ws)
    assert sweep([(x0 + 30, yy) for yy in range(y, cy + ch - 4, 2)]) > 0, \
        "a hover across the rows draws no new mark"
    rest()
    sweep([(x0 + 30, y)])
    rest()
    assert _shot(ws) == held, "the glass a hover along a row left is not what a pass draws there"


@pytest.mark.parametrize("app", ["Notes", "Files"])
def test_a_cursor_moving_over_an_app_window_copies_no_window_and_leaves_no_trail(
        tmp_path, monkeypatch, app):
    """A visible cursor moving over a still app window keeps the frame quiet
    (`_frame_is_quiet`): where its page draws no pass, no copy of the
    window's content lands on the root (a whole-window copy a sample was
    30 ms a frame on the Guition P4), and the cursor puts back what lay
    under its last stamp itself, so no stale sprite stays where it passed."""
    from runtime import host_app
    from ws_helpers import build_desktop_ws, open_cart, quiesce
    from test_files_app import _open_app
    ws = build_desktop_ws(tmp_path)
    d = host_app.ConsoleDriver(ws)
    d.frame(DT)
    if app == "Notes":
        open_cart(ws, "Notes")
    else:
        _open_app(ws, "Files")
    for _ in range(6):
        d.frame(DT)
    quiesce(ws)
    cv = ws.sys_canvas
    root = ws.wm.root_canvas
    copies = []
    blit = root.blit_strip_rect

    def counted(*a, **k):
        copies.append(a[5] * a[6])
        return blit(*a, **k)

    root.blit_strip_rect = counted
    passes = [0]
    run = ui_draw.AppHost.run

    def drawn(self, *a, **k):
        passes[0] += 1
        return run(self, *a, **k)

    monkeypatch.setattr(ui_draw.AppHost, "run", drawn)
    cx, cy, cw, ch = ws.wm.windows[ws.wm.focus_key].content_rect()
    y = cy + ch // 2

    def snap(x0):
        return [cv.pix(x, yy) for x in range(x0, x0 + 30) for yy in range(y - 4, y + 30)]

    def at(x):
        d.hover(x, y)
        ws.pointer.visible = True
        d.frame(DT)

    xs = [cx + 40 + 50 * i for i in range(6)]
    for i in range(ws.wm.retained_n() + 3):     # moving: every buffer takes the desk
        at(xs[0] - 30 + i)
    clean = {x: snap(x) for x in xs[1:]}
    stale = 0
    quiet = 0
    for x in xs:
        del copies[:]
        passes[0] = 0
        at(x)
        if not passes[0]:
            quiet += 1
            assert not [n for n in copies if n >= cw * ch // 4], (x, copies)
        for bx, b in clean.items():
            if abs(bx - x) >= 50:
                stale += sum(1 for p, q in zip(b, snap(bx)) if p != q)
    assert stale == 0, "the cursor left stale pixels over the window"
    assert quiet >= 3, "the hover drew its page on most samples"


def test_the_desk_takes_no_keys_while_a_window_holds_the_focus(tmp_path):
    """The keys a focused window's content declines fall through to the
    desk's layer, which takes none of them: a pass its column still owes (a
    tap's frame left unsettled as the window it opened came up) marked every
    frame dirty under a full-screen Editor, Junior's playtest at 8 fps on the
    Waveshare P4 (2026-12-02)."""
    from runtime import host_app
    from ws_helpers import build_desktop_ws
    from test_files_app import _open_app
    ws = build_desktop_ws(tmp_path)
    d = host_app.ConsoleDriver(ws)
    d.frame(DT)
    _open_app(ws, "Files")
    for _ in range(4):
        d.frame(DT)
    desk = ws.wm._backdrop_layer
    assert ws.wm.focus_key is not None
    desk._host.owed = True
    ws.frame_state.dirty = False
    fed = desk._fed
    assert desk.handle_input(ws.input)
    assert desk._fed == fed and not ws.frame_state.dirty
