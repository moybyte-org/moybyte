"""The BROWSER CONSOLE switch (#197, #256) -- a service the console runs in
the background, as SSH is.

`Workstation.web`. The console serves its browser console from its own
WiFi while its glass stays live (owner, 2026-11-10, #256): Settings' switch
(its row, and Services' Browser console row) turns the server on and off,
kept across a reboot as the settings row `SWITCH`, off until turned on; the
server's passes are a task's of the kernel's, so no frame carries a request
(native/moy_net/moy_webhost.c, THE SERVER'S TASK). What a page and the
glass both hold open is the guard's (runtime/system/open_guard.py, THE TWO
WRITERS), which replaced parking the glass on the connection screen.

The connection screen (`web_console_ui.WebConsoleUI`, this object's `ui`)
is how a browser pairs: the QR code with the paired url, the address and
how to sign in. It is a screen like the update's, opened from Settings
(`show`) and left back to it (`leave`); leaving it leaves the server
serving. A person who turns the switch on is shown it once the server is
up; a start at boot shows nothing.

Thin verbs over the injected `ws.webhost`, so settings_layer never touches a
socket and every tier without the service is untouched. The service
contract is `.serving` / `.start()` / `.stop()` / `.url()`. The webhost is
read THROUGH `ws` on every call and never captured here: it is `None` at
construction and injected later by `build_console`, and the settings load
later still (the same ordering `make_webhost` respects by reading the
sign-in's folder at `start()` rather than at construction).
"""

from chrome import _ticks_us

SWITCH = "web"                  # system/settings: True while Settings has it on


def wanted(ws):
    """Whether the switch is on, read without building `ws.web` (the boot's
    question: a console whose switch is off builds nothing for it)."""
    system = getattr(ws, "system", None)
    return system is not None and system.get(SWITCH, False) is True


def _moy_net():
    try:
        import moy_net
        return moy_net
    except ImportError:
        return None


class WebConsole:
    """The switch, the paired url and the connection screen."""

    def __init__(self, ws, names):
        from web_console_ui import WebConsoleUI
        self.ws = ws
        self.ui = WebConsoleUI(ws.app_context("webconsole", WebConsoleUI.NEEDS),
                               self, names)
        self._paired = None             # (the QR's url, its ticks_us)
        self._hint = None
        self._show = False              # a person turned it on: the screen once it serves

    # The QR's token outlives a draw: one is minted when the link is first
    # asked for and kept until a browser spends it (on_paired) or it nears the
    # kernel's ten minutes (moy_webauth.h, MOY_WA_TOKEN_MS).
    _TOKEN_US = 540 * 1000 * 1000

    def url(self):
        """The PAIRED url -- what the QR encodes: the address and, after its
        `#`, a fresh single-use pairing token and the board's id (moy_net.h,
        moy_wc_url). The page pairs with the token and never sends it in a
        URL; the address alone is what the screen prints. Empty when nothing
        is serving -- there is no address to show then, and a placeholder
        would encode to a QR that sends a phone nowhere."""
        wh = self.ws.webhost
        if wh is None or not getattr(wh, "serving", False):
            self._paired = None
            return ""
        now = _ticks_us()
        got = self._paired
        if got is not None and 0 <= now - got[1] < self._TOKEN_US:
            return got[0]
        try:
            paired = getattr(wh, "paired_url", None)
            url = (paired() if paired is not None else wh.url()) or ""
        except Exception:  # noqa: BLE001 -- a url is not worth a crash
            return ""
        self._paired = (url, now) if url else None
        self._hint = None
        return url

    def sign_in_hint(self):
        """How a browser that cannot scan the code signs in, one sentence,
        read with the link it sits beside (the password file is a read)."""
        if self._hint is None:
            import ssh_service
            self._hint = ("Or type this console's password" if ssh_service.is_set(self.ws)
                          else "Scan to pair: set a password (passwd) to type one instead")
        return self._hint

    # -- the add-on (runtime/carts/web_addon.py) --------------------------------

    def open_addon(self):
        """The browser console add-on was opened from the shelf: the
        connection screen, the server turned on first where it is off."""
        addon = getattr(self.ws, "addon", None)
        if addon is not None:
            addon.point(again=True)     # Get Carts may have just installed it
        if self.serving() or self.joining():
            self.show()
        else:
            self.toggle()

    def page_note(self):
        """None while the page this console serves fits its firmware, else
        one line for the screen: why not, the room its add-on needs, or that
        an online console's page needs the internet the first time."""
        addon = getattr(self.ws, "addon", None)
        if addon is not None:
            addon.point()
        net = _moy_net()
        state = getattr(net, "page_state", None)
        if state is None or not state():   # an image that names no page
            return None
        why = net.page_why()
        if why is None:
            return None
        if net.page_online():
            return "The first time, that browser needs the internet too"
        room = addon.short_text() if addon is not None else None
        if room is not None:
            return room
        return why[:1].upper() + why[1:]

    def on_paired(self):
        """A browser paired with the QR's token: the screen draws a fresh one,
        and Settings' list of paired browsers reads the new one."""
        self._paired = None
        self._hint = None
        sl = getattr(self.ws, "settings_layer", None)
        if sl is not None:
            sl._read_paired()
        self.ws.mark_dirty()

    # -- the connection screen ----------------------------------------------------

    def show(self):
        """The connection screen, over Settings: its entry state reset here
        (nothing in the router calls a Layer's `on_enter`)."""
        self.ui.on_enter()
        self.ws.wm.goto("webconsole")
        self.ws.mark_dirty()

    def leave(self):
        """Back from the connection screen to where it was opened from
        (Settings, or the launcher for the dev word's); the server serves on."""
        ws = self.ws
        if ws.screen == "webconsole":
            kinds = ws.wm.stack.kinds()
            ws.wm.goto(kinds[-2] if len(kinds) > 1 else "launcher")
        ws.mark_dirty()

    # -- the switch -----------------------------------------------------------------

    def switched_on(self):
        return wanted(self.ws)

    def boot(self):
        """At the console's first frame: serve where the switch is on, with
        no screen (a soft reset under a serving host adopts it instead)."""
        if self.switched_on() and not self.serving() and not self.joining():
            self._start(show=False)

    def _keep(self, on):
        system = getattr(self.ws, "system", None)
        if system is not None and self.switched_on() != on:
            system.set(SWITCH, on)

    @staticmethod
    def _stop_saying_why(wh, why):
        """`wh.stop(why=...)`, falling back to a host that cannot take one.

        SAY WHY. The page cannot tell a console switched off from one
        unplugged unless the board says so before it goes (moy_webhost's
        closing window). A host with the older no-argument `stop()` (a
        test's fake) is stopped without the goodbye rather than not at all.
        """
        if why is None:
            wh.stop()               # no goodbye: the caller has another signal
            return
        try:
            wh.stop(why=why)
        except TypeError:
            wh.stop()

    def stop(self, why="off", keep=False):
        """The connection screen's Turn off, and the update hand-off's
        (`keep`: the switch stays as it is, so the console serves again
        after the update's reboot). Never a toggle: a host that stopped under
        the screen would be turned ON by one."""
        if not keep:
            self._keep(False)
        if self.serving() or self.joining():
            self._stop(why)
        self.leave()

    def why(self):
        """The line under the Settings row when the last start failed: the
        refusal and its cause whole ("Can't start: <cause>"), else ""."""
        wh = self.ws.webhost
        err = getattr(wh, "error", None) if wh is not None else None
        return "Can't start: %s" % (err,) if err else ""

    def serving(self):
        wh = self.ws.webhost
        return bool(wh is not None and getattr(wh, "serving", False))

    def joining(self):
        wh = self.ws.webhost
        return bool(wh is not None and getattr(wh, "joining", False))

    def on_serving(self):
        """The switch came up after a join: the screen, where a person
        turned it on."""
        self.ws.mark_dirty()
        if self._show:
            self._show = False
            self.show()

    def on_failed(self):
        """The join ran out or the bind was refused: the row says why and the
        radio goes."""
        self._show = False
        self.ws.spine.wifi_release("web")
        self.ws.mark_dirty()
        self.leave()

    def label(self):
        """What the Settings row shows: the ADDRESS while serving, else OFF.

        The address IS the feature -- a person types it into a browser -- so
        a row that said only "ON" would send them to find the IP elsewhere.
        A failure is `why`'s, the line under the row."""
        wh = self.ws.webhost
        if wh is None:
            return "OFF"
        if getattr(wh, "joining", False):
            return "JOINING..."
        if not getattr(wh, "serving", False):
            return "OFF"
        url = ""
        try:
            url = wh.url() or ""
        except Exception:  # noqa: BLE001 -- a url is not worth a crash
            url = ""
        # Strip the scheme: the row is ~22 chars at 1x and "http://" spends 7 of
        # them on something every browser assumes anyway.
        return url.replace("http://", "").rstrip("/") or "ON"

    def _stop(self, why):
        wh = self.ws.webhost
        wh.error = None
        self._show = False
        if getattr(wh, "joining", False):
            wh.stop()                    # a join nobody waits for any more
        else:
            self._stop_saying_why(wh, why)
            # The radio lease outlives `serving` by the goodbye window: the
            # page's last round trip rides the link, so a host that is
            # still CLOSING keeps it and lets go from its own stop (the
            # `on_stop` make_webhost wires). An immediate stop lets go now.
            if not getattr(wh, "closing", None):
                self.ws.spine.wifi_release("web")

    def _start(self, show):
        """Starting touches WiFi, which can fail slowly and in ways nobody can
        act on from a Settings screen (no AP, wrong password, DHCP), so the
        failure becomes the row's own line, never an exception out of a
        toggle."""
        wh = self.ws.webhost
        try:
            wh.error = None
            self._show = show
            self.ws.spine.wifi_hold("web")
            wh.start()
        except Exception as exc:  # noqa: BLE001
            wh.error = "%s" % exc
            self._show = False
            self.ws.spine.wifi_release("web")      # a start that failed holds nothing
        if show and getattr(wh, "serving", False):
            self._show = False
            self.show()

    def turn(self, on, show=True):
        """A switch set to `on` (Settings' row, Services' row): kept, and
        the server started -- the connection screen shown once it serves,
        with `show` -- or stopped."""
        self._keep(on)
        if on and not (self.serving() or self.joining()):
            if self.ws.webhost is not None:
                self._start(show=show)
        elif not on and (self.serving() or self.joining()):
            self._stop("off")
            self.leave()
        self.ws.mark_dirty()

    def toggle(self, why="off"):
        """The switch flipped by a person (the Settings rows, the dev
        channel's `web`): kept, and the server started -- the connection
        screen shown once it serves -- or stopped, the page told `why`
        through moy_webhost's closing window. The ONE funnel, so the switch
        and the socket cannot disagree about which of them is on."""
        wh = self.ws.webhost
        if wh is None:
            return
        on = not (self.serving() or self.joining())
        self._keep(on)
        if on:
            self._start(show=True)
        else:
            try:
                self._stop(why)
            except Exception as exc:  # noqa: BLE001
                wh.error = "%s" % exc
            self.leave()
        self.ws.mark_dirty()
