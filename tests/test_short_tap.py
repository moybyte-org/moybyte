"""A tap shorter than a tick (moy-spec SPEC.md 7.3) arrives with its place.

A paced game takes no tick on some of the console's frames. A finger that
pressed and lifted on such frames is read by the next tick: tapped, not held,
where the finger last was, once; a button let go before the game's first
frame is read by its first tick. Each check runs the cart in the console's
frame, and a Lua one in the kernel's too (`moy_play_front`).
"""

import ctypes
import json

import pytest

from runtime import host_app
from ws_helpers import build_ws, make_drv, no_unlock_banner, open_cart, quiesce

mp = pytest.importorskip("runtime.moy_play")

W, H = 320, 240
TAP = (123, 77)

# Each tick that read a tap leaves a lit pixel where it was, and one on the
# last row: at x = 10 * how many, + 1 where the finger was still down.
PY = '''
taps = []

def _update(dt):
    t = touch()
    if t and t[2]:
        taps.append((t[0], t[1], t[3]))
    if btnp("a"):
        taps.append((200, 100, False))

def _draw():
    cls(0)
    for i, (x, y, held) in enumerate(taps):
        rect(x, y, 1, 1, 7)
        rect(10 * (i + 1) + (1 if held else 0), 239, 1, 1, 7)
'''

LUA = '''
taps = {}
function _update(dt)
  local x, y, tapped, held = touch()
  if x and tapped then taps[#taps + 1] = { x, y, held } end
  if btnp("a") then taps[#taps + 1] = { 200, 100, false } end
end
function _draw()
  cls(0)
  for i, t in ipairs(taps) do
    rect(t[1], t[2], 1, 1, 7)
    rect(10 * i + (t[3] and 1 or 0), 239, 1, 1, 7)
  end
end
'''


def _cart(root, runtime):
    main = "main.py" if runtime == "python" else "main.lua"
    d = root / "short_tap.moy"
    d.mkdir(parents=True)
    (d / main).write_text(PY if runtime == "python" else LUA)
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "version": 1, "title": "Short Tap", "id": "moybyte.short_tap_test",
        "fps": 30, "runtime": runtime, "main": main, "canvas": "320x240",
        "moybyte": {"type": "game", "permissions": ["graphics", "input"]}}))


def _lit(buf):
    return {(i % W, i // W) for i in range(W * H) if buf[i]}


def _one_tap(lit):
    assert lit == {TAP, (10, 239)}, sorted(lit)


@pytest.mark.parametrize("runtime", ("python", "lua"))
def test_a_tap_between_two_ticks_keeps_its_place(tmp_path, runtime):
    _cart(tmp_path / "carts", runtime)
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    no_unlock_banner(ws)
    open_cart(ws, "Short Tap")
    drv = make_drv(ws)
    quiesce(ws)
    p = ws.run.player
    for _ in range(8):
        drv.frame(1 / 120)
    while p.n_ticks == 0:               # to just after a tick
        drv.frame(1 / 120)
    drv.touch(*TAP)
    drv.frame(1 / 120)
    assert p.n_ticks == 0, "the press's frame takes no tick"
    drv.touch_up()
    for _ in range(12):
        drv.frame(1 / 120)
    assert ws.cart_error is None, ws.cart_error
    cv = ws.run.canvas
    assert (cv.w, cv.h) == (W, H)
    _one_tap(_lit(memoryview(bytes(cv._buf)).cast("H")))


@pytest.mark.parametrize("runtime", ("python", "lua"))
def test_a_press_as_the_game_starts_reaches_its_first_tick(tmp_path, runtime):
    """A game's start is one long frame: a button pressed and let go inside
    it, before the first frame reads the input, is read by the first tick."""
    _cart(tmp_path / "carts", runtime)
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    no_unlock_banner(ws)
    open_cart(ws, "Short Tap")
    drv = make_drv(ws)
    quiesce(ws)
    src = ws.input.source("local")
    src.set_button("a", True)
    src.set_button("a", False)
    for _ in range(12):
        drv.frame(1 / 120)
    assert ws.cart_error is None, ws.cart_error
    cv = ws.run.canvas
    assert _lit(memoryview(bytes(cv._buf)).cast("H")) == {(200, 100), (10, 239)}


def test_a_tap_between_two_ticks_keeps_its_place_in_front(tmp_path):
    try:
        mp._play()
    except RuntimeError as exc:
        pytest.skip(str(exc))
    from runtime.moy_input import InputTable
    _cart(tmp_path / "carts", "lua")
    ws = build_ws(tmp_path)
    ws.input = InputTable()
    # an overlay an earlier test armed on the real clock is not the game's
    mp.chrome_notice("", "", "check", 0)
    mp.chrome_toast_arm("", "", "", False, 0)
    mp.chrome_note("", "", "", 0)
    buf = (ctypes.c_uint16 * (W * H))()
    ws.front_bind = lambda: mp.front_ops(buf, W, H, [])
    try:
        open_cart(ws, "Short Tap")
        assert ws.run.player.cart_error is None and ws.run.player.front is True
        inp = mp._BOUND[0]
        src = inp.source("touch")
        now = [1000]

        def frame():
            t0 = json.loads(mp.state_json())["play"]["ticks"]
            inp.begin_frame()
            now[0] += 8
            assert mp.front_frame(now[0], 8333) >= 0
            return json.loads(mp.state_json())["play"]["ticks"] - t0

        for _ in range(8):
            frame()
        while not frame():
            pass
        src.point(*TAP, True, edge=True)
        assert frame() == 0, "the press's frame takes no tick"
        src.point(0, 0, False)          # a lifted finger's sample has no place
        for _ in range(12):
            frame()
        _one_tap(_lit(buf))
    finally:
        if mp.front_live():
            mp.front_end(mp.END_MENU)
        mp.front_ops(None, 0, 0)


@pytest.mark.parametrize("runtime", ("python", "lua"))
def test_a_frame_of_two_ticks_reads_a_press_once(tmp_path, runtime):
    _cart(tmp_path / "carts", runtime)
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    no_unlock_banner(ws)
    open_cart(ws, "Short Tap")
    drv = make_drv(ws)
    quiesce(ws)
    p = ws.run.player
    for _ in range(4):
        drv.frame(1 / 15)
    drv.touch(*TAP)
    drv.frame(1 / 15)
    assert p.n_ticks == 2
    for _ in range(3):
        drv.frame(1 / 15)
    assert ws.cart_error is None, ws.cart_error
    cv = ws.run.canvas
    assert _lit(memoryview(bytes(cv._buf)).cast("H")) == {TAP, (11, 239)}


def test_a_native_games_unread_message_keeps_the_tap(tmp_path):
    """A native game slower than the console's frames has its last message
    unread at some of them: the words it will read keep the tap until one is
    sent (elf_run.fill_words, elf_run.sent)."""
    from array import array
    from runtime import elf_run as er
    from runtime.moy_input import P_CLICK, P_HELD, P_LIVE

    ws = build_ws(tmp_path)
    ws.frame(1 / 60)
    inp = ws.input
    inp.pointer.place(5, 5)             # a pointer in use
    words = array("i", bytes(4 * er.WORDS))
    ring = er.key_ring()
    got = []
    for at in ((*TAP, True, True), (0, 0, False, False), (9, 9, False, False)):
        inp.game_pointer = at
        er.fill_words(ws, words, [0, 0, 0, 0], ring)
        got.append(tuple(words[er.IN_X:er.IN_PTR + 1]))
        if len(got) == 2:
            er.sent(words)
    assert got == [(*TAP, P_LIVE | P_HELD | P_CLICK), (*TAP, P_LIVE | P_CLICK), (9, 9, P_LIVE)]
