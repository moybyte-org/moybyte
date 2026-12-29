"""The companion C6's updater (the P4s), beside the board's own in
device/moy_ota.py, whose OtaUpdater fetches and judges the manifest and
streams the C6's image (`SINK_C6`). Staged where a board has the radio
(`wire_links.c6_updater_class` finds it), so a board without one makes none
of it."""

try:
    import moy_net
except ImportError:              # a host tool
    moy_net = None

from moy_ota import SINK_C6


def speaks_of(version):
    """What an installer whose version string is `version` reads, as
    moy_ota.h's moy_installer_speaks_of: CARD 1, NET 2, the ESP-Hosted
    major in bits 8-15."""
    v = str(version or "")
    if not v.startswith("moyinst1"):
        return 0
    got = (1 if " card" in v else 0) | (2 if " net" in v else 0)
    if " hosted=" in v:
        try:
            got |= (int(v.split(" hosted=", 1)[1].split(".")[0]) & 0xff) << 8
        except ValueError:
            pass
    return got


def installer_skew(speaks, hosted):
    """Why a C6 image built on ESP-Hosted `hosted` (the manifest's "2.12.12")
    is not offered where the installer reads `speaks` (moy_ota.h's
    MOY_INSTALLER_HOSTED: the major of the ESP-Hosted host it carries), or
    None. A slave of another major leaves an installer that installs over
    the network without one; a release that moves the major updates the
    installer first (native/moy_installer/README.md, the C6 on a P4)."""
    have = (speaks >> 8) & 0xff
    if not have:
        return None
    try:
        major = int(str(hosted or "").split(".")[0])
    except ValueError:
        major = 0
    if major != have:
        return ("radio image on ESP-Hosted %s; the installer speaks %d"
                % (hosted or "?", have))
    return None


class C6Updater:
    """The companion C6's firmware (the P4s), pumped by the same screen:
    check -> download, streamed into the radio's own inactive slot as it
    arrives -> commit, which ends the radio's OTA and restarts it. The
    manifest is the board's own (OtaUpdater.check_online fetched and judged
    it); the `c6` block carries its own signature (`c6_sig`, tools/ota_sign.py's
    canonical_c6), required exactly when the manifest's was. An image whose
    ESP-Hosted major the installed installer does not speak is offered only
    where the manifest's installer block speaks it, and that installer is
    written first (OtaUpdater.begin_download). After the commit the console
    reboots: its WiFi and BLE hold state against the old radio."""

    def __init__(self, updater):
        self.updater = updater
        self.error = None
        self.offer = None               # the manifest's c6 block, when newer
        self.installed = None           # what the radio said it runs at the check
        self.installer = None           # the installer block written before the image
        self.fl_done = 0
        self.fl_total = 0

    def shim_version(self):
        """What the radio says it runs, or None (a stock slave, an old shim,
        a transport that is down)."""
        return moy_net.ota_c6_version()

    def check(self, channel=None):
        """"offer" (self.offer set), "uptodate", "nopublish", "error", or
        "pending" while the link is dialled (the screen asks again next frame)."""
        self.error = None
        self.offer = None
        self.installer = None
        u = self.updater
        if u is None:
            self.error = "no updater"
            return "error"
        m = u.check_online(channel)
        if m is None and getattr(u, "pending", False):
            return "pending"
        if m is None:
            if getattr(u, "absent", False):
                return "nopublish"
            self.error = u.error or "no manifest"
            return "error"
        c6 = m.get("c6")
        if not c6:
            return "nopublish"
        why = moy_net.ota_judge_c6(u._manifest_text,
                                   u._require_signature(u.from_card), u.keys())
        if why:
            self.error = why
            return "error"
        try:
            want = int(c6.get("version") or 0)
        except (TypeError, ValueError):
            self.error = "bad c6 version"
            return "error"
        self.installed = self.shim_version()
        if self.installed is not None and self.installed >= want:
            return "uptodate"
        why = installer_skew(u.installer(), c6.get("hosted"))
        if why:
            blk = u.installer_offer(m)
            if blk is None or installer_skew(speaks_of(blk.get("speaks")), c6.get("hosted")):
                self.error = why
                return "error"
            self.installer = blk
        self.offer = c6
        return "offer"

    def begin_download(self):
        self.updater.begin_download(self.offer, sink=SINK_C6, installer=self.installer)

    def download_step(self):
        return self.updater.download_step()

    def download_finish(self):
        path = self.updater.download_finish()
        if path is None:
            self.error = self.updater.error or "verify failed"
        return path

    def download_cancel(self):
        self.updater.download_cancel()

    @property
    def dl_done(self):
        return self.updater.dl_done if self.updater else 0

    @property
    def dl_total(self):
        return self.updater.dl_total if self.updater else 0

    @property
    def slow(self):
        return bool(self.updater and self.updater.slow)

    # The image went into the radio as it arrived: "flashing" is the commit.
    def begin_flash(self, path):
        self.error = None
        self.fl_total = self.fl_done = self.updater.dl_done

    def flash_step(self):
        return False

    def finish_flash(self):
        return True

    def activate(self):
        """End the radio's OTA and restart it into the verified image."""
        if moy_net.ota_c6_commit():
            return True
        self.error = moy_net.ota_state()[6] or "c6 activate failed"
        return False

    def cancel(self):
        self.download_cancel()
