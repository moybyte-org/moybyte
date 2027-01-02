"""The desk Editor's workspaces (docs/history/look_2026-10.md step 30;
docs/media/look_2026-10/EDITOR_LAYOUT.md and MAXIMISE_VARIANTS.md's Resize):
the starting arrangements at both desk sizes, the free dividers and their
minimums, what the board remembers, and the desk Editor driven through the
host's keys and pointer."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import uitree_c                           # noqa: E402
from runtime import editor_panes as P      # noqa: E402
from runtime import host_app                # noqa: E402
from runtime import ui_draw                 # noqa: E402
from ws_helpers import install_shape, no_unlock_banner, quiesce, settle_badges  # noqa: E402
from tools.board_config import runtime_file  # noqa: E402

FULL_1024 = (6, 46, 1012, 548)              # full screen: the row is the top 40 px
STRIP_1024 = (6, 90, 1012, 504)             # the pictures' title-strip frame
FULL_800 = (6, 46, 788, 428)
DT = 1 / 30


@pytest.fixture(scope="module")
def placer(tmp_path_factory):
    """A desk whose workspace pages place at any area, for any cart shape,
    by the C engine's layout rule."""
    from runtime import editor_ui
    ws = host_app.build_workstation(str(tmp_path_factory.mktemp("placer")), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    ws.open_in_editor(install_shape(ws, "sky_run"))
    d = ws.editor_desk
    for key in editor_ui.SPACES:
        d._page(key)
    return d


def _page(d, key, area, game=True, **held):
    """Workspace `key`'s page placed over `area` from its start, then with
    the held sizes `held` (state name -> pixels): (page, {contents: rect})."""
    from runtime import editor_ui
    d.shows_game = lambda: game
    page = d._page(key)
    page.mem = None                              # every held size absent
    d._place(key, area, 1)
    if held:
        page._bind()
        for nm, v in held.items():
            d._put(editor_ui.s, nm, v)          # a write the C engine is handed: its version moves
        d._place(key, area, 1)
    return page, {pane: r for pane, r, _p in d._place(key, area, 1)[0]}


def _rects(d, key, area, **kw):
    return list(_page(d, key, area, **kw)[1].items())


# -- the starting arrangements --------------------------------------------------------

def test_the_workspaces_start_as_drawn_at_1024_full_screen(placer):
    d = placer
    assert _rects(d, "settings", FULL_1024) == [
        (("cards",), (6, 46, 360, 548)), (("game",), (372, 46, 646, 548))]
    assert _rects(d, "code", FULL_1024) == [
        (("code",), (6, 46, 666, 548)), (("game",), (678, 46, 340, 282)),
        (("sprites", "sounds", "maps", "log"), (678, 334, 340, 260))]
    assert _rects(d, "art", FULL_1024) == [
        (("paint",), (6, 46, 400, 548)), (("map", "game"), (412, 46, 606, 380)),
        (("sheet",), (412, 432, 606, 162))]
    assert _rects(d, "world", FULL_1024)[1:] == [
        (("game",), (678, 46, 340, 282)), (("actor", "stamps"), (678, 334, 340, 260))]
    assert _rects(d, "sound", FULL_1024) == [
        (("sounds",), (6, 46, 200, 548)), (("song",), (212, 46, 806, 214)),
        (("music",), (212, 266, 806, 328))]
    assert _rects(d, "blocks", FULL_1024) == [
        (("palette",), (6, 46, 200, 548)), (("blocks",), (212, 46, 460, 548)),
        (("scene", "game"), (678, 46, 340, 282)), (("made",), (678, 334, 340, 260))]


def test_with_no_game_the_panes_left_hold_its_room(placer):
    """The game in a window of its own: a pane left empty goes, a split
    left one child is that child, and the last one left takes the rest."""
    d = placer
    assert _rects(d, "settings", FULL_1024, game=False) == [(("cards",), FULL_1024)]
    assert _rects(d, "code", FULL_1024, game=False) == [
        (("code",), (6, 46, 666, 548)), (("sprites", "sounds", "maps", "log"), (678, 46, 340, 548))]
    assert _rects(d, "code", FULL_800, game=False)[1][0] == ("sprites", "sounds", "maps", "log")


def test_under_a_title_strip_the_scrolling_pane_gives_the_difference(placer):
    """EDITOR_LAYOUT.md's pictures: Art's Map 336 tall over the Sheet's 162;
    the Reference 216 under the Run slot's 282."""
    d = placer
    assert _rects(d, "art", STRIP_1024)[1:] == [
        (("map", "game"), (412, 90, 606, 336)), (("sheet",), (412, 432, 606, 162))]
    assert _rects(d, "code", STRIP_1024)[2][1] == (678, 378, 340, 216)


def test_at_800_one_tabbed_pane_stands_at_the_right(placer):
    d = placer
    assert _rects(d, "code", FULL_800) == [
        (("code",), (6, 46, 442, 428)),
        (("game", "sprites", "sounds", "maps", "log"), (454, 46, 340, 428))]
    # full screen gives Sprite 330 (MAXIMISE_VARIANTS.md); a restored 800 its 320
    assert _rects(d, "art", FULL_800)[0] == (("paint",), (6, 46, 330, 428))
    assert _rects(d, "art", (6, 90, 788, 384))[0] == (("paint",), (6, 90, 320, 384))
    # the Song over the Music pane's two octaves (`song_start`), and where
    # the area is shorter, the Song at its least over what is left
    assert _rects(d, "sound", FULL_800) == [
        (("song",), (6, 46, 788, 162)), (("music",), (6, 214, 788, 260))]
    assert _rects(d, "sound", (6, 90, 788, 384)) == [
        (("song",), (6, 90, 788, P.SONG_MIN[1])), (("music",), (6, 250, 788, 224))]


# -- the dividers ---------------------------------------------------------------------

def test_a_held_size_yields_to_its_neighbours_minimum(placer):
    d = placer
    _page_, panes = _page(d, "code", FULL_1024, z_right=0)
    assert panes[("code",)] == (6, 46, 686, 548)
    assert panes[("game",)][2] == P.GAME_MIN[0]          # the game at 1x, 320 wide
    # the right column's own split kept the Run slot's height
    assert panes[("game",)][3] == 282
    _page_, panes = _page(d, "code", FULL_1024, z_right=2000)
    assert panes[("code",)][2] == P.FLOOR[0]             # Code scrolls: its floor only


def test_a_canvas_pane_keeps_the_t_decks_page(placer):
    d = placer
    assert _page(d, "art", FULL_1024, z_paint=0)[1][("paint",)][2] == P.CANVAS_MIN[0]
    # the Map over the Sheet, the Game its tab: the larger least height
    assert _page(d, "art", FULL_1024, z_sheet=2000)[1][("map", "game")][3] == P.GAME_MIN[1]


def test_ctrl_0_puts_every_divider_back(placer):
    d = placer
    page, start = _page(d, "art", FULL_1024)
    page, moved = _page(d, "art", FULL_1024, z_paint=500, z_sheet=300)
    assert moved != start
    page.reset_sizes()
    assert {p: r for p, r, _ in d._place("art", FULL_1024, 1)[0]} == start


def test_the_board_remembers_the_sizes_and_reads_a_foreign_state_as_absent(placer):
    d = placer
    page, held = _page(d, "blocks", FULL_1024, z_palette=260)
    saved = [[list(sp[8]), list(sp[2])] for sp in sorted(page.splits.values(), key=lambda sp: sp[8])]
    d.ws.system.set("editor_panes", {d._mem_key("blocks", FULL_1024): saved,
                                     d._mem_key("art", FULL_1024): saved})
    page.mem = None
    assert {p: r for p, r, _ in d._place("blocks", FULL_1024, 1)[0]} == held
    other = d._page("art")
    other.mem = None
    start = _page(d, "art", FULL_1024)[1]
    other.mem = None
    d.ws.system.set("editor_panes", {d._mem_key("art", FULL_1024): saved})
    assert {p: r for p, r, _ in d._place("art", FULL_1024, 1)[0]} == start
    for junk in ([[[], ["x"]]], "junk"):
        other.mem = None
        d.ws.system.set("editor_panes", {d._mem_key("art", FULL_1024): junk})
        assert {p: r for p, r, _ in d._place("art", FULL_1024, 1)[0]} == start
    d.ws.system.set("editor_panes", {})


def test_ctrl_alt_arrows_reach_the_right_and_bottom_dividers(placer):
    d = placer
    for pane, code, moved in (("code", 0x111, ("code",)), ("game", 0x113, ("game",)),
                              ("side", 0x111, None), ("side", 0x113, None)):
        page, start = _page(d, "code", FULL_1024)
        page.pane_cur = pane
        gen = page.size_gen
        page.nudge(code)
        got = {p: r for p, r, _ in d._place("code", FULL_1024, 1)[0]}
        if moved is None:
            assert page.size_gen == gen and got == start
        else:
            assert got[moved][2:] != start[moved][2:]


def test_a_workspaces_minimum_is_its_panes_with_their_gutters(placer):
    d = placer
    assert _page(d, "art", FULL_1024)[0].minimum() == (320 + 6 + 320, 272 + 6 + 48)
    assert _page(d, "sound", FULL_1024)[0].minimum()[0] == 64 + 6 + 320


# -- on the desk ----------------------------------------------------------------------

@pytest.fixture
def desk(tmp_path):
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    cart = install_shape(ws, "sky_run")
    ws.open_in_editor(cart)
    drv = host_app.ConsoleDriver(ws)
    for _ in range(3):
        drv.frame(DT)
    return ws, drv


def _tap(drv, code, mods=0):
    if mods:
        drv.set_mods(mods)
        drv.frame(DT)
    drv.key_down(code, mods)
    drv.frame(DT)
    drv.key_up(code, mods)
    drv.frame(DT)
    if mods:
        drv.set_mods(0)
        drv.frame(DT)


def test_the_editor_left_lets_every_pages_store_go(desk, monkeypatch):
    """Its six workspaces, their panes' pages and headers, and its head row,
    at its window's X and at home; opened again, each workspace shows what it
    did."""
    ws, drv = desk
    cart = ws.editor_app.project.cart
    made, stores = uitree_c.CEngine._made, {}

    def store(self):
        if self.gone():
            stores[id(self)] = self
        return made(self)
    monkeypatch.setattr(uitree_c.CEngine, "_made", store)

    def shown():
        out = []
        for key in "123456":
            _tap(drv, ord(key), 1)
            for _ in range(3):
                drv.frame(DT)
            out.append((ws.editor_desk.key, bytes(ws.sys_canvas._buf)))
        return out
    first = shown()
    ws.wm.close_window_kind("menu")
    assert all(page.gone() for page in ws._editor_pages())
    stores.clear()
    ws.open_in_editor(cart)
    again = shown()
    assert [k for k, _b in again] == [k for k, _b in first]
    assert [k for (k, a), (_k, b) in zip(first, again) if a != b] == []
    assert len(stores) > 30
    ws.home.go_home()
    for _ in range(3):
        drv.frame(DT)
    assert {e.pages[0].__name__ for e in stores.values() if not e.gone()} <= {"strip", "badge"}


def test_the_editor_opens_full_screen_on_its_workspaces(desk):
    ws, _drv = desk
    d = ws.editor_desk
    assert ws.wm.windows["menu"].full()
    assert d.active() and ws.editor_layer() is d
    assert d.key == "settings" and ws.editor_app.tab == "cards"


def test_ctrl_digits_switch_workspaces_and_f6_moves_the_keys(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("4"), 1)                       # Ctrl+4: Art
    assert d.key == "art" and ws.editor_app.tab == "paint"
    _tap(drv, 0x101 + 5)                         # F6: Map · Game
    assert ws.editor_app.tab == "map"
    _tap(drv, 0x101 + 5, 2)                      # Shift+F6: back to the Sprite pane
    assert ws.editor_app.tab == "paint"
    _tap(drv, ord("]"), 1)                       # the browser's Ctrl+Tab
    assert d.key == "world" and ws.editor_app.tab == "scene"
    _tap(drv, 9, 1)                              # Ctrl+Tab
    assert d.key == "sound"


def test_moving_focus_commits_nothing_and_a_switch_owes_what_the_panes_hold(desk, monkeypatch):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("4"), 1)
    owed = []
    monkeypatch.setattr(ws.editor_app, "commit_later", lambda: owed.extend(ws.editor_app.unsaved()))
    _tap(drv, 0x101 + 5)
    d.switch("blocks")
    d.switch("art")
    assert owed == []
    ws.paint.sheet.pset(0, 0, 9)                 # the Sprite pane holds an edit
    ws.paint.dirty = True
    d.switch("code")
    assert owed == ["paint"]


def _painted(ws, drv, n=4):
    ws.pointer.visible = False
    settle_badges(ws)
    ws.toast_until = 0
    drawn = ws.frame_state.frames_drawn
    for _ in range(n):
        drv.frame(DT)
    return ws.frame_state.frames_drawn - drawn


def test_a_clean_switch_paints_once_and_a_commit_paints_again(desk):
    """The owed commit rides the frame's tail and shows nothing: a switch
    away from a clean tab paints the destination once; a tab that wrote
    paints once more, since a commit may move what the Editor shows. (A
    tab's page's first frame owes the next, which places its focus: each
    tab is shown once before, as is the pane beside each, a page of its own.)"""
    ws, drv = desk
    for tab in ("code", "paint", "cards"):
        ws.editor_app.set_tab(tab)
        _painted(ws, drv)
    ws.editor_app.set_tab("code")
    assert _painted(ws, drv) == 1
    ws.editor_app.set_tab("paint")
    assert _painted(ws, drv) == 1
    ws.paint.sheet.pset(0, 0, 9)
    ws.paint.sheet.dirty = True
    ws.editor_app.set_tab("cards")
    assert _painted(ws, drv) >= 2


def test_ctrl_alt_arrows_and_ctrl_0_move_and_reset_the_dividers(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)                       # Code: the Code pane focused
    w0 = d.panes()[0][1][2]
    _tap(drv, 0x111, 1 | 4)                      # Ctrl+Alt+Right
    assert d.panes()[0][1][2] == w0 + 8
    assert ws.system.get("editor_panes", None)    # remembered on the board
    _tap(drv, ord("0"), 1)
    assert d.panes()[0][1][2] == w0


def test_a_divider_dragged_by_the_pointer_lays_out_on_release(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)
    (_p, (x, y, w, h), _path), = [p for p in d.panes() if p[0] == ("code",)]
    gx, gy = x + w + 3, y + h // 2
    drv.touch(gx, gy)
    drv.frame(DT)
    drv.touch_drag(gx - 100, gy)
    drv.frame(DT)
    assert d.panes()[0][1][2] == w               # only its line moves while held
    drv.touch_up()
    drv.frame(DT)
    assert d.panes()[0][1][2] == w - 100


def _glass(ws):
    return bytes(ws.glass_canvas.to_rgb888())


def _shows_what_a_whole_repaint_shows(ws, drv):
    """The frames after an input, with no input of their own, leave the
    glass as a whole repaint of the same state draws it."""
    ws.pointer.visible = False
    settle_badges(ws)
    ws.toast_until = 0
    for _ in range(4):
        drv.frame(DT)
    got = _glass(ws)
    ws.mark_dirty()
    ws.wm._win_sig = None                        # every window and the desk drawn again
    for _ in range(3):
        drv.frame(DT)
    return got == _glass(ws)


def test_a_mouse_over_a_header_tool_shows_its_word_over_the_body(desk):
    """A mouse resting on a header's tool, with no press before it, hovers
    it: its word shows as the tooltip, over the pane's body, and goes
    when the mouse leaves the header."""
    from array import array
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("5"), 1)                       # World: the Scene's tools in its header
    n = next(i for i, p in enumerate(d.panes()) if "scene" in p[0])
    settle_badges(ws)
    ws.toast_until = 0
    for _ in range(3):
        drv.frame(DT)
    bx, by, bw, bh = d.head(n).rect_of("scene:delete/tool")
    ws.pointer.hovers = True
    ws.pointer.place(bx + bw // 2, by + bh // 2)
    for _ in range(3):
        drv.frame(DT)
    box = array("i", [0] * 4)
    assert d.head(n)._host.popped(box), "the tool's tooltip shows"
    cv = ws.sys_canvas

    def under():                                 # the body's rows under the tool
        return bytes(cv._buf[2 * cv.w * (by + bh):2 * cv.w * (by + bh + 30)])
    tipped = under()
    ws.pointer.place(bx + bw // 2, by + 200)
    for _ in range(3):
        drv.frame(DT)
    assert not d.head(n)._host.popped(box), "off the header, none"
    assert under() != tipped, "it drew over the body"


def test_a_greyed_tool_names_itself_under_a_resting_mouse(desk):
    """The Sprite pane's Stamp is greyed until a Copy fills the clip
    (`when="clip"`): no stop, so a press passes it by. A mouse resting on
    it still shows its tooltip, as on the tools beside it, and the tooltip
    says what it waits for; off it the tooltip goes, as a whole repaint
    shows. After More's Copy it takes the press, and its tooltip is its
    word alone."""
    from array import array
    ws, drv = desk
    quiesce(no_unlock_banner(ws))                # (opening the cart's badge banner down)
    d = ws.editor_desk
    d.switch("art")
    for _ in range(3):
        drv.frame(DT)
    pl = ws.paint_layer
    pane, r, _path = d.focused()
    assert d.tab_of(pane) == "paint"
    body = d._body(r, d._unit(), pane)

    def at(key):
        x, y, w, h = pl.rect_of(key)
        return body[0] + x + w // 2, body[1] + y + h // 2

    def rest(xy):
        drv.hover(*xy)
        for _ in range(3):
            drv.frame(DT)
        return pl._host.popped(array("i", [0] * 4))

    def click(key):
        drv.click(*at(key))
        for _ in range(3):
            drv.frame(DT)

    _x, ty, _w, th = pl.rect_of("stamp")
    y0, y1 = body[1] + ty + th, body[1] + ty + th + 40
    cv = ws.glass_canvas

    def tip_w(xy):
        """The width of what a mouse resting at `xy` draws under the tool
        row, against the same frame with the mouse off the row."""
        rest(blank)
        base = bytes(cv.to_rgb888())
        rest(xy)
        got = bytes(cv.to_rgb888())
        xs = [x for y in range(y0, y1) for x in range(cv.w)
              if got[3 * (y * cv.w + x):3 * (y * cv.w + x) + 3]
              != base[3 * (y * cv.w + x):3 * (y * cv.w + x) + 3]]
        return max(xs) - min(xs) + 1 if xs else 0

    click("pen")                                 # the pane's mouse is its own from its first press
    assert ws.paint.tool == ws.paint.PEN and not ws.paint.has_clip
    gx, gy, gw, gh = pl.rect_of("grid")
    blank = (body[0] + gx + gw // 2, body[1] + gy + gh // 2)
    assert not rest(blank), "a canvas wears no tooltip"
    assert rest(at("select")), "a live tool's tooltip"
    assert rest(at("stamp")), "a greyed tool names itself too"
    click("stamp")
    assert ws.paint.tool == ws.paint.PEN, "greyed, it takes no press"
    assert not rest(blank), "off it, none"
    assert _shows_what_a_whole_repaint_shows(ws, drv), "its tooltip leaves nothing behind"
    greyed = tip_w(at("stamp"))
    pl.act("more")
    for _ in range(3):
        drv.frame(DT)
    pl.run("copy")
    for _ in range(3):
        drv.frame(DT)
    assert ws.paint.has_clip
    worded = tip_w(at("stamp"))
    assert 0 < worded < greyed, "greyed, it says what it waits for"
    click("stamp")
    assert ws.paint.tool == ws.paint.STAMP


@pytest.mark.parametrize("fast", (False, True), ids=("press-then-release", "one-frame-click"))
def test_a_header_tools_tap_shows_with_no_input_after_it(desk, fast):
    """The panes' headers are their pages, drawn after the panes' bodies: a
    tap a header answers (a tab, a tool, Grow) changes what the bodies drew,
    and the frame that shows it is owed, never the next input."""
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("5"), 1)                       # World: the Scene's zoom in its header
    n = next(i for i, p in enumerate(d.panes()) if "scene" in p[0])
    for _ in range(3):
        drv.frame(DT)
    zoom = ws.scene_ui.scene_zoom
    bx, by, bw, bh = d.head(n).rect_of("scene:zoom/tool")
    drv.touch(bx + bw // 2, by + bh // 2)
    if not fast:
        drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    shows = _shows_what_a_whole_repaint_shows(ws, drv)
    assert ws.scene_ui.scene_zoom != zoom and shows
    bx, by, bw, bh = d.head(n).rect_of("grow")
    drv.touch(bx + bw // 2, by + bh // 2)
    if not fast:
        drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    shows = _shows_what_a_whole_repaint_shows(ws, drv)
    assert d.grown == d.panes()[n][0] and shows


def test_a_divider_dragged_shows_its_layout_with_no_input_after_it(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)
    (_p, (x, y, w, h), _path), = [p for p in d.panes() if p[0] == ("code",)]
    gx, gy = x + w + 3, y + h // 2
    drv.touch(gx, gy)
    drv.frame(DT)
    drv.touch_drag(gx - 100, gy)
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    assert d.panes()[0][1][2] == w - 100
    assert _shows_what_a_whole_repaint_shows(ws, drv)


def test_a_grown_pane_takes_the_workspace_and_esc_gives_it_back(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("4"), 1)
    _tap(drv, 13, 1 | 2)                         # Ctrl+Shift+Enter
    assert d.grown == ("paint",)
    drv.escape()
    drv.frame(DT)
    assert d.grown is None


def _sheet_page(d, part):
    """The first sheet page pane `part`'s canvas drew, in the desk's
    coordinates."""
    host = d.part(part)
    x, y = host._cv_xy
    g = host._sheet_at
    return (x + g[0], y + g[1], g[2], g[3])


def test_a_sheet_pick_sets_the_sprite_and_the_brush_and_a_slide_previews(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("4"), 1)
    drv.frame(DT)
    x, y, w, h = _sheet_page(d, "sheet")
    tw = w // 16
    drv.touch(x + 3 * tw + 1, y + 1)
    drv.frame(DT)
    assert ws.paint.n == 3
    drv.touch_drag(x + 5 * tw + 1, y + tw + 1)
    drv.frame(DT)
    assert ws.paint.n == 16 + 5                 # each sprite it passes shows
    drv.touch_up()
    drv.frame(DT)
    assert ws.paint.n == 21
    assert ws.map_ui.mapedit.n == 21


def _card_bodies_hidden(ws, drv, keys, monkeypatch, label):
    """A badge a workspace finds would raise its banner, whose shine moves
    between the two shots: every badge is found first."""
    from runtime import editor_desk
    no_unlock_banner(ws)
    quiesce(ws)
    d = ws.editor_desk

    def shot(key):
        d.switch(key)
        for _ in range(3):
            drv.frame(DT)
        ws.mark_dirty()
        drv.frame(DT)
        return bytes(ws.sys_canvas.to_rgb888())

    for key in keys:
        got = shot(key)
        monkeypatch.setattr(editor_desk, "_FILLS_BODY", ())
        want = shot(key)
        monkeypatch.undo()
        assert got == want, "%s %s: a card's body showed" % (key, label)


@pytest.mark.parametrize("theme,variant", [("moy", "light"), ("moy", "dark"),
                                           ("contrast", "dark"), ("blocks", "light")])
def test_a_pane_that_fills_its_body_hides_the_cards_body(desk, theme, variant, monkeypatch):
    """`_FILLS_BODY`'s panes draw their card down to the header only: the
    workspaces showing them paint the same pixels as with the whole card."""
    ws, drv = desk
    ws.look.set_theme(theme, persist=False, variant=variant)
    _card_bodies_hidden(ws, drv, ("settings", "code", "art", "world"), monkeypatch,
                        "%s/%s" % (theme, variant))


def test_a_settled_workspace_paints_nothing(desk):
    """With no input the redraw gate draws no frame on any workspace."""
    ws, drv = desk
    for key in P.KEYS:
        ws.editor_desk.switch(key)
        ws.pointer.visible = False
        settle_badges(ws)
        ws.toast_until = 0
        for _ in range(4):
            drv.frame(DT)
        drawn = ws.frame_state.frames_drawn
        for _ in range(8):
            drv.frame(DT)
        assert ws.frame_state.frames_drawn == drawn, "an idle %s workspace painted" % key


def test_a_handheld_never_loads_the_desk_editor(tmp_path):
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    assert ws.editor_desk is None


def _pane(d, content):
    return next(r for pane, r, _p in d.panes() if content in pane)


def test_the_wheel_zooms_the_map_in_whole_steps_and_shift_wheel_pans(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("4"), 1)                       # Art: the Map beside the Sprite
    x, y, w, h = _pane(d, "map")
    drv.hover(x + w // 2, y + h // 2)
    drv.frame(DT)
    mu = ws.map_ui
    z = mu.map_zoom
    drv.wheel(0, -1)                             # a notch up: in
    drv.frame(DT)
    assert mu.map_zoom == z + 1
    drv.wheel(0, 1)
    drv.frame(DT)
    assert mu.map_zoom == z
    cam = mu.mapedit.cam_x
    drv.wheel(0, 3, 2)                           # Shift+wheel: across
    drv.frame(DT)
    drv.set_mods(0)
    assert mu.mapedit.cam_x > cam


def test_a_middle_drag_pans_the_scene(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("5"), 1)                       # World
    x, y, w, h = _pane(d, "scene")
    su = ws.scene_ui
    su.scene_zoom = len(su.layout.zooms) - 1     # zoomed in: room to pan
    se = su.sceneedit
    se.cam_x = se.cam_y = 0
    drv.middle(x + w // 2, y + h // 2, True)
    drv.frame(DT)
    drv.hover(x + w // 2 - 120, y + h // 2)
    drv.frame(DT)
    drv.middle(x + w // 2 - 120, y + h // 2, False)
    drv.frame(DT)
    assert se.cam_x > 0


def test_an_idle_code_pane_reads_its_document_only_after_a_key(desk, monkeypatch):
    """A Code edit made in its pane owes the playtest a restart (E-02), and
    the check compares the whole source: a frame with no key asks nothing
    (it built the source's text every frame, ~5 KB of garbage a frame on
    the P4), a typed key still owes it."""
    ws, drv = desk
    _tap(drv, ord("3"), 1)                      # Code: the Code pane focused
    app = ws.editor_app
    asked = []
    real = app._tab_is_clean
    monkeypatch.setattr(app, "_tab_is_clean", lambda tab: asked.append(tab) or real(tab))
    for _ in range(10):
        drv.frame(DT)
    assert asked == []
    _tap(drv, ord("x"))
    assert "code" in asked and "code" in app.start_owed


def test_the_wheel_scrolls_the_code_pane_past_its_caret_and_a_key_brings_it_back(desk):
    """The wheel moves the view, not the caret, and nothing pulls the view
    back to the caret: the pane's layout is set every frame, and adopting
    it keeps the view where the wheel put it. A typed key shows the caret."""
    ws, drv = desk
    _tap(drv, ord("3"), 1)                      # Code: the Code pane focused
    d = ws.editor_desk
    ed = ws.editor
    ed.set_text("\n".join("v%d = 1" % i for i in range(300)))
    x, y, w, h = _pane(d, "code")
    ox, oy = d._origin()
    drv.hover(ox + x + w // 2, oy + y + h // 2)
    drv.frame(DT)
    for _ in range(110):
        drv.wheel(0, 1)
        drv.frame(DT)
    assert ed.top + ed.ROWS == len(ed.lines), "the last line is shown"
    assert (ed.row, ed.col) == (0, 0), "the caret stays"
    _tap(drv, ord("x"))
    for _ in range(30):                         # the view glides back to the caret
        drv.frame(DT)
    assert ed.top <= ed.row < ed.top + ed.ROWS and ed.lines[0].startswith("x")


def test_play_runs_the_game_in_the_run_slot_and_stop_ends_it(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)                       # Code: the Run slot over the Reference
    _tap(drv, 13, 1)                             # Ctrl+Enter: Play
    for _ in range(4):
        drv.frame(DT)
    win = ws.wm.windows["desktop"]
    x, y, w, h = _pane(d, "game")
    gx, gy, gw, gh = win.docked
    assert (gw, gh) == (320, 240)                # the game at 1x, in the slot
    assert x <= gx and gx + gw <= x + w and y + P.HEADER <= gy and gy + gh <= y + h
    assert ws.wm.z_order[-1] == "desktop"
    _tap(drv, ord("."), 1)                       # Ctrl+.: Stop
    for _ in range(3):
        drv.frame(DT)
    assert "desktop" not in ws.wm.windows


@pytest.mark.parametrize("title", ["Notes", "Calc"])
def test_an_app_played_in_the_run_slot_lays_out_at_the_slot(desk, title):
    """An app cart has no raster to scale: Play docks its window in the
    Run slot and the app lays out at that window's content, inside the
    pane, its canvas past it shown nowhere, and the pane names no scale.
    Its window once took the whole work area and drew across the Code
    pane and past the Editor's edge."""
    ws, drv = desk
    d = ws.editor_desk
    quiesce(no_unlock_banner(ws))                # no badge's banner over the Code pane
    cart = next(c for c in ws.carts.all if c.get("title") == title)
    ws.open_in_editor(cart)
    for _ in range(3):
        drv.frame(DT)
    _tap(drv, ord("3"), 1)                       # Code: the Run slot beside it
    x, y, w, h = _pane(d, "game")
    gv = ws.glass_canvas
    left = _pane(d, "code")

    def code_pane():                             # its body, inside its focus ring
        buf, st = bytes(gv._buf), 2 * gv.w
        x0, x1 = left[0] + 8, left[0] + left[2] - 8
        return [buf[yy * st + 2 * x0:yy * st + 2 * x1]
                for yy in range(left[1] + P.HEADER, left[1] + left[3] - 8)]

    _tap(drv, 13, 1)                             # Ctrl+Enter: Play
    for _ in range(6):
        drv.frame(DT)
    assert ws.editor_app.playing() and ws.run.app_window_canvas
    win = ws.wm.windows["desktop"]
    gx, gy, gw, gh = win.docked
    assert x <= gx and gx + gw <= x + w and y + P.HEADER <= gy and gy + gh <= y + h
    assert ws.app_window_size() == (gw, gh)      # what the app's _layout is told
    assert d._status("game") == ""
    playing = code_pane()
    _tap(drv, ord("."), 1)                       # Ctrl+.: Stop
    for _ in range(3):
        drv.frame(DT)
    assert "desktop" not in ws.wm.windows
    assert code_pane() == playing                # the app drew nothing over the Code pane


def test_a_docked_game_moves_with_its_editor_window(desk):
    """The Editor's content is stamped, not drawn, while its window is
    dragged, so the docked playtest follows its host in the WM: it stands
    where the Run slot is at every step, never where the slot was."""
    ws, drv = desk
    _tap(drv, ord("3"), 1)
    _tap(drv, 13, 1)                             # Ctrl+Enter: Play
    for _ in range(4):
        drv.frame(DT)
    ws.wm.full_key()                             # the Editor restored: a window to drag
    for _ in range(4):
        drv.frame(DT)
    menu, game = ws.wm.windows["menu"], ws.wm.windows["desktop"]

    def off():
        cx, cy = menu.content_rect()[:2]
        return game.docked[0] - cx, game.docked[1] - cy, game.docked[2], game.docked[3]

    held = off()
    x0, y0 = menu.x + 200, menu.y + menu.title_h // 2
    drv.touch(x0, y0)
    drv.frame(DT)
    for i in range(1, 6):
        drv.touch_drag(x0 - 20 * i, y0 + 6 * i)
        drv.frame(DT)
        assert off() == held
    drv.touch_up()
    for _ in range(3):
        drv.frame(DT)
    assert (menu.x, menu.y) != (x0 - 200, y0 - menu.title_h // 2)
    assert off() == held and (game.x, game.y) == game.docked[:2]


def test_closing_the_editor_ends_its_playtest(desk):
    """Closing the Editor closes its playtest (owner, 2026-10-31), the way
    the pause card's Quit ends a run: its world released, its pmem
    flushed, its window gone."""
    ws, drv = desk
    _tap(drv, ord("3"), 1)
    _tap(drv, 13, 1)
    for _ in range(4):
        drv.frame(DT)
    assert ws.wm.windows["desktop"].docked
    released = []
    orig = ws.run.player.release_world
    ws.run.player.release_world = lambda **k: (released.append(1), orig(**k))[1]
    ws.wm.close_window_kind("menu")
    for _ in range(3):
        drv.frame(DT)
    assert released and "desktop" not in ws.wm.windows
    assert not ws.wm.stack.has("desktop") and "menu" not in ws.wm.windows


def test_closing_the_editor_ends_the_run_it_started_for_play(desk):
    """The Editor starts its cart for PLAY without showing it; closing the
    Editor before any playtest ends that run too, so its process is no
    longer the one the shell acts as (the browser's Music, opened next from
    the desk, was refused as the cart)."""
    from runtime import moy_log as L
    ws, drv = desk
    pid = ws.run.player.pid
    assert pid and L.current() == pid and "desktop" not in ws.wm.windows
    ws.wm.close_window_kind("menu")
    for _ in range(3):
        drv.frame(DT)
    assert ws.run.player.pid is None and L.current() == L.SHELL


def test_a_desk_game_is_heard_whatever_holds_the_keys(desk):
    """Only Editor Junior's docked game plays on muted while the editor
    holds the keys (`InputPolicy.heard`): the full Editor's playtest, and a
    game in a window of its own, are heard beside a focused Editor (owner,
    2026-12-01: "when windowed the sound stops playing")."""
    from runtime import audio_session
    na = audio_session.native()
    if na is None:
        pytest.skip("no host audio (no C compiler)")
    ws, drv = desk
    _tap(drv, ord("3"), 1)
    _tap(drv, 13, 1)
    for _ in range(4):
        drv.frame(DT)
    game = ws.wm.windows["desktop"]
    assert game.docked and na.focused() == ws.run.audio.h
    ws.wm.move_focus("menu")                     # the Editor worked in beside its playtest
    drv.frame(DT)
    assert ws.wm.focus_key == "menu" and na.focused() == ws.run.audio.h
    ws.wm.move_focus("desktop")
    ws.system_key()
    ws.pause.choose(ws.pause.rows.index(ws.pause.WINDOW))
    for _ in range(3):
        drv.frame(DT)
    assert game.own and game.docked is None
    ws.wm.move_focus("menu")                     # a window of its own, behind the Editor
    drv.frame(DT)
    assert ws.wm.focus_key == "menu" and na.focused() == ws.run.audio.h


def test_closing_the_editor_keeps_a_game_moved_to_a_window(desk):
    """The pause card's Play in a window takes the docked playtest out of
    the Run slot into a window of its own, its run going on; that window
    is no playtest of the Editor's, and closing the Editor leaves it
    running, framed and focused."""
    ws, drv = desk
    _tap(drv, ord("3"), 1)
    _tap(drv, 13, 1)
    for _ in range(4):
        drv.frame(DT)
    game = ws.wm.windows["desktop"]
    assert game.docked and ws.wm.focus_key == "desktop"
    ws.system_key()                              # Super over the docked game
    assert ws.pause.open and ws.pause.WINDOW in ws.pause.rows
    ws.pause.choose(ws.pause.rows.index(ws.pause.WINDOW))
    for _ in range(3):
        drv.frame(DT)
    assert game.docked is None and not game.minimized and not ws.run.player.pace.paused
    assert game.content_rect() != (game.x, game.y, game.w, game.h)   # framed
    assert not ws.editor_app.playing(), "the Editor's Play is Play again"
    ws.wm.close_window_kind("menu")
    for _ in range(3):
        drv.frame(DT)
    assert ws.wm.window_kinds() == ["desktop"] and ws.wm.windows["desktop"] is game
    assert game.docked is None and not game.minimized
    assert ws.wm.focus_key == "desktop" and not ws.run.player.pace.paused


def _play_docked(ws, drv):
    """Code's Run slot playing the cart, the Editor full screen."""
    _tap(drv, ord("3"), 1)
    _tap(drv, 13, 1)                             # Ctrl+Enter: Play
    for _ in range(4):
        drv.frame(DT)
    game = ws.wm.windows["desktop"]
    assert ws.wm.windows["menu"].full() and game.docked
    assert not ws.run.player.pace.paused
    return game


def _shows_alone(ws, game):
    """Whether the playtest stands on the glass outside its Editor: its
    window shown with no slot to stand in."""
    return game.docked is None and not game.minimized and "desktop" in ws.wm.windows


def _leave_by_screens(ws, drv):
    ws.screens.go(0)                             # the bar's desk screen (Super+Left)
    ws.screens.slide.end()                       # a cut: the slide runs on the wall clock


def _leave_by_home(ws, drv):
    ws.home.home_key()                           # HOME: every window to its chip


def _leave_by_chip(ws, drv):
    for _ in range(2):                           # the Editor's chip: focus it, then
        ws.wm.chip_tap("menu")                   # minimise it
        drv.frame(DT)
        if ws.wm.windows["menu"].minimized:
            break


def _back_by_screens(ws, drv):
    ws.screens.go(1)
    ws.screens.slide.end()


def _back_by_home(ws, drv):
    ws.home.home_key()                           # HOME again: every window back


def _back_by_chip(ws, drv):
    ws.wm.chip_tap("menu")


@pytest.mark.parametrize("leave, back", [
    (_leave_by_screens, _back_by_screens),
    (_leave_by_home, _back_by_home),
    (_leave_by_chip, _back_by_chip),
], ids=["screens", "home", "chip"])
def test_the_editors_game_waits_in_it_while_the_editor_is_off_the_glass(desk, leave, back):
    """A game run from the Editor never leaves it for a window of its own
    (#354): the Editor leaving the glass -- the desk's screen, HOME, its
    chip -- hides the playtest with its run held by the Player's pause
    (no tick, its music stopped), and the Editor back on the glass gives
    the run back where it stood, docked in its slot."""
    ws, drv = desk
    game = _play_docked(ws, drv)
    leave(ws, drv)
    for _ in range(4):
        drv.frame(DT)
        assert not _shows_alone(ws, game), "the playtest stood outside its Editor"
    assert ws.wm.windows["menu"].minimized
    assert ws.run.player.pace.paused, "the playtest runs on with its Editor gone"
    back(ws, drv)
    for _ in range(4):
        drv.frame(DT)
    assert ws.wm.windows["desktop"] is game and game.docked and not game.minimized
    assert not ws.run.player.pace.paused


@pytest.mark.parametrize("leave, back, holder", [
    (_leave_by_screens, _back_by_screens, "desktop"),
    (_leave_by_screens, _back_by_screens, "menu"),
    (_leave_by_home, _back_by_home, "desktop"),
    (_leave_by_home, _back_by_home, "menu"),
    (_leave_by_chip, _back_by_chip, "menu"),     # its chip takes the keys first
], ids=["screens-game", "screens-editor", "home-game", "home-editor", "chip-editor"])
def test_the_keys_go_back_to_whichever_held_them_when_the_editor_left(desk, leave, back, holder):
    """The Editor back on the glass gives the keys to whichever of it and
    its playtest held them when it left: a game that held them takes them
    again with no tap (Junior's music is heard again at once), an Editor
    that held them keeps them."""
    ws, drv = desk
    game = _play_docked(ws, drv)
    ws.wm.move_focus(holder)
    drv.frame(DT)
    leave(ws, drv)
    for _ in range(4):
        drv.frame(DT)
    assert ws.wm.focus_key is None
    back(ws, drv)
    for _ in range(4):
        drv.frame(DT)
    assert game.docked and not game.minimized and not ws.run.player.pace.paused
    assert ws.wm.focus_key == holder


def test_the_chip_of_a_hidden_playtest_brings_its_editor(desk):
    """A playtest the Editor hides with its run held (a workspace with no
    game on show) is part of the Editor: its chip brings the Editor to the
    front, never the game out alone."""
    ws, drv = desk
    game = _play_docked(ws, drv)
    ws.wm.move_focus("menu")                     # the Editor's keys
    _tap(drv, ord("6"), 1)                       # Sound: no game on show
    for _ in range(3):
        drv.frame(DT)
    assert game.minimized and ws.run.player.pace.paused
    ws.wm.chip_tap("menu")                       # the focused Editor's chip: off the glass
    drv.frame(DT)
    assert ws.wm.windows["menu"].minimized
    assert "desktop" in [k for k, _r, _t in ws.wm.chip_rects()]
    ws.wm.chip_tap("desktop")                    # the playtest's chip
    for _ in range(4):
        drv.frame(DT)
        assert not _shows_alone(ws, game), "the playtest stood outside its Editor"
    assert not ws.wm.windows["menu"].minimized


def test_junior_s_game_is_heard_again_after_waiting_with_its_editor(desk):
    """Junior's docked game is muted while the Editor holds the keys, so
    HOME, which takes the keys first, held it with no session to give
    back: once the run is given back with the keys it held, its music is
    in the mix again with no tap (on glass, 2026-12-17)."""
    from runtime import audio_session
    na = audio_session.native()
    if na is None:
        pytest.skip("no host audio (no C compiler)")
    ws, drv = desk
    ws.open_in_editor(next(c for c in ws.carts.all if c["title"] == "Moy's Jump"))
    for _ in range(3):
        drv.frame(DT)
    assert ws.editor_app.junior
    ws.text.leave_menu()                         # Play
    for _ in range(4):
        drv.frame(DT)
    game = ws.wm.windows["desktop"]
    ws.wm.move_focus("desktop")
    drv.frame(DT)
    assert game.docked and na.focused() == ws.run.audio.h
    ws.home.home_key()
    for _ in range(3):
        drv.frame(DT)
    assert game.minimized and ws.run.player.pace.paused and na.focused() == 0
    ws.home.home_key()                           # back: the keys the game's again
    for _ in range(3):
        drv.frame(DT)
    assert game.docked and not ws.run.player.pace.paused
    assert ws.wm.focus_key == "desktop" and na.focused() == ws.run.audio.h


def test_home_leaves_a_game_moved_to_a_window_playing(desk):
    """A game the pause card moved to a window of its own is no playtest:
    HOME shows the desk beside it, its run going on."""
    ws, drv = desk
    game = _play_docked(ws, drv)
    ws.system_key()
    ws.pause.choose(ws.pause.rows.index(ws.pause.WINDOW))
    for _ in range(3):
        drv.frame(DT)
    assert game.own
    ws.home.home_key()
    for _ in range(3):
        drv.frame(DT)
    assert ws.wm.windows["menu"].minimized and _shows_alone(ws, game)
    assert ws.wm.focus_key == "desktop" and not ws.run.player.pace.paused


def test_a_playtest_paused_when_its_editor_leaves_comes_back_paused(desk):
    """The pause card open over the playtest when the Editor leaves the
    glass closes into the Run slot's pause: no card rides over the desk,
    the run stays held, and the Editor comes back with its slot paused
    under Play, which gives the run back."""
    ws, drv = desk
    game = _play_docked(ws, drv)
    ws.system_key()                              # Super over the docked game
    drv.frame(DT)
    assert ws.pause.open
    ws.screens.go(0)
    for _ in range(4):
        drv.frame(DT)
        assert not _shows_alone(ws, game)
    assert not ws.pause.open and ws.run.player.pace.paused
    ws.screens.go(1)
    for _ in range(4):
        drv.frame(DT)
    d = ws.editor_desk
    assert d.paused and game.minimized and ws.run.player.pace.paused
    d.pause(False)
    for _ in range(3):
        drv.frame(DT)
    assert game.docked and not ws.run.player.pace.paused


def test_a_workspace_chord_beside_the_focused_game_moves_its_slot(desk):
    """Ctrl+digits while the docked game holds the keys switch the
    Editor's workspace on the glass: the Editor, stamped while it is not
    focused, draws again, so a workspace with no game on show hides the
    playtest with its run held (the keys back to the Editor) and one
    with a Run slot shows it there, going on."""
    ws, drv = desk
    game = _play_docked(ws, drv)
    assert ws.wm.focus_key == "desktop"
    code_slot = game.docked
    _tap(drv, ord("6"), 1)                       # Sound: no game on show
    for _ in range(3):
        drv.frame(DT)
    assert ws.editor_desk.key == "sound"
    assert game.minimized and ws.run.player.pace.paused
    assert ws.wm.focus_key == "menu"
    _tap(drv, ord("1"), 1)                       # Settings: its game pane
    for _ in range(3):
        drv.frame(DT)
    assert game.docked and game.docked != code_slot
    assert not ws.run.player.pace.paused


def _contents(d):
    return [c for pane, _r, _p in d.panes() for c in pane]


def test_a_game_moved_to_a_window_leaves_the_workspaces_until_it_closes(desk):
    """While the game plays in a window of its own the Editor has no Game
    tab: Code's right column holds the panes left in the Run slot's room,
    and Art's Map pane is the Map alone; when that window closes the Game
    tabs come back, Art's on the Map it showed before Play."""
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)                       # Code: Run slot over the context pane
    before = {pane: r for pane, r, _p in d.panes()}
    _tap(drv, ord("4"), 1)                       # Art: Map · Game
    _tap(drv, 13, 1)                             # Play: the pane turns to Game
    for _ in range(4):
        drv.frame(DT)
    assert d.tab_of(("map", "game")) == "game"
    ws.system_key()
    ws.pause.choose(ws.pause.rows.index(ws.pause.WINDOW))
    for _ in range(3):
        drv.frame(DT)
    assert "game" not in _contents(d) and ("map",) in [p for p, _r, _x in d.panes()]
    ws.wm.move_focus("menu")                    # the Editor takes the keys back
    _tap(drv, ord("3"), 1)
    assert "game" not in _contents(d)
    after = {pane: r for pane, r, _p in d.panes()}
    rest = ("sprites", "sounds", "maps", "log")
    gx, gy, gw, _gh = before[("game",)]
    assert after[rest][:3] == (gx, gy, gw), "the column's panes take the Run slot's room"
    ws.wm.close_window_kind("desktop")
    for _ in range(3):
        drv.frame(DT)
    assert ("game",) in {pane for pane, _r, _p in d.panes()}
    _tap(drv, ord("4"), 1)
    assert d.tab_of(("map", "game")) == "map"


def test_play_selects_the_game_tab_and_stop_gives_the_map_back(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("4"), 1)                       # Art: Map · Game
    pane = ("map", "game")
    assert d.tab_of(pane) == "map"
    _tap(drv, 13, 1)
    for _ in range(4):
        drv.frame(DT)
    assert d.tab_of(pane) == "game" and ws.wm.windows["desktop"].docked
    _tap(drv, ord("."), 1)
    for _ in range(3):
        drv.frame(DT)
    assert d.tab_of(pane) == "map"


def _click(drv, x, y):
    drv.touch(x, y)
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    drv.frame(DT)


def test_the_actor_pane_flips_and_removes_the_picked_actor(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("5"), 1)                       # World
    se = ws.scene_ui.sceneedit
    se.sel = 0
    a = se.selected()
    flip = bool(a.get("flip"))
    n = len(se.rows)
    ws.mark_dirty()
    drv.frame(DT)
    part = d.part("actor")
    box = part.rect_of("flip")
    _click(drv, box[0] + box[2] - 8, box[1] + box[3] // 2)
    assert bool(se.rows[0].get("flip")) != flip
    box = part.rect_of("remove")
    _click(drv, box[0] + box[2] // 2, box[1] + box[3] // 2)
    assert len(se.rows) == n - 1


def _arrow(drv, k, n=1):
    for _ in range(n):
        drv.press(k)
        drv.frame(DT)
        drv.frame(DT)


def test_the_actor_pane_by_keys_alone(desk):
    """The arrows walk the Actor pane's stops from its tag field down to
    Remove, whose A removes the picked actor."""
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("5"), 1)                       # World
    se = ws.scene_ui.sceneedit
    se.sel = 0
    n = len(se.rows)
    d.focus_pane([d.tab_of(p) for p, _r, _p in d.panes()].index("actor"))
    ws.mark_dirty()
    drv.frame(DT)
    pg = d.part("actor").page
    assert pg._focus_key() == "tag"
    for _ in range(8):
        if pg._focus_key() == "remove":
            break
        _arrow(drv, "down")
    for _ in range(4):
        if pg._focus_key() == "remove":
            break
        _arrow(drv, "right")
    assert pg._focus_key() == "remove"
    _arrow(drv, "a")
    assert len(se.rows) == n - 1


def test_the_sheet_wraps_its_pages_into_a_grid_its_stepper_zooms(desk):
    """The Sheet's pages stand as many across as the pane takes and wrap
    into the rows its height takes; Zoom out shows more of them, smaller,
    and a press still picks the sprite under it; Zoom in makes them larger,
    and the stepper stops at its ends."""
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("4"), 1)                       # Art
    drv.frame(DT)
    host = d.part("sheet")
    assert d._sheet_zoom == 2
    g = host._sheet_at
    tw2, shown2 = g[8], g[6]
    assert host.rect_of("zoom_row") is not None
    host.act("zoom", -1)
    drv.frame(DT)
    drv.frame(DT)
    g = host._sheet_at
    assert d._sheet_zoom == 1 and g[8] == tw2 // 2 and g[6] >= shown2
    host.act("zoom", -1)
    assert d._sheet_zoom == 1
    assert (g[5], g[6]) == (4, 4)                # the four pages in one row
    # a narrower canvas wraps them: two across, two down, a press on the
    # second row's first tile is page 3's first sprite
    host.draw_sheet(ws.sys_canvas, 0, 0, 2 * (128 + 20), 2 * 64 + 6)
    g = host._sheet_at
    assert (g[5], g[6], g[7]) == (2, 4, 0), g
    assert host._tile_at(g[0] + 1, g[1] + g[3] + g[9] + 1) == 2 * 128
    assert host._tile_at(g[0] + g[2] + g[4] + 8 + 1, g[1] + 1) == 128 + 1
    for _ in range(5):
        host.act("zoom", 1)
    drv.frame(DT)
    assert d._sheet_zoom == 4 and host._sheet_at[8] == 2 * tw2


def test_the_sprite_pane_says_what_the_flags_are_for(desk):
    """Under the sprite's eight flags a line says they are the game's, read
    with fget and set with fset."""
    ws, drv = desk
    _tap(drv, ord("4"), 1)                       # Art
    drv.frame(DT)
    drv.frame(DT)
    assert ws.paint_layer.page.rect_of("flags_help") is not None


def test_the_sheet_by_keys_alone(desk):
    """The Sheet's arrows pick the next sprite, a row's step down the
    next row's; the Sprite pane and the map's brush follow."""
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("4"), 1)                       # Art
    d.focus_pane([d.tab_of(p) for p, _r, _p in d.panes()].index("sheet"))
    ws.mark_dirty()
    drv.frame(DT)
    n = ws.paint.n
    _arrow(drv, "right")
    assert ws.paint.n == n + 1
    _arrow(drv, "down")
    assert ws.paint.n == n + 17 and ws.map_ui.mapedit.n == n + 17


def test_the_sounds_list_picks_a_slot_playing_the_sound_or_the_sound_alone(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("6"), 1)                       # Sound
    drv.frame(DT)
    me = ws.music_ui.musicedit
    assert len(me.bank.sfx) >= 2
    part = d.part("sounds")
    bx, by, bw, _bh = part.rect_of("snds_view")
    rh = part._row_h()
    _click(drv, bx + bw // 3, by + rh + rh // 2)        # sound 2, numbered from 1
    at = me.first_slot(1)
    if at is None:
        assert not me.in_song() and me.sfx_idx == 1
    else:
        assert me.in_song() and (me.slot, me.lane) == at


def test_a_stamp_pick_sets_the_scenes_brush(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("5"), 1)
    pane = ("actor", "stamps")
    d._tabs[pane] = 1
    ws.mark_dirty()
    drv.frame(DT)
    x, y, w, h = _sheet_page(d, "stamps")
    tw = w // 16
    _click(drv, x + 6 * tw + 1, y + 1)
    assert ws.scene_ui.sceneedit.n == 6


def test_a_right_click_on_an_actor_in_the_scene_pane_takes_it_as_the_stamp(desk):
    """The scene pane's right button, as the Map's and the sprite grid's:
    the pane's context (`EditorDesk.context`) reaches the Scene layer's,
    which hands its world a "menu" event (`SceneEditorUI.view_menu`)."""
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("5"), 1)                       # World
    pane, r, _p = next(t for t in d.panes() if "scene" in t[0])
    body = d._body(r, d._unit(), pane)
    x, y = body[0] + body[2] // 2, body[1] + body[3] // 2
    su = ws.scene_ui
    se = su.sceneedit
    wx, wy = d._in_pane("scene", body, su._world_at, x - body[0], y - body[1])
    se.snap = False
    se.place(wx, wy, "gem")
    tile = se.n
    se.set_brush(tile + 1)
    se.select_at(-100, -100)                     # nothing picked
    rows = [dict(a) for a in se.rows]
    ws.mark_dirty()
    drv.frame(DT)
    for down in (True, False):
        drv.secondary(x, y, down)
        drv.frame(DT)
    assert (se.n, se.stamp_tag) == (tile, "gem")
    assert se.selected() is None and se.rows == rows


def test_the_map_and_scene_panes_open_at_2x_and_their_header_tools_act(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("4"), 1)
    assert ws.map_ui.map_zoom == 1               # 16 px a cell: 2x
    d._head_tool("map:flood")
    assert ws.map_ui.map_tool == "flood" and d._tool_on("map:flood")
    d._head_tool("map:erase")
    assert ws.map_ui.map_erase and not d._tool_on("map:flood")
    me = ws.map_ui.mapedit
    tm = me.tilemap
    for x, y, t in ((0, 0, 1), (1, 0, 2), (0, 1, 3), (1, 1, 4)):
        tm.mset(x, y, t)
    me.set_selection(0, 0, 1, 1)
    d._head_tool("map:fliph")                     # the selection's flip and rotate
    assert [tm.mget(0, 0), tm.mget(1, 0), tm.mget(0, 1), tm.mget(1, 1)] == [2, 1, 4, 3]
    d._head_tool("map:rot")
    assert [tm.mget(0, 0), tm.mget(1, 0), tm.mget(0, 1), tm.mget(1, 1)] == [4, 2, 3, 1]
    assert ws.map_ui.map_erase and not d._tool_on("map:rot")
    _tap(drv, ord("5"), 1)
    assert ws.scene_ui.scene_zoom == 1
    se = ws.scene_ui.sceneedit
    snap = se.snap
    d._head_tool("scene:snap")
    assert se.snap != snap


def test_a_reference_pick_inserts_its_call_at_the_caret(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)                       # Code: the Reference's Sprites
    ws.mark_dirty()
    drv.frame(DT)
    x, y, w, h = _sheet_page(d, "sprites")
    tw = w // 16
    _click(drv, x + 6 * tw + 1, y + 1)
    assert d._cur_sprite() == 6
    ws.editor.row, ws.editor.col = 0, 0
    ws.mark_dirty()
    drv.frame(DT)
    bx, by, bw, bh = d.part("sprites").rect_of("insert")
    _click(drv, bx + bw // 2, by + bh // 2)
    assert ws.editor.text().startswith("spr(6, x, y)")


# -- the Music pane (its uitree page over the MusicEditor core) ----------------------
# The full Music editor's verbs are tests/test_music_editor_ui.py's; here the
# pane on the desk: its page, its grid under a press, the keys, the name, the
# Sounds list's New sound and Record, a clip's tools, and its rest.

def _sound(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("6"), 1)                       # Sound
    me = ws.music_ui.musicedit
    me.pick_sound(0)
    me.select_step(0)
    d.focus_pane([d.tab_of(p) for p, _r, _p in d.panes()].index("music"))
    ws.mark_dirty()
    drv.frame(DT)
    drv.frame(DT)
    return ws, drv, d, me, ws.music_ui.sound


def _in_sound(d, rect):
    """A rect of the Music pane's page (its body's coordinates) on the canvas."""
    pane = next((p, r) for p, r, _p in d.panes() if "music" in p)
    bx, by, _bw, _bh = d._body(pane[1], d._unit(), pane[0])
    return (bx + rect[0], by + rect[1], rect[2], rect[3])


def _press_sound(drv, d, snd, id):
    bx, by, bw, bh = _in_sound(d, snd._host.box(id))
    _click(drv, bx + bw // 2, by + bh // 2)


def _grid_cell(d, snd, col, p):
    gx, gy, _gw, _gh = _in_sound(d, snd.page.rect_of("grid"))
    lw, rh, cw, rows, low = snd.view.grid.at
    return gx + col * cw + cw // 2, gy + (low + rows - 1 - p) * rh + rh // 2


def test_the_music_pane_is_its_page_not_the_music_tab(desk, monkeypatch):
    ws, drv, d, me, snd = _sound(desk)
    drew = []
    monkeypatch.setattr(ws.layer_of("music"), "draw", lambda dt: drew.append(dt))
    ws.mark_dirty()
    drv.frame(DT)
    assert drew == []
    assert ws.editor_app.tab == "music"
    assert all(snd.page.rect_of(k) is not None for k in ("head_row", "step_row", "grid", "under_row"))
    assert d._headless(("music",))


def test_a_press_on_the_grid_picks_the_step_and_sets_its_note(desk):
    ws, drv, d, me, snd = _sound(desk)
    lw, rh, cw, rows, low = snd.view.grid.at
    p = low + 3 if me.bank.sfx[0].steps[1][0] != low + 3 else low + 4
    _click(drv, *_grid_cell(d, snd, 1, p))
    assert me.step == 1 and me.cur_step()[0] == p
    me.undo()
    assert me.cur_step()[0] != p


def test_a_wave_cell_sets_the_steps_wave(desk):
    ws, drv, d, me, snd = _sound(desk)
    w = me.cur_step()[1]
    pick = (w + 1) % 8
    x, y, cw, ch, _v, _a = next(h for h in snd.view.hits["step"] if h[4] == "wave" and h[5] == pick)
    bx, by, _bw, _bh = _in_sound(d, snd.page.rect_of("step_row"))
    _click(drv, bx + x + cw // 2, by + y + ch // 2)
    assert me.cur_step()[1] == pick


def test_the_music_panes_keys_move_the_cursor_and_enter_puts_the_note(desk):
    ws, drv, d, me, snd = _sound(desk)
    drv.press("right")
    drv.frame(DT)
    assert me.step == 1
    p = me.cur_step()[0]
    drv.press("up")
    drv.frame(DT)
    assert me.cur_step()[0] == p, "the arrows move the cursor, not the note"
    _tap(drv, 13)
    assert me.cur_step()[0] == p + 1
    w = me.cur_step()[1]
    _tap(drv, ord("."))
    assert me.cur_step()[1] != w
    assert not ws.editor_app._tab_is_clean("music")


def test_a_held_arrow_in_the_music_pane_steps_at_the_repeat_rate(desk):
    """A held arrow moves the cursor once on the press and then at the
    repeat rate, as a held arrow does on every surface; the desk's own
    verbs never see its repeats (their focus stays where it was)."""
    from runtime import moy_input as mi
    ws, drv, d, me, snd = _sound(desk)
    p = snd.view.grid.pitch(me)
    focus = _desk_focus(d)
    drv.key_down(mi.KEY_DOWN)
    for _ in range(30):                          # a second held
        drv.frame(DT)
    drv.key_up(mi.KEY_DOWN)
    drv.frame(DT)
    assert snd.view.grid.pitch(me) < p - 2
    assert _desk_focus(d) == focus


def _desk_focus(d):
    from runtime import ui_draw
    return ui_draw._C.api_focus(d._host.ctx)


def test_a_sound_is_renamed_and_its_name_saved_with_the_bank(desk):
    from runtime.music_editor_ui import sound_name
    ws, drv, d, me, snd = _sound(desk)
    me.bank.sfx[0].name = None
    _tap(drv, 0x101 + 1)                         # F2
    assert snd.s.asking == "name" and snd.s.f_name == ""
    drv.frame(DT)
    for ch in "boom":
        _tap(drv, ord(ch))
    _tap(drv, 13)
    assert me.bank.sfx[0].name == "boom"
    assert me.bank.to_dict()["sfx"][0]["name"] == "boom"
    assert snd.s.asking == "none"
    assert sound_name(me.bank, 0) == "1 boom"
    me.undo()
    assert me.bank.sfx[0].name is None
    me.redo()
    ws.saves.save_sounds()
    import json
    with open(ws.cart["path"] + "/sounds.json") as f:
        assert json.load(f)["sfx"][0]["name"] == "boom"


def test_the_sounds_list_adds_a_sound(desk):
    ws, drv, d, me, snd = _sound(desk)
    n = len(me.bank.sfx)
    bx, by, bw, bh = d.part("sounds").rect_of("new_snd")
    _click(drv, bx + bw // 2, by + bh // 2)
    assert len(me.bank.sfx) == n + 1 and me.sfx_idx == n and not me.in_song()


def test_the_sounds_list_records_a_sound_the_cart_plays_and_keeps(desk):
    """#70: Record in the Sounds list takes the microphone (the host's
    stand-in), a take becomes a clip of the bank (SPEC.md 8.4) that sfx(n)
    plays, the list draws it as a waveform, and the save writes its file."""
    import os
    from runtime.host import mic_sim
    mic_sim.install(44100)
    try:
        ws, drv, d, me, snd = _sound(desk)
        ws.mark_dirty()
        drv.frame(DT)
        drv.frame(DT)
        bx, by, bw, bh = d.part("sounds").rect_of("rec_snd")
        _click(drv, bx + bw // 2, by + bh // 2)
        assert snd.asking() and snd.recorder is not None
        _press_sound(drv, d, snd, "rec_go")
        assert snd.recorder.on, snd.rec_error
        for _ in range(8):
            mic_sim.tone(440, 1470, 12000)
            drv.frame(DT)
        assert snd.recorder.levels and snd.s.rec_at > 0
        _press_sound(drv, d, snd, "rec_go")         # stop
        assert not snd.recorder.on and snd.rec_take
        n = len(me.bank.sfx)
        _press_sound(drv, d, snd, "rec_keep")
    finally:
        mic_sim.remove()
    assert len(me.bank.sfx) == n + 1 and me.sfx_idx == n
    clip = me.bank.sfx[n]
    assert clip.clip == "clip_00.pcm" and 0 < len(clip.pcm) <= 2 * 22050
    assert not snd.asking() and snd.recorder is None
    au = ws.run.audio
    au.sfx(n)
    assert au.is_active()
    drv.frame(DT)
    ws.saves.save_sounds()
    path = ws.cart["path"]
    with open(os.path.join(path, "clip_00.pcm"), "rb") as f:
        assert f.read() == clip.pcm
    import json
    with open(os.path.join(path, "sounds.json")) as f:
        assert json.load(f)["sfx"][n]["clip"] == "clip_00.pcm"


def test_a_clip_shows_its_tools_and_records_again_in_its_place(desk):
    """#70: with a clip picked the Music pane shows its waveform and its
    tools (Hear, Record again, Rename, Loop) where the step's row and the
    grid were; Record again keeps the sound's index, and adding it and
    recording over it are each one undo step."""
    from runtime.host import mic_sim
    mic_sim.install(44100)
    try:
        ws, drv, d, me, snd = _sound(desk)
        n = len(me.bank.sfx)
        assert me.add_clip(b"\x10\x00" * 2000, "Recording")
        ws.mark_dirty()
        drv.frame(DT)
        drv.frame(DT)
        pg = snd.page
        assert pg.rect_of("step_row") is None and pg.rect_of("grid") is None
        for k in ("hear", "again", "rename", "loop"):
            assert pg.rect_of(k) is not None, k
        _press_sound(drv, d, snd, "loop")
        assert me.cur_sfx().loop
        _press_sound(drv, d, snd, "again")
        assert snd.asking() and snd.again
        _press_sound(drv, d, snd, "rec_go")
        for _ in range(6):
            mic_sim.tone(440, 1470, 12000)
            drv.frame(DT)
        _press_sound(drv, d, snd, "rec_keep")
    finally:
        mic_sim.remove()
    s = me.bank.sfx[n]
    assert len(me.bank.sfx) == n + 1 and me.sfx_idx == n and not snd.asking()
    assert s.clip == "clip_01.pcm" and s.pcm != b"\x10\x00" * 2000 and s.loop
    assert me.undo()                                # the take recorded over
    assert s.clip == "clip_00.pcm" and s.pcm == b"\x10\x00" * 2000
    assert me.undo() and me.undo()                  # the loop, then the recording added
    assert len(me.bank.sfx) == n


def test_a_settled_music_pane_paints_nothing_with_its_name_popover_open(desk):
    ws, drv, d, me, snd = _sound(desk)
    snd.act("rename")
    ws.pointer.visible = False
    settle_badges(ws)
    ws.toast_until = 0
    for _ in range(4):
        drv.frame(DT)
    drawn = ws.frame_state.frames_drawn
    for _ in range(8):
        drv.frame(DT)
    assert ws.frame_state.frames_drawn == drawn


# -- the Blocks workspace's palette and made code --------------------------------------

@pytest.fixture
def blocks_desk(tmp_path):
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    cart = next(c for c in ws.carts.all if c.get("title") == "Coin Quest")
    ws.open_in_editor(cart)
    drv = host_app.ConsoleDriver(ws)
    for _ in range(3):
        drv.frame(DT)
    _tap(drv, ord("2"), 1)                       # Blocks
    return ws, drv


def test_every_python_cart_has_the_blocks_workspace_the_handheld_ladder_offers(tmp_path):
    """The desk's row offers Blocks wherever the handheld's ladder offers
    its Blocks tab (`EditorApp._offers`): a new Python game, which has no
    blocks yet, reaches them by its chip or Ctrl+2 and can start them
    there; a hand-written cart's open locked, as on the handheld; a Lua
    game has none."""
    from runtime import editor_ui
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    drv = host_app.ConsoleDriver(ws)
    app = ws.editor_app
    for kind, has in (("python", True), ("lua", False)):
        ws.open_in_editor(ws.carts.new(kind))
        for _ in range(3):
            drv.frame(DT)
        d = ws.editor_desk
        assert app._offers("blocks") is has, kind
        assert ("blocks" in d.keys()) is has, (kind, d.keys())
        assert editor_ui.s.has_space_blocks is has, kind
    ws.open_in_editor(ws.carts.new("python"))
    for _ in range(3):
        drv.frame(DT)
    d = ws.editor_desk
    assert d.keys() == ["settings", "blocks", "code", "art", "world", "sound"]
    assert d.key == "settings"
    _tap(drv, ord("2"), 1)
    assert d.key == "blocks" and d.focused()[0] == ("palette",)
    assert [p for p, _r, _p in d.panes()][:2] == [("palette",), ("blocks",)]
    assert ws.block_ui.blocks_ed is not None and not ws.block_ui.blk_protect
    _tap(drv, ord("1"), 1)
    app.open_zone_tab("ws:blocks")                 # the row's Blocks chip
    assert d.key == "blocks"
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Star Catcher"))
    for _ in range(3):
        drv.frame(DT)
    _tap(drv, ord("2"), 1)
    assert ws.editor_desk.key == "blocks" and ws.block_ui.blk_protect


def test_see_code_opens_the_code_workspace_on_the_code(blocks_desk):
    """The Blocks pane's See code, the door to the Code tab, lands in the
    Code workspace with the keys in its Code pane."""
    ws, drv = blocks_desk
    d = ws.editor_desk
    from runtime import block_editor_ui as B
    ws.block_ui._blk_do_action(B._ACT_CODE)
    for _ in range(3):
        drv.frame(DT)
    assert d.key == "code" and ws.editor_app.tab == "code"
    assert d.focused()[0] == ("code",)


def test_the_blocks_workspace_shows_the_palette_and_the_made_code(blocks_desk):
    ws, drv = blocks_desk
    d = ws.editor_desk
    assert [p for p, _r, _p in d.panes()][0] == ("palette",)
    from runtime import blocks as B, editor_parts as Parts
    be = ws.block_ui.blocks_ed
    assert Parts.made_lines(be) == B.compile_blocks(be.program).rstrip("\n").split("\n")
    assert d.part("palette").rect_of("items_view") is not None


def test_the_made_code_is_a_text_view_the_wheel_scrolls(blocks_desk):
    """The made code is its page's `ui.text_view`: its rows answer a hit
    test, and the wheel over it scrolls it by pixels."""
    from runtime import ui_draw, editor_parts as Parts
    ws, drv = blocks_desk
    d = ws.editor_desk
    lines = len(Parts.made_lines(ws.block_ui.blocks_ed))
    pane, r = next((p, r) for p, r, _p in d.panes() if p == ("made",))
    x, y, w, h = d._body(r, d._unit(), pane)
    px, py = x + 60, y + 6
    host = d.part("made")._host
    first = ui_draw.text_at(host, "made", px, py)
    assert first is not None and first[0] == 0
    ox, oy = d._origin()
    drv.hover(ox + px, oy + py)
    drv.wheel(0, 3)
    for _ in range(20):
        drv.frame(DT)
    got = ui_draw.text_at(host, "made", px, py)
    assert lines > h // ws.code_layout.lh, "the made code fits its pane: nothing to scroll"
    assert got[0] > 0, "the wheel did not scroll the made code"


def test_a_palette_pick_puts_its_block_at_the_cursor_and_the_made_code_follows(blocks_desk):
    ws, drv = blocks_desk
    d = ws.editor_desk
    from runtime import editor_parts as Parts
    be = ws.block_ui.blocks_ed
    before = list(Parts.made_lines(be))
    d.part_state["block cat"] = "looks"
    ws.mark_dirty()
    drv.frame(DT)
    ws.history.idle_tick = lambda app=None: None     # no save, however long a frame takes
    items = Parts.palette_items(be, "looks")
    bx, by, bw, bh = d.part("palette").rect_of("items_view")
    _click(drv, bx + 20, by + 14)                # the category's first block
    assert items[0][0] in repr(be.program)
    assert Parts.made_lines(be) != before
    assert not ws.editor_app._tab_is_clean("blocks")


def test_the_palettes_categories_pick_their_blocks(blocks_desk):
    ws, drv = blocks_desk
    d = ws.editor_desk
    part = d.part("palette")
    bx, by, bw, bh = part.rect_of("cats")
    x0, y0, cw, rh = part._cats_at
    _click(drv, bx + x0 + cw // 2, by + y0 + rh + rh // 2)     # the second row's first: Sprite
    assert d.part_state["block cat"] == "actors"
    _click(drv, bx + bw - x0 - cw // 2, by + y0 + rh // 2)     # the first row's second: Control
    assert d.part_state["block cat"] == "control"
    from runtime import editor_parts as Parts
    assert [t for t, _w in Parts.palette_items(None, "events")] == ["broadcast"]   # no hat


def test_largest_text_folds_the_palettes_categories_into_a_cycle(tmp_path):
    """Where a category's name would not fit its half of the two columns
    (Larger text on a 3072x1800 desk, whose room at the scale is the desk's
    1024x600), the categories are one cycle of their words, which a tap on
    its chevron steps, and no name is cut."""
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(3072, 1800),
                                    panel_diagonal_in=7.0, font_scale=3, windowed=True)
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Coin Quest"))
    drv = host_app.ConsoleDriver(ws)
    for _ in range(3):
        drv.frame(DT)
    _tap(drv, ord("2"), 1)
    d = ws.editor_desk
    part = d.part("palette")
    for _ in range(3):
        drv.frame(DT)
    assert part.rect_of("cats") is None and part.rect_of("cat_at") is not None
    was = d.part_state.get("block cat", "actors")
    bx, by, bw, bh = part.rect_of("cat_at")
    _click(drv, bx + bw - 6, by + bh // 2)       # its right chevron: the next category
    assert d.part_state["block cat"] != was


def _editor_in(tmp_path, fs, cart):
    """The desk Editor at font scale `fs`, on a glass that holds the desk at
    `fs` (`layout_base.desk_room`)."""
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024 * fs, 600 * fs),
                                    panel_diagonal_in=7.0, font_scale=fs, windowed=True)
    ws.home.open_desk()
    ws.open_in_editor(cart(ws))
    return ws


def test_the_palette_by_keys_alone(blocks_desk):
    """The arrows across the palette's two columns open the next category;
    down past them reaches its blocks, whose A puts one at the cursor."""
    ws, drv = blocks_desk
    d = ws.editor_desk
    be = ws.block_ui.blocks_ed
    d.focus_pane([d.tab_of(p) for p, _r, _p in d.panes()].index("palette"))
    d.part_state["block cat"] = "events"
    ws.mark_dirty()
    drv.frame(DT)
    _arrow(drv, "right")
    assert d.part_state["block cat"] == "control"
    _arrow(drv, "down")
    assert d.part_state["block cat"] == "looks"
    _arrow(drv, "left")
    assert d.part_state["block cat"] == "actors"
    d.part_state["block cat"] = "sound"          # the grid's last row: down leaves it
    ws.mark_dirty()
    drv.frame(DT)
    from runtime import editor_parts as Parts
    first = Parts.palette_items(be, "sound")[0][0]
    pg = d.part("palette").page
    for _ in range(8):
        if pg._focus_key().endswith("/item"):
            break
        _arrow(drv, "down")
    assert pg._focus_key() == "0/item"
    _arrow(drv, "a")
    assert first in repr(be.program)


def test_the_sounds_and_the_song_by_keys_alone(desk):
    """The Sounds list's arrows pick the sound they move onto, and the keys
    arriving on the list pick nothing; on the Song's lanes A and D move along
    the slots, W and S across the lanes."""
    ws, drv, d, me, snd = _sound(desk)
    was = (me.in_song(), me.sfx_idx)
    d.focus_pane([d.tab_of(p) for p, _r, _p in d.panes()].index("sounds"))
    ws.mark_dirty()
    drv.frame(DT)
    drv.frame(DT)
    assert (me.in_song(), me.sfx_idx) == was
    pg = d.part("sounds").page
    for _ in range(4):
        if pg._focus_key() == "1/snd":
            break
        _arrow(drv, "down")
    assert me.sfx_idx == 1
    me.select_slot(0, 0)
    me.add_row()
    me.select_slot(0, 0)
    d.focus_pane([d.tab_of(p) for p, _r, _p in d.panes()].index("song"))
    ws.mark_dirty()
    drv.frame(DT)
    _tap(drv, ord("d"))
    assert me.slot == 1
    _tap(drv, ord("s"))
    assert me.lane == 1


def test_the_reference_map_by_keys_alone(desk):
    ws, drv, d = _reference(desk, "maps")
    d.focus_pane([d.tab_of(p) for p, _r, _p in d.panes()].index("maps"))
    ws.mark_dirty()
    drv.frame(DT)
    cx, cy = d.part_state["ref cell"]
    _arrow(drv, "right")
    _arrow(drv, "down")
    assert d.part_state["ref cell"] == (cx + 1, cy + 1)


def test_a_blocks_carts_panes_hide_the_cards_body_too(blocks_desk, monkeypatch):
    ws, drv = blocks_desk
    _card_bodies_hidden(ws, drv, ("code", "world"), monkeypatch, "blocks cart")


def test_a_settled_blocks_workspace_paints_nothing(blocks_desk):
    ws, drv = blocks_desk
    ws.pointer.visible = False
    settle_badges(ws)
    ws.toast_until = 0
    for _ in range(4):
        drv.frame(DT)
    drawn = ws.frame_state.frames_drawn
    for _ in range(8):
        drv.frame(DT)
    assert ws.frame_state.frames_drawn == drawn


def test_a_whole_blocks_frame_makes_nothing_again_and_an_edit_compiles_once(blocks_desk, monkeypatch):
    """A frame that draws the whole Blocks workspace draws what its panes
    keep: the palette's items and their wrapped names and the code the
    blocks make are made again only when the program or what they are
    laid out on moves (`BlockEditor.rev`), and an edit compiles the
    program once."""
    from runtime import editor_parts as Parts, blocks as B
    ws, drv = blocks_desk
    d = ws.editor_desk
    _painted(ws, drv, 4)
    made = {"compile": 0, "items": 0, "wrap": 0}
    for name, mod, key in (("compile_blocks", B, "compile"), ("palette_items", Parts, "items"),
                           ("_lines_of", Parts, "wrap")):
        real = getattr(mod, name)
        monkeypatch.setattr(mod, name, (lambda real, key: lambda *a: (
            made.__setitem__(key, made[key] + 1), real(*a))[1])(real, key))
    drawn = ws.frame_state.frames_drawn
    for _ in range(6):
        d._surround = None                       # the frame draws every pane
        ws.mark_dirty()
        drv.frame(DT)
    assert ws.frame_state.frames_drawn - drawn == 6
    assert made == {"compile": 0, "items": 0, "wrap": 0}, made
    be = ws.block_ui.blocks_ed
    be.cur = next(i for i, r in enumerate(be.rows) if r.kind == "insert")
    be.insert_block("wait")
    ws.mark_dirty()
    drv.frame(DT)
    drv.frame(DT)
    assert made["compile"] == 1 and made["items"] == 0, made


def test_a_blocks_edit_draws_the_outline_and_the_made_code_alone(blocks_desk, monkeypatch):
    """An edit in the Blocks pane is its split frame reaching the made code
    beside it (`_BESIDE`): the frame draws the outline's body and the made
    code's, and the Editor's strip where its undo and redo moved, the
    palette, the Scene and every header as they were, and says it changed
    those; the glass round the outline then holds what a whole draw of the
    Editor makes. A cursor step draws the outline alone."""
    ws, drv = blocks_desk
    d = ws.editor_desk
    be = ws.block_ui.blocks_ed
    names = [d.tab_of(p) for p, _r, _p in d.panes()]
    assert names == ["palette", "blocks", "scene", "made"], names
    d.focus_pane(names.index("blocks"))
    _painted(ws, drv, 4)

    def box(*rs):
        return [min(r[0] for r in rs), min(r[1] for r in rs),
                max(r[0] + r[2] for r in rs), max(r[1] + r[3] for r in rs)]
    rects = dict((d.tab_of(p), d._body(r, d._unit(), p)) for p, r, _p in d.panes())
    out, made = rects["blocks"], rects["made"]
    strip = list(ws.bar_layer.bar_rects("menu"))
    drew = []
    part, tab = d._part_body, d._tab_pane
    monkeypatch.setattr(d, "_part_body", lambda c, *a: (drew.append(c), part(c, *a)))
    monkeypatch.setattr(d, "_tab_pane", lambda t, *a, **k: (drew.append(t), tab(t, *a, **k)))

    def insert():
        be.cur = next(i for i, r in enumerate(be.rows) if r.kind == "insert")
        be.insert_block("wait")
    step = lambda: ws.block_ui._blk_move_cursor(1)
    for act, want, shows in ((insert, box(out, made, *strip), ["blocks", "made"]),
                             (insert, box(out, made), ["blocks", "made"]),
                             (ws.history.undo, box(out, made, *strip), ["blocks", "made"]),
                             (step, box(out), ["blocks"])):
        rev = be.rev
        act()
        assert (be.rev != rev) is (act is not step)
        del drew[:]
        ws.mark_dirty()
        drv.frame(DT)
        assert (d.changed(), drew) == (want, shows)
        shown = bytes(ws.glass_canvas._buf)
        d._surround = None                          # the next frame draws whole
        ws.mark_dirty()
        drv.frame(DT)
        assert d.changed() == [0, 0, ws.sys_canvas.w, ws.sys_canvas.h]
        # the glass round the outline as that whole draw makes it (the
        # outline's rows are its own page's frames, as they were)
        now = bytearray(ws.glass_canvas._buf)
        w = ws.glass_canvas.w * 2
        for y in range(out[1], out[1] + out[3]):
            a, b = y * w + out[0] * 2, y * w + (out[0] + out[2]) * 2
            now[a:b] = shown[a:b]
        assert bytes(now) == shown


def test_a_nudged_number_shows_in_the_outline_and_the_made_code(blocks_desk):
    """The left key's nudge of a number (and every slot edit) changes the
    program without a new row or a sealed undo step: the outline's row and
    the code the blocks make follow it on the next frame (`BlockEditor.rev`)."""
    from runtime import editor_parts as Parts, blocks as B
    ws, drv = blocks_desk
    bu = ws.block_ui
    be = bu.blocks_ed
    d = ws.editor_desk
    d.focus_pane(next(i for i, p in enumerate(d.panes()) if p[0] == ("blocks",)))
    for i, r in enumerate(be.rows):
        if r.kind == "insert":
            continue
        hit = [k for k, sl in enumerate(be.slots(r.block))
               if sl["type"] in (B.SLOT_NUMBER, B.SLOT_EXPR)
               and isinstance((r.block.get("p") or {}).get(sl["name"]), int)]
        if hit:
            be.cur, bu.blk_slot = i, hit[0]
            break
    _painted(ws, drv, 3)
    k = bu._rows[be.cur]["k"]
    was = bu.s.lines.get(k).sig
    code = list(Parts.made_lines(be))
    blk = be.rows[be.cur].block
    name = be.slots(blk)[bu.blk_slot]["name"]
    be.set_slot(name, blk["p"][name] - 1, blk)
    ws.mark_dirty()
    drv.frame(DT)
    now = bu.s.lines.get(k).sig
    assert now != was and now.endswith(bu._blk_row_text(be.rows[be.cur].block)), (was, now)
    assert Parts.made_lines(be) != code


def test_an_actor_picked_in_the_scene_pane_opens_its_scripts(blocks_desk):
    """A blocks cart's Scene pane: a tap on an actor points the Blocks pane
    at its scripts (EDITOR_LAYOUT.md's Scene · Game), and the scene edited
    beside the blocks is saved with them."""
    ws, drv = blocks_desk
    d = ws.editor_desk
    se = ws.scene_ui.sceneedit
    be = ws.block_ui.blocks_ed
    assert be.target is None                         # the Stage
    pane, r, _p = next(p for p in d.panes() if "scene" in p[0])
    body = d._body(r, d._unit(), pane)
    x0, y0, scale, _vw, _vh = d._in_pane("scene", body, ws.scene_ui._sv_metrics)
    actor = next(a for a in se.rows if a.get("tag"))
    ox, oy = d._origin()
    _click(drv, ox + body[0] + x0 + (actor["x"] - se.cam_x + 2) * scale,
           oy + body[1] + y0 + (actor["y"] - se.cam_y + 2) * scale)
    assert be.target == actor["tag"]
    se.dirty = True
    d.focus_pane(next(i for i, p in enumerate(d.panes()) if p[0] == ("blocks",)))
    assert ws.editor_app.tab == "blocks"
    ws.editor_app.save_current()
    assert not se.dirty


# -- the Reference's Sounds, Map and Log ---------------------------------------------

def _reference(desk, tab):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)                       # Code
    pane = ("sprites", "sounds", "maps", "log")
    d._tabs[pane] = pane.index(tab)
    ws.editor.row, ws.editor.col = 0, 0
    d._host.owed = True                          # whole: the tab turned under the page
    ws.mark_dirty()
    drv.frame(DT)
    return ws, drv, d


def _press(drv, d, id, part=None):
    bx, by, bw, bh = d._host.box(id) if part is None else d.part(part).rect_of(id)
    _click(drv, bx + bw // 2, by + bh // 2)


def _hpress(drv, d, n, key):
    """A click on pane `n`'s header node `key` (editor_head.py's page; a
    model row's "ROWKEY/KEY", a menu row's its words)."""
    h = d.head(n)
    bx, by, bw, bh = h.rect_of(key) or h.box(key)
    _click(drv, bx + bw // 2, by + bh // 2)


def test_a_reference_sound_pick_inserts_its_sfx_call(desk):
    ws, drv, d = _reference(desk, "sounds")
    part = d.part("sounds")
    bx, by, bw, bh = part.rect_of("snds_view")
    rh = part._row_h()
    _click(drv, bx + 20, by + rh + rh // 2)      # sound 1
    assert d.part_state["ref sound"] == 1
    ws.editor.row, ws.editor.col = 0, 0
    _press(drv, d, "insert", "sounds")
    assert ws.editor.text().startswith("sfx(1)")


def test_a_reference_map_pick_inserts_its_mget_call(desk):
    ws, drv, d = _reference(desk, "maps")
    part = d.part("maps")
    cx, cy, _cw, _ch = part.rect_of("map")
    x0, y0, _cols, _rows, tw = part._map_at
    vx, vy = d.part_state["ref view"]
    _click(drv, cx + x0 + 3 * tw + 1, cy + y0 + 2 * tw + 1)
    assert d.part_state["ref cell"] == (vx + 3, vy + 2)
    ws.editor.row, ws.editor.col = 0, 0
    _press(drv, d, "insert", "maps")
    assert ws.editor.text().startswith("mget(%d, %d)" % (vx + 3, vy + 2))


def test_the_log_names_an_error_and_takes_the_caret_to_its_line(desk):
    """Beside the Code pane, whose frame draws that pane alone: an error is
    outside it, and no toast draws the desk for it."""
    desk[0].toast_until = 0
    ws, drv, d = _reference(desk, "log")
    ws.run.player.cart_error = "NameError: foo"
    ws.run.player.crash_line = 12
    ws.mark_dirty()
    drv.frame(DT)
    bx, by, bw, bh = d.part("log").rect_of("errs_view")
    _click(drv, bx + 20, by + 14)
    assert ws.editor.row == 11
    assert d.tab_of(d.focused()[0]) == "code"


def test_a_settled_reference_paints_nothing_on_any_tab(desk):
    ws, drv = desk
    for tab in ("sounds", "maps", "log"):
        _ws, _drv, d = _reference(desk, tab)
        ws.pointer.visible = False
        settle_badges(ws)
        ws.toast_until = 0
        for _ in range(4):
            drv.frame(DT)
        drawn = ws.frame_state.frames_drawn
        for _ in range(8):
            drv.frame(DT)
        assert ws.frame_state.frames_drawn == drawn, tab


# -- the Code pane's header ------------------------------------------------------------

def test_the_code_panes_header_finds_jumps_and_opens_its_more_menu(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)
    cl = ws.code_layer
    assert d.head(0).rect_of("file") is not None
    _hpress(drv, d, 0, "find")
    assert cl._find_open
    _hpress(drv, d, 0, "find")
    assert not cl._find_open
    _hpress(drv, d, 0, "goto")
    assert cl._jump_open
    cl.run("overlay_close")
    gutter = cl._gutter
    _hpress(drv, d, 0, "code_more")
    assert d.head(0).pop
    drv.frame(DT)
    _hpress(drv, d, 0, "Line numbers")
    assert cl._gutter != gutter
    assert not d.head(0).pop
    _hpress(drv, d, 0, "code_more")
    drv.frame(DT)
    _click(drv, 900, 500)                        # outside the card: dismissed
    assert not d.head(0).pop


def test_the_code_panes_file_tabs_switch_the_script(desk, monkeypatch):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)
    monkeypatch.setattr(ws.text, "code_sources", lambda: ["main.py", "enemies.py"])
    opened = []
    monkeypatch.setattr(ws.text, "open_code_file", lambda name: opened.append(name) or True)
    ws.mark_dirty()
    drv.frame(DT)
    bx, by, bw, bh = d.head(0).rect_of("file")
    _click(drv, bx + 110, by + bh // 2)          # the second tab
    assert opened == ["enemies.py"]


def test_a_settled_code_pane_paints_nothing_with_its_more_menu_open(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)
    _hpress(drv, d, 0, "code_more")
    ws.pointer.visible = False
    settle_badges(ws)
    ws.toast_until = 0
    for _ in range(4):
        drv.frame(DT)
    drawn = ws.frame_state.frames_drawn
    for _ in range(8):
        drv.frame(DT)
    assert ws.frame_state.frames_drawn == drawn


def _code_ready(ws, drv):
    _tap(drv, ord("3"), 1)                      # Code: the Code pane focused
    ws.pointer.visible = False
    settle_badges(ws)
    ws.toast_until = 0
    for _ in range(4):
        drv.frame(DT)
    d = ws.editor_desk
    b = d._own_pane()[4]
    return d, (b[0], b[1], b[0] + b[2], b[1] + b[3])


def test_a_drag_in_the_code_pane_draws_the_pane_alone(desk):
    """A press and its drag inside the focused Code pane reach its text
    alone: every frame of the drag draws that pane and names it as what
    changed, as a key's does."""
    ws, drv = desk
    d, pane = _code_ready(ws, drv)
    x, y = (pane[0] + pane[2]) // 2, (pane[1] + pane[3]) // 2
    drv.touch(x, y)
    drv.frame(DT)
    got = []
    for i in range(1, 8):
        drv.touch_drag(x, y - 12 * i)
        drv.frame(DT)
        got.append(d.changed())
    drv.touch_up()
    drv.frame(DT)
    assert got == [list(pane)] * len(got)


def test_a_drag_in_the_code_pane_hands_its_keys_nothing_and_still_coasts(desk):
    """A finger's drag in the focused Code pane is no key: after its first
    frame the Editor's keys are handed nothing (`KEYS_IDLE`), its frames
    still scroll the code, and its release coasts on to rest with no input;
    the next key reaches the pane again."""
    ws, drv = desk
    d, pane = _code_ready(ws, drv)
    ws.editor.set_text("\n".join("v%d = %d" % (n, n) for n in range(300)))
    ws.mark_dirty()
    drv.frame(DT)
    handed = []
    real = ws.code_layer.handle_input

    def counted(i):
        handed.append(ws.frame_state.frames_drawn)
        return real(i)
    ws.code_layer.handle_input = counted
    x, y = (pane[0] + pane[2]) // 2, (pane[1] + pane[3]) * 3 // 4
    drv.touch(x, y)
    drv.frame(DT)
    del handed[:]
    for n in range(1, 9):
        drv.touch_drag(x, y - 24 * n)
        drv.frame(DT)
    assert len(handed) <= 1 and ws.editor.top > 0
    top = ws.editor.top
    drv.touch_up()
    for _ in range(40):
        drv.frame(DT)
    assert ws.editor.top > top                  # its release coasted on
    assert d.KEYS_IDLE
    del handed[:]
    _tap(drv, ord("a"))
    assert handed and ws.editor.lines[ws.editor.row].count("a")


def test_a_grown_code_pane_draws_its_key_frames_alone(desk):
    """A pane grown over the workspace is a split of one (the workspace
    page's `draw_splits`), which names it as the pane the keys reach: a key
    frame of the grown Code pane draws that pane alone."""
    ws, drv = desk
    d, _pane = _code_ready(ws, drv)
    d.grow(d.focused()[0])
    for _ in range(4):
        ws.mark_dirty()
        drv.frame(DT)
    assert d.alone() is not None
    b = d._own_pane()[4]
    _tap(drv, ord("a"))
    for code in (ord("b"), ord("c")):
        drv.key_down(code)
        drv.frame(DT)
        assert d.changed() == [b[0], b[1], b[0] + b[2], b[1] + b[3]]
        drv.key_up(code)
        drv.frame(DT)


def test_a_key_in_the_code_pane_draws_straight_to_the_glass(desk):
    """A key frame of the Code pane draws into the glass, not the window's
    buffer and a stamp, and the glass then holds what a whole draw of the
    Editor makes: its full-screen row painted once, not over itself."""
    ws, drv = desk
    d, pane = _code_ready(ws, drv)
    win = ws.wm.windows["menu"]
    _tap(drv, ord("a"))                         # the first edit marks the bar's file
    for code in (ord("b"), 0x0A, ord("c"), ord("d")):
        drv.key_down(code)
        drv.frame(DT)
        assert d.changed() == list(pane)
        assert win._buf_stale                   # the buffer lags: no stamp ran
        drv.key_up(code)
        drv.frame(DT)
    shown = bytes(ws.glass_canvas._buf)
    d._surround = None                          # the next frame draws whole
    ws.mark_dirty()
    drv.frame(DT)
    assert d.changed() == [0, 0, ws.sys_canvas.w, ws.sys_canvas.h]
    assert bytes(ws.glass_canvas._buf) == shown


def test_the_wheel_across_pans_the_code_panes_columns_in_its_text_view(desk):
    """The wheel across, and Shift's wheel, pan the Code pane's columns
    through its text view (MOY_UI_TXO_PAN): three a notch, no further than
    the longest line's end, the caret where it was; each such frame draws
    the glass a whole draw of the Editor draws."""
    from runtime import moy_input as mi
    ws, drv = desk
    d, _pane = _code_ready(ws, drv)
    ed = ws.editor
    ed.set_text("\n".join(("w%d = " % i) + "x" * (150 + i) for i in range(60)))
    ed.row = ed.col = 0
    ws.mark_dirty()
    drv.frame(DT)
    panned = []
    ed.scroll = lambda *a: panned.append(a)     # the editor's own pan is no part of it
    want = 0
    for wx, wy, mods in ((1, 0, 0), (0, 1, mi.SHIFT), (2, 0, 0), (-1, 0, 0), (60, 0, 0), (1, 0, 0)):
        drv.wheel(wx, wy, mods)
        drv.frame(DT)
        drv.set_mods(0)
        if wx == 60:
            assert 12 < ed.left < 180           # the longest line's end, short of 60 notches
            end = want = ed.left
        else:
            want = max(0, want + 3 * (wx + wy)) if wx != 1 or want < 12 else end
            assert ed.left == want
        assert (ed.row, ed.col) == (0, 0)
        shown = bytes(ws.glass_canvas._buf)
        d._surround = None                      # the next frame draws whole
        ws.mark_dirty()
        drv.frame(DT)
        assert bytes(ws.glass_canvas._buf) == shown, (wx, wy, mods)
    assert want > 3 and panned == []


def test_the_focused_panes_geometry_is_found_once_and_follows_what_moves_it(desk):
    """The focused pane's own-frames geometry (`_own_pane`), which the desk
    and the WM ask several times a frame, is placed and found once while
    nothing it reads moves: a key frame of the Code pane places nothing and
    finds it no more. Focus, the pane's tab and a relayout each move it
    without a frame between."""
    ws, drv = desk
    d, pane = _code_ready(ws, drv)
    _tap(drv, ord("a"))
    places = [0]
    place = d._place

    def counted_place(*a):
        places[0] += 1
        return place(*a)
    d._place = counted_place
    found = d._own_for
    for code in b"bc":
        drv.key_down(code)
        drv.frame(DT)
        assert d.changed() == list(pane)
        drv.key_up(code)
        drv.frame(DT)
    assert places[0] == 0 and d._own_for is found
    own = d._own_pane()
    assert own[0] == "code" and own[4] == (pane[0], pane[1], pane[2] - pane[0], pane[3] - pane[1])
    from runtime import editor_desk as ED
    was = d._focus[d.key]
    side = next(n for n, (p, _r, _x) in enumerate(d.panes()) if len(p) > 1)
    d.focus_pane(side)
    tabs = d.panes()[side][0]
    for t in range(len(tabs)):
        d._tabs[tabs] = t                       # the pane on each of its tabs
        got = d._own_geom()
        assert (got[0] if got else None) == (tabs[t] if tabs[t] in ED._OWN_FRAMES else None)
    d._tabs[tabs] = 0
    d.focus_pane(was)
    assert d._own_pane() == own
    win = ws.wm.windows["menu"]
    ws.wm.resize_window(win, win.buf.w - 40, win.buf.h)    # a relayout: a new layout object
    d._drew_in = win.ctx.layout
    lay = ws.layout
    ws.layout = win.ctx.layout
    try:
        grown = d._own_pane()
    finally:
        ws.layout = lay
    assert grown[3][2] == own[3][2] - 40


def _desk_at(path):
    ws = host_app.build_workstation(str(path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    ws.open_in_editor(install_shape(ws, "sky_run"))
    ws.bar_layer.clock_text = lambda: "10:30"
    drv = host_app.ConsoleDriver(ws)
    for _ in range(3):
        drv.frame(DT)
    return ws, drv


def test_typing_on_a_root_of_two_buffers_draws_the_pane_alone_after_a_whole_frame(tmp_path):
    """On a root that presents two buffers in turn the buffer a frame
    paints lags the frame before: after a whole frame the Code pane's key
    frames come back to the pane alone within a frame or two (a lag beyond
    the pane goes to the window's buffer, not into the next whole draw),
    its text moves out of the last buffer only the rows the frames since
    drew, and every presented frame is the one a single buffer presents."""
    a, da = _desk_at(tmp_path / "a")
    b, db = _desk_at(tmp_path / "b")
    d, pane = _code_ready(a, da)
    _code_ready(b, db)
    for ws in (a, b):
        # the completion warms on the wall clock: a list opened before its
        # end names fewer words, and the two consoles reach it apart
        while not ws.code_layer.warm_step():
            pass
    for ws, drv in ((a, da), (b, db)):
        _tap(drv, ord("a"))
    root = a.wm.root_canvas
    root.RETAINED_FRAMES = 2
    held = [bytes(root._buf)]
    moved = []
    real = root.shift_last

    def shift_last(x, y, w, h, dx, dy):
        moved.append(h)
        return real(x, y, w, h, dx, dy)
    root.shift_last = shift_last

    def frame():
        n = a.frame_state.frames_drawn
        da.frame(DT)
        db.frame(DT)
        if a.frame_state.frames_drawn != n:
            shot = bytes(root._buf)
            assert shot == bytes(b.wm.root_canvas._buf), "frame %d" % a.frame_state.frames_drawn
            held.append(shot)
            root._comp.last = shot
            root._buf[:] = held[-2]
    for ws in (a, b):
        ws.editor_desk._surround = None         # a whole frame
        ws.mark_dirty()
    frame()
    got = []
    for code in b"keys typed\nand more":
        for drv in (da, db):
            drv.key_down(code)
        frame()
        got.append(d.changed())
        for drv in (da, db):
            drv.key_up(code)
    assert got[2:] == [list(pane)] * (len(got) - 2), got
    assert moved and max(moved[-4:]) <= 2 * a.code_layout.lh, moved


# -- E-02: the playtest's own map and scenes ------------------------------------------

def _play(drv):
    _tap(drv, 13, 1)                             # Ctrl+Enter: Play, or Restart
    for _ in range(4):
        drv.frame(DT)


def _beside_the_game(ws, drv):
    """Code with its playtest docked beside it, the keys on the Code pane."""
    _tap(drv, ord("3"), 1)                       # Code: the Code pane focused
    _play(drv)
    assert ws.editor_app.playing() and ws.wm.input_kind() == "desktop"
    d = ws.editor_desk
    ws.wm.move_focus("menu")
    for n, pane, _r in d._shown_panes():
        if "code" in pane:
            d.focus_pane(n)
    drv.frame(DT)
    assert ws.wm.input_kind() == "menu"
    for n, pane, _r in d._shown_panes():
        if "game" in pane:
            return d.head(n)
    raise AssertionError("no Game pane")


def _starts(ws):
    n = [0]
    start = ws.start

    def counted(*a, **k):
        n[0] += 1
        return start(*a, **k)
    ws.start = counted
    return n


def _typed_and_idle(ws, drv, text):
    from runtime.ticks import _ticks_ms
    for ch in text:
        _tap(drv, ord(ch))
    assert ws.history.edit_ms is not None         # the typing armed the idle commit
    ws.history.edit_ms = _ticks_ms() - ws.history.edit_debounce_ms - 1
    for _ in range(3):
        drv.frame(DT)


def test_auto_reload_runs_the_playtest_again_on_a_commit_and_keeps_the_keys(desk):
    """The Game pane's auto-reload: the idle commit beside the playtest
    runs it again from its start on the code just committed, and the keys
    stay in the Editor; it is kept on the board for every project."""
    ws, drv = desk
    head = _beside_the_game(ws, drv)
    d = ws.editor_desk
    assert not d.reloads
    d.head_act(head, "reload")
    drv.frame(DT)
    assert d.reloads and ws.system.get("editor_reload") is True
    assert head._page() is not None
    starts = _starts(ws)
    ws.editor.goto_row(0, 0)
    _typed_and_idle(ws, drv, "# hi\r")
    assert not ws.editor.dirty                    # committed beside the game
    assert "# hi" in ws.cart["src"]
    assert starts[0] == 1                         # ...and the playtest ran again
    assert ws.editor_app.playing() and ws.wm.windows["desktop"].docked is not None
    assert ws.wm.input_kind() == "menu"
    was = ws.editor.text().count("x")
    _tap(drv, ord("x"))
    assert ws.editor.text().count("x") == was + 1  # the keys still type there
    d.head_act(head, "reload")
    assert not d.reloads and ws.system.get("editor_reload") is False


def test_a_commit_beside_the_playtest_with_auto_reload_off_leaves_it_running(desk):
    """With auto-reload off the idle commit still lands while the Editor
    holds the keys beside the playtest, and the game runs on."""
    ws, drv = desk
    _beside_the_game(ws, drv)
    assert not ws.editor_desk.reloads
    starts = _starts(ws)
    ws.editor.goto_row(0, 0)
    _typed_and_idle(ws, drv, "# hi\r")
    assert not ws.editor.dirty and "# hi" in ws.cart["src"]
    assert starts[0] == 0
    assert ws.editor_app.playing() and ws.wm.input_kind() == "menu"


def test_a_commit_waits_while_the_playtest_holds_the_keys(desk):
    """The idle commit is the Editor's while it holds the keys: a game
    beside it that has them leaves the edit waiting."""
    ws, drv = desk
    _beside_the_game(ws, drv)
    ws.editor.goto_row(0, 0)
    for ch in "# hi\r":
        _tap(drv, ord(ch))
    assert ws.editor.dirty
    from runtime.ticks import _ticks_ms
    ws.wm.move_focus("desktop")
    ws.history.edit_ms = _ticks_ms() - ws.history.edit_debounce_ms - 1
    drv.frame(DT)
    assert ws.editor.dirty
    ws.wm.move_focus("menu")                            # ...and is written once they come back
    ws.history.edit_ms -= ws.history.edit_debounce_ms + 1
    drv.frame(DT)
    assert not ws.editor.dirty and ws.cart["src"].startswith("# hi\n")


def test_a_restart_one_game_owes_is_not_the_next_ones(desk):
    """Restart is lit for the game that was changed: another one opened in
    the Editor has nothing to start again for, and Play goes on with it."""
    ws, drv = desk
    _beside_the_game(ws, drv)
    ws.editor.goto_row(0, 0)
    _typed_and_idle(ws, drv, "# hi\r")
    app = ws.editor_app
    assert app.restart_owed and app.start_owed
    ws.open_in_editor(next(c for c in ws.carts.all if c["title"] == "Star Catcher"))
    drv.frame(DT)
    assert not app.restart_owed and app.start_owed == ()
    ws.editor_desk.switch("art")
    drv.frame(DT)
    starts = _starts(ws)
    app.leave()
    assert starts[0] == 0


def test_an_undo_walk_beside_the_playtest_rebuilds_the_code_it_types_in(desk):
    """An undo that walks the journal beside the playtest gives the Code
    pane, which holds the keys, an editor over the restored code, the
    caret where it stood."""
    ws, drv = desk
    _beside_the_game(ws, drv)
    ed = ws.editor
    base = ed.text()
    for tag in ("# v1\n", "# v2\n"):
        ed.set_text(base + tag)
        ed.dirty = True
        assert ws.saves.save_code() is True
    ed.goto_row(3, 0)
    assert ws.history.undo() is True
    assert ws.editor is not None and ws.editor is not ed
    assert ws.editor.text() == base + "# v1\n" and ws.editor.row == 3
    assert ws.editor_app.playing() and ws.wm.input_kind() == "menu"
    was = ws.editor.text().count("x")
    _tap(drv, ord("x"))
    assert ws.editor.text().count("x") == was + 1


def test_a_project_file_opened_beside_the_playtest_returns_to_the_editor(desk):
    """The Editor that opens one of its project's files holds the keys
    beside its playtest, so the text app's run returns to it."""
    ws, drv = desk
    _beside_the_game(ws, drv)
    assert ws.wm.top_kind() == "desktop"
    assert ws.open_project_file(ws.run.project.cart, "main.py")
    assert ws.returns.caller() == "menu"


def test_the_playtest_runs_on_its_own_map_and_scenes(desk):
    ws, drv = desk
    _tap(drv, ord("5"), 1)                       # World: the Scene beside the Run slot
    _play(drv)
    pr = ws.run.project
    assert ws.editor_app.playing()
    assert pr.play_map is not pr.tilemap and pr.play_map.cells == pr.tilemap.cells
    assert pr.play_scenes is not pr.scenes
    ns = ws.run.player.ns
    assert ns["_moy_scenes"] is pr.play_scenes
    was, mine = pr.play_map.mget(0, 0), pr.tilemap.mget(1, 0)
    pr.tilemap.mset(0, 0, was + 1)               # an edit in the Editor's map
    pr.play_map.mset(1, 0, mine + 1)             # the game's own mset
    drv.frame(DT)
    assert pr.play_map.mget(0, 0) == was         # waits for the next Play
    assert pr.tilemap.mget(1, 0) == mine         # never reaches the Editor


def test_a_scene_edit_during_the_playtest_waits_for_restart_and_wears_the_dot(desk):
    ws, drv = desk
    d = ws.editor_desk
    app = ws.editor_app
    _tap(drv, ord("5"), 1)
    _play(drv)
    pr = ws.run.project
    name = ws.scene_ui.scene_name
    se = ws.scene_ui.sceneedit
    se.sel = 0
    before = pr.play_scenes.raw(name)
    d._head_tool("scene:flip")                   # a scene edit while it runs
    assert pr.scenes.raw(name) != before and pr.play_scenes.raw(name) == before
    assert app.restart_owed and "scene" in app.start_owed
    _play(drv)                                   # Restart
    assert not app.restart_owed and app.start_owed == ()
    assert pr.play_scenes.raw(name) == pr.scenes.raw(name)


def test_play_takes_an_edited_map_in_place_and_keeps_an_unedited_runs_msets(desk):
    ws, _drv = desk
    pr = ws.run.project
    pr.play_world(True)
    pm = pr.play_map
    pm.mset(2, 0, 9)                             # the run's own change
    assert not pr.play_world() and pm.mget(2, 0) == 9 and pr.play_map is pm
    pr.tilemap.mset(3, 0, 4)                     # an Editor edit
    assert not pr.play_world() and pr.play_map is pm
    assert pm.cells == pr.tilemap.cells
    pr.tilemap.resize(pr.tilemap.w + 1, pr.tilemap.h)
    assert pr.play_world()                       # a new size: the run restarts


# -- the Run slot's pause ---------------------------------------------------------------

def test_the_run_slots_pause_holds_the_run_and_shows_its_still(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)                       # Code: the Run slot
    _play(drv)
    win = ws.wm.windows["desktop"]
    _hpress(drv, d, 1, "pause")
    drv.frame(DT)
    assert d.paused and ws.run.player.pace.paused and win.minimized
    assert d._still is not None                  # the still, dimmed under Play
    ws.pointer.visible = False
    settle_badges(ws)
    ws.toast_until = 0
    for _ in range(3):
        drv.frame(DT)
    drawn = ws.frame_state.frames_drawn
    for _ in range(8):
        drv.frame(DT)
    assert ws.frame_state.frames_drawn == drawn, "a paused Run slot painted"
    gx, gy, gw, gh = d._still
    _click(drv, gx + gw // 2, gy + gh // 2)      # the still's Play goes on
    drv.frame(DT)
    assert not d.paused and not ws.run.player.pace.paused and not win.minimized
    assert win.docked and ws.wm.z_order[-1] == "desktop"


def test_restart_and_stop_end_the_pause(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)
    _play(drv)
    d.pause(True)
    drv.frame(DT)
    _play(drv)                                   # Ctrl+Enter: Restart
    assert not d.paused and not ws.run.player.pace.paused and ws.wm.windows["desktop"].docked
    d.pause(True)
    drv.frame(DT)
    _tap(drv, ord("."), 1)                       # Stop
    drv.frame(DT)
    assert not d.paused and "desktop" not in ws.wm.windows


# -- the Sheet's loupe and the palette's chip -------------------------------------------

def test_a_press_held_on_the_sheet_shows_its_tile_in_a_3x_loupe(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("4"), 1)                       # Art: the Sheet under the Map
    drv.frame(DT)
    x, y, w, h = _sheet_page(d, "sheet")
    tw = w // 16
    drv.touch(x + 3 * tw + 2, y + 2)
    drv.frame(DT)
    assert d._loupe is not None and d._loupe[0] == 3
    ly = d._loupe[2]
    calls = []
    real = d._draw_loupe

    def spy(cv, th, u):
        real_sspr = cv.sspr

        def sspr(sheet, sx, sy, sw, sh, dx, dy, dw, dh, *a, **k):
            calls.append((dy, dw // sw))
            return real_sspr(sheet, sx, sy, sw, sh, dx, dy, dw, dh, *a, **k)
        cv.sspr = sspr
        try:
            real(cv, th, u)
        finally:
            del cv.sspr
    d._draw_loupe = spy
    ws.mark_dirty()
    drv.frame(DT)
    del d._draw_loupe
    assert [y for y, s in calls if s == 6 and y + 48 < ly], "no 3x loupe over the finger"
    drv.touch_up()
    drv.frame(DT)
    drv.frame(DT)
    assert d._loupe is None and ws.paint.n == 3


def test_the_sprite_panes_steppers_and_64_stand_under_the_palette(desk):
    """The Sprite pane's ‹ n ›, its size and the "64" (MOY64) chip share
    one row under the grid and the palette."""
    ws, drv = desk
    _tap(drv, ord("4"), 1)
    ws.mark_dirty()
    drv.frame(DT)
    pl = ws.paint_layer
    nav, col, grid, size = (pl.rect_of(k) for k in ("nav", "color", "grid", "pickers"))
    assert nav[1] >= max(col[1] + col[3], grid[1] + grid[3])
    assert nav[1] <= size[1] and size[1] + size[3] <= nav[1] + nav[3]


# -- a header's tools that do not fit -----------------------------------------------------

def _scene_game(d):
    return next(n for n, (pane, _r, _p) in enumerate(d.panes()) if pane == ("scene", "game"))


def test_a_narrow_headers_tools_fold_into_its_more_menu(blocks_desk):
    ws, drv = blocks_desk
    d = ws.editor_desk
    n = _scene_game(d)
    pane, (x, y, w, h), _p = d.panes()[n]
    assert w == 340
    shown, folded = d._head_fit(pane, "scene", x, w, 1)
    assert folded and len(shown) + len(folded) == 6
    tx = d._tools_x[n]
    tabs_right = x + 4 + sum(ui_draw._C.text_width(word, 1, ui_draw._C.print_font()) + 28 for word in ("Scene", "Game"))
    assert tx >= tabs_right                      # no tool over the tabs
    se = ws.scene_ui.sceneedit
    se.sel = 0
    flip = bool(se.selected().get("flip"))
    _hpress(drv, d, n, "more")
    drv.frame(DT)
    assert "Flip" in [f[1] for f in folded]
    _hpress(drv, d, n, "Flip")
    assert bool(se.rows[0].get("flip")) != flip
    assert not d.head(n).pop
    for _n, (pane, r, _p) in enumerate(d.panes()):    # a wide header folds nothing
        if pane != ("scene", "game"):
            for c in pane:
                assert not d._head_fit(pane, c, r[0], r[2], 1)[1]


def test_a_short_panes_tabs_are_its_current_one_labelled_and_icons(tmp_path, monkeypatch):
    """The Editor in its window (896 wide), playing: the Code workspace's
    right pane holds Game, Sprites, Sounds, Map and Log, too many to label
    beside its pause and grow, so it shows the current tab labelled and the
    others as icons (EDITOR_LAYOUT.md), all left of its tools; an icon opens
    its tab."""
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Star Catcher"))
    drv = host_app.ConsoleDriver(ws)
    for _ in range(3):
        drv.frame(DT)
    ws.wm.toggle_max(ws.wm.windows["menu"])     # full screen (E-04) to its window
    ws.text.set_menu_view("code")
    ws.text.leave_menu()                         # Play: the game docks in the pane
    d = ws.editor_desk
    drawn = []                                   # the panes the window's frame draws
    frame = d._frame
    monkeypatch.setattr(d, "_frame", lambda cv, th, shown, u, dt: (
        drawn.append(list(shown)), frame(cv, th, shown, u, dt)))
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(DT)
    n, pane, (x, _y, w, _h) = next(s for s in drawn[-1] if "game" in s[1])
    assert len(pane) == 5
    assert w < d._tabs_w(pane, -1, 1) + 2 * 32   # labelled, they would run under the tools
    cur = d._tabs.get(pane, 0)
    assert x + 4 + d._tabs_w(pane, cur, 1) <= d._tools_x[n]
    other = next(j for j, k in enumerate(pane) if j != cur)
    bx, by, bw, bh = d.head(n).rect_of("%d/short" % other)
    cx, cy = ws.wm.windows["menu"].content_rect()[:2]   # the window's, on the glass
    _click(drv, cx + bx + bw // 2, cy + by + bh // 2)
    ws.mark_dirty()
    drv.frame(DT)
    assert d._tabs.get(pane, 0) == other
    assert x + 4 + d._tabs_w(pane, other, 1) <= d._tools_x[n]


def test_a_settled_header_more_menu_paints_nothing(blocks_desk):
    ws, drv = blocks_desk
    d = ws.editor_desk
    n = _scene_game(d)
    _hpress(drv, d, n, "more")
    assert d.head(n).pop
    ws.pointer.visible = False
    settle_badges(ws)
    ws.toast_until = 0
    for _ in range(4):
        drv.frame(DT)
    drawn = ws.frame_state.frames_drawn
    for _ in range(8):
        drv.frame(DT)
    assert ws.frame_state.frames_drawn == drawn


# -- the pad's rows -------------------------------------------------------------------------

class _Pad:
    """A pad's frame: `held` buttons down, `pressed` this frame's edges."""
    key_event = 0
    wheel_x = wheel_y = pointer_buttons = mods = 0

    def __init__(self, held, pressed):
        self._held, self._pressed = set(held) | set(pressed), set(pressed)

    def held(self, name):
        return name in self._held

    def steps(self, n):
        return int(bool(self.pressed(n)))

    def pressed(self, name):
        return name in self._pressed

    def clear_edges(self):
        self._pressed = set()


def test_select_and_the_d_pad_move_the_keys_by_direction_and_select_a_grows(desk):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)                       # Code | Run slot over the Reference
    names = [pane for pane, _r, _p in d.panes()]
    at = lambda: names[d._focus.get(d.key, 0)]   # noqa: E731
    d.focus_pane(names.index(("code",)))
    assert d.handle_input(_Pad({"select"}, {"right"}))
    assert at() == ("game",)
    assert d.handle_input(_Pad({"select"}, {"down"}))
    assert "log" in at()
    assert d.handle_input(_Pad({"select"}, {"left"}))
    assert at() == ("code",)
    d.handle_input(_Pad({"select"}, {"left"}))   # nothing that way
    assert at() == ("code",)
    assert d.handle_input(_Pad({"select"}, {"a"}))
    assert d.grown == ("code",)
    d.handle_input(_Pad({"select"}, {"a"}))
    assert d.grown is None


def test_select_start_plays_and_restarts_and_start_alone_is_the_console_key(desk, monkeypatch):
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)
    inp = ws.input
    pad = {"held": {"select"}, "pressed": {"start"}}
    monkeypatch.setattr(inp, "held", lambda n, p=None: n in pad["held"] | pad["pressed"],
                        raising=False)
    monkeypatch.setattr(inp, "pressed", lambda n, p=None: n in pad["pressed"], raising=False)
    drv.frame(DT)
    pad["pressed"] = set()
    for _ in range(4):
        drv.frame(DT)
    assert ws.editor_app.playing()
    calls = []
    monkeypatch.setattr(ws.editor_app, "restart", lambda: calls.append(1))
    ws.wm.move_focus("menu")
    pad["pressed"] = {"start"}
    drv.frame(DT)
    pad["pressed"] = set()
    drv.frame(DT)
    assert calls == [1]
    opened = []
    monkeypatch.setattr(ws, "system_key", lambda: opened.append(1))
    pad["held"], pad["pressed"] = set(), {"start"}
    drv.frame(DT)
    pad["pressed"] = set()
    drv.frame(DT)                       # the console's key acts as it comes up
    assert opened == [1]


def test_quiet_frames_warm_the_other_workspaces_and_a_switch_draws_the_same(tmp_path, monkeypatch):
    """`EditorDesk.warm_step` (the console's quiet frames): every workspace
    not on show gets its page placed and its tab panes laid out ahead,
    one a frame, so its first switch builds none of it -- and draws the same
    panes it draws unwarmed."""
    made = []
    shots = {}
    for warm in (True, False):
        ws = host_app.build_workstation(str(tmp_path / str(warm)), sys_size=(1024, 600),
                                        panel_diagonal_in=7.0, font_scale=1, windowed=True)
        ws.home.open_desk()
        ws.open_in_editor(install_shape(ws, "sky_run"))
        drv = host_app.ConsoleDriver(ws)
        d = ws.editor_desk
        if not warm:
            d.warm_step = lambda: None
        _painted(ws, drv, 12)
        if warm:
            assert sorted(sig[0] for sig in d._warm) == ["art", "blocks", "code", "sound", "world"]
        real = d._place

        def counted(key, area, u, real=real):
            made.append(key)
            return real(key, area, u)
        d._place = counted
        del made[:]
        for key in ("code", "art", "world", "sound"):
            d.switch(key)
            drv.frame(DT)
            buf = ws.wm.windows["menu"].buf
            shots[(warm, key)] = bytes(buf._buf[2 * buf.w * 46:])
        assert made == ([] if warm else ["code", "art", "world", "sound"])
    for key in ("code", "art", "world", "sound"):
        assert shots[(True, key)] == shots[(False, key)], key


def test_quiet_frames_hand_the_other_workspaces_headers_their_state(tmp_path, monkeypatch):
    """Each workspace keeps its own pane headers, and a quiet frame hands a
    warmed workspace's headers the state they will draw with: neither its
    first switch nor a switch back syncs a header page."""
    import editor_heads
    ws = host_app.build_workstation(str(tmp_path), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    ws.open_in_editor(install_shape(ws, "sky_run"))
    drv = host_app.ConsoleDriver(ws)
    d = ws.editor_desk
    _painted(ws, drv, 30)
    assert not d._warm_due
    synced = []
    real = editor_heads.HeadHost.run

    def run(self, name, *args):
        if name == "sync":
            synced.append((d.key, self.n))
        return real(self, name, *args)
    monkeypatch.setattr(editor_heads.HeadHost, "run", run)
    for key in ("code", "art", "world", "sound", "settings", "code"):
        d.switch(key)
        drv.frame(DT)
    assert synced == []


@pytest.mark.parametrize("fs", [2, 3])
def test_a_pane_headers_name_is_never_cut_at_large_text(tmp_path, fs):
    """At Large text no pane header cuts its name: where a name and its
    tools do not fit, the status gives way, then the icon, then the words
    (the pane's icon names it); the name stands left of every tool; and the
    header is as tall as its words, so the body under it covers none."""
    from runtime import ui_draw
    ws = _editor_in(tmp_path, fs, lambda ws: install_shape(ws, "sky_run"))
    drv = host_app.ConsoleDriver(ws)
    d = ws.editor_desk
    forms = set()
    for key in ("settings", "code", "art", "world", "sound"):
        d.switch(key)
        for _ in range(3):
            ws.mark_dirty()
            drv.frame(DT)
        for n, h in d._heads.items():
            v = h.vals
            if v is None or h.pane is None or v[0] != "title":
                continue
            forms.add(v[1])
            head = h.page.rect_of("head")
            assert head[3] >= ui_draw.font("ui")[2] * fs, (key, n, head)
            # the name as the engine measures it (`natural`) in the room the
            # page leaves it between its lead and its first tool
            lead = h.page.rect_of("lead")
            tools = [h.page.rect_of(k) for k in ("grow", "more", "pause", "new_sound", "rename", "sounds")]
            left = min(r[0] for r in tools if r is not None and r[2] > 0)
            words = d._tw(v[3]) if v[1] != "icon" else 0
            need = words + 8 * fs + (22 * fs if v[1] != "words" else 0)
            assert lead[0] + lead[2] + need <= left, (key, n, v[1], v[3], lead, need, left)
    if fs == 2:
        assert forms - {"named"}, forms     # some header gave way at this size


def _playing_then_code(ws, drv, d):
    """Play from the Code workspace, the game in the Run slot; the Code
    pane's text rect."""
    _tap(drv, ord("3"), 1)                       # Code
    _tap(drv, 13, 1)                             # Ctrl+Enter: Play
    for _ in range(4):
        drv.frame(DT)
    assert ws.wm.focus_key == "desktop"
    return _pane(d, "code")


def test_the_editor_takes_the_keys_and_arrows_while_its_game_runs(desk):
    """A press on the Code pane beside the running game moves the keys to
    the Editor: a letter types and an arrow moves the caret, the game
    running on."""
    ws, drv = desk
    d = ws.editor_desk
    x, y, w, h = _playing_then_code(ws, drv, d)
    _click(drv, x + 20, y + h - 60)
    assert ws.wm.focus_key == "menu" and ws.wm.stack.top() == "desktop"
    ed = ws.editor
    row, col = ed.row, ed.col
    _tap(drv, ord("q"))
    assert ed.lines[row][col] == "q" and ed.col == col + 1
    _tap(drv, 0x110)                             # Left
    assert ed.col == col
    assert ws.run.player.cart_error is None and not ws.pause.open


def test_a_press_on_the_editor_resumes_its_paused_game_and_takes_the_keys(desk):
    """The pause card over the game in the Run slot holds its window, not
    the desk: a press on the Code pane resumes the game beside it and the
    keys go to the Editor."""
    ws, drv = desk
    d = ws.editor_desk
    x, y, w, h = _playing_then_code(ws, drv, d)
    ws.pause.show()
    drv.frame(DT)
    assert ws.pause.open and ws.run.player.pace.paused
    _click(drv, x + 20, y + h - 60)
    assert not ws.pause.open and not ws.run.player.pace.paused
    assert ws.wm.focus_key == "menu"
    ed = ws.editor
    row, col = ed.row, ed.col
    _tap(drv, ord("q"))
    assert ed.lines[row][col] == "q"


def test_a_press_on_the_editor_ends_its_stopped_game_and_takes_the_keys(desk):
    """A run that stopped holds its stop card: a press on the Code pane
    ends it, as the card's Home does, and the keys go to the Editor, so the
    line that broke it can be fixed."""
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)
    ws.editor.lines[0] = "x = ("
    ws.editor.dirty = True
    x, y, w, h = _playing_then_code(ws, drv, d)
    assert ws.pause.open and ws.pause.stopped
    _click(drv, x + 20, y + h - 60)
    assert not ws.pause.open and "desktop" not in ws.wm.windows
    assert ws.wm.focus_key == "menu"
    ed = ws.editor
    ed.goto_row(0, 5)
    _tap(drv, ord(")"))
    assert ed.lines[0] == "x = ()"


def test_a_paste_that_scrolls_the_columns_shows_without_another_key(desk):
    """Ctrl+V past the Code pane's right edge scrolls its columns inside the
    frame's paint (the action runs there): the frames after it show the
    pasted line as a whole repaint does, with no key to wake them."""
    ws, drv = desk
    _d, _pane_r = _code_ready(ws, drv)
    ed = ws.editor
    ed.lines[3] = "y = " + "a" * (ed.COLS - 8)
    ed.goto_row(3, len(ed.lines[3]))
    ws.mark_dirty()
    for _ in range(3):
        drv.frame(DT)
    ed.clipboard = "bcdefghijk" * 3
    if ed.clip is not None:
        ed.clip.put_text(ed.clipboard)
    _tap(drv, ord("v"), 1)
    assert ed.left > 0 and ed.lines[3].endswith(ed.clipboard)
    assert _shows_what_a_whole_repaint_shows(ws, drv)


def test_the_run_slots_pause_button_shows_pause_while_it_runs_and_play_while_held(desk):
    """The Run slot's toggle names what it does: the pause icon over a
    running game (the goldens hold it), the run icon over a held one."""
    ws, drv = desk
    d = ws.editor_desk
    _tap(drv, ord("3"), 1)
    _play(drv)
    h = d.head(1)
    ws.pointer.visible = False
    settle_badges(ws)

    def button():
        ws.mark_dirty()
        for _ in range(3):
            drv.frame(DT)
        bx, by, bw, bh = h.rect_of("pause") or h.box("pause")
        px = _glass(ws)
        w = ws.glass_canvas.w
        return [px[(y * w + bx) * 3:(y * w + bx + bw) * 3] for y in range(by, by + bh)]

    running = button()
    d.pause(True)
    held = button()
    assert held != running                       # another icon...
    assert held[3][9:12] == running[3][9:12]     # ...on the same ground: no mark stands in for it
    d.pause(False)
    assert button() == running


def test_the_code_panes_more_menu_duplicates_the_line(desk):
    """The Code pane's More menu has Duplicate line (Ctrl+D's), whose row
    runs the Code tab's action."""
    ws, drv = desk
    _code_ready(ws, drv)
    from runtime import editor_desk
    op = next(o for _i, w, o in editor_desk._CODE_MORE if w.startswith("Duplicate"))
    ed = ws.editor
    ed.goto_row(0, 0)
    n, first = len(ed.lines), ed.lines[0]
    ws.code_layer._run_tool(op, ed)
    assert len(ed.lines) == n + 1 and ed.lines[:2] == [first, first]



# The desk Editor's modules whose draws run every frame it paints.
_FRAME_MODULES = ("editor_desk.py", "junior.py", "junior_kinds.py", "junior_map.py",
                  "junior_music.py", "junior_paint.py", "junior_pics.py", "junior_rules.py",
                  "music_view.py", "note_grid.py", "music_editor_ui.py")


def _wide_tuple_assignments(path):
    import ast
    with open(path) as f:
        tree = ast.parse(f.read())
    out = []
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef):
            continue
        for n in ast.walk(fn):
            if (isinstance(n, ast.Assign) and len(n.targets) == 1
                    and isinstance(n.targets[0], ast.Tuple) and len(n.targets[0].elts) >= 4
                    and isinstance(n.value, ast.Tuple)):
                out.append("%s:%d" % (os.path.basename(path), n.lineno))
    return out


def test_the_editors_frame_modules_assign_no_four_wide_tuples():
    """MicroPython compiles `a, b = x, y` and `a, b, c = x, y, z` to stack
    rotations, but four or more targets from a tuple build that tuple on the
    heap and unpack it: garbage on every call. The desk Editor's draws run
    every frame, so their modules split such an assignment in pairs."""
    found = []
    for name in _FRAME_MODULES:
        found += _wide_tuple_assignments(str(runtime_file(name)))
    assert not found, found


def test_a_four_wide_tuple_assignment_allocates_on_the_boards_micropython(tmp_path):
    """The premise of the test above, on the board-model MicroPython."""
    import subprocess
    import unix_mp
    exe = unix_mp.find_unix_mp(board_model=True)
    if exe is None:
        pytest.skip(unix_mp.missing_message(board_model=True))
    src = tmp_path / "wide.py"
    src.write_text(
        "import gc\n"
        "def four(a):\n    x, y, w, h = a, a + 1, a + 2, a + 3\n    return x\n"
        "def pairs(a):\n    x, y = a, a + 1\n    w, h = a + 2, a + 3\n    return x\n"
        "for f in (four, pairs):\n"
        "    f(1)\n    gc.collect()\n    gc.disable()\n    m = gc.mem_alloc()\n"
        "    for i in range(50):\n        f(i)\n"
        "    print(gc.mem_alloc() - m)\n    gc.enable()\n")
    out = subprocess.run([exe, str(src)], capture_output=True, text=True, timeout=30).stdout.split()
    assert len(out) == 2 and int(out[0]) > 0 and int(out[1]) == 0, out


def test_the_desk_editor_is_placed_once_while_the_pointer_moves(tmp_path, monkeypatch):
    """The input policy asks the desk Editor whether it types every loop
    frame, from the root's layout context: it answers from the placement its
    window made, and a moving pointer over a window smaller than the glass
    places nothing (each ask once placed it at the root's size, and the
    window's draw again at its own)."""
    ws = host_app.build_workstation(str(tmp_path), sys_size=(1024, 600), panel_diagonal_in=7.0,
                                    font_scale=1, windowed=True)
    ws.home.open_desk()
    d = host_app.ConsoleDriver(ws)
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Star Catcher"))
    for _ in range(4):
        d.frame(DT)
    win = ws.wm.windows[ws.wm.focus_key]
    if win.saved is not None:
        ws.wm.toggle_max(win)                   # a window smaller than the glass's context
    for _ in range(10):
        d.frame(DT)
    quiesce(ws)
    desk = ws.editor_desk
    while desk._warm_due:                       # the quiet frames' warming of the others
        desk.warm_step()
    n = [0]
    place = desk._place

    def counted(*a):
        n[0] += 1
        return place(*a)

    monkeypatch.setattr(desk, "_place", counted)
    for i in range(12):
        d.hover(win.x + win.w // 2 + i, win.y + win.h // 2)
        ws.router.handle_input()                # the kernel's input upcall, every loop
        d.frame(DT)
    assert n[0] == 0


def _same_frame_tap(drv, x, y):
    """A tap whose press and release reach the console in one frame, as a
    slow browser frame delivers a quick one (`web_input.frame_cut`)."""
    drv.touch(x, y)
    drv.touch_up()
    drv.frame(DT)
    for _ in range(2):
        drv.frame(DT)


def _playing_world(desk):
    """The World workspace with its game playing, so the frames after a
    tap that moves nothing walk no layer (`InputRouter._route_taps`)."""
    ws, drv = desk
    _tap(drv, ord("5"), 1)
    _tap(drv, 13, 1)                             # Ctrl+Enter: Play
    for _ in range(4):
        drv.frame(DT)
    assert ws.wm.top_is_player()
    d = ws.editor_desk
    return ws, drv, d, next(i for i, p in enumerate(d.panes()) if "scene" in p[0])


def test_a_click_on_a_divider_leaves_the_next_tap_to_what_it_lands_on(desk):
    ws, drv, d, n = _playing_world(desk)
    (_p, (x, y, w, h), _path) = d.panes()[0]
    _same_frame_tap(drv, x + w + 3, y + h // 2)
    zoom = ws.scene_ui.scene_zoom
    bx, by, bw, bh = d.head(n).rect_of("scene:zoom/tool")
    _same_frame_tap(drv, bx + bw // 2, by + bh // 2)
    assert ws.scene_ui.scene_zoom != zoom


def test_a_click_on_a_header_leaves_the_next_tap_to_the_panes_body(desk):
    ws, drv, d, n = _playing_world(desk)
    zoom = ws.scene_ui.scene_zoom
    bx, by, bw, bh = d.head(n).rect_of("scene:zoom/tool")
    _same_frame_tap(drv, bx + bw // 2, by + bh // 2)
    assert ws.scene_ui.scene_zoom != zoom
    se = ws.scene_ui.sceneedit
    rows = len(se.rows)
    _p, (x, y, w, h), _path = d.panes()[n]
    _same_frame_tap(drv, x + w - 8, y + h - 8)    # empty world: a tap places an actor
    assert len(se.rows) == rows + 1
