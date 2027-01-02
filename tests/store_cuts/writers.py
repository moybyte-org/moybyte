"""The store's writers, the power cut at each file change one makes (half of
its write made), then the next start: tests/test_store_cuts.py runs this with
cut.so preloaded, for the writers named, and reads the JSON it prints,
`{writer: [cuts, [what was wrong]]}`.

Each cut is read back at once, and again after another file was read and
another saved and after a start behind that. Right is, for every part a writer's
`see` names, what was there before or what was being saved, whole."""

import base64
import contextlib
import ctypes
import io
import json
import os
import pickle
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO), str(REPO / "tests")]

from runtime import (cart_index, moy_carts, moy_catalogue, moy_docs, moy_fs,  # noqa: E402
                     moy_journal, moy_seed, moy_sync, ssh_service)
from runtime import moy_ufiles_binding  # noqa: E402
import moy_store  # noqa: E402
import test_cart_store  # noqa: E402
from cart_store_fixtures import MemNet, Repo  # noqa: E402

CUT = ctypes.CDLL(None)
CUT.cut_arm.argtypes = [ctypes.c_long, ctypes.c_char_p]
CUT.cut_count.restype = ctypes.c_long
FILES = moy_ufiles_binding.binding()
TOP = Path(tempfile.mkdtemp())
HOME = TOP / "moybyte"
CARTS = HOME / "carts"
W = str(CARTS)
ONE = W + "/local.one.moy"
WRITERS = {}


def writer(name, setup, do, see):
    WRITERS[name] = (setup, do, see)


def boot():
    moy_store._roots_clear()
    moy_carts.ensure_dirs(W)


def read(path):
    """A file as it lies, None where there is none."""
    try:
        return Path(path).read_bytes()
    except OSError:
        return None


# -- the console's own files ------------------------------------------------------

BIG = {"k%d" % i: "v%d" % i for i in range(40)}


def settings(**kw):
    return dict(BIG, **kw)


def behind():
    moy_docs.save_system_behind(json.dumps(settings(theme="bb")), W)
    moy_docs.system_saved(W, True)


writer("settings", lambda: moy_docs.save_system(settings(theme="a"), W),
       lambda: moy_docs.save_system(settings(theme="bb", name="Mia"), W),
       lambda: {"rows": moy_docs.load_system(W)})
writer("settings behind", lambda: moy_docs.save_system(settings(theme="a"), W), behind,
       lambda: {"rows": moy_docs.load_system(W)})
writer("settings cleared", lambda: moy_docs.save_system(settings(theme="a"), W),
       lambda: moy_docs.clear_system(W), lambda: {"rows": moy_docs.load_system(W)})

NETS = [{"ssid": "home", "password": "x" * 20}]
writer("wifi", lambda: moy_docs.save_wifi(NETS, W),
       lambda: moy_docs.save_wifi(NETS + [{"ssid": "school", "password": "y" * 30}], W),
       lambda: {"nets": moy_docs.load_wifi(W)})
def spoilt(junk):
    """The known networks saved twice, then the file gone or nothing a reader knows."""
    moy_docs.save_wifi(NETS[:1], W)
    moy_docs.save_wifi(NETS, W)
    p = Path(moy_docs.wifi_store_path(W))
    p.unlink()
    if junk:
        p.write_bytes(junk)


def mended():
    """Whether the file is as it was spoilt, and what its reader gives."""
    raw = read(moy_docs.wifi_store_path(W))
    return {"spoilt": raw in (None, JUNK), "nets": moy_docs.load_wifi(W)}


JUNK = b"[7, 7, 7]"
writer("wifi read back from its backup", lambda: spoilt(None), lambda: moy_docs.load_wifi(W), mended)
writer("wifi read back over junk", lambda: spoilt(JUNK), lambda: moy_docs.load_wifi(W), mended)
writer("prefs", lambda: moy_docs.save_prefs_file("docs", json.dumps(settings(a=1)), W),
       lambda: moy_docs.save_prefs_file("docs", json.dumps(settings(a=2, b=3)), W),
       lambda: {"rows": [(ns, bytes(t) if not isinstance(t, str) else t)
                         for ns, t in moy_docs.load_prefs(W)]})
writer("pmem", lambda: moy_fs._pmem_save(W + "/p.bin", [1] * 256),
       lambda: moy_fs._pmem_save(W + "/p.bin", [2] * 256),
       lambda: {"cells": list(moy_fs._pmem_read(W + "/p.bin", bytearray(1024)))})
URLS = ["https://a.example/index.json", "https://b.example/index.json"]
writer("cart sources", lambda: cart_index.save_sources(W, URLS[:1]),
       lambda: cart_index.save_sources(W, URLS),
       lambda: {"urls": moy_fs._read(HOME.as_posix() + "/" + cart_index.SOURCES_NAME)})
GONE = ["moybyte.star_catcher.moy", "moybyte.coin_quest.moy"]
writer("the first removed", lambda: None, lambda: moy_seed.note_removed(W, GONE[0]),
       lambda: {"names": moy_seed.load_removed(W)})
writer("the second removed", lambda: moy_seed.note_removed(W, GONE[0]),
       lambda: moy_seed.note_removed(W, GONE[1]), lambda: {"names": moy_seed.load_removed(W)})
writer("store stamp", lambda: moy_seed._save_store_version(W, 1, 1),
       lambda: moy_seed._save_store_version(W, 1, 2),
       lambda: {"stamp": moy_seed.load_store_version(W)})
writer("board stamp", lambda: (os.mkdir(HOME / "system"), moy_seed.stamp_board(W, "aabb")),
       lambda: moy_seed.stamp_board(W, "aabbccdd"),
       lambda: {"line": read(moy_seed.board_stamp_path(W))})


class Shell:
    carts_root = W


writer("sign-in", lambda: ssh_service._write(Shell, "password", "a" * 90),
       lambda: ssh_service._write(Shell, "password", "b" * 80),
       lambda: {"hash": read(ssh_service._path(Shell, "password"))})


# -- a person's files ---------------------------------------------------------------

T0, T1 = "hello " * 60, "hello " * 60 + "more"


def notes():
    return {n: FILES.load_file("docs", n, W) for n in FILES.list_files("docs", W)}


def note():
    FILES.save_file("docs", "a", T0, W)


writer("a file", note, lambda: FILES.save_file("docs", "a", T1, W), notes)
writer("a file's new name", note, lambda: FILES.rename_file("docs", "a", "b", W),
       lambda: {"files": notes()})
writer("a file deleted", note, lambda: FILES.delete_file("docs", "a", W),
       lambda: {"files": notes(), "trash": len(FILES.trash_list(W))})
writer("a file's copy", note, lambda: FILES.duplicate_file("docs", "a", W), notes)
writer("the clipboard", lambda: FILES.save_copy(T0, W), lambda: FILES.save_copy(T1, W),
       lambda: {"text": FILES.load_copy(W)})


# -- a cart's parts -------------------------------------------------------------------

def cart(title, src="print(1)\n" * 30):
    return moy_carts.create(title, W, src=src, cfg={"a": 1})


def parts(path=ONE):
    """A cart as its readers find it: the loader, and the plain reads beside it."""
    c = moy_carts.load(path) or {}
    return {"title": c.get("title"), "src": c.get("src"), "cfg": c.get("cfg"),
            "shelf": sorted(e["title"] for e in moy_catalogue.catalogue(W)),
            "sheet": read(path + "/sprites.moygfx"), "map": moy_carts.load_map(path),
            "sounds": moy_carts.load_sounds(path), "flags": moy_carts.load_flags(path),
            "blocks": read(path + "/blocks.json")}


def drawn(k):
    c = moy_carts.load(ONE)
    moy_carts.save_sprites(c, ("%x" % k) * 400)
    moy_carts.save_map(c, ("%02x" % k) * 300)
    moy_carts.save_sounds(c, {"sfx": [{"k": k, "n": "s" * 80}], "music": []})
    moy_carts.save_flags(c, [k] * 512)
    moy_fs._write_atomic(ONE + "/blocks.json", json.dumps({"k": [k] * 90}))


def config():
    c = moy_carts.load(ONE)
    c["cfg"].update(a=7, note="n" * 60)
    moy_carts.save_config(c)


writer("a cart's config", lambda: cart("One"), config, parts)
writer("a cart's manifest", lambda: cart("One"), lambda: moy_carts.set_editor(ONE, "junior"), parts)
writer("a cart's drawings", lambda: (cart("One"), drawn(1)), lambda: drawn(2), parts)


def sync(*ops):
    errors = moy_sync.apply_ops(W, list(ops), journal=True)[1]
    assert not errors, errors


def synced(k):
    sync({"p": "local.one.moy/main.py", "t": "print(%d)\n" % k * 40},
         {"p": "local.one.moy/map.moymap", "t": ("%02x" % k) * 250},
         {"p": "local.one.moy/sprites.moygfx",
          "b": base64.b64encode(bytes([48 + k]) * 900).decode()})


writer("a page's save", lambda: (cart("One"), synced(1)), lambda: synced(2), parts)
writer("a page's save over the console's", lambda: (cart("One"), drawn(1)), lambda: synced(2), parts)

def shelf():
    """Every folder on the shelf: its cart, and each file of it."""
    out = {"listed": sorted(e["title"] for e in moy_catalogue.catalogue(W))}
    for d in CARTS.iterdir():
        c = moy_carts.load(str(d)) or {}
        out[d.name] = (c.get("title"), c.get("cfg"), {
            str(p.relative_to(d)): p.read_bytes() for p in d.rglob("*")
            if p.is_file() and p.name[0] != "."})
    return out


def packed():
    c = cart("One")
    drawn(1)
    moy_carts.save_scene(moy_carts.load(c["path"]), "a", "[1]")
    (Path(c["path"]) / "more.py").write_text("x = 1\n")
    man = json.loads(read(ONE + "/manifest.json"))
    man["sources"] = ["more.py", "main.py"]
    moy_fs._write(ONE + "/manifest.json", json.dumps(man))


def compiled():
    cart("One")
    (CARTS / "local.one.moy" / "main.wasm").write_bytes(b"\0asm\1\0\0\0" + b"m" * 900)
    man = json.loads(read(ONE + "/manifest.json"))
    man.update(runtime="wasm", main="main.wasm")
    moy_fs._write(ONE + "/manifest.json", json.dumps(man))


def copied():
    moy_catalogue.duplicate(moy_catalogue.handle(ONE), W)


writer("a new cart", lambda: None, lambda: cart("Two"), shelf)
writer("a cart's copy", packed, copied, shelf)
writer("a compiled cart's copy", compiled, copied, shelf)
writer("a cart deleted", lambda: (packed(), cart("Two")),
       lambda: moy_catalogue.delete(moy_catalogue.handle(ONE)), shelf)

writer("a cart a page deletes", lambda: (packed(), cart("Two")),
       lambda: sync({"p": "local.one.moy", "dc": True}), shelf)

CARTS_REPO = Repo(test_cart_store.BASE)


def install(v):
    CARTS_REPO.add("jet", version=v, config=b'{"speed": %d}' % v)
    c = test_cart_store._cart(CARTS_REPO, "jet")
    job = cart_index.Install(c, cart_index.plan(c, "esp32s3", 2), MemNet(CARTS_REPO.routes()),
                             W, test_cart_store._session, (), step_ms=50)
    while job.step():
        pass
    assert job.error is None, job.detail


def installed():
    moy_seed.settle_install(W)
    with contextlib.suppress(OSError):
        moy_seed.keep_record(W, os.listdir(W))
    cart_index.recover(W)
    d = CARTS / "jet.moy"
    return {"files": {p.name: p.read_bytes() for p in d.iterdir() if p.name[0] != "."}
            if d.exists() else None,
            "version": (cart_index.load_record(W).get("jet.moy") or {}).get("version")}


def played():
    install(1)
    (CARTS / "jet.moy" / "pmem.bin").write_bytes(b"saves")


writer("an install", lambda: None, lambda: install(1), installed)
writer("an update", played, lambda: install(2), installed)


# -- a newer image's built-ins ------------------------------------------------------------

def image(v):
    """The start of an image whose two games are at version `v`."""
    moy_catalogue.seed([{"title": t, "type": "game", "version": v, "src": "print(%d)\n" % v * 20,
                         "cfg": {"a": v}, "edit": [], "sprites": "%x" % v * 300} for t in ("Hop", "Jet")],
                       W, moy_catalogue.catalogue(W))


def changed_one():
    """Both as the older image wrote them and played, Hop's code a person's."""
    image(1)
    for name in ("hop", "jet"):
        (CARTS / ("moybyte.%s.moy" % name) / "pmem.bin").write_bytes(b"saves")
    hop = W + "/moybyte.hop.moy"
    moy_journal.journal_base(hop, ["main.py"])
    moy_fs._write_atomic(hop + "/main.py", "mine = 1\n" * 20)
    moy_journal.journal_append(hop, "main.py", "mine = 1\n" * 20)


def started():
    """What the next start shelves, and Jet's version as it found it."""
    had = moy_store.seed_version(W + "/moybyte.jet.moy")
    image(2)
    return dict(shelf(), had=had)


writer("a newer image, one game changed", changed_one, lambda: image(2), started)


# -- the cuts ---------------------------------------------------------------------------

def forked(fn, arm=None):
    """(the exit status, what `fn` returned) in a process of its own, its
    changes under the store counted from `arm` down: (.., their number)."""
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        try:
            os.close(r)
            with contextlib.redirect_stdout(io.StringIO()):
                try:
                    if arm is not None:
                        CUT.cut_arm(arm, str(HOME).encode())
                    got = fn()
                    if arm is not None:
                        got = CUT.cut_count()
                except Exception as exc:  # noqa: BLE001 -- what a reader raises is an answer
                    got = {"raised": "%s: %s" % (type(exc).__name__, exc)}
                CUT.cut_arm(-1, b"")
            with os.fdopen(w, "wb") as f:
                pickle.dump(got, f)
        finally:
            os._exit(0)
    os.close(w)
    with os.fdopen(r, "rb") as f:
        data = f.read()
    status = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    return status, pickle.loads(data) if data else None


def put(src):
    shutil.rmtree(HOME, ignore_errors=True)
    shutil.copytree(src, HOME)


def other():
    moy_fs._read_recover(str(HOME / "third"))
    moy_fs._write_atomic(str(HOME / "third"), "more")


def run(name):
    setup, do, see = WRITERS[name]
    keep, cut = TOP / "keep", TOP / "cut"
    shutil.rmtree(HOME, ignore_errors=True)
    HOME.mkdir()
    shutil.rmtree(keep, ignore_errors=True)
    made = forked(lambda: (boot(), moy_fs._write(str(HOME / "third"), "third"), setup(), {})[3])[1]
    shutil.copytree(HOME, keep)
    was = forked(lambda: (boot(), see())[1])[1]
    put(keep)
    boot_ = forked(boot, 10 ** 8)[1]
    put(keep)
    n = forked(lambda: (boot(), do()), 10 ** 8)[1]
    now = forked(lambda: (boot(), see())[1])[1]
    for got in (made, was, now):
        if "raised" in got:
            return [0, [got["raised"]]]
    if not isinstance(n, int) or was == now and "manifest" not in name:
        return [0, ["nothing was written: %r" % (n,)]]
    wrong = []

    def at_once():
        boot()
        return [see()]

    def later():
        boot()
        other()
        got = [see()]
        boot()
        return got + [see()]

    for k in range(boot_, n):
        put(keep)
        status = forked(lambda: (boot(), do()), k)[0]
        assert status == 99, (name, k, status)
        shutil.rmtree(cut, ignore_errors=True)
        shutil.copytree(HOME, cut)
        for way in (at_once, later):
            put(cut)
            for got in forked(way)[1]:
                bad = [p for p in {**was, **now, **got}
                       if got.get(p) not in (was.get(p), now.get(p))]
                if bad:
                    wrong.append("cut %d, %s: %s" % (k, way.__name__, ", ".join(
                        "%s %.60r" % (p, got.get(p)) for p in bad)))
                    break
    return [n - boot_, wrong]


if __name__ == "__main__":
    out = {}
    try:
        for name_ in sys.argv[1:] or WRITERS:
            out[name_] = run(name_)
    finally:
        shutil.rmtree(TOP, ignore_errors=True)
    print(json.dumps(out))
