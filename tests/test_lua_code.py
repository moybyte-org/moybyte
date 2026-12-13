"""A Lua cart's code from flash (#81, runtime/carts/lua_code.py): the
release's signed chunks (tools/lua_sign.py), the load that leaves their
scripts' text unread, the install that writes them into the code area and a
run that loads them there in place."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tools import lua_sign
from unix_mp import require_unix_mp, runtime_tree

ROOT = Path(__file__).resolve().parent.parent
MESH = ROOT / "tests" / "fixtures" / "apps" / "moymesh.moy"
# The unix port's Lua key (MOY_CODE_LUA_TEST_KEY, moy_code.c): its secret half.
LUA_TEST_SEED = b"moybyte code area host test key!"


def _key(seed=LUA_TEST_SEED):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    return Ed25519PrivateKey.from_private_bytes(seed).sign


def _pem():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    return Ed25519PrivateKey.from_private_bytes(LUA_TEST_SEED).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption())


def test_a_cart_is_signed_script_by_script_and_the_same_source_signs_the_same(tmp_path):
    """Each script `x.lua` gets `x.luac`: its chunk dumped by this tree's VM
    (stripped and aligned, Lua's binary signature first) and its Ed25519
    signature under the key, which verifies under the key's public half."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    cart = tmp_path / "moymesh.moy"
    shutil.copytree(MESH, cart)
    pem = _pem()
    assert lua_sign.sign_cart(str(cart), pem) == ["main.luac", "mesh.luac", "service.luac"]
    pub = Ed25519PublicKey.from_public_bytes(bytes.fromhex(lua_sign.public_hex(pem)))
    for n in ("main", "mesh", "service"):
        data = (cart / (n + ".luac")).read_bytes()
        assert data.startswith(b"\x1bLua")
        pub.verify(data[-64:], data[:-64])
    again = lua_sign.signed_chunks(str(cart), _key())
    assert again["main.luac"] == (cart / "main.luac").read_bytes()


def test_the_release_key_is_an_ed25519_public_half():
    assert len(bytes.fromhex(lua_sign.PUBLIC_KEY)) == 32


def test_a_seed_cart_carries_its_signed_chunks_with_a_key_and_none_without(monkeypatch):
    """seed_files signs only with a key it is given, or the one a tool's main
    set (web_pack.sign_lua): a library call signs nothing it did not ask for."""
    from tools import web_pack
    with_key = web_pack.seed_files(str(MESH), lua_key=_pem())
    assert {"main.luac", "mesh.luac", "service.luac"} <= set(with_key)
    assert not [n for n in web_pack.seed_files(str(MESH)) if n.endswith(".luac")]
    monkeypatch.setattr(web_pack, "LUA_KEY", _pem())
    assert web_pack.seed_files(str(MESH))["main.luac"] == with_key["main.luac"]


def _run(tmp_path, body):
    exe = require_unix_mp(board_model=True, why="the code area's C")
    script = tmp_path / "drive.py"
    script.write_text("import sys\nsys.path.insert(0, %r)\n" % runtime_tree() + body)
    out = subprocess.run([exe, "-X", "heapsize=64m", str(script)],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    return dict(ln.split(" ", 1) for ln in out.stdout.splitlines() if " " in ln)


def test_moy_mesh_installs_its_chunks_and_runs_them_in_place_with_no_text_loaded(tmp_path):
    """The load leaves a signed Lua cart's scripts unread (`src` None, main's
    chunk its `mpy`, a source's text None); the install writes each chunk
    into the area in the orders its states load them; the window's run and
    its service's take the extents' offsets, and the run loads them in place.
    An unsigned copy of the same cart loads and runs its text, as before."""
    cart = tmp_path / "moymesh.moy"
    shutil.copytree(MESH, cart)
    lua_sign.sign_cart(str(cart), _key())
    files = {p.name: p.read_bytes() for p in cart.iterdir()}
    plain = {n: b for n, b in files.items() if not n.endswith(".luac")}
    got = _run(tmp_path, '''
import moy_store, moy_code, vfs, os
moy_store.kvol_load(None, 4000)
vfs.mount(moy_store.KVfs(), "/kv")
for folder, files in (("/kv/moymesh.moy", %r), ("/kv/plain.moy", %r)):
    os.mkdir(folder)
    for n, b in files.items():
        with open(folder + "/" + n, "wb") as f:
            f.write(b)
import lua_code, scheduler, sched_lua
c = moy_store.load("/kv/moymesh.moy")
print("LOAD", c["src"], c["mpy"], c["src_before"])
print("INSTALL", lua_code.install("/kv/moymesh.moy"))
print("KEYS", sorted(e[3] for e in moy_code.entries()))
print("IMAGES", sorted(moy_code.image(e[0]) for e in moy_code.entries()))
pre, main, post = lua_code.run_chunks(c)
print("RUN", [type(s).__name__ for _n, s in pre], type(main).__name__, post)
svc = scheduler.as_service(c)
print("SVC", svc["src"], [type(s).__name__ for s, _n in sched_lua.lua_chunks(svc)])
n = len(moy_code.entries())
lua_code.run_chunks(c)
print("AGAIN", len(moy_code.entries()) == n)
p = moy_store.load("/kv/plain.moy")
pre, main, post = lua_code.run_chunks(p)
print("PLAIN", p["mpy"], type(main).__name__, [type(s).__name__ for _n, s in pre])
''' % (files, plain))
    assert got["LOAD"] == "None main.luac [('mesh.lua', None)]"
    assert got["INSTALL"] == "3"
    assert got["KEYS"] == "['moymesh/main.lua', 'moymesh/mesh.lua', 'moymesh/service.lua']"
    assert got["IMAGES"] == "[1, 1, 1]"            # each with its functions whole in flash
    assert got["RUN"] == "['int'] int []"
    assert got["SVC"] == "None ['int', 'int']"
    assert got["AGAIN"] == "True"                  # found, not written again
    assert got["PLAIN"] == "None str ['str']"


def test_a_lua_chunk_run_from_the_area_runs_as_its_text(tmp_path):
    """moycore.load takes the run's chunks as run_chunks gives them: offsets
    of the installed chunks, which run in place as their text does."""
    cart = tmp_path / "t.moy"
    cart.mkdir()
    (cart / "manifest.json").write_text(json.dumps(
        {"title": "T", "id": "t", "runtime": "lua", "main": "main.lua",
         "sources": ["a.lua", "main.lua"]}))
    (cart / "a.lua").write_text("K = 40")
    (cart / "main.lua").write_text("N = K function _update() N = N + 1 end function _draw() end")
    lua_sign.sign_cart(str(cart), _key())
    files = {p.name: p.read_bytes() for p in cart.iterdir()}
    got = _run(tmp_path, '''
import moy_store, moy_code, moycore, vfs, os
from array import array
moy_store.kvol_load(None, 4000)
vfs.mount(moy_store.KVfs(), "/kv")
os.mkdir("/kv/t.moy")
for n, b in %r.items():
    with open("/kv/t.moy/" + n, "wb") as f:
        f.write(b)
import lua_code
from lua_ext import cart_chunks
c = moy_store.load("/kv/t.moy")
pre, main, post = lua_code.run_chunks(c)
fb = bytearray(16 * 16 * 2)
snap = array("i", bytearray(4 * moycore.SNAP_LEN))
aq = array("i", bytearray(4 * (1 + moycore.AQ_SLOTS * moycore.AQ_MAX)))
moycore.run_begin(fb, 16, 16, None, None, None, 0, 0, snap, aq, None, None, None, True, None, None)
print("LOAD", moycore.load(cart_chunks({"_moy_pre": pre, "_moy_post": post}, main)))
moycore.tick(1 / 30)
moycore.tick(1 / 30)
print("RAN", moycore.get_global("N"))
moycore.close()
''' % (files,))
    assert got["LOAD"] == "None"
    assert got["RAN"] == "42"


def _two_script_cart(folder):
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps(
        {"title": "T", "id": "t", "runtime": "lua", "main": "main.lua",
         "sources": ["a.lua", "main.lua"]}))
    (folder / "a.lua").write_text("K = 40")
    (folder / "main.lua").write_text(
        "N = K function _update() N = N + 1 end function _draw() end")


def test_a_lean_load_leaves_an_unsigned_carts_scripts_in_its_folder_and_its_run_reads_them(tmp_path):
    """The launch's lean load reads no Lua script's text (`src` None, each
    source's text None) and the window's run takes each as (folder, name),
    which moycore.load reads out of the folder as it parses, and runs as its
    text does; the store's reader reads the text when asked
    (moy_carts.source_text). A service's run still takes the text."""
    _two_script_cart(tmp_path / "t.moy")
    files = {p.name: p.read_bytes() for p in (tmp_path / "t.moy").iterdir()}
    got = _run(tmp_path, '''
import moy_store, moycore, vfs, os
from array import array
moy_store.kvol_load(None, 4000)
vfs.mount(moy_store.KVfs(), "/kv")
os.mkdir("/kv/t.moy")
for n, b in %r.items():
    with open("/kv/t.moy/" + n, "wb") as f:
        f.write(b)
import lua_code, moy_carts
from lua_ext import cart_chunks
c = moy_store.load("/kv/t.moy", True)
print("LEAN", c["src"], c["src_before"], "sprites" in c)
print("FAT", type(moy_store.load("/kv/t.moy")["src"]).__name__)
pre, main, post = lua_code.run_chunks(c, True)
print("CHUNKS", pre, main)
print("TEXT", type(lua_code.run_chunks(c)[1]).__name__)
fb = bytearray(16 * 16 * 2)
snap = array("i", bytearray(4 * moycore.SNAP_LEN))
aq = array("i", bytearray(4 * (1 + moycore.AQ_SLOTS * moycore.AQ_MAX)))
moycore.run_begin(fb, 16, 16, None, None, None, 0, 0, snap, aq, None, None, None, True, None, None)
print("LOAD", moycore.load(cart_chunks({"_moy_pre": pre, "_moy_post": post}, main)))
moycore.tick(1 / 30)
moycore.tick(1 / 30)
print("RAN", moycore.get_global("N"))
moycore.close()
print("SRC", moy_carts.source_text(c)[:5], moy_carts.source_text(c, "a.lua"))
''' % (files,))
    assert got["LEAN"] == "None [('a.lua', None)] False"
    assert got["FAT"] == "str"
    assert got["CHUNKS"] == "[('a.lua', ('/kv/t.moy', 'a.lua'))] ('/kv/t.moy', 'main.lua')"
    assert got["TEXT"] == "str"
    assert got["LOAD"] == "None"
    assert got["RAN"] == "42"
    assert got["SRC"] == "N = K K = 40"


def test_a_spec_cart_with_no_runtime_loads_lean_as_the_lua_cart_it_is(tmp_path):
    """A spec cart whose manifest names no runtime is a Lua cart (its dict's
    `runtime`, as PICO-8's importer writes it), so a lean load leaves its
    scripts in the folder as it does a declared one's: an imported cart's
    shim and main never reach the Python heap whole."""
    from runtime import moy_carts
    folder = tmp_path / "p.moy"
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps(
        {"format": "moy-1", "title": "P", "main": "main.lua",
         "sources": ["p8.lua", "main.lua"]}))
    (folder / "p8.lua").write_text("K = 40")
    (folder / "main.lua").write_text("function _draw() end")
    lean = moy_carts.load(str(folder), True)
    assert lean["runtime"] == "lua"
    assert lean["src"] is None and lean["src_before"] == [("p8.lua", None)]
    fat = moy_carts.load(str(folder))
    assert fat["src"] == "function _draw() end"
    assert fat["src_before"] == [("p8.lua", "K = 40")]


def test_the_hosts_run_reads_a_script_out_of_its_folder_as_a_boards_does(tmp_path):
    """The host's moycore (runtime/host/moycore.py over moyhost_lua.c) takes
    a (folder, name) chunk as modmoycore.c does."""
    try:
        import moycore
    except ImportError as exc:
        pytest.skip("no host moycore: %s" % exc)
    from array import array
    from runtime import moy_carts
    _two_script_cart(tmp_path / "t.moy")
    c = moy_carts.load(str(tmp_path / "t.moy"), True)
    assert c["src"] is None and c["src_before"] == [("a.lua", None)]
    fb = bytearray(16 * 16 * 2)
    snap = array("i", bytearray(4 * moycore.SNAP_LEN))
    aq = array("i", bytearray(4 * (1 + moycore.AQ_SLOTS * moycore.AQ_MAX)))
    moycore.run_begin(fb, 16, 16, None, None, None, 0, 0, snap, aq, None,
                      None, None, True, None, None)
    try:
        folder = c["path"]
        assert moycore.load([((folder, "a.lua"), "@a.lua"),
                             ((folder, "main.lua"), "@cart")]) is None
        moycore.tick(1 / 30)
        assert moycore.get_global("N") == 41
    finally:
        moycore.close()


def test_a_runs_state_holds_its_chunks_images_so_their_functions_take_no_heap(tmp_path):
    """run_begin given the offsets its load() will take makes the state
    holding their images (lrom.h): the chunks load with every function, its
    constants and its strings where the image lies, so the run's Lua heap is
    smaller than the same run's without them by about their size, and it runs
    the same."""
    cart = tmp_path / "t.moy"
    cart.mkdir()
    (cart / "manifest.json").write_text(json.dumps(
        {"title": "T", "id": "t", "runtime": "lua", "main": "main.lua",
         "sources": ["a.lua", "main.lua"]}))
    (cart / "a.lua").write_text("K = 40\n" + "".join(
        "function f%d(x) return x .. 'name of a constant %d' end\n" % (i, i) for i in range(200)))
    (cart / "main.lua").write_text(
        "N = K function _update() N = N + 1 S = f7('x') end function _draw() end")
    lua_sign.sign_cart(str(cart), _key())
    files = {p.name: p.read_bytes() for p in cart.iterdir()}
    got = _run(tmp_path, '''
import moy_store, moy_code, moycore, vfs, os
from array import array
moy_store.kvol_load(None, 4000)
vfs.mount(moy_store.KVfs(), "/kv")
os.mkdir("/kv/t.moy")
for n, b in %r.items():
    with open("/kv/t.moy/" + n, "wb") as f:
        f.write(b)
import lua_code
from lua_ext import cart_chunks
c = moy_store.load("/kv/t.moy")
pre, main, post = lua_code.run_chunks(c)
chunks = cart_chunks({"_moy_pre": pre, "_moy_post": post}, main)
fb = bytearray(16 * 16 * 2)
snap = array("i", bytearray(4 * moycore.SNAP_LEN))
aq = array("i", bytearray(4 * (1 + moycore.AQ_SLOTS * moycore.AQ_MAX)))
for tag, rom in (("TEXT", None), ("ROM", [s for s, _n in chunks])):
    h = moycore.run_begin(fb, 16, 16, None, None, None, 0, 0, snap, aq, None, None, None, True, None, rom)
    err = moycore.load(chunks)
    moycore.tick(1 / 30)
    moycore.tick(1 / 30)
    print(tag, err, moycore.get_global("N"), moycore.get_global("S") == "xname of a constant 7", moycore.heap(h))
    moycore.close()
''' % (files,))
    text, rom = got["TEXT"].split(), got["ROM"].split()
    assert text[:3] == rom[:3] == ["None", "42", "True"]
    assert int(text[3]) - int(rom[3]) > 200 * 64       # 200 protos and their constants


def test_a_save_of_a_script_drops_its_chunk(tmp_path):
    """The Editor writing a script drops the chunk beside it, which names the
    text the write replaced: the next load reads the new text."""
    import sys
    sys.path.insert(0, str(ROOT / "runtime"))
    from runtime.carts import moy_carts
    cart = tmp_path / "t.moy"
    cart.mkdir()
    (cart / "a.lua").write_text("K = 1")
    (cart / "a.luac").write_bytes(b"x")
    (cart / "main.lua").write_text("N = 1")
    (cart / "main.luac").write_bytes(b"x")
    c = {"path": str(cart), "main": "main.lua", "runtime": "lua", "mpy": "main.luac",
         "src": None, "src_before": [("a.lua", None)], "src_after": []}
    assert moy_carts.source_text(c, "a.lua") == "K = 1"
    assert moy_carts.save_code(c, "K = 2", name="a.lua")[0] == moy_carts.SAVE_OK
    assert moy_carts.save_code(c, "N = 2")[0] == moy_carts.SAVE_OK
    assert sorted(p.name for p in cart.iterdir() if p.name.endswith(("lua", "luac"))) == ["a.lua", "main.lua"]
    assert c["mpy"] is None and c["src"] == "N = 2"


def test_a_signed_apps_service_starts_from_its_chunk_and_an_unsigned_one_from_its_text(tmp_path):
    """Moy Mesh's window starts its service (`service_start`): a signed copy's
    service has no text loaded (`as_service`'s src None, its chunk beside
    it), and its start's preparation runs it all the same, as an unsigned
    copy's runs its text. A Lua main loaded with neither has its text in
    its folder (a lean load's); a cart the load did not reach has nothing to
    run."""
    from runtime import scheduler
    cart = tmp_path / "moymesh.moy"
    shutil.copytree(MESH, cart)
    lua_sign.sign_cart(str(cart), _pem())
    shelf = {"id": "moymesh", "title": "Moy Mesh", "type": "app", "runtime": "lua",
             "main": "main.lua", "entries": {"service": "service.lua"},
             "path": str(cart), "src": None, "mpy": "main.luac",
             "src_before": [("mesh.lua", None)], "src_after": []}
    ws = object()                       # no shelf, no consent: the cart as given
    run = scheduler.prepared(ws, shelf, True)[0]
    assert run["type"] == scheduler.SERVICE and run["main"] == "service.lua"
    assert run["src"] is None           # its chunk, run in place (lua_code)
    (cart / "service.luac").unlink()
    run = scheduler.prepared(ws, shelf, True)[0]
    assert run["src"] == (cart / "service.lua").read_text()
    bare = dict(shelf, entries=None, type="game")
    assert scheduler.prepared(ws, bare)[0]["src"] is None       # main.luac beside it
    (cart / "main.luac").unlink()
    assert scheduler.prepared(ws, bare)[0]["src"] is None       # a lean load's: its text there
    slim = {k: v for k, v in bare.items() if k != "src"}
    assert scheduler.prepared(ws, slim) is None


def test_an_images_seed_writes_each_scripts_signed_chunk_beside_it(tmp_path):
    """A build with a Lua signing key packs each seed Lua script's signed
    chunk (tools/gen_device_carts.py, `chunks`), and the seed writes it beside
    its script as the bytes the build signed; a build without one packs none."""
    import base64
    from runtime import moy_carts
    from tools import gen_device_carts
    carts = gen_device_carts.build_carts(str(ROOT / "system_carts"), lua_key=_pem())
    lua = [c for c in carts if c.get("runtime") == "lua"]
    assert lua and all(c.get("chunks") for c in lua)
    assert not any(c.get("chunks") for c in gen_device_carts.build_carts(str(ROOT / "system_carts")))
    one = lua[0]
    moy_carts.seed_builtins([one], str(tmp_path))
    (folder,) = [p for p in tmp_path.iterdir() if p.is_dir()]
    for name, b64 in one["chunks"]:
        assert (folder / name).read_bytes() == base64.b64decode(b64)
    loaded = moy_carts.load(str(folder))
    assert loaded["src"] is None and loaded["mpy"] == one["main"] + "c"
