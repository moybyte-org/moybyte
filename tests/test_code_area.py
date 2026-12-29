"""The code area (#320, native/moy_store/code_area.md): installed code written once
into the store's partition past its LittleFS and run in place
(native/moy_store/moy_code.h, runtime/carts/code_area.py).

The area's C runs in the desktop MicroPython in the boards' model over the
unix port's RAM medium, formatted short of its end as a board's new store
is: the one writer's extents, their walk and drop, the pin, LittleFS growing
over the area's free bottom (and over an extent that never ran, never a held
one) with every byte it wrote intact, the area's offsets surviving a reload,
and a compiled cart's main run from the area in place and, without it, from
RAM. CPython holds the parts that need no VM: the ROMFS image, the compiled
cart's shape, and the guard over every board that declares an area.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest

from tools import board_config, store_image
from tools.mpy_cart import MPY_CROSS, compile_cart
from unix_mp import require_unix_mp, runtime_tree

ROOT = Path(__file__).resolve().parent.parent

CART = '''
x = 41
def f():
    return x + 1
ans = f() + add
'''


def _mpy(tmp_path, src=CART):
    if not MPY_CROSS.exists():
        pytest.fail("no mpy-cross: make unix-micropython")
    p = tmp_path / "m.py"
    p.write_text(src)
    out = tmp_path / "m.mpy"
    subprocess.run([str(MPY_CROSS), "-s", "<cart>", "-o", str(out), str(p)], check=True)
    return out


def _run(tmp_path, body):
    exe = require_unix_mp(board_model=True, why="the code area's C")
    script = tmp_path / "drive.py"
    script.write_text("import sys\nsys.path.insert(0, %r)\n" % runtime_tree() + body)
    out = subprocess.run([exe, "-X", "heapsize=64m", str(script)],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    return [ln for ln in out.stdout.splitlines()]


def test_extents_are_written_top_down_walked_and_dropped(tmp_path):
    out = _run(tmp_path, '''
import moy_store, moy_code
moy_store.kvol_load(None, 4000)            # 96 blocks of area at the end
lo, hi = moy_code.area()
print("AREA", lo, hi)
a = moy_code.put(moy_code.PYTHON, "one", 1, b"a" * 100)
b = moy_code.put(moy_code.PYTHON, "two", 2, b"b" * 5000)
print("AT", a, b)
print("ENT", [(e[0], e[1], e[3], e[4], e[5], e[6]) for e in moy_code.entries()])
print("VIEW", bytes(moy_code.view(b)[:3]), len(moy_code.view(a)))
moy_code.drop(a)
print("LEFT", [e[3] for e in moy_code.entries()])
try:
    moy_code.view(a)
except OSError as e:
    print("GONE", e.args[0])
c = moy_code.put(moy_code.PYTHON, "three", 3, b"c" * 10)
print("REUSED", c == a)
try:
    moy_code.put(moy_code.PYTHON, "big", 4, bytes(96 * 4096))
except OSError as e:
    print("FULL", e.args[0])
''')
    got = dict(ln.split(" ", 1) for ln in out)
    lo, hi = map(int, got["AREA"].split())
    assert (lo, hi) == (4000 * 4096, 4096 * 4096)
    a, b = map(int, got["AT"].split())
    assert a == hi - 4096 and b == a - 2 * 4096      # from the back, whole sectors
    assert got["ENT"] == "[(%d, 8192, 'two', 2, 2, False), (%d, 4096, 'one', 1, 1, False)]" % (b, a)
    assert got["VIEW"] == "b'bbb' 100"
    assert got["LEFT"] == "['two']"
    assert got["GONE"] == "2"
    assert got["REUSED"] == "True"                  # a dropped extent is free space
    assert got["FULL"] == "28"


def test_an_extent_can_put_a_payload_byte_on_a_flash_page(tmp_path):
    """An S3 module in place has its text start an MMU page
    (native/moy_elf/moy_xip.h, THE POOL): the writer places that extent so
    the payload byte `page_at` lands on a 64 KB boundary of the medium,
    taking it from the highest run that holds the extent at any sector
    offset, and the slack above it stays free space, where a page_at that
    no sector offset can align places an extent as any other."""
    out = _run(tmp_path, '''
import moy_store, moy_code
moy_store.kvol_load(None, 4000)            # 96 blocks of area at the end
top = moy_code.put(moy_code.PYTHON, "top", 1, b"t" * 10)
x = moy_code.put(moy_code.ELF + 99, "x", 1, b"x" * 9000, 0x1f00)
y = moy_code.put(moy_code.ELF + 99, "y", 1, b"y" * 9000, 0x1f00)
odd = moy_code.put(moy_code.ELF + 99, "odd", 1, b"o" * 10, 0x1f01)
print("AT", top, x, y, odd)
''')
    got = dict(ln.split(" ", 1) for ln in out)
    top, x, y, odd = map(int, got["AT"].split())
    for at in (x, y):
        assert (at + 256 + 0x1f00) % 0x10000 == 0
    assert top - 0x10000 < x + 3 * 4096 <= top      # the highest run that aligns
    assert y + 3 * 4096 <= x - 0x10000 + 3 * 4096    # the next page down
    assert x + 3 * 4096 <= odd < top                # the slack above x is free space


def test_littlefs_grows_over_the_area_and_keeps_every_byte(tmp_path):
    out = _run(tmp_path, '''
import moy_store, moy_code, os, vfs
moy_store.kvol_load(None, 64)              # 256 KB of LittleFS
vfs.mount(moy_store.KVfs(), "/kv")
print("SIZE", os.statvfs("/kv")[2])
top = moy_code.put(moy_code.PYTHON, "top", 1, b"t" * 10)
blob = bytes(range(256)) * 512             # 128 KB
for i in range(4):
    with open("/kv/f%d" % i, "wb") as f:
        f.write(blob)
print("GREW", moy_store.kvol()[2] > 64)
low = moy_store.kvol()[2] * 4096
# an extent on the boundary, unpinned: LittleFS takes it when it needs room
mid = moy_code.put(moy_code.PYTHON, "mid", 2, b"m" * 10)
for e in moy_code.entries():
    pass
pinned = moy_code.put(moy_code.PYTHON, "pin", 3, b"p" * 10)
moy_code.pin(pinned, True)
for i in range(4, 40):
    with open("/kv/f%d" % i, "wb") as f:
        f.write(blob)
print("KEPT", sorted(e[3] for e in moy_code.entries()))
print("SAME", all(open("/kv/f%d" % i, "rb").read() == blob for i in range(40)))
print("STAT", os.statvfs("/kv")[2], moy_store.kvol()[2])
''')
    got = dict(ln.split(" ", 1) for ln in out)
    assert got["SIZE"] == "4095"                    # every block but the area's last
    assert got["GREW"] == "True"
    assert got["SAME"] == "True"
    assert "'pin'" in got["KEPT"] and "'top'" in got["KEPT"]


def test_growth_takes_an_extent_that_never_ran_and_stops_at_a_held_one(tmp_path):
    out = _run(tmp_path, '''
import moy_store, moy_code, os, vfs
moy_store.kvol_load(None, 4090)            # six sectors of area
vfs.mount(moy_store.KVfs(), "/kv")
held = moy_code.put(moy_code.PYTHON, "held", 1, b"h" * 10)    # the top sector
cache = moy_code.put(moy_code.PYTHON, "cache", 1, b"c" * 10)  # the one below
moy_code.pin(held, True)
blob = bytes(4096 * 16)
try:
    i = 0
    while True:
        with open("/kv/f%d" % i, "wb") as f:
            f.write(blob)
        i += 1
except OSError as e:
    print("NOSPC", e.args[0])
print("KEPT", [e[3] for e in moy_code.entries()], moy_store.kvol()[2])
print("READ", all(open("/kv/" + n, "rb").read() == blob for n in os.listdir("/kv")
                  if os.stat("/kv/" + n)[6] == len(blob)))
''')
    got = dict(ln.split(" ", 1) for ln in out)
    assert got["NOSPC"] == "28"
    assert got["KEPT"] == "['held'] 4095"           # data wins over a cache, not over a run
    assert got["READ"] == "True"


def test_the_free_figure_is_what_a_write_can_have(tmp_path):
    """Code nothing runs is a cache a write drops, so it takes nothing from
    the free figure an install is held to (cart_index.room_why); an extent in
    use bounds the figure where it stops the growth, and gives it back."""
    out = _run(tmp_path, '''
import moy_store, moy_code, os, vfs
moy_store.kvol_load(None, 4000)            # 96 blocks of area, 95 to grow into
vfs.mount(moy_store.KVfs(), "/kv")
free = lambda: os.statvfs("/kv")[3]
was = free()
top = moy_code.put(moy_code.PYTHON, "top", 1, bytes(9 * 4096))
low = moy_code.put(moy_code.PYTHON, "low", 1, bytes(29 * 4096))
print("CACHE", free() - was)
moy_code.use(low, True)
print("RUNS", os.statvfs("/kv")[2] * 4096 == low, free() < was)
moy_code.use(low, False)
print("OVER", free() - was)
n = 0
block = bytes(4096)
with open("/kv/big", "wb") as f:
    while n < was - 8:                     # LittleFS's own index blocks among them
        f.write(block)
        n += 1
print("WROTE", os.stat("/kv/big")[6] == n * 4096, [e[3] for e in moy_code.entries()])
''')
    got = dict(ln.split(" ", 1) for ln in out)
    assert got["CACHE"] == "0"
    assert got["RUNS"] == "True True"
    assert got["OVER"] == "0"
    assert got["WROTE"] == "True []"


def test_what_a_restart_gives_is_the_code_that_only_ran(tmp_path):
    """size(): a Python extent that ran holds its place until the reset, so a
    restart gives the store what is above it, up to the lowest one that runs
    now (a service starts again); code nothing ran gives nothing more."""
    out = _run(tmp_path, '''
import moy_store, moy_code, code_area, os, vfs
print("NONE", moy_code.size(), code_area.restart_gives(100, 4096))
moy_store.kvol_load(None, 4000)
vfs.mount(moy_store.KVfs(), "/kv")
def gives():
    st = os.statvfs("/kv")
    now, after = moy_code.size()
    return now == st[2], after * 4096, code_area.restart_gives(st[2], st[0]) == (after - now) * 4096
runs = moy_code.put(moy_code.PYTHON, "runs", 1, bytes(9 * 4096))
ran = moy_code.put(moy_code.PYTHON, "ran", 1, bytes(29 * 4096))
now, after = moy_code.size()
print("CACHE", after - now)
full = after * 4096
moy_code.pin(ran, True)
moy_code.pin(ran, False)
print("RAN", gives() == (True, full, True), moy_code.size()[0] * 4096 == ran)
moy_code.pin(runs, True)
print("RUNS", gives() == (True, runs, True))
moy_code.pin(ran, True)
print("BOTH", gives() == (True, ran, True))
print("CARD", code_area.restart_gives(os.statvfs("/kv")[2] + 1, 4096))
''')
    got = dict(ln.split(" ", 1) for ln in out)
    assert got == {"NONE": "None 0", "CACHE": "0", "RAN": "True True", "RUNS": "True",
                   "BOTH": "True", "CARD": "0"}


def test_growth_stops_where_the_free_figure_does(tmp_path):
    """An extent in use below a cache: LittleFS gets every block up to it and
    none past it, the cache above it among them, as the figure said."""
    out = _run(tmp_path, '''
import moy_store, moy_code, os, vfs
moy_store.kvol_load(None, 4000)
vfs.mount(moy_store.KVfs(), "/kv")
moy_code.put(moy_code.PYTHON, "cache", 1, bytes(9 * 4096))
low = moy_code.put(moy_code.PYTHON, "low", 1, bytes(29 * 4096))
moy_code.use(low, True)
print("SAID", os.statvfs("/kv")[2] * 4096 == low)
try:
    with open("/kv/big", "wb") as f:
        while True:
            f.write(bytes(4096))
except OSError as e:
    print("NOSPC", e.args[0])
print("STOPS", moy_store.kvol()[2] * 4096 == low, sorted(e[3] for e in moy_code.entries()))
''')
    got = dict(ln.split(" ", 1) for ln in out)
    assert got["SAID"] == "True" and got["NOSPC"] == "28"
    assert got["STOPS"] == "True ['cache', 'low']"


def test_a_store_full_to_its_end_keeps_the_areas_last_sector(tmp_path):
    """The mark that the store was made with an area, which its OTA layout
    reads (moy_ota.h, THE LAYOUT): LittleFS grows over every other sector."""
    out = _run(tmp_path, '''
import moy_store, moy_code, os, vfs
moy_store.kvol_load(None, 4090)            # six sectors of area, no extent
vfs.mount(moy_store.KVfs(), "/kv")
print("SIZE", os.statvfs("/kv")[2])
blob = bytes(4096 * 2)
try:
    i = 0
    while True:
        with open("/kv/f%d" % i, "wb") as f:
            f.write(blob)
        i += 1
except OSError as e:
    print("NOSPC", e.args[0])
print("LFS", moy_store.kvol()[2])
print("AREA", moy_code.area())
one = moy_code.put(moy_code.PYTHON, "one", 1, b"o" * 10)
print("PUT", one, os.statvfs("/kv")[2])
''')
    got = dict(ln.split(" ", 1) for ln in out)
    assert got["SIZE"] == "4095"
    assert got["NOSPC"] == "28"
    assert got["LFS"] == "4095"
    assert got["AREA"] == "(%d, %d)" % (4095 * 4096, 4096 * 4096)
    assert got["PUT"] == "%d 4095" % (4095 * 4096)  # the sector still takes an extent


def test_littlefs_never_grows_into_the_floor(tmp_path):
    """THE FLOOR (moy_code.h): the area's last `code_floor_kib` stays code's
    however full the store gets. A store that would need it answers NOSPC,
    its size is what LittleFS may reach, and an extent still goes down in
    the floor."""
    out = _run(tmp_path, '''
import moy_store, moy_code, os, vfs
print("FLOOR0", moy_code.floor())
moy_code.floor(64)                         # 16 sectors of a 96-sector area
moy_store.kvol_load(None, 4000)
vfs.mount(moy_store.KVfs(), "/kv")
print("SIZE", os.statvfs("/kv")[2])
blob = bytes(4096 * 2)
try:
    i = 0
    while True:
        with open("/kv/f%d" % i, "wb") as f:
            f.write(blob)
        i += 1
except OSError as e:
    print("NOSPC", e.args[0])
print("LFS", moy_store.kvol()[2], os.statvfs("/kv")[2])
print("AREA", moy_code.area())
at = moy_code.put(moy_code.PYTHON, "code", 1, bytes(15 * 4096 - 256))
print("PUT", at, os.statvfs("/kv")[2])
print("SAME", all(open("/kv/f%d" % k, "rb").read() == blob for k in range(i)))
''')
    got = dict(ln.split(" ", 1) for ln in out)
    assert got["FLOOR0"] == "4096"                  # none set: the area's last sector
    assert got["SIZE"] == "4080"                    # every block short of the floor
    assert got["NOSPC"] == "28"
    assert got["LFS"] == "4080 4080"
    assert got["AREA"] == "(%d, %d)" % (4080 * 4096, 4096 * 4096)
    assert got["PUT"] == "%d 4080" % (4081 * 4096)  # the floor still takes code
    assert got["SAME"] == "True"


def test_every_area_in_a_store_keeps_its_floor():
    """Every board whose store's tail is its code area declares the room
    LittleFS never grows into (owner, 2026-12-09: 160 KiB on the C3, 512 KiB
    on the consoles)."""
    tails = [b for b in _boards() if board_config.code_area(b)]
    assert tails
    for b in tails:
        floor = board_config.code_floor_kib(b)
        assert floor == (160 if board_config.load(b)["board"].get("tier") == "headless" else 512), b


def test_a_compiled_main_runs_in_place_from_the_area_and_from_ram_without(tmp_path):
    mpy = _mpy(tmp_path)
    out = _run(tmp_path, '''
import moy_store, moy_code, vfs
import code_area
data = open(%r, "rb").read()
moy_store.kvol_load(None, 4000)
image = code_area.romfs([("main.mpy", data)])
at = moy_code.put(moy_code.PYTHON, "c", 1, image)
f = vfs.VfsRom(moy_code.view(at)).open("main.mpy", "rb")
g = {"add": 100}
print("AREA", moy_code.run(f, g), g["ans"])
g = {"add": 1}
print("RAM", moy_code.run(data, g), g["ans"])
''' % str(mpy))
    got = dict(ln.split(" ", 1) for ln in out)
    assert got["AREA"] == "True 142"
    assert got["RAM"] == "False 43"


def test_install_runs_and_evicts_by_the_carts_identity(tmp_path):
    cart = tmp_path / "c.moy"
    cart.mkdir()
    (cart / "main.mpy").write_bytes(_mpy(tmp_path).read_bytes())
    out = _run(tmp_path, '''
import moy_store, moy_code, os
import code_area
moy_store.kvol_load(None, 4095)            # one sector: one cart's extent at a time
cart = {"id": "moybyte.c", "path": %r, "version": 1, "main": "main.mpy"}
other = {"id": "moybyte.o", "path": %r, "version": 1, "main": "main.mpy"}
code_area.install(other)                   # installed, never run: the cache
ns = {"add": 100}
r = code_area.run(cart, ns)
print("RUN", r.where, ns["ans"], [e[3] for e in moy_code.entries()])
print("AGAIN", code_area.install(cart) == r.at, code_area.installed(cart) == r.at)
cart["version"] = 2                         # a new version: a new extent, the old dropped
print("NEW", code_area.install(other), [e[3] for e in moy_code.entries()])
r.release()
print("HELD", code_area.install(cart))      # the run's bytes stay until the reset
moy_store.kvol_load(moy_store.kvol_image())
at = code_area.install(cart)
print("SWAP", [(e[3], e[0] == at) for e in moy_code.entries()])
code_area.forget(cart)
print("FORGOT", moy_code.entries())
moy_store.kvol_load(None)                   # a store that fills its partition: no area
ns = {"add": 1}
r = code_area.run(cart, ns)
print("NOAREA", moy_code.area(), r.where, ns["ans"])
''' % (str(cart), str(cart)))
    got = dict(ln.split(" ", 1) for ln in out)
    assert got["RUN"] == "area 142 ['moybyte.c']"   # the other's extent evicted for it
    assert got["AGAIN"] == "True True"
    assert got["NEW"] == "None ['moybyte.c']"       # a running one is never evicted
    assert got["HELD"] == "None"
    assert got["SWAP"] == "[('moybyte.c', True)]"
    assert got["FORGOT"] == "[]"
    assert got["NOAREA"] == "None ram 43"


def test_an_open_reads_its_carts_code_once_for_the_guard_and_the_install(tmp_path):
    """The crash guard's proof and the area's install both go by the code's
    signature, which reads every code file whole off the store: the Player
    takes it once an open (`_gate_spec`) and hands it to both."""
    cart = tmp_path / "c.moy"
    cart.mkdir()
    (cart / "main.mpy").write_bytes(_mpy(tmp_path).read_bytes())
    out = _run(tmp_path, '''
import moy_store
import code_area, crash_guard
moy_store.kvol_load(None, 4095)
cart = {"id": "moybyte.c", "path": %r, "version": 1, "main": "main.mpy"}
sig = code_area.signature(cart)
plain = crash_guard.cart_proof(cart)
def unread(cart):
    raise RuntimeError("read again")
code_area.signature = unread
print("PROOF", crash_guard.cart_proof(cart, sig) == plain != None)
ns = {"add": 100}
r = code_area.run(cart, ns, sig)
print("RUN", r.where, ns["ans"])
''' % str(cart))
    got = dict(ln.split(" ", 1) for ln in out)
    assert got == {"PROOF": "True", "RUN": "area 142"}


def test_an_edit_that_keeps_the_size_and_the_time_runs_its_new_code(tmp_path):
    """An extent is filed under its cart's code as it reads: a main.mpy
    replaced by one of the same size whose time is kept (an edit inside
    FAT's two seconds, a restore that keeps times) runs the new code, never
    the extent of the old."""
    cart = tmp_path / "c.moy"
    cart.mkdir()
    old, new = _mpy(tmp_path).read_bytes(), _mpy(tmp_path, CART.replace("41", "31")).read_bytes()
    assert len(old) == len(new) and old != new
    (cart / "main.mpy").write_bytes(old)
    (tmp_path / "new.mpy").write_bytes(new)
    out = _run(tmp_path, '''
import moy_store, os
import code_area
moy_store.kvol_load(None, 4000)
cart = {"id": "moybyte.c", "path": %r, "version": 1, "main": "main.mpy"}
ns = {"add": 100}
r = code_area.run(cart, ns)
print("OLD", r.where, ns["ans"])
r.release()
main = cart["path"] + "/main.mpy"
was = os.stat(main)
open(main, "wb").write(open(%r, "rb").read())


class KeptTime:                             # the edit kept main's size and time
    def stat(self, p):
        return was if p == main else os.stat(p)

    def __getattr__(self, name):
        return getattr(os, name)


code_area.os = KeptTime()
ns = {"add": 100}
r = code_area.run(cart, ns)
print("NEW", r.where, ns["ans"])
''' % (str(cart), str(tmp_path / "new.mpy")))
    got = dict(ln.split(" ", 1) for ln in out)
    assert got == {"OLD": "area 142", "NEW": "area 132"}


def test_a_signature_chains_each_files_crc_in_c_and_allocates_nothing_per_byte(tmp_path):
    """`signature` is a crc32 over the version and each code file's name and
    bytes, each file's taken by moy_store.crc_file: the number binascii's
    chain over the same bytes gives, and the same heap, its names and the
    files' list, for a 60 KB main as for a 1 KB one. A crc chained in
    Python allocates a buffer and an int per piece it reads."""
    import binascii
    carts = {}
    for size in (1 << 10, 60 << 10):
        cart = tmp_path / ("c%05d.moy" % size)
        (cart / "lib").mkdir(parents=True)
        files = {"main.mpy": bytes(i * 7 & 0xFF for i in range(size)),
                 "lib/a.mpy": b"M" * 300, "lib/b.mpy": b"N" * 500}
        for name, data in files.items():
            (cart / name).write_bytes(data)
        crc = binascii.crc32(b"3;")
        for name in ("main.mpy", "lib/a.mpy", "lib/b.mpy"):
            crc = binascii.crc32(files[name], binascii.crc32(name.encode(), crc))
        carts[size] = (str(cart), crc & 0x7FFFFFFF)
    out = _run(tmp_path, """
import gc
import code_area
for size, path in %r:
    cart = {"id": "moybyte.c", "path": path, "version": 3, "main": "main.mpy"}
    code_area.signature(cart)
    gc.collect()
    a = gc.mem_alloc()
    sig = code_area.signature(cart)
    print(size, sig, gc.mem_alloc() - a)
""" % [(k, v[0]) for k, v in carts.items()])
    got = {int(k): (int(s), int(n)) for k, s, n in (ln.split() for ln in out)}
    assert {k: s for k, (s, _n) in got.items()} == {k: v[1] for k, v in carts.items()}
    small, big = got[1 << 10][1], got[60 << 10][1]
    assert big - small <= 256 and big <= 2560, got


def test_an_install_writes_its_image_from_the_files_as_they_lie(tmp_path):
    """The extent is the ROMFS image of the cart's files (`romfs`), but its
    bytes come from the files by the C writer (`moy_code.put_file`'s pieces):
    the heap holds the records' few bytes, never a copy of the code, so a big
    cart's install cannot force the gc heap to grow (#320)."""
    cart = _lib_cart(tmp_path)
    big = "\n".join("def f%d(a):\n    return a * %d + len('%s')" % (i, i, "x" * 40)
                     for i in range(2400))
    (cart / "main.mpy").write_bytes(_mpy(tmp_path, big + "\nans = 1\nwhere = ''\n").read_bytes())
    out = _run(tmp_path, '''
import gc, moy_store, moy_code
import code_area
moy_store.kvol_load(None, 4000)
cart = {"id": "moybyte.lib", "path": %r, "version": 1, "main": "main.mpy"}
files = [(n, open(cart["path"] + "/" + n, "rb").read()) for n in code_area._code_files(cart)]
img = code_area.romfs(files)
gc.collect()
gc.disable()
a = gc.mem_alloc()
at = code_area.install(cart)
spent = gc.mem_alloc() - a
gc.enable()
print("SAME", bytes(moy_code.view(at)[:len(img)]) == img, len(img) > 80000)
print("HEAP", spent < len(img) // 10, spent, len(img))
''' % str(cart))
    got = dict(ln.split(" ", 1) for ln in out)
    assert got["SAME"] == "True True"
    assert got["HEAP"].startswith("True"), got["HEAP"]


def test_romfs_images_mount_as_micropythons_own(tmp_path):
    out = _run(tmp_path, '''
import vfs, code_area
for files in ([("a", b"x")], [("main.mpy", bytes(range(256)) * 3), ("b.mpy", b"")]):
    img = code_area.romfs(files)
    fs = vfs.VfsRom(img)
    print("RT", len(img) % 2, [(n, fs.open(n, "rb").read() == d) for n, d in files])
''')
    for ln in out:
        assert ln.startswith("RT 0 ") and "False" not in ln


def test_a_compiled_cart_is_compiled_and_carries_no_source(tmp_path):
    out = compile_cart(ROOT / "system_carts/moybyte.notes.moy", tmp_path / "n.moy", module=True)
    man = json.loads((out / "manifest.json").read_text())
    assert man["main"] == "main.mpy"
    assert (out / "main.mpy").read_bytes()[:1] == b"M"
    assert not (out / "main.py").exists() and not (out / "src").exists()
    from runtime import moy_carts
    assert moy_carts.is_compiled(man) and not moy_carts.is_python(man)
    kept = compile_cart(ROOT / "system_carts/moybyte.notes.moy", tmp_path / "k.moy",
                        keep_src=True, module=True)
    assert (kept / "src/main.py").exists()


COPY_CART = '''
x = 41
def f():
    return x + 1
ans = f() + add
'''


def _copy_cart(tmp_path, src=COPY_CART):
    """A source cart compiled in the official apps' layout: main.py, and
    main.mpy beside it."""
    cart = tmp_path / "src.moy"
    cart.mkdir(parents=True)
    (cart / "manifest.json").write_text(json.dumps({"title": "Copy", "id": "moybyte.copy",
                                                     "version": 1, "main": "main.py"}))
    (cart / "main.py").write_text(src)
    return compile_cart(cart, tmp_path / "copy.moy")


def test_a_cart_keeps_its_source_as_main_with_the_compiled_copy_beside(tmp_path):
    import struct
    import zlib
    from runtime import moy_carts
    out = _copy_cart(tmp_path)
    man = json.loads((out / "manifest.json").read_text())
    assert man["main"] == "main.py" and (out / "main.py").read_text() == COPY_CART
    assert not moy_carts.is_compiled(man) and moy_carts.is_python(man)
    mpy = (out / "main.mpy").read_bytes()
    src = COPY_CART.encode()
    assert mpy[:1] == b"M" and mpy[-4:] == b"MOYS"
    assert struct.unpack("<III", mpy[-16:-4]) == (len(src), zlib.crc32(src), 0)
    laid = _copy_cart(tmp_path / "l", "def _layout(w, h, fs):\n    pass\n")
    assert struct.unpack("<I", (laid / "main.mpy").read_bytes()[-8:-4]) == (1,)


def test_the_load_runs_a_current_copy_and_reads_no_source(tmp_path):
    """The store's load (moy_cat.c) over the host's C: a copy that names main
    as it stands leaves `src` None and names the copy; the source reads on
    demand. A main changed behind the copy's back (same length, other bytes)
    is the source again, with no copy; and the Editor's write drops it."""
    from runtime import moy_carts
    out = _copy_cart(tmp_path)
    c = moy_carts.load(str(out))
    assert c["src"] is None and c["mpy"] == "main.mpy" and c["mpy_layout"] is False
    assert moy_carts.compiled_copy(c) == "main.mpy"
    assert moy_carts.source_text(c) == COPY_CART and c["src"] == COPY_CART
    (out / "main.py").write_text(COPY_CART.replace("41", "40"))
    c = moy_carts.load(str(out))
    assert c["mpy"] is None and "40" in c["src"]
    (out / "main.py").write_text(COPY_CART)
    c = moy_carts.load(str(out))
    assert c["mpy"] == "main.mpy"
    moy_carts.source_text(c)
    assert moy_carts.save_code(c, COPY_CART.replace("41", "1"))[0] == moy_carts.SAVE_OK
    assert c["mpy"] is None and not (out / "main.mpy").exists()
    assert moy_carts.load(str(out))["src"] == COPY_CART.replace("41", "1")


def test_a_copy_runs_from_the_area_and_its_edit_runs_its_source(tmp_path):
    """On a console: the copy's cart runs from the area with no source read
    (the load's `src` None), the Editor's write drops the copy, and the next
    load runs the edited source."""
    out = _copy_cart(tmp_path)
    got = _run(tmp_path, '''
import moy_store, moy_code, moy_carts, code_area
moy_store.kvol_load(None, 4000)
c = moy_carts.load(%r)
print("LOAD", c["src"], c["mpy"], code_area.runs(c))
ns = {"add": 100}
r = code_area.run(c, ns)
print("RUN", r.where, ns["ans"])
r.release()
moy_carts.source_text(c)
print("SAVE", moy_carts.save_code(c, c["src"].replace("41", "1"))[0] == moy_carts.SAVE_OK)
c = moy_carts.load(%r)
print("EDIT", c["mpy"], code_area.runs(c))
ns = {"add": 100}
exec(compile(c["src"], "<cart>", "exec"), ns)
print("SRC", ns["ans"])
''' % (str(out), str(out)))
    got = dict(ln.split(" ", 1) for ln in got)
    assert got["LOAD"] == "None main.mpy True"
    assert got["RUN"] == "area 142"
    assert got["SAVE"] == "True"
    assert got["EDIT"] == "None False"
    assert got["SRC"] == "102"


def _boards():
    return sorted(p.parent for p in (ROOT / "firmware").glob("*/board.toml"))


def test_every_board_with_an_area_reads_its_code_in_place():
    """A board's area is worth its flash only if the code in it runs where it
    lies: MicroPython reads an .mpy in place only with MICROPY_VFS_ROM, and
    without it every compiled cart is copied into RAM with no word said. A
    headless board runs no Python cart, and its area holds its apps'
    services' Lua chunks alone (device/zero_svc.py, THE CODE AREA), which
    take Lua's VM and no VFS_ROM. The store holds LittleFS's first step
    above the floor."""
    with_area = [b for b in _boards() if board_config.code_area(b)]
    assert with_area, "no board declares a code area"
    for b in with_area:
        hdrs = list(b.glob("boards/*/mpconfigboard.h"))
        assert hdrs, b
        headless = board_config.load(b)["board"].get("tier") == "headless"
        if headless:
            assert "moy_lua" in board_config.native_modules(b), b
        for h in hdrs if not headless else ():
            assert re.search(r"#define\s+MICROPY_VFS_ROM\s+\(1\)", h.read_text()), h
        for c in b.glob("boards/*/partitions*.csv"):
            first, most = store_image.lfs_blocks(_store_bytes(c) // 4096, board_config.code_floor_kib(b))
            assert first < most, c


def test_an_image_takes_the_release_lua_key():
    """MOY_CODE_LUA_PUB, the key a Lua extent verifies under, is the release
    key's public half (tools/lua_sign.py); a bench image's second one is
    tests/test_bench_keys.py's."""
    from tools import lua_sign
    assert board_config.lua_pub_define() == ",".join(
        "0x" + lua_sign.PUBLIC_KEY[i:i + 2] for i in range(0, 64, 2))


def _store_bytes(csv):
    """The "vfs" partition's size: its row's, or with none the tail past the
    last row up to the flash's end, which MicroPython builds the vfs over."""
    end = 0
    for line in csv.read_text().splitlines():
        cells = [x.strip() for x in line.split(",")]
        if len(cells) < 5 or cells[0].startswith("#"):
            continue
        if cells[0] == "vfs":
            return int(cells[4], 16)
        end = max(end, int(cells[3], 16) + int(cells[4], 16))
    mb = re.search(r"^CONFIG_ESPTOOLPY_FLASHSIZE_(\d+)MB=y",
                   (csv.parent / "sdkconfig.board").read_text(), re.M)
    return int(mb.group(1)) * 1024 * 1024 - end


def test_the_website_install_and_the_kernel_format_draw_one_boundary():
    """A store the website writes (tools/store_image.py) and one the kernel
    formats (moy_kvfs.c's kv_first) leave the code area the same room: the
    first step is LittleFS's and the rest the area's, up to the floor. The
    rule is two copies, one per side of the flash, held together here."""
    src = (ROOT / "native/moy_store/moy_kvfs.c").read_text()
    body = src[src.index("static uint32_t kv_first"):]
    body = body[:body.index("\n}\n")]
    assert "(MOY_CODE_FLOOR_KIB + 3u) / 4u" in body
    assert "MOY_CODE_STEP + floor >= k->blocks" in body and "return MOY_CODE_STEP;" in body
    hdr = (ROOT / "native/moy_store/moy_code.h").read_text()
    assert re.search(r"#define MOY_CODE_STEP\s+%du" % store_image.STEP, hdr)
    assert store_image.lfs_blocks(1632, 512) == (64, 1504)
    assert store_image.lfs_blocks(1632, 0) == (1632, 1632)     # no area
    assert store_image.lfs_blocks(150, 512) == (150, 150)      # no room for one


def test_small_files_that_run_out_at_their_close_are_written_whole(tmp_path):
    """A file under littlefs's inline size goes down in its directory's commit
    at the close, so a full store runs out THERE, not in the write: the close
    (sync) is made again once the area gave room, and every file reads back."""
    out = _run(tmp_path, '''
import moy_store, os, vfs
moy_store.kvol_load(None, 8)
vfs.mount(moy_store.KVfs(), "/kv")
os.mkdir("/kv/d")
for i in range(600):
    with open("/kv/d/%d" % i, "wb") as f:
        f.write(b"%05d" % i * 10)
print("GREW", moy_store.kvol()[2])
print("SAME", all(open("/kv/d/%d" % i, "rb").read() == b"%05d" % i * 10 for i in range(600)))
for i in range(40):
    os.mkdir("/kv/e%d" % i)
print("DIRS", len([n for n in os.listdir("/kv") if n.startswith("e")]))
''')
    got = dict(ln.split(" ", 1) for ln in out)
    assert int(got["GREW"]) > 8
    assert got["SAME"] == "True"
    assert got["DIRS"] == "40"


def test_a_file_appended_a_piece_an_open_grows_the_store_and_reads_back(tmp_path):
    """An append (`ab`) that runs out goes on from the file's end once the
    area gave room, whatever the position stood at when it was opened: each
    piece written in an open of its own past the store's first step, as the
    raw REPL writes a cart, reads back whole in a store that grew by steps,
    never to the floor."""
    out = _run(tmp_path, '''
import moy_store, os, vfs
moy_store.kvol_load(None, 64)
vfs.mount(moy_store.KVfs(), "/kv")
with open("/kv/big", "wb") as f:
    f.write(bytes(4096 * 50))
piece = bytes(range(256)) * 4
with open("/kv/x", "wb") as f:
    pass
for i in range(300):
    with open("/kv/x", "ab") as f:
        f.write(piece)
print("GREW", moy_store.kvol()[2])
print("SAME", open("/kv/x", "rb").read() == piece * 300)
''')
    got = dict(ln.split(" ", 1) for ln in out)
    assert 64 < int(got["GREW"]) < 4095
    assert got["SAME"] == "True"


CUT = '''
import moy_store, moy_code, os, vfs
moy_store.kvol_load(None, 4000)
vfs.mount(moy_store.KVfs(), "/kv")
with open("/kv/keep", "wb") as f:
    f.write(b"kept")
at = moy_code.put(moy_code.PYTHON, "c", 1, b"p" * 5000)
img = bytearray(moy_store.kvol_image())
vfs.umount("/kv")
def ff(a, b):
    img[a:b] = b"\\xff" * (b - a)
STAGE
moy_store.kvol_load(img)
img = None
vfs.mount(moy_store.KVfs(), "/kv")
print("STORE", open("/kv/keep", "rb").read())
print("ENT", moy_code.entries())
again = moy_code.put(moy_code.PYTHON, "c", 1, b"q" * 5000)
print("REUSED", again == at, bytes(moy_code.view(again)[:2]))
'''

# The stages a put goes through (moy_code_put): erase, payload, header, commit.
STAGES = {
    "erased": "ff(at, at + 8192)",
    "payload partly down": "ff(at, at + 256); ff(at + 256 + 3000, at + 8192)",
    "payload down, no header": "ff(at, at + 256)",
    "header down, no commit": "ff(at + 128, at + 132)",
    "torn header": "ff(at + 60, at + 128)",
}


@pytest.mark.parametrize("stage", sorted(STAGES))
def test_a_put_cut_short_leaves_free_space_and_a_whole_store(tmp_path, stage):
    out = _run(tmp_path, CUT.replace("STAGE", STAGES[stage]))
    got = dict(ln.split(" ", 1) for ln in out)
    assert got["STORE"] == "b'kept'"
    assert got["ENT"] == "[]"
    assert got["REUSED"] == "True b'qq'"


def test_a_cart_updated_while_it_runs_keeps_its_old_code_until_it_stops(tmp_path):
    mpy = _mpy(tmp_path)
    cart = tmp_path / "c.moy"
    cart.mkdir()
    (cart / "main.mpy").write_bytes(mpy.read_bytes())
    out = _run(tmp_path, '''
import moy_store, moy_code
import code_area
moy_store.kvol_load(None, 4093)            # three sectors
cart = {"id": "moybyte.c", "path": %r, "version": 1, "main": "main.mpy"}
ns = {"add": 100}
old = code_area.run(cart, ns)
cart["version"] = 2                         # the update lands while it runs
new = code_area.install(cart)
print("BOTH", new != old.at, [e[3] for e in moy_code.entries()])
print("OLDCODE", ns["f"]())                 # the running code still reads its bytes
filler = moy_code.put(moy_code.PYTHON, "other", 1, b"x")
try:
    moy_code.put(moy_code.PYTHON, "more", 1, b"x")
    print("FULL", False)
except OSError as e:
    print("FULL", e.args[0])                # the old extent's sectors stay held
old.release()                               # the run stops: its extent goes
print("GONE", sorted(e[3] for e in moy_code.entries()))
try:
    moy_code.put(moy_code.PYTHON, "more", 1, b"x")
    print("STILL", False)
except OSError as e:
    print("STILL", e.args[0])               # ...but its sectors stay held until a reset
moy_store.kvol_load(moy_store.kvol_image())  # the host's reset: the same medium, mounted again
print("RESET", moy_code.put(moy_code.PYTHON, "more", 1, b"x") > 0)
''' % str(cart))
    got = dict(ln.split(" ", 1) for ln in out)
    assert got["BOTH"] == "True ['moybyte.c']"
    assert got["OLDCODE"] == "42"
    assert got["FULL"] == "28"
    assert got["GONE"] == "['moybyte.c', 'other']"
    assert got["STILL"] == "28"
    assert got["RESET"] == "True"


NAMES = '''
zq_only_this_cart_names_it = 7
keep["zq_a_key_the_shell_keeps"] = zq_only_this_cart_names_it
'''


def test_names_a_cart_interned_in_place_outlive_its_run(tmp_path):
    """MicroPython's loader interns a name it reads from mapped bytes in place
    (persistentcode.c's load_qstr), and the qstr pool is never freed: a name
    the cart made new points into its extent for the rest of the boot, and a
    dict the shell keeps holds it. So an extent that ran keeps its bytes until
    a reset, dropped or not."""
    mpy = _mpy(tmp_path, NAMES)
    cart = tmp_path / "c.moy"
    cart.mkdir()
    (cart / "main.mpy").write_bytes(mpy.read_bytes())
    out = _run(tmp_path, '''
import moy_store, moy_code
import code_area
moy_store.kvol_load(None, 4094)            # two sectors: one extent and one more
cart = {"id": "moybyte.c", "path": %r, "version": 1, "main": "main.mpy"}
keep = {}
r = code_area.run(cart, {"keep": keep})
r.release()
code_area.forget(cart)
for i in range(2):
    try:
        moy_code.put(moy_code.PYTHON, "over%%d" %% i, 1, b"\\x00" * 3000)
    except OSError:
        pass
print("KEY", list(keep))
''' % str(cart))
    got = dict(ln.split(" ", 1) for ln in out)
    assert got["KEY"] == "['zq_a_key_the_shell_keeps']"


LIBCART = {
    "main.py": "import zq_helper\nans = zq_helper.twice(add)\nwhere = zq_helper.__file__\n",
    "lib/zq_helper.py": "def twice(x):\n    return 2 * x\n",
}


def _lib_cart(tmp_path):
    src = tmp_path / "src.moy"
    (src / "lib").mkdir(parents=True)
    (src / "manifest.json").write_text(json.dumps({"title": "Lib", "id": "moybyte.lib"}))
    for name, text in LIBCART.items():
        (src / name).write_text(text)
    return compile_cart(src, tmp_path / "lib.moy", module=True)


def test_a_compiled_carts_modules_import_from_its_extent_for_its_run(tmp_path):
    """A cart's `lib/*.mpy` go into its extent's image beside main; for the run
    the image is mounted and its lib/ is first on sys.path, so `import` reads
    the module in place. At the release the path, the module and the mount
    are gone. Without the area, the cart's own lib/ is the path."""
    cart = _lib_cart(tmp_path)
    assert (cart / "lib/zq_helper.mpy").exists() and not (cart / "lib/zq_helper.py").exists()
    out = _run(tmp_path, '''
import sys, vfs, moy_store, moy_code
import code_area
moy_store.kvol_load(None, 4000)
cart = {"id": "moybyte.lib", "path": %r, "version": 1, "main": "main.mpy"}
ns = {"add": 21}
r = code_area.run(cart, ns)
print("RUN", r.where, ns["ans"], ns["where"].startswith(r.lib), sys.path[0] == r.lib)
lib, mount = r.lib, r.mount
r.release()
import os
try:
    os.listdir(mount)
    mounted = True
except OSError:
    mounted = False
print("GONE", "zq_helper" in sys.modules, lib in sys.path, mounted)
moy_store.kvol_load(None)                   # no area: the cart's own lib/
ns = {"add": 5}
r = code_area.run(cart, ns)
print("RAM", r.where, ns["ans"], ns["where"].startswith(%r))
r.release()
print("RAMGONE", "zq_helper" in sys.modules)
''' % (str(cart), str(cart / "lib")))
    got = dict(ln.split(" ", 1) for ln in out)
    assert got["RUN"] == "area 42 True True"
    assert got["GONE"] == "False False False"
    assert got["RAM"] == "ram 10 True"
    assert got["RAMGONE"] == "False"


def test_a_compiled_cart_carries_its_modules_compiled(tmp_path):
    cart = _lib_cart(tmp_path)
    assert sorted(p.name for p in (cart / "lib").iterdir()) == ["zq_helper.mpy"]


# The unix port's Lua key (MOY_CODE_LUA_TEST_KEY, moy_code.c): its secret half.
LUA_TEST_SEED = b"moybyte code area host test key!"


def _signed(chunk, seed=LUA_TEST_SEED):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    return chunk + Ed25519PrivateKey.from_private_bytes(seed).sign(chunk)


def test_a_lua_chunk_is_committed_only_under_the_images_key(tmp_path):
    """A Lua extent is a chunk and its Ed25519 signature; the one writer
    verifies it where it was written and commits it only when it holds, from
    a buffer or streamed from a file (the C3's writer, no copy in the heap).
    A refused put leaves free space; any other kind takes no signature."""
    chunk = bytes(range(256)) * 20
    files = {
        "good": _signed(chunk),
        "flipped": bytes(b ^ (i == 100) for i, b in enumerate(_signed(chunk))),
        "other_key": _signed(chunk, b"a key this console does not hold"),
        "unsigned": chunk,
        "short": b"x" * 10,
    }
    out = _run(tmp_path, '''
import moy_store, moy_code, vfs
moy_store.kvol_load(None, 4000)
vfs.mount(moy_store.KVfs(), "/kv")
files = %r
for name, data in files.items():
    with open("/kv/" + name, "wb") as f:
        f.write(data)
first = None
for name in ("flipped", "other_key", "unsigned", "short", "good"):
    try:
        at = moy_code.put_file(moy_code.LUA, "c", 1, "/kv/" + name)
        print(name.upper(), "ok", at == first)
    except OSError as e:
        print(name.upper(), e.args[0])
        if first is None:
            first = moy_code.area()[1] - 8192
ents = moy_code.entries()
print("ENT", [(e[2], e[3]) for e in ents])
at = ents[0][0]
print("CHUNK", bytes(moy_code.chunk(at)) == files["good"][:-64])
try:
    moy_code.put(moy_code.LUA, "d", 1, files["flipped"])
    print("BUF", "ok")
except OSError as e:
    print("BUF", e.args[0])
print("BUFOK", moy_code.put(moy_code.LUA, "d", 1, files["good"]) > 0)
py = moy_code.put_file(moy_code.PYTHON, "p", 1, "/kv/unsigned")
print("PY", bytes(moy_code.view(py)) == files["unsigned"], moy_code.chunk(py))
''' % (files,))
    got = dict(ln.split(" ", 1) for ln in out)
    for name in ("FLIPPED", "OTHER_KEY", "UNSIGNED", "SHORT"):
        assert got[name] == "13", name
    assert got["GOOD"] == "ok True"                 # where the refused ones were: free
    assert got["ENT"] == "[(2, 'c')]"
    assert got["CHUNK"] == "True"
    assert got["BUF"] == "13" and got["BUFOK"] == "True"
    assert got["PY"] == "True None"


def test_a_lua_cart_loads_its_installed_chunk_by_offset(tmp_path):
    """moycore.load takes an installed Lua extent's offset where it takes a
    chunk's text (modmoycore.c's run_chunk): the chunk the area's writer
    verified, loaded in mode "bf" with its code in place, and it runs as the
    text does. Any other offset is refused, and so is any other binary."""
    from test_lua_fixed import build
    exe = build()
    src = tmp_path / "main.lua"
    src.write_text("N = 0 function _update() N = N + 1 end function _draw() cls(1) end G = 'fixed'")
    chunk = tmp_path / "main.luac"
    subprocess.run([exe, "dump", str(src), str(chunk)], check=True)
    signed = _signed(chunk.read_bytes())
    out = _run(tmp_path, '''
import moy_store, moy_code, moycore, vfs
from array import array
moy_store.kvol_load(None, 4000)
vfs.mount(moy_store.KVfs(), "/kv")
with open("/kv/c.luac", "wb") as f:
    f.write(%r)
at = moy_code.put_file(moy_code.LUA, "moybyte.c", 1, "/kv/c.luac")
py = moy_code.put(moy_code.PYTHON, "moybyte.p", 1, b"x" * 100)
def begin():
    fb = bytearray(16 * 16 * 2)
    snap = array("i", bytearray(4 * moycore.SNAP_LEN))
    aq = array("i", bytearray(4 * (1 + moycore.AQ_SLOTS * moycore.AQ_MAX)))
    return moycore.run_begin(fb, 16, 16, None, None, None, 0, 0, snap, aq, None,
                             None, None, True, None, None), fb, snap, aq
r = begin()
print("LOAD", moycore.load([(at, "@cart")]))
moycore.tick(1 / 30)
moycore.tick(1 / 30)
print("RAN", moycore.get_global("N"), moycore.get_global("G"))
moycore.close()
print("HELD", [e[6] for e in moy_code.entries() if e[0] == at])
for bad in (py, at + 4096, 12345):
    r = begin()
    print("BAD", moycore.load([(bad, "@cart")]))
    moycore.close()
r = begin()
print("TEXT", "binary" in moycore.load([("".join(chr(c) for c in moy_code.chunk(at)), "@cart")]))
moycore.close()
''' % (signed,))
    got = [ln.split(" ", 1) for ln in out]
    assert ["LOAD", "None"] in got
    assert ["RAN", "2 fixed"] in got
    assert ["HELD", "[False]"] in got               # its state closed: it let it go
    assert [v for k, v in got if k == "BAD"] == ["moycore: no installed chunk there"] * 3
    assert ["TEXT", "True"] in got                  # the same bytes as text: refused


def test_a_service_runs_its_installed_chunks_in_place(tmp_path):
    """A Zero's service whose scripts carry their signed chunks beside them
    (device/zero_svc.py, THE CODE AREA) runs them from the code area: the
    first start writes each into an extent, a later one finds it there, and
    moycore.svc_start takes the offsets where it takes texts, loading each
    chunk where it lies. An offset that holds no Lua chunk is refused; a
    script with no chunk, or one the image's key does not sign, is read as
    its text."""
    from test_lua_fixed import build
    exe = build()
    app = tmp_path / "app"
    app.mkdir()
    (app / "shared.lua").write_text("BASE = 40\n")
    (app / "svc.lua").write_text("moybyte.exit(BASE + 2)\n")
    (app / "plain.lua").write_text("BASE = 7\n")
    for name in ("shared", "svc"):
        chunk = tmp_path / (name + ".raw")
        subprocess.run([exe, "dump", str(app / (name + ".lua")), str(chunk)], check=True)
        (app / (name + ".luac")).write_bytes(_signed(chunk.read_bytes()))
    (app / "plain.luac").write_bytes(_signed(b"not this key", b"a key this console does not hold"))
    out = _run(tmp_path, '''
import moy_store, moy_code, moycore, vfs, os, sys
moy_store.kvol_load(None, 4000)
vfs.mount(moy_store.KVfs(), "/kv")
os.mkdir("/kv/app")
for name in %r:
    with open(%r + "/" + name, "rb") as f:
        data = f.read()
    with open("/kv/app/" + name, "wb") as f:
        f.write(data)
sys.path.insert(0, %r)
import zero_svc
m = {"id": "t.area", "main": "main.lua", "sources": ["shared.lua", "main.lua"]}
got = zero_svc.chunks("/kv/app", m, "svc.lua")
print("KINDS", [type(s).__name__ for s, _n in got], [n for _s, n in got])
print("AGAIN", zero_svc.chunks("/kv/app", m, "svc.lua") == got)
print("ENT", sorted(e[3] for e in moy_code.entries()))
print("IMAGE", [moy_code.image(s) for s, _n in got])
def run(src):
    h = moycore.svc_start(9, "t.area", src)
    for _ in range(4):
        moycore.svc_step()
    i = moycore.svc_info(h)
    moycore.svc_reap(h)
    return i[0], i[1], i[5]
print("RUN", run(got))
print("HELD", sorted(e[6] for e in moy_code.entries()))
plain = zero_svc.chunks("/kv/app", {"sources": ["plain.lua"]}, "svc.lua")
print("PLAIN", type(plain[0][0]).__name__, run(plain)[1])
for bad in (got[0][0] + 4096, 12345):
    try:
        moycore.svc_start(9, "t.bad", [(bad, None)])
        print("BAD", "started")
    except ValueError as e:
        print("BAD", e)
''' % (sorted(p.name for p in app.iterdir()), str(app), str(ROOT / "device")))
    got = [ln.split(" ", 1) for ln in out]
    assert ["KINDS", "['int', 'int'] ['@shared.lua', None]"] in got
    assert ["AGAIN", "True"] in got                 # found, not written again
    assert ["ENT", "['t.area/shared.lua', 't.area/svc.lua']"] in got
    assert ["IMAGE", "[1, 1]"] in got               # each with its image beside it
    assert ["RUN", "(4, 42, '')"] in got            # exited, its code 40 + 2
    assert ["HELD", "[False, False]"] in got        # its state closed at its exit
    assert ["PLAIN", "str 9"] in got                # plain.luac refused: its text ran
    assert [v for k, v in got if k == "BAD"] == ["moycore: no installed chunk there"] * 2


def test_what_a_process_runs_is_known_by_its_files(tmp_path):
    """The loaders add up the bytes they run (native/moy_net/moy_proof.h): a
    script's text as its folder has it, and a chunk of the code area as its
    file, signature and all, for a window's run and for a service's. Text a
    caller hands a window is no file's: nothing of that process is known."""
    import base64
    import hashlib

    from test_lua_fixed import build
    exe = build()
    app = tmp_path / "app"
    app.mkdir()
    (app / "part.lua").write_text("BASE = 40\n" + "-- long\n" * 900)          # more than one piece
    (app / "main.lua").write_text("G = BASE + 2 function _update() end function _draw() end\n")
    (app / "manifest.json").write_text(json.dumps({"id": "t.known", "title": "K", "runtime": "lua", "main": "main.lua",
                                                   "sources": ["part.lua", "main.lua"]}))
    raw = tmp_path / "main.raw"
    subprocess.run([exe, "dump", str(app / "main.lua"), str(raw)], check=True)
    (app / "main.luac").write_bytes(_signed(raw.read_bytes()))

    def known(*names):
        return "".join(base64.b64encode(hashlib.sha256((app / n).read_bytes()).digest()[:12]).decode() for n in names)
    out = _run(tmp_path, '''
import moy_store, moy_code, moycore, moy_http, vfs, os, sys
from array import array
moy_store.kvol_load(None, 4000)
vfs.mount(moy_store.KVfs(), "/kv")
os.mkdir("/kv/app")
for name in %r:
    with open(%r + "/" + name, "rb") as f:
        data = f.read()
    with open("/kv/app/" + name, "wb") as f:
        f.write(data)
def window(pid, chunks, folder):
    fb = bytearray(16 * 16 * 2)
    snap = array("i", bytearray(4 * moycore.SNAP_LEN))
    aq = array("i", bytearray(4 * (1 + moycore.AQ_SLOTS * moycore.AQ_MAX)))
    r = moycore.run_begin(fb, 16, 16, None, None, None, 0, 0, snap, aq, None, None, None, True, None, folder)
    moycore.own(pid)
    moycore.exec("local prelude = 1", "prelude")
    err = moycore.load(chunks)
    got = err or moycore.get_global("G")
    moycore.close()
    return got
print("UNSEEN", window(7, [], "/kv/app"), moy_http.proof_sums(7) == "")
moy_http.proof_watch(7)
print("RAN", window(7, [], "/kv/app"))
print("WINDOW", moy_http.proof_sums(7))
print("AREA", [e[3] for e in moy_code.entries()])
moy_http.proof_watch(7)
print("HANDED", window(7, [("G = 1", "@cart")], None), moy_http.proof_sums(7) == "")
sys.path.insert(0, %r)
import zero_svc
src = zero_svc.chunks("/kv/app", {"id": "t.known", "main": "main.lua", "sources": ["part.lua"]}, "main.lua")
moy_http.proof_watch(9)
h = moycore.svc_start(9, "t.known", src)
print("SERVICE", moy_http.proof_sums(9))
moycore.svc_stop(h)
''' % (sorted(p.name for p in app.iterdir()), str(app), str(ROOT / "device")))
    got = dict(ln.split(" ", 1) for ln in out if " " in ln)
    assert got["UNSEEN"] == "42 True" and got["RAN"] == "42" and got["HANDED"] == "1 True"
    assert got["AREA"] == "['t.known/main.lua']", "its chunk ran in place"
    assert got["WINDOW"] == known("part.lua", "main.luac")
    assert got["SERVICE"] == known("part.lua", "main.luac")


def test_a_services_images_share_strings_and_hold_only_beside_the_ones_before(tmp_path):
    """A service's scripts' images are built in its load order, each after
    the images before it (zero_svc's `after`), and refer to their copy of a
    string both have: both are held. Built after any other images than those
    of the scripts before it now, or after one that is gone or rewritten, an
    image is STALE (image() -1), and the next start writes it again."""
    from test_lua_fixed import build
    exe = build()
    app = tmp_path / "app"
    app.mkdir()
    (app / "shared.lua").write_text("BASE = 40 NAME = 'shared name' function f() return 'end' end\n")
    (app / "svc.lua").write_text("moybyte.exit(BASE + #NAME - 9 + #f() - 3)\n"
                                 "local _ = {'shared name', 'end', 'BASE'}\n")
    (app / "shared2.lua").write_text("BASE = 40 NAME = 'shared name' function f() return 'end' end X = 1\n")
    for name in ("shared", "svc", "shared2"):
        chunk = tmp_path / (name + ".raw")
        subprocess.run([exe, "dump", str(app / (name + ".lua")), str(chunk)], check=True)
        (app / (name + ".luac")).write_bytes(_signed(chunk.read_bytes()))
    out = _run(tmp_path, '''
import moy_store, moy_code, moycore, vfs, os, sys
moy_store.kvol_load(None, 4000)
vfs.mount(moy_store.KVfs(), "/kv")
os.mkdir("/kv/app")
for name in ("shared.lua", "shared.luac", "svc.lua", "svc.luac"):
    with open(%r + "/" + name, "rb") as f:
        data = f.read()
    with open("/kv/app/" + name, "wb") as f:
        f.write(data)
sys.path.insert(0, %r)
import zero_svc
m = {"id": "t.share", "main": "main.lua", "sources": ["shared.lua", "main.lua"]}
def run(src):
    h = moycore.svc_start(9, "t.share", src)
    for _ in range(4):
        moycore.svc_step()
    i = moycore.svc_info(h)
    moycore.svc_reap(h)
    return i[0], i[1], i[5]
def ats():
    return [s for s, _n in zero_svc.chunks("/kv/app", m, "svc.lua")]
def seqs():
    return {e[3]: e[5] for e in moy_code.entries()}
a, b = ats()
print("IMAGE", moy_code.image(a), moy_code.image(b), moy_code.image(a, []), moy_code.image(b, [a]))
print("OTHER", moy_code.image(b, []), moy_code.image(b, [b]))
print("RUN", run(zero_svc.chunks("/kv/app", m, "svc.lua")))
print("AGAIN", ats() == [a, b])
s0 = seqs()
moy_code.drop(a)
print("GONE", moy_code.image(b))
a2, b2 = ats()
s1 = seqs()
print("WRITTEN", s1["t.share/shared.lua"] != s0["t.share/shared.lua"],
      s1["t.share/svc.lua"] != s0["t.share/svc.lua"], moy_code.image(a2), moy_code.image(b2, [a2]))
with open(%r + "/shared2.luac", "rb") as f:
    data = f.read()
with open("/kv/app/shared.luac", "wb") as f:
    f.write(data)
a3, b3 = ats()
s2 = seqs()
print("REWRITTEN", s2["t.share/shared.lua"] != s1["t.share/shared.lua"],
      s2["t.share/svc.lua"] != s1["t.share/svc.lua"], moy_code.image(a3), moy_code.image(b3, [a3]))
print("ENT", sorted(e[3] for e in moy_code.entries()))
print("RUN2", run(zero_svc.chunks("/kv/app", m, "svc.lua")))
''' % (str(app), str(ROOT / "device"), str(app)))
    got = dict(ln.split(" ", 1) for ln in out)
    assert got["IMAGE"] == "1 1 1 1", out
    assert got["OTHER"] == "-1 -1"                  # built after shared.lua's image
    assert got["RUN"] == "(4, 42, '')"
    assert got["AGAIN"] == "True"                   # found, not written again
    assert got["GONE"] == "-1"                      # the one it was built after: dropped
    # shared.lua written again where it lay (nothing holds the dropped
    # extent's sectors: its run ended), the same image at the same address,
    # so the image built after it holds again and is found, not rewritten
    assert got["WRITTEN"] == "True False 1 1"
    assert got["REWRITTEN"] == "True True 1 1"      # shared.luac changed: both written again
    assert got["ENT"] == "['t.share/shared.lua', 't.share/svc.lua']"
    assert got["RUN2"] == "(4, 42, '')"


MESH = ROOT / "tests" / "fixtures" / "apps" / "moymesh.moy"


def test_moy_mesh_runs_from_its_images_inside_the_c3s_budget(tmp_path):
    """Moy Mesh's service, its two scripts installed with their signed
    chunks, run by the Zero's services host on the boards' object model
    (32-bit): the writer builds each chunk's image, service.lua's after
    mesh.lua's, so the two share their strings and the service's state holds
    both and runs them with their functions where they lie. Its state stays
    under the C3's whole budget (board.toml's [services] ram_kib), where the
    chunks loaded in place do not fit it, and under what it takes with each
    image built alone, when only the first is held. (Its heap between
    collections is mostly garbage, so the most it held is what compares;
    tests/test_lua_fixed.py's harness reads the live heap after a full
    collection.)"""
    import shutil
    from test_lua_fixed import build
    exe = build()
    app = tmp_path / "moymesh.moy"
    shutil.copytree(MESH, app)
    for name in ("mesh", "service"):
        chunk = tmp_path / (name + ".raw")
        subprocess.run([exe, "dump", str(app / (name + ".lua")), str(chunk)], check=True)
        (app / (name + ".luac")).write_bytes(_signed(chunk.read_bytes()))
    budget = board_config.load(ROOT / "firmware" / "esp32c3_zero")["services"]["ram_kib"] * 1024
    floor = board_config.code_floor_kib(ROOT / "firmware" / "esp32c3_zero") * 1024
    body = '''
import moy_store, moy_code, vfs, os, sys, json
moy_store.kvol_load(None, 4000)
vfs.mount(moy_store.KVfs(), "/kv")
os.mkdir("/kv/carts")
os.mkdir("/kv/carts/moymesh.moy")
for name in %r:
    with open(%r + "/" + name, "rb") as f:
        data = f.read()
    if name == "manifest.json":
        m = json.loads(data)
        m["moybyte"]["permissions"].append("autostart")
        data = json.dumps(m)
    with open("/kv/carts/moymesh.moy/" + name, "wb") as f:
        f.write(data)
sys.path.insert(0, %r)
import zero_svc
import moy_docs
moy_docs.save_system({"consent": {"moymesh": {"perms": ["autostart"], "off": []}}}, "/kv/carts")
zero_svc.MAX_AFTER = %d
s = zero_svc.Services("/kv/carts")
print("BOOT", s.boot())
most = 0
for k in range(2000):
    s.turn()
    most = max(most, s.info()[0][3])
print("INFO", s.info()[0][:3], most, s.info()[0][3])
print("IMAGE", sorted((e[3], moy_code.image(e[0])) for e in moy_code.entries()))
print("BYTES", sum(e[1] for e in moy_code.entries()))
print("EACH", [(e[3], e[1]) for e in moy_code.entries()])
'''
    runs = {}
    for after in (3, 0):
        out = _run(tmp_path, body % (sorted(p.name for p in app.iterdir()), str(app),
                                     str(ROOT / "device"), after))
        got = dict(ln.split(" ", 1) for ln in out if " " in ln)
        assert got["BOOT"] == "['moymesh']"
        info, most, now = got["INFO"].rsplit(" ", 2)
        assert info == "('moymesh', 2, 2)", out    # running, its two scripts loaded
        assert got["IMAGE"] == "[('moymesh/mesh.lua', 1), ('moymesh/service.lua', 1)]"
        runs[after] = int(most), int(now)
        # its scripts with their images, and an update of them beside them
        # until the reset, fit the C3's floor (board.toml's code_floor_kib)
        assert 2 * int(got["BYTES"]) <= floor, (got["BYTES"], floor, got["EACH"])
    print("MESH two images (most, now):", runs[3], "each alone:", runs[0], "bytes:", got["BYTES"])
    assert runs[3][0] < budget * 4 // 5, (runs, budget)     # room for it to grow
    assert runs[3][0] < runs[0][0], runs           # its most: nothing of mesh.lua undumped


def test_an_area_with_no_room_for_an_image_holds_the_chunk_alone(tmp_path):
    """An area that fits a chunk but not its image beside it (one LittleFS
    grew over) holds the chunk alone, which loads as a chunk: no image, and
    nothing a later start writes again."""
    from test_lua_fixed import build
    exe = build()
    chunk = tmp_path / "service.raw"
    subprocess.run([exe, "dump", str(MESH / "service.lua"), str(chunk)], check=True)
    signed = _signed(chunk.read_bytes())
    out = _run(tmp_path, '''
import moy_store, moy_code
for blocks in (4000, 4090):
    moy_store.kvol_load(None, blocks)
    lo, hi = moy_code.area()
    at = moy_code.put(moy_code.LUA, "s", 1, %r)
    e = [x for x in moy_code.entries() if x[0] == at][0]
    print("AREA%%d" %% blocks, hi - lo, e[1], moy_code.image(at), len(moy_code.chunk(at)))
''' % (signed,))
    got = dict(ln.split(" ", 1) for ln in out)
    room, size, image, n = (int(v) for v in got["AREA4000"].split())
    assert image == 1 and n == len(signed) - 64
    small, alone, image, n = (int(v) for v in got["AREA4090"].split())
    assert small < size                     # no room for the image ...
    assert image == 0 and alone < size and n == len(signed) - 64  # ... the chunk alone


def test_a_host_runs_a_copys_cart_from_its_source(tmp_path):
    """A console that runs no .mpy (the host, a browser) plays the cart from
    main's text, read when the run starts; an edit then runs as written."""
    import os
    import shutil
    from runtime import host_app
    from ws_helpers import make_drv, no_unlock_banner, open_cart, quiesce
    src = 'n = 41\ndef _draw():\n    cls(n % 16)\n'
    out = _copy_cart(tmp_path, src)
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    shutil.copytree(out, os.path.join(root, "copy.moy"))
    ws = no_unlock_banner(host_app.build_workstation(root))
    quiesce(ws)
    open_cart(ws, "Copy")
    drv = make_drv(ws)
    for _ in range(3):
        drv.frame(1 / 30)
    p = ws.run.player
    assert p.cart_error is None, p.cart_error
    assert ws.cart["src"] == src and p.code is None


class _Compiler:
    """moy_code as a board built with MOY_CODE_SAVE has it, its compile
    returning what it is handed as the module's bytes."""

    def __init__(self):
        self.seen = []
        self.tag = 0x5EED0001

    def build(self):
        return self.tag

    def area(self):
        return None

    def compile(self, text, f):
        self.seen.append(text)
        f.write(b"M\x06\x00\x1f" + text.encode())


def test_a_source_cart_saved_by_the_console_runs_its_copy_until_an_edit(tmp_path, monkeypatch):
    """The #320 spike's save (code_area.save_copy): the board's compile of the
    rewritten text goes beside main with the trailer the release writes, so
    the store's load takes it as the current copy; an edit drops it."""
    from runtime import code_area, moy_carts
    fake = _Compiler()
    monkeypatch.setattr(code_area, "_code", fake)
    cart = tmp_path / "src.moy"
    cart.mkdir()
    src = "def _layout(w, h, fs):\n    pass\n"
    (cart / "manifest.json").write_text(json.dumps({"title": "Copy", "id": "moybyte.copy",
                                                     "version": 1, "main": "main.py"}))
    (cart / "main.py").write_text(src)
    loaded = moy_carts.load(str(cart))
    assert code_area.saves() and loaded.get("mpy") is None
    assert code_area.save_copy(loaded, src, "@native\n" + src)
    assert fake.seen == ["@native\n" + src] and loaded["mpy"] == "main.mpy"
    again = moy_carts.load(str(cart))
    assert again["mpy"] == "main.mpy" and again["mpy_layout"] is True
    assert not code_area.copy_native(again)          # the stand-in's header names no arch
    assert moy_carts.save_code(again, src + "x = 1\n")[0] == moy_carts.SAVE_OK
    assert not (cart / "main.mpy").exists() and moy_carts.load(str(cart)).get("mpy") is None


def test_a_console_that_saves_nothing_leaves_the_source_alone(tmp_path):
    from runtime import code_area
    assert not code_area.saves()
    assert not code_area.save_copy({"path": str(tmp_path), "main": "main.py"}, "x = 1\n")


def _saved_cart(tmp_path, src="x = 1\n"):
    cart = tmp_path / "src.moy"
    cart.mkdir()
    (cart / "manifest.json").write_text(json.dumps({"title": "Copy", "id": "moybyte.copy",
                                                     "version": 1, "main": "main.py"}))
    (cart / "main.py").write_text(src)
    return cart


def test_a_copy_saved_by_another_firmware_is_dropped(tmp_path, monkeypatch):
    """A saved copy's machine code calls its firmware's mp_fun_table by index,
    so the trailer names the firmware (`moy_code.build`): an image whose table
    moved drops the copy (`current`), and the source runs and saves again."""
    from runtime import code_area, moy_carts
    fake = _Compiler()
    monkeypatch.setattr(code_area, "_code", fake)
    cart = _saved_cart(tmp_path)
    loaded = moy_carts.load(str(cart))
    assert code_area.save_copy(loaded, "x = 1\n")
    again = moy_carts.load(str(cart))
    assert again["mpy"] == "main.mpy" and again["mpy_flags"] & code_area.SAVED
    raw = (cart / "main.mpy").read_bytes()
    assert raw[-20:-16] == (0x5EED0001).to_bytes(4, "little")   # the whole 32-bit tag
    assert raw[-4:] == b"MOYS" and not again["mpy_flags"] >> 16  # the flags hold no tag
    assert code_area.current(again)
    fake.tag = 0x6EED0001                       # an image whose table moved: the tag's high half
    stale = moy_carts.load(str(cart))
    assert stale["src"] is None                  # the load read no source for the copy
    assert not code_area.current(stale)
    assert stale.get("mpy") is None and not (cart / "main.mpy").exists()
    assert moy_carts.source_text(stale) == "x = 1\n"      # the run takes main's source
    assert moy_carts.load(str(cart)).get("mpy") is None


def test_a_release_copy_is_current_on_every_firmware(tmp_path, monkeypatch):
    """mpy-cross's copies are bytecode, which calls no table: the trailer
    names no firmware and every image runs them."""
    from runtime import code_area, moy_carts
    from tools.mpy_cart import trailer
    monkeypatch.setattr(code_area, "_code", _Compiler())
    cart = _saved_cart(tmp_path)
    (cart / "main.mpy").write_bytes(b"M\x06\x00\x1f" + trailer(b"x = 1\n"))
    loaded = moy_carts.load(str(cart))
    assert loaded["mpy"] == "main.mpy" and not loaded["mpy_flags"] & code_area.SAVED
    assert code_area.current(loaded) and (cart / "main.mpy").exists()


def test_a_copy_this_vm_cannot_load_runs_the_source(tmp_path, monkeypatch):
    """Another chip's copy (or another .mpy version's) is refused by the
    loader before any of it runs; the source runs in its place and a copy a
    console saved is dropped, never an error panel."""
    from runtime import code_area, moy_carts
    fake = _Compiler()
    monkeypatch.setattr(code_area, "_code", fake)
    cart = _saved_cart(tmp_path)
    loaded = moy_carts.load(str(cart))
    assert code_area.save_copy(loaded, "x = 1\n")
    exc = ValueError("incompatible .mpy arch")
    assert code_area.foreign(exc) and not code_area.foreign(ValueError("x"))
    again = moy_carts.load(str(cart))
    code_area.drop_copy(again)
    assert again.get("mpy") is None and not (cart / "main.mpy").exists()


def test_a_source_saves_its_copy_on_its_second_launch_as_it_stands(tmp_path, monkeypatch):
    """The dev loop burns no extent: a playtest never saves, and a source
    saves on its second launch as it stands, so an edit between runs starts
    the count again (`Player._saves_now`)."""
    from runtime import code_area
    from ws_helpers import build_ws
    ws = build_ws(tmp_path)
    monkeypatch.setattr(code_area, "_code", _Compiler())
    pl = ws.run.player
    cart = {"path": str(tmp_path / "x.moy")}
    assert not pl._saves_now(cart, "a = 1\n")
    assert pl._saves_now(cart, "a = 1\n")
    assert not pl._saves_now(cart, "a = 2\n")
    assert pl._saves_now(cart, "a = 2\n")
    pl._playtest = True
    assert not pl._saves_now(cart, "a = 2\n")
    assert ws.system.dirty()                    # the count rides the launch's rows


# -- machine code in place (tools/patch_native_in_place.py) -----------------------

NATIVE = '''
@micropython.native
def f(a, b):
    return a * b + 1

@micropython.native
def g(n):
    t = 0
    for i in range(n):
        t += f(i, 3)
    return t

class C:
    @micropython.native
    def m(self, k):
        return g(k) + len("in place")

ans = C().m(7) + add
'''


def _native_mpy(tmp_path, arch):
    if not MPY_CROSS.exists():
        pytest.fail("no mpy-cross: make unix-micropython")
    p = tmp_path / "n.py"
    p.write_text(NATIVE)
    out = tmp_path / ("n_%s.mpy" % arch)
    subprocess.run([str(MPY_CROSS), "-march=" + arch, "-s", "<cart>", "-o", str(out), str(p)],
                   check=True)
    return out.read_bytes()


def _code_starts(mpy):
    """(kind, offset) of each function's code in an `.mpy`, outermost first:
    kind 0 bytecode, 1 native Python, 2 viper, 3 inline assembler."""
    at = [4]

    def uint():
        v = 0
        while True:
            c = mpy[at[0]]
            at[0] += 1
            v = v << 7 | c & 0x7F
            if not c & 0x80:
                return v

    def obj():
        t = mpy[at[0]]
        at[0] += 1
        if t <= 4:                      # the function table, None, False, True, ...
            return
        n = uint()
        if t == 10:                     # a tuple
            for _ in range(n):
                obj()
        else:                           # str and bytes carry their NUL
            at[0] += n + (1 if t in (5, 6) else 0)

    out = []

    def raw():
        kl = uint()
        kind = kl & 3
        out.append((kind, at[0]))
        at[0] += kl >> 3
        if kind == 1:
            uint()                      # the prelude's offset
        elif kind:
            uint()
            if kind == 3:
                uint()
                uint()
        if kl & 4:
            for _ in range(uint()):
                raw()

    assert mpy[0] == ord("M")
    if mpy[2] & 0x40:
        uint()                          # the arch flags
    n_qstr, n_obj = uint(), uint()
    for _ in range(n_qstr):
        q = uint()
        if not q & 1:
            at[0] += (q >> 1) + 1
    for _ in range(n_obj):
        obj()
    raw()
    return out


@pytest.mark.parametrize("arch", ["xtensawin", "rv32imc", "x86"])
def test_the_saver_starts_every_native_functions_code_four_byte_aligned(tmp_path, arch):
    """Machine code wants its first byte aligned (Xtensa's L32R finds its
    literals from an aligned PC, and the first word is read as data); the
    saver pads each native function's length with 0x80 bytes until it is,
    and the `.mpy` stays one every loader reads."""
    starts = _code_starts(_native_mpy(tmp_path, arch))
    native = [o for k, o in starts if k == 1]
    assert len(native) >= 3
    assert [o % 4 for o in native] == [0] * len(native)


def test_romfs_starts_every_files_bytes_four_byte_aligned():
    """A file's bytes start aligned in the image, so code aligned within its
    `.mpy` lies aligned in the extent (its payload starts aligned)."""
    from runtime import code_area
    files = [("main.mpy", b"\x01main" * 7), ("a", b"\x02a"),
             ("lib/x.mpy", b"\x03x" * 300), ("lib/yy.mpy", b"\x04yy" * 51),
             ("b" * 40, b"\x05b" * 3)]
    img = code_area.romfs(files)
    assert len(img) % 2 == 0
    for _name, data in files:
        assert img.index(data) % 4 == 0


def test_a_native_module_in_the_area_runs_and_the_host_copies_its_code(tmp_path):
    """The loader offers each native function's mapped bytes to the board
    (moy_code_exec); a host executes nothing in place, so every one is
    copied and the module runs as from RAM, nested lib modules alike."""
    mpy = tmp_path / "n.mpy"
    mpy.write_bytes(_native_mpy(tmp_path, "x86"))
    out = _run(tmp_path, '''
import moy_store, moy_code, vfs
import code_area
data = open(%r, "rb").read()
moy_store.kvol_load(None, 4000)
at = moy_code.put(moy_code.PYTHON, "n", 1, code_area.romfs([("main.mpy", data)]))
moy_code.pin(at, True)
x0 = moy_code.xip()
g = {"add": 100}
print("AREA", moy_code.run(vfs.VfsRom(moy_code.view(at)).open("main.mpy", "rb"), g), g["ans"])
x1 = moy_code.xip()
print("XIP", x1[0] - x0[0], x1[2] - x0[2])
g = {"add": 1}
print("RAM", moy_code.run(data, g), g["ans"])
print("XIP2", moy_code.xip()[2] - x1[2])
''' % str(mpy))
    got = dict(ln.split(" ", 1) for ln in out)
    want = sum(i * 3 + 1 for i in range(7)) + len("in place")
    assert got["AREA"] == "True %d" % (want + 100)
    assert got["RAM"] == "False %d" % (want + 1)
    assert got["XIP"] == "0 3"                  # offered, and copied: a host runs none in place
    assert got["XIP2"] == "0"                   # bytes read into RAM are never offered


def test_an_aot_module_is_committed_only_under_the_compiled_tiers_admission(tmp_path):
    """A compiled cart's module is native code trusted by its signature
    alone, so the one writer commits an AOT extent only when the compiled
    tier's admission (moy_code_admit_aot, modmoy_wasm.c) passes it where it
    was written: the unix port carries no tier, so none is ever committed,
    and what the write left is free space. The oldest extent no run holds
    is what a full area gives up first (moy_code_evict)."""
    out = _run(tmp_path, '''
import moy_store, moy_code
moy_store.kvol_load(None, 4000)
try:
    moy_code.put(moy_code.AOT, "doom.moy/main.esp32s3.f2.aot", 1, b"\\0aot" + bytes(5000))
except OSError as e:
    print("AOT", e.args[0], len(moy_code.entries()))
old = moy_code.put(moy_code.PYTHON, "old", 1, b"o")
ran = moy_code.put(moy_code.PYTHON, "ran", 2, b"r")
new = moy_code.put(moy_code.PYTHON, "new", 3, b"n")
moy_code.pin(old, True)
moy_code.pin(old, False)                   # it ran: held until the reset
print("EVICT", moy_code.evict(), [e[3] for e in moy_code.entries()])
print("EVICT", moy_code.evict(), [e[3] for e in moy_code.entries()])
print("EVICT", moy_code.evict(), [e[3] for e in moy_code.entries()])
''')
    got = [ln.split(" ", 1) for ln in out]
    assert got[0] == ["AOT", "13 0"]
    assert got[1] == ["EVICT", "True ['new', 'old']"]
    assert got[2] == ["EVICT", "True ['old']"]
    assert got[3] == ["EVICT", "False ['old']"]


def test_an_ended_runs_extent_is_evicted_where_a_reset_held_one_is_not(tmp_path):
    """A compiled session holds its extent only while it runs
    (moy_code_aot's use, moy_code_done; code_area.md section 5): once
    it ends, the extent is the cache an install's eviction takes, where a
    Python extent that ran is held until the reset. Two uses of one extent
    hold it until both are given back. Jet's install met ENOSPC with the
    extents of ended runs still held (2026-12-11, #320)."""
    out = _run(tmp_path, '''
import moy_store, moy_code
moy_store.kvol_load(None, 4000)
py = moy_code.put(moy_code.PYTHON, "py", 1, b"p")
aot = moy_code.put(moy_code.PYTHON, "aot", 2, b"a")
moy_code.pin(py, True)
moy_code.pin(py, False)                    # a Python run: held until the reset
print("USE", moy_code.use(aot, True), moy_code.use(aot, True))
print("RUNNING", moy_code.evict(), sorted(e[3] for e in moy_code.entries()))
moy_code.use(aot, False)
print("ONE", moy_code.evict(), sorted(e[3] for e in moy_code.entries()))
moy_code.use(aot, False)
print("ENDED", moy_code.evict(), sorted(e[3] for e in moy_code.entries()))
''')
    got = [ln.split(" ", 1) for ln in out]
    assert got[0] == ["USE", "True True"]
    assert got[1] == ["RUNNING", "False ['aot', 'py']"]
    assert got[2] == ["ONE", "False ['aot', 'py']"]
    assert got[3] == ["ENDED", "True ['py']"]


def test_a_store_past_16_mb_maps_only_where_the_bootloader_reads_32_bit():
    """THE WINDOW (moy_kvfs.c): a store or an area past the flash's first
    16 MB is mapped only where the image asks the bootloader for 32-bit
    cache reads AND the cache's register says it got them; the 32 MB
    Waveshare P4 asks, and its store's tail is its area past the line."""
    src = (ROOT / "native/moy_store/moy_kvfs.c").read_text()
    body = src[src.index("static uint32_t kv_window"):]
    body = body[:body.index("\n}\n")]
    assert "#if CONFIG_BOOTLOADER_CACHE_32BIT_ADDR_QUAD_FLASH" in body
    assert "SPI_MEM_C_USR_ADDR_BITLEN) == 31u" in body and "return 0x1000000u;" in body
    p4 = ROOT / "firmware" / "esp32_p4_wifi6_touch_lcd_7b"
    assert board_config.sdkconfig_get(p4, "CONFIG_BOOTLOADER_CACHE_32BIT_ADDR_QUAD_FLASH") == "y"
    assert board_config.code_floor_kib(p4) == 512


def test_stats_count_the_area_live_held_and_free_by_kind(tmp_path):
    """moy_code.stats(), the board pass's memory probe (the dev channel's
    CODE line): live extents by kind, the held ones (a dropped one stays
    held until the reset, its sectors no free space), the sectors
    neither holds and the longest run of them, the most one put places."""
    out = _run(tmp_path, '''
import moy_store, moy_code
moy_store.kvol_load(None, 4000)            # 96 sectors of area
print("S0", sorted(moy_code.stats().items()))
a = moy_code.put(moy_code.PYTHON, "one", 1, b"a" * 100)
b = moy_code.put(moy_code.PYTHON, "two", 2, b"b" * 5000)
moy_code.pin(a, True)
moy_code.pin(a, False)
moy_code.drop(a)
print("S1", sorted(moy_code.stats().items()))
c = moy_code.put(moy_code.PYTHON, "three", 3, b"c" * 100)
moy_code.drop(b)
print("S2", sorted(moy_code.stats().items()))
''')
    got = {ln.split(" ", 1)[0]: dict(eval(ln.split(" ", 1)[1])) for ln in out}
    area = 96 * 4096
    assert 0 < got["S0"].pop("store") <= 8 * 4096      # an empty store's own blocks
    assert got["S0"] == {"area": area, "used": 0, "free": area, "largest": area, "held": 0,
                         "held_n": 0, "n": 0, "python": 0, "lua": 0, "aot": 0, "elf": 0}
    # `two` is live (two sectors), `one` dropped but held since its pin
    assert got["S1"]["used"] == got["S1"]["python"] == 2 * 4096
    assert (got["S1"]["n"], got["S1"]["held"], got["S1"]["held_n"]) == (1, 4096, 1)
    assert got["S1"]["free"] == got["S1"]["largest"] == area - 3 * 4096
    # `two` dropped unpinned frees its two sectors between `three`, below
    # it, and the held `one`: free counts them, the longest run does not
    assert got["S2"]["free"] == area - 2 * 4096
    assert got["S2"]["largest"] == area - 4 * 4096


HANGS = """import helper
while True:
    try:
        while True:
            pass
    except:
        pass
"""


def test_a_start_the_watch_stops_hard_leaves_nothing_of_its_code_held(tmp_path):
    """The VM abort runs no handler (native/moy_play/moy_play.h): what a
    cart's start put on the path, imported, mounted or pinned goes with
    `abandon`, from its source and from the area."""
    cart = tmp_path / "c.moy"
    (cart / "lib").mkdir(parents=True)
    (cart / "lib" / "helper.mpy").write_bytes(_mpy(tmp_path, "x = 1\n").read_bytes())
    (cart / "main.mpy").write_bytes(_mpy(tmp_path, HANGS).read_bytes())
    out = _run(tmp_path, '''
import moy_store, moy_play
import code_area
moy_store.kvol_load(None, 4000)
moy_play.watch(300)
path = %r
src = {"id": "local.s", "path": path, "version": 1, "main": "main.py"}
area = {"id": "moybyte.c", "path": path, "version": 1, "main": "main.mpy"}
was = list(sys.path)
for name, fn, args in (
        ("source", code_area.run_source,
         (src, lambda: exec(compile(%r, "<cart>", "exec"), {}), lambda f: f())),
        ("area", code_area.run, (area, {}))):
    try:
        moy_play.guest(5, -1, fn, *args)
    except moy_play.Stuck:
        held = "helper" in sys.modules or list(sys.path) != was
        code_area.abandon()
        print(name, held, "helper" in sys.modules, list(sys.path) == was)
''' % (str(cart), HANGS))
    assert out[-2:] == ["source True False True", "area True False True"], out
