"""A native module's frame of another size than its screen (the OS row
moy_present_size, native/moy_kernel/moy_screen_slot.h's A SIZED FRAME), end
to end on the host: tests/fixtures/wasm/scribble.moy's native module presents
240x160 frames of one colour into the rows 13 to 226 of its 320x240 screen.
What each check watches for:

  * the Player, with no front, reads the frame scaled into those rows of the
    canvas and the rest of the screen black;
  * the kernel's front on a board with no sized frame op (the stand-in, as an
    S3's fold or the rotated panel) shows the slot's scaled copy through the
    `frame` op, the same picture, and writes none of it into the canvas;
  * Super hands the frame back with that picture in the canvas.
"""

import ctypes
import json
import os

import pytest

from test_compiled_cart import ROOT, _built, _frame, _opt
from ws_helpers import no_unlock_banner

from runtime import host_app

mp = pytest.importorskip("runtime.moy_play")

W, H, TOP, ROWS = 320, 240, 13, 213
SCRIBBLE = os.path.join(ROOT, "tests", "fixtures", "wasm", "scribble.moy")


def _ws(tmp_path, sized=1):
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    built = _built(SCRIBBLE, os.path.join(root, "scribble.moy"))
    path = os.path.join(built, "manifest.json")
    with open(path) as f:
        man = json.load(f)
    man["moybyte"]["config"]["sized"] = sized
    with open(path, "w") as f:
        json.dump(man, f)
    ws = no_unlock_banner(host_app.build_workstation(root))
    _opt(ws, "local.scribble", "Scribble")
    return ws


def _picture(px):
    """The one colour of a screen's bytes that hold a sized frame's picture
    in its rows and black around it."""
    px = bytes(px)
    assert len(px) == 2 * W * H
    a, b = 2 * W * TOP, 2 * W * (TOP + ROWS)
    assert not any(px[:a]) and not any(px[b:]), "the screen around the frame is not black"
    word = px[a:a + 2]
    assert px[a:b] == word * (W * ROWS), "the picture is not one frame's"
    v = word[0] | word[1] << 8
    greens = {k << 5 for k in range(1, 63)}
    assert v in greens or (v >> 8 | (v & 0xFF) << 8) in greens, hex(v)
    return v


@pytest.mark.parametrize("sized", (1, 3))
def test_the_player_reads_a_sized_frame_scaled_into_its_rows(tmp_path, sized):
    """3: 512x240, more pixels than the screen has."""
    ws = _ws(tmp_path, sized)
    try:
        kind, px = _frame(ws, "Scribble")
        assert kind == "ElfGame"
        _picture(px)
    finally:
        ws.spine.exit()


def test_a_drawn_frame_shows_after_a_sized_one(tmp_path):
    """The SDK tells the console that the frame is the screen's size again: a
    module whose game ended says why over its last picture."""
    ws = _ws(tmp_path, 2)
    try:
        kind, px = _frame(ws, "Scribble", 8)
        assert kind == "ElfGame"
        px = bytes(px)
        assert px[:2] != b"\0\0" and px == px[:2] * (W * H)
    finally:
        ws.spine.exit()


@pytest.fixture
def front(tmp_path):
    try:
        mp._play()
    except RuntimeError as exc:
        pytest.skip(str(exc))
    ws = _ws(tmp_path)
    mp.chrome_notice("", "", "check", 0)
    mp.chrome_toast_arm("", "", "", False, 0)
    mp.chrome_note("", "", "", 0)
    buf = (ctypes.c_uint16 * (W * H))()
    presents, frames = [], []
    from ws_helpers import open_cart, quiesce
    ws.front_bind = lambda: mp.front_ops(buf, W, H, presents, frames)
    quiesce(ws)
    open_cart(ws, "Scribble")
    p = ws.run.player
    assert p.cart_error is None, p.cart_error
    assert type(p.lua).__name__ == "ElfGame" and p.front is True
    yield ws, buf, frames
    if mp.front_live():
        mp.front_end(mp.END_MENU)
    mp.front_ops(None, 0, 0)
    ws.spine.exit()


def _front_frames(frames, n=6):
    for i in range(1, 60):
        mp.front_frame(1000 + 33 * i, 33333)
        shown = [f for f in frames if f is not None]
        if len(shown) >= n:
            return shown
    return [f for f in frames if f is not None]


def test_a_front_with_no_sized_op_shows_the_slots_scaled_copy(front):
    ws, buf, frames = front
    shown = _front_frames(frames)
    assert len(shown) >= 6, "the frame op showed nothing"
    seen = {_picture(f) for f in shown}
    assert len(seen) > 1, "the frames did not change"
    assert not any(buf), "a frame was written into the canvas"


def test_super_gives_a_sized_frame_back_scaled_in_the_canvas(front):
    ws, buf, frames = front
    assert _front_frames(frames)
    assert mp.front_end(mp.END_MENU)
    _picture(bytes(buf))
