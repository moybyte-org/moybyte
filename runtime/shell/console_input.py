# Map (grep -n a name to jump there):
#   InputRouter                  the key and pointer routers, nav, the trackball, the bar's keys
#   InputRouter.handle_input     the frame's keys down the layer stack
#   InputRouter.handle_pointer   the pointer published and routed down the same stack
#   InputRouter.ball             a trackball roll as W A S D steps
#   InputRouter._bar_keys        the bar's own keys
"""The Workstation's INPUT verbs: the per-frame key router (`handle_input`,
which walks the layer stack top-down and hands the keys to the first layer
that claims them), the pointer router (`handle_pointer`, which publishes the
game-space pointer and routes taps through the same stack, and its staleness
clock `_tick_pointer_dt`), directional input (`nav`), the trackball as
W A S D (`ball_frame`/`ball` and the roll/coast steppers under them), the
bar's key routing (`bar_where`/`_bar_keys`/`bar_open_x`), the caret step and
`focused_cart_editor`. What the keys mean on the surface holding them -- text
mode, back, the trackball's steps -- is the input policy's
(runtime/shell/input_policy.py), which the router asks. The console's
`ws.router`; the state it reads is created in console.py's `_init_state`.
"""

from moy_input import SHIFT as _SHIFT, CTRL as _CTRL, ALT as _ALT, SUPER as _SUPER, MODS_AT as _MODS_AT
from moy_input import KEY_UP as _KEY_UP, KEY_DOWN as _KEY_DOWN, KEY_LEFT as _KEY_LEFT, KEY_RIGHT as _KEY_RIGHT
from moy_input import KEY_PGUP as _KEY_PGUP, KEY_END as _KEY_END, PB_SECONDARY as _PB_SECONDARY
from moy_input import KEY_F1 as _KEY_F1
from moy_input import CONTACTS as _CONTACTS, C_PRIMARY as _C_PRIMARY, C_OUT as _C_OUT
from chrome import _ticks_ms, _ticks_us, _ticks_diff
from layers import _strip_tap
from input_policy import LONG_PRESS_MS
import ui_draw as _ui_draw

_NOWHERE = (-1, -1, False, False)       # the game pointer of a press no page sees

# the letters whose Ctrl chord the T-Deck's Mic makes inside text, and a board's Super anywhere
_MIC_CTRL = tuple(ord(c) for c in "zyxcva")
_SUPER_CTRL = tuple(ord(c) for c in "cvxzaf")


def _edits_commit(ws):
    """Whether the Editor has the input on a tab whose edits the journal
    commits (editor_app's COMMIT_TABS, or its theme mode's): the Editor
    module is loaded by then, so its import here is a lookup."""
    if ws.wm.input_kind() != "menu":
        return False
    from editor_app import COMMIT_TABS, THEME_TABS
    tab = _editor_tab(ws)
    return tab in COMMIT_TABS or tab in THEME_TABS


def _editor_tab(ws):
    """The Editor's tab, None while there is no Editor."""
    ed = ws.built("editor_app")
    return ed.tab if ed is not None else None


# How long the console's key is held to open the task manager, ms.
START_HOLD_MS = 500
ESC_WAIT_MS = 200           # past it, two of a held key's repeats


class InputRouter:

    def __init__(self, ws):
        self.ws = ws

    _start_down = 0               # when the console's key went down; 0: not armed
    _start_chord = False          # it stepped the screens and is still held
    _esc_down = 0                 # when Esc went down over a game; 0: not armed
    _ev = 0                       # the last frame's key event (`_alt_tab`'s press)
    _press_ev = 0                 # this frame's key event where it is new, else 0
    _sec = 0                      # the secondary button held last frame
    _mx = _my = -1                # where a mouse's pointer was last frame (-1: none yet)
    _hold_ms = -1                 # a finger's press held still: its ms held (-1 none)...
    _hold_x = _hold_y = 0         # ...where it went down
    _owner = None                 # the Player whose the press under way is (`_press_over`)
    _under = None                 # the layer the press under way began on, to its release (`_route_taps`)...
    _keys_up = False              # ...with the on-screen keyboard up beside it
    _crows = None                 # the contacts a cart's slots read (_publish_contacts)
    began = None                  # when this pass began, where 0 asks for it (`HistoryRouter._full`)

    def handle_input(self):
        """Two fingers read first (`TwoFingers.frame`: the wheel and the
        zoom they make, the press they take), and a sideways swipe along the
        top bar (`Screens.swipe`), then the frame's keys, routed
        (`_route_keys`), between two looks at the keyboard's mode
        (`InputPolicy.sync`, a change applied, nothing done otherwise):
        before, for what the last frame's draw moved (a field focused, a
        cart's `textmode()`), so the surface reads its keys in its mode;
        after, where a key was part of the frame (`_keyed`), for what it
        moved, so the key that took a text surface is swallowed by the
        switch."""
        ws = self.ws
        if self.began == 0:
            self.began = _ticks_ms()
        if ws.still_work and ws.pressed():
            ws.still_now()
        ws.fingers.frame()
        scr = ws.screens
        p = ws.pointer
        if scr.swiping or (p is not None and p.click):
            scr.swipe()                 # a frame with no press and no swipe asks nothing
        policy = ws.input_policy
        policy.sync()
        keyed = self._keyed(ws.input)
        self._route_keys()
        if keyed:
            policy.sync()

    def _keyed(self, i):
        """Whether the frame's input holds a key: typed, pressed, repeated,
        or Start on its way (whose release acts)."""
        return bool(i.typed or i.last_key or getattr(i, "key_event", 0) or getattr(i, "key_repeats", 0)
                    or self._start_down or self._start_chord or i.any_pressed())

    def _route_keys(self):
        # Router (docs/history/shell_layers_refactor_v1.md §3): walk the z-ordered layer stack
        # top -> bottom and hand the frame's keys to the first layer that claims them.
        # A modal overlay (About / system menu, #52) sits above the content, so it eats
        # this frame's keys before they can leak to the screen underneath; the active
        # content layer is at the bottom and always consumes.
        ws = self.ws
        i = ws.input
        # Whether a change was reported since the last painted frame, before
        # this input's own (`Hold.opened`). Stored only on a change: a store
        # on the Workstation looks through all its classes for a property,
        # about 60 us on a T-Deck.
        d = ws.frame_state.dirty or ws._press_owed
        if d != ws.frame_state.dirty_in:
            ws.frame_state.dirty_in = d
        # Multiplayer (#65): advance every extra player slot's press-edge for this
        # frame, aligned with the local InputState.begin_frame() the driver already
        # ran. A no-op (empty loop) with no extra controllers registered, so the
        # single-player path costs one attribute read.
        _pr = getattr(i, "players", None)
        if _pr is not None:
            _pr.begin_frame()
        # The input in use follows the last one used (the hints' keys).
        if ws._news is not None:
            src = ws._news()
            if src is not None:
                ws.input_used(src)
        # A desk keyboard's letters are a GAME's buttons only while it owns
        # the keys (moy_input.h's CART KEYS; an app's or a tool's are keys);
        # a producer reads it next frame.
        kc = ws.wm.keys_to_cart()
        ck = kc and not ws.run.player.is_app()
        if ck != ws._cart_keys:
            ws._cart_keys = ck
            i.cart_keys = ck
        # Super (the `start` button) is the console's from every surface, before
        # any layer, and acts when it comes up: a tap is the system menu, or
        # the pause menu over a fullscreen game, inside a field too (the
        # T-Deck's Mic never cancels one: Mic+Backspace does, owner,
        # 2026-12-07); held START_HOLD_MS it opens the task manager, and its
        # release is spent. Another key going down while it is held spends it
        # too (a chord), as the host's Super does, so a chord never ends in
        # the task manager. Held with a tab key (a pad's L or R types one) it
        # steps the screens (`Screens.step`), and each tab key after, while
        # it stays held, steps again; held with Backspace it is back
        # (`_start_step`).
        # The on-screen keyboard's grid takes a gamepad's buttons while it
        # shows, Select (its Hide) included; Start's tap is its Enter, on
        # the release, so Start held is the task manager there too.
        # A game whose "buttons" lists start (`Workstation.game_takes_start`)
        # has Start's tap for its own: there Start with Select, either first,
        # is the pause menu, as an emulator's is, and Start held the task
        # manager as everywhere.
        if ws.osk.handle_keys(i):
            self._start_down = 0            # a key under Start held: a chord
            return
        if i.pressed("start"):
            desk = ws.built_editor_desk
            if desk is not None and i.held("select") and desk.select_start():
                return                  # the desk Editor's Select+Start: Play
            ed = ws.built("editor_app")
            if ed is not None and i.held("select") and ed.junior_select_start():
                return                  # Junior's, on a small screen: Play, and back
            if i.held("select") and ws.game_takes_start():
                ws.system_key()         # Select, then Start: the pause menu
                return
            if _ui_draw.input_kind() == "tdeck" and (
                    i.pressed("up") or i.pressed("down") or i.pressed("left")
                    or i.pressed("right") or i.pressed("a") or i.pressed("b")):
                self._start_chord = True    # with a letter in the one frame: a chord too
                return
            self._start_down = _ticks_ms() or 1
            return
        if self._start_chord:
            if i.held("start"):
                if not self._mic_ctrl(i):
                    self._start_step(i)
                    return
            else:
                self._start_chord = False
        if self._start_down:
            if i.held("start"):
                if self._mic_ctrl(i):
                    self._start_down = 0
                    self._start_chord = True
                elif self._start_step(i):
                    self._start_down = 0
                    self._start_chord = True
                    return
                if i.pressed("select") and ws.game_takes_start():
                    self._start_down = 0        # Start, then Select: the pause menu
                    ws.system_key()
                    return
                if getattr(i, "key_event", 0) or i.any_pressed():
                    self._start_down = 0        # a chord: the key does nothing
                elif _ticks_diff(_ticks_ms(), self._start_down) >= START_HOLD_MS:
                    self._start_down = 0
                    ws.open_tasks()
                    return
            else:
                self._start_down = 0
                if not ws.osk.start_enter() and not ws.game_takes_start():
                    ws.system_key()
                return
        if (self._esc_hold(i) or self._alt_tab(i) or self._window_key(i) or self._super_ctrl(i)
                or self._task_key(i) or self._help_key(i)
                or (i.typed == 0x08 and self._backspace(i))):
            return
        policy = ws.input_policy
        # Redraw-on-change (#44): a button PRESS edge or a typed key this frame may
        # change visible state (nav, select, screen/menu switch, an edit), so request a
        # repaint. Only the press edge (not release, not a steady hold) is marked: every
        # UI handler acts on i.pressed()/the typed key, never on the release, so a press
        # draws exactly one frame and the UI is static again -- a release/hold that
        # changes nothing costs nothing. Pointer-driven changes (click/drag/cursor move)
        # are caught separately in frame() via the pointer-state snapshot. Conservative
        # but never stale: a press that's a no-op costs one redraw, not a wrong screen.
        # EXCEPT when the keys belong to a RUNNING cart (wm.keys_to_cart): the cart's
        # viewport animates on its own and the chrome around it is unchanged by
        # cart-bound keys, so the mark would only force the windowed desktop's FULL
        # 1024x600 repaint instead of the quiet game-window blit. That mattered
        # because a BLE keyboard reports last_key as LEVEL state (a held byte, not
        # the T-Deck's one-shot press edge): ANY held/mashed key collapsed P4 play
        # from ~30fps to ~10 (measured; the "every keypress slows the game" bug).
        # A step is a press here: a held key's repeats and the trackball's
        # steps (`steps`) move what a press moves.
        # A held key's steps that the page taking the keys found moved
        # nothing last frame (the end of a list) mark nothing: no frame.
        rw = getattr(i, "rep_word", 0)
        pressed = (i.any_pressed() or bool(getattr(i, "key_repeats", 0))
                   or (rw != 0 and not _ui_draw.steps_dead(rw, ws)))
        # The arrows of a keyboard with arrows (the host's, the browser's, a
        # BLE one) or a d-pad step a caret where one has the keys -- the Code
        # tab, a cart's focused editor handle -- as the T-Deck's ball does
        # (`nav`), Shift extending the selection; the step is theirs alone.
        if pressed and self._caret_step(i):
            return
        d = self._tab_key(i)
        if d and policy.tab_step(d, chord=not i.typed or i.pressed("l") or i.pressed("r")):
            return
        if self._press_ev and self._caret_jump(self._press_ev):
            return
        key = i.last_key or self._press_ev  # F6 and Ctrl+Backspace type no byte: their edge
        if (pressed or key or getattr(i, "wheel_y", 0) or getattr(i, "wheel_x", 0)
                or getattr(i, "pointer_buttons", 0)):
            if not kc and not ws.wm.popover_takes_keys():
                if pressed or key or getattr(i, "wheel_y", 0) \
                        or getattr(i, "wheel_x", 0):
                    ws.frame_state.dirty = True
                else:
                    # A pointer press alone: frame() marks it, unless what
                    # it pressed was a popover's change the WM paints alone
                    # (`popover_touch`) -- a bar widget opening its popover.
                    ws._press_owed = True
        # Undo journal (Stage 7): activity in an EDITOR TAB that holds the keys
        # (a playtest beside it or not) (re)arms the idle
        # autosave-commit debounce -- frame() fires the durable commit once the kid
        # stops for _edit_debounce_ms, so the store write lands in a gap. Marked
        # here (before routing) so it tracks the last keystroke regardless of who
        # consumes it; frame() only actually commits a tab that is dirty. The touch
        # tabs re-arm from handle_pointer -- paint/map/scene/music are drawn at
        # rather than typed at, and a debounce they could not arm would fire
        # mid-stroke.
        if (key or pressed) and _edits_commit(ws):
            ws.history.edit_ms = _ticks_ms()
        # Ctrl+Z and Ctrl+Y are the bar's UNDO and REDO on every Editor tab:
        # its own steps, then the journal's (`history_router`).
        k = i.typed
        if (k == 0x1A or k == 0x19) and _edits_commit(ws) and ws.modal_layer() is None:
            if k == 0x1A:
                ws.history.undo()
            else:
                ws.history.redo()
            ws.frame_state.dirty = True
            return
        bl = ws.bar_layer
        edge = _ui_draw.edge_take()
        if ((bl.focus is not None or edge or (pressed and i.steps("up")))
                and self._bar_keys(i, pressed, edge)):
            return
        # Walk the MEMOIZED visible stack top -> bottom (Stage 6c): the WM caches it
        # pre-reversed, so this hot per-frame routing allocates neither the list nor a
        # reversed() iterator on a static top-of-stack.
        # Esc (`stop`) is the host's back on a fullscreen surface, and B on
        # one whose B is its back (`InputPolicy.takes_b`): one cascade
        # (`InputPolicy.back`), whatever the surface. A game's B is its own;
        # its Esc pauses it, full screen on the desk too, where its layer is
        # the window stack's.
        back = None
        if pressed and not ws.windowed_chrome:
            if i.pressed("stop"):
                back = True
            elif i.pressed("b"):
                back = policy.holder()
        elif (pressed and i.pressed("stop") and ws.plays_fullscreen()
                and ws.modal_layer() is None and not ws.about):
            policy.back()
            return
        if policy.typed_escape(i):
            return
        # A menu holding the keys (the system menu, the pause menu, the
        # delete confirm, About) spends what it takes: the run under it,
        # which reads the frame's input on its own, never sees the A that
        # chose a row and closed the menu.
        menu = ws.modal_layer() is not None or ws.about
        for layer in ws.wm.visible_stack_rev():
            if back is not None and layer is ws.content_layer():
                if (policy.takes_stop(policy.holder()) if back is True
                        else policy.takes_b(back)):
                    policy.back()
                    return
            if layer.handle_input(i):
                if menu:
                    i.spend_edges()
                if getattr(layer, "leave_asked", False):
                    layer.leave_asked = False         # the app's own way out (a page's button)
                    policy.back()
                return

    # (The "desktop" content layer routes the running cart's frame to
    # Player.handle_input (player.py) via _PlayerLayer.)

    # -- pointer (trackball-as-mouse) ----------------------------------------

    def handle_pointer(self):
        """The frame's pointer, routed (`_route_taps`), then, where it did
        something, a look at the keyboard's mode for what a tap moved (a
        field tapped, a surface left), so it holds from the next key on. A tap while the on-screen
        keyboard's Hide holds it hidden lets it show again at that look
        (`Osk.tapped`): its layer is in no stack while hidden."""
        ws = self.ws
        p = ws.pointer
        if ws.still_work and p is not None and (p.down or p.click):
            ws.still_now()
        if ws.osk.hidden and p is not None and p.click:
            ws.osk.tapped()
        if p is not None and getattr(p, "hovers", False) and (p.x != self._mx or p.y != self._my):
            if self._mx >= 0:
                ws.tpad.mouse_used()            # a mouse moved: pause beside a game
            self._mx = p.x
            self._my = p.y
        sec = getattr(ws.input, "pointer_buttons", 0) & _PB_SECONDARY
        if sec and not self._sec and ws.pointer is not None:
            ws.input_policy.context(ws.pointer.x, ws.pointer.y)
        self._sec = sec
        used = sec or (p is not None and (p.click or p.down or ws._ptr_was_down
                                          or p.x != ws._ptr_last_x or p.y != ws._ptr_last_y))
        self._long_press()
        made = p is not None and not p.click        # (a press the hidden bar gives back begins there)
        was = None if p is None or made else self._press_over(p)
        self._route_taps()
        if p is not None and p.click:
            # A press is the run's it began over, and nobody's where a layer took
            # it or it ended what lay over a run: the finger still down presses
            # nothing of the page that shows then.
            if made:
                was = self._press_over(p)
            gp = ws.input.game_pointer
            self._owner = was if was is ws.run.player and self._fronts() and gp is not None and gp[2] else None
            if self._owner is None:
                if gp is ws._gp_row:
                    gp[2] = gp[3] = False       # (the router's own row: a press on the home allocates none)
                else:
                    _strip_tap(ws)
        if used:
            ws.input_policy.sync()

    def _publish_contacts(self, tp):
        """The frame's contacts for a cart's touch(1)..touch(4) (moy_input.h,
        CART SLOTS): `ws.input.game_contacts`, rows [x, y, id, flags] kept
        here, and `game_contacts_n` of them. Each but the pointer's (PRIMARY,
        touch(0)) is mapped into the game's canvas as the pointer is, and
        marked C_OUT where it is not the game's: off the game's picture, on a
        touch pad control, or while a desk window other than the game's has
        the pointer. The run's slots take it from there (the Player, or
        native/moy_play for a run the kernel drives)."""
        ws = self.ws
        inp = ws.input
        rows = self._crows
        if rows is None:
            rows = self._crows = [[0, 0, 0, 0] for _ in range(_CONTACTS)]
        n = inp.contacts(ws.pointer, rows)
        if n:
            wm = ws.wm
            live = wm.player_has_pointer() if wm.has_desk else True
            pad = tp.on
            for i in range(n):
                r = rows[i]
                f = r[3]
                if f & _C_PRIMARY:
                    continue
                x = r[0]
                y = r[1]
                if not live or (pad and tp.holds(r[2])) or not wm.game_has(x, y):
                    r[3] = f | _C_OUT
                wm.game_xy(x, y, r)
        inp.game_contacts = rows
        inp.game_contacts_n = n

    def _long_press(self):
        """A finger -- touch the input in use; a mouse has its right
        button -- held within the tap's slop of where it went down for
        `LONG_PRESS_MS` asks for the menu of what is there, as the right
        button does (`InputPolicy.context`); the surface whose menu opens
        ends the press untapped. Timed on the frames' input it holds
        through."""
        ws = self.ws
        p = ws.pointer
        if p is None or not p.down or _ui_draw.input_kind() != "touch" or ws.tpad.grab:
            self._hold_ms = -1
            return
        if p.click:
            self._hold_x, self._hold_y, self._hold_ms = p.x, p.y, 0
            return
        if self._hold_ms < 0:
            return
        slop = _ui_draw.finger_slop(ws.layout.fs) + 2
        if abs(p.x - self._hold_x) > slop or abs(p.y - self._hold_y) > slop:
            self._hold_ms = -1
            return
        self._hold_ms += ws.frame_state.frame_dt_ms
        if self._hold_ms < LONG_PRESS_MS:
            return
        self._hold_ms = -1
        ws.input_policy.context(self._hold_x, self._hold_y)

    def _fronts(self):
        """Whether the run in front is what a press goes to."""
        wm = self.ws.wm
        return self.ws.modal_layer() is None and (wm.player_has_pointer() if wm.has_desk else wm.top_is_player())

    def _press_over(self, p):
        """The Player a press at `p` begins over, None for another surface's."""
        ws = self.ws
        wm = ws.wm
        if ws.modal_layer() is not None:
            return None
        if wm.has_desk and getattr(wm, "mode", None) != "console":
            return ws.run.player if wm.window_at(p.x, p.y) == "desktop" else None
        return ws.run.player if wm.top_is_player() else None

    def _route_taps(self):
        # Router (docs/history/shell_layers_refactor_v1.md §3): publish the game-space pointer
        # (so a cart's touch() reads the 320x240 viewport, not the panel, #39),
        # then walk the z-ordered stack top -> bottom and let the first layer that
        # claims the tap handle it. A modal overlay (About / system menu) sits above the
        # content, so it consumes the tap (and clears the game pointer's tap so a running
        # cart never also sees a tap the menu swallowed) before it can leak underneath.
        ws = self.ws
        p = ws.pointer
        if p is None:
            return
        # #184: this whole call is ONE lump (`hp`) to the device loop, and a
        # 1.7-1.9s stall lives inside it that no stage timer names. Split it the
        # way #183's 37s `ws` lump was split -- pre-walk bookkeeping vs the
        # per-layer routing walk, with the dearest layer named. Overwritten in
        # place (never reallocated): this runs every loop iteration, and a fresh
        # list per frame would be measurement that creates the churn it measures.
        _perf = ws.perf_capture      # the hp split is diag data; the HUD
        _pt0 = 0                       # must not pay the 6 stamps per frame
        if _perf:
            _pt0 = _ticks_us()
            _pf = ws._pf_ptr
            _pf[0] = _pf[1] = _pf[2] = 0
            _pf[3] = _pf[4] = None
            _pf[5] = 0
        self._tick_pointer_dt(p)
        px, py, click = p.x, p.y, p.click
        if click:
            self._under = None
            self._keys_up = ws.osk.shown
        # The touch pad beside a game (touch_pad.py) takes a press on its
        # controls, and that press to its release, before the game or any
        # layer sees it; the other fingers' presses on it come first.
        tp = ws.tpad
        if tp.on:
            tp.others()
        self._publish_contacts(tp)
        held = tp.on and tp.grab
        if tp.on and tp.take(px, py, click, p.down):
            ws._ptr_was_down = p.down
            ws._ptr_last_x = px
            ws._ptr_last_y = py
            if _perf:
                ws._pf_ptr[0] = _ticks_diff(_ticks_us(), _pt0)
            return
        if held and not tp.grab:
            self._owner = ws.run.player         # a finger that left pause is the game's from there
        # A press that began on the glass's top edge, over a page whose bar is hidden.
        if ws.hidden_bar.edge(p):
            ws.input.game_pointer = _NOWHERE
            ws._ptr_was_down = p.down
            ws._ptr_last_x = px
            ws._ptr_last_y = py
            return
        click = p.click                 # (a drag that took the bar away begins on the page here)
        # A press held on a bar row's strip of tabs (`BarZone.strip`) is the
        # bar's to its release: its drag scrolls the tabs.
        if ws.bar_layer.zone_held(px, py, click, p.down):
            ws._ptr_was_down = p.down
            ws._ptr_last_x = px
            ws._ptr_last_y = py
            return
        # Windowed WM (#73): while a window OTHER than the playtest holds input
        # focus, the game-space pointer publishes with click/down stripped, so a
        # background running cart never eats the taps meant for the editor beside
        # it. The fullscreen-stack WM strips nothing.
        wm = ws.wm
        windowed = wm.has_desk
        # The idle publish is REUSED, not rebuilt (#66 lever 1, 2026-09-08).
        # While a healthy GAME owns the glass and the pointer did nothing this
        # frame -- no click, no held finger, not moved -- the game pointer this
        # frame would publish equals the one standing there, PROVIDED that one
        # is our own idle publish (anything else that wrote it -- an overlay
        # stripping a tap, a wallpaper -- replaced the object) and the geometry
        # it was mapped through has not moved. Rebuilding it anyway cost the
        # mapping's tuples every loop iteration of every play frame (~0.4 ms
        # a loop on the S3, see wm.py). A desk's focus strips only a click
        # or a held finger, which an idle frame has none of; its mapping is
        # the player window's, so there the key adds the viewport's answer:
        # the same object while nothing it maps through moved (a player
        # window's is made fresh each call, which never keeps). Under an app
        # the publish is kept the same way, and the layer walk below still
        # runs.
        kept = False
        if (not click and not p.down and not ws._ptr_was_down
                and px == ws._ptr_last_x and py == ws._ptr_last_y
                and ws.run.player.cart_error is None
                and ws.input.game_pointer is ws._gp_idle):
            # Same geometry? These seven reads are exactly what the fullscreen
            # WM's game_xy consumes; its memo checks the same key, but through
            # two calls and a property (~0.2 ms a loop on the S3).
            k = ws._gp_key
            run = ws.run
            gc = run.canvas
            sc = ws.bound_sys_canvas
            if sc is None:
                sc = gc
            if (gc is k[1] and sc is k[2]
                    and run.view is k[0]
                    and gc.w == k[3] and gc.h == k[4]
                    and sc.w == k[5] and sc.h == k[6]
                    and (not windowed or wm.viewport() is k[7])):
                if wm.top_is_player():
                    if _perf:
                        ws._pf_ptr[1] = _ticks_diff(_ticks_us(), _pt0)
                    return
                kept = True
        if not kept:
            # (the publish is one list, written in place: a moving finger's
            # frame makes no tuple)
            gp = ws.game_xy(px, py, ws._gp_row)
            _live = wm.player_has_pointer() if windowed else True
            gp[2] = click and _live
            gp[3] = p.down and _live and (click or self._owner is ws.run.player)
            ws.input.game_pointer = gp
            if click or p.down:
                ws._gp_idle = None              # a tap/hold: next frame republishes
            else:
                ws._gp_idle = gp
                k = ws._gp_key
                run = ws.run
                gc = run.canvas
                sc = ws.bound_sys_canvas
                if sc is None:
                    sc = gc
                k[0] = run.view
                k[1] = gc
                k[2] = sc
                k[3] = gc.w
                k[4] = gc.h
                k[5] = sc.w
                k[6] = sc.h
                k[7] = wm.viewport() if windowed else None
        if _perf:
            ws._pf_ptr[1] = _ticks_diff(_ticks_us(), _pt0)   # pre-walk share
        # Idle fast-path (2026-08-03): while a healthy GAME owns the glass and
        # the pointer is doing NOTHING (no click, no held finger, not moved
        # since last frame), the layer walk below routes nothing -- the cart
        # already got its touch state via game_pointer above. Skipping it
        # reclaims ~1ms/frame on the S3. Any edge (move/click/down) walks, so
        # taps, drags and hover all behave exactly as before; the crash panel
        # (cart_error) always walks so EDIT stays reachable.
        if (not click and not p.down and not ws._ptr_was_down
                and px == ws._ptr_last_x and py == ws._ptr_last_y
                and ws.run.player.cart_error is None and ws.wm.top_is_player()):
            return
        # _ptr_was_down makes the RELEASE frame walk: the windowed WM moves
        # focus on down->up, and that frame has no click, no down, no movement.
        ws._ptr_was_down = p.down
        ws._ptr_last_x = px
        ws._ptr_last_y = py
        # ...and a touch in an editor tab re-arms that same debounce. Past the idle
        # fast-path above, so a frame the pointer did nothing in pays nothing. The
        # held-finger flag is stored on every frame once an Editor has built the
        # router (the pointer is global, not a tab's) so it can never be left
        # stale True by a gesture that ended somewhere else; the router refuses
        # to commit under it.
        if (click or p.down) and _edits_commit(ws):
            ws.history.edit_ms = _ticks_ms()
        h = ws._history
        if h is not None:
            h.pointer_down = p.down
        # THE APP BAR CONTRACT, input half (docs/app_api_v1.md): a tap in a
        # REGISTERED app's bar band belongs to the bar, and the router routes it
        # BEFORE the app's own handle_pointer -- checked inside the walk (not
        # ahead of it) so an open overlay above the content still gets the tap
        # first, exactly as when each app hand-wrote this as its first statement.
        # Only a CLICK can reach the bar, so a move/hover frame pays one compare.
        _appbar = ws._apps_by_id if (click and not ws.windowed_chrome) else None
        # A press is its layer's until the finger lifts: a banner and the
        # keyboard beside the page take none that began on it, and a card, a
        # menu or a keyboard that came up over it ends it (`_let_go`).
        under = self._under
        if not p.down:
            self._under = None
        # Memoized, pre-reversed visible stack (Stage 6c) -- no per-frame allocation.
        for layer in ws.wm.visible_stack_rev():
            if (under is not None and layer is not under
                    and (layer is ws.note_layer or self._keys_up and layer is ws.osk_layer)):
                continue
            if _appbar is not None:
                _app = _appbar.get(layer.id)
                # An app on the host's "app" strip; one on a strip of its
                # own (Settings') or none (the task manager's) routes its bar.
                if _app is not None and _app.BAR == "app" \
                        and not getattr(_app, "glass", False):
                    _bar = ws._app_bar_route(_app, px, py)
                    if _bar is not None:            # the band is the bar's
                        if _bar:
                            return
                        continue
            if not _perf:
                _claimed = layer.handle_pointer(px, py, click)
                if click and p.down:
                    self._under = layer
                if _claimed:
                    if under is not None and layer is not under:
                        self._let_go(under, px, py)
                    return
                continue
            _tk = _ticks_us()
            _claimed = layer.handle_pointer(px, py, click)
            if click and p.down:
                self._under = layer         # (the last it reached, where none claims it)
            if _claimed and under is not None and layer is not under:
                self._let_go(under, px, py)
            _lus = _ticks_diff(_ticks_us(), _tk)
            _pf = ws._pf_ptr
            _pf[5] += 1
            if _lus > _pf[2]:
                _pf[2], _pf[3] = _lus, layer.id
            if _claimed:
                _pf[4] = layer.id
                _pf[0] = _ticks_diff(_ticks_us(), _pt0)
                return
        if _perf:
            ws._pf_ptr[0] = _ticks_diff(_ticks_us(), _pt0)

    def _let_go(self, layer, px, py):
        """The press that began on `layer`, which another now lies over, ends
        here: the layer hears the finger lift where it is, and the page
        under it taps nothing (`ui_draw.TAKEN`), nor does a run's, which
        reads its pointer in its own frame."""
        ws = self.ws
        p = ws.pointer
        self._under = None
        if self._owner is not None and self._owner is ws.run.player:
            self._owner.face.let_go()
        self._owner = None
        down, taken = p.down, _ui_draw.TAKEN[0]
        p.down, _ui_draw.TAKEN[0] = False, True
        try:
            layer.handle_pointer(px, py, False)
        finally:
            p.down, _ui_draw.TAKEN[0] = down, taken

    def _tick_pointer_dt(self, p):
        """Charge this frame's loop tick to the pointer SAMPLE, for kinetic
        scrolling (#113).

        A backend whose touch controller can't produce a sample every frame
        marks the repeat frames `pointer.fresh = False` (the T-Deck's GT911
        stalls 20-45ms on most finger-down reads, #74, so a drag yields ~20-30
        samples/s against a 30-60fps loop). Two rules follow:

        * a stale frame gets `None`, which tells ScrollRegion.drag_move to leave
          the release velocity alone -- the finger did not stand still, we
          simply learned nothing about it, and averaging in a zero would decay
          a real fling toward a stop;
        * its time is BANKED and handed to the next real sample, so a finger
          delta spanning three frames is divided by three frames of time. Charge
          one frame's dt to it instead and the velocity reads ~3x too fast.

        On a backend that samples every frame (the host's mouse, the scripted
        remote gestures) every frame is fresh, so this is exactly
        `self.frame_state.frame_dt_ms`. Every touch driver holds + flags
        (native/moy_input/moy_touch.c).

        (A "third rule" -- charge stale stretches past a threshold as real dt
        so a silent still finger decays the fling -- was built here on
        2026-08-19 and REVERTED the same day, on data: the theory said the
        Guition's AXS15231 goes quiet when a finger rests, and a 5s
        held-still trace said otherwise -- 88% of hold frames FRESH, ~55Hz of
        same-position reports whose zero deltas decay the velocity exactly
        like the GT911's. The controller's only true silence is after a LIFT,
        and the defect that motivated the rule was the driver waiting the
        GT911's 400ms hold bound to believe one -- fixed where it belongs, in
        the AXS driver's per-controller bound. The rule meanwhile killed
        real flicks dead: a lift's 400ms silence crossed the threshold and
        decayed the velocity to zero before the release ever fired.)"""
        ws = self.ws
        fs = ws.frame_state
        dt = fs.frame_dt_ms
        if getattr(p, "fresh", True):
            fs.pointer_dt_ms = min(dt + fs.stale_ptr_ms, 100.0)
            fs.stale_ptr_ms = 0.0
        else:
            fs.pointer_dt_ms = None
            fs.stale_ptr_ms = min(fs.stale_ptr_ms + dt, 100.0)

    # (The desktop/running-cart pointer handler -- the pause QUIT/CONTINUE + FPS-chip
    # tap + top-bar tool-switcher routing -- moved to Player.handle_pointer (Stage 2,
    # player.py); the "desktop" content layer routes to it via _PlayerLayer. The tool
    # bar's draw/tap stay on the shell, reached via draw_tool_bar / tool_bar_tap.)

    def nav(self, dx, dy):
        # Directional input (host arrows / device trackball). It belongs to
        # whichever surface holds a CARET -- the Editor's code tab, and a
        # cart's focused editor handle (#181: Notes is a cart, and the T-Deck's
        # ball IS its arrow keys, so a note whose caret the ball could not
        # reach would be unwritable past the first screen). Elsewhere the
        # launcher/desktop are pointer-driven and this is a no-op.
        #
        # Returns True when it was CONSUMED, which is the board loop's
        # question: the same pulses drive the cursor when no caret wants them.
        ws = self.ws
        if not (dx or dy):
            return False
        # Shift held extends the selection, as SELECT mode does.
        select = True if getattr(ws.input, "mods", 0) & _SHIFT else None
        view = _editor_tab(ws)
        if (ws.wm.input_kind() == "menu" and view in ("code", "theme_config")
                and ws.editor is not None):
            cl = ws.code_layer if view == "code" else ws.theme_config_layer
            cl.stop_autoscroll()
            if dy and cl.overlay_step(dy):
                ws.frame_state.dirty = True         # a row of an open overlay picked
                return True
            if dx:
                cl.caret_across()
            ws.editor.move(dy, dx, select)
            ws.frame_state.dirty = True             # caret moved -> redraw (#44)
            return True
        handle = self.focused_cart_editor()
        if handle is not None:
            handle.nav(dx, dy, select)
            ws.frame_state.dirty = True
            return True
        return False

    BALL_STEP = 2           # trackball pulses a step, on the roll's stronger axis
    BALL_TURN = 4           # pulses a step across a roll takes while it rolls
    BALL_ROLLING_MS = 150   # a roll stops this long after its axis's last pulse
    BALL_IDLE_MS = 300      # a pause this long forgets a partial step
    # A step's length on the coast's scroller: the scroller's fling rests
    # below MOY_UI_STOP_VEL (moy_ui.h, 0.02 a ms), a step a second here.
    COAST_UNIT = 20

    def ball_frame(self, dx, dy, click, pointer, cursor):
        """The trackball's frame, one face for the host's driver and a
        board's spine: its roll and click spent (`ball`), and a roll nothing
        took nudges `pointer` by `cursor` of each axis. Answers `ball`'s
        bits."""
        took = self.ball(dx, dy, click)
        if (dx or dy) and not took & 1:
            pointer.move(cursor(dx), cursor(dy))
        return took

    def ball(self, dx, dy, click=False):
        """The trackball this frame -- the T-Deck's, and the host's arrows
        standing in for it: (dx, dy) pulses and its click's press. Where
        the surface that holds the keys steps a selection
        (`InputPolicy.ball_steps`),
        every BALL_STEP pulses on the roll's stronger axis are a step of the
        direction W A S D make there, added to the input table's counts
        this frame (`add_steps`: a surface reads them as `steps`, never as a
        press, all of a fast roll's in the frame they came), the click is
        Enter's `run` (a press on the "ball" source, let go the next frame)
        and the cursor stays hidden; else a caret takes the roll (`nav`)
        and its surface the click where it has a use for it
        (`InputPolicy.ball_click`), else the roll is the cursor's and the
        click the pointer's. Answers
        bit 1 when the roll was taken, bit 2 when the click was (the pointer
        then sees no click)."""
        ws = self.ws
        took = 0
        steps = (dx or dy or click) and ws.input_policy.ball_steps()
        if dx or dy:
            if steps:
                self._ball_roll(dx, dy)
                took = 1
            elif self.nav(dx, dy):
                took = 1
        own = bool(click and not steps and ws.input_policy.ball_click())
        if (click and steps) or own:
            took |= 2
        if took:
            p = ws.pointer
            if p is not None:
                if took & 2:
                    p.click = False
                if p.visible:
                    p.visible = False
                    ws.frame_state.dirty = True
        src = ws._ball_src
        if ws._ball_down is not None:
            src.set_button(ws._ball_down, False)
            ws._ball_down = None
        if took & 2 and not own:
            if src is None:
                src = ws._ball_src = ws.input.source("ball")
            src.set_button("run", True)
            ws._ball_down = "run"
        r = ws._coast_r
        if r.flinging:
            self._ball_coast_tick(ws.input_policy.ball_steps())
        ws.ball_owed = ws._ball_down is not None or r.flinging
        return took

    def _ball_coast_tick(self, on):
        """A coasting roll's steps this frame: its fling on the toolkit's
        scroller advanced by the loop's dt (none the frame a roll fed it),
        decaying as a page's fling does; off a surface that steps, or below
        a step a second, it stops."""
        ws = self.ws
        r = ws._coast_r
        if not on:
            r.stop()
            return
        r.tick(0.0 if ws._coast_fed else ws.frame_state.frame_dt_ms)
        ws._coast_fed = False
        k = r.offset // self.COAST_UNIT - ws._coast_got
        if k > 0:
            ws._coast_got += k
            self._ball_steps(ws._coast_dir, k, coast=False)

    def _ball_roll(self, dx, dy):
        """Pulses toward the steps a roll owes: a reversal or a pause starts
        the axis over, and a step on one axis forgets the other's. While a
        roll steps on one axis (a pulse on it in the last BALL_ROLLING_MS) a
        step across it takes BALL_TURN pulses, so a roll along a row that
        drifts a pulse or two across it stays on the row (a sideways roll
        along the home's row never drops to its cards); once it stops, a
        turn steps as any roll does. The steps go to the input table as this
        frame's counts (`_ball_steps`)."""
        ws = self.ws
        now = _ticks_ms()
        if _ticks_diff(now, ws._ball_at) > self.BALL_IDLE_MS:
            ws._ball_ax = ws._ball_ay = 0
        ws._ball_at = now
        if (dx if ws._ball_axis == 1 else dy if ws._ball_axis == 2 else 0):
            ws._ball_axis_at = now
        elif _ticks_diff(now, ws._ball_axis_at) > self.BALL_ROLLING_MS:
            ws._ball_axis = 0
        ax, ay = ws._ball_ax, ws._ball_ay
        ax = dx if (dx > 0) != (ax > 0) and dx else ax + dx
        ay = dy if (dy > 0) != (ay > 0) and dy else ay + dy
        n = self.BALL_STEP
        nx = self.BALL_TURN if ws._ball_axis == 2 else n
        ny = self.BALL_TURN if ws._ball_axis == 1 else n
        if abs(ax) >= abs(ay) and abs(ax) >= nx:
            ws._ball_axis, ws._ball_axis_at = 1, now
            k = int(abs(ax) // n)
            self._ball_steps("right" if ax > 0 else "left", k)
            ax = ax - k * n if ax > 0 else ax + k * n
            ay = 0
        elif abs(ay) >= ny and abs(ay) > abs(ax):
            ws._ball_axis, ws._ball_axis_at = 2, now
            k = int(abs(ay) // n)
            self._ball_steps("down" if ay > 0 else "up", k)
            ay = ay - k * n if ay > 0 else ay + k * n
            ax = 0
        ws._ball_ax, ws._ball_ay = ax, ay

    def _ball_steps(self, name, k, coast=True):
        """`k` steps of `name` into this frame's counts; `ball_stepped`
        counts every one delivered. Under BALL_COAST (moy_input.h; 0, none)
        the steps a roll makes above BALL_COAST_RATE a second, measured over
        the time since its last step, become the coast's velocity instead:
        BALL_COAST thousandths of a step a ms each, delivered on by
        `_ball_coast_tick` until it decays."""
        ws = self.ws
        if k <= 0:
            return
        if coast and ws._coast:
            now = _ticks_ms()
            ms = max(1, _ticks_diff(now, ws._ball_rate_at))
            ws._ball_rate_at = now
            keep = max(1, ws._coast_rate * ms // 1000)
            r = ws._coast_r
            if name != ws._coast_dir:
                r.stop()
            if k > keep:
                ws._coast_dir = name
                if not r.flinging:
                    r.offset = ws._coast_got = 0
                r.fling((k - keep) * ws._coast * self.COAST_UNIT / 1000.0)
                ws._coast_fed = True
                k = keep
        ws.input.add_steps(name, k)
        ws.ball_stepped += k

    def bar_where(self):
        """The `where` of the bar over the fullscreen surface that holds the
        keys -- the home, Settings, the Editor, an app -- or "desk", the
        desk's bar over its windows (none while a full-screen window covers
        it), or None: a running cart, a surface with no bar, which Editor
        Junior is on a handheld."""
        ws = self.ws
        if ws.windowed_chrome:
            return "desk" if ws.wm.desk_open() and ws.wm.full_cover() < 0 else None
        if ws.pause.open and ws.pause.shows_bar():
            return "pause"
        kind = ws.wm.top_kind()
        if kind == "launcher":
            return "home"
        if kind == "menu":
            return None if ws.editor_app.junior and ws.built_editor_desk is None else kind
        app = ws.app(kind)
        return app.BAR if app is not None else None

    def _bar_keys(self, i, pressed, edge):
        """The keys on the bar (`BarLayer.focus_keys`), and the ways onto
        it: up from a surface at its top (its `at_top`: the home's cards at
        their top, a list's first row) or an up that went past the top of a page drawn
        last frame (`edge`, this frame's `ui_draw.edge_take`). Neither under a menu, a popover or
        a dialog, which hold the keys. True where the bar took them.
        `handle_input` calls it only while the bar holds the keys or one of
        those ways is taken."""
        ws = self.ws
        bl = ws.bar_layer
        if bl.focus is not None and self.bar_where() != bl.focus_where:
            bl.focus_leave()            # the surface under it went (a tap, a door)
            return False
        held = (ws.modal_layer() is not None and not self._pause_bar()) or ws.about
        if bl.focus is not None:
            took = False
            if pressed and not held:
                if bl.focus_where == "home":
                    ws.ach_ui.konami_watch(i)
                took = bl.focus_keys(i)
            # the strips name the bar's keys while it holds them, not under
            # a popover one of its items opened
            _ui_draw.on_bar(bl.focus is not None and ws.modal_layer() is None
                            and not ws.about)
            return took
        if held:
            return False
        where = self.bar_where() if (edge or (pressed and i.steps("up"))) else None
        if where is None:
            return False
        layer = ws.pause if where == "pause" else self._keys_layer()
        if layer is None:
            return False
        # A page whose keys step its stops went past its top; a canvas's or a
        # caret's surface, whose own popovers draw pages, says where it is at
        # its top, its page's edge among them (its `at_top`).
        if not (edge and where != "pause" and layer.ball_steps()):
            top = getattr(layer, "at_top", None)
            if top is None or not top():
                return False
        if not bl.focus_enter(where, self.bar_open_x(where)) or not pressed:
            return False
        if where == "home":
            ws.ach_ui.konami_watch(i)
        return True

    def _keys_layer(self):
        """The surface whose top the keys go up past onto the bar: on the
        desk the focused window's content (the desk's own, focus on none),
        else the content layer."""
        ws = self.ws
        if ws.windowed_chrome:
            kind = ws.wm.input_kind()
            if kind == "":
                return None             # a minimised window holds the focus
            if kind is not None:
                return ws.wm.content_for(kind)
        return ws.content_layer()

    def _pause_bar(self):
        """The pause menu holds the keys and the bar shows over it, nothing
        else over them: the bar's keys are the pause menu's to share."""
        ws = self.ws
        return (ws.pause.open and ws.pause.shows_bar() and not ws.sysmenu.open
                and not ws.confirm.open and not ws.play_sheet.open)

    def bar_open_x(self, where):
        """Where on `where`'s bar the keys land (an x in its bar's
        coordinates): the open tab's cell, the Editor's or the home's; None,
        the first item."""
        ws = self.ws
        if where == "menu":
            box = ws.editor_app.tab_box(ws.editor_app.tab)
        elif where == "home":
            box = ws.launcher_layer.tab_box(ws.launcher.tab)
        else:
            return None
        got = ws.bar_layer.cell(where, "zone")
        if box is None or got is None:
            return None
        return box[0] - got[0][1][0] + box[2] // 2

    def _alt_tab(self, i):
        """Alt+Tab and Alt+Shift+Tab walk the desk's windows (`cycle`),
        before any layer, on every keyboard with an Alt (a board's, the
        browser page's in a fullscreen whose keyboard lock gives it the
        chord); Alt's release ends the walk. A press is the key event
        turning into the chord, as THE PRESS is a byte's. True where it
        took the frame's keys."""
        wm = self.ws.wm
        ev = getattr(i, "key_event", 0) or 0
        was, self._ev = self._ev, ev
        self._press_ev = ev if ev != was else 0
        if not getattr(i, "mods", 0) & _ALT:
            if getattr(wm, "walk", None) is not None:
                wm.cycle_end()
        if ev == was or (ev & 0xFFFF) != 9 or (ev >> _MODS_AT) & ~_SHIFT & 0xFF != _ALT:
            return False
        cycle = getattr(wm, "cycle", None)
        if cycle is None or not cycle(-1 if (ev >> _MODS_AT) & _SHIFT else 1):
            return False
        i.spend_edges()
        return True

    def _start_step(self, i):
        """The console's key held with a tab key (`_tab_key`: a pad's L or
        R, Q or E): the screen before or after (`Screens.step`); held with
        Backspace, back (`InputPolicy.back`), inside text too, where
        Backspace types (the T-Deck's Mic+Backspace). True where it took the
        frame's keys."""
        if i.typed == 0x08 and not i.cart_keys:
            self.ws.input_policy.back()
            i.spend_edges()
            return True
        d = self._tab_key(i)
        if not d:
            return False
        self.ws.screens.step(d)
        i.spend_edges()
        return True

    def _backspace(self, i):
        """Backspace is back on the T-Deck, the one keyboard without Esc,
        wherever no text is typed (owner, 2026-12-07): `InputPolicy.back`,
        the bar's chevron's, Esc's and a pad's B's step; a game holding the
        keys keeps it, as it keeps B, and so does a surface whose page takes
        it (`Layer.takes_char`: an action's `chars="\\b"`, Calc's digit
        delete, the sprite tab's clear). On a desk keyboard, which has Esc,
        Backspace is the page's. True where it took the frame's keys. Asked
        only where the frame typed it, a press: a held key's repeat is never
        back."""
        if (i.text_mode or i.cart_keys or _ui_draw.input_kind() != "tdeck"
                or self.ws.input_policy.takes_backspace()):
            return False
        self.ws.input_policy.back()
        i.spend_edges()
        return True

    def _window_key(self, i):
        """Super+Up, Super+Down and Super+W, before any layer: the focused
        desk window full screen, back or minimised, and closed
        (`WindowedWM.window_key`); Super+Left and Super+Right the screen
        before or after (`Screens.step`), on every tier, on every keyboard with a Super (a
        board's, the host's, and the browser page's in its own fullscreen,
        whose keyboard lock gives it Super). On a press, as `_alt_tab`
        reads one. True where it took the frame's keys."""
        ev = self._press_ev
        if not ev or (ev >> _MODS_AT) & 0xFF != _SUPER:
            return False
        code = ev & 0xFFFF
        if code == _KEY_LEFT or code == _KEY_RIGHT:
            self.ws.screens.step(-1 if code == _KEY_LEFT else 1)
            i.spend_edges()
            return True
        verb = ("up" if code == _KEY_UP else "down" if code == _KEY_DOWN
                else "close" if code in (0x77, 0x57) else None)
        if verb is None or not self.ws.wm.window_key(verb):
            return False
        i.spend_edges()
        return True

    def _help_key(self, i):
        """F1, before any layer but a game holding the keys: the Handbook,
        on the page for the Editor's tab in front (`EditorApp.help`), else
        on its Shortcuts page. True where it opened it."""
        if self._press_ev != _KEY_F1 or i.cart_keys:
            return False
        ws = self.ws
        if ws.wm.input_kind() == "menu":
            took = ws.editor_app.help()
        else:
            app = ws.app("handbook")
            took = (app is not None and ws.wm.input_kind() != "handbook"
                    and ws.spine.open_app(app))
            if took:
                app.show("shortcuts")
        if took:
            i.spend_edges()
        return bool(took)

    def _mic_ctrl(self, i):
        """The T-Deck's Mic held with Z, Y, X, C, V or A inside text: that
        letter's Ctrl chord (undo, redo, cut, copy, paste, select all), the
        frame's key event made the chord for every layer after. True where
        it made one."""
        k = i.typed | 0x20
        if i.cart_keys or not i.text_mode or k not in _MIC_CTRL:
            return False
        i.key_event = k | (_CTRL << _MODS_AT)
        return True

    def _super_ctrl(self, i):
        """Super+C, V, X, Z, A and F, a desk keyboard's on a board (a
        Mac's Cmd as a P4's keyboards send it): the Ctrl chord, the frame's
        key event made it for every layer after; a game holding the keys
        reads Super raw. Never takes the frame's keys: False."""
        ev = self._press_ev
        if not ev or i.cart_keys or (ev >> _MODS_AT) & ~_SHIFT & 0xFF != _SUPER:
            return False
        k = (ev & 0xFFFF) | 0x20
        if k in _SUPER_CTRL:
            i.key_event = k | ((_CTRL | ((ev >> _MODS_AT) & _SHIFT)) << _MODS_AT)
            self._press_ev = self._ev = i.key_event
        return False

    def _esc_hold(self, i):
        """Esc held START_HOLD_MS over a game holding the keys pauses it,
        one that reads Esc included (a text game, a windowed one), so a
        game can always be left (owner, 2026-12-07); a tap of Esc stays the
        game's, but where it plays fullscreen (`InputPolicy.takes_stop`).
        Held is `stop` held (a game's keys) or, where Esc types its byte,
        the byte's repeats: a repeat comes only while the key is down.
        Another key between makes it no hold. True where it took the
        frame's keys."""
        ws = self.ws
        if i.typed == 0x1B or i.pressed("stop"):
            self._esc_down = (_ticks_ms() or 1) if ws._cart_keys and not ws.pause.open else 0
            return False
        if not self._esc_down:
            return False
        if not (i.held("stop") or (getattr(i, "key_repeats", 0) and i.repeat_key == 0x1B)):
            if i.typed or i.any_pressed():
                self._esc_down = 0
            return False
        if (_ticks_diff(_ticks_ms(), self._esc_down) < START_HOLD_MS
                or not ws._cart_keys or ws.pause.open):
            return False
        self._esc_down = 0
        ws.system_key()
        i.spend_edges()
        return True

    def esc_waits(self):
        """Whether an Esc that went down over a game may still become a hold
        (`_esc_hold`): the console's frames until its first repeat past
        START_HOLD_MS, so the kernel's front leaves it them
        (`player_pace.Pace.front_again`)."""
        return (self._esc_down != 0
                and _ticks_diff(_ticks_ms(), self._esc_down) < START_HOLD_MS + ESC_WAIT_MS)

    def _task_key(self, i):
        """Ctrl+Shift+Esc, before any layer: the task manager, as a desktop
        opens its own, beside the held console key. On a press. True where
        it took the frame's keys."""
        ev = self._press_ev
        if (ev & 0xFFFF) != 0x1B or (ev >> _MODS_AT) & 0xFF != _CTRL | _SHIFT:
            return False
        self.ws.open_tasks()
        i.spend_edges()
        return True

    def _caret_step(self, i):
        """A direction pressed while a caret has the keys: `nav` it, and
        no layer sees the press. False where no caret wants it."""
        ws = self.ws
        dx = i.steps("right") - i.steps("left")
        dy = i.steps("down") - i.steps("up")
        mods = getattr(i, "mods", 0)
        if mods & _CTRL and (mods & _ALT or dx):
            # Ctrl+Alt+arrows move the desk Editor's dividers; Ctrl+Left and
            # Right are the caret's word steps, the Code tab's chords
            return False
        if not (dx or dy) or self._caret() is None:
            return False
        if dy < 0 and not dx:
            top = getattr(self._keys_layer(), "at_top", None)
            if top is not None and top():
                return False            # up from the caret's top goes on to the bar
        self.nav(dx, dy)
        i.spend_edges()
        return True

    def _tab_key(self, i):
        """The tab step a key asks this frame (`InputPolicy.tab_step`): a
        pad's shoulders, L -1 and R 1 (the producers' `l` and `r` buttons;
        a game holding the keys reads them raw); Q -1 and E 1, typed alone;
        Ctrl+Tab 1 and Ctrl+Shift+Tab -1; Ctrl+PgUp -1 and Ctrl+PgDn 1.
        Else 0."""
        if i.pressed("l") or i.pressed("r"):
            return -1 if i.pressed("l") else 1
        k = i.typed
        if k in (0x71, 0x51, 0x65, 0x45) and not getattr(i, "mods", 0) & (_CTRL | _ALT):
            return -1 if k in (0x71, 0x51) else 1
        ev = self._press_ev
        if not ev or (ev >> _MODS_AT) & ~_SHIFT & 0xFF != _CTRL:
            return 0
        code = ev & 0xFFFF
        if code == 9:
            return -1 if (ev >> _MODS_AT) & _SHIFT else 1
        return -1 if code == _KEY_PGUP else 1 if code == _KEY_PGUP + 1 else 0

    def _caret(self):
        """The caret that has the keys, with no menu or popover over it
        and the bar not holding them: the Code tab's (or the theme's)
        editor, a cart's focused editor handle; else None."""
        ws = self.ws
        if ws.pause.open or ws.confirm.open or ws.play_sheet.open \
                or ws.sysmenu.open or ws.wm.popover_takes_keys() or ws.bar_layer.focus is not None:
            return None
        desk = ws.built_editor_desk
        if (ws.wm.input_kind() == "menu" and _editor_tab(ws) in ("code", "theme_config")
                and ws.editor is not None and (desk is None or desk.caret_keys())):
            return ws.editor
        return self.focused_cart_editor()

    def _caret_jump(self, ev):
        """Home, End, PgUp or PgDn pressed while a caret has the keys: its
        `jump`, Ctrl taking Home and End to the text's ends and Shift
        extending the selection. True where one took it."""
        code, mods = ev & 0xFFFF, ev >> _MODS_AT
        if not _KEY_PGUP <= code <= _KEY_END or mods & _ALT:
            return False
        caret = self._caret()
        if caret is None or not caret.jump(code, bool(mods & _CTRL),
                                           True if mods & _SHIFT else None):
            return False
        self.ws.frame_state.dirty = True
        return True

    def focused_cart_editor(self):
        """The cart editor handle holding the keyboard, or None."""
        ws = self.ws
        return ws.run.player.focused_editor()
