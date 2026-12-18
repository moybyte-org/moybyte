"""The installer's pure C, executed (`native/moy_installer`): the manifest's
judge, the install's order of operations and the boot ladder.

The order is the installer's whole safety argument (moy_install.h, THE ORDER
IS THE INVARIANT), so it is held as a state machine: a model console (one
slot, the next boot's target, the staged copy) behind the operations the
board's port supplies, and the run cut after EVERY operation, as a power cut
would, and failed at every operation, as a dead card, a dropped network or a
flash error would, for both sources: a card's image, hashed whole before the
erase, and the network's, read once as it streams. After each, the next boot
must be the installer's unless the slot holds the whole verified image, and a
second run from what the cut left must install it.

The C is compiled here with the host's compiler against the same sources a
board links, with `moy_ota.c`'s net layer stubbed
(`tests/moy_installer_harness/net_stub.c`). What stays on glass: the flash and
its erase, `esp_image_verify`, the bootloader's otadata, the card, the
station and the download (native/moy_installer/README.md).
"""

import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from test_ota_signing import TEST_N, sign_with_test_key  # noqa: E402

INSTALLER = ROOT / "native" / "moy_installer"
HARNESS = ROOT / "tests" / "moy_installer_harness"
CACHE = ROOT / ".build" / "moy_installer_c"
SOURCES = [INSTALLER / "moy_install.c",
           ROOT / "native" / "moy_net" / "moy_ota.c",
           ROOT / "native" / "moy_spine" / "moy_json.c",
           ROOT / "native" / "moy_spine" / "moy_sha256.c", HARNESS / "net_stub.c"]
CFLAGS = ["-std=c11", "-Wall", "-Wextra", "-Werror", "-O1", "-fPIC", "-shared",
          "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections"]
INCLUDES = [INSTALLER, ROOT / "native" / "moy_net", ROOT / "native" / "moy_spine",
            ROOT / "native" / "moy_kernel"]
EXPORTS = ("{ global: moy_install_*; moy_ota_key_hex; moy_ota_release_url; local: *; };\n")


def _cc():
    return os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")


def _build():
    cc = _cc()
    if cc is None:
        return None, "no C compiler (tried $CC, cc, gcc)"
    h = hashlib.sha256()
    for path in SOURCES + sorted(INSTALLER.glob("*.h")):
        h.update(path.read_bytes())
    h.update(" ".join(CFLAGS).encode())
    lib = CACHE / ("moy_installer-%s.so" % h.hexdigest()[:16])
    if lib.exists():
        return str(lib), None
    CACHE.mkdir(parents=True, exist_ok=True)
    script = CACHE / ("exports-%d.map" % os.getpid())
    script.write_text(EXPORTS)
    tmp = "%s.tmp%d" % (lib, os.getpid())
    cmd = ([cc] + CFLAGS + ["-Wl,--version-script=%s" % script]
           + ["-I%s" % d for d in INCLUDES] + [str(s) for s in SOURCES] + ["-o", tmp])
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except OSError as exc:
        return None, "cannot run %s (%s)" % (cc, exc)
    finally:
        script.unlink()
    if proc.returncode != 0:
        raise RuntimeError("the installer's C did not build:\n%s\n%s"
                           % (" ".join(cmd), proc.stderr))
    os.replace(tmp, lib)
    return str(lib), None


_LIB, _WHY = _build()


@pytest.fixture(scope="module")
def lib():
    if _LIB is None:
        text = "the installer's C did not run: %s" % _WHY
        if os.environ.get("CI"):
            pytest.fail(text)
        warnings.warn(UserWarning(text), stacklevel=2)
        pytest.skip(text)
    c = ctypes.CDLL(_LIB)
    c.moy_ota_key_hex.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p]
    c.moy_install_judge.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p,
                                    ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                                    ctypes.c_char_p, ctypes.c_size_t]
    c.moy_install_restore.argtypes = [ctypes.c_int, ctypes.c_uint32, ctypes.c_uint32]
    c.moy_install_channel_url.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p,
                                          ctypes.c_char_p, ctypes.c_size_t]
    c.moy_install_offer.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p,
                                    ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p,
                                    ctypes.c_char_p, ctypes.c_size_t]
    c.moy_ota_release_url.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p,
                                      ctypes.c_char_p]
    c.moy_install_run.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32,
                                  ctypes.c_char_p, ctypes.c_size_t]
    return c


# moy_install.h, restated where Python needs them; the tests
# below fail on any drift.
CHUNK, SECTOR = 0x10000, 0x1000
DONE, REFUSED, FAILED, BAD, LOW = 0, 1, 2, 3, 4
TO_INSTALLER, TO_SLOT = 0, 1
SLOT_NONE, SLOT_NEW, SLOT_PENDING, SLOT_VALID, SLOT_INVALID, SLOT_ABORTED = range(6)
BOOT, RETRY, WAIT = 0, 1, 2


class Want(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("sha", ctypes.c_uint8 * 32)]


_I = ctypes.c_int
_V = ctypes.c_void_p
_U32 = ctypes.c_uint32
_Z = ctypes.c_size_t
_BP = ctypes.POINTER(ctypes.c_uint8)
SRC_READ = ctypes.CFUNCTYPE(_I, _V, _U32, _BP, _Z)
ERASE = ctypes.CFUNCTYPE(_I, _V, _U32, _U32)
WRITE = ctypes.CFUNCTYPE(_I, _V, _U32, _BP, _Z)
READ = ctypes.CFUNCTYPE(_I, _V, _U32, _BP, _Z)
VERIFY = ctypes.CFUNCTYPE(_I, _V, _U32)
BOOTF = ctypes.CFUNCTYPE(_I, _V, _I)
CONSUME = ctypes.CFUNCTYPE(None, _V)
FRESH = ctypes.CFUNCTYPE(_I, _V)
POWER = ctypes.CFUNCTYPE(_I, _V)
HSTART = ctypes.CFUNCTYPE(None, _V)
HADD = ctypes.CFUNCTYPE(None, _V, _BP, _Z)
HEND = ctypes.CFUNCTYPE(None, _V, _BP)
PROG = ctypes.CFUNCTYPE(None, _V, _I, _I)


class Ops(ctypes.Structure):
    _fields_ = [("ctx", _V), ("slot_size", _U32), ("stream", _I), ("src_read", SRC_READ), ("erase", ERASE),
                ("write", WRITE), ("read", READ), ("verify", VERIFY), ("boot", BOOTF),
                ("consume", CONSUME), ("fresh", FRESH), ("power_low", POWER),
                ("hash_start", HSTART), ("hash_add", HADD), ("hash_end", HEND),
                ("progress", PROG), ("buf", _BP)]


class Console:
    """The model: one slot of flash, the next boot's target, the staged copy
    and the ABORTED image's boot count, as a power cut leaves them. `cut`
    stops the world after that many operations (every later one fails and
    changes nothing); `fail` makes that one operation fail and the run go on
    from its answer."""

    def __init__(self, image, slot_size=0x40000, old=b"\xe9OLD" * 1000, stream=False,
                 served=None):
        self.image = image
        self.stream = stream
        self.served = image if served is None else served   # what the source hands out
        self.slot = bytearray(b"\xff" * slot_size)
        self.slot[:len(old)] = old
        self.slot_size = slot_size
        self.boot = TO_SLOT
        self.staged = True
        self.given = 1
        self.touched = False
        self.low = False
        self.calls = []
        self.violations = []
        self.cut = None
        self.fail = None
        self.fail_verify = False
        self.progress = []
        self.next_off = 0

    def _op(self, name):
        """Whether operation `name` runs: False once cut, or for the one failed."""
        self.calls.append(name)
        n = len(self.calls)
        if self.cut is not None and n > self.cut:
            return False
        if self.fail is not None and n == self.fail:
            return False
        return True

    def slot_holds_image(self):
        return bytes(self.slot[:len(self.image)]) == self.image

    def ops(self):
        buf = (ctypes.c_uint8 * CHUNK)()
        hasher = [None]

        def src_read(_c, off, b, n):
            if not self._op("src_read") or not self.staged:
                return -1
            if self.stream:
                if off != self.next_off:
                    self.violations.append("a stream read out of order at %d" % off)
                self.next_off = off + n
            ctypes.memmove(b, self.served[off:off + n], n)
            return 0

        def erase(_c, off, n):
            if not self._op("erase"):
                return -1
            if self.boot != TO_INSTALLER:
                self.violations.append("erase with the boot at the slot")
            assert off % SECTOR == 0 and n % SECTOR == 0
            self.touched = True
            self.slot[off:off + n] = b"\xff" * n
            return 0

        def write(_c, off, b, n):
            if not self._op("write"):
                return -1
            if self.boot != TO_INSTALLER:
                self.violations.append("write with the boot at the slot")
            data = ctypes.string_at(b, n)
            if any(x != 0xFF for x in self.slot[off:off + n]):
                self.violations.append("write over unerased flash at %d" % off)
            self.slot[off:off + n] = data
            return 0

        def read(_c, off, b, n):
            if not self._op("read"):
                return -1
            ctypes.memmove(b, bytes(self.slot[off:off + n]), n)
            return 0

        def verify(_c, n):
            if not self._op("verify") or self.fail_verify:
                return -1
            return 0 if bytes(self.slot[:n]) == self.image else -1

        def boot(_c, to):
            if not self._op("boot"):
                return -1
            if to == TO_SLOT and not self.slot_holds_image():
                self.violations.append("boot pointed at a slot without the image")
            self.boot = to
            return 0

        def consume(_c):
            if not self._op("consume"):
                return
            if self.boot != TO_SLOT:
                self.violations.append("staged copy consumed before the boot moved")
            self.staged = False

        def fresh(_c):
            if not self._op("fresh"):
                return -1
            self.given = 0
            return 0

        def power_low(_c):
            return 1 if self.low else 0

        def hstart(_c):
            hasher[0] = hashlib.sha256()

        def hadd(_c, p, n):
            hasher[0].update(ctypes.string_at(p, n))

        def hend(_c, out):
            ctypes.memmove(out, hasher[0].digest(), 32)

        def prog(_c, stage, permille):
            self.progress.append((stage, permille))

        keep = [SRC_READ(src_read), ERASE(erase), WRITE(write), READ(read), VERIFY(verify),
                BOOTF(boot), CONSUME(consume), FRESH(fresh), POWER(power_low), HSTART(hstart),
                HADD(hadd), HEND(hend), PROG(prog)]
        self.next_off = 0
        o = Ops(None, self.slot_size, 1 if self.stream else 0, *keep, ctypes.cast(buf, _BP))
        o._keep = (keep, buf)
        return o


def manifest(image, board="guition_p4", **over):
    m = {"board": board, "channel": "beta", "version": 9, "label": "v9",
         "size": len(image), "sha256": hashlib.sha256(image).hexdigest(),
         "url": "https://os.moybyte.com/releases/firmware-beta/x.bin",
         "filename": "x.bin", "layout": "0" * 16}
    m.update(over)
    m["sig"] = sign_with_test_key(m)
    return json.dumps(m, separators=(",", ":"), sort_keys=True).encode()


def _key(lib):
    key = ctypes.create_string_buffer(256)
    hexn = b"%x" % TEST_N
    assert lib.moy_ota_key_hex(hexn, len(hexn), key) == 0
    return key


def judge(lib, text, board=b"guition_p4"):
    want = Want()
    why = ctypes.create_string_buffer(128)
    rc = lib.moy_install_judge(text, len(text), board, _key(lib), 1,
                               ctypes.byref(want), why, len(why))
    return rc, want, why.value.decode()


def run(lib, con, want, image_len=None):
    ops = con.ops()
    why = ctypes.create_string_buffer(128)
    rc = lib.moy_install_run(ctypes.byref(ops), ctypes.byref(want),
                             len(con.image) if image_len is None else image_len,
                             why, len(why))
    return rc, why.value.decode()


IMAGE = bytes([0xE9]) + bytes((i * 31 + 7) & 0xFF for i in range(3 * CHUNK + 1234))


# ---- the judge -------------------------------------------------------------------------


def test_a_signed_manifest_judges_and_names_its_image(lib):
    rc, want, why = judge(lib, manifest(IMAGE))
    assert rc == 0, why
    assert want.size == len(IMAGE)
    assert bytes(want.sha) == hashlib.sha256(IMAGE).digest()


@pytest.mark.parametrize("change", ["board", "sig", "unsigned", "nosha", "nosize"])
def test_a_manifest_that_does_not_judge_is_refused(lib, change):
    text = manifest(IMAGE)
    if change == "board":
        text = manifest(IMAGE, board="tdeck")
    elif change == "sig":
        text = text.replace(b'"version":9', b'"version":8')
    elif change == "unsigned":
        m = json.loads(text)
        del m["sig"]
        text = json.dumps(m).encode()
    elif change == "nosha":
        m = json.loads(manifest(IMAGE))
        del m["sha256"]
        m["sig"] = sign_with_test_key(m)
        text = json.dumps(m).encode()
    elif change == "nosize":
        m = json.loads(manifest(IMAGE))
        del m["size"]
        m["sig"] = sign_with_test_key(m)
        text = json.dumps(m).encode()
    rc, _want, why = judge(lib, text)
    assert rc == -1 and why


# ---- the install -----------------------------------------------------------------------


def _want(image=IMAGE):
    w = Want()
    w.size = len(image)
    ctypes.memmove(w.sha, hashlib.sha256(image).digest(), 32)
    return w


SOURCES_ = pytest.mark.parametrize("stream", [False, True], ids=["card", "network"])


@SOURCES_
def test_an_install_runs_in_order_and_lands(lib, stream):
    con = Console(IMAGE, stream=stream)
    rc, why = run(lib, con, _want())
    assert rc == DONE, why
    assert con.violations == []
    assert con.slot_holds_image() and con.boot == TO_SLOT and not con.staged
    assert con.given == 0
    first = {name: con.calls.index(name) for name in set(con.calls)}
    assert first["boot"] < first["erase"] < first["write"] < first["verify"] < first["fresh"]
    assert con.calls[-2:] == ["boot", "consume"]
    if stream:                       # read once, as the write needs it
        assert first["src_read"] > first["erase"]
        assert con.calls.count("src_read") == con.calls.count("write")
    stages = [s for s, _ in con.progress]
    assert stages == sorted(stages) and con.progress[-1] == (2, 1000)


@SOURCES_
@pytest.mark.parametrize("why", ["size", "big", "battery"])
def test_a_refusal_touches_nothing(lib, stream, why):
    con = Console(IMAGE, stream=stream)
    want = _want()
    image_len = None
    if why == "size":
        image_len = len(IMAGE) - 1
    elif why == "big":
        con.slot_size = len(IMAGE) - 1
    elif why == "battery":
        con.low = True
    rc, text = run(lib, con, want, image_len)
    assert rc == (LOW if why == "battery" else REFUSED) and text
    assert con.calls == [] and con.boot == TO_SLOT and con.staged


def test_a_card_image_that_is_not_its_manifests_is_refused_before_the_erase(lib):
    con = Console(IMAGE, served=IMAGE[:100] + b"\x00" + IMAGE[101:])
    rc, text = run(lib, con, _want())
    assert rc == REFUSED and "sha256" in text
    assert set(con.calls) == {"src_read"} and con.boot == TO_SLOT


def test_a_download_that_is_not_its_manifests_never_boots(lib):
    """A streamed image is checked only once written: the slot is lost, the
    boot stays the installer's, and a good download recovers it."""
    con = Console(IMAGE, stream=True, served=IMAGE[:CHUNK + 7] + b"\x00" + IMAGE[CHUNK + 8:])
    rc, text = run(lib, con, _want())
    assert rc == FAILED and "read back" in text
    assert con.boot == TO_INSTALLER and con.staged and "verify" not in con.calls
    con.served = IMAGE
    con.calls = []
    rc, text = run(lib, con, _want())
    assert rc == DONE, text
    assert con.slot_holds_image() and con.boot == TO_SLOT and con.violations == []


def _count_ops(lib, stream):
    con = Console(IMAGE, stream=stream)
    run(lib, con, _want())
    return len(con.calls)


def _after(lib, con):
    """The invariant over what a stopped run left, then the next boot."""
    assert con.violations == []
    if con.boot == TO_SLOT:
        # the run got past step 4, or stopped before it touched the slot
        assert con.slot_holds_image() or not con.touched
        return
    assert con.staged
    con.cut = con.fail = None
    con.calls = []
    rc, why = run(lib, con, _want())
    assert rc == DONE, why
    assert con.violations == [] and con.slot_holds_image() and con.boot == TO_SLOT


@SOURCES_
def test_a_cut_after_any_operation_boots_the_installer_or_the_image(lib, stream):
    for k in range(_count_ops(lib, stream) + 1):
        con = Console(IMAGE, stream=stream)
        con.cut = k
        run(lib, con, _want())
        _after(lib, con)


@SOURCES_
def test_a_failure_at_any_operation_leaves_the_installer_to_try_again(lib, stream):
    for k in range(1, _count_ops(lib, stream) + 1):
        con = Console(IMAGE, stream=stream)
        con.fail = k
        rc, why = run(lib, con, _want())
        name = con.calls[k - 1]
        if name == "consume":
            assert rc == DONE                # the OS deletes a copy of its own image
            continue
        assert rc in (REFUSED, FAILED, BAD) and why, (k, name)
        assert (rc == BAD) == (name == "verify"), (k, name)
        _after(lib, con)


# ---- the boot ladder -------------------------------------------------------------------


RETRIES = 3                          # moy_install.h's MOY_INST_RETRIES
FAULT = 3                            # ... and MOY_INST_FAULT


def _settle(lib, state, verifies, given, fault=1):
    g = ctypes.c_int(given)
    return lib.moy_install_settle(state, verifies, fault, ctypes.byref(g)), g.value


@pytest.mark.parametrize("state,verifies,given,want,after", [
    (SLOT_NONE, 1, 0, BOOT, 0),         # a cable install's first boot
    (SLOT_NONE, 1, 2, BOOT, 0),         # ... starts the count again
    (SLOT_NEW, 1, 0, BOOT, 0),
    (SLOT_PENDING, 1, 0, BOOT, 0),
    (SLOT_VALID, 1, 1, BOOT, 0),
    (SLOT_VALID, 0, 0, WAIT, 0),        # a VALID image a bit flipped in
    (SLOT_INVALID, 1, 0, WAIT, 0),
    (SLOT_ABORTED, 1, 0, RETRY, FAULT),  # reset before its first confirm: more boots
    (SLOT_ABORTED, 1, (RETRIES - 1) * FAULT, RETRY, RETRIES * FAULT),
    (SLOT_ABORTED, 1, RETRIES * FAULT, WAIT, RETRIES * FAULT),
    (SLOT_ABORTED, 1, RETRIES * FAULT - 1, WAIT, RETRIES * FAULT - 1),
    (SLOT_ABORTED, 0, 0, WAIT, 0),
    (SLOT_NONE, 0, 0, WAIT, 0),
])
def test_the_boot_ladder(lib, state, verifies, given, want, after):
    assert _settle(lib, state, verifies, given) == (want, after)


def _boots(lib, faults):
    """The boots an ABORTED image gets from the installer while each reset
    that ends one is the image's own (1) or from outside (0), in turn."""
    given, boots = 0, 0
    for fault in faults:
        to, given = _settle(lib, SLOT_ABORTED, 1, given, fault)
        if to == WAIT:
            return boots
        boots += 1
    return boots


def test_resets_in_a_good_image_s_first_boot_never_strand_it(lib):
    """Each reset before the confirm comes back ABORTED. A good image reset
    from outside (a cable's re-enumeration, the reset pin, power) gets its
    boot after every one of RETRIES * FAULT such resets, and confirms."""
    assert _boots(lib, [0] * (RETRIES * FAULT)) == RETRIES * FAULT
    given = 0
    for _ in range(RETRIES * FAULT):
        _, given = _settle(lib, SLOT_ABORTED, 1, given, 0)
    # the boot after the last retry confirms: the next settle (a later
    # update's) boots a VALID image and the count starts again
    assert _settle(lib, SLOT_VALID, 1, given) == (BOOT, 0)


def test_an_image_that_crashes_at_boot_waits_after_its_retries(lib):
    assert _boots(lib, [1] * 100) == RETRIES


def test_an_image_that_hangs_reaches_the_wait_through_power_cycles(lib):
    """One no watchdog sees comes back only through a person's power cycle,
    which costs 1: a bounded number of them still reach the wait."""
    assert _boots(lib, [0] * 100) == RETRIES * FAULT


def test_resets_from_outside_spend_less_of_a_crashing_image_s_boots(lib):
    """A crash and the tool's resets in one first boot: the crashes still
    end it, each outside reset costing a third of one."""
    assert _boots(lib, [0, 1, 0, 1, 1, 1]) == 4
    assert _boots(lib, [0, 0, 0] + [1] * 10) == 3 + RETRIES - 1


# ---- the previous image (owner, 2026-12-09) ---------------------------------------------


@pytest.mark.parametrize("settled,old,restored,want", [
    (WAIT, 0x1234, 0, 1),            # a slot that failed, a previous image on the card
    (WAIT, 0x1234, 0x9999, 1),       # another previous image was written back before
    (WAIT, 0x1234, 0x1234, 0),       # this one was: wait, never a loop
    (WAIT, 0, 0, 0),                 # no previous image on the card
    (BOOT, 0x1234, 0, 0),            # the slot boots: nothing to put back
    (RETRY, 0x1234, 0, 0),           # its retries first
])
def test_the_previous_image_is_written_back_once(lib, settled, old, restored, want):
    assert lib.moy_install_restore(settled, old, restored) == want


def test_a_good_image_that_is_no_app_this_slot_boots_is_bad_not_failed(lib):
    """Bytes that are the manifest's but do not verify (another chip's
    revision on glass, 2026-12-09) are not taken up again: a FAILED card
    source was written again every poll, forever."""
    for stream in (False, True):
        con = Console(IMAGE, stream=stream)
        con.fail_verify = True
        rc, why = run(lib, con, _want())
        assert rc == BAD and "verify" in why
        assert con.boot != TO_SLOT


# ---- the channel's image (moy_install.h, THE CHANNEL'S IMAGE) -----------------------------

sys.path.insert(0, str(ROOT / "tools"))
import ota_layout  # noqa: E402

TAKE, TABLE, SAME = 0, 1, 2


def _channel_url(lib, cfg, channel="stable"):
    text = json.dumps(cfg).encode()
    out = ctypes.create_string_buffer(512)
    rc = lib.moy_install_channel_url(text, len(text), channel.encode(), out, len(out))
    return out.value.decode() if rc == 0 else None


@pytest.mark.parametrize("cfg,channel,want", [
    ({"channels": {"stable": "http://a/s.json", "unstable": "http://a/u.json"}}, "unstable",
     "http://a/u.json"),
    ({"channels": {"stable": "http://a/s.json"}}, "unstable", "http://a/s.json"),
    ({"channels": {"beta": "http://a/b.json"}}, "stable", "http://a/b.json"),
    ({"channels": {}}, "stable", None),
    ({"channels": {"stable": 3}}, "stable", None),
    ({}, "stable", None),
])
def test_the_store_s_ota_json_names_the_channel_s_manifest(lib, cfg, channel, want):
    """As device/moy_ota.py's _manifest_source reads it: the channel's, else
    stable's, else the first."""
    assert _channel_url(lib, cfg, channel) == want


@pytest.mark.parametrize("channel,want", [
    ("stable", "https://os.moybyte.com/releases/firmware-latest/latest-elecrow_p4.json"),
    ("unstable", "https://os.moybyte.com/releases/firmware-beta/latest-elecrow_p4.json"),
])
def test_the_release_s_manifest_url_is_the_os_s(lib, channel, want):
    """device/moy_ota.py's default_manifest_url, which the C restates."""
    src = (ROOT / "device" / "moy_ota.py").read_text()
    releases = re.search(r'^_RELEASES = "([^"]+)"', src, re.M).group(1)
    assert want.startswith(releases + "/")
    assert ('"%s": _RELEASES + "/%s"' % (channel, want.split("/")[-2])) in src
    out = ctypes.create_string_buffer(256)
    lib.moy_ota_release_url(out, len(out), channel.encode(), b"elecrow_p4")
    assert out.value.decode() == want


def _table():
    row = bytearray(ota_layout.ROW)
    row[:2] = ota_layout.MAGIC
    rows = []
    for i in range(3):
        r = bytearray(row)
        r[2] = i
        rows.append(bytes(r))
    return b"".join(rows) + b"\xff" * (0xC00 - 3 * ota_layout.ROW)


class _Want(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("sha", ctypes.c_uint8 * 32)]


def _offer(lib, layout, slot_sha, sha=b"\x11" * 32):
    m = {"size": 100}
    if layout is not None:
        m["layout"] = layout
    text = json.dumps(m).encode()
    want = _Want(100, (ctypes.c_uint8 * 32)(*sha))
    table = _table()
    why = ctypes.create_string_buffer(96)
    return lib.moy_install_offer(text, len(text), ctypes.byref(want), table, len(table),
                                 slot_sha, why, len(why))


@pytest.mark.parametrize("area", [False, True])
def test_the_channel_s_image_for_this_table_is_taken(lib, area):
    """The installer cannot tell whether the store has its code area, so a
    layout with it or without it is this table's."""
    assert _offer(lib, ota_layout.layout_of(_table(), area), b"\x22" * 32) == TAKE


def test_a_manifest_naming_no_layout_is_taken(lib):
    assert _offer(lib, None, b"\x22" * 32) == TAKE


def test_the_channel_s_image_for_another_table_installs_by_cable(lib):
    other = ota_layout.layout_of(b"\xaa\x50" + b"\x07" * 30)
    assert _offer(lib, other, b"\x22" * 32) == TABLE


def test_the_slot_s_own_image_is_never_written_again(lib):
    """The channel offers the image that does not start: installing it would
    only fail again, so the installer says so and waits."""
    assert _offer(lib, None, b"\x11" * 32) == SAME


def test_a_slot_that_cannot_be_hashed_takes_the_channel_s_image(lib):
    assert _offer(lib, None, None) == TAKE
