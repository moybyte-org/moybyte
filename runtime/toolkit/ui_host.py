# Map (grep -n a name to jump there):
#   AppHost                           a shipped app's host side of the verbs (ctx.ui)
#   AppHost.run                       begin a frame on a run snapshot's input (a Player's)
#   kept_host                         the one host a key names, renewed for each surface made again
#   wash_page                         wash what a dialog begun now would
#   Hold                              the page under a modal, held while it is up; its rows frames
#   text_at                           the (line, column) under a point of a text view (`ui.text_view`)
#   text_aim                          a text view's move, aimed before its frame begins
#   text_cover                        a text view's rows another pass drew over
#   held_layer                        a console's hold layer, a ledger cache
"""The host side of the public UI API's verbs: `AppHost`, which gathers one
app's input from the app protocol's handlers and begins its frame
(moy_ui_api_host_begin), and `Hold`, the page under a modal held while the
modal is up (docs/surface_model_v1.md §14.5), with the layers a console's
holds share and the moves a host aims at its text views.

It shares the frame's state with ui_draw -- the frame target, the paint
words, the key and edge latches -- which it imports at the FOOT of this
file: ui_draw imports this module at its own foot and re-exports the names
here, so either may load first, and every name imported is bound once
(a list or an array the frame writes in place, or a function), never
rebound. MicroPython-safe; a frame allocates nothing here.
"""

from array import array

import moy_mem as _mem

import moy_ui as _C


# An app host's words (moy_ui_api.h's MOY_UI_HP_*): the plan, its canvas's
# RETAINED_FRAMES, SHIFT_COST, origin, whether the canvas and the theme are
# the last frame's, the tap, its own (MOY_UI_HH_*), a finger's row; then the answers: the
# dead directions and the moves its canvas makes, x, y, w, h, dy each.
_HP_LEN = 78
_HP_RETAINED = 8
_HP_COST = 9
_HP_OX = 10
_HP_OY = 11
_HP_SAME = 12
_HP_TAP = 13
_HP_HOST = 14
_HP_TAP_ROW = 15
_HP_DEAD = 16
_HP_N = 17
_HP_MOVES = 18
# The pointer word a tap makes (MOY_UI_IN_PTR), by AppHost.tap: none, a
# press (live, held, its edge), its release (live), held.
_TAP_PTR = (0, 7, 1, 3)
_P_LIVE = 1                             # MOY_UI_P_LIVE: a pointer over the page, a hover
_HH_HELD = 2
# moy_ui_api_host_begin's answer (MOY_UI_HB_*)
_HB_SETTLED = 1
_HB_MOVING = 2
_HB_EDGE = 4
_HB_DUP = 8
_HB_SHIFT = 16
_HB_HELD = 32
_HB_FENCE = 64


# AppHost.split_frame's gen for a frame whose surround changes on its own
# (moy_ui_api.h's MOY_UI_SPLIT_WHOLE).
_SPLIT_GEN_WHOLE = -0x80000000

# moy_ui_api_cursor's shapes by number (MOY_UI_CURSOR_*): the arrow, the hand, the text beam.
_CURSORS = (None, "hand", "text")


class AppHost:
    """The host side of one shipped app's verbs (`ctx.ui`, for an app class
    with `UI = True`; Settings, the update screen and the wifi popover hold
    their own): its context, and the frame's input gathered from the app
    protocol's handlers in the run snapshot's shape. `keys` and `point`
    answer whether the app owes a frame, a page of it moving on its own
    included (`moving`; its `damage.all()` is the caller's);
    `begin` begins the frame. THE PRESS RULE (`point`): a press is held
    from where the finger landed to where it lifts; a stop acts at the lift
    on it, a drag scrolls the page and its release flings. Every page of the
    shell takes it from here. A frame
    that was not settled owes one more, so the rest state a press or a
    move leaves is painted, then nothing. `app` is the app's id (its
    buttons take the theme's `app_buttons[app]`); `surface`, the app's
    surface role, is where `point` reads `down` when its caller names none
    (the console builds a shipped app's `ctx.ui` with it; with none, the
    console's pointer).

    ITS CONTEXT (`ctx`, UI_SIZE bytes outside the gc heap) is made at the first
    thing asked of it, the page's first frame, so a page nobody opened holds
    none; it then stays till the host gives it back (`give_back`, what the
    Editor's pages do as it is left). A request drops the caches before
    it is refused. A page refused (a program holds the memory, and the pause
    menu opens over it) draws on one of two spares made at boot, a menu and a
    question over it at once; a third takes the one whose page began least
    recently, which starts afresh. Opened again, a page asks for its own."""

    # split_frame's answers (moy_ui_api.h's MOY_UI_SF_*)
    SPLIT_WHOLE, SPLIT_ALONE, SPLIT_LAGS = 0, 1, 2

    column = False      # True: its pages read as rows, a wide one's in a column (moy_ui.h's MOY_UI_COLUMN)

    def __init__(self, app=None, surface=None):
        self._made = False              # whether it has a context
        self._spare = None              # ...and the spare it is, by its last begin's number
        self._lent = 0
        self.inp = array("i", [0] * UI_IN_LEN)
        # What the frames before left of the page in their buffers, the
        # plan and the lag are the context's (moy_ui_api_host_begin); its
        # words are these, with the canvas and theme of the frame begun last.
        self._hp = array("i", [0] * _HP_LEN)
        self._sf = array("i", [0] * 8)  # split_frame's words
        self._began = -1                # the painted frame it began last
        self._fresh = False             # `reset` waits for the next begin
        self._fields(app, surface)

    def __getattr__(self, name):
        # asked only for what the host lacks: `ctx`, until it has one
        if name != "ctx":
            raise AttributeError(name)
        try:
            c = ui_context()
        except MemoryError as exc:
            print("ui: a page draws on a spare context:", exc)
            s = _SPARES[0] if _SPARES[0][1] <= _SPARES[1][1] else _SPARES[1]
            self._spare = s
            self._stamp()
            c = s[0]
            ui_context_reset(c)
        self.ctx = c
        self._made = True
        return c

    def _stamp(self):
        _LENT[0] += 1
        self._lent = self._spare[1] = _LENT[0]

    def _leave(self):
        """Off its spare: the next thing asked makes a context."""
        if self._spare[1] == self._lent:
            self._spare[1] = 0
        self._spare = None
        self._made = False
        del self.ctx

    def renew(self, app=None, surface=None):
        """The host as a new one for `app` and `surface`, its context and
        words where they lie: what `kept_host` hands a surface made again."""
        self.reset()
        h = self._hp
        for n in range(_HP_LEN):
            h[n] = 0
        h = self._sf
        for n in range(8):
            h[n] = 0
        self._fields(app, surface)

    def _fields(self, app, surface):
        self.app = app
        self.surface = surface
        self.tap = 0                    # 1 a press to begin, 3 held, 2 its release
        self.hold = False               # the pointer is down since the press
        self.owed = False
        self.px = self.py = -1          # where the pointer was last seen, in the app's space
        self.over = False               # a mouse rests or moves over the page since the frame begun last
        self._gx = self._gy = -1        # ...and where the console's pointer was then
        self.mid = False                # the middle button is held
        self.finger = False             # a finger's rows on its pages, the board's tap floor or not
        self.finger_row = 0             # ...their height in pixels where a page is short of room (0: the toolkit's)
        self.jump_ev = 0                # the key event `keys` saw last (`_jump_key`)
        self._cv = self._th = None
        self._full = False              # the canvas has every word (`_canvas`)
        self.held = None                # a dialog's rows frame's licence (`held`)
        self._t3 = 0
        self._keys = False              # the frame begun last took the keys
        self.shifting = False           # the frame begun last draws its pages' floor alone
        self._console = None            # ...and the console that painted it
        self._dy = 0                    # the frame begun last moved its page by this

    @property
    def held(self):
        """A dialog's rows frame is the host's to allow: `held(plan)`
        answers whether every buffer holds the page under the dialog the
        plan names (its card and drop, plan[0:4], standing plan[7] frames)
        as the frames before left it (`Hold.rows`); None, never."""
        return self._held

    @held.setter
    def held(self, fn):
        self._held = fn
        h = self._hp
        h[_HP_HOST] = (h[_HP_HOST] & ~_HH_HELD) | (_HH_HELD if fn is not None else 0)

    def reset(self):
        """A fresh context: focus, kept state and input forgotten. Where a
        frame began on it in the frame being painted (a page opened between
        its host's begin and its paint), that frame draws on as it began and
        the context is made fresh at its next begin."""
        if self._began == _PAINT[0]:
            self._fresh = True
        elif self._spare is not None:
            self._leave()
        elif self._made:
            ui_context_reset(self.ctx)
        self.clear()

    def keeps_ctx(self):
        """Whether it has a context to `give_back`."""
        return self._made or self._spare is not None

    def give_back(self):
        """Its page is left: its context given back, the focus and the scrolls
        it kept with it, and made again at the page's next frame. Kept where
        the frame painted last began on it: the page is on the glass."""
        if self._began == _PAINT[0]:
            return
        if self._spare is not None:
            self._leave()
        elif self._made:
            c = self.ctx
            del self.ctx
            self._made = False
            _mem.free(c)

    def let_go(self):
        """Its page is left: the canvas and theme of the frame begun last let
        go, a closed window's, held otherwise until its next open."""
        self._cv = self._th = None

    def clear(self):
        """Forget the input gathered for the next frame."""
        a = self.inp
        for n in range(UI_IN_LEN):
            a[n] = 0
        self.tap = 0
        self.hold = False
        self.owed = False

    def keys(self, i):
        """Take this frame's buttons and typed key from input state `i`."""
        a = self.inp
        b = 0
        for n in range(len(_HOST_BUTTONS)):
            if i.pressed(_HOST_BUTTONS[n]):
                b |= 1 << n
        k = getattr(i, "typed", 0) or self._jump_key(i)    # the engine sees each press once
        a[0] = a[1] = b
        typed = k != 0
        a[5] = k
        a[6] = getattr(i, "mods", 0) or 0
        a[7] = getattr(i, "wheel_x", 0)
        a[8] = getattr(i, "wheel_y", 0)
        rw = getattr(i, "rep_word", 0)
        kn = getattr(i, "key_repeats", 0)
        mid = bool(getattr(i, "pointer_buttons", 0) & _PB_MIDDLE)
        if (rw and not b and not typed and not kn and not mid and mid == self.mid
                and not a[7] and not a[8] and self.dead(rw)):
            rw = 0                      # a held key's steps where they move nothing
        a[_IN_REP] = rw - 0x100000000 if rw >> 31 else rw    # a small-int test: no bigint
        a[_IN_KEYREP] = (i.repeat_key & 0xFFFF) | kn << 16 if kn else 0
        moved = mid or mid != self.mid or a[7] or a[8] or rw or kn
        self.mid = mid
        if b or typed or moved:
            KEYS_WAIT[0] = True
        return (bool(b) or typed or self.owed or self.tap != 0 or bool(moved)
                or _C.api_busy(self.ctx))

    def _jump_key(self, i):
        """Home, End, PgUp or PgDn at its press: the key the engine reads
        for it (a key that types no byte, MOY_UI_KEY_PGUP to MOY_UI_KEY_END),
        else 0."""
        ev = getattr(i, "key_event", 0) or 0
        was, self.jump_ev = self.jump_ev, ev
        c = ev & 0xFFFF
        return c if ev != was and _KEY_PGUP <= c <= _KEY_END else 0

    def point(self, x, y, click, down=None):
        """A pointer sample in the app's coordinates; a click starts a tap.
        `down` is whether the pointer is held (with none, the host's
        surface's pointer says, and with no surface the console's): the
        press stays held while it moves and is released where it comes up,
        so whoever hands a host a press hands it the samples after it too.
        A pointer let go in the press's own frame is a tap. A mouse's sample
        with nothing held (the console's pointer `hovers`) is the hover the next frame begun shows,
        while the pointer stays where this page saw it; one that moved what
        the hover marks -- a stop, a list's row, a table's ground, a
        greyed control's tooltip (`api_hover_same`; on a cards table
        it marks nothing) -- owes that frame."""
        p = POINTER[0]
        if down is None:
            q = p if self.surface is None else self.surface.pointer()
            down = bool(getattr(q, "down", False))
        x = int(x)
        y = int(y)
        moved = x != self.px or y != self.py
        self.px = x
        self.py = y
        self.over = (p is not None and bool(getattr(p, "hovers", False)) and not down
                     and bool(getattr(p, "touched", True)))     # (one nothing moved is nowhere)
        if self.over:
            self._gx = p.x              # where the console's pointer was as the page saw it
            self._gy = p.y
            UNDER[0] = self
        if click:
            self.inp[2] = int(x)
            self.inp[3] = int(y)
            self.tap = 1
            self.hold = bool(down)
            return True
        if not self.hold:
            # what it hovers moved what the hover marks: a frame shows it
            return self.over and moved and not _C.api_hover_same(self.ctx, x, y, 1)
        self.inp[2] = int(x)
        self.inp[3] = int(y)
        if not down:
            self.hold = False
            if TAKEN[0]:                # two fingers took the press: no tap
                _C.api_press_end(self.ctx)
                if self.tap == 1:
                    self.tap = 0        # (one no pass took yet is no press at all)
                    return True
            if self.tap != 1:
                self.tap = 2            # (a press no frame took yet: it, then the release)
        return True

    def cursor(self, gx, gy):
        """The pointer's shape where the console's pointer stands at (gx, gy)
        over this page, as the pass drawn last placed its stops: "hand" over
        a stop a press marks, "text" over a text field, None (the arrow)
        elsewhere or where the page saw the pointer last somewhere else."""
        if (gx, gy) != (self._gx, self._gy):
            return None
        return _CURSORS[_C.api_cursor(self.ctx, self.px, self.py)]

    def focused(self):
        """The id of the stop that holds focus in the frame drawn last, None
        with none."""
        return _C.api_focus(self.ctx, None)

    def focus(self, id):
        """Move focus to `id` ahead of the next frame, so that frame's keys
        act on it and its begin shows it (`ui.focus` inside a frame moves it
        after them, and owes the next frame)."""
        _C.api_focus_ahead(self.ctx, id)

    def box(self, id):
        """(x, y, w, h) where stop `id` drew in the last frame, or None."""
        return _C.api_box(self.ctx, id)

    def scroll_y(self, id):
        """The scroll offset of scroll region `id` in pixels (0 where none is kept)."""
        return _C.api_scroll_y(self.ctx, id)

    def scroll_to(self, id, y):
        """Jump scroll region `id` to pixel offset `y` (clamped on its next draw)."""
        _C.api_scroll_to(self.ctx, id, int(y))

    def split_at(self, x, y):
        """Whether (x, y) lies on a divider the last frame's splits drew
        (`ui.split`), where a press would hold it: a host that routes its
        own presses gives such a press to the frame."""
        return _C.api_split_at(self.ctx, x, y)

    def split_frame(self, gen, known, top, lag, out):
        """Whether the frame about to begin draws the pane the keys reach
        alone (`moy_ui_api_split_frame`, docs/history/ui_api_2026-10.md §5a):
        SPLIT_ALONE with that pane's rect below `top` (the header the
        context's own pass draws) in `out`, an array('i') of four;
        SPLIT_LAGS with it where the target lags (`lag`, x0, y0, x1, y1)
        outside it, so the frame draws whole and changes that rect alone;
        SPLIT_WHOLE otherwise. `gen` is what the context draws outside the
        pane is a function of (None: it changes on its own this frame),
        `known` the WM's word that the target holds the page as the last
        frame left it. The pane is the one the last pass's splits named
        with their focus; the context's own input waiting, a popover or a
        divider held makes the frame whole."""
        w = self._sf
        w[0] = _SPLIT_GEN_WHOLE if gen is None else gen
        w[1] = 1 if known else 0
        w[2] = 1 if self.quiet() else 0
        w[3] = top
        w[4] = lag[0]
        w[5] = lag[1]
        w[6] = lag[2]
        w[7] = lag[3]
        return _C.api_split_frame(self.ctx, w, out)

    def split_toward(self, x, y, dx, dy, out):
        """Whether a pane of the last frame's splits lies (dx, dy) from the
        one holding (x, y), nearest along the way first: its rect into
        `out`, an array('i') of four."""
        return _C.api_split_toward(self.ctx, x, y, dx, dy, out)

    @staticmethod
    def within(out):
        """Whether the content drew this frame inside one rect of its canvas
        alone (`drew_within`: a modal's band over the page it left): the
        rect into `out` (x, y, w, h)."""
        return within(out)

    @staticmethod
    def window(v):
        """The window word (`window_frame`) for the frames begun next, a
        content's relay of the WM's word for the part of its window it has
        another host draw: answers the word it replaces, which the caller
        puts back."""
        return window_frame(v)

    def floor_box(self, out):
        """The bounding rect of the floor the last pass drew (its rows
        frame's), into `out`, an array('i') of four: whether it drew one."""
        return _C.api_floor_box(self.ctx, out)

    def change_box(self, out):
        """What the frame begun last changed of its canvas, where its plan
        made it a shift or rows frame: the rect its floor and its moves
        span into `out[0:4]` as x0, y0, x1, y1 (all 0 where they span
        nothing), and its region R, inside which alone it drew no more than
        that, into `out[4:8]` (`moy_ui_api_change_box`); `out` an
        array('i') of eight. False where the frame drew whole: what it
        changed is not known. Nothing, on any canvas, where it is the one
        before it (`rest`)."""
        return _C.api_change_box(self.ctx, out)

    @property
    def holds(self):
        """Whether the canvas and the theme of the frame begun last are the
        ones of the frame before it."""
        return self._hp[_HP_SAME] == 3

    def resume(self, cv, th):
        """Point the verbs at this context again, on `cv` under theme `th`,
        beginning no frame: what its last frame left -- focus, stops, the
        bar it lent -- stands, and a draw under the frame's theme
        (`ui_draw.cursor`) draws as it did. A frame that paints a part of its page again (Paint's
        stroke frame) draws through it."""
        t = UI_TARGET
        t[0] = self.ctx
        t[1] = cv
        t[2] = _look(th)
        t[3] = self._t3
        if self._keys:
            _KEYS_HOST[0] = self

    def begun(self):
        """Whether a pass began a frame on it in the frame being painted: a
        second pass of that frame `resume`s, its input and its clock the
        first pass's."""
        return self._began == _PAINT[0]

    def begin(self, cv, th, rect, desk=False, window=False, elsewhere=False):
        """Begin the frame on `cv` under theme `th`, its page `rect` (in a
        window's body when `window`, on a popover's panel when it is
        "panel"): whether it is settled. `elsewhere`:
        the keys are a part's the app drives itself (a story's slide), so no
        stop holds focus this frame, as while the keys are on the shell's
        bar (`on_bar`): one focus mark a screen."""
        a = self.inp
        t = self.tap
        a[4] = _TAP_PTR[t]
        p = POINTER[0]
        if not t and self.over and p is not None and p.x == self._gx and p.y == self._gy:
            a[2] = self.px              # a mouse over the page: what it rests on hovers
            a[3] = self.py
            a[4] = _P_LIVE
        self.over = False
        if (self.mid or a[7] or a[8]) and self.px >= 0:
            if not a[4]:                # the wheel and the middle button act where it rests
                a[2] = self.px
                a[3] = self.py
            a[4] |= 1 | (_P_MIDDLE if self.mid else 0)
        r = self.run(cv, th, rect, a, desk, window, elsewhere or _ON_BAR[0], True, t)
        if t:
            self.tap = (3 if self.hold else 2) if t == 1 else 3 if t == 3 else 0
        return r

    def end(self):
        """End the frame `begin` (or `run`) began, after the page's last
        row: where its rows run on below what shows, a fade at its foot;
        over everything, the tooltip of a tool a resting pointer is over
        (moy_ui_api_end)."""
        t = UI_TARGET
        _C.api_end(t[0], t[1], t[2])

    def run(self, cv, th, rect, a, desk=False, window=False, away=False, edge=False, tap=0,
            deaf=False):
        """Begin the frame on input `a` (the run snapshot's shape, its
        pointer's flags as the app's own host made them: a run's Player),
        as `begin` does: whether it is settled. `away`: no stop holds focus;
        `edge`: the key in `a` is a press edge already; `tap`: the pointer's
        tap state (`begin`'s), 0 none; `deaf`: the keys are another window's,
        so the frame does not take them (`steps_dead` asks the one that does)."""
        if self._spare is not None:
            if self._fresh or self._spare[1] != self._lent:
                self._leave()           # opened again, or another page has it
            else:
                self._stamp()
        ctx = self.ctx
        if self._fresh:
            self._fresh = False
            ui_context_reset(ctx)
        u = UI_TARGET
        u[0] = ctx
        u[1] = cv
        u[2] = _look(th)
        if rect is None:
            rect = _WHOLE[0]
            if rect is None or rect[2] != cv.w or rect[3] != cv.h:
                rect = _WHOLE[0] = (0, 0, cv.w, cv.h)
        hp = self._hp
        same = 1
        if cv is not self._cv:
            self._cv = cv
            self._full = (hasattr(cv, "RETAINED_FRAMES") and hasattr(cv, "SHIFT_COST")
                          and hasattr(cv, "_ox") and hasattr(cv, "font_scale"))
            same = 0
        if th is self._th:
            same |= 2
        else:
            self._th = th
        hp[_HP_SAME] = same
        if self._full:
            hp[_HP_RETAINED] = cv.RETAINED_FRAMES
            c = cv.SHIFT_COST
            hp[_HP_COST] = -1 if c is None else c
            hp[_HP_OX] = cv._ox
            hp[_HP_OY] = cv._oy
            fs = cv.font_scale
            if fs < 1:
                fs = 1
        else:
            self._canvas(cv)
            fs = _fs(cv)
        hp[_HP_TAP] = tap
        hp[_HP_TAP_ROW] = self.finger_row
        flags = ((_DESK if desk else 0) | (_PANEL if window == "panel" else _WINDOW if window else 0)
                 | (_ELSEWHERE if away else 0) | (_KEY_EDGE if edge else 0)
                 | (_TAP if _TAP_FLOOR[0] or self.finger else 0))
        self._t3 = u[3] = flags & (_DESK | _WINDOW | _PANEL)
        if self.app is not None:
            flags |= (_app_row(self.app) + 1) << _APP_SHIFT
        # The frame begun last noted, this one begun, and the shift frame it
        # may be planned (moy_ui_api_host_begin): the canvas makes the moves
        # its plan names, then the pass draws the floor alone. A dialog's
        # rows frame is the host's to allow (`held`).
        paste = a[5] == KEY_PASTE and not away
        r = _C.api_host_begin(ctx, a, rect, flags, fs, _PF, hp)
        if r & _HB_DUP:
            print("ui: two stops share the id %r; the later is no stop" % _C.api_dup(ctx))
            r = _C.api_host_begin(ctx, a, rect, flags, fs, _PF, hp)
        if paste:
            t = paste_text()            # the console's Paste: the focused field takes it
            if t:
                _C.api_paste(ctx, t)
        self.shifting = False
        self._dy = 0
        if r & _HB_SHIFT and (not r & _HB_HELD or self._held(hp)):
            n = hp[_HP_N]
            k = _HP_MOVES
            while n:
                if not cv.shift_last(hp[k], hp[k + 1], hp[k + 2], hp[k + 3], 0, hp[k + 4]):
                    break
                n -= 1
                k += 5
            if not n:
                if r & _HB_FENCE:
                    cv.shift_fence()    # the floor draws over rows the moves wrote
                self._dy = _C.api_host_arm(ctx)
                self.shifting = True
                _CHANGE[0] = _SHIFT if self._dy else _ROWS
        if r & _HB_MOVING:
            _MOVING[0] = True
        if r & _HB_EDGE:
            _EDGE[0] = True
        self._began = _PAINT[0]
        self._console = _PAINT[2]
        self._keys = not (away or deaf)
        if self._keys:
            _KEYS_HOST[0] = self
        settled = r & _HB_SETTLED != 0
        self.owed = not settled
        return settled

    def _canvas(self, cv):
        """Canvas `cv`'s words, of a canvas that lacks some: RETAINED_FRAMES
        0 (none), SHIFT_COST unknown, its origin 0, 0."""
        hp = self._hp
        hp[_HP_RETAINED] = getattr(cv, "RETAINED_FRAMES", 0)
        c = getattr(cv, "SHIFT_COST", None)
        hp[_HP_COST] = -1 if c is None else c
        hp[_HP_OX] = getattr(cv, "_ox", 0)
        hp[_HP_OY] = getattr(cv, "_oy", 0)

    def dead(self, rw):
        """Whether a held key's (or the ball's) steps `rw` (the input
        table's `rep_word`) would move nothing: each is a direction the
        steps of the last painted frame that drew (the repeats of it after
        it seen through) took to no effect, and the page owes nothing and
        does not move."""
        d = self._hp[_HP_DEAD]
        return (d != 0 and (_rep_dirs(rw) & ~d) == 0 and self._began == _drew_last()
                and not self.owed and self.tap == 0 and not _C.api_busy(self.ctx))

    def whole(self):
        """The frame begun next draws whole, its page's pixels not moved out
        of the last frame's: its app knows every row of it changes (a text
        view's columns scrolled across), so a move would be copied for
        nothing."""
        _C.api_host_whole(self.ctx)

    def stand(self):
        """The frame begun draws none of its page, which every buffer holds
        as the last frame drew it: where no later pass of the frame draws
        it after all, its stops, its focus and its kept state stand into the
        next frame as though this one had drawn them."""
        _C.api_host_stand(self.ctx)

    def rest(self):
        """The frame begun is the one before it: no pass of it draws, and that one's stops, title and
        way back are this one's (`uit_still`'s answer for a tree's page)."""
        _C.api_host_rest(self.ctx)

    def kept(self):
        """The canvas is one buffer only the page draws and holds it as the frame before drew it: a
        scroll of a tree's page draws its region alone (`uit_frame`)."""
        _C.api_host_kept(self.ctx)

    def again(self):
        """The pass changed what it had drawn before the change (a page it
        opened, a place it picked): the next frame is owed, as one the
        engine owes (`keys` answers it, and the console paints it with no
        input: `again_take`), never the page marked whole."""
        self.owed = True
        _C.api_host_whole(self.ctx)
        _AGAIN[0] = True

    def tap_armed(self):
        """Whether the pointer is down on a stop its release may activate
        (no page's drag, no fling it caught): the release frame's pass may
        act on it."""
        return bool(_C.api_tap_armed(self.ctx))

    def press_end(self):
        """The press held ends untapped: its release activates nothing (a
        long press that opened the menu of what it was held on)."""
        _C.api_press_end(self.ctx)

    def owes(self):
        """Whether the pass begun last owes the frame after it (a popover
        laid out for another body, a focus it opened): that frame's layout
        is not the last one's."""
        return bool(_C.api_owes(self.ctx))

    def due(self):
        """Whether the frame after the pass begun last shows anything the
        glass does not: its begin took input that acts after the pass
        (`owed`), the pass owes the next (`owes`), or it moved the focus or
        a scroll on a canvas that retains more than one buffer, so the
        buffers the next frames paint into lag the glass (`moved`). One
        retained buffer is the glass: a move its pass drew owes nothing."""
        return (self.owed or bool(_C.api_owes(self.ctx))
                or (self._hp[_HP_RETAINED] > 1 and bool(_C.api_moved(self.ctx))))

    def quiet(self):
        """Whether no input waits for the next frame: no button, typed key,
        repeat, wheel or press, and no frame owed."""
        a = self.inp
        return not (a[1] or a[5] or a[7] or a[8] or a[_IN_REP] or a[_IN_KEYREP]
                    or self.tap or self.owed)

    def wheel(self, wx, wy):
        """The wheel alone as this frame's input, at the last point: a page
        whose keys are another's (a text view's are its editor's) still
        takes the wheel. True when it moved something."""
        _WHEEL.wheel_x = wx
        _WHEEL.wheel_y = wy
        return self.keys(_WHEEL)

    def popped(self, box):
        """Whether this context's last pass drew a popover or tooltip; its
        box (x, y, w, h) into `box`."""
        return bool(_C.api_pop_box(self.ctx, box))

    def still(self):
        """Whether the page this context drew last is what it draws next:
        its input moved nothing, no tap waits, it owes no frame and no page
        of it moves on its own."""
        return not (self.owed or self.tap or _C.api_busy(self.ctx))

    @property
    def moving(self):
        """Whether a page of this context flings or glides: its next frame
        is due though no input comes."""
        return _C.api_moving(self.ctx)

    @property
    def moved(self):
        """Whether the frame begun last moved the focus or a scroll, which
        its pass drew: a frame that owes nothing but is not the one before
        it (a popover's card the WM owes every buffer)."""
        return _C.api_moved(self.ctx)


def kept_host(kept, key, app=None, surface=None):
    """The one host `key` names in dict `kept` (a console's
    `Workstation.kept_hosts`, for the console's life), made at its first
    ask and renewed in place after (`AppHost.renew`) for `app` and
    `surface`: what a surface made again per visit (an Editor part, a
    popover's page section) takes, so a visit makes no host, nor a context
    where the last one kept it. Two surfaces alive at once never share a key."""
    h = kept.get(key)
    if h is None:
        h = kept[key] = AppHost(app, surface)
    else:
        h.renew(app, surface)
    return h


def wash_page(src=None, also=None):
    """Wash, on the frame's canvas, what a dialog begun now would: the
    surface, less the page's hint band at its foot; the rect it washed.
    The dialog then takes `{"wash": False}`. `src` and `also` as `scrim`'s."""
    t = UI_TARGET
    box = _C.api_wash_box(t[0])
    if src is None and also is None:
        _C.api_wash(t[0], t[1], t[2])
    else:
        _C.scrim(t[1], t[2], box, src, also)
    return box


# What the held page's dialog takes: the page under it is washed already.
NO_WASH = {"wash": False}


# What the page under a dialog draws this frame (`Hold.under`): put back
# washed, the dialog drawn over it held; the last frame's, taken from its
# buffer; drawn; or left, with the modal's card about it, where a window's
# target holds both as the frames before drew them (`left`).
HOLD_PUT, HOLD_LAST, HOLD_DRAW, HOLD_LEFT = 0, 1, 2, 3


class Hold:
    """The page under a modal, held while the modal is up
    (docs/surface_model_v1.md §14.5): a dialog's page, the system menu's
    home, the run's frame under the pause card. A modal takes the keys and
    the pointer, so the page under it does not change while it stays: the
    first frame draws the page and washes it (`wash`, or `keep` where the
    scrim stored to the held layer as it landed), the rest of the page's
    rect copied there; each frame after puts that copy back (`put`)
    instead of drawing the page and its wash, and draws the modal over it.
    `key` is what the page's pixels are a function of while the modal is
    up (the modal itself, the page's rect, the look); a key that differs,
    a page that was not still, anything animating, a canvas that retains
    nothing or one drawing into a viewport of its buffer draws it whole.

    A page nothing draws again -- the run's frozen frame under the pause
    card -- is kept as it was too (`snap`), put back for the frame the card
    washes and for the resumed game (`unsnap`).

    A dialog's first frame takes the page from the last frame instead of
    drawing it where that frame drew it alone and still, with no dialog up
    (`shown`), and the input that opened the dialog changed nothing else
    in it with nothing reported before it (`opened`): `last` says so, and
    the wash reads the page from the buffer that frame drew into.

    A frame whose input only typed into the dialog's field or moved its
    focus puts nothing back (a dialog's rows frame:
    docs/history/scroll_and_text_2026-10.md §5): the dialog's frame begins ahead
    of the page (`rows_frame`), and where its host allows it (`ok`, the
    host's `held`) the dialog draws its changed rows alone. That is where
    every buffer holds the page as the frames before left it (`rows`: each
    a frame the dialog drew over the hold alone on the glass, `note`), or
    where the frame is a window's whose target holds it as the last frame
    left it (`window_frame` 2 and up: the desk Editor's split frame of the
    dialog's pane, docs/history/ui_api_2026-10.md §5a), and only on a frame
    whose dialog gave the gen it gave the last."""

    def __init__(self):
        self.key = None
        self.snapped = False            # the page kept as it was (`snap`)
        self._kept = None               # ...its layer, held while it is kept
        self._shown = -1                # the frame that drew the page alone and still
        self._over = -1                 # the frame a dialog opened over it first draws
        self._src = None                # this frame's page: the last frame's buffer
        self._at = PaintRing()          # the frames that drew the dialog over the hold
        self._ask = [None, None, None, 0]   # this frame's console, canvas, key, dt (`ask`)
        self.begun = -1                 # the frame the dialog's host began ahead of the page
        self._gen = None
        self._same = False
        self._drew = None               # the key the page was last drawn under (`under`)
        self._drew_f = -1               # ... the painted frame that drew it
        self._run_f = -1                # ... the first of the painted frames since under it
        self._alone_f = -1              # ... the first since, each alone on the glass

    # -- the page held washed

    def put(self, ws, cv, rect, key, dt=0, pages=True):
        """Put the held page back into `rect`: whether it was held under
        `key` (else the frame draws the page). `pages` False: the page is
        no verbs page, so one moving on its own (the modal's body coasting)
        changes nothing of it (`Workstation._animating`'s word)."""
        held = ws.held_pages
        if (self.key is None or held[1] is not self or self.key != key
                or held[0] is None or not held[0].live or ws.animating(dt, pages)):
            return False
        x, y, w, h = rect
        cv.blit_strip_rect(held[0], 0, 0, x, y, w, h)
        return True

    def layer(self, ws, cv, still, dt=0):
        """The held layer, where this frame's page may be held: only where
        it is `still`, nothing animates and the canvas keeps its pixels and
        draws into its whole buffer (a pane's viewport is copied from as
        the buffer it lies in, so it is not). None otherwise, or with no
        room for it."""
        if not still or ws.animating(dt) or not _whole_retained(cv):
            return None
        return held_layer(ws, cv)

    def wash(self, ws, cv, rect, key, still, dt=0):
        """Wash the page in `rect` under the dialog begun on the frame's
        verbs (`wash_page`) and hold it under `key` where it may be held
        (`layer`): the wash stores to the held layer as it lands, and what
        it leaves of `rect` -- the page's hint band, which the dialog's
        keys drew this frame -- is copied there after it. Where `last`
        took the page from the last frame, the wash reads it from that
        frame's buffer."""
        src = self._src
        self._src = None
        lay = self.layer(ws, cv, still, dt)
        also = None if lay is None else getattr(lay, "_buf", None)
        box = wash_page(src, also)
        self._store(ws, cv, lay, key, (rect,) if also is None else _outside(rect, box))

    def keep(self, ws, cv, rect, key, still, dt=0, washed=()):
        """Hold `rect` of the frame drawn so far under `key`, where it may
        be held (`layer`); `washed`: rects a scrim already stored to the
        held layer (`scrim`'s `also`), which are not copied again."""
        parts = [rect]
        for w in washed:
            parts = [p for r in parts for p in _outside(r, w)]
        self._store(ws, cv, self.layer(ws, cv, still, dt), key, parts)

    def _store(self, ws, cv, lay, key, parts):
        self.key = None
        if lay is None:
            return
        for r in parts:
            lay.blit_strip_rect(cv, 0, 0, r[0], r[1], r[2], r[3])
        ws.held_pages[1] = self
        self.key = key

    def drop(self):
        """The modal closed: the page is no longer held, nor kept."""
        self.key = None
        self._unhold()
        self.snapped = False
        self._at.clear()
        self._drew = None

    # -- the page kept as it was

    def snap(self, ws, cv):
        """Keep the whole frame of `cv` as it is, before a modal draws over
        it, where there is room for it (`held_layer`'s `need`: nothing draws
        that frame again while the modal is up)."""
        self._unhold()
        lay = held_layer(ws, cv, 2, True)
        self.snapped = lay is not None
        if lay is not None:
            lay.blit_strip(cv, 0, 0)
            ws.held_pages[3] = self
            self._kept = lay.hold()     # the ledger's drops pass it while the modal is up

    def _unhold(self):
        lay = self._kept
        self._kept = None
        if lay is not None:
            lay.unhold()
            lay.keep(_mem.HELD_PAGE)    # a required layer `need` made: a cache again

    def unsnap(self, ws, cv):
        """Put the frame `snap` kept back into `cv`."""
        if self.snapped:
            lay = ws.held_pages[2]
            cv.blit_strip_rect(lay, 0, 0, 0, 0, lay.w, lay.h)

    # -- a dialog's page: its first frame, its rows frames

    def under(self, ws, key, rect, dt=0, pages=True, left=False):
        """What the page in `rect` draws this frame under the dialog up,
        `key` what it is a function of (None with no dialog up): HOLD_PUT,
        HOLD_LAST or HOLD_DRAW; with `left`, HOLD_LEFT too, where the
        modal then draws inside its card's band alone (`_left`), and its
        HOLD_LAST has the page in this frame's buffer (`last`'s `copy`:
        such a modal washes nothing). The dialog's rows frame is asked
        first (`rows_frame`). `pages`: `put`'s."""
        if key is None:
            if self.key is not None:
                self.drop()
            return HOLD_DRAW
        cv = ws.sys_canvas
        f = _PAINT[0]
        was = left
        left = left and self._left(ws, cv, key, rect, f, dt, pages)
        if self._drew != key:
            self._run_f = self._alone_f = f
        elif self._drew_f != f - 1 and self._drew_f != f:
            self._alone_f = f
        if not _PAINT[1] and self._drew_f != f:
            self._alone_f = f + 1
        self._drew = key
        self._drew_f = f
        if was and self.copies(cv) and f + 1 - self._alone_f < cv.RETAINED_FRAMES:
            # a buffer the next frame paints does not hold the page and the
            # card under `key` yet: that frame comes now, from this one
            # (`_left`), not with the input that next reaches the modal
            ws.request_frame()
        if left:
            if not _PF[_PF_WIN]:
                rows_drawn()
            return HOLD_LEFT
        if self.put(ws, cv, rect, key, dt, pages):
            return HOLD_PUT
        return HOLD_LAST if self.last(ws, cv, rect, dt, was) else HOLD_DRAW

    def drew(self, key):
        """This frame drew the page and the modal under `key` after all:
        the key `under` was given named where the modal's card lay the frame
        before, and a card learns its place by drawing (none the frame
        before its first), so the frames after compare with the place this
        frame left it in. The page held without the card (`keep`) is held
        under it too."""
        if self._drew is None or self._drew_f != _PAINT[0]:
            return
        if self.key is not None and self.key == self._drew:
            self.key = key
        self._drew = key

    def copies(self, cv):
        """Whether the frame painted, alone on the glass, leaves the page
        and the modal's card for the next frame to copy out of its buffer
        (`_left`, a canvas of more than one buffer), where that frame draws
        under the same key: the page then needs no hold (`keep`). One
        buffer keeps the hold, which puts the page back on a frame that
        follows one not alone."""
        return (bool(_PAINT[1]) and not _PF[_PF_WIN] and _whole_retained(cv)
                and cv.RETAINED_FRAMES > 1 and getattr(cv, "copy_last", None) is not None)

    def _left(self, ws, cv, key, rect, f, dt, pages):
        """Whether this frame finds the page under `key`, and the modal over
        it, in the buffer it paints already. A window's frame
        (`window_frame`): 2, its target holds the window as its last draw
        left it, and that draw drew them under `key`; 3, it holds it as the
        frames RETAINED_FRAMES back left it but for their rows, and every
        draw of them since before those frames was under `key` (a frame
        between that repeats the last changes none of it). Else a frame alone on a canvas that
        keeps its pixels (`paint_frame`'s `alone`), each of the RETAINED_FRAMES
        painted frames before it having drawn them under `key`, alone too;
        or fewer of them, the frame before at least, where the canvas
        copies `rect` (the page, the card inside it) out of the buffer that
        frame painted (`copy_last`). `key` names where the modal's card
        lies, so what the card draws outside its band (its corners and
        drop, blended over the page) is there as well."""
        w = _PF[_PF_WIN]
        if self._drew != key or w == 1 or ws.animating(dt, pages):
            return False
        if w == 2:
            return True
        n = getattr(cv, "RETAINED_FRAMES", 0)
        if n < 1:
            return False
        if w:
            return f - self._run_f >= n
        if not (_PAINT[1] and self._drew_f == f - 1 and _whole_retained(cv)):
            return False
        k = f - self._alone_f
        if k >= n:
            return True
        cl = getattr(cv, "copy_last", None)
        return k >= 1 and cl is not None and bool(cl(rect[0], rect[1], rect[2], rect[3]))

    def note(self):
        """The frame drew the dialog over the page held (put back, washed
        into the hold, or left as it was by a rows frame): counted where it
        was alone on the glass."""
        if self.key is None or not _PAINT[1]:
            self._at.clear()
        else:
            self._at.note(_PAINT[0])

    def ask(self, ws, cv, key, dt=0):
        """This frame's terms for `rows`, before the dialog's frame begins."""
        a = self._ask
        a[0] = ws
        a[1] = cv
        a[2] = key
        a[3] = dt

    def rows(self, plan):
        """Whether the dialog's rows frame `plan` (`AppHost.held`) may leave
        the page as it is: it is held under the key `ask` gave, nothing
        animates, and each of the RETAINED_FRAMES painted frames before this
        one drew the dialog the plan names (standing plan[7] frames) over
        the hold, so every buffer holds the page outside the dialog's card."""
        ws, cv, key, dt = self._ask
        self._ask[0] = self._ask[1] = None
        n = getattr(cv, "RETAINED_FRAMES", 0)
        if (ws is None or self.key is None or ws.held_pages[1] is not self or self.key != key
                or n < 1 or n > self._at.size or plan[7] < n or ws.animating(dt)):
            return False
        f = _PAINT[0]
        for k in range(n):
            if self._at.frame(k) != f - 1 - k:
                return False
        return True

    def shown(self, ws, cv, still, dt=0):
        """This frame drew the page with no dialog up: noted where it was
        `still` and is all the frame draws on a canvas that keeps it (no
        banner, overlay, cursor or pill over it, nothing animating)."""
        alone = getattr(ws.wm, "content_alone", None)
        ok = (still and not getattr(cv, "covered", False) and alone is not None
              and alone() and not ws.animating(dt) and _whole_retained(cv))
        self._shown = ws.frame_state.frames_drawn if ok else -1

    def opened(self, ws):
        """A dialog opened over the page from an input that changed nothing
        else in it: its first frame may take the page from the last frame
        (`last`), where that frame drew it (`shown`) and no change was
        reported since (the console's `_dirty_in`)."""
        f = ws.frame_state.frames_drawn
        self._over = f if self._shown == f - 1 and not ws.frame_state.dirty_in else -1

    def last(self, ws, cv, rect, dt=0, copy=False):
        """Whether this frame, the first of the dialog `opened` over the
        page, takes the page in `rect` from the last frame instead of
        drawing it (else the frame draws the page). One retained buffer
        holds it already; more give the buffer that frame drew into, which
        the wash reads (`last_buffer`), or copy it out (`copy_last`, the
        one way with `copy`)."""
        over = self._over
        self._over = -1
        self._src = None
        if over != ws.frame_state.frames_drawn or ws.animating(dt) or not _whole_retained(cv):
            return False
        if cv.RETAINED_FRAMES == 1:
            return True
        lb = None if copy else getattr(cv, "last_buffer", None)
        src = None if lb is None else lb()
        if src is not None:
            self._src = src
            return True
        cl = getattr(cv, "copy_last", None)
        return cl is not None and bool(cl(rect[0], rect[1], rect[2], rect[3]))

    def rows_frame(self, ws, key, gen, host, rect, desk, dt=0):
        """Begin the dialog's frame on its `host` ahead of the page, once a
        painted frame, `key` what the page is a function of and `gen` the
        dialog's, under the window word its caller set (`window_frame`).
        Whether it is the dialog's rows frame,
        which draws the dialog's changed rows alone and leaves the page as
        it is; else the frame draws the page and the dialog as ever, the
        dialog's draw resuming the frame begun here (`dialog`)."""
        f = _PAINT[0]
        if self.begun == f:
            return False
        cv = ws.sys_canvas
        self.ask(ws, cv, key, dt)
        self._same = gen == self._gen
        self._gen = gen
        host.begin(cv, ws.theme_colors, rect, desk)
        self.begun = f
        return host.shifting

    def dialog(self, host, cv, th, rect, desk):
        """Begin the dialog's draw on its `host`, or resume the frame
        `rows_frame` began ahead of the page this frame."""
        if self.begun == _PAINT[0]:
            self.begun = -1
            host.resume(cv, th)
        else:
            host.begin(cv, th, rect, desk)

    def ok(self, plan):
        """The dialog's host's `held`: whether its rows frame `plan` may
        leave the page as it is."""
        if not self._same:
            return False
        if _PF[_PF_WIN] >= 2:
            return plan[7] >= 1
        return self.rows(plan)


# -- a host's text views (`ui.text_view`): moves aimed before its frame ---------

def text_at(host, id, x, y):
    """The (line, column) under (x, y) in text view `id` of AppHost
    `host`'s context as its last pass drew it, or None off its rows."""
    return _C.api_text_at(host.ctx, id, x, y)


class _Wheel:
    """A frame's input carrying the wheel alone (`AppHost.wheel`)."""

    last_key = typed = mods = rep_word = key_repeats = repeat_key = pointer_buttons = 0

    def __init__(self):
        self.wheel_x = self.wheel_y = 0

    def pressed(self, _b):
        return False


_WHEEL = _Wheel()


def text_aim(host, id, line, lines):
    """Before AppHost `host` begins its frame: text view `id` shows line
    `line` first (-1: its foot, where it stood at its foot and its `lines`
    grew), so the move is the frame's shift; its pass, given the same `top`,
    moves nothing. Whether it moved."""
    return _C.api_text_aim(host.ctx, id, line, lines)


def text_reveal(host, id, lines, line, col=-1):
    """Before AppHost `host` begins its frame: text view `id`, showing
    `lines`, moves only as far as it needs to show line `line`'s row that
    holds column `col` (a caret's; -1: shows that line first), its wrapped
    rows counted as its last pass laid them, so the move is the frame's
    shift. Whether it moved."""
    return _C.api_text_reveal(host.ctx, id, lines, line, col)


def text_cover(host, id, y0, y1):
    """Rows y0..y1 of text view `id` of AppHost `host`'s context were drawn
    over after its pass this frame (an overlay of another pass): its next
    frame draws them again."""
    _C.api_text_cover(host.ctx, id, y0, y1)


def _outside(r, hole):
    """Rect `r` less rect `hole`: up to four rects, the bands above, below,
    left and right of what they share."""
    x0, y0, x1, y1 = r[0], r[1], r[0] + r[2], r[1] + r[3]
    hx0, hy0 = max(x0, hole[0]), max(y0, hole[1])
    hx1, hy1 = min(x1, hole[0] + hole[2]), min(y1, hole[1] + hole[3])
    if hx1 <= hx0 or hy1 <= hy0:
        return [r]
    out = []
    if hy0 > y0:
        out.append((x0, y0, r[2], hy0 - y0))
    if hy1 < y1:
        out.append((x0, hy1, r[2], y1 - hy1))
    if hx0 > x0:
        out.append((x0, hy0, hx0 - x0, hy1 - hy0))
    if hx1 < x1:
        out.append((hx1, hy0, x1 - hx1, hy1 - hy0))
    return out


def _whole_retained(cv):
    """Whether canvas `cv` keeps its pixels from frame to frame and draws
    into its whole buffer (a pane's viewport is not its buffer)."""
    if getattr(cv, "RETAINED_FRAMES", 0) < 1:
        return False
    vp = getattr(cv, "viewport", None)
    return vp is None or vp() == (0, 0, getattr(cv, "_stride", cv.w),
                                  getattr(cv, "_bh", cv.h))


# A console's holds share two layers of its canvas's size, one modal up at
# a time: `ws.held_pages` = [the layer the page is held in washed, the Hold
# whose page it holds, the layer a frame is kept in as it was (`Hold.snap`),
# the Hold that kept it]. Each is a ledger cache (moy_mem.HELD_PAGE), kept
# across modals (minting one is a third of a dialog's first frame on the
# T-Deck: the pause card mints both on an idle frame) until the ledger drops
# it; the kept frame is held while its modal is up. A frame kept that nothing
# draws again (a paused run's, on a canvas the run draws into) is the only
# copy of it while its card is up: refused as a cache, it is a required layer
# for as long, and a cache again after (`Hold.snap`).

def held_layer(ws, cv, i=0, need=False):
    """Console `ws`'s hold layer `i` -- 0 the page held washed, 2 the frame
    kept as it was (`Hold.snap`) -- of canvas `cv`'s size: minted where
    there is none of it (an idle frame's work where a modal will want it,
    so the modal's first frame does not mint it); None with no room, or
    while the frame kept in another size is still up. `need`: a cache
    refused is a required layer instead, None only where none fits."""
    held = ws.held_pages
    lay = held[i]
    if lay is not None and lay.live and lay.w == cv.w and lay.h == cv.h:
        return lay
    if lay is not None and lay.live and i and held[3] is not None and held[3].snapped:
        return None
    _release(lay)
    held[i] = held[i + 1] = None
    try:
        lay = cv.new_cache(cv.w, cv.h, _mem.HELD_PAGE)
        if need and not lay.live:
            lay = cv.new_layer(cv.w, cv.h)
    except Exception:  # noqa: BLE001 -- a canvas with no pixels to hold, or no room once the caches went
        lay = None
    if lay is None or not lay.live:
        return None
    held[i] = lay
    return lay


def _release(lay):
    rel = getattr(lay, "release", None)
    if rel is not None:
        rel()


# ui_draw's frame state and helpers, imported last (see above).
from ui_draw import (
    UI_IN_LEN, UI_TARGET, _AGAIN, _APP_SHIFT, _CHANGE, _DESK, _EDGE, _ELSEWHERE,
    _HOST_BUTTONS, _IN_KEYREP, _IN_REP, _KEYS_HOST, _KEY_EDGE, _KEY_END, _KEY_PGUP, _MOVING, _ON_BAR,
    _PAINT, _PANEL, _PB_MIDDLE, _PF, _PF_WIN, _P_MIDDLE, _ROWS, _SHIFT, _TAP, _TAP_FLOOR,
    _WHOLE, _WINDOW, KEY_PASTE, KEYS_WAIT, POINTER, UNDER, TAKEN,
    _app_row, _drew_last, _fs, _look, _rep_dirs, paste_text, rows_drawn, ui_context,
    ui_context_reset,
    window_frame, within)
from ui_scroll import PaintRing

# The contexts for pages refused their own (AppHost, ITS CONTEXT), each with
# the number of its page's last begin.
_SPARES = ([ui_context(), 0], [ui_context(), 0])
_LENT = [0]
