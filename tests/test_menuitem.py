"""A game's own rows on the pause card (`moybyte.menuitem`, runtime/shell/
shell_cards.py's PauseMenu, `Player.menu`): the rows after Resume, chosen
with the pad, the keys and touch on the handheld and the desk, the run
given back hearing `moy_menu(index)`, on the Python and the Lua tier.
"""

import json

import pytest

from chrome import finger_px
from ws_helpers import build_desktop_ws, build_ws, make_drv, open_cart

_DT = 1 / 30

PY = """
import moybyte
got = []
ticks = [0]
def _init():
    moybyte.menuitem(2, "Swap sides")
    moybyte.menuitem(1, "Choose another game")
def moy_menu(index):
    got.append((index, ticks[0]))
    if index == 2:
        moybyte.menuitem(2, None)
def _update(dt):
    ticks[0] += 1
def _draw():
    cls(1)
"""

LUA = """
GOT, TICKS = 0, 0
function _init()
  moybyte.menuitem(1, "Choose another game")
  moybyte.menuitem(2, "Swap sides")
end
function moy_menu(index) GOT = GOT * 10 + index end
function _update(dt) TICKS = TICKS + 1 end
function _draw() cls(1) end
"""


def _py(tmp_path, desk=False, src=PY):
    from runtime import host_app
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    host_app.moy_carts.create("Rows", root, src=src, type="game")
    ws = build_desktop_ws(tmp_path) if desk else build_ws(tmp_path)
    drv = make_drv(ws)
    if desk:
        ws.home.open_desk()
    open_cart(ws, "Rows")
    _frames(drv, 3)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    return ws, drv


def _frames(drv, n=2):
    for _ in range(n):
        drv.frame(_DT)


def _key(drv, name):
    drv.press(name)
    _frames(drv)


def _pause(ws, drv):
    drv.system_key()
    _frames(drv, 1)                 # the card's first frame: its rows are stops
    assert ws.pause.open and not ws.pause.stopped
    return ws.pause


def _own(card):
    """The game's rows as the card offers them: on it after Resume, or
    behind Game menu."""
    if card._more:
        assert card.rows[1] == card.GAME_MENU and card.icons[1] == "game"
        return card._more
    return tuple(r for r, i in zip(card.rows, card.icons) if i == "game")


def _onto(drv, card, label):
    """The keys onto row `label`, through Game menu where it stands there."""
    if label not in card.rows:
        _onto(drv, card, card.GAME_MENU)
        _key(drv, "a")
        assert card.open and label in card.rows, card.rows
    for _ in range(len(card.rows)):
        if card.focused() == label:
            return
        _key(drv, "down")
    assert card.focused() == label, card.focused()


def test_the_games_rows_follow_resume_in_their_order(tmp_path):
    ws, drv = _py(tmp_path, desk=True)
    card = _pause(ws, drv)
    assert card.rows[:3] == ("Resume", "Choose another game", "Swap sides")
    assert card.rows[3:] == card.DESK_ITEMS[1:]
    assert card.icons[1:3] == ("game", "game")
    assert card.focused() == "Resume"


def test_one_row_stands_on_the_handhelds_card(tmp_path):
    ws, drv = _py(tmp_path, src=PY.replace('    moybyte.menuitem(2, "Swap sides")\n', "", 1))
    card = _pause(ws, drv)
    assert card.rows == ("Resume", "Choose another game", "Minimise", "Restart", "Quit")
    assert not card._more


FIVE = ("Choose another game", "Swap sides", "Fast forward", "Save the state", "Load the state")
PY5 = PY.replace('    moybyte.menuitem(2, "Swap sides")\n    moybyte.menuitem(1, "Choose another game")\n',
                 "".join('    moybyte.menuitem(%d, "%s")\n' % (i + 1, w) for i, w in enumerate(FIVE)))

# The glasses a card is held to: the T-Deck's, its 320x240 held upright, a
# handheld held upright with its tap floor, the same on its side, a big
# glass at font scale 3, and the desk's game in a window and full screen.
GLASSES = {
    "tdeck": {},
    "tdeck_upright": dict(sys_size=(240, 320), font_scale=1),
    "upright": dict(sys_size=(320, 480), font_scale=1, panel_diagonal_in=3.5),
    "side": dict(sys_size=(480, 320), font_scale=1, panel_diagonal_in=3.5),
    "big": dict(sys_size=(960, 720), font_scale=3),
    "desk_window": dict(sys_size=(1024, 600), font_scale=1, windowed=True, panel_diagonal_in=7.0),
    "desk_full": dict(sys_size=(1024, 600), font_scale=1, windowed=True, panel_diagonal_in=7.0),
}


def _on(tmp_path, glass, src):
    from runtime import host_app
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    host_app.moy_carts.create("Rows", root, src=src, type="game")
    ws = build_ws(tmp_path, **GLASSES[glass])
    drv = make_drv(ws)
    if glass.startswith("desk"):
        ws.home.open_desk()
    open_cart(ws, "Rows")
    _frames(drv, 3)
    if glass == "desk_window":
        ws.wm.play_in_window()
        _frames(drv, 3)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    if ws.plays_fullscreen():
        drv.system_key()
    else:
        ws.pause.show()
    _frames(drv, 4)
    assert ws.pause.open
    return ws, drv, ws.pause


@pytest.mark.parametrize("glass", list(GLASSES))
@pytest.mark.parametrize("src", [PY, PY5], ids=["two", "five"])
def test_the_card_is_as_tall_as_it_is_reckoned_and_lies_on_its_glass(tmp_path, glass, src):
    """`PauseMenu.card_h` is the card the toolkit lays out, whatever the
    glass, the scale and the rows; the card drawn lies whole on what it
    centres on, under the bar where one shows, with the game's rows on it
    or behind Game menu, and the second page lies there too."""
    ws, drv, card = _on(tmp_path, glass, src)
    own = FIVE if src is PY5 else ("Choose another game", "Swap sides")
    assert _own(card) == own

    def lies():
        x, y, w, h = card._host.box("Pause")
        assert h == card.card_h(len(card.rows)), (h, card.rows)
        sx, sy, sw, sh = card.surface()
        top = max(sy, ws.layout.cy) if card.shows_bar() else sy
        # the card's edge may tuck under the bar; its title row may not
        assert y + h <= sy + sh and y + 9 * ws.layout.fs >= top - 9 * ws.layout.fs, (y, h, top)
        # each row a finger's size at least on a glass whose diagonal is told
        least = finger_px(*ws.panel_wh, ws.panel_diagonal_in)
        small = [(r, card._host.box(r)[3]) for r in card.rows if card._host.box(r)[3] < least]
        assert not small, (small, least)

    lies()
    if card._more:
        _onto(drv, card, own[-1])
        _frames(drv, 3)
        assert card.rows == own and card.page == 2
        lies()


def test_rows_the_handhelds_card_cannot_hold_stand_behind_game_menu(tmp_path):
    ws, drv = _py(tmp_path, src=PY5)
    ns = ws.run.player.ns
    card = _pause(ws, drv)
    assert card.rows == ("Resume", "Game menu", "Minimise", "Restart", "Quit")
    assert card._more == FIVE
    _key(drv, "down")
    _key(drv, "a")
    assert card.open and card.rows == FIVE and card.focused() == FIVE[0]
    assert card._page.s._v["title"] == "Rows" and card._page.s._v["back_word"] == "Back"
    _key(drv, "b")                  # B: the first page again, the keys on Game menu
    assert card.open and card.rows[1] == "Game menu" and card.focused() == "Game menu"
    _key(drv, "a")
    for _ in range(3):
        _key(drv, "down")
    assert card.focused() == "Save the state"
    _key(drv, "a")
    assert not card.open and [g[0] for g in ns["got"]] == [4]
    card = _pause(ws, drv)          # a new pause opens on the first page
    assert card.page == 0 and card.rows[1] == "Game menu"
    _key(drv, "b")
    assert not card.open


def test_touch_reaches_a_row_behind_game_menu(tmp_path):
    ws, drv = _py(tmp_path, src=PY5)
    card = _pause(ws, drv)
    _frames(drv, 2)
    for label in ("Game menu", "Load the state"):
        b = card._host.box(label)
        assert b is not None, label
        drv.click(b[0] + b[2] // 2, b[1] + b[3] // 2)
        _frames(drv, 3)
    assert not card.open
    assert [g[0] for g in ws.run.player.ns["got"]] == [5]


def test_the_pad_chooses_a_row_and_the_game_hears_it_before_its_next_tick(tmp_path):
    ws, drv = _py(tmp_path)
    ns = ws.run.player.ns
    card = _pause(ws, drv)
    at = ns["ticks"][0]
    _onto(drv, card, "Swap sides")
    _key(drv, "a")
    assert not card.open and not ws.run.player.pace.paused
    assert ns["got"] == [(2, at)], "heard once, no tick of the game's between"
    assert ns["ticks"][0] > at, "the run was given back"
    # the row it took away is gone at the next pause, the other stays
    card = _pause(ws, drv)
    assert card.rows == ("Resume", "Choose another game", "Minimise", "Restart", "Quit")
    _key(drv, "b")                  # B resumes: no row is heard
    assert not card.open and ns["got"] == [(2, at)]


@pytest.mark.parametrize("desk", [False, True])
def test_touch_chooses_a_row(tmp_path, desk):
    ws, drv = _py(tmp_path, desk)
    card = _pause(ws, drv)
    _frames(drv, 2)
    for label in ("Game menu", "Choose another game") if card._more else ("Choose another game",):
        b = card._host.box(label)
        assert b is not None, label
        drv.click(b[0] + b[2] // 2, b[1] + b[3] // 2)
        _frames(drv, 3)
    assert not card.open
    assert [g[0] for g in ws.run.player.ns["got"]] == [1]


def test_restart_and_a_new_run_start_with_no_rows(tmp_path):
    src = PY.replace('moybyte.menuitem(2, "Swap sides")',
                     'if not cfg("again", 0): moybyte.menuitem(2, "Swap sides")')
    ws, drv = _py(tmp_path, src=src)
    pl = ws.run.player
    assert pl.menu == {1: "Choose another game", 2: "Swap sides"}
    pl.menu_item(3, "Left over")
    card = _pause(ws, drv)
    _key(drv, "down")
    for _ in range(card.rows.index("Restart") - 1):
        _key(drv, "down")
    assert card.focused() == "Restart"
    _key(drv, "a")
    _frames(drv, 2)
    assert pl.menu == {1: "Choose another game", 2: "Swap sides"}, "the run's own, made again"
    ws.spine.exit_to_caller()
    assert pl.menu is None


def test_a_row_is_one_of_five_with_a_label(tmp_path):
    import moybyte
    ws, drv = _py(tmp_path)
    pl = ws.run.player
    assert not pl.menu_item(0, "x") and not pl.menu_item(6, "x") and not pl.menu_item("1", "x")
    assert pl.menu_item(5, "A label far longer than the card has room to show")
    assert pl.menu[5] == "A label far longer than "[:24]
    assert pl.menu_item(5, "") and 5 not in pl.menu
    # a label the card already has is the card's: Quit stays the console's
    assert pl.menu_item(3, "Quit")
    card = _pause(ws, drv)
    assert card.rows.count("Quit") == 1 and card._own == {
        "Choose another game": 1, "Swap sides": 2}
    card.close()
    # a process with no run has no rows: the shell's, at the home
    ws.spine.exit_to_caller()
    _frames(drv)
    assert moybyte.menuitem(1, "Shell") == 0


def test_a_stop_card_and_a_match_show_no_rows_of_the_games(tmp_path):
    ws, drv = _py(tmp_path)
    card = ws.pause

    class _Match:
        index = 0

        def pause(self, on):
            pass

    ws.netplay = _Match()
    try:
        card.show()
        assert card.rows == card.HOST_MATCH_ITEMS and not card._own
        card._shut()
        ws.run.player.pace.resume()
    finally:
        ws.netplay = None
    ws.run.player.cart_error = "boom"
    card.show()
    assert card.stopped and "Choose another game" not in card.rows and not card._own


def test_a_lua_game_holds_the_same_rows_and_hears_its_choice(tmp_path):
    carts = tmp_path / "carts"
    d = carts / "lua_rows.moy"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps(
        {"title": "Lua Rows", "runtime": "lua", "main": "main.lua",
         "moybyte": {"type": "game"}}))
    (d / "main.lua").write_text(LUA)
    (d / "config.json").write_text("{}")
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    open_cart(ws, "Lua Rows")
    _frames(drv, 3)
    pl = ws.run.player
    assert pl.cart_error is None and pl.lua is not None, pl.cart_error
    assert pl.menu == {1: "Choose another game", 2: "Swap sides"}
    card = _pause(ws, drv)
    assert _own(card) == ("Choose another game", "Swap sides")
    _onto(drv, card, "Swap sides")
    _key(drv, "a")
    _frames(drv, 2)
    assert not card.open and pl.cart_error is None, pl.cart_error
    assert pl.lua.get_global("GOT") == 2


def _compiled(tmp_path, native):
    """tests/fixtures/wasm/menu.moy built to main.wasm, and with `native`
    to this machine's module too, opened."""
    import os
    from runtime import host_app, moy_wasm
    from tools import elf_cart, wasm_cart
    if not moy_wasm.available():
        pytest.skip("no host wasm binding")
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "wasm", "menu.moy")
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    dst = os.path.join(root, "menu.moy")
    try:
        wasm_cart.build(src, dst, [], signed=False)
    except wasm_cart.ToolchainMissing as exc:
        pytest.skip(str(exc))
    if native:
        elf_cart.build(dst, dst, ["host"], signed=False)
    ws = build_ws(tmp_path)
    if native:
        if "elf" not in ws.runtimes:
            pytest.skip("no host native tier")
        # the user's choice of the native module (app_perms.tier_of)
        import app_perms
        ws.consent.opt(app_perms.app_id({"id": "local.menu", "title": "Menu C"}),
                       "full_access", True)
    drv = make_drv(ws)
    open_cart(ws, "Menu C")
    _frames(drv, 3)
    pl = ws.run.player
    assert pl.cart_error is None and pl.lua is not None, pl.cart_error
    return ws, drv, pl


def test_a_native_game_holds_rows_and_its_hook_hears_the_choice(tmp_path):
    """A compiled cart's native module (sdk/src/moycart.c): its rows through
    the OS row `moybyte.menuitem`, the choice the message `moy_menu`, which
    the SDK's frame loop hands its `moy_menu(index)` before the next update."""
    from runtime.elf_run import ElfGame
    ws, drv, pl = _compiled(tmp_path, True)
    assert isinstance(pl.lua, ElfGame)
    assert pl.menu == {1: "Choose another game", 2: "Swap sides"}
    cv = ws.run.canvas
    assert cv.pix(5, 5) == 1
    card = _pause(ws, drv)
    assert _own(card) == ("Choose another game", "Swap sides")
    _onto(drv, card, "Swap sides")
    _key(drv, "a")
    _frames(drv, 4)
    assert not card.open and pl.cart_error is None, pl.cart_error
    assert cv.pix(5, 5) == 11, "row 2 was not heard"
    assert pl.menu == {1: "Choose another game"}, "the row it took away"
    card = _pause(ws, drv)
    _onto(drv, card, "Choose another game")
    _key(drv, "a")
    _frames(drv, 4)
    assert cv.pix(5, 5) == 8, "row 1 was not heard"


def test_a_wasm_game_holds_rows_through_the_app_imports(tmp_path):
    """The wasm module of the same source: its rows through moybyte.app's
    `moybyte_menuitem`; the choice is the message `moy_menu` on its queue."""
    ws, drv, pl = _compiled(tmp_path, False)
    assert pl.menu == {1: "Choose another game", 2: "Swap sides"}
    card = _pause(ws, drv)
    assert _own(card) == ("Choose another game", "Swap sides")
    _onto(drv, card, "Choose another game")
    _key(drv, "a")
    _frames(drv, 3)
    assert not card.open and pl.cart_error is None, pl.cart_error


def test_a_native_game_that_only_reads_its_pmem_keeps_it(tmp_path):
    """A native game leaves its pmem image with the console where it moved
    (native/moy_elf/moy_os.h, THE PMEM). One that wrote nothing has left
    none, and its end keeps the cart's cells as they are: the record's
    empty image was written over them, so a run that only read lost what an
    earlier one kept (Retro's library names its last pick in a cell its
    games never write)."""
    ws, drv, pl = _compiled(tmp_path, True)
    cells = ws.run.project.pmem
    cells.cell(5, 77)
    ws.spine.exit_to_caller()
    _frames(drv)
    open_cart(ws, "Menu C")
    _frames(drv, 3)
    assert ws.run.project.pmem.cell(5) == 77, "the first run's end wiped the cells"
    # a run that writes hands its whole image: the cell it read stays, with its own
    card = _pause(ws, drv)
    _onto(drv, card, "Choose another game")
    _key(drv, "a")
    _frames(drv, 4)
    ws.spine.exit_to_caller()
    _frames(drv)
    open_cart(ws, "Menu C")
    _frames(drv, 3)
    pm = ws.run.project.pmem
    assert (pm.cell(0), pm.cell(5)) == (1, 77)


def _busy_ms():
    """The processor time this process's threads take in 200 ms."""
    import time
    t0 = time.process_time()
    time.sleep(0.2)
    return (time.process_time() - t0) * 1000


@pytest.mark.parametrize("how", ["its queue closed", "a soft reset"])
def test_a_native_game_the_console_let_go_of_leaves_no_task(tmp_path, how):
    """Its frame loop waits on its event queue. With the queue gone the wait
    answered at once, and the game's task took a core for good; a soft reset
    ended the services alone and left the game's task and memory."""
    from runtime import elf_binding, moy_evq
    _ws, _drv, pl = _compiled(tmp_path, True)
    pid = pl.lua.pid
    assert elf_binding.info(pid) is not None
    if how == "a soft reset":
        assert elf_binding.services_end() == 1
        assert elf_binding.info(pid) is None
    else:
        moy_evq.close(pid)
    assert _busy_ms() < 100
