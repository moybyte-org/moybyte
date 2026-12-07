"""`LayoutBase` -- the common head of every responsive `*Layout`, in ONE body.

Every responsive `*Layout` class in the shell (#39) starts from the same four
fields: `w`, `h`, `fs` (clamped to >= 1) and `cs`, plus the content rect
`cx, cy, cw, ch` -- the surface less the host's bars, wherever `place_bars`
put them -- and lays its surface out from them through formulas every canvas
runs, the T-Deck's 320x240 included. The same module answers the bars' own
rects (`bar_rects_of`) and every other surface's content rect (`content_of`), so
the bars and the surfaces under them cannot disagree about where they are.
(Until theming phase 3 step 4 the base also held `_base`, a predicate that sent
320x240 / font scale 1 down frozen constants; `tests/test_layout_base.py`
keeps it from coming back.) What the base deliberately does NOT own is
everything the subclasses diverge on immediately after -- the per-class
`font_w`/`cell`/`lh` cell metrics, and the panel-rect block that map/paint/
scene share (`px, py = 8 * fs ...`). Those stay per class: this base is a
head, not a geometry library.

`cs` is the CHROME scale (#203): `fs` sizes TEXT, `cs` sizes the things a
FINGER lands on, and `cs >= fs` with `cs == fs` as the default. On a desk it
is the chrome SIZE times the class's unit (`unit`), and the class's named
metrics (`metric`, `bar_rows`) stand in for the handheld's 18-row bar and
20-row lists. A board opts in
by declaring the physical size of its glass (`chrome.chrome_scale_floor`),
because "is a 16px icon big enough to tap" is a question only millimetres can
answer and only a board knows its own. The 3.5" Guition is the case that forced
it: 165 PPI put a bar icon at 2.5mm, and raising the FONT scale to compensate
was built, shipped and reverted the same day (#202, 2026-08-19).

**This module is a LEAF and has to stay one.** It imports nothing from the
runtime tree, because the obvious home -- beside `chrome.Layout` -- is not
importable by the classes that need it: `chrome.py` imports its geometry
constants FROM `bar_layer`/`settings_layer`/`code_layer`, so a base living
there is a cycle for exactly the editor surfaces that subclass it
(`docs/history/console_architecture_2026-08.md` §6).

The APP tier is a declared second vocabulary and is not here:
the calc/appearance/artwork heads speak
`(w, h, fs, windowed=)`.
"""

# The T-Deck's system canvas: every layout's default size.
BASE_W = 320
BASE_H = 240

# The host bar's rows at chrome scale 1 (16px icons, 1px above and below).
# `bar_layer._STATUS_H` is this number.
BAR_ROWS = 18

# The METRIC CLASSES (docs/history/look_2026-10.md step 9): the glass a shell lays
# out on, each with its named sizes in glass pixels at chrome size 1. The
# handheld's are the 320x240 numbers every formula in the tree was written
# at; the desk's are the 1024x600 and 1280x800 desk's (the 2026-10 look's
# DESIGN.md, "The sizes"): a 40-pixel bar, list rows 28, Places 34, window
# title strips 44, desk icon tiles 44 on a 74-row pitch, the first 18 under
# the bar. `clock` is the bar's clock cell, the widest "HH:MM" of the shipped
# themes' faces on the class, so the bar packs alike in every mode. `unit` is what every OTHER logical size of the chrome
# (an icon, a margin, a menu row) is multiplied by on that class: the desk
# draws the handheld's 16-pixel icons at 32. A board is a desk when its
# declared glass is at least DESK_MIN_IN across and, at its font scale, still
# holds the desk's smallest glass (`class_of`).
HANDHELD = "handheld"
DESK = "desk"
CLASSES = {
    HANDHELD: {"unit": 1, "bar": BAR_ROWS, "row": 20, "place": 34, "title": 18,
               "tile": 40, "tile_cell": 62, "clock": 35},
    DESK: {"unit": 2, "bar": 40, "row": 28, "place": 34, "title": 44,
           "tile": 44, "tile_cell": 74, "clock": 44},
}
DESK_MIN_IN = 5.0
# The smallest glass the desk is designed for, in glass pixels at font scale 1:
# DESIGN.md's "The sizes" draws it at 1024x600 and 1280x800, and under it the
# desk's panes run out of room (an 800x480 desk cut the Editor's pane labels).
# A glass whose width and height over the font scale fall under it lays out
# as a handheld: full-screen pages, no windows.
DESK_MIN_WH = (1024, 600)
# The font scales the shell draws at, and the smallest room it is designed
# for: the handheld's, the T-Deck's 320x240 (`font_scales`).
FONT_SCALES = (1, 2, 3)
HANDHELD_MIN_WH = (BASE_W, BASE_H)
# The bar heights a theme's look sets per class (`hhbar.h`, `bar.h`; the
# 2026-10 look's THEMES.md), in place of the class's `bar` (`place_bar_h`).
_bar_h = {}
# The render scales a desk theme may ask for (`render.scale`): 2 lays the
# desk out at its glass metrics on a half-size system surface the glass
# doubles (the 2026-10 look's GAPS 11).
RENDER_SCALES = (1, 2)
_class = HANDHELD
_render = 1
_desk_glass = [False]          # the glass is a desk's at font scale 1 (`desk_glass`)


# The glass a desk declares where the tier has none of its own (the browser's
# desk, the host simulator's): the Waveshare P4's, 7 inches across 1024x600
# (firmware/esp32_p4_wifi6_touch_lcd_7b/board.toml [panel]), the board whose
# arrangement they run. tests/test_web_look_parity.py holds it to the board's.
P4_GLASS_IN = 7.0
P4_GLASS_WH = (1024, 600)


def desk_diagonal_in(w, h):
    """The diagonal a `w` x `h` desk glass declares on a tier without glass of
    its own: the P4's, scaled to keep its pixel density, so the tap and text
    floors (`chrome.chrome_scale_floor`, `chrome.text_scale_floor`) measure the
    P4's millimetres at any window size. A fixed 7 inches would make a
    1920x1080 window a 315-ppi panel whose chrome the tap floor doubles.
    Exactly P4_GLASS_IN at P4_GLASS_WH."""
    pw, ph = P4_GLASS_WH
    return P4_GLASS_IN * ((w * w + h * h) / float(pw * pw + ph * ph)) ** 0.5


def desk_room(w, h, fs):
    """Whether `w` x `h` glass pixels at font scale `fs` hold the windowed
    desk: their room over the scale is at least DESK_MIN_WH."""
    return w // fs >= DESK_MIN_WH[0] and h // fs >= DESK_MIN_WH[1]


def class_of(diagonal_in, w=None, h=None, fs=1):
    """The metric class of a glass `diagonal_in` inches across (None: the
    handheld's, which is every tier that does not declare its glass) and,
    where given, `w` x `h` glass pixels at font scale `fs`: a desk's glass
    without the desk's room at `fs` (`desk_room`) is a handheld's."""
    if not diagonal_in or float(diagonal_in) < DESK_MIN_IN:
        return HANDHELD
    if w is not None and not desk_room(w, h, fs):
        return HANDHELD
    return DESK


def font_scales(w, h, render=1):
    """The font scales a glass of `w` x `h` pixels, drawn at `render`, offers:
    each whose room (the glass over the render scale and the font scale)
    still holds the handheld's smallest layout, HANDHELD_MIN_WH; 1 always."""
    return tuple(f for f in FONT_SCALES
                 if f == 1 or (w // (render * f) >= HANDHELD_MIN_WH[0]
                               and h // (render * f) >= HANDHELD_MIN_WH[1]))


def place_class(name, render=1):
    """Lay every surface out on class `name`'s metrics, its system surface
    1/`render` of the glass (a handheld renders at 1). The shell relayouts
    after it; nothing here does."""
    global _class, _render
    if name not in CLASSES:
        raise ValueError("metric class: " + str(name))
    _class = name
    _render = render if name == DESK and render in RENDER_SCALES else 1
    _CS[0] = 0


def place_bar_h(handheld=0, desk=0):
    """Lay the bars out `handheld` and `desk` rows thick on those classes (0:
    the class's own `bar`). True when that moved a height."""
    want = {}
    if handheld:
        want[HANDHELD] = int(handheld)
    if desk:
        want[DESK] = int(desk)
    if want == _bar_h:
        return False
    _bar_h.clear()
    _bar_h.update(want)
    return True


def sys_tile(thick):
    """The system button's tile (w, h) on a bar `thick` rows across, and the
    length its cell takes along the bar: the 2026-10 look's 36x34 on the
    desk's 40-row bar and 22x20 on the handheld's 28 (DESIGN.md, the sizes),
    in proportion on another."""
    if _class == DESK:
        h = thick * 34 // 40
        w = h * 36 // 34
        return w, h, w + 4
    h = thick * 20 // 28
    w = h * 22 // 20
    return w, h, w + 6


def metric_class():
    return _class


def place_desk_glass(desk):
    """Say whether the glass in force is a desk's at font scale 1: the
    console's, once, from its panel (`class_of`)."""
    _desk_glass[0] = bool(desk)


def desk_glass():
    """Whether the glass in force is a desk's at font scale 1, so a text
    size that lays it out as a handheld has a smaller one that is the desk."""
    return _desk_glass[0]


def render_scale():
    """Glass pixels per system-surface pixel: 2 under a `render.scale: 2`
    desk theme, else 1."""
    return _render


def unit():
    """What a logical chrome size is multiplied by on the class in force, in
    system-surface pixels: the desk's 2 halves on a doubled surface."""
    return CLASSES[_class]["unit"] // _render


# The chrome scale in force (the console's, at every relayout); 0 until one is.
_CS = [0]


def set_scale(cs):
    """Make `cs`, the console's effective chrome scale, the one `scale` answers."""
    _CS[0] = int(cs)


def scale(fs=1):
    """The integer a UI spacing given at 1x is multiplied by: the chrome scale
    in force, which is the desk's unit at chrome size 1 and a handheld's font
    scale but under a tap floor; before a console has set one, the class's
    unit on a desk and `fs` on a handheld."""
    return max(int(fs), _CS[0] or (unit() if _class == DESK else 1))


def chrome_size(cs):
    """The chrome SIZE (Appearance's CHROME SIZE, 1 or 2) an effective chrome
    scale `cs` stands for on the class in force: `cs` over the unit, rounded
    up."""
    u = unit()
    return max(1, (int(cs) + u - 1) // u)


def metric(name, s=1):
    """Class metric `name` (a key of CLASSES but "unit") in system-surface
    pixels, for a caller whose handheld formula multiplied it by `s` (the
    chrome scale for the bar, the font scale for an app's rows and the
    title strip). The handheld's is that product, unchanged; the desk's
    grows with `s` over the unit (`chrome_size`), on the surface's own
    pixels."""
    m = CLASSES[_class][name]
    if name == "bar":
        m = _bar_h.get(_class, m)
    if _class == HANDHELD:
        return m * int(s)
    return m * chrome_size(s) // _render


def bar_rows(cs):
    """The thickness of a BAR_ROWS-row bar at effective chrome scale `cs`:
    what every bar size is in proportion to (`bar_rects_of`'s `rows`)."""
    return metric("bar", cs)


# The bars in force on every surface that has them (bars are global,
# docs/theme_and_shell_2026-11.md §8.5): the theme layout as `shell_layout.resolve`
# left it, each (edge, size, left, center, right, texts) with `size` in
# logical rows. `place_bars` is the one writer.
DEFAULT_BARS = (("top", BAR_ROWS, ("zone",), ("chips",),
                 ("clock", "close", "menu", "wifi", "battery"), ()),)
# A window's toolbar band: the default bar at the window's own top, whatever
# the layout -- the bar layer draws its zone alone there.
BAND = DEFAULT_BARS
_bars = DEFAULT_BARS
_band = False
_foot = 0
_pane = False
_keys = 0


def bars():
    """The bars a surface laid out now takes: none for a desk Editor's pane
    (`in_pane`), a window's band while its layouts build (`in_window`), else
    the bars in force."""
    if _pane:
        return ()
    return BAND if _band else _bars


def bars_in_force():
    return _bars


def bar_edge():
    """The first bar's edge."""
    return _bars[0][0]


def place_bars(new):
    """Put the host's bars on every surface. The shell relayouts after it
    (`Workstation.place_bars`); nothing here does."""
    global _bars
    for bar in new:
        if bar[0] not in ("top", "bottom", "left", "right"):
            raise ValueError("bar edge: " + str(bar[0]))
    _bars = tuple(new)


def place_bar(edge):
    """Today's one bar, moved to `edge`."""
    place_bars(((edge,) + DEFAULT_BARS[0][1:],))


def in_window(on, foot=0):
    """While a window's layouts build, the surface is a window buffer and
    takes the band (`WindowedWM._make_ctx`); `foot` is the rows under it
    that the window's rounded frame draws in its ground (`window_foot`)."""
    global _band, _foot
    _band = bool(on)
    _foot = max(0, int(foot)) if on else 0


def in_pane(on):
    """While an Editor tab's layout builds for a pane of the desk Editor
    (`runtime/editors/editor_desk.py`), the surface is the pane and takes no bar."""
    global _pane
    _pane = bool(on)


def pane():
    """Whether the surface laid out now is a desk Editor's pane."""
    return _pane


def dock_keys(h):
    """The on-screen keyboard docked at the glass's foot, `h` pixels tall (0:
    none; runtime/shell/console_osk.py): a surface under the bars lays out
    above it (`content_of`), a window's content and a pane as they were. The
    shell relayouts after it; nothing here does."""
    global _keys
    _keys = max(0, int(h))


def docked_keys():
    """The height `dock_keys` gave the on-screen keyboard, 0 for none."""
    return _keys


def window_foot():
    """The rows under the surface being laid out that its window's frame
    draws in the window's ground (its rounded bottom corners take them),
    0 outside a window: a bottom inset counts them, so its content stands
    as far from the frame's bottom as from its sides."""
    return _foot


def bar_rects_of(w, h, rows, of=None):
    """Each bar of `of` (default: `bars()`) on a `w` x `h` surface, as
    (x, y, w, h), in the list's order. `rows` is a BAR_ROWS-row bar's
    height at the surface's chrome scale, so a bar `size` rows thick is
    `size * rows // BAR_ROWS`. Top and bottom bars span the surface; left
    and right bars the rows between them."""
    if of is None:
        of = bars()
    top = bottom = 0
    for bar in of:
        if bar[0] == "top":
            top = bar[1] * rows // BAR_ROWS
        elif bar[0] == "bottom":
            bottom = bar[1] * rows // BAR_ROWS
    out = []
    for bar in of:
        t = bar[1] * rows // BAR_ROWS
        e = bar[0]
        if e == "top":
            out.append((0, 0, w, t))
        elif e == "bottom":
            out.append((0, h - t, w, t))
        elif e == "left":
            out.append((0, top, t, h - top - bottom))
        else:
            out.append((w - t, top, t, h - top - bottom))
    return tuple(out)


def content_of(w, h, rows, of=None):
    """`content_rect()` of a `w` x `h` surface under the bars (`of`,
    default `bars()`), each sized off `rows` as `bar_rects_of` says: the
    part the host neither paints over nor swallows taps in, `(x, y, w, h)`.
    `rows` 0 is a surface with no bar (a window's content)."""
    if rows <= 0:
        return (0, 0, w, h)
    if of is None:
        of = bars()
    x0 = y0 = 0
    x1 = w
    y1 = h
    for bar in of:
        t = bar[1] * rows // BAR_ROWS
        e = bar[0]
        if e == "top":
            y0 = t
        elif e == "bottom":
            y1 = h - t
        elif e == "left":
            x0 = t
        else:
            x1 = w - t
    if _keys and not _band and not _pane:
        y1 = min(y1, max(y0, h - _keys))
    return (x0, y0, x1 - x0, y1 - y0)


def ground_round(cv, rect, col):
    """`cv` outside its content `rect` filled with `col`: the bars' band,
    which the frame draws its bars over, shows the surface's ground where
    no bar draws."""
    x, y, w, h = rect
    if y > 0:
        cv.rect(0, 0, cv.w, y, col)
    if y + h < cv.h:
        cv.rect(0, y + h, cv.w, cv.h - y - h, col)
    if x > 0:
        cv.rect(0, y, x, h, col)
    if x + w < cv.w:
        cv.rect(x + w, y, cv.w - x - w, h, col)


class LayoutBase:
    """The common `__init__` head. Constructed at init and relayout only,
    never per frame."""

    def __init__(self, w=BASE_W, h=BASE_H, font_scale=1, chrome_scale=None):
        self.w = int(w)
        self.h = int(h)
        self.fs = max(1, int(font_scale))
        self.cs = max(self.fs, int(chrome_scale)) if chrome_scale else self.fs
        # The content rect under the host's bars, at the chrome scale they
        # take: what every subclass lays its surface out in.
        self.cx, self.cy, self.cw, self.ch = content_of(
            self.w, self.h, bar_rows(self.cs))
