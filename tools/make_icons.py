#!/usr/bin/env python3
"""The console's icon sets (docs/history/look_2026-10.md step 16): the pixel set and
the smooth sets' masks, built from their sources in native/moy_ui/icons/.

Every set fills the slots of `pixel/slots.txt`.

* The PIXEL set is `pixel/system_icons.moygfx`, a 16x16 IconSheet of 8x7
  tiles that `pixel/pixel_icons.py` draws. Its first line is `clear 16`: its
  clear pixel is past the palette (a `.` in the file), so the canonical
  Moy's index-0 outline draws.
* A SMOOTH set is `smooth/<set>/<slot>.svg`, 24-unit line art, and a
  `<slot>.fill.svg` layer where the set has two. Each layer of each set is
  rasterised by resvg at every size of SIZES into a font file, format
  version 2 (native/moy_gfx/moy_text.h): slot n is the glyph at byte
  FIRST + n of its index, which the icons draw by index (moy_text_glyph),
  never decoded as text, so a slot's byte may be past 0x7f; its box placed so that the glyph drawn at (x, y) puts the
  icon's square at (x, y); 2 bpp at 16 px and under, 4 bpp above. A
  slot's coverage is the alpha of its render quantised as the targets'
  (docs/media/look_2026-10/mockups.py `levels`). Moy is not a mask: it is
  pixel art in every set. Redo is undo's mirror, in both kinds: its
  source is never read.

THE OUTLINES are the weather's, the timer's and the bell's line art as filled
shapes, for an icon beside a display label's text, in every theme:
tools/icon_outlines.py, whose OUTLINED lists them.

  build    every set -> native/moy_ui/icons/<set>[.fill]-<size>.fnt and
           set.json (the files, the sets each tier takes, the slots, the
           rasteriser's version), the pixel set from pixel_icons.py, the
           blocks' pictures -> blocks/blocks.pic, and every pointer
           family -> pointer/ptr-<family>-<size>.fnt.
  check    rebuild in memory and compare with the committed files; refused
           under another resvg, since a different rasteriser moves pixels.
  report   the bytes each tier's icons cost.

A tier takes the sets a seed theme names (native/moy_ui/themes/), at the
tier's sizes; tools/make_font.py's `module` freezes them beside the fonts.

EDITOR JUNIOR'S PICTURES (runtime/editors/junior.py) are two kinds, both in
the desk's tier only (a handheld opens a Junior cart in the full Editor):

* its tiles' pictures, pixel art in colour (`junior/junior_art.py`, the
  chunky family): `junior/junior.moyjr`, the line `MOYJR <tile> <cols>
  <rows>`, then a raw deflate stream (inflated once where it loads) of a
  line of JSON (the roles, the clear byte, each legend's rect and each
  picture's steps) and the sheet, a byte a cell, (cols x tile) cells a
  row: a cell is a MOY64 index, 64 + k for role k (resolved as it draws,
  runtime/editors/junior_pics.py), or the clear byte. `check` compares it
  inflated, since another zlib may deflate the same body to other bytes. A picture's tile is
  its 24-cell square, a legend a letter or an arrow a key cap wears;
* the marks it draws in one ink, the default set's line art at its tiles'
  size: `junior-<size>.fnt` for each of JUNIOR_SIZES, picture n of JUNIOR
  the glyph at byte FIRST + n, from `junior/<name>.svg` where Junior has a
  picture of its own, else the default set's slot of that name.

The POINTERS are pointer/pointer_art.py's families, one font file a family and
size: shape s's layer l is the glyph at byte FIRST + 3 s + l, its pen the
shape's hotspot (the font's ascent 0, so a glyph drawn at (x, y) puts its
hotspot there), 1 bpp for 1-bit art (every 16 px file, every size of the
pixel family) and 4 bpp for the smooth ones (`pointer_art.bpp`).
A tier takes every family, at its POINTER_SIZES: a pointer drawn at a scale
takes the size nearest it (runtime/toolkit/pointers.py).

The BLOCKS' PICTURES are `blocks/block_picture_art.py`'s, a 16x16 one-ink
picture a block of the catalogue, packed into `blocks/blocks.pic`: the
line `MOYPIC 16`, the names in order, space-separated, on the next, then
32 bytes a picture, two a row, the left pixel the high bit. Every tier
takes it (runtime/editors/block_pictures.py draws it in a kind's ink).

Run: python tools/make_icons.py [build | check | report]
"""

import io
import json
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import icon_outlines  # noqa: E402
ICONS = os.path.join(ROOT, "native", "moy_ui", "icons")
THEMES = os.path.join(ROOT, "native", "moy_ui", "themes")
PIXEL = os.path.join(ICONS, "pixel", "system_icons.moygfx")
PICTURES = os.path.join(ICONS, "blocks", "blocks.pic")

SIZES = {"handheld": (16,), "desktop": (16, 20, 24)}
POINTER_SIZES = {"handheld": (16, 32), "desktop": (32, 48)}
FIRST = 0x21                # slot n's byte is FIRST + n, through 0xff
MIRRORED = {"redo": "undo"}
PIXEL_ONLY = ("moy",)
JUNIOR = ("pencil", "bucket", "eraser", "mirror", "arrow_left", "arrow_right", "arrow_up",
          "arrow_down", "run", "retry", "play_full", "mic", "star", "hand")
JUNIOR_SIZES = (48,)
JUNIOR_TIER = "desktop"
# The deflate window of an image's packed icon files (module_lines): 1 KiB to
# inflate where one is read; a larger window packs the set barely smaller.
MODULE_WBITS = 10
DEFAULT_SET = "default"
FILL_DEFAULT = "#7da7ea"
# A two-layer set's fill colours, slot by slot (the targets' LUNA_FILL,
# docs/media/look_2026-10/rounds/round7.py): the fill is the set's art, so it
# travels with the set, not with a theme.
FILLS = {
    "luna": {"files": "#f5c542", "folder": "#f5c542", "notes": "#ffffff", "doc": "#ffffff",
             "art": "#ffffff", "wallpaper": "#9fd0ff", "play": "#46b843", "run": "#46b843",
             "game": "#c9d3e6", "settings": "#b8c0cc", "trash": "#c9d3e6", "del": "#c9d3e6",
             "moy": "#c9b8ff", "home": "#f2a65a", "moyhome": "#f2a65a", "projects": "#f5c542", "star_on": "#f5c542",
             "paint": "#e2582e", "storybook": "#e2582e", "music": "#46b843",
             "battery": "#46b843", "calc": "#c9d3e6", "getcarts": "#46b843",
             "save": "#7da7ea", "sprite": "#9be36b", "map": "#9fd0ff", "mute": "#c9d3e6",
             "copy": "#ffffff", "palette": "#f2c38a",
             "export": "#f5c542", "warn": "#f5c542", "brush": "#e2582e", "pointer": "#ffffff",
             "grid": "#9fd0ff", "volume": "#c9d3e6", "trophy": "#f5c542", "lock": "#f5c542",
             "heart": "#e2582e", "spark": "#f5c542", "smile": "#f5c542", "key": "#f5c542",
             "sun": "#f5c542", "mic": "#c9d3e6", "handbook": "#e2582e", "terminal": "#c9d3e6",
             "cloud": "#d5e6f7", "sun_cloud": "#d5e6f7", "rain": "#d5e6f7", "snow": "#d5e6f7",
             "storm": "#b8c0cc", "fog": "#d5e6f7", "timer": "#ffffff", "bell": "#f5c542",
             "drop": "#9fd0ff", "bulb": "#f5c542"},
}


def slots():
    with open(os.path.join(ICONS, "pixel", "slots.txt")) as f:
        return [ln.split()[1] for ln in f if ln.strip()]


def sets():
    """{set: [layer, ...]}: every smooth set and its layers ("ink", "fill")."""
    out = {}
    d = os.path.join(ICONS, "smooth")
    for name in sorted(os.listdir(d)):
        files = os.listdir(os.path.join(d, name))
        out[name] = ["ink"] + (["fill"] if any(f.endswith(".fill.svg") for f in files) else [])
    return out


def versions():
    from importlib import metadata
    return {"resvg-py": metadata.version("resvg-py")}


def bpp_of(size):
    return 2 if size <= 16 else 4


def file_name(set_name, layer, size):
    return "%s%s-%d.fnt" % (set_name, ".fill" if layer == "fill" else "", size)


def _levels(alpha, bpp):
    """Coverage 0..255 -> levels 0..2**bpp-1, as the targets quantise."""
    n = (1 << bpp) - 1
    return [round(a * n / 255) for a in alpha]


def raster(set_name, layer, slot, size):
    """The slot's coverage at `size` px, rows of levels, or None when the set
    has no source for it."""
    name = slot + (".fill" if layer == "fill" else "") + ".svg"
    return _raster(os.path.join(ICONS, "smooth", set_name, name), size)


def _raster(path, size):
    import resvg_py
    from PIL import Image
    if not os.path.exists(path):
        return None
    with open(path) as f:
        src = f.read()
    png = bytes(resvg_py.svg_to_bytes(svg_string=src, width=size, height=size))
    a = list(Image.open(io.BytesIO(png)).convert("RGBA").getchannel("A").tobytes())
    lv = _levels(a, bpp_of(size))
    return [lv[y * size:(y + 1) * size] for y in range(size)]


def _pack(levels, bpp):
    out = bytearray((len(levels) * bpp + 7) // 8)
    for i, v in enumerate(levels):
        bit = i * bpp
        out[bit >> 3] |= v << (8 - bpp - (bit & 7))
    return bytes(out)


def junior_raster(name, size):
    """Junior's picture `name` at `size` px: its own source, else the default
    set's slot."""
    got = _raster(os.path.join(ICONS, "junior", name + ".svg"), size)
    return got if got is not None else raster(DEFAULT_SET, "ink", name, size)


def junior_file(size):
    return "junior-%d.fnt" % size


OUTLINES = os.path.join(os.pardir, "moy_ui_icon_paths.h")
JUNIOR_PICS = os.path.join("junior", "junior.moyjr")
JUNIOR_CLEAR = 255
JUNIOR_COLS = 8


def junior_pictures():
    """`junior.moyjr` (the module docstring's EDITOR JUNIOR'S PICTURES):
    junior_art's pictures, a tile each distinct grid, and its legends."""
    sys.path.insert(0, os.path.join(ICONS, "junior"))
    try:
        import junior_art as art
    finally:
        sys.path.pop(0)
    n = art.N
    roles = list(art.ROLES)

    def byte(c):
        if c is None:
            return JUNIOR_CLEAR
        return 64 + roles.index(c) if isinstance(c, str) else c

    tiles = []
    seen = {}
    pictures = {}
    for name, steps in sorted(art.pictures().items()):
        out = []
        for st in steps:
            if st[0] == "img":
                cells = bytes(byte(c) for row in st[1] for c in row)
                t = seen.get(cells)
                if t is None:
                    t = seen[cells] = len(tiles)
                    tiles.append(cells)
                out.append([0, t])
            elif st[0] == "spr":
                out.append([1, st[1], st[2], st[3], st[4]])
            else:
                out.append([2, st[1], st[2], st[3], byte(st[4])])
        pictures[name] = out
    # the legends, a slot of 8 x 8 cells each, packed into tiles after them
    per = n // 8
    first = len(tiles)
    legends = {}
    sheet_legends = []
    ink = 64 + roles.index("L")
    for k, name in enumerate(sorted(art.LEGENDS)):
        rows = art.legend_rows(name)
        t, slot = divmod(k, per * per)
        while len(sheet_legends) <= t:
            sheet_legends.append(bytearray([JUNIOR_CLEAR]) * (n * n))
        sx, sy = slot % per * 8, slot // per * 8
        for j, row in enumerate(rows):
            for i, v in enumerate(row):
                if v == "1":
                    sheet_legends[t][(sy + j) * n + sx + i] = ink
        tt = first + t
        legends[name] = [tt % JUNIOR_COLS * n + sx, tt // JUNIOR_COLS * n + sy,
                         len(rows[0]), len(rows)]
    tiles += [bytes(b) for b in sheet_legends]
    rows_n = -(-len(tiles) // JUNIOR_COLS)
    w = JUNIOR_COLS * n
    pix = bytearray([JUNIOR_CLEAR]) * (w * rows_n * n)
    for t, cells in enumerate(tiles):
        ox, oy = t % JUNIOR_COLS * n, t // JUNIOR_COLS * n
        for j in range(n):
            pix[(oy + j) * w + ox:(oy + j) * w + ox + n] = cells[j * n:(j + 1) * n]
    meta = {"roles": roles, "clear": JUNIOR_CLEAR, "legends": legends, "pictures": pictures}
    head = "MOYJR %d %d %d\n" % (n, JUNIOR_COLS, rows_n)
    body = (json.dumps(meta, separators=(",", ":"), sort_keys=True) + "\n").encode() + bytes(pix)
    z = zlib.compressobj(9, zlib.DEFLATED, -15, 9)
    return head.encode() + z.compress(body) + z.flush()


def junior_unpacked(data):
    """`junior.moyjr`'s header and inflated body: what `check` compares,
    since another zlib may deflate the same body to other bytes."""
    a = data.index(b"\n") + 1
    return data[:a] + zlib.decompress(data[a:], -15)


def build_font(set_name, layer, size, names=None, source=None):
    """A version 2 font file: the slots of `set_name`'s `layer` at `size`
    (`names` in place of the slots, `source(name, size)` their rows)."""
    names = slots() if names is None else names
    if source is None:
        def source(slot, size):
            return raster(set_name, layer, slot, size)
    if FIRST + len(names) > 256:
        raise SystemExit("make_icons: %d slots, the index holds %d" % (len(names), 256 - FIRST))
    bpp = bpp_of(size)
    index = [0] * 256
    recs = [struct.pack("<I", 0)[:3] + struct.pack("<BBbbB", 0, 0, 0, 0, size)]
    cov = bytearray()
    rows_of = {}
    for n, slot in enumerate(names):
        if slot in PIXEL_ONLY:
            continue
        src = MIRRORED.get(slot)
        if src is not None:
            got = rows_of.get(src) or source(src, size)
            rows = [r[::-1] for r in got] if got is not None else None
        else:
            rows = source(slot, size)
        if rows is None:
            continue
        rows_of[slot] = rows
        ys = [y for y in range(size) if any(rows[y])]
        xs = [x for x in range(size) if any(r[x] for r in rows)]
        if not ys:
            continue
        x0, x1, y0, y1 = xs[0], xs[-1] + 1, ys[0], ys[-1] + 1
        lv = [rows[y][x] for y in range(y0, y1) for x in range(x0, x1)]
        index[FIRST + n] = len(recs)
        recs.append(struct.pack("<I", len(cov))[:3]
                    + struct.pack("<BBbbB", x1 - x0, y1 - y0, x0, size - y0, size))
        cov += _pack(lv, bpp)
    head = b"MFNT" + bytes((2, bpp, size, size, size, len(recs))) + struct.pack("<HI", 0, 0)
    data = head + bytes(index) + b"".join(recs) + bytes(cov)
    return data[:12] + struct.pack("<I", len(data)) + data[16:]


def outlines():
    def read(slot):
        with open(os.path.join(ICONS, "smooth", DEFAULT_SET, slot + ".svg")) as f:
            return f.read()
    return icon_outlines.header(slots(), read).encode()


def _pointers():
    sys.path.insert(0, os.path.join(ICONS, "pointer"))
    try:
        import pointer_art
    finally:
        sys.path.pop(0)
    return pointer_art


def pointer_file(family, size):
    return "ptr-%s-%d.fnt" % (family, size)


POINTERS = os.path.join(ICONS, "pointer")


def build_pointer_font(family, size):
    """A version 2 font file: every shape of pointer family `family` at `size`
    px, each layer a glyph whose pen is the shape's hotspot."""
    pt = _pointers()
    bpp = pt.bpp(family, size)
    index = [0] * 256
    recs = [struct.pack("<I", 0)[:3] + struct.pack("<BBbbB", 0, 0, 0, 0, size)]
    cov = bytearray()
    for s, shape in enumerate(pt.SHAPES):
        hx, hy, w, h, layers = pt.render(family, shape, size)
        for li, layer in enumerate(pt.LAYERS):
            lv = _levels(layers[layer], bpp)
            ys = [y for y in range(h) if any(lv[y * w:(y + 1) * w])]
            if not ys:
                continue
            xs = [x for x in range(w) if any(lv[y * w + x] for y in ys)]
            x0, x1, y0, y1 = xs[0], xs[-1] + 1, ys[0], ys[-1] + 1
            index[FIRST + len(pt.LAYERS) * s + li] = len(recs)
            recs.append(struct.pack("<I", len(cov))[:3]
                        + struct.pack("<BBbbB", x1 - x0, y1 - y0, x0 - hx, hy - y0, size))
            cov += _pack([lv[y * w + x] for y in range(y0, y1) for x in range(x0, x1)], bpp)
    head = b"MFNT" + bytes((2, bpp, size, 0, size, len(recs))) + struct.pack("<HI", 0, 0)
    data = head + bytes(index) + b"".join(recs) + bytes(cov)
    return data[:12] + struct.pack("<I", len(data)) + data[16:]


def seed_sets():
    """The smooth sets the seed themes name: what an image freezes."""
    names = set()
    for f in sorted(os.listdir(THEMES)):
        if not f.endswith(".json"):
            continue
        with open(os.path.join(THEMES, f)) as fh:
            look = json.load(fh).get("look", {})
        for part in [look] + [look.get(v, {}) for v in ("dark", "light")]:
            ic = part.get("icons") if isinstance(part, dict) else None
            if isinstance(ic, dict) and ic.get("kind") == "smooth":
                names.add(ic.get("set") or DEFAULT_SET)
    return sorted(names | {DEFAULT_SET})


def pixel_text():
    """The pixel set's .moygfx, drawn by pixel_icons.py."""
    sys.path.insert(0, os.path.join(ICONS, "pixel"))
    try:
        import pixel_icons
    finally:
        sys.path.pop(0)
    return pixel_icons.moygfx(slots())[0]


def pictures_pack():
    """The blocks' pictures, packed (the module docstring's BLOCKS'
    PICTURES); refused where a catalogue block has none or a picture is
    not 16 rows of 16 `#` and `.`."""
    import importlib.util

    def load(path):
        spec = importlib.util.spec_from_file_location(os.path.basename(path)[:-3], path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    pics = load(os.path.join(ICONS, "blocks", "block_picture_art.py")).PICTURES
    sys.path.insert(0, HERE)
    from board_config import runtime_file
    catalog = load(str(runtime_file("blocks_catalog.py"))).CATALOG
    missing = [k for k in catalog if k not in pics]
    if missing:
        raise SystemExit("make_icons: no picture for block(s) %s" % ", ".join(missing))
    out = bytearray(b"MOYPIC 16\n" + " ".join(pics).encode() + b"\n")
    for name, rows in pics.items():
        if len(rows) != 16 or any(len(r) != 16 or set(r) - set("#.") for r in rows):
            raise SystemExit("make_icons: picture %s is not 16 rows of 16 '#' and '.'" % name)
        for r in rows:
            v = int(r.replace("#", "1").replace(".", "0"), 2)
            out += bytes((v >> 8, v & 255))
    return bytes(out)


def build_all():
    files = {}
    table = {}
    for name, layers in sets().items():
        for layer in layers:
            for size in sorted({s for t in SIZES.values() for s in t}):
                fn = file_name(name, layer, size)
                files[fn] = build_font(name, layer, size)
                table[fn[:-4]] = {"set": name, "layer": layer, "size": size,
                                  "bpp": bpp_of(size), "bytes": len(files[fn])}
    frozen = seed_sets()
    tiers = {}
    for tier, sizes in SIZES.items():
        tiers[tier] = sorted(k for k, v in table.items()
                             if v["set"] in frozen and v["size"] in sizes)
    junior = {}
    for size in JUNIOR_SIZES:
        fn = junior_file(size)
        files[fn] = build_font(DEFAULT_SET, "ink", size, list(JUNIOR), junior_raster)
        junior[fn[:-4]] = {"size": size, "bytes": len(files[fn])}
    tiers[JUNIOR_TIER] = tiers[JUNIOR_TIER] + sorted(junior)
    files[JUNIOR_PICS] = junior_pictures()
    files[OUTLINES] = outlines()
    pt = _pointers()
    ptrs = {}
    for family in pt.FAMILIES:
        for size in sorted({s for t in POINTER_SIZES.values() for s in t}):
            fn = pointer_file(family, size)
            data = build_pointer_font(family, size)
            files[os.path.join("pointer", fn)] = data
            ptrs[fn[:-4]] = {"family": family, "size": size, "bytes": len(data)}
    ptr_tiers = {tier: sorted(k for k, v in ptrs.items() if v["size"] in sizes)
                 for tier, sizes in POINTER_SIZES.items()}
    meta = {"about": "The icon sets tools/make_icons.py builds (docs/history/look_2026-10.md "
                     "step 16): a smooth set's masks, a font file per layer and size, "
                     "slot n at byte `first` + n; a board takes its tier's files and "
                     "the pixel set.",
            "built_with": versions(), "first": FIRST, "slots": slots(),
            "mirrored": MIRRORED, "pixel_only": list(PIXEL_ONLY),
            "fills": {k: v for k, v in FILLS.items() if k in sets()},
            "fill_default": FILL_DEFAULT, "sets": sets(), "tiers": tiers, "masks": table,
            "junior": {"names": list(JUNIOR), "files": junior,
                       "pictures": {"file": JUNIOR_PICS, "tier": JUNIOR_TIER,
                                    "bytes": len(files[JUNIOR_PICS])}},
            "pointers": {"families": list(pt.FAMILIES), "shapes": list(pt.SHAPES),
                         "layers": list(pt.LAYERS), "tiers": ptr_tiers, "files": ptrs}}
    files["set.json"] = (json.dumps(meta, indent=1, sort_keys=True) + "\n").encode()
    files[os.path.join("pixel", "system_icons.moygfx")] = pixel_text().encode()
    files[os.path.join("blocks", "blocks.pic")] = pictures_pack()
    return files


def module_lines(tiers):
    """The icon files make_font.py's fonts_data carries: the mask files of
    the tiers `tiers` names (one tier, or a tuple of them), the pointers, the
    pixel set, the blocks' pictures and Junior's. A file a raw deflate stream
    of window MODULE_WBITS holds in fewer bytes is in `ICONS_Z` as that stream
    (runtime/toolkit/fontset.py inflates it where it is read); the rest,
    Junior's already deflated pictures, are in `ICONS` as they are."""
    if isinstance(tiers, str):
        tiers = (tiers,)
    with open(os.path.join(ICONS, "set.json"), "rb") as f:
        meta_b = f.read()
    meta = json.loads(meta_b)
    names = sorted({n for t in tiers for n in meta["tiers"].get(t, [])})
    ptrs = sorted({n for t in tiers for n in meta["pointers"]["tiers"].get(t, [])})
    files = []
    for d, group in ((ICONS, names), (POINTERS, ptrs)):
        for n in group:
            files.append((n + ".fnt", os.path.join(d, n + ".fnt")))
    paths = [PIXEL, PICTURES, os.path.join(ICONS, JUNIOR_PICS)]
    files += [(os.path.basename(p), p) for p in paths]
    plain, packed = ["ICONS = {"], ["ICONS_Z = {"]
    for name, path in files:
        with open(path, "rb") as f:
            data = f.read()
        z = zlib.compressobj(9, zlib.DEFLATED, -MODULE_WBITS, 9)
        small = z.compress(data) + z.flush()
        if len(small) < len(data):
            packed.append("    %r: %r," % (name, small))
        else:
            plain.append("    %r: %r," % (name, data))
    return ["ICONS_WBITS = %d" % MODULE_WBITS] + plain + ["}"] + packed + ["}"]


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "build"
    if cmd in ("-h", "--help"):
        print(__doc__)
        return 0
    if cmd == "report":
        meta = json.load(open(os.path.join(ICONS, "set.json")))
        px = os.path.getsize(PIXEL)
        ptrs = meta["pointers"]["files"]
        for tier, names in meta["tiers"].items():
            masks = sum((meta["masks"].get(n) or meta["junior"]["files"][n])["bytes"]
                        for n in names)
            pts = sum(ptrs[n]["bytes"] for n in meta["pointers"]["tiers"].get(tier, ()))
            print("%s: %d mask files, %d bytes; the pointers %d bytes; the pixel set %d bytes"
                  % (tier, len(names), masks, pts, px))
        for name in meta["sets"]:
            got = {k: v["bytes"] for k, v in meta["masks"].items() if v["set"] == name}
            print("  %s: %s" % (name, ", ".join("%s %d" % kv for kv in sorted(got.items()))))
        print("  junior: %s; its pictures %d" % (
            ", ".join("%s %d" % (k, v["bytes"]) for k, v in sorted(meta["junior"]["files"].items())),
            meta["junior"]["pictures"]["bytes"]))
        for fam in meta["pointers"]["families"]:
            got = {k: v["bytes"] for k, v in ptrs.items() if v["family"] == fam}
            print("  pointer %s: %s (%d)" % (fam, ", ".join("%s %d" % kv for kv in
                                                          sorted(got.items())), sum(got.values())))
        return 0
    if cmd == "check":
        meta = json.load(open(os.path.join(ICONS, "set.json")))
        if meta["built_with"] != versions():
            raise SystemExit("make_icons check: built with %s, this is %s"
                             % (meta["built_with"], versions()))
    files = build_all()
    if cmd == "check":
        bad = []
        for n, d in files.items():
            p = os.path.join(ICONS, n)
            if not os.path.exists(p):
                bad.append(n)
            elif n == JUNIOR_PICS:
                if junior_unpacked(open(p, "rb").read()) != junior_unpacked(d):
                    bad.append(n)
            elif open(p, "rb").read() != d:
                bad.append(n)
        have = {f for f in os.listdir(ICONS) if f.endswith(".fnt")}
        have |= {os.path.join("pointer", f) for f in os.listdir(POINTERS) if f.endswith(".fnt")}
        bad += sorted(have - set(files))
        if bad:
            print("make_icons check: these differ from their sources: " + ", ".join(bad))
            return 1
        print("make_icons check: %d files match their sources" % len(files))
        return 0
    if cmd != "build":
        print(__doc__)
        return 2
    for d in (ICONS, POINTERS):
        for f in os.listdir(d):
            if f.endswith(".fnt"):
                os.remove(os.path.join(d, f))
    for n, d in files.items():
        with open(os.path.join(ICONS, n), "wb") as f:
            f.write(d)
    print("make_icons: %d files" % len(files))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
