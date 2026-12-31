"""Pairing the console with the house's Home Assistant, on a page of the
console's own.

A program that offers the console as a device (`moybyte.house`) asks for the
page (`moybyte.house.pair`); from there on it is the console's: the kernel makes
the key and listens (native/moy_net/moy_house.h's THE PAIRING), a person adds
the console in Home Assistant and types the key shown here, by hand or copied
from the QR code. The program sees neither the page nor the key.

The steps, `PairHome.step`:

  is      paired already: with whom, and Disconnect
  shown   the key, for five minutes, while the page is up
  over    paired, or why not

While the key is shown the glass stays lit (`IdleLadder.stay`): the person
types on another device. Leaving the page ends the listening.
"""

import moybyte as _moybyte
import ui_draw as _ui_draw
import uitree as ui
import uitree_app
import moy_qr as _qr
import layout_base as _lb
import devices as _D

try:
    import moy_http as _N
except ImportError:  # pragma: no cover -- a build without the client
    _N = None
if not hasattr(_N, "house_pair"):       # an image that leaves the device out
    _N = None

PAGE_MS = 250                   # the page's beat
KIND = "pairhome"
NONE, SHOWN, PAIRED, TIME, FAILED = range(5)        # moy_house.h's MOY_HOUSE_P*
UNPAIRED, OLD = 1, 4                                # ... and MOY_HOUSE_UNPAIRED, _OLD

_LATE = "This Home Assistant is older than 2026.10. When the connection ends, the console can't start it again: " \
        "update Home Assistant."
_TAKES = "Another app connected this console before. Adding it here ends that connection."
_OVER = {
    PAIRED: ("Connected", "This console is now a device in Home Assistant."),
    TIME: ("Time's up", "Nobody typed the key. Try again with a new one."),
    FAILED: ("That didn't work", "The console couldn't wait for Home Assistant. Restart it, then try again."),
}

s = ui.state(
    step=ui.enum("is", "shown", "over", init="shown"),
    name="", key="", note="", title="", why="", good=False,
)


def late(met):
    """Whether `met` ("Home Assistant 2026.9.1") is one that takes no call."""
    try:
        year, month = [int(n) for n in met.split(" ")[-1].split(".")[:2]]
    except ValueError:
        return False
    return (year, month) < (2026, 10)


def ask(pid):
    """`moybyte.house.pair` for process `pid`: True where the page comes up."""
    from front import FRONT
    ws = _D.console
    if _N is None:
        return None
    offers = pid if _N.house_state(pid) >= 0 else _service_of(pid)
    if ws is None or offers is None or FRONT.on_screen is None or FRONT.on_screen() != pid:
        return False
    FRONT.take(pid, "", lambda: ws.pair_home.open(offers))
    return True


def _service_of(pid):
    """The service of `pid`'s app where it offers the console, else None."""
    from scheduler import SCHED
    p = SCHED.find(SCHED.app_id(pid))
    return p.pid if p is not None and _N.house_state(p.pid) >= 0 else None


def _me():
    return uitree_app.env()._pair


def pair_poll(me):
    s.step, s.name, s.note = me.step, me.name, me.note
    s.title, s.why = me.why
    s.good = me.good
    s.key = " ".join([me.key[i:i + 4] for i in range(0, len(me.key), 4)])


def _forget():
    s.key = ""


ui.action("leave", "Back", lambda: _me().leave(), keys=("role:back",))
ui.action("done", "Done", lambda: _me().leave())
ui.action("again", "New key", lambda: _me().start())
ui.action("disconnect", "Disconnect", lambda: _me().disconnect())


def draw_qr(cv, x, y, w, h):
    uitree_app.env().draw_qr(cv, (x, y, w, h))


def _shown():
    with ui.split("{@wide?row:col}", sizes="{@wide?1 2:2 3}"):
        ui.canvas("qr", draw_qr)
        with ui.group("", gap="{@desk?8:6}"):
            ui.label("Add to Home Assistant", face="title", wrap="word")
            ui.label("There, open Settings, Devices & services. Add {name} and type this key:", wrap="word")
            ui.label("{key}", face="title", wrap="word")
            ui.label("Without the spaces. A phone can copy it from the code.", tone="dim", wrap="word")
            ui.label("{note}", tone="danger", wrap="word", shown="note")


def _said(*buttons):
    def case():
        with ui.group("", gap="{@desk?8:6}"):
            ui.label("{title}", face="title", wrap="word")
            ui.label("{why}", wrap="word")
            ui.label("{note}", tone="dim", wrap="word", shown="note")
        with ui.foot():
            for name, kind, shown in buttons:
                ui.button(name, kind, **({"shown": shown} if shown else {}))
    return case


def pair_page():
    with ui.page(""):
        ui.switch("step", {
            "shown": _shown,
            "is": _said(("disconnect", "normal", None), ("done", "primary", None)),
            "over": _said(("done", "primary", "good"), ("again", "primary", "!good"))})


class _Damage:
    def __init__(self, damage):
        self.d = damage

    def all(self):
        self.d.all()


class PairHome:
    """The page: its steps, and what the kernel says of them each beat."""

    def __init__(self, ws):
        self.ws = ws
        self.step = "shown"
        self.name = self.key = self.note = self.takes = ""
        self.why = ("", "")
        self.good = False
        self.pid = None
        self._beat = None
        self.ui = PairUI(ws.app_context(KIND, PairUI.NEEDS), self)

    def open(self, pid):
        self.leave()
        import ssh_service
        ssh_service.house_names(self.ws)
        self.pid, self.name = pid, ssh_service.name(self.ws)
        if _N.house_state(pid) == UNPAIRED:
            self.start()
        else:
            self._say_paired("is")
        self._beat = _D.as_shell(lambda: _moybyte.WAKES.every(PAGE_MS, self._on_beat))
        self.ui.host.reset()
        self.ws.wm.goto(KIND)
        self.ws.mark_dirty()

    def start(self):
        """A key, and the wait for who types it."""
        self.key = _N.house_pair()
        self.takes = _TAKES if _N.house_takes() else ""
        self.step, self.note, self.good = "shown", self.takes, False
        if not self.key:
            self._over(FAILED)
        self.ws.mark_dirty()

    def _say_paired(self, step):
        met = _N.house_met()
        self.step, self.good = step, True
        self.note = _LATE if _N.house_state(self.pid) == OLD or late(met) else ""
        self.why = ("Connected", "This console is a device in %s." % (met or "Home Assistant"))

    def _over(self, what):
        self.step, self.key, self.note, self.good = "over", "", "", what == PAIRED
        self.why = _OVER[what]
        if self.good:
            self.note = _LATE if late(_N.house_met()) else ""

    def disconnect(self):
        """The key gone; the entry in Home Assistant is its owner's to remove."""
        held = _N.house_forget() != 0
        self.step, self.good, self.note = "over", not held, ""
        self.why = (("That didn't work", "Home Assistant can connect again after a restart. Please try again.") if held else
                    ("Disconnected", "You can now delete the console in Home Assistant, too."))
        self.ws.mark_dirty()

    def leave(self):
        if self._beat is None:
            return
        beat, self._beat = self._beat, None
        _D.as_shell(lambda: _moybyte.WAKES.cancel(beat))
        _N.house_pair_stop()
        self.key = ""
        self.ui.close()
        ws = self.ws
        if ws.screen == KIND:
            kinds = ws.wm.stack.kinds()
            ws.wm.goto(kinds[-2] if len(kinds) > 1 else "launcher")
        ws.mark_dirty()

    def _on_beat(self):
        if KIND not in self.ws.wm.stack.kinds():
            return self.leave()         # Home, a window closed
        if self.step != "shown":
            return
        lad = getattr(self.ws, "idle_ladder", None)
        if lad is not None:
            lad.stay()                  # the person types elsewhere
        was = self.note
        got = _N.house_pairing()
        if got != SHOWN:
            self._over(got if got in _OVER else FAILED)
        else:
            w = getattr(self.ws, "wifi", None)
            self.note = self.takes if w is None or w.status()[0] else "This console isn't on your Wi-Fi yet."
        if self.step != "shown" or self.note != was:
            self.ws.mark_dirty()


class PairUI:
    """The page on its own AppHost, its keys and pointer, and the code's matrix."""

    NEEDS = ("surface", "theme", "damage")

    def __init__(self, ctx, pair):
        self._surf = ctx.surface
        self._theme = ctx.theme
        self._damage = ctx.damage
        self._pair = pair
        self._qr = ("", None)           # (the key it holds, its matrix)
        self.host = _ui_draw.AppHost()
        self._pg = None

    def page(self):
        if self._pg is None:
            self._pg = uitree_app.hosted_page(pair_page, self.host, _Damage(self._damage), env=self)
            self._pg.open()
        return self._pg

    def close(self):
        self._qr = ("", None)
        if self._pg is not None:
            self._pg.run(_forget, action="leave")
            self._pg.forget()

    def handle_input(self, i):
        if i.pressed("b") or i.pressed("stop") or getattr(i, "last_key", 0) == 27:
            self.page().role("back")
        elif self.host.keys(i):
            self._damage.all()
        return True

    def handle_pointer(self, px, py, click):
        p = self._surf.pointer()
        if self.host.point(px, py, click, p is not None and p.down):
            self._damage.all()
        return True

    def draw(self, rect, dt=0.0):
        cv, th = self._surf.canvas(), self._theme.colors()
        desk = _lb.metric_class() == _lb.DESK
        self.host.begin(cv, th, rect, desk)
        pg = self.page()
        pg.run(pair_poll, self._pair, action="pair_poll")
        ui.commit(pg)
        pg.paint(dt, cv, th, rect, desk)
        if self.host.owed or self.host.tap == 2:
            self._damage.again()        # a tap's release, next frame

    def draw_qr(self, cv, rect):
        key = self._pair.key
        if not key:
            return
        if key != self._qr[0]:
            self._qr = (key, _qr.encode(key))
        _qr.draw(cv, rect, self._qr[1])
