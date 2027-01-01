"""A native game in the Player (native/moy_elf/moy_os.h, A GAME;
runtime/run/elf_run.py): tests/fixtures/elf/elf_game.moy, built for the host
by the SDK (tools/elf_cart.py), opened from the home. It draws its screen
with libmoy's raster linked into the module and with a pixel it writes
itself, and the Player shows what it presents, feeds it the buttons, pauses
it, ends it on its quit and on its stop, and shows the stop card for a trap.
"""

import json
import os
import shutil
import subprocess
import time

import pytest

from tests.test_os_table import MACHINE, _table, check  # noqa: F401 -- the fixture
from tests.test_sdk_libm import _applied, _readelf
from ws_helpers import open_cart

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "elf", "elf_game.moy")
DT = 1 / 30


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    from tools import elf_cart
    dst = str(tmp_path_factory.mktemp("elfgame") / "elf_game.moy")
    elf_cart.build(FIXTURE, dst, ["host"], signed=False)
    return dst


@pytest.fixture
def ws(tmp_path, built):
    from runtime.host_app import build_workstation
    from runtime.moy_input import InputTable
    carts = tmp_path / "carts"
    carts.mkdir()
    shutil.copytree(built, str(carts / "elf_game.moy"))
    ws = build_workstation(str(carts))
    if "elf" not in ws.runtimes:
        pytest.skip("no host native tier")
    ws.input = InputTable()
    yield ws
    lua = ws.run.player.lua
    if lua is not None:
        lua.close()


def _frames(ws, n=1, press=None):
    src = ws.input.source("kbd")
    for i in range(n):
        if press is not None:
            src.set_button(press, i == 0)
        ws.input.begin_frame()
        ws.frame(DT)


def _until(ws, seen):
    """Frames until `seen()` answers true, and its answer: the game runs on a
    thread of its own, so how many frames it takes to read one and show what
    it made of it is the machine's. One that never does is the red, after
    half a minute."""
    till = time.monotonic() + 30
    while not seen() and time.monotonic() < till:
        _frames(ws)
    return seen()


def _ended(ws):
    return ws.run.player.cart_error is not None or ws.screen == "launcher"


def _square(ws):
    """Where the game's 8x8 square of 8 is on the run's canvas: its top-left."""
    cv = ws.run.canvas
    for y in range(cv.h):
        for x in range(cv.w):
            if cv.pix(x, y) == 8:
                return x, y
    return None


def _start(ws):
    open_cart(ws, "Game Native")
    p = ws.run.player
    assert p.cart_error is None, p.cart_error
    _frames(ws, 3)
    return p


def test_a_native_game_plays_its_frames_in_the_player(ws):
    p = _start(ws)
    from runtime.elf_run import ElfGame
    assert isinstance(p.lua, ElfGame), "the Player did not open the native run"
    cv = ws.run.canvas
    assert _until(ws, lambda: _square(ws)) == (16, 16), "libmoy's rectfill is not on the canvas"
    assert cv.pix(0, 0) == 1, "the screen libmoy cleared is not on the canvas"
    assert cv.pix(cv.w - 1, cv.h - 1) == 11, "the pixel the game wrote itself is not there"


def test_it_takes_its_buttons(ws):
    _start(ws)
    src = ws.input.source("kbd")
    src.set_button("right", True)
    _until(ws, lambda: (_square(ws) or (0, 0))[0] >= 16 + 4 * 2)
    src.set_button("right", False)
    x, y = _square(ws)
    assert y == 16 and x >= 16 + 4 * 2, (x, y)


def test_held_aside_it_reads_no_buttons(ws):
    """A run held aside (runtime/shell/procs.py) is muted, as every tier's
    run is: its frames carry no buttons until it is given back."""
    p = _start(ws)
    _until(ws, lambda: _square(ws))
    p.lua.mute(True)
    src = ws.input.source("kbd")
    src.set_button("right", True)
    drawn = p.lua.presented
    _until(ws, lambda: p.lua.presented >= drawn + 4)
    assert _square(ws) == (16, 16)
    p.lua.mute(False)
    _until(ws, lambda: _square(ws)[0] > 16)
    src.set_button("right", False)
    x, y = _square(ws)
    assert y == 16 and x > 16, (x, y)


def test_a_pause_holds_it_and_resume_goes_on(ws, monkeypatch):
    p = _start(ws)
    sent = []
    was = p.lua._e.frame
    monkeypatch.setattr(p.lua._e, "frame", lambda *a: (sent.append(a), was(*a))[1])
    _frames(ws, 1)
    assert len(sent) == 1
    ws.pause.show()
    assert ws.pause.open and p.pace.paused
    _frames(ws, 5)
    assert len(sent) == 1, "a paused game was sent frames"
    ws.pause.close()
    src = ws.input.source("kbd")
    src.set_button("down", True)
    assert _until(ws, lambda: (_square(ws) or (0, 0))[1] > 16), "the resumed game did not move"
    src.set_button("down", False)


def test_its_quit_ends_the_run(ws):
    p = _start(ws)
    pid = p.lua.pid
    _frames(ws, 3, press="b")
    _until(ws, lambda: _ended(ws))
    assert p.cart_error is None, p.cart_error
    assert ws.screen == "launcher", ws.screen
    from runtime import elf_binding
    assert elf_binding.info(pid) is None, "the game's process outlived its run"


def test_home_stops_the_game(ws):
    p = _start(ws)
    pid = p.lua.pid
    from runtime import elf_binding
    assert elf_binding.info(pid) is not None
    ws.pause.show()
    ws.pause.choose_row("Quit")
    _frames(ws, 2)
    assert elf_binding.info(pid) is None, "the game's process outlived its run"


def test_a_trap_shows_the_stop_card(ws):
    p = _start(ws)
    pid = p.lua.pid
    _frames(ws, 3, press="a")
    _until(ws, lambda: _ended(ws))
    assert p.cart_error is not None and "SIGSEGV" in p.cart_error, p.cart_error
    card = ws.pause
    assert card.open and card.stopped
    # its src/ to read, its trap's text under Details, and no See why: a
    # native trap has no line to open
    assert card.rows == (card.RESTART, card.SEE_CODE, card.HOME, card.DETAILS)
    from runtime import elf_binding
    assert elf_binding.info(pid) is None
    card.choose_row(card.RESTART)
    _until(ws, lambda: _square(ws))
    assert p.cart_error is None and _square(ws) == (16, 16), "Restart did not play it again"


def test_the_stop_text_names_the_signal_and_the_fault():
    from runtime.elf_run import stop_text
    assert stop_text(139) == "native code stopped: SIGSEGV, a memory fault"
    assert stop_text(3) == "native code ended with status 3"
    got = stop_text(132, (7, "elf.game", 2, 0x1a4, 0))
    assert got.startswith("native code stopped: SIGILL") and "0x1a4" in got


def test_a_game_too_big_for_the_console_gets_the_fit_notice(ws, monkeypatch):
    rt = ws.runtimes["elf"]
    monkeypatch.setattr(rt, "memory", lambda cart=None: (1024, 1024))
    open_cart(ws, "Game Native")
    p = ws.run.player
    assert p.notice is not None and p.lua is None, p.cart_error


def _aside(ws, tmp_path, titles, monkeypatch):
    """`titles` running, each put aside, and memory for the native game only
    once every one of them has ended."""
    for title, kind in titles:
        d = tmp_path / "carts" / (title.lower() + ".moy")
        d.mkdir()
        (d / "manifest.json").write_text(json.dumps({
            "format": "moy-1", "title": title, "id": "local." + title.lower(), "runtime": "lua",
            "main": "main.lua", "moybyte": {"type": kind, "api": 30, "start_page": kind == "app",
                                            "permissions": ["graphics"]}}))
        (d / "main.lua").write_text("function _update() end\nfunction _draw() cls(1) end\n")
    ws.carts.rescan()
    for title, _kind in titles:
        ws.home.launch_named(title)
        _frames(ws, 3)
        assert ws.procs.minimise(), ws.run.player.cart_error
        _frames(ws, 2)
    assert [p.title() for p in ws.procs.list] == [t for t, _k in titles]
    much = 32 * 1024 * 1024
    monkeypatch.setattr(ws.runtimes["elf"], "memory",
                        lambda cart=None: (1024, 1024) if ws.procs.list else (much, much))


class _Tight:
    """Runtime `rt`, whose load, the check behind it, finds no memory while
    anything is put aside."""

    def __init__(self, ws, rt):
        self.ws, self.rt = ws, rt

    def __getattr__(self, name):
        return getattr(self.rt, name)

    def __call__(self, *a, **k):
        if self.ws.procs.list:
            raise RuntimeError("out of memory")
        return self.rt(*a, **k)


@pytest.mark.parametrize("found", ["check", "load"])
def test_an_app_put_aside_gives_a_game_its_memory(ws, tmp_path, monkeypatch, found):
    """A game that finds no room beside an app nobody sees (Moy Home, a game
    opened from it) starts once the app has ended, with nothing asked,
    whether the check before its load found that or the load itself."""
    _aside(ws, tmp_path, [("Room", "app")], monkeypatch)
    if found == "load":
        rt = ws.runtimes["elf"]
        monkeypatch.setattr(rt, "memory", lambda cart=None: (32 << 20, 32 << 20))
        monkeypatch.setitem(ws.runtimes, "elf", _Tight(ws, rt))
    room = ws.procs.list[0].player
    ws.home.launch_named("Game Native")
    _frames(ws, 3)
    p = ws.run.player
    assert p.notice is None and p.cart_error is None and p.lua is not None, p.notice
    assert ws.procs.list == [] and room.lua is None
    assert not ws.confirm.open


@pytest.mark.parametrize("front", [True, False])
def test_the_front_page_that_gave_its_memory_comes_back_after_the_game(ws, tmp_path, monkeypatch, front):
    """The app the console starts in shows again once the game it was closed
    for has ended; another app's place is the shelf."""
    _aside(ws, tmp_path, [("Room", "app")], monkeypatch)
    if front:
        ws.front_page.pick("local.room")
    ws.home.launch_named("Game Native")
    _frames(ws, 3)
    assert ws.run.player.lua is not None and ws.procs.list == []
    ws.spine.end_run()
    _frames(ws, 3)
    assert (ws.cart or {}).get("title") == ("Room" if front else None)
    assert ws.screen == ("desktop" if front else "launcher")
    if front:                                   # its own end is the shelf, not itself again
        ws.spine.end_run()
        _frames(ws, 3)
        assert ws.screen == "launcher" and ws.procs.back is None


def test_a_game_put_aside_is_asked_about(ws, tmp_path, monkeypatch):
    """What a game holds is its play, so it ends only on the person's word;
    the app beside it has gone by then."""
    _aside(ws, tmp_path, [("Room", "app"), ("Play", "game")], monkeypatch)
    ws.home.launch_named("Game Native")
    _frames(ws, 2)
    assert [p.title() for p in ws.procs.list] == ["Play"]
    assert ws.confirm.open and ws.confirm.title == "Close Play?", ws.confirm.title
    assert ws.run.player.lua is None and ws.run.player.notice is None
    ws.confirm._act()
    _frames(ws, 3)
    assert ws.procs.list == [] and ws.run.player.lua is not None, ws.run.player.notice


def test_a_module_whose_wasm_is_the_browsers_alone_is_refused_on_another_chip(tmp_path, built):
    """A cart module that names `"wasm": "browser"` (cart_modules.py), run on
    a console whose chip its native modules leave out (here the host, as an
    S3 is for a Game Boy Advance ROM), is refused before anything loads, on
    the notice that says this console cannot play it."""
    from runtime.host_app import build_workstation
    from runtime.moy_input import InputTable
    from runtime import cart_modules
    carts = tmp_path / "carts"
    carts.mkdir()
    dst = carts / "elf_game.moy"
    shutil.copytree(built, str(dst))
    man = json.loads((dst / "manifest.json").read_text())
    man["moybyte"]["modules"] = {"main": {"types": ["application/x-gba-rom"],
                                          "native": ["esp32p4"], "wasm": "browser"}}
    (dst / "manifest.json").write_text(json.dumps(man))
    ws = build_workstation(str(carts))
    if "elf" not in ws.runtimes:
        pytest.skip("no host native tier")
    ws.input = InputTable()
    cart = next(c for c in ws.carts.all if c["title"] == "Game Native")
    run = cart_modules.run_of(cart, "application/x-gba-rom", str(tmp_path / "x.gba"))
    ws.open(run)
    p = ws.run.player
    en = json.load(open(os.path.join(ROOT, "native", "moy_spine", "strings", "en.json")))
    assert p.lua is None
    assert p.notice == en["strings"]["say.faster_text"]
    assert p.notice_title == en["strings"]["say.faster"]


def test_a_module_whose_wasm_the_copy_went_without_says_where_it_plays(tmp_path, built, monkeypatch):
    """A console whose store had no room for the whole cart installs it
    without the browser's wasm (cart_index.plan): the page it serves, which
    has no native tier, says the game plays on the console, and the console,
    with the cart's native code off, how to turn it on."""
    from runtime.host_app import build_workstation
    from runtime.moy_input import InputTable
    from runtime import cart_modules
    import app_perms
    carts = tmp_path / "carts"
    carts.mkdir()
    dst = carts / "elf_game.moy"
    shutil.copytree(built, str(dst))
    man = json.loads((dst / "manifest.json").read_text())
    man["runtime"] = "wasm"
    man["memory"] = 1
    man["moybyte"]["modules"] = {"gbc": {"types": ["application/x-gba-rom"], "native": ["host"]}}
    (dst / "manifest.json").write_text(json.dumps(man))
    ws = build_workstation(str(carts))
    if "wasm" not in ws.runtimes:
        pytest.skip("no host wasm tier")
    ws.input = InputTable()
    cart = next(c for c in ws.carts.all if c["title"] == "Game Native")
    run = cart_modules.run_of(cart, "application/x-gba-rom", str(tmp_path / "x.gba"))
    assert run["main"] == "gbc.wasm"
    words = json.load(open(os.path.join(ROOT, "native", "moy_spine", "strings", "en.json")))["strings"]
    p = ws.run.player
    monkeypatch.setattr(app_perms, "tier_of", lambda cart, rec=None: "wasm")
    for chip, say in ((None, "say.no_browser"), ("host", "say.no_wasm")):
        monkeypatch.setitem(app_perms._HERE, "chip", chip)
        monkeypatch.setattr(app_perms, "CONFINING", ())
        ws.open(dict(run))
        assert p.notice_title == words[say] and p.notice == words[say + "_text"]


def test_a_module_that_states_its_memory_is_held_to_it_before_it_loads(tmp_path, built, monkeypatch):
    """A module's `heap` (cart_modules.py), with the ROM it holds, is
    in what its start is held to: more than the console has free, in all or
    in one block, and it is refused before anything loads, on the notice that
    names both amounts; the same module plays where there is room."""
    from runtime.host_app import build_workstation
    from runtime.moy_input import InputTable
    from runtime import cart_modules
    carts = tmp_path / "carts"
    carts.mkdir()
    dst = carts / "elf_game.moy"
    shutil.copytree(built, str(dst))
    man = json.loads((dst / "manifest.json").read_text())
    man["moybyte"]["modules"] = {"main": {"types": ["application/x-gba-rom"], "native": ["host"],
                                          "heap": [2048, 1024, 4096]}}
    (dst / "manifest.json").write_text(json.dumps(man))
    ws = build_workstation(str(carts))
    if "elf" not in ws.runtimes:
        pytest.skip("no host native tier")
    ws.input = InputTable()
    rom = tmp_path / "x.gba"
    rom.write_bytes(bytes(3 * 1024 * 1024))
    cart = next(c for c in ws.carts.all if c["title"] == "Game Native")
    run = cart_modules.run_of(cart, "application/x-gba-rom", str(rom))
    rt = ws.runtimes["elf"]
    alone, with_heap = rt.footprint(cart), rt.footprint(run)
    assert with_heap == (alone[0] + 5 * 1024 * 1024, 3 * 1024 * 1024)       # the file whole in one
    small = tmp_path / "y.gba"
    small.write_bytes(bytes(4096))
    assert rt.footprint(dict(run, opened=str(small))) == (alone[0] + 2048 * 1024 + 4096, 1024 * 1024)
    # A console that makes a big mapping of pages needs no one block for it.
    with monkeypatch.context() as m:
        m.setattr(type(rt), "pages", lambda self: 256 * 1024)
        assert rt.footprint(run) == (with_heap[0], alone[1])
    p = ws.run.player
    for free, want in (((5000000, 4000000), "4.7 MB free"), ((9000000, 1000000), "is 0.9 MB")):
        monkeypatch.setattr(type(rt), "memory", lambda self, free=free: free)
        ws.open(dict(run))
        assert p.lua is None and want in p.notice, p.notice
    monkeypatch.setattr(type(rt), "memory", lambda self: (9000000, 4000000))
    ws.open(dict(run))
    assert p.lua is not None and p.notice is None, p.cart_error
    p.lua.close()
    # One that plays with a megabyte of it: the most there is room for, what
    # the ledger can drop (an earlier test's picture) counted in.
    from runtime.run import elf_run
    spare = elf_run._mem.stats()[elf_run.SPARE]
    paged = dict(run, heap=run["heap"][:3] + (1024 * 1024,))
    for free, kib in ((9000000, 3072), (alone[0] + (2048 + 2688) * 1024 + 5, 1664), (4000000, 1024)):
        monkeypatch.setattr(type(rt), "memory", lambda self, free=free: (free - spare, 4000000))
        total, block = rt.footprint(paged)
        assert block == 1024 * 1024             # which it need not hold in one
        assert (total - alone[0], paged["opened_kib"]) == ((2048 + kib) * 1024, kib)
    held = dict(run, heap=(2048 * 1024, 4096, 4096 * 1024, 1024 * 1024))
    total, block = rt.footprint(held)           # nor the least of it, given that alone
    assert held["opened_kib"] == 1024 and block < 1024 * 1024
    # What more it plays better with is no part of what it is refused for, and
    # its run is told whether the console holds it.
    assert cart_modules._heap([1, 2]) == (1024, 2048, 0, 0, 0)
    assert cart_modules._heap([1, 2, 3]) == (1024, 2048, 3072, 3072, 0)
    assert cart_modules._heap([1, 2, 3, 2]) == (1024, 2048, 3072, 2048, 0)
    better = dict(run, heap=run["heap"][:4] + (2 * 1024 * 1024,))
    assert rt.footprint(better) == with_heap
    monkeypatch.setattr(type(rt), "memory", lambda self: (9000000, 4000000))
    monkeypatch.setattr(type(rt), "pages", lambda self: 256 * 1024)
    for room, told in ((True, "2048"), (False, "0")):
        needs = []
        monkeypatch.setattr(elf_run._mem, "need", lambda total, block, room=room: needs.append(total)
                            or room or total <= with_heap[0])
        ws.open(dict(better))
        assert str(p.ns["_moy_cfg"]["room_kib"]) == told
        assert needs[:2] == [with_heap[0], with_heap[0] + 2560 * 1024]
        assert needs[-1] == 0               # a host game's memory is not the ledger's
        p.lua.close()
    # Whether the console keeps the vector unit for it: this one has none.
    assert "vectors" not in p.ns["_moy_cfg"]
    monkeypatch.setattr(rt.engine, "VECTORS", 1, raising=False)
    ws.open(dict(run))
    assert str(p.ns["_moy_cfg"]["vectors"]) == "1"
    p.lua.close()


def test_a_game_built_for_another_chip_gets_the_chip_notice(tmp_path, built):
    """A native cart with no module for this console (a backup of an S3's
    store restored onto a P4) is refused before it loads, with the notice
    that says so: no run, and no error text of the loader's."""
    from runtime.host_app import build_workstation
    from runtime.moy_input import InputTable
    carts = tmp_path / "carts"
    carts.mkdir()
    dst = carts / "elf_game.moy"
    shutil.copytree(built, str(dst))
    man = json.loads((dst / "manifest.json").read_text())
    man["moybyte"]["native"] = ["esp32s3"]
    (dst / "manifest.json").write_text(json.dumps(man))
    (dst / "main.host.elf").rename(dst / "main.esp32s3.elf")
    ws = build_workstation(str(carts))
    if "elf" not in ws.runtimes:
        pytest.skip("no host native tier")
    ws.input = InputTable()
    open_cart(ws, "Game Native")
    p = ws.run.player
    en = json.load(open(os.path.join(ROOT, "native", "moy_spine", "strings", "en.json")))
    assert p.lua is None
    assert p.notice == en["strings"]["say.chip_text"]
    assert p.notice_title == en["strings"]["say.chip"]
    _frames(ws, 2)
    card = ws.pause
    assert card.rows == (card.HOME, card.DETAILS), "a notice, not a stop: nothing to restart"
    assert p.notice_detail == "no main.host.elf"


def test_a_command_has_no_screen_to_present_to(tmp_path):
    """moy_screen and moy_present answer ENODEV outside a game."""
    from runtime import elf_binding
    from tools import elf_cart
    if not elf_binding.available():
        pytest.skip("no host native tier")
    src = tmp_path / "noscreen.c"
    src.write_text('#include <errno.h>\n#include "moybyte/game.h"\n'
                   "int main(void) { int w, h; char b[4] = {0};\n"
                   "  if (moy_screen(&w, &h) != -1 || errno != ENODEV) return 1;\n"
                   "  if (moy_present(b, 4) != -1 || errno != ENODEV) return 2;\n"
                   "  return 0; }\n")
    mod = elf_cart.build_module([str(src)], "host", str(tmp_path / "noscreen.elf"), signed=False)
    err = elf_binding.service(mod, 9301, "noscreen", elf_binding.UNSIGNED)
    assert err is None, err
    import time
    end = time.time() + 5
    got = []
    while not got and time.time() < end:
        got = [c for p, c in elf_binding.reap() if p == 9301]
        time.sleep(0.01)
    assert got == [0], got


def rows_named(rows, *names):
    """Whether each of `names` is among the ordinals `rows`."""
    at = {r["name"]: i for i, r in enumerate(_table()["rows"])}
    return all(at[n] in rows for n in names)


def _console(carts, src):
    """A console over the folder `carts`, the native cart `src` on its shelf."""
    from runtime.host_app import build_workstation
    from runtime.moy_input import InputTable
    if src is not None:
        shutil.copytree(src, str(carts / os.path.basename(src)))
    ws = build_workstation(str(carts))
    if "elf" not in ws.runtimes:
        pytest.skip("no host native tier")
    ws.input = InputTable()
    return ws


@pytest.fixture(scope="module")
def kept(tmp_path_factory):
    from tools import elf_cart
    dst = str(tmp_path_factory.mktemp("elfkept") / "elf_kept.moy")
    elf_cart.build(os.path.join(ROOT, "tests", "fixtures", "elf", "elf_kept.moy"), dst, ["host"],
                   signed=False)
    return dst


def _kept(ws, press=0):
    """Kept Native opened and A pressed `press` times, each once the game
    shows the one before counted and kept: its first three pixels."""
    open_cart(ws, "Kept Native")
    assert ws.run.player.cart_error is None, ws.run.player.cart_error

    def shown():
        return [ws.run.canvas.pix(x, 0) for x in range(3)]
    _until(ws, lambda: ws.run.player.lua.presented)
    for n in range(shown()[0] + 1, shown()[0] + 1 + press):
        _frames(ws, 2, press="a")
        _until(ws, lambda: shown()[:2] == [n, n])
    return shown()


def test_a_game_that_is_native_alone_sounds_and_keeps_its_cells_and_files(tmp_path, kept, monkeypatch):
    """A game with no wasm module has the channels a compiled cart's has: it
    beeps, its stream plays, and its pmem and the file it wrote are there on
    a console started again."""
    from runtime import audio_binding
    carts = tmp_path / "carts"
    carts.mkdir()
    ws = _console(carts, kept)
    from runtime import elf_run
    heard = []
    was = elf_run.drain_audio
    monkeypatch.setattr(elf_run, "drain_audio", lambda au, ops, rows: was(
        au, ops, [heard.append(tuple(r)) or r for r in rows]))
    assert _kept(ws, press=2) == [2, 2, 0]
    assert [h[:3] for h in heard] == [(2, 440, 50)] * 2
    a = audio_binding.get()
    if a is not None:
        assert a.snd_counts(ws.run.player.lua._snd[1])[0] > 0, "its stream queued nothing"
    ws.spine.exit()
    ws = _console(carts, None)
    assert _kept(ws) == [2, 2, 0], "what the last run kept is gone"
    ws.spine.exit()


def test_another_cart_opening_over_a_native_game_leaves_each_its_own_cells(tmp_path, kept):
    """The cells of a game another opens over are saved to its own cart, and
    the other's are as they were."""
    from ws_helpers import saved_pmem
    carts = tmp_path / "carts"
    carts.mkdir()
    ws = _console(carts, kept)
    open_cart(ws, "Star Catcher")
    path = ws.cart["path"]
    ws.run.project.pmem.cell(7, 77)
    ws.run.project.pmem.flush()
    ws.spine.exit()
    assert _kept(ws, press=1)[0] == 1
    open_cart(ws, "Star Catcher")       # with no exit between
    _frames(ws, 3)
    assert ws.cart["path"] == path
    assert saved_pmem(path)[7] == 77
    assert saved_pmem(carts / "elf_kept.moy")[7] == 1
    ws.spine.exit()


COLOURS_C = r"""
#include "moybyte/game.h"
int main(void) {
    int w, h;
    static uint16_t px[640 * 480];
    if (moy_screen(&w, &h) != 0 || moy_present_size(w, h, 0, 0, w, h) != 0) return 2;
    for (int i = 0; i < w * h; i++) px[i] = 0x07E0;
    moy_frame_t f;
    while (moy_game_frame(&f, NULL)) moy_present(px, (size_t)w * (size_t)h * 2);
    return 0;
}
"""


def test_a_game_that_is_native_alone_shows_a_frame_of_colours(tmp_path):
    from tools import elf_cart
    src, carts = tmp_path / "green.moy", tmp_path / "carts"
    (src / "src").mkdir(parents=True)
    carts.mkdir()
    (src / "src" / "green.c").write_text(COLOURS_C)
    (src / "manifest.json").write_text(json.dumps({
        "title": "Green Native", "id": "elf.green",
        "moybyte": {"type": "game", "permissions": ["full_access"]}}))
    elf_cart.build(str(src), str(carts / "green.moy"), ["host"], signed=False)
    ws = _console(carts, None)
    open_cart(ws, "Green Native")
    _until(ws, lambda: ws.run.player.lua.presented)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    cv = ws.run.canvas
    assert bytes(cv._buf[:2 * cv.w]) == b"\x07\xe0" * cv.w, "its green is not on the canvas"   # the wire's order
    ws.spine.exit()


def test_a_native_game_opens_the_channels_its_module_calls_and_no_other(ws, kept, monkeypatch):
    """One rule for every native game (elf_run.channels), over the rows the
    module lists, whose ordinals are the table's: a game that calls none is
    handed no data, stream or files."""
    from runtime import elf_binding, elf_run
    rows = {r["name"]: i for i, r in enumerate(_table()["rows"])}
    want = {elf_run.CH_DATA: ["moy_game_data"], elf_run.CH_SOUND: ["moy_game_sound", "moy_game_sfx"],
            elf_run.CH_SND: ["moy_game_snd"], elf_run.CH_PMEM: ["moy_game_pmem"],
            elf_run.CH_FILES: ["moy_game_read", "moy_game_write", "moy_game_erase", "moy_game_list"],
            elf_run.CH_COLOURS: ["moy_present_lut", "moy_present_size"]}
    assert {ch: sorted(calls) for ch, calls in elf_run.CH_ROWS} == {
        ch: sorted(rows[n] for n in names) for ch, names in want.items()}
    cart = {"native": ["host"]}
    path = os.path.join(kept, "main.host.elf")
    every = (elf_run.CH_DATA | elf_run.CH_SOUND | elf_run.CH_SND | elf_run.CH_PMEM | elf_run.CH_FILES)
    assert elf_run.channels(cart, path) == every
    assert elf_run.channels(dict(cart, runtime="wasm"), path) == every | elf_run.CH_COLOURS
    given = []
    was = elf_binding.game
    monkeypatch.setattr(ws.runtimes["elf"].engine, "game",
                        lambda *a: (given.append(a), was(*a))[1])
    p = _start(ws)
    depth, data, folder, writable, snd = given[0][7:]
    assert (depth, data, folder, writable, snd) == (1, None, None, None, 0)
    assert p.lua._sound is None and p.lua._pmem is None


@pytest.mark.parametrize("chip", ["esp32s3", "esp32p4"])
def test_the_game_links_libmoy_for_each_chip_under_the_loader_s_rules(tmp_path, chip, check):
    """The fixture game links for a board's chip with libmoy's raster in it:
    a passing verdict, no import, only the relocations the chip's loader
    applies, and libmoy brings no writable data."""
    import re
    from tools import elf_cart
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain" % chip)
    dst = str(tmp_path / "g.moy")
    elf_cart.build(FIXTURE, dst, [chip], signed=False)
    mod = os.path.join(dst, elf_cart.module_name(chip))
    why, _info = check(open(mod, "rb").read(), MACHINE[chip], len(_table()["rows"]))
    assert why is None, why
    from runtime import elf_run
    assert rows_named(elf_run.elf_rows(mod), "moy_present")
    assert elf_run.channels({"native": [chip]}, mod) == 0
    readelf = _readelf(chip)
    syms = subprocess.run([readelf, "--dyn-syms", "-W", mod], capture_output=True,
                          text=True, check=True).stdout
    assert [ln for ln in syms.splitlines() if re.search(r"\sUND\s+\S+$", ln)] == []
    rel = subprocess.run([readelf, "-r", "-W", mod], capture_output=True, text=True,
                         check=True).stdout
    types = set(re.findall(r"\s(R_[A-Z0-9_]+)\s", rel))
    assert types <= _applied(chip), types - _applied(chip)
    size = elf_cart._tool(chip, "size")
    out = subprocess.run([size, elf_cart.libmoyos(chip)], capture_output=True, text=True,
                         check=True).stdout
    raster = [ln for ln in out.splitlines() if "moy_moy_" in ln]
    assert len(raster) == len(elf_cart.LIBMOY_SOURCES), out
    for line in raster:
        _text, data, bss = (int(v) for v in line.split()[:3])
        assert data == 0 and bss == 0, line
    with open(os.path.join(dst, "manifest.json")) as f:
        assert json.load(f)["moybyte"]["native"] == [chip]

PLAYER_SCRIPT = r'''
import gc
import sys
sys.path.insert(0, @TREE@)
import elf_run


class Engine:
    CHIP = "host"

    def __init__(self):
        self.px = bytearray(32)
        self.n = 0

    def game(self, *args):
        return None

    def screen(self, pid):
        return memoryview(self.px)

    def frame(self, pid, held, pressed, ms, wait, words=None):
        self.n += 1
        return 3 if self.n & 1 else 0

    def unsaved(self):
        return False

    def game_stop(self, pid):
        return 0


class Input:
    cart_quit = False

    def button_masks(self, order, player, out):
        out[0] = 5
        out[1] = 1
        return out


class Canvas:
    w = 8
    h = 4

    def blit_indices(self, px, w, h, x, y):
        pass


class Face:
    def ui_face(self):
        return 0

    def ui_room(self):
        return None


class Player:
    pid = 7
    netplay = None
    face = Face()


class Run:
    canvas = Canvas()
    player = Player()


class WS:
    input = Input()
    run = Run()


class Runtime:
    engine = Engine()

    def module(self, cart):
        return "main.host.elf"

    def _flags(self, cart, net):
        return 0


g = elf_run.ElfGame(Runtime(), WS(), {"id": "elf.game"}, None)
upd, drw = g.update, g.draw
'''

ALLOC_SCRIPT = PLAYER_SCRIPT + r'''
dt = 1 / 30
for _ in range(20):
    upd(dt)
    drw()
# Every name the window stores is bound before it opens: a script's first
# store of a global can grow the script's own globals table.
i = a0 = a1 = 0
gc.collect()
gc.disable()
a0 = gc.mem_alloc()
while i < 200:
    upd(dt)
    drw()
    i += 1
a1 = gc.mem_alloc()
gc.enable()
print("ALLOC", a1 - a0)
'''


def test_a_native_game_s_frame_allocates_nothing(tmp_path):
    """The Player's half of a native game's frame -- the buttons, the frame
    call, the blit of what it presented -- allocates nothing on a board's
    model of MicroPython (.claude/rules/shell.md, a play frame allocates
    NOTHING)."""
    from unix_mp import require_unix_mp, runtime_tree
    exe = require_unix_mp(board_model=True, why="the native game's frame: a board's floats "
                          "are not boxed, the 64-bit build's are")
    script = tmp_path / "alloc.py"
    script.write_text(ALLOC_SCRIPT.replace("@TREE@", repr(runtime_tree())))
    done = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "ALLOC 0\n" in done.stdout, done.stdout


NO_START_SCRIPT = PLAYER_SCRIPT + r'''
import game_boot
ran = []
Engine.game = lambda self, *args: ran.append(args[0])
game_boot.able = lambda: True
game_boot.start = lambda *args: "its launch file: no room"
Player.pace = type("Pace", (), {"resume_text": lambda self, cart: ""})()
g = elf_run.ElfGame(Runtime(), WS(), {"id": "elf.game", "start": "own"}, None)
g.update(1 / 30)
g.draw()
print("RAN", ran, g._e.n > 0)
'''


def test_a_game_whose_own_start_cannot_be_made_plays_beside_the_console(tmp_path):
    from unix_mp import require_unix_mp, runtime_tree
    exe = require_unix_mp(why="the native game's run")
    script = tmp_path / "no_start.py"
    script.write_text(NO_START_SCRIPT.replace("@TREE@", repr(runtime_tree())))
    done = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "PLAY boot: it plays beside the console: its launch file: no room\n" in done.stdout
    assert "RAN ['main.host.elf'] True\n" in done.stdout, done.stdout


CLOCK_SCRIPT = PLAYER_SCRIPT + r'''
import editors_code
import uitree_app
import wasi_run


class Slot:
    """moy_evq's half a WASI app's screen is."""

    def has(self, pid):
        return True

    def listen(self, pid, kind, on):
        return True

    def screen_open(self, pid, w, h, depth):
        return 0

    def screen_pixels(self, pid):
        return bytearray(64)

    def screen_frame(self, pid, held, pressed, ms, wait, words):
        told.append(ms)
        return 3                        # every message taken


class Services:
    def service(self, cart, pid, run):
        return None

    def keep(self, pid):
        pass

    def done(self, pid):
        return False


wasi_run._E = Slot()
Engine.frame = lambda self, pid, held, pressed, ms, wait, words=None: (
    told.append(ms), 3)[1]
app = wasi_run.WasiApp(Services(), WS(), {"id": "wasi.app"}, None)
app._input = lambda: app._masks         # no console to read the input words from
for name, upd in (("game", upd), ("app", app.update)):
    for ms in range(1, 101):
        told = []
        for _ in range(50):
            upd(ms / 1000.0)
        print("CLOCK", name, ms, sum(told))


class Tree(uitree_app.Engine):
    def __init__(self):
        self.frame_no = self.clock = 0
        self.clock_us = [0]
        self.timers = ()

    def _posts(self):
        pass


for ms in range(1, 101):
    page = Tree()
    for _ in range(50):
        page._start(ms / 1000.0)
    print("CLOCK", "page", ms, page.clock)


class Text:
    top = 0

    def scroll(self, rows, cols):
        self.top += rows


for ms in range(1, 101):
    mouse, text = editors_code.TextMouse(), Text()
    mouse.middle(0, 0, True)
    for _ in range(50):
        mouse.autoscroll(text, 0, 5000, ms / 1000.0, 10)
    # at its fastest: MAX rows a second, so MAX thousandths of one a ms
    print("CLOCK", "scroll", ms, (text.top * 1000 + mouse._acc) // mouse.MAX)
'''


def test_a_program_is_told_all_the_time_that_passed(tmp_path):
    """The loop's frames are whole milliseconds and reach a native game
    (elf_run.ElfGame), a WASI app (wasi_run.WasiApp), the clock a page's
    timers go by (uitree_app) and a text's autoscroll (editors_code) as a
    board's floats, a little under them (0.033 is 0.0329999): fifty frames of
    each length come to their milliseconds, none cut off."""
    from unix_mp import require_unix_mp, runtime_tree
    exe = require_unix_mp(board_model=True, why="a program's clock: a board's floats are "
                          "short of the 64-bit build's")
    script = tmp_path / "clock.py"
    script.write_text(CLOCK_SCRIPT.replace("@TREE@", repr(runtime_tree())))
    done = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    lost, seen = {}, 0
    for line in done.stdout.splitlines():
        if line.startswith("CLOCK"):
            _, name, ms, told = line.split()
            seen += 1
            if abs(50 * int(ms) - int(told)) > 1:
                lost.setdefault(name, {})[int(ms)] = 50 * int(ms) - int(told)
    assert seen == 400, done.stdout
    assert not lost, "frames of so many ms lost so many ms in fifty: %r" % lost


@pytest.mark.parametrize("root,told", [("/sd/moybyte/carts", 1), ("/store/carts", None)])
def test_a_module_is_told_where_its_files_lie(root, told):
    from types import SimpleNamespace
    from runtime.run import elf_run
    rt = elf_run.ElfRuntime.__new__(elf_run.ElfRuntime)
    rt.engine = SimpleNamespace()
    rt.ws = SimpleNamespace(cart={"id": "local.x"}, carts_root=root)
    ns = {}
    try:
        rt(ns, "")
    except AttributeError:
        pass                            # the game itself needs a console
    assert (ns.get("_moy_cfg") or {}).get("on_card") == told
