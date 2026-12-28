"""The page a person signs an app in to their home on (signin.py's `SignIn`):
a `uitree` page over the whole content, by its step.

  * look, asking: what the console is doing.
  * phone: the QR code on its white quiet zone and what to do with it: whom to
    sign in as, and, where the address is http, that nothing is encrypted. A
    phone has it once it goes on from the page the code opens: then what is
    left to do is on the phone, and New code starts over for another one.
  * yes: which app, as which user, and what that means, said plainly: a user
    who is no administrator moves every device in the home all the same, and
    an app can ask the home for a token of its own, which signing out here
    does not end. No stands first and has the focus.
  * over: signed in, or why not, and Try again.

Back leaves from every step; what the home gave without a yes is given back.
"""

import ui_draw as _ui_draw
import uitree as ui
import uitree_app
import moy_qr as _qr
import layout_base as _lb

s = ui.state(
    step=ui.enum("look", "phone", "claimed", "asking", "yes", "over", init="look"),
    app="", address="", user="", why="", note="",
    good=False,
    pushed=False,
)


def signin_poll(signin):
    """What the page says, read from the SignIn."""
    step = signin.step or "over"
    s.step = "claimed" if signin.claimed() else step
    s.app, s.address, s.user = signin.title, signin.address, signin.user
    s.why, s.note = signin.why, signin.note
    s.good, s.pushed = signin.good, signin.pushed


def _sign():
    return uitree_app.env()._signin


def leave():
    _sign().leave()


def again():
    _sign().again()


def no():
    _sign().answer(False)


def yes():
    _sign().answer(True)


ui.action("leave", "Back", leave, keys=("role:back",))
ui.action("new_code", "New code", again)
ui.action("try_again", "Try again", again)
ui.action("done", "Done", leave)
ui.action("no", "No", no)
ui.action("yes", "Yes", yes)


def draw_qr(cv, x, y, w, h):
    uitree_app.env().draw_qr(cv, (x, y, w, h))


def _waits():
    ui.label("One moment", face="title", wrap="word")
    ui.label("Looking at {address}", tone="dim", wrap="word", shown="step=look")
    ui.label("Asking your home who signed in", tone="dim", wrap="word", shown="step=asking")


def _phone():
    with ui.split("{@wide?row:col}", sizes="{@wide?1 2:1 1}"):
        ui.canvas("qr", draw_qr)
        with ui.group(""):
            ui.label("Scan this with your phone", face="title", wrap="word")
            ui.label("Sign in there with a user made for this screen alone, no administrator. The phone has to be in "
                     "the same Wi-Fi.", wrap="word")
            ui.label("{address}", face="mono", tone="value", wrap="char")
            ui.label("{note}", tone="danger", wrap="word", shown="note")


def _claimed():
    ui.label("Now on your phone", face="title", wrap="word")
    ui.label("Sign in there, then look here again.", wrap="word")
    ui.label("If it wasn't your phone that took the code, show a new one.", tone="dim", wrap="word")
    with ui.foot():
        ui.button("new_code")


def _yes():
    ui.label("Let {app} use your home?", face="title", wrap="word")
    ui.label("As {user}, at {address}", tone="value", wrap="word")
    ui.label("Nobody has checked this app: it came from a computer, not from Get Carts.", tone="danger", wrap="word",
             shown="pushed")
    ui.label("It can then move everything in your home, locks and garage doors too, though that user is no "
             "administrator.", wrap="word")
    ui.label("The app can ask your home for a lasting token of its own. Signing out here does not end that one: "
             "delete it in the user's profile in your home.", tone="dim", wrap="word")
    with ui.foot():
        ui.button("no")
        ui.button("yes", "primary")


def _over():
    ui.label("Signed in", face="title", shown="good")
    ui.label("Not signed in", face="title", shown="!good")
    ui.label("{why}", wrap="word")
    with ui.foot():
        ui.button("done", "primary", shown="good")
        ui.button("try_again", "primary", shown="!good")


def signin_page():
    with ui.page(""):
        ui.switch("step", {"look": _waits, "asking": _waits, "phone": _phone, "claimed": _claimed, "yes": _yes,
                           "over": _over})


class _Damage:
    def __init__(self, damage):
        self.d = damage

    def all(self):
        self.d.all()


class SignInUI:
    """The page on its own AppHost, its keys and pointer, and the code's matrix."""

    NEEDS = ("surface", "theme", "damage")

    def __init__(self, ctx, signin, names):
        self._surf = ctx.surface
        self._theme = ctx.theme
        self._damage = ctx.damage
        self._signin = signin
        self._qr = ("", None)           # (the address it encodes, its matrix)
        self.host = _ui_draw.AppHost()
        self._pg = None

    def page(self):
        if self._pg is None:
            self._pg = uitree_app.hosted_page(signin_page, self.host, _Damage(self._damage), env=self)
            self._pg.open()
        return self._pg

    def on_enter(self):
        self.host.reset()

    def close(self):
        """The page is left (signin.py's `leave`)."""
        self._qr = ("", None)           # its address is a secret
        if self._pg is not None:
            self._pg.close()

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
        cv = self._surf.canvas()
        th = self._theme.colors()
        desk = _lb.metric_class() == _lb.DESK
        self.host.begin(cv, th, rect, desk)
        pg = self.page()
        pg.run(signin_poll, self._signin, action="signin_poll")
        ui.commit(pg)
        pg.paint(dt, cv, th, rect, desk)
        if self.host.owed or self.host.tap == 2:
            self._damage.again()        # a tap's release, next frame

    def draw_qr(self, cv, rect):
        url = self._signin.url()
        if not url:
            return
        if url != self._qr[0]:
            self._qr = (url, _qr.encode(url))
        _qr.draw(cv, rect, self._qr[1])
