"""The updater on the host: `device/moy_ota.py`'s face over the kernel's
updater and client (native/moy_net/moy_ota.c), run through
runtime/host/net_binding.py against a scripted HTTP server on 127.0.0.1
(tests/ota_http.py) and the host's slot (moy_net_port.c: memory the tests read
back, checked at close by its first byte).

What has its own net and is not repeated here: the signature and its policy
(`tests/test_ota_signing.py`), the confirm and the pending marker's lifetime
(`tests/test_ota_health.py`).

WHAT STAYS DEVICE-ONLY: the flash write and its erase, `esp_image_verify`'s
walk of the segment table, the bootloader and its rollback, TLS (the host's
connection is plain TCP and refuses https), the C6's slave OTA, and the store
gate on a board whose card shares the panel's bus. The board suites and the
on-glass gates of docs/history/kernel_survival_2026-10.md section 6.9 own those.
"""

import ctypes
import hashlib
import json
import sys
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from ota_http import Server  # noqa: E402
from test_ota_signing import TEST_KEYS, _test_sig, ota_sign, sign_with_test_key  # noqa: E402
import moy_ota_health  # noqa: E402  (the health half: its thresholds and marker)
import moy_ota_c6  # noqa: E402
from ui_said import said  # noqa: E402
from update_screen import press  # noqa: E402
from runtime import net_binding as nb  # noqa: E402


@pytest.fixture(autouse=True)
def _moy_net(monkeypatch):
    """`import moy_net` reaches the host's face, as a board's reaches the usermod."""
    monkeypatch.setitem(sys.modules, "moy_net", nb)


def _fresh():
    """A private copy of the module per test: several tests write its globals."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "moy_ota_unit", ROOT / "device" / "moy_ota.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def app_image(payload=0, magic=0xE9):
    """Bytes the host's slot takes for an app image: the magic byte first."""
    return bytes([magic]) + bytes((i * 7 + 3) & 0xFF for i in range(payload))


class _Esp32:
    """`esp32`'s Partition, for the health half: the running slot's label and
    the rollback confirm."""

    def __init__(self, running="ota_0"):
        self.marked = 0
        self.mark_error = None
        esp = self

        class _Running:
            def info(self):
                return (0, 0x10, 0x20000, 4 << 20, running, False)

        class Partition:
            RUNNING = "RUNNING"

            def __new__(cls, which):
                return _Running()

            @staticmethod
            def mark_app_valid_cancel_rollback():
                if esp.mark_error is not None:
                    raise esp.mark_error
                esp.marked += 1

        self.Partition = Partition


class _Card:
    """The injected `with_sd`: counts sessions, can fail."""

    def __init__(self):
        self.sessions = 0
        self.fail = None

    def __call__(self, fn):
        if self.fail is not None:
            raise self.fail
        self.sessions += 1
        return fn()


def _install_esp32(monkeypatch, esp):
    mod = types.ModuleType("esp32")
    mod.Partition = esp.Partition
    monkeypatch.setitem(sys.modules, "esp32", mod)
    return mod


def _install_machine(monkeypatch):
    mod = types.ModuleType("machine")
    mod.resets = []
    mod.reset = lambda: mod.resets.append(1)
    monkeypatch.setitem(sys.modules, "machine", mod)
    return mod


def _fake_time(ticks=False, sleep_ms=True):
    """`time`, fast. Unknown names fall through to the real module so anything
    else importing `time` while this is installed still works."""
    import time as real_time

    m = types.ModuleType("time")
    m.slept = []
    if ticks:
        m.now = 1000
        m.ticks_ms = lambda: m.now
        m.ticks_diff = lambda a, b: a - b
    if sleep_ms:
        def _sleep_ms(ms):
            m.slept.append(ms)
            if ticks:
                m.now += ms
        m.sleep_ms = _sleep_ms

    def _sleep(sec):
        m.slept.append(int(sec * 1000))
    m.sleep = _sleep
    hidden = set()
    if not ticks:
        hidden |= {"ticks_ms", "ticks_diff"}
    if not sleep_ms:
        hidden.add("sleep_ms")

    def __getattr__(name):
        if name in hidden:
            raise AttributeError(name)
        return getattr(real_time, name)
    m.__getattr__ = __getattr__
    return m


@pytest.fixture
def board(tmp_path, monkeypatch):
    """An updater over the kernel's updater, with a fake esp32 for the health
    half, a real staging directory and a card that counts its sessions."""
    nb.ota_cancel()
    nb._slot_reset()
    nb._trust(None)
    mod = _fresh()
    card = _Card()
    esp = _Esp32()
    _install_esp32(monkeypatch, esp)
    d = tmp_path / "update"
    d.mkdir()
    u = mod.OtaUpdater(card, update_dir=str(d))
    yield types.SimpleNamespace(mod=mod, u=u, esp=esp, card=card, dir=d)
    nb.ota_cancel()
    nb.net_vm_stop()
    nb._trust(None)
    nb._c6(enabled=False)


def _staged(board, payload=9000, name="firmware.bin", magic=0xE9):
    blob = app_image(payload, magic)
    p = board.dir / name
    p.write_bytes(blob)
    return str(p), blob


def _run_install(u):
    """update_ui's own drive: `more = u.step()` until it says nothing is left."""
    steps = 0
    while u.step():
        steps += 1
        assert steps < 10000, "the install never terminated"
    return steps


def _manifest(m, blob, url, **kw):
    out = dict(board=m.BOARD, channel="stable", version=m.FIRMWARE_VERSION + 1,
               size=len(blob), sha256=hashlib.sha256(blob).hexdigest(), url=url)
    out.update(kw)
    return out


# == a copied image ==============================================================

def test_step_says_true_while_more_remains_and_false_at_the_end(board):
    path, blob = _staged(board, payload=100000)
    assert board.u.begin(path) == len(blob)
    assert board.u.step() is True
    more = 1 + _run_install(board.u)
    assert more == len(blob) // board.mod.INSTALL_CHUNK
    assert board.u.staged_in_slot() is True
    assert nb._slot()[0] == blob


def test_an_image_that_is_an_exact_multiple_of_the_chunk(board):
    path, blob = _staged(board, payload=board.mod.INSTALL_CHUNK * 2 - 1)
    board.u.begin(path)
    _run_install(board.u)
    assert board.u.staged_in_slot() is True
    assert nb._slot()[0] == blob


def test_the_copied_image_installs_by_activating_and_records_the_slot(board):
    path, blob = _staged(board)
    board.u.begin(path)
    _run_install(board.u)
    assert board.u.finish() is True
    assert nb._slot()[1] == "ota_1"
    rec = json.loads(Path(board.u._pending_path()).read_text(encoding="utf-8"))
    assert rec["slot"] == "ota_1"
    assert board.u.staged_in_slot() is False, "activated twice is not a state"


def test_each_slice_is_read_in_its_own_card_session(board):
    path, _blob = _staged(board, payload=board.mod.INSTALL_CHUNK * 3)
    board.u.begin(path)
    before = board.card.sessions
    _run_install(board.u)
    assert board.card.sessions - before >= 4


def test_a_step_before_begin_reports_nothing_left_to_do(board):
    assert board.u.step() is False
    assert board.u.error is None


def test_a_failed_read_cancels_the_install_and_names_the_error(board):
    path, _blob = _staged(board)
    board.u.begin(path)
    board.card.fail = OSError(5)
    assert board.u.step() is False
    assert board.u.error == board.mod.NO_WRITE
    assert board.u.staged_in_slot() is False
    assert board.u.finish() is False


def test_begin_refuses_an_image_bigger_than_the_slot(board):
    nb._slot_reset(cap=64 * 1024)
    path, _blob = _staged(board, payload=200 * 1024)
    with pytest.raises(ValueError, match=r"image 200K > slot 64K"):
        board.u.begin(path)
    assert board.u._f is None


def test_begin_refuses_an_empty_image(board):
    p = board.dir / "empty.bin"
    p.write_bytes(b"")
    with pytest.raises(ValueError, match="empty image"):
        board.u.begin(str(p))


def test_a_file_that_is_not_an_app_image_is_refused_at_its_first_byte(board):
    path, _blob = _staged(board, magic=0x00)
    board.u.begin(path)
    assert board.u.step() is False
    assert board.u.error == "not an app image"
    assert board.u.finish() is False
    assert nb._slot()[1] == ""


def test_cancel_releases_the_file_and_leaves_nothing_to_activate(board):
    path, _blob = _staged(board, payload=100000)
    board.u.begin(path)
    board.u.step()
    f = board.u._f
    board.u.cancel()
    assert board.u._f is None and f.closed
    assert board.u.finish() is False
    assert nb._slot()[1] == ""


def test_finish_with_nothing_verified_reports_failure(board):
    assert board.u.finish() is False
    assert board.u.error == "nothing verified to install"


def test_find_bin_picks_the_biggest_image_in_the_staging_directory(board):
    """The Phase-2 path: a kid drags a .bin onto the card. Biggest wins, which
    is how a complete image beats the half-copied one beside it."""
    (board.dir / "small.bin").write_bytes(b"\xe9" + b"\x00" * 100)
    (board.dir / "big.bin").write_bytes(b"\xe9" + b"\x00" * 5000)
    assert board.u.find_bin() == (str(board.dir / "big.bin"), 5001)


def test_find_bin_ignores_everything_that_is_not_an_image(board):
    """`ota.json` and `pending.json` live in this directory, and so does
    whatever else the owner put on the card."""
    (board.dir / "ota.json").write_text("{}", encoding="utf-8")
    (board.dir / "notes.txt").write_bytes(b"x" * 99999)
    (board.dir / "fw.BIN").write_bytes(b"\xe9" + b"\x00" * 10)
    assert board.u.find_bin() == (str(board.dir / "fw.BIN"), 11)


def test_find_bin_on_an_empty_or_missing_directory(board, tmp_path):
    """A board that has never been updated has no staging directory, which is
    the ORDINARY state -- so it must read as "nothing to install", never as an
    error the update screen puts in front of the kid."""
    assert board.u.find_bin() is None
    board.u.update_dir = str(tmp_path / "never-made")
    assert board.u.find_bin() is None
    assert board.u.error is None


def test_find_bin_skips_an_entry_it_cannot_stat(board):
    """A torn directory entry. One unreadable name must not hide the good
    image beside it, and must not raise on the path a kid reaches by tapping
    UPDATE FW.

    (A DIRECTORY named `*.bin` is a different case and is NOT skipped -- it
    stats fine, so it can win on size and be handed to `begin`, which fails at
    `open()` and surfaces as an error on the update screen. Recorded rather
    than asserted: the behaviour is confusing, not dangerous.)"""
    (board.dir / "gone.bin").symlink_to(board.dir / "nothing-here")
    (board.dir / "real.bin").write_bytes(b"\xe9" + b"\x00" * 40)
    assert board.u.find_bin() == (str(board.dir / "real.bin"), 41)


def test_find_bin_reports_a_card_that_will_not_mount(board):
    board.card.fail = OSError(5)
    assert board.u.find_bin() is None
    assert board.u.error == "OSError 5"


# -- teardown verbs ------------------------------------------------------------


def test_reset_reboots_the_board(board, monkeypatch):
    machine = _install_machine(monkeypatch)
    board.u.reset()
    assert machine.resets == [1]


# == capability and identity ===================================================


# == capability and identity ===================================================

def test_an_ota_build_names_the_slot_it_is_running(board):
    assert board.u.available() is True
    assert board.u.slot() == "ota_0"


def test_a_legacy_factory_build_has_nowhere_to_write(board, monkeypatch):
    """One app partition means no second slot, so the console hides the row
    rather than offering an update that would overwrite the running image."""
    esp = _Esp32(running="factory")
    _install_esp32(monkeypatch, esp)
    assert board.u.available() is False
    assert board.u.slot() == "factory"


def test_a_board_with_no_esp32_declines_instead_of_raising(board, monkeypatch):
    """The host imports this module (these tests do). Every esp32 touch is
    swallowed, so the shared console simply never shows the row."""
    monkeypatch.setitem(sys.modules, "esp32", None)
    assert board.u.available() is False
    assert board.u.slot() == "?"
    assert board.u.online_available() is False


def test_mark_valid_cancels_the_pending_rollback(board):
    assert board.u.mark_valid() is True
    assert board.esp.marked == 1


def test_mark_valid_swallows_a_board_that_cannot(board):
    """Already-valid, or not an OTA build at all. Neither is a failure worth
    stopping a boot for."""
    board.esp.mark_error = OSError("ESP_ERR_INVALID_STATE")
    assert board.u.mark_valid() is False


def test_a_factory_image_is_not_asked_to_confirm(board, monkeypatch):
    """One app slot (the C3 Zero) has no rollback to cancel, and ESP-IDF logs
    an error for being asked, so the confirm does not ask."""
    esp = _Esp32(running="factory")
    _install_esp32(monkeypatch, esp)
    assert board.u.mark_valid() is False
    assert esp.marked == 0


def test_the_online_row_needs_both_a_slot_and_a_radio(board):
    assert board.u.online_available() is False        # no wifi injected
    board.u.set_wifi(object())
    assert board.u.online_available() is True


def test_set_wifi_keeps_the_existing_autoconnect_unless_told(board):
    """`go_online=None` is "leave it alone", not "clear it" -- a board that
    re-injects its radio must not silently lose the saved-credentials dial."""
    dial = lambda: None                                # noqa: E731
    board.u.set_wifi(object(), dial)
    board.u.set_wifi(object())
    assert board.u._go_online is dial
    board.u.set_wifi(object(), lambda: "other")
    assert board.u._go_online is not dial


def test_the_version_label_prefers_the_stamped_one(board):
    m = board.mod
    assert board.u.version_label() == m.FIRMWARE_NAME
    m.FIRMWARE_LABEL = "beta 2026-08-29"
    assert board.u.version_label() == "beta 2026-08-29"
    m.FIRMWARE_LABEL = None
    m.FIRMWARE_NAME = None
    assert board.u.version_label() == "v%d" % m.FIRMWARE_VERSION
    assert board.u.version() == m.FIRMWARE_VERSION


def test_the_build_stamp_is_what_gives_an_image_its_identity(monkeypatch):
    """`build.sh` writes a gitignored `_ota_build` so the channel is a BUILD
    choice, not a per-branch source edit. Nothing else in the suite executes
    that import -- conftest neutralises it process-wide, precisely so a machine
    that has run build.sh does not read differently from one that has not.

    It matters because all four fields steer the update: the channel decides
    what a check is compared against, the board decides which manifest is even
    fetched (an app-partition image is Xtensa or RISC-V), the version orders
    two betas, and the label is the only string a human reads.
    """
    stamp = types.ModuleType("_ota_build")
    stamp.CHANNEL = "unstable"
    stamp.VERSION = 1785659788                      # a beta stamps a build epoch
    stamp.LABEL = "beta 2026-08-29"
    stamp.BOARD = "guition_s3"
    monkeypatch.setitem(sys.modules, "_ota_build", stamp)
    m = _fresh()
    u = m.OtaUpdater(lambda fn: fn())
    assert (u.channel(), u.version()) == ("unstable", 1785659788)
    assert u.version_label() == "beta 2026-08-29"
    assert m.BOARD == "guition_s3"
    assert m.default_manifest_url("unstable").endswith("/latest-guition_s3.json")


def test_an_empty_build_stamp_keeps_the_committed_identity(monkeypatch):
    """A half-written stamp must not blank the identity out: an image whose
    channel or board went missing would fetch the wrong manifest, or none."""
    stamp = types.ModuleType("_ota_build")
    stamp.CHANNEL = ""
    stamp.LABEL = ""
    stamp.BOARD = ""
    monkeypatch.setitem(sys.modules, "_ota_build", stamp)
    m = _fresh()
    assert (m.FIRMWARE_CHANNEL, m.BOARD) == ("stable", "tdeck")
    assert m.OtaUpdater(lambda fn: fn()).version_label() == m.FIRMWARE_NAME


def test_a_manifest_with_a_junk_version_is_not_newer(board):
    """Whatever arrives off the wire lands in int(). A crash here would be a
    denied update, and a silently-huge one would be a forced downgrade."""
    u = board.u
    assert u.offers({"version": "not a number", "channel": "stable"}) is False
    assert u.offers({"version": None, "channel": "stable"}) is False
    assert u.offers({}) is False                       # channel defaults to ours
    assert u.offers({"version": board.mod.FIRMWARE_VERSION + 1}) is True



# == where the manifest comes from =============================================



def _card_cfg(board, cfg):
    (board.dir / "ota.json").write_text(json.dumps(cfg), encoding="utf-8")


def test_a_leftover_ota_json_reroutes_every_check(board):
    """The card WINS, deliberately -- it is how a classroom points a board at a
    LAN mirror. It is also why a forgotten ota.json makes a board that looks
    online silently never see the real channel again."""
    _card_cfg(board, {"channels": {"stable": "http://192.168.1.9:8000/l.json"}})
    url, from_card = board.u._manifest_source()
    assert (url, from_card) == ("http://192.168.1.9:8000/l.json", True)
    assert board.u.manifest_url() == url
    assert "github" not in url


def test_the_card_answers_for_the_channel_that_was_asked_for(board):
    _card_cfg(board, {"channels": {"stable": "http://h/s.json",
                                   "unstable": "http://h/u.json"}})
    assert board.u.manifest_url("unstable") == "http://h/u.json"
    assert board.u.manifest_url("stable") == "http://h/s.json"


def test_a_card_missing_this_channel_falls_back_within_itself(board):
    """A hand-written ota.json naming one host: asking for a channel it does
    not list must reach that host, not jump back to GitHub behind the owner."""
    _card_cfg(board, {"channels": {"lan": "http://h/only.json"}})
    url, from_card = board.u._manifest_source("unstable")
    assert (url, from_card) == ("http://h/only.json", True)


def test_the_running_channel_wins_over_stable_on_the_card(board):
    _card_cfg(board, {"channels": {"stable": "http://h/s.json",
                                   "unstable": "http://h/u.json"}})
    board.mod.FIRMWARE_CHANNEL = "unstable"
    assert board.u._manifest_source()[0] == "http://h/u.json"


def test_a_card_without_channels_is_no_override(board):
    """The card's ota.json names its manifests under `channels`; any other
    shape (the single `manifest_url` of before the two channels) overrides
    nothing, and the baked channel url stands."""
    _card_cfg(board, {"manifest_url": "http://h/latest.json"})
    assert board.u._manifest_source() == (board.mod.default_manifest_url(
        board.mod.FIRMWARE_CHANNEL), False)


def test_no_card_entry_means_the_baked_channel_url(board):
    url, from_card = board.u._manifest_source("unstable")
    assert from_card is False
    assert url == board.mod.default_manifest_url("unstable")
    assert url.endswith("/latest-tdeck.json")


@pytest.mark.parametrize("bad", ["not json at all", "{}", '{"channels": {}}'])
def test_an_unusable_card_file_falls_back_to_the_baked_url(board, bad):
    (board.dir / "ota.json").write_text(bad, encoding="utf-8")
    url, from_card = board.u._manifest_source()
    assert from_card is False and url == board.mod.default_manifest_url(board.mod.FIRMWARE_CHANNEL)


def test_a_card_that_cannot_be_read_at_all_falls_back(board):
    """No SD, or a mount that failed. The baked url is what makes a board
    straight off the flasher updatable with no host of the owner's."""
    board.card.fail = OSError(5)
    url, from_card = board.u._manifest_source()
    assert from_card is False and url == board.mod.default_manifest_url(board.mod.FIRMWARE_CHANNEL)


def test_a_board_with_no_channel_of_that_name_has_no_url(board):
    assert board.mod.default_manifest_url("nonesuch") is None
    assert board.u.manifest_url("nonesuch") is None


# == the console's own index ===================================================


def test_a_release_s_own_index_is_beside_its_manifest(board):
    """A published image lists its release's official carts and the add-on
    its page fits, from the index its release published beside the manifest."""
    for ch in ("stable", "unstable"):
        board.mod.FIRMWARE_CHANNEL = ch
        assert board.u.own_index() == (board.mod.default_manifest_url(ch)
                                       .rsplit("/", 1)[0] + "/carts-tdeck.json")


def test_the_offer_s_index_is_beside_the_manifest_that_offers_it(board, monkeypatch):
    """An update to another channel, and a dev build's to a release, take
    the offered image's add-on from that image's release, not from the
    running one's (own_index)."""
    board.u.poll_online = lambda: True
    monkeypatch.setattr(board.mod.moy_net, "ota_check", lambda *_a: (0, "{}"))
    for dev in (False, True):
        board.mod.FIRMWARE_DEV = dev
        for ch in ("stable", "unstable"):
            board.u.check_online(ch)
            assert board.u.offer_index() == (board.mod.default_manifest_url(ch)
                                             .rsplit("/", 1)[0] + "/carts-tdeck.json")


def test_a_dev_build_reads_the_dev_channel_s_index(board):
    """A build no release published (no channel chosen at build) reads the
    index the dev site publishes from dev's tree: its release's would list
    the official carts of an older tree (#353: Get Carts on a dev CoreS3 never
    listed a cart added after the last release). The card still wins, so a
    LAN mirror serves a dev build as it serves any."""
    board.mod.FIRMWARE_DEV = True
    assert board.u.own_index() == "https://os.moybyte.com/dev/official/carts-tdeck.json"
    assert board.u.own_index() == board.mod.DEV_INDEX % "tdeck"
    _card_cfg(board, {"channels": {"stable": "http://h/s/latest-tdeck.json"}})
    assert board.u.own_index() == "http://h/s/carts-tdeck.json"


def test_only_a_true_dev_stamp_makes_a_dev_build(monkeypatch):
    stamp = types.ModuleType("_ota_build")
    stamp.CHANNEL, stamp.VERSION, stamp.LABEL, stamp.BOARD = "stable", 5, "0.8", "cores3"
    monkeypatch.setitem(sys.modules, "_ota_build", stamp)
    assert _fresh().FIRMWARE_DEV is False, "a stamp from before DEV is a release's"
    stamp.DEV = True
    m = _fresh()
    assert m.FIRMWARE_DEV is True
    assert m.OtaUpdater(lambda fn: fn()).own_index() == m.DEV_INDEX % "cores3"


# == getting online ============================================================


class _Wifi:
    """The injected radio service. `status()[0]` is the truthy "connected"."""

    def __init__(self, up_after=0, error=None):
        self.up_after = up_after
        self.error = error
        self.asked = 0

    def status(self):
        self.asked += 1
        if self.error is not None:
            raise self.error
        return (self.asked > self.up_after, "192.168.1.5")


def test_a_network_that_comes_up_late_is_polled_not_waited_for(board, monkeypatch):
    """MEASURED on the P4 (2026-08-02, saved network, cold reset): connect()
    polls for 4s and gives up, and the link came up 1.5s AFTER it did. The
    dial is asked once and then polled: None while it runs, nothing slept."""
    fake = _fake_time(ticks=True)
    monkeypatch.setitem(sys.modules, "time", fake)
    dialled = []
    board.u.set_wifi(_Wifi(up_after=6), lambda: dialled.append(1))
    seen = [board.u.poll_online() for _ in range(3)]
    assert seen == [None, None, None] and dialled == [1]
    while board.u.poll_online() is None:
        fake.now += 250
    assert board.u.wifi_online() is True
    assert fake.slept == [] and dialled == [1]


def test_the_dial_is_bounded_and_gives_up(board, monkeypatch):
    """A console cannot sit behind a CHECKING screen forever: DIAL_MS, which
    outlasts a P4's slow association, which the Guition P4 measured past
    20 s (four or five attempts through its C6)."""
    fake = _fake_time(ticks=True)
    monkeypatch.setitem(sys.modules, "time", fake)
    board.u.set_wifi(_Wifi(up_after=10 ** 9), lambda: None)
    assert board.u.poll_online() is None
    fake.now += board.mod.DIAL_MS - 1
    assert board.u.poll_online() is None
    fake.now += 1
    assert board.u.poll_online() is False
    assert board.mod.DIAL_MS >= 30000


def test_an_already_connected_board_neither_dials_nor_waits(board, monkeypatch):
    fake = _fake_time(ticks=True)
    monkeypatch.setitem(sys.modules, "time", fake)
    dialled = []
    board.u.set_wifi(_Wifi(up_after=0), lambda: dialled.append(1))
    assert board.u.poll_online() is True
    assert dialled == [] and fake.slept == []


def test_an_autoconnect_that_throws_still_gets_its_budget(board, monkeypatch):
    """The dial is best-effort. A radio that raises on connect may still be
    associating, and the polled budget is what finds out."""
    monkeypatch.setitem(sys.modules, "time", _fake_time(ticks=True))

    def _boom():
        raise OSError("ESP_ERR_WIFI_CONN")

    board.u.set_wifi(_Wifi(up_after=2), _boom)
    assert board.u.poll_online() is None
    assert board.u.poll_online() is None
    assert board.u.poll_online() is True


def test_a_board_with_no_autoconnect_hook_still_polls(board, monkeypatch):
    monkeypatch.setitem(sys.modules, "time", _fake_time(ticks=True))
    board.u.set_wifi(_Wifi(up_after=1))
    assert board.u.poll_online() is None
    assert board.u.poll_online() is True


def test_a_check_is_pending_while_the_link_dials_and_answers_after(board, monkeypatch):
    """check_online never holds the frame for the link: None with `joining`
    (`pending`) set, the source resolved once, then the fetch when it is up."""
    monkeypatch.setitem(sys.modules, "time", _fake_time(ticks=True))
    board.u.set_wifi(_Wifi(up_after=2), lambda: None)
    sources = []

    def _source(channel=None):
        sources.append(channel)
        return "http://example.invalid/latest.json", False
    board.u._manifest_source = _source
    fetched = []
    monkeypatch.setattr(board.mod.moy_net, "ota_check",
                        lambda url, b, sig: (fetched.append(url), (1, ""))[1])
    for _ in range(2):
        assert board.u.check_online("stable") is None
        assert board.u.joining and board.u.pending and board.u.error is None
    assert fetched == []
    assert board.u.check_online("stable") is None
    assert not board.u.pending and board.u.absent is True
    assert fetched == ["http://example.invalid/latest.json"]
    assert sources == ["stable"]


def test_a_check_whose_dial_runs_out_reads_wifi_offline(board, monkeypatch):
    fake = _fake_time(ticks=True)
    monkeypatch.setitem(sys.modules, "time", fake)
    board.u.set_wifi(_Wifi(up_after=10 ** 9), lambda: None)
    board.u._manifest_source = lambda channel=None: ("http://x.invalid/m", False)
    assert board.u.check_online() is None and board.u.pending
    fake.now += board.mod.DIAL_MS
    assert board.u.check_online() is None
    assert not board.u.pending and board.u.error == "wifi offline"


def test_a_cancel_drops_the_dial_so_the_next_check_starts_over(board, monkeypatch):
    monkeypatch.setitem(sys.modules, "time", _fake_time(ticks=True))
    dialled = []
    board.u.set_wifi(_Wifi(up_after=10 ** 9), lambda: dialled.append(1))
    board.u._manifest_source = lambda channel=None: ("http://x.invalid/m", False)
    assert board.u.check_online() is None and board.u.pending
    board.u.cancel()
    assert not board.u.pending
    assert board.u.check_online() is None
    assert dialled == [1, 1]


def test_a_radio_that_throws_reads_as_offline(board):
    board.u.set_wifi(_Wifi(error=OSError("no netif")))
    assert board.u.wifi_online() is False


def test_no_radio_at_all_reads_as_offline(board):
    assert board.u.wifi_online() is False


# == the manifest check ========================================================

def test_check_online_reports_a_channel_with_no_url(board):
    board.u._manifest_source = lambda channel=None: (None, False)
    assert board.u.check_online() is None
    assert board.u.error == "no manifest url"


# == the manifest check, over the kernel's client =================================

def _route_manifest(srv, path, manifest):
    srv.routes[path] = (200, {}, json.dumps(manifest).encode())


def test_check_online_fetches_and_parses_through_the_kernel(board):
    board.u.poll_online = lambda: True
    with Server() as srv:
        m = {"version": 99, "channel": "stable", "board": board.mod.BOARD}
        _route_manifest(srv, "/l.json", m)
        board.u._manifest_source = lambda channel=None: (srv.url("/l.json"), True)
        assert board.u.check_online() == m
        assert board.u.from_card is True
        assert srv.seen[0][1]["User-Agent"] == "moybyte-ota"


@pytest.mark.parametrize("status, absent, error", [
    (404, True, None), (410, True, None), (500, False, "http 500"),
    (403, False, "http 403")])
def test_a_missing_manifest_is_absence_and_any_other_status_an_error(
        board, status, absent, error):
    board.u.poll_online = lambda: True
    with Server({"/l.json": (status, {}, b"no")}) as srv:
        board.u._manifest_source = lambda channel=None: (srv.url("/l.json"), True)
        assert board.u.check_online() is None
    assert board.u.absent is absent
    assert board.u.error == error


def test_a_manifest_that_is_not_json_is_an_error_not_a_crash(board):
    board.u.poll_online = lambda: True
    with Server({"/l.json": (200, {}, b"<html>404 not found</html>")}) as srv:
        board.u._manifest_source = lambda channel=None: (srv.url("/l.json"), True)
        assert board.u.check_online() is None
    assert board.u.error == "bad manifest"


class _Flicker:
    """A station whose link goes right after Python's first look at it and
    comes back `back` looks later: Python's "online" (status) and the
    kernel's gate (the host's station, `nb._link`) read the one link, as on
    a board, so the request after that first look meets the gate shut --
    the first update after a boot that failed with `net error 101` (#354)."""

    def __init__(self, back=3):
        self.back = back
        self.looks = 0
        nb._station(True)
        nb._link("192.168.1.5")

    def status(self):
        self.looks += 1
        if self.looks == 1:
            nb._link(None)              # gone between the look and the request
            return (True, "192.168.1.5")
        if self.looks >= self.back:
            nb._link("192.168.1.5")
            return (True, "192.168.1.5")
        return (False, None)


@pytest.fixture
def flicker(monkeypatch):
    monkeypatch.setitem(sys.modules, "time", _fake_time(ticks=True))
    yield
    nb._station(False)
    nb._link(None)


def test_a_check_the_gate_refused_dials_again_and_answers(board, flicker):
    """A check whose request the network's gate refused after the link
    polled up is not a failure: the link is dialled and polled again and the
    manifest asked for once it is up."""
    dialled = []
    board.u.set_wifi(_Flicker(), lambda: dialled.append(1))
    with Server() as srv:
        m = {"version": 99, "channel": "stable", "board": board.mod.BOARD}
        _route_manifest(srv, "/l.json", m)
        board.u._manifest_source = lambda channel=None: (srv.url("/l.json"), True)
        assert board.u.check_online() is None
        assert board.u.pending and board.u.error is None and srv.seen == []
        got = None
        for _ in range(5):
            got = board.u.check_online()
            if not board.u.pending:
                break
        assert got == m and board.u.error is None
        assert dialled == [1] and len(srv.seen) == 1


def test_a_check_the_gate_refuses_twice_is_an_error(board, flicker):
    board.u.set_wifi(_Flicker(back=2), lambda: None)
    board.u._manifest_source = lambda channel=None: ("http://x.invalid/m", True)
    assert board.u.check_online() is None and board.u.pending
    nb._link(None)
    board.u._wifi.status = lambda: (True, "192.168.1.5")   # up, says Python; shut, says the gate
    assert board.u.check_online() is None
    assert not board.u.pending and board.u.error == board.mod.NET_REFUSED


def test_an_oversized_manifest_stops_at_the_cap(board):
    """MOY_OTA_MANIFEST_MAX: a manifest is a few hundred bytes, and a body past
    8 KB is not one -- its cut-off JSON is refused, never buffered whole."""
    big = json.dumps({"version": 1, "pad": "x" * 20000}).encode()
    board.u.poll_online = lambda: True
    with Server({"/l.json": (200, {}, big)}) as srv:
        board.u._manifest_source = lambda channel=None: (srv.url("/l.json"), True)
        assert board.u.check_online() is None
    assert board.u.error == "bad manifest"


def test_an_unreachable_host_is_named(board):
    board.u.poll_online = lambda: True
    board.u._manifest_source = lambda channel=None: ("http://127.0.0.1:1/l.json", True)
    assert board.u.check_online() is None
    assert board.u.error.startswith("net error")


def test_https_is_the_boards_and_the_host_says_so(board):
    board.u.poll_online = lambda: True
    board.u._manifest_source = lambda channel=None: ("https://127.0.0.1:1/l.json", True)
    assert board.u.check_online() is None
    assert board.u.error == "net error %d" % 93          # EPROTONOSUPPORT


def test_only_the_signed_updater_skips_the_certificate():
    """VERIFY_NONE is the updater's alone (its manifest is signed): the one
    mode that sets it is MOY_CONN_TLS_SIGNED, which only MOY_HTTPC_SIGNED
    asks for, and only the updater's two fetches, and the
    second's going on, pass that, and the
    installer's two (native/moy_installer): its channel's manifest, which
    it judges before anything else reads it, and the image a judged
    manifest names; every other client verifies or is refused."""
    import re
    net = ROOT / "native" / "moy_net"
    port = (net / "moy_net_port.c").read_text()
    assert port.count("MBEDTLS_SSL_VERIFY_NONE") == 1
    at = port.index("MBEDTLS_SSL_VERIFY_NONE")
    assert "if (tls == MOY_CONN_TLS_SIGNED) {" in port[at - 300:at]
    ota = (net / "moy_ota.c").read_text()
    users = [m.start() for m in re.finditer(r"MOY_HTTPC_SIGNED", ota)]
    owners = sorted({re.findall(r"\n(?:static )?(?:int|void) (\w+)\(", ota[:i])[-1] for i in users})
    assert owners == ["get_once", "moy_ota_check", "moy_ota_dl_begin", "try_run"]
    inst = ROOT / "native" / "moy_installer" / "app" / "main" / "installer_net.c"
    code = re.sub(r"//[^\n]*", "", inst.read_text())
    assert sorted({re.findall(r"\n(?:static )?int (\w+)\(", code[:m.start()])[-1]
                   for m in re.finditer(r"MOY_HTTPC_SIGNED", code)}) == ["net_offer", "open_at"]
    for path in list(ROOT.glob("native/**/*.c")) + list(ROOT.glob("native/**/*.h")):
        if "wamr" in path.parts or path.name in ("moy_ota.c", "moy_ota.h") or path == inst:
            continue
        assert "MOY_HTTPC_SIGNED" not in path.read_text(errors="replace"), path


def test_the_consoles_carry_the_ca_bundle():
    """docs/os_2026-11/hardware.md section 1: every console verifies, so
    each one's sdkconfig turns on the bundle MicroPython's base turns off;
    and so does the XIAO Zero, whose page's Get Carts it fetches indexes
    and carts over https for (runtime/carts/web_addon.py's OfficialCarts)."""
    for board in ("lilygo_t_deck_plus_mainline/boards/MOYBYTE_TDECK",
                  "guition_jc3248w535/boards/MOYBYTE_GUITION_S3",
                  "esp32_p4_wifi6_touch_lcd_7b/boards/MOYBYTE_P4",
                  "guition_jc8012p4a1c/boards/MOYBYTE_GUITION_P4",
                  "elecrow_crowpanel_p4_10_1/boards/MOYBYTE_ELECROW_P4",
                  "seeed_xiao_esp32s3_zero/boards/MOYBYTE_ZERO"):
        lines = (ROOT / "firmware" / board / "sdkconfig.board").read_text().splitlines()
        assert "CONFIG_MBEDTLS_CERTIFICATE_BUNDLE=y" in lines, board
        assert "CONFIG_MBEDTLS_CERTIFICATE_BUNDLE_DEFAULT_CMN=y" in lines, board


# == the client ====================================================================

CSP = ("default-src 'none'; " * 180).strip()


def _get(url, agent="t"):
    h, status, clen = nb.http_open(url, agent)
    out = bytearray()
    buf = bytearray(777)
    try:
        while True:
            k = nb.http_readinto(h, buf)
            if not k:
                break
            out += buf[:k]
    finally:
        nb.http_close(h)
    return status, clen, bytes(out)


def test_a_redirect_is_followed_to_the_body():
    with Server() as srv:
        srv.routes["/a"] = (302, {"Location": srv.url("/b")}, b"")
        srv.routes["/b"] = (200, {}, b"the body")
        assert _get(srv.url("/a")) == (200, 8, b"the body")
        assert [p for p, _h in srv.seen] == ["/a", "/b"]


def test_a_location_after_githubs_huge_csp_is_still_found():
    """GitHub's release redirect measured 5147 bytes of head, 3626 of them one
    Content-Security-Policy, with the Location after it in some orderings."""
    with Server() as srv:
        srv.routes["/a"] = (302, {"Content-Security-Policy": CSP,
                                  "Location": srv.url("/b")}, b"")
        srv.routes["/b"] = (200, {"Content-Security-Policy": CSP}, b"ok")
        assert _get(srv.url("/a"))[2] == b"ok"


def test_a_head_buffer_grows_only_while_a_head_needs_it():
    """A handle's head buffer starts small and doubles for a long head: a
    redirect's big head gives its room back before the next hop, so a board
    with no PSRAM holds a small one beside the handshake's record buffer."""
    first = 2048                                  # MOY_HTTPC_HEAD_FIRST
    with Server() as srv:
        srv.routes["/a"] = (302, {"Content-Security-Policy": CSP,
                                  "Location": srv.url("/b")}, b"")
        srv.routes["/b"] = (200, {}, b"ok")
        srv.routes["/c"] = (200, {"X-Long": "y" * 6000}, b"long")
        h, status, _clen = nb.http_open(srv.url("/a"), "t")
        try:
            assert status == 200 and nb._http_head_room(h) == first
        finally:
            nb.http_close(h)
        h, status, _clen = nb.http_open(srv.url("/c"), "t")
        try:
            assert nb._http_head_room(h) == 4 * first
            buf = bytearray(16)
            assert buf[:nb.http_readinto(h, buf)] == b"long"
        finally:
            nb.http_close(h)
        assert nb._http_head_room(h) == 0


def test_a_relative_location_resolves_against_the_current_host():
    with Server() as srv:
        srv.routes["/a"] = (301, {"Location": "/b"}, b"")
        srv.routes["/b"] = (200, {}, b"rel")
        assert _get(srv.url("/a"))[2] == b"rel"


def test_a_redirect_loop_gives_up_rather_than_spinning():
    with Server() as srv:
        srv.routes["/a"] = (302, {"Location": "/a"}, b"")
        status, _clen, _body = _get(srv.url("/a"))
        assert status == 302
        assert len(srv.seen) == 5                 # the first and MOY_HTTPC_HOPS more


def test_a_head_past_the_cap_is_refused_not_buffered():
    with Server() as srv:
        srv.routes["/a"] = (200, {"X-Big": "y" * 20000}, b"z")
        with pytest.raises(OSError):
            nb.http_open(srv.url("/a"), "t")


def test_the_body_read_with_the_head_comes_first():
    """A big first read carries the head and the start of the body together;
    those body bytes are the handle's, not lost."""
    body = bytes(range(256)) * 300
    with Server({"/a": (200, {}, body)}) as srv:
        assert _get(srv.url("/a"))[2] == body


@pytest.mark.parametrize("url", ["ftp://h/x", "h/x", "http://", "http://h:0/",
                                 "http://h:70000/", "http://h:8x/"])
def test_a_url_that_is_not_one_is_refused(url):
    with pytest.raises(OSError) as e:
        nb.http_open(url, "t")
    assert e.value.errno == 22


def test_a_closed_handle_reads_as_a_bad_descriptor():
    with Server({"/a": (200, {}, b"x")}) as srv:
        h, _s, _c = nb.http_open(srv.url("/a"), "t")
        nb.http_close(h)
        with pytest.raises(OSError) as e:
            nb.http_readinto(h, bytearray(4))
        assert e.value.errno == 9


def test_the_vm_stop_closes_what_the_vm_left_open():
    """The kernel's teardown (moy_net_vm_stop): a handle the old VM held is
    dead to the next one, and the slots are free again."""
    with Server({"/a": (200, {}, b"x" * 10)}) as srv:
        handles = [nb.http_open(srv.url("/a"), "t")[0] for _ in range(2)]
        with pytest.raises(OSError):
            nb.http_open(srv.url("/a"), "t")      # both slots held
        nb.net_vm_stop()
        for h in handles:
            with pytest.raises(OSError):
                nb.http_readinto(h, bytearray(4))
        h, _s, _c = nb.http_open(srv.url("/a"), "t")
        nb.http_close(h)


# == THE POOL (moy_ota.h) ==========================================================

@pytest.fixture
def pool():
    """The kernel's kept connections, none before and none left after."""
    nb._lib().moy_httpc_pool_flush()
    yield nb._lib()
    nb._lib().moy_httpc_pool_flush()


def test_a_request_asks_to_keep_the_connection(pool):
    with Server({"/a": (200, {}, b"x")}) as srv:
        _get(srv.url("/a"))
        assert srv.seen[0][1]["Connection"] == "keep-alive"


def test_fetches_to_one_host_ride_one_connection(pool):
    with Server({"/a": (200, {}, b"first"), "/b": (200, {}, b"second")}, keep=True) as srv:
        assert _get(srv.url("/a"))[2] == b"first"
        assert pool.moy_httpc_pool_count() == 1
        assert _get(srv.url("/b"))[2] == b"second"
        assert _get(srv.url("/a"))[2] == b"first"
        assert srv.conns == 1
        assert pool.moy_httpc_pool_count() == 1


def test_a_body_ends_at_its_length_on_a_kept_connection():
    """The read stops at Content-Length rather than waiting for a close that
    never comes (MOY_HTTPC_IO_MS would pass first)."""
    body = bytes(range(256)) * 300
    with Server({"/a": (200, {}, body)}, keep=True) as srv:
        t0 = time.monotonic()
        assert _get(srv.url("/a")) == (200, len(body), body)
        assert time.monotonic() - t0 < 2
    nb._lib().moy_httpc_pool_flush()


def test_a_redirect_rides_the_kept_connection(pool):
    with Server(keep=True) as srv:
        srv.routes["/a"] = (302, {"Location": "/b"}, b"moved")
        srv.routes["/b"] = (200, {}, b"there")
        assert _get(srv.url("/a"))[2] == b"there"
        assert srv.conns == 1


def test_a_server_that_closes_leaves_nothing_kept(pool):
    with Server({"/a": (200, {}, b"x")}) as srv:
        _get(srv.url("/a"))
        _get(srv.url("/a"))
        assert srv.conns == 2
        assert pool.moy_httpc_pool_count() == 0


def test_a_body_left_unread_closes_its_connection(pool):
    with Server({"/a": (200, {}, b"y" * 5000)}, keep=True) as srv:
        h, _s, _c = nb.http_open(srv.url("/a"), "t")
        nb.http_readinto(h, bytearray(10))
        nb.http_close(h)
        assert pool.moy_httpc_pool_count() == 0
        _get(srv.url("/a"))
        assert srv.conns == 2


def test_a_kept_connection_the_server_dropped_is_made_again_silently(pool):
    """The server reads the second request and closes with no answer: the
    request is made again, once, on a fresh connection."""
    with Server({"/a": (200, {}, b"again")}, keep=True, drop=True) as srv:
        assert _get(srv.url("/a"))[2] == b"again"
        assert _get(srv.url("/a"))[2] == b"again"
        assert srv.conns == 2


def test_a_kept_connection_the_server_closed_is_not_used(pool):
    with Server({"/a": (200, {}, b"x")}, keep=True, idle=0.2) as srv:
        _get(srv.url("/a"))
        time.sleep(0.6)
        assert pool.moy_httpc_pool_count() == 1
        assert _get(srv.url("/a"))[2] == b"x"
        assert srv.conns == 2 and len(srv.seen) == 2


def test_the_pool_keeps_at_most_two_the_oldest_closed(pool):
    srvs = [Server({"/a": (200, {}, b"x")}, keep=True) for _ in range(3)]
    for srv in srvs:
        srv.__enter__()
    try:
        for srv in srvs:
            _get(srv.url("/a"))
        assert pool.moy_httpc_pool_count() == 2
        _get(srvs[0].url("/a"))                 # the first's was closed for the third's
        _get(srvs[2].url("/a"))                 # the third's is still kept
        assert [s.conns for s in srvs] == [2, 1, 1]
    finally:
        for srv in srvs:
            srv.__exit__(None, None, None)


def test_a_flush_closes_every_kept_connection(pool):
    with Server({"/a": (200, {}, b"x")}, keep=True) as srv:
        _get(srv.url("/a"))
        pool.moy_httpc_pool_flush()
        assert pool.moy_httpc_pool_count() == 0
        _get(srv.url("/a"))
        assert srv.conns == 2


def test_the_pool_is_closed_by_the_last_lease_and_the_workers_end():
    """moy_ota.h's THE POOL: the radio's book and the fetch worker flush it."""
    net = ROOT / "native" / "moy_net"
    wifi = (net / "moy_wifi.c").read_text()
    at = wifi.index("void moy_wifi_book(uint32_t mask) {")
    book = wifi[at:wifi.index("\n}\n", at)]
    assert "} else if (mask == 0u) {\n        moy_httpc_pool_flush();" in book
    fetch = (net / "moy_fetch.c").read_text()
    assert "worker_ends()) {\n            moy_httpc_pool_flush();" in fetch



def test_the_pool_is_a_board_fact(tmp_path):
    """board.toml [net] http_pool is MOY_HTTPC_POOL; the C3, whose one heap is
    internal, keeps none, and a board that says nothing takes moy_ota.h's."""
    sys.path.insert(0, str(ROOT))
    from tools import board_config
    fw = ROOT / "firmware"
    assert board_config.net_defines(fw / "esp32c3_zero") == [("MOY_HTTPC_POOL", 0)]
    assert board_config.net_defines(fw / "lilygo_t_deck_plus_mainline") == []
    d = tmp_path / "b"
    d.mkdir()
    for body in ("pool = 1\n", "http_pool = -1\n", "http_pool = true\n"):
        (d / "board.toml").write_text('[board]\nota = "x"\n[net]\n' + body)
        with pytest.raises(ValueError):
            board_config.net_defines(d)


# == the download, into the slot ==================================================

def _download(board, blob, manifest=None, serve=None, sizes=None):
    m = board.mod
    with Server() as srv:
        srv.routes["/fw.bin"] = (200, {}, blob if serve is None else serve)
        man = manifest or _manifest(m, blob, srv.url("/fw.bin"))
        man["url"] = srv.url("/fw.bin")
        board.u.begin_download(man)
        steps = 0
        while board.u.download_step():
            steps += 1
            assert steps < 10000
        return board.u.download_finish(), steps


def test_a_slot_download_reassembles_the_image_byte_for_byte(board):
    blob = app_image(100000)
    path, steps = _download(board, blob)
    assert path == board.mod.SLOT_STAGED
    assert nb._slot()[0] == blob
    assert steps == (len(blob) + board.mod.DL_CHUNK - 1) // board.mod.DL_CHUNK
    assert (board.u.dl_done, board.u.dl_total) == (len(blob), len(blob))
    assert board.u.staged_in_slot() is True
    assert list(board.dir.iterdir()) == [], "a slot download wrote a file"


def test_a_slot_download_needs_no_second_pass_to_install(board):
    blob = app_image(5000)
    _download(board, blob)
    assert board.u.finish() is True
    assert nb._slot()[1] == "ota_1"


def test_a_short_download_is_refused(board):
    blob = app_image(5000)
    path, _ = _download(board, blob, manifest=_manifest(board.mod, blob + b"x" * 10, ""))
    assert path is None
    assert board.u.error == "size 5001/5011"
    assert board.u.finish() is False


def test_a_download_reads_no_further_than_its_size(board):
    """The stream stops at the manifest's size and no step reads past it: on a
    board's lwIP the read after a plain-HTTP close fails ENOTCONN, and the step
    the console takes after the last byte was that read (a LAN C6 flash on the
    Guition P4, 2026-11-07). Bytes the server sends beyond the size are never
    read, so they are never hashed or written."""
    blob = app_image(40000)
    path, steps = _download(board, blob, manifest=_manifest(board.mod, blob, ""),
                            serve=blob + b"\xff" * 5000)
    assert path == board.mod.SLOT_STAGED
    assert nb._slot()[0] == blob
    assert steps == (len(blob) + board.mod.DL_CHUNK - 1) // board.mod.DL_CHUNK
    assert board.u.download_step() is False


def test_a_corrupted_download_is_refused_by_the_signed_hash(board):
    blob = app_image(5000)
    bad = bytearray(blob)
    bad[3000] ^= 0xFF
    path, _ = _download(board, blob, serve=bytes(bad))
    assert path is None
    assert board.u.error == "sha256 mismatch"
    assert board.u.staged_in_slot() is False
    assert board.u.finish() is False
    assert nb._slot()[1] == ""


def test_a_manifest_with_no_hash_is_accepted_on_size_alone(board):
    blob = app_image(3000)
    man = _manifest(board.mod, blob, "")
    man["sha256"] = ""
    assert _download(board, blob, manifest=man)[0] == board.mod.SLOT_STAGED


def test_the_size_falls_back_to_content_length(board):
    blob = app_image(3000)
    man = _manifest(board.mod, blob, "")
    man["size"] = 0
    assert _download(board, blob, manifest=man)[0] == board.mod.SLOT_STAGED
    assert board.u.dl_total == len(blob)


def test_a_manifest_with_no_url_cannot_start_a_download(board):
    with pytest.raises(ValueError, match="manifest has no url"):
        board.u.begin_download({"size": 1})


def test_a_refused_download_names_the_status(board):
    with Server({"/x": (403, {}, b"")}) as srv:
        with pytest.raises(ValueError, match="http 403"):
            board.u.begin_download({"url": srv.url("/x"), "size": 1})
    assert board.u.error == "http 403"


def test_an_image_too_big_for_the_slot_is_refused_before_the_transfer(board):
    nb._slot_reset(cap=8192)
    with Server({"/x": (200, {}, app_image(20000))}) as srv:
        with pytest.raises(ValueError, match=r"image 19K > slot 8K"):
            board.u.begin_download({"url": srv.url("/x"), "size": 20001})


def test_a_download_that_is_not_an_app_image_stops_at_its_first_byte(board):
    blob = app_image(3000, magic=0x00)
    path, _ = _download(board, blob)
    assert path is None
    assert board.u.error == "not an app image"


def test_a_download_the_gate_refused_waits_for_the_link_and_starts_again(board, flicker):
    """The download's start refused by the network's gate (a link gone since
    the check) waits for the link in download_step and starts again once,
    then streams as any download does."""
    board.u.set_wifi(_Flicker(back=4), lambda: None)
    assert board.u.wifi_online() is True          # the check's look; the link goes
    blob = app_image(20000)
    with Server({"/fw.bin": (200, {}, blob)}) as srv:
        board.u.begin_download(_manifest(board.mod, blob, srv.url("/fw.bin")))
        assert board.u.error is None and srv.seen == []
        steps = 0
        while board.u.download_step():
            steps += 1
            assert steps < 10000
        assert board.u.error is None and len(srv.seen) == 1
        assert board.u.download_finish() == board.mod.SLOT_STAGED
    assert nb._slot()[0] == blob


def test_a_download_the_gate_refuses_twice_fails_with_the_reason(board, flicker):
    board.u.set_wifi(_Flicker(back=2), lambda: None)
    board.u.wifi_online()
    board.u.begin_download({"url": "http://x.invalid/fw.bin", "size": 9})
    nb._link(None)
    board.u._wifi.status = lambda: (True, "192.168.1.5")
    assert board.u.download_step() is False
    assert board.u.error == board.mod.NET_REFUSED


def test_a_download_whose_link_never_comes_back_reads_wifi_offline(board, flicker):
    board.u.set_wifi(_Flicker(back=10 ** 9), lambda: None)
    board.u.wifi_online()
    board.u.begin_download({"url": "http://x.invalid/fw.bin", "size": 9})
    assert board.u.download_step() is True
    sys.modules["time"].now += board.mod.DIAL_MS
    assert board.u.download_step() is False
    assert board.u.error == "wifi offline"


def test_a_download_step_before_a_download_reports_nothing(board):
    assert board.u.download_step() is False
    assert board.u.error is None


def test_cancelling_a_download_clears_the_bar_and_the_slot(board):
    blob = app_image(100000)
    with Server({"/fw.bin": (200, {}, blob)}) as srv:
        board.u.begin_download(_manifest(board.mod, blob, srv.url("/fw.bin")))
        board.u.download_step()
        assert board.u.dl_done > 0
        board.u.download_cancel()
    assert (board.u.dl_done, board.u.done) == (0, 0)
    assert board.u.staged_in_slot() is False
    assert board.u.finish() is False


def test_a_vm_stop_mid_download_drops_it(board):
    blob = app_image(100000)
    with Server({"/fw.bin": (200, {}, blob)}) as srv:
        board.u.begin_download(_manifest(board.mod, blob, srv.url("/fw.bin")))
        board.u.download_step()
        nb.net_vm_stop()
        assert board.u.download_step() is False
    assert board.u.download_finish() is None
    assert board.u.finish() is False


def test_a_slot_that_will_not_take_the_bytes_says_so_in_words(board):
    nb._slot_reset(room=4096)                     # past the cap check, then short of room
    blob = app_image(10000)
    path, _ = _download(board, blob)
    assert path is None
    assert board.u.error == board.mod.NO_ROOM


# == the whole chain ==============================================================

def test_an_online_update_from_the_manifest_to_the_next_boot(board, monkeypatch):
    """Everything a real update does but the flash cells and the reboot: check
    the signed manifest, stream the image into the inactive slot, verify it,
    point the bootloader at it, reboot -- then come back up on the new slot
    and confirm from the frame loop."""
    m = board.mod
    m.OTA_PUBLIC_KEYS = TEST_KEYS
    nb._trust(TEST_KEYS)
    machine = _install_machine(monkeypatch)
    blob = app_image(70000)
    board.u.poll_online = lambda: True
    with Server() as srv:
        manifest = _manifest(m, blob, srv.url("/fw.bin"), label="0.9")
        manifest["sig"] = sign_with_test_key(manifest)
        _route_manifest(srv, "/latest.json", manifest)
        srv.routes["/fw.bin"] = (200, {}, blob)
        board.u._manifest_source = lambda channel=None: (srv.url("/latest.json"), False)
        got = board.u.check_online()
        assert got is not None and board.u.offers(got, "stable") is True
        board.u.begin_download(got)
        while board.u.download_step():
            pass
        assert board.u.download_finish() == m.SLOT_STAGED
    assert board.u.finish() is True
    assert nb._slot() == (blob, "ota_1")
    board.u.reset()
    assert machine.resets == [1]

    nxt = m.OtaUpdater(board.card, update_dir=str(board.dir))
    esp2 = _Esp32(running="ota_1")
    _install_esp32(monkeypatch, esp2)
    assert nxt.boot_check()[0] == "ok"
    # The kernel's loop marks the slot valid after painted frames
    # (tests/test_moy_loop.py); its service upcall then retires the marker.
    assert nxt.confirmed_by_kernel() is True
    assert nxt.boot_check() is None


# == one slot: the installer installs (#385) ======================================

@pytest.fixture
def one_slot(board, tmp_path, monkeypatch):
    """The board as a one-slot console: no second slot, an installer that
    reads the card and the network, a card mounted at tmp_path/sd."""
    m = board.mod
    nb._slot_reset(cap=0)
    nb._installer(m.INSTALLER_CARD | m.INSTALLER_NET)
    nb.ota_installer_forget()
    sd = tmp_path / "sd"
    sd.mkdir()
    monkeypatch.setattr(m, "CARD_BIN", str(sd / "update" / "new.bin"))
    monkeypatch.setattr(m, "CARD_JSON", str(sd / "update" / "new.json"))
    board.card_in = True
    board.u._card_in = lambda: board.card_in
    board.u._manifest_text = None
    board.sd = sd
    yield board
    nb._installer(0)
    nb.ota_installer_forget()


def test_a_shared_bus_card_is_in_where_the_update_directory_is_the_cards(board, monkeypatch):
    """A board whose card shares the panel's bus (the T-Deck, the CoreS3) has
    no card_store: its card holds the staged image exactly where the store
    aimed the update directory at it (device/bus_store.py's load)."""
    m = board.mod
    monkeypatch.setitem(sys.modules, "card_store", None)
    assert board.u._card_in() is False                      # its flash's directory
    on_card = m.OtaUpdater(board.card, update_dir=None)
    assert on_card.update_dir == m.UPDATE_DIR and on_card._card_in() is True


def _checked(board, srv, blob, **kw):
    """check_online over `srv`, as the screen does it: the judged manifest."""
    m = board.mod
    m.OTA_PUBLIC_KEYS = TEST_KEYS
    nb._trust(TEST_KEYS)
    board.u.poll_online = lambda: True
    manifest = _manifest(m, blob, srv.url("/fw.bin"), label="0.9", **kw)
    manifest["sig"] = sign_with_test_key(manifest)
    _route_manifest(srv, "/latest.json", manifest)
    srv.routes["/fw.bin"] = (200, {}, blob)
    board.u._manifest_source = lambda channel=None: (srv.url("/latest.json"), False)
    return board.u.check_online()


def _pump(u):
    while u.download_step():
        pass
    return u.download_finish()


def test_one_slot_stages_the_image_and_its_manifest_on_the_card(one_slot):
    b, m = one_slot, one_slot.mod
    blob = app_image(70000)
    with Server() as srv:
        got = _checked(b, srv, blob)
        assert got is not None and b.u.cable is None, "an installer takes it over the air"
        b.u.begin_download(got)
        assert not (b.sd / "update" / "new.json").exists()
        assert _pump(b.u) == m.INSTALLER_STAGED
    assert (b.sd / "update" / "new.bin").read_bytes() == blob
    assert (b.sd / "update" / "new.json").read_text() == b.u._manifest_text
    assert b.u.staged_in_slot() is True
    before = nb._slot()
    assert b.u.finish() is True
    assert nb._installer(m.INSTALLER_CARD | m.INSTALLER_NET) is None, "the card needs no request"
    assert nb._slot() == before, "nothing was written to a slot"


def test_one_slot_with_no_card_hands_the_installer_the_judged_manifest(one_slot):
    b, m = one_slot, one_slot.mod
    b.card_in = False
    blob = app_image(5000)
    with Server() as srv:
        got = _checked(b, srv, blob)
        b.u.begin_download(got)
        assert b.u.download_step() is False
        assert _pump(b.u) == m.INSTALLER_STAGED
        assert [p for p, _h in srv.seen if p == "/fw.bin"] == [], "the installer fetches it"
    assert b.u.finish() is True
    assert nb._installer(m.INSTALLER_CARD | m.INSTALLER_NET) == b.u._manifest_text
    nb.ota_installer_forget()
    assert nb._installer(m.INSTALLER_CARD | m.INSTALLER_NET) is None


def test_one_slot_with_no_card_and_a_card_only_installer_needs_a_card(one_slot):
    b, m = one_slot, one_slot.mod
    b.card_in = False
    nb._installer(m.INSTALLER_CARD)
    with Server() as srv:
        got = _checked(b, srv, app_image(5000))
        with pytest.raises(ValueError, match="needs a card"):
            b.u.begin_download(got)


def test_one_slot_a_corrupt_download_leaves_nothing_on_the_card(one_slot):
    b = one_slot
    blob = app_image(30000)
    with Server() as srv:
        got = _checked(b, srv, blob)
        srv.routes["/fw.bin"] = (200, {}, blob[:-1] + b"x")
        b.u.begin_download(got)
        assert _pump(b.u) is None
    assert b.u.error == "sha256 mismatch"
    assert not (b.sd / "update" / "new.bin").exists()
    assert not (b.sd / "update" / "new.json").exists()
    assert b.u.finish() is False


def test_one_slot_a_boot_on_the_same_version_says_the_old_one_was_kept(one_slot, monkeypatch):
    b, m = one_slot, one_slot.mod
    b.card_in = False
    with Server() as srv:
        b.u.begin_download(_checked(b, srv, app_image(5000)))
        _pump(b.u)
    assert b.u.finish() is True
    nxt = m.OtaUpdater(b.card, update_dir=str(b.dir))
    assert nxt.boot_check() == ("rolled_back", "kept %s" % nxt.version_label())
    monkeypatch.setattr(m, "FIRMWARE_VERSION", m.FIRMWARE_VERSION + 1)
    monkeypatch.setattr(nxt, "version", lambda: m.FIRMWARE_VERSION)
    assert nxt.boot_check()[0] == "ok"


def _screen_over(tmp_path, board, srv, blob):
    from runtime import host_app

    manifest = _manifest(board.mod, blob, srv.url("/fw.bin"))
    srv.routes["/fw.bin"] = (200, {}, blob)
    u = board.u
    u.check_online = lambda ch=None: manifest
    u.offers = lambda mm, ch=None: True
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ws.updater = u
    uu = ws.update_ui
    uu.open_update_online()
    uu._pump_update(0.0)                 # the one-frame CHECKING gate
    uu._pump_update(0.0)                 # the check
    assert uu._upd_phase == "confirm_online"
    press(uu, "go")                     # Download
    return uu


def _dialling_screen(tmp_path, board, monkeypatch):
    """The update screen over a board whose saved network never answers, and
    its radio lease recorded."""
    from runtime import host_app

    fake = _fake_time(ticks=True)
    monkeypatch.setitem(sys.modules, "time", fake)
    dialled = []
    board.u.set_wifi(_Wifi(up_after=10 ** 9), lambda: dialled.append(1))
    board.u._manifest_source = lambda channel=None: ("http://x.invalid/m", False)
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ws.updater = board.u
    lease = []
    ws.spine.wifi_hold = lambda tag, pid=None: lease.append(("hold", tag))
    ws.spine.wifi_release = lambda tag, pid=None: lease.append(("release", tag))
    return ws, ws.update_ui, dialled, lease, fake


def test_the_checking_screen_draws_while_the_link_dials_and_back_cancels(
        tmp_path, board, monkeypatch):
    """A P4's slow association takes up to 20 s: the screen keeps drawing
    (joining WiFi, its dots stepping) instead of freezing, and B leaves it,
    dropping the dial and the radio's lease."""
    ws, uu, dialled, lease, fake = _dialling_screen(tmp_path, board, monkeypatch)
    uu.open_update_online()
    assert lease == [("hold", "update")]
    with said() as got:
        for _ in range(6):
            uu._pump_update(0.0)
            del got[:]
            uu._draw_update(0.0)
            fake.now += 3000
    labels = [e[1] for e in got if e[0] == "label"]
    assert uu._upd_phase == "checking" and board.u.joining and dialled == [1]
    assert any(t.startswith("joining WiFi.") for t in labels), labels
    assert board.u.check_online() is None and board.u.pending
    uu._update_input(types.SimpleNamespace(pressed=lambda k: k == "b"))
    assert lease[-1] == ("release", "update")
    assert not board.u.pending and ws.wm.top_kind() != "update"


def test_the_checking_screen_gives_up_after_the_dial_budget(tmp_path, board, monkeypatch):
    ws, uu, dialled, lease, fake = _dialling_screen(tmp_path, board, monkeypatch)
    uu.open_update_online()
    uu._pump_update(0.0)                 # the one-frame CHECKING gate
    uu._pump_update(0.0)                 # the dial
    fake.now += board.mod.DIAL_MS
    uu._pump_update(0.0)
    assert uu._upd_phase == "error" and uu._upd_msg == "wifi offline"
    assert dialled == [1]


def test_the_c6_check_waits_on_the_link_without_holding_the_frame(
        tmp_path, board, monkeypatch):
    ws, uu, dialled, lease, fake = _dialling_screen(tmp_path, board, monkeypatch)
    cu = moy_ota_c6.C6Updater(board.u)
    assert cu.check("stable") == "pending" and cu.error is None
    board.u.cancel()
    ws.c6_updater = cu
    uu.open_update_c6()
    with said() as got:
        for _ in range(4):
            uu._pump_update(0.0)
            uu._draw_update(0.0)
    labels = [e[1] for e in got if e[0] == "label"]
    assert uu._upd_phase == "c6_checking" and board.u.joining
    assert any(t.startswith("joining WiFi.") for t in labels), labels


def test_the_update_screen_streams_into_the_slot_and_installs_by_activating(
        tmp_path, board):
    blob = app_image(4096 * 9 + 100)
    with Server() as srv:
        uu = _screen_over(tmp_path, board, srv, blob)
        while uu._upd_phase == "downloading":
            uu._pump_update(0.0)
    assert uu._upd_phase == "confirm", uu._upd_msg
    assert uu._upd_bin[0] == board.mod.SLOT_STAGED
    assert nb._slot() == (blob, ""), "the second consent was skipped"
    press(uu, "go")                     # Install
    assert uu._upd_phase == "done", uu._upd_msg
    assert nb._slot()[1] == "ota_1"
    assert (board.dir / moy_ota_health.PENDING_NAME).exists(), \
        "no pending marker: a rollback would be silent"


def test_leaving_before_the_install_leaves_the_slot_unactivatable(tmp_path, board):
    with Server() as srv:
        uu = _screen_over(tmp_path, board, srv, app_image(4096 * 2))
        while uu._upd_phase == "downloading":
            uu._pump_update(0.0)
    assert uu._upd_phase == "confirm"
    uu._exit_update()
    assert board.u.staged_in_slot() is False
    assert board.u.finish() is False
    assert nb._slot()[1] == ""


# == the companion C6 (the P4s) ====================================================

def _c6_manifest(m, blob, url, version=3, **kw):
    out = dict(board=m.BOARD, channel="stable", version=1, size=1, sha256="",
               url="http://x/app.bin",
               c6={"version": version, "size": len(blob),
                   "sha256": hashlib.sha256(blob).hexdigest(), "url": url})
    out.update(kw)
    return out


def _c6_check(board, manifest, installed=-1):
    nb._c6(enabled=True, version=installed)
    cu = moy_ota_c6.C6Updater(board.u)
    board.u.poll_online = lambda: True
    srv = Server().__enter__()
    try:
        _route_manifest(srv, "/l.json", manifest)
        board.u._manifest_source = lambda channel=None: (srv.url("/l.json"), True)
        return cu, cu.check("stable")
    finally:
        srv.__exit__()


def test_a_stock_or_v1_slave_reads_as_older_than_everything(board):
    cu, verdict = _c6_check(board, _c6_manifest(board.mod, b"x", "http://x/c6.bin"))
    assert verdict == "offer" and cu.installed is None


def test_a_current_shim_is_up_to_date_and_a_newer_manifest_offers(board):
    m = _c6_manifest(board.mod, b"x", "http://x/c6.bin", version=3)
    assert _c6_check(board, m, installed=3)[1] == "uptodate"
    assert _c6_check(board, m, installed=2)[1] == "offer"


def test_a_manifest_without_the_block_is_nothing_to_offer(board):
    m = _c6_manifest(board.mod, b"x", "http://x/c6.bin")
    del m["c6"]
    assert _c6_check(board, m)[1] == "nopublish"


@pytest.mark.parametrize("hosted, verdict", [
    ("2.12.12", "offer"), ("2.3.2", "offer"), ("3.0.0", "error"), ("", "error")])
def test_a_c6_image_the_network_installer_cannot_speak_is_never_offered(
        one_slot, hosted, verdict):
    """A P4 installer that installs over the network carries an ESP-Hosted
    host (its version string's `hosted=`): a radio image of another major
    would leave it without a network, so the OS holds that image back."""
    m = one_slot.mod
    nb._installer(m.INSTALLER_CARD | m.INSTALLER_NET | (2 << 8))
    man = _c6_manifest(m, b"x", "http://x/c6.bin")
    man["c6"]["hosted"] = hosted
    cu, got = _c6_check(one_slot, man)
    assert got == verdict
    assert verdict == "offer" or "installer speaks 2" in cu.error


def test_an_installer_without_a_host_holds_no_c6_image_back():
    assert moy_ota_c6.installer_skew(1 | 2, "9.0.0") is None
    assert moy_ota_c6.installer_skew(0, "") is None


def test_a_baked_manifest_needs_the_blocks_own_signature(board):
    m = _c6_manifest(board.mod, b"x", "http://x/c6.bin")
    nb._c6(enabled=True)
    cu = moy_ota_c6.C6Updater(board.u)
    board.u.poll_online = lambda: True
    board.mod.OTA_PUBLIC_KEYS = TEST_KEYS
    nb._trust(TEST_KEYS)
    m["sig"] = sign_with_test_key(m)
    with Server() as srv:
        _route_manifest(srv, "/l.json", m)
        board.u._manifest_source = lambda channel=None: (srv.url("/l.json"), False)
        assert cu.check("stable") == "error"
    assert cu.error == "unsigned c6 image"


def test_the_c6_image_streams_into_the_radio_in_rpc_sized_chunks(board):
    blob = bytes(range(256)) * 40                 # 10240 bytes
    with Server() as srv:
        srv.routes["/c6.bin"] = (200, {}, blob)
        cu, verdict = _c6_check(board, _c6_manifest(board.mod, blob, srv.url("/c6.bin")))
        assert verdict == "offer"
        cu.begin_download()
        while cu.download_step():
            pass
        assert cu.download_finish() == board.mod.C6_STAGED
    data, ended, active, writes = nb._c6_record()
    assert data == blob
    assert writes == 7                            # 6 of 1500, then the 1240 tail
    assert (ended, active) == (0, 0), "nothing is handed over before the commit"
    cu.begin_flash(None)
    assert cu.flash_step() is False and cu.finish_flash() is True
    assert cu.activate() is True
    assert nb._c6_record()[1:3] == (1, 1)


def test_a_c6_image_that_fails_its_hash_is_never_handed_over(board):
    blob = b"c6" * 3000
    with Server() as srv:
        srv.routes["/c6.bin"] = (200, {}, blob[:-1] + b"X")
        cu, _v = _c6_check(board, _c6_manifest(board.mod, blob, srv.url("/c6.bin")))
        cu.begin_download()
        while cu.download_step():
            pass
        assert cu.download_finish() is None
    assert cu.error == "sha256 mismatch"
    assert cu.activate() is False
    assert nb._c6_record()[1:3] == (0, 0)


def test_a_radio_that_refuses_a_write_stops_the_stream_with_it_named(board):
    blob = b"r" * 6000
    with Server() as srv:
        srv.routes["/c6.bin"] = (200, {}, blob)
        cu, _v = _c6_check(board, _c6_manifest(board.mod, blob, srv.url("/c6.bin")))
        nb._c6(enabled=True, fail_at=1)
        cu.begin_download()
        while cu.download_step():
            pass
    assert board.u.error == "c6 write refused"
    assert cu.download_finish() is None


# == the installer's own update (#385 decision 3) ====================================

def installer_image(speaks, payload=9000, project="moy_installer"):
    """An image the host's installer partition takes: an ESP image's first
    byte, its app description at 0x20 (the magic, the version string at
    0x30, the project at 0x50), then `payload` bytes."""
    head = bytearray(0x70)
    head[0] = 0xE9
    head[0x20:0x24] = (0xABCD5432).to_bytes(4, "little")
    head[0x30:0x30 + len(speaks)] = speaks.encode()
    head[0x50:0x50 + len(project)] = project.encode()
    return bytes(head) + bytes((i * 5 + 1) & 0xFF for i in range(payload))


NEW_INST = "moyinst1 card net hosted=3.1.0"


def _inst_block(blob, url, speaks=NEW_INST):
    return {"speaks": speaks, "size": len(blob), "url": url,
            "sha256": hashlib.sha256(blob).hexdigest()}


def _checked_inst(board, srv, blob, inst_blob, speaks=NEW_INST, sign_inst=True, **kw):
    """check_online over `srv` for a manifest that carries an installer block,
    every block signed (the installer's only where `sign_inst`)."""
    m = board.mod
    m.OTA_PUBLIC_KEYS = TEST_KEYS
    nb._trust(TEST_KEYS)
    board.u.poll_online = lambda: True
    manifest = _manifest(m, blob, srv.url("/fw.bin"), label="0.9",
                         installer=_inst_block(inst_blob, srv.url("/inst.bin"), speaks), **kw)
    manifest["sig"] = sign_with_test_key(manifest)
    if sign_inst:
        manifest["installer_sig"] = _test_sig(ota_sign.canonical_installer(manifest))
    _route_manifest(srv, "/latest.json", manifest)
    srv.routes["/fw.bin"] = (200, {}, blob)
    srv.routes["/inst.bin"] = (200, {}, inst_blob)
    board.u._manifest_source = lambda channel=None: (srv.url("/latest.json"), False)
    return board.u.check_online()


@pytest.fixture
def inst_part(one_slot):
    nb._inst_part(cap=1310720)
    yield one_slot
    nb._inst_part(cap=1310720)


@pytest.fixture(params=[True, False], ids=["held", "streamed"])
def holds(request, inst_part):
    """Whether the board's memory holds the installer's image whole before its
    partition is touched; where it doesn't, the image is written as it comes."""
    nb._inst_holds(request.param)
    yield request.param
    nb._inst_holds(True)


def _held():
    """The bytes the network module's allocator has out now."""
    return ctypes.c_uint64.in_dll(nb._lib(), "moy_net_host_out").value


# Each way out of a download: what is served, what the sink is, and what ends
# it. `why`: the reason it leaves, None for an image verified or a cancel.
WAYS_OUT = {
    "done": {},
    "done_in_a_file": {"sink": "file"},
    "done_in_the_installer": {"sink": "installer"},
    "done_in_the_radio": {"sink": "c6"},
    "wrong_hash": {"sha": "0" * 64, "why": "sha256 mismatch"},
    "wrong_hash_in_a_file": {"sink": "file", "sha": "0" * 64, "why": "sha256 mismatch"},
    "broken_off": {"more": 10, "why": "size 30001/30011"},
    "not_an_image": {"magic": 0, "why": "not an app image"},
    "flash_refuses": {"room": 20000, "why": "Not enough room for it."},
    "radio_refuses": {"sink": "c6", "fail_at": 1, "why": "c6 write refused"},
    "too_big": {"cap": 8192, "why": "image 29K > slot 8K"},
    "http_404": {"url": "/none", "why": "http 404"},
    "no_server": {"url": "http://127.0.0.1:1/x", "why": "net error"},
    "cancelled": {"stop": "ota_cancel"},
    "vm_stopped": {"stop": "net_vm_stop"},
}


@pytest.mark.parametrize("way", WAYS_OUT)
def test_a_download_s_buffer_goes_with_it(inst_part, way):
    """The step's 16 KB stands while a download is open and goes on every way
    out of it, and the next try after it has one again."""
    net, w = inst_part.mod.moy_net, WAYS_OUT[way]
    sink = w.get("sink", "slot")
    blob = (installer_image(NEW_INST, payload=30000) if sink == "installer"
            else app_image(30000, w.get("magic", 0xE9)))
    (inst_part.sd / "update").mkdir()

    def begin(url, size, sha, to):
        if to == "file":
            net.ota_dl_file(url, size, sha, str(inst_part.sd / "update" / "new.bin"))
        elif to == "installer":
            net.ota_dl_installer(url, size, sha, NEW_INST)
        else:
            net.ota_dl_begin(url, size, sha, {"slot": 1, "c6": 2}[to])

    def leave():
        nb._slot_reset(cap=0 if sink == "installer" else w.get("cap", 4 << 20),
                       room=w.get("room", 0xFFFFFFFF))
        nb._c6(enabled=True, fail_at=w.get("fail_at"))
        url = w.get("url", "/fw.bin")
        try:
            begin(url if "://" in url else srv.url(url), len(blob) + w.get("more", 0),
                  w.get("sha", hashlib.sha256(blob).hexdigest()), sink)
        except ValueError as exc:
            return str(exc)
        assert net.ota_dl_step(4096) >= 0 or w.get("why")
        if "stop" in w:
            getattr(nb, w["stop"])()
            return None
        while net.ota_dl_step(4096) > 0:
            pass
        return None if net.ota_dl_finish() else nb._ota_err()

    with Server({"/fw.bin": (200, {}, blob), "/ok": (200, {}, app_image(30000))}) as srv:
        for _ in range(3):
            nb._slot_reset()
            begin(srv.url("/ok"), 30001, "", "slot")
            assert net.ota_dl_step(4096) == 1
            up = _held()
            net.ota_cancel()
            rest = _held()
            assert up - rest >= 16384
            why = leave()
            assert (why or "").startswith(w.get("why", "")) and bool(why) == ("why" in w), why
            assert _held() - rest < 4096         # (the radio's chunk, made once)


def test_an_update_writes_the_installer_first_then_stages_through_it(inst_part):
    """A manifest whose installer block the partition does not hold: the
    installer is written, checked whole and by its version string, and the
    update is then staged for the NEW installer, which speaks what its string
    says (here a new ESP-Hosted major)."""
    b, m = inst_part, inst_part.mod
    blob, inst = app_image(20000), installer_image(NEW_INST)
    with Server() as srv:
        got = _checked_inst(b, srv, blob, inst)
        assert b.u.installer_offer(got) is not None
        b.u.begin_download(got)
        assert _pump(b.u) == m.INSTALLER_STAGED
        seen = [p for p, _h in srv.seen if p in ("/inst.bin", "/fw.bin")]
    assert seen == ["/inst.bin", "/fw.bin"], "the installer first"
    assert nb._inst_part() == inst
    assert m.moy_net.ota_installer() == 1 | 2 | (3 << 8)
    assert (b.sd / "update" / "new.bin").read_bytes() == blob
    assert b.u.finish() is True
    with Server() as srv:
        got = _checked_inst(b, srv, blob, inst)
        assert b.u.installer_offer(got) is None, "the partition holds it: nothing to write"


def test_a_corrupt_installer_download_is_refused(inst_part, holds):
    """Bytes that are not the block's: refused. Held whole, they never reach
    the partition, whose installer stays; streamed, its first sector is left
    erased, so the OS never restarts into it. Either way the next check offers
    the update again, and where the installer is gone it is written first."""
    b, m = inst_part, inst_part.mod
    blob, inst = app_image(20000), installer_image(NEW_INST)
    with Server() as srv:
        got = _checked_inst(b, srv, blob, inst)
        srv.routes["/inst.bin"] = (200, {}, inst[:-1] + b"X")
        b.u.begin_download(got)
        assert _pump(b.u) is None
        assert b.u.error == "installer: sha256 mismatch"
        assert [p for p, _h in srv.seen if p == "/fw.bin"] == [], "the update stops there"
        assert m.moy_net.ota_installer() == (3 if holds else 0)
        assert holds or set(nb._inst_part()[:4096]) == {0xFF}
        assert not (b.sd / "update" / "new.json").exists()
        if not holds:
            with pytest.raises(OSError):
                m.moy_net.ota_installer_boot(None)
        again = _checked_inst(b, srv, blob, inst)
        assert again is not None and b.u.cable is None and b.u.mends is not holds
        b.u.begin_download(again)
        assert _pump(b.u) == m.INSTALLER_STAGED
    assert nb._inst_part() == inst and b.u.mends is False


def test_a_write_cut_short_leaves_no_installer_and_its_header_last(inst_part, request):
    """The write's order: the first sector erased at open and written only
    at the close, so an installer write a reset cuts short (here a cancel
    after the image's first slices) leaves a partition that speaks nothing
    rather than a header over half an image."""
    b, m = inst_part, inst_part.mod
    nb._inst_holds(False)
    request.addfinalizer(lambda: nb._inst_holds(True))
    inst = installer_image(NEW_INST, payload=60000)
    with Server() as srv:
        got = _checked_inst(b, srv, app_image(5000), inst)
        b.u.begin_download(got)
        assert m.moy_net.ota_installer() == 0, "the old installer is gone at the first erase"
        assert b.u.download_step(max_bytes=16384) is True
        part = nb._inst_part()
        assert len(part) == 16384 and set(part[:4096]) == {0xFF}
        assert part[4096:] == inst[4096:16384]
        b.u.cancel()
    assert m.moy_net.ota_installer() == 0
    assert set(nb._inst_part()[:4096]) == {0xFF}


@pytest.mark.parametrize("image, why", [
    (installer_image("moyinst1 card"), "errno 74"),
    (installer_image(NEW_INST, project="something_else"), "errno 22"),
    (app_image(9000), "errno 22")], ids=["other_version", "other_project", "an_app"])
def test_an_installer_that_is_not_the_blocks_is_refused(inst_part, holds, image, why):
    """The bytes hash as the block says (it was signed over them), but the
    image they make is not an installer saying the block's version string.
    Held whole, it is refused before the partition is touched; streamed, the
    close refuses it and the partition speaks nothing."""
    b, m = inst_part, inst_part.mod
    with Server() as srv:
        got = _checked_inst(b, srv, app_image(5000), image)
        b.u.begin_download(got)
        assert _pump(b.u) is None
    assert b.u.error.startswith("installer: installer refused") and why in b.u.error
    assert m.moy_net.ota_installer() == (3 if holds else 0)


# -- a partition that holds no installer (an installer write that broke for good)

def _gone():
    """The installer's partition as a broken write leaves it."""
    nb._inst_part(cap=1310720)
    nb._installer(0)


@pytest.mark.parametrize("card", [True, False], ids=["card", "no_card"])
def test_a_board_whose_installer_is_gone_updates_over_the_air_all_the_same(inst_part, holds, card):
    """The check sees it and offers the update, not the cable; the installer
    is written first, then the update goes the way it always does."""
    b, m = inst_part, inst_part.mod
    blob, inst = app_image(20000), installer_image(NEW_INST, payload=60000)
    _gone()
    b.card_in = card
    with Server() as srv:
        got = _checked_inst(b, srv, blob, inst)
        assert got is not None and b.u.cable is None and b.u.mends is True
        assert b.u.store_bytes(got) == (len(blob) if card else 0)
        b.u.begin_download(got)
        assert _pump(b.u) == m.INSTALLER_STAGED, b.u.error
        assert [p for p, _h in srv.seen if p in ("/inst.bin", "/fw.bin")] == (
            ["/inst.bin", "/fw.bin"] if card else ["/inst.bin"])
        assert b.u.mends is False and nb._inst_part() == inst
        assert b.u.finish() is True
        _checked_inst(b, srv, blob, inst)
        assert b.u.mends is False and b.u.cable is None


def test_a_mend_cut_at_any_step_begins_again_and_costs_no_good_installer(inst_part, holds):
    """A cancel or a reset after each step in turn, with an installer there
    and with none: the partition holds the old one whole, or none, or the new
    one whole, never a header over a part; no memory stays out; and the next
    check goes through."""
    b, m = inst_part, inst_part.mod
    blob, inst = app_image(3000), installer_image(NEW_INST, payload=60000)
    speaks_new = m.moy_net.ota_installer
    with Server() as srv:
        for had in (3, 0):
            for cut in range(1, 14):
                nb._inst_part(cap=1310720)
                nb._installer(had)
                got = _checked_inst(b, srv, blob, inst)
                b.u.download_cancel()
                rest = _held()
                assert b.u.mends is (had == 0)
                b.u.begin_download(got)
                ended = False
                for _ in range(cut):
                    if not b.u.download_step():
                        ended = True
                        break
                b.u.download_cancel()
                assert _held() - rest < 4096, (had, cut)
                now = speaks_new()
                new = 1 | 2 | (3 << 8)
                assert now in (had, 0, new), (had, cut, now)
                if holds and cut <= 4:          # 60,112 bytes come in four steps
                    assert now == had, (had, cut)
                if now == new:
                    assert nb._inst_part() == inst
                elif now == 0 and nb._inst_part():
                    assert set(nb._inst_part()[:4096]) == {0xFF}
                got = _checked_inst(b, srv, blob, inst)
                assert got is not None and b.u.cable is None, (had, cut)
                b.u.begin_download(got)
                assert _pump(b.u) == m.INSTALLER_STAGED, (had, cut, b.u.error)
                assert speaks_new() == new and nb._inst_part() == inst
                assert not ended or cut > 5


def test_an_installer_no_manifest_brings_is_the_cables(inst_part):
    """Gone, and the manifest's block is missing, unsigned or larger than the
    partition: nothing over the air can mend it, so the offer is the cable's.
    A slot the board doesn't have is refused by name."""
    b, m = inst_part, inst_part.mod
    blob, inst = app_image(5000), installer_image(NEW_INST)
    with Server() as srv:
        _gone()
        assert _checked_inst(b, srv, blob, inst, sign_inst=False) is not None
        assert b.u.cable == m.CABLE_KEEP and b.u.mends is False
        nb._inst_part(cap=len(inst) - 1)
        assert _checked_inst(b, srv, blob, inst) is not None
        assert b.u.cable == m.CABLE_KEEP and b.u.mends is False
        _gone()
        assert _checked(b, srv, blob) is not None and b.u.cable == m.CABLE_KEEP


def test_a_board_without_a_second_slot_writes_none(one_slot):
    """The one slot is the running image's: refused, never opened."""
    m, before = one_slot.mod, nb._slot()
    blob = app_image(5000)
    with Server() as srv:
        srv.routes["/fw.bin"] = (200, {}, blob)
        with pytest.raises(ValueError):
            m.moy_net.ota_dl_begin(srv.url("/fw.bin"), len(blob), "", m.SINK_SLOT)
    with pytest.raises(ValueError):
        m.moy_net.ota_slot_begin(len(blob))
    assert nb._slot() == before


def test_the_screen_says_that_it_fetches_the_installer_again(inst_part, tmp_path):
    import test_settings_layer_pixels as shots
    import update_ui
    b = inst_part
    ws = shots._build(shots.CONFIGS["tdeck_320x240_fs1_dark"], tmp_path / "carts")
    ws.updater, u = b.u, ws.update_ui
    _gone()
    with Server() as srv:
        got = _checked_inst(b, srv, app_image(3000), installer_image(NEW_INST, payload=60000))
        u._online_manifest, u._upd_phase = got, "confirm_online"
        assert update_ui.MENDS in u._screen()[1]
        b.u.begin_download(got)
        u._upd_phase = "downloading"
        assert u._screen()[1][0] == update_ui.MENDING
        while b.u.mends:
            assert b.u.download_step()
        assert u._screen()[1][0] == "DOWNLOADING..."
        b.u.download_cancel()
        # with no card the installer fetches the image: its size is said all the same
        _gone()
        b.card_in = False
        got = _checked_inst(b, srv, app_image(300000), installer_image(NEW_INST, payload=60000))
        u._online_manifest = got
        b.u.begin_download(got)
        while u._upd_phase == "downloading":
            u._pump_update(0.0)
        assert u._upd_phase == "confirm", u._upd_msg
        assert "%d KB" % (got["size"] // 1024) in u._screen()[1]
    nb.ota_installer_forget()


def test_an_unsigned_installer_block_is_never_written(inst_part):
    b, m = inst_part, inst_part.mod
    blob, inst = app_image(5000), installer_image(NEW_INST)
    with Server() as srv:
        got = _checked_inst(b, srv, blob, inst, sign_inst=False)
        assert b.u.installer_offer(got) is None
        b.u.begin_download(got)
        assert _pump(b.u) == m.INSTALLER_STAGED
        assert [p for p, _h in srv.seen if p == "/inst.bin"] == []
    assert nb._inst_part() == b""
    assert m.moy_net.ota_installer() == m.INSTALLER_CARD | m.INSTALLER_NET


def test_a_two_slot_board_writes_no_installer(board):
    """A board with a second slot has no installer: a block is ignored."""
    nb._slot_reset()
    blob = app_image(5000)
    with Server() as srv:
        got = _checked_inst(board, srv, blob, installer_image(NEW_INST))
        assert board.u.installer_offer(got) is None
        with pytest.raises(ValueError):
            board.mod.moy_net.ota_dl_installer(srv.url("/inst.bin"), 100, "", NEW_INST)
    assert board.u.error is None


def test_a_c6_image_of_a_new_major_comes_after_the_installer_that_speaks_it(inst_part):
    """The C6 rule: a radio image whose ESP-Hosted major the installed
    installer does not speak is offered where the manifest's installer block
    speaks it, and that installer is written first, then the radio's image."""
    b, m = inst_part, inst_part.mod
    nb._installer(m.INSTALLER_CARD | m.INSTALLER_NET | (2 << 8))
    c6blob, inst = b"r" * 6000, installer_image(NEW_INST)
    m.OTA_PUBLIC_KEYS = TEST_KEYS
    nb._trust(TEST_KEYS)
    with Server() as srv:
        srv.routes["/c6.bin"] = (200, {}, c6blob)
        srv.routes["/inst.bin"] = (200, {}, inst)
        man = _c6_manifest(m, c6blob, srv.url("/c6.bin"),
                           installer=_inst_block(inst, srv.url("/inst.bin")))
        man["c6"]["hosted"] = "3.0.4"
        man["c6_sig2"] = _test_sig(ota_sign.canonical_c6(man))
        man["installer_sig"] = _test_sig(ota_sign.canonical_installer(man))
        cu, verdict = _c6_check(b, man)
        assert verdict == "offer" and cu.installer is not None
        cu.begin_download()
        while cu.download_step():
            pass
        assert cu.download_finish() == m.C6_STAGED
        seen = [p for p, _h in srv.seen if p in ("/inst.bin", "/c6.bin")]
    assert seen == ["/inst.bin", "/c6.bin"]
    assert m.moy_net.ota_installer() >> 8 == 3
    assert nb._c6_record()[0] == c6blob


def test_a_c6_image_no_installer_in_the_manifest_speaks_waits(inst_part):
    b, m = inst_part, inst_part.mod
    nb._installer(m.INSTALLER_CARD | m.INSTALLER_NET | (2 << 8))
    inst = installer_image("moyinst1 card net hosted=2.12.1")
    man = _c6_manifest(m, b"x", "http://x/c6.bin",
                       installer=_inst_block(inst, "http://x/i.bin", "moyinst1 card net hosted=2.12.1"))
    man["c6"]["hosted"] = "3.0.4"
    man["installer_sig"] = _test_sig(ota_sign.canonical_installer(man))
    cu, verdict = _c6_check(b, man)
    assert verdict == "error" and "installer speaks 2" in cu.error
    assert nb._inst_part() == b""


def test_the_python_and_c_readings_of_a_version_string_agree():
    for v in ("moyinst1 card", "moyinst1 card net", "moyinst1 card net hosted=2.12.1",
              "moyinst1 card net hosted=10.0", "moyinst2 card", "", "moyinst1 card hosted=x"):
        assert moy_ota_c6.speaks_of(v) == nb._lib().moy_installer_speaks_of(v.encode()), v


# == helpers =======================================================================

def test_an_error_string_keeps_the_class_of_a_bare_errno(board):
    """An OSError's str() is often just "113", which on the glass reads as a
    number with no noun. The screen has room for 30 characters."""
    m = board.mod
    assert m._short(OSError(113)) == "OSError 113"
    assert m._short(ValueError("2 big")) == "ValueError 2 big"
    assert m._short(RuntimeError("")) == "RuntimeError"
    assert m._short(ValueError("not an app image")) == "not an app image"
    assert len(m._short(OSError("x" * 200))) == 48



def test_logging_can_never_break_an_update(board, capsys):
    """The serial trace is the only window into the WiFi path on a board whose
    RX is dead under the desktop -- and a print that throws must not be what
    ends an install."""
    class _Explodes:
        def __str__(self):
            raise RuntimeError("nope")

    board.mod._log("fine")
    board.mod._log("bad", _Explodes())
    assert "Moybyte OTA: fine" in capsys.readouterr().out




def test_the_store_words_are_for_store_errors_only(board):
    m = board.mod
    assert m._store_short(OSError(28)) == m.NO_ROOM
    assert m._store_short(OSError(5)) == m.NO_WRITE
    assert m._store_short(ValueError("not an app image")) == "not an app image"


def test_a_vm_stop_leaves_the_worker_s_and_the_media_service_s_clients():
    """The http device API's worker and the media service fetch on tasks that
    run on through a VM stop, each on a client slot of its own: the stop
    closes the VM's clients and leaves theirs. A T-Deck's fetch worker wrote
    its request into the head buffer a stop had freed under it."""
    import ctypes
    lib = nb._lib()
    lib.moy_httpc_open_ex.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32,
                                      ctypes.POINTER(ctypes.c_int),
                                      ctypes.POINTER(ctypes.c_uint32)]
    lib.moy_httpc_open_ex.restype = ctypes.c_int

    def open_ex(url, flags):
        status, clen = ctypes.c_int(), ctypes.c_uint32()
        h = lib.moy_httpc_open_ex(url.encode(), b"t", flags, ctypes.byref(status),
                                  ctypes.byref(clen))
        assert h > 0 and status.value == 200, h
        return h

    with Server() as srv:
        srv.routes["/a"] = (200, {}, b"ok")
        vm, _status, _clen = nb.http_open(srv.url("/a"), "t")
        worker = open_ex(srv.url("/a"), 0x02)     # MOY_HTTPC_WORKER
        media = open_ex(srv.url("/a"), 0x04)      # MOY_HTTPC_MEDIA
        try:
            nb.net_vm_stop()
            assert nb._http_head_room(vm) == 0, "the VM's client closed"
            assert nb._http_head_room(worker) > 0 and nb._http_head_room(media) > 0
            buf = bytearray(16)
            assert buf[:nb.http_readinto(worker, buf)] == b"ok"
        finally:
            nb.http_close(worker)
            nb.http_close(media)


# == the layout: an image that installs by cable (#354 step 6) ===================

def _table(*rows):
    """A partition table's bytes as gen_esp32part writes them: the entries,
    the MD5 row, 0xFF to the end."""
    import struct
    body = b"".join(struct.pack("<2sBBII16sI", b"\xaa\x50", t, st, off, size,
                                label.encode(), 0) for t, st, off, size, label in rows)
    md5 = b"\xeb\xeb" + b"\xff" * 14 + hashlib.md5(body).digest()
    return (body + md5).ljust(0xC00, b"\xff")


TABLE = _table((1, 2, 0x9000, 0x6000, "nvs"), (0, 0, 0x10000, 0x200000, "factory"))
TABLE_GROWN = _table((1, 2, 0x9000, 0x6000, "nvs"), (0, 0, 0x10000, 0x210000, "factory"))


@pytest.fixture
def layout_board(board):
    nb._table(TABLE)
    yield board
    nb._table(b"")
    nb._slot_reset()


def _cable_check(b, **kw):
    b.u.poll_online = lambda: True
    blob = app_image(64)
    with Server() as srv:
        m = _manifest(b.mod, blob, srv.url("/fw.bin"), **kw)
        _route_manifest(srv, "/l.json", m)
        b.u._manifest_source = lambda channel=None: (srv.url("/l.json"), True)
        got = b.u.check_online()
    assert got == m and b.u.error is None
    return b.u.cable


def test_the_kernel_and_the_tool_agree_on_a_layout():
    import ota_layout
    for t in (TABLE, TABLE_GROWN, TABLE[:64]):
        assert nb._layout_of(t) == ota_layout.layout_of(t)
        assert nb._layout_of(t, area=True) == ota_layout.layout_of(t, area=True)
        assert ota_layout.layout_of(t, area=True) != ota_layout.layout_of(t)
    assert ota_layout.layout_of(TABLE) != ota_layout.layout_of(TABLE_GROWN)
    assert nb._layout_of(b"\xff" * 64) is None and ota_layout.layout_of(b"") is None


def test_the_same_layout_installs_over_the_air(layout_board):
    import ota_layout
    assert _cable_check(layout_board, layout=ota_layout.layout_of(TABLE)) is None


def test_another_layout_installs_by_cable_onto_a_fresh_store(layout_board):
    import ota_layout
    got = _cable_check(layout_board, layout=ota_layout.layout_of(TABLE_GROWN))
    assert got == layout_board.mod.CABLE_FRESH == "fresh"


def test_an_image_with_a_code_area_installs_by_cable_onto_a_store_without_one(layout_board):
    """The same table, but the image's board declares a code area and this
    store was made by an older image: only a new store has one (owner,
    2026-12-08, native/moy_store/code_area.md)."""
    import ota_layout
    got = _cable_check(layout_board, layout=ota_layout.layout_of(TABLE, area=True))
    assert got == layout_board.mod.CABLE_FRESH


def test_a_store_with_a_code_area_takes_its_next_image_over_the_air(layout_board):
    import ota_layout
    nb._table(TABLE, area=True)
    assert _cable_check(layout_board, layout=ota_layout.layout_of(TABLE, area=True)) is None
    assert _cable_check(layout_board, layout=ota_layout.layout_of(TABLE_GROWN, area=True)) \
        == "fresh"


def test_a_board_with_no_slot_installs_by_cable_and_keeps_its_store(layout_board):
    """The C3 Zero: one factory slot. The same table keeps the store."""
    import ota_layout
    nb._slot_reset(cap=0)
    assert _cable_check(layout_board, layout=ota_layout.layout_of(TABLE)) == "keep"
    assert _cable_check(layout_board, layout=ota_layout.layout_of(TABLE_GROWN)) == "fresh"


def test_a_layout_either_side_lacks_compares_nothing(layout_board):
    """Absence, never a mismatch: a manifest published before the field, and
    a board that cannot read its table, both install over the air."""
    assert _cable_check(layout_board) is None
    nb._table(b"")
    assert _cable_check(layout_board, layout="0123456789abcdef") is None


def test_the_layout_is_outside_the_signature(layout_board):
    """Unsigned like `url`: the field can only refuse an install, and every
    deployed verifier's canonical form stays what it is."""
    import ota_layout
    blob = app_image(64)
    m = _manifest(layout_board.mod, blob, "http://x/fw.bin")
    m["sig"] = sign_with_test_key(m)
    with_layout = dict(m, layout=ota_layout.layout_of(TABLE_GROWN))
    assert nb.ota_canonical(json.dumps(with_layout)) == nb.ota_canonical(json.dumps(m))
    assert nb.ota_judge(json.dumps(with_layout), m["board"], True, TEST_KEYS) is None


def test_a_cable_check_resets_with_the_next(layout_board):
    import ota_layout
    assert _cable_check(layout_board, layout=ota_layout.layout_of(TABLE_GROWN)) == "fresh"
    assert _cable_check(layout_board, layout=ota_layout.layout_of(TABLE)) is None
