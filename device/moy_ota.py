# Map (grep -n a name to jump there):
#   poll_online                      report the link, dialling saved credentials first; never waits
#   OtaUpdater                       the Settings screens' updater, over the kernel's
#   OtaUpdater.begin_download        the stream's sink: the inactive slot, the card, or the installer's fetch
#   OtaUpdater.installer_offer       the installer image a one-slot board writes first
#   OtaUpdater.finish                the next boot's: the slot, or the installer (one slot)
#   verify_sig                       does a signature sign the payload (the reference)
"""The firmware's identity and the updater's Python face.

The updater is the kernel's (native/moy_net/moy_ota.c, docs/history/kernel_survival_2026-10.md
section 6.3): the streaming HTTP(S) client with redirects, the manifest's
signature under the keys below, the stream into the inactive app slot or the
companion C6, and the image checked whole before anything can boot it. What
stays here is what a screen drives: `OtaUpdater` keeps the surface
`runtime/system/update_ui.py`, the webhost's `/update` and the Zero's `ZeroUpdate`
pump a step per frame, the boot verdict and the confirm (`moy_ota_health`),
the card's `ota.json` override and the pending marker -- the store's, read
under the board's store gate (`with_sd`).

A board with two slots ping-pongs between ota_0 and ota_1 and the bootloader
rolls a never-confirmed image back, so a failed or half-written update cannot
brick a board; the two consents are the download (into an INACTIVE slot, which
changes nothing a board runs) and `finish()`, which makes it the next boot's.
A board with one slot and the installer (#385, native/moy_installer) keeps the
same two consents: the download stages the image and its manifest on the card
(or, with no card, stages nothing, the installer fetching it), and `finish()`
makes the installer the next boot's ("Restart to install"); the installer
writes the slot and boots it, and an image that fails comes back to it.
"""

from moy_ota_health import INSTALLER, SlotHealth

try:
    import moy_net
except ImportError:              # a host tool reading the identity or verify_sig
    moy_net = None

UPDATE_DIR = "/sd/update"    # the T-Deck default; a board with no SD passes its own

# How long poll_online() lets a dial run. `connect()` returning False does not
# mean the association failed: on the P4 (2026-08-02, saved network, cold
# reset) connect() gave up at 4s and the link came up 1.5s later, because the
# radio is a separate C6 over SDIO. An association through a C6 can fail four
# or five attempts before the driver's retry lands it (native/moy_net/
# moy_wifi.c's backoff), which the Guition P4 measured past 20 s (#58). A
# polled dial holds no frame, so the budget outlasts the backoff's fifth
# retry.
DIAL_MS = 30000

# What the kernel's updater says when the network's gate refused a request
# (moy_net.h's MOY_NET_ENET, THE NETWORK'S GATE): the station's link held no
# address when the request opened. Python's "online" (`poll_online`) reads the
# same link, so a refusal after it answered True is a link that went in
# between -- seen right after a boot, where a retry seconds later worked
# (#354). The check and the download each dial and poll the link again ONCE
# on it (`OtaUpdater._relink`) instead of failing.
NET_REFUSED = "net error 101"


def keep_alive():
    """Feed the kernel's task watchdog when the frame loop has armed it: a
    wait that holds the frame on purpose (a connect's poll, a dev channel's
    round trip), unfed past the timeout, resets the board. Unarmed, it is
    left alone -- the first feed would subscribe the task."""
    try:
        import moy_kernel
        if moy_kernel.watchdog()[0]:
            moy_kernel.feed()
    except Exception:  # noqa: BLE001 -- a build without the kernel's watchdog
        pass


def poll_online(online, autoconnect, since):
    """The link, dialling saved credentials first, for a caller that asks
    again next frame and never waits: `(True, None)` with the link up;
    `(None, since)` while the dial runs -- `since` None dials now
    (`autoconnect`, best-effort: a radio that raises may still be
    associating) and starts the budget; `(False, None)` once DIAL_MS of it
    passed. `online()` answers "is the link up" and `autoconnect()` dials --
    both zero-argument, so each caller keeps its own idea of a radio."""
    if online():
        return True, None
    import time
    if since is None:
        if autoconnect is not None:
            try:
                autoconnect()
            except Exception:  # noqa: BLE001 -- the budget decides
                pass
        return None, time.ticks_ms()
    if time.ticks_diff(time.ticks_ms(), since) < DIAL_MS:
        return None, since
    return False, None


# Which board this image is for. An OTA payload is an APP PARTITION image, so it
# is board-specific in the strongest possible way -- handing a P4 an Xtensa S3
# build would write a valid-looking image that cannot boot. The manifest URL
# therefore carries the board (latest-<board>.json), and this is stamped by
# build.sh alongside the channel.
BOARD = "tdeck"
# A board's name as a reader knows it (About, neofetch's Board), by its OTA id.
BOARD_NAMES = {"tdeck": "T-Deck Plus", "p4": "Waveshare P4 7″", "guition_s3": "Guition 3.5″",
               "guition_p4": "Guition P4 10″", "elecrow_p4": "Elecrow P4 10″",
               "xiao_zero": "XIAO ESP32-S3", "c3_zero": "ESP32-C3 Zero",
               "cores3": "M5Stack CoreS3 SE"}

# Released-build identity (mirrors cart versioning). The online check offers an update
# when the manifest is for a DIFFERENT channel than the running build (a deliberate
# stable<->unstable switch -- so a kid can opt into beta and always drop back) OR
# advertises a higher "version" within the SAME channel.
#   FIRMWARE_VERSION -- monotonic build number, bumped per stable release. `make release`
#       (tools/release.py) owns it: the merge of dev into master IS the release, so the
#       bump rides that merge rather than whichever commit happened to land last.
#       Unstable (beta) builds ignore it and stamp the build epoch: the commit's
#       time (tools/esp32_build_lib.sh, moybyte_build_epoch), so a beta of a later
#       commit reads as newer than the last for anyone on the beta channel and one
#       commit built twice stamps the same.
#   FIRMWARE_CHANNEL -- "stable" (master) or "unstable" (dev/beta). The build STAMPS this
#       (and the version) via a generated `_ota_build` module from MOYBYTE_OTA_CHANNEL, so
#       the committed default stays "stable" and the channel is a build choice -- clean
#       across merges, not a per-branch source edit.
FIRMWARE_VERSION = 5            # v5: native tri/sspr/tline kernels on device (#167); manifests declare canvas as the moy-1 string; PICO-8 Lua porter consolidated into moy-spec
#   FIRMWARE_NAME -- what a HUMAN calls this release ("0.6"), and the only version anyone
#       outside the code ever reads: the update screen, the manifest label, the git tag.
#       Deliberately separate from FIRMWARE_VERSION above, which exists solely so the
#       device can order two builds with `>` -- it is signed as an int, and betas stamp a
#       build epoch into it, so it can never carry a dotted name. `make release NAME=0.7`
#       sets this; MAJOR.MINOR, with a third component only when a release is purely a fix.
FIRMWARE_NAME = "0.8"
FIRMWARE_CHANNEL = "stable"
FIRMWARE_LABEL = None
#   FIRMWARE_DEV -- a DEV BUILD: one built with no channel chosen
#       (MOYBYTE_OTA_CHANNEL unset: a worktree's, a board pass's), which no
#       release publishes. Its OTA follows its channel stamp as any image's
#       does; its own index is the dev channel's (DEV_INDEX), never a
#       release's, whose official carts are that release's tree's.
FIRMWARE_DEV = False
try:
    import _ota_build                                    # written by build.sh (gitignored)
    FIRMWARE_CHANNEL = getattr(_ota_build, "CHANNEL", FIRMWARE_CHANNEL) or FIRMWARE_CHANNEL
    FIRMWARE_VERSION = int(getattr(_ota_build, "VERSION", FIRMWARE_VERSION))
    FIRMWARE_LABEL = getattr(_ota_build, "LABEL", None) or FIRMWARE_LABEL
    BOARD = getattr(_ota_build, "BOARD", BOARD) or BOARD
    FIRMWARE_DEV = getattr(_ota_build, "DEV", False) is True
except Exception:
    pass

OWN_INDEX = "carts-%s.json"      # tools/web_pack.py's INDEX_NAME, beside the manifest
# The dev channel's index: dev's official carts, signed with the release key,
# which the dev site's deploy publishes (tools/site_local.sh, web_pack.dev_index)
# and a dev build and the dev site's player read as their own.
DEV_INDEX = "https://os.moybyte.com/dev/official/" + OWN_INDEX
# The site whose install page puts an image on by cable: a board with no OTA
# slot (the C3 Zero) is sent there for every next one (OtaUpdater.site).
SITE = "https://os.moybyte.com/"
OTA_CFG_NAME = "ota.json"        # <update_dir>/ota.json -> {"channels": {"stable": url, ...}}

# Where each channel lives when the card says nothing. The two branches publish
# one rolling release each (.claude/skills/release/SKILL.md), served by
# os.moybyte.com out of R2 (tools/release_store.py), `latest-<board>.json`
# beside the app image on both. An <update_dir>/ota.json
# still WINS, which is how a LAN test against `make ota-publish-unstable` +
# `make ota-serve` overrides these. PER BOARD, because an OTA payload is an
# app-partition image: a board handed another's writes a valid image that
# cannot boot.
_RELEASES = "https://os.moybyte.com/releases"
DEFAULT_CHANNEL_RELEASES = {
    "stable": _RELEASES + "/firmware-latest",
    "unstable": _RELEASES + "/firmware-beta",
}


def _index_beside(url):
    """The release index published beside the manifest at `url`, or None."""
    if not url or "/" not in url:
        return None
    return url.rsplit("/", 1)[0] + "/" + OWN_INDEX % BOARD


def default_manifest_url(channel, board=None):
    base = DEFAULT_CHANNEL_RELEASES.get(channel)
    return base and (base + "/latest-%s.json" % (board or BOARD))

# -- manifest signing (the anti-MITM measure) --------------------------------
#
# The updater's TLS verifies no certificate (MOY_HTTPC_SIGNED,
# native/moy_net/moy_ota.h), so anyone who can answer for os.moybyte.com on the
# kid's network can serve any bytes they like, and the manifest's sha256 cannot
# help when the same attacker writes the manifest. So a manifest from the BAKED
# urls must carry a signature by a key whose public half is here: RSA-2048,
# SHA-256, PKCS#1 v1.5 over the canonical text tools/ota_sign.py defines. The
# board verifies in C (native/moy_net/moy_ota.c, whose KEYS_HEX mirrors this
# tuple; tests/test_ota_signing.py holds the two to each other); `verify_sig`
# below is the same arithmetic in Python, for the host's tools and the wasm
# tier's module signatures.
#
# A TUPLE, not one key, so a compromised key can be rotated by publishing an
# image trusted by the old key and signed by the new one. Empty = unsigned
# builds; see _require_signature.
OTA_PUBLIC_KEYS = (
    (
        'cde3f291071ec24c5c24af208757caf7d06a7f70a42c35435586d3a4d6b20c70'
        'e0f5dadb9b4405eae83e1d86f1410b730d8f59dba0eba47159e6ac60b91c13e9'
        '83da56f5867f8540242bcdb0b9f5c2b9b5bafd1959dddefe7cf42ec75ad92140'
        'fb18eaee715e22eb80754b45f3d4848ed06e8d8d49652da0c3239afced318c69'
        '50b6e55639970340353f32354d4f2537486c89f8129a0553c0c18391be95f73e'
        'e30c0c98decf20ad04abd7c7b74b68bc102502bf9b98f07d22b8fe459ebf2580'
        '2abf721b362b96000eeb8056e8308d45d1d5346cec1434992af3c80abce02366'
        '1aaddd9580585a52a27906314d5d0f71177487a9089e63cf77a79b40b328ec19',
        65537),
)            # ((modulus_hex, exponent), ...) -- see `make ota-keygen`

OTA_SCHEME = "moybyte-ota-v2"    # v2 added `board`: tools/ota_sign.canonical
# What `download_finish` returns: the bytes are in the sink, not in a file.
SLOT_STAGED = "<slot>"
C6_STAGED = "<c6>"
DL_CHUNK = 16384                 # bytes streamed into the sink per painted frame
INSTALL_CHUNK = 32768            # a copied image's bytes per painted frame
IMAGE_MAGIC = 0xE9               # an ESP32 app image's first byte

# moy_net's sinks and phases (native/moy_net/moy_ota.h).
# A manifest's image that installs by cable (check_online's `cable`): the
# board has no OTA slot and its store is kept, or the image needs another
# partition table (its `layout`, tools/ota_layout.py) and the store starts
# fresh (owner, 2026-12-04). moy_ota.h's MOY_OTA_CABLE and MOY_OTA_FRESH.
CABLE_KEEP = "keep"
CABLE_FRESH = "fresh"
SINK_SLOT = 1
SINK_C6 = 2
SINK_FILE = 3
SINK_INSTALLER = 4
_VERIFIED = 2
# THE INSTALLER (moy_ota.h, #385): a board with one app slot updates through
# the installer in its factory partition. What `download_finish` returns there:
# the image waits for it, staged on the card (CARD_BIN, its manifest CARD_JSON
# written last, so a manifest on the card always names a whole image), or for
# the installer to fetch itself where it speaks the network and no card is in.
INSTALLER_STAGED = "<installer>"
INSTALLER_WRITING = "<installer-partition>"
INSTALLER_CARD = 1
INSTALLER_NET = 2
CARD_BIN = "/sd/update/new.bin"
CARD_JSON = "/sd/update/new.json"
AGENT = "moybyte-ota"


class OtaUpdater(SlotHealth):
    """Firmware into the inactive app slot, a step per frame: streamed off the
    wire, or from an image copied into `update_dir`. The kernel holds the
    transfer; this holds what the screen reads.

    `with_sd(fn)` runs fn() inside the board's store session (on the T-Deck:
    the card on the live single-bus path, the panel DMA drained first): every
    read of `update_dir` -- the copied image, ota.json, the pending marker --
    goes through it.
    """

    def __init__(self, with_sd, wifi=None, go_online=None, update_dir=None):
        SlotHealth.__init__(self, with_sd, update_dir or UPDATE_DIR)
        self._wifi = wifi         # the wifi service; None -> no online update
        self._go_online = go_online  # callable: best-effort connect from saved creds
        self._f = None            # a copied image, open across steps
        self._buf = None          # a copied image's slice, made by its first step()
        self.path = None          # the image being installed, or a *_STAGED marker
        self.error = None         # the last failure (what the screen shows)
        self.absent = False       # the channel has nothing for this board yet
        self.cable = None         # CABLE_KEEP / CABLE_FRESH: the last manifest installs by cable
        self.mends = False        # the installer's partition holds none: the manifest's is written first
        self.from_card = False    # where the last manifest url came from
        self._manifest_text = None
        self.joining = False      # the link is being dialled; check_online asks again
        self._dialled = None      # ticks_ms of that dial (poll_online's `since`)
        self._url = None          # the manifest url of the last check (offer_index)
        self._fetch = None        # the manifest text the installer is to fetch, or None
        self._then = None         # (manifest, sink) to download once the installer is written
        self._inst_failed = False  # the installer's write failed: the update stops there
        self._relinked = False    # this check or download dialled again once already
        self._again = None        # the download's start, run again once the link is back
        self.trial = None         # moy_ota_trial.Trial, on a board with an installer

    @property
    def pending(self):
        """A check that has not answered yet: its link is still being dialled."""
        return self.joining

    def set_wifi(self, wifi, go_online=None):
        self._wifi = wifi
        if go_online is not None:
            self._go_online = go_online

    # -- capability, identity, progress -------------------------------------

    def available(self):
        """True when this build has OTA partitions (running slot ota_0/ota_1)."""
        try:
            return self._running_label() in ("ota_0", "ota_1")
        except Exception:
            return False

    def site(self):
        """Where a board with no OTA slot gets every next image, by cable:
        the site (`SITE`), whose install page has the board's update image;
        None where an update goes on over the air. A fact of the board, where
        `cable` is the verdict on the last manifest checked."""
        return None if self.available() else SITE

    def version(self):
        return FIRMWARE_VERSION

    def board(self):
        return BOARD

    def channel(self):
        return FIRMWARE_CHANNEL

    def version_label(self):
        """The stamped label, else the release name, else the raw counter."""
        return FIRMWARE_LABEL or FIRMWARE_NAME or ("v%d" % FIRMWARE_VERSION)

    def offers(self, manifest, channel=None):
        """Offer a manifest for a DIFFERENT channel (a switch, including a
        deliberate beta->stable downgrade) or a newer version within this one."""
        try:
            mver = int(manifest.get("version", 0) or 0)
        except Exception:
            mver = 0
        mch = manifest.get("channel") or channel or FIRMWARE_CHANNEL
        if mch != FIRMWARE_CHANNEL:
            return True
        return mver > FIRMWARE_VERSION

    def online_available(self):
        return self.available() and self._wifi is not None

    def _state(self):
        return moy_net.ota_state()

    @property
    def dl_done(self):
        return self._state()[2]

    @property
    def dl_total(self):
        return self._state()[3]

    @property
    def slow(self):
        """The download waits for its connection, or opens it again."""
        return bool(self._state()[7])

    @property
    def done(self):
        return self._state()[4]

    @property
    def total(self):
        return self._state()[5]

    def _failed(self, fallback):
        self.error = self._state()[6] or fallback
        _log(self.error)
        return None

    # -- did the last update take? --------------------------------------------

    def _arm_pending(self, slot):
        """Record, just before the reboot, which slot the bootloader was pointed
        at, so the next boot can say whether the update took or was rolled back
        (a silent rollback reads to a kid as "the update did nothing")."""
        rec = {"slot": slot, "version": self.version(),
               "channel": self.channel(), "label": self.version_label()}

        def _w():
            import json
            import os

            # Every level: on a board whose store is the card, the internal
            # volume a cable flash formatted has no /moy yet.
            path = ""
            for part in self.update_dir.strip("/").split("/"):
                path += "/" + part
                try:
                    os.mkdir(path)
                except OSError:
                    pass
            f = open(self._pending_path(), "w")
            try:
                f.write(json.dumps(rec))
            finally:
                f.close()

        try:
            self._with_sd(_w)
            return True
        except Exception as exc:
            _log("could not record the pending update:", _short(exc))
            return False

    # -- a copied image --------------------------------------------------------

    def find_bin(self):
        """The biggest *.bin under update_dir, as (path, size), or None."""
        def _scan():
            import os

            try:
                names = os.listdir(self.update_dir)
            except OSError:
                return None
            best = None
            for name in names:
                if not name.lower().endswith(".bin"):
                    continue
                p = self.update_dir + "/" + name
                try:
                    size = os.stat(p)[6]
                except OSError:
                    continue
                if best is None or size > best[1]:
                    best = (p, size)
            return best

        try:
            return self._with_sd(_scan)
        except Exception as exc:
            self.error = _short(exc)
            return None

    def begin(self, path):
        """Open a copied image and the slot. Returns its size; raises on an
        empty, oversized or non-app image."""
        import os

        self.error = None
        self.path = path

        def _open():
            size = os.stat(path)[6]
            f = open(path, "rb")
            return f, size

        f, size = self._with_sd(_open)
        try:
            moy_net.ota_slot_begin(size)
        except Exception:
            f.close()
            raise
        self._f = f
        return size

    def step(self, max_bytes=INSTALL_CHUNK):
        """Write the next slice of a copied image. True while more remains,
        False once it is whole (then finish()) or on a failure (error set)."""
        f = self._f
        if f is None:
            return False
        # Made at the first step, not with the updater: a board that never
        # installs from a copy (the C3 Zero has no slot to install into)
        # never pays INSTALL_CHUNK of its heap for it.
        if self._buf is None:
            self._buf = bytearray(INSTALL_CHUNK)
        mv = memoryview(self._buf)[:max_bytes]
        try:
            n = self._with_sd(lambda: f.readinto(mv))
        except Exception as exc:
            self.error = _store_short(exc)
            self.cancel()
            return False
        if n and not moy_net.ota_slot_write(mv[:n]):
            self._close_file()
            self._failed("Couldn't save the update.")
            return False
        if n == max_bytes:
            return True
        self._close_file()
        if not moy_net.ota_slot_close():
            self._failed("image refused")
        return False

    def finish(self):
        """Make the verified slot the next boot's, and record which slot, so the
        next boot can tell whether the image now running is the one installed.
        Where an installer installs it, the installer is the next boot's,
        handed the manifest to fetch when nothing is on the card."""
        if self.path == INSTALLER_STAGED:
            if not self.staged_in_slot():
                self._failed("nothing verified to install")
                return False
            try:
                moy_net.ota_installer_boot(self._fetch)
            except OSError as exc:
                self._failed("installer: %s" % _short(exc))
                return False
            self._arm_pending(INSTALLER)
            return True
        slot = moy_net.ota_activate()
        if slot is None:
            self._failed("set_boot failed")
            return False
        self._arm_pending(slot)
        return True

    def cancel(self):
        self._close_file()
        self._then = None
        self._again = None
        self.joining = False
        self._dialled = None
        moy_net.ota_cancel()

    def reset(self):
        import machine

        machine.reset()

    def _close_file(self):
        f = self._f
        self._f = None
        if f is not None:
            try:
                self._with_sd(f.close)
            except Exception:
                pass

    # -- the online update: manifest, then a stream into the slot ----------

    def manifest_url(self, channel=None):
        """The manifest URL for `channel`: update_dir/ota.json if it names one,
        else the baked release for this board. Schema: {"channels": {"stable":
        url, "unstable": url}}. The card WINS so a LAN host stays a one-file
        override."""
        return self._manifest_source(channel)[0]

    def own_index(self):
        """The index this console's release publishes beside its manifest,
        `carts-<board>.json`, which lists the release's official carts and
        the browser console add-on for each page this board's images name
        (runtime/carts/web_addon.py; tools/web_pack.py writes it). Beside the
        card's manifest when the card names one, so a LAN mirror serves it as
        it serves the payload; on a dev build (FIRMWARE_DEV) the dev
        channel's, DEV_INDEX."""
        url, from_card = self._manifest_source()
        if FIRMWARE_DEV and not from_card:
            return DEV_INDEX % BOARD
        return _index_beside(url)

    def offer_index(self):
        """The index beside the manifest check_online last read: the offered
        image's release's, which lists the add-on its page fits. After a
        channel switch, and on a dev build, that is another release than the
        running image's (own_index)."""
        return _index_beside(self._url)

    def _manifest_source(self, channel=None):
        """(url, from_card): where the url came from decides whether an
        unsigned manifest is acceptable (_require_signature)."""
        def _read():
            try:
                import json

                with open(self.update_dir + "/" + OTA_CFG_NAME) as f:
                    cfg = json.load(f)
                chans = cfg.get("channels")
                if not chans:
                    return None
                if channel and chans.get(channel):
                    return chans.get(channel)
                return (chans.get(FIRMWARE_CHANNEL)
                        or chans.get("stable")
                        or next(iter(chans.values()), None))
            except Exception:
                return None
        try:
            url = self._with_sd(_read)
        except Exception:
            url = None
        if url:
            return url, True
        return default_manifest_url(channel or FIRMWARE_CHANNEL), False

    def _require_signature(self, from_card):
        """Whether an unsigned manifest is refused: one from the BAKED urls must
        be signed; one the owner pointed at by writing ota.json to the card
        need not be (a physical act of consent, and the LAN dev loop). A
        signature that IS present is checked either way. With no keys baked,
        nothing can be verified, and nothing is required."""
        return bool(OTA_PUBLIC_KEYS) and not from_card

    def keys(self):
        """The keys a block's signature is judged under: the image's."""
        return OTA_PUBLIC_KEYS

    def wifi_online(self):
        if self._wifi is None:
            return False
        try:
            return bool(self._wifi.status()[0])
        except Exception:
            return False

    def poll_online(self):
        """The link polled (`poll_online`): True up, None while the saved
        network is dialled (the first call dials), False once DIAL_MS passed."""
        up, self._dialled = poll_online(self.wifi_online, self._go_online,
                                        self._dialled)
        return up

    def check_online(self, channel=None):
        """The channel's manifest, fetched and judged by the kernel (the board
        it names, then its signature), as a dict; None with `error` set, or
        with `absent` when the channel has nothing for this board yet, or
        with `joining` (`pending`) while the link is dialled -- the screen
        asks again next frame, so the wait holds no frame. The manifest's
        fetch blocks, once, behind CHECKING... A manifest whose image installs
        by cable comes back with `cable` set (CABLE_KEEP, CABLE_FRESH):
        whether it is an offer is still offers()' call, and an offer is then
        a notice that says so, never a download."""
        if not self.joining:
            self.error = None
            self.absent = False
            self.cable = None
            self.mends = False
            self._manifest_text = None
            self._relinked = False
            url, from_card = self._manifest_source(channel)
            self.from_card = from_card
            self._url = url
            _log("check channel=%r running=%s/%s url=%s%s" % (
                channel, FIRMWARE_CHANNEL, FIRMWARE_VERSION, url,
                " (from card)" if from_card else ""))
            if not url:
                self.error = "no manifest url"
                return None
        up = self.poll_online()
        self.joining = up is None
        if self.joining:
            return None
        if not up:
            self.error = "wifi offline"
            return None
        rc, text = moy_net.ota_check(self._url, BOARD,
                                     self._require_signature(self.from_card))
        if rc == 1:
            _log("no manifest published on this channel for", BOARD)
            self.absent = True
            return None
        cable = CABLE_KEEP if rc == 2 else CABLE_FRESH if rc == 3 else None
        if rc != 0 and cable is None and self._relink(text):
            self.joining = True
            return None
        if rc != 0 and cable is None:
            self.error = text or "no manifest"
            _log("manifest refused:", self.error)
            return None
        self.cable = cable
        self.mends = rc == 0 and not self.installer() and moy_net.ota_installer_room() > 0
        import json

        try:
            m = json.loads(text)
        except Exception as exc:
            self.error = _short(exc)
            return None
        self._manifest_text = text
        _log("manifest: version=%r channel=%r size=%r%s" % (
            m.get("version"), m.get("channel"), m.get("size"),
            " (installs by cable, store %s)" % self.cable if self.cable else ""))
        return m

    def _relink(self, why):
        """True when `why` is the network's gate refusing a request
        (NET_REFUSED) and this check or download has not dialled again yet:
        the link is dialled and polled again from the next call."""
        if why != NET_REFUSED or self._relinked:
            return False
        self._relinked = True
        self._dialled = None
        _log("the link went before the request; dialling it again")
        return True

    def installer(self):
        """What the board's installer reads (INSTALLER_CARD | INSTALLER_NET,
        and the ESP-Hosted major its host speaks in bits 8-15), 0 where the
        board updates into a second slot."""
        return moy_net.ota_installer()

    def _card_in(self):
        """Whether the card holds the store, where an image is staged."""
        try:
            import card_store
        except ImportError:
            # A board whose card shares the panel's bus (device/bus_store.py)
            # aims the update directory at the card only where the card
            # took the store; a board with no card at all, at its flash.
            return self.update_dir == UPDATE_DIR
        return card_store.STATUS == "mounted"

    def installer_offer(self, manifest):
        """The checked manifest's `installer` block when this board's
        installer partition is to be written with it first (moy_ota.h's THE
        INSTALLER'S UPDATE): the board has the partition (one that holds no
        installer is mended by it), the block judges under the manifest's
        policy, and the partition does not already hold that image. Else
        None."""
        blk = manifest.get("installer") if manifest else None
        if not blk or not self._manifest_text or not moy_net.ota_installer_room():
            return None
        why = moy_net.ota_judge_installer(self._manifest_text,
                                          self._require_signature(self.from_card),
                                          self.keys())
        if why:
            _log("installer block refused:", why)
            return None
        try:
            size = int(blk.get("size") or 0)
        except (TypeError, ValueError):
            return None
        if moy_net.ota_installer_current(size, (blk.get("sha256") or "").lower()):
            return None
        return blk

    def store_bytes(self, manifest):
        """The bytes the manifest's image takes in the store while it waits
        for its install: its size where the installer reads it from the card
        the store is on, else 0 (the slot, or the installer fetching it)."""
        if (self.installer() or self.mends) and self._card_in():
            return int(manifest.get("size") or 0)
        return 0

    def begin_download(self, manifest, sink=SINK_SLOT, installer=None):
        """Open the stream and the sink for the manifest's image (the inactive
        slot, or the C6 for its block; on a board with an installer the card,
        or nothing where the installer fetches it). An `installer` block (for
        the slot, installer_offer's) is written into the installer's
        partition first, and the image after it. Raises with the reason."""
        self.error = None
        self._fetch = None
        self._then = None
        self._inst_failed = False
        self._relinked = False
        self._again = None
        if installer is None and sink == SINK_SLOT:
            installer = self.installer_offer(manifest)
        self._start(manifest, sink, installer)

    def _start(self, manifest, sink, installer):
        if installer:
            _log("the installer first:", installer.get("speaks"))
            try:
                moy_net.ota_dl_installer(installer.get("url") or "",
                                         int(installer.get("size") or 0),
                                         (installer.get("sha256") or "").lower(),
                                         installer.get("speaks") or "")
            except (ValueError, OSError, TypeError) as exc:
                if self._wait_link(exc, lambda: self._start(manifest, sink, installer)):
                    return
                self.error = "installer: %s" % _short(exc)
                raise ValueError(self.error)
            self._then = (manifest, sink)
            self.path = INSTALLER_WRITING
            return
        self._begin_image(manifest, sink)

    def _begin_image(self, manifest, sink):
        url = manifest.get("url")
        if not url:
            raise ValueError("manifest has no url")
        size = int(manifest.get("size", 0) or 0)
        sha = (manifest.get("sha256") or "").lower()
        speaks = self.installer() if sink == SINK_SLOT else 0
        if speaks and not self._card_in():
            if not speaks & INSTALLER_NET or not self._manifest_text:
                self.error = "needs a card"
                raise ValueError(self.error)
            _log("the installer fetches", url)
            self._fetch = self._manifest_text
            self.path = INSTALLER_STAGED
            return
        _log("download", url)
        try:
            if speaks:
                self._with_sd(_card_ready)
                moy_net.ota_dl_file(url, size, sha, CARD_BIN)
            else:
                moy_net.ota_dl_begin(url, size, sha, sink)
        except (ValueError, OSError) as exc:
            if self._wait_link(exc, lambda: self._begin_image(manifest, sink)):
                return
            self.error = _short(exc)
            raise ValueError(self.error)
        self.path = (C6_STAGED if sink == SINK_C6 else INSTALLER_STAGED if speaks
                     else SLOT_STAGED)

    def _wait_link(self, exc, again):
        """The download's start refused by the network's gate: `again` runs
        from download_step once the link polls up (`_relink`). True when it
        will."""
        if not self._relink(_short(exc)):
            return False
        self._again = again
        return True

    def _await_link(self):
        up = self.poll_online()
        if up is None:
            return True
        again, self._again = self._again, None
        if not up:
            self.error = "wifi offline"
            return False
        try:
            again()
        except ValueError:          # the start's own error, set
            self._inst_failed = True
            return False
        return True

    def download_step(self, max_bytes=DL_CHUNK):
        """One slice off the wire into the sink: True while more remains (a
        start the network's gate refused waits here for the link first)."""
        if self._again is not None:
            return self._await_link()
        if self._then is not None:
            return self._installer_step(max_bytes)
        if self._fetch is not None or self._inst_failed:
            return False
        k = moy_net.ota_dl_step(max_bytes)
        if k < 0:
            self._failed("download failed")
        return k > 0

    def _installer_step(self, max_bytes):
        """The installer's image a slice at a time, then closed (its size,
        sha256, image and version string checked) and the update's own
        image begun."""
        k = moy_net.ota_dl_step(max_bytes)
        if k > 0:
            return True
        if k < 0 or not moy_net.ota_dl_finish():
            self._then = None
            self._inst_failed = True
            self._failed("the installer did not write")
            self.error = "installer: %s" % self.error
            return False
        manifest, sink = self._then
        self._then = None
        self.mends = False
        _log("installer written:", moy_net.ota_installer())
        try:
            self._begin_image(manifest, sink)
        except ValueError:
            self._inst_failed = True
            return False
        return True

    def download_finish(self):
        """The size and sha256 checked: the staged marker, or None with error.
        An image staged on the card has its manifest written beside it."""
        if self._inst_failed:
            return None
        if self._fetch is not None:
            return self.path
        if not moy_net.ota_dl_finish():
            return self._failed("verify failed")
        st = self._state()
        _log("download verified bytes=%d" % st[2])
        if self.path == INSTALLER_STAGED:
            text = self._manifest_text
            try:
                self._with_sd(lambda: _card_write(CARD_JSON, text))
            except OSError as exc:
                self._with_sd(lambda: _card_clear(CARD_BIN))
                return self._failed(_store_short(exc))
        return self.path

    def staged_in_slot(self):
        """True when the image is ready to boot into: verified in the slot, or
        waiting for the installer."""
        if self.path == INSTALLER_STAGED:
            return self._fetch is not None or self._state()[0] == _VERIFIED
        st = self._state()
        return st[0] == _VERIFIED and st[1] == SINK_SLOT

    def download_cancel(self):
        self._then = None
        self._again = None
        moy_net.ota_cancel()


def _card_clear(path):
    import os

    try:
        os.remove(path)
    except OSError:
        pass


def _card_ready():
    """The card's update folder made, and the manifest of any image staged
    before taken off first: the installer reads a manifest only beside a whole
    image."""
    import os

    try:
        os.mkdir(CARD_JSON.rsplit("/", 1)[0])
    except OSError:
        pass
    _card_clear(CARD_JSON)


def _card_write(path, text):
    with open(path, "w") as f:
        f.write(text)


def _short(exc):
    # An OSError's str() is often the bare errno; prefix the class name.
    s = str(exc)
    cls = exc.__class__.__name__
    if not s:
        s = cls
    elif cls in ("OSError", "ValueError") and s[:1].isdigit():
        s = "%s %s" % (cls, s)
    return s[:48]


ENOSPC = 28
NO_ROOM = "Not enough room for it."
NO_WRITE = "Couldn't save the update."


def _store_short(exc):
    """What the screen says when reading or writing the image fails."""
    if not isinstance(exc, OSError):
        return _short(exc)
    code = getattr(exc, "errno", None)
    if code is None and exc.args:
        code = exc.args[0]
    return NO_ROOM if code == ENOSPC else NO_WRITE


def _log(*a):
    try:
        print("Moybyte OTA:", *a)
    except Exception:
        pass


def verify_sig(payload, sig, keys=None):
    """True when `sig` (hex) validly signs `payload` under a baked key: the
    whole PKCS#1 v1.5 block rebuilt and compared, never a padding parser. The
    kernel's moy_ota_verify on a board; rsa_check's arithmetic where there is
    none."""
    if keys is None and moy_net is not None and hasattr(moy_net, "ota_verify"):
        return bool(sig) and moy_net.ota_verify(payload, sig)
    keys = OTA_PUBLIC_KEYS if keys is None else keys
    if not sig or not keys:
        return False
    import hashlib
    from rsa_check import verify_digest

    return verify_digest(hashlib.sha256(payload).digest(), sig, keys)
