"""The console password's page (`runtime/system/ssh_service.py`'s record),
a `uitree` build any host shows: Settings' Console password, and a
first-run sequence that asks for one.

It says whether a password is set and what it is for, takes a new one
typed twice into secret fields (each character drawn as a `*` but the
one the on-screen keyboard typed last, plain for a second; the on-screen keyboard's Show draws it
plain while held), and saves it where
the two agree and it is long enough; Remove asks first, then takes it away.
Where nothing in use can type, it says so in place of the fields.

Saving starts SSH where Settings' Services has it on and signs every
browser out, as the shell's `passwd` does (`ssh_service.set_password`).
The host hands the page `done(what)`, called with "set" or "removed" after
each, and reads nothing else of it.
"""

import uitree as ui
import uitree_app
import ssh_service as _ssh

TITLE = "Console password"
PW_MAX = 64                     # the bytes a field takes (moy_sh.h's MOY_SH_ASK_MAX, the shell's)
SAYS = ("Signs you in over SSH and pairs a browser with this console. "
        "%d characters or more." % _ssh.MIN_PASSWORD)
SHORT = "Too short: %d characters or more." % _ssh.MIN_PASSWORD
DIFFER = "The two do not match."
SAVED = "Saved. Every browser signs in again with it."
REMOVED = "Removed. SSH stops, and no browser can pair."
REMOVE_SAYS = "SSH stops, and every browser is signed out."

s = ui.state(is_set=False, pw="", again="", msg="", can_type=False, no_keys="", asking=False)


def _ws():
    return uitree_app.env().ws


def opened():
    ws = _ws()
    s.is_set = _ssh.is_set(ws)
    s.pw = s.again = s.msg = ""
    s.asking = False
    s.can_type = bool(ws.text.can_type())
    s.no_keys = ws.no_keyboard_text


def next_field():
    ui.focus("again")


def save():
    pw = s.pw
    if len(pw) < _ssh.MIN_PASSWORD:
        s.msg = SHORT
        return
    if pw != s.again:
        s.msg = DIFFER
        return
    _ssh.set_password(_ws(), pw)
    s.pw = s.again = ""
    s.is_set = True
    s.msg = SAVED
    uitree_app.env().done("set")


def remove():
    s.asking = True


def keep():
    s.asking = False


def remove_yes():
    _ssh.set_password(_ws(), None)
    s.asking = False
    s.is_set = False
    s.pw = s.again = ""
    s.msg = REMOVED
    uitree_app.env().done("removed")


ui.hook("opened", opened)
ui.hook("next_field", next_field)
ui.action("save", "Save", save)
ui.action("remove", "Remove the password", remove, hint="Remove")
ui.action("keep", "Cancel", keep)
ui.action("remove_yes", "Remove", remove_yes)


def build():
    with ui.page(""):
        with ui.group(TITLE):
            ui.info("Password", "{is_set?Set:Not set}", icon="lock")
            ui.label(SAYS, wrap="word")
        with ui.group("New password", shown="can_type"):
            ui.field("Password", "pw", max=PW_MAX, secret=True, on="next_field")
            ui.field("Again", "again", max=PW_MAX, secret=True, on="save")
            ui.label("{msg}", wrap="word", shown="msg")
            ui.button("save")
        with ui.group("New password", shown="!can_type"):
            ui.label("{no_keys}", wrap="word")
        ui.button("remove", "danger", shown="is_set")
        with ui.dialog("Remove the password?", ["keep", "remove_yes"], shown="asking"):
            ui.label(REMOVE_SAYS, wrap="word")


class PasswordPage:
    """The page on a host: opened on each visit, drawn into the frame its
    host began; `done(what)` hears each save ("set") and removal
    ("removed")."""

    def __init__(self, ws, host, damage, done=None):
        self.ws = ws
        self._done = done
        self.page = uitree_app.hosted_page(build, host, damage, env=self)

    def done(self, what):
        if self._done is not None:
            self._done(what)

    def open(self):
        self.page.open()

    def close(self):
        self.page.forget()

    def title(self):
        return TITLE

    def back(self):
        """The removal's question closes first: True where Back took it."""
        if not self.page.s._v["asking"]:
            return False
        self.page.run(keep, action="keep")
        ui.commit(self.page)
        return True

    def draw(self, cv, th, rect, desk, dt):
        self.page.paint(dt, cv, th, rect, desk)
