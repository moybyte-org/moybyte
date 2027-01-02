"""Where the Editor lands when a cart opens in it (`EditorApp.open`,
docs/shell_ux_v1.md §4): Config's cards where the cart has them, else
Blocks for a program made of blocks that has not graduated, else Code,
on a handheld and on the desk alike; and the desk's focused pane keeps
the content it shows when its window is un-maximised or maximised, which
places the workspace's panes in another order (`EditorDesk._refocus`)."""

import pytest

from runtime import host_app
from runtime import moy_carts
from runtime import editor_panes as P
from ws_helpers import no_unlock_banner, quiesce, shelf_cart

DT = 1 / 30


def _ws(path, desk):
    if desk:
        ws = host_app.build_workstation(str(path / "carts"), sys_size=(1024, 600),
                                        panel_diagonal_in=7.0, font_scale=1, windowed=True)
    else:
        ws = host_app.build_workstation(str(path / "carts"))
    no_unlock_banner(ws)
    quiesce(ws)
    if desk:
        ws.home.open_desk()
    return ws


def _drawn(ws, fn):
    """`fn()` in the layout the desk last drew in: the Editor window's,
    which a window short of the glass places in its own arrangement."""
    was, ws.layout = ws.layout, ws.editor_desk._drew_in
    try:
        return fn()
    finally:
        ws.layout = was


def _focused_tab(ws):
    d = ws.editor_desk
    return _drawn(ws, lambda: P.CONTENTS[d.tab_of(d.focused()[0])][2])


@pytest.mark.parametrize("desk", (False, True), ids=("handheld", "desk"))
@pytest.mark.parametrize("title, graduated, tab", (
    ("Coin Quest", False, "blocks"),
    ("Tap Only Red", False, "blocks"),
    ("Coin Quest", True, "code"),
    ("Calc", False, "code"),
    ("Star Catcher", False, "cards"),
))
def test_a_cart_opens_on_its_gentlest_rung(tmp_path, desk, title, graduated, tab):
    ws = _ws(tmp_path, desk)
    cart = shelf_cart(ws, title)
    if graduated:
        moy_carts.set_graduated(cart["path"], True)
    ws.open_in_editor(cart)
    drv = host_app.ConsoleDriver(ws)
    drv.frame(DT)
    assert ws.screen == "menu" and not ws.editor_app.junior
    assert bool(ws.cart.get("graduated")) is graduated
    assert ws.editor_app.tab == tab
    if desk and not graduated:
        # (a graduated block cart's Code workspace still places its blocks,
        # the focus on the Palette: not this test's)
        assert _focused_tab(ws) == tab


def test_moys_jump_opens_in_junior_on_a_handheld_and_leaves_to_its_blocks(tmp_path):
    """The first ten minutes' cart (#129) is Junior's on every glass, and in
    the full Editor blocks, not the 400 lines they make."""
    ws = _ws(tmp_path, False)
    ws.open_in_editor(shelf_cart(ws, "Moy's Jump"))
    host_app.ConsoleDriver(ws).frame(DT)
    assert ws.editor_app.junior
    ws.editor_app.leave_junior()
    assert not ws.editor_app.junior
    assert ws.editor_app.tab == "blocks"


@pytest.mark.parametrize("desk", (False, True), ids=("handheld", "desk"))
def test_a_new_game_opens_in_junior_where_one_thrown_away_had_left_it(tmp_path, desk):
    """The next new game has the name and the folder of the one thrown away,
    and nothing else of it: not that the full Editor was open on it, nor its
    star or its plays."""
    ws = _ws(tmp_path, desk)
    drv = host_app.ConsoleDriver(ws)
    paths = []
    for _ in range(2):
        ws.home.new_kind("junior")
        drv.frame(DT)
        paths.append(ws.cart["path"])
        game = next(c for c in ws.carts.all if c["path"] == paths[-1])
        assert ws.editor_app.junior
        assert not ws.carts.is_favorite(game) and ws.carts.plays(game) is None
        ws.editor_app.leave_junior()
        ws.home.go_home()
        drv.frame(DT)
        ws.carts.toggle_favorite(game)
        ws.carts.note_recent(game)
        ws.carts.delete(game)
        drv.frame(DT)
    assert paths[0] == paths[1]


def _toggle(ws, drv):
    """The Editor's window un-maximised to a rect short of the glass, or
    maximised again."""
    win = ws.wm.windows["menu"]
    if win.saved is None and win.w == ws.wm.root_canvas.w:
        win.saved = (120, 70, 892, 509)
    ws.wm.toggle_max(win)
    for _ in range(2):
        ws.mark_dirty()
        drv.frame(DT)


def test_the_focused_pane_keeps_its_content_across_a_resize(tmp_path):
    """The Code workspace of a block cart places the Palette, Blocks, the
    Scene and the made code as four panes on the whole glass and folds the
    Palette and the made code into the Scene's tabs in a smaller window:
    the keys stay on Blocks, and on the Palette in whichever pane shows it."""
    ws = _ws(tmp_path, True)
    ws.open_in_editor(shelf_cart(ws, "Coin Quest"))
    ws.editor_app.set_tab("blocks")
    drv = host_app.ConsoleDriver(ws)
    drv.frame(DT)
    d = ws.editor_desk
    panes = lambda: _drawn(ws, d.panes)                             # noqa: E731
    focused = lambda: _drawn(ws, lambda: d.focused()[0])            # noqa: E731
    full = len(panes())
    assert _focused_tab(ws) == "blocks"
    for _ in range(2):
        _toggle(ws, drv)
        assert _focused_tab(ws) == "blocks", panes()
    assert len(panes()) == full
    n = next(i for i, (pane, _r, _p) in enumerate(panes()) if pane == ("palette",))
    _drawn(ws, lambda: d.focus_pane(n))
    drv.frame(DT)
    _toggle(ws, drv)
    assert len(panes()) < full
    pane = focused()
    assert pane != ("palette",) and d.tab_of(pane) == "palette", panes()
    _toggle(ws, drv)
    assert focused() == ("palette",), panes()
