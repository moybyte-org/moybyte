"""One projects list (docs/theme_and_shell_2026-11.md §8.10, the owner's rulings of
2026-10-14): the home's Make tab is the only list of projects. There is no
project picker on any tier and no PROJECTS button on the Editor's bar; the
Editor's X backs out one level, to wherever it was opened from. In desktop
mode the desk's PROJECTS opens the SAME home in a window -- the console
home's design whatever the fullscreen home's arrangement, on Make -- and every
pick in it opens what it opens as a window.

These drive the shared console the device runs (runtime.host_app) through
ConsoleDriver -- mouse == touch, arrows == trackball.
"""

from ws_helpers import build_desktop_ws, build_ws as _ws, shelf  # noqa: E402
import pytest
from ws_helpers import boot_on_fixture
from ws_helpers import hint_rects, hint_tap
from new_picker import pick_new

@pytest.fixture(autouse=True)
def _on_the_night_fixture(monkeypatch):
    """Every workstation here boots on the `night` fixture (ws_helpers): a
    palette theme with no look, drawn in the default's look flat."""
    boot_on_fixture(monkeypatch)


def _first_real(grid):
    """The first card that is a project of its own: not "+ New", and not
    Moy's Jump, the first make, whose Change opens the kid's copy."""
    from runtime.console_home import STARTER
    return next(i for i, it in enumerate(grid.items)
                if it.get("path") and not it["path"].endswith(STARTER))


def _drv(ws):
    from runtime import host_app
    return host_app.ConsoleDriver(ws)


class _Keys:
    """`i.pressed(name)` for driving a layer's handle_input directly."""

    def __init__(self, pressed):
        self._pressed = set(pressed)
        self.last_key = 0

    def steps(self, n):
        return int(bool(self.pressed(n)))

    def pressed(self, name):
        return name in self._pressed


# -- the Make tab's list -----------------------------------------------------

def test_make_lists_the_new_card_then_every_editable_cart(tmp_path):
    from runtime.home_grid import NEW_TILE_TYPE
    ws = _ws(tmp_path)
    ws.home.set_home_tab("make")
    items = ws.launcher.items
    assert items[0]["type"] == NEW_TILE_TYPE and items[0]["path"] is None
    real = [c for c in items if c.get("path")]
    # Every editable cart is listed -- games AND wallpapers...
    assert {"game", "wallpaper"} <= {c.get("type") for c in real}
    # ...MINUS the carts a shell APP claims as its identity (Files/Paint/...):
    # TEMPORARY until #181 makes the apps real carts.
    claimed = [c for c in ws.carts.all
               if any(app.is_app(c) for app in getattr(ws, "app_layers", ()))]
    # ...and the achievements process's, the console's own (processes.md §8).
    claimed += [c for c in ws.carts.all if c.get("id") == "moybyte.achievements"]
    assert claimed, "fixture has no app carts -- the exclusion is untested"
    listed = {id(c) for c in real}
    for cart in claimed:
        assert id(cart) not in listed, cart.get("title")
    assert len(real) == len(ws.carts.all) - len(claimed)


def test_wallpapers_leave_the_tabs_that_run(tmp_path):
    """Wallpapers are a backdrop (shell_ux_v1.md): absent from Games, Mine and
    Apps, present on Make (editable) and in Settings (chosen as a backdrop)."""
    ws = _ws(tmp_path)
    for tab in ("games", "mine", "apps"):
        ws.home.set_home_tab(tab)
        assert all(c.get("type") != "wallpaper" for c in ws.launcher.items), tab
    ws.home.set_home_tab("make")
    assert any(c.get("type") == "wallpaper" for c in ws.launcher.items)
    store_wp = {c["path"] for c in ws.carts.all if c.get("type") == "wallpaper"}
    assert store_wp == {c["path"] for c in ws.look.wallpaper_carts()}


def test_projects_without_a_desk_is_the_home_make_tab(tmp_path):
    """The dev channel's `open projects` on a console-only board (or in
    console mode) lands on the home's Make tab: no window, no second home."""
    ws = _ws(tmp_path)
    ws.open_settings()
    ws.home.open_projects()
    assert ws.screen == "launcher" and ws.launcher.tab == "make"
    assert ws.projects_grid is None


def test_no_picker_survives(tmp_path):
    """The picker is gone on every tier: no grid, no layer, no kind, no verb."""
    ws = _ws(tmp_path)
    for name in ("picker", "editor_picker", "open_picker", "pick_selected"):
        assert not hasattr(ws, name), name
    assert "picker" not in ws._content_layers
    assert ws.projects_grid is None          # minted by the desk's PROJECTS only


# -- a tap on Make edits; the Editor's X backs out one level -------------------

def test_a_tap_on_the_make_tab_edits(tmp_path):
    ws = _ws(tmp_path)
    drv = _drv(ws)
    ws.home.set_home_tab("make")
    ws.launcher.sel = _first_real(ws.launcher)  # at the centre
    target = ws.launcher.selected()
    drv.frame(1 / 30)
    x, y, w, h = ws.launcher.tile_rect(ws.launcher.sel)
    drv.click(x + w // 2, y + h // 2)
    for _ in range(3):                  # (the release, then the deferred start)
        drv.frame(1 / 30)
    assert ws.screen == "menu" and ws.menu_view == "cards"
    assert ws.cart.get("path") == target.get("path")


def test_new_card_creates_a_game_and_opens_the_editor(tmp_path):
    from runtime.home_grid import NEW_TILE_TYPE
    ws = _ws(tmp_path)
    drv = _drv(ws)
    n0 = len(ws.carts.all)
    ws.home.set_home_tab("make")
    ws.launcher.sel = 0
    assert ws.launcher.selected()["type"] == NEW_TILE_TYPE
    drv.frame(1 / 30)
    x, y, w, h = ws.launcher.tile_rect(0)
    drv.click(x + w // 2, y + h // 2)
    for _ in range(3):                  # (the release, then the deferred picker)
        drv.frame(1 / 30)
    pick_new(ws)
    drv.frame(1 / 30)
    assert ws.screen == "menu"
    assert ws.cart is not None and ws.cart.get("type") == "game"
    assert len(ws.carts.all) == n0 + 1
    # Backing out lands on the new project's card.
    path = ws.cart.get("path")
    ws.spine.exit()
    assert ws.screen == "launcher" and ws.launcher.tab == "make"
    assert ws.launcher.selected().get("path") == path


def test_the_editor_bar_has_no_projects_button(tmp_path):
    from runtime import editor_app as EA
    assert all(t != "projects" and g != "projects" for t, g in EA.ZONE_ITEMS)
    ws = _ws(tmp_path)
    ws.home.set_home_tab("make")
    ws.launcher.sel = _first_real(ws.launcher)
    ws.home.launch_selected()
    rect = ws.layout.zone_left
    glyphs = [g for _t, g, _r in ws.editor_app.zone_cells(rect)]
    assert "projects" not in glyphs


def test_the_one_bar_names_the_open_tab(tmp_path):
    """The Editor's one bar (look step 30): every icon fits the zone, evenly
    gapped, the tabs parted from the actions; the open tab is named where
    the whole ladder holds its name, which the T-Deck's does."""
    from runtime import editor_app as EA
    ws = _ws(tmp_path)
    ws.home.set_home_tab("make")
    ws.launcher.sel = _first_real(ws.launcher)
    ws.home.launch_selected()
    ea = ws.editor_app
    rect = ws.bar_layer.zone_rect("menu")
    for tab, name in (("cards", "Config"), ("paint", "Sprites"), ("code", "Code")):
        ws.text.set_menu_view(tab)
        for zone in (rect, (rect[0], rect[1], rect[2] + 80, rect[3])):
            rects = ea.zone_cells(zone)
            assert len(rects) == len(EA.ZONE_ITEMS)       # nothing dropped
            assert rects[-1][2][0] + rects[-1][2][2] <= zone[0] + zone[2]
            cut = [t for t, _g, _r in rects].index(EA._ZONE_UNDO)
            gaps = [b[2][0] - a[2][0] - a[2][2] for a, b in zip(rects, rects[1:])]
            group = gaps.pop(cut - 1)                    # tabs | actions (D-02)
            assert set(gaps[:cut - 1]) == {gaps[0]} and gaps[0] >= 0
            assert group >= 8 * ea._zone_scale()
            assert [t for t, _g, r in rects if r[2] > r[3] and t in EA._OPENS] == [tab]   # the open tab named
            assert name


def test_the_editor_x_returns_to_the_tab_it_came_from(tmp_path):
    """CHANGE works from any tab, so the Editor's X is the back-stack's pop:
    the home on the tab and card the Editor was opened from."""
    ws = _ws(tmp_path)
    for tab in ("games", "make"):
        ws.home.set_home_tab(tab)
        ws.launcher.sel = _first_real(ws.launcher)
        want = ws.launcher.selected().get("path")
        if tab == "make":
            ws.home.launch_selected()
        else:
            ws.home.change_selected()
        assert ws.screen == "menu", tab
        assert ws.wm.stack.kinds() == ["launcher", "menu"], tab
        ws.spine.exit()
        assert ws.screen == "launcher" and ws.launcher.tab == tab
        assert ws.launcher.selected().get("path") == want


# -- COPY and DEL moved onto Make -------------------------------------------

def _make_with(ws, title):
    ws.home.set_home_tab("make")
    ws.launcher.sel = next(i for i, it in enumerate(ws.launcher.items)
                           if it.get("title") == title)


def _verb_tap(ws, layer, verb):
    rects = hint_rects(layer)
    x, y, w, h = rects[verb]
    return hint_tap(layer, x + w // 2, y + h // 2)


def _extra(ws, title="Extra"):
    """A project of the kid's own on the shelf (a built-in is copied, never
    deleted)."""
    from runtime import moy_carts
    moy_carts.create(title, str(ws.carts_root), src="def _draw():\n    cls(1)\n",
                     type="game")
    ws.carts.apply(shelf(str(ws.carts_root)))


def test_make_carries_copy_and_delete(tmp_path):
    ws = _ws(tmp_path, sys_size=(800, 480))
    _extra(ws)
    layer = ws.launcher_layer
    ws.home.set_home_tab("make")
    ws.launcher.sel = 0
    assert layer.zone_verbs() == ("new",)            # the "+ New" card
    _make_with(ws, "Extra")
    assert layer.zone_verbs() == ("new", "change", "copy", "delete")


def test_copy_duplicates_the_selected_project(tmp_path):
    ws = _ws(tmp_path, sys_size=(800, 480))
    ws.home.set_home_tab("make")
    ws.launcher.sel = _first_real(ws.launcher)
    target = ws.launcher.selected()
    n0 = len(ws.carts.all)
    assert _verb_tap(ws, ws.launcher_layer, "copy")
    assert len(ws.carts.all) == n0 + 1
    assert any(c["title"] == target["title"] + " copy" for c in ws.carts.all)


def test_del_asks_before_the_cart_goes(tmp_path):
    """A delete is permanent (no Trash holds a cart), so DEL asks first:
    tests/test_delete_confirm.py answers it on every route and input."""
    from runtime import moy_carts
    ws = _ws(tmp_path, sys_size=(800, 480))
    moy_carts.create("Extra", str(ws.carts_root), src="def _draw():\n    cls(1)\n",
                     type="game")
    ws.carts.apply(shelf(str(ws.carts_root)))
    layer = ws.launcher_layer
    _make_with(ws, "Extra")
    n0 = len(ws.carts.all)
    assert layer.zone_verbs()[-1] == "delete"
    assert _verb_tap(ws, layer, "delete")
    assert ws.confirm.open and ws.confirm.title == "Delete Extra?"
    assert len(ws.carts.all) == n0                     # nothing goes before the answer


# -- desktop mode: the home in a window ------------------------------------

def _desk(tmp_path):
    ws = build_desktop_ws(tmp_path)
    drv = _drv(ws)
    ws.home.open_desk()
    drv.frame(1 / 30)
    return ws, drv


def test_projects_opens_the_home_in_a_window_on_make(tmp_path):
    from runtime.home_carousel import Carousel
    ws, drv = _desk(tmp_path)
    assert isinstance(ws.launcher, Carousel)          # the fullscreen home's own
    ws.wm._backdrop_layer._open_icon("projects")      # the desk's icon
    drv.frame(1 / 30)
    assert ws.wm.mode == "desktop"
    assert ws.wm.z_order == ["projects"]
    g = ws.projects_grid
    assert type(g) is Carousel and g is not ws.launcher and g.tab == "make"
    assert ws._content_layers["projects"] is ws.projects_layer
    # Switching the window's tab leaves the fullscreen home's alone.
    tab = ws.launcher.tab
    ws.home.set_home_tab("games", g)
    assert ws.launcher.tab == tab
    # A second PROJECTS brings it back to Make.
    ws.home.open_projects()
    assert g.tab == "make" and ws.wm.z_order == ["projects"]


def test_projects_window_is_a_normal_window(tmp_path):
    """It moves, resizes, minimises to a chip; its X closes it and never
    switches modes."""
    ws, drv = _desk(tmp_path)
    ws.home.open_projects()
    drv.frame(1 / 30)
    win = ws.wm.windows["projects"]
    lay = win.ctx.layout
    assert (lay.w, lay.h) == (win.content_rect()[2], win.content_rect()[3])
    ws.wm.close_window_kind("projects")
    drv.frame(1 / 30)
    assert ws.wm.mode == "desktop" and ws.wm.z_order == []
    assert ws.screen == "desk"


def test_a_make_pick_opens_the_editor_in_its_own_window(tmp_path):
    ws, drv = _desk(tmp_path)
    ws.home.open_projects()
    g = ws.projects_grid
    g.sel = _first_real(g)
    want = g.selected().get("path")
    ws.home.launch_selected(g)
    drv.frame(1 / 30)
    assert ws.wm.mode == "desktop"
    assert ws.wm.z_order == ["projects", "menu"]
    assert ws.cart.get("path") == want
    # The Editor window's X closes it, back to the home window.
    ws.wm.close_window_kind("menu")
    drv.frame(1 / 30)
    assert ws.wm.z_order == ["projects"] and ws.screen == "projects"


def test_a_games_pick_runs_in_a_window(tmp_path):
    ws, drv = _desk(tmp_path)
    ws.home.open_projects()
    g = ws.projects_grid
    ws.home.set_home_tab("games", g)
    g.sel = _first_real(g)
    ws.home.launch_selected(g)
    drv.frame(1 / 30)
    assert ws.wm.mode == "desktop"
    assert ws.wm.z_order == ["projects", "desktop"]   # the player's window
    assert ws.cart is not None


def test_an_apps_pick_opens_its_app_window(tmp_path):
    ws, drv = _desk(tmp_path)
    ws.home.open_projects()
    g = ws.projects_grid
    ws.home.set_home_tab("apps", g)
    i = next(i for i, it in enumerate(g.items) if it.get("title") == "Calc")
    g.sel = i
    ws.home.launch_selected(g)
    for _ in range(3):
        drv.frame(1 / 30)
    assert ws.wm.mode == "desktop"
    assert ws.wm.z_order == ["projects", "desktop"]


def test_the_window_draws_through_the_window_bar(tmp_path):
    """The window's bar is its lent zone alone (no OS widgets in a window);
    the zone owner is the window's home's tabs' row; its verbs carry no SEARCH."""
    ws, drv = _desk(tmp_path)
    ws.home.open_projects()
    drv.frame(1 / 30)
    assert ws.bar_layer._zone_owner("projects") is ws.projects_layer.bar_zone
    g = ws.projects_grid
    ws.home.set_home_tab("games", g)
    g.sel = _first_real(g)
    assert "search" not in ws.projects_layer.zone_verbs()
    ws.home.set_home_tab("make", g)
    g.sel = 0
    assert ws.projects_layer.zone_verbs() == ("new",)


def test_b_closes_the_window_alone(tmp_path):
    ws, drv = _desk(tmp_path)
    ws.spine.open_app(ws.app("files"))
    ws.home.open_projects()
    drv.frame(1 / 30)
    assert ws.wm.z_order == ["files", "projects"]
    ws.projects_layer.handle_input(_Keys({"b"}))
    drv.frame(1 / 30)
    assert ws.wm.mode == "desktop" and ws.wm.z_order == ["files"]
