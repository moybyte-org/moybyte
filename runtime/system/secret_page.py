"""A secret typed on a page of the console's own (`moybyte.secret_ask`).

A program names the secret as `moybyte.secret_set` does, the word for it and
what goes before it in the header line; a person types the rest here, and it
goes to the console's vault. The program sees neither the page nor the text:
its processes that listen on "secret" are told that one was kept.
"""

import moybyte as _moybyte
import ui_draw as _ui_draw
import uitree as ui
import uitree_app
import layout_base as _lb
import devices as _D

KIND = "secret"
MOST = 480                      # a header line's room, `before` in it (moy_vault.h)

s = ui.state(title="", what="", address="", typed="", note="")


def ask(pid, name, address, what, before):
    """`moybyte.secret_ask` as process `pid`: True where the page comes up,
    None on a console that keeps no secret."""
    from front import FRONT
    import app_secrets
    import scheduler
    if app_secrets._N is None:
        return None
    args = [str(a, "utf-8") if isinstance(a, (bytes, bytearray, memoryview)) else str(a) for a in (name, address, what, before)]
    ws = _D.console
    cart = scheduler.SCHED.cart_of(pid) if ws is not None else None
    if cart is None or FRONT.on_screen is None or FRONT.on_screen() != pid:
        return False                    # a service, an app behind another
    FRONT.take(pid, "", lambda: ws.secret_page.open(cart, *args))
    return True


def _me():
    return uitree_app.env()


def _show(title, what, address):
    s.title, s.what, s.address, s.typed, s.note = title, what, address, "", ""
    ui.focus("typed")


def _save():
    s.note = _me().keep(s.typed)


ui.action("leave", "Back", lambda: _me().leave(), keys=("role:back",))
ui.action("save", "Keep it", _save, when="typed", off="grey")


def page():
    with ui.page(""):
        with ui.group("", gap="{@desk?8:6}"):
            ui.label("{what} for {title}", face="title", wrap="word")
            ui.label("Goes to {address} alone. The console keeps it, and no app can read it.", tone="dim", wrap="word")
            ui.field("{what}", "typed", max=MOST, secret=True, edit="open", on="save")
            ui.label("{note}", tone="danger", wrap="word", shown="note")
        with ui.foot():
            ui.button("leave")
            ui.button("save", "primary")


class _Damage:
    def __init__(self, damage):
        self.d = damage

    def all(self):
        self.d.all()


class SecretPage:
    NEEDS = ("surface", "theme", "damage")

    def __init__(self, ws):
        self.ws = ws
        ctx = ws.app_context(KIND, self.NEEDS)
        self._surf, self._theme, self._damage = ctx.surface, ctx.theme, ctx.damage
        self.host = _ui_draw.AppHost()
        self.app = self.name = self.address = self.before = ""
        self._pg = None

    def open(self, cart, name, address, what, before):
        import moy_app
        self.app, self.name, self.address, self.before = moy_app.id_for(cart.get("id"), cart.get("title")), name, address, before
        if self._pg is None:
            self._pg = uitree_app.hosted_page(page, self.host, _Damage(self._damage), env=self)
        self.host.reset()
        self._pg.open()
        self._pg.run(_show, cart.get("title") or self.app, what, address, action="show")
        ui.commit(self._pg)
        self.ws.wm.goto(KIND)
        self.ws.mark_dirty()

    def keep(self, typed):
        """The typed text kept: why not, or "" and the page is left."""
        import app_secrets
        try:
            app_secrets.call(self.app, "set", self.name, self.address, self.before + typed.strip())
        except ValueError:
            return "That can't be used. Check it, and the address."
        except OSError as e:
            return ("%s is signed in there. End that first in Settings, under App permissions." % s.title
                    if e.args[0] == 13 else "This console has no room for it.")
        from sched_proc import SHELL
        _moybyte.WAKES.send(SHELL, self.app, "secret", (self.name,))
        self.leave()
        return ""

    def leave(self):
        self._pg.run(_forget, action="leave")
        self._pg.forget()
        ws = self.ws
        if ws.screen == KIND:
            kinds = ws.wm.stack.kinds()
            ws.wm.goto(kinds[-2] if len(kinds) > 1 else "launcher")
        ws.mark_dirty()

    def handle_input(self, i):
        if i.pressed("b") or i.pressed("stop") or getattr(i, "last_key", 0) == 27:
            self._pg.role("back")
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
        self._pg.paint(dt, cv, th, rect, desk)
        if self.host.owed or self.host.tap == 2:
            self._damage.again()        # a tap's release, next frame


def _forget():
    s.typed = ""
