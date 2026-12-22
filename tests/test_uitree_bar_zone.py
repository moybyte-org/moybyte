"""The seam by which a page's row lent to the shell's bar reaches it
(L10): `BarLayer._zone_owner` answers with the owner's `bar_zone`, and the
zone (uitree_editor.BarZone) replays the lent row, takes its taps through
the engine and moves its generation only when what the row reads moved."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "uitree_fixtures"))

import pytest  # noqa: E402

import uitree_reference as R  # noqa: E402


class _Damage:
    def all(self):
        pass


class _Look:
    """The host's cells, recorded: (what, rect, ...) a draw."""
    zone_gen = 0

    def __init__(self):
        self.drawn = []

    def zone_scale(self):
        return 1

    def tab_pad(self):
        return 3

    def tab_width(self, label, icon, h):
        return 16 + 4 + 6 * len(label) + 6

    def word_width(self, label, icon, h):
        return 16 + 4 + 6 * len(label) + 4

    def draw_tab(self, cv, r, cur, label, icon, labelled, every):
        self.drawn.append(("tab", r, cur, label if labelled else icon))

    def draw_icon(self, cv, r, icon, on, primary, marked=False):
        self.drawn.append(("icon", r, icon, on, marked))

    def draw_word(self, cv, r, label, icon, primary, marked=False):
        self.drawn.append(("word", r, label, marked))

    def draw_text(self, cv, r, text):
        self.drawn.append(("text", r, text))

    def draw_line(self, cv, x, zone):
        self.drawn.append(("line", x))

    def strip_begin(self, cv, strip):
        self.drawn.append(("strip", strip))

    def strip_end(self, cv):
        self.drawn.append(("strip_end",))

    held = None
    pointer = True      # the tap is a pointer's press (False: a key's confirm)

    def hold(self, zone, px, py):
        if self.pointer:
            self.held = zone
        return self.pointer


def _zone():
    """The fixture's page on the C engine (`uit_lent`, `uit_lent_place`)
    and the bar's zone over it."""
    import ui_draw
    import uitree_c
    import uitree_editor
    import uitree_bar_row as F
    page = uitree_c.CEditorPage(F.page, ui_draw.AppHost(), _Damage())
    page.open(hook="none")
    look = _Look()
    return F, page, look, uitree_editor.BarZone(page, look)


def test_the_bar_asks_an_owner_with_a_lent_row_its_zone():
    import bar_layer

    class App:
        zone_gen = 3

    class WS:
        editor_app = App()

    bl = bar_layer.BarLayer.__new__(bar_layer.BarLayer)
    bl.ws = WS()
    assert bl._zone_owner("menu") is WS.editor_app
    z = WS.editor_app.bar_zone = object()
    assert bl._zone_owner("menu") is z


def test_a_wide_zone_shows_the_labels_a_narrow_one_icons():
    _F, _page, look, z = _zone()
    z.draw_zone(None, (0, 0, 400, 20))
    assert [d[0] for d in look.drawn] == ["line", "tab", "tab", "icon", "word"]
    assert [d[3] for d in look.drawn if d[0] == "tab"] == ["One", "Two"]   # three not offered
    assert look.drawn[-1][1][0] + look.drawn[-1][1][2] == 400 - 6          # Play at the right end, END short
    look.drawn = []
    z.draw_zone(None, (0, 0, 140, 20))
    tabs = [d for d in look.drawn if d[0] == "tab"]
    assert [d[3] for d in tabs] == ["One", "code"]                         # the current one named
    assert [d[0] for d in look.drawn][-2:] == ["icon", "icon"]
    look.drawn = []
    z.draw_zone(None, (0, 0, 40, 20))                                      # the least: a tab and the More
    assert look.drawn == [("tab", (0, 0, 20, 20), True, "edit"),
                          ("icon", (20, 0, 20, 20), "more", True, False)]
    assert [c[1] for c in z.folded] == ["tab", "undo", "play"]


def test_a_more_menu_holds_what_the_zone_folded_and_takes_it_as_a_tap_does():
    F, _page, look, z = _zone()
    got = []
    look.open_more = lambda rows, r: got.append((rows, r))
    zone = (0, 0, 40, 20)
    more = z.box("more", None, zone)
    assert z.zone_tap(more[0] + 1, 5, zone)
    rows, r = got[0]
    assert r == more and [w for w, _i, _t in rows] == ["Two", "Undo", "Play"]
    rows[0][2]()                                    # a tab taken from the menu opens it
    assert (F.s.tab, F.s.opened) == ("two", 1)


class _Opens:
    """The Editor, as its head row's handlers ask it: a tab opened."""

    def open_zone_tab(self, tab):
        pass


@pytest.fixture
def editor_row():
    """The Editor's head row with its seven tabs, undo, redo and Play."""
    H, page, look, z = _head()
    was = H._host[0]
    H._host[0] = _Opens()

    def put():
        H.s.has_music = True
    page.run(put)
    yield H, page, look, z
    H._host[0] = was


def _cells(look):
    return [(d[1][0], d[1][2], d[3] if d[0] == "tab" else d[2]) for d in look.drawn
            if d[0] in ("tab", "icon", "word")]


def test_a_row_too_narrow_for_its_icons_shares_the_zone(editor_row):
    """Where the icons do not fit at their size and gaps, the cells share
    the zone: no gap, each its width over their number, never wider than
    the band is tall nor under LEAST_W of it, so no width is written
    anywhere. Under that, undo and redo go into the More and the rest
    share again; every tab stays."""
    _H, _page, look, z = editor_row
    assert z.least(20) == 15 and z.least(32) == 24 and z.zone_least(32) == 240
    z.draw_zone(None, (0, 0, 200, 20))                  # ten cells, each the band's height
    assert z.shared and not z.folded
    assert _cells(look) == [(20 * i, 20, n) for i, n in enumerate(
        ("edit", "blocks", "code", "paint", "map", "scene", "music", "undo", "redo", "run"))]
    look.drawn = []
    z.draw_zone(None, (4, 0, 172, 20))                  # 17 px each, the 2 px left before the end run
    cells = _cells(look)
    assert [c[1] for c in cells] == [17] * 10 and not z.folded
    assert [c[0] for c in cells] == [4 + 17 * i for i in range(7)] + [125 + 17 * i for i in range(3)]
    assert cells[-1][0] + 17 == 4 + 172, "the end run at the zone's end"
    look.drawn = []
    z.draw_zone(None, (0, 0, 149, 20))                  # ten would be 14: undo and redo go
    assert z.shared and [c[1] for c in z.folded] == ["undo", "redo"]
    cells = _cells(look)
    assert [c[2] for c in cells] == ["edit", "blocks", "code", "paint", "map", "scene", "music",
                                     "run", "more"]
    assert [c[1] for c in cells] == [16] * 9
    # a shared cell is the finger's across its width and wherever on the band
    zone = (0, 0, 149, 20)
    assert z.zone_targets(zone)[:2] == [(0, 0, 16, 20), (16, 0, 16, 20)]
    assert z.zone_tap(16 * 6 + 15, -9, zone) and _H.s.tab == "music"


def test_tabs_that_still_do_not_fit_scroll_in_a_strip_and_never_fold(editor_row):
    """Under the least widths, the tabs stay on the bar: side by side at
    their size in a strip that scrolls beside Play and the More, the tab
    its edge cuts saying it runs on."""
    _H, _page, look, z = editor_row
    zone = (0, 0, 120, 20)
    z.draw_zone(None, zone)
    assert not z.shared and [c[1] for c in z.folded] == ["undo", "redo"]
    assert z.strip == (0, 0, 61, 20)
    assert look.drawn == [
        ("line", 65), ("strip", (0, 0, 61, 20)), ("tab", (0, 0, 20, 20), True, "edit"),
        ("tab", (20, 0, 20, 20), False, "blocks"), ("tab", (40, 0, 20, 20), False, "code"),
        ("tab", (60, 0, 20, 20), False, "paint"), ("strip_end",),     # Sprites cut at the strip's edge
        ("icon", (69, 0, 20, 20), "run", True, False), ("icon", (94, 0, 20, 20), "more", True, False)]
    # the bar's key walk and its tap targets: the tabs that show by half or more
    assert z.zone_targets(zone) == [(0, 0, 20, 20), (20, 0, 20, 20), (40, 0, 20, 20),
                                    (69, 0, 20, 20), (94, 0, 20, 20)]


def test_a_drag_scrolls_the_strip_and_a_clean_tap_takes_its_tab(editor_row):
    H, _page, look, z = editor_row
    zone = (0, 0, 120, 20)
    z.draw_zone(None, zone)
    gen = z.zone_gen
    assert z.zone_tap(50, 5, zone) and look.held is z                      # a press on the strip is held
    assert z.zone_drag(44, 5, True) == 0                                   # (inside the slop)
    assert z.zone_drag(10, 5, True) == 1 and z.zone_gen != gen             # dragged: the strip moved
    assert z.zone_drag(10, 5, False) == 2 and H.s.tab == "cards"           # a drag's release taps nothing
    look.drawn = []
    z.draw_zone(None, zone)
    tabs = [d for d in look.drawn if d[0] == "tab"]
    assert [d[3] for d in tabs] == ["code", "paint", "map", "scene"] and tabs[0][1][0] == 0, tabs
    assert z.zone_tap(45, 5, zone)                                         # a tap on Map, now in the strip
    assert z.zone_drag(45, 5, False) == 2
    assert H.s.tab == "map"
    for tab in ("music", "cards", "scene"):                                # the current tab whole in it
        def put():
            H.s.tab = tab
        _page.run(put)
        look.drawn = []
        z.draw_zone(None, zone)
        cur = [d for d in look.drawn if d[0] == "tab" and d[2]]
        assert cur and 0 <= cur[0][1][0] and cur[0][1][0] + 20 <= 61, (tab, look.drawn)
    look.pointer = False
    box = z.box("tab", "scene", zone)
    assert z.zone_tap(box[0] + 2, 5, zone) and H.s.tab == "scene"           # a key's confirm takes at once


class _Row:
    """A row of `tabs` tabs, `buttons` buttons and a primary one, for the
    rule alone (`uitree_editor.lent_place`, the reference of `uit_lent_place`)."""

    class _S:
        _ver = {}

    s = _S()

    def __init__(self, tabs, buttons):
        import uitree_editor as E
        self.cells = [["tab", "t", i, "Tab %d" % i, "i%d" % i, E.LC_CUR if i == 0 else 0, None]
                      for i in range(tabs)]
        self.cells += [["button", "b%d" % i, None, "Do", "b", E.LC_ALONE | E.LC_ON, None]
                       for i in range(buttons)]
        self.cells.append(["button", "play", None, "Play", "run",
                           E.LC_ALONE | E.LC_ON | E.LC_PRIMARY, None])

    def _bind(self):
        pass

    def lent(self, site):
        return self.cells

    def lent_place(self, *a):
        import uitree_editor
        return uitree_editor.lent_place(*a)


class _Scaled(_Look):
    def __init__(self, fs):
        _Look.__init__(self)
        self.fs = fs

    def zone_scale(self):
        return self.fs

    def tab_pad(self):
        return 3 * self.fs

    def tab_width(self, label, icon, h):
        return h + 4 * self.fs + 6 * self.fs * len(label) + 6 * self.fs

    def word_width(self, label, icon, h):
        return h + 4 * self.fs + 6 * self.fs * len(label)


@pytest.mark.parametrize("fs", [1, 2, 3])
@pytest.mark.parametrize("tabs", [2, 5, 7, 9])
def test_the_row_holds_across_every_width(fs, tabs):
    """Zones from a 240 px canvas's to a 1280 px one's, at each UI scale
    and tab count: cells never overlap nor leave the zone, none is under
    the least width, every tab shows whenever the tabs, the primary button
    and a More fit at the least width, and a wider zone never shows fewer
    cells or narrower ones of the same row than the one a pixel narrower."""
    import uitree_editor
    h = 16 * fs
    z = uitree_editor.BarZone(_Row(tabs, 2), _Scaled(fs))
    least = z.least(h)
    assert least * 4 == h * 3
    last = None
    for w in range(120, 1281):
        cells = z._layout((7, 3, w, h))[0]
        xs = []
        for c in cells:
            x, cw = c[0][0], c[0][2]
            if c[1] == "tab" and z.strip is not None:       # a strip cuts its tabs at its edges
                x0 = max(x, z.strip[0])
                x, cw = x0, min(x + cw, z.strip[0] + z.strip[2]) - x0
                if cw < h:
                    continue
            xs.append((x, cw))
        at = 7
        for x, cw in xs:
            assert x >= at and cw >= least, (w, xs)
            at = x + cw
        assert at <= 7 + w, (w, xs)
        shown = [c for c in cells if c[1] == "tab"]
        if z.strip is None and w >= (tabs + 2) * least:
            assert len(shown) == tabs and not [c for c in z.folded if c[0] == "tab"], (w, xs)
        if z.strip is not None:
            assert not [c for c in z.folded if c[0] == "tab"], "a strip folds no tab"
            assert w < (tabs + 2) * least, (w, "a strip only under the least widths")
        state = (2 if z.strip is None and not z.shared else 1 if z.shared else 0,
                 -len(z.folded), min(cw for _x, cw in xs))
        if last is not None and z.strip is None:
            assert state[:2] >= last[:2], (w, last, state, "a wider zone gives nothing back")
            if state[:2] == last[:2]:
                assert state[2] >= last[2], (w, last, state)
        last = state if z.strip is None else None


def test_between_the_two_the_buttons_keep_their_words_where_every_tab_holds_them():
    """Where not every label fits, the open tab is named and the buttons
    keep their words if that fits with ANY tab open, so a tab switch never
    takes Play's word away; else they are icons."""
    F, page, look, z = _zone()
    z.draw_zone(None, (0, 0, 160, 20))
    assert [d[3] for d in look.drawn if d[0] == "tab"] == ["One", "code"]
    assert look.drawn[-1][:3] == ("word", look.drawn[-1][1], "Play")
    page.run(setattr, F.s, "has_three", True)
    # "Three" is the widest name: with One open the words would fit at 172,
    # with Three open they would not, so they go on every tab
    look.drawn = []
    z.draw_zone(None, (0, 0, 172, 20))
    assert [d[3] for d in look.drawn if d[0] == "tab"] == ["One", "code", "paint"]
    assert look.drawn[-1][0] == "icon"
    look.drawn = []
    z.draw_zone(None, (0, 0, 180, 20))
    assert look.drawn[-1][2] == "Play"


def test_a_marked_button_is_drawn_marked():
    F, page, look, z = _zone()
    page.run(setattr, F.s, "playing", True)
    for owed in (False, True):
        page.run(setattr, F.s, "owed", owed)
        for w in (400, 120):
            look.drawn = []
            z.draw_zone(None, (0, 0, w, 20))
            assert look.drawn[-1][2] == ("Stop" if w == 400 else "stop")
            assert look.drawn[-1][-1] is owed


def test_a_tap_runs_through_the_engine_and_the_generation_follows():
    F, page, look, z = _zone()
    zone = (0, 0, 400, 20)
    g0 = z.zone_gen
    z.draw_zone(None, zone)
    z.draw_zone(None, zone)
    assert z.zone_gen == g0                       # nothing the row reads moved
    r = z.box("tab", "two", zone)
    assert z.zone_tap(r[0] + 1, r[1] + 1, zone)
    page._bind()
    assert (F.s.tab, F.s.opened) == ("two", 1) and z.zone_opened
    assert z.zone_gen != g0
    targets = z.zone_targets(zone)
    assert len(targets) == 4                       # One, Two, undo, Play
    u = targets[2]
    z.zone_tap(u[0] + 1, u[1] + 1, zone)
    page._bind()
    assert F.s.undone == 0                          # undo is off: nothing to take back
    page.run(setattr, F.s, "can_undo", True)       # the host's write
    z.zone_tap(u[0] + 1, u[1] + 1, zone)
    page._bind()
    assert F.s.undone == 1
    p = z.zone_targets(zone)[-1]
    z.zone_tap(p[0] + 1, p[1] + 1, zone)
    page._bind()
    assert F.s.playing
    look.drawn = []
    z.draw_zone(None, zone)
    assert look.drawn[-1][2] == "Stop"


def test_the_need_is_every_cell_an_icon():
    F, page, _look, z = _zone()
    # three cells of the tabs' two (the current one widened), undo, Play
    assert z.zone_need(20) == (20 + 2 * 3) + 20 + 20 + 20 + 2 * 2 + 8 + 6
    page.run(setattr, F.s, "has_three", True)
    assert z.zone_need(20) == (20 + 2 * 3) + 20 + 20 + 20 + 20 + 3 * 2 + 8 + 6


def _head():
    import ui_draw
    import uitree_c
    import uitree_editor
    import editor_ui
    page = uitree_c.CEditorPage(editor_ui.head, ui_draw.AppHost(), _Damage())
    page.open(hook="none")
    look = _Look()
    return editor_ui, page, look, uitree_editor.BarZone(page, look)


def test_the_editors_head_row_lays_out_as_the_reference_did():
    """The Editor's head row (editor_ui.head): each lender (handheld, theme
    mode, the desk's workspaces and its theme) in a wide, a middling and a
    narrow zone, the cells, hairlines and density (`uit_lent`,
    `uit_lent_place`) and so the strokes the reference engine recorded."""
    H, page, look, z = _head()
    out = []
    for theme, desk, playing, owed in ((False, False, False, False), (False, False, True, False),
                                       (True, False, False, False), (False, True, True, True),
                                       (True, True, False, False)):
        def put():
            H.s.theme, H.s.desk, H.s.playing, H.s.restart_owed = theme, desk, playing, owed
            H.s.theme_name = "Night"
            H.s.has_music = not desk
            H.s.can_undo = playing
        page.run(put)
        for w in (420, 200, 120):
            look.drawn = []
            z.draw_zone(None, (4, 2, w, 20))
            out.append((theme, desk, w, list(look.drawn), z.zone_need(20)))
    R.held(__file__, "head", out)
    assert any(d[0] == "text" for o in out for d in o[3])        # theme mode's name


def test_a_button_marked_by_a_text_compared_to_a_literal_is_drawn_marked():
    """`marked="mode=play"` over a text state: the C walk compares the text,
    as the Python reference does, so the mark follows the state."""
    import ui_draw
    import uitree_c
    import uitree_editor
    import uitree_bar_text_mark as F
    page = uitree_c.CEditorPage(F.page, ui_draw.AppHost(), _Damage())
    page.open(hook="none")
    look = _Look()
    z = uitree_editor.BarZone(page, look)
    for mode, marked in (("idle", False), ("play", True), ("stop", False), ("play", True)):
        page.run(setattr, F.s, "mode", mode)
        look.drawn = []
        z.draw_zone(None, (0, 0, 120, 20))
        assert look.drawn[-1][0] == "icon" and look.drawn[-1][-1] is marked, (mode, look.drawn)

