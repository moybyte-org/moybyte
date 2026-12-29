"""Serving the web console from the board (moycore plan 3.4, the pull half).

The server is the kernel's (native/moy_net/moy_webhost.c), run here through
the same C over ctypes; `device/moy_webhost.py` is the Settings contract over
it and the routes the VM answers. The bet this slice makes is that the page
needs NO change to read a board: it boots with `fetch("carts.json")` -- a
relative url -- so a page served from the console fetches the console's
store. That bet is only good if the board emits exactly the bundle shape
`worker.js` consumes, so most of what is worth testing here is the SHAPE, plus
the things that would go wrong on real hardware and nowhere else: a megabyte
held in RAM, a store touched against a band in flight, and a path from the
network reaching a file that is none of the browser's business.
"""

import base64
import gzip
import hashlib
import json
import os
from tests import journal_files as jf
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

from net_ports import free_port

from board_source import runtime_text

ROOT = Path(__file__).resolve().parent.parent
MODULES = ROOT / "device"
sys.path.insert(0, str(MODULES))

import moy_webhost as wh                                       # noqa: E402
import console_webhost as cw                                   # noqa: E402
from runtime import net_binding as nb                           # noqa: E402
from tools.board_config import runtime_file
from ws_helpers import settle_badges  # noqa: E402

SAVES = bytes(range(250, 256)) + b"\x00MOYP"        # a cart's pmem.bin, opaque here
SAVES_B64 = base64.b64encode(SAVES).decode()


@pytest.fixture(autouse=True)
def _kernel_host():
    """The kernel's webhost is one per process: each test starts it unbaked
    and leaves it stopped."""
    nb._bake({})
    yield
    nb.web_stop()
    nb.web_forget()
    nb._bake({})


def _store(tmp_path):
    """A carts root shaped like a real one, thumbs and all."""
    root = tmp_path / "carts"
    (root / "hop.moy").mkdir(parents=True)
    (root / "hop.moy" / "main.py").write_text("def _draw():\n    cls(1)\n")
    (root / "hop.moy" / "manifest.json").write_text('{"title": "Hop"}')
    (root / "hop.moy" / "images").mkdir()
    (root / "hop.moy" / "images" / "bg.moyimg").write_text("0,0,")
    (root / "hop.moy" / "thumbs").mkdir()
    (root / "hop.moy" / "thumbs" / "wp320x240.mct").write_text("CACHE")
    # The durable undo history moy_journal writes after the first commit: the
    # log, the per-file cursor, and one full-file SNAPSHOT per commit.
    (root / "hop.moy" / "journal" / "s").mkdir(parents=True)
    (root / "hop.moy" / "journal" / "journal.jsonl").write_text(
        '{"seq": 1, "file": "main.py", "snap": "s/0001-main.py"}\n')
    (root / "hop.moy" / "journal" / "cursor.json").write_text('{"bytes": 24}')
    (root / "hop.moy" / "journal" / "s" / "0001-main.py").write_text(
        "def _draw():\n    cls(7)\n")
    (root / "hop.moy" / "journal.jsonl").write_text("stray flat log\n")
    # moy_fs._write_atomic's last-known-good rotations, one per file it saves.
    (root / "hop.moy" / ".main.py.moybak").write_text("def _draw():\n    cls(2)\n")
    (root / "hop.moy" / ".manifest.json.moybak").write_text('{"title": "Hop"}')
    (root / "hop.moy" / "pmem.bin").write_bytes(SAVES)
    (root / "sky.moy").mkdir()
    (root / "sky.moy" / "main.lua").write_text("function _draw() end\n")
    (root / "loose.txt").write_text("not a cart")
    return root


def h_status(resp):
    return resp.split(b"\r\n")[0]


def _head(resp):
    return resp.split(b"\r\n\r\n", 1)[0].decode("latin-1")


def _chunks(resp):
    """A chunked response's chunks, checking the framing as it goes."""
    head, wire = resp.split(b"\r\n\r\n", 1)
    assert b"Transfer-Encoding: chunked" in head
    assert wire.endswith(b"0\r\n\r\n"), wire[-16:]
    out = []
    while True:
        size_s, _, wire = wire.partition(b"\r\n")
        n = int(size_s, 16)
        if n == 0:
            return out
        out.append(wire[:n])
        assert wire[n:n + 2] == b"\r\n"
        wire = wire[n + 2:]


def _body(resp):
    if b"Transfer-Encoding: chunked" in resp.split(b"\r\n\r\n", 1)[0]:
        return b"".join(_chunks(resp))
    return resp.split(b"\r\n\r\n", 1)[1]


def _json(resp):
    return json.loads(_body(resp))


def _pull(root, path="/carts.json"):
    """The pull the page makes, through the whole router; the carts' names
    the deleted first (tests/test_deleted_since.py's)."""
    got = _json(wh.WebHost(str(root)).handle_http("GET", path, b""))
    if path == "/carts.json" and got:
        assert next(iter(got)) == "%deleted"
        del got["%deleted"]
    return got


def test_the_bundle_is_the_shape_the_page_already_consumes(tmp_path):
    """`{"<cart>/<rel>": text}` -- worker.js's writeCarts input, and what the
    dev server (web_runner/serve.py --carts) emits. A different shape here
    means the page needs a branch, and the whole point of this slice is that it
    does not."""
    b = wh.pack_store(str(_store(tmp_path)))
    assert b["hop.moy/main.py"].startswith("def _draw()")
    assert b["hop.moy/manifest.json"] == '{"title": "Hop"}'
    assert b["hop.moy/images/bg.moyimg"] == "0,0,"    # nested dirs keep their path
    assert b["sky.moy/main.lua"].startswith("function")
    assert all("/" in k for k in b), "a key without a cart prefix"
    assert _pull(tmp_path / "carts") == b, "the dev server and the wire differ"


def test_pulls_packed_on_several_threads_answer_as_one_at_a_time(tmp_path):
    """serve.py's board twin is a THREADED server, and a page boots by asking
    for /carts.json, /files.json and /apps.json at once. The C packs through
    one scratch (a board serves one connection at a time), so the binding
    serialises the calls: unserialised, two packs answered with each other's
    bytes or crashed the twin, which the page saw as a boot fetch that failed."""
    carts = str(_store(tmp_path))
    apps = tmp_path / "apps" / "local.x"
    apps.mkdir(parents=True)
    for i in range(3):
        (apps / ("f%d.sav" % i)).write_bytes(bytes((7 * j + i) & 0xFF
                                                   for j in range(3000)))
    pulls = [lambda: wh.pack_store(carts),
             lambda: wh.pack_store(str(tmp_path / "apps"), binary=True)]
    want = [pull() for pull in pulls]
    wrong = []

    def run(k):
        for _ in range(40):
            try:
                if pulls[k]() != want[k]:
                    wrong.append(k)
            except ValueError as e:
                wrong.append(e)
    threads = [threading.Thread(target=run, args=(k,)) for k in (0, 1)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not wrong, wrong[:4]


def test_thumbs_do_not_cross_the_wire(tmp_path):
    """`thumbs/` is a REGENERABLE cache keyed to a screen size (#66/#155) --
    sending it costs transfer time for pixels the browser will rebuild at its
    own size anyway. It is also the largest thing in a cart folder."""
    b = _pull(_store(tmp_path))
    assert not any("thumbs" in k for k in b), sorted(b)


def test_the_undo_journal_does_not_cross_the_wire(tmp_path):
    """The bulk of a real store, and inert at the far end: each side keeps its
    own undo history."""
    b = _pull(_store(tmp_path))
    assert not [k for k in b if "journal" in k], sorted(b)
    assert "hop.moy/main.py" in b                    # the cart itself survives


def test_the_atomic_write_backups_do_not_cross_the_wire(tmp_path):
    """`.<file>.moybak` is moy_fs's crash-recovery backup: the live file is
    already in the bundle, so every one of these is a second copy of content
    the browser has, on a transport whose size is the whole problem."""
    b = _pull(_store(tmp_path))
    assert not [k for k in b if k.endswith(".moybak")], sorted(b)
    assert b["hop.moy/main.py"].startswith("def _draw()")


def test_a_kids_saves_still_cross_the_wire(tmp_path):
    """The contrast that makes the journal cut a judgement and not a diet:
    pmem.bin is their score, their pet, where they got to: it crosses as
    its bytes."""
    assert _pull(_store(tmp_path)).get("hop.moy/pmem.bin") == {"b": SAVES_B64}


def test_a_carts_cover_crosses_the_wire_as_its_bytes(tmp_path):
    """The one binary file a pull carries: a cart's cover.png (SPEC.md 3.6),
    as {"b": base64} -- the page's writeStore writes it as bytes. A compiled
    module beside it stays home. Bigger than one read, so its pieces must join
    into the one value."""
    import base64
    root = _store(tmp_path)
    data = bytes((i * 37 + 11) & 255 for i in range(10000))
    (root / "hop.moy" / "cover.png").write_bytes(data)
    (root / "hop.moy" / "main.wasm").write_bytes(b"\0asm\1\0\0\0\xff\xfe")
    b = _pull(root)
    assert base64.b64decode(b["hop.moy/cover.png"]["b"]) == data
    assert b["hop.moy/main.wasm"] is None


def test_a_theme_packages_font_crosses_both_ways_as_its_bytes(tmp_path):
    """The kernel's two copies of the wire's binary rule (moy_webhost.c's
    pull, moy_sync_apply.c's apply) take a theme package's fonts and sheets
    by suffix, as runtime/carts/moy_sync's BINARY_SUFFIXES does."""
    import base64
    import shutil
    fixture = Path(__file__).resolve().parent / "fixtures" / "themes" / "dusk.moy"
    root = _store(tmp_path)
    shutil.copytree(fixture, root / "dusk.moy")
    font = (fixture / "tiny5.fnt").read_bytes()
    b = _pull(root)
    assert base64.b64decode(b["dusk.moy/tiny5.fnt"]["b"]) == font
    assert b["dusk.moy/theme.json"] == (fixture / "theme.json").read_text()
    h = wh.WebHost(str(root), port=0)
    sheet = bytes((i * 29 + 3) & 255 for i in range(3000))
    resp = h.handle_http("POST", "/sync", _batch(
        {"p": "dusk.moy/ui.fnt", "b": base64.b64encode(font).decode()},
        {"p": "dusk.moy/parts.moygfx", "b": base64.b64encode(sheet).decode()}))
    assert _json(resp) == {"ok": 2, "err": []}, resp
    assert (root / "dusk.moy" / "ui.fnt").read_bytes() == font
    assert (root / "dusk.moy" / "parts.moygfx").read_bytes() == sheet


def test_a_carts_data_and_image_pack_cross_both_ways_as_their_bytes(tmp_path):
    """The kernel's two copies of the binary rule take a cart's data
    (`*.bin`) and its image pack (`*.moypak`) as runtime/carts/moy_sync's
    BINARY_SUFFIXES does: the pull hands them as their bytes, and the apply
    writes them from a batch."""
    import base64
    root = _store(tmp_path)
    film = bytes((i * 151 + (i >> 9)) & 255 for i in range(70000))
    pak = b"moypak1\n" + bytes(range(256)) * 40
    (root / "hop.moy" / "film.bin").write_bytes(film)
    (root / "hop.moy" / "images.moypak").write_bytes(pak)
    b = _pull(root)
    assert base64.b64decode(b["hop.moy/film.bin"]["b"]) == film
    assert base64.b64decode(b["hop.moy/images.moypak"]["b"]) == pak
    h = wh.WebHost(str(root), port=0)
    resp = h.handle_http("POST", "/sync", _batch(
        {"p": "hop.moy/data.bin", "b": base64.b64encode(film[:3000]).decode()},
        {"p": "hop.moy/more.moypak", "b": base64.b64encode(pak[:3000]).decode()}))
    assert _json(resp) == {"ok": 2, "err": []}, resp
    assert (root / "hop.moy" / "data.bin").read_bytes() == film[:3000]
    assert (root / "hop.moy" / "more.moypak").read_bytes() == pak[:3000]


def test_a_recorded_sound_crosses_from_the_browser_to_the_board_and_back(tmp_path):
    """A cart's recording (SPEC.md 8.4: `{"clip": "clip_00.pcm"}` in its
    sounds.json, 16-bit mono at 11,025 Hz) through the real wire both ways:
    the browser's watcher (runtime/carts/moy_sync_watch's StoreWatcher) ships it
    in BINARY_PART pieces to the board's POST /sync (moy_sync_apply.c), and
    the board's pull (moy_webhost.c) hands it back as its bytes. Two full
    seconds of samples are no UTF-8, so a text rule loses it on either side."""
    import base64
    from runtime.carts import moy_sync_watch
    pcm = bytes((i * 151 + (i >> 8)) & 255 for i in range(44100))
    sounds = '{"sfx": [{"clip": "clip_00.pcm", "name": "Recording"}], "music": []}'
    web = tmp_path / "web"
    (web / "hop.moy").mkdir(parents=True)
    (web / "hop.moy" / "manifest.json").write_text('{"title": "Hop"}')
    (web / "hop.moy" / "sounds.json").write_text(sounds)
    (web / "hop.moy" / "clip_00.pcm").write_bytes(pcm)
    board = _store(tmp_path)
    h = wh.WebHost(str(board))
    w = moy_sync_watch.StoreWatcher(str(web))
    w._snap = {}                          # a fresh page: everything is new
    w.sweep()
    sent = []
    while True:
        body = w.take_json()
        if not body:
            break
        doc = json.loads(body)
        sent.extend(doc["ops"])
        got = _json(h.handle_http("POST", "/sync", body.encode()))
        assert got == {"ok": len(doc["ops"]), "err": []}, got
        w.ack(True)
    clip = [o for o in sent if o["p"] == "hop.moy/clip_00.pcm"]
    assert len(clip) > 2 and all("b" in o for o in clip[:-1]) and clip[-1].get("pub"), clip
    assert (board / "hop.moy" / "clip_00.pcm").read_bytes() == pcm
    assert (board / "hop.moy" / "sounds.json").read_text() == sounds
    b = _pull(board)
    assert base64.b64decode(b["hop.moy/clip_00.pcm"]["b"]) == pcm
    assert b["hop.moy/sounds.json"] == sounds


def test_a_loose_file_beside_the_carts_is_not_a_cart(tmp_path):
    b = _pull(_store(tmp_path))
    assert not any(k.startswith("loose") for k in b)


def test_an_unreadable_file_is_skipped_not_fatal(tmp_path):
    """A binary asset in a cart folder must not take the whole endpoint down --
    the store is the kid's, and one odd file in it should cost that file. And
    it is null, never present and empty."""
    root = _store(tmp_path)
    (root / "hop.moy" / "blob.dat").write_bytes(b"\xff\xfe\x00\x01")
    b = _pull(root)
    assert b["hop.moy/blob.dat"] is None
    assert "hop.moy/main.py" in b, "one bad file killed the rest"


def test_an_empty_file_crosses_as_an_empty_value(tmp_path):
    root = _store(tmp_path)
    (root / "hop.moy" / "empty.txt").write_text("")
    assert _pull(root)["hop.moy/empty.txt"] == ""


def test_a_file_is_text_only_to_its_last_byte(tmp_path):
    """A pull streams 4 KB at a time, so a file that stops being text is found
    out with some of it sent: its name comes again, null, and the page never
    holds a part of a file as the file."""
    root = _store(tmp_path)
    odd = {}
    for n in (0, 1, 4093, 4094, 4095, 4096, 4097, 5000, 8191, 8192, 100000):
        for k, tail in enumerate((b"\xff", b"\xff" + b"b" * 5000, b"\xc3", b"\xe2\x82", b"\xed\xa0\x80")):
            odd["odd%d_%d.txt" % (n, k)] = b"a" * n + tail
    whole = {"at%d.txt" % n: "a" * n + "\u20ac\u0161" for n in range(4090, 4100)}
    whole["zeros.gb"] = "\0" * 5000
    whole["bom.txt"] = "\ufeffa"
    for name, data in odd.items():
        (root / "hop.moy" / name).write_bytes(data)
    for name, text in whole.items():
        (root / "hop.moy" / name).write_bytes(text.encode())
    b = _pull(root)
    assert {n: b["hop.moy/" + n] for n in odd} == dict.fromkeys(odd)
    assert {n: b["hop.moy/" + n] for n in whole} == whole


def _files_host(tmp_path):
    root = _store(tmp_path)
    files = root.parent / "files"
    for rel, data in {"Roms/game.gb": b"rom", "Roms/game.gbc": b"color", "Roms/big.gb": b"a" * (1 << 20) + b"b",
                      "Recordings/one/part0.pcm": b"\0\1", "Recordings/one/take.json": b"{}",
                      "Documents/\u0161.md": b"note", ".Trash/x": b""}.items():
        (files / rel).parent.mkdir(parents=True, exist_ok=True)
        (files / rel).write_bytes(data)
    host = wh.WebHost(str(root))

    def one(rel):
        return host.handle_http("GET", "/files.json?f=" + rel.encode().hex(), b"")
    return host, str(root), one


def test_one_file_or_folder_is_pulled_by_its_path(tmp_path):
    """What a page asks after a Restore of what it has by name alone."""
    host, _root, one = _files_host(tmp_path)
    assert _json(one("Roms/game.gb")) == {"Roms/game.gb": "rom"}
    assert _json(one("Documents/\u0161.md")) == {"Documents/\u0161.md": "note"}
    assert _json(one("Roms/big.gb")) == {"Roms/big.gb": None}
    assert _json(one("Recordings/one")) == {"Recordings/one/part0.pcm": {"b": "AAE="},
                                            "Recordings/one/take.json": "{}"}
    assert _json(one("Roms/none.gb")) == {}
    for bad in ("Roms", ".Trash/x", "../carts/hop.moy", "Roms/../../x", "Roms/a\0b", "Other/x"):
        assert h_status(one(bad)).endswith(b"400 Bad Request"), bad
    assert h_status(host.handle_http("GET", "/files.json?f=zz", b"")).endswith(b"400 Bad Request")
    assert "Roms/game.gbc" in _json(host.handle_http("GET", "/files.json", b""))


def test_the_trash_is_answered_by_name_newest_first(tmp_path):
    from runtime import moy_ufiles as uf
    host, root, _one = _files_host(tmp_path)
    assert _json(host.handle_http("GET", "/trash.json", b"")) == {"trash": []}
    for i, (kind, name) in enumerate((("roms", "game.gb"), ("docs", "\u0161"), ("recordings", "one"))):
        os.utime(uf.file_path(kind, name, root), (1000 + i, 1000 + i))
        uf.delete_file(kind, name, root)
    os.utime(uf.trash_path("recordings", "one", root), (1002, 1002))
    assert _json(host.handle_http("GET", "/trash.json", b"")) == {"trash": [
        ".Trash/recordings/one/", ".Trash/docs/\u0161.md", ".Trash/roms/game.gb"]}
    assert not [rel for rel in _json(host.handle_http("GET", "/files.json", b"")) if "Trash" in rel]


def test_a_big_file_is_streamed_in_pieces_and_never_held(tmp_path):
    """The 2026-09-09 Guition fix, at the wire: no chunk is as big as the file
    it came from. A store with 142KB PICO-8 carts on it used to die every pull
    on copies of a whole value."""
    root = _store(tmp_path)
    text = "-- a line of a cart\n" * 9000                        # 180KB
    (root / "hop.moy" / "big.lua").write_text(text)
    r = wh.WebHost(str(root)).handle_http("GET", "/carts.json", b"")
    sizes = [len(c) for c in _chunks(r)]
    assert max(sizes) <= 8192, max(sizes)
    assert _json(r)["hop.moy/big.lua"] == text


def test_a_value_split_across_pieces_is_still_the_file(tmp_path):
    """A file is read 4 KB at a time and escaped piece by piece. Quotes,
    backslashes, control characters and multi-byte UTF-8 across a piece
    boundary are where that gets tested, so put them there deliberately."""
    nasty = ('a"b\\c\td\n\x01e' * 200 + "héllo 中文 \U0001f600")
    for lead in range(4090, 4097):
        text = ("." * lead) + nasty * 6
        root = tmp_path / ("s%d" % lead) / "carts"
        (root / "odd.moy").mkdir(parents=True)
        (root / "odd.moy" / "nasty.txt").write_text(text)
        assert _pull(root)["odd.moy/nasty.txt"] == text, lead


def test_the_stream_escapes_what_json_requires(tmp_path):
    root = tmp_path / "carts"
    (root / "odd.moy").mkdir(parents=True)
    nasty = 'q = "hi"\\ntab\\there\\n\\u0001 \\\\ backslash\\r\\n\x7f\x1f'
    (root / "odd.moy" / "main.py").write_text(nasty)
    assert _pull(root)["odd.moy/main.py"] == nasty


# -- the router --------------------------------------------------------------


def _host(tmp_path, **kw):
    """A host over the `_store` tree, OPEN (no sign-in: the host's dev-loop
    shape; tests/test_web_signin.py signs in). Assets come from the firmware image, so a test that
    wants one installs it with the `baked` fixture. Port 0: a start binds
    nothing, so a test needs no free port to switch it on and off."""
    kw.setdefault("port", 0)
    return wh.WebHost(str(_store(tmp_path)), **kw)


@pytest.fixture
def baked(tmp_path):
    """Name a page the way an image does and install the add-on cart that
    fits it in the `_store` tree, for one test."""
    def bake(blobs, stamp="0 0 none"):
        return nb._bake(blobs, stamp, carts=tmp_path / "carts")
    yield bake
    nb._bake({})


def _paged(r):
    """The page's own address, from the root's redirect."""
    head = _head(r)
    assert b"302" in h_status(r), head
    return head.split("Location: ", 1)[1].split("\r\n", 1)[0]


ASSETS = None


def _assets():
    sys.path.insert(0, str(ROOT / "tools"))
    import gen_web_blob
    return gen_web_blob.asset_names()


@pytest.mark.parametrize("root", ["carts", "files", "apps"])
def test_a_root_past_the_path_limit_is_refused_never_cut(tmp_path, root):
    """A cut root names another folder: every tmp_path under one long TMPDIR
    cuts to the same prefix, so one store served another's files. A start
    past MOY_WEB_PATH_MAX (a board's 96 bytes, the host library's 4096) is
    refused instead."""
    roots = {"carts": str(tmp_path / "carts"), "files": None, "apps": None}
    roots[root] = "/" + "d/" * 2100 + root
    with pytest.raises(OSError) as e:
        nb.web_start(0, roots["carts"], roots["files"], [], None, [], roots["apps"])
    assert e.value.errno == 22


def test_a_root_a_board_could_not_hold_is_served_on_the_host(tmp_path):
    """The host library takes a developer machine's folders, however long
    its TMPDIR."""
    deep = tmp_path / ("d" * 120)
    (deep / "carts" / "hop.moy").mkdir(parents=True)
    (deep / "carts" / "hop.moy" / "main.py").write_text("x = 1\n")
    assert _pull(deep / "carts") == {"hop.moy/main.py": "x = 1\n"}


def test_the_root_sends_the_browser_to_the_page_s_own_address(tmp_path, baked):
    """`/` names the page by its digest, and everything under that prefix is
    the same bytes for as long as the digest is: kept for good."""
    pack = baked({"index.html.gz": b"\x1f\x8bpage"})
    tag = os.path.basename(os.path.dirname(pack))[len("web_console_"):-len(".moy")]
    h = _host(tmp_path)
    for path in ("/", "/index.html"):
        assert _paged(h.handle_http("GET", path, b"")) == "/p/%s/" % tag
    r = h.handle_http("GET", "/p/%s/" % tag, b"")
    assert b"200" in h_status(r)
    assert "Content-Type: text/html" in _head(r)
    assert "Content-Encoding: gzip" in _head(r)
    assert "immutable" in _head(r)
    assert r.endswith(b"\x1f\x8bpage")


def test_a_prefix_naming_another_page_is_served_but_not_kept(tmp_path, baked):
    """A tab opened before an update asks under the old digest: it gets this
    image's bytes, which no cache may keep under that name."""
    baked({"worker.js.gz": b"\x1f\x8bw"})
    r = _host(tmp_path).handle_http("GET", "/p/000000000000/worker.js", b"")
    assert b"200" in h_status(r) and r.endswith(b"\x1f\x8bw")
    assert "no-cache" in _head(r) and "immutable" not in _head(r)


def test_the_page_s_requests_route_under_its_prefix(tmp_path, baked):
    """The page asks for /sync, /carts.json and the rest by relative URLs,
    so they arrive under the prefix and route as they always did."""
    baked({"index.html.gz": b"\x1f\x8b"})
    h = _host(tmp_path)
    r = h.handle_http("GET", "/p/0123456789ab/carts.json", b"")
    assert _json(r)["hop.moy/main.py"].startswith("def _draw()")


def test_carts_json_is_json_and_live(tmp_path):
    h = _host(tmp_path)
    r = h.handle_http("GET", "/carts.json", b"")
    head = _head(r)
    assert "application/json" in head
    assert "no-store" in head, "the store is live; caching it serves stale carts"
    assert "Content-Length" not in head, "chunked and length are exclusive"
    assert _json(r)["hop.moy/main.py"].startswith("def _draw()")


def test_only_the_known_assets_are_reachable(tmp_path, baked):
    """An ALLOWLIST, not a `..` check. The set of files a browser needs is
    fixed at build time, so accepting a path from the network buys nothing and
    risks handing out wifi.json -- and "reject .." is one encoding trick from
    being wrong."""
    baked({"secret.txt": b"wifi password", "index.html.gz": b"\x1f\x8b"})
    h = _host(tmp_path)
    (tmp_path / "secret.txt").write_text("wifi password")
    for path in ("/secret.txt", "/../secret.txt", "/carts/hop.moy/main.py",
                 "/%2e%2e/secret.txt", "/wifi.json", "/index.html.gz"):
        r = h.handle_http("GET", path, b"")
        assert b"404" in h_status(r) and b"wifi password" not in r, path


def test_a_query_string_does_not_hide_an_asset(tmp_path, baked):
    """The page opens itself with `?dev=1` (and a pairing with `?pin=`): the
    redirect keeps it, and the page under its prefix answers it."""
    baked({"index.html.gz": b"\x1f\x8bpage"})
    h = _host(tmp_path)
    to = _paged(h.handle_http("GET", "/?dev=1", b""))
    assert to.endswith("/?dev=1")
    r = h.handle_http("GET", to, b"")
    assert b"200" in h_status(r) and r.endswith(b"page")


def test_a_console_with_no_add_on_says_where_to_get_it(tmp_path, baked):
    """The browser console is an add-on cart: a board without it says so, and
    says where it comes from, which is the whole fix."""
    pack = baked({"index.html.gz": b"\x1f\x8b"})
    os.remove(pack)
    os.rmdir(os.path.dirname(pack))
    r = _host(tmp_path).handle_http("GET", "/", b"")
    assert b"404" in h_status(r)
    assert b"isn't installed" in r and b"Get Carts" in r


def test_a_zero_s_root_says_what_it_does_and_links_the_way_back(tmp_path, baked):
    """A board whose page is its only face (a Zero) says its own sentence
    where the console is absent (moy_page_say); where its owner removed the
    console the root links the way back, and following the link is counted
    (moy_page_asked) for the board to install it again
    (device/zero_host.way_back)."""
    pack = baked({"index.html.gz": b"\x1f\x8b"})
    os.remove(pack)
    os.rmdir(os.path.dirname(pack))
    h = _host(tmp_path)
    try:
        nb.page_say("This board is fetching its browser console.", 0)
        r = h.handle_http("GET", "/", b"")
        assert b"404" in h_status(r) and r.endswith(b"fetching its browser console.")
        assert b"text/plain" in r
        nb.page_say("The browser console was removed from this board.", 1)
        asked = nb.page_asked()
        r = h.handle_http("GET", "/", b"")
        assert b"text/html" in r and b"was removed" in r
        assert b'href="/?console=install"' in r and nb.page_asked() == asked
        r = h.handle_http("GET", "/?console=install", b"")
        assert nb.page_asked() == asked + 1
        assert b"being installed" in r and b"href=" not in r
    finally:
        nb.page_say("", 0)
    r = h.handle_http("GET", "/", b"")
    assert b"isn't installed" in r and b"Get Carts" in r


def test_an_add_on_for_another_image_needs_its_page_updated(tmp_path, baked):
    """After a firmware update the cart that was installed fits the old
    image until the one that fits arrives."""
    pack = baked({"index.html.gz": b"\x1f\x8b"})
    os.rename(os.path.dirname(pack),
              os.path.join(os.path.dirname(os.path.dirname(pack)),
                           "web_console_000000000000.moy"))
    h = _host(tmp_path)
    for path in ("/", "/p/000000000000/worker.js"):
        r = h.handle_http("GET", path, b"")
        assert b"503" in h_status(r) and b"needs its page updated" in r, path


def test_an_image_that_names_no_page_says_so(tmp_path):
    r = _host(tmp_path).handle_http("GET", "/", b"")
    assert b"404" in h_status(r) and b"names no browser console" in r


def test_a_raw_baked_asset_is_served_without_an_encoding(tmp_path, baked):
    """A bundle baked without its .gz is served raw, and must not claim to be
    gzip -- a browser handed raw bytes under that header sees garbage."""
    baked({"worker.js": b"// raw"})
    r = _host(tmp_path).handle_http("GET", "/worker.js", b"")
    assert b"200" in h_status(r) and r.endswith(b"// raw")
    assert "Content-Encoding" not in _head(r)
    assert "javascript" in _head(r)


def test_the_stamp_answers_which_console_this_board_serves(tmp_path, baked):
    baked({"index.html.gz": b"x"}, stamp="4 572693 d44b8756bf08")
    host = _host(tmp_path)
    host.handle_http("GET", "/", b"")
    assert wh.baked_stamp() == "4 572693 d44b8756bf08"
    assert "4 572693 d44b8756bf08" in host.source_note()
    baked({})
    assert wh.baked_stamp() is None
    assert "names no browser console" in host.source_note()


def test_an_online_console_says_it_serves_the_loader(tmp_path, baked):
    """A board whose console is online (the C3 Zero's) keeps no add-on: its
    boot line names the loader its root serves, never an install it cannot
    take."""
    baked({})
    host = _host(tmp_path)
    nb._serve_loader(gzip.compress(b"<!doctype html>loader"), True)
    try:
        note = host.source_note()
        assert "loader" in note and "Get Carts" not in note, note
    finally:
        nb._serve_loader(b"", False)
    assert "loader" not in host.source_note()


@pytest.mark.parametrize("name", _assets())
def test_every_allowlisted_asset_has_a_sane_content_type(tmp_path, baked, name):
    """A wrong type on `micropython.wasm` is the difference between the console
    booting and the browser refusing to instantiate it -- and it fails only in
    a real browser, which is the expensive place to find out."""
    baked({name + ".gz": b"\x1f\x8bx"})
    ctype = _head(_host(tmp_path).handle_http("GET", "/p/0123456789ab/" + name, b""))
    ctype = [l for l in ctype.split("\r\n") if l.startswith("Content-Type")][0]
    if name.endswith(".wasm"):
        assert ctype == "Content-Type: application/wasm"
    if name.endswith(".js") or name.endswith(".mjs"):
        assert "javascript" in ctype
    if name.endswith(".html"):
        assert "text/html" in ctype


def test_an_asset_outside_the_page_s_prefix_is_revalidated(tmp_path, baked):
    """The regression that shipped once: a day-long cache on files whose whole
    delivery mechanism is a new build. Only an address naming the page's
    digest may be kept."""
    baked({"worker.js.gz": b"\x1f\x8bx"})
    head = _head(_host(tmp_path).handle_http("GET", "/worker.js", b""))
    assert "no-cache" in head and "immutable" not in head


def test_the_pack_is_read_through_the_store_s_gate(tmp_path, baked):
    """The pack is a file of the store: each piece is read under
    moy_vol_gate_enter, which drains the panel's flush where a board's card
    shares its bus. The webhost adds no drain of its own, and /sync none."""
    baked({"worker.js.gz": b"\x1f\x8bx"})
    h = _host(tmp_path)
    before = nb._drains()
    h.handle_http("GET", "/worker.js", b"")
    h.handle_http("GET", "/sync", b"")
    assert nb._drains() == before


def test_a_write_anywhere_but_sync_is_still_405(tmp_path):
    """The write surface is exactly the named paths. Every other method+path
    pair stays refused with a reason the page can read (405, not a 404 that
    reads as a wrong url)."""
    h = _host(tmp_path)
    r = h.handle_http("POST", "/carts.json", b"{}")
    assert b"405" in h_status(r)
    assert b"/sync" in r
    r = h.handle_http("PUT", "/sync", b"{}")
    assert b"405" in h_status(r)
    r = h.handle_http("PUT", "/update", b"{}")
    assert b"405" in h_status(r), "a wrong verb on a VM route is still 405"


# -- over a real socket --------------------------------------------------------


def _exchange(host, raw, polls=400):
    """Send `raw` to the serving host from a thread, pumping its poll the way
    the frame loop does, and return everything it answered."""
    out = {}

    def client():
        c = socket.create_connection(("127.0.0.1", host.port), timeout=5)
        c.sendall(raw)
        got = b""
        while True:
            k = c.recv(65536)
            if not k:
                break
            got += k
        c.close()
        out["r"] = got

    t = threading.Thread(target=client)
    t.start()
    for _ in range(polls):
        host.poll()
        if not t.is_alive():
            break
        time.sleep(0.005)
    t.join(5)
    assert not t.is_alive(), "the exchange never finished"
    return out["r"]


@pytest.fixture
def serving(tmp_path):
    hosts = []

    def make(**kw):
        h = wh.WebHost(str(_store(tmp_path)), port=free_port(), **kw)
        h.start(ip="127.0.0.1")
        hosts.append(h)
        return h
    yield make
    for h in hosts:
        h.stop()


def test_the_baked_body_streams_byte_for_byte(serving, baked):
    """The send over a REAL socket: a body whose size is deliberately not a
    multiple of the slice it goes out in, compared byte for byte -- a wrong
    last slice is a wasm binary the browser refuses with nothing to say why."""
    payload = bytes(range(256)) * 17 + b"tail"      # 4356 B
    baked({"micropython.wasm.gz": payload})
    h = serving()
    got = _exchange(h, b"GET /micropython.wasm HTTP/1.1\r\nHost: x\r\n\r\n")
    head, _, body = got.partition(b"\r\n\r\n")
    assert b"Content-Length: %d" % len(payload) in head
    assert body == payload


def test_the_chunked_wire_format_is_well_formed(serving):
    """`<hex>\\r\\n<data>\\r\\n` per chunk, `0\\r\\n\\r\\n` to end, over a real
    socket: a browser is unforgiving here and the failure is a page that hangs
    mid-load with no error."""
    h = serving()
    got = _exchange(h, b"GET /carts.json HTTP/1.1\r\n\r\n")
    assert json.loads(b"".join(_chunks(got)))["hop.moy/pmem.bin"] == {"b": SAVES_B64}


def test_a_request_makes_a_page_with_the_console_until_the_host_stops(serving):
    """`browsing` (moy_web_page): a request served says a page is with the
    console, which the bar's status item lights for, and a stopped host has
    none."""
    h = serving()
    assert h.browsing is False
    _exchange(h, b"GET /sync HTTP/1.1\r\n\r\n")
    assert h.browsing is True
    h.stop()
    assert h.browsing is False


def test_a_post_body_split_across_packets_is_read_whole(serving):
    h = serving()
    body = json.dumps({"v": 1, "ops": [{"p": "hop.moy/main.py",
                                         "t": "x" * 20000}]}).encode()
    raw = (b"POST /sync HTTP/1.1\r\nContent-Length: %d\r\n\r\n" % len(body)) + body
    got = _exchange(h, raw)
    assert json.loads(got.split(b"\r\n\r\n", 1)[1]) == {"ok": 1, "err": []}


def test_a_request_the_vm_answers_is_parked_and_answered(serving):
    """/run is the console's: the kernel parks it, the poll takes it, the VM
    answers it -- the C itself never calls up."""
    seen = []
    h = serving(on_run=lambda name: (seen.append(name), "Hop")[1])
    got = _exchange(h, b'POST /run HTTP/1.1\r\nContent-Length: 15\r\n\r\n'
                       b'{"cart": "hop"}')
    assert b"200" in h_status(got)
    assert json.loads(got.split(b"\r\n\r\n", 1)[1]) == {"run": "Hop"}
    assert seen == ["hop"]


def test_a_parked_body_the_vms_heap_cannot_hold_is_busy_not_fatal(serving, monkeypatch):
    """The poll copies a parked request's body into the VM's heap, which on a
    board with no PSRAM may not hold it. That is a 503 the page sends again,
    and the next request is served: a MemoryError out of the poll would end
    the loop that serves the board."""
    seen = []
    h = serving(on_run=lambda name: (seen.append(name), "Hop")[1])
    take = wh.moy_net.web_take

    def full():
        take()
        raise MemoryError

    monkeypatch.setattr(wh.moy_net, "web_take", full)
    got = _exchange(h, b'POST /run HTTP/1.1\r\nContent-Length: 15\r\n\r\n{"cart": "hop"}')
    assert b"503" in h_status(got) and b"busy" in got
    monkeypatch.setattr(wh.moy_net, "web_take", take)
    got = _exchange(h, b'POST /run HTTP/1.1\r\nContent-Length: 15\r\n\r\n{"cart": "hop"}')
    assert b"200" in h_status(got) and seen == ["hop"]


def test_an_answer_out_of_memory_says_its_route_and_frames(serving, capsys):
    """A route that runs out of the VM's heap answers 500, and its serial
    line names the request and where the allocation failed."""
    class Full:
        def busy(self):
            return False

        def answer(self, ok=None, message=None):
            raise MemoryError("memory allocation failed, allocating 1256 bytes")

    h = serving(official=Full())
    got = _exchange(h, b"GET /official HTTP/1.1\r\nHost: x\r\n\r\n")
    assert b"500" in h_status(got)
    line = [ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("WEB ERR")]
    assert line and line[0].startswith("WEB ERR MemoryError: GET /official at ")
    assert "in answer" in line[0]


class _Parking:
    """_exchange's host for a bare kernel listener: each parked request is
    noted and answered 200, as the VM's poll would."""

    def __init__(self, port):
        self.port = port
        self.seen = []
        self.bodies = []

    def poll(self):
        nb.web_poll()
        req = nb.web_take()
        if req is not None:
            self.seen.append((req[0], req[1].split("?", 1)[0]))
            self.bodies.append(req[2])
            nb.web_answer(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n"
                          b"Connection: close\r\n\r\nok")


def test_the_setup_forms_host_parks_every_request_in_the_clear(tmp_path):
    """The setup form's host defers "*" (device/zero_setup.py) and runs before
    the board has a sign-in. A board refuses a sealed route whatever its
    sign-in, and a deferred route was sealed, so every request the setup form
    got was 401 {"error": "session"} and no Zero could be set up. A sign-in
    folder here stands for the board's closed default, which the host's
    open default (no folder) would hide."""
    (tmp_path / "system").mkdir()
    port = free_port()
    nb.web_start(port, "/", None, None, str(tmp_path / "system"), ["*"])
    try:
        h = _Parking(port)
        for raw in (b"GET / HTTP/1.1\r\n\r\n",
                    b"GET /generate_204 HTTP/1.1\r\n\r\n",
                    b"GET /carts.json HTTP/1.1\r\n\r\n",
                    b"POST /setup HTTP/1.1\r\nContent-Length: 3\r\n\r\na=b"):
            got = _exchange(h, raw)
            assert b"200" in h_status(got), got
        assert h.seen == [("GET", "/"), ("GET", "/generate_204"), ("GET", "/carts.json"),
                          ("POST", "/setup")]
    finally:
        nb.web_stop()


def test_a_parked_body_longer_than_the_kept_head_reaches_the_vm_whole(tmp_path):
    """A head and a short body are read into the host's kept bytes; a longer
    body gets a buffer of its own that lives while its request is parked and
    goes back when the VM answers (moy_webhost.c, HEAD_CAP). The request after
    it reads into the kept bytes again, and one past MOY_HTTP_REQ_MAX is still
    cut there."""
    port = free_port()
    nb.web_start(port, "/", None, None, None, ["*"])
    try:
        h = _Parking(port)
        body = bytes(range(256)) * 160                      # 40 KB, every byte value
        for raw in (b"POST /setup HTTP/1.1\r\nContent-Length: %d\r\n\r\n" % len(body) + body,
                    b"POST /setup HTTP/1.1\r\nContent-Length: 3\r\n\r\na=b"):
            got = _exchange(h, raw)
            assert b"200" in h_status(got), got
        assert h.bodies == [body, b"a=b"]
        head = b"POST /setup HTTP/1.1\r\nContent-Length: 70000\r\n\r\n"
        c = socket.create_connection(("127.0.0.1", port), timeout=5)
        c.sendall(head + b"y" * 70000)
        # a close with bytes unread is a reset, which may lose the answer: what
        # the VM was handed is the check
        for _ in range(400):
            h.poll()
            if len(h.bodies) == 3:
                break
            time.sleep(0.005)
        c.close()
        assert h.bodies[-1] == b"y" * (65536 - len(head))
    finally:
        nb.web_stop()


def test_a_consoles_deferred_route_stays_sealed(tmp_path):
    """Only "*" opens the deferral: a console's named one (/run) still asks
    for a session before the VM sees it."""
    (tmp_path / "system").mkdir()
    port = free_port()
    nb.web_start(port, str(_store(tmp_path)), None, None, str(tmp_path / "system"), ["/run"])
    try:
        h = _Parking(port)
        got = _exchange(h, b"POST /run HTTP/1.1\r\nContent-Length: 2\r\n\r\n{}")
        assert b"401" in h_status(got) and b"session" in got
        assert h.seen == []
    finally:
        nb.web_stop()


def test_a_parked_request_nobody_takes_is_a_503(tmp_path):
    """A VM gone mid-request (a soft reset) must not leave the browser hanging:
    the kernel answers it itself once the window is out."""
    h = wh.WebHost(str(_store(tmp_path)), port=free_port())
    h.start(ip="127.0.0.1")
    try:
        c = socket.create_connection(("127.0.0.1", h.port), timeout=5)
        c.sendall(b"GET /update HTTP/1.1\r\n\r\n")
        for _ in range(100):
            nb.web_poll()                     # the kernel's poll alone: no VM
            if nb.web_state()[2]:
                break
            time.sleep(0.005)
        assert nb.web_state()[2], "never parked"
        nb._skew_clock(3001)
        nb.web_poll()
        got = c.recv(4096)
        c.close()
        assert b"503" in h_status(got) and b"busy" in got
    finally:
        h.stop()


def test_start_refuses_to_report_serving_when_the_bind_failed(tmp_path):
    """Not checking the bind is how a row comes to say ON over a server that is
    serving nothing."""
    s = socket.socket()
    s.bind(("0.0.0.0", 0))
    s.listen(1)
    try:
        h = wh.WebHost(str(tmp_path / "carts"), port=s.getsockname()[1])
        with pytest.raises(OSError):
            h.start(ip="10.0.0.5")
        assert h.serving is False
    finally:
        s.close()


def test_a_host_the_kernel_kept_serving_is_adopted(serving):
    """A soft reset leaves the kernel's webhost serving; the next VM's host is
    serving from construction, and takes the radio lease it rides on."""
    h = serving()
    again = wh.WebHost(h.carts_root, port=h.port)
    assert again.serving is True
    held = []

    class _WS:
        wifi = None

        def __init__(self):
            self.spine = self       # the console's spine, answered here

        def wifi_hold(self, tag):
            held.append(tag)
    assert again.adopt(_WS()) is True and held == ["web"]
    other = wh.WebHost(h.carts_root, port=h.port + 1)
    assert other.serving is False, "a host on another port is not this one"


# ---------------------------------------------------------------------------
# POST /sync -- the push half (moycore plan 3.4; moy_sync carries the batch
# semantics and its own suites; what belongs HERE is the endpoint's wiring:
# routing, the feeder drain, and the shelf-refresh event; the sign-in's
# gate is tests/test_web_signin.py).
# ---------------------------------------------------------------------------

def _batch(*ops, root=None):
    doc = ({"v": 1, "ops": list(ops)} if root is None else
           {"v": 2, "root": root, "ops": list(ops)})
    return json.dumps(doc).encode()


def test_sync_applies_into_the_store(tmp_path):
    root = _store(tmp_path)
    h = wh.WebHost(str(root))
    r = h.handle_http("POST", "/sync",
                      _batch({"p": "hop.moy/main.py", "t": "x = 7\n"}))
    assert b"200" in r.split(b"\r\n")[0]
    body = json.loads(r.split(b"\r\n\r\n", 1)[1])
    assert body == {"ok": 1, "err": []}
    assert (root / "hop.moy" / "main.py").read_text() == "x = 7\n"


def test_sync_refuses_a_bad_batch_and_a_bad_path(tmp_path):
    root = _store(tmp_path)
    h = wh.WebHost(str(root))
    assert b"400" in h.handle_http("POST", "/sync", b"junk").split(b"\r\n")[0]
    r = h.handle_http("POST", "/sync",
                      _batch({"p": "../../wifi.json", "t": "stolen"}))
    body = json.loads(r.split(b"\r\n\r\n", 1)[1])
    assert body["ok"] == 0 and body["err"]
    assert not (tmp_path / "wifi.json").exists()


def test_a_whole_cart_delete_takes_the_cart_and_its_journal(tmp_path):
    """`{"p": "<cart>.moy", "dc": 1}` is the documented way to remove a
    built-in that shipped broken from a board whose seed reads PRESENCE and will
    not overwrite it (the Zero). Over HTTP, so the recovery needs no cable and
    cannot wedge that board's USB the way an mpremote session can."""
    root = _store(tmp_path)
    h = wh.WebHost(str(root))
    (root / "hop.moy" / "journal").mkdir(parents=True, exist_ok=True)
    (root / "hop.moy" / "journal" / "journal.jsonl").write_text("{}\n")
    assert (root / "hop.moy").is_dir()

    r = h.handle_http("POST", "/sync",
                      _batch({"p": "hop.moy", "dc": 1}))
    assert b"200" in r.split(b"\r\n")[0]
    assert not (root / "hop.moy").exists(), (
        "the cart survived -- and a journal left behind is what makes the next "
        "boot's re-seed land on top of stale history")


# ---------------------------------------------------------------------------
# The receiver journals what it is handed (2026-08-25): this board is the store
# of record for the page it serves, so a browser commit has to be walkable by
# the console's own UNDO.
# ---------------------------------------------------------------------------


def test_a_push_extends_the_carts_own_journal(tmp_path):
    """A browser-made commit is indistinguishable from a keyboard-made one to
    the Editor's UNDO -- which is the whole point of using `journal_append` and
    not a second history format. `_store` already seeds the one commit an
    on-glass edit would have left, so this also pins that the two interleave in
    ONE timeline rather than the push starting a parallel log."""
    from runtime import moy_journal

    root = _store(tmp_path)
    h = wh.WebHost(str(root))
    for src in ("cls(2)\n", "cls(3)\n"):
        r = h.handle_http("POST", "/sync",
                          _batch({"p": "hop.moy/main.py", "t": src}))
        assert b"200" in r.split(b"\r\n")[0]
    entries = jf.entries(
        str(root / "hop.moy" / "journal" / "journal.jsonl"))
    # the seeded commit, what the file held as the push came, and the two
    assert [e["seq"] for e in entries] == [1, 2, 3, 4], entries
    # ...and they are real commits: the console's UNDO walks one back.
    assert moy_journal.journal_undo(str(root / "hop.moy"), ("main.py",))
    assert (root / "hop.moy" / "main.py").read_text() == "cls(2)\n"


def test_the_journal_a_push_writes_still_never_travels_back(tmp_path):
    """The receiving side journals; the PULL is unchanged. A board that has
    taken browser commits must not then serve their history to the next page --
    that is the 2026-08-22 decision ("the browser gets carts, not their
    history") and the receiver's own journal is not an exception to it."""
    h = _host(tmp_path)
    h.handle_http("POST", "/sync", _batch({"p": "hop.moy/main.py", "t": "z\n"}))
    body = _json(h.handle_http("GET", "/carts.json", b""))
    assert not any("journal" in k for k in body), sorted(body)


def test_sync_apply_drains_the_feeder_once_first(tmp_path):
    """On the T-Deck every one of these writes lands on the card that shares
    the panel's SPI host: the apply waits out the band in flight ONCE, before
    its first write, and holds the bus for the whole batch."""
    h = _host(tmp_path)
    before = nb._drains()
    h.handle_http("POST", "/sync", _batch(
        {"p": "hop.moy/main.py", "t": "x = 1\n"},
        {"p": "hop.moy/pmem.bin", "b": SAVES_B64}))
    assert nb._drains() == before + 1


def test_sync_shelf_refresh_fires_only_when_the_shelf_changed(tmp_path):
    """The kernel raises an event; the VM's poll turns it into the rescan."""
    root = _store(tmp_path)
    hits = []
    h = wh.WebHost(str(root), on_sync=hits.append)
    h.handle_http("POST", "/sync",
                  _batch({"p": "hop.moy/main.py", "t": "x = 2\n"}))
    h.poll()
    assert not hits, "a code edit repaints nothing on the shelf"
    h.handle_http("POST", "/sync",
                  _batch({"p": "hop.moy/manifest.json", "t": '{"title":"H2"}'}))
    h.poll()
    assert hits == [("hop.moy",)], "the event names the folder it changed"
    h.handle_http("POST", "/sync", _batch({"p": "new.moy/main.py", "t": "y"}))
    h.poll()
    assert hits[1:] == [("new.moy",)], "a cart born is a shelf change"
    h.poll()
    assert len(hits) == 2, "an event fires once"


def test_a_sync_names_each_folder_once_and_every_one_past_the_list(tmp_path):
    """The shelf re-reads only the folders a batch changed; batches between two
    polls add up, a folder named twice is read once, and folders past the
    kernel's list (MOY_WEB_SHELF_BYTES) ask for every one (None)."""
    root = _store(tmp_path)
    hits = []
    h = wh.WebHost(str(root), on_sync=hits.append)
    h.poll()            # the kernel's list is the process's: drain an earlier test's
    hits.clear()
    h.handle_http("POST", "/sync", _batch(
        {"p": "a.moy/manifest.json", "t": "{}"},
        {"p": "a.moy/cover.png", "t": "x"}))
    h.handle_http("POST", "/sync", _batch({"p": "b.moy/main.py", "t": "y"}))
    h.poll()
    assert hits == [("a.moy", "b.moy")]
    many = [{"p": "c%03d.moy/main.py" % i, "t": "z"} for i in range(40)]
    h.handle_http("POST", "/sync", _batch(*many))
    h.poll()
    assert hits[1:] == [None]
    h.handle_http("POST", "/sync", _batch({"p": "d.moy/main.py", "t": "y"}))
    h.poll()
    assert hits[2:] == [("d.moy",)], "the overflow clears with its event"


def test_the_pull_drains_the_feeder_once_not_per_file(tmp_path):
    """On the T-Deck the store is on a card sharing the panel's SPI host
    (.claude/rules/boards.md): the pull waits out the band in flight before it
    reads, once -- the card stays resident for the walk."""
    h = _host(tmp_path)
    before = nb._drains()
    _json(h.handle_http("GET", "/carts.json", b""))
    assert nb._drains() == before + 1


# ---------------------------------------------------------------------------
# GET /files.json + the files half of POST /sync -- the #108 user-files layer
# on the same endpoints (2026-08-25). moy_sync owns the batch semantics; what
# belongs here is the board's wiring: which tree a batch reaches, what the pull
# is allowed to hand out, and the storage gate around both.
# ---------------------------------------------------------------------------


def _files(tmp_path):
    """The #108 files root beside the carts one, holding both things that must
    never leave the board."""
    root = Path(wh.moy_sync.files_root(str(tmp_path / "carts")))
    (root / "Pictures").mkdir(parents=True)
    (root / "Pictures" / "sunset.moyimg").write_text("0,1,")
    (root / "Recordings" / "take_1").mkdir(parents=True)
    (root / "Recordings" / "take_1" / "part0.json").write_text("[1]")
    (root / ".history" / "drawings").mkdir(parents=True)
    (root / ".history" / "drawings" / "sunset.jsonl").write_text('{"t": "kf"}\n')
    (root / ".Trash" / "drawings").mkdir(parents=True)
    (root / ".Trash" / "drawings" / "gone.moyimg").write_text("9,")
    return root


def test_files_json_serves_the_kinds_and_nothing_else(tmp_path):
    """The same bundle shape as carts.json, kind-filtered: `.history/` is each
    side's own undo history and `trash/` is a LOCAL recovery bin, so neither
    crosses in either direction."""
    _files(tmp_path)
    h = _host(tmp_path)
    r = h.handle_http("GET", "/files.json", b"")
    assert "application/json" in _head(r)
    assert _json(r) == {"Pictures/sunset.moyimg": "0,1,",
                        "Recordings/take_1/part0.json": "[1]"}


def test_files_json_leaves_a_disc_on_the_board(tmp_path):
    """A PlayStation disc is a `.bin`, which the wire carries as bytes: the
    page a console serves pulled every one on its card, whole, in base64."""
    files = tmp_path / "files"
    (files / "Roms").mkdir(parents=True)
    (files / "Roms" / "disc.bin").write_bytes(b"\0\xff" * (512 * 1024) + b"\0")
    (files / "Roms" / "disc.img").write_bytes(b"\0" * (1024 * 1024 + 1))
    (files / "Roms" / "small.bin").write_bytes(b"\0\xff" * 1000)
    (files / "Documents").mkdir()
    (files / "Documents" / "long.txt").write_text("a line\n" * 20000)
    (files / "Documents" / "all.txt").write_text("x" * (1024 * 1024))
    got = wh.pack_store(str(files), tops=("Roms", "Documents"))
    assert sorted(k for k in got if got[k] is not None) == [
        "Documents/all.txt", "Documents/long.txt", "Roms/small.bin"]
    assert got["Roms/disc.bin"] is None and got["Roms/disc.img"] is None
    assert got["Documents/long.txt"] == "a line\n" * 20000
    # A cart's own data has no such bound.
    cart = tmp_path / "carts" / "x.moy"
    cart.mkdir(parents=True)
    (cart / "data.bin").write_bytes(b"\xff" * (1024 * 1024 + 1))
    assert "x.moy/data.bin" in wh.pack_store(str(tmp_path / "carts"))


def test_files_json_answers_on_a_board_that_has_made_nothing_yet(tmp_path):
    """An empty object, NEVER a 404: the 404 is what tells the browser this
    board predates files sync, and returning it for a store that merely holds
    no drawings would disable the push half for good."""
    h = _host(tmp_path)
    assert _json(h.handle_http("GET", "/files.json", b"")) == {}


def test_a_host_with_no_files_layer_404s_and_says_so_by_being_silent(tmp_path,
                                                                    monkeypatch):
    """A host that cannot resolve a files root (no moy_carts) gives the SAME
    answer a board flashed before files sync gives -- the page then builds no
    files watcher, and nothing retries a batch this host could only refuse."""
    monkeypatch.setattr(wh.moy_sync, "files_root", lambda root: None)
    h = wh.WebHost(str(_store(tmp_path)))
    assert b"404" in h_status(h.handle_http("GET", "/files.json", b""))
    r = h.handle_http("POST", "/sync", _batch(
        {"p": "Pictures/x.moyimg", "t": "0,"}, root="files"))
    assert b"400" in h_status(r)


def test_the_files_pull_drains_the_feeder_too(tmp_path):
    _files(tmp_path)
    h = _host(tmp_path)
    before = nb._drains()
    _json(h.handle_http("GET", "/files.json", b""))
    assert nb._drains() == before + 1


def test_sync_routes_a_files_batch_into_the_files_root(tmp_path):
    root = _store(tmp_path)
    files = _files(tmp_path)
    h = wh.WebHost(str(root))
    r = h.handle_http("POST", "/sync", _batch(
        {"p": "Pictures/sunset.moyimg", "t": "7,"}, root="files"))
    assert b"200" in r.split(b"\r\n")[0]
    assert json.loads(r.split(b"\r\n\r\n", 1)[1]) == {"ok": 1, "err": []}
    assert (files / "Pictures" / "sunset.moyimg").read_text() == "7,"
    assert not (root / "Pictures").exists(), "it must not land among the carts"


def test_sync_refuses_a_files_path_that_is_not_a_kind(tmp_path):
    root = _store(tmp_path)
    files = _files(tmp_path)
    h = wh.WebHost(str(root))
    r = h.handle_http("POST", "/sync", _batch(
        {"p": ".Trash/drawings/gone.moyimg", "t": "stolen"},
        {"p": ".history/drawings/sunset.jsonl", "t": "stolen"}, root="files"))
    body = json.loads(r.split(b"\r\n\r\n", 1)[1])
    assert body["ok"] == 0 and len(body["err"]) == 2
    assert (files / ".Trash" / "drawings" / "gone.moyimg").read_text() == "9,"


def test_a_files_batch_never_fires_the_shelf_rescan(tmp_path):
    """The launcher renders no drawings, and the Files app scans its kinds when
    it opens -- a rescan here would repaint the shelf for nothing."""
    root = _store(tmp_path)
    _files(tmp_path)
    hits = []
    h = wh.WebHost(str(root), on_sync=hits.append)
    h.handle_http("POST", "/sync", _batch(
        {"p": "Pictures/new.moyimg", "t": "0,"}, root="files"))
    assert not hits


def test_the_files_apply_drains_the_feeder_too(tmp_path):
    """Same law as the carts apply: on the T-Deck every one of these writes
    lands on the card that shares the panel's SPI host."""
    root = _store(tmp_path)
    _files(tmp_path)
    h = wh.WebHost(str(root))
    before = nb._drains()
    h.handle_http("POST", "/sync", _batch(
        {"p": "Pictures/new.moyimg", "t": "0,"}, root="files"))
    assert nb._drains() == before + 1


def _apps(tmp_path):
    """The apps' private folders beside the carts root: one app's key, the
    staged half of a write in flight beside it, and a text-looking key."""
    root = Path(wh.moy_sync.apps_root(str(tmp_path / "carts")))
    (root / "pong").mkdir(parents=True)
    (root / "pong" / "hiscore").write_bytes(b"\x00\xff7")
    (root / "pong" / "notes.txt").write_bytes(b"plain")
    (root / "pong" / "save~part").write_bytes(b"half")
    return root


def test_apps_json_serves_every_file_as_bytes_and_no_staged_write(tmp_path):
    """Every file of the apps root crosses as bytes, whatever its name, and a
    write staged on its way to its key stays home."""
    _apps(tmp_path)
    h = _host(tmp_path)
    r = h.handle_http("GET", "/apps.json", b"")
    assert "application/json" in _head(r)
    assert _json(r) == {"pong/hiscore": {"b": "AP83"},
                        "pong/notes.txt": {"b": "cGxhaW4="}}


def test_sync_routes_an_apps_batch_into_the_apps_root(tmp_path):
    root = _store(tmp_path)
    apps = _apps(tmp_path)
    h = wh.WebHost(str(root))
    r = h.handle_http("POST", "/sync", _batch(
        {"p": "pong/hiscore", "b": "AQI="}, {"p": "tetris/lines", "b": "Kg=="},
        root="apps"))
    assert json.loads(r.split(b"\r\n\r\n", 1)[1]) == {"ok": 2, "err": []}
    assert (apps / "pong" / "hiscore").read_bytes() == b"\x01\x02"
    assert (apps / "tetris" / "lines").read_bytes() == b"*"
    assert not (root / "pong").exists(), "it must not land among the carts"
    r = h.handle_http("POST", "/sync", _batch({"p": "tetris", "dc": 1},
                                              root="apps"))
    assert json.loads(r.split(b"\r\n\r\n", 1)[1])["ok"] == 1
    assert not (apps / "tetris").exists()


def test_a_served_apps_prefs_file_from_the_page_never_reaches_the_boards_disk(tmp_path):
    """An app whose service runs on the board keeps its prefs in the
    service's store, whose rows cross key by key as 'P': the page's file of
    them is taken and dropped, written, published or deleted, so a reboot
    never starts the service on the page's copy. Another app's lands."""
    from runtime import net_binding
    root = _store(tmp_path)
    apps = _apps(tmp_path)
    (apps / "moymesh").mkdir()
    (apps / "moymesh" / "%prefs").write_bytes(b"log = [1]\n")
    h = wh.WebHost(str(root))
    net_binding._serve_prefs("moymesh")
    try:
        page = base64.b64encode(b"log = [0]\n").decode()
        r = h.handle_http("POST", "/sync", _batch(
            {"p": "moymesh/%prefs", "b": page}, {"p": "pong/%prefs", "b": page},
            root="apps"))
        assert json.loads(r.split(b"\r\n\r\n", 1)[1]) == {"ok": 2, "err": []}
        assert (apps / "moymesh" / "%prefs").read_bytes() == b"log = [1]\n"
        assert (apps / "pong" / "%prefs").read_bytes() == b"log = [0]\n"
        r = h.handle_http("POST", "/sync", _batch({"p": "moymesh/%prefs", "d": 1},
                                                  root="apps"))
        assert json.loads(r.split(b"\r\n\r\n", 1)[1])["ok"] == 1
        assert (apps / "moymesh" / "%prefs").read_bytes() == b"log = [1]\n"
    finally:
        net_binding._serve_prefs(None)


def test_sync_refuses_an_apps_op_that_is_not_one_apps_bytes(tmp_path):
    """Text, a staged name, a path deeper than an app's flat folder and a
    whole-folder delete of anything but one app are each refused."""
    root = _store(tmp_path)
    apps = _apps(tmp_path)
    h = wh.WebHost(str(root))
    r = h.handle_http("POST", "/sync", _batch(
        {"p": "pong/hiscore", "t": "text"}, {"p": "pong/save~part", "b": "AA=="},
        {"p": "pong/deep/key", "b": "AA=="}, {"p": "pong/hiscore", "dc": 1},
        root="apps"))
    body = json.loads(r.split(b"\r\n\r\n", 1)[1])
    assert body["ok"] == 0 and len(body["err"]) == 4
    assert (apps / "pong" / "hiscore").read_bytes() == b"\x00\xff7"
    assert (apps / "pong" / "save~part").read_bytes() == b"half"


def test_a_host_with_no_apps_root_404s_its_pull_and_refuses_its_batch(
        tmp_path, monkeypatch):
    """A board flashed before the apps root answers so: the page then builds
    no apps watcher, and a batch that reaches it anyway is refused whole."""
    monkeypatch.setattr(wh.moy_sync, "apps_root", lambda root: None)
    h = wh.WebHost(str(_store(tmp_path)))
    assert b"404" in h_status(h.handle_http("GET", "/apps.json", b""))
    r = h.handle_http("POST", "/sync", _batch(
        {"p": "pong/hiscore", "b": "AA=="}, root="apps"))
    assert b"400" in h_status(r)


def test_an_unknown_root_is_a_bad_batch_not_a_guess(tmp_path):
    root = _store(tmp_path)
    h = wh.WebHost(str(root))
    r = h.handle_http("POST", "/sync", _batch(
        {"p": "hop.moy/main.py", "t": "x"}, root="wifi"))
    assert b"400" in r.split(b"\r\n")[0]
    assert (root / "hop.moy" / "main.py").read_text().endswith("cls(1)\n")




# -- the streamed store ------------------------------------------------------







# -- the Settings row --------------------------------------------------------

class _FakeHost:
    """The four members console.Workstation's webhost verbs use."""

    def __init__(self, fail=None):
        self.serving = False
        self.error = None
        self._fail = fail
        self.stops = 0

    def start(self):
        if self._fail:
            raise OSError(self._fail)
        self.serving = True

    def stop(self):
        self.serving = False
        self.stops += 1

    def url(self):
        return "http://192.168.1.151/"


from ws_helpers import build_ws as _ws


def _row_keys(ws):
    return [r[0] for r in ws.settings_layer._settings_rows()]


def test_the_row_appears_only_where_the_service_is_injected(tmp_path):
    """A Settings row for a thing the tier cannot do is worse than no row --
    the host has no webhost, so it must not offer one."""
    ws = _ws(tmp_path)
    assert ws.webhost is None
    assert "webhost" not in _row_keys(ws)
    ws.webhost = _FakeHost()
    assert "webhost" in _row_keys(ws)


def test_the_row_is_appended_so_existing_row_indices_do_not_move(tmp_path):
    """Settings rows are pinned by index and by frozen 320x240 pixels
    elsewhere. Gating is only safe if it APPENDS."""
    ws = _ws(tmp_path)
    before = _row_keys(ws)
    ws.webhost = _FakeHost()
    after = _row_keys(ws)
    assert after[:len(before)] == before
    assert after[-2:] == ["webhost", "paired"]


def test_the_row_shows_the_ADDRESS_not_just_ON(tmp_path):
    """The address IS the feature -- it has to be typed into a browser. A row
    reading "ON" would be telling the kid to go find the IP somewhere else."""
    ws = _ws(tmp_path)
    ws.webhost = _FakeHost()
    assert ws.web.label() == "OFF"
    ws.web.toggle()
    assert ws.web.serving() is True
    assert ws.web.label() == "192.168.1.151"   # scheme stripped
    ws.web.toggle()
    assert ws.web.serving() is False
    assert ws.web.label() == "OFF"


def test_a_failed_start_shows_its_reason_and_does_not_raise(tmp_path):
    """Starting touches WiFi, which fails slowly and in ways nobody can act on
    from a Settings screen. A raised exception would take the console down from
    a toggle; the row is this feature's only surface, so it carries the news."""
    ws = _ws(tmp_path)
    ws.webhost = _FakeHost(fail="no wifi")
    ws.web.toggle()
    assert ws.web.serving() is False
    assert ws.web.why() == "Can't start: no wifi"


def test_the_verbs_are_safe_with_no_service(tmp_path):
    ws = _ws(tmp_path)
    assert ws.web.serving() is False
    assert ws.web.label() == "OFF"
    ws.web.toggle()                     # must not raise




# -- the board parity the shared webhost exists to protect -------------------


def test_make_webhost_reads_the_wifi_service_lazily():
    """`ws.wifi` is attached by build_console, which has not run when a
    board builds this -- so binding the service at construction time would
    capture None forever. The dial reads it when the switch turns."""
    dialled = []

    class _Wlan:
        def connect(self, ssid, pw):
            dialled.append(ssid)

    class _Store:
        def load_wifi(self, root):
            return [{"ssid": "home", "password": "x"}, {"ssid": "other"}]

    class _Wifi2:
        _store = _Store()
        _root = "/r"
        wlan = _Wlan()

    class _WS:
        wifi = None

    ws = _WS()
    host = cw.make_webhost(ws, "/moy/carts", "/moy/web")
    ws.wifi = _Wifi2()                    # attached AFTER construction
    assert host._dial() is True and dialled == ["home"]


# The web dir a board passes is named for the STORAGE it lives on, never for
# the board (moy_webhost's constants say why): the T-Deck's copy goes on its
# SD, the P4 has no card, and the Guition -- which does have a slot -- still
# stages the pushed bundle on the internal VFS.
BOARDS = (
    "lilygo_t_deck_plus_mainline",
    "esp32_p4_wifi6_touch_lcd_7b",
    "guition_jc3248w535",
    "guition_jc8012p4a1c",
)


@pytest.mark.parametrize("board", BOARDS)
def test_every_board_injects_the_web_console(board):
    """THE PIN FOR THIS WHOLE CLASS OF BUG.

    The web console shipped on the P4 with every shared piece already in place
    -- moy_webhost, the Settings row, the console verbs, all staged from one
    source -- and the T-Deck still did not have the feature, because the single
    per-board injection was never written for it. Nothing failed: the row is
    capability-gated on `ws.webhost`, so the board just quietly did not offer
    it, and no test could tell the difference between "not wired" and "not
    supported".

    So the assertion is on the INJECTION, per board, by name. A new board that
    stages every shared module and forgets this line fails here instead of
    shipping a console that silently cannot be reached.
    """
    src = runtime_text(ROOT / "firmware" / board / "modules" / "moy_runtime.py")
    assert "make_webhost(" in src, "%s never builds a WebHost" % board
    assert "ws.webhost" in src, "%s never attaches one to the console" % board




def test_no_board_grows_a_private_link_wait():
    """It was a 25-line closure in the P4's run_desktop. Writing it per board is
    precisely how the T-Deck went without the feature; the link is moy_ota's
    one polled dial, and the boards must not grow private copies of it."""
    for board in BOARDS:
        src = runtime_text(ROOT / "firmware" / board / "modules" / "moy_runtime.py")
        assert "DIAL_MS" not in src, "%s re-grew a private link budget" % board
        assert "def _web_online" not in src, "%s re-grew a private link wait" % board


# ---------------------------------------------------------------------------
# THE BROWSER CONSOLE (#197, #256): the pairing link, the switch that serves
# in the background while the glass stays live, the connection screen, and
# PLAY ON DEVICE -- see runtime/system/web_console.py.
# ---------------------------------------------------------------------------


class _ModeHost(_FakeHost):
    """_FakeHost plus the member wasm mode reads: a paired url, a fresh token
    after its `#` as the kernel's (moy_wc_url) carries one."""

    QR = "#t=Mk9yQ3hTbFdQSEV4dkZq&b=xZ7aKq2bYEo"

    def paired_url(self):
        return self.url() + self.QR if self.serving else ""


def _mode_ws(tmp_path):
    ws = _ws(tmp_path)
    ws.webhost = _ModeHost()
    return ws


# -- the sign-in's folder and the paired link --------------------------------

def test_the_sign_in_folder_is_read_at_START_not_at_construction(tmp_path):
    """Boards build the webhost before the store is mounted, so a folder
    captured at construction could name the internal store's system folder on
    a console that then booted on its card. make_webhost reads it at start, as
    `passwd` does (ssh_service.system_dir)."""
    seen = []
    carts = tmp_path / "sd" / "moybyte" / "carts"
    carts.mkdir(parents=True)

    class _WS:
        wifi = None
        carts_root = None
        carts = None

        def launch_named(self, name):
            return None

    w = _WS()
    real = cw._system_dir
    cw._system_dir = lambda ws: (seen.append(1), real(ws))[1]
    try:
        host = cw.make_webhost(w, str(carts), port=0)
        assert not seen and host.auth is None, "make_webhost read the folder at construction"
        w.carts_root = str(carts)
        host.start(ip="10.0.0.7")
        assert seen and host.auth == str(tmp_path / "sd" / "moybyte" / "system")
        assert len(nb.web_auth(host.auth)) == 32, "the sign-in has no board id"
    finally:
        cw._system_dir = real
        host.stop()


def test_the_paired_url_carries_a_fresh_token_and_the_board_id(serving, tmp_path):
    """What the QR encodes and SHOW ADDRESS reveals: the address, then after
    its `#` a single-use token and the first 8 bytes of the board's id, both
    base64url (a version-4 QR, moy_qr's limit). A fragment never reaches a
    server or a log, and the page drops it on load."""
    import re
    system = tmp_path / "system"
    system.mkdir()
    h = serving(auth=str(system))
    for _ in range(200):
        h.poll()
        if h.paired_url() != h.url():
            break
        time.sleep(0.005)
    one, two = h.paired_url(), h.paired_url()
    shape = r"^http://127\.0\.0\.1:%d/#t=[A-Za-z0-9_-]{22}&b=[A-Za-z0-9_-]{11}$" % h.port
    assert re.match(shape, one) and re.match(shape, two), (one, two)
    assert one.split("#")[1].split("&")[0] != two.split("#")[1].split("&")[0]
    assert one.split("&b=")[1] == two.split("&b=")[1]
    assert len(one) <= 78, "past the QR's version-4 bytes"


def test_a_host_without_a_sign_in_pairs_with_a_bare_url(tmp_path):
    host = wh.WebHost(str(tmp_path / "carts"))
    host.ip = "10.0.0.5"
    assert host.paired_url() == "http://10.0.0.5/"


def test_the_url_spells_the_port_unless_it_is_the_default(tmp_path):
    """The 2026-08-29 move to port 80 is a rule about the port's IDENTITY, not
    about whether one was passed.

    Omitting `:80` is the whole point (five characters off an address a kid
    scans, one QR version). Omitting anything else would hand a browser a url
    that goes to port 80 -- so the host dev twin's 8321, and every explicit
    port a test or a deployment picks, must still render."""
    assert wh.DEFAULT_PORT == 80
    host = wh.WebHost(str(tmp_path / "carts"))
    host.ip = "10.0.0.5"
    assert host.port == 80
    assert host.url() == "http://10.0.0.5/"
    other = wh.WebHost(str(tmp_path / "carts"),
                       port=8321)
    other.ip = "10.0.0.5"
    assert other.url() == "http://10.0.0.5:8321/"


# -- the switch --------------------------------------------------------------

def test_turning_the_switch_on_serves_and_shows_how_to_pair_and_off_stops(tmp_path):
    """The browser console is a background service, as SSH is (owner,
    2026-11-10, #256): the switch on serves and shows the connection screen,
    kept across a reboot; off stops it and keeps that too."""
    import web_console
    ws = _mode_ws(tmp_path)
    assert not ws.web.switched_on(), "off until turned on"
    ws.web.toggle()
    assert ws.web.serving() and ws.wm.top_kind() == "webconsole"
    assert ws.system.get(web_console.SWITCH) is True
    ws.web.toggle()
    assert not ws.web.serving() and ws.wm.top_kind() != "webconsole"
    assert ws.system.get(web_console.SWITCH) is False


def test_the_glass_stays_live_while_it_serves(tmp_path):
    """Leaving the connection screen leaves the server serving, and the
    launcher and a cart are the glass's again: nothing re-routes home to it."""
    ws = _mode_ws(tmp_path)
    ws.open_settings()
    ws.web.toggle()
    ws.web.leave()
    assert ws.web.serving() and ws.wm.top_kind() == "settings"
    ws.home.go_home()
    assert ws.wm.top_kind() == "launcher" and ws.web.serving()
    assert ws.home.launch_named("Star Catcher") == "Star Catcher"
    ws.spine.exit_to_caller()
    assert ws.wm.top_kind() == "launcher" and ws.web.serving()


def test_the_switch_starts_at_boot_without_a_screen(tmp_path):
    """A console whose switch is on serves from its first frame and shows
    nothing: the screen is for a person who just turned it on."""
    import web_console
    ws = _mode_ws(tmp_path)
    ws.system.set(web_console.SWITCH, True)
    ws.boot_services()
    assert ws.web.serving() and ws.wm.top_kind() != "webconsole"


def test_the_settings_row_is_a_switch_and_services_lists_it(tmp_path):
    """Settings' Browser console row is the switch, and Services' row the
    same switch: either turns the server on and off."""
    import console_services as CS
    ws = _mode_ws(tmp_path)
    row = [r for r in CS.listed(ws) if r["id"] == CS.WEB]
    assert row and row[0]["on"] is False and row[0]["group"] == CS.CONSOLE
    CS.turn(ws, CS.WEB, True)
    assert ws.web.serving() and ws.wm.top_kind() != "webconsole", \
        "Services turned it on and left its page"
    assert [r["on"] for r in CS.listed(ws) if r["id"] == CS.WEB] == [True]
    CS.turn(ws, CS.WEB, False)
    assert not ws.web.serving() and not ws.web.switched_on()


def test_a_failed_start_shows_no_screen(tmp_path):
    """The failure's reason is readable in exactly one place -- the Settings row
    -- so a start that could not bring WiFi up must leave the kid looking at
    it, not at a connection screen for a console nobody can reach."""
    ws = _ws(tmp_path)
    ws.webhost = _ModeHost(fail="no wifi")
    ws.open_settings()
    ws.web.toggle()
    assert ws.wm.top_kind() == "settings"
    assert ws.web.why() == "Can't start: no wifi"


def test_a_failed_start_is_a_whole_line_under_the_settings_row(tmp_path):
    """A dead end (docs/os_voice_v1.md §5): the row stays the way to try
    again, and the line under it says the refusal and its cause whole, never
    cut to the row's width; a start that works takes the line away."""
    import settings_rows        # the console's own module object, as it imports it
    cause = "the station did not join MoyNet-5G-Long-Name in 20 s (no beacon)"
    ws = _ws(tmp_path)
    ws.webhost = _ModeHost(fail=cause)
    ws.open_settings()
    ws.web.toggle()
    for _ in range(3):
        ws.mark_dirty()
        ws.frame(1 / 30)
    assert settings_rows.s.web_word == "Off"
    assert settings_rows.s.web_why == "Can't start: " + cause
    ws.webhost._fail = None
    ws.web.toggle()
    for _ in range(3):
        ws.mark_dirty()
        ws.frame(1 / 30)
    assert ws.web.serving() and ws.web.why() == "", "a start that works takes the line away"


def test_wasm_mode_holds_the_radio_and_lets_it_go_with_the_socket(tmp_path):
    """The radio is a LEASE (2026-09-07): off unless something holds it, and
    the web console is the holder this whole feature exists for. The row ON
    takes it before the host binds; the row OFF lets it go -- at once for a
    host that stops at once (this fake, a bare stop), and only when the SOCKET
    closes for one saying goodbye (the test after this one)."""
    ws = _mode_ws(tmp_path)
    assert ws.wifi.radio is False
    ws.web.toggle()
    assert ws.web.serving() and "web" in ws.leases.holders()
    assert ws.wifi.radio is True
    ws.web.toggle()
    assert not ws.web.serving()
    assert ws.leases.holders() == [] and ws.wifi.radio is False


def test_a_failed_start_holds_no_radio(tmp_path):
    """A start that could not bring WiFi up leaves the kid in Settings reading
    why -- with the radio OFF, because a lease nobody is using is the bug the
    lease exists to prevent."""
    ws = _ws(tmp_path)
    ws.webhost = _ModeHost(fail="no wifi")
    ws.open_settings()
    ws.web.toggle()
    assert ws.web.why() == "Can't start: no wifi"
    assert ws.leases.holders() == [] and ws.wifi.radio is False


def test_the_goodbye_window_keeps_the_radio_until_the_socket_closes(tmp_path):
    """The page's last round trip rides the link. `serving` drops at once when
    the row is switched off, but the socket lingers for the closing window --
    and so must the radio, or the goodbye is said into a dead radio and the
    page gets the vanished-board panel this window was written to prevent.
    `make_webhost` wires the release to the host's own `on_stop`, which the
    kernel's STOPPED event fires."""
    ws = _ws(tmp_path)
    h = wh.WebHost(str(_store(tmp_path)), port=0,
                   on_stop=lambda: ws.spine.wifi_release("web"))
    h.update = None
    ws.webhost = h
    ws.spine.wifi_hold("web")
    h.start(ip="10.0.0.5")
    ws.web.show()

    ws.web.stop()                   # the connection screen's TURN OFF
    assert h.serving is False and h.closing == "off"
    assert ws.wm.top_kind() != "webconsole"
    assert "web" in ws.leases.holders(), "let go before the goodbye was said"
    assert ws.wifi.radio is True

    nb._skew_clock(4990)
    h.poll()
    assert "web" in ws.leases.holders()
    nb._skew_clock(20)
    h.poll()
    assert h.closing is None
    assert ws.leases.holders() == [] and ws.wifi.radio is False


def test_every_board_wires_the_release_to_the_socket(tmp_path):
    """make_webhost is the ONE injection every board takes, so the lease's
    release lives there and not in four board files."""
    ws = _ws(tmp_path)
    h = cw.make_webhost(ws, str(_store(tmp_path)), port=free_port())
    ws.spine.wifi_hold("web")
    h.start(ip="127.0.0.1")
    assert h.serving
    h.stop()                                # a bare stop: the socket is gone
    assert ws.leases.holders() == [] and ws.wifi.radio is False


def test_the_connection_screen_claims_every_event(tmp_path):
    """A full-screen surface that let events through would route them to a
    launcher the kid cannot see."""
    ws = _mode_ws(tmp_path)
    ws.web.toggle()
    layer = ws.content_layer()
    assert layer.id == "webconsole" and layer.domain == "system"
    assert layer.handle_pointer(0, 0, False) is True
    assert layer in ws.wm.draw_stack()


def test_the_connection_screen_is_static_so_the_redraw_gate_closes(tmp_path):
    """#44: nothing here animates, so an idle connection screen costs the board
    zero painted frames -- and it may sit on a desk for an hour."""
    ws = _mode_ws(tmp_path)
    ws.web.toggle()
    ws.frame(1 / 30.0)
    ws.splash_until = None                  # the boot logo animates on its own
    settle_badges(ws)
    ws.toast_until = 0
    ws.frame_state.dirty = False
    ws.pointer.visible = False
    ws.last_ptr = ws.ptr_state()
    assert ws.animating(1 / 30.0) is False, "the connection screen animates"
    assert ws._needs_redraw(1 / 30.0) is False


class _Back:
    """One frame's input with B pressed."""

    last_key = 0

    def steps(self, n):
        return int(bool(self.pressed(n)))

    def pressed(self, n):
        return n == "b"


def _turn_off_by_its_button(ws):
    """Under touch the page carries Turn off as a button: a press and its
    release on it."""
    from runtime import ui_draw
    ui = ws.web.ui
    ui_draw.input_kind("touch")
    try:
        ws.mark_dirty()
        ws.frame(1 / 30.0)
        x, y, w, h = ui.host.box("turn_off")
        ui.handle_pointer(x + 2, y + 2, True)
        for _ in range(2):                   # the press, then its release
            ws.mark_dirty()
            ws.frame(1 / 30.0)
    finally:
        ui_draw.input_kind("keys")


def test_the_page_always_shows_the_address_and_how_to_sign_in(tmp_path, monkeypatch):
    """The look's type fits the address and the sign-in's one sentence beside
    the code, so the page shows them always (docs/history/look_2026-10.md step
    33). The token stays in the code: it is a credential, never shown as text."""
    from ui_said import said as saying
    ws = _mode_ws(tmp_path)
    ws.web.toggle()
    ws.mark_dirty()
    with saying() as got:
        ws.frame(1 / 30.0)
    said = [(e[1], e[2]) for e in got if e[0] == "label"]
    url = ws.web.url()
    host = url.replace("http://", "").split("#")[0]
    assert (host.rstrip("/"), "mono") in said
    assert (ws.web.sign_in_hint(), "caption") in said
    assert not any("#t=" in t for t, _f in said if isinstance(t, str))


def test_back_leaves_and_the_turn_off_button_turns_it_off(tmp_path):
    """Back (K on the T-Deck, Esc, B) goes back to Settings with the server
    serving on; the page's Turn off button turns the switch off."""
    ws = _mode_ws(tmp_path)
    ws.open_settings()
    ws.web.toggle()
    ws.web.ui.handle_input(_Back())
    assert ws.web.serving() is True and ws.wm.top_kind() == "settings"
    ws.web.show()
    _turn_off_by_its_button(ws)
    assert ws.web.serving() is False and not ws.web.switched_on()
    assert ws.wm.top_kind() == "settings"


def test_turn_off_still_turns_OFF_when_the_host_died_underneath(tmp_path):
    """The one state a plain toggle gets wrong. If the socket stopped from
    somewhere else, `toggle_webhost` reads "not serving" and STARTS it -- a
    way out that turns it on, on the one screen whose whole job is being the
    way out."""
    import web_console_ui
    ws = _mode_ws(tmp_path)
    ws.open_settings()
    ws.web.toggle()
    ws.webhost.stop()                        # the host dies under the screen
    assert ws.web.serving() is False and ws.wm.top_kind() == "webconsole"
    ws.web.ui.page().run(web_console_ui.turn_off, action="turn_off")
    assert ws.web.serving() is False, "turning it off restarted the host"
    assert ws.wm.top_kind() == "settings"


def test_the_qr_encodes_the_paired_url(tmp_path):
    """The screen draws what `web_console_url` says -- not a cached or
    reconstructed address -- and re-encodes only when it changes."""
    from runtime import moy_qr
    ws = _mode_ws(tmp_path)
    ws.web.toggle()
    url = ws.web.url()
    first = ws.web.ui.matrix(url)
    assert first == moy_qr.encode(url)
    assert ws.web.ui.matrix(url) is first, "re-encoded an unchanged url"
    assert ws.web.ui.matrix("http://10.0.0.9/#t=AAAAAAAAAAAAAAAAAAAAAA&b=AAAAAAAAAAA") != first


def test_the_desk_stays_home_while_it_serves(tmp_path):
    """On the windowed tier the switch leaves the desk where it is: the
    connection screen comes and goes over it, and the desk is home."""
    from ws_helpers import build_desktop_ws
    ws = build_desktop_ws(tmp_path)
    ws.webhost = _ModeHost()
    ws.home.open_desk()
    ws.web.toggle()
    assert ws.wm.top_kind() == "webconsole"
    ws.web.leave()
    ws.home.go_home()
    assert ws.wm.desk_open() is True and ws.web.serving()
    ws.web.toggle()
    assert ws.wm.desk_open() is True, "the desk is home on this tier"
    assert "webconsole" not in ws.wm.stack.kinds()


# -- PLAY ON DEVICE ----------------------------------------------------------

def test_run_plays_the_named_cart_on_the_glass(tmp_path):
    """The whole protocol is a cart NAME. The answer carries the TITLE that
    actually started, because the page sent a name it guessed at."""
    seen = []
    host = wh.WebHost(str(tmp_path / "carts"),
                      on_run=lambda name: (seen.append(name), "Star Catcher")[1])
    r = host.handle_http("POST", "/run", b'{"cart": "star_catcher"}')
    assert b"200" in r.split(b"\r\n")[0]
    assert json.loads(r.split(b"\r\n\r\n", 1)[1]) == {"run": "Star Catcher"}
    assert seen == ["star_catcher"]


def test_run_answers_404_for_a_cart_this_board_does_not_have(tmp_path):
    host = wh.WebHost(str(tmp_path / "carts"),
                      on_run=lambda n: None)
    assert b"404" in h_status(host.handle_http("POST", "/run", b'{"cart":"x"}'))


def test_run_answers_501_where_there_is_no_console_behind_it(tmp_path):
    """The dev server and the CI harness serve the store with no glass. 501 and
    not 404, because a page reads 404 as "no such endpoint" and would stop
    offering the button against a board that simply has no runner."""
    host = wh.WebHost(str(tmp_path / "carts"))
    assert b"501" in h_status(host.handle_http("POST", "/run", b'{"cart":"x"}'))


def test_run_refuses_a_body_that_is_not_a_json_object(tmp_path):
    host = wh.WebHost(str(tmp_path / "carts"),
                      on_run=lambda n: "X")
    for body in (b"junk", b"[1,2]", b'"hop"', b""):
        assert b"400" in h_status(host.handle_http("POST", "/run", body)), body


def test_run_refuses_an_empty_cart_name_without_launching(tmp_path):
    """`{"cart": null}` / "" must NOT reach the console -- launch_named("")
    runs the FIRST cart (the serial `run` with no arg), so a malformed PLAY ON
    DEVICE would otherwise start a random game. Refused before on_run fires."""
    launched = []
    host = wh.WebHost(str(tmp_path / "carts"),
                      on_run=lambda n: (launched.append(n), "X")[1])
    for body in (b'{"cart": null}', b'{"cart": ""}', b'{"cart": "   "}', b'{}'):
        assert b"400" in h_status(host.handle_http("POST", "/run", body)), body
    assert launched == [], "on_run fired for an empty name: %r" % launched


def test_a_crashing_launch_is_a_500_not_a_dead_request(tmp_path):
    """`handle_http` runs inside the frame loop's tail. An exception escaping
    here would take the poll down, and with it the browser's whole session."""
    def boom(name):
        raise RuntimeError("nope")

    host = wh.WebHost(str(tmp_path / "carts"), on_run=boom)
    assert b"500" in h_status(host.handle_http("POST", "/run", b'{"cart":"x"}'))


def test_the_launch_runs_inside_the_storage_gate(tmp_path):
    """Opening a cart reads its manifest, code, sheet and pmem off the store.
    On the T-Deck that is the card sharing the panel's SPI host, and this runs
    at the FRAME TAIL where a painted frame's flush may still be shipping --
    the documented Cache/MMU panic, same law as the sync apply."""
    depth = [0]
    entries = []

    def gate(fn):
        depth[0] += 1
        entries.append(1)
        try:
            return fn()
        finally:
            depth[0] -= 1

    inside = []
    host = wh.WebHost(str(tmp_path / "carts"),
                      with_sd=gate,
                      on_run=lambda n: (inside.append(depth[0]), "X")[1])
    host.handle_http("POST", "/run", b'{"cart": "hop"}')
    assert inside == [1], "the launch ran outside the storage gate"
    assert len(entries) == 1


def test_get_sync_is_the_capability_marker(tmp_path):
    """How a page tells a BOARD from a static host: moybyte.com, an export and
    a plain file server all 404 this, and the page then offers neither PLAY ON
    DEVICE nor a sync loop against a wall."""
    h = _host(tmp_path)
    r = h.handle_http("GET", "/sync", b"")
    assert b"200" in h_status(r)
    assert json.loads(r.split(b"\r\n\r\n", 1)[1]) == {
        "sync": 1, "page": None, "pack": None, "local": 0}


def test_get_sync_names_the_digests_the_loader_checks(tmp_path, baked):
    """The loader (docs/web_console_online_2026-11.md §3) runs only bytes whose
    sha256 is `pack`, the whole file the image names; `page` is the body's,
    the pack's identity, and `local` says the board serves its own copy."""
    path = baked({"index.html.gz": b"\x1f\x8bpage"})
    data = open(path, "rb").read()
    h = _host(tmp_path)
    doc = _json(h.handle_http("GET", "/sync", b""))
    assert doc == {"sync": 1, "page": hashlib.sha256(data[4096:]).hexdigest(),
                   "pack": hashlib.sha256(data).hexdigest(), "local": 1}
    os.remove(path)
    h.handle_http("GET", "/", b"")             # the root reads the store again
    assert _json(h.handle_http("GET", "/sync", b""))["local"] == 0


def test_the_whole_pack_is_served_under_the_page_s_prefix(tmp_path, baked):
    """The board's own copy, one of the loader's sources (§4): the file as
    the add-on holds it, kept for good under the page's digest."""
    path = baked({"index.html.gz": b"\x1f\x8bpage", "worker.js.gz": b"\x1f\x8bw"})
    data = open(path, "rb").read()
    tag = os.path.basename(os.path.dirname(path))[len("web_console_"):-len(".moy")]
    r = _host(tmp_path).handle_http("GET", "/p/%s/moybyte_web.pack" % tag, b"")
    assert b"200" in h_status(r) and "immutable" in _head(r)
    assert "Content-Encoding" not in _head(r)
    assert r.split(b"\r\n\r\n", 1)[1] == data


@pytest.mark.parametrize("online", [True, False])
def test_the_loader_is_the_root_of_a_board_whose_console_is_online(tmp_path, baked,
                                                                    online):
    """An online board's `/` is the loader, gzipped and asked for again each
    time; every board serves it at /loader.html, and a board that keeps its
    copy still sends `/` to the page's own address."""
    baked({"index.html.gz": b"\x1f\x8bpage"})
    gz = gzip.compress(b"<!doctype html>loader")
    nb._serve_loader(gz, online)
    try:
        h = _host(tmp_path)
        paths = ("/loader.html", "/", "/?x=1") if online else ("/loader.html",)
        for path in paths:
            r = h.handle_http("GET", path, b"")
            assert b"200" in h_status(r), path
            head = _head(r)
            assert "Content-Encoding: gzip" in head and "no-cache" in head
            assert r.split(b"\r\n\r\n", 1)[1] == gz
        if not online:
            assert b"302" in h_status(h.handle_http("GET", "/", b""))
    finally:
        nb._serve_loader(b"", False)


def test_the_real_loader_is_served_whole(tmp_path, baked):
    """The loader an image carries (gen_web_blob.loader_gz, the build's own
    bytes) comes back from /loader.html byte for byte: the host stand-in
    holds it whole, never a short or empty copy."""
    from tools import gen_web_blob
    baked({"index.html.gz": b"\x1f\x8bpage"})
    gz = gen_web_blob.loader_gz(["https://mirror.example/console/"])
    assert len(gz) > 8192, len(gz)
    nb._serve_loader(gz, True)
    try:
        r = _host(tmp_path).handle_http("GET", "/loader.html", b"")
        assert b"200" in h_status(r)
        body = r.split(b"\r\n\r\n", 1)[1]
        assert body == gz
        assert gzip.decompress(body).startswith(b"<!doctype html>")
    finally:
        nb._serve_loader(b"", False)


def test_a_loader_larger_than_the_host_holds_is_refused():
    """Too large a loader raises rather than serving a cut or empty one."""
    with pytest.raises(ValueError):
        nb._serve_loader(b"\0" * (1 << 20), True)


def test_the_405_still_names_where_writes_go(tmp_path):
    """Both write endpoints, so a wrong method reads as a wrong verb rather
    than a wrong url."""
    h = _host(tmp_path)
    r = h.handle_http("PUT", "/run", b"{}")
    assert b"405" in h_status(r)
    assert b"/sync" in r and b"/run" in r




# -- the cart-name lookup, and the exit that comes back here -----------------

def test_launch_named_takes_a_title_or_a_folder(tmp_path):
    """The browser knows a cart by its TITLE (that is what rides every frame
    payload); a human at a serial prompt types part of a folder name. Both are
    accepted."""
    ws = _ws(tmp_path)
    for name in ("Star Catcher", "star_catcher", "moybyte.star_catcher.moy",
                 "star catch"):
        assert ws.home.launch_named(name) == "Star Catcher", name
        ws.home.go_home()
    assert ws.home.launch_named("no such cart anywhere") is None


def test_launch_named_prefers_an_exact_match_to_a_partial_one(tmp_path):
    """A cart whose title is a substring of another's must still be reachable
    by its own name."""
    ws = _ws(tmp_path)
    titles = [c["title"] for c in ws.launcher.items if c.get("path")]
    for t in titles:
        assert ws.home.launch_named(t) == t, titles
        ws.home.go_home()


def test_launch_named_survives_a_name_that_is_not_a_string(tmp_path):
    """The name comes off a JSON body a browser wrote, so it is a string only
    by convention -- and this runs at the frame loop's tail, where a TypeError
    takes the poll down with the whole session."""
    ws = _ws(tmp_path)
    for junk in (7, 3.5, True, {"a": 1}, ["x"]):
        assert ws.home.launch_named(junk) is None, junk
        assert ws.wm.top_kind() == "launcher", junk
    # None is not junk -- it is the dev channel's `run` with no argument, which
    # plays the first real cart.
    assert ws.home.launch_named(None) is not None


def test_launch_named_never_picks_a_pseudo_tile(tmp_path):
    """The pinned Make/+New cards carry no store path; running one would open
    an editor at a browser's request."""
    ws = _ws(tmp_path)
    title = ws.home.launch_named("")
    assert title and any(c.get("path") and c["title"] == title
                         for c in ws.launcher.items)


def test_a_cart_launched_from_the_browser_exits_to_its_caller(tmp_path):
    """PLAY ON DEVICE runs the cart on the glass, whose exit is the glass's
    own (the launcher), the host serving on."""
    ws = _mode_ws(tmp_path)
    ws.web.toggle()
    ws.web.leave()
    ws.home.go_home()
    assert ws.home.launch_named("Star Catcher") == "Star Catcher"
    assert ws.wm.top_kind() == "desktop", "the cart did not start"
    ws.spine.exit_to_caller()
    assert ws.wm.top_kind() == "launcher"
    assert ws.web.serving() is True, "the exit stopped the host"


def test_the_dev_channel_run_uses_the_same_lookup():
    """ONE author for the cart lookup: a name that works over serial works from
    the page, and neither can grow its own idea of what a cart is called."""
    src = runtime_file("dev_channel.py").read_text()
    assert "ws.home.launch_named(" in src
    assert "ws.home.launch_selected()" not in src, "the dev channel re-grew a lookup"


# -- the goodbye ------------------------------------------------------------
#
# A board that is going away ON PURPOSE -- WEB CONSOLE switched off, or an
# update about to reboot -- looks exactly like an unplugged one from the far
# end, because stop() just closed the socket. The page has carried an
# "expected" kind for this since the surface was written and NOTHING in the
# system could produce it, so every deliberate shutdown reached a reader as the
# vanished-board panel with its data-loss warning. Reported from a P4 session,
# 2026-08-30.


def test_a_stop_with_a_reason_keeps_answering_to_give_it(tmp_path):
    h = _host(tmp_path)
    h.start(ip="10.0.0.5")
    h.stop(why="off")
    assert h.serving is False, (
        "`serving` is the console's notion of the feature being ON -- the row "
        "reads it, so holding it true would show the switch on for the whole "
        "window after it was turned off")
    assert h.closing == "off", "the socket has to outlive `serving` to say why"
    r = h.handle_http("GET", "/carts.json", b"")
    assert b"503" in r.split(b"\r\n")[0]
    assert json.loads(r.split(b"\r\n\r\n", 1)[1]) == {"error": "closing",
                                                     "why": "off"}


def test_the_goodbye_outranks_the_sign_in(tmp_path):
    """Deliberately ahead of the gate. A page that never signed in still
    deserves to know the console was switched off rather than be left to
    decide it vanished -- and this says nothing except that somebody turned it
    off."""
    system = tmp_path / "system"
    system.mkdir()
    h = _host(tmp_path, auth=str(system))
    h.start(ip="10.0.0.5")
    h.stop(why="off")
    r = h.handle_http("GET", "/carts.json", b"")
    assert json.loads(r.split(b"\r\n\r\n", 1)[1])["error"] == "closing"


def test_the_window_closes_the_socket_when_it_expires(tmp_path):
    stopped = []
    h = _host(tmp_path, on_stop=lambda: stopped.append(1))
    h.start(ip="10.0.0.5")
    h.stop(why="off")
    nb._skew_clock(4990)
    h.poll()
    assert h.closing == "off", "closed early -- the page may not have asked yet"
    assert not stopped
    nb._skew_clock(20)
    h.poll()
    assert h.closing is None and h.serving is False
    assert stopped == [1], "the socket closed and nobody let the radio go"


def test_a_bare_stop_still_closes_at_once(tmp_path):
    """What a teardown and an error path want: no window, no waiting. The
    goodbye is opt-in, so nothing that used to stop instantly now lingers."""
    h = _host(tmp_path)
    h.start(ip="10.0.0.5")
    h.stop()
    assert h.serving is False and h.closing is None
    assert b"200" in h_status(h.handle_http("GET", "/sync", b""))


def test_starting_again_cancels_the_goodbye(tmp_path):
    """Toggled off and straight back on inside the window. A host left
    `closing` would answer 503 to everything while its Settings row said ON."""
    h = _host(tmp_path)
    h.start(ip="10.0.0.5")
    h.stop(why="off")
    assert h.closing == "off"
    h.start(ip="10.0.0.5")
    assert h.closing is None and h.serving is True
    r = h.handle_http("GET", "/carts.json", b"")
    assert b"503" not in h_status(r)


def test_the_frame_loop_keeps_polling_a_host_that_is_saying_goodbye():
    """The half that makes the window real. `serving` goes false at once so the
    row and the glass follow the tap; the socket outlives it by a few seconds
    purely to answer. Polling only on `serving` would leave nobody to answer,
    which is the bug the window exists to fix: the kernel loop's service bit
    for the webhost is up while the switch is not OFF OR the socket still
    listens (its goodbye window)."""
    board = (ROOT / "native" / "moy_kernel" / "moy_loop_board.c").read_text(
        encoding="utf-8")
    svc = board[board.index("static uint32_t b_services(void) {"):]
    svc = svc[:svc.index("\n}\n")]
    assert "if (wc.state != MOY_WC_OFF || web.listening) {" in svc
    assert "bits |= MOY_SVC_WEB;" in svc


def test_turning_the_row_off_still_stops_a_host_that_cannot_take_a_reason():
    """`toggle` turns any failure into the row's label, so a host with the older
    no-argument `stop()` would raise TypeError, be swallowed, and NOT STOP --
    a row saying ON over a console the kid just switched off. The stop is
    unconditional; the goodbye is the optional part."""
    from runtime.web_console import WebConsole

    class Old:
        stopped = False

        def stop(self):                  # no `why`
            Old.stopped = True

    WebConsole._stop_saying_why(Old(), "off")
    assert Old.stopped, "an older host was left running"

    seen = {}

    class New:
        def stop(self, why=None):
            seen["why"] = why

    WebConsole._stop_saying_why(New(), "off")
    assert seen["why"] == "off", "a host that CAN take a reason must get one"


def test_keep_alive_feeds_an_armed_watchdog_and_leaves_an_unarmed_one(
        monkeypatch):
    """A wait that holds the frame on purpose (a connect's poll), unfed past
    the kernel's task watchdog, reset the Guition S3. Fed only when the
    frame loop armed it: the first feed would subscribe."""
    import types
    sys.path.insert(0, str(MODULES))
    import moy_ota
    for armed in (True, False):
        fed = []
        k = types.SimpleNamespace(watchdog=lambda: (armed, 5000, 0, 0),
                                  feed=lambda: fed.append(1))
        monkeypatch.setitem(sys.modules, "moy_kernel", k)
        for _ in range(4):
            moy_ota.keep_alive()
        assert (len(fed) == 4) is armed, (armed, fed)


# -- the switch never waits (native/moy_net/moy_webconsole.c) -------------------


def test_a_start_with_no_link_returns_at_once_and_the_poll_brings_it_on(tmp_path):
    """A start used to hold the frame until the link came, past the task
    watchdog on a board with no reachable network. The switch returns JOINING,
    and the frame's poll binds once the kernel's link has an address."""
    seen = []
    nb._link(None)
    h = wh.WebHost(str(_store(tmp_path)), port=free_port(),
                   on_serving=lambda: seen.append("up"))
    try:
        t0 = time.time()
        h.start()
        assert time.time() - t0 < 0.5
        assert h.joining and not h.serving
        h.poll()
        assert h.joining and seen == []
        nb._link("192.168.4.9")
        h.poll()
        assert h.serving and seen == ["up"]
        assert h.url() == "http://192.168.4.9:%d/" % h.port
        assert nb.wc_url(True).startswith("http://192.168.4.9:")
    finally:
        h.stop()
        nb._link(None)


WC_JOIN_MS = 30000          # moy_net.h's MOY_WC_JOIN_MS (MOY_NET_DIAL_MS)


def test_a_join_that_never_gets_a_link_fails_and_says_so(tmp_path):
    failed = []
    nb._link(None)
    h = wh.WebHost(str(_store(tmp_path)), port=free_port(),
                   on_failed=lambda: failed.append(h.error))
    h.start()
    nb._skew_clock(WC_JOIN_MS - 1000)        # a second short: the test's own time is real
    h.poll()
    assert failed == [] and h.joining
    nb._skew_clock(1000)
    h.poll()
    assert failed == ["no wifi"]
    assert not h.joining and not h.serving


def test_turning_a_join_off_ends_it_and_lets_the_radio_go(tmp_path):
    stopped = []
    nb._link(None)
    h = wh.WebHost(str(_store(tmp_path)), port=free_port(),
                   on_stop=lambda: stopped.append(1))
    h.start()
    h.stop("off")
    assert stopped == [1] and not h.joining
    nb._link("10.1.1.1")
    h.poll()
    assert not h.serving, "a join that was turned off came on anyway"
    nb._link(None)


def test_the_screen_shows_when_the_join_arrives_and_not_before(tmp_path):
    ws = _ws(tmp_path)
    nb._link(None)
    ws.webhost = cw.make_webhost(ws, str(_store(tmp_path)), port=free_port())
    ws.web.toggle()
    assert ws.webhost.joining and ws.wm.top_kind() != "webconsole"
    assert ws.web.label() == "JOINING..."
    nb._link("10.2.0.4")
    ws.webhost.poll()
    try:
        assert ws.web.serving() and ws.wm.top_kind() == "webconsole"
    finally:
        ws.web.toggle()
        nb._link(None)
    assert ws.wm.top_kind() != "webconsole" and ws.web.label() == "OFF"


def test_the_goodbye_ends_with_the_switch_off(tmp_path):
    h = wh.WebHost(str(_store(tmp_path)), port=free_port())
    h.start(ip="127.0.0.1")
    h.stop("off")
    assert nb.wc_state()[0] == wh.WebHost.CLOSING
    nb._skew_clock(5001)
    for _ in range(5):                  # the frame loop polls only while closing
        if h.closing or h.serving or h.joining:
            h.poll()
    assert nb.wc_state()[0] == wh.WebHost.OFF


def test_a_backend_that_stepped_hints_the_live_socket(tmp_path, monkeypatch):
    """A Zero's update, Wi-Fi and official carts backends that did work, or
    just stopped, tell the live socket's page (moy_net.live_hint,
    native/moy_net/moy_live.c's THE HINTS); a backend that does nothing
    says nothing."""
    said = []
    monkeypatch.setattr(wh, "_HINT", said.append)

    class Backend:
        def __init__(self, steps):
            self.steps = steps

        def busy(self):
            return self.steps > 0

        def step(self, *_budget):
            if self.steps <= 0:
                return False
            self.steps -= 1
            return True

    h = wh.WebHost(str(_store(tmp_path)))
    h.update, h.wifi, h.official = Backend(1), Backend(1), Backend(2)
    h.poll()
    assert said == ["u", "o", "w"]
    h.poll()
    assert said[3:] == ["u", "o", "w"], "a backend that stopped says so once"
    h.poll()
    assert said[6:] == ["o"], "...and the official request stopped"
    h.poll()
    assert said[7:] == [], "one that does nothing says nothing"


@pytest.mark.parametrize("asked_live", [True, False])
def test_an_install_the_socket_s_page_asked_for_is_its_own_change(tmp_path, monkeypatch,
                                                                    asked_live):
    """An official install (or removal) asked on the live socket changes the
    store as that page's own sync does: its steps run between live_mine(1)
    and live_mine(0), so the socket says no 's' for it (native/moy_net/
    moy_live.c, THE HINTS); one another page asked for runs unmarked, and
    its changes are hinted 's' to the socket's page."""
    marks = []
    monkeypatch.setattr(wh, "_HINT", lambda t: None)
    monkeypatch.setattr(wh, "_ASKED", lambda: asked_live)
    monkeypatch.setattr(wh, "_MINE", marks.append)

    class Official:
        def __init__(self):
            self.steps = 0

        def request(self, action, folder, doc):
            self.steps = 2
            return True, ""

        def answer(self, ok=True, msg=""):
            return "{}"

        def busy(self):
            return self.steps > 0

        def step(self, *_budget):
            marks.append("step")
            self.steps -= 1
            return True

    h = wh.WebHost(str(_store(tmp_path)))
    h.official = Official()
    h._official(b'{"action": "install", "folder": "a.moy"}')
    h.poll()
    h.poll()
    if asked_live:
        assert marks == [1, "step", 0, 1, "step", 0]
    else:
        assert marks == ["step", "step"]
