# Map (grep -n a name to jump there):
#   HomeZone                    the mixin the home's part of the bar lives on
#   HomeZone.zone_verbs         the active tab's verbs on the selected card
#   HomeZone.bar_zone           the tabs' row lent to the bar (home_bar_ui.head)
#   HomeZone.head_sync          the open tab offered to the row's state
#   HomeZone.zone_open_tab      a tab the row took, opened
#   HomeZone.tab_box            where a tab's cell is on the glass
"""The home's part of the bar (Stage 4, #46 zoned bar): its tabs, a row
lent to the bar (`home_bar_ui.head`, `ui.tools(lend="bar")` holding a
`ui.tabs`) that the bar's zone replays and walks with its own keys
(`bar_zone`, `uitree_editor.BarZone`, drawn by `bar_layer.ZoneLook`), and
the active tab's verbs on the selected card (`zone_verbs`, the
docs/theme_and_shell_2026-11.md §12 table) the hint strip and the card's
menu name. A mixin over `LauncherHomeLayer`, after its hints and details
among the bases; `zone_gen`, the one int the bar's strip cache reads every
frame through the row, stays on the class.
"""

from home_grid import NEW_TILE_TYPE, PSEUDO_TILE_TYPES


def _change_verbs(ws):
    """{path: how the home opens the card in the Editor}: "change" for a
    cart to change (no `read_only` flag, or the user's own); for a shipped
    one flagged read-only (`Workstation.looks_inside`, the shell's apps),
    "app" where Apps offers Look inside on it (`Home.inside_app`), else
    "inside". Its own function: a
    comprehension in `zone_verbs` would close over its locals, a cell made
    at every call."""
    out = {}
    for c in ws.carts.all:
        out[c.get("path")] = _change_verb(ws, c)
    return out


def _change_verb(ws, c):
    """`_change_verbs`'s answer for one cart."""
    return ("change" if not ws.looks_inside(c) else
            "app" if ws.home.inside_app(c) else "inside")


class HomeZone:
    """The home's part of the bar of `LauncherHomeLayer`: its tabs and its verbs."""

    # (the roster's gen, `_change_verbs`'s map): read every frame, so a card
    # stepped to allocates nothing
    _changes = None

    def zone_verbs(self):
        """The active tab's verbs on the selected card (§12's table): Games
        PLAY, CHANGE, SEARCH; Mine PLAY, CHANGE; Apps OPEN, and CHANGE on the
        user's own app or LOOK INSIDE on a shipped one `Home.inside_app` names;
        Make NEW, CHANGE, COPY, DEL. CHANGE is LOOK INSIDE ("inside") on a
        shipped cart flagged read-only (`Workstation.looks_inside`,
        `_change_verbs`), and not offered on a game that is finished in a
        browser (`Home.finishes_elsewhere`). CHANGE, COPY and DEL need a real cart and a store that
        manages projects, and DEL one a Delete takes (`CartManager.deletable`,
        the open-cart menu's own test: a core built-in is copied, never
        deleted); the "+ New"
        card's verb is NEW. SEARCH is the
        fullscreen home's alone."""
        ws = self.ws
        grid = self.grid
        tab = grid.tab
        sel = grid.selected()
        real = sel is not None and sel.get("path") \
            and sel.get("type") not in PSEUDO_TILE_TYPES
        change = (bool(real) and bool(getattr(ws, "can_manage", True))
                  and not ws.home.finishes_elsewhere(sel))
        v = None
        if change:
            carts = ws.carts
            at = self._changes
            if at is None or at[0] != carts.gen:
                at = self._changes = (carts.gen, _change_verbs(ws))
            v = at[1].get(sel.get("path"))
            if v is None:                # a card the roster has not scanned yet
                v = _change_verb(ws, sel)
        if tab == "apps":
            # the user's own app, or a shipped one to look inside
            return (("open", "change") if v == "change" else
                    ("open", "inside") if v == "app" else
                    ("open",) if real else ())
        own = v == "change"
        if tab == "make":
            if not getattr(ws, "can_manage", True):
                return ()                        # a read-only store makes nothing
            if not change:
                return ("new",)
            if not ws.carts.deletable(sel):
                return ("new", "change", "copy") if own else ("new", "inside", "copy")
            return (("new", "change", "copy", "delete") if own else
                    ("new", "inside", "copy", "delete"))
        if sel is not None and sel.get("type") == NEW_TILE_TYPE:
            return ("new",)
        if tab == "games" and self.searchable:
            if not change:
                return ("play", "search") if real else ("search",)
            return ("play", "change", "search") if own else ("play", "inside", "search")
        if not change:
            return ("play",) if real else ()
        return ("play", "change") if own else ("play", "inside")

    _zone = None         # the tabs' row (`bar_zone`), made on first ask
    _head_got = None     # what `head_sync` last offered the row

    @property
    def bar_zone(self):
        """The bar's zone: the tabs' row (`home_bar_ui.head`) replayed by
        `uitree_editor.BarZone` in the bar's look for a lent row
        (`bar_layer.ZoneLook`) on this home's strip, this layer its host."""
        z = self._zone
        if z is None:
            import ui_host
            import uitree_editor
            import home_bar_ui
            from bar_layer import ZoneLook
            page = uitree_editor.page(home_bar_ui.head, ui_host.AppHost(), self, env=self)
            page.open(hook="none")
            z = self._zone = uitree_editor.BarZone(page, ZoneLook(self.ws, self.strip), host=self)
        return z

    def head_sync(self):
        """The open tab and whether Make is offered, offered to the row's state (before each of its
        passes: a strip drawn, a tap, the bar's keys), no handler run."""
        got = self._head_got
        if got is None:
            got = self._head_got = {}
        got["tab"] = self.grid.tab
        got["has_make"] = self.ws.home.makes()
        self._zone.engine.offer(got)

    def zone_open_tab(self, tab):
        """A tab the row took (a tap, confirm on the bar's keys): opened,
        its cards' keys the home's."""
        self.ws.home.set_home_tab(tab, self.grid)
        self.ws.mark_dirty()

    def tab_box(self, tab):
        """Where tab `tab`'s cell is on the bar, (x, y, w, h) on the
        glass, or None where the bar shows none."""
        bl = self.ws.bar_layer
        got = bl.cell(self.strip, "zone")
        if got is None:
            return None
        bar = got[0]
        zone = bl.lent_zone(self.strip, bar)
        if zone is None:
            return None
        if bl.draws_back(self.strip):
            zone = bl.past_back(zone, bl.zone_is_game(self.strip))
        r = self.bar_zone.box("tab", tab, zone)
        if r is None:
            return None
        return (bar[1][0] + r[0], bar[1][1] + r[1], r[2], r[3])
