"""Settings' Services page: the console's services (`console_services`),
a switch each under its group's caption, a line saying what it does, and
what turning it on needs where it needs something. A `uitree` build that
Settings hosts (`ServicesPage`).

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

TITLE = "Services"
EMPTY = "Nothing on this console runs in the background."

s = ui.state(free="", svcs=ui.model(key="id", id="", group="", title="", line="", need="",
                                    ram="", on=False))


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
        ui.empty(TITLE, icon="check", lines=[EMPTY], shown="!svcs")
        ui.label("{free}", wrap="word", shown="free")
        with ui.rows("svcs", group="{.group}"):
            ui.toggle("{.title}", ".on", on="turn", hint="{.on?Turn off:Turn on}")
            ui.label("{.line}", wrap="word")
            ui.label("{.ram}", wrap="word", shown=".ram")
            ui.label("{.need}", wrap="word", shown=".need")


class ServicesPage:
    """The page as Settings hosts it: opened on each visit, read again when
    the console password moved under it, drawn into its sub page's frame."""

    def __init__(self, sl, host, damage):
        self.sl = sl
        self.ws = sl.ws
        self.seen = -1
        self.page = uitree_app.hosted_page(build, host, damage, env=sl)

    def _gen(self):
        return self.sl.pw_gen, _sched.BOARD_GEN

    def open(self):
        self.seen = self._gen()
        self.page.open()

    def close(self):
        self.page.close()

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
