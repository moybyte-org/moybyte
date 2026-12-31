"""Invariant I1 of the UI tree: no handler runs on a frame that needs none
(docs/history/ui_tree_2026-11.md §4, #352).

The engine counts each handler run (`uitree_app.Engine.run`: an action, a
hook, a timer, a post, a work step, a host's feed into the page's state) in
`calls`, and each painted frame's count in `frame_calls` (the host's); a
run between two frames (the input's, a host's feed before the paint) counts
toward the frame painted after it, and a page that is never painted (a bar
zone's) keeps its runs in `calls`. So an engine's runs so far are
`sum(frame_calls) + calls`, and every test here holds each console frame's
runs, read from those counters, to the names `Engine.run` was handed.

Real pages on the T-Deck's 320x240 and on the P4's 1024x600 desk, driven
through the ConsoleDriver: a kinetic scroll (the press, the drag, the
release and the glide), a key step, a toggle, a slider and a theme switch.
A frame whose change no handler reads runs none; a frame that must run one
runs exactly the handlers named.

A host's values reach a page's state as an offer (`Engine.offer`), which
runs no handler and moves only what differs from the store: Settings'
rows (`RowsPage.poll`), the Editor's Config tab (`CardsLayer._sync`) and
the bar zones' head rows (`head_sync`). Each offer is kept too
(`Glass.offers`), so a test can hold where Settings' rows are read."""

import pytest

from runtime import host_app, moy_carts, ui_draw
from ws_helpers import no_unlock_banner, quiesce, select_on_home

_DT = 1 / 30
_RUNS = []          # the names `Engine.run` was handed since the last frame
_OFFERS = []        # the engines `offer` was called on since the last frame
_ENGINES = []       # every engine made while the test runs

SIZES = ("tdeck", "p4")


@pytest.fixture(autouse=True)
def _counted(monkeypatch):
    """Every engine made while the test runs kept, and every run's name."""
    import uitree_app
    import uitree_c
    run, init = uitree_app.Engine.run, uitree_app.Engine.__init__
    offer, c_offer = uitree_app.Engine.offer, uitree_c.CEngine.offer

    def named(self, fn, *a, action=None):
        if action != "setup":           # what `calls` leaves out
            _RUNS.append(action or getattr(fn, "__name__", "?"))
        return run(self, fn, *a, action=action)

    def made(self, *a, **k):
        init(self, *a, **k)
        _ENGINES.append(self)
    def offered(self, got):
        _OFFERS.append(self)
        return offer(self, got)

    def c_offered(self, got):
        _OFFERS.append(self)
        return c_offer(self, got)
    monkeypatch.setattr(uitree_app.Engine, "run", named)
    monkeypatch.setattr(uitree_app.Engine, "__init__", made)
    monkeypatch.setattr(uitree_app.Engine, "offer", offered)
    monkeypatch.setattr(uitree_c.CEngine, "offer", c_offered)
    del _RUNS[:], _ENGINES[:], _OFFERS[:]
    yield
    del _RUNS[:], _ENGINES[:], _OFFERS[:]
    ui_draw.input_kind("keys")


def _total(e):
    return sum(e.frame_calls) + e.calls


class Glass:
    """A console at `size`, its frames driven and their runs read."""

    def __init__(self, tmp_path, size):
        kw = dict(sys_size=(1024, 600), windowed=True) if size == "p4" else {}
        ws = self.ws = host_app.build_workstation(str(tmp_path / "carts"), **kw)
        self.desk = size == "p4"
        ws.bar_layer.clock_text = lambda: "10:30"
        no_unlock_banner(ws)
        quiesce(ws)
        self.drv = host_app.ConsoleDriver(ws)

    def frame(self, dirty=False):
        """One frame; the handlers it ran, by name. The counters must count
        each run the names do."""
        before = [_total(e) for e in _ENGINES]
        del _RUNS[:], _OFFERS[:]
        if dirty:
            self.ws.mark_dirty()
        self.drawn = self.ws.frame_state.frames_drawn
        self.drv.frame(_DT)
        self.painted = self.ws.frame_state.frames_drawn != self.drawn
        counted = sum(_total(e) - (before[i] if i < len(before) else 0) for i, e in enumerate(_ENGINES))
        names = _RUNS[:]
        self.offers = _OFFERS[:]
        assert counted == len(names), "the engines counted %d handler runs where %d ran: %r" % (
            counted, len(names), names)
        return names

    def settle(self, n=30):
        for _ in range(n):
            self.frame()

    def rect(self, kind):
        """The glass rect a page of window `kind` shows in: the console's
        content on a handheld, the window's on the desk."""
        if not self.desk:
            lay = self.ws.layout
            return lay.cx, lay.cy, lay.cw, lay.ch
        return [w for w in self.ws.wm.windows.values() if w.kind == kind][0].content_rect()

    def at(self, kind, box):
        """A page's box (its canvas's coordinates) on the glass."""
        if not self.desk:
            return box
        x, y, _w, _h = self.rect(kind)
        return box[0] + x, box[1] + y, box[2], box[3]


# -- the pages -------------------------------------------------------------------

_NOTE = "\n".join(["# Plans", ""] + ["Line %d of the note, with words enough to wrap past the edge" % i
                                     for i in range(80)])


def _open(g, page):
    """Page `page` open and settled; the window kind it shows in."""
    ws = g.ws
    if page in ("settings", "appearance"):
        ws.open_settings() if page == "settings" else ws.open_appearance()
        kind = "settings"
    elif page == "notes":
        moy_carts.save_file("docs", "alpha", _NOTE, ws.carts_root)
        assert select_on_home(ws, "Notes") is not None
        ws.open()
        g.settle(4)
        ws.run.player.tree.act("open_name", "alpha")
        kind = "desktop"
    elif page == "config":
        assert select_on_home(ws, "Brick Siege") is not None
        ws.open_in_editor()
        assert ws.menu_view == "cards"
        kind = "menu"
    else:
        assert ws.spine.open_app(ws.app(page)) is not False
        kind = page
    ws.pointer.hovers = False           # a finger, which flings
    g.settle()
    return kind


def _engine(action):
    """The engine whose app declares `action`."""
    return [e for e in _ENGINES if action in e.actions][-1]


def _rows_read(g):
    """Whether the frame offered Settings' rows what they show."""
    rows = g.ws.settings_layer.rows.engine
    return any(e is rows for e in g.offers)


def _value(e, name):
    e._bind()
    return e.s._v[name]


# -- a kinetic scroll --------------------------------------------------------------

SCROLLS = ("settings", "appearance", "notes")


def _fling(g, kind):
    """A drag up the page's lower half, fast enough to fling, and the glide
    after the release: (the runs of each frame of the touch, those of each
    frame the glide painted)."""
    if kind == "desktop":                       # the note's own view
        x, y, w, h = g.ws.run.player.tree.engine.view("note")[:4]
        x, y, w, h = g.at(kind, (x, y, w, h))
    else:
        x, y, w, h = g.rect(kind)
    cx, y0, dy = x + w // 2, y + h * 4 // 5, -(h // 2)
    touch = []
    g.drv.touch(cx, y0)
    touch.append(g.frame())
    for i in range(1, 4):
        g.drv.touch_drag(cx, y0 + dy * i // 3)
        touch.append(g.frame())
    g.drv.touch_up()
    touch.append(g.frame())
    glide = []
    for _ in range(60):
        names = g.frame()
        if g.painted:
            glide.append(names)
    return touch, glide


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("page", SCROLLS)
def test_a_kinetic_scroll_runs_no_handler(tmp_path, size, page):
    g = Glass(tmp_path, size)
    kind = _open(g, page)
    still = [g.frame(dirty=True) for _ in range(3)]
    touch, glide = _fling(g, kind)
    assert glide, "the release left no glide to count"
    for what, frames in (("a still frame", still), ("the touch", touch), ("the glide", glide)):
        assert frames == [[]] * len(frames), "%s on %s ran handlers: %r" % (what, page, frames)


@pytest.mark.parametrize("size", SIZES)
def test_a_thousand_row_list_scrolls_running_no_handler(tmp_path, size):
    """Long List (tests/fixtures/apps, the perf pass's): a fling down its thousand rows,
    the touch and the glide, runs no handler, and the list moved."""
    import shutil
    from pathlib import Path
    g = Glass(tmp_path, size)
    src = Path(__file__).parent / "fixtures" / "apps" / "long_list.moy"
    shutil.copytree(src, Path(g.ws.carts_root) / "long_list.moy")
    g.ws.carts.rescan()
    assert select_on_home(g.ws, "Long List") is not None
    g.ws.open()
    g.ws.pointer.hovers = False
    g.settle()
    e = g.ws.run.player.tree.engine
    assert len(_value(e, "items")) == 1000
    assert _total(e) >= 1, "the perf pass reads this count, and holds it to the `opened` hook's run"
    x, y, w, h = g.rect("desktop")
    cx, y0, dy = x + w // 2, y + h * 4 // 5, -(h // 2)
    ran = []
    g.drv.touch(cx, y0)
    ran.append(g.frame())
    for i in range(1, 4):
        g.drv.touch_drag(cx, y0 + dy * i // 3)
        ran.append(g.frame())
    g.drv.touch_up()
    painted = 0
    for _ in range(60):
        ran.append(g.frame())
        painted += g.painted
    assert painted and ran == [[]] * len(ran), ran


@pytest.mark.parametrize("size", SIZES)
def test_the_pass_s_page_of_mixed_rows_scrolls_running_no_handler(tmp_path, size):
    """Mixed Rows (tests/fixtures/apps, the perf pass's): the drag the pass
    makes and its glide draw the page moved, run no handler, and end before
    its last row, so no frame of the pass measures a page that stands."""
    import shutil
    from pathlib import Path
    g = Glass(tmp_path, size)
    src = Path(__file__).parent / "fixtures" / "apps" / "mixed_rows.moy"
    shutil.copytree(src, Path(g.ws.carts_root) / "mixed_rows.moy")
    g.ws.carts.rescan()
    assert select_on_home(g.ws, "Mixed Rows") is not None
    g.ws.open()
    g.ws.pointer.hovers = False
    g.settle()
    assert g.ws.cart_error is None
    x, y, w, h = g.rect("desktop")
    ran, painted = [], 0
    g.drv.touch(x + w // 2, y + h * 4 // 5)
    for i in range(1, 21):
        g.drv.touch_drag(x + w // 2, y + h * 4 // 5 - h // 2 * i // 20)
        ran.append(g.frame())
        painted += g.painted
    g.drv.touch_up()
    for _ in range(60):
        ran.append(g.frame())
        painted += g.painted
    assert painted >= 20 and ran == [[]] * len(ran), (painted, ran)
    box = g.ws.run.player.tree._host.box
    first, last = box("go0"), box("go15")
    assert first[1] + first[3] <= 0 and last[1] >= h, (first, last)


# -- a key step ------------------------------------------------------------------

STEPS = ("settings", "appearance", "notes", "config")


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("page", STEPS)
def test_a_key_step_runs_no_handler(tmp_path, size, page):
    """Focus (a caret in Notes) moving down and up through the page, never
    out of it: no row's value moves, so no handler runs."""
    g = Glass(tmp_path, size)
    _open(g, page)
    ui_draw.input_kind("keys")
    g.frame(dirty=True)
    ran = []
    for key in ("down",) * 4 + ("up",) * 2:
        g.drv.press(key)
        ran.append(g.frame())
        ran.append(g.frame())
    assert ran == [[]] * len(ran), ran


@pytest.mark.parametrize("size", SIZES)
def test_a_key_step_through_a_changed_rows_runs_its_hook_once(tmp_path, size):
    """Files' places are rows whose cursor names a `changed=` hook: a step
    that moves the place runs `pick_place` once on its frame, a step that
    does not (the list's top) runs nothing, and the frame after either runs
    nothing."""
    g = Glass(tmp_path, size)
    _open(g, "files")
    e = _engine("pick_place")
    ui_draw.input_kind("keys")
    g.frame(dirty=True)
    if e.focused_id().endswith("/open"):        # the desk opens on the files: Left to the places
        g.drv.press("left")
        g.frame()
        g.frame()
    moved = 0
    for key in ("down", "down", "up", "up", "up"):
        was = _value(e, "place")
        g.drv.press(key)
        ran = g.frame()
        now = _value(e, "place")
        assert ran == (["pick_place"] if now != was else []), (key, was, now, ran)
        moved += now != was
        assert g.frame() == []
    assert moved >= 3


# -- a toggle ------------------------------------------------------------------------

@pytest.mark.parametrize("size", SIZES)
def test_a_toggle_runs_its_hook_once(tmp_path, size):
    """Settings' Show FPS, by A: its hook on the frame, nothing after."""
    g = Glass(tmp_path, size)
    _open(g, "settings")
    rows = g.ws.settings_layer.rows
    rows.focus("show_fps")
    g.frame(dirty=True)
    ui_draw.input_kind("keys")
    was = g.ws.show_fps
    g.drv.press("a")
    ran = [g.frame() for _ in range(4)]
    assert g.ws.show_fps is not was
    assert ran == [["show_fps_set"], [], [], []], ran


@pytest.mark.parametrize("size", SIZES)
def test_a_config_toggle_runs_its_hook_once(tmp_path, size):
    """The Editor's Config tab, Brick Siege's AUTOPLAY card, tapped."""
    g = Glass(tmp_path, size)
    kind = _open(g, "config")
    page = g.ws.cards_layer.page
    cfg = g.ws.run.project.config
    was = cfg.get("autoplay")
    x, y, w, h = g.at(kind, page._ui.box("autoplay/on"))
    g.drv.click(x + w // 2, y + h // 2)
    ran = [g.frame() for _ in range(4)]
    assert cfg.get("autoplay") != was
    assert [n for n in ran if n] == [["set_two"]], ran


# -- a slider ------------------------------------------------------------------------

@pytest.mark.parametrize("size", SIZES)
def test_a_slider_step_runs_its_hook_only_where_the_value_moves(tmp_path, size):
    """Settings' Volume by keys: a step that moves it runs `volume_set` on
    its frame; a step past its end runs nothing."""
    g = Glass(tmp_path, size)
    _open(g, "settings")
    e = g.ws.settings_layer.rows.engine
    g.ws.settings_layer.rows.focus("volume")
    g.frame(dirty=True)
    ui_draw.input_kind("keys")
    seen = 0
    for key in ("right",) * 12 + ("left",) * 3:
        was = _value(e, "volume")
        g.drv.press(key)
        ran = g.frame()
        now = _value(e, "volume")
        assert ran == (["volume_set"] if now != was else []), (key, was, now, ran)
        seen += now == was
        assert g.frame() == []
    assert seen and _value(e, "volume") < 10


@pytest.mark.parametrize("size", SIZES)
def test_a_slider_drag_runs_its_hook_only_where_the_value_moves(tmp_path, size):
    """Settings' Volume dragged along its row, a few pixels a frame, out
    past its ends and back: a frame whose move lands on a new value runs
    `volume_set` once, every other frame of the touch runs nothing."""
    g = Glass(tmp_path, size)
    kind = _open(g, "settings")
    e = g.ws.settings_layer.rows.engine
    x, y, w, h = g.at(kind, g.ws.settings_layer._host.box("volume"))
    cy = y + h // 2
    g.drv.touch(x + w - 4, cy)
    assert g.frame() == []
    values, moved = {_value(e, "volume")}, 0
    for px in list(range(x + w - 4, x + w // 4, -4)) + list(range(x + w // 4, x + w + 8, 6)):
        was = _value(e, "volume")
        g.drv.touch_drag(px, cy)
        ran = g.frame()
        now = _value(e, "volume")
        assert ran == (["volume_set"] if now != was else []), (px, was, now, ran)
        moved += now != was
        values.add(now)
    g.drv.touch_up()
    assert g.frame() == []
    assert moved >= 8 and len(values) > 4, values


# -- a theme switch --------------------------------------------------------------------

@pytest.mark.parametrize("size", SIZES)
def test_a_theme_switch_runs_the_handlers_that_read_the_theme(tmp_path, size):
    """Appearance's theme cards: A on another theme runs `use` on its
    frame; the next runs what reads the theme's generation (the rows'
    `fill`, and on the desk the icon column's `put`), once, the desk's
    column first as the desk draws under the window; the frames after run
    nothing."""
    g = Glass(tmp_path, size)
    _open(g, "appearance")
    app = g.ws.settings_layer.appearance
    names = app.themes()
    other = [n for n in names if n != g.ws.look.theme_name][0]
    app.focus_to = other + "/use"
    app.fill_owed = True
    assert g.frame(dirty=True) == ["fill"]
    assert app.engine.focused_id() == other + "/use"
    ui_draw.input_kind("keys")
    g.drv.press("a")
    ran = [g.frame() for _ in range(3)] + [g.frame(dirty=True) for _ in range(3)]
    assert g.ws.look.theme_name == other
    assert ran == [["use"], (["put"] if g.desk else []) + ["fill"], [], [], [], []], ran


# -- Settings' rows: their read ------------------------------------------------------

@pytest.mark.parametrize("size", SIZES)
def test_a_press_on_the_rows_reads_nothing_until_its_answer(tmp_path, size):
    """A tap on the first toggle Settings' rows show: its press, its hold
    and its release read none of the rows' values; the frame after its
    answer reads them."""
    g = Glass(tmp_path, size)
    kind = _open(g, "settings")
    sl = g.ws.settings_layer
    sl.show_row("steady")
    g.settle(3)
    key = [k for k, t in sl.rows.kinds().items() if t == "toggle" and (sl._host.box(k) or (0, 0, 0, 0))[3] > 0][0]
    x, y, w, h = g.at(kind, sl._host.box(key))
    was = _value(sl.rows.engine, key)
    g.drv.touch(x + w // 3, y + h // 2)
    ran, read = [], []
    for i in range(5):
        if i == 2:
            g.drv.touch_up()
        ran.append(g.frame())
        read.append(_rows_read(g))
    assert _value(sl.rows.engine, key) is not was
    answer = [i for i, n in enumerate(ran) if n]
    assert answer and not any(read[:answer[0] + 1]), (ran, read)
    assert read[answer[0] + 1], (ran, read)


@pytest.mark.parametrize("size", SIZES)
def test_a_level_moved_under_a_press_is_read_on_its_frame(tmp_path, size):
    """The volume moved by its keys while a finger holds a row: the press's
    next frame reads it (the settings rows' gen)."""
    g = Glass(tmp_path, size)
    kind = _open(g, "settings")
    sl = g.ws.settings_layer
    sl.show_row("steady")
    g.settle(3)
    e = sl.rows.engine
    key = [k for k, t in sl.rows.kinds().items() if t == "toggle" and (sl._host.box(k) or (0, 0, 0, 0))[3] > 0][0]
    x, y, w, h = g.at(kind, sl._host.box(key))
    g.drv.touch(x + w // 3, y + h // 2)
    assert g.frame() == [] and not _rows_read(g)
    v = 3 if _value(e, "volume") != 3 else 4
    sl.set_level("volume", v)
    assert g.frame() == [] and _rows_read(g)
    assert _value(e, "volume") == v
    g.drv.touch_up()


@pytest.mark.parametrize("size", SIZES)
def test_a_zone_picked_shows_on_the_rows_it_returns_to(tmp_path, size):
    """Time zone's page sets a zone and goes: the frame back on the rows
    reads it, and the page opened again parses no zone again."""
    import wallclock
    g = Glass(tmp_path, size)
    _open(g, "settings")
    sl = g.ws.settings_layer
    sl.show_row("tz")
    g.settle(3)
    e = sl.rows.engine
    place, tz = [z[:2] for z in wallclock.ZONES if z[1] != wallclock.zone()][0]
    sl.open_page("tz")
    g.settle(3)
    g.ws.toggles.set_time_zone(tz)
    sl.back()
    assert g.frame(dirty=True) == [] and _rows_read(g)
    assert _value(e, "tz_place") == place
    parse, parsed = wallclock.parse, []
    wallclock.parse = lambda t: parsed.append(t) or parse(t)
    try:
        sl.open_page("tz")
        g.settle(3)
    finally:
        wallclock.parse = parse
    assert sl.page == "tz" and len(parsed) < len(wallclock.ZONES), parsed


# -- the host's feeds: offers -----------------------------------------------------------------------

@pytest.mark.parametrize("size", SIZES)
def test_an_idle_settings_page_reads_what_keeps_no_gen_once_a_second(tmp_path, size, monkeypatch):
    """A source with no gen (the battery) moved under an idle Settings:
    no frame reads it before the second is up, the frame at the second
    reads it, draws it and runs no handler, and the frames after it are
    idle again."""
    import settings_rows
    g = Glass(tmp_path, size)
    _open(g, "settings")
    rows = g.ws.settings_layer.rows
    now = [10 ** 6]
    monkeypatch.setattr(settings_rows, "_ticks_ms", lambda: now[0])
    rows.poll()
    g.settle(3)
    g.ws.battery_level = lambda: 42
    for _ in range(3):
        now[0] += 300
        assert g.frame() == [] and not _rows_read(g) and not g.painted
    now[0] += 100
    assert g.frame() == [] and _rows_read(g) and g.painted
    assert _value(rows.engine, "battery") == 42 and _value(rows.engine, "has_battery") is True
    for _ in range(3):
        assert g.frame() == [] and not g.painted


@pytest.mark.parametrize("size", SIZES)
def test_settings_rows_run_no_handler_on_a_still_frame(tmp_path, size):
    g = Glass(tmp_path, size)
    _open(g, "settings")
    assert [g.frame(dirty=True) for _ in range(3)] == [[]] * 3


def test_a_bar_zone_pass_with_nothing_moved_runs_no_head_feed(tmp_path):
    """The desk's Config tab: the clock's next minute re-renders the bar,
    which lays the head row out again with nothing it shows moved."""
    g = Glass(tmp_path, "p4")
    _open(g, "config")
    ui_draw.input_kind("keys")
    g.frame(dirty=True)
    g.ws.bar_layer.clock_text = lambda: "10:31"
    assert g.frame(dirty=True) == []


@pytest.mark.parametrize("size", SIZES)
def test_a_config_card_is_not_fed_back_what_it_wrote(tmp_path, size):
    g = Glass(tmp_path, size)
    _open(g, "config")
    g.ws.cards_layer.page.want_focus = "enemies/v"
    g.frame(dirty=True)
    ui_draw.input_kind("keys")
    g.drv.press("left")
    assert [g.frame() for _ in range(3)] == [["set_int"], [], []]
