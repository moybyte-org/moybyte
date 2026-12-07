#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Nikola Jovicic
"""Build Moybyte Island, the cold-open film as a cart a console plays.

    python3 tools/island_film.py /tmp/moybyte.moybyte_island.moy                 # the cart, with its film
    python3 tools/island_film.py /tmp/moybyte.moybyte_island.moy --chip esp32s3  # ...and a board's module
    python3 tools/island_film.py /tmp/film --stream                      # film.idx and film.mfs alone

The film is the viewer's (docs/design/moy_island_look/index.html): its script
draws every frame into a palette-index framebuffer, and this runs that script
in node behind a stub document, at the viewer's 320x240 framing, and writes
the frames as a stream the cart (system_carts/moybyte.moybyte_island.moy, C) decodes
and blits. Nothing of the viewer is written twice, and the stream is never
committed: the cart in the tree carries its source alone.

THE CLOCK. The film is its shots (SHOTS, in the viewer's order) end to end,
each as long as the viewer says (MOY_SCENE.shots). Film frame k is the picture
at k / FPS seconds: the shot that time falls in, drawn at its own time.

THE FILES, little-endian.

film.idx:
    0   "MFI1"
    4   u16 width, u16 height
    8   u16 frames a second, u16 shots
    12  u32 frames
    16  each shot's first frame, a u32 a shot
    ..  each frame's offset in film.mfs, a u32 a frame, then film.mfs's size

film.mfs: "MFS1", then every frame in order. A frame is its RECORD, deflated
on its own (RFC 1951, no zlib header), so a decoder holds no history between
frames and reads on from where the last one ended. A record is pairs of
`skip`, `run` (LEB128), each `run` followed by that many palette indices: move
`skip` pixels on from where the last pair ended (row-major, from 0) and write
the run. A shot's first frame is drawn over a frame of zeros, every other over
the frame before it. Changed pixels fewer than GAP apart share a run, so a
pair's two numbers are never longer than the pixels it skips and a record is
at most width * height + 8 bytes.

`frames` below is the reference decoder; tests/test_island_film.py holds it
and the cart to the viewer's own frames.
"""

import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zlib
from fractions import Fraction

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

VIEWER = os.path.join(ROOT, "docs", "design", "moy_island_look")
CART = os.path.join(ROOT, "system_carts", "moybyte.moybyte_island.moy")
IDX, MFS = "film.idx", "film.mfs"

FRAMING = "tdeck"               # the viewer's 320x240 framing
TOD = "morning"
FPS = 30
SHOTS = ("shot01",)             # the shots the cart carries
GAP = 4                         # changed pixels this close share a run


class NodeMissing(RuntimeError):
    """This machine has no node to run the viewer in."""


# -- the viewer, in node -------------------------------------------------------

# What the viewer's script touches of a page, as build_assets.py's harness
# stubs it (render_viewer_frames_via_node); tests/test_island_film.py holds
# the two harnesses' frames equal.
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

_RENDER = """
const reqs = %s;
const S = window.MOY_SCENE;
S.state.framing = %s;
S.state.tod = %s;
S.state.lighting = true;
S.state.mouseX = 0;
S.state.mouseY = 0;
const out = [];
for (const [shot, t] of reqs) {
  S.state.shot = shot;
  S.applyLayout();
  const res = S.renderNow(t);
  out.push(Buffer.from(res.fb.slice(0, res.w * res.h)));
  if (out.length === 1) process.stdout.write(JSON.stringify({ w: res.w, h: res.h }) + "\\n");
}
for (const b of out) process.stdout.write(b);
"""


def _node(body):
    """What `body` (JavaScript, run once the viewer is ready) writes to
    stdout, the viewer's own script and its layers loaded before it."""
    if shutil.which("node") is None:
        raise NodeMissing("no node on PATH to run the film's viewer in")
    with open(os.path.join(VIEWER, "index.html"), encoding="utf-8") as f:
        html = f.read()
    needle = '<script src="layers_bundle.js"></script>'
    s0 = html.index("<script>", html.index(needle) + len(needle)) + len("<script>")
    with open(os.path.join(VIEWER, "layers_bundle.js"), encoding="utf-8") as f:
        bundle = f.read()
    script = "\n".join((
        _PAGE, bundle, html[s0:html.index("</script>", s0)],
        "(async () => {", "await window.MOY_SCENE.ready;", body,
        "})().catch((e) => { console.error(e); process.exit(1); });", ""))
    proc = subprocess.run(["node"], input=script.encode("utf-8"), capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError("the viewer failed in node:\n" + proc.stderr.decode("utf-8", "replace"))
    return proc.stdout


def viewer_shots():
    """[(shot id, its length in seconds as a Fraction)], in the film's order."""
    got = json.loads(_node("process.stdout.write(JSON.stringify(window.MOY_SCENE.shots));"))
    return [(s, Fraction(str(got["len"][s]))) for s in got["order"]]


def plan(shots, fps=FPS):
    """[[(shot id, seconds into it)] a shot] for the film of `shots`
    ([(id, length)]) at `fps`: THE CLOCK above."""
    out, start, k = [], Fraction(0), 0
    for sid, length in shots:
        out.append([])
        while Fraction(k, fps) < start + length:
            out[-1].append((sid, float(Fraction(k, fps) - start)))
            k += 1
        start += length
    return [s for s in out if s]


def render(reqs):
    """(width, height, [frame]) of the viewer's frames for `reqs`, [(shot id,
    seconds into it)]: each a palette index a pixel, row-major."""
    raw = _node(_RENDER % (json.dumps(reqs), json.dumps(FRAMING), json.dumps(TOD)))
    nl = raw.index(b"\n")
    meta = json.loads(raw[:nl])
    w, h = meta["w"], meta["h"]
    if len(raw) - nl - 1 != w * h * len(reqs):
        raise RuntimeError("the viewer wrote %d bytes for %d frames of %dx%d"
                           % (len(raw) - nl - 1, len(reqs), w, h))
    return w, h, [raw[nl + 1 + i * w * h:nl + 1 + (i + 1) * w * h] for i in range(len(reqs))]


# -- the stream ------------------------------------------------------------------

def _leb(v):
    out = bytearray()
    while v > 127:
        out.append(v & 127 | 128)
        v >>= 7
    out.append(v)
    return bytes(out)


_RUNS = re.compile(rb"[^\0]+(?:\0{1,%d}[^\0]+)*" % (GAP - 1), re.S)


def record(prev, cur):
    """The record that turns the frame `prev` into `cur` (THE FILES)."""
    n = len(cur)
    changed = (int.from_bytes(prev, "big") ^ int.from_bytes(cur, "big")).to_bytes(n, "big")
    out, at = bytearray(), 0
    for m in _RUNS.finditer(changed):
        out += _leb(m.start() - at) + _leb(m.end() - m.start()) + cur[m.start():m.end()]
        at = m.end()
    if len(out) > n + 8:
        raise ValueError("a record of %d bytes for a frame of %d" % (len(out), n))
    return bytes(out)


def _deflate(data):
    z = zlib.compressobj(9, zlib.DEFLATED, -15)
    return z.compress(data) + z.flush()


def encode(w, h, shots, fps=FPS):
    """(film.idx, film.mfs) for `shots`, each a list of frames."""
    mfs = bytearray(b"MFS1")
    firsts, offsets, k = [], [], 0
    for shot in shots:
        firsts.append(k)
        prev = bytes(w * h)
        for cur in shot:
            offsets.append(len(mfs))
            mfs += _deflate(record(prev, cur))
            prev = cur
            k += 1
    offsets.append(len(mfs))
    idx = b"MFI1" + struct.pack("<HHHHI", w, h, fps, len(shots), k)
    idx += struct.pack("<%dI" % len(firsts), *firsts) + struct.pack("<%dI" % len(offsets), *offsets)
    return idx, bytes(mfs)


def header(idx):
    """(width, height, fps, [each shot's first frame], [each frame's offset,
    then the stream's size]) of a film.idx."""
    if idx[:4] != b"MFI1":
        raise ValueError("not a film.idx")
    w, h, fps, shots, n = struct.unpack_from("<HHHHI", idx, 4)
    firsts = list(struct.unpack_from("<%dI" % shots, idx, 16))
    offsets = list(struct.unpack_from("<%dI" % (n + 1), idx, 16 + 4 * shots))
    return w, h, fps, firsts, offsets


def frames(idx, mfs):
    """Every frame of the film the two files hold, in order: the reference
    decoder."""
    w, h, _fps, firsts, offsets = header(idx)
    if mfs[:4] != b"MFS1" or offsets[-1] != len(mfs):
        raise ValueError("film.mfs is not the stream film.idx indexes")
    frame = bytearray(w * h)
    for k in range(len(offsets) - 1):
        z = zlib.decompressobj(-15)
        rec = z.decompress(mfs[offsets[k]:offsets[k + 1]])
        if not z.eof or z.unused_data:
            raise ValueError("frame %d is not one deflate stream" % k)
        if k in firsts:
            frame = bytearray(w * h)
        at = i = 0
        while i < len(rec):
            pair = []
            for _ in range(2):
                v = shift = 0
                while True:
                    b = rec[i]
                    i += 1
                    v |= (b & 127) << shift
                    shift += 7
                    if not b & 128:
                        break
                pair.append(v)
            at += pair[0]
            if at + pair[1] > w * h or i + pair[1] > len(rec):
                raise ValueError("frame %d's record leaves the picture" % k)
            frame[at:at + pair[1]] = rec[i:i + pair[1]]
            at += pair[1]
            i += pair[1]
        yield bytes(frame)


def export(out, shots=SHOTS, fps=FPS):
    """Write film.idx and film.mfs for `shots` (ids, or None for the whole
    film) into the folder `out`; the film's plan (`plan`)."""
    table = [s for s in viewer_shots() if shots is None or s[0] in shots]
    missing = set(shots or ()) - {s[0] for s in table}
    if missing:
        raise ValueError("the viewer has no %s" % ", ".join(sorted(missing)))
    reqs = plan(table, fps)
    w, h, got = render([r for shot in reqs for r in shot])
    cut, k = [], 0
    for shot in reqs:
        cut.append(got[k:k + len(shot)])
        k += len(shot)
    os.makedirs(out, exist_ok=True)
    for name, data in zip((IDX, MFS), encode(w, h, cut, fps)):
        with open(os.path.join(out, name), "wb") as f:
            f.write(data)
    return reqs


def build(out, chips=(), signed=True, shots=SHOTS):
    """The runnable cart at `out`: the source built (tools/wasm_cart.py, a
    module a chip of `chips`) and its film beside it; the film's plan."""
    from tools import wasm_cart
    wasm_cart.build(CART, out, chips, signed=signed)
    return export(out, shots)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", help="where the cart folder goes (with --stream: the two files)")
    ap.add_argument("--chip", action="append", default=[],
                    help="also compile and sign this chip's module (repeatable)")
    ap.add_argument("--unsigned", action="store_true", help="leave the modules unsigned")
    ap.add_argument("--shot", action="append", default=[],
                    help="a shot to carry (repeatable; default: %s)" % ", ".join(SHOTS))
    ap.add_argument("--all", action="store_true", help="carry every shot of the film")
    ap.add_argument("--stream", action="store_true", help="write film.idx and film.mfs alone")
    args = ap.parse_args(argv)
    shots = None if args.all else tuple(args.shot) or SHOTS
    try:
        reqs = (export(args.out, shots) if args.stream
                else build(args.out, args.chip, signed=not args.unsigned, shots=shots))
    except NodeMissing as exc:
        sys.exit(str(exc))
    print("%s: %d shots, %d frames at %d fps, film.mfs %d bytes"
          % (args.out, len(reqs), sum(map(len, reqs)), FPS,
             os.path.getsize(os.path.join(args.out, MFS))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
