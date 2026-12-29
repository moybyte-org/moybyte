"""The bar hidden over a front page (docs/shell_ux_v1.md section 5): an app whose manifest says
`"front": true` has the whole glass while it is in front at full screen, on its first page and the
pages beside it. A page over those has the bar, which holds its title and its way back.

The shell decides, never the app: `due` looks once a frame, so the bar is back in the frame after
the app closed, crashed, left full screen or the person turned it off (Settings, `front_bar`).

A swipe down from the glass's top edge, or a mouse at it, lays the bar over the page as one more
overlay (`layer`, registered in `FullscreenStackWM._overlay_layers`): the page keeps its room, so
it is not laid out again. It goes by itself after SHOW_MS, or with a press on the page."""
import ui_draw as _ui_draw
from chrome import _ticks_diff, _ticks_ms

SHOW_MS = 5000
HINT_MS = 8000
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
        self._lift = False              # a tap let go on the edge: its release next

    # -- whether ------------------------------------------------------------

    def may(self, run):
        """Whether `run`'s app may have the whole glass: what its canvas is
        made large enough for."""
        cart = run.project.cart if run.project is not None else None
        return bool(cart and cart.get("front")) and run.player is not None and run.player.is_app()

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

    def due(self):
        """The front app has the whole glass or its bar as `wants` says: asked
        before a frame is drawn and once it is, where the page it drew may be
        another. True where that changed, and the page is to be drawn again."""
        ws = self.ws
        run = ws.run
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
                ws.surface_write()          # the app's content_rect()
            self._void()
            if whole:
                self._tell()
            return True
        if self.up:
            if not whole or not self._front():
                self.hide()
            elif self._held():
                self._until = _ticks_ms() + SHOW_MS
            elif _ticks_diff(self._until, _ticks_ms()) <= 0:
                self.hide()
        return False

    def _front(self):
        """Whether that app is what shows: on a desk its window keeps the room
        it has while it is put away or another stands over it."""
        wm = self.ws.wm
        win = wm.windows.get("desktop") if self.ws.windowed_chrome else None
        return wm.top_is("desktop") and not (win is not None and win.minimized)

    def covers(self):
        """Whether the front app has the glass with no bar over it."""
        return self.ws.run.whole and not self.up and self._front()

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
            return ws.wm.over_row("desktop")
        r = ws.bar_layer.bar_rects("tool")
        return r[0] if r else (0, 0, 0, 0)

    def draw(self, dt):
        ws = self.ws
        if ws.windowed_chrome:
            ws.wm.draw_over_row("desktop")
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
            slop = 4 * ws.layout.fs + 2
            if p.down and abs(p.x - x) <= slop and abs(p.y - y) <= slop:
                return True
            self._away = None
            if p.down:
                p.click = True
                return False
            self._spent = (p.x, p.y)
            return True
        if self._press is None:
            # (a page over the first that wants no bar has the edge too: a night clock's first touch)
            if not self.covers() or ws.run.page_over or ws.modal_layer() is not None:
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
            slop = 4 * ws.layout.fs + 2
            if not self.up and abs(dy) <= slop and abs(p.x - x) <= slop:
                p.x, p.y = x, y
                p.click = p.down = self._lift = True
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
                ws.wm.tap_over_row("desktop", px, py)
            else:
                gx, gy = ws.game_xy(px, py)
                ws.tool_bar_tap(gx, gy, px, py)
            return True
        if self._on_bar:
            p = ws.pointer
            self._on_bar = p is not None and p.down
            return True
        return inside
