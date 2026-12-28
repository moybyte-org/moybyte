# Map (grep -n a name to jump there):
#   WindowRoute                  the mixin WindowedWM routes input through
#   WindowRoute._route_key       the keys to the focused window's content
#   WindowRoute._route_pointer   a press, a drag, a double click, a resize, a strip button, the content
#   WindowRoute._wheel_behind    the wheel over a window without the focus
#   WindowRoute._hover_behind    a mouse's hover over a window without the focus
#   WindowRoute._win_at          the topmost window under the pointer
"""The windowed WM's INPUT ROUTING: the keys go to the focused window's
content (the HOME key and a window's back chevron first), and the pointer
raises and focuses a window, drags it by its strip, resizes it from an edge
or a corner, presses its strip's buttons, or reaches its content in window
coordinates under its layout context. A mouse's hover and the wheel reach
the window under the pointer whether or not it has the focus, and move no
focus, as on a desktop. A mixin over `WindowedWM`, after its
paint, chrome and overlays among the bases: it runs on an input event,
never on a still frame. It owns no state of its own: the drag, the resize,
the focus it moves and the surface last handed a frame of no input are the
WM's.
"""

from widgets import rect_in as _in
from moy_input import PB_MIDDLE as _PB_MIDDLE
from ticks import _ticks_ms, _ticks_diff
from ui_draw import DOUBLE_MS as _DOUBLE_MS, input_kind as _input_kind

_DRAG_MIN = 4                         # px of travel before a press becomes a drag


class WindowRoute:
    """The key and pointer routing of `WindowedWM` (a later base)."""


    def _route_key(self, i):
        """Keyboard goes to the FOCUSED window's content -- focus moves on click,
        independent of the back-stack, so typing lands in the editor while a
        playtest keeps running beside it. No focused window (the desktop root) ->
        return False and the launcher layer takes the keys. The HOME key is the
        desk's, whatever holds focus but a game (`ws.home.home_key`: show the
        desktop, or bring the windows back). B and Esc are the window's back
        chevron while it shows one (`_win_back`)."""
        if not self.z_order:
            return False
        win = self._focus_win()
        if i.pressed("home") and (win is None or win.kind != "desktop"):
            self.ws.home.home_key()
            return True
        if self._wheel_behind(i):
            return True
        if win is None or win.minimized:
            return False
        if i.pressed("full") and self.full_key():
            return True
        content = self.content_for(win.kind)
        if content is None:
            return False
        if win.docked is not None:
            host = self.content_for("menu")
            keys = getattr(host, "dock_keys", None)
            if keys is not None and keys(i):
                return True           # the host Editor's chords reach past its game
        if (i.pressed("b") or i.pressed("stop")) and self._win_back(win, offered=i.pressed("b")):
            return True               # the window's back chevron (`_win_back`)
        if i.pressed("b") and self._pad_leaves(win):
            return True               # a pad's B on its first page: the window left
        if getattr(content, "KEYS_IDLE", False) and self._keys_idle(i, content):
            return True               # a second frame of no input: nothing to hand it
        if win.ctx is not None:
            self.install_window(win.ctx, win, draws=False)
            try:
                return bool(content.handle_input(i))
            finally:
                self.install_window(self.root_ctx)
        return bool(content.handle_input(i))

    def _wheel_behind(self, i):
        """The wheel over a window that has no focus scrolls that window
        and leaves the focus where it is, as a desktop's does: a frame whose
        input is the wheel alone (its modifiers held with it), the pointer a
        mouse's over an app window's content, is that window's. A frame
        that also carries a key stays the focused window's whole. Whether
        it took the frame."""
        if not (getattr(i, "wheel_x", 0) or getattr(i, "wheel_y", 0)):
            return False
        p = self.ws.pointer
        if (p is None or p.down or not getattr(p, "hovers", False) or i.any_pressed()
                or i.last_key or getattr(i, "typed", 0) or getattr(i, "key_event", 0)
                or getattr(i, "key_repeats", 0) or getattr(i, "rep_word", 0)):
            return False
        key = self._win_at(p.x, p.y)
        if key is None or key == self.focus_key:
            return False
        win = self.windows[key]
        content = self.content_for(win.kind)
        if win.kind == "desktop" or win.docked is not None or content is None:
            return False
        self._into_behind(win, content.handle_input, i)
        return True

    def _hover_behind(self, key, px, py):
        """A mouse's pointer with nothing held over window `key` (None: over
        none, or over the focused one) at (px, py): an unfocused app
        window's content is handed it as a hover, in its own coordinates,
        so its page marks what it rests on and its wheel acts there, while
        the focus stays where it is; the window it last hovered in, left,
        is handed a hover off its page, so its mark goes."""
        was = self._behind
        if was is not None and was != key:
            self._behind = None
            win = self.windows.get(was)
            content = self.content_for(win.kind) if win is not None else None
            if content is not None and was != self.focus_key:
                self._into_behind(win, content.handle_pointer, -1, -1, False)
        if key is None:
            return
        win = self.windows[key]
        content = self.content_for(win.kind)
        if win.kind == "desktop" or win.docked is not None or content is None:
            return
        self._behind = key
        cx, cy, _cw, _ch = win.content_rect()
        self._into_behind(win, content.handle_pointer, px - cx, py - cy, False)

    def _into_behind(self, win, call, *args):
        """`call(*args)` -- a content's `handle_pointer` or `handle_input` --
        in unfocused window `win`'s layout context. A change it marks (the
        console's dirty flag, an app's damage) owes the window a draw of
        its buffer at the next paint (`win._owed`), as only the focused
        window's content is drawn on every painted frame."""
        if win.ctx is None:
            return
        ws = self.ws
        fs = ws.frame_state
        was = fs.dirty
        fs.dirty = False
        self.install_window(win.ctx, win, draws=False)
        try:
            call(*args)
        finally:
            self.install_window(self.root_ctx)
            hit = bool(fs.dirty) or bool(ws.app_abi.damage_take())
            fs.dirty = True if hit else was
        if hit:
            win._owed = True
            win._stamp_streak = 0

    def _pad_leaves(self, win):
        """A gamepad's B on window `win`'s first page, where B is the
        host's back (`Layer.B_BACK`, and an app cart's in the player's
        window; a game's B is its own): what its
        strip's button does, Minimise where a back minimises it
        (`BACK_MINIMISES`), else Close, as B leaves the surface on a
        handheld, since a pad has no pointer for the strip. True where it
        was."""
        if _input_kind() != "pad" or self._is_game(win):
            return False
        s = self.ws.surface_of(win.kind)
        if s is None or not (s.B_BACK or win.kind == "desktop"):
            return False                # (the player's window here runs an app: B is its back)
        names = [n for n, _r, _side in self._frame_buttons(win)]
        name = "min" if getattr(s, "BACK_MINIMISES", False) else "close"
        if name not in names:
            return False
        self._strip_do(win, name, True)
        self.ws.mark_dirty()
        return True

    def _keys_idle(self, i, content):
        """Whether the frame's keys hold nothing -- no button held or
        pressed, no key or key event (F6 types no byte), repeat, wheel,
        middle button or modifier (a press of the pointer's own is its
        `handle_pointer`'s: a finger's drag is no key) -- and `content` was
        handed such a frame the last time it was handed one: a KEYS_IDLE
        surface does nothing with a second (`Layer.KEYS_IDLE`)."""
        if (i.any_held() or i.any_pressed() or i.last_key or getattr(i, "typed", 0)
                or getattr(i, "key_event", 0)
                or getattr(i, "key_repeats", 0) or getattr(i, "rep_word", 0)
                or getattr(i, "wheel_x", 0) or getattr(i, "wheel_y", 0)
                or getattr(i, "pointer_buttons", 0) & _PB_MIDDLE or getattr(i, "mods", 0)):
            self._idle_keys = None
            return False
        if self._idle_keys is content:
            return True
        self._idle_keys = content
        return False

    def _win_at(self, px, py):
        """The slot key of the topmost VISIBLE window under the pointer (incl.
        its border), or None."""
        for k in reversed(self.z_order):
            win = self.windows[k]
            if win.minimized:
                continue
            if win.x <= px < win.x + win.w and win.y <= py < win.y + win.h:
                return k
        return None

    def window_at(self, px, py):
        """The key of the topmost visible window under (px, py), or None:
        what a press there reaches before any layer (the touch pad asks)."""
        return self._win_at(px, py)

    def context_at(self, px, py):
        """A secondary press at (px, py) (`InputPolicy.context`): on a
        taskbar chip or a title strip the window's menu (`window_menu`);
        else the window under it takes focus, and the menu of what is under
        it opens in its content (`Layer.context`, in the window's
        coordinates); the desk's where no window is. The surface that took
        it, True where the window manager's menu opened, or None."""
        self.sync_windows()
        if self.full_cover() < 0:
            for key, rect, _label in self.chip_rects():
                if _in(px, py, rect):
                    self._chip = None               # a long press's: it taps nothing
                    return self.window_menu(self.windows[key], (px, py)) or None
        key = self._win_at(px, py)
        if key is None:
            b = self._backdrop_layer
            return b if b.context(px, py) else None
        win = self.windows[key]
        if key != self.focus_key:
            self.move_focus(key)
            self.ws.mark_dirty()
        strip = self._row_h() if win.saved is not None else 1 + win.title_h
        if py < win.y + strip and self._frame_buttons(win):
            return self.window_menu(win, (px, py)) or None
        content = self.content_for(win.kind)
        if content is None:
            return None
        if win.kind == "desktop":
            return content if content.context(px, py) else None    # the Player maps the glass
        cx, cy, _cw, _ch = win.content_rect()
        self.install_window(win.ctx, win, draws=False)
        try:
            return content if content.context(px - cx, py - cy) else None
        finally:
            self.install_window(self.root_ctx)

    def _route_pointer(self, px, py, click):
        ws = self.ws
        self.sync_windows()
        p = ws.pointer
        if p is None or not p.down:
            self._content_gesture = False   # finger up: the desk renders live again
        if click:
            self._grab = 0                  # a new press: whose it is is settled below
            self._chip = None
        # An in-flight RESIZE follows the pointer; released -> apply the new size.
        if self._resize is not None:
            kind, ox, oy, ow, oh, cw, ch, edges, wx, wy, rx, ry = self._resize
            win = self.windows.get(kind)
            if win is None:
                self._resize = None
            elif p.down:
                rx, ry, cw, ch = self._rubber(win, edges, wx, wy, ow, oh,
                                              px - ox, py - oy)
                self._resize = (kind, ox, oy, ow, oh, cw, ch, edges, wx, wy, rx, ry)
                # keeps_animating's gesture leg owns the repaint.
                return True
            else:
                self._resize = None
                win.saved = None                   # a manual size clears "maximized"
                win.x, win.y = rx, ry
                self.resize_window(win, cw, ch)   # the one relayout
                return True
        # An in-flight DRAG follows the pointer until release.
        if self._drag is not None:
            kind, gdx, gdy = self._drag
            win = self.windows.get(kind)
            if win is None or not p.down:
                self._drag = None
                # Restart the trail restore on RELEASE (owner report 2026-08-02:
                # "drag a window very fast and let go" draws the window twice;
                # dwell before letting go and it does not).
                #
                # _BackdropLayer.draw skips the restore once _desk_streak
                # reaches retained_n(), and a drag saturates it. Geometry is in
                # the desk signature, and that signature is tracked SILENTLY
                # while a gesture is live (see the comment there), so release
                # finds it equal and nothing restarts the streak. The next
                # painted frame -- whenever it comes: a cursor move, the clock
                # -- then rotates onto a buffer still holding the window's old
                # position and SKIPS the restore that would erase it. Dwelling
                # works because the extra frames paint the settled window into
                # every buffer before the gesture ends.
                #
                # Caught by capturing all three framebuffers mid-symptom: each
                # held the window at a different point in the drag. The STREAK,
                # not the cache -- invalidating _backdrop_valid here is the
                # 120ms live desk re-render #155 removed. Bisected on glass:
                # this line alone fixes it; also forcing _full_debt (the first
                # attempt) measured as no difference at all and was dropped.
                self._desk_streak = 0
                if win is not None and self._gesture_hist:
                    self._rest = (kind, gdx, gdy)
                    self._rest_end = ws.frame_state.frames_drawn + self.retained_n()
            else:
                self._move_window(win, px - gdx, py - gdy)
                return True
        # A pressed-but-not-yet-moved strip grab becomes a drag after _DRAG_MIN px.
        if self._drag_armed is not None:
            kind, ox, oy, wx, wy = self._drag_armed
            win = self.windows.get(kind)
            if win is None or not p.down:
                self._drag_armed = None
            elif abs(px - ox) >= _DRAG_MIN or abs(py - oy) >= _DRAG_MIN:
                self._drag_armed = None
                if win.saved is not None:          # a full-screen row: restore
                    wx, wy = self._restore_under(win, ox, oy)
                    # The desk the full screen covered: rendered live and
                    # captured once (nothing drew it meanwhile), and the
                    # whole glass restored from it (_seed_gesture_hist).
                    self._backdrop_valid = False
                    self._desk_streak = 0
                self._drag = (kind, ox - wx, oy - wy)
                self._seed_gesture_hist()   # #58: pre-move footprint, every buffer
                self._move_window(win, px - (ox - wx), py - (oy - wy))
                return True
        # A press on a taskbar chip is the WM's, and taps the chip as it comes
        # up over it; a long press opens the window's menu instead
        # (`context_at`), and its release taps nothing.
        if self._chip is not None:
            key = self._chip
            if p.down:
                return True
            self._chip = None
            for k, rect, _label in self.chip_rects():
                if k == key and _in(px, py, rect):
                    self.chip_tap(key)
            return True
        if self._grab == 1:
            # A press on chrome reaches no content, its release included.
            if not p.down:
                self._grab = 2
            return True
        if not self.z_order:
            return False
        # Taskbar chips live in the OS bar row, above every window -- and
        # under a full-screen one, which covers the bar.
        if click and self.full_cover() < 0:
            for key, rect, _label in self.chip_rects():
                if _in(px, py, rect):
                    self._chip = key
                    return True
        # Every edge and corner resizes, from a zone that straddles the frame.
        # The WM holds that press (_grab): no window's content captures it.
        hit = self._resize_zone_at(px, py) if click else None
        if hit is not None:
            key, edges = hit
            win = self.windows[key]
            if key != self.focus_key:
                self.move_focus(key)
                ws.mark_dirty()
            self._grab = 1
            self._held_in = None
            self._resize = (key, px, py, win.w, win.h, win.w, win.h, edges,
                            win.x, win.y, win.x, win.y)
            self._seed_gesture_hist()   # #58: pre-resize footprint, both buffers
            return True
        # A press held since it went down in the focused window's content --
        # a finger's, the left button's or the middle button's -- stays that
        # window's wherever the pointer goes, its release included, as a
        # browser's pointer capture keeps it: a drag scrolls on past the frame.
        held = bool(p.down) or bool(getattr(ws.input, "pointer_buttons", 0) & _PB_MIDDLE)
        key = self._held_in
        if click or key is None or key != self.focus_key or key not in self.windows:
            key = self._win_at(px, py)
        # A mouse resting over a window without the focus hovers in it; a
        # press there focuses it first (below).
        hover = not click and not held and getattr(p, "hovers", False)
        if hover or self._behind is not None:
            self._hover_behind(key if hover and key != self.focus_key else None, px, py)
        if key is None:
            # Clicking the desktop moves focus to it; a bar is not the desk,
            # so a widget's tap (a popover over the focused window) keeps it.
            # Only its OS bar is interactive; the home is not invisibly
            # present underneath.
            if (click and self.focus_key is not None
                    and not ws.bar_layer.bar_at("desk", px, py)):
                self.move_focus(None)
                ws.mark_dirty()
            return bool(self._backdrop_layer.handle_pointer(px, py, click))
        win = self.windows[key]
        # A click FOCUSES the window it lands in -- and never pops anything (the
        # owner call: looking at the editor must not end the playtest beside it).
        # Closing is explicit: the strip X, the pause menu's Quit in a focused game,
        # or an app's own exit verb.
        if click and key != self.focus_key:
            self.move_focus(key)
            ws.mark_dirty()
        focused = (key == self.focus_key)
        self._held_in = key if focused and held else None
        if click and win.docked is None:
            name = self._strip_button_hit(win, px, py)
            if name is not None:
                self._grab = 1
                ws.mark_dirty()
                self.strip_run(win, name, focused)
                return True
            if (win.saved is None and py < win.y + 1 + win.title_h) \
                    or self._on_row_head(win, px, py):
                # A strip, or a full-screen row's head, which a drag restores;
                # a second press on it within a double click toggles full screen.
                self._grab = 1
                now, was = _ticks_ms(), self._strip_press
                if was is not None and was[0] == key and _ticks_diff(now, was[1]) < _DOUBLE_MS:
                    self._strip_press = None
                    self.toggle_max(win)
                    return True
                self._strip_press = (key, now)
                self._drag_armed = (key, px, py, win.x, win.y)
                return True
        elif not focused:
            return True         # a press's drag reaches the focused window alone; a hover is `_hover_behind`'s
        if win.kind == "desktop":
            # Content: the Player translates system->game coords itself via
            # ws.game_xy, which this WM maps onto the window's viewport.
            if win.row and self._barless(win):
                py = max(py, win.y + win.row)       # (the rows of a bar that is off are the page's edge)
            return bool(self.content_for("desktop").handle_pointer(px, py, click))
        # App window: dispatch the content in WINDOW-LOCAL coords under the
        # window's layout context (the app's own bar row is its toolbar).
        cx, cy, _cw, _ch = win.content_rect()
        lx, ly = px - cx, py - cy
        content = self.content_for(win.kind)
        if content is None:
            return True
        if p.down:
            self._content_gesture = True    # scrolling INSIDE a window: the desk
                                            # is static -> _BackdropLayer caches
        self.install_window(win.ctx, win, draws=False)
        try:
            content.handle_pointer(lx, ly, click)
        finally:
            self.install_window(self.root_ctx)
        return True
