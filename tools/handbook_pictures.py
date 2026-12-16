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


def _capture_island_frames():
    """Capture real frames from system_carts/moybyte.moybyte_island.moy on the
    host console (320x240) and return {name: (w, h, rows_rgb)}."""
    import shutil
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from runtime import host_app
    from ws_helpers import no_unlock_banner, open_cart

    targets = (
        ("01_island_sunrise", 40),
        ("02_moy_machine", 110),
        ("03_zip_arrives", 155),
        ("08_guardian_a", 320),
        ("10_guardian_b", 390),
        ("12_guardian_c", 475),
    )
    dt = 1 / 12
    got = {}
    with tempfile.TemporaryDirectory(prefix="handbook_island_") as td:
        carts_dir = os.path.join(td, "carts")
        os.makedirs(carts_dir, exist_ok=True)
        dst = os.path.join(carts_dir, "moybyte.moybyte_island.moy")
        shutil.copytree(os.path.join(ROOT, "system_carts", "moybyte.moybyte_island.moy"), dst)
        lua_path = os.path.join(dst, "main.lua")
        with open(lua_path, encoding="utf-8") as f:
            src = f.read()
        src = src.replace(
            "local now = time() - T0",
            "_TICK = (_TICK or 0) + 1; local now = (_TICK - 1) * 84",
        )
        with open(lua_path, "w", encoding="utf-8") as f:
            f.write(src)
        ws = host_app.build_workstation(carts_dir, sys_size=(320, 240),
                                        panel_diagonal_in=2.8, font_scale=1, windowed=False)
        no_unlock_banner(ws)
        drv = host_app.ConsoleDriver(ws)
        for _ in range(3):
            drv.frame(dt)
        open_cart(ws, "Moybyte Island")
        if hasattr(ws, "pointer") and ws.pointer is not None:
            ws.pointer.visible = False
            ws.pointer.x = ws.pointer.y = -100
        cur_f = 0
        for name, target_f in targets:
            while cur_f <= target_f:
                drv.frame(dt)
                cur_f += 1
            cv = getattr(ws.player, "canvas", None) if hasattr(ws, "player") else None
            if cv is None:
                cv = ws.sys_canvas
            w, h, buf = cv.w, cv.h, cv._buf
            rows = []
            for y in range(h):
                row = bytearray(w * 3)
                off = y * w * 2
                for x in range(w):
                    v = (buf[off + 2 * x] << 8) | buf[off + 2 * x + 1]
                    row[3 * x] = ((v >> 11) & 31) * 255 // 31
                    row[3 * x + 1] = ((v >> 5) & 63) * 255 // 63
                    row[3 * x + 2] = (v & 31) * 255 // 31
                rows.append(bytes(row))
            got[name] = (w, h, rows)
    return got


def _write_moy_poses(moyimg):
    """Write the 4 16x16 Moy guide poses (smile, tip, cheer, think) in MOY64."""
    # Canonical 16x16 Moy silhouette (0=clear/bg, 1=outline, 13=grape body, 14=cheek, 7=eye white, 10=yellow accent)
    base = [
        "................",
        "....11111111....",
        "...1DDDDDDDD1...",
        "..1DDDDDDDDDD1..",
        "..1DD77DD77DD1..",
        "..1DD71DD71DD1..",
        "..1DDDDDDDDDD1..",
        "..1DD1DDDD1DD1..",
        "..1DDD1111DDD1..",
        "..1DDDDDDDDDD1..",
        "..1DDDDDDDDDD1..",
        "...1DDDDDDDD1...",
        "....11111111....",
        "....11....11....",
        "....11....11....",
        "................",
    ]
    pal = {".": 0, "1": 0, "D": 13, "7": 7, "Y": 10, "P": 14, "B": 12, "G": 11, "O": 1}
    # Use dark navy outline (1) and transparent/panel-friendly bg (0)
    def make(grid):
        pix = bytearray()
        for row in grid:
            for ch in row:
                pix.append(pal[ch])
        return pix

    base_rows = [r.replace("1", "O") for r in base]
    tip_rows = list(base_rows)
    tip_rows[0] = "............YY.."
    tip_rows[1] = "....OOOOOOOOYY.."
    tip_rows[2] = "...ODDDDDDDDO..."
    tip_rows[3] = "..ODDDDDDDDDY..."

    cheer_rows = list(base_rows)
    cheer_rows[0] = ".Y............Y."
    cheer_rows[1] = "....OOOOOOOO...."
    cheer_rows[2] = "..YODDDDDDDDOY.."
    cheer_rows[8] = "..ODDDYYYYDDDO.."

    think_rows = list(base_rows)
    think_rows[0] = "...........BBB.."
    think_rows[1] = "....OOOOOOO..B.."
    think_rows[2] = "...ODDDDDDDDB..."
    think_rows[3] = "..ODDDDDDDDDB..."

    for name, rows in (("moy_smile", base_rows), ("moy_tip", tip_rows),
                       ("moy_cheer", cheer_rows), ("moy_think", think_rows)):
        text = moyimg.encode_moyimg(16, 16, make(rows))
        with open(os.path.join(OUT, name + ".moyimg"), "w", encoding="utf-8") as f:
            f.write(text)
        print("%s: 16x16, %d bytes" % (name, len(text)))


def _write_sprite_strips(moyimg):
    """Write the 4 'How it's drawn' 64x16 strips (four 16x16 stages of an 8x8
    sprite from system_carts/moybyte.handbook.moy/sprites.moygfx)."""
    from runtime.carts.editors_sheet import SpriteSheet
    with open(os.path.join(ROOT, "system_carts", "moybyte.handbook.moy", "sprites.moygfx"),
              encoding="utf-8") as f:
        sheet = SpriteSheet.from_hex(f.read())

    def tile_grid(tid):
        return [[sheet.tget(tid, x, y) for x in range(8)] for y in range(8)]

    def strip_for(tid, bg=1):
        g = tile_grid(tid)
        # Pick dominant non-zero colour for flat fill stage.
        counts = {}
        for row in g:
            for c in row:
                if c:
                    counts[c] = counts.get(c, 0) + 1
        main_c = max(counts, key=counts.get) if counts else 11
        w, h = 64, 16
        pix = bytearray([bg] * (w * h))
        for stage in range(4):
            ox = stage * 16
            # Subtle divider between frames
            if stage > 0:
                for y in range(h):
                    pix[y * w + ox] = 5
            for y in range(8):
                for x in range(8):
                    c = g[y][x]
                    if c == 0:
                        continue
                    # Stage 0: outline silhouette only; Stage 1: flat fill; Stage 2: colour + details; Stage 3: final on dark
                    if stage == 0:
                        edge = (x == 0 or x == 7 or y == 0 or y == 7
                                or g[y][x - 1] == 0 or g[y][x + 1] == 0
                                or g[y - 1][x] == 0 or g[y + 1][x] == 0)
                        if not edge:
                            continue
                        col = 7
                    elif stage == 1:
                        col = main_c
                    elif stage == 2:
                        col = c
                    else:
                        col = c
                    # Draw at 1x centred (or 2x? 8x8 at 2x = 16x16, leave 1px pad -> draw 8x8 at +4,+4 or 12x12)
                    # Draw 8x8 sprite at 1x centred inside 14x14 framed box so outline/grid is crisp
                    px0, py0 = ox + 4 + x, 4 + y
                    pix[py0 * w + px0] = col
        return pix

    for name, tid in (("strip_hero", 1), ("strip_brick", 3), ("strip_coin", 2), ("strip_slime", 5)):
        text = moyimg.encode_moyimg(64, 16, strip_for(tid))
        with open(os.path.join(OUT, name + ".moyimg"), "w", encoding="utf-8") as f:
            f.write(text)
        print("%s: 64x16, %d bytes" % (name, len(text)))


def write_art():
    """Generate the Moybyte Island hero, guardian title cards, Moy poses, and
    sprite strips into docs/handbook/pictures/*.moyimg."""
    from runtime import moyimg
    os.makedirs(OUT, exist_ok=True)
    frames = _capture_island_frames()
    crops = (
        ("island_hero", "01_island_sunrise", (0, 24, 320, 144), 2),
        ("card_doodle", "08_guardian_a", (0, 48, 320, 144), 4),
        ("card_zip", "03_zip_arrives", (0, 48, 320, 144), 4),
        ("card_grim", "10_guardian_b", (0, 48, 320, 144), 4),
        ("card_boom", "12_guardian_c", (0, 48, 320, 144), 4),
        ("card_cog", "02_moy_machine", (0, 48, 320, 144), 4),
    )
    for name, src_name, box, k in crops:
        _w, _h, rows = frames[src_name]
        text = moyimg.encode_moyimg(box[2] // k, box[3] // k, indices(fit(rows, box, k)))
        with open(os.path.join(OUT, name + ".moyimg"), "w", encoding="utf-8") as f:
            f.write(text)
        print("%s: %s, %dx%d, %d bytes" % (name, src_name, box[2] // k, box[3] // k, len(text)))
    _write_moy_poses(moyimg)
    _write_sprite_strips(moyimg)


def main(argv):
    if len(argv) > 1 and argv[1] in ("-h", "--help"):
        sys.stdout.write(__doc__)
        return 0
    if len(argv) > 1 and argv[1] == "--art":
        write_art()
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
