"""The icon sets (docs/history/look_2026-10.md step 16, docs/media/look_2026-10/GAPS.md
18 and 25): what a theme's `icons` names and how an icon of it draws.

A theme's look sets `icons.kind` (`pixel` or `smooth`), `icons.set` and, for
a pixel set, `icons.swap`. A theme that sets no kind draws the shell's own
IconSheet (`ws.look.icon_sheet`, baked from chrome._ICON_ART),
and so would an image that carried none of the set's files (`carried`).
Every console image carries its tier's sets, the browser's the handheld's
and the desk's (tools/make_font.py's `module`).

* PIXEL: the IconSheet tools/make_icons.py builds, a tile a slot
  (`system_icons.moygfx`, its clear pixel 16, so Moy's index-0 outline
  draws), at whole scales. `icons.swap` is 16 hex digits, digit i the index
  that index i draws as (Bench takes the blue ramp down a step).
* SMOOTH: a set's masks, one font file per layer and size (2 bpp at 16 px,
  4 bpp at 24 px), drawn by `moy_ui.icon_mask` in the ink's colour; a
  `.fill` layer, where the set has one, under it in the set's fill colour.
  The largest size the box holds draws, centred. A slot the set lacks
  draws from the default set.
* A THEME'S OWN TILES: the package's `icons` sheet, in the pixel set's
  shape, and the slots its look's `icons.pixel_slots` names draw from it in
  place of the set's (Appearance.pixel_draw), in every theme. The package's
  maker ships them; the console paints no icon. Only what the Python shell
  draws through `Workstation.draw_icon` and `Workstation.icon` takes them;
  the icons the C toolkit draws (moy_ui_parts.c's `icon_d`: the engine's
  buttons, tabs and rows) are the built-in set's whatever the package
  ships (#269).
* Both: Moy is the pixel set's, in every theme; redo is undo's mirror
  (built so: make_icons mirrors the masks, the pixel set's art mirrors
  undo).

  spec(look) -> (kind, set, swap) | None      the live look's icon set
  carried(spec) -> spec | None                that set, where the image holds it
  draw(cv, kind, rect, ink, spec) -> bool     False: the set cannot draw it
  ink_span(kind, w, h, spec) -> (a, b) | None the columns its ink covers
  pixel_image(kind, swap) -> image | None     a pixel set tile, keyed clear
  pixel_slots(look) -> bytearray | None       the slots a theme draws from its own tiles
  pixel_sheet_of(src) -> IconSheet | None     a theme's tiles, read in the pixel shape
  weight(spec) -> float | None                a smooth set's line weight
  plus(cv, rect, ink, spec, stepped)          the set's `new` at any size
  junior(cv, name, x, y, ink) -> bool         Editor Junior's picture, JUNIOR_PX square

EDITOR JUNIOR'S ONE-INK MARKS are the default set's line art at the size its
tiles draw (tools/make_icons.py's JUNIOR, `junior-48.fnt`), picture n the
glyph at FIRST + n; the desk's tier carries them. Its pictures in colour are
runtime/editors/junior_pics.py's.
"""

import fontset as _fontset
import ui_draw as _ui_draw
from editors_sheet import IconSheet, _SheetSprite

SLOTS = (
    "moy", "home", "wifi", "wifi_off", "battery", "search", "play", "projects",
    "paint", "storybook", "files", "calc", "getcarts", "settings", "music", "notes",
    "code", "sprite", "map", "blocks", "scene", "undo", "redo", "run",
    "save", "pencil", "bucket", "line", "rect", "oval", "select", "flip",
    "rotate", "game", "app", "art", "wallpaper", "doc", "folder", "trash",
    "close", "minimize", "maximize", "back", "forward", "down", "new", "dup",
    "del", "enter", "backspace", "cart_py", "cart_lua", "cart_wasm", "cart_p8", "mute",
    "arrow_left", "arrow_right", "arrow_up", "arrow_down", "star", "star_on",
    "eraser", "mirror", "flip_v", "folder_open", "more", "stamp",
    "power", "sleep", "sliders", "copy", "palette", "export", "check", "warn",
    "text", "shapes", "to_front", "to_back", "spray", "picker", "pan", "cut",
    "paste", "layout", "slides", "background", "bubble", "align_l", "align_c", "align_r",
    "trans_none", "trans_fade", "trans_swipe", "brush", "resize", "pointer", "grid",
    "volume", "loop", "trophy", "lock", "heart", "spark", "smile", "key", "secret",
    "pause", "prev", "next", "stop", "retry", "minus", "plus", "playlist",
    "equalizer", "pulse", "moymesh", "sun", "mic", "handbook", "terminal",
    "cloud", "sun_cloud", "rain", "snow", "storm", "fog", "wind", "timer", "bell",
    "drop", "moyhome", "bulb",
)
SLOT = {n: i for i, n in enumerate(SLOTS)}
# The shell's own icon kinds (chrome._ICON's) by the slot they draw.
# ...and the shell's apps whose id is not their slot's name (the desk's
# tiles, a window's line icon and its chip draw an app by its id).
ALIASES = {"edit": "pencil", "gear": "settings", "batt": "battery", "moon": "sleep", "artwork": "paint",
           "appearance": "palette", "myart": "art", "jukebox": "music"}
FIRST = 0x21                  # slot n's byte in a mask file is FIRST + n (tools/make_icons.py)
SIZES = (24, 20, 16)          # the mask sizes, largest first
KINDS = ("smooth", "pixel")
DEFAULT_SET = "default"
FILL_DEFAULT = "#7da7ea"
PIXEL_COLS = 8
PIXEL_ROWS = -(-len(SLOTS) // PIXEL_COLS)   # pixel_icons.moygfx's tile rows
_NONE = -2147483648
# Editor Junior's one-ink marks, in tools/make_icons.py's order (tests/test_icon_sets.py
# holds the two equal), and their one size.
JUNIOR = ("pencil", "bucket", "eraser", "mirror", "arrow_left", "arrow_right", "arrow_up",
          "arrow_down", "run", "retry", "play_full", "mic", "star", "hand")
JUNIOR_AT = {n: i for i, n in enumerate(JUNIOR)}
JUNIOR_PX = 48
_JUNIOR_FILE = "junior-48.fnt"
_JUNIOR = [-1]                # its font id once looked up, 0 where the image carries none

_FONTS = {}                   # mask file -> font id, 0 where it does not load
_PIXEL = []                   # [IconSheet or None], loaded once
_IMAGES = {}                  # (slot, swap) -> keyed tile
_FILLS = {}                   # set -> {slot: colour}


def slot_of(kind):
    """The slot icon `kind` draws in, or None."""
    return SLOT.get(ALIASES.get(kind, kind))


def spec(look):
    """(kind, set, swap) of a live look (`chrome.Live.look`), or None where
    the theme names no icon set."""
    leaves = look[0]
    k = leaves.get("icons.kind", _NONE)
    if not 0 <= k < len(KINDS):
        return None
    texts = look[4] if len(look) > 4 else ()
    s = leaves.get("icons.set", _NONE)
    w = leaves.get("icons.swap", _NONE)
    name = texts[s - 1] if 0 < s <= len(texts) else None
    swap = texts[w - 1] if 0 < w <= len(texts) else None
    return KINDS[k], name or (DEFAULT_SET if KINDS[k] == "smooth" else None), _swap(swap)


def carried(spec_):
    """`spec_` where this image carries the set, else None: a smooth set
    draws where a mask file of it or of the default set is in the image, a
    pixel set where its IconSheet is. An image that carried none would
    draw the shell's own icons, as under a theme that names no set, rather
    than a set's slots it cannot draw."""
    if spec_ is None:
        return None
    if spec_[0] == "pixel":
        return spec_ if pixel_sheet() is not None else None
    for n in (spec_[1], DEFAULT_SET):
        for size in SIZES:
            if _fontset.icon_file("%s-%d.fnt" % (n, size)) is not None:
                return spec_
    return None


def _swap(text):
    if type(text) is not str or len(text) != 16:
        return None
    try:
        return bytes(int(ch, 16) for ch in text)
    except ValueError:
        return None


def _pixel_read(trow=None):
    """The pixel set's IconSheet, redo drawn as undo's mirror, or None where
    the image carries none: the whole set, or (`trow`) its tile row `trow`
    alone, PIXEL_COLS tiles of one row, its sixteen lines read by the parse
    the whole takes."""
    src = _fontset.icon_file("system_icons.moygfx")
    if src is None:
        return None
    rows = PIXEL_ROWS
    try:
        text = src.decode("ascii")
        if trow is not None:
            head = ""
            if text.startswith("clear "):
                end = text.find("\n")
                head = text[:end] + "\n" if end >= 0 else text + "\n"
                text = text[end + 1:] if end >= 0 else ""
            lines = [ln for ln in [ln.strip() for ln in text.split("\n")] if ln]
            text = head + "\n".join(lines[trow * 16:(trow + 1) * 16])
            rows = 1
        sheet = IconSheet.from_hex(text, PIXEL_COLS, rows)
    except (ValueError, UnicodeError):
        return None
    u, r = SLOT["undo"], SLOT["redo"]
    first = 0 if trow is None else trow * PIXEL_COLS
    if first <= u < first + sheet.count and first <= r < first + sheet.count:
        for y in range(16):
            for x in range(16):
                sheet.tset(r - first, 15 - x, y, sheet.tget(u - first, x, y))
    sheet.dirty = False
    return sheet


def pixel_sheet():
    """The pixel set's IconSheet, redo drawn as undo's mirror, or None where
    the image carries none."""
    if not _PIXEL:
        _PIXEL.append(_pixel_read())
    return _PIXEL[0]


# A `slots` look field's leaves hold this many slots each (tools/gen_os/style.py).
SLOT_BITS = 30
_SLOT_LEAVES = tuple("icons.pixel_slots.%d" % i for i in range(-(-len(SLOTS) // SLOT_BITS)))


def pixel_slots(look):
    """The slots a live look (`chrome.Live.look`) draws from its theme's own
    tiles, as a bytearray of SLOTS flags, or None where it names none."""
    leaves = look[0]
    out = None
    for i, name in enumerate(_SLOT_LEAVES):
        v = leaves.get(name, _NONE)
        if v is None or v < 0 or v == _NONE:
            continue
        for b in range(SLOT_BITS):
            if v >> b & 1:
                n = i * SLOT_BITS + b
                if n < len(SLOTS):
                    if out is None:
                        out = bytearray(len(SLOTS))
                    out[n] = 1
    return out


def blank_sheet():
    """A theme's tiles with nothing painted: the pixel set's shape, its clear
    pixel 16 (so black is a colour)."""
    return IconSheet(PIXEL_COLS, PIXEL_ROWS, clear=16)


def pixel_sheet_of(src):
    """A theme's `icons` sheet bytes read in the pixel set's shape, or None
    where they will not read."""
    try:
        return IconSheet.from_hex(src.decode("ascii") if type(src) is not str else src,
                                  PIXEL_COLS, PIXEL_ROWS)
    except (ValueError, UnicodeError):
        return None


def pixel_image(kind, swap=None):
    """Pixel-set tile `kind`, its clear pixel keyed and its indices swapped
    by `swap` (16 bytes), or None. The first tile asked is read from its
    tile row alone (`_pixel_read`): a console's boot asks for Moy's (the
    engine's, `use_parts`) and draws no other, and the whole set's parse is
    the slowest step of an S3's boot. A second reads the whole set."""
    slot = slot_of(kind)
    if slot is None:
        return None
    key = (slot, swap)
    img = _IMAGES.get(key)
    if img is None:
        if not _PIXEL and not _IMAGES and slot != SLOT["redo"]:
            sheet = _pixel_read(slot // PIXEL_COLS)
            n = slot % PIXEL_COLS
        else:
            sheet = pixel_sheet()
            n = slot
        if sheet is None:
            return None
        base = sheet.tile_image(n, sheet.clear)
        if swap is not None:
            clear = sheet.clear
            pix = [p if p == clear else swap[p & 15] for p in base.pix]
            img = _SheetSprite(base.w, base.h, pix, clear)
        else:
            img = base
        _IMAGES[key] = img
    return img


def _font(name, when=0):
    fid = _FONTS.get(name)
    if fid and _ui_draw.font_info(fid) is not None:
        return fid
    src = _fontset.icon_file(name)
    fid = 0
    if src is not None:
        rc, got = _ui_draw.font_load(src, when)
        fid = got if rc == 0 and got is not None else 0
    _FONTS[name] = fid
    return fid


_PICK = {}                    # set -> {box: [ink font, size, fill font]}


def _pick(set_name, box, again=False):
    """[ink font id, size, fill font id] of the largest mask of `set_name` that
    `box` holds (the smallest where none does): ink 0 where the set has none,
    fill 0 where it has no fill layer at that size. `again`: a pick that
    found no mask looks again (the font slots may have been full then)."""
    by = _PICK.get(set_name)
    if by is None:
        by = _PICK[set_name] = {}
    got = by.get(box)
    if got is not None and (_ui_draw.font_info(got[0]) is not None if got[0]
                            else not again):
        return got
    got = [0, 0, 0]
    when = _ui_draw.FONT_CHANGED if again else 0
    for size in SIZES:
        if size > box and size != SIZES[-1]:
            continue
        fid = _font("%s-%d.fnt" % (set_name, size), when)
        if fid:
            got = [fid, size, _font("%s.fill-%d.fnt" % (set_name, size), when)]
            break
    by[box] = got
    return got


_INKED = {}                   # font id -> bytearray: 1 where the file draws the slot


def _drawn(fid, slot):
    """Whether mask file `fid` draws `slot`: a slot it lacks reads the blank
    record 0. Read once per file from its index."""
    got = _INKED.get(fid)
    if got is None:
        got = _INKED[fid] = _inked(fid)
    return got[slot]


def _inked(fid):
    out = bytearray(len(SLOTS))
    src = None
    for name in _FONTS:
        if _FONTS[name] == fid:
            src = _fontset.icon_file(name)
            break
    if src is not None and len(src) >= 16 + 256:
        for slot in range(len(SLOTS)):
            out[slot] = 1 if src[16 + FIRST + slot] else 0
    return out


def _fill_colour(set_name, slot):
    fills = _FILLS.get(set_name)
    if fills is None:
        fills = {}
        meta = _fontset.icon_file("set.json")
        if meta is not None:
            try:
                import json
                fills = json.loads(meta).get("fills", {}).get(set_name, {})
            except (ValueError, ImportError):
                fills = {}
        _FILLS[set_name] = fills
    v = fills.get(SLOTS[slot], FILL_DEFAULT)
    return _ui_draw._C.theme_rgb(0x1000000 | int(v[1:], 16))[2]


def draw(cv, kind, rect, ink, spec_, fill_index=None):
    """Draw icon `kind` of icon set `spec_` centred in `rect` (x, y, w, h) in
    colour index `ink`, a two-layer set's fill in `fill_index` (default: the
    set's fill colour for the slot, nearest MOY64). False where the set
    cannot draw it (no such slot, or an image that carries no set): the
    caller draws its own."""
    slot = slot_of(kind)
    if slot is None or spec_ is None:
        return False
    x, y, w, h = rect
    box = min(w, h)
    kind_, set_name, swap = spec_
    if SLOTS[slot] == "moy":
        return moy(cv, rect, spec_)
    if kind_ == "pixel":
        return _tile(cv, pixel_image(SLOTS[slot], swap), rect)
    if _mask_draw(cv, set_name, slot, x, y, w, h, box, ink, fill_index):
        return True
    return set_name != DEFAULT_SET and _mask_draw(cv, DEFAULT_SET, slot, x, y, w, h, box,
                                                  ink, fill_index)


def _tile(cv, img, rect):
    """Pixel tile `img` centred in `rect` at the largest whole scale it
    holds, as the engine draws Moy (`moy_ui_parts.c`'s `icon_d`); False
    where there is none."""
    if img is None:
        return False
    x, y, w, h = rect
    s = max(1, min(w, h) // 16)
    cv.spr(img, x + (w - 16 * s) // 2, y + (h - 16 * s) // 2, s)
    return True


def moy_image(spec_):
    """Moy's tile with icon set `spec_`, the one the engine draws wherever a
    part names Moy (the bar's system button, the pause card's title;
    `use_parts`): a pixel set's with its indices swapped, else the plain
    pixel set's; None where the image carries no pixel set."""
    return pixel_image("moy", spec_[2] if spec_ is not None and spec_[0] == "pixel" else None)


def moy(cv, rect, spec_):
    """Moy as the system button draws it with icon set `spec_`, centred in
    `rect` at the largest whole scale it holds; False where there is none."""
    return _tile(cv, moy_image(spec_), rect)


_SPANS = {}                   # (set, size, slot) -> (first column, width) of its ink


def ink_span(kind, w, h, spec_):
    """(first, last) column of icon `kind`'s ink, counted from the left of
    the `w` x `h` rect `draw` centres it in, from its mask's glyph record;
    None where the set draws it as pixel art or cannot draw it."""
    slot = slot_of(kind)
    if slot is None or spec_ is None:
        return None
    kind_, set_name, _swap = spec_
    if kind_ == "pixel" or SLOTS[slot] == "moy":
        return None
    box = min(w, h)
    for name in (set_name, DEFAULT_SET):
        fid, size, _ffid = _pick(name, box)
        if not fid or not _drawn(fid, slot):
            continue
        key = (name, size, slot)
        got = _SPANS.get(key)
        if got is None:
            src = _fontset.icon_file("%s-%d.fnt" % (name, size))
            got = (0, size)
            if src is not None and len(src) >= 16 + 256:
                rec = 16 + 256 + 8 * src[16 + FIRST + slot]
                if len(src) >= rec + 8 and src[rec + 3]:
                    got = (src[rec + 5], src[rec + 3])
            _SPANS[key] = got
        ox = (w - size) // 2 + got[0]
        return (ox, ox + got[1] - 1)
    return None


def _mask_draw(cv, name, slot, x, y, w, h, box, ink, fill_index):
    fid, size, ffid = _pick(name, box)
    if not fid or not _drawn(fid, slot):
        return False
    ox = x + (w - size) // 2
    oy = y + (h - size) // 2
    if ffid and _drawn(ffid, slot):
        c = fill_index if fill_index is not None else _fill_colour(name, slot)
        _ui_draw._C.icon_mask(cv, ffid, FIRST + slot, ox, oy, c)
    _ui_draw._C.icon_mask(cv, fid, FIRST + slot, ox, oy, ink)
    return True


_WEIGHTS = {}                 # set -> its line weight in 24ths, 0 where unmeasured
PLUS_SPAN = 14                # the `new` plus's arms in every set, in 24ths (5..19)
PIXEL_WEIGHT = 3              # a pixel set's plus: its 16 px art's 2 px stroke, in 24ths


def weight(spec_):
    """The line weight of smooth icon set `spec_` in its art's 24 units,
    measured off its largest `new` mask: the coverage across the plus's four
    arms, half way out, averaged. What draws the set's plus at a size no mask
    has (`plus`). None for a pixel set, no set, or a set no mask carries."""
    if spec_ is None or spec_[0] != "smooth":
        return None
    name = spec_[1]
    got = _WEIGHTS.get(name)
    if got is None:
        got = _WEIGHTS[name] = _measure(name) or (
            0 if name == DEFAULT_SET else _measure(DEFAULT_SET)) or 0
    return got or None


def _measure(name):
    slot = SLOT["new"]
    for size in SIZES:
        src = _fontset.icon_file("%s-%d.fnt" % (name, size))
        if src is None or len(src) < 16 + 256:
            continue
        k = src[16 + FIRST + slot]
        if not k:
            return None
        rec = 16 + 256 + 8 * k
        off = src[rec] | src[rec + 1] << 8 | src[rec + 2] << 16
        w, h, bpp = src[rec + 3], src[rec + 4], src[5]
        if w < 4 or h < 4:
            return None
        bit0 = (16 + 256 + 8 * src[9] + 3 * (src[10] | src[11] << 8) + off) * 8
        top = (1 << bpp) - 1

        def level(x, y):
            bit = bit0 + (y * w + x) * bpp
            return (src[bit >> 3] >> (8 - bpp - (bit & 7))) & top

        n = 0
        for x in (w // 4, w - 1 - w // 4):
            n += sum(level(x, y) for y in range(h))
        for y in (h // 4, h - 1 - h // 4):
            n += sum(level(x, y) for x in range(w))
        return n * 24 / (4 * top * size)
    return None


def plus(cv, rect, ink, spec_, stepped=False):
    """Icon set `spec_`'s `new` -- a plus in every set -- across `rect`'s
    shorter side at any size (the masks stop at 24 px): two strokes of the
    set's line weight (`weight`), their ends round as the set's art draws
    them; square under a pixel set or none. `stepped`: the theme's stepped
    corners."""
    x, y, w, h = rect
    s = min(w, h)
    wt = weight(spec_)
    if wt is None:
        wt, cap = PIXEL_WEIGHT, False
    else:
        cap = True
    t = max(1, int(s * wt / (PLUS_SPAN + wt) + 0.5))
    if (s - t) & 1:
        s -= 1
    r = t // 2 if cap else 0
    cx, cy = x + (w - s) // 2, y + (h - s) // 2
    cv.rrect(cx, cy + (s - t) // 2, s, t, r, ink, stepped=stepped)
    cv.rrect(cx + (s - t) // 2, cy, t, s, r, ink, stepped=stepped)


def use_parts(spec_):
    """Install `spec_`'s masks for the parts the C draws
    (`moy_ui.icons_use`): a smooth set's 16 and 24 px files, or none (a
    pixel set's or no set: the C draws its glyphs); and Moy's
    pixel tile, in every set (`moy_ui.moy_use`), so the engine's icons draw
    Moy where a part names it (the pause card's title)."""
    f16 = f24 = 0
    name = spec_[1] if spec_ is not None and spec_[0] == "smooth" else None
    if name is not None:
        for size in SIZES:              # every size the shell draws, with the look
            _pick(name, size, True)
        for n in (name, DEFAULT_SET):
            f16 = f16 or _pick(n, 16, True)[0]
            got = _pick(n, 24, True)
            f24 = f24 or (got[0] if got[1] == 24 else 0)
    _ui_draw._C.icons_use(f16, f24)
    # Moy, pixel art in every set: its tile, so `ui.icon("moy")` draws it
    img = moy_image(spec_)
    if img is None:
        _ui_draw._C.moy_use(None, 0)
    else:
        _ui_draw._C.moy_use(bytes(p & 255 for p in img.pix), img.transparent & 255)


def junior(cv, name, x, y, ink):
    """Editor Junior's picture `name` in colour index `ink`, its JUNIOR_PX
    square at (x, y); False where it is no picture of JUNIOR or the image
    carries none (the caller draws its own). A font the loader refuses
    (its slot freed under it: `ui_draw.font_reset`) is loaded again."""
    n = JUNIOR_AT.get(name)
    if n is None:
        return False
    fid = _JUNIOR[0]
    if fid < 0:
        fid = _JUNIOR[0] = _font(_JUNIOR_FILE, _ui_draw.FONT_OPENED)
    if not fid:
        return False
    try:
        _ui_draw._C.icon_mask(cv, fid, FIRST + n, x, y, ink)
    except ValueError:
        _FONTS.pop(_JUNIOR_FILE, None)
        fid = _JUNIOR[0] = _font(_JUNIOR_FILE, _ui_draw.FONT_OPENED)
        if not fid:
            return False
        _ui_draw._C.icon_mask(cv, fid, FIRST + n, x, y, ink)
    return True


def reset():
    """Free the loaded masks and forget them and the tiles: the masks are font
    rows of their own, beside the theme's, in the process's slots."""
    _ui_draw._C.icons_use(0, 0)
    for fid in _FONTS.values():
        if fid:
            _ui_draw.font_free(fid)
    _FONTS.clear()
    _JUNIOR[0] = -1
    _WEIGHTS.clear()
    _PICK.clear()
    _INKED.clear()
    _IMAGES.clear()
    del _PIXEL[:]
