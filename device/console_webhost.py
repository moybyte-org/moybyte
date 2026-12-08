# Map (grep -n a name to jump there):
#   ConsoleUpdate      the /update backend on a board with glass
#   ConsoleSystem      the console's Settings and badges for the page it serves
#   make_webhost       the WebHost every console injects
#   console_official   /official on a console with glass
"""The web console's backends on a console with glass (device/moy_webhost.py
is the WebHost they plug into): the update hand-off to the glass, the
console's own Settings and badges for the page it serves, its `/official`,
and `make_webhost`, the one injection every console board takes. A Zero
builds its WebHost in `zero_host.serve` over its own backends and stages
none of this (tests/test_staging_closure.py)."""

import moy_sync
from moy_webhost import WebHost, update_status


class ConsoleUpdate:
    """The /update backend on a board WITH GLASS: a HAND-OFF, not a driver.

    This board already owns the update flow -- `runtime/system/update_ui.py` advances
    the flash one chunk per painted frame of its screen and takes two confirms
    on the glass. A browser-driven install would be a second driver running
    while the update screen is not up, which on the T-Deck puts SD reads at
    the frame tail against a flush in flight. So the browser's part is the
    TRIGGER: a request turns the web console off -- which unparks the glass --
    and opens the update screen there, through the console's one funnel
    (`ws.web.stop()`).

    THE POST ANSWERS FIRST; THE HAND-OFF HAPPENS ON THE NEXT POLL: stopping
    the web console closes the socket the request arrived on.

    NOTHING HERE IS UNATTENDED: a request opens a screen, and the confirms
    that download and flash are taps on the board's own glass.
    """

    def __init__(self, ws):
        self.ws = ws
        self.state = "idle"
        self.error = None
        self._want = False       # a queued hand-off, applied by the next step()

    def request(self, action, channel=None):
        """Queue the hand-off: (ok, message), the message saying what happened
        to the CALLER. check, download and install are the same request here;
        `channel` is ignored, since the screen this hands off to shows the
        console's own CHANNEL row."""
        if action not in ("check", "download", "install", "cancel"):
            return False, "action must be check, download, install or cancel"
        if action == "cancel":
            return False, "the console's own screen owns this update"
        if self._updater() is None:
            return False, "this console cannot update itself"
        if self.state == "glass" or self._want:
            return False, "the console already has this on its screen"
        self.error = None
        self.state = "glass"
        self._want = True
        return True, "the console took this onto its own screen"

    def step(self):
        """One slice, from `WebHost.poll()`. True if it did work."""
        if not self._want:
            return False
        self._want = False
        ws = self.ws
        try:
            # The update screen's lease first: the stop below releases "web",
            # and the radio would power down between the two.
            ws.spine.wifi_hold("update")
            web = getattr(ws, "web", None)
            if web is not None:
                # A BARE stop: this path can fail after it (the screen raises
                # and the board stays at its desktop), and the page is where
                # that error is readable -- a host in its goodbye window would
                # answer 503 to the request that was going to say so.
                web.stop(why=None)
            # ...and only now the screen: unparking routes home and would pop
            # an update screen pushed before it.
            ws.update_ui.open_update_online()
        except Exception as exc:         # noqa: BLE001 -- never break a frame
            self.state = "error"
            self.error = "%s" % exc
            print("UPDATE hand-off failed:", exc)
            try:
                ws.spine.wifi_release("update")
            except Exception:                # noqa: BLE001
                pass
        return True

    def status(self):
        """The status document, or None when this board cannot update itself
        (the same 503 a board with no updater gives)."""
        ota = self._updater()
        if ota is None:
            return None
        return update_status(ota, self.state, True, error=self.error)

    def _updater(self):
        """The board's OtaUpdater when this build can take an OTA, else None.
        Read off `ws` at every call: a board constructs the webhost before the
        updater is attached."""
        ota = getattr(self.ws, "updater", None)
        if ota is None:
            return None
        try:
            return ota if self.ws.update_available() else None
        except Exception:                # noqa: BLE001 -- a ws without the query
            return None


class ConsoleSystem:
    """The system root's board half: the pull a page seeds its console from,
    and the merge of what it sends back, over the live console. A changed
    Setting is re-applied through the verbs boot uses (`apply_system_keys`),
    so a theme picked in the page is the board's when its glass comes back,
    and a badge earned there (the achievements process's prefs row) is the
    board's too."""

    def __init__(self, ws):
        self.ws = ws
        self._rx = moy_sync.SystemReceiver()

    def pull(self):
        ws = self.ws
        return moy_sync.system_pull(ws.system, carts=_app_ids(ws))

    def apply(self, ops):
        """(applied, [(index, reason)]) of one batch's ops."""
        ws = self.ws
        applied, errors, changed = self._rx.apply(ops, ws.system, ws.carts_root, _app_ids(ws))
        if changed:
            ws.spine.apply_system_keys(changed)
        return applied, errors


def _app_ids(ws):
    """The app ids of the carts on the shelf: the prefs namespaces a page may
    change (moy_sync.key_class's `carts`)."""
    import app_perms
    return {app_perms.app_id(c) for c in ws.carts.all or ()}


def _system_dir(ws):
    import ssh_service
    return ssh_service.system_dir(ws)


def _ssh_start(ws):
    """A claim set the password behind the VM: the SSH server serves now,
    as `passwd` starts it."""
    import ssh_service
    ssh_service.start(ws)


def make_webhost(ws, carts_root, autoconnect=None, with_sd=None, port=None):
    """The WebHost every board injects -- built once, here, so no board is
    left without the web console by a per-board injection nobody wrote.

    Takes `ws` rather than `ws.wifi`: the wifi service is attached later, and
    the closures read it when the switch is turned. The sign-in's folder is
    the store's system folder, read off the live `ws` at START (where
    `passwd` keeps the password, ssh_service.system_dir), and ConsoleUpdate asks `ws`
    whether this build can take an OTA at every request. The switch joins
    the network the kernel's driver kept; `dial` is the console's own
    fallback when it kept none. `autoconnect` is accepted for the boards'
    call shape and not used: nothing here waits for a link."""
    return WebHost(carts_root, port=port, with_sd=with_sd,
                   dial=lambda: dial_saved(getattr(ws, "wifi", None)),
                   auth_source=lambda: _system_dir(ws),
                   on_sync=lambda folders: ws.carts.synced(folders),
                   on_run=lambda name: ws.home.launch_named(name),
                   on_stop=lambda: ws.spine.wifi_release("web"),
                   on_serving=lambda: ws.web.on_serving(),
                   on_failed=lambda: ws.web.on_failed(),
                   on_paired=lambda: ws.web.on_paired(),
                   on_password=lambda: _ssh_start(ws),
                   update=ConsoleUpdate(ws), system=ConsoleSystem(ws),
                   official=console_official(ws))


def console_official(ws):
    """`/official` on a console with glass: the page it serves lists the
    console's shelves and asks it to install or remove a cart, which it
    does in its own store through the install role Get Carts uses
    (shell_servers.ShellInstall), as a Zero does (zero_host.make_official).
    The glass parks while the web console serves, so the page's ask is the
    store's one writer. Its own release's index is `ws.cart_own`, its add-on
    step (`ws.addon`) holds a request back, and its password (ssh_service)
    gates an unreviewed Python cart. None where the image has no install."""
    try:
        import ssh_service
        import web_addon
        from shell_servers import ShellInstall
        addon = getattr(ws, "addon", None)
        return web_addon.OfficialCarts(
            ShellInstall(ws), lambda: getattr(ws, "cart_own", None),
            busy=None if addon is None else addon.busy,
            locked=lambda: ssh_service.is_set(ws),
            unlock=lambda pw: ssh_service.is_password(ws, pw))
    except Exception as exc:             # noqa: BLE001 -- the web console serves regardless
        print("official carts unavailable:", exc)
        return None


def dial_saved(wifi):
    """Ask the station for the network the store remembers first, without
    waiting for it (the switch's poll does): what a console dials when its
    driver kept no network yet."""
    if wifi is None:
        return False
    store = getattr(wifi, "_store", None)
    root = getattr(wifi, "_root", None)
    up = getattr(wifi, "_ensure_wlan", None)
    wlan = up() if up is not None else getattr(wifi, "wlan", None)
    if store is None or root is None or wlan is None:
        return False
    for n in store.load_wifi(root):
        wlan.connect(n["ssid"], n.get("password", ""))
        return True
    return False
