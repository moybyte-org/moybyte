# Map (grep -n a name to jump there):
#   AppFace             a run's app-cart face, one object the Player holds
#   AppFace.page_ctx    the UI context the page draws in
#   AppFace.typing      whether a field takes the keys
#   AppFace.begin       a pass of ui verbs starts: its input, its owed redraw
#   AppFace._page_due   whether the page's picture is kept or its slide draws
#   AppFace.close       the pass ends: what it changed of the canvas
#   AppFace.at_rest     whether a frame may stand undrawn (rest, still, keeps)
#   AppFace.back        the host's back into the app
#   AppFace._input_active  whether this frame's input reaches the page
"""The app-cart face of a run: what a cart with the shell's bar (a tool, an
app or a script; `Player.is_app`) shows the host besides its frames -- the
room its `ui` frame lies in and the word that says how it draws, the field
focus (`typing`, `ball_steps`), the host's back and cancel into the app, and
a Python app's pass of `ui` verbs: its input, its drawn-on-change debt and
what it changed of the canvas.

`AppFace` is one object the Player holds (`player.face`). It keeps the
state of a Python app's pass; the run's own state stays on the Player, where
a frame reads it (`ui`, `focus_editor`, `_tool`). A frame calls no
method through it: the Player binds `begin` and `close` once
(`Player.__init__`), and the cart's `cls` and `background` are bound into
the namespace at the start.

Canonical home is runtime/; build.sh stages a copy into the firmware modules/
tree, as it does player.py.
"""

from array import array as _array

from cart_api import CART_BUTTONS
_NET_BUTTONS = CART_BUTTONS[:7]       # an app's UI reads the seven its engine knows (moy_ui)
from moy_input import pointer_state as _pointer_state
from system_api import look_app as _look_app
import layout_base as _layout_base
import ui_draw as _ui_draw
from ui_draw import (ui_owes as _ui_owes, ui_moving as _ui_moving, UI_IN_LEN as _UI_IN_LEN, _P_MIDDLE, _PB_MIDDLE,
                     _IN_REP as _UI_IN_REP, _IN_KEYREP as _UI_IN_KEYREP)

# The words of `ui_face` (native/moy_ui/moy_ui_run.h's MOYCORE_UI_FACE_*).
_FACE_WINDOW, _FACE_DESK, _FACE_LOOK, _FACE_TAP, _FACE_FS_SHIFT = 1, 2, 4, 8, 8

_run_pan = _ui_draw._C.api_run_pan
_ctx_pan = _ui_draw._C.api_pan
_run_due = _ui_draw._C.api_run_due      # whether the run's page has a frame to draw
_UITREE_EXT = "moybyte.uitree"
_WHOLE = 32767                  # a change's region that is all of the canvas (moy_ui_api_change_box)

_UI_MASKS = [0, 0]                      # reused: the frame's button masks
_P_LIVE = 1                             # moy_ui_api.h's MOY_UI_P_LIVE: a pointer over the page
_P_DOWN = 2 | 4                         # moy_input.h's MOY_INPUT_P_HELD | MOY_INPUT_P_CLICK
_UI_POINTER = [0, 0, 0, 0]              # reused: moy_input.pointer_state's answer


def steps(inp, a, i):
    """The frame's steps beyond its presses for an app's page into a[i] and
    a[i + 1] (moy_ui_api.h's MOY_UI_IN_REP and MOY_UI_IN_KEYREP): the input
    table's `rep_word` (a held direction's repeats, the trackball's steps) and
    a held key's typing repeats, as an app's host gathers them
    (ui_host.AppHost.keys)."""
    rw = getattr(inp, "rep_word", 0)
    kn = getattr(inp, "key_repeats", 0)
    a[i] = rw - 0x100000000 if rw >> 31 else rw
    a[i + 1] = (inp.repeat_key & 0xFFFF) | kn << 16 if kn else 0


class AppFace:
    """The app-cart face of the Player `pl` (above)."""

    def __init__(self, pl):
        self.pl = pl
        self.on_change = False       # an app on the verbs: drawn on change (animates())
        self._masks = None            # ws.input.button_masks, bound for an app's run
        self.rests = False          # an app whose page says itself what it owes (`rest`): a Lua or compiled one
        self._title = ""            # ...and the page its last frame named,
        self._way = False           # ...and whether it had a way back
        # The pages' slide (moy_ui_api.h's THE PAGES' SLIDE) as the run's last frame has it: its
        # state, how far, the width, where a glide goes, and the three pages' keys.
        self.pan = _array("i", [0] * 8)
        self._kept = False            # whether its canvas kept the page for the frame begun last
        self._owe = 0                 # drawn frames it still owes after the last change
        self.carried = False          # the frame at hand drags the run's window (`rides`)
        # An app on the verbs draws through its app host (`begin`):
        # whether its pass is drawing now, whether a clear broke its floor,
        # and what drew over its page after the pass (the FPS chip).
        self._uh = None
        self._pass = False
        self._broke = False
        self._over = _array("i", [0] * 4)
        # What the painted frame `change_f` changed of the run's canvas, as
        # its pass's plan said (`AppHost.change_box`): x0, y0, x1, y1, then
        # the region R it drew no more than that inside (what lies outside R
        # it drew whole), and 1 where known -- which the window's composite
        # reads.
        self.change = _array("i", [0] * 9)
        self.change_f = -1
        # What the last drawn pass drew from (`still`): the pointer's x, y
        # and flags, whether the run was deaf, the look's generation; and
        # whether a pass has drawn since the run's frame of verbs began.
        self._saw = _array("i", [0] * 5)
        self._drew = False
        self._cls = None
        self._bg = None
        self._bg_on = False
        self.pad = 0                  # X and Y the system menu pressed, for the run's next frame

    def reset(self):
        """The run's frame of `ui` verbs ends: a start, an exit. What the
        run bound goes with it: kept past its end, each is a block made in
        the run that lasts wherever the gc heap then stood."""
        self.pl.ui = None
        self._uh = None
        self._masks = None
        self._cls = None
        self._bg = None
        self.on_change = self.rests = False
        for i in range(7):
            self.pan[i] = 0
        screens = getattr(self.pl.ws, "screens", None)
        if screens is not None and screens.slide.whose is self.pl:
            screens.slide.forget()      # its pages' pictures
        self._pass = False
        self._drew = False

    def bind(self, ns, cart):
        """Give a Python app or script its frame (`Player.ui`), which its UI
        tree page draws in, and draw it on change unless it animates. A Lua
        or compiled app's frame is its run's own (the snapshot the run's
        begin reads, `ui_room`/`ui_face`), so it gets no Python one."""
        pl = self.pl
        if cart.get("runtime", "python") == "python":
            self._uh = _ui_draw.AppHost(_look_app(cart))
            pl.ui = [self._uh.ctx, _array("i", [0] * _UI_IN_LEN), pl.run.canvas]
        # Bound once: a getattr that finds a method allocates its
        # bound method every frame.
        self._masks = getattr(pl.ws.input, "button_masks", None)
        # An app on the verbs is drawn on change, as a shipped app is
        # (docs/history/ui_api_2026-10.md, "Drawn on change"), unless its
        # manifest says it animates. One that plays sound keeps every
        # frame too, so what it sounds keeps its time.
        self.on_change = (pl._app_id is not None and not pl.script
                          and cart.get("animates") is not True
                          and "audio" not in (cart.get("permissions") or ()))
        rt = cart.get("runtime")
        self.rests = self.on_change and (rt == "wasm" or (rt == "lua"
                                         and _UITREE_EXT in (cart.get("extensions") or ())))
        self._owe = 2
        self._drew = False
        self._bg_on = False
        if self.on_change and "cls" in ns:
            # a clear lands under any floor: the frame draws whole;
            # a declared background clears every frame
            self._cls = ns["cls"]
            ns["cls"] = self.cls
            self._bg = ns.get("background")
            if self._bg is not None:
                ns["background"] = self.background

    def host(self):
        """The run's app host: what a Python cart's UI tree engine is hosted
        on (`player_tree.CartTree`)."""
        return self._uh

    def owe(self):
        """The run owes a frame: what its page drew is no longer what it
        shows (a UI tree engine's damage)."""
        if self._owe < 1:
            self._owe = 1
        self.pl.ws.request_frame()

    def content_rect(self):
        """What the console's bars leave of the run's surface: a script's console's page
        (runtime/apps/text_console.py), whose `ui_room` is the whole canvas."""
        return self.pl.ws.app_content_rect()

    def ui_room(self):
        """The rect the run's `ui` frame lies in: an app's `content_rect()`,
        its surface less the host's bars, so `ui.page` lies below them on
        every tier (each tier's begin reads it here: this face's
        `begin`, the snapshot of a Lua or compiled run, a native or WASI
        app's frame words); None, the whole canvas, for a game."""
        pl = self.pl
        return self.content_rect() if pl._app_id is not None else None

    def ui_face(self):
        """How the run's `ui` frame draws, as one word (native/moy_ui/
        moy_ui_run.h's MOYCORE_UI_FACE_*) a Lua, compiled, WASI or native
        run's snapshot carries, so its verbs draw what this face's
        `begin` draws for a Python app: whether the surface is a window's
        body, whether the frame lays out on the desk's rows, whether it is a
        responsive app's (the shell's look, its faces and colours), whether
        the board's tap floor stands (`ui_draw.tap_floor`), and the font
        scale: the shell's where the app owns a surface of its own (the
        system canvas, or the canvas a window lends it, which carries no
        scale of its own), as `Player._layout_args` tells it; else the
        canvas's. A game's is its window bit and the tap floor its pages'
        rows meet: the cart's look at scale 1."""
        pl = self.pl
        ws = pl.ws
        f = _FACE_WINDOW if ws.windowed_chrome else 0
        if _ui_draw.tap_floor():
            f |= _FACE_TAP
        if pl._app_id is None:
            return f
        run = pl.run
        if run.app_full_canvas and _layout_base.metric_class() == _layout_base.DESK:
            f |= _FACE_DESK
        if pl._responsive:
            f |= _FACE_LOOK
        fs = (ws.look.effective_font_scale() if run.app_full_canvas
              else getattr(run.canvas, "font_scale", 1))
        return f | (fs if fs > 1 else 1) << _FACE_FS_SHIFT

    def page_ctx(self):
        """The ui context whose top page names the host's bar: the Player's
        for a Python app, the run's own (`ui_draw.RUN_UI`) for any other
        (a Lua or compiled app's); None for a game, before a frame, and for
        a WASI or native app, which draws its screen whole (`own_screen`):
        the run's context (native/moy_ui/moy_ui_run.c) answers for the last
        Lua or compiled run, which may still be open."""
        pl = self.pl
        if pl.lua is not None:
            own = getattr(pl.lua, "own_screen", False)
            return _ui_draw.RUN_UI if pl._tool and not own else None
        ui = pl.ui
        return ui[0] if ui else None

    def ball_steps(self):
        """Whether the trackball steps this run's page, as it steps every
        surface that takes the keys (`InputPolicy.ball_steps`): an app's,
        unless a caret holds the keyboard (its editor handle takes the roll
        as arrows, `InputRouter.nav`); a game's trackball is its pointer."""
        pl = self.pl
        return pl._tool and pl.focus_editor is None

    def typing(self):
        """Whether the run takes typed bytes, which the input policy puts the
        keyboard in text mode for while it holds the keys: the cart asked
        (`textmode()`, a script's console), an editor handle holds the
        keyboard, or an app's page has a field whose edit is open -- one rule for
        every runtime: the Python verbs' context, or the run face a Lua or
        compiled app draws through. On a T-Deck W A S D then type and press
        no direction (native/moy_input/moy_kbd.c)."""
        pl = self.pl
        if pl.run.textmode or pl.focus_editor is not None:
            return True
        if not pl._tool or pl.cart_error is not None:
            return False
        lua = pl.lua
        if lua is not None:
            return not getattr(lua, "own_screen", False) and _ui_draw.run_typing()
        tree = pl.tree
        if tree is not None and tree.typing():
            return True
        ui = pl.ui
        return ui is not None and _ui_draw.app_typing(ui[0])

    def typing_ctx(self):
        """The context of the run's page a field types on, for the
        on-screen keyboard: a Lua or compiled app's run face
        (`ui_draw.RUN_CTX`), else the Python verbs' context; None with no
        page drawn."""
        pl = self.pl
        if pl.lua is not None:
            return _ui_draw.RUN_CTX
        ui = pl.ui
        return ui[0] if ui is not None else None

    def begin(self, ws, render=True):
        """Begin a Python app's frame (its UI tree, docs/app_api_v1.md §3) over
        the input its btn() and touch() read, in the run snapshot's shape,
        before its update, so its context's `api_keys_taken` answers there.
        A pass that draws nothing (`render` False) begins none: the engine
        keeps the last frame's stops, focus and gesture for the next.

        The frame begins through the run's app host (`AppHost.run`), the
        path every shell app's frames take: where the run has an editor
        handle open and drawn, the engine may plan it a shift frame -- its
        text view's fling, glide or a keyed step moved out of the frame
        before, or its changed rows drawn alone
        (docs/history/scroll_and_text_2026-10.md §5). Any other run draws whole."""
        pl = self.pl
        inp = ws.input
        tree = pl.tree
        if not render:
            if tree is not None:
                tree.input()
            if self.on_change and self._input_active(inp):
                self._owe = 2
            return
        ctx, a, cv = pl.ui
        host = self._uh
        bm = self._masks
        if bm is not None:
            m = bm(_NET_BUTTONS, None, _UI_MASKS)
        else:
            m = _UI_MASKS
            m[0] = m[1] = 0
            for i in range(len(_NET_BUTTONS)):
                if inp.held(_NET_BUTTONS[i]):
                    m[0] |= 1 << i
                if inp.pressed(_NET_BUTTONS[i]):
                    m[1] |= 1 << i
        st = _pointer_state(inp, _UI_POINTER)
        a[0], a[1] = m[0], m[1]
        a[2], a[3], a[4] = st[0], st[1], st[2]
        a[5] = int(getattr(inp, "last_key", 0) or 0)
        a[6] = int(getattr(inp, "mods", 0) or 0)
        a[7] = getattr(inp, "wheel_x", 0)
        a[8] = getattr(inp, "wheel_y", 0)
        steps(inp, a, _UI_IN_REP)
        if getattr(inp, "pointer_buttons", 0) & _PB_MIDDLE:
            a[4] |= _P_MIDDLE
        if self.carried:
            self.carried = False
            a[4] = 0                    # the finger that drags the window is none of the page's
        fed = pl.focus_editor
        deaf = pl.deaf or pl.detached
        self._note_saw(st, deaf)
        if deaf:
            a[0] = a[1] = a[5] = a[6] = 0   # the keys are another window's
            a[_UI_IN_REP] = a[_UI_IN_KEYREP] = 0
        elif fed is not None:
            a[0] = a[1] = a[5] = 0      # the keys are the focused editor handle's
            a[_UI_IN_REP] = a[_UI_IN_KEYREP] = 0
        if fed is not None:
            if a[4] and fed.claims(a[2], a[3]):
                a[4] = _P_LIVE          # its own gesture (a mouse's, a selection's): a hover
        # an app on the whole surface (a desk's window, or its glass) lays out
        # on the desk's rows there; the fixed raster is the handheld's
        desk = pl.run.app_full_canvas and _layout_base.metric_class() == _layout_base.DESK
        if tree is not None:
            tree.input()
            if not self._bg_on:
                tree.aim(host, self._over)  # the engine plans its page's frame
            else:
                host.whole()
        else:
            ed = self._note() if not self._bg_on else None
            if ed is None or (self._over[2] and ed.meets(self._over)):
                host.whole()            # nothing vouches for the page's pixels
            else:
                ed.aim(host)            # a caret's step lands as this frame's shift
        kept = not self._over[2]
        self._over[2] = 0
        _ui_draw.say_lost(ctx)
        # On a desk the run's canvas is its window's own, which only the run
        # draws (`holds`): it holds the page as the run's last frame left it.
        own = self.holds(cv)
        self._kept = own and kept and not self._bg_on
        if own:
            _ui_draw.window_frame(2)
        _ui_draw._C.api_pans(ctx, ws.screens.slide.pages(pl))
        away = fed is not None or (tree is not None and tree.typing())
        try:
            settled = host.run(cv, ws.theme_colors, self.ui_room(), a, desk, ws.windowed_chrome,
                               away, deaf=deaf)
        finally:
            if own:
                _ui_draw.window_frame(0)
        self._pass = True
        self._broke = False
        if self.on_change:
            # A frame that moved anything owes the next, which paints the
            # state it left (a verb acts after its part drew, a tap on the
            # note moves the caret after the note drew); a frame with nothing
            # going on pays off one.
            if (not settled or self._input_active(inp) or _ui_owes(ctx)
                    or _ui_moving(ctx)):
                self._owe = 2
            elif self._owe:
                self._owe -= 1

    def _page_due(self):
        """A page with one beside it drew: its picture is due, once it rests."""
        if not self.pan[4]:
            return
        slide, ch = self.pl.ws.screens.slide, self.change
        if ch[8] and ch[6] == _WHOLE:
            slide.spot(self.pl, self.pan[4], ch)
            self.pl.ws.still_quiet()
        else:
            slide.drew(self.pl.ws.pointer.down)

    def peeks(self):
        """Whether the app's front draws the page beside the shown one when it is asked
        (native/moy_ui/moy_ui_api.h's PEEK): a Lua app's."""
        return self.rests and getattr(self.pl, "lua", None) is not None

    def owes_page(self):
        """Whether the page the run drew last has more to show with no input, a picture still to come."""
        return bool(_run_due())

    def page_key(self):
        """The key of the page that shows, 0 where none is beside it."""
        return self.pan[4]

    def may_stand(self):
        """Whether the run's canvas holds the page of the frame begun as the one before drew it, so
        its tree's page may stand (`uit_still`, `AppHost.rest`)."""
        return self._kept and self._uh.holds

    def _note(self):
        """The one editor handle the run's pass drew last, else None."""
        pl = self.pl
        ed = None
        for e in pl.editors:         # a closed one draws nothing
            if e.live:
                if ed is not None:
                    return None
                ed = e
        return ed if ed is not None and ed.drawn_in(self._uh) else None

    def close(self):
        """The app's pass is done: a frame whose pass a clear broke said so
        as it drew (`cls`); the frame's change is the engine's, and
        what it changed of the canvas (`change`) its plan's."""
        self._pass = False
        self._drew = True
        ch = self.change
        self.change_f = _ui_draw.painted()
        if self._broke:
            _ui_draw._CHANGE[0] = None  # it drew whole from the clear on
            ch[8] = 0
        else:
            ch[8] = 1 if self._uh.change_box(ch) else 0
        if self._uh is not None:
            _ctx_pan(self._uh.ctx, self.pan)
            self._page_due()
            self._bar_due()

    def _bar_due(self):
        """The page drawn last took the bar off or has it back (`ui.page`'s `bar`): the bar's rows
        change a frame after it."""
        ctx, run = self.page_ctx(), self.pl.run
        bare = ctx is not None and _ui_draw.page_barless(ctx)
        if bare != run.barless:
            run.barless = bare
            self.owe()
        is_ = 0 if ctx is None else _ui_draw.page_over(ctx)
        over, run.page_stays = is_ & 1 != 0, is_ & 2 != 0
        if over != run.page_over:
            run.page_over = over
            self.owe()

    def still(self):
        """Whether this painted frame may leave the app's page as its last
        pass drew it, without a pass: a Python app drawn on change whose
        canvas only the run draws (`holds`), with no frame of its own to draw
        (`animates`), nothing marked dirty, no key, step or modifier it
        reads, the pointer up and marking what the last pass marked (where
        it saw it, or a hover that moved along one mark), its focus,
        look and layout as they were, and nothing drawn over its page since
        (the FPS chip, `overdrew`). The frames a desk paints for another
        part of it -- a live wallpaper, a game's window -- then cost the app
        nothing (`unchanged`)."""
        pl = self.pl
        ui = pl.ui
        ws = pl.ws
        if ws.frame_state.dirty or not self._stands():
            return False
        st = _pointer_state(ws.input, _UI_POINTER)
        saw = self._saw
        if st[2] & _P_DOWN or st[2] != saw[2] or saw[3] != (1 if pl.deaf or pl.detached else 0):
            return False
        return (st[0] == saw[0] and st[1] == saw[1]
                or ui is not None            # (a hover that moved along what it marks)
                and bool(_ui_draw._C.api_hover_same(ui[0], st[0], st[1], st[2] & _P_LIVE)))

    def _stands(self):
        """`still`, but for what the console marked dirty and the pointer."""
        pl = self.pl
        ui = pl.ui
        if (not self.on_change or not self._drew or pl.netplay is not None
                or (ui is None and not self.rests)):
            return False
        ws = pl.ws
        if (self._over[2] or not self.holds(pl.run.canvas if ui is None else ui[2])
                or self.animates() or self._saw[4] != ws.look.look_gen):
            return False
        i = ws.input
        if not (pl.deaf or pl.detached) and (getattr(i, "typed", 0) or getattr(i, "key_repeats", 0)
                                             or getattr(i, "rep_word", 0) or getattr(i, "mods", 0)):
            return False
        return not (pl._app_layout is not None and pl._layout_moved(False))

    def rides(self):
        """Whether the page stands while its window is dragged: the drag marks
        every frame dirty and holds the pointer down, neither the page's. A
        Python app's, which has no tick to miss; the frame after the release
        draws it with what came meanwhile. A pass this frame needs all the
        same hears no pointer (`carried`): the window trails the finger by a
        pixel or two, and a page told of it would never settle."""
        self.carried = True
        return self.pl.ui is not None and self._stands()

    def _note_saw(self, st, deaf):
        saw = self._saw
        saw[0] = st[0]
        saw[1] = st[1]
        saw[2] = st[2]
        saw[3] = 1 if deaf else 0
        saw[4] = self.pl.ws.look.look_gen

    def keeps(self):
        """Before a frame of an app whose page says what it owes (`rests`): where its canvas holds the
        page as its last frame left it (`holds`, nothing drawn over it since), a scroll's frame may
        move those pixels and one that shows nothing new stands (moy_ui_run_keeps)."""
        if not self.rests:
            return
        pl = self.pl
        cv = pl.run.canvas
        self._kept = self.holds(cv) and not self._over[2]
        self._over[2] = 0
        sides = pl.ws.screens.slide.pages(pl)
        if sides:
            _ui_draw._C.api_run_pans(sides)
        if self._kept:
            cost = getattr(cv, "SHIFT_COST", None)
            _ui_draw._C.api_run_keeps(_ui_draw._PF, -1 if cost is None else cost)
        elif self.takes_turns(cv):
            _ui_draw._C.api_run_turns(_ui_draw._PF, getattr(cv, "RETAINED_FRAMES", 1))

    def at_rest(self):
        """`still`, for an app whose page says what it owes (`rests`): its tick runs, its page is not
        drawn."""
        return self.rests and self.still()

    def lands(self):
        """Whether the engine's begin waits for the last frame's copy itself, before it writes the
        canvas the copy reads (`WindowPaint._page_onto`)."""
        return self.rests

    def rest(self, drew):
        """After a tick of an app whose page says what it owes (`rests`): what that is. One that drew
        as a Python app's frame does (`begin`); one that drew nothing asks for a frame where what it
        ran moved the page. A compiled app that draws no page of the tree owes every frame."""
        if not self.rests:
            return
        pl = self.pl
        ws = pl.ws
        due = _run_due()
        st = _pointer_state(ws.input, _UI_POINTER)
        if not drew:
            _run_pan(self.pan)          # a value of the page beside may have moved
            if (due or st[2] != self._saw[2]) and self._owe < 1:    # (a pointer gone takes its mark along)
                self._owe = 1           # its own frame (`animates`): the desk about it owes none
            return
        self._drew = True
        ch = self.change
        self.change_f = _ui_draw.painted()
        ch[8] = 1 if self._kept and _ui_draw._C.api_run_changed(ch) else 0
        _run_pan(self.pan)
        self._page_due()
        self._note_saw(st, pl.deaf or pl.detached)
        if self._input_active(ws.input):
            self._owe = 2
        else:                           # its page says when it is done, so it owes no frame past that
            self._owe = 1 if due else max(0, self._owe - 1)
        title = _ui_draw.page_title(_ui_draw.RUN_UI)
        way = self._app_back(False)
        if title != self._title or way != self._way:
            self._title = title         # the bar names the page, and has its Back, a frame after it
            self._way = way
            self.owe()
        self._bar_due()

    def unchanged(self):
        """This painted frame changed nothing of the run's canvas (`still`):
        an empty change inside a region of the whole canvas, which the
        window's composite reads as nothing to copy but what the buffer it
        paints lags."""
        ch = self.change
        cv = self.pl.run.canvas
        ch[0] = ch[1] = ch[2] = ch[3] = ch[4] = ch[5] = 0
        ch[6] = cv.w
        ch[7] = cv.h
        ch[8] = 1
        self.change_f = _ui_draw.painted()

    def ui_host(self, cv):
        """The run's app host whose pass draws on `cv` now, else None: an
        editor handle draws its text view in that pass."""
        pl = self.pl
        ui = pl.ui
        if not self._pass or ui is None or cv is not ui[2]:
            return None
        return self._uh

    def overdrew(self, cv, x, y, w, h):
        """Rect x, y, w, h of `cv` was drawn over the run's page after its
        pass (the FPS chip): the next frame moves none of an editor
        handle's rows where it lay."""
        pl = self.pl
        ui = pl.ui
        if cv is not (pl.run.canvas if self.rests else ui and ui[2]) or w <= 0 or h <= 0:
            return
        o = self._over
        o[0] = x
        o[1] = y
        o[2] = w
        o[3] = h
        ch = self.change
        if ch[8] and self.change_f == _ui_draw.painted():
            if ch[2] <= ch[0] or ch[3] <= ch[1]:
                ch[0] = x
                ch[1] = y
                ch[2] = x + w
                ch[3] = y + h
            else:
                ch[0] = x if x < ch[0] else ch[0]
                ch[1] = y if y < ch[1] else ch[1]
                ch[2] = x + w if x + w > ch[2] else ch[2]
                ch[3] = y + h if y + h > ch[3] else ch[3]

    def holds(self, cv):
        """Whether `cv`, the run's canvas, is one buffer only the run
        draws and the window's composite reads (not the glass): it holds
        what the run drew last, whatever frames the console painted since."""
        pl = self.pl
        return cv is pl.run.canvas and cv is not pl.ws.sys_canvas

    def takes_turns(self, cv):
        """Whether `cv`, the run's canvas, is the glass's own on a full-screen tier, whose buffers
        are presented in turn and hold this page where it was alone on them (`content_alone`)."""
        ws = self.pl.ws
        return cv is self.pl.run.canvas and cv is ws.sys_canvas and ws.wm.CONTENT_RING

    def cls(self, c=0):
        """The cart's `cls`: a clear under a floor makes the frame whole
        from there."""
        if self._pass and self._uh.shifting:
            _ui_draw._C.api_shift_break(self._uh.ctx)
            self._broke = True
        self._cls(c)

    def background(self, *a):
        """The cart's `background`: a declared backdrop repaints the canvas
        before every pass, so the run draws whole."""
        self._bg_on = True
        return self._bg(*a)

    def context(self, x, y):
        """A secondary press at (x, y) on a UI tree app's page, in its
        coordinates: on a text editor's line its text menu
        (`CartTree.text_context`), else the stop there focused, then the
        action answering its `role:menu`, at the frame's tail
        (`Layer.context`), a press held there ending untapped where it
        opened. True where a stop was there."""
        tree, h = self.pl.tree, self._uh
        if tree is not None and h is not None and tree.text_context(x, y):
            if getattr(self.pl.ws.pointer, "down", False):
                h.press_end()       # a long press's: its release places nothing
            return True
        if tree is None or h is None or not _ui_draw.focus_at(h.ctx, x, y):
            return False
        self._owe = max(self._owe, 1)
        self.pl.ws.defer(lambda: tree.engine.role("menu") and h.press_end(), toast=False)
        return True

    def let_go(self):
        """The press the page holds ends untapped: something opened over it."""
        ctx = self.typing_ctx()
        if ctx is not None:
            _ui_draw.press_end(ctx)

    def pad_roles(self):
        """The running app's band's X and Y as ((words, run), ...)
        (`Layer.pad_roles`): a Python app's page presses them on its engine,
        a Lua or compiled app's on its run's next frame (`pad`)."""
        pl = self.pl
        if not pl._tool:
            return ()
        tree = pl.tree
        if tree is not None:
            return tree.engine.pad_roles()
        if getattr(pl, "lua", None) is None:
            return ()
        got = _ui_draw._C.api_run_hints()
        if not got:
            return ()
        return tuple((w, lambda b=bit: self._press(b)) for w, bit in _ui_draw.pad_roles(got.split("\n")[:-1]))

    def _press(self, bit):
        self.pad |= bit
        self._owe = max(self._owe, 1)

    def take_pad(self):
        """The X and Y the system menu pressed since the run's last frame,
        handed to its next one once."""
        pad = self.pad
        self.pad = 0
        return pad

    def back_offered(self):
        """Whether a UI tree app's declared back is on offer, a page of its
        own or not (Notes' open note, which its back closes)."""
        tree = self.pl.tree
        return tree is not None and self.pl._tool and tree.engine.back_offered()

    def has_page(self):
        """Whether the running app has a view of its own open, which the
        host's back steps out of before it leaves the app: a field's edit in
        progress, a popover its last frame drew, or a page with a way back
        (a UI tree app's), on any tier (docs/app_api_v1.md section 4). False
        for a game."""
        return self._app_back(False)

    def back(self):
        """The host's back -- the bar's chevron, a window's, Esc, B and the
        T-Deck's K -- into the running app: True where it cancels a field's
        edit in progress (`cancel`) or steps out of a view of its own
        (`has_page`), which the next frame shows; False where it has none,
        and the host leaves it (`InputPolicy.back`)."""
        pl = self.pl
        if not self._app_back(True):
            return False
        self._owe = max(self._owe, 1)
        pl.ws.request_frame()
        return True

    def _app_back(self, take):
        pl = self.pl
        if not pl._tool or pl.cart_error is not None:
            return False
        lua = pl.lua
        if lua is not None:             # the run's own context; a screen drawn whole takes none
            return not getattr(lua, "own_screen", False) and bool(_ui_draw.run_back(take))
        ui = pl.ui
        tree = pl.tree
        if tree is not None:            # a field's edit first, as the run's context answers a Lua app's
            return (ui is not None and _ui_draw.app_cancel(ui[0], take)) or tree.back(take)
        return ui is not None and bool(_ui_draw.app_back(ui[0], take))

    def animates(self):
        """Whether the running cart has a frame to draw now. A game always
        has. An app on the verbs (`on_change`) has one while input is going
        on, while a frame it drew still owes the next, while the engine has a
        part in motion (`api_owes`: a toast, a fade; `api_moving`: a page's
        fling or glide) and while an editor
        handle it opened changed since it drew (`EditorHandle.owes`); still,
        it draws nothing, and its window keeps its last frame."""
        pl = self.pl
        if not self.on_change:
            return True
        if self._owe or self._input_active(pl.ws.input):
            return True
        ui = pl.ui
        if ui is not None and (_ui_owes(ui[0]) or _ui_moving(ui[0])):
            return True
        for ed in pl.editors:
            if ed.owes():
                return True
        return False

    def hears(self, inp):
        """Whether the frame about to be drawn has input for the app but the pointer's."""
        return self._input_active(inp)

    def _input_active(self, inp):
        """A key, a button, the wheel or the middle button this frame: what
        an app's `_update` and its verbs read. The pointer's moves are the
        console's own redraw leg (`Workstation._ptr_changed`). A deaf run's
        keys and buttons are another window's."""
        pl = self.pl
        if not pl.deaf and self._keys_active(inp):
            return True
        if getattr(inp, "wheel_x", 0) or getattr(inp, "wheel_y", 0):
            return True
        return bool(getattr(inp, "pointer_buttons", 0) & _PB_MIDDLE)

    def _keys_active(self, inp):
        # the key event, not its byte: Ctrl+Right, Ctrl+Backspace and F6 type none
        if getattr(inp, "key_event", 0) or getattr(inp, "rep_word", 0) or inp.any_pressed():
            # a press of any button (a pad's X, Y and shoulders are the verbs' too), or steps that
            # press nothing: the trackball's, which move a caret
            return True
        bm = self._masks
        if bm is not None:
            m = bm(_NET_BUTTONS, None, _UI_MASKS)
            return bool(m[0] or m[1])
        for i in range(len(_NET_BUTTONS)):
            if inp.held(_NET_BUTTONS[i]) or inp.pressed(_NET_BUTTONS[i]):
                return True
        return False
