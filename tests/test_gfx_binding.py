"""The host's RGB565 compositor, and its parity with the one on glass.

`runtime/host/gfx_binding.py` exists so `device_canvas.py` -- the raster the boards
and the browser run -- can run on the host too, which is what lets the two
canvas implementations become one. That only holds if the two kernels agree
BYTE FOR BYTE, so the important test here is not the unit ones: it is
`test_matches_the_native_moy_gfx`, which drives the same operations through the
real native module under a unix MicroPython build and diffs the framebuffers.

Without that, this file would only prove the host shim agrees with itself. The
lesson recorded in .claude/rules/rendering.md is exactly why it matters: the board once failed
`provisional_tline` against the golden while the host passed, because the only
lane exercising the real C kernel was on-glass conformance and it had never
been run on that verb.

THAT CHECK USED TO BE ABSENT ALMOST EVERYWHERE, which is worse than not having
it, because the suite looked green either way. It pointed at a MicroPython
binary somebody had built by hand, following prose in a README; no Makefile
target and no CI step produced one, so it ran on a single machine and skipped as
a lone `s` on every other. It is a `make unix-micropython` target now, CI builds
it on every push, and a missing binary WARNS locally and FAILS wherever a build
is expected (`_require_unix_mp`). `tests/test_device_canvas_parity.py` shed its
~400-line Python transcription of libmoy's nine verbs on the strength of it.

WHAT THE OP SCRIPT COVERS, and why it is not just the happy path. A cart's
coordinates reach these kernels already camera-shifted and clip-intersected by
`DeviceCanvas._fill`, in Python, so the spec conformance goldens exercise only
clipped, positive, in-bounds calls. The CLAMPING half of the script aims at
everything they cannot: negative origins, rects one row past the last, sources
off the sheet, deliberate capacity overruns, palette and cell-array indices
exactly on their boundary. Those branches exist, in the shim's own words, "to
stop a bad call scribbling over the framebuffer" -- and the framebuffer is a
memoryview into a larger arena so that a scribble is something the comparison
can SEE rather than a write past the end that both sides make invisibly.
"""

import re
import struct
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
# The shared device tier at the repo root -- the boards' modules/ dirs only
# hold gitignored build-staged copies, absent on a fresh checkout.
DEVICE = ROOT / "device"

from unix_mp import require_unix_mp                              # noqa: E402
from runtime import gfx_binding as g                             # noqa: E402

pytestmark = pytest.mark.skipif(not g.available(),
                                reason="no C compiler: no host gfx binding")

W, H = 16, 8

_NO_MP_WHY = """Without it nothing in `make test` compares two independently
COMPILED rasters. The host binding is still checked against itself, and the
device canvas suite still checks the host against a Python transcription --
but a transcription can be right while the C is wrong, which is exactly how
the board once failed provisional_tline against the golden while this repo
was green."""


def _require_unix_mp():
    # The shared resolver (tests/unix_mp.py: candidates, MOYBYTE_MICROPYTHON,
    # the module probe, the loud-absence policy) -- this file carried the last
    # private copy of the path + the policy prose.
    return require_unix_mp("moy_gfx", why=_NO_MP_WHY)


# The op script's destination is a memoryview SLICE of a bigger allocation, and
# the snapshot covers the whole allocation. That is what makes the capacity
# guards observable: `buf` reports 128 pixels, both kernels derive their row
# count from that, and a guard that fails to clamp writes into ARENA_ROWS of
# canary beyond it -- which the comparison sees. Snapshotting only the framebuffer
# would make every capacity escape invisible on BOTH sides and read as agreement,
# which is how "the clamps are covered" could be believed without being true.
ARENA_ROWS = 4


def _blank():
    return bytearray(W * H * 2)


def _arena():
    """(whole allocation, the framebuffer view into its head).

    The canary rows are PATTERNED, not zero. A zeroed tail catches a stray
    write but not a stray `scroll_rect`, which only moves bytes: shifting a row
    of zeros by one produces a row of zeros, so a missing row clamp reads as
    agreement. Patterned, the shift shows.
    """
    arena = bytearray(W * (H + ARENA_ROWS) * 2)
    for i in range(W * H * 2, len(arena)):
        arena[i] = (i * 37 + 11) & 0xFF
    return arena, memoryview(arena)[:W * H * 2]


def _px(buf):
    return struct.unpack("<%dH" % (len(buf) // 2), bytes(buf))


# The script both sides run. Kept as data so the CPython side and the
# MicroPython side cannot drift into testing different things.
OPS = """
fill_spans(buf, 16, 8, spans, -1, 0, 0, -1, pal565, 0, 0, 0, 0, 16, 8)
fill_spans(buf, 16, 8, spans, 2, 3, -1, 0x2468, None, 1, 2, 1, 1, 15, 7)
fill_rect(buf, 16, 2, 1, 5, 3, 0xABCD)
fill_rect(buf, 16, -3, 0, 6, 1, 0x1234)
fill_rect(buf, 16, 13, 5, 9, 2, 0x00F0)
scroll_rect(buf, 16, 0, 0, 16, 8, 2, 0)
scroll_rect(buf, 16, 0, 0, 16, 8, 0, -1)
blit565(buf, 16, 8, 3, 2, src, 4, 4, -1, 0, 0, 16, 8)
blit565(buf, 16, 8, 14, 6, src, 4, 4, 0x0002, 0, 0, 16, 8)
blit565(buf, 16, 8, -1, -1, src, 4, 4, -1, 0, 0, 16, 8)
blit_batch(buf, 16, 8, quads, sheet, 128, 256, lut, palt, -1, 1, 0, 0, 0, 0, 16, 8)
blit_batch(buf, 16, 8, quads, sheet, 128, 256, lut, palt, 7, 1, 2, 1, 0, 0, 16, 8)
blit_map(buf, 16, 8, 0, 0, cells, 4, 4, 0, 0, 2, 2, sheet, 128, 256, lut, palt, -1, 1, 0, 0, 16, 8)
blit_map(buf, 16, 8, 3, 2, cells, 4, 4, 1, 1, 3, 3, sheet, 128, 256, lut, palt, 5, 1, 0, 0, 16, 8)
line(buf, 16, 8, 1, 1, 14, 6, 0x3210, 0, 0, 0, 0, 16, 8)
line(buf, 16, 8, -4, 3, 20, 3, 0x3210, 2, 1, 1, 1, 15, 7)
circ(buf, 16, 8, 8, 4, 3, 0x7bef, 0, 0, 0, 0, 16, 8)
circb(buf, 16, 8, 12, 5, 4, 0x001f, 1, 1, 0, 0, 16, 8)
tri(buf, 16, 8, 1, 1, 14, 2, 6, 7, 0xf800, 0, 0, 0, 0, 16, 8)
blit_indices(buf, 16, 8, 2, 1, idx, 5, 4, pal565)
blit_indices(buf, 16, 8, -2, 6, idx, 5, 4, pal565)
sspr(buf, 16, 8, sheet, 128, 256, 0, 0, 8, 8, 2, 1, 11, 5, -1, 0, lut, palt, 0, 0, 0, 0, 16, 8)
sspr(buf, 16, 8, sheet, 128, 256, 8, 0, 8, 8, 4, 2, 6, 3, 3, 1, lut, palt, 1, 1, 0, 0, 16, 8)
tline(buf, 16, 8, cells, 4, 4, sheet, 128, 256, 0, 1, 15, 6, 0, 0, 65536, 32768, -1, lut, palt, 0, 0, 0, 0, 16, 8)
blit565_scale(buf, 16, 8, 0, 0, src, 4, 4, 2)
blit565_scale(buf, 16, 8, -4, -2, src, 4, 4, 3)
blit565_scale(buf, 16, 8, 11, 5, src, 4, 4, 2)
blit565_scale(buf, 16, 8, 3, 1, src, 4, 4, 1)
blit565_scale(buf, 16, 8, 1, 2, src, 4, 4, 0)
blit565_resize(buf, 16, 8, 1, 1, 6, 6, src, 4, 4, 0, 0, 16, 8)
blit565_resize(buf, 16, 8, 2, 0, 5, 3, src, 4, 4, 0, 0, 16, 8)
blit565_resize(buf, 16, 8, 9, 2, 7, 5, src, 4, 4, 1, 1, 15, 7)
text(buf, 16, 8, msg, 0, 0, 0xf81f, font, 65, 1, 0, 0, 0, 0, 16, 8)
text(buf, 16, 8, msg, -3, 1, 0x07e0, font, 65, 1, 0, 0, 0, 0, 16, 8)
text(buf, 16, 8, msg, 4, 1, 0x8f1f, font, 65, 1, 2, 1, 3, 2, 12, 6)
text(buf, 16, 8, msg, 0, 0, 0xffe0, font, 65, 2, 0, 0, 0, 0, 16, 8)
text(buf, 16, 8, msg, -5, -3, 0x4a69, font, 65, 2, 1, -1, 2, 1, 14, 7)
text(buf, 16, 8, msg, 2, 1, 0x9cd3, font, 65, 3, 0, 0, 1, 1, 15, 7)
"""

# The CLAMPING regimes, which nothing else in `make test` reaches on both sides.
#
# The spec conformance goldens replay CART draws, and a cart's coordinates
# arrive here already camera-shifted and clip-intersected by DeviceCanvas._fill
# -- in Python, before the kernel is called. So every golden exercises the
# happy path: positive origins, rects inside the buffer, sources inside the
# sheet. The branches below it never touches are precisely the ones
# the kernels say exist "to stop a bad call scribbling over the
# framebuffer": x < 0, x >= stride, y >= max_rows, and the dcap/scap capacity
# guards that derive a row count from the buffer instead of trusting the one
# they were handed.
#
# They are a parity concern and not merely a safety one. A clamp is arithmetic,
# and the host's build and the board's have to agree on WHICH pixel is the last
# one written. Ops here therefore aim
# just past every edge rather than far past it: a rect that misses the buffer
# by a mile agrees trivially, and a rect that ends one pixel over does not.
#
# Comments are allowed from here on; both sides skip them (`_op_lines`).
CLAMP_OPS = """
# -- backdrop: the whole surface, an origin with a clip, a refusal, an overhang
table(twords, tlights, tmix, tints, tlamps, tmoves)
spin(tmoves, tspins, 0.25)
table(twords, tlights, tmix, tnone, tnone, tmoves)
strokes(buf, 16, 8, tpix, twords, tstrokes, 4, (tplane, 3, 2, 10, 6), (tplane, 1, 1, 10, 6))
strokes(buf, 16, 8, tpix, twords, tstrokes, 4, (tplane, 6, 2, 10, 6), None)
spots(tspot, tstrokes, 4, tplaces, 3, 2, 1)
strokes(buf, 16, 8, tpix, twords, tspot, 7, (tplane, 3, 2, 10, 6), (tplane, 1, 1, 10, 6))
plane_take((ttook, 2, 1, 10, 6), buf, 16, 8, -3, 0, 14, 20, False)
fill(buf, 128, 0x9A5F)
plane_take((ttook, 2, 1, 10, 6), buf, 16, 8, -3, 0, 14, 20, True)
strokes(buf, 16, 8, tpix, twords, tover, 1, (ttook, 2, 1, 10, 6), None)
backdrop(buf, 16, 0, 0, 16, 8, bdrec, 0x1234, 0, 0, 0, 16, 8)
backdrop(buf, 16, 3, 2, 10, 5, bdrec, 0x4321, 1, 2, 1, 15, 7)
backdrop(buf, 16, 0, 0, 16, 8, bdbad, 0x1111, 0, 0, 0, 16, 8)
backdrop(buf, 16, -4, -3, 24, 12, bdrec, 0x2222, 0, 0, 0, 17, 9)
# -- fill: the whole point of its `cap` argument -----------------------------
fill(buf, 999, 0x0777)
fill(buf, -5, 0x1111)
fill(buf, 0, 0x2222)
fill(buf, 128, 0x3333)
fill_start(buf, 100, 0x5678)      # the same bytes, by a DMA engine where there is one
fill_land()
fill_start(buf, -5, 0x1111)
# -- fill_rect: each clamp branch, plus the two early refusals ---------------
fill_rect(buf, 16, 20, 1, 4, 2, 0x2345)
fill_rect(buf, 16, 1, 40, 4, 2, 0x3456)
fill_rect(buf, 16, 2, 6, 4, 99, 0x4567)
fill_rect(buf, 16, 3, -4, 4, 6, 0x5678)
fill_rect(buf, 16, -2, -2, 5, 5, 0x6789)
fill_rect(buf, 16, -9, 2, 5, 2, 0x789a)
fill_rect(buf, 16, 5, 5, 0, 3, 0x89ab)
fill_rect(buf, 0, 0, 0, 4, 4, 0x9abc)
fill_rect(buf, 16, 12, 3, 99, 2, 0xabcd)
fill_rect(buf, 16, 15, 7, 1, 1, 0xbcde)
# ONE row over the last, not ninety: `y + h > max_rows` clamps either way when
# the overhang is large, so a mutant that clamps at max_rows + 1 survives every
# op above. Aiming at the edge is what kills it. Same idea for the ops below
# that end in an odd-looking 17 or 9.
fill_rect(buf, 16, 4, 7, 5, 2, 0xcdef)
# -- scroll_rect: a rect hanging off the buffer, a shift wider than the rect -
scroll_rect(buf, 16, -4, -2, 24, 20, 3, 1)
scroll_rect(buf, 16, 2, 2, 4, 4, 9, 0)
scroll_rect(buf, 16, 0, 0, 16, 8, 0, -3)
scroll_rect(buf, 16, 0, 0, 16, 8, 0, 0)
scroll_rect(buf, 16, 10, 4, 20, 20, -3, 2)
scroll_rect(buf, 16, 0, 1, 16, 8, 1, 0)
scroll_rect(buf, 16, 2, 2, 4, 4, 4, 0)
# -- shift_rect: across buffers (the cap is the smaller picture's) and in place
shift_rect(buf, src, 4, -1, 0, 5, 4, 1, -1)
shift_rect(buf, src, 4, 0, 0, 4, 4, 0, 0)
shift_rect(buf, buf, 16, 1, 1, 14, 7, -2, 1)
shift_rect(buf, buf, 16, 0, 0, 16, 8, 0, 7)
# -- copy_block: clamped to both pictures, one past each edge
copy_block(buf, 16, src, 4, 13, 5, 0, 0, 4, 4)
copy_block(buf, 16, src, 4, -1, -1, 0, 0, 4, 4)
copy_block(buf, 16, src, 4, 2, 2, 1, 1, 4, 4)
copy_block(buf, 16, src, 4, 0, 7, 0, 3, 4, 2)
# -- blit565: the dcap/scap row clamps and the opaque lane's clipped span ----
blit565(buf, 16, 99, 2, 2, src, 4, 4, -1, 0, 0, 16, 99)
blit565(buf, 16, 8, 1, 1, src, 4, 99, -1, 0, 0, 16, 8)
blit565(buf, 16, 8, 1, 1, src, 4, 4, -1, 3, 0, 5, 8)
blit565(buf, 16, 8, -10, 2, src, 4, 4, -1, 0, 0, 16, 8)
blit565(buf, 16, 8, 2, 2, src, 4, 4, -1, -5, -5, 20, 20)
blit565(buf, 16, 8, 14, 6, src, 4, 4, 0x0003, 0, 0, 16, 8)
blit565(buf, 16, 10, 2, 8, src, 4, 4, -1, 0, 0, 16, 10)
# -- blit565_scale: negative origin, off the right edge, scale below 1 -------
blit565_scale(buf, 16, 99, 0, 0, src, 4, 99, 2)
blit565_scale(buf, 16, 8, -40, -40, src, 4, 4, 3)
blit565_scale(buf, 16, 8, 20, 2, src, 4, 4, 2)
blit565_scale(buf, 16, 8, 1, 1, src, 4, 4, -3)
blit565_scale(buf, 16, 8, -1, 6, src, 4, 4, 4)
blit565_scale(buf, 16, 8, 1, 0, src, 4, 4, 4)
# -- blit565_resize: odd alignment, the capacity guards, a short source ----
blit565_resize(buf, 16, 8, -3, -2, 9, 9, src, 4, 4, 0, 0, 16, 8)
blit565_resize(buf, 16, 99, 0, 0, 16, 99, src, 4, 4, 0, 0, 16, 99)
blit565_resize(buf, 16, 8, 0, 0, 16, 8, src, 4, 99)
blit565_resize(buf, 16, 8, 2, 2, 3, 3, src, 4, 4, -5, -5, 20, 20)
blit565_resize(buf, 16, 8, 20, 2, 4, 4, src, 4, 4)
blit565_resize(buf, 16, 8, 1, 1, 0, 4, src, 4, 4)
blit565_resize(buf, 16, 8, 15, 7, 2, 2, src, 4, 4)
blit565_resize(buf, 16, 8, 1, 1, 14, 6, src, 4, 4, 5, 2, 6, 7)
blit565_resize(buf, 16, 8, 0, 0, 16, 8, src, 0, 4)
# -- blit_window: the window clamped to BOTH buffers ------------------------
blit_window(buf, 16, 8, big, 32, 4, 2)
blit_window(buf, 16, 8, big, 32, -3, -3)
blit_window(buf, 16, 8, big, 32, 20, 2)
blit_window(buf, 16, 8, big, 32, 4, 14)
blit_window(buf, 16, 8, big, 32, 30, 2)
blit_window(buf, 16, 8, big, 32, 40, 0)
blit_window(buf, 16, 8, big, 0, 0, 0)
blit_window(buf, 16, 8, big, 32, 17, 2)
blit_window(buf, 16, 8, big, 32, 4, 9)
blit_window(buf, 16, 8, big, 32, 2, -1)
# -- the layer restore: its clamp and its copy (both engines refuse here) ----
layer_init(lr, True)
layer_blit(lr, buf, 16, 8, big, 32, 16, 4, 2, False)
layer_blit(lr, buf, 16, 8, big, 32, 16, -5, 30, False)
layer_blit(lr, buf, 16, 8, big, 32, 16, 40, 3, False)
layer_blit(lr, buf, 16, 8, big, 16, 32, 0, 3, True)
layer_kick(lr, buf)
layer_blit(lr, buf, 16, 8, big, 16, 32, 0, 3, False)
layer_blit(lr, buf, 16, 8, big, 16, 32, 0, 99, False)
layer_drain(lr, False)
layer_drain(lr, True)
layer_meter(lr, False)
# -- blit_indices: the icap row guard, and an index past the palette --------
blit_indices(buf, 16, 8, 1, 0, idx, 5, 9, pal565)
blit_indices(buf, 16, 8, 0, 0, idx, 5, 4, pal8)
blit_indices(buf, 16, 8, -9, -9, idx, 5, 4, pal565)
blit_indices(buf, 16, 8, 14, 7, idx, 5, 4, pal565)
blit_indices(buf, 16, 99, 2, 2, idx, 5, 4, pal565)
blit_indices(buf, 16, 10, 1, 8, idx, 5, 4, pal565)
blit_indices(buf, 16, 8, 3, 1, idx8, 4, 4, pal8)
# -- blit_indices_scale: scales, source rects, the clip, the clamps ---------
blit_indices_scale(buf, 16, 8, idx, 5, 4, 0, 0, 5, 4, 1, 1, 2, pal565, None, -1, 0, 0, 16, 8)
blit_indices_scale(buf, 16, 8, idx, 5, 4, 1, 1, 3, 2, -1, 0, 3, pal565, palt, 7, 2, 1, 15, 7)
blit_indices_scale(buf, 16, 8, idx, 5, 4, -2, -1, 9, 9, 3, 2, 2, pal565, None, 0, 0, 0, 16, 8)
blit_indices_scale(buf, 16, 8, idx, 5, 4, 0, 0, 5, 4, -1, -1, 4, pal565, None, -1, -1, -1, 17, 9)
blit_indices_scale(buf, 16, 99, idx, 5, 4, 0, 0, 5, 4, 0, 5, 1, pal565, None, -1, 0, 0, 16, 99)
blit_indices_scale(buf, 16, 8, idx, 5, 9, 0, 2, 5, 9, 2, 0, 1, pal8, palt, -1, 0, 0, 16, 8)
blit_indices_scale(buf, 16, 8, idx, 5, 4, 0, 0, 5, 4, 15, 7, 3, pal565, None, -1, 0, 0, 16, 8)
blit_indices_scale(buf, 16, 8, idx, 5, 4, 0, 0, 5, 4, 2, 2, 0, pal565, None, -1, 0, 0, 16, 8)
# -- image: a picture's region keyed, flipped, scaled and stretched --------
image(buf, 16, 8, idx, 5, 4, 0, 0, 5, 4, 1, 1, 5, 4, -1, -1, 0, lut, None, 0, 0, 0, 0, 16, 8)
image(buf, 16, 8, idx, 5, 4, 1, 0, 3, 4, 2, 1, 9, 8, 3, 7, 3, lut, palt, 1, 1, 0, 0, 16, 8)
image(buf, 16, 8, idx, 5, 4, -2, -1, 9, 6, 0, 0, 13, 7, -1, 0, 1, lut, palt, 0, 0, 2, 1, 15, 7)
image(buf, 16, 8, idx, 5, 4, 0, 0, 5, 4, 14, 6, 10, 8, -1, -1, 2, lut, None, 0, 0, 0, 0, 17, 9)
image(buf, 16, 8, idx, 5, 99, 0, 0, 5, 4, 0, 0, 5, 4, -1, -1, 0, lut, None, 0, 0, 0, 0, 16, 8)
image(buf, 16, 8, idx, 5, 4, 0.9, 0, 5, 4, 2.7, -0.5, 10.2, 8.9, -1, None, 1.0, lut, None, 0, 0, 0, 0, 16, 8)
image(buf, 16, 8, idx, 5, 4, 0, 0, 5, 4, 3, 2, 5, 4, -1, 70, 0, lut, None, 0, 0, 0, 0, 16, 8)
image(buf, 16, 8, [1, 2, 3], 5, 4, 0, 0, 5, 4, 0, 0, 5, 4, -1, -1, 0, lut, None, 0, 0, 0, 0, 16, 8)
# -- blit_batch: a sheet that is not SPEC 3.2's, and the cursor/scale clamps -
blit_batch(buf, 16, 8, quads, sheet, 64, 256, lut, palt, -1, 1, 0, 0, 0, 0, 16, 8)
blit_batch(buf, 16, 8, quads, sheet, 128, 256, lut, palt, -1, 0, 0, 0, -4, -4, 99, 99)
blit_batch(buf, 16, 8, quads, sheet, 128, 256, lut, palt, -1, 2, 40, 40, 0, 0, 16, 8)
blit_batch(buf, 16, 8, quads, sheet, 128, 256, lut, None, 3, 1, -20, -20, 0, 0, 16, 8)
blit_batch(buf, 16, 8, no_quads, sheet, 128, 256, lut, palt, -1, 1, 0, 0, 0, 0, 16, 8)
blit_batch(buf, 16, 8, over_quads, sheet, 128, 256, lut, palt, -1, 1, 0, 0, 0, 0, 16, 8)
# -- blit_map: the cells-length and sheet refusals, a region off the map -----
blit_map(buf, 16, 8, 0, 0, cells, 8, 8, 0, 0, 2, 2, sheet, 128, 256, lut, palt, -1, 1, 0, 0, 16, 8)
blit_map(buf, 16, 8, 0, 0, cells, 4, 4, 0, 0, 2, 2, sheet, 64, 256, lut, palt, -1, 1, 0, 0, 16, 8)
blit_map(buf, 16, 8, -5, -5, cells, 4, 4, 2, 2, 9, 9, sheet, 128, 256, lut, palt, -1, 1, 0, 0, 16, 8)
blit_map(buf, 16, 8, 2, 1, cells, 4, 4, 0, 0, 4, 4, sheet, 128, 256, lut, palt, 0, 2, -3, -3, 99, 99)
blit_map(buf, 16, 8, 0, 0, cells, 4, 4, 0, 0, 0, 2, sheet, 128, 256, lut, palt, -1, 1, 0, 0, 16, 8)
# -- the solid verbs: coordinates and clip rects outside the buffer ----------
tri(buf, 16, 8, -50, -50, 60, 4, 3, 40, 0x07ff, 0, 0, 0, 0, 16, 8)
tri(buf, 16, 8, 2, 2, 6, 2, 4, 6, 0x07e0, 0, 0, 9, 9, 3, 3)
tri(buf, 16, 8, 1, 1, 5, 5, 9, 1, 0xf81f, -30, -30, -4, -4, 99, 99)
line(buf, 16, 8, -100, -100, 100, 100, 0x001f, 0, 0, 0, 0, 16, 8)
line(buf, 16, 8, 3, 3, 3, 3, 0x07e0, 0, 0, -9, -9, 99, 99)
line(buf, 16, 8, 0, 0, 15, 7, 0xffff, 40, 40, 0, 0, 16, 8)
circ(buf, 16, 8, 8, 4, 40, 0x39c7, 0, 0, 0, 0, 16, 8)
circ(buf, 16, 8, 8, 4, 0, 0x0022, 0, 0, 0, 0, 16, 8)
circ(buf, 16, 8, -20, -20, 6, 0x0033, 0, 0, -5, -5, 40, 40)
circb(buf, 16, 8, 8, 4, 40, 0x4444, 0, 0, 0, 0, 16, 8)
circb(buf, 16, 8, 2, 2, 5, 0x5555, 0, 0, 6, 6, 2, 2)
circb(buf, 16, 8, 20, 2, 3, 0x6666, 10, 0, 0, 0, 16, 8)
# The clip rect is intersected with the BUFFER by every libmoy verb here
# (mg_clip, which is one function both sides include). One past each edge, so a mutant that
# intersects one late has somewhere to write and be seen.
circ(buf, 16, 8, 8, 6, 5, 0x7777, 0, 0, 0, 0, 16, 9)
line(buf, 16, 8, 0, 4, 20, 4, 0x8888, 0, 0, 0, 0, 17, 8)
circ(buf, 16, 8, 1, 4, 4, 0x9999, 0, 0, -1, -1, 16, 8)
# -- sspr: a source off the sheet, a degenerate destination, both-axis flip --
sspr(buf, 16, 8, sheet, 128, 256, 120, 250, 16, 16, 1, 1, 8, 6, -1, 0, lut, palt, 0, 0, 0, 0, 16, 8)
sspr(buf, 16, 8, sheet, 64, 256, 0, 0, 8, 8, 0, 0, 8, 8, -1, 0, lut, palt, 0, 0, 0, 0, 16, 8)
sspr(buf, 16, 8, sheet, 128, 256, 0, 0, 8, 8, 2, 2, 0, 5, -1, 0, lut, palt, 0, 0, 0, 0, 16, 8)
sspr(buf, 16, 8, sheet, 128, 256, 8, 8, 8, 8, -6, -4, 20, 14, -1, 3, lut, palt, 0, 0, 0, 0, 16, 8)
sspr(buf, 16, 8, sheet, 128, 256, 16, 0, 8, 8, 3, 1, 6, 6, 9, 2, lut, palt, 4, 3, -2, -2, 99, 99)
# -- tline: the same two refusals, and a walk that leaves the map -----------
tline(buf, 16, 8, cells, 8, 8, sheet, 128, 256, 0, 1, 15, 6, 0, 0, 65536, 32768, -1, lut, palt, 0, 0, 0, 0, 16, 8)
tline(buf, 16, 8, cells, 4, 4, sheet, 64, 256, 0, 1, 15, 6, 0, 0, 65536, 32768, -1, lut, palt, 0, 0, 0, 0, 16, 8)
tline(buf, 16, 8, cells, 4, 4, sheet, 128, 256, -20, 3, 40, 3, -100000, -100000, 65536, 0, -1, lut, palt, 0, 0, 0, 0, 16, 8)
tline(buf, 16, 8, cells, 4, 4, sheet, 128, 256, 2, -5, 12, 20, 0, 0, 0, 0, 5, lut, palt, 3, 2, -4, -4, 99, 99)
# -- text: empty, an inverted clip, scale 0, and every glyph out of range ---
text(buf, 16, 8, empty, 0, 0, 0xf81f, font, 65, 1, 0, 0, 0, 0, 16, 8)
text(buf, 16, 8, msg, 2, 2, 0x07e0, font, 65, 0, 0, 0, 0, 0, 16, 8)
text(buf, 16, 8, msg, 2, 2, 0x001f, font, 200, 2, 0, 0, 0, 0, 16, 8)
text(buf, 16, 8, msg, 2, 2, 0x0f0f, font, 65, 2, 0, 0, 9, 9, 3, 3)
text(buf, 16, 8, msg, -40, 1, 0xfe00, font, 65, 2, 0, 0, 0, 0, 16, 8)
text(buf, 16, 8, msg, 40, 1, 0xfe01, font, 65, 2, 0, 0, 0, 0, 16, 8)
text(buf, 16, 8, msg, 1, 1, 0x1234, font, 65, 3, -30, -30, -9, -9, 99, 99)
text(buf, 16, 8, long, 0, 3, 0x4321, font, 65, 1, 0, 0, 0, 0, 16, 8)
text(buf, 16, 8, long, -5, 2, 0x4322, font, 65, 2, 0, 0, 2, 1, 14, 7)
text(buf, 16, 8, msg, 0, 6, 0x4323, font, 65, 2, 0, 0, 0, 0, 16, 8)
text(buf, 16, 8, msg, 0, 7, 0x4324, font, 65, 1, 0, 0, 0, 0, 16, 8)
# -- dh = 0 on the libmoy verbs, which is where the two sides ACTUALLY differed
#
# Found 2026-08-15 while extracting the compositor, and the reason the "one
# semantic difference" claim needed checking rather than believing. These verbs
# ignore `dh` on the device (`(void)dh`; the row count comes from the buffer
# capacity) but the host's shim used to refuse `dh <= 0` outright -- so `line`
# with a zero-height canvas drew NOTHING on the host and fourteen pixels on
# glass. Nothing could see it: the goldens only ever replay a real canvas, and
# these ops were the first to hand the kernels a degenerate one. The host was
# moved onto the board's behaviour; these pin it, and they are only meaningful
# with an EXPLICIT clip rect (a defaulted cy1 would be 0 and clip everything
# away on both sides, agreeing for the wrong reason).
line(buf, 16, 0, 1, 1, 14, 6, 0x2001, 0, 0, 0, 0, 16, 8)
circ(buf, 16, 0, 8, 4, 3, 0x2002, 0, 0, 0, 0, 16, 8)
circb(buf, 16, 0, 5, 3, 3, 0x2003, 0, 0, 0, 0, 16, 8)
tri(buf, 16, 0, 1, 1, 13, 2, 5, 6, 0x2004, 0, 0, 0, 0, 16, 8)
sspr(buf, 16, 0, sheet, 128, 256, 0, 0, 8, 8, 2, 1, 9, 5, -1, 0, lut, palt, 0, 0, 0, 0, 16, 8)
tline(buf, 16, 0, cells, 4, 4, sheet, 128, 256, 0, 1, 15, 6, 0, 0, 65536, 32768, -1, lut, palt, 0, 0, 0, 0, 16, 8)
blit_batch(buf, 16, 0, quads, sheet, 128, 256, lut, palt, -1, 1, 0, 0, 0, 0, 16, 8)

# -- shape: the nine verbs behind one kind, and the fill pattern -------------
# kind: 0 line, 1 rect, 2 rectb, 3 circ, 4 circb, 5 tri, 6 trib, 7 oval,
# 8 ovalb (moy_gfx_kernels.h). Each runs twice -- solid, then under a pattern
# with and without a hole colour -- because the pattern is a per-pixel branch
# inside libmoy's shape kernels and a solid-only script would never take it.
shape(buf, 16, 8, 0, 1, 1, 14, 6, 0, 0, 0x18e3, 0, -1, 0, 0, 0, 0, 16, 8)
shape(buf, 16, 8, 0, 1, 6, 14, 1, 0, 0, 0x18e3, 0xA5A5, -1, 0, 0, 0, 0, 16, 8)
shape(buf, 16, 8, 1, 2, 1, 9, 5, 0, 0, 0x2345, 0xA5A5, 0x0011, 0, 0, 0, 0, 16, 8)
shape(buf, 16, 8, 2, 1, 0, 14, 8, 0, 0, 0x6789, 0xF0F0, -1, 1, 1, 0, 0, 16, 8)
shape(buf, 16, 8, 3, 8, 4, 3, 0, 0, 0, 0x3210, 0x5A5A, 0x0022, 0, 0, 0, 0, 16, 8)
shape(buf, 16, 8, 4, 12, 5, 4, 0, 0, 0, 0x001f, 0x5A5A, -1, 1, 1, 0, 0, 16, 8)
shape(buf, 16, 8, 5, 1, 1, 14, 2, 6, 7, 0xf800, 0xA5A5, -1, 0, 0, 0, 0, 16, 8)
shape(buf, 16, 8, 6, 0, 7, 15, 0, 4, 4, 0x07e0, 0, -1, 0, 0, 0, 0, 16, 8)
shape(buf, 16, 8, 7, 1, 1, 13, 6, 0, 0, 0x4a69, 0, -1, 0, 0, 0, 0, 16, 8)
shape(buf, 16, 8, 8, 1, 1, 13, 6, 0, 0, 0x9cd3, 0, -1, 0, 0, 0, 0, 16, 8)
shape(buf, 16, 8, 7, 2, 0, 11, 8, 0, 0, 0xffe0, 0xA5A5, 0x0033, 0, 0, 0, 0, 16, 8)
shape(buf, 16, 8, 8, -3, -2, 9, 7, 0, 0, 0x7bef, 0x3C69, -1, 2, 1, 1, 1, 15, 7)
# Degenerate boxes and a negative radius: the early-outs, which differ per verb.
shape(buf, 16, 8, 7, 4, 4, 0, 6, 0, 0, 0x0f0f, 0, -1, 0, 0, 0, 0, 16, 8)
shape(buf, 16, 8, 7, 4, 4, 6, 0, 0, 0, 0x0f0f, 0, -1, 0, 0, 0, 0, 16, 8)
shape(buf, 16, 8, 8, 4, 4, -5, 5, 0, 0, 0x0f0f, 0, -1, 0, 0, 0, 0, 16, 8)
shape(buf, 16, 8, 3, 8, 4, -1, 0, 0, 0, 0x0f0f, 0, -1, 0, 0, 0, 0, 16, 8)
shape(buf, 16, 8, 7, 5, 3, 1, 1, 0, 0, 0x0f0f, 0, -1, 0, 0, 0, 0, 16, 8)
shape(buf, 16, 8, 99, 0, 0, 4, 4, 0, 0, 0x0f0f, 0, -1, 0, 0, 0, 0, 16, 8)

"""

# The 2026-10 look's shapes (native/moy_gfx/moy_shape.c): both corner kinds,
# rings and bevels, the masks, the three paints, clipping and the camera, and
# shadows soft and hard with and without a hole. Each blends over what the
# ops before it drew, so the two sides must agree on every read.
SHAPE_OPS = """
rrect(buf, 16, 1, 1, 14, 6, 3, 15, 0, -1, 0x7bef, 0, 0, 0, 0, 16, 8)
rrect(buf, 16, 0, 0, 16, 8, 4, 31, 0, -1, 0x18e3, 0, 0, 0, 0, 16, 8)
rrect(buf, 16, 2, 0, 12, 8, 3, 271, 0xf800, -1, 0x07e0, 0, 0, 0, 0, 16, 8)
rrect(buf, 16, 1, 1, 14, 6, 2, 517, 0xffff, 0x0000, None, 1, 1, 1, 1, 15, 7)
rrect(buf, 16, 0, 0, 16, 8, 3, 47, 0, -1, 0x4a69, 0, 0, 0, 0, 16, 8)
rrect(buf, 16, 0, 0, 16, 8, 3, 79, 0, -1, 0x9cd3, 0, 0, 0, 0, 16, 8)
rrect(buf, 16, -3, -2, 20, 12, 6, 15, 0, -1, (0, 0, -2, 12, 0, 0xf800, 1000, 0x001f), 0, 0, 0, 0, 16, 8)
rrect(buf, 16, 0, 0, 16, 8, 2, 15, 0, -1, (1, 3, 0, 8, 0, 0x0000, 1000, 0xffff), 0, 0, 0, 0, 16, 8)
rrect(buf, 16, 0, 0, 16, 8, 2, 15, 0, -1, (2, 0, 0, 8, 0, 0x1234, 500, 0x4321, 1000, 0x7777), 0, 0, 0, 0, 16, 8)
rrect(buf, 16, 4, 4, 0, 5, 3, 15, 0, -1, 0x0f0f, 0, 0, 0, 0, 16, 8)
rrect(buf, 16, 0, 0, 16, 8, 2, 271, 0xf800, -1, 0x07e0, 0, 0, 0, 0, 16, 8, (3, 2, 10, 4, 0))
rrect(buf, 16, 1, 0, 14, 8, 3, 15, 0, -1, 0x1234, 1, -1, 0, 0, 16, 8, (4, 2, 8, 3, 2))
shadow(buf, 16, 3, 2, 8, 4, 2, 3, 1, 1, 0x0000, 128, 0, None, 0, 0, 0, 0, 16, 8)
shadow(buf, 16, 3, 2, 8, 4, 2, 3, 1, 1, 0x0000, 200, 0, (3, 2, 8, 4, 2), 0, 0, 0, 0, 16, 8)
shadow(buf, 16, 2, 1, 10, 5, 3, 0, 2, 1, 0xf800, 255, 1, None, 1, 0, 1, 1, 15, 7)
shadow(buf, 16, 0, 0, 16, 8, 0, 64, 0, 0, 0x001f, 255, 0, None, 0, 0, 0, 0, 16, 8)
cover(buf, 16, 1, 1, 12, 6, src, 4, 0, 0, 4, 4, 3, 0, 0, 0, 0, 0, 16, 8)
cover(buf, 16, -2, -1, 9, 9, src, 4, 1, 1, 3, 3, 4, 0, 0, 0, 0, 0, 16, 8)
cover(buf, 16, 6, 2, 8, 5, src, 4, 1, 0, 2, 4, 2, 1, 1, 1, 2, 1, 15, 7)
cover(buf, 16, 0, 0, 16, 8, src, 4, 2, 2, 3, 3, 0, 0, 0, 0, 0, 0, 16, 8)
cover(buf, 16, 0, 0, 8, 8, src, 4, 2, 0, 4, 4, 3, 0, 0, 0, 0, 0, 16, 8)
face(buf, 16, 1, 0, 12, 8, fface, 12, 4, src, 4, 4, 4, 0, None, 3, 0, 0x7bef, 0, 0, 0, 0, 16, 8)
face(buf, 16, 2, 1, 10, 6, fface, 12, 0, None, 0, 0, 0, 0xf800, None, 3, 0, -1, 0, 0, 0, 0, 16, 8)
face(buf, 16, -2, -1, 12, 9, fface, 12, 10, src, 4, 3, 3, 0, None, 4, 1, 0x1234, 1, 1, 1, 2, 15, 7)
face(buf, 16, 0, 0, 8, 8, fface, 12, 16, None, 0, 0, 0, 0x07e0, fquads, 2, 0, 0xffff, 0, 0, 0, 0, 16, 8)
tint(buf, src, 4, 0, 0, 4, 4, 0x1234, 77)
tint(buf, src, 4, 1, 1, 3, 2, 0xffff, 255)
tint(buf, src, 4, 2, 2, 3, 3, 0x0000, 128)
tint(buf, src, 4, 1, 0, 3, 4, 0x4321, 200, 16, 5, 2)
tint(buf, src, 4, 0, 0, 4, 4, 0x1111, 90, 16, 13, 0)
"""

# Paths and the outline faces (native/moy_gfx/moy_path.c): a triangle off
# the pixel grid, a ring whose inner contour turns the other way (a hole),
# the camera and a clip cutting through both, text in each face at sizes
# off the pixel grid, and a face and a size the kernel refuses.
PATH_OPS = """
path_fill(buf, 16, ptri, ptri_ends, 0xf81f, 0, 0, 0, 0, 16, 8)
path_fill(buf, 16, ring, ring_ends, 0x07e0, 0, 0, 0, 0, 16, 8)
path_fill(buf, 16, ring, ring_ends, 0x001f, 2, 1, 3, 1, 12, 6)
path_fill(buf, 16, ptri, bad_ends, 0xffff, 0, 0, 0, 0, 16, 8)
path_text(buf, 16, 1, 600, 32, 448, word, 0x1234, 0, 0, 0, 0, 16, 8)
path_text(buf, 16, 0, 450, -100, 400, word, 0xffff, 0, 0, 0, 0, 16, 8)
path_text(buf, 16, 2, 520, 64, 300, word, 0x0000, 1, -1, 2, 1, 14, 7)
path_text(buf, 16, 3, 520, 64, 300, word, 0x0000, 0, 0, 0, 0, 16, 8)
path_text(buf, 16, 0, 0, 64, 300, word, 0x0000, 0, 0, 0, 0, 16, 8)
splash(buf, 16, 0, 0, 16, 8, 0, spal, -1, nostack)
splash(buf, 16, 2, 1, 12, 6, 1, spal, 500, word)
splash(buf, 16, 0, 0, 16, 9, 0, spal, 0, word)
"""

# One byte a pixel (Paint's marks, moy_gfx_kernels.h): the arena read as a
# 32 x 8 drawing. The capacity cases claim more rows than the arena holds; the
# flood's second case has no stack, so it is the sweep alone.
I8_OPS = """
ifill(buf, 32, 8, 3, 1, 9, 4, 17)
ifill(buf, 32, 8, -2, -1, 5, 3, 18)
ifill(buf, 32, 12, 29, 6, 9, 9, 19)
iline(buf, 32, 8, 2, 1, 27, 6, 1, 1, 20)
iline(buf, 32, 8, 30, 0, 4, 7, 4, 1, 21)
iline(buf, 32, 8, 5, 3, 5, 3, 7, 1, 22)
iline(buf, 32, 8, -3, 7, 34, 2, 3, 0, 23)
iline(buf, 32, 12, 16, 7, 16, 11, 5, 1, 26)
icopy(buf, 32, 8, 20, 2, idx, 5, 4, 0, 0, 5, 4, -1, 0)
icopy(buf, 32, 8, -1, 5, idx, 5, 4, 1, 1, 9, 9, 7, 60)
icopy(buf, 32, 8, 0, 0, buf, 32, 8, 0, 0, 32, 8, 17, 24)
iflood(buf, 32, 8, 0, 0, 255, marks, 8, 4, stack)
iflood(buf, 32, 8, 12, 4, 254, marks, 8, 4, nostack)
iflood(buf, 32, 12, 31, 7, 253, marks, 8, 4, stack)
"""
OPS = OPS + CLAMP_OPS + SHAPE_OPS + PATH_OPS + I8_OPS


def _op_lines(text):
    """The executable lines of an op script: no blanks, no comments."""
    out = []
    for line in text.strip().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line)
    return out

# Sheet/map fixtures, built identically on both sides. Tiles 0 and 1 are given
# DIFFERENT solid colours and the map mixes them, because tile 0 is blank by
# SPEC convention in a map and a fixture made only of it would compare two
# empty framebuffers and call that agreement.
FIXTURES = """
# A backdrop (moy_backdrop.h): a dithered fill, a translucent circle, a
# stepped wave and a wide pie; then the same with a kind the kernel refuses.
bdrec = bytes([0, 2, 0, 255, 2, 0, 0, 0, 29, 43, 83, 232, 3, 126, 37, 83,
               2, 0, 0, 128, 1, 0, 0, 255, 224, 102, 244, 1, 244, 1, 144, 1,
               6, 1, 4, 255, 2, 6, 0, 0, 143, 208, 78, 232, 3, 90, 161, 42,
               0, 0, 88, 2, 48, 2, 98, 2, 232, 3, 68, 2,
               5, 0, 0, 255, 1, 5, 0, 0, 124, 200, 255, 244, 1, 244, 1, 44, 1, 30, 0, 44, 1])
bdbad = bytes([9]) + bdrec[1:]
# A picture whose colours move (moy_table.h): two lights, a turning range, and
# planes with every kind of alpha.
tlights = bytes([(_i * 37 + _i // 768 * 91) & 255 for _i in range(1536)])
tmix = array.array("h", [0, 100, 1, 156])
tmoves = array.array("h", [10, 24, 300, 1, 40, 7, -2000, 0])
tspins = array.array("f", [0, 14.5, 0, 190, -3.25, 1.5])
tints = array.array("h", [12, 30, 255, 96, 3, 256, 60, 9, 10, 200, 90, 77])
tnone = array.array("h")
tlamps = array.array("h", [20, 6, 1, 256, 100, 40, 0, 90])
twords = array.array("I", [0] * 256)
tpix = bytes([(_i * 5) & 255 for _i in range(16 * 8)])
tplane = array.array("I", [((_i * 43) & 255) << 24 | (_i * 70001) & 0xFFFFFF
                           for _i in range(10 * 6)])
tover = array.array("h", [1, 2, 1, 10, 6])
ttook = array.array("I", [0] * (10 * 6))
tstrokes = array.array("h", [0, 0, 0, 16, 3, 1, 3, 2, 10, 6, 2, 5, 3, 4, 4, 3, 4, 4, 5, 2])
tplaces = array.array("h", [1, 1, 3, 2, 5, 2, 4, 2, 0, 0, 2, 2])  # (moy_swarm.h's places)
tspot = array.array("h", [0] * 40)
sheet = bytearray(128 * 256)
for _y in range(8):
    for _x in range(8):
        # Tile n lives at ((n % 16) * 8, (n // 16) * 8) in a 128-wide sheet.
        # Every tile is ASYMMETRIC in both axes, which is not decoration: an
        # earlier draft used solid tiles, and a mutation that dropped the
        # per-quad FLIP entirely was invisible -- flipping a solid block gives
        # back the same pixels. Diagonal halves make flip, and each axis of it,
        # observable.
        sheet[_y * 128 + _x] = 5 if _x < _y else 1              # tile 0
        sheet[_y * 128 + 8 + _x] = 7 if _x < 4 else 3           # tile 1
        sheet[_y * 128 + 16 + _x] = 9 if _y < 3 else 11         # tile 2
lut = array.array("H", [(i * 0x0101) & 0xFFFF for i in range(64)])
# A card's kept face, 12 words a row: a patterned picture, so a copied pixel
# from the wrong row or column shows.
fface = bytearray(array.array("H", [(i * 7919) & 0xFFFF for i in range(12 * 24)]))
fquads = array.array("h", [0, 0, 2, 1, 5, 6, 6, 2, 2, 5])   # a letter in two corners
palt = bytearray(64)
palt[9] = 1                     # index 9 transparent: exercises the palt path
quads = array.array("h", [0] * 12)
quads[4:8] = array.array("h", [0, 2, 3, 0])
quads[8:12] = array.array("h", [1, 9, 1, 1])       # flip=1 on an asymmetric tile
quads[0] = 12
cells = bytearray([0, 1, 2, 1, 1, 0, 1, 2, 2, 1, 0, 1, 1, 2, 1, 0])
idx = bytearray([(_i * 7) % 64 for _i in range(5 * 4)])
pal565 = array.array("H", [(0xF000 - i * 0x0123) & 0xFFFF for i in range(64)])
spans = array.array("h", [2, 1, 5, 2, 3,  -3, 4, 6, 3, 9,  12, 6, 9, 4, 17])
# A synthetic petme128-LAYOUT font (8 bytes per glyph, column-major, LSB = top
# row), not the real one: moy_font.py is a build artefact, and a fixture both
# sides can BUILD cannot drift the way two staged copies of a blob can. Every
# glyph is asymmetric in both axes for the same reason the sheet tiles are --
# a mirror-image bug in the glyph walk has to be able to show.
font = bytearray([1, 3, 7, 15, 31, 63, 127, 255,          # 0: left-thin, top-heavy
                  255, 127, 63, 31, 15, 7, 3, 1,          # 1: its mirror in x
                  128, 192, 224, 240, 248, 252, 254, 255,  # 2: bottom-heavy
                  1, 0, 2, 0, 4, 0, 8, 0])                # 3: sparse
# 'A'/'B'/'C' index glyphs 0/1/2 off first=65; '!' (33) is BELOW first, which is
# the out-of-range case -- it must fall back to glyph 0, and glyph 0 is drawn
# rather than blank so that fallback is observable.
msg = b"AB!C"
empty = b""
# Longer than the buffer is wide at every scale the op script uses, so the
# right-edge break (`x >= cx1`) and the left-edge skip are both taken.
long = b"ABCABCABCABCABCABC"
# A 32x16 RGB565 source for blit_window, which needs one WIDER and TALLER than
# the destination or its two clamps (window past the source width, window past
# the source rows) can never fire. Built byte-wise so both sides get the same
# bytes without needing array.tobytes(), which MicroPython does not have.
big = bytearray(32 * 16 * 2)
for _i in range(len(big)):
    big[_i] = (_i * 29 + 7) & 0xFF
# EIGHT entries, against index bytes that run to 63: the `p >= pcap` skip.
pal8 = array.array("H", [(0x0F00 + i * 0x0311) & 0xFFFF for i in range(8)])
# ...and index bytes that straddle it EXACTLY. `idx` happens to contain no 8,
# so a mutant skipping at `p >= pcap + 1` survived it: the boundary has to be
# in the data or the boundary is not tested.
idx8 = bytearray([6, 7, 8, 9, 8, 0, 8, 63, 7, 8, 5, 8, 8, 8, 1, 8])
# The array form's slot 0 is a write CURSOR, and both sides clamp it to the
# array's own length. Below the 4-word header -> zero items; past the end ->
# as many as the buffer actually holds (one here, not the 249 it claims).
no_quads = array.array("h", [0, 0, 0, 0])
over_quads = array.array("h", [999, 0, 0, 0, 5, 1, 1, 0])
# The layer restore's state: room for either side's struct.
lr = bytearray(64)
ptri = array.array("i", [70, 60, 900, 140, 330, 450])
ptri_ends = array.array("i", [3])
bad_ends = array.array("i", [4])
ring = array.array("i", [128, 64, 832, 64, 832, 448, 128, 448,
                         256, 192, 256, 320, 704, 320, 704, 192])
ring_ends = array.array("i", [4, 8])
word = bytes([65, 98, 0xC3, 0xA9, 63])
spal = bytes(array.array("H", [0xEF7E, 0x10A3, 0x5B2F, 0x49FA, 0xEF7E, 0x5B2F]))
marks = bytearray(4)
stack = bytearray(64)
nostack = bytearray(0)
"""

_FIXTURE_NAMES = ("sheet", "lut", "palt", "quads", "cells", "idx", "pal565", "spans",
                  "font", "msg", "empty", "long", "big", "pal8", "idx8",
                  "no_quads", "over_quads", "tlights", "tmix", "tmoves", "tspins", "tints", "tnone", "tlamps", "twords", "tpix", "tplane", "tstrokes", "tplaces", "tspot", "tover", "ttook", "lr", "bdrec", "bdbad", "ptri", "ptri_ends",
                  "bad_ends", "ring", "ring_ends", "word", "spal", "marks", "stack", "nostack",
                  "fface", "fquads")


def _fixtures():
    ns = {"array": __import__("array"), "bytearray": bytearray, "range": range,
          "len": len, "bytes": bytes}
    exec(FIXTURES, ns)                         # noqa: S102 -- fixed text
    return {k: ns[k] for k in _FIXTURE_NAMES}


def _run_ops(mod, arena, buf, src):
    """Run each op and snapshot the whole ARENA after it.

    Per-op and not once at the end, because a single final comparison is a
    false green waiting to happen: the first draft of this test ended with two
    scrolls and three blits, which between them overwrote the region the
    negative-origin fill had touched -- so a deliberate mutation of that clamp
    produced an identical final framebuffer and the test passed. Snapshotting
    each step means no later op can bury an earlier divergence, and the failure
    names the verb that broke.
    """
    shots = []
    env = {"buf": buf, "src": src}
    env.update(_fixtures())            # once: a fresh sheet per op would hide
    for line in _op_lines(OPS):                    # state carried between them
        name, _, rest = line.partition("(")
        args = eval("(" + rest.rstrip(), {}, env)     # noqa: S307 -- fixed text
        getattr(mod, name)(*args)
        shots.append("".join("%04x" % v for v in _px(arena)))
    return shots


def test_the_binding_is_available_when_a_compiler_is():
    assert g.available()


# -- the surface, against the verbs device_canvas actually reaches for --------
#
# gfx_binding.py's header promised this check for a while before it existed. It
# is worth having because the two ways a verb reaches the kernel are NOT the
# same risk. An unguarded `self._gfx.circ(...)` is a hard dependency: if the
# host binding lacks that name, the host console dies at its first draw with an
# AttributeError out of a ctypes wrapper. A `getattr(gfx, "sspr", None)` is
# optional by construction -- the canvas carries a Python fallback -- so a
# native-only accelerator (make_draw_ctx, fill_spans) is allowed to be absent
# here and says nothing about drift.
#
# Reading the CALL SITES rather than a hand-kept list is the whole point: a verb
# added to device_canvas and forgotten here fails on the day it is added.

_CANVAS = DEVICE / "device_canvas.py"

# `getattr(gfx, "name", ...)` / `getattr(self._gfx, "name", ...)` -- probed, so
# the canvas has a fallback and the binding need not carry it.
_PROBED = re.compile(r'getattr\(\s*(?:self\._)?gfx\s*,\s*"(\w+)"')
# `gfx.name(...)` / `self._gfx.name(...)` -- called outright. The negative
# lookbehind keeps `self._gfx_text` and other attributes out.
_CALLED = re.compile(r'(?:self\._gfx|(?<![\w.])gfx)\.(\w+)\s*\(')


def _canvas_verbs():
    src = _CANVAS.read_text(encoding="utf-8")
    probed = set(_PROBED.findall(src))
    return probed, set(_CALLED.findall(src)) - probed


def test_the_binding_carries_every_verb_device_canvas_calls_outright():
    probed, required = _canvas_verbs()
    # A floor on the required set, so a refactor that changes how the canvas
    # names its kernel cannot turn this into a test of an empty set that still
    # passes. The one verb it may probe for is the gates' context, which the
    # host's kernel does not have.
    assert len(required) >= 16, sorted(required)
    assert probed == {"make_draw_ctx"}, sorted(probed)
    missing = sorted(n for n in required if not callable(getattr(g, n, None)))
    assert not missing, (
        "device_canvas calls these on the kernel with no fallback, and the host "
        "binding does not have them -- on the host that is an AttributeError at "
        "the first draw: %s" % missing)


def test_the_optional_libmoy_verbs_are_implemented_here_anyway():
    """tri/sspr/tline/text/shape were once PROBED by device_canvas, with a
    Python lane behind each; since the glass pass every tier carries the
    kernel, so device_canvas calls them outright and they are here.

    Pinning the decision _SIGS records: the host may not diverge. If one of
    these were dropped here the first draw would raise.
    """
    _, required = _canvas_verbs()
    for name in ("tri", "sspr", "tline", "shape", "fill_spans"):
        assert name in required, "%s is no longer called by device_canvas" % name
        assert callable(getattr(g, name, None)), name


# Every verb the canvas calls is in the op script.
# Called by the canvas and drawing nothing: the word order the shapes blend in.
_NO_PIXELS = frozenset({"wire", "path_width", "path_metrics", "map_covers"})


def test_the_op_script_exercises_every_verb_the_canvas_depends_on():
    """The compiled-vs-compiled check must reach each of them.

    This is the hole the provisional_tline day went through: a verb can be
    present on both sides, be called by the canvas, and still never be run
    through two independently compiled kernels -- and then the only thing
    comparing them is a transcription, which can be right while the C is wrong.
    """
    _, required = _canvas_verbs()
    run = {line.partition("(")[0] for line in _op_lines(OPS)}
    uncovered = sorted(n for n in required - _NO_PIXELS if n not in run)
    assert not uncovered, (
        "device_canvas depends on these and the host/device op script never "
        "runs them, so nothing compares the two compilations: %s" % uncovered)


def test_a_map_covers_only_what_it_paints_whole_in_both_compilations(tmp_path):
    """map_covers over a 16x8 surface: the region over all of it, unclipped,
    and a tile in every cell in view."""
    exe = _require_unix_mp()
    full, hole = bytes([1] * 16), bytes([1] * 5 + [0] + [1] * 10)
    whole = (0, 0, 16, 8, 16, 8)        # the clip, the surface
    cases = [
        (True, (full, 4, 4, 0, 0, 2, 1, 1, 0, 0) + whole),
        (True, (full, 4, 4, 0, 0, 4, 4, 1, -5, -9) + whole),
        (True, (full, 4, 4, 1, 1, 1, 1, 2, 0, 0) + whole),
        (True, (hole, 4, 4, 0, 0, 4, 1, 1, 0, 0) + whole),      # its hole out of view
        (False, (hole, 4, 4, 0, 0, 4, 4, 1, 0, -8) + whole),
        (False, (full, 4, 4, 0, 0, 1, 1, 1, 0, 0) + whole),     # too small
        (False, (full, 4, 4, 0, 0, 4, 4, 1, 1, 0) + whole),     # a column short
        (False, (full, 4, 4, 0, 0, 4, 4, 1, -20, 0) + whole),
        (False, (full, 4, 4, 3, 0, 4, 4, 1, 0, 0) + whole),     # past the map
        (False, (full, 4, 4, 0, 0, 4, 4, 1, 0, 0, 0, 1, 16, 8, 16, 8)),     # clipped
        (False, (full, 8, 4, 0, 0, 4, 4, 1, 0, 0) + whole),     # short of its cells
    ]
    script = tmp_path / "covers.py"
    script.write_text("import moy_gfx\nfor a in %r:\n    print(int(moy_gfx.map_covers(*a)))\n"
                      % ([a for _w, a in cases],))
    out = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    want = [w for w, _a in cases]
    assert [x == "1" for x in out.stdout.split()] == want
    assert [bool(g.map_covers(*a)) for _w, a in cases] == want


def test_the_faces_measure_alike_in_both_compilations(tmp_path):
    """path_width and path_metrics draw nothing, so the op script cannot
    compare them: the same words in each face, at sizes off the pixel grid,
    measured by both kernels."""
    exe = _require_unix_mp()
    cases = [(f, size, w) for f in (0, 1, 2) for size in (450, 3072, 4608, 6144)
             for w in (b"Once upon a time...", b"AVATAR Wq", b"caf\xc3\xa9 \xe2\x80\xa6")]
    script = tmp_path / "faces.py"
    script.write_text("import moy_gfx\n"
                      "for f, size, w in %r:\n"
                      "    print(moy_gfx.path_width(f, size, w))\n"
                      "for f in (0, 1, 2, 3):\n"
                      "    print(tuple(moy_gfx.path_metrics(f)))\n" % (cases,))
    out = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    host = [str(g.path_width(f, size, w)) for f, size, w in cases]
    host += [str(tuple(g.path_metrics(f))) for f in (0, 1, 2, 3)]
    assert out.stdout.split("\n")[:len(host)] == host


def test_fill_respects_the_buffer_capacity():
    buf = _blank()
    g.fill(buf, W * H * 4, 0x0777)          # ask for more than exists
    assert all(p == 0x0777 for p in _px(buf))


def test_fill_rect_clamps_a_negative_origin_instead_of_wrapping():
    buf = _blank()
    g.fill_rect(buf, W, -3, 0, 6, 1, 0x1234)
    row = _px(buf)[:W]
    assert row[:3] == (0x1234,) * 3, row[:6]
    assert row[3] == 0
    # ...and nothing wrapped onto the previous row's tail.
    assert set(_px(buf)[W:]) == {0}


def test_fill_rect_clips_past_the_right_edge_and_the_last_row():
    buf = _blank()
    g.fill_rect(buf, W, 13, 5, 9, 9, 0x00F0)
    px = _px(buf)
    for y in range(H):
        row = px[y * W:(y + 1) * W]
        expect = (0x00F0,) * 3 if y >= 5 else (0,) * 3
        assert row[13:] == expect, (y, row)


def test_blit565_opaque_takes_the_memcpy_lane_and_still_clips():
    buf = _blank()
    src = bytearray(struct.pack("<16H", *range(1, 17)))
    g.blit565(buf, W, H, -1, -1, src, 4, 4, -1, 0, 0, W, H)
    px = _px(buf)
    # Row 0 of the destination is source row 1, shifted one left.
    assert px[0:3] == (6, 7, 8), px[0:4]
    assert px[3] == 0


def test_blit565_colorkey_skips_only_the_keyed_pixel():
    buf = _blank()
    src = bytearray(struct.pack("<4H", 1, 2, 3, 4))
    g.blit565(buf, W, H, 0, 0, src, 4, 1, 2, 0, 0, W, H)
    assert _px(buf)[:4] == (1, 0, 3, 4)


def _resize_ref(px, dw, dh, dx, dy, tw, th, src, sw, sh, cx0, cy0, cx1, cy1):
    """blit565_resize stated in Python: each target pixel inside the rect,
    the clip and the buffer takes the source pixel under its centre, in the
    kernel's 16.16 steps (moy_gfx_kernels.h)."""
    px = list(px)
    if tw <= 0 or th <= 0 or sw <= 0 or sh <= 0:
        return px
    sx = (sw << 16) // tw
    sy = (sh << 16) // th
    for ty in range(max(dy, cy0, 0), min(dy + th, cy1, dh)):
        row = ((ty - dy) * sy + (sy >> 1)) >> 16
        if row * sw + sw > len(src):
            continue
        for tx in range(max(dx, cx0, 0), min(dx + tw, cx1, dw)):
            col = ((tx - dx) * sx + (sx >> 1)) >> 16
            px[ty * dw + tx] = src[row * sw + col]
    return px


# (dx, dy, tw, th, sw, sh, clip): up, down, odd and even starts, a clip that
# cuts each side, origins off every edge -- what a card in the focus band
# meets as it slides through the band's clip.
_RESIZE_CASES = [
    (0, 0, 40, 24, 13, 9, None),
    (3, 1, 33, 31, 16, 16, None),
    (-7, -5, 50, 40, 16, 16, None),
    (1, 2, 12, 7, 31, 23, None),
    (2, 3, 20, 20, 20, 20, None),
    (5, 4, 25, 25, 20, 20, (6, 5, 27, 19)),
    (30, 20, 50, 50, 7, 5, None),
    (-60, 0, 61, 40, 9, 9, None),
    (0, -39, 64, 40, 9, 9, (1, 0, 63, 40)),
    (11, 0, 1, 40, 4, 4, None),
]


@pytest.mark.parametrize("case", _RESIZE_CASES)
def test_blit565_resize_matches_its_python_statement(case):
    dx, dy, tw, th, sw, sh, clip = case
    dw, dh = 64, 40
    cx0, cy0, cx1, cy1 = clip or (0, 0, dw, dh)
    src = [(i * 2654435761) & 0xFFFF for i in range(sw * sh)]
    before = [0x5A5A] * (dw * dh)
    buf = bytearray(struct.pack("<%dH" % len(before), *before))
    g.blit565_resize(buf, dw, dh, dx, dy, tw, th,
                     bytearray(struct.pack("<%dH" % len(src), *src)), sw, sh,
                     cx0, cy0, cx1, cy1)
    expect = _resize_ref(before, dw, dh, dx, dy, tw, th, src, sw, sh,
                         cx0, cy0, cx1, cy1)
    assert list(_px(buf)) == expect


def test_blit565_resize_at_one_to_one_is_a_copy():
    src = bytearray(struct.pack("<16H", *range(1, 17)))
    buf = _blank()
    g.blit565_resize(buf, W, H, 3, 2, 4, 4, src, 4, 4)
    ref = _blank()
    g.blit565(ref, W, H, 3, 2, src, 4, 4, -1)
    assert bytes(buf) == bytes(ref)


def test_scroll_rect_moves_pixels_and_leaves_the_vacated_span():
    buf = bytearray(struct.pack("<%dH" % (W * H), *range(W * H)))
    g.scroll_rect(buf, W, 0, 0, W, H, 2, 0)
    row0 = _px(buf)[:W]
    assert row0[2:] == tuple(range(W - 2))
    assert row0[:2] == (0, 1)          # untouched, per the device kernel


def _window_expect(before, src, src_w, src_h, sx, sy):
    """What blit_window must leave in a W x H destination: the source's
    pixels from (sx, sy) at the destination's OWN stride, for as many rows
    and columns as the source still has, and `before` everywhere else."""
    cw = min(W, src_w - sx)
    ch = min(H, src_h - sy)
    out = list(before)
    for y in range(ch):
        for x in range(cw):
            out[y * W + x] = src[(sy + y) * src_w + sx + x]
    return tuple(out)


def test_blit_window_keeps_the_screen_stride_when_the_source_runs_out():
    """A source narrower than the window past (sx, sy) copies its columns
    into each destination row at the destination's stride, and leaves the
    columns it has no pixels for untouched. The shape this pins sheared:
    the kernel narrowed the copy width and then stepped destination rows by
    it too, so row 1 landed at column `cw` of row 0 and the picture leaned.

    Every destination and source word is distinct, so a pixel from the
    wrong row or column cannot pass for the right one."""
    before = tuple(0x8000 | i for i in range(W * H))
    for src_w, src_h, sx, sy in ((6, 4, 0, 0),      # narrower AND shorter
                                 (32, 16, 20, 2),   # past the right edge
                                 (10, 20, 0, 3),    # narrower, taller
                                 (32, 5, 4, 0)):    # wider, shorter
        src = tuple(0x4000 | i for i in range(src_w * src_h))
        buf = bytearray(struct.pack("<%dH" % (W * H), *before))
        sbuf = bytearray(struct.pack("<%dH" % len(src), *src))
        g.blit_window(buf, W, H, sbuf, src_w, sx, sy)
        assert _px(buf) == _window_expect(before, src, src_w, src_h, sx, sy), \
            (src_w, src_h, sx, sy)


def test_the_layer_restore_takes_a_predicted_copy_only_when_nothing_moved():
    """The kernels' mg_lr_* (#54 Stage 2), driven with the NOW engine, whose
    copy lands as it starts: a kick paints the predicted window, a draw of the
    same layer at the same cam_y takes it, and an edited layer, a moved camera
    or a forgotten prediction copies again. The default engine refuses, which
    latches the restore synchronous: the branch a board takes when its DMA
    driver declines the copy."""
    W2, H2 = 4, 2
    layer = bytearray(W2 * 6 * 2)
    for i in range(len(layer)):
        layer[i] = (i * 13 + 1) & 0xFF
    row = W2 * 2

    def window(y):
        return bytes(layer[y * row:(y + H2) * row])

    lr = bytearray(g.LR_SIZE)
    screen = bytearray(W2 * H2 * 2)
    g.layer_engine(True)
    try:
        g.layer_init(lr, True)
        g.layer_blit(lr, screen, W2, H2, layer, W2, 6, 0, 1, False)
        assert bytes(screen) == window(1)
        assert g.layer_kick(lr, screen) is True       # predicted, and in flight
        screen[:] = b"\xee" * len(screen)            # poisoned after the kick
        g.layer_blit(lr, screen, W2, H2, layer, W2, 6, 0, 1, False)
        assert bytes(screen) == b"\xee" * len(screen), "the hit copied again"
        # Edited since the kick: copied.
        g.layer_kick(lr, screen)
        screen[:] = b"\xee" * len(screen)
        g.layer_blit(lr, screen, W2, H2, layer, W2, 6, 0, 1, True)
        assert bytes(screen) == window(1)
        # The camera moved: copied, from the new row.
        g.layer_kick(lr, screen)
        g.layer_blit(lr, screen, W2, H2, layer, W2, 6, 0, 3, False)
        assert bytes(screen) == window(3)
        # Forgotten: nothing in flight, nothing predicted.
        g.layer_drain(lr, True)
        assert g.layer_kick(lr, screen) is False
        assert g.layer_meter(lr)[1:] == (0, True)
    finally:
        g.layer_engine(False)
    # The refusing engine latches the restore synchronous at its first kick.
    g.layer_init(lr, True)
    g.layer_blit(lr, screen, W2, H2, layer, W2, 6, 0, 1, False)
    assert g.layer_kick(lr, screen) is False
    assert g.layer_meter(lr)[2] is False


DRIVER = r'''
import sys, struct, array
sys.path.insert(0, @MODULES@)
import moy_gfx

W, H, ARENA_ROWS = 16, 8, @ARENA_ROWS@
# `buf` is a SLICE: it reports H rows, the arena has ARENA_ROWS more, and the
# snapshot covers both -- so a capacity guard that fails to clamp is visible
# rather than a write nobody reads. See the host side for why.
arena = bytearray(W * (H + ARENA_ROWS) * 2)
for _i in range(W * H * 2, len(arena)):
    arena[_i] = (_i * 37 + 11) & 0xFF          # patterned canary; see _arena()
buf = memoryview(arena)[:W * H * 2]
src = bytearray(struct.pack("<16H", *range(1, 17)))

@FIXTURES@

def _shot():
    print("SHOT " + "".join("%04x" % v
          for v in struct.unpack("<%dH" % (W * (H + ARENA_ROWS)), bytes(arena))))

def fill(*a): moy_gfx.fill(*a); _shot()
def fill_start(*a): moy_gfx.fill_start(*a); _shot()
def fill_land(): moy_gfx.fill_land(); _shot()
def fill_rect(*a): moy_gfx.fill_rect(*a); _shot()
def backdrop(*a): moy_gfx.backdrop(*a); _shot()
def table(*a): moy_gfx.table(*a); _shot()
def spin(*a): moy_gfx.spin(*a); _shot()
def strokes(*a): moy_gfx.strokes(*a); _shot()
def spots(*a): moy_gfx.spots(*a); _shot()
def plane_take(*a): moy_gfx.plane_take(*a); _shot()
def fill_spans(*a): moy_gfx.fill_spans(*a); _shot()
def scroll_rect(*a): moy_gfx.scroll_rect(*a); _shot()
def shift_rect(*a): moy_gfx.shift_rect(*a); _shot()
def copy_block(*a): moy_gfx.copy_block(*a); _shot()
def blit_window(*a): moy_gfx.blit_window(*a); _shot()
def layer_init(*a): moy_gfx.layer_init(*a); _shot()
def layer_blit(*a): moy_gfx.layer_blit(*a); _shot()
def layer_kick(*a): moy_gfx.layer_kick(*a); _shot()
def layer_drain(*a): moy_gfx.layer_drain(*a); _shot()
def layer_meter(*a): moy_gfx.layer_meter(*a); _shot()
def blit565(*a): moy_gfx.blit565(*a); _shot()
def blit565_scale(*a): moy_gfx.blit565_scale(*a); _shot()
def blit565_resize(*a): moy_gfx.blit565_resize(*a); _shot()
def text(*a): moy_gfx.text(*a); _shot()
def ifill(*a): moy_gfx.ifill(*a); _shot()
def iline(*a): moy_gfx.iline(*a); _shot()
def icopy(*a): moy_gfx.icopy(*a); _shot()
def iflood(*a): moy_gfx.iflood(*a); _shot()
def blit_batch(*a): moy_gfx.blit_batch(*a); _shot()
def blit_map(*a): moy_gfx.blit_map(*a); _shot()
def path_fill(*a): moy_gfx.path_fill(*a); _shot()
def path_text(*a): moy_gfx.path_text(*a); _shot()
def splash(*a): moy_gfx.splash(*a); _shot()
def line(*a): moy_gfx.line(*a); _shot()
def circ(*a): moy_gfx.circ(*a); _shot()
def circb(*a): moy_gfx.circb(*a); _shot()
def tri(*a): moy_gfx.tri(*a); _shot()
def blit_indices(*a): moy_gfx.blit_indices(*a); _shot()
def blit_indices_scale(*a): moy_gfx.blit_indices_scale(*a); _shot()
def sspr(*a): moy_gfx.sspr(*a); _shot()
def image(*a): moy_gfx.image(*a); _shot()
def tline(*a): moy_gfx.tline(*a); _shot()
def shape(*a): moy_gfx.shape(*a); _shot()
def rrect(*a): moy_gfx.rrect(*a); _shot()
def shadow(*a): moy_gfx.shadow(*a); _shot()
def cover(*a): moy_gfx.cover(*a); _shot()
def face(*a): moy_gfx.face(*a); _shot()
def tint(*a): moy_gfx.tint(*a); _shot()

@OPS@
'''


def test_matches_the_native_moy_gfx(tmp_path):
    """THE test in this file: the same ops, the real kernel, byte-for-byte.

    Everything else here proves the host shim is self-consistent. This proves
    it is the SAME compositor device_canvas gets on a board -- which is the
    entire premise of running that class on the host.

    It is also the only thing in `make test` that compares two independently
    COMPILED rasters, which is why its absence is loud (`_require_unix_mp`) and
    why `make unix-micropython` exists to produce the binary it needs.
    """
    exe = _require_unix_mp()
    src_body = DRIVER.replace("@MODULES@", repr(str(DEVICE)))
    src_body = src_body.replace("@ARENA_ROWS@", str(ARENA_ROWS))
    src_body = src_body.replace("@FIXTURES@", FIXTURES.strip())
    src_body = src_body.replace("@OPS@", OPS.strip())
    script = tmp_path / "driver.py"
    script.write_text(src_body)
    out = subprocess.run([exe, str(script)],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    device = [l[5:] for l in out.stdout.splitlines() if l.startswith("SHOT ")]

    arena, buf = _arena()
    src = bytearray(struct.pack("<16H", *range(1, 17)))
    host = _run_ops(g, arena, buf, src)

    ops = _op_lines(OPS)
    assert len(device) == len(ops), (
        "the device driver produced %d snapshots for %d ops -- the two sides "
        "are not running the same script" % (len(device), len(ops)))
    assert len(host) == len(device)
    for i, (h, d) in enumerate(zip(host, device)):
        assert h == d, (
            "host gfx binding diverged from the native moy_gfx at op %d:\n"
            "  op    : %s\n  host  : %s\n  device: %s" % (i, ops[i], h, d))


# sheet_hex's grammar (mg_sheet_hex): (w, h, the pixels before, text, clear,
# the pixels after, the rows read).
_SHEET_HEX = [
    (4, 2, [0] * 8, "0123\n4567", 0, [0, 1, 2, 3, 4, 5, 6, 7], 2),
    (2, 2, [0] * 4, "fF", 0, [15, 15, 0, 0], 1),
    (2, 2, [0] * 4, "\n  12 \r\n\n\t34\n", 0, [1, 2, 3, 4], 2),
    (2, 1, [0] * 2, "12345", 0, [1, 2], 1),
    (2, 2, [0] * 4, "11\n22\n33", 0, [1, 1, 2, 2], 2),
    (3, 1, [9] * 3, "1x3", 0, [1, 9, 3], 1),
    (3, 1, [9] * 3, "1 3", 0, [1, 9, 3], 1),
    (4, 1, [9] * 4, ".a.g", 16, [16, 10, 16, 0], 1),
    (3, 1, [9] * 3, ". a", 16, [9, 9, 10], 1),
    (2, 1, [9] * 2, "", 0, [9, 9], 0),
]


def test_a_sheet_decodes_its_moygfx_text_by_one_grammar(tmp_path):
    """A sheet's .moygfx text decoded in C, the same in both compilations:
    digits are pixels, a blank line is skipped, a short blob fills the top
    rows, and anything but a digit leaves its pixel, but on a dotted row."""
    for w, h, before, text, clear, after, rows in _SHEET_HEX:
        pix = bytearray(before)
        assert g.sheet_hex(pix, w, h, text, clear) == rows, text
        assert list(pix) == after, text
    exe = _require_unix_mp()
    script = tmp_path / "sheet_hex.py"
    script.write_text("import moy_gfx\n"
                      "for w, h, before, text, clear, after, rows in %r:\n"
                      "    pix = bytearray(before)\n"
                      "    n = moy_gfx.sheet_hex(pix, w, h, text, clear)\n"
                      "    print(n == rows and list(pix) == after)\n" % (_SHEET_HEX,))
    out = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    assert out.stdout.split() == ["True"] * len(_SHEET_HEX), out.stdout


# map_hex's grammar (mg_map_head, mg_map_hex): (text, the default size, the
# size and cells it reads).
_MAP_HEX = [
    ("2 2\n0102\n0304", 20, 15, 2, 2, [1, 2, 3, 4]),
    ("\n  3 1 \n\nff0a", 20, 15, 3, 1, [255, 10, 0]),
    ("0102", 2, 1, 2, 1, [1, 2]),
    ("x y\n0102", 2, 2, 2, 2, [0, 0, 1, 2]),
    ("2 2\nzz05\n0", 0, 0, 2, 2, [0, 5, 0, 0]),
    ("", 1, 1, 1, 1, [0]),
]


def test_a_map_decodes_its_moymap_text_by_one_grammar(tmp_path):
    """A map's map.moymap text decoded in C, the same in both compilations:
    a `w h` head sizes it (else the default does), and each row's pairs of
    digits are its cells, a pair that is not two digits leaving its cell."""
    for text, dw, dh, w, h, cells in _MAP_HEX:
        got = g.map_hex(text, dw, dh)
        assert (got[0], got[1], list(got[2])) == (w, h, cells), text
    exe = _require_unix_mp()
    script = tmp_path / "map_hex.py"
    script.write_text("import moy_gfx\n"
                      "for text, dw, dh, w, h, cells in %r:\n"
                      "    got = moy_gfx.map_hex(text, dw, dh)\n"
                      "    print((got[0], got[1], list(got[2])) == (w, h, cells))\n"
                      % (_MAP_HEX,))
    out = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    assert out.stdout.split() == ["True"] * len(_MAP_HEX), out.stdout
