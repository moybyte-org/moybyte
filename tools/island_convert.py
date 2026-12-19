#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   -- the viewer, in node   the viewer's script run behind a stub page
#   NodeMissing              no node on this machine to run the viewer in
#   viewer_shots             the film's shots and their lengths, as the viewer has them
#   plan                     which picture each film frame is
#   trace                    the film as the viewer drew it: ops, pixels, images
#   Trace                    one trace: frames, images, surfaces, the effects' labels
#   -- the scene             the draw lists, images and colour tables a cart draws
#   treatment                how an effect enters the scene: art, a bake insert, or left an effect
#   scene                    the trace lowered to scene.json's shots
#   write                    scene.json and the images, into a folder
#   inventory                per shot, the images it draws and their bytes
#   -- the replay            the scene drawn again, pixel by pixel
#   Replay                   draws scene.json's ops into surfaces as a cart would
#   effects                  every effect drawn as art or an insert, and what it costs
#   verify                   the replay against the viewer's own frames
#   main                     the command line
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Nikola Jovicic
"""Convert the Moybyte Island film into a draw list and the images it draws.

    python3 tools/island_convert.py /tmp/island                   # the whole film
    python3 tools/island_convert.py /tmp/island --shot shot02     # one shot (repeatable)
    python3 tools/island_convert.py /tmp/island --verify          # ...and replay it against the viewer
    python3 tools/island_convert.py /tmp/island --cart /tmp/island.moy        # ...and the Lua cart (tools/island_cart.py)

The film is the viewer's (docs/design/moy_island_look/index.html), run in node
behind a stub page (_PAGE) at the 320x240 framing, FPS frames a second as the
viewer draws a display's frames, each shot sampled at its RATES (`plan` says
which picture a frame is; a picture sampled below FPS is held its frames). The viewer's draw list (MOY_SCENE.renderTraced with
{ops: true}; its comment in index.html says what it logs) gives each frame as
the ordered things composed into each of its surfaces. This writes, into OUT:

  images/<kind>/<id>.png   every distinct image the list draws: a 64-colour
                           indexed PNG whose index 64 is the key (transparent).
                           Kinds: background (an opaque backdrop), layer (a
                           keyed layer), char (a character frame as its cell),
                           prop (any other sprite cell, and art a function
                           draws whole), game (a piece of the game's
                           picture on a screen, CUT), art (an effect's pixels,
                           TREATMENT, or a frame's shapes, BUDGET), bake (an
                           insert's pixels in one frame, TREATMENT),
                           overlay (drawn over a picture in place of tints,
                           TINT), mask (where a tint applies, --tint).
  scene.json               per shot, its frames as draw lists, each held for
                           `hold` frames at `fps`; the colour tables the ops
                           name (`pals`); the sound's cues, and its voices
                           (each sound the mix makes, as the call that
                           makes it: MOY_SCENE.voices()), per shot from its
                           start.

A draw list is a list of ops, each on surface `s` (0 is the frame; the others
are buffers a `surf` op carries onto another surface):

  clear  {c}                          the whole surface one colour
  img    {img, x, y, sc, flip, src?, pal?, clip?}
                                      an image's src rect [x, y, w, h] (the
                                      whole image without one), flipped left-
                                      right when flip, scaled by sc, its top-
                                      left at (x, y), each colour through the
                                      table pal, inside clip [x0, y0, x1, y1);
                                      key pixels not drawn
  rect   {x, y, w, h, c, fill, pat?, clip?}  filled, or its 1 px outline
  line   {x0, y0, x1, y1, c, clip?}   Bresenham, both ends drawn
  circle {cx, cy, r, c, fill, pat?, clip?}   midpoint outline, or every pixel within
                                      r; pat is fillp's: the pixel (x, y) of
                                      the surface is a hole (left as it was)
                                      where bit 15 - ((y & 3) * 4 + (x & 3))
                                      of pat is set
  surf   {src, x, y, sc, flip, key, rect}   surface src drawn like an img; its
                                      pixels equal to key (-1: none) not drawn
  tint   {img, x, y, pal}             each pixel under the image's non-key
                                      pixels mapped through pal (NOT an op of
                                      the cart's set: only with --tint, TINT)
  fx     {name, n}                    an effect: n pixels the viewer writes
                                      that no op above draws (replay skips it)

An op made from an effect carries `fx`, its place among the frame's effects;
one drawn unlike the film on purpose carries `accept`, the reason: "dither"
(SCREEN_DITHER) or "glass" (TINT).

--verify rebuilds every frame from scene.json and the images (the ops above,
fx skipped) and compares it with the viewer's own frame: per shot the frames
that match exactly with no tint showing, and given the tints too; the frames
that differ only where an op marked accept draws (accepted difference); for
the rest the pixels that differ, each laid to the effects whose writes it
carries; the most draws and full-screen keyed draws in a frame; the large
images (over LARGE px a side) the shot draws; and per art or insert effect its
images and the pixels it writes (report.json beside scene.json).
"""

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import ChainMap, Counter, defaultdict
from fractions import Fraction

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

FPS = 60                        # the film's frames a second: the viewer animates its camera, light and effects
                                # every display frame, its characters on 12 fps ticks (5 frames each here)
# A shot sampled below FPS, at a rate that divides it: one whose own animation is new pixels every frame (a bake
# insert's images) or long draw lists, where the console's 256 images a run, the atlases the T-Deck decodes a
# second and the lists it reads cannot follow FPS (Shot 09's water and staves, Shot 11's rings).
RATES = {"shot09": 12, "shot11": 30}
KEY = 64
LARGE = 64                      # a character frame drawn wider or taller than this is large
VIEWER = os.path.join(ROOT, "docs", "design", "moy_island_look")
FRAMING = "tdeck"               # the viewer's 320x240 framing
TOD = "morning"


class NodeMissing(RuntimeError):
    """This machine has no node to run the viewer in."""


# -- the viewer, in node -------------------------------------------------------

# What the viewer's script touches of a page, as build_assets.py's harness
# stubs it (render_viewer_frames_via_node).
_PAGE = """
const makeEl = () => ({
  style: {}, classList: { toggle() {}, add() {}, remove() {} }, className: "", textContent: "",
  innerHTML: "", width: 340, height: 200, title: "", dataset: {},
  appendChild() {}, addEventListener() {},
  getBoundingClientRect() { return { left: 0, top: 0, width: 340, height: 200 }; },
  getContext(kind) {
    if (kind === "webgl2") return null;
    return { createImageData(w, h) { return { data: new Uint8ClampedArray(w * h * 4) }; },
             putImageData() {}, fillRect() {}, imageSmoothingEnabled: false };
  },
});
const els = new Map();
globalThis.window = globalThis;
globalThis.location = { protocol: "file:", hash: "" };
globalThis.requestAnimationFrame = () => 0;
globalThis.addEventListener = () => {};
globalThis.document = {
  getElementById(id) { if (!els.has(id)) els.set(id, makeEl()); return els.get(id); },
  createElement() { return makeEl(); },
  querySelectorAll() { return []; },
};
"""

def _node(body, *args):
    """What `body` (JavaScript, run once the viewer is ready) writes to
    stdout, the viewer's own script and its layers loaded before it; `args`
    go to node before the script."""
    if shutil.which("node") is None:
        raise NodeMissing("no node on PATH to run the film's viewer in")
    proc = subprocess.run(["node", *args], input=_script(body)[0].encode("utf-8"), capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError("the viewer failed in node:\n" + proc.stderr.decode("utf-8", "replace"))
    return proc.stdout


def viewer_shots():
    """[(shot id, its length in seconds as a Fraction)], in the film's order."""
    got = json.loads(_node("process.stdout.write(JSON.stringify(window.MOY_SCENE.shots));"))
    return [(s, Fraction(str(got["len"][s]))) for s in got["order"]]


def plan(shots, fps, rates=None):
    """[[(shot id, seconds into it)] a shot] for the film of `shots`
    ([(id, length)]) at `fps`: the shots end to end, each as long as the
    viewer says (MOY_SCENE.shots), film frame k the picture at k / fps
    seconds, the shot that time falls in drawn at its own time, sampled at
    its rate in `rates` ({id: frames a second dividing fps}; fps without
    one): the picture at the last of its rate's ticks."""
    out, start, k = [], Fraction(0), 0
    for sid, length in shots:
        out.append([])
        rate = (rates or {}).get(sid, fps)
        if fps % rate:
            raise ValueError("%s's rate %d does not divide %d" % (sid, rate, fps))
        while Fraction(k, fps) < start + length:
            at = Fraction(k, fps) - start
            out[-1].append((sid, float(Fraction(int(at * rate), rate))))
            k += 1
        start += length
    return [s for s in out if s]



_DRIVER = """
const fs = require("fs");
const reqs = %s;
const S = window.MOY_SCENE;
S.state.framing = %s;
S.state.tod = %s;
S.state.lighting = true;
S.state.mouseX = 0;
S.state.mouseY = 0;
const go = (shot) => { S.state.shot = shot; S.applyLayout(); };
for (const [shot, t] of reqs) { go(shot); S.renderTraced(t, { learn: true }); }
const out = (o) => process.stdout.write(JSON.stringify(o) + "\\n");
const b64 = (a) => Buffer.from(a.buffer, a.byteOffset, a.length).toString("base64");
const fd = fs.openSync(%s, "w");
for (const [shot, t] of reqs) {
  go(shot);
  const r = S.renderTraced(t, { ops: true });
  for (const im of r.images) out({ image: im.id, kind: im.kind, w: im.w, h: im.h, data: b64(im.data) });
  for (const o of r.ops) if (o.vals) { o.v = b64(o.vals); delete o.vals; }
  out({ shot, t, cut: r.cut, ops: r.ops });
  fs.writeSync(fd, r.frame);
}
fs.closeSync(fd);
for (const L of S.drawListLayers()) out({ image: L.id, kind: L.kind, w: L.w, h: L.h, data: b64(L.data) });
let cues = [], voices = [];
try { cues = S.cues(); voices = S.voices(); } catch (e) { cues = voices = null; }
out({ surfaces: S.drawListSurfaces(), pals: S.drawListPals(), cues, voices, palette: window.MOY_ISLAND_BUNDLE.moy64 });
"""


def _script(body):
    """(the node script running `body` once the viewer is ready, a function
    from a script line to its line in index.html)."""
    with open(os.path.join(VIEWER, "index.html"), encoding="utf-8") as f:
        html = f.read()
    needle = '<script src="layers_bundle.js"></script>'
    s0 = html.index("<script>", html.index(needle) + len(needle)) + len("<script>")
    with open(os.path.join(VIEWER, "layers_bundle.js"), encoding="utf-8") as f:
        bundle = f.read()
    prefix = _PAGE + "\n" + bundle + "\n"
    script = prefix + "\n".join((
        html[s0:html.index("</script>", s0)],
        "(async () => {", "await window.MOY_SCENE.ready;", body,
        "})().catch((e) => { console.error(e); process.exit(1); });", ""))
    skip, base = prefix.count("\n"), html[:s0].count("\n")
    return script, (lambda line: base + line - skip if line > skip else 0)


class Trace:
    """The viewer's film as it drew it: per frame its shot, time, cut-in and
    ops (fx with their pixels), its pixels; the images; the surfaces."""

    def __init__(self, reqs, lines, pixels, html_line):
        self.frames, self.images = [], {}
        self.pixels = pixels
        self.html_line = html_line
        for line in lines:
            o = json.loads(line)
            if "image" in o:
                self.images[o["image"]] = dict(kind=o["kind"], w=o["w"], h=o["h"],
                                               data=base64.b64decode(o["data"]))
            elif "ops" in o:
                for op in o["ops"]:
                    if "v" in op:
                        op["vals"] = base64.b64decode(op.pop("v"))
                self.frames.append(o)
            else:
                self.surfaces = {s["id"]: (s["w"], s["h"]) for s in o["surfaces"]}
                self.pals = o["pals"]
                self.cues = o["cues"]
                self.voices = o["voices"]
                self.palette = o["palette"]
        assert len(self.frames) == len(reqs) == len(pixels)
        self.w, self.h = self.surfaces[0]

    def label(self, op):
        """An fx op's effect: the function that wrote it, where (lines of
        index.html between the calls out either side of the writes, and the
        comment nearest them) or the name the viewer gave it (dlMark)."""
        if op["fn"].startswith("layer "):
            return op["fn"] + " (its loop's own animation)"
        if op.get("mark"):
            return "%s: %s" % (op["fn"], op["mark"])
        a, b = self.html_line(op["a"]), self.html_line(op["b"])
        note = _comment(a, b)
        return "%s L%s-%s%s" % (op["fn"] or "?", a or "start", b or "end", " " + note if note else "")


_HTML = []


def _comment(a, b):
    """The comment nearest the lines a..b of index.html (0: unknown) inside
    one function: the first after a when a comes before b, else the last
    above b, else the first after a."""
    if not _HTML:
        with open(os.path.join(VIEWER, "index.html"), encoding="utf-8") as f:
            _HTML.extend(f.read().split("\n"))
    if a and b and a < b:
        span = range(a + 1, b)
    elif b:
        span = range(b - 1, max(a, b - 80) - 1, -1)
    elif a:
        span = range(a + 1, a + 80)
    else:
        return ""
    for n in span:
        text = _HTML[n - 1].strip()
        if text.startswith("function ") or _HTML[n - 1].startswith("  function "):
            return ""
        if text.startswith("//"):
            return text[:72]
    return ""


def trace(shots=None, pick=None):
    """The Trace of the film's `shots` (ids; None: every shot), only the frames `pick` names when given
    ({shot id: [its frame indices]}: the layers then learn from those frames alone)."""
    table = [s for s in viewer_shots() if shots is None or s[0] in shots]
    missing = set(shots or ()) - {s[0] for s in table}
    if missing:
        raise ValueError("the viewer has no %s" % ", ".join(sorted(missing)))
    reqs = [r for shot in plan(table, FPS, RATES) for k, r in enumerate(shot)
            if pick is None or k in pick.get(r[0], ())]
    once = list(dict.fromkeys(reqs))                # a held picture is drawn once
    with tempfile.TemporaryDirectory() as tmp:
        raw = os.path.join(tmp, "frames")
        out = _node(_DRIVER % (json.dumps(once), json.dumps(FRAMING), json.dumps(TOD), json.dumps(raw)),
                    "--max-old-space-size=6144")
        with open(raw, "rb") as f:
            data = f.read()
    lines = out.decode("utf-8").splitlines()
    n = len(data) // len(once)
    tr = Trace(once, lines, [data[i * n:(i + 1) * n] for i in range(len(once))], _script("")[1])
    at = {r: i for i, r in enumerate(once)}
    tr.frames = [tr.frames[at[r]] for r in reqs]
    tr.pixels = [tr.pixels[at[r]] for r in reqs]
    tr.table = table
    return tr


# -- the scene ---------------------------------------------------------------------

def _crop(img):
    """(x, y, w, h) of an image's non-key pixels, or None."""
    w, h, d = img["w"], img["h"], img["data"]
    rows = [y for y in range(h) if d[y * w:(y + 1) * w].count(KEY) < w]
    if not rows:
        return None
    x0, x1 = w, 0
    for y in rows:
        r = d[y * w:(y + 1) * w]
        x0 = min(x0, next(i for i, c in enumerate(r) if c != KEY))
        x1 = max(x1, w - next(i for i, c in enumerate(reversed(r)) if c != KEY))
    return x0, rows[0], x1 - x0, rows[-1] + 1 - rows[0]


# How an effect (an fx the viewer logs) enters the scene, by the start of its name:
#   art     (DEFAULT: any effect not named here) its pixels, cut into clusters (CLUSTER), each a keyed image of
#           its own ("art" kind; one image per distinct content, a piece of a larger one drawn through a
#           src rect): static art drawn per pixel and small animations, a frame an image
#   insert  a bake: the video-like or procedural region, its pixels at that point of the list one keyed
#           image a frame over their box ("bake" kind; one image per distinct frame), which the cart draws
#           whole only where a shot starts and otherwise only where its picture changed (tools/island_cart.py)
#   fx      left an effect, the residual
TREATMENT = (
    ("renderCloseView: the boot animation's picture", "insert"),
    ("renderFrameX1: the sun's god rays", "insert"),
    ("layer s09_cove_water", "insert"),                                     # the tide
    # A dithered glow pulsing in a swaying layer, the road's flying coil, scrolling staves: as art each frame is
    # images of its own clusters; as an insert, one image painted only where it changed
    ("layer 05_near_island (", "insert"),
    ("layer 07_game_machine (", "insert"),
    ("renderShot08: the peeled road's coiled ribbon", "insert"),
    ("renderShot09: the musical staves", "insert"),
)
DEFAULT = "art"                 # the treatment of an effect TREATMENT does not name
CLUSTER = 8                     # an art effect's pixels in touching CLUSTER-px cells are one image
SPARSE = 8                      # ...re-cut in 2 px cells where it covers under 1/SPARSE of a box over LARGE^2


# Shot 05's shake moves the inside view's backdrop and glass while their dither stays on the screen's 4x4
# grid, so each shake offset is another backdrop (`~pXY`, the offset mod 4) and another set of glass masks.
# Off (the default), a frame shaken off phase draws the ~p00 backdrop and the masks drawn over it: the
# dither moves with the art, and those frames differ from the film (verify's "accepted").
SCREEN_DITHER = False
_PHASE = re.compile(r"~p(\d)(\d)$")


def _pin_dither(shots, images):
    """Point every off-phase backdrop draw of `shots` at its ~p00 image (when `images` has it) and the glass
    masks over it at the ones a ~p00 frame of its shot draws, each such op marked accept "dither"."""
    for shot in shots:
        base, frames = {}, [f["ops"] for f in shot["frames"]]
        for ops in frames:
            if any(o.get("kind") == "background" and o["img"].endswith("~p00") for o in ops):
                for o in ops:
                    if o["op"] == "tint":
                        base.setdefault((o["img"].split("~")[0], o["pal"]), o["img"])
        for ops in frames:
            bg = [o for o in ops if o.get("kind") == "background" and _PHASE.search(o["img"])]
            if not bg or _PHASE.sub("~p00", bg[0]["img"]) not in images or bg[0]["img"].endswith("~p00"):
                continue
            bg[0].update(img=_PHASE.sub("~p00", bg[0]["img"]), accept="dither")
            for o in ops:
                if o["op"] == "tint" and (o["img"].split("~")[0], o["pal"]) in base:
                    o.update(img=base[(o["img"].split("~")[0], o["pal"])], accept="dither")


# The cart's set has no tint (a remap of what is drawn already). Off (the default), the screen glass's three
# tints (GLASS) become a backdrop drawn from a copy with the glass's tables applied under their masks, and a
# keyed overlay image a shot where the tints were, over the characters, the game and the shapes, its pixels
# chosen against the film (`_glass`). The backdrop's pixels are then the film's, and the foreground's differ
# where a moving one met the glass (verify's "accepted": the overlay's box, the whole glass). Any other tint is exact: what lies under
# its mask drawn again through its table, once per rectangle of the mask, or everything drawn through the
# table and redrawn plain once per rectangle of the rest when that is fewer draws. On, the film's tints stay.
TINT = False
GLASS = ("glassLine", "glassShade", "glassGlare")


def _rects(mask, invert=False):
    """[x0, y0, x1, y1) rectangles covering the non-key pixels of mask (w, h, data), or the key ones when
    invert: each row's runs, a run the row below repeats merged into one."""
    w, h, d = mask
    rects, live = [], {}
    for y in range(h + 1):
        runs, x = [], 0
        while y < h and x < w:
            if (d[y * w + x] == KEY) != invert:
                x += 1
                continue
            a = x
            while x < w and (d[y * w + x] == KEY) == invert:
                x += 1
            runs.append((a, x))
        nxt = {r: live.pop(r, y) for r in runs}
        rects += [[a, y0, b, y] for (a, b), y0 in live.items()]
        live = nxt
    return rects


def _bbox(o, images):
    """[x0, y0, x1, y1) round what the op o can draw on its surface (None: unbounded)."""
    k = o["op"]
    if k == "rect":
        b = [o["x"], o["y"], o["x"] + o["w"], o["y"] + o["h"]]
    elif k == "line":
        b = [min(o["x0"], o["x1"]), min(o["y0"], o["y1"]), max(o["x0"], o["x1"]) + 1, max(o["y0"], o["y1"]) + 1]
    elif k == "circle":
        b = [o["cx"] - o["r"], o["cy"] - o["r"], o["cx"] + o["r"] + 1, o["cy"] + o["r"] + 1]
    elif k == "img":
        sw, sh = o["src"][2:] if "src" in o else (images[o["img"]]["w"], images[o["img"]]["h"])
        b = [o["x"], o["y"], o["x"] + sw * o["sc"], o["y"] + sh * o["sc"]]
    else:
        return None
    c = o.get("clip")
    return [max(b[0], c[0]), max(b[1], c[1]), min(b[2], c[2]), min(b[3], c[3])] if c else b


def _meet(a, b):
    """The rectangle a and b share, or None (a None is the whole surface)."""
    if a is None or b is None:
        return b if a is None else a
    m = [max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])]
    return m if m[0] < m[2] and m[1] < m[3] else None


def _through(o, r, pal, images, pals):
    """The op o drawn inside the rectangle r (None: everywhere) through the table named pal (None: as it
    is), or None where it draws nothing there; a table over an image's own is their composite, added to pals."""
    o = dict(o)
    if pal is not None and o["op"] == "img":
        if "pal" in o:
            name = "%s.%s" % (pal, o["pal"])
            pals.setdefault(name, [pals[pal][c] for c in pals[o["pal"]]])
            o["pal"] = name
        else:
            o["pal"] = pal
    elif pal is not None:
        o["c"] = pals[pal][o["c"]]
    if r is None:
        return o
    if o["op"] == "clear":
        o = {"op": "rect", "s": o["s"], "x": r[0], "y": r[1], "w": r[2] - r[0], "h": r[3] - r[1], "c": o["c"], "fill": 1}
    if o["op"] == "rect" and o["fill"] and "pat" not in o:
        m = _meet(r, _bbox(o, images))
        if m:
            o.update(x=m[0], y=m[1], w=m[2] - m[0], h=m[3] - m[1])
        return m and o
    clip = _meet(r, o.get("clip"))
    if clip is None or _meet(clip, _bbox(o, images)) is None:
        return None
    o["clip"] = clip
    return o


def _untint(shots, tr, images, pals):
    """Replace every tint of `shots` by ops of the cart's set (TINT); the overlay images it draws are added to
    images, the tables it composes to pals."""
    k = 0
    for shot in shots:
        for f in shot["frames"]:
            ops = f["ops"]
            if any(o["op"] == "tint" and o["pal"] in GLASS for o in ops):
                _glass_frame(f, k, shot["id"], images, pals)
            out = []
            for o in f["ops"]:
                out += _redraw(o, out, tr.surfaces[o["s"]], images, pals) if o["op"] == "tint" else [o]
            f["ops"] = out
            k += f["hold"]
    _glass(shots, tr, images)


def _glass_frame(f, k, sid, images, pals):
    """Mark the frame f (the film's frame k, of the shot sid) for `_glass`: its glass tints out, the backdrop
    under them drawn from a copy with their tables applied under their masks (`_tinted`), and an overlay op
    where the first tint was, one overlay for the frames of a shot with the glass in one place."""
    ops = f["ops"]
    at = next(i for i, o in enumerate(ops) if o["op"] == "tint" and o["pal"] in GLASS)
    masks = [o for o in ops if o["op"] == "tint" and o["pal"] in GLASS]
    if any(m["s"] != 0 or (m["x"], m["y"]) != (masks[0]["x"], masks[0]["y"]) for m in masks):
        raise ValueError("the glass's masks lie on one place of the frame")
    back = max([i for i, o in enumerate(ops[:at]) if o.get("kind") == "background" and o["s"] == 0] or [-1])
    if back >= 0 and ops[back]["op"] == "img" and ops[back]["sc"] == 1 and not ops[back]["flip"] \
            and "pal" not in ops[back] and "clip" not in ops[back]:
        ops[back] = dict(ops[back], img=_tinted(ops[back], masks, images, pals))
    key = (tuple((m["img"], m["pal"]) for m in masks), (masks[0]["x"], masks[0]["y"]), sid)
    over = {"op": "img", "s": 0, "kind": "overlay", "glass": key, "frame": k, "x": masks[0]["x"],
            "y": masks[0]["y"], "sc": 1, "flip": 0, "accept": "glass"}
    rest = [o for o in ops if not (o["op"] == "tint" and o["pal"] in GLASS)]
    f["ops"] = rest[:at] + [over] + rest[at:]


def _tinted(o, masks, images, pals):
    """The id of the image the op o draws (at 1:1, unflipped) with each pixel under one of the masks (tint ops)
    mapped through that mask's table, made on first use."""
    iid = "%s~glass~%d~%d" % (o["img"], o["x"], o["y"]) + ("~%d~%d~%d~%d" % tuple(o["src"]) if "src" in o else "")
    if iid not in images:
        m = images[o["img"]]
        data = bytearray(m["data"])
        sx, sy, sw, sh = o.get("src") or (0, 0, m["w"], m["h"])
        for t in masks:
            k, tab = images[t["img"]], pals[t["pal"]]
            for j in range(k["h"]):
                v = t["y"] + j - o["y"] + sy
                if not sy <= v < sy + sh:
                    continue
                for i in range(k["w"]):
                    u = t["x"] + i - o["x"] + sx
                    if sx <= u < sx + sw and k["data"][j * k["w"] + i] != KEY and data[v * m["w"] + u] != KEY:
                        data[v * m["w"] + u] = tab[data[v * m["w"] + u]]
        images[iid] = dict(m, data=bytes(data))
    return iid


def _glass(shots, tr, images):
    """Make the overlay images the frames `_glass_frame` marked draw: per pixel under the glass's masks, the
    colour, or no pixel, nearest the film (Euclidean in RGB, summed over the frames that draw that overlay)
    over what each frame drew there, among the colours no farther from the film than what was drawn in any
    of those frames: a pixel whose film colour comes and goes with a moving character is left as drawn, so
    the overlay never paints one frame's character into another."""
    pal = [tuple(rgb) for rgb in tr.palette]
    dist = [[sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5 for b in pal] for a in pal]
    rp = Replay.__new__(Replay)
    rp.dims, rp.pals, rp._runs, rp.clip = dict(tr.surfaces), {}, {}, None
    rp.images = {i: (m["w"], m["h"], m["data"]) for i, m in images.items()}
    W, H = tr.surfaces[0]
    votes = defaultdict(lambda: defaultdict(Counter))       # {key: {pixel: {(drawn, film): frames}}}
    for shot in shots:
        for f in shot["frames"]:
            over = next((o for o in f["ops"] if "glass" in o), None)
            if over is None:
                continue
            rp.start()
            for o in f["ops"]:
                if o is over:
                    break
                if o["op"] != "fx":
                    rp.op(o)
            key, now, film = over["glass"], rp.surf[0], tr.pixels[over["frame"]]
            m0 = images[key[0][0][0]]
            x0, y0 = key[1]
            for iid, _p in key[0]:
                d = images[iid]["data"]
                for j in range(m0["h"]):
                    if not 0 <= y0 + j < H:
                        continue
                    for i in range(m0["w"]):
                        if d[j * m0["w"] + i] != KEY and 0 <= x0 + i < W:
                            p = (y0 + j) * W + x0 + i
                            votes[key][j * m0["w"] + i][(now[p], film[p])] += f["hold"]
    pick, cache = {}, {}
    for key, px in votes.items():
        m0 = images[key[0][0][0]]
        data = bytearray([KEY]) * (m0["w"] * m0["h"])
        for i, c in px.items():
            sig = tuple(sorted(c.items()))
            if sig not in cache:
                leave = sum(n * dist[a][b] for (a, b), n in sig)
                cost, best = min([(sum(n * dist[col][b] for (_a, b), n in sig), col) for col in range(len(pal))
                                  if all(dist[col][b] <= dist[a][b] for (a, b), _n in sig)] or [(leave, KEY)])
                cache[sig] = best if cost < leave else KEY
            data[i] = cache[sig]
        pick[key] = bytes(data)
    names = {}
    for shot in shots:
        for f in shot["frames"]:
            for o in f["ops"]:
                if "glass" in o:
                    key = o.pop("glass")
                    del o["frame"]
                    m0 = images[key[0][0][0]]
                    data = pick.get(key) or bytes([KEY]) * (m0["w"] * m0["h"])
                    if data not in names:
                        names[data] = "glass~%d" % (len(names) + 1)
                        images[names[data]] = dict(kind="overlay", w=m0["w"], h=m0["h"], data=data)
                    o["img"] = names[data]


def _redraw(t, before, dims, images, pals):
    """The ops replacing the tint t on a surface of dims (w, h), `before` the ops drawn ahead of it in its
    frame: what lies under its mask drawn again through its table, once per rectangle of the mask; or, when
    fewer, those ops drawn through the table (rewritten in `before`) and again plain once per rectangle of the
    rest of the surface."""
    m, (W, H) = images[t["img"]], dims
    under = [i for i, o in enumerate(before) if o["s"] == t["s"]]
    if any(before[i]["op"] not in ("clear", "img", "rect", "line", "circle") for i in under):
        raise ValueError("a tint over %s cannot be drawn again" % sorted({before[i]["op"] for i in under}))
    full = bytearray([KEY]) * (W * H)
    for y in range(max(0, t["y"]), min(H, t["y"] + m["h"])):
        for x in range(max(0, t["x"]), min(W, t["x"] + m["w"])):
            full[y * W + x] = m["data"][(y - t["y"]) * m["w"] + x - t["x"]]
    direct = [d for i in under for r in _rects((W, H, full))
              for d in [_through(before[i], r, t["pal"], images, pals)] if d]
    inverse = [d for i in under for r in _rects((W, H, full), invert=True)
               for d in [_through(before[i], r, None, images, pals)] if d]
    if len(inverse) < len(direct):
        for i in under:
            before[i] = _through(before[i], None, t["pal"], images, pals)
        return inverse
    return direct


# A frame of more draws than BUDGET has its runs of consecutive shapes (rect, line, circle) on one surface,
# the longest first, drawn as the art images of what they leave (their pixels in clusters, CLUSTER) until it
# is under: the comets' lines, the ribbons' dots, the iris's rects.
BUDGET = 150


def _flatten(shots, dims, arts):
    """Bring every frame of `shots` under BUDGET draws where its shapes allow, as art images (arts)."""
    for shot in shots:
        for f in shot["frames"]:
            ops = f["ops"]
            runs, i = [], 0
            while i < len(ops):
                j = i
                while j < len(ops) and ops[j]["op"] in ("rect", "line", "circle") and ops[j]["s"] == ops[i]["s"]:
                    j += 1
                if j - i > 1:
                    runs.append((i, j))
                i = max(j, i + 1)
            draws, swap = sum(o["op"] in DRAWS for o in ops), {}
            for i, j in sorted(runs, key=lambda r: r[0] - r[1]):
                if draws <= BUDGET:
                    break
                swap[i] = (j, _shapes(ops[i:j], dims[ops[i]["s"]], arts, shot["id"]))
                draws -= j - i - len(swap[i][1])
            out, i = [], 0
            while i < len(ops):
                if i in swap:
                    out += swap[i][1]
                    i = swap[i][0]
                else:
                    out.append(ops[i])
                    i += 1
            f["ops"] = out


def _shapes(run, dims, arts, sid):
    """The art image draws of the pixels the shapes `run` leave on a surface of dims."""
    W, H = dims
    rp = Replay.__new__(Replay)
    rp.dims, rp.images, rp.pals, rp._runs, rp.clip = {0: dims}, {}, {}, {}, None
    rp.start()
    rp.surf[0][:] = bytes([KEY]) * (W * H)
    for o in run:
        rp.op(dict(o, s=0))
    buf, runs, vals, i = rp.surf[0], [], bytearray(), 0
    while i < W * H:
        if buf[i] == KEY:
            i += 1
            continue
        a = i
        while i < W * H and buf[i] != KEY:
            i += 1
        runs += [a, i - a]
        vals += buf[a:i]
    return [{"op": "img", "s": run[0]["s"], "kind": "art", "img": arts.id("shapes " + sid, cw, ch, data),
             "x": x, "y": y, "sc": 1, "flip": 0}
            for c in _clusters(runs, bytes(vals), W) for x, y, cw, ch, data in _tiles(*c)]


def _tiles(x, y, w, h, data):
    """[(x, y, w, h, data)] of the image data (w x h at x, y) in LARGE-px tiles, each cut to its pixels."""
    out = []
    for ty in range(0, h, LARGE):
        for tx in range(0, w, LARGE):
            tw, th = min(LARGE, w - tx), min(LARGE, h - ty)
            t = {"w": tw, "h": th, "data": b"".join(data[(ty + j) * w + tx:(ty + j) * w + tx + tw] for j in range(th))}
            box = _crop(t)
            if box:
                bx, by, bw, bh = box
                out.append((x + tx + bx, y + ty + by, bw, bh, b"".join(
                    t["data"][(by + j) * tw + bx:(by + j) * tw + bx + bw] for j in range(bh))))
    return out


SHARE = 8                       # a prop whose first SHARE or more columns a larger one of its tag holds draws them from it


def _columns(a, b):
    """The most leading columns of image a that image b holds in its own leading columns (any rows), and
    the row of b they start at."""
    best = (0, 0)
    for dy in range(b["h"] - a["h"] + 1):
        p = 0
        while p < a["w"] and p < b["w"] and all(a["data"][y * a["w"] + p] == b["data"][(y + dy) * b["w"] + p]
                                                for y in range(a["h"])):
            p += 1
        best = max(best, (p, dy))
    return best


def _share_columns(shots, images):
    """Draw each prop of `shots` that shares its leading columns with a larger one of its tag (Shot 13's
    unrolling blueprint: the sheet so far, then its lifting edge) as those columns of the larger one through
    a src rect and the rest as an image of its own, added to images."""
    swap, kept = {}, defaultdict(list)
    props = [i for i, m in images.items() if m["kind"] == "prop"]
    for iid in sorted(props, key=lambda i: (-images[i]["w"] * images[i]["h"], i)):
        a = images[iid]
        p, dy, big = max([_columns(a, images[b]) + (b,) for b in kept[iid.split("~")[0]]] or [(0, 0, None)])
        if p < SHARE:
            kept[iid.split("~")[0]].append(iid)
            continue
        rest = None
        if p < a["w"]:
            rest = iid + "~rest"
            images[rest] = dict(kind="prop", w=a["w"] - p, h=a["h"], data=b"".join(
                a["data"][y * a["w"] + p:(y + 1) * a["w"]] for y in range(a["h"])))
        swap[iid] = (big, p, dy, rest)
    for shot in shots:
        for f in shot["frames"]:
            out = []
            for o in f["ops"]:
                if o.get("img") not in swap or "src" in o:
                    out.append(o)
                    continue
                big, p, dy, rest = swap[o["img"]]
                w, sc = images[o["img"]]["w"], o["sc"]
                out.append(dict(o, img=big, src=[0, dy, p, images[o["img"]]["h"]],
                                x=o["x"] + (w - p) * sc if o["flip"] else o["x"]))
                if rest:
                    out.append(dict(o, img=rest, x=o["x"] if o["flip"] else o["x"] + p * sc))
            f["ops"] = out


CUT = ("game",)                 # the kinds of image drawn as their clusters (CLUSTER): the game's tiles and sprites


def _cut_kinds(shots, images):
    """Draw each whole image of a CUT kind in `shots` as its clusters, one image per distinct cluster (a
    piece of a larger one drawn through a src rect), added to images."""
    arts, parts = _Arts(), {}
    for iid, m in images.items():
        if m["kind"] in CUT:
            runs = [a for i, c in enumerate(m["data"]) if c != KEY for a in (i, 1)]
            vals = bytes(c for c in m["data"] if c != KEY)
            parts[iid] = [(x, y, arts.id(m["kind"], w, h, data)) for x, y, w, h, data in _clusters(runs, vals, m["w"])]
    moved = arts.resolve()
    for iid, im in arts.images.items():
        images[iid] = dict(kind=images[next(iter(parts))]["kind"], w=im["w"], h=im["h"], data=im["data"])
    for shot in shots:
        for f in shot["frames"]:
            out = []
            for o in f["ops"]:
                m = images.get(o.get("img"))
                if o.get("img") not in parts or o.get("src", [0, 0, m["w"], m["h"]]) != [0, 0, m["w"], m["h"]]:
                    out.append(o)
                    continue
                W = m["w"]
                for x, y, pid in parts[o["img"]]:
                    big, sx, sy = moved.get(pid, (pid, 0, 0))
                    w, h = arts.ids_wh[pid]
                    d = {k: v for k, v in o.items() if k != "src"}
                    d.update(img=big, x=o["x"] + ((W - x - w) if o["flip"] else x) * o["sc"], y=o["y"] + y * o["sc"])
                    if big != pid:
                        d["src"] = [sx, sy, w, h]
                    out.append(d)
            f["ops"] = out


def treatment(name):
    """'art', 'insert' or 'fx' (the residual) for an effect's name."""
    return next((t for prefix, t in TREATMENT if name.startswith(prefix)), DEFAULT)


def _clusters(runs, vals, w):
    """[(x, y, w, h, bytes)] of an effect's pixels (runs on a w-wide surface) in clusters, each its box
    with KEY where the effect wrote nothing."""
    px, k = {}, 0
    for a, n in zip(runs[0::2], runs[1::2]):
        for i in range(a, a + n):
            px[i] = vals[k]
            k += 1
    out = []
    for idx in _cut(px, w, CLUSTER):
        xs = [i % w for i in idx]
        box = (max(xs) + 1 - min(xs)) * (idx[-1] // w + 1 - idx[0] // w)
        out += _cut({i: px[i] for i in idx}, w, 2) if box > LARGE * LARGE and box > SPARSE * len(idx) else [idx]
    imgs = []
    for idx in out:
        xs, ys = [i % w for i in idx], [i // w for i in idx]
        x0, y0 = min(xs), min(ys)
        bw, bh = max(xs) + 1 - x0, max(ys) + 1 - y0
        img = bytearray([KEY]) * (bw * bh)
        for i in idx:
            img[(i // w - y0) * bw + i % w - x0] = px[i]
        imgs.append((x0, y0, bw, bh, bytes(img)))
    return sorted(imgs, key=lambda c: (c[1], c[0]))


def _cut(px, w, cell):
    """The pixels px {index: value} as clusters, each its indices in order: those in touching cell-px
    cells together."""
    cells = defaultdict(list)
    for i in px:
        cells[(i % w // cell, i // w // cell)].append(i)
    parent = {c: c for c in cells}

    def root(c):
        while parent[c] != c:
            parent[c] = parent[parent[c]]
            c = parent[c]
        return c
    for (cx, cy) in cells:
        for d in ((1, 0), (0, 1), (1, 1), (-1, 1)):
            o = (cx + d[0], cy + d[1])
            if o in cells:
                parent[root(o)] = root((cx, cy))
    groups = defaultdict(list)
    for c, idx in cells.items():
        groups[root(c)].extend(idx)
    return [sorted(idx) for idx in groups.values()]


def _box(runs, w):
    """(x, y, w, h) round an effect's runs on a w-wide surface."""
    xs, ys = [], []
    for a, n in zip(runs[0::2], runs[1::2]):
        ys += [a // w, (a + n - 1) // w]
        xs += [a % w, (a + n - 1) % w] if a // w == (a + n - 1) // w else [0, w - 1]
    return min(xs), min(ys), max(xs) + 1 - min(xs), max(ys) + 1 - min(ys)


class _Arts:
    """The art images: one id per distinct content."""

    def __init__(self):
        self.ids, self.images, self.tags, self.ids_wh = {}, {}, Counter(), {}

    def id(self, name, w, h, data, kind="art"):
        key = (w, h, data)
        if key not in self.ids:
            tag = "".join(ch if ch.isalnum() else "_" for ch in name.split(":")[-1].strip().lower())[:24].strip("_")
            self.tags[tag] += 1
            iid = "%s~%d" % (tag, self.tags[tag])
            self.ids[key] = iid
            self.images[iid] = dict(kind=kind, w=w, h=h, data=data, tag=tag)
            self.ids_wh[iid] = (w, h)
        return self.ids[key]

    def resolve(self):
        """{id: (the id of a larger image of the same tag holding it whole, its x, y there)}, the larger
        images kept and the rest dropped from self.images."""
        kept, moved = defaultdict(list), {}
        for iid, im in sorted(self.images.items(), key=lambda kv: -kv[1]["w"] * kv[1]["h"]):
            at = next(((big, xy) for big in kept[im["tag"]] for xy in [_inside(im, self.images[big])] if xy), None)
            if at:
                moved[iid] = (at[0],) + at[1]
            else:
                kept[im["tag"]].append(iid)
        for iid in moved:
            del self.images[iid]
        return moved


def _inside(small, big):
    """(x, y) where the image small is a piece of big, or None."""
    w, h, W = small["w"], small["h"], big["w"]
    if w > W or h > big["h"]:
        return None
    s, b = small["data"], big["data"]
    first = s[:w]
    for y in range(big["h"] - h + 1):
        row = b[y * W:(y + 1) * W]
        x = row.find(first)
        while 0 <= x <= W - w:
            if all(b[(y + j) * W + x:(y + j) * W + x + w] == s[j * w:(j + 1) * w] for j in range(1, h)):
                return x, y
            x = row.find(first, x + 1)
    return None


def _scene_ops(op, i, tr, crops, arts):
    """The ops as scene.json carries the viewer's op (i: its place among the frame's effects)."""
    op = dict(op)
    kind = op.pop("op")
    if kind == "fx":
        name = tr.label(op)
        how = treatment(name)
        if how == "art":
            w = tr.surfaces[op["s"]][0]
            return [{"op": "img", "s": op["s"], "kind": "art", "img": arts.id(name, cw, ch, data), "x": x, "y": y,
                     "sc": 1, "flip": 0, "fx": i} for x, y, cw, ch, data in _clusters(op["runs"], op["vals"], w)]
        if how == "insert":
            W = tr.surfaces[op["s"]][0]
            x, y, w, h = _box(op["runs"], W)
            data, k = bytearray([KEY]) * (w * h), 0
            for a, n in zip(op["runs"][0::2], op["runs"][1::2]):
                for p in range(a, a + n):
                    data[(p // W - y) * w + p % W - x] = op["vals"][k]
                    k += 1
            return [{"op": "img", "s": op["s"], "kind": "bake", "img": arts.id(name, w, h, bytes(data), "bake"),
                     "x": x, "y": y, "sc": 1, "flip": 0, "fx": i}]
        return [{"op": "fx", "s": op["s"], "name": name, "fx": i, "n": sum(op["runs"][1::2])}]
    if kind == "layer":
        cx, cy, cw, ch = crops[op["img"]]
        X0, Y0, X1, Y1 = op["rect"]
        sc, dx, dy = op["sc"], op["dx"], op["dy"]
        u0, u1 = max(cx, (X0 + dx) // sc), min(cx + cw, (X1 - 1 + dx) // sc + 1)
        v0, v1 = max(cy, (Y0 + dy) // sc), min(cy + ch, (Y1 - 1 + dy) // sc + 1)
        if u1 <= u0 or v1 <= v0:
            return []
        return [{"op": "img", "s": op["s"], "kind": op["kind"], "img": op["img"], "x": u0 * sc - dx,
                 "y": v0 * sc - dy, "sc": sc, "flip": 0, "src": [u0 - cx, v0 - cy, u1 - u0, v1 - v0]}]
    if kind == "rect" and op["fill"] and (op["w"] <= 0 or op["h"] <= 0):
        return []
    if "pat" in op:
        op["pat"] = fillp(op["pat"])
    return [dict(op=kind, **op)]


def fillp(pat):
    """fillp's pattern for the viewer's pat (which draws the pixels whose bit (y & 3) * 4 + (x & 3) is set):
    the same pixels drawn, each other one a hole, set bit 15 - ((y & 3) * 4 + (x & 3))."""
    return sum(1 << (15 - i) for i in range(16) if not pat >> i & 1)


def scene(tr):
    """(scene, {image id: image}) of a Trace: the scene.json document, and
    every image it names (layers cropped to their pixels)."""
    crops, images, arts = {}, {}, _Arts()
    for iid, img in tr.images.items():
        if img["kind"] in ("background", "layer"):
            box = _crop(img)
            if box is None:
                crops[iid] = (0, 0, 0, 0)
                continue
            x, y, w, h = box
            crops[iid] = box
            img = dict(img, w=w, h=h, data=b"".join(
                img["data"][(y + j) * img["w"] + x:(y + j) * img["w"] + x + w] for j in range(h)))
        images[iid] = img
    shots, k = [], 0
    start = 0.0
    for sid, length in tr.table:
        frames = []
        while k < len(tr.frames) and tr.frames[k]["shot"] == sid:
            f = tr.frames[k]
            ops, i = [], 0
            for op in f["ops"]:
                ops += _scene_ops(op, i, tr, crops, arts)
                i += op["op"] == "fx"
            if frames and frames[-1]["ops"] == ops and frames[-1]["cut"] == f["cut"]:
                frames[-1]["hold"] += 1
            else:
                frames.append({"hold": 1, "cut": f["cut"], "ops": ops})
            k += 1
        end = start + float(length)
        cues, voices = ([dict(c, t=round(c["t"] - start, 4)) for c in (got or []) if start - 1e-6 <= c["t"] < end - 1e-6]
                        for got in (tr.cues, tr.voices))
        shots.append({"id": sid, "len": float(length), "frames": frames, "cues": cues, "voices": voices})
        start = end
    if not SCREEN_DITHER:
        _pin_dither(shots, images)
    pals = {p: list(t) for p, t in tr.pals.items()}
    if not TINT:
        _untint(shots, tr, ChainMap(images, arts.images), pals)
    _flatten(shots, tr.surfaces, arts)
    moved = arts.resolve()
    for shot in shots:
        for f in shot["frames"]:
            for o in f["ops"]:
                if o.get("img") in moved:
                    big, x, y = moved[o["img"]]
                    o["src"] = [x, y, arts.ids_wh[o["img"]][0], arts.ids_wh[o["img"]][1]]
                    o["img"] = big
    images.update({i: {k: v for k, v in im.items() if k != "tag"} for i, im in arts.images.items()})
    _share_columns(shots, images)
    _cut_kinds(shots, images)
    used = {o["img"] for s in shots for f in s["frames"] for o in f["ops"] if "img" in o}
    images = {i: im for i, im in images.items() if i in used}
    used_pals = sorted({o["pal"] for s in shots for f in s["frames"] for o in f["ops"] if "pal" in o})
    doc = {"fps": FPS, "w": tr.w, "h": tr.h, "key": KEY,
           "surfaces": [{"id": i, "w": w, "h": h} for i, (w, h) in sorted(tr.surfaces.items())],
           "images": {i: {"kind": im["kind"], "file": "images/%s/%s.png" % (im["kind"], i), "w": im["w"], "h": im["h"]}
                      for i, im in sorted(images.items())},
           "pals": {p: pals[p] for p in used_pals},
           "shots": shots}
    return doc, images


def _palette(tr):
    pal = [v for rgb in tr.palette for v in rgb][:192]
    return pal + [255, 0, 255] + [0] * (768 - len(pal) - 3)


def write(tr, out):
    """Write scene.json and the images for a Trace into `out`; the scene."""
    from PIL import Image
    doc, images = scene(tr)
    pal = _palette(tr)
    for iid, img in images.items():
        path = os.path.join(out, doc["images"][iid]["file"])
        os.makedirs(os.path.dirname(path), exist_ok=True)
        im = Image.frombytes("P", (img["w"], img["h"]), bytes(img["data"]))
        im.putpalette(pal)
        im.save(path, transparency=KEY, optimize=True)
    with open(os.path.join(out, "scene.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"))
    return doc


def inventory(doc, out):
    """Per shot and for the film: {kind: [distinct images, pixels, PNG
    bytes]}, and the most distinct large character frames on screen in any
    one shot."""
    size = {i: (m["w"] * m["h"], os.path.getsize(os.path.join(out, m["file"]))) for i, m in doc["images"].items()}
    per, film, large = {}, defaultdict(set), {}
    for shot in doc["shots"]:
        seen, big = defaultdict(set), set()
        for f in shot["frames"]:
            x2 = {o["src"] for o in f["ops"] if o["op"] == "surf" and o["sc"] == 2}
            for o in f["ops"]:
                if o["op"] not in ("img", "tint"):
                    continue
                kind = doc["images"][o["img"]]["kind"]
                seen[kind].add(o["img"])
                film[kind].add(o["img"])
                m = doc["images"][o["img"]]
                w, h = (o["src"][2:] if "src" in o else (m["w"], m["h"]))
                if kind == "char" and max(w, h) * o["sc"] * (2 if o["s"] in x2 else 1) > LARGE:
                    big.add(o["img"])
        per[shot["id"]] = {k: [len(v), sum(size[i][0] for i in v), sum(size[i][1] for i in v)] for k, v in seen.items()}
        large[shot["id"]] = len(big)
    tot = {k: [len(v), sum(size[i][0] for i in v), sum(size[i][1] for i in v)] for k, v in film.items()}
    return per, tot, large


# -- the replay ------------------------------------------------------------------------

class Replay:
    """The film rebuilt from scene.json and its images alone."""

    def __init__(self, out):
        from PIL import Image
        with open(os.path.join(out, "scene.json"), encoding="utf-8") as f:
            self.doc = json.load(f)
        self.images = {}
        for iid, m in self.doc["images"].items():
            with Image.open(os.path.join(out, m["file"])) as im:
                self.images[iid] = (im.width, im.height, im.tobytes())
        self.dims = {s["id"]: (s["w"], s["h"]) for s in self.doc["surfaces"]}
        self.pals = self.doc.get("pals", {})
        self._runs = {}
        self.clip = None

    def start(self):
        self.surf = {i: bytearray(w * h) for i, (w, h) in self.dims.items()}
        self.taint = {i: [0] * (w * h) for i, (w, h) in self.dims.items()}

    # Every op writes through _put: rows of (x, y, bytes) runs, cut to the surface and the op's clip; their
    # taint cleared, or set to taint (an int: every pixel's; a dict: per run, by its (x, y)).
    def _put(self, s, runs, taint=None):
        W, H = self.dims[s]
        if self.clip:
            runs = _clip(runs, self.clip)
        buf, tn = self.surf[s], self.taint[s]
        for x, y, b in runs:
            if y < 0 or y >= H or x >= W or x + len(b) <= 0:
                continue
            a = max(0, -x)
            e = min(len(b), W - x)
            i = y * W + x
            buf[i + a:i + e] = b[a:e]
            tn[i + a:i + e] = ([taint or 0] * (e - a) if taint is None or isinstance(taint, int)
                               else taint[(x, y)][a:e])

    def _rect(self, s, x, y, w, h, c):
        W, H = self.dims[s]
        x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
        if x1 > x0:
            self._put(s, [(x0, yy, bytes([c]) * (x1 - x0)) for yy in range(y0, y1)])

    def _px(self, s, pts, c, pat=None):
        W, H = self.dims[s]
        self._put(s, [(x, y, bytes([c])) for x, y in pts if 0 <= x < W and 0 <= y < H
                      and (pat is None or not pat >> (15 - (y & 3) * 4 - (x & 3)) & 1)])

    def _patrect(self, s, x, y, w, h, c, pat):
        self._px(s, ((xx, yy) for yy in range(y, y + h) for xx in range(x, x + w)), c, pat)

    def _image_runs(self, iid, src, flip, sc):
        k = (iid, tuple(src) if src else None, flip, sc)
        if k not in self._runs:
            iw, ih, d = self.images[iid]
            sx, sy, sw, sh = src or (0, 0, iw, ih)
            runs = []
            for j in range(sh):
                row = d[(sy + j) * iw + sx:(sy + j) * iw + sx + sw]
                if flip:
                    row = row[::-1]
                runs.extend((dx, j, seg) for dx, seg in _opaque(row, sc, KEY))
            self._runs[k] = [(dx, j * sc + r, seg) for dx, j, seg in runs for r in range(sc)]
        return self._runs[k]

    def op(self, o, fx=None, bit=0):
        """Draw the op o; an fx taints its pixels (the viewer's fx op `fx`) with `bit`, a tint taints what
        it maps with `bit`, as does an image marked accept."""
        s, kind = o["s"], o["op"]
        self.clip = o.get("clip")
        if kind == "clear":
            self.surf[s][:] = bytes([o["c"]]) * len(self.surf[s])
            self.taint[s][:] = [0] * len(self.surf[s])
        elif kind == "rect":
            x, y, w, h, c = o["x"], o["y"], o["w"], o["h"], o["c"]
            if o["fill"] and "pat" in o:
                self._patrect(s, x, y, w, h, c, o["pat"])
            elif o["fill"]:
                self._rect(s, x, y, w, h, c)
            else:
                for r in ((x, y, w, 1), (x, y + h - 1, w, 1), (x, y, 1, h), (x + w - 1, y, 1, h)):
                    self._rect(s, *r, c)
        elif kind == "line":
            self._px(s, _line(o["x0"], o["y0"], o["x1"], o["y1"]), o["c"])
        elif kind == "circle":
            self._px(s, (_disc if o["fill"] else _circle)(o["cx"], o["cy"], o["r"]), o["c"], o.get("pat"))
        elif kind == "img":
            runs = self._image_runs(o["img"], o.get("src"), o["flip"], o["sc"])
            pal = self.pals.get(o.get("pal"))
            if pal:
                runs = [(dx, dy, bytes(pal[c] for c in seg)) for dx, dy, seg in runs]
            runs = [(o["x"] + dx, o["y"] + dy, seg) for dx, dy, seg in runs]
            if "clip" in o:
                runs = _clip(runs, o["clip"])
            self._put(s, runs)
            if o.get("accept"):                 # a pixel it leaves may be one the film's drew
                iw, ih = o["src"][2:] if "src" in o else self.images[o["img"]][:2]
                self._mark(s, o["x"], o["y"], o["x"] + iw * o["sc"], o["y"] + ih * o["sc"], bit)
        elif kind == "tint":
            self._tint(o, bit)
        elif kind == "surf":
            self._surf(o)
        elif kind == "fx":
            tn, n = self.taint[s], len(self.taint[s])
            for a, ln in zip(fx["runs"][0::2], fx["runs"][1::2]):
                for i in range(a, min(n, a + ln)):
                    tn[i] |= bit

    def _tint(self, o, bit):
        """Map the pixels under the mask's non-key pixels through its table, tainting them with bit; a tint
        marked accept taints its mask's whole box (a pixel its mask leaves may be one the film's mapped)."""
        W, H = self.dims[o["s"]]
        buf, tn, pal = self.surf[o["s"]], self.taint[o["s"]], self.pals[o["pal"]]
        if o.get("accept"):
            iw, ih, _d = self.images[o["img"]]
            self._mark(o["s"], o["x"], o["y"], o["x"] + iw, o["y"] + ih, bit)
        for dx, dy, seg in self._image_runs(o["img"], o.get("src"), o.get("flip", 0), o.get("sc", 1)):
            x, y = o["x"] + dx, o["y"] + dy
            if not 0 <= y < H:
                continue
            for xx in range(max(0, x), min(W, x + len(seg))):
                i = y * W + xx
                buf[i] = pal[buf[i]]
                tn[i] |= bit

    def _mark(self, s, x0, y0, x1, y1, bit):
        """Taint the rectangle [x0, y0, x1, y1) (in the op's clip) with bit as well."""
        W, H = self.dims[s]
        if self.clip:
            x0, y0, x1, y1 = max(x0, self.clip[0]), max(y0, self.clip[1]), min(x1, self.clip[2]), min(y1, self.clip[3])
        tn = self.taint[s]
        for y in range(max(0, y0), min(H, y1)):
            for i in range(y * W + max(0, x0), y * W + min(W, x1)):
                tn[i] |= bit

    def _surf(self, o):
        sw, sh = self.dims[o["src"]]
        src, stn = bytes(self.surf[o["src"]]), list(self.taint[o["src"]])
        rx, ry, rw, rh = o["rect"]
        sc, key, runs, taint = o["sc"], o["key"], [], {}
        for j in range(rh):
            i0 = (ry + j) * sw + rx
            row, trow = src[i0:i0 + rw], stn[i0:i0 + rw]
            if o["flip"]:
                row, trow = row[::-1], trow[::-1]
            for dx, seg in _opaque(row, sc, key):
                t = [v for v in trow[dx // sc:dx // sc + len(seg) // sc] for _ in range(sc)]
                for r in range(sc):
                    at = (o["x"] + dx, o["y"] + j * sc + r)
                    runs.append(at + (seg,))
                    taint[at] = t
        self._put(o["s"], runs, taint)


def _clip(runs, clip):
    """runs [(x, y, bytes)] cut to the clip [x0, y0, x1, y1)."""
    x0, y0, x1, y1 = clip
    out = []
    for x, y, b in runs:
        if y0 <= y < y1 and x < x1 and x + len(b) > x0:
            a, e = max(0, x0 - x), min(len(b), x1 - x)
            out.append((x + a, y, b[a:e]))
    return out


def _opaque(row, sc, key):
    """[(x, bytes)] of a row's runs of non-key pixels, scaled by sc."""
    out, i, n = [], 0, len(row)
    while i < n:
        if row[i] == key:
            i += 1
            continue
        j = i
        while j < n and row[j] != key:
            j += 1
        seg = row[i:j]
        out.append((i * sc, bytes(c for c in seg for _ in range(sc)) if sc > 1 else bytes(seg)))
        i = j
    return out


def _line(x0, y0, x1, y1):
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err, x, y = dx + dy, x0, y0
    while True:
        yield x, y
        if x == x1 and y == y1:
            return
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x += sx
        if e2 <= dx:
            err += dx
            y += sy


def _circle(cx, cy, r):
    if r <= 0:
        return
    x, y, d = r, 0, 1 - r
    while x >= y:
        for px, py in ((x, y), (y, x), (-y, x), (-x, y), (-x, -y), (-y, -x), (y, -x), (x, -y)):
            yield cx + px, cy + py
        y += 1
        if d < 0:
            d += 2 * y + 1
        else:
            x -= 1
            d += 2 * (y - x) + 1


def _disc(cx, cy, r):
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx * dx + dy * dy <= r * r:
                yield cx + dx, cy + dy


DRAWS = ("clear", "img", "rect", "line", "circle", "surf", "tint")
IN_SET = ("clear", "img", "rect", "line", "circle", "surf")   # "tint" is not in the cart's set


def _frame_cost(ops, doc):
    """(draws, full-screen keyed draws) of a frame's ops."""
    draws = full = 0
    for o in ops:
        if o["op"] not in DRAWS:
            continue
        draws += 1
        if o["op"] in ("img", "surf", "tint") and doc["images"].get(o.get("img"), {}).get("kind") != "background":
            if o["op"] == "surf" and o["key"] < 0:
                continue
            W, H = next((s["w"], s["h"]) for s in doc["surfaces"] if s["id"] == o["s"])
            if o["op"] == "surf":
                w, h = o["rect"][2] * o["sc"], o["rect"][3] * o["sc"]
            elif "src" in o:
                w, h = o["src"][2] * o.get("sc", 1), o["src"][3] * o.get("sc", 1)
            else:
                m = doc["images"][o["img"]]
                w, h = m["w"] * o.get("sc", 1), m["h"] * o.get("sc", 1)
            x0, y0 = max(0, o["x"]), max(0, o["y"])
            x1, y1 = min(W, o["x"] + w), min(H, o["y"] + h)
            if "clip" in o:
                x0, y0, x1, y1 = max(x0, o["clip"][0]), max(y0, o["clip"][1]), min(x1, o["clip"][2]), min(y1, o["clip"][3])
            full += (x0, y0, x1, y1) == (0, 0, W, H)
    return draws, full


def large_images(shot, doc):
    """(count, indexed bytes w*h) of the distinct images over LARGE px on a side a shot draws."""
    big = {o["img"] for f in shot["frames"] for o in f["ops"] if "img" in o
           and max(doc["images"][o["img"]]["w"], doc["images"][o["img"]]["h"]) > LARGE}
    return len(big), sum(doc["images"][i]["w"] * doc["images"][i]["h"] for i in big)


def effects(doc, tr):
    """[{shot, name, how ('art' or 'insert'), rect [x, y, w, h], frames, pixels, images, image_bytes}] of
    every effect the scene draws as art or inserts: its region over the shot, the frames it draws in,
    the pixels it writes over them, and its distinct images and their indexed bytes (w*h)."""
    out, k = [], 0
    for shot in doc["shots"]:
        got, imgs = defaultdict(list), defaultdict(set)
        for entry in shot["frames"]:
            for _ in range(entry["hold"]):
                fxs = [o for o in tr.frames[k]["ops"] if o["op"] == "fx"]
                seen = set()
                for o in entry["ops"]:
                    if "fx" in o and o["op"] != "fx":
                        name = tr.label(fxs[o["fx"]])
                        if o["op"] == "img":
                            imgs[name].add(o["img"])
                        if (name, o["fx"]) not in seen:
                            seen.add((name, o["fx"]))
                            got[name].append((o["s"], fxs[o["fx"]]))
                k += 1
        for name, occ in got.items():
            boxes = [_box(fx["runs"], tr.surfaces[s][0]) for s, fx in occ]
            x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
            x1, y1 = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
            out.append({"shot": shot["id"], "name": name, "how": treatment(name),
                        "rect": [x0, y0, x1 - x0, y1 - y0], "frames": len(occ),
                        "pixels": sum(sum(fx["runs"][1::2]) for _s, fx in occ), "images": len(imgs[name]),
                        "image_bytes": sum(doc["images"][i]["w"] * doc["images"][i]["h"] for i in imgs[name])})
    return out


def verify(out, tr):
    """Per shot: {frames, exact (no effect or tint shows), exact_tint (tints show), accepted [frames, pixels] (differing only where an op marked accept
    drew), residual (the other pixels differing over the shot), causes {effect:
    pixels it is under}, frames_with {effect: frames it differs in}, variants {effect: distinct
    writes over the shot}, unattributed, draws (the most in a frame), full (the most full-screen keyed
    draws in a frame), large [count, bytes]} of the film rebuilt from `out` against the Trace's own
    frames."""
    rp = Replay(out)
    n = tr.w * tr.h
    report, k = {}, 0
    for shot in rp.doc["shots"]:
        rp.start()
        bits, names, cat = {}, {}, {"tint": 0, "accept": 0}

        def bit(name, kind):
            if name not in bits:
                bits[name] = 1 << len(bits)
                names[bits[name]] = name
                if kind in cat:
                    cat[kind] |= bits[name]
            return bits[name]

        def accept(o):
            return bit("accepted: " + o["accept"], "accept") if o.get("accept") else 0
        res = {"frames": 0, "exact": 0, "exact_tint": 0, "accepted": [0, 0], "residual": 0,
               "unattributed": 0,
               "causes": Counter(), "frames_with": Counter(), "draws": 0, "full": 0,
               "large": list(large_images(shot, rp.doc))}
        looks = defaultdict(set)
        for entry in shot["frames"]:
            d, fl = _frame_cost(entry["ops"], rp.doc)
            res["draws"], res["full"] = max(res["draws"], d), max(res["full"], fl)
            for _ in range(entry["hold"]):
                fxs = [o for o in tr.frames[k]["ops"] if o["op"] == "fx"]
                for o in entry["ops"]:
                    if o["op"] == "fx":
                        fx = fxs[o["fx"]]
                        rp.op(o, fx, bit(o["name"], o["op"]))
                        looks[o["name"]].add(fx["h"])
                    elif o["op"] == "tint":
                        rp.op(o, None, bit("tint: " + o["pal"], "tint") | accept(o))
                    else:
                        rp.op(o, None, accept(o))
                got, want = rp.surf[0], tr.pixels[k][:n]
                res["frames"] += 1
                if got == want:
                    shows = 0
                    for t in rp.taint[0]:
                        shows |= t
                    res["exact"] += not shows & cat["tint"]
                    res["exact_tint"] += 1
                else:
                    tn, here, pinned, before = rp.taint[0], Counter(), 0, res["residual"]
                    for i in range(n):
                        if got[i] != want[i] and tn[i] & cat["accept"]:
                            pinned += 1
                        elif got[i] != want[i]:
                            res["residual"] += 1
                            t = tn[i]
                            if not t:
                                res["unattributed"] += 1
                            while t:
                                b = t & -t
                                here[names[b]] += 1
                                t ^= b
                    res["causes"].update(here)
                    res["frames_with"].update(here.keys())
                    res["accepted"][0] += res["residual"] == before
                    res["accepted"][1] += pinned
                k += 1
        res["variants"] = {name: len(v) for name, v in looks.items()}
        report[shot["id"]] = res
    return report


def main(argv):
    global SCREEN_DITHER, TINT, FPS
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", help="the folder scene.json and images/ go into")
    ap.add_argument("--shot", action="append", default=[], help="a shot to convert (repeatable; default: all)")
    ap.add_argument("--verify", action="store_true", help="replay the scene against the viewer's frames")
    ap.add_argument("--screen-dither", action="store_true",
                    help="keep the film's screen-anchored dither under Shot 05's shake (SCREEN_DITHER)")
    ap.add_argument("--tint", action="store_true", help="keep the film's tints, which the cart's set has not (TINT)")
    ap.add_argument("--fps", type=int, default=FPS, help="the film's frames a second (default %(default)s)")
    ap.add_argument("--cart", metavar="OUT.moy",
                    help="write the live Lua cart of the shots that lower (tools/island_cart.py) into this folder")
    args = ap.parse_args(argv)
    SCREEN_DITHER, TINT, FPS = args.screen_dither, args.tint, args.fps
    try:
        tr = trace(tuple(args.shot) or None)
    except NodeMissing as exc:
        sys.exit(str(exc))
    os.makedirs(args.out, exist_ok=True)
    doc = write(tr, args.out)
    per, tot, large = inventory(doc, args.out)
    report = verify(args.out, tr) if args.verify else {}
    costs = effects(doc, tr)
    for shot in doc["shots"]:
        sid = shot["id"]
        kinds = ", ".join("%s %d (%d px, %d B)" % (kd, *v) for kd, v in sorted(per[sid].items()))
        print("%s: %d frames, %d draw lists; %s; large char frames %d"
              % (sid, sum(f["hold"] for f in shot["frames"]), len(shot["frames"]), kinds, large[sid]))
        if sid in report:
            r = report[sid]
            print("  exact %d/%d, given the tint %d; accepted difference %d frames (%d px); "
                  "residual %d px, unattributed %d" % (r["exact"], r["frames"], r["exact_tint"],
                                                       *r["accepted"], r["residual"], r["unattributed"]))
            print("  draws a frame at most %d, full-screen keyed %d; large images %d (%d B)"
                  % (r["draws"], r["full"], *r["large"]))
            for name, px in r["causes"].most_common():
                looks = r["variants"].get(name.split(": ", 1)[-1] if name.startswith("tint: ") else name, 0)
                print("    %8d px in %3d frames, %3d looks  %s" % (px, r["frames_with"][name], looks, name))
        for e in costs:
            if e["shot"] == sid:
                art = ", %d images (%d B)" % (e["images"], e["image_bytes"])
                print("  %-6s %s: rect %s, %d frames, %d px written%s"
                      % (e["how"], e["name"], e["rect"], e["frames"], e["pixels"], art))
    print("film: " + ", ".join("%s %d (%d px, %d B)" % (kd, *v) for kd, v in sorted(tot.items()))
          + "; total %d B" % sum(v[2] for v in tot.values()))
    if report:
        with open(os.path.join(args.out, "report.json"), "w", encoding="utf-8") as f:
            json.dump({"shots": {s: dict(r, causes=dict(r["causes"]), frames_with=dict(r["frames_with"]))
                                 for s, r in report.items()}, "effects": costs}, f, indent=1)
    if args.cart:
        from tools import island_cart
        island_cart.report(island_cart.build(args.out, args.cart))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
