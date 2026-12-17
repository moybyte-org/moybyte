#!/usr/bin/env python3
"""Render the Handbook's pictures from their real sources into
`docs/handbook/pictures/NAME.moyimg` (MOY64 indices, `moyimg-v1`), which
`tools/handbook_build.py` freezes with the pages:

  * console frames (`desk`, `moy`, `touch`): shell goldens' frames, cut to
    their part of the glass and box-filtered to MOY64;
  * icon-style Moy (`moy_close_{tip,cheer,think}` 32x32 for P4s,
    `moy_wide_{tip,cheer,think}` 16x16 for S3/T-Deck): rendered from the
    console's icon Moy (`runtime/shell/chrome.py` `_ICON_ART["moy"]`);
  * chapter title cards (`ch1`..`ch5`): each chapter's own game rendered from
    its last code step (`ch5` is also the Book Home hero at 160x120);
  * recipe cards (`do_*`): a frame of each recipe's `example_cart`.

    tools/handbook_pictures.py                  write every picture
    tools/handbook_pictures.py --art            write Moy, chapter and recipe cards
    tools/handbook_pictures.py --check [DUMP]   verify every stored picture matches its source
    tools/handbook_pictures.py DUMP             write console frames from an existing golden dump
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


# Handbook Moy poses in the console icon's friendly style (16x16 base, doubled
# to 32x32 for `close`): same body, outline, shading, and palette as
# `runtime/shell/chrome.py`'s `_ICON_ART["moy"]`.
MOY_POSES_16 = {
    "tip": (
        "................", "...0000000......", "..0ddddddd0.....", ".0d66ddddd0.....",
        ".0dddddddd0.....", ".0dddddddd0000..", ".0dd77d77ddddd0.", ".0dd70d70ddddd0.",
        ".0dddddddddddd0.", ".0dd0ddd0ddddd0.", ".0ddd000dddddd0.", ".0dddddddddddd0.",
        ".0dddddddddddd0.", "..022222222220..", "..02220002220...", "...000...000....",
    ),
    "cheer": (
        "................", "...0000000......", "..0ddddddd0.....", ".0d66ddddd0.....",
        ".0dddddddd0.....", ".0dddddddd0000..", ".0dd00d00ddddd0.", ".0d0dd0dd0dddd0.",
        ".0dddddddddddd0.", ".0dd00000ddddd0.", ".0ddd070dddddd0.", ".0dddddddddddd0.",
        ".0dddddddddddd0.", "..022222222220..", "..02220002220...", "...000...000....",
    ),
    "think": (
        "................", "...0000000......", "..0ddddddd0.....", ".0d66ddddd0.....",
        ".0dddddddd0.....", ".0dddddddd0000..", ".0dd70d70ddddd0.", ".0dd77d77ddddd0.",
        ".0dddddddddddd0.", ".0dddd0ddddddd0.", ".0ddd020dddddd0.", ".0dddd0ddddddd0.",
        ".0dddddddddddd0.", "..022222222220..", "..02220002220...", "...000...000....",
    ),
}
MOY_SIZES = (("close", 32), ("wide", 16))

# Each recipe card's frame of its example_cart: the frame it is taken at, and
# the buttons played before it ({frame: [name]}, `+name`/`-name` holding and
# letting go), so the card shows the game doing the recipe's trick.
_RIGHT = {5: ["+right"]}
_START = {5: ["a"], 30: ["a"]}
RECIPE_FRAMES = {
    "do_walls": (30, _RIGHT),
    "do_jump": (101, _RIGHT),           # Moy falling into the first gap
    "do_aabb": (35, {}),
    "do_damage": (200, _START),
    "do_particles": (55, {}),
    "do_juice": (100, {5: ["a"], 20: ["a"]}),
    "do_music": (30, {}),
    "do_title": (12, {}),
    "do_camera": (70, _RIGHT),
    "do_best": (600, _START),
}


def _canvas_rgb_rows(cv):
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
    return w, h, rows


def render_moy():
    """Render Handbook Moy in the console icon's friendly style at `close`
    (32x32) and `wide` (16x16) for tip/cheer/think, keeping index 64 transparent."""
    from runtime import moyimg

    out = {}
    for sz_name, side in MOY_SIZES:
        sc = side // 16
        for mood, rows in MOY_POSES_16.items():
            pix = bytearray([64] * (side * side))
            for y, row in enumerate(rows):
                for x, ch in enumerate(row):
                    if ch == ".":
                        continue
                    c = int(ch, 16)
                    for dy in range(sc):
                        base = (y * sc + dy) * side + x * sc
                        for dx in range(sc):
                            pix[base + dx] = c
            out["moy_%s_%s" % (sz_name, mood)] = moyimg.encode_moyimg(side, side, pix)
    return out


def render_chapter_cards():
    """Render each first-game chapter's title card (`ch1`..`ch5`) from its own
    last code step on the Handbook's 160x120 stage."""
    from runtime import handbook_book as hb, handbook_source, host_canvas, moyimg

    out = {}
    pages = handbook_source.pages(handbook_source._read(handbook_source.BOOK, "first_game.md"), "first_game.md")
    sheet = handbook_source._read(handbook_source.CART, "sprites.moygfx")
    map_text = handbook_source._read(handbook_source.CART, "map.moymap")
    data = {"INDEX": "", "BOOK": b"", "WBITS": handbook_source.WBITS,
            "SHEET": sheet, "MAP": map_text, "PICS": {}}
    book = hb.Book(data)
    cv = host_canvas.make_canvas(320, 240)
    for p in pages:
        card = p.get("card", "")
        if not card:
            continue
        code_steps = [st for st in p["steps"] if st.get("c")]
        if not code_steps:
            continue
        st = code_steps[-1]
        lay = hb.run(cv, st["c"], st.get("f", 1), book)
        if lay is None:
            raise SystemExit("chapter card %s failed to render" % card)
        w, h, rows = _canvas_rgb_rows(lay)
        k = 1 if card == "ch5" else 2
        out[card] = moyimg.encode_moyimg(w // k, h // k, indices(fit(rows, (0, 0, w, h), k)))
    return out


def render_recipe_cards():
    """Render each Do recipe's title card (`do_*`) from its `example_cart` on
    the host console (320x240 downsampled to 80x60), each in a console of
    its own, played by its `RECIPE_FRAMES` plan."""
    import json
    import random
    import shutil
    from runtime import handbook_source, host_app, moyimg
    tests_dir = os.path.join(ROOT, "tests")
    if tests_dir not in sys.path:
        sys.path.insert(0, tests_dir)
    from ws_helpers import no_unlock_banner, open_cart, stopped_clock

    pages = handbook_source.pages(handbook_source._read(handbook_source.BOOK, "tricks.md"), "tricks.md")
    out = {}
    dt = 1 / 30
    for p in pages:
        card = p.get("card", "")
        cid = p.get("example_cart", "")
        if not (card and cid):
            continue
        src = os.path.join(ROOT, "system_carts", cid + ".moy")
        if not os.path.isdir(src):
            raise SystemExit("recipe example_cart %r not found at %s" % (cid, src))
        title = json.loads(open(os.path.join(src, "manifest.json"), encoding="utf-8").read())["title"]
        target_f, plan = RECIPE_FRAMES[card]
        # The tick clock stands still, as under the shell goldens, and a
        # Python cart's rnd starts from one seed: what a frame draws follows
        # from the frames and the plan alone, so a card is the same every run.
        with tempfile.TemporaryDirectory(prefix="handbook_recipes_") as td, stopped_clock(100000):
            shutil.copytree(src, os.path.join(td, cid + ".moy"))
            ws = host_app.build_workstation(td, sys_size=(320, 240),
                                            panel_diagonal_in=2.8, font_scale=1, windowed=False)
            no_unlock_banner(ws)
            drv = host_app.ConsoleDriver(ws)
            for _ in range(3):
                drv.frame(dt)
            random.seed(7)
            open_cart(ws, title)
            ws.pointer.visible = False
            ws.pointer.x = ws.pointer.y = -100
            for f in range(target_f):
                for act in plan.get(f, ()):
                    if act[0] in "+-":
                        drv.hold(act[1:], act[0] == "+")
                    else:
                        drv.press(act)
                drv.frame(dt)
            w, h, rows = _canvas_rgb_rows(ws.sys_canvas)
            k = 4
            out[card] = moyimg.encode_moyimg(w // k, h // k, indices(fit(rows, (0, 0, w, h), k)))
    return out


def render_console_frames(dump_dir):
    """Render console frames (`desk`, `moy`, `touch`) from a golden dump dir."""
    from runtime import moyimg
    out = {}
    for name, cfg, surface, box, k in PICTURES:
        path = os.path.join(dump_dir, "test_shell_goldens", "test_shell_surfaces_match_goldens[%s]" % cfg,
                            surface + ".png")
        _w, _h, rows = read_png(path)
        out[name] = moyimg.encode_moyimg(box[2] // k, box[3] // k, indices(fit(rows, box, k)))
    return out


def render_art():
    """Render all non-golden pictures: Moy, chapter cards, and recipe cards."""
    out = {}
    out.update(render_moy())
    out.update(render_chapter_cards())
    out.update(render_recipe_cards())
    return out


def _write_all(rendered):
    os.makedirs(OUT, exist_ok=True)
    for name, text in sorted(rendered.items()):
        with open(os.path.join(OUT, name + ".moyimg"), "w", encoding="utf-8") as f:
            f.write(text)
        print("%s: %d bytes" % (name, len(text)))


def check_pictures(dump_dir=None, include_console=True):
    """Verify every stored `.moyimg` in docs/handbook/pictures/ equals its
    source re-rendered, and no stray files remain. Returns list of mismatches."""
    expected = render_art()
    if include_console:
        d = dump_dir or dump()
        expected.update(render_console_frames(d))
    errors = []
    disk = sorted(fn[:-len(".moyimg")] for fn in os.listdir(OUT) if fn.endswith(".moyimg")) if os.path.isdir(OUT) else []
    console_names = {p[0] for p in PICTURES}
    for name in disk:
        if name not in expected and (include_console or name not in console_names):
            errors.append("extra stored picture %s.moyimg has no generator" % name)
    for name, want in sorted(expected.items()):
        path = os.path.join(OUT, name + ".moyimg")
        if not os.path.exists(path):
            errors.append("missing stored picture %s.moyimg" % name)
            continue
        got = open(path, encoding="utf-8").read()
        if got != want:
            errors.append("drifted picture %s.moyimg (re-run tools/handbook_pictures.py)" % name)
    return errors


def main(argv):
    if len(argv) > 1 and argv[1] in ("-h", "--help"):
        sys.stdout.write(__doc__)
        return 0
    if len(argv) > 1 and argv[1] == "--art":
        _write_all(render_art())
        return 0
    if len(argv) > 1 and argv[1] == "--check":
        no_console = "--no-console" in argv
        rest = [a for a in argv[2:] if a != "--no-console"]
        d = rest[0] if rest else None
        errs = check_pictures(dump_dir=d, include_console=not no_console)
        if errs:
            for e in errs:
                sys.stderr.write("FAIL: %s\n" % e)
            return 1
        print("handbook_pictures: OK")
        return 0
    rendered = render_art()
    d = argv[1] if len(argv) > 1 else dump()
    rendered.update(render_console_frames(d))
    _write_all(rendered)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
