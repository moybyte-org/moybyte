# Map (grep -n a name to jump there):
#   ConsoleUpdate      the /update backend on a board with glass
#   ConsoleBackup      /backup on a console: it takes an archive back too
#   ConsoleSystem      the console's Settings and badges for the page it serves
#   make_webhost       the WebHost every console injects
#   console_official   /official on a console with glass
"""The web console's backends on a console with glass (device/moy_webhost.py
is the WebHost they plug into): the update hand-off to the glass, the
console's own Settings and badges for the page it serves, its `/official`,
its `/backup` and `make_webhost`, the one injection every console board takes. A Zero
builds its WebHost in `zero_host.serve` over its own backends and stages
none of this (tests/test_staging_closure.py)."""

import console_copy
import moy_net
import moy_sync
from page_backup import GONE_MS, PageBackup
from page_wifi import PageWifi
from ticks import _ticks_ms, _ticks_diff
from moy_webhost import WebHost, update_status


class ConsoleUpdate:
    """The /update backend on a board WITH GLASS: a HAND-OFF, not a driver.

    This board already owns the update flow -- `runtime/system/update_ui.py` advances
    the flash one chunk per painted frame of its screen and takes two confirms
    on the glass. A browser-driven install would be a second driver running
    while the update screen is not up, which on the T-Deck puts SD reads at
    the frame tail against a flush in flight. So the browser's part is the
    TRIGGER: a request stops the web console, its switch kept for after the
    update's reboot, and opens the update screen on the glass
    (`ws.web.stop(keep=True)`).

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
                web.stop(why=None, keep=True)
            # ...and only now the screen: the stop leaves the connection
            # screen, which would pop an update screen pushed before it.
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


class ConsoleBackup(PageBackup):
    """`/backup` on a console with a screen: the backup a page keeps, and one
    it sends back. The page sends the file and no more: it lands whole in
    Backups/ (backup_job.Incoming), and then the console opens its own Backups
    page on it, which reads it, says what would come back and asks. Nothing a
    browser sends answers that question.

    POST /backup `{"action": "restore", "name", "size"}` is answered before a
    byte is sent, 409 with `why`: "room" (with `size` and `free`), "open" (with
    `name`, what has to be closed first), "kids" (the kids desk has no Backups
    page), "safe" (a start without the settings), "console" or "page" (who else
    is at one), "size" or "write". Then POST /backup?job=N&at=B carries the
    bytes from B, a piece a request; the answer's `at` is where it stands and
    its `piece` how much comes next: a piece is written between two frames of
    the console, so a slow store (the internal flash) asks for less at a time
    and a quick one for more. The state is taking, then asking, and asked once the console shows its
    question."""

    PIECE = 32768
    FIRST, LEAST = 8192, 4096   # the pieces of an archive coming in
    SLOW_MS, QUICK_MS = 100, 40

    def __init__(self, ws, carts_root):
        PageBackup.__init__(self, carts_root, lambda fn: self._inst().op(fn), self.PIECE, True)
        self.ws = ws
        self._in = None             # the archive coming in
        self._next = self.FIRST     # ...and how much of it to send next
        self._name = None           # ...or its name in Backups/, for the console to ask about

    def _inst(self):
        from shell_servers import ShellInstall
        return ShellInstall(self.ws)

    def start(self):
        """What a power cut left of an archive that was coming in goes."""
        import backup_out
        try:
            self.op(lambda: backup_out.sweep(self.root))
        except Exception as exc:         # noqa: BLE001 -- the web console serves regardless
            print("BACKUP folder:", exc)

    def restores(self):
        return True

    def busy(self):
        return self.state in ("taking", "asking") or PageBackup.busy(self)

    def doc(self):
        d = PageBackup.doc(self)
        if self._in is not None:
            d.update(at=self._in.at, piece=self._next)
        return d

    def request(self, doc):
        if doc.get("action") != "restore":
            return PageBackup.request(self, doc)
        import backup_job
        import backup_out
        size = doc.get("size")
        if not isinstance(size, int) or not 0 < size < backup_out.TOO_BIG:
            return False, "size", {}
        why, more = self._refused(size)
        if why is not None:
            return False, why, more
        self._begin()
        try:
            self._in = self.op(lambda: backup_job.Incoming(self.root, str(doc.get("name") or ""), size))
        except (OSError, MemoryError) as exc:
            print("BACKUP not taken:", exc)
            self.fail("write")
            return False, "write", {}
        self.state, self._next = "taking", self.FIRST
        return True, None, {}

    def _refused(self, size):
        """Why no archive of `size` bytes is taken now, and what the page says
        with it."""
        import backup_out
        why = self._taken()
        if why is not None:
            return why, {}
        why, name = self._not_now()
        if why is not None:
            return why, {"name": name}
        free = self._inst().free()
        if free is not None and size + backup_out.RESERVE > free[0]:
            return "room", {"size": size, "free": max(0, free[0] - backup_out.RESERVE)}
        return None, {}

    def _not_now(self):
        """Why this console cannot ask about a restore now: "kids", "safe" or
        "open" and what is; (None, None) where it can."""
        import open_guard
        import pkg
        if not self.ws.who.restores:
            return "kids", None
        if pkg.safe_start():
            return "safe", None
        name = open_guard.in_use(self.ws)
        return ("open", name) if name is not None else (None, None)

    def _asking(self):
        import pkg
        return pkg.question_open()

    def put(self, job, at, b):
        if job != self.id or self._in is None:
            return job == self.id and self.state in ("asking", "asked")     # the last piece again
        import backup_job
        self.heard(job)
        one = self._in
        try:
            t0 = _ticks_ms()
            if not self.op(lambda: one.put(at, b)):
                return False
            took = _ticks_diff(_ticks_ms(), t0)
            if took > self.SLOW_MS:
                self._next = max(self.LEAST, self._next // 2)
            elif took < self.QUICK_MS:
                self._next = min(self.PIECE, self._next * 2)
            if one.at == one.size:
                self._name = self.op(one.land)
                self._in = None
                self.state = "asking"
        except (OSError, MemoryError) as exc:
            print("BACKUP not taken:", exc)
            self.fail("strange" if isinstance(exc, backup_job.Refused) else "write")
            return False
        return True

    def step(self):
        """The slice after the last piece's answer: the console's own page."""
        if self.state != "asking":
            return PageBackup.step(self)
        if self._asking() and not self.quiet(GONE_MS):
            return False                # another question is on the screen
        why, _name = ("open", None) if self._asking() else self._not_now()
        came, self._name = self._name, None
        self.drop()
        if why is not None:             # opened while it came: the archive waits in Backups
            self.state, self.error = "error", "later"
            return True
        self._show(came)
        self.state = "asked"
        return True

    def _show(self, name):
        ws = self.ws
        ladder = getattr(ws, "idle_ladder", None)
        if ladder is not None:
            ladder.wake()
        ws.open_settings()
        ws.settings_layer.open_page("backups")
        ws.settings_layer._page("backups").came(name)

    def drop(self):
        one, self._in = self._in, None
        PageBackup.drop(self)
        if one is not None:
            self.op(one.drop)


class ConsoleSystem:
    """The system root's board half: the pull a page seeds its console from,
    and the merge of what it sends back, over the live console. A changed
    Setting is re-applied through the verbs boot uses (`apply_system_keys`),
    so a theme picked in the page is the board's when its glass comes back.
    The apps' prefs, a badge earned there among them, cross as files of the
    apps root (moy_sync.APPS_ROOT)."""

    def __init__(self, ws):
        self.ws = ws
        self._rx = moy_sync.SystemReceiver()

    def pull(self):
        ws = self.ws
        return moy_sync.system_pull(ws.system)

    def apply(self, ops):
        """(applied, [(index, reason)]) of one batch's ops."""
        ws = self.ws
        applied, errors, changed = self._rx.apply(ops, ws.system, ws.carts_root)
        if changed:
            ws.spine.apply_system_keys(changed)
        return applied, errors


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
                   on_died=lambda folders, more: ws.carts.died(folders, more),
                   on_run=lambda name: ws.home.launch_named(name),
                   on_stop=lambda: ws.spine.wifi_release("web"),
                   on_serving=lambda: ws.web.on_serving(),
                   on_failed=lambda: ws.web.on_failed(),
                   on_paired=lambda: ws.web.on_paired(),
                   on_password=lambda: _ssh_start(ws),
                   update=ConsoleUpdate(ws), system=ConsoleSystem(ws),
                   official=console_official(ws), wifi=console_wifi(ws),
                   backup=ConsoleBackup(ws, carts_root), task=True)


class OwnCopy(console_copy.ConsoleCopy):
    """Works offline on a console with a screen (runtime/carts/console_copy.py):
    `/official`'s "offline" and, as `ws.console_offline`, the row of its own
    Settings. A console that already holds a copy its owner never chose (an
    older firmware's, which kept one in every store) says so ("asks"), and
    the page asks before it goes: nothing takes it but a `choose(False)`, and
    that refuses while the console knows no Wi-Fi network, whose page has
    nowhere else to come from. A "Not now" (`later`) holds for every browser
    until an image names another page: the store keeps the page it was said of
    (`system/console_later`)."""

    def __init__(self, ws):
        import web_addon
        a = ws.addon
        console_copy.ConsoleCopy.__init__(self, a, ws.carts_root,
                                          _system_dir(ws) + "/console_offline",
                                          web_addon.CHOSEN_RESERVE,
                                          a.inst.op)
        self.ws = ws
        self._later_file = _system_dir(ws) + "/console_later"
        self.said = None            # a refusal's reason, until the next press
        self._wake = None
        self._st = None
        self._at = 0
        self._unasked = a.reserve
        a.keep = a.absent = self.chosen()
        if a.keep:
            a.reserve = self.reserve
        a.asks = True

    def free(self):
        got = self.addon.inst.free()
        return got[0] if got else None

    def state(self):
        st = console_copy.ConsoleCopy.state(self)
        st["asks"] = bool(not st["on"] and not st["busy"] and self.addon.copies()
                          and _networks(self.ws) and self._later() != self._page())
        if st["on"] and not st["installed"] and not st["busy"] and not st["error"]:
            st["on"] = False        # chosen, its copy another image's: the press brings this one's
        return st

    @staticmethod
    def _page():
        import cart_index
        return cart_index.page_want() or "none"

    def _later(self):
        def read():
            with open(self._later_file) as f:
                return f.read().strip()
        try:
            return self.op(read)
        except OSError:
            return None

    def later(self):
        def keep():
            with open(self._later_file, "w") as f:
                f.write(self._page() + "\n")
        self.op(keep)
        self._st = None
        return True, "The console keeps its copy."

    def choose(self, on):
        if self.addon.busy():
            return False, "The console is working on its copy already."
        if not on and self.addon.copies() and not _networks(self.ws):
            return False, "This console knows no Wi-Fi network, so it keeps its own copy."
        self.addon.reserve = self.reserve if on else self._unasked
        got = console_copy.ConsoleCopy.choose(self, on)
        if not got[0]:
            self.addon.reserve = self.reserve if self.chosen() else self._unasked
        self._st = None
        if got[0] and self.addon.busy() and self._wake is None:
            import scheduler
            self._wake = scheduler.SCHED.plain_every(20, self._turn)
        return got

    def _turn(self):
        """The step's share of a frame, whatever else the console serves."""
        self.addon.tick()
        if not self.addon.busy():
            import scheduler
            wake, self._wake = self._wake, None
            scheduler.SCHED.plain_cancel(wake)
            self._st = None
            self.ws.mark_dirty()

    def why(self):
        """The line over the row (`word` read the store): a refusal's
        reason, which no row's word has the width for, or the room left."""
        return self.said or console_copy.why(self._st)

    def look(self):
        """The page is opened: what the row says is read anew."""
        self._st = None

    def word(self):
        """The row's word. The store is read for it as the page opens and
        after a press, and once a second while the copy is made."""
        now = _ticks_ms()
        if self._st is None or (self._st["busy"] or self.addon.busy()) \
                and _ticks_diff(now, self._at) >= 1000:
            self._st, self._at = self.state(), now
        return console_copy.word(self._st)

    def press(self):
        self.said = None
        ok, why = self.choose(not self.state()["on"])
        self.said = None if ok else why
        self.ws.mark_dirty()
        return ok


def own_copy(ws):
    """`ws.console_offline`: None on an image whose console is no online one,
    or that has no add-on step."""
    online = getattr(moy_net, "page_online", None)
    if online is None or not online() or getattr(ws, "addon", None) is None:
        return None
    return OwnCopy(ws)


def console_official(ws):
    """`/official` on a console with glass: the page it serves lists the
    console's shelves and asks it to install or remove a cart, which it
    does in its own store through the install role Get Carts uses
    (shell_servers.ShellInstall), as a Zero does (zero_host.make_official).
    A cart the glass's Editor holds open is not installed over or removed
    (open_guard.held_here, THE TWO WRITERS). Its own release's index is `ws.cart_own`, its add-on
    step (`ws.addon`) holds a request back, and its password (ssh_service)
    gates an unreviewed Python cart. None where the image has no install."""
    try:
        import open_guard
        import ssh_service
        import web_addon
        from shell_servers import ShellInstall
        addon = getattr(ws, "addon", None)
        return web_addon.OfficialCarts(
            ShellInstall(ws), lambda: getattr(ws, "cart_own", None),
            busy=None if addon is None else addon.busy,
            locked=lambda: ssh_service.is_set(ws),
            unlock=lambda pw: ssh_service.is_password(ws, pw),
            offline=getattr(ws, "console_offline", None),
            held=open_guard.held_here, glass=lambda: (ws.sys_canvas.w, ws.sys_canvas.h))
    except Exception as exc:             # noqa: BLE001 -- the web console serves regardless
        print("official carts unavailable:", exc)
        return None


class ConsoleWifi(PageWifi):
    """`/wifi` on a console with a screen: its page scans, saves, forgets and
    moves the console as a Zero's does (page_wifi.py), over the networks its
    own Wi-Fi panel keeps. The radio is up for as long as the page is served
    (the "web" hold). A match on the console holds the network it is on."""

    def __init__(self, ws, **kw):
        import ssh_service
        PageWifi.__init__(self, None, ssh_service.name(ws),
                          stranded=lambda: dial_saved(ws.wifi), **kw)
        self.ws = ws

    def saved(self):
        return _saved(self.ws.wifi)

    def kept(self):
        w = self.ws.wifi
        return w._store.load_wifi(w._root, True)

    def _write(self, nets):
        w = self.ws.wifi
        w._store.save_wifi(nets, w._root)

    def request(self, doc):
        lk = getattr(self.ws, "link", None)
        if doc.get("action") == "join" and lk is not None and getattr(lk, "active", False):
            return False, "a match is on: the console keeps its network"
        return PageWifi.request(self, doc)


def console_wifi(ws):
    """The webhost's `wifi`: None on a console with no station or store."""
    w = getattr(ws, "wifi", None)
    if getattr(w, "_store", None) is None or getattr(w, "_root", None) is None \
            or not hasattr(moy_net, "wifi_status"):
        return None
    try:
        return ConsoleWifi(ws)
    except Exception as exc:             # noqa: BLE001 -- the web console serves regardless
        print("the page's wifi unavailable:", exc)
        return None


def _saved(wifi):
    """The networks the store remembers, first the one to try first."""
    store = getattr(wifi, "_store", None)
    root = getattr(wifi, "_root", None)
    return store.load_wifi(root) if store is not None and root is not None else []


def _networks(ws):
    return bool(_saved(getattr(ws, "wifi", None)))


def dial_saved(wifi):
    """Ask the station for the network the store remembers first, without
    waiting for it (the switch's poll does): what a console dials when its
    driver kept no network yet."""
    if wifi is None:
        return False
    up = getattr(wifi, "_ensure_wlan", None)
    wlan = up() if up is not None else getattr(wifi, "wlan", None)
    if wlan is None:
        return False
    for n in _saved(wifi):
        wlan.connect(n["ssid"], n.get("password", ""))
        return True
    return False
