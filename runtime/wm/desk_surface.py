# Map (grep -n a name to jump there):
#   DeskSurface            the moving wallpaper, laid where the desk shows it
#   DeskSurface.due        whether the desk owes a picture (the redraw gate)
#   DeskSurface.frame      a frame's last write: the strokes its buffer owes
#   DeskSurface.refill     an idle frame's: the buffers behind brought level
#   DeskSurface.standing   why no stroke may go now
#   DeskSurface.column     the icon column as a plane over the picture
#   DeskSurface.cache_now  the drag cache in the picture that stands
#   DeskSurface._plan      the strokes for the windows as they stand
"""The desk's moving wallpaper as a surface of its own
(docs/surface_model_v1.md §14.8).

The wallpaper is one still picture of 256 colours (runtime/system/living.py)
and a table that moves. Each move of the table is a PICTURE, and has a number.
Every buffer the glass turns through remembers which it holds, and a frame
that is about to go out in a buffer behind the last one lays the new one
first, as the frame's last write: only where the wallpaper shows, past the
bar and the windows. Nothing else of the desk is drawn for it, and no app
draws, waits or is stamped for it. A picture is begun only where the last
has landed and nothing else draws, so beside a running game it stands still.

What lies over the picture is two PLANES the blend engine lays in the same
pass: the icon column with its labels, and the windows' shadows with their
outlines' edges. Each is read out of the shell's own drawing, over black and
over white: the difference says how much shows through. So the desk's drawing
stays the one body it is, and a plane is made again only when what it shows
moved.

The picture stands still while anything else draws, a finger is down, content
scrolls, or anything stands over the desk (a menu, a notice, the on-screen
keyboard), and under a full screen."""

from array import array

import moy_mem as _mem
import ui_draw as _ui_draw
from widgets import _ticks_diff, _ticks_ms

PERIOD_MS = 66              # between two pictures on the desk alone: 15 a second
BESIDE_MS = 166             # ...and beside a window: 6
_OVER, _EDGE = 1, 2         # moy_table.h's kinds
SHORT_MS = 5000             # how long it stands still where there was no room, before it asks again
QUIET_MS = 150              # how long nothing else has drawn when a picture is begun
_FPS = 2                    # the stack bit that draws nothing here (the bar's chip)


def _cut(rects, x, y, w, h):
    """`rects` less the rect: a new list, each piece whole rows or the sides."""
    x1, y1 = x + w, y + h
    out = []
    for r in rects:
        rx, ry, rw, rh = r
        rx1, ry1 = rx + rw, ry + rh
        if w <= 0 or h <= 0 or rx1 <= x or rx >= x1 or ry1 <= y or ry >= y1:
            out.append(r)
            continue
        if ry < y:
            out.append((rx, ry, rw, y - ry))
        ya, yb = max(ry, y), min(ry1, y1)
        if rx < x:
            out.append((rx, ya, x - rx, yb - ya))
        if rx1 > x1:
            out.append((x1, ya, rx1 - x1, yb - ya))
        if ry1 > y1:
            out.append((rx, y1, rw, ry1 - y1))
    return out


def _meet(r, x, y, w, h):
    """`r`'s part inside the rect, or None."""
    x0, y0 = max(r[0], x), max(r[1], y)
    x1, y1 = min(r[0] + r[2], x + w), min(r[1] + r[3], y + h)
    return (x0, y0, x1 - x0, y1 - y0) if x1 > x0 and y1 > y0 else None


class DeskSurface:
    """The moving wallpaper on the windowed WM `wm`'s glass."""

    def __init__(self, wm):
        self.wm = wm
        self.ws = wm.ws
        self.lv = None              # the living.Living this holds for
        self.mode = 0               # how the glass takes it (PICTURES_MOVE)
        self.n = 0                  # the last picture begun
        self.shown = 0              # ...and the last the glass has: one before it, or it
        self.held = [-1]            # the picture in each buffer, -1 none whole
        self.cached = -1            # ...and in the drag cache
        self.at = 0                 # when the last picture was made (ms)
        self.drew = 0               # ...and when a frame was last drawn for anything else
        self.lit = (0, 0)           # the first picture in the colours as they are, and their `gen`
        self.fresh = False          # the colours moved since the engine took them
        self.rows = array("h")      # the strokes, and how many
        self.count = 0
        self.flies = -1             # the buffer a `refill` may still be on its way to
        self._alone = False         # nothing but a picture asked for this frame
        self._asked = -1            # the stack's signature `standing` was asked at
        self._clear = False         # ...and whether strokes may go
        self._sig = None            # what `rows` was made for
        self._col = None            # the column's plane: (words, x, y, w, h)
        self._edge = None           # the windows' plane, the glass's size
        self._held = False          # the planes are in use: the ledger may not drop them
        self._short = None          # when there was no room for one, or for the picture (ms), else None
        self._pix = None            # the picture's pixels
        self.laid = 0               # frames that carried strokes, since the start

    # -- what holds ------------------------------------------------------------

    def _take(self):
        """The wallpaper as it is now: a new one drops what the last kept."""
        lv = self.ws.wallpaper.living
        if lv is self.lv:
            c, e = self._col, self._edge
            if (c is not None and not c[0].live) or (e is not None and not e[0].live):
                self._lost()
            return lv
        rc = self.wm.root_canvas
        if self.mode == 2:
            rc.strokes_fence()
        for p in (self._col, self._edge):
            if p is not None:
                _mem.free(p[0])
        self._col = self._edge = None
        self._sig = None
        self._held = False
        self._short = None
        self.lv = lv
        self.mode = 0 if lv is None else rc.PICTURES_MOVE
        self.held = [-1] * max(1, len(getattr(rc._comp, "_fbs", None) or ()))
        self.cached = -1
        self._asked = -1
        self.at = _ticks_ms()
        self.fresh = True
        self.lit = (0, 0 if lv is None else lv.gen)
        self.wm._desk_sig = None    # the desk is drawn live once, its column read
        return lv

    def _lost(self):
        """The ledger dropped a plane: it is made again as the desk is drawn."""
        if self._edge is not None and not self._edge[0].live:
            self._edge = None
        if self._col is not None and not self._col[0].live:
            self._col = None
            self.wm._desk_sig = None
        self._sig = None
        self._clear = False

    def _hold(self):
        """The planes stay until the strokes that read them have landed."""
        if not self._held:
            self._held = True
            if self._col is not None:
                self._col[0].hold()
            if self._edge is not None:
                self._edge[0].hold()

    def _unhold(self):
        if self._held and (self.mode != 2 or self.wm.root_canvas.strokes_idle()):
            self._held = False
            if self._col is not None:
                self._col[0].unhold()
            if self._edge is not None:
                self._edge[0].unhold()

    def _back(self):
        b = getattr(self.wm.root_canvas._comp, "_back", 0)
        return b if type(b) is int else 0

    def standing(self):
        """Whether no stroke may go: something other than windows is on the
        glass, a window moves, or there was no room."""
        wm = self.wm
        ws = self.ws
        if self._short is not None:
            if _ticks_diff(_ticks_ms(), self._short) < SHORT_MS:
                return True
            self._short = None
        return bool(wm.mode != "desktop" or wm.cache_sig & ~_FPS
                    or wm._drag is not None or wm._resize is not None
                    or wm.full_cover() >= 0 or wm._pop_live() or wm.popover_owed()
                    or wm._scrim_up() or ws.screens.slide.phase or ws.pause.open
                    or (ws.deferred and ws.toast_owed()))

    def _period(self):
        """How long a picture stands: 0, none shows."""
        wm = self.wm
        for key in wm.z_order:
            w = wm.windows.get(key)
            if w is not None and not w.minimized:
                return BESIDE_MS
        return PERIOD_MS

    def due(self):
        """Whether the desk owes the glass a picture: its time has come and
        nothing holds it still."""
        lv = self.ws.wallpaper.living
        if lv is None:
            if self.lv is not None:
                self._take()
            return False
        self._take()
        self._unhold()
        self._alone = (self.mode != 0 and (self.n != self.shown or self._time() and not self._ahead())
                       and self._free())
        return self._alone

    def _time(self):
        return _ticks_diff(_ticks_ms(), self.at) >= self._period()

    def _free(self):
        """Nothing else draws, no finger is down and no stroke flies."""
        return (_ticks_diff(_ticks_ms(), self.drew) >= QUIET_MS
                and not getattr(self.ws.pointer, "down", False)
                and (self.mode == 1 or self.wm.root_canvas.strokes_idle())
                and not self.standing() and not self.ws.wallpaper.held())

    def _ahead(self):
        """Whether a picture is laid into the buffer after the next one
        before the glass shows it (`refill`): beside a window at rest."""
        rc = self.wm.root_canvas
        return (len(self.held) > 2 and hasattr(rc, "strokes_into") and self._clear
                and not self._few()
                and self.wm.cache_sig == self._asked and self._period() == BESIDE_MS)

    def _few(self):
        """Whether a new picture is a few small places of the last one
        (living.Places), which the CPU lays as the frame goes."""
        return self.lv.places() is not None

    def _next(self):
        """The next picture's colours."""
        t = _ticks_ms()
        gone = _ticks_diff(t, self.at)
        every = self._period()
        self.at = t - (gone - every if gone < 2 * every else 0)
        self.ws.wallpaper.picture_now(min(gone, 1000) / 1000)
        self.n += 1
        places = self.lv.places()
        if places is not None:
            places.mark(self.n)
            if self.lv.gen != self.lit[1]:
                self.lit = (self.n, self.lv.gen)
        self.fresh = True

    # -- the frame -------------------------------------------------------------

    def drawn(self):
        """This frame's buffer took the whole desk drawn live, the picture
        that stands in it."""
        if self._take() is not None:
            self.held[self._back()] = self.shown = self.n

    def captured(self):
        """...and the drag cache took it from there."""
        self.cached = self.n

    def owes(self):
        """Whether this frame's buffer holds another picture than the
        cache: a drag's restore then lays the cache whole."""
        return self._take() is not None and self.held[self._back()] != self.cached

    def restored(self, whole):
        """The drag cache was laid into this frame's buffer: whole, or a part
        of it."""
        if self._take() is None:
            return
        b = self._back()
        if whole:
            self.held[b] = self.cached
        elif self.held[b] != self.cached:
            self.held[b] = -1

    def cache_now(self):
        """The drag cache in the picture that stands: laid into it, with the
        column over it. Before a restore while it stands still; `False` where the
        cache cannot take it."""
        lv = self._take()
        self.shown = self.n
        if lv is None or self.cached == self.n:
            return True
        cache = self.wm._backdrop
        pix = self.ws.wallpaper.picture_pixels(cache)
        if pix is None:
            return False
        col = self._col
        rows = self._split([(0, self.wm.desk_rect())], col)
        self._hold()
        cache.strokes(pix, lv.words, rows, len(rows) // 5, col, None)
        self.cached = self.n
        return True

    def frame(self):
        """The frame's last write, everything else drawn: the next picture
        begun where the frame is one's alone, and the strokes this frame's
        buffer owes. Nothing where the glass takes none."""
        lv = self._take()
        if lv is None or self.mode == 0:
            return
        alone, self._alone = self._alone, False
        if not alone:
            self.drew = _ticks_ms()
        wm = self.wm
        ws = self.ws
        rc = wm.root_canvas
        if wm.quiet_paint and wm.cache_sig == self._asked and not ws.deferred:
            # a frame of a game's window alone: what was asked here still holds
            if not self._clear:
                return
        else:
            self._clear = False
            self._asked = -1 if ws.deferred else wm.cache_sig
            if self.standing():
                if wm._drag is None and wm._resize is None:
                    for i in range(len(self.held)):
                        self.held[i] = -1
                return
            self._pix = ws.wallpaper.picture_pixels(rc, False)
            if self._pix is None:
                self._short = _ticks_ms()
                return
            if self._col is None:
                wm._desk_sig = None     # (the column is read as the desk draws live)
                ws.mark_dirty()
                return
            if not self._plan():
                return
            self._clear = True
        if alone and self.n == self.shown:
            self._next()
        b = self._back()
        if self.held[b] == self.n or (not alone and self.held[b] == self.shown):
            self.shown = self.held[b]
            return
        self._hold()
        few = -1
        if self._few() and self.held[b] >= self.lit[0]:
            few = lv.places().strokes(rc._gfx, self.held[b], self.n, self.rows, self.count)
        self.held[b] = self.shown = self.n
        if few >= 0:
            rc.strokes_few(self._pix, lv.words, lv.places().rows, few, self._col, self._edge)
            self.laid += 1
        elif self.count:
            ws.wallpaper.picture_pixels(rc)     # (what is over it in an engine's memory)
            if self.mode == 1 or not rc.strokes_later(self._pix, lv.words, self.rows, self.count,
                                                      self._col, self._edge, self.fresh):
                rc.strokes(self._pix, lv.words, self.rows, self.count, self._col, self._edge)
            self.fresh = False
            self.laid += 1

    def refill(self):
        """An idle frame beside a window at rest: the next picture begun, in
        the buffer after the one it is shown in, or the one that stands laid
        into the buffer left behind. A gesture that starts at any time finds
        the buffer of its first frame as the glass is. Whether one went."""
        rc = self.wm.root_canvas
        if self._take() is None or self.n != self.shown or not self._ahead() or rc._comp._pend3:
            return False
        n = len(self.held)
        b = self._back()
        for _ in range(n):
            if self.held[b] != self.n:
                break
            b = (b + 1) % n
        else:
            if not self._time():
                return False
            b = (b + 1) % n
        if not self._free():
            return False
        if self.held[b] == self.n:
            self._next()
        if self.count and self.lv.over is not None:
            self.ws.wallpaper.picture_pixels(rc)        # (what is over it in an engine's memory)
        self._hold()
        if self.count and not rc.strokes_into(b, self._pix, self.lv.words, self.rows, self.count,
                                              self._col, self._edge, self.fresh):
            return False
        self.fresh = False
        self.flies = b
        self.held[b] = self.n
        return True

    def land(self):
        """A frame is about to be drawn: into a buffer no `refill` writes."""
        rc = self.wm.root_canvas
        if self.flies == self._back():
            rc.strokes_fence()
            self.flies = -1
        elif rc.strokes_idle():
            self.flies = -1

    # -- the planes ------------------------------------------------------------

    def _plane(self, was, x, y, w, h):
        """A plane of that size, `was` where it is one, that no stroke reads:
        a ledger cache (moy_mem.BACKDROP), held. None where there is no room."""
        rc = self.wm.root_canvas
        if self.mode == 2:
            rc.strokes_fence()
        self._hold()
        if was is not None:
            if was[3] == w and was[4] == h:
                return was if was[1] == x and was[2] == y else (was[0], x, y, w, h)
            _mem.free(was[0])
        b = rc.cache_bytes(4 * w * h, _mem.BACKDROP)
        if not b.live:
            self._short = _ticks_ms()
            return None
        return (b.hold(), x, y, w, h)

    def _read(self, plane, rects, draw):
        """`plane` over `rects`, from what `draw()` puts there: on black,
        then on white, on this frame's buffer, which the strokes then lay
        over. No stroke still reads the plane."""
        rc = self.wm.root_canvas
        gfx = rc._gfx
        for second in (False, True):
            word = 0xFFFF if second else 0
            for r in rects:
                gfx.fill_rect(rc._buf, rc.w, r[0], r[1], r[2], r[3], word)
            draw()
            rc.flush_batch()
            for r in rects:
                gfx.plane_take(plane, rc._buf, rc.w, rc.h, r[0], r[1], r[2], r[3], second)
        rc.strokes_source(plane[0])

    def column(self, rect, draw):
        """The icon column stands in `rect` and `draw()` draws it: its plane
        read, from the desk's top left corner, so the picture past it is
        whole blocks. The rect it was read in, which the caller lays again."""
        if self._take() is None or self.mode == 0:
            return rect
        dx, dy = self.wm.desk_rect()[:2]
        rect = (dx, dy, rect[0] + rect[2] - dx, rect[1] + rect[3] - dy)
        if self.ws.wallpaper.picture_pixels(self.wm.root_canvas, False) is None:
            self._short = _ticks_ms()       # (the picture before a plane over it)
        elif rect[2] > 0 and rect[3] > 0:
            self._col = self._plane(self._col, rect[0], rect[1], rect[2], rect[3])
            if self._col is not None:
                self._read(self._col, (rect,), draw)
        self._sig = None
        self.held[self._back()] = -1
        return rect

    def _plan(self):
        """`rows` for the windows as they stand, and the windows' plane where
        they moved. False: there is no room for the plane."""
        wm = self.wm
        rc = wm.root_canvas
        desk = wm.desk_rect()
        shape, gen, s = wm._shape_sig(), self.ws.look.look_gen, self._sig
        if s is not None and s[0] == shape and s[1] == gen and s[2] is desk and s[3] == rc.w and s[4] == rc.h:
            return True
        frames = _ui_draw.depth()[12]
        bodies, reach, corners = [], [], []
        for key in wm.z_order:
            win = wm.windows.get(key)
            if win is None or win.minimized:
                continue
            body = (win.x, win.y, win.w, win.h)
            for i in range(len(corners) - 1, -1, -1):
                corners[i:i + 1] = _cut([corners[i]], *body)
            bodies.append(body)
            if win.docked is not None or win.saved is not None:
                continue
            e = wm._win_extent(win)
            reach.append((e[0], e[1], e[2], e[3]))
            if frames:
                self._corners(win, key == wm.focus_key, corners)
        # a corner under a window drawn later went above; one over an earlier
        # window's body is that window's to paint, which casts onto it
        for i in range(len(corners) - 1, -1, -1):
            c = corners[i]
            if _meet(c, *desk) != c or sum(1 for b in bodies if _meet(c, *b)) > 1:
                corners.pop(i)
        near = []
        for e in reach:
            r = _meet(e, *desk)
            if r is None:
                continue
            more = [r]
            for o in near:
                more = _cut(more, *o)
            near.extend(more)
        far = [desk]
        for e in near:
            far = _cut(far, *e)
        for b in bodies:
            near = _cut(near, *b)
            far = _cut(far, *b)
        near.extend(corners)
        if near:
            self._edge = self._plane(self._edge, 0, 0, rc.w, rc.h)
            if self._edge is None:
                return False
            self._read(self._edge, near, wm.draw_unders)
        self.rows = self._split([(0, r) for r in far] + [(_EDGE, r) for r in near], self._col)
        self.count = len(self.rows) // 5
        self._sig = (shape, gen, desk, rc.w, rc.h)
        return True

    @staticmethod
    def _split(rects, col):
        """(kind, rect)s as strokes, each cut where the column's plane lies."""
        flat = []
        for kind, r in rects:
            over = None if col is None else _meet(r, *col[1:])
            if over is None:
                flat += (kind,) + tuple(r)
                continue
            flat += (kind | _OVER,) + over
            for q in _cut([r], *over):
                flat += (kind,) + q
        return array("h", flat)

    def _corners(self, win, active, out):
        """What the frame's rounded corners leave to the desk, a rect for
        each run of alike rows, into `out`."""
        cols = _ui_draw.frame_rows(win.w, win.h, win.title_h, active)
        r = len(cols) // 4
        for top in (True, False):
            i = 0
            while i < r:
                k = i if top else r + i
                a, b = cols[2 * k], cols[2 * k + 1]
                j = i + 1
                while j < r and cols[2 * (k + j - i)] == a and cols[2 * (k + j - i) + 1] == b:
                    j += 1
                y = win.y + i if top else win.y + win.h - r + i
                if a > 0:
                    out.append((win.x, y, a, j - i))
                if b < win.w:
                    out.append((win.x + b, y, win.w - b, j - i))
                i = j
