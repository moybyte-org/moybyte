"""The store on the boards' file systems, under the boards' MicroPython (#224).

The shelf scan (native/moy_store/moy_cat.c) reads each cart folder from ONE
listing of it, from inside it (moy_vol_enter). CPython runs the same C over a
POSIX directory, which says nothing about FatFS's relative paths, littlefs's
or the VM's volume table. And every board's card is the store's own volume
(native/moy_store/moy_card.c): a FATFS over a C block device that keeps a
cache of sectors, which is only correct if every write the store makes drops
what it covers.

So this mounts a FAT image on that volume, over a card that is a bytearray
behind a fake `moy_sd`, in the desktop MicroPython built in the boards'
model, and pins:

  * the scan of a card is the scan CPython makes of the same files, entry for
    entry, and leaves the working directory where it found it;
  * store writes made through the card -- a code save, a config, a sprite
    sheet, a new cart, a duplicate, a delete -- leave the same shelf
    CPython's store has after the same writes, and every sector the cache
    hands FatFS in the whole session is compared with the card's (a stale
    one fails on the spot, and a cache that skips the drop is caught);
  * the card read back through a device with no cache, after an unmount,
    holds that same shelf.

The same scan and writes run on littlefs, a board's internal flash and the
store a board falls back to with no card, over a plain RAM device -- and on
the kernel's own littlefs instance (native/moy_store/moy_kvfs.c) through its
VFS type, KVfs, over the unix port's RAM medium, whose image is then read back
by VfsLfs2: the instance the kernel owns writes the format the port's reads.
The VFS verbs themselves are held to VfsLfs2's, call for call, below.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from runtime import moy_carts, moy_catalogue
from test_catalogue import _store
from unix_mp import require_unix_mp, runtime_tree

ROOT = Path(__file__).resolve().parent.parent
SECTORS = 32768                         # a 16 MB card

FAKE_MOY_SD = '''
SECTOR_SIZE = 512
disk = None
reads = 0
def init(n):
    global disk
    disk = bytearray(n * 512)
    return n
def read(block, buf, n):
    global reads
    reads += 1
    buf[:] = memoryview(disk)[block * 512:(block + n) * 512]
def write(block, buf, n):
    memoryview(disk)[block * 512:(block + n) * 512] = buf
'''

# The writes, as the Editor and the shelf make them. Run by both sides.
WRITES = '''
def writes(moy_carts, cat, root, shelf):
    by = {}
    for e in shelf:
        by[e["title"]] = e
    a = cat.load(by["Assets"]["h"])
    moy_carts.save_code(a, a["src"] + "# saved on the card\\n", force=True)
    a["cfg"]["speed"] = 7
    moy_carts.save_config(a)
    moy_carts.save_sprites(a, ("7" * 128 + "\\n") * 4)
    cat.create("Fresh Cart", root, src="def _draw():\\n    cls(2)\\n")
    cat.duplicate(by["No Sheet"]["h"], root, "No Sheet Twin")
    cat.delete(by["Short Sheet"]["h"])
'''

DRIVER = '''
import sys, os, vfs, json
sys.path[:0] = [@STAGE@, @RUNTIME@, @DEVICE@]
import moy_sd, moy_store
moy_sd.init(@SECTORS@)
moy_store.card_stats(True, @SKIP_DROP@)     # every hit compared with the card


class Ram:
    def __init__(self, n, size=4096):
        self.size = size
        self.data = bytearray(n * size)

    def readblocks(self, block, buf, off=0):
        a = block * self.size + off
        buf[:] = memoryview(self.data)[a:a + len(buf)]

    def writeblocks(self, block, buf, off=None):
        a = block * self.size + (off or 0)
        memoryview(self.data)[a:a + len(buf)] = buf

    def ioctl(self, op, arg):
        if op == 4:
            return len(self.data) // self.size
        return self.size if op == 5 else 0


class Plain:
    def readblocks(self, block, buf):
        moy_sd.read(block, buf, len(buf) // 512)

    def writeblocks(self, block, buf):
        moy_sd.write(block, buf, len(buf) // 512)

    def ioctl(self, op, arg):
        return @SECTORS@ if op == 4 else (512 if op == 5 else 0)


def copy(src, dst):
    try:
        os.mkdir(dst)
    except OSError:
        pass
    for e in os.ilistdir(src):
        s, d = src + "/" + e[0], dst + "/" + e[0]
        if e[1] == 0x4000:
            copy(s, d)
        else:
            with open(s, "rb") as f, open(d, "wb") as g:
                g.write(f.read())


def shelf(cat, root):
    out = []
    for e in cat.catalogue(root):
        del e["h"]
        out.append(e)
    return json.dumps(out)


if @FS@ == "fat":
    vfs.VfsFat.mkfs(Plain())
    vfs.mount(moy_store.card(@SECTORS@, moy_sd), "/sd")
elif @FS@ == "kvfs":
    moy_store.kvol_load(None)
    vfs.mount(moy_store.KVfs(), "/sd")
else:
    bd = Ram(@SECTORS@ // 8)
    vfs.VfsLfs2.mkfs(bd)
    vfs.mount(vfs.VfsLfs2(bd), "/sd")
import moy_carts, moy_catalogue
root = "/sd/moybyte/carts"
moy_carts.ensure_dirs(root)
copy(@SRC@, root)
here = os.getcwd()
print("BEFORE", shelf(moy_catalogue, root))
print("CWD", os.getcwd() == here)
@WRITES@
writes(moy_carts, moy_catalogue, root, moy_catalogue.catalogue(root))
print("AFTER", shelf(moy_catalogue, root))
reads, hits, handed, stale = moy_store.card_stats() if @FS@ == "fat" else (0, 0, 0, 0)
print("HANDED", handed, hits, stale)
vfs.umount("/sd")
if @FS@ == "fat":
    vfs.mount(vfs.VfsFat(Plain()), "/sd")
elif @FS@ == "kvfs":
    bd = Ram(4096)
    bd.data[:] = moy_store.kvol_image()
    vfs.mount(vfs.VfsLfs2(bd), "/sd")
else:
    vfs.mount(vfs.VfsLfs2(bd), "/sd")
print("REMOUNT", shelf(moy_catalogue, root))
'''


def _same(shelf):
    """A shelf as both VMs read it: a broken manifest's note quotes its JSON
    parser, whose words differ between them."""
    for e in shelf:
        if "broken" in e:
            e["broken"] = e["broken"].split(":")[0]
    return shelf


def _host_shelf(root, card_root):
    """CPython's catalogue of `root`, as the card would name it."""
    out = []
    for e in moy_catalogue.catalogue(root):
        del e["h"]
        e["path"] = e["path"].replace(root, card_root, 1)
        out.append(e)
    return _same(json.loads(json.dumps(out)))


def _card_shelf(line):
    return _same(json.loads(line))


def _session(tmp_path, exe, fs, skip_drop=False):
    src = _store(tmp_path)
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "moy_sd.py").write_text(FAKE_MOY_SD)
    script = stage / "driver.py"
    script.write_text(
        DRIVER.replace("@STAGE@", repr(str(stage)))
        .replace("@RUNTIME@", repr(runtime_tree()))
        .replace("@DEVICE@", repr(str(ROOT / "device")))
        .replace("@SECTORS@", str(SECTORS))
        .replace("@FS@", repr(fs))
        .replace("@SKIP_DROP@", repr(skip_drop))
        .replace("@SRC@", repr(src))
        .replace("@WRITES@", WRITES))
    return src, subprocess.run([exe, "-X", "heapsize=64m", str(script)],
                               capture_output=True, text=True, timeout=300)


def test_a_cache_that_skips_the_drop_is_caught(tmp_path):
    """The check is only worth its name if a cache that keeps a written
    sector is stale on the next read of it: with the drop skipped, the session
    fails."""
    exe = require_unix_mp(board_model=True, why="the card volume's cache check")
    _src, out = _session(tmp_path, exe, "fat", skip_drop=True)
    assert out.returncode != 0 and "[Errno 5] EIO" in out.stdout + out.stderr, \
        out.stdout[-2000:]


@pytest.mark.parametrize("fs", ["fat", "lfs", "kvfs"])
def test_the_scan_and_the_stores_writes_on_the_boards_file_systems(tmp_path,
                                                                   fs):
    exe = require_unix_mp(
        board_model=True,
        why="The only check of the shelf scan's working-directory reads on "
            "FatFS, and of the T-Deck's sector cache under the store's "
            "writes; CPython has neither.")
    src, out = _session(tmp_path, exe, fs)
    host = str(tmp_path / "host" / "carts")
    shutil.copytree(src, host)
    card = "/sd/moybyte/carts"
    lines = {}
    for ln in out.stdout.splitlines():
        key, _, rest = ln.partition(" ")
        lines[key] = rest
    assert out.returncode == 0 and "REMOUNT" in lines, out.stdout + out.stderr

    before = _host_shelf(host, card)
    assert len(before) > 40
    assert _card_shelf(lines["BEFORE"]) == before
    assert lines["CWD"] == "True"

    ns = {}
    exec(WRITES, ns)
    ns["writes"](moy_carts, moy_catalogue, host,
                 moy_catalogue.catalogue(host))
    after = _host_shelf(host, card)
    assert _card_shelf(lines["AFTER"]) == after
    assert _card_shelf(lines["REMOUNT"]) == after
    assert {"Fresh Cart", "No Sheet Twin"} <= {e["title"] for e in after}
    assert "Short Sheet" not in {e["title"] for e in after}

    if fs == "fat":
        handed, hits, stale = map(int, lines["HANDED"].split())
        assert stale == 0
        assert hits > handed / 2, (handed, hits)


# -- KVfs's verbs against VfsLfs2's --------------------------------------------

VERBS = '''
import os, vfs, moy_store


class Ram:
    def __init__(self, n, size=4096):
        self.size = size
        self.data = bytearray(n * size)

    def readblocks(self, block, buf, off=0):
        a = block * self.size + off
        buf[:] = memoryview(self.data)[a:a + len(buf)]

    def writeblocks(self, block, buf, off=None):
        a = block * self.size + (off or 0)
        memoryview(self.data)[a:a + len(buf)] = buf

    def ioctl(self, op, arg):
        if op == 4:
            return len(self.data) // self.size
        return self.size if op == 5 else 0


def run(m):
    out = []

    def t(name, fn):
        try:
            out.append((name, fn()))
        except OSError as e:
            out.append((name, "OSError", e.errno))
        except ValueError:
            out.append((name, "ValueError"))

    t("mkdir", lambda: os.mkdir(m + "/d"))
    t("mkdir again", lambda: os.mkdir(m + "/d"))
    t("write", lambda: open(m + "/d/a.txt", "w").write("one\\ntwo\\n" * 100))
    t("read", lambda: open(m + "/d/a.txt").read()[:9])
    t("readline", lambda: open(m + "/d/a.txt").readline())
    t("bin", lambda: open(m + "/d/b.bin", "wb").write(bytes(range(256))))

    def seeking():
        with open(m + "/d/b.bin", "r+b") as f:
            f.seek(10)
            f.write(b"XY")
            f.seek(-3, 2)
            tail = f.read()
            return f.tell(), tail
    t("seek", seeking)
    t("bytes", lambda: open(m + "/d/b.bin", "rb").read()[8:14])
    t("append", lambda: open(m + "/d/b.bin", "ab").write(b"Z"))
    t("excl", lambda: open(m + "/d/b.bin", "x"))
    t("missing", lambda: open(m + "/d/none.txt"))
    t("mode", lambda: open(m + "/d/a.txt", "rw"))
    t("list", lambda: sorted(os.listdir(m + "/d")))
    t("ilistdir", lambda: sorted(e[:2] + (e[3],) for e in os.ilistdir(m + "/d")))
    t("stat", lambda: os.stat(m + "/d/b.bin")[:7])
    t("mtime", lambda: os.stat(m + "/d/b.bin")[8] > 0)
    t("stat dir", lambda: os.stat(m + "/d")[0])
    t("rename", lambda: os.rename(m + "/d/b.bin", m + "/d/c.bin"))
    t("rename missing", lambda: os.rename(m + "/d/b.bin", m + "/d/e.bin"))
    t("rmdir full", lambda: os.rmdir(m + "/d"))
    t("chdir", lambda: os.chdir(m + "/d"))
    t("cwd", lambda: os.getcwd())
    t("relative", lambda: open("a.txt").read()[:3])
    t("chdir up", lambda: os.chdir("..//d/./../d"))
    t("cwd 2", lambda: os.getcwd())
    t("chdir bad", lambda: os.chdir(m + "/nope"))
    t("chdir root", lambda: os.chdir("/"))
    t("remove", lambda: [os.remove(m + "/d/" + n) for n in sorted(os.listdir(m + "/d"))])
    t("rmdir", lambda: os.rmdir(m + "/d"))
    t("remove missing", lambda: os.remove(m + "/d"))
    t("statvfs", lambda: os.statvfs(m)[:3] + (os.statvfs(m)[9],))
    f = open(m + "/closed.txt", "w")
    f.close()
    t("closed", lambda: f.write("x"))
    t("import", lambda: __import__("kvmod").X)
    return out


open("/tmp/kvmod_src.py", "w")
moy_store.kvol_load(None)
vfs.mount(moy_store.KVfs(), "/kv")
bd = Ram(4096)
vfs.VfsLfs2.mkfs(bd)
vfs.mount(vfs.VfsLfs2(bd), "/ref")
for m in ("/kv", "/ref"):
    with open(m + "/kvmod.py", "w") as f:
        f.write("X = 42\\n")
import sys
sys.path.insert(0, "/kv")
a = run("/kv")
sys.modules.pop("kvmod", None)
sys.path[0] = "/ref"
b = run("/ref")
print("KV", repr([x for x in a]).replace("/kv", "@"))
print("REF", repr([x for x in b]).replace("/ref", "@"))
'''


def test_kvfs_answers_every_verb_as_vfslfs2_does(tmp_path):
    """The kernel's VFS type, call for call against the port's own littlefs
    VFS on the same operations: results, errnos, the working folder's
    normalisation, a closed file, an import through it."""
    exe = require_unix_mp(board_model=True, why="the kernel's littlefs VFS type")
    script = tmp_path / "verbs.py"
    script.write_text(VERBS)
    out = subprocess.run([exe, "-X", "heapsize=64m", str(script)],
                         capture_output=True, text=True, timeout=120)
    lines = dict(ln.split(" ", 1) for ln in out.stdout.splitlines()
                 if ln.startswith(("KV ", "REF ")))
    assert out.returncode == 0 and "KV" in lines, out.stdout + out.stderr
    assert lines["KV"] == lines["REF"]
    assert "('mtime', True)" in lines["KV"]


FULL = '''
import os, json, binascii, vfs, moy_store, moy_net
moy_store.kvol_load(None)
vfs.mount(moy_store.KVfs(), "/kv")
ROOT = "/kv/moy/carts"
for d in ("/kv/moy", ROOT, ROOT + "/old.moy"):
    os.mkdir(d)
moy_store.publish(ROOT + "/old.moy/main.py", "x = 1\\n")


def free():
    return os.statvfs("/kv")[3]


def tree(d=ROOT):
    out = []
    for n in sorted(os.listdir(d)):
        p = d + "/" + n
        out += tree(p) if os.stat(p)[0] & 0x4000 else [(p, os.stat(p)[6])]
    return out


f = open("/kv/fill.bin", "wb")
b = bytes(4096)
for _ in range(free() - @SLACK@ - 16):
    f.write(b)
f.close()
while free() > @SLACK@:                 # a long file's own blocks: the last few one by one
    f = open("/kv/fill.bin", "ab")
    f.write(b)
    f.close()
print("FREE", free())
before = tree()
ops = [{"p": "new.moy/manifest.json", "t": json.dumps({"title": "New"})},
       {"p": "new.moy/main.py", "t": "def _draw():\\n    cls(1)\\n" * 40},
       {"p": "new.moy/cover.png", "b": binascii.b2a_base64(bytes(range(200))).decode().strip()}]
print("BATCH", repr(moy_net.sync_apply(ROOT, None, None, "carts", json.dumps(ops), True)))
print("LEFT", tree() == before)
for name, fn in (
        ("BYTES", lambda: moy_store.write_bytes(ROOT + "/old.moy/big.bin", bytes(40000))),
        ("TEXT", lambda: moy_store.publish(ROOT + "/old.moy/big.py", "y = 2\\n" * 6000))):
    try:
        fn()
        print(name, 0)
    except OSError as e:
        print(name, e.errno)
print("LEFT", tree() == before)
print("REMOVAL", repr(moy_net.sync_apply(ROOT, None, None, "carts",
                                         json.dumps([{"p": "old.moy", "dc": True}]), True)))
print("GONE", tree() == [])
'''


def test_a_full_volume_refuses_a_batch_whole_and_keeps_no_piece_of_a_write(tmp_path):
    """A littlefs volume filled to a few blocks (the kernel's, a Zero's
    store): its free count never goes below none, though littlefs's own
    count of used blocks passes the volume's size; a batch it has no room for
    is refused whole with ENOSPC before a folder is made; a write and a
    save too large for it are refused with no staging file, no file cut
    short and no backup left; and a removal still applies."""
    exe = require_unix_mp("moy_store", "moy_net", board_model=True,
                          why="a full store's refusal on the kernel's littlefs")
    script = tmp_path / "full.py"
    # 8 blocks left: the batch's three small files would land in them, and
    # the batch is refused for the room it asks to be left with.
    script.write_text(FULL.replace("@SLACK@", "8"))
    out = subprocess.run([exe, "-X", "heapsize=4m", str(script)],
                         capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stdout + out.stderr
    said = [ln.split(" ", 1) for ln in out.stdout.splitlines()]
    got = dict((k, v) for k, v in said if k not in ("LEFT",))
    assert int(got["FREE"]) == 8, got                  # what was left is what it counts
    refusal = "'OSError: [Errno 28]'"
    assert got["BATCH"] == "(0, [(0, %s), (1, %s), (2, %s)], False, 3)" % ((refusal,) * 3), got
    assert [v for k, v in said if k == "LEFT"] == ["True", "True"], out.stdout
    assert (got["BYTES"], got["TEXT"]) == ("28", "28"), got
    assert got["REMOVAL"].startswith("(1, [], True"), got
    assert got["GONE"] == "True", got


AHEAD = '''
import os, random, vfs, moy_store as S
S.kvol_load(None, 256)
vfs.mount(S.KVfs(), "/kv")
A, B = bytes(range(256)) * 128, bytes(range(255, -1, -1)) * 128
free = lambda: os.statvfs("/kv")[3]

def fill():
    n = 0
    while S.kvol_ahead():
        n += 1
    return n

def save(name, data):
    """A save as the store makes one: beside, then over."""
    with open("/kv/new", "wb") as f:
        f.write(data)
    os.rename("/kv/new", "/kv/" + name)

def read(name):
    try:
        with open("/kv/" + name, "rb") as f:
            return f.read()
    except OSError:
        return None

def erases(fn, *a):
    n = S.kvol_erases()
    fn(*a)
    return S.kvol_erases() - n

e = S.kvol_erases()
print("QUIET", fill(), S.kvol_ready(), S.kvol_erases() - e)
took = erases(save, "a", A)
room = free()
print("TOOK", took, fill(), S.kvol_ready(), free() == room)
print("PASSED", erases(save, "b", A), read("b") == A)
print("AGAIN", fill(), S.kvol_ready())
img = S.kvol_image()
S.kvol_load(img, False)             # another boot: they read blank, and count for nothing
print("BOOT", S.kvol_ready(), fill(), erases(save, "b", B) >= 8, read("b") == B)

# A file open to be read and replaced meanwhile, in a store over half full.
whole, waits = True, True
for used in (40, 50, 55):
    S.kvol_load(None, 256)
    for i in range(used):
        save("p%d" % i, A[:11000])
    save("a", A)
    f = open("/kv/a", "rb")
    head = f.read(100)
    save("a", B)
    waits = waits and fill() == 0
    try:
        whole = head + f.read() == A and whole
    except OSError:
        whole = False
    f.close()
    waits = fill() > 0 and waits
print("READER", whole, waits)
S.kvol_load(img, False)

# A volume of 1024 blocks whose free ones lie far apart, some ten in any 256,
# and a save that takes more.
S.kvol_load(None, 1024)
os.mkdir("/kv/d")
n = 0
while free() > 9:
    for size in (7 * 4096, 2048):
        with open("/kv/d/%d_%d" % (n, size), "wb") as f:
            f.write(A[:size])
    n += 1
for i in range(0, n, 3):
    os.remove("/kv/d/%d_2048" % i)
A, B = A * 2, B * 2
save("a", A)
took = erases(save, "a", B)
fill()
print("APART", took >= 16, S.kvol_ready() >= took, erases(save, "a", A) <= 2, read("a") == A)
A, B = A[:32768], B[:32768]

# The power goes at every third write of a refill and the save after it.
S.kvol_load(img, False)
save("a", A)
img = S.kvol_image()
def both():
    fill()
    save("b", B)
S.kvol_load(img, False)
S.kvol_cut(-1)
save("a", A)
both()
steps, bad, old, new = S.kvol_cut(-1), 0, 0, 0
cuts = list(range(0, steps, 3)) + [steps]    # the last: no cut
for at in cuts:
    S.kvol_load(img, False)
    S.kvol_cut(at)
    try:
        save("a", A)
        both()
    except OSError:
        pass
    S.kvol_cut(-1)
    S.kvol_load(S.kvol_image(), False)
    b = read("b")
    old += b == A
    new += b == B
    bad += read("a") != A or b not in (A, B) or S.kvol_ready() != 0
    if at % 2:
        continue
    save("c", B)                    # and the store goes on
    fill()
    save("c", A)
    bad += read("c") != A or read("a") != A or read("b") != b
    os.remove("/kv/c")
print("CUTS", bad, old > 0, new > 0, old + new == len(cuts))

# A store filled to its last block, with blocks ready and without.
def full(ahead):
    S.kvol_load(img, False)
    save("a", A)
    if ahead:
        fill()
    n = 0
    try:
        while True:
            save("f%d" % n, A[:12288])
            n += 1
            if ahead:
                fill()
    except OSError as x:
        return n, x.errno, free(), read("a") == A
got = full(True)
print("FULL", full(False) == got, got[0] > 20)

S.kvol_load(img, False)
random.seed(7)
have = {}
for i in range(500):
    k = "f%d" % random.randrange(16)
    r = random.randrange(10)
    if r < 2 and k in have:
        os.remove("/kv/" + k)
        del have[k]
    elif r < 6:
        have[k] = bytes([random.randrange(256)]) * random.randrange(1, 20000)
        save(k, have[k])
    else:
        for _ in range(random.randrange(20)):
            S.kvol_ahead()
print("WHOLE", all(read(k) == v for k, v in have.items()), len(have) > 5)
S.kvol_load(S.kvol_image(), False)
print("MOUNTED", all(read(k) == v for k, v in have.items()))
'''


def test_a_store_call_that_reads_only_ram_leaves_the_store_quiet(tmp_path):
    """The desk makes one every frame: only bytes read or written end the quiet
    the saver waits for (moy_store_quiet_ms), and no block erased ahead in it."""
    exe = require_unix_mp("moy_store", board_model=True, why="the kernel's littlefs")
    script = tmp_path / "quiet.py"
    script.write_text('''
import time, vfs, moy_store as S
S.kvol_load(None)
vfs.mount(S.KVfs(), "/v")
with open("/v/a", "w") as f:
    f.write("x" * 6000)
a = S.quiet_ms()
for _ in range(30):
    time.sleep_ms(10)
    S.kvol_ready(), S.kvol(), S.kvol_ahead(), S.skip("a", False)
b = S.quiet_ms()
with open("/v/a") as f:
    f.read()
print(a < 100, b >= 300, S.quiet_ms() < 100)
''')
    out = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "True True True", out.stdout + out.stderr


def test_the_blocks_of_the_next_save_are_erased_ahead(tmp_path):
    """Over the RAM medium, whose programs only clear bits as flash's do. A boot
    with no save erases nothing; after one, as many blocks as it took stand
    erased, still free ones, and the next save erases none. What a boot before
    left erased counts for nothing. The power cut at every third write of a refill and
    the saves round it leaves each file whole, its old bytes or its new. A
    store fills to the same last file with blocks ready as without; and files
    written and removed at random between hold their bytes."""
    exe = require_unix_mp("moy_store", board_model=True, why="the kernel's littlefs")
    script = tmp_path / "ahead.py"
    script.write_text(AHEAD)
    out = subprocess.run([exe, "-X", "heapsize=64m", str(script)],
                         capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stdout + out.stderr
    got = dict(ln.split(" ", 1) for ln in out.stdout.splitlines())
    assert got["QUIET"] == "0 0 0", got
    took, filled, ready, free = got["TOOK"].split()
    assert int(took) >= 8 and took == filled == ready and free == "True", got
    assert got["PASSED"] == "0 True", got
    assert got["AGAIN"].split()[1] == ready, got
    assert got["READER"] == "True True", got
    assert got["APART"] == "True True True True", got
    assert got["BOOT"] == "0 0 True True", got
    assert got["CUTS"] == "0 True True True", got
    assert got["FULL"] == "True True", got
    assert got["WHOLE"] == "True True" and got["MOUNTED"] == "True", got


AHEAD_GROWS = '''
import os, vfs, moy_code, moy_store as S
A = b"a" * 4096
S.kvol_load(None, 4000)                 # 96 blocks of area at the end
vfs.mount(S.KVfs(), "/kv")

def save(name, blocks):
    with open("/kv/new", "wb") as f:
        for _ in range(blocks):
            f.write(A)
    os.rename("/kv/new", "/kv/" + name)

def fill():
    while S.kvol_ahead():
        pass
    return S.kvol_ready()

save("most", 3950)
img = S.kvol_image()

def after():
    """A boot, a save of 20 blocks, the refill: the blocks ready, the volume's,
    and the blocks the same save erases next."""
    save("a", 20)
    got = [fill(), S.kvol()[2]]
    e = S.kvol_erases()
    save("a", 20)
    return got + [S.kvol_erases() - e]

S.kvol_load(img, False)
print("ROOM", after())
S.kvol_load(S.kvol_image(), False)
print("BOOT", S.kvol()[2])
S.kvol_load(img, False)
low = [moy_code.put(moy_code.PYTHON, "k%d" % i, 1, b"c" * 10) for i in range(96)][-1]
save("a", 20)
ready = fill()
print("CACHE", ready < 20, S.kvol()[2], sum(1 for e in moy_code.entries()))
'''


def test_a_nearly_full_volume_grows_before_the_next_save_does(tmp_path):
    """With fewer blocks free than a save took, the refill grows the volume a
    step into the code area, so that the next save neither grows it nor erases;
    a boot after it keeps that count. Compiled code in the way stays: only a
    save that needs its room takes it."""
    exe = require_unix_mp("moy_store", board_model=True, why="the kernel's littlefs")
    script = tmp_path / "grows.py"
    script.write_text(AHEAD_GROWS)
    out = subprocess.run([exe, "-X", "heapsize=64m", str(script)],
                         capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stdout + out.stderr
    got = dict(ln.split(" ", 1) for ln in out.stdout.splitlines())
    ready, volume, erased = json.loads(got["ROOM"])
    assert ready >= 20 and volume == 4064 and erased == 0, got
    assert got["BOOT"] == "4064", got
    assert got["CACHE"] == "True 4000 96", got


LISTING = '''
import os, time, vfs, moy_store, moy_ufiles
FS = "@FS@"
if FS == "fat":
    vfs.mount(moy_store.card_ram(32768), "/v")
else:
    moy_store.kvol_load(None)
    vfs.mount(moy_store.KVfs(), "/v")
D = moy_ufiles.file_kind_dir("docs", "/v/moybyte/carts")
if FS != "fat":                     # a card has it from its mount (moy_vol_fat_moves)
    os.mkdir("/v/moybyte")
for d in ("/v/moybyte/carts", "/v/moybyte/files", D):
    os.mkdir(d)
for i in range(@N@):
    with open(D + "/doc%03d.md" % i, "w") as f:
        f.write("doc %d" % i)
    if i % 100 == 99:
        time.sleep(1.1)             # a few distinct stamps for the order
s0 = moy_store.card_stats() if FS == "fat" else (0, 0, 0, 0)
names = moy_ufiles.list_files("docs", "/v/moybyte/carts")
s1 = moy_store.card_stats() if FS == "fat" else (0, 0, 0, 0)
want = sorted(("doc%03d" % i for i in range(@N@)),
              key=lambda n: (-os.stat(D + "/" + n + ".md")[8], n))
print("order", list(names) == want, len(names))
print("count", moy_ufiles.count_files("docs", "/v/moybyte/carts"))
print("handed", s1[2] - s0[2])
'''


@pytest.mark.parametrize("fs", ["fat", "kv"])
def test_a_listing_reads_each_entry_once_and_orders_it_as_stat_does(tmp_path, fs):
    """files.list and the Files app's listing (moy_ufiles.c's kind_entries)
    take each entry's mtime and folder bit from the folder's own listing
    (moy_vol_scan): newest first, then by name, as os.stat orders them, and
    on FAT the sectors one listing hands FatFS grow with the folder, not with
    its square (a stat per entry is a scan of the folder each)."""
    exe = require_unix_mp("moy_store", why="the store's listing on the boards' file systems")
    n = 500
    script = tmp_path / "listing.py"
    script.write_text(LISTING.replace("@FS@", fs).replace("@N@", str(n)))
    out = subprocess.run([exe, "-X", "heapsize=64m", str(script)],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    lines = out.stdout.splitlines()
    assert lines[0] == "order True %d" % n, lines
    assert lines[1] == "count %d" % n, lines
    if fs == "fat":
        assert int(lines[2].split()[1]) < n // 2, lines   # a stat each handed 11390
