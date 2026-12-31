"""The page a person signs an app in to their home on (signin.py's `SignIn`):
a `uitree` page over the whole content, by its step.

  * look, asking: what the console is doing.
  * phone: the QR code on its white quiet zone and what to do with it: whom to
    sign in as, and, where the address is http, that nothing is encrypted. A
    phone has it once it goes on from the page the code opens: then what is
    left to do is on the phone, and New code starts over for another one.
  * yes: which app, as which account, and that it can then control everything,
    locks and garage doors too: an account that is no administrator can. No
    stands first and has the focus. An app nobody checked is named as one,
    and one that works in the background too says that the yes is for that as well.
  * over: connected, or what happened and what to do (signin.py's messages).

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
    app="", address="", user="", note="",
    title="", why="", more="",
    good=False,
    pushed=False, serves=False,
)


def signin_poll(signin):
    """What the page says, read from the SignIn."""
    step = signin.step or "over"
    s.step = "claimed" if signin.claimed() else step
    s.app, s.address, s.user = signin.title, signin.address, signin.user
    s.title, s.why, s.more = signin.why
    s.note = signin.note
    s.good, s.pushed, s.serves = signin.good, signin.pushed, signin.serves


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
    ui.label("Looking for Home Assistant", wrap="word", shown="step=look", **head)
    ui.label("Checking the account", wrap="word", shown="step=asking", **head)
    ui.label("{address}", tone="dim", wrap="char", **say)


def _scan(head, say):
    ui.label("Connect to Home Assistant", wrap="word", **head)
    ui.label("Scan this with your phone, then sign in to Home Assistant.", wrap="word", **say)
    ui.label("Use an account made just for this screen. Admin accounts don't work here.", wrap="word", **say)
    ui.label("To make one: Home Assistant, Settings, People.", tone="dim", wrap="word", **say)
    ui.label("{note}", tone="danger", wrap="word", shown="note", **say)
    ui.label("{address}", tone="dim", wrap="char", **say)
    ui.label("Your phone must be on the same Wi-Fi.", tone="dim", wrap="word", **say)


def _claimed(head, say):
    ui.label("Continue on your phone", wrap="word", **head)
    ui.label("Sign in to Home Assistant there, then come back to this screen.", wrap="word", **say)
    ui.label("Wasn't that your phone? Show a new code.", tone="dim", wrap="word", **say)


def _ask(head, say):
    ui.label("Let {app} control your home?", wrap="word", **head)
    ui.label("It can control everything in Home Assistant, including locks and garage doors.", wrap="word", **say)
    ui.label("It can use this sign-in in the background too, while you're in another app.", wrap="word", shown="serves", **say)
    ui.label("Home Assistant account: {user}", tone="dim", wrap="word", **say)
    ui.label("Nobody has checked this version of the app. Go on only if you know who made it.", tone="danger", wrap="word",
             shown="pushed", **say)


def _over(head, say):
    ui.label("{title}", wrap="word", **head)
    ui.label("{why}", wrap="word", **say)
    ui.label("{more}", wrap="word", tone="{good?dim:text}", shown="more", **say)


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
        _steps(14, {"face": "display", "scale": 4}, {"face": "caption", "scale": 3}, size="large")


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
        cv = self._surf.canvas()
        th = self._theme.colors()
        desk = _lb.metric_class() == _lb.DESK
        large = not desk and min(rect[2], rect[3]) >= LARGE_FROM
        if large != self._large:
            if self._pg is not None:
                self._pg.forget()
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
