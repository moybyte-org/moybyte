# Map (grep -n a name to jump there):
#   SettingsLayer                    the Settings app: its pages, rows and panels
#   SettingsLayer.settings_adjust    step a row
#   SettingsLayer.open_page          a page of its own over the rows (_PAGES)
#   SettingsLayer.draw               the Settings app
"""The Settings app (#28/#39/#53): the console's AGGREGATOR, a page of rows
in captioned groups (docs/history/look_2026-10.md step 19), every page of it a
`uitree` page (runtime/system/settings_rows.py, settings_ui.py and the
modules below): the engine owns focus, navigation, activation and the page's
scroll; this layer owns what each row shows and does.

The groups: General (Wi-Fi, Bluetooth where a board has it,
Appearance, Text size, Layout, Volume, Brightness and Name), Play and Developer (the SETTINGS_TOGGLES registry's ON/OFF
rows), Power (the idle ladder's rungs), Updates (the web console, the OTA
channel and the update flows), Access (the console password and the
services) and About (the version and its channel, the
board, storage, battery, App permissions, Achievements, Licences and the System log); on the kids
desk, its harmless rows and Grown-up desk alone (`settings_rows.rows_page`). Brightness is the
panel light's (the idle ladder's top, `IdleLadder.brightness`); Name stores
a value nothing applies yet. The Wi-Fi panel, the Bluetooth picker, the
time zones, the paired browsers, the Computers SSH lets in, the last crash record, the USB drive, the Console password
(runtime/system/password_ui.py), Services (runtime/system/services_ui.py), App permissions
(runtime/system/perms_ui.py), Achievements (runtime/system/achievements_ui.py),
Licences (runtime/system/about_ui.py), the System log
(runtime/system/log_ui.py, `open_log`) and Set up, a new console's
first-run sequence (runtime/system/setup_ui.py, `open_setup`), are pages of
their own in place of the rows, one stack over the `_PAGES` table:
`open_page` pushes one, Settings' way back pops it; the Wi-Fi
panel (runtime/system/wifi_ui.py) is also what the bar's wifi popover holds
(runtime/system/popover.py).

Boundary: SettingsLayer owns NO config. Every value it steps or shows is
CART/SYSTEM state on Workstation -- ws.system (the system/settings rows),
ws.look.font_scale, ws.diag_live, the updater queries -- and every mutation
goes through the ws setters (ws.look.cycle_font_scale / _cycle_channel /
ws.system.set / the SETTINGS_TOGGLES verbs). The SETTINGS_TOGGLES registry
DECLARES the ON/OFF settings -- name, label, default, verb, capability
gate, serial word -- in settings_model.py, with the level rows and About's
words: what the desk reads without building this screen, which is built
when Settings first opens (`ws.settings_layer`). Wallpaper + panel-theme picking is the Appearance app's; Settings
deep-links to it. The actions Settings hosts delegate OUT to other layers
(ws.spine.open_app / ws.update_ui.open_update);
ws.open_settings / _exit_settings (the lifecycle) stay on ws. The frame the
verbs draw in is begun by the host side the console hands it
(the AppHost a shipped app is handed as `ctx.ui`), fed the keys and the
pointer this layer is routed.
"""

from widgets import rect_in as _rect_in
import layout_base as _lb
from crash_guard import clear_core_dump, core_dump, crash_available, crash_lines, last_crash
import ssh_computers as _pcs
import ssh_service as _ssh
from layers import Layer
from settings_model import SETTINGS_TOGGLES, level as _level, set_level as _set_level, version_words, board_name

# What a row's label says on the page (sentence case; the registry and the
# row tuples keep their keys and words).
_SAY = {"WIFI": "Wi-Fi", "FONT SIZE": "Text size", "UPDATE FW": "Update from SD card",
        "DIAG SD LOG": "Save the log to the SD card", "UPGRADE C6 RADIO": "Update the Wi-Fi chip",
        "SHOW FPS": "Show frames per second", "STEADY": "Steady speed",
        "BOOT ANIMATION": "Start animation", "SAVER AFTER": "Screensaver after",
        "PERF DIAG": "Log performance", "USB DRIVE": "USB drive", "USB GAMEPAD": "USB gamepad",
        "USE SD CARD": "Use SD card"}


_SAID = {}                    # label -> its words, made once


def say(label):
    """Row label `label` as the page shows it."""
    s = _SAID.get(label)
    if s is None:
        s = _SAY.get(label)
        if s is None:
            s = label[:1] + label[1:].lower()
        _SAID[label] = s
    return s


# The text sizes the Text size row names, by font scale (layout_base.FONT_SCALES).
_SIZES = {1: "Normal", 2: "Large", 3: "Larger"}
_STABLE_BETA = ("Stable", "Beta")
# The Home style row's words: THEME (the layout's `home`), then each of the
# home's arrangements (appearance HOME_STYLES).
_HOME_WORDS = ("Theme", "Carousel", "Grid", "Icons")

_PAGE_TITLES = {"achievements": "Achievements", "licences": "Licences", "log": "System log",
                "permissions": "App permissions", "password": "Console password",
                "backups": "Backups", "services": "Running in the background",
                "computers": "Computers with SSH access", "setup": "Set up",
                "wifi": "Wi-Fi", "bt": "Bluetooth", "tz": "Time zone",
                "saver": "Screensaver", "paired": "Connected browsers",
                "crash": "Last crash", "usb": "USB drive",
                "appearance": "Theme and wallpaper"}

# The hints while the Name is typed (the field's own: Done and Cancel).
_HINT_TYPE = ("confirm", "Done", "cancel", "Cancel")

WIFI_LOOKING = "Looking for networks..."  # the panel's line while a scan runs
WIFI_NO_MEMORY = "Not enough memory to start Wi-Fi. Restart Moybyte and try again."
WIFI_NO_START = "Wi-Fi couldn't start (%s). Restart Moybyte and try again."
WIFI_POLL_MS = 100            # a running scan or join, asked this often


def _wifi_down(exc):
    """The panel's words for a radio that did not start (the service's
    `start_error`): 257 is ESP_ERR_NO_MEM."""
    code = exc.args[0] if exc.args else type(exc).__name__
    return WIFI_NO_MEMORY if code == 257 else WIFI_NO_START % (code,)


def _capital(s):
    """`s` with each word's first letter upper case (MicroPython's str has
    no `title`)."""
    out = ""
    up = True
    for ch in s:
        out += ch.upper() if up else ch
        up = ch == " "
    return out


class SettingsLayer(Layer):
    """The Settings content Layer (system domain): the rows page, or the
    page of a panel it opened, drawn with the public UI API's verbs. Reads
    ws config/system state and dispatches every mutation to ws setters.

    The bar's lent zone is the back chevron and the title where the bar
    places no X (runtime/shell/bar_layer.py draws it from `back_title`): a tap on
    the chevron is `back`, as Esc and B are, one on the title knocks on the
    secret door (#21). In a desk window the window's title strip is its bar
    and the page fills the window under it."""

    B_BACK = True
    # Its keys move its page alone; whether a page still moves is its
    # frames' word, never its handle_input's.
    KEYS_IDLE = True
    # Its radios and the card lent over USB, through its context's roles: the
    # Wi-Fi station and lease, the Bluetooth keyboard, the USB drive.
    NEEDS = ("wifi", "bt", "usb")

    id = "settings"
    domain = "system"
    TITLE = "Settings"              # its window's and its chip's (the app table)
    BAR = "settings"                # its bar strip, whose zone it lends
    ON_WALLPAPER = True
    TITLE_BAR = True
    zone_gen = 0
    back_title = "Settings"
    # Its pages are the public UI API's, whose frames say what they change:
    # in a window it draws straight into the glass (`WindowedWM._speaks`).
    SPEAKS = True

    _SETTINGS_ROWS = (
        # WIFI (#38, spec shell_ux_v1.md §10: wifi setup lives in Settings): a
        # row that opens the wifi PANEL -- scan/pick/password/connect over the
        # Wi-Fi station its wifi role hands it. Settings is a system APP (not a cart), so
        # this works while a game keeps running in the one cart slot.
        ("wifi", "WIFI", "wifi-net"),
        # APPEARANCE: wallpaper + panel theme are the Appearance app's (the
        # ONE appearance surface); this row deep-links to it.
        ("appearance", "APPEARANCE", "action"),
        ("font_scale", "FONT SIZE", "font"),
        # HOME STYLE: the home's arrangement, THEME the theme layout's own
        # (docs/theme_and_shell_2026-11.md §8.10).
        ("home_style", "HOME STYLE", "home"),
        # VOLUME applies the console's level, BRIGHTNESS the panel light's
        # top; NAME is stored in system/settings and applied by nothing yet.
        ("volume", "VOLUME", "level"),
        ("brightness", "BRIGHTNESS", "level"),
        # TIME ZONE: the bar's clock's zone, picked from wallclock.ZONES on
        # its own page (a list: the zones are too many to step through).
        ("tz", "TIME ZONE", "tz"),
        ("name", "NAME", "name"),
        # The ON/OFF gate rows are NOT here: they are declared once in
        # SETTINGS_TOGGLES above and spliced in by _toggle_rows below, in
        # registry order, directly after this row.
    )

    def __init__(self, ws, host):
        self.ws = ws
        ctx = ws.app_context("settings", self.NEEDS)
        self.ctx = ctx
        self._wifi = ctx.wifi
        self._bt = ctx.bt
        self._usb = ctx.usb
        self._host = host()           # the rows page's UI context (an AppHost)
        self._sub = host()            # a panel's, fresh each time one opens
        self._host.column = True      # one eye's width across, the rows and the pages over them
        self._view = None             # the page drawn last
        self._want = None             # the row key focus moves to next frame
        self._focused = None          # the focused row's key after the last frame
        self._sub_focused = None      # ... and the open panel page's focused id
        self._about = ()              # About's facts, read at each visit
        # The WIFI panel (#38, spec §10): scan list -> pick -> (password) ->
        # connect/forget over the station its wifi role hands it.
        self.wifi_return = None       # the app the panel goes back to (`_wifi_back`)
        self.wifi_nets = []           # [(ssid, signal, locked), ...] last scan
        self.wifi_sel = 0
        self.wifi_pick = None         # ssid being typed for (password mode)
        self.wifi_pw = ""             # the password being typed
        self.wifi_msg = ""
        self.wifi_known = []
        # The radio's slow halves, polled, never waited on (a scan or a join
        # through the P4's C6 takes seconds): the scan running, the join
        # running as (ssid, password, locked), and the wake that polls them
        # while either runs. A join that read as failed is still the
        # station's to finish (the kernel's driver retries it while the
        # radio is held), so its network stays watched as `wifi_late` and
        # its link coming up reads as joined.
        self.wifi_scanning = False
        self.wifi_joining = None
        self.wifi_late = None
        self._wifi_wake = None
        self._wifi_owed = False       # the lease is the opening frame's tail's (wifi_enter)
        # Bluetooth panel, capability-gated through _bt_service(): a board
        # with no BLE service never shows the row.
        self.bt_devices = []          # service rows; opaque address stays opaque
        self.bt_sel = 0               # the row a pick names
        self.bt_chosen = None         # the paired device whose Connect and Forget show
        self.bt_msg = ""
        self._bt_state = None
        self.bt_shown = None          # the devices the page last listed
        # Memo for _settings_rows (see there): the built tuple plus the
        # capability flags it was built from, held as separate attributes so
        # the comparison allocates NOTHING.
        self._rows_cache = None
        self._rows_bt = False
        self._rows_upd = False
        self._rows_onl = False
        self._rows_web = False
        self._rows_off = False
        self._rows_pw = True
        self._rows_c6 = False
        self._rows_usb = False
        self._rows_wifi = True
        self._rows_light = True
        self._rows_desk = False
        self._rows_idle = None
        self._rows_lgen = -1
        self._rows_sizes = None
        self._rows_tog = None
        # _toggle_rows' own memo: the registry block, plus the gate answers
        # it was built from in a PREALLOCATED list compared element-wise.
        self._toggle_cache = None
        self._toggle_gates = [False] * len(SETTINGS_TOGGLES)
        # The pages open over the rows, the shown one last (`_PAGES`).
        self._stack = []
        # Paired browsers' row: the web console's keys (WebHost.browsers),
        # counted at each opening of Settings and each close of their page
        self._usb_seen = -1
        self._paired_words = "None"
        # Access's rows: the password set or not, the services on, read at
        # each opening of Settings and each close of their pages; `pw_gen`
        # moves at every save and removal of the password
        self._pw_word = self._svc_word = self._pc_word = ""
        self.pw_gen = 0
        # About's pages (docs/history/look_2026-10.md step 32): Achievements, and
        # Licences with a licence's text a page under it
        self._rect = (0, 0, 0, 0)     # the layout's content rect, as the page takes it
        self._dt = 0.0                # the frame's dt, for a hosted page's clock
        # Its pages, each made (its module imported) at its first use (`_made`)
        self._made = {}
        # (the Permissions page's roles, `perms_ui.PermsPage.NEEDS`, and the
        # damage every page draws under)
        self._pctx = ws.app_context("permissions", ("carts", "install", "nav", "damage"))
        self._damage = self._pctx.damage
        self.setup = None             # Set up's page, made at its first open (`open_setup`)
        self.setup_alone = False      # the setup was opened over no rows (`open_setup`)
        self._setup_back = False      # the page the setup opened did its job: back to it
        self.appearance_return = False   # opened from outside Settings: Back leaves Settings
        self._app_right_x = 0            # left edge of the right pane when Theme and wallpaper shows beside the sidebar
        self._rows = None             # the rows' page, made at its first use (`rows`)
        self.back_title = "Settings"

    # -- its pages, each made at its first use -------------------------------

    def _page(self, key):
        p = self._made.get(key)
        if p is None:
            p = self._made[key] = self._make(key)
        return p

    def _make(self, key):
        ws, sub, dmg = self.ws, self._sub, self._damage
        if key == "achievements":
            from achievements_ui import AchievementsPage as P
            return P(ws.app_context("achievements", P.NEEDS), sub)
        if key == "licences":
            from about_ui import LicencesPage as P
            return P(ws.app_context("licences", P.NEEDS), sub)
        if key == "syslog":
            from log_ui import LogPage
            return LogPage(sub, dmg, ws)
        if key == "permits":
            from perms_ui import PermsPage
            return PermsPage(self._pctx, sub, dmg, ws)
        if key == "backups" and ws.backup_link is not None:
            return ws.backup_link.hosted(sub, dmg)
        if key == "backups":
            from backups_ui import BackupsPage as P
            from open_guard import in_use, was_opened
            return P(ws.app_context("backups", P.NEEDS), sub, lambda: in_use(ws), was_opened)
        if key == "password":
            from password_ui import PasswordPage
            return PasswordPage(ws, sub, dmg, done=self._pw_done)
        if key == "services":
            from services_ui import ServicesPage
            return ServicesPage(self, sub, dmg)
        if key == "appearance":
            from appearance_app import AppearancePage as P
            return P(ws.app_context("appearance", P.NEEDS), sub, dmg)
        if key == "pages":
            from settings_ui import SettingsPages
            return SettingsPages(self, sub, dmg, self._drop)
        import wifi_ui
        return wifi_ui.WifiPage(self, sub, dmg)

    @property
    def achievements(self):
        return self._page("achievements")

    @property
    def licences(self):
        return self._page("licences")

    @property
    def syslog(self):
        return self._page("syslog")

    @property
    def permits(self):
        return self._page("permits")

    @property
    def password(self):
        return self._page("password")

    @property
    def services(self):
        return self._page("services")

    @property
    def appearance(self):
        return self._page("appearance")

    @property
    def pages(self):
        return self._page("pages")

    @property
    def wifi(self):
        return self._page("wifi")

    @property
    def rows(self):
        """The rows' page (settings_rows.RowsPage), made at its first use: the
        module is the boot's largest import that the desk does not draw."""
        if self._rows is None:
            import settings_rows       # it reads this module's tables: imported once they are made
            self._rows = settings_rows.RowsPage(self, self._host)
        return self._rows

    def reset(self):
        """A fresh visit (ws.open_settings): focus on the first row, the page
        at its top, every panel closed, About read again."""
        self.commit_name()
        self._host.reset()
        self._sub.reset()
        self._view = None
        self._want = None
        self._focused = None
        self._drop("wifi")
        self._drop("bt")
        self.appearance_return = False
        self._app_right_x = 0
        # a computer that has the card keeps the page up (usb_drive.py)
        self._stack = ["usb"] if self._usb_on() else []
        self._name_bar("Settings")
        self._about = self._read_about()
        self._read_paired()
        self._read_access()
        self.rows.open()

    # -- About's pages: Achievements, Licences, the System log --------------------

    # -- the page stack: a page of its own over the rows (`_PAGES`) ----------------

    @property
    def page(self):
        """The page shown over the rows, None on the rows."""
        st = self._stack
        return st[-1] if st else None

    @property
    def engine(self):
        """The uitree Engine of the page shown (rows, or the open subpage),
        or None before it is built."""
        view = self.page
        if view is None:
            return self._rows.engine if self._rows is not None else None
        holder = _ENGINES.get(view)
        if holder is None:
            pages = self._made.get("pages")
            return pages.pages.get(view) if pages is not None else None
        held = self.setup if holder == "setup" else self._made.get(holder)
        return getattr(held, "engine", None)

    def showing(self, page):
        """Whether `page` is open, shown or under another."""
        return page in self._stack

    def open_page(self, page, pid=None):
        """Open `page` (a `_PAGES` name) over what shows, Settings' way back
        closing it; one of its kind already open goes (About's pages are
        one kind); the log on one process where `pid` names it."""
        self.commit_name()
        kind = _PAGES[page][0]
        st = self._stack
        for p in st[:]:
            if _PAGES[p][0] == kind:
                st.remove(p)
        st.append(page)
        enter = _PAGES[page][1]
        if enter is not None:
            enter(self, pid)
        self._name_bar(self.page_title() or "Settings")
        self.ws.mark_dirty()

    def close_page(self):
        """Back from the page shown to what is under it."""
        if self._stack:
            self._drop(self._stack[-1])

    def _drop(self, page):
        """`page` closed, wherever it is: what it holds let go, the focus
        back on its row."""
        if page not in self._stack:
            return
        self._stack.remove(page)
        leave = _PAGES[page][2]
        if leave is not None:
            leave(self)
        self._close_engine(page)
        self._want = _PAGES[page][4]
        self._name_bar(self.page_title() or "Settings")
        self.ws.mark_dirty()

    def _name_bar(self, title):
        """The bar's title for the page shown, its zone drawn again when it
        moves (`zone_gen`, the bar's cache key)."""
        if title != self.back_title:
            self.back_title = title
            self.zone_gen += 1

    def page_title(self):
        """The open page's title, which the bar and a desk window show: a
        licence's name over its text, the setup's step on a page the setup
        opened, else the page's."""
        if self.page != "setup" and self.showing("setup"):
            return self.setup.title()
        if self.page is None and self._rows is not None:
            return self._rows.title()
        if self.page == "licences":
            return self.licences.title()
        if self.page == "log":
            return self.syslog.title()
        if self.page == "appearance":
            return self.appearance.title()
        return _PAGE_TITLES.get(self.page)

    def usb_moved(self):
        """The USB drive page is up and the drive's state moved since it
        drew (a computer took the card or let it go). A card the computer
        let go comes back here (`UsbDrive.poll`)."""
        if not self.showing("usb"):
            return False
        return self._usb.poll() != self._usb_seen

    def log_moved(self):
        """The System log page is up and a record came since it drew: the
        console's animation gate draws it again."""
        return self.page == "log" and self.syslog.moved()

    def moved(self):
        """The Bluetooth picker's scan or pairing moves, a record came to the
        System log page, the USB drive's state moved under its page, or a
        value the rows show moved (`RowsPage.moved`)."""
        return (self.bluetooth_animating() or self.log_moved() or self.usb_moved()
                or self.page is None and self._rows is not None and self._rows.moved())

    def is_app(self, cart):
        """No cart is Settings: it opens from the bar's gear and the menu."""
        return False

    def leave(self):
        """Back to what it was opened over (`Workstation.exit_settings`), what
        it holds written first."""
        ws = self.ws
        ws.leave_surface(self.id)
        ws.exit_settings()
        return True

    def blur(self):
        """The keys went to another window: a Name still typed is stored."""
        self.commit_name()

    # -- the cursor, as a row index ---------------------------------------------

    @property
    def set_msel(self):
        """The focused row's index in `_settings_rows()` (0 with none)."""
        rows = self._settings_rows()
        f = self._want if self._want is not None else self._focused
        for i in range(len(rows)):
            if rows[i][0] == f:
                return i
        return 0

    @set_msel.setter
    def set_msel(self, i):
        rows = self._settings_rows()
        if rows:
            self._want = rows[i % len(rows)][0]
            self.ws.mark_dirty()

    def focus_row(self, key):
        """Put the focus on row `key` where the page has it."""
        rows = self._settings_rows()
        for i in range(len(rows)):
            if rows[i][0] == key:
                self.set_msel = i
                return

    # -- BLUETOOTH panel (capability-gated) --------------------------------------

    def _bt_service(self):
        """The Bluetooth HID service, or None on a board without one (the
        bt role's server picks between the boards' two shapes)."""
        return self._bt.keyboard()

    def _bt_open(self, _pid=None):
        """The Bluetooth panel's opening, STARTING the service if it is idle.

        The touch-only boards start their service at boot (a paired keyboard
        is their only way out of a cart); a board that already has a keyboard
        (the T-Deck) starts it at boot only with a device paired, else when
        a kid opens this panel. `start()`
        early-returns on an available service, so a live link is not
        disturbed (found on glass)."""
        svc = self._bt_service()
        if svc is not None:
            svc.pairing_page(True)
            try:
                svc.start()
            except Exception:  # noqa: BLE001 -- _bt_refresh reports the state
                pass
        self.bt_msg = ""
        self._bt_state = None
        self.bt_shown = None
        self.bt_chosen = None
        self._bt_refresh()
        self.pages.open("bt")

    def _bt_leave(self):
        svc = self._bt_service()
        if svc is not None:
            svc.pairing_page(False)

    def _bt_refresh(self):
        svc = self._bt_service()
        if svc is None:
            self.bt_devices = []
            self.bt_msg = "No Bluetooth service."
            return (False, "off", None, None, self.bt_msg)
        try:
            status = svc.settings_status()
            self.bt_devices = list(svc.settings_devices())
        except Exception as exc:  # noqa: BLE001 -- Settings must stay usable
            self.bt_devices = []
            self.bt_msg = "Bluetooth stopped: " + str(exc)
            return (False, "error", None, None, self.bt_msg)
        if self.bt_sel >= len(self.bt_devices):
            self.bt_sel = max(0, len(self.bt_devices) - 1)
        state = status[1]
        if state != self._bt_state:
            if not status[0]:
                self.bt_msg = "Bluetooth input is off."
            elif status[4]:
                self.bt_msg = "Didn't connect: " + str(status[4])
            elif state == "ready":
                self.bt_msg = "Connected and saved."
            elif state == "scanning":
                self.bt_msg = "Looking for devices..."
            elif state in ("connecting", "pairing", "discovering",
                           "subscribe-retry", "found"):
                self.bt_msg = "Connecting..."
            elif state == "choose":
                self.bt_msg = ("Pick a device." if self.bt_devices
                               else "Scan, then pick a device.")
            else:
                self.bt_msg = "Ready to scan."
            self._bt_state = state
        return status

    def _bt_action(self, action, address=None):
        """The panel's verbs: `toggle` the input, `scan`, and `connect` or
        `forget` the device at `address` (the selected row's without one)."""
        svc = self._bt_service()
        if action == "back":
            self._drop("bt")
            return
        if svc is None:
            self.bt_msg = "No Bluetooth service."
            return
        if address is None and action in ("connect", "forget") and self.bt_devices:
            address = self.bt_devices[self.bt_sel][0]
        try:
            if action == "toggle":
                on = not bool(svc.settings_status()[0])
                svc.set_enabled(on)
                self.bt_msg = "Bluetooth input on." if on else "Bluetooth input off."
            elif action == "scan":
                svc.discover_devices()
                self.bt_msg = "Looking for devices..."
            elif action == "forget":
                if address is not None and svc.forget_device(address):
                    self.bt_devices = [d for d in self.bt_devices if d[0] != address]
                    self.bt_sel = 0
                    self.bt_msg = "Forgot it."
                else:
                    self.bt_msg = "Couldn't forget that device."
            elif action == "connect":
                if address is None:
                    self.bt_msg = "Scan, then pick a device."
                elif svc.connect_device(address):
                    self.bt_msg = "Connecting and saving..."
                else:
                    self.bt_msg = "Couldn't pick it: forget one first."
        except Exception as exc:  # noqa: BLE001
            self.bt_msg = "Bluetooth stopped: " + str(exc)
        self._bt_state = None
        self.ws.mark_dirty()

    def bluetooth_animating(self):
        """Keep a quiet Settings window repainting while async BLE state moves."""
        if not self.showing("bt"):
            return False
        svc = self._bt_service()
        if svc is None:
            return False
        try:
            state = svc.settings_status()[1]
        except Exception:  # noqa: BLE001
            return False
        return state in ("scanning", "found", "connecting", "pairing",
                         "discovering", "subscribe-retry")

    def _bt_draw(self):
        self._hosted("bt")

    # -- the WIFI panel (#38; spec shell_ux_v1.md §10) ----------------------------

    def wifi_enter(self, _pid=None):
        """The panel's entry, wherever it is held (these rows, or the wifi
        popover): a fresh password field, the radio lease, a rescan. A
        station whose lease powers it up (`LEASE_AFTER_FRAME`, a board's:
        the kernel's book, then the scan's start, a call to the radio) is
        taken at the tail of the frame that shows the panel, after it is on
        the glass (`ws.defer`), and the panel reads Looking meanwhile."""
        self.wifi_pick = None
        self.wifi_pw = ""
        self._wifi_owed = True
        st = self._wifi.station()
        if st is None or not getattr(st, "LEASE_AFTER_FRAME", False):
            self._wifi_take()
            return
        self.wifi_msg = WIFI_LOOKING
        self.ws.defer(self._wifi_take, toast=False)

    def _wifi_take(self):
        """The radio lease (wifi_leave lets go) and the scan, for a panel
        still open."""
        if not self._wifi_owed:
            return                        # left before its frame ended
        self._wifi_owed = False
        self._wifi.hold()
        self._wifi_rescan()

    def wifi_leave(self):
        """The panel's exit: the typing ends and the lease goes, unless the
        other container still shows the panel or the setup it came from
        shows the connection. A scan or join still running is let go with
        it (a join the station finishes stays joined)."""
        ws = self.ws
        self.wifi_pick = None
        pop = ws.sysmenu
        if not self.showing("wifi") and not self.showing("setup") and not (
                pop.open and pop.widget == "wifi"):
            self.wifi_scanning = False
            self.wifi_joining = None
            self.wifi_late = None
            self._wifi_unwatch()
            if self._wifi_owed:
                self._wifi_owed = False   # never taken
            else:
                self._wifi.release()

    def _wifi_back(self, popover=False):
        """BACK out of the panel: to the Settings rows, or out of the popover
        that holds it; a panel an app opened (`wifi_return`) goes back to the
        app, out of Settings."""
        if popover:
            self.ws.close_popover()
        elif self.wifi_return is not None:
            self._drop("wifi")
            self.ws.exit_settings()
        else:
            self._drop("wifi")

    def _wifi_rescan(self):
        if self._wifi.station() is None:
            self.wifi_nets = []
            self.wifi_known = []
            self.wifi_msg = ""          # the page says No Wi-Fi device (wifi_ui.py)
            return
        self.wifi_scanning = True
        self.wifi_msg = WIFI_LOOKING
        self._wifi_scan_poll()
        if self.wifi_scanning:
            self._wifi_watch()

    def _wifi_scan_poll(self):
        """The scan asked once more: its networks once it ended, nothing
        while it runs. A service with no polled scan answers at once."""
        ws = self.ws
        w = self._wifi.station()
        known = []
        try:
            known = list(w.known())
            poll = getattr(w, "scan_poll", None)
            nets = poll() if poll is not None else w.scan()
            if nets is None:
                return
            self.wifi_known = known
            heard = [n[0] for n in nets]
            # A saved network the scan did not hear is listed last, its signal
            # None: one far off is missed by some scans, and it can be joined
            # or forgotten all the same.
            self.wifi_nets = list(nets) + [(k, None, False) for k in known if k not in heard]
            down = getattr(w, "start_error", None)
            if down is not None:
                self.wifi_msg = _wifi_down(down)
            elif self.wifi_msg == WIFI_LOOKING:
                self.wifi_msg = ""
        except Exception as exc:  # noqa: BLE001 -- a radio hiccup must not crash Settings
            self.wifi_known = known         # joined and forgotten without a scan
            self.wifi_nets = [(k, None, False) for k in known]
            self.wifi_msg = "Can't scan: " + str(exc.args[-1] if exc.args else exc)
        self.wifi_scanning = False
        if self.wifi_sel >= len(self.wifi_nets):
            self.wifi_sel = max(0, len(self.wifi_nets) - 1)
        ws.mark_dirty()

    def _wifi_watch(self):
        """Poll the running scan or join, and a failed join's network
        (`wifi_late`), every WIFI_POLL_MS, as the shell's wake, until none
        is left."""
        if self._wifi_wake is not None:
            return
        import moybyte as _mb
        import devices as _D
        try:
            import moy_log as _L
        except ImportError:  # the browser: one process table, no log
            _L = None
        was = _L.current() if _L is not None else None
        if _L is not None:
            _L.current(_D.SHELL)
        try:
            self._wifi_wake = _mb.WAKES.every(WIFI_POLL_MS, self._wifi_tick)
        finally:
            if _L is not None:
                _L.current(was)

    def _wifi_unwatch(self):
        wid = self._wifi_wake
        self._wifi_wake = None
        if wid is not None:
            import moybyte as _mb
            _mb.WAKES.cancel(wid)

    def _wifi_tick(self):
        if self.wifi_scanning:
            self._wifi_scan_poll()
        if self.wifi_joining is not None:
            w = self._wifi.station()
            ok = None
            try:
                ok = w.joined() if w is not None else False
            except Exception:  # noqa: BLE001 -- a station that cannot say has not joined
                ok = False
            if ok is not None:
                self._wifi_settle(ok)
        elif self.wifi_late is not None:
            self._wifi_late_poll()
        if not self.wifi_scanning and self.wifi_joining is None and self.wifi_late is None:
            self._wifi_unwatch()

    def _wifi_late_poll(self):
        """The failed join's network once more: its link up settles it as
        joined, as if the join had said so."""
        w = self._wifi.station()
        try:
            up, on, _ip = w.status() if w is not None else (False, None, None)
        except Exception:  # noqa: BLE001 -- a station that cannot say has not joined
            return
        ssid = self.wifi_late
        if not up or (on and on != ssid):
            return
        self.wifi_late = None
        if self.wifi_pick == ssid:
            self.wifi_pick = None         # its password asked again: answered
        self.wifi_msg = ("Connected to " + str(ssid))[:34]
        try:
            self.wifi_known = list(w.known())
        except Exception:  # noqa: BLE001
            pass
        if self.showing("setup"):
            self._setup_back = True
        self.ws.mark_dirty()

    def wifi_busy(self):
        """A scan or a join runs: the panel shows it and polls it."""
        return self.wifi_scanning or self.wifi_joining is not None

    def _wifi_activate(self):
        """CONNECT the selected network: open networks (or already-saved ones)
        connect straight away; a locked, unknown one opens the password prompt."""
        ws = self.ws
        if not self.wifi_nets or self.wifi_joining is not None:
            return
        ssid, _sig, locked = self.wifi_nets[self.wifi_sel % len(self.wifi_nets)]
        if locked and ssid not in self.wifi_known:
            self._wifi_ask(ssid)
        else:
            # A saved/open network reconnects with "" -- the SERVICE resolves
            # the stored password. A LOCKED known net that still fails (a stale
            # saved password) reopens the prompt as the join settles, so the
            # kid can retype it (on-glass P4).
            self._wifi_connect(ssid, "", locked)
        ws.mark_dirty()

    def _wifi_ask(self, ssid):
        ws = self.ws
        self.wifi_pick = ssid
        self.wifi_pw = ""
        self.wifi_msg = ""
        ws.input.spend_key()          # the key that picked the net types nothing
        ws.mark_dirty()

    def _wifi_connect(self, ssid, pw, locked=False):
        """Ask the service to join `ssid` and return at once: the verdict is
        the join's to give (`_wifi_settle`), now or when the poll sees it.
        A station whose join moves what this page reaches the console over
        (a Zero's, `switch_says`) asks first, and offers to save a network
        it has not saved instead."""
        ws = self.ws
        self.wifi_pick = None
        w = self._wifi.station()
        says = getattr(w, "switch_says", None) if w is not None else None
        card = says(ssid) if says is not None else None
        if card is not None:
            save = None
            if pw and ssid not in self.wifi_known:
                save = lambda: self._wifi_save(ssid, pw)       # noqa: E731
            ws.confirm.ask_switch(card[0], card[1], lambda: self._wifi_join(ssid, pw, locked),
                                  save)
            return None
        return self._wifi_join(ssid, pw, locked)

    def _wifi_save(self, ssid, pw):
        """Save `ssid` with the station, joining nothing."""
        w = self._wifi.station()
        try:
            w.save(ssid, pw)
            self.wifi_known = list(w.known())
            self.wifi_msg = ("Saved " + str(ssid))[:34]
        except Exception as exc:  # noqa: BLE001
            self.wifi_msg = "Can't save: " + str(exc)
        self.ws.mark_dirty()

    def _wifi_join(self, ssid, pw, locked):
        ws = self.ws
        self.wifi_late = None
        w = self._wifi.station()
        try:
            join = getattr(w, "join", None) if w is not None else None
            ok = (join(ssid, pw) if join is not None else w.connect(ssid, pw)) \
                if w is not None else False
        except Exception as exc:  # noqa: BLE001
            self.wifi_msg = "Can't connect: " + str(exc)
            ws.mark_dirty()
            return False
        self.wifi_joining = (ssid, pw, locked)
        if ok is None:
            self.wifi_msg = ("Connecting to " + str(ssid) + "...")[:34]
            self._wifi_watch()
            ws.mark_dirty()
            return None
        return self._wifi_settle(bool(ok))

    def _wifi_settle(self, ok):
        """The join ended. Voice (docs/os_voice_v1.md): say the fix, not the
        fault -- a typed password gets the password message, an open or saved
        net stays generic, and a saved locked one that failed asks again."""
        ws = self.ws
        ssid, pw, locked = self.wifi_joining
        self.wifi_joining = None
        self.wifi_msg = ("Connected to " + str(ssid))[:34] if ok \
            else ("That password didn't work." if pw
                  else "Couldn't connect. Pick it to try again.")
        w = self._wifi.station()
        card = None
        if w is not None:
            try:
                self.wifi_known = list(w.known())
            except Exception:  # noqa: BLE001
                pass
            says = getattr(w, "join_says", None)
            card = says() if says is not None else None
        if card is not None:
            self.wifi_msg = card[0][:34]
            ws.confirm.tell(card[0], card[1])
        elif not ok and locked and not pw:
            self._wifi_ask(ssid)
        if not ok and w is not None:
            self.wifi_late = ssid
            self._wifi_watch()
        if ok and self.showing("setup"):
            self._setup_back = True       # the setup's Wi-Fi step, from the next frame
        ws.mark_dirty()
        return ok

    def _wifi_forget(self):
        ws = self.ws
        w = self._wifi.station()
        if not self.wifi_nets or w is None:
            return
        ssid = self.wifi_nets[self.wifi_sel % len(self.wifi_nets)][0]
        try:
            w.forget(ssid)
            self.wifi_known = known = list(w.known())
            self.wifi_nets = [n for n in self.wifi_nets if n[1] is not None or n[0] in known]
            self.wifi_sel = max(0, min(self.wifi_sel, len(self.wifi_nets) - 1))
            self.wifi_msg = ("Forgot " + str(ssid))[:34]
        except Exception as exc:  # noqa: BLE001
            self.wifi_msg = "Can't forget: " + str(exc)
        ws.mark_dirty()

    def _wifi_cancel(self):
        self.wifi_pick = None
        self.ws.mark_dirty()

    def wifi_listed(self):
        """How many of the networks the last scan found the panel lists."""
        import wifi_ui
        return min(len(self.wifi_nets), wifi_ui.NETS)

    def _wifi_open(self, _pid=None):
        self.wifi_enter()
        self.wifi.open()

    def _wifi_draw(self):
        ws = self.ws
        self.wifi.draw(ws.sys_canvas, ws.theme_colors, self._content(),
                       _lb.metric_class() == _lb.DESK, self._dt)

    def crash_record(self):
        """The Last crash page's lines (the kernel's record, the core dump's
        size) and whether a core dump is in flash."""
        dump = core_dump()
        return crash_lines(last_crash(), dump), bool(dump)

    def clear_dump(self):
        clear_core_dump()

    def _crash_open(self, _pid=None):
        self.pages.open("crash")

    def _crash_draw(self):
        self._hosted("crash")

    # -- the pages of settings_ui.py ------------------------------------------------

    def _tz_open(self, _pid=None):
        self.pages.open("tz")

    def _tz_page(self):
        self._hosted("tz")

    def _saver_open(self, _pid=None):
        self.pages.open("saver")

    def _saver_page(self):
        self._hosted("saver")

    def _read_paired(self):
        """The Paired browsers row's count."""
        web = getattr(self.ws, "webhost", None)
        n = 0
        if web is not None:
            try:
                n = len(web.browsers())
            except Exception as exc:  # noqa: BLE001 -- a count is not worth a crash
                print("SETTINGS paired browsers:", exc)
        self._paired_words = str(n) if n else "None"

    def _read_access(self):
        """The Console password and Services rows' words."""
        import console_services
        self._pw_word = "Set" if _ssh.is_set(self.ws) else "Not set"
        n = console_services.count_on(self.ws)
        self._svc_word = "%d on" % n if n else "None on"
        if _ssh.available():
            asked, n = len(_pcs.waiting(self.ws)), len(_pcs.keys(self.ws))
            self._pc_word = "%d asking" % asked if asked else str(n) if n else "None"

    def _pw_done(self, what):
        self.pw_gen += 1
        self._read_access()
        if what == "set" and self.showing("setup"):
            self._setup_back = True       # the setup's password step, from the next frame

    def _pw_open(self, _pid=None):
        self.password.open()

    def _pw_draw(self):
        ws = self.ws
        self.password.draw(ws.sys_canvas, ws.theme_colors, self._content(),
                           _lb.metric_class() == _lb.DESK, self._dt)

    def _svc_open(self, _pid=None):
        self.services.open()

    def _svc_draw(self):
        ws = self.ws
        self.services.draw(ws.sys_canvas, ws.theme_colors, self._content(),
                           _lb.metric_class() == _lb.DESK, self._dt)

    def _access_close(self):
        self._read_access()

    def _pc_open(self, _pid=None):
        self.pages.open("computers")

    def _pc_page(self):
        self._hosted("computers")

    def _paired_open(self, _pid=None):
        self.pages.open("paired")

    def _paired_page(self):
        self._hosted("paired")

    def _hosted(self, name):
        ws = self.ws
        self.pages.draw(name, ws.sys_canvas, ws.theme_colors, self._content(),
                        _lb.metric_class() == _lb.DESK, self._dt)

    # -- the USB drive page (runtime/system/usb_drive.py) ----------------------

    def _usb_on(self):
        d = self._usb.drive()
        return d is not None and d.on

    def _usb_open(self, _pid=None):
        self._usb.drive().why = None
        self.pages.open("usb")

    def _usb_draw(self):
        self._hosted("usb")

    # -- the lent left zone (#46 zoned bar) -------------------------------------

    def draw_zone(self, cv, rect):
        """Where the bar places an X the zone stays empty; else the bar draws
        `back_title` there itself (runtime/shell/bar_layer.py)."""

    def zone_tap(self, px, py, rect=None):
        """The zone past the chevron (the bar takes the chevron's tap,
        `back`), the title, knocks on the secret door (#21)."""
        if rect is None or not _rect_in(px, py, rect):
            return False
        self.ws.ach_ui._tap_secret_door()
        return True

    # -- rows / actions -----------------------------------------------------------
    def _toggle_rows(self):
        """The SETTINGS_TOGGLES block for this board, in registry order, minus
        the entries whose capability gate says no.

        Memoized like _settings_rows below and for the same reason -- it runs
        INSIDE it, i.e. ~15x per frame. The gate answers live in a
        preallocated list compared element-wise, so re-asking every call
        allocates nothing and a seventh toggle needs no seventh attribute.
        `_settings_rows` then compares the RESULT by identity, which is why
        adding a toggle touches neither memo."""
        ws = self.ws
        seen = self._toggle_gates
        stale = self._toggle_cache is None
        for i in range(len(SETTINGS_TOGGLES)):
            gate = SETTINGS_TOGGLES[i][4]
            on = True if gate is None else bool(gate(ws))
            if on != seen[i]:
                seen[i] = on
                stale = True
        if stale:
            rows = ()
            for i in range(len(SETTINGS_TOGGLES)):
                if seen[i]:
                    t = SETTINGS_TOGGLES[i]
                    rows = rows + ((t[0], t[1], "diag"),)
            self._toggle_cache = rows
        return self._toggle_cache

    def _settings_rows(self):
        """The Settings rows for this session: the static set, the registry's
        ON/OFF gate block, plus "UPDATE FW" (install
        from SD) and "UPDATE ONLINE" (WiFi download, #53 Phase 3) action rows when the
        injected updater supports them. Built on demand so the rows appear/disappear with
        the updater without re-statting per draw.

        MEMOIZED on the service capability flags, the toggle block and the
        look's `layout_gen` (the LAYOUT row's presence), because "on
        demand" turned out to mean ~15 times per FRAME -- the draw loop asks once per
        ROW, and the pointer/scroll paths ask again -- and each call rebuilt the tuple
        through up to four
        concatenations. On P4 glass that was ~2.3KB of the ~4.5KB a Settings frame
        allocated, and since ~70KB of churn buys one 55ms mark-sweep there, it was the
        largest single contributor to the scroll hitches (measured with
        tools/p4_alloc.py, 2026-07-26). Each flag is a cached bool / getattr, so
        re-checking them per call stays free; only the rebuild is skipped. The flags
        are compared as separate attributes rather than a signature tuple, because
        building a tuple to test the cache would reintroduce ~40B of the churn the
        cache exists to remove -- and the toggle block by IDENTITY, for the same
        reason."""
        ws = self.ws
        bt = self._bt_service() is not None
        upd = ws.update_available()
        onl = ws.online_update_available()
        web = getattr(ws, "webhost", None) is not None
        c6u = getattr(ws, "c6_updater", None) is not None
        off = getattr(ws, "console_offline", None) is not None
        own_pw = getattr(ws, "cart_board", None) is None
        usb = self._usb.drive() is not None
        idle = getattr(ws, "idle_ladder", None)
        tog = self._toggle_rows()
        radio = self._wifi.station() is not None
        light = bool(ws.panel_light)
        desk = getattr(ws.wm, "mode", None) == "desktop"
        lgen = ws.look.layout_gen
        sizes = ws.look.font_scales()
        if (self._rows_cache is not None and lgen == self._rows_lgen
                and sizes is self._rows_sizes
                and bt == self._rows_bt
                and upd == self._rows_upd and onl == self._rows_onl
                and web == self._rows_web and c6u == self._rows_c6 and off == self._rows_off
                and own_pw == self._rows_pw
                and usb == self._rows_usb 
                and radio == self._rows_wifi and light == self._rows_light
                and desk == self._rows_desk
                and tog is self._rows_tog and idle is self._rows_idle):
            return self._rows_cache
        # The registry block sits directly after NAME, which is where the
        # hand-spliced FRAMESKIP/PERF DIAG rows were.
        rows = self._SETTINGS_ROWS + tog
        if not radio or not light:
            # WIFI where there is a radio, BRIGHTNESS where there is a panel
            # light (`ws.panel_light`): the browser page has neither.
            rows = tuple(r for r in rows if (radio or r[0] != "wifi")
                         and (light or r[0] != "brightness"))
        if ws.look.layout_choices() or ws.look.layout_theme() is not None:
            # LAYOUT (docs/theme_and_shell_2026-11.md §8.9): after FONT SIZE, and
            # only where a package's layout differs from the theme's.
            i = rows.index(("font_scale", "FONT SIZE", "font")) + 1
            rows = rows[:i] + (("layout_theme", "LAYOUT", "layout"),) + rows[i:]
        if desk:
            # HOME STYLE arranges the full-screen home, which the desk has not
            # got (its Projects window draws the console home's design)
            rows = tuple(r for r in rows if r[0] != "home_style")
        if ws.toggles.screen_keep() is not None:
            # SCREEN: portrait or landscape, where the board's screen turns
            # (board.toml [panel] orientations). Asked once a start, so the
            # cache need not ask it again.
            rows = rows + (("screen", "SCREEN", "screen"),)
        if len(sizes) < 2:
            # TEXT SIZE only where the glass offers more than one
            # (`Appearance.font_scales`)
            rows = tuple(r for r in rows if r[0] != "font_scale")
        if bt:
            # Keep network/input together. Dynamic capability gating preserves
            # the non-P4 Settings row indices.
            rows = rows[:1] + (("bluetooth", "BLUETOOTH", "bluetooth"),) \
                + rows[1:]
        if idle is not None:
            # The kernel's idle ladder (idle_ladder.py): DIM, SAVER and SCREEN
            # OFF as seconds of no input, OFF a value -- on a tier whose frames
            # are the kernel's, so every other tier's rows and pixels stay.
            rows = rows + idle.rows()
        if crash_available():
            rows = rows + (("crash", "LAST CRASH", "crash"),)
        if usb:
            # USB DRIVE (runtime/system/usb_drive.py): the card on a computer
            # over USB, where the board has the driver; General's last row.
            rows = rows + (("usb_drive", "USB DRIVE", "action"),)
        if own_pw:
            # CONSOLE PASSWORD: where this console keeps its own (a page a
            # console serves asks that console's, `InstallServer.locked`)
            rows = rows + (("password", "CONSOLE PASSWORD", "page"),)
        rows = rows + (("services", "SERVICES", "page"),)
        if own_pw and _ssh.available():
            rows = rows + (("computers", "COMPUTERS", "page"),)     # who SSH lets in by a key
        if web:
            # The BROWSER CONSOLE (#197, #256): serve the console's page from
            # this board in the background, so a browser on the same network
            # opens YOUR carts. The page's switch is its own toggle; this row
            # opens the connection screen (the address and the QR to pair by).
            rows = rows + (("webhost", "PAIR A BROWSER", "webhost"),
                           ("paired", "PAIRED BROWSERS", "paired"))
        # the update rows stay last: a fresh open reaches UPDATE ONLINE with
        # one ArrowUp (the browser suites lean on it)
        if upd:
            rows = rows + (("update", "UPDATE FW", "action"),)
        if onl:
            rows = rows + (("ota_channel", "CHANNEL", "channel"),)
            rows = rows + (("update_online", "UPDATE ONLINE", "action"),)
        if c6u:
            # UPGRADE C6 RADIO (#7/#58): the P4's radio is a second processor
            # with its own firmware, flashed FROM the console over SDIO. The
            # row is unconditional where the capability exists -- "is the shim
            # current" costs a 2s RPC timeout against a stock slave, which is
            # a price to pay on TAP (the flow's CHECKING screen), never per
            # frame or per Settings open. Capability-gated like the others so
            # every other board's rows and pixels stay frozen.
            rows = rows + (("update_c6", "UPGRADE C6 RADIO", "action"),)
        if off:
            # WORKS OFFLINE: the browser console's own copy on the board that
            # serves this page, where that board's console is online (its
            # owner's choice, device/zero_offline.py; the page's
            # firmware/web_runner/offline_link.py).
            rows = rows + (("offline", "Works offline", "action"),)
        self._rows_off = off
        self._rows_pw = own_pw
        self._rows_bt = bt
        self._rows_upd = upd
        self._rows_onl = onl
        self._rows_web = web
        self._rows_c6 = c6u
        self._rows_usb = usb
        self._rows_wifi = radio
        self._rows_light = light
        self._rows_desk = desk
        self._rows_idle = idle
        self._rows_lgen = lgen
        self._rows_sizes = sizes
        self._rows_tog = tog
        self._rows_cache = rows
        return rows

    def _activate_settings_action(self, key):
        """Fire an "action" Settings row by key: APPEARANCE opens the Appearance app
        (wallpaper + theme, and its Edit theme… the Editor's theme mode), UPDATE FW installs a
        local SD image, UPDATE ONLINE checks WiFi for one (#53)."""
        ws = self.ws
        if key == "appearance":
            self.open_appearance(False)
        elif key == "update":
            ws.update_ui.open_update()
        elif key == "update_online":
            ws.update_ui.open_update_online()
        elif key == "update_c6":
            ws.update_ui.open_update_c6()
        elif key == "usb_drive":
            self.open_page("usb")

    def _toggle_diag_row(self, key):
        """Flip one of the "diag"-kind ON/OFF gate rows (any tap/step/A toggles).
        One dispatch shared by the step/key/tap paths, and it is now the
        REGISTRY's: read the flat mirror by name, call the verb the entry names.
        The six-branch `if key ==` chain this replaces was the fourth of the
        five sites a new toggle had to walk (#209 section 7)."""
        ws = self.ws
        for t in SETTINGS_TOGGLES:
            if t[0] == key:
                getattr(getattr(ws, "toggles", None), t[3])(not getattr(ws, key, False))
                return

    def row_index(self, key):
        """The index of the row `key` in this session's rows, or None."""
        rows = self._settings_rows()
        for i in range(len(rows)):
            if rows[i][0] == key:
                return i
        return None

    def step_row(self, key, d):
        """Step the row `key` by d, the cursor where it was (the power
        popover's rows)."""
        i = self.row_index(key)
        if i is not None:
            self.settings_adjust(d, i)

    def show_row(self, key):
        """Focus the row `key` next frame, scrolled into view (the battery
        widget's console-mode page, and deep links from notices/apps)."""
        i = self.row_index(key)
        if i is not None:
            self.set_msel = i
        else:
            self._want = key
            self.ws.mark_dirty()
    def settings_adjust(self, d, i=None):
        """Step the selected Settings row (or row `i`) by d. Font applies +
        persists; a level row (VOLUME, BRIGHTNESS) moves within its range
        (`set_level`); an "action" row (APPEARANCE, an update) fires its
        action regardless of direction; NAME is typed, not stepped."""
        ws = self.ws
        key, _label, kind = self._settings_rows()[self.set_msel if i is None else i]
        if kind == "wifi-net":                  # WIFI: any step/tap opens the panel (#38)
            self.open_page("wifi")
            return
        if kind == "bluetooth":
            self.open_page("bt")
            return
        if kind == "action":                    # APPEARANCE / UPDATE FW: open the tool
            self._activate_settings_action(key)
            return
        if kind == "diag":                      # the ON/OFF gates (#68 diag, #217 steady)
            self._toggle_diag_row(key)
            return
        if kind == "webhost":                   # PAIR A BROWSER: the connection screen
            ws.web.show()
            return
        if kind == "crash":                     # LAST CRASH: any step/tap opens the record
            self.open_page("crash")
            return
        if kind == "tz":                        # TIME ZONE: any step/tap opens the picker
            self.open_page("tz")
            return
        if kind == "paired":                    # PAIRED BROWSERS: their page
            self.open_page("paired")
            return
        if kind == "page":                      # CONSOLE PASSWORD / SERVICES: their page
            self.open_page(key)
            return
        if kind == "idle":                      # the idle ladder's rungs: OFF, 30S .. 30M
            ws.idle_ladder.step(key, d)
            return
        if key == "ota_channel":                # OTA update channel STABLE <-> BETA
            ws.toggles.cycle_channel(d)
            return
        if key == "font_scale":                 # system-UI font size (#39): live + persisted
            ws.look.cycle_font_scale(d)
            return
        if kind == "layout":                    # LAYOUT: THEME / a package's bars
            ws.look.cycle_layout_theme(d)
            return
        if kind == "home":                      # HOME STYLE: THEME / an arrangement
            ws.look.cycle_home_style(d)
            return
        if kind == "screen":                    # SCREEN: the other, for the next start
            now = ws.toggles.screen()
            if now is not None:
                ws.toggles.set_screen("landscape" if now[1] == "portrait" else "portrait")
            return
        if kind == "level":                     # VOLUME / BRIGHTNESS
            self.set_level(key, self.level(key)[0] + d)

    def set_name(self, name):
        """The console's Name stored, where it changed: what the network
        knows it by follows (`ssh_service.rename`)."""
        ws = self.ws
        if name != str(ws.system.get("name", "") or ""):
            ws.system.set("name", name)
            _ssh.rename(ws)

    # -- Set up (runtime/system/setup_ui.py) -------------------------------------------

    def open_setup(self, alone):
        """The setup's first step, over the rows; `alone` where Settings was
        opened for it (a new console's first frame), so that leaving the
        setup leaves Settings. It is asked once: the `setup` row goes."""
        self.setup_alone = alone
        if self.setup is None:
            import setup_ui
            self.setup = setup_ui.SetupPage(self, self._sub, self._damage)
        if self.ws.system.get("setup") is not None:
            self.ws.system.delete("setup")
        self.open_page("setup")

    def setup_done(self, then=None):
        """The setup's last step done, or skipped whole: what was given
        kept, and Settings left at the frame's tail, then `then()` (the
        hand-over's open), so nothing it opens is under Settings' exit."""
        self.setup_alone = False
        self._drop("setup")
        self.ws.notices.owe_pause_hint()

        def done():
            self.leave()
            if then is not None:
                then()
        self.ws.defer(done, toast=then is not None)

    @property
    def view_owed(self):
        """A theme or wallpaper card's picture the setup or Theme and wallpaper
        page waits for (`uitree_pics`): the console decodes it before the frame
        paints (`idle_step`)."""
        return (self.page == "setup" and self.setup.engine.view_owed
                or self.page == "appearance" and self.appearance.engine.view_owed)

    def idle_step(self):
        if self.page == "appearance":
            self.appearance.engine.idle_step()
        elif self.setup is not None:
            self.setup.engine.idle_step()

    def _setup_open(self, _pid=None):
        self.setup.open()

    def _setup_leave(self):
        self.wifi_leave()             # the lease its Wi-Fi step kept
        if self.setup_alone:
            self.setup_alone = False
            self.ws.defer(self.leave, toast=False)

    def _setup_draw(self):
        ws = self.ws
        self.setup.draw(ws.sys_canvas, ws.theme_colors, self._content(),
                        _lb.metric_class() == _lb.DESK, self._dt)

    def commit_name(self):
        """Store the Name being typed, if it changed: every way out of
        Settings calls this (Enter and focus leaving are the field's own), so
        the store is written once an edit, never a keystroke."""
        if self._rows is not None:
            self._rows.leave()

    def close(self):
        """Leaving Settings, by any route: the Name being typed is stored and
        the Wi-Fi panel's radio lease ends with the visit."""
        self.commit_name()
        self._drop("wifi")
        if self.showing("bt"):
            self._bt_leave()
        self.setup_alone = False      # Settings is going already
        self._drop("setup")
        if self._rows is not None:
            self._rows.close()
        for page in _PAGES:
            self._close_engine(page)

    def _close_engine(self, page):
        """Page `page`'s visit is over: its engine keeps its built page and
        lets the rest go (`Engine.close`); a page never made has nothing to
        let go, and is not made for it."""
        holder = _ENGINES.get(page)
        if holder is None:                # one of settings_ui's pages
            held = self._made.get("pages")
            if held is not None and page in held.PAGES:
                held.close(page)
            return
        held = self.setup if holder == "setup" else self._made.get(holder)
        if held is not None:              # (Set up's, made at its first open)
            held.close()

    def level(self, key):
        """A level row's (value, lowest, highest) (`settings_model.level`)."""
        return _level(self.ws, key)

    def set_level(self, key, v):
        """Store a level row's value (`settings_model.set_level`)."""
        _set_level(self.ws, key, v)

    # -- About ----------------------------------------------------------------------

    def _read_about(self):
        """About's facts for this visit, as (label, value) rows: the
        version and its channel, the board, the store's free space (a
        board's), and nothing a tier cannot answer."""
        ws = self.ws
        out = []
        u = ws.updater
        v = version_words(u, ws.toggles.ota_channel() if u is not None else None)
        if v:
            out.append(("Version", v))
        board = board_name()
        if board:
            out.append(("Board", board))
        site = getattr(u, "site", None)
        if site is not None and site():
            out.append(("Updates", "By cable"))
        if u is not None:
            free = self._free()
            if free is not None:
                out.append((self._storage_word(), free))
        return tuple(out)

    def _storage_word(self):
        """The Storage row's label, whose space it is: the board's on a page
        a board serves, the browser's on one whose carts the browser keeps,
        the console's own else."""
        ws = self.ws
        if getattr(ws, "cart_home", None) == "board":
            return "Board storage"
        return "Browser storage" if getattr(ws, "cart_keep", None) is not None else "Storage"

    def _free(self):
        """The store's free space as About shows it, or None: the store of
        record's, so a page a board serves shows the board's as its last
        check said (`cart_board`) and never its own memory's."""
        ws = self.ws
        try:
            keep = getattr(ws, "cart_keep", None)
            if getattr(ws, "cart_home", None) == "board":
                board = getattr(ws, "cart_board", None)
                got = board.free() if board is not None else None
                b = got[0] if got else None
            elif keep is not None:
                got = keep.free()
                b = got[0] if got else None
            else:
                import os
                st = os.statvfs(ws.carts_root)
                b = st[0] * st[4]
        except (ImportError, OSError, AttributeError, TypeError, IndexError):
            return None
        if b is None:
            return None
        if b >= 1 << 30:
            return "%d.%d GB free" % (b >> 30, ((b * 10) >> 30) % 10)
        if b >= 1 << 20:
            return "%d.%d MB free" % (b >> 20, ((b * 10) >> 20) % 10)
        return "%d KB free" % (b >> 10)

    def crash_word(self):
        """The Last crash row's value: the record's kind, else a core dump's
        word, else None."""
        rec = last_crash()
        v = str(rec.get("kind") or "?")[:8] if rec else ("Dump" if core_dump() else "None")
        return v[:1].upper() + v[1:]

    def _theme_title(self):
        name, variant = self.ws.look.theme_name, self.ws.look.theme_variant
        title = _capital(name.replace("_", " ").replace("-", " "))
        return title + (" Day" if variant == "light" else " Night")

    def ui_host(self):
        """The page's AppHost, whose step the console's back takes first;
        none under the Wi-Fi password prompt, a dialog `back` closes whole."""
        return None if self.wifi_pick is not None else self._input_host()

    def typing(self):
        """A field on Settings types: the Name row's open edit, the Wi-Fi
        password prompt, or a field of the Console password's or the setup's
        page."""
        if self.page == "wifi":
            return self.wifi_pick is not None
        if self.page in ("setup", "password"):
            return Layer.typing(self)
        if self.page == "appearance":
            return self.appearance.typing()
        return (self.page is None and self._focused == "name" and self.ws.text.can_type()
                and Layer.typing(self))

    # -- the frame --------------------------------------------------------------------

    def _input_host(self):
        return self._host if self.page is None else self._sub

    def typing_ctx(self):
        """The context of the page whose field types: the Wi-Fi password's
        under its prompt, else the page's."""
        return self._input_host().ctx

    def handle_input(self, i):
        ws = self.ws
        view = self.page
        if view == "wifi":
            return self.wifi.keys(i)
        if view == "usb" and self._usb_on() and (
                i.pressed("home") or i.pressed("b") or i.pressed("stop")):
            return True                   # the page holds while the drive is on
        if i.pressed("home"):
            ws.home.home_key()
            return True
        if i.pressed("b") or i.pressed("stop"):
            ws.input_policy.back(leave=True)
            return True
        if view == "licences" and self.licences.keys(i):
            return True
        if view == "achievements" and self.achievements.keys(i):
            return True
        if view == "setup":
            self.setup.keys(i)
            return True
        if view == "appearance":
            self.appearance.keys(i)
            return True
        if view is None:
            self.rows.keys(i)
        else:
            self._input_host().keys(i)
        return True

    def has_page(self):
        """Whether a page is open over Settings' rows (Wi-Fi, Bluetooth, a
        crash report), which `back` steps out of: a desk
        window shows the back chevron in its title strip then."""
        return bool(self._stack) or self._rows is not None and self._rows.over()

    def back(self):
        """Back one page -- B, Esc and the bar's chevron, after the toolkit's
        step (`InputPolicy.step`): a page open over Settings closes. False on
        the rows: the host leaves Settings (resuming what it was opened
        over)."""
        view = self.page
        if view is None:
            return self.rows.back()
        step = _PAGES[view][5]
        if step is None or not step(self):
            self.close_page()
        self._name_bar(self.page_title() or "Settings")
        return True

    def handle_pointer(self, px, py, click):
        ws = self.ws
        if click and not ws.windowed_chrome and ws.bar_layer.handle_bar_tap("settings", px, py):
            return True
        if click:
            ws.ach_ui._secret_taps = 0
        if self.page == "appearance" and self._app_right_x > 0 and px < self._app_right_x:
            if click:
                self.appearance_return = False
                self._drop("appearance")
                self._host.point(px, py, click, bool(getattr(ws.pointer, "down", False)))
            return True
        self._input_host().point(px, py, click, bool(getattr(ws.pointer, "down", False)))
        return True

    def draw(self, dt):
        """The Settings app: its page and the ground around it (the bar's
        band, wherever the bar sits); the frame draws the bar over them."""
        ws = self.ws
        self._dt = dt
        if self._setup_back:
            self._setup_back = False
            if self.page in ("wifi", "password") and self.showing("setup"):
                self._drop(self.page)
                self.setup.returned()         # its Next reads Next now
        _lb.ground_round(ws.sys_canvas, self._content(), ws.theme_colors["panel"])
        self._draw_page()

    def _content(self):
        """The rect the page fills: the layout's content rect; in a desk
        window the window's whole content, under its title strip."""
        ws = self.ws
        if ws.windowed_chrome:
            cv = ws.sys_canvas
            x, y, w, h = 0, 0, cv.w, cv.h
        else:
            lay = ws.layout
            x, y, w, h = lay.cx, lay.cy, lay.cw, lay.ch
        r = self._rect
        if r[0] != x or r[1] != y or r[2] != w or r[3] != h:
            r = self._rect = (x, y, w, h)
        return r

    def _draw_page(self, again=False):
        """The page the open panel is, else the rows, filling the content
        rect."""
        ws = self.ws
        view = self.page
        if view != self._view:
            if self._view is None:
                self._host.clear()
            else:
                self._sub.clear()
            if view is not None:
                self._sub.reset()
                self._sub.column = view not in ("log", "licences", "appearance")
            else:
                self._host.whole()    # the page drew over the rows' last frame
                self.rows.due = True  # ...and may have moved what they show
            self._view = view
        desk = _lb.metric_class() == _lb.DESK
        rect = self._content()
        if view == "appearance":
            self.rows.place(rect, desk)
            if self.rows.two:
                self._draw_appearance_two(rect, desk)
                return
            self._app_right_x = 0
            self._sub.column = True
        else:
            self._app_right_x = 0
        host = self._host if view is None else self._sub
        pressed = view is None and self.rows.pressed()     # (before the frame begun takes it)
        want = self._want if view is None else None
        if view is None:
            self.rows.place(rect, desk)
        if want is not None:
            self._want = None
            self.rows.focus(want)     # its section shown, and a row not drawn yet: from this frame on
            host.focus(want)          # before the frame: its keys act on it
        host.begin(ws.sys_canvas, ws.theme_colors, rect, desk, ws.windowed_chrome)
        was = ws.frame_state.dirty
        ws.frame_state.dirty = False             # what the rows' answers change marks it again
        if view is None:
            self.rows.draw(ws.sys_canvas, ws.theme_colors, rect,
                           desk, dt=self._dt, pressed=pressed)
            self._focused = self.rows.focused()
            self._name_bar(self.page_title() or "Settings")
        else:
            self.commit_name()
            _PAGES[view][3](self)
            self._sub_focused = host.focused()
            if view == "appearance":
                self._name_bar(self.page_title() or "Settings")
        host.end()                    # the fade where the rows run on below
        if view is None and self.page is not None and not again:
            # a row's answer opened a page: this frame draws it, a frame
            # sooner on the glass than the frame after
            ws.frame_state.dirty = was or ws.frame_state.dirty
            _lb.ground_round(ws.sys_canvas, self._content(), ws.theme_colors["panel"])
            self._draw_page(again=True)
            return
        if ws.frame_state.dirty or self.page != view or host.owed or host.owes() or host.tap == 2:
            ws.request_frame()        # an answer changed what the page shows
        ws.frame_state.dirty = was or ws.frame_state.dirty

    # -- the pages' own halves (`_PAGES`) ------------------------------------------

    def _wifi_step(self):
        if self.wifi_pick is not None:
            self._wifi_cancel()
        else:
            self._wifi_back()
        return True

    def _paired_close(self):
        self._read_paired()

    def _ach_open(self, _pid=None):
        self.achievements.open()

    def _ach_draw(self):
        self.achievements.draw(self._content(), self._dt)

    def _lic_open(self, _pid=None):
        self.licences.open()

    def _lic_draw(self):
        self.licences.draw(self._content(), self._dt)
        self._name_bar(self.page_title() or "Settings")

    def _log_open(self, pid=None):
        self.syslog.open(pid)

    def _log_draw(self):
        ws = self.ws
        self.syslog.draw(ws.sys_canvas, ws.theme_colors, self._content(),
                         _lb.metric_class() == _lb.DESK, self._dt)

    def _perms_open(self, _pid=None):
        self.permits.open()

    def _perms_draw(self):
        ws = self.ws
        self.permits.draw(ws.sys_canvas, ws.theme_colors, self._content(),
                          _lb.metric_class() == _lb.DESK, self._dt)

    def _backups_open(self, _pid=None):
        self._page("backups").open()

    def _backups_leave(self):
        self._page("backups").close()

    def _backups_draw(self):
        ws, page = self.ws, self._page("backups")
        page.draw(ws.sys_canvas, ws.theme_colors, self._content(),
                  _lb.metric_class() == _lb.DESK, self._dt)
        if page.busy():
            ws.request_frame()

    def open_appearance(self, return_to_caller=False):
        """Open Theme and wallpaper inside Home and look: at the right in a
        wide window, a page of its own on small and upright screens."""
        self.appearance_return = bool(return_to_caller)
        self.rows.focus("appearance")
        self.open_page("appearance")

    def _appearance_open(self, _pid=None):
        self.appearance.open()

    def _appearance_leave(self):
        self.appearance_return = False
        self._app_right_x = 0

    def _appearance_draw(self, rect=None):
        ws = self.ws
        self.appearance.draw(ws.sys_canvas, ws.theme_colors, rect or self._content(),
                             _lb.metric_class() == _lb.DESK, self._dt)

    def _appearance_step(self):
        if self.appearance.back():
            return True
        if self.appearance_return:
            self.appearance_return = False
            self._drop("appearance")
            self.ws.exit_settings()
            return True
        return False

    def _draw_appearance_two(self, rect, desk):
        """Wide Settings window with Theme and wallpaper open at the right
        beside the sidebar (keeping the sidebar live and clickable)."""
        ws = self.ws
        cx, cy, cw, ch = rect
        was = ws.frame_state.dirty
        ws.frame_state.dirty = False
        self._host.begin(ws.sys_canvas, ws.theme_colors, rect, desk, ws.windowed_chrome)
        self.rows.draw(ws.sys_canvas, ws.theme_colors, rect, desk, dt=self._dt, pressed=False)
        self._host.end()
        sb = self._host.box("general/open_general")
        rx = (sb[0] + sb[2] + 4) if sb is not None else (cx + (cw * 38) // 100 + 2)
        self._app_right_x = rx
        rrect = (rx, cy, cx + cw - rx, ch)
        ws.sys_canvas.rect(rrect[0], rrect[1], rrect[2], rrect[3], ws.theme_colors["panel"])
        self._sub.column = False
        self._sub.begin(ws.sys_canvas, ws.theme_colors, rrect, desk, ws.windowed_chrome)
        self.commit_name()
        self._appearance_draw(rrect)
        self._sub_focused = self._sub.focused()
        self._sub.end()
        self._name_bar(self.page_title() or "Settings")
        if ws.frame_state.dirty or self._sub.owed or self._sub.owes() or self._sub.tap == 2:
            ws.request_frame()
        ws.frame_state.dirty = was or ws.frame_state.dirty


# The pages over Settings' rows: name -> (its kind, which one open of replaces;
# its opening; its closing; its draw; the row the focus goes back to; its own
# back step, True where it took the back, else the back closes it).
_L = SettingsLayer
_PAGES = {
    "wifi": ("wifi", _L._wifi_open, _L.wifi_leave, _L._wifi_draw, "wifi", _L._wifi_step),
    "bt": ("bt", _L._bt_open, _L._bt_leave, _L._bt_draw, "bluetooth", None),
    "crash": ("crash", _L._crash_open, None, _L._crash_draw, "crash", None),
    "tz": ("tz", _L._tz_open, None, _L._tz_page, "tz", None),
    "saver": ("saver", _L._saver_open, None, _L._saver_page, "saver", None),
    "paired": ("paired", _L._paired_open, _L._paired_close, _L._paired_page,
               "paired", None),
    "computers": ("computers", _L._pc_open, _L._access_close, _L._pc_page, "computers", None),
    "usb": ("usb", _L._usb_open, None, _L._usb_draw, "usb_drive", _L._usb_on),
    "achievements": ("about", _L._ach_open, None, _L._ach_draw, "achievements",
                     lambda sl: sl.achievements.back()),
    "licences": ("about", _L._lic_open, None, _L._lic_draw, "licences",
                 lambda sl: sl.licences.back()),
    "log": ("about", _L._log_open, None, _L._log_draw, "log", None),
    "permissions": ("about", _L._perms_open, None, _L._perms_draw, "permissions", None),
    "backups": ("about", _L._backups_open, _L._backups_leave, _L._backups_draw, "backups",
                lambda sl: sl._page("backups").back()),
    "password": ("password", _L._pw_open, _L._access_close, _L._pw_draw, "password",
                 lambda sl: sl.password.back()),
    "services": ("services", _L._svc_open, _L._access_close, _L._svc_draw, "services", None),
    "setup": ("setup", _L._setup_open, _L._setup_leave, _L._setup_draw, "setup",
              lambda sl: sl.setup.back()),
    "appearance": ("appearance", _L._appearance_open, _L._appearance_leave, _L._appearance_draw,
                   "appearance", _L._appearance_step),
}
del _L
# The pages over the rows drawn by a uitree engine: name -> the attribute holding it.
_ENGINES = {"wifi": "wifi", "achievements": "achievements", "licences": "licences", "log": "syslog",
            "permissions": "permits", "backups": "backups", "password": "password", "services": "services",
            "setup": "setup", "appearance": "appearance"}


def _idle_word(secs):
    """An idle rung's value as its row says it: Off, 30 s, 5 min."""
    if not secs:
        return "Off"
    if secs % 60 == 0:
        return "%d min" % (secs // 60)
    return "%d s" % secs
