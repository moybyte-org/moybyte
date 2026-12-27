"""Big Junior's strips as a page: a `ui.scroll` of canvases, a rule each,
which `Junior.paint_strip` (junior.py) paints. The engine scrolls it; a frame that
does nothing else is the page's alone (`EditorDesk._junior`)."""
import uitree as ui
import uitree_app
import ui_draw as _ui
from view_host import PageHost

s = ui.state(h=1, strips=ui.model(key="id", id=""))
_env = uitree_app.env


def sync(vals):
    pitch, n = vals
    s.h = pitch - 2                         # the 2 between a page's rows
    s.strips = [{"id": str(i)} for i in range(n)]


ui.hook("sync", sync, takes="arg")
ui.hook("home", lambda: None)


def _strip(cv, x, y, w, h, row):
    _env().junior.paint_strip(cv, int(row.id), x, y)


def build():
    with ui.page("Rules"):
        with ui.scroll("list"):
            with ui.rows("strips"):
                ui.canvas("strip", _strip, ground="panel", h="{h}", reads=["strips"], mark=False)


class List(PageHost):
    """The page over Junior `junior`, on `rect` of its content."""

    GROUND = "panel"
    OWN_GROUND = True
    desk, pane = True, False

    def __init__(self, junior):
        kept = junior.ws.kept_hosts
        PageHost.__init__(self, junior.ws, {}, "junior", build, _ui.kept_host(kept, "junior_list", "junior_list", self))
        self.layout, self.junior, self.rect = self, junior, None

    def show(self, rect, vals, dt, word):
        """The page's frame in `rect`, (from one strip to the next, how many) its
        `vals`; `word` is what the window holds of it (`AppHost.window`)."""
        self.rect, self._vals = rect, vals
        self.cx, self.cy, self.cw, self.ch = 0, 0, rect[2], rect[3]
        cv, host = self.ws.sys_canvas, self._host
        vp = cv.viewport()
        cv.set_viewport(vp[0] + rect[0], vp[1] + rect[1], rect[2], rect[3])
        was = host.window(word)
        try:
            self.draw(dt)
        finally:
            host.window(was)
            cv.set_viewport(*vp)

    def _sync(self):
        self.push(self._vals)

    _vals = (1, 0)

    @property
    def moving(self):
        """Whether it coasts: its next frame is due though no input comes."""
        return self._host.moving

    @property
    def busy(self):
        """Whether it coasts or has input its next frame takes."""
        return self._host.moving or not self._host.quiet()

    def point(self, px, py, click):
        """A sample of a press that began on the list."""
        self._page().point(px - self.rect[0], py - self.rect[1], click)

    def wheel(self, wy):
        """The wheel `wy` notches, wherever the pointer rests."""
        h = self._host
        h.px = h.py = 1
        h.wheel(0, wy)
