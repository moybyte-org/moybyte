#!/usr/bin/env python3
"""Every screen the installer shows, rendered on the host (#385;
native/moy_installer/README.md).

    installer_screens.py OUT_DIR [BOARD ...]

builds the installer's own screen code (`native/moy_installer/app/main/
installer_screen.c`'s `screen_draw` over `native/moy_gfx`'s `moy_splash`)
at each board's geometry (`MOY_KERNEL_PANEL_*` from its mpconfigboard.h,
turned and byte-swapped as its panel takes it) and writes one PNG a screen,
as a person sees the glass: `<board>_<nn>_<words>.png`. BOARD is a board.toml
`[board] ota` id; none: every board whose `[installer]` names a screen.

The screens are read from the installer's sources, so a new one is rendered
the day it is written: each literal `screen_show` in installer_main.c, the
install's stages (its `WHAT`) with the track empty, half and full, "Making
room" half way, and each reason the network gives (installer_main.c's
`net_trouble` and `offer_again` literals, installer_net.c's `*why` and
`reason_text`) as `screen_trouble` words it. A screen whose ink reaches the glass's outer
`EDGE` pixels is CLIPPED: named, and the exit status is 1.
"""

import array
import ctypes
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import installer_build  # noqa: E402
import pngwrite  # noqa: E402
from runtime.host import native_build  # noqa: E402

MAIN = ROOT / "native" / "moy_installer" / "app" / "main"
GFX = ROOT / "native" / "moy_gfx"
EDGE = 4
SCRATCH = 12288
BAND_ROWS = 8
GEOM = ("MOY_KERNEL_PANEL_W", "MOY_KERNEL_PANEL_H", "MOY_KERNEL_PANEL_ROT",
        "MOY_KERNEL_PANEL_SWAP")


def boards():
    """{ota id: board dir} of every board in the tree."""
    out = {}
    for toml in sorted((ROOT / "firmware").glob("*/board.toml")):
        b = installer_build.board_config.load(toml.parent).get("board", {})
        if "ota" in b:
            out[b["ota"]] = toml.parent
    return out


def with_screen():
    """The ota ids of the boards whose installer has a screen."""
    return [k for k, d in boards().items()
            if (installer_build.installer(d) or {}).get("screen")]


def geometry(board):
    """(w, h, rot, swap) of `board`'s kernel screens."""
    d = boards()[board]
    g = installer_build.header_defines(installer_build.mpy_board_dir(d) / "mpconfigboard.h", GEOM)
    if len(g) != 4:
        raise SystemExit("%s: no MOY_KERNEL_PANEL_W/H/ROT/SWAP" % board)
    return tuple(g[k] for k in GEOM)


def _literals(text, pattern):
    return [m.group(1).replace("\\n", "\n") for m in re.finditer(pattern, text)]


def statuses():
    """[(status, permille)] of every screen the installer shows."""
    main = (MAIN / "installer_main.c").read_text()
    net = (MAIN / "installer_net.c").read_text()
    out = [(s, -1) for s in _literals(main, r'screen_show\("([^"]+)",\s*(?:-1|1000)\)')]
    for m in re.finditer(r'screen_show\([^"()]*\?\s*"([^"]+)"\s*:\s*"([^"]+)"', main):
        out += [(m.group(1), -1), (m.group(2), -1)]
    m = re.search(r"WHAT\[\]\s*=\s*\{(.*?)\};", main, re.S)
    for stage in re.findall(r'"([^"]+)"', m.group(1)):
        out += [(stage, 0), (stage, 500), (stage, 1000)]
    m = re.search(r'"(Making room) %lu%%"', main)
    out.append(("%s 50%%" % m.group(1), -1))
    whys = _literals(main, r'(?:net_trouble|offer_again)\("([^"]+)"\)')
    whys += _literals(net, r'\*why = "([^"]+)"')
    whys += _literals(net, r'return "([^"]+)";')
    seen = set()
    result = []
    for s, p in out + [("\0" + w, -1) for w in whys]:
        if (s, p) not in seen:
            seen.add((s, p))
            result.append((s, p))
    return result


def library(geom):
    """The installer's screen built for `geom` (w, h, rot, swap), or None with
    no C compiler."""
    w, h, rot, swap = geom
    defs = ["-DMOY_INSTALLER_SCREEN=1", "-DMOY_INSTALLER_HOST=1",
            "-DMOY_KERNEL_PANEL_W=%d" % w, "-DMOY_KERNEL_PANEL_H=%d" % h,
            "-DMOY_KERNEL_PANEL_ROT=%d" % rot, "-DMOY_KERNEL_PANEL_SWAP=%d" % swap]
    so = native_build.build(
        "installer_screen_%dx%d_%d_%d" % (w, h, rot, swap), str(MAIN / "installer_screen.c"),
        ["moy_scr.c", "moy_scr.h", "moy_path.c", "moy_path.h", "moy_path_faces.h", "moy_text.h",
         "moy_gfx_base.h", "moy_gfx_base.c"],
        str(ROOT / ".build" / "host_installer_screen"),
        cflags=native_build.BASE_CFLAGS + ["-Wall", "-Werror"] + defs,
        libmoy_dir=[str(GFX), str(GFX / "libmoy"), str(ROOT / "native" / "moy_kernel"),
                    str(ROOT / "native" / "moy_spine")])
    if so is None:
        return None
    lib = ctypes.CDLL(so)
    lib.screen_draw.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                ctypes.c_char_p, ctypes.c_int]
    lib.screen_trouble.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
    return lib


def line(lib, status):
    """The words a status shows: a network's reason through screen_trouble."""
    if not status.startswith("\0"):
        return status
    buf = ctypes.create_string_buffer(96)
    lib.screen_trouble(buf, 96, status[1:].encode())
    return buf.value.decode()


def render(lib, geom, status, permille):
    """(pixels, failed draws): the screen as a person sees it, rows of RGB565
    words, w x h."""
    w, h, rot, swap = geom
    fw, fh = (h, w) if rot in (90, 270) else (w, h)
    fb = (ctypes.c_uint16 * (fw * fh))()
    band = (ctypes.c_uint16 * (w * BAND_ROWS))()
    scratch = ctypes.create_string_buffer(SCRATCH)
    fails = lib.screen_draw(fb, band, scratch, status.encode(), permille)
    px = array.array("H", bytes(fb))
    if swap:
        px.byteswap()
    # rot maps the logical (x, y) onto the framebuffer counter-clockwise
    # (moy_scr.h): 90 to (y, w-1-x), 180 to (w-1-x, h-1-y), 270 to (h-1-y, x)
    if rot == 0:
        rows = [px[y * w:(y + 1) * w] for y in range(h)]
    elif rot == 90:
        rows = [px[y::fw][::-1] for y in range(h)]
    elif rot == 180:
        rows = [px[(h - 1 - y) * fw:(h - y) * fw][::-1] for y in range(h)]
    else:
        rows = [px[h - 1 - y::fw] for y in range(h)]
    return rows, fails


def clipped(rows):
    """Whether ink reaches the outer EDGE pixels (the ground is the corner's)."""
    bg = rows[0][0]
    h, w = len(rows), len(rows[0])
    for y in range(h):
        r = rows[y]
        edge = r if y < EDGE or y >= h - EDGE else r[:EDGE] + r[-EDGE:]
        if edge.count(bg) != len(edge):
            return True
    return False


def png(rows):
    lut = {}
    out = []
    for r in rows:
        for v in set(r) - lut.keys():
            lut[v] = bytes((((v >> 11) & 31) * 255 // 31, ((v >> 5) & 63) * 255 // 63,
                            (v & 31) * 255 // 31))
        out.append(b"".join(map(lut.__getitem__, r)))
    return pngwrite.png_bytes(out, len(rows[0]), len(rows))


def slug(words):
    return re.sub(r"[^a-z0-9]+", "_", words.lower()).strip("_")[:40]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0].startswith("-"):
        print(__doc__.strip())
        return 0 if argv[:1] in (["-h"], ["--help"]) else 2
    out = Path(argv[0])
    out.mkdir(parents=True, exist_ok=True)
    bad = 0
    for board in argv[1:] or with_screen():
        geom = geometry(board)
        lib = library(geom)
        if lib is None:
            print("no C compiler")
            return 1
        for i, (status, permille) in enumerate(statuses()):
            words = line(lib, status)
            rows, fails = render(lib, geom, words, permille)
            name = "%s_%02d_%s%s.png" % (board, i, slug(words),
                                         "" if permille < 0 else "_%d" % permille)
            (out / name).write_bytes(png(rows))
            if fails or clipped(rows):
                bad += 1
                print("CLIPPED %s: %r" % (name, words))
            else:
                print(name)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
