"""`tools/board_flash.py` -- the cable-flash ORDER, and the per-board facts.

Never imported by anything (#208): the Makefile shells out to it, so the one
thing the tool exists to own -- otadata erased FIRST, the merged image second --
had no executable guard at all. A board that has taken an OTA runs from ota_1,
and a flash that writes ota_0 without clearing otadata boots the stale slot: it
looks exactly like a flash that did nothing. `tests/test_board_toml.py` checks
the [flash] DATA; this file runs the tool over it.

esptool is stubbed to a recorder, so every assertion is on the sequence of
commands the tool would have run, not on a return value.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import p4_autotest                                              # noqa: E402
from tools import board_config, board_flash                     # noqa: E402

TDECK = ROOT / "firmware" / "lilygo_t_deck_plus_mainline"
P4 = ROOT / "firmware" / "esp32_p4_wifi6_touch_lcd_7b"
GUITION = ROOT / "firmware" / "guition_jc3248w535"
GUITION_P4 = ROOT / "firmware" / "guition_jc8012p4a1c"
ELECROW_P4 = ROOT / "firmware" / "elecrow_crowpanel_p4_10_1"
WEB_RUNNER = ROOT / "firmware" / "web_runner"
BOARDS = {"tdeck": TDECK, "p4": P4, "guition-s3": GUITION,
          "guition-p4": GUITION_P4, "elecrow-p4": ELECROW_P4}

SUBCOMMANDS = ("erase_region", "write_flash", "read_flash")


@pytest.fixture(autouse=True)
def _own_image(request, monkeypatch):
    """The image is this checkout's, but for the tests of that rule."""
    if "tree" not in request.fixturenames:
        monkeypatch.setattr(board_flash, "refusal", lambda *a, **k: "")


class _Esptool:
    """Stands in for `subprocess` inside board_flash: records each argv and
    answers a scripted return code."""

    def __init__(self, codes=()):
        self.calls = []
        self.envs = []
        self._codes = list(codes)

    def call(self, cmd, env=None):
        self.calls.append(list(cmd))
        self.envs.append(env)
        return self._codes.pop(0) if self._codes else 0


def _verbs(calls):
    return [next(a for a in c if a in SUBCOMMANDS) for c in calls]


def _arm(monkeypatch, tmp_path, board_dir, codes=(), image=True):
    """Point board_flash at a throwaway ROOT with a stub esptool, and put the
    board's declared image where it says it lives."""
    fake = _Esptool(codes)
    monkeypatch.setattr(board_flash, "subprocess", fake)
    monkeypatch.setattr(board_flash, "ROOT", tmp_path)
    fl = board_config.load(board_dir).get("flash")
    if image and fl:
        path = tmp_path / fl["image"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\xe9 an app image")
    return fake


def _flash(monkeypatch, tmp_path, board_dir, codes=(), image=True, **kw):
    fake = _arm(monkeypatch, tmp_path, board_dir, codes, image)
    kw.setdefault("verify", False)
    return board_flash.flash(str(board_dir), "/dev/fake", **kw), fake


def test_the_otadata_erase_runs_before_the_image_write(monkeypatch, tmp_path):
    """The invariant the tool exists for. Reversed, an OTA'd board writes ota_0
    and keeps booting the stale ota_1."""
    _rc, fake = _flash(monkeypatch, tmp_path, TDECK)
    assert _verbs(fake.calls) == ["erase_region", "write_flash"]


def test_the_erase_leaves_the_board_unreset_and_the_write_restarts_it(
        monkeypatch, tmp_path):
    """An erase that reset the board would leave it running from a cleared
    otadata before the image lands; the write is the step that restarts it, so
    the board leaves the cable running the slot just written."""
    _rc, fake = _flash(monkeypatch, tmp_path, P4)
    erase, write = fake.calls
    assert erase[erase.index("--after") + 1] == "no_reset"
    assert write[write.index("--after") + 1] == "hard_reset"


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_every_flash_argument_comes_from_the_board_file(
        monkeypatch, tmp_path, board):
    """No fact is restated in the tool: chip, baud, both offsets, the otadata
    size and the image path all arrive from board.toml."""
    board_dir = BOARDS[board]
    cfg = board_config.load(board_dir)
    fl = cfg["flash"]
    _rc, fake = _flash(monkeypatch, tmp_path, board_dir)
    erase, write = fake.calls
    for cmd in (erase, write):
        assert cmd[:3] == [sys.executable, "-m", "esptool"]
        assert cmd[cmd.index("--chip") + 1] == cfg["board"]["chip"]
        assert cmd[cmd.index("--port") + 1] == "/dev/fake"
        assert cmd[cmd.index("--baud") + 1] == str(fl["baud"])
    assert erase[-3:] == ["erase_region", fl["otadata_offset"],
                          fl["otadata_size"]]
    assert write[-3:] == ["write_flash", fl["offset"],
                          str(tmp_path / fl["image"])]


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_every_esptool_run_takes_the_declared_stub(monkeypatch, tmp_path, board):
    """`[flash] stub` picks the flasher stub esptool uploads, through the
    environment variable every esptool from 4.12 reads (one that predates it
    runs its own stub). A board that declares none gets esptool's default and
    an untouched environment."""
    fl = board_config.load(BOARDS[board])["flash"]
    _rc, fake = _flash(monkeypatch, tmp_path, BOARDS[board])
    for env in fake.envs:
        if "stub" in fl:
            assert env["ESPTOOL_STUB_VERSION"] == str(fl["stub"])
        else:
            assert env is None


def test_the_tdeck_alone_asks_for_the_usb_reset_it_measured(
        monkeypatch, tmp_path):
    """Measured 2026-08-17: `default_reset` write-times-out against a wedged
    USB-Serial/JTAG node while `usb_reset` connects. The P4's CH343 declares no
    `before` and must not grow one here."""
    _rc, tdeck = _flash(monkeypatch, tmp_path, TDECK)
    write = tdeck.calls[1]
    assert write[write.index("--before") + 1] == "usb_reset"
    assert "--before" not in tdeck.calls[0]
    _rc, p4 = _flash(monkeypatch, tmp_path, P4)
    assert "--before" not in p4.calls[1]


def test_a_failed_erase_stops_before_the_image_is_written(
        monkeypatch, tmp_path):
    """Writing over a failed erase produces the exact outcome the erase is
    there to prevent, and esptool's own exit code is the only warning."""
    rc, fake = _flash(monkeypatch, tmp_path, P4, codes=[1])
    assert rc == 1 and _verbs(fake.calls) == ["erase_region"]


def test_a_missing_image_refuses_instead_of_flashing(monkeypatch, tmp_path):
    fake = _arm(monkeypatch, tmp_path, GUITION, image=False)
    with pytest.raises(SystemExit) as exc:
        board_flash.flash(str(GUITION), "/dev/fake", verify=False)
    assert "build it first" in str(exc.value) and fake.calls == []


def test_a_board_with_no_flash_section_is_not_flashable(monkeypatch, tmp_path):
    """`firmware/web_runner` is a real board file with no cable to flash."""
    fake = _arm(monkeypatch, tmp_path, WEB_RUNNER)
    with pytest.raises(SystemExit) as exc:
        board_flash.flash(str(WEB_RUNNER), "/dev/fake", verify=False)
    assert "no [flash] section" in str(exc.value) and fake.calls == []


def test_a_board_declaring_no_otadata_region_writes_only_the_image(
        monkeypatch, tmp_path):
    """The erase is driven by the declaration, so a board with no otadata pair
    cannot have some other board's offset erased on it."""
    board_dir = tmp_path / "firmware" / "single_slot"
    board_dir.mkdir(parents=True)
    (board_dir / "board.toml").write_text(
        '[board]\nchip = "esp32s3"\nota = "single_slot"\n\n'
        '[flash]\nimage = "dist/single_slot/app.bin"\n'
        'offset = "0x0"\nbaud = 460800\n', encoding="utf-8")
    fake = _arm(monkeypatch, tmp_path, board_dir)
    board_flash.flash(str(board_dir), "/dev/fake", verify=False)
    assert _verbs(fake.calls) == ["write_flash"]


def test_monitor_opens_miniterm_at_the_declared_baud(monkeypatch, tmp_path):
    fake = _Esptool()
    monkeypatch.setattr(board_flash, "subprocess", fake)
    board_flash.monitor(str(P4), "/dev/fake")
    assert fake.calls == [[sys.executable, "-m", "serial.tools.miniterm",
                           "/dev/fake",
                           str(board_config.load(P4)["monitor"]["baud"])]]


# -- the pre-flash identity check --------------------------------------------
#
# The two S3 boards are the same chip behind the same usb id, so esptool's own
# probe cannot tell them apart and a T-Deck image on the Guition is a valid
# flash of the wrong firmware.


class _Identity:
    """The p4_autotest driver `_verify_identity` opens, reduced to the four
    members it touches. Instances are used AS the class."""

    def __init__(self, answer):
        self.answer = answer
        self.opened = []
        self.closed = 0

    def __call__(self, port, board_dir=None):
        self.opened.append((port, board_dir))
        return self

    def drain(self, secs):
        pass

    def identify(self, timeout=None):
        return self.answer

    def close(self):
        self.closed += 1


def test_a_board_that_answers_as_another_board_is_never_flashed(
        monkeypatch, tmp_path):
    ident = _Identity("guition_s3")
    monkeypatch.setattr(p4_autotest, "P4Board", ident)
    fake = _arm(monkeypatch, tmp_path, TDECK)
    with pytest.raises(SystemExit) as exc:
        board_flash.flash(str(TDECK), "/dev/fake")
    assert "guition_s3" in str(exc.value) and "tdeck" in str(exc.value)
    assert fake.calls == [] and ident.closed == 1


def test_a_board_that_confirms_its_identity_is_flashed(monkeypatch, tmp_path):
    ident = _Identity("tdeck")
    monkeypatch.setattr(p4_autotest, "P4Board", ident)
    fake = _arm(monkeypatch, tmp_path, TDECK)
    assert board_flash.flash(str(TDECK), "/dev/fake") == 0
    assert _verbs(fake.calls) == ["erase_region", "write_flash"]
    assert ident.closed == 1


def test_a_board_that_does_not_answer_is_flashed_anyway(monkeypatch, tmp_path):
    """A wedged board is this tool's ordinary customer: only a POSITIVE
    mismatch may refuse."""
    ident = _Identity(None)
    monkeypatch.setattr(p4_autotest, "P4Board", ident)
    _rc, fake = _flash(monkeypatch, tmp_path, TDECK, verify=True)
    assert _verbs(fake.calls) == ["erase_region", "write_flash"]
    assert ident.opened == [("/dev/fake", str(TDECK))]


def test_a_probe_that_raises_is_flashed_anyway(monkeypatch, tmp_path):
    """An attach_only S3 can drop its device node mid-probe while it
    re-enumerates -- the same wedged board, arriving as an exception instead of
    a silence. It must degrade the same way, and still close the port."""
    ident = _Identity(None)

    def _boom(timeout=None):
        raise OSError("[Errno 5] Input/output error")

    ident.identify = _boom
    monkeypatch.setattr(p4_autotest, "P4Board", ident)
    _rc, fake = _flash(monkeypatch, tmp_path, TDECK, verify=True)
    assert _verbs(fake.calls) == ["erase_region", "write_flash"]
    assert ident.closed == 1


def test_the_p4_is_never_opened_to_be_asked(monkeypatch, tmp_path):
    """Only attach_only boards are interrogated -- opening the CH343 reboots
    the board, and esptool's chip probe already guards a P4 image."""
    monkeypatch.setattr(p4_autotest, "P4Board", lambda *a, **k: pytest.fail(
        "opened a board whose open is not side-effect free"))
    _rc, fake = _flash(monkeypatch, tmp_path, P4, verify=True)
    assert _verbs(fake.calls) == ["erase_region", "write_flash"]


def test_main_routes_the_verbs_and_honours_no_verify(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(board_flash, "_verify_identity",
                        lambda *a: seen.append(a))
    fake = _arm(monkeypatch, tmp_path, TDECK)
    argv = ["board_flash.py", "flash", str(TDECK), "--port", "/dev/fake"]
    assert board_flash.main(argv + ["--no-verify"]) == 0
    assert seen == [] and _verbs(fake.calls) == ["erase_region", "write_flash"]
    assert board_flash.main(argv) == 0
    assert seen == [(str(TDECK), "/dev/fake")]
    assert board_flash.main(["board_flash.py", "monitor", str(TDECK),
                             "--port", "/dev/fake"]) == 0
    assert "miniterm" in fake.calls[-1][2]


def test_the_no_modem_wrapper_keeps_flow_control_off_and_splits_dtr_rts():
    """`tools/esptool_no_modem.py`: some S3 native USB serial nodes accept reads
    but reject the combined modem-control ioctls, so the wrapper opens every
    port with flow control off, makes pyserial's DTR/RTS state updates no-ops,
    and replaces esptool's combined RTS/DTR update with two separate calls.
    Imported against stubbed `serial`/`esptool` modules."""
    import importlib.util
    import types

    opened = []
    serial = types.ModuleType("serial")
    serialposix = types.ModuleType("serial.serialposix")

    class _Serial:
        pass

    serialposix.Serial = _Serial
    serial.serialposix = serialposix
    serial.serial_for_url = lambda *a, **kw: opened.append((a, kw)) or "port"
    esptool = types.ModuleType("esptool")
    reset = types.ModuleType("esptool.reset")

    class _Strategy:
        pass

    reset.ResetStrategy = _Strategy
    esptool.reset = reset
    esptool._main = lambda: 0
    stubs = {"serial": serial, "serial.serialposix": serialposix,
             "esptool": esptool, "esptool.reset": reset}
    saved = {k: sys.modules.get(k) for k in stubs}
    sys.modules.update(stubs)
    try:
        spec = importlib.util.spec_from_file_location(
            "esptool_no_modem", ROOT / "tools" / "esptool_no_modem.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert serial.serial_for_url("/dev/x", 115200, rtscts=True) == "port"
        assert opened == [(("/dev/x", 115200), {"rtscts": False, "dsrdtr": False})]
        assert _Serial._update_dtr_state(None) is None
        assert _Serial._update_rts_state(None) is None

        class _Port:
            def __init__(self):
                self.seq = []

            def setDTR(self, v):
                self.seq.append(("dtr", v))

            def setRTS(self, v):
                self.seq.append(("rts", v))

        strat = _Strategy()
        strat.port = _Port()
        _Strategy._setDTRandRTS(strat, dtr=True, rts=False)
        assert strat.port.seq == [("dtr", True), ("rts", False)]
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


# ---- the store follows the table -------------------------------------------
#
# A filesystem does not mount at another offset or size, and `inisetup` only
# formats a first sector that reads all 0xFF: a cable flash that moves the store
# and leaves the old bytes there prints "filesystem appears to be corrupted" on
# every boot. These run the comparison on binary tables and the flash over it.

_BASE = [("nvs", 1, 2, 0x9000, 0x4000), ("otadata", 1, 0, 0xD000, 0x2000),
         ("phy_init", 1, 1, 0xF000, 0x1000)]
SLOTS_4M = _BASE + [("ota_0", 0, 0x10, 0x10000, 0x400000),
                    ("ota_1", 0, 0x11, 0x410000, 0x400000)]
SLOTS_6M = _BASE + [("ota_0", 0, 0x10, 0x10000, 0x600000),
                    ("ota_1", 0, 0x11, 0x610000, 0x600000)]
LISTED = SLOTS_4M + [("vfs", 1, 0x81, 0x810000, 0x7F0000)]


def _table(entries, md5=True):
    """A partition table sector as it sits at 0x8000: the entries, an MD5
    record, then erased flash."""
    blob = b"".join(
        board_flash._ENTRY.pack(b"\xaa\x50", typ, sub, off, size,
                                label.encode(), 0)
        for label, typ, sub, off, size in entries)
    if md5:
        blob += b"\xeb\xeb" + b"\xff" * 14 + b"\x00" * 16
    return blob.ljust(board_flash.PT_SIZE, b"\xff")


def test_the_store_of_a_table_with_no_vfs_is_the_tail_after_the_last_partition():
    assert board_flash.store_of(board_flash.parse_table(_table(SLOTS_4M))) \
        == (0x810000, None)
    assert board_flash.store_of(board_flash.parse_table(_table(SLOTS_6M))) \
        == (0xC10000, None)


def test_a_listed_vfs_is_the_store_and_a_blank_table_has_none():
    assert board_flash.store_of(board_flash.parse_table(_table(LISTED))) \
        == (0x810000, 0x7F0000)
    assert board_flash.store_of(board_flash.parse_table(b"\xff" * 0xC00)) is None


def test_a_table_that_moves_the_store_is_reported_with_the_new_place():
    old, new = _table(SLOTS_4M), _table(SLOTS_6M)
    assert board_flash.moved_store(old, new) == (0xC10000, None)
    assert board_flash.moved_store(b"\xff" * 0xC00, new) == (0xC10000, None)
    # the same offset at another size is another filesystem too
    resized = _table(SLOTS_4M + [("vfs", 1, 0x81, 0x810000, 0x400000)])
    assert board_flash.moved_store(_table(LISTED), resized) \
        == (0x810000, 0x400000)


def test_a_table_that_leaves_the_store_alone_is_not_reported():
    assert board_flash.moved_store(_table(SLOTS_6M), _table(SLOTS_6M)) is None
    assert board_flash.moved_store(_table(LISTED), _table(LISTED)) is None
    # a relabelled nvs does not touch the filesystem, and the md5 differs
    renamed = [("nvs2",) + SLOTS_6M[0][1:]] + SLOTS_6M[1:]
    assert board_flash.moved_store(_table(SLOTS_6M), _table(renamed, md5=False)) \
        is None


class _Board(_Esptool):
    """esptool with a board behind it: `read_flash` writes the table the board
    holds to the file named last."""

    def __init__(self, table, codes=()):
        super().__init__(codes)
        self.table = table

    def call(self, cmd, env=None):
        rc = super().call(cmd)
        if "read_flash" in cmd and not rc:
            Path(cmd[-1]).write_bytes(self.table)
        return rc


def _flash_over(monkeypatch, tmp_path, board_table, image_entries, codes=(), **kw):
    """Flash the P4 with an image whose table is `image_entries` onto a board
    holding `board_table`, its store holding its code area (the one-slot
    tests below read that)."""
    fake = _Board(board_table, codes)
    monkeypatch.setattr(board_flash, "subprocess", fake)
    monkeypatch.setattr(board_flash, "_arealess_store", lambda *a, **k: (None, 0))
    monkeypatch.setattr(board_flash, "ROOT", tmp_path)
    fl = board_config.load(P4)["flash"]
    path = tmp_path / fl["image"]
    path.parent.mkdir(parents=True, exist_ok=True)
    at = board_flash.table_offset(P4) - int(fl["offset"], 0)
    path.write_bytes((b"\xe9" * at) + _table(image_entries) + b"\xe9" * 64)
    return board_flash.flash(str(P4), "/dev/fake", verify=False, **kw), fake


def test_a_flash_that_moves_the_store_erases_its_first_blocks_before_it_writes(
        monkeypatch, tmp_path, capsys):
    rc, fake = _flash_over(monkeypatch, tmp_path, _table(SLOTS_4M), SLOTS_6M)
    assert rc == 0
    assert _verbs(fake.calls) == ["read_flash", "erase_region", "erase_region",
                                  "write_flash"]
    read, otadata, store, write = fake.calls
    assert read[-3:-1] == ["0x8000", "0xc00"]
    assert otadata[-2:] == ["0x1d000", "0x2000"]
    assert store[-3:] == ["erase_region", "0xc10000", "0x2000"]
    assert store[store.index("--after") + 1] == "no_reset"
    assert "moves the store" in capsys.readouterr().out


def test_a_flash_over_the_same_table_keeps_the_store(monkeypatch, tmp_path):
    rc, fake = _flash_over(monkeypatch, tmp_path, _table(SLOTS_6M), SLOTS_6M)
    assert rc == 0
    assert _verbs(fake.calls) == ["read_flash", "erase_region", "write_flash"]


ONE_SLOT_S3 = [("nvs", 1, 2, 0x9000, 0x14000), ("otadata", 1, 0, 0x1D000, 0x2000),
               ("factory", 0, 0x00, 0x20000, 0x140000),
               ("ota_0", 0, 0x10, 0x160000, 0x800000),
               ("vfs", 1, 0x81, 0x9A0000, 0x660000)]
ONE_SLOT_P4 = [("nvs", 1, 2, 0x11000, 0xC000), ("otadata", 1, 0, 0x1D000, 0x2000),
               ("factory", 0, 0x00, 0x20000, 0x140000),
               ("ota_0", 0, 0x10, 0x160000, 0x880000),
               ("pmem", 1, 0x40, 0xA00000, 0x20000)]


def _lfs_head(blocks):
    """A LittleFS of `blocks` blocks holding a file, its first two blocks."""
    from tools import store_image
    fs = store_image._fs(blocks)
    with fs.open("/x", "wb") as f:
        f.write(b"x" * 9000)
    return bytes(fs.context.buffer[:board_flash.STORE_ERASE])


class _Store(_Board):
    """A board answering its table, and `head` for a read of the store."""

    def __init__(self, table, head):
        super().__init__(table)
        self.head = head

    def call(self, cmd, env=None):
        rc = super().call(cmd)
        if "read_flash" in cmd and cmd[-2] == hex(board_flash.STORE_ERASE):
            Path(cmd[-1]).write_bytes(self.head)
        return rc


def _flash_one_slot(monkeypatch, tmp_path, board_dir, entries, head, chip_mb=16):
    fake = _Store(_table(entries), head)
    monkeypatch.setattr(board_flash, "subprocess", fake)
    monkeypatch.setattr(board_flash, "ROOT", tmp_path)
    fl = board_config.load(board_dir)["flash"]
    path = tmp_path / fl["image"]
    path.parent.mkdir(parents=True, exist_ok=True)
    at = board_flash.table_offset(board_dir) - int(fl["offset"], 0)
    boot = b"\xe9\x03\x02" + bytes([{16: 0x40, 32: 0x50}[chip_mb]])  # a bootloader's header
    path.write_bytes(boot + b"\xe9" * (at - 4) + _table(entries) + b"\xe9" * 64)
    return board_flash.flash(str(board_dir), "/dev/fake", verify=False), fake


@pytest.mark.parametrize("board_dir, entries, at, blocks, chip_mb", [
    (GUITION, ONE_SLOT_S3, 0x9A0000, 0x660000 // 4096, 16),
    (GUITION_P4, ONE_SLOT_P4, 0xA20000, (0x1000000 - 0xA20000) // 4096, 16),
    (P4, ONE_SLOT_P4, 0xA20000, (0x2000000 - 0xA20000) // 4096, 32)])
def test_a_one_slot_store_without_its_code_area_is_made_new(
        monkeypatch, tmp_path, capsys, board_dir, entries, at, blocks, chip_mb):
    rc, fake = _flash_one_slot(monkeypatch, tmp_path, board_dir, entries,
                               _lfs_head(blocks), chip_mb)
    assert rc == 0
    assert _verbs(fake.calls) == ["read_flash", "read_flash", "erase_region",
                                  "erase_region", "write_flash"]
    assert fake.calls[1][-3] == hex(at)
    assert fake.calls[3][-3:] == ["erase_region", hex(at), "0x2000"]
    assert "has no code area" in capsys.readouterr().out


@pytest.mark.parametrize("head", ["area", "grown", "blank"])
def test_a_one_slot_store_with_its_area_or_none_yet_is_kept(
        monkeypatch, tmp_path, head):
    from tools import store_image
    blocks = 0x660000 // 4096
    first, _most = store_image.lfs_blocks(blocks, board_config.code_floor_kib(GUITION))
    heads = {"area": _lfs_head(first), "grown": _lfs_head(blocks - 1),
             "blank": b"\xff" * board_flash.STORE_ERASE}
    rc, fake = _flash_one_slot(monkeypatch, tmp_path, GUITION, ONE_SLOT_S3, heads[head])
    assert rc == 0
    assert _verbs(fake.calls) == ["read_flash", "read_flash", "erase_region", "write_flash"]


def test_the_superblock_count_is_the_latest_grow():
    from tools import store_image
    fs = store_image._fs(1248)
    with fs.open("/a", "wb") as f:
        f.write(b"a" * 5000)
    fs.fs_grow(1300)
    assert store_image.superblock_count(bytes(fs.context.buffer[:0x2000])) == 1300
    assert store_image.superblock_count(b"\xff" * 0x2000) is None
    assert store_image.superblock_count(b"\x00" * 0x2000) is None


def test_a_flash_onto_a_blank_chip_erases_the_new_store_too(
        monkeypatch, tmp_path):
    _rc, fake = _flash_over(monkeypatch, tmp_path, b"\xff" * 0xC00, SLOTS_6M)
    assert _verbs(fake.calls).count("erase_region") == 2


def test_a_board_whose_table_cannot_be_read_is_not_written(
        monkeypatch, tmp_path):
    rc, fake = _flash_over(monkeypatch, tmp_path, b"", SLOTS_6M, codes=[2])
    assert rc == 2 and _verbs(fake.calls) == ["read_flash"]


def test_an_image_without_a_table_is_flashed_as_before(monkeypatch, tmp_path):
    """An app-only image has no table to compare; nothing is read."""
    _rc, fake = _flash(monkeypatch, tmp_path, P4)
    assert _verbs(fake.calls) == ["erase_region", "write_flash"]


CORE_6M = SLOTS_6M + [("coredump", 1, 3, 0xC10000, 0x20000)]


def test_a_flash_that_adds_the_coredump_partition_erases_it_and_moves_the_store(
        monkeypatch, tmp_path, capsys):
    rc, fake = _flash_over(monkeypatch, tmp_path, _table(SLOTS_6M), CORE_6M)
    assert rc == 0
    assert _verbs(fake.calls) == ["read_flash", "erase_region", "erase_region",
                                  "erase_region", "write_flash"]
    _read, _otadata, store, core, _write = fake.calls
    assert store[-3:] == ["erase_region", "0xc30000", "0x2000"]
    assert core[-3:] == ["erase_region", "0xc10000", "0x20000"]
    assert core[core.index("--after") + 1] == "no_reset"
    assert "coredump partition at 0xc10000+0x20000" in capsys.readouterr().out


def test_a_flash_over_the_same_coredump_partition_keeps_its_dump(monkeypatch, tmp_path):
    rc, fake = _flash_over(monkeypatch, tmp_path, _table(CORE_6M), CORE_6M)
    assert rc == 0
    assert _verbs(fake.calls) == ["read_flash", "erase_region", "write_flash"]


PMEM_6M = CORE_6M + [("pmem", 1, 0x40, 0xC30000, 0x20000)]


def test_a_flash_that_adds_the_pmem_log_erases_it_and_moves_the_store(
        monkeypatch, tmp_path, capsys):
    """No record of the old store's carts outlives the store
    (native/moy_store/moy_plog.h)."""
    rc, fake = _flash_over(monkeypatch, tmp_path, _table(CORE_6M), PMEM_6M)
    assert rc == 0
    assert _verbs(fake.calls) == ["read_flash", "erase_region", "erase_region",
                                  "erase_region", "write_flash"]
    _read, _otadata, store, log, _write = fake.calls
    assert store[-3:] == ["erase_region", "0xc50000", "0x2000"]
    assert log[-3:] == ["erase_region", "0xc30000", "0x20000"]
    assert "pmem log at 0xc30000+0x20000" in capsys.readouterr().out


def test_a_flash_over_the_same_pmem_log_keeps_it(monkeypatch, tmp_path):
    rc, fake = _flash_over(monkeypatch, tmp_path, _table(PMEM_6M), PMEM_6M)
    assert rc == 0
    assert _verbs(fake.calls) == ["read_flash", "erase_region", "write_flash"]


# ---- NVS is kept --------------------------------------------------------------
#
# The merged image is 0xFF over NVS: written whole, every cable flash forgot
# the paired Bluetooth keyboard. Over a board whose table places NVS where the
# image's does, the image goes on in two pieces that leave NVS unwritten.


class _Writer(_Board):
    """`_Board` that also keeps, per write_flash, the (offset, bytes) pairs it
    was handed: the pieces live in a directory the flash removes after."""

    def __init__(self, table, codes=()):
        super().__init__(table, codes)
        self.writes = []

    def call(self, cmd, env=None):
        if "write_flash" in cmd:
            pairs = cmd[cmd.index("write_flash") + 1:]
            self.writes.append([(int(pairs[i], 0), Path(pairs[i + 1]).read_bytes())
                                for i in range(0, len(pairs), 2)])
        return super().call(cmd, env)


def _flash_whole(monkeypatch, tmp_path, board_table, image_entries, **kw):
    """Flash the P4 with a merged image reaching past NVS (0x9000+0x4000), each
    byte of NVS's range in it marked, onto a board holding `board_table`,
    its store holding its code area."""
    fake = _Writer(board_table)
    monkeypatch.setattr(board_flash, "subprocess", fake)
    monkeypatch.setattr(board_flash, "_arealess_store", lambda *a, **k: (None, 0))
    monkeypatch.setattr(board_flash, "ROOT", tmp_path)
    fl = board_config.load(P4)["flash"]
    base = int(fl["offset"], 0)
    image = bytearray(b"\xe9" * (0x20000 - base))
    image[0x8000 - base:0x8000 - base + board_flash.PT_SIZE] = _table(image_entries)
    image[0x9000 - base:0xD000 - base] = b"\xff" * 0x4000
    path = tmp_path / fl["image"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(image))
    kw.setdefault("new_table", True)
    rc = board_flash.flash(str(P4), "/dev/fake", verify=False, **kw)
    return rc, fake, base, bytes(image)


def _covers(write, lo, hi):
    return any(at < hi and lo < at + len(blob) for at, blob in write)


def test_a_flash_over_the_same_nvs_writes_the_image_around_it(
        monkeypatch, tmp_path, capsys):
    rc, fake, base, image = _flash_whole(monkeypatch, tmp_path,
                                         _table(SLOTS_6M), SLOTS_6M)
    assert rc == 0
    assert _verbs(fake.calls) == ["read_flash", "erase_region", "write_flash"]
    (write,) = fake.writes
    assert not _covers(write, 0x9000, 0xD000)
    # everything else of the image lands where the whole image would
    assert write == [(base, image[:0x9000 - base]),
                     (0xD000, image[0xD000 - base:])]
    out = fake.calls[-1]
    assert out[out.index("--after") + 1] == "hard_reset"
    assert "NVS at 0x9000+0x4000 is kept" in capsys.readouterr().out


@pytest.mark.parametrize("board_table", [
    _table([("nvs", 1, 2, 0x9000, 0x6000)] + SLOTS_6M[1:]),   # resized
    _table([("nvs", 1, 2, 0xA000, 0x3000)] + SLOTS_6M[1:]),   # moved
    b"\xff" * 0xC00,                                           # a blank chip
], ids=["resized", "moved", "blank"])
def test_a_flash_over_another_nvs_writes_it_whole_and_says_so(
        monkeypatch, tmp_path, capsys, board_table):
    rc, fake, base, image = _flash_whole(monkeypatch, tmp_path, board_table,
                                         SLOTS_6M)
    assert rc == 0
    assert fake.writes == [[(base, image)]]
    assert "NVS is reset" in capsys.readouterr().out


def test_wipe_nvs_writes_the_image_over_a_matching_nvs(
        monkeypatch, tmp_path, capsys):
    rc, fake, base, image = _flash_whole(monkeypatch, tmp_path,
                                         _table(SLOTS_6M), SLOTS_6M,
                                         wipe_nvs=True)
    assert rc == 0 and fake.writes == [[(base, image)]]
    assert _covers(fake.writes[0], 0x9000, 0xD000)
    assert "NVS is reset (--wipe-nvs)" in capsys.readouterr().out


def test_main_passes_wipe_nvs(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(board_flash, "flash",
                        lambda *a, **kw: seen.append(kw) or 0)
    argv = ["board_flash.py", "flash", str(P4), "--port", "/dev/fake"]
    board_flash.main(argv)
    board_flash.main(argv + ["--wipe-nvs"])
    assert [kw["wipe_nvs"] for kw in seen] == [False, True]


def _nvs_rows():
    for sdk in sorted((ROOT / "firmware").glob("*/boards/*/sdkconfig.board")):
        cfg = sdk.read_text()
        name = re.search(r'CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="([^"]+)"',
                         cfg).group(1)
        rows = [[c.strip() for c in line.split("#", 1)[0].split(",")]
                for line in (sdk.parent / name).read_text().splitlines()
                if line.split("#", 1)[0].strip()]
        yield pytest.param(sdk.parents[2],
                           [r for r in rows if r[1:3] == ["data", "nvs"]],
                           id=sdk.parents[2].name)


@pytest.mark.parametrize("board_dir,nvs", list(_nvs_rows()))
def test_every_board_s_nvs_lies_where_the_flash_can_write_around_it(
        board_dir, nvs):
    """One `nvs` on whole sectors, after the image's start: the first piece is
    the bootloader and the table, the second everything from otadata on."""
    fl = board_config.load(board_dir).get("flash")
    if not fl:
        pytest.skip("no cable flash")
    (row,) = nvs
    off, size = int(row[3], 0), int(row[4], 0)
    assert row[0] == "nvs"
    assert off % board_flash.SECTOR == 0 and size % board_flash.SECTOR == 0
    assert int(str(fl["offset"]), 0) < board_flash.table_offset(board_dir) < off


ZERO = ROOT / "firmware" / "seeed_xiao_esp32s3_zero"
C3_ZERO = ROOT / "firmware" / "esp32c3_zero"


@pytest.mark.parametrize("board_dir,addon", [(ZERO, False), (C3_ZERO, False)], ids=["zero", "c3-zero"])
def test_a_zero_s_cable_flash_installs_its_add_on_and_its_carts(
        monkeypatch, tmp_path, board_dir, addon):
    """A cable flash is how a Zero's page and its official carts follow its
    image (the C3 has no OTA); both speak a bare REPL, so the install goes
    over it, into the carts folder their store host serves
    (device/zero_host.py): the add-on where the board keeps one (none:
    both Zeros' consoles are online, `[web] console`), then the official carts, then one
    reset, after the board's boot is left alone: opened while it boots, a
    Zero's USB-Serial/JTAG wedged."""
    sys.path.insert(0, str(ROOT / "device"))
    import zero_host
    assert board_config.load(board_dir)["flash"]["addon"] == zero_host.CARTS_DIR
    got = []
    monkeypatch.setattr(board_flash, "_let_boot", lambda p: got.append(("boot", p)))
    monkeypatch.setattr(board_flash, "install_addon",
                        lambda d, p, reset=True: got.append(("addon", d, p, reset)) or 0)
    monkeypatch.setattr(board_flash, "install_carts",
                        lambda d, p, reset=True: got.append(("carts", d, p, reset)) or 0)
    rc, fake = _flash(monkeypatch, tmp_path, board_dir)
    want = [("boot", "/dev/fake")]
    if addon:
        want.append(("addon", str(board_dir), "/dev/fake", False))
    want.append(("carts", str(board_dir), "/dev/fake", True))
    assert rc == 0 and got == want
    assert _verbs(fake.calls)[-1] == "write_flash"


@pytest.mark.parametrize("verb", ["addon", "carts"])
@pytest.mark.parametrize("flag,reset", [([], True), (["--no-reset"], False)])
def test_an_install_verb_resets_unless_told_not_to(monkeypatch, verb, flag, reset):
    got = []
    monkeypatch.setattr(board_flash, "install_" + verb,
                        lambda d, p, reset=True: got.append(reset) or 0)
    assert board_flash.main(["board_flash.py", verb, str(C3_ZERO),
                             "--port", "/dev/fake"] + flag) == 0
    assert got == [reset]


def test_a_failed_write_installs_no_add_on(monkeypatch, tmp_path):
    got = []
    monkeypatch.setattr(board_flash, "install_addon",
                        lambda d, p, reset=True: got.append(d) or 0)
    monkeypatch.setattr(board_flash, "install_carts",
                        lambda d, p, reset=True: got.append(d) or 0)
    rc, _ = _flash(monkeypatch, tmp_path, C3_ZERO, codes=[1])
    assert rc == 1 and got == []


def test_the_console_boards_install_theirs_through_the_dev_channel():
    for board_dir in (TDECK, P4, GUITION, GUITION_P4, ELECROW_P4):
        assert "addon" not in board_config.load(board_dir)["flash"], board_dir


# -- the cable install's deadlines ------------------------------------------------


class _Mpremote:
    """Stands in for `subprocess` inside board_flash's REPL installs: records
    each mpremote argv and its deadline, and answers `answer(argv)` -- a
    CompletedProcess, or None for a call that never returns."""

    TimeoutExpired = subprocess.TimeoutExpired

    def __init__(self, answer):
        self.calls = []
        self._answer = answer

    def run(self, cmd, capture_output=False, text=False, timeout=None):
        args = cmd[cmd.index("connect") + 2:]
        self.calls.append((args, timeout))
        got = self._answer(args)
        if got is None:
            raise subprocess.TimeoutExpired(cmd, timeout)
        return got


def _done(stdout=""):
    return subprocess.CompletedProcess([], 0, stdout, "")


def _addon_pack(monkeypatch, tmp_path, size):
    folder = tmp_path / "web_console_0123456789ab.moy"
    folder.mkdir()
    (folder / "moybyte_web.pack").write_bytes(b"\0" * size)
    monkeypatch.setattr(board_flash, "addon_folder", lambda _d, _out: str(folder))


@pytest.mark.parametrize("verb", ["install_addon", "install_carts"])
def test_a_wedged_port_is_a_named_failure_not_a_hang(monkeypatch, tmp_path, capsys, verb):
    """2026-11-17: an open of a wedged USB-Serial/JTAG never returned and held
    a cable flash for 45 minutes. The REPL probe has a short deadline, and
    running out of it names the port and the cure."""
    _addon_pack(monkeypatch, tmp_path, 1024)
    fake = _Mpremote(lambda _args: None)
    monkeypatch.setattr(board_flash, "subprocess", fake)
    assert getattr(board_flash, verb)(str(C3_ZERO), "/dev/fake") == 1
    assert fake.calls == [(["exec", "pass"], board_flash.PROBE_S)]
    out = capsys.readouterr().out
    assert "no answer from /dev/fake after %d s: unplug and replug the board" \
        % board_flash.PROBE_S in out


def test_every_call_of_the_add_on_s_install_has_a_deadline_the_copy_a_long_one(
        monkeypatch, tmp_path, capsys):
    size = 1900 * 1024
    _addon_pack(monkeypatch, tmp_path, size)

    def answer(args):
        return _done("MOYOK" if args[0] == "exec" and "assert" in args[1] else "")
    fake = _Mpremote(answer)
    monkeypatch.setattr(board_flash, "subprocess", fake)
    assert board_flash.install_addon(str(C3_ZERO), "/dev/fake") == 0
    verbs = [(a[0], t) for a, t in fake.calls]
    assert verbs[0] == ("exec", board_flash.PROBE_S)
    copy = [t for v, t in verbs if v == "cp"]
    assert copy == [board_flash.EXEC_S + size // board_flash.COPY_RATE]
    assert all(t for _v, t in verbs), "every call has a deadline"


def test_a_copy_that_stops_answering_fails_by_name(monkeypatch, tmp_path, capsys):
    _addon_pack(monkeypatch, tmp_path, 4096)
    fake = _Mpremote(lambda args: None if args[0] == "cp" else _done())
    monkeypatch.setattr(board_flash, "subprocess", fake)
    assert board_flash.install_addon(str(C3_ZERO), "/dev/fake") == 1
    assert "no answer from /dev/fake after %d s" % board_flash.EXEC_S \
        in capsys.readouterr().out


def test_the_official_carts_install_keeps_what_the_store_s_re_seed_keeps(
        monkeypatch, tmp_path):
    """install_carts over a REPL, played by the VM's store: a cart the store
    holds at an older version is replaced, its saves and config kept and the
    rest of its old folder gone, a torn one is replaced whole, and a current
    one is left; the store's own `seed_version` and `seed_room` (moy_seed.h)
    decide each, so the tool keeps no list of its own."""
    import json
    import shutil
    from unix_mp import require_unix_mp
    exe = require_unix_mp("moy_store", why="the cart install over the VM's store.")
    seeds, root = tmp_path / "seeds", tmp_path / "store" / "carts"
    for name, ver in (("moybyte.old.moy", 3), ("moybyte.torn.moy", 3),
                      ("moybyte.same.moy", 2)):
        d = seeds / name
        d.mkdir(parents=True)
        (d / "manifest.json").write_text(json.dumps({"title": name, "version": ver}))
        (d / "main.py").write_text("new = %d\n" % ver)
        (d / "config.json").write_text('{"tree": 1}')
    held = {"moybyte.old.moy": {"manifest.json": '{"version": 2}', "main.py": "old",
                                "gone.py": "x", "pmem.bin": "[7]",
                                "config.json": '{"kid": 1}'},
            "moybyte.torn.moy": {"manifest.json": '{"version": 2', "main.py": "old",
                                 "pmem.bin": "[1]"},
            "moybyte.same.moy": {"manifest.json": '{"version": 2}', "main.py": "same"}}
    for name, files in held.items():
        (root / name).mkdir(parents=True)
        for f, text in files.items():
            (root / name / f).write_text(text)
    board = tmp_path / "board"
    board.mkdir()
    (board / "board.toml").write_text(
        '[board]\nota = "t"\n[flash]\naddon = %s\n[roster]\nimage = "core"\n'
        % json.dumps(str(root)))

    def mpremote(port, *args, timeout=None):
        if args[0] == "exec":
            return subprocess.run([exe, "-X", "heapsize=8M", "-c", args[1]],
                                  capture_output=True, text=True, timeout=120)
        if args[0] == "cp":
            src, dest = Path(args[2]), Path(args[3][1:])
            shutil.copytree(str(src), str(dest / src.name))
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(board_flash, "_mpremote", mpremote)
    monkeypatch.setattr(board_flash, "_await_repl", lambda *a: True)
    monkeypatch.setattr(board_flash, "_reserve", lambda: 0)
    assert board_flash.install_carts(board, "port", seeds=seeds) == 0

    def tree(name):
        return {p.name: p.read_text() for p in (root / name).iterdir()}
    assert tree("moybyte.old.moy") == {
        "manifest.json": (seeds / "moybyte.old.moy" / "manifest.json").read_text(),
        "main.py": "new = 3\n", "pmem.bin": "[7]", "config.json": '{"kid": 1}'}
    assert tree("moybyte.torn.moy") == {
        p.name: p.read_text() for p in (seeds / "moybyte.torn.moy").iterdir()}
    assert tree("moybyte.same.moy") == held["moybyte.same.moy"]
    assert sorted(p.name for p in root.parent.iterdir()) == ["carts", "install"]
    assert not list((root.parent / "install").iterdir())


# -- whose image a flash writes (board_flash.py, THE IMAGE IS THIS CHECKOUT'S) --------


def _git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A main checkout with a worktree, each with a P4 image built from its
    HEAD: (the main checkout, the worktree, HEAD)."""
    main, wt = tmp_path / "main", tmp_path / "wt"
    main.mkdir()
    _git(main, "init", "-q")
    _git(main, "commit", "-q", "--allow-empty", "-m", "a")
    _git(main, "worktree", "add", "-q", str(wt))
    head = _git(wt, "rev-parse", "HEAD")
    for root in (main, wt):
        _stamp(root, head[:8])
    monkeypatch.setattr(board_flash, "ROOT", wt)
    return main, wt, head


def _stamp(root, commit):
    image = root / board_config.load(P4)["flash"]["image"]
    image.parent.mkdir(parents=True, exist_ok=True)
    image.write_bytes(b"\xe9")
    stamp = image.parent / "ota_build.json"
    if commit is None:
        stamp.unlink()
    else:
        stamp.write_text(json.dumps({"commit": commit}))


def test_an_image_of_this_checkout_is_flashed_changed_tree_or_not(tree):
    _main, wt, head = tree
    assert board_flash.refusal(P4) == ""
    _stamp(wt, head[:8] + "+")
    assert board_flash.refusal(P4) == ""


@pytest.mark.parametrize("built", ["3178ae9f", "3178ae9f+", None])
def test_another_commit_s_image_is_refused_until_the_flash_names_it(tree, built):
    _main, wt, head = tree
    _stamp(wt, built)
    why = board_flash.refusal(P4)
    named = (built or "?").rstrip("+")
    assert named in why and head[:9] in why and "--image-of %s" % named in why
    assert board_flash.refusal(P4, image_of=named) == ""
    assert "not from 0123456789" in board_flash.refusal(P4, image_of="0123456789")
    if built:
        assert board_flash.refusal(P4, image_of=named + "00112233") == ""    # the whole name
        assert board_flash.refusal(P4, image_of="317") != ""


def test_a_main_checkout_with_worktrees_flashes_only_when_told(tree):
    main, _wt, _head = tree
    assert "main checkout" in board_flash.refusal(P4, root=main)
    assert board_flash.refusal(P4, main=True, root=main) == ""


def test_a_refused_flash_opens_no_port(tree, monkeypatch):
    _main, wt, _head = tree
    _stamp(wt, "3178ae9f")

    def opened(*a, **k):
        raise AssertionError("the port was opened")
    monkeypatch.setattr(board_flash, "_verify_identity", opened)
    monkeypatch.setattr(board_flash, "_esptool", opened)
    with pytest.raises(SystemExit, match="not flashed: .*3178ae9f"):
        board_flash.main(["board_flash.py", "flash", str(P4), "--port", "/dev/fake"])


def test_a_board_keeps_its_table_unless_the_flash_says_new(monkeypatch, tmp_path):
    """Refused before anything is erased, and the board is started again."""
    old = [r for r in ONE_SLOT_P4 if r[0] != "factory"]
    with pytest.raises(SystemExit, match="--new-table"):
        _flash_over(monkeypatch, tmp_path, _table(ONE_SLOT_P4), old)
    calls = board_flash.subprocess.calls
    assert not [c for c in calls if "erase_region" in c or "write_flash" in c]
    assert "read_mac" in calls[-1] and "hard_reset" in calls[-1]
    rc, fake = _flash_over(monkeypatch, tmp_path, _table(ONE_SLOT_P4), old, new_table=True)
    assert rc == 0 and _verbs(fake.calls)[-1] == "write_flash"
