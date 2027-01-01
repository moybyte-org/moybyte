# Map (grep -n a name to jump there):
#   CEngine            uitree_app.Engine with its frame, focus and hints in C
#   CEngine.lower      the checked tree into the C store, one build call a node and a prop
#   CEngine.committed  the commit's writes pushed to C's slots
#   CEngine.offer      a host's values outside a handler, diffed against C's slots
#   CEngine.paint      one frame: one call into C, then the events it queued
#   EngineGap          a kind, prop or form the C engine does not draw yet
#   CPage              a hosted page (uitree_app.Page) on the C engine
#   CEditorEngine      the Editor's kinds (uitree_editor.Engine), placed by the engine's layout
#   CEditorPage        a hosted page on them (uitree_editor.Page)
"""The UI tree on the C engine (native/moy_uitree): the app's build function
runs through `uitree.Builder` (the checks only Python can make: names,
keys, a source's Python type), the built tree is lowered into the engine's
store, whose compiler takes every template and condition and refuses a
mistake with the contract's code, and each frame is one call into C that
walks it through the toolkit's verbs. The engine computes the derives, a
work's due= and an action's when=. Python runs for handlers only: the
commit's writes are pushed to C's slots at its end, a host's values are
diffed against them (`offer`), and the engine's own
writes (a toggle, a list's cursor) are pulled back before any handler
runs."""

import struct
from array import array
import sys

from moy_input import SHIFT as _SHIFT, CTRL as _CTRL, MODS_AT as _MODS_AT
import moy_ui as _C
import ui_draw as _D
import layout_base as _lb

import uitree as S
from uitree_app import Engine, Page
import uitree_aot as _aot

try:
    from moy_uitree import Engine as _New        # the board's module, or the host's face of it
except ImportError:         # pragma: no cover - a tier with no engine
    _New = None


def _fn_ref(mod, fn, what):
    """Function `fn` of module `mod` as a compiled page names it: its name,
    or "NAME[i]" where it stands in a tuple the module names."""
    name = getattr(fn, "__name__", "")
    if getattr(mod, name, None) is fn:
        return name
    for k, v in sorted(vars(mod).items()):
        if type(v) is tuple and fn in v:
            return "%s[%d]" % (k, v.index(fn))
    raise _aot.Refused("%s%r is not a function of its module" % (what, fn))


def _fn_at(mod, ref):
    """The function `_fn_ref` named."""
    if ref.endswith("]"):
        name, _, i = ref[:-1].partition("[")
        return getattr(mod, name)[int(i)]
    return getattr(mod, ref)


def _in_modal(n):
    """Whether node `n` stands in a popover or a dialog."""
    p = n.parent
    while p is not None:
        if p.kind in ("popover", "dialog"):
            return True
        p = p.parent
    return False


def _list_model(n):
    """The model of the list node `n` stands in the body of (a rows list's,
    or a table's whose rows it draws), else None."""
    p = n.parent
    while p is not None:
        if p.kind in ("rows", "table"):
            return p.l["model"]
        p = p.parent
    return None


def _stirs(i):
    """Whether the frame's input holds anything a canvas's keys= could take:
    a key typed, a button held or pressed. A quiet frame asks the engine for
    nothing (its focused key is a new string each time)."""
    if getattr(i, "typed", 0):
        return True
    try:
        return i.any_held() or i.any_pressed()
    except AttributeError:
        return True


def _role_key(ev):
    """The role key a pressed key event is (`uit_role_keys`' key, as the run
    face's `role_key_of`): the byte it types, a Ctrl+letter's control byte,
    or for a key that types none its event with Shift alone kept (F2,
    Shift+F10, the Menu key); 0 for an Alt or Super chord."""
    code, mods = ev & 0xFFFF, (ev >> 16) & 0xFF
    if code >= 0x100:
        return code | ((mods & 2) << 16)
    if mods & 12:
        return 0
    if mods & 1:
        return code & 0x1F if "a" <= chr(code | 0x20) <= "z" else 0
    return code


def _cells(t, rows):
    """Model `t`'s `rows` as the engine takes them (uit_set_model): each
    cell's text, NUL-terminated, row by row."""
    cells = []
    add = cells.append
    for r in rows:
        d = r._f
        for f, k in t.wire:
            c = d[f]
            if k == 0:
                add(c)
            elif k == 2:
                add("1" if c else "0")
            elif k == 3 or k == 5:
                add(repr(c) if c is not None else "")
            else:
                add(str(c))
    return ("\0".join(cells) + "\0").encode("utf-8") if cells else b""


class _NoDamage:
    def all(self):
        pass


def _no_page():
    pass


def text_now(decl, src):
    """Template `src` over `decl`'s state at its declared values, rendered by
    the engine (an app's title, which the console registers before any page
    opens)."""
    eng = CEngine(decl, _no_page, None, None, _NoDamage())
    try:
        x = eng._made()
        return x.expr_text(eng._ck(x.expr(src, 0), "the template %r" % src, decl.app.where if decl.app else None))
    finally:
        eng.forget()


class EngineGap(S.UIError):
    """What the C engine does not draw yet, by name: never drawn wrong."""

    def __init__(self, what):
        S.UIError.__init__(self, "E00", "the C engine does not draw %s yet" % what,
                           fix="leave it out of the page: the C engine refuses it by name")


# the engine's numbers (native/moy_uitree/moy_uitree.h)
BOOL, INT, NUM, TEXT, ENUM, ROWOF, MODEL = 1, 2, 3, 4, 5, 6, 7
OPTIONAL = 0x80             # UIT_OPTIONAL: or'ed into a state's type, an optional one (ui.opt)
EV_NONE, EV_ACTION, EV_WRITE, EV_CELL, EV_DOC, EV_CELLS = 0, 1, 2, 3, 4, 5
F_DESK, F_ON_BAR, F_BAND, F_BARE, F_TRACE, F_UP, F_DOWN, F_GEN = 1, 2, 4, 8, 16, 32, 64, 128
F_PAGES_SHIFT = 8
F_PLACE = 1 << 20
F_BAR = 1 << 17          # the page is a bar (`Page.bar`): one icon size across it
F_COLUMN = 1 << 18       # the host's pages read as rows (`AppHost.column`): a wide one's stand in a column
OWE = 1 << 16
A_HOOK, A_ROLE_CONFIRM, A_ROLE_BACK, A_SHIFT_ENTER, A_ARROWS_V, A_ARROWS_H, A_APP_BACK = 1, 2, 4, 16, 64, 128, 256
A_ROLE_MORE, A_ROLE_MENU = 32, 512     # the more and menu roles: a pad's Y and X, the M key
# the verbs' roles, whose keys the engine binds per input (uit_role_keys)
_VERB_ROLES = {"role:rename": 1024, "role:new": 2048, "role:duplicate": 4096,
               "role:delete": 8192, "role:search": 16384,
               "role:swipe_left": 32768, "role:swipe_right": 65536}
PAD_X, PAD_Y = 1, 2                    # uit_role_keys' pad bits
INPUTS = ("keys", "tdeck", "pad", "touch")
# the size classes a handler and a derive read (`uitree._ref`'s @desk...), by their bits: 4 the
# desk, 2 wide (as C's: the content 4:3 or wider), 1 touch
_CLASSES = tuple(("desk" if b & 4 else "handheld", "wide" if b & 2 else "tall") + (("touch",) if b & 1 else ())
                 for b in range(8))
_KINDS = {"page": 1, "group": 2, "label": 3, "info": 4, "link": 5, "button": 6, "toggle": 7,
          "rows": 8, "dialog": 9, "seg": 10, "slider": 11, "field": 12, "empty": 13,
          "progress": 14, "text_view": 15,
          "scroll": 16, "menu": 17, "item": 18, "split": 19,
          "canvas": 20, "tabs": 21, "switch": 22, "case": 23, "table": 24, "col": 25, "foot": 26,
          "cards": 27, "card": 28, "picture": 29, "popover": 30,
          "tools": 31, "row": 32, "status": 33, "text_editor": 34, "panes": 35, "pane": 36,
          "slot": 37, "panel": 38, "lent": 39, "rule": 40, "note": 41, "grid": 42,
          "bubble": 43, "month": 44, "toast": 45, "cells": 46, "stepper": 47, "hints": 48, "items": 49}
# the placed kinds: a page the engine's layout places holds them (`CEditorPage`); a
# `tools` that lends its row (`lend=`) stands on any page, drawn at the site it lends to
_PLACED_KINDS = ("tools", "row", "status", "text_editor", "panes", "pane", "slot", "panel", "lent")
_PANE_KINDS = ("panes", "pane")
# the props a node's lowering passes over: a list's model and a dialog's buttons are its head, and a
# page's arg= is the front end's (`uitree.Builder.page_arg`)
_HEAD = {"rows": ("model",), "table": ("model",), "cards": ("model",), "dialog": ("buttons",), "page": ("arg",)}
_KIND_NAMES = dict((v, k) for k, v in _KINDS.items())
_KIND_NAMES[len(_KINDS) + 1] = "cycle"          # UIT_KINDS: a seg of the cycle look
_BOUND = ("toggle", "seg", "slider", "field", "text_view", "tabs", "cells", "hints", "items")       # a two-way control: bound to the state of its key
_LIT_ONLY = {"seg": ("values", "words", "model", "labels"), "text_view": ("name",),
             "switch": ("name",), "case": ("v",), "tabs": ("labels", "values", "model")}    # a switch's and a case's: in their keys   # what the Builder keeps beside a node's props
_TYPED = "typed in "
_DOC = "#doc"               # a document's model: its state's name and this
LOWERED = "lowered"         # an engine's root once its page is in the store: the Python tree is gone
_BARE = {}                  # every table of a page that is let go (`CEngine.forget`): never written
E_CHECK = -6                # UIT_E_CHECK: a mistake the contract names, its code `error_code()`
E_GAP = -3                  # UIT_E_KIND: what this engine does not draw yet


class _PaneNode(S.Node):
    """A lowered panes or pane node: `aux` its node in the store."""
    __slots__ = ()


def _pane_node(n, parent):
    """A panes or pane node's stand-in once its page is lowered: its
    key, props and the panes it holds, for what the Editor's front end asks
    of a pane (its tabs on offer, its name, its held size's state); the
    layout is the engine's."""
    m = _PaneNode(n.kind, n.key, n.where)
    m.p, m.l, m.src = n.p, n.l, n.src
    if parent is not None:
        m.parent = parent
        parent.kids.append(m)
    return m


class CEngine(Engine):
    """`uitree_app.Engine` with the frame in C: the build, the checks and the
    handlers stay Python's (`uitree.Builder`, `uitree_app.Engine`)."""

    PLACED = False          # the page is stacked by the engine's layout (uit_set_placed)
    _dues = None            # a work's name -> its due= in the store (`uit_expr`), where the app has works
    compiled = None         # a cart's root page's blob, which its host found (`uitree_aot.cart_blob`)...
    names = None            # ...and the names its functions are found by (`uitree_aot.Names`)
    _band_extra = ""        # the items its host adds to the band before Back, NUL-separated
    _role_ev = 0            # the key event the last frame's keys held (a role key fires on a press)
    th = None               # the theme's colours the last frame drew in
    unit = 0                # a placed page's unit, the host's (0: the engine's own)
    scale = 0               # the scale its spacing is drawn at, the host's (0: layout_base.scale's)
    # A host's own pictures: fn(node, pic, r), `_pic`'s contract, in place of the engine's
    # decoded ones (the console's home draws its covers so); set before the page opens.
    pictures = None
    # A page its host keeps from its first open for the board's life (Settings' rows):
    # its store's blocks are MOY_LIFE_BOARD's (uit_new); set before the page opens.
    lasting = False

    def __init__(self, *a, **k):
        Engine.__init__(self, *a, **k)
        self._c_init()

    def _c_init(self):
        if _New is None:
            raise EngineGap("on a tier with no moy_uitree")
        self._x = None          # the store: made at the first open (`_made`), so a page never opened holds none
        self._shut = False      # closed (`close`): the store keeps its lowered page and no visit
        self.owes = False       # the last frame drew before what it shows moved: a band its
                                # own focus moved past (OWE), or actions run after it drew
        self._ahead = None      # (the page function, its tree) built a frame before it is lowered (`_step`)
        self._lowered = None    # the page function whose tree the store holds
        self._slot, self._names, self._types, self._pushed = {}, [], [], {}
        self._rows_pushed = {}  # a model's rows as the engine holds them (`_push`)
        self._clean = -1        # the versions' sum when the last commit had pushed every one
        self._draws, self._drawing = {}, False
        self._canvas_keys = {}          # a canvas's key -> (its keys= function, the model of the list it stands in or None)
        self._grounds = {}      # a canvas's ground= role, by its node
        self._row_clip = array("i", [0, 0, 0, 0])     # a list row's canvas's clip (`_draw`)
        self._docs = {}         # a document's state -> the document the store holds (`_push`)
        self._offer = None      # (the dict, its size, its keys, their slots, moved, its models) `offer` last looked up
        self._pn = {}           # a panes or pane node -> its stand-in (`_pane_node`)
        self._pn_roots = None   # ...the outermost panes' nodes, found at the first frame
        self._pointers = []     # (key, its pointer= action, the model of the list it stands in or None,
                                # whether it stands in a popover or a dialog) of each canvas a pointer is routed to
        self._at = None         # where the finger that holds it last was
        self._held = None       # (key, action, rect, row): the canvas a press holds until its release
        self._pop_lists = {}    # a popover's key -> (model, cur) of the list the arrows walk in it
        self._loaded = False    # the store came from a compiled page whose build is not yet counted
        self._units = b""       # the nodes bound to a unit, int16 each (`uit_live`)...
        self._unit_names = ()   # ...and each one's unit
        self._page_at = None    # where the lowered page is written (N10)
        self._lend_at = {}      # a lent row's node -> its line (L03 names the second)
        self._live = None       # the units mask uitree.LIVE was made from; None: never made here

    def band_extra(self, items):
        """The band's items its host adds before its way back, (verb, text, ...):
        a desk pane's ("F6", "Next pane")."""
        self._band_extra = "".join([t + "\0" for t in items])
        if self._x is not None:
            self._x.band_extra(self._band_extra)

    def _made(self):
        """The store, made and declared at the first way in that needs it."""
        x = self._x
        if x is None:
            self._x = x = _New(self.lasting)
            x.run(S.RUN_HANDLER, -1)    # an engine that acts runs the app's code: a handler's, a hook's
            x.set_app(2 if self.decl.game else 1 if S._is_cart(self.decl.module) else 0)
            if self.PLACED:
                x.set_placed(1)
            if self._band_extra:
                x.band_extra(self._band_extra)
            self._slot, self._names, self._types, self._pushed = {}, [], [], {}
            self._rows_pushed = {}  # a model's rows as the engine holds them (`_push`)
            self._clean = -1
            self._docs = {}
            self._offer = None
            self._drawing = False
            self._classes_b = -1     # the size classes' bits `classes` holds (`paint`)
            self._bind()            # the module's state holds this engine's values before any is pushed
            if not self._load(x):
                self._declare()
        return x

    def _load(self, x):
        """The first page's compiled blob (uitree_aot), where the image has
        one: the store filled with no declaration, build or lowering call. A
        blob this front end does not take is said once and the page built."""
        blob = self.compiled if self.compiled is not None else _aot.blob_for(self.pages[0])
        if blob is None:
            return False
        try:
            _aot.load(self, x, blob)
        except _aot.Refused as e:
            print("uitree: %s: compiled page refused (%s); built" % (_aot.key(self.pages[0]), e))
            return False
        self._lowered, self._loaded = self.pages[0], True
        return True

    def home(self):
        """What names the first page's functions: its module, or a cart's
        namespace."""
        return self.names if self.names is not None else sys.modules[_aot._module(self.pages[0])]

    def _built_as_loaded(self):
        self.builds += 1
        was, S._NOW.app = S._NOW.app, self
        try:
            S._trace("build", getattr(self.pages[0], "__name__", "page"), "page (builds %d)" % self.builds)
        finally:
            S._NOW.app = was

    def close(self):
        """The visit is over and its host goes on holding the page (Settings'
        rows, a running game's): the store frees what the visit made and
        keeps the declarations, the lowered page and each slot's value, so
        the next open draws with no build and pushes only the state that
        moved since. A host that is done with a page until it is opened again
        forgets it (`forget`)."""
        Engine.close(self)
        if self._x is not None:
            self._x.close()
            self._shut = True

    def forget(self):
        """The store let go whole, as a page that is left does (kept, each page
        ever opened held 1 to 11 KB of the kernel's region until the restart):
        the next open, or a frame with no open first, loads it again, the state
        as Python holds it."""
        Engine.forget(self)
        x, self._x = self._x, None
        self.pics = None            # the store's picture body goes with it
        if x is not None:
            x.free()
        self._lowered, self._shut, self._ahead = None, False, None
        # What binds the module to the store goes with it: kept, it would stand until the next
        # open replaced it, and split the heap at each visit.
        self._names = self._types = self._acts = self._pointers = self._unit_names = ()
        self._slot = self._pushed = self._rows_pushed = self._aidx = self._docs = _BARE
        self._draws = self._grounds = self._canvas_keys = self._pop_lists = self._pn = self._lend_at = _BARE
        self._offer = self._pn_roots = self._dues = self._page_at = None
        self._units = b""
        self.cv = self.th = None    # the last frame's, a closed window's
        if self._ui is not None:
            self._ui.let_go()

    def gone(self):
        """Whether it holds no store: not opened yet, or let go since (`forget`)."""
        return self._x is None

    def _resume(self):
        """A frame or a call on a closed page with no open first: the visit
        goes on from the state as Python holds it, its focus kept, no hook run."""
        self._shut = False
        self._bind()
        self.committed()

    def runs(self, what, node=-1):
        """Enter `what` (S.RUN_*): the store keeps what runs, and answers
        the run rules by it (`gate`)."""
        x = self._x
        return x.run(what, node) if x is not None else S.Builder.runs(self, what, node)

    def gate(self, op, k):
        """Op `op` on `k` now, as the store answers it (uit_write, uit_read,
        uit_command): None, or its refusal (code, what, expected, found, fix)."""
        x = self._x
        if x is None:
            return S.Builder.gate(self, op, k)
        if op == S.OP_WRITE or op == S.OP_READ:
            slot = self._slot.get(k)
            if slot is None:
                return None
            r = x.write(slot) if op == S.OP_WRITE else x.read(slot)
        else:
            r = x.command(op, k)
        if r >= 0:
            return None
        return x.error_code(), x.error(), "", "", x.error_fix()

    def _ck(self, r, what, where=None):
        if r < 0:
            self._fail(r, what, where)
        return r

    def _fail(self, r, what, where):
        """A refusal of C's: a mistake the contract names (UIError, its code), or
        what this engine does not draw yet (EngineGap)."""
        if r == E_CHECK:
            code = self._x.error_code()
            raise S.UIError(code, "%s: %s" % (what, self._x.error()), where=where or ("?", 0),
                            fix=self._x.error_fix() or None)
        raise EngineGap("%s (%s)" % (what, self._x.error()))

    # -- declarations ----------------------------------------------------------

    def _declare(self):
        x, st = self._x, self.s
        for name, decl in st._t.items():
            vals = None
            t = decl.base if type(decl) is S.Opt else decl     # absent while it holds None (`_push`)
            if t is S.BOOL:
                ty = BOOL
            elif t is S.INT:
                ty = INT
            elif t is S.NUM:
                ty = NUM
            elif t is S.TEXT or t is S.IMAGE:
                ty = TEXT       # an image: its repr ("own:KEY"), which a card's image= hands the front (`_pic`)
            elif isinstance(t, S.Model):
                ty = MODEL
            elif isinstance(t, S.RowOf):
                ty = ROWOF
            elif type(t) is S.Enum:
                ty, vals = ENUM, "\0".join(t.values).encode("utf-8")
            elif type(t) is S.Doc:
                # what templates read of a document (DOC_FIELDS) is one row of a model of its
                # own, the state a row_of of it (`{code.line}`), which the engine writes from the
                # document the state holds (`uit_set_doc`)
                self._ck(x.state(name + _DOC, MODEL, None), "state " + name)
                self._names.append(name + _DOC)
                self._types.append(_DOC)
                ty = ROWOF
            else:
                raise EngineGap("state %s of %r" % (name, t))
            if type(decl) is S.Opt:
                ty |= OPTIONAL
            self._slot[name] = self._ck(x.state(name, ty, vals), "state " + name)
            self._names.append(name)
            self._types.append(decl)
        for name, t in st._t.items():
            if isinstance(t, S.Model):
                fields = t.order
                types = bytes([self._ftype(t.fields[f], name) for f in fields])
                self._ck(x.model(self._slot[name], "\0".join(fields).encode("utf-8"), types,
                                 fields.index(t.key)), "model " + name)
                for i, f in enumerate(fields):
                    if type(t.fields[f]) is S.Enum:
                        self._ck(x.field_enum(self._slot[name], i, "\0".join(t.fields[f].values).encode("utf-8")),
                                 "model %s field %s" % (name, f))
            elif isinstance(t, S.RowOf):
                x.row_of(self._slot[name], self._slot[t.model])
            elif type(t) is S.Doc:
                fields = ("doc",) + S.DOC_ORDER
                types = bytes([TEXT] + [self._ftype(S.DOC_FIELDS[f], name) for f in S.DOC_ORDER])
                m = self._slot[name] - 1
                self._ck(x.model(m, "\0".join(fields).encode("utf-8"), types, 0), "doc " + name)
                x.row_of(self._slot[name], m)
                self._docs[name] = None             # the document the store holds (`_push`)
        for name, tab in self.decl.labels.items():
            keys = "\0".join([str(k) for k in tab]).encode("utf-8")
            words = "\0".join([str(tab[k]) for k in tab]).encode("utf-8")
            self._ck(x.labels(name, keys, words), "labels " + name)
        for name, (src, kind, where) in st._dsrc.items():
            self._ck(x.derive(self._slot[name], src, kind == "tmpl"), "derive " + name, where)
        self._acts = list(self.actions.values())
        self._aidx = {}
        for a in self._acts:
            flags = (A_HOOK if a.hook else 0) | (A_ROLE_CONFIRM if "role:confirm" in a.keys else 0) | (
                A_ROLE_BACK if "role:back" in a.keys else 0) | (A_SHIFT_ENTER if S.SHIFT_ENTER in a.keys else 0) | (
                A_ARROWS_V if {"role:up", "role:down"} & set(a.keys) else 0) | (
                A_ARROWS_H if {"role:left", "role:right"} & set(a.keys) else 0) | (
                A_APP_BACK if self.decl.app is not None and self.decl.app.back == a.name else 0) | (
                A_ROLE_MORE if "role:more" in a.keys else 0) | (A_ROLE_MENU if "role:menu" in a.keys else 0)
            for k in a.keys:
                flags |= _VERB_ROLES.get(k, 0)
            off = {"hide": 1, "grey": 2}.get(getattr(a, "off", None), 0)
            self._aidx[a.name] = self._ck(x.action(
                a.name, a.label or "", a.hint if isinstance(a.hint, str) else "", a.when_src, off, flags,
                a.letters, a.icon or ""), "action " + a.name, a.where)
            if a.row is not None:
                self._ck(x.action_row(self._aidx[a.name], self._slot[a.row]), "action %s row=" % a.name)
            if a.chars:
                self._ck(x.action_chars(self._aidx[a.name], a.chars), "action %s chars=" % a.name)
        works = self.decl.works
        self._dues = {} if works else None
        for name, w in works.items():
            self._dues[name] = self._ck(x.expr(w.due_src, 1), "work %s due=" % name, w.where)
        ad = self.decl.app
        if ad is not None and ad.title() is None:      # a template: compiled, its mistakes the engine's
            self._ck(x.expr(ad.title_src, 0), "ui.app title", ad.where)
        for name in self._names:
            self._push(name)

    @staticmethod
    def _ftype(t, model):
        for k, v in ((S.BOOL, BOOL), (S.INT, INT), (S.NUM, NUM), (S.TEXT, TEXT), (S.IMAGE, TEXT)):
            if t is k:
                return v
        if type(t) is S.Enum:
            return TEXT         # a field of an enum: its value's text
        raise EngineGap("a field of %r in model %s" % (t, model))

    # -- state across the line --------------------------------------------------

    def derived(self, name):
        """Derive `name` now: the engine's value, over the state the
        handler's writes so far moved (pushed first)."""
        self.committed()
        x = self._made()
        x.derive_settle()
        slot = self._slot[name]
        if self.s._t[name] is S.BOOL:
            return x.get_int(slot) != 0
        return x.get_text(slot)

    def derive_reads(self, name):
        """The states derive `name` reads itself (the trace's "from")."""
        names = self._names
        return tuple(names[i] for i in self._made().derive_reads(self._slot[name]))

    def can_act(self, a, row=None):
        """Action `a` is on: live, its when= holding in the engine, a row to act on."""
        if not a.ready(row):
            return False
        return a.when_src is None or self._made().action_holds(self._aidx[a.name]) == 1

    def due(self, w):
        """Work `w`'s due= holds now, in the engine."""
        return self._made().expr_holds(self._dues[w.name]) == 1

    def _push(self, name):
        x, st = self._x, self.s
        slot = self._slot.get(name)
        if slot is None:            # a document's model: pushed with its state
            self._pushed[name] = 0
            return
        if name in st._derive:      # the engine's own: computed, never pushed
            self._pushed[name] = st._ver.get(name, 0)
            return
        t, v = self._types[slot], st._v[name]
        if t is S.Doc or type(t) is S.Doc:
            self._pushed[name] = st._ver.get(name, 0)
            self._hold_doc(name, v)
            return
        self._pushed[name] = st._ver.get(name, 0)
        if type(t) is S.Opt:
            if v is None:
                x.set_absent(slot)
                return
            t = t.base
        if isinstance(t, S.Model):
            was, n = self._rows_pushed.get(name), len(v)
            h = self._offer_held.get(name)      # where an offer moved them (`S._offered`)
            at = h[4] if h is not None and h[0] is v and h[3] is was and was is not None else None
            if at is None:
                self._ck(x.set_model(slot, n, _cells(t, v)), "model " + name)
            elif n > len(was):      # rows after the engine's own: theirs alone encoded
                self._ck(x.model_append(slot, n - at, _cells(t, v[at:])), "model " + name)
            else:                   # one row in place of its own
                self._ck(x.model_row(slot, at, _cells(t, v[at:at + 1])), "model " + name)
            self._rows_pushed[name] = v
            self._drain()
        elif t is S.BOOL or t is S.INT:
            x.set_int(slot, int(bool(v)) if t is S.BOOL else int(v))
        elif t is S.NUM:
            x.set_num(slot, float(v))
        else:
            x.set_text(slot, "" if v is None else str(v))

    def _hold_doc(self, name, d):
        """Document state `name`'s store holds document `d` (its value): the engine draws it,
        takes its keys and writes the fields its templates read."""
        self._docs[name] = d
        self._ck(self._x.set_doc(self._slot[name], d), "doc " + name)

    def _docs_held(self):
        """Each document state whose value is another document since its store took one (a
        handle's, adopted) held again."""
        st = self.s
        for name in self._docs:
            if self._docs[name] is not st._v[name]:
                self._hold_doc(name, st._v[name])

    def offer(self, got):
        """`Engine.offer` with the store's diff in C (`uit_offer_*`): each
        value compared with its slot's, written and the frame damaged where
        they differ, the mirror moved for those alone. A model's rows are
        Python's (`Engine.offer`), pushed by the commit that follows."""
        x = self._x
        if x is None or self._shut:
            return Engine.offer(self, got)          # the store takes them at the next open
        self._bind()
        st = self.s
        o = self._offer
        if o is None or o[0] is not got or o[1] != len(got):    # another dict, or a name joined
            keys = tuple(k for k in got if not isinstance(st._t[k], S.Model))
            for k in keys:
                t = self._types[self._slot[k]]
                if not (t is S.BOOL or t is S.INT or t is S.TEXT or isinstance(t, (S.Enum, S.RowOf))):
                    raise S.UIError("S03", "offer: s.%s is a %s; a host offers a bool, an int, a text or a model" % (k, t),
                                    fix="write it in a handler")
            models = dict((k, got[k]) for k in got if isinstance(st._t[k], S.Model))
            o = self._offer = (got, len(got), keys, tuple(self._slot[k] for k in keys), bytearray(len(keys)), models)
        _g, _n, keys, slots, moved, models = o
        n = self._ck(x.offer(slots, keys, got, moved), "offer")
        if n:
            ver, pushed = st._ver, self._pushed
            for i in range(len(keys)):
                if moved[i]:
                    k = keys[i]
                    st._v[k] = S._check(st._t[k], got[k], "s." + k)
                    ver[k] += 1
                    pushed[k] = ver[k]
        m = 0
        if models:
            for k in models:
                models[k] = got[k]
            m = Engine.offer(self, models)          # its commit, when a model moved
        if n and not m:
            S.commit(self)
        return n + m

    def committed(self):
        """The end of a commit: each slot whose version moved, pushed."""
        if self._x is None or self._shut:
            return              # pushed at the open (or the frame) that comes next
        ver, pushed = self.s._ver, self._pushed
        total = S.ver_sum(ver)
        if total == self._clean:
            return              # no version moved since every one was pushed (they only grow)
        rows = ()
        for name in self._names:
            if pushed.get(name) != ver.get(name, 0):
                if isinstance(self.s._t.get(name), S.Model):
                    rows += (name,)     # last: the removal rule asks the cur= written with them
                else:
                    self._push(name)
        for name in rows:
            self._push(name)
        self._clean = S.ver_sum(ver)

    def settle(self):
        """The removal rule runs in C, when a model is pushed (`_push`)."""

    def _pull(self, slot):
        x, st = self._x, self.s
        name, t = self._names[slot], self._types[slot]
        if type(t) is S.Opt:
            t = t.base
            if x.absent(slot):
                t = None
        if t is None:
            v = None
        elif t is S.BOOL:
            v = bool(x.get_int(slot))
        elif t is S.INT:
            v = x.get_int(slot)
        else:
            v = x.get_text(slot)
        st._v[name] = v
        st._ver[name] += 1
        self._pushed[name] = st._ver[name]

    def _pull_cell(self, slot, ri, fi):
        """A row's field the engine wrote (a toggle or a slider bound to `.field`): the
        row made again with it, as `_row_write` makes it."""
        st = self.s
        name, t = self._names[slot], self._types[slot]
        f = t.order[fi]
        ft, raw = t.fields[f], self._x.get_cell(slot, ri, fi)
        v = raw == "1" if ft is S.BOOL else int(raw) if ft is S.INT else float(raw) if ft is S.NUM else raw
        rows = st._v[name]
        old = rows[ri]
        d = dict(old._f)
        d[f] = v
        new = S.Row(old._m, d)
        st._v[name] = self._rows_pushed[name] = tuple(new if r is old else r for r in rows)
        st._ver[name] += 1
        self._pushed[name] = st._ver[name]

    def _drain(self):
        """The engine's trace lines, then its events: writes pulled, actions queued."""
        x = self._x
        while True:
            line = x.trace_next()
            if line is None:
                break
            kind, name, text = line.split("\x01", 2)
            tag = text.rfind("(" + _TYPED)
            if kind == "state" and tag > 0 and self.trace and self.trace[-1].endswith(text[tag:]):
                # one line per run of typing in a field: the run's first value -> its last
                old = self.trace.pop().split("  state   ")[1][max(8, len(name)) + 1:].split(" -> ")[0]
                text = old + text[text.index(" -> "):]
            was, S._NOW.app = S._NOW.app, self
            try:
                S._trace(kind, name, text)
            finally:
                S._NOW.app = was
        while True:
            ev = x.next()
            if ev is None:
                return
            k, a, m, r, text = ev
            if k == EV_WRITE:
                self._pull(a)
            elif k == EV_CELL:
                self._pull_cell(a, m, r)
            elif k == EV_CELLS:                 # an item dropped: the two cells, (grid, index) each
                src, one, two = text.split("\x02")
                self.q.append((self._acts[a], ((one, m), (two, r)), src))
            elif k == EV_ACTION:
                act = self._acts[a]
                row = self.s._v[self._names[m]][r] if m >= 0 and r >= 0 else None
                src, _, fid = text.partition("\x02")
                arg, j = None, fid.find("\x03")       # the node's arg=: 0x03 a text, 0x04 an int
                if j >= 0:
                    fid, arg = fid[:j], fid[j + 1:]
                else:
                    j = fid.find("\x04")
                    if j >= 0:
                        fid, arg = fid[:j], int(fid[j + 1:])
                if fid:
                    self.fired_id = fid
                if row is None and act.row is not None:     # row=: the row its row_of names (the app's state)
                    was, S._NOW.app = S._NOW.app, self
                    try:
                        args = self.args_for(act)
                    finally:
                        S._NOW.app = was
                else:
                    args = self.args_for(act, row, arg)
                self.q.append((act, args, src))

    # -- the build ----------------------------------------------------------------

    rooms = None                # an app's: the rooms of its first page and of one over it (`HiddenBar.rooms`)

    def _ready(self):
        """The page built and checked by `uitree.Builder`, lowered into
        the store, and the Python tree let go: `root` is then `LOWERED`."""
        if self.root is LOWERED and (self.room or self.reads or self.looked) and self.stale():
            at, self.root = self._x.focused(), None
            self._build()
            self._put()
            if at:
                self._x.want_focus(at)
        if self.root is None:
            self._made()
            step = self._slides() if self._lowered is not None and self._ui is not None else 0
            if step == 1:
                return                  # the page under way to its neighbour is the store's still
            if step:                    # landed: its neighbour is made under its picture, a step a frame
                return self._step()
            if self._lowered is not None and self._lowered is self.pages[0] and len(self.pages) == 1 \
                    and not self.shown_due:
                self.root = LOWERED         # the store holds the page from a compiled blob
        if self._loaded:            # the build a compiled page stands for, counted and traced as one
            self._loaded = False
            self._built_as_loaded()
        while self.root is None:        # again where the shown= handler pushes or pops
            if self._ahead is None or self._ahead[0] is not self.pages[-1]:
                self._build()
            else:
                self.root = self._ahead[1]
            self._ahead = None
            self._put()

    def look_now(self):
        return self.look, self.fs

    def room_now(self):
        c = self.content
        if c is None or callable(c):
            return S.Builder.room_now(self)
        unit = 1 if self.desk else self.fs
        w, h, cs = c[2] // unit, c[3] // unit, self.scale or _lb.scale(self.fs)
        if self.rooms is not None:
            w, h, w1, h1, cs, unit = self.rooms()
            if not self.first:
                w, h = w1, h1
        return w, h, cs // unit if cs % unit == 0 else cs / unit

    def _step(self):
        """The page shown now built, or lowered where it is built: one of the
        two, on a frame that draws neither."""
        top = self.pages[-1]
        if self._ahead is None or self._ahead[0] is not top:
            self._build()
            self._ahead = (top, self.root)
            self.root = None
        else:
            self.root = self._ahead[1]
            self._ahead = None
            self._put()

    def _put(self):
        """The page built into the store, and its shown= run."""
        shown = self.root.l.get("shown") if self.shown_due else None
        arg = self.root.l.get("arg")
        self.shown_due = False
        self.lower(self.root)
        self.root = LOWERED
        self._lowered = self.pages[-1]
        self._docs_held()
        self.page_arg(arg)              # the row its push handed, before its shown= reads it
        if shown is not None:           # a page pushed or shown again by Back: before the frame draws it
            self.run_action(shown, (), "the page shown")

    def _slides(self):
        """Whether the page the store holds slides to the page beside it now
        (`uit_slides`: 0 no, 1 under way, 2 landed)."""
        top = self.pages[-1]
        return self._x.slides(self._ui.ctx, "" if top is self._lowered else S._page_name(top))

    def lower(self, root):
        """The checked tree into the store: one node call a node, one prop call
        a prop, in the order the build gave them. Nothing is formatted but
        for a refusal."""
        x = self._x
        x.build_begin(self._page_id())
        self._page_at = root.where
        draws = self._draws = {}
        self._canvas_keys = {}
        if not self._drawing:
            self.bind_draws(x)
        cnode, cprop, cact, aidx, fail = x.node, x.prop, x.node_action, self._aidx, self._fail
        kinds, bound, heads, lits_only, action = _KINDS, _BOUND, _HEAD, _LIT_ONLY, S.Action
        placed, placed_kinds = self.PLACED, _PLACED_KINDS
        grounds = self._grounds = {}
        pointers = self._pointers = []
        pop_lists = self._pop_lists = {}
        stand = self._pn = {}           # node -> a panes or pane's stand-in (`_pane_node`)
        self._pn_roots = None
        units, lend_at = [], {}
        self._lend_at = lend_at

        def node(n, parent):
            nk, l = n.kind, n.l
            kind = kinds.get(nk)
            if kind is None or (nk in placed_kinds and not placed and nk != "row"
                                and not (nk == "tools" and l and l.get("lend"))):
                raise EngineGap("a %s node" % nk + ("" if placed or nk not in placed_kinds else
                                                     " outside a placed page"))
            field = l.get("field") if l and nk != "text_view" else None
            if field and nk not in ("toggle", "slider", "seg"):
                raise EngineGap("a %s bound to a row's field" % nk)
            me = cnode(kind, n.key, parent)
            if me < 0:
                fail(me, "node %s" % n.key, n.where)
            if n.unit is not None:
                units.append((me, n.unit))
            if nk == "tools" and l and l.get("lend") or nk == "panes" or nk == "dialog" or nk == "popover":
                lend_at[me] = n.where       # a lent row (L03); a panes, a dialog or a popover (the build's end)
            if field:
                r = cprop(me, "field", field, None)
                if r >= 0 and "on" in l:
                    r = cprop(me, "on", l["on"].name, repr(l["on"]))
                if r < 0:
                    fail(r, "%s .%s" % (nk, field), n.where)
            elif nk in bound:
                r = cprop(me, "bind", n.key, None)
                if r >= 0 and nk == "text_view" and "field" in l:
                    r = cprop(me, "field", l["field"], None)       # a model's lines: this text field
                if r < 0:
                    fail(r, "%s %s" % (nk, n.key), n.where)
            if nk in _PANE_KINDS:
                m = _pane_node(n, stand.get(parent))
                stand[me] = m
                m.aux = me
            if nk == "popover":
                for k in n.kids:
                    if k.kind == "rows" and k.src.get("cur"):
                        pop_lists[n.key] = (k.l["model"], k.src["cur"])
                        break
            if nk == "canvas" and l and l.get("pointer") is not None:
                pointers.append((n.key, l["pointer"], _list_model(n), _in_modal(n)))
            if nk == "canvas" and l and l.get("ground"):
                grounds[me] = l["ground"]
            if nk == "seg" and "labels" in l:
                r = cprop(me, "labels", l["labels"], None)
                if r < 0:
                    fail(r, "seg %s labels" % n.key, n.where)
            elif nk == "rows" or nk == "table" or nk == "cards":
                r = cprop(me, "bind", l["model"], None)
                if r < 0:
                    fail(r, "%s %s" % (nk, n.key), n.where)
            head = heads.get(nk, ())
            for k, src in n.src.items():
                if k in head:
                    continue
                if k == "min" and nk == "pane":             # one prop a pair: "w h", its tab the repr
                    pairs = src.items() if type(src) is dict else (("", src),)
                    for v, wh in pairs:
                        r = cprop(me, k, "%d %d" % (wh[0], wh[1]), v)
                        if r < 0:
                            fail(r, "ui.pane min=%r" % (src,), n.where)
                    continue
                if k == "keys" and nk == "canvas":         # the front end's function: the keys while it holds focus
                    self._canvas_keys[n.key] = (src, _list_model(n))
                    r = cprop(me, "keys", getattr(src, "__name__", "keys"), None)
                    if r < 0:
                        fail(r, "canvas %s keys=" % n.key, n.where)
                    continue
                if k == "reads" and nk == "canvas":        # one prop a state its draw reads
                    if isinstance(src, str) or not isinstance(src, (list, tuple)):
                        raise S.UIError("N01", "ui.canvas %s reads= is a list of state names" % n.key,
                                        where=n.where, found=repr(src), fix="reads=[%r]" % (src,))
                    for name in src:
                        r = cprop(me, "reads", name, None)
                        if r < 0:
                            fail(r, "canvas %s reads=%r" % (n.key, name), n.where)
                    continue
                if k == "draw" and nk == "canvas":         # the front end's function: called inside the frame
                    draws[me] = src
                    r = cprop(me, "draw", getattr(src, "__name__", "draw"), None)
                    if r < 0:
                        fail(r, "canvas %s draw=" % n.key, n.where)
                    continue
                rep = None
                if k in l:
                    v = l[k]
                    if type(v) is action:              # an action named by a prop
                        src = v.name
                    if type(v) is action or not callable(v):     # a compiled template keeps no literal
                        rep = repr(v)
                if type(src) is not str and k == "offered" and (nk == "tabs" or nk == "pane"):
                    for v, when in src.items():     # one prop a value: its condition, the value its repr
                        r = cprop(me, k, when, v) if type(when) is str else E_GAP
                        if r < 0:
                            fail(r, "ui.tabs offered=%r" % (src,), n.where)
                    continue
                elif type(src) is not str and k == "cols" and nk == "table":
                    for h in src:           # one prop a column's header
                        r = cprop(me, k, str(h), None)
                        if r < 0:
                            fail(r, "ui.table cols=%r" % (src,), n.where)
                    continue
                elif (type(src) is list or type(src) is tuple) and S.SCHEMA[nk].get(k) == "texts":
                    for line in src:        # one prop a line
                        r = cprop(me, k, line, None) if type(line) is str else E_GAP
                        if r < 0:
                            fail(r, "ui.%s %s=%r" % (nk, k, line), n.where)
                    continue
                elif type(src) is bool and S.SCHEMA[nk].get(k) == "cond":
                    src, rep = str(src), repr(src)          # a literal condition (focus=True)
                elif type(src) is tuple and S.SCHEMA[nk].get(k) == "ints":     # sizes: ints and weights
                    src, rep = " ".join([str(v) for v in src]), repr(src)
                elif type(src) is int or type(src) is bool:        # a literal number or flag
                    src, rep = str(src), repr(src)
                elif not isinstance(src, str):
                    raise EngineGap("%s %s=%r" % (nk, k, src))
                r = cprop(me, k, src, rep)
                if r < 0:
                    fail(r, "ui.%s %s=%r" % (nk, k, src), n.where)
            if l:
                lits = lits_only.get(nk, ())
                for k in l:
                    if k not in n.src and k not in ("model", "buttons", "field", "on") and k not in lits and \
                            l[k] is not None:
                        raise EngineGap("%s %s=" % (nk, k))
            if n.act is not None:
                cact(me, aidx[n.act.name])
            if nk == "dialog":
                for a in l["buttons"]:
                    cact(me, aidx[a.name])
            for k in n.kids:
                node(k, me)
        node(root, -1)
        r = x.build_end()
        if r < 0:
            self._fail(r, "the build", lend_at.get(x.error_node()))
        if len(units) > 31:
            raise EngineGap("%d nodes bound to units" % len(units))
        self._units = struct.pack("<%dh" % len(units), *[k for k, _u in units])
        self._unit_names = tuple(u for _k, u in units)
        if self._live is not None:
            self._live = -1         # the bits name other nodes now

    def front(self):
        """What the front end keeps beside the store once a page is lowered,
        as literals a compiled page carries (`uitree_aot.front`): each
        canvas's pointer action and keys= function (with the list it stands
        in), each popover's list, each pane and panes stand-in. A prop's value is kept
        as itself (0), a dict as its items (1), a function as its name in
        the page's module (2); a dict of conditions is the store's alone."""
        mod = sys.modules[_aot._module(self.pages[0])]
        if self._unit_names:
            raise _aot.Refused("a case bound to a unit")

        def lits(d):
            out = []
            for k, v in d.items():
                if type(v) is dict:
                    if not any(callable(x) for x in v.values()):
                        out.append((k, tuple(v.items()), 1))
                elif type(v) is S.Action:
                    continue
                elif callable(v):
                    name = getattr(v, "__name__", "")
                    if getattr(mod, name, None) is not v:
                        raise _aot.Refused("%s=%r is not a function of its module" % (k, v))
                    out.append((k, name, 2))
                else:
                    out.append((k, v, 0))
            return tuple(out)
        stand = list(self._pn.items())
        stand.sort(key=lambda kv: kv[0])
        keys = []
        for k, (fn, m) in self._canvas_keys.items():
            keys.append((k, _fn_ref(mod, fn, "canvas %s keys=" % k), m))
        return (tuple((k, a.name, m, o) for k, a, m, o in self._pointers),
                tuple((k, m, c) for k, (m, c) in self._pop_lists.items()),
                tuple((node, m.kind, m.key, m.parent.aux if m.parent is not None else -1, tuple(m.where),
                       lits(m.src), lits(m.l)) for node, m in stand),
                tuple(keys), tuple(self._dues.items()) if self._dues else ())

    def unfront(self, f):
        """`front`'s literals made again into what lowering leaves the front end."""
        acts, mod = self.actions, self.home()

        def made(v, d):
            return v if d == 0 else dict(v) if d == 1 else getattr(mod, v)
        self._pointers = [(k, acts[a], m, o) for k, a, m, o in f[0]]
        self._canvas_keys = dict((k, (_fn_at(mod, n), m)) for k, n, m in f[3])
        self._dues = dict(f[4]) if f[4] else None
        self._pop_lists = dict((k, (m, c)) for k, m, c in f[1])
        pn = self._pn = {}
        self._pn_roots = None
        for node, kind, key, parent, where, src, l in f[2]:
            m = _PaneNode(kind, key, where)
            m.src = dict((k, made(v, d)) for k, v, d in src)
            m.l = dict((k, made(v, d)) for k, v, d in l)
            if parent >= 0:
                m.parent = pn[parent]
                m.parent.kids.append(m)
            m.aux = node
            pn[node] = m

    def _draw(self, node, model, row, x, y, w, h):
        """A canvas's draw, called by the walk inside the frame at its rect;
        a canvas in a rows' body is handed its row as well."""
        now = S._NOW
        app, frame = now.app, now.frame       # two names, not a tuple: a frame allocates nothing
        now.app, now.frame = self, True
        ran = self._x.run(S.RUN_DRAW, node)
        cv = self.cv
        try:
            g = self._grounds.get(node)
            if model >= 0 and row >= 0 and not self.PLACED:
                # a flowing list's row: drawn where its page or scroll region shows it
                k = self._row_clip
                k[0] = x                # one at a time: a four-way unpack builds a tuple on a board
                k[1] = y
                k[2] = w
                k[3] = h
                _C.api_card_clip(_D.UI_TARGET[0], k)
                cv.clip(k[0], k[1], k[2], k[3])
                if g:
                    cv.rect(x, y, w, h, self.th[g])
                self._draws[node](cv, x, y, w, h, self.s._v[self._names[model]][row])
                cv.clip()
            else:
                if g:
                    cv.rect(x, y, w, h, self.th[g])
                if model >= 0 and row >= 0:
                    self._draws[node](cv, x, y, w, h, self.s._v[self._names[model]][row])
                else:
                    self._draws[node](cv, x, y, w, h)
        finally:
            self._x.run(ran, -1)
            now.app, now.frame = app, frame

    def query(self, name, *a):
        """What a handler or a canvas's draw asks: the theme's colours, the
        last frame's; the rest the Builder's."""
        if name == "colors" and self.th is not None:
            return self.th
        return Engine.query(self, name, *a)

    def bind_draws(self, x):
        """Hand store `x` the front end's draws: a canvas's, and the pictures:
        the C picture body over this front's sources (`uitree_pics`), or the
        host's own (`pictures`) where it has them."""
        x.on_draw(self._draw)
        if self.pictures is None:
            import uitree_pics
            self.pics = uitree_pics.PicEngine(self, x, self.files, getattr(self, "covers", None))
        else:
            x.on_pic(self.pictures)
        self._drawing = True

    def carousel(self, out):
        """The page's carousel as the last frame drew it (moy_uitree.h's
        uit_carousel) into `out`, an array('i') of 20: whether one drew."""
        return self._visiting() and self._x.carousel(out)

    def carousel_tile(self, row, out):
        """Row `row`'s tile in the carousel the last frame drew into `out`
        (x, y, w, h): whether it shows."""
        return self._visiting() and self._x.carousel_tile(row, out)

    def carousel_at(self, x, y):
        """The row whose tile holds (x, y) in the carousel the last frame
        drew, -1 none."""
        return self._x.carousel_at(x, y) if self._visiting() else -1

    def rect_of(self, key):
        """Where node `key` (ROWKEY/KEY: a model row's cell of it) was placed by
        the last frame or placement, else None."""
        return self._x.rect(key) if self._x is not None else None

    def carousel_geom(self, band, fs, desk, out):
        """The geometry the page's carousel lays out in `band` (an
        array('i') of 4) at font scale `fs` into `out` (of 10), outside a
        frame: whether the page has one (built here where no frame built it)."""
        if self.root is None:
            self._bind()
            self._ready()
        return self._x.carousel_geom(band, fs, desk, out)

    def cells(self, out):
        """The page's shelf or icons as the last frame drew them (moy_uitree.h's
        uit_cells) into `out`, an array('i') of 25: whether they drew."""
        return self._visiting() and self._x.cells(out)

    def cells_tile(self, i, out):
        """Card `i`'s box in the shelf or icons the last frame drew into `out`
        (an array('i') of 4): whether it shows."""
        return self._visiting() and self._x.cells_tile(i, out)

    def cells_at(self, x, y):
        """The card whose box or title holds (x, y) in the shelf or icons the
        last frame drew, -1 none."""
        return self._x.cells_at(x, y) if self._visiting() else -1

    def cells_geom(self, band, fs, desk, out):
        """The geometry the page's shelf or icons lay out in `band` (an
        array('i') of 4) into `out` (an array('i') of 16), outside a frame:
        whether the page has them (built here where no frame built it)."""
        if self.root is None:
            self._bind()
            self._ready()
        return self._x.cells_geom(band, fs, desk, out)

    def carousel_desk(self, band, fs, keys, sets, out):
        """The desk home's geometry (the carousel look on the desk class)
        in content rect `band` down to its hint strip, an array('i') of 4,
        into `out`, an array('i') of 25 (moy_ui_api.h's MOY_UI_DESK_*):
        `keys` where a hint strip shows, the details pane keeping room for
        the rows the widest of `sets` wraps to (a tuple of button sets, each
        a tuple of (label, kind) pairs, a kind normal, primary, tonal or
        danger; ValueError for another)."""
        self._x.carousel_desk(band, fs, keys, sets, out)

    # -- the frame -------------------------------------------------------------------

    def input_now(self):
        """The input in use ("keys", "tdeck", "pad" or "touch"): what the
        frame painted next reads as @input."""
        kind = _D.input_kind()
        return kind if kind in S.INPUTS else "keys"

    def paint(self, dt, cv, th, content, desk):
        self._bind()
        look, self.look = self.look, th
        if look is not None and look is not th:
            self.themed()
        if not self._started:
            self._start(dt)
        self._started = False
        self.cv, self.th = cv, th
        self.content = content
        self.desk = desk
        self.fs = fs = max(1, getattr(cv, "font_scale", 1))
        if self._shut:
            self._resume()
        self._ready()
        if self.pics is not None:
            self.pics.begin_frame(cv)
        x = self._x
        asked = None
        if self.want_focus is not None:
            w, at, self.want_focus, self.focus_at = self.want_focus, self.focus_at, None, None
            if x.want_focus(w) < 0:
                self._fail(E_CHECK, "ui.focus(%r)" % w, at)
            if at is not None:
                asked = (w, at)             # an app's: the frame judges whether anything had it
        self._live_units()
        self.input = self.input_now()
        cb = (4 if desk else 0) | (2 if content[2] * 3 > content[3] * 4 else 0) | (1 if self.input == "touch" else 0)
        if cb != self._classes_b:
            self._classes_b, self.classes = cb, _CLASSES[cb]
        t = _D.UI_TARGET
        x.set_unit(self.unit)
        x.set_scale(self.scale or _lb.scale(fs))
        r = x.frame(t[0], cv, t[2], content[0], content[1], content[2], content[3], self._flags(desk), fs,
                    INPUTS.index(self.input))
        if r < 0:
            self._fail(r, "the page %r" % self._page_id().split(" ", 1)[-1], self._page_at)
        if asked is not None and x.focus_missed() < 0:
            self._fail(E_CHECK, "ui.focus(%r)" % asked[0], asked[1])
        self._buttons = 0
        if r & 0xffff or S.TRACING:
            self._drain()
        self.owes = bool(r & OWE)
        if r & OWE:
            self._damage.all()
        q = self.q
        if q:
            self.q = []
            for act, args, src in q:
                self.run_action(act, args, src)
            self.owes = True        # their writes are the next frame's: a damage mark here is the draw's, spent as it ends
            self._ui.owed = True    # ...and the host's to ask for (`AppHost.still`)
        if q or r & 0xffff:
            S.commit(self)          # a two-way control's write with no hook moves a derive too
        if self.decl.works:
            self._works()
        if S.TRACING:
            self.frame_calls.append(self.calls)
        self.calls = 0
        if q or self.timers or self.work_run or self.decl.posts:
            self._damage.all()

    def _live_units(self):
        """The units shown (`uit_live`), `uitree.LIVE` while this page binds
        any; two shown rows lent to one site are L03, at the second's line."""
        r = self._x.live(self._units)
        if type(r) is tuple:
            self._fail(r[0], "a lent row", self._lend_at.get(r[1]))
        if r != self._live and (self._unit_names or self._live is not None):
            self._live, names, live = r, self._unit_names, set()
            for i in range(len(names)):     # no comprehension: one would hold `r` in a cell every frame
                if r >> i & 1:
                    live.add(names[i])
            S.LIVE = live

    def _flags(self, desk):
        b = self._buttons
        return ((F_DESK if desk else 0) | (F_ON_BAR if _D._ON_BAR[0] else 0)
                | (F_BAND if self.band and not _D._KEYS_DOCKED[0] else 0) | (F_BARE if self.bare else 0) | (F_GEN if self._gen_on else 0)
                | (F_TRACE if S.TRACING else 0) | (F_UP if b & 4 else 0) | (F_DOWN if b & 8 else 0)
                | (F_BAR if self.bar else 0) | (F_COLUMN if getattr(self._ui, "column", False) else 0)
                | (F_PLACE if self.away and len(self.pages) == 2 else 0) | (min(255, len(self.pages)) << F_PAGES_SHIFT))

    def still(self, content, desk):
        """Whether the frame drawn last is what a frame drawn now into
        `content` would draw (`uit_still`): no state, draft, focus, event or
        build moved, the frame's flags and rect are the same, and the
        toolkit's context, its frame begun, took no input and is at rest."""
        if not self._visiting() or self.q or self.timers or self.decl.posts or self.want_focus is not None:
            return False
        self.committed()
        kind = _D.input_kind()
        kind = kind if kind in S.INPUTS else "keys"
        fs = max(1, getattr(self.cv, "font_scale", 1)) if self.cv is not None else 1
        t = _D.UI_TARGET
        return self._x.still(t[0], content[0], content[1], content[2], content[3], self._flags(desk), fs,
                             INPUTS.index(kind))

    # -- asked between frames ----------------------------------------------------------

    def open(self, arg=None, hook="opened"):
        """A visit: the page the store holds is the first page's, kept from
        the last visit (a build reads no state, B01), else built at the first
        frame; what the hook moved pushed at the commit that ends the open."""
        x = self._made()
        x.open()
        self._shut = False
        Engine.open(self, arg, hook)
        if self._lowered is not None and self._lowered is self.pages[0]:
            self.root = LOWERED

    def _visiting(self):
        return self._x is not None and not self._shut and self.root is not None

    def point(self, px, py, click):
        """A canvas with pointer= is handed down, drag and up in its own
        coordinates, at the rect the last frame placed it; the press that
        starts on it holds it until release, outside its rect too. While a
        popover or a dialog is up, only a canvas in it takes a press. Every
        other press is the page's."""
        held = self._held
        if held is not None:
            down = self.pointer_down()
            if down and (px, py) == self._at:
                return True             # the finger rests
            self._at = (px, py)
            key, act, r, row = held
            ev = S.Ev("drag" if down else "up", px - r[0], py - r[1], "touch", row)
            self.q.append((act, (ev,), "pointer %s on canvas %r" % (ev.kind, key)))
            if not down:
                self._held = None
            self._damage.all()
            return True
        hit = self._canvas_under(px, py) if click else None
        if hit is not None:
            key, act, r, row = hit
            ev = S.Ev("down", px - r[0], py - r[1], "touch", row)
            self.q.append((act, (ev,), "pointer down on canvas %r" % key))
            if self.pointer_down():
                self._held = hit
                self._press_at = self._at = (px, py)
            else:
                self.q.append((act, (S.Ev("up", ev.x, ev.y, "touch", row),), "pointer up on canvas %r" % key))
            self._damage.all()
            return True
        return Engine.point(self, px, py, click)

    def give_press(self):
        """The press a canvas holds given to the page from where it began:
        the list the canvas stands in scrolls with it, and the canvas hears
        no more of it. The shell's own surfaces call it; no app's verb."""
        if self._held is None:
            return
        self._held = None
        p = self._press_at
        Engine.point(self, p[0], p[1], True)

    def _canvas_under(self, px, py):
        """(key, action, rect, row) of the canvas with pointer= the last
        frame drew under (px, py) that takes a press now (while a popover or
        a dialog is up, only one in it), else None."""
        if not (self._pointers and self._visiting()):
            return None
        self._bind()                        # a list's rows are this engine's (a module's pages share its state)
        x = self._x
        up = x.dialog() >= 0 or x.back_popover() != -2
        for key, act, model, modal in self._pointers:
            if up and not modal:
                continue
            r, row = self._canvas_at(key, model, px, py)
            if r is not None:
                return key, act, r, row
        return None

    def context(self, px, py):
        """A secondary press at (px, py) (`Layer.context`: a right click, a
        long press): the canvas with pointer= under it is handed a "menu"
        event in its coordinates -- the canvas a press holds where one does
        (a long press's), at the rect that press began on. True where a
        canvas was there."""
        hit = self._held or self._canvas_under(px, py)
        if hit is None:
            return False
        key, act, r, row = hit
        ev = S.Ev("menu", px - r[0], py - r[1], "touch", row)
        self.q.append((act, (ev,), "pointer menu on canvas %r" % key))
        self._damage.all()
        return True

    def dialog_shown(self):
        return self._visiting() and self._x.dialog() >= 0

    def takes_char(self, ch):
        """Whether typed byte `ch` runs an action of the page now: one whose
        `chars=` holds it, offered, no dialog up (the engine's `letter`).
        A page's `chars="\\b"` is how it takes Backspace, which is back
        elsewhere (`InputRouter._backspace`)."""
        return self._visiting() and self._x.letter(ch) >= 0

    def _focus_key(self):
        """The id focus is on after the last frame ("" none): the engine's."""
        return self._x.focused() if self._visiting() else ""

    def _no_set(self, v):
        pass                    # the Builder's initial ""; the engine keeps the key

    focus_key = property(_focus_key, _no_set)

    def popover_key(self):
        """The key of the popover shown, or None: the engine's."""
        return self._x.popover() if self._visiting() else None

    def row_stop(self, cur, rowkey):
        """The id the first stop of row `rowkey` of the list whose cur= is
        `cur` draws under, or None (no such list or row): the engine's."""
        return self._made().row_stop(cur, rowkey)

    def _page_rect(self):
        """The page's room for its rows after the last frame, the engine's."""
        return self._x.page_rects()[0] if self._visiting() else None

    def _foot_rect(self):
        """The shown foot's rect after the last frame (None, none shown), the engine's."""
        return self._x.page_rects()[1] if self._visiting() else None

    rect = property(_page_rect, _no_set)
    foot_r = property(_foot_rect, _no_set)

    def draft(self, key):
        return self._x.draft(key) if self._visiting() else None

    def focused_id(self):
        """The id of the stop focus is on after the last frame, or None: the engine's."""
        return (self._x.focused() or None) if self._visiting() else None

    def slot_rect(self, key):
        """(x, y, w, h) where canvas `key` drew in the last frame, or None: the engine's."""
        return self._x.rect(key) if self._visiting() else None

    def stop_kinds(self):
        out, i = {}, 0
        if not self._visiting():
            return out
        while True:
            got = self._x.stop(i)
            if got is None:
                return out
            out[got[1]] = _KIND_NAMES[got[0]]
            i += 1

    def over_stops(self):
        """The ids of the last frame's stops that lie in a dialog or a
        popover, over the page: the engine's."""
        out, i = set(), 0
        if not self._visiting():
            return out
        while True:
            got = self._x.stop(i)
            if got is None:
                return out
            if self._x.stop_over(i):
                out.add(got[1])
            i += 1

    def band_rect(self):
        """(x, y, w, h) of the hints band the last frame drew, or None: the engine's."""
        return self._x.band() if self._visiting() else None

    def gens(self):
        """The gens the page's regions drew under (the page's, then each
        cards list's, scroll region's and split group's), or None where the page carries none: the engine's."""
        return (self._x.gens() or None) if self._visiting() else None

    def hints(self):
        """The band's hints as the last frame left the page: (verb, text, ...), the engine's."""
        if not self._visiting():
            return ()
        t = self._x.hints()
        return tuple(t.split("\0")[:-1]) if t else ()

    def pad_roles(self):
        """The band's X and Y as ((words, run), ...) (`Layer.pad_roles`)."""
        return tuple((w, lambda b=bit: self.pad_press(b)) for w, bit in _D.pad_roles(self.hints()))

    def pad_press(self, bits):
        """A pad's X (PAD_X) or Y pressed on the page, as its keys take
        them: the role's action runs now, as one commit (`role`'s way)."""
        if not self._visiting():
            return False
        self._bind()
        if not self._x.role_keys(bits, 0):
            return False
        self._drain()
        q, self.q = self.q, []
        for act, args, src in q:
            self.run_action(act, args, src)
        S.commit(self)
        self._damage.all()
        return True

    def _canvas_at(self, key, model, px, py):
        """(rect, row) of canvas `key` the last frame showed under (px, py),
        its row where it stands in a list of `model`, else (None, None)."""
        if model is None:
            return self._x.hit(key, px, py), None
        v = self._x.rect(model)         # a table's view: a row it cuts takes no press past it
        if v is not None and not (v[0] <= px < v[0] + v[2] and v[1] <= py < v[1] + v[3]):
            return None, None
        kf = self.s._t[model].key
        for row in self.s._v[model]:
            r = self._x.hit("%s/%s" % (getattr(row, kf), key), px, py)
            if r is not None:
                return r, row
        return None, None

    def _canvas_took(self, i):
        """The keys to the focused canvas's keys= function, run as a handler
        (handed its row as well where it stands in a list): whether it took
        them (False: they move focus off it)."""
        f = self._x.focused()
        if not f:
            return False
        got = self._canvas_keys.get(f)       # a canvas of the page: nothing made
        rk = None
        if got is None and "/" in f:        # in a list's body: ROWKEY/KEY
            rk, _, key = f.rpartition("/")
            got = self._canvas_keys.get(key)
        if got is None:
            return False
        fn, model = got
        was, S._NOW.app = S._NOW.app, self
        try:
            if model is None:
                return bool(fn(i))
            kf = self.s._t[model].key
            for row in self.s._v[model]:
                if str(getattr(row, kf)) == rk:
                    return bool(fn(i, row))
            return False
        finally:
            S._NOW.app = was

    def leave(self):
        """Every way out of the page: each drawn commit field's draft is
        written, in C; its writes pulled and its changed= run here."""
        if not self._visiting():
            return
        self._bind()
        self._x.leave()
        self._drain()
        q, self.q = self.q, []
        for act, args, src in q:
            self.run_action(act, args, src)
        S.commit(self)

    def keys(self, i, damage=True):
        if self._x is None:
            self._made()
        if self._shut:
            self._resume()
        self._bind()
        pad = (PAD_X if i.pressed("x") else 0) | (PAD_Y if i.pressed("y") else 0)
        ev = getattr(i, "key_event", 0) or 0
        key = _role_key(ev) if ev != self._role_ev else 0
        self._role_ev = ev
        if (pad or key) and self._x.role_keys(pad, key):
            self._drain()           # the role's action, queued ahead of a canvas's keys
            self._damage.all()
            return True
        if self._canvas_keys and _stirs(i) and self._canvas_took(i):
            return True
        ch = getattr(i, "typed", 0)
        if 0 < ch <= 26 and getattr(i, "mods", 0) & _CTRL and not self.dialog_shown():
            was, S._NOW.app = S._NOW.app, self
            try:
                if self._chord(ch):
                    return True         # a Ctrl+letter an action's keys= names
            finally:
                S._NOW.app = was
        a = self._x.letter(ch) if ch else -1
        if a >= 0:
            act = self._acts[a]
            self.q.append((act, (chr(ch),) if act.takes == "char" else self.args_for(act), "key %r" % chr(ch)))
        took = self._ui.keys(i)
        if not self.dialog_shown() and hasattr(self._ui, "inp"):
            took = self._arrow_roles(i) or took
        self._buttons = self._ui.inp[0] if hasattr(self._ui, "inp") else 0
        if self._x.unfocused() and not self.dialog_shown() and (i.pressed("a") or i.pressed("run")):
            a = self.role_action("confirm")
            if a is not None and self.can_act(a):
                self.q.append((a, self.args_for(a), "role confirm"))
        if damage and (took or self.q) or self.q:
            self._damage.all()
        return True

    def _chord(self, ch):
        """A typed byte an action's chord names (`uitree_editor.Engine._keys`):
        the action, ahead of a document; a bare letter is the document's.
        A chord's byte is a Ctrl+letter's, 1 to 26 (`_chord_byte`), so any
        other byte reads no action's keys."""
        if not ch or ch > 26:
            return False
        hit = key = None
        for a in self._acts:
            for k in a.keys:
                if S._chord_byte(k) == ch and a.live():
                    if hit is not None:     # the checker proves this cannot happen; the engine says so if it does
                        raise S.UIError("U08", "%s and %s answer one key while both are shown" % (hit.name, a.name),
                                        fix="never show two units that answer one key together")
                    hit, key = a, k
                    break
        if hit is None:
            return False
        if self.can_act(hit):
            self.q.append((hit, self.args_for(hit), "key %r (unit %s)" % (key, hit.unit)))
        else:
            S._trace("off", hit.name, "key %r: %s" % (key, hit.when_src))
        self._damage.all()
        return True

    def fits(self):
        """The texts the last frame drew, as the toolkit measured and fitted
        them (`uit_fits`, armed by `_x.fits_on`): one (id, kind, how, x, y,
        w, h, clip, room, text) a text, `id` the node's ("" the page's own),
        `how` moy_ui.h's MOY_UI_FIT_* (0 whole, 1 cut with an ellipsis, 2 cut
        bare), `h` the rows its ink may reach down from `y`, `clip` (x0, y0,
        x1, y1, ends excluded) what it drew under and `room` -1 where the
        toolkit fitted it to none."""
        if not self._visiting():
            return []
        out = []
        for r in self._x.fits().split("\x1e")[:-1]:
            f = r.split("\x1f", 12)
            out.append((f[0], _KIND_NAMES[int(f[1])] if f[1] != "0" else "page", int(f[2]), int(f[3]),
                        int(f[4]), int(f[5]), int(f[6]), (int(f[7]), int(f[8]), int(f[9]), int(f[10])),
                        int(f[11]), f[12]))
        return out

    def dump(self):
        """The tree as the engine holds it: each node's kind and key, each
        prop's source and its value now (`tools/uitree_check.py --snap`)."""
        return self._made().dump()

    def _has_page(self):
        return len(self.pages) > 1 or self.dialog_shown() or (
            self._visiting() and _C.api_edit_cancel(self._ui.ctx, False))

    def back_offered(self):
        """Whether the app's back role or its declared back action is on
        offer now (`_back`'s last step): a view the app steps back out of."""
        a = self.role_action("back")
        ad = self.decl.app
        if a is None and ad is not None and ad.back != "pages":
            a = self.actions[ad.back]
        return a is not None and self._made().can(self._aidx[a.name], -1)

    def _back(self):
        """Back: a shown dialog's first button (in C), else a shown popover's
        close= (each takes a field's edit in it with it), else a field's open
        edit ended, its text given back, else the page under this one, else
        the app's back role or its declared back action."""
        self._bind()
        x = self._made()
        if self._visiting():
            if x.dialog() >= 0:
                got = x.back_dialog()
                if got != -1:
                    act = self._acts[got[0]]
                    self.q.append((act, self.args_for(act), "back on dialog %r" % got[1]))
                self._damage.all()
                return True
            got = x.back_popover()
            if got != -2:                   # a popover: Back is its close=
                if got != -1:
                    act = self._acts[got[0]]
                    self.q.append((act, self.args_for(act), "back on popover %r" % got[1]))
                self._damage.all()
                return True
            if _C.api_edit_cancel(self._ui.ctx, True):
                self._damage.all()
                return True
        if len(self.pages) > 1:
            self.pages.pop()
            self.away = self.away and len(self.pages) > 1
            self.root = None
            self.shown_due = True
            self.arg_due = "back"
            back_to = self.openers.pop() if getattr(self, "openers", None) else None
            self.want_focus = back_to
            was, S._NOW.app = S._NOW.app, self
            S._trace("page", "back", "page %d, focus back to %r" % (len(self.pages), back_to))
            S._NOW.app = was
            return True
        a, why = self.role_action("back"), "role back"
        ad = self.decl.app
        if a is None and ad is not None and ad.back != "pages":
            a, why = self.actions[ad.back], "the app's back"
        if a is not None and x.can(self._aidx[a.name], -1):
            self.q.append((a, self.args_for(a), why))
            self._damage.all()
            return True
        return False

    def stats(self):
        return dict(zip(("nodes", "node_bytes", "tmpl_bytes", "cond_bytes", "pool_bytes", "prop_bytes",
                         "state_bytes", "engine_bytes"), self._made().stats()))

    _LC_KINDS = ("tab", "button", "text")

    def lent(self, site):
        """The shown row lent to `site`, read from the store (`uit_lent`):
        the cells, [kind, key, value, label, icon, flags,
        action], None where none is lent."""
        self._made()
        if self._shut:
            self._resume()
        self._ready()
        self.committed()
        got = self._x.lent(site)
        if got is None:
            return None
        if type(got) is int:
            self._fail(got, "the row lent to %s" % site, None)
        kinds, acts, out = self._LC_KINDS, self._acts, []
        for kind, _node, _vi, flags, a, key, value, label, icon in got:
            kind = kinds[kind]
            out.append([kind, key, value if kind == "tab" else None,
                        label if label or kind != "button" else None, icon or None, flags,
                        acts[a] if a >= 0 else None])
        return out

    def lent_place(self, cells, x0, w, h, fs, pad):
        """The lent row's rule in C (`uit_lent_place`)."""
        return self._made().lent_place(cells, x0, w, h, fs, pad)


class CPage(CEngine, Page):
    """`uitree_app.Page` (a page a console surface hosts in its own frame) with the
    frame in C."""

    def __init__(self, build, host, damage, files=None, close=None, gen=False, env=None):
        Page.__init__(self, build, host, damage, files, close, gen, env)
        self._c_init()



import uitree_editor as _ed

# the key event (native/moy_input/moy_input.h): the code in the low 16 bits, the modifiers above
_MODS_AT = 16
_CTRL, _KSHIFT, _ALT = 1, 2, 4
_F6 = 0x101 + 5
_ENTERS = (10, 13)
# the text editor's keys (moy_uitree.h's uit_doc_keys): the arrows pressed, its flags, its answer
_DK_LEFT, _DK_RIGHT, _DK_UP, _DK_DOWN = 1, 2, 4, 8
_DK_HOST_ARROWS, _DK_REST = 1, 2
_DK_EV, _DK_EDITED, _DK_SLOT_SHIFT = 2, 4, 4
# a text editor's view (`CEditorEngine.view`, moy_uitree.h's UIT_TE_*)
VIEW_X, VIEW_Y, VIEW_W, VIEW_H, VIEW_TOP, VIEW_CELL, VIEW_LH, VIEW_X0, VIEW_ROWS, VIEW_LEFT, VIEW_N = range(11)


class CEditorEngine(CEngine, _ed.Engine):
    """`uitree_editor.Engine` (the Editor's kinds) with the frame and the
    layout in C: the page is placed by the engine's one layout rule
    (`uit_set_placed`), each region's rect read back with `rect`."""

    PLACED = True

    def __init__(self, *a, **k):
        _ed.Engine.__init__(self, *a, **k)
        self._c_init()
        self._views = {}            # a text editor's key -> its view's words (`view`)
        self._framed = False        # the last frame drew the page's panes itself (no host placed them)

    def paint(self, dt, cv, th, content, desk):
        g, x = self.ground, self._made()
        if g is None:
            x.ground(0, 0, 0, 0)
        else:
            x.ground(g[0], g[1], g[2], g[3])        # no star call: a frame allocates nothing
        if self._docs:
            self._docs_held()
        framed = False
        if self._pn:
            roots = self._pn_roots
            if roots is None:
                roots = self._pn_roots = tuple(k for k, m in self._pn.items() if m.parent is None)
            for i in range(len(roots)):
                if self._x.pane_ask(roots[i], 0, 0) == 1:
                    framed = True       # a shown panes: its arrangement is the frame's to read
                    break
        self._framed = framed
        if framed:
            self._pane_sync()
        CEngine.paint(self, dt, cv, th, content, desk)
        if framed:
            self._workspace()

    # -- the panes a page's own frame draws (an app's: no host places them) -----------

    def _workspace(self):
        """After the frame: its arrangement read back (`pane_order`,
        `splits`, `panes_root`, `dividers`), what its dividers answered
        (`div_held`, `flash`), and the pane the keys reach following focus,
        the panes' focused= state written."""
        self._pane_read(False)
        divs = self.dividers = {}
        for sid, sp in self.splits.items():
            sizes, rect, axis, gap = sp[2], sp[5], sp[6], sp[7]
            at, out = rect[axis], []
            for sz in sizes[:-1]:
                at += sz
                out.append((at, rect[1], gap, rect[3]) if axis == 0 else (rect[0], at, rect[2], gap))
                at += gap
            divs[sid] = out
        out = self._x.split_held()
        self.div_held = self.flash = None
        if out[0] >= 0 and out[0] < len(self._sids):
            self.div_held = (self._sids[out[0]], out[1], out[2], out[3], bool(out[4]))
            if out[5] >= 0:
                pane = self._pn[out[5]]
                axis = self.splits[self._sids[out[0]]][6]
                self.flash = (pane, "%s stops at its minimum, %d %s" % (
                    self._pane_name(pane), out[6], "wide" if axis == 0 else "tall"))
        root = self.panes_root
        if root is None:
            return
        fk = self._focus_key()
        if fk != self._focus_seen:
            self._focus_seen = fk
            p = self._pane_at(self._x.rect(fk)) if fk else None
            if p is not None:
                self.pane_cur = p.key
        if self._pane_named(root, self.pane_cur) is None:
            order = self._panes_in(root)
            self.pane_cur = order[0].key if order else None
        nm = root.l.get("focused")
        if nm is not None and self.s._v[nm] != self.pane_cur:
            self._write(nm, self.pane_cur, "pane focus")

    def _write(self, name, value, why):
        """State `name` written by the workspace, traced, pushed to the store."""
        old = self.s._v[name]
        self.s._v[name] = value
        self.s._ver[name] += 1
        was, S._NOW.app = S._NOW.app, self
        S._trace("state", name, "%r -> %r   (%s)" % (old, value, why))
        S._NOW.app = was
        self.committed()
        self._damage.all()

    def _pane_at(self, r):
        """The pane drawn round rect `r`'s top left, else None."""
        if r is None:
            return None
        for p, pr in self.pane_order:
            if pr[0] <= r[0] < pr[0] + pr[2] and pr[1] <= r[1] < pr[1] + pr[3]:
                return p
        return None

    def focus_pane(self, key):
        """The keys to pane `key`: its first stop takes focus."""
        root = self.panes_root
        if root is None or self._pane_named(root, key) is None:
            return False
        self.pane_cur = key
        x, i = self._x, 0
        while True:
            got = x.stop(i)
            if got is None:
                break
            p = self._pane_at(x.rect(got[1]))
            if p is not None and p.key == key:
                self.want_focus = got[1]
                break
            i += 1
        self._damage.all()
        return True

    def _grown(self):
        root = self.panes_root
        g = root.l.get("grown") if root is not None else None
        return g if g is not None and self.s._v[g] is not None else None

    def _pane_keys(self, i):
        """The workspace's keys: F6 and Shift+F6 step the pane the keys
        reach, Ctrl+Shift+Enter grows it or puts it back, Ctrl+0 puts every
        divider back, Ctrl+Alt+arrows move its right or bottom divider. True
        where one acted."""
        root = self.panes_root
        ev = getattr(i, "key_event", 0) or 0
        fresh = ev != 0 and ev != self._ev
        self._ev = ev
        if root is None or not fresh or not self._framed:
            return False
        code, mods = ev & 0xFFFF, ev >> _MODS_AT
        ctrl = mods & _CTRL
        if code == _F6 and not ctrl:
            order = [p.key for p in self._panes_in(root)]
            if not order:
                return False
            j = order.index(self.pane_cur) if self.pane_cur in order else 0
            return self.focus_pane(order[(j + (-1 if mods & _KSHIFT else 1)) % len(order)])
        if ctrl and mods & _KSHIFT and code in _ENTERS and root.l.get("grown") is not None:
            nm = root.l["grown"]
            self._write(nm, None if self.s._v[nm] == self.pane_cur else self.pane_cur, "Ctrl+Shift+Enter")
            return True
        if ctrl and not mods & (_ALT | _KSHIFT) and code == ord("0"):
            self.reset_sizes()
            self.committed()
            return True
        if ctrl and mods & _ALT and code in (_ed._LEFT, _ed._RIGHT, _ed._UP, _ed._DOWN):
            got = self.nudge(code)
            self.committed()
            return got
        return False

    def divider_at(self, nth=0, sid=None):
        """The centre of a divider the last frame drew, in the app's canvas."""
        allv = [r for k, v in self.dividers.items() if sid is None or k == sid for r in v]
        r = allv[nth]
        return r[0] + r[2] // 2, r[1] + r[3] // 2

    def hosted(self, dt, cv, th, content, desk):
        """The frame's first phase (`uitree_app.Engine.hosted`), which its
        host runs before it begins the frame: the frame's start."""
        self._bind()
        self._start(dt)
        self._started = True
        if self._shut:
            self._resume()
        self._ready()

    def point(self, px, py, click):
        """A canvas with pointer= is handed down, drag and up in its own
        coordinates, at the rect the last frame placed it (while a popover
        shows, only one in it); the press that starts on it holds it until
        release (`uitree_editor.Engine.point`)."""
        if click and self._framed:
            p = self._pane_at((px, py))
            if p is not None and p.key != self.pane_cur:
                self.pane_cur = p.key       # a press in a pane gives it the keys
                self._damage.all()
        return CEngine.point(self, px, py, click)

    def step_rows(self, d):
        """Up or down `d` rows in the shown popover's list
        (`uitree_editor.Engine.step_rows`): its cur= moves, and focus
        follows to the row's drawn stop. False where no popover list shows."""
        if not self._visiting():
            return False
        got = self._x.back_popover()
        lst = self._pop_lists.get(got[1]) if type(got) is tuple else None
        if lst is None:
            return False
        model, ck = lst
        rows = self.s._v[model]
        if not rows:
            return True
        keyf = rows[0]._m.key
        keys = [r._f[keyf] for r in rows]
        cur = self.s._v[ck]
        i = keys.index(cur) if cur in keys else -1
        j = max(0, min(len(keys) - 1, i + d))
        if keys[j] != cur:
            self.s._v[ck] = keys[j]
            self.s._ver[ck] += 1
            was, S._NOW.app = S._NOW.app, self
            S._trace("state", ck, "%r -> %r   (step %+d)" % (cur, keys[j], d))
            S._NOW.app = was
            self.committed()
        self.want_focus = keys[j]       # a row's key: the engine focuses the stop it drew for it
        self._damage.all()
        return True

    def _has_page(self):
        """Back is the app's while a popover or a closer row (a find strip)
        shows, or a pane is grown."""
        return CEngine._has_page(self) or self.popover_shown() or (
            self._visiting() and self._x.back_closer() != -2) or self._grown() is not None

    def _back(self):
        """Back: a grown pane put back, else a shown popover's close= (in
        C), else the innermost shown closer row's (`close=`, where it is on;
        each takes a field's edit in it with it), else the store's back."""
        self._bind()
        x = self._made()
        g = self._grown()
        if g is not None and not self.popover_shown():
            self._write(g, None, "back")
            return True
        if self._visiting() and x.dialog() < 0 and x.back_popover() == -2:
            got = x.back_closer()
            if got != -2 and got != -1:
                act = self._acts[got[0]]
                kind = "row"
                self.q.append((act, self.args_for(act), "back on %s %r" % (kind, got[1])))
                self._damage.all()
                return True
        return CEngine._back(self)

    # -- keys: the Editor's typed bytes and arrows into its document, ahead of the store's

    def popover_shown(self):
        return self._visiting() and self._x.back_popover() != -2

    rest = False    # Esc dropped the shown text editor's focus (`PlayerTree.dismiss`)
    host_arrows = False     # the arrows reach the document through the host (the console's nav)
    VIEW_TOP = VIEW_TOP     # (for a host that imports no uitree_c of its own)

    def _te_flags(self):
        return (_DK_HOST_ARROWS if self.host_arrows else 0) | (_DK_REST if self.rest else 0)

    def editor_keys(self):
        """The key of the text editor whose document the keys reach, None none."""
        if self._x is None or not self._visiting():
            return None
        return self._x.te_keys(self._te_flags())

    def view(self, key):
        """Text editor `key`'s view as the frame drawn last drew it: an
        array('i') of its rect, first line shown, cell, line pitch, the
        text's x, the rows shown and the columns cut off at its left
        (`VIEW_*`, the engine's UIT_TE_*), written in place; None where it
        never drew."""
        v = self._views.get(key)
        if v is None:
            v = self._views[key] = array("i", [0] * VIEW_N)
        return v if self._x is not None and self._x.te_view(key, v) else None

    def te_drawn(self, key):
        """Whether text editor `key` drew in the frame drawn last (a
        frame's question: it builds nothing)."""
        return self._x is not None and self._x.te_drawn(key)

    def scroll_y(self, key):
        """The scroll offset of `ui.scroll(key)` in pixels (0 where none is kept)."""
        return self._ui.scroll_y(key)

    def scroll_to(self, key, y):
        """Jump `ui.scroll(key)` to pixel offset `y` (clamped on its next draw)."""
        self._ui.scroll_to(key, y)

    def keys(self, i, damage=True):
        if self._x is None:
            self._made()
        if self._shut:
            self._resume()
        self._bind()
        ch = getattr(i, "typed", 0) & 0xFF
        if self.rest and (32 <= ch < 127 or (ch == 13 and self.focus_key is None)) and \
                self._x.te_keys(0) is not None:
            self.rest = False           # the text's focus back: Enter, or a character it types
            if ch == 13:
                self._damage.all()
                return True
        was, S._NOW.app = S._NOW.app, self
        try:
            if self._pane_keys(i) or self._chord(ch) or self._doc_keys(i, ch):
                return True
            if ch == 13 and self._visiting() and self._x.take_focused():
                self._drain()           # Enter takes a popover's row, as A does
                self._damage.all()
                return True
        finally:
            S._NOW.app = was
        return CEngine.keys(self, i, damage)

    def _doc_keys(self, i, ch):
        """The frame's typed byte, arrows and key press into the shown text
        editor's document, where the engine takes them (`uit_doc_keys`)."""
        if not self._visiting():
            return False
        self._docs_held()                   # a document replaced since the frame (an undo walk's)
        arrows = 0
        if i.pressed("left"):
            arrows |= _DK_LEFT
        if i.pressed("right"):
            arrows |= _DK_RIGHT
        if i.pressed("up"):
            arrows |= _DK_UP
        if i.pressed("down"):
            arrows |= _DK_DOWN
        ev = getattr(i, "key_event", 0) or 0
        if ev == self._ui.jump_ev:
            ev = 0                      # a press the engine saw already
        return self._took(self._x.doc_keys(ch, getattr(i, "mods", 0) or 0, arrows, ev, self._te_flags()), ev)

    def type_byte(self, ch, shift=False):
        """One typed byte into the shown text editor, outside a frame's input
        (a held key's repeat, a symbol key): what `keys` does with it."""
        if self._x is None or not self._visiting():
            return False
        self._docs_held()
        return self._took(self._x.doc_keys(ch, _SHIFT if shift else 0, 0, 0, self._te_flags()), 0)

    def _took(self, r, ev):
        """What the engine's keys answered (`uit_doc_keys`): a key event it took is
        the document's, the page's keys seeing none; a moved text is a write of its state."""
        if r < 0:
            return False
        if r & _DK_EV:
            self._ui.jump_ev = ev
        if r & _DK_EDITED:
            name = self._names[r >> _DK_SLOT_SHIFT]
            self.s._ver[name] += 1
            self.s._v[name].drain()     # its runs' ops, to the host's journal
        self._drain()                   # a popover's back a typed key took, the typing's trace
        self._damage.all()
        return True

    # -- the panes: laid out by the engine's rule, read back for the host

    # what uitree_editor's pane helpers ask of a lowered pane, the engine answers

    def _shown(self, k, row):
        if type(k) is _PaneNode:
            return self._x.pane_ask(k.aux, 0, 0) == 1
        return _ed.Engine._shown(self, k, row)

    def _min_of(self, k, axis):
        if type(k) is _PaneNode:
            return self._x.pane_ask(k.aux, 1, axis)
        return _ed.Engine._min_of(self, k, axis)

    def _offered(self, pane):
        tabs = pane.l.get("tabs")
        if tabs is None:
            return None
        vals = self.s._t[tabs].values
        if type(pane) is not _PaneNode:
            return _ed.Engine._offered(self, pane)
        ask = self._x.pane_ask
        return tuple(v for i, v in enumerate(vals) if ask(pane.aux, 3, i) == 1)

    def _axis(self, n):
        return 0 if n.src.get("dir", "row") == "row" else 1

    def _pane_name(self, pane):
        t = pane.src.get("title")
        if t is not None and "{" not in t:
            return t
        return _ed.Engine._pane_name(self, pane)

    def _pane_sync(self):
        """The desk unit, the pane the keys reach, the pointer and the clock,
        handed to the engine before it lays the panes out or draws a divider."""
        self.du = self.unit or max(1, _lb.chrome_size(getattr(self, "fs", 1)) // _lb.render_scale())
        self._x.panes_set(self.du, self.pane_cur, self._mouse(), self.clock)
        self._x.set_unit(self.unit)
        self._x.set_scale(self.scale or _lb.scale(getattr(self, "fs", 1)))

    def _pane_read(self, placing=True):
        """The engine's panes (`uit_panes`) as `uitree_editor.Engine` keeps
        them: `arranged`, `least`, `alone_pane`, `pane_order`, `splits` and
        `panes_root`, each pane its stand-in."""
        w = self._x.panes()
        if not w:
            return
        pn = self._pn
        self.panes_root = pn.get(w[0])
        self.alone_pane = pn.get(w[1])
        self.least = (w[2], w[3])
        at = 8

        def path(i):
            return tuple(w[i + 1:i + 1 + w[i]])

        panes = []
        for _ in range(w[4]):
            panes.append((pn[w[at]], tuple(w[at + 1:at + 5]), path(at + 5)))
            at += 10
        divs = []
        for _ in range(w[5]):
            divs.append((path(at + 4), w[at + 9], "v" if w[at + 10] else "h", tuple(w[at:at + 4])))
            at += 11
        self.arranged = (panes, divs)
        self.pane_order = []
        for _ in range(w[6]):
            self.pane_order.append((pn[w[at]], tuple(w[at + 1:at + 5])))
            at += 10
        self.splits = {}
        self._sids = []
        for _ in range(w[7]):
            n, nk, axis, gap = pn[w[at]], w[at + 1], w[at + 2], w[at + 3]
            rect, base = tuple(w[at + 4:at + 8]), path(at + 8)
            at += 13
            kids, sizes, mins, held = [], [], [], []
            for _j in range(nk):
                kids.append(pn[w[at]])
                sizes.append(w[at + 1])
                mins.append(w[at + 2])
                held.append(None if w[at + 3] < 0 else w[at + 3])
                at += 4
            sid = "split:" + "/".join(k.key for k in kids)
            self._sids.append(sid)
            self.splits[sid] = (n, kids, sizes, mins, held, rect, axis, gap, base)

    def place(self, area, desk=True):
        """The page's regions laid out over `area`, nothing drawn: each
        one's rect for `rect_of` and its panes' arrangement
        (`uitree_editor.Engine.place`)."""
        self._bind()
        self.content = area
        self.desk = desk
        self._ready()
        self.committed()
        self._pane_sync()
        self._live_units()
        self._x.place(area[0], area[1], area[2], area[3], self._flags(desk), max(1, getattr(self, "fs", 1)))
        self._pane_read()

    def draw_splits(self):
        """The last placement's dividers drawn into the verbs pass the host
        has open (`uitree_editor.Engine.draw_splits`), in C (`uit_splits`)."""
        self.div_held = None
        self.flash = None
        if not self.splits and self.alone_pane is None:
            return
        self._bind()
        x = self._made()
        self.committed()
        self._pane_sync()
        t = _D.UI_TARGET
        out = x.splits(t[0], t[1], t[2], self._flags(self.desk))
        if out[7]:
            self.size_gen += out[7]
            self._drain()
        if out[8]:
            self._damage.all()
        if out[0] >= 0:
            self.div_held = (self._sids[out[0]], out[1], out[2], out[3], bool(out[4]))
            if out[5] >= 0:
                pane = self._pn[out[5]]
                axis = self.splits[self._sids[out[0]]][6]
                self.flash = (pane, "%s stops at its minimum, %d %s" % (
                    self._pane_name(pane), out[6], "wide" if axis == 0 else "tall"))

    def _draw(self, node, model, row, x, y, w, h):
        """A canvas's draw in its rect, clipped to it, over its ground."""
        cv = self.cv
        outer = self.clip_to
        k = self._row_clip
        if self._x.draw_clip(k):
            # a table's part or scrolled canvas: what of its rect the view shows, inside the host's clip
            if outer is not None:
                x0 = max(k[0], outer[0])
                y0 = max(k[1], outer[1])
                k[2] = max(0, min(k[0] + k[2], outer[0] + outer[2]) - x0)
                k[3] = max(0, min(k[1] + k[3], outer[1] + outer[3]) - y0)
                k[0] = x0
                k[1] = y0
            outer = k
        if not _ed._clip_in(cv, x, y, w, h, outer):
            return
        try:
            CEngine._draw(self, node, model, row, x, y, w, h)
        finally:
            _ed._clip_back(cv, self.clip_to)


class CEditorPage(CEditorEngine, _ed.Page):
    """`uitree_editor.Page` (a page on the Editor's kinds a surface hosts)
    on `CEditorEngine`."""

    def __init__(self, build, host, damage, files=None, close=None, gen=False, env=None):
        _ed.Page.__init__(self, build, host, damage, files, close, gen, env)
        self._c_init()
        self._views = {}
        self._framed = False
