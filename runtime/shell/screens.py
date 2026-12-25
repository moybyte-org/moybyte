# Map (grep -n a name to jump there):
#   Screens           the screens the console switches between, in order
#   Screens.go        show screen i, sliding where the board holds the frames
#   Screens.swipe     a sideways swipe along the top bar
#   Slide             the short horizontal slide between two screens
"""Full-screen switching: each full-screen app is a screen of its own
(owner, 2026-12-06).

THE SCREENS. Screen one is the desk (the home on a handheld); then each
full-screen window on a desk, or each running game and app cart on a
handheld (every one runs full screen there), in the order they first
became screens. The desk's window manager, or a handheld's running set
(`Procs`), says which are screens (`screen_list`), which one shows
(`screen_now`) and how to show one (`screen_go`): on a desk a screen is shown by hiding every other
full-screen window to its chip and bringing it to the front, the desk by
hiding them all; on a handheld by `Procs.switch` and `Procs.minimise`. A
P4 in console mode has no screens.

THE INPUTS. Super+Left and Super+Right (`InputRouter._window_key`), the
console's key held with a pad's L or R, which type the tab keys
(`InputRouter._start_chord`), a sideways swipe along the top bar (`swipe`,
after the two-finger recogniser, never on a game), and a tap on the bar's
indicator (`bar_ui`'s `scr` row, the full-screen row's in `wm_strip_ui`).
The ends do not wrap.

THE SLIDE. Where the glass canvas names a slide's length (`SLIDE_MS`, which
a P4 board names: absent, a cut) and has the last frame's buffer to copy
from (`copy_last_into`), the outgoing frame and the first frame of the
incoming screen are held in two layers of the glass's size and slid across
(`Slide`): the outgoing frame copied out of the buffer the glass showed, the
incoming one out of the buffer its first frame drew, both through the
engine's copies (`copy_last_into`, `copy_into`, `blit_strip_rect`). The
slide's frames draw nothing else and count as painted frames; the frame after
the last draws every buffer whole again (`glass_void` on the window
manager). A press ends the slide (`Workstation.frame`): the screen it is
for draws, and hears it, in that frame. Where the layers find no room it cuts.
"""

import moy_mem as _mem
from ticks import _ticks_ms, _ticks_diff
import ui_draw as _ui_draw
import shell_layout as _SL

# A swipe along the bar: this many px of the font scale sideways, at least
# twice its travel across, takes the press.
SWIPE_FS = 40


def _ease(p):
    """Ease-out (quadratic) over p in 0..1024."""
    q = 1024 - p
    return 1024 - q * q // 1024


class Slide:
    """The slide between two screens: `arm` before the switch, `capture`
    at the tail of the first frame the incoming screen paints, `frame`
    for each frame after until it ends."""

    def __init__(self, ws):
        self.ws = ws
        self.out = None
        self.inc = None
        self.d = 0
        self.phase = 0          # 0 none, 1 the incoming frame owed, 2 sliding
        self.t0 = 0
        self.cv = None

    def _release(self):
        for lay in (self.out, self.inc):
            rel = getattr(lay, "release", None)
            if rel is not None:
                rel()
        self.out = self.inc = None

    def arm(self, d):
        """The switch about to happen moves `d` (1 the next screen, -1 the
        previous): hold the glass's last frame. False where it cuts."""
        self.end()
        cv = self.ws.glass_canvas
        if (not getattr(cv, "SLIDE_MS", None) or getattr(cv, "copy_last_into", None) is None
                or getattr(cv, "copy_into", None) is None):
            return False
        # Two ledger caches, held through the slide: where the ledger has no
        # headroom for them the switch cuts.
        self.out = cv.new_cache(cv.w, cv.h, _mem.SNAPSHOT).hold()
        self.inc = cv.new_cache(cv.w, cv.h, _mem.SNAPSHOT).hold()
        if not (self.out.live and self.inc.live):
            self._release()
            return False
        cv.copy_last_into(self.out, 0, 0, cv.w, cv.h)
        self.cv = cv
        self.d = d
        self.phase = 1
        return True

    def capture(self):
        """The tail of the incoming screen's first painted frame: its buffer
        into the second layer, and the slide's first step over it."""
        self.cv.copy_into(self.inc)
        self.t0 = _ticks_ms()
        self.phase = 2
        self._compose(0)

    def _compose(self, p):
        """Step `p` (0..1024) of the slide onto the glass's buffer."""
        cv = self.cv
        w, h = cv.w, cv.h
        off = _ease(p) * w // 1024
        if self.d > 0:
            cv.blit_strip_rect(self.out, -off, 0, 0, 0, w - off, h)
            cv.blit_strip_rect(self.inc, w - off, 0, w - off, 0, off, h)
        else:
            cv.blit_strip_rect(self.out, off, 0, off, 0, w - off, h)
            cv.blit_strip_rect(self.inc, off - w, 0, 0, 0, off, h)

    def frame(self):
        """One frame of the slide; False once it has ended, the frame then
        the console's to draw whole."""
        ws = self.ws
        ms = self.cv.SLIDE_MS
        t = _ticks_diff(_ticks_ms(), self.t0)
        if t >= ms:
            self.end()
            return False
        self._compose(t * 1024 // ms)
        ws.comp.flush()
        ws.frame_state.frames_drawn += 1
        return True

    def end(self):
        """The slide over (or never started): its layers given back, and
        every buffer drawn whole again."""
        if self.phase == 0 and self.out is None:
            return
        self.phase = 0
        self._release()
        self.cv = None
        ws = self.ws
        void = getattr(ws.wm, "glass_void", None)
        if void is not None:
            void()
        ws.mark_dirty()


class Screens:
    """The console's screens (`ws.screens`): their order, the switch and
    its slide, the bar swipe."""

    def __init__(self, ws):
        self.ws = ws
        self._order = []
        self.slide = Slide(ws)
        self.shown = ()             # the indicator's rows the bar was last handed
        self._sx = self._sy = 0     # a bar press's start
        self.swiping = 0            # 0 none, 1 a bar press watched, 2 taken (to its lift)

    def _src(self):
        """Who keeps the screens: a handheld's running set, else the desk's
        window manager."""
        procs = self.ws.procs
        return procs if procs.handheld() else self.ws.wm

    def order(self):
        """The screens after the first, in order: tokens the window manager
        hands out (its windows, its runs); None where there are none to
        switch (console mode on a P4)."""
        live = self._src().screen_list()
        if live is None:
            del self._order[:]
            return None
        order = self._order
        i = 0
        while i < len(order):
            if order[i] in live:
                i += 1
            else:
                order.pop(i)
        for t in live:
            if t not in order:
                order.append(t)
        return order

    def hand(self, old, new):
        """Token `new` takes `old`'s place among the screens, one app's
        screen handed to the next (`WindowedWM.hand_screen`); after the
        last where `old` is none of them."""
        order = self._order
        if new in order:
            order.remove(new)
        if old in order:
            order[order.index(old)] = new
        else:
            order.append(new)

    def current(self, order=None):
        """The index of the screen that shows (0: the desk or the home)."""
        if order is None:
            order = self.order()
        if not order:
            return 0
        now = self._src().screen_now()
        return order.index(now) + 1 if now is not None and now in order else 0

    def count(self):
        order = self.order()
        return 0 if order is None else len(order) + 1

    def go(self, i):
        """Show screen `i`, sliding toward it where the board holds the
        frames. False where there is no such screen or it shows already."""
        order = self.order()
        if order is None or not 0 <= i <= len(order):
            return False
        cur = self.current(order)
        if i == cur:
            return False
        armed = self.slide.arm(1 if i > cur else -1)
        if not self._src().screen_go(order[i - 1] if i else None):
            if armed:
                self.slide.end()
            return False
        self.ws.mark_dirty()
        return True

    def step(self, d):
        """The screen before (`d` -1) or after (1) the one that shows."""
        order = self.order()
        if order is None:
            return False
        return self.go(self.current(order) + d)

    def tick(self):
        """Once a drawn frame, before it draws: the bar's indicator follows the
        screens (`BarLayer.screens_moved`) where the rows it shows moved, or
        where the bars' rows (`shell_layout.SCREENS`, one for every console
        in the process) are another console's. Allocates nothing while
        nothing that names the screens moved (`screen_moved`)."""
        if self._src().screen_moved():
            rows = self.rows()
            if rows != self.shown:
                self.shown = rows
                self.ws.bar_layer.screens_moved(rows)
                return
        if _SL.SCREENS[0] != self.shown:
            self.ws.bar_layer.screens_moved(self.shown)

    def rows(self):
        """The indicator's rows: (icon, shown) a screen, in order; none
        under two screens."""
        order = self.order()
        if not order:
            return ()
        cur = self.current(order)
        src = self._src()
        out = [("home", cur == 0)]
        for k in range(len(order)):
            out.append((src.screen_icon(order[k]), cur == k + 1))
        return tuple(out)

    def swipe(self):
        """A sideways swipe along the top bar steps the screens: a press on
        the bar (`bar_band`) that travels SWIPE_FS sideways, at least twice
        as far as across, is taken from the surfaces (released where it is,
        tapping nothing, as two fingers take one) and steps once, toward
        where the screen it reveals comes from; the pointer reads up to the
        lift. Before any surface reads the frame's pointer; asked only on a
        frame with a press or while `swiping`."""
        ws = self.ws
        p = ws.pointer
        if p is None:
            return
        if self.swiping == 2:
            if p.down or p.click:
                p.down = p.click = False
                return
            self.swiping = 0
            return
        if p.click and not ws.fingers.taken:
            self.swiping = 1 if self._on_bar(p.x, p.y) else 0
            self._sx, self._sy = p.x, p.y
            return
        if self.swiping != 1:
            return
        if not p.down:
            self.swiping = 0
            return
        dx = p.x - self._sx
        dy = p.y - self._sy
        if abs(dx) < SWIPE_FS * ws.layout.fs or abs(dx) < 2 * abs(dy):
            return
        self.swiping = 2
        _ui_draw.TAKEN[0] = True
        p.down = False
        self.step(-1 if dx > 0 else 1)

    def _on_bar(self, x, y):
        """Whether (x, y) is on the top bar of the screen that shows: a bar
        a theme places along the glass's top, or a full-screen window's row;
        never on a game playing full screen."""
        if self.count() < 2:
            return False
        band = self.ws.wm.bar_band()
        return band is not None and band[0] <= x < band[0] + band[2] and band[1] <= y < band[1] + band[3]
