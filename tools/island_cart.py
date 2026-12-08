#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Nikola Jovicic
"""Moybyte Island as a live-drawn Lua cart: tools/island_convert.py's scene
lowered to the cart's verbs, its images packed into atlases, its timeline a
file the cart reads a shot at a time.

    python3 tools/island_convert.py /tmp/island --cart /tmp/island_live.moy --shot shot06 ...
    python3 tools/island_cart.py /tmp/island /tmp/island_live.moy    # from a converted folder

The cart (`build`) holds:

  manifest.json      a Lua game cart, ticking at RATE
  main.lua           PLAYER: generic, with the atlas names and the shot table
                     (each shot's place in film.bin and the atlases it draws)
                     filled in; nothing in it is written per shot
  film.bin           per shot, little-endian int16s (_segment): its clips, then
                     its draw lists as the cart paints them (`paints`), each
                     held `hold` frames at the film's fps; the cart reads a
                     shot's bytes at its cut and unpacks a draw list when it
                     comes up
  images/aNN.moyimg  the atlases: the part of every image the draw lists show
                     (`_pieces_of`), packed once into the atlases of the first
                     shot that draws it (ATLAS_W wide), index 64 the key (past
                     the palette, so sspr draws nothing there)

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

An atlas is decoded at the first cut that needs it and held for the run: a
Lua run's image(name) is memoised and nothing frees its pixels before the run
closes (native/moycore/moycore_lua.c), so the cart's picture memory is every
atlas it has reached.

The cart's own clock is in pmem: cell 0 the loops played, cell 1 the shot on
screen (1-based), and per shot k the STATS cells from STATS * k: the frames
drawn in its last whole pass, the sum and worst of their draw ms (the
picture's copy and the painting since the draw before, its first list's at
the cut included), the sum and worst of the period between draws, its last
cut ms, its first cut ms (when its atlases decoded), and the Lua heap in KB
after the cut.
"""

import argparse
import hashlib
import itertools
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools import island_convert  # noqa: E402

KEY = island_convert.KEY
RATE = 30                       # the cart's ticks a second (a game's default rate)
ATLAS_W = (512, 640, 768, 1024)  # the widths an atlas tries; the least area wins
ATLAS_H = 1024                  # ...and its most rows before the next atlas
CART_ID = "moybyte.moybyte_island_live"
TITLE = "Moybyte Island Live"
RING = 32                       # a circle outline wider than this draws as runs of rects, not an image
CELLS = (8, 16, 32, 64)         # where two pictures differ is painted again in cells of one of these sizes
PIECE = 16                      # an op shows its pixels through clips of PIECE-px cells merged into rectangles...
DRAW_PX = 800                   # ...where each more draw saves at least this many pixels drawn
PATCH = 16                      # a bake's changed pixels are images of PATCH-px cells merged into rectangles
SPLIT = 0.75                    # an atlas holds an image's shown boxes apart when they cover under this of their box
# The scene's ops drawn unlike the film on purpose (`accept`) that the cart plays: the screen glass's overlay
# (the owner's, 2026-12-08) and Shot 05's dither following the art under its shake (SCREEN_DITHER's default).
ACCEPTED = ("glass", "dither")
STATS = 8                       # pmem cells a shot: shot k's are STATS*k .. STATS*k+7

# The cart's ops, as SEGMENT stores them: the opcode, the clip (0: none, else
# the shot's clip k), then the arguments.
CLS, RECT, RECTB, LINE, CIRC, SPR = 1, 2, 3, 4, 5, 6
ARGS = {CLS: 1, RECT: 6, RECTB: 5, LINE: 5, CIRC: 5, SPR: 10}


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

def _shelf(sizes, width):
    """{key: (atlas, x, y)}, [(w, h)] of the sizes {key: (w, h)} packed into atlases `width` wide, tallest
    first, each at the lowest place along the skyline of what is packed (the leftmost of equals)."""
    place, atlases = {}, []
    sky = [[0, width, 0]]                                     # [x, w, y] segments, left to right
    for k in sorted(sizes, key=lambda k: (-sizes[k][1], -sizes[k][0], k)):
        w, h = sizes[k]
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
        if best[0] + h > ATLAS_H:
            atlases.append((max(s[0] + s[1] for s in sky if s[2]), max(s[2] for s in sky)))
            sky, best = [[0, width, 0]], (0, 0)
        y, x = best
        place[k] = (len(atlases), x, y)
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
        sky = []
        for seg in cut:
            if sky and sky[-1][2] == seg[2] and sky[-1][0] + sky[-1][1] == seg[0]:
                sky[-1][1] += seg[1]
            else:
                sky.append(seg)
    atlases.append((max(s[0] + s[1] for s in sky if s[2]), max(s[2] for s in sky)))
    return place, atlases


def pack(groups, sizes):
    """{image id: (atlas, x, y)}, [(w, h, [image ids])]: each group (a list of image ids) packed into
    atlases of its own, at the width of ATLAS_W that takes the least area."""
    where, atlases = {}, []
    for ids in groups:
        sz = {i: sizes[i] for i in ids}
        width = max(max(w for w, _h in sz.values()), 1)
        best = None
        for aw in ATLAS_W:
            if aw < width:
                continue
            place, boxes = _shelf(sz, aw)
            area = sum(w * h for w, h in boxes)
            if best is None or area < best[0]:
                best = (area, place, boxes)
        if best is None:
            place, boxes = _shelf(sz, width)
            best = (0, place, boxes)
        _area, place, boxes = best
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


def _segment(frames, place):
    """A shot's int16s: its clips (count, then x, y, w, h each), its draw lists (count, then each as
    hold, its values' count, its ops); `place` {op id: (atlas, x, y)} where each sspr's image's (0, 0)
    lies in its atlas."""
    clips, vals = {}, []
    for hold, ops in frames:
        body = []
        for o in ops:
            c = o.get("clip")
            if c is None:
                cid = 0
            else:
                c = (c[0], c[1], max(0, c[2] - c[0]), max(0, c[3] - c[1]))
                cid = clips.setdefault(c, len(clips) + 1)
            op = o["op"]
            if op == CLS:
                args = [o["c"]]
            elif op in (RECT, RECTB):
                args = [o["x"], o["y"], o["w"], o["h"], o["c"]] + ([o["pat"]] if op == RECT else [])
            elif op == LINE:
                args = [o["x0"], o["y0"], o["x1"], o["y1"], o["c"]]
            elif op == CIRC:
                args = [o["cx"], o["cy"], o["r"], o["c"], o["pat"]]
            else:
                a, ax, ay = place[id(o)]
                sx, sy, sw, sh = o["src"]
                args = [a + 1, ax + sx, ay + sy, sw, sh, o["x"], o["y"], o["w"], o["h"], o["flip"]]
            assert len(args) == ARGS[op]
            body += [op, cid] + args
        vals += [hold, len(body)] + body
    assert all(-0x8000 <= v <= 0xFFFF for v in vals)
    head = [len(clips)]
    for c, _k in sorted(clips.items(), key=lambda kv: kv[1]):
        head += list(c)
    vals = head + [len(frames)] + vals
    return struct.pack("<%dh" % len(vals), *[v - 0x10000 if v > 0x7FFF else v for v in vals])


PLAYER = r"""-- Moybyte Island, drawn live. tools/island_cart.py writes this file, film.bin
-- and the atlases; the tables below are its, the rest is the same for every film.
local FPS, RATE, STATS = @FPS@, @RATE@, @STATS@
local ATLAS = {@ATLAS@}
-- each shot: its id, its bytes in film.bin (offset, count), the atlases it draws
local SHOTS = {
@SHOTS@
}

local sunpack, srep = string.unpack, string.rep
local IMG = {}
local P, Psspr, Prect, Prectb, Pline, Pcirc, Pcls, Pclip, Pfillp
local S, CL, EF, EP, EN = "", {}, {}, {}, {}
local si, N, NE, SF, G, shown, work = 0, 0, 0, 0, 0, 0, 0
local loops, drawn, dsum, dmax, psum, pmax, last = 0, 0, 0, 0, 0, 0, nil

local function keep(k)
  local b = STATS * k
  pmem(b, drawn) pmem(b + 1, dsum) pmem(b + 2, dmax) pmem(b + 3, psum) pmem(b + 4, pmax)
end

-- draw list e of the shot painted into the picture P
local function paint(e)
  local T = {sunpack("<" .. srep("h", EN[e]), S, EP[e])}
  local i, n, cc, cp = 1, EN[e] + 1, 0, 0
  Pclip(P)
  Pfillp(P)
  while i < n do
    local op, c = T[i], T[i + 1]
    if c ~= cc then
      if c == 0 then Pclip(P) else
        local b = 4 * c - 3
        Pclip(P, CL[b], CL[b + 1], CL[b + 2], CL[b + 3])
      end
      cc = c
    end
    if op == 6 then
      Psspr(P, IMG[T[i + 2]], T[i + 3], T[i + 4], T[i + 5], T[i + 6], T[i + 7], T[i + 8], T[i + 9], T[i + 10], -1, T[i + 11])
      i = i + 12
    elseif op == 2 then
      local p = T[i + 7] & 0xFFFF
      if p ~= cp then
        if p == 0 then Pfillp(P) else Pfillp(P, p) end
        cp = p
      end
      Prect(P, T[i + 2], T[i + 3], T[i + 4], T[i + 5], T[i + 6])
      i = i + 8
    elseif op == 5 then
      local p = T[i + 6] & 0xFFFF
      if p ~= cp then
        if p == 0 then Pfillp(P) else Pfillp(P, p) end
        cp = p
      end
      Pcirc(P, T[i + 2], T[i + 3], T[i + 4], T[i + 5])
      i = i + 7
    elseif op == 4 then
      if cp ~= 0 then Pfillp(P) cp = 0 end
      Pline(P, T[i + 2], T[i + 3], T[i + 4], T[i + 5], T[i + 6])
      i = i + 7
    elseif op == 3 then
      if cp ~= 0 then Pfillp(P) cp = 0 end
      Prectb(P, T[i + 2], T[i + 3], T[i + 4], T[i + 5], T[i + 6])
      i = i + 7
    else
      Pcls(P, T[i + 2])
      i = i + 3
    end
  end
end

-- the cut: shot k's atlases (decoded at their first use) and its bytes, kept
-- as they are; its first draw list painted whole
local function cut(k)
  local t0 = time()
  if si > 0 then keep(si) end
  drawn, dsum, dmax, psum, pmax, last = 0, 0, 0, 0, 0, nil
  if k > #SHOTS then
    k, G, SF = 1, 0, 0
    loops = loops + 1
    pmem(0, loops)
  elseif si > 0 then
    SF = SF + N
  end
  si = k
  local s = SHOTS[k]
  local first = false
  for _, a in ipairs(s[4]) do
    if not IMG[a] then IMG[a] = image(ATLAS[a]) first = true end
  end
  S = read("film.bin", s[2], s[3])
  local nc, pos = sunpack("<h", S)
  CL = {sunpack("<" .. srep("h", 4 * nc), S, pos)}
  pos = CL[4 * nc + 1]
  NE, pos = sunpack("<h", S, pos)
  EF, EP, EN = {}, {}, {}
  local f = 0
  for e = 1, NE do
    local hold, n = sunpack("<hh", S, pos)
    EF[e], EP[e], EN[e] = f, pos + 4, n
    f, pos = f + hold, pos + 4 + 2 * n
  end
  N = f
  if collectgarbage then collectgarbage() end
  local t1 = time()
  local b = STATS * k
  pmem(1, k) pmem(b + 5, t1 - t0)
  if first then pmem(b + 6, t1 - t0) end
  if collectgarbage then pmem(b + 7, collectgarbage("count") // 1) end
  paint(1)
  shown, work = 1, time() - t1
end

function _init()
  P = make_layer(W, H)
  Psspr, Prect, Prectb, Pline, Pcirc, Pcls, Pclip, Pfillp = P.sspr, P.rect, P.rectb, P.line, P.circ, P.cls, P.clip, P.fillp
  cut(1)
end

-- each draw list painted once, as the film comes to it
function _update()
  G = G + 1
  if G * FPS // RATE - SF >= N then cut(si + 1) end
  local f = G * FPS // RATE - SF
  if shown < NE and EF[shown + 1] <= f then
    local t0 = time()
    repeat
      shown = shown + 1
      paint(shown)
    until shown >= NE or EF[shown + 1] > f
    work = work + time() - t0
  end
end

-- a draw is the picture's copy, and its ms the painting since the last one too
function _draw()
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
end
"""


def build(scene_dir, cart_dir, shots=None):
    """Write the cart for the converted scene in `scene_dir` into `cart_dir`, playing `shots` (ids, in
    film order; None: every shot that lowers). {included: [ids], left_out: {id: why}, atlases: [(name,
    w, h)], bytes: {part: bytes}, pixels, images, cost: {shot: {before, after: per draw list (draws,
    pixels)}}}: before, what the list costs drawn whole; after, what the cart paints when it comes up."""
    from runtime.carts.moyimg import encode_moyimg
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
    uses = {}
    for sid in order:
        for _h, ops in painted[sid]:
            for o in ops:
                if o["op"] == SPR:
                    uses.setdefault(ref[(o["img"], o["box"])][0], set()).add(sid)
    groups = {}                     # by the first shot that draws them: a cut decodes the atlases new to it
    for key, sids in uses.items():
        groups.setdefault(min(order.index(sid) for sid in sids), []).append(key)
    names = {key: "%d" % i for i, key in enumerate(pieces)}
    where, atlases = pack([sorted(groups[g], key=names.get) for g in sorted(groups)], {k: k[:2] for k in pieces})
    os.makedirs(os.path.join(cart_dir, "images"), exist_ok=True)
    for old in os.listdir(os.path.join(cart_dir, "images")):
        if old.endswith(".moyimg"):
            os.remove(os.path.join(cart_dir, "images", old))
    atlas_names, part = [], {"images": 0}
    for k, (w, h, ids) in enumerate(atlases):
        px = bytearray([KEY]) * (w * h)
        for key in ids:
            pw, ph, data = key
            _a, x, y = where[key]
            for j in range(ph):
                px[(y + j) * w + x:(y + j) * w + x + pw] = data[j * pw:(j + 1) * pw]
        name = "a%02d" % k
        atlas_names.append((name, w, h))
        text = encode_moyimg(w, h, bytes(px))
        with open(os.path.join(cart_dir, "images", name + ".moyimg"), "w", encoding="utf-8") as f:
            f.write(text)
        part["images"] += len(text)
    rows, blob = [], b""
    for sid in order:
        place = {}
        for _h, ops in painted[sid]:
            for o in ops:
                if o["op"] == SPR:
                    key, u0, v0 = ref[(o["img"], o["box"])]
                    a, x, y = where[key]
                    place[id(o)] = (a, x - u0, y - v0)          # the image's (0, 0) in the atlas
        seg = _segment(painted[sid], place)
        need = sorted({a + 1 for a, _x, _y in place.values()})
        rows.append('  {"%s", %d, %d, {%s}},' % (sid, len(blob), len(seg), ", ".join(map(str, need))))
        blob += seg
    with open(os.path.join(cart_dir, "film.bin"), "wb") as f:
        f.write(blob)
    lua = (PLAYER.replace("@FPS@", str(doc["fps"])).replace("@RATE@", str(RATE)).replace("@STATS@", str(STATS))
           .replace("@ATLAS@", ", ".join('"%s"' % n for n, _w, _h in atlas_names)).replace("@SHOTS@", "\n".join(rows)))
    with open(os.path.join(cart_dir, "main.lua"), "w", encoding="utf-8") as f:
        f.write(lua)
    manifest = {
        "format": "moy-1", "version": 1, "title": TITLE, "id": CART_ID, "runtime": "lua", "main": "main.lua",
        "canvas": "320x240", "extensions": ["moybyte.images"],
        "description": "Moybyte Island drawn live, shot by shot: %s." % ", ".join(order),
        "genre": "toy",
        "moybyte": {"type": "game", "seed": False, "permissions": ["graphics"]},
    }
    with open(os.path.join(cart_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    part.update({"film.bin": len(blob), "main.lua": len(lua.encode("utf-8"))})
    return {"included": order, "left_out": out, "atlases": atlas_names, "bytes": part,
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
