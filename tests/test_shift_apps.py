"""Shift frames in the shipped apps (docs/history/scroll_and_text_2026-10.md §3.3,
§3.4, §13), on the full-screen console the T-Deck runs: Settings' rows, its
Licences and Achievements pages, My Art's drawings, Files' list of projects,
Storybook's stories and Appearance's rows,
dragged, flung and stepped through by keys, and the text console typed into,
on one, two and three buffers presented in turn.

Each case runs the same session on two consoles: one as it ships, its
frames free to shift (the content's own ring vouching, §3.4), and one whose
WM vouches for nothing, so every frame draws whole; every presented picture
of the first is held to the second's bytes, the share of its painted frames
that shifted or drew rows alone is held above a floor (L8's silent-disable
direction), and the engine's record audit fails a shift frame whose stops
moved outside its floor (L8's correctness direction)."""

import os
import ctypes

import pytest

from cart_store_fixtures import MemNet, Repo
from runtime import host_app, idle_ladder, moy_carts, ui_draw, usb_drive
from runtime.host import moy_loop
from test_settings_layer_pixels import _UsbLever
from ws_helpers import hold_ticks, no_unlock_banner, quiesce, seed_stories, select_on_home, shelf_cart

_DT = 1 / 30
_C = ui_draw._C


_NOW = [100000]


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """One clock for both consoles, a frame's worth a frame: what an app
    times (a cover's budget, a toast) times the same on each."""
    hold_ticks(monkeypatch, _NOW)
    yield


@pytest.fixture(autouse=True)
def audit():
    _C.api_audit(1)
    yield
    failed = _C.api_audit(0)
    assert failed == 0, ("%d shift frames drew stops unlike the last frame's outside the floor, "
                         "or a stop's reach into R outside it" % failed)


def _shelf_net():
    repo = Repo("https://mit.example/carts", "Test carts")
    for i in range(24):
        repo.add("c%02d" % i, name="Cart %02d" % i)
    return repo, MemNet(repo.routes())


class _SameFree:
    """The store's role, its free space one number on both consoles (the
    shelf's caption says it, and two stores' measured room differs)."""

    def __init__(self, inst):
        self._inst = inst

    def __getattr__(self, name):
        return getattr(self._inst, name)

    def free(self):
        return (1 << 30, 4096)


def _settle_mtimes(root):
    """The drawings' files dated one second apart in their names' order:
    My Art lists them newest first, and two stores written in the same
    second would otherwise order them as the clock fell."""
    import os
    for dirpath, _dirs, files in os.walk(str(root)):
        for f in files:
            if f.lower().startswith("drawing"):
                n = int("".join(ch for ch in f if ch.isdigit()) or 0)
                os.utime(os.path.join(dirpath, f), (1700000000 + n, 1700000000 + n))


# the text console's script: a log longer than its view, and a line that
# answers each line typed
_LOG_SCRIPT = ("for i in range(40):\n    print('row %d of the log, a little longer' % i)\n"
               "def _update(dt):\n"
               "    s = input('> ')\n"
               "    if s is not None:\n"
               "        print('you said', s)\n")


def _log_ring(n):
    """The OS log's ring, `n` records of the shell's."""
    import moy_log
    moy_log.init(16384)
    for i in range(n):
        moy_log.pin_clock(1000000 + 250000 * i)
        moy_log.write(6, moy_log.SHELL, "record %d of the ring, a line the page cuts" % i)
    moy_log.pin_clock(0)


def _console(tmp_path, app, ships, desk=False, chip=False, big=False):
    import json
    from runtime import cart_index as ci
    root = tmp_path / ("ships" if ships else "whole")
    if desk:
        # a desk: what the console runs presents in its window
        ws = host_app.build_workstation(str(root / "carts"), sys_size=(1024, 600),
                                        windowed=True)
    elif big:
        ws = host_app.build_workstation(str(root / "carts"), sys_size=(960, 720), font_scale=3)
    else:
        ws = host_app.build_workstation(str(root / "carts"))
    ws.bar_layer.clock_text = lambda: "10:30"
    no_unlock_banner(ws)
    quiesce(ws)
    ws.pointer.visible = False
    if chip:
        ws.toggles.set_show_fps(True, persist=False)
    if not ships:
        ws.wm.CONTENT_RING = False
        ws.run.player.face.holds = lambda cv: False
    if app.startswith("editor "):
        # an Editor tab over a cart: "editor TAB CART TITLE"
        _e, tab, title = app.split(" ", 2)
        ws.open_in_editor(shelf_cart(ws, title))
        ws.editor_app.set_tab(tab)
    elif app == "junior":
        # the small Junior's levels, more than the glass shows, their pictures made
        ws.open_in_editor(shelf_cart(ws, "Moy's Jump"))
        ws.junior_layer.junior_view()
        ws.mark_dirty()
        drv = host_app.ConsoleDriver(ws)
        for _ in range(3):
            drv.frame(_DT)
        L = ws.junior_layer
        L.take(("tab", "map"))
        L.take(("levels",))
        for _ in range(8):
            L.take(("level", -1))
            drv.frame(_DT)
            L.take(("levels",))
            drv.frame(_DT)
        for _ in range(40):
            drv.frame(_DT)
    elif app == "log":
        _log_ring(60)                       # the System log, its ring screens of records
        ws.open_settings()
        ws.settings_layer.open_page("log")
    elif app in ("settings", "licences", "achievements", "tz"):
        ws.open_settings()
        if app != "settings":
            ws.settings_layer.open_page(app)
    elif app == "console":
        stored = moy_carts.save_file("docs", "log.py", _LOG_SCRIPT, ws.carts_root)
        ok, why = ws.run_script("docs", stored)
        assert ok, why
    elif app == "notes":
        moy_carts.save_file("docs", "alpha", _NOTE, ws.carts_root)
        assert select_on_home(ws, "Notes") is not None
        ws.open()
        drv = host_app.ConsoleDriver(ws)
        for _ in range(4):
            drv.frame(_DT)
        ws.run.player.tree.act("open_name", "alpha")
    elif app == "myart":
        for i in range(18):
            moy_carts.save_file("drawings", "Drawing %02d" % i,
                                moy_carts.encode_moyimg(32, 24, bytes([8 + i % 8]) * 768),
                                ws.carts_root)
        _settle_mtimes(os.path.dirname(str(ws.carts_root).rstrip("/")))
        assert ws.spine.open_app(ws.app("myart"))
    elif app == "getcarts":
        repo, net = _shelf_net()
        ci.save_sources(str(root / "carts"), [repo.url("index.json")])
        ws.cart_net = net
        app_ = ws.app("getcarts")
        app_._inst = _SameFree(app_._inst)
        assert ws.spine.open_app(app_) is not False
    else:
        if app == "storybook":
            seed_stories(ws)
        app_ = ws.app(app)
        assert ws.spine.open_app(app_) is not False
        if app == "files":
            app_.level = "files"            # the list of projects
    return ws


def _owes(ws):
    """Whether an app of the console has idle work owed."""
    for app in ws.app_layers:
        if getattr(app, "idle_owed", False):
            return True
    return False


class Pair:
    """The session on both consoles, frame by frame; the first's buffers
    presented in turn, `bufs` of them."""

    def __init__(self, tmp_path, app, bufs, desk=False, chip=False, big=False):
        self.a = _console(tmp_path, app, True, desk, chip, big)
        self.b = _console(tmp_path, app, False, desk, chip, big)
        self.da = host_app.ConsoleDriver(self.a)
        self.db = host_app.ConsoleDriver(self.b)
        self.bufs = bufs
        self._state = {}
        root = self.a.sys_canvas
        root.RETAINED_FRAMES = bufs
        self.held = [bytes(root._buf)]
        self.kinds = []
        self.n = 0
        # the open and the idle work it owes (My Art's pictures, made one an
        # idle frame) settle on both before any frame is held to the other
        for _ in range(200):
            self.frame(idle=True, check=False)
            if not (_owes(self.a) or _owes(self.b)):
                break
        for _ in range(3):
            self.frame(check=False)
        for _ in range(3):
            self.frame()

    def frame(self, idle=False, check=True):
        """One frame of both, every frame painted unless `idle` (the gate's
        to decide, as a board's); `check`: its picture held to the other's,
        or a function that answers it once both have drawn."""
        _NOW[0] += 33
        for ws, drv in ((self.a, self.da), (self.b, self.db)):
            if not idle:
                ws.mark_dirty()
            ws.pointer.visible = False
            k = ws.frame_state.frames_drawn
            self._drive(ws, drv)
            ws.painted = ws.frame_state.frames_drawn != k
        a, b = self.a, self.b
        assert a.painted == b.painted, "the two consoles' gates parted"
        if not a.painted:
            return
        self.n += 1
        self.kinds.append(a.frame_change)
        shot, want = bytes(a.sys_canvas._buf), bytes(b.sys_canvas._buf)
        if shot != want and (check() if callable(check) else check):
            w = a.sys_canvas.w
            at = next(i for i in range(0, len(shot), 2) if shot[i:i + 2] != want[i:i + 2]) // 2
            raise AssertionError("frame %d (%s, %d buffers) differs from a whole repaint at (%d, %d)"
                                 % (self.n, a.frame_change, self.bufs, at % w, at // w))
        self.held.append(shot)
        if self.bufs > 1:
            root = a.sys_canvas
            root._comp.last = shot
            root._buf[:] = self.held[-self.bufs] if len(self.held) > self.bufs else self.held[0]
        del self.held[:-self.bufs]

    def _drive(self, ws, drv):
        """One loop pass of `ws` with the toolkit's per-console state its
        own, as on a board with one console: the painted frame and the host
        that took the keys. The second console's held steps are never dead,
        so where the first's dead-step rule takes a step out its frame must
        show the same."""
        st = self._state.get(id(ws))
        if st is None:
            # a console's first pass starts from a fresh process's state,
            # not the one the other console's pass left
            ui_draw.console_reset()
            st = self._state[id(ws)] = [None, list(ui_draw._PAINT), False, ui_draw._PF[:]]
        ui_draw._KEYS_HOST[0] = st[0]
        ui_draw._PAINT[:] = st[1]
        ui_draw._PF[:] = st[3]
        ui_draw._EDGE[0] = st[2]
        twin = ws is self.b
        if twin:
            sd, dead = ui_draw.steps_dead, ui_draw.AppHost.dead
            ui_draw.steps_dead = lambda rw, console=None: False
            ui_draw.AppHost.dead = lambda host, rw: False
        try:
            drv.frame(_DT)
        finally:
            if twin:
                ui_draw.steps_dead, ui_draw.AppHost.dead = sd, dead
            st[0] = ui_draw._KEYS_HOST[0]
            st[1] = list(ui_draw._PAINT)
            st[3] = ui_draw._PF[:]
            st[2] = ui_draw._EDGE[0]

    def both(self, verb, *args):
        getattr(self.da, verb)(*args)
        getattr(self.db, verb)(*args)

    def drag(self, x, y0, dy, steps=6):
        self.both("touch", x, y0)
        self.frame()
        for i in range(1, steps + 1):
            self.both("touch_drag", x, y0 + dy * i // steps)
            self.frame()
        self.both("touch_up")
        self.frame()

    def settle(self, most=200):
        for _ in range(most):
            self.frame(idle=True)

    def keys(self, name, n):
        for _ in range(n):
            self.both("press", name)
            self.frame()
            self.frame(idle=True)

    def share(self):
        moved = [k for k in self.kinds if k is not None]
        return len(moved) / max(1, len(self.kinds))


# Get Carts (`getcarts`, set up in Pair above) is an app_layer page, which
# draws no shift frames yet: it rejoins when the engine gives them one.
APPS = ("settings", "licences", "achievements", "tz", "log", "myart", "files", "storybook",
        "junior")


@pytest.mark.parametrize("bufs", (1, 2, 3))
@pytest.mark.parametrize("app", APPS)
def test_drags_flings_and_key_steps_shift_byte_for_byte(tmp_path, app, bufs):
    p = Pair(tmp_path, app, bufs)
    lay = p.a.layout
    x = lay.cx + lay.cw // 2
    y = lay.cy + lay.ch * 3 // 4
    del p.kinds[:]
    p.drag(x, y, -lay.ch // 2)
    p.settle()
    p.drag(x, y, -lay.ch // 3, steps=3)
    p.settle()
    p.drag(x, lay.cy + lay.ch // 4, lay.ch // 3, steps=3)
    p.settle()
    p.keys("down", 6)
    p.keys("up", 3)
    p.settle()
    assert p.share() > 0.5, "%s shifted or drew rows on %.2f of its painted frames: %r" % (
        app, p.share(), p.kinds)


@pytest.mark.parametrize("desk", (False, True))
@pytest.mark.parametrize("page", ("saver", "paired", "computers", "bt", "crash", "usb"))
def test_settings_short_pages_hold_every_frame_to_a_whole_draw(tmp_path, page, desk):
    """The pages beside Time zone that Settings hosts, dragged, stepped by keys and left at rest:
    what a frame leaves standing of the last is what a whole draw shows."""
    p = Pair(tmp_path, "settings", 3, desk=desk)
    for ws in (p.a, p.b):
        # what a board has and the host has not
        ws.idle_ladder = idle_ladder.IdleLadder(ws, moy_loop, 300)
        ws.usb_drive = usb_drive.UsbDrive(_UsbLever(), lambda: None, lambda: None, lambda: True, dev_channel=True)
        ws.settings_layer.rows.due = True
        ws.settings_layer.open_page(page)
        assert ws.settings_layer.page == page
    for _ in range(4):
        p.frame()
    if desk:
        x, y, w, h = p.a.wm.windows["settings"].content_rect()
    else:
        lay = p.a.layout
        x, y, w, h = lay.cx, lay.cy, lay.cw, lay.ch
    for dy in (-h // 2, h // 3):
        p.drag(x + w // 2, y + h * 2 // 3, dy)
        for _ in range(12):
            p.frame()
    for key in ("down", "a"):
        if p.a.settings_layer.page is None:
            break                       # its Back
        p.both("press", key)
        for _ in range(6):
            p.frame()


@pytest.mark.parametrize("bufs", (1, 2, 3))
@pytest.mark.parametrize("desk", (False, True))
def test_a_scrolled_licence_draws_the_lines_that_came_into_view(tmp_path, desk, bufs):
    """A licence's prose, a page on a handheld and beside the list on a desk:
    each frame of its drag, its fling and its keys is the page drawn whole,
    and a frame that moves it draws less than half of it again."""
    p = Pair(tmp_path, "licences", bufs, desk=desk)
    for ws in (p.a, p.b):
        ws.settings_layer.licences.read("MicroPython")
    for _ in range(20):
        p.frame()
    host, parts = p.a.settings_layer._sub, []
    end, box = host.end, (ctypes.c_int32 * (4 * 24))()

    def ended(*a):
        r = end(*a)
        if host.shifting:
            n = _C.lib.moy_ui_api_floor((ctypes.c_uint8 * len(host.ctx)).from_buffer(host.ctx), box, 24)
            parts.append(sum(box[4 * i + 2] * box[4 * i + 3] for i in range(n)))
        return r
    host.end = ended
    if desk:
        x, y, w, h = p.a.wm.windows["settings"].content_rect()
        x += w * 4 // 5
    else:
        lay = p.a.layout
        x, y, w, h = lay.cx + lay.cw // 2, lay.cy, lay.cw, lay.ch
    del p.kinds[:]
    for at, dy, steps in ((h * 3 // 4, -h // 2, 20), (h * 3 // 4, -h // 3, 3), (h // 3, h // 3, 12)):
        p.drag(x, y + at, dy, steps)
        for _ in range(30):
            p.frame()
    for _ in range(4):
        p.both("press", "down")
        for _ in range(8):
            p.frame()
    assert p.share() > 0.5, p.kinds
    whole = w * h * (3 if desk else 5) // 5         # (on the desk its half of the page)
    small = [n for n in parts if n < whole // 2]
    assert len(small) > len(parts) * 2 // 3 and len(parts) > 20, (whole, parts)


@pytest.mark.parametrize("to", ("blocks", "printed", "window"))
def test_a_licence_under_another_theme_is_measured_in_its_face(tmp_path, to):
    """A licence open while the theme changes scrolls to the end it has read
    under that theme: its height is kept for one face."""
    ends = []
    for name in ("before", "after"):
        ws = _console(tmp_path / name, "licences", True, desk=True)
        drv = host_app.ConsoleDriver(ws)

        def frames(n):
            for _ in range(n):
                _NOW[0] += 33
                ws.pointer.visible = False
                ws.mark_dirty()
                drv.frame(_DT)
        read = lambda: ws.settings_layer.licences.read("MicroPython")
        frames(10)
        if name == "before":
            read()
        frames(10)
        ws.look.set_theme(to, persist=False, variant="light")
        frames(10)
        if name == "after":
            read()
        frames(10)
        x, y, w, h = ws.wm.windows["settings"].content_rect()
        x += w * 4 // 5
        for _ in range(8):
            drv.touch(x, y + h * 9 // 10)
            frames(1)
            for k in range(1, 5):
                drv.touch_drag(x, y + h * 9 // 10 - h * k // 5)
                frames(1)
            drv.touch_up()
            frames(40)
        ends.append(bytes(ws.sys_canvas._buf))
    assert ends[0] == ends[1]


@pytest.mark.parametrize("bufs", (1, 2, 3))
def test_a_full_screens_scroll_draws_its_region_alone(tmp_path, bufs):
    """What stands round the region a finger moves is drawn into each of the
    screen's buffers once, and no more while the finger goes on. A finger held
    on at the list's end asks the page's host for nothing."""
    p = Pair(tmp_path, "junior", bufs)
    L = p.a.junior_layer
    x, y, w, h = L.page._ui.box("p4/take")
    x, y = x + w // 2, y + h // 2
    drawn, synced = [], []
    head, sync = L.draw_big, L._sync
    L.draw_big = lambda *a: (drawn.append(p.n), head(*a))[1]
    L._sync = lambda: (synced.append(p.n), sync())[1]
    p.both("touch", x, y)
    p.frame()
    for i in range(1, 30):
        p.both("touch_drag", x, y + 4 * i)
        p.frame()
    start = p.n - 28
    assert [n for n in drawn if n >= start + bufs + 1] == [], (start, drawn)
    assert len([n for n in synced if n >= start + 2]) <= 1, (start, synced)
    p.both("touch_up")
    p.settle(6)


@pytest.mark.parametrize("app", ("settings", "junior", "editor code Star Catcher"))
@pytest.mark.parametrize("bufs", (1, 2, 3))
def test_what_changes_round_a_page_at_rest_reaches_the_glass(tmp_path, app, bufs):
    """A page at rest draws its region alone on every frame asked of it: the
    bar's new time still shows, and the system menu over it comes and goes,
    each frame held to a whole repaint's."""
    p = Pair(tmp_path, app, bufs)
    for _ in range(2 * bufs + 2):
        p.frame()
    rest = p.held[-1]
    for ws in (p.a, p.b):
        ws.bar_layer.clock_text = lambda: "23:59"
    for _ in range(bufs + 2):
        p.frame()
    if app != "junior":                                 # (its bar shows no clock)
        assert p.held[-1] != rest
    rest = p.held[-1]
    for shown in (True, False):
        for ws in (p.a, p.b):
            ws.toggle_sysmenu()
        for _ in range(bufs + 2):
            p.frame()
        assert (p.held[-1] != rest) is shown


@pytest.mark.parametrize("bufs", (1, 2))
@pytest.mark.parametrize("big, n", ((False, 20), (True, 12)))
def test_a_log_that_opens_at_its_foot_moves_from_the_scroll_it_drew(tmp_path, bufs, big, n):
    """The System log's view follows its foot, so its first frame lands its
    scroll there before it draws: the next frame's move starts from that
    scroll, not from the top the page opened at. A ring a few rows past the
    view (a move shorter than the view, which a shift would take)."""
    p = Pair(tmp_path, "settings", bufs, big=big)
    _log_ring(n)
    p.a.settings_layer.open_page("log")
    p.b.settings_layer.open_page("log")
    for _ in range(5):
        p.frame()


def _settings_session(p):
    lay = p.a.layout
    x = lay.cx + lay.cw // 2
    y = lay.cy + lay.ch * 3 // 4
    del p.kinds[:]
    p.drag(x, y, -lay.ch // 2)
    p.settle()
    p.keys("down", 6)
    p.settle()
    return p.share()


@pytest.mark.parametrize("cost", (None, 700, 1000))
def test_a_canvas_whose_copy_costs_the_raster_draws_whole(tmp_path, cost):
    """A canvas declares what its `shift_last` costs against the raster it
    saves (`SHIFT_COST`): a frame whose move leaves too little of R undrawn
    to pay for the copy draws whole, a rows frame (which moves nothing)
    draws its rows whatever the copy costs, and every frame is still a whole
    repaint's bytes."""
    p = Pair(tmp_path / str(cost), "settings", 2)
    p.a.sys_canvas.SHIFT_COST = cost
    share = _settings_session(p)
    assert share > 0
    if cost == 1000:
        assert "shift" not in p.kinds and "rows" in p.kinds, p.kinds
    if cost == 700:
        q = Pair(tmp_path / "free", "settings", 2)
        assert share < _settings_session(q)


def test_a_copy_costs_less_beside_larger_letters(tmp_path):
    """The cost is a font scale 1 row's: larger, a row takes longer to draw and as
    long to copy, so a canvas that draws whole at 1 shifts."""
    p = Pair(tmp_path, "settings", 2, big=True)
    p.a.sys_canvas.SHIFT_COST = 1000
    _settings_session(p)
    assert p.a.sys_canvas.font_scale > 1 and "shift" in p.kinds, p.kinds


def test_a_move_that_leaves_pictures_undrawn_pays_whatever_the_copy_costs(tmp_path):
    """A picture's rows cost more to draw than any copy (`host_pays`):
    My Art's drawings, dragged on a canvas whose copy costs a whole row's
    raster, still shift where the floor leaves a picture undrawn."""
    p = Pair(tmp_path, "myart", 2)
    p.a.sys_canvas.SHIFT_COST = 1000
    lay = p.a.layout
    del p.kinds[:]
    p.drag(lay.cx + lay.cw // 2, lay.cy + lay.ch * 3 // 4, -lay.ch // 2)
    p.settle()
    assert p.share() > 0


def _console_session(p):
    """The text console: a prompt typed, a line entered and answered, the
    prompt typed again on the frames after that move of the log, and the
    log dragged back and coasting."""
    cx, top, _cw, _ch = p.a.app_content_rect()
    del p.kinds[:]

    def typed(text):
        for ch in text:
            p.both("key_down", ord(ch), 0)
            p.frame()
            p.both("key_up", ord(ch), 0)
            p.frame()
    typed("hello\r")
    typed("ok")
    p.drag(cx + 40, top + 30, 100)
    for _ in range(6):
        p.frame()


@pytest.mark.parametrize("desk", (False, True))
@pytest.mark.parametrize("bufs", (1, 2, 3))
def test_the_text_console_draws_its_prompt_alone(tmp_path, bufs, desk):
    """The text console's page under the FPS chip (`overdrew`), whose log
    the chip misses: a typed prompt's frames draw its rows alone -- on two
    and three buffers moving nothing where the buffer the frame paints holds
    the log (`moy_ui_api_lag`), the frames after a move of it too -- the
    entered line's move of the log (on the frame after Enter, where the
    page's action has run) and a drag of it are shift frames (on a desk the
    drag's finger lies outside the log, so its frames draw rows), and every
    frame is a whole repaint's bytes. On a desk the run's canvas is its
    window's own (`AppFace.holds`), which holds the log whatever the glass's
    buffers do."""
    p = Pair(tmp_path, "console", bufs, desk, chip=True)
    assert p.a.show_fps
    if desk:
        assert p.a.run.player.face.holds(p.a.run.canvas)
    _console_session(p)
    k = p.kinds
    assert k[:11] + k[12:16] == ["rows"] * 15, k
    assert k[11] == "shift", k
    assert set(k[17:]) == {"rows" if desk else "shift"}, k


_NOTE = "\n".join(["# Plans", "", "- [ ] buy milk"]
                  + ["Line %d of the note, with words enough to wrap past the edge of the paper"
                     % i for i in range(60)])


@pytest.mark.parametrize("desk", (False, True))
@pytest.mark.parametrize("bufs", (1, 2, 3))
def test_a_notes_fling_coasts_on_painted_frames_and_a_key_draws_rows(tmp_path, bufs, desk):
    """Notes' note is a text editor on its page (`ui.text_editor`): a
    fling of it coasts on frames the console paints with no input, each a
    shift frame, and a key typed into it draws the rows it changed, never
    the page whole -- every frame a whole repaint's bytes. (The first key
    brings the caret, left at the top, back into view: a jump past the
    view's height, which draws whole.)"""
    p = Pair(tmp_path, "notes", bufs, desk)
    sx, sy, sw, sh = p.a.run.player.tree.engine.view("note")[:4]
    if desk:
        ox, oy, _w, _h = p.a.wm.windows["desktop"].content_rect()
        sx += ox
        sy += oy
    for ws in (p.a, p.b):
        ws.pointer.hovers = False       # a finger, which flings; a mouse selects
    del p.kinds[:]
    p.drag(sx + sw // 2, sy + sh * 4 // 5, -sh // 2, steps=2)
    k = len(p.kinds)
    p.settle(60)
    coast = p.kinds[k:]
    assert len(coast) >= 4 and coast[:4] == ["shift"] * 4, p.kinds
    top = p.a.run.player.ns["ed"].ed.top
    assert top > 0, top
    del p.kinds[:]
    for ch in "hello":
        p.both("type_char", ord(ch))
        p.frame()
        p.frame(idle=True)
    assert p.kinds[1:] and set(p.kinds[1:]) == {"rows"}, p.kinds


@pytest.mark.parametrize("cost", (None, 900))
@pytest.mark.parametrize("bufs", (1, 2, 3))
def test_a_note_whose_view_costs_more_to_copy_than_draw_draws_its_rows(tmp_path, bufs, cost):
    """Key steps past the foot of Notes' text view move the view inside its
    page a row a step. Where the canvas's copy costs less than the view's
    rows to draw (`SHIFT_COST` None: unknown) each such step is a shift
    frame; where it costs about as much (a P4 window's in-place copy, 900)
    the page holds still and the view's rows draw, every one -- and every
    frame is a whole repaint's bytes."""
    p = Pair(tmp_path, "notes", bufs)
    p.a.sys_canvas.SHIFT_COST = cost
    del p.kinds[:]
    p.keys("down", 30)
    p.settle(5)
    moved = p.kinds[12:60]
    if cost is None:
        assert moved.count("shift") >= 20, p.kinds
    else:
        # a step's key lands before its frame begins, so the frame it owes
        # after has nothing to draw: painted, it runs no pass (None)
        assert set(moved) - {None} == {"rows"}, p.kinds


def test_an_overlay_over_the_console_log_moves_none_of_it(tmp_path):
    """Where what the console draws over the page after its pass meets
    the log (the HUD's card, `overdrew`), no frame moves the buffers it
    lies in: a frame that moves nothing draws what lies under it again
    (its floor takes it), one that would move it draws whole, and every
    frame is a whole repaint's bytes."""
    p = Pair(tmp_path, "console", 2, chip=True)
    cx, top, _cw, _ch = p.a.app_content_rect()
    for ws in (p.a, p.b):
        def over(ws=ws):
            ws.run.canvas.rect(cx + 100, top + 60, 60, 30, 3)
            ui_draw.overdrew(cx + 100, top + 60, 60, 30)
        ws.perf_ui.draw = over
    _console_session(p)
    assert "shift" not in p.kinds[1:], p.kinds


class _NoMark:
    """An app's damage role that marks nothing: a change made under it
    reaches the next frames by the page's gen alone, as one that came from
    the store would."""

    def __init__(self, d):
        self._d = d

    def __getattr__(self, name):
        return getattr(self._d, name)

    def all(self):
        pass

    def again(self):
        pass


def _app(ws, app):
    a = ws.app(app)
    return getattr(a, "_inst", a)


def _shown_story(sb):
    """The story whose card shows most and holds no focus: the frames after
    a change to it move its pixels unless its gen moves."""
    x, y, w, h = sb._surf.content_rect()
    cur = sb.state().cur
    best, most = None, 0
    for e in sb.stories:
        b = sb._ui.box(e["name"] + "/open")
        if b is None or e["name"] == cur:
            continue
        shows = min(b[1] + b[3], y + h) - max(b[1], y)
        if shows > most:
            best, most = e, shows
    assert best is not None, "no story's card shows"
    return best


def _story_renamed(ws):
    sb = _app(ws, "storybook")
    sb._menu_story = _shown_story(sb)
    sb.typed = "Renamed"
    sb._rename_done()


def _story_turned(ws):
    """Storybook: a shown story's first page turned over, another slide
    first; the app's next frame fills its page."""
    from runtime import story_doc as D
    sb = _app(ws, "storybook")
    e = _shown_story(sb)
    doc = D.copy(e["doc"])
    doc["slides"].insert(0, D.layout_slide("blank", 9))
    e["doc"] = doc
    sb.fill_owed = True


CHANGES = {"story renamed": ("storybook", _story_renamed),
           "story page turned": ("storybook", _story_turned)}


@pytest.mark.parametrize("bufs", (1, 2, 3))
@pytest.mark.parametrize("change", sorted(CHANGES))
def test_a_change_the_page_shows_moves_its_gen(tmp_path, change, bufs):
    """What a page shows changed with no mark of the app's: the page's gen
    moves, so the frames after it draw it again, not the last frame's pixels
    moved."""
    app, fn = CHANGES[change]
    p = Pair(tmp_path, app, bufs)
    lay = p.a.layout
    p.drag(lay.cx + lay.cw // 2, lay.cy + lay.ch * 3 // 4, -lay.ch, steps=3)
    p.settle()
    for ws in (p.a, p.b):
        a = _app(ws, app)
        d = a._damage
        a._damage = _NoMark(d)
        try:
            fn(ws)
        finally:
            a._damage = d
    for _ in range(3):
        p.frame()
    p.settle()
    p.keys("down", 2)
    p.keys("up", 1)
    p.settle()


@pytest.mark.parametrize("bufs", (1, 2, 3))
def test_a_picture_that_changes_draws_into_every_buffer(tmp_path, bufs):
    """My Art's drawings written anew, on a page at rest and on one a finger moves: the frame its
    picture arrives on moves the rest (`moy_ui_api_shift_over`), and each buffer that was not
    painted then shows it too."""
    p = Pair(tmp_path, "myart", bufs)
    n = [0]

    def same():
        """The two have made the same pictures: one makes its next between frames, as its frame
        left it time, so a new one may show a frame sooner on the other."""
        a, b = (_app(ws, "myart").engine.pics.x.pics_stats()[0] for ws in (p.a, p.b))
        return a == b

    def anew():
        n[0] += 1
        at = 17 - n[0] % 5                      # (the newest stand first)
        for ws in (p.a, p.b):
            moy_carts.save_file("drawings", "Drawing %02d" % at, moy_carts.encode_moyimg(
                32, 24, bytes([1 + n[0] % 50]) * 768), ws.carts_root)
            assert _app(ws, "myart").engine.pics.forget_store("drawings/drawing_%02d" % at), at

    lay = p.a.layout
    x, y = lay.cx + lay.cw // 2, lay.cy + lay.ch * 3 // 4
    for _ in range(5):
        p.frame(check=same)
    for rest in (1, 2, 3, 4, 5):
        anew()
        for _ in range(rest):
            p.frame(check=same)
    p.both("touch", x, y)
    p.frame(check=same)
    del p.kinds[:]
    for i in range(1, 24):
        if i % 3 == 1:
            anew()
        p.both("touch_drag", x, y - (4 * i if i < 12 else 88 - 4 * i))
        p.frame(check=same)
    p.both("touch_up")
    assert p.share() > 0.5, p.kinds
    p.settle(12)


@pytest.mark.parametrize("bufs", (1, 2, 3))
def test_a_storys_view_draws_its_slide_once_and_takes_its_steppers_press(tmp_path, bufs):
    """Storybook's view of a story on the handheld: the frames after it
    opens leave its canvas outside their floor, so its draw is not asked
    (a canvas handed no rect drew its slide off at the page's corner) and a
    press on its stepper still lands on it (its rect is where it stands,
    not the 0s of a pass that left it undrawn): every frame holds to a
    whole repaint's bytes, and the press turns the page on both."""
    p = Pair(tmp_path, "storybook", bufs)
    for ws in (p.a, p.b):
        sb = _app(ws, "storybook")
        e = next(e for e in sb.stories if len(e["doc"]["slides"]) > 1)
        sb._open_story(e, "view")
        sb.owe()
    for _ in range(8):
        p.frame()
    sb = _app(p.a, "storybook")
    x, y, w, h = sb.engine._x.rect("view")
    assert w > 0 and h > 0, "the view's rect after its undrawn frames: %r" % ((x, y, w, h),)
    x, y, w, h = sb.engine._x.rect("stepper#1")
    p.both("touch", x + w * 3 // 4, y + h // 2)
    p.frame()
    p.both("touch_up")
    for _ in range(4):
        p.frame()
    assert [_app(ws, "storybook").cur for ws in (p.a, p.b)] == [1, 1]
    assert "rows" in p.kinds or "shift" in p.kinds


# The Editor's tabs on the verbs (docs/history/scroll_and_text_2026-10.md §15 P5).
# A cart's picker of pictures (Star Catcher's, Space Desktop's) is a part with no
# gen: its page draws whole, and its frames are held to a whole draw's alone.
EDITOR_TABS = ("editor cards Coin Quest", "editor cards Bench", "editor cards Star Catcher",
               "editor cards Space Desktop", "editor blocks Coin Quest", "editor blocks Bench",
               "editor music Sky Run", "editor music Coin Quest")
_PICTURES = ("editor cards Star Catcher", "editor cards Space Desktop")


@pytest.mark.parametrize("bufs", (1, 2, 3))
@pytest.mark.parametrize("app", EDITOR_TABS)
def test_an_editor_tabs_key_steps_draw_rows_byte_for_byte(tmp_path, app, bufs):
    p = Pair(tmp_path, app, bufs)
    del p.kinds[:]
    p.keys("down", 6)
    p.keys("up", 3)
    if "blocks" in app or "music" in app:
        p.keys("down", 14)              # the rows scroll by whole rows
        p.keys("up", 14)
    if "music" in app:
        p.keys("right", 4)              # the step's value: its row alone
        p.keys("left", 2)
    p.settle()
    if app not in _PICTURES:
        assert p.share() > 0.5, "%s shifted or drew rows on %.2f of its painted frames: %r" % (
            app, p.share(), p.kinds)


# Pages whose tabs Q and E step (`InputPolicy.tab_step`), as Pair sets each up.
TAB_PAGES = ("handbook", "jukebox", "settings", "editor cards Coin Quest")


@pytest.mark.parametrize("bufs", (1, 2, 3))
@pytest.mark.parametrize("app", TAB_PAGES)
def test_a_tab_stepped_by_its_key_draws_as_a_whole_repaint(tmp_path, app, bufs):
    """E twice and Q once, typed alone, each frame after held to a whole
    repaint's bytes. The Handbook's part tab hands focus to the new part's
    rows a frame after the switch; the hints band stays through that frame
    (a focus in passage keeps it, moy_uitree_walk.c's placed_hints), so on
    a page with a band every painted frame of the step draws it where it
    was. The Handbook's page carries a gen here, as a placed page's with
    one (Settings' rows) does."""
    p = Pair(tmp_path, app, bufs)
    if app == "handbook":
        for ws in (p.a, p.b):
            ws.app("handbook").engine._gen_on = True
    eng = getattr(p.a.app(app.split()[0]), "engine", None) if app != "settings" else None
    band = eng.band_rect() if eng is not None else None

    def frame(idle=False):
        p.frame(idle=idle)
        if band is not None and p.a.painted:
            assert eng.band_rect() == band, "frame %d drew the band at %r, not %r" % (
                p.n, eng.band_rect(), band)

    for key in (0x65, 0x65, 0x71):
        p.both("type_char", key)
        frame()
        frame(idle=True)
        for _ in range(4):
            frame()
    p.keys("down", 2)
    p.settle()


def _badges():
    """Six games of seven badges each, found, under way and locked: a page
    of cards taller than the glass."""
    out, n = [], 0
    for g in range(6):
        bs = []
        for j in range(7):
            n += 1
            goal = 5 if j % 3 == 1 else 0
            bs.append(("b%d" % n, "Badge %d" % n, "star", "Do it %d times" % n, goal, j == 5,
                       20261001 + j if j % 3 == 0 else None, 2 if goal else 0))
        out.append(("game%d" % g, "Game %d" % g, tuple(bs)))
    return tuple(out)


def test_a_cards_drag_draws_none_of_the_cards_it_moved(tmp_path):
    """Achievements' cards dragged: a shift frame moves the cards it keeps
    and draws only what the move uncovered. A row of marked pixels across
    the middle of the page moves with them, unpainted; a card that drew its
    picture again every frame (no picture gen: the engine's tile) paints
    over its part of the row."""
    ws = _console(tmp_path, "settings", True)
    groups = _badges()
    ws.ach.groups = lambda: groups
    ws.settings_layer.open_page("achievements")
    drv = host_app.ConsoleDriver(ws)
    for _ in range(10):
        _NOW[0] += 33
        drv.frame(_DT)
    cv, lay = ws.sys_canvas, ws.layout
    w = cv.w
    y0 = lay.cy + lay.ch // 2
    xs = range(lay.cx + 4, lay.cx + lay.cw - 4, 2)
    mark = b"\x5a\xa5"
    x = lay.cx + lay.cw // 2
    drv.touch(x, lay.cy + lay.ch * 3 // 4)
    _NOW[0] += 33
    drv.frame(_DT)
    kept = []
    for i in range(1, 7):
        buf = cv._buf
        for xx in xs:
            buf[(y0 * w + xx) * 2:(y0 * w + xx) * 2 + 2] = mark
        drv.touch_drag(x, lay.cy + lay.ch * 3 // 4 - 3 * i)
        _NOW[0] += 33
        ws.mark_dirty()
        drv.frame(_DT)
        if ws.frame_change != "shift":
            continue
        buf = bytes(cv._buf)
        kept.append(max(sum(buf[(y * w + xx) * 2:(y * w + xx) * 2 + 2] == mark for xx in xs)
                        for y in range(y0 - 20, y0 + 1)))
    drv.touch_up()
    assert kept, "the drag shifted no frame"
    assert min(kept) == len(xs), "a shift frame painted over %d of the %d marked pixels it moved" % (
        len(xs) - min(kept), len(xs))


@pytest.mark.parametrize("bufs", (1, 2, 3))
@pytest.mark.parametrize("page", ("achievements", "licences", "tz"))
def test_a_page_closed_twice_leaves_the_rows_on_the_glass(tmp_path, page, bufs):
    """Settings in a desk window on a glass of `bufs` buffers presented in
    turn, painted when the console's gate says: a page opened from its rows
    and closed, twice. Each close settles on the same picture, the rows
    focused on the page's row, never the page left standing in the window."""
    ws = _console(tmp_path, "settings", True, desk=True)
    drv = host_app.ConsoleDriver(ws)
    root = ws.sys_canvas
    root.RETAINED_FRAMES = bufs
    held = [bytes(root._buf)]

    def settle():
        for _ in range(60):
            _NOW[0] += 33
            ws.pointer.visible = False
            k = ws.frame_state.frames_drawn
            drv.frame(_DT)
            if ws.frame_state.frames_drawn != k:
                held.append(bytes(root._buf))
                if bufs > 1:
                    root._comp.last = held[-1]
                    root._buf[:] = held[-bufs] if len(held) > bufs else held[0]

    settle()
    closed = []
    for _ in range(2):
        ws.settings_layer.open_page(page)
        settle()
        drv.press("b")
        settle()
        assert ws.settings_layer.page is None
        closed.append(held[-1])
    if closed[0] != closed[1]:
        w = root.w
        at = next(i for i in range(0, len(closed[0]), 2) if closed[0][i:i + 2] != closed[1][i:i + 2]) // 2
        raise AssertionError("the second close left the glass unlike the first at (%d, %d)"
                             % (at % w, at // w))


def test_a_rows_frame_lags_the_buffer_only_inside_its_region():
    """`moy_ui_api_lag`: the buffer a frame paints, two buffers presented in
    turn, lags the frame before only in the rows that frame's floor drew,
    and only inside its region R. Outside R it drew whole (a page changed
    under it: a push, a switch), so a region reaching past it lags whole."""
    import ctypes as c
    bands, slots, f = 3, 4, 10
    hist = (c.c_int32 * (slots * (6 + 2 * bands)))()
    at = (f - 1) % slots * (6 + 2 * bands)
    hist[at:at + 8] = [f - 1, 1, 8, 64, 312, 204, 100, 120]   # frame, rows, R, a band
    out = (c.c_int32 * (2 * bands * slots))()

    def lag(r):
        return _C.lib.moy_ui_api_lag(hist, slots, bands, f, 2, (c.c_int32 * 4)(*r), out,
                                     len(out) // 2)

    assert lag((8, 64, 304, 140)) == 1
    assert tuple(out[:2]) == (100, 120)
    assert lag((0, 28, 320, 168)) == -1
