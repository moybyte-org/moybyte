# Map (grep -n a name to jump there):
#   SignIn                 a person signs an app in to their home: the page's steps
#   start                  the kernel's half kept going, from the console's first frame
#   rows, sign_out, forget Settings' list of the sign-ins (perms_ui.py)
"""Signing an app in to a person's Home Assistant, on their phone.

The console asks, never the app: the app names itself and its address
(`moybyte.home_signin`), and from there on this page has the glass
(signin_ui.py), the kernel the tokens (native/moy_net/moy_token.h) and the
phone the password. The steps, `SignIn.step`:

  look    the address is asked what it is; `wrong` where that ends it
  phone   the QR code, and the phone on its way with it
  asking  the code became tokens, and the server says who it was
  yes     the person is asked: this app, that user
  over    signed in, or why not

ONE'S OWN GLASS. A browser's terminal and an SSH session run Python here, so
one of them could answer for the person. From the QR code to the answer
neither is let in: the web server signs every browser out and has the
sign-in's phone alone (moy_webhost.c), the SSH server is shut, and both serve
again afterwards.
What is on the console's own USB port stays: whoever holds the cable holds
the console. Neither does it keep out what runs in this Python already: a
program somebody left running from a terminal, a cart with full access
(docs/os_2026-11/threat_model.md).

Until it is over the glass stays lit (`IdleLadder.stay`), as if touched; every
step but the last has its own time.

The kernel's work goes on without the page: an access token is made again
while an app wants it, a sign-in nobody said yes to is taken back
(`moy_token_tick`), from a timer of the shell's that is gone while there is
nothing to do. The radio is held while the page is up, and for a moment after
it, after a sign-out and at a start that finds a sign-in to give back; a home
that does not answer then is asked again whenever something else has the radio
on.
"""

import moybyte as _moybyte

try:
    import moy_http as _N
except ImportError:  # pragma: no cover -- a build without the client
    _N = None
if not hasattr(_N, "signin_look"):      # an image that leaves the sign-in out
    _N = None

try:
    import moy_log as _L
except ImportError:  # pragma: no cover -- the same
    _L = None

import devices as _D

PAGE_MS = 200
IDLE_MS = 1000
GIVE_BACK = 15                          # beats of it the radio is held for to give one back
FOR_THE_PAGE = 1 << 29
GRANTS = 2                              # moy_vault.h's MOY_VAULT_GRANTS
TAG = "signin"

# native/moy_net/moy_token.h's and moy_signin.h's.
BUSY, HOME, SILENT, CERT, TLS, MOVED, OTHER, NEW = range(1, 9)
T_NONE, T_CODE, T_WHO, T_ASK, T_DONE, T_FAILED = range(6)
W_NETWORK, W_CODE, W_ANSWER, W_KEEP, W_NO, W_ADMIN = range(1, 7)
OFF, SHOWN, CLAIMED, BACK, ENDED = range(5)
E_TIME, E_DENIED = 1, 2
TEXT_HOME, TEXT_URL, TEXT_USER, TEXT_LEFT = range(4)

# What the last page says: its title, what happened, what to do.
_ADDRESS = {
    SILENT: ("Can't reach Home Assistant", "Nothing answers at %s.",
             "Check the address, and that Home Assistant is running in the same network."),
    CERT: ("This connection isn't trusted",
           "The certificate at %s didn't check out. One you made yourself doesn't work here.",
           "Use one from a public issuer, or go back and type the http address if an unencrypted connection is fine "
           "for you."),
    TLS: ("No https on this console", "It can't check the certificate at %s.",
          "Go back and type the http address if an unencrypted connection is fine for you."),
    MOVED: ("That address has moved", "%s sends you on to another one.",
            "Open it in a browser, then go back and type the address you end up at."),
    OTHER: ("That isn't Home Assistant", "Something else answers at %s.",
            "Go back and type the address you use for Home Assistant in a browser."),
    NEW: ("Home Assistant isn't set up yet", "It runs at %s, but nobody has set it up.",
          "Finish that in a browser, then try again."),
}
_WHY = {
    W_NETWORK: ("Home Assistant stopped answering", "This screen isn't connected.",
                "Check that it is still running, then try again."),
    W_CODE: ("That didn't work", "Home Assistant didn't accept the sign-in.", "Try again."),
    W_ANSWER: ("That didn't work", "Home Assistant answered with something this console doesn't know.",
               "Update both, then try again."),
    W_KEEP: ("Couldn't save the sign-in", "This console's memory didn't take it, so this screen isn't connected.",
             "Try again."),
    W_NO: ("Not connected", "This app can't use Home Assistant.", ""),
    W_ADMIN: ("That's an admin account",
              "This screen needs a normal one. In Home Assistant, open Settings, then People, and add a person for "
              "this screen who can log in, with Administrator turned off.", "Then try again."),
}
_ENDED = {
    E_TIME: ("That took too long", "A code only works for a few minutes.", "Try again for a new one."),
    E_DENIED: ("Not connected", "The sign-in was stopped in Home Assistant.", "Try again."),
}
_NO_WIFI = "No Wi-Fi", "This console isn't in a network yet.", "Connect it in Settings, then try again."
_NO_START = "That didn't work", "This console can't answer your phone right now.", "Try again."

NOTHING = "", "", ""

_timer = [None]
_shown = [None, ()]                     # the console, the sign-ins at the last beat
_radio = [None, 0]                      # (the console that holds it, the beats left)


def available():
    return _N is not None


def _as_shell(fn):
    if _L is None:
        return fn()
    was = _L.current()
    _L.current(_D.SHELL)
    try:
        return fn()
    finally:
        _L.current(was)


def start(ws):
    """The kernel's half kept going until it has nothing left to do, the radio
    held for the first GIVE_BACK beats of it: after the page, after a
    sign-out, and at the console's first frame where something is left of a
    sign-in the power cut short (`Workstation.boot_services`)."""
    _hold(ws, GIVE_BACK)
    _shown[0], _shown[1] = ws, rows()
    if _timer[0] is None:
        _timer[0] = _as_shell(lambda: _moybyte.WAKES.every(IDLE_MS, _tick))


def rows():
    """[(app id, name, address, it stands)] of the console's sign-ins; one
    that does not stand waits for its home to be told."""
    out = []
    for i in range(GRANTS if _N is not None else 0):
        line = _N.signin_line(i)
        if line:
            st, app, name, address = line.split("\t")
            out.append((app, name, address, st == "2"))
    return out


def sign_out(ws, app, name):
    """The app has the home no more, from now; the home is told as soon as it
    answers. False where the flash would not keep that."""
    ok = _N.signin_out(app, name) == 0
    start(ws)
    return ok


def forget(app, name):
    """One the home was not told about, forgotten: the person was told that it
    stands there until they delete it."""
    return _N.signin_forget(app, name) == 0


def stop():
    t, _timer[0] = _timer[0], None
    if t is not None:
        _as_shell(lambda: _moybyte.WAKES.cancel(t))


def _tick():
    busy = _N.signin_tick()
    was, _shown[1] = _shown[1], rows()
    if was != _shown[1]:
        _shown[0].mark_dirty()              # Settings may show the list
    if _radio[0] is not None:
        _radio[1] -= 1
        if not busy or _radio[1] <= 0:
            _let_go()
    if not busy:
        stop()


def _hold(ws, beats):
    if _radio[0] is None:
        ws.spine.wifi_hold(TAG)
    _radio[0], _radio[1] = ws, beats


def _let_go():
    ws, _radio[0] = _radio[0], None
    ws.spine.wifi_release(TAG)


def _net():
    try:
        import moy_net
        return moy_net
    except ImportError:  # host: the runtime package
        from runtime import net_binding
        return net_binding


class SignIn:
    """The page's steps and what it says. One at a time: `open` ends the one before."""

    def __init__(self, ws, names):
        from signin_ui import SignInUI
        self.ws = ws
        self.step = ""
        self.app = self.title = self.name = self.typed = self.address = self.note = self.user = ""
        self.why = NOTHING
        self.pushed = self.good = self.shut = False
        self._beat = None
        self.ui = SignInUI(ws.app_context("signin", SignInUI.NEEDS), self, names)

    # -- opened and left ---------------------------------------------------------

    def open(self, app, title, name, address, pushed=False):
        """The page for `app`'s sign-in `name` at `address`: True, or False
        where this console has none, and ValueError for no address."""
        if _N is None:
            return False
        self.leave()
        if _N.signin_look(address):
            raise ValueError("an address such as http://192.168.1.5:8123")
        self.app, self.title, self.name, self.pushed = app, title, name, pushed
        self.typed = address
        _hold(self.ws, FOR_THE_PAGE)
        stop()                          # the page's own beat drives the kernel's half
        self._beat = _as_shell(lambda: _moybyte.WAKES.every(PAGE_MS, self._on_beat))
        self._start()
        self.ui.on_enter()
        self.ws.wm.goto("signin")
        self.ws.mark_dirty()
        return True

    def _start(self):
        self.step, self.why, self.note, self.user, self.good = "look", NOTHING, "", "", False
        self.address = self.typed

    def again(self):
        """Try again, or a new code for another phone."""
        _N.signin_no()
        _N.signin_stop()
        if _N.signin_look(self.typed) == 0:
            self._start()
        self.ws.mark_dirty()

    def leave(self):
        """Back, from wherever it stands: what is under way ends, and what the
        home gave without a yes is taken back."""
        ws = self.ws
        if self.step:
            self.step = ""
            _N.signin_no()
            _N.signin_stop()
            beat, self._beat = self._beat, None
            _as_shell(lambda: _moybyte.WAKES.cancel(beat))
            self.ui.close()
            self._shut(False)
            start(ws)
        if ws.screen == "signin":
            kinds = ws.wm.stack.kinds()
            ws.wm.goto(kinds[-2] if len(kinds) > 1 else "launcher")
        ws.mark_dirty()

    def _shut(self, on):
        """The SSH server shut, or let back in where this page shut it: True
        once nobody is in."""
        import ssh_service
        if on != self.shut:
            self.shut = on
            ssh_service.shut(self.ws, on)
        return ssh_service.gone()

    def _on_beat(self):
        lad = getattr(self.ws, "idle_ladder", None)
        if lad is not None and self.step != "over":
            lad.stay()                  # the person types on their phone
        if "signin" not in self.ws.wm.stack.kinds():
            self.leave()                # Home, a window closed: nobody said yes
        elif self.poll():
            self.ws.mark_dirty()

    # -- the steps -----------------------------------------------------------------

    def _here(self):
        """(the console as a phone reaches it, its Host header; the port it serves on)."""
        net, wh = _net(), self.ws.webhost
        port = getattr(wh, "port", None) or 80
        ip = getattr(wh, "ip", None) or net.wc_state()[3]
        status = getattr(net, "wifi_status", None)
        if not ip and status is not None:
            ip = status()[4]
        return ("%s:%d" % (ip, port) if port != 80 else ip) if ip else "", port

    def _over(self, why, good=False):
        self.step, self.why, self.good = "over", why, good
        _N.signin_stop()
        self._shut(False)

    def _show(self):
        if not self._shut(True):
            return                      # a session on its way out: asked again
        here, port = self._here()
        if not here:
            return self._over(_NO_WIFI)
        if _N.signin_phone(here):
            return self._over(_NO_START)
        if _net().web_signin(port):
            return self._over(_NO_START)
        self.step = "phone"
        self.note = ("This connection isn't encrypted. Others on your Wi-Fi could read it."
                     if self.address[:6] != "https:" else "" if _N.signin_s256() else
                     "This Home Assistant is older than 2026.10. Updating it makes signing in safer.")

    def poll(self):
        """A step on, PAGE_MS after the last: True when what it says changed."""
        if not self.step:
            return False
        was = (self.step, self.why, self.claimed())
        _N.signin_tick()
        if self.step == "look":
            st = _N.signin_looked()
            if st == HOME:
                self.address = _N.signin_text(TEXT_HOME)
                self._show()
            elif st != BUSY:
                head, why, more = _ADDRESS.get(st, _ADDRESS[OTHER])
                self._over((head, why % self.typed, more))
        elif self.step == "phone":
            st, why = _N.signin_state()
            if st == BACK:
                rc = _N.signin_begin(self.app, self.name)
                if rc == 0:
                    self.step = "asking"
                elif rc != -11:
                    self._over(_WHY[W_NETWORK])
            elif st in (ENDED, OFF):
                self._over(_ENDED.get(why, _ENDED[E_TIME]))
        elif self.step in ("asking", "yes"):
            st, why = _N.signin_token()
            if st == T_ASK and self.step == "asking":
                self.user = _N.signin_text(TEXT_USER) or "an account without a name"
                self.step = "yes"
            elif st == T_FAILED:
                self._over(_WHY.get(why, _WHY[W_NETWORK]))
        return was != (self.step, self.why, self.claimed())

    def claimed(self):
        return self.step == "phone" and _N.signin_state()[0] != SHOWN

    def url(self):
        return _N.signin_text(TEXT_URL) if self.step == "phone" else ""

    def answer(self, yes):
        """The person's word, from the page's own button."""
        if self.step != "yes":
            return
        if not yes:
            _N.signin_no()
            return self._over(_WHY[W_NO])
        rc = _N.signin_yes()
        if rc < 0:
            return self._over(_WHY[W_KEEP])
        left = _N.signin_text(TEXT_LEFT)
        more = []
        if rc:
            more.append("The access token you typed in before is still on this console. Delete it in your profile in "
                        "Home Assistant.")
        if left:
            more.append("An old sign-in of this console may be left at %s. Delete it there, in this account's "
                        "profile under Security." % left)
        self._over(("Connected", "%s now works with Home Assistant, as %s." % (self.title, self.user),
                    " ".join(more)), True)
