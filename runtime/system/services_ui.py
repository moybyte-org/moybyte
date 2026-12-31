"""Settings, Running in the background: the console's services (`console_services`),
a switch each under its group's caption, a line saying what it does, and
what turning it on needs where it needs something. A `uitree` build that
Settings hosts (`ServicesPage`).

Each row says whether its service runs now, with the memory it holds where
that is counted; the page reads its rows again as one starts or ends.

Turning SSH on with no console password keeps its switch on and opens
the Console password page; the rows are read again when the page shows
after it (`SettingsLayer.pw_gen`, which every save and removal moves). On
a page a Zero serves, each row says the RAM it holds there and the page
what the Zero has free, and a row the Zero refused for memory says so
(console_services), read again as the Zero's report changes
(`scheduler.BOARD_GEN`).
"""

import uitree as ui
import uitree_app
import console_services as _svc
import scheduler as _sched
import ssh_service as _ssh
from ticks import _ticks_ms, _ticks_diff

TITLE = "Nothing here yet"
EMPTY = ["Apps that keep working after", "you close them show up here."]

s = ui.state(free="", svcs=ui.model(key="id", id="", group="", title="", line="", need="",
                                    ram="", on=False, fixed=False))
LOOK_MS = 1000                  # which services run is read again this often


def opened():
    s.svcs = _svc.listed(uitree_app.env().ws)
    s.free = _svc.free_line()


def reread(_sl):
    opened()


def turn(row):
    sl = uitree_app.env()
    _svc.turn(sl.ws, row.id, row.on)
    if row.id == _svc.SSH and row.on and _ssh.available() and not _ssh.is_set(sl.ws):
        sl.open_page("password")
    opened()


ui.hook("opened", opened)
ui.hook("svc_read", reread, takes="arg")
ui.hook("turn", turn, takes="row")


def build():
    with ui.page(""):
        ui.empty(TITLE, icon="check", lines=EMPTY, shown="!svcs")
        ui.label("{free}", wrap="word", shown="free")
        with ui.rows("svcs", group="{.group}"):
            ui.toggle("{.title}", ".on", on="turn", hint="{.on?Turn off:Turn on}", shown="!.fixed")
            ui.label("{.title}", shown=".fixed")
            ui.label("{.ram}", wrap="word", shown=".ram")
            ui.label("{.line}", wrap="word")
            ui.label("{.need}", wrap="word", shown=".need")


class ServicesPage:
    """The page as Settings hosts it: opened on each visit, read again when
    the console password moved under it, drawn into its sub page's frame."""

    def __init__(self, sl, host, damage):
        self.sl = sl
        self.ws = sl.ws
        self.seen = -1
        self.live = self.at = 0
        self.page = uitree_app.hosted_page(build, host, damage, env=sl)

    def _gen(self):
        now = _ticks_ms()
        if self.seen == -1 or _ticks_diff(now, self.at) >= LOOK_MS:
            self.at = now
            self.live = _svc.live(self.ws)
        return self.sl.pw_gen, _sched.BOARD_GEN, self.live

    def open(self):
        self.seen = self._gen()
        self.page.open()

    def close(self):
        self.page.forget()

    def title(self):
        return TITLE

    def back(self):
        return False

    def draw(self, cv, th, rect, desk, dt):
        if self.seen != self._gen():
            self.seen = self._gen()
            self.page.run(reread, self.sl, action="svc_read")
            ui.commit(self.page)
        self.page.paint(dt, cv, th, rect, desk)
