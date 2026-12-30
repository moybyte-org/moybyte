"""Two fingers on the glass: the shell's one gesture recogniser (#242,
docs/multitouch_2026-12.md §3). It reads the frame's contacts before any
surface does (`InputRouter.handle_input`) and turns two fingers into what
the surfaces already take, so no surface keeps gesture state of its own.

THE HOLD. A finger's press (a contact's: the pointer of a board's glass or
a page's touch) waits up to `HOLD_MS` before any surface sees it, the
pointer reading up: a second finger in that wait makes it the fingers',
seen by nobody, so a two-finger gesture leaves no dot, caret or tap. A
press that outlasts the wait or moves past the tap's slop goes on from
where it pressed, and one lifted in the wait is the tap it was, late. A
press on a game, or beside its touch pad, never waits.

THE PRESS. The pointer is the first finger (moy_touch.h, THE PRIMARY). A
second finger that lands while it is down takes the press from the
surfaces: a press still waiting is never seen; one the surfaces hold is
released where the finger is, and that release taps nothing
(`ui_draw.TAKEN`, which the toolkit's hosts read; what a drawing surface
drew under it stays). From then on to the first finger's lift the pointer
reads up, so nothing draws, selects or drags under it.

THE CANCEL. A press the touch driver lets go because it rejected its
contact (a palm: moy_touch.h's PALM REJECTION, the pointer's `cancel`) is
never seen while it still waits, and one the surfaces hold is released
tapping nothing (`ui_draw.TAKEN`).

WHAT THE FINGERS MAKE, each frame both are down, with the pointer resting
at their middle (where a wheel acts and a zoom keeps its point):
  - the wheel: their middle's travel in notches added to the frame's
    (`add_wheel`), one per `NOTCH_CS` chrome-scale px, the content following
    the fingers (up is the wheel down). Every list, page and text view
    scrolls by it as by a mouse's wheel.
  - `inp.fingers`, this object, for the views that zoom (Paint, the sprite
    tab, the map, the scene): `dx`, `dy`, the middle's travel in px, which
    they pan by, and `zoom`, the spread's whole steps (+1 apart: in), which
    they zoom by about the pointer. Such a view reads these, never the
    wheel, while `fingers` is set; a view with no zoom ignores `zoom`.
    `fingers` is None on every other frame.

NEVER A GAME'S. Where the first finger presses on a game that holds the
pointer, or beside a game's touch pad, the fingers stay raw contacts
(touch(i), console_input's `_publish_contacts`) and nothing here acts.
"""

from moy_input import CONTACTS as _CONTACTS, C_PRIMARY as _C_PRIMARY
import ui_draw as _ui_draw

NOTCH_CS = 36           # a wheel notch's travel, chrome-scale px: about the three list rows it scrolls
STEP_IN, STEP_OF = 25, 16   # a zoom step: the spread grown by a quarter (squared: 25/16)
NEAR_FS = 12            # the closest spread a step is measured from
HOLD_MS = 60            # how long a finger's press waits for a second finger


class TwoFingers:

    def __init__(self, ws):
        self.ws = ws
        self._rows = [[0, 0, 0, 0] for _ in range(_CONTACTS)]
        self.taken = False      # the pointer's press is the fingers' until its finger lifts
        self.on = False         # both fingers are down this frame
        self.x = self.y = 0     # their middle, in the pointer's coordinates
        self.dx = self.dy = 0   # the middle's travel this frame, px
        self.zoom = 0           # the spread's steps this frame, + apart
        self._second = 0        # the other finger's contact id, 0 none
        self._fx = self._fy = 0  # the pointer's finger as last read
        self._lx = self._ly = -1  # where this left the pointer
        self._span = 0          # the spread squared the next step is measured from
        self._ax = self._ay = 0  # travel short of a notch
        self._held = -1         # ms a finger's press has waited (-1: none waits)...
        self._hx = self._hy = 0  # ...and where it pressed
        self._lift = False      # a press let go late was a tap: its release next

    def frame(self):
        """This frame's fingers, before any surface reads the input."""
        if _ui_draw.TAKEN[0]:
            _ui_draw.TAKEN[0] = False
        ws = self.ws
        p = ws.pointer
        if p is None:
            return
        if self._lift:
            self._lift = False
            p.down = False
        if getattr(p, "cancel", False):     # THE CANCEL
            if self._held >= 0:
                self._held = -1
            else:
                _ui_draw.TAKEN[0] = True
            p.click = p.down = False
        inp = ws.input
        rows = self._rows
        n = inp.contacts(p, rows)
        if n == 0 and not self.taken and self._held < 0:
            return
        prim = None
        sec = None
        for i in range(n):
            r = rows[i]
            if r[3] & _C_PRIMARY:
                prim = r
            elif sec is None or r[2] == self._second:
                sec = r
        if prim is not None:
            down = True
            fx, fy = prim[0], prim[1]
        else:
            # a host whose pointer is no contact (the test harness): its own
            # word, and where this left it is where its finger stayed
            down = bool(p.down)
            if p.x == self._lx and p.y == self._ly:
                fx, fy = self._fx, self._fy
            else:
                fx, fy = p.x, p.y
        self._fx, self._fy = fx, fy
        if self._held >= 0:
            if self._wait(p, down, sec, fx, fy):
                return
        elif (p.click and prim is not None and sec is None and not self.taken
                and not ws.tpad.at(fx, fy) and not self._games(fx, fy)):
            self._held = 0              # a finger's press waits for a second
            self._hx, self._hy = p.x, p.y
            p.click = p.down = False
            return
        if not self.taken:
            if not down or sec is None or self._games(fx, fy) or self._pads(fx, fy, sec):
                return
            self.taken = True
            if p.click:
                p.click = False         # the press is this frame's: nobody sees it
            else:
                _ui_draw.TAKEN[0] = True    # released where it is, tapping nothing
            p.down = False
            self._lx, self._ly = p.x, p.y
            self._begin(fx, fy, sec)
            return
        if not down:
            self._end()
            return
        p.down = False
        p.click = False
        if sec is None:
            self._still()
            return
        if sec[2] != self._second:
            self._begin(fx, fy, sec)
            return
        sx, sy = sec[0], sec[1]
        mx = (fx + sx) // 2
        my = (fy + sy) // 2
        dx = mx - self.x
        dy = my - self.y
        self.x, self.y, self.dx, self.dy = mx, my, dx, dy
        q = NOTCH_CS * ws.layout.cs
        ax = self._ax + dx
        ay = self._ay + dy
        tx = ax // q if ax >= 0 else -(-ax // q)     # whole notches, toward zero
        ty = ay // q if ay >= 0 else -(-ay // q)
        self._ax = ax - tx * q
        self._ay = ay - ty * q
        nx = -tx                # the content follows the fingers: up is the wheel down
        ny = -ty
        if nx or ny:
            inp.add_wheel(nx, ny)
        ex = fx - sx
        ey = fy - sy
        d = ex * ex + ey * ey
        z = 0
        span = self._span
        while z < 4 and d * STEP_OF >= span * STEP_IN:
            span = span * STEP_IN // STEP_OF
            z += 1
        while z > -4 and d * STEP_IN <= span * STEP_OF and span > self._near():
            span = span * STEP_OF // STEP_IN
            z -= 1
        self._span = span
        self.zoom = z
        self.on = True
        inp.fingers = self
        p.x, p.y = mx, my
        self._lx, self._ly = mx, my
        if dx or dy or z or nx or ny:
            ws.mark_dirty()

    def _wait(self, p, down, sec, fx, fy):
        """A finger's press waiting (THE HOLD): True while it still waits,
        the surfaces seeing nothing; else it goes on as it came, late, from
        where it pressed (a lift in the wait a tap), or, with a second finger
        down, to the fingers unseen."""
        ws = self.ws
        if down and sec is None:
            slop = _ui_draw.finger_slop(ws.layout.fs) + 2
            self._held += ws.frame_state.frame_dt_ms
            if (self._held < HOLD_MS and abs(fx - self._hx) <= slop
                    and abs(fy - self._hy) <= slop):
                p.click = p.down = False
                return True
        self._held = -1
        p.click = True
        if sec is not None and down:
            return False                # the take swallows the press
        p.x, p.y = self._hx, self._hy
        p.down = True
        self._lift = not down
        return True

    def _games(self, x, y):
        """Whether a press at (x, y) is a game's: anywhere while one plays
        full screen, on its picture where its desk window has the pointer."""
        wm = self.ws.wm
        if wm.mode == "console":
            return wm.top_is_player()
        return wm.player_has_pointer() and wm.game_has(x, y)

    def _pads(self, fx, fy, sec):
        """Whether either finger is the touch pad's (a control it took or
        would take)."""
        tp = self.ws.tpad
        return (tp.grab != 0 or tp.holds(sec[2]) or tp.at(fx, fy)
                or tp.at(sec[0], sec[1]))

    def _near(self):
        n = NEAR_FS * self.ws.layout.fs
        return n * n

    def _begin(self, fx, fy, sec):
        """Both fingers down from this frame: the reading starts at rest."""
        sx, sy = sec[0], sec[1]
        self._second = sec[2]
        self.x = (fx + sx) // 2
        self.y = (fy + sy) // 2
        ex = fx - sx
        ey = fy - sy
        self._span = max(ex * ex + ey * ey, self._near())
        self._ax = self._ay = 0
        self._still()

    def _still(self):
        self.dx = self.dy = self.zoom = 0
        self.on = self._second != 0
        self.ws.input.fingers = self if self.on else None

    def _end(self):
        """The pointer's finger lifted: the press is free again."""
        self.taken = False
        self._second = 0
        self._lx = self._ly = -1
        self._still()
