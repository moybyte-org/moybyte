"""The give-back (native/moy_store/moy_code.h, THE GIVE-BACK; code_area.md
section 1): a store that grew over the code area and was emptied gives the
blocks back at the mount. The area's C runs in the desktop MicroPython in the
boards' model over the unix port's RAM medium, where `kvol_load(img)` is a
boot's mount and `kvol_cut(n)` a power cut at the medium's nth write.

A store is built as a full one empties: LittleFS's first step, a folder of
filler that grows it over the area, the trial store (tests/fixtures/
store_trial) and some larger files written after it, so they lie high, then
the filler removed.
"""

import re
import subprocess
from pathlib import Path

import pytest

from unix_mp import require_unix_mp, runtime_tree

STEP = 64                                   # MOY_CODE_STEP
TRIAL = Path(__file__).resolve().parent / "fixtures" / "store_trial"

BUILD = '''
import moy_store, moy_code, os, vfs
TRIAL = "@TRIAL@"

def copy(src, dst):
    for e in os.ilistdir(src):
        s = src + "/" + e[0]
        d = dst + "/" + e[0]
        if e[1] == 0x4000:
            os.mkdir(d)
            copy(s, d)
        else:
            with open(s, "rb") as f, open(d, "wb") as g:
                g.write(f.read())

def tree(at="/kv", out=None):
    out = {} if out is None else out
    for e in os.ilistdir(at):
        p = at + "/" + e[0]
        if e[1] == 0x4000:
            out[p] = None
            tree(p, out)
        else:
            out[p] = (open(p, "rb").read(), os.stat(p)[8])
    return out

def same(want):
    got = tree()
    return sorted(got) == sorted(want) and all(got[p] == want[p] for p in want)

def mount():
    vfs.mount(moy_store.KVfs(), "/kv")

def boot(img, give=True):
    if give:
        moy_store.kvol_load(img)
    else:
        moy_store.kvol_load(img, False)
    mount()

def image():
    img = moy_store.kvol_image()
    vfs.umount("/kv")
    return img

def build(fill, bigs, big_n):
    moy_store.kvol_load(None, 64)
    mount()
    os.mkdir("/kv/fill")
    blob = bytes(range(256)) * 256
    for i in range(fill):
        with open("/kv/fill/%d" % i, "wb") as f:
            f.write(blob)
    copy(TRIAL, "/kv")
    for i in range(bigs):
        with open("/kv/files/big%d" % i, "wb") as f:
            f.write(bytes([i + 1]) * big_n)
    for i in range(fill):
        os.remove("/kv/fill/%d" % i)
    os.rmdir("/kv/fill")
'''


def _run(tmp_path, body, timeout=300):
    exe = require_unix_mp(board_model=True, why="the code area's C")
    script = tmp_path / "drive.py"
    script.write_text("import sys\nsys.path.insert(0, %r)\n" % runtime_tree()
                      + BUILD.replace("@TRIAL@", str(TRIAL)) + body)
    out = subprocess.run([exe, "-X", "heapsize=128m", str(script)], capture_output=True,
                         text=True, timeout=timeout)
    assert out.returncode == 0, out.stdout + out.stderr
    return dict(ln.split(" ", 1) for ln in out.stdout.splitlines() if " " in ln)


def _given(s):
    return tuple(int(v) for v in re.findall(r"-?\d+", s))


def test_an_emptied_store_gives_the_area_back_and_keeps_every_file(tmp_path):
    got = _run(tmp_path, '''
build(40, 3, 400000)
top = moy_code.put(moy_code.PYTHON, "top", 1, b"t" * 5000)
want = tree()
print("GREW", moy_store.kvol()[2])
img = image()
moy_store.kvol_cut(-1)
boot(img)
print("WRITES", moy_store.kvol_cut(-1))
print("GIVEN", moy_code.given())
print("COUNT", moy_store.kvol()[2])
print("AREA", moy_code.area())
print("SAME", same(want))
print("TOP", [e[3] for e in moy_code.entries()], bytes(moy_code.view(top)[:2]))
room = moy_store.kvol()[2] * 4096
big = moy_code.put(moy_code.PYTHON, "big", 2, bytes(16 * 1024 * 1024 - room - 3 * 4096 - 8192))
print("BIG", big >= room)
print("STAT", os.statvfs("/kv")[2])
''')
    grew = int(got["GREW"])
    state, before, after, used, files, blocks, gcs, _ = _given(got["GIVEN"])
    assert grew > 8 * STEP and before == grew
    assert state == 2
    assert files > 0 and blocks > 0 and gcs > 0
    assert used < after < before
    assert after - used <= 100                  # room for the largest file moved, 98 blocks
    assert got["COUNT"] == str(after)
    assert got["AREA"] == "(%d, %d)" % (after * 4096, 4096 * 4096)
    assert got["SAME"] == "True"                # every byte, every mtime, every folder
    assert got["TOP"] == "['top'] b'tt'"        # the area's extents are not touched
    assert got["BIG"] == "True"                 # the area takes what it gave LittleFS


def test_a_settled_store_boots_on_one_check(tmp_path):
    """The warm boot's bar: a store the last boot gave back or found full
    reads its stamp and nothing else, and writes nothing."""
    got = _run(tmp_path, '''
build(24, 3, 60000)
img = image()
boot(img)
print("FIRST", moy_code.given())
img = image()
moy_store.kvol_cut(-1)
boot(img)
print("WRITES", moy_store.kvol_cut(-1))
print("AGAIN", moy_code.given())
''')
    assert _given(got["FIRST"])[0] == 2
    state, before, after, used, files, blocks, gcs, _ = _given(got["AGAIN"])
    assert (state, used, files, blocks, gcs) == (0, 0, 0, 0, 0)    # not measured
    assert before == after == _given(got["FIRST"])[2]
    assert got["WRITES"] == "0"


def test_a_step_of_removals_clears_the_stamp(tmp_path):
    """A store that grew is measured at its next boot and stamped; a boot
    whose removals free less than a step keeps the stamp; once they free a
    step, the next boot measures the store again."""
    got = _run(tmp_path, '''
build(24, 0, 0)
img = image()
boot(img)
print("FIRST", moy_code.given())
for i in range(6):
    with open("/kv/files/b%d" % i, "wb") as f:
        f.write(bytes(64 * 1024))
img = image()
boot(img)
print("GREW", moy_code.given())
os.remove("/kv/files/b0")
img = image()
boot(img)
print("SMALL", moy_code.given())
for i in range(1, 6):
    os.remove("/kv/files/b%d" % i)
img = image()
boot(img)
print("STEP", moy_code.given())
''')
    assert _given(got["FIRST"])[0] == 2
    assert _given(got["GREW"])[0] == 1          # grew: a new count, measured once
    assert _given(got["SMALL"])[0] == 0         # 64 KiB freed: the stamp holds
    assert _given(got["STEP"])[0] in (1, 2)     # 320 KiB: measured again


def test_a_full_store_is_measured_once_and_stamped(tmp_path):
    got = _run(tmp_path, '''
build(0, 0, 0)
blob = bytes(range(256)) * 256
for i in range(20):
    with open("/kv/files/f%d" % i, "wb") as f:
        f.write(blob)
grew = moy_store.kvol()[2]
img = image()
boot(img)
print("FULL", grew, moy_code.given())
img = image()
boot(img)
print("AGAIN", moy_code.given())
''')
    grew, rest = got["FULL"].split(" ", 1)
    state, before, after, *_ = _given(rest)
    assert int(grew) > 3 * STEP
    assert (state, before, after) == (1, int(grew), int(grew))
    assert _given(got["AGAIN"])[0] == 0


def test_a_store_with_no_area_or_an_open_file_is_left_alone(tmp_path):
    got = _run(tmp_path, '''
moy_store.kvol_load(None)                  # the whole medium: no area
mount()
img = image()
moy_store.kvol_cut(-1)
boot(img)
print("NOAREA", moy_code.given(), moy_store.kvol_cut(-1))
vfs.umount("/kv")
build(24, 1, 60000)
f = open("/kv/files/big0", "rb")
print("OPEN", moy_code.give())
f.close()
print("CLOSED", moy_code.give())
''')
    assert _given(got["NOAREA"])[:3] == (0, 4096, 4096)
    assert _given(got["NOAREA"])[-1] == 0       # and wrote nothing
    assert _given(got["OPEN"])[0] == -16        # EBUSY: nothing runs with a file open
    assert _given(got["CLOSED"])[0] == 2


CUT = '''
build(14, 2, 9000)
want = tree()
base = image()
moy_store.kvol_cut(-1)
boot(base)
total = moy_store.kvol_cut(-1)
final = moy_code.given()
vfs.umount("/kv")
print("TOTAL", total, final)
bad = []
for k in range(total):
    if k % PARTS != PART:
        continue
    moy_store.kvol_cut(k)
    try:
        moy_store.kvol_load(base)          # the boot the power left at write k
    except OSError:
        pass
    moy_store.kvol_cut(-1)
    img = moy_store.kvol_image()
    boot(img, give=False)                  # as the cut left it
    if not same(want):
        bad.append(("cut", k))
    img = image()
    boot(img)                              # the next boot goes on
    # a cut can leave an orphaned block the next boot's measure counts
    if not same(want) or not final[2] <= moy_store.kvol()[2] <= final[2] + 2:
        bad.append(("next", k, same(want), final[2], moy_code.given()))
    vfs.umount("/kv")
    img = None
print("BAD", bad[:5], len(bad))
'''

PARTS = 4


@pytest.mark.parametrize("part", range(PARTS))
def test_a_cut_at_any_write_of_a_give_back_keeps_every_file(tmp_path, part):
    """Power lost at each write the give-back makes, in turn (that write half
    down, none after it): the store mounts as the cut left it with every
    file, folder and mtime as they were, and the next boot finishes the
    give-back to the same count, or a block or two above it where the cut
    left an orphan its measure counts."""
    got = _run(tmp_path, CUT.replace("PARTS", str(PARTS)).replace("PART", str(part)),
               timeout=900)
    total, rest = got["TOTAL"].split(" ", 1)
    state, before, after, _, files, _, gcs, _ = _given(rest)
    assert state == 2 and after < before and files > 0 and gcs > 0
    assert int(total) > 100
    assert got["BAD"] == "[] 0"
