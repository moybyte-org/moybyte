"""Settings' pages written as `uitree` builds, which `SettingsLayer` hosts
in its sub page's frame (`SettingsPages`):

- Time zone: the zones west to east, each beside its standard offset; the
  one in force wears the current mark and the page opens on it; choosing
  one sets it and goes back.
- Screensaver: `saver_ui.py`.
- Paired browsers: each browser this console paired, by its name and the
  day it was last seen; choosing one forgets it (its key, its open
  sessions), and with two or more Remove all forgets every one. Under them
  the SSH host key's fingerprint, for checking a first SSH connection
  reached this console.
- Computers: the computers SSH lets in by their key, those that asked to be,
  whether the Console password signs in too, and Developer access (ssh_computers.py): Add and Remove
  are taps here, so only somebody at the console lets one in.
- Bluetooth: the input switch and the central's state; the paired devices,
  choosing one showing its group (its state, Connect while it has no link,
  and Forget this device, which forgets that one alone); the ones a scan
  found, choosing one pairing and connecting it; and Scan.
- Last crash: the kernel's record, the core dump's size with a button that
  clears it where one is in flash, and Back.
- USB drive: off, what it does and Turn on (and why it did not, where it
  did not); on, where the card is, how to give it back, and Turn off, with
  no Back: the page holds until the drive is off.

The console's services reach the handlers through `SettingsPages`, which
the hosting console makes; the Bluetooth and USB pages' state is
`SettingsLayer`'s, which their poll reads each frame (`bt_poll`,
`usb_poll`).
"""

import uitree as ui
import uitree_app
import saver_ui as _saver
import wallclock as _wc
import ssh_computers as _pcs
import ssh_service as _ssh

NONE_PAIRED = "None. Turn on Browser console and scan its code to pair one."
NO_HOST_KEY = "Made at SSH's first start, once a Console password is set"

s = ui.state(
    zones=ui.model(key="tz", tz="", place="", off=""),
    zone="",
    sel=ui.row_of("zones"),
    browsers=ui.model(key="kid", kid="", name="", seen=""),
    many=False,
    fp="",
    askers=ui.model(key="fp", fp="", name=""),
    computers=ui.model(key="fp", fp="", name="", seen=""),
    dev_on=False,
    pw_in=True,
    bt_on=False,
    bt_name="",
    bt_state="",
    bt_msg="",
    bt_scanning=False,
    paired=ui.model(key="id", id="", name="", value=""),
    bt_psel=ui.row_of("paired"),
    keyboards=ui.model(key="id", id="", name="", value=""),
    bt_sel=ui.row_of("keyboards"),
    bt_dev="",
    bt_dev_state="",
    bt_dev_on=False,
    crash=ui.model(key="id", id="", text=""),
    dump=False,
    usb_on=False,
    usb_say="",
    usb_dev=False,
    usb_why="",
)


def _day(t):
    """`t` (Unix seconds, as wallclock takes them) as the day it fell on."""
    y, m, d = _wc.localtime(t)[:3]
    return "%d-%02d-%02d" % (y, m, d)


# -- Time zone ------------------------------------------------------------------

def tz_opened():
    if not len(s.zones):
        # the picker's rows are `wallclock.ZONES`, a constant: made at the first
        # visit alone, each TZ string parsed for its offset (#352)
        s.zones = [{"tz": tz, "place": place, "off": _wc.utc_label(_wc.parse(tz)[1])}
                   for place, tz, _lat, _lon in _wc.ZONES]
    s.zone = _wc.zone()
    s.sel = s.zone if any(z[1] == s.zone for z in _wc.ZONES) else ""


def use(row):
    uitree_app.env().toggles.set_time_zone(row.tz)
    s.zone = row.tz
    ui.pop()


ui.hook("tz_opened", tz_opened)
ui.action("use", "Use", use, takes="row")


def tz_page():
    with ui.page(""):
        with ui.group("Time zone"):
            with ui.rows("zones", cur="sel", current="zone", check=True):
                ui.link("use", "{.off}", label="{.place}")


# -- Paired browsers ------------------------------------------------------------

def read_paired():
    """The paired browsers and the host key's fingerprint, as the page shows them."""
    ws = uitree_app.env()
    web = getattr(ws, "webhost", None)
    rows = []
    if web is not None:
        try:
            rows = [{"kid": kid, "name": name or "A browser", "seen": _day(seen)}
                    for kid, _created, seen, name in web.browsers()]
        except Exception as exc:  # noqa: BLE001 -- a list is not worth a crash
            print("SETTINGS paired browsers:", exc)
    s.browsers = rows
    s.many = len(rows) > 1
    s.fp = _ssh.fingerprint(ws) or ""


def _forget(kid):
    web = getattr(uitree_app.env(), "webhost", None)
    if web is not None:
        web.forget(kid)
    read_paired()


def forget(row):
    _forget(row.kid)


def forget_all():
    _forget("all")


ui.hook("paired_opened", read_paired)
ui.action("forget", "Remove", forget, takes="row")
ui.action("forget_all", "Remove all", forget_all, hint="Remove")


def paired_page():
    with ui.page(""):
        with ui.group("Connected browsers"):
            ui.label(NONE_PAIRED, shown="!browsers")
            with ui.rows("browsers"):
                ui.link("forget", "Seen {.seen}", label="{.name}")
            ui.button("forget_all", "danger", shown="many")
        with ui.group("SSH host key"):
            ui.label(NO_HOST_KEY, shown="!fp")
            ui.label("{fp}", wrap="char", shown="fp")


# -- Computers --------------------------------------------------------------------

NO_COMPUTER = "None. A computer on this console's cable can ask to be added."
ASKED = "Add only a computer you know. It can then sign in over SSH and use everything on this console."
PW_LINE = "Off: only the computers added here can sign in over SSH. On: the Console password can too."
DEV_LINE = ("A computer added here can also see the screen, tap it and open carts over the network. "
            "A mark shows while one is signed in.")


def read_computers():
    ws = uitree_app.env()
    used = _pcs.used(ws)
    s.askers = [{"fp": fp, "name": name} for fp, name in _pcs.waiting(ws)]
    s.computers = [{"fp": fp, "name": name, "seen": "Used " + used[fp] if fp in used else "Not used yet"}
                   for fp, name in _pcs.keys(ws)]
    s.dev_on = _pcs.dev_on(ws)
    s.pw_in = _pcs.password_in(ws)


def admit(row):
    _pcs.admit(uitree_app.env(), row.fp)
    read_computers()


def refuse_all():
    ws = uitree_app.env()
    for fp, _name in _pcs.waiting(ws):
        _pcs.refuse(ws, fp)
    read_computers()


def remove_computer(row):
    _pcs.forget(uitree_app.env(), row.fp)
    read_computers()


def dev_set():
    _pcs.set_dev(uitree_app.env(), s.dev_on)


def pw_in_set():
    _pcs.set_password_in(uitree_app.env(), s.pw_in)


ui.hook("computers_opened", read_computers)
ui.hook("dev_set", dev_set)
ui.hook("pw_in_set", pw_in_set)
ui.action("admit", "Add", admit, takes="row")
ui.action("refuse_all", "Add none", refuse_all)
ui.action("remove_computer", "Remove", remove_computer, takes="row")


def computers_page():
    with ui.page(""):
        with ui.group("Asking to be added", shown="askers"):
            ui.label(ASKED, wrap="word")
            with ui.rows("askers"):
                ui.link("admit", "Add", label="{.name}")
                ui.label("{.fp}", tone="dim", face="caption", wrap="char")
            ui.button("refuse_all")
        with ui.group("Computers with SSH access"):
            ui.label(NO_COMPUTER, wrap="word", shown="!computers")
            with ui.rows("computers"):
                ui.link("remove_computer", "Remove", label="{.name}")
                ui.label("{.seen}. {.fp}", tone="dim", face="caption", wrap="char")
            ui.toggle("Password sign-in", "pw_in", on="pw_in_set", hint="{pw_in?Turn off:Turn on}")
            ui.label(PW_LINE, wrap="word")
        with ui.group("Developer access"):
            ui.toggle("Developer access", "dev_on", on="dev_set", hint="{dev_on?Turn off:Turn on}")
            ui.label(DEV_LINE, wrap="word")


# -- Bluetooth -------------------------------------------------------------------

_NETS = 24                    # the devices the page lists


def _sl():
    return uitree_app.env().settings_layer


def _say(dev):
    """A device row's value: its link, else its signal."""
    _address, _name, rssi, paired, connected = dev
    return ("Online" if connected else "Saved" if paired
            else "%d dBm" % int(rssi) if int(rssi) > -127 else "")


def bt_poll(sl):
    """The Bluetooth service as the page shows it (`SettingsLayer._bt_refresh`),
    the devices written only where they moved: the paired ones (rows "bp<i>")
    and the rest a scan found (rows "bt<i>"), each <i> its index in
    `sl.bt_devices`; and the chosen paired device's (`sl.bt_chosen`), which
    is let go once it is listed no more."""
    enabled, state, name, _preferred, _error = sl._bt_refresh()
    s.bt_on = bool(enabled)
    s.bt_name = name or "No device"
    s.bt_state = state[:1].upper() + state[1:]
    s.bt_msg = sl.bt_msg
    s.bt_scanning = state == "scanning"
    devs = sl.bt_devices
    if devs != sl.bt_shown:
        sl.bt_shown = devs
        paired, found = [], []
        for k in range(min(len(devs), _NETS)):
            dev = devs[k]
            (paired if dev[3] else found).append(
                {"id": ("bp%d" if dev[3] else "bt%d") % k, "name": str(dev[1]), "value": _say(dev)})
        s.paired = paired
        s.keyboards = found
    dev = next((d for d in devs if d[0] == sl.bt_chosen and d[3]), None)
    if dev is None:
        sl.bt_chosen = None
        s.bt_dev = ""
    else:
        s.bt_dev, s.bt_dev_state, s.bt_dev_on = str(dev[1]), _say(dev), bool(dev[4])


def bt_picked(row):
    _sl().bt_sel = int(row.id[2:])


def bt_use(row):
    sl = _sl()
    sl.bt_sel = int(row.id[2:])
    sl._bt_action("connect", sl.bt_devices[sl.bt_sel][0])


def bt_device(row):
    """A paired device chosen: its group under the lists, focus on its
    Connect while it has no link, else on its Forget."""
    sl = _sl()
    sl.bt_sel = int(row.id[2:])
    sl.bt_chosen = sl.bt_devices[sl.bt_sel][0]
    bt_poll(sl)
    ui.focus("bt_forget" if s.bt_dev_on else "bt_connect")


def bt_connect():
    sl = _sl()
    sl._bt_action("connect", sl.bt_chosen)


def bt_forget():
    sl = _sl()
    sl._bt_action("forget", sl.bt_chosen)
    sl.bt_chosen = None
    s.bt_dev = ""


def bt_toggle():
    _sl()._bt_action("toggle")


def bt_scan():
    _sl()._bt_action("scan")


ui.hook("bt_poll", bt_poll, takes="arg")
ui.hook("bt_picked", bt_picked, takes="row")
ui.action("bt_use", "Use", bt_use, takes="row")
ui.action("bt_device", "Choose", bt_device, takes="row")
ui.action("bt_connect", "Connect", bt_connect)
ui.action("bt_forget", "Forget this device", bt_forget, hint="Forget")
ui.action("bt_toggle", "Bluetooth input", bt_toggle)
ui.action("bt_scan", "Scan", bt_scan)


def bt_page():
    with ui.page(""):
        with ui.group("Bluetooth"):
            ui.toggle("Bluetooth input", "bt_on", on="bt_toggle")
            ui.info("{bt_name}", "{bt_state}")
            ui.label("{bt_msg}", wrap="word", lines=3, shown="bt_msg")
        with ui.group("Paired"):
            ui.label("None yet.", shown="!paired")
            with ui.rows("paired", cur="bt_psel", changed="bt_picked"):
                ui.link("bt_device", "{.value}", label="{.name}", icon="key")
        with ui.group("Chosen", shown="bt_dev"):
            ui.info("{bt_dev}", "{bt_dev_state}")
            ui.button("bt_connect", shown="!bt_dev_on")
            ui.button("bt_forget", "danger")
        with ui.group("Found"):
            ui.label("{bt_scanning?Scanning...:Scan to find a device.}", shown="!keyboards")
            with ui.rows("keyboards", cur="bt_sel", changed="bt_picked"):
                ui.link("bt_use", "{.value}", label="{.name}", icon="key")
        with ui.group("Options"):
            ui.link("bt_scan")


# -- Last crash -----------------------------------------------------------------

def crash_opened():
    lines, dump = _sl().crash_record()
    s.crash = [{"id": str(k), "text": line} for k, line in enumerate(lines)]
    s.dump = dump


def clear_dump():
    _sl().clear_dump()
    crash_opened()


def crash_back():
    ui.pop()


ui.hook("crash_opened", crash_opened)
ui.action("clear_dump", "Clear core dump", clear_dump)
ui.action("crash_back", "Back", crash_back)


def crash_page():
    with ui.page(""):
        with ui.group("Last crash"):
            with ui.rows("crash"):
                ui.label("{.text}", wrap="word")
            ui.button("clear_dump", shown="dump")
            ui.button("crash_back")


# -- USB drive ------------------------------------------------------------------

# Its words, by the drive's state (usb_drive.STOPPED .. EJECTED), and what it
# adds while on.
USB_SAYS = ("Show your memory card on a computer over the USB cable. "
            "Games and apps stay closed while it is on.",
            "Waiting for a computer. Plug the USB cable in.",
            "On the computer now, as a drive.",
            "The computer let the card go.")
USB_EJECT = "Eject it on the computer and it comes back here."
USB_SERIAL_OFF = "The serial port is off while it is on."
USB_SERIAL_BACK = "The serial port comes back when it is off."


def usb_poll(sl):
    d = sl._usb.drive()
    st = d.state()
    sl._usb_seen = st
    s.usb_on = bool(d.on)
    s.usb_say = USB_SAYS[st]
    s.usb_dev = bool(d.dev_channel)
    s.usb_why = d.why or ""


def turn_on():
    _sl()._usb.turn_on()


def turn_off():
    _sl()._usb.turn_off()


def usb_back():
    ui.pop()


ui.hook("usb_poll", usb_poll, takes="arg")
ui.action("turn_on", "Turn on", turn_on)
ui.action("turn_off", "Turn off", turn_off)
# the page holds while the drive is on (SettingsLayer.handle_input), so its back is off then
ui.action("usb_back", "Back", usb_back, keys=("role:back",), when="!usb_on", off="hide")


def usb_page():
    with ui.page(""):
        with ui.group("USB drive"):
            ui.label("{usb_say}", wrap="word")
            ui.label(USB_EJECT, wrap="word", shown="usb_on")
            ui.label(USB_SERIAL_BACK, wrap="word", shown="usb_on && usb_dev")
            ui.label(USB_SERIAL_OFF, wrap="word", shown="!usb_on && usb_dev")
            ui.label("{usb_why}", wrap="word", shown="!usb_on && usb_why")
            ui.button("turn_off", "danger", shown="usb_on")
            ui.button("turn_on", shown="!usb_on")


class SettingsPages:
    """The pages as Settings hosts them, each on its sub page's host: opened
    on each visit (its hook), drawn into the sub page's frame, closed by its
    own `ui.pop()` through `close(name)`."""

    # name -> (its build, its opening hook, its frame's poll)
    PAGES = {"tz": (tz_page, "tz_opened", None), "saver": (_saver.saver_page, "saver_opened", None),
             "paired": (paired_page, "paired_opened", None),
             "computers": (computers_page, "computers_opened", None),
             "bt": (bt_page, None, bt_poll), "crash": (crash_page, "crash_opened", None),
             "usb": (usb_page, None, usb_poll)}

    def __init__(self, sl, host, damage, close):
        self.sl, self._host, self._damage, self._close = sl, host, damage, close
        self.pages = {}         # name -> its engine, made at its first open: a page never opened holds none

    def _page(self, name):
        page = self.pages.get(name)
        if page is None:
            close = self._close
            page = self.pages[name] = uitree_app.hosted_page(
                self.PAGES[name][0], self._host, self._damage, close=lambda: close(name), gen=True,
                env=self.sl.ws)
        return page

    def open(self, name):
        hook = self.PAGES[name][1]
        self._page(name).open(hook=hook or "opened")

    def close(self, name):
        page = self.pages.get(name)
        if page is not None:
            page.forget()

    def draw(self, name, cv, th, rect, desk, dt):
        page, poll = self._page(name), self.PAGES[name][2]
        if poll is not None:
            page.run(poll, self.sl, action=poll.__name__)
            ui.commit(page)
        page.paint(dt, cv, th, rect, desk)
