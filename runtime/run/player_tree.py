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
#   GameTree.push            open a page over the game
#   GameTree.pop             close the top page
#   GameTree.tick            the game's tick, its pages' timers run
#   GameTree.held_frame      one frame under a page that pauses the game
#   GameTree.match_tick      ...a match's tick, from both players' buttons
#   GameTree.digest          what a match compares of the pages
#   GameTree.run_frame       a running page's layer over the game's frame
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
keeps its own and opens pages over its frame (`GameTree`, below). A cart
whose state holds a `ui.doc` (a text editor's document) runs on the
Editor's kinds (`uitree_c.CEditorEngine`).

Canonical home is runtime/; build.sh stages a copy into the firmware
modules/ tree, as it does player.py. The engine is imported at a tree
cart's start, never at the Player's.
"""

import sys
from array import array
from binascii import crc32 as _crc32
import layout_base as _lb
import ui_draw as _ui_draw
from ticks import whole_ms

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


def unwound():
    """No code of any page runs now: the runaway watch's hard stop passes
    every `finally` that would have said so."""
    S = sys.modules.get("uitree")
    if S is not None:
        now = S._NOW
        now.app = now.action = now.importing = None
        now.building = now.frame = now.load_move = False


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
        self._compiled(eng, ns)
        eng.rooms = pl.ui_rooms
        eng.open()
        pl.ui[0] = self._host.ctx   # the open's fresh context: the run's frame is its

    def _compiled(self, eng, ns):
        """The engine handed the cart's root page compiled ahead of time,
        where the image holds the one of the main that runs: found by that
        text's length and crc32, so an edited main's page is built."""
        import uitree_aot as _aot
        if not _aot.BLOBS:
            return
        code, text = self.pl.code, self.pl.main_text
        src = code.src if code is not None else None
        if src is None and text is not None:
            text = text.encode()
            src = (len(text), _crc32(text) & 0xFFFFFFFF)
        if src is not None:
            eng.compiled = _aot.cart_blob(src[0], src[1])
            if eng.compiled is not None:
                eng.names = _aot.Names(ns)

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
        room = pl.face.ui_room()
        pics = self.engine.pics
        if pics is not None and pics.idle_owed:
            pics.idle_step()            # one owed picture a frame, before it paints
        kept = pl.face.may_stand()
        if kept and self.engine.still(room, desk):
            self._host.rest()          # nothing the frame took shows on the page
        else:
            if kept:
                self._host.kept()
            self.engine.paint(self.dt, cv, pl.ws.theme_colors, room, desk)
        pics = self.engine.pics
        if pics is not None and pics.idle_owed:
            pl.face.owe()               # a picture to come: the next frame's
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
    """The UI tree API as a game is handed it: the app's names, with `push`
    and `pop` answering a game too (`GameTree`)."""


class _GameDamage:
    def __init__(self, gt):
        self.gt = gt

    def all(self):
        self.gt.dirty = True


# The look's tokens a skin's inks stand in for (ui_draw._TOKENS).
_INKS = (("ink", "chrome_ink", "title_ink", "value_ink"), ("ink_dim", "chrome_ink_dim"),
         ("selection_ink", "focus"))


class _Seat:
    """One player's buttons of a match's tick, as the input a page takes:
    the keys, the pointer and a held key's repeats are one console's own and
    cross no air, so it has none."""

    typed = mods = 0

    def __init__(self, np):
        self.np = np
        self.names = np._buttons
        self.bits = 0

    def take(self, player):
        self.bits = self.np.pressed[player]
        return self

    def pressed(self, name):
        n = self.names
        return name in n and bool(self.bits >> n.index(name) & 1)

    steps = pressed

    def any_pressed(self):
        return self.bits != 0

    any_held = any_pressed


# The digest's basis, and the tick of each checkpoint's 32 it is told for
# (native/moy_play/moy_match.h: MOY_MATCH_CHECK_EVERY less MOY_MATCH_TOLD_LAG).
_BASIS, _EVERY, _TOLD = 2166136261, 32, 28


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
      its pages read (`run`), and its timers (`ui.after`) run on the ticks:
      one fires at the first tick its time has passed at, a page open or not.
    - `ui.skin(...)` names the 9-slices and inks the pages draw in, from the
      game's own sheet (`moy_ui.skin_set`).
    - In a match a page is both players' (`match_tick`): it steps inside the
      tick from the two players' buttons, on both consoles alike, and what it
      holds is told to the match's world check."""

    def __init__(self, pl):
        self.pl = pl
        self.eng = None             # the engine, made as the game starts
        self.host = None
        self.decl = None
        self.game = array("i", [0] * 6)     # the page shown, its own props (moy_uitree.h's uit_page_game)
        self._game_of = None        # ...the engine's lowered page they are of
        self.dirty = True           # the page's last paint is not what it shows
        self._held = None           # the game's frame under a pausing page
        self._held_on = False       # ...kept for the page shown now
        self._hud = None            # the layer a running page paints into
        self._hud_of = None         # ...and the page it holds
        self._band = None           # ...its rect, as the engine paints it
        self._rect = (0, 0, 0, 0)   # the held frame's rect, as the engine paints a page over it
        self._box = array("i", [0, 0, 0, 0])    # what the paint owed changes: x0, y0, x1, y1
        self._step = array("i", [0, 0, 0, 0])
        self._boxed = False         # ...a paint owed there alone (`_draw_held`)
        self._buf_at = None         # the buffer the last paint drew into
        self._lag = False           # ...the paint owed next is owed only to another buffer, which lags it
        self._sig = -1              # the state's version sum the last paint drew
        self._csig = -1             # ...the last commit after the game's code
        self._upd = None            # the game's code its tick runs
        self._framed = False        # the game has drawn a frame a page can hold
        self._fresh = False         # ...one the frame kept is not
        self._seat = None           # a match's player's buttons, as the page takes them
        self._th = None             # the theme the pages draw in, and the one it is made from
        self._th_of = None
        self._cells = None          # the skin's blocks on the sheet, and the sheet's key
        self._key = 0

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
        api.go = self.go
        ns["ui"] = api
        ns["__name__"] = name = "cart:" + str(cart.get("id") or cart.get("title") or "")
        uitree.named(name, True)

    def start(self, ns):
        """The cart's top level ran: its declaration found, and its engine
        made, whose first page is the first `ui.push`'s."""
        import uitree as _S
        import uitree_app as _app
        _S.named(None)
        self.decl = _S.decl_of(ns["__name__"])
        sk = self.decl.skin or _BARE
        self._cells, self._key = _ui_draw.skin_cells(sk[0]), sk[1]
        self.host = _ui_draw.AppHost()
        code = ns.get("_draw") or ns.get("_update") or ns["_init"]
        self.eng = eng = _app._engine_class(True)(code, self.host, _GameDamage(self), close=self._close, env=self)
        eng.bare = True             # the game's frame is its ground
        eng.band = False            # a game's page shows no hints band
        eng._made()
        eng.close()                 # its store holds the state; no page is open

    # -- the cart's calls

    def push(self, build, row=None):
        import uitree as _S
        eng = self.eng
        self.dirty = True
        if not eng._shut:
            now = _S._NOW
            was = now.app
            now.app = eng           # from the game's code too: over the page shown
            try:
                _S.push(build, row)
            finally:
                now.app = was
            return
        if not callable(build):
            raise _S.UIError("P01", "ui.push(%r) names no page" % (build,), fix="ui.push(PAGE), the page function")
        eng.pages[0] = build
        eng.open()
        self._held_on = False

    def pop(self):
        import uitree as _S
        eng = self.eng
        if _S._NOW.app is eng and _S._NOW.action != "tick" and len(eng.pages) > 1:
            _S.pop()
            self.dirty = True
            return
        self._close()

    def go(self, build):
        import uitree as _S
        raise _S.UIError("N09", "ui.go in a game", fix="ui.push opens a page over the game")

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
        eng.close()
        eng.pages = eng.pages[:1]
        eng.openers = []
        self._held_on = False
        self.dirty = True

    # -- the Player's

    def shown(self):
        """The shown page's own props (`game`), or None with no page open."""
        eng = self.eng
        if eng is None or eng._shut:
            return None
        if eng.root is None:        # pushed or popped since: built now
            eng._bind()
            eng._ready()
            self._game_of = None
        if self._game_of is not eng.pages[-1]:
            self._game_of = eng.pages[-1]
            eng._x.page_game(self.game)
        return self.game

    def pausing(self):
        """Whether the page shown pauses the game."""
        g = self.shown()
        return g is not None and not g[0]

    def holds(self):
        """Whether a page that pauses the game is shown over a frame of it."""
        return self._framed and self.pausing()

    def run(self, fn, *a):
        """Run the game's code `fn` as the pages' handler: it writes the
        state they read."""
        import uitree as _S
        now = _S._NOW
        eng = self.eng
        was, act = now.app, now.action
        eng._bind()
        now.app, now.action = eng, "tick"
        try:
            fn(*a)
        finally:
            now.app, now.action = was, act
        sig = _S.ver_sum(eng.s._ver)
        if sig != self._csig:
            self._csig = sig
            _S.commit(eng)

    def tick_with(self, update):
        """The game's `_update` (None: it has none), run as the pages' handler."""
        self._upd = update
        return self.tick

    def tick(self, dt):
        self.clocked(1, dt)
        if self._upd is not None and not self.holds():      # (a timer's page holds it from here)
            self.run(self._upd, dt)

    def clocked(self, n, dt):
        """`n` ticks of the pages' clock, which `ui.after` counts, and the
        posts and timers due at it."""
        eng = self.eng
        if n:
            eng.clock += whole_ms(n * dt, eng.clock_us)
        if eng.decl.posts:
            eng._posts()
        if eng.timers:
            eng._timers_due()

    def held_frame(self, ws, cv, dt, render):
        """A frame under a pausing page: the page takes the input, and is
        drawn over the game's frame held when anything it shows moved."""
        i = ws.input
        gp = getattr(i, "game_pointer", None)
        self._input(i, i.pressed("stop") or getattr(i, "typed", 0) == 27)
        if gp is not None and self.eng.root is not None and (gp[2] or gp[3] or self.host.hold):
            if not self.eng._x.items_point(gp[0], gp[1], gp[2], gp[3]):
                self.eng.point(gp[0], gp[1], gp[2])
            else:
                self.dirty = True
        elif gp is not None and self.eng.root is not None and self.eng._x.items_point(gp[0], gp[1], False, False):
            self.dirty = True       # a carried item let go
        i.spend_edges()             # the page took them,
        i.drop_edges()              # and a paced game's latch (#217) keeps none for its first tick after
        if not self.holds():
            self._held_on = False
            return                  # the input closed it, or showed a running page
        if render or self.dirty:    # the input it took acts in the pass that paints it
            self._draw_held(ws, cv, dt)

    def _input(self, i, leave=False):
        """The page's keys from input `i`: B puts a lifted item back, else is
        the page's way back; a grid of items takes the arrows and A while the
        keys are on it (one step a frame, a held arrow's repeats among them);
        the rest is the engine's."""
        eng = self.eng
        x = eng._x
        self.shown()
        if i.pressed("b") or leave:
            if x.items_back():
                self.dirty = True
            elif self.shown()[1]:
                self._back()
            return

        dx = bool(i.steps("right")) - bool(i.steps("left"))
        dy = bool(i.steps("down")) - bool(i.steps("up"))
        go = i.pressed("a") or i.pressed("run")
        if (dx or dy or go) and x.items_keys(dx, dy, 1 if go else 0, self._step):
            s, b = self._step, self._box
            if s[2] <= s[0]:
                self.dirty = True           # a lift or a drop: the whole grid, and what the model writes
            elif not self._boxed:
                b[0], b[1], b[2], b[3] = s[0], s[1], s[2], s[3]
                self._boxed = True
            else:
                b[0], b[1] = min(b[0], s[0]), min(b[1], s[1])
                b[2], b[3] = max(b[2], s[2]), max(b[3], s[3])
            eng._drain()
            return
        eng.keys(i)

    def match_tick(self, ws, cv, dt):
        """A match's tick under a pausing page, the same on both consoles: the
        two players' buttons in their order, each a pass of the page, which is
        laid out and painted every tick (focus moves through what was drawn),
        as keys and at the least row height whatever this console has."""
        eng, np = self.eng, self.pl.netplay
        seat = self._seat
        if seat is None or seat.np is not np:
            self._seat = seat = _Seat(np)
        floor, kind = _ui_draw._TAP_FLOOR[0], _ui_draw.input_kind()
        _ui_draw._TAP_FLOOR[0] = False
        _ui_draw.input_kind("keys")
        ms = _ui_draw._DT_MS[0]
        try:
            for p in (0, 1):
                if p and not np.pressed[p] or not self.pausing():
                    break           # (the first player closed it)
                _ui_draw.frame_dt(0 if p else 1000 * dt)
                self._input(seat.take(p))
                if self.pausing():
                    self.dirty = True
                    self._draw_held(ws, cv, dt)
        finally:
            _ui_draw._TAP_FLOOR[0] = floor
            _ui_draw.input_kind(kind)
            _ui_draw.frame_dt(ms)
        ws.input.spend_edges()
        ws.input.drop_edges()
        if not self.pausing():
            self._held_on = False

    def told(self, np):
        """After a match's tick: at the tick each checkpoint asks for, what
        the pages hold said as the game's world (moybyte.match_digest's)."""
        if np.frame % _EVERY == _TOLD:
            np.tree(np.frame, self.digest())

    def digest(self):
        """The pages' state as one word: the pages open, by their functions'
        names, the timers pending, and the engine's own (uit_digest)."""
        eng = self.eng
        t = [] if eng._shut else [b.__name__ for b in eng.pages]
        for at, act in eng.timers:
            t.append("%d %s" % (at, act.name))
        h = _BASIS
        for c in "\n".join(t).encode():
            h = ((h ^ c) * 16777619) & 0xFFFFFFFF
        eng._bind()
        x = eng._made()
        eng.committed()
        return x.digest(h) or 1

    def drawn(self, ws, cv, dt):
        """After a drawn `_draw`: a running page's layer over the frame, or
        a pausing page the tick opened over it."""
        self._framed = True
        self._fresh = True
        g = self.shown()
        if g is None:
            return
        if g[0]:
            self.run_frame(ws, cv, dt)
        elif self.pl.netplay is None:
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
        if self._boxed and same and not self._owes():
            b = self._box
            x0, y0, x1, y1 = b[0], b[1], b[2], b[3]
            cv.blit_strip_rect(lay, 0, 0, x0, y0, x1 - x0, y1 - y0)
            cv.clip(x0, y0, x1 - x0, y1 - y0)
            try:
                self._paint(ws, cv, r, dt)
            finally:
                cv.clip()
        elif self._owes() or self._boxed:
            cv.blit_strip_rect(lay, 0, 0, 0, 0, lay.w, lay.h)
            self._paint(ws, cv, r, dt)
        else:
            return
        self._boxed = False
        self._buf_at = buf

    def run_frame(self, ws, cv, dt):
        """After a drawn `_draw` under a running page: its layer painted
        where anything it shows moved, then copied over the frame."""
        g = self.game
        x, y, w, h = g[2], g[3], g[4], g[5]
        lay = self._hud
        if lay is None or lay.w != w or lay.h != h:
            if lay is not None:
                lay.release()
            self._hud = lay = cv.new_layer(w, h)
            self._band = (0, 0, w, h)
            self.dirty = True
        if self._owes():
            lay.rect(0, 0, w, h, self.decl.skin[3] if self.decl.skin else 0)
            self._paint(ws, lay, self._band, dt)
            self._hud_of = self.eng.pages[-1]
        cv.blit_strip(lay, x, y)
        self._hud_at = (x, y)

    def _keep(self, ws, cv):
        lay = self._held
        if lay is None or lay.w != cv.w or lay.h != cv.h:
            if lay is not None:
                lay.release()
            self._held = lay = cv.new_layer(cv.w, cv.h)
        lay.blit_strip(cv, 0, 0)
        if self._hud_of in self.eng.pages:      # a running page under this one still shows
            lay.blit_strip(self._hud, self._hud_at[0], self._hud_at[1])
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
        host = self.host
        eng = self.eng
        th = self._theme(ws.theme_colors)
        eng._started = True         # its clock and timers are the ticks' (`clocked`)
        eng.frame_no += 1
        _ui_draw.skin_set(self.pl.run.project.play_sheet, self._cells, self._key)  # this game's, while it paints
        try:
            host.whole()            # its ground was put back whole: every node draws
            host.begin(cv, th, rect, False)
            eng.paint(dt, cv, th, rect, False)
        finally:
            _ui_draw.skin_set(None, None)
        owed = host.owed or host.owes() or eng.owes
        self.dirty = bool(owed or host.due())
        self._lag = self.dirty and not owed         # due only for a buffer that lags (`_draw_held`)

    def close(self):
        """The run ends: the pages' store, layers and declarations let go."""
        import uitree as _S
        eng, self.eng = self.eng, None
        if eng is not None:
            eng.leave()
            eng.forget()
        for lay in (self._held, self._hud):
            if lay is not None:
                lay.release()
        self._held = self._hud = None
        _S.named(None)
        d, self.decl = self.decl, None
        if d is not None:
            _S.forget(d)

    def _theme(self, th):
        """The theme the pages draw in: the console's, its inks the skin's."""
        if self.decl.skin is None:
            return th
        if self._th_of is not th:
            self._th_of = th
            self._th = dict(th)
            for names, c in zip(_INKS, self.decl.skin[2]):
                if c is not None:
                    for n in names:
                        self._th[n] = c
        return self._th


_BARE = ((None, None, None, None), 0)       # a game that names no skin: its sheet alone, for its items
