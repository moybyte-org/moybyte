# Map (grep -n a name to jump there):
#   is_light                          the theme's tool-surface presentation class
#   wrap_words                        the text path's wrap (C); wrap_px, print_fit, text_width beside it
#   font                              the font each role's text draws in (C); use_font, cart_text beside it
#   -- interaction state              widget_state
#   -- the style                      metrics, state_colors (C)
#   -- the theme's shape              use_shape, paint (C)
#   -- window frames                  frame, frame_band (C)
#   -- depth                          use_depth, depth, frame_geom, frame_rows, frame_under, frame_under_fill, frame_under_onto, cast (C)
#   -- glyphs                         glyph, glyph_id (C); s, the string table (C)
#   -- widgets                        button, chip
#   -- button kinds                   use_buttons, button_unreadable, begin_frame, primary_warnings
#   -- list rows and grid cells       row, cell
#   -- the classic game-canvas button family  game_btn, mini_btn, toolbar
#   ui_frame                          a host begins a frame of drawing into an app's context
#   text_words                        a text view's syntax words (C); text_tones, its code tones
#   -- the halves re-exported         ui_scroll's ScrollRegion, ui_host's AppHost and Hold, ui_cover's covers, ui_font's print font
"""The toolkit's engine layer: the rect-taking widgets the shell draws with.

An app draws with the UI tree (native/moy_uitree, docs/app_api_v1.md §3); this
module is what the shell's surfaces and the chrome draw with: the rect-taking
widgets -- buttons, rows, cells, tab rows, status rows, panels -- the marks
(`focus`, `current`), the theme's shape, depth and fonts, and `ui_frame`, which
a host calls to begin a frame of drawing into an app's context. The one scroll
model is `ui_scroll`'s, an app's host side `ui_host`'s and a coverless cart's
cover `ui_cover`'s; this module re-exports their names.
Design rules (deliberate, argued in the redesign thread):

  * IMMEDIATE MODE, and the bodies are C: each widget is one call into
    native/moy_ui (docs/history/kernel_toolkit_2026-10.md), which draws into the
    canvas's CANVAS row through the kernels the canvas verbs end in -- so it
    renders identically on the host, every board and the browser. No retained tree, no per-frame
    allocation beyond small tuples. tests/ui_twin.py keeps the Python bodies
    as the oracle.
  * Widgets take RECTS; the per-surface Layout classes own reflow.
  * Colors come from the semantic theme tokens (chrome.theme_colors -- surface/ink/
    focus/value/danger/...), so restyling an app means routing it
    through this module, not hunting literals. A button names its KIND
    (normal, primary, tonal, danger, toggle) and the theme styles the kind
    (`use_buttons`).
  * STYLE IS DATA, not code. Every per-state colour and every number a draw
    used to hardcode -- pads, edge weights, strip heights, icon boxes, label
    alignment -- is native/moy_ui/style.json, resolved by native/moy_ui's C
    against the theme (the style section below is its face, and caches what
    it answers so a widget pays one identity compare and two dict gets and
    allocates nothing). What a theme changes beyond colours -- surfaces, a
    frame style, metrics, text effects -- is its shape (`use_shape`). Four
    frozen quirks stayed code; style.json's "quirks" records them.
  * Geometry functions are PURE and separate from the draw functions, so a
    surface's tap handler hit-tests the exact rects the draw used (the
    `action_rects` pattern, generalized) -- a cached bar strip can draw once
    while taps keep resolving.
  * SIX STATES resolve in ONE place with the precedence
    `disabled > pressed > hot > on > hover > rest`: `on`/`hot`/`disabled` are
    caller ARGUMENTS (they are meaning -- only the surface knows them), while
    `hover`/`pressed` arrive as a widget's `state` argument (they are
    interaction). `rest` is byte-identical to what the goldens already know:
    every state cue is a delta painted ON the rest look, resolved through the
    theme's own semantic roles, never a new literal.

Min-size convention: a ui tree app declares `ui.app(min=(w, h))`, and a
window-content layout may expose `MIN_W` / `MIN_H` constants; app
registration adopts them and the windowed WM clamps resizes to the
registered floor.

MicroPython-safe: tuples/lists/dicts, no f-strings, and no imports from the
shell/surface graph. Glyph drawing is injected by callers that want it, keeping
this toolkit a leaf that chrome and every surface can safely import: its
imports are moy_ui, the C this module is the face of, moy_mem, and its own
three halves (ui_scroll, ui_host, ui_cover), at its foot.
"""

from array import array

import moy_mem as _mem
import moy_ui as _C

_BLACK = 0
_WHITE = 7          # MOY64 cream


def _fs(cv):
    fs = getattr(cv, "font_scale", 1)
    return fs if fs >= 1 else 1


def is_light(th):
    """The theme's explicit tool-surface presentation class. Color indices are
    not luminance: a future light theme may use navy/brown ink rather than index
    0, so surfaces must not infer this branch from one palette value."""
    return bool(th.get("surface_light", False))


def wrap_words(text, maxc):
    """Greedy word-wrap of `text` into lines of at most `maxc` BYTES, words
    joined by single spaces (an over-long single word gets its own line,
    truncated at a codepoint). The one wrap: native/moy_gfx/moy_text.h."""
    if type(text) is not str:
        text = str(text)
    return _C.wrap(text, maxc)


def wrap_px(text, maxw, scale=1):
    """`wrap_words` by pixels: lines that draw in at most `maxw` pixels at
    `scale` through a canvas's `print` (the print font, `print_font`)."""
    if type(text) is not str:
        text = str(text)
    return _C.wrap(text, max(1, maxw // max(1, scale)), _C.print_font())


MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")
_MDAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
_DOW = (0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4)


def weekday(y, m, d):
    """0 for Monday .. 6 for Sunday (Sakamoto's rule: no datetime on a board)."""
    if m < 3:
        y -= 1
    return (y + y // 4 - y // 100 + y // 400 + _DOW[m - 1] + d + 6) % 7


def month_days(y, m):
    """The days month `m` of year `y` has."""
    if m == 2 and y % 4 == 0 and (y % 100 != 0 or y % 400 == 0):
        return 29
    return _MDAYS[m - 1]


def month_h(year, mon, fs=1, desk=False):
    """The height a month's calendar (moy_ui_api_month) takes at font scale
    `fs` in the desk's class or the handheld's."""
    return _C.month_h((weekday(year, mon, 1) + month_days(year, mon) + 6) // 7, fs,
                      1 if desk else 0)


def print_fit(s, maxw, scale=1):
    """The longest prefix of `s` that draws in at most `maxw` pixels at
    `scale` through a canvas's `print`, cut at a codepoint."""
    if type(s) is not str:
        s = str(s)
    if _C.text_width(s, scale, _C.print_font()) <= maxw:
        return s
    n = len(s)
    while n > 0 and _C.text_width(s[:n], scale, _C.print_font()) > maxw:
        n -= 1
    return s[:n]


def text_width(s, scale=1, role=None):
    """The pixels `s` draws at `scale`, the sum of its UTF-8 bytes' advances:
    in `role`'s font (`font`), or petme128's 8px cell with no role."""
    if type(s) is not str:
        s = str(s)
    if role is None:
        return _C.text_width(s, scale)
    return _C.text_width(s, scale, _C.font(role)[0])


_FACES = {"ui": 0, "title": 1, "mono": 2, "caption": 3, "result": 6, "display": 15}    # moy_ui.h's MOY_UI_FONT_*


def text_room(text, face, scale, w, fs):
    """`(w, h)`: the room `text` takes as a label in `face` at `scale`, its
    words wrapped in `w` where that is over 0, all in pixels of `fs` each,
    under which no text is drawn (`ui.text_size` in a page's build)."""
    if face not in _FACES:
        raise ValueError("a face is ui, title, mono, caption, result or display")
    got = _C.api_text_room(str(text), _FACES[face], max(scale, fs), w * fs)
    return -(-got[0] // fs), -(-got[1] // fs)


_HERO = [0]


def font(role="ui"):
    """(font, w, line, ascent): the font the toolkit's `role` text draws in
    (docs/theme_and_shell_2026-11.md §3.7; roles `ui`, `title`, `mono`, `caption`),
    its glyph box's width, its line advance and its baseline, unscaled.
    Petme128's, (0, 8, 8, 7), until a font is installed for the role.
    `hero` is the handheld home's title face where one is installed
    (`use_hero`), else the `title` role's."""
    if role == "hero":
        info = _C.font_info(_HERO[0]) if _HERO[0] else None
        if info is None:
            return _C.font("title")
        return (_HERO[0], info[0], info[2], info[3])
    return _C.font(role)


def font_v2(fid):
    """Whether loaded font `fid` is a version 2 face (native/moy_gfx/moy_text.h:
    anti-aliased, its line holding its leading); petme128 (0) and a version
    1 font are not."""
    info = _C.font_info(fid) if fid else None
    return info is not None and info[4] == 0


def use_hero(fid):
    """Draw the handheld home's title in font `fid` (a `font_load` id; 0:
    the `title` role's), a face of the look's type (`fontset.ROLES`): the
    toolkit's `hero` role, a carousel's title (`ui.cards(look="carousel")`)."""
    _HERO[0] = fid
    _C.use_font("hero", fid)


def use_font(role, fid):
    """Draw the toolkit's `role` text in font `fid` (a `font_load` id, 0 for
    petme128). False, installing nothing, for a font that is not loaded. A
    layout reads the metrics when it is built, so one built before keeps
    the old font's."""
    return _C.use_font(role, fid)


def print_cut(s, maxw, scale=1):
    """`print_fit`, never empty for a non-empty `s`: a box too narrow for one
    character still shows the first."""
    if type(s) is not str:
        s = str(s)
    got = print_fit(s, maxw, scale)
    return got if got or not s else s[:1]


def print_dots(s, maxw, scale=1):
    """`print_cut`, and a cut one ends in dots with a letter's air after them; one with
    no room for three letters is left out."""
    if _C.text_width(s, scale, _C.print_font()) <= maxw:
        return s
    got = print_cut(s, maxw - _C.text_width("...", scale, _C.print_font()) - 6 * scale, scale).rstrip(" \u00b7-")
    return got + "..." if len(got) > 2 else ""


CART_OFF, CART_ON, CART_APP = 0, 1, 2      # moy_ui.h's MOY_UI_CART_*


def cart_text(on):
    """The app-cart boundary (docs/theme_and_shell_2026-11.md §3.7): on while a
    cart's code runs, so its `print` and its `ui` draw in petme128 whatever
    the theme names; off puts the shell's fonts back. `on` is a mode:
    CART_OFF (False), CART_ON (True), or CART_APP, a responsive app's, whose
    `print` stays inside while its `ui` verbs draw in the shell's look.
    Answers the mode it replaced."""
    return _C.cart_text(on)


def font_file(name):
    """A seed theme package's file by name -- a font, or font X.fnt's licence
    text X.txt -- as bytes, or None."""
    return _C.font_file(name)


def theme_fonts(name):
    """((role, file), ...): theme `name`'s font files, role by role along
    its `inherits`."""
    return _C.theme_fonts(name)


def theme_sheets(name):
    """(sprites, icons): theme `name`'s sheet files (docs/theme_and_shell_2026-11.md
    §3.6) along its `inherits`, None where none names one."""
    return _C.theme_sheets(name)


def sheet_check(src, rows):
    """(rc, rows): sheet bytes `src` read as the loader reads a sheet of at
    most `rows` rows (the cart sheet's hex format, strictly)."""
    return _C.sheet_check(src, rows)


def sheet_load(src):
    """rc: load the role sheet the sprite parts draw from (0, or the
    loader's refusal, which leaves none)."""
    return _C.sheet_load(src)


def sheet_clear():
    """No role sheet: every part draws its surface."""
    _C.sheet_clear()


def skin_set(sheet, cells, key=0):
    """A game's skin (`player_tree.GameTree.skin`, moy_ui.h's
    moy_ui_skin_set): the 9-slices its pages' panel, button, focused button
    and item cell draw from on `sheet` (a cart's sprite sheet: `pix`, `w`,
    `h`), `cells` their places on it (`skin_cells`), `key` the sheet's
    transparent index; None `sheet`: no skin. Whether one is set. A paint
    sets it and lets it go, so it makes nothing."""
    if sheet is None:
        _C.skin_set(None, 0, 0, None, 0)
        return False
    return _C.skin_set(sheet.pix, sheet.w, sheet.h, cells, key) == 0


def skin_cells(tiles):
    """`skin_set`'s cells of four 3x3 blocks named by their top-left tile
    (None: none; none at all: the sheet alone, which an item grid draws
    from): each block's x and y on the sheet, an array('h')."""
    at = array("h", [-1] * 8)
    for i in range(4):
        t = tiles[i]
        if t is not None:
            at[2 * i] = (t % 16) * 8
            at[2 * i + 1] = (t // 16) * 8
    return at


def sheet_caps():
    """(width, sprite rows, icon rows, sprite bytes, icon bytes): a sheet's
    caps."""
    return _C.sheet_caps()


def theme_layout(name):
    """(refused, bars): theme `name`'s layout along its `inherits`, as the
    loader checked it (docs/theme_and_shell_2026-11.md §8.3); refused when the
    default's stands in. A bar is (edge, size, left, center, right, texts)."""
    return _C.theme_layout(name)


def theme_home(name):
    """The home's arrangement in theme `name`'s layout (docs/theme_and_shell_2026-11.md
    §8.10): "carousel" (the default), "grid" or "icons"."""
    return _C.theme_home(name)


def theme_install(src):
    """(rc, notes): install theme.json bytes `src` as the one package beside
    the seeds, replacing the last; a refusal leaves it as it was."""
    return _C.theme_install(src)


def theme_installed():
    """The installed theme package's name (the one beside the seeds), or None."""
    return _C.theme_installed()


def theme_uninstall():
    """Drop the installed theme package: only the seeds remain."""
    _C.theme_uninstall()


def theme_resolve(src):
    """The loader's answer for theme.json bytes `src`, installing nothing:
    (rc, notes, name, dark, light, fonts, layout, sheets)."""
    return _C.theme_resolve(src)


def theme_custom(source, accent, tint):
    """(rc, bytes): `custom`'s theme.json derived from `source` (a seed's
    name or a stored package's bytes), `accent` (an accent's A or a
    preset's dark value, None for the source's own) and `tint` (a tint's name, None for none);
    docs/theme_and_shell_2026-11.md §3.10."""
    return _C.theme_custom(source, accent, tint)


def theme_accents():
    """((name, A, deep), ...): the sixteen accents, style.json's."""
    return _C.theme_accents()


def theme_presets():
    """((name, dark, light), ...): the accent presets, style.json's, each
    picked by its dark value (docs/history/look_2026-10.md step 27)."""
    return _C.theme_presets()


def theme_tints():
    """((name, ramp), ...): the eight tints, style.json's."""
    return _C.theme_tints()


FONT_CHANGED = 1        # moy_text.h's moy_font_when_t
FONT_OPENED = 2


def font_load(src, when=0, name=None):
    """(rc, font): load a font file's bytes into a row of its own
    (native/moy_gfx/moy_text.h); font is None when refused. `when`: 0 at the
    start, FONT_CHANGED for a look, a text size or a pointer put on,
    FONT_OPENED at the first opening of the app that draws it; a font loaded
    in the session as the start's is a mistake a host build stops at. `name`, a
    face of the font set's file, has a large group draw it from its family's
    outline (moy_font_named)."""
    return _C.font_load(src, when, name)


def font_info(fid):
    """(w, h, line, ascent, first, count) of a loaded font, or None."""
    return _C.font_info(fid)


def font_reset():
    """Free every loaded font: the loader's slots outlive a VM."""
    _C.font_reset()


def font_free(fid):
    """Free a loaded font's row; False for an id that names none."""
    return _C.font_free(fid)


# --- interaction state: the six-state model -----------------------------------
#
# One vocabulary, one precedence, one resolution point. The names are module
# CONSTANTS so a comparison costs no allocation and a typo raises AttributeError
# instead of silently comparing false forever.

REST = "rest"
HOVER = "hover"
ON = "on"
HOT = "hot"
PRESSED = "pressed"
DISABLED = "disabled"

# Precedence, strongest first. `disabled` wins over everything (a widget that
# cannot be used must never look armed, however the cursor is sitting on it);
# `pressed` beats the semantics because on a TOUCH tier it is the only feedback
# a finger ever gets; `hover` is the weakest and loses to every semantic state,
# so a selected row does not flicker under a passing cursor.
STATES = (DISABLED, PRESSED, HOT, ON, HOVER, REST)


def widget_state(on=False, hot=False, disabled=False, interact=None):
    """Resolve the six states to one, per STATES's precedence.

    `on`/`hot`/`disabled` are the CALLER's semantics (a toggle, an armed
    destructive action, an unusable verb); `interact` is the widget's
    `state` argument -- HOVER, PRESSED or None.
    """
    if disabled:
        return DISABLED
    if interact == PRESSED:
        return PRESSED
    if hot:
        return HOT
    if on:
        return ON
    if interact == HOVER:
        return HOVER
    return REST


# --- the style: data in native/moy_ui, resolved in C ---------------------------
#
# The look and the numbers are DATA: native/moy_ui/style.json, generated into
# the C tables native/moy_ui resolves (docs/history/kernel_toolkit_2026-10.md §2). A
# kind's (field, ink, edge) in each state is a chain of token specs resolved
# against the theme's token row. Nothing in this module holds a colour or a
# pad.
#
# What stays here is the FACE: `state_colors` hands back a shared tuple from a
# cache keyed on the theme dict's identity, the kind and the state, so a widget
# draw allocates nothing and crosses into C only on the first draw of a kind
# under a theme. A theme dict is packed into
# one of the C side's four looks the first time it is seen; the ring keeps the
# four most recent, because several surfaces pass `self.theme or {}` and an
# EMPTY DICT IS A FRESH OBJECT every call, which must not evict the live theme.

# Label alignment (a paint choice, never a geometry one).
ALIGN_LEFT = 0
ALIGN_CENTER = 1
ALIGN_RIGHT = 2

# The console's one long press: a press held this long without travel opens
# what is under it (the home's card verbs, the Music editor's slot menu), in
# frame milliseconds.
LONG_PRESS_MS = 500
# The console's double click: a second press this soon after the first, in
# milliseconds.
DOUBLE_MS = 400

# --- metric slots -------------------------------------------------------------
# One tuple per kind (`metrics(kind)`); the constants are its indices, and
# style.json names the slots in this order. Numbers are in UNSCALED units and
# the `* fs` stays in the draw, except where style.json's quirks say not.
BTN_PAD, BTN_ICON, BTN_GLYPH, BTN_EDGE, BTN_ALIGN, BTN_ICON_GAP = 0, 1, 2, 3, 4, 5
CHIP_CLIP, CHIP_MINX, CHIP_MINY, CHIP_EDGE, CHIP_ALIGN = 0, 1, 2, 3, 4
ROW_PAD, ROW_ICON, ROW_GLYPH, ROW_GAP, ROW_EDGE = 0, 1, 2, 3, 4
CELL_PAD, CELL_CAP, CELL_INDENT, CELL_ICON, CELL_GLYPH, CELL_EDGE = (
    0, 1, 2, 3, 4, 5)
TAB_GAP, TAB_PAD, TAB_ICON = 0, 1, 2
ST_RULE, ST_PAD, ST_GAP, ST_DY = 0, 1, 2, 3
PANEL_EDGE, PANEL_INSET, PANEL_STRIP, PANEL_PAD = 0, 1, 2, 3
FOCUS_RINGS, FOCUS_GAP = 0, 1
SB_W, SB_MIN = 0, 1
TF_PADX, TF_PADY, TF_CARET_W, TF_CARET_H = 0, 1, 2, 3
TF_FIELD, TF_RING, TF_INK, TF_HINT, TF_CARET = 4, 5, 6, 7, 8
GB_PAD, GB_RING, GB_INK = 0, 1, 2
GI_PAD, GI_GLYPH, GI_LABEL, GI_RING, GI_INK = 0, 1, 2, 3, 4
MB_PADX, MB_PADY, MB_INK = 0, 1, 2
DLG_EDGE, DLG_FILL, DLG_RING = 0, 1, 2

_TOKENS = _C.tokens()                 # the token row's order (moy_app's vocabulary)
_ABSENT = -2147483648
_STATE_ID = {}
for _i, _s in enumerate(_C.states()):
    _STATE_ID[_s] = _i
_REST_ID = _STATE_ID[REST]
_KIND_ID = {}                         # kind name -> id, interned at first use
_METRICS = {}                         # kind -> its metric tuple
_RING = []                            # [theme dict, look slot, cache, look gen], newest first
_RING_MAX = 4
_TH = None                            # the theme dict _FLAT caches for
_LOOK = 0
_GEN = 0                              # bumped by look_moved: the ring's epoch
_FLAT = {}                            # kind -> {state: (field, ink, edge)}


def _load_metrics():
    m = {}
    for name in _C.metric_kinds():
        m[name] = _C.metrics(name)
    _METRICS.clear()
    _METRICS.update(m)
    ScrollRegion.BAR_W = m["scrollbar"][SB_W]


def kinds():
    """The kinds a style entry colours."""
    return _C.kinds()


def metrics(kind):
    """The metric tuple for `kind`; index it with the slot constants above."""
    return _METRICS[kind]


_BUTTON_KIND = {}                     # button(kind=...) -> the style kind
_BUTTON_KID = {}                      # button(kind=...) -> its kind id


def _button_kind(kind):
    k = _BUTTON_KIND.get(kind)
    if k is None:
        k = _BUTTON_KIND[kind] = _C.kinds()[_C.button_kind(kind)]
    return k


def _kind_id(kind):
    k = _KIND_ID.get(kind)
    if k is None:
        k = _KIND_ID[kind] = _C.kind(kind)
    return k


def _pack(th):
    row = array("i", [_ABSENT] * len(_TOKENS))
    for i in range(len(_TOKENS)):
        v = th.get(_TOKENS[i])
        if v is not None:
            row[i] = int(v)
    return row


def look_moved():
    """The look moved (`Appearance.publish`, with its `look_gen`): every ring
    entry resolved before re-resolves at its next bind. The ring's epoch is
    the process's own, since every console in it shares this module."""
    global _GEN, _TH
    _GEN += 1
    _TH = None
    _PF[_PF_KEY] = _GEN + _GEN + (1 if _MARKS_ON[0] else 0)


def _bind_theme(th):
    """Make `th` the theme the cache answers for, reusing its look when the
    ring holds it under the current generation; an entry from an older one is
    re-resolved in its own slot."""
    global _TH, _FLAT, _LOOK
    ring = _RING
    for i in range(len(ring)):
        ent = ring[i]
        if ent[0] is th:
            if i:
                del ring[i]
                ring.insert(0, ent)
            if ent[3] != _GEN:
                _C.look(ent[1], _pack(th))
                ent[2] = {}
                ent[3] = _GEN
            _TH, _LOOK, _FLAT = th, ent[1], ent[2]
            return
    if len(ring) < _RING_MAX:
        slot = len(ring)
    else:
        slot = ring.pop()[1]
    _C.look(slot, _pack(th))
    ent = [th, slot, {}, _GEN]
    ring.insert(0, ent)
    _TH, _LOOK, _FLAT = th, slot, ent[2]


_LOOK_RUN = 4                         # moy_ui.h's MOY_UI_LOOK_RUN
_LOOK_KERNEL = 5                      # moy_ui.h's MOY_UI_LOOK_KERNEL
_LOOK_APP = 6                         # moy_ui.h's MOY_UI_LOOK_APP
_KERNEL = [None, -1]                  # the theme dict the kernel's look holds, its look gen


def run_look(near, th):
    """Put `near`, the live theme's nearest MOY64 tokens, in a run's look, the
    one a game's or a fixed app's page draws in on a Lua, compiled, WASI or
    native run, and `th`, the live theme's own, in a responsive app's
    (moy_ui.h's MOY_UI_LOOK_APP)."""
    _C.look(_LOOK_RUN, _pack(near))
    _C.look(_LOOK_APP, _pack(th))


def kernel_look(th):
    """Put `th` in the kernel's own look, the one the chrome it draws over a
    run (moy_chrome_overlay_draw) resolves in: packed again only when the
    theme or the look's generation moved."""
    k = _KERNEL
    if k[0] is not th or k[1] != _GEN:
        _C.look(_LOOK_KERNEL, _pack(th))
        k[0], k[1] = th, _GEN


def _colors_slow(kind, state):
    t = _C.colors(_LOOK, _kind_id(kind), _STATE_ID.get(state, _REST_ID))
    ent = _FLAT.get(kind)
    if ent is None:
        ent = _FLAT[kind] = {}
    ent[state] = t
    return t


def state_colors(th, kind, state):
    """(field, ink, edge) for widget `kind` in `state`, as palette indices
    (None: paint nothing), resolved by native/moy_ui against `th`.

    The hot path is an identity compare plus two dict gets, and it returns
    the SHARED tuple -- it allocates nothing. Treat the result as READ-ONLY."""
    if th is not _TH:
        _bind_theme(th)
    try:
        return _FLAT[kind][state]
    except KeyError:
        return _colors_slow(kind, state)


# --- glyphs: the icon vocabulary, drawn by native/moy_ui ------------------------
#
# The 12x12 glyphs are style.json's "glyphs"; one C raster derives each one's
# spans at draw time, at any scale, and draws them into the canvas's row. A
# widget given `glyph=` draws it through here unless the caller passes its own
# `glyph_draw(kind, rect, color, cv)`, which then REPLACES the label (the code
# editor's chip faces).

_GLYPH_ID = {}                        # kind -> id, interned at first use


def s(sid):
    """The text of string id `sid` (native/moy_spine/strings/en.json): the
    language pack's entry, else English."""
    return _C.s(sid)


def glyph_id(kind):
    """The glyph's id, or -1 when the vocabulary has no such glyph -- the
    question "is it a glyph" every caller with a label fallback asks."""
    g = _GLYPH_ID.get(kind)
    if g is None:
        g = _C.glyph_id(kind) if type(kind) is str else -1
        _GLYPH_ID[kind] = g
    return g


def glyph(cv, kind, rect, c, scale=None):
    """Draw glyph `kind` centred in `rect` in colour `c` (no background), each
    glyph pixel a `scale` square -- the canvas's font scale by default. An
    unknown kind draws NOTHING, so a caller keeps its text label as the
    fallback."""
    g = _GLYPH_ID.get(kind)
    if g is None:
        g = glyph_id(kind)
    if g >= 0:
        _C.glyph(cv, g, rect, c, scale or None)


def _glyph_draw(kind, rect, c, cv):
    glyph(cv, kind, rect, c)


# The default glyph drawer, as a `glyph_draw=` a caller passes to mean "the
# toolkit's own raster" (game_icon_btn's, which draws no glyph without one).
glyph_draw = _glyph_draw


# --- the C primitives' face ------------------------------------------------------
#
# A widget below is one call into native/moy_ui with the canvas itself, the
# look its theme resolves in, the kind's id, the state flags and its rect,
# text and colours as the caller has them: the binding converts coordinates
# toward zero (as the print gate does), masks colours as the canvas does and
# lands a pending sprite batch first. On a board a Python call costs more than
# most widgets draw, so a face makes one.

_F_ON, _F_HOT, _F_DISABLED, _F_EDGE = 1, 2, 4, 8
_F_BAND, _F_EDGE_LAST, _F_LABEL, _F_ICON, _F_GLYPH = 16, 32, 64, 128, 256
_F_FOCUS = 512
_FRAME, _CONTENT, _ALL = 1, 2, 3


def _look(th):
    """The C look `th` resolves in (its ring slot), binding it on a miss. A
    caller with no theme passes its own colours; any look serves it."""
    if th is None:
        return 0
    if th is not _TH:
        _bind_theme(th)
    return _LOOK


def label(cv, rect, text, ink, align=ALIGN_LEFT, bg=None, shadow=None):
    """Text in a box at the canvas's font scale: truncated to what fits (at a
    codepoint), placed by `align`, centred vertically. Returns the drawn
    width. `bg` is the colour index the caller has filled the whole box with
    (the glyph lane then need not read it); `shadow` is (ci, alpha 1..255,
    dx, dy), drawn under the text at the font scale."""
    return _C.label(cv, rect, text, ink, align, bg, shadow)


def list(cv, th, rect, items, region, row_h, sel=-1, kind="row_list"):
    """A scrolling list: the `items` (strs) as `kind` rows `row_h` apart in
    `rect`, scrolled by `region` (a ScrollRegion this sets to the list's
    extent), `sel` the selected row, and the region's bar."""
    region.set(rect, len(items) * row_h)
    _C.list(cv, _LOOK if th is _TH else _look(th), rect, _kind_id(kind),
            "\0".join(items).encode("utf-8"), len(items), row_h, region.offset, sel,
            region.BAR_W)


# --- widgets ------------------------------------------------------------------
#
# Every draw below reads its look from `state_colors` and its numbers from
# `_METRICS`. The only literals left in a draw body are the FONT CELL (8, the
# petme128 advance -- geometry, not style) and the frozen quirks recorded in
# style.json's "quirks".


def button(cv, th, rect, label, kind="normal", on=False, icon_img=None,
           glyph=None, glyph_draw=None, disabled=False, state=None, app=None,
           focus=False):
    """One themed button: filled field, thin edge, centered label
    (truncated to fit), optional 16x16 icon image or 12x12 glyph at the left.
    A glyph is drawn by `glyph` unless the caller passes its own
    `glyph_draw(kind, rect, color, cv)`;
    `on` swaps to the accent (the pressed/active look).

    `kind` is what the button MEANS (docs/media/look_2026-10/DESIGN.md,
    "Button kinds"): "normal", "primary" (the one primary action on a
    surface), "tonal" (a secondary emphasis), "danger" (clears or destroys)
    or "toggle" (a two-state part, drawn as a cell); an unknown one is
    normal. `app` is the drawing app's id, which picks the theme's
    `app_buttons[app]` overrides.

    `disabled` + `state` are the six-state model (see `widget_state`): they
    default to the untouched REST/`on` rendering the goldens pin, and only a
    caller that opts in pays anything. `state` is HOVER, PRESSED or None.

    The field/ink/edge come from the style under the key `kind` maps to
    (style.json's "button_kinds") and the live theme's button leaves
    (`use_buttons`), the pads/boxes/alignment from `_METRICS["button"]`."""
    flags = (_F_ON if on else 0) | (_F_DISABLED if disabled else 0) | (
        _F_FOCUS if focus else 0)
    gid = -1
    if icon_img is not None:
        flags |= _F_ICON
    elif glyph is not None:
        flags |= _F_GLYPH
        if glyph_draw is None:
            gid = glyph_id(glyph)
    look = _LOOK if th is _TH else _look(th)
    kid = _BUTTON_KID.get(kind)
    if kid is None:
        kid = _BUTTON_KID[kind] = _kind_id(_button_kind(kind))
    if kid == _PRIMARY_KID:
        _primary_seen(cv, rect, label)
    row = -1 if app is None else _app_row(app)
    act = -1 if state is None else _STATE_ID.get(state, -1)
    if icon_img is None and (glyph is None or glyph_draw is None):
        _C.button(cv, look, rect, kid, flags, act, label, gid, _ALL, row)
        return
    _C.button(cv, look, rect, kid, flags, act, label, gid, _FRAME, row)
    fs = _fs(cv)
    tx = _C.button_x(rect, flags, label, fs)
    y, h = int(rect[1]), int(rect[3])
    m = _METRICS["button"]
    if icon_img is not None:
        box = m[BTN_ICON] * fs
        cv.spr(icon_img, tx, y + (h - box) // 2, fs)
    else:
        st = widget_state(on, False, disabled, state)
        ink = _C.button_style(look, kid, _STATE_ID.get(st, _REST_ID), row)[1]
        glyph_draw(glyph, (tx, y, m[BTN_GLYPH] * fs, h), ink, cv)
    _C.button(cv, look, rect, kid, flags, act, label, gid, _CONTENT, row)


# -- button kinds (docs/history/look_2026-10.md step 10) ----------------------------------

BUTTON_KINDS = []                     # the theme model's kind names, in its order
for _n in _C.theme_look_fields()[0]:
    if _n.startswith("buttons.") and _n.split(".")[1] not in BUTTON_KINDS:
        BUTTON_KINDS.append(_n.split(".")[1])
BUTTON_KINDS = tuple(BUTTON_KINDS)
_PRIMARY_KID = _C.kind(_C.kinds()[_C.button_kind("primary")])
_APP_ROW = {}                         # app id -> its row of the live theme's overrides
_PRIMARY = {}                         # id(canvas) -> (rect, label) of this frame's primary
_PRIMARY_WARNED = set()
primary_warnings = []                 # (first label, second label), once each


def _app_row(app):
    r = _APP_ROW.get(app)
    if r is None:
        r = _APP_ROW[app] = _C.buttons_app(app)
    return r


def use_buttons(live):
    """Install the live theme's `buttons[kind]` and `app_buttons[app][kind]`
    (`chrome.live_colors`' `look`, every colour placed in its block) for every
    button that draws, its look's `disabled` as every disabled part's ink
    and its `danger_ink` as the ink of a menu's danger rows; None drops
    them. A gradient fill draws its first stop."""
    _C.buttons_clear()
    _APP_ROW.clear()
    _DISABLED[0] = None
    if live is None:
        _C.disabled(None)
        _C.danger_ink(None)
        return
    for app, kind, vals in live.buttons:
        _C.buttons_set(app, BUTTON_KINDS.index(kind), vals)
    v = live.look[0].get("disabled")
    _DISABLED[0] = v if v is not None and v >= 0 else None
    _C.disabled(_DISABLED[0])
    v = live.look[0].get("danger_ink")
    _C.danger_ink(v if v is not None and v >= 0 else None)


_DISABLED = [None]        # the live theme's disabled ink, a colour index, or None


def disabled_ink(th):
    """The colour index a disabled icon or label draws in under theme `th`:
    the live theme's `disabled` (about 3:1 on the surface, under the ink and
    its dim), else `th`'s ink_dim."""
    v = _DISABLED[0]
    return v if v is not None else th["ink_dim"]


def button_ink(th, kind="normal"):
    """The colour index a `kind` button's label draws in at rest under theme
    `th` and the installed button leaves, for an icon that stands for that
    kind's action off a button (a trash icon is the danger button's ink).
    Where that ink does not read on `th`'s surface (a filled button's light
    ink on a light page), the kind's colour role (`danger`) or the ink."""
    look = _LOOK if th is _TH else _look(th)
    ink = _C.button_style(look, _kind_id(_button_kind(kind)), _REST_ID, -1)[1]
    if ink is not None and _C.theme_reads(th["surface"], ink):
        return ink
    return th.get(kind, th["ink"])


def button_label_ink(th, kind="normal", on=False, state=None):
    """The colour index a `kind` button's label draws in, `on` or in
    `state` (PRESSED, HOVER), as `button` draws it: what an icon a caller
    draws over a button with no label takes."""
    look = _LOOK if th is _TH else _look(th)
    st = widget_state(on, False, False, state)
    return _C.button_style(look, _kind_id(_button_kind(kind)), _STATE_ID.get(st, _REST_ID), -1)[1]


def button_unreadable(th, apps=()):
    """The button kinds whose ink misses the contrast floor on their field at
    rest under theme `th` and the installed button leaves, as (app, kind)
    pairs (app None: the theme's own). A miss never refuses a theme."""
    look = _LOOK if th is _TH else _look(th)
    out = []
    for app in (None,) + tuple(apps):
        row = -1 if app is None else _app_row(app)
        for kind in BUTTON_KINDS:
            kid = _kind_id(_button_kind(kind))
            f, i = _C.button_style(look, kid, _REST_ID, row)[:2]
            if f is not None and i is not None and not _C.theme_reads(f, i):
                out.append((app, kind))
    return out


def begin_frame():
    """A new frame: the one-primary check starts over."""
    if _PRIMARY:
        _PRIMARY.clear()


def _primary_seen(cv, rect, label):
    """One `primary` per surface (DESIGN.md, "Button kinds"): a second one on
    the same canvas in one frame is warned of, once per pair of labels."""
    k = id(cv)
    got = _PRIMARY.get(k)
    if got is None:
        _PRIMARY[k] = (tuple(rect), label)
    elif got[0] != tuple(rect):
        pair = (got[1], label)
        if pair not in _PRIMARY_WARNED:
            _PRIMARY_WARNED.add(pair)
            primary_warnings.append(pair)
            print("ui: a second primary button on one surface: %r and %r" % pair)


def chip(cv, th, rect, label, on=False, hot=False, fs=None,
         glyph=None, glyph_draw=None, disabled=False, state=None,
         colors=None, kind="chip", focus=False):
    """The app-toolbar CHIP -- the one implementation of the `_button` the
    Appearance/Storybook/Artwork apps each used to carry a local copy
    of (pixel-identical to those). A quiet field on the panel color with the
    theme's title ink; `on` swaps to the accent toggle look (edge border);
    `hot` to danger red with light ink (an armed destructive action).

    `glyph` (a glyph kind, drawn by `glyph`, or the caller's own
    `glyph_draw(kind, rect, color, cv)`): draw the icon centered in the chip
    INSTEAD of the text label. The label still names the
    chip at the call site (and is the fallback when no glyph is given).

    `chip` vs `button`: chip is the PANEL-chrome vocabulary (toolbars inside
    the dark app chrome, theme-quiet); button is the Open Machine STUDIO
    vocabulary (dark-edged verb chips -- PLAY/CHANGE/SAVE).

    `disabled` + `state` are the six-state model (see `widget_state`), and both
    default to the exact pixels the goldens pin. `disabled` is what the one
    live private copy -- `code_layer._panel_btn` -- dims by hand today.

    `kind` is the style entry it resolves against: "chip", or another kind
    of its shape ("toggle", whose ON reads as switched on).

    `colors` is the same escape hatch `row` and `cell` carry: an explicit
    (field, ink, edge) triple bypassing the style, for a site whose pixels are
    frozen off-token. `field` None paints no field, `edge` None no border."""
    flags = (_F_ON if on else 0) | (_F_HOT if hot else 0) | (_F_FOCUS if focus else 0) | (
        _F_DISABLED if disabled else 0)
    gid = -1
    if glyph is not None:
        flags |= _F_GLYPH
        if glyph_draw is None:
            gid = glyph_id(glyph)
    look = _LOOK if th is _TH else _look(th)
    kid = _KIND_ID.get(kind)
    if kid is None:
        kid = _kind_id(kind)
    act = -1 if state is None else _STATE_ID.get(state, -1)
    if glyph is None or glyph_draw is None:
        _C.chip(cv, look, rect, kid, flags, act, label, gid, fs, colors, _ALL)
        return
    # The caller's glyph REPLACES the label.
    _C.chip(cv, look, rect, kid, flags, act, label, gid, fs, colors, _FRAME)
    ink = (state_colors(th, kind, widget_state(on, hot, disabled, state))
           if colors is None else colors)[1]
    glyph_draw(glyph, rect, ink, cv)


# --- list rows and grid cells: the two shapes the tree hand-rolls ~29 times ----
#
# Designed from the real call sites, not from first principles. `row` answers
# a row with no field when unselected, a fixed label pad, a right-hand value
# and a trailing icon, `files_app._draw_rows` (panel/
# title field, dim/accent edge, a truncated name), `storybook_app._draw_rows`
# (an off-token field, a vertically centred label), the system menu's rows
# (hilite on the selected row only, drawn by `moy_chrome`'s C) and
# `achievements_ui._draw_achievements` (a leading glyph, a locked/dim look
# that IS `disabled`). `cell` answers a thumbnail with a centred caption and
# a frame-only cell whose picture is bespoke -- which is why `cell` RETURNS the
# art rect instead of trying to own every picture.


def row(cv, th, rect, label, kind="row", on=False, hot=False, disabled=False,
        state=None, colors=None, icon_img=None, glyph=None, glyph_draw=None,
        value=None, value_ink=None, edge=True, pad=None, text_dy=None,
        fs=None, pad_right=None, scale=1,
        glyph_ink=None, glyph_size=None, focus=False):
    """One list row: [field] [edge] [icon|glyph] [label] ... [value].

    Semantics are the caller's: `on` is the selection, `hot` the armed
    destructive look, `disabled` the unusable one (dim ink). `state` is the
    interaction cue: HOVER, PRESSED or None.

    Knobs, each one a real site's frozen geometry:
      `pad`      left inset (default `ROW_PAD * fs`; Settings' frozen literal 4
                 and Storybook's `6 * fs` both pass their own).
      `pad_right` right inset; defaults to `pad`. A site with a deep LEFT
                 inset inside a narrow rect used to truncate its own text to
                 zero because one number did both jobs (the achievements
                 badge).
      `text_dy`  label top offset inside the row; default is vertically centred
                 (Storybook), Settings passes 5 and Files `6 * fs`.
      `scale`    text scale for BOTH label and value (default 1). The width
                 arithmetic follows it, so a scale-2 headline truncates at the
                 right column instead of escaping the rect.
      `edge`     draw the resolved edge as a border (Files/Storybook) or not
                 (Settings, the system menu popup). Its WEIGHT is style metrics.
      `kind`     which style entry to resolve against, as `button`'s `kind` is
                 (there is no name map here: a row's kind IS the catalog key).
                 The default is the list-row palette every caller had before
                 this argument existed. The shell's own row kinds are in
                 style.json beside it -- "row_menu" and friends, the
                 panel-CHROME rows that paint NO field until they are selected,
                 which this kind cannot express because its rest field spec is
                 always a colour.
      `colors`   an explicit (field, ink, edge) triple, bypassing the style --
                 the escape hatch for sites whose pixels are frozen off-token
                 (Storybook's literal 7/0 rows, `cards_layer`'s own palette).
                 `field` None paints no field at all. Reach for `kind` first:
                 a colour that is a widget STATE belongs in the catalog, and
                 #207 is the triage that moved ten such sites out of here.
      `glyph_ink`/`glyph_size`  the leading glyph's colour and box, when it is
                 not the label's ink at the style's box (a bright badge beside
                 quiet text; a 16x16 egg).
      `value`    a right-aligned secondary string (the Settings/WiFi value
                 column); the label truncates to whatever is left, and the
                 value itself truncates before it can escape the rect (#174).

    Draws only; returns nothing -- deliberately. `row` is the most-drawn widget
    in the shell and a return value is a tuple allocated per row per frame;
    callers that need the content band call the PURE `row_content_rect`
    instead (the `cell_art_rect` precedent).
    """
    flags = (_F_ON if on else 0) | (_F_HOT if hot else 0) | (_F_FOCUS if focus else 0) | (
        _F_DISABLED if disabled else 0) | (_F_EDGE if edge else 0)
    gid = -1
    if icon_img is not None:
        flags |= _F_ICON
    elif glyph is not None:
        flags |= _F_GLYPH
        if glyph_draw is None:
            gid = glyph_id(glyph)
    look = _LOOK if th is _TH else _look(th)
    kid = _KIND_ID.get(kind)
    if kid is None:
        kid = _kind_id(kind)
    act = -1 if state is None else _STATE_ID.get(state, -1)
    if icon_img is None and (glyph is None or glyph_draw is None):
        _C.row(cv, look, rect, kid, flags, act, label, value, gid, glyph_size,
               glyph_ink, value_ink, pad, pad_right, text_dy, scale, fs, colors, _ALL)
    else:
        # The caller's picture lands between the frame and the text, as the
        # body it replaced drew it.
        _C.row(cv, look, rect, kid, flags, act, label, value, gid, glyph_size,
               glyph_ink, value_ink, pad, pad_right, text_dy, scale, fs, colors, _FRAME)
        if fs is None:
            fs = _fs(cv)
        x, y, w, h = int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])
        m = _METRICS["row"]
        p = m[ROW_PAD] * fs if pad is None else int(pad)
        if icon_img is not None:
            box = m[ROW_ICON] * fs
            cv.spr(icon_img, x + p, y + (h - box) // 2, fs)
        else:
            box = (m[ROW_GLYPH] if glyph_size is None else glyph_size) * fs
            ink = (state_colors(th, kind, widget_state(on, hot, disabled, state))
                   if colors is None else colors)[1]
            glyph_draw(glyph, (x + p, y + (h - box) // 2, box, box),
                       ink if glyph_ink is None else glyph_ink, cv)
        _C.row(cv, look, rect, kid, flags, act, label, value, gid, glyph_size,
               glyph_ink, value_ink, pad, pad_right, text_dy, scale, fs, colors,
               _CONTENT)


def row_content_rect(rect, fs=1, pad=None, pad_right=None, icon=False,
                     glyph=False, glyph_size=None):
    """PURE geometry: the band a `row`'s label and value occupy, i.e. inside
    the pads and after any leading icon/glyph.

    Separate from `row` for the same reason `cell_art_rect` is separate from
    `cell`: a caller that draws its own trailing content (a stepper pair, a
    progress bar, a badge) needs the arithmetic WITHOUT the draw paying a tuple
    allocation on every row of every frame."""
    return _C.row_content(rect, fs, pad, pad_right, icon, glyph, glyph_size)


def cell_art_rect(rect, fs=1, pad=None, caption_h=0):
    """PURE geometry: the picture sub-rect of a grid cell -- inside `pad` on
    three sides, above the caption zone at the bottom. Separate from `cell` so
    a grid can size its thumbnail CACHE once, outside the loop, exactly as
    `FileGridView.draw` derives `art_w`/`art_h` before iterating."""
    return _C.cell_art(rect, fs, pad, caption_h)


def cell(cv, th, rect, label=None, kind="cell", on=False, hot=False,
         disabled=False, state=None, colors=None, band=False, band_fill=None,
         band_ink=None, pad=None, caption_h=None, icon_img=None, glyph=None,
         glyph_draw=None, fs=None, text_dx=None, text_dy=None,
         edge_last=False, focus=False):
    """One grid cell: [field] [caption] [edge] + a centred icon/glyph, and
    RETURNS the art rect for the caller's own picture.

    Returning the art rect is the load-bearing decision: a thumbnail, a
    wallpaper preview, a sprite tile and a hand-painted background swatch are
    four different pictures, and a `cell` that tried to draw them all would fit
    none of them. It draws the FRAME -- which is the part that is copied 16
    times -- and hands back where the picture goes.

    A grid hit-tests arithmetically (`FileGridView.tap`); `state` is its
    cell's cue.

      `pad`        inset of the art (default `CELL_PAD * fs`; `FileGridView` 2,
                   the wallpaper cards `3 * fs`, a frame-only cell 0).
      `caption_h`  height of the caption zone at the bottom; default
                   `CELL_CAP * fs` when there is a label, else 0. The wallpaper
                   cards pass `17 * fs`.
      `band`       fill the caption zone (wallpaper cards) instead of printing
                   the label straight onto the field (`FileGridView`); the
                   label is left-aligned on a band and centred without one.
      `text_dx`/`text_dy`  explicit label offsets inside the cell, overriding
                   the band/centred choice -- `row`'s knobs, same meaning and
                   same default-None semantics. A caption whose frozen baseline
                   is `y + h - 13*fs` agrees with the band centre only at font
                   scale 1.
      `edge_last`  paint the border AFTER the icon/glyph rather than before,
                   so content that escapes the cell is clipped by its own
                   frame. (It cannot come after the CALLER's art -- that is
                   drawn once `cell` has returned; a caller that needs the
                   frame on top of its picture passes `colors=(f, i, None)`
                   and stamps the border itself.)
      `kind`       which style entry to resolve against, as `row`.
      `colors`     an explicit (field, ink, edge) triple, as `row`.

    Default draw order is field -> caption -> edge -> icon/glyph, so the
    caller's art (drawn after, into the returned rect) never sits under the
    border and the border never sits under the art.
    """
    flags = (_F_ON if on else 0) | (_F_HOT if hot else 0) | (_F_FOCUS if focus else 0) | (
        _F_DISABLED if disabled else 0) | (_F_BAND if band else 0) | (
        _F_EDGE_LAST if edge_last else 0) | (_F_LABEL if label is not None else 0)
    gid = -1
    if icon_img is not None:
        flags |= _F_ICON
    elif glyph is not None:
        flags |= _F_GLYPH
        if glyph_draw is None:
            gid = glyph_id(glyph)
    look = _LOOK if th is _TH else _look(th)
    kid = _KIND_ID.get(kind)
    if kid is None:
        kid = _kind_id(kind)
    act = -1 if state is None else _STATE_ID.get(state, -1)
    if icon_img is None and (glyph is None or glyph_draw is None):
        return _C.cell(cv, look, rect, kid, flags, act, label, gid, pad, caption_h,
                       band_fill, band_ink, text_dx, text_dy, fs, colors, _ALL)
    # The caller's picture lands between the frame and a late edge.
    art = _C.cell(cv, look, rect, kid, flags, act, label, gid, pad, caption_h,
                  band_fill, band_ink, text_dx, text_dy, fs, colors, _FRAME)
    if fs is None:
        fs = _fs(cv)
    ax, ay, aw, ah = art
    m = _METRICS["cell"]
    if icon_img is not None:
        box = m[CELL_ICON] * fs
        cv.spr(icon_img, ax + (aw - box) // 2, ay + (ah - box) // 2, fs)
    else:
        box = m[CELL_GLYPH] * fs
        ink = (state_colors(th, kind, widget_state(on, hot, disabled, state))
               if colors is None else colors)[1]
        glyph_draw(glyph, (ax + (aw - box) // 2, ay + (ah - box) // 2, box, box),
                   ink, cv)
    _C.cell(cv, look, rect, kid, flags, act, label, gid, pad, caption_h,
            band_fill, band_ink, text_dx, text_dy, fs, colors, _CONTENT)
    return art


def _cell_edge(cv, x, y, w, h, c, n):
    cv.rectb(x, y, w, h, c)
    i = 1
    while i < n:
        cv.rectb(x + i, y + i, w - 2 * i, h - 2 * i, c)
        i += 1


def tab_row_rects(rect, tabs, fs, gap=None):
    """PURE geometry for a labeled tab row: [(id, rect, labels_on), ...] laid
    left-to-right in `rect`. Overflow policy (resizable windows): if the fully
    labeled row doesn't fit, every tab collapses to its icon-only chip; chips
    that still don't fit are dropped from the END (draw-what-fits, same as the
    frozen icon ladder). `tabs` is a sequence of (id, label) -- icons are the
    draw pass's concern.

    The gap/pad/icon-box are style metrics, but they are the one group that
    SIZES a widget: changing them reflows the tab ladder and re-baselines the
    goldens. That is a deliberate versioned act, not a data tweak (Section 3.3)."""
    labels = []
    for _id, label in tabs:
        labels.append(str(label) if label else "")
    on, rects = _C.tab_rects(rect, "\0".join(labels).encode("utf-8"), len(labels),
                             fs, gap)
    out = []
    for i in range(len(rects)):
        out.append((tabs[i][0], rects[i], on))
    return out


def tab_row(cv, th, rect, tabs, active, icon_for=None, ink=None,
            icon_draw=None):
    """The labeled tab ladder (mockup: Config | Blocks | Code | ...). `tabs` is
    a sequence of (id, label, icon_kind); the ACTIVE tab wears the selection
    color (grape in the shipped themes) with its title ink, inactive tabs stay
    quiet on the field. `icon_draw(kind, rect)` draws a tab's icon where it
    can (a theme's icon set), else `icon_for(kind)`'s 16x16 image. Returns the
    geometry list so a cached-strip caller can hit-test without redrawing."""
    fs = _fs(cv)
    icons = {}
    slim = []
    for tid, label, icon_kind in tabs:
        slim.append((tid, label))
        icons[tid] = icon_kind
    rects = tab_row_rects(rect, slim, fs)
    for tid, r, labels_on in rects:
        kind = icons[tid]
        img = icon_for(kind) if icon_for is not None else None
        tab(cv, th, r, tid == active, str(_tab_label(tabs, tid)), labels_on, ink, img,
            icon_draw=icon_draw, kind=kind)
    return rects


def tab(cv, th, r, active, label="", labels_on=False, ink=None, img=None,
        icon_draw=None, kind=None, pad=0):
    """One tab chip of `tab_row` in rect `r`: its field (the ON look when
    `active`), its icon in the icon slot -- `icon_draw(kind, rect)` where it
    draws one (a theme's icon set), else the 16x16 `img` -- and `label` when
    `labels_on`. `pad` grows the field that much past its content on either
    side (the content lies in `r` less `pad` each side)."""
    look = _LOOK if th is _TH else _look(th)
    x, y, w, h = r
    inner = (x + pad, y, w - 2 * pad, h) if pad else r
    if img is None and icon_draw is None:
        if not pad:
            _C.tab(cv, look, r, active, labels_on, label, ink, _ALL)
            return
        _C.tab(cv, look, r, active, labels_on, label, ink, _FRAME)
        _C.tab(cv, look, inner, active, labels_on, label, ink, _CONTENT)
        return
    fs = _fs(cv)
    x, y, w, h = inner
    box = _METRICS["tab"][TAB_ICON] * fs
    _C.tab(cv, look, r, active, labels_on, label, ink, _FRAME)
    ix = x + (_METRICS["tab"][TAB_PAD] * fs if labels_on else (w - box) // 2)
    iy = y + (h - box) // 2
    if icon_draw is None or not icon_draw(kind, (ix, iy, box, box)):
        if img is not None:
            cv.spr(img, ix, iy, fs)
    _C.tab(cv, look, inner, active, labels_on, label, ink, _CONTENT)


def _tab_label(tabs, tid):
    for t, label, _icon in tabs:
        if t == tid:
            return label
    return ""


# The inputs the hints draw the keys of (moy_ui.h, MOY_UI_INPUT_*): a desk
# keyboard, the T-Deck's keyboard, a gamepad, and touch alone, which shows no
# keycaps.
INPUTS = ("keys", "tdeck", "pad", "touch")
SELECT_INPUTS = ("pad", "touch")    # the inputs with a Select: a game's Start is its own there


def input_kind(name=None):
    """The input in use, one of INPUTS; `name` sets it first, and the keys
    the hint strips draw with it (`hint_kind`). The console sets it from the
    last input used."""
    if name is not None:
        _C.input(INPUTS.index(name))
    return INPUTS[_C.input()]


def finger_slop(fs, px=None):
    """The pixels a press may travel and still be a tap, at font scale `fs`;
    `px` sets first what a finger's may on this glass (the console, from the
    panel's size: chrome.SLOP_MM)."""
    return _C.finger_slop(fs) if px is None else _C.finger_slop(fs, px)


def menu_twin(on=None):
    """Whether a focused row or card draws the menu button, the twin of a
    pad's menu chord (the CoreS3's Select+A: its board defines
    MOY_UI_MENU_TWIN); `on` sets it first, as the host's CoreS3 does."""
    if on is not None:
        _C.menu_twin(bool(on))
    return _C.menu_twin()


def game_key(button, kind=None):
    """The key input `kind` (the input in use where None) presses a game's
    `button` with ("a", "b", "left", "right", "up" or "down"), as the hints
    spell it (the action `game_<button>`): "Z", "L", "left"..., "" under
    touch. A new str each call: a caller that draws it every frame keeps it."""
    return _C.hint_keys(_C.input() if kind is None else INPUTS.index(kind), "game_" + button)


def start_key():
    """The console key of a console's own keyboard, as the hints name it: the
    T-Deck's Mic, a Faces Keyboard3's Alt."""
    return _C.hint_keys(INPUTS.index("tdeck"), "menu")


def hint_kind(name=None):
    """The input whose keys every hint strip draws, one of INPUTS: the input
    in use, but where a touch follows keys the strips keep those keys, so
    they stay up under a finger on a board with keys; "touch" (no keys used
    yet: touch alone) shows none. `name` sets it first."""
    if name is not None:
        _C.hint_input(INPUTS.index(name))
    return INPUTS[_C.hint_input()]


def hint_text(on=None):
    """Whether Backspace is the surface's own, as the hints draw an
    action's keys (the T-Deck's back: Backspace, Mic+Backspace where text is
    typed or the page takes Backspace); `on` sets it first. The input policy
    sets it before a frame draws (`InputPolicy.hints`)."""
    if on is not None:
        _C.hint_text(bool(on))
    return _C.hint_text()


def hint_typing(on=None):
    """Whether the letters type (the console's text mode), as the hints
    draw the directions: the T-Deck's W A S D outside it, its trackball
    inside; `on` sets it first. The input policy sets it with `hint_text`."""
    if on is not None:
        _C.hint_typing(bool(on))
    return _C.hint_typing()


# The band's verbs only a pad's X and Y press, and the button's bit
# (moy_uitree.h's UIT_PAD_X, UIT_PAD_Y): the page's menu and more roles.
PAD_ROLES = (("options", 1), ("more", 2))


def pad_roles(hints):
    """The (words, bit) of each verb of band `hints` (verb, words, ...) that
    only a pad's X or Y press (`PAD_ROLES`)."""
    got = {hints[i]: hints[i + 1] for i in range(0, len(hints) - 1, 2)}
    return tuple((got[v], bit) for v, bit in PAD_ROLES if got.get(v))


def hints(cv, th, rect, items, desk=False, draw=True, answer=True):
    """Keycap hints in band `rect`, from its left (the public `ui.hints`'s
    part, for chrome that lays itself out): `items` alternate an action --
    `confirm`, `back`, `change`, `tabs`, `menu` or `cancel`, drawn as the keys of the
    hint input (`hint_kind`) -- or keys spelled out -- space-separated;
    `enter`, `left`, `right`, `up` and `down` draw as signs -- and what they
    do; or the line `hint_line` made of them, which draws with nothing made.
    Answers each pair's (x0, x1) across the band, what a tap hit-tests (x0 ==
    x1 for a pair the input has no key for; none under touch); `draw` False
    only measures, `answer` False draws and answers None."""
    b = items if type(items) is bytes else hint_line(items)
    look = _LOOK if th is _TH else _look(th)
    if answer:
        return _C.hints(cv, look, rect, b, desk, draw)
    _C.hints(cv, look, rect, b, desk, draw, False)


def hint_line(items):
    """`hints`'s items as the one line the C reads, their texts joined by
    NUL: made once, drawn every frame after."""
    return b"\0".join([str(t).encode("utf-8") for t in items])


def status_row(cv, th, rect, items):
    """The window status band ("Ln 13, Col 1" / "No issues"): a quiet strip on
    the alt surface with dim ink, items spaced left-to-right. `items` may be
    the line already made: bytes, its items joined by NUL, which draws with
    nothing made."""
    look = _LOOK if th is _TH else _look(th)
    if not items:
        _C.status(cv, look, rect, b"", 0)
        return
    if type(items) is bytes:
        _C.status(cv, look, rect, items, items.count(b"\0") + 1)
        return
    parts = []
    for item in items:
        parts.append(item if type(item) is str else str(item))
    _C.status(cv, look, rect, "\0".join(parts).encode("utf-8"), len(parts))


# --- the classic game-canvas button family -----------------------------------
# The pre-toolkit Workstation draw family (_btn/_mini_btn), moved here
# verbatim (the 2026-07 kernel-shrink direction: console stays compositor/router);
# Workstation keeps thin delegates so every call site and test is untouched.
# These are the EDITOR-body vocabulary (paint/map/music/blocks action bars and
# the block prompts' pads): caller-colored fill, cream ring, black label.
#
# They take NO theme dict -- they draw over a cart's own colours -- so their
# ring/ink are theme-independent literals living in the metrics tuple beside
# their pads. That is the honest home for them: they are numbers the style
# sets, not roles a theme resolves.

def game_btn(cv, rect, label, fill):
    """A labeled action button. Preserves the frozen baseline quirk VERBATIM:
    at font scale 1 the label prints with the legacy scale-2 arg but centers
    with height 8 (byte-identical to the shipped pixels) -- a BRANCH, not a
    number, which is why it stays code (style.json's "quirks")."""
    _C.game_btn(cv, rect, label, fill)


def game_icon_btn(cv, rect, kind, label, fill, glyph_draw=None):
    """A button that leads with an icon glyph (pre-literate) and keeps the word
    as a small secondary cue beside it."""
    if glyph_draw is None:
        # no glyph at all, as the body it replaced drew it
        _C.game_icon_btn(cv, rect, -1, label, fill, _ALL)
    elif glyph_draw is _glyph_draw:
        _C.game_icon_btn(cv, rect, glyph_id(kind), label, fill, _ALL)
    else:
        _C.game_icon_btn(cv, rect, -1, label, fill, _FRAME)
        fs = _fs(cv)
        m = _METRICS["game_icon_btn"]
        glyph_draw(kind, (int(rect[0]) + m[GI_PAD] * fs, int(rect[1]),
                          m[GI_GLYPH] * fs, int(rect[3])), m[GI_INK], cv)
        _C.game_icon_btn(cv, rect, -1, label, fill, _CONTENT)


def mini_btn(cv, rect, label, fill, label_rect=None):
    """A tiny labeled chip (no ring) -- the Settings steppers' vocabulary. Its
    pads are UNSCALED (style.json's "quirks"): the vocabulary predates font scaling
    and its frozen pixels never grew with it.

    `label_rect` is where those pads are measured from when the CHIP is bigger
    than the label's own box -- a chrome-scaled tap target (#203), whose fill
    still paints the whole finger-sized `rect`. Defaults to `rect`, which is the
    identity everywhere the two are the same size."""
    _C.mini_btn(cv, rect, label, fill, label_rect)


# --- the theme's shape ---------------------------------------------------------
# A theme's surfaces, corner radius, pressed-label offset and text effects
# (docs/theme_and_shell_2026-11.md §3.2-§3.4), resolved once in C and drawn by every
# primitive, one for the process.

_PART_ID = {}
_THEME_STATE_ID = {}
for _i, _s in enumerate(_C.theme_states()):
    _THEME_STATE_ID[_s] = _i


def use_shape(name):
    """Install theme `name`'s shape for every primitive (None: the empty one,
    which draws as no theme had one, with no button leaves)."""
    _C.use_shape(name)
    if name is None:
        use_buttons(None)


def pattern_unreadable(th):
    """The installed shape's dither and pinstripe surfaces whose label ink
    misses the contrast floor against either colour in theme `th`, as
    (part, state) pairs (docs/theme_and_shell_2026-11.md §6). A miss never refuses a
    theme."""
    return _C.pattern_unreadable(_look(th))


def paint(cv, th, rect, part, state=REST):
    """Paint theme part `part`'s sprite in `state` into `rect` (the role
    sheet's, `sheet_load`), else its surface, as a primitive paints its
    frame. False, drawing nothing, when the theme gives the part neither
    there: the caller draws its own."""
    p = _PART_ID.get(part)
    if p is None:
        p = _PART_ID[part] = _C.parts().index(part)
    return _C.paint(cv, _LOOK if th is _TH else _look(th), rect, p,
                    _THEME_STATE_ID[state])


# --- window frames ---------------------------------------------------------------
# The window decoration and the bar's band in the frame style the theme
# chooses (docs/theme_and_shell_2026-11.md §3.5): the styles are C, a theme only picks
# one, its title alignment and its button order.

FRAME_MIN, FRAME_BACK, FRAME_MATTE, FRAME_WASH = 1, 2, 8, 32     # MOY_UI_FRAME_*


def frame(cv, th, rect, title_h, title, active, btns, fs):
    """Window `rect`'s frame: its ring, its `title_h` strip's ground (and a
    classic stripe in a colour of `title`'s), its drop shadow; what lies on
    the strip is the window manager's strip page (runtime/wm/wm_strip_ui.py).
    `btns`: FRAME_MATTE for a content rect standing in from the sides by the
    foot, whose columns the depth's body then paints too, FRAME_WASH for a
    content dimmed under a modal (`dims`): the depth's body round it washed
    in the look's scrim too (FRAME_MIN and FRAME_BACK ride the same word as
    the window manager's, unread here)."""
    _C.frame(cv, _LOOK if th is _TH else _look(th), rect, title_h, title, active, int(btns), fs)


DIMS_BEGUN, DIMS_DIMMED = 1, 2   # MOY_UI_DIMS_*


def dims(reset=False):
    """Whether a frame of the verbs began since the bits were last reset
    (DIMS_BEGUN), and whether one drew what dims its whole surface under
    it to its foot, no hint band left lit there (DIMS_DIMMED): a dialog, a
    menu that washes, `ui.wash`. `reset` zeroes them after reading."""
    return _C.api_dims(1 if reset else 0)


# --- depth: the theme's radii, shadow and edges (docs/history/look_2026-10.md step 6) ---
#
# Installed with the theme and its mode (`use_depth`); a theme with no `look`
# takes the default's, flat, and a theme whose chain names a frame style nearer than its look
# keeps that frame (moy_theme_look_frames). A window's shadow and its
# rounded outline's fringe blend over whatever lies under it: the desk layer
# casts them over what it repainted (`frame_under`, runtime/wm/wm_desk.py), and
# a window that repaints takes the casts of the windows above it over what
# it painted (`frame_under_onto`, runtime/wm/wm_chrome.py), so a blend never
# lands twice on the same pixel.

UNDER_FULL, UNDER_SMALL, UNDER_NONE = 0, 1, 2
UNDER_WASH = 4      # or'd into a mode: the window's body is washed (FRAME_WASH)
CAST_WINDOW, CAST_CARD, CAST_KEY = 0, 1, 2
_DEPTH = [(0,) * 15]
LANES = [None]      # the look's own colours for a song's channels (chrome.py's `Live`)


def use_depth(name, light):
    """Install theme `name`'s depth in a mode (None: the default's), and its
    marks."""
    _DEPTH[0] = tuple(_C.use_depth(name, light))


def depth():
    """The installed depth: (win_r, card_r, key_r, corners, stepped, shadow,
    edges, alpha, blur, dx, dy, back, frames, bar_h, hhbar_h); shadow 0 none,
    1 soft, 2 hard; `frames` when the window frame is the depth's; the desk
    bar's and the handheld bar's heights."""
    return _DEPTH[0]


def corner(r):
    """The radius a part drawn at `r` has under the theme: `r`, or the look's
    `key_r` in a square one (moy_ui_corner)."""
    k = _DEPTH[0][2]
    return k if k <= 1 and r > k else r


def quiet():
    """Whether the look keeps its accent for the one main action and the focus
    (its `quiet`)."""
    return LANES[0] is not None


def rim(w):
    """The width a plate's own line drawn at `w` has under the theme: `w`, or
    half of it in a square look, which outlines in hairlines."""
    return max(1, w // 2) if _DEPTH[0][2] <= 1 else w


def frame_geom(w, h, title_h, active=True, mode=UNDER_FULL):
    """A w x h window's (radius, foot, pad left, up, right, down) under the
    depth: the foot is the rows under its content its bottom corners take,
    the pads how far its shadow at `mode`'s size reaches."""
    return _C.frame_geom(w, h, title_h, active, mode)


def frame_rows(w, h, title_h, active):
    """What a frame's corners leave to the pixels under it: (a, b, ...), the
    columns [a, b) its body paints opaque in each of its first `radius` rows,
    then in its last ones (`frame_geom` names the radius)."""
    return _C.frame_rows(w, h, title_h, active)


def frame_under(cv, th, rect, title_h, active, mode=UNDER_FULL):
    """What window `rect` leaves to the pixels under it: its shadow at `mode`'s
    size and its outline's partly covered pixels, blended over them (with
    UNDER_WASH or'd in, in its washed body's colour: a window `frame` draws
    with FRAME_WASH)."""
    _C.frame_under(cv, _LOOK if th is _TH else _look(th), rect, title_h, active, mode)


def frame_under_fill(cv, th, rect, title_h, active, src, outer, inner, mode=UNDER_FULL):
    """`frame_under` over `src`, a buffer laid out as the canvas's: `src`
    laid into buffer rect `outer` but `inner` (the clip does not apply), the
    shadow blended over it where it falls, each pixel once -- a cache's
    restore and the first window's shadow over it in one pass. The window's
    body is left on the shadow's rows: the window paints it."""
    _C.frame_under_fill(cv, _LOOK if th is _TH else _look(th), rect, title_h, active, mode,
                        src, outer, inner)


def frame_under_onto(cv, th, rect, title_h, active, onto, onto_th, onto_active,
                     mode=UNDER_FULL):
    """`frame_under` of window `rect`, onto only the pixels window `onto`
    (title strip `onto_th`, focused `onto_active`) paints opaque."""
    _C.frame_under_onto(cv, _LOOK if th is _TH else _look(th), rect, title_h, active, mode,
                        onto, onto_th, onto_active)


def cast(cv, th, rect, part=CAST_CARD, mode=UNDER_FULL):
    """The shadow `rect` casts as a part (CAST_*); False where the theme
    casts none."""
    return _C.cast(cv, _LOOK if th is _TH else _look(th), rect, part, mode)


# frame_band's `side`: where the band's edge line goes, facing the content.
BAND_BOTTOM, BAND_TOP, BAND_RIGHT, BAND_LEFT = 0, 1, 2, 3


def frame_band(cv, th, rect, light=False, side=BAND_BOTTOM):
    """The bar's band in the frame's style; `light`: a window's light toolbar;
    `side` the edge line's (a top bar's is its bottom row)."""
    _C.frame_band(cv, _LOOK if th is _TH else _look(th), rect, light, side)


# bar_part's parts (moy_ui.h's MOY_UI_BARP_*): the 2026-10 look's bar.
BAR_BAND, BAR_HH_BAND, BAR_SYS, BAR_HH_SYS, BAR_CHIP, BAR_TILE = 0, 1, 2, 3, 4, 5


def tile(cv, th, rect, icon, locked=False, r=8, desk=False):
    """A badge's tile over `rect` on a card's surface: `icon` on a tile
    tinted from `value`, or with `locked` veiled with a lock badge, its
    corners cut to `r` (at the font scale) toward `surface`."""
    _C.tile(cv, _LOOK if th is _TH else _look(th), rect, icon, 4 if locked else 0, r, _fs(cv),
            _DESK if desk else 0)


def rec(cv, th, right, top, desk=False):
    """The recording indicator (moy_ui_rec), its top right corner at
    (`right`, `top`). Its box."""
    return _C.rec(cv, _LOOK if th is _TH else _look(th), right, top, _fs(cv),
                  _DESK if desk else 0)


def key_banner(cv, th, cx, y, key, icon, desk=False):
    """A banner that names a key: `icon` on its tile and the key's cap
    (moy_ui_key_banner), centred on `cx` with its top at `y`. Its box."""
    return _C.key_banner(cv, _LOOK if th is _TH else _look(th), cx, y, key, icon, _fs(cv),
                         _DESK if desk else 0)


def modal(cv, th, rect, desk=False):
    """A system card over `rect`, flat (the popover's and the pause card's:
    a hard drop in a shade of the ground, the surface and its edge), for a
    surface that lays out its own card."""
    _C.modal(cv, _LOOK if th is _TH else _look(th), rect, _fs(cv), _DESK if desk else 0)


def modal_drop(cv):
    """How far `modal`'s drop reaches below its rect on `cv`: the rows a
    popover's rect holds under its card (moy_ui_modal_drop)."""
    return _C.modal_drop(_fs(cv))


# perf's argument slots in its array('h') of sixteen
PERF_RIGHT, PERF_BOTTOM, PERF_FPS, PERF_FRAME, PERF_DETAIL, PERF_FS, PERF_DESK, PERF_DRAW = range(8)
PERF_PARTS = 8
PERF_KEPT = 12288       # the bytes fps_chip's `kept` takes (moy_ui.h's MOY_UI_PERF_KEPT)


def perf(cv, th, args, words, out):
    """The perf HUD's chip, and with its `PERF_DETAIL` its breakdown card
    (moy_ui_perf), from `args` -- an array('h') of sixteen: the bottom right
    it hangs from, the fps, the frame in tenths of a ms, the detail, the
    scale (the caller's: a game canvas has no font scale to ask), the desk
    class and whether to draw, then from `PERF_PARTS` draw, flush, logic and
    idle in tenths of a ms -- and `words` its NUL-separated labels; the box
    it covers into `out`, an array('i', 4). Allocates nothing."""
    _C.perf(cv, _LOOK if th is _TH else _look(th), args, words, out)


def fps_chip(args, words, out, kept):
    """The perf HUD over a game's frame: `chip(cv, th)`, which paints
    `perf`'s chip (and with `PERF_DETAIL` its card) on canvas `cv` in theme
    `th` from `args`, `words` and `out` as `perf` takes them, in one native
    call with these bound: in the shell's faces whatever the app-cart
    boundary, the chip alone painted from what it keeps in `kept` (a
    bytearray(PERF_KEPT) the chip holds for it alone) under the look's epoch,
    pixel for pixel perf's (moy_ui_perf_kept), and with `PERF_DRAW` its box
    marked drawn over the painted frame, as `overdrew` marks one. A game
    frame reaches it with the caches cold, where every name Python looks up
    is dear (#250), hence the binding. Allocates nothing."""
    perf, pf = _C.perf, _PF

    def chip(cv, th):
        perf(cv, _LOOK if th is _TH else _look(th), args, words, out, kept, pf)
    return chip


def scrim(cv, th, rect, src=None, also=None, alpha=None):
    """What a modal dims under it (D-01): `rect` washed in the look's
    `scrim`, drawn once a full frame, before the modal's card. `src`: a
    buffer laid out as the canvas's whose pixels it washes instead of the
    canvas's (the frame a buffer of the ring holds); `also`: one each result
    is stored to as well (the layer a hold keeps); `alpha` (0..255) a
    strength of the surface's own in place of the look's."""
    look = _LOOK if th is _TH else _look(th)
    was = None if alpha is None else _C.scrim_alpha(alpha)
    if src is None and also is None:
        _C.scrim(cv, look, rect)
    else:
        _C.scrim(cv, look, rect, src, also)
    if was is not None:
        _C.scrim_alpha(was)


def bar_part(cv, th, part, rect, on=0, fill=None):
    """A bar part of the live theme's look (docs/history/look_2026-10.md step 14):
    a desk or handheld bar's band (`on` the band's BAND_* side), the system
    button's tile (`on`: its menu is open), a desk chip's field (`on`: the
    focused window's) or a desk icon's tile (step 25, BAR_TILE; `fill`, a
    look colour, is its app's of the look's `tiles`, step 26b)."""
    look = _LOOK if th is _TH else _look(th)
    if fill is not None:
        return _C.bar_part(cv, look, part, rect, int(on), fill)
    return _C.bar_part(cv, look, part, rect, int(on))


def toolbar(cv, th, rect):
    """The app toolbar band (Files, Storybook, Get Carts): the theme's title
    surface. Returns the ink its text draws in: title_ink, or the ink of
    the fill a theme's toolbar surface puts there instead."""
    return _C.toolbar(cv, _LOOK if th is _TH else _look(th), rect)


def dialog(cv, rect, ring=None, fill=None):
    """The dark MODAL panel shell (the blocks prompts/insert menu, the system
    menu, the graduation banner): dark-purple base + a colored frame. Geometry
    stays the caller's (their hit rects are test-pinned constants); only the
    shell drawing is shared. `ring`/`fill` default to the style's."""
    _C.dialog(cv, rect, ring, fill)


def text_field(cv, rect, text, placeholder="", colors=None, fs=None):
    """The modal prompts' text-entry field: black field, light-grey ring, cream
    text or a dim placeholder, and the yellow caret bar after the text.

    Its metrics are FIXED 1x by default (style.json's "quirks"): both block prompts
    draw on the game canvas, so the pads, the caret box and the 8px caret
    advance never scale. Pass `fs` to scale them (a system-surface field on a
    font-scaled tier) and `colors` -- (field, ring, ink, placeholder, caret) --
    to theme it; both default to the frozen rendering the goldens pin."""
    _C.text_field(cv, rect, text, placeholder, colors, fs)


def panel(cv, th, rect, title=None, fs=None):
    """A tool panel: the warm surface + thin border, optionally a compact title
    strip (title bg / title ink tokens). Returns the CONTENT rect (inside the
    border, below any title strip)."""
    return _C.panel(cv, _LOOK if th is _TH else _look(th), rect, title, fs)


def autoscroll_mark(cv, th, x, y, s=1):
    """A middle-button autoscroll's anchor at (x, y): a ring on the
    surface with a wedge up and a wedge down (`editors_code.TextMouse`)."""
    r = 6 * s
    cv.circ(x, y, r, th["surface"])
    cv.circb(x, y, r, th["ink"])
    cv.tri(x - 2 * s, y - s, x + 2 * s, y - s, x, y - 4 * s, th["ink"])
    cv.tri(x - 2 * s, y + s, x + 2 * s, y + s, x, y + 4 * s, th["ink"])


# The marks' item kinds and flags (native/moy_ui/moy_ui.h, the marks).
_MARK_KIND = {"row": 0, "cell": 1, "card": 2}
_MARK_AFTER, _MARK_BACK, _MARK_INK, _MARK_RING, _MARK_COUNT = 1, 2, 8, 32, 64
_MARK_KEEP, _MARK_SELECTED, _MARK_PILL, _MARK_BOTH = 512, 1024, 2048, 4096


def focus(cv, th, rect, item="cell", r=0, after=False, fs=None, ring=False, selected=False,
          pill=False, flat=False, both=False):
    """The focus mark the theme declares for item kind `item` ("row", "cell"
    or "card", docs/theme_and_shell_2026-11.md §3.3) on `rect`. Drawn after
    the part's own fill and before its content; a lifted card's rim is a
    second call with `after`, once its content is drawn. Returns (ink, box):
    the colour the content takes (None: its own) and the box it draws in (a
    lifted card's, grown and raised). A part drawn by `row`, `cell`, `chip`
    or `button` takes `focus=True` instead. In a window behind it draws
    nothing. `both`: the item is selected too, its `current` drawn under. `ring`
    draws a ring in the cell's focus colour whatever the marks, and is no
    focus mark (a cursor's: the sprite editor's). `selected` marks the card a
    screen describes while focus is elsewhere or does not draw (touch): the
    card's mark, drawn whatever the shell says of focus, with no rim and no
    focus mark counted (the desk shelf's selected card). `pill` draws the
    bar's mark whatever the marks (an OS widget's, a tab's of the home): a
    plate of the cell's focus colour under the content, and with `after` a
    ring two units (`fs`) wide on `rect`'s edge, radius `r`; the content
    keeps its own ink. `flat` draws that ring as the focus mark, counted: a
    mark that moves with every focus step and must not lift or shadow its
    neighbours (the home's grid and icons, docs/history/look_2026-10.md step
    33)."""
    if flat:
        ring = True
    return _C.focus(cv, _LOOK if th is _TH else _look(th), rect, _MARK_KIND[item], r,
                    (_MARK_AFTER if after else 0) | (_MARK_RING if ring else 0)
                    | (_MARK_COUNT if flat else 0) | (_MARK_BOTH if both else 0)
                    | (_MARK_SELECTED if selected else 0) | (_MARK_PILL if pill else 0), fs)


def cursor(cv, rect, keyline=0):
    """A canvas's cursor around `rect` (a pixel, a brush, a swatch): a
    `keyline` line round it, a line of the frame's `surface`, the theme's
    `accent` ring two pixels wide with corners of three, and a last line of
    `surface` (DESIGN.md's cursor), so it reads on a pixel of any colour.
    Under the frame's theme (`ui_frame`)."""
    th = _TH
    x, y, w, h = rect
    cv.rectb(x - 1, y - 1, w + 2, h + 2, keyline)
    if th is None or th.get("surface") is None:
        return
    s = th["surface"]
    cv.rectb(x - 2, y - 2, w + 4, h + 4, s)
    cv.rrect(x - 3, y - 3, w + 6, h + 6, 2, None, s)
    cv.rrect(x - 4, y - 4, w + 8, h + 8, 3, None, th.get("accent", th["ink"]), 2)
    cv.rrect(x - 5, y - 5, w + 10, h + 10, 4, None, s)


def current(cv, th, rect, r=0, back=False, item="cell", fs=None, keep=False):
    """The ON mark the theme declares for item kind `item` under `rect`'s
    content (`back`: in a window behind; `keep`: the content keeps its own
    colours, a code line's, so an opaque fill is its outline instead).
    Returns the ink the content takes, or None for its own. A part drawn by
    `row`, `cell`, `chip` or `tab` marks its `on` itself."""
    return _C.current(cv, _LOOK if th is _TH else _look(th), rect, _MARK_KIND[item], r,
                      (_MARK_BACK if back else 0) | (_MARK_KEEP if keep else 0), fs)


def current_ink(cv, th, back=False, item="cell"):
    """The ink the content takes on `item`'s ON mark, as `current` answers
    it, without drawing the mark (a caller that draws its own, the desk bar's
    chips): the mark's `ink`, a fill's ink, or None for its own."""
    return _C.current(cv, _LOOK if th is _TH else _look(th), (0, 0, 0, 0), _MARK_KIND[item], 0,
                      _MARK_INK | (_MARK_BACK if back else 0), None)


_MARKS_ON = [True]   # what `marks` last set, read with no tuple made (`marks_on`)


def marks(active=None, reset=False):
    """(active, focus marks drawn, reach, solid): whether focus draws (`active` sets it: the shell clears it
    while a window behind draws; under touch, `input_kind`, no focus draws
    whatever it says, as on a phone), the count of focus marks drawn (`reset`
    zeroes it after reading), how far a card's focus mark reaches past
    the card's top edge, and whether a cell's ON mark is an opaque fill
    (Contrast's), whose content takes the fill's ink."""
    if active is not None:
        _MARKS_ON[0] = bool(active)
        _PF[_PF_KEY] = _GEN + _GEN + (1 if _MARKS_ON[0] else 0)
    return _C.marks(active, reset)


def marks_on():
    """`marks()[0]`, allocating nothing: the one setter is `marks`."""
    return _MARKS_ON[0]


def mark_reach(item="cell"):
    """How far item kind `item`'s focus mark ("row", "cell", "card")
    reaches past its box: a ring's gap, width and keyline as the live look
    declares them (0 for a mark inside its box). What a part that keeps room
    for its ring lays out by."""
    return _C.mark_reach(_MARK_KIND[item])


# -- an app's frame, its host side -------------------------------------------------
#
# What draws into an app's context draws into UI_TARGET: the running app's
# context (its focus, the stops its last frame drew, each id's kept state:
# bytes it keeps between frames), the canvas and the look. A host begins each
# frame with ui_frame, before the app's update, so what the context answers
# about the keys (`api_keys_taken`) is this frame's there.

UI_TARGET = [None, None, 0, 0]  # the frame's context, canvas, look and desk flags
_DESK = 1                               # moy_ui.h's MOY_UI_DESK
_WINDOW = 2                             # ... and MOY_UI_WINDOW
_PANEL = 32                             # ... and MOY_UI_PANEL
_ELSEWHERE = 4                          # ... and MOY_UI_ELSEWHERE
_KEY_EDGE = 16                          # ... and MOY_UI_KEY_EDGE
_TAP = 8                                # ... and MOY_UI_TAP
TAP_ROW = 36                            # a finger's row, MOY_UI_TAP_ROW
TAP_CTL = 30                            # ... and a button's height, MOY_UI_TAP_CTL
_APP_SHIFT = 8                          # moy_ui_api.h's MOY_UI_APP_SHIFT
UI_SIZE = _C.api_size()


def page_end():
    """The end of the page the frame drew, after its last row: where its rows
    run on below what shows, a fade at its foot says there is more."""
    t = UI_TARGET
    _C.api_end(t[0], t[1], t[2])


_WHOLE = [None]                         # ui_frame's last whole-canvas rect
ui_owes = _C.api_owes      # (ctx) whether the frame it drew last owes the next
ui_moving = _C.api_moving  # (ctx) whether a page of it flings or glides
_DT_MS = [0]                            # the loop's tick, the frames' clock (frame_dt)
_MOVING = [False]                       # a frame begun since moving_take left a page moving
_AGAIN = [False]                        # a pass since again_take owes the next frame
# The painted frame the console draws (paint_frame): its number, and whether
# its content is alone on the glass -- the content's ring vouches for its
# buffers there (a full-screen tier's content, no overlay, cursor or pill
# over it); the console; the last painted frame before it that drew (not a
# repeat of the one before it, `repeat_frame`); the last repeat; and whether
# its content is alone but for rects the console draws over it after and
# names (`overdrew`: the FPS chip). `console_reset` gives it its values.
_PAINT = [None] * 6
# The painted frame as an app host's begin reads it (moy_ui_api.h's
# MOY_UI_PF_*): its number, whether its content is alone, alone but for what
# the console drew over it after (`overdrew`), the windowed WM's word
# (`window_frame`: 0 none, 1 a window frame, 2 one whose target the WM's
# shown ring vouches holds the page as the frame before left it, the one
# voucher of a window's pages), the rect drawn over the content after its
# pass and that frame, the paints' key (the look's epoch and the focus
# marks) and the loop's tick (`frame_dt`). `console_reset` gives it its
# values.
_PF = array("i", [0] * 11)
_PF_WIN = 3
_PF_OVER_X = 4
_PF_KEY = 9
_PF_DT = 10
_CHANGE = [None]
_SHIFT = "shift"
_ROWS = "rows"


def paint_frame(n, alone, console=None, over=False):
    """`console` paints frame `n` (its count of painted frames), its
    content alone on the glass where `alone`: an app's `AppHost` may then
    make it a shift frame out of the frame before (`PaintRing`). `over`:
    alone but for what the console draws over it after its pass and names
    (`overdrew`), which a shift frame's region must miss."""
    if _PAINT[4] != _PAINT[0]:
        _PAINT[3] = _PAINT[0]
    _PAINT[0] = n
    _PAINT[1] = bool(alone)
    _PAINT[2] = console
    _PAINT[5] = bool(over) and not alone
    pf = _PF
    pf[0] = n
    pf[1] = 1 if alone else 0
    pf[2] = 1 if _PAINT[5] else 0
    _CHANGE[0] = None


def overdrew(x, y, w, h):
    """Rect x, y, w, h was drawn over the painted frame's content after its
    pass (the FPS chip, on a frame `paint_frame` was told is alone but for
    it): an `AppHost` whose region it meets moves nothing out of the buffer
    it lies in."""
    o = _PF
    o[_PF_OVER_X] = x
    o[_PF_OVER_X + 1] = y
    o[_PF_OVER_X + 2] = w
    o[_PF_OVER_X + 3] = h
    o[_PF_OVER_X + 4] = _PAINT[0]


def painted():
    """The number of the frame the console paints (`paint_frame`)."""
    return _PAINT[0]


def rows_drawn():
    """The frame painted drew its content's changed rows alone, as a
    surface that keeps its own frames says (the sprite pickers over the
    page they hold): what `change_take` answers next."""
    _CHANGE[0] = _ROWS


# The rect a painted frame's content drew inside alone (`drew_within`):
# [the painted frame, x, y, w, h].
_WITHIN = array("i", [-1, 0, 0, 0, 0])


def drew_within(x, y, w, h):
    """This painted frame drew nothing of its canvas outside (x, y, w, h)
    (a modal inside its card's band over the page it left, `HOLD_LEFT`):
    what a window's content says it changed (`within`)."""
    t = _WITHIN
    t[0] = _PAINT[0]
    t[1] = x
    t[2] = y
    t[3] = w
    t[4] = h


def within(out):
    """Whether this painted frame said what it drew inside alone
    (`drew_within`): the rect into `out` (x, y, w, h)."""
    t = _WITHIN
    if t[0] != _PAINT[0]:
        return False
    out[0] = t[1]
    out[1] = t[2]
    out[2] = t[3]
    out[3] = t[4]
    return True


def popover_band(card, cv, desk):
    """The rows of popover card `card` (x, y, w, h) its body lies in, as
    (x, y, w, h): the card's width, inside its inset top and foot, clear of
    its rounded corners and its drop (moy_ui_modal_band)."""
    pad = _C.modal_band(_fs(cv), 1 if desk else 0)
    return (card[0], card[1] + pad, card[2], card[3] - 2 * pad)


def repeat_frame():
    """The painted frame repeats the one before it (the windowed WM's
    copy, surface model §14.6): a page that frame drew is as it left it."""
    _PAINT[4] = _PAINT[0]


def _drew_last():
    """The last painted frame that drew, a run of repeats after it seen
    through."""
    return _PAINT[3] if _PAINT[4] == _PAINT[0] else _PAINT[0]


def window_frame(v):
    """The windowed WM draws a window's content now (`v` 1), its target
    holding the page as the last frame left it with nothing over it (`v`
    2: the shift frame's licence on the WM's side, docs/surface_model_v1.md
    §14.7; 3: and the buffer the frame paints holds it as the frames
    RETAINED_FRAMES back left it but for their rows, `moy_ui_api_lag`), or
    has done (0). Answers the word it replaces."""
    was = _PF[_PF_WIN]
    _PF[_PF_WIN] = v
    return was


def change_take():
    """What the frame painted since the last call changed, as its shift
    frames said: "shift" (a region moved and its floor drawn), "rows" (the
    floor alone), None (drawn whole, or nothing spoke). Reading clears it."""
    got = _CHANGE[0]
    _CHANGE[0] = None
    return got


def frame_dt(ms):
    """The loop's tick in ms, which every frame begun until the next call
    hands the engine as its clock (`MOY_UI_IN_DT`): the console sets it once
    a loop pass. 0, no clock: a glide lands at once and nothing flings."""
    _DT_MS[0] = _PF[_PF_DT] = int(ms)


def moving_take():
    """Whether a frame begun since the last call left a page of its
    context moving (a fling, a glide): the console's frame gate reads it as
    animation, so the motion's next frame comes with nothing dirty. Reading
    clears it."""
    got = _MOVING[0]
    _MOVING[0] = False
    return got


def moving_mark():
    """A page drawn this frame moves on its own: `moving_take` answers True
    next (a reader that took the answer to learn one page's puts it back)."""
    _MOVING[0] = True


def again_take():
    """Whether a pass drawn since the last call changed what it had drawn
    before the change and owes the next frame (`AppHost.again`): the console
    paints it, input or none. Reading clears it."""
    got = _AGAIN[0]
    _AGAIN[0] = False
    return got


def ui_context():
    """A fresh context for one app's verbs: a block outside the gc heap
    (`moy_mem.buf`), which a collection does not scan, given back when the
    last reference to it goes. The C keeps no pointer it reads a context
    through past a call."""
    return _mem.buf(UI_SIZE)


def ui_context_reset(ctx):
    """`ctx` made fresh where it lies: its first word is moy_ui_ctx_t's
    magic, and a context without it is reset at its next use
    (moy_ui_api_ctx_in), which gives back what its last frames kept. A host
    keeps one context for its life."""
    ctx[0] = ctx[1] = ctx[2] = ctx[3] = 0


# The passive passes' one context (`passive_frame`), made with the module,
# at boot, with what else lasts.
_PASSIVE = [ui_context()]


def passive_frame(cv, th, rect, desk):
    """Begin a frame of a page drawn with no input and no focus (a
    window's strip, the notices) on the one context such passes share. Its
    begin keeps no stop, focus or kept state of a pass before it for the
    next: a page that needs any (the bar's focus walk, a field's edit, a
    host's buffers) holds a context of its own."""
    return ui_frame(_PASSIVE[0], cv, th, rect=rect, desk=desk, elsewhere=True)


def ui_frame(ctx, cv, th, rect=None, inp=None, desk=False, window=False, app=None,
             elsewhere=False, edge=False):
    """Begin context `ctx`'s frame on canvas `cv` under theme `th`: a page
    fills `rect` (the canvas when None), `inp` is the frame's input in the
    run snapshot's shape (an array('i') of buttons held, buttons pressed --
    bit i of each is left, right, up, down, a, b, run -- the pointer's x, y
    and flags, and the key typed; None for none), `desk` picks the desk's
    rows and `window` says the page lies in a window's body, whose colour
    its ground then is; `app` is the shell app's id, whose
    `app_buttons[app]` its buttons take; `elsewhere`, the keys are another
    surface's (a cart's editor handle holds them), so no stop holds focus;
    `edge`, the key in `inp` is a press edge already (the host sends each
    typed key once and begins no frame for its release). The frame's clock is `frame_dt`'s. Answers whether the frame is settled:
    it owes no frame after it -- what its input moved (a focus, a scroll)
    this pass draws -- so a page drawn again draws the same pixels; a page
    still moving on its own is `ui_moving`'s. A duplicate id the last frame
    drew is logged, once, and so are stops past the ones a frame records."""
    t = UI_TARGET
    t[0] = ctx
    t[1] = cv
    t[2] = _look(th)
    dup = _C.api_dup(ctx)
    if dup is not None:
        print("ui: two stops share the id %r; the later is no stop" % dup)
    say_lost(ctx)
    if rect is None:
        rect = _WHOLE[0]
        if rect is None or rect[2] != cv.w or rect[3] != cv.h:
            rect = _WHOLE[0] = (0, 0, cv.w, cv.h)
    flags = ((_DESK if desk else 0) | (_PANEL if window == "panel" else _WINDOW if window else 0)
             | (_ELSEWHERE if elsewhere else 0) | (_KEY_EDGE if edge else 0))
    t[3] = flags & (_DESK | _WINDOW | _PANEL)
    if app is not None:
        flags |= (_app_row(app) + 1) << _APP_SHIFT
    if inp is not None:
        inp[_IN_DT] = _DT_MS[0]
    settled = _C.api_begin(ctx, inp, rect, flags, _fs(cv))
    if _C.api_moving(ctx):
        _MOVING[0] = True
    return settled


# The context of the running cart's own frames, a Lua, compiled, WASI or native
# app's (native/moy_ui/moy_ui_run.c's), as `page_title` takes it.
RUN_UI = "run"


def page_title(ctx):
    """The title of the top page the app whose context is `ctx` (RUN_UI: the
    running cart's own) opened in the frame it drew last (`ui.page`), "" for
    none."""
    got = _C.api_run_page_title() if ctx is RUN_UI else _C.api_page_title(ctx)
    return got or ""


def page_barless(ctx):
    """Whether that page stands without the host's bar (`ui.page(bar=False)`)."""
    return _C.api_run_page_barless() if ctx is RUN_UI else _C.api_page_barless(ctx)


def page_over(ctx):
    """Whether that page lies over another of its app's: a way back leads off it."""
    return _C.api_run_page_over() if ctx is RUN_UI else _C.api_page_over(ctx)


# The console's Paste: the key Ctrl+V types (the desk's), and where the text
# it brings comes from, set by the console: a function answering its
# clipboard's text as UTF-8 bytes, or None where it holds none.
KEY_PASTE = 0x16
PASTE = [None]

# The console's pointer (`ws.pointer`, set with it), or None: a hosted page
# hovers under it while it is a mouse's (`hovers`), as a finger never does.
POINTER = [None]
# The host the console's pointer hovered last (`AppHost.point`), or None: its
# page says the pointer's shape there (`AppHost.cursor`).
UNDER = [None]
# The pointer's press was taken this frame by a second finger
# (runtime/shell/two_fingers.py): its release, this frame, activates nothing.
TAKEN = [False]
# Whether a page took keys since the console's last frame. They act in the next
# frame that draws the page, so the console draws this one, whatever a paced
# game under the page planned (`Workstation.frame`).
KEYS_WAIT = [False]


def paste_text():
    """The text the console's Paste brings, UTF-8 bytes; None for none."""
    src = PASTE[0]
    return src() if src is not None else None


def paste(ctx, text):
    """The console's Paste (the desk's Ctrl+V) into the field the app `ctx`
    (RUN_UI: the running cart's own) has focused: `text` UTF-8 bytes from the
    console's clipboard. A Python app's frame takes it once begun, the run's
    its frame begun next (moy_ui_api_paste, moy_ui_run_paste)."""
    if ctx is RUN_UI:
        _C.api_run_paste(text)
    else:
        _C.api_paste(ctx, text)


def say_lost(ctx):
    """Log, once each, the stops the frame `ctx` drew last drew past the ones
    it records and the widgets that asked for kept state past the ids it
    keeps (native/moy_ui's api_lost)."""
    lost = _C.api_lost(ctx)
    if lost & 0xFFFF:
        print("ui: a frame drew %d stops past the ones it records; they take no focus or "
              "input (a long list is one ui.list or ui.table)" % (lost & 0xFFFF))
    if lost >> 16:
        print("ui: %d widgets past the kept ids draw with no kept state" % (lost >> 16))


def app_back(ctx, take=True):
    """The host's back -- the bar's chevron, a window's, Esc, B and the
    T-Deck's K -- over the frame `ctx` drew last: True where the app takes
    it (a field's edit is cancelled, `app_cancel`; else a popover it drew is
    dismissed, else the page it lent `ui.bar`'s `back` for answers UP next
    frame), False where it has no view to step out of and the host leaves
    it. `take` False only asks."""
    return _C.api_back(ctx, take)


def run_back(take=True):
    """`app_back` over the running cart's own context: a Lua, compiled,
    WASI or native app's."""
    return _C.api_run_back(take)


def app_cancel(ctx, take=True):
    """The host's cancel -- the T-Deck's Mic -- over the frame `ctx` drew
    last: True where its focused field's edit is open (moy_ui_api_cancel),
    which the next frame ends, giving back the text it began from, focus
    staying on the field, or else where a popover is open, which the next
    frame dismisses; False where neither is, and the key keeps its own
    meaning. `take` False only asks."""
    return _C.api_cancel(ctx, take)


def app_typing(ctx):
    """Whether the frame `ctx` drew last has a field whose edit is open: its surface
    takes typed bytes, the keyboard in text mode (runtime/shell/input_policy.py)."""
    return bool(_C.api_typing(ctx))


def run_typing():
    """`app_typing` over the running cart's own context."""
    return bool(_C.api_run_typing())


# The keys' bits `app_typed` answers (moy_ui_api.h's MOY_UI_TYPED_*).
TYPED_SECRET, TYPED_NUMBER = 1, 2

# The context the four verbs below take for a Lua or compiled run's own
# frame, which it draws through the run face (moy_ui_run.c), not a context
# of the console's.
RUN_CTX = "run"


def press_end(ctx):
    """The press the page of `ctx` holds ends untapped: its release
    activates nothing."""
    if ctx is RUN_CTX:
        _C.api_run_press_end()
    else:
        _C.api_press_end(ctx)


def app_typed(ctx):
    """The field whose edit is open in the frame `ctx` drew last, as (its
    id, its keys' bits), or None: TYPED_SECRET a secret
    (`ui.field(secret=True)`, the on-screen keyboard offers Show),
    TYPED_NUMBER a number's (`keys="number"`, the keyboard opens on its
    numbers)."""
    return _C.api_run_typed() if ctx is RUN_CTX else _C.api_typed(ctx)


def app_reveal(ctx, on):
    """The focused field's secret on `ctx`'s page drawn as its text (`on`),
    or as `*`s again: the on-screen keyboard's Show."""
    if ctx is RUN_CTX:
        _C.api_run_reveal(bool(on))
    else:
        _C.api_reveal(ctx, bool(on))


def app_glass_key(ctx, key):
    """Key `key` the on-screen keyboard typed into `ctx`'s page, which its
    input brings next: a secret field draws it plain a while, as a phone's
    keyboard shows it. A keyboard's key or a paste never shows."""
    if ctx is RUN_CTX:
        _C.api_run_glass_key(int(key))
    else:
        _C.api_glass_key(ctx, int(key))


def app_show_focus(ctx):
    """`ctx`'s focused stop scrolled into view by its next frame, at once:
    the page under it moved (the on-screen keyboard docked)."""
    if ctx is RUN_CTX:
        _C.api_run_show_focus()
    else:
        _C.api_show_focus(ctx)


_HOST_BUTTONS = ("left", "right", "up", "down", "a", "b", "run")
_UP = 1 << 2                            # "up"'s bit in a frame's buttons
_DIRS = 15                              # the four directions' bits
# The host whose frame began last with the keys (`steps_dead`).
_KEYS_HOST = [None]


def _rep_dirs(rw):
    """The directions a `rep_word` steps, as a frame's direction bits."""
    m = 0
    if rw & 0xFF:
        m |= 1
    if rw & 0xFF00:
        m |= 2
    if rw & 0xFF0000:
        m |= 4
    if (rw >> 24) & 0xFF:               # no constant past a small int's range
        m |= 8
    return m


def steps_dead(rw, console=None):
    """Whether a held key's (or the ball's) steps `rw`, with no press
    beside them, would move nothing on the page whose frame `console` drew
    last took the keys in: the console then marks no frame for them."""
    h = _KEYS_HOST[0]
    return h is not None and h._console is console and h.dead(rw)
_EDGE = [False]                         # an up press went past a page's top


def edge_take():
    """Whether an up press went past the top of a page drawn since the
    last call (`api_edge`, outside a dialog): the shell walks focus onto
    its bar. Reading clears it."""
    got = _EDGE[0]
    _EDGE[0] = False
    return got


# What every hint strip names while the keys are on the shell's bar
# (`BarLayer.focus_enter`): left and right walk its items, confirm opens one,
# back comes off it.
BAR_KEYS = ("change", "Move", "confirm", "Open", "back", "Back")
_ON_BAR = [False]


# The on-screen keyboard is docked (runtime/shell/console_osk.py): its own
# strip names its keys, so a page draws no hint band (`keys_docked`).
_KEYS_DOCKED = [False]


def keys_docked(on=None):
    """Whether the on-screen keyboard is docked, so a UI tree page draws no
    hint band of its own; `on` sets it first."""
    if on is not None:
        _KEYS_DOCKED[0] = bool(on)
    return _KEYS_DOCKED[0]


def on_bar(on=None):
    """Whether the keys are on the shell's bar, so a hint strip names
    `BAR_KEYS` in its own keys' place; `on` sets it first."""
    if on is not None:
        _ON_BAR[0] = bool(on)
    return _ON_BAR[0]


def focus_on(ctx, id):
    """Context `ctx`'s focus on the stop `id`, before its frame begins: a
    page whose keys its host walks (the shell's bar) shows its focus mark
    there."""
    _C.api_focus(ctx, id)


def focus_at(ctx, x, y):
    """Context `ctx`'s focus on the stop at (x, y) of those its last frame
    drew, activating nothing (a secondary press: its menu is asked next).
    Whether a stop was there."""
    return bool(_C.api_focus_at(ctx, x, y))


# The board's tap floor (#203): its chrome stands over its font scale on the
# handheld's metrics, so a bar icon is chrome.MIN_TAP_MM across on its glass
# (the Guition S3). Every frame begins with it (moy_ui.h's MOY_UI_TAP; an app
# run's face word carries it, `AppFace.ui_face`): a list's rows meet the floor
# and a bubble takes its tap metrics and faces.
_TAP_FLOOR = [False]


def tap_floor(on=None):
    """Whether the board's tap floor stands; `on` sets it first (the
    console, at every relayout)."""
    if on is not None:
        _TAP_FLOOR[0] = bool(on)
    return _TAP_FLOOR[0]


def placed_row(desk, fs, taps=False):
    """A placed row's height (moy_uitree_walk.c's h_row): 48 on the desk, 22
    at the scale on a handheld; with `taps`, one holding a control, a
    finger's under the board's tap floor (h_taps)."""
    if desk:
        return 48
    h = 22 * fs
    return max(h, TAP_CTL + 4) if taps and _TAP_FLOOR[0] else h


def bar_or(items):
    """`items`, or `BAR_KEYS` while the keys are on the bar (`on_bar`)."""
    return BAR_KEYS if _ON_BAR[0] else items


def console_reset():
    """The toolkit's per-console state as a fresh process has it: no frame
    painted, repeated or drawn over (`paint_frame`, `repeat_frame`,
    `overdrew`), no window's word, no change spoken, no host holding the
    keys, no press past a page's top, the keys off the bar, no
    on-screen keyboard docked (`keys_docked`) and the keys typing no text
    (`hint_text` and `hint_typing`, which the input policy sets with the
    text mode). A board
    runs one console; a process that runs one after another (the host's
    tests, a workstation each) calls this between them, or the next one's
    frame numbers, counted from 0 again, meet the last one's marks: an FPS
    chip it never drew, read as drawn over a page it shifts."""
    p = _PAINT
    p[0], p[1], p[2], p[3], p[4], p[5] = -1, False, None, -1, -1, False
    pf = _PF
    for i in range(len(pf)):
        pf[i] = 0
    pf[0] = pf[_PF_OVER_X + 4] = -1
    pf[_PF_KEY] = _GEN + _GEN + (1 if _MARKS_ON[0] else 0)
    pf[_PF_DT] = _DT_MS[0]
    _CHANGE[0] = None
    _KEYS_HOST[0] = None
    _EDGE[0] = False
    _ON_BAR[0] = False
    _KEYS_DOCKED[0] = False
    _TAP_FLOOR[0] = False
    _C.hint_text(False)
    _C.hint_typing(False)


console_reset()

# The words of a frame's input (moy_ui_api.h's MOY_UI_IN_*): the buttons held
# and pressed, the pointer's x, y and flags, the key typed, its modifiers,
# the wheel's steps across and down, the frame's clock (ui_frame's), the
# directions' steps beyond their presses (the input table's `rep_word`) and
# a held key's typing repeats (its byte | count << 16).
UI_IN_LEN = 12
_IN_DT = 9
_IN_REP = 10
_IN_KEYREP = 11
_P_MIDDLE = 8                           # MOY_UI_P_MIDDLE: the middle button held
_PB_MIDDLE = 2                          # moy_input's PB_MIDDLE
_KEY_PGUP, _KEY_END = 0x114, 0x117      # moy_input's KEY_PGUP .. KEY_END: PgUp, PgDn, Home, End


# -- text areas (native/moy_ui/moy_ui_text.h, `ui.text_view`) ----------------------------
SYN_NONE, SYN_PYTHON, SYN_LUA, SYN_JSON, SYN_SGR, SYN_MARKDOWN = range(6)
SYNTAX = {"python": SYN_PYTHON, "lua": SYN_LUA, "json": SYN_JSON, "sgr": SYN_SGR,
          "markdown": SYN_MARKDOWN}


def text_words(syntax, words, tone):
    """Install the words `syntax` ("python" or "lua") colours in `tone`
    (an MOY_UI_TT_* index); a word installed again takes its new tone."""
    _C.text_words(SYNTAX[syntax], "\0".join(words).encode(), tone)


_CODE_ROLES = ("code_text", "code_keyword", "code_string", "code_number", "code_comment",
               "code_builtin")


def text_tones(content):
    """The live theme's code roles (`content`, a role -> colour index dict:
    `Appearance.content_colors`) as the colours a text view's syntax and SGR
    tones take (`ui.text_view`, moy_ui_api.h's moy_ui_text_tones)."""
    _C.text_tones([content.get(r) for r in _CODE_ROLES])


FADE_WELL = -3     # `fade`'s colour: a part's well (moy_ui_well's fill)


def fade(cv, rect, col, up=False, look=None):
    """A fade over `rect` toward colour `col` (or FADE_WELL), nothing at one
    edge to nearly the colour at the other -- the bottom, or the top with
    `up`: what says a list goes on past that edge."""
    _C.fade(cv, rect, col, up, look)


def fill_uncovered(cv, inner, outer, col):
    """Fill only the parts of `inner` that `outer` does not already cover.

    For the "clear the body, then clear the panel on top of it" idiom, where both
    fills use the SAME colour and the panel sits almost entirely inside the body.
    On the P4's 1024x600 editor those two rects are ~450K and ~426K pixels, so the
    second fill was rewriting ~94% of the first in the same colour -- ~848KB of
    redundant writes per frame, and `mg_fill_run` is a cached store loop, so
    PSRAM's write-allocate doubles a fill's traffic. Settings hit the identical bug
    and deleting its duplicate fill was worth ~9ms (see settings_layer.draw).

    The panel is NOT contained in the body -- under a top bar its top edge sits
    `2 * fs` px above (`panel = (8fs, cy - 2fs, ...)` vs `body_fill = (cx, cy,
    ...)`, the content rect) -- so the
    fill cannot simply be dropped; that would leave a stale strip under the bar.
    This paints the overhang and nothing else, which is pixel-identical to the two
    full fills whenever the colours match. Emits nothing at all when `inner` is
    fully covered (the Scene pane's layout), and degrades to one full fill when the
    two rects do not overlap, so it is safe on every tier.
    """
    _C.fill_uncovered(cv, inner, outer, col)


# -- the halves re-exported ----------------------------------------------------
# The scrolling, the coverless cart's cover, an app's host and the print font
# live in modules of their own; their names are this module's too. Imported here, at the foot,
# because ui_scroll and ui_host take their share of this module's state from it.
from ui_font import (print_face, print_font, print_size, print_symbols, print_width, face_draws,
                     print_ellipsis)
from ui_scroll import drag_steps, PaintRing, ScrollRegion, DragTap
from ui_cover import initial_block, initial_cover, initial_parts
from ui_host import (AppHost, kept_host, wash_page, NO_WASH, HOLD_PUT, HOLD_LAST,
                     HOLD_DRAW, HOLD_LEFT, Hold, text_at, text_aim, text_reveal,
                     text_cover, held_layer)

_load_metrics()
