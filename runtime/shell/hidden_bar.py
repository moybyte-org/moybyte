"""The bar hidden over a front page (docs/shell_ux_v1.md section 5): an app whose manifest says
`"start_page": true` has the whole glass while it is in front at full screen, on its first page and the
pages beside it. A page over those has the bar, which holds its title and its way back. On a desk
the full-screen window it opened (`_Win.lent`: Paint from Moy Home) goes the same way: the app that
lent it the glass is what the person left the bar off for.

The shell decides, never the app: `due` looks once a frame, so the bar is back in the frame after
the app closed, crashed, left full screen or the person turned it off (Settings, `front_bar`).

A swipe down from the glass's top edge, or a mouse at it, lays the bar over the page as one more
overlay (`layer`, registered in `FullscreenStackWM._overlay_layers`): the page keeps its room, so
it is not laid out again. It goes by itself after SHOW_MS, or with a press on the page."""
import layout_base as _lb
import ui_draw as _ui_draw
from chrome import _ticks_diff, _ticks_ms

SHOW_MS = 5000
HINT_MS = 8000
TELL_MS = 1000                          # the bar is away this long before its hint
HINT = {"touch": "Swipe down from the top edge",
        "mouse": "Point at the top edge"}


def _in(r, px, py):
    return r[0] <= px < r[0] + r[2] and r[1] <= py < r[1] + r[3]


class HiddenBar:

    def __init__(self, ws):
        self.ws = ws
        self.up = False                 # laid over the page now
        self._until = 0
        self._press = None              # (x, y) of a press that began on the edge
        self._away = None               # and of one on the page that took the bar away
        self._spent = None              # where the last of either was let go
        self._on_bar = False            # the press under way began on the bar
        self._of = "desktop"            # the window whose bar that is
        self._gone = None               # when it went, its hint not looked at yet
        self._lift = False              # a tap let go on the edge: its release next

    # -- whether ------------------------------------------------------------

    def may(self, run):
        """Whether `run`'s app may have the whole glass: what its canvas is
        made large enough for."""
        cart = run.project.cart if run.project is not None else None
        return bool(cart and cart.get("start_page")) and run.player is not None and run.player.is_app()

    def lent(self, win):
        """Whether desk window `win` stands full screen over a front app that lent it the glass."""
        if win.lent is None or not self.ws.front_bar:
            return False
        run = self.ws.run
        if run.player.pid == win.lent:
            return self.may(run)
        for p in self.ws.procs.list:
            if p.player.pid == win.lent:
                return self.may(p.run)
        return False

    def _over(self):
        """The full-screen window in front that has a row of the desk's or was lent the glass, else
        None."""
        ws = self.ws
        if not ws.windowed_chrome:
            return None
        key = ws.wm.top_kind()
        win = ws.wm.windows.get(key) if key != "desktop" else None
        return win if win is not None and win.lent is not None and win.full() and not win.minimized else None

    def wants(self, run):
        """Whether the bar is off over `run`, were it in front at full screen."""
        return (self.ws.front_bar and self.may(run) and run.player.cart_error is None
                and (run.barless or not run.page_over))

    def _full(self, run):
        ws = self.ws
        wm = ws.wm
        if ws.windowed_chrome:
            win = wm.windows.get("desktop")
            return win is not None and run.app_window_canvas and win.full()
        # (an app on the small game canvas keeps its strip, which is part of its picture)
        return wm.top_is_player() and run.canvas is ws.sys_canvas

    def rooms(self, run):
        """The room `run`'s app has for its first page and for one over it, as `ui.room()` answers
        them, whichever of the two shows now: (w, h, w, h) in the unit a split's `sizes=` take,
        then what a pixel of spacing and one of a size are on the glass. The two rooms differ
        only where this bar goes for the first."""
        ws = self.ws
        r = ws.app_content_rect()
        w = w1 = r[2]
        h = h1 = r[3]
        desk = run.app_full_canvas and _lb.metric_class() == _lb.DESK
        fs = 1 if desk or not run.app_full_canvas else ws.look.effective_font_scale()
        if ws.front_bar and self.may(run) and run.player.cart_error is None and self._full(run):
            if ws.windowed_chrome:
                row = ws.wm._row_h()
                h, h1 = (h, h - row) if run.whole else (h + row, h)
            else:
                cv, lay = ws.sys_canvas, ws.layout
                w, h, w1, h1 = cv.w, cv.h, lay.cw, lay.ch
        cs = _lb.scale(fs) if run.app_full_canvas else 1
        k = run.rooms
        if k is None or k[0] != w // fs or k[1] != h // fs or k[2] != w1 // fs or k[3] != h1 // fs or k[4] != cs \
                or k[5] != fs:
            k = run.rooms = (w // fs, h // fs, w1 // fs, h1 // fs, cs, fs)
        return k

    def due(self):
        """The front app has the whole glass or its bar as `wants` says: asked
        before a frame is drawn and once it is, where the page it drew may be
        another. True where that changed, and the page is to be drawn again."""
        ws = self.ws
        run = ws.run
        if not (self.up or run.whole or ws.windowed_chrome
                or (run.player is not None and run.player.is_app())):
            return False                # no app here: asked each turn of the loop
        win = self._over()
        if win is not None and ws.wm.bare_due(win):
            self.hide()
            self._void()
            return True
        if self.up and self._of != self._key():
            self.hide()
        if win is not None:
            self._time()
            return False
        if not run.whole and not (run.player is not None and run.player.is_app()):
            return False
        whole = self.wants(run) and self._full(run)
        if whole != run.whole:
            run.whole = whole
            self.hide()
            if ws.windowed_chrome:
                ws.wm.row_moved("desktop")
            else:
                ws.bar_layer.invalidate()
            self._void()
            self._gone = _ticks_ms() if whole else None     # (an app's first page may bring it right back)
            return True
        if self._gone is not None and (not whole or _ticks_diff(_ticks_ms(), self._gone) >= TELL_MS):
            self._gone = None
            if whole:
                self._tell()
        if self.up and (not whole or not self._front()):
            self.hide()
        self._time()
        return False

    def _time(self):
        """The bar laid over the page goes by itself."""
        if not self.up:
            return
        if self._held():
            self._until = _ticks_ms() + SHOW_MS
        elif _ticks_diff(self._until, _ticks_ms()) <= 0:
            self.hide()

    def _key(self):
        win = self._over()
        return "desktop" if win is None else self.ws.wm.top_kind()

    def _front(self):
        """Whether that app is what shows: on a desk its window keeps the room
        it has while it is put away or another stands over it."""
        wm = self.ws.wm
        win = wm.windows.get("desktop") if self.ws.windowed_chrome else None
        return wm.top_is("desktop") and not (win is not None and win.minimized)

    def covers(self):
        """Whether the front app, or a window it lent the glass, has it with no bar over it."""
        if self.up:
            return False
        win = self._over()
        return win.bare if win is not None else self.ws.run.whole and self._front()

    def _held(self):
        """A press on the bar, or a menu that hangs from it, keeps it."""
        ws = self.ws
        return self._on_bar or ws.sysmenu.open or ws.modal_layer() is not None

    def _tell(self):
        """How the bar comes back, once on this console."""
        ws = self.ws
        hint = HINT.get(_ui_draw.input_kind())
        if hint is None or ws.system.get("front_bar_told"):
            return
        ws.system.set("front_bar_told", True)
        ws.notices.notice("The bar is hidden", hint, "bar", HINT_MS)

    # -- the bar over the page ----------------------------------------------

    def show(self):
        if self.covers():
            self.up = True
            self._of = self._key()
            self._until = _ticks_ms() + SHOW_MS
            self.ws.mark_dirty()

    def hide(self):
        self._on_bar = False
        if self.up:
            self.up = False
            self._void()

    def _void(self):
        """Every buffer of the glass drawn whole again, the page with it."""
        ws = self.ws
        ws.wm.glass_void()
        ws.run.player.face.owe()
        ws.mark_dirty()

    def rect(self):
        """The bar's rows on the glass."""
        ws = self.ws
        if ws.windowed_chrome:
            return ws.wm.over_row(self._of)
        r = ws.bar_layer.bar_rects("tool")
        return r[0] if r else (0, 0, 0, 0)

    def draw(self, dt):
        ws = self.ws
        if ws.windowed_chrome:
            ws.wm.draw_over_row(self._of)
        else:
            ws.bar_layer.draw_status_strip("tool")

    def edge(self, p):
        """The frame's pointer before any layer (`InputRouter._route_taps`):
        True while a press that began on the top edge is under way, which no
        page and no list sees. Its way down past the bar's height shows the
        bar; one that goes another way does nothing, and one let go where it
        began is the page's tap: a button may stand as high. A press on the page while
        the bar lies over it takes the bar away and no more: it is the page's
        from where it becomes a drag. Nor does the page see the finger that
        was lifted, whose place would light up what is under it."""
        ws = self.ws
        if self._lift:
            self._lift = False
            p.down = False
        if self._spent is not None:
            if not (p.down or p.click or getattr(p, "hovers", False)) and self._spent == (p.x, p.y):
                return True
            self._spent = None
        if self._away is None and self.up and p.click and ws.modal_layer() is None \
                and not _in(self.rect(), p.x, p.y):
            self._away = (p.x, p.y)
            self.hide()
            return True
        if self._away is not None:
            x, y = self._away
            slop = _ui_draw.finger_slop(ws.layout.fs) + 2
            if p.down and abs(p.x - x) <= slop and abs(p.y - y) <= slop:
                return True
            self._away = None
            if p.down:
                p.click = True
                return False
            self._spent = (p.x, p.y)
            return True
        if self._press is None:
            if not p.click and not getattr(p, "hovers", False):
                return False
            # (a page over the first that wants no bar has the edge too: a night clock's first touch)
            if not self.covers() or (ws.run.page_over and self._over() is None) or ws.modal_layer() is not None:
                return False
            lip = max(6, ws.sys_canvas.h // 40)
            if p.click and p.y < lip and not getattr(p, "hovers", False):
                self._press = (p.x, p.y)
                return True
            if getattr(p, "hovers", False) and not p.down and p.y <= 1:
                self.show()
            return False
        x, y = self._press
        dy = p.y - y
        if dy > self.rect()[3] // 2 and dy > abs(p.x - x):
            self.show()
        if not p.down:
            self._press = None
            slop = _ui_draw.finger_slop(ws.layout.fs) + 2
            if not self.up and abs(dy) <= slop and abs(p.x - x) <= slop:
                p.x, p.y = x, y
                p.click = p.down = self._lift = True
                ws.mark_dirty()         # (a frame with no input of its own yet: the page draws)
                return False
            self._spent = (p.x, p.y)
        return True

    def pointer(self, px, py, click):
        """The bar's own presses (one on the page never comes here: `edge`)."""
        ws = self.ws
        inside = _in(self.rect(), px, py)
        if click:
            self._on_bar = inside
            if not inside:
                self.hide()
                return False
            self._until = _ticks_ms() + SHOW_MS
            if ws.windowed_chrome:
                ws.wm.tap_over_row(self._of, px, py)
            else:
                gx, gy = ws.game_xy(px, py)
                ws.tool_bar_tap(gx, gy, px, py)
            return True
        if self._on_bar:
            p = ws.pointer
            self._on_bar = p is not None and p.down
            return True
        return inside
