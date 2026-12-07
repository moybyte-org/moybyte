#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Nikola Jovicic
"""Convert the Moybyte Island film into a draw list and the images it draws.

    python3 tools/island_convert.py /tmp/island                   # the whole film
    python3 tools/island_convert.py /tmp/island --shot shot02     # one shot (repeatable)
    python3 tools/island_convert.py /tmp/island --verify          # ...and replay it against the viewer

The film is the viewer's (docs/design/moy_island_look/index.html), run in node
behind tools/island_film.py's stub page at the 320x240 framing and the
authored 12 fps. The viewer's draw list (MOY_SCENE.renderTraced with
{ops: true}; its comment in index.html says what it logs) gives each frame as
the ordered things composed into each of its surfaces. This writes, into OUT:

  images/<kind>/<id>.png   every distinct image the list draws: a 64-colour
                           indexed PNG whose index 64 is the key (transparent).
                           Kinds: background (an opaque backdrop), layer (a
                           keyed layer), char (a character frame as its cell),
                           prop (any other sprite cell).
  scene.json               per shot, its frames as draw lists, each held for
                           `hold` frames at `fps`, and the sound's cues.

A draw list is a list of ops, each on surface `s` (0 is the frame; the others
are buffers a `surf` op carries onto another surface):

  clear  {c}                          the whole surface one colour
  img    {img, x, y, sc, flip, src?}  an image's src rect [x, y, w, h] (the
                                      whole image without one), flipped left-
                                      right when flip, scaled by sc, its top-
                                      left at (x, y); key pixels not drawn
  rect   {x, y, w, h, c, fill}        filled, or its 1 px outline
  line   {x0, y0, x1, y1, c}          Bresenham, both ends drawn
  circle {cx, cy, r, c, fill}         midpoint outline, or every pixel within r
  surf   {src, x, y, sc, flip, key, rect}   surface src drawn like an img; its
                                      pixels equal to key (-1: none) not drawn
  fx     {name, n}                    an effect: n pixels the viewer writes
                                      that no op above draws (replay skips it)

--verify rebuilds every frame from scene.json and the images alone (the ops
above, fx skipped) and compares it with the viewer's own frame: per shot the
frames that match exactly, and for the rest the pixels that differ, each laid
to the effects whose writes it carries (report.json beside scene.json).
"""

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools import island_film  # noqa: E402

FPS = 12
KEY = 64
LARGE = 64                      # a character frame drawn wider or taller than this is large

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
  out({ shot, t, cut: r.cut, ops: r.ops });
  fs.writeSync(fd, r.frame);
}
fs.closeSync(fd);
for (const L of S.drawListLayers()) out({ image: L.id, kind: L.kind, w: L.w, h: L.h, data: b64(L.data) });
let cues = [];
try { cues = S.cues(); } catch (e) { cues = null; }
out({ surfaces: S.drawListSurfaces(), cues, palette: window.MOY_ISLAND_BUNDLE.moy64 });
"""


def _script(body):
    """(the node script running `body` once the viewer is ready, a function
    from a script line to its line in index.html)."""
    with open(os.path.join(island_film.VIEWER, "index.html"), encoding="utf-8") as f:
        html = f.read()
    needle = '<script src="layers_bundle.js"></script>'
    s0 = html.index("<script>", html.index(needle) + len(needle)) + len("<script>")
    with open(os.path.join(island_film.VIEWER, "layers_bundle.js"), encoding="utf-8") as f:
        bundle = f.read()
    prefix = island_film._PAGE + "\n" + bundle + "\n"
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
                self.frames.append(o)
            else:
                self.surfaces = {s["id"]: (s["w"], s["h"]) for s in o["surfaces"]}
                self.cues = o["cues"]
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
        with open(os.path.join(island_film.VIEWER, "index.html"), encoding="utf-8") as f:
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


def trace(shots=None):
    """The Trace of the film's `shots` (ids; None: every shot)."""
    if shutil.which("node") is None:
        raise island_film.NodeMissing("no node on PATH to run the film's viewer in")
    table = [s for s in island_film.viewer_shots() if shots is None or s[0] in shots]
    missing = set(shots or ()) - {s[0] for s in table}
    if missing:
        raise ValueError("the viewer has no %s" % ", ".join(sorted(missing)))
    reqs = [r for shot in island_film.plan(table, FPS) for r in shot]
    with tempfile.TemporaryDirectory() as tmp:
        raw = os.path.join(tmp, "frames")
        script, html_line = _script(_DRIVER % (json.dumps(reqs), json.dumps(island_film.FRAMING),
                                               json.dumps(island_film.TOD), json.dumps(raw)))
        proc = subprocess.run(["node", "--max-old-space-size=4096"], input=script.encode("utf-8"),
                              capture_output=True)
        if proc.returncode != 0:
            raise RuntimeError("the viewer failed in node:\n" + proc.stderr.decode("utf-8", "replace"))
        with open(raw, "rb") as f:
            data = f.read()
    lines = proc.stdout.decode("utf-8").splitlines()
    n = len(data) // len(reqs)
    tr = Trace(reqs, lines, [data[i * n:(i + 1) * n] for i in range(len(reqs))], html_line)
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


def _scene_op(op, tr, crops):
    """The op as scene.json carries it, or None for one that draws nothing."""
    op = dict(op)
    kind = op.pop("op")
    if kind == "fx":
        return {"op": "fx", "s": op["s"], "name": tr.label(op), "n": sum(op["runs"][1::2])}
    if kind == "layer":
        cx, cy, cw, ch = crops[op["img"]]
        X0, Y0, X1, Y1 = op["rect"]
        sc, dx, dy = op["sc"], op["dx"], op["dy"]
        u0, u1 = max(cx, (X0 + dx) // sc), min(cx + cw, (X1 - 1 + dx) // sc + 1)
        v0, v1 = max(cy, (Y0 + dy) // sc), min(cy + ch, (Y1 - 1 + dy) // sc + 1)
        if u1 <= u0 or v1 <= v0:
            return None
        return {"op": "img", "s": op["s"], "kind": op["kind"], "img": op["img"], "x": u0 * sc - dx,
                "y": v0 * sc - dy, "sc": sc, "flip": 0, "src": [u0 - cx, v0 - cy, u1 - u0, v1 - v0]}
    if kind == "rect" and op["fill"] and (op["w"] <= 0 or op["h"] <= 0):
        return None
    return dict(op=kind, **op)


def scene(tr):
    """(scene, {image id: image}) of a Trace: the scene.json document, and
    every image it names (layers cropped to their pixels)."""
    crops, images = {}, {}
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
            ops = [o for o in (_scene_op(op, tr, crops) for op in f["ops"]) if o]
            if frames and frames[-1]["ops"] == ops and frames[-1]["cut"] == f["cut"]:
                frames[-1]["hold"] += 1
            else:
                frames.append({"hold": 1, "cut": f["cut"], "ops": ops})
            k += 1
        end = start + float(length)
        cues = [dict(c, t=round(c["t"] - start, 4)) for c in (tr.cues or []) if start - 1e-6 <= c["t"] < end - 1e-6]
        shots.append({"id": sid, "len": float(length), "frames": frames, "cues": cues})
        start = end
    used = {o["img"] for s in shots for f in s["frames"] for o in f["ops"] if o["op"] == "img"}
    images = {i: im for i, im in images.items() if i in used}
    doc = {"fps": FPS, "w": tr.w, "h": tr.h, "key": KEY,
           "surfaces": [{"id": i, "w": w, "h": h} for i, (w, h) in sorted(tr.surfaces.items())],
           "images": {i: {"kind": im["kind"], "file": "images/%s/%s.png" % (im["kind"], i), "w": im["w"], "h": im["h"]}
                      for i, im in sorted(images.items())},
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
                if o["op"] != "img":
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
        self._runs = {}

    def start(self):
        self.surf = {i: bytearray(w * h) for i, (w, h) in self.dims.items()}
        self.taint = {i: [0] * (w * h) for i, (w, h) in self.dims.items()}

    # Every op writes through _put: rows of (x, y, bytes) runs, clipped; their taint cleared.
    def _put(self, s, runs, taint=None):
        W, H = self.dims[s]
        buf, tn = self.surf[s], self.taint[s]
        for x, y, b in runs:
            if y < 0 or y >= H or x >= W or x + len(b) <= 0:
                continue
            a = max(0, -x)
            e = min(len(b), W - x)
            i = y * W + x
            buf[i + a:i + e] = b[a:e]
            tn[i + a:i + e] = [0] * (e - a) if taint is None else taint[(x, y)][a:e]

    def _rect(self, s, x, y, w, h, c):
        W, H = self.dims[s]
        x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
        if x1 > x0:
            self._put(s, [(x0, yy, bytes([c]) * (x1 - x0)) for yy in range(y0, y1)])

    def _px(self, s, pts, c):
        W, H = self.dims[s]
        self._put(s, [(x, y, bytes([c])) for x, y in pts if 0 <= x < W and 0 <= y < H])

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

    def op(self, o, fx_runs=None, bit=0):
        s, kind = o["s"], o["op"]
        if kind == "clear":
            self.surf[s][:] = bytes([o["c"]]) * len(self.surf[s])
            self.taint[s][:] = [0] * len(self.surf[s])
        elif kind == "rect":
            x, y, w, h, c = o["x"], o["y"], o["w"], o["h"], o["c"]
            if o["fill"]:
                self._rect(s, x, y, w, h, c)
            else:
                for r in ((x, y, w, 1), (x, y + h - 1, w, 1), (x, y, 1, h), (x + w - 1, y, 1, h)):
                    self._rect(s, *r, c)
        elif kind == "line":
            self._px(s, _line(o["x0"], o["y0"], o["x1"], o["y1"]), o["c"])
        elif kind == "circle":
            self._px(s, (_disc if o["fill"] else _circle)(o["cx"], o["cy"], o["r"]), o["c"])
        elif kind == "img":
            self._put(s, [(o["x"] + dx, o["y"] + dy, seg) for dx, dy, seg in
                          self._image_runs(o["img"], o.get("src"), o["flip"], o["sc"])])
        elif kind == "surf":
            self._surf(o)
        elif kind == "fx":
            tn, n = self.taint[s], len(self.taint[s])
            for a, ln in zip(fx_runs[0::2], fx_runs[1::2]):
                for i in range(a, min(n, a + ln)):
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


def verify(out, tr):
    """Per shot: {frames, exact, residual (pixels differing over the shot),
    causes {effect: pixels it is under}, frames_with {effect: frames it
    differs in}, variants {effect: distinct writes (where and what) over the
    shot}, unattributed} of the film rebuilt
    from `out` against the Trace's own frames."""
    rp = Replay(out)
    n = tr.w * tr.h
    report, k = {}, 0
    for shot in rp.doc["shots"]:
        rp.start()
        bits, names = {}, {}
        res = {"frames": 0, "exact": 0, "residual": 0, "unattributed": 0, "causes": Counter(), "frames_with": Counter()}
        looks = defaultdict(set)
        for entry in shot["frames"]:
            for _ in range(entry["hold"]):
                fxs = [o for o in tr.frames[k]["ops"] if o["op"] == "fx"]
                fi = 0
                for o in entry["ops"]:
                    if o["op"] == "fx":
                        if o["name"] not in bits:
                            bits[o["name"]] = 1 << len(bits)
                            names[bits[o["name"]]] = o["name"]
                        rp.op(o, fxs[fi]["runs"], bits[o["name"]])
                        looks[o["name"]].add(fxs[fi]["h"])
                        fi += 1
                    else:
                        rp.op(o)
                got, want = rp.surf[0], tr.pixels[k][:n]
                res["frames"] += 1
                if got == want:
                    res["exact"] += 1
                else:
                    tn, here = rp.taint[0], Counter()
                    for i in range(n):
                        if got[i] != want[i]:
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
                k += 1
        res["variants"] = {name: len(v) for name, v in looks.items()}
        report[shot["id"]] = res
    return report


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", help="the folder scene.json and images/ go into")
    ap.add_argument("--shot", action="append", default=[], help="a shot to convert (repeatable; default: all)")
    ap.add_argument("--verify", action="store_true", help="replay the scene against the viewer's frames")
    args = ap.parse_args(argv)
    try:
        tr = trace(tuple(args.shot) or None)
    except island_film.NodeMissing as exc:
        sys.exit(str(exc))
    os.makedirs(args.out, exist_ok=True)
    doc = write(tr, args.out)
    per, tot, large = inventory(doc, args.out)
    report = verify(args.out, tr) if args.verify else {}
    for shot in doc["shots"]:
        sid = shot["id"]
        kinds = ", ".join("%s %d (%d px, %d B)" % (kd, *v) for kd, v in sorted(per[sid].items()))
        print("%s: %d frames, %d draw lists; %s; large char frames %d"
              % (sid, sum(f["hold"] for f in shot["frames"]), len(shot["frames"]), kinds, large[sid]))
        if sid in report:
            r = report[sid]
            print("  exact %d/%d (%.0f%%), residual %d px, unattributed %d"
                  % (r["exact"], r["frames"], 100.0 * r["exact"] / r["frames"], r["residual"], r["unattributed"]))
            for name, px in r["causes"].most_common():
                print("    %8d px in %3d frames, %3d looks  %s" % (px, r["frames_with"][name], r["variants"][name], name))
    print("film: " + ", ".join("%s %d (%d px, %d B)" % (kd, *v) for kd, v in sorted(tot.items()))
          + "; total %d B" % sum(v[2] for v in tot.values()))
    if report:
        with open(os.path.join(args.out, "report.json"), "w", encoding="utf-8") as f:
            json.dump({s: dict(r, causes=dict(r["causes"]), frames_with=dict(r["frames_with"]))
                       for s, r in report.items()}, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
