# Map (grep -n a name to jump there):
#   WindowedWM                    the windowed tier's presentation of the back-stack
#   WindowedWM.draw_stack         the frame router's draw list
#   WindowedWM.keys_to_cart       focus-aware key routing
#   WindowedWM.close_window_kind  close one window by its kind
#   WindowedWM.enter_console      the desk's PLAY: park the windows, the home fullscreen
#   WindowedWM.leave_console      the home's X: the route's restore op, the windows back
#   WindowedWM.hold_caches        the ledger's holds on the backdrop and the snapshots
#   WindowedWM.show_desk          the HOME key on the desk: minimise all, or restore all
"""The WINDOWED window manager -- the big-screen / P4 "One" presentation tier
(#73 / #58 "Desktop look"; spec docs/shell_ux_v1.md §3's tier table).

`WindowedWM` presents the SAME everything-is-a-process shell as an OS desktop,
Picotron-style (owner direction, 2026-07-08):

  * two modes, `mode` (docs/theme_and_shell_2026-11.md §8.1): DESKTOP mode is the
    DESKTOP root (live wallpaper + the ONE full-width OS bar) beneath the
    process windows; CONSOLE mode is the fullscreen tier's presentation over
    the home, the desk's windows parked outside the back-stack until the
    home's X brings them back;
  * every process pushed above it (the home window / Editor / Settings / update /
    a running cart) is a floating WINDOW: a WM-drawn TITLE STRIP (title + minimize /
    maximize / close), a border + drop shadow, draggable by the strip (a
    full-screen one by its row, which restores it) and resizable from every
    edge and corner;
  * a window's body is PURELY the app: in windowed mode the zoned bar suppresses
    its OS widgets (ws.windowed_chrome -- see bar_layer.py), so
    an app window's own bar row is just its toolbar (the Editor's tab ladder),
    never a copied taskbar;
  * a RUNNING CART composites integer-scaled and centered in its window -- the
    game itself never draws chrome, exactly as on the fullscreen tiers, and the
    editor stays VISIBLE beneath a playtest (spec §3's canonical picture);
  * the desk's PROJECTS is the home in a window ("projects", the console
    home's design, opened on Make); a Make pick opens the Editor in a window
    of its own above it, and the Editor's X closes back to it -- one window
    per back-stack kind; the Editor opened from the console-mode home leaves
    console mode for the desk and opens there as a window too;
  * INPUT FOCUS is decoupled from the back-stack: clicking a window (or its
    taskbar chip) moves the keyboard + highlight there WITHOUT popping anything
    -- a playtest keeps ticking (it stays the stack top, the running process)
    while the editor beside it is being typed in, and its pointer feed is
    click-stripped so the background cart never eats the editor's taps. Only an
    explicit exit ends a run: the strip X, the pause menu's Quit while focused, or an
    app verb. Chips: click to focus, click the focused chip to minimize, click
    a minimized chip to restore. The keyboard's TEXT MODE follows focus: it
    is what the focused window's surface answers (runtime/shell/input_policy.py),
    so typing in one window never leaves another -- a game's -- in text mode.

  ONE cart still runs at a time -- true multi-cart execution (N games ticking
  concurrently) stays out of scope per #73 (per-cart VM state / canvases / audio
  mixing / scheduling, revisited once the P4 is proven).

It subclasses `FullscreenStackWM`, so the back-stack, the memoized stack rebuild
and the overlay gating are inherited; only presentation differs. With a single
stack entry (just the launcher) every path defers to the parent, and the WM is
only ever installed on a console with a DISTINCT big system canvas -- the S3 /
320x240 tiers never see this class (it is deliberately NOT staged into the
device build until the P4 port lands).

The one mechanism of note is the LAYOUT CONTEXT: the responsive surfaces read
their geometry from ws.layout / ws.code_layout / the per-editor layouts (#39),
all derived from ws.sys_canvas. A window's content renders at the WINDOW's size,
so the WM keeps one `_LayoutCtx` per window (captured by running ws.relayout()
with the window's buffer installed) plus the ROOT context (the real canvas), and
installs the right one around every content draw / input dispatch. The ambient
context between dispatches is always the ROOT's, so the desktop root, the
overlays and the cursor always draw full-canvas. A resize/maximize rebuilds the
window's buffer + context (apply-on-release, so the drag itself allocates
nothing -- a rubber-band outline previews the new size).

Siblings hold what is not the WM's state machine: `wm_desk.py` is the desk
root layer (wallpaper + bar + icon column, the retained-backdrop cache),
`wm_parts.py` the window record, its layout context and the layers the draw
stacks hold, and four mixins, its bases in this order:
`wm_paint.py`'s `WindowPaint` (the window buffers, the game's composite, the
windows' draw, the shown ring), `wm_chrome.py`'s `WindowChrome` (title
strips, grip, taskbar chips), `wm_overlays.py`'s `WindowOverlays` (the
popover, pause and wash overlays) and `wm_route.py`'s `WindowRoute` (the
keys and the pointer). The draw stack's choice of what a frame paints stays
here, with the window table, the modes and the window verbs.
"""

import moy_mem as _mem

from wm import FullscreenStackWM, _COVERS, _CLOCKLESS, _BANNERS
from widgets import _err_text
from desk_surface import DeskSurface
from wm_desk import _BackdropLayer
from wm_parts import (_LayoutCtx, _grow, _Win, _Parked, _WindowStackLayer, _RepeatLayer,
                      _PlayerWindowLayer, _PopoverUnderLayer, _PopoverOverLayer,
                      MODE_MARK, _SHOWN)
from wm_chrome import WindowChrome, RZ_L, RZ_R, RZ_T, RZ_B, RZ_CURSOR
from wm_overlays import WindowOverlays
from wm_paint import WindowPaint
from wm_route import WindowRoute
from moy_spine import EDITOR
from shell_layout import WIDGETS as _LAYOUT_WIDGETS
import layout_base as _layout_base
import ui_draw as _ui_draw
import wm_strip as _strip

_BAN_OUT = 40                   # how far a banner's shadow may reach past its card


# The desk's default OUTER sizes of the apps the 2026-10 look sizes to their
# content (DESIGN.md "The sizes"; the `*desktop*` targets), in glass pixels
# at chrome size 1 and font scale 1 (`_desk_size`). Every other window takes `_win_size`'s formulas.
# Settings': its two columns on a sideways desk, one on an upright one (`RowsPage.place`).
DESK_SIZES = {"files": (548, 534), "settings": (820, 650), "calc": (344, 488), "getcarts": (900, 536),
              "notes": (900, 536), "artwork": (900, 536), "myart": (900, 536),
              "storybook": (900, 536), "jukebox": (820, 490), "terminal": (720, 480),
              "handbook": (900, 536)}


def _desk_size(key, fs):
    """A DESK_SIZES window's default size at font scale `fs`, in
    system-surface pixels: grown by its chrome size, and by the text's scale
    on the glass where that is more (the font scale times the render
    scale), as larger text grows what the window holds."""
    r = _layout_base.render_scale()
    n = max(_layout_base.chrome_size(fs), fs * r)
    return (DESK_SIZES[key][0] * n // r, DESK_SIZES[key][1] * n // r)


# A dev playtest's scale where the desk holds it (D-03.4).
_DEV_SCALE = 2


class WindowedWM(WindowPaint, WindowChrome, WindowOverlays, WindowRoute,
                 FullscreenStackWM):
    """The TWO-MODE presentation of the back-stack (docs/theme_and_shell_2026-11.md
    §8.1): in DESKTOP mode the DESK (stack kind "desk") is the floor --
    wallpaper + system icons + taskbar, every process above it a floating
    window; in CONSOLE mode this tier presents FULLSCREEN exactly like the
    small tiers (the home and everything opened from it own the whole
    screen) while the desk's windows wait in `parked`. Boot lands on the
    desk; the desk's PLAY enters console mode (`enter_console`), the
    home's X leaves it (`leave_console`). A board names it as its
    `ws.windowed_wm` and `Workstation.place_tier` installs it where the desk
    fits at the font scale in force, and takes it down where it stops
    fitting; it requires a DISTINCT system canvas bigger than the 320x240
    game canvas."""

    has_desk = True
    # Every window's layout context reads each Editor part's layout
    # (`_LayoutCtx`), so a part let go would be built again by the next
    # dispatch: the parts are kept.
    KEEPS_EDITOR_PARTS = True
    # One voucher per region: the shown ring (`_shown`) speaks for a
    # window's content here, never the content's own ring.
    CONTENT_RING = False
    # `chips` (the taskbar's window chips) has a value in desktop mode only.
    LAYOUT_CATALOGUE = {"desktop": _LAYOUT_WIDGETS,
                        "console": FullscreenStackWM.LAYOUT_CATALOGUE["console"]}
    # The base's verbs the frame reads every frame, bound on the class: on
    # MicroPython a method the class lacks is looked up through the bases in
    # order, and the mixins stand before the base.
    _ensure_stack = FullscreenStackWM._ensure_stack
    overlay_sig = FullscreenStackWM.overlay_sig
    overlay_stack = FullscreenStackWM.overlay_stack
    visible_stack_rev = FullscreenStackWM.visible_stack_rev
    top_kind = FullscreenStackWM.top_kind
    top_is = FullscreenStackWM.top_is
    top_is_player = FullscreenStackWM.top_is_player

    _desk_r = None                    # desk_rect's answer
    _edge = 0                         # _frame_edge's answer...
    _edge_gen = -1                    # ...and the look it was read under

    def __init__(self, ws, stack=None):
        FullscreenStackWM.__init__(self, ws, stack)
        _strip.reset()                # (what another console's windows kept)
        if ws.bound_sys_canvas is None:
            raise ValueError("WindowedWM needs a distinct (big) system canvas")
        # THE MODE (docs/theme_and_shell_2026-11.md §8.1): "desktop" -- the desk
        # and its windows -- or "console", FullscreenStackWM's presentation
        # over the home. Every tier-sensitive branch reads it, never the stack
        # shape. Console until the boot's open_desk; the desk's PLAY enters
        # console mode and the home's X leaves it. ws.windowed_chrome follows
        # it through desk_open().
        self.mode = "console"
        self._app_src = {}            # a window-bound app's view of its canvas (_view_src), by window
        self._app_wc = {}             # app_window_content's last (rect, desk w, h, answer), by window
        self._mode_was = "console"    # mode-switch edge detector (_on_nav)
        self._keep_windows = False    # on_relayout: this relayout keeps every window (a mode switch, the status cluster)
        # The desk's window records while console mode runs: outside the
        # back-stack, so the kernel route can truncate to its root, and put
        # back by its restore op on the way out (None in desktop mode).
        self.parked = None
        self._shown_focus = None      # the focus show_desk minimised away
        self.root_canvas = ws.bound_sys_canvas
        self.root_ctx = _LayoutCtx.capture(ws)
        self._win_layer = _WindowStackLayer(self)
        self.windows = {}               # slot key -> _Win
        # Where each window stood when a relayout dropped it, by kind: (the
        # scales it was built at, `_scales`; x, y, w, h; its restore rect
        # where full screen; whether it was minimised). Its rebuild at the
        # same scales stands there again, and hidden at any (`_make_window`).
        self._places = {}
        self._stood = None            # ...and in which order, bottom -> top, and which had the focus
        self._prewarm_failed = set()  # window kinds whose prewarm draw has been reported
        # Two orders of the same slots: `_kinds` is the back-stack's above the
        # desk (the order the windows opened in, which the chips keep), and
        # `z_order` is the Z-ORDER, bottom -> top, which the focus raises
        # through: every draw and hit-test walks `z_order`.
        self._kinds = []
        self.z_order = []
        self._refused = []            # kinds refused a window, until their close takes them off the stack
        self._front = None            # the kind a goto() asked to bring forward
        self._player_under = False    # a window above the game window overlaps it
        # INPUT FOCUS -- decoupled from the back-stack (the owner call that fixed
        # "clicking anything else kills my playtest"): the stack still owns what's
        # OPEN and who TICKS (the Player ticks while it's the stack top), but the
        # keyboard and window highlight follow focus_key, which moves on click without
        # popping anything. A running game now keeps running while the editor
        # beside it is being typed in; only its X / the pause menu's Quit (when
        # focused) / an exit verb ends it. None = the desktop root has focus.
        self.focus_key = None
        self.walk = None             # an Alt+Tab walk: [the windows front first, where it is]
        # PLAY INTENT (#178): the same run() verb serves two jobs on a desktop --
        # playing a game (open it as big as fits) and PLAYTESTING the cart you are
        # editing (open it small, so the editor beside it stays readable). The
        # entry point already carries that meaning, so the caller stamps it here
        # rather than the kid choosing a scale: Editor PLAY -> "dev", everything
        # else -> "play". Read ONCE, when the player window is created; a window
        # the kid has since resized is never re-sized under them.
        self.play_intent = "play"
        self._drag = None             # (kind, grab_dx, grab_dy) while dragging
        self._rest = None             # a released drag's tuple, and the painted
        self._rest_end = 0            # frame it ends before (`_gesture`)
        self._grab = 0                # the last press was the WM's: 1 while it
                                      # is held, 2 once released; no content
                                      # has had it (_content_static)
        self._held_in = None          # the window a held press went down in
        self._behind = None           # the unfocused window a mouse hovers in
                                      # (`_hover_behind`)
        self._restored = False        # what the last cache restore covered: a
                                      # rect, None (all of it) or False (nothing)
        self._restored_f = -1         # ...and the frame it was this frame's in
        self._laid = []               # the rects of it the desk was laid in
        self._touched = []            # _draw_windows' rects of the windows it drew
        self._laid_rects = [[0, 0, 0, 0] for _ in range(4)]  # ..._laid's, kept
        self._ext_now = [0, 0, 0, 0]  # the gesture's extent this frame
        self._restored_rect = [0, 0, 0, 0]  # what `_restored` names, kept
        self._damage_one = [None]     # _damage_rects of a gesture frame, kept
        self._idle_keys = None        # the KEYS_IDLE content last handed a frame
                                      # of no input (`_keys_idle`)
        self._fill = None             # [cache, outer, inner]: a restore draw_unders
                                      # lays with the first shadow (`_fill_ok`)
        self._fill_rec = [None, [0, 0, 0, 0], [0, 0, 0, 0]]  # ..._fill's, kept
        self._fill_on = None          # (canvas, cache, ok): `_fill_ok`'s answer
        self._clock_held = [None, -1, 0]  # the desk clock: text, frame, in a row
        # The bar the desk laid whole into a frame's buffer (a render, a whole
        # restore, a repaint): the frame and its clock's text; and the clock's
        # text the cache holds.
        self._bar_laid = [-1, None]
        self._cache_clock = None
        self._foot_gen = None         # the look the windows' feet were sized under
        self._root_marks = None       # ui.marks' active before a window's install
        self._installed = None        # the window whose layouts are installed
        self._drawn = None            # ...when its content draws under them
        self._drag_armed = None       # (kind, ox, oy, wx, wy) press-in-strip origin
        self._strip_press = None      # (kind, ms) the last press on a strip: a double click's first
        self._chip = None             # the taskbar chip a held press went down on
        self._resize = None           # in flight: (kind, press x, press y, start w,
                                      # start h, rubber w, rubber h, edges (RZ_*),
                                      # start x, start y, rubber x, rubber y)
        self._ctx_switching = False   # reentrancy guard for internal _relayout runs
        self._in_draw = False         # the windows draw: a relayout waits for its end
        self._relayout_owed = False
        self.direct_root = False     # a window's content draws into the root now
        self.scale_owed = False      # ...and changed the font scale the root takes after
        # Quiet-frame fast path (#58): the stand-in stacks + the ping-pong
        # full-paint debt. After ANY full repaint the NEXT drawn frame must also
        # bring its buffer to it -- a double-buffered panel alternates physical
        # buffers, so one full paint only updates ONE of them; a partial frame on
        # the other would swap in its pre-change desktop (visible flicker between
        # old/new chrome). A still desk's debt frame copies the last painted
        # frame's buffer (`_repeat_stack`, surface model §14.6).
        # The FPS chip (sig bit 2, show_fps, default OFF) draws on the GAME canvas
        # before the window blit, so it rides the quiet path too -- mirroring the
        # full stack's [.., perf, windows] order.
        _pw = _PlayerWindowLayer(self)
        self._quiet_stack = [_pw]
        self.quiet_paint = False    # this frame paints a running game's window alone
        self._full_debt = 0
        # A debt frame of a still desk repeats the last painted frame: its
        # buffer copied, not the desk painted again (§14.6). `_painted_f` is
        # the frame the last draw_stack routed.
        self._repeat_stack = [_RepeatLayer(self)]
        self._painted_f = -2
        self._ban_was = 0                 # the banners up on the last painted frame (`cache_sig`)
        self._ban_rect = [0, 0, 0, 0]
        self._hole = None                 # ...the rect this frame copies the page round (`_banner_hole`)
        self._moved_f = -2                # the last painted frame the desk moved on
        self._repeats_n = 0
        # A quiet frame still owing a buffer the last change (a full frame
        # came before it) copies the last painted frame whole, which holds
        # this frame's picture but for the game, then draws the quiet stack
        # over it: the stacks set up with the popover's layers.
        self._lead_refused = False
        self._wash_all = False        # this frame is the riding scrim's first (draw_stack)
        # ...and a popover's ride frame, while its state is as the last
        # painted frame left it: `_pop_seq` counts the popover's changes,
        # `_pop_seq_f` is the count the last draw_stack saw, and
        # `_repeating` says this frame repeats the last one. The scrim
        # counts its own (`_wash_seq`): a card still settling under a
        # scrim that is not changes the card's rect alone (`_wash_repeats`).
        self._pop_up = False         # a popover was open at its last change (popover_changed)
        self._pop_seq = 0
        self._pop_seq_f = 0
        self._repeating = False
        self._wash_seq = 0
        self._wash_seq_f = 0
        self._wash_repeats = False
        self._pop_wash_f = -1         # the frame whose wash was a copy
        # THE POPOVER ON THE QUIET STACK (docs/theme_and_shell_2026-11.md §8.6): a
        # frame whose only change is the popover's -- it opened, a row moved,
        # it closed -- draws the popover's rect alone over the retained frame
        # and hands that rect as the frame's damage; with a playtest the
        # player window repaints between the two halves. Two snapshot slots,
        # [layer, rect, debt, captured]: the open popover's (the pixels under
        # it, taken before its first paint) and a closing one's, whose rect is
        # put back into each retained buffer (`debt` frames) -- two, because
        # a popover may open while the last one's restore is still owed.
        _pu = _PopoverUnderLayer(self)
        _po = _PopoverOverLayer(self)
        self._pop_stack = [_pu, _po]
        self._quiet_pop_stack = [_pu, _pw, _po]
        _lead = _RepeatLayer(self, lead=True)
        self._lead_quiet_stack = [_lead, _pw]
        self._lead_pop_stack = [_lead, _pu, _pw, _po]
        self._pop_slots = [[None, None, 0, False], [None, None, 0, False]]
        self._pop_cur = None          # the open popover's slot, or None
        # The system menu's scrim on a still desk rides as one more slot,
        # [layer, rect, debt, captured, up]: the pixels the wash covers,
        # taken before its first wash; while `up` each retained buffer is
        # owed the wash (`debt` frames), once down the snapshot put back.
        self._pop_wash = [None, None, 0, False, False]
        # ...and the focused window under it, which the menu taking the keys
        # shows without its focus (ui.marks): [window, its buffer as it was,
        # that buffer's _buf_stale, _lag, _marked], put back at the close.
        self._wash_win = [None, None, False, [0, 0, 0, 0, 0], False]
        # A component popover (a bar widget's card) takes the keys from the
        # focused window too: its stamp, drawn without its focus mark, owed
        # to every buffer while it opens, and with it again once it closes
        # (`_pop_marks`); `_mark_kept`: the wash slot above holds its buffer
        # as the popover found it.
        self._mark_owed = 0
        self._mark_kept = False
        # ...and with no window focused, the desk's column, which holds the
        # mark (`_pop_marks`, `_BackdropLayer.mark_again`).
        self._desk_mark_owed = 0
        # The bar's status icons, one marked open while the control center or
        # the Wi-Fi panel hangs from it (`BarLayer.tile_on` 8 and up): owed to
        # every buffer as they now draw when the mark comes, goes or moves
        # (`_pop_icons`), and the tile the buffers took last.
        self._icon_owed = 0
        self._icon_tile = 0
        # The pause menu's card over its riding scrim: the frames still owed
        # its paint, and the rect its paints have covered since it opened.
        self._pause_owed = 0
        self._pause_span = [0, 0, 0, 0]
        self._pop_game_next = False   # this frame's popover stack composites the game
        self._pop_over_game = False   # ...and does it overlap the playtest's window
        # Its face, copied once painted while it overlaps a playtest: the
        # quiet frames put it back over the game instead of painting it.
        self._pop_face = None
        self._pop_face_ok = False
        # The idle frame's scrim snapshot found no room (`prealloc`): it is
        # not asked for again until the WM gives a layer back.
        self._prealloc_refused = False
        # Retained desktop-backdrop cache (#58 drag perf): during a DRAG/RESIZE the
        # wallpaper + OS bar are invariant, so the first such frame captures
        # their composite and every later one blits it (see _BackdropLayer). Its
        # own full-screen off-screen buffer, allocated lazily on the first drag and
        # dropped on relayout (the size can change with the font scale).
        self._backdrop_layer = _BackdropLayer(self)
        self._backdrop = None
        self.surface = DeskSurface(self)    # a moving wallpaper, laid where the desk shows
        self._backdrop_valid = False
        self._paint_epoch = 0             # moy_mem.epoch() as the desk last painted
        # The caches the WM holds from the ledger's drops (`hold_caches`):
        # the backdrop through a drag or a resize, the overlays' snapshots
        # while a popover or the scrim rides.
        self._holding = [None] * 6
        self._desk_tile = 0               # the system button's state the cache holds
        self._tile_shown = 0              # ...and the one the buffers last took
        self.backdrop_disabled = False   # A/B measurement knob (P4 remote `cache`)
        self._backdrop_unsupported = False  # the root canvas can't snapshot pixels
                                            # (the web CommandCanvas, #113): stop
                                            # re-trying the capture every drag frame
                                            # (each retry minted+leaked a layer)
        self._content_gesture = False     # a finger is dragging inside a window's
                                          # CONTENT (a list scroll, not the window
                                          # itself). The desk can't change under it,
                                          # so _BackdropLayer serves the cache --
                                          # see its draw() note.
        self._desk_sig = None             # #155: the desk cache is keyed on this
        self._desk_streak = 0             # consecutive content-gesture frames that
                                          # stamped the cached desk; at 2 BOTH
                                          # ping-pong buffers hold it and the
                                          # restore can be skipped outright.
        self._desk_painted = True         # did the backdrop paint THIS frame? (it
                                          # wipes the buffer, so every window above
                                          # must then repaint -- see
                                          # _lowest_dirty_window)
        self._desk_win_sig = None         # shape sig as the DESK pass last saw it
                                          # (its own holder: it advances a pass
                                          # earlier in the frame than _win_sig)
        self._keys_fit = None             # (window, its rect) the on-screen keyboard moved
        self._win_sig = None              # window-shape signature; a change voids
                                          # every retained window stamp
        self._shape_keys = [None]         # _shape_sig's values, compared in place
        self._shape_gen = 0               # moves with the shape, focus included
        self._place_gen = 0               # moves with the windows' order and places
        self._scrim_was = False           # a modal's scrim was up last frame
        self._screen_keys = [None]        # what `screen_moved` last saw, compared in place
        # A window standing in the screen of the one that opened it
        # (`hand_screen`): (its kind, its record, the opener's kind, the
        # opener's reopen), or None.
        self._handed = None
        self._sig_stable = False          # ...was it unchanged THIS frame?
        # Chrome freeze (#155): a window strip/border is disjoint from every
        # content stamp, so a quiet frame can leave it alone once every
        # retained buffer holds it. The taskbar chips are laid only where
        # they moved (`_draw_taskbar_chips`).
        self.chrome_quiet = False
        self._chip_sig = None
        self._chip_streak = 0
        self._chip_dirty = [0, 0, 0, 0]   # what the chips moved, x0 y0 x1 y1 (`chips_gen`)
        self._chip_memo = None            # chip_rects' inputs and answer
        self._cell_memo = None            # _chips_cell's packing and answer
        self._chip_keys = []              # chips_gen's values, compared in place
        self._wins_keys = []              # chip_model's values, compared in place
        self._wins_rows = []              # chip_model's answer, kept while they stand
        self._chip_gen = 0
        self._chrome_count = 0            # the windows' `_chrome_gen`s are drawn from it
        self._desk_count = 0              # ...and the desk layer's `_desk_sig`s
        # Dirty-union gesture restore (#58 "smooth like a real OS"): during a
        # drag/resize only the moving window's recent footprint needs the backdrop
        # re-stamped -- a full-screen 1.2MB restore per frame is the drag path's
        # dominant cost on the P4 (PSRAM-bandwidth-bound, no accelerator helps a
        # 1:1 copy). _gesture_hist holds the last retained_n() frames' damage
        # extents (a back buffer on an N-buffer root is N frames stale; a
        # single-buffer host needs one -- the floored N covers all). Seeded
        # with the window's extent at gesture START (every physical buffer
        # holds its pre-gesture stamp).
        self._gesture_hist = []
        self.union_disabled = False      # A/B measurement knob (P4 remote `union`)
        # DAMAGE (the rotated-compositor lever, Guition P4 2026-09-08): on a
        # painted frame the WM can DESCRIBE -- a gesture's union, the windows
        # whose pixels it changed -- it hands those root rects to a canvas
        # that asks for them (`note_damage`; only the rotated DSI compositor
        # has one), and the compositor presents the rects instead of the whole
        # frame. The backdrop layer opens the description (None = it painted
        # the desk live, undescribable), each window's draw marks itself
        # touched when its pixels changed, and _hand_damage closes it once
        # per frame. Same trust as the backdrop restore places in its union.
        self._damage_rects = None
        self._win_touched = False
        self._chrome_drew = False     # this window's chrome painted (_cast_onto)
        # THE SHOWN RING (docs/surface_model_v1.md §14.3): what each physical
        # buffer of the root holds of the focused window's content. One entry
        # a painted frame, [frame, win, known, x0, y0, x1, y1): `win` when the
        # frame left that buffer's content rect holding the window's page
        # and nothing over it (None when it could not say), and the part of
        # the page that frame changed (known 0: unknown). A buffer N frames
        # back then holds the page but for what the N-1 frames since changed.
        # Then where the page lay, [cx, cy, cw, ch, look_gen), and whether
        # the frame changed nothing on the glass outside it (`_alone_f`):
        # the debt a buffer owes is then the rows those frames changed.
        self._shown = [[-1, None, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
                       for _i in range(_SHOWN + 1)]
        self._outside_f = -1          # the frame that drew outside the focused window's page
        self._rows = [0, 0, 0]        # the debt's rows [y0, y1, whole]
        self._refills = 0             # window buffers refilled from the glass
        self._debt_px = 0             # pixels the debt frames copied
        self._own = [0, 0, 0, 0, 0]   # this frame's change, [x0, y0, x1, y1, known]
        self._u = [0, 0, 0, 0]        # a target's lag behind the page
        self._sc = [0, 0, 0, 0]       # scratch for the next frame's chain
        self._part = [0, 0, 0, 0, 0]  # [x0, y0, x1, y1, set]: the root rect the
                                      # window changed, where narrower than it
        self._under_hit = False       # a window under the top one drew into it
        self._below = [0, 0, 0, 0]    # [x0, y0, x1, y1): what the windows this
                                      # frame drew under the one drawing next reach
        self._settle_f = -1           # the frame a settle asked for

    # -- layout-context plumbing ----------------------------------------------

    def on_relayout(self):
        """Hook called by ws.relayout() (a font-scale change / future resize,
        or a mode switch). Re-anchors the relayout to the ROOT canvas if it ran
        while a window context was ambient and recaptures the root context. A
        mode switch, and the status cluster laying out other icons
        (`status_relayout`), stop there: they relayout the bars and the root
        context and never drop a window. Anything else drops every window so it rebuilds
        at the new scale on the next frame, and releases the parked stamps,
        which re-render at it on the way back to the desk. A window rebuilt
        at the same scale stands where it stood (`_places`, by its key): a
        theme switch moves no window. One full screen stays so at any scale."""
        if self._ctx_switching:
            return                    # an internal (window-building) relayout
        if self._in_draw:
            self._relayout_owed = True    # after the windows' draw (the layer's)
            return
        ws = self.ws
        if ws.bound_sys_canvas is not self.root_canvas:
            self._ctx_switching = True
            ws.bound_sys_canvas = self.root_canvas
            ws.relayout()
            self._ctx_switching = False
        self.root_ctx = _LayoutCtx.capture(ws)
        self._pop_reset()             # a relayout repaints what a popover covered
        if self._keep_windows or self.ws.glass_moving:
            # A glass resize keeps the windows (`fit_glass` clamps them).
            # The desk's cache stays good: its signature carries the layout's
            # content rect, so a switch that moves the desk's bars renders it
            # again, and leave_console restarts its streak.
            self.content_gen += 1
            return
        if self.parked is not None:
            for win in self.parked.wins.values():
                self._drop_win(win)
        if self.windows:
            # (a second relayout before the rebuild finds none, and keeps
            # what the first kept)
            self._places = {}
            for key, win in self.windows.items():
                self._places[key] = (win.scales, win.x, win.y, win.w, win.h, win.saved,
                                     win.lent, win.minimized)
            self._stood = (self.z_order, self.focus_key)
        self._drop_wins()
        self._kinds = []
        self.z_order = []
        self.focus_key = None
        self.content_gen += 1
        # The drag cache stays minted (a mode switch does not change the root's
        # size; _ensure_backdrop re-makes it if one ever does) -- re-minting
        # it here cost a 2MB layer per PLAY/CHANGE round. Its pixels are stale.
        self._backdrop_valid = False

    def status_relayout(self):
        """The bar's status cluster lays out other icons (`Workstation.status_shown`
        moved: a Wi-Fi glyph or a battery came or went): the bars resolve again
        and the shell relayouts around them with every window kept where it
        stands, as at a mode switch. A Wi-Fi link coming or going rebuilds no
        window."""
        self._keep_windows = True
        try:
            self.ws.look.apply_layout()
        finally:
            self._keep_windows = False

    def on_app_registered(self, app):
        """Extend the root layout snapshot for an app registered after the
        WindowedWM was installed. Built-ins register before installation, but
        the public seam explicitly permits later shell registrations."""
        layout = getattr(app, "layout", None)
        if layout is not None:
            self.root_ctx.app_layouts[app.id] = layout

    def install_window(self, ctx, win=None, draws=True, canvas=None):
        # The focus mark draws only in the focused window (ui.marks), and in
        # none while a popover or the delete confirm above the windows holds
        # the keys: one a screen. `draws`: the window's buffer is drawn
        # under it, so it holds the mark as set (`_marked`); input handled
        # in its context leaves the buffer as it is. `canvas`: what its
        # content draws on in place of that buffer (`_direct_render`).
        # The root context takes back the marks it had before the windows
        # drew -- off while the console holds them under a menu -- so what
        # the root draws after them marks only where it may.
        self._installed = win
        drawn = self._drawn
        if drawn is not None:
            # what the content's frames drew while it was installed: a frame
            # begun says whether its surface dims under a modal, so its
            # frame's body dims with it (`_win_chrome`); none begun, as it was
            self._drawn = None
            got = _ui_draw.dims(True)
            if got & _ui_draw.DIMS_BEGUN:
                drawn.dimmed = bool(got & _ui_draw.DIMS_DIMMED)
        if win is not None and draws:
            self._drawn = win
            _ui_draw.dims(True)
        if win is None:
            ctx.install(self.ws)
            if self._root_marks is not None:
                _ui_draw.marks(self._root_marks)
                self._root_marks = None
        else:
            if self._root_marks is None:
                self._root_marks = _ui_draw.marks()[0]
            cx, cy, _cw, _ch = win.content_rect()
            ctx.install(self.ws, (cx, cy), canvas)
            word = self._mark_word(win)
            if draws:
                win._marked = word and _ui_draw.input_kind() != "touch"
            _ui_draw.marks(word)

    def _mark_word(self, win):
        """The shell's word on `win`'s focus mark (ui.marks): the focused
        window's, while no menu or confirm holds the keys (one a screen)."""
        return (self.windows.get(self.focus_key) is win
                and not self.popover_takes_keys()
                and not self.ws.confirm.open
                and not self.ws.play_sheet.open)

    def _marks_for(self, win):
        """Whether `win`'s content shows its focus mark now: the shell's
        word, under an input that shows focus (none does under touch)."""
        return self._mark_word(win) and _ui_draw.input_kind() != "touch"

    def _make_ctx(self, buf, foot=0):
        """Build the layout set for a window buffer: run the console's own
        _relayout with the buffer installed (so every responsive surface derives
        its geometry from the WINDOW size, and its bottom inset from the
        window's `inner_foot`), capture it, then restore the root."""
        ws = self.ws
        self._ctx_switching = True
        ws.bound_sys_canvas = buf
        _layout_base.in_window(True, foot)    # a window's layouts take its band
        try:
            ws.relayout()
        finally:
            _layout_base.in_window(False)
        ctx = _LayoutCtx.capture(ws)
        self.root_ctx.install(ws)
        self._ctx_switching = False
        return ctx

    # -- window records --------------------------------------------------------

    def _fs(self):
        return self.ws.look.effective_font_scale()

    def _scales(self):
        """(font scale, chrome scale) a window built now is laid out at."""
        look = self.ws.look
        return (look.effective_font_scale(), look.effective_chrome_scale())

    def desk_rect(self):
        """The desk's content rect, (x, y, w, h) on the root canvas: the glass
        less the OS bar. Windows size, cascade, maximise and move inside it and
        never overlap the bar (the taskbar row is OS-owned, chips included).
        The same tuple while the layout's rect stands."""
        lay = self.root_ctx.layout
        r = self._desk_r
        if r is None or r[0] != lay.cx or r[1] != lay.cy or r[2] != lay.cw or r[3] != lay.ch:
            r = self._desk_r = (lay.cx, lay.cy, lay.cw, lay.ch)
        return r

    def _work_rect(self, fs):
        """The desk rect right of its icon column, 8 pixels clear at the font
        scale: where a new window opens, as macOS and GNOME open one in the
        free work area, never over the launchers."""
        dx, dy, dw, dh = self.desk_rect()
        right = dx
        for _key, box, band, _label, _cart in self._backdrop_layer._icon_rects():
            right = max(right, box[0] + box[2], band[0] + band[2])
        if right > dx:
            right = min(dx + dw, right + 8 * fs)
        return (right, dy, dx + dw - right, dh)

    def desk_open(self):
        return self.mode == "desktop"

    def desk_focus(self):
        """The key of the desk's tile the keys are on ("play", "projects",
        an app's), None where the desk does not hold the focus."""
        return self._backdrop_layer.focused()

    def on_nav(self):
        FullscreenStackWM.on_nav(self)
        p = self.parked
        if p is not None:
            # A parked kind re-opened fullscreen is the one process: its
            # window shows what that process holds now when the desk returns.
            top = self.stack.top()
            if top in p.wins:
                p.stale[top] = True
        if self.mode != self._mode_was:
            # MODE SWITCH: windowed_chrome just changed, and every app layout
            # bakes it into its content rect at construction. Rebuild all layouts +
            # recapture the root ctx NOW, so the visible mode is never
            # presented through the other mode's chrome (repro without this: a
            # font-scale change on the desk would strip console mode's
            # fullscreen app bars). on_relayout keeps every window record.
            self._mode_was = self.mode
            self._keep_windows = True
            try:
                # The catalogue is the mode's: bars that move relayout there.
                if not self.ws.look.apply_layout():
                    self.ws.relayout()
            finally:
                self._keep_windows = False
            self.ws.bar_layer.invalidate()      # the home's X follows the floor

    # -- the two modes (docs/theme_and_shell_2026-11.md §8.1) ----------------------

    def floor(self):
        """Console mode's home has the desk beneath it (the X shows there)
        where the desk may come back (`desk_beneath`), and is the floor where
        it may not; desktop mode's floor is the desk itself."""
        if self.mode != "console":
            return 2
        return 0 if self.desk_beneath() else 1

    def desk_beneath(self):
        """Whether the desk may come back from console mode: not on a
        zoomed glass (the browser page's) without the desk's room, which
        holds console mode with the home as its floor, as on a handheld."""
        ws = self.ws
        return ws.look.zoom is None or ws.desk_fits()

    def root_kind(self):
        return "launcher" if self.mode == "console" else "desk"

    def is_parked(self, kind):
        p = self.parked
        return p is not None and kind in p.kinds

    def enter_console(self):
        """The desk's PLAY: end a running playtest as its window's X would,
        move the window records -- rect, focus, the retained stamp -- off the
        stack into `parked`, truncate the route to its root (the home) and
        present it fullscreen. The processes behind the records keep running:
        a kind has one process, and re-opening it here shows that process."""
        if self.mode == "console":
            return
        ws = self.ws
        if self.stack.has("desktop"):
            ws.spine.exit_to_caller()
        self.sync_windows()
        st = self.stack.kinds()
        at = self.stack.index("desk")
        self.parked = _Parked(st[at + 1:] if at >= 0 else [], self.z_order,
                               self.windows, self.focus_key)
        for g in self.parked.order:
            buf = self.parked.wins[g].buf
            if buf is not None:
                buf.keep(_mem.STAMP)     # a stamp the ledger may drop, oldest first
        self.windows = {}
        self._kinds = []
        self.z_order = []
        self.focus_key = None
        self._drag = self._drag_armed = self._resize = None
        self._rest = None
        self._grab = 0
        self._held_in = None
        self._behind = None
        self._content_gesture = False
        self._gesture_hist = []
        self.mode = "console"
        self.stack.goto("launcher")
        self.on_nav()
        ws.mark_dirty()

    def drop_windows(self):
        """Release every window's buffer, a parked one's too, and the drag
        backdrop: this tier is going (`Workstation.place_tier`)."""
        p = self.parked
        if p is not None:
            for win in p.wins.values():
                self._drop_win(win)
            self.parked = None
        self._drop_wins()
        self.drop_backdrop()

    def leave_console(self, game=False):
        """The home's X: put the parked kinds back above the desk with the
        route's restore op (no process re-opens) and the window records with
        them. A record whose stamp was released re-renders once, the path a
        resize takes; one whose kind was re-opened in console mode re-renders
        once to show what that process holds now. The Editor's project is the
        workspace, and a run in console mode swaps it: a parked Editor whose
        project went that way does not come back. `game`: the pause card's
        Play in a window, the game on the home going on above them, its
        window made as a desk play's."""
        if self.mode != "console":
            return
        if not self.desk_beneath():
            return
        ws = self.ws
        if self.stack.depth() > 1 and not game:
            ws.home.go_home()                  # what stood on the home leaves first
        p = self.parked or _Parked([], [], {}, None)
        self.parked = None
        kinds = list(p.kinds)
        if ("menu" in kinds and not ws.text.editing_theme
                and ws.editor_app.project is not ws.run.project):
            kinds.remove("menu")
            win = p.wins.pop("menu", None)
            if win is not None:
                if "menu" in p.order:
                    p.order.remove("menu")
                self._drop_win(win)
                if p.focus == "menu":
                    p.focus = p.order[-1] if p.order else None
        self.stack.restore(["desk"] + kinds + (["desktop"] if game else []))
        self.windows = p.wins
        self._kinds = kinds
        self.z_order = p.order
        self.focus_key = p.focus
        self.mode = "desktop"
        self.on_nav()
        self.sync_windows()
        for g in self.z_order:
            win = self.windows[g]
            win._stamp_streak = 0
            if win.buf is not None and not win.buf.keep(-1):
                self._drop_win(win)      # its stamp was dropped while parked
            if win.kind == "desktop":
                continue
            if win.buf is None:
                self._build_content(win)
                self.prewarm(win)
            elif p.stale.get(g):
                self.prewarm(win)
        self._win_sig = None
        self._desk_streak = 0             # every buffer holds the home
        ws.frame_state.dirty = MODE_MARK

    def show_desk(self):
        """The HOME key in desktop mode (owner, 2026-10-13), Win+D's shape:
        minimise every window to its chip, kept with its stamp; when every
        window already is, restore them and the focus they had. A running
        game's window stays up: the desk is shown beside the game, never by
        holding it. An app's own that covers the glass goes as any window
        (`_covers`), or nothing of the desk would show. The Editor's playtest is part of the Editor
        (`playtest`): it waits, held, with the Editor (`_undock_orphans`)."""
        play = self.playtest()
        wins = [self.windows[g] for g in self.z_order
                if self.windows[g].kind != "desktop" or self._covers(g)]
        if not wins:
            return
        if all(w.minimized for w in wins):
            for w in wins:
                w.minimized = False
            focus = self._shown_focus
            self.move_focus(focus if focus in self.windows else self.z_order[-1])
            return
        self._shown_focus = self.focus_key
        for w in wins:
            w.minimized = True
        if self.focus_key is not None and self.windows[self.focus_key].minimized \
                or self.focus_key == "desktop" and play is not None:
            run = self.windows.get("desktop")
            self.move_focus("desktop" if run is not None and not run.minimized
                            and play is None else None)

    def _covers(self, key):
        """Whether run window `key` is an app's at full screen, up or
        minimised so."""
        p = self.ws.procs.by_key.get(key)
        app = p.app if p is not None else (self.ws.cart or {}).get("type") == "app"
        return app and self.windows[key].saved is not None

    def hold_caches(self):
        """The ledger's holds on the WM's caches (moy_mem.h, THE CACHES), set
        to what reads them now: the drag backdrop through a drag or a
        resize, the overlays' snapshots while a popover or the scrim rides.
        Asked each frame and when a snapshot is made; allocates nothing."""
        g = self._drag is not None or self._resize is not None
        live = self._pop_live()
        self._hold_at(0, self._backdrop if g else None)
        self._hold_at(1, self._pop_slots[0][0] if live else None)
        self._hold_at(2, self._pop_slots[1][0] if live else None)
        self._hold_at(3, self._pop_face if live else None)
        self._hold_at(4, self._pop_wash[0] if live else None)
        self._hold_at(5, self._wash_win[1] if live else None)

    def _hold_at(self, i, lay):
        h = self._holding
        was = h[i]
        if was is lay:
            return
        if was is not None:
            was.unhold()
        if lay is not None:
            lay.hold()
        h[i] = lay

    def caches_moved(self):
        """The ledger dropped a cache (moy_mem.epoch): the home's captures
        are not trusted again, a dropped backdrop or snapshot is forgotten
        with what it held, and every buffer is laid whole."""
        FullscreenStackWM.caches_moved(self)
        bd = self._backdrop
        if bd is not None and not bd.live:
            self._backdrop = None
            self._backdrop_valid = False
        for lay in (self._pop_slots[0][0], self._pop_slots[1][0], self._pop_face,
                    self._pop_wash[0], self._wash_win[1]):
            if lay is not None and not lay.live:
                self._pop_reset()
                break
        self._desk_whole()

    def _slots(self):
        """The back-stack's kinds ABOVE THE DESK, one window each, bottom ->
        top. In console mode there are NO windows, ever: the desk's records
        are parked and every kind presents fullscreen."""
        if self.mode == "console":
            return []
        base = self.stack.index("desk") + 1
        if not base:
            return []
        st = self.stack.kinds()
        return st[base:]

    def _slots_same(self):
        """Whether `_slots()` would answer `self._kinds`, asked of the stack
        kind by kind: a kind sits once in a back-stack, so the depth and
        each kind's index settle it with no list made, as every routed
        pointer frame asks."""
        kinds = self._kinds
        if self.mode == "console":
            return not kinds
        st = self.stack
        i = st.index("desk") + 1
        if not i:
            return not kinds
        if st.depth() != i + len(kinds):
            return False
        for k in kinds:
            if st.index(k) != i:
                return False
            i += 1
        return True

    def window_kinds(self):
        """The kinds open as windows on the desk, bottom -> top (none in
        console mode)."""
        return self._slots()

    def sync_windows(self):
        """Mirror the back-stack into window records: drop windows whose kind
        was popped, create records (buffer + layout context + cascade
        position) for newly-pushed ones."""
        keys = self._kinds if self._slots_same() else self._slots()
        if self._refused:
            # a refused kind is forgotten once its close took it off the stack
            gone = []
            for g in self._refused:
                if g not in keys:
                    gone.append(g)
            for g in gone:
                self._refused.remove(g)
        front, self._front = self._front, None
        if keys != self._kinds:
            alive = set(keys)
            old = self.focus_key
            stood, self._stood = self._stood, None      # a relayout dropped them all
            if stood is not None:
                old = stood[1]
            for g in list(self.windows):
                if g not in alive:
                    self._drop_win(self.windows.pop(g))
                    # the answers kept for its app's view go with it: each
                    # was made in the run, wherever the gc heap then stood
                    self._app_wc.pop(g, None)
                    self._app_src.pop(g, None)
                    self.ws.procs.dropped(g)    # a running set's game ends with it
            # The z-order keeps its windows where they were; a new one opens
            # on top. The gone ones leave it before a new window is made,
            # whose first draw walks it.
            # A loop, not a comprehension: one would close over `alive`,
            # and a closed-over local is a cell made at every call.
            order = []
            for g in self.z_order:
                if g in alive:
                    order.append(g)
            self.z_order = order
            pushed = keys[-1] if keys and keys[-1] not in self.windows else None
            if stood is not None and pushed in stood[0]:
                pushed = None
            lead = front if front in alive else pushed if pushed is not None else old
            refused = None
            for depth, g in enumerate(keys):
                if g not in self.windows:
                    win = self._make_or_refuse(g, depth, g != lead)
                    if win is None:
                        refused = [g] if refused is None else refused + [g]
                    else:
                        self.windows[g] = win
                        if g not in order:
                            order.append(g)         # what the next one opens over
            if refused is not None:
                kept = []
                for g in keys:
                    if g not in refused:
                        kept.append(g)
                keys = kept
                alive = set(keys)
                if pushed in refused:
                    pushed = None
            order = list(order)
            if stood is not None:
                order = []
                for g in stood[0]:
                    if g in self.windows:
                        order.append(g)
            for g in keys:
                if g not in order:
                    order.append(g)
            if ("desktop" in self._kinds) != ("desktop" in alive):
                # the Editor's Play reads Stop while a playtest runs (D-23)
                bar = getattr(self.ws, "bar_layer", None)
                if bar is not None:
                    bar.invalidate()
            self._kinds = keys
            self.z_order = order
            # The focus after a stack change: the kind a navigation brought
            # forward (a spawn, or a return to a window below), else a window
            # just opened; a close leaves it where it was, or on the window
            # now in front. Click moves it after that.
            if front in alive:
                new = front
            elif pushed is not None:
                new = pushed
            elif old in alive or stood is not None and old is None:
                new = old
            else:
                new = order[-1] if order else None
            self.focus_key = new
            self._raise(new)
        elif front is not None and front in self.windows and self.mode == "desktop":
            self.bring_to_front(front)

    def set_play_intent(self, intent):
        """Record WHY the next cart run is starting -- "dev" (a playtest launched
        from the Editor) or "play" (the desk/home). Only the player window's
        DEFAULT size reads it; see _win_size."""
        self.play_intent = intent if intent == "dev" else "play"
        win = self.windows.get("desktop")
        if win is not None:
            win.own = False               # a new run is its caller's again

    def _win_size(self, key, full, fs):
        """Default window OUTER size per window slot: on a desk, the apps the
        2026-10 look sizes to their content take that size (`DESK_SIZES`)."""
        th = _layout_base.metric("title", fs)
        if _layout_base.metric_class() == _layout_base.DESK and key in DESK_SIZES:
            return _desk_size(key, fs)
        if key == "desktop" and self.ws.run.app_window_canvas:
            # a window-bound app cart (Notes): its designed size, by the
            # last part of its id (its original's, for the user's copy of
            # a shipped app: `Home.original_id`), else the default panel below
            cid = self.ws.home.original_id(self.ws.cart)
            key = cid[cid.rfind(".") + 1:] or key
            if _layout_base.metric_class() == _layout_base.DESK and key in DESK_SIZES:
                return _desk_size(key, fs)
            key = "app"
        if key == "desktop":
            # A dev playtest (#178) opens at 2x where the desk holds it, else
            # at native size (the owner's D-03.4, 2026-10-19): the game is the
            # point of the window. A desk play takes the largest whole scale
            # that fits. The frame fits the game exactly: its border, its
            # title strip, and the rows its rounded bottom corners take (the
            # foot) under the game and at each side of it (`_win_edge`), which
            # the content rect leaves out.
            foot = (_ui_draw.frame_geom(full.w, full.h, th)[1]
                    if _ui_draw.depth()[12] else 0)
            e = max(foot, self._frame_edge())
            # while the touch pad shows, a band at each side of the game
            # holds it (touch_pad.py)
            tp = self.ws.tpad
            pad = 2 * tp.band_w() if tp.on else 0
            fit = max(1, min((full.w - 24 - 2 * e - pad) // self.ws.run.canvas.w,
                             (self.desk_rect()[3] - 24 - th - e)
                             // self.ws.run.canvas.h))
            s = min(fit, _DEV_SCALE) if self.play_intent == "dev" else fit
            return (self.ws.run.canvas.w * s + 2 + 2 * e + pad,
                    self.ws.run.canvas.h * s + 2 + th + e)
        if key in ("menu", "projects"):
            return (full.w - full.w // 8, full.h - full.h // 10)
        if key == "artwork":
            return (full.w - full.w // 8, full.h - full.h // 10)
        if key == "update":
            return (full.w // 2, full.h // 2 + 20 * fs)
        # Settings + default: a compact floating panel (the Picotron proportion),
        # never a near-fullscreen sheet.
        return (max(340 * fs, full.w * 2 // 5), max(300 * fs, full.h * 3 // 5))

    def _open_size(self, key, fs):
        """(w, h) a window of slot `key` opens at: its default size, clamped
        so the whole window, grip included, fits the desk beside the OS bar
        (a default can exceed a small desktop, e.g. the fs-scaled Settings
        minimum at font 2x on 600px). A desk held upright gives a window too
        wide for it the height that keeps its area."""
        w, h = self._win_size(key, self.root_canvas, fs)
        _dx, _dy, dw, dh = self.desk_rect()
        if w > dw - 4 * fs and dh > dw and (key != "desktop" or self.ws.run.app_window_canvas):
            h = h * w // (dw - 4 * fs)
        return min(w, dw - 4 * fs), min(h, dh - 8 * fs)

    def _make_or_refuse(self, kind, depth, warm=True):
        """A window for `kind`, or None where its content buffer finds no
        memory even with the WM's caches given back and a collection
        (`_mint`): the window is refused, its kind closed at the frame's end
        and the person told, once, so a full PSRAM never fails every frame
        after it. `warm`: `_make_window`'s."""
        if kind in self._refused:
            return None
        try:
            # (a running set's window shows the player whatever its key: `rekey`)
            run = kind in self.ws.procs.by_key
            return self._make_window(kind, "desktop" if run else kind, depth, warm)
        except MemoryError as exc:
            print("Moybyte window refused:", kind, _err_text(exc))
        self._refused.append(kind)
        ws = self.ws
        ws.defer(lambda: self.close_window_kind(kind))
        ws.notices.notice("Not enough memory", "Close a window, then try again", "warn")
        return None

    def _make_window(self, key, kind, depth, warm=True):
        """A window record for `kind` with its content buffer. `warm`: its
        content drawn into the buffer now (`prewarm`), so a window opened
        BEHIND another (the home window when it and the Editor spawn in one
        navigation) shows its app, not a blank buffer. The window the stack
        change focuses is made cold: the frame draws it live, its buffer
        stale until then, and a reader before that draws it (`_fresh`)."""
        fs = self._fs()
        w, h = self._open_size(key, fs)
        title_h = _layout_base.metric("title", fs)
        scales = self._scales()
        place = self._places.pop(key, None)
        proc = self.ws.procs.by_key.get(key)
        if place is not None and place[0] == scales:
            win = _Win(kind, place[1], place[2], place[3], place[4], title_h)
            win.scales = scales
            win.proc = proc
            if place[5] is not None:
                win.saved = place[5]
                win.lent = place[6]
                self._set_full(win)
            self._build_content(win)
            win.minimized = place[7]
            if warm:
                self.prewarm(win)
            return win
        if key == "desktop" and self.play_intent == "dev":
            x, y = self._dev_place(w, h, fs)
        else:
            x, y, w, h = self._cascade(kind, w, h, title_h, depth, fs)
        x, y = self._clear_of_subject(x, y, w, h, fs)
        win = _Win(kind, x, y, w, h, title_h)
        win.minimized = place is not None and place[7]
        win.scales = scales
        win.proc = proc
        if self._opens_full(kind) if place is None else place[5] is not None:
            win.saved = (x, y, w, h)
            win.lent = self._lends(key) if place is None else place[6]
            self._set_full(win)
        self._build_content(win)
        if warm:
            self.prewarm(win)
        return win

    def _cascade(self, kind, w, h, title_h, depth, fs):
        """(x, y, w, h) a window of outer size (w, h) opens at, stack depth
        `depth`: the WHOLE window on the desk. Centred in the work area right
        of the icon column, or as far right as the desk allows where it is
        wider than that area (over the icons); each deeper window steps
        down-right, so the strip of the one under it stays in sight. A step
        that would carry it past the desk's right or bottom edge shrinks it
        to the room left, never under its minimum (`_min_size`); a minimum
        that still does not fit moves it back onto the desk."""
        dx, dy, dw, dh = self.desk_rect()
        wx, _wy, ww, _wh = self._work_rect(fs)
        if w > ww:
            wx, ww = max(dx, dx + dw - w), w
        x = wx + (ww - w) // 2 + depth * 12 * fs
        y = dy + (dh - h) * 2 // 5 + depth * 10 * fs
        mw, mh = self._min_for(kind, title_h, dw, dh)
        right, bottom = dx + dw, dy + dh
        if x + w > right:
            w = max(mw, right - x)
            x = max(dx, min(x, right - w))
        if y + h > bottom:
            h = max(mh, bottom - y)
            y = max(dy, min(y, bottom - h))
        return x, y, w, h

    def _dev_place(self, w, h, fs):
        """Where a dev playtest of outer size (w, h) opens (D-03.4): at 2x,
        centred over the Editor's window (the desk's middle with none); at
        native size, at the Editor's top right, clear of the symbol keys
        along its foot. Clamped to the desk."""
        dx, dy, dw, dh = self.desk_rect()
        ed = self.windows.get("menu")
        native = w < 2 * self.ws.run.canvas.w
        if ed is None or getattr(ed, "minimized", False):
            ex, ey, ew, eh = dx, dy, dw, dh
        else:
            ex, ey, ew, eh = ed.x, ed.y, ed.w, ed.h
        if native:
            x = ex + ew - w - 8 * fs
            y = ey + (ed.title_h if ed is not None else 0) + 8 * fs
        else:
            x = ex + (ew - w) // 2
            y = ey + (eh - h) // 2
        x = max(dx, min(x, dx + dw - w))
        y = max(dy, min(y, dy + dh - h))
        return x, y

    def _clear_of_subject(self, x, y, w, h, fs):
        """A new window's place kept clear of the wallpaper's subject
        (`Wallpaper.subject`, docs/theme_and_shell_2026-11.md §3.9): where the
        window at (x, y) would cover it, the nearest place beside, above or
        under it, 8 pixels clear at the font scale, that holds the whole
        window in the work area (`_work_rect`, clear of the icon column);
        where none does, (x, y) as it was."""
        s = getattr(getattr(self.ws, "wallpaper", None), "subject", None)
        if s is None:
            return x, y
        sx, sy, sw, sh = s
        m = 8 * fs
        if x + w <= sx - m or x >= sx + sw + m or y + h <= sy - m \
                or y >= sy + sh + m:
            return x, y
        dx, dy, dw, dh = self.desk_rect()
        dw -= self._work_rect(fs)[0] - dx
        dx = self._work_rect(fs)[0]
        best = None
        for cx, cy in ((sx - m - w, y), (sx + sw + m, y),
                       (x, sy - m - h), (x, sy + sh + m)):
            if cx < dx or cy < dy or cx + w > dx + dw or cy + h > dy + dh:
                continue
            d = abs(cx - x) + abs(cy - y)
            if best is None or d < best[0]:
                best = (d, cx, cy)
        return (x, y) if best is None else (best[1], best[2])

    def prewarm(self, win):
        """One-shot render of an app window's content into its buffer (defensive:
        a content error leaves the buffer blank and stale, reported once per
        window kind)."""
        if win.buf is None or win.ctx is None:
            return
        content = self.content_for(win.kind)
        if content is None:
            return
        self.install_window(win.ctx, win)
        try:
            self.ws.bar_layer.draw_surface(content, 0)
            self._row_over(win, win.buf)
            win._buf_stale = False
            win._look_gen = self.ws.look.look_gen
        except Exception as exc:  # noqa: BLE001 -- a prewarm never ends a session
            if win.kind not in self._prewarm_failed:
                self._prewarm_failed.add(win.kind)
                print("Moybyte window draw failed:", win.kind, _err_text(exc))
        finally:
            self.install_window(self.root_ctx)

    def in_window(self, kind, fn):
        """Run `fn()` in window `kind`'s layout context -- its canvas and its
        layouts, as its content draws -- drawing nothing: work a content does
        ahead of its next draw (`EditorDesk.warm_step`). False where no such
        window has a buffer."""
        win = self.windows.get(kind)
        if win is None or win.buf is None or win.ctx is None or self.mode == "console":
            return False
        self.install_window(win.ctx, win, draws=False)
        try:
            fn()
        finally:
            self.install_window(self.root_ctx)
        return True

    def _row_over(self, win, cv, held=False, kept=False):
        """Where `win` is full screen and its app's band is its row: the
        row's head and controls over the band its content just drew on `cv`,
        so they ride the content's stamp and its freeze. For a content that
        speaks the shown protocol (`held`), whether the row's pixels moved;
        `kept`: its draw went into the window's buffer as that content's
        last draw left it, so where the row is as it was and the draw changed
        none of the row's band (`changed`), the row is the buffer's already
        (painted again, its controls would blend over themselves)."""
        if win.saved is not None and not win.row and win.bare:
            r = self._way_rect(win)
            if r is not None:
                if self._row_note(win, "") and held:
                    win._row_moved = True
                elif held and kept and self._row_clear(win):
                    return
                self._paint_way(win, cv, r)
        elif win.saved is not None and not win.row and win.kind != "desktop":
            t = self._full_title(win)
            if not held:
                # painted over a whole draw: a held frame after it finds the
                # row as this one painted it
                self._row_note(win, t)
                self._paint_row(win, cv, t)
                return
            if self._row_note(win, t):
                win._row_moved = True     # the row's pixels are not the ones before
            elif kept and self._row_clear(win):
                return
            self._paint_row(win, cv, t)

    def _row_note(self, win, t):
        """Record the full-screen row about to be painted over `win`, its
        title `t`, in `win._row_sig`: whether it differs from the one last
        painted."""
        s = win._row_sig
        w, h, b = win.w, win.h, self._win_btns(win)
        g, fs = self.ws.look.look_gen, self._fs()
        if s[0] == w and s[1] == h and s[2] == t and s[3] == b and s[4] == g and s[5] == fs:
            return False
        s[0] = w
        s[1] = h
        s[2] = t
        s[3] = b
        s[4] = g
        s[5] = fs
        return True

    def _row_clear(self, win, r=None):
        """Whether what the focused content's last draw changed (`changed`),
        or the rect `r` in its coordinates, is known and reaches none of
        `win`'s full-screen row."""
        if r is None:
            c = self.content_for(win.kind)
            r = c.changed() if c is not None else None
        if r is None:
            return False
        if r[2] <= r[0] or r[3] <= r[1]:
            return True
        cx, cy, _cw, _ch = win.content_rect()
        rx, ry, rw, rh = self._row_rect(win)
        rx -= cx
        ry -= cy
        return r[1] >= ry + rh or r[3] <= ry or r[0] >= rx + rw or r[2] <= rx

    def _build_content(self, win):
        """(Re)build a window's content backing for its CURRENT size: the buffer +
        layout context for an app window; nothing for the player (its content is
        the game canvas, scaled/centered per draw).

        The buffer is the ROOT canvas's own new_layer(), so every tier gets its
        native window surface from one call: the host SystemCanvas returns a
        font-scale-carrying SystemCanvas layer (what this method used to build by
        hand), a RECORDING root (the web console's CommandCanvas) returns a
        RecordingLayer that rasterizes AND records its own stream -- blit_strip
        then ships the window to the browser as a cached off-screen layer (the
        #54/#43 deflayer mechanism: a retained background window blits by
        reference, only a live window re-ships) -- and the P4's device system
        canvas (#58) returns an RGB565 layer sharing its native moy_gfx kernel.

        A buffer the glass has no room for, even with the WM's caches given
        back (`_mint`), puts the window back at the rect its last buffer was
        made for, at that buffer's size, and tells the person: a maximise or
        a resize that does not fit leaves the window as it was, never empty.
        False then. A window that never had a buffer raises MemoryError, and
        is refused (`_make_or_refuse`); one whose old size finds no room
        either is closed at the frame's end, hidden until then."""
        try:
            self._content_at(win)
            return True
        except MemoryError as exc:
            was = win.built
            if was is None:
                raise
            print("Moybyte window resize refused:", win.kind, _err_text(exc))
        win.x, win.y, win.w, win.h, win.saved, win.row, win.docked = was
        try:
            self._content_at(win)
        except MemoryError:
            self._drop_win(win)
            win.minimized = True
            kind = win.kind
            self.ws.defer(lambda: self.close_window_kind(kind))
        self.ws.notices.notice("Not enough memory", "Close a window, then try again", "warn")
        self.ws.mark_dirty()
        return False

    def _content_at(self, win):
        """`_build_content`'s buffer and layout context for `win`'s rect as
        it stands; MemoryError where the buffer finds no room."""
        win.foot = self._win_foot(win)
        win.edge = self._win_edge(win)
        if win.saved is not None:
            # where the corner's controls start, and the game stops short of
            right = [r[0] for _n, r, side in self._frame_buttons(win) if side]
            win.corner = (min(right) if right else win.x + win.w) - 8 * self._fs()
        if win.kind == "desktop":
            win.buf = None
            win.ctx = None
            return
        _x, _y, cw, ch = win.content_rect()
        cw, ch = max(64, cw), max(40, ch)
        self._drop_win(win)             # a resize's old buffer, freed first
        win.buf = self._mint(cw, ch)
        win.ctx = self._make_ctx(win.buf, win.inner_foot())
        win._buf_stale = True         # blank until a live render/_prewarm fills it
        win._lag[4] = 0
        win.built = (win.x, win.y, win.w, win.h, win.saved, win.row, win.docked)

    def _mint(self, w, h):
        """A window buffer of `w` by `h` from the root canvas: its take
        drops the ledger's caches where PSRAM has no room for it (moy_mem.h,
        THE DROPS); MemoryError where they were not enough."""
        return self.root_canvas.new_layer(w, h)

    def resize_window(self, win, w, h):
        """Apply a new OUTER size (a resize's release / a restore): clamp to a
        usable minimum, then rebuild the content buffer + layout context so the
        app reflows to the new window size."""
        dx, dy, max_w, max_h = self.desk_rect()
        full = self.root_canvas
        # A right or bottom bar is a wall a resize stops at.
        if dx + max_w < full.w:
            max_w = max(1, min(max_w, dx + max_w - win.x))
        if dy + max_h < full.h:
            max_h = max(1, min(max_h, dy + max_h - win.y))
        min_w, min_h = self._min_size(win, max_w, max_h)
        win.w = max(min_w, min(w, max_w))
        win.h = max(min_h, min(h, max_h))
        self._build_content(win)
        self.ws.mark_dirty()

    def dock_keys(self, top):
        """The on-screen keyboard docked under the desk, its top at `top`
        (runtime/shell/console_osk.py): the focused window, where it reaches
        below that, stands above it -- a full-screen one shortened, any
        other moved up into the desk first -- until `undock_keys` puts it
        back where it stood."""
        win = self._focus_win()
        if win is None or win.minimized or win.y + win.h <= top:
            return
        self._keys_fit = (win, (win.x, win.y, win.w, win.h))
        y = win.y if win.full() else max(self.desk_rect()[1], top - win.h)
        win.y = y
        if y + win.h > top:
            win.h = top - y
        self._refit(win)

    def undock_keys(self):
        """The keyboard went: the window `dock_keys` moved where it stood,
        unless it closed meanwhile."""
        fit = self._keys_fit
        if fit is None:
            return
        self._keys_fit = None
        win, (x, y, w, h) = fit
        if self.windows.get(win.kind) is not win:
            return
        win.x, win.y, win.w, win.h = x, y, w, h
        self._refit(win)

    def _refit(self, win):
        """`win`'s rect set from outside a drag or a resize: its content
        made again at that size, every retained stamp void. The desk's
        backdrop cache holds the desk with no window on it, so it stands:
        the shape change restores it whole (`_BackdropLayer.draw`)."""
        self._build_content(win)
        self._win_sig = None
        self.content_gen += 1
        self.ws.mark_dirty()

    def _min_size(self, win, max_w, max_h):
        """The smallest outer size `win` takes. Min-size convention (the app
        API): a registered app declares its resize minimum
        (fs-scaled) at register_app time -- the minimums live with the app,
        not in a WM if-ladder. The cap at (max_w, max_h) keeps the same apps
        usable on a 320x240 windowed host."""
        return self._min_for(win.kind, win.title_h, max_w, max_h)

    def _min_for(self, kind, title_h, max_w, max_h):
        """`_min_size` for a window of `kind` not yet made."""
        fs = self._fs()
        ms = self.ws.spine.app_min_size(kind) \
            if hasattr(getattr(self.ws, "spine", None), "app_min_size") else None
        if ms is not None:
            return (min(max_w, ms[0] * fs), min(max_h, ms[1] * fs))
        return (160 * fs, 90 * fs + title_h)

    def _rubber(self, win, edges, wx, wy, ow, oh, ddx, ddy):
        """The rect (x, y, w, h) a resize by (ddx, ddy) of the window that
        stood at (wx, wy, ow, oh) gives it: each moving edge stops at the
        desk's edge and where the window would be smaller than its minimum."""
        dx, dy, dw, dh = self.desk_rect()
        min_w, min_h = self._min_size(win, dw, dh)
        x0, y0, x1, y1 = wx, wy, wx + ow, wy + oh
        if edges & RZ_L:
            x0 = min(x1 - min_w, max(dx, x0 + ddx))
        elif edges & RZ_R:
            x1 = max(x0 + min_w, min(dx + dw, x1 + ddx))
        if edges & RZ_T:
            y0 = min(y1 - min_h, max(dy, y0 + ddy))
        elif edges & RZ_B:
            y1 = max(y0 + min_h, min(dy + dh, y1 + ddy))
        return (x0, y0, x1 - x0, y1 - y0)

    def _resize_zone_at(self, px, py):
        """(key, edges) of the window whose resize zone holds (px, py), the
        top one first; None where none does, a window above holds the point
        (its strip buttons included), or it is off the desk (a bar's)."""
        dx, dy, dw, dh = self.desk_rect()
        if not (dx <= px < dx + dw and dy <= py < dy + dh):
            return None
        order = self.z_order
        for i in range(len(order) - 1, -1, -1):
            key = order[i]
            win = self.windows.get(key)
            if win is None or win.minimized or win.docked is not None:
                continue
            inside = (win.x <= px < win.x + win.w
                      and win.y <= py < win.y + win.h)
            if inside and (win.saved is not None
                           or self._strip_button_hit(win, px, py) is not None):
                return None
            m = self._resize_edges(win, px, py)
            if m:
                return (key, m)
            if inside:
                return None
        return None

    def cursor_shape(self):
        """The pointer's shape: a resize's arrows over a window's resize
        zone and while one is in flight (`RZ_CURSOR`), "move" while a window
        is dragged, else None."""
        g = self._resize
        if g is not None:
            return RZ_CURSOR.get(g[7])
        if self._drag is not None:
            return "move"
        p = self.ws.pointer
        if self.mode != "desktop" or p is None:
            return None
        hit = self._resize_zone_at(p.x, p.y)
        return RZ_CURSOR.get(hit[1]) if hit is not None else None

    def _restore_under(self, win, px, py):
        """A full-screen window restored for a drag from its row at
        (px, py): its last normal size (the size it opened at, where it
        opened full), the press at the same point across its title and as
        far down its strip. Returns where it stands, before the desk
        clamps it."""
        _sx, _sy, w, h = win.saved
        row = self.row_h()
        fx = (px - win.x) * w // max(1, win.w)
        fy = (py - win.y) * win.title_h // max(1, row)
        win.saved = None
        win.row = 0
        x, y = px - fx, py - fy
        win.x, win.y = x, y
        self.resize_window(win, w, h)
        self.prewarm(win)
        self._remember_full(win)
        self._move_window(win, x, y)
        return x, y

    # -- full screen (docs/media/look_2026-10/MAXIMISE_VARIANTS.md, V2) -------
    #
    # Maximise is full screen: the window takes the whole glass, the desk's
    # bar, its chips and every window under it covered; no frame, no strip.
    # Its row is the top of the glass: the app's own band where its content
    # draws one (the Editor's, Settings', the home window's), the band's
    # ground under the WM's row otherwise, with the window's icon and title
    # at its head and minimise, restore and close at its right, drawn and
    # answered as every strip's. A game's window is the game alone, at the
    # largest whole scale the glass holds, on black, with no buttons (owner,
    # 2026-10-31: play is full screen, as Big Picture's); the player's
    # window running a window-bound app cart (Notes) is an app's, under the
    # WM's row (`_is_game`).

    def row_h(self):
        """The full-screen row's height: the band's (a window's bar)."""
        return _layout_base.bar_rows(self.root_ctx.layout.cs)

    def _band_is_row(self, kind):
        """Whether `kind`'s content draws the band a window's layouts take
        (`BarLayer.lends_band`), which full screen makes its row."""
        return kind != "desktop" and self.ws.bar_layer.lends_band(kind)

    def _set_full(self, win):
        """`win` on the whole glass, its row above the content where its band
        is not the row (none for a game)."""
        full = self.root_canvas
        win.x, win.y, win.w, win.h = 0, 0, full.w, full.h
        win.bare = win.kind != "desktop" and not self._band_is_row(win.kind) and self.ws.hidden_bar.lent(win)
        win.row = (0 if self._own_way(win) or self._is_game(win) or self._band_is_row(win.kind)
                   or (win.kind == "desktop" and self.ws.hidden_bar.wants(self._run_of(win)))
                   else self.row_h())

    def _own_way(self, win):
        """Whether `win`, on glass an app lent it, has the way back in its
        app's own top row (`App.WAY`), which is told to leave the room. One
        without has a row of the glass for it, over its page."""
        lay = None if win.kind == "desktop" else self.ws.layer_of(win.kind)
        if getattr(lay, "WAY", None) is None:
            return False
        lay.lent = win.bare
        return win.bare and lay.way_shown()

    def bare_due(self, win):
        """Full-screen app window `win` has its row, or has it no more, as the app that lent it the
        glass has one now (hidden_bar.py): True where that changed, its content laid out again."""
        was, row = win.bare, win.row
        self._set_full(win)
        if win.bare == was and win.row == row:
            return False
        win._chrome_sig = None
        self._build_content(win)
        return True

    def row_moved(self, kind):
        """`kind`'s full-screen window has its row or gives it to its content
        (hidden_bar.py): the content laid out again in what is left."""
        win = self.windows.get(kind)
        if win is None or win.saved is None:
            return
        self._set_full(win)
        win._chrome_sig = None
        self._build_content(win)

    def over_row(self, kind):
        """The rows `kind`'s bar lies on over its page (hidden_bar.py)."""
        win = self.windows.get(kind)
        return (0, 0, 0, 0) if win is None else self._row_rect(win)

    def draw_over_row(self, kind):
        win = self.windows.get(kind)
        if win is not None:
            cv = self.root_canvas
            self.ws.bar_layer.paint_band(cv, self._row_rect(win))
            self._paint_row(win, cv)

    def tap_over_row(self, kind, px, py):
        """A press on that bar: the button there, if any."""
        win = self.windows.get(kind)
        name = None if win is None else self._strip_button_hit(win, px, py)
        if name is not None:
            self._grab = 1
            self.ws.mark_dirty()
            self.strip_run(win, name, kind == self.focus_key)

    def _on_row_head(self, win, px, py):
        """Whether (px, py) is on a full-screen app window's row where the
        WM draws it: the whole row above the content, or, where the app's
        band is the row, its head -- the icon and title left of the zone
        the band is lent (`band_span`)."""
        if win.saved is None or self._barless(win) \
                or not (win.y <= py < win.y + self.row_h()):
            return False
        return bool(win.row) or px < self._row_start(win)

    def toggle_max(self, win):
        """Full screen <-> restored: the whole glass, remembering the rect a
        restore puts back unchanged; the state is remembered per board."""
        if win.saved is None:
            win.saved = (win.x, win.y, win.w, win.h)
            self._set_full(win)
            self._build_content(win)
        else:
            x, y, w, h = win.saved
            win.saved = None
            win.row = 0
            win.bare = False
            self._own_way(win)
            win.x, win.y = x, y
            self.resize_window(win, w, h)
        win.lent = None                  # the person's own pick from here on
        self._remember_full(win)
        self.ws.mark_dirty()

    def full_key(self):
        """F11 (a keyboard's `full` button, the host's and the page's F11):
        the focused desk window full screen, or back. Esc never leaves full
        screen -- a game and the Editor's panes take it. False where no
        window holds the focus."""
        win = self._focus_win()
        if self.mode != "desktop" or win is None or win.minimized:
            return False
        if win.docked is not None:
            win = self.windows.get("menu")    # a docked game: its host's
            if win is None:
                return False
        self.toggle_max(win)
        return True

    def window_key(self, verb):
        """Super+Up (`verb` "up"), Super+Down ("down") and Super+W
        ("close") on the desk, for the focused window (a docked game's:
        its Editor's): Up full screen; Down back from full screen, else
        minimised; Close what its strip's close does. A key does what a
        button the window carries does, so a full-screen game, which
        carries none, only comes back from full screen. False where no
        window holds the focus."""
        win = self._focus_win()
        if self.mode != "desktop" or win is None or win.minimized:
            return False
        if win.docked is not None:
            win = self.windows.get("menu")
            if win is None:
                return False
        full = win.saved is not None
        if verb == "up":
            if not full:
                self.toggle_max(win)
        elif verb == "down" and full:
            self.toggle_max(win)
        elif any(n == ("min" if verb == "down" else "close")
                 for n, _r, _side in self._frame_buttons(win)):
            self._strip_do(win, "min" if verb == "down" else "close", True)
        self.ws.mark_dirty()
        return True

    def _remember_full(self, win):
        """An app window's full screen, per board (`win_full`, the owner's
        E-04): the next time it opens it opens so."""
        if win.kind == "desktop":
            return
        got = self.ws.system.get("win_full", None)
        got = dict(got) if isinstance(got, dict) else {}
        if got.get(win.kind) != win.full():
            got[win.kind] = win.full()
            self.ws.system.set("win_full", got)

    def _lends(self, kind):
        """The app whose full screen window `kind`, opening now, takes over,
        its pid, or None: what covers the glass is an app that opens others
        (it holds `launch`, as Moy Home does), or a window such an app's
        screen was handed to. What is opened from there opens full screen
        too, whatever it is, and its close shows the app again as it was.
        An Editor's playtest stays the window its Editor gives it."""
        if kind == "desktop" and self.play_intent == "dev":
            return None
        lent, pl = self._cover()
        return pl.pid if pl is not None and "launch" in (pl.granted or ()) else lent

    def _cover(self):
        """(the app that lent its glass to the full-screen window that
        covers it, that window's own run), either None."""
        i = self.full_cover()
        if i < 0:
            return None, None
        key = self.z_order[i]
        p = self.ws.procs.by_key.get(key)
        return self.windows[key].lent, (p.player if p is not None else
                                        self.ws.run.player if key == "desktop" else None)

    def _opens_full(self, kind):
        """Whether a window of `kind` opens full screen: over an app that
        lends it the glass (`_lends`) and as the console's front page
        starting, else as it was last left on this board, and the Editor so
        the first time, on a desk (E-04)."""
        if self._lends(kind) is not None or self.ws.front_page.starting:
            return True
        if kind == "desktop":
            # Play is full screen on the desk (owner, 2026-10-31): a desk
            # play opens so, with no buttons; an Editor's playtest and a
            # window-bound app cart open as windows.
            return self.play_intent == "play" and not self.ws.run.app_window_canvas
        if _layout_base.metric_class() != _layout_base.DESK:
            return False
        got = self.ws.system.get("win_full", None)
        if isinstance(got, dict) and kind in got:
            return bool(got[kind])
        return kind == "menu"

    def shows_clock(self):
        """...on the desk: its bar's, which a full-screen window covers with
        a row that has none."""
        if self.mode == "console":
            return FullscreenStackWM.shows_clock(self)
        self._ensure_stack()
        return self.full_cover() < 0 or bool(self.cache_sig & ~_CLOCKLESS)

    def full_cover(self):
        """The z-slot of the topmost shown full-screen window, -1 for none:
        it and the windows above it are all the glass shows."""
        order = self.z_order
        for i in range(len(order) - 1, -1, -1):
            win = self.windows.get(order[i])
            if win is not None and not win.minimized and win.saved is not None:
                return i
        return -1

    def glass_shows(self, kind):
        """Whether the glass shows window `kind`: not minimised, and not under
        the topmost full-screen window. A kind with no window of its own (the
        desk, the launcher), and every kind in console mode, is drawn."""
        win = self.windows.get(kind)
        if win is None or self.mode == "console":
            return True
        if win.minimized:
            return False
        top = self.full_cover()
        order = self.z_order
        return top < 0 or kind not in order or order.index(kind) >= top

    def _full_slot(self, win, head=None):
        """Where a full-screen row's title slot ends (EDITOR_LAYOUT.md's
        frame: 144 pixels from the icon at 1024 wide, 112 narrower), past a
        back chevron the row shows; `head` the row's head where the caller
        has it (`_row_head`)."""
        r = _layout_base.render_scale()
        n = _layout_base.chrome_size(self._fs())
        slot = (144 if win.w * r >= 1024 else 112) * n // r
        return (self._row_head(win) if head is None else head)[0] + slot

    def _row_rect(self, win):
        """The band a full-screen row's strip page is drawn on: the row's
        height, the window's width."""
        return (win.x, win.y, win.w, self.row_h())

    def _row_end(self, win):
        """Where a full-screen row's band zone ends: short of the corner's
        controls."""
        return win.corner - _layout_base.chrome_size(self._fs()) * 16 // _layout_base.render_scale()

    def _row_tight(self, win, head=None):
        """Whether the row `win`'s app lends its band, as icons, needs more
        than the room from the title slot to the corner's controls: the
        title then gives way, the head its icon alone, and the zone starts
        after it (`_row_start`)."""
        need = self.ws.bar_layer.row_need(win.kind)
        return need > 0 and need > self._row_end(win) - self._full_slot(win, head)

    def _row_start(self, win):
        """Where a full-screen row's band zone starts: the title slot's end,
        or past the head's icon where the row is tight."""
        if not self._row_tight(win):
            return self._full_slot(win)
        a = self._row_args(win)
        r = _strip.head(a[0], a[1], "", a[3], a[4], a[5], a[6], True)
        return r[0] + r[2] + _strip.GAP * a[1]

    def band_span(self):
        """(x0, x1) the band's lent zone runs between in the window whose
        layouts are installed, where it is a full-screen row: from the title
        slot (or the head's icon, `_row_start`) to the corner's controls.
        None anywhere else."""
        win = self._installed
        if win is None or win.saved is None or win.row or win.bare:
            return None
        return (self._row_start(win), self._row_end(win))

    def row_gap(self, kind):
        """The free stretch (x, y, w, h) of full-screen window `kind`'s row,
        from the last cell its app lends the band to the corner's controls;
        None where the window has no such row."""
        win = self.windows.get(kind)
        if win is None or win.saved is None or win.row or win.bare:
            return None
        r = self._row_rect(win)
        x0 = self._row_start(win)
        x1 = self._row_end(win)
        x0 = self.ws.bar_layer.row_cells_end(kind, (x0, 0, x1 - x0, r[3]))
        return (x0, r[1], x1 - x0, r[3])

    def docked(self, kind):
        """Whether window `kind` stands docked in a window's slot (`dock`)."""
        win = self.windows.get(kind)
        return win is not None and win.docked is not None

    def dock(self, kind, rect):
        """Stand window `kind` in `rect` (glass coordinates) with no frame and
        no strip, above the window it docks in: the desk Editor's Run slot
        and Game tab hold the playtest so (runtime/editors/editor_desk.py). `rect`
        None gives the window back its place; False hides it with its run
        held (`_dock_hide`), the Editor's playtest waiting for its slot. Whether there is such a window: a game moved
        out to a window of its own (`play_in_window`) never docks."""
        win = self.windows.get(kind)
        if win is None or win.own:
            return False
        if rect is None or rect is False:
            if win.docked is not None:
                win.docked = None
                win.dock_off = None
                if win.undock is not None:
                    win.x, win.y, win.w, win.h = win.undock
                    win.undock = None
                self._build_content(win)
                self.ws.mark_dirty()
            if rect is False and not win.minimized:
                self._dock_hide(win, True)
            elif rect is None and win.minimized:
                self._dock_hide(win, False)
            return True
        if win.minimized:
            self._dock_hide(win, False)
        rect = tuple(rect)
        host = self.windows.get("menu")
        if host is not None:
            hx, hy = host.content_rect()[:2]
            win.dock_off = (rect[0] - hx, rect[1] - hy)
        if win.docked != rect:
            if win.docked is None:
                win.undock = (win.x, win.y, win.w, win.h)
            win.docked = rect
            win.saved = None
            win.x, win.y, win.w, win.h = rect
            self._build_content(win)
            self.ws.mark_dirty()
        order = self.z_order
        if order and order[-1] != kind and kind in order:
            order.remove(kind)
            order.append(kind)
        return True

    def offers_window(self):
        """Whether the pause card offers Play in a window (owner,
        2026-10-31): on a board with a desk, which this WM is, in both modes
        -- over a game full screen (console mode's, standing on the home, or
        a desk window's) or docked in the Editor's Run slot; never over one
        already in a window, nor in a console mode held for want of the
        desk's room (`desk_beneath`). A handheld's WM has no desk and no
        such row."""
        ws = self.ws
        if self.mode == "console":
            return (self.desk_beneath() and self.stack.depth() == 2 and self.stack.top() == "desktop"
                    and not ws.run.app_window_canvas and ws.cart_error is None
                    and not ws.run.player.is_app())
        win = self.windows.get("desktop")
        return (win is not None and self._is_game(win)
                and (win.saved is not None or win.docked is not None))

    def play_in_window(self):
        """The pause card's Play in a window: the running game, its run
        untouched, in a desk window of its own with its strip -- a full-screen
        one restored to the rect it opened at, a docked one given back its
        window as an orphaned one is (`dock`); from console mode the desk
        comes back first, its windows as they were, the game's window on
        top. It is no Editor's playtest from then on: closing the Editor
        leaves it, the Editor's workspaces drop its Game tab while it lasts,
        and its maximize is the way back to full screen. False where nothing
        moved."""
        if self.mode == "desktop":
            self.sync_windows()          # a run spawned this frame has its window
        if not self.offers_window():
            return False
        if self.mode == "console":
            self.leave_console(game=True)
        win = self.windows["desktop"]
        docked = win.docked is not None
        if docked:
            self.dock("desktop", None)
        else:
            self.toggle_max(win)
        win.own = True
        self._editor_again()              # its workspaces without the game
        self.bring_to_front("desktop")
        self.ws.mark_dirty()
        return True

    def game_full(self):
        """Whether the focused desk window is a game full screen: a play
        the console's key pauses, as in console mode."""
        win = self._focus_win()
        return (self.mode == "desktop" and win is not None and not win.minimized
                and win.saved is not None and self._is_game(win))

    def game_in_window(self):
        """Whether the front game shows in a desk window short of full
        screen, which stands where it is put."""
        win = self.windows.get("desktop") if self.mode == "desktop" else None
        return win is not None and win.saved is None

    def game_pauses(self):
        """Whether the console's key opens the pause card on the desk: over
        a game full screen, or docked in the Editor's Run slot, holding the
        keys."""
        if self.game_full():
            return True
        win = self._focus_win()
        return (self.mode == "desktop" and win is not None and not win.minimized
                and win.docked is not None and self._is_game(win))

    def _editor_again(self):
        """The Editor's window drawn again where a game left its workspaces
        or came back to them: its bar's Play or Stop, its Game tab."""
        host = self.windows.get("menu")
        if host is not None and not self.ws.text.editing_theme:
            self.ws.editor_app.zone_gen += 1
            self.prewarm(host)

    def _end_playtest(self):
        """Closing the Editor ends its playtest (owner, 2026-10-31), the
        way the pause card's Quit ends a run: the world released, its pmem
        flushed, its window closed. The run the Editor started for PLAY and
        never showed ends with it too, so its process is no longer the one
        the shell acts as. A game moved to a window of its own, or one the
        Editor did not run, goes on."""
        ws = self.ws
        win = self.windows.get("desktop")
        if win is None:
            if ws.editor_app.project is ws.run.project:
                ws.run.player.release_world()
            return
        if win.own or ws.returns.caller() != EDITOR:
            return
        pause = ws.pause
        if pause.open and not pause.stopped:
            pause.close()
        ws.reset_canvas_state()
        ws.spine.exit_to_caller()

    def playtest(self):
        """The Editor's playtest's window: the game window the Editor's
        Play opened, while the Editor's window stands -- docked in its Run
        slot or Game tab, or hidden there with its run held. It is part of
        the Editor and never a window of its own (#354): a game the pause
        card moved out (`play_in_window`) is no playtest. None where there
        is none."""
        win = self.windows.get("desktop")
        if (win is None or win.own or "menu" not in self.windows
                or self.ws.returns.caller() != EDITOR):
            return None
        return win

    def _undock_orphans(self):
        """A docked game follows its host: where the host moved it moves
        with it (the host's content is stamped, not drawn, while it moves,
        so the game follows here rather than from the host's draw). Where
        the Editor is off the glass -- minimised by the desk's screen, HOME
        or its chip -- or shows no workspaces, its playtest hides with its
        run held (`dock` False: the Player's pause, its music stopped)
        until the Editor's next draw docks it again and the run goes on; a
        pause card open over it closes into the Run slot's pause instead
        (`EditorDesk.pause`), so the Editor comes back to it paused under
        Play. The focus it held goes to the desk, and comes back to it with
        its Editor (`_keys_back`): the keys return to whichever of the two
        held them when the Editor left. Only a host that is gone
        gives the game its window back. A playtest in a window beside an
        Editor that shows no workspaces (a glass under the desk's metrics)
        hides and comes back with its Editor too (`_with_host`)."""
        win = self.windows.get("desktop")
        if win is None:
            return
        if win.docked is None:
            self._with_host(win)
            return
        host = self.windows.get("menu")
        if host is None:
            self.dock("desktop", None)
            return
        if not host.minimized and self.ws.editor_layer() is self.ws.editor_desk:
            off = win.dock_off
            if off is not None:
                hx, hy = host.content_rect()[:2]
                d = win.docked
                if d[0] != hx + off[0] or d[1] != hy + off[1]:
                    self.dock("desktop", (hx + off[0], hy + off[1], d[2], d[3]))
            self._keys_back(win)
            return
        ws = self.ws
        pause = ws.pause
        if pause.open and not pause.stopped and ws.editor_desk is not None:
            pause.close()
            ws.editor_desk.pause(True)       # hidden, held under the slot's Play
        else:
            self.dock("desktop", False)
            win.keys_owed = win.keys
        if self.focus_key == "desktop" or host.minimized and self.focus_key == "menu":
            self.move_focus(None)

    def _with_host(self, win):
        """Playtest window `win`, standing beside its Editor undocked,
        hidden with its run held while the Editor is minimised (a pause
        card over it closes: no card rides over the desk) and shown again,
        going on, when the Editor is back."""
        host = self.windows.get("menu")
        off = host is not None and host.minimized and win is self.playtest()
        if off and not win.minimized:
            pause = self.ws.pause
            if pause.open and not pause.stopped:
                pause.close()
            self._dock_hide(win, True)
            win.with_host = True
            win.keys_owed = win.keys
            if self.focus_key == "desktop":
                self.move_focus(None)
        elif not off and win.with_host:
            win.with_host = False
            if win.minimized:
                self._dock_hide(win, False)
        if not off and not win.minimized and win is self.playtest():
            self._keys_back(win)

    def _keys_back(self, win):
        """Each frame the Editor's playtest `win` shows with its Editor:
        whether it holds the keys, kept (`keys`) for the frame its Editor
        leaves the glass (`keys_owed`); and on its first frame back, the
        keys it held then given back to it from the Editor, which took
        them coming back. Allocates nothing."""
        if win.keys_owed:
            win.keys_owed = False
            if self.focus_key == "menu" or self.focus_key is None:
                self.move_focus("desktop")
        win.keys = self.focus_key == "desktop"

    def _focus_win(self):
        """The window holding INPUT focus, or None (the desktop root)."""
        return self.windows.get(self.focus_key) if self.focus_key else None

    def input_holder(self):
        """The process the keyboard reaches: the focused window's key on the
        desk (None: the desk itself), the stack top in console mode."""
        if self.mode == "console":
            return self.stack.top()
        return self.focus_key

    def input_kind(self):
        """The kind of the surface the keyboard reaches: the focused window's
        on the desk (None: the desk itself; "" for a minimised one), the
        stack top in console mode."""
        if self.mode == "console":
            return self.stack.top()
        win = self._focus_win()
        if win is None:
            return None
        return "" if win.minimized else win.kind

    def move_focus(self, key):
        """Focus moves to window `key` (None: the desk) with no stack change,
        and the window comes to the front, as on every desktop."""
        old = self.focus_key
        if key == old:
            self._raise(key)
            return
        ed = self.ws.built("editor_app") if key == "menu" else None
        if ed is not None and not ed.come_back():
            return                      # the front game can't go on beside the Editor's
        self.focus_key = key
        self._raise(key)
        p = self.ws.procs.by_key.get(key)
        if p is not None:
            self.ws.procs.promote(p)    # the focused game is the front one

    def _raise(self, key):
        """Window `key` to the top of the z-order (None, or one on top: no-op)."""
        order = self.z_order
        if key is None or not order or order[-1] == key or key not in order:
            return
        order.remove(key)
        order.append(key)
        self.ws.mark_dirty()

    def bring_to_front(self, key):
        """Window `key` shown, focused and in front: what opening a process
        that already has a window does on the desk."""
        win = self.windows.get(key)
        if win is None:
            return
        if win.minimized:
            self.minimize(win, False)
            self.ws.mark_dirty()
        self.move_focus(key)

    def minimize(self, win, on):
        """Hide `win` to its chip (`on`) or show it again. A game's window,
        or a window-bound app cart's, keeps its run while hidden: the run is
        minimised -- its update at the minimised rate, no draw -- and hears
        `_minimise()` and `_restore()` (docs/os_2026-11/processes.md §1,
        runtime/shell/procs.py), so a game written from the template holds
        itself."""
        if win.minimized == bool(on):
            return
        win.minimized = bool(on)

    def _dock_hide(self, win, on):
        """A docked playtest hidden (`on`) or shown again: minimised, and
        its run held by the Editor while hidden unless something already
        holds it (the pause menu), which stays its holder's."""
        self.minimize(win, on)
        player = self.ws.run.player
        if on:
            win.held = not player.pace.paused
            if win.held:
                player.pace.pause()
        elif win.held:
            win.held = False
            player.pace.resume()

    # -- the running set's windows (runtime/shell/procs.py) --------------------

    def rekey(self, old, new):
        """Window `old` goes on under key `new`, where it is: its record, its
        z-slot, its focus, its back-stack slot."""
        win = self.windows.pop(old)
        self.windows[new] = win
        order = self.z_order
        if old in order:
            order[order.index(old)] = new
        if self.focus_key == old:
            self.focus_key = new
        st = self.stack.kinds()
        if old in st:
            st[st.index(old)] = new
            self.stack.restore(st[1:])      # above the root
        self._kinds = self._slots()
        win.proc = self.ws.procs.by_key.get(new)
        self._win_sig = None
        self.on_nav()

    def swap_keys(self, a, b):
        """Windows `a` and `b` trade keys (a promotion: the world each shows
        moved), each staying where it is."""
        wa, wb = self.windows[a], self.windows[b]
        self.windows[a], self.windows[b] = wb, wa
        order = self.z_order
        ia, ib = order.index(a), order.index(b)
        order[ia], order[ib] = b, a
        if self.focus_key == b:
            self.focus_key = a
        elif self.focus_key == a:
            self.focus_key = b
        procs = self.ws.procs
        wa.proc = procs.by_key.get(b)
        wb.proc = procs.by_key.get(a)
        self._win_sig = None
        self.ws.mark_dirty()

    def game_shown(self, key):
        """A running set's game window shows: on the desk, not hidden to
        its chip, not under a full-screen window."""
        win = self.windows.get(key)
        if win is None or win.minimized or self.mode != "desktop":
            return False
        return self.z_order.index(key) >= self.full_cover()

    def _proc_paint(self, win, key, focused, dt, full=True):
        """A running set's game window: its run served, its canvas's
        last frame composited and its chrome drawn, the cart not run (its
        frames are `Procs.frame`'s)."""
        procs = self.ws.procs
        p = procs.by_key.get(key)
        if p is None:
            return
        if not full and p.owed <= 0:
            return
        if p.owed > 0:
            p.owed -= 1
        was = procs._install(p)
        try:
            self._draw_player_window(win, False, focused, dt, full=full)
        finally:
            procs._uninstall(p, was)
        self._win_touched = True

    def goto(self, kind):
        """The back-stack's goto, and on the desk the window it names comes
        forward: a spawn opens on top, a return to a window below raises it,
        and a goto to the process already on the stack's top raises its
        window over any the focus had put in front of it."""
        FullscreenStackWM.goto(self, kind)
        if self.mode == "desktop":
            self._front = kind

    def minimise_kind(self, kind):
        """On the desk, window `kind` hidden to its chip and the focus off
        it (an app whose Back minimises: Music, whose stream plays on)."""
        win = self.windows.get(kind)
        if self.mode != "desktop" or win is None or win.minimized:
            return False
        self.minimize(win, True)
        if self.focus_key == kind:
            self.move_focus(None)
        self.ws.mark_dirty()
        return True

    def bring_forward(self, kind):
        """On the desk, a process that already has a window is opened by
        bringing that window forward (shown, focused, raised), every other
        window left open, as a desktop's launcher does."""
        if (self.mode != "desktop" or kind not in self.windows
                or self._slots() != self._kinds):
            return False
        win = self.windows[kind]
        if win.saved is None:
            win.lent = self._lends(kind)
            if win.lent is not None:
                self._whole_glass(win)
        self.bring_to_front(kind)
        self.ws.mark_dirty()
        return True

    def fit_glass(self):
        """The glass changed size (`Workstation.resize_glass`): every window
        kept in its order with the focus, clamped into the new desk -- a
        full-screen one takes the whole new glass -- and rendered again at
        its rect; a parked one's buffer goes, so it renders again on the way
        back to the desk; the drag backdrop is made again at the new size."""
        dx, dy, dw, dh = self.desk_rect()
        p = self.parked
        for win in list(self.windows.values()) + (list(p.wins.values()) if p else []):
            if win.full():
                self._set_full(win)
            else:
                win.w = min(win.w, dw)
                win.h = min(win.h, dh)
                win.x = max(dx, min(win.x, dx + dw - win.w))
                win.y = max(dy, min(win.y, dy + dh - win.h))
            self._drop_win(win)
            if p is None and win.kind != "desktop":
                self._build_content(win)
        self.drop_backdrop()
        self._backdrop_valid = False
        self._win_sig = None
        self.content_gen += 1
        self.ws.mark_dirty()

    def cycle(self, step):
        """Alt+Tab (`step` 1) or Alt+Shift+Tab (-1) on the desk: the next
        window in the order they stood when Alt went down, front first,
        shown, focused and raised; minimised ones are on the walk too, and
        a docked playtest is not. While Alt stays down each Tab walks on
        from the order taken at the first; `cycle_end` (Alt's release)
        ends the walk. False where there is no desk."""
        if self.mode != "desktop":
            return False
        if self.walk is None:
            order = [k for k in reversed(self.z_order)
                     if k in self.windows and self.windows[k].docked is None]
            if self.focus_key in order:
                order.remove(self.focus_key)
                order.insert(0, self.focus_key)
            self.walk = [order, 0]
        order = self.walk[0]
        if len(order) < 2:
            return True
        at = (self.walk[1] + step) % len(order)
        self.walk[1] = at
        if order[at] in self.windows:
            self.bring_to_front(order[at])
            self.ws.mark_dirty()
        return True

    def cycle_end(self):
        self.walk = None

    # -- the screens (runtime/shell/screens.py) ------------------------------

    def screen_list(self):
        """The desk's screens after the desk itself: its full-screen
        windows (docked ones aside), as records; None in console mode."""
        if self.mode != "desktop":
            return None
        return [w for w in self.windows.values() if w.saved is not None and w.docked is None]

    def screen_now(self):
        """The full-screen window that shows (the topmost not minimised);
        None for the desk."""
        i = self.full_cover()
        return None if i < 0 else self.windows.get(self.z_order[i])

    def screen_go(self, win):
        """Show screen `win` (None: the desk): every other full-screen
        window hidden to its chip, `win` shown, focused and in front."""
        if self.mode != "desktop":
            return False
        key = None
        for k, w in self.windows.items():
            if w is win:
                key = k
            elif w.saved is not None and w.docked is None and not w.minimized:
                self.minimize(w, True)
                if self.focus_key == k:
                    self.focus_key = None
        if win is None:
            self.move_focus(None)
        elif key is not None:
            self.bring_to_front(key)
        self.ws.mark_dirty()
        return True

    def hand_screen(self, old, new, reopen):
        """Window `new` takes full-screen window `old`'s screen: `new`
        full screen in its place among the screens, `old` closed. One
        screen stays where an app opened another (owner, 2026-12-06:
        Projects hands its screen to the Editor it opens). `new`'s back
        on its first page, and its close, give the screen back
        (`hand_back`): `reopen()` opens `old` again, full screen in
        `new`'s place. False, changing nothing, where `old` is no
        full-screen window or `new` is none."""
        self.sync_windows()                 # (`new` pushed this frame has its record)
        ow, nw = self.windows.get(old), self.windows.get(new)
        if ow is None or nw is None or ow is nw or ow.saved is None or self.mode != "desktop":
            return False
        self._full_in(nw, ow)
        self._handed = (new, nw, old, reopen)
        self.close_window_kind(old)
        self.move_focus(new)
        return True

    def hands_back(self, kind):
        """Whether window `kind` stands in the screen of the window that
        opened it (`hand_screen`): its row shows the back chevron on its
        first page."""
        h = self._handed
        return h is not None and h[0] == kind and self.windows.get(kind) is h[1]

    def hand_back(self, kind):
        """Window `kind`'s back past its first page where it was handed a
        screen: it closes, as its X does, and its opener comes back in
        its place (`close_window_kind`). False where it was handed none."""
        if not self.hands_back(kind):
            return False
        self.close_window_kind(kind)
        return True

    def _whole_glass(self, win):
        """`win` full screen, which is not remembered (`_remember_full`)."""
        if win.saved is None:
            win.saved = (win.x, win.y, win.w, win.h)
            self._set_full(win)
            self._build_content(win)

    def _full_in(self, win, was):
        """`win` full screen, in the screens' place of window record
        `was` (`Screens.hand`); its full screen is not remembered
        (`_remember_full`): the hand-off put it there."""
        self._whole_glass(win)
        win.lent = was.lent
        self.ws.screens.hand(was, win)
        self.ws.mark_dirty()

    def screen_moved(self):
        """Whether the screens or the one that shows may have moved since
        the last ask: the mode, and each full-screen window in z-order (its
        record, kind and minimised state), compared in place in one kept
        list. A window's place is none of it: a drag allocates nothing here."""
        k = self._screen_keys
        moved = k[0] != self.mode
        k[0] = self.mode
        n = 1
        if self.mode == "desktop":
            windows = self.windows
            for key in self.z_order:
                w = windows.get(key)
                if w is None or w.saved is None or w.docked is not None:
                    continue
                if len(k) < n + 3:
                    k.extend((None, None, None))
                if k[n] is not w or k[n + 1] != w.kind or k[n + 2] != w.minimized:
                    k[n] = w
                    k[n + 1] = w.kind
                    k[n + 2] = w.minimized
                    moved = True
                n += 3
        if len(k) != n:
            del k[n:]
            moved = True
        return moved

    def screen_icon(self, win):
        """A full-screen window's icon in the bar's indicator: its chip's."""
        return self.chip_icon(win)

    def bar_band(self):
        """The top bar of the screen that shows, on the glass: a
        full-screen app window's row, or the desk's top bar; None over a
        game playing full screen and in console mode."""
        if self.mode != "desktop":
            return None
        win = self.screen_now()
        if win is None:
            return FullscreenStackWM.bar_band(self)
        if self._is_game(win):
            return None
        return (win.x, win.y, win.w, self.row_h())

    def screens_moved(self):
        """The screens' indicator moved (`BarLayer.screens_moved`): every
        full-screen row places its buttons again, the indicator's among
        them, and its corner with them, and draws again."""
        for win in self.windows.values():
            win._head_keys[0] = win._btn_keys[0] = None
            win._chrome_sig = None
            win._chrome_streak = 0
            if win.saved is not None:
                right = [r[0] for _n, r, side in self._frame_buttons(win) if side]
                win.corner = (min(right) if right else win.x + win.w) - 8 * self._fs()
                win._row_sig[0] = None
                win._buf_stale = True
        self._win_sig = None

    def glass_void(self):
        """Every buffer is drawn whole again (a slide wrote them all): the
        desk's streak, every window's stamp and chrome, and the chips."""
        FullscreenStackWM.glass_void(self)
        self._desk_whole()
        self._chip_sig = None
        self._chip_streak = 0
        self.chrome_quiet = False
        for w in self.windows.values():
            w._chrome_streak = 0
            w._chrome_sig = None

    def page_rect(self):
        """A full-screen app window's content, with nothing over it."""
        if self.mode == "console":
            return FullscreenStackWM.page_rect(self)
        win = self.windows.get("desktop")
        if (win is None or not win.full() or not self.ws.run.app_window_canvas
                or (self.cache_sig & ~2) != 0 or self._pop_live() or self.popover_owed()
                or win is not self._top_win() or self.windows.get(self.focus_key) is not win):
            return None
        return win.content_rect()

    def player_has_pointer(self):
        """Console hook: whether the game-space pointer publication should carry
        live click/down state. False while a window OTHER than the playtest holds
        focus, so a background running cart never eats the taps meant for the
        editor beside it."""
        if self.mode == "console":
            return True
        win = self._focus_win()
        return win is not None and win.kind == "desktop"

    def hand_content_damage(self, cv, x, y, w, h):
        """Console mode presents fullscreen and describes like the fullscreen
        tier; a desktop-mode frame is described by its windows
        (`_hand_damage`), whose content draws in window coordinates."""
        if self.mode == "console":
            FullscreenStackWM.hand_content_damage(self, cv, x, y, w, h)

    def content_alone(self):
        """Console mode's content alone on the glass, as the fullscreen
        tier's; a desktop-mode frame is its windows'."""
        return self.mode == "console" and FullscreenStackWM.content_alone(self)

    def keys_to_cart(self):
        """Console hook (#44 redraw gate), focus-aware like player_has_pointer:
        keyboard follows _focus (decoupled from the back-stack), so keys reach
        the cart only while the PLAYER window holds focus. This is the gate that
        stops a held/typed key from forcing the FULL desktop repaint every frame
        -- a BLE keyboard reports last_key as LEVEL state (unlike the T-Deck's
        press edge), and an unconditional dirty-mark collapsed play to ~10fps on
        any key (the P4 keyboard slowdown). An editor focused beside a playtest
        keeps repainting on typing exactly as before."""
        ws = self.ws
        if ws.cart_error is not None or (ws.run.player.update is None and ws.run.player.draw is None):
            return False
        if self.mode == "console":             # the fullscreen shape
            return FullscreenStackWM.keys_to_cart(self)
        win = self._focus_win()
        return win is not None and win.kind == "desktop"

    def desk_moves(self, dt, but=0):
        """Whether the desk's own pixels change this frame with nothing
        marking them: a live wallpaper, the boot logo, the unlock banner, a
        notice or a notification over it. A running game, a music preview or any other
        content animates inside its window, over the desk's cache.

        The logo (1), the unlock banner (32), a notice (256) and a
        notification (2048) are read off the stack's own signature
        (`cache_sig`), the frame's one read of their deadlines: a banner
        whose time runs out mid-frame is drawn and moves the desk in that
        frame, or neither. `but`: the banners that ride (`_banner_hole`)."""
        return bool(self.cache_sig & 2337 & ~but) or self.ws.wallpaper.is_animating(dt)

    def gesture_live(self):
        """True while a window is dragged, moved or resized, or, on the desk,
        a finger scrolls or flings a window's content: the frames the desk's
        cache serves, over which a live wallpaper holds still
        (`Wallpaper.held`)."""
        if self._drag is not None or self._resize is not None:
            return True
        return self.mode == "desktop" and (self._content_gesture
                                           or self._content_flinging())

    def picture_due(self):
        """Whether the desk owes its moving wallpaper's next picture
        (runtime/wm/desk_surface.py)."""
        return self.surface.due()

    def lay_picture(self):
        """...and lays it, everything else drawn."""
        self.surface.frame()

    def keeps_animating(self, dt, pages=True, docked=True):
        """Console hook (the #44 redraw gate): keep frames flowing while a RUNNING
        cart's window is open anywhere on the desktop -- not just while it's the
        stack top -- so a game visibly keeps playing under Settings / beside a
        focused editor. Mirrors _animating's own desktop branch conditions.
        A window's surface that moved (`Layer.moved`) or a picture landed in
        it counts only where the glass shows the window: a minimised or
        covered one is not drawn, so the frame it owes would never come.

        Deliberately NO gesture leg here: a WM gesture's repaint is guaranteed
        by the POINTER leg (window movement implies pointer movement; a
        held-still pointer moves nothing, so skipping is correct), and
        _animating feeds the window freeze's "nothing is animating" test
        (`_frame_is_quiet`) -- a gesture leg would void it on every drag
        frame. The desk's own cache asks `desk_moves`, which no window's
        content answers.

        A LIVE WALLPAPER does belong here (owner report 2026-07-31: "they only
        move when I move a window... but it doesn't happen while Settings is on
        top"). _animating's own wallpaper leg keys on the TOP process -- the
        desk, or a surface that shows the wallpaper (`Layer.ON_WALLPAPER`) --
        a rule written before apps were windows, so Settings kept the desk
        alive and Appearance (or Files,
        Paint, Storybook...) silently froze it. On THIS tier the desk backdrop is
        visible behind every window, so its liveness cannot depend on who is on
        top. Unlike the gesture leg, re-rendering here is CORRECT: a live
        wallpaper's desk pixels really do change every frame, which is exactly
        the case the backdrop cache is not for. `pages` False: an app on the
        verbs (drawn on change) changes its own window's content alone.
        `docked` False: a window docked in another's slot (the desk Editor's
        playtest) is left out, as it draws in its own window over that slot."""
        ws = self.ws
        if self.mode == "desktop" and ws.wallpaper.is_animating(dt):
            return True                 # a parked desk's wallpaper is not drawn
        if ws.procs.shows():
            return True                 # a running set's window has a frame to paint
        order = self.z_order
        for i in range(max(self.full_cover(), 0), len(order)):
            win = self.windows[order[i]]
            if win.minimized or (not docked and win.docked is not None):
                continue
            lyr = ws.layer_of(order[i])
            if lyr is None:
                continue
            if lyr.moved():
                return True             # the surface of a window the glass shows moved on its own
            if getattr(lyr, "landed", 0) != win._landed:
                return True             # a picture landed in a window the glass shows
        if not docked and self.docked("desktop"):
            return False
        return (self.stack.has("desktop") and ws.cart_error is None
                and not ws.run.player.pace.paused
                and (ws.run.player.update is not None or ws.run.player.draw is not None)
                and (pages or not ws.run.player.face.on_change)
                # (what an app under a full-screen window owes is drawn once the glass shows it)
                and (not ws.run.player.face.on_change or self.glass_shows("desktop"))
                and ws.run.player.face.animates())

    def content_for(self, kind):
        """The content Layer a window presents (the router's registry lookup,
        window-kind-aware): the active Editor tab for "menu", the registry entry
        otherwise -- same resolution ws.content_layer() does for the stack top."""
        ws = self.ws
        if kind == "menu":
            return ws.editor_layer()
        return ws.layer_of(kind)

    # -- the memoized stacks (parent memo, windowed shape) ---------------------

    def _rebuild(self, content, sig):
        if self.mode == "console":
            # Console mode: byte-identical to the fullscreen tier for the
            # whole stack (the home, fullscreen games, Settings, apps). The
            # desk's windows are parked, not dropped.
            FullscreenStackWM._rebuild(self, content, sig)
            return
        self.sync_windows()
        ws = self.ws
        overlays = self._overlay_layers(sig)   # the shared sig ladder (wm.py)
        # The GAME-domain perf HUD is deliberately NOT in this stack. It draws on
        # the 320x240 game canvas, and on this tier that canvas reaches the screen
        # two different ways: a raster backend composites its pixels, but a
        # RECORDING one (the web console) has no pixels -- the cart's commands are
        # placed by the window's `view` bracket (#175). Anything game-domain drawn
        # outside that bracket lands unplaced at the DESKTOP origin, which is
        # exactly where the FPS chip appeared: floating over the editor window at
        # its game-canvas coordinates (owner report 2026-07-31). So the chip is
        # drawn inside _draw_player_window, between the cart's draw and the
        # composite -- same pixels on a raster tier, correctly placed on a
        # recording one.
        base = [self._backdrop_layer, self._win_layer]
        draw_base = [ws.splash_layer] if (sig & 1) else base
        self._cache_overlay = overlays
        self._cache_visible = base + overlays
        self._cache_draw = draw_base + overlays
        rev = list(self._cache_visible)
        rev.reverse()
        self._cache_visible_rev = rev
        self._cache_content = content
        self._cache_gen = self.content_gen
        self.cache_sig = sig

    # -- the overlays' state (docs/theme_and_shell_2026-11.md §8.6) ------------
    # The draw stack, the quiet frame and the debt check read these on every
    # frame, so they stay on the class; the overlays' paints and verbs are
    # WindowOverlays' (wm_overlays.py).

    def _pop_rides(self):
        """True where a popover change paints its rect alone: desktop mode on
        a raster root."""
        return self.mode == "desktop"

    def _scrim_up(self):
        """Whether a system modal's scrim is up (D-01): the system menu or a
        card's menu, ABOUT, the pause menu, the delete confirm
        (`SystemMenuUI.scrims`)."""
        return self.ws.menu_ui.scrims()

    def _scrim_rides(self):
        """Whether the scrim that is up is the system menu's, riding as a
        popover: a playtest's quiet frames carry it, the game's frame washed
        in its own rect (`_scrim_game`) and the menu's face put back over
        it, while every other pixel keeps the wash its full frame gave it."""
        ws = self.ws
        m = ws.sysmenu
        return (m.open and m.comp is None and self._pop_cur is not None
                and not ws.about and not ws.pause.open and not ws.confirm.open
                and not ws.play_sheet.open
                and self._pop_rides())

    def _pop_n(self):
        """The root's real buffer count: what a popover's rect is owed to."""
        n = getattr(self.root_canvas, "RETAINED_FRAMES", 1)
        return n if n > 1 else 1

    def _pause_rides(self):
        """Whether the pause menu rides as the system menu does: its scrim
        and card painted alone over a playtest's window paused on the desk."""
        return self._pop_wash[4] and self.ws.pause.open

    def _wash_rides(self):
        """Whether the system menu's scrim rides with it: the menu's own
        (not a card's, ABOUT's, the pause menu's or the delete confirm's)
        over a desk with no playtest, whose quiet frames wash the game
        instead (`_scrim_rides`). A focused window must be the top one: the
        menu taking the keys changes what it shows (ui.marks), so the wash
        renders it again over the snapshot (`_wash_focus`)."""
        ws = self.ws
        m = ws.sysmenu
        if ws.about or ws.confirm.open or ws.play_sheet.open:
            return False
        win = self.windows.get(self.focus_key) if self.focus_key is not None else None
        if ws.pause.open:
            # The pause menu (or a stopped run's card) over its playtest's
            # window, the game composited (not drawn on the glass itself) and
            # held.
            game = self.windows.get("desktop")
            return (not m.open and game is not None and not game.minimized
                    and ws.run.canvas is not ws.sys_canvas and self._game_held()
                    and (win is None or win is game))
        if not (m.open and m.comp is None and "desktop" not in self.windows):
            return False
        return (win is None or win.minimized
                or (self.z_order[-1] == self.focus_key and win.buf is not None
                    and win.ctx is not None))

    def _game_held(self):
        """The playtest's game holds its frame: paused, or a stopped run
        under its card."""
        ws = self.ws
        return ws.run.player.pace.paused or (ws.pause.open and ws.pause.stopped)

    def _pop_live(self):
        """True while a popover is open or owed to a retained buffer."""
        if self._pop_cur is not None:
            return True
        for s in self._pop_slots:
            if s[1] is not None:
                return True
        return self._pop_wash[1] is not None

    # -- the quiet-frame draw stack (#58 P4 perf) -------------------------------

    def retained_n(self):
        """How many physical buffers the root canvas rotates through -- the
        staleness horizon every partial-paint mechanism must respect: retained
        pixels may be trusted only after N consecutive identical paints, a
        change must be painted into all N buffers before partials resume
        (debt = N-1), and a gesture's damage trail must union the last N
        frames' extents. Parameterized for the P4 triple-framebuffer render
        overlap (#58); FLOORED at 2 so the host's single persistent buffer
        keeps today's conservative gates (behavior-identical at N<=2)."""
        n = getattr(self.root_canvas, "RETAINED_FRAMES", 1)
        return n if n > 2 else 2

    def draw_stack(self):
        """The frame router's draw list. QUIET frames -- a running game window is
        the only animation: no dirty flag, no pointer change, no cursor, no
        overlays/splash, no drag/resize in flight -- return the one-layer partial
        stack (just the player window; see _PlayerWindowLayer), with the
        popover's two halves around it while one is open or owed. A still
        frame whose only change is the popover's takes the popover's layers
        alone (docs/theme_and_shell_2026-11.md §8.6). Everything else falls through
        to the full memoized stack, and every full paint leaves a debt so every
        retained buffer carries the change before partial frames resume."""
        ws = self.ws
        self._ensure_stack()
        self.quiet_paint = False
        if self.surface.flies >= 0:
            self.surface.land()
        f = ws.frame_state.frames_drawn
        # Something that moved on its own outside the windows on the last
        # painted frame (a live wallpaper, an unlock's banner, a notice) and
        # is still now has left it: this frame is a change, never a copy of
        # that one, and the desk renders whole and is cached again.
        order = self.z_order
        if (self.cache_sig & _COVERS or self._pop_live() or not order
                or order[-1] != "desktop"):
            self._pv_since = -1           # not the game's glass alone (play_viewport)
        ban = self.cache_sig & _BANNERS
        if ban != self._ban_was:
            # A banner came or went: this frame is whole, and what the shown
            # ring knows of the glass was under it, or was not.
            self._ban_was = ban
            for e in self._shown:
                e[1] = None
            ws.mark_dirty()
        self._hole = None
        ride = self._banner_hole() if ban else None
        moved = self.desk_moves(1 / 60) if ride is None else self.desk_moves(1 / 60, ban)
        ended = self._moved_f == f - 1 and not moved
        if moved:
            self._moved_f = f
        follows = self._painted_f == f - 1 and not ended
        same_pop = self._pop_seq == self._pop_seq_f
        same_wash = self._wash_seq == self._wash_seq_f
        self._painted_f = ws.frame_state.frames_drawn
        self._pop_seq_f = self._pop_seq
        self._wash_seq_f = self._wash_seq
        self._repeating = self._wash_repeats = False
        self._lead_refused = False
        # A system modal's scrim (D-01) dims every retained pixel once: the
        # frame it comes or goes repaints the desk whole, every window's
        # stamp and the desk's own streak voided, and while it is up no
        # window or desk frame is retained (_frame_is_quiet). The system
        # menu's over a still desk rides with it instead (`_pop_wash`). A
        # playtest under the system menu keeps its quiet frames: each
        # washes the game's own fresh pixels (_scrim_rides), and the frame
        # it comes on is the last one copied and washed whole (`_wash_all`).
        up = self._scrim_up()
        w = self._pop_wash
        self._wash_all = False
        if w[4] and not self._wash_rides():
            self._pop_reset()             # what it rides over changed (a playtest came)
            ws.mark_dirty()
        if up != self._scrim_was:
            self._scrim_was = up
            if w[1] is None or up != w[4]:
                self._win_sig = None
                self._desk_streak = 0
                if (up and not ws.frame_state.dirty and follows and self._scrim_rides()
                        and hasattr(self.root_canvas, "copy_last")):
                    self._wash_all = True
                else:
                    if not up:
                        self._pop_washed_drop()
                    ws.mark_dirty()
        # NOTE deliberately NO pointer-state condition: a finger playing a touch
        # cart moves the (hidden) pointer every frame, and the desktop shows no
        # hover feedback while the cursor is hidden -- real UI reactions all set
        # ws.frame_state.dirty. Requiring a still pointer would forfeit the fast path for
        # exactly the games that need it.
        # The popover (bit 64) rides the quiet stack too: its rect is the
        # frame's damage, never a reason to repaint the desk.
        pop = self._pop_live()
        still = self._still(ban if ride is not None else 0) and not ended
        # A window over the game's casts its shadow on it and must stay over
        # it: the quiet stack repaints the game window alone, so not then.
        # Nor under a popover that found no room to ride (`_pop_reset`): it is
        # painted by the whole frame alone.
        quiet = (still and "desktop" in self.windows and not self._player_under
                 and (not up or self._scrim_rides())
                 and (self._pop_cur is not None or not ws.sysmenu.open))
        if self._wash_all:
            if quiet and pop:
                # The frame before held all but the game and the wash: its
                # copy, the game's frame, the scrim over both, the card.
                self._pop_game_next = True
                self._full_debt = self.retained_n() - 1
                return self._lead_pop_stack
            self._wash_all = False
            ws.mark_dirty()
            still = quiet = False
        self._pop_game_next = quiet and pop
        if quiet:
            self._hole = ride
        if quiet and self._full_debt <= 0:
            if pop:
                return self._quiet_pop_stack
            self.quiet_paint = True
            return self._quiet_stack        # the FPS chip rides the player window
        if (quiet and follows
                and hasattr(self.root_canvas, "copy_last")):
            # The buffer this frame paints is owed the last change: the last
            # painted frame holds it, and every pixel but the game's is this
            # frame's. Copied whole (whole rows go to the GDMA; round the
            # game's rect they would not), the quiet stack goes over it, the
            # popover's debts paid from the copy (`_repeating`).
            self._full_debt -= 1
            if pop:
                self._repeating = same_pop
                self._wash_repeats = same_wash
                return self._lead_pop_stack
            return self._lead_quiet_stack
        self._pop_game_next = False
        settled = not quiet and self._settled(still)
        if (follows and settled and (self._calm() or self._pop_holds_input())
                and ("desktop" not in self.windows or self._game_held())
                and hasattr(self.root_canvas, "copy_last")):
            self._repeating = same_pop
            self._wash_repeats = same_wash
        if pop and settled:
            # A persistent root (one buffer) owes no other buffer anything.
            if self._full_debt <= 0 or self._pop_n() == 1:
                return self._pop_stack
        if quiet or (settled and (pop or self._calm())):
            # Paying the other-buffer debt: the last painted frame again. A
            # still desk with no playtest and no popover copies its buffer.
            rep = self._repeating and not pop and self._full_debt > 0
            self._full_debt -= 1
            if rep:
                return self._repeat_stack
        else:
            # A change painted: every OTHER physical buffer owes a full paint
            # before partial frames may resume (N-1 debts on an N-buffer root).
            self._full_debt = self.retained_n() - 1
        return self._cache_draw

    def _banner_hole(self):
        """The rect (root) that the banners up, a notice (256) and a
        notification (2048), take with their shadows, where they ride: they
        stand as every buffer has them while the page's frames under them
        are copied onto the glass round it (`_page_onto`), so what moves on
        the page costs what it does with none. None where they do not: over
        anything but an app's page at 1:1 on a canvas of its own, or one
        that slides, the whole desk is drawn under them."""
        ws = self.ws
        win = self.windows.get("desktop")
        p = ws.run.player
        if (win is None or win.minimized or self.mode != "desktop" or not ws.run.app_window_canvas
                or ws.run.cart_frame is not None or self._player_view(win)[2] != 1
                or p.face.pan[0] or ws.screens.slide.over(p)
                or not hasattr(self.root_canvas, "blit_strip_rect")):
            return None
        hole = self._ban_rect
        hole[0] = hole[1] = hole[2] = hole[3] = 0
        for bit, r in ((256, ws.notices.notice_rect), (2048, ws.notices.note_rect())):
            if self.cache_sig & bit:
                if r is None:
                    return None
                _grow(hole, r[0] - _BAN_OUT, r[1] - _BAN_OUT, r[0] + r[2] + _BAN_OUT, r[1] + r[3] + _BAN_OUT)
        hole[2] -= hole[0]
        hole[3] -= hole[1]
        return hole

    def _still(self, ban=0):
        """No input, overlay, gesture or cursor asks this frame to change
        anything but a running game and the popover (the riding pause menu
        one, or a stopped run's riding card). The docked on-screen keyboard
        asks nothing while it is still and no game window reaches it: its
        pixels stay in every buffer (`Osk.still`)."""
        ws = self.ws
        rides = 578 if self._pause_rides() else 66
        if self.cache_sig & 16384 and ws.osk.still() and not self._keys_over_game():
            rides |= 16384
        rides |= ban
        return (not ws.frame_state.dirty and not ws.clock_due
                and (self.cache_sig & ~rides) == 0
                # FPS chip (bit 2), popover (64), the riding pause menu (512),
                # the still keyboard (16384), the banners that ride (`ban`)
                and (ws.cart_error is None or self._pause_rides())
                and self._drag is None and self._drag_armed is None
                and self._resize is None
                and not ws.cursor_drawn())

    def _keys_over_game(self):
        """Whether a shown game window reaches the docked on-screen
        keyboard's rows, which a quiet frame's repaint of it would cover."""
        top = self.ws.osk.rect[1]
        order = self.z_order
        for i in range(len(order)):
            win = self.windows[order[i]]
            if not win.minimized and win.kind == "desktop" and win.y + win.h > top:
                return True
        return False

    def _settled(self, still):
        """A still frame on the desk with nothing animating: what changes
        is the popover's, if anything."""
        return (still and self.mode == "desktop"
                and not self.ws.animating(1 / 60))

    def _calm(self):
        """...and the pointer neither moved nor is down (a press reaches
        content that marks nothing, §14.1): a full paint of such a frame
        changes nothing, so it brings one more retained buffer up to date."""
        ws = self.ws
        return not ws.ptr_changed() and not getattr(ws.pointer, "down", False)

    def _pop_holds_input(self):
        """The open system menu or riding pause menu takes every press: a
        tap outside closes it and reaches nothing, so a press or a release
        under it changes no content."""
        return ((self.ws.sysmenu.open and self._pop_cur is not None)
                or self._pause_rides())

    def debt_owed(self):
        """True while a retained buffer is behind the last change and the
        desk is calm: the console brings it now, while nothing waits on
        it, so the next change finds every buffer current and its popover
        or menu rides (a single-buffer root owes nothing)."""
        if not (self._full_debt > 0 and self._pop_n() > 1
                and self._settled(self._still()) and self._calm()):
            return False
        # ...and its frame would draw no window's content: it copies the
        # rows the last frame changed (`_RepeatLayer`), whatever the focused
        # window's buffer holds, or the focused one's buffer holds its page
        # under the look in force (§14.1's freeze).
        win = self.windows.get(self.focus_key) if self.focus_key is not None else None
        if win is None or win.minimized or win.kind == "desktop":
            return True
        if win._look_gen != self.ws.look.look_gen and not win._buf_stale:
            return False
        if win.buf is not None and not win._buf_stale:
            return True
        return (hasattr(self.root_canvas, "copy_last")
                and ("desktop" not in self.windows or self._game_held()))

    # -- closing and moving windows ---------------------------------------------

    def remove_kind(self, kind):
        """SURGICALLY remove one process from the back-stack -- the windowed
        close verb. The fullscreen tiers can only pop from the top (goto
        truncates everything above), but on a desktop closing one window must
        never take unrelated windows with it (the owner-reported bug: closing
        Make also closed Settings). The launcher root is never removable."""
        if self.stack.remove(kind):
            self.on_nav()

    def close_player(self):
        """Close the playtest window (its X, or the pause menu's Quit routed through
        ws.spine.exit_to_caller): remove ONLY the player from the stack, then hand
        focus back to the run CALLER's window when it's open (the Editor for a
        PLAY run) -- the launch-and-return contract, without collateral pops."""
        ws = self.ws
        win = self.windows.get("desktop")
        own = win is not None and win.own
        self.remove_kind("desktop")
        self.sync_windows()
        if own:
            self._editor_again()          # its Game tab back
        if (ws.returns.caller() == EDITOR
                and "menu" in self.z_order):
            self.move_focus("menu")
        ws.mark_dirty()

    def close_window_kind(self, kind):
        """Close one window by its process kind -- the console's windowed exit
        hook (_exit_to_caller / _exit_settings route here) and the title-strip
        X's dispatch: that window alone closes.

        A game's window closing is its run's exit, as the pause card's Quit
        is: the world released and its sound with it (`exit_to_caller`),
        back where it was launched from. The Editor's own playtest is the
        one run its window's X leaves running, as the Editor's Stop does:
        held behind the Editor, unheard, for its next Play.

        (#111) autosave-only: the strip X is an exit path like any other, so
        every persistent surface hard-commits here BEFORE its window/level pops
        -- otherwise a kid mid-idle-debounce who drags-closes the window (rather
        than using the app's own CLOSE/context-X) would silently lose the last
        edit."""
        ws = self.ws
        ws.mark_dirty()
        handed = self._handed if self.hands_back(kind) else None
        if handed is not None:
            self._handed = None
        ws.leave_surface(kind)
        if kind == "menu" and not ws.text.editing_theme:
            self._end_playtest()              # its playtest goes with it
        if kind == "desktop":
            win = self.windows.get("desktop")
            if win is not None and not win.own and ws.returns.caller() == EDITOR:
                self.close_player()
            else:
                ws.spine.exit_to_caller()
        elif kind in ws.procs.by_key:
            ws.procs.close(ws.procs.by_key[kind])
        else:
            self.remove_kind(kind)
        if kind == "menu":
            ws.forget_editor_pages()
            if not ws.text.editing_theme:
                ws.editor_closed()            # back where it was opened from
        if handed is not None:
            handed[3]()                       # the opener again, in this one's screen
            ow = self.windows.get(handed[2])
            if ow is not None and handed[1].saved is not None:
                self._full_in(ow, handed[1])
                self.move_focus(handed[2])

    def _close_window(self, kind):
        self.close_window_kind(kind)

    def _move_window(self, win, nx, ny):
        # No ws.frame_state.dirty here: the repaint is guaranteed by keeps_animating's
        # gesture leg + the pointer leg.
        # The content rect clamps it: a window may hang off the glass's left
        # or right edge with 40 columns still on the desk, and never crosses
        # a bar -- a side bar is a wall, as the top and bottom ones are.
        full = self.root_canvas
        fs = self._fs()
        dx, dy, dw, dh = self.desk_rect()
        lo = dx if dx > 0 else -win.w + 40 * fs
        hi = dx + dw - win.w if dx + dw < full.w else full.w - 40 * fs
        win.x = max(lo, min(nx, max(lo, hi)))
        win.y = max(dy, min(ny, dy + dh - 24 * fs))
