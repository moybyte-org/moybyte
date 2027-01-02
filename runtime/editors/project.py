# Map (grep -n a name to jump there):
#   Project                  the open cart (ProjectStore) plus the Editor's op histories
#   Project.config_hist      the CONFIG tab's op history, built at its first read
#   Project.history_for      the op history for a tab
"""The open cart's live WORKSPACE (Stage 1 of docs/history/shell_ux_technical_plan_v1.md).

`Project` is the one object a tab edits and the one object the Player runs; it
is NOT a copy -- the editors and a re-run share the same live sheet and bank
(edits reach a running cart via `gen` bumps); the map, the scenes and the tile
flags a run reads are its own copies, taken at its start (`play_world`,
EDITOR_LAYOUT.md E-02): the map and the scenes again at Play, the flags'
edits at every frame (`flag_edits`). Its data, builders and commit_*
verbs are `ProjectStore` (runtime/editors/project_store.py), the store's half, which
crosses with the store (docs/history/native_kernel_2026-09.md, sprint 1b). What this
file adds is the Editor's half: the per-tab op-history registry (`history_for`,
`_HISTORY_TABS`), the CONFIG tab's History (over `op_history.ConfigCodec`) --
whose places the commits mark with the journal's steps.

The six live-data fields are exposed back on Workstation as forwarding
properties, so every surface file + every test reaches them unmodified.
Canonical home is runtime/; every board stages it.
"""

from project_store import ProjectStore


CONFIG_UNDO_MAX = 64            # the Cards tab's undo steps in RAM


class Project(ProjectStore):
    """The open cart's data and persistence verbs (`ProjectStore`) plus the
    Editor's op histories: one History per tab, resolved by `history_for`."""

    _config_hist = None

    # -- CONFIG tab op-history (#111 phase 4) ---------------------------------

    @property
    def config_hist(self):
        """The CONFIG tab's op-history: CONFIG's fine-grained undo lives directly
        on Project (there is no separate ConfigEditor the way paint/map/scene/
        music have one; op_history.ConfigCodec), built at its first read -- the
        Config tab's first edit, undo or commit -- so a cart's run imports no
        op-history core."""
        h = self._config_hist
        if h is None:
            from op_history import History, ConfigCodec, UNDO_BYTES
            h = self._config_hist = History(self, ConfigCodec(), max_undo=CONFIG_UNDO_MAX,
                                            max_cost=UNDO_BYTES, persisted=False)
        return h

    def reset_config_history(self):
        """Fresh #111 op-history for `config`: called whenever the live dict is
        replaced WHOLESALE (Project.__init__ via a fresh workspace open, and a
        journal walk's HistoryRouter.reload_files) so a stale field op from a
        superseded config can never be replayed against the new one -- the same
        "clean boundary" reset paint/map/scene/music get from dropping their
        whole editor instance on a reload."""
        self._config_hist = None

    def record_config(self, key, old, new):
        """Record one field's old/new value (#111): called by every config
        mutation point (`SettingsPage._set`: a key's step, a slider's drag,
        a picker tile's tap) AFTER the field is already written, mirroring
        the paint/map/scene record() contract. A same-value set records
        nothing."""
        if old != new:
            self.config_hist.record({"k": key, "o": old, "n": new})

    def record_meta(self, old, new):
        """`record_config` for the manifest's title and author, {field: value}."""
        self.config_hist.record({"m": 1, "o": old, "n": new})

    # where the console keeps each tab's open editor
    _EDITORS = {"map": ("map_ui", "mapedit"), "scene": ("scene_ui", "sceneedit"),
                "blocks": ("block_ui", "blocks_ed"), "music": ("music_ui", "musicedit")}

    def editor(self, tab):
        """The open editor of `tab`, where it is of this project's game: None
        for another's, left standing. What a tab has unsaved, saves and undoes
        is asked of this one, so an editor nobody let go of can write nothing
        into another game. One over a document the project holds is known by
        it, the others by the cart's path they were made with (`home`, the code
        editor's in `Text.code_home`)."""
        ws = self.ws
        if tab == "code":
            ed = ws.editor
        elif tab == "paint":
            ed = ws.paint
        else:
            ui, name = self._EDITORS[tab]
            ed = getattr(ws.built(ui), name, None)
        if ed is None:
            return None
        if tab == "paint":
            own = ed.sheet is self._sheet
        elif tab == "map":
            own = ed.tilemap is self._tilemap
        elif tab == "music":
            own = ed.bank is self._bank
        else:                       # (no tuple made here: a frame asks)
            path = self.cart.get("path") if self.cart else ""
            if tab == "code":
                own = ws.text.code_home[0] is ed and ws.text.code_home[1] == path
            else:
                own = ed.home == path
        return ed if own else None

    def _paint_history(self):
        """The op-history of the OPEN cart-sprite PaintEditor (#111), or None. Guarded
        so the theme/icon editor (whose PaintEditor rides a DIFFERENT sheet) can never
        have its ops folded into a cart's journal -- only the editor bound to THIS
        project's live sheet counts."""
        return getattr(self.editor("paint"), "_hist", None)

    def _map_history(self):
        """The op-history of the OPEN MapEditor (#111), or None."""
        return getattr(self.editor("map"), "_hist", None)

    def _code_history(self):
        """The op-history of the OPEN code editor (#111 phase 4), or None -- created
        lazily on the UNDO ROUTER over the live CodeEditor and rebound when a fresh
        editor is built (ws.history.code_op_history). The code burst + this History
        live there, with the routing that consumes them; Project just references it."""
        return None if self.editor("code") is None else self.ws.history.code_op_history()

    def _blocks_history(self):
        """The op-history of the OPEN BlockEditor (#111 phase 4), or None. A
        GRADUATED cart's Blocks tab is a FROZEN, read-only render (spec Section 8),
        so its History is deliberately ABSENT there -- the bar UNDO then falls
        straight to the durable journal walk, which un-graduates when it crosses the
        graduating commit (moy_carts)."""
        ui = getattr(self.ws, "block_ui", None)
        if ui is None or getattr(ui, "blk_graduated", False):
            return None
        return getattr(self.editor("blocks"), "_hist", None)

    # #111 phase 4: the per-tab op-history REGISTRY -- the active Editor tab's
    # menu_view maps to the Project method returning that tab's live History (or
    # None for a tab with no in-RAM op stack). One entry per surface, ADDITIVE:
    # paint/map (#111 phase 2) + code/blocks (phase 4) here; scene/music/config
    # wire theirs in the same shape. HistoryRouter.active_history reads it -- keeping
    # this a data table (not a switch ladder in console) is why new tabs merge
    # cleanly (one line each) instead of colliding in one growing if/elif.
    _HISTORY_TABS = {
        "paint": "_paint_history",
        "map": "_map_history",
        "code": "_code_history",
        "blocks": "_blocks_history",
        "scene": "_scene_history",
        "music": "_music_history",
        "cards": "_config_history",
    }

    def history_for(self, view):
        """The live op-history for Editor tab `view` (a menu_view key), or None for
        a tab with no in-RAM op stack. Keyed via _HISTORY_TABS so a stale editor
        from another tab is never consulted -- the caller (the bar UNDO/REDO icons,
        only reachable inside the Editor) guarantees the Editor is focused."""
        name = self._HISTORY_TABS.get(view)
        if name is None:
            return None
        return getattr(self, name)()

    def _config_history(self):
        """The op-history of this project's config cards (#111 phase 4) -- lives
        directly on the Project (there is no separate ConfigEditor instance);
        reset_config_history() re-baselines it whenever self.config is replaced
        wholesale (fresh open, journal-walk reload)."""
        return getattr(self, "config_hist", None)

    def _scene_history(self):
        """The op-history of the OPEN SceneEditor (#111 phase 4), or None."""
        return getattr(self.editor("scene"), "_hist", None)

    def _music_history(self):
        """The op-history of the OPEN MusicEditor (#111 phase 4), or None."""
        return getattr(self.editor("music"), "_hist", None)
