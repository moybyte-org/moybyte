"""The card volume (native/moy_store/moy_card.c: FatFS over the sector cache)
through every way a raw upload ends, on the desktop MicroPython: the dev
channel's `recv` (a `.new` written window by window, then renamed over its
file, or closed and removed when the board times out or the host's hash
disagrees), carts made and removed beside it, while a task of no VM
(moy_store.task: publish, read, rename, list, what the saver does) works the
same volume. The medium is then walked here, FAT and directories, as
fsck.fat would: no cluster in two chains, no chain into a free cluster, no
entry whose name is not one FatFS writes, no allocated cluster nobody owns.

A card that refuses writes for a moment (moy_sd's error, a Python driver's
non-zero return) may leave space nobody owns and a long name with no entry,
as a power cut there would; it never leaves two owners of one cluster or a
directory of garbage."""

import struct
import subprocess

from unix_mp import require_unix_mp, runtime_tree

SECTORS = 65536
SMALL = 16384                           # the refusing card: a Python driver, its medium on the heap

SCRIPT = """
import os, vfs, random, hashlib, moy_store
random.seed(@SEED@)
def rm(p):
    try: os.remove(p)
    except OSError: pass
def mk(p):
    try: os.mkdir(p)
    except OSError: pass
def uploads(C, steps, d=None):
    dst = C + "/_baudtest.bin"; tmp = dst + ".new"
    refused = 0
    for step in range(steps):
        kind = random.choice(("ok", "ok", "timeout", "mismatch", "cart", "rmcart")
                             + (("refused",) if d else ()))
        if kind == "cart":
            f = "%s/moybyte.extra_%d.moy" % (C, random.randint(0, 9)); mk(f)
            with open(f + "/main.wasm", "wb") as o: o.write(os.urandom(random.randint(10, 9000)))
            continue
        if kind == "rmcart":
            for n in os.listdir(C):
                if n.startswith("moybyte.extra_"):
                    for m in os.listdir(C + "/" + n): os.remove(C + "/" + n + "/" + m)
                    os.rmdir(C + "/" + n)
                    break
            continue
        total = 3072 * random.randint(1, 40)
        data = os.urandom(total)
        stop = random.randint(0, total) if kind in ("timeout", "refused") else total
        if kind == "refused":
            d.fail_at = d.n + random.randint(1, 30); d.burst = random.randint(1, 3)
        err = None
        f = open(tmp, "wb")
        try:
            got = 0
            while got < stop:
                n = min(3072, stop - got); f.write(data[got:got + n]); got += n
        except OSError as e:
            err = e
        try:
            f.close()
        except OSError as e:
            err = err or e
        if d:
            d.fail_at = -1
        refused += err is not None
        if err is not None or kind != "ok":
            rm(tmp); continue
        rm(dst); os.rename(tmp, dst)
        with open(dst, "rb") as f:
            assert hashlib.sha256(f.read()).digest() == hashlib.sha256(data).digest(), step
        rm(dst)
    return refused
def seed(C):
    for p in ("/sd/moybyte", C, "/sd/moybyte/apps"):
        mk(p)
    for i in range(20):
        f = "%s/moybyte.seed_cart_number_%02d.moy" % (C, i)
        mk(f)
        with open(f + "/manifest.json", "w") as o: o.write("x" * random.randint(5, 3000))

vfs.mount(moy_store.card_ram(@SECTORS@), "/sd")
seed("/sd/moybyte/carts")
moy_store.task("/sd/moybyte/apps", 200)
uploads("/sd/moybyte/carts", 40)
ok, at, rc, refused = moy_store.task_join()
assert (at, rc, refused) == (-1, 0, 0), (ok, at, rc, refused)
vfs.umount("/sd")
with open("@OUT@.task", "wb") as o:
    o.write(moy_store.card_ram())

class Card:
    def __init__(self, image):
        self.disk = bytearray(image); self.n = 0; self.fail_at = -1; self.burst = 0
    def read(self, block, buf, n):
        buf[:] = memoryview(self.disk)[block * 512:(block + n) * 512]
    def write(self, block, buf, n):
        self.n += 1
        if self.fail_at >= 0 and self.fail_at <= self.n < self.fail_at + self.burst:
            return 5
        memoryview(self.disk)[block * 512:(block + n) * 512] = buf
moy_store.card_ram(@SMALL@)
d = Card(moy_store.card_ram())
vfs.mount(moy_store.card(@SMALL@, d), "/sd")
seed("/sd/moybyte/carts")
refused = uploads("/sd/moybyte/carts", 60, d)
vfs.umount("/sd")
with open("@OUT@.refused", "wb") as o:
    o.write(d.disk)
print("done", refused)
"""

SFN_OK = set(b"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 !#$%&'()-@^_`{}~") | set(range(0x80, 0x100))


def check(img):
    """(problems, lost): what fsck.fat would repair beyond lost space, and the
    clusters allocated that no entry reaches."""
    bps, spc, rsv, nf = struct.unpack_from("<HBHB", img, 11)
    root_ents = struct.unpack_from("<H", img, 17)[0]
    total = struct.unpack_from("<H", img, 19)[0] or struct.unpack_from("<I", img, 32)[0]
    fatsz = struct.unpack_from("<H", img, 22)[0] or struct.unpack_from("<I", img, 36)[0]
    root_at = rsv + nf * fatsz
    data_at = root_at + (root_ents * 32 + bps - 1) // bps
    ncl = (total - data_at) // spc + 2
    bits = 12 if ncl < 4087 else 16 if ncl < 65527 else 32
    fat0 = rsv * bps

    def fat(c):
        if bits == 12:
            v = struct.unpack_from("<H", img, fat0 + c + c // 2)[0]
            return v >> 4 if c & 1 else v & 0xFFF
        if bits == 16:
            return struct.unpack_from("<H", img, fat0 + c * 2)[0]
        return struct.unpack_from("<I", img, fat0 + c * 4)[0] & 0x0FFFFFFF

    eoc = {12: 0xFF8, 16: 0xFFF8, 32: 0x0FFFFFF8}[bits]
    problems, owner = [], {}

    def chain(c, who):
        out = []
        while True:
            if not 2 <= c < ncl:
                problems.append("%s: chain leaves the volume at %d" % (who, c))
                return out
            if c in owner:
                problems.append("%s: cluster %d is also %s's" % (who, c, owner[c]))
                return out
            v = fat(c)
            if v == 0:
                problems.append("%s: chain runs into free cluster %d" % (who, c))
                return out
            owner[c] = who
            out.append(c)
            if v >= eoc:
                return out
            c = v

    def clusters(cs):
        return b"".join(img[(data_at + (c - 2) * spc) * bps:(data_at + (c - 1) * spc) * bps] for c in cs)

    def walk(raw, path):
        for i in range(0, len(raw), 32):
            e = raw[i:i + 32]
            if e[0] == 0:
                return
            if e[0] == 0xE5 or e[11] == 0x0F or e[:2] in (b". ", b".."):
                continue
            name = path + "/" + e[:11].decode("latin1")
            if e[11] & 0xC0 or not set(e[:11]) <= SFN_OK:
                problems.append("%r: not a name FatFS writes" % name)
                continue
            c = struct.unpack_from("<H", e, 26)[0]
            if bits == 32:
                c |= struct.unpack_from("<H", e, 20)[0] << 16
            if c:
                cs = chain(c, name)
                if e[11] & 0x10:
                    walk(clusters(cs), name)

    if bits == 32:
        walk(clusters(chain(struct.unpack_from("<I", img, 44)[0], "/")), "")
    else:
        walk(img[root_at * bps:data_at * bps], "")
    lost = [c for c in range(2, ncl) if fat(c) not in (0, eoc - 1) and c not in owner]
    return problems, lost


def test_every_way_an_upload_ends_leaves_the_card_whole(tmp_path):
    exe = require_unix_mp("moy_store", why="the card volume under the upload's abort paths")
    for s in range(3):
        out = tmp_path / ("card%d" % s)
        script = tmp_path / ("aborts%d.py" % s)
        script.write_text(SCRIPT.replace("@SEED@", str(s)).replace("@SECTORS@", str(SECTORS))
                          .replace("@SMALL@", str(SMALL))
                          .replace("@OUT@", str(out)))
        done = subprocess.run([exe, "-X", "heapsize=48M", str(script)], capture_output=True,
                              text=True, timeout=300)
        assert done.returncode == 0 and done.stdout.startswith("done "), done.stdout + done.stderr
        assert int(done.stdout.split()[1]) > 0      # the card did refuse an upload's writes
        problems, lost = check((tmp_path / ("card%d.task" % s)).read_bytes())
        assert (problems, lost) == ([], []), s
        problems, _ = check((tmp_path / ("card%d.refused" % s)).read_bytes())
        assert problems == [], s


STALE = """
import os, vfs, moy_store
class Card:
    def __init__(self, image): self.disk = bytearray(image); self.refuse = False
    def read(self, b, buf, n): buf[:] = memoryview(self.disk)[b * 512:(b + n) * 512]
    def write(self, b, buf, n):
        if self.refuse: return 5
        memoryview(self.disk)[b * 512:(b + n) * 512] = buf
moy_store.card_ram(@SMALL@)
d = Card(moy_store.card_ram())
vfs.mount(moy_store.card(@SMALL@, d), "/sd")
C = "/sd/carts"
os.mkdir(C)
for i in range(3):
    os.mkdir(C + "/moybyte.seed_cart_%d.moy" % i)
tmp = C + "/_baudtest.bin.new"
f = open(tmp, "wb")
f.write(os.urandom(5000))
d.refuse = True
try:
    f.close()
    print("closed")
except OSError:
    print("refused")
d.refuse = False
os.remove(tmp)
with open(C + "/moybyte.new_cart_from_get_carts.moy.new", "wb") as g:
    g.write(os.urandom(9000))
try:
    f.close()                   # what its finaliser does at the next collection
except OSError:
    pass
print(sorted(os.listdir(C)))
vfs.umount("/sd")
with open("@OUT@", "wb") as o:
    o.write(d.disk)
"""


def test_a_close_the_card_refused_is_final(tmp_path):
    """The dev channel's `recv` closes its `.new` and removes it when the
    upload fails, as Get Carts does its `.part`. A close the card refused left
    the file open in stock VfsFat, and its finaliser closed it again later --
    after the next upload's long name had taken its directory slot, which then
    listed as garbage (tools/patch_fatfs_close.py)."""
    exe = require_unix_mp("moy_store", why="a refused close on the card volume")
    script = tmp_path / "stale.py"
    out = tmp_path / "stale.img"
    script.write_text(STALE.replace("@SMALL@", str(SMALL)).replace("@OUT@", str(out)))
    done = subprocess.run([exe, "-X", "heapsize=32M", str(script)], capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    assert lines[0] == "refused", lines
    assert lines[1] == str(['moybyte.new_cart_from_get_carts.moy.new', 'moybyte.seed_cart_0.moy',
                            'moybyte.seed_cart_1.moy', 'moybyte.seed_cart_2.moy']), lines
    problems, _ = check(out.read_bytes())
    assert problems == []


# Names in four scripts, written and read back through VfsFat, and an 8.3
# entry as a computer writes one in the card's code page (page 437's 0x90
# is E with an acute), which has no long name beside it.
NAMES = """
import os, vfs, moy_store
class Card:
    def __init__(self, image): self.disk = bytearray(image)
    def read(self, b, buf, n): buf[:] = memoryview(self.disk)[b * 512:(b + n) * 512]
    def write(self, b, buf, n): memoryview(self.disk)[b * 512:(b + n) * 512] = buf
moy_store.card_ram(@SMALL@)
d = Card(moy_store.card_ram())
vfs.mount(moy_store.card(@SMALL@, d), "/sd")
os.mkdir("/sd/music")
names = @NAMES@
for n in names + ["DEJA.MP3"]:
    with open("/sd/music/" + n, "wb") as f:
        f.write(n.encode())
vfs.umount("/sd")
at = bytes(d.disk).find(b"DEJA    MP3")
d.disk[at + 1] = 0x90
vfs.mount(moy_store.card(@SMALL@, d), "/sd")
got = os.listdir("/sd/music")
print(sorted(got) == sorted(names + ["D\\u00c9JA.MP3"]))
print(all(open("/sd/music/" + n, "rb").read() == n.encode() for n in names))
print(open("/sd/music/D\\u00c9JA.MP3", "rb").read())
print(sorted(os.listdir(b"/sd/music")) == sorted(n.encode() for n in got))
try:
    open(b"/sd/music/caf\\x82.mp3", "wb")
except OSError as e:
    print("refused", e.errno)
long = "\\u6b4c" * 100 + ".mp3"
with open("/sd/music/" + long, "wb") as f:
    f.write(b"long")
alias = [n for n in os.listdir("/sd/music") if n not in got]
print(alias, [open("/sd/music/" + n, "rb").read() for n in alias])
print(sorted(n for n in os.listdir("/sd/music") if n not in alias) == sorted(got))
os.remove("/sd/music/" + long)
print(sorted(os.listdir("/sd/music")) == sorted(got))
vfs.umount("/sd")
with open("@OUT@", "wb") as f:
    f.write(d.disk)
"""

SCRIPTS = ["one.mp3", "\u043f\u0435\u0441\u043c\u0430.mp3",
           "\u0160e\u0107er \u010daj \u0111ak.mp3", "\u65e5\u672c\u8a9e\u306e\u6b4c.mp3",
           "caf\u00e9.mp3", "two.mp3"]


def test_a_fat_name_in_any_script_lists_and_opens_under_its_name(tmp_path):
    """FatFS's API is UTF-8 (tools/patch_fatfs_names.py): a name in Cyrillic,
    in Latin with carons, in Japanese or with an accent lists under its own
    name, as str and as bytes, and opens by it; the card holds it in UTF-16,
    as a computer reads it. An 8.3 name in the card's code page lists as
    text too, and opens. A bytes path that is not UTF-8 names nothing, and is
    refused. A name over the 255 bytes FILINFO holds (a hundred Japanese
    characters are 300) is made, lists as its 8.3 alias beside the others,
    opens by the alias and goes by its own name."""
    exe = require_unix_mp("moy_store", why="a FAT volume's names in other scripts")
    script = tmp_path / "names.py"
    out = tmp_path / "names.img"
    script.write_text(NAMES.replace("@SMALL@", str(SMALL)).replace("@OUT@", str(out))
                      .replace("@NAMES@", ascii(SCRIPTS)), encoding="utf-8")
    done = subprocess.run([exe, "-X", "heapsize=32M", str(script)], capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    assert lines == ["True", "True", str(b"DEJA.MP3"), "True", "refused 22",
                     "['______~1.MP3'] [b'long']", "True", "True"], lines
    disk = out.read_bytes()
    for name in SCRIPTS[1:5]:               # a long name's first five, in one run
        assert name[:5].encode("utf-16-le") in disk, name


# os.rename over a file, the power going at each block it writes, and over a
# folder.
OVER = """
import os, vfs, moy_store
class Card:
    def __init__(self, image, lands=-1): self.disk = bytearray(image); self.lands = lands; self.n = 0; self.no = ()
    def read(self, b, buf, n): buf[:] = memoryview(self.disk)[b * 512:(b + n) * 512]
    def write(self, b, buf, n):
        if self.no and self.no[0] <= self.n < self.no[1]:
            self.n += 1
            raise OSError(5)
        for i in range(n):
            if self.lands < 0 or self.n < self.lands:
                memoryview(self.disk)[(b + i) * 512:(b + i + 1) * 512] = memoryview(buf)[i * 512:(i + 1) * 512]
            self.n += 1
def up(d): vfs.mount(moy_store.card(@SMALL@, d), "/sd")
def of(p):
    with open(p, "rb") as f: return f.read()
moy_store.card_ram(@SMALL@)
d = Card(moy_store.card_ram())
up(d)
os.mkdir("/sd/a"); os.mkdir("/sd/a/dir")
old, new = b"o" * 9000, b"n" * 700
for p, v in (("x", old), ("x.new", new)):
    with open("/sd/a/" + p, "wb") as f: f.write(v)
try: os.rename("/sd/a/x.new", "/sd/a/dir")
except OSError as e: print("folder", e.errno, sorted(os.listdir("/sd/a")))
vfs.umount("/sd")
image, k, seen = bytes(d.disk), 0, ""
while True:
    d = Card(image)
    up(d)
    d.n, d.lands = 0, k
    try: os.rename("/sd/a/x.new", "/sd/a/x")
    except OSError: pass
    done = d.n <= k
    vfs.umount("/sd")
    d.lands = -1
    up(d)
    at = of("/sd/a/x")
    seen += "o" if at == old else "n" if at == new else "?"
    names = sorted(os.listdir("/sd/a"))
    if at == new and names != ["dir", "x"]: seen += "!"
    if at == old and of("/sd/a/x.new") != new: seen += "!"
    vfs.umount("/sd")
    if done: break
    k += 1
print("".join(c for i, c in enumerate(seen) if i == 0 or seen[i - 1] != c), k > 3)
bad, told = "", 0
for many in (1, 2, 9, 10000):
    k = 0
    while True:
        d = Card(image)
        up(d)
        d.n, d.no = 0, (k, k + many)
        err = 0
        try: os.rename("/sd/a/x.new", "/sd/a/x")
        except OSError as e: err = e.errno
        done, d.no = d.n <= k, ()
        told += err != 0
        if err:
            try: os.remove("/sd/a/x.new")
            except OSError: pass
        if of("/sd/a/x") != new and not (err and of("/sd/a/x") == old): bad += "x"
        with open("/sd/a/x.new", "wb") as f: f.write(b"3" * 5000)
        os.rename("/sd/a/x.new", "/sd/a/x")
        vfs.umount("/sd")
        up(d)
        if of("/sd/a/x") != b"3" * 5000 or sorted(os.listdir("/sd/a")) != ["dir", "x"]: bad += "l"
        vfs.umount("/sd")
        if done: break
        k += 1
print("refused", repr(bad), told > 0)
"""


def test_python_s_rename_over_a_file_has_the_old_or_the_new_at_every_cut(tmp_path):
    """MicroPython's os.rename over a FAT file took that file away first, and
    a cut there left the name with nothing (tools/patch_fatfs_move.py, A FILE
    OVER ANOTHER). Cut at every block it writes, the name reads as the old
    file and then as the new one, and no second name of either is left. A
    folder is not gone over, and what was to go there stays. On a card that
    refuses writes, one or many, the program is told or the file is there; it
    takes its own away, and the next rename finds the volume sound."""
    exe = require_unix_mp("moy_store", why="os.rename over a file on a FAT volume")
    script = tmp_path / "over.py"
    script.write_text(OVER.replace("@SMALL@", str(SMALL)), encoding="utf-8")
    done = subprocess.run([exe, "-X", "heapsize=32M", str(script)], capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.splitlines() == [
        "folder 17 ['dir', 'x', 'x.new']", "on True", "refused '' True"], done.stdout


# A damaged card: a folder's chain led back to its first cluster and to the
# last one's own, and one that has itself below it twice. The volume is FAT16.
# 766 files and the two dot entries fill six clusters: a free entry would end
# the listing before the damage.
LOOPS = """
import os, struct, vfs, moy_store, sys
sys.path.insert(0, @TREE@)
class Card:
    def __init__(self, image): self.disk = bytearray(image); self.reads = 0
    def read(self, b, buf, n): self.reads += n; buf[:] = memoryview(self.disk)[b * 512:(b + n) * 512]
    def write(self, b, buf, n): memoryview(self.disk)[b * 512:(b + n) * 512] = buf
def up(): vfs.mount(moy_store.card(@SECTORS@, d), "/sd")
def ends(f):
    d.reads = 0
    try: r = f()
    except OSError as e: r = "error %d" % e.errno
    return r, d.reads < 4000
def entry(name, frm=0):
    return d.disk.find(name, frm)
def first(name): return struct.unpack_from("<H", d.disk, entry(name) + 26)[0]
def nxt(c): return struct.unpack_from("<H", d.disk, fat + 2 * c)[0]
def link(c, to):
    for t in range(2): struct.pack_into("<H", d.disk, fat + t * size + 2 * c, to)
moy_store.card_ram(@SECTORS@)
d = Card(moy_store.card_ram())
up()
os.mkdir("/sd/ROUND"); os.mkdir("/sd/TREE"); os.mkdir("/sd/TREE/SUBONE"); os.mkdir("/sd/TREE/SUBTWO")
for i in range(766): open("/sd/ROUND/F%d.TXT" % i, "wb").close()
with open("/sd/GOOD.TXT", "wb") as f: f.write(b"good")
vfs.umount("/sd")
fat = struct.unpack_from("<H", d.disk, 14)[0] * 512
size = struct.unpack_from("<H", d.disk, 22)[0] * 512
chain = [first(b"ROUND      ")]
while nxt(chain[-1]) < 0xfff0: chain.append(nxt(chain[-1]))
print("long", len(chain) > 4)
whole = nxt(chain[-1])
for back in (chain[0], chain[-1], chain[2]):
    link(chain[-1], back)
    up()
    print(ends(lambda: len(os.listdir("/sd/ROUND"))), ends(lambda: open("/sd/ROUND/NONE.TXT")),
          ends(lambda: open("/sd/ROUND/F3.TXT").read()), open("/sd/GOOD.TXT").read())
    vfs.umount("/sd")
link(chain[-1], whole)
up()
print(len(os.listdir("/sd/ROUND")))
vfs.umount("/sd")
to = first(b"TREE       ")
for name in (b"SUBONE     ", b"SUBTWO     "): struct.pack_into("<H", d.disk, entry(name) + 26, to)
keep = bytes(d.disk)      # both walks start from the same damage
import cart_index
for walk in (lambda: moy_store.rmtree("/sd/TREE"), lambda: sum(1 for _ in cart_index.rmtree_steps("/sd/TREE")) < 9000):
    d.disk[:] = keep
    d.reads = 0
    up()
    print(walk() is not False, d.reads < 200000, open("/sd/GOOD.TXT").read())
    vfs.umount("/sd")
"""


def test_a_damaged_folder_ends_with_an_error_and_never_goes_round(tmp_path):
    """A folder whose cluster chain comes round answers EIO to a listing and to
    a lookup of a name it has not (tools/patch_fatfs_loop.py), a file before the
    damage still opens, and so does the rest of the card. A removal of a folder
    that has itself below it ends (moy_cat.c's and cart_index's TREE_FOLDERS)."""
    exe = require_unix_mp("moy_store", why="a damaged FAT volume")
    tree = runtime_tree()
    script = tmp_path / "loops.py"
    script.write_text(LOOPS.replace("@SECTORS@", str(SECTORS)).replace("@TREE@", repr(str(tree))),
                      encoding="utf-8")
    done = subprocess.run([exe, "-X", "heapsize=160M", str(script)], capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    ended = "('error 5', True) ('error 5', True) ('', True) good"
    assert done.stdout.splitlines() == [
        "long True", ended, ended, ended, "766",
        "True True good", "True True good"], done.stdout


UNREAD = """
import os, vfs, moy_store
class Card:
    def __init__(self, image): self.disk = bytearray(image); self.bad = ()
    def read(self, b, buf, n):
        if any(b <= s < b + n for s in self.bad): return -5
        buf[:] = memoryview(self.disk)[b * 512:(b + n) * 512]
    def write(self, b, buf, n): memoryview(self.disk)[b * 512:(b + n) * 512] = buf
class Flash:
    def __init__(self): self.d = bytearray(256 * 4096); self.bad = False
    def readblocks(self, n, buf, off=0):
        if self.bad: return -5
        buf[:] = memoryview(self.d)[n * 4096 + off:n * 4096 + off + len(buf)]
    def writeblocks(self, n, buf, off=0): memoryview(self.d)[n * 4096 + off:n * 4096 + off + len(buf)] = buf
    def ioctl(self, op, arg): return {4: 256, 5: 4096, 6: 0}.get(op, 0)
def fill(at):
    os.mkdir(at)
    for i in range(300): open("%s/F%d.TXT" % (at, i), "wb").close()
def read(it, spoil):
    names = [next(it)[0]]
    spoil()
    try:
        for e in it:
            names.append(e[0])
            if len(names) > 1000: return "never ends"
    except OSError as e: return e.errno, len(names) < 300, list(it)
    return "ends", len(names)
moy_store.card_ram(@SECTORS@)
d = Card(moy_store.card_ram())
vfs.mount(moy_store.card(@SECTORS@, d), "/sd")
fill("/sd/MANY")
at = d.disk.find(b"F200    TXT") // 512
def spoil(): d.bad = (at,)
vfs.umount("/sd")
vfs.mount(moy_store.card(@SECTORS@, d), "/sd")       # what the last mount held is read again
print(read(os.ilistdir("/sd/MANY"), spoil))
try: print(len(os.listdir("/sd/MANY")))
except OSError as e: print(e.errno)
d.bad = ()
print(len(os.listdir("/sd/MANY")))
f = Flash()
vfs.VfsLfs2.mkfs(f)
vfs.mount(vfs.VfsLfs2(f), "/fl")
fill("/fl/MANY")
def spoil(): f.bad = True
print(read(os.ilistdir("/fl/MANY"), spoil))
f.bad = False
print(len(os.listdir("/fl/MANY")))
"""


def test_a_listing_that_would_not_read_on_raises(tmp_path):
    """`os.listdir` of a folder with a part that will not read raises EIO on
    FAT and on littlefs (tools/patch_listing_error.py), and its iterator is at
    its end then."""
    exe = require_unix_mp("moy_store", why="a FAT and a littlefs volume")
    script = tmp_path / "unread.py"
    script.write_text(UNREAD.replace("@SECTORS@", str(SECTORS)), encoding="utf-8")
    done = subprocess.run([exe, "-X", "heapsize=160M", str(script)], capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.splitlines() == ["(5, True, [])", "5", "300", "(5, True, [])", "300"], \
        done.stdout
