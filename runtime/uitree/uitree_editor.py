# Map (grep -n a name to jump there):
#   Engine                 the Editor's kinds over uitree_app.Engine: their Python half
#   Engine.nudge           a divider moved by keys
#   text_view              a text view drawn on its packed options (text_options)
#   lent_place             a lent row's cells placed
#   Page                   a page on the Editor's kinds a console surface hosts in its own frame
#   page                   that page on the C engine
#   BarZone                the page's row lent to the shell's bar (lend="bar")
#   BarZone.draw_zone      the lent row drawn into the bar's zone
#   BarZone.zone_tap       a tap on the lent row
#   BarZone.activate       a lent cell's action run
"""The Editor's kinds (uitree.py EXT-4), their Python half: the panes'
sizes and their rules (`fit`, `nudge`, `reset_sizes`), the hosted surfaces
a page's regions place and the row a page lends the shell's bar (`BarZone`,
`lent_place`). The C engine draws them, the text editor's rows too
(`uitree_c.CEditorEngine`).

Resident at the idle desk (#386), though its kinds are the Editor's: the
desk's bar and its home zone are pages on them (bar_engine, home_zone's
`BarZone`), and uitree_c's editor engine subclasses its `Engine`."""
from array import array

import moy_ui as _C
import ui_draw as _ud
import uitree as S
from uitree import _NOW
import uitree_app

_REGIONS = ("case", "switch", "panel")          # a row's cells that stack their own children
HEADER = 32
KEY_STEP = 8


_LEFT, _RIGHT, _UP, _DOWN = 0x110, 0x111, 0x112, 0x113


def _clip_in(cv, x, y, w, h, outer):
    """Clip `cv` to a canvas's rect, inside `outer` where the host gives one:
    whether any of it is left to draw (a canvas outside the host's clip,
    a clock tick's span, is not drawn at all)."""
    if outer is not None:
        x0, y0 = max(x, outer[0]), max(y, outer[1])
        w = max(0, min(x + w, outer[0] + outer[2]) - x0)
        h = max(0, min(y + h, outer[1] + outer[3]) - y0)
        x, y = x0, y0
        if w <= 0 or h <= 0:
            return False
    cv.clip(x, y, w, h)
    return True


def _clip_back(cv, outer):
    """A canvas's clip given back: the host's, else none."""
    if outer is None:
        cv.clip()
    else:
        cv.clip(outer[0], outer[1], outer[2], outer[3])


def fit(start, mins, total):
    """The children's sizes along a panes `total` long (gutters taken
    off): each held child at its size, at least its minimum, and the one
    that grows (None in `start`) the rest; where the rest falls under its
    minimum the held children give it room, last first, down to their own
    (the desk Editor's rule)."""
    sizes = [0 if v is None else max(v, m) for v, m in zip(start, mins)]
    flex = start.index(None) if None in start else len(start) - 1
    rest = total - sum(sizes[i] for i in range(len(sizes)) if i != flex)
    need = mins[flex] - rest
    for i in range(len(sizes) - 1, -1, -1):
        if need <= 0:
            break
        if i == flex:
            continue
        give = min(need, sizes[i] - mins[i])
        if give > 0:
            sizes[i] -= give
            rest += give
            need -= give
    sizes[flex] = max(0, rest)
    return sizes


# A text view's options packed (moy_ui_api.h's MOY_UI_TXO_*): the words
# `text_options` makes and a frame writes in place.
TXO_WRAP, TXO_SYNTAX, TXO_GUTTER, TXO_CARET = 1, 2, 4, 5
TXO_SEL, TXO_ERR, TXO_FIND_CI, TXO_LEFT, TXO_MARK, TXO_GEN, TXO_TOP = 7, 11, 12, 13, 14, 15, 16
TXO_FONT, TXO_PAPER, TXO_PAN, TXO_BG = 17, 18, 21, 22
TXO_LEN = 23
_SYNTAXES = ("plain", "python", "lua", "json", "sgr", "markdown")


def text_options(syntax, wrap, mark=False):
    """A text view's options packed: its lines coloured as `syntax` (one of
    "plain", "python", "lua", "json", "markdown"; else a terminal's "sgr"),
    broken at the view's width where `wrap`, the current line marked where
    `mark`; no caret, selection, error, top line, font, paper or ground, which a
    frame writes in place (the TXO_* words; a caret, a selection and an
    error their line and column words in turn, -1 none)."""
    o = array("i", [0] * TXO_LEN)
    o[TXO_WRAP] = 1 if wrap else 0
    o[TXO_SYNTAX] = _SYNTAXES.index(syntax) if syntax in _SYNTAXES else 4
    o[TXO_MARK] = 1 if mark else 0
    o[TXO_CARET] = o[TXO_CARET + 1] = -1
    o[TXO_SEL] = o[TXO_SEL + 2] = -1
    o[TXO_ERR] = o[TXO_TOP] = o[TXO_PAPER] = o[TXO_BG] = -1
    return o


def text_view(key, x, y, w, h, lines, o, err=None, find=None, into=None):
    """Text view `key` of `lines` (a list of str) drawn in `(x, y, w, h)` of
    the frame its host began, on its packed options `o` (`text_options`),
    `err` the error's words, `find` the query whose matches it marks, its
    own scroll region (moy_ui_api_text_view): a drag scrolls it, its release
    coasts, the wheel steps it, and a frame draws the rows that changed.
    Answers the first line shown and the rows shown, written into `into`
    (an array('i') of two) where given, so a frame makes no tuple."""
    t = _ud.UI_TARGET
    _C.api_at(t[0], x, y, w, h)
    return _C.api_text_view(t[0], t[1], t[2], key, lines, o, None, err, find, into)


def mono_metrics():
    """The mono face's (cell, line pitch) at scale 1, as a text editor's
    rows stand: a version 2 face's glyph box, petme128's line and its lead."""
    fid, fw, line, _asc = _ud.font("mono")
    info = _ud.font_info(fid) if fid else None
    return fw, (info[1] if info is not None and info[4] == 0 else line + 2)


class Engine(uitree_app.Engine):
    """The Editor's kinds' part of an engine: where the layout placed each
    node, the text editors' views and the panes' sizes."""

    clip_to = None         # (x, y, w, h): the clip the host draws the page under, which a canvas's
                           # own clip meets and gives back (a bar's strip drawn again in part)

    def __init__(self, *a, **k):
        uitree_app.Engine.__init__(self, *a, **k)
        self.rects = {}        # node key -> (x, y, w, h): where a pass of the layout placed it (`rect_of`)
        self.rects_at = {}     # node key -> the pass that placed it (a dict kept, never cleared: no
        self._rect_pass = 0    # allocation a frame where the same nodes are placed again)
        self.split_out = array("i", [0] * (4 * 16 + 4))
        self.dividers = {}     # panes node id -> the divider rects this frame drew
        self.ground = None         # a box the page's ground covers past its content: the
                                   # canvas round the host's rect (a handheld's bar band)
        # the panes: their splits as drawn, pane focus, the divider's flash
        self.du = 1                # the desk unit, this frame's
        self.unit = 0              # a host's desk unit (0: the engine's, from the font scale)
        self.scale = 0             # the scale its spacing is drawn at (0: layout_base.scale's)
        self.mouse = None          # a host's word on its pointer (True: hovers), else the surface's
        self.splits = {}           # split id -> (panes node, kids, sizes) as this frame placed them
        self.pane_order = []       # (pane node, rect) of the panes shown, in reading order
        self.panes_root = None     # the outermost panes shown this frame
        self.pane_cur = None       # the key of the pane the keys reach
        self.flash = None          # (pane node, words): a divider held at a minimum
        self.div_held = None        # (split id, divider, at, stop, live): a divider held now
        self.arranged = ([], [])   # the host's placement: ([(pane, rect, path)], [(path, i,
                                   # "h"|"v", rect)]), the whole arrangement even under a pane alone
        self.least = (0, 0)        # the outermost panes' least size, gutters in
        self.alone_pane = None     # the pane the placement stood alone over the panes area
        self.size_gen = 0          # moves whenever a held size is written or put back
        self._path = ()            # the walk's path: child indices from the outermost panes
        self._ghost = False        # the walk lays the arrangement out under a pane alone
        self._arranging = True     # ...and records it (not while the pane alone is drawn)
        self._split_o = {"drag": True}
        self._last_div = (None, 0)  # the last tap on a divider: (split id, divider), when
        self._ev = 0               # the last frame's key event
        self._focus_seen = None    # the focused node the last pass ended on

    def minimum(self):
        """The least area the outermost panes hold (w, h), gutters in, as
        the last placement found it."""
        return self.least

    # -- a row ----------------------------------------------------------------

    @staticmethod
    def _share(nat, base, ws, i0, i1, room):
        """Cells i0..i1 their widths: a fixed one its own, the fills their
        basis and an even share of what `room` leaves, the last of them the
        remainder."""
        grow = sum(1 for v in nat[i0:i1] if v is None)
        rest = room - sum(v if v is not None else b for v, b in zip(nat[i0:i1], base[i0:i1]))
        each = rest // max(1, grow)
        last = max([i for i in range(i0, i1) if nat[i] is None] or [-1])
        for i in range(i0, i1):
            ws[i] = nat[i] if nat[i] is not None else \
                max(0, base[i] + each + (rest - each * grow if i == last else 0))

    # -- panes and their dividers --------------------------------------------

    def _size_of(self, k):
        """A child's held size now, in pixels: its state, else its start
        (desk units); None grows."""
        if k.l.get("grow") or "size" not in k.l:
            return None
        v = self.s._v[k.l["size"]]
        return self._start_of(k) * self.du if v is None else v

    def _start_of(self, k):
        """A child's start= in desk units: a literal, or its int state's
        value (the host writes it from the area and the cart)."""
        st = k.l["start"]
        return (self.s._v[st] or 0) if isinstance(st, str) else st

    def _mouse(self):
        if self.mouse is not None:
            return self.mouse
        p = self._surf.pointer() if self._surf is not None else None
        return bool(getattr(p, "hovers", False))

    def _hold(self, kids, sizes, js, why):
        """The held sizes of children `js` written from `sizes` (pixels);
        the child that grows holds none."""
        for j in js:
            k = kids[j]
            if "size" not in k.l or k.l.get("grow"):
                continue
            nm = k.l["size"]
            if self._size_of(k) == sizes[j] and self.s._v[nm] is not None:
                continue
            old = self.s._v[nm]
            self.s._v[nm] = sizes[j]
            self.s._ver[nm] += 1
            self.size_gen += 1
            S._trace("state", nm, "%r -> %r   (%s)" % (old, sizes[j], why))

    def _unhold(self, kids, why):
        """Children `kids` back at their start= (their states absent)."""
        for k in kids:
            if "size" in k.l and not k.l.get("grow") and self.s._v[k.l["size"]] is not None:
                nm = k.l["size"]
                old = self.s._v[nm]
                self.s._v[nm] = None
                self.s._ver[nm] += 1
                self.size_gen += 1
                S._trace("state", nm, "%r -> None   (%s)" % (old, why))

    def _panes_in(self, n):
        """The shown panes under `n`, in reading order."""
        out = []

        def walk(k):
            for c in k.kids:
                if not self._shown(c, None):
                    continue
                if c.kind == "pane":
                    out.append(c)
                elif c.kind == "panes":
                    walk(c)
        walk(n)
        return out

    def _pane_named(self, n, key):
        return next((p for p in self._panes_in(n) if p.key == key), None) if key else None

    # -- pane focus -------------------------------------------------------------

    def reset_sizes(self):
        """Every divider back where its panes start (Ctrl+0)."""
        def walk(k):
            for c in k.kids:
                if c.kind in ("pane", "panes"):
                    self._unhold([c], "Ctrl+0")
                    walk(c)
        self._bind()
        if self.panes_root is not None:
            walk(self.panes_root)
        self._damage.all()

    def nudge(self, code):
        """Ctrl+Alt+arrows: the focused pane's right (left and right) or
        bottom (up and down) divider moves KEY_STEP units, neither pane
        beside it under its minimum."""
        self._bind()
        axis = 0 if code in (_LEFT, _RIGHT) else 1
        step = KEY_STEP * self.du * (-1 if code in (_LEFT, _UP) else 1)
        p = self._pane_named(self.panes_root, self.pane_cur)
        while p is not None and p.parent is not None and p.parent.kind == "panes":
            par = p.parent
            for sid, sp in self.splits.items():
                pn, kids, sizes = sp[:3]
                if pn is par and self._axis(par) == axis and p in kids and kids.index(p) < len(kids) - 1:
                    i = kids.index(p)
                    lo = self._min_of(kids[i], axis)
                    hi = max(lo, sizes[i] + sizes[i + 1] - self._min_of(kids[i + 1], axis))
                    pair = sizes[i] + sizes[i + 1]
                    got = list(sizes)
                    got[i] = min(hi, max(lo, sizes[i] + step))
                    got[i + 1] = pair - got[i]
                    self._hold(kids, got, (i, i + 1), "Ctrl+Alt+arrow on %r" % self.pane_cur)
                    self._damage.all()
                    return True
            p = par
        return True


# A lent row's cells (`Engine.lent`): their kinds as the rule numbers them,
# and their flags (native/moy_uitree/moy_uitree.h's UIT_LC_*).
LC_KINDS = {"tab": 0, "button": 1, "text": 2}
LC_ALONE, LC_CUR, LC_ON, LC_MARKED, LC_PRIMARY = 1, 2, 4, 8, 16


class _Take:
    """A More menu's row: its cell taken (`BarZone.activate`)."""

    def __init__(self, zone, kind, key, value, act):
        self.zone, self.kind, self.key, self.value, self.act = zone, kind, key, value, act

    def __call__(self):
        self.zone.activate(self.kind, self.key, self.value, self.act)


def lent_place(cells, x0, w, h, fs, pad):
    """The lent row's rule (`BarZone`'s): `cells` (kind, flags, the width
    named: the look's with its label, 0 where it has none) each, in a zone
    `x0` wide `w` at cell height `h`. (density, [(x, w, labelled)] a cell, w
    -1 past the room, the hairlines' x, the narrowest zone holding every cell
    as an icon). The densities, in turn: every label (2); icons with the
    current tab named and the buttons' words where every tab named in its
    place holds them (1); the same, the buttons icons; icons alone (0)."""
    Z = BarZone
    n = len(cells)
    w = max(0, w - Z.END * fs)
    end = n
    while end > 0 and cells[end - 1][0] == 1:
        end -= 1
    tablines = [i for i in range(1, n) if cells[i - 1][0] == 0 and cells[i][0] != 0]
    lines = tablines + ([end] if 0 < end < n and end not in tablines else [])
    text = any(c[0] == 2 for c in cells)

    def named(c, density, words):
        if not c[2]:
            return False
        if c[0] == 0:
            return density == 2 or (density == 1 and bool(c[1] & LC_CUR))
        return c[0] == 1 and (density == 2 or (density == 1 and words)) and not c[1] & LC_ALONE

    def width(c, density, words):
        if c[0] == 2:
            return 0
        if named(c, density, words):
            return c[2]
        return h + 2 * pad if c[0] == 0 and c[1] & LC_CUR else h

    for density, words in ((2, True), (1, True), (1, False), (0, False)):
        # the current tab's name goes before the gaps do: it holds at none
        lg = 0 if density == 1 else Z.LEAST * fs
        ws = [width(c, density, words) for c in cells]
        least = sum(ws) + lg * max(0, n - 1 - len(lines)) + Z.GROUP * fs * len(lines)
        more = 0
        if density == 1 and words:
            # the buttons keep their words only where every tab open holds them
            cur = [ws[i] for i, c in enumerate(cells) if c[0] == 0 and c[1] & LC_CUR]
            tabs = [c[2] for c in cells if c[0] == 0 and c[2]]
            more = max(0, max(tabs) - cur[0]) if cur and tabs else 0
        if least + more <= w or density == 0:
            break
    spare = max(0, w - least)
    if text:
        gap = lg
    else:
        gap = lg + min(Z.GAP * fs - lg, spare // max(1, n - 1 - len(lines)))
    out, hair = [], []
    x = x0
    for i, c in enumerate(cells):
        if i:
            if i in lines:
                x += Z.GROUP * fs
                if i == end and not text:
                    # the end run stands at the zone's right end
                    x = max(x, x0 + w - sum(ws[end:]) - gap * (n - end - 1))
                hair.append(x - (Z.GROUP * fs + fs) // 2)
            else:
                x += gap
        cw = ws[i]
        if c[0] == 2:
            cw = spare           # a line of text takes the room left
            spare = 0
        if x + cw > x0 + w:
            out.extend([(0, -1, 0)] * (n - i))
            break
        out.append((x, cw, 1 if c[0] == 2 or named(c, density, words) else 0))
        x += cw
    k = len(tablines)
    need = sum(width(c, 0, False) for c in cells) + Z.LEAST * fs * max(0, n - 1 - k) + \
        Z.GROUP * fs * k + Z.END * fs
    return density, out, hair, need


class Page(Engine):
    """A page on the Editor's kinds hosted by a surface still on today's
    verbs (`uitree_app.Page`'s bridge): the host begins the frame, routes
    the keys and the pointer, and `paint` draws the page into its rect."""

    def __init__(self, build, host, damage, files=None, close=None, gen=False, env=None):
        Engine.__init__(self, S.decl_of(S.module_of(build)), build, host, None, damage, files, gen,
                        env)
        self.close_root = close


def page(build, host, damage, files=None, close=None, gen=False, env=None):
    """A page on the Editor's kinds: the C engine's `CEditorPage`; `gen`
    where its host draws it on the frames its gen plans (shift frames),
    `env` what its handlers' `uitree_app.env()` answers."""
    return uitree_app._engine_class(True, True)(build, host, damage, files, close, gen, env)


class BarZone:
    """The page's row lent to the shell's bar (`ui.tools(KEY, lend="bar")`),
    replayed by the engine into the bar's zone: what the bar layer asks a
    zone's owner (`BarLayer._zone_owner`) -- `draw_zone`, `zone_tap`,
    `zone_targets`, `zone_need`, `zone_gen`, `zone_opened`, `back_title` --
    answered from the page's tree.

    The bar draws its zone into its offscreen strip, outside any frame of
    the page's, so the replay begins no toolkit frame: it lays the shown
    lender's children out and draws each cell on the canvas the bar hands
    it, through `look`, the bar's look for a lent row (`bar_layer.ZoneLook`:
    a tab, an icon, a word, a line of text, a hairline, a strip's clip).
    Taps and the bar's
    key walk come back through the same layout, so a cached strip and a
    later tap agree.

    The row's rule, the engine's and no app's: its cells pack from the left
    in their order; the run of buttons at its end stands at the zone's right
    end, END short of it; a hairline closes a run of tabs and opens that end
    run. It shows its labels (a tab's name, a button's word) where the whole
    row holds them; else the tabs as icons, the current one with its name,
    and the buttons' words, where that fits at no gaps whichever tab is
    current; else the same with the buttons as icons; else icons alone,
    LEAST apart. Gaps share the room left, up to GAP, the rest before the
    end run.

    Where the icons alone do not fit at that size, the cells SHARE the zone
    (`shared`): no gap, each the zone's width over their number, never wider
    than its height and never under LEAST_W of it, so a narrow bar's cells
    are narrower and a wider bar's come back to their size with no width
    written anywhere. A shared cell is a finger's across its whole width
    and wherever on the band the tap lands, which is what a width under the
    tap floor rests on; nothing but this row may go under it. Where the
    share falls under LEAST_W, the buttons that are not the primary one go,
    one at a time from the end, into a More at the row's end, whose menu
    (`look.open_more`) holds them, each taken there as a tap takes it, the
    cells left sharing again. A tab never goes there while one fits: where
    the tabs, the primary button and the More still share too little, the
    tabs stand side by side at their size in a strip that scrolls sideways
    under a finger (`strip`, the toolkit's `ScrollRegion` and `DragTap`: a
    press there is a tap at its clean release), the current tab brought
    into it whole whenever it changes, the tab its edge cuts saying the row
    runs on. Only a row with no room for one tab beside its end run folds
    tabs into the More.

    `zone_gen` moves when the host's own generation does (`host.zone_gen`:
    a tab opened, a cart opened) or when a handler moved the page's state
    since the zone's last pass; the host (`look` where none is named)
    offers the console's values to the state in `host.head_sync`, which
    the zone runs at each pass (a strip
    re-render, a tap, the bar's key walk), never per frame, and whose
    writes the host's own generation already covers -- so a re-render that
    syncs does not owe another."""

    GAP = 5          # the widest gap between two cells, at fs 1: with a tab's pad,
                     # a labelled tab's pill ends 8 px before the next one's icon (R2-08)
    LEAST = 2        # ...the least
    GROUP = 8        # ...the least about a hairline, the line at its middle
    END = 6          # the room after the end run: with the bar's gap, its ink stands
                     # 10 px clear of the status widgets that follow (R4-26)
    # A shared cell's least width, of its height: 24 px on a band 32 tall,
    # where a 16 px icon keeps 8 px to the next and the whole cell, the
    # band's height tall, is the finger's. (21 px, which a bar had before the
    # tap floor, worked, and was narrow.) The one width under the tap floor.
    LEAST_W = (3, 4)

    # The More a row too narrow for its icons ends with: a cell as `Engine.lent` answers one.
    MORE = ("button", "more", None, "More", "more", LC_ALONE | LC_ON, None)

    def __init__(self, engine, look, site="bar", host=None):
        self.folded = ()            # the cells the last layout put in the More's menu
        self.shared = False         # the last layout's cells share the zone, no gap between them
        self.strip = None           # where the tabs scroll: their view, (x, y, w, h) in the zone's
        self._region = None         # ...its ScrollRegion and DragTap, made where a row first scrolls
        self._drag = None
        self._cur = None            # the current tab the strip last brought into view
        self._held = None           # the zone a press on the strip holds, to its release
        self.engine = engine
        self.look = look
        self.host = look if host is None else host
        self.site = site
        self.gen = 0
        self.zone_opened = False
        self._title = None
        self._vers = -1

    @property
    def zone_gen(self):
        return self.gen + getattr(self.host, "zone_gen", 0)

    @property
    def back_title(self):
        """The title the bar draws after its back chevron, the row after
        it; None: the bar's own. A new one moves `zone_gen`."""
        return self._title

    @back_title.setter
    def back_title(self, title):
        if title != self._title:
            self._title = title
            self.gen += 1

    def _row(self):
        """The shown lender's cells, the states synced first: [kind, key,
        value, label, icon, flags, action] a cell (`Engine.lent`), else None."""
        e = self.engine
        e._bind()
        if sum(e.s._ver.values()) != self._vers and self._vers >= 0:
            self.gen += 1               # a handler moved what the row reads since its last pass
        sync = getattr(self.host, "head_sync", None)
        if sync is not None:
            sync()                      # (what it moves, the host's own zone_gen moved for)
        cells = e.lent(self.site)
        self._vers = sum(e.s._ver.values())
        return cells

    def _spec(self, cells, h):
        """Each cell as the rule takes it: (kind, flags, its width named:
        the look's for a tab or a button with its label, else 0)."""
        look = self.look
        out = []
        for kind, _k, _v, label, icon, flags, _a in cells:
            named = 0
            if label and kind == "tab":
                named = look.tab_width(label, icon, h)
            elif label and kind == "button":
                named = look.word_width(label, icon, h)
            out.append((LC_KINDS[kind], flags, named))
        return out

    def _layout(self, rect):
        """[(rect, kind, key, value, label, icon, labelled, flags, action)],
        the hairlines' x and the density the row packed at (2 every label,
        1 the current tab's name, 0 icons), for the lent row in `rect`:
        the rule the engine's (`Engine.lent_place`), the widths the look's."""
        cells = self._row()
        if not cells:
            return [], [], 0
        x0, y, w, h = rect
        fs, pad = self.look.zone_scale(), self.look.tab_pad()
        spec = self._spec(cells, h)
        density, places, hair, _need = self.engine.lent_place(spec, x0, w, h, fs, pad)
        self.folded = ()
        self.strip = None
        self.shared = False
        if places and places[-1][1] < 0:
            # The cells share the zone. Where that is too little, fold from
            # the end, the current tab and a primary button (the Editor's
            # Play) last, the cells left sharing again. Before the first tab
            # would go, the tabs take a strip to scroll in, beside the
            # primary button where that leaves a tab's room, else beside the
            # More alone.
            n = len(cells)
            got = self._share(cells, list(range(n)), (), rect, fs)
            if got is not None:
                return got
            more = self._spec((self.MORE,), h)
            keep = LC_CUR | LC_PRIMARY
            order = ([i for i in range(n - 1, -1, -1) if not spec[i][1] & keep]
                     + [i for i in range(n - 1, -1, -1) if spec[i][1] & keep])
            out_of = set()
            kept = list(range(n))
            tried = False
            for i in order:
                if spec[i][0] == 0 and not tried:
                    tried = True
                    got = self._scrolled(cells, spec, kept, out_of, more, rect, fs, pad)
                    if got is None:
                        tabs = [j for j in kept if spec[j][0] == 0]
                        got = self._scrolled(cells, spec, tabs, set(range(n)) - set(tabs), more,
                                             rect, fs, pad)
                    if got is not None:
                        return got
                out_of.add(i)
                kept = [j for j in range(n) if j not in out_of]
                density, places, hair, _need = self.engine.lent_place(
                    [spec[j] for j in kept] + more, x0, w, h, fs, pad)
                if places[-1][1] >= 0:
                    break
                got = self._share(cells, kept, out_of, rect, fs)
                if got is not None:
                    return got
            self.folded = [cells[j] for j in range(n) if j in out_of]
            cells = [cells[j] for j in kept] + [self.MORE]
        out = []
        for c, (x, cw, labelled) in zip(cells, places):
            if cw < 0:
                break
            out.append(((x, y, cw, h), c[0], c[1], c[2], c[3], c[4], bool(labelled), c[5], c[6]))
        return out, hair, density

    def least(self, h):
        """A shared cell's least width on a band `h` tall (LEAST_W)."""
        return h * self.LEAST_W[0] // self.LEAST_W[1]

    def _share(self, cells, kept, out_of, rect, fs):
        """The cells `kept` (the rest folded, `out_of`, a More with them
        then) sharing the zone: `_layout`'s answer, or None where a share
        is under the least width (or the row holds a line of text, which
        shares nothing). Each cell is the zone's width over their number,
        its height at most; the room left stands before the end run, a
        hairline in it where it holds one."""
        x0, y, w, h = rect
        row = [cells[j] for j in kept] + ([self.MORE] if out_of else [])
        n = len(row)
        if not n:
            return None
        for c in row:
            if c[0] == "text":
                return None
        cw = min(h, w // n)
        if cw < self.least(h):
            return None
        end = n
        while end > 0 and row[end - 1][0] == "button":
            end -= 1
        spare = w - cw * n
        out, hair = [], []
        x = x0
        for i, c in enumerate(row):
            if i == end and 0 < end:
                if spare >= 4 * fs:
                    hair.append(x + (spare - fs) // 2)
                x += spare
            out.append(((x, y, cw, h), c[0], c[1], c[2], c[3], c[4], False, c[5], c[6]))
            x += cw
        self.shared = True
        self.folded = [cells[j] for j in range(len(cells)) if j in out_of]
        return out, hair, 0

    def _scrolled(self, cells, spec, kept, out_of, more, rect, fs, pad):
        """The row with its tabs in a strip that scrolls, where the cells
        `kept` (the rest folded, `out_of`) are a run of tabs and then an end
        run that leaves a tab's room: `_layout`'s answer, or None. The end
        run stands as icons at the zone's right end, a More with it where
        anything folded; the tabs stand as icons side by side from the
        zone's start, moved by the strip's offset."""
        x0, y, w, h = rect
        lead = 0
        while lead < len(kept) and spec[kept[lead]][0] == 0:
            lead += 1
        tail = kept[lead:]
        if lead < 2 or any(spec[j][0] != 1 for j in tail):
            return None
        end = [(1, spec[j][1], 0) for j in tail] + (list(more) if out_of else [])
        _d, places, hair, _need = self.engine.lent_place([(0, LC_CUR, 0)] + end, x0, w, h, fs, pad)
        if places[-1][1] < 0:
            return None
        view = (x0, y, (places[1][0] - self.GROUP * fs if end else x0 + w) - x0, h)
        if view[2] < h:
            return None
        region = self._region
        if region is None:
            region = self._region = _ud.ScrollRegion(horizontal=True)
            self._drag = _ud.DragTap(region)
        at, cur = [], None
        x = 0
        for j in kept[:lead]:
            if spec[j][1] & LC_CUR:
                cur = (x, h, cells[j][2])
            at.append((x, h))
            x += h
        region.set(view, x)
        if cur is not None and cur[2] != self._cur:
            self._cur = cur[2]
            region.scroll_to_show(cur[0], cur[1])
        self.strip = view
        self.folded = [cells[j] for j in range(len(cells)) if j in out_of]
        out = []
        for j, (tx, cw) in zip(kept[:lead], at):
            tx += x0 - region.offset
            if tx + cw > x0 and tx < x0 + view[2]:
                c = cells[j]
                out.append(((tx, y, cw, h), c[0], c[1], c[2], c[3], c[4], False, c[5], c[6]))
        tail_cells = [cells[j] for j in tail] + ([self.MORE] if out_of else [])
        for c, (tx, cw, _l) in zip(tail_cells, places[1:]):
            out.append(((tx, y, cw, h), c[0], c[1], c[2], c[3], c[4], False, c[5], c[6]))
        return out, hair, 0

    def draw_zone(self, cv, zone):
        cells, hair, density = self._layout(zone)
        look = self.look
        for x in hair:
            look.draw_line(cv, x, zone)
        strip = self.strip
        if strip is not None:
            # the tabs, cut at their strip's edges
            look.strip_begin(cv, strip)
            for r, kind, _key, _v, label, icon, labelled, flags, _a in cells:
                if kind == "tab":
                    look.draw_tab(cv, r, bool(flags & LC_CUR), label, icon, labelled, False)
            look.strip_end(cv)
        for r, kind, _key, _v, label, icon, labelled, flags, _a in cells:
            if kind == "tab":
                if strip is not None:
                    continue
                look.draw_tab(cv, r, bool(flags & LC_CUR), label, icon, labelled, density == 2)
            elif kind == "text":
                look.draw_text(cv, r, label)
            elif labelled:
                look.draw_word(cv, r, label, icon, bool(flags & LC_PRIMARY), bool(flags & LC_MARKED))
            else:
                look.draw_icon(cv, r, icon, bool(flags & LC_ON), bool(flags & LC_PRIMARY),
                               bool(flags & LC_MARKED))

    def zone_targets(self, zone):
        cells = self._layout(zone)[0]
        strip = self.strip
        out = []
        for c in cells:
            r = c[0]
            if c[1] == "tab" and strip is not None:
                # a tab in the strip: what shows of it, where that is half or more
                x0 = max(r[0], strip[0])
                x1 = min(r[0] + r[2], strip[0] + strip[2])
                if 2 * (x1 - x0) < r[2]:
                    continue
                r = (x0, r[1], x1 - x0, r[3])
            if c[1] != "text":
                out.append(r)
        return out

    def zone_need(self, h):
        """The narrowest zone at band height `h` whose row holds every cell
        as icons, the current tab widened by its pad, at the least gaps."""
        cells = self._row()
        if not cells:
            return 0
        return self.engine.lent_place(self._spec(cells, h), 0, 0, h, self.look.zone_scale(),
                                      self.look.tab_pad())[3]

    def zone_least(self, h):
        """The narrowest zone at band height `h` whose row holds every cell
        at its least width (`_share`); None where it holds a line of text."""
        cells = self._row()
        if not cells:
            return 0
        for c in cells:
            if c[0] == "text":
                return None
        return len(cells) * self.least(h)

    def box(self, key, value=None, zone=None):
        """Where the cell for `key` (a tabs' `value`) stands in `zone`, or None."""
        for c in self._layout(zone)[0]:
            if c[2] == key and (value is None or c[3] == value):
                return c[0]
        return None

    def zone_tap(self, px, py, zone):
        """A tap in the zone: the cell under it, a gap's half to either
        neighbour, activated through the engine. A press on the tabs' strip
        is held for `zone_drag` where the look holds it (`look.hold`: a
        pointer is down there, no key's confirm): a drag scrolls the strip,
        a clean release is the tap."""
        cells = self._layout(zone)[0]
        strip = self.strip
        if strip is not None and strip[0] <= px < strip[0] + strip[2] \
                and strip[1] <= py < strip[1] + strip[3] and self.look.hold(self, px, py):
            self._drag.frame(px, py, True, True)
            self._held = zone
            return True
        return self._take(cells, px, py)

    def zone_drag(self, px, py, down, dt_ms=None):
        """A sample of the press `zone_tap` held on the strip, in the zone's
        coordinates: 0 while it holds still, 1 where it moved the strip, 2
        at its release, the tab under a clean tap taken."""
        zone = self._held
        region = self._region
        if zone is None or region is None:
            self._held = None
            return 2
        was = region.offset
        tap = self._drag.frame(px, py, False, down, 4 * self.look.zone_scale() + 2, dt_ms)
        if region.offset != was:
            self.gen += 1
        if down:
            return 1 if region.offset != was else 0
        self._held = None
        region.stop()
        if tap is not None:
            self._take(self._layout(zone)[0], tap[0], tap[1])
        return 2

    def _take(self, cells, px, py):
        strip = self.strip
        hit = None
        for i, c in enumerate(cells):
            x, y, w, h = c[0]
            lo = x if i == 0 else (cells[i - 1][0][0] + cells[i - 1][0][2] + x + 1) // 2
            hi = x + w if i == len(cells) - 1 else (x + w + cells[i + 1][0][0] + 1) // 2
            if strip is not None:
                # a tab is taken in its strip, the end run past it
                if c[1] == "tab":
                    lo, hi = max(lo, strip[0]), min(hi, strip[0] + strip[2])
                else:
                    lo = max(lo, strip[0] + strip[2])
            # (a shared cell is the finger's wherever on the band the tap lands)
            if lo <= px < hi and (self.shared or y <= py < y + h):
                hit = c
                break
        if hit is None or hit[1] == "text":
            return False
        if hit[2] == "more" and hit[8] is None:
            self.open_more(hit[0])
        else:
            self.activate(hit[1], hit[2], hit[3], hit[8])
        return True

    def open_more(self, rect):
        """The More's menu, hung from its cell `rect` (the zone's
        coordinates): a row a folded cell, its name and icon, taken as a tap
        on it takes it."""
        rows = []
        for kind, key, value, label, icon, _flags, act in self.folded:
            if kind != "text":
                rows.append((label, icon, _Take(self, kind, key, value, act)))
        self.look.open_more(rows, rect)

    def activate(self, kind, key, value, act):
        """A cell taken (a tap, the bar's keys): a tab writes its value and
        runs the tabs' `on=` (the current tab again too); a button runs its
        action where it is on."""
        e = self.engine
        e._bind()
        self.zone_opened = False
        if kind == "tab":
            old = e.s._v[key]
            if old != value:
                e.s._v[key] = value
                e.s._ver[key] += 1
                S._trace("state", key, "%r -> %r   (from the bar)" % (old, value))
            self.zone_opened = True
            if act is not None:
                e.run_action(act, (), "tabs %r on the bar" % key)
        elif act is not None:
            was, _NOW.app = _NOW.app, e
            try:
                on = e.can_act(act)
            finally:
                _NOW.app = was
            if on:
                e.run_action(act, (), "button %r on the bar" % key)
        self._row()
