# Map (grep -n a name to jump there):
#   WindowChrome                       the mixin WindowedWM draws its chrome through
#   WindowChrome._win_chrome           a window's frame: strip, buttons, border, shadow
#   WindowChrome._icon_slot            a window's line icon (an app cart's own)
#   WindowChrome._win_title            a window's title ("Notes · Story ideas")
#   WindowChrome._full_chrome          a full-screen window's row on the glass
#   WindowChrome._paint_row            the row's head and its corner's controls
#   WindowChrome.draw_unders           the shadows the desk takes under the windows
#   WindowChrome._cast_onto            the shadows a window behind takes
#   WindowChrome._strip_button_hit     the strip's and the corner's fat-finger hit
#   WindowChrome._grip_hit_rect        the resize grip's touch target
#   WindowChrome.chip_rects           the taskbar chips in the bar
#   WindowChrome._draw_taskbar_chips   the desk bar's window chips
"""The windowed WM's CHROME: the per-window title strip (title + min/max/X),
border, drop shadow and resize grip, the fat-finger resolution of the strip
buttons and the grip, the rubber-band resize preview, and the taskbar chips in
the desktop bar. A mixin over `WindowedWM` -- it draws on the WM's root canvas
and reads its window table, focus and freeze streaks, and owns no state of its
own.
"""

from chrome import NAMES, MIN_TAP_MM   # not palette: chrome is the device-safe home
import layout_base as _layout_base
import ui_draw as _ui_draw
import iconsets as _iconsets
from wm_parts import _set_rect
import wm_strip as _strip
import wm_strip_ui as _strip_ui

# The frame itself (ring, strip, title, buttons, shadow) is the theme's frame
# style, drawn in C (ui.frame); the letterbox bezel keeps the shadow's black.
_SHADOW = NAMES["black"]

# The edges a resize moves, as the bits of a zone's mask.
RZ_L, RZ_R, RZ_T, RZ_B = 1, 2, 4, 8

# The pointer's shape over a resize zone, by its mask.
RZ_CURSOR = {RZ_L: "ew", RZ_R: "ew", RZ_T: "ns", RZ_B: "ns",
             RZ_L | RZ_T: "nwse", RZ_R | RZ_B: "nwse",
             RZ_R | RZ_T: "nesw", RZ_L | RZ_B: "nesw"}

# Shell-process title strips (registered apps contribute TITLE through the app
# registry instead; the player shows the live cart title).
_TITLES = {"menu": "Editor", "projects": "Make",
           "settings": "Settings", "update": "Update", "tasks": "Tasks",
           "webconsole": "Browser console", "signin": "Sign in", "pairhome": "Home Assistant"}
# The Editor's title in its theme mode (runtime/editors/theme_editor.py).
THEME_TITLE = "Theme"
_WAY_TAP = 48         # the way back's touch place on lent glass, each way
# The title of an Editor or a playtest, "Editor · Star Catcher": the app, the
# separator and the cart; the separator is a hyphen in a face without the dot
# (petme128). A chip under the 2026-10 look shows the app alone.
_SEP_DOT, _SEP_ASCII = " \u00b7 ", " - "
_SEPS = (_SEP_DOT, _SEP_ASCII)
_PLAY = "Play"

# The glyph of a window whose icon the icon set lacks (`_strip_icon`).
_ICON_GLYPHS = {"menu": "code", "projects": "projects", "settings": "gear",
                "update": "get", "desktop": "run", "tasks": "run"}
# ...and the slot of an icon set (runtime/toolkit/iconsets.py) each draws.
_ICON_SLOTS = {"menu": "code", "projects": "projects", "settings": "settings",
               "update": "getcarts", "desktop": "run", "tasks": "layout"}
# `win.header`'s `fill` (style.json's theme.look enum: plain, fill, bar, grad),
# whose focused header is the `value` colour and its title and icon `value_ink`.
_HEAD_FILL = 1
# A window's menu rows (`WindowChrome.window_menu`): its strip buttons' words
# and icons.
_WINDOW_ROW = {"min": ("Minimise", "minimize"), "max": ("Full screen", "maximize"),
               "restore": ("Restore", "minimize"), "close": ("Close", "close")}


class _StripVerb:
    """A window menu's row: strip button `name` of `win`, as its tap runs it.
    It names the window by its kind and identity, never holds it: the menu's
    rows outlive the menu (the Popup's and its page's last rows), and a
    closed window held would keep its buffer and content with it."""

    def __init__(self, wm, win, name):
        self.wm = wm
        self.kind = win.kind
        self.wid = id(win)
        self.name = name

    def __call__(self):
        wm = self.wm
        win = wm.windows.get(self.kind)
        if win is not None and id(win) == self.wid:
            wm._strip_do(win, self.name, self.kind == wm.focus_key)


def _title_sep():
    """The title separator the `title` face draws: the middle dot, else a
    hyphen (petme128 draws ASCII alone)."""
    info = _ui_draw.font_info(_ui_draw.font("title")[0]) if _ui_draw.font("title")[0] else None
    return _SEP_DOT if info is not None and info[4] == 0 else _SEP_ASCII


class WindowChrome:
    """The window chrome + taskbar chips of `WindowedWM` (its second base,
    after `WindowPaint`)."""

    def _win_grip(self, win, focused):
        """The resize grip: three diagonal steps in the bottom-right corner.
        Drawn SEPARATELY from the rest of the chrome because it sits INSIDE the
        content rect -- the window's content stamp overwrites it every frame, so
        it is the one piece the chrome freeze can never skip. A depth's
        rounded frame draws none (its corner still resizes,
        `_grip_hit_rect`)."""
        if not focused or _ui_draw.depth()[12] or win.saved is not None:
            return
        sc = self.root_canvas
        ink = self.ws.theme_colors["chrome_ink"]
        fs = self._fs()
        gx, gy, gw, gh = self._grip_rect(win)
        for i in range(3):
            d = (i + 1) * (gw // 4)
            sc.rect(gx + gw - d, gy + gh - 2 * fs, d, fs, ink)

    def _win_chrome(self, win, focused, quiet=False):
        """Title strip (title + min/max/X) + border + drop shadow + resize grip.
        The highlight follows INPUT FOCUS (which moves on click), not the stack.

        `quiet` (see _draw_windows) allows the FREEZE: once this exact chrome has
        been painted into every physical buffer, a quiet frame skips it and
        redraws only the grip. The streak counts CONSECUTIVE quiet paints, so any
        disturbance -- desk repaint, drag, cursor, animation, a changed title or
        theme -- restarts it and all buffers are refreshed before skipping
        resumes. A full-screen window's is its row (`_full_chrome`); a docked
        one has none (`dock`)."""
        if win.docked is not None:
            return
        if win.saved is not None:
            self._full_chrome(win, focused, quiet)
            return
        btns = self._win_btns(win)
        if win.dimmed:
            btns |= _ui_draw.FRAME_WASH
        title = self._win_title(win)
        look = self.ws.look.look_gen
        fs = self._fs()
        k = win._chrome_keys
        if (k[0] != win.x or k[1] != win.y or k[2] != win.w or k[3] != win.h
                or k[4] != win.title_h or k[5] != focused or k[6] != title
                or k[7] != btns or k[8] != look or k[9] != fs):
            k[0] = win.x
            k[1] = win.y
            k[2] = win.w
            k[3] = win.h
            k[4] = win.title_h
            k[5] = focused
            k[6] = title
            k[7] = btns
            k[8] = look
            k[9] = fs
            self._chrome_count += 1       # one count for every window's, so a
            win._chrome_gen = self._chrome_count  # new window never repeats one
        sig = win._chrome_gen
        if sig != getattr(win, "_chrome_sig", None):
            self._win_touched = True      # the chrome's pixels differ from last frame's
            self._outside_f = self.ws.frame_state.frames_drawn
        if not quiet or sig != getattr(win, "_chrome_sig", None):
            win._chrome_sig = sig
            win._chrome_streak = 0
        elif win._chrome_streak >= self.retained_n():
            self._win_grip(win, focused)
            return
        win._chrome_streak += 1
        self._chrome_drew = True
        self.ws.icon_spec()               # the look's icon set, for the title buttons
        # The game window's content stands in further than the frame takes
        # (_win_edge): the frame's body paints that matte, as it does the foot.
        matte = _ui_draw.FRAME_MATTE if win.edge > self._frame_edge() else 0
        rect = _set_rect(win._frame_rect, win.x, win.y, win.w, win.h)
        th = self.ws.theme_colors
        word = int(btns) | matte
        cv = self.root_canvas
        _ui_draw.frame(cv, th, rect, win.title_h, title, focused, word, fs)
        _strip.stamp(cv, th, win.x, win.y, win.w, win.h, win.title_h, title, focused, word, fs,
                     self._strip_unit(fs), self._strip_icon(win), self._strip_tone(focused),
                     bool(btns & _ui_draw.FRAME_BACK), look, self._win_radius(win))
        self._win_grip(win, focused)

    def _strip_unit(self, fs):
        """The strip page's unit: the chrome's unit at the window's font
        scale (2 on a desk at chrome size 1, the font scale on a handheld)."""
        return _layout_base.unit() * _layout_base.chrome_size(fs)

    def _strip_icon(self, win):
        """The icon a window's strip and its chip show: its icon set slot,
        else its kind's glyph."""
        icon = self._icon_slot(win)
        return icon if icon in _iconsets.SLOT else _ICON_GLYPHS.get(win.kind, "app")

    def _strip_tone(self, focused):
        """The strip's ink as a role: the title's ink on the focused
        window's strip (the depth's on a filled header, `value_ink`), the
        dimmed chrome ink behind."""
        if not focused:
            return "chrome_ink_dim"
        if _ui_draw.depth()[12]:
            return "value_ink" if self.ws.look.live.look[0].get("win.header") == _HEAD_FILL \
                else "chrome_ink"
        return "title_ink"

    def _strip_args(self, win):
        """The strip's rect and what it shows, for `wm_strip`."""
        btns = self._win_btns(win)
        return (_set_rect(win._strip_rect, win.x + 1, win.y + 1, win.w - 2, win.title_h),
                self._strip_unit(self._fs()), self._win_title(win), self._strip_icon(win),
                self._strip_tone(win.kind == self.focus_key), bool(btns & _ui_draw.FRAME_BACK),
                self._win_radius(win))

    def strip_run(self, win, name, focused):
        """Strip button `name` of `win`, tapped: a framed window's runs its
        strip page's action (`wm_strip_ui`, which calls `_strip_do`); a
        full-screen row's runs at once."""
        if win.saved is not None:
            self._strip_do(win, name, focused)
            return
        self._strip_at = (win, focused)
        _strip_ui.TAP[0] = self._strip_tapped
        try:
            _strip.fire(name)
        finally:
            self._strip_at = None
            _strip_ui.TAP[0] = None

    def _strip_tapped(self, name):
        at = self._strip_at
        if at is not None:
            self._strip_do(at[0], name, at[1])

    def _strip_do(self, win, name, focused):
        if name in _strip.SCREEN_NAMES:
            self.ws.screens.go(_strip.SCREEN_NAMES.index(name))
        elif name == "close":
            self._close_window(win.kind)
        elif name == "back":
            if not self._win_back(win) and win.bare:
                self._close_window(win.kind)
        elif name == "max":
            self.toggle_max(win)
        elif name == "min":
            self.minimize(win, True)
            if focused:
                self.move_focus(None)

    def window_menu(self, win, at):
        """`win`'s title-strip buttons as a menu hung at `at` (x, y) on the
        glass -- a right click or a long press on its strip or its taskbar
        chip (`context_at`): Minimise, Full screen or Restore, and Close,
        those its strip carries. False where it carries none."""
        names = [n for n, _r, _side in self._frame_buttons(win)]
        rows = []
        for name in ("min", "max", "close"):
            if name not in names:
                continue
            if name == "close":
                rows.append(("sep",))
            word, icon = _WINDOW_ROW[name] if name != "max" or win.saved is None \
                else _WINDOW_ROW["restore"]
            rows.append(("item", word.upper(), _StripVerb(self, win, name), icon, word))
        if not rows:
            return False
        title = self._chip_title(win)
        self.ws.menu_ui.open_at([("header", title.upper(), None, "", title)] + rows, at)
        return True

    def _is_game(self, win):
        """Whether `win` is a game's window: the player's, running a game.
        The player's window running a window-bound app cart (Notes) is an
        app window, full screen as every app's is: its row, its title."""
        return win.kind == "desktop" and not self.ws.run.app_window_canvas

    def _barless(self, win):
        """Whether `win` full screen shows no buttons and no title: a game's,
        or an app's whose page has the bar off (`ui.page(bar=False)`) until
        the app fails."""
        if win.kind != "desktop":
            return win.bare and not self.ws.hidden_bar.up
        run = self._run_of(win)
        return (self._is_game(win) or (run.barless and run.player.cart_error is None and not self.ws.hidden_bar.up)
                or (run.whole and not self.ws.hidden_bar.up))

    def _run_of(self, win):
        return self.ws.run if win.proc is None else win.proc.run

    def _full_chrome(self, win, focused, quiet):
        """A full-screen window's row on the root canvas: the band's ground
        and the row (`_paint_row`) where the row lies above the content;
        nothing where the app's own band is the row, which its content draw
        carries (`_paint_row` into the window's buffer), and nothing over a
        game: play shows no window buttons (owner, 2026-10-31). Frozen on
        quiet frames as a strip is."""
        if not win.row and (win.kind != "desktop" or self._run_of(win).whole) or self._is_game(win):
            return
        # (a page with the bar off: the row takes its ground, the page's own corner's colour)
        way = win.bare and win.row > 0
        ground = self.ws.theme_colors["panel"] if way else \
            self._run_of(win).canvas.pix(0, 0) if self._barless(win) else None
        sig = (win.w, win.h, win.row, self._full_title(win), self._win_btns(win),
               self.ws.look.look_gen, self._fs(), ground)
        if sig != getattr(win, "_chrome_sig", None):
            self._win_touched = True
            self._outside_f = self.ws.frame_state.frames_drawn
        if not quiet or sig != getattr(win, "_chrome_sig", None):
            win._chrome_sig = sig
            win._chrome_streak = 0
        elif win._chrome_streak >= self.retained_n():
            return
        win._chrome_streak += 1
        self._chrome_drew = True
        if ground is not None:
            if way:
                self._paint_way(win, self.root_canvas, self._way_rect(win))
            else:
                self.root_canvas.rect(win.x, win.y, win.w, win.row, ground)
            return
        if win.row:
            self.ws.bar_layer.paint_band(self.root_canvas, (win.x, win.y, win.w, win.row))
        self._paint_row(win, self.root_canvas)

    def _way_rect(self, win):
        """Where `win`, on glass an app lent it (`bare`), has the way back to
        that app: its row, else the place its app's own top row leaves for it
        (`App.way_rect`), None before the app laid that out."""
        if win.row:
            return self._row_rect(win)
        r = self.content_for(win.kind).way_rect()
        return None if r is None else (win.x + r[0], win.y + r[1], r[2], r[3])

    def _way_title(self, win):
        """What stands beside the way back: the app's title on a row of the
        glass, nothing in the app's own."""
        return self._full_title(win) if win.row else ""

    def _paint_way(self, win, cv, r):
        """The way back at `r`, on the page's ground."""
        th = self.ws.theme_colors
        self.ws.icon_spec()
        cv.rect(r[0], r[1], r[2], r[3], th["panel"])
        _strip.draw(cv, th, r, self._strip_unit(self._fs()), self._way_title(win), "app", "", True, 0, True, True)

    def _paint_row(self, win, cv, title=None):
        """A full-screen row's head and controls on `cv` (the glass's
        coordinates): the strip page (`wm_strip_ui`) on the row, as on every
        window's strip -- the back chevron where its app has a page open, the
        window's icon and title, then minimise, restore and close -- in the
        band's ink over the band's ground, which is under it already."""
        self.ws.icon_spec()               # the look's icon set, for the buttons
        if title is None:
            title = self._full_title(win)
        win._row_t = title
        a = self._row_args(win)
        _strip.draw(cv, self.ws.theme_colors, a[0], a[1], title, a[3], a[4], a[5], 0, True)

    def _row_args(self, win):
        """A full-screen row's strip-page rect and what it shows, as
        `_strip_args` answers a framed window's: the row's band (no ring),
        the title it last showed, the band's ink, no
        corner columns."""
        r = self._row_rect(win)
        return (_set_rect(win._strip_rect, r[0], r[1], r[2], r[3]),
                self._strip_unit(self._fs()), win._row_t, self._strip_icon(win),
                "chrome_ink",
                bool(self._win_btns(win) & _ui_draw.FRAME_BACK), 0)

    def _row_head(self, win):
        """A full-screen row's icon and title cell (the strip page's head),
        placed again only where what places it moved: a placement is a
        layout pass, and a full-screen row asks for it several times a
        frame (`_full_title`)."""
        a = self._row_args(win)
        r = a[0]
        k = win._head_keys
        g = self.ws.look.look_gen
        if (k[0] != r[0] or k[1] != r[1] or k[2] != r[2] or k[3] != r[3] or k[4] != a[1]
                or k[5] != a[2] or k[6] != a[3] or k[7] != a[5] or k[8] != g):
            k[0] = r[0]
            k[1] = r[1]
            k[2] = r[2]
            k[3] = r[3]
            k[4] = a[1]
            k[5] = a[2]
            k[6] = a[3]
            k[7] = a[5]
            k[8] = g
            win._head = _strip.head(a[0], a[1], a[2], a[3], a[4], a[5], a[6], True)
        return win._head

    def _full_title(self, win):
        """A full-screen row's title: the Editor's names its cart alone
        (EDITOR_LAYOUT.md's frame). Where the app's band follows it, the
        title shows whole in the title slot or not at all, the head its icon
        alone, as it is where the band's row needs the slot
        (`WindowedWM._row_tight`)."""
        doc = self._theme_doc(win)
        cart = self.ws.cart.get("title") if win.kind == "menu" and self.ws.cart else None
        if doc is not None:
            t = doc.name                        # the theme mode names its theme alone
        elif cart:
            t = str(cart)
        else:
            t = self._win_title(win)
        if win.kind == "desktop" or win.row or win.bare:
            return t
        head = self._row_head(win)              # placed once: a placement is a layout pass
        if self._row_tight(win, head):
            return ""
        n = _layout_base.chrome_size(self._fs()) * 8 // _layout_base.render_scale()
        x = head[0] + win.title_h // 2 + n + 2   # past the head's icon
        room = self._full_slot(win, head) - n - x
        fid = _ui_draw.font("title")[0]
        return t if _ui_draw._C.text_cut(t, max(0, room), self._fs(), fid) == t else ""

    def _theme_doc(self, win):
        """The theme the Editor's window holds in its theme mode, or None."""
        if win.kind != "menu":
            return None
        app = self.ws.built("editor_app")
        return getattr(app, "theme", None)

    def _icon_slot(self, win):
        """The icon set's slot a window's line icon and its chip draw: its
        kind's, the Editor's theme mode's palette, or a window-bound app
        cart's own (Notes' `notes`)."""
        ws = self.ws
        if self._theme_doc(win) is not None:
            return "palette"
        p = getattr(win, "proc", None)      # a running set's, not the front run's
        run = p.run if p is not None else ws.run if win.kind == "desktop" else None
        if run is not None and run.app_window_canvas and run.project is not None and run.project.cart:
            name = str(run.project.cart.get("id") or "")
            name = name[name.rfind(".") + 1:]
            if name in _iconsets.SLOT:
                return name
        return _ICON_SLOTS.get(win.kind, win.kind)

    def _win_icon_img(self, win):
        """The icon sheet of the app cart `win` runs, found once per window."""
        got = getattr(win, "_icon_img", False)
        if got is not False:
            return got
        ws = self.ws
        img = None
        for app in getattr(ws, "app_layers", ()):
            if app.id != win.kind:
                continue
            for c in ws.carts.all:
                if app.is_app(c):
                    img = ws.covers.icon_sheet_for(c)
                    break
            break
        win._icon_img = img
        return img

    # -- depth: rounded frames and shadows (ui.use_depth) ---------------------

    def _win_radius(self, win):
        """The depth's corner radius for `win` (0 under a frame style's frame)."""
        if not _ui_draw.depth()[12]:
            return 0
        return _ui_draw.frame_geom(win.w, win.h, win.title_h)[0]

    def _win_foot(self, win):
        """The rows under `win`'s content its rounded bottom corners take
        (none full screen)."""
        if not _ui_draw.depth()[12] or win.saved is not None:
            return 0
        return _ui_draw.frame_geom(win.w, win.h, win.title_h)[1]

    def _frame_edge(self):
        """The columns the depth's window frame takes past its first on each
        side (a 2 px frame: 1), focused or not: the content rect leaves them
        out (and the bottom line's, where no foot holds it), so no content
        pixel lies under the frame and a row's mark stands off it (design
        review R3-25)."""
        if not _ui_draw.depth()[12]:
            return 0
        look = self.ws.look
        if self._edge_gen != look.look_gen:   # the look's, read once a publish
            lk = look.live.look[0]
            w = max(lk.get("win.frame.w", 0), lk.get("win.frame_back.w", 0))
            self._edge = max(0, (w + 50) // 100 - 1)
            self._edge_gen = look.look_gen
        return self._edge

    def _win_edge(self, win):
        """The columns `win`'s content stands in from its frame each side:
        the frame's edge, and in the player's window running a game its
        foot too, so the game sits as far from the frame at its sides as
        above the foot; an app's page lies on the body, as a shipped app's."""
        if win.saved is not None:
            return 0                      # full screen: no frame
        e = self._frame_edge()
        if win.kind == "desktop" and not self.ws.run.player.is_app():
            return max(e, self._win_foot(win))
        return e

    def _pad_extent(self, win, x, y, w, h, out=None):
        """(x, y, w, h) grown by what its draw touches beyond it: the border,
        the classic 3px shadow, or the depth's shadow at its full size; a
        full-screen window draws nothing past the glass it covers. Written
        into the list `out` when one is given."""
        if win.saved is not None:
            if out is not None:
                return _set_rect(out, x, y, w, h)
            return (x, y, w, h)
        if _ui_draw.depth()[12]:
            g = _ui_draw.frame_geom(w, h, win.title_h)
            if out is not None:
                return _set_rect(out, x - g[2] - 2, y - g[3] - 2, w + g[2] + g[4] + 4,
                                 h + g[3] + g[5] + 4)
            return (x - g[2] - 2, y - g[3] - 2, w + g[2] + g[4] + 4, h + g[3] + g[5] + 4)
        if out is not None:
            return _set_rect(out, x - 2, y - 2, w + 7, h + 7)
        return (x - 2, y - 2, w + 7, h + 7)

    def draw_unders(self, clip=None):
        """Every visible window's shadow and outline fringe, bottom to top,
        over the desk the backdrop layer just painted: the whole desk, or only
        `clip`, the rect a cache restore covered -- and never over the bar,
        which the windows stay off too. Over a window, the casts of the windows
        above it are its own repaint's (`_cast_onto`), so each lands once on
        freshly painted pixels. A window being dragged or resized casts the
        same shadow as a still one: a moving thing keeps its shadow. A cache
        restore `_blit_backdrop_cache` left to it (`_fill`) is laid with the
        first shadow, in one pass."""
        fill = self._fill
        self._fill = None
        try:
            if not _ui_draw.depth()[12]:
                return
            rc = self.root_canvas
            th = self.ws.theme_colors
            x0, y0, w, h = self.desk_rect()
            x1, y1 = x0 + w, y0 + h
            if clip is not None:
                x0, y0 = max(x0, clip[0]), max(y0, clip[1])
                x1, y1 = min(x1, clip[0] + clip[2]), min(y1, clip[1] + clip[3])
            if x1 <= x0 or y1 <= y0:
                return
            rc.clip(x0, y0, x1 - x0, y1 - y0)
            try:
                for key in self.z_order:
                    win = self.windows.get(key)
                    if win is None or win.minimized or win.saved is not None:
                        continue
                    mode = _ui_draw.UNDER_WASH if win.dimmed else _ui_draw.UNDER_FULL
                    if fill is None:
                        _ui_draw.frame_under(rc, th, self._shown_rect(win), win.title_h,
                                             key == self.focus_key, mode)
                    else:
                        cache = fill[0]
                        ba = getattr(cache, "_batch_arr", None)
                        if ba is not None and ba[0] > 4:
                            cache.flush_batch()
                        _ui_draw.frame_under_fill(rc, th, self._shown_rect(win), win.title_h,
                                                  key == self.focus_key, cache._buf, fill[1],
                                                  fill[2], mode)
                        fill = None
            finally:
                rc.clip()
        finally:
            if fill is not None:
                self._lay(self._laid)

    def _shown_rect(self, win):
        """Where `win` stands this frame: a live resize's rubber rect, else
        its own (the window's kept list, written in place: read it, never
        keep it) -- what its shadow and outline fringe follow."""
        g = self._resize
        if (g is not None and self.windows.get(g[0]) is win
                and win.kind != "desktop" and self._live_resize_ok()):
            return (g[10], g[11], g[5], g[6])
        return _set_rect(win._shown, win.x, win.y, win.w, win.h)

    def _cast_onto(self, i, within=None):
        """The windows above z-slot `i` cast their shadows and outline
        fringes over what window `i` has just painted -- its whole frame when
        its chrome drew this frame, else its content rect, and of that only
        rect `within` where given -- bottom to top; a full-screen window and
        one docked in a slot (`dock`, part of its host) cast none. Window `i` painted those
        pixels afresh, so each blend lands once; what it left alone keeps the
        casts it took when it was painted."""
        order = self.z_order
        n = len(order)
        if i >= n - 1 or not _ui_draw.depth()[12]:
            return
        key = order[i]
        win = self.windows[key]
        chrome = self._chrome_drew
        if chrome:
            rx, ry, rw, rh = win.x, win.y, win.w, win.h
        else:
            rx, ry, rw, rh = win.content_rect()
        dx, dy, dw, dh = (win.x, win.y, win.w, win.h) if win.saved is not None \
            else self.desk_rect()
        x0, y0 = max(dx, rx), max(dy, ry)
        x1, y1 = min(dx + dw, rx + rw), min(dy + dh, ry + rh)
        if within is not None:
            x0, y0 = max(x0, within[0]), max(y0, within[1])
            x1 = min(x1, within[0] + within[2])
            y1 = min(y1, within[1] + within[3])
        if x1 <= x0 or y1 <= y0:
            return
        rc = self.root_canvas
        th = self.ws.theme_colors
        focus = self.focus_key
        onto = (win.x, win.y, win.w, win.h)
        clipped = False
        try:
            for j in range(i + 1, n):
                k = order[j]
                up = self.windows.get(k)
                if (up is None or up.minimized or up.saved is not None
                        or up.docked is not None):
                    continue
                rect = self._shown_rect(up)
                ex = self._pad_extent(up, rect[0], rect[1], rect[2], rect[3])
                if (ex[0] >= x1 or ex[1] >= y1 or ex[0] + ex[2] <= x0
                        or ex[1] + ex[3] <= y0):
                    continue
                if not clipped:
                    rc.clip(x0, y0, x1 - x0, y1 - y0)
                    clipped = True
                mode = _ui_draw.UNDER_WASH if up.dimmed else _ui_draw.UNDER_FULL
                if chrome:
                    _ui_draw.frame_under_onto(rc, th, rect, up.title_h, k == focus,
                                              onto, win.title_h, key == focus, mode)
                else:
                    _ui_draw.frame_under(rc, th, rect, up.title_h, k == focus, mode)
        finally:
            if clipped:
                rc.clip()

    def _resize_feet(self):
        """A look that moves the depth re-sizes every window's foot and
        frame edge (its content rect, and so its buffer)."""
        gen = self.ws.look.look_gen
        if gen == self._foot_gen:
            return
        self._foot_gen = gen
        for key in self.z_order:
            win = self.windows.get(key)
            if win is not None and (win.foot != self._win_foot(win)
                                    or win.edge != self._win_edge(win)):
                self.resize_window(win, win.w, win.h)

    def _page_named(self, win):
        """The page a shell app names in its window's title (a story's,
        Settings' Achievements), or None."""
        app = self.ws.app(win.kind)
        return app.page_title() if app is not None else None

    def _win_title(self, win, named=None):
        """The title of `win`. `named`: the page its app names, for a caller
        that has just asked it (`_page_named`)."""
        ws = self.ws
        p = getattr(win, "proc", None)
        if p is not None:
            return p.title()                  # a running set's game
        if win.kind == "desktop":
            t = str((ws.cart.get("title") if ws.cart else "") or "GAME")
            if getattr(self, "play_intent", None) == "dev":
                return _PLAY + _title_sep() + t       # a playtest from the Editor
            named = ws.bar_layer.page_named("tool") if ws.run.app_window_canvas else ""
            if named and named != t:
                return t + _title_sep() + named       # the page an app names ("Notes · Story ideas")
            return t
        if named is None:
            named = self._page_named(win)
        if named:
            return named                      # the page a shell app names (a story's)
        base = ws.spine.app_title(win.kind)
        if not base:
            base = _TITLES.get(win.kind)
            if base is None:
                base = win.kind.upper()
        t = getattr(ws.app(win.kind), "bar_title", None)
        if t and t != base:
            return base + _title_sep() + t     # the document its bar names ("Paint · Garden")
        doc = self._theme_doc(win)
        if doc is not None:
            return THEME_TITLE + _title_sep() + doc.name     # "Theme · custom"
        if win.kind == "menu" and ws.cart:
            t = ws.cart.get("title")
            if t:
                return base + _title_sep() + str(t)
        return base

    def _chip_title(self, win):
        """A window's chip label: its title, or under the 2026-10 look the app
        alone where the title names the app and a cart ("Editor"), and a
        playtest's the cart alone ("Star Catcher", D-23), never a second
        "Play" beside the Editor's."""
        named = self._page_named(win)
        t = self._win_title(win, named or "")
        if named and t == named:
            t = self.ws.spine.app_title(win.kind) or t  # the chip names the app
        for sep in _SEPS:
            at = t.find(sep)
            if at > 0 and win.kind == "desktop" and self.ws.run.app_window_canvas:
                return t[:at]                     # an app's chip names the app
            if at > 0 and win.kind == "desktop":
                return t[at + len(sep):]          # a playtest's chip names the cart
            if at > 0 and (win.kind == "menu" or self.ws.registered_app(win.kind) is not None):
                return t[:at]                     # the Editor's, an app's: the app
        return t

    def _win_btns(self, win):
        """The frame's optional strip buttons for `win` (ui_draw.FRAME_*):
        minimize on every window, a running game's too (`minimize`
        minimises its run while it is hidden), so every frame has one control set; and
        the back chevron while its app has a page of it open
        (docs/history/look_2026-10.md step 27a), which the chrome's freeze signature
        carries, and on a window handed a screen, whose back gives it back
        (`hands_back`)."""
        if self.ws.app_has_page(win.kind) or self.hands_back(win.kind):
            return _ui_draw.FRAME_MIN | _ui_draw.FRAME_BACK
        return _ui_draw.FRAME_MIN

    def frame_buttons(self, win):
        """Window `win`'s title-strip buttons as the glass shows them, left
        to right: [(name, rect, right)] (what a tool that taps them asks)."""
        return self._frame_buttons(win)

    def _frame_buttons(self, win):
        """The title-strip buttons as the frame style lays them, left to right:
        [(name, rect, right)]. Close, maximize, and `_win_btns`' minimize and
        back; a full-screen window's on its row (`_row_rect`), and none on a
        full-screen game's. Placed again only where what places them moved:
        a placement is a layout pass, and the pointer's shape asks for them
        wherever it stands over a strip."""
        full = win.saved is not None
        if full:
            if self._barless(win):
                r = self._way_rect(win) if win.bare else None
                if r is None:
                    return []
                # a thumb's place, out to the glass's corner and into the gap round it
                u = _layout_base.chrome_size(self._fs())
                w = (_strip.WAY_W + _strip.PAD) * u if win.row else r[2]
                return [("back", (win.x, win.y, max(r[0] - win.x + w, _WAY_TAP * u),
                                  r[1] - win.y + r[3] if win.row else _WAY_TAP * u), False)]
            a = self._row_args(win)
        else:
            a = self._strip_args(win)
        r = a[0]
        k = win._btn_keys
        g = self.ws.look.look_gen
        if (k[0] != r[0] or k[1] != r[1] or k[2] != r[2] or k[3] != r[3] or k[4] != a[1]
                or k[5] != a[2] or k[6] != a[3] or k[7] != a[4] or k[8] != a[5]
                or k[9] != a[6] or k[10] != full or k[11] != g):
            k[0], k[1], k[2], k[3] = r[0], r[1], r[2], r[3]
            k[4], k[5], k[6], k[7], k[8], k[9], k[10], k[11] = (a[1], a[2], a[3], a[4], a[5],
                                                                a[6], full, g)
            _strip.buttons(a[0], a[1], a[2], a[3], a[4], a[5], a[6], win._btns, full)
        return win._btns

    def _win_back(self, win, offered=False):
        """The window's back -- its chevron, and Esc and B while it holds the
        focus: its surface steps out of the page it has open
        (`InputPolicy.step`), under the window's layout context, and, where
        `offered` (B), out of its app's declared back (`back_offered`: Notes'
        open note, as `InputPolicy.takes_b`). False where it has none open
        (no chevron shows; the keys stay its own). On its first page a
        window handed a screen gives it back (`hand_back`)."""
        ws = self.ws
        policy = ws.input_policy
        s = ws.surface_of(win.kind)
        if s is None:
            return False
        if not (policy.has_page(s) or (offered and s.back_offered())):
            return self.hand_back(win.kind)
        if win.ctx is not None:
            self.install_window(win.ctx, win, draws=False)
        try:
            policy.step(s)
        finally:
            if win.ctx is not None:
                self.install_window(self.root_ctx)
        ws.mark_dirty()
        return True

    def _strip_buttons(self, win):
        """The title-strip buttons as (name, rect), RIGHT to LEFT."""
        return [(n, r) for n, r, _side in reversed(self._frame_buttons(win))]

    def _strip_button_hit(self, win, px, py):
        """Fat-finger resolution for the strip buttons (owner report 2026-07-27:
        'when I exit a window it stays on the desktop'). At font scale 1 the
        visual buttons are 16px (~1.7mm on the 7\" glass) at 18px pitch, so a
        finger tap missed the exact rect and fell through to the drag-arm --
        the window moved a little and never closed. A tap anywhere in a button
        GROUP's block (the group's span out to the window's edge on its side,
        plus a small overhang below the strip) resolves to the group's NEAREST
        button center. Per-button padding can't work at this pitch; same fix
        class as _grip_hit_rect."""
        fs = self._fs()
        pad = 6 * fs
        strip = self.row_h() if win.saved is not None else 1 + win.title_h
        way = win.bare and not self.ws.hidden_bar.up
        if not (win.y <= py < win.y + strip + pad + (_WAY_TAP if way else 0)):
            return None
        btns = self._frame_buttons(win)
        if not btns:
            return None
        if way:                     # its place alone: the app's own buttons stand beside it
            r = btns[0][1]
            return "back" if px < r[0] + r[2] and py < r[1] + max(r[3], strip + pad if win.row else 0) else None
        best = None
        bd = None
        for right in (False, True):
            grp = [(n, r) for n, r, side in btns if side == right]
            if not grp:
                continue
            if right:
                left, end = min(r[0] for _, r in grp) - pad, win.x + win.w
            else:
                left, end = win.x, max(r[0] + r[2] for _, r in grp) + pad
            if not (left <= px < end):
                continue
            for name, (bx, by, bw, bh) in grp:
                cx = bx + bw // 2
                cy = by + bh // 2
                d = (px - cx) * (px - cx) + (py - cy) * (py - cy)
                if bd is None or d < bd:
                    best, bd = name, d
        return best

    def _grip_rect(self, win):
        fs = self._fs()
        g = 12 * fs
        return (win.x + win.w - g, win.y + win.h - g, g, g)

    def _grip_hit_rect(self, win):
        """The grip's TOUCH target -- twice the drawn grip plus an overhang past
        the window corner (owner report 2026-07-10: the 24px visual grip is too
        small for a finger on the 7\" panel; ~48px is the usual touch minimum).
        Drawing keeps _grip_rect, only the pointer hit-test uses this."""
        fs = self._fs()
        g = 24 * fs
        over = 4 * fs
        return (win.x + win.w - g, win.y + win.h - g, g + over, g + over)

    def _rz_band(self):
        """(outside, inside, corner) of a window's resize zones, in root
        pixels: a few of the chrome's unit inside the frame, outside it what
        takes the zone to MIN_TAP_MM across on this glass, and how far each
        corner's zone reaches along its two edges."""
        n = _layout_base.chrome_size(self._fs()) * _layout_base.unit()
        inside = 2 * n
        total = 5 * n
        diag = getattr(self.ws, "panel_diagonal_in", None)
        if diag:
            full = self.root_canvas
            r = _layout_base.render_scale()
            gw, gh = full.w * r, full.h * r
            per_mm = (gw * gw + gh * gh) ** 0.5 / (float(diag) * 25.4) / r
            tap = int(MIN_TAP_MM * per_mm + 0.999)
            if tap > total:
                total = tap
        return (total - inside, inside, max(total, 12 * n))

    def _resize_edges(self, win, px, py):
        """The edges (a mask of RZ_*) a press at (px, py) resizes `win` by:
        within its zones, which straddle the frame (`_rz_band`) but for the
        top's, which lies above it (the strip is the drag's), or on its
        grip; 0 elsewhere, and for a full-screen, docked or minimised one."""
        if win.saved is not None or win.docked is not None or win.minimized:
            return 0
        o, i, c = self._rz_band()
        x0, y0 = win.x, win.y
        x1, y1 = x0 + win.w, y0 + win.h
        if not (x0 - o <= px < x1 + o and y0 - o <= py < y1 + o):
            return 0
        g = self._grip_hit_rect(win)
        if g[0] <= px < g[0] + g[2] and g[1] <= py < g[1] + g[3]:
            return RZ_R | RZ_B
        m = 0
        if px < x0 + i:
            m = RZ_L
        elif px >= x1 - i:
            m = RZ_R
        if py < y0:                       # the strip itself is the drag's
            m |= RZ_T
        elif py >= y1 - i:
            m |= RZ_B
        if m and not m & (RZ_T | RZ_B):
            if py < y0 + c:
                m |= RZ_T
            elif py >= y1 - c:
                m |= RZ_B
        elif m and not m & (RZ_L | RZ_R):
            if px < x0 + c:
                m |= RZ_L
            elif px >= x1 - c:
                m |= RZ_R
        return m

    def _live_resize_ok(self):
        """Live-body resize needs the rect-clipped stamp (see _blit_backdrop_cache);
        without it (the web RecordingLayer) the rubber-band outline preview stays."""
        return hasattr(self.root_canvas, "blit_strip_rect")

    def _draw_resizing_window(self, win, focused, x, y, cw, ch):
        """The 'real OS' resize feel (#58): during the gesture the window BODY
        follows the edge -- frame + title strip + grip at the rubber rect, the
        RETAINED content cropped into the new content rect (anchored top-left;
        grow reveals the panel field -- no re-layout mid-gesture, the real reflow
        still lands on release via _resize_window). Draws via a temporary rect
        swap so _win_chrome/content_rect need no size plumbing."""
        sc = self.root_canvas
        ox, oy, ow, oh = win.x, win.y, win.w, win.h
        win.x, win.y, win.w, win.h = x, y, cw, ch
        try:
            cx, cy, cwid, chei = win.content_rect()
            if cwid > 0 and chei > 0:
                sc.rect(cx, cy, cwid, chei, self.ws.theme_colors["panel"])
                sc.blit_strip_rect(win.buf, cx, cy, cx, cy, cwid, chei)
            self._win_chrome(win, focused)
        finally:
            win.x, win.y, win.w, win.h = ox, oy, ow, oh

    # -- the taskbar chips (open windows in the desktop bar) --------------------

    def _chips_cell(self):
        """(bar, cell) of the desk's `chips` widget in the root layout's
        packing (shell_layout.pack), or None where no bar places it. Kept
        while the packing stands: a new packing is a new list."""
        bars = self.root_ctx.layout.bars
        m = self._cell_memo
        if m is not None and m[0] is bars:
            return m[1]
        got = None
        for bar in bars:
            for c in bar[3]:
                if c[0] == "chips" and got is None:
                    got = (bar, c)
        self._cell_memo = (bars, got)
        return got

    def _chips_same(self, m):
        """Whether the open windows and their chip titles are memo `m`'s,
        compared in place (`chip_rects`)."""
        kinds, titles = m[0], m[1]
        j = 0
        for k in self._kinds:
            win = self.windows.get(k)
            if win is None:
                continue
            if j >= len(kinds) or kinds[j] != k:
                return False
            t = self._chip_title(win)
            if titles[j] != t:
                return False
            j += 1
        return j == len(kinds)

    def chip_rects(self):
        """One chip per open window where the bar page places it in the
        `chips` widget's cell: across a top or bottom bar a labelled chip
        each, down a side bar its icon alone; a chip the cell cannot hold
        is left out. Returns [(kind, rect, label)] in the order the windows opened (the
        back-stack's, never the z-order, so a chip never moves when the focus
        does), on the root canvas; deterministic, so draw + hit-test share it
        without stored state. The answer is kept while the windows, their
        titles, the cell and the scales stand (`_chip_memo`, compared in place
        so that a frame that asks again allocates nothing): the list is
        shared, never changed."""
        got = self._chips_cell()
        if got is None:
            return []
        lay = self.root_ctx.layout
        fs = lay.fs
        m = self._chip_memo
        if (m is not None and m[2] is got and m[3] == fs and m[4] == lay.cs
                and self._chips_same(m)):
            return m[5]
        return self._chips_made(got, lay, fs)

    def chip_model(self):
        """The bar page's `wins` (bar_ui): a row per open window in the order
        they opened -- its kind, its chip title, its icon, whether it holds
        the focus (its chip marked) and its ink: a minimised window's the
        chrome ink, another's the dim chrome ink, the focused one's its
        mark's. The list is kept while all of that stands, compared in
        place, so the page's state is written only on a change."""
        k = self._wins_keys
        i = 0
        same = True
        for kind in self._kinds:
            win = self.windows.get(kind)
            if win is None:
                continue
            on = kind == self.focus_key and not win.minimized
            t = self._chip_title(win)
            if i + 4 > len(k):
                k.extend((None, None, None, None))
                same = False
            if k[i] != kind or k[i + 1] != t or k[i + 2] != on or k[i + 3] != win.minimized:
                k[i], k[i + 1], k[i + 2], k[i + 3] = kind, t, on, win.minimized
                same = False
            i += 4
        if i != len(k):
            del k[i:]
            same = False
        if same:
            return self._wins_rows
        rows = []
        for j in range(0, i, 4):
            icon = self.chip_icon(self.windows[k[j]])
            rows.append({"k": k[j], "title": k[j + 1], "icon": icon, "on": k[j + 2],
                         "tone": "" if k[j + 2] else "chrome_ink" if k[j + 3] else "chrome_ink_dim"})
        self._wins_rows = rows
        return rows

    def chip_icon(self, win):
        """The icon `win`'s chip shows: its app's slot, else its kind's glyph."""
        icon = self._icon_slot(win)
        if icon not in _iconsets.SLOT:
            icon = _ICON_GLYPHS.get(win.kind, "app")
        return icon

    def _chips_made(self, got, lay, fs):
        """`chip_rects`' answer made again (its comprehensions' cells are
        made on every call of the function that holds them, so they live
        here, where only a change runs): the bar page's
        (`BarLayer.page_chip_rects`)."""
        kinds = tuple(k for k in self._kinds if k in self.windows)
        if not kinds:
            return []
        titles = tuple(self._chip_title(self.windows[k]) for k in kinds)
        out = []
        self._chip_memo = (kinds, titles, got, fs, lay.cs, out)
        paged = self.ws.bar_layer.page_chip_rects(got[0], [])
        for k, r in paged or ():
            out.append((k, r, titles[kinds.index(k)]))
        return out

    def _draw_taskbar_chips(self):
        """The chips that moved, laid onto the desk's bar in this buffer and
        the RETAINED_FRAMES after it (`_chip_streak`), from the bar's strip
        (`BarLayer.lay_chips`): the bar's one draw paints them, so a rect laid
        over a bar drawn whole is byte for byte that bar. The desk's cache
        takes them in the frame they move, so a restore that lays it brings
        them along; a frame whose chips stand lays nothing."""
        g = self.chips_gen()
        d = self._chip_dirty
        if d[2] <= d[0]:
            return
        bar = self.ws.bar_layer
        r = (d[0], d[1], d[2] - d[0], d[3] - d[1])
        if g != self._chip_sig:
            self._chip_sig = g
            self._chip_streak = 0
            self._outside_f = self.ws.frame_state.frames_drawn
            cache = self._backdrop if self._backdrop_valid else None
            if cache is not None and not hasattr(cache, "blit_strip_rect"):
                cache = None
                self._backdrop_layer.owe_bar()    # (its bar laid whole at its next restore)
            if not bar.lay_chips("desk", r, cache) and cache is not None:
                self._backdrop_layer.owe_bar()
        elif self._chip_streak >= self.retained_n():
            d[0] = d[1] = d[2] = d[3] = 0
            return
        else:
            bar.lay_chips("desk", r)
        self._chip_streak += 1

    def chips_gen(self):
        """A count that moves whenever the chips' pixels would: each chip's
        window, rect and label, whether it has the focus and whether its
        window is minimised, compared in place in one kept list. What moved
        joins `_chip_dirty` (root coordinates, x0 y0 x1 y1): each chip that
        changed where it was and where it is, with its marks' reach
        (`BarLayer.chip_reach`), the whole bar where the chips came or went.
        The bar's strips key their chips on it (`bar_layer._KEY_CHIPS`)."""
        k = self._chip_keys
        chips = self.chip_rects()
        moved = len(k) != 5 * len(chips)
        if moved:
            self._chip_damage(None)
            k[:] = [None] * (5 * len(chips))
        i = 0
        for key, r, lb in chips:
            foc = key == self.focus_key
            mini = self.windows[key].minimized
            if (k[i] != key or k[i + 1] != r or k[i + 2] != lb or k[i + 3] != foc
                    or k[i + 4] != mini):
                if k[i + 1] is not None:
                    self._chip_damage(k[i + 1])
                self._chip_damage(r)
                k[i] = key
                k[i + 1] = r
                k[i + 2] = lb
                k[i + 3] = foc
                k[i + 4] = mini
                moved = True
            i += 5
        if moved:
            self._chip_gen += 1
        return self._chip_gen

    def _chip_damage(self, r):
        """Chip rect `r` (root coordinates) and its marks' reach joined to
        `_chip_dirty`; None: the whole bar that holds the chips."""
        got = self._chips_cell()
        if got is None:
            return
        bar = got[0]
        bx, by, bw, bh = bar[1]
        if r is None:
            x, y, w, h = bx, by, bw, bh
        else:
            x, y, w, h = self.ws.bar_layer.chip_reach(bar, (r[0] - bx, r[1] - by, r[2], r[3]))
            x += bx
            y += by
        d = self._chip_dirty
        if d[2] <= d[0]:
            d[0], d[1], d[2], d[3] = x, y, x + w, y + h
        else:
            d[0] = min(d[0], x)
            d[1] = min(d[1], y)
            d[2] = max(d[2], x + w)
            d[3] = max(d[3], y + h)

    def chip_tap(self, key):
        """Taskbar chip click -- pure FOCUS verbs, never a pop: restore a
        minimized window (and focus it), minimize the focused one (apps only;
        the focus leaves it, as the title strip's minimize leaves it), or just
        move focus to it. Nothing closes from the taskbar."""
        ws = self.ws
        win = self.windows.get(key)
        if win is None:
            return
        ws.mark_dirty()
        if win.minimized and win is self.playtest():
            self.bring_to_front("menu")     # it shows in its Editor, never alone
        elif win.minimized:
            self.minimize(win, False)
            self.move_focus(key)
        elif key == self.focus_key:
            self.minimize(win, True)
            self.move_focus(None)
        else:
            self.move_focus(key)
