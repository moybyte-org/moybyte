# Map (grep -n a name to jump there):
#   EditorApp            the authoring app: a project across a tab ladder
#   EditorApp.set_tab    switch tab, building its editor
#   EditorApp.leave      PLAY: leave the tab, committing it
#   EditorApp.bar_zone   the head row lent to the bar: tabs or workspaces, UNDO/REDO, PLAY
#   EditorApp._activate_zone_tab  what a cell of the head row asks
#   EditorApp.save_tab   route one tab's commit to its owner
#   EditorApp.unsaved    the tabs that hold a change, all one save takes
#   EditorApp.refuse_edit  a read-only project's edit taken back, Make my own offered (`offer_own`)
#   EditorApp.open_theme  the theme mode: a theme package's Config
"""The EDITOR app (Stage 3 of docs/history/shell_ux_technical_plan_v1.md).

`EditorApp` is the console's authoring app: ONE app, opened on a `Project`, whose
tabs ARE the already-extracted editor layers -- the view ladder ordered gentlest
-> deepest (spec shell_ux_v1.md Section 6):

    Config -> Blocks -> Code -> Sprites -> Map -> Scene -> Music        [ PLAY ]

What EditorApp owns (moved verbatim out of Workstation): the current-tab state
(`EditorApp.tab`, the new single source of truth for the active view), the lazy
tab builders (the body of the old `set_menu_view` -- the CodeEditor/PaintEditor/
map/blocks/music builds), the per-tab landing entry points (`open`/`open_paint`/
`open_map`/`open_blocks`/`open_music`, the old `_open_*`), and the PLAY trigger
(`leave`, the old `_leave_menu`): commit the tab then run the cart.

`menu_view` is NOT deleted -- it becomes a projection. `EditorApp.tab` is the
source of truth for the active view; `Workstation.menu_view` stays the string-keyed
router's routing key as a forwarding shim over `EditorApp.tab` (the same trick
`ws.sheet` got in Stage 1), so the router keeps working unmodified. Stage 6 made the
WM back-stack the source of truth for `screen` and retired every PRODUCTION reader/
writer of the `screen` string (they ask the stack / call wm.goto now); `menu_view`
and `screen` are kept as faithful tested-surface projections (plan Section 6 keeps
these shims deliberately -- the future OS-arch capability track is the removal list).

Boundary (Section 1.2): this app switches the tabs' DATA access onto the injected
`Project`, NOT the draw toolkit. The shared UI plumbing (`_glyph`, layouts, pointer,
the achievements tracker, the editor layer instances) stays reached
through the `ws` back-reference the plan keeps for Stages 2-6; only the tabs' data
reach-through moves to `Project`. The tab layer INSTANCES (code_layer/paint_layer/
map_ui/block_ui/music_ui/cards_layer) still live on `ws` and stay the router's
content layers; EditorApp coordinates the tab state + builds their editor cores.

Canonical home is runtime/; build.sh stages a copy into the firmware modules/ tree
so the device freezes it (same pattern as project.py/player.py). It stays a leaf --
NAMES/_in aren't needed (it reaches the toolkit through `ws`), and CodeEditor/
PaintEditor are imported from the shared editor cores (the same bare-or-package
fallback console.py uses: bare names on the device / once host_app has aliased them,
`runtime.X` when a test loads this module directly) -- PaintEditor at the paint
tab's first build, so the shell's start does not load the paint/map cores.
"""

from editors_code import CodeEditor
from bar_layer import ZoneLook
import ui_draw as _ui_draw
from project_store import errno_of, store_why

# The hint Junior's Play shows over the game full screen, by the input in use
# (`ui_draw.input_kind`), for JUNIOR_BACK_HINT_MS. A pad's way out is the
# console's key and its pause card; touch alone has none during play
# (docs/shell_ux_v1.md section 9), so it gets no hint.
JUNIOR_BACK_HINT = {"keys": "Esc to go back", "tdeck": "Esc to go back",
                    "pad": "Start for the menu"}
JUNIOR_BACK_HINT_MS = 4000


# The Editor's head row -- the tabs (on the desk, the workspaces), UNDO, REDO
# and PLAY -- is a `uitree` page (runtime/editors/editor_ui.py) lent to the
# shell's bar, which the bar's zone replays (`EditorApp.bar_zone`); its actions
# land here in `_activate_zone_tab` as these sentinels, a tab's name or a
# workspace's "ws:KEY".
#
# SAVE is GONE (#111, owner decision 2026-07-21): autosave is the only model now --
# an idle-typing debounce commits mid-edit, and every hard exit (PLAY, a
# window/context-X, a workspace swap, going home) hard-commits every tab that
# holds an edit via save_current() -- the exact verb the SAVE icon used to dispatch, now
# called automatically instead of from a tap. A TAB SWITCH owes its commit instead
# of taking it (#154, commit_later): the switch is not a boundary, so the frame
# that paints the destination pays. See
# set_tab/leave below and the exit-path call sites in console.py/wm_windowed.py.
#
_ZONE_UNDO = "\x00undo"          # sentinel: UNDO -> ws.history.undo() (#88)
_ZONE_REDO = "\x00redo"          # sentinel: REDO -> ws.history.redo() (#88)
_ZONE_STOP = "\x00stop"          # sentinel: Stop, while a playtest runs (D-23)
_ZONE_RESTART = "\x00restart"    # sentinel: Restart, beside it
_OPENS = ("cards", "blocks", "code", "paint", "map", "scene", "music")   # the tabs
_HAS_OPENS = tuple((t, "has_" + t) for t in _OPENS[1:])     # (a tab, the state that offers it)

# The tabs save_tab() can route a commit to -- and the only ones commit_later
# will owe. The theme mode's tab commits through its ThemeDoc
# (runtime/editors/theme_editor.py), so it is not a tab here.
COMMIT_TABS = _OPENS
# Every item the head row lends the bar on a handheld (editor_ui.py), as
# (`_activate_zone_tab`'s name, its icon): the tabs, undo, redo and Play.
ZONE_ITEMS = (("cards", "edit"), ("blocks", "blocks"), ("code", "code"), ("paint", "paint"),
              ("map", "map"), ("scene", "scene"), ("music", "music"),
              (_ZONE_UNDO, "undo"), (_ZONE_REDO, "redo"), (None, "run"))

# The `ws` attribute holding each tab's layout owner -- the object whose
# `relayout(w, h, fs, cs)` rebuilds that tab's geometry from the live canvas
# (EditorApp._relayout_tab). The Code tab is absent because ws itself owns the
# CodeLayout handle (see code_layer.py's boundary note); "cards" is here because
# the Config tab has a layout like any other.
_TAB_LAYOUT_UI = {
    "cards": "cards_layer",
    "blocks": "block_ui",
    "paint": "paint_layer",
    "map": "map_ui",
    "scene": "scene_ui",
    "music": "music_ui",
    "theme_config": "theme_config_layer",
}
# The tabs whose file a tier's run is never handed, by tier (`_tier`): an
# edit there is one Play ignores, so the Editor offers none of them
# (`EditorApp._offers`). A wasm run reads the sheet, the map, the sounds and
# `config.json` through its imports, and no import reads scenes; a native
# (ELF) run is handed none of them (docs/os_2026-11/tiers.md section 1).
# "mine" is the Config tab's Make it mine cards.
_UNREAD = {"wasm": ("scene",), "elf": ("paint", "map", "scene", "music", "mine")}
# What the Editor says over a read-only project's edit (`refuse_edit`): a
# shipped cart its manifest flags is looked inside, and changed only as the
# user's own copy.
SHIPPED_TITLE = "This is a Moybyte cart"
SHIPPED_LINE = "Make your own copy to change it."

# ...and where something else wrote the open game's files (`files_moved`).
MOVED = "The game changed"
MOVED_SHOWN = "The Editor shows the new one."
MOVED_LINE = "Something else changed this game"
MOVED_ROWS = ("Keep mine", "Keep the new one, lose mine")


def _tier(cart):
    """The tier `cart` runs on, as `_UNREAD` keys it: `elf` for a native
    cart, else its runtime (a compiled cart's native module is handed what
    its wasm one reads, runtime/run/elf_run.py's game_data)."""
    if cart.get("native") and cart.get("runtime") != "wasm":
        return "elf"
    return cart.get("runtime") or "python"


# The theme mode's tab (runtime/editors/theme_editor.py's TAB_CONFIG).
THEME_TABS = ("theme_config",)


def _te():
    """runtime/editors/theme_editor.py, imported at the theme mode's first use."""
    import theme_editor
    return theme_editor

from editor_panes import WORKSPACES as _WORKSPACES, HOME_TAB as _HOME_TAB
import moy_carts as _carts
import layout_base as _lb
import ui_draw as _ui_draw


class _HeadDamage:
    def __init__(self, ws):
        self.ws = ws

    def all(self):
        self.ws.mark_dirty()


def _owned(fn):
    """`fn` on the run of the cart the Editor has open (`EditorApp.served`)."""
    def call(self, *a, **k):
        return self.served(fn, self, *a, **k)
    return call


class EditorApp:
    """The authoring app: a project opened across a tab ladder + PLAY. Holds a `ws`
    back-ref (the shared draw toolkit + services seam every surface uses) and the
    injected `Project`. `tab` is the source of truth for the active view; Workstation
    projects `menu_view` onto it. The methods are the old `set_menu_view`/`_open_*`/
    `_leave_menu` bodies, moved verbatim with `self.` data reads left reaching `ws`."""

    def __init__(self, ws, names=None):
        self.ws = ws
        self._NAMES = names
        self.project = None           # the open cart's workspace (set by open())
        # Another cart's run came in front of it, and what its saves have
        # still to come is not known to be done (`HistoryRouter.idle_tick`).
        self.owes = False
        # The projects it let go of with a change the store refused, each
        # whole in RAM till its save is made, its game is deleted or the
        # console restarts: what opens the game again opens that one (`held`).
        self.waiting = []
        # Stage 4 (#46 zoned bar): bumped whenever the active tab ACTUALLY changes --
        # the ONLY thing that varies in the Editor's lent left zone (which icon is
        # highlighted). BarLayer folds this into its cache key so the zoned strip
        # re-renders on a real tab switch and never per frame. Set BEFORE `self.tab`
        # below, since the `tab` setter reads it (mirrors Launcher.__init__'s
        # zone_gen-before-sel ordering).
        self.zone_gen = 0
        self._code_seen = None          # `_code_is_src`'s last: (editor, edits, source, same)
        # E-02: a map, scene or code edit waits for the next Play (the run
        # reads its own map and scenes, `ProjectStore.play_world`); Restart
        # wears a dot while one made during the playtest waits. A scene or
        # code edit made in a desk pane other than the one Play leaves owes
        # the next Play a fresh start (`start_owed`, its tabs).
        self.restart_owed = False
        self.start_owed = ()
        self._tab_was = None    # the tab another cart's opening closed (`put_by`)
        self.asked = None       # the files the person is asked about, whose change stays (`files_moved`)
        # The theme mode (runtime/editors/theme_editor.py): the theme package open in
        # place of a cart (a ThemeDoc, else None), where Done returns to, and
        # the tab the Editor held before it.
        self.theme = None
        self.theme_left = None      # the theme mode's text the store refused, as it was left (`waiting`'s like)
        self._theme_back = None
        self._theme_was = None
        # A tab the last zone tap opened (the ladder's or the theme mode's):
        # the bar's keys then go down into it (`BarLayer.focus_keys`).
        self.zone_opened = False
        # Editor Junior (runtime/editors/junior.py): whether it is open; the
        # carts this session left it for the full Editor through a tab or a
        # grey tile, by path (`_full`: their manifests still ask for Junior);
        # and the open cart's manifest `editor` field as (path, field), read
        # as the cart opens and kept as Grow and Back to Junior write it.
        self.junior = False
        self._way = None            # its small screen's Play (`way`)
        self._full = set()
        self._editor = (None, None)
        self._junior_full = None    # the game window Junior's Play put full screen
        self.tab = "cards"            # active view -- ws.menu_view projects onto this:
                                      # "cards" | "code" | "paint" | "map" | "blocks"
                                      # | "music" | "theme_config"

    # -- the active tab (a self-defending property, Stage 4 review fix) -----------
    #
    # `tab` bumps zone_gen on every ACTUAL change, regardless of the write site --
    # set_tab, the ws.menu_view setter, _open_workspace all
    # assign `.tab`/`ws.menu_view` DIRECTLY -- so BarLayer's strip-cache key can trust
    # zone_gen instead of any writer remembering to bump it (mirrors Launcher.sel).
    # Idempotent writes (set_tab called with the current tab) don't bump, so the zoned
    # strip never re-renders on a no-op tab switch.
    @property
    def tab(self):
        return self._tab

    @tab.setter
    def tab(self, value):
        if value != getattr(self, "_tab", None):
            self.zone_gen += 1
            # Stage 6c: a real tab switch keeps screen == "menu" but resolves
            # _content_layer to a different tab, so tell the WM its memoized layer stack
            # is stale (the content layer identity would catch it too, but signalling
            # here keeps every content-change on the WM -- the memo's single owner).
            wm = getattr(self.ws, "wm", None)
            if wm is not None:
                wm.note_content_change()
        self._tab = value

    # -- open the editor on a project (spec Section 4/Section 6: Config-first) -----

    def open(self, project):
        """Open the Editor on `project` at the gentlest rung it has (spec
        Section 6): Config's "Make it mine" cards when the cart exposes an edit
        schema, else Blocks for a program made of blocks and not graduated,
        else the code editor. A cart whose MANIFEST is broken lands on Config
        whatever its (unreadable) schema says: that tab is where the break is
        reported and where the file that caused it is offered."""
        if project is not self.project:
            self.restart_owed, self.start_owed = False, ()      # the game's before it
            self._put_aside()
            self.asked = None
        self.project = project
        self._tab_was = None
        if not project.unsaved:
            project.look()
        ws = self.ws
        h = project.cart.get("h") if project.cart else None
        if h and ws.history.store.writable() and not project.read_only:
            project.journal_follow(h)       # here, where the kid waits for the page anyway
        project.open_made_code()
        self._drop_theme()
        if project.unsaved:             # as it was left, the store's answer and all
            self.files_moved()
            ws.history.again()          # the next pause tries it again
        ws.wm.activate("menu")   # Stage 6e: spawn/return the Editor on the back-stack
        # Another cart may ladder differently (a compiled cart without `src/`
        # has no Code tab), so the lent zone repaints whatever tab it lands on.
        self.zone_gen += 1
        c = ws.cart
        ws.text.set_menu_view("cards" if (c.get("edit") or c.get("broken")) else
                              "blocks" if (c.get("blocks") and not c.get("graduated")
                                           and self._offers("blocks")) else
                              "code")
        if self.junior_for():
            self.enter_junior()
        elif self.junior:
            self._junior_off()

    def open_paint(self):
        ws = self.ws
        ws.wm.activate("menu")   # Stage 6e: spawn/return the Editor on the back-stack
        ws.paint_status = None
        ws.text.set_menu_view("paint")

    def open_map(self):
        ws = self.ws
        ws.wm.activate("menu")   # Stage 6e: spawn/return the Editor on the back-stack
        ws.map_ui.on_open()          # fresh gesture/zoom state (#37)
        ws.text.set_menu_view("map")
        # Open with the camera at the top-left so the whole map shows at the default
        # (fit-both) zoom with zero panning. set_menu_view builds the MapEditor.
        if ws.map_ui.mapedit is not None:
            ws.map_ui.mapedit.cam_x = 0
            ws.map_ui.mapedit.cam_y = 0

    def open_blocks(self):
        ws = self.ws
        ws.wm.activate("menu")   # Stage 6e: spawn/return the Editor on the back-stack
        # NB: don't pre-clear blk_status here -- set_menu_view("blocks") sets the
        # "CODE LOCKED" notice when it builds the editor in protected mode, and
        # clearing it after would hide the data-loss guard's message.
        ws.text.set_menu_view("blocks")

    def open_scene(self):
        """Open the scene placement editor (#85 Stage 2): the WYSIWYG placed-
        actor view over the cart's default scene. Mirrors open_map -- reset
        gesture/zoom state, then build via set_menu_view("scene")."""
        ws = self.ws
        ws.wm.activate("menu")   # Stage 6e: spawn/return the Editor on the back-stack
        ws.scene_ui.on_open()        # fresh gesture/zoom/props state
        ws.text.set_menu_view("scene")
        # Open with the camera at the world origin so the game viewport's frame
        # shows immediately (screen-space carts place inside it, no panning).
        if ws.scene_ui.sceneedit is not None:
            ws.scene_ui.sceneedit.cam_x = 0
            ws.scene_ui.sceneedit.cam_y = 0

    def open_music(self):
        """Open the music/sound editor (#50): a tracker-style step grid over the
        cart's AudioBank. Mirrors open_map -- a preview still playing stops (the
        run's own music, held behind the Editor, is left to it), then the
        editor is built via set_menu_view("music")."""
        ws = self.ws
        ws.wm.activate("menu")   # Stage 6e: spawn/return the Editor on the back-stack
        if ws.music_ui.music_preview is not None:
            ws.music_ui._stop_music_preview()
        ws.text.set_menu_view("music")

    # -- Editor Junior (runtime/editors/junior.py) ---------------------------------------

    def _path(self):
        cart = self.ws.cart
        return cart.get("path") if cart is not None else None

    def junior_for(self):
        """Whether the open cart opens in Editor Junior: its manifest asks
        (`"moybyte": {"editor": "junior"}`), Junior can take it
        (`_junior_takes`), and this session has not left Junior for the full
        Editor on it."""
        path = self._path()
        if path is None or self.theme is not None or not self._junior_takes():
            return False
        return self._editor_field(path, fresh=True) == "junior" and path not in self._full

    def forget(self, path):
        """The cart at `path` goes: the next one made has its folder, and
        opens as a new one does."""
        self._full.discard(path)
        if self._editor[0] == path:
            self._editor = (None, None)

    def _junior_takes(self):
        """Whether Junior can take the open cart: its blocks are Python, are
        there where its code is, and have not graduated, it is the user's to
        change, and the Editor is on a desk's metrics or on a handheld's whole
        glass (a small window holds neither Junior)."""
        ws = self.ws
        return ((_lb.metric_class() == _lb.DESK or not ws.wm.desk_open())
                and not ws.run.project.read_only
                and not ws.cart.get("graduated") and ws.text.takes_blocks()
                and (ws.cart.get("blocks") is not None or not ws.text.cart_has_handwritten_code()))

    def junior_host(self):
        """What shows Editor Junior here: the desk Editor's workspace, else
        the handheld's surface (runtime/editors/junior_small.py)."""
        ws = self.ws
        desk = ws.editor_desk
        return desk if desk is not None else ws.junior_layer

    def _junior(self):
        """The Junior that is open, None while none is."""
        ws = self.ws
        host = ws.built_editor_desk
        if host is None:
            host = ws.built("junior_layer")
        return host.junior if self.junior and host is not None else None

    def _junior_hush(self):
        if self._junior() is not None:
            self.junior_host().junior_hush()

    def _editor_field(self, path, fresh=False):
        """The manifest's `editor` field of the cart at `path` ("junior",
        "grown" or None): read from the store as the cart opens (`fresh`) or
        when the path is not the one read last."""
        if fresh or self._editor[0] != path:
            self._editor = (path, self.ws.with_sd(lambda: _carts.editor_of(path)))
        return self._editor[1]

    def _set_editor(self, path, field):
        if not self.project.read_only:
            self.ws.with_sd(lambda: _carts.set_editor(path, field))
        self._editor = (path, field)

    def enter_junior(self):
        """Editor Junior shown: on a desk its workspace in the Editor's
        window, the window maximised, and the playtest running in its frame
        with the keys left here; on a handheld its surface, the whole
        screen's. The Blocks tab is the Editor's (its undo, its save)."""
        ws = self.ws
        self.junior = True
        self._full.discard(self._path())
        self.junior_host().junior_shown(True)
        ws.wm.note_content_change()
        self.set_tab("blocks")
        self.junior_host().junior_view().opened()
        wm = ws.wm
        win = getattr(wm, "windows", {}).get("menu")
        if win is not None and win.saved is None and hasattr(wm, "toggle_max"):
            wm.toggle_max(win)
        self.zone_gen += 1
        ws.bar_layer.invalidate()
        self.junior_run()

    def junior_run(self):
        """The playtest in Junior's frame, where none runs (the cart as
        edited, the keys left in the Editor). A handheld's Junior has no
        frame: its Play is the game's screen."""
        ws = self.ws
        if not self.junior or self.playing() or ws.cart_error is not None \
                or ws.editor_desk is None:
            return
        if "desktop" in getattr(ws.wm, "windows", {}):
            return                      # a game of its own still plays (Play's)
        self.leave(keys=False)
        wm = ws.wm
        if hasattr(wm, "sync_windows"):
            wm.sync_windows()               # the run's window made, the keys left here
            wm.move_focus("menu")

    def _junior_off(self):
        ws = self.ws
        self._junior_hush()
        self.junior = False
        self.junior_host().junior_shown(False)
        ws.wm.note_content_change()
        self.zone_gen += 1
        ws.bar_layer.invalidate()

    def leave_project(self):
        """Another workspace takes the place of the Editor's: Junior was the
        cart's that was open, and only an opening (`open`) shows it on one."""
        if self.junior:
            self._junior_off()

    def leave_junior(self, tab="blocks", block=None):
        """The full Editor on the open cart, from Junior: on tab `tab`, or
        on the Blocks tab at `block` (a grey tile's). Its manifest is left
        asking for Junior; the full Editor's band offers the way back."""
        self._full.add(self._path())
        self._junior_off()
        self.set_tab(tab)
        if block is not None:
            self.select_block(block)

    def select_block(self, block):
        """The Blocks tab's cursor on `block`, its thing's scripts shown."""
        be = self.ws.block_ui.blocks_ed
        if be is None:
            return
        import junior_rules
        key = junior_rules.page_of(be.program, block)
        be.set_target(None if key in (None, junior_rules.LEVEL) else key)
        be._select_block(block)

    def grow_junior(self):
        """Grow: the manifest's `editor` field "grown", the cart open in the
        full Editor where Junior was (`Junior.grown_at`): on Blocks at the
        rule last touched, or from Music on the Music tab with the song."""
        path = self._path()
        if path is None or not self.junior:
            return
        tab, at = self.junior_host().junior_view().grown_at()
        self.save_current()
        self._set_editor(path, "grown")
        if tab == "music":
            self.leave_junior(tab="music")
            self.select_song(at)
        else:
            self.leave_junior(block=at)
        self._full.discard(path)

    def select_song(self, t):
        """The Music tab's song view on track `t`."""
        me = self.ws.music_ui.musicedit
        if me is None:
            return
        me.view = me.SONG_VIEW
        me.track_idx = t
        me.slot = 0
        me._clamp()

    def junior_band_shown(self):
        """Whether the full Editor shows Junior's band (`junior_band`), the
        cheap half: no program read. A cart left this session for the full
        Editor shows it, and a grown cart (its manifest's `editor` field
        "grown") in any session Junior can take it."""
        path = self._path()
        return (path is not None and not self.junior and self.theme is None
                and (path in self._full or self._editor_field(path) == "grown")
                and self._junior_takes())

    def junior_band(self):
        """The full Editor's band on a cart Junior was left for (this
        session, or by Grow in any): (Back to Junior offered, the block
        Junior has no tile for or None); None where there is no band."""
        if not self.junior_band_shown():
            return None
        if self._path() in self._full:
            return (True, None)
        be = self.ws.block_ui.blocks_ed
        if be is None:
            return (True, None)
        import junior_rules
        bad = junior_rules.unreadable(be.program)
        return (bad is None, bad)

    @staticmethod
    def junior_off(bad):
        """Why Back to Junior is off: `bad`, the block it has no tile for."""
        import blocks_catalog
        t = bad.get("t") if isinstance(bad, dict) else None
        word = blocks_catalog.block_label({}, bad).split("{")[0].strip() if t else "a block"
        return "\"%s\" has no tile in Junior." % word

    def to_junior(self):
        """The handheld's Back to Junior, on the bar and the Config tab:
        Junior, or the block it has no tile for shown on the Blocks tab."""
        band = self.junior_band()
        if band is None or self.back_to_junior():
            return
        self.set_tab("blocks")
        self.select_block(band[1])
        self.ws.notices.notice("Back to Junior is off", self.junior_off(band[1]), "warn")
        self.ws.mark_dirty()

    def back_to_junior(self):
        """Back to Junior: the manifest asks for it again and Junior opens,
        while Junior can read every line."""
        band = self.junior_band()
        if band is None or not band[0]:
            return False
        path = self._path()
        self.save_current()
        if self._editor_field(path) == "grown":
            self._set_editor(path, "junior")
        self._full.discard(path)
        self.enter_junior()
        return True

    def junior_keys_back(self):
        """Esc or B while Junior's game holds the keys in its frame: the keys
        back to the editor (README "The make-and-test loop"). True where so."""
        if not self.junior:
            return False
        wm = self.ws.wm
        if not (getattr(wm, "docked", None) and wm.docked("desktop")
                and wm.input_holder() == "desktop"):
            return False
        wm.move_focus("menu")
        self.ws.mark_dirty()
        return True

    def junior_play(self):
        """Junior's Play: the game full screen from the level it is on, in
        a window of its own, the keys its own. It runs a frame behind its
        press, and not where home was pressed in that frame."""
        if not self.junior:
            return
        self._junior_hush()
        ws = self.ws
        wm = ws.wm
        win = getattr(wm, "windows", {}).get("desktop")
        if win is None or not hasattr(wm, "dock"):
            self.leave()
            way = self.way()
            if way is not None:
                way.tell()
            return
        wm.dock("desktop", None)
        if win.saved is None:
            wm.toggle_max(win)
        win.own = True
        self._junior_full = win
        wm.bring_to_front("desktop")
        wm.move_focus("desktop")
        hint = JUNIOR_BACK_HINT.get(_ui_draw.input_kind())
        if hint is not None:
            ws.notices.notice(hint, "", "back", JUNIOR_BACK_HINT_MS)
        ws.mark_dirty()

    def way(self):
        """The way back to Junior from its Play on a small screen
        (junior_way.Way), None but while that game is up."""
        ws = self.ws
        if not (self.junior and ws.built_editor_desk is None and ws.wm.top_is_player()
                and self.project is ws.run.project):
            return None
        if self._way is None:
            from junior_way import Way
            self._way = Way(self)
        return self._way

    def junior_select_start(self):
        """Select+Start on a small screen: Junior's Play, and back from it.
        True where it was either."""
        if self.junior_full_back():
            return True
        if not self.junior or self.ws.built_editor_desk is not None or not self.ws.wm.top_is("menu"):
            return False
        self.ws.defer(self.junior_play)
        return True

    def junior_runs(self):
        """Whether Junior's game runs: the playtest in its frame, or its
        Play full screen, in a window of its own or on a desk with none."""
        if self.playing():
            return True
        wm = self.ws.wm
        if not hasattr(wm, "dock"):
            return wm.top_kind() == "desktop"
        win = wm.windows.get("desktop")
        return win is not None and win is self._junior_full and win.own

    def _junior_watch(self, dt):
        """Each tick of the game Junior runs, in its frame and in its Play
        full screen alike: Junior follows its level and its hints read it
        (docs/junior_learning_2026-12.md §4.1). A tick's and not a draw's,
        for Junior draws only as something on its page changes."""
        j = self._junior()
        if j is not None and self.junior_runs():
            j.watched(dt)
            way = self.way()
            if way is not None:
                way.tick()

    def junior_full_back(self):
        """Esc over the game Junior's Play put full screen: the game back in
        Junior's frame and the keys the Editor's, with no pause card (owner,
        2026-12-01: "Esc should quit immediately"). Every other full-screen
        game keeps the console's exit model: Esc and the console's key
        pause it. A small screen's Play ends, Junior under it. True where so."""
        way = self.way()
        if way is not None:
            way.quiet()
            self.ws.pause.dismiss()
            self.ws.reset_canvas_state()
            self.ws.spine.exit_to_caller()
            return True
        wm = self.ws.wm
        win = getattr(wm, "windows", {}).get("desktop")
        if win is None or win is not self._junior_full:
            self._junior_full = None
            return False
        if not (self.junior and win.own and wm.input_holder() == "desktop"):
            return False
        self._junior_full = None
        win.own = False
        if win.saved is not None:
            wm.toggle_max(win)
        wm.move_focus("menu")           # the desk docks the playtest in its frame again
        self.ws.mark_dirty()
        return True

    # -- the theme mode (runtime/editors/theme_editor.py) ----------------------------------

    def open_theme(self, doc, back):
        """Open the Editor on a theme package (`doc`, a ThemeDoc) in place of
        a cart: its Config tab, nothing a cart has. A cart's tab
        the Editor held is written first. Done returns to `back`, the
        back-stack kind Edit theme… was opened from."""
        ws = self.ws
        if self.theme is None:
            if self.project is not None and self.project is ws.run.project:
                self.save_current()
            self._theme_was = self.tab
        self.theme, self.theme_left = doc, None
        self._theme_back = back
        ws.editor = doc.ed
        ws.history.drop_code_history()
        ws.wm.activate("menu")
        desk = getattr(ws, "built_editor_desk", None)
        if desk is not None:
            desk.theme_shown(True)
        self.zone_gen += 1
        self.theme_tab("theme_config")
        if not doc.clean():
            ws.history.again()          # refused before: the next pause tries it again

    def refused_theme(self):
        """The theme's text the store refused, the open one's (written first)
        or the one the theme mode was left with, else None."""
        doc = self.theme
        if doc is not None:
            doc.commit()
        else:
            doc = self.theme_left
        return None if doc is None or doc.clean() else doc

    def theme_tab(self, tab):
        """The theme mode's tab `tab` shown, the keyboard in text mode."""
        ws = self.ws
        doc = self.theme
        if doc is None:
            return
        ws.mark_dirty()
        self.tab = tab
        self.build_tab(tab)
        desk = self._desk()
        if desk is not None:
            desk.follow()
        else:
            self._relayout_tab(tab)
        ws.bar_layer.invalidate()

    def close_theme(self):
        """Done (the bar's ‹, K, Esc, B): the theme written, the Editor
        back to where Edit theme… was opened from."""
        if self.theme is None:
            return
        back = self._theme_back
        self._drop_theme()
        ws = self.ws
        ws.mark_dirty()
        if back is not None and back != "menu":
            ws.wm.goto(back)
        else:
            ws.home.land()

    def _drop_theme(self):
        """Leave the theme mode where it is open: its text hard-committed (one
        the store refused is kept, `theme_left`), the Editor's buffer and tab
        its own again."""
        doc = self.theme
        if doc is None:
            return
        ws = self.ws
        doc.commit()
        if not doc.clean():
            self.say_unsaved()
            doc.draft = True            # beside the theme, which may change before it is opened again
            self.theme_left = doc
        self.theme = None
        if ws.editor is doc.ed:
            ws.editor = None
        ws.history.drop_code_history()
        desk = getattr(ws, "built_editor_desk", None)
        if desk is not None:
            desk.theme_shown(False)
        self.tab = self._theme_was if self._theme_was not in (None,) + THEME_TABS else "cards"
        self._theme_was = None
        self.zone_gen += 1
        ws.bar_layer.invalidate()

    # -- tab builders (the old set_menu_view body, moved verbatim) -----------------

    def set_tab(self, view):
        """Switch the active tab, building the matching editor and toggling the
        keyboard between game (raw) and text (ASCII) modes. `EditorApp.tab` is the
        source of truth; ws.menu_view projects onto it."""
        ws = self.ws
        if not self.come_back():
            return
        ws.mark_dirty()             # sub-view change always repaints (#44)
        if view in THEME_TABS:
            self.theme_tab(view)
            return
        self._drop_theme()
        if ws.cart is not None and view in _OPENS and not self._offers(view):
            # A tab the cart has not got (`_offers`) opens its Config tab,
            # whose note says why.
            view = "cards"
        if view != self.tab and self.project is ws.run.project:
            # (#111) autosave-only: the OUTGOING tab still owes whatever it
            # holds (the exact verb the removed SAVE icon used to dispatch) --
            # commit_later takes the debt and the frame behind this switch pays
            # it. Reads self.tab BEFORE it's reassigned below, so the debt names
            # the right target. A same-tab call (view == self.tab, e.g.
            # open()'s landing set_menu_view) is a no-op here -- nothing
            # changed to commit. The
            # `self.project is ws.run.project` guard skips a stale/never-opened editor
            # (self.tab defaults to "cards" from __init__, meaningless if EditorApp.
            # open() was never actually called for the CURRENT project -- e.g. a
            # bare ws.text.set_menu_view("code") on a workspace opened via the RUN path,
            # never the Editor) -- without it a plain RUN followed by a direct
            # set_menu_view call would spuriously commit_config() a "cards" tab
            # that was never really open (confirmed by test_journal_wiring.py).
            #
            # The commit is OWED, not taken (#154): a dirty sprite tab charged
            # this tap 2.2s on the T-Deck before the new tab appeared, and a
            # switch is not a process boundary -- the data stays in RAM and the
            # project stays open, so nothing needs it on disk within the frame.
            self.commit_later()
        self.tab = view              # the `tab` setter bumps zone_gen on a real change
                                     # (Stage 4, #46: the lent zone's highlight moved)
        self.build_tab(view)
        desk = self._desk()
        if desk is None:
            self._relayout_tab(view)
        if view == "code":
            # the key that entered the tab types nothing, a re-entry too
            ws.input.spend_key()
        ws.ach.used(view)               # Toolbox Master counts code, paint and map

    def focus_tab(self, view):
        """The desk Editor moved the keys to the pane showing tab `view`
        (runtime/editors/editor_desk.py): the Editor's tab is it, built, with the
        keyboard's text mode -- and nothing is committed: moving focus
        between panes is no boundary (EDITOR_LAYOUT.md's frame)."""
        ws = self.ws
        self.tab = view
        self.build_tab(view)
        if view == "code":
            # the key that entered the tab types nothing, a re-entry too
            ws.input.spend_key()
        ws.ach.used(view)

    def _desk(self):
        """The desk Editor where it shows workspaces, else None."""
        desk = getattr(self.ws, "editor_desk", None)
        return desk if desk is not None and desk.active() else None

    def build_tab(self, view):
        """Build tab `view`'s editor over the open cart where it has none:
        what entering the tab needs before it draws (a desk workspace builds
        every pane it shows)."""
        ws = self.ws
        if view in THEME_TABS:
            if self.theme is not None:
                ws.editor = self.theme.ed
            return
        if view == "code":
            if ws.run.project.code_owed():
                ws.run.project.finish_code()
                ws.editor = None
            if ws.editor is None and ws.cart is not None:
                # WHICH script (SPEC.md 4, #89): `ws.code_file` is the Code tab's
                # file and defaults to main, so a one-file cart reads exactly as
                # it always did. `source_text` is the store's own reader, because
                # main's text travels as `src` and the others as the two lists.
                name = ws.text.code_file_name()
                ws.editor = CodeEditor(ws.carts_store.source_text(ws.cart, name) or "",
                                       cols=ws.code_layout.cols,
                                       rows=ws.code_layout.rows,
                                       clip=ws.clipboard)
                ws.text.code_home = (ws.editor, ws.cart.get("path"))
                ws.editor.read_only = self.code_read_only()
                ws.code_layer.reset()   # fresh keyboard-edge tracker for the new editor
                # A crash marker belongs to the FILE that raised. Marking line N
                # of whichever file happens to be open would put a red line on
                # somebody else's code -- and on a port the file that raises is
                # very often not the one the tab opens on.
                if ws.run.player.crash_line is not None \
                        and (ws.run.player.crash_file or name) == name:
                    # Opened after a runtime crash -> land on the line that raised.
                    ws.saves.mark_code_error(ws.run.player.crash_line - 1,
                                        (ws.cart_error or "crashed")[:32])
                else:
                    ws.code_err = None
                    ws.code_err_row = None
        elif view == "paint":
            if ws.paint is None and ws.sheet is not None:
                from editors_paint_map import PaintEditor
                ws.paint = PaintEditor(ws.sheet)
                ws.paint.put_flags = ws.run.project.put_flags
        elif view == "map":
            # Mirror the paint branch: build the MapEditor over the cart's TileMap
            # + sheet (both always exist after open()). Edits go into the Editor's
            # tilemap; a run takes them at the next Play (`play_world`, E-02).
            ws.map_ui.build()
        elif view == "scene":
            # Mirror the map branch: build the SceneEditor over the cart's
            # default scene (#85 Stage 2). Committed gestures sync into the live
            # widgets.Scenes, so a PLAY runs the freshest placement.
            ws.scene_ui.build()
        elif view == "blocks":
            # Build the BlockEditor over the cart's block program (#29), lazily --
            # see BlockEditorUI.build's docstring (block_editor_ui.py) for the
            # load-or-fresh + data-loss-guard rules (moved verbatim from here).
            ws.block_ui.build()
        elif view == "music":
            # Build the MusicEditor over the open cart's live AudioBank (#50): the
            # SAME bank the running cart plays through, so an edit is heard immediately
            # by the preview AND by the cart on resume. Edits go straight into that
            # bank; the tab-leave debt / a PLAY hard-commit persists it to
            # sounds.json (#111).
            ws.music_ui.build()

    def _relayout_tab(self, view):
        """Re-derive the entered tab's geometry from the live canvas.

        Every tab layout is a pure function of (canvas size, effective font scale),
        but the objects are shared singletons on `ws` that another path can leave
        bound to other geometry (#216), so whatever a tab inherits, it re-derives
        before it draws. It runs after the tab's editor is built, so the clamps
        inside each `relayout` see the live editor."""
        ws = self.ws
        if view == "code":
            ws.relayout_code()              # ws owns the CodeLayout handle
            return
        name = _TAB_LAYOUT_UI.get(view)
        owner = getattr(ws, name, None) if name else None
        if owner is not None:
            # BOTH scales (#203): a tab that re-derived on the font scale alone
            # would inset for an 18*fs bar and draw under the taller one an
            # opted-in board actually has.
            owner.relayout(ws.sys_canvas.w, ws.sys_canvas.h,
                           ws.look.effective_font_scale(),
                           ws.look.effective_chrome_scale())

    # -- PLAY: commit the tab, then run the cart (spec Section 2/Section 6) ---------

    def leave(self, restart=False, keys=True):
        """PLAY (spec Section 6): leave the current tab by RUNNING the cart. Commits/
        applies the tab's freshest edit, (re)starts the cart, and hands it to the
        Player -- recording SELF (the Editor) as the run caller (Stage 3b), so the
        cart's exit (the pause menu's Quit, quit()) returns to the
        Editor on THIS tab (spec Section 2's launch-and-return), not to the home root.
        This is the deliberate navigation-semantics change: today's implicit run-on-
        close returned to the launcher; PLAY returns to the Editor. `keys`
        False: a playtest already running beside the Editor runs again with
        the keys left where they are (`reload`)."""
        if self.theme is not None:
            return                   # the theme mode runs nothing
        ws = self.ws
        self.come_back(end=True)
        ws.mark_dirty()             # back to the desktop repaints (#44)
        if self.tab == "music" and ws.music_ui.music_preview is not None:
            ws.music_ui._stop_music_preview()   # don't let a preview leak into the cart resume
        # (#111) PLAY is a hard-commit trigger too -- autosave is the only model now
        # (no SAVE tap exists to rely on), so persist whatever the active tab holds
        # BEFORE running. Config is the one exception: it keeps its OWN commit below,
        # gated on a CLEAN _start() (a crash must not overwrite good config with a
        # half-applied edit) -- every other tab commits unconditionally, here.
        if self.tab != "cards":
            self.save_current()
        else:
            for t in self.unsaved():
                if t != "cards":
                    self.save_tab(t)
        owed = self.start_owed
        self.start_owed = ()
        # Returning to the desktop from the code editor must run whatever source is
        # in the editor now (the kid may have fixed a crash and kept typing, or just
        # edited and left), in the script it is of. Re-_start() so the FIXED cart
        # actually runs -- otherwise a previously-set cart_error would re-paint the
        # stale "crashed" panel and _update/_draw would stay None forever.
        if self.tab == "code" and ws.editor is not None and ws.cart is not None:
            _carts.set_source(ws.cart, ws.text.code_file_name(), ws.editor.text())
            ws.start()
        elif self.tab == "blocks":
            ws.block_ui.on_leave()
            # save_current() above just recompiled + committed cart["src"] (save_blocks);
            # re-run it so leaving the outline runs the freshest program, just like the
            # code editor does. (A refused save -- protected/graduated -- leaves src at
            # its last good state, so this re-runs THAT.)
            if ws.cart is not None:
                j = self._junior()
                if j is not None:       # Junior's game starts on its level (junior.py, "The level")
                    ws.run.player.config_over = {"level": j.start_level()}
                if self.junior:
                    ws.run.player.watch_next = self._junior_watch
                ws.start()
        elif self.tab == "scene":
            # Scenes are consumed ONCE at _init (#85 Variant A) -- a resumed cart
            # would never re-read scene(), so PLAY from the scene tab re-starts:
            # the fresh _init spawns the placement the kid just made (the editor
            # live-syncs each gesture into ws.run.project.scenes; Player.start copies them
            # for the run). Mirrors the blocks tab's re-run-on-leave.
            if ws.cart is not None:
                ws.start()
        elif self.tab == "cards":
            # PLAY on Config = the old GO (fix B retired that button): re-run the cart
            # with the freshly-tuned config AND persist config.json. Config binds at
            # _start (make_api), so a re-start is what makes card edits take effect;
            # save_tab commits what changed. Only persist on a clean
            # start so a crash doesn't overwrite config with a half-applied edit.
            if ws.cart is not None and ws.start():
                self.save_tab("cards")
        project = ws.run.project
        if ws.cart is not None and self.tab not in ("code", "blocks", "scene", "cards") \
                and (restart or owed or ws.run.player.pid is None or project.play_world()):
            ws.start()              # Restart, or a run that has ended: from the start, whatever the tab
        else:
            project.play_world()     # E-02: the Editor's map and scenes, where edited
        if self.restart_owed:
            self.restart_owed = False
            self.zone_gen += 1
        ws.spine.play(self, keys)   # PLAY: run the cart, caller = the Editor (Stage 3b)

    def step_tab(self, d):
        """The next (`d` 1) or the previous (-1) tab the cart offers, as
        the handheld ladder orders them: a tab's Q and E."""
        tabs = [t for t, _g in ZONE_ITEMS if t in _OPENS and self._offers(t)]
        if self.tab in tabs:
            self.set_tab(tabs[(tabs.index(self.tab) + d) % len(tabs)])

    def _offers(self, tab):
        """Whether the open cart has `tab`: the one rule for what the Editor
        offers, read by the ladder, the chips, `set_tab`, the desk's panes
        and workspaces and the Config tab's cards. A tab is offered only
        where the cart's run reads what it writes. Code: every cart whose
        main is text, and a compiled cart only when it ships `src/` (read
        only there, `code_read_only`). Blocks: a Python cart only, blocks
        compiling to Python. The asset tabs and "mine" (the Config tab's
        Make it mine cards, `config.json`): where its tier's run is handed
        that file (`_UNREAD`)."""
        ws = self.ws
        cart = ws.cart
        if cart is None:
            return True
        if tab == "code":
            return bool(ws.text.code_sources())
        if tab == "blocks":
            return ws.text.takes_blocks()
        return tab not in _UNREAD.get(_tier(cart), ())

    def code_read_only(self):
        """Whether the Code tab shows the open cart's code to read and takes
        no edit: a compiled cart's `src/`, which Play never reads (its module
        is rebuilt from it on a computer, `moy app build`)."""
        cart = self.ws.cart
        return cart is not None and _carts.is_compiled(cart)

    def missing_note(self):
        """The Config tab's line saying why the open cart has fewer tabs
        (`_offers`), or None where it has them all."""
        if not self._offers("paint"):
            return _ui_draw.s("editor.no_assets")
        if not self._offers("scene"):
            return _ui_draw.s("editor.no_scenes")
        return None

    def workspaces(self):
        """The desk's workspaces the open cart has: Settings always, each
        other where its home tab is offered, as the handheld's ladder
        offers its tabs (Blocks on every Python cart)."""
        out = []
        for k, label, kind in _WORKSPACES:
            home = _HOME_TAB[k]
            if home == "cards" or self._offers(home):
                out.append((k, label, kind))
        return out

    def _zone_scale(self):
        """The scale the shelf zone is laid out on: the FONT scale, which is also
        what `ui.tab_row`/`ui.button` read off the canvas when they draw into it.

        It used to be derived from the lent rect's height (`rect[3] // 16`), the
        same number until #203 gave chrome its own scale -- after which the Guition
        laid the ladder out at cs 2 and DREW it at fs 1, so a tap on the CODE chip
        opened Blocks. The width stays on the font scale rather than the tap-target
        one because the zone the bar can lend holds two of the seven chips at cs 2,
        and the ladder is the only way to reach a tab on a board with no keyboard:
        a chip that is off the bar cannot be tapped at all. What the chrome scale
        does give every chip is the band's full HEIGHT, which is the axis a finger
        aiming at a row of them misses in."""
        return max(1, self.ws.layout.fs)

    def tab_box(self, tab):
        """Where tab `tab`'s chip is on the bar, (x, y, w, h) on the system
        canvas -- what the Code tab's scripts menu hangs from -- or None
        where the bar shows no chip for it (the desk's workspaces)."""
        if self._desk() is not None or self.theme is not None:
            return None
        bl = self.ws.bar_layer
        got = bl.cell("menu", "zone")
        if got is None:
            return None
        bar = got[0]
        zone = bl.lent_zone("menu", bar)
        if zone is None:
            return None
        r = self._head().box("tab", tab, zone)
        if r is None:
            return None
        return (bar[1][0] + r[0], bar[1][1] + r[1], r[2], r[3])

    def _activate_zone_tab(self, tab):
        ws = self.ws
        if tab is not None and tab.startswith("ws:"):
            desk = self._desk()
            if desk is not None:
                desk.switch(tab[3:])
                self.zone_gen += 1
            return True
        if tab == "words":
            desk = self._desk()
            if desk is not None and self.junior:
                j = desk.junior_view()
                j.words = not j.words
                ws.mark_dirty()
            return True
        if tab == "grow":
            self.grow_junior()
            return True
        if tab == "to_junior":
            self.to_junior()
            return True
        if tab == "help":
            return self.help()
        self.zone_opened = tab in _OPENS
        if tab == "cards":
            ws.text.set_menu_view("cards")
        elif tab == "code" and self.tab == "code" and ws.menu_view == "code":
            ws.code_layer.open_scripts()   # the tab tapped again: the cart's scripts
        elif tab == "code":
            ws.text.set_menu_view("code")
        elif tab == "paint":
            ws.text.open_paint()
        elif tab == "map":
            ws.text.open_map()
        elif tab == "scene":
            ws.text.open_scene()
        elif tab == "blocks":
            ws.text.open_blocks()
        elif tab == "music":
            ws.text.open_music()
        elif tab == _ZONE_UNDO:   # UNDO (#88): the shared journal walk, any tab
            ws.history.undo()
            self.owe_restart(self.tab)
        elif tab == _ZONE_REDO:   # REDO (#88)
            ws.history.redo()
            self.owe_restart(self.tab)
        elif tab == _ZONE_STOP:   # Stop: the playtest's window closes (D-23)
            ws.wm.close_player()
        elif tab == _ZONE_RESTART:
            ws.defer(self.restart)
        else:                     # PLAY (tab is None)
            # #184: deferred -- the hard-commit (#154, seconds on a dirty
            # asset tab) + compile + exec + first-world build run behind the
            # next painted frame (LOADING toast), never inside the bar tap
            # that asked for them.
            ws.defer(ws.text.leave_menu)
        return True

    # -- the head row: a `uitree` page lent to the bar (editor_ui.py) -----------

    _head_zone = None    # the head row's zone (`bar_zone`), made on first ask
    _head_got = None     # what `head_sync` last offered the head row
    _HEAD_TAB = {"undo": _ZONE_UNDO, "redo": _ZONE_REDO, "play": None,
                 "restart": _ZONE_RESTART, "stop": _ZONE_STOP}

    @property
    def bar_zone(self):
        """The bar's zone: the head row's page replayed
        (`uitree_editor.BarZone`) in the bar's look for a lent row
        (`bar_layer.ZoneLook`), this app its host; on the desk its
        workspaces in the tabs' place."""
        return self._head()

    def _head(self):
        z = self._head_zone
        if z is None:
            import editor_ui
            import uitree_editor
            editor_ui._host[0] = self
            host = _ui_draw.kept_host(self.ws.kept_hosts, "editor_head")
            page = uitree_editor.page(editor_ui.head, host, _HeadDamage(self.ws))
            page.open(hook="none")
            z = self._head_zone = uitree_editor.BarZone(page, ZoneLook(self.ws, "menu"),
                                                        host=self)
        return z

    def zone_cells(self, rect):
        """The head row's cells in zone `rect`, as the Editor names them:
        [(tab, icon, rect)], a tab's name, a desk workspace's "ws:KEY", an
        action's sentinel (`_ZONE_UNDO`...), None for Play; theme mode's
        Done its key."""
        out = []
        for c in self._head()._layout(rect)[0]:
            if c[1] == "tab":
                out.append(("ws:" + c[3] if c[2] == "space" else c[3], c[5], c[0]))
            elif c[1] == "button":
                out.append((self._HEAD_TAB.get(c[2], c[2]), c[5], c[0]))
        return out

    def help(self):
        """The Handbook (runtime/apps/handbook_app.py) on the page for the tab
        in front: the desk head row's "?", the system menu's HANDBOOK row
        (`SystemMenuUI._sysmenu_items`) and F1. In Code the verb under the caret
        where it has a page, else the tab's chapter. On the desk it docks
        beside the panes (`EditorDesk.open_book`); on a handheld it opens over
        the Editor, its Back coming back to it."""
        ws = self.ws
        app = ws.app("handbook")
        if app is None:
            return False
        tab = self.tab
        desk = self._desk()
        if desk is not None:
            import editor_panes
            row = editor_panes.CONTENTS.get(desk.tab_of(desk.focused()[0]))
            if row is not None and row[2] is not None:
                tab = row[2]
        pid = None
        ed = ws.editor
        if tab == "code" and ed is not None:
            pid = app.book_verb(app.word_at(ed.lines[ed.row], ed.col))
        if pid is None:
            pid = app.page_for_tab(tab)
        if desk is not None:
            return desk.open_book(pid)
        if not ws.spine.open_app(app):
            return False
        app.show(pid, back=self._from_book)
        return True

    def _from_book(self):
        """Back past the Handbook's page a "?" opened: the Editor, on the tab
        it left."""
        ws = self.ws
        ws.leave_surface("handbook")
        ws.frame_state.dirty = True
        ws.wm.goto("menu")

    def open_zone_tab(self, name):
        """What the head row's actions ask: a tab, a desk workspace
        ("ws:KEY"), undo, redo, play, restart or stop."""
        return self._activate_zone_tab(self._HEAD_TAB.get(name, name))

    def head_sync(self):
        """The console's values the head row shows, offered to its state
        (before each of its passes: a strip drawn, a tap, the bar's keys),
        no handler run."""
        import editor_ui
        got, ws = self._head_got, self.ws
        if got is None:
            got = self._head_got = {}
        theme = self.theme is not None
        got["theme"] = theme
        if theme:
            got["theme_name"] = self.theme.name
        elif self.tab in _OPENS:
            got["tab"] = self.tab
        for t, name in _HAS_OPENS:
            got[name] = self._offers(t)
        got["can_undo"], got["can_redo"] = ws.history.can_both()
        got["playing"] = bool(self.playing())
        got["restart_owed"] = self.restart_owed
        desk = self._desk()
        got["desk"] = desk is not None
        got["from_junior"] = desk is None and self.junior_band_shown()
        if desk is not None:
            junior = self.junior and desk.junior is not None
            got["junior"] = self.junior
            got["words_on"] = junior and desk.junior.words
            if desk.key in editor_ui.KEYS:
                got["space"] = desk.key
            have = [k for k, _l, _i in self.workspaces()]
            for k, name in editor_ui.HAS_SPACE:
                got[name] = k in have
        self._head().engine.offer(got)

    def playing(self):
        """Whether a playtest runs beside the Editor (the desk): Play then
        reads Stop, with Restart beside it (D-23). A game moved to a window
        of its own (the pause card's Play in a window) is no playtest."""
        wm = self.ws.wm
        if not getattr(wm, "desk_open", lambda: False)():
            return False
        win = getattr(wm, "windows", {}).get("desktop")
        return win is not None and not win.own

    def owe_restart(self, tab):
        """E-02: a map, scene or code edit (`tab`) waits for the next Play;
        while the playtest runs, Restart wears the dot until then."""
        if tab not in ("map", "scene", "code"):
            return
        if tab != "map" and tab not in self.start_owed:
            self.start_owed = self.start_owed + (tab,)
        if self.playing() and not self.restart_owed:
            self.restart_owed = True
            self.zone_gen += 1

    def restart(self):
        """Restart: the playtest runs again from its start, with the tab's
        freshest edit (`leave`, which re-starts the cart); a paused Run
        slot goes on with it."""
        desk = self.ws.built_editor_desk
        if desk is not None and desk.paused:
            desk.pause(False)
        self.leave(restart=True)

    def code_committed(self):
        """A code commit that passed the compile check (the idle autosave):
        with the Run slot's auto-reload on, the playtest beside the Editor
        runs again on it (`reload`), but where the game has the keys: it goes
        on under the hands that play it, Restart lit."""
        desk = self._desk()
        if (desk is not None and desk.reloads and self.playing()
                and self.ws.wm.input_kind() == "menu"):
            self.ws.defer(self.reload)

    def reload(self):
        """Auto-reload: the playtest runs again from its start on the code
        just committed, a paused Run slot going on with it, and the keys
        stay in the Editor."""
        if not self.playing():
            return
        desk = self.ws.built_editor_desk
        if desk is not None and desk.paused:
            desk.pause(False, keys=False)
        self.leave(restart=True, keys=False)

    def _tab_is_clean(self, tab):
        """True when `tab` PROVABLY has nothing to persist, so save_tab can
        skip the whole commit.

        Why this exists (on-glass P4, 2026-07-25): every leaving event committed
        the outgoing tab, and a commit is expensive -- serialize the asset
        (`to_hex`), write it to flash, then append a full-file snapshot to the
        undo journal. With no guard that ran even when the kid had merely
        LOOKED at a tab, so walking the tab ladder cost 0.5-1.4s PER SWITCH
        ("slow switching between project tabs"). Measured on glass: map 1356ms,
        paint 1145ms, music 919ms, code 579ms, cards 534ms -- against a
        32-247ms redraw.

        Conservative by construction: it returns True only for tabs whose
        cleanliness is provable, AND whose #111 op-history stands where it was saved,
        or whose document nothing has read: what was never in RAM is not built
        here, and has nothing to lose. An unknown tab falls through to the
        commit, so this can only skip writes that would
        have been byte-identical no-ops.

        Per-tab signal, and why they differ: paint/map/blocks/scene/music carry
        a `dirty` flag their editor cores set at the single mutation chokepoint
        AND that their undo codecs re-set on replay (_PaintOps psets through the
        sheet, _MapOps sets tm.dirty, BlockEditor._after_history sets dirty,
        _SceneOps._replay and _MusicOps both mark the doc), so the
        flag is trustworthy there. The CODE tab's is NOT: CodeEditor.set_text is
        the LOADER (it clears dirty) and op_history.TextEditCodec rewrites the
        buffer through it, so an undo/redo leaves a changed document flagged
        clean. Code therefore compares content against the last persisted source
        (moy_carts.save_code keeps cart["src"] in step) -- an O(n) compare of a
        few KB, nothing next to the flash write it guards (#154), made again
        only once the lines or the source changed (`_code_is_src`)."""
        if tab in THEME_TABS:
            return self.theme is None or self.theme.clean()
        ws = self.ws

        def _quiet(hist):
            return hist is None or not (hist.edited() or hist.walked)

        p = ws.run.project
        j = self._junior()
        owed = j.owes(tab) if j is not None else None       # its pages are these tabs' here
        if owed is not None:
            return not owed
        if tab == "code":
            ed = p.editor("code")
            if ed is None or not p.cart:
                return True
            return (self._code_is_src(ed, _carts.source_text(p.cart, ws.text.code_file_name()))
                    and _quiet(p._code_history()))
        if tab == "paint":
            return not p.flags_dirty and (p._sheet is None or not p._sheet.dirty
                                          and _quiet(p._paint_history()))
        if tab == "map":
            return p._tilemap is None or not p._tilemap.dirty and _quiet(p._map_history())
        if tab == "blocks":
            blk = p.editor("blocks")
            return blk is None or not blk.dirty
        if tab == "scene":
            se = p.editor("scene")
            return se is None or not se.dirty and _quiet(p._scene_history())
        if tab == "music":
            me = p.editor("music")
            return me is None or not me.dirty and _quiet(p._music_history())
        if tab == "cards":
            # No editor core: the config IS the document. It's clean when the
            # live values already match what the cart dict carries (what a
            # commit would write) and no field tweak is pending in the history.
            if not p.cart:
                return True
            return (not p.config_owed and not p.meta_owed
                    and ("cfg" not in p.cart        # let go behind another cart (`CartManager.reslim`)
                         or dict(p.config) == dict(p.cart["cfg"] or {}))
                    and _quiet(p._config_hist))
        return False                 # unknown tab: commit as before

    @_owned
    def unsaved(self):
        """The open project's tabs that hold what its files do not, in the
        order they are saved (`_tab_is_clean`): a desk shows several at once,
        and one the store refused waits behind the tab in front. What every
        save goes over (`save_current`), and what a read-only project
        (`ProjectStore.read_only`) asks after each input
        (`HistoryRouter.idle_tick`)."""
        if self.theme is not None or not self.ws.run.project.cart:
            return []
        return [t for t in COMMIT_TABS if not self._tab_is_clean(t)]

    def refuse_edit(self):
        """A read-only project's edit (`unsaved`), taken back: the cart's files
        adopted again over it (`HistoryRouter.reload_files`), and the card
        saying it is a Moybyte cart, whose Make my own opens the user's own
        copy (`Home.make_own`)."""
        self.ws.history.reload_files()
        self.ws.start()
        self.offer_own()

    @_owned
    def files_moved(self):
        """The shelf was read again (`CartManager.apply`): where something else
        wrote the open cart's files (`ProjectStore.moved`), the tabs show them
        as they are now. Where one of those files holds a change of the
        person's that is not saved, they are asked which stays, and no save
        is made till they answer: one that can't wait (the Editor left, a
        restart) keeps theirs."""
        p = self.project
        if p is None or not p.cart or p.cart.get("gone") or self.theme is not None or self.asked:
            return
        moved = p.moved()
        if not moved:
            return
        ws = self.ws
        held = ws.history.owed_files()
        if not p.read_only and (moved.intersection(p.unsaved) or moved.intersection(held)
                                or any(self._under(t, moved) for t in self.unsaved())):
            self.asked = moved
            ws.confirm.choose("Which one?", MOVED_LINE, MOVED_ROWS, ("edit", "doc"),
                              lambda i: ws.defer(lambda: self._whose(i != 1), toast=False))
        elif self._tab_was is None:     # (else `come_back` asks again)
            if self._take_files(moved, False):
                ws.notices.notice(MOVED, MOVED_SHOWN)
            else:
                self.say_unsaved()

    def _under(self, tab, moved):
        """Whether one of the `moved` files is tab `tab`'s. In Junior each is:
        an edit there is one step, whatever files it is in."""
        return (self._junior() is not None
                or not moved.isdisjoint(self.ws.history.tab_files(tab) or moved))

    @_owned
    def _whose(self, mine):
        """`files_moved`'s question answered."""
        moved, self.asked = self.asked, None
        if moved:
            self._take_files(moved, mine)

    def _take_files(self, moved, mine):
        """The tabs on the files as they are now: the `moved` ones as the
        person had them (`mine`), over what was written, which the undo
        history keeps, or as they were written. What is unsaved in another
        file is saved; where that is refused, those it keeps from being read
        are read once it is not (`ProjectStore.unread`). True where the tabs
        show all of them."""
        p, history = self.project, self.ws.history
        j = self._junior()
        p.based_anew()
        if mine:
            rest = moved.difference(*[history.tab_files(t) or () for t in self.unsaved()])
            if p.read_only or not history.settle(wait=False):
                pass
            elif j is None:
                p.keep_mine(rest)
            else:
                with j.step():          # one step of its Undo, as `save_current`
                    p.keep_mine(rest)
                    self._save_tabs(False)
            self.save_current()
        elif not p.read_only:
            if not moved.isdisjoint(p.PAINT_FILES):
                moved = moved.union(p.PAINT_FILES)      # one tab's, kept or dropped together
            history.drop_step(moved)
            p.forget(moved)
            history.settle(wait=False)      # a step undone in another file, not written yet
            p.save_again()
            for t in self.unsaved():
                if not self._under(t, moved):
                    self.save_tab(t)
        p.saver_wait()
        if self._tab_was is not None:
            return                      # behind another cart: `come_back` reads them
        waits = set(p.unsaved)
        waits.update(history.owed_files(), *[
            history.tab_files(t) or () for t in self.unsaved() if mine or not self._under(t, moved)])
        read = history.readable(moved, waits) if waits else None
        history.reload_files(read)
        self.build_tab(self.tab)        # where another window has the keys
        if j is not None:
            j.reread()
        known = read if read is None else read | moved.intersection(waits)
        p.look(known)
        left = known is not None and not moved.issubset(known)
        p.unread = p.unread or left
        history._rerun()
        self.ws.mark_dirty()
        return not left

    def offer_own(self):
        """The card a read-only project answers an edit with: it is a Moybyte
        cart, Not now and Make my own (`Home.make_own`), which opens the
        user's own copy of it to change."""
        ws = self.ws
        cart = ws.cart
        ws.confirm.ask_close(SHIPPED_TITLE, SHIPPED_LINE, lambda: ws.home.make_own(cart),
                             verb="make_own")

    def _code_is_src(self, ed, src):
        """Whether the Code tab's lines are `src`, its script as persisted: the
        compare a switch and every commit path ask, kept while the editor's
        lines (its `edits`, which every change to them counts) and the
        source object are the ones it was made for."""
        k = self._code_seen
        if k is not None and k[0] is ed and k[1] == ed.edits and k[2] is src:
            return k[3]
        same = ed.text() == src
        self._code_seen = (ed, ed.edits, src, same)
        return same

    def commit_later(self):
        """Owe the tab being left its commit instead of taking it now (#154).

        A tab switch is the ONE leaving event that is not a boundary: the
        project stays open, every editor core stays live, and the bytes are
        still in RAM -- so the only thing writing inside the tap buys is a
        shorter power-loss window, and it charges the kid the whole write to
        get it. On the T-Deck that write is what a paint-then-switch tap cost:
        2.2s of frozen glass before the destination tab appeared.

        `ws.defer` is the mechanism the console already has for this (#184,
        PLAY and a cart launch ride it): the frame paints the destination and
        PRESENTS it, then runs the queue at its own tail. So the debt is paid
        in the same frame that showed the switch -- one frame of exposure, not
        the idle debounce's seconds. It is a courtesy: nothing is noted, for
        every save asks what is `unsaved`."""
        defer = getattr(self.ws, "defer", None)
        if defer is None:              # no frame loop to drain it -- pay now
            self.save_left()
        else:
            defer(self.save_left, toast=False, paints=False)

    def save_left(self):
        """`commit_later`'s commit, named for the DEFER diag line."""
        self.save_current(finish=False)

    def put_by(self):
        """Another cart opens where the Editor's stood: what its tabs hold is
        written, and the tab kept for `come_back`. Put by already, it has
        been given nothing since but what the store refused then, and the
        cart's files may be newer than what it holds
        (`Workstation._return_to_project`)."""
        if self._tab_was is None or self.project.unsaved:
            self.ws.history.keep_step(self.project)
            self.save_current()
        if not self.project.unsaved:
            self.project.bank_afresh()  # a game in front has the room its recordings take
        self.owes = True
        self.leave_project()
        if self._tab_was is None:
            self._tab_was = self.tab
        self.tab = None

    def reopened(self, project):
        """`project` was read from the store behind a `put_by`: where it is the
        Editor's own cart, as the shelf has it (a module's run is of a copy,
        `cart_modules.run_of`), and nothing the store refused waits in the one
        it had, it is the one the Editor goes on with. A parked Editor goes as
        that cart runs (`Spine.editor_holds`)."""
        was = self.project
        if (was is not None and was.cart and not was.unsaved and not self.ws.wm.is_parked("menu")
                and project.cart is self.ws.carts.one(was.cart)):
            self.project = project

    def own_run(self):
        """The run of the cart the Editor has open: the front's, one in the
        running set, or where that cart has none a run that plays nothing."""
        ws, p = self.ws, self.project
        if p is None or ws.run.project is p:
            return ws.run
        run = ws.procs.run_of(p)
        return run if run is not None else ws.procs.idle_run(p)

    def served(self, fn, *a, **k):
        """`fn` with the Editor's own cart as the open one, whichever run is
        in front: what the Editor writes, and the journal of it, goes to the
        cart it shows."""
        ws = self.ws
        was, own = ws.run, self.own_run()
        if own is was:
            return fn(*a, **k)
        ws.run = own
        try:
            return fn(*a, **k)
        finally:
            if ws.run is own:
                ws.run = was

    def strayed(self):
        """Whether another cart's run is in front of the one the Editor has open."""
        p = self.project
        return (p is not None and p is not self.ws.run.project and self.theme is None
                and bool(p.cart) and not p.cart.get("gone"))

    def come_back(self, end=False):
        """The Editor has the keys again: its cart's run is the front one, as
        a game's is that takes the focus. What another cart's opening closed
        of its tabs is built again. False, and the person asked to close
        it, where the front run can't go on beside it; with `end` that run
        ends, as at a launch."""
        ws = self.ws
        if not self.strayed():
            tab, self._tab_was = self._tab_was, None
            if tab is not None and self.project is not None and self.project.cart:
                ws.drop_tab_editors()       # a window's redraw may have made one over the other cart
                self.files_moved()
                self._again(tab)
            return True
        self.save_current()
        gone = ws.procs.run_of(self.project) is None
        if not ws.procs.bring(self.project, end):
            if "src" in self.project.cart:
                ws.procs.refuse(self.project.cart, ("desktop",), self._come_anyway)
            else:
                ws.notices.notice("Couldn't open %.24s. Try again."
                                  % (self.project.cart.get("title") or "that cart"), "", "warn")
            return False
        self.project = ws.run.project
        tab, self._tab_was = self._tab_was, None
        if gone:
            ws.start(playtest=True)     # as `open_in_editor` does: ready for PLAY
        if tab is not None:
            ws.drop_tab_editors()
            self.files_moved()
            self._again(tab)
        ws.mark_dirty()
        return True

    def _put_aside(self):
        """The Editor lets go of its project: one with a change the store
        refused is kept (`waiting`)."""
        p = self.project
        if p is not None and p.unsaved and p not in self.waiting:
            self.waiting.append(p)

    def held(self, cart=None):
        """The project of the game `cart` that has a change the store refused,
        the Editor's own or one it let go of, or None; with no `cart`, every
        such project, in a list."""
        def owes(p):
            return p is not None and p.unsaved and p.cart and not p.cart.get("gone")
        if self.waiting:
            self.waiting = [p for p in self.waiting if p is not self.project and owes(p)]
        out = self.waiting + [self.project] if owes(self.project) else self.waiting
        if cart is None:
            return out
        for p in out:
            if p.cart.get("path") == cart.get("path"):
                return p
        return None

    def save_waiting(self):
        """What the store refused of the games the Editor let go of, tried
        again: once a cart is deleted, and before a restart. Not while
        another game is open in it, whose tabs these are, and none whose files
        something else wrote since, which is asked about as it is opened
        (`files_moved`). A theme's text (`theme_left`) goes with its theme.
        True when nothing waits."""
        if self.project is None and self.theme is None:
            for p in self.held():
                if p.moved() != set():
                    continue
                self.project = p
                try:
                    self.save_current()
                finally:
                    self._put_aside()
                    self.project = None
        doc = self.theme_left
        if doc is not None:
            there = self.ws.look.has_custom()
            if there:
                doc.commit()
            if doc.clean() or not there:
                self.theme_left = None
        return not self.held() and self.theme_left is None

    def _again(self, tab):
        """The Editor on its project afresh, at `tab`."""
        self.open(self.project)
        if not self.junior and tab != self.tab:
            self.set_tab(tab)

    def _come_anyway(self):
        """The front game was closed for it."""
        self.come_back(end=True)
        self.ws.wm.move_focus("menu")

    def release(self):
        """The Editor was left with its workspace (`Workstation.release_editor`):
        it lets go of the project, and of Junior with it."""
        self.leave_project()
        self._put_aside()
        self.project = None
        self._tab_was = self._code_seen = self.asked = None

    def forget_head(self):
        """Its head row's page is let go (`Workstation.forget_editor_pages`):
        the next visit makes it again (`bar_zone`)."""
        z, self._head_zone = self._head_zone, None
        if z is not None:
            z.engine.forget()
            self.ws.bar_layer.forget_zone(z)

    @_owned
    def close(self):
        """Leaving the Editor, by any route (`Workstation.leave_surface`): the
        theme mode's text, else the open tab, written, and Junior quiet."""
        self._junior_hush()
        if self.theme is not None:
            self.ws.look.save_theme()
            self.say_unsaved()
        else:
            if self.project is not None:
                self.ws.history.keep_step(self.project)
            self.save_current()
            self.say_unsaved()

    def say_unsaved(self):
        """The person told where the store refused what the Editor holds, or
        where a sync or a card took the game's folder from under it."""
        doc, p = self.theme, self.project
        if doc is not None:
            why = None if doc.clean() else store_why(errno_of(doc.refused) or 12)
        else:
            why = p.why(max(p.unsaved.values() or (5,))) if p is not None and (p.unsaved or self._lost()) else None
        if why is not None:
            self.ws.notices.notice("Your last change isn't saved", why, "warn")

    def _lost(self):
        """Whether a change is made in a game whose folder is gone from under it."""
        return bool(self.project.cart) and self.project.cart.get("gone") == "away" and bool(self.unsaved())

    @_owned
    def keep(self):
        """What the Editor holds unsaved, written now, the Editor as it was:
        False when the storage refused it."""
        if self.theme is not None:
            self.ws.look.save_theme()
            return self.theme.clean()
        p = self.project
        if p is None:
            return True
        failed, p.save_failed = p.save_failed, False
        try:
            self.save_current()
            return not (p.save_failed or p.unsaved or self._lost())
        finally:
            p.save_failed = p.save_failed or failed and p.config_owed

    @_owned
    def save_current(self, finish=True, soft=False):
        """Everything the Editor holds `unsaved`, written (#111: the
        autosave-only model's persist verb): what every exit path calls --
        PLAY (leave), a workspace swap (console.py's _open_workspace, reached from
        another project's CHANGE) and going home (console_home's go_home), a
        window/context-X close (wm_windowed.py's close_window_kind), the OTA reboot
        (update_ui) -- and so do the frame behind a TAB SWITCH (commit_later) and
        the idle debounce (history_router). Each tab keeps its own persist
        verb (`save_tab`). Because it is the hard path, the code tab's save is
        FORCED here: half-typed Python is written rather than lost (#154); `soft`,
        the idle debounce's, leaves it for the compile gate. Config
        persists via commit_config (no re-run -- PLAY
        runs, handled separately in leave() so a crash can't overwrite good config).
        In the theme mode it is the ThemeDoc's commit.

        With `finish` the cart's files are whole when it returns: main.py what
        the blocks make, the saver idle (ProjectStore.finish_code). A save the
        kid goes on editing after (an idle commit, Junior's) leaves both to the
        frames that follow. Of a deleted cart nothing is written."""
        p = self.project
        if self.theme is None and p is not None and (p.cart or {}).get("gone"):
            self.ws.history.settle()
            p.unsaved.clear()
            return
        if self.asked is not None:
            if finish:
                self._whose(True)
            return
        # what an undo took back in RAM goes first: by the time this goes on,
        # or not to `finish`, by the saver
        self.ws.history.settle(finish)
        if self.theme is not None:
            self.theme.commit()
            return
        j = self._junior()
        if j is not None and not p.read_only:
            if self.ws.history.settle(wait=False):      # refused: no save goes before the undone step
                with j.step():          # one step of its Undo, whatever files it is in
                    p.save_again()
                    self._save_tabs(soft)
        else:
            if p is not None:
                p.save_again()
            self._save_tabs(soft)
        if p is not None:
            p.step_over()
        if finish and p is not None:
            p.finish_code()

    def _save_tabs(self, soft):
        for tab in self.unsaved():
            if self.save_tab(tab, soft) and tab != self.tab and not self.junior:
                self.ws.mark_dirty()    # a commit may move what the Editor shows

    @_owned
    def save_tab(self, tab, soft=False):
        """Route ONE tab's commit to that tab's own persist verb, skipping a tab
        the clean guard can prove has nothing to write. `soft` as
        `save_current` takes it. True when it committed."""
        ws = self.ws
        if tab in THEME_TABS:
            return self.theme is not None and self.theme.save()
        if self.project is not None and self.project.read_only:
            return False             # a shipped app looked inside writes nothing
        if self._tab_is_clean(tab):
            return False             # nothing changed -> nothing to persist
        # the saver writes what it goes on from before these tabs' saves
        if not ws.history.settle(wait=tab in ("code", "cards")):
            return False             # the store refused it
        j = self._junior()
        if j is not None and j.commit(tab):
            return True
        if tab == "code" and soft:
            ws.history._autosave_code()
        elif tab == "code":
            # force: this verb IS the hard-exit path (#154). A kid who goes home or
            # switches tab mid-line keeps the line even though it does not parse
            # yet -- the debounce is where the compile gate still refuses.
            ws.saves.save_code(force=True)
        elif tab == "paint":
            ws.saves.save_sprites()
        elif tab == "map":
            ws.saves.save_map()
        elif tab == "scene":
            ws.saves.save_scene()
        elif tab == "music":
            ws.saves.save_sounds()
        elif tab == "blocks":
            ws.block_ui.save_blocks(finish=False)
        elif tab == "cards":
            ws.saves.save_config()
        return True
