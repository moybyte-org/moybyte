# Map (grep -n a name to jump there):
#   identity                    this board's name and write PIN (/moy/zero.json)
#   sweep_carts                 the store opened as a console opens its own: retired seeds taken, installed.json held to the folders
#   seed_carts                  the image's carts seeded as a console seeds them; seed_room
#   recover_installs            an install a reset cut short, finished before the seed
#   connect                     join the first saved network that answers
#   ZeroUpdate                  the OTA flow, one slice per poll; make_updater builds it
#   make_addon                  the release's add-on (and the XIAO's official carts) brought to the store; tend_addon runs it, way_back undoes a removal
#   make_official               /official: the page's Get Carts, this board installing from its shelves
#   Backup                      /backup: this board's store as an archive for the page
#   make_wifi                   /wifi: the page's Wi-Fi panel, this board's networks (page_wifi)
#   host_class                  the store host: the boards' WebHost
#   ImprovBoard                 what Improv over the cable asks of this board; make_improv
#   start                       bring the store host up, everything it keeps made in one order (THE HEAP'S SHAPE)
#   serve                       start, and pump its turn forever; pump takes the loop up again from the REPL
"""The Zero: a pocketable cart-store the browser console pairs with (#41).

This is the re-based Zero (moycore plan 3.2, owner call 2026-08-12): no panel,
no console, no canvas -- the BROWSER runs the whole console (the wasm head),
and this board contributes exactly what a browser cannot: the kid's cart store
on its own flash, served and SYNCED over WiFi, and its PINS (#9). It is
deliberately the smallest possible host of the 3.4 sync RPC:

    boot -> join WiFi (creds in /moy/wifi.json, the console's own shape)
         -> WebHost(/moy/carts)                      [the SAME class the boards
         -> poll() forever                           inject; /gpio is the C's]

    ...no joinable network
         -> zero_setup.run()  the SoftAP + form a first boot is configured
                              through, which reboots back into the line above,
                              or Improv over the cable joins a network and
                              the board serves from there (zero_improv)

`moy_webhost` serves the wasm bundle, streams the store as carts.json, and
applies POST /sync batches back into /moy/carts. A cart made in the browser
lands on this flash about a second after its commit, and is still there --
served back -- on the next visit. That is the whole product: a console in your
pocket whose screen is whatever browser is nearby.

The bundle is the browser console add-on cart (native/moy_net/moy_page.h),
in the store the website's flasher writes, installed by a cable flash or
provisioning, and served only when it is the page this image names; after an
update, or where there is none and its owner did not remove it, `make_addon`'s
step installs the one that fits from this board's release. A removal holds
(moy_seed.ADDON_LINE), and the root then links the way back (`tend_addon`).

`POST /gpio` is the second half of the same idea: the cart in the browser
calls `pin_write`, the page batches it here, and this board -- which has the
pins -- does the driving. The route is the kernel webhost's
(native/moy_net/moy_gpio.c) over this board's allowlist table (the `gpio`
lease row of its board.toml).

`GET/POST /update` is the third (ZeroUpdate, below). The ROUTES are
`moy_webhost`'s now, on every board (2026-08-29); what is this board's own is
the BACKEND behind them -- the OTA flow every other board runs off its own
Settings screen, driven here by a state machine in the poll loop because this
board has no screen to put it on. The browser console this board serves is
where a person triggers it and watches it, which is the whole point of the
endpoints being sealed JSON rather than a UI.

`GET/POST /official` is the fourth (make_official, below): the browser
console's Get Carts lists the carts of the indexes this board reads (its
`system/sources`, else moybyte-org/carts, and its own release's) and asks
the board to install or remove one, and the board fetches it and writes its
own store, as it installs its firmware, refusing one its store has no room
for.

`GET /console.json` and a system batch are the fifth (make_system): the
page's theme, Settings and badges, kept in this store's `system/settings`
as a console keeps them and applied to nothing here, so the next page comes
back on them.

`GET/POST /wifi` is the sixth (make_wifi, page_wifi.PageWifi): the browser
console's Wi-Fi panel is this board's, its saved networks listed by name and
a move to another network made with a way back to this one.

`GET/POST /backup` is the seventh (Backup, page_backup.PageBackup): this
store as the archive a console writes to its card, made as the page takes it.

A browser signs in with a device key it got by pairing once with this board's
password (the setup form sets it; native/moy_net/moy_webhost.c's header and
docs/os_2026-11/system.md section 3), and every route but the bundle and the
marker is sealed to its session.

Runs on the board's own frozen image (`build.sh` -> MOYBYTE_ZERO). STA is the
SERVING mode: the SoftAP lane measured too weak for the old streaming view and
is not re-attempted for serving megabyte bundles -- setup is the one thing it
does, because a board nobody can configure is worse than a board that serves
slowly for a minute.
"""

import gc
import json
import os
import sys
import time

try:
    import moy_net
except ImportError:                  # host: this module is import-only there
    moy_net = None
try:
    import moy_kernel
except ImportError:                  # host
    moy_kernel = None

ROOT = "/moy"
CARTS_DIR = ROOT + "/carts"
WIFI_STORE = ROOT + "/wifi.json"
ZERO_STORE = ROOT + "/zero.json"   # this board's own name (setup)
SYSTEM_DIR = ROOT + "/system"      # the sign-in's: `password` (setup), `webkeys`
# The OTA directory (the pending marker; the image streams into the inactive
# slot). On the internal VFS because there is no card
# slot on this board at all -- moy_ota's default names /sd/update, which every
# path in that module reads off the instance instead, precisely so two boards'
# updaters cannot look at each other's directory.
UPDATE_DIR = ROOT + "/update"


def _mkdir(path):
    try:
        os.mkdir(path)
    except OSError:
        pass


def _networks():
    """The known-networks list out of /moy/wifi.json -- the same document the
    console's WiFi panel writes ({"networks": [{"ssid", "password"}]}), so a
    card/creds file moved from a console board just works."""
    try:
        with open(WIFI_STORE) as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return []
    nets = doc.get("networks") if isinstance(doc, dict) else doc
    return [n for n in (nets or []) if isinstance(n, dict) and n.get("ssid")]


def identity():
    """This board's own name and write PIN (/moy/zero.json), or {}.

    Written by first-run setup and by nothing else. Absent on a board whose
    credentials were pushed over USB, which is why every reader defaults: the
    provisioning path is not going away just because the AP path exists.
    """
    try:
        with open(ZERO_STORE) as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


# THE NAME a board answers to on the network (`<name>.local`, the mDNS
# responder, which probes for a conflict before it claims one): the one its
# owner gave it (setup's form, Improv, Settings), else its own,
# `moybyte-zero-XXXX` from its access point's MAC, as its setup access point
# is named (`ap_ssid`), so two Zeros on one network never answer to
# one name and a board's name never changes across boots. A saved
# "moybyte-zero", the setup form's default before the board's own name
# (2026-11-26), is no owner's choice and gives way to it.
_OWN = [None]
OLD_DEFAULT = "moybyte-zero"
# Hostname characters. The name becomes the kernel's mDNS name, i.e. the label
# the whole point of this board is being findable by, so it takes what a DNS
# label takes and nothing else.
_NAME_OK = "abcdefghijklmnopqrstuvwxyz0123456789-"


def ap_ssid(mac):
    """`moybyte-zero-XXXX` from the AP interface's MAC (its last two bytes):
    the setup access point's name, and the board's own name on the network
    (`board_name`) until its owner names it.

    The tail rather than a counter or a random number: two Zeros on one desk
    must not collide, the MAC is the only per-board fact available before any
    configuration exists, and its last two bytes are what every other consumer
    device puts on the end of its own setup SSID.
    """
    try:
        tail = bytes(mac)[-2:]
    except Exception:                # noqa: BLE001 -- no mac: still name it
        return OLD_DEFAULT + "-" + "0000"
    return OLD_DEFAULT + "-" + "".join("%02x" % b for b in tail)


def clean_name(raw):
    """A form name -> an mDNS label, or "" when nothing usable survives."""
    name = "".join(c for c in str(raw or "").strip().lower() if c in _NAME_OK)
    while name.startswith("-"):
        name = name[1:]
    while name.endswith("-"):
        name = name[:-1]
    return name[:24]


def own_name():
    """`moybyte-zero-XXXX`, from this board's access point MAC."""
    if _OWN[0] is None:
        try:
            mac = moy_net.wifi_ap_mac()
        except (OSError, AttributeError):
            return ap_ssid(None)
        _OWN[0] = ap_ssid(mac)
    return _OWN[0]


def board_name(me=None):
    """The name this board answers to: its owner's (`identity`, or `me`),
    else its own."""
    name = (identity() if me is None else me).get("name")
    return name if name and name != OLD_DEFAULT else own_name()


# -- the seed roster, carried by the image (2026-08-30) ----------------------
#
# The image carries its seed carts (board.toml's `[roster] image`: the XIAO's
# the core carts, every app, five games and Pin Light; the C3's the core
# alone) as one raw-deflate stream each, `carts_data.CARTS_Z`, and this
# function inflates them, so a Zero flashed from the website's flasher
# (site/build.py's BOARDS) has a working console with no second, cabled step.
# The C3's store gets its apps and Brick Siege at flash time instead
# (`[roster] install`: tools/store_image.py, tools/board_flash.py's
# install_carts), which its image has no room to carry. Every other system cart
# but a test fixture is an OFFICIAL cart its release publishes, which the page this board serves
# installs (`/official`, make_official, beside the carts of moybyte-org/carts
# or the board's `system/sources`) and a cable flash refreshes
# (tools/board_flash.py's install_carts).
#
# THE CONSOLES' RULE (owner, 2026-11-17). A seed cart is in the store unless
# the kid removed it -- the removal is recorded in `system/removed`
# (moy_seed.note_removed: the page's delete and Get Carts' remove write it),
# and a core cart is never removed -- and a newer one in the image replaces
# the store's copy, its saves and config kept (#47). The image's roster is
# stamped in `system/seeded` once a seed ends, so a warm boot of the same
# image lists the store once and writes only a seed cart that is missing; a
# new image, or a seed a power cut stopped, reads each seed cart's version.
#
# SEED_RESERVE is the room a seed leaves: it stops while that much of the store
# is still free, so the system folder (the password, the SSH host key, the
# browsers' keys) and a kid's own carts always fit. The installs the page
# asks for keep the same reserve.
SEED_RESERVE = 96 * 1024
# Beside it, a store with no browser console add-on keeps the room the add-on
# that fits this image will take (its pack, as the image's stamp counts it,
# plus the pack's head and the cart's other files), so the install that
# brings it after the seed (make_addon's step, or a cable flash) finds it free.
ADDON_FILES = 16 * 1024
SEEDED = "system/seeded"            # beside the carts folder: the roster the store was seeded from
# The room a missing seed cart is guessed to take before a warm boot tries
# it: four times its packed bytes (the roster packs about 3.6 times) and a
# folder's blocks.
SEED_RATIO = 4
SEED_FOLDER = 32 * 1024


def _seeded_path(root):
    return root.rsplit("/", 1)[0] + "/" + SEEDED


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _free_bytes(root):
    try:
        st = os.statvfs(root)
    except (OSError, AttributeError):
        return None
    return st[0] * st[3]


def console_online():
    """True where this image's browser console is online (board.toml's `[web]
    console`, moy_web.online): its store keeps no add-on, and the board's
    root serves the loader, which fetches the pack by digest
    (docs/web_console_online_2026-11.md §3)."""
    try:
        import moy_web
        return bool(moy_web.online())
    except (ImportError, AttributeError):
        return False


def addon_room(root):
    """The bytes the browser console add-on this image names needs in `root`,
    0 while an add-on folder is there, the image names none or its console is
    online."""
    if console_online():
        return 0
    try:
        if any(n.startswith("web_console_") for n in os.listdir(root)):
            return 0
    except OSError:
        pass
    try:
        import moy_web
        return int(moy_web.stamp().split()[1]) + ADDON_FILES if moy_web.page_want() else 0
    except (ImportError, AttributeError, ValueError, IndexError):
        return 0


def seed_room(root=ROOT, reserve=None):
    """True while more than `reserve` (SEED_RESERVE) bytes of the store are
    free; a store whose free space cannot be read is not held back."""
    if reserve is None:
        reserve = SEED_RESERVE
    free = _free_bytes(root)
    return free is None or free > reserve


def _space_note(root):
    """What a failed seed says about the store's room: a full littlefs refuses
    `mkdir` with ENOSPC, `moy_fs._mkdir` swallows every OSError, and the first
    write into the missing folder then raises a bare ENOENT -- which names no
    cause. Free blocks of zero or less ARE the cause."""
    try:
        st = os.statvfs(root)
    except (OSError, AttributeError):
        return ""
    if st[3] <= 0:
        return "-- the store is FULL (%d of %d blocks free)" % (st[3], st[2])
    return "(%d of %d blocks free)" % (st[3], st[2])


def roster_stamp(packed):
    """The `system/seeded` text of the packed roster `packed`: each seed's
    title and version, a line each."""
    return "".join("%s %d\n" % (t, int(v)) for t, v, _b in packed)


def _read_stamp(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


def sweep_carts(root=CARTS_DIR):
    """The store opened as a console opens its own: through the one door
    (moy_seed.sweep_store: a store behind this image's format stepped, the
    bare folders of retired seeds and the image's roster taken once per
    generation, the board stamp checked), the retired seeds' own folders
    (moy_seed.drop_retired), then the shelf's record held to the carts folder
    (moy_seed.keep_record, which a console's seed runs after its scan): an
    entry whose folder the page's delete took (moy_sync_apply.c's `dc` leaves
    `installed.json` as it was) is dropped. Neither writes a line to
    `system/removed`. After recover_installs, whose stage keep_record waits
    out. Returns the folders removed; a store it cannot sweep is served as it
    is and swept on the next boot."""
    try:
        from carts_data import CARTS_Z
    except ImportError:
        CARTS_Z = None
    try:
        import moy_seed
        gone = moy_seed.sweep_store(root, CARTS_Z)
        names = os.listdir(root)
        dropped = moy_seed.drop_retired(root, names)
        moy_seed.keep_record(root, [n for n in names if n not in dropped] if dropped else names)
        gone += len(dropped)
    except Exception as exc:             # noqa: BLE001 -- the store serves regardless
        print("ZERO sweep: the store was not swept:", exc)
        return 0
    if gone:
        print("ZERO sweep: %d retired folders removed" % gone)
    return gone


def seed_carts(root=CARTS_DIR):
    """The image's baked carts seeded into the store (the consoles' rule,
    above), up to SEED_RESERVE.

    Returns the count written -- 0 on the ordinary warm boot, which is one
    listing of the store and one read of the stamp, and inflates nothing.

    Best-effort in every direction, because none of the ways this can fail may
    cost the board its job -- which is serving whatever carts it DOES have. An
    image built without a roster (the module is generated, so a hand-assembled
    tree may have none), a full filesystem, a corrupt blob: each prints one
    `ZERO seed:` line and returns, because serial is this board's only display.
    """
    try:
        from carts_data import CARTS_Z
    except ImportError:
        print("ZERO seed: no roster baked into this image")
        return 0
    try:
        import moy_seed
        import moy_store_base
        # `ticks` and not `time.ticks_ms` directly: this module is import-only
        # on the host and the host suites drive this function, where
        # MicroPython's clock does not exist. One shim, the tree's own
        # (runtime/toolkit/ticks.py), which this board already freezes for the
        # transport's blocking budgets.
        import ticks

        moy_store_base.ensure_dirs(root)
        stamp_path = _seeded_path(root)
        stamp = roster_stamp(CARTS_Z)
        same = _read_stamp(stamp_path) == stamp
        seed = moy_seed.unremoved(CARTS_Z, root)
        try:
            names = os.listdir(root)
        except OSError:
            names = []
        missing = [e for e in seed
                   if moy_store_base.cart_folder(e[0], moy_store_base.BUILTIN_NS) not in names]
        reserve = SEED_RESERVE + addon_room(root)
        if same:
            # Only the missing carts, and of them only one whose guessed room
            # is free above the reserve: a store kept near its reserve is not
            # written and taken back on every boot.
            free = _free_bytes(root)
            seed = [e for e in missing if free is None
                    or free - reserve > SEED_RATIO * len(e[2]) + SEED_FOLDER]
            if not seed:
                return 0
            # Unstamped while it writes: a cart a power cut leaves half
            # written is a folder with no manifest, which only the versions'
            # read (an unstamped store's) writes again.
            os.remove(stamp_path)
        # SAID BEFORE it starts, not only after. This runs before the radio and
        # writes the roster to the internal VFS, so on a first boot it is the
        # longest silence in the log -- and on a board with no screen a
        # silence is what a hang looks like.
        print("ZERO seed: %s from the image"
              % ("inflating %d carts" % len(missing) if missing
                 else "checking the seed carts' versions"))
        started = ticks._ticks_ms()
        written = moy_seed.seed_packed(seed, root, only_new=same,
                                       room=lambda: seed_room(root, reserve))
        elapsed = ticks._ticks_diff(ticks._ticks_ms(), started)
        _mkdir(stamp_path.rsplit("/", 1)[0])
        with open(stamp_path, "w") as f:
            f.write(stamp)
    except Exception as exc:             # noqa: BLE001 -- a partial store beats none
        print("ZERO seed: FAILED (the store may be partly seeded):", exc,
              _space_note(root))
        return 0
    if not written:
        return 0
    left = len(missing) - written
    print("ZERO seed: %d carts inflated from the image in %d ms %s%s"
          % (written, elapsed, _space_note(root),
             " -- %d left out, the store's reserve" % left if left > 0 else ""))
    return written


def recover_installs(root=CARTS_DIR):
    """An install a reset cut short (the add-on's step, `/official`'s, a cable
    install's) finished or taken away (cart_index.recover), so its stage in
    `install/` beside the carts folder holds no room the seed counts. One
    listing on a boot with nothing there."""
    try:
        import cart_index
        n = cart_index.recover(root)
    except Exception as exc:             # noqa: BLE001 -- the store serves regardless
        print("ZERO install: the stage was not cleared:", exc)
        return 0
    if n:
        print("ZERO install: %d entries an install left were finished" % n)
    return n


def _wait_ms(ms):
    """A wait a turn makes on purpose (a join's poll), which feeds the
    kernel's task watchdog while the serving loop has it armed (pump), as
    moy_net_port.c's and modmoy_store.c's ticks do: a join to a network that
    never answers, then the walk back onto a saved one, outlasts the
    watchdog's timeout. Before the loop (setup, the boot's own join) nothing
    is armed and nothing is fed."""
    if moy_kernel is not None and moy_kernel.watchdog()[0]:
        moy_kernel.feed()
    time.sleep_ms(ms)


def connect(wait_ms=15000, hostname=None):
    """Join the first known network that answers, over the kernel's WiFi
    driver, and answer to `hostname`.local. Returns the STA IP or None. The
    wait is per-network and generous for the same reason moy_ota's DIAL_MS
    is: cold association routinely outlives a short poll. The Zero is
    headless, so this blocking wait holds no frame. The list is walked
    twice: an access point that saw this board leave seconds ago (a reset
    after a flash) can refuse it for longer than one wait, and a boot that
    gives up hosts the setup AP until its next reset."""
    moy_net.wifi_on()
    st = moy_net.wifi_status()
    if st[2] and st[4]:
        moy_net.wifi_mdns(hostname or board_name())
        return st[4]
    nets = _networks()
    for net in nets + nets:
        try:
            moy_net.wifi_connect(net["ssid"],
                                 net.get("password") or net.get("key") or "")
        except OSError:
            continue
        for _ in range(wait_ms // 250):
            st = moy_net.wifi_status()
            if st[2] and st[4]:
                print("ZERO wifi: joined, at", st[4])
                if not moy_net.wifi_mdns(hostname or board_name()):
                    print("ZERO mDNS unavailable")
                return st[4]
            _wait_ms(250)
        print("ZERO wifi: no answer from a saved network")
    moy_net.wifi_disconnect()
    return None


# -- OTA on a board with no screen (#53 / #41, 2026-08-29) -------------------
#
# Every other board triggers and reports an update on its own glass: Settings ->
# UPDATE ONLINE draws a CHECKING screen, a progress bar, and the verdict of the
# last install. This board has no glass, so the SAME OtaUpdater is driven by the
# state machine below and reported as JSON on two sealed endpoints.
#
# THE DECISION, stated here because the README points at it: the TRIGGER is a
# request, not a timer. A boot-time CHECK runs (once, after the running image
# has certified itself) and its result is printed on serial and cached for
# `GET /update`; it does not install. Installing is `POST /update` from a paired
# browser -- the same act of consent that gates every other write to this board.
#
# THERE IS NO EXCEPTION, and there was one until 2026-08-29 (owner call): an
# `"ota_auto": true` in /moy/zero.json made the boot check install what it
# found. It is deleted. No other board in this tree has any auto-install
# concept -- a console board takes two deliberate human acts, opening the
# update screen in Settings and confirming -- so this was a one-board
# divergence, on the board holding the only local copy of a kid's carts,
# down a path that had never run on hardware. Nothing wrote the flag either:
# reaching it meant hand-editing a JSON file over the cable.
#
# WHERE THE REQUEST COMES FROM instead (landed 2026-08-29): the browser
# console this board serves. The browser IS this board's screen, so it is
# where "update this board" belongs, and it POSTs the same /update this file
# already gated -- now through moy_webhost, which serves the route on every
# board. On a board WITH glass that POST hands the glass back instead
# (console_webhost.ConsoleUpdate); this board is the one that genuinely needs the
# browser to display the progress, because it has no other display.
#
# HOW A HUMAN LEARNS IT HAPPENED, all three ways, none of them a UI:
#   * serial -- every transition prints a `ZERO ota:` line, and the boot line
#     names the running label.
#   * `GET /update` from a paired page -- the running version/label/channel/slot, the
#     PREVIOUS install's verdict (moy_ota.boot_check: installed, or rolled back
#     by the bootloader), and live progress.
#   * the page itself -- the board serves only the browser console add-on its
#     image names and installs that one after the confirm (make_addon), so a
#     board that updated is serving a different console the next time it is
#     opened.


class _ZeroWifi:
    """The two-method wifi service `moy_ota` asks for, over this board's own
    `connect()`.

    NOT `device_wifi.DeviceWifi`: that class is the console's WiFi FEATURE --
    scanning, saved-network management, the credentials a Settings panel
    writes -- and it reads its store through `moy_carts`' system store, which
    is not where this board keeps `/moy/wifi.json`. Everything moy_ota needs is
    `status()[0]` (is the link up) and something to call when it is not. Both
    already exist here; this is the adapter, not a second implementation.
    """

    def status(self):
        """(connected, ssid, ip) -- the shape moy_ota.wifi_online() indexes."""
        st = moy_net.wifi_status()
        if not st[2]:
            return (False, None, None)
        return (True, st[3], st[4])


class ZeroUpdate:
    """The OTA flow as a state machine driven one slice per poll iteration.

    Why a state machine and not a blocking install: `POST /update` has to
    ANSWER. A 2MB download plus a flash write is tens of seconds, and a socket
    held open across it would make every failure look identical (a browser
    timeout) whether the board died, the manifest was refused, or it worked.
    So the POST queues, returns immediately, and `GET /update` is where the
    answer lives -- which is also the only shape that can report a board that
    is about to reboot out from under the connection.

    States: idle -> checking -> {offer | cable | none | error}
                             -> downloading -> ready -> installing -> reboot

    `ready` is the pause between the two acts of consent (2026-08-29). The
    browser console this board serves runs the SHARED update screen, which asks
    once before the download and again before the flash -- so the board has to
    be able to stop in between, or the second confirm would gate nothing.

    An offer that installs by cable (the kernel's verdict, `ota.cable`: the
    C3's one app slot, or another partition table) stops at `cable`, and a
    board with no OTA slot (`ota.site()`) refuses a download or an install
    whatever is asked: its next image goes on by cable, from the install
    page its status names (`site`).
    """

    def __init__(self, updater):
        self.ota = updater
        self.state = "idle"
        self.error = None
        self.manifest = None
        # Was the fetched manifest actually OFFERED? Kept apart from `manifest`
        # because a manifest that was judged not-newer is still what the check
        # FOUND, and the screen draws "UP TO DATE" from it.
        self.offered = False
        self.staged = None         # the downloaded image, waiting for `install`
        self._channel = None       # the channel the request asked us to check
        # "nothing is published on this channel for this board yet" -- the
        # normal state of a channel before its first release. Carried
        # separately from `state` because "none" covers it AND "up to date",
        # and those are two different sentences to say to a person.
        self.nothing_published = False
        self._want = None          # queued action, applied by the next step()
        self._checked = False      # has the once-per-boot check run?
        self._reboot_in = 0        # poll iterations left before machine.reset()

    # -- the request side -----------------------------------------------------

    def request(self, action, channel=None):
        """Queue `check`, `download`, `install` or `cancel`. (ok, message).

        THREE VERBS, ONE PER ACT (2026-08-29). `install` used to mean the whole
        job -- check, download and flash off one request -- which is the one
        shape the shared update screen cannot mirror: that screen asks TWICE,
        once before the download and again before the flash, and a board that
        did both off the first tap would leave the second confirm gating
        nothing. So `download` fetches and STOPS at `ready`, and `install`
        flashes what is staged. `download` still checks first when it has to,
        which is the convenience the old chained form existed for.

        THE STATE MOVES HERE, not in step(). The WORK still happens in the poll
        loop and this still answers immediately -- but a status read landing in
        between would otherwise report the state the request has not been
        applied to yet, and a remote screen polling that reads it as an answer.

        `channel` is what the caller asked us to look at (the browser's CHANNEL
        row). None keeps the running build's own channel, which is what every
        boot check and every curl without one means.
        """
        if action not in ("check", "download", "install", "cancel"):
            return False, "action must be check, download, install or cancel"
        if action == "cancel":
            self._cancel()
            return True, "cancelled"
        if self.state in ("checking", "downloading", "installing", "reboot"):
            return False, "busy: " + self.state
        if action in ("download", "install") and self._site():
            # One app slot (the C3): its next image goes on by cable, from
            # the install page the status names (`site`).
            return False, "this board updates by cable"
        if action == "install":
            if self.state != "ready":
                return False, "nothing downloaded yet -- ask for download first"
            self._want = "install"
            self.state = "installing"
            return True, "queued"
        self._channel = channel or None
        if action == "download" and self.state == "offer":
            self._want = "download"
            self.state = "downloading"
            return True, "queued"
        self._want = "check+download" if action == "download" else "check"
        self.state = "checking"
        return True, "queued"

    def _site(self):
        site = getattr(self.ota, "site", None)
        return site() if site is not None else None

    def boot_check(self):
        """Read the previous install's verdict and say it out loud. Runs once,
        at boot, before anything is served."""
        try:
            verdict = self.ota.boot_check()
        except Exception as exc:         # noqa: BLE001
            print("ZERO ota: boot check failed:", exc)
            return None
        if verdict:
            print("ZERO ota: last update %s -- %s" % verdict)
        return verdict

    # -- the pumped side ------------------------------------------------------

    def step(self):
        """One slice. Called every poll iteration; returns True if it did work.

        The check and the manifest fetch BLOCK (a socket round trip), which is
        acceptable here and would not be on a console: this loop's only other
        duty is `host.poll()`, and a store request arriving during a 300ms
        manifest fetch is a store request served 300ms late.
        """
        if self._reboot_in:
            self._reboot_in -= 1
            if self._reboot_in == 0:
                print("ZERO ota: rebooting into the new slot")
                self.ota.reset()
            return True
        want, self._want = self._want, None
        if want in ("check", "check+download"):
            found = self._check()
            if found is None:
                self._want = want          # the link is dialled: ask next iteration
                return True
            if found and want == "check+download":
                self._begin_download()
            return True
        if want == "download":
            self._begin_download()
            return True
        if want == "install":
            self._begin_install()
            return True
        if self.state == "downloading":
            return self._download_slice()
        if self.state == "installing":
            return self._install_slice()
        return False

    def boot_check_once(self):
        """Queue the once-per-boot manifest check. It LOOKS and never installs
        -- installing takes a paired browser's request, and there is no setting
        that changes that (see the ota_auto note in this module's header).

        Deliberately called only after the running image has been CONFIRMED
        (see serve()): looking for the next firmware before the current one has
        certified itself is how a board chases a bad update round a rollback
        loop."""
        if self._checked:
            return False
        self._checked = True
        self._want = "check"
        self.state = "checking"
        return True

    # -- the phases -----------------------------------------------------------

    def _check(self):
        self.state = "checking"
        self.error = None
        self.manifest = None
        self.offered = False
        self.staged = None
        self.nothing_published = False
        m = self.ota.check_online(self._channel)
        if m is None and getattr(self.ota, "pending", False):
            return None
        if m is None:
            if self.ota.absent:
                self.state = "none"
                self.nothing_published = True
                print("ZERO ota: no build published on this channel yet")
            else:
                self.state = "error"
                self.error = self.ota.error or "check failed"
                print("ZERO ota: check failed --", self.error)
            return False
        # KEPT EITHER WAY. A manifest that was fetched and judged not-newer
        # is still what the check found, and it is what the screen draws "UP TO
        # DATE" from -- `offered` is the verdict, `manifest` is the evidence.
        self.manifest = m
        if not self.ota.offers(m, self._channel):
            self.state = "none"
            print("ZERO ota: up to date (%s)" % self.ota.version_label())
            return False
        self.offered = True
        cable = getattr(self.ota, "cable", None)
        if cable:
            # No slot to write, or another partition table: the page says it
            # installs by cable, and nothing downloads.
            self.state = "cable"
            print("ZERO ota: %s installs by cable (store %s)"
                  % (m.get("label", "?"), cable))
            return False
        self.state = "offer"
        print("ZERO ota: %s available (%s, %d bytes)"
              % (m.get("label", "?"), m.get("channel", "?"),
                 int(m.get("size", 0) or 0)))
        return True

    def _begin_download(self):
        if not self.manifest or not self.offered:
            self.state = "error"
            self.error = "nothing to install"
            return
        try:
            # The updater streams STRAIGHT INTO THE SLOT, which this board
            # needs: the whole filesystem is smaller than the image (896KB
            # against ~3.5MB), so a staged copy cannot fit on an EMPTY volume
            # and fails with OSError 28 (ENOSPC). The inactive slot is 3.5MB.
            self.ota.begin_download(self.manifest)
        except Exception as exc:         # noqa: BLE001 -- bad url / non-200
            self.state = "error"
            self.error = self.ota.error or str(exc)
            print("ZERO ota: download refused --", self.error)
            return
        self.state = "downloading"
        print("ZERO ota: downloading %d bytes" % self.ota.dl_total)

    def _download_slice(self):
        if self.ota.download_step():
            return True
        path = self.ota.download_finish()
        if path is None:
            self.state = "error"
            self.error = self.ota.error or "download failed"
            print("ZERO ota: download failed --", self.error)
            return True
        # STOP HERE. The ACTIVATION is the second act of consent and it has not
        # been given yet: the verified image sits in the INACTIVE slot until an
        # `install` request arrives, and the running slot is untouched until
        # then. This is where the browser's update screen draws its second
        # confirm, exactly as a board's does with an image found on a card.
        #
        # What the second consent gates moved with the streaming download, from
        # "write the bytes" to "point the bootloader at them" -- which is the
        # one that matters. Writing an inactive slot changes nothing a board
        # runs; set_boot is what makes the new image the next one to boot.
        self.staged = path
        self.state = "ready"
        print("ZERO ota: downloaded and verified -- waiting for install")
        return True

    def _begin_install(self):
        path = self.staged
        if not path:
            self.state = "error"
            self.error = "nothing downloaded"
            return
        if self.ota.staged_in_slot():
            # Already written and verified, page by page, as it came off the
            # wire. Nothing to flash -- the whole install is the set_boot that
            # _install_slice's finish() does, so go there with no work queued.
            self.state = "installing"
            print("ZERO ota: image already in the inactive slot -- activating")
            return
        try:
            total = self.ota.begin(path)
        except Exception as exc:         # noqa: BLE001 -- not an app image
            self.state = "error"
            self.error = str(exc)
            print("ZERO ota: image refused --", self.error)
            return
        self.state = "installing"
        print("ZERO ota: writing %d bytes into the inactive slot" % total)

    def _install_slice(self):
        # step() returns True WHILE MORE REMAINS (.claude/rules/ota.md: an
        # inverted read here writes a truncated image whose set_boot is then
        # correctly refused).
        if self.ota.step():
            return True
        if self.ota.error:
            self.state = "error"
            self.error = self.ota.error
            print("ZERO ota: install failed --", self.error)
            return True
        if not self.ota.finish():
            self.state = "error"
            self.error = self.ota.error or "set_boot failed"
            print("ZERO ota: could not point the bootloader --", self.error)
            return True
        self.state = "reboot"
        # A short grace before the reset, in poll iterations rather than a
        # sleep: it keeps serving, so the GET that asked for this can still
        # read `"state": "reboot"` and know the board is not simply gone. The
        # bootloader's rollback is the net on the other side -- the new image
        # has to confirm itself (moy_ota.confirm_when_serving) or the next
        # reset puts this one back.
        self._reboot_in = 200
        print("ZERO ota: installed -- rebooting shortly")
        return True

    def _cancel(self):
        try:
            self.ota.download_cancel()
            self.ota.cancel()
        except Exception:                # noqa: BLE001
            pass
        self.state = "idle"
        self.manifest = None
        self.offered = False
        self.staged = None
        self.error = None
        self.nothing_published = False
        self._channel = None
        self._reboot_in = 0

    # -- what a human reads ---------------------------------------------------

    def status(self):
        """This board's half of the shared /update document.

        Built through `moy_webhost.update_status`, which both backends call:
        the page reads ONE shape, and the fields that mean the same thing on
        every board (the running firmware, the previous install's verdict)
        cannot drift between them. What is this board's own is the state word,
        the progress numbers -- which come from a DIFFERENT pair of counters in
        each phase -- and `screen=False`, the hardware fact that makes this
        document the only progress report that exists here.

        The import is local because importing this module must stay free of
        everything that only works on a board (moy_webhost pulls in the socket
        transport); this runs at most once per poll answering a request.
        """
        from moy_webhost import update_status

        ota = self.ota
        offer = None
        if self.manifest:
            offer = {
                "version": self.manifest.get("version"),
                "label": self.manifest.get("label"),
                "channel": self.manifest.get("channel"),
                "size": self.manifest.get("size"),
            }
        progress = None
        if self.state in ("downloading", "ready"):
            # `ready` reports the FINISHED transfer, not a fresh zero: the
            # screen's second confirm prints how big the thing it is about to
            # install is, and that number is this one.
            progress = {"done": ota.dl_done, "total": ota.dl_total}
            if self.state == "downloading" and getattr(ota, "slow", False):
                progress["slow"] = True
        elif self.state in ("installing", "reboot"):
            progress = {"done": ota.done, "total": ota.total}
        return update_status(ota, self.state, False, error=self.error,
                             offer=offer, progress=progress,
                             absent=self.nothing_published,
                             staged=self.staged,
                             cable=getattr(ota, "cable", None) if self.state == "cable" else None)


def _frozen_or_pushed(names=("zero_host", "zero_setup", "zero_shell",
                             "moy_webhost", "moy_sync", "moy_seed")):
    """Which of the image's own modules a PUSHED copy is shadowing.

    MicroPython searches the filesystem root before `.frozen`, so a stale
    `/moy_sync.py` left over from the pre-image provisioning arrangement wins
    silently and forever. That is the same bug the web bundle has one level
    down -- storage wins, so `start()` says which copy it is serving -- and it
    is worth one line at boot for exactly the same reason.
    """
    out = []
    for name in names:
        try:
            os.stat("/" + name + ".py")
            out.append(name)
        except OSError:
            pass
    return out


def _has_password():
    try:
        with open(SYSTEM_DIR + "/password") as f:
            return f.read(6) == "$moy2$"
    except OSError:
        return False


def console_hash(password, salt=None):
    """The board's password as the system folder's `password` keeps it."""
    if salt is None:
        salt = "".join("%02x" % b for b in os.urandom(16))
    return moy_net.pw_hash(password, salt)


def is_password(password, record):
    """Whether `password` is the one the record (`$moy2$ITER$SALT$W0$L`) was
    made from: the record made again over its own salt, compared whole."""
    parts = str(record or "").strip().split("$")
    if len(parts) != 6 or not password:
        return False
    try:
        return console_hash(password, parts[3]) == "$".join(parts)
    except ValueError:
        return False


def _is_password(password):
    """Whether `password` is this board's (the setup form's record)."""
    try:
        with open(SYSTEM_DIR + "/password") as f:
            record = f.read()
    except OSError:
        return False
    return is_password(password, record)


def drop_gone(root, folders=None):
    """WHAT A CART THAT LEFT THIS STORE LEAVES BEHIND, dropped the way a
    console's removal drops it: its code's extents (#320, code_area.forget),
    its consent and its service's settings (moy_settings.h, AN APP'S
    SERVICE), and where services run here, its own stopped and its keys. `folders`
    are the ones a page's batch or Get Carts changed (None: any), and while
    each is still there nothing is walked. A cart's folder is its id and the
    extension (moy_store_base), but one from elsewhere may go by another id,
    which the services read in it (zero_svc.Services.names). An extent is
    filed under its cart's folder (a C module, moy_code_key_of) or its id (an
    app's Lua chunks, lua_code), so one whose key's first part is neither a
    folder in `root` nor one's id goes; it is found by nobody, and its
    sectors go back at the reset (moy_code.h). Answers the extents dropped."""
    try:
        names = os.listdir(root)
    except OSError:
        return 0
    if folders is not None:
        folders = [f for f in [f.rstrip("/").rsplit("/", 1)[-1] for f in folders] if f not in names]
        if not folders:
            return 0
        if SERVICES[1] is not None:
            ids = [f[:-4] for f in folders]
            if SERVICES[0] is not None:
                import app_keys             # made at such a start (SERVICE_MODULES)
                for f in folders:
                    ids.extend(SERVICES[0].names.pop(f, ()))
                for i in ids:
                    SERVICES[0].stop(i)
                    app_keys.forget(root, i)
            SERVICES[1].forget_services(ids)
    try:
        import moy_code
    except ImportError:
        return 0
    if moy_code.area() is None:
        return 0
    owners = set(names)
    owners.update(n[:-4] for n in names if n.endswith(".moy"))
    gone = 0
    for x in moy_code.entries():
        if x[3].split("/", 1)[0] not in owners:
            moy_code.drop(x[0])
            gone += 1
    return gone


def host_class():
    """The store host: the boards' own `WebHost`, whose kernel answers /gpio
    over this board's pin table. Imported here, not at the top: importing this
    module must stay free of everything that only works on the board."""
    from moy_webhost import WebHost
    return WebHost


def make_system(services=None):
    """The system root a page keeps its Settings and badges in
    (`moy_webhost.StoreSystem`), over the services' rows where this board
    runs app services, which hear the services switched there, or None
    where the store cannot be read: the page then keeps them in the tab,
    and the carts still sync."""
    try:
        from moy_webhost import StoreSystem
        return StoreSystem(CARTS_DIR, services.rows if services is not None else None,
                           keys_changed)
    except Exception as exc:             # noqa: BLE001 -- the store serves regardless
        print("ZERO settings: unavailable:", exc)
        return None


def keys_changed(keys):
    """The settings keys a page's batch changed: the services' switches to
    the services host (zero_svc), SSH's to the server (zero_shell)."""
    if SERVICES[0] is not None:
        SERVICES[0].keys_changed(keys)
    if "ssh" in keys:
        try:
            import zero_shell
        except ImportError:
            return
        if zero_shell.switched() and SERVICES[0] is not None and SERVICES[0].refused:
            # The server's memory comes back only at a boot (zero_shell's
            # THE FLOOR), and a service refused for it waits: the board
            # restarts once this batch is answered, and the page reconnects.
            print("ZERO ssh: off: restarting, so %s can start"
                  % ", ".join(sorted(SERVICES[0].refused)))
            RESTART[0] = 1


REPORT_MS = 2000                # how often the board's RAM is said again (THE REPORT)
RESTART = [0]                   # turns until a restart the SSH switch asked for, 0 none
RESTART_TURNS = 100             # ...about a second: the batch that asked is answered first


def report(services, ssh):
    """The board's RAM as the page's Settings shows it (zero_svc's THE
    REPORT): the services host's where there is one, else the SSH server's
    and the free heap alone; None where neither is."""
    if services is not None:
        return services.report(ssh)
    if ssh is None:
        return None
    try:
        import moycore
        room = moycore.svc_room()
    except (ImportError, AttributeError):
        room = None
    out = {"ram": {"ssh": (ssh[0] + 1023) >> 10}, "no": ["ssh"] if ssh[1] else []}
    if room is not None:
        out["free"] = room[0] >> 10
    return json.dumps(out)


def declares_service(m):
    """Whether manifest `m` is a Lua app naming a service entry: the test
    for making the services host at all. zero_svc.entry_of is the whole
    rule, which a malformed entry fails there, leaving an idle host."""
    if not isinstance(m, dict) or m.get("runtime") != "lua":
        return False
    got = (m.get("moybyte") or {}).get("entries")
    return isinstance(got, dict) and isinstance(got.get("service"), str)


def wants_services(carts_root):
    """Whether an installed app declares a service, read from the store's
    manifests (owner, 2026-12-08, #320: a board with none makes no services
    host, so its Python heap keeps the room zero_svc's module takes)."""
    from moy_store_base import cart_path
    try:
        names = os.listdir(carts_root)
    except OSError:
        return False
    for name in names:
        try:
            with open(cart_path(carts_root, name) + "/manifest.json") as f:
                m = json.load(f)
        except (OSError, ValueError, MemoryError):
            continue
        if declares_service(m):
            return True
    return False


def make_services():
    """The apps' services this board runs (zero_svc.Services), or None where
    this image runs none or no installed app declares one. Made at the start
    (THE HEAP'S SHAPE) or not in this boot at all: an app with a service
    installed mid-session starts it at the next boot, and runs it in the
    page until then."""
    if not wants_services(CARTS_DIR):
        return None
    try:
        import zero_svc
    except ImportError:
        return None
    for name in SERVICE_MODULES:
        try:
            __import__(name)
        except ImportError:
            pass
    return zero_svc.make(CARTS_DIR)


def merge_network(doc, ssid, password):
    """The saved-networks document with `ssid` FIRST and any old copy gone.

    First because `connect` walks the list in order and the network
    somebody just typed in is the one they are standing in; the rest are kept
    because a board set up at a friend's house should still come up at home.
    """
    nets = []
    if isinstance(doc, dict):
        nets = doc.get("networks") or []
    elif isinstance(doc, list):
        nets = doc
    keep = [n for n in nets
            if isinstance(n, dict) and n.get("ssid") and n.get("ssid") != ssid]
    return {"networks": [{"ssid": ssid, "password": password}] + keep}


class ImprovBoard:
    """What Improv over the cable asks of this board (zero_improv.Improv):
    its name and firmware, the networks it sees, a join, the saved networks
    and, while it serves, its address with the sign-in's id and claim."""

    def info(self):
        try:
            import moy_ota
            label = moy_ota.FIRMWARE_LABEL or "v%d" % moy_ota.FIRMWARE_VERSION
        except ImportError:
            label = ""
        chip = os.uname().machine.rsplit(" with ", 1)[-1]
        if chip.startswith("ESP32") and len(chip) > 5 and chip[5] != "-":
            chip = "ESP32-" + chip[5:]
        return label, chip

    def name(self):
        return board_name()

    def rename(self, raw):
        from zero_improv import zero_doc_renamed
        name = clean_name(raw)
        if not name:
            return None
        with open(ZERO_STORE, "w") as f:
            f.write(json.dumps(zero_doc_renamed(identity(), name)))
        if self.ip():
            moy_net.wifi_mdns(name)
        return name

    def scan(self):
        try:
            got = moy_net.wifi_scan()
        except OSError as e:            # Improv has no word for it: an empty list
            print("WIFI: no scan:", e)
            return []
        return [(ssid.decode() if isinstance(ssid, bytes) else ssid, rssi, auth != 0)
                for ssid, rssi, auth in got]

    def join(self, ssid, password, wait_ms=15000):
        moy_net.wifi_on()
        try:
            moy_net.wifi_connect(ssid, password)
        except OSError as e:
            print("ZERO improv: the radio refused to join", e)
            return None
        t0 = time.ticks_ms()
        for _ in range(wait_ms // 250):
            st = moy_net.wifi_status()
            if st[2] and st[4]:
                print("ZERO improv: joined, at", st[4], "in",
                      time.ticks_diff(time.ticks_ms(), t0), "ms")
                moy_net.wifi_mdns(self.name())
                return st[4]
            _wait_ms(250)
        print("ZERO improv: no answer, reason", moy_net.wifi_status()[5])
        connect(hostname=self.name())    # back onto a saved network, if one answers
        return None

    def save(self, ssid, password):
        from zero_improv import read_json
        _mkdir(ROOT)
        try:
            doc = json.dumps(merge_network(read_json(WIFI_STORE), ssid, password))
            with open(WIFI_STORE, "w") as f:
                f.write(doc)
        except OSError as e:            # joined, and not remembered: the others are kept
            print("ZERO improv: the network is not saved:", e)

    def ip(self):
        st = moy_net.wifi_status()
        return st[4] if st[2] and st[4] else None

    def address(self, fresh=False):
        return moy_net.web_auth(SYSTEM_DIR), moy_net.web_claim(fresh)


def make_wifi(name):
    """The backend of the webhost's `/wifi` (page_wifi.PageWifi), or None
    where it cannot be built: the store serves regardless."""
    def stranded():
        # Neither the new network nor the old answered: every saved one, and
        # with none the setup the next boot hosts.
        if connect(hostname=name) is None:
            import machine
            machine.reset()
    try:
        from page_wifi import PageWifi
        return PageWifi(WIFI_STORE, name, stranded=stranded)
    except Exception as exc:             # noqa: BLE001 -- the store serves regardless
        print("ZERO wifi panel: unavailable:", exc)
        return None


class Backup:
    """The backend of the webhost's `/backup` (page_backup.PageBackup): this
    board's store as one archive, made as the page takes it. None comes back
    here: a restore asks a person at the board's own screen, and there is
    none.

    Its modules are in the heap from the page's first question until its
    backup is over, and in no session without one (THE HEAP'S SHAPE, rule 3)."""

    MODULES = ("page_backup", "backup_out", "moy_backup")
    ANSWER = 2048
    ROOMY = 256 * 1024              # a heap with PSRAM behind it
    IDLE = '{"state":"idle","job":0,"restore":false}'

    def __init__(self):
        self.it = None
        self._id = 0                # the last job's, whose number no other gets

    def start(self):
        pass

    def busy(self):
        return self.it is not None

    def reply(self, method, target, body, query):
        if self.it is None:
            if method != "POST" or b'"look"' not in (body or b""):
                return (200 if method != "POST" and not query(target, "at") else 409), self.IDLE, "application/json"
            import page_backup
            self.it = page_backup.PageBackup(CARTS_DIR, piece=8192 if gc.mem_free() > self.ROOMY else 1024)
            self.it.id = self._id
        return self.it.reply(method, target, body, query)

    def step(self):
        it = self.it
        was = it.state
        did = it.step()
        if was == "looking" and it.busy() and not self._room():
            it.fail("memory")       # said now, not halfway through the file, and the board serves on
        if not it.busy() and (it.error is None or it.quiet(5000)):
            self.drop()             # over, or the page read why it failed
        return did

    def _room(self):
        """Whether the names of the store's files leave what a piece and its
        answer take."""
        try:
            return bytearray(self.ANSWER) is not None
        except MemoryError:
            return False

    def drop(self):
        it, self.it = self.it, None
        if it is not None:
            self._id = it.id
            it.drop()
            for name in self.MODULES:
                sys.modules.pop(name, None)


def make_improv():
    """Improv over the cable where the image takes it (MOY_IMPROV: the module
    `moy_improv`), else None."""
    try:
        import moy_improv
    except ImportError:
        return None
    from zero_improv import Improv
    return Improv(moy_improv, ImprovBoard(), serving=False)


def make_updater(me):
    """This board's OtaUpdater + the ZeroUpdate driving it, or (None, None).

    `with_sd` is a plain call-through: there is no card on this board, so the
    T-Deck's mount-and-drain bracket has nothing to bracket. `update_dir` is on
    the internal VFS for the same reason -- the P4 arrangement, and moy_ota
    reads the instance's directory everywhere rather than its module constant,
    so the two boards' updaters cannot look at each other's staging area.

    A failure here costs the update endpoints and NOTHING ELSE: a board that
    cannot construct an updater must still serve the kid's carts.
    """
    try:
        import moy_ota

        ota = moy_ota.OtaUpdater(lambda fn: fn(), update_dir=UPDATE_DIR)
        ota.set_wifi(_ZeroWifi(),
                     go_online=lambda: connect(hostname=board_name(me)))
        task = ZeroUpdate(ota)
        return ota, task
    except Exception as exc:             # noqa: BLE001
        print("ZERO ota: updater unavailable:", exc)
        return None, None


class _ZeroInstall:
    """The install role's server for the browser console add-on's step
    (runtime/carts/web_addon.py): this board's store, its station (always
    up while it serves, so nothing to hold), the kernel's client."""

    def __init__(self, net):
        self._net = net

    def net(self):
        return self._net

    def root(self):
        return CARTS_DIR

    def op(self, fn):
        return fn()

    def chip(self):
        return None, None

    def hold(self):
        return True

    def release(self):
        pass

    def rescan(self, folder=None):
        drop_gone(CARTS_DIR, None if folder is None else [folder])

    def removed(self, folder):
        import web_addon
        return web_addon.removal(self, folder)


def make_addon(ota):
    """The step that brings this image's release to the store once the
    image has confirmed itself: the browser console add-on that fits it (the
    page this board exists to serve), installed over one that does not fit
    and where there is none unless its owner removed it (web_addon.
    AddonStep's `absent`: a wiped store, a cable flash whose add-on step
    failed); and on a board with OTA slots
    (the XIAO) the official carts the store holds that its image does not
    carry, which the page installed (`carts`; the image's own are current by
    its seed). The C3, with no OTA slot, takes a new image by cable, and the
    flash brings its official carts (tools/board_flash.py). Where the
    console is online (console_online) the add-on is its owner's choice
    (device/zero_offline.py): none unless chosen, and every one taken off the store while
    it is not. None where the image names no release index (no updater)."""
    if ota is None:
        return None
    try:
        import web_addon
        from cart_net import CartNet
        step = web_addon.AddonStep(_ZeroInstall(CartNet(_ZeroWifi())), ota.own_index,
                                   carts=ota.available(), absent=True)
        if console_online():
            step.keep = step.absent = _offline_chosen()
        return step
    except Exception as exc:             # noqa: BLE001 -- the store serves regardless
        print("ZERO addon: unavailable:", exc)
        return None


def _offline_chosen():
    try:
        import zero_offline
    except ImportError:
        return False
    return zero_offline.chosen()


def make_official(ota, addon=None):
    """The backend of the webhost's `/official` (web_addon.OfficialCarts):
    the carts of the indexes this board reads (cart_index.load_indexes: its
    `system/sources`, else moybyte-org/carts, and this image's release's),
    which the browser console this board serves lists in its Get Carts and
    asks this board to install or remove; the board fetches over its own
    network and writes its own store, its one writer, keeping SEED_RESERVE
    free and refusing a cart that needs more. It reads the one entry it
    installs as its index streams and the members of the release asset it
    keeps by range (CartNet's `ranges`), so neither index nor cart is ever
    whole in its heap. While
    `addon`'s step brings the store to a new release it holds a request
    back. None where the image names no release index (no updater) or does
    not carry the install: the route is then absent, and the page says this
    console gets no carts. The C3 has no OTA slot but a release all the
    same, so it serves the route too."""
    if ota is None:
        return None
    try:
        import web_addon
        from cart_net import CartNet
    except ImportError as exc:           # an image without the install
        print("ZERO carts: unavailable:", exc)
        return None
    busy = None if addon is None else addon.busy
    offline = None
    if addon is not None and console_online():
        try:
            import zero_offline
            offline = zero_offline.Offline(addon, CARTS_DIR)
        except ImportError:              # an image that offers no Works offline (the C3)
            pass
    return web_addon.OfficialCarts(_ZeroInstall(CartNet(_ZeroWifi(), ranges=True)),
                                   ota.own_index,
                                   busy=busy, reserve=SEED_RESERVE,
                                   locked=_has_password, unlock=_is_password,
                                   offline=offline)


ADDON_SLICE_MS = 40                     # the add-on's install per loop iteration


# What a Zero's root answers while it has no browser console (moy_page_say):
# the board fetches it by itself, or its owner removed it, and the root links
# the way back. A Zero has no other face, so a removal there is undone from
# the page's own address: the link (moy_page.h's MOY_PAGE_ASK) is counted,
# and the next turn drops the record and fetches the console.
PAGE_FETCHING = ("This board is fetching its browser console from its release. "
                 "Reload this page in a minute.")
PAGE_REMOVED = "The browser console was removed from this board."
_PAGE = [None, 0]                       # the removal the root last said, the asks seen


def tend_addon(addon, official):
    """The serving loop's turn of `addon` (make_addon's step), once the
    image has confirmed itself: a slice of a running step, or a start where
    the store wants one and `official` (make_official's) is idle. The page is
    this board's whole use, so an add-on that does not fit, or is not there
    and was not removed, is asked for again while it serves (the step's
    back-off apart), and a removed one when the root's link asks for it
    (`way_back`). The first turn takes the add-ons that do not fit off the
    store where the one that fits is there (`AddonStep.tidy`). True while
    the step runs."""
    if addon is None:
        return False
    if addon.phase is not None:
        return addon.tick(ADDON_SLICE_MS)
    if official is not None and official.busy():
        return False
    if addon.tidy():
        return True
    if not console_online():
        way_back(addon)
    return addon.start(retry=True)


def way_back(addon):
    """While the page is absent: what the root says (PAGE_FETCHING, or
    PAGE_REMOVED with the link), and the link followed restores the
    console (`AddonStep.restore`)."""
    try:
        import moy_net
        import web_addon
    except ImportError:
        return
    say = getattr(moy_net, "page_say", None)
    if say is None or web_addon.page_state() != web_addon.STATE_ABSENT:
        return
    removed = addon.removed()
    if removed != _PAGE[0]:
        _PAGE[0] = removed
        say(PAGE_REMOVED if removed else PAGE_FETCHING, 1 if removed else 0)
    asked = moy_net.page_asked()
    if asked != _PAGE[1]:
        _PAGE[1] = asked
        if removed:
            print("ZERO addon: the page asked for the browser console again")
            addon.restore()
            _PAGE[0] = None


# THE HEAP'S SHAPE. A Zero without PSRAM (the C3) has one Python heap of
# 66 KB, made whole at boot and never grown; this host's own modules and
# objects hold about two thirds of it for good, and what a request works in
# is the rest. Three rules keep that rest in one run, and
# tests/test_zero_heap.py holds each of them on a host (#319); a fourth is
# the C side's:
#
#   1. WHAT LIVES FOR GOOD IS MADE FIRST. `start` makes every module, object
#      and kernel block the host keeps, in one order, before its loop turns
#      once. LASTING and BUILT_IN are every module a running host can
#      import: a module first imported by a request is a few KB made for
#      good in the middle of that request's work.
#   2. THE HEAP COLLECTS EVERY GC_STEP BYTES, from start's first line. Left
#      to collect only when it runs out, the heap fills with garbage to its
#      top, and whatever a request keeps -- an answer held for the next
#      poll, a new state -- is made up there, where it stays and cuts the
#      free run in two. With the step, nothing that lasts is ever made more
#      than GC_STEP above what is live.
#   3. A REQUEST LEAVES WHAT IT FOUND. What a session caches is bounded and
#      given back when the session's asks stop (page_wifi's networks, the
#      system receiver's parts, an install's buffers and listing).
#   4. A SMALL BLOCK MADE LATE HAS A LANDING. The C side's heap keeps the
#      same rule 1, but one maker it cannot hold to it is the WiFi driver,
#      which makes a key's block at each group-key rekey the access point
#      chooses to send. The start's last step cuts the landing at the foot of
#      the internal heap's free run (moy_kernel.landing, moy_kmem.h's THE
#      LANDING), where such a block lands instead of splitting the run.
LASTING = ("cart_index", "cart_unpack", "moy_seed", "moy_store_base",
           "web_addon", "moy_sync", "moy_webhost", "moy_ota", "ticks", "page_wifi",
           "ssh_service", "zero_shell", "cart_net", "zero_improv", "moy_docs",
           "zero_svc", "app_keys", "zero_offline", "zero_button")
# The apps' services' modules: in LASTING, but imported by make_services, at
# the start where an installed app declares a service and not at all in a
# boot where none does (a request never imports them).
SERVICE_MODULES = ("zero_svc", "app_keys")
# The built-in modules those import inside a function. One costs no code,
# but its first import takes a slot of sys.modules, and that table grows by
# a block made wherever the heap then stands.
BUILT_IN = ("binascii", "deflate", "esp32", "gc", "hashlib", "io", "json", "machine",
            "moy_http", "moy_improv", "moy_kernel", "moy_net", "moy_sh", "moy_spine", "moy_ufiles", "struct",
            "moy_web", "os", "time", "zlib", "moycore", "moy_app", "moy_evq", "moy_log",
            "moy_code")
# The letters a store's names are made of. The VM keeps each one a loop over a
# name hands out, in a table that grows as sys.modules does.
LETTERS = "abcdefghijklmnopqrstuvwxyz0123456789_-."
GC_STEP = 2048


def lasting():
    """Rule 1's modules and the kernel's own late blocks, those this build
    has: LASTING imported (SERVICE_MODULES aside: make_services'), and the
    release keys decoded (the kernel decodes them at the first signature it
    checks, and keeps them). And sys.modules with room for the modules a
    backup loads and drops (Backup.MODULES), so that it never grows for them.
    And the VM's names of LETTERS."""
    for _ in LETTERS:
        pass
    for name in LASTING + BUILT_IN:
        if name in SERVICE_MODULES:
            continue
        try:
            __import__(name)
        except ImportError:
            pass
    for name in Backup.MODULES:
        sys.modules.setdefault(name, None)
    for name in Backup.MODULES:
        if sys.modules[name] is None:
            del sys.modules[name]
    keys = getattr(moy_net, "ota_keys", None)
    if keys is not None:
        keys()


def start():
    """Bring the store host up: everything it keeps, made in one order
    (THE HEAP'S SHAPE). Answers the loop's one turn, a function, or None
    where the setup form ended with no network."""
    if hasattr(gc, "threshold"):
        gc.threshold(GC_STEP)
    lasting()
    _mkdir(ROOT)
    _mkdir(CARTS_DIR)
    # BEFORE the radio, on purpose: seeding is local, and a board that cannot
    # find a network still ends up with a store -- it goes on to host the setup
    # AP, and the first page served after that form is answered has carts behind
    # it rather than an empty shelf.
    recover_installs(CARTS_DIR)
    sweep_carts(CARTS_DIR)
    seed_carts(CARTS_DIR)
    gc.collect()
    improv = make_improv()
    if improv is not None:
        moy_net.web_cable(1)         # the hello tells a page this board pairs by cable
    me = identity()
    name = board_name(me)
    # The apps' services (zero_svc), made before the radio: the setup AP
    # runs them too, since a service's devices (Moy Mesh's LoRa) are not the
    # station's, and a base station keeps listening while nobody has set the
    # network up.
    services = SERVICES[0] = make_services()
    import zero_button
    button = zero_button.make_trigger()
    ip = connect(hostname=name)
    if ip is None:
        # NO WAY IN: host the setup AP instead of printing and giving up. A
        # filled-in form resets the board, and a board nobody fills in stays
        # reachable until someone does; Improv over the cable is the one way
        # back here, with the network it joined.
        print("ZERO no wifi -- hosting the setup AP")
        import zero_setup
        if services is not None:
            services.boot()
        def _setup_turn():
            if services is not None:
                services.turn()
            if button is not None and button.poll():
                zero_button.enter(None)
        ip = zero_setup.run(WIFI_STORE, ZERO_STORE, SYSTEM_DIR, improv=improv,
                            turn=_setup_turn)
        if ip is None:
            return None
        # The form is over, and nothing a serving host does needs its module.
        zero_setup = None
        sys.modules.pop("zero_setup", None)
        me = identity()
        name = board_name(me)
    _mkdir(SYSTEM_DIR)
    gc.collect()
    SERVICES[1] = make_system(services)
    host = host_class()(CARTS_DIR, auth=SYSTEM_DIR, system=SERVICES[1],
                        on_sync=lambda folders: drop_gone(CARTS_DIR, folders))
    ota, task = make_updater(me)
    addon = make_addon(ota)
    official = make_official(ota, addon)
    host.update = task
    host.official = official
    host.wifi = make_wifi(name)
    host.backup = Backup()
    if task is not None:
        # BEFORE the first poll: the marker names the slot the last install
        # pointed the bootloader at, and reading it is how a rollback stops
        # being silent. It is also the one thing a human plugging in a cable
        # after an unattended update wants to see first.
        task.boot_check()
    host.start(ip)
    # The terminal over SSH (zero_shell): the server where a password is set
    # and its switch is on, its sessions' hops served by this loop's
    # `tail()`. Before the services: a system feature the person switched on
    # comes first, and a service it leaves no room for is refused for memory
    # and told to the page, whose Settings, Running in the background, is where its person
    # chooses (owner, 2026-12-09).
    try:
        import zero_shell
        zero_shell.start(CARTS_DIR, name, host, services.rows if services is not None else None)
        tail = zero_shell.tail
        if services is not None:
            services.on_freed = zero_shell.retry
    except Exception as exc:             # noqa: BLE001 -- the store serves regardless
        print("ZERO ssh: unavailable:", exc)
        zero_shell = tail = None
    # The apps' services that start with the board (zero_svc), before the
    # serving line a cable's reader waits for: their windows reach them over
    # the host's live socket.
    if services is not None:
        services.boot()
    if improv is not None:
        improv.serving = True
        improv.finish()              # a join from the setup AP, answered now it serves
    # THE MARK (native/moy_kernel/moy_kmem.h): the start ends here, so what
    # the kernel's allocator makes from now on is a session's; its table is
    # the start's last lasting block, made before the landing is cut.
    mark = getattr(moy_kernel, "kmem_mark", None)
    if mark is not None:
        mark()
    # Rule 4: everything the start keeps is made, so the landing is cut now.
    landing = getattr(moy_kernel, "landing", None)
    if landing is not None:
        landing()
    # Built by `url()` rather than reassembled here: that is the one body that
    # knows a port is spelled only when it is not 80. A browser pairs with the
    # password the setup form set; with none, only the browser the cable's
    # Improv claim reaches can set one (zero_improv), so the line says so.
    has_pw = _has_password()
    print("ZERO serving %s  (mDNS %s.local)%s"
          % (host.url(), name,
             "" if has_pw else "  [no password: the first browser Improv's claim "
                               "sends sets one (os.moybyte.com/console/), or the "
                               "setup form, or provision.sh --password]"))
    if ota is not None:
        print("ZERO firmware %s (%s, %s)"
              % (ota.version_label(), ota.channel(), ota.slot()))
    shadowed = _frozen_or_pushed()
    if shadowed:
        # Loud, because it is invisible otherwise and it inverts what the image
        # guarantees: these modules are running from /, not from this build.
        print("ZERO NOTE: pushed copies are SHADOWING the image for:",
              ", ".join(shadowed))
    import ticks
    said = [None, ticks._ticks_ms()]

    def tell():
        # THE REPORT, said to the live socket's page when it changes.
        if ticks._ticks_diff(ticks._ticks_ms(), said[1]) < REPORT_MS:
            return
        said[1] = ticks._ticks_ms()
        text = report(services, zero_shell.ram() if zero_shell is not None else None)
        if text is not None and text != said[0] and hasattr(moy_net, "live_report"):
            said[0] = text
            moy_net.live_report(text)

    def turn():
        # The console boards poll between frames; this board HAS no frames, so
        # its loop is this and a short sleep.
        if button is not None and button.poll():
            zero_button.enter(host)
        host.poll()
        if services is not None:
            services.turn()
        if improv is not None:
            improv.poll()
        if tail is not None:
            tail()
        tell()
        if RESTART[0]:
            RESTART[0] += 1
            if RESTART[0] > RESTART_TURNS:
                import machine
                machine.reset()
        if task is not None:
            # THE ROLLBACK CONFIRM, on the only evidence this board has: the
            # host is up and the loop is still going round. `serving` is the
            # headless stand-in for "something reached the glass" -- see
            # moy_ota.confirm_when_serving, and note that an image whose host
            # never comes up never confirms, which is exactly the image the
            # bootloader should take back.
            if ota is not None and not ota.confirmed:
                if ota.confirm_when_serving(host.serving):
                    print("ZERO ota: this image confirmed itself -- rollback "
                          "cancelled")
                    # Only NOW go looking for the next one. A board that checks
                    # for firmware before certifying its own can chase a bad
                    # image round a rollback loop forever.
                    task.boot_check_once()
        if ota is not None and ota.confirmed:
            # ...and only now install the browser console add-on this image
            # fits: an image the bootloader takes back never touched the
            # add-on its predecessor serves.
            tend_addon(addon, official)
        # ...and `task.step()` is NOT called here: `WebHost.poll()` pumps the
        # injected update backend, which is the one place every board's does
        # its slice. A second call here would double this board's install rate
        # for no reason and put the two boards' pumps in different files again.

    return turn


_TURN = [None]                          # the turn `start` made, for `pump`
SERVICES = [None, None]                 # what `start` made: the apps' services (zero_svc), the settings served (make_system)


def pump():
    """The loop over the turn `start` made: a turn, then 10 ms, which keeps a
    page load snappy while the board idles at about zero. Ctrl-C drops to
    the REPL (which is how provision.sh and mpremote get the board back),
    and `pump()` there takes the loop up again on the heap as it stood,
    which is how the on-glass suite reads a serving board's heap between
    two rounds (tests/glass/test_web.py's `look`).

    A turn that raises is said on the serial line and the loop goes on, so
    one failed turn (a MemoryError on the C3's one heap) never leaves the
    board at the REPL, neither serving nor resetting. The same error again
    is said once a second, not every turn.

    Each turn feeds the kernel's task watchdog (native/moy_kernel/moy_wd.c),
    as a console's frame does: a turn that never ends panics the board into
    a crash record and a restart (the timeout is the board's sdkconfig.board).
    The loop's end, Ctrl-C included, stops the feed, so the REPL is never
    watched."""
    turn = _TURN[0]
    said = [None, 0]
    kernel = moy_kernel
    try:
        while turn is not None:
            if kernel is not None:
                kernel.feed()
            try:
                turn()
            except Exception as exc:     # noqa: BLE001 -- the next turn retries
                _turn_failed(exc, said)
            time.sleep_ms(10)
    finally:
        if kernel is not None:
            kernel.rest()


def _turn_failed(exc, said):
    """`exc` said, unless `said` (the last line and when) said it under a
    second ago; a MemoryError collects first, so the next turn has the heap
    back."""
    if isinstance(exc, MemoryError):
        gc.collect()
    line = "ZERO turn ERR %s: %s" % (type(exc).__name__, exc)
    now = time.ticks_ms()
    if line != said[0] or time.ticks_diff(now, said[1]) >= 1000:
        print(line)
        said[0], said[1] = line, now


def serve():
    """The store host, started and pumped forever."""
    _TURN[0] = start()
    pump()
