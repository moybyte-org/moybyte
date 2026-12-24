"""The handheld Editor's Map, Scene, Music and Blocks tabs on the public UI
API (docs/history/look_2026-10.md step 30; docs/media/look_2026-10/EDITOR_LAYOUT.md's
`*-editor` pictures): each tab's pages driven through the host's pointer
and keys, and a settled tab painting nothing."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from runtime import host_app                # noqa: E402
from runtime import ui_draw                 # noqa: E402
from ws_helpers import settle_badges  # noqa: E402
from blocks_helpers import pal_row_at  # noqa: E402

DT = 1 / 30


@pytest.fixture
def hh(tmp_path):
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    drv = host_app.ConsoleDriver(ws)
    cart = next(c for c in ws.carts.all if c.get("title") == "Star Catcher")
    ws.open_in_editor(cart)
    return ws, drv


def _open(hh, tab):
    ws, drv = hh
    ws.text.set_menu_view(tab)
    ws.pointer.visible = False
    settle_badges(ws)
    ws.toast_until = 0
    for _ in range(3):
        drv.frame(DT)
    return ws, drv


def _tap(drv, rect, dx=None):
    x, y, w, h = rect
    drv.click(x + (w // 2 if dx is None else dx), y + h // 2)
    for _ in range(3):
        drv.frame(DT)


def _settles(ws, drv):
    for _ in range(4):
        drv.frame(DT)
    drawn = ws.frame_state.frames_drawn
    for _ in range(8):
        drv.frame(DT)
    return ws.frame_state.frames_drawn == drawn


# -- Music ------------------------------------------------------------------------------
# The full Music editor's verbs are tests/test_music_editor_ui.py's; here the
# tab's grid under a tap and the keys, its clip and its rest.

def _music(hh):
    ws, drv = _open(hh, "music")
    mu = ws.music_ui
    if mu.musicedit is None:
        pytest.skip("no sound bank on this build")
    return ws, drv, mu, mu.page


def _alone(ws, drv, mu, n=0):
    """Sound `n` alone on the tab, drawn."""
    mu.musicedit.pick_sound(n)
    mu.musicedit.select_step(0)
    for _ in range(2):
        ws.mark_dirty()
        drv.frame(DT)


def _cell(mu, page, col, p):
    """The middle of the grid's cell of column `col` and note `p`, in
    system coordinates."""
    rx, ry, _rw, _rh = page.rect_of("grid")
    lw, rh, cw, rows, low = mu.view.grid.at
    return (rx + col * cw + cw // 2, ry + (low + rows - 1 - p) * rh + rh // 2)


def _heard(ws):
    """The notes the grid sounds, as the tones' frequencies."""
    got = []
    ws.run.audio.beep = lambda freq, dur=0.15: got.append(freq)
    return got


def test_a_clip_on_the_music_tab_shows_its_waveform_and_its_tools(hh):
    """#70: a clip has no steps and no speed: the tab shows its waveform and
    Record again (where there is a microphone) and Rename in place of the
    grid, its length beside them; Record again keeps its index."""
    from runtime.host import mic_sim
    ws, drv, mu, page = _music(hh)
    me = mu.musicedit
    mic_sim.install(22050)
    try:
        assert me.add_clip(b"\x10\x00" * 11025)
        n = me.sfx_idx
        ws.mark_dirty()
        for _ in range(2):
            drv.frame(DT)
        assert page.rect_of("grid") is None and page.rect_of("wave") is not None
        assert mu.s.clip_len == "1.0 s"
        _tap(drv, page.rect_of("rename"))
        assert mu.s.asking == "name"
        for c in "roar":
            drv.type_char(ord(c))
            drv.frame(DT)
        drv.type_char(13)
        for _ in range(2):
            drv.frame(DT)
        assert me.cur_sfx().name == "roar"
        _tap(drv, page.rect_of("again"))
        assert mu.s.asking == "rec" and mu.again
        mu.rec("go")
        for _ in range(4):
            mic_sim.tone(440, 735, 12000)
            drv.frame(DT)
        mu.rec("keep")
    finally:
        mic_sim.remove()
    assert mu.s.asking == "none" and me.sfx_idx == n
    assert me.cur_sfx().pcm != b"\x10\x00" * 11025
    assert me.undo() and me.cur_sfx().pcm == b"\x10\x00" * 11025


def test_a_tap_on_the_grid_puts_the_note_there_and_a_second_takes_it_off(hh):
    """#354 2.5: a sound's step's note is set by a tap on its cell, heard as
    it lands, and picked; a tap on the note picked makes the step a rest
    where it lets go (the frame after)."""
    ws, drv, mu, page = _music(hh)
    _alone(ws, drv, mu)
    me = mu.musicedit
    heard = _heard(ws)
    low = mu.view.grid.at[4]
    p = low + 3
    me.cur_sfx().steps[0][0] = low + 7
    drv.click(*_cell(mu, page, 0, p))
    drv.frame(DT)
    assert me.step == 0 and me.cur_step()[0] == p
    assert len(heard) == 1 and abs(heard[0] - 440.0 * 2 ** ((p - 57) / 12)) < 0.01
    drv.click(*_cell(mu, page, 0, p))
    drv.frame(DT)
    drv.frame(DT)
    assert me.cur_step()[0] < 0, "a tap on the note picked takes it off"
    assert len(heard) == 1
    me.undo()
    assert me.cur_step()[0] == p


def test_a_tap_on_a_note_picks_it_for_the_step_row_and_keeps_it(hh):
    """A tap on a note the tap did not put picks it: it stays, heard, and
    the step's row sets its wave; the next tap on it takes it off."""
    from test_music_editor_ui import _hit
    ws, drv, mu, page = _music(hh)
    _alone(ws, drv, mu)
    me = mu.musicedit
    heard = _heard(ws)
    p = mu.view.grid.at[4] + 4
    me.cur_sfx().steps[1][:3] = [p, 0, 6]
    for n in range(2):
        drv.click(*_cell(mu, page, 1, p))
        drv.frame(DT)
        drv.frame(DT)
        assert me.step == 1 and me.cur_step()[0] == p, "picked, not taken off"
        assert len(heard) == n + 1, "heard as it is picked"
        me.select_step(0)                       # the keys move the cursor off it: a tap picks it again
    me.select_step(1)
    mu.press("step", "down", *_hit(mu.view, "step", "wave+"))
    assert me.cur_step()[:2] == [p, 1], "its wave from the step's row"
    drv.click(*_cell(mu, page, 1, p))
    drv.frame(DT)
    drv.frame(DT)
    assert me.cur_step()[0] < 0


def test_a_tap_past_the_sounds_end_adds_the_steps_to_there(hh):
    ws, drv, mu, page = _music(hh)
    _alone(ws, drv, mu)
    me = mu.musicedit
    n = me.step_count()
    assert n + 1 <= len(mu.view.grid.cols), "the grid's page shows past the sound's end"
    p = mu.view.grid.at[4] + 5
    drv.click(*_cell(mu, page, n, p))
    drv.frame(DT)
    assert me.step_count() == n + 1 and me.step == n
    assert me.cur_step()[0] == p


def test_a_sound_with_a_name_is_named_and_one_without_is_numbered(hh):
    from runtime.music_editor_ui import sound_name
    ws, drv, mu, page = _music(hh)
    bank = mu.musicedit.bank
    bank.sfx[0].name = "tune"
    assert sound_name(bank, 0) == "1 tune"
    bank.sfx[0].name = None
    assert sound_name(bank, 0) == "Sound 1"


def test_the_keys_move_the_grids_cursor_and_a_puts_the_note(hh):
    """On the grid the arrows move its cursor (left and right the step, up
    and down the note) and A puts the step's note there, heard, or takes it
    off where it is there."""
    ws, drv, mu, page = _music(hh)
    _alone(ws, drv, mu)
    me = mu.musicedit
    heard = _heard(ws)

    def key(name):
        drv.press(name)
        drv.frame(DT)
        drv.frame(DT)                    # let go, so a second press is a press

    key("right")
    assert me.step == 1
    p = me.cur_step()[0]
    key("up")
    key("up")
    assert me.cur_step()[0] == p, "the arrows move the cursor, not the note"
    key("a")
    assert me.cur_step()[0] == p + 2 and len(heard) == 1
    key("a")
    assert me.cur_step()[0] < 0
    key("left")
    assert me.step == 0


def test_a_settled_music_tab_paints_nothing(hh):
    """The Song's lanes it opens on, and a slot's notes, each settle."""
    ws, drv, mu, page = _music(hh)
    assert mu.hh == "song" and _settles(ws, drv)
    mu.set_view("notes")
    assert mu.hh == "notes" and _settles(ws, drv)
    drv.click(*_cell(mu, page, 0, mu.view.grid.at[4] + 2))
    drv.frame(DT)
    assert _settles(ws, drv)


# -- Map --------------------------------------------------------------------------------

def _map(hh):
    ws, drv = _open(hh, "map")
    mu = ws.map_ui
    assert mu.layout.verbs and mu.mapedit is not None
    return ws, drv, mu, mu


def _view_cell(mu, cx, cy):
    x0, y0, cell, _c, _r = mu._mv_metrics()
    me = mu.mapedit
    return (x0 + (cx - me.cam_x) * cell + cell // 2, y0 + (cy - me.cam_y) * cell + cell // 2)


def test_a_tap_in_the_view_paints_and_a_brush_tap_picks(hh):
    ws, drv, mu, page = _map(hh)
    tm = ws.run.project.tilemap
    bx, by, _w, _h = mu.rect_of("brushes")
    drv.click(bx + 6 + 22 + 5, by + 6 + 5)          # the second brush
    drv.frame(DT)
    assert mu.mapedit.n == mu.brush_ids()[1]
    x, y = _view_cell(mu, 2, 3)
    drv.click(x, y)
    for _ in range(2):
        drv.frame(DT)
    assert tm.mget(2, 3) == mu.mapedit.n
    assert mu._hover_cell == (2, 3)


def test_a_still_hold_in_the_view_picks_the_cells_tile(hh):
    ws, drv, mu, page = _map(hh)
    tm = ws.run.project.tilemap
    tm.mset(4, 4, 7)
    mu.mapedit.n = 2
    ui_draw.input_kind("touch")          # a finger's long press
    drv.frame(DT)
    x, y = _view_cell(mu, 4, 4)
    drv.touch(x, y)
    for _ in range(int(ui_draw.LONG_PRESS_MS / (DT * 1000)) + 4):   # the console's long press
        drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    assert mu.mapedit.n == 7
    assert tm.mget(4, 4) == 7, "the hold took its stamp back"


def test_the_foot_picks_the_tools_the_size_and_the_zoom(hh):
    ws, drv, mu, page = _map(hh)
    _tap(drv, page.rect_of("box"))
    assert mu.map_tool == "rect"
    _tap(drv, page.rect_of("erase"))
    assert (mu.map_tool, mu.map_erase) == ("stamp", True)
    _tap(drv, page.rect_of("pen"))
    assert (mu.map_tool, mu.map_erase) == ("stamp", False)
    size = mu.mapedit.size
    _tap(drv, page.rect_of("size"))
    assert mu.mapedit.size != size
    _tap(drv, page.rect_of("zoom"))
    assert mu.map_zoom == 1
    assert page.zoom_word().startswith("2")
    _tap(drv, page.rect_of("select"))
    _tap(drv, page.rect_of("copy"))
    assert not mu.mapedit.has_clip, "no selection: Copy is off"
    mu.mapedit.set_selection(0, 0, 1, 1)
    ws.mark_dirty()
    drv.frame(DT)
    _tap(drv, page.rect_of("copy"))
    assert mu.mapedit.has_clip


def test_resize_grows_the_map_from_its_popover(hh):
    ws, drv, mu, page = _map(hh)
    tm = ws.run.project.tilemap
    w = tm.w
    _tap(drv, page.rect_of("resize"))
    assert mu._pop
    drv.frame(DT)                    # the card's first frames measure its rows
    drv.frame(DT)
    _tap(drv, page._host.box("wider"))
    assert tm.w == w + 1
    drv.press("b")
    drv.frame(DT)
    assert not mu._pop


def _key(drv, k, n=1):
    for _ in range(n):
        drv.press(k)
        for _ in range(2):
            drv.frame(DT)


def test_the_keys_pan_the_view_and_reach_the_brushes_and_the_tools(hh):
    """Keys alone: the arrows pan the view, and one the camera cannot
    follow moves on -- right to the brushes, whose arrows move the brush,
    down to the tools; Enter on a tool takes it and hands the keys back to
    the view."""
    ws, drv, mu, page = _map(hh)
    me = mu.mapedit
    assert page.page._focus_key() == "view"
    _key(drv, "a", 3)                   # A steps the zoom: 32 px a cell, the map past the view
    assert mu.map_zoom == 3
    for _ in range(200):
        if page.page._focus_key() != "view":
            break
        _key(drv, "right")
    assert page.page._focus_key() == "brushes" and me.cam_x > 0
    n = me.n
    _key(drv, "down")
    assert me.n != n and page.page._focus_key() == "brushes"
    _key(drv, "left", 8)
    assert page.page._focus_key() == "view"
    for _ in range(200):
        if page.page._focus_key() != "view":
            break
        _key(drv, "down")
    assert page.page._focus_key() in ("pen", "box", "fill", "select", "erase")
    while page.page._focus_key() != "pen":
        _key(drv, "left")
    _key(drv, "right")
    assert page.page._focus_key() == "box"
    _key(drv, "a")
    assert mu.map_tool == "rect"
    assert page.page._focus_key() == "view"


def test_a_settled_map_tab_paints_nothing(hh):
    ws, drv, mu, page = _map(hh)
    assert _settles(ws, drv)
    _tap(drv, page.rect_of("box"))
    assert _settles(ws, drv)


# -- Scene ------------------------------------------------------------------------------

def _scene(hh):
    ws, drv = _open(hh, "scene")
    su = ws.scene_ui
    assert su.layout.verbs and su.sceneedit is not None
    return ws, drv, su, su


def _world_px(su, wx, wy):
    x0, y0, scale, _vw, _vh = su._sv_metrics()
    se = su.sceneedit
    return x0 + (wx - se.cam_x) * scale + 2, y0 + (wy - se.cam_y) * scale + 2


def test_the_stamp_tool_places_and_the_pick_tool_does_not(hh):
    ws, drv, su, page = _scene(hh)
    se = su.sceneedit
    n = len(se.rows)
    x, y = _world_px(su, 200, 8)
    drv.click(x, y)
    for _ in range(2):
        drv.frame(DT)
    assert len(se.rows) == n, "the pick tool places nothing on empty world"
    _tap(drv, page.rect_of("stamp"))
    assert su.tool == "stamp"
    bx, by, _w, _h = page.rect_of("stamps")
    drv.click(bx + 6 + 22 + 4, by + 6 + 4)           # the second stamp
    drv.frame(DT)
    assert se.n == su.brush_ids()[1]
    drv.click(x, y)
    for _ in range(2):
        drv.frame(DT)
    assert len(se.rows) == n + 1 and se.selected()["tile"] == se.n


def _right_click(drv, x, y):
    for down in (True, False):
        drv.secondary(x, y, down)
        drv.frame(DT)


def test_a_right_click_on_an_actor_takes_its_sprite_and_tag_as_the_stamp(hh):
    ws, drv, su, page = _scene(hh)
    se = su.sceneedit
    se.place(64, 64, "coin")
    se.set_brush(se.n + 3)
    se.select_at(0, 0)                  # nothing picked
    rows = [dict(r) for r in se.rows]
    ws.mark_dirty()
    drv.frame(DT)
    tile = rows[-1]["tile"]
    assert se.n != tile
    _right_click(drv, *_world_px(su, 64, 64))
    assert (se.n, se.stamp_tag) == (tile, "coin"), "the actor's sprite and tag are the stamp"
    assert se.selected() is None and se.rows == rows, "nothing picked, moved or placed"
    _right_click(drv, *_world_px(su, 200, 8))     # empty world: the stamp stays
    assert (se.n, se.stamp_tag) == (tile, "coin") and se.rows == rows


def test_a_still_hold_on_an_actor_takes_it_as_the_stamp_and_moves_nothing(hh):
    ws, drv, su, page = _scene(hh)
    se = su.sceneedit
    se.place(64, 64, "coin")
    tile = se.rows[-1]["tile"]
    se.set_brush(tile + 3)
    rows = [dict(r) for r in se.rows]
    ws.mark_dirty()
    ui_draw.input_kind("touch")          # a finger's long press
    drv.frame(DT)
    drv.touch(*_world_px(su, 64, 64))
    for _ in range(int(ui_draw.LONG_PRESS_MS / (DT * 1000)) + 4):   # the console's long press
        drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    assert (se.n, se.stamp_tag) == (tile, "coin")
    assert se.rows == rows, "the hold moved nothing"
    se.undo()
    assert se.rows == rows[:-1], "and recorded nothing: the last step is the place"


def test_the_actors_verbs_flip_and_remove_the_picked_actor(hh):
    ws, drv, su, page = _scene(hh)
    se = su.sceneedit
    se.place(64, 64, "coin")
    n = len(se.rows)
    ws.mark_dirty()
    drv.frame(DT)
    _tap(drv, su._host.box("Flip"))
    assert se.selected().get("flip")
    _tap(drv, su._host.box("Remove"))
    assert len(se.rows) == n - 1 and se.selected() is None


def test_a_tag_is_typed_in_its_popover(hh):
    ws, drv, su, page = _scene(hh)
    se = su.sceneedit
    se.place(64, 64, "coin")
    ws.mark_dirty()
    drv.frame(DT)
    _tap(drv, su._host.box("Tag"))
    drv.frame(DT)
    assert su.popover() and ws.input.text_mode, "its field holds the keys"
    for ch in "gem":
        drv.type_char(ord(ch))
        drv.frame(DT)
    drv.type_char(0x0D)
    for _ in range(3):              # the page redraws without the popover
        drv.frame(DT)               # and the input policy reads that
    assert se.selected()["tag"] == "coingem"
    assert not su.popover() and not ws.input.text_mode


def test_snap_and_zoom_from_the_foot(hh):
    ws, drv, su, page = _scene(hh)
    se = su.sceneedit
    snap = se.snap
    _tap(drv, page.rect_of("snap"))
    assert se.snap != snap
    _tap(drv, page.rect_of("zoom"))
    assert su.scene_zoom == 1


def test_the_scene_tab_by_keys_alone(hh):
    """The view's arrows nudge a picked actor and pan an empty pick; an
    arrow the camera cannot follow moves focus on, to the column and the
    foot, whose tools A presses."""
    ws, drv, su, page = _scene(hh)
    se = su.sceneedit
    se.place(64, 64, "coin")
    ws.mark_dirty()
    drv.frame(DT)
    assert page.page._focus_key() == "view"
    _key(drv, "right")
    assert se.selected()["x"] > 64
    se.sel = None
    _key(drv, "right", 3)
    assert se.cam_x > 0
    for _ in range(200):
        if page.page._focus_key() != "view":
            break
        _key(drv, "down")
    assert page.page._focus_key() in ("pick", "stamp", "snap", "zoom")
    while page.page._focus_key() != "pick":
        _key(drv, "left")
    _key(drv, "right")
    assert page.page._focus_key() == "stamp"
    _key(drv, "a")
    assert su.tool == "stamp" and page.page._focus_key() == "view"


def test_a_settled_scene_tab_paints_nothing(hh):
    ws, drv, su, page = _scene(hh)
    assert _settles(ws, drv)
    _tap(drv, page.rect_of("stamp"))
    assert _settles(ws, drv)


# -- Blocks -----------------------------------------------------------------------------

def _blocks(hh, title="Coin Quest"):
    ws, drv = hh
    cart = next(c for c in ws.carts.all if c.get("title") == title)
    ws.open_in_editor(cart)
    ws, drv = _open(hh, "blocks")
    bu = ws.block_ui
    assert bu.blocks_ed is not None
    return ws, drv, bu, bu.page()


def _item(bu, page, word):
    """The open menu's item that reads `word`: its rect."""
    assert any(bu.menu_word(i) == word for i in range(len(bu.blk_menu["items"])))
    return bu._host.box(word)                    # a menu item's id is its text


def test_the_objects_tabs_pick_whose_scripts_show(hh):
    ws, drv, bu, page = _blocks(hh)
    assert bu.blocks_ed.target is None
    tags = bu._roster_tags()
    assert tags, "Coin Quest's objects have scripts"
    x, y, w, h = page.rect_of("obj")
    drv.click(x + 8 + 50 + 6, y + h // 2)         # the tab after the Stage's
    for _ in range(3):
        drv.frame(DT)
    assert bu.blocks_ed.target == tags[0]


def _by_finger(drv):
    """Touch alone: the foot's tools stand where the keys' hints were."""
    ui_draw.input_kind("touch")
    for _ in range(2):
        drv.ws.mark_dirty()
        drv.frame(DT)


def test_add_opens_the_menu_and_a_pick_inserts_the_block(hh):
    ws, drv, bu, page = _blocks(hh)
    _by_finger(drv)
    be = bu.blocks_ed
    be.cur = next(i for i, r in enumerate(be.rows) if r.kind == "insert")
    n = len(be.rows)
    _tap(drv, page.rect_of("add"))
    assert bu.blk_pal is not None
    for _ in range(3):                    # the palette laid out where a finger finds it
        ws.mark_dirty()
        drv.frame(DT)
    drv.click(*pal_row_at(bu, "cats", bu.blk_pal["cats"].index("control")))
    for _ in range(2):
        drv.frame(DT)
    assert bu.blk_pal["cat"] == "control"
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(DT)
    drv.click(*pal_row_at(bu, "items", [it[0] for it in bu.blk_pal["items"]].index("forever")))
    for _ in range(2):
        drv.frame(DT)
    assert bu.blk_pal is None
    assert len(be.rows) > n
    assert any(r.kind == "block" and r.block.get("t") == "forever" for r in be.rows)


def test_the_palettes_keys_are_the_engines_and_b_closes_it(hh):
    ws, drv, bu, page = _blocks(hh)
    bu.act("add")
    drv.frame(DT)
    first = bu.blk_pal["cat"]
    for b in ("left", "down", "right"):    # onto the rail, the next kind, back on its list
        drv.press(b)
        drv.frame(DT)
        drv.frame(DT)
    assert bu.blk_pal["cat"] != first, "the second kind opened"
    drv.press("b")
    drv.frame(DT)
    drv.frame(DT)
    assert bu.blk_pal is None
    assert ws.menu_view == "blocks"


def test_delete_from_the_foot_and_see_code_from_the_menu(hh):
    ws, drv, bu, page = _blocks(hh)
    _by_finger(drv)
    be = bu.blocks_ed
    be.cur = next(i for i, r in enumerate(be.rows) if r.kind == "block" and r.depth > 0)
    n = len(be.rows)
    _tap(drv, page.rect_of("delete"))
    assert len(be.rows) < n
    _tap(drv, page.rect_of("more"))
    _tap(drv, _item(bu, page, "See code"))
    assert ws.menu_view == "code"


def test_a_tap_on_a_row_picks_it(hh):
    ws, drv, bu, page = _blocks(hh)
    from runtime.block_editor_ui import ROW
    be = bu.blocks_ed
    be.cur = 0
    x, y, w, h = page.rect_of("lines")
    drv.click(x + 20, y + 2 * ROW + ROW // 2)
    for _ in range(2):
        drv.frame(DT)
    assert be.cur == 2                 # the outline at its top


def test_a_settled_blocks_tab_paints_nothing(hh):
    ws, drv, bu, page = _blocks(hh)
    _by_finger(drv)
    assert _settles(ws, drv)
    _tap(drv, page.rect_of("add"))
    assert _settles(ws, drv)
