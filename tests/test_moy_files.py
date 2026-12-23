"""A compiled cart's written files, native/moy_store/moy_files.c on every tier:
the key a path is kept under and back (the key held to runtime/carts/
cart_files.py's, which names an app's files on a VM), where a cart's files
live, the whole-or-nothing write, the recovery of what a power loss left,
erase, and the listing a cart walks."""

import contextlib
import os
import random

import pytest

from runtime import cart_files

moy_play = pytest.importorskip("runtime.moy_play")


def _lib_or_skip():
    try:
        moy_play._files_lib()
    except ImportError as exc:
        pytest.skip(str(exc))


PATHS = [b"save", b"Save", b"save.dat", b".hidden", b"trail.", b"a.b.c", b"levels/1",
         b"con", b"CON.txt", b"com1", b"com0", b"lpt9.x", b"nul.", b"aux", b"prn2",
         b"a~b", b"%", b"\x00\xff", "été".encode(), b"-_09az", b"x" * 80]


def test_the_key_and_its_way_back():
    _lib_or_skip()
    rng = random.Random(7)
    paths = list(PATHS) + [bytes(rng.randrange(256) for _ in range(rng.randrange(1, 12)))
                           for _ in range(300)]
    for p in paths:
        k = cart_files.key(p)
        assert moy_play.files_key(p) == k, p
        assert moy_play.files_path_of(k) == p, (p, k)
    for name, want in (("", None), ("a~b", None), ("save~part", None), ("%4", None),
                       ("%zz", None), ("%4G", None), ("ABC", None), ("a b", None),
                       ("é", None), ("%41%42", b"AB"), ("%e9", b"\xe9"),
                       ("x.y", b"x.y"), ("%2e", b".")):
        assert moy_play.files_path_of(name) == want, name


def test_a_cart_s_files_live_in_its_app_folder():
    _lib_or_skip()
    for cart in ("/sd/moybyte/carts/x.moy", "/carts/x.moy", "carts/x.moy", "x.moy",
                 "/moy/carts/a.moy/", "/a/b/c/d", "/moy/carts/.moy"):
        assert moy_play.files_folder(cart) == cart_files.folder_of(cart), cart
    assert moy_play.files_folder("/sd/moybyte/carts/x.moy") == "/sd/moybyte/apps/x"


def _store(root, name="game.moy"):
    carts = root / "carts"
    cart = carts / name
    (cart / "levels").mkdir(parents=True)
    (cart / "manifest.json").write_text("{}")
    (cart / "levels" / "1").write_bytes(b"one")
    (cart / "levels" / "2").write_bytes(b"two")
    return str(cart)


def _snapshot(root):
    out = {}
    for d, _dirs, files in os.walk(root):
        for f in files:
            p = os.path.join(d, f)
            out[os.path.relpath(p, root)] = open(p, "rb").read()
    return out


def _script(files):
    """What a session answers, in order."""
    got = []
    got.append(files.where(b"save"))
    got.append(files.write(b"save", b"hello"))
    got.append(files.write(b"Save", b"HELLO"))
    got.append(files.write(b"levels/1", b"mine"))
    got.append(files.write(b"empty", b""))
    got.append(files.erase(b"nothing"))
    got.append(files.erase(b"empty"))
    got.append(files.write(b"save", b"hello again"))
    for prefix in (b"", b"levels/", b"s", b"z"):
        i = 0
        while True:
            n = files.name(prefix, i)
            got.append(n)
            if n is None:
                break
            i += 1
    got.append(files.write(b"\x00\xff", b"bin"))
    got.append(files.name(b"\x00", 0))
    for path, offset, n in ((b"save", 0, 64), (b"save", 6, 3), (b"save", 0, 0),
                            (b"save", 4, 0), (b"save", 11, 4), (b"save", 99, 0),
                            (b"Save", 1, 2), (b"nothing", 0, 4), (b"empty", 0, 0)):
        got.append(files.read(path, offset, n))
    got.append(files.write(b"save", b"third"))
    got.append(files.read(b"save", 0, 64))
    got.append(files.erase(b"save"))
    got.append(files.read(b"save", 0, 64))
    return got


def _where(files, path, root):
    w = files.where(path)
    return None if w is None else os.path.relpath(w, root)


SESSION = [None, 0, 0, 0, 0, -1, 0, 0, b"Save", b"levels/1", b"levels/2",
           b"manifest.json", b"save", None, b"levels/1", b"levels/2", None, b"save",
           None, None, 0, b"\x00\xff", b"hello again", b"aga", 11, 7, b"", 0, b"EL",
           None, None, 0, b"third", 0, None]


def test_a_session_writes_reads_and_lists(tmp_path):
    _lib_or_skip()
    cart = _store(tmp_path)
    held = moy_play.files_live()
    c = moy_play.Files(cart)
    assert _script(c) == SESSION
    for p, want in ((b"save", None), (b"Save", "apps/game/%53ave"),
                    (b"levels/1", "apps/game/levels%2f1"), (b"empty", None),
                    (b"\x00\xff", "apps/game/%00%ff")):
        assert _where(c, p, tmp_path) == want, p
    c.close()
    assert _snapshot(tmp_path) == {
        "apps/game/%00%ff": b"bin", "apps/game/%53ave": b"HELLO",
        "apps/game/levels%2f1": b"mine", "carts/game.moy/levels/1": b"one",
        "carts/game.moy/levels/2": b"two", "carts/game.moy/manifest.json": b"{}"}
    assert moy_play.files_live() == held, "a closed session left memory held"


def test_a_read_of_the_cart_s_own_folder_streams_through_one_held_file(tmp_path):
    """read on the cart's folder: its bytes from an offset, how many remain
    with a length of 0, 0 past the end or for a file that is not there --
    and a file read in chunks is the file."""
    _lib_or_skip()
    cart = _store(tmp_path)
    blob = bytes(range(256)) * 40
    with open(os.path.join(cart, "data.bin"), "wb") as f:
        f.write(blob)
    held = moy_play.files_live()
    c = moy_play.Files(cart)
    assert c.shipped("data.bin", 0, 0) == len(blob)
    assert c.shipped("data.bin", 100, 0) == len(blob) - 100
    assert c.shipped("data.bin", len(blob), 0) == 0
    assert c.shipped("data.bin", len(blob) + 5, 8) == b""
    got = b"".join(c.shipped("data.bin", o, 777) for o in range(0, len(blob), 777))
    assert got == blob
    assert c.shipped("levels/1", 0, 16) == b"one"
    assert c.shipped("data.bin", 5, 3) == blob[5:8]   # back to the first, reopened
    assert c.shipped("missing", 0, 16) == b"" and c.shipped("missing", 0, 0) == 0
    assert c.shipped("levels", 0, 16) == b""          # a folder reads nothing
    c.close()
    assert moy_play.files_live() == held, "the held file outlived its session"


def test_opening_finishes_what_a_power_loss_left(tmp_path):
    _lib_or_skip()
    cart = _store(tmp_path)
    written = tmp_path / "apps" / "game"
    written.mkdir(parents=True)
    (written / "save").write_bytes(b"old")
    (written / "save~done").write_bytes(b"new")
    (written / "half~part").write_bytes(b"torn")
    (written / "other").write_bytes(b"kept")
    held = moy_play.files_live()
    c = moy_play.Files(cart)
    assert sorted(os.listdir(written)) == ["other", "save"]
    assert (written / "save").read_bytes() == b"new"
    for p, want in ((b"save", "apps/game/save"), (b"other", "apps/game/other"),
                    (b"half", None)):
        assert _where(c, p, tmp_path) == want, p
    c.close()
    assert moy_play.files_live() == held


def test_a_write_in_three_steps_is_the_write(tmp_path):
    """A WRITE IN THREE STEPS (moy_files.h): begin names the staging file,
    the bytes are written there and made the written copy touching no
    session (a native game's thread does it, native/moy_elf/moy_os.c), and
    the end puts a new path in the session's list. A write whose process
    ended before its end is on the medium as far as it got: the file, which
    the next open lists; a refusal of the bytes is the end's answer, and
    between the begin and the end a read holds no file open."""
    _lib_or_skip()
    cart = _store(tmp_path)
    f = moy_play.Files(cart)
    assert f.write(b"save", b"one") == 0
    r, part = f.write_begin(b"save")
    assert r == 0 and part.decode().endswith("/apps/game/save~part")
    assert f.read(b"save", 0, 16) == b"one"         # read, and not held
    assert f.write_bytes(part, b"two!") == 0
    folder = os.path.dirname(part.decode())
    assert sorted(os.listdir(folder)) == ["save"]
    assert f.read(b"save", 0, 16) == b"two!"
    assert f.write_end(b"save", 0) == 0
    r, part = f.write_begin(b"new")
    assert f.write_end(b"new", -3) == -3
    assert f.read(b"new", 0, 16) is None and f.name(b"new", 0) is None
    r, part = f.write_begin(b"new")
    assert f.write_bytes(part, b"n") == 0
    assert f.name(b"new", 0) is None                   # not the session's yet
    assert moy_play.Files(cart).read(b"new", 0, 16) == b"n"     # its process ended here
    assert f.write_end(b"new", 0) == 0
    assert f.read(b"new", 0, 16) == b"n" and f.name(b"new", 0) == b"new"


def test_a_write_on_its_way_keeps_its_file(tmp_path):
    """The bytes' step lets the store's lock go between its pieces and before
    its renames where a task waits for it (moy_files.h): a second write of
    the file is refused, and the first write's file is whole."""
    import threading
    _lib_or_skip()
    cart = _store(tmp_path)
    f = moy_play.Files(cart)
    assert f.write(b"save", b"old") == 0
    r, part = f.write_begin(b"save")
    big = bytes(range(256)) * 4096
    refused = 0
    for _ in range(50):
        got = []
        t = threading.Thread(target=lambda: got.append(f.write_bytes(part, big)))
        t.start()
        while t.is_alive():
            refused += f.write_bytes(part, b"second") != 0
        t.join()
        if refused:
            break
    assert refused, "no second write met the first on its way"
    assert got == [0]
    assert f.write_bytes(part, big) == 0 and f.write_end(b"save", 0) == 0
    assert f.read(b"save", 0, 0) == len(big)


@contextlib.contextmanager
def _gate(path):
    """The store's lock held, as a console op holds it."""
    d = moy_play._files_lib()
    took = d.moy_vol_gate_enter(os.fsencode(path))
    try:
        yield
    finally:
        d.moy_vol_gate_leave(took)


def test_an_open_waits_for_a_write_on_its_way(tmp_path):
    """The same game opened again while its last run's write is on its way (a
    stop that gave its thread up): the open lets that write end, so the run
    reads the new save, never the one before it, and no half is taken away."""
    import threading
    _lib_or_skip()
    cart = _store(tmp_path)
    f = moy_play.Files(cart)
    assert f.write(b"save", b"old") == 0
    r, part = f.write_begin(b"save")
    for i in range(30):
        big = bytes([i + 1]) * (1 << 20)
        started = threading.Event()

        def bytes_():
            started.set()
            assert f.write_bytes(part, big) == 0

        t = threading.Thread(target=bytes_)
        t.start()
        started.wait()
        met = False
        while t.is_alive() and not met:
            met = os.path.exists(part)          # its first piece is on the medium
        with _gate(part):
            g = moy_play.Files(cart)
        if met:
            assert g.read(b"save", 0, 0) == len(big)
            assert g.read(b"save", 0, 16) == big[:16]
            assert g.name(b"", 0) is not None
        g.close()
        t.join()
        assert sorted(os.listdir(tmp_path / "apps" / "game")) == ["save"]
        if met:
            break
    assert met, "no open met the write on its way"


@pytest.mark.parametrize("by", ["shelf", "page"])
def test_a_removal_waits_for_a_write_on_its_way(tmp_path, by):
    """What a cart wrote is deleted, by the console's removal
    (moy_shelf_written) or a served page's, with no write of it on its way:
    FAT frees a file's blocks under the write that has it open."""
    import threading
    import cart_index
    from runtime.moy_sync import APPS_ROOT_ID, apply_ops
    _lib_or_skip()
    root = tmp_path / "carts"
    f = moy_play.Files(_store(tmp_path))
    apps = str(tmp_path / "apps")
    folder = apps + "/game"
    big = b"x" * (1 << 20)
    met = False
    for _ in range(30):
        assert f.write(b"save", b"old") == 0
        r, part = f.write_begin(b"save")
        got = []
        t = threading.Thread(target=lambda: got.append(f.write_bytes(part, big)))
        t.start()
        while t.is_alive() and not met:
            met = os.path.exists(part)
        with _gate(part):
            if by == "page":
                applied, errors, _ = apply_ops(apps, [{"p": "game", "dc": 1}],
                                                       APPS_ROOT_ID)
                assert (applied, errors) == (1, []) and not os.path.exists(folder)
                os.mkdir(folder)
            else:
                assert cart_index._shelf.shelf_written(str(root), "game.moy") == folder
                if met:
                    assert os.listdir(folder) == ["save"]
                    assert os.path.getsize(os.path.join(folder, "save")) == len(big)
        t.join()
        if met:
            assert got == [0], "the removal took the write's file from under it"
            break
    assert met, "no removal met the write on its way"


def test_reads_hold_no_file_until_every_write_ended(tmp_path):
    """Two of a session's writes on their way at once: one's end leaves the
    other's file unheld, for its rename may replace what a read left open."""
    _lib_or_skip()
    cart = _store(tmp_path)
    f = moy_play.Files(cart)
    assert f.write(b"a", b"1") == 0 and f.write(b"b", b"1") == 0
    fds = "/proc/self/fd"

    def held():
        out = []
        for n in os.listdir(fds):
            try:
                out.append(os.readlink(os.path.join(fds, n)))
            except OSError:
                pass
        return [p for p in out if p.startswith(str(tmp_path / "apps"))]

    assert f.read(b"b", 0, 1) == b"1" and len(held()) == 1
    _, a = f.write_begin(b"a")
    _, b = f.write_begin(b"b")
    assert held() == []
    assert f.write_bytes(a, b"2") == 0 and f.write_end(b"a", 0) == 0
    assert f.read(b"b", 0, 1) == b"1" and held() == []
    assert f.write_bytes(b, b"2") == 0 and f.write_end(b"b", 0) == 0
    assert f.read(b"b", 0, 1) == b"2" and len(held()) == 1


def test_a_folder_grant_reads_as_the_cart_s_own_files(tmp_path):
    """A shared folder a permission grants (`files:roms`) and the one file a
    run was opened with ride its "writable" entries (moy_store_base.
    run_writable), which the C takes out of the list and reads and lists as
    the cart's own files under their prefix and name; nothing else of the
    list changes."""
    _lib_or_skip()
    import ctypes
    from moy_store_base import run_writable
    carts = tmp_path / "carts"
    cart = carts / "emu.moy"
    cart.mkdir(parents=True)
    (cart / "manifest.json").write_bytes(b"{}")
    roms = tmp_path / "files" / "Roms"
    roms.mkdir(parents=True)
    (roms / "a.gbc").write_bytes(b"GBROM")
    (roms / "b.nes").write_bytes(b"NESROM")
    entries = run_writable({"path": str(cart), "writable": ["save"],
                            "permissions": ["files:roms"], "opened": str(roms / "b.nes")})
    assert entries == ["save", "open.nes>%s" % (roms / "b.nes"), "Roms/>%s" % roms]
    joined = "\0".join(entries).encode()
    buf = ctypes.create_string_buffer(joined + b"\0\0")
    d = moy_play._files_lib()
    assert d.moy_files_mounts_take(str(cart).encode(), buf, len(joined)) == len(b"save")
    assert buf.raw[:6] == b"save\0\0"
    c = moy_play.Files(str(cart))
    try:
        names = []
        while c.name(b"", len(names)) is not None:
            names.append(c.name(b"", len(names)))
        assert names == [b"Roms/a.gbc", b"Roms/b.nes", b"manifest.json", b"open.nes"]
        assert c.name(b"open.", 0) == b"open.nes"
        assert c.shipped("Roms/a.gbc", 0, 5) == b"GBROM"
        assert c.shipped("open.nes", 0, 0) == 6
        assert c.shipped("open.nes", 3, 3) == b"ROM"
        assert c.shipped("Roms/none", 0, 0) == 0
    finally:
        c.close()
    assert d.moy_files_mount(str(cart).encode(), b"", None) == 0
    c = moy_play.Files(str(cart))
    try:
        assert c.shipped("Roms/a.gbc", 0, 0) == 0, "a grant taken away still reads"
    finally:
        c.close()
