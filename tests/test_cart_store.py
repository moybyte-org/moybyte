"""The cart store (#124): `runtime/carts/cart_index.py` (the console's `moy install`)
and `runtime/apps/getcarts_app.py` (the Get Carts app), on the host.

Five families:

  * READING -- the live indexes' snapshots parse, and the plan for a console
    takes main.wasm plus ONLY that console's module.
  * INSTALLING -- every byte checked, and every way an install can fail
    leaves the shelf exactly as it was: no folder, no staging, no record.
  * UPDATING AND REMOVING -- an update keeps the kid's saves and an edited
    config, rebuilds the module set, and a crash at any point of the swap is
    put right by `recover`.
  * THE TRANSPORTS -- the host's urllib one against a local server, the
    board's over scripted sockets (the TLS itself is glass-only).
  * THE APP -- the screens a kid walks through on a real Workstation, the
    radio lease held only while something is fetched, and draw == tap.

The MicroPython lane at the bottom runs the installer under the desktop
MicroPython, which is where `deflate.DeflateIO` is (CPython's path is zlib).
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from cart_store_fixtures import (FIXTURES, INDEX_URL, MemNet, Repo, Server, Truncated,
                                 _Resp, sha, snapshot, stored_zip)
from runtime import cart_index as ci
from runtime import moy_carts, moy_journal

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://carts.example/repo"


def _bak_path(path):
    from runtime import moy_fs
    return moy_fs._native.bak_path(path)


def _store(tmp_path):
    root = tmp_path / "moybyte" / "carts"
    root.mkdir(parents=True)
    return str(root).replace("\\", "/")


def _session(fn):
    return fn()


def _install(cart, root, net, chip="esp32s3", fmt=2, accepted=None, session=_session,
             step_ms=50):
    p = ci.plan(cart, chip, fmt)
    if accepted is None:
        accepted = [e["path"] for e in p["external"]]
    job = ci.Install(cart, p, net, root, session, accepted, step_ms=step_ms)
    n = 0
    while job.step():
        n += 1
        assert n < 10000
    return job


def _whole(job):
    """A Fetch run to its end, as a blocking transport does in one step."""
    n = 0
    while job.step():
        n += 1
        assert n < 10000
    return job.data


def _parsed(repo):
    return ci.parse_index(repo.index(), repo.url("index.json"))


def _cart(repo, cid):
    return next(c for c in _parsed(repo) if c["id"] == cid)


def _untouched(root, folder):
    """The shelf is as it was before an install that failed."""
    base = Path(root)
    assert not (base / folder).exists(), "a failed install left a cart folder"
    stage = base.parent / ci.STAGE_DIR
    assert not stage.exists() or not os.listdir(stage), \
        "a failed install left %s" % os.listdir(stage)
    assert folder not in ci.load_record(root)


# -- READING -------------------------------------------------------------------

def _snapshot_cart(cid):
    return next(c for c in ci.parse_index(snapshot("index.json"), INDEX_URL)
                if c["id"] == cid)


def test_the_default_index_is_the_one_carts_repository():
    assert ci.DEFAULT_INDEXES == (INDEX_URL,)


def test_the_index_parses():
    carts = ci.parse_index(snapshot("index.json"), INDEX_URL)
    assert sorted(c["id"] for c in carts) == ["doom", "esp88", "teapot"]
    assert {c["licence"]["spdx"] for c in carts} == {"GPL-2.0-or-later", "MIT"}
    doom = next(c for c in carts if c["id"] == "doom")
    assert doom["index"] == INDEX_URL and doom["shelf"] == "Moybyte carts"
    wad = doom["external"][0]
    assert wad["path"] == "doom1.wad"
    assert wad["mirror"] == "files/doom/doom1.wad"
    assert ci.resolve(INDEX_URL, wad["mirror"]) == \
        "https://os.moybyte.com/carts/files/doom/doom1.wad"
    assert ci.external_sources(wad)[0] == "files/doom/doom1.wad"
    assert ci.external_sources(wad)[1:] == wad["archive"]["urls"]


@pytest.mark.parametrize("chip", ["esp32s3", "esp32p4"])
def test_a_console_with_the_v3_carts_reads_each_as_an_update(chip):
    """A console that installed Doom, ESP 88 and Jet Teapot v3 from gpl-carts'
    and mit-carts' indexes finds each in the one index as an UPDATE -- matched
    by folder and id, never by the index it came from -- and nothing it holds
    reads as another cart's."""
    with open(FIXTURES / "installed-v3.json") as f:
        rec = json.load(f)["records"][chip]["carts"]
    carts = ci.parse_index(snapshot("index.json"), INDEX_URL)
    assert sorted(c["folder"] for c in carts) == sorted(rec)
    for cart in carts:
        entry = rec[cart["folder"]]
        assert entry["version"] == 3 and entry["index"] != INDEX_URL
        p = ci.plan(cart, chip, 2)
        assert p["module"] == entry["module"]
        assert ci.cart_state(cart, p, entry, True) == "update", cart["id"]
        # The same files under the new version number would be ON CONSOLE.
        same = dict(entry, version=cart["version"],
                    files=dict((fn, m["sha256"]) for fn, m in p["files"].items()))
        assert ci.cart_state(cart, p, same, True) == "installed"


def test_the_plan_takes_main_wasm_and_only_this_consoles_module():
    doom = _snapshot_cart("doom")
    p = ci.plan(doom, "esp32s3", 2)
    assert p["module"] == "main.esp32s3.f2.aot"
    assert "main.esp32p4.f2.aot" not in p["files"]
    assert {"main.wasm", "manifest.json", "config.json", "doom1.wad"} <= set(p["files"])
    assert not p["slow"]
    files = doom["assets"][0]["files"]
    assert p["store_bytes"] == sum(m["size"] for fn, m in files.items()
                                   if fn != "main.esp32p4.f2.aot") \
        + doom["external"][0]["size"]
    assert p["download_bytes"] == doom["assets"][0]["size"] + doom["external"][0]["size"]
    old = dict(doom, external=[dict(doom["external"][0])])
    del old["external"][0]["mirror"]
    assert ci.plan(old, "esp32s3", 2)["download_bytes"] == doom["assets"][0]["size"] \
        + doom["external"][0]["archive"]["size"]


@pytest.mark.parametrize("chip,fmt", [("esp32s3", 3), ("esp32c6", 2), (None, None)])
def test_a_console_with_no_module_of_its_own_takes_none(chip, fmt):
    """A board with a compiled tier and no module of its own plays the cart on
    the interpreter (slow); the host has no compiled tier to be slow against."""
    tea = _snapshot_cart("teapot")
    p = ci.plan(tea, chip, fmt)
    assert p["module"] is None
    assert p["slow"] is bool(chip)
    assert not [fn for fn in p["files"] if fn.endswith(".aot")]


@pytest.mark.parametrize("chip,fmt", [("esp32s3", 2), ("esp32p4", 2), (None, None)])
def test_a_console_takes_no_native_module_of_another_chip(chip, fmt):
    """Retro's S3 modules are no use on a P4, nor any of them in the browser,
    and there are as many as the cart has emulators."""
    meta = {"size": 10, "sha256": "0" * 64}
    names = ["main.wasm", "gbc.wasm", "main.esp32s3.elf", "gbc.esp32s3.elf", "main.esp32p4.elf",
             "gbc.esp32p4.elf", "gba.esp32p4.elf", "notes.elf"]
    cart = {"runtime": "wasm", "assets": [{"size": 100, "files": dict((n, meta) for n in names)}]}
    want = {"main.wasm", "gbc.wasm", "notes.elf"} | {n for n in names if chip and ".%s." % chip in n}
    p = ci.plan(cart, chip, fmt)
    assert set(p["files"]) == want and p["store_bytes"] == 10 * len(want)


def _modules_cart(repo, native=("esp32s3", "esp32p4"), **kw):
    """A cart of a library and three modules, one of them a P4's alone and one
    with no native build at all, as Retro lays them out."""
    files = {"main.wasm": b"m" * 5000, "gbc.wasm": b"g" * 400000, "gba.wasm": b"a" * 600000,
             "tune.wasm": b"t" * 3000, "cover.txt": b"c" * 100}
    for chip in native:
        for stem in ("main", "gbc") + (("gba",) if chip == "esp32p4" else ()):
            files["%s.%s.elf" % (stem, chip)] = (stem + chip).encode() * 10000
    repo.add("many", runtime="wasm", files=files, **kw)
    return _cart(repo, "many")


def test_a_cart_the_store_cannot_hold_whole_goes_without_the_browser_s_wasm():
    """The console keeps its own modules, main.wasm and a module that is wasm
    alone; a store it still does not fit refuses it for room."""
    cart = _modules_cart(Repo(BASE))
    whole = ci.plan(cart, "esp32s3", 2, free=(8 << 20, 4096))
    assert not whole["console_only"] and whole == ci.plan(cart, "esp32s3", 2)
    need = ci.need_bytes(whole, 4096)
    assert ci.plan(cart, "esp32s3", 2, free=(need, 4096)) == whole
    p = ci.plan(cart, "esp32s3", 2, free=(need - 1, 4096))
    assert p["console_only"]
    assert set(whole["files"]) - set(p["files"]) == {"gbc.wasm", "gba.wasm"}
    assert {"main.wasm", "tune.wasm", "main.esp32s3.elf", "gbc.esp32s3.elf"} <= set(p["files"])
    assert p["store_bytes"] == whole["store_bytes"] - 1000000
    assert ci.room_why(ci.need_bytes(p, 4096), need - 1) is None
    small = ci.plan(cart, "esp32s3", 2, free=(100000, 4096))
    assert ci.room_why(ci.need_bytes(small, 4096), 100000) is not None


@pytest.mark.parametrize("chip,native", [("esp32s3", ("esp32p4",)), (None, ("esp32s3",))])
def test_a_cart_with_no_native_module_here_is_refused_for_room_whole(chip, native):
    """Another chip's native modules, or a console that plays no module (a
    Zero, whose page plays its carts), leave nothing to go without."""
    p = ci.plan(_modules_cart(Repo(BASE), native), chip, 2 if chip else None, free=(100000, 4096))
    assert not p["console_only"] and "gbc.wasm" in p["files"]
    assert ci.room_why(ci.need_bytes(p, 4096), 100000) is not None


def test_a_copy_without_the_browser_s_wasm_stays_that_way_until_its_next_version(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    cart = _modules_cart(repo)
    tight = (ci.need_bytes(ci.plan(cart, "esp32s3", 2), 4096) - 1, 4096)

    def install(cart, free, entry=None):
        job = ci.Install(cart, ci.plan(cart, "esp32s3", 2, free=free, entry=entry),
                         MemNet(repo.routes()), root, _session, [])
        _whole_job = 0
        while job.step():
            _whole_job += 1
            assert _whole_job < 10000
        assert job.path, job.error
        return ci.load_record(root)["many.moy"]
    entry = install(cart, tight)
    assert entry["console_only"] is True
    assert not (Path(root) / "many.moy" / "gbc.wasm").exists()
    assert (Path(root) / "many.moy" / "gbc.esp32s3.elf").exists()
    for free in (None, tight, (64 << 20, 4096)):    # room later is no update
        p = ci.plan(cart, "esp32s3", 2, free=free, entry=entry)
        assert p["console_only"] and ci.cart_state(cart, p, entry, True) == "installed"
    cart = _modules_cart(repo, version=2)
    p = ci.plan(cart, "esp32s3", 2, free=(64 << 20, 4096), entry=entry)
    assert not p["console_only"] and ci.cart_state(cart, p, entry, True) == "update"
    entry = install(cart, (64 << 20, 4096), entry)
    assert "console_only" not in entry and (Path(root) / "many.moy" / "gbc.wasm").exists()
    # one that is whole stays whole on a store that filled up since
    p = ci.plan(cart, "esp32s3", 2, free=tight, entry=entry)
    assert ci.cart_state(cart, p, entry, True) == "installed"


def test_module_names_are_read_by_the_wasm_cart_rule():
    sys.path.insert(0, str(ROOT))
    from tools.wasm_cart import aot_name
    name = aot_name("main.wasm", "esp32p4", 7)
    assert ci.module_parts(name) == ("main", "esp32p4", "7")
    assert ci.module_parts("main.wasm") is None
    assert ci.module_parts("teapot.obj") is None


def test_references_resolve_against_the_index():
    idx = INDEX_URL
    assert ci.resolve(idx, "carts/doom/NOTICE") == \
        "https://os.moybyte.com/carts/carts/doom/NOTICE"
    assert ci.resolve(idx, "/x/y") == "https://os.moybyte.com/x/y"
    assert ci.resolve(idx, "https://deb.debian.org/a") == "https://deb.debian.org/a"
    assert ci.resolve("http://192.168.1.5:8000/index.json", "./carts/a") == \
        "http://192.168.1.5:8000/carts/a"


@pytest.mark.parametrize("bad", ["../escape", ".hidden", "a/b", ""])
def test_an_entry_naming_a_path_outside_its_folder_is_left_out(bad):
    repo = Repo(BASE)
    entry = repo.add("good")
    entry["assets"][0]["files"][bad] = {"size": 1, "sha256": "0" * 64}
    assert _parsed(repo) == []


def test_a_folder_that_is_not_a_cart_folder_is_left_out():
    repo = Repo(BASE)
    repo.add("good")["folder"] = "good"
    assert _parsed(repo) == []


@pytest.mark.parametrize("doc", [b"<html>", b'{"version": 2, "carts": []}', b"[]"])
def test_a_document_that_is_not_an_index_is_refused(doc):
    with pytest.raises(ci.InstallError) as exc:
        ci.parse_index(doc, "https://x/index.json")
    assert exc.value.text == ci.UNREACHABLE


def test_system_sources_replaces_the_defaults_and_a_legacy_indexes_file_is_absent(tmp_path):
    root = _store(tmp_path)
    assert ci.load_indexes(root) == list(ci.DEFAULT_INDEXES)
    (Path(root).parent / "indexes.json").write_text(json.dumps(
        {"indexes": ["http://192.168.1.5:8000/index.json"]}))
    assert ci.load_indexes(root) == list(ci.DEFAULT_INDEXES)
    (Path(root).parent / "system").mkdir()
    (Path(root).parent / ci.SOURCES_NAME).write_text(
        "# the LAN mirror\nhttp://192.168.1.5:8000/index.json\nnot a url\n\n")
    assert ci.load_indexes(root) == ["http://192.168.1.5:8000/index.json"]


_VECTORS = ROOT / "tests" / "cover_vectors"


def test_an_entry_keeps_the_cover_it_names():
    repo = Repo(BASE)
    data = (_VECTORS / "rgb_filters_mixed.png").read_bytes()
    entry = repo.add("good", cover=data)
    assert list(entry).index("cover") == list(entry).index("licence") + 1
    (c,) = _parsed(repo)
    assert ci.cover_ref(c) == {"url": "carts/good/cover.png", "size": len(data),
                               "sha256": sha(data), "w": 128, "h": 128}


@pytest.mark.parametrize("field, value", [
    ("w", 64), ("h", 512), ("size", 65537), ("size", 0), ("sha256", "x" * 64),
    ("url", 7), (None, "not an object")])
def test_a_cover_the_console_cannot_read_leaves_the_cart_without_one(field, value):
    """A cover is the row's picture and nothing else: an entry whose cover is
    out of SPEC.md 3.6's profile or malformed keeps its cart."""
    repo = Repo(BASE)
    entry = repo.add("good", cover=(_VECTORS / "rgb_filters_mixed.png").read_bytes())
    if field is None:
        entry["cover"] = value
    else:
        entry["cover"][field] = value
    (c,) = _parsed(repo)
    assert "cover" not in c and ci.cover_ref(c) is None


# -- INSTALLING -------------------------------------------------------------------

def test_an_install_writes_exactly_the_plan_and_records_it(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet", modules=(("esp32s3", 2), ("esp32p4", 2)))
    cart = _cart(repo, "jet")
    job = _install(cart, root, MemNet(repo.routes()), chip="esp32p4")
    assert job.error is None and job.path == root + "/jet.moy"
    files = sorted(os.listdir(job.path))
    assert files == sorted(ci.plan(cart, "esp32p4", 2)["files"])
    assert "main.esp32p4.f2.aot" in files and "main.esp32s3.f2.aot" not in files
    for fn, meta in cart["assets"][0]["files"].items():
        if fn in files:
            assert sha((Path(job.path) / fn).read_bytes()) == meta["sha256"]
    rec = ci.load_record(root)["jet.moy"]
    assert rec["id"] == "jet" and rec["version"] == 1
    assert rec["module"] == "main.esp32p4.f2.aot"
    assert rec["index"] == repo.url("index.json")
    assert job.done == job.total == cart["assets"][0]["size"]
    assert not os.listdir(Path(root).parent / ci.STAGE_DIR)


def test_an_install_on_a_heap_with_no_block_for_its_buffers_takes_smaller_ones(
        tmp_path, monkeypatch):
    """A C3's heap beside a page's session had 23 KB free and no 4 KB block
    (#276): the install's read and write buffers halve to what the heap can
    place, down to MIN_CHUNK, and the cart lands all the same."""
    real = bytearray
    asked = []

    def placed(n=0):
        if isinstance(n, int) and n > ci.MIN_CHUNK:
            asked.append(n)
            raise MemoryError("memory allocation failed, allocating %d bytes" % n)
        return real(n)

    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet", extra={"level.bin": os.urandom(5000)})
    cart = _cart(repo, "jet")
    monkeypatch.setattr(ci, "bytearray", placed, raising=False)
    p = ci.plan(cart, "esp32s3", 2)
    job = ci.Install(cart, p, MemNet(repo.routes()), root, _session, (), chunk=4096,
                     read=4096, step_ms=50)
    assert len(job.scratch) == len(job.sink.buf) == ci.MIN_CHUNK
    assert asked == [4096, 2048, 4096, 2048]
    while job.step():
        pass
    assert job.error is None and job.path == root + "/jet.moy"
    assert sorted(os.listdir(job.path)) == sorted(p["files"])
    monkeypatch.setattr(ci, "bytearray", lambda n=0: placed(n + ci.MIN_CHUNK), raising=False)
    with pytest.raises(MemoryError):
        ci.chunk_buffer(4096)


def test_an_install_holds_no_buffer_once_its_files_are_in(tmp_path):
    """The prompt's manifest and the landing's record are parsed after the
    download, where a C3's heap beside a page's session had 11 KB free in
    pieces and no room for them beside the download's buffers: the install
    gives both buffers back before its `ask`, and lands all the same."""
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet", extra={"level.bin": os.urandom(5000)})
    cart = _cart(repo, "jet")
    held = []

    def ask(stage):
        held.append((job.scratch, job.sink.buf))

    job = ci.Install(cart, ci.plan(cart, "esp32s3", 2), MemNet(repo.routes()), root,
                     _session, (), step_ms=50, ask=ask)
    while job.step():
        pass
    assert held == [(None, None)]
    assert job.error is None and job.path == root + "/jet.moy"


def test_an_install_out_of_memory_says_where_on_serial(tmp_path, capsys):
    """An install that runs out of memory says so in the kid's words, and
    serial gets the frames it was in and the heap it had."""
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet")
    cart = _cart(repo, "jet")

    def ask(stage):
        raise MemoryError("memory allocation failed, allocating 1624 bytes")

    job = ci.Install(cart, ci.plan(cart, "esp32s3", 2), MemNet(repo.routes()), root,
                     _session, (), step_ms=50, ask=ask)
    while job.step():
        pass
    assert job.error == ci.NO_MEMORY
    assert "in ask" in job.detail and "in step" in job.detail
    assert "jet.moy: out of memory" in capsys.readouterr().out


def test_an_external_file_is_never_fetched_without_its_licence(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("dm", external=[("game.wad", b"WAD!" * 3000, "pkg/game.wad")])
    net = MemNet(repo.routes())
    job = _install(_cart(repo, "dm"), root, net, accepted=[])
    assert job.error == ci.NO_LICENCE
    assert net.opened == [], "something was fetched before the licence was accepted"
    _untouched(root, "dm.moy")


def test_an_accepted_external_file_comes_out_of_its_archive(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    wad = os.urandom(70000)
    repo.add("dm", external=[("game.wad", wad, "pkg/game.wad")])
    cart = _cart(repo, "dm")
    job = _install(cart, root, MemNet(repo.routes()))
    assert job.error is None, job.detail
    assert (Path(job.path) / "game.wad").read_bytes() == wad
    assert not (Path(job.path) / "README").exists()
    assert job.done == job.total


def _mirrored(wad):
    repo = Repo(BASE)
    repo.add("dm", external=[("game.wad", wad, "pkg/game.wad", True)])
    cart = _cart(repo, "dm")
    ext = cart["external"][0]
    return repo, cart, ci.resolve(cart["index"], ext["mirror"]), ext["archive"]["urls"][0]


def test_an_external_file_comes_bare_from_its_mirror(tmp_path):
    """The repository's own copy, no archive held and no inflate: the plan,
    the bar and the download are the file's own bytes."""
    root = _store(tmp_path)
    wad = os.urandom(70000)
    repo, cart, mirror, arc = _mirrored(wad)
    p = ci.plan(cart, "esp32s3", 2)
    assert p["download_bytes"] == cart["assets"][0]["size"] + len(wad)
    net = MemNet(repo.routes())
    job = _install(cart, root, net)
    assert job.error is None, job.detail
    assert (Path(job.path) / "game.wad").read_bytes() == wad
    assert mirror in net.opened and arc not in net.opened
    assert job.total == cart["assets"][0]["size"] + len(wad)
    assert job.done == job.total
    assert ci.load_record(root)["dm.moy"]["files"]["game.wad"] == sha(wad)


@pytest.mark.parametrize("fault", ["missing", "wrong size", "unreachable"])
def test_a_mirror_that_does_not_answer_leaves_the_archive(tmp_path, fault):
    root = _store(tmp_path)
    wad = os.urandom(60000)
    repo, cart, mirror, arc = _mirrored(wad)
    routes = repo.routes()
    if fault == "missing":
        del routes[mirror]
    elif fault == "wrong size":
        routes[mirror] = lambda: _Resp(wad[:100])

    else:
        def refuse():
            raise OSError(113, "no route to host")
        routes[mirror] = refuse
    net = MemNet(routes)
    job = _install(cart, root, net)
    assert job.error is None, job.detail
    assert (Path(job.path) / "game.wad").read_bytes() == wad
    assert net.opened.index(mirror) < net.opened.index(arc)
    assert job.done == job.total


def test_a_mirror_whose_bytes_are_wrong_lands_nothing(tmp_path):
    root = _store(tmp_path)
    wad = os.urandom(60000)
    repo, cart, mirror, arc = _mirrored(wad)
    routes = repo.routes()
    routes[mirror] = os.urandom(len(wad))
    job = _install(cart, root, MemNet(routes))
    assert job.error == ci.MISMATCH
    _untouched(root, "dm.moy")


@pytest.mark.parametrize("bad", ["../game.wad", "https://elsewhere.example/game.wad",
                                 "/files/dm/game.wad"])
def test_an_external_mirror_outside_the_site_is_left_out_and_the_cart_stays(bad):
    repo, cart, mirror, arc = _mirrored(b"x" * 100)
    repo.carts[0]["external"][0]["mirror"] = bad
    got = ci.parse_index(repo.index(), repo.url("index.json"))
    assert [c["id"] for c in got] == ["dm"]
    assert "mirror" not in got[0]["external"][0]
    assert ci.external_sources(got[0]["external"][0]) == [arc]


def test_the_licence_text_is_checked_too():
    repo = Repo(BASE)
    repo.add("dm", external=[("game.wad", b"x" * 100, "pkg/game.wad")])
    cart = _cart(repo, "dm")
    ref = cart["external"][0]["licence"]
    routes = repo.routes()
    assert "fun" in ci.as_text(_whole(ci.licence_fetch(MemNet(routes), cart, ref)))
    routes[ci.resolve(cart["index"], ref["url"])] = b"x" * ref["size"]
    with pytest.raises(ci.InstallError) as exc:
        _whole(ci.licence_fetch(MemNet(routes), cart, ref))
    assert exc.value.text == ci.MISMATCH


def _flip(data, at):
    b = bytearray(data)
    b[at] ^= 0xFF
    return bytes(b)


def _faults():
    """(name, how to break the repo) -- each must leave the shelf untouched."""
    def asset_byte(repo, cart):
        rel = "releases/jet-v1/jet.moy.zip"
        z = repo.files[rel]
        repo.files[rel] = _flip(z, z.index(b"main.wasm") + 40)      # inside a member

    def central_directory(repo, cart):
        rel = "releases/jet-v1/jet.moy.zip"
        repo.files[rel] = _flip(repo.files[rel], len(repo.files[rel]) - 30)

    def index_file_hash(repo, cart):
        cart["assets"][0]["files"]["main.wasm"]["sha256"] = "0" * 64

    def extra_file(repo, cart):
        files = {"manifest.json": b"{}", "config.json": b"{}", "main.wasm": b"w",
                 "LICENSES.txt": b"l", "evil.py": b"import os"}
        z = stored_zip("jet.moy", files)
        repo.files["releases/jet-v1/jet.moy.zip"] = z
        a = cart["assets"][0]
        a["size"], a["sha256"] = len(z), sha(z)
        a["files"] = dict((fn, {"size": len(b), "sha256": sha(b)})
                          for fn, b in files.items() if fn != "evil.py")

    def missing(repo, cart):
        del repo.files["releases/jet-v1/jet.moy.zip"]

    def archive_hash(repo, cart):
        rel = "mirror/game.wad.tar.gz"
        repo.files[rel] = _flip(repo.files[rel], len(repo.files[rel]) // 2)

    def member_hash(repo, cart):
        cart["external"][0]["sha256"] = "1" * 64

    return [("asset_byte", asset_byte, ci.MISMATCH),
            ("central_directory", central_directory, ci.MISMATCH),
            ("index_file_hash", index_file_hash, ci.MISMATCH),
            ("extra_file", extra_file, ci.MISMATCH),
            ("missing", missing, ci.UNREACHABLE),
            ("archive_hash", archive_hash, ci.MISMATCH),
            ("member_hash", member_hash, ci.MISMATCH)]


@pytest.mark.parametrize("name,fault,text", _faults(), ids=[f[0] for f in _faults()])
def test_every_failure_leaves_the_shelf_as_it_was(tmp_path, name, fault, text):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet", external=[("game.wad", os.urandom(30000), "pkg/game.wad")])
    cart = _cart(repo, "jet")
    fault(repo, cart)
    job = _install(cart, root, MemNet(repo.routes()))
    assert job.error == text, job.detail
    assert job.path is None
    _untouched(root, "jet.moy")


@pytest.mark.parametrize("archive", ["ram", "store"])
def test_an_external_file_installs_from_ram_or_from_a_file(tmp_path, archive):
    root = _store(tmp_path)
    repo = Repo(BASE)
    wad = os.urandom(90000)
    repo.add("dm", external=[("game.wad", wad, "pkg/game.wad")])
    cart = _cart(repo, "dm")
    p = ci.plan(cart, "esp32s3", 2)
    depth = [0, 0]

    def session(fn):
        depth[0] += 1
        depth[1] = max(depth[1], depth[0])
        try:
            return fn()
        finally:
            depth[0] -= 1
    job = ci.Install(cart, p, MemNet(repo.routes()), root, session, ["game.wad"],
                     step_ms=5, archive=archive)
    while job.step():
        pass
    assert job.error is None, job.detail
    assert (Path(job.path) / "game.wad").read_bytes() == wad
    assert depth[1] == 1, "a store session was opened inside another"
    assert os.listdir(Path(root).parent / ci.STAGE_DIR) == []


@pytest.mark.parametrize("archive", ["ram", "store"])
def test_a_bad_member_leaves_no_archive_behind(tmp_path, archive):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("dm", external=[("game.wad", os.urandom(30000), "pkg/game.wad")])
    cart = _cart(repo, "dm")
    cart["external"][0]["sha256"] = "2" * 64
    job = ci.Install(cart, ci.plan(cart, "esp32s3", 2), MemNet(repo.routes()), root,
                     _session, ["game.wad"], archive=archive)
    while job.step():
        pass
    assert job.error == ci.MISMATCH
    _untouched(root, "dm.moy")


def test_a_dropped_connection_stops_cleanly(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet")
    cart = _cart(repo, "jet")
    routes = repo.routes()
    url = cart["assets"][0]["url"]
    data = routes[url]
    routes[url] = lambda: Truncated(data, len(data) // 2)
    job = _install(cart, root, MemNet(routes))
    assert job.error == ci.STOPPED
    _untouched(root, "jet.moy")


class _Starved(MemNet):
    """A board transport whose console has spent its internal RAM: with
    `cut`, every body fails halfway the way the T-Deck's did after its
    on-glass suite (a bare EPERM from the hardware AES), and the transport
    says so when asked."""

    def __init__(self, routes, starved=True, cut=False):
        MemNet.__init__(self, routes)
        self.starved = starved
        self.asked = 0
        if cut:
            for url, data in list(self.routes.items()):
                self.routes[url] = (lambda d=data: _Eperm(d, len(d) // 2))

    def out_of_memory(self):
        self.asked += 1
        return self.starved


class _Eperm(_Resp):
    def __init__(self, data, cut):
        _Resp.__init__(self, data[:cut], 200, len(data))

    def readinto(self, buf):
        n = self._b.readinto(buf)
        if not n:
            raise OSError(1, "EPERM")
        return n


@pytest.mark.parametrize("starved,text", [(True, ci.NET_MEMORY), (False, ci.STOPPED)])
def test_a_download_that_runs_out_of_memory_says_to_restart(tmp_path, starved, text):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet")
    cart = _cart(repo, "jet")
    net = _Starved(repo.routes(), starved, cut=True)
    job = _install(cart, root, net)
    assert job.error == text
    assert net.asked
    assert "EPERM" in job.detail
    _untouched(root, "jet.moy")


def test_a_connection_that_cannot_open_for_memory_says_to_restart(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet")
    cart = _cart(repo, "jet")
    routes = {}
    for url in repo.routes():
        def _fail():
            raise OSError(12, "ENOMEM")
        routes[url] = _fail
    job = _install(cart, root, _Starved(routes))
    assert job.error == ci.NET_MEMORY
    with pytest.raises(ci.InstallError) as exc:
        ci.Fetch(_Starved(routes), cart["assets"][0]["url"], 1000)
    assert exc.value.text == ci.NET_MEMORY


def test_a_transport_that_cannot_answer_keeps_the_plain_reason(tmp_path):
    class Broken(MemNet):
        def out_of_memory(self):
            raise RuntimeError("no heap report")
    assert ci.net_text(Broken(), ci.STOPPED) == ci.STOPPED
    assert ci.net_text(MemNet(), ci.UNREACHABLE) == ci.UNREACHABLE


def test_more_bytes_than_the_index_says_is_refused(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet")
    cart = _cart(repo, "jet")
    routes = repo.routes()
    url = cart["assets"][0]["url"]
    data = routes[url]
    routes[url] = lambda: _Resp(data + b"MORE", 200, len(data))     # a lying length
    job = _install(cart, root, MemNet(routes))
    assert job.error == ci.MISMATCH
    _untouched(root, "jet.moy")


def test_a_compressed_member_is_refused_plainly(tmp_path):
    import zipfile
    import io
    root = _store(tmp_path)
    repo = Repo(BASE)
    entry = repo.add("jet")
    buf = io.BytesIO()
    files = {"manifest.json": b"{}" * 50}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("jet.moy/manifest.json", files["manifest.json"])
    data = buf.getvalue()
    repo.files["releases/jet-v1/jet.moy.zip"] = data
    a = entry["assets"][0]
    a["size"], a["sha256"] = len(data), sha(data)
    a["files"] = {"manifest.json": {"size": 100, "sha256": sha(files["manifest.json"])}}
    job = _install(_cart(repo, "jet"), root, MemNet(repo.routes()))
    assert job.error == ci.PACKING
    _untouched(root, "jet.moy")


def test_a_full_store_says_so_and_keeps_nothing(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet", extra={"big.bin": os.urandom(200000)})
    writes = [0]

    def session(fn):
        writes[0] += 1
        if writes[0] == 4:
            raise OSError(28, "ENOSPC")
        return fn()
    job = _install(_cart(repo, "jet"), root, MemNet(repo.routes()), session=session)
    assert job.error == ci.FULL
    _untouched(root, "jet.moy")


def _staged(job, n):
    """`job` stepped until its staging folder holds `n` entries."""
    while not (os.path.isdir(job.stage) and len(os.listdir(job.stage)) >= n):
        assert job.step()


def test_a_cancelled_install_keeps_nothing(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet", extra={"big.bin": os.urandom(300000)})
    cart = _cart(repo, "jet")
    p = ci.plan(cart, "esp32s3", 2)
    job = ci.Install(cart, p, MemNet(repo.routes()), root, _session, step_ms=0)
    _staged(job, 2)
    job.cancel()
    # The build goes a store op a step, never in one: on the T-Deck a folder
    # deleted in one op is a frame held for as long as the card takes.
    assert job.dropping and not job.finished
    sessions = [0]

    def counted(fn):
        sessions[0] += 1
        return fn()
    job.session = counted
    calls = 1
    while job.step():
        calls += 1
    assert calls > 3 and sessions[0] == calls, (calls, sessions[0])
    assert job.finished and job.error is None and job.path is None
    assert not job.step()
    _untouched(root, "jet.moy")


def test_a_build_cut_mid_delete_is_finished_by_recover(tmp_path):
    """A cut while a stopped build is being deleted leaves part of it in
    install/, and the next recover finishes it, a store op a step."""
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet", extra={"big.bin": os.urandom(300000)})
    cart = _cart(repo, "jet")
    job = ci.Install(cart, ci.plan(cart, "esp32s3", 2), MemNet(repo.routes()),
                     root, _session, step_ms=0)
    _staged(job, 2)
    job.cancel()
    job.step()
    job.step()                                    # one entry gone, then the cut
    assert os.path.isdir(job.stage)
    steps = list(ci.recover_steps(root))
    assert len(steps) > 1
    _untouched(root, "jet.moy")


def test_a_sweep_goes_on_past_a_folder_it_cannot_list_and_an_entry_it_cannot_remove(
        tmp_path, monkeypatch):
    """A card's damaged directory lists with UnicodeError (a name that is not
    text; a ValueError, never an OSError) and refuses each entry's removal.
    The sweep of install/ leaves that folder and what it cannot remove, takes
    everything else, and ends: it raises nothing into the frame that steps
    it."""
    root = _store(tmp_path)
    base = ci.stage_root(root)
    for d in ("bad.moy.gone", "bad.moy.gone/inner", "good.moy.new", "stuck.moy.new"):
        os.makedirs(base + "/" + d)
    for f in ("bad.moy.gone/a.bin", "good.moy.new/a.bin", "good.moy.new/b.bin",
              "stuck.moy.new/keep.bin", "stuck.moy.new/go.bin"):
        with open(base + "/" + f, "wb") as fh:
            fh.write(b"x")
    real_list, real_remove = os.listdir, os.remove

    def listdir(path="."):
        if str(path).endswith("bad.moy.gone"):
            raise UnicodeError()
        return real_list(path)

    def remove(path):
        if str(path).endswith("keep.bin"):
            raise OSError(22, "Invalid argument")
        return real_remove(path)

    monkeypatch.setattr(ci.os, "listdir", listdir)
    monkeypatch.setattr(ci.os, "remove", remove)
    assert len(list(ci.recover_steps(root))) > 3
    monkeypatch.undo()
    assert sorted(os.listdir(base)) == ["bad.moy.gone", "stuck.moy.new"]
    assert sorted(os.listdir(base + "/bad.moy.gone")) == ["a.bin", "inner"]
    assert os.listdir(base + "/stuck.moy.new") == ["keep.bin"]


def test_the_pipeline_writes_in_whole_buffers(tmp_path):
    """A store session per WRITE_CHUNK and per file end, not per socket read:
    the session is the SD gate on the T-Deck, a panel sync in front of it."""
    root = _store(tmp_path)
    repo = Repo(BASE)
    big = os.urandom(5 * ci.WRITE_CHUNK + 123)
    repo.add("jet", extra={"big.bin": big})
    cart = _cart(repo, "jet")
    calls = [0]

    def session(fn):
        calls[0] += 1
        return fn()
    job = _install(cart, root, MemNet(repo.routes()), session=session)
    assert job.error is None
    n_files = len(ci.plan(cart, "esp32s3", 2)["files"])
    # one per full buffer of big.bin, one per file's end, the staging's two
    # (the folder looked for, then made) and the landing's three (the rename,
    # the record's backup, its publish)
    assert calls[0] <= n_files + len(big) // ci.WRITE_CHUNK + 6


# -- UPDATING AND REMOVING ----------------------------------------------------------

def _state(repo, root, cid, chip="esp32s3", fmt=2):
    cart = _cart(repo, cid)
    p = ci.plan(cart, chip, fmt)
    present = (Path(root) / cart["folder"]).exists()
    entry = ci.load_record(root).get(cart["folder"])
    man = None
    if present and entry is None:
        man = json.loads((Path(root) / cart["folder"] / "manifest.json").read_text())
    return ci.cart_state(cart, p, entry, present, man)


def test_an_update_keeps_the_saves_and_an_edited_config(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet", version=1, config=b'{"speed": 1}')
    assert _state(repo, root, "jet") == "get"
    assert _install(_cart(repo, "jet"), root, MemNet(repo.routes())).path
    assert _state(repo, root, "jet") == "installed"
    folder = Path(root) / "jet.moy"
    (folder / "pmem.bin").write_bytes(b"saves")
    (folder / "config.json").write_text('{"speed": 9}')         # the kid's own
    written = Path(root).parent / "apps" / "jet"
    written.mkdir(parents=True)
    (written / "saves%2fslot1.sav").write_bytes(b"level 3")    # what the cart wrote
    repo.add("jet", version=2, config=b'{"speed": 2}')
    assert _state(repo, root, "jet") == "update"
    job = _install(_cart(repo, "jet"), root, MemNet(repo.routes()))
    assert job.error is None
    assert (folder / "pmem.bin").read_bytes() == b"saves"
    assert (folder / "config.json").read_text() == '{"speed": 9}'
    assert (written / "saves%2fslot1.sav").read_bytes() == b"level 3"
    assert (folder / "main.wasm").read_bytes().endswith(b"2")
    assert ci.load_record(root)["jet.moy"]["version"] == 2
    assert _state(repo, root, "jet") == "installed"


def test_an_update_replaces_a_config_the_kid_never_touched(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet", version=1, config=b'{"speed": 1}')
    _install(_cart(repo, "jet"), root, MemNet(repo.routes()))
    repo.add("jet", version=2, config=b'{"speed": 2}')
    _install(_cart(repo, "jet"), root, MemNet(repo.routes()))
    assert (Path(root) / "jet.moy" / "config.json").read_bytes() == b'{"speed": 2}'


def test_an_update_rebuilds_the_module_set_for_this_console(tmp_path):
    """Same version, a module for this console's newer format: an update, and
    the folder carries the new module and not the old."""
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet", modules=(("esp32s3", 2),))
    _install(_cart(repo, "jet"), root, MemNet(repo.routes()), fmt=3)
    assert ci.load_record(root)["jet.moy"]["module"] is None
    assert _state(repo, root, "jet", fmt=3) == "installed"
    repo.add("jet", modules=(("esp32s3", 2), ("esp32s3", 3)))
    assert _state(repo, root, "jet", fmt=3) == "update"
    _install(_cart(repo, "jet"), root, MemNet(repo.routes()), fmt=3)
    names = os.listdir(Path(root) / "jet.moy")
    assert "main.esp32s3.f3.aot" in names and "main.esp32s3.f2.aot" not in names


def test_an_older_version_is_never_an_update(tmp_path):
    """The store's copy ahead of the index, installed from another index or put
    on by hand: nothing to update to, until the index has the same or newer."""
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet", version=3)
    _install(_cart(repo, "jet"), root, MemNet(repo.routes()))
    repo.add("jet", version=2, config=b'{"other": 1}')
    assert _state(repo, root, "jet") == "installed"
    repo.add("ann", version=2)                                  # and with no record
    folder = Path(root) / "ann.moy"
    folder.mkdir()
    for have, says in ((3, "installed"), (2, "update"), (1, "update"), (None, "update")):
        man = {"title": _cart(repo, "ann")["name"], "runtime": "wasm"}
        if have is not None:
            man["version"] = have
        (folder / "manifest.json").write_text(json.dumps(man))
        assert _state(repo, root, "ann") == says, have


def test_a_folder_another_cart_holds_is_taken(tmp_path):
    root = _store(tmp_path)
    mine = Path(root) / "jet.moy"
    mine.mkdir()
    (mine / "manifest.json").write_text(json.dumps({"title": "My Jet",
                                                    "runtime": "python"}))
    repo = Repo(BASE)
    repo.add("jet")
    assert _state(repo, root, "jet") == "taken"


def test_a_copy_put_there_another_way_offers_an_update(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet")
    _install(_cart(repo, "jet"), root, MemNet(repo.routes()))
    (Path(root).parent / ci.RECORD_NAME).unlink()
    Path(_bak_path(str(Path(root).parent / ci.RECORD_NAME))).unlink()
    assert _state(repo, root, "jet") == "update"


@pytest.mark.parametrize("left", ["staging", "aside", "both", "gone"])
def test_a_crash_at_any_point_of_the_swap_is_put_right(tmp_path, left):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet")
    _install(_cart(repo, "jet"), root, MemNet(repo.routes()))
    target = Path(root) / "jet.moy"
    stage = Path(root).parent / ci.STAGE_DIR
    (target / "pmem.bin").write_text("saves")
    if left in ("aside", "both"):             # old moved out, new never moved in
        target.rename(stage / "jet.moy.old")
    if left in ("staging", "both"):           # an unfinished build
        (stage / "jet.moy").mkdir()
        (stage / "jet.moy" / "half").write_text("x")
    if left == "gone":                        # a removal that crashed mid-delete
        (stage / "other.moy.gone").mkdir()
        (stage / "jet.moy.archive").write_bytes(b"half an archive")
    assert ci.recover(root) >= 1
    assert (target / "pmem.bin").read_text() == "saves"
    assert os.listdir(stage) == []


def test_an_old_copy_cut_mid_delete_never_comes_back(tmp_path):
    """An old copy whose replacement is in place goes as a `.gone`, so half of
    one a cut leaves is never put back as a cart once the new copy is removed
    -- the `.old` rule (put back when nothing replaced it) is for whole ones."""
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet")
    _install(_cart(repo, "jet"), root, MemNet(repo.routes()))
    stage = Path(root).parent / ci.STAGE_DIR
    old = stage / "jet.moy.old"
    shutil.copytree(Path(root) / "jet.moy", old)
    steps = ci.recover_steps(root)
    while old.exists():
        next(steps)
    next(steps)                                   # renamed, one entry deleted: the cut
    assert (stage / "jet.moy.gone").is_dir()
    ci.remove(root, "jet.moy")
    ci.recover(root)
    assert not (Path(root) / "jet.moy").exists()
    assert os.listdir(stage) == []


# -- an update the store has no room for beside the old copy ------------------------

STORE = 1504 * 4096                 # a CoreS3's internal store


class PartNet(MemNet):
    """A transport as the http worker is one: `stream(url, window, start)`,
    its bytes in hand as soon as they are asked for."""

    class _Stream:
        def __init__(self, data, status):
            self._b, self._status = memoryview(data), status

        def state(self):
            return (self._status,)

        def available(self):
            return len(self._b)

        def ended(self):
            return True

        def readinto(self, mv):
            n = min(len(mv), len(self._b))
            mv[:n] = self._b[:n]
            self._b = self._b[n:]
            return n

        def close(self):
            pass

    def __init__(self, routes=None):
        MemNet.__init__(self, routes)
        self.stream = self._stream
        self.parts = []

    def open(self, url):
        if not self.up:
            raise OSError(118, "no network")
        return MemNet.open(self, url)

    def _stream(self, url, window, start=0):
        if not self.up:
            raise OSError(118, "no network")
        self.opened.append(url)
        self.parts.append(start)
        got = self.routes.get(url)
        if got is None:
            return self._Stream(b"not found", 404)
        return self._Stream(got[start:], 206 if start else 200)


def _du(path):
    return ci.held_bytes(str(path), 4096)


def _tight(tmp_path, old=1400000, new=1430000):
    """A CoreS3's store with a cart of its own size on it (version 1 of
    "many", a person's saves, config and written file with it), other things
    beside it, and version 2 in the index, which does not fit beside
    version 1 and does once that is off: (root, repo, cart, plan)."""
    root = _store(tmp_path)
    repo = Repo(BASE)

    def add(version, size):
        repo.add("many", version=version, modules=(), config=b'{"speed": %d}' % version, extra={
            "gba.esp32s3.elf": bytes([version]) * size, "gbc.esp32s3.elf": bytes([version + 8]) * size,
            "zz.txt": b"last"})
        return _cart(repo, "many")
    job = _install(add(1, old), root, MemNet(repo.routes()))
    assert job.error is None, job.detail
    folder = Path(root) / "many.moy"
    (folder / "pmem.bin").write_bytes(b"saves")
    (folder / "config.json").write_text('{"speed": 9}')
    written = Path(root).parent / "apps" / "many"
    written.mkdir(parents=True)
    (written / "saves%2fgame.sav").write_bytes(b"level 3")
    (Path(root).parent / "files").mkdir()
    (Path(root).parent / "files" / "other.bin").write_bytes(b"x" * 1700000)
    cart = add(2, new)
    return root, repo, cart, _over(root, cart, PartNet())


def _over(root, cart, net):
    free = (STORE - _du(Path(root).parent), 4096)
    entry = ci.load_record(root).get(cart["folder"])
    return ci.make_room(root, cart, ci.plan(cart, "esp32s3", 2, free=free, entry=entry), free,
                        entry, ci.reads_parts(net))


def _updated(root, version=2):
    """The new copy whole on the shelf with everything the person had."""
    folder = Path(root) / "many.moy"
    assert (folder / "gba.esp32s3.elf").read_bytes()[:1] == bytes([version])
    assert (folder / "pmem.bin").read_bytes() == b"saves"
    assert (folder / "config.json").read_text() == '{"speed": 9}'
    assert (Path(root).parent / "apps/many/saves%2fgame.sav").read_bytes() == b"level 3"
    assert ci.load_record(root)["many.moy"]["version"] == version


def _stays(root):
    _updated(root, 1)
    stage = Path(root).parent / ci.STAGE_DIR
    assert not stage.exists() or not os.listdir(stage)


def test_an_update_with_no_room_beside_the_old_copy_takes_it_off_first(tmp_path):
    root, repo, cart, p = _tight(tmp_path)
    assert p["over"]
    net = PartNet(repo.routes())
    most, seen = [0], []

    def session(fn):
        out = fn()
        most[0] = max(most[0], _du(Path(root).parent))
        return out

    def ask(stage, ahead=False):
        seen.append((ahead, sorted(os.listdir(stage)), (Path(root) / "many.moy").exists()))
        return None
    job = ci.Install(cart, p, net, root, session, (), step_ms=0, ask=ask)
    while job.step():
        assert not (job.path or job.finished)
    assert job.error is None, job.detail
    assert job.took and job.path and job.done == job.total
    _updated(root)
    assert os.listdir(Path(root).parent / ci.STAGE_DIR) == []
    assert most[0] <= STORE
    # the new manifest alone first, asked about while the old copy stood
    assert [bool(s) for s in net.parts] == [True, False]
    assert seen[0] == (True, ["manifest.json"], True)
    assert seen[1][0] is False and seen[1][2] is False and len(seen) == 2


def test_an_update_cut_anywhere_with_the_old_copy_off_loses_nothing_of_the_person_s(tmp_path):
    """The power gone after every step, then a boot's scan and Get Carts'
    open: the old copy whole, the new one whole, or none with its saves kept,
    and the next Get or Update ends with everything there."""
    from runtime import moy_seed
    top = tmp_path / "at"
    top.mkdir()
    root, repo, cart, p = _tight(top)
    whole = {v: None for v in (1, 2)}
    n, ends, was = 0, set(), None
    while True:
        here = tmp_path / ("cut%d" % n)
        shutil.copytree(top, here)
        at = str(here / "moybyte" / "carts").replace("\\", "/")
        job = ci.Install(cart, dict(p), PartNet(repo.routes()), at, _session, (), step_ms=0)
        more = True
        for _ in range(n):
            more = more and job.step()
        del job                                             # the cut
        folder = Path(at) / "many.moy"
        moy_seed.settle_install(at)
        there = folder.exists()
        if there:
            v = folder.joinpath("gba.esp32s3.elf").read_bytes()[0]
            names = sorted(os.listdir(folder))
            assert whole[v] in (None, names), "half a cart after %d steps" % n
            whole[v] = names
            assert (folder / "pmem.bin").read_bytes() == b"saves"
        moy_seed.keep_record(at, os.listdir(at))
        ci.recover(at)
        moy_seed.keep_record(at, os.listdir(at))
        stage = os.listdir(Path(at).parent / ci.STAGE_DIR) if (Path(at).parent / ci.STAGE_DIR).exists() else []
        assert stage == ([] if there else ["many.moy.kept"]), n
        assert ("many.moy" in ci.load_record(at)) == there, n
        now = ci.cart_state(cart, p, ci.load_record(at).get("many.moy"), there,
                            json.loads((folder / "manifest.json").read_text()) if there else None)
        assert now in (("update", "installed") if there else ("get",)), n
        ends.add(now)
        if now != "installed":
            q = _over(at, cart, PartNet())
            assert q["over"] == there, n
            again = ci.Install(cart, q, PartNet(repo.routes()), at, _session, ())
            while again.step():
                pass
            assert again.error is None, (n, again.detail)
        _updated(at)
        assert os.listdir(Path(at).parent / ci.STAGE_DIR) == [], n
        shutil.rmtree(here)
        if not more:
            break
        n += 1
        assert n < 400
    assert ends == {"update", "get", "installed"} and n > 40


def _mine(folder, how):
    """A person's change to the cart at `folder`, as the console writes it."""
    f = str(folder).replace("\\", "/")

    def save(name, data):
        moy_journal.journal_base(f, [name])
        if data is None:
            (folder / name).unlink()
        else:
            (folder / name).write_text(data)
        moy_journal.journal_append(f, name, data)
    if how == "edited":                     # on a computer: no history knows
        (folder / "zz.txt").write_bytes(b"mine")
    elif how == "added":
        (folder / "more.txt").write_bytes(b"mine")
    elif how == "titled":
        save("manifest.json", json.dumps(dict(
            json.loads((folder / "manifest.json").read_text()), title="Mine")))
    elif how == "taken out":
        save("zz.txt", None)


@pytest.mark.parametrize("room", ["tight", "room"])
@pytest.mark.parametrize("how", ["edited", "added", "titled", "taken out"])
def test_a_copy_with_a_person_s_changes_stays_and_says_so(tmp_path, how, room):
    root, repo, cart, p = _tight(tmp_path)
    folder = Path(root) / "many.moy"
    _mine(folder, how)
    p["over"] = room == "tight"
    net = PartNet(repo.routes())
    job = ci.Install(cart, p, net, root, _session, ())
    while job.step():
        pass
    assert job.error == ci.CHANGED and not job.took
    assert net.opened == []
    _stays(root)


@pytest.mark.parametrize("room", ["tight", "room"])
@pytest.mark.parametrize("how", ["settings", "junior", "cover", "preview", "cut save", "damaged", "an old history"])
def test_a_copy_nobody_changed_still_updates(tmp_path, how, room):
    """Played, given settings in Config, opened in Junior, given its cover or
    its wallpaper's preview by the console, a save of it cut off, cut short by
    a bad card, or changed and put back."""
    root, repo, cart, p = _tight(tmp_path)
    folder = Path(root) / "many.moy"
    f = str(folder).replace("\\", "/")
    if how == "settings":
        moy_journal.journal_base(f, ["config.json"])
        (folder / "config.json").write_text('{"speed": 9}')
        moy_journal.journal_append(f, "config.json", '{"speed": 9}')
    elif how == "junior":
        assert moy_carts.set_editor(f, "junior")
        moy_carts.set_junior({"path": f}, moy_carts.junior_field())
    elif how == "cover":
        (folder / "cover.png").write_bytes(b"Level 1")
    elif how == "preview":
        from runtime.carts import moy_image
        moy_image.save_wallpaper_preview(f, 32, 24, 7, bytes(32 * 24))
        moy_image.save_picture_bake(f, 32, 24, 7, bytes(32 * 24))
        assert len(list((folder / "thumbs").iterdir())) == 2
    elif how == "cut save":
        (folder / "zz.txt.tmp").write_bytes(b"half")
    elif how == "damaged":
        (folder / "zz.txt").unlink()
    else:
        moy_journal.journal_base(f, ["zz.txt"])
        moy_journal.journal_append(f, "zz.txt", "mine")
        moy_journal.journal_append(f, "zz.txt", "last")
    p["over"] = room == "tight"
    job = ci.Install(cart, p, PartNet(repo.routes()), root, _session, ())
    while job.step():
        pass
    assert job.error is None, job.detail
    _updated(root)


def test_a_change_made_while_its_update_downloads_stays(tmp_path):
    root, repo, cart, p = _tight(tmp_path)
    folder = Path(root) / "many.moy"
    p["over"] = False
    job = ci.Install(cart, p, MemNet(repo.routes()), root, _session, (), step_ms=0)
    while job.done < job.total // 2:
        assert job.step()
    _mine(folder, "titled")
    while job.step():
        pass
    assert job.error == ci.CHANGED, job.detail
    _stays(root)


@pytest.mark.parametrize("changed", [False, True], ids=["played", "changed"])
@pytest.mark.parametrize("known", ["no record", "an older record"])
def test_a_seed_updates_unless_a_person_changed_it(tmp_path, known, changed):
    """A cart the image put there: the record knows nothing of it, or the
    copy before it, so the undo history says whose it is."""
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet", version=1)
    _install(_cart(repo, "jet"), root, MemNet(repo.routes()))
    if known == "no record":
        record = str(Path(root).parent / ci.RECORD_NAME)
        Path(record).unlink()
        Path(_bak_path(record)).unlink(missing_ok=True)
    folder = Path(root) / "jet.moy"
    f = str(folder).replace("\\", "/")
    man = json.loads((folder / "manifest.json").read_text())
    (folder / "manifest.json").write_text(json.dumps(dict(man, version=2)))
    (folder / "main.wasm").write_bytes(b"the image's")
    moy_journal.journal_base(f, ["config.json"])
    moy_journal.journal_append(f, "config.json", '{"speed": 9}')
    if changed:
        (folder / "notes.txt").write_text("mine")
        moy_journal.journal_append(f, "notes.txt", "mine")
    repo.add("jet", version=3)
    cart = dict(_cart(repo, "jet"), official=True)
    job = _install(cart, root, MemNet(repo.routes()))
    assert job.error == (ci.CHANGED if changed else None), job.detail
    assert ((folder / "main.wasm").read_bytes() == b"the image's") is changed


@pytest.mark.parametrize("why", ["no net", "gone", "other bytes", "no range", "refused", "no"])
def test_what_stops_an_update_before_the_download_leaves_the_old_copy(tmp_path, why):
    root, repo, cart, p = _tight(tmp_path)
    routes = repo.routes()
    url = next(u for u in routes if u.endswith("many-v2/many.moy.zip"))
    net = PartNet(routes)
    if why == "no net":
        net.up = False
    elif why == "gone":
        del net.routes[url]
    elif why == "other bytes":
        net.routes[url] = b"\0" * len(routes[url])
    elif why == "no range":
        net.stream = lambda u, w, start=0: PartNet._Stream(routes[u], 200)

    def ask(stage, ahead=False):
        assert ahead
        if why == "refused":
            raise ci.InstallError(ci.NOT_HERE, "a service")
        return ["It can: everything"] if why == "no" else None
    job = ci.Install(cart, p, net, root, _session, (), ask=ask)
    while job.step():
        if job.asking is not None:
            assert job.cancel()
    assert job.path is None and not job.took
    assert (job.error is None) == (why == "no")
    _stays(root)


def test_the_install_prompt_is_asked_once_and_ahead_of_the_taking(tmp_path):
    root, repo, cart, p = _tight(tmp_path)
    asked = []
    job = ci.Install(cart, p, PartNet(repo.routes()), root, _session, (), step_ms=0,
                     ask=lambda stage, ahead=False: ["It can: talk"])
    while job.step():
        if job.asking is not None:
            asked.append((Path(root) / "many.moy").exists())
            job.agree()
        if job.taking:
            assert job.cancel() is False            # it ends whole
    assert asked == [True] and job.path
    _updated(root)


def test_a_download_lost_once_the_old_copy_is_off_keeps_its_saves_for_the_next(tmp_path):
    root, repo, cart, p = _tight(tmp_path)
    net = PartNet(repo.routes())
    job = ci.Install(cart, p, net, root, _session, (), step_ms=0)
    while not job.took:
        assert job.step()
    net.up = False
    while job.step():
        pass
    assert job.error and job.path is None
    assert not (Path(root) / "many.moy").exists() and "many.moy" not in ci.load_record(root)
    assert os.listdir(Path(root).parent / ci.STAGE_DIR) == ["many.moy.kept"]
    p = _over(root, cart, net)
    assert not p["over"]
    assert _install(cart, root, PartNet(repo.routes())).path
    _updated(root)
    assert os.listdir(Path(root).parent / ci.STAGE_DIR) == []


def test_a_cart_put_back_another_way_takes_what_was_kept(tmp_path):
    """A built-in taken off and cut there is the boot's seed's to write again:
    the saves and the config kept for it go in, but never over newer saves."""
    from runtime import moy_seed
    for mine in (None, b"newer"):
        root, repo, cart, p = _tight(tmp_path / str(mine))
        job = ci.Install(cart, p, PartNet(repo.routes()), root, _session, (), step_ms=0)
        while job.taking or not job.took:
            job.step()
        moy_seed.settle_install(root)
        folder = Path(root) / "many.moy"
        folder.mkdir()
        (folder / "config.json").write_text('{"speed": 1}')
        if mine:
            (folder / "pmem.bin").write_bytes(mine)
        ci.recover(root)
        assert (folder / "pmem.bin").read_bytes() == (mine or b"saves")
        assert (folder / "config.json").read_text() == '{"speed": 9}'
        assert os.listdir(Path(root).parent / ci.STAGE_DIR) == []


def test_the_old_copy_goes_first_only_where_that_makes_the_room(tmp_path):
    root, repo, cart, p = _tight(tmp_path)
    entry = ci.load_record(root)["many.moy"]
    need = ci.need_bytes(p, 4096)
    held = ci.held_bytes(root + "/many.moy", 4096)

    def over(free, entry=entry, parts=True):
        return ci.make_room(root, cart, ci.plan(cart, "esp32s3", 2, entry=entry), free, entry,
                            parts)["over"]
    assert not over((need, 4096))                           # room for both
    assert over((need - 1, 4096))
    assert over((need - held + ci.SPARE, 4096))
    assert not over((need - held + ci.SPARE - 1, 4096))     # none even so
    assert not over((need - 1, 4096), entry=None)           # no copy this store installed
    assert not over((need - 1, 4096), parts=False)          # a transport that reads files whole
    assert not over(None)


def test_remove_takes_the_folder_its_record_and_what_it_wrote(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet")
    repo.add("doom")
    _install(_cart(repo, "jet"), root, MemNet(repo.routes()))
    _install(_cart(repo, "doom"), root, MemNet(repo.routes()))
    base = Path(root).parent / "apps"
    for cid in ("jet", "doom"):
        (base / cid).mkdir(parents=True)
        (base / cid / "options.cfg").write_bytes(b"x")

    class Keep:
        def __init__(self):
            self.said = []

        def record(self, text):
            self.said.append(("record",))

        def erased(self, cid, key):
            self.said.append(("erased", cid, key))
    keep = Keep()
    ci.remove(root, "jet.moy", keep)
    assert not (Path(root) / "jet.moy").exists()
    assert "jet.moy" not in ci.load_record(root)
    assert _state(repo, root, "jet") == "get"
    assert not (base / "jet").exists()
    assert (base / "doom" / "options.cfg").exists()       # another cart's stay
    assert keep.said == [("record",), ("erased", "jet", None)]


def test_the_record_a_remove_writes_is_what_json_dumps_writes(tmp_path):
    """The C makes the record without the cart (moy_shelf.h): byte for byte
    what record_text made of the record with the cart popped, the text the
    keeper is handed the same as the file."""
    root = _store(tmp_path)
    repo = Repo(BASE)
    for cid in ("jet", "doom", "zed"):
        repo.add(cid)
        _install(_cart(repo, cid), root, MemNet(repo.routes()))
    path = Path(root).parent / ci.RECORD_NAME
    rec = json.loads(path.read_text())["carts"]
    rec["doom.moy"]["name"] = "Doom été \"2\""     # an escape and non-ASCII
    path.write_text(ci.record_text(rec))
    want = dict(rec)
    want.pop("doom.moy")

    class Keep:
        said = []

        def record(self, text):
            self.said.append(text)
    ci.remove(root, "doom.moy", Keep())
    assert path.read_text() == ci.record_text(want) == Keep.said[0]
    ci.remove(root, "jet.moy")
    ci.remove(root, "zed.moy")
    assert path.read_text() == ci.record_text({})


def test_a_cart_the_record_does_not_hold_goes_and_the_record_stays(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet")
    _install(_cart(repo, "jet"), root, MemNet(repo.routes()))
    path = Path(root).parent / ci.RECORD_NAME
    before = path.read_bytes()
    mine = Path(root) / "mine.moy"
    mine.mkdir()
    (mine / "main.py").write_text("x")
    ci.remove(root, "mine.moy")
    assert not mine.exists() and path.read_bytes() == before
    with pytest.raises(OSError):
        ci.remove(root, "mine.moy")                       # no folder to rename


def test_the_record_reads_its_backup_when_the_file_is_torn(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet")
    _install(_cart(repo, "jet"), root, MemNet(repo.routes()))
    path = Path(root).parent / ci.RECORD_NAME
    good = path.read_text()
    path.write_text(good[:len(good) // 2])                # a publish cut short
    assert "jet.moy" in ci.load_record(root)
    assert path.read_text() == good                       # healed in place
    path.write_text('{"version": 1, "carts": []}')       # the wrong shape
    (Path(_bak_path(str(path)))).unlink()
    assert ci.load_record(root) == {}


def test_an_installed_cart_is_found_by_its_folder_or_its_id(tmp_path):
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet")
    _install(_cart(repo, "jet"), root, MemNet(repo.routes()))
    cid = ci.load_record(root)["jet.moy"]["id"]
    assert ci.find_installed(root, "jet.moy") == "jet.moy"
    assert ci.find_installed(root, cid) == "jet.moy"
    assert ci.find_installed(root, "nope") is None


def test_the_record_and_the_removal_are_the_c_shelf(tmp_path, monkeypatch):
    """cart_index keeps no reader of the record and no removal of its own:
    with native/moy_store/moy_shelf.h's calls taken away, none of them works."""
    root = _store(tmp_path)
    repo = Repo(BASE)
    repo.add("jet")
    _install(_cart(repo, "jet"), root, MemNet(repo.routes()))

    def gone(*_a):
        raise RuntimeError("the C shelf")
    for name in ("shelf_record", "shelf_without", "shelf_remove", "shelf_find"):
        monkeypatch.setattr(ci._shelf, name, gone)
    for call in (lambda: ci.load_record(root), lambda: ci.find_installed(root, "jet.moy"),
                 lambda: ci.remove(root, "jet.moy")):
        with pytest.raises(RuntimeError):
            call()
    assert (Path(root) / "jet.moy").exists()


def test_room_is_counted_in_the_stores_blocks():
    repo = Repo(BASE)
    repo.add("jet")
    p = ci.plan(_cart(repo, "jet"), "esp32s3", 2)
    n = len(p["files"])
    assert ci.need_bytes(p, 32768) >= n * 32768
    assert ci.need_bytes(p, 1) == p["store_bytes"] + 2


# -- THE TRANSPORTS ---------------------------------------------------------------

@pytest.fixture
def server():
    s = Server()
    yield s
    s.stop()


def test_the_host_transport_follows_a_redirect_to_the_release(tmp_path, server):
    from runtime.host_app import HostCartNet
    root = _store(tmp_path)
    repo = Repo(server.base + "/repo")
    repo.add("jet")
    server.serve(repo, "/repo")
    cart = _cart(repo, "jet")
    real = cart["assets"][0]["url"][len(server.base):]
    server.routes["/dl/jet.zip"] = ("redirect", real)
    cart["assets"][0]["url"] = server.base + "/dl/jet.zip"
    job = _install(cart, root, HostCartNet(timeout=5))
    assert job.error is None, job.detail


def test_the_host_transport_reports_a_missing_file_and_a_cut_body(tmp_path, server):
    from runtime.host_app import HostCartNet
    root = _store(tmp_path)
    repo = Repo(server.base + "/repo")
    repo.add("jet")
    server.serve(repo, "/repo")
    cart = _cart(repo, "jet")
    path = cart["assets"][0]["url"][len(server.base):]
    data = server.routes.pop(path)
    assert _install(cart, root, HostCartNet(timeout=5)).error == ci.UNREACHABLE
    server.routes[path] = ("cut", data, len(data) // 3)
    assert _install(cart, root, HostCartNet(timeout=5)).error == ci.STOPPED
    _untouched(root, "jet.moy")


def _board_net(wifi=None, dial=None):
    """The board's transport (device/cart_net.CartNet) over the kernel's
    client, the C run by runtime/host/net_binding.py."""
    from runtime import net_binding
    sys.modules["moy_net"] = net_binding
    sys.path.insert(0, str(ROOT / "device"))
    import cart_net
    return cart_net, cart_net.CartNet(wifi, dial)


def test_the_board_transport_follows_a_redirect_to_the_release(tmp_path, server):
    root = _store(tmp_path)
    repo = Repo(server.base + "/repo")
    repo.add("jet")
    server.serve(repo, "/repo")
    cart = _cart(repo, "jet")
    real = cart["assets"][0]["url"][len(server.base):]
    server.routes["/dl/jet.zip"] = ("redirect", real)
    cart["assets"][0]["url"] = server.base + "/dl/jet.zip"
    job = _install(cart, root, _board_net()[1])
    assert job.error is None, job.detail


def test_the_board_transport_reports_a_missing_file_and_a_cut_body(tmp_path, server):
    root = _store(tmp_path)
    repo = Repo(server.base + "/repo")
    repo.add("jet")
    server.serve(repo, "/repo")
    cart = _cart(repo, "jet")
    path = cart["assets"][0]["url"][len(server.base):]
    data = server.routes.pop(path)
    net = _board_net()[1]
    assert _install(cart, root, net).error == ci.UNREACHABLE
    server.routes[path] = ("cut", data, len(data) // 3)
    assert _install(cart, root, net).error == ci.STOPPED
    _untouched(root, "jet.moy")


def test_the_board_transport_says_when_its_internal_ram_is_spent(monkeypatch):
    """`out_of_memory` reads the internal DMA-capable heap -- where the TLS
    crypto's DMA and the radio's buffers come from -- against TLS_SRAM_MIN;
    a console that cannot report its heap is never called out of memory."""
    import types
    cart_net, _net = _board_net()
    asked = []
    regions = []

    def heap_info(caps):
        asked.append(caps)
        return regions
    monkeypatch.setitem(sys.modules, "esp32",
                        types.SimpleNamespace(idf_heap_info=heap_info))
    wifi = types.SimpleNamespace(driver_up=True)
    net = cart_net.CartNet(wifi=wifi)
    regions[:] = [(200000, cart_net.TLS_SRAM_MIN // 2, 1000, 0),
                  (8000, cart_net.TLS_SRAM_MIN // 2 - 1, 1000, 0)]
    assert net.out_of_memory() is True
    regions[:] = [(200000, cart_net.TLS_SRAM_MIN, 9000, 0)]
    assert net.out_of_memory() is False
    assert asked == [0x808, 0x808]
    # A radio whose driver has not come up this boot needs its own share too:
    # short of it, WiFi does not come up at all.
    wifi.driver_up = False
    assert net.out_of_memory() is True
    regions[:] = [(200000, cart_net.TLS_SRAM_MIN + cart_net.RADIO_SRAM, 9000, 0)]
    assert net.out_of_memory() is False
    monkeypatch.setitem(sys.modules, "esp32", None)
    assert net.out_of_memory() is False


# -- THE APP ---------------------------------------------------------------------

class _In:
    def __init__(self, *names):
        self.names = set(names)
        self.last_key = 0

    def steps(self, n):
        return int(bool(self.pressed(n)))

    def pressed(self, name):
        return name in self.names


def _shelves(tmp_path):
    """Two repositories behind an in-memory transport, named by indexes.json."""
    gpl = Repo("https://gpl.example/carts", "Test GPL carts")
    gpl.add("dm", name="Dungeon", spdx="GPL-2.0-or-later",
            external=[("game.wad", os.urandom(40000), "pkg/game.wad")])
    mit = Repo("https://mit.example/carts", "Test MIT carts")
    mit.add("jet", name="Jet Pot")
    mit.add("rock", name="Rock Run", runtime="lua", modules=())
    routes = gpl.routes()
    routes.update(mit.routes())
    return gpl, mit, MemNet(routes)


def _app_ws(tmp_path, net, indexes=None):
    from runtime import host_app
    carts = tmp_path / "carts"
    from ws_helpers import no_unlock_banner
    ws = no_unlock_banner(host_app.build_workstation(str(carts)))
    if indexes is not None:
        ci.save_sources(str(tmp_path / "carts"), indexes)
    ws.cart_net = net
    return ws, ws.app("getcarts")


def _frames(ws, app, n=40):
    for _ in range(n):
        ws.mark_dirty()
        ws.frame(1 / 30)
        # ...and the covers the shelf fetches once it shows.
        if app.phase not in ("checking", "licence_fetch", "connecting", "getting") \
                and not app._covers and not app._jobs and app._tail is None:
            ws.mark_dirty()
            ws.frame(1 / 30)
            return
    raise AssertionError("the app is still busy: %s" % app.phase)


def _box(app, verb, arg=None):
    """Where the last frame drew the button for verb `arg` ("btn"), or the
    desk's Check ("check"); None where it drew none (or a disabled one)."""
    from runtime.getcarts_app import vid
    return app.page_host().box(vid(arg) if verb == "btn" else "check")


def _tap_at(ws, app, x, y):
    app.handle_pointer(x, y, True)
    for _ in range(3):
        ws.mark_dirty()
        ws.frame(1 / 30)


def _tap(ws, app, verb, arg=None):
    """Tap the button the last draw drew for (verb, arg): draw == tap. The
    handheld's Check is its R key."""
    if verb == "check" and _box(app, verb) is None:
        _key(ws, app, ord("r"))
        return
    b = _box(app, verb, arg)
    assert b is not None, "nothing drawn for %r %r (focus %r)" % (verb, arg, app.engine.focus_key)
    _tap_at(ws, app, b[0] + b[2] // 2, b[1] + b[3] // 2)


def _key(ws, app, k):
    i = _In()
    i.last_key = i.typed = k
    app.handle_input(i)
    ws.mark_dirty()
    ws.frame(1 / 30)
    app.handle_input(_In())


def _open(ws, app):
    ws.spine.open_app(app)
    _frames(ws, app)


def test_with_no_way_to_fetch_the_app_says_so(tmp_path):
    ws, app = _app_ws(tmp_path, None)
    _open(ws, app)
    assert app.phase == "nonet"
    assert "carts" not in ws.leases.holders()


def test_the_app_lists_every_shelf_and_lets_the_radio_go(tmp_path):
    gpl, mit, net = _shelves(tmp_path)
    ws, app = _app_ws(tmp_path, net, [gpl.url("index.json"), mit.url("index.json")])
    _open(ws, app)
    assert app.phase == "list"
    assert [r["cart"]["name"] for r in app.rows] == ["Dungeon", "Jet Pot", "Rock Run"]
    assert [r["state"] for r in app.rows] == ["get", "get", "get"]
    assert "carts" not in ws.leases.holders() and ws.wifi.radio is False
    assert net.opened == [gpl.url("index.json"), mit.url("index.json")]


def test_get_installs_a_cart_onto_the_shelf(tmp_path):
    gpl, mit, net = _shelves(tmp_path)
    ws, app = _app_ws(tmp_path, net, [gpl.url("index.json"), mit.url("index.json")])
    _open(ws, app)
    app._tap_row(1)                               # Jet Pot
    ws.mark_dirty()
    ws.frame(1 / 30)
    assert app.phase == "cart"
    _tap(ws, app, "btn", "GET")
    held = []
    for _ in range(40):
        if app.phase == "getting" and not app.job.finished:
            held.append("carts" in ws.leases.holders())
        ws.mark_dirty()
        ws.frame(1 / 30)
        if app.phase == "done":
            break
    assert app.phase == "done", app.why
    assert held and all(held), "the radio was not held for the download"
    assert "carts" not in ws.leases.holders() and ws.wifi.radio is False
    assert any(str(c.get("path", "")).endswith("/jet.moy") for c in ws.carts.all)
    assert app.cur["state"] == "installed"
    _tap(ws, app, "btn", "PLAY")
    assert ws.cart is not None and str(ws.cart.get("path")).endswith("/jet.moy")


def test_a_cart_with_an_external_file_asks_first_and_no_is_no(tmp_path):
    gpl, mit, net = _shelves(tmp_path)
    ws, app = _app_ws(tmp_path, net, [gpl.url("index.json"), mit.url("index.json")])
    _open(ws, app)
    app._tap_row(0)                               # Dungeon
    ws.frame(1 / 30)
    _tap(ws, app, "btn", "GET")
    _frames(ws, app)
    assert app.phase == "licence"
    ws.mark_dirty()
    ws.frame(1 / 30)
    assert app.engine.focus_key == "no", "No must have the focus on a licence"
    assert "fun" in app.state().licence
    assert "carts" in ws.leases.holders()            # held through the reading
    app.handle_input(_In("a"))                    # A on the focused No
    ws.mark_dirty()
    ws.frame(1 / 30)
    assert app.phase == "cart" and app.toast[0] == "Not fetched"
    assert "carts" not in ws.leases.holders()
    assert not [u for u in net.opened if u.endswith(".zip") or u.endswith(".tar.gz")]
    assert not (tmp_path / "carts" / "dm.moy").exists()


def test_i_agree_fetches_the_external_file_with_the_cart(tmp_path):
    gpl, mit, net = _shelves(tmp_path)
    ws, app = _app_ws(tmp_path, net, [gpl.url("index.json"), mit.url("index.json")])
    _open(ws, app)
    app._tap_row(0)
    ws.frame(1 / 30)
    _tap(ws, app, "btn", "GET")
    _frames(ws, app)
    _tap(ws, app, "btn", "I AGREE")
    _frames(ws, app)
    assert app.phase == "done", app.why
    assert (tmp_path / "carts" / "dm.moy" / "game.wad").exists()


def _long_licence(repo, net, cid, path, n=40):
    """Give an external file's licence `n` lines -- the fixture's default
    ('for fun', two lines) never overflows the box, so a scroll test needs
    its own. Patches what the in-memory transport actually serves (`Repo.add`
    took its snapshot into `net.routes` before this runs), and keeps
    `repo.files`/the index in sync behind it."""
    entry = next(c for c in repo.carts if c["id"] == cid)
    ext = next(e for e in entry["external"] if e["path"] == path)
    text = "\n".join("Line %d of the licence." % i for i in range(n)).encode()
    ext["licence"]["size"] = len(text)
    ext["licence"]["sha256"] = sha(text)
    repo.files[ext["licence"]["url"]] = text
    repo.files["index.json"] = repo.index()
    net.routes[repo.url(ext["licence"]["url"])] = text
    net.routes[repo.url("index.json")] = repo.files["index.json"]


def _lic_open(ws, app):
    """Walk Dungeon's GET through to its licence screen."""
    app._tap_row(0)                               # Dungeon (the external file)
    ws.frame(1 / 30)
    _tap(ws, app, "btn", "GET")
    _frames(ws, app)
    assert app.phase == "licence"


def test_a_tap_on_the_licence_text_does_nothing(tmp_path):
    """The licence is a lines view the engine scrolls: a tap on it holds
    the keys there and answers nothing."""
    gpl, mit, net = _shelves(tmp_path)
    _long_licence(gpl, net, "dm", "game.wad")
    ws, app = _app_ws(tmp_path, net, [gpl.url("index.json"), mit.url("index.json")])
    _open(ws, app)
    _lic_open(ws, app)
    ws.mark_dirty()
    ws.frame(1 / 30)
    assert app.state().licence.startswith("Line 0 of the licence.")
    x, y, w, h = app.page_host().box("licence")
    _tap_at(ws, app, x + w // 2, y + h // 2)
    assert app.phase == "licence", "a tap on the text must not act like No"
    assert app.engine.focus_key == "licence", "a tap on the text holds the keys there"


def test_a_cart_that_will_not_fit_offers_no_get(tmp_path):
    gpl, mit, net = _shelves(tmp_path)
    ws, app = _app_ws(tmp_path, net, [gpl.url("index.json"), mit.url("index.json")])
    app._inst.free = lambda: (1000, 4096)
    _open(ws, app)
    app._tap_row(1)
    ws.mark_dirty()
    ws.frame(1 / 30)
    assert "Not enough room" in app.blocker(app.cur)
    assert _box(app, "btn", "GET") is None
    app.handle_input(_In("a"))
    assert app.phase == "cart" and app.job is None


def test_closing_mid_download_cancels_it_and_lets_the_radio_go(tmp_path):
    gpl, mit, net = _shelves(tmp_path)
    mit.add("jet", name="Jet Pot", extra={"big.bin": os.urandom(400000)})
    net.routes.update(mit.routes())
    ws, app = _app_ws(tmp_path, net, [mit.url("index.json")])
    _open(ws, app)
    app._tap_row(0)
    ws.frame(1 / 30)
    app.job = None
    app._press("GET")
    ws.mark_dirty()
    ws.frame(1 / 30)                              # CONNECTING shows
    ws.mark_dirty()
    ws.frame(1 / 30)                              # the job starts
    assert app.phase == "getting" and "carts" in ws.leases.holders()
    app.job.step_ms = 0
    job = app.job
    app.close()
    # The build is left to the next open's recover rather than deleted in the
    # close's one frame.
    assert job.dropping and job.path is None
    assert "carts" not in ws.leases.holders()
    assert not (tmp_path / "carts" / "jet.moy").exists()
    _open(ws, app)
    _untouched(str(tmp_path / "carts"), "jet.moy")


def test_open_finishes_what_install_held_a_store_op_a_frame(tmp_path):
    """What a cut or a closed app left in install/ goes at open as a sweep:
    one store op a frame, the shelf's check after it, and no key held -- a
    key meanwhile lands, and the frames go on with nothing forcing them."""
    gpl, mit, net = _shelves(tmp_path)
    ws, app = _app_ws(tmp_path, net, [mit.url("index.json")])
    stage = tmp_path / ci.STAGE_DIR
    stage.mkdir(exist_ok=True)
    (stage / "jet.moy").mkdir()
    for i in range(6):
        (stage / "jet.moy" / ("f%d" % i)).write_text("x")
    ops = [0]
    op = app._inst.op

    def counted(fn):
        ops[0] += 1
        return op(fn)
    app._inst.op = counted
    ws.spine.open_app(app)
    assert app._sweep is not None and app._tail is None
    frames = 0
    while app._sweep is not None and frames < 40:
        before = ops[0]
        ws.frame(1 / 30)
        assert ops[0] - before <= 1, "more than one store op in a frame"
        assert app.phase == "checking"
        frames += 1
    assert frames >= 8 and not (stage / "jet.moy").exists()
    for _ in range(40):
        if app.phase == "list":
            break
        ws.frame(1 / 30)
    assert app.phase == "list" and app.rows


def test_a_key_during_opens_sweep_lands(tmp_path):
    """B during open's sweep of install/ leaves the app (a first check has no
    shelf to stop to); what the sweep left is the next open's to finish."""
    gpl, mit, net = _shelves(tmp_path)
    ws, app = _app_ws(tmp_path, net, [mit.url("index.json")])
    stage = tmp_path / ci.STAGE_DIR
    stage.mkdir(exist_ok=True)
    (stage / "jet.moy").mkdir()
    for i in range(6):
        (stage / "jet.moy" / ("f%d" % i)).write_text("x")
    ws.spine.open_app(app)
    ws.mark_dirty()
    ws.frame(1 / 30)
    assert app._sweep is not None and app.phase == "checking"
    ws.input_policy.back()                        # the first check left, mid-sweep
    assert ws.surface_of(ws.wm.input_kind()) is not app
    ws.spine.open_app(app)
    for _ in range(40):
        if app._sweep is None:
            break
        ws.frame(1 / 30)
    assert app._sweep is None and not (stage / "jet.moy").exists()


def test_open_with_install_empty_sweeps_nothing(tmp_path):
    gpl, mit, net = _shelves(tmp_path)
    ws, app = _app_ws(tmp_path, net, [mit.url("index.json")])
    (tmp_path / ci.STAGE_DIR).mkdir(exist_ok=True)
    ws.spine.open_app(app)
    assert app._sweep is None and app._tail is None


def test_remove_asks_first(tmp_path, monkeypatch):
    """...and Get Carts' Get and Remove step pkg's own `landed` and
    `removed`, a frame a step, holding every key meanwhile."""
    from runtime import pkg
    stepped = []
    for name in ("landed", "removed"):
        def wrap(*a, _fn=getattr(pkg, name), _name=name):
            for _ in _fn(*a):
                stepped.append(_name)
                assert app._tail is not None and app.handle_input(_In("b"))
                yield
        monkeypatch.setattr(pkg, name, wrap)
    gpl, mit, net = _shelves(tmp_path)
    ws, app = _app_ws(tmp_path, net, [mit.url("index.json")])
    _open(ws, app)
    app._tap_row(0)
    ws.frame(1 / 30)
    app._press("GET")
    _frames(ws, app)
    app.back()
    app._tap_row(0)
    ws.mark_dirty()
    ws.frame(1 / 30)
    _tap(ws, app, "btn", "REMOVE")
    ws.mark_dirty()
    ws.frame(1 / 30)                              # the dialog's first frame
    assert app.asking and (tmp_path / "carts" / "jet.moy").exists()
    assert app.engine.focus_key == "Cancel", "the dialog opens on its safe button"
    app.handle_input(_In("b"))                    # Esc: the dialog closes
    ws.mark_dirty()
    ws.frame(1 / 30)
    assert not app.asking and app.phase == "cart"
    _tap(ws, app, "btn", "REMOVE")
    b = app.page_host().box("Remove")                     # the dialog's
    _tap_at(ws, app, b[0] + b[2] // 2, b[1] + b[3] // 2)
    _frames(ws, app)                          # the removal, a store op a frame
    assert app.phase == "list" and not (tmp_path / "carts" / "jet.moy").exists()
    assert app.rows[0]["state"] == "get"
    assert not any(str(c.get("path", "")).endswith("/jet.moy") for c in ws.carts.all)
    assert stepped.count("landed") >= 2 and stepped.count("removed") >= 5, stepped


def test_a_cart_too_big_to_run_is_refused_before_its_download(tmp_path):
    """The Player's own check -- the engine's footprint for the index's
    `memory` and this console's module, against what the engine reports free
    -- asked on the CART screen, so a console never downloads a cart it would
    refuse to load. On the host the limit is moy_wasm.MEMORY_LIMIT."""
    from runtime import moy_wasm
    gpl, mit, net = _shelves(tmp_path)
    big = moy_wasm.MEMORY_LIMIT // 65536 + 1
    mit.add("huge", name="Huge Game")
    mit.carts[-1]["memory"] = big
    mit.files["index.json"] = mit.index()
    net.routes.update(mit.routes())
    ws, app = _app_ws(tmp_path, net, [mit.url("index.json")])
    if "wasm" not in ws.runtimes:
        pytest.skip("no host wasm runtime")
    _open(ws, app)
    row = next(r for r in app.rows if r["cart"]["id"] == "huge")
    assert row["fit"].startswith("It needs ") and "of memory to run" in row["fit"]
    small = next(r for r in app.rows if r["cart"]["id"] == "jet")
    assert small["fit"] is None
    app._tap_row(app.rows.index(row))
    ws.mark_dirty()
    ws.frame(1 / 30)
    assert app.blocker(app.cur) == row["fit"]
    assert _box(app, "btn", "GET") is None
    app.handle_input(_In("a"))
    assert app.phase == "cart" and app.job is None
    assert not [u for u in net.opened if u.endswith(".zip")]


def test_doom_is_refused_where_the_engine_has_too_little_free(tmp_path):
    """Doom from the live index against a console reporting the S3s' 3 MB
    cart-runtime reserve free, by the engine's own AOT arithmetic: refused
    with the notice the Player gives, before anything is fetched."""
    from runtime import wasm_binding
    if not wasm_binding.HostWasmRun.available():
        pytest.skip("no host wasm binding")

    class S3Engine:
        def footprint_of(self, pages, module_len, interp):
            of = wasm_binding.interp_footprint if interp else wasm_binding.footprint
            return of(int(pages) * 65536, int(module_len))

        def memory_of(self, pages, module_len, interp):
            return 3 * 1048576, 3 * 1048576
    net = MemNet({INDEX_URL: snapshot("index.json")})
    ws, app = _app_ws(tmp_path, net, [INDEX_URL])
    ws.runtimes["wasm"] = S3Engine()
    app._inst.chip = lambda: ("esp32s3", "2")
    _open(ws, app)
    doom = next(r for r in app.rows if r["cart"]["id"] == "doom")
    assert doom["plan"]["module"] == "main.esp32s3.f2.aot"
    assert doom["fit"] == "It needs more memory to run than this console can give it."
    # The index and the covers it names; nothing of Doom's was fetched.
    assert [u for u in net.opened if not u.endswith("/cover.png")] == [INDEX_URL]


def test_the_archive_goes_to_a_file_where_memory_is_short(tmp_path):
    gpl, mit, net = _shelves(tmp_path)
    ws, app = _app_ws(tmp_path, net, [gpl.url("index.json")])
    _open(ws, app)
    app._inst.memory = lambda: (65536, 65536)
    app._tap_row(0)
    ws.frame(1 / 30)
    app._press("GET")
    _frames(ws, app)
    app._press("I AGREE")
    ws.mark_dirty()
    ws.frame(1 / 30)
    ws.mark_dirty()
    ws.frame(1 / 30)
    assert app.job is not None and app.job.archive == "store"
    _frames(ws, app)
    assert app.phase == "done", app.why
    assert (tmp_path / "carts" / "dm.moy" / "game.wad").exists()
    assert os.listdir(tmp_path / ci.STAGE_DIR) == []


def _press_key(ws, app, name):
    app.handle_input(_In(name))
    for _ in range(2):
        ws.mark_dirty()
        ws.frame(1 / 30)


def test_buttons_walk_the_screens_without_a_finger(tmp_path):
    gpl, mit, net = _shelves(tmp_path)
    ws, app = _app_ws(tmp_path, net, [mit.url("index.json")])
    _open(ws, app)
    assert app.engine.focus_key == app._card_id(app.rows[0])     # the shelf opens on its first card
    _press_key(ws, app, "right")
    assert app.engine.focus_key == app._card_id(app.rows[1])
    _press_key(ws, app, "a")
    assert app.phase == "cart" and app.cur["cart"]["name"] == "Rock Run"
    app.handle_input(_In("b"))
    ws.mark_dirty()
    ws.frame(1 / 30)
    assert app.phase == "list"
    assert app.engine.focus_key == app._card_id(app.rows[1]), "back lands on the card it left"
    _press_key(ws, app, "left")
    _press_key(ws, app, "a")                      # Jet Pot
    assert app.engine.focus_key == "get", "the page opens on the verb that goes on"
    _press_key(ws, app, "a")                      # Get
    assert app.phase in ("connecting", "getting")
    _frames(ws, app)
    assert app.phase == "done"
    ws.mark_dirty()
    ws.frame(1 / 30)
    assert app.toast[0] == "Jet Pot is on your shelf"
    assert app.engine.focus_key == "play", "a cart on the shelf opens on Play"
    app.handle_input(_In("b"))
    assert app.phase == "list"


def test_b_stops_a_check_and_lets_the_radio_go(tmp_path):
    """B on a first check, which has no shelf under it, leaves the app; on a
    check from the shelf it stops the check and shows the shelf. Either way
    the radio goes."""
    gpl, mit, net = _shelves(tmp_path)
    ws, app = _app_ws(tmp_path, net, [gpl.url("index.json"), mit.url("index.json")])
    ws.spine.open_app(app)
    for _ in range(3):
        ws.mark_dirty()
        ws.frame(1 / 30)
    assert app.phase == "checking" and "carts" in ws.leases.holders()
    ws.input_policy.back()
    assert ws.surface_of(ws.wm.input_kind()) is not app
    assert "carts" not in ws.leases.holders()
    _open(ws, app)
    assert app.phase == "list" and app.rows
    app._check()
    for _ in range(2):
        ws.mark_dirty()
        ws.frame(1 / 30)
    assert app.phase == "checking" and "carts" in ws.leases.holders()
    app.handle_input(_In("b"))
    assert app.phase == "list" and app.toast[0] == "Stopped" and app.rows
    assert "carts" not in ws.leases.holders()


def test_an_unreachable_shelf_offers_to_try_again(tmp_path):
    gpl, mit, net = _shelves(tmp_path)
    ws, app = _app_ws(tmp_path, net, ["https://nowhere.example/index.json"])
    _open(ws, app)
    assert app.phase == "unreached"
    assert "carts" not in ws.leases.holders()
    net.up = False
    _tap(ws, app, "btn", "TRY AGAIN")
    _frames(ws, app)
    assert app.phase == "nowifi"
    assert "carts" not in ws.leases.holders()


def test_a_shelf_out_of_reach_for_memory_says_to_restart(tmp_path):
    """Every index failed and the console said it had no memory for the
    connection: the screen names that and the restart, never SHELF AWAY."""
    gpl, mit, _net = _shelves(tmp_path)
    net = _Starved(gpl.routes(), starved=True, cut=True)
    ws, app = _app_ws(tmp_path, net, [gpl.url("index.json")])
    _open(ws, app)
    assert app.phase == "nomemory"
    icon, title, lines = app._empty_words()
    assert title == "Can't download now" and " ".join(lines) == ci.NET_MEMORY
    assert "Restart the console" in ci.NET_MEMORY
    assert "carts" not in ws.leases.holders()
    net.starved = False
    _tap(ws, app, "btn", "TRY AGAIN")
    _frames(ws, app)
    assert app.phase == "unreached"


class _NoRadio(MemNet):
    """A radio that will not come up, and whose console may be out of the
    memory that takes."""

    def __init__(self, starved):
        MemNet.__init__(self, {})
        self.up = False
        self.starved = starved

    def out_of_memory(self):
        return self.starved


@pytest.mark.parametrize("starved,phase", [(True, "nomemory"), (False, "nowifi")])
def test_a_radio_that_cannot_come_up_for_memory_says_to_restart(tmp_path, starved,
                                                               phase):
    """The radio's driver takes its receive buffers from the same internal
    RAM a download needs; a console that spent it cannot bring WiFi up, and
    that is not a network to join."""
    ws, app = _app_ws(tmp_path, _NoRadio(starved), ["https://x.example/i.json"])
    _open(ws, app)
    assert app.phase == phase
    assert "carts" not in ws.leases.holders()


def test_an_install_out_of_memory_says_to_restart(tmp_path):
    gpl, mit, net = _shelves(tmp_path)
    ws, app = _app_ws(tmp_path, net, [mit.url("index.json")])
    _open(ws, app)
    starved = _Starved(net.routes, cut=True)
    ws.cart_net = starved
    i = [r["cart"]["name"] for r in app.rows].index("Jet Pot")
    app._tap_row(i)
    ws.frame(1 / 30)
    app._press("GET")
    _frames(ws, app, n=400)
    assert app.phase == "failed"
    icon, title, lines = app._empty_words()
    n = lines.index("Nothing changed.")
    assert title == "Can't get this cart" and " ".join(lines[:n]) == ci.NET_MEMORY
    # the cause exact under the kid's words, for a parent or the shelf's author
    assert " ".join(lines[n + 1:]).startswith("Details: ") and app.why_detail
    assert "carts" not in ws.leases.holders()


def test_the_app_draws_at_every_shell_size(tmp_path):
    """The handheld, the Guition S3's landscape glass, and the windowed desk:
    every screen draws with nothing escaping its rect."""
    from runtime import host_app
    for kw in ({}, {"sys_size": (480, 320), "panel_diagonal_in": 3.5},
               {"sys_size": (1024, 600), "font_scale": 1, "windowed": True}):
        gpl, mit, net = _shelves(tmp_path)
        d = tmp_path / ("s%d" % len(kw))
        d.mkdir()
        ws = host_app.build_workstation(str(d / "carts"), **kw)
        ci.save_sources(str(d / "carts"), [gpl.url("index.json"), mit.url("index.json")])
        ws.cart_net = net
        app = ws.app("getcarts")
        _open(ws, app)
        app._tap_row(0)
        ws.frame(1 / 30)
        _tap(ws, app, "btn", "GET")
        _frames(ws, app)
        assert app.phase == "licence"
        ws.mark_dirty()
        ws.frame(1 / 30)
        for name in ("no", "agree"):
            rect = app.page_host().box(name)
            assert rect is not None, name
            assert rect[0] >= 0 and rect[1] >= 0
            assert rect[0] + rect[2] <= ws.sys_canvas.w
            assert rect[1] + rect[3] <= ws.sys_canvas.h


def _covered_shelf(rock_cover=None, unlisted=None):
    """One repository: Jet Pot with a real RGB cover, Rock Run with
    `rock_cover` as (index's bytes, served bytes or None for a missing file),
    Dungeon with none. `unlisted` is a cover.png Rock Run's release carries
    and its index does not name."""
    jet = (_VECTORS / "rgb_filters_mixed.png").read_bytes()
    repo = Repo("https://mit.example/carts", "Test MIT carts")
    repo.add("jet", name="Jet Pot", cover=jet)
    repo.add("dm", name="Dungeon")
    if rock_cover is None:
        repo.add("rock", name="Rock Run", runtime="lua", modules=(),
                 extra=None if unlisted is None else {"cover.png": unlisted})
    else:
        listed, served = rock_cover
        repo.add("rock", name="Rock Run", runtime="lua", modules=(), cover=listed)
        if served is None:
            del repo.files["carts/rock/cover.png"]
        else:
            repo.files["carts/rock/cover.png"] = served
    return repo, jet, MemNet(repo.routes())


def _canvas_rows(cv, rect):
    """The canvas's bytes under `rect` (surface-local), row by row."""
    x, y, w, h = rect
    out = []
    for yy in range(y, y + h):
        o = 2 * ((yy + cv._oy) * cv._stride + x + cv._ox)
        out.append(bytes(cv._buf[o:o + 2 * w]))
    return out


def test_the_cards_show_the_covers_the_indexes_name(tmp_path):
    """CHECKING fetches each cover an index names while it holds the radio,
    checks it, and hands its bytes to the engine as the app's own picture
    (`ui.pictures`), which a card names."""
    from runtime import uitree as ui
    repo, jet, net = _covered_shelf()
    ws, app = _app_ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    assert app.phase == "list"
    assert repo.url("carts/jet/cover.png") in net.opened
    assert "carts" not in ws.leases.holders() and ws.wifi.radio is False
    assert app.thumbs[sha(jet)] is True
    assert ui.pictures.source(app.engine, "cover:" + sha(jet)) == ("bytes", jet)


def test_a_card_and_its_page_draw_the_cover(tmp_path):
    """The card of a cart whose cover came names it (`image=` its own
    picture), and so does the cart's page: both draw the cover where a cart
    with none draws its genre's icon."""
    from runtime import uitree as ui
    jet = (_VECTORS / "rgb_filters_mixed.png").read_bytes()
    views = {}
    for name, cover in (("covered", jet), ("bare", None)):
        repo = Repo("https://mit.example/carts", "Test MIT carts")
        repo.add("jet", name="Jet Pot", cover=cover)
        d = tmp_path / name
        d.mkdir()
        ws, app = _app_ws(d, MemNet(repo.routes()), [repo.url("index.json")])
        _open(ws, app)
        assert app.phase == "list"
        row, = app.models["carts"]
        assert row["pic"] == (ui.image.own("cover:" + sha(jet)) if cover else None)
        box = app.page_host().box(app._card_id(app.rows[0]))
        card = _canvas_rows(ws.sys_canvas, box)
        _tap_at(ws, app, box[0] + box[2] // 2, box[1] + box[3] // 2)
        assert app.phase == "cart"
        views[name] = (card, _canvas_rows(ws.sys_canvas, (0, 0, ws.sys_canvas.w, ws.sys_canvas.h)))
    assert views["covered"][0] != views["bare"][0]
    assert views["covered"][1] != views["bare"][1]


@pytest.mark.parametrize("fault", ["wrong bytes", "missing", "not a cover"])
def test_a_cover_that_does_not_come_leaves_the_card_as_it_is(tmp_path, fault):
    """A cover whose file is missing, comes back other than its index says,
    or is not a cover (SPEC.md 3.6) draws the card exactly as a cart whose
    index names no cover: its genre's icon on a tinted tile."""
    good = (_VECTORS / "rgb_filter2.png").read_bytes()
    big = (_VECTORS / "size_512x512.png").read_bytes()
    rock = {"wrong bytes": (good, good[:-1] + b"\0"), "missing": (good, None),
            "not a cover": (big, big)}[fault]
    views = []
    for name, cover in (("plain", None), (fault, rock)):
        repo, _jet, net = _covered_shelf(cover, unlisted=rock[0])
        d = tmp_path / name.replace(" ", "_")
        d.mkdir()
        ws, app = _app_ws(d, net, [repo.url("index.json")])
        _open(ws, app)
        assert app.phase == "list"
        assert "carts" not in ws.leases.holders()
        i = [row["cart"]["name"] for row in app.rows].index("Rock Run")
        assert ("cover" in app.rows[i]["cart"]) == (cover is not None)
        views.append(_canvas_rows(ws.sys_canvas, app.page_host().box(app._card_id(app.rows[i]))))
    assert views[0] == views[1]


def test_the_shelf_shows_before_its_covers_come(tmp_path):
    """The shelf is up the frame its index is read, each card that has a
    cover coming showing the "on its way" picture; the covers follow under
    the radio's lease, which goes once the last has landed."""
    from runtime import uitree as ui
    from runtime.getcarts_app import WAIT
    rock = (_VECTORS / "rgb_filter2.png").read_bytes()
    repo, _jet, net = _covered_shelf((rock, rock))
    ws, app = _app_ws(tmp_path, net, [repo.url("index.json")])
    ws.spine.open_app(app)
    for _ in range(40):
        ws.mark_dirty()
        ws.frame(1 / 30)
        if app.phase != "checking":
            break
    assert app.phase == "list"
    assert len(app._covers) == 2 and "carts" in ws.leases.holders()
    assert not any(app.thumbs.values())
    pics = {r["name"]: r["pic"] for r in app.models["carts"]}
    assert pics == {"Jet Pot": ui.image.own(WAIT), "Rock Run": ui.image.own(WAIT), "Dungeon": None}
    _frames(ws, app)
    assert not app._covers and "carts" not in ws.leases.holders()
    assert sum(1 for v in app.thumbs.values() if v) == 2


def test_a_second_check_fetches_only_the_covers_it_has_not_drawn(tmp_path):
    repo, jet, net = _covered_shelf()
    ws, app = _app_ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    _tap(ws, app, "check")
    _frames(ws, app)
    assert app.phase == "list"
    assert net.opened.count(repo.url("carts/jet/cover.png")) == 1
    assert net.opened.count(repo.url("index.json")) == 2


def test_the_covers_come_in_the_shelf_s_order(tmp_path):
    """The covers come top card first, the shelf's order (its names'), not
    the index's."""
    names = ("rgb_filter0.png", "rgb_filter1.png", "rgb_filter2.png", "rgb_filter3.png")
    repo = Repo("https://mit.example/carts", "Test MIT carts")
    for i, (n, title) in enumerate(zip(names, ("Delta", "Alpha", "Charlie", "Bravo"))):
        repo.add("c%d" % i, name=title, cover=(_VECTORS / n).read_bytes())
    net = MemNet(repo.routes())
    ws, app = _app_ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    got = [u for u in net.opened if u.endswith("/cover.png")]
    want = [repo.url("carts/%s/cover.png" % c) for c in ("c1", "c3", "c2", "c0")]
    assert [r["cart"]["name"] for r in app.rows] == ["Alpha", "Bravo", "Charlie", "Delta"]
    assert got == want


def test_the_cards_in_view_get_their_covers_first(tmp_path):
    """A card the shelf shows (`cells_tile`) has its cover fetched before
    the cards above it that are scrolled out of view."""
    names = ("rgb_filter0.png", "rgb_filter1.png", "rgb_filter2.png", "rgb_filter3.png")
    repo = Repo("https://mit.example/carts", "Test MIT carts")
    for i, (n, title) in enumerate(zip(names, ("Alpha", "Bravo", "Charlie", "Delta"))):
        repo.add("c%d" % i, name=title, cover=(_VECTORS / n).read_bytes())
    net = MemNet(repo.routes())
    ws, app = _app_ws(tmp_path, net, [repo.url("index.json")])
    app.engine.cells_tile = lambda i, out: i >= 2
    _open(ws, app)
    got = [u for u in net.opened if u.endswith("/cover.png")]
    assert got == [repo.url("carts/%s/cover.png" % c) for c in ("c2", "c3", "c0", "c1")]


def test_a_reopen_fetches_no_cover_again(tmp_path):
    """A cover fetched once is the engine's for the boot: the app closed and
    opened again draws it with no fetch."""
    repo, jet, net = _covered_shelf()
    ws, app = _app_ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    app.close()
    _open(ws, app)
    assert net.opened.count(repo.url("carts/jet/cover.png")) == 1
    assert app.thumbs[sha(jet)] is True


def test_a_cart_on_the_console_shows_its_copy_s_cover_with_no_fetch(tmp_path):
    """A cart the console holds names its copy's cover (`image.cart`), which
    the engine draws from the shell's cover cache: no fetch, no decode of
    its own."""
    from runtime import uitree as ui
    repo, jet, net = _covered_shelf()
    ws, app = _app_ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    app._tap_row([row["cart"]["name"] for row in app.rows].index("Jet Pot"))
    ws.mark_dirty()
    ws.frame(1 / 30)
    _tap(ws, app, "btn", "GET")
    _frames(ws, app)
    assert app.phase == "done", app.why
    net2 = MemNet(repo.routes())
    ws2, app2 = _app_ws(tmp_path, net2, [repo.url("index.json")])
    _open(ws2, app2)
    (cart,) = [c for c in ws2.carts.all if str(c.get("path", "")).endswith("/jet.moy")]
    assert repo.url("carts/jet/cover.png") not in net2.opened
    pics = {r["name"]: r["pic"] for r in app2.models["carts"]}
    assert pics["Jet Pot"] == ui.image.cart(cart["path"])
    _frames(ws2, app2)
    lent = {k: img for k, img in app2.engine.pics.carts.items() if k[0] == str(pics["Jet Pot"])}
    assert lent and all(img is ws2.covers.cover_for(cart, 1 if img.w > 64 else 2) for img in lent.values())
    # lent, never copied: the engine holds the cache's picture and counts none of it
    assert all(app2.engine.pics.held(*k)[2] == 0 for k in lent)


def test_an_installed_cart_brings_its_cover_to_the_shelf(tmp_path):
    from runtime import moy_carts
    repo, jet, net = _covered_shelf()
    ws, app = _app_ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    app._tap_row([row["cart"]["name"] for row in app.rows].index("Jet Pot"))
    ws.mark_dirty()
    ws.frame(1 / 30)
    _tap(ws, app, "btn", "GET")
    _frames(ws, app)
    assert app.phase == "done", app.why
    (cart,) = [c for c in ws.carts.all if str(c.get("path", "")).endswith("/jet.moy")]
    assert moy_carts.load_cover(cart["path"]) == jet


# -- the MicroPython lane ------------------------------------------------------------

_MP_SCRIPT = r'''
import sys, os, json
sys.path.insert(0, %(runtime)r)
import cart_index as ci
files = json.load(open(%(map)r))
class R:
    def __init__(s, path):
        s.f = open(path, "rb"); s.status = 200; s.length = os.stat(path)[6]
    def readinto(s, mv): return s.f.readinto(mv)
    def close(s): s.f.close()
class Net:
    def open(s, url): return R(files[url])
idx = open(%(index)r, "rb").read()
carts = ci.parse_index(idx, %(index_url)r)
root = %(root)r
for c in carts:
    p = ci.plan(c, "esp32p4", "2")
    job = ci.Install(c, p, Net(), root, lambda fn: fn(),
                     [e["path"] for e in p["external"]], step_ms=20, archive=%(archive)r)
    while job.step():
        pass
    print(c["id"], job.error, job.detail if job.error else "",
          sorted(os.listdir(root + "/" + c["folder"])) if job.path else "-")
rec = ci.load_record(root)
print("record", sorted(rec))
bad = dict(carts[0])
bad["folder"] = "bad.moy"
bad["external"] = []
asset = dict(bad["assets"][0])
asset["sha256"] = "0" * 64
bad["assets"] = [asset]
job = ci.Install(bad, ci.plan(bad, "esp32p4", "2"), Net(), root, lambda fn: fn(), (),
                 step_ms=20, archive=%(archive)r)
while job.step():
    pass
print("refused", job.error == ci.MISMATCH, "bad.moy" in os.listdir(root))
ci.remove(root, "jet.moy")
print("removed", ci.find_installed(root, "jet"), sorted(ci.load_record(root)),
      "jet.moy" in os.listdir(root))
'''


@pytest.mark.parametrize("archive", ["ram", "store"])
def test_the_installer_runs_under_micropython(tmp_path, archive):
    from unix_mp import require_unix_mp, runtime_tree
    exe = require_unix_mp(why="the deflate half of cart_index only exists there")
    repo = Repo("https://mp.example/carts")
    wad = os.urandom(90000)
    repo.add("dm", external=[("game.wad", wad, "pkg/game.wad")])
    repo.add("jet", extra={"big.bin": os.urandom(150000)})
    # From its mirror, bare: its archive is not on this transport at all.
    repo.add("wm", external=[("level.wad", wad, "pkg/level.wad", True)])
    routes = repo.routes()
    del routes[repo.carts[-1]["external"][0]["archive"]["urls"][0]]
    data = tmp_path / "data"
    data.mkdir()
    url_map = {}
    for i, (url, blob) in enumerate(routes.items()):
        p = data / ("f%d" % i)
        p.write_bytes(blob)
        url_map[url] = str(p)
    (tmp_path / "map.json").write_text(json.dumps(url_map))
    root = _store(tmp_path)
    script = tmp_path / "run.py"
    script.write_text(_MP_SCRIPT % {
        "runtime": runtime_tree(), "map": str(tmp_path / "map.json"),
        "index": url_map[repo.url("index.json")], "index_url": repo.url("index.json"),
        "root": root, "archive": archive})
    out = subprocess.run([exe, "-X", "heapsize=4M", str(script)], capture_output=True,
                         text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    lines = [ln for ln in out.stdout.splitlines() if not ln.startswith("Moybyte")]
    assert "dm None" in lines[0] and "game.wad" in lines[0], out.stdout
    assert "main.esp32p4.f2.aot" in lines[1] and "esp32s3" not in lines[1], out.stdout
    assert "wm None" in lines[2] and "level.wad" in lines[2], out.stdout
    assert lines[3] == "record ['dm.moy', 'jet.moy', 'wm.moy']"
    # an InstallError raised and caught on MicroPython, which has no
    # Exception.__init__ for a subclass to call
    assert lines[4] == "refused True False", out.stdout
    assert lines[5] == "removed None ['dm.moy', 'wm.moy'] False", out.stdout
    assert (Path(root) / "dm.moy" / "game.wad").read_bytes() == wad
    assert (Path(root) / "wm.moy" / "level.wad").read_bytes() == wad
    assert os.listdir(Path(root).parent / ci.STAGE_DIR) == []


def _theme_shelf():
    """A repository carrying the fixture theme package, `dusk.moy`."""
    folder = ROOT / "tests" / "fixtures" / "themes" / "dusk.moy"
    files = dict((p.name, p.read_bytes()) for p in sorted(folder.iterdir()))
    repo = Repo("https://themes.example/carts", "Test themes")
    repo.add("dusk", name="Dusk", runtime="theme", files=files)
    return repo, MemNet(repo.routes())


def test_a_theme_package_installs_as_a_cart_and_its_verb_is_use(tmp_path):
    """docs/history/theming_2026-09.md §9 phase 6 step 2: GET, then USE and REMOVE;
    removing the active theme falls back to the default seed."""
    import moy_ui
    from runtime import chrome
    repo, net = _theme_shelf()
    ws, app = _app_ws(tmp_path, net, [repo.url("index.json")])
    try:
        _open(ws, app)
        assert [r["runs"] for r in app.rows] == [True]
        app._tap_row(0)
        ws.frame(1 / 30)
        assert app._current_verbs() == ("GET",)
        app._press("GET")
        _frames(ws, app)
        assert app.phase == "done" and app._current_verbs() == ("REMOVE", "USE")
        assert "dusk" in ws.look.theme_names()
        assert not [c for c in ws.home.launcher_items(ws.carts.all, "games")
                    if c.get("type") == "theme"]
        app.back()
        app._tap_row(0)
        ws.mark_dirty()
        ws.frame(1 / 30)
        assert app._current_verbs() == ("REMOVE", "USE")
        _tap(ws, app, "btn", "USE")
        assert ws.look.theme_name == "dusk" and moy_ui.theme_installed() == "dusk"
        _tap(ws, app, "btn", "REMOVE")
        b = app.page_host().box("Remove")                 # the dialog's
        _tap_at(ws, app, b[0] + b[2] // 2, b[1] + b[3] // 2)
        _frames(ws, app)                          # the removal, a store op a frame
        assert not (tmp_path / "carts" / "dusk.moy").exists()
        assert ws.look.theme_name == chrome.DEFAULT_THEME
        assert ws.system.get("theme") == chrome.DEFAULT_THEME
        assert "dusk" not in ws.look.theme_names()
    finally:
        moy_ui.theme_uninstall()
        chrome.adopt_packages((), None)
