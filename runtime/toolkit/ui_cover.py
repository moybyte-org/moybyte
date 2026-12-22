# Map (grep -n a name to jump there):
#   initial_block                     a coverless cart's (block, ink) colours
#   initial_cover                     a coverless cart's picture: its title's letter on its block
#   initial_parts                     the block and the letter's rects initial_cover draws, kept
"""The generated cover of a cart with no cover: its title's first letter
(petme128) on a colour block that stays the cart's, drawn as a cover's
picture of INITIAL_SIDE would be at any card size.

A leaf (its one import is array); ui_draw re-exports the public names.
MicroPython-safe.
"""

from array import array


# A coverless cart's cover (`initial_cover`): (block, ink) pairs of MOY64
# indices, the colours a cart's own cover draws in, each ink at 3:1 or more
# on its block: yellow, red, blue, green, pink, orange, dark purple, dark
# green, indigo, dark blue.
INITIAL_BLOCKS = ((10, 1), (8, 7), (12, 1), (11, 1), (14, 1), (9, 1), (2, 7), (3, 7),
                  (13, 7), (1, 15))


def initial_block(title):
    """The (block, ink) pair of `title`'s generated cover: the same for the
    same title on every tier and every run (no `hash`, which is salted)."""
    n = 0
    for ch in str(title or ""):
        n = (n * 31 + ord(ch)) & 0xffff
    return INITIAL_BLOCKS[n % len(INITIAL_BLOCKS)]


# The generated cover is a picture of a cover's side (SPEC.md 3.6's 128),
# drawn into any card as a cover is (`cv.cover`): its letter's pixels are
# INITIAL_UNIT of that side each -- a sixteenth, so the letter is whole
# pixels at every clean card side (`home_grid._clean_side`) and no
# taller than half the block.
INITIAL_SIDE = 128
INITIAL_UNIT = 8
_initial_runs = {}       # letter -> its ink as rects on the INITIAL_SIDE picture


def _initial_rects(cv, letter):
    """`letter`'s ink as (x0, y0, x1, y1) rects on the INITIAL_SIDE picture,
    the columns' vertical runs (a run the column before ended the same way
    widened by one): centred on the letter's own ink, not on its cell. Kept
    per letter; () where the font has no ink for it."""
    got = _initial_runs.get(letter)
    return got if got is not None else _initial_made(cv, letter)


def _initial_made(cv, letter):
    """`_initial_rects` for a letter not made yet (its comprehension's
    cell is made on every call of the function that holds it)."""
    cols = cv.glyph_cols(letter)
    lit = [c for c in range(8) if cols and cols[c]]
    out = []
    if lit:
        rows = 0
        for b in cols:
            rows |= b
        r0 = 0
        while not rows >> r0 & 1:
            r0 += 1
        r1 = 7
        while not rows >> r1 & 1:
            r1 -= 1
        u = INITIAL_UNIT
        ox = (INITIAL_SIDE - (lit[-1] - lit[0] + 1) * u) // 2 - lit[0] * u
        oy = (INITIAL_SIDE - (r1 - r0 + 1) * u) // 2 - r0 * u
        open_ = {}                        # (y0, y1) -> the rect ending at this column
        for c in lit:
            x0 = ox + c * u
            j = 0
            while j < 8:
                if not cols[c] >> j & 1:
                    j += 1
                    continue
                k = j
                while k < 8 and cols[c] >> k & 1:
                    k += 1
                y0, y1 = oy + j * u, oy + k * u
                prev = open_.get((y0, y1))
                if prev is not None and out[prev][2] == x0:
                    out[prev] = (out[prev][0], y0, x0 + u, y1)
                else:
                    open_[(y0, y1)] = len(out)
                    out.append((x0, y0, x0 + u, y1))
                j = k
    got = _initial_runs[letter] = tuple(out)
    return got


def _cover_edge(a, f):
    """The first of a card's columns (or rows) that a cover drawn into it
    samples at or past the picture's column `a`, at the 16.16 step `f`:
    `cv.cover` reads column (i * f + f / 2) >> 16 for card column i."""
    e = ((a << 16) - (f >> 1) + f - 1) // f
    return e if e > 0 else 0


_initial_of = {}          # title -> [block, ink, its letter or None, the card size
                          # its rects were last put at, those rects, how many]
_initial_quads = {}       # (letter, w, h) -> the letter's rects in a w x h card (initial_parts')


def initial_cover(cv, rect, r, title, stepped=False):
    """A cart with no cover's picture over `rect` (corners `r`): its title's
    first letter on a colour block that stays the cart's (`initial_block`),
    a pixel letter (petme128) drawn as a cover of INITIAL_SIDE scaled to
    `rect` would be -- each letter pixel the card columns and rows
    `cv.cover` samples it at -- so it keeps its proportion to its card at
    every size a carousel's motion passes through, as a cover's art does.
    The letter's rects are kept per title, put again in place when the
    card's size moves, and fill in one call: a draw allocates nothing once
    the title has been drawn. `rect` is read by index: its first four
    words."""
    x = rect[0]
    y = rect[1]
    w = rect[2]
    h = rect[3]
    got = _initial_got(title)
    ink = got[1]
    cv.rrect(x, y, w, h, r, got[0], stepped=stepped)
    letter = got[2]
    if letter is None or w <= 0 or h <= 0:
        return
    wh = w * 65536 + h
    if got[3] != wh:
        rects = _initial_rects(cv, letter)
        q = got[4]
        if q is None:
            q = got[4] = array("h", bytes(10 * len(rects)))
        got[5] = _put_quads(q, rects, w, h, ink)
        got[3] = wh
    if got[5]:
        cv.fill_rects(got[4], got[5], x, y, ink)


def forget(titles):
    """The kept entries of `titles` let go (carts that left the shelf): kept,
    each would outlive its cart wherever the gc heap stood when it was
    first drawn."""
    for t in titles:
        _initial_of.pop(t, None)


def _initial_got(title):
    """`title`'s kept entry (`_initial_of`)."""
    got = _initial_of.get(title)
    if got is None:
        s = str(title or "").strip()
        block, ink = initial_block(title)
        got = [block, ink, s[0].upper() if s else None, -1, None, 0]
        if len(_initial_of) >= 64:
            _initial_of.clear()
        _initial_of[title] = got
    return got


def _put_quads(q, rects, w, h, ink):
    """The letter's `rects` on the INITIAL_SIDE picture as (x, y, w, h, ink)
    quads in a w x h card, written into `q` from its start: how many (a
    rect no card column or row samples is left out)."""
    fx = (INITIAL_SIDE << 16) // w
    fy = (INITIAL_SIDE << 16) // h
    n = 0
    for x0, y0, x1, y1 in rects:
        a = _cover_edge(x0, fx)
        b = _cover_edge(y0, fy)
        cw = _cover_edge(x1, fx) - a
        ch = _cover_edge(y1, fy) - b
        if cw > 0 and ch > 0:
            j = 5 * n
            q[j] = a
            q[j + 1] = b
            q[j + 2] = cw
            q[j + 3] = ch
            q[j + 4] = ink
            n += 1
    return n


def initial_parts(cv, title, w, h):
    """(block, the letter's rects or None) of the title tile `initial_cover`
    draws over a w x h card: its colour block's rounded rect, and the rects
    (x, y, w, h, ink) its letter fills over it, kept: an array of its own
    for each size, which the caller may keep."""
    got = _initial_got(title)
    letter = got[2]
    if letter is None or w <= 0 or h <= 0:
        return got[0], None
    key = (letter, w, h)
    q = _initial_quads.get(key)
    if q is None:
        rects = _initial_rects(cv, letter)
        q = array("h", bytes(10 * len(rects)))
        n = _put_quads(q, rects, w, h, got[1])
        if n < len(rects):
            q = q[:5 * n]
        if len(_initial_quads) >= 64:
            _initial_quads.clear()
        _initial_quads[key] = q
    return got[0], q or None
