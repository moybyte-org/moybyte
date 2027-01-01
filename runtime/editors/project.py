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

    def _paint_history(self):
        """The op-history of the OPEN cart-sprite PaintEditor (#111), or None. Guarded
        so the theme/icon editor (whose PaintEditor rides a DIFFERENT sheet) can never
        have its ops folded into a cart's journal -- only the editor bound to THIS
        project's live sheet counts."""
        pe = getattr(self.ws, "paint", None)
        if pe is not None and getattr(pe, "sheet", None) is self.sheet:
            return getattr(pe, "_hist", None)
        return None

    def _map_history(self):
        """The op-history of the OPEN MapEditor (#111), or None -- guarded on the live
        tilemap identity like _paint_history."""
        me = getattr(self.ws.built("map_ui"), "mapedit", None)
        if me is not None and getattr(me, "tilemap", None) is self.tilemap:
            return getattr(me, "_hist", None)
        return None

    def _code_history(self):
        """The op-history of the OPEN code editor (#111 phase 4), or None -- created
        lazily on the UNDO ROUTER over the live CodeEditor and rebound when a fresh
        editor is built (ws.history.code_op_history). The code burst + this History
        live there, with the routing that consumes them; Project just references it."""
        return self.ws.history.code_op_history()

    def _blocks_history(self):
        """The op-history of the OPEN BlockEditor (#111 phase 4), or None. A
        GRADUATED cart's Blocks tab is a FROZEN, read-only render (spec Section 8),
        so its History is deliberately ABSENT there -- the bar UNDO then falls
        straight to the durable journal walk, which un-graduates when it crosses the
        graduating commit (moy_carts)."""
        ui = getattr(self.ws, "block_ui", None)
        if ui is None or getattr(ui, "blk_graduated", False):
            return None
        be = getattr(ui, "blocks_ed", None)
        return getattr(be, "_hist", None) if be is not None else None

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
        """The op-history of the OPEN SceneEditor (#111 phase 4), or None. Unlike
        paint/map there is only ever one live SceneEditor per open project (no
        theme-editor-style alias rides the same class on different data), so no
        identity guard beyond "an editor is actually open" is needed."""
        se = getattr(self.ws.built("scene_ui"), "sceneedit", None)
        return getattr(se, "_hist", None) if se is not None else None

    def _music_history(self):
        """The op-history of the OPEN MusicEditor (#111 phase 4), or None --
        guarded on the live AudioBank identity like _paint_history (the bank a
        MusicEditor edits is `ws.run.audio.bank`; commit_sounds only wants
        the ops for THIS project's bank)."""
        me = getattr(self.ws.built("music_ui"), "musicedit", None)
        au = self.ws.run.audio
        if me is not None and au is not None and getattr(me, "bank", None) is au.bank:
            return getattr(me, "_hist", None)
        return None
