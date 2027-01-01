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

THE PAGES' SLIDE. An app's page and the one beside it go the same way
(`Slide.page`), under the finger or by the clock: the engine says how far
(native/moy_ui/moy_ui_api.h's THE PAGES' SLIDE), on a glass canvas that names
it (`PAGE_SLIDE`), where the page is alone on its rect. The page that goes is
the run's own canvas, which its frames leave as it is meanwhile; the one that
comes is its picture as it last stood at rest (`Slide.keep`). A page nobody
saw yet has one made while the shown page rests (`Slide._peek`): the app draws
it into its canvas under the picture of the page that shows, for one frame or
as many as its pictures take, and its own again. A page with no picture yet, or no
room for one, comes in as a sketch, the outlines of a page (`Slide._sketch`); a
Python app's pages are never peeked at, so one of those nobody saw does too.
"""

import moy_mem as _mem
from ticks import _ticks_ms, _ticks_diff
import ui_draw as _ui_draw
import shell_layout as _SL

# A page at rest this many quiet frames is copied for the slide that brings it in.
PAGE_QUIET = 20
PEEK_QUIET = 2                  # ...and this many where a page beside it has no picture yet
PEEK_MOST = 8                   # the frames a peek may take
# A picture of a page beside is made again only when a value on that page moved, or some of its own
# pictures were still to come (a cart's cover is made while nothing draws): that one this much later,
# the shown page at rest AGAIN_QUIET frames, and twice as late each time.
PEEK_SOON, PEEK_AGAIN = 3000, 120000
PEEK_ROOM = 500                 # a page there was no room for is asked again this soon, once there is
ROOM_AGAIN = 10000              # ...and the desk's caches make room for one page no sooner than this again
# A page beside that shows another value now (moy_ui_api_pan's `old`) is looked at PEEK_MOVED ms after
# its last look at the soonest, up to PEEK_MOVES where its values move on and on.
PEEK_MOVED, PEEK_MOVES = 1000, 8000
AGAIN_QUIET = 60
_RESERVE, _STEP = 19, 20        # their places in moy_mem.stats()


def _ease(p):
    """Ease-out (quadratic) over p in 0..1024."""
    q = 1024 - p
    return 1024 - q * q // 1024


class Slide:
    """Two pictures that go past one another in a rect of the glass: the
    glass's last frame and the next screen's (`arm` before the switch,
    `capture` at the tail of the first frame the incoming screen paints,
    `frame` for each frame after until it ends), or a running app's page and
    the page beside it (`page`, at the tail of each frame)."""

    def __init__(self, ws):
        self.ws = ws
        self.out = None
        self.inc = None
        self.d = 0
        self.phase = 0          # 0 none, 1 the incoming frame owed, 2 sliding, 3 a page's
        self.t0 = 0
        self.cv = None
        self.rect = (0, 0, 0, 0)
        self.kept = {}          # an app's pages by key: [the picture, the look and the size it was drawn at]
        self.whose = None       # ...the player that shows them
        self.due = 0            # the page drawn since its picture was kept: 1 under a finger alone, 2 else
        self.calm = 0           # ...the quiet frames since
        self._asked = {}        # when the desk's caches were dropped for a page's picture (`_room`)
        self._look = 0          # the look an app's page slides in, and whether it has landed
        self._stood = False
        self._full = 0          # the page whose picture had no room as a finger took it along: until the next press
        self._new = None        # a layer with no picture in it yet (`_new_for`)
        # a peek: the keys of the pages at both sides and of the shown one; the page looked at, its
        # bit in moy_ui_api_pans' word, its frames
        # and the sides whose page shows another value now
        self._want = [0, 0, 0, 0, 0, 0, 0]
        self._missed = {}       # when a peek had no room for a page, which it asks again PEEK_ROOM after
        self._for = None        # the look and the size the pictures are of (`_stamp`)
        self._made = {}         # when each page beside was looked at last, and when its own pictures' turn is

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
        self.rect = (0, 0, cv.w, cv.h)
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

    def _compose(self, off):
        """The rect with the outgoing picture `off` px to the left (to the
        right below 0) and the incoming one beside it."""
        cv = self.cv
        x, y, w, h = self.rect
        a = off if off >= 0 else -off
        if a < w:
            cv.blit_strip_rect(self.out, x - off, y, x if off >= 0 else x + a, y, w - a, h)
        if a:
            ix = x + w - a if off > 0 else x
            if self.inc is None:
                cv.rect_as(self.out, 2, h - 3, ix, y, a, h)     # the ground of the page it goes over
                self._sketch(cv, ix if off > 0 else x + a - w)
            else:
                cv.blit_strip_rect(self.inc, ix if off > 0 else a - w + x, y, ix, y, a, h)

    def _sketch(self, cv, x):
        """A page that has no picture, its left edge at `x`: where its title and its parts would be."""
        _x, y, w, h = self.rect
        line = self.ws.theme_colors["border"]
        m = w // 20
        cv.rect(x + m, y + m, w // 3, m, line)
        top, each = y + 3 * m, (h - 4 * m) // 3
        for i in range(3):
            cv.rectb(x + m, top + i * each, w - 2 * m, each - m, line)

    def frame(self):
        """One frame of the slide; False once it has ended, the frame then
        the console's to draw whole."""
        ws = self.ws
        ms = self.cv.SLIDE_MS
        t = _ticks_diff(_ticks_ms(), self.t0)
        if t >= ms:
            self.end()
            return False
        self._compose(self.d * (_ease(t * 1024 // ms) * self.rect[2] // 1024))
        ws.comp.flush()
        ws.frame_state.frames_drawn += 1
        return True

    def end(self):
        """The slide over (or never started): its layers given back, and
        every buffer drawn whole again."""
        if self.phase == 0 and self.out is None:
            return
        self._drop()
        self._void()

    def _drop(self):
        if self.phase >= 3:             # the run's own canvas, and the pages' kept pictures
            for lay in (self.out, self.inc):
                if lay is not None:
                    lay.unhold()
            self.out = self.inc = None
        self.phase = 0
        self._release()
        self.cv = None

    def _void(self):
        """Every buffer of the glass drawn whole again, from the next frame on."""
        ws = self.ws
        void = getattr(ws.wm, "glass_void", None)
        if void is not None:
            void()
        ws.mark_dirty()

    # -- an app's pages (native/moy_ui/moy_ui_api.h's THE PAGES' SLIDE) --------

    def pages(self, player):
        """The sides the running app's page can slide to in the frame about to
        be drawn (`moy_ui_api_pans`' word: 1 the left, 2 the right), 0 where
        none: a board that names it (`PAGE_SLIDE`), the page alone on its rect
        of the glass, and room for its picture. A peek's frame has its bit."""
        ws = self.ws
        if self.phase >= 3:                 # until the glass it goes over is another
            same = self.rect == ws.wm.page_rect() and self._look == ws.look.look_gen
            if self.phase == 3:
                return 3 if same else 0
            if not same or ws.pointer.down or player is not self.whose or player.face.hears(ws.input):
                self.end()                  # a finger, a key, a button: the page itself, now
            return self._want[4] if self.phase == 4 else 0
        return 3 if self._alone(player) else 0

    def _alone(self, player):
        """Whether the running app's page stands where one may slide, with room for its picture."""
        ws = self.ws
        if self._full and ws.pointer.click:         # another finger, and there may be room by now
            self._full = 0
        return (self.phase == 0 and getattr(ws.glass_canvas, "PAGE_SLIDE", False) and player.is_app()
                and not (self._full and self._full == player.face.page_key())
                and ws.wm.page_rect() is not None)

    def over(self, player):
        """Whether this frame's tail paints the page's rect itself (`page`),
        so a copy of the page there would be painted over."""
        return self.phase in (4, 5) or self.phase == 3 and player.face.pan[0] != 0

    def _peek(self, player):
        """The page that shows rests, its picture kept: the frame begun next
        draws the page beside it that has none."""
        ws = self.ws
        if not player.face.peeks() or ws.pointer.down or not self._alone(player):
            return
        pan = player.face.pan
        rect = ws.wm.page_rect()
        lay = self._of(player, pan[4])
        if lay is None:
            return
        w = self._want
        w[0], w[1], w[2], w[6] = pan[5], pan[6], pan[4], pan[7]
        if self._wants(player):
            self.cv = ws.glass_canvas
            self.rect = rect
            self.out = lay.hold()
            self._look = ws.look.look_gen
            self.phase = 4
            player.face.owe()
            ws.mark_dirty()

    def _wants(self, player):
        """The next side to look at, set in `_want`; False where both pages have their picture."""
        w = self._want
        for side in (0, 1):
            key = w[side]
            if self._lacks(player, key):
                w[2:5] = player.face.pan[4], key, 0
                if not self._new_for(player, key):
                    self._missed[key] = _ticks_ms()     # (not drawn for a picture nobody could keep)
                    continue
            elif not self._old(player, key, w[6] >> side & 1):
                continue
            w[3], w[4], w[5] = key, 4 << side, 0
            return True
        return False

    def _lacks(self, player, key):
        """Whether page `key` beside the shown one has no picture and may have one."""
        return key != 0 and self._of(player, key) is None and self._asks(key)

    def _asks(self, key):
        """Whether page `key` may ask for room now: not PEEK_ROOM after there was none."""
        got = self._missed.get(key)
        return got is None or _ticks_diff(_ticks_ms(), got) >= PEEK_ROOM

    def _new_for(self, player, key):
        """A layer for page `key`'s picture, made and kept for `_picture`: None where there is no
        room, once what the desk keeps under the page and then a page further off gave theirs."""
        r, lay = self.rect, self._new
        if lay is not None:
            if lay.live and (lay.w, lay.h) == (r[2], r[3]):
                return lay
            lay.release()
        lay = self._layer()
        if not lay.live:
            lay = self._room(key, r[2] * r[3] * 2) or lay
        if not lay.live and self._spare(player, key):
            lay = self._layer()
        self._new = lay if lay.live else None
        return self._new

    def _layer(self):
        return self.ws.glass_canvas.new_cache(self.rect[2], self.rect[3], _mem.SNAPSHOT)

    def _old(self, player, key, moved):
        if self._of(player, key) is None:
            return False
        got = self._made.get(key)
        if got is None:                 # kept as it was left, never looked at
            return moved and self.calm >= PAGE_QUIET
        past = _ticks_diff(_ticks_ms(), got[0])
        return (moved and past >= got[2] and self.calm >= PAGE_QUIET
                or got[1] and past >= got[1] and self.calm >= AGAIN_QUIET)

    def _peeked(self, player, pan):
        """The tail of a peek's frame: the page it drew copied, the picture of
        the one that shows over it on the glass."""
        w = self._want
        w[5] += 1
        there = pan[4] == w[3]
        owes = there and player.face.owes_page()
        if owes and w[5] < PEEK_MOST:
            self._compose(0)            # a picture of its own still to come
            player.face.owe()
            self.ws.mark_dirty()
            return
        if self._missed.pop(w[3], None) is not None:
            self._asked.pop(w[3], None)     # what the console keeps may be another by now
        if not there or self._picture(player, w[3], True) is None:
            self._missed[w[3]] = _ticks_ms()
        was = self._made.get(w[3])
        now, pause = _ticks_ms(), PEEK_MOVED
        if was is not None and _ticks_diff(now, was[0]) < 3 * was[2]:
            pause = min(PEEK_MOVES, 2 * was[2])
        self._made[w[3]] = (now, (min(PEEK_AGAIN, 2 * was[1]) if was is not None and was[1] else PEEK_SOON)
                            if owes else 0, pause)
        w[6] &= ~w[4] >> 2                  # (the look's bit is the side's, two up)
        self._compose(0)
        self.due = 0
        player.face.owe()
        if self._wants(player):
            self.ws.mark_dirty()
            return
        w[5] = 0
        self.phase = 5

    def page(self, player, pan):
        """The tail of a frame over the running app's page, `pan` the engine's
        word (`moy_ui_api_pan`): a slide's step over what the frame drew."""
        state = pan[0]
        if state == 0:
            self._full = 0
        if self.phase == 4:
            self._peeked(player, pan)
            return
        if self.phase == 5:                 # the page's own frames again, the first with no focus yet
            self._compose(0)
            self._want[5] += 1
            if self._want[5] > 1 and not (player.face.owes_page() and self._want[5] < PEEK_MOST):
                self._void()
                self.phase = 6
            player.face.owe()
            self.ws.mark_dirty()
            return
        if self.phase == 6:                 # ...and the one that shows
            self._drop()
        if self.phase != 3:
            rect = self.ws.wm.page_rect()
            if state == 0 or self.phase or rect is None:
                return
            self.cv = self.ws.glass_canvas
            self.rect = rect
            rest = self._of(player, pan[4]) if self.due == 1 else None
            if rest is not None:            # as it was before the finger that takes it along pressed a part
                self.out = rest.hold()
            elif player.face.holds(player.run.canvas):
                self.out = player.run.canvas.hold()
            else:                           # the page is the glass's: the picture of its last frame
                got = self._picture(player, pan[4], self.due)
                if got is None:
                    self._full = pan[4]     # no room for one: this page changes at once
                    return
                self.out = got.hold()
            self.phase = 3
            self._stood = False
            self._look = self.ws.look.look_gen
        if state == 0:                      # the page's own frame, drawn whole
            if self._stood:
                self._drop()
            else:                           # cut short
                self.end()
            return
        off = pan[1]
        if off:
            self._beside(player, pan[6] if off > 0 else pan[5])
        self._compose(off)
        if state == 3:                      # landed: the frames after it draw every buffer whole
            if not self._stood and pan[3] and self.out is player.run.canvas and (
                    self.due or self._of(player, pan[4]) is None):
                self._picture(player, pan[4], True)     # the page that went, for the way back
            self._stood = True
            self._void()

    def _beside(self, player, key):
        """The picture of page `key` held as the incoming one."""
        lay = self._of(player, key)
        if lay is not self.inc:
            if self.inc is not None:
                self.inc.unhold()
            self.inc = lay
            if lay is not None:
                lay.hold()

    def _of(self, player, key):
        """The kept picture of page `key` where it still holds, else None."""
        got = self.kept.get(key) if player is self.whose else None
        return got[0] if got is not None and got[1:] == self._stamp() and got[0].live else None

    def drew(self, pressed):
        """The running app's page drew, a finger down on it or not."""
        self.calm = 0
        if not pressed:
            self.due = 2
        elif not self.due:
            self.due = 1

    def spot(self, player, key, ch):
        """The running app's page `key` drew no more than a picture of its own (`ch`, its change): its
        kept picture gets that place too, so one that lives never makes it old."""
        if self.due:
            return
        lay = self._of(player, key)
        if lay is None:
            self.due = 2
        elif ch[2] > ch[0]:
            lay.blit_strip_rect(player.run.canvas, 0, 0, ch[0], ch[1], ch[2] - ch[0], ch[3] - ch[1])

    def quiet(self, player):
        """A frame nothing drew in: a page at rest this long is copied (`keep`),
        then the pages beside it that have no picture (`_peek`)."""
        self.calm += 1
        if self._full and not self.ws.pointer.down:
            self._full = 0
        rect = self.ws.wm.page_rect() if self._alone(player) else None
        if rect is not None:
            self.rect = rect
            now = self._stamp()
            if now != self._for:            # another look or size: none of them holds
                self.forget()
                self._for = now
                self.due = 2
        if not self.due:
            self._peek(player)
            return
        pan, most = player.face.pan, PAGE_QUIET
        if player.face.peeks() and (self._lacks(player, pan[5]) or self._lacks(player, pan[6])):
            most = PEEK_QUIET
        key = player.face.page_key()
        if self.calm >= most and self._asks(key):
            self.keep(player, key)

    def _stamp(self):
        r = self.rect
        return [self.ws.look.look_gen, r[2], r[3]]

    def _picture(self, player, key, take):
        """The picture of page `key`, which shows on `rect`, taken now where
        it has none that holds or `take` asks; None where there is no room."""
        if self.whose is not player:
            self.forget()
            self.whose = player
        r = self.rect
        now = self._stamp()
        got = self.kept.get(key)
        if got is None or got[1:] != now or not got[0].live:
            if got is not None:
                got[0].release()
            self.kept.pop(key, None)
            lay = self._new_for(player, key)
            if lay is None:
                return None
            self._new = None
            self._missed.pop(key, None)
            got = [lay] + now
            self.kept[key] = got
            take = True
        if take:
            cv = player.run.canvas
            if player.face.holds(cv):
                got[0].blit_strip(cv, 0, 0)
            else:
                self.ws.glass_canvas.copy_last_into(got[0], r[0], r[1], r[2], r[3])
            self.due = 0
        return got[0]

    def _room(self, key, n):
        """A layer for page `key`'s picture of `n` bytes in the room of what the
        desk keeps while the page stands alone over it, dropped in the ledger's
        own order, one at a time until the layer can be made: free bytes in too
        many pieces make none. None where there is none, with nothing dropped
        where it all adds up to too little."""
        now, got = _ticks_ms(), self._asked.get(key)
        if got is not None and _ticks_diff(now, got) < ROOM_AGAIN:
            return None
        st = _mem.stats()
        need = n + st[_RESERVE] + st[_STEP]     # what a cache leaves free (moy_mem.c)
        for got in self.kept.values():
            got[0].hold()
        lay = None
        while (lay is None or not lay.live) and _mem.drop(need, True):
            self._asked[key] = now
            lay = self._layer()
        for got in self.kept.values():
            got[0].unhold()
        return lay

    def _spare(self, player, key):
        """The picture of a page that is neither the shown one nor beside it,
        given back: whether there was one. For the shown page's own, which it can't
        slide without, one beside it too, which then comes in as a sketch."""
        near = self._want[:3] if self.phase == 4 else player.face.pan[4:7]
        shown = self._want[2] if self.phase == 4 else near[0]
        last = None
        for far in self.kept:
            if far not in near or (key == shown != far and self.phase != 3):
                last = far
                if far not in near:
                    break
        if last is not None:
            self.kept.pop(last)[0].release()
        return last is not None

    def keep(self, player, key):
        """The running app's page `key`, at rest: its picture, for the slide
        that brings it in (a copy of some 14 ms on a 10.1" P4, on a frame
        nothing waits on; its values may be older than the page's when it
        comes, which the page's own frame puts right)."""
        if not key:
            self.due = 0
        elif self._alone(player):
            self.rect = self.ws.wm.page_rect()
            if self._picture(player, key, True) is None:
                self._missed[key] = _ticks_ms()     # due still: asked for again once there may be room
            else:
                self.due = 0

    def forget(self):
        """The pages of the app that ended, given back."""
        for got in self.kept.values():
            got[0].release()
        self.kept.clear()
        if self._new is not None:
            self._new.release()
            self._new = None
        self.whose = None
        self._full = 0
        self._asked.clear()
        self._missed.clear()
        self._made.clear()

    def leave(self, player):
        """`player`'s run is the front one no more: its pages' pictures are given back, for what
        comes in front."""
        if player is self.whose:
            self.end()
            self.forget()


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
        the bar (`bar_band`) that swipes to a side (`moy_ui_swipe`) is taken
        from the surfaces (released where it is, tapping nothing, as two
        fingers take one) and steps once, toward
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
        if not _ui_draw._C.swipe(dx, dy, ws.layout.fs):
            return
        self.swiping = 2
        _ui_draw.TAKEN[0] = True
        p.down = False
        self.step(-1 if dx > 0 else 1)

    def _on_bar(self, x, y):
        """Whether (x, y) is on the top bar of the screen that shows: a bar
        a theme places along the glass's top, or a full-screen window's row;
        never on a game playing full screen, nor while the bar is hidden
        (hidden_bar.py): the page's own swipes go to its top."""
        if self.count() < 2 or self.ws.hidden_bar.covers():
            return False
        band = self.ws.wm.bar_band()
        return band is not None and band[0] <= x < band[0] + band[2] and band[1] <= y < band[1] + band[3]
