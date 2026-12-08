"""The code area (#81, docs/code_area_2026-12.md): installed code written once
into the store's partition past its LittleFS and run in place
(native/moy_store/moy_code.h, runtime/carts/code_area.py).

The area's C runs in the desktop MicroPython in the boards' model over the
unix port's RAM medium, formatted short of its end as a board's new store
is: the one writer's extents, their walk and drop, the pin, LittleFS growing
over the area's free bottom (and over an extent nobody pins, never a pinned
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

from tools import board_config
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
    out = subprocess.run([exe, "-X", "heapsize=32m", str(script)],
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
    assert got["SIZE"] == "4096"                    # the volume reports every block
    assert got["GREW"] == "True"
    assert got["SAME"] == "True"
    assert "'pin'" in got["KEPT"] and "'top'" in got["KEPT"]


def test_growth_takes_an_unpinned_extent_and_stops_at_a_pinned_one(tmp_path):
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
r = code_area.run(other, {"add": 0})
r.release()
ns = {"add": 100}
r = code_area.run(cart, ns)
print("RUN", r.where, ns["ans"], [e[3] for e in moy_code.entries()])
print("AGAIN", code_area.install(cart) == r.at, code_area.installed(cart) == r.at)
cart["version"] = 2                         # a new version: a new extent, the old dropped
print("NEW", code_area.install(other), [e[3] for e in moy_code.entries()])
r.release()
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
    assert got["NEW"] == "None ['moybyte.c']"       # a pinned extent is never evicted
    assert got["SWAP"] == "[('moybyte.c', True)]"
    assert got["FORGOT"] == "[]"
    assert got["NOAREA"] == "None ram 43"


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
    out = compile_cart(ROOT / "system_carts/moybyte.notes.moy", tmp_path / "n.moy")
    man = json.loads((out / "manifest.json").read_text())
    assert man["main"] == "main.mpy"
    assert (out / "main.mpy").read_bytes()[:1] == b"M"
    assert not (out / "main.py").exists() and not (out / "src").exists()
    from runtime import moy_carts
    assert moy_carts.is_compiled(man) and not moy_carts.is_python(man)
    kept = compile_cart(ROOT / "system_carts/moybyte.notes.moy", tmp_path / "k.moy",
                        keep_src=True)
    assert (kept / "src/main.py").exists()


def _boards():
    return sorted(p.parent for p in (ROOT / "firmware").glob("*/board.toml"))


def test_every_board_with_an_area_reads_its_code_in_place():
    """A board's area is worth its flash only if the code in it runs where it
    lies: MicroPython reads an .mpy in place only with MICROPY_VFS_ROM, and
    without it every compiled cart is copied into RAM with no word said. And
    the area's first room leaves LittleFS most of its partition."""
    with_area = [b for b in _boards() if board_config.code_kib(b)]
    assert with_area, "no board declares a code area"
    for b in with_area:
        hdrs = list(b.glob("boards/*/mpconfigboard.h"))
        assert hdrs, b
        for h in hdrs:
            assert re.search(r"#define\s+MICROPY_VFS_ROM\s+\(1\)", h.read_text()), h
        csv = list(b.glob("boards/*/partitions*.csv"))
        for c in csv:
            for line in c.read_text().splitlines():
                cells = [x.strip() for x in line.split(",")]
                if cells[0] == "vfs":
                    assert board_config.code_kib(b) * 1024 * 2 < int(cells[4], 16), c


def test_the_website_install_and_the_kernel_format_draw_one_boundary():
    """A store the website writes (tools/store_image.py) and one the kernel
    formats (moy_kvfs.c's kv_first) leave the code area the same room: the
    rule is two copies, one per side of the flash, held together here."""
    from tools import store_image
    src = (ROOT / "native/moy_store/moy_kvfs.c").read_text()
    body = src[src.index("static uint32_t kv_first"):]
    body = body[:body.index("\n}\n")]
    assert "MOY_CODE_KIB / 4u" in body and "code * 2u < blocks" in body
    assert store_image.lfs_blocks(928, 1024) == 672
    assert store_image.lfs_blocks(928, 0) == 928
    assert store_image.lfs_blocks(400, 1024) == 400      # the area never takes half
