"""The Blocks editor under a finger (#93, stage 1): every block's picture,
the outline's rows and slots sized for touch on the desk, and the number
picker a small range opens instead of the keypad."""

import sys
from pathlib import Path

import pytest
from ws_helpers import shelf, select_on_home, shelf_cart

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from runtime import blocks  # noqa: E402
from runtime import moy_carts  # noqa: E402
from blocks_helpers import go_to_insert  # noqa: E402
import make_icons  # noqa: E402


def _ws(tmp_path, desk):
    from runtime import host_app
    root = str(tmp_path / "carts")
    if desk:
        ws = host_app.build_workstation(root, sys_size=(1024, 600), panel_diagonal_in=7.0,
                                        font_scale=1, windowed=True)
        ws.home.open_desk()
        ws.open_in_editor(shelf_cart(ws, "Moy's Jump"))
        ws.editor_app.leave_junior()        # its Blocks in the full Editor
        ws.text.set_menu_view("blocks")
    else:
        ws = host_app.build_workstation(root)
        moy_carts.create("Touch Cart", root, type="game")
        ws.launcher.items = shelf(root)
        select_on_home(ws, "Touch Cart")
        ws.open()
        ws.text.open_blocks()
    for _ in range(3):
        ws.frame(1 / 30)
    return ws


def _frames(ws, n=3):
    for _ in range(n):
        ws.mark_dirty()
        ws.frame(1 / 30)


def _with_block(ws, tid, p=None):
    """A `tid` block inserted under the first hat, the cursor on it."""
    be = ws.block_ui.blocks_ed
    go_to_insert(be, 1)
    blk = be.insert_block(tid, p or {})
    be.cur = next(i for i, r in enumerate(be.rows) if r.block is blk)
    _frames(ws)
    return blk


# -- the pictures -------------------------------------------------------------

def test_every_block_has_a_picture_and_the_pack_is_built_from_its_art():
    from runtime import block_pictures
    names = block_pictures.names()
    for tid in blocks.CATALOG:
        assert tid in names, tid + " has no picture"
    for extra in ("next_level", "level_again"):
        assert extra in names
    assert (ROOT / "native/moy_ui/icons/blocks/blocks.pic").read_bytes() == make_icons.pictures_pack()


def test_a_picture_is_its_art_in_one_ink():
    from runtime import block_pictures
    art = make_icons_art()["change_my_y"]
    img = block_pictures.image("change_my_y", 9)
    assert (img.w, img.h) == (16, 16)
    want = bytes(9 if ch == "#" else block_pictures.CLEAR for row in art for ch in row)
    assert bytes(img.pix) == want
    assert block_pictures.image("change_my_y", 9) is img          # kept, not made again
    assert block_pictures.image("no_such_block", 9) is None


def make_icons_art():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "block_picture_art", ROOT / "native/moy_ui/icons/blocks/block_picture_art.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.PICTURES


def test_a_frozen_image_carries_the_pictures():
    lines = "\n".join(make_icons.module_lines("handheld"))
    assert "'blocks.pic'" in lines


# -- rows and slots for a finger ----------------------------------------------

def test_desk_rows_are_a_finger_tall_and_the_handheld_keeps_its_pitch(tmp_path):
    ws = _ws(tmp_path, desk=True)
    lay = ws.block_ui.block_layout
    assert ws.block_ui.row_h() >= 36 and lay.hit >= 44
    assert lay.pic == 2                       # the 16-pixel pictures at 32
    hh = _ws(tmp_path / "hh", desk=False)
    assert hh.block_ui.row_h() == 22 and hh.block_ui.block_layout.pic == 1


@pytest.mark.parametrize("desk", (True, False))
def test_a_slot_tap_lands_beside_its_value(tmp_path, desk):
    """A one-digit value's target is a finger wide on the desk, bleeding past
    its glyphs, and two slots side by side split the gap between them."""
    ws = _ws(tmp_path, desk)
    ui = ws.block_ui
    blk = _with_block(ws, "move_actor_to", {"x": 5, "y": 7})
    be = ui.blocks_ed
    row = be.rows[be.cur]
    rx = ui._row_x(row)
    slots = be.slots(blk)
    spans = ui._slot_spans(blk, slots, rx + ui._text_off(False))
    (x0, x1), (y0, y1) = spans
    assert x1 <= y0
    for si, (a, b) in enumerate(spans):
        assert ui._blk_slot_at_x(blk, rx, (a + b) // 2) == si
    if desk:
        gap_mid = (x1 + y0) // 2
        assert ui._blk_slot_at_x(blk, rx, gap_mid - 1) == 0
        assert ui._blk_slot_at_x(blk, rx, gap_mid + 1) == 1
        assert x1 - x0 < 44                          # the glyph is narrower than a finger,
        assert ui._blk_slot_at_x(blk, rx, x0 - 8) == 0   # and its target is not
        assert ui._blk_slot_at_x(blk, rx, y1 + 8) == 1
    else:                                            # a handheld's targets are its glyphs
        assert ui._blk_slot_at_x(blk, rx, x0 - 2) is None
        assert ui._blk_slot_at_x(blk, rx, y1 + 2) is None
    assert ui._blk_slot_at_x(blk, rx, rx + 2) is None      # the picture is no slot


def test_a_tap_on_a_value_through_the_page_picks_its_slot(tmp_path):
    """The handheld's glass is the page's: a tap on the second value, by
    the label's measured runs in its proportional face, picks that slot."""
    from runtime import host_app
    ws = _ws(tmp_path, desk=False)
    ui = ws.block_ui
    blk = _with_block(ws, "move_actor_to", {"x": 5, "y": 7})
    be = ui.blocks_ed
    x, y, w, h = ui._cur_at
    spans = ui._slot_spans(blk, be.slots(blk), ui._row_x(be.rows[be.cur]) + ui._text_off(False))
    drv = host_app.ConsoleDriver(ws)
    drv.click((spans[1][0] + spans[1][1]) // 2, y + h // 2)
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    assert ui.blk_slot == 1
    ui.cancel_prompt()
    drv.frame(1 / 30)
    drv.click((spans[0][0] + spans[0][1]) // 2, y + h // 2)
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    assert ui.blk_slot == 0 and ui.blk_pick is None and ui.blk_val is not None


# -- the number picker --------------------------------------------------------

def test_a_small_range_opens_the_picker_and_a_cell_sets_it(tmp_path):
    ws = _ws(tmp_path, desk=True)
    ui = ws.block_ui
    blk = _with_block(ws, "repeat", {"times": 3})
    ui._blk_a()
    assert ui.blk_kbd is None and ui.blk_pick is not None
    p = ui.blk_pick
    assert (p["lo"], p["hi"]) == (1, 10) and p["sel"] == 2     # opens on the 3
    _frames(ws)
    assert ui.s.picking
    assert ui.block_layout.pick_cell >= 64
    ui.pick_number(6)
    assert blk["p"]["times"] == 7 and ui.blk_pick is None
    _frames(ws)
    assert not ui.s.picking


def test_the_picker_hangs_off_its_row_and_leaves_it_in_view(tmp_path):
    ws = _ws(tmp_path, desk=True)
    ui = ws.block_ui
    _with_block(ws, "wait", {"secs": 2})
    ui._blk_a()
    _frames(ws, 4)
    x, y, w, h = ui._cur_at
    assert ui.s.pick_at == "%d %d %d %d" % (x, y, w, h)
    card = ui._host.box("pick_pad") or ui.page().rect_of("pick_pad")
    assert card is not None
    cy, ch = card[1], card[3]
    assert cy >= y + h or cy + ch <= y, "the pad covers the edited row"


def test_the_pointer_picks_a_cell_and_type_opens_the_keypad(tmp_path):
    ws = _ws(tmp_path, desk=True)
    ui = ws.block_ui
    blk = _with_block(ws, "repeat", {"times": 3})
    ui._blk_a()
    _frames(ws)
    p = ui.blk_pick
    cx, cy, cw, ch = ui._pick_cell(p, 4)
    ui.pad_pointer("down", cx + 2, cy + 2)
    ui.pad_pointer("up", cx + cw - 2, cy + ch - 2)
    assert blk["p"]["times"] == 5 and ui.blk_pick is None
    ui._blk_a()
    _frames(ws)
    p = ui.blk_pick
    kx, ky, kw, kh = ui._pick_cell(p, 10)               # Type a number
    ui.pad_pointer("down", kx + 1, ky + 1)
    ui.pad_pointer("up", kx + 1, ky + 1)
    assert ui.blk_pick is None and ui.blk_val is not None and ui.blk_val["kind"] == "num"
    assert ui.blk_val["slot"] == "times"


class _Keys:
    """The keys a pad's handler reads, one press or step at a time."""

    def __init__(self, press=None, step=None):
        self._press, self._step = press, step

    def pressed(self, k):
        return k == self._press

    def steps(self, k):
        return 1 if k == self._step else 0


def test_the_keys_walk_the_cells_to_type_and_back(tmp_path):
    ws = _ws(tmp_path, desk=False)
    ui = ws.block_ui
    blk = _with_block(ws, "map_flag", {"x": 0, "y": 0, "f": 0})
    be = ui.blocks_ed
    ui.blk_slot = [s["name"] for s in be.slots(blk)].index("f")
    ui._blk_a()
    _frames(ws)
    p = ui.blk_pick
    assert (p["lo"], p["hi"], p["sel"]) == (0, 7, 0)
    assert p["geo"][5] == 0                 # the handheld's card is one row: Type beside the cells
    assert ui.pad_keys(_Keys(step="down")) and p["sel"] == 5
    assert not ui.pad_keys(_Keys(step="down"))           # past the cells' edge
    assert ui.pad_keys(_Keys(step="right")) and p["sel"] == 6
    assert ui.pad_keys(_Keys(step="right")) and p["sel"] == 7
    assert ui.pad_keys(_Keys(step="right")) and p["sel"] == 8    # the last value: Type
    assert ui.pad_keys(_Keys(step="left")) and p["sel"] == 4
    assert ui.pad_keys(_Keys(press="a"))
    assert blk["p"]["f"] == 4 and ui.blk_pick is None


def test_b_closes_the_picker_and_the_slot_keeps_its_value(tmp_path):
    from runtime import host_app
    ws = _ws(tmp_path, desk=False)
    ui = ws.block_ui
    blk = _with_block(ws, "repeat", {"times": 3})
    ui._blk_a()
    _frames(ws)
    drv = host_app.ConsoleDriver(ws)
    drv.press("b")
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    assert ui.blk_pick is None and blk["p"]["times"] == 3
    assert ws.menu_view == "blocks"


def test_a_wide_number_opens_the_value_editor(tmp_path):
    ws = _ws(tmp_path, desk=True)
    ui = ws.block_ui
    _with_block(ws, "beep", {"freq": 440})
    ui._blk_a()
    assert ui.blk_pick is None and ui.blk_val is not None and ui.blk_val["kind"] == "num"


def test_every_pick_range_fits_the_pad():
    for tid, d in blocks.CATALOG.items():
        for slot in d["slots"]:
            if "pick" in slot:
                lo, hi = slot["pick"]
                assert slot["type"] == blocks.SLOT_NUMBER and 0 < hi - lo + 1 <= 10, tid


@pytest.mark.parametrize("desk", (True, False))
def test_the_console_keys_reach_the_picker(tmp_path, desk):
    """Through the console's input, on the desk's Blocks pane and the
    handheld's tab: right steps the pad's focus, A takes the cell."""
    from runtime import host_app
    ws = _ws(tmp_path, desk)
    ui = ws.block_ui
    blk = _with_block(ws, "repeat", {"times": 3})
    drv = host_app.ConsoleDriver(ws)
    drv.press("a")
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    assert ui.blk_pick is not None
    for k in ("right", "a"):
        drv.press(k)
        drv.frame(1 / 30)
        drv.frame(1 / 30)
    assert ui.blk_pick is None and blk["p"]["times"] == 4


def test_a_tap_floor_grows_the_rows_and_targets(tmp_path):
    """A handheld whose panel declares a tap floor (chrome scale over the
    font scale) gets the finger's rows and targets, its pictures at 16."""
    from runtime.block_editor_ui import BlockLayout
    _ws(tmp_path, desk=False)                   # the handheld's metric class in force
    lay = BlockLayout(480, 320, 1, chrome_scale=2)
    assert lay.row == 44 and lay.hit == 44 and lay.pic == 1
    lay = BlockLayout(480, 320, 1)
    assert lay.row == 22 and lay.hit == 0
