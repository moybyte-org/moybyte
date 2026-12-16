#!/usr/bin/env python3
"""Render the Handbook's pictures of the console from the console itself:
the shell goldens' frames (tests/test_shell_goldens.py, dumped under
MOYBYTE_GOLDEN_DUMP), each cut to its part of the glass, box-filtered down by
its divisor, mapped to MOY64 and written as a paint image
(docs/handbook/pictures/NAME.moyimg, runtime/carts/moyimg.py's format), which
tools/handbook_build.py freezes with the pages.

    tools/handbook_pictures.py            dump the three configs' frames and write the pictures
    tools/handbook_pictures.py DUMP       write them from a dump made already

A page's step names its picture with `<!-- picture=NAME -->`
(runtime/host/handbook_source.py).
"""

import os
import subprocess
import sys
import tempfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "device"))    # the canvas module MOY64 comes from
OUT = os.path.join(ROOT, "docs", "handbook", "pictures")

# (picture, the golden config, its surface, the part of the glass: x, y, w, h,
# and what it is divided by): a picture is a few KB in every image that
# carries the Handbook, the size the page shows it at on a desk
PICTURES = (
    ("desk", "p4_1024x600_cs2_fs1_windowed", "desk_two_windows", (0, 0, 1024, 600), 4),
    ("moy", "p4_1024x600_cs2_fs1_moy_menus", "sysmenu", (0, 0, 320, 240), 2),
    ("touch", "p4_1024x600_cs2_fs1_touchpad", "touchpad_console", (0, 0, 1024, 600), 4),
)


def read_png(path):
    """An 8-bit RGB PNG (tools/pngwrite.py's) as (w, h, rows of RGB bytes)."""
    with open(path, "rb") as f:
        data = f.read()
    at, w, h, idat = 8, 0, 0, b""
    while at < len(data):
        n = int.from_bytes(data[at:at + 4], "big")
        tag, body = data[at + 4:at + 8], data[at + 8:at + 8 + n]
        if tag == b"IHDR":
            w, h = int.from_bytes(body[0:4], "big"), int.from_bytes(body[4:8], "big")
            if body[8] != 8 or body[9] != 2 or body[12] != 0:
                raise SystemExit("%s: not an 8-bit RGB PNG" % path)
        elif tag == b"IDAT":
            idat += body
        at += 12 + n
    raw = zlib.decompress(idat)
    rows, prev, stride = [], bytearray(w * 3), w * 3
    for y in range(h):
        ft, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - 3] if i >= 3 else 0
            b, c = prev[i], prev[i - 3] if i >= 3 else 0
            if ft == 1:
                line[i] = (line[i] + a) & 255
            elif ft == 2:
                line[i] = (line[i] + b) & 255
            elif ft == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif ft == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(bytes(line))
        prev = line
    return w, h, rows


def fit(rows, box, k):
    """The part `box` of the frame, each k x k block of it averaged: RGB
    rows box_w / k x box_h / k."""
    x0, y0, bw, bh = box
    dw, dh = bw // k, bh // k
    out = [[None] * dw for _ in range(dh)]
    for y in range(dh):
        sy0, sy1 = y0 + y * k, y0 + (y + 1) * k
        for x in range(dw):
            sx0, sx1 = x0 + x * k, x0 + (x + 1) * k
            r = g = b = n = 0
            for sy in range(sy0, sy1):
                row = rows[sy]
                for sx in range(sx0, sx1):
                    r += row[3 * sx]
                    g += row[3 * sx + 1]
                    b += row[3 * sx + 2]
                    n += 1
            out[y][x] = (r // n, g // n, b // n)
    return out


def _yuv(c):
    y = 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]
    return y, c[2] - y, c[0] - y


def indices(px):
    """RGB rows as MOY64 indices, each the nearest colour by its light and
    its hue apart (a dark theme's navy is MOY64's navy, not its grey)."""
    from runtime import cover_png
    pal = cover_png.moy64()
    cols = [_yuv((pal[3 * i], pal[3 * i + 1], pal[3 * i + 2])) for i in range(len(pal) // 3)]
    near = {}
    out = bytearray()
    for row in px:
        for c in row:
            i = near.get(c)
            if i is None:
                q = _yuv(c)
                i = near[c] = min(range(len(cols)), key=lambda j: 2 * (cols[j][0] - q[0]) ** 2
                                  + (cols[j][1] - q[1]) ** 2 + (cols[j][2] - q[2]) ** 2)
            out.append(i)
    return out


def dump():
    """The three configs' frames, dumped by the goldens into a new folder."""
    d = tempfile.mkdtemp(prefix="handbook_pictures_")
    k = " or ".join("[%s]" % c for _p, c, _s, _b, _k in PICTURES)
    subprocess.run([sys.executable, "-m", "pytest", "tests/test_shell_goldens.py", "-q", "-p", "no:xdist",
                    "-k", "test_shell_surfaces_match_goldens and (%s)" % k],
                   cwd=ROOT, env=dict(os.environ, MOYBYTE_GOLDEN_DUMP=d), check=False)
    return d


def main(argv):
    if len(argv) > 1 and argv[1] in ("-h", "--help"):
        sys.stdout.write(__doc__)
        return 0
    from runtime import moyimg
    d = argv[1] if len(argv) > 1 else dump()
    os.makedirs(OUT, exist_ok=True)
    for name, cfg, surface, box, k in PICTURES:
        path = os.path.join(d, "test_shell_goldens", "test_shell_surfaces_match_goldens[%s]" % cfg,
                            surface + ".png")
        _w, _h, rows = read_png(path)
        text = moyimg.encode_moyimg(box[2] // k, box[3] // k, indices(fit(rows, box, k)))
        with open(os.path.join(OUT, name + ".moyimg"), "w", encoding="utf-8") as f:
            f.write(text)
        print("%s: %s %s, %d bytes" % (name, cfg, surface, len(text)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
