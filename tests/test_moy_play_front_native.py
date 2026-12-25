"""A native game in the kernel loop's front (native/moy_play/moy_play.h, THE
NATIVE GAME IN FRONT): a compiled cart that carries a native module runs it,
the Player hands the run its game (runtime/run/elf_run.py's play_begin), and
the front takes its frames with the VM up. What each check watches for:

  * the run's verdict names the module the console picked ("native"), and
    the Player takes the front for it;
  * a front frame shows the game's RGB565 frame through the board's `frame`
    op, little-endian as the cart made it, and the canvas holds none of it;
  * a palette frame, which the stand-in (like a P4) does not show, is
    written into the canvas in the wire order, the same frame the wasm
    module draws;
  * the game reads a pad's other buttons (x y l r select, and the start its
    manifest lists) as a Lua or a wasm run does, by moy_play_cart_mask;
  * Super hands the frame back with the last frame in the canvas;
  * a game that ends hands the frame back, and the front takes it no more.

A buffer stands in for the board (runtime/host/moy_play.py's `front_ops`);
the run is the real host Player's over the host's native module of
tests/fixtures/wasm/dual.moy.
"""

import ctypes
import json
import os

import pytest

from test_compiled_cart import _frame, _twins

mp = pytest.importorskip("runtime.moy_play")

W, H = 320, 240


def _swapped(b):
    out = bytearray(len(b))
    out[0::2] = b[1::2]
    out[1::2] = b[0::2]
    return bytes(out)


@pytest.fixture
def front_of():
    try:
        mp._play()
    except RuntimeError as exc:
        pytest.skip(str(exc))
    made = []

    def make(tmp_path, mode):
        ws = _twins(tmp_path, mode=mode)
        made.append(ws)
        mp.chrome_notice("", "", "check", 0)
        mp.chrome_toast_arm("", "", "", False, 0)
        mp.chrome_note("", "", "", 0)
        buf = (ctypes.c_uint16 * (W * H))()
        presents, frames = [], []
        return ws, buf, presents, frames

    yield make
    if mp.front_live():
        mp.front_end(mp.END_MENU)
    mp.front_ops(None, 0, 0)
    for ws in made:
        ws.spine.exit()


def _start(ws, buf, presents, frames):
    from ws_helpers import open_cart, quiesce
    ws.front_bind = lambda: mp.front_ops(buf, W, H, presents, frames)
    quiesce(ws)
    open_cart(ws, "Dual N")
    p = ws.run.player
    assert p.cart_error is None, p.cart_error
    assert type(p.lua).__name__ == "ElfGame"
    assert p.verdict[0] == "elf" and p.verdict[2] == "native", p.verdict
    assert p.front is True, "the Player did not take the front"


def _shown(frames, n=6):
    """`n` front frames, the last that showed one through the frame op."""
    got = None
    for i in range(1, 40):
        mp.front_frame(1000 + 33 * i, 33333)
        shown = [f for f in frames if f is not None]
        if len(shown) >= n:
            return shown[-1]
        got = shown[-1] if shown else got
    return got


def test_a_native_run_shows_its_frames_from_its_screen(tmp_path, front_of):
    ws, buf, presents, frames = front_of(tmp_path, 6)
    ws.front_bind = None
    _, wasm = _frame(ws, "Dual W")
    _start(ws, buf, presents, frames)
    last = _shown(frames)
    assert last is not None, "the frame op showed nothing"
    # little-endian as the cart made it: the wire's own on a canonical
    # wire, swapped on the host's
    assert wasm in (last, _swapped(last))
    assert not any(buf), "a frame was written into the canvas"


def test_a_palette_frame_is_written_into_the_canvas(tmp_path, front_of):
    ws, buf, presents, frames = front_of(tmp_path, 8)
    ws.front_bind = None
    _, wasm = _frame(ws, "Dual W")
    _start(ws, buf, presents, frames)
    for i in range(1, 8):
        mp.front_frame(1000 + 33 * i, 33333)
    assert True in presents, "nothing was presented from the canvas"
    assert bytes(buf) == wasm


def _first_pixel(frames):
    """The first pixel of the last frame the front showed, as the cart wrote
    it (little-endian)."""
    last = [f for f in frames if f is not None][-1]
    return last[0] | last[1] << 8


def test_the_game_in_front_reads_a_pads_other_buttons(tmp_path, front_of, monkeypatch):
    """Retro's Game Boy Advance and PlayStation games are played with the
    shoulders, Select and Start. The front hands a native game the buttons
    moy_play_cart_mask gives a compiled run: x y l r select at SPEC.md 7.3's
    places, and start where the cart's "buttons" lists it, read from the
    input in use (on keys, Enter)."""
    from runtime.moy_input import InputTable
    import test_compiled_cart
    built = test_compiled_cart._built

    def listed(src, dst):
        out = built(src, dst)
        with open(os.path.join(out, "manifest.json")) as f:
            man = json.load(f)
        man["buttons"] = ["x", "y", "l", "r", "select", "start"]
        with open(os.path.join(out, "manifest.json"), "w") as f:
            json.dump(man, f)
        return out

    monkeypatch.setattr(test_compiled_cart, "_built", listed)
    ws, buf, presents, frames = front_of(tmp_path, 6)
    ws.input = InputTable()
    _start(ws, buf, presents, frames)
    _shown(frames, 2)
    inp = mp._BOUND[0]
    src = inp.source("kbd")
    now = [20000]

    def held(*names):
        for n in names:
            src.set_button(n, True)
        for _ in range(3):
            inp.begin_frame()
            now[0] += 33
            assert mp.front_frame(now[0], 33333) >= 0, "the front gave the frame back"
        for n in names:
            src.set_button(n, False)
        return _first_pixel(frames)

    assert held() == 0
    for i, name in enumerate(("x", "y", "l", "r", "select")):
        assert held(name) == 1 << i, name
    assert held("l", "r") == 1 << 2 | 1 << 3
    assert held("run") == 1 << 5, "on keys Enter is the game's Start"


def test_super_gives_the_frame_back_with_it_in_the_canvas(tmp_path, front_of):
    from runtime.moy_input import InputTable
    ws, buf, presents, frames = front_of(tmp_path, 6)
    ws.input = InputTable()
    _start(ws, buf, presents, frames)
    last = _shown(frames, 3)
    inp = mp._BOUND[0]
    src = inp.source("kbd")
    src.set_button("start", True)
    inp.begin_frame()
    assert mp.front_frame(7033, 33333) == -1, "the press gives the frame back"
    assert bytes(buf) in (last, _swapped(last)), "the canvas lacks the frame shown"
    assert not mp.front_live() and mp.info()[6] is False


def test_a_game_that_ends_in_front_is_not_taken_again(tmp_path, front_of):
    from runtime.moy_input import InputTable
    ws, buf, presents, frames = front_of(tmp_path, 6)
    ws.input = InputTable()
    _start(ws, buf, presents, frames)
    _shown(frames, 2)
    inp = mp._BOUND[0]
    src = inp.source("kbd")
    src.set_button("b", True)           # the fixture's quit()
    got = None
    for i in range(1, 40):
        inp.begin_frame()
        got = mp.front_frame(9000 + 33 * i, 33333)
        if got < 0:
            break
    assert got == -1, "the game's end did not give the frame back"
    assert not mp.front_live() and mp.info()[6] is False
    # the console's next frame reports the end from its own frame call: the
    # front takes the run no more, or nothing ever would
    assert ws.run.player.pace.take_front() is False
    assert mp.front(ws.run.player._run_handle) is False


def test_a_screen_the_game_asks_for_takes_the_frame_back(tmp_path, front_of):
    """`moybyte.lobby()` from a game in front (Retro's module, opened to host
    a match): the Multiplayer screen pauses the run, and the kernel, which
    no press told, kept the frame, so the screen drew nothing and its Start
    never went live. The pause asks for the frame, the front's next frame
    gives it back, and the resume takes the front again."""
    ws, buf, presents, frames = front_of(tmp_path, 6)
    _start(ws, buf, presents, frames)
    _shown(frames, 2)
    p = ws.run.player
    assert ws.play_sheet.open_lobby() is True
    assert p.pace.paused and mp.front_live()
    assert mp.front_frame(5000, 33333) == -1, "the front kept the frame"
    assert not mp.front_live() and mp.info()[6] is False
    ws.frame(1 / 30)
    assert p.front is False and ws.play_sheet.open
    n = len(frames)
    assert mp.front_frame(5066, 33333) == -1 and len(frames) == n
    ws.play_sheet.cancel()
    assert not p.pace.paused
    assert p.front is True and mp.front_live(), "the resume did not take the front again"
    assert mp.front_frame(5100, 33333) >= 0


@pytest.mark.parametrize("perms", [["files:roms"], ["full_access"], ["files:roms", "full_access"]])
def test_a_native_game_asking_full_access_or_a_folder_still_takes_the_front(tmp_path, front_of,
                                                                           perms):
    """`full_access`, which every native cart asks for (the SDK's template
    writes it), decides only whether the module loads, and a folder grant
    ("files:<folder>") is served by the game's process files in C
    (native/moy_store/moy_files.h, A FOLDER GRANT): the rule keeps a native
    game holding either VM-free (moy_play_rule.c's clause 3)."""
    import app_perms
    ws, buf, presents, frames = front_of(tmp_path, 6)
    mp_path = os.path.join(str(tmp_path / "carts"), "dual_n.moy", "manifest.json")
    with open(mp_path) as f:
        man = json.load(f)
    man["moybyte"]["permissions"] = perms
    with open(mp_path, "w") as f:
        json.dump(man, f)
    ws.carts.rescan()
    for p in perms:
        ws.consent.opt(app_perms.app_id(man), p, True)
    _start(ws, buf, presents, frames)
    assert _shown(frames) is not None, "the frame op showed nothing"


def test_a_notification_shows_over_a_native_game_the_kernel_drives(tmp_path, front_of):
    """`notifications` keeps no native game off the front, and what it posts
    is on the glass while it plays: the frame's tail takes the post
    (scheduler.woken), with no console frame, and the kernel's banner is up."""
    import app_perms
    from runtime.scheduler import SCHED
    from runtime.notifications import NOTES, _E
    ws, buf, presents, frames = front_of(tmp_path, 0)
    p = os.path.join(str(tmp_path / "carts"), "dual_n.moy", "manifest.json")
    with open(p) as f:
        man = json.load(f)
    man["extensions"].append("moybyte.app")     # its grant: the moybyte.* rows
    man["moybyte"]["permissions"] = ["notifications"]
    with open(p, "w") as f:
        json.dump(man, f)
    ws.carts.rescan()
    ws.consent.opt(app_perms.app_id(man), "notifications", True)
    try:
        _start(ws, buf, presents, frames)
        _shown(frames, 2)
        assert mp.front_live()
        plain = bytes(buf)
        pid = ws.run.player.lua.pid
        assert _E.notes_post(pid, "Badge", "Won it") > 0
        SCHED.woken()                       # the tail's, the VM up
        assert _E.notes_waiting() == 0
        assert NOTES.up() is not None and NOTES.up().summary == "Badge"
        assert mp.front_frame(3000, 33333) >= 0 and mp.front_live()
        assert bytes(buf) != plain, "no banner over the game"
    finally:
        NOTES.reset()
        ws.spine.exit()
