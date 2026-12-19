#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   Unlowerable              an op the cart's verbs cannot draw as the film does
#   -- the lowering          scene ops as the cart's verbs
#   lower                    every shot's draw lists in the cart's verbs
#   -- what the cart paints  each draw list painted once, only where the picture changed
#   paints                   a shot's draw lists as the cart paints them
#   area                     the pixels an op draws
#   -- the atlases           the images the draw lists show, packed
#   pack                     pieces packed into atlases of one size
#   -- the cart              the files of the cart
#   build                    the cart for a converted scene: main.lua (PLAYER) and its files
#   report                   a build's numbers, printed
#   main                     the command line
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Nikola Jovicic
"""Moybyte Island as a live-drawn Lua cart: tools/island_convert.py's scene
lowered to the cart's verbs, its images packed into atlases, its timeline a
file the cart reads a shot at a time.

    python3 tools/island_convert.py /tmp/island --cart system_carts/moybyte.moybyte_island.moy
    python3 tools/island_convert.py /tmp/island --shot shot06 --cart /tmp/island.moy    # some shots
    python3 tools/island_cart.py /tmp/island /tmp/island.moy        # from a converted folder

The official cart (CART: an official cart no store is seeded with, which Get
Carts installs) is this build of the whole film, committed as built: the
release publishes the folder as it is, and tests/test_island_cart.py fails
when the build no longer writes it byte for byte (it needs node, as the
converter does). Rebuilding it means VERSION up by one.

The cart (`build`) holds:

  manifest.json      a Lua game cart, its rate RATE: it ticks and draws as
                     often as the console can, each tick on the clock
  main.lua           PLAYER: generic, with its tables filled in: the atlases,
                     the shots (each one's place in film.bin), the atlases'
                     need (the frames each shot draws one first and last) and
                     the sound's cues; nothing in it is written per shot
  film.bin           per shot (_segment): its head (each draw list's hold, in
                     frames at the film's fps, and its bytes), then its draw
                     lists as the cart paints them (`paints`), each op a code
                     and its fields (FORMAT), each list packed against the
                     shot's lists before it (`_Packer`: literals and copies, which
                     the cart joins with string.sub and table.concat as it
                     reads the list ahead of its frame)
  images.moypak      the atlases, each a .moyimg in the cart's image pack
                     (runtime/carts/moyimg.py's pack_images), so the cart is
                     a few files: the part of every image the draw lists show
                     (`_pieces_of`, a piece taller than an atlas cut into
                     bands, `_bands`), packed once, each piece with the others
                     the same shots draw (one shot's alone with those it draws
                     first in the same BUCKET seconds), into atlases of
                     ATLAS_PX pixels, index 64 the key (past the palette, so
                     sspr draws nothing there)
  sounds.json        the film's sound, tools/island_sound.py's bank, and the
  chime.pcm          boot chime's clip
  cover.png          COVER, where that file exists

A copy without its film.bin (one cut short on its way) shows that the film
did not reach it, and plays nothing. A page a Zero serves has it: the sync
carries a cart's `*.bin` data and its image pack (runtime/carts/moy_sync.py).

The lowering (`lower`) turns every scene op into one of the cart's: cls, rect
(and its fillp pattern), rectb, line, circ (and its pattern), and sspr from an
atlas; an image through a colour table is drawn from a copy of it through the
table. A `surf` (a surface carried onto the frame, scaled, mirrored, keyed)
becomes the ops that drew that surface in the frame, each mapped through the
carry: an image enlarged (and mirrored) by sspr; a rect, a clear or an
axis-aligned line as a scaled rect; anything else (a diagonal line, a circle,
a pattern) rasterized at the surface's resolution into an image and enlarged
like one. An unkeyed carry is lowered only where the frame redrew the carried
rect whole before it, a keyed one where the frame cleared the surface to its
key and drew nothing in it. A circle outline is never circb, which is a
different midpoint circle from the film's: up to RING wide it is an image,
wider it is the lines whose Bresenham walks draw its pixels (runs of rects on
a carried surface). An fx, a tint and an op the scene marks `accept` for a
look not in ACCEPTED have no lowering: a shot holding one is left out, and
`build` says which op.

The cart paints the film into a layer, its picture, and each draw copies the
picture to the screen: a draw list is painted once, as the film comes to it.
The first of a shot is painted whole; each other only inside the rects where
its picture differs from the one before (`_diff`, `_changed`). Either way an
op is painted only where it shows a pixel (one the ops after it leave), so an
op drawn over whole is not painted and a keyed frame round the screen is
painted as its sides (`_draws`, `_pieces`). Where most of a change is a bake
insert's frame (island_convert's TREATMENT) showing or going, the changed
pixels themselves are painted, as images of their own (`_patch`): an insert
is the picture of its first frame and then only the pixels that change.

The film follows the console's clock: a tick shows the frame time() has
reached, painting every list it passed (a late tick drops frames, never
slows the film), and fires the sound cues the film has reached.

A Lua run's decoded images are a cache under a budget (1 MB on the T-Deck,
native/moycore/moycore_lua.c): a decode gives back the pixels of the images
drawn least recently. So the cart streams its atlases: in the ticks that
paint nothing it decodes, one a tick, each atlas some frame draws within
HORIZON seconds, while those still to be drawn hold under LIVE_PX (within SOON
whatever they hold), drawing a pixel of every one still to be drawn first so
the decode gives back only pixels no frame ahead draws; and in the same ticks
it unpacks the draw lists of the shot on screen it has not yet, then reads the
next shot's head and its draw lists, one a tick (a list still packed when its
frame comes is unpacked by the tick that paints it, never all at the cut).
Every atlas is
ATLAS_W by ATLAS_PX: what one tick decodes, and one size whose decoded bytes
(w * h + 1) are a size class's lower bound in ESP-IDF's heap (TLSF), whose
good fit rounds a request up past its own class: a block of any other size
could never take the bytes a decode gave back, and each decode would split a
larger block until PSRAM's largest was under an atlas (it was, within one
loop, at 49,153 bytes).

The cart's own clock is in pmem, written as each loop ends (a board saves a
cart's pmem every 10 s while it moves, and a frame that reads the store
during the save waits for it: one save a loop): cell 0 the loops played, cell
1 the shot on screen (1-based), cell 2 the film frame shown (written by each
draw, with the config's frame_cell set), cells 3-5 the sound cues fired,
the worst one's lateness (ms) and those skipped, LATE_MS late or more; and per
shot k the STATS cells from STATS * k, of its last whole pass: the frames
drawn, the sum and worst of their draw ms (the picture's copy and the work
since the draw before: painting, the cut, the stream), the sum and worst of
the period between draws, its cut's ms, the worst atlas decode and the worst
read in its stream, how late (ms) its cut came on the clock, the pictures it
painted and never showed (a tick that paints lists a draw never showed), its
worst sound cue's lateness, and the atlases it decoded only in the tick whose
frame draws them (the stream behind the film).
"""

import argparse
import array
import binascii
import bisect
import hashlib
import itertools
import json
import os
import shutil
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from runtime.moyimg import PACK_FILE, pack_images  # noqa: E402
from tools import island_convert, island_sound  # noqa: E402

KEY = island_convert.KEY
RATE = "free"                   # the manifest's fps: the film follows time(), so a tick a display frame
ATLAS_W = (381,)                # every atlas's width and rows: what one tick decodes (~25 ms on the T-Deck),
ATLAS_PX = 381 * 129            # one size whose decoded bytes (and the run's one more) are 48 KiB, a class
SIZES = (ATLAS_PX,)             # boundary of the allocator, so a decode takes the bytes a decode gave back
CART_ID = "moybyte.moybyte_island"
TITLE = "Moybyte Island"
VERSION = 9                     # the manifest's: up by one with every change to the cart this builds
API = 7                         # the console API level it needs: sfx's offset and length (moy_store_base.API_LEVEL)
COVER = os.path.join(ROOT, "docs", "design", "moy_island_look", "cover.png")   # the cart's, where it exists
CART = os.path.join(ROOT, "system_carts", CART_ID + ".moy")     # the official cart, this build of the whole film
RING = 32                       # a circle outline wider than this draws as runs of rects, not an image
CELLS = (8, 16, 32, 64)         # where two pictures differ is painted again in cells of one of these sizes
PIECE = 16                      # an op shows its pixels through clips of PIECE-px cells merged into rectangles...
DRAW_PX = 800                   # ...where each more draw saves at least this many pixels drawn
PATCH = 16                      # a bake's changed pixels are images of PATCH-px cells merged into rectangles
SPLIT = 0.75                    # an atlas holds an image's shown boxes apart when they cover under this of their box
# The scene's ops drawn unlike the film on purpose (`accept`) that the cart plays: the screen glass's overlay
# (the owner's, 2026-12-08) and Shot 05's dither following the art under its shake (SCREEN_DITHER's default).
ACCEPTED = ("glass", "dither")
STATS = 12                      # pmem cells a shot: shot k's are STATS*k .. STATS*k+11
AHEAD_MS = 4                    # a tick makes the film ahead ready until it has spent this (one step at least
                                # in a tick that painted nothing)
STARVE_MS = 100                 # ...and one step in a tick that painted past it, when the last was this long ago
HORIZON = 2.5                   # ...which is the atlases drawn within this many seconds and the next shot's lists,
LIVE_PX = 700000                # ...while the atlases still to be drawn hold under this many pixels (the run's
                                # decoded images are a cache of 1 MB on the T-Deck)
SOON = 0.25                     # ...or within this many seconds whatever they hold
LATE_MS = 250                   # a sound cue this late is skipped (the film was held up)
BUCKET = 1                      # an atlas holds pieces one shot draws first within this many seconds of each other

# The lowering's ops.
CLS, RECT, RECTB, LINE, CIRC, SPR = 1, 2, 3, 4, 5, 6
# The ops as film.bin stores them (_segment): a code, then its fields as string.unpack reads them. A rect
# with a fill pattern is K_RECTP; an sspr drawn 1:1 is K_SPR, enlarged K_SSPR, each mirrored one more. A code
# with K_CLIP is followed by the clip the op and those after it draw through (CLIP: x, y, w, h), one with
# K_NOCLIP draws with none, and a list starts with none.
K_CLS, K_RECT, K_RECTP, K_RECTB, K_LINE, K_CIRC, K_SPR, K_SSPR = 1, 2, 3, 4, 5, 6, 7, 9
K_CLIP, K_NOCLIP = 0x80, 0x40
CLIP = "<HBHB"
FORMAT = {K_CLS: "<B", K_RECT: "<hBhBB", K_RECTP: "<hBhBBH", K_RECTB: "<hBhBB", K_LINE: "<hhhhB",
          K_CIRC: "<hBBBH", K_SPR: "<BhhHBhh", K_SPR + 1: "<BhhHBhh", K_SSPR: "<BhhHBhhHH",
          K_SSPR + 1: "<BhhHBhhHH"}
LZ_MIN = 6                      # a draw list copies runs of at least this many bytes of the shot's lists before it,
LZ_TRIES = 16                   # ...the longest of the last this many places the run's first bytes were seen
READ = 8192                     # the cart reads film.bin this many bytes at a time (a list's at least)
ZOPFLI_ITERATIONS = 5           # an atlas's deflate: past this, a few bytes more for seconds more each


class Unlowerable(Exception):
    """An op the cart's verbs cannot draw as the film does."""


# -- the lowering --------------------------------------------------------------------

class _Shapes:
    """Images rasterized from shape ops by the replay, deduplicated by their pixels."""

    def __init__(self, rp):
        self.rp, self.images, self._seen = rp, {}, {}

    def image(self, o, dims):
        """(image id, x, y, w, h) of the op o's pixels drawn on a surface of `dims`, None for none."""
        k = json.dumps([o, dims], sort_keys=True)
        if k in self._seen:
            return self._seen[k]
        rp = island_convert.Replay.__new__(island_convert.Replay)
        rp.dims, rp.images, rp.pals, rp._runs, rp.clip = {0: dims}, self.rp.images, self.rp.pals, {}, None
        rp.start()
        W, H = dims
        rp.surf[0][:] = bytes([KEY]) * (W * H)
        rp.op(dict(o, s=0))
        buf = rp.surf[0]
        rows = [y for y in range(H) if buf[y * W:(y + 1) * W].count(KEY) < W]
        if not rows:
            self._seen[k] = None
            return None
        y0, y1 = rows[0], rows[-1] + 1
        cols = [x for x in range(W) if any(buf[y * W + x] != KEY for y in range(y0, y1))]
        x0, x1 = cols[0], cols[-1] + 1
        data = b"".join(bytes(buf[y * W + x0:y * W + x1]) for y in range(y0, y1))
        iid = "shape~" + hashlib.sha1(data + struct.pack("<2H", x1 - x0, y1 - y0)).hexdigest()[:12]
        self.images[iid] = (x1 - x0, y1 - y0, data)
        self.rp.images[iid] = self.images[iid]
        self._seen[k] = (iid, x0, y0, x1 - x0, y1 - y0)
        return self._seen[k]


    def paled(self, iid, pal):
        """The id of the image iid with each pixel through the colour table pal, made on first use."""
        out = "%s~pal~%s" % (iid, pal)
        if out not in self.rp.images:
            w, h, data = self.rp.images[iid]
            tab = self.rp.pals[pal]
            self.images[out] = (w, h, bytes(c if c == KEY else tab[c] for c in data))
            self.rp.images[out] = self.images[out]
        return out


def _meet(a, b):
    """The intersection of clips [x0, y0, x1, y1) a and b (either None: no clip)."""
    if a is None:
        return b
    if b is None:
        return a
    return [max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])]


def _spr(img, src, x, y, sc, flip, clip):
    return {"op": SPR, "img": img, "src": list(src), "x": x, "y": y, "w": src[2] * sc, "h": src[3] * sc,
            "flip": flip, "clip": clip}


def _covered(ops, src, rect, dims, shapes):
    """Whether the ops on surface `src` redraw its `rect` whole (each pixel written)."""
    rp = island_convert.Replay.__new__(island_convert.Replay)
    rp.dims, rp.images, rp.pals, rp._runs, rp.clip = dict(shapes.rp.dims), shapes.rp.images, shapes.rp.pals, {}, None
    rp.start()
    W, _H = dims
    rp.surf[src][:] = b"\xff" * len(rp.surf[src])
    for o in ops:
        rp.op(o)
    rx, ry, rw, rh = rect
    return all(0xFF not in rp.surf[src][(ry + j) * W + rx:(ry + j) * W + rx + rw] for j in range(rh))


def _carry(o, m, dims, shapes):
    """The cart ops drawing the surface op o through the carry m (x, y, sc, flip, key, rx, ry, rw, the dest
    clip): its pixel (u, v) lands in the sc x sc block at (x + (u - rx) * sc, y + (v - ry) * sc), mirrored
    within the carried rect's rw columns when flip; a clear to the key draws nothing."""
    X, Y, sc, flip, key, rx, ry, rw, D = m

    def span(u0, u1):
        """(x, w) on the screen of the surface's columns [u0, u1)."""
        return (X + (rx + rw - u1) * sc if flip else X + (u0 - rx) * sc), (u1 - u0) * sc

    def my(v):
        return Y + (v - ry) * sc

    def box(x, y, w, h, c, clip):
        sx, sw = span(x, x + w)
        return {"op": RECT, "x": sx, "y": my(y), "w": sw, "h": h * sc, "c": c, "pat": 0, "clip": clip}
    clip = D
    if "clip" in o:
        cx, cw = span(o["clip"][0], o["clip"][2])
        clip = _meet(D, [cx, my(o["clip"][1]), cx + cw, my(o["clip"][3])])
    kind = o["op"]
    if kind == "clear":
        return [] if o["c"] == key else [
            {"op": RECT, "x": D[0], "y": D[1], "w": D[2] - D[0], "h": D[3] - D[1], "c": o["c"], "pat": 0, "clip": None}]
    if kind == "img":
        img = shapes.paled(o["img"], o["pal"]) if o.get("pal") else o["img"]
        iw, ih = shapes.rp.images[img][:2]
        src = o.get("src") or [0, 0, iw, ih]
        x, _w = span(o["x"], o["x"] + src[2] * o["sc"])
        return [_spr(img, src, x, my(o["y"]), o["sc"] * sc, o["flip"] ^ flip, clip)]
    if kind == "rect" and "pat" not in o:
        x, y, w, h = o["x"], o["y"], o["w"], o["h"]
        boxes = [(x, y, w, h)] if o["fill"] else [(x, y, w, 1), (x, y + h - 1, w, 1), (x, y, 1, h), (x + w - 1, y, 1, h)]
        return [box(x, y, w, h, o["c"], clip) for x, y, w, h in boxes if w > 0 and h > 0]
    if kind == "line" and (o["x0"] == o["x1"] or o["y0"] == o["y1"]):
        x, y = min(o["x0"], o["x1"]), min(o["y0"], o["y1"])
        return [box(x, y, abs(o["x1"] - o["x0"]) + 1, abs(o["y1"] - o["y0"]) + 1, o["c"], clip)]
    if kind == "circle" and not o["fill"] and 2 * o["r"] + 1 > RING:
        return [box(x, y, w, h, o["c"], D) for x, y, w, h in _ring(o, dims)]
    if kind in ("rect", "line", "circle"):
        got = shapes.image(o, dims)
        if got is None:
            return []
        iid, x, y, w, h = got
        return [_spr(iid, (0, 0, w, h), span(x, x + w)[0], my(y), sc, flip, D)]
    raise Unlowerable("%s on a carried surface" % kind)


def _plain(o, shapes, dims):
    """The cart ops drawing the frame's own op o."""
    kind, clip = o["op"], o.get("clip")
    if kind == "clear":
        return [{"op": CLS, "c": o["c"], "clip": None}]
    if kind == "img":
        img = shapes.paled(o["img"], o["pal"]) if o.get("pal") else o["img"]
        iw, ih = shapes.rp.images[img][:2]
        return [_spr(img, o.get("src") or [0, 0, iw, ih], o["x"], o["y"], o["sc"], o["flip"], clip)]
    if kind == "rect":
        return [{"op": RECT if o["fill"] else RECTB, "x": o["x"], "y": o["y"], "w": o["w"], "h": o["h"], "c": o["c"],
                 "pat": o.get("pat", 0), "clip": clip}] if o["fill"] or "pat" not in o else _as_image(o, shapes, dims)
    if kind == "line":
        return [{"op": LINE, "x0": o["x0"], "y0": o["y0"], "x1": o["x1"], "y1": o["y1"], "c": o["c"], "clip": clip}]
    if kind == "circle" and o["fill"]:
        return [{"op": CIRC, "cx": o["cx"], "cy": o["cy"], "r": o["r"], "c": o["c"], "pat": o.get("pat", 0), "clip": clip}]
    if kind == "circle" and 2 * o["r"] + 1 > RING:
        return [{"op": LINE, "x0": a[0], "y0": a[1], "x1": b[0], "y1": b[1], "c": o["c"], "clip": clip}
                for a, b in _arcs(o, dims)]
    if kind == "circle":
        return _as_image(o, shapes, dims)
    raise Unlowerable({"fx": "an effect the scene leaves undrawn",
                       "tint": "a tint (each pixel under a mask mapped through a table)"}.get(kind, kind))


def _ring(o, dims):
    """[(x, y, w, h)] runs covering the visible pixels of the circle outline o on a surface of `dims`:
    vertical where the outline is steeper than 45 degrees, horizontal elsewhere."""
    W, H = dims
    c = _meet(o.get("clip"), [0, 0, W, H])
    cx, cy = o["cx"], o["cy"]
    side, top = {}, {}
    for x, y in set(island_convert._circle(cx, cy, o["r"])):
        if c[0] <= x < c[2] and c[1] <= y < c[3]:
            if abs(x - cx) >= abs(y - cy):
                side.setdefault(x, []).append(y)
            else:
                top.setdefault(y, []).append(x)
    out = []
    for line, vertical in ((side, True), (top, False)):
        for a, bs in sorted(line.items()):
            bs.sort()
            start = prev = bs[0]
            for b in bs[1:] + [None]:
                if b is not None and b == prev + 1:
                    prev = b
                    continue
                out.append((a, start, 1, prev + 1 - start) if vertical else (start, a, prev + 1 - start, 1))
                if b is not None:
                    start = prev = b
    return out


def _octants(cx, cy, r):
    """The film's outline circle (island_convert._circle) as its eight arcs, each its pixels in order."""
    x, y, d, seq = r, 0, 1 - r, []
    while x >= y:
        seq.append((x, y))
        y += 1
        if d < 0:
            d += 2 * y + 1
        else:
            x -= 1
            d += 2 * (y - x) + 1
    turns = ((1, 0, 0, 1), (0, 1, 1, 0), (0, -1, 1, 0), (-1, 0, 0, 1),
             (-1, 0, 0, -1), (0, -1, -1, 0), (0, 1, -1, 0), (1, 0, 0, -1))
    return [[(cx + a * x + b * y, cy + c * x + e * y) for x, y in seq] for a, b, c, e in turns]


def _arcs(o, dims):
    """[(from, to)] lines (Bresenham, both ends drawn: libmoy's line) whose pixels are the circle outline
    o's, each arc cut greedily into the longest pieces a line draws exactly; a piece with no pixel
    inside the clip and the surface is dropped."""
    W, H = dims
    c = _meet(o.get("clip"), [0, 0, W, H])
    out = []
    for pts in _octants(o["cx"], o["cy"], o["r"]):
        i = 0
        while i < len(pts):
            j, best = i, (pts[i], pts[i])
            while j + 1 < len(pts):
                want = set(pts[i:j + 2])
                if set(island_convert._line(*pts[i], *pts[j + 1])) == want:
                    best = (pts[i], pts[j + 1])
                elif set(island_convert._line(*pts[j + 1], *pts[i])) == want:
                    best = (pts[j + 1], pts[i])
                else:
                    break
                j += 1
            if any(c[0] <= x < c[2] and c[1] <= y < c[3] for x, y in pts[i:j + 1]):
                out.append(best)
            i = j + 1
    return out


def _as_image(o, shapes, dims):
    got = shapes.image(o, dims)
    if got is None:
        return []
    iid, x, y, w, h = got
    return [_spr(iid, (0, 0, w, h), x, y, 1, 0, None)]


def lower(doc, rp):
    """({shot id: [(hold, [cart op])]}, {shot id: why it is left out}, {image id: (w, h, data)} the
    shapes added) of the scene `doc` whose images the Replay rp holds."""
    shapes = _Shapes(rp)
    dims = {s["id"]: (s["w"], s["h"]) for s in doc["surfaces"]}
    W, H = dims[0]
    shots, out = {}, {}
    for shot in doc["shots"]:
        try:
            frames = []
            for entry in shot["frames"]:
                ops, got = entry["ops"], []
                for i, o in enumerate(ops):
                    if o.get("accept") and o["accept"] not in ACCEPTED:
                        raise Unlowerable("an op drawn unlike the film (accept: %s)" % o["accept"])
                    if o["op"] == "surf":
                        src = [p for p in ops[:i] if p["s"] == o["src"]]
                        if o["key"] >= 0:
                            if not src or src[0]["op"] != "clear" or src[0]["c"] != o["key"] \
                                    or any(p.get("c") == o["key"] for p in src[1:]):
                                raise Unlowerable("a keyed carry of a surface not cleared to its key")
                        elif not _covered(src, o["src"], o["rect"], dims[o["src"]], shapes):
                            raise Unlowerable("a carry of a surface the frame did not redraw whole")
                        rx, ry, rw, rh = o["rect"]
                        D = _meet([o["x"], o["y"], o["x"] + rw * o["sc"], o["y"] + rh * o["sc"]], [0, 0, W, H])
                        m = (o["x"], o["y"], o["sc"], o["flip"], o["key"], rx, ry, rw, D)
                        for p in src:
                            got += _carry(p, m, dims[o["src"]], shapes)
                    elif o["s"] == 0:
                        got += _plain(o, shapes, dims[0])
                frames.append((entry["hold"], got))
            shots[shot["id"]] = frames
        except Unlowerable as exc:
            out[shot["id"]] = str(exc)
    return shots, out, shapes.images


# -- what the cart paints ------------------------------------------------------------

def _scene_op(o):
    """The scene op (island_convert's, on surface 0) drawing the pixels of the cart op o."""
    op = o["op"]
    if op == CLS:
        return {"op": "clear", "s": 0, "c": o["c"]}
    if op == SPR:
        out = {"op": "img", "s": 0, "img": o["img"], "src": o["src"], "x": o["x"], "y": o["y"],
               "sc": o["w"] // o["src"][2], "flip": o["flip"]}
    elif op in (RECT, RECTB):
        out = {"op": "rect", "s": 0, "x": o["x"], "y": o["y"], "w": o["w"], "h": o["h"], "c": o["c"], "fill": int(op == RECT)}
        if op == RECT and o["pat"]:
            out["pat"] = o["pat"]
    elif op == LINE:
        out = {"op": "line", "s": 0, "x0": o["x0"], "y0": o["y0"], "x1": o["x1"], "y1": o["y1"], "c": o["c"]}
    else:
        out = {"op": "circle", "s": 0, "cx": o["cx"], "cy": o["cy"], "r": o["r"], "c": o["c"], "fill": 1}
        if o["pat"]:
            out["pat"] = o["pat"]
    if o.get("clip") is not None:
        out["clip"] = o["clip"]
    return out


class _Paint(island_convert.Replay):
    """The screen a list of cart ops paints, with each pixel's last writer."""

    def __init__(self, rp, dims):
        self.dims, self.images, self.pals, self._runs, self.clip = {0: dims}, rp.images, rp.pals, {}, None
        self.who = 0

    def _put(self, s, runs, taint=None):
        super()._put(s, runs, self.who)

    def paint(self, ops):
        """(the pixels, [per pixel the index + 1 of the op that wrote it last, 0 none]) of the ops."""
        self.start()
        n = len(self.surf[0])
        for k, o in enumerate(ops):
            self.who = k + 1
            self.op(_scene_op(o))
            if o["op"] == CLS:
                self.taint[0][:] = [k + 1] * n
        return bytes(self.surf[0]), self.taint[0]


def _shows(who, W, H):
    """{op index: [(y, x0, x1)]}: the runs of pixels each op is the last to write."""
    out = {}
    for y in range(H):
        x = 0
        for k, g in itertools.groupby(who[y * W:(y + 1) * W]):
            n = sum(1 for _ in g)
            if k:
                out.setdefault(k - 1, []).append((y, x, x + n))
            x += n
    return out


def _cell_rects(cells):
    """[(cx0, cy0, cx1, cy1)] rectangles of cells covering the set `cells` {(cx, cy)} once each: greedily,
    from the top left, each as wide as its first row runs and then as tall as that width stays whole."""
    left, out = set(cells), []
    for cy, cx in sorted((cy, cx) for cx, cy in cells):
        if (cx, cy) not in left:
            continue
        x1 = cx + 1
        while (x1, cy) in left:
            x1 += 1
        y1 = cy + 1
        while all((x, y1) in left for x in range(cx, x1)):
            y1 += 1
        for y in range(cy, y1):
            for x in range(cx, x1):
                left.discard((x, y))
        out.append((cx, cy, x1, y1))
    return out


def _bbox(runs):
    return [min(r[1] for r in runs), min(r[0] for r in runs), max(r[2] for r in runs), max(r[0] for r in runs) + 1]


def _pieces(runs, R, cell=PIECE):
    """Clips [x0, y0, x1, y1) covering the runs [(y, x0, x1)] inside the rect R: their box, or the boxes of
    their `cell`-px cells merged into rectangles where those save DRAW_PX a draw."""
    inside = [(y, max(a, R[0]), min(b, R[2])) for y, a, b in runs if R[1] <= y < R[3] and a < R[2] and b > R[0]]
    if not inside:
        return []
    box = _bbox(inside)
    cells = {}
    for y, a, b in inside:
        for cx in range(a // cell, (b - 1) // cell + 1):
            cells.setdefault((cx, y // cell), []).append((y, max(a, cx * cell), min(b, (cx + 1) * cell)))
    if len(cells) < 2:
        return [box]
    parts = []
    for cx0, cy0, cx1, cy1 in _cell_rects(cells):
        parts.append(_bbox([r for cx in range(cx0, cx1) for cy in range(cy0, cy1) for r in cells.get((cx, cy), ())]))
    area = sum((p[2] - p[0]) * (p[3] - p[1]) for p in parts) + DRAW_PX * (len(parts) - 1)
    return parts if area < (box[2] - box[0]) * (box[3] - box[1]) else [box]


def _clipped(o, p):
    """The op o drawing only inside the clip p, which holds pixels it draws: a clear or a rect as the rect p."""
    if o["op"] in (CLS, RECT):
        return {"op": RECT, "x": p[0], "y": p[1], "w": p[2] - p[0], "h": p[3] - p[1], "c": o["c"],
                "pat": o.get("pat", 0), "clip": None}
    return dict(o, clip=list(p))


def _draws(ops, shows, regions):
    """The ops redrawing the picture of `ops` inside each of the rects `regions`: per region, every op that
    shows a pixel in it, in order, clipped to where it shows there."""
    return [_clipped(ops[k], p) for R in regions for k in sorted(shows) for p in _pieces(shows[k], R)]


def _diff(a, b, W, H):
    """[(y, x0, x1)]: the runs of pixels where the pictures a and b differ."""
    out = []
    for y in range(H):
        ra, rb = a[y * W:(y + 1) * W], b[y * W:(y + 1) * W]
        if ra == rb:
            continue
        x = 0
        while x < W:
            if ra[x] == rb[x]:
                x += 1
                continue
            x0 = x
            while x < W and ra[x] != rb[x]:
                x += 1
            out.append((y, x0, x))
    return out


def _changed(runs, W, H, cell):
    """Rects [x0, y0, x1, y1) covering the runs [(y, x0, x1)]: their `cell`-px cells, each touching set as
    its box, or as rectangles of its cells where the box would be more than twice them."""
    cells = {(x // cell, y // cell) for y, a, b in runs for x in range(a // cell * cell, b, cell)}
    out, seen = [], set()
    for c in sorted(cells):
        if c in seen:
            continue
        group, todo = [], [c]
        seen.add(c)
        while todo:
            cx, cy = todo.pop()
            group.append((cx, cy))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    n = (cx + dx, cy + dy)
                    if n in cells and n not in seen:
                        seen.add(n)
                        todo.append(n)
        xs, ys = [g[0] for g in group], [g[1] for g in group]
        box = (min(xs), min(ys), max(xs) + 1, max(ys) + 1)
        rects = [box] if (box[2] - box[0]) * (box[3] - box[1]) <= 2 * len(group) else _cell_rects(group)
        out += [[x0 * cell, y0 * cell, min(W, x1 * cell), min(H, y1 * cell)] for x0, y0, x1, y1 in rects]
    return out


def _patch(pic, W, p, runs, images):
    """The sspr of the picture pic's pixels on the runs inside the clip p, keyed elsewhere: an image made
    into `images` on first use."""
    x0, y0, x1, y1 = p
    w, h = x1 - x0, y1 - y0
    data = bytearray([KEY]) * (w * h)
    for y, a, b in runs:
        if y0 <= y < y1 and a < x1 and b > x0:
            a, b = max(a, x0), min(b, x1)
            data[(y - y0) * w + a - x0:(y - y0) * w + b - x0] = pic[y * W + a:y * W + b]
    iid = "patch~" + hashlib.sha1(bytes(data) + struct.pack("<2H", w, h)).hexdigest()[:12]
    images.setdefault(iid, (w, h, bytes(data)))
    return {"op": SPR, "img": iid, "src": [0, 0, w, h], "x": x0, "y": y0, "w": w, "h": h, "flip": 0, "clip": None}


def area(o, W, H):
    """The pixels an op of the cart's covers on the W x H screen (its box inside its clip)."""
    op = o["op"]
    if op == CLS:
        return W * H
    if op == LINE:
        return max(abs(o["x1"] - o["x0"]), abs(o["y1"] - o["y0"])) + 1
    if op == RECTB:
        return 2 * (o["w"] + o["h"])
    if op == CIRC:
        x, y, w, h = o["cx"] - o["r"], o["cy"] - o["r"], 2 * o["r"] + 1, 2 * o["r"] + 1
    else:
        x, y, w, h = o["x"], o["y"], o["w"], o["h"]
    c = _meet(o.get("clip"), [0, 0, W, H])
    return max(0, min(c[2], x + w) - max(c[0], x)) * max(0, min(c[3], y + h) - max(c[1], y))


def paints(frames, rp, dims, bakes=()):
    """A shot's lowered draw lists [(hold, ops)] as what the cart paints into its picture as each comes up:
    the first whole, each other only inside the rects where its picture differs from the one before (in
    the cells of CELLS that cost the least, its pixels and DRAW_PX a draw), and
    there only the pixels each op shows (what the ops after it leave of it); or, in a rect where most of
    the change is an image of `bakes` (a bake insert's frame) showing or going, the picture's own pixels
    that changed, as an image of its own."""
    W, H = dims
    pt, out, prev, was = _Paint(rp, dims), [], None, bytearray(W * H)
    for hold, ops in frames:
        ops = [{"op": CLS, "c": 0, "clip": None}] + ops       # a pixel no op draws is the replay's 0
        pic, who = pt.paint(ops)
        shows = _shows(who, W, H)
        baked = bytearray(W * H)
        for k in shows:
            if ops[k]["op"] == SPR and ops[k]["img"] in bakes:
                for y, a, b in shows[k]:
                    baked[y * W + a:y * W + b] = b"\1" * (b - a)
        if prev is None:
            out.append((hold, _draws(ops, shows, [[0, 0, W, H]])))
        else:
            runs, best = _diff(prev, pic, W, H), None
            for cell in CELLS:
                draws = []
                for R in _changed(runs, W, H, cell):
                    inside = [(y, max(a, R[0]), min(b, R[2])) for y, a, b in runs
                              if R[1] <= y < R[3] and a < R[2] and b > R[0]]
                    bake = sum(1 for y, a, b in inside for i in range(y * W + a, y * W + b) if baked[i] or was[i])
                    if 2 * bake > sum(b - a for _y, a, b in inside):
                        draws += [_patch(pic, W, p, runs, rp.images) for p in _pieces(inside, R, PATCH)]
                    else:
                        draws += _draws(ops, shows, [R])
                cost = sum(area(o, W, H) for o in draws) + DRAW_PX * len(draws)
                if best is None or cost < best[0]:
                    best = (cost, draws)
            out.append((hold, best[1] if best else []))
        prev, was = pic, baked
    return out


# -- the atlases ---------------------------------------------------------------------

def _shelf(sizes, width, rows):
    """{key: (atlas, x, y)}, [(w, h)] of the sizes {key: (w, h)} packed into atlases `width` wide and at
    most `rows` tall, tallest first, each into the first atlas it fits, at the lowest place along the
    skyline of what is packed there (the leftmost of equals)."""
    place, skies = {}, []
    for k in sorted(sizes, key=lambda k: (-sizes[k][1], -sizes[k][0], k)):
        w, h = sizes[k]
        for a, sky in enumerate(skies + [[[0, width, 0]]]):     # [x, w, y] segments, left to right
            best = None
            for i, (x, _sw, _y) in enumerate(sky):
                if x + w > width:
                    break
                top, j = 0, i
                while sky[j][0] < x + w:
                    top = max(top, sky[j][2])
                    j += 1
                    if j == len(sky):
                        break
                if best is None or top < best[0]:
                    best = (top, x)
            if best is not None and (best[0] + h <= rows or a == len(skies)):
                break
        if a == len(skies):
            skies.append(sky)
        y, x = best
        place[k] = (a, x, y)
        cut = []
        for sx, sw, sy in sky:                                # the segments with [x, x + w) raised to y + h
            if sx + sw <= x or sx >= x + w:
                cut.append([sx, sw, sy])
                continue
            if sx < x:
                cut.append([sx, x - sx, sy])
            if sx + sw > x + w:
                cut.append([x + w, sx + sw - x - w, sy])
        cut.append([x, w, y + h])
        cut.sort()
        sky[:] = []
        for seg in cut:
            if sky and sky[-1][2] == seg[2] and sky[-1][0] + sky[-1][1] == seg[0]:
                sky[-1][1] += seg[1]
            else:
                sky.append(seg)
    return place, [(max(s[0] + s[1] for s in sky if s[2]), max(s[2] for s in sky)) for sky in skies]


def _rows(width):
    """The most rows of a piece `width` wide: the rows of the widest atlas, so any atlas it fits holds it."""
    return ATLAS_PX // max(ATLAS_W)


def pack(groups, sizes):
    """{image id: (atlas, x, y)}, [(w, h, [image ids])]: each group (a list of image ids) packed into
    atlases of its own, each of one of SIZES at the width of ATLAS_W that takes the least (a piece is
    never taller than its width's rows: `_bands`)."""
    where, atlases = {}, []
    for ids in groups:
        sz = {i: sizes[i] for i in ids}
        width = max(max(w for w, _h in sz.values()), 1)
        tall = max(h for _w, h in sz.values())
        best = None
        for aw in ATLAS_W:
            if aw < width or ATLAS_PX // aw < tall:
                continue
            place, boxes = _shelf(sz, aw, ATLAS_PX // aw)
            boxes = [(aw, min(n for n in SIZES if n >= aw * h) // aw) for _w, h in boxes]
            if best is None or sum(w * h for w, h in boxes) < sum(w * h for w, h in best[2]):
                best = (aw, place, boxes)
        aw, place, boxes = best
        base = len(atlases)
        for w, h in boxes:
            atlases.append([w, h, []])
        for i, (a, x, y) in place.items():
            where[i] = (base + a, x, y)
            atlases[base + a][2].append(i)
    return where, atlases


# -- the cart ------------------------------------------------------------------------

def _shown(o, W, H):
    """[u0, v0, u1, v1) of the sspr o's image whose pixels it shows on the W x H screen, None for none: a
    source pixel outside it lands outside the screen or the clip, where none is drawn."""
    sx, sy, sw, sh = o["src"]
    k = o["w"] // sw
    c = _meet(o["clip"], [0, 0, W, H])
    x0, x1 = max(c[0], o["x"]), min(c[2], o["x"] + o["w"])
    y0, y1 = max(c[1], o["y"]), min(c[3], o["y"] + o["h"])
    if x1 <= x0 or y1 <= y0:
        return None
    if o["flip"]:
        u0, u1 = sx + sw - 1 - (x1 - 1 - o["x"]) // k, sx + sw - (x0 - o["x"]) // k
    else:
        u0, u1 = sx + (x0 - o["x"]) // k, sx + (x1 - 1 - o["x"]) // k + 1
    return (u0, sy + (y0 - o["y"]) // k, u1, sy + (y1 - 1 - o["y"]) // k + 1)


def _pieces_of(images, shown):
    """{(image id, box): the piece's key}, {key: (w, h, data)}: what the atlases hold of each image an op
    shows a box of (`shown`, {image id: {box}}): the box round all of them, or each box apart where those
    are under SPLIT of it; equal pieces are one."""
    ref, pieces = {}, {}
    for iid, boxes in shown.items():
        iw, _ih, data = images[iid]
        union = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
        apart = sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes)
        cut = apart < SPLIT * (union[2] - union[0]) * (union[3] - union[1])
        for b in boxes:
            u0, v0, u1, v1 = b if cut else union
            px = b"".join(data[v * iw + u0:v * iw + u1] for v in range(v0, v1))
            key = (u1 - u0, v1 - v0, px)
            pieces[key] = key
            ref[(iid, b)] = (key, u0, v0)
    return ref, pieces


def _bands(painted, ref, pieces, W, H):
    """Each piece taller than an atlas it fits (`_rows`) cut into bands of those rows, in place: `pieces`
    holds the bands, and each sspr drawing from one is drawn as one sspr a band it draws rows of, in
    `painted` and `ref`."""
    for key in [k for k in pieces if k[1] > _rows(k[0])]:
        del pieces[key]
    for sid in painted:
        for _h, ops in painted[sid]:
            i = 0
            while i < len(ops):
                o = ops[i]
                i += 1
                if o["op"] != SPR:
                    continue
                key, u0, v0 = ref[(o["img"], o["box"])]
                pw, ph, data = key
                rows = _rows(pw)
                if ph <= rows:
                    continue
                sx, sy, sw, sh = o["src"]
                k = o["h"] // sh
                cut = []
                for b0 in range(0, ph, rows):
                    b1 = min(ph, b0 + rows)
                    r0, r1 = max(sy, v0 + b0), min(sy + sh, v0 + b1)
                    if r1 <= r0:
                        continue
                    band = dict(o, src=[sx, r0, sw, r1 - r0], y=o["y"] + (r0 - sy) * k, h=(r1 - r0) * k)
                    band["box"] = _shown(band, W, H)
                    if band["box"] is None:
                        continue
                    bkey = (pw, b1 - b0, data[b0 * pw:b1 * pw])
                    pieces[bkey] = bkey
                    ref[(o["img"], band["box"])] = (bkey, u0, v0 + b0)
                    cut.append(band)
                ops[i - 1:i] = cut
                i += len(cut) - 1


def _packed(fmt, vals, what):
    """struct.pack(fmt, *vals), or ValueError naming `what` where a value is outside its field."""
    try:
        return struct.pack(fmt, *vals)
    except struct.error as exc:
        raise ValueError("film.bin: %s %r does not fit %s: %s" % (what, vals, fmt, exc)) from None


def _uv(n):
    """`n` (>= 0) as a varint: seven bits a byte, low first, the top bit set on every byte but the last."""
    out = bytearray()
    while n >= 0x80:
        out.append(n & 0x7F | 0x80)
        n >>= 7
    out.append(n)
    return bytes(out)


class _Packer:
    """A shot's draw lists packed in turn (`pack`), each against the lists before it: runs of a
    literal's length and bytes, each but the last followed by a copy of LZ_MIN bytes or more from one
    earlier list (its length less LZ_MIN, how many lists back less one, its offset there), every number a
    varint. A copy is the longest at the last LZ_TRIES places its first LZ_MIN bytes were seen (a hash
    chain over the lists so far, `seen` the last place of each run of LZ_MIN bytes, `back` each place's
    one before)."""

    def __init__(self):
        self.lists, self.starts, self.seen, self.back = [], [], {}, array.array("i")

    def pack(self, s):
        lists, starts, seen, back = self.lists, self.starts, self.seen, self.back
        out, lit, j = bytearray(), bytearray(), 0
        while j < len(s):
            best, at, tries = (0, 0, 0), seen.get(s[j:j + LZ_MIN], -1), LZ_TRIES
            while at >= 0 and tries:
                li = bisect.bisect_right(starts, at) - 1
                src, off, n = lists[li], at - starts[li], 0
                while j + n < len(s) and off + n < len(src) and s[j + n] == src[off + n]:
                    n += 1
                if n > best[0]:
                    best = (n, li, off)
                at, tries = back[at], tries - 1
            if best[0] >= LZ_MIN:
                out += _uv(len(lit)) + lit + _uv(best[0] - LZ_MIN) + _uv(len(lists) - 1 - best[1]) + _uv(best[2])
                lit = bytearray()
                j += best[0]
            else:
                lit.append(s[j])
                j += 1
        out += _uv(len(lit)) + lit
        base = len(back)
        starts.append(base)
        lists.append(s)
        back.extend([-1] * len(s))
        for k in range(len(s) - LZ_MIN + 1):
            key = s[k:k + LZ_MIN]
            back[base + k] = seen.get(key, -1)
            seen[key] = base + k
        return bytes(out)


def _atlas_text(w, h, px):
    """An atlas's .moyimg (runtime/carts/moyimg.py's format) with its pixels deflated by zopfli at
    ZOPFLI_ITERATIONS, about an eighth smaller than zlib's: a reader takes the window the stream names, the
    picture's own bytes on a board (native/moy_store/moy_img.c)."""
    import zopfli.zlib
    data = binascii.b2a_base64(zopfli.zlib.compress(px, numiterations=ZOPFLI_ITERATIONS), newline=False)
    return json.dumps({"format": "moyimg-v1", "w": w, "h": h, "data": data.decode("ascii")})


def _segment(frames, place):
    """(a shot's bytes, its head's bytes): the head (its draw lists' count, then each list's hold and
    packed bytes), then each list packed (`_Packer`) from its ops: each one's code (K_*; K_CLIP and its
    clip's x, y, w, h, or K_NOCLIP, where its clip is not the op's before) and its fields (FORMAT).
    `place` {op id: (atlas, x, y)} where each sspr's image's (0, 0) lies in its atlas."""
    packer, packed = _Packer(), []
    for _hold, ops in frames:
        body, clip = bytearray(), None
        for o in ops:
            c = o.get("clip")
            if c is not None:
                c = (c[0], c[1], max(0, c[2] - c[0]), max(0, c[3] - c[1]))
            op = o["op"]
            if op == CLS:
                code, vals = K_CLS, [o["c"]]
            elif op == RECT and o["pat"]:
                code, vals = K_RECTP, [o["x"], o["y"], o["w"], o["h"], o["c"], o["pat"]]
            elif op in (RECT, RECTB):
                code, vals = (K_RECT if op == RECT else K_RECTB), [o["x"], o["y"], o["w"], o["h"], o["c"]]
            elif op == LINE:
                code, vals = K_LINE, [o["x0"], o["y0"], o["x1"], o["y1"], o["c"]]
            elif op == CIRC:
                code, vals = K_CIRC, [o["cx"], o["cy"], o["r"], o["c"], o["pat"]]
            else:
                a, ax, ay = place[id(o)]
                sx, sy, sw, sh = o["src"]
                vals = [a + 1, ax + sx, ay + sy, sw, sh, o["x"], o["y"]]
                if o["w"] == sw and o["h"] == sh:
                    code = K_SPR + o["flip"]
                else:
                    code, vals = K_SSPR + o["flip"], vals + [o["w"], o["h"]]
            fields = _packed(FORMAT[code], vals, "op %d" % code)
            if c != clip:
                code |= K_NOCLIP if c is None else K_CLIP
                fields = (b"" if c is None else _packed(CLIP, c, "clip")) + fields
                clip = c
            body += bytes([code]) + fields
        packed.append(packer.pack(bytes(body)))
    head = _packed("<H", [len(frames)], "the lists") + b"".join(
        _packed("<HH", [hold, len(p)], "a list's hold and bytes") for (hold, _ops), p in zip(frames, packed))
    return head + b"".join(packed), len(head)


PLAYER = r"""-- Moybyte Island, drawn live. tools/island_cart.py writes this file, film.bin
-- and the atlases; the tables below are its, the rest is the same for every film.
local FPS, STATS, AHEAD_MS, STARVE_MS, HORIZON, SOON, LIVE_PX, LATE_MS = @FPS@, @STATS@, @AHEAD_MS@, @STARVE_MS@, @HORIZON@, @SOON@, @LIVE_PX@, @LATE_MS@
-- each atlas: its name, its pixels
local ATLAS = {@ATLAS@}
-- each shot: its id, its place in film.bin and its head's bytes, its frames
local SHOTS = {
@SHOTS@
}
-- each atlas a shot draws: the film frames of its first draw and its last there, the atlas;
-- in the order of the first
local NEED = {
@NEED@
}
-- each sound cue: its film ms, its sound (-1: every channel stopped), its channel, the step it
-- plays from and how many steps it plays
local CUES = {
@CUES@
}

local LZ_MIN, READ = @LZ_MIN@, @READ@
local sunpack, sbyte, ssub, tconcat = string.unpack, string.byte, string.sub, table.concat
local IMG = {}
local P, Psspr, Prect, Prectb, Pline, Pcirc, Pcls, Pclip, Pfillp, T, Tsspr
local CX, EF, EL, NOFILM = nil, {}, {}, false
local si, N, NE, SF, F, G, shown, work = 0, 0, 0, 0, 0, 0, 0, 0
local T0, LOOP, loops = nil, 0, 0
local drawn, dsum, dmax, psum, pmax, last, seen, lost, fresh = 0, 0, 0, 0, 0, nil, -1, 0, 0
local ni, nbase, live, NX, amax, rmax, behind, stepped = 1, 0, {}, nil, 0, 0, 0, 0
local ci, cn, clate, cskip, clmax = 1, 0, 0, 0, 0
local M, EACH = {}, false

-- the clock's cell i set to v, kept until the loop ends
local function cell(i, v) M[i] = v end

local function keep(k)
  local b = STATS * k
  cell(b, drawn) cell(b + 1, dsum) cell(b + 2, dmax) cell(b + 3, psum) cell(b + 4, pmax)
  cell(b + 6, amax) cell(b + 7, rmax) cell(b + 9, lost) cell(b + 10, clmax) cell(b + 11, behind)
end

-- shot k's head read: {each list's first frame, its packed bytes, its ops
-- (unpacked as it comes up), where the next list starts}
local function head(k)
  local s = SHOTS[k]
  local S = read("film.bin", s[2], s[3])
  local x = {F = {}, N = {}, L = {}, at = s[2] + s[3], buf = "", b0 = 0}
  local ne, pos = sunpack("<H", S)
  local f = 0
  for e = 1, ne do
    local hold, n
    hold, n, pos = sunpack("<HH", S, pos)
    x.F[e], x.N[e], f = f, n, f + hold
  end
  return x
end

-- a varint of S at pos, and the place after it
local function uv(S, pos)
  local v, sh, b = 0, 0, 128
  while b > 127 do
    b = sbyte(S, pos)
    v, sh, pos = v | (b & 127) << sh, sh + 7, pos + 1
  end
  return v, pos
end

-- list e of the read head x unpacked from its packed bytes, each run a
-- literal's bytes, then a copy from one of the shot's lists before it; the
-- bytes read READ at a time (x.buf, from film.bin's byte x.b0), so a read
-- serves the lists after it too
local function list(x, e)
  local at, n = x.at, x.N[e]
  if at + n > x.b0 + #x.buf then
    x.buf, x.b0 = read("film.bin", at, n > READ and n or READ), at
  end
  x.at = at + n
  local S, L, out, k = x.buf, x.L, {}, 0
  local pos = at - x.b0 + 1
  local stop = pos + n
  while true do
    local n, j, off
    n, pos = uv(S, pos)
    if n > 0 then
      k = k + 1
      out[k] = ssub(S, pos, pos + n - 1)
      pos = pos + n
    end
    if pos >= stop then break end
    n, pos = uv(S, pos)
    j, pos = uv(S, pos)
    off, pos = uv(S, pos)
    k = k + 1
    out[k] = ssub(L[e - 1 - j], off + 1, off + n + LZ_MIN)
  end
  L[e] = tconcat(out)
end

-- atlas a decoded (the run's images are a cache: one not drawn lately may
-- have given its pixels back) and marked drawn this tick, by a pixel copied
-- into T
local function ready(a)
  local im = IMG[a]
  if not im then
    im = image(ATLAS[2 * a - 1])
    IMG[a] = im
  end
  Tsspr(T, im, 0, 0, 1, 1, 0, 0, 1, 1, -1, 0)
end

-- the atlases made ready whose last draw is still ahead (live: atlas, last
-- frame, ...), and their pixels
local function prune()
  local j, px = 1, 0
  for i = 1, #live, 2 do
    if live[i + 1] >= G then
      live[j], live[j + 1] = live[i], live[i + 1]
      px = px + ATLAS[2 * live[i]]
      j = j + 2
    end
  end
  for i = #live, j, -1 do live[i] = nil end
  return px
end

-- the next atlas NEED holds made ready: the live ones drawn first, so its
-- decode gives back only pixels no frame ahead draws
local function need()
  prune()
  for i = 1, #live, 2 do ready(live[i]) end
  ready(NEED[ni + 2])
  live[#live + 1], live[#live + 2] = NEED[ni + 2], NEED[ni + 1] + nbase
  ni = ni + 3
  if ni > #NEED then ni, nbase = 1, nbase + LOOP end
end

-- the film ahead made ready in each tick, until the tick (from t0, its
-- painting too) has spent AHEAD_MS, one step at least in a tick that painted
-- nothing or whose last step was STARVE_MS ago: each atlas drawn within HORIZON frames while the live ones hold
-- under LIVE_PX pixels (within SOON frames whatever they hold), one a step,
-- and the lists of the shot on screen not unpacked yet, then the next shot's
-- head and lists, one a step
local function ahead(t0, painted)
  local t1, t = time(), 0
  if painted and t1 - t0 >= AHEAD_MS and t1 - stepped < STARVE_MS then return end
  stepped = t1
  repeat
    local s = time()
    local at = NEED[ni] + nbase
    if at <= G + SOON or (at <= G + HORIZON and prune() < LIVE_PX) then
      need()
      t = time()
      if t - s > amax then amax = t - s end
    else
      if #CX.L < #CX.N then
        list(CX, #CX.L + 1)
      elseif not NX then
        NX = head(si % #SHOTS + 1)
      elseif #NX.L < #NX.N then
        list(NX, #NX.L + 1)
      else
        break
      end
      t = time()
      if t - s > rmax then rmax = t - s end
    end
  until t - t0 >= AHEAD_MS
  work = work + time() - t1
end

-- draw list e of the shot painted into the picture P, an op at a time
local function paint(e)
  local S, pos, cp = EL[e], 1, 0
  local stop = #S + 1
  local op, a, x, y, w, h, k, p
  Pclip(P)
  Pfillp(P)
  while pos < stop do
    op = sbyte(S, pos)
    pos = pos + 1
    if op >= 64 then
      if op >= 128 then
        x, y, w, h, pos = sunpack("<HBHB", S, pos)
        Pclip(P, x, y, w, h)
        op = op - 128
      else
        Pclip(P)
        op = op - 64
      end
    end
    if op >= 7 then
      local sx, sy, sw, sh
      if op < 9 then
        a, sx, sy, sw, sh, x, y, pos = sunpack("<BhhHBhh", S, pos)
        Psspr(P, IMG[a], sx, sy, sw, sh, x, y, sw, sh, -1, op - 7)
      else
        a, sx, sy, sw, sh, x, y, w, h, pos = sunpack("<BhhHBhhHH", S, pos)
        Psspr(P, IMG[a], sx, sy, sw, sh, x, y, w, h, -1, op - 9)
      end
    elseif op == 2 or op == 3 or op == 6 then
      if op == 6 then
        x, y, w, k, p, pos = sunpack("<hBBBH", S, pos)
      elseif op == 2 then
        x, y, w, h, k, pos = sunpack("<hBhBB", S, pos)
        p = 0
      else
        x, y, w, h, k, p, pos = sunpack("<hBhBBH", S, pos)
      end
      if p ~= cp then
        if p == 0 then Pfillp(P) else Pfillp(P, p) end
        cp = p
      end
      if op == 6 then Pcirc(P, x, y, w, k) else Prect(P, x, y, w, h, k) end
    elseif op == 4 or op == 5 then
      x, y, w, h, k, pos = sunpack(op == 5 and "<hhhhB" or "<hBhBB", S, pos)
      if cp ~= 0 then Pfillp(P) cp = 0 end
      if op == 5 then Pline(P, x, y, w, h, k) else Prectb(P, x, y, w, h, k) end
    else
      k = sbyte(S, pos)
      pos = pos + 1
      Pcls(P, k)
    end
  end
end

-- the cut: shot k's head and the lists read ahead kept as they are, and its
-- first list unpacked when it was not (the rest are unpacked ahead of their
-- frames, or by the tick that paints them)
local function cut(k)
  local t0 = time()
  if si > 0 then keep(si) end
  drawn, dsum, dmax, psum, pmax, last, seen, lost = 0, 0, 0, 0, 0, nil, -1, 0
  if k > #SHOTS then
    k, SF, ci = 1, 0, 1
    loops = loops + 1
    cell(0, loops)
    for i, v in pairs(M) do pmem(i, v) end
    M = {}
  elseif si > 0 then
    SF = SF + N
  end
  si = k
  local x = NX or head(k)
  if #x.L == 0 then list(x, 1) end
  CX, EF, EL, NE, NX = x, x.F, x.L, #x.N, nil
  N = SHOTS[k][4]
  local t1 = time()
  local b = STATS * k
  cell(1, k) cell(b + 5, t1 - t0)
  cell(b + 8, t0 - T0 - (loops * LOOP + SF) * 1000 // FPS)
  amax, rmax, clmax, shown, behind = 0, 0, 0, 0, 0
  work = work + t1 - t0
end

function _init()
  EACH = cfg("frame_cell", 0) ~= 0
  if read("film.bin", 0, 1) == "" then
    NOFILM = true
    return
  end
  P = make_layer(W, H)
  Psspr, Prect, Prectb, Pline, Pcirc, Pcls, Pclip, Pfillp = P.sspr, P.rect, P.rectb, P.line, P.circ, P.cls, P.clip, P.fillp
  T = make_layer(1, 1)
  Tsspr = T.sspr
  for k = 1, #SHOTS do LOOP = LOOP + SHOTS[k][4] end
  repeat need() until nbase > 0 or NEED[ni] > HORIZON
end

-- the sound cues the film has reached: each fired once (those of a loop's
-- end before its cut back to the start), a cue LATE_MS late or more (the film
-- held up) skipped
local function cues(ms)
  while ci <= #CUES and CUES[ci] <= ms do
    local late = ms - CUES[ci]
    if late >= LATE_MS then
      cskip = cskip + 1
      cell(5, cskip)
    elseif CUES[ci + 1] < 0 then
      sound_stop()
    else
      sfx(CUES[ci + 1], CUES[ci + 2], CUES[ci + 3], CUES[ci + 4])
    end
    cn = cn + 1
    cell(3, cn)
    if late > clmax then clmax = late end
    if late > clate then
      clate = late
      cell(4, clate)
    end
    ci = ci + 5
  end
end

-- the film follows the clock: each tick shows the frame time() has reached,
-- its draw lists painted once, as the film comes to them (a late tick cuts
-- past every shot it passed, paints every list of its shot it passed and
-- shows only the last), then makes the film ahead ready
function _update()
  if NOFILM then return end
  if not T0 then
    T0 = time()
    cut(1)
  end
  local now = time() - T0
  G = now * FPS // 1000
  local f = G - loops * LOOP - SF
  cues(now - loops * LOOP * 1000 // FPS)
  while f >= N do
    cut(si + 1)
    f = G - loops * LOOP - SF
    cues(now - loops * LOOP * 1000 // FPS)
  end
  F = f
  local tn = time()
  while NEED[ni] + nbase <= G do
    need()
    behind = behind + 1
  end
  work = work + time() - tn
  local t0, painted = time(), shown < NE and EF[shown + 1] <= f
  if painted then
    repeat
      shown = shown + 1
      while #EL < shown do list(CX, #EL + 1) end
      paint(shown)
      fresh = fresh + 1
    until shown >= NE or EF[shown + 1] > f
    work = work + time() - t0
  end
  ahead(t0, painted)
end

-- a draw is the picture's copy, and its ms the work since the last one too
function _draw()
  if NOFILM then
    cls(0)
    print("the film did not reach", 72, 108, 7)
    print("this console", 112, 120, 7)
    return
  end
  local t0 = time()
  draw_layer(P)
  local d = time() - t0 + work
  work = 0
  drawn, dsum = drawn + 1, dsum + d
  if d > dmax then dmax = d end
  if last then
    local p = t0 - last
    psum = psum + p
    if p > pmax then pmax = p end
  end
  last = t0
  if fresh > 1 then lost = lost + fresh - 1 end
  fresh = 0
  if F ~= seen then
    seen = F
    if EACH then pmem(2, SF + F) end
  end
end
"""


def build(scene_dir, cart_dir, shots=None):
    """Write the cart for the converted scene in `scene_dir` into `cart_dir`, playing `shots` (ids, in
    film order; None: every shot that lowers). {included: [ids], left_out: {id: why}, atlases: [(name,
    w, h)], bytes: {part: bytes}, pixels, images, cost: {shot: {before, after: per draw list (draws,
    pixels)}}}: before, what the list costs drawn whole; after, what the cart paints when it comes up."""
    rp = island_convert.Replay(scene_dir)
    doc = rp.doc
    lowered, out, _shapes = lower(doc, rp)
    order = [s["id"] for s in doc["shots"] if s["id"] in lowered and (shots is None or s["id"] in shots)]
    if shots is not None:
        out = {k: v for k, v in out.items() if k in shots}
    W, H = doc["w"], doc["h"]
    painted, cost, shown = {}, {}, {}
    bakes = {iid for iid, m in doc["images"].items() if m["kind"] == "bake"}
    for sid in order:
        frames = [(hold, [o for o in ops if o["op"] != SPR or _shown(o, W, H)]) for hold, ops in lowered[sid]]
        painted[sid] = paints(frames, rp, (W, H), bakes)
        cost[sid] = {k: [(len(ops), sum(area(o, W, H) for o in ops)) for _h, ops in fr]
                     for k, fr in (("before", frames), ("after", painted[sid]))}
        for _h, ops in painted[sid]:
            for o in ops:
                if o["op"] == SPR:
                    o["box"] = _shown(o, W, H)
                    shown.setdefault(o["img"], set()).add(o["box"])
    ref, pieces = _pieces_of(rp.images, shown)
    _bands(painted, ref, pieces, W, H)
    uses, first = {}, {}            # each piece's shots, and the frame of a shot's first draw of it
    for sid in order:
        f = 0
        for h, ops in painted[sid]:
            for o in ops:
                if o["op"] == SPR:
                    key = ref[(o["img"], o["box"])][0]
                    uses.setdefault(key, set()).add(sid)
                    first.setdefault((sid, key), f)
            f += h
    groups = {}                     # by the shots that draw them, and one shot's alone by the second it starts in
    for key, sids in uses.items():
        sig = tuple(sorted(order.index(sid) for sid in sids))
        if len(sids) == 1:
            sig += (first[(next(iter(sids)), key)] // (BUCKET * doc["fps"]),)
        groups.setdefault(sig, []).append(key)
    names = {key: "%d" % i for i, key in enumerate(pieces)}
    where, atlases = pack([sorted(groups[g], key=names.get) for g in sorted(groups)], {k: k[:2] for k in pieces})
    os.makedirs(cart_dir, exist_ok=True)
    if os.path.isdir(os.path.join(cart_dir, "images")):
        shutil.rmtree(os.path.join(cart_dir, "images"))
    atlas_names, part, packed = [], {}, []
    for k, (w, h, ids) in enumerate(atlases):
        px = bytearray([KEY]) * (w * h)
        for key in ids:
            pw, ph, data = key
            _a, x, y = where[key]
            for j in range(ph):
                px[(y + j) * w + x:(y + j) * w + x + pw] = data[j * pw:(j + 1) * pw]
        name = "a%02d" % k
        atlas_names.append((name, w, h))
        packed.append((name, _atlas_text(w, h, bytes(px))))
    pak = pack_images(packed)
    with open(os.path.join(cart_dir, PACK_FILE), "wb") as f:
        f.write(pak)
    part[PACK_FILE] = len(pak)
    rows, blob, need, start, heard = [], b"", [], 0, []
    shots = {s["id"]: s for s in doc["shots"]}
    for sid in order:
        place, span = {}, {}
        f = 0
        for h, ops in painted[sid]:
            for o in ops:
                if o["op"] == SPR:
                    key, u0, v0 = ref[(o["img"], o["box"])]
                    a, x, y = where[key]
                    place[id(o)] = (a, x - u0, y - v0)          # the image's (0, 0) in the atlas
                    span[a] = (span.get(a, (f, f))[0], f)
            f += h
        seg, head = _segment(painted[sid], place)
        rows.append('  {"%s", %d, %d, %d},' % (sid, len(blob), head, f))
        need += [(start + f0, start + f1, a + 1) for a, (f0, f1) in span.items()]
        blob += seg
        heard += [dict(v, t=start / doc["fps"] + v["t"]) for v in shots[sid].get("voices", []) if v["t"] * doc["fps"] < f]
        start += f
    need.sort()
    snd = island_sound.build(heard)
    for old in ("sounds.json", island_sound.CHIME):
        if os.path.exists(os.path.join(cart_dir, old)):
            os.remove(os.path.join(cart_dir, old))
    if snd["bank"]["sfx"]:
        with open(os.path.join(cart_dir, "sounds.json"), "w", encoding="utf-8") as f:
            json.dump(snd["bank"], f, separators=(",", ":"))
        part["sounds.json"] = os.path.getsize(os.path.join(cart_dir, "sounds.json"))
    if {"clip": island_sound.CHIME} in snd["bank"]["sfx"]:
        pcm = island_sound.chime_pcm(os.path.join(ROOT, "native", "moy_kernel", "moy_chime_data.h"))
        with open(os.path.join(cart_dir, island_sound.CHIME), "wb") as f:
            f.write(pcm)
        part[island_sound.CHIME] = len(pcm)
    with open(os.path.join(cart_dir, "film.bin"), "wb") as f:
        f.write(blob)
    lua = (PLAYER.replace("@LZ_MIN@", str(LZ_MIN)).replace("@READ@", str(READ)).replace("@FPS@", str(doc["fps"])).replace("@STATS@", str(STATS)).replace("@AHEAD_MS@", str(AHEAD_MS)).replace("@STARVE_MS@", str(STARVE_MS))
           .replace("@ATLAS@", ", ".join('"%s", %d' % (n, w * h) for n, w, h in atlas_names)).replace("@SHOTS@", "\n".join(rows))
           .replace("@HORIZON@", str(int(HORIZON * doc["fps"]))).replace("@LATE_MS@", str(LATE_MS))
           .replace("@SOON@", str(int(SOON * doc["fps"]))).replace("@LIVE_PX@", str(LIVE_PX))
           .replace("@NEED@", "\n".join("  %d, %d, %d," % n for n in need))
           .replace("@CUES@", "\n".join("  %d, %d, %d, %d, %d," % c for c in snd["cues"])))
    with open(os.path.join(cart_dir, "main.lua"), "w", encoding="utf-8") as f:
        f.write(lua)
    manifest = {
        "format": "moy-1", "version": VERSION, "title": TITLE, "id": CART_ID, "runtime": "lua", "main": "main.lua",
        "canvas": "320x240", "fps": RATE, "extensions": ["moybyte.images"],
        "description": "Moybyte Island, a short film in 64 colours, drawn live with its sound.",
        "genre": "toy",
        "moybyte": {"type": "game", "system": True, "seed": False, "order": 136, "permissions": ["graphics", "audio"],
                    "api": API},
    }
    with open(os.path.join(cart_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    part.update({"film.bin": len(blob), "main.lua": len(lua.encode("utf-8"))})
    if os.path.exists(os.path.join(cart_dir, "cover.png")):
        os.remove(os.path.join(cart_dir, "cover.png"))
    if os.path.exists(COVER):
        with open(COVER, "rb") as f:
            cover = f.read()
        with open(os.path.join(cart_dir, "cover.png"), "wb") as f:
            f.write(cover)
        part["cover.png"] = len(cover)
    return {"included": order, "left_out": out, "atlases": atlas_names, "bytes": part, "sound": snd,
            "pixels": sum(w * h for _n, w, h in atlas_names), "images": len(uses), "cost": cost}


def report(info):
    print("cart: %s; left out: %s" % (", ".join(info["included"]) or "none",
                                     "; ".join("%s (%s)" % kv for kv in sorted(info["left_out"].items())) or "none"))
    print("  %d images in %d atlases, %d decoded px; %s" % (
        info["images"], len(info["atlases"]), info["pixels"],
        ", ".join("%s %d B" % kv for kv in sorted(info["bytes"].items()))))
    print("  per draw list, draws and pixels drawn (mean / most): whole -> painted as it comes up (the first whole)")
    for sid, c in info["cost"].items():
        b, a = c["before"], c["after"]
        print("  %s: %5.1f / %3d draws, %6d / %6d px -> %5.1f / %3d draws, %6d / %6d px (first %d, %d px)" % (
            sid, sum(d for d, _p in b) / len(b), max(d for d, _p in b), sum(p for _d, p in b) // len(b),
            max(p for _d, p in b), sum(d for d, _p in a) / len(a), max(d for d, _p in a),
            sum(p for _d, p in a) // len(a), max(p for _d, p in a), a[0][0], a[0][1]))


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("scene", help="a folder tools/island_convert.py wrote")
    ap.add_argument("cart", help="the cart folder to write (OUT.moy)")
    ap.add_argument("--shot", action="append", default=[], help="a shot to play (repeatable; default: all)")
    args = ap.parse_args(argv)
    report(build(args.scene, args.cart, args.shot or None))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
