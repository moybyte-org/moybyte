"""Editor Junior on a handheld (runtime/editors/junior_small.py): the frame
and the Rules page at 320x240, 320x480 and 480x320, by touch, by a pad's buttons and
by the T-Deck's keys, each through the driver's real input."""

import moy_store
import pytest

from runtime import console, host_app, junior, moybyte, ticks
from runtime import junior_rules as R
from ws_helpers import hold_ticks

DT = 1 / 30.0
WIDE, TALL, BROAD = (320, 240), (320, 480), (480, 320)


def _open(tmp_path, size):
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=None if size == WIDE else size,
                                    panel_diagonal_in=3.5 if size == BROAD else None,
                                    first_variant="dark", pad=True)
    drv = host_app.ConsoleDriver(ws)
    ws.open_in_editor([c for c in ws.carts.all if c.get("title") == "Moy's Jump"][0])
    _run(drv, 4)
    return ws, drv


def _run(drv, n=3):
    for _ in range(n):
        drv.frame(DT)


@pytest.fixture(autouse=True)
def _wakes_end():
    """A console left in Junior has a wake to come, which would hold it."""
    yield
    for wid in list(moybyte.WAKES.by_id):
        moybyte.WAKES.cancel(wid)


@pytest.fixture(params=[WIDE, TALL, BROAD], ids=["wide", "tall", "broad"])
def small(tmp_path, request):
    ws, drv = _open(tmp_path, request.param)
    ws.junior_layer.junior.play_level(1)        # level 2: Moy cannot jump
    ws.mark_dirty()
    _run(drv)
    return ws, drv


@pytest.fixture
def wide(tmp_path):
    return _open(tmp_path, WIDE)


def _tap(ws, drv, x, y):
    drv.touch(int(x), int(y))
    drv.frame(DT)
    drv.touch_up()
    _run(drv, 4)                    # its edit's own pass, the strips', two pictures


def _button(ws, drv, key):
    """A tap in the middle of the element `key`."""
    x, y, w, h = _box(ws.junior_layer, key)
    _tap(ws, drv, x + w // 2, y + h // 2)


def _tile(ws, drv, rid, n):
    """A tap on strip `rid`'s tile `n`."""
    L = ws.junior_layer
    key = rid if rid in ("who", "tray") else rid + "/strip"
    x, y, w, h = _box(L, key)
    _t, tx, tw = L._laid(L.junior, rid, w)[0][n]
    _tap(ws, drv, x + tx + tw // 2, y + h // 2 - 4)


def _slid(L):
    """The first strip's ScrollRegion."""
    return L._laid(L.junior, "r0", L._width("r0"))[1]


def _box(L, key):
    return L.page._ui.box(key)


def _card(ws, drv, want):
    """A tap on the open picker's card of target `want`, its group first."""
    L = ws.junior_layer
    for k in range(max(1, L._n)):
        if want in L._targets:
            break
        L.group_to(k)
        _run(drv)
    x, y, w, h = _box(L, "p%d/take" % L._targets.index(want))
    _tap(ws, drv, x + w // 2, y + h // 2)


def _keys(drv, *names):
    for n in names:
        drv.press(n)
        _run(drv, 2)


def _rules(ws, page):
    j = ws.junior_layer.junior
    return [(st.when, [R.action_of(j.program(), b) for b in st.acts or ()])
            for st in R.strips(j.program(), page)]


# -- opened -----------------------------------------------------------------------------

def test_a_handheld_opens_a_junior_cart_in_junior_over_the_whole_screen(small):
    ws, _drv = small
    L = ws.junior_layer
    assert ws.editor_app.junior and ws.content_layer() is L
    assert ws.editor_app.junior_host() is L and L.junior.tab == "rules"


def test_grow_asks_and_opens_the_full_editor(small):
    ws, drv = small
    ws.junior_layer.sheet("grow")
    _run(drv)
    assert ws.editor_app.junior
    ws.junior_layer.back()                      # no: Junior still
    _run(drv)
    assert ws.junior_layer.sheet_ is None and ws.editor_app.junior
    ws.junior_layer.sheet("grow")
    ws.junior_layer.grow()
    _run(drv)
    assert not ws.editor_app.junior and ws.content_layer() is not ws.junior_layer
    assert ws.block_ui._host.box("obj") is not None, "its Blocks on the glass"


# -- Rules, by touch --------------------------------------------------------------------

def test_a_rule_is_made_by_touch(small):
    ws, drv = small
    L = ws.junior_layer
    was = _rules(ws, "moy")
    L.shut(L._says)
    _run(drv)
    L._go(("rule", -1, -1))
    _run(drv)
    _tile(ws, drv, "new", 0)
    assert L.junior.pick is not None
    _card(ws, drv, ("pick", "press:a"))
    i = [w for w, _a in _rules(ws, "moy")].index("press:a")
    _tile(ws, drv, "r%d" % i, 1)
    _card(ws, drv, ("pick", "jump"))
    now = _rules(ws, "moy")
    assert now.pop(i) == ("press:a", ["jump"]) and now == was


def test_the_bar_changes_tabs_undoes_and_opens_the_sheet(small):
    ws, drv = small
    L = ws.junior_layer
    for tab in ("paint", "map", "music", "rules"):
        _button(ws, drv, "tab_" + tab)
        assert L.junior.tab == tab
    L.take(("add", 0, -1))
    _run(drv)
    _card(ws, drv, ("pick", "jump"))
    n = len(_rules(ws, "moy")[0][1])
    _button(ws, drv, "undo")
    assert len(_rules(ws, "moy")[0][1]) == n - 1
    _button(ws, drv, "more")
    assert L.sheet_ == "more"
    _button(ws, drv, "aa")
    assert L.junior.words
    _button(ws, drv, "sheet_redo")
    assert len(_rules(ws, "moy")[0][1]) == n


def test_a_drag_along_a_strip_slides_it_and_a_drag_down_scrolls_the_list(small):
    ws, drv = small
    L = ws.junior_layer
    j = L.junior
    for _ in range(14):
        L.take(("add", 0, -1))
        L.take(("pick", "jump"))
    L.shut(L._says)
    _run(drv, 6)
    before = _rules(ws, "moy")
    x, y, w, h = _box(L, "r0/strip")

    def drag(dx, dy):
        drv.touch(x + 200, y + 20)
        drv.frame(DT)
        for k in range(1, 9):
            drv.touch_drag(x + 200 + dx * k // 8, y + 20 + dy * k // 8)
            drv.frame(DT)
        drv.touch_up()
        _run(drv, 20)
    _slid(L).offset = 0
    drag(-120, 0)
    assert _slid(L).offset >= 100
    for _ in range(4):
        L.take(("rule", -1, -1))
        L.take(("pick", "always"))
    _run(drv, 6)
    L._go(("tile", 0, -1))
    _run(drv, 6)
    y = _box(L, "r0/strip")[1]
    drag(0, -60)
    after = _box(L, "r1/strip")
    assert after[1] < y + h - 20
    assert len(_rules(ws, "moy")) == len(before) + 4 and j.pick is None


# -- by keys and by a pad ----------------------------------------------------------------

def test_the_keys_walk_the_rows_make_a_rule_and_b_never_leaves(wide):
    ws, drv = wide
    L = ws.junior_layer
    j = L.junior
    j.play_level(1)
    was = _rules(ws, "moy")
    _keys(drv, "down")
    for _ in range(6):
        if L._focus() == "new":
            break
        _keys(drv, "down")
    assert L._focus() == "new"
    _keys(drv, "a")
    assert j.pick is not None and L.page._focus_key() == "p0/take"
    at = L._targets.index(("pick", "press:a"))
    _keys(drv, *(["right"] * (at % 4) + ["down"] * (at // 4)))
    _keys(drv, "a")
    _run(drv, 2)
    assert len(_rules(ws, "moy")) == len(was) + 1 and j.pick is None
    rid = "r%d" % [w for w, _a in _rules(ws, "moy")].index("press:a")
    assert L._focus() == rid and L._row_of(j, rid)[L._at[rid]][0][0] == "add"
    _keys(drv, "a")
    assert j.pick is not None
    _keys(drv, "b")
    assert j.pick is None and L._focus() == rid
    for _ in range(5):
        _keys(drv, "b")
    assert ws.editor_app.junior and ws.content_layer() is L
    assert L.page._focus_key() == "tab_rules"


def test_y_is_moy_and_follows_the_hint_to_its_spot(wide):
    ws, drv = wide
    L = ws.junior_layer
    L.junior.play_level(1)
    _run(drv)
    drv.type_char(ord("m"))
    _run(drv)
    assert L._hand == ("rule", -1, -1) and L._focus() == "new"
    _keys(drv, "a")
    assert L._hand == ("pick", "press:a")
    assert L.page._focus_key() == "p%d/take" % L._targets.index(L._hand)


def test_a_strip_scrolled_half_out_keeps_under_whose_rules(wide):
    ws, drv = wide
    L = ws.junior_layer
    seen, was = [], L.draw_strip

    def draw(cv, x, y, w, h, rid, ver):
        if rid != "who":
            seen.append((y, cv._clip_y0))
        was(cv, x, y, w, h, rid, ver)
    L.draw_strip = draw
    for _ in range(3):
        L.take(("rule", -1, -1))
        L.take(("pick", "always"))
        _run(drv)
    L._go(("rule", -1, -1))
    _run(drv)
    top = _box(L, "who")[1] + _box(L, "who")[3]
    assert any(y < top for y, _c in seen) and all(c >= top for _y, c in seen)


def test_an_edit_is_saved_at_its_frames_end_and_play_runs_it(small):
    """The VM's stack: a press never compiles, nor starts a game."""
    ws, drv = small
    L = ws.junior_layer
    deep, saved, save = [0], [], ws.block_ui.save_blocks
    take = L.take

    def taken(t):
        deep[0] += 1
        take(t)
        deep[0] -= 1
    L.take = taken
    ws.block_ui.save_blocks = lambda **k: (saved.append(deep[0]), save(**k))[1]
    L.take(("rule", -1, -1))
    L.take(("pick", "start"))
    L.take(("play",))
    assert ws.screen == "menu" and not saved
    drv.frame(DT)
    assert saved == [0] and ws.screen == "desktop"


def test_a_scroll_copies_the_strips_and_every_picture_goes_back(small):
    ws, drv = small
    L = ws.junior_layer
    for _ in range(8):
        L.take(("rule", -1, -1))
        L.take(("pick", "always"))
    L._go(None)
    _run(drv)
    tiles, tile = [], L._tile
    L._tile = lambda *a: (tiles.append(a[2]), tile(*a))
    x, y = L.cw // 2, L.ch // 2
    drv.touch(x, y)
    drv.frame(DT)
    was = L._rowed[0]
    for k in range(8):
        drv.touch_drag(x, y - 2 * k)
        drv.frame(DT)
    assert L._rowed[0] < was
    assert len(tiles) <= 4, "a strip or two came into view"
    drv.touch_up()
    _run(drv)
    held, back = [k[0] for k in L._kept.values()], []
    assert 1 < len(held) <= L.ch // L._rowed[1] + 2
    for lay in held:
        lay.release = lambda lay=lay: back.append(lay)
    L.leave()
    _run(drv)
    assert not L._kept and len(back) == len(held)


def test_a_strip_with_no_room_for_its_picture_is_drawn_as_it_is(small, monkeypatch):
    """The strips' pictures are the ledger's to refuse and to drop: a page
    without them looks the same, and it draws them again with room. None is
    drawn on the tree's own calls, where the VM's stack has no room for it."""
    ws, drv = small
    L = ws.junior_layer
    strip, row, inside = L.draw_strip, L._draw_row, []

    def in_tree(*a):
        inside.append(1)
        strip(*a)
        inside.pop()

    def drawn(*a):
        assert not inside
        row(*a)
    monkeypatch.setattr(L, "draw_strip", in_tree)
    monkeypatch.setattr(L, "_draw_row", drawn)

    def glass():
        L.sheet("more")                 # over the page and gone: it is painted whole
        _run(drv)
        L.back()
        _run(drv, 8)
        return bytes(ws.glass_canvas._buf)
    want, cv = glass(), type(ws.sys_canvas)
    held = [k[0] for k in L._kept.values()]
    assert held and all(lay.live for lay in held)
    cache = cv.new_cache

    def refused(self, w, h, order):
        lay = cache(self, w, h, order)
        lay.release()
        return lay
    monkeypatch.setattr(cv, "new_cache", refused)
    for lay in held:
        lay.release()                   # what a drop leaves: a layer with no pixels
    assert glass() == want and not any(k[0].live for k in L._kept.values())
    was = [k[2] for k in L._kept.values()]
    ws.mark_dirty()
    _run(drv)
    assert [k[2] for k in L._kept.values()] == was, "a strip refused again has not moved"
    monkeypatch.setattr(cv, "new_cache", cache)
    assert glass() == want and all(k[0].live for k in L._kept.values())


def test_a_tap_on_rules_is_answered_before_its_strips_are_drawn(small):
    """The page's first frame shows the tab; the next one its strips."""
    ws, drv = small
    L = ws.junior_layer
    L.take(("tab", "paint"))
    _run(drv)
    rows, row = [], L._draw_row
    L._draw_row = lambda *a: (rows.append(a[-1]), row(*a))
    L.take(("tab", "rules"))
    drv.frame(DT)
    assert not [r for r in rows if r != "who"]
    drv.frame(DT)
    assert "new" in rows and "new" in L._kept


# -- Paint ------------------------------------------------------------------------------

def _paint(ws, drv):
    L = ws.junior_layer
    L.take(("tab", "paint"))
    _run(drv)
    L.shut(L._says)
    _run(drv)
    return L, L.junior.paintview()


def _pixels(pv):
    sh = pv.editor().sheet
    ox, oy = sh.tile_origin(pv.sprite())
    return [sh.pget(ox + k % 8, oy + k // 8) for k in range(64)]


def _spot(pv, cx, cy):
    x, y, z = pv._geo
    return x + cx * z + z // 2, y + cy * z + z // 2


def test_a_picture_is_painted_by_touch_and_undone(small):
    ws, drv = small
    L, pv = _paint(ws, drv)
    was = _pixels(pv)
    x, y, w, h = _box(L, "swatch")
    cols = 6 if L.tall else 4
    _tap(ws, drv, x + w // cols // 2 + w // cols, y + 8)
    assert pv.editor().color == 3 and pv.tool == "pen"
    _button(ws, drv, "do/mirror")
    drv.touch(*_spot(pv, 0, 0))
    drv.frame(DT)
    drv.touch_drag(*_spot(pv, 2, 0))
    drv.frame(DT)
    drv.touch_up()
    _run(drv)
    got = _pixels(pv)
    assert got[:8] == [3, 3, 3] + was[3:5] + [3, 3, 3] and got[8:] == was[8:]
    _button(ws, drv, "undo")
    assert _pixels(pv) == was
    _button(ws, drv, "do/ptool erase")
    assert pv.tool == "erase"


def test_the_picture_sheet_picks_makes_and_asks_before_it_deletes(small):
    ws, drv = small
    L, pv = _paint(ws, drv)
    k = L.junior.kinds()

    def sheet():
        if L.tall:
            _tile(ws, drv, "tray", 0)
        else:
            _button(ws, drv, "pics")
        assert L.junior.pick["kind"] == "pics"
    sheet()
    _button(ws, drv, "group0")
    assert pv.drawer == "ground" and L.junior.pick is not None
    _button(ws, drv, "group2")
    _card(ws, drv, ("pic", "coin"))
    assert pv.pic == "coin" and L.junior.pick is None
    sheet()
    n = len(k.drawer("things"))
    _button(ws, drv, "new")
    assert len(k.drawer("things")) == n + 1 and pv.pic == k.drawer("things")[-1] and L.junior.pick is None
    L.take(("pic", "coin"))
    _run(drv)
    sheet()
    _button(ws, drv, "bin")
    assert L.junior.pick["kind"] == "delete" and L.junior.pick["n"] > 0
    _button(ws, drv, "ask_no")
    assert "coin" in k.drawer("things") and L.junior.pick is None
    sheet()
    _button(ws, drv, "bin")
    _button(ws, drv, "ask_yes")
    assert "coin" not in k.drawer("things") and L.junior.pick is None


def test_the_backdrop_picture_is_painted_with_the_pencils_sizes(small):
    ws, drv = small
    L, pv = _paint(ws, drv)
    L.take(("pics",))
    _run(drv)
    _card(ws, drv, ("pic", -3))
    _button(ws, drv, "do/ptool pen 3")
    assert pv.tool == "pen" and pv.size > 1
    drv.touch(*_spot(pv, 20, 20))
    drv.frame(DT)
    drv.touch_up()
    _run(drv)
    assert sum(1 for v in pv.backdrop().pix if v) > 4


def test_the_keys_paint_a_stroke_and_change_tools(wide):
    ws, drv = wide
    L, pv = _paint(ws, drv)
    _keys(drv, "down", "down")
    L.run("focus_to", "grid")
    _run(drv)
    at = pv.cursor_rect()
    was = _pixels(pv)
    drv.press("left")
    drv.frame(DT)
    assert pv.cursor_rect()[0] == at[0] - at[2]
    drv.hold("a", True)
    drv.frame(DT)
    drv.press("left")
    _run(drv, 2)
    assert pv.drawing
    drv.hold("a", False)
    _run(drv)
    assert not pv.drawing and _pixels(pv) != was
    drv.press("b")
    _run(drv)
    assert L._focus() is None and L.page._focus_key().startswith("do/ptool pen")
    drv.press("b")
    _run(drv)
    assert L.page._focus_key() == "grid"
    tool = pv.tool
    drv.hold("x", True, "pad")
    _run(drv)
    drv.hold("x", False, "pad")
    assert pv.tool != tool


# -- the Map ----------------------------------------------------------------------------

def _map(ws, drv):
    L = ws.junior_layer
    L.take(("tab", "map"))
    _run(drv)
    while L._says is not None:
        L.shut(L._says)
        _run(drv)
    return L, L.junior.mapview()


def _cell(m, cx, cy):
    x, y, _cols, _rows, c = m._geo
    return x + (cx - m.cam[0]) * c + c // 2, y + (cy - m.cam[1]) * c + c // 2


def test_a_tap_stamps_a_drag_pans_and_the_eraser_clears(small):
    ws, drv = small
    L, m = _map(ws, drv)
    tm = ws.run.project.tilemap
    lx, ly = m.origin(1)
    cy = m.cam[1] + 2
    _tap(ws, drv, *_cell(m, 6, cy))
    assert tm.mget(lx + 6, ly + cy) == m.stamp
    x, y = _cell(m, 12, cy)
    cam = m.cam
    drv.touch(x, y)
    drv.frame(DT)
    drv.touch_drag(x, y + 40)
    drv.frame(DT)
    drv.touch_up()
    _run(drv)
    assert m.cam[1] < cam[1] or L.tall, "the whole height shows on a tall screen"
    assert tm.mget(lx + 12, ly + cy) != m.stamp
    _button(ws, drv, "do/stamp -1")
    _tap(ws, drv, *_cell(m, 6, cy))
    assert tm.mget(lx + 6, ly + cy) != 18
    _button(ws, drv, "undo")
    assert ws.run.project.tilemap.mget(lx + 6, ly + cy) == 18


def test_the_drawers_and_the_tray_pick_a_stamp_and_a_hold_moves_it(small):
    ws, drv = small
    L, m = _map(ws, drv)
    if L.tall:
        _button(ws, drv, "do/drawer things")
    else:
        _tile(ws, drv, "tray", 0)
        _button(ws, drv, "group2")
        L.back()
        _run(drv)
    assert m.drawer == "things" and L.junior.pick is None
    row = [t for t, _x, _w in L._laid(L.junior, "tray", L._width("tray"))[0]]
    n = row.index(("stamp", "coin"))
    _tile(ws, drv, "tray", n)
    assert m.stamp == "coin"
    x, y, w, h = _box(L, "tray")
    _t, tx, tw = L._laid(L.junior, "tray", w)[0][n]
    drv.touch(x + tx + tw // 2, y + h // 2)
    drv.frame(DT)
    L._akey = (L._akey[0], L._akey[1] - 1000)
    _run(drv, 2)
    drv.touch_up()
    _run(drv)
    assert L.junior.pick["kind"] == "move" and L.junior.pick["key"] == "coin"
    _card(ws, drv, ("moveto", "backdrop"))
    assert L.junior.pick is None and "coin" not in L.junior.kinds().drawer("things")
    _button(ws, drv, "undo")
    assert "coin" in L.junior.kinds().drawer("things")


def test_the_level_sheet_opens_widens_adds_and_takes_a_level(small):
    ws, drv = small
    L, m = _map(ws, drv)
    _button(ws, drv, "levels")
    _button(ws, drv, "do/wide 1")
    assert m.screens(1) == 2 and L.junior.pick["kind"] == "levels", "the sheet stays"
    _button(ws, drv, "do/wide -1")
    assert m.screens(1) == 1
    _card(ws, drv, ("level", 2))
    assert L.junior.level == 2 and L.junior.pick is None
    n = m.count()
    _button(ws, drv, "levels")
    _button(ws, drv, "new")
    assert m.count() == n + 1 and L.junior.level == n and L.junior.pick is None
    L.take(("levels",))
    _run(drv, 6)
    _card(ws, drv, ("dropl",))
    assert m.count() == n
    _button(ws, drv, "undo")
    assert m.count() == n + 1


def test_the_keys_stamp_go_to_the_tray_and_up_to_the_bar(wide):
    ws, drv = wide
    ws.junior_layer.junior.play_level(1)
    L, m = _map(ws, drv)
    tm = ws.run.project.tilemap
    L.run("focus_to", "grid")
    _keys(drv, "right")
    cx, cy = m.cursor_cell()
    drv.press("a")
    _run(drv)
    lx, ly = m.origin(1)
    assert tm.mget(lx + cx, ly + cy) == m.stamp
    _keys(drv, "b")
    assert L._focus() == "tray" and L._row_of(L.junior, "tray")[L._at["tray"]][0] == ("stamp", m.stamp)
    drv.hold("a", True)
    _run(drv, 2)
    L._akey = (L._akey[0], L._akey[1] - 1000)
    _run(drv, 2)
    drv.hold("a", False)
    _run(drv)
    assert L.junior.pick["kind"] == "move"
    _keys(drv, "b", "b")
    assert L.junior.pick is None and L.page._focus_key() == "grid"
    for _ in range(m.size()[1]):
        _keys(drv, "up")
        if L.page._focus_key() != "grid":
            break
    assert L.page._focus_key() in ("levels", "do/eye", "zoom", "moy")
    _keys(drv, "up")
    assert L.page._focus_key().startswith(("tab_", "undo", "play", "more"))
    drv.hold("x", True, "pad")
    _run(drv)
    drv.hold("x", False, "pad")
    assert m.stamp == -1


def test_the_zoom_shows_larger_cells_about_the_same_place(wide):
    ws, drv = wide
    L, m = _map(ws, drv)
    c = m._geo[4]
    _button(ws, drv, "zoom")
    assert m._geo[4] == c * 3 // 2
    _button(ws, drv, "zoom")
    assert m._geo[4] == c


# -- what a press reaches, what closes, what is drawn again -----------------------------

def _long(ws, drv):
    """Moy's page with rules past the screen, scrolled to its last."""
    L = ws.junior_layer
    j = L.junior
    while L._says is not None:
        L.shut(L._says)
        _run(drv)
    for _ in range(9 if L.tall else 5):
        L.take(("rule", -1, -1))
        L.take(("pick", "press:a"))
    L._go(("rule", -1, -1))
    _run(drv, 4)
    return L, j


def test_an_edit_draws_the_strip_it_changed_and_no_other(small):
    ws, drv = small
    L = ws.junior_layer
    j = L.junior
    _run(drv, 6)
    drawn, real = [], L._draw_row
    L._draw_row = lambda cv, x, y, w, h, rid: (drawn.append(rid), real(cv, x, y, w, h, rid))[1]
    n = len(j.strips())
    j.edit(R.add_action, j._page(), 0, "sfx")
    _run(drv, 6)
    assert n > 1 and "r0" in drawn and set(drawn) <= {"r0", "who", "new"}
    for edit in (lambda: j.edit(R.add_counter, "gems"), lambda: j.undo()):      # one that others may show
        del drawn[:]
        edit()
        _run(drv, 6)
        assert {"r0", "r1"} <= set(drawn)


def test_an_edit_waits_for_no_save_before_it(small):
    ws, drv = small
    j = ws.junior_layer.junior
    p = ws.run.project
    waits, real = [], p.saver_wait
    p.saver_wait = lambda *a, **k: (waits.append(a) if p.saver_busy() else None, real(*a, **k))
    moy_store._save_hold(1)
    try:
        j.edit(R.add_rule, j._page(), "press:b")
        _run(drv, 6)
        assert p.saver_busy()
        for edit in (lambda: j.did(j.mapview().put(0, 3, 3)), lambda: ws.junior_layer.take(("drum", 1)),
                     lambda: j.edit(R.add_rule, j._page(), "press:a")):
            edit()
            _run(drv, 6)
            assert not j._save_owed
        assert not waits
    finally:
        moy_store._save_hold(0)


@pytest.fixture
def passes(wide, monkeypatch):
    """The console's work, pass by pass (`on`), on a heap that counts what each piece gives out."""
    ws, drv = wide
    L, p = ws.junior_layer, ws.run.project
    ms = [ticks._ticks_ms()]
    hold_ticks(monkeypatch, ms)

    class Passes:
        did, out = [[]], 0

        def collect(self):
            self.out = 0
            self.did[-1].append("collect")

        def on(self, true, most=400):
            """The passes until `true()`, those that did something."""
            for _ in range(most):
                ms[0] += 33
                self.did.append([])
                drv.frame(DT)
                if true():
                    break
            assert true()
            did, self.did = [d for d in self.did if d], [[]]
            return did

        def edit(self, key):
            L.junior.edit(R.add_rule, L.junior._page(), key)

    w = Passes()
    w.ws, w.owed, w.ms = ws, p.code_owed, ms
    monkeypatch.setattr(console, "_collector", w)
    monkeypatch.setattr(console, "_SINCE", lambda: w.out)

    def says(on, name, what, spends):
        real = getattr(on, name)

        def go(*a, **k):
            w.did[-1].append(what)
            w.out += spends
            return real(*a, **k)
        monkeypatch.setattr(on, name, go)

    says(L, "_sync", "strips", 60 << 10)
    says(L, "draw", "picture", 0)
    says(ws.editor_app, "save_current", "save", 40 << 10)
    says(p, "make_code", "make", 60 << 10)
    return w


def test_a_collection_an_edit_meets_has_a_pass_of_its_own(passes):
    """The heap full as the edit comes, and what main.py's making leaves collected with it: no pass
    does a collection beside the edit's press, its strips, its picture, its save or the making.
    One comes before the save, whose writes would make it longer."""
    passes.out = 150 << 10
    passes.edit("press:b")
    did = passes.on(passes.owed) + passes.on(lambda: not passes.owed()) + passes.on(lambda: passes.out == 0)
    assert did[0] == ["collect"] and ["make"] in did and all(d == ["collect"] for d in did if "collect" in d), did
    assert did[did.index(["save"]) - 1] == ["collect"], did
    last = len(did) - 1 - did[::-1].index(["make"])
    assert did[last - 1] == ["collect"], did        # ...and before main.py's last piece, which writes too


def test_no_collection_comes_beside_a_saves_writes(passes):
    """While the saver still writes the edit before, an edit is saved with no collection first; the
    heap is collected once the writes are done, in the rest before the making."""
    p = passes.ws.run.project
    moy_store._save_hold(1)
    try:
        passes.edit("press:b")
        passes.on(p.saver_busy)
        passes.edit("press:x")
        did = passes.on(lambda: ["save"] in passes.did)
        passes.on(lambda: len(passes.did) > 9)
        assert ["collect"] not in did and passes.out and p.saver_busy(), did
    finally:
        moy_store._save_hold(0)
    passes.out = 60 << 10                           # less than the making itself would collect
    did = passes.on(lambda: ["make"] in passes.did)
    assert ["collect"] in did[:did.index(["make"])], did


def test_the_saver_holds_its_writes_from_an_edit_to_its_own_save(passes, monkeypatch):
    """The hush begins with the press and ends once the edit, on the glass, is saved."""
    monkeypatch.setattr(junior, "_save_hush", lambda ms: passes.did[-1].append("hush" if ms else "write"))
    passes.edit("press:b")
    did = passes.on(lambda: "save" in passes.did[-1])
    assert did[0][0] == "hush" and did[-1] == ["save", "write"], did
    assert sum("hush" in d for d in did) == 1 and any("picture" in d for d in did[:-1]), did


def test_an_edit_holds_the_making_of_the_one_before_it(passes):
    """main.py's making comes no pass after the next edit's press until it has rested again."""
    passes.edit("press:b")
    passes.on(passes.owed)
    owed = passes.ws.run.project
    passes.ms[0] = owed.owed_ms + 5000              # due at the very next pass
    passes.edit("press:x")
    t = passes.ms[0]
    did = passes.on(lambda: passes.ms[0] - t > 600)
    assert ["strips"] in did and ["save"] in did and not any("make" in d for d in did), did
    assert ["make"] in passes.on(lambda: not passes.owed())


def test_an_edit_is_on_the_glass_before_it_is_saved_and_saved_before_the_next_press(small):
    ws, drv = small
    L = ws.junior_layer
    j = L.junior
    L.take(("tab", "map"))
    _run(drv, 6)
    saves, real = [], ws.editor_app.save_current
    ws.editor_app.save_current = lambda *a, **k: (saves.append(ws.frame_state.frames_drawn), real(*a, **k))[1]
    drawn = ws.frame_state.frames_drawn
    j.did(j.mapview().put(0, 3, 3))
    _run(drv, 2)
    assert not saves and ws.frame_state.frames_drawn == drawn, "the press and its strips, a pass each"
    drv.frame(DT)
    assert not ws.procs.ticking(), "the open game is no playing one, for the collections between edits"
    assert not saves and j._save_owed and j.can_undo() and ws.frame_state.frames_drawn == drawn + 1
    _run(drv, 3)
    assert len(saves) == 1 and not j._save_owed
    x, y, w, h = _box(L, "grid")
    states = [_state(ws)]
    for k in (3, 4):                            # two taps as fast as a finger's
        drv.touch(x + w * k // 8, y + h // 3)
        drv.frame(DT)
        drv.touch_up()
        drv.frame(DT)
        states.append(_state(ws))
    _run(drv, 6)
    assert states[0] != states[1] != states[2] and _state(ws) == states[2]
    for was in states[1::-1]:
        j.undo()
        _run(drv, 3)
        assert _state(ws) == was


def test_an_edits_picture_is_whole_when_it_comes(small, monkeypatch):
    """The passes of an edit's press and strips leave the screen as it was,
    and the next one's picture is all of the edit."""
    ws, drv = small
    L = ws.junior_layer
    j = L.junior
    hold_ticks(monkeypatch, [ticks._ticks_ms()])
    screen = lambda: bytes(ws.sys_canvas.to_rgb888())
    ws.pointer.visible = False
    # the first of them lights Undo in the bar
    for tab, edit in (("map", lambda: j.did(j.mapview().put(1, 3, 3))),
                      ("rules", lambda: j.edit(R.add_rule, j._page(), "press:b")),
                      ("rules", lambda: j.edit(R.remove_rule, j._page(), 0)),
                      ("rules", lambda: j.edit(R.add_action, j._page(), 0, "jump"))):
        L.take(("tab", tab))
        _run(drv, 12)
        was = screen()
        edit()
        for _ in range(2):
            drv.frame(DT)
            assert screen() == was
        drv.frame(DT)
        got = screen()
        _run(drv, 6)
        assert got == screen() != was, "nothing of the edit came later"


def test_a_level_played_again_is_nothing_to_undo(small):
    ws, drv = small
    j = ws.junior_layer.junior
    _run(drv, 12)
    j.play_level(0)
    assert not j.can_undo()
    drv.frame(DT)
    assert not j.can_undo()
    j.edit(R.add_rule, j._page(), "press:b")
    assert j.can_undo()


def test_junior_draws_in_the_same_context_at_each_visit(small):
    ws, drv = small
    first = ws.junior_layer._host
    for _ in range(2):
        ws.home.go_home()
        _run(drv)
        ws.open_in_editor([c for c in ws.carts.all if c.get("title") == "Moy's Jump"][0])
        _run(drv, 4)
        L = ws.junior_layer
        assert L._host is first and L._host.ctx is first.ctx and _box(L, "who") is not None


def test_a_strip_scrolled_away_takes_no_tap_over_the_bar(small):
    ws, drv = small
    L, j = _long(ws, drv)
    x, y, w, h = _box(L, "r0/strip")
    top = _box(L, "who")
    assert y < top[1] + top[3], "the first rule is scrolled away"
    assert all(L.page._x.hit("r%d/strip" % i, 60, 5) is None for i in range(len(j.strips())))
    L.take(("tab", "paint"))
    _run(drv)
    L.take(("tab", "rules"))
    _run(drv, 4)
    _button(ws, drv, "moy" if L.tall else "tab_rules")
    assert j.pick is None and j.tab == "rules"


def test_right_past_the_last_pill_goes_on_to_the_solid_switch(wide):
    ws, drv = wide
    L = ws.junior_layer
    L.take(("page", "coin"))
    _run(drv)
    L.run("focus_to", "who")
    _run(drv)
    for _ in range(12):
        _keys(drv, "right")
        if L.page._focus_key() != "who":
            break
    assert L.page._focus_key() == "solid_on"


def test_a_tap_closes_the_banner_it_went_down_on_and_no_other(small):
    ws, drv = small
    L = ws.junior_layer
    L.junior.hints.card = True
    ws.mark_dirty()
    _run(drv)
    assert L._says[0] == "card"
    x, y, w, h = L.rect_of("say")
    _tap(ws, drv, x + w // 2, y + h // 2)
    assert L._says is not None and L._says[0] != "card", "the one after it shows"


def test_a_tap_beside_the_cards_closes_the_picker_and_a_drag_there_does_not(small):
    ws, drv = small
    L = ws.junior_layer
    i = len(L.junior.strips()) - 1

    def gap():
        """The empty place after the last card, 0 to 10 in rows of six."""
        x, y, w, h = _box(L, "p10/take")
        return x + w + w // 2, y + h // 2
    L.take(("tile", i, 0))
    _run(drv)
    x, y = gap()
    drv.touch(x, y)
    drv.frame(DT)
    drv.touch_drag(x, y - 30)
    drv.frame(DT)
    drv.touch_up()
    _run(drv)
    assert L.junior.pick is not None
    L.back()
    L.take(("tile", i, 0))
    _run(drv)
    _tap(ws, drv, *gap())
    assert L.junior.pick is None
    L.sheet("more")
    _run(drv)
    b = _box(L, "grow")
    _tap(ws, drv, b[0] - 3, b[1] + b[3] // 2)
    assert L.sheet_ is None


def test_a_card_is_drawn_again_once_what_it_shows_moved(small):
    """A sound picked lights its card and puts the last one out."""
    ws, drv = small
    L = ws.junior_layer
    j = L.junior
    L.take(("page", "coin"))
    _run(drv)
    puts = []
    put = L._put
    L._put = lambda key, sig, *a, **kw: (puts.append((key, sig)), put(key, sig, *a, **kw))[1]
    try:
        L.take(("add", 0, -1))
        _run(drv)
        coin = dict(puts)
        L.back()
        L.take(("page", "level"))
        _run(drv)
        del puts[:]
        i = len(j.strips())
        L.take(("rule", -1, -1))
        L.take(("pick", "start"))
        L.take(("add", i, -1))
        _run(drv)
    finally:
        del L._put
    level = dict(puts)
    assert "t0" in coin and "t0" in level and coin["t0"] != level["t0"]


def test_undo_with_a_picker_open_on_the_rule_it_takes_away(wide):
    ws, drv = wide
    L = ws.junior_layer
    n = len(L.junior.strips())
    L.take(("rule", -1, -1))
    L.take(("pick", "press:a"))
    L.take(("add", n, -1))
    _run(drv)
    L.junior.keys = True
    L.take(("undo", False))
    _run(drv)
    assert len(L.junior.strips()) == n and L.junior.pick is None
    assert L._focus() == "new"


def test_the_words_leave_the_new_rule_strip_unslid(small):
    ws, drv = small
    L = ws.junior_layer
    L.words()
    _run(drv)
    assert L.junior._pans["new"].content == 0


def test_a_resting_finger_and_a_banner_that_pulses_draw_no_frame_of_their_own(small):
    ws, drv = small
    L = ws.junior_layer
    while L._says is not None:
        L.shut(L._says)
        _run(drv)
    _run(drv, 40)
    n = [0]
    draw = L.draw
    L.draw = lambda dt: (n.__setitem__(0, n[0] + 1), draw(dt))[1]
    try:
        x, y, w, h = _box(L, "who")
        drv.touch(x + 10, y + 10)
        drv._src.pointer_buttons = 0        # a touchscreen's press, as a board has it, no mouse's
        _run(drv, 4)
        n[0] = 0
        _run(drv, 20)
        assert n[0] <= 1, n[0]
        drv.touch_up()
        _run(drv, 4)
        L.junior.hints.free = lambda: True
        L.junior.hints.current = lambda: None
        L._shut = None
        ws.mark_dirty()
        _run(drv, 6)
        assert L._says == ("free", None)
        n[0] = 0
        _run(drv, 30)
        assert n[0] <= 3, n[0]
    finally:
        del L.draw


# -- Music ------------------------------------------------------------------------------

def _music(ws, drv):
    L = ws.junior_layer
    L.take(("tab", "music"))
    _run(drv)
    while L._says is not None:
        L.shut(L._says)
        _run(drv)
    return L, L.junior.musicview()


def _beat(ws, drv, row, b):
    """A tap on beat `b`'s chord (`row` 0) or drum (1)."""
    L = ws.junior_layer
    x, y, w, h = L.rect_of("beats")
    x0, pitch, bh, gap, dh, top = L._beat_rects(w, h)
    _tap(ws, drv, x + x0 + b * pitch + pitch // 2, y + (top + bh + gap + dh // 2 if row else top + bh // 2))


def test_a_song_is_made_by_touch(small):
    ws, drv = small
    L, m = _music(ws, drv)
    was = m.song()
    _button(ws, drv, "do/chord 3")
    _beat(ws, drv, 0, 0)
    _beat(ws, drv, 1, 7)
    song = m.song()
    assert song["chords"][0] == 3 and song["drums"][7] == (was["drums"][7] + 1) % 3
    _button(ws, drv, "do/inst 2")
    _button(ws, drv, "do/drums")
    song = m.song()
    assert song["wave"] == 1 and not song["on"]
    _button(ws, drv, "undo")
    assert m.song()["on"]


def test_hear_plays_and_draws_a_frame_a_beat(small):
    ws, drv = small
    L, m = _music(ws, drv)
    _button(ws, drv, "do/hear")
    assert m.heard
    n = [0]
    draw = L.draw
    L.draw = lambda dt: (n.__setitem__(0, n[0] + 1), draw(dt))[1]
    try:
        _run(drv, 20)
    finally:
        del L.draw
    assert n[0] <= 4, n[0]
    _button(ws, drv, "do/hear")
    assert not m.heard


def test_the_music_starts_with_the_level_and_no_longer(small):
    ws, drv = small
    L, m = _music(ws, drv)
    had = m._rule() is not None
    _button(ws, drv, "do/mrule")
    assert (m._rule() is not None) != had
    _button(ws, drv, "do/mrule")
    assert (m._rule() is not None) == had


def test_the_keys_walk_the_song_and_h_hears_it(wide):
    ws, drv = wide
    L, m = _music(ws, drv)
    L.run("focus_to", "beats")
    _run(drv)
    L.junior.keys = True
    _keys(drv, "right", "right", "right", "a")
    b = L._beat[1]
    assert L._beat[0] == 0 and b >= 2 and m.song()["chords"][b] == m.chord
    was = m.song()["drums"][b]
    _keys(drv, "down", "a")
    assert m.song()["drums"][b] == (was + 1) % 3
    _keys(drv, "down")
    assert L.page._focus_key() != "beats"
    drv.type_char(ord("h"))
    _run(drv)
    assert m.heard
    drv.type_char(ord("h"))
    _run(drv)
    assert not m.heard
    _keys(drv, "b")
    assert L.page._focus_key() == "tab_music"


def test_the_sounds_picker_opens_on_its_sound_and_records(small, monkeypatch):
    ws, drv = small
    import clip_record
    monkeypatch.setattr(clip_record, "can_record", lambda: True)
    L = ws.junior_layer
    j = L.junior
    L.take(("add", 0, -1))
    L.take(("pick", "sfx"))
    k = [R.action_of(j.program(), b) for b in j.strips()[0].acts].index("sfx")
    L.take(("tile", 0, k))
    L.take(("ready", 3))
    L.take(("tile", 0, k))
    _run(drv)
    assert j.pick["kind"] == "snd" and L._current(j, j.pick) == ("ready", 3)
    _button(ws, drv, "do/rec")
    assert j.musicview().recorder is not None and _box(L, "do/rgo") is not None
    L.back()
    _run(drv)
    assert j.musicview().recorder is None and j.pick["kind"] == "snd", "back to the sounds"


# -- the smallest touch targets (docs/media/junior_small_2026-12.md, section 6.1) ------

def test_the_bars_buttons_and_the_groups_are_as_tall_as_the_design_has_them(wide):
    ws, drv = wide
    L = ws.junior_layer
    assert all(_box(L, k)[3] >= 38 for k in ("tab_rules", "play", "more"))
    assert _box(L, "who")[3] >= 36
    L.take(("add", 0, -1))
    _run(drv)
    ids = [k for k in L.page.stop_kinds() if k.startswith("group")]
    assert ids and all(_box(L, k)[3] >= 36 for k in ids)


def test_the_level_keeps_six_rows_and_moys_hint_waits_while_the_keys_are_on_it(wide):
    ws, drv = wide
    L = ws.junior_layer
    L.take(("tab", "map"))
    _run(drv)
    m = L.junior.mapview()
    assert L._says is not None and L.rect_of("say_top") is not None and m._geo[3] >= 6
    L.run("focus_to", "grid")
    _keys(drv, "right")
    assert L._says is not None and L.rect_of("say_top") is None, "it waits behind Moy's button"
    assert _box(L, "moy") is not None and m._geo[3] >= 6
    drv.hold("y", True, "pad")
    _run(drv)
    drv.hold("y", False, "pad")
    _run(drv)
    assert L.junior.tab == "rules" and L.rect_of("say") is not None, "Moy points where his hint is"


# -- Play and back ------------------------------------------------------------------------

def _play(ws, drv, touch=False):
    """Junior's Play from Level 2, by touch alone or by keys."""
    L = ws.junior_layer
    if touch:
        ws.use_inputs([("touch", "touch"), ("ble", "keys")])
        ws.tpad.keys_seen = False
        ws.input_used("touch")
    L.take(("play",))
    _run(drv, 6)
    assert ws.screen == "desktop" and ws.ns["level"] == 1
    return ws.editor_app.way()


def _apart(rects):
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert (a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0]
                    or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1]), (a, b)


def test_a_finger_plays_and_goes_back_by_the_pads_buttons(small):
    ws, drv = small
    way = _play(ws, drv, touch=True)
    tp = ws.tpad
    gc, (ox, oy, k) = ws.run.canvas, ws.wm.viewport()
    assert tp.shows() and tp.way is way
    assert k == (1 if ws.sys_canvas.h == 240 else 2)
    w, h = ws.sys_canvas.w, ws.sys_canvas.h
    rects = [(ox, oy, gc.w * k, gc.h * k), tp._back, tp._moy, tp.a, tp.b,
             (tp.cx - tp.ring, tp.cy - tp.ring, 2 * tp.ring, 2 * tp.ring)]
    _apart(rects)
    for x, y, rw, rh in rects:
        assert x >= 0 and y >= 0 and x + rw <= w and y + rh <= h
    assert min(tp._back[2:]) >= 34 and min(tp._moy[2:]) >= 34
    _tap(ws, drv, tp._back[0] + 20, tp._back[1] + 10)
    assert ws.screen == "menu" and ws.editor_app.junior and ws.junior_layer.junior.level == 1


def test_moy_on_the_pad_goes_back_on_what_he_means(small):
    ws, drv = small
    _play(ws, drv, touch=True)
    j = ws.junior_layer.junior
    j.hints._show("level", 2)
    _run(drv)
    _tap(ws, drv, ws.tpad._moy[0] + 20, ws.tpad._moy[1] + 10)
    assert ws.screen == "menu" and j.hints.current() == ("level", 1, 2) and j.tab == "rules"


def test_a_key_gives_the_game_its_glass_and_a_touch_the_pad(wide):
    ws, drv = wide
    ws.junior_layer.junior.play_level(1)
    _play(ws, drv, touch=True)
    assert ws.wm.viewport() == (80, 4, 1)
    drv.hold("left", True, source="ble")
    _run(drv)
    drv.hold("left", False, source="ble")
    _run(drv)
    assert ws.wm.viewport() == (0, 0, 2) and not ws.tpad.shows()
    ws.input_used("touch")
    _run(drv)
    assert ws.wm.viewport() == (80, 4, 1) and ws.tpad.shows()


def test_the_key_back_is_told_and_stays_with_moys_hint(small):
    ws, drv = small
    _play(ws, drv)
    assert ws.notice_up == ("Esc", "", "key_back")
    j = ws.junior_layer.junior
    j.hints._show("level", 2)
    _run(drv)
    assert ws.notice_up == ("Esc", "", "key_moy")
    ws.system_key()
    _run(drv)
    assert ws.pause.open and ws.notice_up is None, "not over the card"
    ws.system_key()
    _run(drv)
    assert ws.notice_up == ("Esc", "", "key_moy")
    drv.press("stop")
    _run(drv, 4)
    assert ws.screen == "menu" and ws.notice_up is None


def test_the_notice_names_the_input_in_use(wide):
    ws, drv = wide
    ws.use_inputs([("k", "tdeck"), ("g", "pad")])
    ws.input_used("k")
    _play(ws, drv)
    assert ws.notice_up == ("Mic", "", "key_pause")
    ws.junior_layer.junior.hints._show("level", 2)
    _run(drv)
    ws.input_used("g")
    _run(drv)
    assert ws.notice_up == ("Start", "", "key_moy")


def test_select_and_start_play_and_come_back(tmp_path):
    ws, drv = _open(tmp_path, WIDE)
    for want in ("desktop", "menu", "desktop"):
        drv.hold("select", True, "pad")
        _run(drv)
        drv.hold("start", True, "pad")
        _run(drv)
        drv.hold("start", False, "pad")
        drv.hold("select", False, "pad")
        _run(drv, 4)
        assert ws.screen == want and not ws.pause.open and not ws.sysmenu.open


def test_the_pause_cards_first_press_fixes_moys_jump_in_junior(tmp_path):
    ws, drv = _open(tmp_path, WIDE)
    ws.home.go_home()
    _run(drv)
    jump = ws.home.starter()
    ws.open(jump)
    _run(drv, 4)
    ws.ns["level"] = 1
    ws.system_key()
    _run(drv, 4)
    assert ws.pause.rows == ("Fix in Junior", "Resume", "Restart", "Quit")
    x, y, w, h = ws.pause._page.rect_of("pics")
    assert y >= ws.layout.cy and y + h <= ws.sys_canvas.h
    drv.hold("a", True, "pad")
    _run(drv)
    drv.hold("a", False, "pad")
    _run(drv, 8)
    j = ws.junior_layer.junior
    assert ws.screen == "menu" and ws.editor_app.junior and ws.cart["path"] != jump["path"]
    assert j.level == 1 and j.hints.current() == ("level", 1, 2) and j.tab == "rules"


def test_the_pause_cards_home_goes_home_and_its_restart_starts_again(small):
    ws, drv = small
    _play(ws, drv)
    ws.system_key()
    _run(drv, 4)
    _keys(drv, "down", "down", "a")
    assert ws.screen == "desktop" and not ws.pause.open and ws.editor_app.way() is not None
    ws.system_key()
    _run(drv, 4)
    x, y, w, h = ws.pause._page.rect_of("pics")
    _tap(ws, drv, x + w // 2, y + h - 10)
    _run(drv, 4)
    assert ws.screen == "launcher"


def test_another_game_keeps_its_glass_and_its_card(tmp_path):
    ws, drv = _open(tmp_path, WIDE)
    ws.home.go_home()
    _run(drv)
    ws.use_inputs([("touch", "touch"), ("ble", "keys")])
    ws.input_used("touch")
    ws.open([c for c in ws.carts.all if c.get("title") == "Star Catcher"][0])
    _run(drv, 4)
    assert not ws.tpad.halves(ws.tpad.asks())
    ws.system_key()
    _run(drv)
    assert ws.pause.pics is None and "Fix in Junior" not in ws.pause.rows


# -- the button on the ground (runtime/editors/junior_sign.py) ---------------------------

def _tile14(ws, sheet="play_sheet"):
    sh = getattr(ws.run.project, sheet)
    return bytes(sh.tget(14, k % 8, k // 8) for k in range(64))


@pytest.mark.parametrize("kind, letter", [("tdeck", "L"), ("keys", "Z"), ("pad", "A"), ("touch", "A")])
def test_the_ground_button_wears_the_inputs_own_name(wide, kind, letter):
    import junior_sign
    ws, drv = wide
    ws.use_inputs([("x", kind)])
    ws.input_used("x")
    _play(ws, drv)
    assert _tile14(ws) == junior_sign.face(letter)
    # the run's own picture of it: the game's stays, and owes no save
    assert _tile14(ws, "sheet") == junior_sign.face("A")
    assert not ws.run.project.sheet.dirty


def test_a_ground_button_the_child_painted_stays_as_painted(wide):
    ws, drv = wide
    ws.use_inputs([("x", "tdeck")])
    ws.input_used("x")
    ws.run.project.sheet.tset(14, 0, 0, 3)
    was = _tile14(ws, "sheet")
    _play(ws, drv)
    assert _tile14(ws) == _tile14(ws, "sheet") == was


def test_the_buttons_letter_is_never_saved_and_a_stroke_reaches_the_next_play(wide, tmp_path):
    """The letter is the run's; what the child paints beside it is saved
    without it, and a Play from the full Editor's Paint shows the stroke."""
    import junior_sign
    from runtime import moy_carts
    from runtime.editors_sheet import SpriteSheet
    ws, drv = wide
    path = ws.cart["path"]
    ws.use_inputs([("x", "tdeck")])
    ws.input_used("x")
    _play(ws, drv)
    assert _tile14(ws) == junior_sign.face("L")
    ws.editor_app.junior_full_back()
    _run(drv)
    ws.run.project.sheet.tset(3, 1, 1, 9)
    ws.editor_app.leave_junior(tab="paint")
    _run(drv)
    ws.text.leave_menu()
    _run(drv)
    assert ws.run.project.play_sheet.tget(3, 1, 1) == 9 and _tile14(ws) == junior_sign.face("L")
    ws.home.go_home()
    _run(drv)
    saved = SpriteSheet.from_hex(moy_carts.load_sprites(path))
    assert saved.tget(3, 1, 1) == 9
    assert bytes(saved.tget(14, k % 8, k // 8) for k in range(64)) == junior_sign.face("A")


def test_play_from_paint_starts_a_game_that_ended_with_nothing_painted(wide):
    """Junior's Back ends the run: the next Play starts one, painted or not."""
    ws, drv = wide
    _play(ws, drv)
    ws.editor_app.junior_full_back()
    _run(drv)
    assert ws.run.player.update is None
    ws.editor_app.leave_junior(tab="paint")
    _run(drv)
    ws.text.leave_menu()
    _run(drv)
    assert ws.run.player.update is not None and ws.run.player.cart_error is None


@pytest.mark.parametrize("sheet", ["levels", "pics"])
def test_a_sheet_scrolled_puts_nothing_new(small, sheet):
    """A drag down a sheet's cards moves the last frame: no picture is
    drawn again and no state of the page moves, so the engine's fast frames
    are allowed (`PageHost.OWN_GROUND`)."""
    ws, drv = small
    L, _m = _map(ws, drv)
    L.take((sheet,))
    _run(drv, 20)
    assert not L.page.bare and L._shown is not None
    was = (L._shown, L._puts, L._ver)
    x, y, w, h = L.page._ui.box("tiles")
    drv.touch(x + w // 2, y + h - 10)
    for k in range(12):
        drv.frame(DT)
        drv.touch_drag(x + w // 2, y + h - 10 - 8 * k)
    assert L._shown is was[0] and (L._puts, L._ver) == was[1:]
    drv.touch_up()
    _run(drv, 20)


def test_a_scrolls_frames_ask_nothing_and_the_frame_after_asks(wide):
    ws, drv = wide
    L, _m = _map(ws, drv)
    L.take(("levels",))
    _run(drv, 20)
    n, sync = [], L._sync
    L._sync = lambda: (n.append(1), sync())
    x, y, w, h = L.page._ui.box("tiles")
    drv.touch(x + w // 2, y + h - 10)
    drv.frame(DT)
    asked = []
    for k in range(12):
        del n[:]
        drv.touch_drag(x + w // 2, y + h - 14 - 6 * k)
        drv.frame(DT)
        if L._host.moved:
            asked.append(len(n))
    assert len(asked) > 5 and not any(asked), "a frame that moves the cards asks nothing: %r" % asked
    del n[:]
    drv.touch_up()
    _run(drv, 40)
    assert n, "the frame after the scroll asks"
    L.take(("level", 1))
    _run(drv)
    assert L.junior.level == 1 and L.junior.pick is None


def test_a_keys_glide_asks_once_and_back_during_it_is_heard(wide):
    ws, drv = wide
    L, _m = _map(ws, drv)
    L.take(("levels",))
    _run(drv, 20)
    _keys(drv, "down")
    _run(drv, 20)
    n, sync = [], L._sync
    L._sync = lambda: (n.append(1), sync())
    drv.press("down")
    moved = 0
    for _k in range(20):
        drv.frame(DT)
        moved += L._host.moved and L.page._ui.box("p7/take") is not None
    assert moved > 6 and len(n) <= 3, "a glide's frames ask nothing: %d of %d" % (len(n), moved)
    drv.press("up")
    drv.frame(DT)
    drv.frame(DT)
    drv.press("b")
    drv.frame(DT)
    drv.frame(DT)
    assert L.junior.pick is None and L._shown[6] == ("view", "map"), "back is shown at once"


def test_a_keys_step_to_another_strip_is_drawn(wide):
    """The mark is on the strip the keys came to with no other frame."""
    ws, drv = wide
    L = ws.junior_layer
    seen, draw = [], L.draw_strip
    L.draw_strip = lambda cv, x, y, w, h, rid, ver: (seen.append((L._focus(), dict(L._at))), draw(cv, x, y, w, h, rid, ver))
    for key in ("down", "down", "right", "down", "up"):
        drv.press(key)
        for _k in range(12):
            drv.frame(DT)
        assert seen[-1] == (L._focus(), dict(L._at)), key


# -- Aa ---------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["touch", "tdeck", "pad", "keys"])
def test_every_page_and_sheet_says_its_words(small, kind):
    ws, drv = small
    L = ws.junior_layer
    j = L.junior
    ws.use_inputs([("x", kind)])
    ws.input_used("x")
    L.words()
    var = R.counters(j.program())[0]["p"]["var"]
    seen = {}
    for page, sheets in (
            ("rules", [("rule", -1, -1), ("tile", 0, -1), ("add", 0, -1), ("tile", 0, 0),
                       ("cnew",), ("counter", var)]),
            ("paint", [("pics",)]), ("map", [("pics",), ("levels",)]), ("music", [])):
        L.take(("tab", page))
        _run(drv)
        for t in sheets:
            L.take(t)
            for g in range(max(1, L._n)):
                L.group_to(g)
                _run(drv)
                seen.update(zip(L._targets, [L._word(q) if q[0] not in ("num", "cpicked") else "-" for q in L._targets]))
            j.pick = None
            _run(drv)
    j.pick = {"kind": "move", "key": "coin", "strip": -1, "tile": -1}
    ws.mark_dirty()
    _run(drv)
    assert all(type(w) is str and w for w in seen.values()), seen
    assert seen[("level", 0)] == "level 1"
    assert seen[("pick", "press:a")] == {"touch": "A", "tdeck": "L", "pad": "A", "keys": "Z"}[kind] + " pressed"


def test_words_cut_no_stamp_and_leave_the_song_its_room(small):
    ws, drv = small
    L = ws.junior_layer
    rects = {}
    for words in (False, True):
        for page in ("paint", "map"):
            L.take(("tab", page))
            _run(drv)
            box = _box(L, "tray")
            if box is not None:
                rects.setdefault(page, []).append((box[3], L._laid(L.junior, "tray", box[2])[0]))
        L.take(("tab", "music"))
        L.junior.hints.card = True
        _run(drv)
        w, h = _box(L, "beats")[2:]
        assert L._beat_rects(w, h)[2] >= 24, "a beat's chord has its height"
        L.words()
    assert rects and all(a == b for a, b in rects.values())


def test_a_star_just_won_is_on_its_levels_card(small):
    ws, drv = small
    L = ws.junior_layer
    j = L.junior
    n = [k for k in range(4) if j.hints.earns(k) and k not in j.hints.stars()][0]
    faces = []
    for _k in range(2):
        L.take(("levels",))
        _run(drv, 6)
        faces.append(L._sigs["t%d" % L._targets.index(("level", n))])
        L.back()
        _run(drv)
        j.hints.star(n)
    assert faces[0] != faces[1]


# -- out of Junior, and back ------------------------------------------------------------

def _zone(ws, drv, name):
    """A tap on the bar's `name`."""
    bl = ws.bar_layer
    bar = bl.cell("menu", "zone")[0]
    zone = bl.lent_zone("menu", bar)
    r = [r for t, _g, r in ws.editor_app.zone_cells(zone) if t == name][0]
    _tap(ws, drv, bar[1][0] + r[0] + r[2] // 2, bar[1][1] + r[1] + r[3] // 2)


@pytest.mark.parametrize("how", ["grow", "music"])
@pytest.mark.parametrize("by", ["bar", "config"])
def test_the_full_editor_has_a_way_back_to_junior(small, how, by):
    from runtime import moy_carts
    ws, drv = small
    app, L, path = ws.editor_app, ws.junior_layer, ws.cart["path"]
    if how == "grow":
        L.grow()
    else:
        L.take(("tab_full", "music"))
    _run(drv)
    assert not app.junior and app.tab == ("blocks" if how == "grow" else "music")
    if by == "bar":
        _zone(ws, drv, "to_junior")
    else:
        _zone(ws, drv, "cards")                 # Config, on a game with no cards of its own
        x, y, w, h = ws.cards_layer.page._ui.box("to_junior")
        _tap(ws, drv, x + w // 2, y + h // 2)
    assert app.junior and ws.content_layer() is L and moy_carts.editor_of(path) == "junior"


def test_a_grown_game_opens_with_its_way_back_after_a_restart(small, tmp_path):
    ws, drv = small
    path, size = ws.cart["path"], (ws.sys_canvas.w, ws.sys_canvas.h)
    ws.junior_layer.grow()
    ws.home.go_home()
    _run(drv)
    ws, drv = _open(tmp_path, size)
    assert not ws.editor_app.junior and ws.cart["path"] == path
    _zone(ws, drv, "to_junior")
    assert ws.editor_app.junior and ws.cart["path"] == path


def test_a_block_junior_has_no_tile_for_is_shown_where_the_way_back_is_asked(wide):
    ws, drv = wide
    ws.junior_layer.grow()
    ws.home.go_home()
    path = [c for c in ws.carts.all if c.get("title") == "Moy's Jump"][0]["path"]
    ws.open_in_editor([c for c in ws.carts.all if c["path"] == path][0])
    _run(drv)
    app = ws.editor_app
    app.set_tab("blocks")
    be = ws.block_ui.blocks_ed
    loop = {"t": "repeat", "p": {"times": 3}, "c": []}
    be._record()
    R.strips(be.program, "coin")[0].where.append(loop)
    be.reflow()
    app._full.discard(path)
    _run(drv)
    _zone(ws, drv, "to_junior")
    assert not app.junior and be.selected_block() is loop
    assert ws.notice_up[0] == "Back to Junior is off" and "no tile in Junior" in ws.notice_up[1]


def test_a_game_never_in_junior_has_no_way_back_on_the_bar(wide):
    ws, drv = wide
    ws.open_in_editor([c for c in ws.carts.all if c.get("title") == "Star Catcher"][0])
    _run(drv)
    assert not ws.editor_app.junior
    with pytest.raises(IndexError):
        _zone(ws, drv, "to_junior")


@pytest.mark.parametrize("how", ["home", "grow", "play", "tab", "full"])
@pytest.mark.parametrize("what", ["song", "take"])
def test_junior_goes_quiet_whichever_way_it_is_left(small, monkeypatch, how, what):
    import audio_session
    import clip_record
    monkeypatch.setattr(clip_record, "can_record", lambda: True)
    ws, drv = small
    L = ws.junior_layer
    m = L.junior.musicview()
    L.take(("tab", "music"))
    _run(drv)
    if what == "song":
        L.take(("hear",))
        _run(drv)
        a = m._aud
        assert a.is_active() and audio_session.native().focused() == a.h
        h = a.h
    else:
        m.rec_open()
        assert m.recorder is not None
    {"home": L.leave, "grow": L.grow, "play": lambda: L.take(("play",)),
     "tab": lambda: L.take(("tab", "map")), "full": lambda: L.take(("tab_full", "music"))}[how]()
    _run(drv, 10)
    assert m._aud is None and not m.heard and m.recorder is None and m._wake is None
    if what == "song":
        assert audio_session.native().focused() != h or how == "play"


@pytest.mark.parametrize("was, at", [(0, 2), (2, 0), (2, 1)])
def test_fix_in_junior_opens_the_level_the_run_was_at(small, was, at):
    ws, drv = small
    j = ws.junior_layer.junior
    j.play_level(was)
    path = ws.cart["path"]
    ws.home.go_home()
    _run(drv)
    ws.open([c for c in ws.carts.all if c["path"] == path][0])
    _run(drv, 4)
    ws.ns["level"] = at
    ws.home.fix_in_junior()
    _run(drv, 4)
    j = ws.junior_layer.junior
    assert ws.editor_app.junior and j.level == at


def test_fix_in_junior_from_juniors_own_play_hints_as_from_any_other(small):
    ws, drv = small
    j = ws.junior_layer.junior
    told = []
    j.hints.stuck = lambda: told.append(j.level)
    _play(ws, drv)
    ws.ns["level"] = 2
    _run(drv)
    ws.home.fix_in_junior()
    _run(drv, 4)
    assert ws.junior_layer.junior is j and j.level == 2 and told == [2]


# -- saved, and opened again ------------------------------------------------------------

def _files(path):
    from pathlib import Path
    top = Path(path)
    return {str(p.relative_to(top)): p.read_bytes() for p in sorted(top.rglob("*"))
            if p.is_file() and not p.name.startswith(".")}


def _edits(ws, drv):
    """An edit on each page."""
    L = ws.junior_layer
    j = L.junior
    L.take(("tab", "rules"))
    j.pick = {"kind": "add", "strip": 0, "tile": -1}
    L.take(("pick", "jump"))
    L.take(("tab", "map"))
    j.did(j.mapview().put(0, 3, 3))
    L.take(("tab", "paint"))
    _run(drv)
    x, y, w, h = _box(L, "grid")
    _tap(ws, drv, x + w // 2 - 3, y + h // 2 - 3)
    L.take(("tab", "music"))
    _run(drv)
    L.take(("drum", 1))
    _run(drv)


def _state(ws):
    p, j = ws.run.project, ws.junior_layer.junior
    return (_rules(ws, "moy"), bytes(p.tilemap.cells), bytes(p.sheet.pix), bytes(p.flags),
            repr(j.musicview().song()), [p.scenes.raw(n) for n in p.scenes.names])


def _pressing(ws, drv, how):
    """A press by each way in: a key, a pad's or a page's button, a typed
    letter, the ball's click, a finger."""
    if how in ("pad", "web"):
        drv.hold("left", True, how)
        drv.frame(DT)
        drv.hold("left", False, how)
    elif how == "typed":
        drv.type_char(ord("k"))
    elif how == "ball":
        drv.ball_click()
        drv.frame(DT)               # Enter's, from the next merge
    else:
        drv.press("left")
    drv.frame(DT)


@pytest.mark.parametrize("how", ["key", "pad", "web", "typed", "ball", "tap"])
@pytest.mark.parametrize("passes", [0, 1, 2, 3, 4, 5])
def test_an_edit_right_after_another_is_a_step_of_its_own(tmp_path, how, passes):
    ws, drv = _open(tmp_path, WIDE)
    L = ws.junior_layer
    j = L.junior
    L.take(("tab", "paint" if how == "tap" else "rules"))
    _run(drv, 8)
    was = _state(ws)
    j.did(j.mapview().put(0, 3, 3))
    _run(drv, passes)
    if how == "tap":
        x, y, w, h = _box(L, "grid")
        _tap(ws, drv, x + w // 2 - 3, y + h // 2 - 3)
    else:
        real, i = L.handle_input, ws.input

        def edits(k):
            if i.any_pressed() or i.typed:
                L.handle_input = real
                j.did(j.mapview().put(0, 5, 3))
            return real(k)
        L.handle_input = edits
        _pressing(ws, drv, how)
        assert L.handle_input is real, "the press came to the page"
    _run(drv, 8)
    steps = 0
    while j.undo():
        steps += 1
        _run(drv, 6)
    assert steps == 2 and _state(ws) == was


@pytest.mark.parametrize("how", ["typed", "tap"])
@pytest.mark.parametrize("passes", [0, 1, 2, 3, 4, 5])
def test_undo_right_after_an_edit_takes_that_edit_alone(tmp_path, how, passes):
    ws, drv = _open(tmp_path, WIDE)
    L = ws.junior_layer
    j = L.junior
    L.take(("tab", "map"))
    _run(drv, 8)
    j.did(j.mapview().put(0, 3, 3))
    _run(drv, 8)
    one = _state(ws)
    j.did(j.mapview().put(0, 5, 3))
    _run(drv, passes)
    if how == "tap":
        _button(ws, drv, "undo")
    else:
        drv.type_char(ord("z"))
    _run(drv, 8)
    assert _state(ws) == one and j.can_undo() and j.can_undo(True)


def test_what_each_page_changed_is_there_after_a_restart(small, tmp_path):
    ws, drv = small
    path, size = ws.cart["path"], (ws.sys_canvas.w, ws.sys_canvas.h)
    was = _state(ws)
    _edits(ws, drv)
    now = _state(ws)
    assert [k for k in range(6) if was[k] == now[k]] in ([3], [3, 5], [3, 1]), "each page changed something"
    ws.home.go_home()
    _run(drv)
    ws, drv = _open(tmp_path, size)
    ws.open_in_editor([c for c in ws.carts.all if c["path"] == path][0])
    _run(drv, 4)
    assert _state(ws) == now


def test_undo_goes_back_to_the_first_day_after_the_console_was_off(tmp_path):
    ws, drv = _open(tmp_path, WIDE)
    path = ws.cart["path"]
    was = _state(ws)
    _edits(ws, drv)
    now = _state(ws)
    ws.home.go_home()
    _run(drv)
    ws, drv = _open(tmp_path, WIDE)                 # another console over the same store
    ws.open_in_editor([c for c in ws.carts.all if c["path"] == path][0])
    _run(drv, 4)
    j = ws.junior_layer.junior
    assert j.can_undo() and not j.can_undo(True)
    steps = 0
    while j.undo():
        steps += 1
        _run(drv)
    assert steps == 3 and _state(ws) == was and not j.can_undo()
    while j.undo(True):
        steps -= 1
        _run(drv)
    assert not steps and _state(ws) == now and not j.can_undo(True)


def test_a_game_opened_over_another_starts_with_no_step_of_it(small):
    ws, drv = small
    _edits(ws, drv)
    assert ws.junior_layer.junior.can_undo()
    ws.home.new_kind("junior")
    _run(drv, 6)
    j = ws.junior_layer.junior
    assert not j.can_undo() and not j.can_undo(True) and j.pick is None
    was = _files(ws.cart["path"])
    j.undo()
    _run(drv)
    assert _files(ws.cart["path"]) == was


def test_a_game_that_is_only_to_look_at_opens_in_the_full_editor(small):
    """The full Editor takes an edit of it back (test_look_inside.py); Junior would keep it on show."""
    ws, drv = small
    path = ws.cart["path"]
    ws.home.go_home()
    _run(drv)
    ws.open_in_editor([c for c in ws.carts.all if c["path"] == path][0], True)
    _run(drv, 4)
    assert ws.run.project.read_only and not ws.editor_app.junior
    assert not ws.editor_app.junior_band_shown()


def _cut_rules(ws, drv, j):
    j.pick = {"kind": "add", "strip": 0, "tile": -1}
    ws.junior_layer.take(("pick", "jump"))


@pytest.mark.parametrize("edit", [
    _cut_rules, lambda ws, drv, j: j.did(j.mapview().add_level()), lambda ws, drv, j: j.solid("coin"),
    lambda ws, drv, j: j.musicview().tap(("drum", 1))], ids=["rules", "level", "solid", "music"])
def test_the_power_gone_between_a_saves_files_leaves_a_game_junior_opens(tmp_path, edit):
    import moy_carts
    import moy_journal

    class Cut(BaseException):
        pass
    k = cut = 0
    while cut == k:                             # each write of the save, then none
        ws, drv = _open(tmp_path / str(k), WIDE)
        write, done = moy_carts._write_atomic, []

        def until(path, *a):
            if len(done) == k:
                raise Cut
            done.append(path)
            return write(path, *a)

        def step(*a):
            if len(done) == k:
                raise Cut
            done.append(a[2])
            return save_step(*a)
        save_step = moy_journal._native.save_step
        with pytest.MonkeyPatch.context() as m:
            m.setattr(moy_carts, "_write_atomic", until)
            m.setattr(moy_journal._native, "save_step", step)
            try:
                edit(ws, drv, ws.junior_layer.junior)
                _run(drv)
                ws.home.go_home()
            except Cut:
                cut += 1
        ws, drv = _open(tmp_path / str(k), WIDE)
        assert ws.editor_app.junior and not ws.cart.get("graduated") and not ws.cart_error, done
        k += 1
    assert k > 1


@pytest.mark.parametrize("own", [True, False], ids=["juniors_play", "home"])
def test_see_why_shows_the_code_of_a_game_that_opens_in_junior(small, own):
    ws, drv = small
    path = ws.cart["path"]
    if own:
        ws.junior_layer.take(("play",))
    else:
        ws.home.go_home()
        _run(drv)
        ws.open([c for c in ws.carts.all if c["path"] == path][0])
    _run(drv, 4)
    ws.cart_error, ws.run.player.crash_line = "name 'x' is not defined", 3
    assert ws.crash_to_code()
    _run(drv, 3)
    app = ws.editor_app
    assert ws.menu_view == "code" and not app.junior and ws.editor.row == 2
    assert app.junior_band() == (True, None)
    _zone(ws, drv, "to_junior")             # the first tap puts the popover away
    _zone(ws, drv, "to_junior")
    assert app.junior


def test_an_edit_the_power_cut_from_its_entry_is_taken_back_alone(tmp_path, monkeypatch):
    """The second edit's blocks.json is there and its entry is not, as a reset
    between the two leaves them: Undo takes that edit back, then the first."""
    import json
    from pathlib import Path

    def prog(j):
        return json.dumps({k: v for k, v in j.program().items() if k not in ("made", "owed")}, sort_keys=True)
    ws, drv = _open(tmp_path, WIDE)
    j = ws.junior_layer.junior
    was = prog(j)
    j.edit(R.add_rule, j._page(), "press:b")
    _run(drv, 120)
    path = Path(ws.cart["path"])
    log = (path / "journal" / "journal.jsonl").read_bytes()
    one = prog(j)
    j.edit(R.add_rule, j._page(), "press:x")
    _run(drv, 120)
    assert (path / "journal" / "journal.jsonl").read_bytes() != log
    (path / "journal" / "journal.jsonl").write_bytes(log)
    from runtime import moy_journal
    ran, real = [], moy_journal.journal_follow
    monkeypatch.setattr(moy_journal, "journal_follow", lambda *a: (ran.append(1), real(*a)))
    ws = host_app.build_workstation(str(tmp_path / "carts"), first_variant="dark", pad=True)
    drv = host_app.ConsoleDriver(ws)
    ws.open_in_editor([c for c in ws.carts.all if c.get("path") == str(path)][0])
    assert ran == [1]                   # in the opening, before a page is drawn
    _run(drv, 4)
    j = ws.junior_layer.junior
    for want in (one, was):
        assert j.can_undo() and j.undo()
        _run(drv, 120)
        assert prog(j) == want
    assert not j.can_undo()
    assert ran == [1]
