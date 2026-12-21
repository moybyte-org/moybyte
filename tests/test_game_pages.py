"""A game's pages on the UI tree (docs/future/world2d_2026-12.md §B3, spike S1):
Harpoon UI (tests/fixtures/game_ui/harpoon_ui.moy) is Harpoon Pop with its
title, player pick and game over as pages that pause the game over its held
frame, skinned from the cart's sheet (`ui.skin`), and with `hud_layer` on,
its score line a `world="run"` page painted into a layer on change
(runtime/run/player_tree.py's GameTree).

Pinned here: the menus answer the keys alone and the gamepad alone; a
pausing page stops the game's ticks and draws only when what it shows moves;
`back=False` holds a page against B; the running page repaints only when
its state moves; and the title over the held frame, and the band, as pixels.
"""

import json
import hashlib
import random
import shutil
from pathlib import Path

import pytest

import pixel_goldens
import ui_draw
from runtime import host_app
from runtime import moy_input as _mi
from ws_helpers import make_drv, no_unlock_banner, open_cart, quiesce

TITLE = "Harpoon UI"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "game_ui"

# What the frames draw (sha256, first 16 hex digits): look at the PNG a
# moved one writes before taking it (pixel_goldens).
GOLDEN = {
    "title": "fa043927d0b4b254",
    "pick_down": "897856dbe2734356",
    "hud": "774d9fc5609cdbaa",
}


@pytest.fixture(autouse=True)
def _keys():
    was = ui_draw.input_kind()
    ui_draw.input_kind("tdeck")
    yield
    ui_draw.input_kind(was)


def _open(tmp_path, **config):
    random.seed(7)
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    no_unlock_banner(ws)
    shutil.copytree(FIXTURES / "harpoon_ui.moy", Path(ws.carts_root) / "harpoon_ui.moy")
    ws.carts.rescan()
    open_cart(ws, TITLE)
    if config:
        ws.run.project.config.update(config)
        ws.saves.apply()
    drv = make_drv(ws)
    quiesce(ws)
    _frames(drv, 4)
    return ws, drv


def _frames(drv, n):
    for _ in range(n):
        drv.frame(1 / 30)


def _gt(ws):
    return ws.run.player.game_ui


def _top(ws):
    eng = _gt(ws).eng
    return None if eng is None or eng._shut else eng.pages[-1].__name__


def _press(drv, name):
    drv.press(name)
    _frames(drv, 2)


def _key(drv, code):
    drv.key_down(code)
    _frames(drv, 1)
    drv.key_up(code)
    _frames(drv, 1)


def _bubbles(ws):
    return [(b.x, b.y) for b in ws.ns["bubbles"]]


def _check(ws, name, rect=None):
    cv = ws.run.canvas
    quiesce(ws)
    x, y, w, h = rect or (0, 0, cv.w, cv.h)
    rows = pixel_goldens.rgb565_rows(cv._buf, cv.w, cv.h)
    rows = [r[3 * x:3 * (x + w)] for r in rows[y:y + h]]
    got = hashlib.sha256(b"".join(rows)).hexdigest()[:16]
    png = pixel_goldens.check(name, got, GOLDEN[name], lambda: rows, w, h)
    assert got == GOLDEN[name], "%s drew %s (GOLDEN pins it): look at it before taking it%s" % (
        name, got, pixel_goldens.message([png]))


def test_the_title_pauses_the_game_and_draws_on_change(tmp_path):
    ws, drv = _open(tmp_path)
    assert _top(ws) == "title"
    gt = _gt(ws)
    assert gt.holds()
    was = _bubbles(ws)
    _frames(drv, 10)
    assert _bubbles(ws) == was                  # no tick under a pausing page
    assert not gt.dirty                         # nothing it shows moved: nothing drawn
    cv = ws.run.canvas
    before = bytes(cv._buf)
    _frames(drv, 3)
    assert bytes(cv._buf) == before


def test_the_menus_answer_the_keys_alone(tmp_path):
    ws, drv = _open(tmp_path)
    _key(drv, 0x0D)                             # Enter: Play
    assert _top(ws) == "pick"
    _key(drv, _mi.KEY_DOWN)
    assert _gt(ws).host.focused() == "multi"
    _key(drv, _mi.KEY_UP)
    assert _gt(ws).host.focused() == "single"
    _key(drv, 27)                               # Esc: back to the title
    assert _top(ws) == "title"
    _key(drv, 27)                               # the title's back=False holds it
    assert _top(ws) == "title"
    _key(drv, 0x0D)
    _key(drv, 0x0D)                             # Single player
    assert _top(ws) is None and not _gt(ws).holds()
    was = _bubbles(ws)
    _frames(drv, 5)
    assert _bubbles(ws) != was                  # the game runs


def test_the_menus_answer_the_gamepad_alone(tmp_path):
    ws, drv = _open(tmp_path)
    _press(drv, "b")
    assert _top(ws) == "title"
    _press(drv, "a")
    assert _top(ws) == "pick"
    _press(drv, "down")
    assert _gt(ws).host.focused() == "multi"
    _press(drv, "b")
    assert _top(ws) == "title"
    _press(drv, "a")
    _press(drv, "a")
    assert _top(ws) is None
    assert ws.ns["mode"] == "play"


def test_game_over_holds_against_b_and_retry_plays_again(tmp_path):
    ws, drv = _open(tmp_path, lives=1)
    _press(drv, "a")
    _press(drv, "a")
    for _ in range(900):
        if _top(ws) == "over":
            break
        _frames(drv, 1)
    assert _top(ws) == "over", "the hunter was never hit"
    _press(drv, "b")
    assert _top(ws) == "over"
    _press(drv, "a")                            # Retry: a new game, its title over its first frame
    _frames(drv, 2)
    assert _top(ws) == "title"
    assert ws.ns["score"] == 0


def test_the_title_and_the_pick_as_pixels(tmp_path):
    ws, drv = _open(tmp_path)
    _check(ws, "title")
    _press(drv, "a")
    _press(drv, "down")
    _check(ws, "pick_down")


def test_the_running_page_paints_its_band_only_when_its_state_moves(tmp_path):
    ws, drv = _open(tmp_path, hud_layer=1, autoplay=1)
    gt = _gt(ws)
    assert _top(ws) == "hud" and not gt.holds()
    painted = []
    real = gt._paint

    def paint(*a):
        painted.append(ws.ns["score"])
        real(*a)
    gt._paint = paint
    seen = set()
    for _ in range(240):
        _frames(drv, 1)
        seen.add(ws.ns["score"])
    assert len(seen) > 1, "autoplay scored nothing"
    assert len(painted) <= len(seen) + 2        # a paint a change, not a frame
    _check(ws, "hud", (0, 0, 320, 16))


# -- Tiny Bag (tests/fixtures/game_ui/inventory.moy, spike S2): `ui.items` ------

GOLDEN.update({"bag_lifted": "0096d0448ff3d760", "skinned": "4b41957c1adac3c2"})


def _bag(tmp_path):
    random.seed(7)
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    no_unlock_banner(ws)
    shutil.copytree(FIXTURES / "inventory.moy", Path(ws.carts_root) / "inventory.moy")
    ws.carts.rescan()
    open_cart(ws, "Tiny Bag")
    drv = make_drv(ws)
    quiesce(ws)
    _frames(drv, 4)
    _press(drv, "a")                            # A opens the bag
    return ws, drv


def _cells(ws, name):
    return [(r._f["tile"], r._f["count"]) for r in _gt(ws).decl.state._v[name]]


def test_the_bag_opens_over_the_held_game_and_b_closes_it(tmp_path):
    ws, drv = _bag(tmp_path)
    assert _top(ws) == "bag" and _gt(ws).holds()
    assert _gt(ws).host.focused() == "bag"
    x = ws.ns["x"]
    _press(drv, "right")
    assert ws.ns["x"] == x                      # the d-pad is the bag's: the game is paused
    _press(drv, "b")
    assert _top(ws) is None
    _press(drv, "right")
    assert ws.ns["x"] > x


def test_the_keys_lift_carry_and_drop_an_item_from_the_bag_into_the_chest(tmp_path):
    ws, drv = _bag(tmp_path)
    bag, chest = _cells(ws, "bag"), _cells(ws, "chest")
    _key(drv, 0x0D)                             # Enter lifts the sword
    assert _gt(ws).lift is not None
    _key(drv, _mi.KEY_DOWN)
    _key(drv, _mi.KEY_DOWN)                     # past the bag's last row: into the chest
    assert _gt(ws).host.focused() == "chest"
    _key(drv, 0x0D)                             # dropped on the key: they trade cells
    assert _gt(ws).lift is None
    assert _cells(ws, "bag")[0] == chest[0] and _cells(ws, "chest")[0] == bag[0]


def test_b_puts_a_lifted_item_back_and_leaves_the_bag_open(tmp_path):
    ws, drv = _bag(tmp_path)
    bag = _cells(ws, "bag")
    _press(drv, "a")
    _press(drv, "right")
    _press(drv, "b")
    assert _gt(ws).lift is None and _top(ws) == "bag"
    assert _cells(ws, "bag") == bag


def test_a_finger_drags_an_item_to_another_cell(tmp_path):
    ws, drv = _bag(tmp_path)
    g = _gt(ws)._grids["bag"]
    x, y = g.at
    bag = _cells(ws, "bag")
    drv.touch(x + 24 + 12, y + 12)              # the potions
    _frames(drv, 2)
    drv.touch_drag(x + 2 * 24 + 12, y + 30)
    _frames(drv, 2)
    drv.touch_drag(x + 2 * 24 + 12, y + 24 + 12)
    _frames(drv, 2)
    drv.touch_up()
    _frames(drv, 2)
    got = _cells(ws, "bag")
    assert got[6] == bag[1] and got[1] == bag[6]


def test_the_bag_as_pixels_an_item_lifted(tmp_path):
    ws, drv = _bag(tmp_path)
    _press(drv, "a")
    _press(drv, "right")
    _check(ws, "bag_lifted")


def test_a_cell_step_paints_its_two_cells_alone_and_the_pixels_of_a_whole_paint(tmp_path):
    """A step of the bag's cursor paints the page clipped to the two cells
    it moved between (and the carried item raised over them), the held
    frame put back under them alone; the
    canvas is then what a whole paint of the page draws, step after step,
    a lift and a drop between."""
    ws, drv = _bag(tmp_path)
    gt, cv = _gt(ws), ws.run.canvas
    clips = []
    real = gt._paint

    def paint(*a):
        clips.append((cv._clip_x0 - cv._ox, cv._clip_y0 - cv._oy, cv._clip_x1 - cv._clip_x0,
                      cv._clip_y1 - cv._clip_y0))
        return real(*a)
    gt._paint = paint
    for k in ("a", "right", "right", "down", "left", "a", "up", "right", "a", "left"):
        del clips[:]
        _press(drv, k)
        boxed = bytes(cv._buf)
        if k != "a":
            g = gt._grids["bag"]
            x, y = g.at
            assert len(clips) == 1 and clips[0][2:] in ((2 * 24, 26), (24, 2 * 24 + 2)), (k, clips)
            assert x <= clips[0][0] and y - 2 <= clips[0][1], (k, clips, g.at)
        gt.dirty = True
        _frames(drv, 1)
        assert clips[-1] == (0, 0, cv.w, cv.h), (k, clips)     # it painted whole
        assert bytes(cv._buf) == boxed, k


def test_a_step_on_a_frame_that_draws_nothing_still_moves_the_focus(tmp_path):
    """A paced game's frame may draw nothing (render=False, #217): a key the
    page took on one acts all the same, in the pass that paints it."""
    ws, drv = _bag(tmp_path)
    pl = ws.run.player
    real = pl.tick

    def tick(dt, render=True):
        real(dt, False)
    pl.tick = tick
    _press(drv, "down")
    _press(drv, "down")                         # past the bag's last row
    pl.tick = real
    _frames(drv, 1)
    assert _gt(ws).host.focused() == "chest"


def test_a_press_the_page_took_is_not_the_game_s_when_it_resumes(tmp_path):
    """Tiny Bag ticks at 30 Hz: a frame that runs no tick keeps its press
    edges for the next tick (#217). A press a page took is spent, so the
    game resuming under it never sees the A that lifted an item (and
    opens the bag again on it)."""
    ws, drv = _bag(tmp_path)
    for name in ("a", "b", "b"):            # lift, put back, close
        drv.press(name)
        for _ in range(4):
            drv.frame(1 / 120)
    for _ in range(8):
        drv.frame(1 / 120)
    assert _top(ws) is None


def test_a_running_page_shorter_than_a_row_refuses_its_row(tmp_path):
    """Harpoon UI's score band is 16 pixels tall: a label line fits it, a
    row (22) would be cut at its foot, and a running page never scrolls."""
    src = (FIXTURES / "harpoon_ui.moy" / "main.py").read_text()
    row = src.replace('''        ui.label("SCORE {score}  LV {level}  LIVES {lives}")''',
                      '''        with ui.row("hudrow"):
            ui.label("SCORE {score}")
            ui.label("LV {level}")''', 1)
    assert row != src
    random.seed(7)
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    no_unlock_banner(ws)
    dst = Path(ws.carts_root) / "harpoon_ui.moy"
    shutil.copytree(FIXTURES / "harpoon_ui.moy", dst)
    (dst / "main.py").write_text(row)
    m = json.loads((dst / "manifest.json").read_text())
    m["moybyte"]["config"]["hud_layer"] = 1
    (dst / "manifest.json").write_text(json.dumps(m))
    ws.carts.rescan()
    open_cart(ws, "Harpoon UI")
    drv = make_drv(ws)
    for name in ("a", "a", "a"):            # Play, Single player: the game runs under its band
        _press(drv, name)
    _frames(drv, 4)
    assert "N01" in str(ws.cart_error) and "row" in str(ws.cart_error)


SKINNED = '''
s = ui.state(sound=True)
ui.skin(panel=32, focus=35, item=38, button=41, ink=7, dim=6, focus_ink=10, key=14)

def play():
    ui.pop()

ui.action("play", "Play", play)
ui.action("quit", "Quit", play)

def menu():
    with ui.page("", back=False):
        with ui.popover("card", w=150):
            ui.label("MENU")
            ui.button("play")
            ui.toggle("Sound", "sound")
            ui.link("quit")

def _init():
    pass

def _update(dt):
    if btnp("a"):
        ui.push(menu)

def _draw():
    cls(3)
'''


def test_a_skinned_page_draws_every_part_from_the_skin_alone(tmp_path):
    """Under ui.skin a page's every part draws the skin's blocks, and no
    theme glyph decorates them (the link's chevron): a button, a toggle
    and a link on a popover's card, Tiny Bag's sheet as the skin."""
    random.seed(7)
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    no_unlock_banner(ws)
    dst = Path(ws.carts_root) / "skinned.moy"
    shutil.copytree(FIXTURES / "inventory.moy", dst)
    (dst / "main.py").write_text(SKINNED)
    m = json.loads((dst / "manifest.json").read_text())
    m["title"], m["id"] = "Skinned", "moybyte.skinned"
    (dst / "manifest.json").write_text(json.dumps(m))
    ws.carts.rescan()
    open_cart(ws, "Skinned")
    drv = make_drv(ws)
    quiesce(ws)
    _frames(drv, 4)
    _press(drv, "a")
    _press(drv, "down")                         # the focus on the toggle
    assert ws.cart_error is None
    _check(ws, "skinned")


def test_a_cell_steps_paint_runs_only_the_grids_its_box_shows(tmp_path):
    """A canvas whose rect the paint's clip leaves out whole is not run: a
    step in the bag runs the bag's draw alone, the chest's when the box is
    on it, and a whole paint runs both."""
    ws, drv = _bag(tmp_path)
    gt = _gt(ws)
    eng, ran = gt.eng, []
    real = eng._draw

    def draw(node, *a):
        ran.append(eng._draws[node].__self__.key)
        return real(node, *a)
    eng._x.on_draw(draw)
    _press(drv, "right")
    assert ran == ["bag"], ran
    for k in ("down", "down"):
        _press(drv, k)
    del ran[:]
    _press(drv, "right")
    assert gt.host.focused() == "chest" and ran == ["chest"], ran
    del ran[:]
    gt.dirty = True
    _frames(drv, 1)
    assert sorted(ran) == ["bag", "chest"], ran
