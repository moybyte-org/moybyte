# Map (grep -n a name to jump there):
#   SignIn                 a person signs an app in to their home: the page's steps
#   ask, state             what an app asks for (moybyte.sign_in, signed_in)
#   watch, started         whether what runs is what was signed in (moy_proof.h)
#   start                  the kernel's half kept going, from the console's first frame
#   rows, sign_out, forget Settings' list of the sign-ins (perms_ui.py)
"""Signing an app in to a person's Home Assistant, on their phone.

The console asks, never the app: the app in front hands over an address
(`moybyte.sign_in`), and from there on this page has the glass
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

WHOSE SIGN-IN IT IS (native/moy_net/moy_proof.h): only a Lua app has one, and
only while every script it runs is one the console holds for it. The shell has
an app with the permission watched before it loads (`watch`). An install from a
signed index vouches for its scripts (`vouch`), and any other app needs
Developer access and a page that says nobody has checked it, whose yes holds
the scripts that run right then and, where the app may work in the background,
those of its own service as its folder holds them (`_service_sums`), and the
page says so: changed ones need a new yes. A service has its app's sign-in,
listed or said yes to, while it may start by itself (`serves`). An app that finds its sign-in off for that
is said so at its start (`started`), once, in the console's words.

Until it is over the glass stays lit (`IdleLadder.stay`), as if touched; every
step but the last has its own time.

The kernel's work goes on without the page: an access token is made again
while an app wants it, a sign-in nobody said yes to is taken back
(`moy_token_tick`), from a timer of the shell's that is gone while there is
nothing to do. The radio is held and the saved network joined (`_hold`) while
the page is up, while an app waits for its access token (it opens its own
connection only with one), and for a moment after the page, after a sign-out
and at a start that finds a sign-in to give back; a home that does not answer
then is asked again whenever something else has the radio on.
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

try:
    from dev_http import dial as _dial
except ImportError:                     # the browser: no network of its own, and no sign-in (`_N`)
    _dial = None

PAGE_MS = 200
IDLE_MS = 1000
GIVE_BACK = 15                          # beats of it the radio is held for to give one back
FOR_THE_PAGE = 1 << 29
GRANTS = 2                              # moy_vault.h's MOY_VAULT_GRANTS
TAG = PERM = "signin"
AFTER_NO = 15000                        # ms after the page before its app may open it again

# native/moy_net/moy_token.h's and moy_signin.h's.
BUSY, HOME, SILENT, CERT, TLS, MOVED, OTHER, NEW = range(1, 9)
T_NONE, T_CODE, T_WHO, T_ASK, T_DONE, T_FAILED = range(6)
W_NETWORK, W_CODE, W_ANSWER, W_KEEP, W_NO, W_ADMIN = range(1, 7)
OFF, SHOWN, CLAIMED, BACK, ENDED = range(5)
G_SOON, G_LATER = 2, 3
P_NONE, P_OTHER, P_YES, P_CHECKED = range(4)        # moy_proof.h's
CODE_YES, CODE_CHECKED = 1, 2                       # moy_vault.h's MOY_VAULT_SAID_YES, _CHECKED
E_TIME, E_DENIED = 1, 2
TEXT_HOME, TEXT_URL, TEXT_USER, TEXT_LEFT = range(4)

# What the last page says: its title, what happened, what to do.
_ADDRESS = {
    SILENT: ("Can't reach Home Assistant", "Nothing answers at %s.",
             "Check the address, and that Home Assistant is running in the same network."),
    CERT: ("This connection isn't trusted",
           "This console can't confirm that this is your Home Assistant.",
           "Give Home Assistant a public certificate, or go back and type the http address. With http, others on your "
           "Wi-Fi could read what's sent."),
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
_UNKNOWN = ("This console can't check this app", "It wasn't installed here from Get Carts, or it was changed since.",
            "Open it in Get Carts and choose Get again: what it saved stays. If you made it yourself, turn on "
            "Developer access in Settings, Kids and access, Computers with SSH access.")
_NO_WIFI = "No Wi-Fi", "This console isn't in a network yet.", "Connect it in Settings, then try again."
_NO_START = "That didn't work", "This console can't answer your phone right now.", "Try again."

NOTHING = "", "", ""

_timer = [None]
_shown = [None, ()]                     # the console, the sign-ins at the last beat
_radio = [None, 0, 0]                   # (the console that holds it, the beats left, those gone)


_wants = {}                             # (app id, name) -> the processes that use it
_runs = {}                              # app id -> its processes started here
_said = set()                           # apps whose lost sign-in was said, until it holds again
_changed = set()                        # apps from an index that started with scripts it never listed
_left = {}                              # app id -> when its page went, no answer or a no


def available():
    return _N is not None


def _ticks():
    from ticks import _ticks_ms
    return _ticks_ms()


# -- whether what runs is what was signed in ------------------------------------------


def dev(on):
    """Developer access, as Settings has it."""
    if _N is not None:
        _N.proof_dev(1 if on else 0)


def _dev(ws):
    import ssh_computers
    on = ssh_computers.dev_on(ws)
    dev(on)
    return on


def watch(ws, pid, cart):
    """What process `pid` of `cart` loads next is remembered, where its app
    has the permission, and a service's where it may work in the background:
    else it has no sign-in."""
    if _N is not None and pid and PERM in (cart.get("permissions") or ()) and (
            cart.get("type") != "service" or serves(ws, cart)):
        _dev(ws)
        _N.proof_watch(pid)


def serves(ws, cart):
    """Whether `cart`'s app has a service that may work in the background: the
    one its manifest names, by Settings' Services or its `autostart`."""
    import scheduler
    return bool(cart) and scheduler.entry_of(cart) is not None and scheduler.wants_autostart(ws, cart)


def allowed(ws, app):
    """App `app`'s permissions were changed: its service that may no longer
    work in the background runs on with no sign-in."""
    import scheduler
    if _N is None:
        return
    for p in list(scheduler.SCHED.procs.values()):
        if p.kind == scheduler.SERVICE and scheduler.SCHED.app_id(p.pid) == app and not serves(ws, p.cart):
            _N.proof_watch(p.pid)           # (nothing it read is known any more)


def started(ws, pid, cart):
    """An app that has a sign-in its scripts may not use: the person is told."""
    if _N is None or not pid or PERM not in (cart.get("permissions") or ()):
        return
    import scheduler
    app = scheduler.SCHED.app_id(pid, cart)
    _runs.setdefault(app, set()).add(pid)
    kind = _N.proof_of(pid)
    if kind == P_CHECKED:
        _changed.discard(app)
        _said.discard(app)
        _settle(app)
        return
    if kind != P_YES and _N.code_kind(app) == CODE_CHECKED:
        _changed.add(app)
    if kind == P_YES and _dev(ws):
        _changed.discard(app)
        _said.discard(app)
        return
    if app in _said or not any(r[0] == app and r[3] for r in rows()):
        return
    _said.add(app)
    ws.notices.notice("%s isn't signed in" % (cart.get("title") or app),
                      "In Settings, Kids and access, Computers with SSH access, turn on Developer access" if kind == P_YES
                      else "Install it again from Get Carts" if _N.code_kind(app) == CODE_CHECKED else "Open the app and sign in again", "warn")


def _service_sums(pid, had):
    """The sums, but those among `had`, of the scripts the own service of the
    app that runs as `pid` loads beside its window's: its entry's, by its
    file and the signed chunk beside it."""
    import scheduler
    from binascii import hexlify
    from hashlib import sha256
    cart = _of(pid)[2]
    got = scheduler.entry_of(cart)
    out = ""
    for name in (got[0], got[0] + "c") if got is not None and got[1] == "lua" else ():
        h = sha256()
        try:
            with open("%s/%s" % (cart.get("path"), name), "rb") as f:
                while True:
                    b = f.read(1024)
                    if not b:
                        break
                    h.update(b)
        except OSError:
            continue
        one = _sums({name: str(hexlify(h.digest()), "utf-8")})
        if one not in [had[i:i + len(one)] for i in range(0, len(had), len(one))]:
            out += one
    return out


def _settle(app):
    """The update a start of `app` found on the shelf has landed: the versions
    before it are signed in no longer, once none of them runs."""
    import scheduler
    pids = _runs[app]
    for pid in list(pids):
        if scheduler.SCHED.app_id(pid) != app:
            pids.discard(pid)
        elif not _N.code_newest(app, _N.proof_sums(pid)):
            return
    _N.code_settle(app)


def lost(app):
    """Whether `app`, from a signed index, has to be fetched again to be
    signed in: this console holds no scripts for it (a new flash under an old
    card, another console's backup), or found others on the shelf."""
    return _N is not None and (app in _changed or _N.code_kind(app) != CODE_CHECKED)


def _sums(files):
    from binascii import b2a_base64, unhexlify
    return "".join(str(b2a_base64(unhexlify(sha[:24])), "utf-8").strip()
                   for name, sha in sorted(files.items()) if name.endswith((".lua", ".luac")))


def landed(app, files):
    """`files`, on the shelf by the install's record: where they are the
    newest version, those before are signed in no longer."""
    if _N is not None and _N.code_newest(app, _sums(files)):
        _N.code_settle(app)


def vouch(app, files):
    """The scripts among `files` ({name: sha256, hex}), of the version of
    `app` a signed index lists, are the ones that may use its sign-in, beside
    those of the versions before until a start finds them (`_settle`)."""
    if _N is None:
        return
    rc = _N.code_put(app, CODE_CHECKED, _sums(files))
    _changed.discard(app)
    if rc:
        print("Moybyte sign-in: %s's scripts not kept: errno %d" % (app, -rc))


def unvouched(app, ws=None):
    """Nothing `app` runs may use its sign-in; with the console `ws`, that is
    taken back at the home too."""
    if _N is None:
        return
    _N.code_drop(app)
    for r in rows() if ws is not None else ():
        if r[0] == app and r[3]:
            _N.signin_out(app, r[1])
            start(ws)


# -- an app's own calls ----------------------------------------------------------------


def _of(pid):
    """(the console, app id, cart) of process `pid`."""
    import scheduler
    s = scheduler.SCHED
    return s.ws, s.app_id(pid), s.cart_of(pid) if s.cart_of is not None else None


def _name(name):
    if not 0 < len(name) <= 32 or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789_-" for c in name):
        raise ValueError("a name of a-z, 0-9, '_' and '-'")
    return name


def ask(pid, name, address):
    """`moybyte.sign_in` as process `pid`: True where the page comes up, False
    where it can't, None on a console without it, ValueError for no name or no address."""
    from front import FRONT
    ws, app, cart = _of(pid)
    name, address = _name(str(name)), str(address)
    if _N is None:
        return None
    if cart is not None and cart.get("runtime") == "python":
        raise OSError(1, "only a Lua app is signed in: what a Python one runs can't be held to what was checked")
    if ws is None or app is None or cart is None:
        return False
    if FRONT.on_screen is None or FRONT.on_screen() != pid or "signin" in ws.wm.stack.kinds():
        return False                    # a service, an app behind another
    from ticks import _ticks_diff
    if app in _left and _ticks_diff(_ticks(), _left[app]) < AFTER_NO:
        return False
    if _N.signin_look(address):
        raise ValueError("an address such as http://192.168.1.5:8123")
    title = cart.get("title") or app
    FRONT.take(pid, "", lambda: ws.signin.open(app, title, name, address, pid=pid))
    return True


def state(pid, name):
    """`moybyte.signed_in` as process `pid`."""
    ws, app, _cart = _of(pid)
    name = _name(str(name))
    if _N is None:
        return None
    if ws is None or app is None:
        return 0
    kind = _N.proof_of(pid)
    if kind != P_CHECKED and not (kind == P_YES and _dev(ws)):
        return 0
    st = _N.signin_want(app, name, 1)
    if st:
        _wants.setdefault((app, name), set()).add(pid)
        _go(ws)
        if st in (G_SOON, G_LATER) and (_radio[0] is None or _radio[1] < GIVE_BACK):
            _hold(ws, GIVE_BACK)
    return (0, 1, 2, 2, 3)[st]


def _unwant():
    """No access token is kept fresh for a program that is gone."""
    import scheduler
    for key in list(_wants):
        pids = _wants[key]
        for pid in list(pids):
            if scheduler.SCHED.app_id(pid) != key[0]:
                pids.discard(pid)
        if not pids:
            del _wants[key]
            _N.signin_want(key[0], key[1], 0)


def start(ws):
    """The kernel's half kept going until it has nothing left to do, the radio
    held for the first GIVE_BACK beats of it: after the page, after a
    sign-out, and at the console's first frame where something is left of a
    sign-in the power cut short (`Workstation.boot_services`)."""
    _hold(ws, GIVE_BACK)
    _go(ws)


def _go(ws):
    _shown[0], _shown[1] = ws, rows()
    if _timer[0] is None:
        _timer[0] = _D.as_shell(lambda: _moybyte.WAKES.every(IDLE_MS, _tick))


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
        _D.as_shell(lambda: _moybyte.WAKES.cancel(t))


def _tick():
    _unwant()
    busy = _N.signin_tick()
    was, _shown[1] = _shown[1], rows()
    if was != _shown[1]:
        _shown[0].mark_dirty()              # Settings may show the list
    if _radio[0] is not None:
        _radio[1] -= 1
        _radio[2] += 1
        if not busy or _radio[1] <= 0:
            _let_go()
        elif _radio[2] % GIVE_BACK == 0:
            _dial()                         # a network that wasn't there the last time
    if not busy:
        stop()


def _hold(ws, beats):
    """The radio held for `beats`, the saved network joined."""
    if _radio[0] is None:
        ws.spine.wifi_hold(TAG)
        _radio[2] = 0
        _dial()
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
        self.pid, self.sums, self.serves = None, "", False
        self._beat = None
        self.ui = SignInUI(ws.app_context("signin", SignInUI.NEEDS), self, names)

    # -- opened and left ---------------------------------------------------------

    def open(self, app, title, name, address, pushed=False, pid=None):
        """The page for `app`'s sign-in `name` at `address`, asked for by its
        process `pid` (None: no process, `pushed` says whether nobody checked
        it): True, or False where this console has none, and ValueError for no
        address."""
        if _N is None:
            return False
        self.leave()
        if _N.signin_look(address):
            raise ValueError("an address such as http://192.168.1.5:8123")
        self.app, self.title, self.name, self.pushed, self.pid = app, title, name, pushed, pid
        self.typed = address
        _hold(self.ws, FOR_THE_PAGE)
        stop()                          # the page's own beat drives the kernel's half
        self._beat = _D.as_shell(lambda: _moybyte.WAKES.every(PAGE_MS, self._on_beat))
        self._start()
        self.ui.on_enter()
        self.ws.wm.goto("signin")
        self.ws.mark_dirty()
        return True

    def _start(self):
        self.step, self.why, self.note, self.user, self.good = "look", NOTHING, "", "", False
        self.address = self.typed
        self.sums, self.serves = "", False
        if self.pid is not None:
            self.serves = serves(self.ws, _of(self.pid)[2])
            self.pushed = _N.proof_of(self.pid) != P_CHECKED
            if self.pushed:
                self.sums = _N.proof_sums(self.pid)
                if self.sums and self.serves:
                    self.sums += _service_sums(self.pid, self.sums)
                if not self.sums or not _dev(self.ws):
                    self._over(_UNKNOWN)

    def again(self):
        """Try again, or a new code for another phone."""
        _N.signin_no()
        _N.signin_stop()
        _dial()
        if _N.signin_look(self.typed) == 0:
            self._start()
        self.ws.mark_dirty()

    def leave(self):
        """Back, from wherever it stands: what is under way ends, and what the
        home gave without a yes is taken back."""
        ws = self.ws
        if self.step:
            self.step = ""
            if not self.good:
                _left[self.app] = _ticks()
            _N.signin_no()
            _N.signin_stop()
            beat, self._beat = self._beat, None
            _D.as_shell(lambda: _moybyte.WAKES.cancel(beat))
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
                self._over((head, why.replace("%s", self.typed), more))
        elif self.step == "phone":
            st, why = _N.signin_state()
            if st == BACK:
                if any(r[:2] == (self.app, self.name) and r[3] for r in rows()) \
                        and _N.signin_out(self.app, self.name):
                    self._over(_WHY[W_KEEP])        # the one it has makes way
                    return True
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
        if self.sums and _N.code_put(self.app, CODE_YES, self.sums):
            _N.signin_no()
            return self._over(_WHY[W_KEEP])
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
