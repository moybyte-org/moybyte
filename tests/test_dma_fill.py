"""The P4 canvas's DMA lanes: a big rect or the middle of a big rrect goes to
the backend's fill (`moy_ppa.fill`), and a full-screen window's stamp to its
row copy (`moy_ppa.copy`), with the pixels and counts the CPU path gives.

The host has no PPA, so a fake one stands in: its fill writes the colour word
and its copy moves the bytes, which is what the engine does (the real one was
held to the CPU path on P4 glass, 2026-10-27: 2304 rrect shapes over clips and
cameras, 0 differing pixels, equal counts). What these pin is the routing --
which ops go to the engine, where the kernel draws round them -- and that the
lane is absent wherever the backend has no fill. The rect gate's decline
(`ST_DMA_MIN`) runs on the desktop MicroPython's real gates
(tests/unix_mp.py)."""

import importlib.util as ilu
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from unix_mp import require_unix_mp, runtime_tree
from tools.board_config import runtime_file

ROOT = Path(__file__).resolve().parent.parent
DEVICE = ROOT / "device"


class FakePpa:
    def __init__(self, fill=True, copy=True):
        self.takes_fill = fill
        self.takes_copy = copy
        self.fills = []
        self.copies = []

    def fill(self, dst, dw, dh, x, y, w, h, col):
        self.fills.append((x, y, w, h))
        if not self.takes_fill:
            return False
        word = struct.pack("<H", col & 0xFFFF)
        mv = memoryview(dst)
        for row in range(y, y + h):
            o = 2 * (row * dw + x)
            mv[o:o + 2 * w] = word * w
        return True

    def copy(self, dst, src, off, n, src_off=None):
        src_off = off if src_off is None else src_off
        self.copies.append((off, n, src_off))
        if not self.takes_copy:
            return False
        memoryview(dst)[off:off + n] = memoryview(src)[src_off:src_off + n]
        return True


@pytest.fixture
def p4():
    from runtime import host_canvas
    host_canvas.install()
    spec = ilu.spec_from_file_location("p4_canvas_dma", DEVICE / "p4_canvas.py")
    mod = ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    comp = host_canvas.HostCompositor(320, 200)
    comp.rotated = True
    yield mod, comp
    mod.P4SystemCanvas._ppa = None


def _canvas(mod, comp, ppa):
    mod.P4SystemCanvas._ppa = ppa
    cv = mod.P4SystemCanvas(comp, font_scale=1)
    lay = cv.new_layer(320, 200)
    pat = bytes((i * 7 + (i >> 9)) & 255 for i in range(2 * 320 * 200))
    lay._buf[:] = pat
    return lay


def _shapes():
    for w, h in ((300, 180), (129, 129), (60, 40)):
        for r in (0, 3, 9):
            for ring, line, lo in ((None, 1, None), (6, 1, None), (6, 3, 9)):
                for corners, stepped, mask in ((15, False, 0), (5, True, 1), (15, False, 2)):
                    yield (w, h, r, ring, line, lo, corners, stepped, mask)


def test_a_big_solid_rrect_fills_its_middle_on_the_engine_and_draws_the_same(p4):
    mod, comp = p4
    clips = (None, (40, 30, 200, 120), (0, 0, 320, 25))
    took = 0
    for shape in _shapes():
        w, h, r, ring, line, lo, corners, stepped, mask = shape
        for clip in clips:
            for cam in ((0, 0), (5, -7)):
                out = []
                for ppa in (None, FakePpa()):
                    lay = _canvas(mod, comp, ppa)
                    lay.camera(*cam)
                    if clip:
                        lay.clip(*clip)
                    n = lay.rrect(11, 13, w, h, r, 12, ring, line, lo, corners, stepped, mask)
                    out.append((n, bytes(lay._buf)))
                    if ppa is not None:
                        took += len(ppa.fills)
                        if mask == 2 or w * h < 16384:
                            assert ppa.fills == [], shape
                    lay.release()
                assert out[0] == out[1], (shape, clip, cam)
    assert took, "no shape reached the engine: the lane is untested"


def test_a_big_rect_goes_to_the_engine_a_small_one_and_a_refusal_to_the_cpu(p4):
    mod, comp = p4
    for takes in (True, False):
        out = []
        for ppa in (None, FakePpa(fill=takes)):
            lay = _canvas(mod, comp, ppa)
            lay.camera(-3, 4)
            lay.clip(10, 5, 300, 180)
            lay.rect(0, 0, 250, 150, 9)          # big: the engine, clipped
            lay.rect(20, 20, 30, 30, 14)         # small: the CPU
            out.append(bytes(lay._buf))
            if ppa is not None:
                assert len(ppa.fills) == 1 and ppa.fills[0][2] * ppa.fills[0][3] >= 16384
            lay.release()
        assert out[0] == out[1]


def test_a_full_width_stamp_or_band_is_one_engine_copy(p4):
    mod, comp = p4
    for takes in (True, False):
        out = []
        for ppa in (None, FakePpa(copy=takes)):
            mod.P4SystemCanvas._ppa = ppa
            cv = mod.P4SystemCanvas(comp, font_scale=1)
            cv.cls(0)
            win = cv.new_layer(320, 150)
            win._buf[:] = bytes((i * 13) & 255 for i in range(len(win._buf)))
            cv.blit_strip(win, 0, 0)
            cv.blit_strip(win, 0, 70)            # lower: its rows on the glass
            cv.blit_strip(win, 2, 0)             # not at the left edge: the CPU
            narrow = cv.new_layer(300, 150)
            narrow._buf[:] = win._buf[:len(narrow._buf)]
            cv.blit_strip(narrow, 0, 0)          # not full width: the CPU
            band = cv.new_layer(320, 120)
            band.blit_strip(cv, 0, -50)          # a band of the glass taken
            out.append(bytes(cv._buf) + bytes(band._buf))
            if ppa is not None:
                row = 2 * 320
                assert ppa.copies == [(0, row * 150, 0), (row * 70, row * 130, 0),
                                      (0, row * 120, row * 50)]
            win.release()
            narrow.release()
            band.release()
        assert out[0] == out[1]


def test_a_games_own_canvas_clears_on_the_glass_s_engine(p4):
    """The game's canvas is lent the P4 canvas's fill (`lend_fill`): its clear
    and its big rects go there, a small one and what the engine refuses are the
    CPU's, with the same pixels."""
    from runtime import host_canvas
    mod, comp = p4
    out = []
    for ppa in (None, FakePpa(), FakePpa(fill=False)):
        mod.P4SystemCanvas._ppa = ppa
        root = mod.P4SystemCanvas(comp, font_scale=1)
        game = host_canvas.make_canvas(320, 240)
        root.lend_fill(game)
        game.cls(3)
        game.rect(8, 16, 200, 100, 9)
        game.rect(20, 20, 40, 40, 5)
        out.append(bytes(game._buf))
        if ppa is not None:
            assert ppa.fills == [(0, 0, 320, 240), (8, 16, 200, 100)]
    assert out[0] == out[1] == out[2]


def test_no_fill_hook_no_lane():
    """A canvas whose backend has no DMA fill (every tier but the P4s) draws
    exactly as before and never asks the gate to decline."""
    from runtime import host_canvas
    from device.device_canvas import _ST_DMA_MIN
    host_canvas.install()
    cv = host_canvas.make_canvas(64, 32)
    assert cv._ppa_fill is None and cv._gate_state[_ST_DMA_MIN] == 0


DRIVER = r'''
import sys
sys.path.insert(0, @RUNTIME@)
sys.path.insert(0, @MODULES@)
sys.path.insert(0, @STAGE@)

import moy_gfx
import device_canvas


class FakeComp:
    def __init__(self, w, h):
        self._w = w
        self._h = h
        self._buf = bytearray(w * h * 2)

    def size(self):
        return (self._w, self._h)

    def framebuffer(self):
        return self._buf

    def gfx(self):
        return moy_gfx


class Dma(device_canvas.DeviceCanvas):
    asked = []

    def ppa_fill(self, x, y, w, h, col):
        Dma.asked.append((x, y, w, h))
        return False


plain = device_canvas.DeviceCanvas(FakeComp(320, 240))
dma = Dma(FakeComp(320, 240))
assert plain._gate_pal is not None and dma._gate_pal is not None
for cv in (plain, dma):
    cv.rect(0, 0, 200, 100, 9)
    cv.rect(10, 10, 20, 20, 3)
    cv.rect(0, 120, 300, 100, 5)
assert Dma.asked == [(0, 0, 200, 100), (0, 120, 300, 100)], Dma.asked
assert bytes(plain._buf) == bytes(dma._buf)
print("OK dma gate")

# A clear begun `ahead` is waited for by every verb that draws or reads. This
# build's stand-in engine (moy_gfx_dma.c) writes it only when it is landed, so
# a verb that goes past the door is drawn over or reads what was there before.
import moy_image
from array import array


class Sheet:
    def __init__(self, n):
        self.w = self.h = n
        self.pix = bytearray((x ^ y) % 16 for y in range(n) for x in range(n))
        self.gen = 0

    def tile_image(self, n, colorkey=-1):
        return img

class Map:
    w = h = 8
    cells = bytearray(i % 9 for i in range(64))
    gen = 0

img = moy_image.Image(8, 8, bytearray(i % 16 for i in range(64)), 0)
sheet, tiles = Sheet(128), Map()
pix = bytes(range(256)) * 2
quads = array("h", [4, 4, 30, 9, 3, 60, 20, 9, 40, 12])


def layer(cv):
    lay = cv.new_layer(320, 240)
    lay.cls(4)
    lay.rect(5, 5, 60, 40, 9)
    return lay


OPS = {
    "rect": lambda cv: cv.rect(10, 10, 50, 40, 3),
    "rect at the gate": lambda cv: cv.rect(-4, -4, 9, 9, 3),
    "rectb": lambda cv: cv.rectb(10, 10, 50, 40, 3),
    "line": lambda cv: cv.line(0, 0, 200, 150, 3),
    "circ": lambda cv: cv.circ(50, 50, 20, 3),
    "circb": lambda cv: cv.circb(50, 50, 20, 3),
    "tri": lambda cv: cv.tri(5, 5, 90, 30, 40, 80, 3),
    "trib": lambda cv: cv.trib(5, 5, 90, 30, 40, 80, 3),
    "oval": lambda cv: cv.oval(5, 5, 90, 30, 3),
    "ovalb": lambda cv: cv.ovalb(5, 5, 90, 30, 3),
    "pix": lambda cv: cv.pix(3, 3, 5),
    "pix read": lambda cv: cv.pix(9, 9, 5 if cv.pix(3, 3) == 1 else 9),
    "spr": lambda cv: cv.spr(img, 20, 20, 3),
    "sspr": lambda cv: cv.sspr(sheet, 0, 0, 16, 16, 30, 30, 40, 40),
    "map": lambda cv: cv.map(tiles, sheet, 0, 0, 8, 8, 10, 10),
    "tline": lambda cv: cv.tline(tiles, sheet, 0, 9, 90, 40, 0, 0, 1000, 700),
    "batch": lambda cv: (cv.spr_tile(sheet, 3, 40, 40), cv.flush_batch()),
    "print": lambda cv: cv.print("door", 10, 10, 7),
    "blit565": lambda cv: cv.blit565(pix, 16, 16, 9, 9, 2),
    "fill_rects": lambda cv: cv.fill_rects(quads, 2),
    "patterned": lambda cv: (cv.fillp(0x5A5A, 2), cv.rect(9, 9, 60, 60, 3), cv.fillp()),
    "fill565": lambda cv: cv.fill565(4, 4, 50, 50, 0x1234),
    "layer": lambda cv: cv.blit_window_from(cv._lay, 0, 0),
    "strip": lambda cv: cv.blit_strip(cv._lay, 0, 100),
    "scroll": lambda cv: cv.scroll_rect(20, 20, 100, 90, 3, -4),
    "copy": lambda cv: moy_gfx.copy(cv._buf, 64, bytes(range(64)), 0, 64),
    "clear": lambda cv: cv.cls(6),
    "clear ahead": lambda cv: cv.cls(6, True),
}
late, now = device_canvas.DeviceCanvas(FakeComp(320, 240)), device_canvas.DeviceCanvas(FakeComp(320, 240))
for name in sorted(OPS):
    moy_gfx.fill_defer(False)
    for cv in (late, now):
        cv.reset_state()
        cv.cls(8)
        cv._lay = layer(cv)
    moy_gfx.fill_defer(True)
    before = bytes(late._buf[:4])
    assert late.cls(1, True) and bytes(late._buf[:4]) == before, "the stand-in wrote at once"
    OPS[name](late)
    late.cls_land()
    moy_gfx.fill_defer(False)
    assert not now.cls(1, True)
    OPS[name](now)
    assert bytes(late._buf) == bytes(now._buf), name
print("OK door")
'''


def test_the_native_rect_gate_hands_a_big_block_to_the_canvas(tmp_path):
    exe = require_unix_mp(
        "moy_gfx",
        why="Without it nothing checks that the native rect gate declines a "
            "block of ST_DMA_MIN pixels or more to the canvas's DMA fill.")
    stage = tmp_path / "stage"
    stage.mkdir()
    shutil.copy(runtime_file("font.py"), stage / "moy_font.py")
    shutil.copy(runtime_file("moy_image.py"), stage / "moy_image.py")
    shutil.copy(runtime_file("moy_fs.py"), stage / "moy_fs.py")
    src = (DRIVER
           .replace("@STAGE@", repr(str(stage)))
           .replace("@MODULES@", repr(str(DEVICE)))
           .replace("@RUNTIME@", repr(runtime_tree())))
    script = tmp_path / "driver.py"
    script.write_text(src)
    out = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=120)
    assert "OK dma gate" in out.stdout, out.stdout + out.stderr
    assert "OK door" in out.stdout, out.stdout + out.stderr


def test_a_p4_layer_retains_one_frame(p4):
    """The P4 canvas's layers are DeviceCanvas.new_layer's, a window buffer
    among them: one persistent buffer, RETAINED_FRAMES 1 (#113)."""
    mod, comp = p4
    cv = mod.P4SystemCanvas(comp, font_scale=1)
    lay = cv.new_layer(64, 32)
    assert isinstance(lay, mod.P4SystemCanvas) and lay.RETAINED_FRAMES == 1
