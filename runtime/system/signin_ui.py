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

LARGE_FROM = 700                # pixels of the shorter side: a ten-inch panel's page is large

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


def _waits(head, say):
    ui.label("One moment", wrap="word", **head)
    ui.label("Looking at {address}", tone="dim", wrap="word", shown="step=look", **say)
    ui.label("Asking your home who signed in", tone="dim", wrap="word", shown="step=asking", **say)


def _scan(head, say):
    ui.label("Scan this with your phone", wrap="word", **head)
    ui.label("Sign in there with a user made for this screen alone, no administrator. The phone has to be in "
             "the same Wi-Fi.", wrap="word", **say)
    ui.label("{address}", tone="value", wrap="char", **say)
    ui.label("{note}", tone="danger", wrap="word", shown="note", **say)


def _claimed(head, say):
    ui.label("Now on your phone", wrap="word", **head)
    ui.label("Sign in there, then look here again.", wrap="word", **say)
    ui.label("If it wasn't your phone that took the code, show a new one.", tone="dim", wrap="word", **say)


def _ask(head, say):
    ui.label("Let {app} use your home?", wrap="word", **head)
    ui.label("As {user}, at {address}", tone="value", wrap="word", **say)
    ui.label("Nobody has checked this app: it came from a computer, not from Get Carts.", tone="danger", wrap="word",
             shown="pushed", **say)
    ui.label("It can then control everything in your home, locks and garage doors too, though that user is no "
             "administrator.", wrap="word", **say)
    ui.label("The app can ask your home for a lasting token of its own. Signing out here does not end that one: "
             "delete it in the user's profile in your home.", tone="dim", wrap="word", **say)


def _over(head, say):
    ui.label("Signed in", wrap="word", shown="good", **head)
    ui.label("Not signed in", wrap="word", shown="!good", **head)
    ui.label("{why}", wrap="word", **say)


def _steps(gap, head, say, **p):
    """A step's words in a group of `p`, its first line by `head` and the
    rest by `say`, and its buttons in the foot."""
    def said(body, *buttons):
        def case():
            with ui.group("", gap=gap, **p):
                body(head, say)
            if buttons:
                with ui.foot():
                    for name, kind, shown in buttons:
                        ui.button(name, kind, **({"shown": shown} if shown else {}))
        return case

    def phone():
        with ui.split("{@wide?row:col}", sizes="{@wide?1 2:2 3}"):
            ui.canvas("qr", draw_qr)
            with ui.group("", gap=gap, **p):
                _scan(head, say)

    ui.switch("step", {
        "look": said(_waits), "asking": said(_waits), "phone": phone,
        "claimed": said(_claimed, ("new_code", "normal", None)),
        "yes": said(_ask, ("no", "normal", None), ("yes", "primary", None)),
        "over": said(_over, ("done", "primary", "good"), ("try_again", "primary", "!good"))})


def signin_page():
    with ui.page(""):
        _steps("{@desk?8:6}", {"face": "title"}, {})


def large_page():
    """On a big glass, read across a room."""
    with ui.page(""):
        _steps(14, {"face": "display", "scale": 4}, {"face": "display", "scale": 3}, size="large")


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
        self._large = False

    def page(self):
        if self._pg is None:
            self._pg = uitree_app.hosted_page(large_page if self._large else signin_page, self.host, _Damage(self._damage), env=self)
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
        large = not desk and min(rect[2], rect[3]) >= LARGE_FROM
        if large != self._large:
            if self._pg is not None:
                self._pg.close()
            self._large, self._pg = large, None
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
