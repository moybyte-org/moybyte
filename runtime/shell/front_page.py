# Map (grep -n a name to jump there):
#   FrontPage           the app a console starts in (`ws.front_page`)
#   FrontPage.choices   the installed apps that can be one
#   FrontPage.pick      Settings' "Start in"
#   FrontPage.boot      the start: whether there is one to open
#   FrontPage.frame     ...opened once nothing is in its way, then watched
"""The front page: the app a console opens by itself at its start (owner,
2026-12-29; docs/theme_and_shell_2026-11.md §8.14).

An app whose manifest says `"moybyte": {"start_page": true}` can be it, and
Settings' "Start in" picks one: `front_app` in the settings rows, the cart's
id, absent for the console's own home. The shell knows no app by name.

The home stands beneath it. The console's first frame is the home's, as on
every console, and the app opens over it a few frames later, at full screen,
as a tap on it would open it: its Close and the HOME key lead to the home. So
what the start proves (the recovery floor's count, native/moy_kernel) it
proves without the app.

What keeps the home on the screen, in `_stays`' order: an update that has not
confirmed itself yet (waited for: what an app does is not the image's fault),
a key, a button or a finger down as the console starts, or anything already
open over the home (a new console's setup, a question, what a game came back
to), and a restore that stopped midway. Then `_opens` asks for the app: gone,
not permitted yet, or one that twice failed at a start, each said on the home.

A start it failed at is a strike in `crash_guard.Autorun`, by the kernel's
record where the board went down and by `frame` where the app's own error or a
hang ended its run in the start's first minute. The second turns "Start in"
back to the home.

A console with no front page pays one read of a row that is not there."""

import crash_guard as _cg
import ui_draw as _ui_draw
from ticks import _ticks_ms, _ticks_diff

KEY = "front_app"
SETTLE = 8              # frames the home shows first: a key held down is heard in them
ASK_MS = 1000           # how often an update still unconfirmed is asked for

_IDLE, _DUE, _WATCHED = 0, 1, 2

try:
    from moy_kernel import unconfirmed as _unconfirmed
except ImportError:     # no image to confirm off a board
    _unconfirmed = None


class FrontPage:

    def __init__(self, ws):
        self.ws = ws
        self.state = _IDLE      # nonzero: `frame` runs
        self.held = False       # something waits for the person on the home (`Notices.restore_left`)
        self.starting = False   # its window opens now: full screen, whatever it was left at
        self._left = 0
        self._at = 0
        self._cid = None
        self._gen = None
        self._there = False

    # -- the choice ----------------------------------------------------------------

    def choices(self):
        """The installed carts that can be the front page, by title."""
        return sorted((c for c in self.ws.carts.all if c.get("start_page") and c.get("path")),
                      key=lambda c: str(c.get("title") or "").lower())

    def there(self):
        """Whether an installed cart can be it: asked by every pass over
        Settings' rows, so the carts are looked at once a scan."""
        gen = self.ws.carts.gen
        if gen != self._gen:
            self._gen = gen
            self._there = bool(self.choices())
        return self._there

    def offered(self):
        """Whether this console starts in anything: a browser's page is opened
        by its person and is no start."""
        return self.ws.page is None

    def picked(self):
        """The id "Start in" names, installed or not, or None: the home."""
        return self.ws.system.get(KEY) or None

    def app(self):
        """The cart "Start in" names, or None: none picked, or not here."""
        cid = self.picked()
        if cid is not None:
            for c in self.ws.carts.all:
                if c.get("start_page") and c.get("path") and c.get("id") == cid:
                    return c
        return None

    def pick(self, cid):
        """Settings' answer, from the next start on; None is the home. A pick
        is "try again" for an app its crashes turned off."""
        ws = self.ws
        ws.autorun.turned(_cg.FRONT)
        if cid:
            ws.system.set(KEY, cid)
            ws.app_guard.forgive(cid)
            ws.autorun.forgive(cid)
        else:
            ws.system.delete(KEY)

    # -- the start -----------------------------------------------------------------

    def boot(self):
        """The console's first frame is up: open the front page, if one is
        picked, from the frames after it."""
        if self.picked() is not None and self.offered() and self.ws.who.front_page:
            self.state = _DUE
            self._left = SETTLE
            self._at = 0

    def frame(self):
        if self.state == _WATCHED:
            self._watch()
        elif self._stays():
            self.state = _IDLE
        elif self._left:
            self._left -= 1
        elif not self._waits():
            self.state = _IDLE
            cart = self._opens()
            if cart is not None:
                self._start(cart)

    def _stays(self):
        """Whether the home stays: somebody is there, or something waits."""
        ws = self.ws
        p = ws.pointer
        return (self.held or ws.pressed() or ws.input.any_held() or p is not None and p.down
                or ws.confirm.open or ws.popover.open or not ws.home.bare())

    def _waits(self):
        """Whether this image is an update that has not confirmed itself."""
        if _unconfirmed is None:
            return False
        now = _ticks_ms()
        if self._at and _ticks_diff(now, self._at) < ASK_MS:
            return True
        self._at = now or 1
        return bool(_unconfirmed())

    def _opens(self):
        """The cart to open, or None with the reason said on the home."""
        ws = self.ws
        cid = self.picked()
        cart = self.app()
        title = (cart or {}).get("title") or cid.split(".", 1)[-1]
        if ws.autorun.out(_cg.FRONT, cid):
            ws.system.delete(KEY)
            ws.notices.left_off(title, "Settings, Start in")
        elif cart is None:
            ws.notices.notice(_ui_draw.s("front.gone") % title, _ui_draw.s("front.pick"), "warn", 15000)
        elif ws.notices.asks(cart):
            ws.notices.notice(_ui_draw.s("front.asks") % title, _ui_draw.s("front.open"), "warn", 15000)
        else:
            return cart
        return None

    def _start(self, cart):
        ws = self.ws
        self._cid = cart["id"]
        self._at = _ticks_ms()
        self.state = _WATCHED
        self.starting = True
        ws.autorun.start_front(self._cid, lambda: ws.open(cart, counted=True))

    def _watch(self):
        """The start's first minute: an error or a hang that ends its run is a
        strike. Over when the minute is, or when the person left the app."""
        ws = self.ws
        self.starting = False
        pl = ws.run.player
        mine = (ws.cart or {}).get("id") == self._cid
        if mine and pl.cart_error is not None:
            ws.autorun.strike(_cg.FRONT, self._cid)
            ws.prefs.write_now()
        elif mine and _ticks_diff(_ticks_ms(), self._at) < ws.autorun.WINDOW_MS:
            return
        self.state = _IDLE
        ws.autorun.start_front(None)
