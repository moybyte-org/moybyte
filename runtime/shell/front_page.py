# Map (grep -n a name to jump there):
#   FrontPage           the app a console starts in (`ws.front_page`)
#   FrontPage.choices   the installed apps that can be one
#   FrontPage.pick      Settings' "Start in"
#   FrontPage.boot      the start: whether there is one to open
#   FrontPage.frame     ...opened once nothing is in its way, then watched
#   FrontPage.home      the HOME key's way to it
#   FrontPage.set_back  Settings' "Back after"
#   FrontPage._look     the return after a while with nobody there
"""The front page: the app a console opens by itself at its start, and comes
back to (owner, 2026-12-29; docs/theme_and_shell_2026-11.md §8.14).

An app whose manifest says `"moybyte": {"start_page": true}` can be it, and
Settings' "Start in" picks one: `front_app` in the settings rows, the cart's
id, absent for the console's own home. The shell knows no app by name.

The home stands beneath it. The console's first frame is the home's, as on
every console, and the app opens over it a few frames later, at full screen,
as a tap on it would open it: its Close and the HOME key there lead to the home. So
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

The HOME key leads to it from everywhere else (`home`).

With nobody touching the console it comes back by itself ("Back after",
`front_back`, seconds, 0 never): over the home after that long, over anything
else after ten minutes at least. `_holds` is what it never comes over. One
wake counts, set for when the time could be up, so no frame asks.

A console with no front page pays one read of a row that is not there."""

import crash_guard as _cg
import scheduler as _scheduler
import ui_draw as _ui_draw
from front import FRONT as _FRONT, SHELL as _SHELL
from ticks import _ticks_ms, _ticks_diff

KEY = "front_app"
BACK = "front_back"
BACKS = (60, 180, 600, 0)       # what "Back after" offers, seconds; 0: never
BACK_DEFAULT = 180
OVER_APP = 600          # at least this long over anything but the home
HELD_S = 10             # how soon it looks again where something holds it
SETTLE = 8              # frames the home shows first: a key held down is heard in them
ASK_MS = 1000           # how often an update still unconfirmed is asked for

_IDLE, _DUE, _WATCHED = 0, 1, 2

try:
    from moy_kernel import unconfirmed as _unconfirmed
except ImportError:     # no image to confirm off a board
    _unconfirmed = None


def _idle_secs():
    """Seconds since anybody touched the console; 0 while it plays music."""
    import devices
    if devices.MEDIA[0]:
        return 0
    try:
        import moy_loop
    except ImportError:         # a console with no screen
        return 0
    return moy_loop.idle_secs()


class FrontPage:

    def __init__(self, ws):
        self.ws = ws
        self.state = _IDLE      # nonzero: `frame` runs
        self.held = False       # something waits for the person on the home (`Notices.restore_left`)
        self.starting = False   # its window opens now: full screen, whatever it was left at
        self._deep_in = False   # its first page is still to show (`_to_first`)
        self._left = 0
        self._at = 0
        self._cid = None
        self._gen = None
        self._there = False
        self._wake = None       # the wake that looks whether nobody is there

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
        self._count()

    def back_secs(self):
        """Settings' "Back after": seconds, 0 never."""
        n = self.ws.system.get(BACK, BACK_DEFAULT)
        return n if n in BACKS else BACK_DEFAULT

    def set_back(self, secs):
        self.ws.system.set(BACK, secs)
        self._count()

    # -- the start -----------------------------------------------------------------

    def boot(self):
        """The console's first frame is up: open the front page, if one is
        picked, from the frames after it."""
        if self.picked() is not None and self.offered() and self.ws.who.front_page:
            self.state = _DUE
            self._left = SETTLE
            self._at = 0
        self._count()

    def frame(self):
        if self._deep_in:
            self._to_first()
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
        if not self._deep_in:
            self.state = _IDLE
            ws.autorun.start_front(None)

    # -- the way back --------------------------------------------------------------

    def shows(self):
        """Whether the front page is what shows, and works."""
        return self._front() and self.ws.run.player.cart_error is None

    def _front(self):
        """Whether its run is what the keys reach, at work or stopped by an error."""
        ws = self.ws
        return (ws.cart or {}).get("id") == self.picked() and ws.wm.input_kind() == "desktop"

    def _over_home(self):
        """Whether nothing is open over the home, or on a desk every window is put away."""
        ws = self.ws
        if ws.wm.mode != "desktop":
            return ws.home.bare()
        for w in ws.wm.windows.values():
            if not w.minimized:
                return False
        return True

    def home(self):
        """The HOME key: True where it leads to the front page, which is
        picked, may open and does not show yet."""
        ws = self.ws
        if (self.app() is None or not self.offered() or not ws.who.front_page
                or self.state == _DUE or self.shows()):
            return False
        cart = self._opens()
        if cart is None:
            return False
        if ws.wm.mode != "desktop" and not ws.home.shown():
            ws.home.go_home()           # what stood in front ends, as the key ends it
        self._start(cart)
        return True

    def _count(self, secs=None):
        """The next look `secs` from now, by default when nobody could have
        been there for as long as "Back after" says; none where it says never
        or no page is picked."""
        sched = _scheduler.SCHED
        if self._wake is not None:
            sched.plain_cancel(self._wake)
            self._wake = None
        back = self.back_secs() if self.picked() is not None and self.offered() else 0
        if back:
            self._wake = sched.plain_after(1000 * (secs or back), self._look)

    def _look(self):
        self._wake = None
        back = self.back_secs()
        if self.state == _DUE or not self.ws.who.front_page or self.shows() and not self._deep():
            self._count()
            return
        left = (back if self._over_home() or self._front() else max(back, OVER_APP)) - _idle_secs()
        if left > 0:
            self._count(min(left, back))
        elif self._holds():
            self._count(HELD_S)
        else:
            self._count()
            _FRONT.take(_SHELL, None, self._return)     # at the next frame's start

    def _holds(self):
        """Whether the page cannot open unasked, or something in front would
        be lost or waits for somebody: a question, words being typed, a match or a game that cannot be put
        aside, an update, the card lent to a computer."""
        ws = self.ws
        drive = ws.usb_drive
        cart = self.app()
        run = self._run()
        return (cart is None or run is not None and run.page_stays or ws.notices.asks(cart) or self.held or ws.confirm.open or ws.input_policy.typing() or not ws.procs.keeps()
                or ws.wm.top_is("update") or drive is not None and drive.on)

    def _run(self):
        """The front page's run, in front or put aside, or None."""
        ws = self.ws
        if (ws.cart or {}).get("id") == self.picked():
            return ws.run
        for p in ws.procs.list:
            if (p.run.project.cart if p.run.project else {}).get("id") == self.picked():
                return p.run
        return None

    def _deep(self):
        """Whether another page of it than its first shows."""
        return self.ws.run.player.face.has_page()

    def _to_first(self):
        """Its first page again: Back, as a person takes it, a page a frame, unless somebody is there."""
        if _idle_secs() < 1:
            self._deep_in = False
        elif self.shows():
            self._deep_in = self._deep() and not self.ws.run.page_stays and self.ws.run.player.face.back()

    def _return(self):
        ws = self.ws
        if self._holds():
            return
        self._deep_in = True
        if self.shows():
            self.state = _WATCHED
        else:
            cart = self._opens()
            if cart is not None:
                if not ws.procs.front_runs(cart):
                    ws.notices.put_aside()
                self._start(cart)
