"""A game's start of its own: who gets one, its launch file (native/moy_kernel/moy_game_file.c, runtime/run/game_boot.py):
what Python writes reads back in C, and a damaged one starts nothing."""
import ctypes
import json
import pathlib
import struct
import subprocess
import types
import zlib

import pytest

import game_boot

ROOT = pathlib.Path(__file__).resolve().parents[1]
PARTS = game_boot.PARTS


class File(ctypes.Structure):
    _fields_ = [("head", ctypes.c_void_p), ("part", ctypes.c_void_p * PARTS),
                ("len", ctypes.c_uint32 * PARTS)]


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    out = tmp_path_factory.mktemp("gf") / "gf.so"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-o",
                    str(out), str(ROOT / "native/moy_kernel/moy_game_file.c"),
                    str(ROOT / "native/moy_kernel/moy_game_card.c")], check=True)
    so = ctypes.CDLL(str(out))
    so.moy_game_file_read.restype = ctypes.c_char_p
    so.moy_game_file_read.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32,
                                      ctypes.POINTER(File)]
    so.moy_game_file_crc.restype = ctypes.c_uint32
    return so


def read(lib, data, crc):
    n = len(data)
    buf = (ctypes.c_uint32 * (n // 4 + 1))()
    ctypes.memmove(buf, data, n)
    f = File()
    bad = lib.moy_game_file_read(buf, n, crc, ctypes.byref(f))
    got = [ctypes.string_at(f.part[i], f.len[i]) if f.part[i] else b"" for i in range(PARTS)]
    return (bad.decode() if bad else None), got


def card(w=20, h=30, rows=((0, 2, 8, 0, 0, 0, 0, 0), (2, 10, 8, 7, 4, 12, 1, 4), (4, 20, 8, 1, 4, 22, 1, 4))):
    """A pause card: Resume, Volume and Touch controls, dim 1 and lit 2, a step 2 wide."""
    return (struct.pack("<hhhhHH", w, h, len(rows), 2, 7, 6) + b"".join([struct.pack("<8h", *r) for r in rows])
            + struct.pack("<H", 1) * (w * h) + struct.pack("<H", 2) * (w * h))


def good():
    return [b"/carts/g/main.esp32p4.elf\0", b"org.g\0", "Zmaj \u010d\0".encode(), b"/carts/g\0",
            b"/carts/g/pmem.bin\0", b'{"tab": "all"}\0', b"save/\0Roms/>/sd/Roms\0", bytes(128),
            b"MOYG" + bytes(96), struct.pack("<HH", 2, 1) + bytes(4),
            card(), bytes(300), b""]


AT = [(112, 0, 40), (162, 37, 35), (112, 0, 40)]     # its place with no pad, one beside, on top
HEAD = (320, 240, 0, 3, 0, 0, 0, 0x1234, AT)        # w, h, flags, volume, test, ring, buttons, bezel


def test_what_python_writes_reads_back_in_c(lib):
    data, crc = game_boot.packed(HEAD, good(), zlib.crc32)
    assert crc == lib.moy_game_file_crc(data[12:], len(data) - 12)
    bad, got = read(lib, data, crc)
    assert bad is None
    assert got == good()


@pytest.mark.parametrize("cfg", [{"opened": "a.cue", "restarted": 0, "room_kib": 3}, {"opened": "a.cue"}])
def test_a_restart_is_said_in_the_game_s_config(lib, cfg):
    from runtime.run.lua_ext import cfg_blob
    parts = good()
    parts[8] = b"MOYG" + bytes(9) + cfg_blob(cfg) + b"tail"
    data, crc = game_boot.packed(HEAD, parts, zlib.crc32)
    buf = (ctypes.c_uint32 * (len(data) // 4 + 1))()
    ctypes.memmove(buf, data, len(data))
    f = File()
    assert lib.moy_game_file_read(buf, len(data), crc, ctypes.byref(f)) is None
    lib.moy_game_file_again(buf, ctypes.byref(f))
    after = dict(cfg, restarted=1) if "restarted" in cfg else cfg
    assert ctypes.string_at(f.part[8], f.len[8]) == b"MOYG" + bytes(9) + cfg_blob(after) + b"tail"


def test_a_damaged_file_starts_nothing(lib):
    data, crc = game_boot.packed(HEAD, good(), zlib.crc32)
    assert read(lib, data, crc ^ 1)[0] == "its checksum"
    assert read(lib, data[:-1], crc)[0] is not None
    assert read(lib, data[:20], crc)[0] is not None
    assert read(lib, data + b"\0", crc)[0] is not None
    for at in range(0, len(data)):
        hurt = bytearray(data)
        hurt[at] ^= 0x40
        assert read(lib, bytes(hurt), crc)[0] is not None, at


@pytest.mark.parametrize("part, value, says", [
    (0, b"", "module's path"), (0, b"main.elf\0", "module's path"),
    (0, b"/a/../b\0", "module's path"), (0, b"/a//b\0", "module's path"),
    (0, b"/a\0b\0", "module's path"), (0, b"/a/b", "module's path"),
    (1, b"\0", "id"), (2, b"a\nb\0", "title"), (3, b"/\0", "folder"), (4, b"x\0", "save"),
    (5, b"{}", "resume"), (6, b"save/", "writable"), (7, bytes(126), "colours"),
    (9, struct.pack("<HH", 400, 1) + bytes(800), "cover"),
    (9, struct.pack("<HH", 2, 2) + bytes(4), "cover"),
    (1, b"x" * 200 + b"\0", "length"), (10, b"", "card"), (10, card()[:-1], "card"),
    (10, card(rows=((9, 2, 8, 0, 0, 0, 0, 0),)), "card"), (10, card(rows=((0, 25, 8, 0, 0, 0, 0, 0),)), "card"),
    (10, card(rows=((2, 2, 8, 16, 4, 2, 1, 4),)), "card"), (11, bytes(100), "pad"),
])
def test_a_field_that_does_not_hold_is_named(lib, part, value, says):
    parts = good()
    parts[part] = value
    data, crc = game_boot.packed(HEAD, parts, zlib.crc32)
    assert says in read(lib, data, crc)[0]


@pytest.mark.parametrize("head", [
    (8, 240, 0, 3, 0, 0, 0, 0), (320, 2000, 0, 3, 0, 0, 0, 0), (320, 240, 0, 9, 0, 0, 0, 0),
    (320, 240, 8, 3, 0, 0, 0, 0), (320, 240, 0, 3, 0, -1, 0, 0),
    (320, 240, 0, 3, len(game_boot.TESTS), 0, 0, 0),
])
def test_a_head_out_of_its_range_is_refused(lib, head):
    data, crc = game_boot.packed(head + (AT,), good(), zlib.crc32)
    assert read(lib, data, crc)[0] == "a field of its head"


@pytest.mark.parametrize("which", range(3))
@pytest.mark.parametrize("place", [(-1, 0, 32), (0, -1, 32), (0, 0, 15), (0, 0, 0), (0, 0, 1025)])
def test_a_place_no_glass_has_is_refused(lib, which, place):
    at = list(AT)
    at[which] = place
    data, crc = game_boot.packed(HEAD[:-1] + (at,), good(), zlib.crc32)
    assert read(lib, data, crc)[0] == "its place"


@pytest.mark.parametrize("back, end, says", [
    ((3, 1, 0, "", 9000, -1, -1, -1), 1, None),
    ((3, 3, 137, "it stopped with 137", 9000), 3, "it stopped with 137"),
    ((2, 3, 0, "", 10), 3, "The game crashed and the console started again."),
    ((1, 0, 0, "", 10), 3, "The game crashed and the console started again."),
])
def test_the_return_reads_how_the_game_ended(monkeypatch, back, end, says):
    """As moy_play.info's tuple, a run the VM was down for: its error, its end, and -1 for
    words that are the error's own."""
    monkeypatch.setattr(game_boot, "moy_kernel", types.SimpleNamespace(game_back=lambda: back))
    info = game_boot.ended()
    assert (len(info), info[12], info[10], info[7], info[15]) == (16, True, end, says, -1)


def test_a_game_that_crashed_in_its_own_start_is_one_launch(tmp_path, monkeypatch):
    """The launch was written before the restart; the console that comes back
    opens the cart again to say how it ended, and does not count that."""
    from ws_helpers import build_ws
    ws = build_ws(tmp_path)
    cart = next(it for it in ws.launcher.items if it.get("path"))
    ws.carts.note_recent(cart)
    monkeypatch.setattr(game_boot, "moy_kernel",
                        types.SimpleNamespace(game_back=lambda: (2, 3, 0, "", 9, -1, -1, -1)))
    assert ws.run.player.pace.reopen_failed(cart["path"])
    assert "crashed" in ws.run.player.cart_error
    assert ws.carts.plays(cart)[0] == 1


def test_any_other_start_returns_from_no_game(monkeypatch):
    monkeypatch.setattr(game_boot, "moy_kernel", types.SimpleNamespace(game_back=lambda: None))
    assert game_boot.ended() is None


def test_the_services_the_restart_ends_all_start_again():
    text = json.dumps({"tab": "games", "svc": ["/carts/a"], "keep": [[9, "/carts/b", 0]]})
    assert json.loads(game_boot._resumes(text)) == {"tab": "games", "svc": ["/carts/a", "/carts/b"],
                                                    "keep": []}
    assert game_boot._resumes("not json") == ""


def test_a_game_that_asks_gets_a_start_of_its_own(monkeypatch):
    alone = types.SimpleNamespace(netplay=None)
    asks = {"start": "own"}
    assert not game_boot.wanted(asks, alone), "a console with no such start"
    monkeypatch.setattr(game_boot, "moy_kernel", types.SimpleNamespace(game=print))
    assert game_boot.wanted(asks, alone)
    assert not game_boot.wanted({}, alone)
    assert not game_boot.wanted(asks, types.SimpleNamespace(netplay=object()))


def test_the_module_s_field_reaches_its_run(tmp_path):
    import cart_modules
    (tmp_path / "manifest.json").write_text(json.dumps({"moybyte": {"modules": {
        "ps1": {"types": ["a/b"], "start": "own"}, "nes": {"types": ["a/c"]},
        "gba": {"types": ["a/d"], "start": "else"}}}}))
    cart = {"path": str(tmp_path)}
    assert cart_modules.run_of(cart, "a/b", "x")["start"] == "own"
    assert "start" not in cart_modules.run_of(cart, "a/c", "x")
    assert "start" not in cart_modules.run_of(cart, "a/d", "x")


class Card(ctypes.Structure):
    _fields_ = [("head", ctypes.c_void_p), ("row", ctypes.c_void_p), ("dim", ctypes.c_void_p),
                ("lit", ctypes.c_void_p)]


LEFT, RIGHT, UP, DOWN, A, B = 1, 2, 4, 8, 16, 32
RESUME, VOLUME, PAD, SAME, DRAW = 0, 2, 4, -1, -2


class Held:
    """The pause card of `card()` as the kernel holds it."""

    def __init__(self, lib):
        self.lib = lib
        self.data = card()
        self.buf = (ctypes.c_uint32 * (len(self.data) // 4 + 1))()
        ctypes.memmove(self.buf, self.data, len(self.data))
        self.card = Card()
        lib.moy_card_read.restype = ctypes.c_bool
        lib.moy_card_read.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
        assert lib.moy_card_read(ctypes.byref(self.card), self.buf, len(self.data))
        self.sel = ctypes.c_int(0)
        self.level = (ctypes.c_uint8 * 6)(0, 0, 3, 0, 0, 0)

    def key(self, bits):
        return self.lib.moy_card_key(ctypes.byref(self.card), bits, ctypes.byref(self.sel), self.level)

    def tap(self, x, y):
        return self.lib.moy_card_tap(ctypes.byref(self.card), x, y, ctypes.byref(self.sel), self.level)

    def drawn(self):
        px = (ctypes.c_uint16 * 600)()
        self.lib.moy_card_draw(ctypes.byref(self.card), px, self.sel, self.level)
        return [list(px[20 * y:20 * y + 20]) for y in range(30)]


def test_the_pause_card_s_keys_move_and_choose(lib):
    c = Held(lib)
    assert c.key(0) == SAME
    assert c.key(A) == RESUME and c.key(B) == RESUME
    assert c.key(DOWN) == DRAW and c.sel.value == 1
    assert c.key(RIGHT) == VOLUME and c.level[VOLUME] == 4
    assert c.key(A) == SAME
    for _ in range(9):
        c.key(LEFT)
    assert c.level[VOLUME] == 0 and c.key(LEFT) == DRAW
    assert c.key(DOWN) == DRAW and c.key(A) == PAD and c.level[PAD] == 1
    assert c.key(DOWN) == DRAW and c.sel.value == 0         # round the end
    assert c.key(UP) == DRAW and c.sel.value == 2


def test_the_pause_card_s_rows_take_a_finger(lib):
    c = Held(lib)
    assert c.tap(5, 29) == SAME and c.tap(-1, 4) == SAME    # no row there
    assert c.tap(5, 4) == RESUME
    assert c.tap(4 + 2 * 5, 12) == VOLUME and c.level[VOLUME] == 6
    assert c.tap(3, 12) == VOLUME and c.level[VOLUME] == 0
    assert c.tap(0, 22) == PAD and c.level[PAD] == 1


def test_the_pause_card_shows_its_row_and_its_levels(lib):
    c = Held(lib)
    c.key(DOWN)
    px = c.drawn()
    assert px[0][0] == 1 and px[10][0] == 2 and px[17][0] == 2 and px[18][0] == 1
    assert px[12][4:18] == [7, 2, 7, 2, 7, 2, 6, 2, 6, 2, 6, 2, 6, 2]       # three of seven
    assert px[22][4] == 6
    assert c.key(DOWN) == DRAW and c.key(A) == PAD and c.drawn()[22][4] == 7


def test_the_file_on_the_flash_says_what_it_unpacks_to(lib, tmp_path, monkeypatch):
    class Deflate:
        RAW = 1

        def DeflateIO(self, out, _kind, _bits):         # CPython's stand-in for deflate's
            z = zlib.compressobj(9, zlib.DEFLATED, -12)
            return types.SimpleNamespace(
                __enter__=None, write=lambda b: out.write(z.compress(b) + z.flush()))

    import contextlib
    import sys
    d = Deflate()
    made = d.DeflateIO
    d.DeflateIO = lambda *a: contextlib.nullcontext(made(*a))
    monkeypatch.setitem(sys.modules, "deflate", d)
    monkeypatch.setattr(game_boot, "PATH", str(tmp_path / "gb"))
    data, _crc = game_boot.packed(HEAD, good(), zlib.crc32)
    n = game_boot._written(data)
    got = (tmp_path / "gb").read_bytes()
    assert len(got) == n < len(data)
    assert zlib.decompress(got[8:], -15) == data
    lib.moy_game_file_size.restype = ctypes.c_size_t
    lib.moy_game_file_size.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
    assert lib.moy_game_file_size(got, n) == len(data)
    assert lib.moy_game_file_size(data, len(data)) == 0


def test_what_the_pause_card_changed_is_the_console_s_after(monkeypatch):
    import settings_model
    was = []
    ws = types.SimpleNamespace(pad_top=False, toggles=types.SimpleNamespace(set_pad_top=lambda on: was.append(("pad", on))))
    monkeypatch.setattr(settings_model, "level", lambda ws, key: (2, 0, 7))
    monkeypatch.setattr(settings_model, "set_level", lambda ws, key, v: was.append((key, v)))
    back = [3, 1, 0, "", 9, 5, -1, 1]
    monkeypatch.setattr(game_boot, "moy_kernel", types.SimpleNamespace(game_back=lambda: tuple(back)))
    game_boot.settle(ws)
    assert was == [("volume", 5), ("pad", True)]
    back[5:] = [-1, 0, 0]
    ws.pad_top = True
    game_boot.settle(ws)
    assert was[2:] == [("brightness", 0), ("pad", False)]
    back[5:] = [2, 2, 1]                # as they stood: nothing is stored
    game_boot.settle(ws)
    assert len(was) == 4


class Asked:
    """A console's half `asks_first` reads: what it says and what it opens."""

    def __init__(self, told=False, left=(), held=()):
        self.netplay = None
        self.left = list(left)
        self.system = {"own_start_told": told}
        self.system = types.SimpleNamespace(get=self.system.get, set=self.system.__setitem__)
        self.confirm = types.SimpleNamespace(tell=lambda *a: self.said.append(a),
                                             offer=lambda *a, no=None: self.said.append(a))
        self.said = []
        self.procs = types.SimpleNamespace(list=[types.SimpleNamespace(
            title=lambda t=t: t, run=types.SimpleNamespace(project=types.SimpleNamespace(
                cart={"path": "/carts/" + t}))) for t in held])

    def keep_everything(self):
        return self.left


@pytest.fixture
def able(monkeypatch):
    monkeypatch.setattr(game_boot, "moy_kernel", types.SimpleNamespace(game=print))


def cart_of():
    return {"start": "own", "path": "/carts/retro", "title": "Zmaj"}


def test_the_first_start_says_what_it_does_and_open_opens_it(able):
    ws, cart, opened = Asked(), cart_of(), []
    assert game_boot.asks_first(ws, cart, opened.append, cart)
    title, lines, then = ws.said[0]
    assert title == "Start Zmaj?" and [t for t, _tone in lines] == list(game_boot.ABOUT)
    assert opened == []
    then()
    assert opened == [cart] and not game_boot.asks_first(ws, cart, opened.append, cart)
    assert not game_boot.asks_first(ws, cart_of(), opened.append, cart), "said once a console"


def test_a_held_game_is_named_each_time(able):
    ws, cart = Asked(told=True, held=("Harpoon",)), cart_of()
    assert game_boot.asks_first(ws, cart, print, cart)
    assert [t for t, _tone in ws.said[0][1]] == [game_boot.PAUSED % "Harpoon"]


def test_a_service_that_tells_news_is_said_to_be_deaf_meanwhile(able, monkeypatch):
    from runtime import devices, scheduler
    may = {7: ("notifications", "prefs"), 8: ("http", "prefs")}
    for pid in may:
        monkeypatch.setitem(scheduler.SCHED.procs, pid, types.SimpleNamespace(pid=pid, state=None, kind="", name=""))
    monkeypatch.setattr(devices, "grants", may.get)
    ws, cart, opened = Asked(told=True), cart_of(), []
    assert not game_boot.asks_first(ws, cart, print, cart), "achievements come from the game, and one that is silent tells none"
    may[8] = ("http", "notifications")
    assert game_boot.asks_first(ws, cart, opened.append, cart)
    _title, lines, then = ws.said[0]
    assert [t for t, _tone in lines] == [game_boot.DEAF]
    then()
    assert opened and not game_boot.asks_first(ws, cart_of(), print), "said once a console"
    ws = Asked(held=("Harpoon",))
    assert game_boot.asks_first(ws, cart_of(), print)
    assert [t for t, _tone in ws.said[0][1]] == [*game_boot.ABOUT, game_boot.PAUSED % "Harpoon", game_boot.DEAF]


def test_what_cannot_be_saved_keeps_the_game_from_starting(able):
    ws, cart, opened = Asked(told=True, left=("Paint",)), cart_of(), []
    assert game_boot.asks_first(ws, cart, opened.append, cart)
    title, lines = ws.said[0]
    assert title == "Can't start yet" and lines[0][0] == "Paint could not be saved." and opened == []


def test_a_cart_with_no_start_of_its_own_is_asked_nothing(able):
    ws = Asked()
    assert not game_boot.asks_first(ws, {"path": "/carts/x"}, print)
    assert ws.said == []


def test_the_header_that_names_the_start_takes_its_own_settings():
    """moy_l2.h answers for a board with one start where the platform's and the
    configuration's names are not in yet: a file that included it first had
    no moy_kernel.game, and a PPA that asked for the console's cache line."""
    text = (ROOT / "native/moy_kernel/moy_l2.h").read_text()
    asks = text.index("#if defined(MOY_ON_BOARD)")
    assert text.index('#include "moy_platform.h"') < text.index('#include "sdkconfig.h"') < asks


def test_a_game_with_no_data_and_no_files_starts(lib, monkeypatch):
    """elf_run hands None for a channel the module opens no row of."""
    import sys
    for name, mod in (("moy_loop", types.SimpleNamespace(light_top=lambda: 90)),
                      ("wm", types.SimpleNamespace(bezel=lambda ws: 0)),
                      ("game_card", types.SimpleNamespace(packed=lambda ws, title, top: b"card"))):
        monkeypatch.setitem(sys.modules, name, mod)
    wrote, went = [], []
    monkeypatch.setattr(game_boot, "_written", lambda buf: wrote.append(buf) or len(buf))
    monkeypatch.setattr(game_boot, "moy_kernel", types.SimpleNamespace(game=lambda *a: went.append(a)))
    ws = types.SimpleNamespace(
        keep_everything=lambda: [], system={}, covers=None, pad_top=False,
        run=types.SimpleNamespace(canvas=types.SimpleNamespace(_wire=[0] * 64), project=None),
        sys_canvas=types.SimpleNamespace(w=1024, h=600, _col=lambda c: 0),
        tpad=types.SimpleNamespace(on=False, packed=lambda *a: ([b"", b""], [(0, 0, 2)] * 3)))
    why = game_boot.start(ws, {"title": "Pong"}, "/sd/x/main.esp32p4.elf", False, 128, 128, None,
                          None, "")
    assert went and why.startswith("this update")
    assert struct.unpack_from("<4s", wrote[0])[0] == b"GMB1"


def test_the_launch_file_is_packed_through_a_window_a_console_has_time_for():
    """The packer compares every byte with its whole window: at 4 KB the 430 KB
    of a pad's and a card's pictures ran into the watchdog."""
    text = (ROOT / "runtime/run/game_boot.py").read_text()
    assert "deflate.DeflateIO(out, deflate.RAW, 5)" in text
