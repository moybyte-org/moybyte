# Map (grep -n a name to jump there):
#   wants                    whether a Python cart is on the UI tree API
#   UI                       the `ui` an app cart's declarations are made through
#   namespace                the names a tree cart's module starts with
#   CartTree                 an app cart's pages on the engine, hosted by the Player
#   CartTree.input           the run's input into the engine's pass
#   CartTree.draw            the page painted into the app's content rect
#   -- a game's pages        a game cart's pages over its own frame
#   wants_game               whether a game declares the extension
#   GameUI                   the `ui` a game's pages are declared through
#   GameTree                 a game's page stack, opened over its frame
#   GameTree.page            declare a page
#   GameTree.push            open a page over the game
#   GameTree.pop             close the top page
#   GameTree.skin            the game's own look for its pages
#   GameTree.tick            the pages' turn of a frame
#   GameTree.run_frame       one frame with a page shown
#   GameTree.items           a grid of the game's items on a page
"""A Python app cart's pages on the UI tree engine: the cart that declares
the extension `moybyte.uitree` gets `uitree` as its `ui` and the name
`cart:<id>` its declarations are made under, and its pages run on the
engine the console's own apps run on (`uitree_app`), hosted on the run's
app host (`AppFace`) the way a hosted page is: the Player's frame begins
the pass over the run's input, and the engine paints the page into the
app's content rect.

The cart declares its state, its `ui.app(...)` and its actions at the top
level, and names its root page `build`. Its `_update` and `_draw` are the
engine's: an app cart defines neither. A game that declares the extension
keeps its own and opens pages over its frame (`GameTree`, below). A cart whose state holds a `ui.doc`
(a text editor's document) runs on the Editor's kinds
(`uitree_c.CEditorEngine`).

Canonical home is runtime/; build.sh stages a copy into the firmware
modules/ tree, as it does player.py. The engine is imported at a tree
cart's start, never at the Player's.
"""

from array import array
import layout_base as _lb
import ui_draw as _ui_draw

EXT = "moybyte.uitree"


def wants(cart):
    """Whether `cart` is a Python cart on the UI tree API."""
    return (cart.get("runtime", "python") == "python"
            and EXT in (cart.get("extensions") or ()))


class UI:
    """The UI tree API as a cart is handed it: the module's public names
    but the modules it imports, so the cart's `ui` names no way into the
    console (`sys.modules`)."""


_UI = [None]


def cart_api():
    """The one UI tree API carts are handed. A console makes it at its boot
    (`desktop_spine.build_desktop`), with what else lasts: made at the first
    tree cart's start instead, it lands wherever the gc heap's free space
    then starts, and splits it for good."""
    if _UI[0] is None:
        import uitree
        api = UI()
        mod = type(uitree)
        for k in dir(uitree):
            if k[:1] != "_":
                v = getattr(uitree, k)
                if type(v) is not mod:
                    setattr(api, k, v)
        _UI[0] = api
    return _UI[0]


def namespace(ns, cart):
    """Give the cart's namespace the UI tree API as its `ui`, and the module
    name its declarations are made under."""
    import uitree
    ns["ui"] = cart_api()
    ns["__name__"] = name = "cart:" + str(cart.get("id") or cart.get("title") or "")
    uitree.named(name)          # a board's frames name no module: its declarations, made under it


class _Damage:
    """The engine's `damage.all()`: the run owes a frame."""

    def __init__(self, pl):
        self.pl = pl

    def all(self):
        self.pl.face.owe()


class CartTree:
    """The engine of one Python cart's pages (above), held by its Player as
    `player.tree`: `input` and `aim` begin the run's frame (`AppFace.begin`),
    `update` and `draw` are its update and draw."""

    def __init__(self, pl, ns):
        import uitree as _S
        import uitree_app as _app
        _S.named(None)
        decl = _S.decl_of(ns["__name__"])
        if decl.app is None:
            raise _S.UIError("D04", "the app has no ui.app declaration", where=(ns["__name__"], 0),
                             fix='ui.app("Title", icon="...") after ui.state(...)')
        build = ns.get("build")
        if not callable(build):
            raise _S.UIError("P01", "the app has no root page", where=(ns["__name__"], 0),
                             fix="def build(): with ui.page(...): ... -- the page the app opens on")
        docs, rest = [], []
        for k, t in decl.state._t.items():
            (docs if isinstance(t, _S.Doc) else rest).append(k)
        editor = bool(docs)
        self.pl = pl
        self.decl = decl
        face = pl.face
        self._host = face.host()
        self.engine = eng = _app._engine_class(True, editor)(build, self._host, _Damage(pl), gen=True)
        self.editor = editor
        self._docs = tuple(docs)    # the text editors' keys, in a frame's walk without an iterator
        self._rest = tuple(rest)    # every other state's key: the page's shape and words
        self._left = [0] * len(docs)
        self._ed = [None] * len(docs)   # each text editor's document's editor the last frame drew
        self._row = [-1] * len(docs)    # ...its caret
        self._col = [-1] * len(docs)
        self._sig = -1              # the sum of the other states' versions the last frame drew
        if editor:
            eng.pointer_down = self._down
        self.dt = 0.0
        self._held = None           # the text editor a press placed the caret in, until its release
        eng.open()
        pl.ui[0] = self._host.ctx   # the open's fresh context: the run's frame is its

    def _down(self):
        return bool(getattr(self.pl.ws.pointer, "down", False))

    def update(self, dt):
        """The run's update: the engine's time step (the input went in
        before the frame began, `input`)."""
        self.dt = dt

    def input(self):
        """The frame's input into the engine, before the run's frame
        begins (`AppFace.begin`), so what it changes is the frame's to plan:
        a declared action's key, a role's, the text editor's typing, and a
        press in a text editor, which places its caret (a drag after it
        extends the selection in select mode; the view's own drag scrolls
        it). A deaf run's keys are another window's."""
        pl = self.pl
        if pl.deaf or pl.detached:
            return
        eng = self.engine
        eng.keys(pl.ws.input, False)
        if self.editor:
            gp = getattr(pl.ws.input, "game_pointer", None)    # a frame with no pointer published has none
            if gp is not None and (gp[2] or self._held is not None):
                self._text_pointer(gp[0], gp[1], gp[2], gp[3])

    def dismiss(self):
        """Esc in the shown text editor: its selection dropped, else its
        focus (`CEditorEngine.rest`: the page's keys are the page's until a
        tap, Enter or a typed character comes back into the text); the text
        stays as typed. False where no text editor holds the keys."""
        if not self.typing():
            return False
        eng = self.engine
        ek = eng.editor_keys()
        if ek is None:
            return False                # a field of the page's has the keys: its cancel is back's
        doc = eng.s._v[ek]
        if doc.has_selection():
            doc.clear_select()
            doc.select_sticky = False
        else:
            eng.rest = True
        eng._damage.all()
        return True

    def _text_pointer(self, px, py, click, down):
        eng = self.engine
        if click:
            self._held = None
            if eng.popover_shown() or eng.dialog_shown():
                return
            docs = self._docs
            for i in range(len(docs)):
                key = docs[i]
                got = _ui_draw.text_at(self._host, key, px, py) if eng.view(key) is not None else None
                if got is not None:
                    eng.rest = False            # a tap in the text takes its keys back
                    self._held = key
                    self._place(key, got, False)
                    return
            return
        key = self._held
        if not down:
            self._held = None
            return
        doc = eng.s._v[key]
        if doc.select_sticky:
            got = _ui_draw.text_at(self._host, key, px, py)
            if got is not None:
                self._place(key, got, True)

    def text_context(self, px, py):
        """A long press or a right click at (px, py), in the page's
        coordinates: on a text editor's line, the word there taken
        (the document's `take_word`) and Cut, Copy and Paste offered, each the
        page's action of that name (`InputPolicy.text_menu`). Whether it
        was on one."""
        eng = self.engine
        if not self.editor or eng.popover_shown() or eng.dialog_shown():
            return False
        docs = self._docs
        for i in range(len(docs)):
            key = docs[i]
            got = _ui_draw.text_at(self._host, key, px, py) if eng.view(key) is not None else None
            if got is None:
                continue
            doc = eng.s._v[key]
            if got[0] >= len(doc.lines):
                return False
            doc.take_word(got[0] + 1, got[1] + 1)
            eng.s._ver[key] += 1
            self._held = None
            pl = self.pl
            pl.face.owe()
            pl.ws.input_policy.text_menu(self.act, lambda n: n in eng.actions)
            return True
        return False

    def _place(self, key, cell, select):
        eng = self.engine
        doc = eng.s._v[key]
        if cell[0] >= len(doc.lines):
            return
        if not select and doc.select_sticky:
            doc.place_at(cell[0] + 1, cell[1] + 1)
            doc.begin_select()      # select mode: a fresh press anchors a fresh range
        else:
            doc.place_at(cell[0] + 1, cell[1] + 1, select)
        eng.s._ver[key] += 1
        self.pl.face.owe()

    def draw(self):
        """The page, painted into the app's content rect in the pass the
        run's frame began; an editor handle a text editor adopted gets its
        frame (`EditorHandle.tick`: its idle save)."""
        pl = self.pl
        cv = pl.run.canvas
        desk = pl.run.app_full_canvas and _lb.metric_class() == _lb.DESK
        self.engine.paint(self.dt, cv, pl.ws.theme_colors, pl.face.ui_room(), desk)
        eds = pl.editors
        for i in range(len(eds)):
            if eds[i].live:
                eds[i].tick()

    def typing(self):
        """Whether a text editor the last frame drew holds the keys, no
        dialog or popover over it: the run takes typed bytes, and no stop
        of its page holds focus (`AppFace.begin`), so a key is the text's."""
        if not self.editor:
            return False
        eng = self.engine
        if eng.rest or eng.dialog_shown() or eng.popover_shown():
            return False
        docs = self._docs
        for i in range(len(docs)):
            if eng.te_drawn(docs[i]):
                return True
        return False

    def aim(self, host, over):
        """Before `host` begins the frame: where a text editor's editor moved
        its top line since the view last drew (a key, a typed line, Go to),
        the view shows that line first (`ui_draw.text_aim`); a wrapped
        view's rows are its own, so where its caret moved (a key, an edit, a
        tap) it moves only as far as it needs to show the caret's row
        (`ui_draw.text_reveal`). The move is the frame's shift. A caret left
        alone asks for nothing, so a drag or a fling takes the view anywhere
        and it stays there. A document just adopted shows from its top. Where a state but a document moved since the
        last frame (a page, a switch's case, a dialog, a label's words), or
        a text editor's columns scrolled across, or rect
        `over` (x, y, w, h; w 0 none) was drawn over the view after the last
        pass (`AppFace.overdrew`), the frame draws whole. The engine plans
        the rest of the page's frame, as it does a hosted page's."""
        eng = self.engine
        ver = eng.s._ver
        rest = self._rest
        sig = 0
        for i in range(len(rest)):
            sig += ver.get(rest[i], 0)
        if sig != self._sig:
            self._sig = sig
            host.whole()            # the page's shape or words may have moved
            return
        docs = self._docs
        for i in range(len(docs)):
            key = docs[i]
            v = eng.view(key)
            if v is None or not eng.te_drawn(key):
                continue
            doc = ed = eng.s._v[key]
            if ed is not self._ed[i]:
                # a document adopted: its view from its top line
                self._ed[i] = ed
                self._row[i] = ed.row
                self._col[i] = ed.col
                _ui_draw.text_aim(host, key, ed.top, len(ed.lines))
                host.whole()
            elif not doc.wrap:
                if ed.top != v[eng.VIEW_TOP]:
                    _ui_draw.text_aim(host, key, ed.top, len(ed.lines))
            elif ed.row != self._row[i] or ed.col != self._col[i]:
                self._row[i] = ed.row
                self._col[i] = ed.col
                _ui_draw.text_reveal(host, key, ed.lines, ed.row, ed.col)
            if not doc.wrap and ed.left != self._left[i]:     # wrapped lines never pan
                self._left[i] = ed.left
                host.whole()
            # the view's rect is v[0:4] (VIEW_X...), read in place: a frame makes nothing
            if (over[2] and over[0] < v[0] + v[2] and v[0] < over[0] + over[2]
                    and over[1] < v[1] + v[3] and v[1] < over[1] + over[3]):
                host.whole()

    def act(self, name, *args):
        """Run the cart's declared action or hook `name` now, as one commit
        (a host's or a test's way in, as a key or a tap is the user's)."""
        eng = self.engine
        eng.run_action(eng.actions[name], args, "host")
        self.pl.face.owe()

    def back(self, take):
        """The host's back into the app (`take`): a dialog, a popover or a
        page above the first is left, or the app's back action runs, True;
        False where it has none, and the host leaves the app. Without
        `take`, whether it has a view of its own open."""
        eng = self.engine
        if take:
            return bool(eng.back())
        return bool(eng.has_page()) or eng.popover_key() is not None

    def close(self):
        """The run ends: every drawn commit field's draft is written, the
        engine's store let go."""
        eng = self.engine
        eng.leave()
        eng.forget()
        import uitree
        uitree.forget(self.decl)


# -- a game's pages (#461, spikes S1 and S2) -------

def wants_game(cart):
    """Whether `cart` is a Python game that hosts UI tree pages."""
    return wants(cart)


class GameUI:
    """The UI tree API as a game is handed it: the app's names, with
    `push`, `pop`, `page` and `skin` answering a game too (`GameTree`)."""


class _GameDamage:
    def __init__(self, gt):
        self.gt = gt

    def all(self):
        self.gt.dirty = True


class _GamePageProps:
    """What a game's page says beside its app props, read at its build:
    whether the game runs under it (`world="run"`), the rect a running
    page paints in, and whether B leaves it (`back=`)."""

    def __init__(self, world, back, rect):
        self.run = world == "run"
        self.back = back
        self.rect = rect
        self.node = None            # the page's node, its kids complete once its build is done
        self.fits = False           # a running page's rows checked against its rect


# The kinds a page lays out a row tall (the engine's h_row: 22 pixels at a
# game page's scale), which a running page's rect must hold whole: it does
# not scroll, so a row cut at its foot would never show.
_ROW_TALL = ("row", "rows", "link", "button", "toggle", "field", "slider", "seg", "cards",
             "table", "info", "menu", "choice")
_ROW_H = 22


def _row_tall(node):
    for k in node.kids:
        if k.kind in _ROW_TALL:
            return k
        got = _row_tall(k)
        if got is not None:
            return got
    return None


_PAUSE = _GamePageProps("pause", True, None)
# The look's tokens a skin's inks stand in for (ui_draw._TOKENS).
_INKS = ("ink", "chrome_ink", "title_ink", "value_ink")
_DIMS = ("ink_dim", "chrome_ink_dim")
_FOCUS_INKS = ("selection_ink", "focus")


_CELL = 24                  # an item cell's side: the skin's 9-slice block, whole
_RAISED = 2                 # how far a carried item stands over its cell's top


class _Items:
    """One `ui.items` grid of a game's page (`GameTree.items`)."""

    def __init__(self, gt, key, model, cols, rows, move):
        self.gt = gt
        self.key = key
        self.model = model
        self.cols = cols
        self.n = cols * rows
        self.move = move
        self.cur = 0                # the cell the keys are on
        self.at = (0, 0)            # where the page last drew the grid
        self.tiles = array("h", [-1] * self.n)      # what the cells hold, as the C draws them
        self.counts = array("h", [0] * self.n)
        self.ver = -1               # the model's version the cells were read at

    def row(self, k):
        """(tile, count) of cell `k`, or None where it holds no item."""
        rows = self.gt.decl.state._v[self.model]
        if k >= len(rows):
            return None
        f = rows[k]._f
        return None if f["tile"] < 0 else (f["tile"], f["count"])

    def cell_at(self, px, py):
        x, y = self.at
        c, r = (px - x) // _CELL, (py - y) // _CELL
        k = r * self.cols + c
        return k if 0 <= c < self.cols and r >= 0 and k < self.n else None

    def draw(self, cv, x, y, w, h):
        gt = self.gt
        self.at = (x, y)
        st = gt.decl.state
        v = st._ver[self.model]
        tiles, counts = self.tiles, self.counts
        if v != self.ver:           # the cells read again only where the model moved
            self.ver = v
            rows = st._v[self.model]
            m = len(rows)
            for k in range(self.n):
                if k < m:
                    f = rows[k]._f
                    tiles[k] = f["tile"]
                    counts[k] = f["count"]
                else:
                    tiles[k] = -1
        lift = gt.lift
        focused = gt.host.focused() == self.key
        carry = -1
        if focused and lift is not None and not gt._drag:
            t = lift[0].row(lift[1])
            if t is not None:
                carry = t[0]
        _ui_draw.items_paint(cv, x, y, self.cols, tiles, counts, self.cur if focused else -1,
                             lift[1] if lift is not None and lift[0] is self else -1, carry,
                             gt._ink)

    def keys(self, i):
        gt = self.gt
        c, cols = self.cur, self.cols
        if i.pressed("left"):
            if c % cols == 0:
                return False
            c -= 1
        elif i.pressed("right"):
            if c % cols == cols - 1 or c + 1 >= self.n:
                return False
            c += 1
        elif i.pressed("up"):
            if c < cols:
                return False
            c -= cols
        elif i.pressed("down"):
            if c + cols >= self.n:
                return False
            c += cols
        elif i.pressed("a") or i.pressed("run"):
            if gt.lift is None:
                if self.row(c) is not None:
                    gt.lift = (self, c)
                    gt.dirty = True
            else:
                gt._drop(self, c)
            return True
        else:
            return False
        gt.cell_moved(self, self.cur, c)
        self.cur = c
        return True


class _NoPage:
    """What runs the game's code before its first page: every write and
    read of its state is the game's to make (the host's trace keeps none
    of them)."""

    clock = 0

    def gate(self, op, k):
        return None

    @property
    def trace(self):
        return self

    def append(self, line):
        pass


_NO_PAGE = _NoPage()


class GameTree:
    """A Python game's pages on the UI tree engine, held by its Player as
    `player.game_ui`. The game keeps its `_update` and `_draw`. With no
    page open the tree draws nothing and takes no input.

    - `ui.push(page)` from the game's code opens `page`; from a handler it
      opens over the page shown, as in an app. `ui.pop()` from the game's
      code closes every page; from a handler it closes the page on top, and
      on the first page closes them all.
    - The page on top with `world="pause"` (the default) takes the keys and
      the pointer and pauses the game: no tick, no `_draw`. Its frame is the
      game's last, held (`_held`), and the page is drawn over it on change.
    - The page on top with `world="run"` leaves the game running and takes
      no input. It paints into a layer of its own `rect=` on change, which
      is copied over the game's frame after every drawn `_draw`.
    - `back=False` on a page: B on it does nothing.
    - The game's ticks run as the page's handlers, so they write the state
      its pages read (`run`).
    - `ui.skin(...)` names the 9-slices and inks the pages draw in, from the
      game's own sheet (`moy_ui.skin_set`)."""

    def __init__(self, pl):
        self.pl = pl
        self.eng = None             # the engine, made at the first push
        self.host = None
        self.decl = None
        self.props = {}             # a page function -> its _GamePageProps, at its build
        self.dirty = True           # the page's last paint is not what it shows
        self._held = None           # the game's frame under a pausing page
        self._held_on = False       # ...kept for the page shown now
        self._hud = None            # the layer a running page paints into
        self._band = None           # ...its rect, as the engine paints it
        self._rect = (0, 0, 0, 0)   # the held frame's rect, as the engine paints a page over it
        self._box = array("i", [0, 0, 0, 0])    # what a step changed since the last paint: x0, y0, x1, y1
        self._boxed = False         # ...a paint owed there alone (`_draw_held`)
        self._buf_at = None         # the buffer the last paint drew into
        self._lag = False           # ...the paint owed next is owed only to another buffer, which lags it
        self._sig = -1              # the state's version sum the last paint drew
        self._csig = -1             # ...the last commit after the game's code
        self._upd = None            # the game's code its tick runs
        self._framed = False        # the game has drawn a frame a page can hold
        self._fresh = False         # ...one the frame kept is not
        self._skin = None           # (the 9-slices' tiles, the sheet's key), `skin`
        self._skin_on = False       # ...set in the engine
        self._inks = None           # the look's tokens the skin's inks stand in
        self._ground = 0            # the palette index a running page's band is cleared to
        self._ink = 7               # ...and its items' counts are printed in
        self._th = None             # the theme the pages draw in, and the one it is made from
        self._th_of = None
        self._grids = {}            # an items grid's key -> its _Items
        self.lift = None            # (grid, cell) of the item lifted, or None
        self._drag = False          # ...by a finger, now at (_px, _py)
        self._px = self._py = 0
        self._verbs = (None, None)  # the game's spr and print

    def namespace(self, ns, cart):
        """The game's `ui` and the module name its declarations are made under."""
        import uitree
        api = GameUI()
        base = cart_api()
        for k in dir(base):
            if k[:1] != "_":
                setattr(api, k, getattr(base, k))
        api.push = self.push
        api.pop = self.pop
        api.page = self.page
        api.skin = self.skin
        api.items = self.items
        ns["ui"] = api
        ns["__name__"] = name = "cart:" + str(cart.get("id") or cart.get("title") or "")
        uitree.named(name)

    def start(self, ns):
        """The cart's top level ran: its declaration found."""
        import uitree as _S
        _S.named(None)
        self._verbs = (ns.get("spr"), ns.get("print"))
        self.decl = _S.decl_of(ns["__name__"])

    # -- the cart's calls

    def page(self, title, world="pause", back=True, rect=None, **p):
        import uitree as _S
        app = _S._NOW.app
        if app is self.eng and app is not None and _S._NOW.building:
            if world not in ("pause", "run"):
                raise _S.UIError("N01", "ui.page world=%r" % (world,), expected='"pause" or "run"',
                                 fix='world="run" for a page the game runs under')
            if world == "run" and rect is None:
                raise _S.UIError("N01", 'a world="run" page names no rect=', expected="rect=(x, y, w, h)",
                                 fix="rect=(0, 0, 320, 16): the band it paints in")
            props = self.props[app.pages[-1]] = _GamePageProps(world, back, rect)
            node = _S.page(title, **p)
            props.node = node
            return node
        return _S.page(title, **p)

    def push(self, build, row=None):
        import uitree as _S
        eng = self.eng
        if eng is not None and not eng._shut:
            now = _S._NOW
            was = now.app
            now.app = eng           # from the game's code too: over the page shown
            try:
                _S.push(build, row)
            finally:
                now.app = was
            self.dirty = True
            return
        if eng is None:
            import uitree_app as _app
            self.host = _ui_draw.AppHost()
            self.eng = eng = _app._engine_class(True)(build, self.host, _GameDamage(self),
                                                     close=self._close, env=self)
            eng.bare = True         # the game's frame is its ground
            eng.band = False        # a game's page shows no hints band
        else:
            eng.pages[0] = build
        eng.open()
        self._held_on = False
        self.dirty = True

    def pop(self):
        import uitree as _S
        eng = self.eng
        if eng is None:
            return
        if _S._NOW.app is eng and len(eng.pages) > 1:
            _S.pop()
            self.dirty = True
            return
        self._close()

    def skin(self, panel=None, button=None, focus=None, item=None, ink=None, dim=None,
             focus_ink=None, ground=0, key=0):
        """The 9-slices the pages draw from on the game's own sheet, each
        named by the top-left tile of a 3x3 block of 8 px tiles; the inks
        they draw text in and the ground a running page's band is cleared
        to, palette indices; and the sheet's transparent index `key`."""
        self._skin = ((panel, button, focus, item), key)
        self._ground = ground
        inks = {}
        for names, c in ((_INKS, ink), (_DIMS, dim), (_FOCUS_INKS, focus_ink)):
            if c is not None:
                for n in names:
                    inks[n] = c
        self._inks = inks
        self._ink = ink if ink is not None else 7
        self._skin_on = False
        self._th = None

    def _back(self):
        """B on a page that allows it: a dialog's first button, else the page
        on top closed (a popover on it is the page's card, not its own way
        back), the last one resuming the game."""
        import uitree as _S
        eng = self.eng
        if eng.dialog_shown():
            eng.back()
        else:
            now = _S._NOW
            was = now.app
            now.app = eng
            try:
                _S.pop()
            finally:
                now.app = was
        self.dirty = True

    def _close(self):
        eng = self.eng
        if eng is not None:
            eng.close()
            eng.pages = eng.pages[:1]
        self._held_on = False
        self.dirty = True

    # -- the Player's

    def shown(self):
        """The props of the page shown, or None with no page open."""
        eng = self.eng
        if eng is None or eng._shut:
            return None
        if eng.root is None:        # pushed or popped since: built now, its props read
            eng._bind()
            eng._ready()
        return self.props.get(eng.pages[-1], _PAUSE)

    def holds(self):
        """Whether a page that pauses the game is shown."""
        p = self.shown()
        return p is not None and not p.run and self._framed

    def run(self, fn):
        """Run the game's code `fn` (its `_init`) as the pages' handler: it
        writes the state they read."""
        import uitree as _S
        now = _S._NOW
        eng = self.eng
        was, act = now.app, now.action
        if eng is not None:
            eng._bind()
        now.app, now.action = eng if eng is not None else _NO_PAGE, "tick"
        try:
            fn()
        finally:
            now.app, now.action = was, act
        if self.eng is not None:
            self._commit()

    def tick_with(self, update):
        """The game's `_update`, run as the pages' handler (`tick`)."""
        self._upd = update
        return self.tick

    def tick(self, dt):
        import uitree as _S
        now = _S._NOW
        eng = self.eng
        was, act = now.app, now.action
        if eng is not None:
            eng._bind()
        now.app, now.action = eng if eng is not None else _NO_PAGE, "tick"
        try:
            self._upd(dt)
        finally:
            now.app, now.action = was, act
        if self.eng is not None:
            self._commit()

    def _commit(self):
        import uitree as _S
        eng = self.eng
        sig = _S.ver_sum(eng.s._ver)
        if sig != self._csig:
            self._csig = sig
            _S.commit(eng)

    def held_frame(self, ws, cv, dt, render):
        """A frame under a pausing page: the page takes the input, and is
        drawn over the game's frame held when anything it shows moved."""
        eng = self.eng
        i = ws.input
        if i.pressed("b") or i.pressed("stop") or getattr(i, "typed", 0) == 27:
            if self.lift is not None:
                self.lift = None    # an item carried goes back where it was
                self._drag = False
                self.dirty = True
            elif self.shown().back:
                self._back()
        else:
            eng.keys(i)
        gp = getattr(i, "game_pointer", None)
        if gp is not None and (gp[2] or gp[3] or self.host.hold or self._drag):
            if not (self._grids and self._point(gp[0], gp[1], gp[2], gp[3])):
                eng.point(gp[0], gp[1], gp[2])
        i.spend_edges()             # the page took them,
        i.drop_edges()              # and a paced game's latch (#217) keeps none for its first tick after
        if not self.holds():
            self._held_on = False
            return                  # the input closed it, or showed a running page
        if render or self.dirty:    # the input it took acts in the pass that paints it
            self._draw_held(ws, cv, dt)

    def drawn(self, ws, cv, dt):
        """After a drawn `_draw`: a running page's layer over the frame, or
        a pausing page the tick opened over it."""
        self._framed = True
        self._fresh = True
        p = self.shown()
        if p is None:
            return
        if p.run:
            self.run_frame(ws, cv, dt)
        else:
            self._draw_held(ws, cv, dt)

    def _draw_held(self, ws, cv, dt):
        if not self._held_on:
            if self._fresh or self._held is None:
                self._keep(ws, cv)
            else:                   # the game drew nothing since: the frame kept stands
                self._held_on = True
                self.dirty = True
        lay = self._held
        r = self._rect
        if r[2] != cv.w or r[3] != cv.h:
            self._rect = r = (0, 0, cv.w, cv.h)
        buf = getattr(cv, "_buf", None)
        same = buf is not None and buf is self._buf_at       # it holds the last paint
        if self._lag and same:
            self.dirty = False      # the paint a lagging buffer was owed: this one lags nothing
        self._lag = False
        box = self._boxed and same and lay is not None and not self._owes()
        if box:
            b = self._box
            x0, y0, x1, y1 = b[0], b[1], b[2], b[3]
            cv.blit_strip_rect(lay, 0, 0, x0, y0, x1 - x0, y1 - y0)
            cv.clip(x0, y0, x1 - x0, y1 - y0)
            try:
                self._paint(ws, cv, r, dt)
            finally:
                cv.clip()
        elif self._owes() or self._boxed:
            if lay is not None:
                cv.blit_strip_rect(lay, 0, 0, 0, 0, lay.w, lay.h)
            self._paint(ws, cv, r, dt)
        else:
            return
        self._boxed = False
        self._buf_at = buf

    def cell_moved(self, g, was, now):
        """Grid `g`'s cursor stepped from cell `was` to `now`: the next paint
        owes those two cells alone (`_draw_held`), each with the item a
        lift carries raised over its top (moy_ui_items_paint)."""
        self._cell(g, was)
        self._cell(g, now)

    def _cell(self, g, k):
        b = self._box
        x, y = g.at
        cx, cy = x + (k % g.cols) * _CELL, y + (k // g.cols) * _CELL - _RAISED
        if not self._boxed:
            b[0], b[1], b[2], b[3] = cx, cy, cx + _CELL, cy + _CELL + _RAISED
            self._boxed = True
        else:
            b[0], b[1] = min(b[0], cx), min(b[1], cy)
            b[2], b[3] = max(b[2], cx + _CELL), max(b[3], cy + _CELL + _RAISED)

    def run_frame(self, ws, cv, dt):
        """After a drawn `_draw` under a running page: its layer painted
        where anything it shows moved, then copied over the frame."""
        p = self.shown()
        if p is None or not p.run:
            return
        x, y, w, h = p.rect
        if not p.fits:
            self._fits(p)
        lay = self._hud
        if lay is None or lay.w != w or lay.h != h:
            if lay is not None:
                lay.release()
            self._hud = lay = cv.new_layer(w, h)
            self._band = (0, 0, w, h)
            self.dirty = True
        if self._owes():
            lay.rect(0, 0, w, h, self._ground)
            self._paint(ws, lay, self._band, dt)
        cv.blit_strip(lay, x, y)

    def _fits(self, p):
        """A running page shorter than a row holds no row (N01): it does
        not scroll, so what its rect cuts would never show."""
        import uitree as _S
        node = p.node
        if node is not None and p.rect[3] < _ROW_H:
            k = _row_tall(node)
            if k is not None:
                raise _S.UIError(
                    "N01", 'a world="run" page %d pixels tall holds a %s, which is %d tall'
                    % (p.rect[3], k.kind, _ROW_H), where=k.where,
                    expected="a rect at least %d tall, or labels alone" % _ROW_H,
                    fix="rect=(x, y, w, %d), or ui.label lines in place of the %s" % (_ROW_H, k.kind))
        p.fits = True
        p.node = None

    def _keep(self, ws, cv):
        lay = self._held
        if lay is None or lay.w != cv.w or lay.h != cv.h:
            if lay is not None:
                lay.release()
            self._held = lay = cv.new_layer(cv.w, cv.h)
        lay.blit_strip(cv, 0, 0)
        self._held_on = True
        self._fresh = False
        self.dirty = True

    def _owes(self):
        import uitree as _S
        sig = _S.ver_sum(self.eng.s._ver)
        if sig != self._sig:
            self._sig = sig
            self.dirty = True
        return self.dirty

    def _paint(self, ws, cv, rect, dt):
        if self._skin is not None and not self._skin_on:
            self._skin_on = _ui_draw.skin_set(self.pl.run.project.sheet, *self._skin)
        host = self.host
        eng = self.eng
        th = self._theme(ws.theme_colors)
        host.whole()                # its ground was put back whole: every node draws
        host.begin(cv, th, rect, False)
        eng.paint(dt, cv, th, rect, False)
        owed = host.owed or host.owes() or eng.owes
        self.dirty = bool(owed or host.due())
        self._lag = self.dirty and not owed         # due only for a buffer that lags (`_draw_held`)
        if self._drag and self.lift is not None:
            g, k = self.lift
            t = g.row(k)
            if t is not None:       # the item a finger carries, over the page
                self._verbs[0](t[0], self._px - 8, self._py - 8, self._skin_key(), 2)

    # -- items (the spike's `ui.items`, #461)

    def items(self, key, model, cols=4, rows=1, move=None, **p):
        """A grid of `model`'s rows as item cells, `cols` by `rows`, each row
        a cell (its `tile` on the game's sheet, -1 none, and its `count`):
        the d-pad walks the cells, A lifts the item in one and A again drops
        it in another, of this grid or another on the page, B puts it back;
        a finger presses, drags and lets go. The drop runs action `move`
        handed the two cells, from and to, each (grid key, index): it takes
        "cells". A canvas the page lays out, 24 pixels a cell (the skin's
        item 9-slice), its cells drawn in C (moy_ui_items_paint) from the
        sheet `ui.skin` names, or the sheet alone where the game names no
        skin."""
        import uitree as _S
        if move is not None:
            _S._action(move, "cells", "ui.items %s move=" % key, _S._caller(), seen=False)
        if self._skin is None:
            self._skin = ((None, None, None, None), 0)
            self._skin_on = False
        g = self._grids.get(key)
        if g is None:
            g = self._grids[key] = _Items(self, key, model, cols, rows, move)
        return _S.canvas(key, g.draw, w=cols * _CELL, h=rows * _CELL, reads=(model,),
                         keys=g.keys, hint="Lift", **p)

    def _skin_key(self):
        return self._skin[1] if self._skin is not None else 0

    def _drop(self, g, k):
        """The item lifted dropped on cell `k` of grid `g`: the cart's move."""
        src, self.lift = self.lift, None
        self._drag = False
        self.dirty = True
        if src is None or (src[0] is g and src[1] == k):
            return
        eng = self.eng
        act = eng.actions.get(g.move or src[0].move)
        if act is not None:
            eng.run_action(act, ((src[0].key, src[1]), (g.key, k)), "items")

    def _point(self, px, py, click, down):
        """A finger on a grid: a press lifts the item under it, a drag
        carries it, the release drops it on the cell under it (or puts it
        back). Whether the grids took it."""
        if click and not self._drag:
            for g in self._grids.values():
                k = g.cell_at(px, py)
                if k is not None and g.row(k) is not None:
                    self.lift = (g, k)
                    self._drag = True
                    self._px, self._py = px, py
                    self.dirty = True
                    return True
            return False
        if not self._drag:
            return False
        self._px, self._py = px, py
        self.dirty = True
        if not down:
            for g in self._grids.values():
                k = g.cell_at(px, py)
                if k is not None:
                    self._drop(g, k)
                    return True
            self.lift = None
            self._drag = False
        return True

    def close(self):
        """The run ends: the pages' store and layers let go."""
        eng, self.eng = self.eng, None
        if eng is not None:
            eng.leave()
            eng.forget()
        for lay in (self._held, self._hud):
            if lay is not None:
                lay.release()
        self._held = self._hud = None
        if self._skin_on:
            _ui_draw.skin_set(None, None)
            self._skin_on = False

    def _theme(self, th):
        """The theme the pages draw in: the console's, its inks the skin's."""
        if not self._inks:
            return th
        if self._th_of is not th:
            self._th_of = th
            self._th = dict(th)
            self._th.update(self._inks)
        return self._th
        if self.decl is not None:
            import uitree
            uitree.forget(self.decl)
            self.decl = None
