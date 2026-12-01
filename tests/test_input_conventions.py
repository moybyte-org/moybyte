"""The input conventions (#60), each driven through the real input path on
every path a desk keyboard and mouse take (`test_desk_keys.Keyboard`: the
simulator's driver, the browser page's events through
`web_input.apply_events`, a BLE keyboard's HID reports), and each answered
by the shared layer that owns it, not by one app.
"""

import pytest

from runtime import files_app, moy_input as mi, ui_draw
from test_desk_keys import Keyboard, _code, _px, _sprite, path  # noqa: F401 (the fixture)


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


def test_a_gamepads_shoulders_step_the_editors_tabs(tmp_path):
    """The browser page's pad types Q and E for L and R (page_tail.js, #254)."""
    from runtime import web_input
    ws, kb = _editor_on(tmp_path, "browser", "map")
    tabs = _tabs(ws)
    at = tabs.index("map")
    d = kb.drv
    web_input.apply_events([{"type": "key", "code": 101, "src": "gamepad"}], d.input, d.pointer,
                           on_key=d.type_char)
    kb.frame(2)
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
