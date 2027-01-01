"""A desk Editor pane's own frames (docs/history/scroll_and_text_2026-10.md §15
P5): while the focused pane shows Blocks, Settings, the Map or the Sound
pane, a frame whose input reached that pane alone draws the pane alone and
names it as what it changed, as the Code pane's do.

Each case runs one session on two desks: one as it ships, its root
presenting one, two or three buffers in turn, and one that draws every
frame whole on one buffer; every presented picture of the first is held to
the second's bytes, and the share of its key frames that were the pane's
alone is held above a floor (a mechanism that quietly never engages fails)."""

import random

import pytest

from runtime import host_app, ui_draw
from runtime import moy_input as mi
from ws_helpers import hold_ticks, no_unlock_banner, quiesce, settle_badges, shelf_cart

DT = 1 / 30
_NOW = [100000]


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """One clock for both desks, a frame's worth a frame: a playtest whose
    tick took longer on one of them draws another frame."""
    hold_ticks(monkeypatch, _NOW, us=True)
    yield


# surface -> (cart, workspace, tab)
SURFACES = {"blocks": ("Coin Quest", "code", "blocks"),
            "cards": ("Coin Quest", "settings", "cards"),
            "cards pictures": ("Space Desktop", "settings", "cards"),
            "cards values": ("Star Catcher", "settings", "cards"),
            "music": ("Sky Run", "sound", "music"),
            "map": ("Sky Run", "art", "map"),
            "code": ("Star Catcher", "code", "code")}


def _desk(path, cart, key, tab, ships, window=False):
    ws = host_app.build_workstation(str(path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.bar_layer.clock_text = lambda: "10:30"
    no_unlock_banner(ws)
    quiesce(ws)
    ws.home.open_desk()
    ws.open_in_editor(shelf_cart(ws, cart))
    drv = host_app.ConsoleDriver(ws)
    for _ in range(3):
        # each frame drawn: the ring's other buffers hold the desk as it was
        # before the switch below, its full-screen row among it, which a pane's
        # frame must not paint over itself (wm_paint's buffer path)
        ws.mark_dirty()
        drv.frame(DT)
    if window:
        # a window short of the glass: the WM asks HELD in the root's layout,
        # whose arrangement of the panes is not the window's
        win = ws.wm.windows["menu"]
        if win.saved is None:
            win.saved = (120, 70, 892, 509)
        ws.wm.toggle_max(win)
        drv.frame(DT)
    d = ws.editor_desk
    d.switch(key)
    ws.editor_app.set_tab(tab)
    ws.pointer.visible = False
    if not ships:
        d._split_frame = lambda dt, own: False
    return ws, drv


class Pair:
    def __init__(self, tmp_path, surface, bufs, window=False, play=False):
        cart, key, tab = SURFACES[surface]
        self.a, self.da = _desk(tmp_path / "a", cart, key, tab, True, window)
        self.b, self.db = _desk(tmp_path / "b", cart, key, tab, False, window)
        self.d = self.a.editor_desk
        self.bufs = bufs
        self.n = 0
        root = self.a.wm.root_canvas
        root.RETAINED_FRAMES = bufs
        self.held = [bytes(root._buf)]
        self.own = []                   # each painted frame: the pane's alone
        if play:
            # the playtest docked in the Run slot, the keys back on the pane
            self.both("set_mods", 1)
            self.frame(check=False)
            self.both("key_down", 13, 1)    # Ctrl+Enter: Play
            self.frame(check=False)
            self.both("key_up", 13, 1)
            self.both("set_mods", 0)
            for _ in range(4):
                self.frame(check=False)
            for ws in (self.a, self.b):
                ws.wm.move_focus("menu")
                d = ws.editor_desk
                was, ws.layout = ws.layout, d._drew_in
                for n, pane, _r in d._shown_panes():
                    if tab in pane:
                        d.focus_pane(n)
                ws.layout = was
        for _ in range(6):
            self.frame(check=False)
        for ws in (self.a, self.b):
            settle_badges(ws)
            ws.toast_until = 0
            ws.mark_dirty()
        for _ in range(3):
            self.frame()
        del self.own[:]

    def frame(self, check=True):
        _NOW[0] += 33
        a, b = self.a, self.b
        n = a.frame_state.frames_drawn
        self.n += 1
        random.seed(self.n)             # a playtest's frame: the same on both
        ui_draw.POINTER[0] = a.pointer  # each desk its own, as a board's one console
        self.da.frame(DT)
        random.seed(self.n)
        ui_draw.POINTER[0] = b.pointer
        self.db.frame(DT)
        if a.frame_state.frames_drawn == n:
            return
        root = a.wm.root_canvas
        shot = bytes(root._buf)
        if check:
            want = bytes(b.wm.root_canvas._buf)
            if shot != want:
                w = root.w
                px = [i // 2 for i in range(0, len(shot), 2) if shot[i:i + 2] != want[i:i + 2]]
                xs = [q % w for q in px]
                ys = [q // w for q in px]
                raise AssertionError("frame %d (%d buffers) differs from a whole draw in "
                                     "x %d-%d, y %d-%d" % (a.frame_state.frames_drawn, self.bufs, min(xs),
                                                           max(xs), min(ys), max(ys)))
        ch = self.d.changed()
        self.own.append(ch is not None and ch != [0, 0, root.w, root.h])
        self.held.append(shot)
        if self.bufs > 1:
            root._comp.last = shot
            root._buf[:] = (self.held[-self.bufs] if len(self.held) > self.bufs
                            else self.held[0])
        del self.held[:-self.bufs]

    def both(self, verb, *args):
        getattr(self.da, verb)(*args)
        getattr(self.db, verb)(*args)

    def key(self, code, n=1, held=1):
        for _ in range(n):
            self.both("key_down", code)
            for _ in range(held):
                self.frame()
            self.both("key_up", code)
            self.frame()
            self.frame()

    def drag(self, x, y0, dy, steps=6):
        self.both("touch", x, y0)
        self.frame()
        for i in range(1, steps + 1):
            self.both("touch_drag", x, y0 + dy * i // steps)
            self.frame()
        self.both("touch_up")
        for _ in range(4):
            self.frame()

    def pane(self):
        own = self.d._own_pane()
        assert own is not None
        return own[4]


@pytest.mark.parametrize("bufs", (1, 2, 3))
@pytest.mark.parametrize("surface", tuple(SURFACES))
def test_a_panes_key_frames_are_its_own_and_a_whole_draws(tmp_path, surface, bufs):
    p = Pair(tmp_path, surface, bufs)
    if surface == "music":
        p.key(mi.KEY_RIGHT, 3)
        p.key(mi.KEY_LEFT, 3)
        p.key(mi.KEY_RIGHT, 1, held=20)
    else:
        p.key(mi.KEY_DOWN, 6)
        p.key(mi.KEY_UP, 3)
        p.key(mi.KEY_DOWN, 1, held=20)
    if surface == "map":
        p.key(mi.KEY_RIGHT, 6)
    assert sum(p.own) >= len(p.own) // 2, p.own


@pytest.mark.parametrize("surface", ("blocks", "cards", "music"))
def test_a_window_short_of_the_glass_keeps_the_panes_frames_its_own(tmp_path, surface):
    p = Pair(tmp_path, surface, 2, window=True)
    assert p.a.wm.windows["menu"].content_rect()[2] < p.a.wm.root_canvas.w
    p.key(mi.KEY_RIGHT if surface == "music" else mi.KEY_DOWN, 6)
    assert sum(p.own) >= len(p.own) // 2, p.own


@pytest.mark.parametrize("bufs", (1, 2))
@pytest.mark.parametrize("surface", ("blocks", "map", "cards"))
def test_a_drag_in_a_pane_draws_as_a_whole_draw_does(tmp_path, surface, bufs):
    p = Pair(tmp_path, surface, bufs)
    x, y, w, h = p.pane()
    p.drag(x + w // 2, y + h * 3 // 4, -h // 3)
    p.drag(x + w // 2, y + h // 4, h // 3)


@pytest.mark.parametrize("window", (False, True), ids=("full", "window"))
@pytest.mark.parametrize("bufs", (1, 2, 3))
def test_a_cards_value_shows_its_undo_step_in_the_frame_that_sets_it(tmp_path, bufs, window):
    """A card's value is set as the Config page draws, an undo step the
    Editor's strip shows: the frame the pane draws alone shows the
    strip's Undo as a whole draw does, and every value after it too."""
    p = Pair(tmp_path, "cards values", bufs, window)
    hist = p.a.run.project.config_hist
    assert not hist.can_undo()
    p.key(mi.KEY_RIGHT)                         # Drop 6 stars: 7, the first step
    assert hist.can_undo()
    p.key(mi.KEY_DOWN)
    p.key(mi.KEY_LEFT, 2)                       # the fall speed
    p.key(mi.KEY_DOWN)
    p.key(13)                                   # the catcher's picture, stepped
    assert p.a.run.project.config == p.b.run.project.config
    assert p.a.run.project.config["basket"] == 1
    assert sum(p.own) >= len(p.own) // 2, p.own


@pytest.mark.parametrize("bufs", (1, 2, 3))
def test_typing_beside_a_docked_playtest_draws_the_code_pane_alone(tmp_path, bufs):
    """The playtest docked in the Run slot is a window of its own over the
    slot, so a key typed in the Code pane beside it draws that pane alone,
    and the glass, the game's window and its edges among it, is a whole
    draw's."""
    p = Pair(tmp_path, "code", bufs, play=True)
    a = p.a
    assert a.editor_app.playing() and a.wm.windows["desktop"].docked is not None
    assert a.wm.input_kind() == "menu"
    root = a.wm.root_canvas
    host = a.wm.windows["menu"]
    stamps = []
    blit = root.blit_strip

    def counted(src, x, y, *rest):
        stamps.append(src is host.buf)
        return blit(src, x, y, *rest)

    root.blit_strip = counted
    del p.own[:]
    for ch in "score":
        p.key(ord(ch))
    p.key(mi.KEY_DOWN, 3)
    assert "score" in a.editor.text()
    assert sum(p.own) >= len(p.own) // 2, p.own
    # the Editor, focused under the game docked in it, draws on the glass
    # itself: no frame copies its whole window (`WindowPaint._dock_host`)
    assert sum(stamps) <= 1, stamps


@pytest.mark.parametrize("bufs", (1, 2))
def test_an_edit_in_the_sound_pane_reaches_the_sounds_list(tmp_path, bufs):
    """A note moved is an undo step: the Sounds list's sketch of the sound
    changes with it, so that frame draws whole and the glass is a whole
    draw's."""
    p = Pair(tmp_path, "music", bufs)
    p.key(mi.KEY_UP, 3)
    p.key(mi.KEY_RIGHT)
    p.key(mi.KEY_DOWN, 2)


@pytest.mark.parametrize("bufs", (1, 2))
def test_an_edit_in_the_blocks_pane_reaches_the_made_code(tmp_path, bufs):
    """A block moved down the script is an undo step: the made code beside
    it changes with it."""
    p = Pair(tmp_path, "blocks", bufs)
    p.key(mi.KEY_DOWN, 2)
    for ws in (p.a, p.b):
        ws.block_ui.act("down")
        ws.mark_dirty()
    p.frame()
    p.frame()
    p.key(mi.KEY_UP, 2)


@pytest.mark.parametrize("bufs", (1, 2))
def test_a_step_along_the_music_grid_draws_the_rows_it_left_and_reached(tmp_path, bufs):
    """The cursor's ring is its row's alone, so a step along the grid
    repaints the rows the cursor left and reached and no other, and the
    glass is a whole draw's."""
    import note_grid
    p = Pair(tmp_path, "music", bufs)
    rows = []
    draw = note_grid.NoteGrid.draw_row

    def counted(self, cv, th, me, i, *rest, **kw):
        if self is p.a.music_ui.view.grid:      # the whole-draw desk beside it draws them all
            rows.append(i)
        return draw(self, cv, th, me, i, *rest, **kw)

    note_grid.NoteGrid.draw_row = counted
    me = p.a.music_ui.musicedit
    try:
        for code in (mi.KEY_RIGHT, mi.KEY_LEFT, mi.KEY_RIGHT, mi.KEY_LEFT):
            was = me.step
            del rows[:]
            p.key(code)
            assert me.step != was
            assert 0 < len(rows) <= 2, rows
    finally:
        note_grid.NoteGrid.draw_row = draw


@pytest.mark.parametrize("bufs", (1, 2))
def test_a_stroke_in_the_sprite_pane_draws_that_pane_alone_until_its_release(
        tmp_path, bufs, monkeypatch):
    """A brush stroke's frames draw the Sprite pane alone; the panes that
    show the sheet beside it (the sheet, the Map's tiles) show it from the
    frame after the release, which is a whole draw's from then on."""
    monkeypatch.setitem(SURFACES, "paint", ("Star Catcher", "art", "paint"))
    p = Pair(tmp_path, "paint", bufs)
    a = p.a
    gx, gy, gw, gh = a.paint_layer.rect_of("grid")
    lay = a.editor_desk._drew_in
    ox, oy = a.wm.windows["menu"].content_rect()[:2]
    x0, y0 = ox + lay.cx + gx + gw // 4, oy + lay.cy + gy + gh // 4
    gen = a.paint.sheet.gen
    del p.own[:]
    p.both("touch", x0, y0)
    p.frame(check=False)
    for i in range(1, 9):
        p.both("touch_drag", x0 + i * gw // 20, y0 + i * gh // 20)
        p.frame(check=False)
    assert a.paint_layer.stroking() and a.paint.sheet.gen != gen
    assert sum(p.own) >= len(p.own) - 2, p.own
    p.both("touch_up")
    for _ in range(4):
        p.frame()
    assert not a.paint_layer.stroking()


@pytest.mark.parametrize("bufs", (1, 2))
def test_a_step_in_the_sound_pane_beside_a_held_playtest_draws_that_pane_alone(tmp_path, bufs):
    """The Sound workspace shows no game: the playtest's window hides with
    its run held, the slot draws nothing live, and a step in the Music pane
    draws that pane alone."""
    p = Pair(tmp_path, "music", bufs, play=True)
    a = p.a
    assert a.editor_app.playing() and a.wm.windows["desktop"].minimized
    del p.own[:]
    p.key(mi.KEY_RIGHT)
    p.key(mi.KEY_LEFT)
    p.key(mi.KEY_RIGHT)
    assert sum(p.own) >= len(p.own) // 2, p.own


@pytest.mark.parametrize("bufs", (1, 2, 3))
def test_a_workspace_switch_draws_straight_into_the_glass(tmp_path, bufs):
    """A switch draws the desk whole and says so: where the buffer the frame
    paints lags nothing, the frame renders straight into the root with no
    stamp of the window after it, whichever pane the keys land in (the
    Scene's and the Game's have no frames of their own)."""
    p = Pair(tmp_path, "cards values", bufs)
    wm = p.a.wm
    real = wm._direct_render
    went = []

    def direct(win, dt):
        got = real(win, dt)
        went.append(got)
        return got
    wm._direct_render = direct
    firsts = []
    for key in ("world", "sound", "settings", "art", "code", "world", "settings"):
        for ws in (p.a, p.b):
            ws.editor_desk.switch(key)
            ws.mark_dirty()
        del went[:]
        p.frame()
        firsts.append((key, bool(went) and went[0]))
        for _ in range(4):
            p.frame()
    assert all(got for _k, got in firsts), firsts


def test_a_page_beside_the_keys_owes_no_frame_for_a_focus_it_does_not_show(tmp_path):
    """A pane's page drawn while the keys are in another pane shows no focus,
    and with no band of its own no hints: the first frame of a page beside
    the keys places its focus and owes no frame for it (each owed frame was
    a whole desk drawn again, a stamp after it where the switch had rendered
    straight into the glass)."""
    import ui_draw
    import uitree_c
    ws, drv = _desk(tmp_path, "Star Catcher", "settings", "cards", True)
    ws.osk.keys_used()
    ui_draw.input_kind("touch")
    for _ in range(4):
        ws.mark_dirty()
        drv.frame(DT)
    owed = []
    real = uitree_c.CEngine.paint

    d = ws.editor_desk

    def paint(self, *a):
        got = real(self, *a)
        env = getattr(self, "env", None)
        tab = getattr(env, "tab", None)
        if self.owes and tab is not None and tab != d.tab_of(d._focused_pane()):
            owed.append((d.key, tab))
        return got
    uitree_c.CEngine.paint = paint
    try:
        for key in ("code", "art", "world", "sound"):
            ws.editor_desk.switch(key)
            ws.mark_dirty()
            drv.frame(DT)
    finally:
        uitree_c.CEngine.paint = real
    assert owed == [], owed


@pytest.mark.parametrize("bufs", (1, 3))
def test_an_editor_opened_on_top_draws_its_page_once_before_it_shows(tmp_path, bufs):
    """The window an open focuses is made cold: its first frame draws it
    live, so its page is drawn once before the glass shows it (a prewarm
    into its buffer drew it a second time, a whole desk Editor of input
    phase on a board). The pickers' pictures, which a page asks for as it
    draws and which land one a frame, each land a frame later than the
    prewarm's ask had them; once they have, the glass is the warmed
    window's."""
    import editor_desk
    desks = []
    for name, warm in (("cold", False), ("warm", True)):
        ws = host_app.build_workstation(str(tmp_path / name / "carts"), sys_size=(1024, 600),
                                        panel_diagonal_in=7.0, font_scale=1, windowed=True)
        ws.bar_layer.clock_text = lambda: "10:30"
        no_unlock_banner(ws)
        quiesce(ws)
        ws.osk.keys_used()
        ws.home.open_desk()
        ws.wm.root_canvas.RETAINED_FRAMES = bufs
        ws.pointer.visible = False
        if warm:
            real = ws.wm._make_or_refuse
            ws.wm._make_or_refuse = lambda kind, depth, w=True, real=real: real(kind, depth)
        drv = host_app.ConsoleDriver(ws)
        for _ in range(3):
            _NOW[0] += 33
            drv.frame(DT)
        desks.append((ws, drv))
    whole = []
    real_draw = editor_desk.EditorDesk._draw

    def draw(self, dt):
        whole.append(self.ws)
        return real_draw(self, dt)
    editor_desk.EditorDesk._draw = draw
    try:
        for ws, _drv in desks:
            ws.open_in_editor(shelf_cart(ws, "Star Catcher"))
        for i in range(6):
            _NOW[0] += 33
            for ws, drv in desks:
                drv.frame(DT)
            if i == 0:
                assert whole.count(desks[0][0]) == 1, whole
                assert whole.count(desks[1][0]) == 2      # the prewarm's and the frame's
        a, b = (bytes(ws.wm.root_canvas._buf) for ws, _d in desks)
        assert a == b, "the desks differ once their pictures landed"
    finally:
        editor_desk.EditorDesk._draw = real_draw


def test_the_editors_bar_key_holds_while_the_desks_bar_shows_another_title(tmp_path):
    """Each bar keys its title's moves apart (`BarLayer._fill_key`): a
    frame that fills the desk's bar ("DESK") between two of the Editor's
    leaves the Editor's `shown_gen` where it was. One count shared by both
    moved on every frame either drew, and the desk Editor's split frames,
    whose surround folds that gen, drew whole on every frame on a board."""
    ws, drv = _desk(tmp_path, "Star Catcher", "settings", "cards", True)
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(DT)
    bar = ws.bar_layer
    g = bar.shown_gen("menu")
    bar.shown_gen("desk")
    assert bar._title("desk") != bar._title("menu")
    assert bar.shown_gen("menu") == g
    bar.shown_gen("desk")
    assert bar.shown_gen("menu") == g
