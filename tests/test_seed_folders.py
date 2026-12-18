"""`moy_seed.seed_folders`: what a store of RECORD (the browser's on a static
host) takes from the served cart folders, decided in the VM -- the browser's
worker writes what it reports into OPFS and decides nothing itself
(docs/moycore_direction.md section 3).

Run by CPython and by the desktop MicroPython, which is what the wasm links,
each over its face of the one native store: the same report and the same tree.
"""

import json
import os
import subprocess
import sys

from unix_mp import require_unix_mp, runtime_tree

DRIVER = r'''
import sys, json
sys.path.insert(0, @RUNTIME@)
import moy_carts
print("impl", sys.implementation.name)
print(json.dumps(moy_carts.seed_folders(@SRC@, @ROOT@)))
'''

SYS = {"system": True}


def _man(title, version=None, ven=None, **top):
    m = {"title": title}
    if version is not None:
        m["version"] = version
    if ven is not None:
        m["moybyte"] = ven
    m.update(top)
    return json.dumps(m)


LOCAL = {
    "star.moy/manifest.json": _man("Star", ven=SYS),
    "star.moy/main.py": "old code",
    "star.moy/old.lua": "gone",
    "star.moy/pmem.bin": "[7]",
    "star.moy/journal/journal.jsonl": "{}",
    "same.moy/manifest.json": _man("Same", 3, SYS),
    "same.moy/main.py": "kid's edit",
    "mine.moy/manifest.json": _man("Mine"),
    "torn.moy/main.py": "half a seed",
}

BUNDLE = {
    "star.moy/manifest.json": _man("Star", 9, SYS),
    "star.moy/main.py": "new code",
    "star.moy/pmem.bin": "[]",
    "star.moy/config.json": "{}",
    "same.moy/manifest.json": _man("Same", 3, SYS),
    "same.moy/main.py": "seed",
    "moybyte.get_carts.moy/manifest.json": _man("Get Carts", ven=SYS),
    "moybyte.get_carts.moy/main.py": "pass",
    "moybyte.get_carts.moy/cover.png": b"\x89PNG\x00\xff",
    "moybyte.get_carts.moy/images/a.moyimg": "img",
    "demo.moy/manifest.json": _man("Demo"),
    "demo.moy/main.py": "x",
    "loose.moy/manifest.json": _man("Loose", system=True),
    "loose.moy/main.py": "x",
    "torn.moy/manifest.json": _man("Torn"),
    "torn.moy/main.py": "whole",
    "bad.moy/manifest.json": "not json",
}


def _write(root, files):
    for rel, data in files.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode())


def _tree(root):
    out = {}
    for d, _dirs, files in os.walk(root):
        for f in files:
            p = os.path.join(d, f)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, root).replace(os.sep, "/")] = fh.read()
    return out


def _seed(cmd, tmp, local):
    src, root = str(tmp / "bundle"), str(tmp / "carts")
    _write(src, BUNDLE)
    os.makedirs(root, exist_ok=True)
    _write(root, local)
    script = (DRIVER.replace("@RUNTIME@", repr(runtime_tree()))
              .replace("@SRC@", repr(src)).replace("@ROOT@", repr(root)))
    out = subprocess.run(cmd + ["-c", script], capture_output=True, text=True,
                         timeout=300)
    assert out.returncode == 0, (out.stdout + out.stderr)[-3000:]
    lines = [ln for ln in out.stdout.splitlines()
             if not ln.startswith("Moybyte cart ")]
    return lines[0], json.loads(lines[1]), _tree(root)


# Every cart folder the bundle holds, taken or not: the carts a page's console
# got from its site (web_boot's `_site_carts_made`). A folder with no manifest
# anything reads is no cart.
SERVED = ["demo.moy", "loose.moy", "moybyte.get_carts.moy", "same.moy",
          "star.moy", "torn.moy"]


def _check_returning(got, tree):
    wrote, removed = got["wrote"], got["removed"]
    assert got["first"] is False and got["served"] == SERVED
    assert {"moybyte.get_carts.moy/cover.png", "moybyte.get_carts.moy/main.py",
            "moybyte.get_carts.moy/images/a.moyimg",
            "moybyte.get_carts.moy/manifest.json"} <= set(wrote), wrote
    assert tree["moybyte.get_carts.moy/cover.png"] == BUNDLE[
        "moybyte.get_carts.moy/cover.png"]
    # A newer system cart is replaced, its manifest last; its saves stay,
    # tuning it never had comes with it, its other files go.
    star = [w for w in wrote if w.startswith("star.moy/")]
    assert star[-1] == "star.moy/manifest.json"
    assert tree["star.moy/main.py"] == b"new code"
    assert "star.moy/pmem.bin" not in wrote and tree["star.moy/pmem.bin"] == b"[7]"
    assert "star.moy/config.json" in wrote
    assert sorted(r for r in removed if r.startswith("star.moy/")) == [
        "star.moy/journal/journal.jsonl", "star.moy/old.lua"]
    for r in removed:
        assert r not in tree
    # Same version: untouched. A non-system cart: never added. A top-level
    # "system" is not Moybyte's field. A seed a reload cut: written whole.
    assert not [w for w in wrote if w.startswith(("same.moy/", "demo.moy/",
                                                   "loose.moy/", "bad.moy/"))]
    assert tree["same.moy/main.py"] == b"kid's edit"
    assert "mine.moy/manifest.json" in tree
    assert tree["torn.moy/main.py"] == b"whole" and "torn.moy/manifest.json" in tree
    for w in wrote:
        assert w in tree


def test_a_returning_store_takes_only_its_system_carts(tmp_path):
    native, got, tree = _seed([sys.executable], tmp_path, LOCAL)
    assert native == "impl cpython"
    _check_returning(got, tree)


def test_a_first_visit_takes_every_cart(tmp_path):
    _native, got, tree = _seed([sys.executable], tmp_path, {})
    assert got["first"] is True and got["removed"] == [] and got["served"] == SERVED
    for rel in BUNDLE:
        if not rel.startswith("bad.moy/"):
            assert rel in got["wrote"] and tree[rel] == (
                BUNDLE[rel] if isinstance(BUNDLE[rel], bytes) else BUNDLE[rel].encode())
    assert "bad.moy/manifest.json" not in tree


def test_the_native_store_seeds_the_same(tmp_path):
    exe = require_unix_mp(
        "moy_store", why="seed_folders over the native store the wasm links.")
    for local, tag in ((LOCAL, "back"), ({}, "first")):
        vm = _seed([exe, "-X", "heapsize=16M"], tmp_path / ("vm-" + tag), local)
        cp = _seed([sys.executable], tmp_path / ("cp-" + tag), local)
        assert vm[0] == "impl micropython"
        assert vm[1] == cp[1] and vm[2] == cp[2], tag


def test_every_other_root_adopts_the_bundle_on_a_first_visit_alone(tmp_path):
    """moy_sync.seed_store for the roots that are not carts: the served bundle
    whole when the store holds none of its files (a root of named files only
    those), else nothing -- the store of record wins."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from runtime import moy_sync
    carts = str(tmp_path / "moy" / "carts")
    os.makedirs(carts)
    src = str(tmp_path / "seed")
    _write(src, {"system/settings": "theme=moy\n", "shared.moygfx": b"\x00\x01",
                 "wifi.json": "[]"})
    got = moy_sync.seed_store("system", src, carts)
    assert got == {"first": True, "removed": [],
                   "wrote": ["system/settings", "shared.moygfx"]}
    assert not os.path.exists(str(tmp_path / "moy" / "wifi.json"))
    _write(src, {"system/settings": "theme=other\n"})
    again = moy_sync.seed_store("system", src, carts)
    assert again["first"] is False and again["wrote"] == []
    with open(str(tmp_path / "moy" / "system" / "settings")) as f:
        assert f.read() == "theme=moy\n"

    fsrc = str(tmp_path / "fseed")
    _write(fsrc, {"Pictures/a.moyimg": "img", "top.txt": "loose"})
    got = moy_sync.seed_store("files", fsrc, carts)
    assert got["first"] is True and got["wrote"] == ["Pictures/a.moyimg"]
    os.remove(str(tmp_path / "moy" / "files" / "Pictures" / "a.moyimg"))
    _write(fsrc, {"Music/b.mp3": "x"})
    assert moy_sync.seed_store("files", fsrc, carts)["first"] is False


RULE = r'''
import sys, json
sys.path.insert(0, @RUNTIME@)
import moy_carts
import moy_store
print("impl", sys.implementation.name)
root = @ROOT@
names = sorted(n for n in __import__("os").listdir(root))
print(json.dumps([[n, moy_store.seed_version(root + "/" + n)] for n in names]))
print(json.dumps([[n, moy_store.seed_room(root + "/" + n, 5)] for n in names]))
'''

# One cart folder per reading of its manifest's version, and what a seed at 5
# makes of each.
VERSIONS = {
    "none": ('{"title": "x"}', 0, True),
    "four": ('{"version": 4}', 4, True),
    "five": ('{"version": 5}', 5, False),
    "text": ('{"version": "7"}', 7, False),
    "float": ('{"version": 6.9}', 6, False),
    "word": ('{"version": "new"}', 0, True),
    "list": ('{"version": [9]}', 0, True),
    "huge": ('{"version": 99999999999999999999}', 2 ** 63 - 1, False),
    "huge_text": ('{"version": "99999999999999999999"}', 2 ** 63 - 1, False),
    "tiny": ('{"version": -99999999999999999999}', -2 ** 63, True),
    "torn": ('{"version": 9', None, True),
}


def test_the_version_rule_is_the_stores_on_both_faces(tmp_path):
    """`seed_version` and `seed_room` (moy_seed.h), the one rule every seed
    goes through: a version int() reads is it, one it does not is 0, one past
    int64 its bound on its side; a folder at the seed's version or newer is
    left, an older one pruned to the kid's saves and tuning, a torn one
    removed."""
    exe = require_unix_mp("moy_store", why="the version rule over the VM's store.")
    outs = []
    for cmd, tag in (([exe, "-X", "heapsize=16M"], "vm"), ([sys.executable], "cp")):
        root = tmp_path / tag
        files = {}
        for n, (man, _v, _room) in VERSIONS.items():
            files[n + "/manifest.json"] = man
            files[n + "/main.py"] = "code"
            files[n + "/pmem.bin"] = "[1]"
            files[n + "/config.json"] = "{}"
        _write(str(root), files)
        script = (RULE.replace("@RUNTIME@", repr(runtime_tree()))
                  .replace("@ROOT@", repr(str(root))))
        out = subprocess.run(cmd + ["-c", script], capture_output=True, text=True,
                             timeout=300)
        assert out.returncode == 0, (out.stdout + out.stderr)[-3000:]
        lines = [ln for ln in out.stdout.splitlines() if not ln.startswith("Moybyte cart ")]
        outs.append(lines[1:])
        assert dict(json.loads(lines[1])) == {n: v for n, (_m, v, _r) in VERSIONS.items()}
        assert dict(json.loads(lines[2])) == {n: r for n, (_m, _v, r) in VERSIONS.items()}
        tree = _tree(str(root))
        for n, (_m, v, room) in VERSIONS.items():
            if v is None:
                assert not any(k.startswith(n + "/") for k in tree), n
                continue
            kept = sorted(k for k in tree if k.startswith(n + "/"))
            want = ["config.json", "main.py", "manifest.json", "pmem.bin"]
            if room:
                want.remove("main.py")
            assert kept == [n + "/" + f for f in want], n
    assert outs[0] == outs[1]


SEED_FULL = r'''
import sys
sys.path.insert(0, @RUNTIME@)
import moy_store, os, vfs
import moy_seed
moy_store.kvol_load(None, 4090)
vfs.mount(moy_store.KVfs(), "/kv")
os.mkdir("/kv/carts")
blob = bytes(4096 * 16)
i = 0
try:
    while True:
        with open("/kv/f%d" % i, "wb") as f:
            f.write(blob)
        i += 1
except OSError as e:
    print("FILLED", e.args[0])
os.remove("/kv/f0")
big = {"title": "Big", "version": 1, "type": "game", "src": "x" * 300000, "cfg": {}}
try:
    moy_store.seed("/kv/carts", [moy_seed._pack(big)], {}, None, "moybyte")
    print("SEEDED")
except OSError as e:
    print("NOSPC", e.args[0])
print("LEFT", sorted(os.listdir("/kv/carts")))
small = {"title": "Small", "version": 1, "type": "game", "src": "x" * 100, "cfg": {}}
print("WROTE", moy_store.seed("/kv/carts", [moy_seed._pack(small)], {}, None, "moybyte"))
'''


def test_a_seed_the_store_has_no_room_for_leaves_no_folder(tmp_path):
    """moy_seed_write on a store out of room (a LittleFS the store's own
    volume fills): the cart it could not finish raises ENOSPC and its folder
    is taken away again, so the room it had taken is the store's and a cart
    that fits is written after it (boot_carts' `_short_of_room` keeps such a
    store)."""
    exe = require_unix_mp("moy_store", board_model=True, why="the seed's C over a full volume")
    script = tmp_path / "drive.py"
    script.write_text(SEED_FULL.replace("@RUNTIME@", repr(runtime_tree())))
    out = subprocess.run([exe, "-X", "heapsize=64m", str(script)],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    got = dict(ln.split(" ", 1) for ln in out.stdout.splitlines())
    assert got["FILLED"] == "28" and got["NOSPC"] == "28", got
    assert got["LEFT"] == "[]", "the unfinished cart's folder is gone"
    assert got["WROTE"] == "['moybyte.small.moy']", got
