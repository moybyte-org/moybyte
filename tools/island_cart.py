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
                     its draw lists, each held `hold` frames at the film's fps;
                     the cart reads a shot's bytes at its cut and unpacks a
                     draw list when it comes up
  images/aNN.moyimg  the atlases: every image a shot draws, packed once into
                     the atlas of the shots that draw it (ATLAS_W wide), index
                     64 the key (past the palette, so sspr draws nothing there)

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
a carried surface). An insert, an fx, a tint and an op the scene marks
`accept` for a look not in ACCEPTED have no lowering: a shot holding one is
left out, and `build` says which op.

An atlas is decoded at the first cut that needs it and held for the run: a
Lua run's image(name) is memoised and nothing frees its pixels before the run
closes (native/moycore/moycore_lua.c), so the cart's picture memory is every
atlas it has reached.

The cart's own clock is in pmem: cell 0 the loops played, cell 1 the shot on
screen (1-based), and per shot k the STATS cells from STATS * k: the frames
drawn in its last whole pass, the sum and worst of their draw ms, the sum and
worst of the period between draws, its last cut ms, its first cut ms (when its
atlases decoded), and the Lua heap in KB after the cut.
"""

import argparse
import hashlib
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
    raise Unlowerable({"insert": "a bake insert (its pixels come from a stream the cart has not)",
                       "fx": "an effect the scene leaves undrawn",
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


# -- the atlases ---------------------------------------------------------------------

def _shelf(sizes, width):
    """{key: (atlas, x, y)}, [(w, h)] of the sizes {key: (w, h)} shelf-packed into atlases `width` wide."""
    place, atlases = {}, []
    order = sorted(sizes, key=lambda k: (-sizes[k][1], -sizes[k][0], k))
    x = y = shelf = 0
    used_w = 0
    for k in order:
        w, h = sizes[k]
        if x + w > width:
            x, y, shelf = 0, y + shelf, 0
        if y + h > ATLAS_H and y > 0:
            atlases.append((used_w, y + shelf))
            x = y = shelf = used_w = 0
        place[k] = (len(atlases), x, y)
        x += w
        shelf = max(shelf, h)
        used_w = max(used_w, x)
    atlases.append((used_w, y + shelf))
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

def _seen(o, W, H, boxes):
    """Whether the sspr o draws a pixel on the W x H screen; if it does, the image's box of pixels any
    draw shows (boxes, {image id: [u0, v0, u1, v1)}) grows to hold the ones this one shows. An atlas holds
    that box alone: a source pixel outside it lands outside the screen or the clip, where none is drawn."""
    sx, sy, sw, sh = o["src"]
    k = o["w"] // sw
    c = _meet(o["clip"], [0, 0, W, H])
    x0, x1 = max(c[0], o["x"]), min(c[2], o["x"] + o["w"])
    y0, y1 = max(c[1], o["y"]), min(c[3], o["y"] + o["h"])
    if x1 <= x0 or y1 <= y0:
        return False
    if o["flip"]:
        u0, u1 = sx + sw - 1 - (x1 - 1 - o["x"]) // k, sx + sw - (x0 - o["x"]) // k
    else:
        u0, u1 = sx + (x0 - o["x"]) // k, sx + (x1 - 1 - o["x"]) // k + 1
    v0, v1 = sy + (y0 - o["y"]) // k, sy + (y1 - 1 - o["y"]) // k + 1
    b = boxes.get(o["img"])
    boxes[o["img"]] = [u0, v0, u1, v1] if b is None else [min(b[0], u0), min(b[1], v0), max(b[2], u1), max(b[3], v1)]
    return True


def _segment(frames, where):
    """A shot's int16s: its clips (count, then x, y, w, h each), its draw lists (count, then each as
    hold, its values' count, its ops)."""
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
                a, ax, ay = where[o["img"]]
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
local S, T, CL, EF, EP, EN = "", {}, {}, {}, {}, {}
local si, N, NE, SF, G, ei, et = 0, 0, 0, 0, 0, 1, 0
local loops, drawn, dsum, dmax, psum, pmax, last = 0, 0, 0, 0, 0, 0, nil

local function keep(k)
  local b = STATS * k
  pmem(b, drawn) pmem(b + 1, dsum) pmem(b + 2, dmax) pmem(b + 3, psum) pmem(b + 4, pmax)
end

-- the cut: shot k's atlases (decoded at their first use) and its bytes, kept
-- as they are; a draw list's values are unpacked when it comes up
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
  S, T = read("film.bin", s[2], s[3]), {}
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
  N, ei, et = f, 1, 0
  if collectgarbage then collectgarbage() end
  local ms = time() - t0
  local b = STATS * k
  pmem(1, k) pmem(b + 5, ms)
  if first then pmem(b + 6, ms) end
  if collectgarbage then pmem(b + 7, collectgarbage("count") // 1) end
end

function _init()
  cut(1)
end

function _update()
  G = G + 1
  if G * FPS // RATE - SF >= N then cut(si + 1) end
end

function _draw()
  local t0 = time()
  local f = G * FPS // RATE - SF
  while ei < NE and EF[ei + 1] <= f do ei = ei + 1 end
  if et ~= ei then
    T, et = {sunpack("<" .. srep("h", EN[ei]), S, EP[ei])}, ei
  end
  local i, e, cc, cp = 1, EN[ei] + 1, 0, 0
  clip()
  fillp()
  while i < e do
    local op, c = T[i], T[i + 1]
    if c ~= cc then
      if c == 0 then clip() else
        local b = 4 * c - 3
        clip(CL[b], CL[b + 1], CL[b + 2], CL[b + 3])
      end
      cc = c
    end
    if op == 6 then
      sspr(IMG[T[i + 2]], T[i + 3], T[i + 4], T[i + 5], T[i + 6], T[i + 7], T[i + 8], T[i + 9], T[i + 10], -1, T[i + 11])
      i = i + 12
    elseif op == 2 then
      local p = T[i + 7] & 0xFFFF
      if p ~= cp then
        if p == 0 then fillp() else fillp(p) end
        cp = p
      end
      rect(T[i + 2], T[i + 3], T[i + 4], T[i + 5], T[i + 6])
      i = i + 8
    elseif op == 5 then
      local p = T[i + 6] & 0xFFFF
      if p ~= cp then
        if p == 0 then fillp() else fillp(p) end
        cp = p
      end
      circ(T[i + 2], T[i + 3], T[i + 4], T[i + 5])
      i = i + 7
    elseif op == 4 then
      if cp ~= 0 then fillp() cp = 0 end
      line(T[i + 2], T[i + 3], T[i + 4], T[i + 5], T[i + 6])
      i = i + 7
    elseif op == 3 then
      if cp ~= 0 then fillp() cp = 0 end
      rectb(T[i + 2], T[i + 3], T[i + 4], T[i + 5], T[i + 6])
      i = i + 7
    else
      cls(T[i + 2])
      i = i + 3
    end
  end
  local t1 = time()
  local d = t1 - t0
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
    w, h)], bytes: {part: bytes}}."""
    from runtime.carts.moyimg import encode_moyimg
    rp = island_convert.Replay(scene_dir)
    doc = rp.doc
    lowered, out, _shapes = lower(doc, rp)
    order = [s["id"] for s in doc["shots"] if s["id"] in lowered and (shots is None or s["id"] in shots)]
    if shots is not None:
        out = {k: v for k, v in out.items() if k in shots}
    W, H = doc["w"], doc["h"]
    uses, boxes = {}, {}
    for sid in order:
        for k, (hold, ops) in enumerate(lowered[sid]):
            seen = [o for o in ops if o["op"] != SPR or _seen(o, W, H, boxes)]
            lowered[sid][k] = (hold, seen)
            for o in seen:
                if o["op"] == SPR:
                    uses.setdefault(o["img"], set()).add(sid)
    groups = {}
    for iid, sids in uses.items():
        groups.setdefault(tuple(sorted(sids, key=order.index)), []).append(iid)
    sizes = {i: (boxes[i][2] - boxes[i][0], boxes[i][3] - boxes[i][1]) for i in uses}
    keys = sorted(groups, key=lambda g: (order.index(g[0]), len(g)))
    where, atlases = pack([sorted(groups[g]) for g in keys], sizes)
    os.makedirs(os.path.join(cart_dir, "images"), exist_ok=True)
    for old in os.listdir(os.path.join(cart_dir, "images")):
        if old.endswith(".moyimg"):
            os.remove(os.path.join(cart_dir, "images", old))
    names, part = [], {"images": 0}
    for k, (w, h, ids) in enumerate(atlases):
        px = bytearray([KEY]) * (w * h)
        for i in ids:
            iw, _ih, data = rp.images[i]
            u0, v0, u1, v1 = boxes[i]
            _a, x, y = where[i]
            for j in range(v1 - v0):
                px[(y + j) * w + x:(y + j) * w + x + u1 - u0] = data[(v0 + j) * iw + u0:(v0 + j) * iw + u1]
        for i in ids:
            _a, x, y = where[i]
            where[i] = (k, x - boxes[i][0], y - boxes[i][1])          # the image's (0, 0) in the atlas
        name = "a%02d" % k
        names.append((name, w, h))
        text = encode_moyimg(w, h, bytes(px))
        with open(os.path.join(cart_dir, "images", name + ".moyimg"), "w", encoding="utf-8") as f:
            f.write(text)
        part["images"] += len(text)
    rows, blob = [], b""
    for sid in order:
        seg = _segment(lowered[sid], where)
        need = sorted({where[o["img"]][0] + 1 for _h, ops in lowered[sid] for o in ops if o["op"] == SPR})
        rows.append('  {"%s", %d, %d, {%s}},' % (sid, len(blob), len(seg), ", ".join(map(str, need))))
        blob += seg
    with open(os.path.join(cart_dir, "film.bin"), "wb") as f:
        f.write(blob)
    lua = (PLAYER.replace("@FPS@", str(doc["fps"])).replace("@RATE@", str(RATE)).replace("@STATS@", str(STATS))
           .replace("@ATLAS@", ", ".join('"%s"' % n for n, _w, _h in names)).replace("@SHOTS@", "\n".join(rows)))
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
    return {"included": order, "left_out": out, "atlases": names, "bytes": part,
            "pixels": sum(w * h for _n, w, h in names), "images": len(uses)}


def report(info):
    print("cart: %s; left out: %s" % (", ".join(info["included"]) or "none",
                                     "; ".join("%s (%s)" % kv for kv in sorted(info["left_out"].items())) or "none"))
    print("  %d images in %d atlases, %d decoded px; %s" % (
        info["images"], len(info["atlases"]), info["pixels"],
        ", ".join("%s %d B" % kv for kv in sorted(info["bytes"].items()))))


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
