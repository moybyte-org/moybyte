"""A game's unsaved progress and the ways out of it: Retro's save
(experiments/retro_go/port/moy_rg_save.c) under the console's ends of a run
(`Spine.end_run`, `Spine.exit_to_caller`, `Procs.launch`). A game whose
memory changed a few frames ago, sooner than its save's rule would write it,
is left by each door there is, and the change is in the file before the next
cart opens and in the same game opened again. The cart is
tests/fixtures/retro/keeper.c with the port's own save and pause row,
built as the host's native module; experiments/retro_go/save_check.py plays
the same over the emulators. A wasm module, a browser's, hears of no end
but its own quit, so what it has to be is quick: a change a third of a second
old is in the file whatever comes next.
"""

import json
import os
import subprocess
import time

import pytest

from runtime import intents as I
from ws_helpers import frames_until, make_drv, no_unlock_banner, open_cart, quiesce

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.path.join(ROOT, "experiments", "retro_go", "port")
SOURCES = [os.path.join(ROOT, "tests", "fixtures", "retro", "keeper.c"),
           os.path.join(PORT, "moy_rg_save.c"), os.path.join(PORT, "moy_rg_match.c")]
ROM = "application/x-gameboy-rom"
TITLE, OTHER = "Keeper", "Star Catcher"
N = 32768
DT = 1 / 30


@pytest.fixture(scope="module")
def module(tmp_path_factory):
    from tools import elf_cart
    if not elf_cart.available("host"):
        pytest.skip("no host C compiler")
    out = str(tmp_path_factory.mktemp("keeper") / "main.host.elf")
    return elf_cart.build_module(SOURCES, "host", out, cflags=["-I", PORT],
                                 signed=False, cart=True)


@pytest.fixture(scope="module")
def wasm(tmp_path_factory):
    from runtime import moy_wasm
    from tools import jet_cart
    sdk = jet_cart.wasi_sdk()
    if sdk is None or not moy_wasm.available():
        pytest.skip("no wasi-sdk, or no host wasm tier")
    out = str(tmp_path_factory.mktemp("keeper_wasm") / "main.wasm")
    subprocess.run(
        [os.path.join(sdk, "bin", "clang"), "--target=wasm32-wasip1", "-mexec-model=reactor",
         "--sysroot=" + os.path.join(sdk, "share", "wasi-sysroot"), "-O2", "-w",
         "-Wl,--initial-memory=262144", "-Wl,--max-memory=262144",
         "-Wl,--export=__stack_pointer", "-I", os.path.join(ROOT, "sdk", "include"),
         "-I", PORT, "-o", out] + SOURCES + [os.path.join(PORT, "moy_wasi.c")], check=True)
    return out


class _Console:
    """A console with the cart on its shelf, `module` its host's native
    module, or its wasm one, as a page's is."""

    def __init__(self, tmp_path, module, **kw):
        import app_perms
        import shutil
        from runtime import host_app
        root = tmp_path / "carts"
        host_app.moy_carts.ensure_dirs(str(root))
        cart = root / "keeper.moy"
        cart.mkdir()
        self.tier = "WasmRun" if module.endswith(".wasm") else "ElfGame"
        native = [] if self.tier == "WasmRun" else ["host"]
        man = {"format": "moy-3", "title": TITLE, "id": "local.keeper", "runtime": "wasm",
               "main": "main.wasm", "memory": 4, "canvas": "320x240", "input": ["buttons"],
               "writable": ["saves/"], "extensions": ["moybyte.app"],
               "moybyte": {"type": "game", "native": native, "handles": [ROM],
                           "modules": {"main": {"types": [ROM], "native": native}}}}
        (cart / "manifest.json").write_text(json.dumps(man))
        (cart / "main.wasm").write_bytes(b"\0asm\1\0\0\0")
        shutil.copy(module, str(cart / os.path.basename(module)))
        self.kept = tmp_path / "apps" / "keeper"
        self.ws = ws = no_unlock_banner(host_app.build_workstation(str(root), **kw))
        if ("elf" if native else "wasm") not in ws.runtimes:
            pytest.skip("no host tier for the module")
        ws.consent.opt(app_perms.app_id(man), "full_access", True)
        quiesce(ws)
        for i in range(2):
            ws.carts_store.save_file("roms", "rom%d.gb" % i, bytes([i]) * 64, ws.carts_root)
        self.drv = make_drv(ws)
        I.INTENTS.reset()
        self.frames()

    def frames(self, n=3):
        for _ in range(n):
            self.drv.frame(DT)
            assert self.ws.run.player.cart_error is None, self.ws.run.player.cart_error

    def key(self, name):
        self.drv.press(name)
        self.frames(2)

    def until(self, seen):
        return frames_until(lambda: self.frames(1), seen)

    def shown(self):
        """The count the game shows."""
        return self.ws.run.canvas.pix(0, 0)

    def play(self):
        """A pressed, and the game shows it counted: its memory has changed."""
        count = self.shown() + 1
        self.key("a")
        assert self.until(lambda: self.shown() == count), (self.shown(), count)

    def library(self):
        """The library on the glass, opened where it is not what runs."""
        if not self.runs_library():
            open_cart(self.ws, TITLE)
        assert self.until(self.on_library)

    def pick(self, rom=0):
        """The library opens a ROM; the count its game shows."""
        assert I.INTENTS.open_with(self.ws.run.player.pid, "Roms/rom%d.gb" % rom)
        pl = self.ws.run.player         # its first update puts its row up, before its first picture
        assert self.until(lambda: pl.menu and pl.lua and getattr(pl.lua, "presented", 1))
        c = self.ws.cart
        assert str(c.get("opened") or "").endswith("/Roms/rom%d.gb" % rom)
        assert type(self.ws.run.player.lua).__name__ == self.tier
        return self.shown()

    def runs_library(self):
        c = self.ws.cart
        return (c is not None and c.get("title") == TITLE and not c.get("opened")
                and self.ws.wm.top_is_player() and self.ws.run.player.lua is not None)

    def on_library(self):
        return self.runs_library() and self.shown() == 15

    def saved(self):
        """The one save on the medium as its count, None with no file."""
        files = sorted(f for f in os.listdir(str(self.kept)) if f.endswith(".sav")) if self.kept.is_dir() else []
        if not files:
            return None
        assert len(files) == 1 and files[0].endswith(".sav"), files
        got = (self.kept / files[0]).read_bytes()
        assert got == got[:1] * N
        return got[0]

    def card(self, row):
        ws = self.ws
        if ws.plays_fullscreen():
            self.drv.system_key()
        else:
            ws.pause.show()
        self.frames(2)
        assert ws.pause.open and row in ws.pause.rows, ws.pause.rows
        for _ in range(ws.pause.rows.index(row)):
            self.key("down")
        self.key("a")

    def leave(self, way):
        """By another cart opened, or by a row of the card, whose library
        follows: the game's own row ends it when the game hears it."""
        if way == "another cart":
            open_cart(self.ws, OTHER)
            self.frames()
        else:
            self.card(way)
            assert self.until(self.on_library)

    def opens(self):
        """What the medium holds at each `Workstation.open` from here on."""
        seen, was = [], self.ws.open

        def opened(cart=None, *a, **k):
            seen.append(((cart or {}).get("title"), self.saved()))
            return was(cart, *a, **k)
        self.ws.open = opened
        return seen

    def end(self):
        I.INTENTS.reset()
        self.ws.spine.exit()


@pytest.fixture
def hand(tmp_path, module):
    c = _Console(tmp_path, module)
    yield c
    c.end()


@pytest.fixture
def desk(tmp_path, module):
    c = _Console(tmp_path, module, sys_size=(1024, 600), font_scale=1, windowed=True)
    c.ws.home.open_desk()
    yield c
    c.end()


def _again(c, count):
    """The game opened from the library again, its progress there."""
    c.library()
    assert c.pick() == count


@pytest.mark.parametrize("row", ["Quit", "Choose another game"])
def test_a_row_that_leaves_for_the_library_keeps_the_save(hand, row):
    hand.library()
    assert hand.pick() == 0
    for count in (1, 2):
        hand.play()
        assert hand.saved() == (count - 1 or None), "written before it was left"
        seen = hand.opens()
        hand.card(row)
        hand.until(hand.on_library)
        assert seen and seen[0] == (TITLE, count), "the library opened on %r" % seen
        _again(hand, count)


def _refused(c):
    """The save's file cannot be written: a folder stands where it is staged
    (moy_files.h's "~part"), and the rest of the cart's own folder can be."""
    c.play()

    def frame():                        # the writer's thread goes by the wall's clock
        c.frames(1)
        time.sleep(0.01)
    assert frames_until(frame, lambda: c.saved() == 1)
    name, = os.listdir(str(c.kept))
    (c.kept / (name + "~part") / "x").mkdir(parents=True)


def _said(c):
    """Whether the library says it, the game gone."""
    c.library()
    return c.ws.run.canvas.pix(1, 0) == 1


@pytest.mark.parametrize("way", ["Quit", "Choose another game", "another cart"])
def test_a_save_that_fails_as_the_game_is_left_is_said_by_the_library(hand, way):
    hand.library()
    hand.pick()
    _refused(hand)
    hand.play()
    hand.leave(way)
    assert _said(hand)


@pytest.mark.parametrize("way", ["its window's X", "closed while held"])
def test_a_save_that_fails_as_the_desk_closes_the_game_is_said_by_the_library(desk, way):
    ws = desk.ws
    desk.library()
    ws.wm.play_in_window()
    desk.frames()
    desk.pick()
    _refused(desk)
    desk.play()
    if way == "its window's X":
        ws.wm.close_window_kind("desktop")
    else:
        open_cart(ws, OTHER)
        ws.procs.close(ws.procs.list[0])
    desk.frames()
    assert _said(desk)


def test_a_save_that_was_kept_says_nothing(hand):
    hand.library()
    hand.pick()
    hand.play()
    hand.leave("Quit")
    assert hand.saved() == 1 and not _said(hand)


@pytest.mark.parametrize("way", ["Quit", "Choose another game", "another cart"])
@pytest.mark.parametrize("dead", [True, False])
def test_a_storage_that_takes_no_file_is_said_by_the_console(hand, way, dead):
    """A card pulled out takes no note of the game's either. A refused save
    that left one is the library's to say, and the console says nothing."""
    from notifications import NOTES
    NOTES.reset()
    hand.library()
    hand.pick()
    _refused(hand)
    if dead:
        os.chmod(str(hand.kept), 0o555)
        if os.access(str(hand.kept), os.W_OK):
            pytest.skip("a user no folder refuses")
    hand.play()
    hand.leave(way)
    os.chmod(str(hand.kept), 0o755)
    assert [n.summary for n in NOTES.list] == ["Last save not kept"] * dead
    assert _said(hand) is not dead
    NOTES.reset()


def test_the_windows_x_keeps_the_save(desk):
    ws = desk.ws
    desk.library()
    ws.wm.play_in_window()
    desk.frames()
    desk.pick()
    desk.play()
    assert desk.saved() is None
    ws.wm.close_window_kind("desktop")
    assert desk.saved() == 1
    desk.frames()
    _again(desk, 1)


def test_another_cart_opened_over_the_game_keeps_the_save(hand):
    """A handheld's launch over a game that plays ends it."""
    hand.library()
    hand.pick()
    hand.play()
    assert hand.saved() is None
    open_cart(hand.ws, OTHER)
    assert hand.saved() == 1
    hand.frames()
    assert [hand.ws.run.project.pmem.cell(i) for i in range(8)] == [0] * 8      # its own cart's
    _again(hand, 1)
    assert hand.ws.run.project.pmem.cell(7) == 1


def test_another_rom_opened_over_a_minimised_game_keeps_the_save(hand):
    """A cart has one run: a ROM Files opens ends the held game first, so
    its save is written before the ROM's own is looked for."""
    ws = hand.ws
    hand.library()
    hand.pick()
    hand.play()
    hand.card("Minimise")
    hand.frames()
    assert len(ws.procs.list) == 1
    open_cart(ws, "Files")
    hand.frames()
    seen = hand.opens()
    assert I.INTENTS.open_with(I.SHELL, "Roms/rom1.gb")
    hand.frames()
    assert not ws.procs.list and str(ws.cart.get("opened")).endswith("/Roms/rom1.gb")
    assert hand.saved() == 1, seen
    hand.card("Quit")
    hand.frames()
    _again(hand, 1)


def test_another_cart_opened_beside_a_game_on_the_desk_keeps_the_save(desk):
    """On a desk the game goes on in its own window, its change written as
    any that rests; closed, it is what the game opened again has."""
    ws = desk.ws
    desk.library()
    ws.wm.play_in_window()
    desk.frames()
    desk.pick()
    desk.play()
    open_cart(ws, OTHER)
    desk.frames()
    assert [p.title() for p in ws.procs.list] == [TITLE]
    ws.procs.close(ws.procs.list[0])
    assert desk.saved() == 1
    desk.frames()
    _again(desk, 1)


@pytest.mark.parametrize("way", ["Quit", "Choose another game", "another cart", "another ROM",
                                 "a page that closes"])
def test_a_wasm_game_saved_a_moment_ago_has_its_save(tmp_path, wasm, way):
    """A person sees the game save, then leaves: by then a wasm module has
    written it, for nothing tells it of an end (a page that closes tells no
    one). Played on, it writes nothing more."""
    c = _Console(tmp_path, wasm)
    try:
        ws = c.ws
        c.library()
        assert c.pick() == 0
        c.key("a")
        c.frames(18)                    # with the press's, a third of a second of a game's frames
        if way == "a page that closes":
            assert c.saved() == 1       # nothing after it runs
            c.frames(60)
            assert c.saved() == 1
            return
        if way == "another cart":
            open_cart(ws, OTHER)
        elif way == "another ROM":
            assert I.INTENTS.open_with(I.SHELL, "Roms/rom1.gb")
        else:
            c.card(way)
        assert c.saved() == 1
        c.frames()
        _again(c, 1)
    finally:
        c.end()
