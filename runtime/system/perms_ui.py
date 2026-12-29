"""Settings' App permissions page (docs/os_2026-11/processes.md §2): every
cart on the console that lists a permission the install prompt names, a
group per cart and a switch per permission. Turning one off is the consent
record's (`app_perms.Consent.turn`); from the cart's next launch it is absent,
its names `None`, and a cart that requires it is refused with a message
naming it. An app installed with every permission keeps the ones left on.

A compiled cart carrying a native module for a console that does not confine
it (`app_perms.native_switch`) gets one more switch, which names the cart and
shows what a launch does (`app_perms.native_on`): on where Moybyte signed the
cart's modules (`SIGNED_NOTE`), and elsewhere off until the user turns it on
(`NATIVE_NOTE`), consent to `full_access` (`Consent.opt`), from which the cart
runs its native module rather than its wasm one. A signed cart's switch
consents to nothing (`Consent.turn`): it runs on its signature.

Above them, every app that is signed in to a person's home (signin.py), with
the one way out of it. Signing out ends the app's use at once, and the home is
told when it answers; while it has not, the row says so and can be forgotten.
A home never says whether it ended the sign-in, so both say where to look.

A shipped app the shell runs as its own layer (Files, Paint, Appearance) holds
no grant to narrow and is not listed. The page is a `uitree` build that
Settings hosts (`PermsPage`); it reaches the shell through its AppContext
(`PermsPage.NEEDS`): the carts role for the shelf, the install role for the
consent records, the nav role for which carts are the shell's.
"""

import uitree as ui
import uitree_app
import app_perms as _perms

TITLE = "App permissions"
EMPTY = "No app on this console asks for more than a game does."
NATIVE = "native"             # the native-module switch's permission in a row, by consent
SIGNED = "signed"             # ...and by Moybyte's signature
OUT_SAYS = "It can't use Home Assistant after that, until you sign in again."
OUT_DONE = ("To be sure, open this account's profile in Home Assistant, then Security, and delete anything you don't "
            "recognise.")
FORGET_SAYS = ("Home Assistant at %s hasn't answered, so it may still know this console. The console keeps asking. "
               "If you stop it, delete the sign-in yourself: in this account's profile there, under Security.")
REFUSED = "That didn't work: this console's memory didn't take it. Nothing has changed. Try again."

s = ui.state(grants=ui.model(key="id", id="", app="", aid="", perm="", line="", note="",
                          on=False, asked=""),
             homes=ui.model(key="id", id="", app="", aid="", name="", address="", stands=False),
             asking=ui.enum("no", "out", "forget", "told", init="no"), title="", says="")

_SAID = {}                    # the sign-ins the page shows, as the kernel names them


def opened():
    """A row per permission the install prompt names, grouped by cart in
    the shelf's order."""
    ctx = uitree_app.env()
    consent = ctx.install.consent()
    rows = []
    for cart in ctx.carts.all() or ():
        if ctx.nav.is_system_app(cart):
            continue                  # the shell's own: no grant to narrow
        aid = _perms.app_id(cart)
        lines = [(p, _perms.line(p, cart)) for p in _perms.asked(_perms.perms_of(cart), _perms.tiers_of(cart))]
        asked = ""
        if _perms.native_switch(cart):
            signed = _perms.signed_native(cart)
            lines.append((SIGNED if signed else NATIVE,
                          _perms.NATIVE_LINE % (cart.get("title") or "?")))
            asked = " ".join(cart.get("permissions") or ())
        for perm, line in lines:
            on = (_perms.native_on(cart, consent.get(aid)) if perm in (NATIVE, SIGNED)
                  else consent.is_on(aid, perm))
            note = {NATIVE: _perms.NATIVE_NOTE, SIGNED: _perms.SIGNED_NOTE}.get(perm, "")
            rows.append({"id": aid + " " + perm, "app": cart.get("title") or "?", "aid": aid,
                         "perm": perm, "line": line, "note": note, "on": on, "asked": asked})
    s.grants = rows
    cancel()
    read_homes()


def read_homes():
    """The sign-ins, as the kernel has them now."""
    import signin
    got = signin.rows()
    _SAID["rows"] = got
    titles = {_perms.app_id(c): c.get("title") for c in uitree_app.env().carts.all() or ()} if got else {}
    s.homes = [{"id": aid + " " + name, "app": titles.get(aid) or aid, "aid": aid, "name": name,
                "address": address, "stands": stands} for aid, name, address, stands in got]


def ask(row):
    _SAID["row"] = (row.aid, row.name)
    s.title, says = ("Sign %s out?" % row.app, OUT_SAYS) if row.stands else ("Stop asking?", FORGET_SAYS % row.address)
    s.says = says
    s.asking = "out" if row.stands else "forget"


def cancel():
    s.asking = "no"
    s.title = s.says = ""


def answer():
    import signin
    out = s.asking == "out"
    if not (signin.sign_out(_SAID["ws"], *_SAID["row"]) if out else signin.forget(*_SAID["row"])):
        s.says = REFUSED                # the question stays, to be answered again
    elif out:
        s.asking, s.title, s.says = "told", "Signed out", OUT_DONE
    else:
        cancel()
    read_homes()


def turn(row):
    consent = uitree_app.env().install.consent()
    if row.perm == NATIVE:
        consent.opt(row.aid, "full_access", row.on, row.asked.split())
    elif row.perm == SIGNED:
        consent.turn(row.aid, "full_access", row.on)
    else:
        consent.turn(row.aid, row.perm, row.on)
    if row.perm in (NATIVE, SIGNED, "full_access"):
        opened()                    # a manifest's own full_access row reads the same record


ui.hook("opened", opened)
ui.hook("turn", turn, takes="row")
ui.hook("read_homes", read_homes)
ui.action("ask", "Sign out", ask, takes="row")
ui.action("cancel", "Cancel", cancel)
ui.action("answer", "Sign out", answer)


def build():
    with ui.page(""):
        ui.empty(TITLE, icon="check", lines=[EMPTY], shown="!grants && !homes")
        with ui.rows("homes", group="Home Assistant"):
            ui.link("ask", "{.stands?Signed in:Signing out}", label="{.app}")
        with ui.rows("grants", group="{.app}"):
            ui.toggle("{.line}", ".on", on="turn", hint="{.on?Turn off:Turn on}")
            ui.label("{.note}", tone="dim", face="caption", wrap="word", lines=2, shown=".note")
        with ui.dialog("{title}", ["cancel", "answer"], labels=["Cancel", "{asking=out?Sign out:Stop}"], kind="danger",
                       shown="asking=out || asking=forget"):
            ui.label("{says}", wrap="word")
        with ui.dialog("{title}", ["cancel"], labels=["Done"], shown="asking=told"):
            ui.label("{says}", wrap="word")


class PermsPage:
    """The page as Settings hosts it: opened on each visit, drawn into its
    sub page's frame."""

    NEEDS = ("carts", "install", "nav")

    def __init__(self, ctx, host, damage, ws=None):
        _SAID["ws"] = ws
        self.page = uitree_app.hosted_page(build, host, damage, env=ctx)

    def open(self):
        self.page.open()

    def close(self):
        self.page.close()

    def title(self):
        return TITLE

    def back(self):
        """An open question closes first: True where Back took it."""
        if self.page.s._v["asking"] == "no":
            return False
        self.page.run(cancel, action="cancel")
        ui.commit(self.page)
        return True

    def draw(self, cv, th, rect, desk, dt):
        import signin
        if signin.rows() != _SAID.get("rows"):
            self.page.run(read_homes, action="read_homes")
            ui.commit(self.page)
        self.page.paint(dt, cv, th, rect, desk)
