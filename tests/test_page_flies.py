"""An app's page on a P4's desk is copied onto the glass after the frame's last write, while the
next frame is made (`WindowPaint._page_onto`), and the run waits for the copy before it draws again
(`land`; moy_ui_run.c's begin). Here the copy lands as late as it may: at the wait, out of what the canvas holds then. Each
presented picture of a session is held, once its copy has landed, to the same session's on a desk that
draws every page whole and copies it at once."""
import ctypes
import hashlib
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import test_app_page_rest as rest  # noqa: E402
from runtime import lua_binding  # noqa: E402
from ws_helpers import (build_desktop_ws, hold_ticks, make_drv, no_unlock_banner,  # noqa: E402
                        open_cart, settle_badges)

FRONTS = ("compiled", "lua", "python")
# The list again, under a field that brings the on-screen keyboard and a button that asks.
ASKS = rest.PY_LONG.replace('n=0))', 'n=0), name="", asked="")').replace('ui.label("Above the list")', '''ui.field("Name", "name")
                ui.button("ask")''').replace('ui.hook(', '''
def ask():
    s.asked = "yes"


def cancel():
    s.asked = ""


ui.action("ask", "Ask", ask)
ui.action("cancel", "Cancel", cancel)
ui.hook(''') + '''        with ui.dialog("Sure?", ["cancel"], shown="asked=yes"):
            ui.label("A question over the list")
'''
UPRIGHT = {"sys_size": (800, 1280), "panel_diagonal_in": 10.1, "font_scale": 1}
BUFS = 3
STEP = 25                       # ms a frame: whole, so no session's clock hands the next one a part of one
_NOW = [100000]


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    hold_ticks(monkeypatch, _NOW, us=True)
    yield
    lua_binding._lib().hl_page_land(None)


class Desk:
    """One session on an upright P4's desk, `BUFS` buffers presented in turn. `late`: a page's copy is
    kicked and lands at the wait; else every page is drawn whole, or with `late` None as the late
    desk's, and copied as it is composited."""

    def __init__(self, root, front, late, full=True, text=None):
        from runtime import host_app
        _NOW[0] = 100000
        carts = str(root / "carts")
        host_app.moy_carts.ensure_dirs(carts)
        title = rest._install(carts, root, front, True, text=text)
        self.ws = ws = build_desktop_ws(root, **UPRIGHT)
        ws.use_inputs([("touch", "touch")])
        no_unlock_banner(ws)
        ws.bar_layer.clock_text = lambda: "10:30"
        ws.wallpaper.is_animating = lambda dt: False
        ws.pointer.visible = False
        settle_badges(ws)
        ws.toast_until = 0
        self.drv = make_drv(ws)
        self.glass = sc = ws.wm.root_canvas
        sc.RETAINED_FRAMES = BUFS
        self.shown = [bytes(sc._buf)]
        self.pictures = []          # what every loop pass left on the glass, by its hash
        self.due = None             # the stamp registered this frame
        self.fly = None             # ...and kicked, with the picture it lands in
        self.kicks = 0
        open_cart(ws, title)
        if late:
            sc.blit_strip_async = self.register
            sc.stamp_fence = self.land
            self._c_land = ctypes.CFUNCTYPE(None)(self.land)        # moy_ui_run.c's wait
            lua_binding._lib().hl_page_land(self._c_land)
            for verb in ("copy_last", "copy_last_into", "shift_last"):      # each waits for it too
                setattr(sc, verb, self._after(getattr(sc, verb)))
        elif late is not None:
            ws.run.player.face.holds = lambda cv: False
        for _ in range(60):
            if "desktop" in ws.wm.windows:
                break
            self.passes(1)
        win = ws.wm.windows["desktop"]
        if bool(win.full()) != full:
            ws.wm.full_key()
        assert bool(win.full()) == full
        self.passes(40)

    def _after(self, verb):
        def call(*a):
            self.land()
            return verb(*a)
        return call

    def register(self, gc, x, y, rx, ry, rw, rh):
        assert self.due is None, "two stamps a frame: the compositor keeps one"
        self.due = (gc, x, y, rx, ry, rw, rh)
        return True

    def land(self):
        """The copy's end, out of what the canvas holds by now."""
        if self.fly is None:
            return
        ((gc, x, y, rx, ry, rw, rh), shot), self.fly = self.fly, None
        w = self.glass.w
        for r in range(ry, ry + rh):
            a, b = (r * w + rx) * 2, ((r - y) * gc.w + rx - x) * 2
            shot[a:a + rw * 2] = gc._buf[b:b + rw * 2]

    def _note(self, landed):
        """The passes whose picture is whole by now, hashed."""
        fly = None if landed or self.fly is None else self.fly[1]
        for i in range(len(self.pictures) - 1, -1, -1):
            p = self.pictures[i]
            if isinstance(p, str):
                break
            if p is not fly:
                self.pictures[i] = hashlib.sha1(p).hexdigest()

    def frame(self):
        _NOW[0] += STEP
        ws, sc, h = self.ws, self.glass, self.shown
        ws.pointer.visible = False
        k = ws.frame_state.frames_drawn
        self.drv.frame(STEP / 1000)
        self._note(False)
        if ws.frame_state.frames_drawn != k:
            shot = bytearray(sc._buf)
            if self.due is not None:
                self.land()
                self.fly, self.due = (self.due, shot), None
                self.kicks += 1
            self._note(False)
            h.append(shot)
            sc._comp.last = shot
            sc._buf[:] = h[-BUFS] if len(h) > BUFS else h[0]
            del h[:-BUFS]
        self.pictures.append(h[-1])

    def passes(self, n):
        for _ in range(n):
            self.frame()

    def drag(self, dy, steps, release=True):
        x, y, w, h = self.ws.wm.windows["desktop"].content_rect()
        x, y = x + w // 2, y + int(h * (0.75 if dy < 0 else 0.3))
        self.drv.touch(x, y)
        self.frame()
        for k in range(1, steps + 1):
            self.drv.touch_drag(x, y + dy * k // steps)
            self.frame()
        if release:
            self.drv.touch_up()
            self.frame()

    def tap_widget(self, name):
        from runtime import shell_layout
        lay = self.ws.wm.root_ctx.layout
        i, (x, y, w, h) = shell_layout.cell_of(lay.bars, name)
        bx, by = lay.bars[i][1][:2]
        self.drv.click(bx + x + w // 2, by + y + h // 2)

    def end(self):
        self.passes(30)
        self.land()
        self._note(True)
        lua_binding._lib().hl_page_land(None)
        self.ws.spine.exit()
        return self.pictures


def both(tmp_path, front, session, full=True, text=None, against=False):
    """`session` on the desk whose copies land late and on the one `against` names (`Desk`'s late): the
    same picture after every loop pass. The first desk."""
    late = Desk(tmp_path / "late", front, True, full, text)
    session(late)
    got = late.end()
    whole = Desk(tmp_path / "whole", front, against, full, text)
    session(whole)
    want = whole.end()
    assert len(got) == len(want)
    bad = [i for i in range(len(want)) if got[i] != want[i]]
    assert not bad, "%d of %d pictures differ, the first after pass %d" % (len(bad), len(want), bad[0])
    assert len(set(want)) > 20 and not whole.kicks
    return late


@pytest.mark.parametrize("full", (True, False))
@pytest.mark.parametrize("front", FRONTS)
def test_every_picture_of_a_swipe_is_the_page_drawn_whole(tmp_path, front, full):
    def session(d):
        for dy in (-500, -240, 500, 180):
            d.drag(dy, 24)
            d.passes(30)                    # the fling, and what it comes to
    assert both(tmp_path, front, session, full).kicks > 60


@pytest.mark.parametrize("widget", ("clock", "menu"))
@pytest.mark.parametrize("front", FRONTS)
def test_what_opens_over_a_swiped_page_lies_over_it(tmp_path, front, widget):
    """The control center and the system menu, opened in the middle of a fling and closed again: no
    copy is under way while something lies over the page, and it is after."""
    seen = []

    def session(d):
        d.drag(-300, 6)
        d.passes(2)
        d.tap_widget(widget)
        d.passes(1)
        assert d.ws.sysmenu.open
        k = d.kicks
        d.passes(10)
        seen.append(d.kicks - k)
        d.tap_widget(widget)
        d.passes(12)
        assert not d.ws.sysmenu.open
        k = d.kicks
        d.drag(200, 12)
        seen.append(d.kicks - k)
    both(tmp_path, front, session, full=False)      # its bar has them
    assert seen[0] == 0 and seen[1] > 8 and seen[2:] == [0, 0], seen


def test_the_keyboard_and_a_dialog_over_a_swiped_page(tmp_path):
    """The on-screen keyboard comes up over a list that swipes under it, and a dialog of the page's
    own opens over its fling."""
    seen = []

    def session(d):
        ws = d.ws
        x, y = ws.wm.windows["desktop"].content_rect()[:2]

        def tap(at):
            d.drv.click(x + at[0], y + at[1])
            d.passes(6)
        d.drag(-200, 8)
        tap((300, 30))
        assert ws.osk.shown
        d.drag(-120, 12)
        d.passes(20)
        ws.osk.hide()
        d.passes(6)
        assert not ws.osk.shown
        d.drag(160, 8)
        tap((56, 64))
        assert ws.run.player.tree.engine.dialog_shown()
        k = d.kicks
        d.drag(-100, 6)
        d.drv.press("b")
        d.passes(8)
        assert not ws.run.player.tree.engine.dialog_shown()
        d.drag(-100, 8)
        seen.append(d.kicks - k)
    assert both(tmp_path, "python", session, text=ASKS).kicks > 20, seen


@pytest.mark.parametrize("front", FRONTS)
def test_a_run_that_ends_waits_for_its_copy(tmp_path, front):
    d = Desk(tmp_path, front, True)
    d.drag(-60, 1, release=False)
    assert d.fly is not None and d.ws.wm.flies
    d.ws.spine.exit()
    assert d.fly is None and not d.ws.wm.flies


# Two pages side by side, the first a list with a button of its own.
BESIDE = '''ui.app("Keys", { icon = "calc" })
S = ui.state { n = 0, away = false }
ui.action("count", "Count", function() S.n = S.n + 1 end, { keys = { "c" } })
ui.action("over", "Over", function() S.away = true ui.push("right") end,
          { keys = { "role:swipe_left" }, when = "!away", off = "hide" })
ui.action("home", "Home again", function() S.away = false ui.pop() end,
          { keys = { "role:swipe_right" }, when = "away", off = "hide" })
ui.page("home", function()
  ui.group("Home", function() ui.link("count") ui.link("over") ui.label("{n} taps")
    for i = 1, 60 do ui.label("Row " .. i) end end)
end, { title = "Home", beside = { "", "right" } })
ui.page("right", function()
  ui.group("", { look = "card" }, function() ui.label("{n} taps") for i = 1, 9 do ui.label("Right " .. i) end end)
end, { title = "Right", beside = { "home", "" } })
'''


@pytest.mark.parametrize("flung", (True, False))
@pytest.mark.parametrize("front", FRONTS)
def test_every_picture_of_a_dragged_window_holds_its_page(tmp_path, front, flung):
    """The window dragged by its title, its page at rest or in the middle of a fling: its copy is
    kicked every frame, and a page at rest that has no tick of its own stands."""
    ticks = []

    def session(d):
        if flung:
            d.drag(-300, 6)
        win = d.ws.wm.windows["desktop"]
        x, y = win.x + win.w // 3, win.y + win.title_h // 2
        p, real, n = d.ws.run.player, d.ws.run.player.tick, [0]
        p.tick = lambda *a, **k: (n.__setitem__(0, n[0] + 1), real(*a, **k))[1]
        d.drv.touch(x, y)
        d.frame()
        for k in range(1, 41):
            d.drv.touch_drag(x + 3 * k, y + 2 * k)
            d.frame()
        assert d.ws.wm._drag is not None
        ticks.append(n[0])
        d.drv.touch_up()
        d.passes(6)
        d.drag(-200, 6)
        del p.tick
    late = both(tmp_path, front, session, False)
    assert late.kicks > 40
    if front == "python" and not flung:
        assert ticks[0] <= 8 and ticks[1] >= 40, ticks


def test_a_page_stands_while_its_window_trails_the_finger(tmp_path):
    """A window that does not keep up with the finger (a board's trails it by a pixel or two, one
    held at the bar stays behind) moves under it, and its page is still told of no pointer."""
    ticks = []

    def session(d):
        win = d.ws.wm.windows["desktop"]
        x, y = win.x + win.w // 3, win.y + win.title_h // 2
        p, real, n = d.ws.run.player, d.ws.run.player.tick, [0]
        p.tick = lambda *a, **k: (n.__setitem__(0, n[0] + 1), real(*a, **k))[1]
        d.drv.touch(x, y)
        d.frame()
        for k in range(1, 41):
            d.drv.touch_drag(x + 3 * k, 2 + k % 5)
            d.frame()
        assert d.ws.wm._drag is not None
        ticks.append(n[0])
        d.drv.touch_up()
        d.passes(6)
        del p.tick
    both(tmp_path, "python", session, False)
    assert ticks[0] <= 8, ticks


@pytest.mark.parametrize("gap", (0, 1, 2))
@pytest.mark.parametrize("by", ("the list", "a button", "a tap"))
def test_a_page_that_slides_away_as_its_copy_is_due(tmp_path, by, gap):
    """The slide's first frame, `gap` passes after the page last changed: the glass's other buffers still
    lag that change, and what is owed to them does not land over the picture the slide painted, be it
    the page before the finger pressed its button or one a tap already moved along."""
    slid = []

    def session(d):
        ws, sl = d.ws, d.ws.screens.slide
        d.glass.PAGE_SLIDE = True
        d.passes(40)
        x, y, w, h = ws.wm.page_rect()
        for _ in range(3):
            d.drv.click(x + 60, y + 40)             # the button, which counts up in the row under it
            d.passes(1 + gap)
            if by == "a tap":
                d.drv.click(x + 60, y + 68)
                d.frame()
            else:
                for k in range(9):
                    at = y + 40 if by == "a button" else y + h // 2
                    (d.drv.touch_drag if k else d.drv.touch)(x + w * 3 // 4 - w // 2 * k // 8, at)
                    d.frame()
                    slid.append(sl.phase == 3)
                d.drv.touch_up()
            for _ in range(40):
                d.frame()
                slid.append(sl.phase == 3)
            assert sl.phase == 0 and ws.run.player.face.page_key()
            for k in range(9):                      # and back
                (d.drv.touch_drag if k else d.drv.touch)(x + w // 4 + w // 2 * k // 8, y + h // 2)
                d.frame()
            d.drv.touch_up()
            d.passes(40)
    late = both(tmp_path, "lua", session, text=BESIDE, against=None)
    assert late.kicks > 3 and sum(slid) > 6, sum(slid)
