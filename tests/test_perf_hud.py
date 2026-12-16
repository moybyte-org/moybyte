"""Frame-time breakdown HUD (#43/#44 perf): a toggleable on-device overlay that
shows, in ms, the per-frame split of a running cart -- flush (panel DMA), draw
(everything else), total. Driven through the SAME shared console the device runs
(runtime.host_app + ConsoleDriver), so this asserts host==device behaviour.

Note: the host's _NullComp.flush is a near-zero no-op (no real panel), so flush-ms
reads ~0 here -- the real flush-vs-draw numbers come from the device. These tests
prove the plumbing: the fields populate, the HUD toggles via an FPS-readout tap
through the driver, drawing it doesn't crash, and it never forces an idle redraw.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

from runtime import host_app  # noqa: E402
from ws_helpers import settle_badges  # noqa: E402

DT = 1.0 / 30


def _running_cart(tmp_path):
    """Open a seeded GAME so a cart is running on the desktop (it animates every
    frame -- the perf HUD lives on this running-cart screen).

    Pick the game by TYPE, not by position: a game runs fullscreen while an app
    runs with the bar, and which cart sorts first is alphabetical."""
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ws.toggles.set_show_fps(True, persist=False)      # the chip the HUD hangs off
    drv = host_app.ConsoleDriver(ws)
    assert ws.launcher.items, "system carts should be seeded"
    ws.launcher.sel = next(i for i, it in enumerate(ws.launcher.items)
                           if it.get("path") and it.get("type") == "game")
    ws.open()
    assert ws.screen == "desktop"
    assert ws.run.player.update is not None or ws.run.player.draw is not None
    return ws, drv


def test_perf_hud_off_by_default(tmp_path):
    """The HUD is off by default so it never clutters normal play."""
    ws, _ = _running_cart(tmp_path)
    assert ws.perf_hud is False


def test_perf_fields_populate_after_frames_when_on(tmp_path):
    """With the HUD on, frame() must record the flush/draw split each frame."""
    ws, drv = _running_cart(tmp_path)
    ws.perf_hud = True
    for _ in range(10):
        drv.frame(DT)
    # draw-ms is the bulk of the frame on host (flush is the ~0 no-op _NullComp);
    # it must be populated (>= 0, and a real number) after running frames.
    assert isinstance(ws.draw_ms, float)
    assert ws.draw_ms >= 0.0
    assert isinstance(ws.flush_ms, float)
    assert ws.flush_ms >= 0.0


def test_drawing_the_hud_does_not_crash(tmp_path):
    """Toggling the HUD on and rendering many running-cart frames must not raise --
    a crash here would hang the device silently."""
    ws, drv = _running_cart(tmp_path)
    ws.perf_hud = True
    for _ in range(30):
        drv.frame(DT)   # _draw_fps + _draw_perf_hud run each frame; must be clean
    assert ws.screen == "desktop"


def test_fps_tap_toggles_the_hud_through_the_driver(tmp_path):
    """Tapping the FPS readout (bottom-right corner) toggles the perf HUD -- the
    keyboard-free, kid-can't-trip-it-by-accident affordance. Driven through the
    ConsoleDriver (mouse == device touch), so it exercises the real pointer path."""
    ws, drv = _running_cart(tmp_path)
    for _ in range(3):
        drv.frame(DT)               # settle
    assert ws.perf_hud is False
    rx, ry, rw, rh = ws.perf_ui._fps_tap_rect()
    tx, ty = rx + rw // 2, ry + rh // 2
    drv.click(tx, ty)
    drv.frame(DT)
    assert ws.perf_hud is True, "tapping the FPS readout should turn the HUD on"
    drv.click(tx, ty)
    drv.frame(DT)
    assert ws.perf_hud is False, "tapping it again should turn the HUD off"


def test_a_tap_away_from_the_corner_does_not_toggle_the_hud(tmp_path):
    """A tap anywhere but the bottom-right corner is the cart's, never an
    FPS tap -- the tap target is that corner only."""
    ws, drv = _running_cart(tmp_path)
    for _ in range(3):
        drv.frame(DT)
    drv.click(10, 10)
    drv.frame(DT)
    assert ws.perf_hud is False


def test_the_chip_is_one_native_draw_over_arrays_made_once(tmp_path, monkeypatch):
    """GAPS 54: the chip and its card are one native draw over arrays made
    once; with no compiled cart's frame under it nothing is patched (#249:
    each call into moy_ui is dear on a game frame)."""
    from runtime.system import perf_hud
    ws, drv = _running_cart(tmp_path)
    ws.perf_hud = True
    hud = ws.perf_ui
    args, box = hud._args, hud._box
    calls = []
    real_chip = hud._chip
    hud._chip = lambda *a: (calls.append(args[perf_hud._DRAW]), real_chip(*a))
    patched = []
    real = ws.patch_cart_frame
    ws.patch_cart_frame = lambda *r: (patched.append(r), real(*r))
    for _ in range(3):
        drv.frame(DT)
    assert ws.run.cart_frame is None
    assert hud._args is args and hud._box is box
    assert len(calls) == 3 and set(calls) == {1} and not patched


def test_over_a_cart_frame_the_chip_patches_its_rect_first(tmp_path):
    """Over a compiled cart's frame the chip's rect is measured and patched
    before it paints, so the flush takes that rect from the canvas."""
    ws, drv = _running_cart(tmp_path)
    ws.perf_hud = True
    drv.frame(DT)
    hud = ws.perf_ui
    took = []

    class _Frame:
        def patch(self, x, y, w, h):
            took.append((x, y, w, h))
            return True

    ws.run.cart_frame = _Frame()
    try:
        hud.draw()
    finally:
        ws.run.cart_frame = None
    assert took == [tuple(hud._box)]
    cv = ws.run.canvas
    x, y, w, h = took[0]
    assert x + w <= cv.w and y + h <= cv.h and w > 0 and h > 0


def test_hud_does_not_force_an_idle_redraw(tmp_path):
    """Respect redraw-on-change (#44): the HUD lives on the running-cart desktop,
    which already animates every frame, so it must not add any extra redraws. With a
    cart running, every frame draws (60 of 60) whether the HUD is on or off."""
    ws, drv = _running_cart(tmp_path)
    settle_badges(ws)
    ws.toast_until = 0
    ws.perf_hud = True
    for _ in range(3):
        drv.frame(DT)
    settle_badges(ws)
    ws.toast_until = 0
    drv.frame(DT)
    base = ws.frame_state.frames_drawn
    for _ in range(60):
        drv.frame(DT)
    drawn = ws.frame_state.frames_drawn - base
    assert drawn == 60, "running-cart HUD frame drew %d of 60 (should be 60)" % drawn


# the numbers a chip shows in turn: as many digits and fewer and more, one
# held, and more of a width than the chip keeps bands for, then back
_NUMBERS = (0, 7, 59, 60, 60, 118, 9, 41, 42, 43, 44, 45, 46, 47, 48, 41, 60)
_LOOKS = (("moy", "light"), ("moy", "dark"), ("contrast", "light"), ("contrast", "dark"),
          ("blocks", None))


def test_the_kept_chip_paints_the_whole_chips_pixels(tmp_path):
    """#250: the chip painted from what it kept (`ui_draw.fps_chip`) is
    pixel for pixel the chip painted whole (`ui_draw.perf`), over any game
    under it -- its antialiased rim reads what lies there -- in every look
    (one kept buffer across the looks), as the number moves and while it
    stays, clipped or not; and it never paints the canvas whole: one fill,
    no text."""
    import random
    from array import array
    from runtime import ui_draw
    from runtime.system import perf_hud
    ws, drv = _running_cart(tmp_path)
    cv = ws.run.canvas
    rng = random.Random(250)
    buf = cv._buf
    rows = range(cv.h - 30, cv.h)
    x0, n = (cv.w - 90) * 2, 90 * 2

    def scatter():
        for y in rows:
            o = y * cv.w * 2 + x0
            buf[o:o + n] = rng.randbytes(n)

    def region():
        return b"".join(bytes(buf[y * cv.w * 2 + x0:y * cv.w * 2 + x0 + n]) for y in rows)

    def put(px):
        for i, y in enumerate(rows):
            o = y * cv.w * 2 + x0
            buf[o:o + n] = px[i * n:(i + 1) * n]

    checked = 0
    a = array("h", [0] * 16)
    box = array("i", [0] * 4)
    chip = ui_draw.fps_chip(a, perf_hud._WORDS, box, bytearray(ui_draw.PERF_KEPT))
    for theme, variant in _LOOKS:
        ws.look.set_theme(theme, persist=False, variant=variant)
        th = ws.theme_colors
        a[perf_hud._RIGHT], a[perf_hud._BOTTOM] = cv.w - 4, cv.h - 4
        a[perf_hud._FS], a[perf_hud._DRAW] = 1, 1
        for fps in _NUMBERS:
            a[perf_hud._FPS] = fps
            for clip in (None, (cv.w - 30, cv.h - 14, 30, 14)):
                if clip is not None:
                    cv.clip(*clip)
                scatter()
                under = region()
                ui_draw.perf(cv, th, a, perf_hud._WORDS, box)
                whole, wbox = region(), tuple(box)
                put(under)
                cv.gate_counts_reset()
                chip(cv, th)
                fills, texts = cv.gate_counts()[:2]
                cv.clip()
                assert region() == whole, (theme, variant, fps, clip)
                assert tuple(box) == wbox
                assert (fills, texts) == (1, 0), (theme, variant, fps)
                checked += 1
    assert checked == len(_LOOKS) * len(_NUMBERS) * 2


# The chip and its card as moy_ui_perf paints them over a seeded game, a hash
# of the canvas a look: the pixels the chip had before it was kept (#250).
_PAINTED = {
    ("moy", "light", 59, 0): "4efb72941046c62f",
    ("moy", "light", 118, 1): "c0fbec1c40f9aec0",
    ("moy", "dark", 59, 0): "47faaf7e609298b2",
    ("moy", "dark", 118, 1): "54d35cc9af1ffd44",
    ("contrast", "light", 59, 0): "23da3f0164a670d9",
    ("contrast", "light", 118, 1): "b2954cb4d2d48933",
    ("contrast", "dark", 59, 0): "3d556d07f04d09bd",
    ("contrast", "dark", 118, 1): "2f03507c2fc5d762",
    ("blocks", None, 59, 0): "628caed01f9ff999",
    ("blocks", None, 118, 1): "442471e217ffff46",
}


def test_the_chip_and_its_card_keep_their_pixels(tmp_path):
    """The chip and its card paint the pixels they painted before the chip
    was kept, over a seeded game in every look."""
    import hashlib
    import random
    from array import array
    from runtime import ui_draw
    from runtime.system import perf_hud
    ws, drv = _running_cart(tmp_path)
    cv = ws.run.canvas
    got = {}
    for (theme, variant, fps, detail) in _PAINTED:
        ws.look.set_theme(theme, persist=False, variant=variant)
        buf = cv._buf
        buf[:] = random.Random("%s%s%d%d" % (theme, variant, fps, detail)).randbytes(len(buf))
        a = array("h", [0] * 16)
        a[perf_hud._RIGHT], a[perf_hud._BOTTOM] = cv.w - 4, cv.h - 4
        a[perf_hud._FPS], a[perf_hud._FRAME], a[perf_hud._DETAIL] = fps, 170, detail
        a[perf_hud._FS], a[perf_hud._DRAW] = 1, 1
        a[perf_hud._PARTS:perf_hud._PARTS + 4] = array("h", [90, 40, 30, 10])
        ui_draw.perf(cv, ws.theme_colors, a, perf_hud._WORDS, array("i", [0] * 4))
        got[(theme, variant, fps, detail)] = hashlib.sha1(bytes(buf)).hexdigest()[:16]
    assert got == _PAINTED


_MP_PERF = r'''import sys
sys.path.insert(0, @RUNTIME@)
sys.path.insert(0, @DEVICE@)
from array import array
import moy_ui
import device_canvas as dc
import ui_draw


class Comp:
    def __init__(self, w, h):
        self._w, self._h = w, h
        self._buf = bytearray(w * h * 2)

    def size(self):
        return (self._w, self._h)

    def framebuffer(self):
        return self._buf

    def gfx(self):
        import moy_gfx
        return moy_gfx


cv = dc.SystemCanvas(Comp(320, 240), font_scale=1)
a = array("h", [316, 236, 55, 196, 0, 1, 0, 1] + [0] * 8)
words = "Frame\0Draw\0Flush\0Logic\0Idle\0fps\0ms"
kept, pf = bytearray(ui_draw.PERF_KEPT), array("i", [0] * 11)


def run(name, *tail):
    out = array("i", [0] * 4)
    try:
        moy_ui.perf(cv, None, a, words, out, *tail)
    except Exception as e:
        print(name, type(e).__name__)
        return
    print(name, "drew", out[2] > 0 and out[3] > 0)


run("whole")
run("kept", kept, pf)
run("kept_no_pf", kept)
run("short_kept", bytearray(64), pf)
run("short_pf", kept, array("i", [0] * 4))
'''


def test_the_boards_perf_reads_only_the_arguments_it_was_given(tmp_path):
    """The board's `moy_ui.perf` takes five arguments (the chip painted
    whole) or seven (painted from `kept`, its frame words in `pf`). Six is
    refused before any read of a seventh: an image whose perf read `pf`
    past a six-argument call loaded through a null object and took the
    Guition S3 down with LoadProhibited at address 0 (mp_get_buffer under
    ui_perf). A `kept` or `pf` too short for what the chip writes is
    refused too."""
    import subprocess
    import sys
    sys.path.insert(0, str(ROOT / "tests"))
    from unix_mp import require_unix_mp, runtime_tree
    exe = require_unix_mp("moy_ui", "moy_gfx", "moy_glass",
                          why="Only the board's binding reads its arguments by count.")
    script = tmp_path / "perf.py"
    script.write_text(_MP_PERF.replace("@RUNTIME@", repr(runtime_tree()))
                      .replace("@DEVICE@", repr(str(ROOT / "device"))))
    out = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:] or out.stdout[-2000:]
    assert out.stdout.split("\n")[:5] == [
        "whole drew True", "kept drew True", "kept_no_pf ValueError",
        "short_kept ValueError", "short_pf ValueError"]
